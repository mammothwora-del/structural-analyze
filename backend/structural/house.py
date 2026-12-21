"""House generator: RC frame on an irregular plan, with ground beams, balconies and pitched steel roofs.

Plan per storey
    ``plan`` holds one bay map per storey (bottom to top). A bay map has one row per Y bay (row 0 between grid
    A and B) and one character per X bay (column 0 between grid 1 and 2):
      ``#`` room: a floor slab under it and walls round it,
      ``o`` room with an opening in its floor (stair hole or double-height space): beams round it, no slab,
      ``.`` no room in this storey.
    Upper storeys may be smaller (set-backs, a single-storey wing) or larger (a room over a carport).

Columns
    A column stands at a grid point in a storey when a bay next to it has a room in that storey or in any storey
    above, so every upper column is carried down to a footing. ``floating_columns`` (e.g. ``["B2@2"]``) start a
    column on the beams of that floor instead: the columns below it are left out and the beams carry it.

Beams
    Ground beams (``footing_depth`` > 0) on every grid line of the footprint, with stub columns down to the
    footings; floor and roof beams on the edges of the bays of the storeys below and above each floor.

Roofs
    The bays of a storey with no room above are its roof. They are split into rectangles, and each rectangle
    gets ``roof_type`` (top storey) or ``lower_roof_type`` (lower storeys):
      ``hip``   ridge along the longer side, hips at the free ends (an end that meets another part of the house
                becomes a gable end),
      ``gable`` ridge along the longer side, gable ends,
      ``shed``  single slope, the high side against the higher part of the house when there is one,
      ``flat``  RC roof slab.
    Steel rafters at ``rafter_spacing`` or less, on every grid line, run from the beams (wall plates) to a steel
    ridge beam on steel king posts standing on the beams under the ridge (Thai practice: the ridge post stands on
    the tie beam). Hips are steel members; jack rafters frame into them. ``overhang`` eaves on the free sides.
    Purlins and roof sheeting/tiles are not modelled: the roof load goes to the rafters by tributary width
    (assumed). Each rectangle is a separate roof: valleys between them are not modelled.

Balconies
    ``balconies``: cantilever beams from the grid points of a beam line, an edge beam and a slab.

Loads
    DL self-weight; SDL floor finishes on slabs, roof covering on rafters (per sloped area) or roof slabs, and wall
    weight (``wall_load`` x storey height) on the beams under the walls; LL floor, balcony and roof live loads (roof
    live per plan area). Wind and seismic are the same simplified generators as the building generator.
"""
from __future__ import annotations

import math
import re
import string

import numpy as np

from .generator import STEEL_BY_STD, _cum, _sec_name, default_combinations
from .sections import MATERIALS, section_properties

KG = 0.00980665  # kN per kgf

HOUSE_DEFAULTS = {
    "type": "house",
    "x_spans": [4.0, 4.0, 3.5],
    "y_spans": [4.0, 3.0, 4.0],
    "story_heights": [3.0, 3.0],
    "plan": [
        ["###", "o##", "###"],
        ["##.", "o#.", "##."],
    ],
    "footing_depth": 1.5,            # m, footing top to ground beams; 0 = no ground beams, columns start at footings
    "ground_slab": "suspended",      # 'suspended' (on the ground beams, analysed) | 'on_grade' (on soil, not modelled)
    "floating_columns": [],          # ["B2@2"] = column at B2 starts on the floor 2 beams
    "roof_type": "hip",              # 'hip' | 'gable' | 'shed' | 'flat'
    "lower_roof_type": "shed",
    "roof_pitch": 30.0,              # degrees
    "overhang": 1.0,                 # m, horizontal eave overhang on free sides
    "rafter_spacing": 1.0,           # m, at most
    "ridge": "auto",                 # 'auto' (along the longer side) | 'x' | 'y'
    "balconies": [],                 # [{"floor": 2, "line": "A", "from": "1", "to": "3", "depth": -1.5}]
    "column": {"shape": "rect", "b": 0.2, "h": 0.2, "material": "TH-fc240"},
    "beam": {"shape": "rect", "b": 0.2, "h": 0.4, "material": "TH-fc240"},
    "ground_beam": {"shape": "rect", "b": 0.2, "h": 0.4, "material": "TH-fc240"},
    "rafter": {"shape": "box", "b": 0.05, "h": 0.1, "t": 0.0023},
    "hip": {"shape": "box", "b": 0.05, "h": 0.15, "t": 0.0032},
    "ridge_beam": {"shape": "box", "b": 0.1, "h": 0.1, "t": 0.0032},
    "post": {"shape": "box", "b": 0.1, "h": 0.1, "t": 0.0032},
    "slab_thickness": 0.10,
    "sdl": 100 * KG,                 # floor finishes
    "live_load": 150 * KG,           # residence (Thai Ministerial Regulation No. 6)
    "balcony_live_load": 150 * KG,
    "roof_sdl": 70 * KG,             # tiles + purlins (+ ceiling), per sloped area
    "roof_live_load": 30 * KG,       # pitched roof, per plan area
    "flat_roof_live_load": 100 * KG, # RC roof slab
    "wall_load": 180 * KG,           # half-brick wall, plastered, per m2 of wall
    "walls_on": "perimeter",         # 'perimeter' | 'all' | 'none'
    "support": "fixed",
    "footing": {"B": 1.2, "L": 1.2, "t": 0.4},
    "allowable_bearing": 100.0,
    "wind_pressure": 0.5,
    "seismic_cs": 0.0,
    "standard": "TH",
    "slab_model": "shell",
    "mesh_size": 1.0,
}

ROOF_TYPES = ("hip", "gable", "shed", "flat")
ROOM = set("#oO")
TOL = 1e-6


def _parse_plan(plan, n_storeys, nx, ny):
    """Bay maps per storey as lists of strings (row j = Y bay j, char i = X bay i)."""
    if plan is None:
        plan = []
    if isinstance(plan, str):
        plan = [blk for blk in re.split(r"\s*;\s*|\n\s*\n", plan.strip()) if blk.strip()]
    out = []
    for k in range(n_storeys):
        m = plan[k] if k < len(plan) else (out[-1] if out else ["#" * nx] * ny)
        if isinstance(m, str):
            m = [r for r in re.split(r"[/\n|]", m) if r.strip()]
        rows = []
        for r in m:
            r = r.strip().replace(" ", "")
            r = "".join("#" if c in "#xX1" else "o" if c in "oO" else "." for c in r)
            rows.append(r)
        if len(rows) != ny or any(len(r) != nx for r in rows):
            raise ValueError(f"Storey {k + 1}: the bay map must have {ny} rows (Y bays) of {nx} characters (X bays); "
                             f"got {len(rows)} rows of {[len(r) for r in rows]}")
        out.append(rows)
    for k, m in enumerate(out):
        if not any(c in ROOM for r in m for c in r):
            raise ValueError(f"Storey {k + 1} has no rooms in its bay map")
    return out


def _rectangles(bays):
    """Split a set of (i, j) bays into rectangles (greedy: widest run in X, then as many full rows as possible)."""
    left = set(bays)
    rects = []
    for j, i in sorted((j, i) for i, j in left):
        if (i, j) not in left:
            continue
        i1 = i
        while (i1 + 1, j) in left:
            i1 += 1
        j1 = j
        while all((ii, j1 + 1) in left for ii in range(i, i1 + 1)):
            j1 += 1
        for ii in range(i, i1 + 1):
            for jj in range(j, j1 + 1):
                left.discard((ii, jj))
        rects.append((i, i1 + 1, j, j1 + 1))   # grid index ranges [i0, i1] x [j0, j1]
    return rects


def _positions(a, b, grid, spacing):
    """Grid positions in [a, b] plus equal subdivisions of each stretch so no gap exceeds spacing."""
    pts = sorted({a, b, *[g for g in grid if a - TOL < g < b + TOL]})
    out = []
    for p, q in zip(pts[:-1], pts[1:]):
        m = max(1, math.ceil((q - p) / spacing - 1e-9))
        out += [p + (q - p) * k / m for k in range(m)]
    return out + [pts[-1]]


def _trib(pos):
    return [((pos[k] - pos[k - 1]) / 2 if k > 0 else 0.0) + ((pos[k + 1] - pos[k]) / 2 if k < len(pos) - 1 else 0.0)
            for k in range(len(pos))]


def _grid_index(name, names, what):
    name = str(name).strip().upper()
    if name not in names:
        raise ValueError(f"Unknown {what} grid line '{name}' (available: {', '.join(names)})")
    return names.index(name)


class _Members:
    """Members by end coordinates; nodes are made at the end, and members are split at every node on them."""

    def __init__(self):
        self.raw = []
        self.pts = {}   # key -> (xyz, level, grid)

    def point(self, xyz, level, grid=""):
        k = tuple(round(c, 6) for c in xyz)
        if k not in self.pts:
            self.pts[k] = (tuple(float(c) for c in xyz), level, grid)
        return k

    def add(self, prefix, a, b, section, etype, role, level, label, loads=(), mass_levels=None, **extra):
        if a == b:
            return
        self.raw.append({"prefix": prefix, "a": a, "b": b, "section": section, "type": etype, "role": role,
                         "level": level, "label": label, "loads": list(loads), "mass_levels": mass_levels, **extra})

    def build(self):
        keys = list(self.pts)
        P = np.array([self.pts[k][0] for k in keys])
        nodes, nid = [], {}
        for k in sorted(keys, key=lambda k: (self.pts[k][0][2], self.pts[k][0][1], self.pts[k][0][0])):
            xyz, lv, g = self.pts[k]
            nid[k] = f"N{len(nodes) + 1}"
            nodes.append({"id": nid[k], "x": xyz[0], "y": xyz[1], "z": xyz[2], "level": lv, "grid": g})
        elements, seen, counts = [], set(), {}
        for m in self.raw:
            A, B = np.array(self.pts[m["a"]][0]), np.array(self.pts[m["b"]][0])
            d = B - A
            L = float(np.linalg.norm(d))
            t = (P - A) @ d / (L * L)
            off = np.linalg.norm(P - A - np.outer(t, d), axis=1)
            on = [(float(t[q]), keys[q]) for q in np.nonzero((off < 1e-5) & (t > 1e-7) & (t < 1 - 1e-7))[0]]
            chain = [m["a"]] + [k for _, k in sorted(on)] + [m["b"]]
            for a, b in zip(chain[:-1], chain[1:]):
                key = (min(a, b), max(a, b))
                if key in seen:
                    continue
                seen.add(key)
                counts[m["prefix"]] = counts.get(m["prefix"], 0) + 1
                e = {"id": f"{m['prefix']}{counts[m['prefix']]}", "type": m["type"], "role": m["role"],
                     "i": nid[a], "j": nid[b], "section": m["section"], "level": m["level"], "label": m["label"]}
                e.update({k: v for k, v in m.items() if k not in ("prefix", "a", "b", "section", "type", "role",
                                                                  "level", "label", "loads", "mass_levels")})
                e["_loads"], e["_mass"] = m["loads"], m["mass_levels"]
                elements.append(e)
        return nodes, nid, elements


def generate_house(params: dict | None = None) -> dict:
    p = {**HOUSE_DEFAULTS, **(params or {})}
    xs, ys = _cum(p["x_spans"]), _cum(p["y_spans"])
    nx, ny = len(xs) - 1, len(ys) - 1
    H = [float(h) for h in p["story_heights"]]
    ns = len(H)
    if nx < 1 or ny < 1 or ns < 1:
        raise ValueError("A house needs at least one X span, one Y span and one storey")
    plan = _parse_plan(p.get("plan"), ns, nx, ny)
    xg = [str(i + 1) for i in range(nx + 1)]
    yg = list(string.ascii_uppercase[: ny + 1])
    fd = float(p.get("footing_depth") or 0.0)
    off = 1 if fd > 0 else 0
    zs = [0.0] + ([fd] if off else []) + [fd + z for z in _cum(H)[1:]]
    bot = lambda k: k - 1 + off          # level index of the floor of storey k (1-based)
    top = lambda k: k + off              # level index of the top of storey k
    for t in ("roof_type", "lower_roof_type"):
        if p[t] not in ROOF_TYPES:
            raise ValueError(f"Unknown {t.replace('_', ' ')} '{p[t]}'. Available: {', '.join(ROOF_TYPES)}")

    def room(k, i, j):
        return 1 <= k <= ns and 0 <= i < nx and 0 <= j < ny and plan[k - 1][j][i] in ROOM

    def room_from(k, i, j):
        return any(room(m, i, j) for m in range(k, ns + 1))

    def gname(gi, gj):
        return f"{yg[gj]}{xg[gi]}"

    # floating columns: grid point -> first storey that has the column
    float_from = {}
    for f in p.get("floating_columns") or []:
        mm = re.fullmatch(r"\s*([A-Za-z]+)\s*(\d+)\s*@\s*(\d+)\s*", str(f))
        if not mm:
            raise ValueError(f"Floating column '{f}': write it as grid point @ floor, e.g. B2@2")
        gj, gi = _grid_index(mm.group(1), yg, "Y"), _grid_index(mm.group(2), xg, "X")
        fl = int(mm.group(3))
        if not 2 <= fl <= ns:
            raise ValueError(f"Floating column '{f}': the floor must be 2 to {ns} (floor 1 stands on the footings)")
        float_from[(gi, gj)] = fl

    def has_col(k, gi, gj):
        if k < float_from.get((gi, gj), 1):
            return False
        return any(room_from(k, i, j) for i in (gi - 1, gi) for j in (gj - 1, gj))

    steel = STEEL_BY_STD.get(p["standard"], "S355")
    conc = p["column"].get("material", "C30/37")
    sections = {
        "COL": {**p["column"], "name": _sec_name(p["column"])},
        "B": {**p["beam"], "name": _sec_name(p["beam"])},
    }
    if off:
        sections["GB"] = {**p["ground_beam"], "name": "GB " + _sec_name(p["ground_beam"])}

    M = _Members()
    pt = lambda x, y, lv, gi=None, gj=None: M.point((x, y, zs[lv]), lv, gname(gi, gj) if gi is not None else "")

    # columns (and stub columns below the ground beams)
    footings = []
    for gi in range(nx + 1):
        for gj in range(ny + 1):
            if off and has_col(1, gi, gj):
                M.add("C", pt(xs[gi], ys[gj], 0, gi, gj), pt(xs[gi], ys[gj], 1, gi, gj), "COL", "column", "column", 1,
                      f"Stub column {gname(gi, gj)}", mass_levels=(None, 1))
            for k in range(1, ns + 1):
                if has_col(k, gi, gj):
                    M.add("C", pt(xs[gi], ys[gj], bot(k), gi, gj), pt(xs[gi], ys[gj], top(k), gi, gj), "COL", "column",
                          "column", top(k), f"Column {gname(gi, gj)} storey {k}", mass_levels=(bot(k), top(k)))
            if has_col(1, gi, gj):
                footings.append((gi, gj))

    # beam edges per level: x-edge (i, gj) from xs[i] to xs[i+1] on line ys[gj]; y-edge (gi, j)
    def bay_edges(i, j):
        return {("x", i, j), ("x", i, j + 1), ("y", i, j), ("y", i + 1, j)}

    edges = {}
    if off:
        edges[bot(1)] = set().union(*[bay_edges(i, j) for i in range(nx) for j in range(ny) if room_from(1, i, j)])
    for k in range(1, ns + 1):
        lv = top(k)
        edges.setdefault(lv, set())
        for i in range(nx):
            for j in range(ny):
                if room(k, i, j) or room(k + 1, i, j):
                    edges[lv] |= bay_edges(i, j)

    # walls stand on the beams at the floor of each storey
    wall_lines = {}   # (level, edge) -> load kN/m
    q_wall = float(p.get("wall_load") or 0.0)
    if q_wall and p.get("walls_on", "perimeter") != "none":
        for k in range(1, ns + 1):
            if bot(k) not in edges:
                continue   # storey 1 without ground beams: walls on the ground
            for i in range(nx):
                for j in range(ny):
                    if not room(k, i, j):
                        continue
                    nbr = {("x", i, j): (i, j - 1), ("x", i, j + 1): (i, j + 1), ("y", i, j): (i - 1, j),
                           ("y", i + 1, j): (i + 1, j)}
                    for ed, (a, b) in nbr.items():
                        if p["walls_on"] == "all" or not room(k, a, b):
                            wall_lines[(bot(k), ed)] = q_wall * H[k - 1]

    for lv, es in sorted(edges.items()):
        gb = off and lv == bot(1)
        for ed in sorted(es):
            d, a, b = ed
            if d == "x":
                A, B = pt(xs[a], ys[b], lv, a, b), pt(xs[a + 1], ys[b], lv, a + 1, b)
                lab = f"{yg[b]}{xg[a]}-{yg[b]}{xg[a + 1]}"
            else:
                A, B = pt(xs[a], ys[b], lv, a, b), pt(xs[a], ys[b + 1], lv, a, b + 1)
                lab = f"{yg[b]}{xg[a]}-{yg[b + 1]}{xg[a]}"
            loads = []
            w = wall_lines.get((lv, ed))
            if w:
                loads.append(("SDL", "line", w, f"Wall {p['wall_load'] / KG:.0f} kg/m² × {w / p['wall_load']:.2f} m high"))
            M.add("G" if gb else "B", A, B, "GB" if gb else "B", "beam", "main", lv,
                  f"{'Ground beam' if gb else 'Beam'} {lab} {_lvname(lv, off, ns)}", loads=loads, mass_levels=(lv,))

    # floating columns must stand on a beam that passes through the point
    for (gi, gj), fl in float_from.items():
        lv = bot(fl)
        es = edges.get(lv, set())
        through_x = ("x", gi - 1, gj) in es and ("x", gi, gj) in es
        through_y = ("y", gi, gj - 1) in es and ("y", gi, gj) in es
        if has_col(fl, gi, gj) and not (through_x or through_y):
            raise ValueError(f"Column {gname(gi, gj)} starts on floor {fl}, but no beam passes through "
                             f"{gname(gi, gj)} on that floor to carry it")

    # slabs
    slabs, slab_loads = [], []
    dens = MATERIALS.get(conc, {}).get("density", 25.0)

    def slab(c4, lv, label, kind):
        slabs.append({"id": f"S{len(slabs) + 1}", "corners": c4, "thickness": p["slab_thickness"], "density": dens,
                      "material": conc, "span_type": "auto", "level": lv, "label": label})
        slab_loads.append((slabs[-1]["id"], kind))

    def bay_corners(i, j, lv):
        return [pt(xs[i], ys[j], lv, i, j), pt(xs[i + 1], ys[j], lv, i + 1, j),
                pt(xs[i + 1], ys[j + 1], lv, i + 1, j + 1), pt(xs[i], ys[j + 1], lv, i, j + 1)]

    for k in range(1, ns + 1):
        if k == 1 and (not off or p.get("ground_slab", "suspended") != "suspended"):
            continue
        for i in range(nx):
            for j in range(ny):
                if room(k, i, j) and plan[k - 1][j][i] == "#":
                    slab(bay_corners(i, j, bot(k)), bot(k), f"Floor slab storey {k} bay {yg[j]}{xg[i]}", "floor")

    # roofs
    roof_secs = set()
    roofs_info = []
    for k in range(1, ns + 1):
        bays = [(i, j) for i in range(nx) for j in range(ny) if room(k, i, j) and not room(k + 1, i, j)]
        kind = p["roof_type"] if k == ns else p["lower_roof_type"]
        for (i0, i1, j0, j1) in _rectangles(bays):
            lv = top(k)
            if kind == "flat":
                for i in range(i0, i1):
                    for j in range(j0, j1):
                        slab(bay_corners(i, j, lv), lv, f"Roof slab storey {k} bay {yg[j]}{xg[i]}", "roof")
                roofs_info.append({"storey": k, "type": "flat", "bays": f"{xg[i0]}-{xg[i1]}/{yg[j0]}-{yg[j1]}"})
                continue
            info = _pitched_roof(M, p, kind, k, lv, (i0, i1, j0, j1), xs, ys, zs[lv], room, roof_secs, xg, yg)
            roofs_info.append(info)

    # balconies
    for bk in p.get("balconies") or []:
        _balcony(M, p, bk, xs, ys, xg, yg, zs, bot, ns, slab, pt, edges)

    if "RF" in roof_secs or "HP" in roof_secs or "RG" in roof_secs or "PO" in roof_secs:
        for sid, key, nm in (("RF", "rafter", "Rafter"), ("HP", "hip", "Hip rafter"), ("RG", "ridge_beam", "Ridge beam"),
                             ("PO", "post", "King post")):
            if sid in roof_secs:
                s = {**p[key], "material": steel}
                sections[sid] = {**s, "name": f"{nm} {_sec_name(s)}"}

    nodes, nid, elements = M.build()
    for s in slabs:
        s["corners"] = [nid[c] for c in s["corners"]]
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]]) for n in nodes}

    # supports
    supports = [{"node": nid[M.point((xs[gi], ys[gj], 0.0), 0)], "type": p["support"],
                 "footing": {**p["footing"], "type": "isolated", "label": f"Footing {gname(gi, gj)}"}} for gi, gj in footings]

    cases = [
        {"id": "DL", "name": "Dead load (self weight)", "type": "dead", "self_weight": True},
        {"id": "SDL", "name": "Superimposed dead load (finishes, walls, roof covering)", "type": "sdl"},
        {"id": "LL", "name": "Live load", "type": "live"},
    ]
    loads = []
    floor_ids = [s for s, kd in slab_loads if kd == "floor"]
    roof_ids = [s for s, kd in slab_loads if kd == "roof"]
    balc_ids = [s for s, kd in slab_loads if kd == "balcony"]
    if p["sdl"] and floor_ids + balc_ids:
        loads.append({"case": "SDL", "kind": "area", "slabs": floor_ids + balc_ids, "q": p["sdl"], "label": "Floor finishes"})
    if p["roof_sdl"] and roof_ids:
        loads.append({"case": "SDL", "kind": "area", "slabs": roof_ids, "q": p["roof_sdl"], "label": "Roof slab finishes"})
    if p["live_load"] and floor_ids:
        loads.append({"case": "LL", "kind": "area", "slabs": floor_ids, "q": p["live_load"], "label": "Floor live load"})
    if p["balcony_live_load"] and balc_ids:
        loads.append({"case": "LL", "kind": "area", "slabs": balc_ids, "q": p["balcony_live_load"], "label": "Balcony live load"})
    if p["flat_roof_live_load"] and roof_ids:
        loads.append({"case": "LL", "kind": "area", "slabs": roof_ids, "q": p["flat_roof_live_load"], "label": "Roof slab live load"})

    extra_mass = {}   # level -> kN (walls, roof covering)
    for e in elements:
        a, b = xyz[e["i"]], xyz[e["j"]]
        L = float(np.linalg.norm(b - a))
        cos = float(np.linalg.norm((b - a)[:2])) / L
        for case, how, q, label in e["_loads"]:
            w = q * cos if how == "plan" else q
            if abs(w) < 1e-12:
                continue
            loads.append({"case": case, "kind": "dist", "element": e["id"], "direction": [0, 0, -1],
                          "points": [[0, w], [1, w]], "relative": True, "label": label})
            if case == "SDL":
                if how == "line" and e["_mass"]:   # wall: half to the floor below, half to the floor above
                    lv = e["_mass"][0]
                    for l2 in (lv, lv + 1):
                        extra_mass[l2] = extra_mass.get(l2, 0.0) + w * L / 2
                elif e["_mass"]:
                    extra_mass[e["_mass"][0]] = extra_mass.get(e["_mass"][0], 0.0) + w * L

    ground = off  # level index at ground (ground beams), 0 without them
    if p["wind_pressure"]:
        cases.append({"id": "WX", "name": "Wind +X (simplified net pressure)", "type": "wind"})
        col_nodes = {}
        for e in elements:
            if e["type"] == "column" and e["role"] == "column":
                n = next(n for n in nodes if n["id"] == e["j"])
                col_nodes.setdefault(n["level"], []).append(n)
        for lv in range(ground + 1, len(zs)):
            h_trib = (zs[lv] - zs[lv - 1]) / 2 + ((zs[lv + 1] - zs[lv]) / 2 if lv + 1 < len(zs) else 0.0)
            for gj, y in enumerate(ys):
                on = [n for n in col_nodes.get(lv, []) if abs(n["y"] - y) < TOL]
                if not on:
                    continue
                w_trib = ((ys[gj] - ys[gj - 1]) / 2 if gj > 0 else 0) + ((ys[gj + 1] - ys[gj]) / 2 if gj < ny else 0)
                n = min(on, key=lambda n: n["x"])
                loads.append({"case": "WX", "kind": "nodal", "node": n["id"],
                              "values": [p["wind_pressure"] * h_trib * w_trib, 0, 0, 0, 0, 0],
                              "label": "Wind lumped facade load (simplified)"})
    if p["seismic_cs"]:
        cases.append({"id": "EX", "name": f"Seismic +X (ELF, Cs={p['seismic_cs']})", "type": "seismic"})
        W = _weights(elements, sections, xyz, slabs, nodes, p, extra_mass, len(zs))
        levels = [lv for lv in range(ground + 1, len(zs)) if W[lv] > 0]
        sum_wh = sum(W[lv] * (zs[lv] - zs[ground]) for lv in levels)
        V = p["seismic_cs"] * sum(W[lv] for lv in levels)
        for lv in levels:
            heads = sorted({e["j"] for e in elements if e["type"] == "column" and e["role"] == "column" and e["level"] == lv})
            Fk = V * W[lv] * (zs[lv] - zs[ground]) / sum_wh
            for n in heads:
                loads.append({"case": "EX", "kind": "nodal", "node": n, "values": [Fk / len(heads), 0, 0, 0, 0, 0],
                              "label": f"ELF storey force {_lvname(lv, off, ns)}"})

    for e in elements:
        e.pop("_loads", None)
        e.pop("_mass", None)

    case_ids = {c["id"] for c in cases}
    return {
        "name": "Generated house",
        "units": {"force": "kN", "length": "m"},
        "settings": {"standard": p["standard"], "allowable_bearing": p["allowable_bearing"],
                     "stress_limit_concrete": 0.6 * MATERIALS.get(conc, {}).get("fck", 24) * 1000,
                     "slab_model": p.get("slab_model", "shell"), "mesh_size": float(p.get("mesh_size", 1.0)),
                     "stress_limit_steel": 1000.0 * MATERIALS.get(steel, {}).get("fy", 245.0)},
        "grid": {"x": [{"name": n, "pos": v} for n, v in zip(xg, xs)],
                 "y": [{"name": n, "pos": v} for n, v in zip(yg, ys)],
                 "levels": [{"name": _lvname(k, off, ns), "z": z} for k, z in enumerate(zs)]},
        "materials": {k: v for k, v in MATERIALS.items()},
        "sections": sections,
        "nodes": nodes,
        "elements": elements,
        "slabs": slabs,
        "walls": [],
        "supports": supports,
        "load_cases": cases,
        "loads": loads,
        "combinations": default_combinations(p["standard"], case_ids),
        "roofs": roofs_info,
        "generator": p,
    }


def _lvname(lv, off, ns):
    if lv == 0:
        return "Base"
    k = lv - off + 1   # floor number (storey above)
    return "Roof" if k > ns else f"FL{k}"


def _pitched_roof(M, p, kind, k, lv, rect, xs, ys, ze, room, secs, xg, yg):
    """Steel rafters, hips, ridge beam and king posts over one rectangle of roof bays."""
    i0, i1, j0, j1 = rect
    X0, X1, Y0, Y1 = xs[i0], xs[i1], ys[j0], ys[j1]
    # sides that meet another room of this storey (the rest of the house or another part of the roof)
    side_blocked = {
        "-y": any(room(k, i, j0 - 1) for i in range(i0, i1)), "+y": any(room(k, i, j1) for i in range(i0, i1)),
        "-x": any(room(k, i0 - 1, j) for j in range(j0, j1)), "+x": any(room(k, i1, j) for j in range(j0, j1)),
    }
    ridge = p.get("ridge", "auto")
    if ridge == "auto":
        hits = [sd for sd, v in side_blocked.items() if v]
        if kind == "shed" and len(hits) == 1:
            ridge = "x" if hits[0][1] == "y" else "y"   # slope away from the higher part of the house
        else:
            ridge = "x" if X1 - X0 >= Y1 - Y0 - TOL else "y"
    # local axes: u along the ridge, v across it
    if ridge == "x":
        U0, U1, V0, V1, ug, vg = X0, X1, Y0, Y1, xs, ys
        P = lambda u, v, z: (u, v, z)
        side_of = {"v0": "-y", "v1": "+y", "u0": "-x", "u1": "+x"}
    else:
        U0, U1, V0, V1, ug, vg = Y0, Y1, X0, X1, ys, xs
        P = lambda u, v, z: (v, u, z)
        side_of = {"v0": "-x", "v1": "+x", "u0": "-y", "u1": "+y"}
    blocked = lambda sd: side_blocked[side_of[sd]]

    free = {s: not blocked(s) for s in ("v0", "v1", "u0", "u1")}
    t = math.tan(math.radians(float(p["roof_pitch"])))
    o = float(p.get("overhang") or 0.0)
    s_max = max(0.2, float(p.get("rafter_spacing") or 1.0))
    lvl = lv + 1
    node = lambda u, v, z: M.point(P(u, v, z), lvl)
    base = lambda u, v: M.point(P(u, v, ze), lv)
    q_sdl, q_ll = float(p.get("roof_sdl") or 0.0), float(p.get("roof_live_load") or 0.0)
    where = f"storey {k} roof {xg[i0]}-{xg[i1]}/{yg[j0]}-{yg[j1]}"

    def rafter(a, b, trib, label, sec="RF", prefix="R"):
        secs.add(sec)
        loads = []
        if q_sdl:
            loads.append(("SDL", "slope", q_sdl * trib, f"Roof covering {q_sdl / KG:.0f} kg/m² × {trib:.2f} m (sloped area, assumed)"))
        if q_ll:
            loads.append(("LL", "plan", q_ll * trib, f"Roof live {q_ll / KG:.0f} kg/m² × {trib:.2f} m (plan area)"))
        M.add(prefix, a, b, sec, "beam", "rafter", lvl, f"{label} ({where})", loads=loads, mass_levels=(lv,))

    upos = _positions(U0, U1, ug, s_max)
    utrib = _trib(upos)
    info = {"storey": k, "type": kind, "bays": f"{xg[i0]}-{xg[i1]}/{yg[j0]}-{yg[j1]}", "ridge": ridge, "pitch": p["roof_pitch"]}

    if kind == "shed":
        if free["v0"] and not free["v1"]:
            lo, hi = V0, V1
        elif free["v1"] and not free["v0"]:
            lo, hi = V1, V0
        else:
            lo, hi = V0, V1
        sgn = 1 if hi > lo else -1
        supp = [v for v in sorted(vg, key=lambda v: abs(v - lo)) if min(lo, hi) - TOL < v < max(lo, hi) + TOL]
        zv = lambda v: ze + abs(v - lo) * t
        for u, tr in zip(upos, utrib):
            chain = [base(u, lo)] + [node(u, v, zv(v)) for v in supp[1:]]
            for a, b in zip(chain[:-1], chain[1:]):
                rafter(a, b, tr, "Rafter")
            if o and free["v0" if lo == V0 else "v1"]:
                rafter(node(u, lo - sgn * o, ze - o * t), base(u, lo), tr, "Rafter overhang")
            if o and free["v1" if lo == V0 else "v0"]:
                rafter(node(u, hi, zv(hi)), node(u, hi + sgn * o, zv(hi) + o * t), tr, "Rafter overhang")
        for v in supp[1:]:
            secs.update({"RG", "PO"})
            M.add("P", node(U0, v, zv(v)), node(U1, v, zv(v)), "RG", "beam", "purlin", lvl,
                  f"Roof beam on posts ({where})", mass_levels=(lv,))
            for u in [g for g in ug if U0 - TOL < g < U1 + TOL]:
                M.add("K", base(u, v), node(u, v, zv(v)), "PO", "column", "post", lvl, f"Post ({where})", mass_levels=(lv,))
        info["high_side"] = ("+" if sgn > 0 else "-") + ("y" if ridge == "x" else "x")
        return info

    b = (V1 - V0) / 2
    Vm, zr = (V0 + V1) / 2, ze + b * t
    hip0 = kind == "hip" and free["u0"]
    hip1 = kind == "hip" and free["u1"]
    Ur0, Ur1 = U0 + (b if hip0 else 0.0), U1 - (b if hip1 else 0.0)
    if Ur0 > Ur1:
        Ur0 = Ur1 = (U0 + U1) / 2 if hip0 and hip1 else (Ur1 if hip0 else Ur0)
    info["ends"] = ["hip" if hip0 else "gable", "hip" if hip1 else "gable"]

    def hip_pt(end, half, s):
        """Point at fraction s (0 eave corner .. 1 ridge end) on the hip of end u0/u1, side v0/v1."""
        Uc, Ur = (U0, Ur0) if end == 0 else (U1, Ur1)
        Vc = V0 if half == 0 else V1
        return Uc + s * (Ur - Uc), Vc + s * (Vm - Vc), ze + s * b * t

    for side, Vs, sg in ((0, V0, -1), (1, V1, 1)):
        for u, tr in zip(upos, utrib):
            if hip0 and u < Ur0 - TOL:
                if u < U0 + TOL:
                    continue
                top_ = node(*hip_pt(0, side, (u - U0) / (Ur0 - U0)))
            elif hip1 and u > Ur1 + TOL:
                if u > U1 - TOL:
                    continue
                top_ = node(*hip_pt(1, side, (U1 - u) / (U1 - Ur1)))
            else:
                top_ = node(u, Vm, zr)
            rafter(base(u, Vs), top_, tr, "Rafter" if top_ and (Ur0 - TOL <= u <= Ur1 + TOL) else "Jack rafter")
            if o and free[f"v{side}"]:
                rafter(node(u, Vs + sg * o, ze - o * t), base(u, Vs), tr, "Rafter overhang")
    for end, Ue, ur, sg in ((0, U0, Ur0, -1), (1, U1, Ur1, 1)):
        if not (hip0 if end == 0 else hip1):
            continue
        span_u = abs(ur - Ue)
        t_end = b * t / span_u if span_u > TOL else t
        vpos = _positions(V0, V1, vg, s_max)
        for v, tr in zip(vpos, _trib(vpos)):
            if v < V0 + TOL or v > V1 - TOL:
                continue
            s = min(v - V0, V1 - v) / b
            top_ = node(*hip_pt(end, 0 if v <= Vm + TOL else 1, s)) if s < 1 - TOL else node(ur, Vm, zr)
            rafter(base(Ue, v), top_, tr, "Jack rafter" if s < 1 - TOL else "Hip end rafter")
            if o and free[f"u{end}"]:
                rafter(node(Ue + sg * o, v, ze - o * t_end), base(Ue, v), tr, "Rafter overhang")
        for half, Vc, sv in ((0, V0, -1), (1, V1, 1)):
            secs.add("HP")
            M.add("H", base(Ue, Vc), node(ur, Vm, zr), "HP", "beam", "rafter", lvl, f"Hip rafter ({where})",
                  mass_levels=(lv,))
            if o and free[f"u{end}"] and free[f"v{half}"]:
                M.add("H", node(Ue + sg * o, Vc + sv * o, ze - o * t), base(Ue, Vc), "HP", "beam", "rafter", lvl,
                      f"Hip rafter overhang ({where})", mass_levels=(lv,))
    if Ur1 > Ur0 + TOL:
        secs.add("RG")
        M.add("P", node(Ur0, Vm, zr), node(Ur1, Vm, zr), "RG", "beam", "purlin", lvl, f"Ridge beam ({where})",
              mass_levels=(lv,))
    for u in [g for g in ug if Ur0 - TOL < g < Ur1 + TOL]:
        secs.add("PO")
        M.add("K", base(u, Vm), node(u, Vm, zr), "PO", "column", "post", lvl, f"King post ({where})", mass_levels=(lv,))
    return info


def _balcony(M, p, bk, xs, ys, xg, yg, zs, bot, ns, slab, pt, edges):
    fl = int(bk.get("floor", 2))
    if not 1 <= fl <= ns + 1:
        raise ValueError(f"Balcony floor {fl}: must be 1 to {ns + 1}")
    lv = bot(fl) if fl <= ns else bot(ns) + 1
    if lv not in edges:
        raise ValueError(f"Balcony on floor {fl}: that floor has no beams (no ground beams)")
    line = str(bk.get("line", "A")).strip().upper()
    depth = float(bk.get("depth", 1.5))
    if abs(depth) < 0.1:
        raise ValueError("Balcony depth must be at least 0.1 m")
    if line in yg:   # line along X at y = ys[j]
        gj = yg.index(line)
        a, b = sorted((_grid_index(bk.get("from", xg[0]), xg, "X"), _grid_index(bk.get("to", xg[-1]), xg, "X")))
        pts = [(xs[i], ys[gj], i, gj) for i in range(a, b + 1)]
        tip = lambda x, y: (x, y + depth)
        need = [("x", i, gj) for i in range(a, b)]
    else:
        gi = _grid_index(line, xg, "X or Y")
        a, b = sorted((_grid_index(bk.get("from", yg[0]), yg, "Y"), _grid_index(bk.get("to", yg[-1]), yg, "Y")))
        pts = [(xs[gi], ys[j], gi, j) for j in range(a, b + 1)]
        tip = lambda x, y: (x + depth, y)
        need = [("y", gi, j) for j in range(a, b)]
    if b <= a:
        raise ValueError(f"Balcony on line {line}: 'from' and 'to' must be different grid lines")
    missing = [e for e in need if e not in edges[lv]]
    if missing:
        raise ValueError(f"Balcony on line {line}, floor {fl}: there is no beam along that line on that floor for "
                         "the whole length, so nothing carries the cantilevers")
    name = f"Balcony floor {fl} line {line}"
    tips = []
    for x, y, gi, gj in pts:
        tx, ty = tip(x, y)
        t_ = M.point((tx, ty, zs[lv]), lv)
        tips.append(t_)
        M.add("B", pt(x, y, lv, gi, gj), t_, "B", "beam", "main", lv, f"{name} cantilever beam", mass_levels=(lv,))
    for (x, y, gi, gj), (x2, y2, gi2, gj2), t1, t2 in zip(pts[:-1], pts[1:], tips[:-1], tips[1:]):
        M.add("B", t1, t2, "B", "beam", "main", lv, f"{name} edge beam", mass_levels=(lv,))
        slab([pt(x, y, lv, gi, gj), pt(x2, y2, lv, gi2, gj2), t2, t1] if depth > 0 else
             [pt(x, y, lv, gi, gj), t1, t2, pt(x2, y2, lv, gi2, gj2)], lv, f"{name} slab", "balcony")


def _weights(elements, sections, xyz, slabs, nodes, p, extra_mass, nlev):
    W = [0.0] * nlev
    for e in elements:
        s = sections[e["section"]]
        w = section_properties(s).A * MATERIALS.get(s.get("material", ""), {"density": 25.0})["density"]
        L = float(np.linalg.norm(xyz[e["j"]] - xyz[e["i"]]))
        ml = e.get("_mass") or (e["level"],)
        ml = [m for m in ml if m is not None]
        for m in ml:
            if 0 < m < nlev:
                W[m] += w * L / len(ml)
    for s in slabs:
        c = [xyz[n] for n in s["corners"]]
        area = 0.5 * float(np.linalg.norm(np.cross(c[2] - c[0], c[3] - c[1])))
        W[s["level"]] += area * (s["thickness"] * s["density"] + (p["sdl"] or 0.0))
    for lv, w in extra_mass.items():
        if 0 < lv < nlev:
            W[lv] += w
    return W
