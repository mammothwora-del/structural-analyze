"""Bar detailing by ACI 318-95 (EIT 1008-38): development, hooks and laps, beam lines and column stacks of a model, and the
check that the bars at the end of a beam line fit into the member they end in.

Lengths are in mm, rounded up to 10 mm. ``fc``, ``fy`` in ksc as in rc_design.py.

Calculated here:
  * tension development ld (12.2.2, bars with at least minimum stirrups or ties, clear spacing and cover >= db), top bars with
    more than 300 mm of concrete below x 1.3 (12.2.4), Class B lap 1.3 ld (12.15), compression lap (12.16.1);
  * hooked bars: ldh (12.5) times As required / As provided at the face of the support (12.5.3.4), at least 8 db and 150 mm.
    The reductions for side cover and ties around the hook (0.7 and 0.8) are not used (conservative);
  * bends and hook tails (7.1, 7.2).
Not checked here: 12.11.2 (bottom bars of frames that carry wind or earthquake anchored for fy), joint shear, seismic detailing (see ductile.py). For
frames with seismic details (ductile.py) the hooks of beams in columns are those for the full fy.
"""
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np

from .footing_design import ld_compression, ld_hook, ld_straight
from .rc_design import BARS, GRADES, KGF_PER_KN, as_required
from .rc_quantities import HOOK_MIN

TOL = 0.02
TOP_CAST = 0.30          # m of fresh concrete below a horizontal bar that makes it a top bar (12.2.4)
FIRST_STIRRUP = 50       # mm from the face of the support (practice)
KSC_PSI = 14.2233


def up(mm: float, step: int = 10) -> int:
    return int(math.ceil(mm / step - 1e-6)) * step


def bend_diameter(bar: str, tie=False) -> int:
    """Inside bend diameter, mm: 7.2.1 (6 db up to 25 mm, 8 db above), 7.2.2 (4 db for ties and stirrups up to 16 mm)."""
    db = BARS[bar][0] * 10
    return int(round((4 if tie and db <= 16 else 6 if db <= 25 else 8) * db))


def lap_compression(bar: str, fc: float, fy: float) -> float:
    """12.16.1 (cm): 0.0005 fy db (psi) up to 60 ksi, (0.0009 fy - 24) db above, one third more below 3000 psi, >= 30 cm."""
    db, f = BARS[bar][0], fy * KSC_PSI
    L = (0.0005 * f if f <= 60000 else 0.0009 * f - 24) * db
    return max(L * (4 / 3 if fc * KSC_PSI < 3000 else 1.0), 30.0)


def lengths(bar: str, fc: float, fy: float) -> dict:
    """All detailing lengths of one bar size, mm."""
    db, ld = BARS[bar][0] * 10, ld_straight(bar, fc, fy) * 10
    top = 1.3 * ld
    return {"bar": bar, "db": db, "ld": up(ld), "ld_top": up(top), "ldh": up(ld_hook(bar, fc, fy) * 10), "lap": up(1.3 * ld),
            "lap_top": up(1.3 * top), "ldc": up(ld_compression(bar, fc, fy) * 10), "lap_c": up(lap_compression(bar, fc, fy) * 10),
            "bend": bend_diameter(bar), "tail90": up(12 * db), "tail180": up(max(4 * db, 65.0), 5)}


def tie_hook(bar: str) -> dict:
    db = BARS[bar][0] * 10
    return {"bar": bar, "db": db, "bend": bend_diameter(bar, True), "tail135": up(max(6 * db, HOOK_MIN * 1000), 5)}


def split_set(text) -> tuple[int, str]:
    """'4-DB16 (2 layers)' -> (4, 'DB16')."""
    n, b = str(text).split(" ")[0].split("-")
    return int(n), b


# ------------------------------------------------------------------------------------------------------------- beam lines
class Line:
    """Concrete beams end to end on one straight line at one level, from the first support to the last."""

    def __init__(self, members, d, p0):
        self.members, self.d, self.p0 = members, d, p0                     # in order; unit direction; point on the line, z included
        self.s = [(float(m.a @ d), float(m.b @ d)) for m in members]
        self.z = float(p0[2])
        self.supports: list[dict] = []                                     # pos, w (along the line), col, name, node
        self.crossing: list[dict] = []
        self.spans: list[dict] = []
        self.ends: list[dict] = []

    @property
    def axis(self):
        """0 / 1 when the line runs along X / Y, else None."""
        return 0 if abs(self.d[0]) > 0.9999 else 1 if abs(self.d[1]) > 0.9999 else None

    @property
    def offset(self):
        return float(self.p0[1 - self.axis])


def _along(m, d) -> float:
    """Size of a column across its plan outline in direction d (face to face through the centre), m."""
    out = [float(np.dot(np.asarray(p) - m.a[:2], d[:2])) for p in m.plan_outline()]
    return max(out) - min(out)


def beam_lines(ctx) -> list[Line]:
    """All lines of level concrete beams of the drawing context (drawing_views.Ctx), with supports and clear spans."""
    by: OrderedDict = OrderedDict()
    for m in ctx.members:
        if m.rc and m.type == "beam" and m.horiz:
            d = (m.b - m.a) / m.L
            k = next((v for v in d if abs(v) > 1e-6), 1.0)
            d = d if k > 0 else -d
            p0 = m.a - (m.a @ d) * d
            by.setdefault((tuple(np.round(d, 3) + 0.0), tuple(np.round(p0, 2) + 0.0)), []).append((m, d, p0))
    at: dict = {}
    for m in ctx.members:
        for n in (m.i, m.j):
            at.setdefault(n, []).append(m)
    out = []
    for seg in by.values():
        d, p0 = seg[0][1], seg[0][2]
        ms = sorted((s[0] for s in seg), key=lambda m: min(m.a @ d, m.b @ d))
        run = [ms[0]]
        for m in ms[1:] + [None]:
            if m is not None and min(m.a @ d, m.b @ d) - max(run[-1].a @ d, run[-1].b @ d) < TOL:
                run.append(m)
                continue
            out.append(_line(run, d, p0, at))
            run = [m]
    return out


def _line(ms, d, p0, at) -> Line:
    ln = Line(ms, d, p0)
    nodes = []
    for m in ms:
        nodes += [m.i, m.j] if m.a @ d < m.b @ d else [m.j, m.i]
    nodes = list(dict.fromkeys(nodes))
    pos = {}
    for m in ms:
        pos[m.i], pos[m.j] = float(m.a @ d), float(m.b @ d)
    for k, n in enumerate(nodes):
        here = [m for m in ms if n in (m.i, m.j)]
        depth = max(m.depth for m in here)
        cols = [m for m in at[n] if m.col]
        cross = [m for m in at[n] if m.type == "beam" and m.rc and m.horiz and m not in ms]
        last = k in (0, len(nodes) - 1)
        if cols:
            c = max(cols, key=lambda m: _along(m, d))
            ln.supports.append({"pos": pos[n], "w": _along(c, d), "col": c, "node": n, "name": c.mark, "below": any(min(m.a[2], m.b[2]) < p0[2] - TOL for m in cols),
                                "above": any(max(m.a[2], m.b[2]) > p0[2] + TOL for m in cols)})
        elif cross:
            c = max(cross, key=lambda m: m.depth)
            it = {"pos": pos[n], "w": c.width, "col": None, "beam": c, "node": n, "name": c.mark}
            (ln.supports if last or c.depth > depth + 1e-6 else ln.crossing).append(it)
    lo, hi = ln.lo, ln.hi = min(min(s) for s in ln.s), max(max(s) for s in ln.s)
    sp = ln.supports                                                          # free (cantilever) end at the start / finish
    ln.free = (not sp or sp[0]["pos"] > lo + TOL, not sp or sp[-1]["pos"] < hi - TOL)
    pts = ([(lo, 0.0)] if ln.free[0] else []) + [(s["pos"], s["w"]) for s in ln.supports] + ([(hi, 0.0)] if ln.free[1] else [])
    for (a, wa), (b, wb) in zip(pts, pts[1:]):
        inside = [m for m in ms if min(m.a @ d, m.b @ d) > a - TOL and max(m.a @ d, m.b @ d) < b + TOL]
        parts: list = []
        for m in inside:                                                      # stretches with one set of bars
            x0, x1 = sorted((float(m.a @ d), float(m.b @ d)))
            if parts and parts[-1]["m"].label == m.label and parts[-1]["m"].depth == m.depth:
                parts[-1]["b"] = x1
                parts[-1]["ms"].append(m)
            else:
                parts.append({"a": x0, "b": x1, "m": m, "ms": [m]})
        if parts:
            parts[0]["a"], parts[-1]["b"] = a + wa / 2, b - wb / 2
        ln.spans.append({"a": a + wa / 2, "b": b - wb / 2, "ca": a, "cb": b, "parts": parts})
    return ln


# ------------------------------------------------------------------------------------------------------ anchorage at the ends
def _end_demand(ctx, m, node, face, combos) -> dict | None:
    """Largest moments (kN*m, bottom / top tension) and torsion (kN*m) of member m at ``face`` metres from its end ``node``."""
    cases = ctx.ds.get("res", {}).get("cases", {})
    out = {"bottom": 0.0, "top": 0.0, "T": 0.0}
    found = False
    for _, fac in combos:
        My, T, x = None, None, None
        for case, f in fac.items():
            s = cases.get(case, {}).get("elements", {}).get(m.id)
            if s is None:
                continue
            x = np.asarray(s["x"], float)
            My = f * np.asarray(s["My"], float) + (0 if My is None else My)
            T = f * np.asarray(s["T"], float) + (0 if T is None else T)
        if x is None:
            continue
        found = True
        at = x[0] + face if node == m.i else x[-1] - face
        v = float(np.interp(at, x, My))
        out["bottom"], out["top"] = max(out["bottom"], -v), max(out["top"], v)
        out["T"] = max(out["T"], abs(float(np.interp(at, x, T))))
    return out if found else None


def hook_need(bar: str, fc: float, fy: float, ratio: float) -> float:
    """ldh (mm) for bars stressed to ``ratio`` of fy at the critical section."""
    db = BARS[bar][0]
    return 10 * max(ld_hook(bar, fc, fy) * min(max(ratio, 0.0), 1.0), 8 * db, 15.0)


def end_anchorage(ctx, lines: list[Line]) -> list[dict]:
    """The bars of every supported line end: hook length needed and the room for it. ``status``: ok / short / None (no analysis
    results or no designed bars). Results are also stored in ``line.ends``."""
    from .steel_design import design_combinations
    combos, _ = design_combinations(ctx.model)
    types = {t["name"]: t for t in (ctx.types or {}).get("beams", [])}
    colt = {t["name"]: t for t in (ctx.types or {}).get("columns", [])}
    o = (ctx.ds.get("rc") or {}).get("options") or {}
    fy, fyt = GRADES[o.get("main_grade", "SD40")], GRADES[o.get("tie_grade", "SR24")]
    cover = float(o.get("cover", 0.04)) * 1000
    out = []
    for ln in lines:
        ln.ends = []
        for side in (0, 1):
            if ln.free[side] or not ln.supports:
                ln.ends.append(None)
                continue
            sp = ln.supports[-side]
            m = next((q for q in ln.members if sp["node"] in (q.i, q.j)), None)
            t = types.get(m.mark) if m is not None and not m.ng else None
            tie = (colt.get(sp["name"]) or types.get(sp["name"]) or {}).get("rebar", {}).get("tie_bar", o.get("stirrup", "RB9"))
            rc_support = sp["col"] is None or sp["col"].rc
            avail = sp["w"] * 1000 - cover - BARS[tie][0] * 10 if rc_support else 0.0
            it = {"line": ln, "side": side, "support": sp, "mark": m.mark if m is not None else "", "avail": avail, "need": {}, "status": None,
                  "tie": tie, "rc_support": rc_support}
            dm = _end_demand(ctx, m, sp["node"], min(sp["w"] / 2, 0.45 * m.L), combos) if t else None
            if dm:
                it["need"], it["bars"] = _end_needs(t, dm, fy, fyt)
                if t.get("ductile") and sp["col"] is not None and rc_support:       # earthquake frames: for the full fy, inside the bars of the column
                    from .ductile import hook_length
                    it["need"] = {f: max(0.7 * v, 80 * BARS[split_set(t["rebar"][f])[1]][0], 150.0) if f == "side" else hook_length(split_set(t["rebar"][f])[1], t["fc"], fy, t["ductile"]["level"])[0] * 10
                                  for f, v in it["need"].items()}
                    ct = colt.get(sp["name"])
                    it["avail"] = avail = avail - (BARS[split_set(ct["rebar"]["bars"])[1]][0] * 10 if ct else 0.0)
                it["status"] = "ok" if rc_support and all(v <= avail + 0.5 for v in it["need"].values()) else "short"
            ln.ends.append(it)
            out.append(it)
    return out


def _end_needs(t: dict, dm: dict, fy: float, fyt: float):
    rb, fc = t["rebar"], t["fc"]
    b, h, c = t["b"] * 100, t["h"] * 100, t["cover"] * 100
    ds = BARS[rb["tie_bar"]][0]
    x1, y1 = b - 2 * c - ds, h - 2 * c - ds
    ph = 2 * (x1 + y1)
    tor = next((k for k in t["checks"] if k["id"] == "torsion_long"), None) if rb.get("torsion") else None
    Al = float(tor["detail"]["Al req (cm2)"]) * min(dm["T"] / max(t["demands"]["Tu"], 1e-9), 1.0) if tor else 0.0
    need, bars = {}, {}
    sides = split_set(rb["side"]) if rb.get("side") else None
    face_al = Al * x1 / ph if sides else Al / 2
    for face in ("top", "bottom"):
        n, bar = split_set(rb[face])
        d = max(h - c - ds - BARS[bar][0] / 2 - (0.0 if rb[f"{face}_layers"] == 1 else 2.5), 0.5 * h)
        As = as_required(dm[face] * KGF_PER_KN * 100, b, d, fc, fy) if dm[face] > 0 else 0.0
        need[face] = hook_need(bar, fc, fy, (As + face_al) / (n * BARS[bar][1]))
        bars[face] = f"{n}-{bar}"
    if sides:
        n, bar = sides
        need["side"] = hook_need(bar, fc, fy, Al * 2 * y1 / ph / (2 * n * BARS[bar][1]))
        bars["side"] = f"{n}-{bar}"
    return need, bars


def anchorage_points(ends: list[dict]) -> list[str]:
    """Line ends whose bars do not fit, one line per beam type and support size, for the first sheet."""
    seen: OrderedDict = OrderedDict()
    for e in ends:
        if e["status"] != "short":
            continue
        sp = e["support"]
        what = f"column {sp['name']}" if sp["col"] is not None else f"beam {sp['name']}"
        seen.setdefault((e["mark"], what, round(sp["w"] * 1000), e["rc_support"]), []).append(max(e["need"].values()))
    out = []
    for (mark, what, w, rc), v in seen.items():
        ends_ = f"{len(v)} end{'s' if len(v) > 1 else ''}"
        if rc:
            a = next(e for e in ends if e["status"] == "short" and e["mark"] == mark and round(e["support"]["w"] * 1000) == w)["avail"]
            out.append(f"Bar anchorage, beam {mark} ({ends_} at {what}, {w} mm deep): hooks need up to {up(max(v))} mm, {a:.0f} mm available")
        else:
            out.append(f"Bar anchorage, beam {mark} ({ends_} at steel {what}): NOT DESIGNED")
    return out


# --------------------------------------------------------------------------------------------------------- column stacks
def column_stacks(ctx) -> list[dict]:
    """Concrete columns above each other, equal stacks together: {"parts": [{"m", "z0", "z1", "beam": depth at the
    top}] bottom to top, "at": [(x, y)], "nodes": [foot nodes], "footing": group or None, "beam_foot": depth at the foot}."""
    by: OrderedDict = OrderedDict()
    for m in ctx.members:
        if m.col and m.rc:
            by.setdefault((round(float(m.a[0]), 2), round(float(m.a[1]), 2)), []).append(m)
    out: OrderedDict = OrderedDict()
    beams: dict = {}
    for m in ctx.members:
        if m.rc and m.type == "beam" and m.horiz:
            for n in (m.i, m.j):
                beams[n] = max(beams.get(n, 0.0), m.depth)
    for xy, ms in by.items():
        ms = sorted(ms, key=lambda m: min(m.a[2], m.b[2]))
        run = [ms[0]]
        for m in ms[1:] + [None]:
            if m is not None and min(m.a[2], m.b[2]) - max(run[-1].a[2], run[-1].b[2]) < TOL:
                run.append(m)
                continue
            lo = [q.i if q.a[2] < q.b[2] else q.j for q in run]
            hi = [q.j if q.a[2] < q.b[2] else q.i for q in run]
            parts: list = []                                                  # storeys: from one joint with concrete beams to the next
            for q, h in zip(run, hi):
                z0, z1, dep = float(min(q.a[2], q.b[2])), float(max(q.a[2], q.b[2])), float(beams.get(h, 0.0))
                if parts and not parts[-1]["beam"] and parts[-1]["m"].label == q.label:
                    parts[-1].update(z1=z1, beam=dep)
                else:
                    parts.append({"m": q, "z0": z0, "z1": z1, "beam": dep})
            ft = ctx.footing.get(lo[0]) or ctx.on_strip.get(lo[0])
            key = tuple((q["m"].label, q["m"].sid, round(q["z0"], 2), round(q["z1"], 2), round(q["beam"], 3)) for q in parts)
            it = out.setdefault((key, (ft or {}).get("name")), {"parts": parts, "at": [], "nodes": [], "footing": ft, "beam_foot": beams.get(lo[0], 0.0)})
            it["at"].append(xy)
            it["nodes"].append(lo[0])
            run = [m]
    return list(out.values())


__all__ = ["lengths", "tie_hook", "lap_compression", "bend_diameter", "beam_lines", "end_anchorage", "anchorage_points",
           "column_stacks", "hook_need", "split_set", "up", "Line"]
