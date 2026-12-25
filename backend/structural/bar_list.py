"""Bar cut list of the reinforced concrete work (รายการตัดดัดเหล็กเสริม, bar bending schedule) and the plan for cutting it from stock bars.

Every bar of the finished designs as it is cut and bent: mark, size, shape with outside dimensions, cut length, number, weight. Nothing is designed
here. Numbers of bars, stirrups and ties are those of the quantity take-off (rc_quantities.py); the lengths are not node to node as there but
those of the standard details of the drawing set (drawing_rc.py):

  * beams, line by line (BL-1 ... of the drawings): bars run through the supports; where the bars change, each runs Ld past the far face of the
    support or the point of change; bottom bars that meet a shallower beam and all bars at the ends of a line are hooked at the far side;
  * columns, stack by stack (CL-1 ...): from a 90-degree hook on the mat of the footing to a hook under the top, a lap at mid-height of every storey;
  * a bar longer than the stock bar is lapped (Class B, 1.3 Ld): top bars of beams in the middle third, bottom bars at the supports, frames with
    seismic hoops outside 2h, columns in the middle half of the storey;
  * footings, walls, slabs and stairs: lengths of their detail drawings; a top bar over an inner slab edge is one bar for both panels.

Hooks and bends by ACI 318-95 (EIT 1008-38) 7.1 and 7.2, cut lengths along the centre line of the bar (bar_shapes.py). The plan buys the least length
of the stock bars the user can get (bar_cutting.py).
"""
from __future__ import annotations

import math
from collections import Counter, OrderedDict, defaultdict, deque

import numpy as np

from . import bar_shapes as S
from .bar_cutting import cutting_plan
from .detailing import TOP_CAST, beam_lines, column_stacks, end_anchorage, lengths
from .drawing_rc import _grid_name, group_lines, line_place
from .drawing_views import Ctx
from .member_draw import column_ties
from .rc_design import BARS, GRADES, KSC_PER_MPA, hoop_grade
from .rc_quantities import (CATS, GAP, GRADE_OF, KG_M, STOCK, Geometry, _set, beam_bars, column_bars, count, designs, footing_bars, hook, rc_quantities,
                            slab_bars, stair_bars, strip_bars, wall_bars)
from .slab_design import Panel, _overlap
from .wall_footing import wall_footing_nodes

DEFAULTS = {
    "stock": {"all": [STOCK]},       # m, stock bars that can be bought: for every size, and for single sizes, e.g. {"all": [10], "DB25": [10, 12]}
    "laps": "drawn",                 # columns: "drawn" = a lap in every storey, "long" = only where the stock bar ends
    "round": 10,                     # mm, cut lengths are rounded up to this
    "group": "all",                  # cut the whole job together or every kind of work and floor by itself ("phase")
    "keep": 1.0,                     # m, an offcut of at least this length is kept for later use
    "include_failing": False,
}
FIRST = {"footing": 1, "ground_beam": 2, "column": 3, "beam": 4, "slab": 5, "stair": 6, "wall": 7}      # first digit of the bar marks
TOL = 1e-6


def options(o: dict | None) -> dict:
    o = {**DEFAULTS, **{k: v for k, v in (o or {}).items() if k in DEFAULTS and v is not None}}
    stock = {}
    for k, v in (o["stock"] or {}).items():
        if k != "all" and k not in BARS:
            raise ValueError(f"bar cut list: unknown bar size {k!r}")
        vs = sorted({round(float(x), 3) for x in (v if isinstance(v, (list, tuple)) else [v]) if x not in (None, "")})
        if any(not (math.isfinite(x) and 3 <= x <= 18) for x in vs):
            raise ValueError("bar cut list: stock lengths must be between 3 and 18 m")
        if vs:
            stock[k] = vs
    o["stock"] = {"all": [STOCK], **stock}
    if o["laps"] not in ("drawn", "long") or o["group"] not in ("all", "phase"):
        raise ValueError("bar cut list: laps must be 'drawn' or 'long', group 'all' or 'phase'")
    o["round"], o["keep"] = int(o["round"]), float(o["keep"])
    if o["round"] not in (1, 5, 10, 20, 50) or not 0 < o["keep"] <= 18:
        raise ValueError("bar cut list: round must be 1, 5, 10, 20 or 50 mm and keep more than 0")
    o["include_failing"] = bool(o["include_failing"])
    return o


# --------------------------------------------------------------------------------------------------------------------- pieces of a long bar
def split(bar, x0, x1, leg0, leg1, most, lap, zones=None) -> tuple[list[tuple], int]:
    """Cut the bar from x0 to x1 (outer faces, m) with 90-degree legs at its ends into pieces no longer than ``most``, lapped by ``lap``. ``zones``:
    stretches [(a, b)] where laps belong; a lap is as far along as the stock bar and the zones allow. Returns [(from, to, leg, leg)] and the
    number of laps outside the zones."""
    room = lambda a, b: math.floor((most - S.hook_extra(bar, a) - S.hook_extra(bar, b)) / 0.005 + 1e-6) * 0.005       # noqa: E731  longest outside length
    out, cur, leg, wrong = [], x0, leg0, 0
    while x1 - cur > room(leg, leg1) + TOL:
        far = cur + room(leg, 0.0) - lap / 2                                          # last possible middle of the lap
        best = None
        for a, b in zones or []:
            lo, hi = (a + lap / 2, b - lap / 2) if b - a >= lap else ((a + b) / 2, (a + b) / 2)
            if lo <= far + TOL and min(hi, far) > cur + 1.5 * lap:
                best = max(best or -math.inf, min(hi, far))
        if best is None:                                                              # anywhere, but no short stub at the end
            best, wrong = max(min(far, x1 - 1.5 * lap), cur + 1.5 * lap), wrong + bool(zones)
        out.append((cur, best + lap / 2, leg, 0.0))
        cur, leg = best - lap / 2, 0.0
        if len(out) > 200:
            raise ValueError("bar cut list: the stock bars are too short for the laps")
    out.append((cur, x1, leg, leg1))
    return out, wrong


# --------------------------------------------------------------------------------------------------------------------- the bars
class Builder:
    def __init__(self, model: dict, ds: dict, o: dict):
        from .typical import types_of
        self.model, self.ds, self.o = model, ds, o
        self.G = Geometry(model)
        types = types_of(model, ds) or {}
        self.ctx = Ctx(model, ds, None, types)
        self.rc = ds.get("rc") or {}
        self.ro = self.rc.get("options") or {}
        self.type_of = {i: t for k in ("beams", "columns") for t in types.get(k, []) for i in t["members"]}
        self.rows: OrderedDict = OrderedDict()
        self.warn: OrderedDict = OrderedDict()
        self.lap_kg: dict[str, float] = defaultdict(float)
        self.n_laps = 0
        self.short: list[tuple[str, str]] = []                                        # beam ends whose hooks do not fit
        self.stood: set = set()                                                       # footings with column bars

    # ---- helpers
    def add(self, cat, level, part, pos, bar, grade, shape, n, where, piece=("", "")):
        if n <= 0 or shape["cut"] <= 0:
            return
        q = self.o["round"]
        cut = math.ceil(shape["cut"] * 1000 / q - 1e-6) * q
        dims = [cut] if shape["kind"] == "straight" else shape["dims"]
        key = (cat, level, part, pos[0], piece[0], bar, grade, shape["kind"], tuple(dims), tuple(shape["turns"]), cut, n)
        r = self.rows.setdefault(key, {"cat": cat, "level": level, "part": part, "pos_th": pos[0], "pos": pos[1], "piece_th": piece[0], "piece": piece[1], "bar": bar, "grade": grade,
                                       "kind": shape["kind"], "dims": list(dims), "turns": shape["turns"], "cut": cut / 1000, "n": n, "pieces": 0, "where": []})
        r["pieces"] += 1
        r["where"].append(where)

    def run(self, cat, level, part, pos, bar, grade, x0, x1, leg0, leg1, n, where, lap, zones=None, name=None):
        """Bar from x0 to x1, in pieces if it is longer than the stock."""
        parts, wrong = split(bar, x0, x1, leg0, leg1, self.stock(bar), lap, zones)
        if wrong:
            self.note("lap_zone", where)
        self.pieces(cat, level, part, pos, bar, grade, parts, n, where, name)

    def pieces(self, cat, level, part, pos, bar, grade, parts, n, where, name=None):
        for k, (a, b, h0, h1) in enumerate(parts):
            if k:
                self.lap_kg[bar] += (parts[k - 1][1] - a) * n * KG_M[bar]
                self.n_laps += n
            text = name(k, a, b) if name else (f"ท่อน {k + 1}/{len(parts)}", f"piece {k + 1}/{len(parts)}") if len(parts) > 1 else ("", "")
            self.add(cat, level, part, pos, bar, grade, S.hooked(bar, b - a, h0, h1), n, where, text)

    def stock(self, bar) -> float:
        return max(self.o["stock"].get(bar) or self.o["stock"]["all"])

    def note(self, key, where):
        self.warn.setdefault(key, []).append(where)

    def grade(self, bar, cat=None, tie=False):
        if cat:
            g = ((self.ds.get(cat) or {}).get("options") or {}).get("grade", "SD40")
        else:
            g = hoop_grade(bar, self.ro) if tie else self.ro["main_grade"]
        return "SR24" if bar.startswith("RB") and g.startswith("SD") else g

    def spec(self, e_id: str) -> dict | None:
        """Bars, size, cover and concrete of a beam or column; None when it has no design that counts."""
        t = self.type_of.get(e_id)
        if t:
            return t
        d = (self.rc.get("members") or {}).get(e_id) or {}
        g = self.G.beams.get(e_id) or self.G.cols.get(e_id)
        if not (self.o["include_failing"] and d.get("rebar") and g):
            return None
        return {"name": g["e"]["section"], "rebar": d["rebar"], "b": g["b"], "h": g["h"], "cover": float(self.ro["cover"]), "fc": self.G.mats[g["mat"]]["fck"] * KSC_PER_MPA}

    # ---- beams
    def cat_of(self, e):
        z = max(self.G.xyz[e["i"]][2], self.G.xyz[e["j"]][2])
        return ("ground_beam", "") if str(e.get("label", "")).lower().startswith("ground beam") else ("beam", self.G.level_name(e, z))

    def beams(self):
        lines = beam_lines(self.ctx)
        ends = end_anchorage(self.ctx, lines)
        self.short = [(e["mark"], f"{e['support']['name']}, {line_place(self.ctx, e['line'])[1].replace('GRID', 'Grid')}") for e in ends if e["status"] == "short" and e["rc_support"]]
        done = set()
        for g in group_lines(self.ctx, lines):
            for ln in g["lines"]:
                done |= {m.id for m in ln.members}
                self.beam_line(ln, g["name"])
        for b in self.G.beams.values():                                               # sloping beams: node to node
            t = self.spec(b["id"]) if b["id"] not in done else None
            if t:
                label = b["e"].get("label") or b["id"]
                self.note("sloping", label)
                cat, level = self.cat_of(b["e"])
                for th, en, bar, n, L in beam_bars(b, t["rebar"], t["cover"], b["run"] == b["id"], b["span"]):
                    if en in ("top", "bottom", "side"):
                        self.run(cat, level, t["name"], (th, en), bar, self.grade(bar), 0.0, L, 0.0, 0.0, n, label, lengths(bar, t["fc"], GRADES[self.ro["main_grade"]])["lap_top"] / 1000)
                self.stirrups(cat, level, t["name"], [b["id"]], label)

    def beam_line(self, ln, name):
        P = [{"a": p["a"], "b": p["b"], "m": p["m"], "t": self.spec(p["m"].id), "depth": p["m"].depth, "span": i} for i, sp in enumerate(ln.spans) for p in sp["parts"]]
        used = [p for p in P if p["t"]]
        if not used:
            return
        e0 = next(m for m in ln.members if self.spec(m.id))
        cat, level = self.cat_of(self.G.beams[e0.id]["e"])
        lv, where = line_place(self.ctx, ln)
        where = where.replace("GRID", "Grid").replace("FROM", "from") + (f" ({lv})" if cat == "ground_beam" else "")
        fy = GRADES[self.ro["main_grade"]]
        L = lambda k, bar: lengths(bar, P[k]["t"]["fc"], fy)                                                         # noqa: E731
        inset = lambda k: P[k]["t"]["cover"] + BARS[P[k]["t"]["rebar"]["tie_bar"]][0] / 100                          # noqa: E731
        high = lambda k, bar: P[k]["depth"] - inset(k) - BARS[bar][0] / 100 > TOP_CAST                               # noqa: E731
        quake = any(p["t"]["rebar"].get("hoop") for p in used)

        def line_end(k, s, face):
            """(outer end, hooked) at the first (s = -1) or last (s = 1) end of the line."""
            side = 0 if s < 0 else 1
            bend = face != "side" or bool(P[k]["t"]["rebar"].get("torsion"))
            if ln.free[side]:
                return (ln.lo + P[k]["t"]["cover"], bend) if s < 0 else (ln.hi - P[k]["t"]["cover"], bend)
            sp = ln.supports[-side]
            if sp["col"] is not None and not sp["col"].rc:
                self.note("steel_support", f"{name} ({where})")
                return P[0 if s < 0 else -1]["a" if s < 0 else "b"], False
            return sp["pos"] + s * (sp["w"] / 2 - inset(k)), bend

        def end(k, s, face, bar):
            q = k + s
            if not 0 <= q < len(P):
                return line_end(k, s, face)
            own, far = (P[k]["a"], P[q]["b"]) if s < 0 else (P[k]["b"], P[q]["a"])    # faces of the support (equal at a change inside a span)
            if face == "bottom" and P[q]["depth"] < P[k]["depth"] - 1e-6:             # nothing to run into: up at the far side of the support or in the step
                return (own - s * P[k]["t"]["cover"], True) if abs(far - own) < TOL else (far - s * inset(k), True)
            x = far + s * L(k, bar)["ld_top" if face == "top" and high(k, bar) else "ld"] / 1000
            last = 0 if s < 0 else len(P) - 1
            le = line_end(last if P[last]["t"] else k, s, face)
            return le if s * (x - le[0]) > 0 else (x, False)

        spans = [(sp["a"], sp["b"], (i == 0 and ln.free[0]) or (i == len(ln.spans) - 1 and ln.free[1])) for i, sp in enumerate(ln.spans)]
        zone = {}
        if quake:                                                                     # DPT 1301/1302-61 5.2.8: no laps within 2h of a support
            h2 = max((p["t"]["rebar"].get("hoop") or {}).get("zone", 2 * p["depth"]) for p in used)
            zone["top"] = zone["bottom"] = zone["side"] = [(a + h2, b - h2) for a, b, _ in spans if b - a > 2 * h2]
        else:
            zone["top"] = zone["side"] = [(a + (b - a) / 3, b - (b - a) / 3) for a, b, free in spans if not free]
            zone["bottom"] = [(b - (b - a) / 4, c + (d - c) / 4) for (a, b, _), (c, d, _) in zip(spans, spans[1:])]
        for face, pos in (("top", ("เหล็กบน", "top")), ("bottom", ("เหล็กล่าง", "bottom")), ("side", ("เหล็กข้าง", "side"))):
            N = [Counter() for _ in P]
            for c, p in zip(N, P):
                for n, bar in _set((p["t"] or {"rebar": {}})["rebar"].get(face)):
                    c[bar] += n * (2 if face == "side" else 1)
            for bar in sorted({b for c in N for b in c}, key=lambda b: -BARS[b][0]):
                runs: Counter = Counter()
                for lane in range(max(c[bar] for c in N)):
                    cur: list = []
                    for k in range(len(P)):
                        if N[k][bar] <= lane:
                            continue
                        level_ = face != "bottom" or abs(P[cur[-1][1]]["depth"] - P[k]["depth"]) < 1e-6 if cur else False
                        if cur and level_ and (cur[-1][1] == k - 1 or (
                                all(face != "bottom" or P[q]["depth"] > P[k]["depth"] - 1e-6 for q in range(cur[-1][1] + 1, k))
                                and end(cur[-1][1], 1, face, bar)[0] >= end(k, -1, face, bar)[0])):       # the two would overlap: one bar
                            cur[-1][1] = k
                        else:
                            cur.append([k, k])
                    runs.update(tuple(r) for r in cur)
                for (k0, k1), n in sorted(runs.items()):
                    mine = [k for k in range(k0, k1 + 1) if P[k]["t"]]
                    (x0, h0), (x1, h1) = end(k0, -1, face, bar), end(k1, 1, face, bar)
                    leg = min(S.hook90(bar), min(P[k]["depth"] - 2 * inset(k) for k in mine))
                    lap = max(L(k, bar)["lap_top" if face == "top" and high(k, bar) else "lap"] for k in mine) / 1000
                    self.run(cat, level, name, pos, bar, self.grade(bar), x0, x1, leg * h0, leg * h1, n, where, lap, zone[face])
        self.stirrups(cat, level, name, [m.id for m in ln.members], where)

    def stirrups(self, cat, level, part, ids, where):
        """Stirrups of the members ``ids`` as counted by the take-off."""
        tot: OrderedDict = OrderedDict()
        for i in ids:
            b, t = self.G.beams.get(i), self.spec(i)
            if not (b and t):
                continue
            for _, en, bar, n, L in beam_bars(b, t["rebar"], t["cover"], b["run"] == b["id"], b["span"]):
                ds, c = BARS[bar][0] / 100, t["cover"]
                if en == "stirrups":
                    q = ("เหล็กปลอก", "stirrups"), bar, S.stirrup(bar, b["b"] - 2 * c, b["h"] - 2 * c)
                elif en == "inner legs":
                    q = ("ขาปลอกใน", "inner legs"), bar, S.crosstie(bar, L + ds - 2 * hook(ds))
                else:
                    continue
                k = (q[0], bar, q[2]["kind"], tuple(q[2]["dims"]))
                tot.setdefault(k, [q, 0])[1] += n
        for (pos, bar, sh), n in tot.values():
            self.add(cat, level, part, pos, bar, self.grade(bar, tie=True), sh, n, where)

    # ---- columns
    def columns(self):
        at: dict = {}
        for m in self.ctx.members:
            if m.col and m.rc:
                at.setdefault((round(float(m.a[0]), 2), round(float(m.a[1]), 2)), []).append(m)
        for k, q in enumerate(column_stacks(self.ctx)):
            z0, z1 = q["parts"][0]["z0"], q["parts"][-1]["z1"]
            for xy, node in zip(q["at"], q["nodes"]):
                mine = [m for m in at[xy] if min(m.a[2], m.b[2]) > z0 - 0.01 and max(m.a[2], m.b[2]) < z1 + 0.01]
                self.column_stack(q, f"CL-{k + 1}", _grid_name(self.ctx, *xy), node, mine)

    def column_stack(self, q, name, where, node, members):
        P = [{**p, "t": self.spec(p["m"].id)} for p in q["parts"]]
        fy = GRADES[self.ro.get("main_grade", "SD40")]
        clear = lambda p: (p["z0"], p["z1"] - p["beam"])                                                            # noqa: E731
        N = [Counter({bar: n for n, bar in _set((p["t"] or {"rebar": {}})["rebar"].get("bars"))}) for p in P]

        def same(a, b):                                                               # an offset of up to 75 mm is bent into the bars (ACI 7.8.1)
            return max(abs(a["t"][d] - b["t"][d]) for d in ("b", "h")) / 2 <= 0.075 + TOL
        for bar in sorted({b for c in N for b in c}, key=lambda b: -BARS[b][0]):
            runs: Counter = Counter()
            for lane in range(max(c[bar] for c in N)):
                cur: list = []
                for k in range(len(P)):
                    if N[k][bar] > lane:
                        if cur and cur[-1][1] == k - 1 and same(P[k - 1], P[k]):
                            cur[-1][1] = k
                        else:
                            cur.append([k, k])
                runs.update(tuple(r) for r in cur)
            for (s, e), n in sorted(runs.items()):
                lap = max(lengths(bar, P[k]["t"]["fc"], fy)["lap"] for k in range(s, e + 1)) / 1000
                leg, db, ft = S.hook90(bar), BARS[bar][0] / 100, q["footing"]
                if s:                                                                 # lapped with the bars of the storey below
                    x0, h0 = P[s]["z0"] - lap, 0.0
                elif ft:
                    mats = [v for k_, v in (ft.get("rebar") or {}).items() if k_ in ("x", "y", "T", "L") and v]
                    x0, h0 = P[0]["z0"] - ft["t"] + ft["cover"] / 100 + (sum(BARS[v["bar"]][0] for v in mats) / 100 if mats else 0.03), leg
                    self.stood.add(node)
                elif q["beam_foot"]:
                    x0, h0 = P[0]["z0"] - max(q["beam_foot"] - P[0]["t"]["cover"] - 0.03, 0.10), leg
                else:
                    x0, h0 = P[0]["z0"], 0.0
                    self.note("no_footing", where)
                nxt = P[e + 1] if e + 1 < len(P) else None
                if nxt and not nxt["t"]:                                              # nothing designed above: ready for a lap
                    x1, h1 = P[e]["z1"] + lap, 0.0
                else:
                    x1, h1 = P[e]["z1"] - P[e]["t"]["cover"], leg
                zones, cuts = [], []
                for k in range(s, e + 1):
                    a, b = clear(P[k])
                    end = max((b - a) / 4, (P[k]["t"]["rebar"].get("hoop") or {}).get("zone", 0.0))
                    if b - a - 2 * end > 0.05:
                        zones.append((a + end, b - end))
                    if self.o["laps"] == "drawn" and b - a >= lap + 0.4 and not (s and k == s):
                        cuts.append((a + b) / 2)
                parts, wrong, cur, h = [], 0, x0, h0
                for c in cuts + [None]:
                    stop, h_ = (x1, h1) if c is None else (c + lap / 2, 0.0)
                    got, w = split(bar, cur, stop, h, h_, self.stock(bar), lap, zones)
                    parts, wrong = parts + got, wrong + w
                    cur, h = (0.0 if c is None else c - lap / 2), 0.0
                if wrong:
                    self.note("lap_zone", where)
                zt = lambda z: f"{z:+.2f}"                                                                       # noqa: E731
                self.pieces("column", "", name, ("เหล็กยืน", "main"), bar, self.grade(bar), parts, n, where,
                            lambda k, a, b, m=len(parts): (f"ท่อน {k + 1}/{m} ระดับ {zt(a)} ถึง {zt(b)}", f"piece {k + 1}/{m}, EL {zt(a)} to {zt(b)}"))
        tot: OrderedDict = OrderedDict()
        for m in members:
            c, t = self.G.cols.get(m.id), self.spec(m.id)
            if not (c and t):
                continue
            deep = max((b["h"] for b in self.G.beams.values() if c["top"] in (b["e"]["i"], b["e"]["j"])), default=0.0)
            for _, en, bar, n, L in column_bars(c, t["rebar"], t["cover"], max(c["L"] - deep, 0.0)):
                if en == "ties":
                    q_ = ("เหล็กปลอก", "ties"), S.stirrup(bar, c["b"] - 2 * t["cover"], c["h"] - 2 * t["cover"])
                elif en == "crossties":
                    ds = BARS[bar][0] / 100
                    q_ = ("เหล็กปลอกขวาง", "crossties"), S.crosstie(bar, L + ds - 2 * hook(ds))
                else:
                    continue
                tot.setdefault((en, bar, tuple(q_[1]["dims"])), [q_, bar, 0])[2] += n
        for (pos, sh), bar, n in tot.values():
            self.add("column", "", name, pos, bar, self.grade(bar, tie=True), sh, n, where)

    # ---- footings
    def footings(self):
        g_of = {n: g for g in (self.ds.get("fdn") or {}).get("groups", []) for n in g["nodes"]}
        walls = set(wall_footing_nodes(self.model))
        fy = lambda g: GRADES[g.get("grade") or ((self.ds.get("fdn") or {}).get("options") or {}).get("grade", "SD40")]          # noqa: E731
        for s in self.model.get("supports", []):
            g = g_of.get(s["node"])
            if not s.get("footing") or s["node"] in walls or not g or not g.get("rebar") or not (g["status"] == "ok" or self.o["include_failing"]):
                continue
            where, c, t = s["footing"].get("label") or s["node"], g["cover"] / 100, g["t"]
            for th, en, bar, n, L in footing_bars(g):
                lap = lengths(bar, g["fc"], fy(g))["lap"] / 1000
                if en.startswith("bottom"):
                    rb, size = (g["rebar"]["x"], g["B"]) if en.endswith("X") else (g["rebar"]["y"], g["L"])
                    leg = min(S.hook90(bar), t - 2 * c) if rb.get("hook") else 0.0
                    self.run("footing", "", g["name"], (th, en), bar, self.grade(bar, "fdn"), 0.0, size - 2 * c, leg, leg, n, where, lap)
                elif s["node"] not in self.stood:                                     # pedestal of a steel column: starters with a lap above the footing
                    up = L - 12 * BARS[bar][0] / 100 + lap
                    self.note("pedestal", where)
                    self.add("footing", "", g["name"], ("เหล็กตอม่อในฐานราก", "pedestal bars in the footing"), bar, self.grade(bar, "fdn"), S.hooked(bar, up, S.hook90(bar)), n, where)
        self.strip_of = {}
        for g in (self.ds.get("wfn") or {}).get("groups", []):
            for pl, where in zip(g["places"], g["members"]):
                if not g["rebar"] or not (g["status"] == "ok" or self.o["include_failing"]):
                    continue
                self.strip_of.update({w: g for w in pl["walls"]})
                c, t = g["cover"] / 100, g["t"]
                for th, en, bar, n, L in strip_bars(g):
                    leg = min(S.hook90(bar), t - 2 * c) if en.endswith("across") and g["rebar"]["T"]["hook"] else 0.0
                    if en.endswith("across"):
                        L = g["B"] - 2 * c
                    q = lengths(bar, g["fc"], g["fy"])
                    self.run("footing", "", g["name"], (th, en), bar, self.grade(bar, "wfn"), 0.0, L, leg, leg, n, where,
                             q["lap_top" if en.startswith("top") and t - c > TOP_CAST else "lap"] / 1000)

    # ---- walls
    def walls(self):
        xyz = self.G.xyz
        W = {w["id"]: w for w in self.model.get("walls") or []}
        face = {}
        for i, w in W.items():                                                        # foot and top line of every wall
            C = [xyz[n] for n in w["corners"]]
            lo, hi = min(c[2] for c in C), max(c[2] for c in C)
            face[i] = tuple([c for c in C if abs(c[2] - z) < 1e-3] for z in (lo, hi))
        kinds = {i: g for g in (self.ds.get("wln") or {}).get("groups", []) if g["status"] == "ok" or self.o["include_failing"] for ids in g["members"] for i in ids}

        def meets(ids, k):
            """Another wall goes on above (k = 1) or below (k = 0)."""
            for i in ids:
                a = face[i][k]
                for j, f in face.items():
                    b = f[1 - k]
                    if j not in ids and len(a) == 2 and len(b) == 2 and _overlap(a[0], a[1], b[0], b[1]) > 0.5 * float(np.linalg.norm(a[1] - a[0])):
                        return j
            return None
        for g in (self.ds.get("wln") or {}).get("groups", []):
            if not (g["status"] == "ok" or self.o["include_failing"]):
                continue
            rb, H, t, c, lw = g["rebar"], g["H"], g["t"], g["rebar"]["cover"] / 100, g["lw"]
            lap_of = lambda b: math.ceil((rb["length"].get(b) or {}).get("lap", lengths(b, g["fc"], g["fy"])["lap"] / 10) - 1e-6) / 100        # noqa: E731, B023
            for ids, where in zip(g["members"], g["labels"]):
                above, below, strip = meets(ids, 1), meets(ids, 0), self.strip_of.get(ids[0])
                if not strip and not (below and below in kinds):
                    self.note("wall_foot", where)
                for th, en, bar, n, L in wall_bars(g):
                    grade, tie = self.grade(bar, "wln"), BARS[bar][0] / 100
                    if en.startswith("vertical"):
                        leg = 0.0 if above else min(S.hook90(bar), t - 2 * c)
                        self.run("wall", "", g["name"], (th, en), bar, grade, 0.0, H + lap_of(bar) if above else H - c, 0.0, leg, n, where, lap_of(bar))
                        if strip:
                            z0 = strip["cover"] / 100 + sum(BARS[strip["rebar"][k]["bar"]][0] / 100 for k in ("T", "L"))
                            self.add("footing", "", strip["name"], (th + " (เหล็กเดือยในฐานราก)", en + ", starters in the footing"), bar, grade,
                                     S.hooked(bar, strip["t"] - z0 + lap_of(bar), max(S.hook90(bar), 0.15)), n, where)
                    elif en == "horizontal":
                        leg = min(S.hook90(bar), t - 2 * c) if rb["layers"] == 2 else 0.0
                        self.run("wall", "", g["name"], (th, en), bar, grade, 0.0, lw - 2 * c, leg, leg, n, where, 1.3 * lap_of(bar))
                    elif en.startswith("crosstie"):
                        self.add("wall", "", g["name"], (th, en), bar, grade, S.crosstie(bar, L + tie - 2 * hook(tie)), n, where)
                    else:                                                             # hoops of the boundary elements, ties at the wall ends
                        flat = t - 2 * c if en.startswith("hoops") else t - 2 * (c + BARS[rb["h"]["bar"]][0] / 100)
                        self.add("wall", "", g["name"], (th, en), bar, grade, S.stirrup(bar, (L - 2 * hook(tie)) / 2 + 2 * tie - flat, flat), n, where)

    # ---- slabs
    def slabs(self):
        sdn = self.ds.get("sdn") or {}
        group = {i: g for g in sdn.get("groups", []) if g["status"] == "ok" or self.o["include_failing"] for i in g["members"]}
        panel = {p["id"]: p for p in sdn.get("panels", [])}
        S_, xyz = {s["id"]: s for s in self.model.get("slabs") or []}, self.G.xyz
        E = {}                                                                        # (panel, edge) -> what its top bars need
        for i, g in group.items():
            p, s = panel.get(i), S_[i]
            if not p:
                continue
            level, where = self.G.level_name(s, float(np.mean([xyz[n][2] for n in s["corners"]]))), s.get("label") or i
            fy, grade = g["fy"], self.grade("DB10", "sdn")
            rows = slab_bars(p, g)
            for th, en, bar, n, L in rows:
                if en.startswith("bottom"):
                    self.run("slab", level, g["name"], (th, en), bar, grade, 0.0, L, 0.0, 0.0, n, where, lengths(bar, g["fc"], fy)["lap"] / 1000, [(0.0, L / 4), (3 * L / 4, L)])
            dims, faces, short = (p["a"], p["b"]), {int(k): v for k, v in p["faces"].items()}, 0 if p["a"] <= p["b"] else 1
            P = {e[0]: e for e in Panel(s, xyz).edges()}
            for e in p["edges"]:
                if e["supported"]:
                    ax = e["axis"]
                    cant, tag = p["kind"] == "cantilever", "S" if ax == short else "L"
                    rb = g["rebar"][f"{tag}_top"]
                    E[i, e["edge"]] = {"g": g, "e": e, "seg": P[e["edge"]][1:3], "bar": rb["bar"], "s": rb["s"] / 100, "cant": cant, "level": level, "where": where, "ax": tag,
                                       "ext": dims[ax] - g["cover"] / 100 if cant else e["bw"] / 2 + g["top_ext"] * (dims[ax] - sum(faces[ax])),
                                       "wide": dims[1 - ax] - sum(faces[1 - ax]), "left": e["L"]}
        keys, name = list(E), {"S": ("เหล็กบน ด้านสั้น", "top, short span"), "L": ("เหล็กบน ด้านยาว", "top, long span")}
        over = ("เหล็กบน เหนือคานร่วม", "top, over the shared beam")
        lap = lambda q: lengths(q["bar"], q["g"]["fc"], q["g"]["fy"])["lap"] / 1000                                  # noqa: E731
        for x, a in enumerate(keys):
            p = E[a]
            for b in keys[x + 1:]:
                q = E[b]
                ov = _overlap(*p["seg"], *q["seg"]) if a[0] != b[0] else 0.0
                if ov < 0.05:
                    continue
                p["left"] -= ov
                q["left"] -= ov
                full = [k["wide"] for k in (p, q) if ov > k["e"]["L"] - 0.02]
                L = max(p["ext"], q["ext"]) * 2 if p["cant"] and q["cant"] else sum(max(k["ext"], o["ext"]) if o["cant"] else k["ext"] for k, o in ((p, q), (q, p)))
                r = max((p, q), key=lambda k: (BARS[k["bar"]][1] / k["s"], -k["s"]))  # the stronger of the two
                part = p["g"]["name"] if p["g"] is q["g"] else " / ".join(sorted({p["g"]["name"], q["g"]["name"]}))
                self.run("slab", p["level"], part, over, r["bar"], self.grade(r["bar"], "sdn"), 0.0, L, 0.0, 0.0, count(max(full) if full else ov, r["s"]), f"{p['where']} | {q['where']}", lap(r))
            for i, s in S_.items():                                                   # a panel without a design on the other side: Ld into it
                if i in group or i == a[0]:
                    continue
                C = [xyz[n] for n in s["corners"]]
                ov = max(_overlap(*p["seg"], C[k], C[(k + 1) % len(C)]) for k in range(len(C)))
                if ov > 0.05 and p["left"] > 0.05:
                    p["left"] -= ov
                    self.note("slab_next", p["where"])
                    n = count(p["wide"] if ov > p["e"]["L"] - 0.02 else ov, p["s"])
                    L = p["ext"] + (p["ext"] if p["cant"] else p["e"]["bw"] / 2 + lengths(p["bar"], p["g"]["fc"], p["g"]["fy"])["ld"] / 1000)
                    self.run("slab", p["level"], p["g"]["name"], name[p["ax"]], p["bar"], self.grade(p["bar"], "sdn"), 0.0, L, 0.0, 0.0, n, p["where"], lap(p))
            if p["left"] > 0.30:                                                      # edge of the floor: hooked into its beam
                g, e = p["g"], p["e"]
                c, t = g["cover"] / 100, g["t"]
                n = count(p["wide"] if p["left"] > e["L"] - 0.02 else p["left"], p["s"])
                L = p["ext"] + max(e["bw"] / 2 - GAP, 0.0) + (p["ext"] if p["cant"] else 0.0)
                leg = min(0.15, (e.get("bh") or 2.5 * t) - 2 * c)
                self.run("slab", p["level"], g["name"], name[p["ax"]], p["bar"], self.grade(p["bar"], "sdn"), 0.0, L, leg, 0.0, n, p["where"], lap(p))

    # ---- stairs
    def stairs(self):
        from .rebar_draw import BAR
        from .stair_design import LABEL
        from .stair_draw import TOP, section
        flight = {i: g for g in (self.ds.get("stn") or {}).get("groups", []) if g["status"] == "ok" or self.o["include_failing"] for i in g["members"]}
        lands = {k["name"]: s for s in self.model.get("slabs") or [] for k in [LABEL.match(str(s.get("label", "")))] if k and k["part"] == "landing"}
        for s in self.model.get("slabs") or []:
            g = flight.get(s["id"])
            if not g:
                continue
            k, z = LABEL.match(str(s.get("label", ""))), [self.G.xyz[n][2] for n in s["corners"]]
            z_land = self.G.xyz[lands[k["name"]]["corners"][0]][2] if k and k["name"] in lands else max(z)
            v = "up" if abs(z_land - max(z)) < abs(z_land - min(z)) else "down"       # as in the take-off
            F = section(g, v)
            polys = {c: [it[1] for it in F.items if it[0] == "poly" and it[3] == c] for c in (BAR, TOP)}
            where, seen = s.get("label") or s["id"], Counter()
            for th, en, bar, n, L in stair_bars(g, v):
                pts = polys[{"bottom": BAR, "top": TOP}[en]][seen[en]] if en != "distribution" else None
                text = [("", "")] * 2 if en == "distribution" else [("ที่คานรับปลายบันได", "at the floor beam"), ("ที่คานชานพัก", "at the landing beam")]
                self.add("stair", "", g["name"], (th, en), bar, self.grade(bar, "stn"), S.polyline(bar, pts) if pts else S.straight(L), n, where,
                         text[seen[en]] if en == "top" or len(polys[BAR]) > 1 else ("", ""))
                seen[en] += 1


# --------------------------------------------------------------------------------------------------------------------- marks, plan, totals
def _title(cat, level):
    en, th = CATS[cat]
    return (f"{en}, {level}", f"{th} {level.replace(' m', ' ม.') if level.startswith('z =') else 'ชั้น ' + level}") if level else (en, th)


def _marks(rows: list[dict]) -> None:
    """The same number for bars that are cut and bent alike in one kind of work: 1xx footings, 2xx ground beams, 3xx columns, 4xx beams ..."""
    def bar(r):                                                                       # turned round or over it is the same bar
        d, t = tuple(r["dims"]), tuple(r["turns"])
        same = [(d, t)] if not t else [(d, t), (d, tuple(-a for a in t)), (d[::-1], t[::-1]), (d[::-1], tuple(-a for a in t[::-1]))]
        return r["bar"], r["grade"], r["kind"], *min(same), r["cut"]
    seen: dict[str, dict] = {}
    for r in rows:
        seen.setdefault(r["cat"], {}).setdefault(bar(r), None)
    for cat, d in seen.items():
        size = 1000 if len(d) > 99 else 100
        for k, key in enumerate(d, 1):
            d[key] = str(FIRST[cat] * size + k)
    for r in rows:
        r["mark"] = seen[r["cat"]][bar(r)]


def _plan(rows: list[dict], o: dict) -> list[dict]:
    """Cutting plan of every bar size (and kind of work): patterns [{"stock", "n", "cuts": [{"cut", "mark", "n"}], "rest"}]."""
    jobs: OrderedDict = OrderedDict()
    for r in sorted(rows, key=lambda r: BARS[r["bar"]][0]):
        jobs.setdefault((r["bar"], r["grade"], r["key"] if o["group"] == "phase" else ""), []).append(r)
    order = {r["key"]: k for k, r in reversed(list(enumerate(rows)))}
    out = []
    for (bar, grade, key), rs in sorted(jobs.items(), key=lambda t: (BARS[t[0][0]][0], t[0][1], order.get(t[0][2], 0))):
        queue: dict[int, deque] = {}
        for mark, cut, n in ((m, c, sum(r["total"] for r in rs if r["mark"] == m and r["cut"] == c)) for m, c in OrderedDict(((r["mark"], r["cut"]), 0) for r in rs)):
            queue.setdefault(round(cut * 1000), deque()).append([mark, n])
        stock = [round(v * 1000) for v in o["stock"].get(bar) or o["stock"]["all"]]
        p = cutting_plan({k: sum(n for _, n in q) for k, q in queue.items()}, stock)
        pats: Counter = Counter()
        for size, pieces in p["bars"]:
            got: Counter = Counter()
            for v in pieces:
                q = queue[v]
                got[v, q[0][0]] += 1
                q[0][1] -= 1
                if not q[0][1]:
                    q.popleft()
            pats[size, tuple(sorted(((v, m, n) for (v, m), n in got.items()), key=lambda t: (-t[0], t[1])))] += 1
        kg, keep = KG_M[bar], round(o["keep"] * 1000)
        patterns = [{"stock": s / 1000, "n": n, "cuts": [{"cut": v / 1000, "mark": m, "n": k} for v, m, k in cuts], "rest": (s - sum(v * k for v, _, k in cuts)) / 1000}
                    for (s, cuts), n in pats.items()]
        patterns.sort(key=lambda q: (-q["stock"], q["rest"] >= o["keep"], -q["n"], q["rest"]))
        spare = sum(s - sum(b) for s, b in p["bars"] if s - sum(b) >= keep)
        out.append({"bar": bar, "grade": grade, "key": key, "title": rs[0]["title"] if key else "", "title_th": rs[0]["title_th"] if key else "", "stock": [s / 1000 for s in stock],
                    "patterns": patterns, "bars": [{"stock": s / 1000, "n": sum(1 for q, _ in p["bars"] if q == s)} for s in stock if any(q == s for q, _ in p["bars"])],
                    "pieces": sum(r["total"] for r in rs), "used": p["used"] / 1000, "bought": p["bought"] / 1000, "lower": p["lower"] / 1000, "spare": spare / 1000,
                    "used_kg": p["used"] / 1000 * kg, "bought_kg": p["bought"] / 1000 * kg, "spare_kg": spare / 1000 * kg,
                    "waste": (p["bought"] - p["used"]) / p["bought"] if p["bought"] else 0.0, "too_long": sorted(v / 1000 for v in p["too_long"])})
    return out


def bar_list(model: dict, options_: dict | None = None, rc_options: dict | None = None) -> dict:
    """{"rows": bars of every part, "categories", "plan": cutting plan by bar size, "order": bars to buy, "compare": with the quantity take-off, "missing",
    "warnings", "notes", "totals"}; lengths in m, dimensions of the shapes in mm, weights in kg."""
    o = options(options_)
    ds, _ = designs(model, rc_options)
    boq = rc_quantities(model, {"include_failing": o["include_failing"]}, rc_options)
    B = Builder(model, ds, o)
    if B.rc:
        B.columns()
        B.beams()
    B.footings()
    B.walls()
    B.slabs()
    B.stairs()
    levels = {n: z for z, n in B.G.levels}
    height = lambda s: levels.get(s, float(s[4:-2]) if s.startswith("z = ") else 0.0)                                # noqa: E731
    cats = list(FIRST)
    rows = sorted(B.rows.values(), key=lambda r: (cats.index(r["cat"]), height(r["level"]), r["level"]))             # stable: parts stay as they came
    for r in rows:
        r["title"], r["title_th"] = _title(r["cat"], r["level"])
        r["key"] = f"{r['cat']}:{r['level']}" if r["level"] else r["cat"]
        r["total"] = r["n"] * r["pieces"]
        r["length"] = r["total"] * r["cut"]
        r["kg"] = r["length"] * KG_M[r["bar"]]
        r["sketch"] = S.sketch(r, r["pos"].startswith("bottom"))
        r["shape"], r["shape_th"] = S.NAMES[r["kind"]]
    _natural(rows)
    _marks(rows)
    plan = _plan(rows, o)
    by: OrderedDict = OrderedDict()
    for r in rows:
        c = by.setdefault(r["key"], {"key": r["key"], "cat": r["cat"], "title": r["title"], "title_th": r["title_th"], "kg": 0.0, "pieces": 0, "marks": set()})
        c["kg"] += r["kg"]
        c["pieces"] += r["total"]
        c["marks"].add(r["mark"])
    order, compare = [], []
    for bar in BARS:
        mine = [p for p in plan if p["bar"] == bar]
        if not mine:
            continue
        for grade in OrderedDict.fromkeys(p["grade"] for p in mine):
            for s in sorted({b["stock"] for p in mine if p["grade"] == grade for b in p["bars"]}):
                n = sum(b["n"] for p in mine if p["grade"] == grade for b in p["bars"] if b["stock"] == s)
                order.append({"bar": bar, "grade": grade, "stock": s, "n": n, "length": n * s, "kg_per_m": KG_M[bar], "kg": n * s * KG_M[bar]})
        net = next((b["kg"] for b in boq["bars"] if b["bar"] == bar), 0.0)
        used, bought = sum(p["used_kg"] for p in mine), sum(p["bought_kg"] for p in mine)
        compare.append({"bar": bar, "boq_kg": net, "list_kg": used, "bought_kg": bought, "lap_kg": B.lap_kg.get(bar, 0.0),
                        "allow": math.ceil((bought / net - 1) * 1000 - 1e-6) / 10 if net > 0 and bought >= net else 0.0})
    tot = {"marks": len({r["mark"] for r in rows}), "pieces": sum(r["total"] for r in rows), "kg": sum(p["used_kg"] for p in plan), "bought_kg": sum(p["bought_kg"] for p in plan),
           "bars": sum(b["n"] for p in plan for b in p["bars"]), "lap_kg": sum(B.lap_kg.values()), "laps": B.n_laps, "spare_kg": sum(p["spare_kg"] for p in plan),
           "boq_kg": sum(c["boq_kg"] for c in compare), "lower_kg": sum(p["lower"] * KG_M[p["bar"]] for p in plan)}
    tot["waste"] = 1 - tot["kg"] / tot["bought_kg"] if tot["bought_kg"] else 0.0
    warn = _warnings(B)
    notes = _notes(o, B)
    return {"options": o, "rows": rows, "categories": [{**c, "marks": len(c["marks"])} for c in by.values()], "plan": plan, "order": order, "compare": compare, "totals": tot,
            "missing": boq["missing"], "errors": list(ds["errors"]), "warnings": [w[0] for w in warn], "warnings_th": [w[1] for w in warn], "notes": [n[0] for n in notes], "notes_th": [n[1] for n in notes]}


def _natural(rows: list[dict]) -> None:
    """Parts of a kind of work in the order of their names, their bars as they came."""
    from .drawing_views import natural
    first = {r["key"]: k for k, r in reversed(list(enumerate(rows)))}
    rows.sort(key=lambda r: (first[r["key"]], natural(r["part"])))


def _warnings(B: Builder) -> list[tuple[str, str]]:
    def names(v):
        u = list(OrderedDict.fromkeys(v))
        return ", ".join(u[:6]), f" and {len(u) - 6} more" if len(u) > 6 else "", f" และอีก {len(u) - 6}" if len(u) > 6 else ""
    texts = {
        "lap_zone": ("Laps outside the usual zone, because the stock bars are too short for these spans; have the place checked", "จุดทาบอยู่นอกช่วงที่แนะนำ เพราะเหล็กเส้นสั้นเกินไปสำหรับช่วงนี้ ต้องให้วิศวกรดูตำแหน่ง"),
        "steel_support": ("Beam ends on steel columns: the anchorage is NOT DESIGNED, bars end at the face of the column", "ปลายคานที่เสาเหล็ก ยังไม่ได้ออกแบบการยึด เหล็กตัดหยุดที่ผิวเสา"),
        "no_footing": ("Columns without a designed footing or beam below: the bars start at the foot of the column without a hook", "เสาที่ไม่มีฐานรากหรือคานรองรับในโปรแกรม เหล็กเริ่มที่โคนเสา ไม่มีของอ"),
        "pedestal": ("Pedestals of steel columns: only the bars in the footing with a lap above it; the bars of the pedestal itself are not in the model", "ตอม่อรับเสาเหล็ก มีเฉพาะเหล็กในฐานรากเผื่อทาบด้านบน เหล็กของตัวตอม่อไม่มีในโมเดล"),
        "wall_foot": ("Walls without a designed footing or wall below: starter bars are not in the list", "ผนังที่ไม่มีฐานรากหรือผนังด้านล่างที่ออกแบบแล้ว ยังไม่มีเหล็กเดือยในรายการ"),
        "slab_next": ("Slabs beside a panel without a design: the top bars run Ld into that panel", "พื้นที่ติดกับแผ่นที่ยังไม่ได้ออกแบบ เหล็กบนยื่นเข้าไปเท่าระยะฝัง Ld"),
        "sloping": ("Sloping beams: bars from node to node, the anchorage at the ends is not included", "คานเอียง เหล็กแกนยาวศูนย์กลางถึงศูนย์กลาง ยังไม่รวมระยะฝังที่ปลาย"),
    }
    out = []
    for k, v in B.warn.items():
        s, en, th = names(v)
        out.append((f"{texts[k][0]}: {s}{en}.", f"{texts[k][1]}: {s}{th}"))
    if B.short:
        s, en, th = names(f"{t} ({w})" for t, w in B.short)
        out.append((f"Hooks that do not fit into their support (needed longer than the room there, see the beam sheets of the drawings): {s}{en}. The list has the bars as long as the support allows; "
                    "the support or the bars have to be changed.",
                    f"ของอที่ปลายคานยาวไม่พอในจุดรองรับ (ดูแผ่นคานในชุดแบบ): {s}{th} รายการนี้ตัดยาวเท่าที่จุดรองรับมีให้ ต้องแก้ขนาดจุดรองรับหรือเหล็กก่อนตัดจริง"))
    long_ = [f"{r['mark']} ({r['bar']} {r['cut']:.2f} m)" for r in B.rows.values() if r["cut"] > B.stock(r["bar"]) + 1e-6]
    if long_:
        s, en, th = names(long_)
        out.append((f"Longer than the stock bars, not in the cutting plan: {s}{en}.", f"ยาวกว่าเหล็กเส้นที่มี ไม่อยู่ในแผนตัด: {s}{th}"))
    return out


def _notes(o: dict, B: Builder) -> list[tuple[str, str]]:
    st = o["stock"]
    many = lambda v: " / ".join(f"{x:g}" for x in v)                                                                 # noqa: E731
    other = [f"{k} {many(v)}" for k, v in st.items() if k != "all" and v != st["all"]]
    q = any((t["rebar"].get("hoop")) for t in B.type_of.values())
    out = [
        (f"Stock bars {many(st['all'])} m" + (f", {', '.join(other)} m" if other else "") + ": choose what your supplier has. TIS 20 and TIS 24 do not fix a length.",
         f"เหล็กเส้นยาว {many(st['all'])} ม." + (f" ({', '.join(other)} ม.)" if other else "") + " เลือกตามที่ร้านมีขาย มอก. 20 และ มอก. 24 ไม่ได้กำหนดความยาวตายตัว"),
        (f"Cut length along the centre line of the bar: the outside dimensions less the bends, rounded up to {o['round']} mm. Dimensions in the sketches are outside to outside, mm; an angle is how far the bar is bent from straight. The machine that bends "
         "should have the bend diameters of the standard sheet: 6 db for main bars (8 db above DB25), 4 db for stirrups and ties.",
         f"ความยาวตัดวัดตามแนวแกนเหล็ก = ระยะนอกถึงนอก หักส่วนโค้งที่มุมงอแล้ว ปัดขึ้นทีละ {o['round']} มม. ระยะในรูปเป็นระยะนอกถึงนอก หน่วยมิลลิเมตร มุมที่เขียนคือมุมที่ดัดออกจากแนวตรง เส้นผ่านศูนย์กลางการดัดตาม วสท. 1008-38 "
         "ข้อ 7.2: เหล็กแกน 6 db (ใหญ่กว่า DB25 ใช้ 8 db) เหล็กปลอก 4 db"),
        ("Hooks: 90° with 12 db after the bend, 135° at stirrups and ties with 6 db and at least 75 mm. In footings and slabs the leg is as long as the thickness allows.",
         "ของอ 90° มีปลายตรงหลังโค้ง 12 db เหล็กปลอกงอ 135° ปลายตรง 6 db และไม่น้อยกว่า 75 มม. ในฐานรากและพื้นยาวเท่าที่ความหนายอมให้"),
        ("Laps are Class B, 1.3 Ld (12.15), in tension also for columns. " + ("Beams have no laps within 2h of the supports (DPT 1301/1302-61). " if q else
         "Top bars of beams are lapped in the middle third of a span, bottom bars at the supports. ") +
         ("Columns are lapped at mid-height of every storey, as on the drawings." if o["laps"] == "drawn" else "Columns are lapped only where the stock bar ends, in the middle half of the storey: "
          "fewer laps than on the drawings.") + " Places of laps are practice (assumed), all bars of a layer at one place.",
         "ระยะทาบเป็น Class B = 1.3 Ld (ข้อ 12.15) เสาใช้ค่าแรงดึงด้วย " + ("คานไม่ทาบภายใน 2h จากจุดรองรับ (มยผ. 1301/1302-61) " if q else "เหล็กบนของคานทาบที่ช่วงกลาง 1/3 เหล็กล่างทาบที่จุดรองรับ ") +
         ("เสาทาบกลางความสูงทุกชั้นตามแบบ" if o["laps"] == "drawn" else "เสาทาบเฉพาะที่เหล็กเส้นหมดความยาว ในช่วงกลางครึ่งหนึ่งของความสูง จุดทาบจึงน้อยกว่าในแบบ") +
         " ตำแหน่งทาบเป็นแนวปฏิบัติ (สมมติ) และคิดว่าทาบที่เดียวกันทุกเส้น"),
        ("Main bars run through the whole line; bars are never curtailed inside a span, because the design does not give cut-off points.",
         "เหล็กแกนคานเดินยาวตลอดแนว ไม่ได้ตัดเหล็กบางเส้นกลางช่วง เพราะโปรแกรมไม่ได้ออกแบบจุดตัดเหล็ก"),
        ("Not in the list: bar supports, spacers and chairs, ties that hold the column bars in the footing, extra hoops at laps, hanger bars DB12 for inner legs, bars across the top bars of slabs, "
         "bars at openings, slab on grade, lintels and secondary posts.",
         "ยังไม่มีในรายการ: เหล็กรองหนุนและเหล็กตีนกา ปลอกยึดเหล็กเสาในฐานราก ปลอกเพิ่มที่จุดทาบ เหล็กยึดขาปลอกใน DB12 เหล็กยึดเหล็กบนของพื้น เหล็กเสริมรอบช่องเปิด พื้นวางบนดิน ทับหลังและเสาเอ็น"),
        ("Cutting plan: least length bought for " + ("the whole job cut together" if o["group"] == "all" else "every kind of work and floor by itself") +
         f"; cut with a shear, so a cut takes no length. Offcuts of {o['keep']:g} m or more count as usable.",
         "แผนตัด: หาแบบที่ซื้อเหล็กน้อยที่สุด โดย" + ("คิดรวมทั้งงาน" if o["group"] == "all" else "แยกตามหมวดงานและชั้น") + f" คิดว่าตัดด้วยกรรไกรหรือเครื่องตัด ไม่เสียเนื้อเหล็กที่รอยตัด เศษยาวตั้งแต่ {o['keep']:g} ม. ถือว่าเก็บไว้ใช้ต่อได้"),
        ("Have the list checked against the approved shop drawings and the site before cutting.", "ให้ตรวจรายการกับแบบที่อนุมัติและระยะจริงหน้างานก่อนตัดเหล็ก"),
    ]
    return out


__all__ = ["bar_list", "options", "split", "Builder", "DEFAULTS"]
