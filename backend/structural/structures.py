"""Generators for truss structures: planar trusses, a truss-roof steel warehouse and a
double-layer space truss.

All member forces come from the 3D FEM. Roof loads are given per plan area (kN/m²) and are
brought to the structure by explicit, labelled assumptions:

* planar truss and space truss: lumped at the top-chord nodes by tributary plan area
  (loads assumed to reach the truss through purlins / deck supports at the nodes);
* warehouse: roof sheeting spans one way between purlins, so each purlin carries the roof
  load over its tributary width (line load on the purlin); purlins are FE members and
  deliver their reactions to the trusses at the nodes.

Bracing rods are modelled as linear truss members acting in tension and compression (no
tension-only behaviour, no buckling).
"""
from __future__ import annotations

from .generator import COMBOS, default_combinations
from .sections import MATERIALS

STEEL = {"TH": "SS400", "EN1990": "S355", "ASCE7": "A992"}


class _Builder:
    def __init__(self):
        self.nodes, self.node_at, self.elements, self.supports, self.loads = [], {}, [], [], []
        self.counts = {}

    def node(self, x, y, z, level=0, grid=""):
        key = (round(x, 6), round(y, 6), round(z, 6))
        if key not in self.node_at:
            nid = f"N{len(self.nodes) + 1}"
            self.node_at[key] = nid
            self.nodes.append({"id": nid, "x": float(x), "y": float(y), "z": float(z), "level": level, "grid": grid})
        return self.node_at[key]

    def el(self, prefix, i, j, section, etype, role, level=1, label="", truss=False, pinned=False, **extra):
        if i == j:
            return None
        self.counts[prefix] = self.counts.get(prefix, 0) + 1
        e = {"id": f"{prefix}{self.counts[prefix]}", "type": etype, "role": role, "i": i, "j": j,
             "section": section, "level": level, "label": label}
        if truss:
            e["truss"] = True
        if pinned:   # simply supported member: moments released at both ends, torsion at end j
            e["releases"] = {"i": [0, 0, 0, 0, 1, 1], "j": [0, 0, 0, 1, 1, 1]}
        e.update(extra)
        self.elements.append(e)
        return e["id"]

    def support(self, n, dofs=None, kind=None, footing=None, lateral=False):
        s = {"node": n}
        if dofs is not None:
            s["dofs"] = dofs
        if kind:
            s["type"] = kind
        if footing:
            s["footing"] = footing
        if lateral:
            s["lateral"] = True
        self.supports.append(s)

    def model(self, name, p, sections, cases, grid, settings=None):
        cids = {c["id"] for c in cases}
        return {
            "name": name, "units": {"force": "kN", "length": "m"},
            "settings": {"standard": p["standard"], "allowable_bearing": p.get("allowable_bearing", 250.0),
                         "stress_limit_concrete": 18000.0, "stress_limit_steel": 1000.0 * MATERIALS[p["steel"]]["fy"],
                         "slab_model": "tributary", **(settings or {})},
            "grid": grid, "materials": {k: v for k, v in MATERIALS.items()}, "sections": sections,
            "nodes": self.nodes, "elements": self.elements, "slabs": [], "walls": [], "supports": self.supports,
            "load_cases": cases, "loads": self.loads,
            "combinations": default_combinations(p["standard"], cids), "generator": p,
        }


def _gravity_cases():
    return [{"id": "DL", "name": "Dead load (self weight)", "type": "dead", "self_weight": True},
            {"id": "SDL", "name": "Superimposed dead load (roof)", "type": "sdl"},
            {"id": "LL", "name": "Roof live load", "type": "live"}]


def _tributary(xs):
    """Tributary lengths of sorted positions xs on [xs[0], xs[-1]]."""
    out = []
    for k, x in enumerate(xs):
        lo = (x - xs[k - 1]) / 2 if k > 0 else 0.0
        hi = (xs[k + 1] - x) / 2 if k < len(xs) - 1 else 0.0
        out.append(lo + hi)
    return out


# ------------------------------------------------------------------ planar truss geometry
TRUSS_TYPES = ("pratt", "howe", "warren", "warren_v", "k", "pitched", "howe_roof", "fink", "fan", "scissors",
               "mono", "bowstring")
FLAT_TYPES = ("pratt", "howe", "warren", "warren_v", "k")


def _posts_and_diagonals(xs, top_z, bot_z, pattern):
    """Truss with a post at every panel point between a top and a bottom chord profile.

    xs: x of the panel points 0..n. top_z(k), bot_z(k): chord heights at panel point k. Where both
    coincide (e.g. at the supports of a truss without end depth) the top and bottom nodes merge.
    pattern 'pratt': diagonals slope down towards midspan (tension under gravity); 'howe': up towards midspan.
    """
    n = len(xs) - 1
    P, M = {}, []
    for k in range(n + 1):
        P[f"B{k}"] = (xs[k], bot_z(k))
        if top_z(k) - bot_z(k) > 1e-9:
            P[f"T{k}"] = (xs[k], top_z(k))
    top = [f"T{k}" if f"T{k}" in P else f"B{k}" for k in range(n + 1)]
    M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
    M += [(top[k], top[k + 1], "chord") for k in range(n)]
    M += [(f"B{k}", top[k], "web") for k in range(n + 1) if top[k] != f"B{k}"]
    mid = (xs[0] + xs[-1]) / 2
    for k in range(n):
        left = (xs[k] + xs[k + 1]) / 2 < mid
        down_to_centre = (top[k], f"B{k + 1}") if left else (f"B{k}", top[k + 1])
        up_to_centre = (f"B{k}", top[k + 1]) if left else (top[k], f"B{k + 1}")
        M.append((*(down_to_centre if pattern == "pratt" else up_to_centre), "web"))
    return P, M, top


BREAK_TRUSSES = ("pitched", "howe_roof", "scissors", "mono", "bowstring")


def _panel_points(span, panels, breaks, symmetric):
    """x of the panel points when some x (interior column lines) must be panel points.

    Each stretch between two required points gets a whole number of equal panels, as close as possible to
    span / panels. A symmetric roof also needs a panel point at the ridge (midspan).
    """
    req = sorted({0.0, float(span), *(float(b) for b in breaks if 1e-6 < b < span - 1e-6), *([span / 2] if symmetric else [])})
    a0 = span / max(2, int(panels))
    xs = [0.0]
    for lo, hi in zip(req, req[1:]):
        m = max(1, round((hi - lo) / a0))
        xs += [lo + (hi - lo) * i / m for i in range(1, m)] + [hi]
    return xs


def truss_geometry(kind: str, span: float, height: float, panels: int, eave_depth: float = 0.0, bottom_rise: float = 0.0,
                   breaks: list[float] | None = None):
    """Nodes (x, z) and members of a planar truss in the x-z plane.

    Returns (points: dict name->(x, z), members: list of (a, b, role), roof: list of node names
    on the top chord from left to right, supports: (left, right)).

    Parallel chords: 'pratt', 'howe', 'warren' (no verticals), 'warren_v' (Warren with verticals),
    'k' (K-truss). Roof trusses (height = rise at the ridge, eave_depth = depth at the supports):
    'pitched' (Pratt web), 'howe_roof', 'fink' (W web, 4 top-chord panels), 'fan', 'scissors'
    (bottom chord pitched up to bottom_rise, default rise/2), 'mono' (mono-pitch, high end on the right),
    'bowstring' (parabolic top chord).

    breaks: x positions that must be bottom-chord panel points (interior column lines of a roof that is
    continuous over several spans). Only for the trusses in BREAK_TRUSSES; panels are then near-uniform.
    """
    if kind not in TRUSS_TYPES:
        raise ValueError(f"Unknown truss type '{kind}'. Available: {', '.join(TRUSS_TYPES)}")
    n = max(2, int(panels))
    if kind not in ("warren", "mono") and n % 2:
        n += 1
    if kind == "k" and n < 4:
        n = 4
    a = span / n
    if breaks:
        if kind not in BREAK_TRUSSES:
            raise ValueError(f"Interior supports are available for {', '.join(BREAK_TRUSSES)} trusses, not '{kind}'")
        xs = _panel_points(span, panels, breaks, symmetric=kind != "mono")
        n = len(xs) - 1
        t = [x / span for x in xs]
    else:
        xs, t = [k * a for k in range(n + 1)], [k / n for k in range(n + 1)]
    P, M = {}, []
    for k in range(n + 1):
        P[f"B{k}"] = (xs[k], 0.0)
    if kind in ("pratt", "howe"):
        for k in range(1, n):
            P[f"T{k}"] = (k * a, height)
        M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
        M += [(f"T{k}", f"T{k + 1}", "chord") for k in range(1, n - 1)]
        M += [("B0", "T1", "web"), (f"B{n}", f"T{n - 1}", "web")]
        M += [(f"B{k}", f"T{k}", "web") for k in range(1, n)]
        h = n // 2
        for k in range(1, h):
            M.append((f"T{k}", f"B{k + 1}", "web") if kind == "pratt" else (f"B{k}", f"T{k + 1}", "web"))
        for k in range(h + 1, n):
            M.append((f"T{k}", f"B{k - 1}", "web") if kind == "pratt" else (f"B{k}", f"T{k - 1}", "web"))
        roof = ["B0"] + [f"T{k}" for k in range(1, n)] + [f"B{n}"]
    elif kind == "warren":
        for k in range(n):
            P[f"T{k}"] = ((k + 0.5) * a, height)
        M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
        M += [(f"T{k}", f"T{k + 1}", "chord") for k in range(n - 1)]
        for k in range(n):
            M += [(f"B{k}", f"T{k}", "web"), (f"T{k}", f"B{k + 1}", "web")]
        roof = ["B0"] + [f"T{k}" for k in range(n)] + [f"B{n}"]
    elif kind == "warren_v":
        # zig-zag diagonals with a vertical at every inner panel point
        for k in range(1, n):
            P[f"T{k}"] = (k * a, height)
        M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
        M += [(f"T{k}", f"T{k + 1}", "chord") for k in range(1, n - 1)]
        M += [(f"B{k}", f"T{k}", "web") for k in range(1, n)]
        M += [("B0", "T1", "web"), (f"T{n - 1}", f"B{n}", "web")]
        for k in range(1, n - 1):
            M.append((f"T{k}", f"B{k + 1}", "web") if k % 2 else (f"B{k}", f"T{k + 1}", "web"))
        roof = ["B0"] + [f"T{k}" for k in range(1, n)] + [f"B{n}"]
    elif kind == "k":
        # verticals split at mid-height; the two diagonals of each K meet there and point to midspan
        h = n // 2
        for k in range(1, n):
            P[f"T{k}"] = (k * a, height)
            if k != h:
                P[f"M{k}"] = (k * a, height / 2)
        M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
        M += [(f"T{k}", f"T{k + 1}", "chord") for k in range(1, n - 1)]
        M += [("B0", "T1", "web"), (f"B{n}", f"T{n - 1}", "web"), (f"B{h}", f"T{h}", "web")]
        for k in range(1, n):
            if k == h:
                continue
            M += [(f"B{k}", f"M{k}", "web"), (f"M{k}", f"T{k}", "web")]
            nxt = k + 1 if k < h else k - 1
            M += [(f"M{k}", f"T{nxt}", "web"), (f"M{k}", f"B{nxt}", "web")]
        roof = ["B0"] + [f"T{k}" for k in range(1, n)] + [f"B{n}"]
    elif kind == "pitched":
        h = min(range(n + 1), key=lambda k: abs(t[k] - 0.5))
        for k in range(n + 1):
            z = eave_depth + height * (1 - abs(2 * t[k] - 1))
            if z > 1e-9:
                P[f"T{k}"] = (xs[k], z)
        top = [f"T{k}" if f"T{k}" in P else f"B{k}" for k in range(n + 1)]
        M += [(f"B{k}", f"B{k + 1}", "chord") for k in range(n)]
        M += [(top[k], top[k + 1], "chord") for k in range(n)]
        M += [(f"B{k}", top[k], "web") for k in range(n + 1) if top[k] != f"B{k}"]
        for k in range(0, h):
            if top[k] != f"B{k + 1}":
                M.append((top[k], f"B{k + 1}", "web"))
        for k in range(h + 1, n + 1):
            M.append((top[k], f"B{k - 1}", "web"))
        M = [m for m in M if m[0] != m[1]]
        roof = top
    elif kind in ("howe_roof", "scissors", "mono", "bowstring"):
        if kind == "howe_roof":
            tz, bz, pat = (lambda k: eave_depth + height * (1 - abs(2 * t[k] - 1))), (lambda k: 0.0), "howe"
        elif kind == "scissors":
            br = bottom_rise if bottom_rise > 0 else height / 2
            br = min(br, 0.8 * (eave_depth + height))
            tz, bz, pat = (lambda k: eave_depth + height * (1 - abs(2 * t[k] - 1))), (lambda k: br * (1 - abs(2 * t[k] - 1))), "pratt"
        elif kind == "mono":
            tz, bz, pat = (lambda k: eave_depth + height * t[k]), (lambda k: 0.0), "pratt"
        else:
            tz, bz, pat = (lambda k: eave_depth + height * (1 - (2 * t[k] - 1) ** 2)), (lambda k: 0.0), "pratt"
        P, M, roof = _posts_and_diagonals(xs, tz, bz, pat)
    elif kind in ("fink", "fan"):
        # classic gable trusses with 4 top-chord panels (panels input is not used)
        H = eave_depth + height
        if kind == "fink":
            # W web: top chord at quarter points, bottom chord at third points
            P = {"B0": (0.0, 0.0), "B1": (span / 3, 0.0), "B2": (2 * span / 3, 0.0), "B3": (span, 0.0),
                 "T1": (span / 4, eave_depth + height / 2), "T2": (span / 2, H), "T3": (3 * span / 4, eave_depth + height / 2)}
            M = [("B0", "B1", "chord"), ("B1", "B2", "chord"), ("B2", "B3", "chord"),
                 ("T1", "T2", "chord"), ("T2", "T3", "chord"),
                 ("T1", "B1", "web"), ("B1", "T2", "web"), ("T2", "B2", "web"), ("B2", "T3", "web")]
            right = "B3"
        else:
            # fan: two struts fan out from each bottom-chord third point to the top chord
            P = {"B0": (0.0, 0.0), "B1": (span / 3, 0.0), "B2": (2 * span / 3, 0.0), "B3": (span, 0.0)}
            for k in range(1, 6):
                x = k * span / 6
                P[f"T{k}"] = (x, eave_depth + height * (1 - abs(2 * x / span - 1)))
            M = [("B0", "B1", "chord"), ("B1", "B2", "chord"), ("B2", "B3", "chord")]
            M += [(f"T{k}", f"T{k + 1}", "chord") for k in range(1, 5)]
            M += [("B1", "T1", "web"), ("B1", "T2", "web"), ("B1", "T3", "web"),
                  ("B2", "T3", "web"), ("B2", "T4", "web"), ("B2", "T5", "web")]
            right = "B3"
        if eave_depth > 1e-9:
            P["T0"], P["T4" if kind == "fink" else "T6"] = (0.0, eave_depth), (span, eave_depth)
            last = "T4" if kind == "fink" else "T6"
            M += [("B0", "T0", "web"), (right, last, "web"), ("T0", "T1", "chord"),
                  ("T3" if kind == "fink" else "T5", last, "chord"), ("T0", "B1", "web"), (last, "B2", "web")]
            tops = ["T0"] + [f"T{k}" for k in range(1, 4 if kind == "fink" else 6)] + [last]
        else:
            M += [("B0", "T1", "chord"), ("T3" if kind == "fink" else "T5", right, "chord")]
            tops = ["B0"] + [f"T{k}" for k in range(1, 4 if kind == "fink" else 6)] + [right]
        roof = tops
        return P, _dedupe(M), roof, ("B0", right)
    return P, _dedupe(M), roof, ("B0", f"B{n}")


def _dedupe(M):
    seen, uniq = set(), []
    for a_, b_, r in M:
        key = tuple(sorted((a_, b_)))
        if a_ != b_ and key not in seen:
            seen.add(key)
            uniq.append((a_, b_, r))
    return uniq


TRUSS_DEFAULTS = {
    "type": "truss2d", "truss_type": "pratt", "span": 18.0, "height": 2.0, "panels": 6, "eave_depth": 0.0,
    "spacing": 6.0, "sdl": 0.5, "live_load": 0.5, "standard": "EN1990",
    "chord": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.008}, "web": {"shape": "pipe", "d": 0.0889, "t": 0.005},
}


def generate_truss2d(params: dict | None = None) -> dict:
    p = {**TRUSS_DEFAULTS, **(params or {})}
    p["steel"] = p.get("material") or STEEL.get(p["standard"], "S355")
    P, M, roof, (left, right) = truss_geometry(p["truss_type"], float(p["span"]), float(p["height"]), int(p["panels"]),
                                               float(p.get("eave_depth", 0.0)), float(p.get("bottom_rise", 0.0)))
    b = _Builder()
    ids = {k: b.node(x, 0.0, z, 1, k) for k, (x, z) in P.items()}
    sections = {"CH": {**p["chord"], "material": p["steel"], "name": _name(p["chord"], p["steel"])},
                "WEB": {**p["web"], "material": p["steel"], "name": _name(p["web"], p["steel"])}}
    for a_, b_, role in M:
        b.el("T", ids[a_], ids[b_], "CH" if role == "chord" else "WEB", "truss", role, 1, f"{role} {a_}-{b_}", truss=True)
    b.support(ids[left], [1, 1, 1, 0, 0, 0], footing=None)
    b.support(ids[right], [0, 1, 1, 0, 0, 0])
    for k, nid in ids.items():
        if nid not in (ids[left], ids[right]):
            b.support(nid, [0, 1, 0, 0, 0, 0], lateral=True)   # out-of-plane restraint (purlins / bracing)
    xs = [P[r][0] for r in roof]
    trib = _tributary(xs)
    for case, q in (("SDL", p["sdl"]), ("LL", p["live_load"])):
        if q:
            for r, w in zip(roof, trib):
                b.loads.append({"case": case, "kind": "nodal", "node": ids[r], "values": [0, 0, -q * p["spacing"] * w, 0, 0, 0],
                                "label": f"Roof load {q} kN/m² × {p['spacing']} m spacing × {w:.2f} m tributary (panel point)"})
    grid = {"x": [{"name": "1", "pos": 0.0}, {"name": "2", "pos": float(p["span"])}], "y": [{"name": "A", "pos": 0.0}],
            "levels": [{"name": "Support", "z": 0.0}, {"name": "Top", "z": max(z for _, z in P.values())}]}
    m = b.model(f"{p['truss_type'].capitalize()} truss {p['span']:g} m", p, sections, _gravity_cases(), grid)
    m["notes"] = ["Planar truss: all nodes restrained out of plane (lateral restraint by purlins/bracing assumed).",
                  "Roof load lumped at top-chord panel points by tributary length (assumed)."]
    return m


# ------------------------------------------------------------------ warehouse
WAREHOUSE_ROOFS = ("pitched", "howe_roof", "fink", "fan", "scissors", "bowstring", "mono", "portal")
WAREHOUSE_LAYOUTS = ("repeat", "continuous")   # one roof per span, or one roof over all spans on interior columns
WAREHOUSE_DEFAULTS = {
    "type": "warehouse", "roof": "pitched", "span": 20.0, "n_spans": 1, "spans": None, "roof_layout": "repeat", "bay": 6.0, "n_bays": 5, "eave_height": 6.0,
    "rise": 2.0, "eave_depth": 1.0, "panels": 8, "support": "fixed", "sdl": 0.3, "live_load": 0.5, "wind_pressure": 0.8,
    "standard": "EN1990", "roof_bracing": True, "wall_bracing": True,
    "column": {"shape": "I", "h": 0.4, "bf": 0.2, "tf": 0.013, "tw": 0.008},
    "rafter": {"shape": "I", "h": 0.45, "bf": 0.2, "tf": 0.014, "tw": 0.0094},
    "chord": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006}, "web": {"shape": "pipe", "d": 0.0761, "t": 0.004},
    "purlin": {"shape": "box", "b": 0.1, "h": 0.15, "t": 0.004}, "brace": {"shape": "pipe", "d": 0.0603, "t": 0.004},
    "footing": {"B": 1.5, "L": 1.5, "t": 0.5}, "allowable_bearing": 200.0,
    # longitudinal truss along column lines (default: the interior lines; side-wall lines when named). It carries the
    # roof trusses where columns are left out
    "long_truss": False, "long_truss_lines": None, "long_truss_columns": "ends", "long_truss_panels": 2, "long_truss_depth": None,
    "long_chord": {"shape": "box", "b": 0.2, "h": 0.2, "t": 0.008}, "long_web": {"shape": "pipe", "d": 0.1143, "t": 0.005},
}
LONG_TRUSS_COLUMNS = ("ends", "alternate", "all")   # interior columns kept on a long-truss line: end frames, every 2nd frame, all


def _portal_geometry(span, rise, panels, mono=False, breaks=None):
    """Rafter line of a portal frame: points (x, z) at purlin positions, eaves at z = 0.

    breaks: x positions that must be rafter points (interior column lines)."""
    if breaks:
        xs = _panel_points(span, panels, breaks, symmetric=not mono)
    else:
        n = max(2, int(panels))
        if not mono and n % 2:
            n += 1
        xs = [k * span / n for k in range(n + 1)]
    n = len(xs) - 1
    P = {}
    for k, x in enumerate(xs):
        t = x / span
        P[f"R{k}"] = (x, rise * t if mono else rise * (1 - abs(2 * t - 1)))
    M = [(f"R{k}", f"R{k + 1}", "rafter") for k in range(n)]
    return P, M, [f"R{k}" for k in range(n + 1)], ("R0", f"R{n}")


def _warehouse_spans(p):
    """Span lengths across the building: the 'spans' list if given, else n_spans equal spans of 'span'."""
    raw = p.get("spans")
    if raw:
        spans = [float(v) for v in (raw if isinstance(raw, (list, tuple)) else str(raw).replace(",", " ").split())]
        if not spans or min(spans) <= 0:
            raise ValueError("Every span length must be greater than zero")
        return spans
    return [float(p["span"])] * max(1, int(p.get("n_spans", 1)))


def generate_warehouse(params: dict | None = None) -> dict:
    p = {**WAREHOUSE_DEFAULTS, **(params or {})}
    p["steel"] = p.get("material") or STEEL.get(p["standard"], "S355")
    roof_kind = p.get("roof", "pitched")
    if roof_kind not in WAREHOUSE_ROOFS:
        raise ValueError(f"Unknown warehouse roof '{roof_kind}'. Available: {', '.join(WAREHOUSE_ROOFS)}")
    layout = p.get("roof_layout", "repeat")
    if layout not in WAREHOUSE_LAYOUTS:
        raise ValueError(f"Unknown roof layout '{layout}'. Available: {', '.join(WAREHOUSE_LAYOUTS)}")
    spans = _warehouse_spans(p)
    ns = len(spans)
    bay, nb, H = float(p["bay"]), int(p["n_bays"]), float(p["eave_height"])
    xs_col = [0.0]
    for L in spans:
        xs_col.append(xs_col[-1] + L)
    width = xs_col[-1]
    continuous = layout == "continuous" and ns > 1
    if continuous and roof_kind in ("fink", "fan"):
        raise ValueError(f"A roof continuous over interior columns is not available for {roof_kind} trusses (fixed panel "
                         "layout). Use the 'repeat' layout or another roof type.")
    p["spans"], p["n_spans"], p["roof_layout"] = spans, ns, layout
    portal = roof_kind in ("portal",)
    rise, panels = float(p["rise"]), int(p["panels"])

    def geometry(L, breaks=None, n_panels=panels):
        if portal:
            return _portal_geometry(L, rise, n_panels, breaks=breaks)
        return truss_geometry(roof_kind, L, rise, n_panels, float(p["eave_depth"]), breaks=breaks)

    # roof units: one roof over the whole width carried by interior columns, or one roof per span
    if continuous:
        units = [(0.0, *geometry(width, xs_col[1:-1], panels * ns))]
    else:
        units = [(x0, *geometry(L)) for x0, L in zip(xs_col, spans)]
    st = p["steel"]
    keys = ("column", "rafter", "purlin", "brace") if portal else ("column", "chord", "web", "purlin", "brace")
    sections = {k.upper()[:3]: {**p[k], "material": st, "name": _name(p[k], st)} for k in keys}
    S = {"column": "COL", "chord": "CHO", "web": "WEB", "purlin": "PUR", "brace": "BRA", "rafter": "RAF"}
    b = _Builder()
    ys = [j * bay for j in range(nb + 1)]
    interior = set(range(1, ns)) if continuous else set()
    lt_lines, lt_keep, lt_n, lt_geo = set(), set(range(nb + 1)), 1, {}
    if p.get("long_truss"):
        if portal:
            raise ValueError("A longitudinal truss needs a truss roof: a portal frame has no truss depth at the interior columns.")
        names = [chr(65 + c) for c in range(ns + 1)]   # any column line: interior lines and the two side walls
        raw = p.get("long_truss_lines")
        want = [str(v).strip().upper() for v in (raw if isinstance(raw, (list, tuple)) else str(raw or "").replace(",", " ").split())]
        if not want and ns < 2:
            raise ValueError("A single-span warehouse has no interior column line: name the side-wall lines for the "
                             "longitudinal truss (A, B).")
        if bad := [w_ for w_ in want if w_ not in names]:
            raise ValueError(f"Long truss line {', '.join(bad)} is not a column line (lines: {', '.join(names)}).")
        lt_lines = {ord(w_) - 65 for w_ in want} if want else set(range(1, ns))
        mode = p.get("long_truss_columns") or "ends"
        if mode not in LONG_TRUSS_COLUMNS:
            raise ValueError(f"Unknown long_truss_columns '{mode}'. Available: {', '.join(LONG_TRUSS_COLUMNS)}")
        lt_keep = {0, nb} if mode == "ends" else ({j for j in range(0, nb + 1, 2)} | {nb} if mode == "alternate" else set(range(nb + 1)))
        lt_n = max(1, int(p.get("long_truss_panels") or 2))
        p["long_truss_lines"], p["long_truss_columns"], p["long_truss_panels"] = [chr(65 + c) for c in sorted(lt_lines)], mode, lt_n
        sections["LTC"] = {**p["long_chord"], "material": st, "name": _name(p["long_chord"], st)}
        sections["LTW"] = {**p["long_web"], "material": st, "name": _name(p["long_web"], st)}
    frames = []   # frames[j][(unit, name)] -> node id
    for j, y in enumerate(ys):
        ids = {}
        col_heads = {x: set() for x in xs_col}
        for u, (x0, P, M, roof, (left, right)) in enumerate(units):
            lx, rx = P[left][0], P[right][0]
            for k, (x, z) in P.items():
                nid = b.node(x0 + x, y, H + z, 1, f"F{j + 1}")
                ids[(u, k)] = nid
                for xc in xs_col:
                    if abs(x0 + x - xc) < 1e-6:
                        col_heads[xc].add((H + z, nid))
            for a_, b_, role in M:
                xa, xb = P[a_][0], P[b_][0]
                at_col = abs(xa - xb) < 1e-9 and (abs(xa - lx) < 1e-9 or abs(xa - rx) < 1e-9)
                if at_col:
                    continue   # end posts are part of the column
                if portal:
                    b.el("R", ids[(u, a_)], ids[(u, b_)], S["rafter"], "beam", "rafter", 1, f"Rafter F{j + 1} span {u + 1}")
                else:
                    b.el("T", ids[(u, a_)], ids[(u, b_)], S["chord"] if role == "chord" else S["web"], "truss", role, 1,
                         f"Truss F{j + 1}.{u + 1} {role} {a_}-{b_}", truss=True)
        for c, xc in enumerate(xs_col):
            heads = [nid for _, nid in sorted(col_heads[xc])]
            head = heads[0] if heads else None
            if c in lt_lines:
                if c not in lt_geo:
                    zs = sorted(z for z, _ in col_heads[xc])
                    zB, zT = zs[0], zs[-1]
                    d = p.get("long_truss_depth")
                    zb = zB if d in (None, "", 0) else zT - float(d)
                    if zb > zB + 1e-6:
                        raise ValueError(f"The long truss on line {chr(65 + c)} must reach the roof trusses' bottom chord: "
                                         f"depth at least {zT - zB:.2f} m.")
                    if zT - zb < 0.3:
                        raise ValueError(f"The roof trusses are only {zT - zB:.2f} m deep at line {chr(65 + c)}: give the long "
                                         "truss a depth (its bottom chord then goes below the roof trusses).")
                    lt_geo[c] = {"zT": zT, "zb": zb, "lowered": zb < zB - 1e-6}
                ids[("lt_top", c)] = heads[-1]
                ids[("lt_bot", c)] = b.node(xc, y, lt_geo[c]["zb"], 1, f"F{j + 1}")
            if c in interior:
                heads = heads[:1]   # interior column stops at the bottom chord; the post above is a truss web
            if c in lt_lines and lt_geo[c]["lowered"]:
                heads = [ids[("lt_bot", c)]] + heads
            if c in lt_lines and j not in lt_keep:
                # no column here: the roof trusses rest on the long truss; the column part above its bottom chord is a truss vertical
                for lo, hi in zip(heads, heads[1:]):
                    b.el("L", lo, hi, "LTW", "truss", "web", 1, f"Long truss {chr(65 + c)} vertical F{j + 1}", truss=True,
                         group=f"LT-{chr(65 + c)}")
                ids[("col", c)] = None
                ids[("head", c)] = head
                continue
            base = b.node(xc, y, 0.0, 0, f"F{j + 1}/{c + 1}")
            chain = [base] + heads
            for lo, hi in zip(chain, chain[1:]):
                b.el("C", lo, hi, S["column"], "column", "column", 1, f"Column F{j + 1} line {chr(65 + c)}")
            # pinned base: free to rotate about the horizontal axes; twist about the column axis is held by the base plate
            b.support(base, dofs=[1, 1, 1, 0, 0, 1] if p["support"] == "pinned" else None,
                      kind=p["support"], footing={**p["footing"], "type": "isolated", "label": f"Footing F{j + 1}/{chr(65 + c)}"})
            ids[("col", c)] = base
            ids[("head", c)] = head or base
        frames.append(ids)
    # purlins along every roof node line (one line per unique node), loaded by one-way sheeting
    roof_line = []
    for u, unit in enumerate(units):
        for r in unit[3]:
            nid = frames[0][(u, r)]
            if nid not in [q[1] for q in roof_line]:
                roof_line.append(((u, r), nid))
    xs_roof = [b.nodes[int(nid[1:]) - 1]["x"] for _, nid in roof_line]
    order = sorted(range(len(xs_roof)), key=lambda i: xs_roof[i])
    trib = dict(zip(order, _tributary([xs_roof[i] for i in order])))
    lt_top0 = {frames[0][("lt_top", c)]: c for c in lt_lines}
    lt_w = {}   # long-truss line -> tributary width of the purlin its top chord replaces
    for idx, (key, nid0) in enumerate(roof_line):
        w = trib[idx]
        if nid0 in lt_top0:
            lt_w[lt_top0[nid0]] = w
            continue
        for j in range(nb):
            eid = b.el("P", frames[j][key], frames[j + 1][key], S["purlin"], "beam", "purlin", 1, f"Purlin {key[1]} F{j + 1}-F{j + 2}", pinned=True)
            for case, q in (("SDL", p["sdl"]), ("LL", p["live_load"])):
                if q and eid and w > 0:
                    b.loads.append({"case": case, "kind": "dist", "element": eid, "direction": [0, 0, -1],
                                    "points": [[0, q * w], [1, q * w]], "relative": True,
                                    "label": f"Roof {q} kN/m² × {w:.2f} m tributary width (one-way sheeting, assumed)"})
    _long_trusses(b, p, frames, ys, xs_col, lt_lines, lt_keep, lt_n, lt_geo, lt_w)
    # eave struts at every column head below a roof node (truss bottom chord at the column)
    roof_ids = {nid for _, nid in roof_line}
    for c in range(len(xs_col)):
        if c in lt_lines and not lt_geo[c]["lowered"]:
            continue   # the long truss bottom chord runs along these heads
        if frames[0][("head", c)] not in roof_ids:
            for j in range(nb):
                b.el("P", frames[j][("head", c)], frames[j + 1][("head", c)], S["purlin"], "beam", "eave", 1, f"Eave strut F{j + 1}-F{j + 2}", pinned=True)
    end_bays = sorted({0, nb - 1})
    if not portal:
        # bottom-chord ties along the building (out-of-plane restraint of the bottom chords), anchored by
        # vertical cross-bracing between the trusses in the end bays
        heads = {frames[0][("head", c)] for c in range(len(xs_col))}
        for s_, (_, P, _, _, (left, right)) in enumerate(units):
            bottoms = [k for k in P if k.startswith("B") and k not in (left, right)]
            tops = [k for k in P if not k.startswith("B")]
            for bk in bottoms:
                if frames[0][(s_, bk)] in roof_ids or frames[0][(s_, bk)] in heads:
                    continue   # roof nodes have purlins, column heads have eave struts
                for j in range(nb):
                    b.el("X", frames[j][(s_, bk)], frames[j + 1][(s_, bk)], S["brace"], "brace", "tie", 1, f"Bottom-chord tie {bk} F{j + 1}-F{j + 2}", truss=True)
                cand = [t for t in tops if abs(P[t][0] - P[bk][0]) < 1e-9] or sorted(tops, key=lambda t: abs(P[t][0] - P[bk][0]))[:1]
                for tk in cand[:1]:
                    for j in end_bays:
                        b.el("X", frames[j][(s_, bk)], frames[j + 1][(s_, tk)], S["brace"], "brace", "vertical brace", 1, f"Vertical brace bay {j + 1}", truss=True)
                        b.el("X", frames[j + 1][(s_, bk)], frames[j][(s_, tk)], S["brace"], "brace", "vertical brace", 1, f"Vertical brace bay {j + 1}", truss=True)
    if p.get("roof_bracing"):
        for s_, (_, _, _, roof, _) in enumerate(units):
            for j in end_bays:
                for k in range(len(roof) - 1):
                    a1, a2 = (s_, roof[k]), (s_, roof[k + 1])
                    b.el("X", frames[j][a1], frames[j + 1][a2], S["brace"], "brace", "roof brace", 1, f"Roof brace bay {j + 1}", truss=True)
                    b.el("X", frames[j][a2], frames[j + 1][a1], S["brace"], "brace", "roof brace", 1, f"Roof brace bay {j + 1}", truss=True)
    if p.get("wall_bracing"):
        for j in end_bays:
            for c in (0, len(xs_col) - 1):
                if frames[j][("col", c)] is None or frames[j + 1][("col", c)] is None:
                    continue   # a side-wall long truss with the column left out: no wall bracing in that bay
                b.el("X", frames[j][("col", c)], frames[j + 1][("head", c)], S["brace"], "brace", "wall brace", 1, f"Wall brace bay {j + 1}", truss=True)
                b.el("X", frames[j + 1][("col", c)], frames[j][("head", c)], S["brace"], "brace", "wall brace", 1, f"Wall brace bay {j + 1}", truss=True)
    cases = _gravity_cases()
    if p.get("wind_pressure"):
        cases.append({"id": "WX", "name": "Wind +X (simplified net pressure on the long wall)", "type": "wind"})
        trib_y = _tributary(ys)
        for j, w in enumerate(trib_y):
            F = p["wind_pressure"] * w * H / 2
            b.loads.append({"case": "WX", "kind": "nodal", "node": frames[j][("head", 0)], "values": [F, 0, 0, 0, 0, 0],
                            "label": "Wind lumped at column head (half wall height)"})
    grid = {"x": [{"name": chr(65 + c), "pos": x} for c, x in enumerate(xs_col)],
            "y": [{"name": str(j + 1), "pos": y} for j, y in enumerate(ys)],
            "levels": [{"name": "Base", "z": 0.0}, {"name": "Eave", "z": H}]}
    label = "portal frame" if portal else f"{roof_kind.replace('_', ' ')} trusses"
    m = b.model(f"Warehouse {width:g} × {nb * bay:g} m ({label})", p, sections, cases, grid)
    m["notes"] = ["Roof sheeting assumed to span one way between purlins (tributary width per purlin).",
                  "Purlins and eave struts are simply supported between frames (pinned ends).",
                  "Bracing is pin-ended and acts in tension and compression (no tension-only behaviour; buckling in Stability mode).",
                  "Wind: simplified net pressure on the long wall lumped at the windward column heads; not a code calculation."]
    if portal:
        m["notes"].insert(2, "Portal frame: rafters rigidly connected to the columns and at the ridge (no haunches modelled).")
    else:
        m["notes"].insert(2, "Truss members are pin-ended (axial only under nodal loads). Bottom chords are restrained out of plane "
                             "by longitudinal ties anchored by vertical bracing in the end bays.")
    span_txt = " + ".join(f"{L:g}" for L in spans)
    if continuous:
        lines = ", ".join(chr(65 + c) for c in sorted(interior))
        m["notes"].append(f"One {'rafter' if portal else 'truss'} continuous over {ns} spans ({span_txt} m), carried by interior "
                          f"columns on grid line{'s' if len(interior) > 1 else ''} {lines}"
                          + ("" if portal else " at the bottom chord; near those columns the bottom chord is in compression "
                             "under gravity (see the calculated forces)") + ".")
    elif ns > 1:
        m["notes"].append(f"{ns} spans ({span_txt} m) share the internal column lines; roof drainage/valley details are not modelled.")
    for c in sorted(lt_lines):
        g, line = lt_geo[c], chr(65 + c)
        kept = ", ".join(str(j + 1) for j in sorted(lt_keep))
        m["notes"].append(
            f"Longitudinal truss on line {line}, {g['zT'] - g['zb']:.2f} m deep, {lt_n} panel{'s' if lt_n > 1 else ''} per bay (Pratt): "
            f"columns on line {line} only at grids {kept}; the roof trusses between rest on the long truss. Its top chord "
            "replaces the purlin on that line and carries its roof load in bending; chords are continuous, webs pin-ended. "
            f"Chord design: buckling length = bay ({float(p['bay']):g} m) about both axes (braced out of plane only by the roof "
            "trusses; conservative in plane). The roof trusses on both sides share its nodes and act as one truss over it, "
            "so the roof load it takes follows the stiffness of the parts (calculated); trusses that only bear on it would "
            "send it more.")
    return m


LT_CHORD_RELEASES = {"i": [0, 0, 0, 0, 0, 0], "j": [0, 0, 0, 1, 0, 0]}   # continuous in bending, torsion released at one end


def _long_trusses(b, p, frames, ys, xs_col, lt_lines, lt_keep, lt_n, lt_geo, lt_w):
    """Longitudinal Pratt trusses along column lines (interior or side wall), between the frames (warehouse generator)."""
    bay, nb = float(p["bay"]), len(ys) - 1
    for c in sorted(lt_lines):
        line, g, xc = chr(65 + c), lt_geo[c], xs_col[c]
        grp = f"LT-{line}"
        top, bot, yp = [], [], []
        for j in range(nb + 1):
            for k in range(lt_n if j < nb else 1):
                if k == 0:
                    top.append(frames[j][("lt_top", c)])
                    bot.append(frames[j][("lt_bot", c)])
                else:
                    y = ys[j] + k * bay / lt_n
                    top.append(b.node(xc, y, g["zT"], 1, f"{line}"))
                    bot.append(b.node(xc, y, g["zb"], 1, f"{line}"))
                yp.append(ys[j] + k * bay / lt_n)
        design = {"Ky": float(lt_n), "Kz": float(lt_n), "Lb": bay}
        w = lt_w.get(c, 0.0)
        for i in range(len(top) - 1):
            et = b.el("L", top[i], top[i + 1], "LTC", "truss", "chord", 1, f"Long truss {line} top chord",
                      releases=LT_CHORD_RELEASES, design=dict(design), group=grp)
            b.el("L", bot[i], bot[i + 1], "LTC", "truss", "chord", 1, f"Long truss {line} bottom chord",
                 releases=LT_CHORD_RELEASES, design=dict(design), group=grp)
            for case, q in (("SDL", p["sdl"]), ("LL", p["live_load"])):
                if q and w > 0:
                    b.loads.append({"case": case, "kind": "dist", "element": et, "direction": [0, 0, -1],
                                    "points": [[0, q * w], [1, q * w]], "relative": True,
                                    "label": f"Roof {q} kN/m² × {w:.2f} m tributary width (one-way sheeting, assumed)"})
        # verticals: at the panel points between frames; at the frames only where no member joins the chords yet
        pairs = {frozenset((e["i"], e["j"])) for e in b.elements}
        z_of = {n["id"]: n["z"] for n in b.nodes}
        for i, (t, bt) in enumerate(zip(top, bot)):
            if i % lt_n:
                b.el("L", bt, t, "LTW", "truss", "web", 1, f"Long truss {line} vertical", truss=True, group=grp)
                continue
            y = yp[i]
            col = sorted((n["z"], n["id"]) for n in b.nodes if abs(n["x"] - xc) < 1e-6 and abs(n["y"] - y) < 1e-6
                         and z_of[bt] - 1e-6 <= n["z"] <= z_of[t] + 1e-6)
            for (_, lo), (_, hi) in zip(col, col[1:]):
                if frozenset((lo, hi)) not in pairs:
                    b.el("L", lo, hi, "LTW", "truss", "web", 1, f"Long truss {line} vertical F{i // lt_n + 1}", truss=True, group=grp)
        # diagonals, Pratt: in each span between columns they slope down towards midspan (tension under gravity)
        sup = [ys[j] for j in sorted(lt_keep)]
        for i in range(len(top) - 1):
            ym = (yp[i] + yp[i + 1]) / 2
            ya = max(s_ for s_ in sup if s_ <= ym)
            yb = min(s_ for s_ in sup if s_ >= ym)
            a, z = (top[i], bot[i + 1]) if ym < (ya + yb) / 2 else (top[i + 1], bot[i])
            b.el("L", a, z, "LTW", "truss", "web", 1, f"Long truss {line} diagonal", truss=True, group=grp)


# ------------------------------------------------------------------ space truss
SPACE_DEFAULTS = {
    "type": "space_truss", "nx": 8, "ny": 6, "module": 2.0, "depth": 1.5, "column_height": 5.0, "supports": "perimeter",
    "sdl": 0.5, "live_load": 0.75, "standard": "EN1990",
    "member": {"shape": "pipe", "d": 0.0889, "t": 0.005}, "column": {"shape": "pipe", "d": 0.3239, "t": 0.01},
    "footing": {"B": 1.5, "L": 1.5, "t": 0.5}, "allowable_bearing": 200.0,
    # longitudinal truss along the interior column lines (carries the roof trusses where interior columns are left out)
    "long_truss": False, "long_truss_lines": None, "long_truss_columns": "ends", "long_truss_panels": 2, "long_truss_depth": None,
    "long_chord": {"shape": "box", "b": 0.2, "h": 0.2, "t": 0.008}, "long_web": {"shape": "pipe", "d": 0.1143, "t": 0.005},
}
LONG_TRUSS_COLUMNS = ("ends", "alternate", "all")   # interior columns kept on a long-truss line: end frames, every 2nd frame, all


def generate_space_truss(params: dict | None = None) -> dict:
    p = {**SPACE_DEFAULTS, **(params or {})}
    p["steel"] = p.get("material") or STEEL.get(p["standard"], "S355")
    nx, ny, a, d, Hc = int(p["nx"]), int(p["ny"]), float(p["module"]), float(p["depth"]), float(p["column_height"])
    st = p["steel"]
    sections = {"ST": {**p["member"], "material": st, "name": _name(p["member"], st)},
                "COL": {**p["column"], "material": st, "name": _name(p["column"], st)}}
    b = _Builder()
    ztop = Hc + d
    T = {(i, j): b.node(i * a, j * a, ztop, 1, f"T{i},{j}") for i in range(nx + 1) for j in range(ny + 1)}
    B = {(i, j): b.node((i + 0.5) * a, (j + 0.5) * a, Hc, 1, f"B{i},{j}") for i in range(nx) for j in range(ny)}
    for (i, j), n in T.items():
        if i < nx:
            b.el("T", n, T[(i + 1, j)], "ST", "truss", "chord", 1, "Top chord", truss=True)
        if j < ny:
            b.el("T", n, T[(i, j + 1)], "ST", "truss", "chord", 1, "Top chord", truss=True)
    for (i, j), n in B.items():
        if i < nx - 1:
            b.el("T", n, B[(i + 1, j)], "ST", "truss", "chord", 1, "Bottom chord", truss=True)
        if j < ny - 1:
            b.el("T", n, B[(i, j + 1)], "ST", "truss", "chord", 1, "Bottom chord", truss=True)
        for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
            b.el("T", n, T[(i + di, j + dj)], "ST", "truss", "web", 1, "Diagonal", truss=True)
    # supports at top perimeter nodes (every 2nd module) or corners
    if p["supports"] == "corners":
        sup = [(0, 0), (nx, 0), (nx, ny), (0, ny)]
    else:
        sup = sorted({(i, j) for i in range(0, nx + 1, 2) for j in (0, ny)} | {(i, j) for j in range(0, ny + 1, 2) for i in (0, nx)}
                     | {(nx, 0), (nx, ny), (0, ny)})
    for (i, j) in sup:
        top = T[(i, j)]
        if Hc > 0:
            base = b.node(i * a, j * a, 0.0, 0, f"C{i},{j}")
            b.el("C", base, top, "COL", "column", "column", 1, f"Column {i},{j}")
            b.support(base, kind="fixed", footing={**p["footing"], "type": "isolated", "label": f"Footing {i},{j}"})
        else:
            b.support(top, [1, 1, 1, 0, 0, 0])
    tx, ty = _tributary([i * a for i in range(nx + 1)]), _tributary([j * a for j in range(ny + 1)])
    for case, q in (("SDL", p["sdl"]), ("LL", p["live_load"])):
        if q:
            for (i, j), n in T.items():
                b.loads.append({"case": case, "kind": "nodal", "node": n, "values": [0, 0, -q * tx[i] * ty[j], 0, 0, 0],
                                "label": f"Roof {q} kN/m² × {tx[i] * ty[j]:.2f} m² tributary (lumped at node)"})
    grid = {"x": [{"name": str(i + 1), "pos": i * a} for i in range(0, nx + 1, 2)],
            "y": [{"name": chr(65 + k), "pos": j * a} for k, j in enumerate(range(0, ny + 1, 2))],
            "levels": [{"name": "Base", "z": 0.0}, {"name": "Roof", "z": ztop}]}
    m = b.model(f"Space truss {nx * a:g} × {ny * a:g} m", p, sections, _gravity_cases(), grid)
    m["notes"] = ["Square-on-square double-layer grid, pin-jointed members.",
                  "Roof load lumped at the top nodes by tributary plan area (deck assumed to span between nodes)."]
    return m


# ------------------------------------------------------------------ lattice roofs (barrel vault, dome)
LATTICE_DEFAULTS = {
    "type": "lattice_roof", "shape": "barrel", "pattern": "braced",
    "span": 24.0, "rise": 6.0, "length": 36.0, "n_arc": 12, "n_long": 12,          # barrel vault
    "diameter": 30.0, "dome_rise": 7.5, "n_rings": 6, "n_sectors": 16,             # dome
    "support_height": 0.0, "sdl": 0.3, "live_load": 0.5, "standard": "EN1990",
    "member": {"shape": "pipe", "d": 0.1397, "t": 0.0063},
    "allowable_bearing": 200.0,
}
LATTICE_PATTERNS = {"barrel": ("braced", "cross", "ribbed"), "dome": ("schwedler", "lamella", "ribbed")}


def _arc(span, rise):
    """Circular arc through (0, 0), (span/2, rise), (span, 0): radius and centre height."""
    R = (span ** 2 / 4 + rise ** 2) / (2 * rise)
    return R, rise - R


def generate_lattice_roof(params: dict | None = None) -> dict:
    import math
    p = {**LATTICE_DEFAULTS, **(params or {})}
    p["steel"] = p.get("material") or STEEL.get(p["standard"], "S355")
    shape = p["shape"]
    if shape not in LATTICE_PATTERNS:
        raise ValueError(f"Unknown lattice roof shape '{shape}'. Available: barrel, dome")
    pattern = p["pattern"] if p["pattern"] in LATTICE_PATTERNS[shape] else LATTICE_PATTERNS[shape][0]
    st = p["steel"]
    sections = {"LAT": {**p["member"], "material": st, "name": _name(p["member"], st)}}
    b = _Builder()
    z0 = float(p["support_height"])
    loads_at = {}   # node -> tributary plan area

    def mem(i, j, role, label):
        return b.el("L", i, j, "LAT", "beam", role, 1, label)

    if shape == "barrel":
        L, f, Ly = float(p["span"]), float(p["rise"]), float(p["length"])
        na, nl = max(2, int(p["n_arc"])), max(1, int(p["n_long"]))
        R, zc = _arc(L, f)
        half = math.asin(min(1.0, (L / 2) / R))
        xs = [L / 2 - R * math.sin(half * (1 - 2 * i / na)) for i in range(na + 1)]
        zs = [zc + R * math.cos(half * (1 - 2 * i / na)) for i in range(na + 1)]
        ys = [j * Ly / nl for j in range(nl + 1)]
        N = {(i, j): b.node(xs[i], ys[j], z0 + zs[i], 1, f"V{i},{j}") for i in range(na + 1) for j in range(nl + 1)}
        tx, ty = _tributary(xs), _tributary(ys)
        for (i, j), n in N.items():
            loads_at[n] = tx[i] * ty[j]
            if i < na:
                mem(n, N[(i + 1, j)], "arch", "Arch member")
            if j < nl and 0 < i < na:
                mem(n, N[(i, j + 1)], "longitudinal", "Longitudinal member")
            if i < na and j < nl and pattern != "ribbed":
                # herringbone: diagonals change direction at the crown so the vault is symmetric
                if pattern == "cross" or i < na / 2:
                    mem(n, N[(i + 1, j + 1)], "diagonal", "Diagonal")
                if pattern == "cross" or i >= na / 2:
                    mem(N[(i + 1, j)], N[(i, j + 1)], "diagonal", "Diagonal")
        for j in range(nl + 1):
            for i in (0, na):
                b.support(N[(i, j)], [1, 1, 1, 0, 0, 0])
        # edge members along the springing lines (on the supports)
        for i in (0, na):
            for j in range(nl):
                mem(N[(i, j)], N[(i, j + 1)], "longitudinal", "Edge member")
        grid = {"x": [{"name": "A", "pos": 0.0}, {"name": "B", "pos": L}],
                "y": [{"name": str(k + 1), "pos": ys[j]} for k, j in enumerate(range(0, nl + 1, max(1, nl // 6)))],
                "levels": [{"name": "Springing", "z": z0}, {"name": "Crown", "z": z0 + f}]}
        name = f"Barrel vault {L:g} × {Ly:g} m ({pattern})"
        plan = L * Ly
    else:
        D, f = float(p["diameter"]), float(p["dome_rise"])
        nr, ns = max(2, int(p["n_rings"])), max(6, int(p["n_sectors"]))
        R = (D ** 2 / 4 + f ** 2) / (2 * f)
        th0 = math.asin(min(1.0, (D / 2) / R))
        c = D / 2
        apex = b.node(c, c, z0 + f, 1, "Apex")
        rho = [R * math.sin(th0 * r / nr) for r in range(nr + 1)]
        zr = [R * math.cos(th0 * r / nr) - (R - f) for r in range(nr + 1)]
        ring = {}
        for r in range(1, nr + 1):
            off = 0.5 * (r % 2) if pattern == "lamella" else 0.0
            for k in range(ns):
                ang = 2 * math.pi * (k + off) / ns
                ring[(r, k)] = b.node(c + rho[r] * math.cos(ang), c + rho[r] * math.sin(ang), z0 + zr[r], 1, f"D{r},{k}")
        bounds = [0.0] + [(rho[r] + rho[r + 1]) / 2 for r in range(nr)] + [rho[nr]]
        loads_at[apex] = math.pi * bounds[1] ** 2
        for r in range(1, nr + 1):
            area = math.pi * (bounds[r + 1] ** 2 - bounds[r] ** 2) / ns
            for k in range(ns):
                loads_at[ring[(r, k)]] = area
                mem(ring[(r, k)], ring[(r, (k + 1) % ns)], "ring", "Ring member")
        for k in range(ns):
            mem(apex, ring[(1, k)], "rib", "Rib (meridian)")
        for r in range(1, nr):
            for k in range(ns):
                if pattern == "lamella":
                    # triangulated: each node joins the two nearest nodes of the next ring
                    if r % 2:   # this ring is rotated by half a step
                        mem(ring[(r, k)], ring[(r + 1, k)], "diagonal", "Lamella member")
                        mem(ring[(r, k)], ring[(r + 1, (k + 1) % ns)], "diagonal", "Lamella member")
                    else:
                        mem(ring[(r, k)], ring[(r + 1, k)], "diagonal", "Lamella member")
                        mem(ring[(r, k)], ring[(r + 1, (k - 1) % ns)], "diagonal", "Lamella member")
                else:
                    mem(ring[(r, k)], ring[(r + 1, k)], "rib", "Rib (meridian)")
                    if pattern == "schwedler":
                        mem(ring[(r, k)], ring[(r + 1, (k + 1) % ns)], "diagonal", "Diagonal")
        for k in range(ns):
            b.support(ring[(nr, k)], [1, 1, 1, 0, 0, 0])
        grid = {"x": [{"name": "A", "pos": 0.0}, {"name": "B", "pos": D}], "y": [{"name": "1", "pos": 0.0}, {"name": "2", "pos": D}],
                "levels": [{"name": "Springing", "z": z0}, {"name": "Apex", "z": z0 + f}]}
        name = f"Dome Ø{D:g} m ({pattern})"
        plan = math.pi * rho[nr] ** 2
    for case, q in (("SDL", p["sdl"]), ("LL", p["live_load"])):
        if q:
            for n, A in loads_at.items():
                b.loads.append({"case": case, "kind": "nodal", "node": n, "values": [0, 0, -q * A, 0, 0, 0],
                                "label": f"Roof {q} kN/m² × {A:.2f} m² tributary plan area (lumped at node)"})
    m = b.model(name, p, sections, _gravity_cases(), grid)
    m["notes"] = ["Single-layer lattice with rigid (moment) joints; members are beam elements.",
                  "Roof load lumped at the nodes by tributary plan area (cladding assumed to span between nodes).",
                  "Supported by pins along the springing line (ring beam / walls assumed rigid).",
                  "Single-layer lattice roofs are sensitive to buckling, snap-through and imperfections. Run the "
                  "Stability mode for elastic buckling factors; snap-through and imperfection sensitivity are NOT checked.",
                  f"Plan area {plan:.1f} m²."]
    return m


def _name(s, mat):
    sh = s.get("shape")
    if sh == "pipe":
        return f"CHS {s['d'] * 1000:.1f}x{s['t'] * 1000:.1f} {mat}"
    if sh == "box":
        return f"RHS {s['h'] * 1000:.0f}x{s['b'] * 1000:.0f}x{s['t'] * 1000:.1f} {mat}"
    if sh == "I":
        return f"I {s['h'] * 1000:.0f}x{s['bf'] * 1000:.0f} {mat}"
    if sh == "rect":
        return f"{s['b'] * 1000:.0f}x{s['h'] * 1000:.0f} {mat}"
    return s.get("name", "section")


__all__ = ["generate_truss2d", "generate_warehouse", "generate_space_truss", "generate_lattice_roof", "truss_geometry", "COMBOS"]
