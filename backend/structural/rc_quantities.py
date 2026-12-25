"""Quantity take-off of the reinforced concrete work (ถอดปริมาณงานโครงสร้าง คสล.): concrete, formwork, reinforcement.

Geometry comes from the model, bars from the finished designs (the same types as the typical details and the drawings:
typical.member_types, footing_design, slab_design, stair_design, wall_design, wall_footing). Nothing is designed here.

Rules of measurement (one rule per joint, so no concrete is counted twice):
  * Footings: B x L x t.
  * Columns: full section, full height from node to node (top of footing, then floor to floor), through the beam joints.
  * Beams: full section b x h (the slab thickness is part of h), clear length between column faces. Where beams meet without
    a column, the through beam (else the deeper one) runs through and the others stop at its face.
  * Slabs: thickness x area between the beam faces (less the column corners that stick out of the beams).
  * Stairs: waist and landing between the beam faces, plus the triangular steps.
  * Walls: thickness x area between column faces, below the beam or slab at the top; walls that meet run to each other's centre line.
  * Footings under walls: plan area of the strips (what two strips share counts once) x t.
Formwork is the contact area: column sides less the beam ends, beam soffit and both sides below the slab less the ends of
the beams that frame in, slab soffit and free edges, footing sides, stair soffit, risers and both sides, both wall faces.

Bars: member length (node to node) x number of main bars; stirrups and ties = clear length / spacing + 1, cut length = the
centre line of the closed stirrup + 2 hooks; footing, slab, stair and wall bars with the lengths on their detail drawings.
Laps, end anchorage of beam and column bars, bar supports and waste are NOT designed: they enter only as the user's
percentage per bar size (0 unless given). Parts that fail or are not covered keep their concrete, but their bars are left
out of the totals and listed (option ``include_failing`` adds the bars of failing parts).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import threading
from collections import OrderedDict

import numpy as np

from .foundations import pile_inputs
from .member_draw import column_ties, hoop_run
from .rc_design import BARS, KSC_PER_MPA, hoop_grade
from .sections import MATERIALS, section_properties
from .slab_design import _overlap
from .solver import ModelError, local_axes
from .stair_design import LABEL as STAIR_LABEL
from .wall_footing import wall_footing_nodes, wall_lines
from .wall_footing_draw import outline, wall_parts

KG_M = {"RB6": 0.222, "RB9": 0.499, "DB10": 0.616, "DB12": 0.888, "DB16": 1.578, "DB20": 2.466, "DB25": 3.853, "DB28": 4.834,
        "DB32": 6.313}      # kg/m, nominal masses of TIS 20 (round bars) and TIS 24 (deformed bars)
STOCK = 10.0            # m, stock bar length used for the number of bars
HOOK_MIN = 0.075        # m, 135-degree stirrup hook: 6 db, at least this (practice)
GAP = 0.04              # m, slab bars stop this far from the far face of the support beam (as drawn in slab_draw)
DEFAULTS = {
    "allow": {},                     # % per bar size for laps, anchorage and waste, e.g. {"DB12": 9}; "all" for every size
    "concrete_allow": 0.0, "formwork_allow": 0.0,      # %
    "lean": None, "lean_ext": 0.05,  # m; None = as drawn under the footings (footing design option, 0.05)
    "sand": 0.0,                     # m, sand bedding under the lean concrete
    "exc_depth": None,               # m, ground surface to the bottom of the excavation; None = no excavation item
    "exc_margin": 0.0,               # m, working space on each side of the footing
    "piles": True,
    "tie_wire": None,                # kg per 1000 kg of bars
    "nails": None,                   # kg per m2 of formwork
    "include_failing": False,
    "prices": {},                    # {item key: {"mat": .., "lab": ..}} per unit
}
CATS = OrderedDict([("ground", ("Piles and earthwork", "งานเสาเข็มและงานดิน")), ("footing", ("Footings", "งานฐานราก")),
                    ("ground_beam", ("Ground beams", "งานคานคอดิน")), ("column", ("Columns", "งานเสา")),
                    ("beam", ("Beams", "งานคาน")), ("slab", ("Slabs", "งานพื้น")), ("stair", ("Stairs", "งานบันได")),
                    ("wall", ("Walls", "งานผนัง คสล.")), ("misc", ("Sundries", "งานเบ็ดเตล็ด"))])
GRADE_OF = {"footing": "fdn", "slab": "sdn", "stair": "stn", "wall": "wln", "wall_footing": "wfn"}
_CACHE: OrderedDict = OrderedDict()
_LOCK = threading.Lock()


def _r(v, d=4):
    return round(float(v), d)


def _opts(options: dict | None) -> dict:
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in (options or {}).items() if k in DEFAULTS and v is not None})

    def num(name, v, lo=0.0, hi=math.inf):
        v = float(v)
        if not (math.isfinite(v) and lo <= v <= hi):
            raise ValueError(f"RC quantities: {name} must be between {lo:g} and {hi:g}")
        return v
    o["allow"] = {k: num(f"allowance {k}", v, 0, 100) for k, v in (o["allow"] or {}).items() if v not in (None, "")}
    unknown = set(o["allow"]) - set(BARS) - {"all"}
    if unknown:
        raise ValueError(f"RC quantities: unknown bar size {sorted(unknown)[0]!r}")
    for k in ("concrete_allow", "formwork_allow"):
        o[k] = num(k, o[k], 0, 100)
    for k, hi in (("lean", 1), ("lean_ext", 1), ("sand", 2), ("exc_depth", 20), ("exc_margin", 5), ("tie_wire", 1000), ("nails", 100)):
        o[k] = None if o[k] in (None, "") else num(k, o[k], 0, hi)
    prices = {}
    for k, p in (o["prices"] or {}).items():
        q = {f: num(f"price {k}", v) for f, v in (p or {}).items() if f in ("mat", "lab") and v not in (None, "")}
        if q:
            prices[k] = q
    o["prices"] = prices
    return o


# ------------------------------------------------------------------------------------------------ geometry
class Geometry:
    """Clear sizes of the concrete parts of a model with the joint rules of the module docstring."""

    def __init__(self, model: dict):
        self.m = model
        self.mats = {**MATERIALS, **(model.get("materials") or {})}
        self.xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
        self.levels = [(float(v["z"]), str(v["name"])) for v in (model.get("grid") or {}).get("levels") or []]
        self.cols, self.beams, self.other = {}, {}, []
        self.notes: list[dict] = []
        for e in model["elements"]:
            sec = model["sections"].get(e["section"])
            if sec is None:
                raise ValueError(f"Member {e['id']} uses section '{e['section']}', which is not defined")
            if self.mats.get(sec.get("material", ""), {}).get("kind") != "concrete":
                continue
            rect = sec.get("shape", "rect") == "rect"
            L, R = local_axes(self.xyz[e["i"]], self.xyz[e["j"]], float(e.get("roll", 0.0)))
            it = {"e": e, "id": e["id"], "sec": sec, "L": L, "mat": sec.get("material", ""), "rect": rect}
            if rect:
                it["b"], it["h"] = float(sec["b"]), float(sec["h"])
            if e["type"] == "column" and rect and abs(R[0][2]) > 0.999:
                it["c1"] = abs(R[1][0]) * it["b"] + abs(R[2][0]) * it["h"]
                it["c2"] = abs(R[1][1]) * it["b"] + abs(R[2][1]) * it["h"]
                it["top"] = max((e["i"], e["j"]), key=lambda n: self.xyz[n][2])
                self.cols[e["id"]] = it
            elif e["type"] == "beam" and rect and math.hypot(R[0][0], R[0][1]) > 0.1:
                self.beams[e["id"]] = it
            else:
                self.other.append(it)
        self.col_at: dict[str, list] = {}
        for c in self.cols.values():
            for n in (c["e"]["i"], c["e"]["j"]):
                self.col_at.setdefault(n, []).append(c)
        self._beam_sides()
        self._beam_ends()
        self._slab_on_columns()
        for w in self.m.get("walls") or []:               # no formwork where a wall meets the columns and the beam above it
            W, H = self.wall_area(w)
            C, t = [self.xyz[n] for n in w["corners"]], float(w["thickness"])
            zt = max(c[2] for c in C)
            for k in range(len(C)):
                p, q = C[k], C[(k + 1) % len(C)]
                for c in self.cols.values():              # side of the wall along a column, also one split at other nodes
                    ov = _overlap(p, q, self.xyz[c["e"]["i"]], self.xyz[c["e"]["j"]])
                    if ov > 1e-6 and abs(q[2] - p[2]) > 1e-3:
                        c["contact"] += t * H * ov / abs(q[2] - p[2])
                if min(p[2], q[2]) > zt - 1e-3:           # top of the wall under the beams along it
                    for b in self.beams.values():
                        ov = _overlap(p, q, self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]])
                        if ov > 1e-6:
                            b["contact"] += min(t, b["b"]) * W * ov / float(np.linalg.norm(q - p))

    # ---- helpers
    def level_name(self, e: dict | None, z: float) -> str:
        k = (e or {}).get("level")
        if self.levels and isinstance(k, int) and 0 <= k < len(self.levels):
            return self.levels[k][1]
        near = min(self.levels, key=lambda v: abs(v[0] - z), default=None)
        return near[1] if near and abs(near[0] - z) < 0.05 else f"z = {z:.2f} m"

    def _half(self, node: str, d) -> float:
        """Distance from the node to the face of the concrete column there, along the plan direction d."""
        out = 0.0
        for c in self.col_at.get(node, []):
            u = [c[k] / 2 / abs(v) for k, v in (("c1", d[0]), ("c2", d[1])) if abs(v) > 1e-9]
            out = max(out, min(u) if u else 0.0)
        return out

    def _beam_sides(self):
        """Slab thickness on the left and right side of every beam (weighted by the length covered)."""
        for b in self.beams.values():
            b["side"] = [0.0, 0.0]
            p, q = self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]]
            d = (q - p) / b["L"]
            for s in self.m.get("slabs") or []:
                C = [self.xyz[n] for n in s["corners"]]
                cen = np.mean(C, axis=0) - p
                side = 0 if d[0] * cen[1] - d[1] * cen[0] > 0 else 1
                ov = max((_overlap(p, q, C[k], C[(k + 1) % len(C)]) for k in range(len(C))), default=0.0)
                if ov > 1e-6:
                    b["side"][side] = min(b["side"][side] + float(s["thickness"]) * ov / b["L"], b["h"])
                elif len(C) == 4:
                    inside = _clip(p, q, C)
                    if inside > 1e-6:                    # beam under the middle of a panel: slab on both sides
                        for k in (0, 1):
                            b["side"][k] = min(b["side"][k] + float(s["thickness"]) * inside / b["L"], b["h"])

    def _beam_ends(self):
        at: dict[str, list] = {}
        for b in self.beams.values():
            i, j = b["e"]["i"], b["e"]["j"]
            u = self.xyz[j] - self.xyz[i]
            u = u[:2] / np.hypot(u[0], u[1])
            b["cut"] = {i: 0.0, j: 0.0}              # + taken off, - added at each end
            b["contact"], b["ends"], b["run"] = 0.0, 0.0, b["id"]
            at.setdefault(i, []).append((b, u))
            at.setdefault(j, []).append((b, -u))
        for c in self.cols.values():
            c["contact"] = 0.0

        def find(x):
            while self.beams[x]["run"] != x:
                x = self.beams[x]["run"]
            return x
        for nid, lst in at.items():
            if self.col_at.get(nid):
                below = next((c for c in self.col_at[nid] if c["top"] == nid), None)
                for b, u in lst:
                    b["cut"][nid] = min(self._half(nid, u), b["L"])
                    if below:                            # beam end, and the slab edge beside it on a column wider than the beam
                        wide = max(self._half(nid, (-u[1], u[0])) - b["b"] / 2, 0.0)
                        below["contact"] += min(b["b"], 2 * self._half(nid, (-u[1], u[0]))) * min(b["h"], below["L"]) + wide * sum(b["side"])
                continue
            if len(lst) == 1:
                if not self._on_wall(nid):
                    lst[0][0]["ends"] += lst[0][0]["b"] * lst[0][0]["h"]
                continue
            groups, used = [], set()
            for k, (b, u) in enumerate(lst):
                if k in used:
                    continue
                m = next((n for n in range(k + 1, len(lst)) if n not in used and float(u @ lst[n][1]) < -0.999), None)
                used |= {k} | ({m} if m is not None else set())
                groups.append([lst[k]] + ([lst[m]] if m is not None else []))
            groups.sort(key=lambda g: (-len(g), -max(b["h"] for b, _ in g), -max(b["b"] for b, _ in g), min(str(b["id"]) for b, _ in g)))
            top = groups[0]
            pw, ph, pu = max(b["b"] for b, _ in top), max(b["h"] for b, _ in top), top[0][1]
            if len(top) == 2 and top[0][0]["e"]["section"] == top[1][0]["e"]["section"]:
                self.beams[find(top[1][0]["id"])]["run"] = find(top[0][0]["id"])
            ext = 0.0
            for g in groups[1:]:
                for b, u in g:
                    sin = abs(float(u[0] * pu[1] - u[1] * pu[0]))
                    if sin < 0.05:                       # nearly parallel: no crossing to cut at
                        continue
                    b["cut"][nid] = min(pw / 2 / sin, b["L"])
                    ext = max(ext, b["b"] / 2 / sin)
                    c = max(min(b["h"], ph) - max(b["side"]), 0.0) * b["b"] / sin
                    if len(top) == 2:                    # contact area shared by the two halves of the through beam
                        for tb, _ in top:
                            tb["contact"] += c / 2
                    else:
                        top[0][0]["contact"] += c
            if len(top) == 1:                            # corner without a column: the first beam runs to the outer face
                top[0][0]["cut"][nid] = -ext
                if ext and not self._on_wall(nid):       # and shows its end there
                    top[0][0]["ends"] += top[0][0]["b"] * top[0][0]["h"]
        for b in self.beams.values():
            b["Lc"] = max(b["L"] - sum(b["cut"].values()), 0.0)
        for b in self.beams.values():
            b["run"] = find(b["id"])
        runs: dict[str, list] = {}
        for b in self.beams.values():
            runs.setdefault(b["run"], []).append(b)
        for bs in runs.values():                         # place of every member in its clear span
            u = self.xyz[bs[0]["e"]["j"]] - self.xyz[bs[0]["e"]["i"]]
            bs.sort(key=lambda b: float((self.xyz[b["e"]["i"]] + self.xyz[b["e"]["j"]]) @ u))
            x = 0.0
            for b in bs:
                b["span"], x = (x, sum(q["Lc"] for q in bs)), x + b["Lc"]

    def _on_wall(self, nid):
        return any(nid in w.get("corners", []) for w in self.m.get("walls") or [])

    # ---- formwork of members
    def column_formwork(self, c) -> float:
        return max(2 * (c["b"] + c["h"]) * c["L"] - c["contact"], 0.0)

    def beam_formwork(self, b) -> float:
        return max(b["Lc"] * (b["b"] + 2 * b["h"] - sum(b["side"])) - b["contact"] + b["ends"], 0.0)

    # ---- slabs
    def slab_area(self, s: dict) -> dict:
        """Net area between the beam faces, free edge length and whether the panel is a plain rectangle."""
        C = [self.xyz[n] for n in s["corners"]]
        n = len(C)
        gross = float(np.linalg.norm(sum(np.cross(C[k] - C[0], C[k + 1] - C[0]) for k in range(1, n - 1)))) / 2
        nrm = np.cross(C[1] - C[0], C[-1] - C[0])
        nrm = nrm / np.linalg.norm(nrm)
        cut, under, open_ = [], [], []                             # per edge: slab stops at, soffit stops at, length left open
        for k in range(n):
            p, q = C[k], C[(k + 1) % n]
            L = float(np.linalg.norm(q - p))
            perp = np.cross(nrm, (q - p) / L)
            ch = max(math.hypot(perp[0], perp[1]), 0.2)            # sloping panel: beam width measured along the slope
            d = cov = 0.0
            for b in self.beams.values():
                ov = _overlap(p, q, self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]])
                if ov > 1e-6:
                    d += b["b"] / 2 / ch * ov / L
                    cov += ov
            on = lambda t: max(_overlap(p, q, self.xyz[t["corners"][i]], self.xyz[t["corners"][(i + 1) % len(t["corners"])]])       # noqa: E731, B023
                               for i in range(len(t["corners"])))
            joined = sum(on(t) for t in self.m.get("slabs") or [] if t is not s)
            wall = sum(on(w) * float(w["thickness"]) / 2 for w in self.m.get("walls") or []) / L if not cov else 0.0
            under.append(d + wall)                                 # a wall below the edge: no soffit over it,
            cut.append(d - (wall if joined < 1e-6 else 0.0))       # and an outer slab edge runs to the outer face of the wall
            open_.append(max(L - max(cov, joined), 0.0))
        free = 0.0
        for k in range(n):
            if open_[k] > 1e-6:
                L, u = float(np.linalg.norm(C[(k + 1) % n] - C[k])), C[(k + 1) % n] - C[k]
                ends = max(self._half(s["corners"][k], u / L), under[k - 1]) + max(self._half(s["corners"][(k + 1) % n], u / L), under[(k + 1) % n])
                free += open_[k] - (ends if open_[k] > L - 1e-6 else 0.0)
        inner = sum(b["b"] * min(b["Lc"] / b["L"], 1.0) * _clip(self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]], C) for b in self.beams.values()) if n == 4 else 0.0
        rect = n == 4 and abs((C[1] - C[0]) @ (C[3] - C[0])) < 1e-3 * gross and np.linalg.norm(C[0] + C[2] - C[1] - C[3]) < 1e-3
        if not rect:
            net = gross - sum(cut[k] * float(np.linalg.norm(C[(k + 1) % n] - C[k])) for k in range(n)) - inner
            over = sum((under[k] - cut[k]) * float(np.linalg.norm(C[(k + 1) % n] - C[k])) for k in range(n))
            return {"gross": gross, "net": max(net, 0.0), "soffit": max(net - over, 0.0), "free": free, "rect": False, "a": None, "b": None}
        a, b_ = float(np.linalg.norm(C[1] - C[0])), float(np.linalg.norm(C[3] - C[0]))
        e1, e2 = (C[1] - C[0]) / a, (C[3] - C[0]) / b_

        def area(v):
            """Rectangle inside the edge strips v, less the column corners that stick out of the strips."""
            out = max(a - v[1] - v[3], 0.0) * max(b_ - v[0] - v[2], 0.0) - inner
            for k, (eu, ev) in enumerate(((3, 0), (1, 0), (1, 2), (3, 2))):
                if self.col_at.get(s["corners"][k]):
                    out -= max(self._half(s["corners"][k], e1) - v[eu], 0.0) * max(self._half(s["corners"][k], e2) - v[ev], 0.0)
            return max(out, 0.0)
        return {"gross": gross, "net": area(cut), "soffit": area(under), "free": free, "rect": True, "a": a, "b": b_}

    def _slab_on_columns(self):
        """Column faces against a slab edge without a beam (the faces beside a beam are counted with the beam)."""
        for s in self.m.get("slabs") or []:
            C = [self.xyz[n] for n in s["corners"]]
            if len(C) != 4 or np.ptp([c[2] for c in C]) > 1e-3:
                continue
            has = [any(_overlap(C[k], C[(k + 1) % 4], self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]]) > 1e-6 for b in self.beams.values()) for k in range(4)]
            for k, nid in enumerate(s["corners"]):
                below = next((c for c in self.col_at.get(nid, []) if c["top"] == nid), None)
                if below:
                    u, v = C[(k + 1) % 4] - C[k], C[k - 1] - C[k]
                    below["contact"] += float(s["thickness"]) * (self._half(nid, v / np.linalg.norm(v)) * (not has[k])
                                                                 + self._half(nid, u / np.linalg.norm(u)) * (not has[k - 1]))

    # ---- walls
    def wall_area(self, w: dict) -> tuple[float, float]:
        """(clear width, clear height) of a rectangular vertical wall."""
        C = [self.xyz[n] for n in w["corners"]]
        zs = sorted(float(c[2]) for c in C)
        H = zs[-1] - zs[0]
        base = [(n, self.xyz[n]) for n in w["corners"] if self.xyz[n][2] < zs[0] + 1e-3]
        W = max((float(np.linalg.norm(p[1] - q[1])) for p in base for q in base), default=0.0)
        if W <= 0 or H <= 0:
            return 0.0, 0.0
        d = (base[-1][1] - base[0][1]) / W
        top = [self.xyz[n] for n in w["corners"] if self.xyz[n][2] > zs[-1] - 1e-3]
        dep = 0.0
        if len(top) >= 2:
            for b in self.beams.values():
                dep = max(dep, b["h"] * min(_overlap(top[0], top[-1], self.xyz[b["e"]["i"]], self.xyz[b["e"]["j"]]) * 1e3, 1.0))
            if not dep:
                dep = max((float(s["thickness"]) for s in self.m.get("slabs") or [] if _shares_edge(self, s, top[0], top[-1])), default=0.0)
        return max(W - sum(self._half(n, d) for n, _ in base), 0.0), max(H - dep, 0.0)


def _shares_edge(g: Geometry, s: dict, p, q) -> bool:
    c = s["corners"]
    return any(_overlap(p, q, g.xyz[c[k]], g.xyz[c[(k + 1) % len(c)]]) > 0.5 * np.linalg.norm(q - p) for k in range(len(c)))


def _clip(p, q, C) -> float:
    """Length of the segment p-q strictly inside a 4-corner panel (0 when it runs along an edge or outside its plane)."""
    e1, e2 = C[1] - C[0], C[3] - C[0]
    G = np.array([[e1 @ e1, e1 @ e2], [e1 @ e2, e2 @ e2]])
    if abs(np.linalg.det(G)) < 1e-9:
        return 0.0
    uv = []
    for x in (p, q):
        w = x - C[0]
        k = np.linalg.solve(G, np.array([w @ e1, w @ e2]))
        if np.linalg.norm(C[0] + k[0] * e1 + k[1] * e2 - x) > 1e-3:
            return 0.0
        uv.append(k)
    lo, hi = 0.0, 1.0
    for a in (0, 1):
        s0, ds = uv[0][a], uv[1][a] - uv[0][a]
        if abs(ds) < 1e-9:
            if s0 < 1e-6 or s0 > 1 - 1e-6:
                return 0.0
            continue
        t0, t1 = sorted(((0 - s0) / ds, (1 - s0) / ds))
        lo, hi = max(lo, t0), min(hi, t1)
    return max(hi - lo, 0.0) * float(np.linalg.norm(q - p))


# ------------------------------------------------------------------------------------------------ bars of the parts
def count(clear: float, s: float) -> int:
    """Number of bars at spacing s over a clear length: length / spacing + 1."""
    return int(math.ceil(clear / s - 1e-6)) + 1 if clear > 1e-6 else 0


def _set(text) -> list[tuple[int, str]]:
    return [(int(n), b) for n, b in re.findall(r"(\d+)-((?:DB|RB)\d+)", str(text or ""))]


def hook(ds: float) -> float:
    return max(6 * ds, HOOK_MIN)


def stirrup_length(b: float, h: float, cover: float, bar: str) -> float:
    """Closed stirrup: centre-line perimeter + two 135-degree hooks (bend deductions neglected)."""
    ds = BARS[bar][0] / 100
    return 2 * ((b - 2 * cover - ds) + (h - 2 * cover - ds)) + 2 * hook(ds)


def beam_bars(b: dict, rb: dict, cover: float, first: bool, span: tuple | None = None) -> list[tuple]:
    """[(position th, position en, bar, number, length)] of one beam member; ``first``: first member of its span. ``span``: (start of the member
    in the clear span, clear span) for the closer hoops at both ends of the span."""
    out = []
    for key, th, en in (("top", "เหล็กบน", "top"), ("bottom", "เหล็กล่าง", "bottom")):
        out += [(th, en, bar, n, b["L"]) for n, bar in _set(rb.get(key))]
    out += [("เหล็กข้าง", "side", bar, 2 * n, b["L"]) for n, bar in _set(rb.get("side"))]
    n = max(count(b["Lc"], rb["tie_s"]) - (0 if first else 1), 0)
    if rb.get("hoop") and span:
        n = len(hoop_run(span[0], span[0] + b["Lc"], 0.0, span[1], rb))
    out.append(("เหล็กปลอก", "stirrups", rb["tie_bar"], n, stirrup_length(b["b"], b["h"], cover, rb["tie_bar"])))
    ds = BARS[rb["tie_bar"]][0] / 100
    if int(rb.get("legs", 2)) > 2:
        out.append(("ขาปลอกใน", "inner legs", rb["tie_bar"], n * (int(rb["legs"]) - 2), b["h"] - 2 * cover - ds + 2 * hook(ds)))
    return out


def column_bars(c: dict, rb: dict, cover: float, clear: float) -> list[tuple]:
    out = [("เหล็กยืน", "main", bar, n, c["L"]) for n, bar in _set(rb.get("bars"))]
    ds = BARS[rb["tie_bar"]][0] / 100
    n = count(clear, rb["tie_s"])
    if rb.get("hoop") and clear > 0:                    # with the closer hoops at both ends, over the lap in the middle and through the joint
        lap = rb["hoop"]["lap"]
        n = len(hoop_run(0.0, clear, 0.0, clear, rb, ((clear - lap) / 2, (clear + lap) / 2))) + max(math.ceil((c["L"] - clear) / rb["hoop"]["s"] - 1e-6) - 1, 0)
    out.append(("เหล็กปลอก", "ties", rb["tie_bar"], n, stirrup_length(c["b"], c["h"], cover, rb["tie_bar"])))
    ys, zs = column_ties({"b": c["b"], "h": c["h"], "cover": cover, "rebar": rb})
    for k, w in ((len(ys), c["h"]), (len(zs), c["b"])):
        if k:
            out.append(("เหล็กปลอกขวาง", "crossties", rb["tie_bar"], n * k, w - 2 * cover - ds + 2 * hook(ds)))
    return out


def footing_bars(g: dict) -> list[tuple]:
    out, c, t = [], g["cover"] / 100, g["t"]
    for ax, size in (("x", g["B"]), ("y", g["L"])):
        rb = g["rebar"].get(ax)
        if not rb:
            continue
        leg = min(rb.get("hook_leg", 12 * BARS[rb["bar"]][0]) / 100, t - 2 * c) if rb.get("hook") else 0.0
        out.append((f"เหล็กล่าง แนว {ax.upper()}", f"bottom, along {ax.upper()}", rb["bar"], rb["n"], size - 2 * c + 2 * leg))
    dw = g["rebar"].get("dowels")
    if dw and dw.get("bar") and g["column"]["kind"] in ("rc", "pedestal") and out:
        db = BARS[dw["bar"]][0] / 100
        z0 = c + sum(BARS[g["rebar"][ax]["bar"]][0] / 100 for ax in ("x", "y")) + 0.01
        out.append(("เหล็กเสาในฐานราก", "column bars in the footing", dw["bar"], dw["n"], t - z0 + 12 * db))
    return out


def wall_bars(g: dict) -> list[tuple]:
    """Bars of one wall (one storey) as on its detail drawing: vertical bars over the storey height, laps not included."""
    rb, H, lw, t, c = g["rebar"], g["H"], g["lw"], g["t"], g["rebar"]["cover"] / 100
    v, h, e, two = rb["v"], rb["h"], rb["ends"], rb["layers"] == 2
    dh = BARS[h["bar"]][0] / 100
    leg = min(12 * dh, (t - 2 * c) * 0.9) if two else 0.0                      # as in wall_draw.section
    out = [("เหล็กยืน", "vertical", v["bar"], v["n"] * rb["layers"], H),
           ("เหล็กนอน", "horizontal", h["bar"], rb["layers"] * count(H, h["s"] / 100), lw - 2 * c + 2 * leg)]
    zones = (g.get("boundary") or {}).get("zones") or []
    if zones:                                                                   # boundary elements: their bars take the place of the others there
        from .wall_draw import _v_positions
        out[0] = (*out[0][:3], len(_v_positions(g)[1]) * rb["layers"], H)
        ends = 2 - sum(z["column"] is None for z in zones)
        if e and ends:
            out.append(("เหล็กยืนปลายผนัง", "vertical, wall ends", e["bar"], ends * e["n"], H))
        for z in zones:
            dt = BARS[z["hoop"]["bar"]][0] / 100
            n, a, b = count(H, z["hoop"]["s"]), z["len"] - c - dt, t - 2 * c - dt
            out.append(("เหล็กยืนชิ้นส่วนขอบเขต", "vertical, boundary element", z["bar"], z["n"], H))
            out.append(("เหล็กปลอกชิ้นส่วนขอบเขต", "hoops, boundary element", z["hoop"]["bar"], n, 2 * (a + b) + 2 * hook(dt)))
            if len(z["x"]) > 2:
                out.append(("เหล็กปลอกขวางชิ้นส่วนขอบเขต", "crossties, boundary element", z["hoop"]["bar"], n * (len(z["x"]) - 2), b + 2 * hook(dt)))
    elif e:
        out.append(("เหล็กยืนปลายผนัง", "vertical, wall ends", e["bar"], 2 * e["n"], H))
        if e.get("tie"):
            db, dt = BARS[e["bar"]][0] / 100, BARS[e["tie"]["bar"]][0] / 100
            a, b = (e["cols"] - 1) * e["step"] / 100 + db + dt, t - 2 * (c + dh) - dt
            out.append(("เหล็กปลอกปลายผนัง", "ties at the wall ends", e["tie"]["bar"], 2 * count(H, e["tie"]["s"] / 100), 2 * (a + b) + 2 * hook(dt)))
    return out


def wall_starters(g: dict, f: dict) -> list[tuple]:
    """Vertical bars of a wall (type ``g``) from the mat of its footing (type ``f``) to the top of the footing, hooked on the mat."""
    z0 = f["cover"] / 100 + sum(BARS[f["rebar"][k]["bar"]][0] / 100 for k in ("T", "L"))
    out = []
    for th, en, bar, n in [("เหล็กยืนผนังในฐานราก", "wall bars in the footing", g["rebar"]["v"]["bar"], g["rebar"]["v"]["n"] * g["rebar"]["layers"])] + \
            ([("เหล็กปลายผนังในฐานราก", "wall end bars in the footing", g["rebar"]["ends"]["bar"], 2 * g["rebar"]["ends"]["n"])] if g["rebar"]["ends"] else []):
        out.append((th, en, bar, n, f["t"] - z0 + max(12 * BARS[bar][0] / 100, 0.15)))
    return out


def strip_bars(g: dict) -> list[tuple]:
    """Bars of a footing under walls: every strip has its full mat, also where two strips cross (as drawn)."""
    c, t, rb, out = g["cover"] / 100, g["t"], g["rebar"], []
    T, L = rb["T"], rb["L"]
    leg = min(12 * BARS[T["bar"]][0] / 100, t - 2 * c) if T["hook"] else 0.0
    lng = [(r[2] - r[0]) if q["axis"] == 0 else (r[3] - r[1]) for q, r in zip(g["segments"], g["rects"])]
    for ln in lng:
        out.append(("เหล็กล่าง ขวางฐาน", "bottom, across", T["bar"], count(ln, T["s"] / 100), g["B"] - 2 * c + 2 * leg))
        out.append(("เหล็กล่าง ตามยาวฐาน", "bottom, along", L["bar"], L["n"], ln - 2 * c))
        if rb["top"]:
            out.append(("เหล็กบน ตามยาวฐาน", "top, along", rb["top"]["bar"], rb["top"]["n"], ln - 2 * c))
    return out


def _grown(rects, d: float) -> float:
    """Area of the union of rectangles, each made larger by ``d`` on all sides."""
    R = [(a - d, b - d, c + d, e + d) for a, b, c, e in rects]
    xs, ys = sorted({v for r in R for v in (r[0], r[2])}), sorted({v for r in R for v in (r[1], r[3])})
    return sum((x1 - x0) * (y1 - y0) for x0, x1 in zip(xs, xs[1:]) for y0, y1 in zip(ys, ys[1:])
               if any(r[0] < (x0 + x1) / 2 < r[2] and r[1] < (y0 + y1) / 2 < r[3] for r in R))


def slab_bars(p: dict, g: dict) -> list[tuple]:
    """Bars of one panel with the group's bars and the extents of the detail drawing."""
    c, t, out = g["cover"] / 100, g["t"], []
    dims = (p["a"], p["b"])
    short = 0 if p["a"] <= p["b"] else 1
    faces = {int(k): v for k, v in p["faces"].items()}
    for ax in (short, 1 - short):
        tag, th = ("S", "ด้านสั้น") if ax == short else ("L", "ด้านยาว")
        en = "short" if ax == short else "long"
        wide = dims[1 - ax] - sum(faces[1 - ax])
        ends = [e for e in p["edges"] if e["axis"] == ax]
        rb = g["rebar"][f"{tag}_bot"]
        L = dims[ax] + sum(max(e["bw"] / 2 - GAP, 0.0) if e["supported"] else -c for e in ends)
        out.append((f"เหล็กล่าง {th}", f"bottom, {en} span", rb["bar"], count(wide, rb["s"] / 100), L))
        rb = g["rebar"][f"{tag}_top"]
        ln = dims[ax] - sum(faces[ax])
        for e in ends:
            if not e["supported"]:
                continue
            cant = p["kind"] == "cantilever"
            L = dims[ax] - c if cant else e["bw"] / 2 + g["top_ext"] * ln
            if not e["continuous"]:                 # into the edge beam with a hook (as drawn); a cantilever also as far back
                L += max(e["bw"] / 2 - GAP, 0.0) + min(0.15, (e.get("bh") or 2.5 * t) - 2 * c) + (L if cant else 0.0)
            out.append((f"เหล็กบน {th}", f"top, {en} span", rb["bar"], count(wide, rb["s"] / 100), L))
    return out


def stair_bars(g: dict, variant: str) -> list[tuple]:
    """Bars of one flight with its half landing, lengths measured on the detail drawing."""
    from .rebar_draw import BAR
    from .stair_draw import TOP, section
    c, w, rb = g["cover"] / 100, g["geometry"]["width"], g["rebar"]
    run = lambda pts: sum(math.dist(a, b) for a, b in zip(pts[:-1], pts[1:]))      # noqa: E731
    F = section(g, variant)
    bottom = [run(it[1]) for it in F.items if it[0] == "poly" and it[3] == BAR]
    top = [run(it[1]) for it in F.items if it[0] == "poly" and it[3] == TOP]
    dots = sum(1 for it in F.items if it[0] == "dot")
    n = lambda k: count(w - 2 * c, rb[k]["s"] / 100)                               # noqa: E731
    out = [("เหล็กล่าง", "bottom", rb["bot"]["bar"], n("bot"), L) for L in bottom]
    out += [("เหล็กบน", "top", rb[k]["bar"], n(k), L) for k, L in zip(("top0", "top1"), top)]
    out.append(("เหล็กกระจาย", "distribution", rb["dist"]["bar"], dots, w - 2 * c))
    return out


# ------------------------------------------------------------------------------------------------ the take-off
def _designs(model: dict, rc_options: dict | None, have: dict | None) -> dict:
    from .typical import design_all
    have = dict(have or {})
    try:
        return design_all(model, rc_options or {}, have.pop("results", None), have)
    except (ModelError, ValueError, KeyError, np.linalg.LinAlgError) as exc:
        return {"rc": None, "fdn": None, "sdn": None, "stn": None, "wln": None, "wfn": None, "eqd": None, "errors": [f"The model could not be analysed: {exc}"]}


def takeoff(model: dict, rc_options: dict | None = None, have: dict | None = None, ds: dict | None = None) -> dict:
    """Pieces of concrete / formwork and of reinforcement, before the user's allowances and prices. ``have``: some of the designs, the others are
    made here; ``ds``: all of them.

    concrete rows: cat, level, item (material id), type, part, n, w, t, L | area, formwork per piece, ids.
    bar rows:      cat, level, type, pos, bar, pieces, n per piece, length, ids."""
    G = Geometry(model)
    ds = ds or _designs(model, rc_options, have)
    conc: OrderedDict = OrderedDict()
    bars: OrderedDict = OrderedDict()
    miss: OrderedDict = OrderedDict()
    warn: list[str] = list(ds["errors"])

    def add(cat, level, item, typ, part, ident, w, t, L=None, area=None, form=0.0, n=1):
        """n x (w x t x L) or n x (area x t); form = formwork of one piece."""
        dims = (_r(w) if w is not None else None, _r(t), _r(L) if L is not None else None, _r(area) if area is not None else None)
        r = conc.setdefault((cat, level, item, typ, part, *dims, _r(form)),
                            {"cat": cat, "level": level, "item": item, "type": typ, "part": part, "n": 0, "w": dims[0], "t": dims[1],
                             "L": dims[2], "area": dims[3], "form": _r(form), "ids": []})
        r["n"] += n
        r["ids"].append(ident)

    grades: dict[str, set] = {}

    def steel(cat, level, typ, ident, rows, ok=True, src=None):
        for th, en, bar, n, L in rows:
            if n <= 0 or L <= 0:
                continue
            if cat in GRADE_OF:
                d_ = ds[GRADE_OF[src or cat]] or {}
                g_ = (d_.get("options") or {}).get("grade", "SD40")
            else:
                g_ = hoop_grade(bar, rc["options"]) if "ปลอก" in th else rc["options"]["main_grade"]
            grades.setdefault(bar, set()).add("SR24" if bar.startswith("RB") and g_.startswith("SD") else g_)
            r = bars.setdefault((cat, level, typ, th, bar, n, _r(L, 3), ok),
                                {"cat": cat, "level": level, "type": typ, "pos": th, "pos_en": en, "bar": bar, "pieces": 0, "n": n,
                                 "L": _r(L, 3), "ok": ok, "ids": []})
            r["pieces"] += 1
            r["ids"].append(ident)

    def missing(cat, typ, ident, status, reason, has_bars, util=None):
        """One line per type and reason; ``util``: ratio of the failing check, the largest one is shown."""
        r = miss.setdefault((cat, typ, status, reason), {"cat": cat, "type": typ, "status": status, "reason": reason, "bars": has_bars,
                                                         "util": [], "ids": []})
        r["ids"].append(ident)
        if util is not None:
            r["util"].append(util)

    def why(d):
        """(reason, ratio) of a design that fails, ("", None) otherwise."""
        util, name = d.get("util"), (d.get("governing") or {}).get("name") or ""
        return (name, util) if d.get("status") == "fail" and util is not None and name else ("", None)

    # ---- beams and columns
    rc = ds["rc"]
    kinds, names = {}, {}
    cover = 0.04
    if rc:
        from .typical import types_of
        cover = rc["options"]["cover"]
        mt = types_of(model, ds)
        for t in mt["beams"] + mt["columns"]:
            for i in t["members"]:
                kinds[i], names[i] = t["rebar"], t["name"]

    def member(it, cat, level, rows_of):
        i, d = it["id"], (rc or {"members": {}})["members"].get(it["id"], {})
        if i in kinds:
            steel(cat, level, names[i], i, rows_of(kinds[i]))
            return names[i]
        rb = d.get("rebar")
        st = d.get("status") or "not_run"
        text, util = why(d)
        missing(cat, it["e"]["section"], i, st, text or d.get("reason") or "not designed", bool(rb), util)
        if rb:
            steel(cat, level, it["e"]["section"], i, rows_of(rb), ok=False)
        return it["e"]["section"]

    for it in G.cols.values():
        below = [b["h"] for b in G.beams.values() if it["top"] in (b["e"]["i"], b["e"]["j"])]
        clear = max(it["L"] - max(below, default=0.0), 0.0)
        typ = member(it, "column", "", lambda rb, c=it, cl=clear: column_bars(c, rb, cover, cl))
        add("column", "", it["mat"], typ, "เสา", it["id"], it["b"], it["h"], it["L"], form=G.column_formwork(it))
    for it in G.beams.values():
        e = it["e"]
        z = max(G.xyz[e["i"]][2], G.xyz[e["j"]][2])
        gb = str(e.get("label", "")).lower().startswith("ground beam")
        cat, level = ("ground_beam", "") if gb else ("beam", G.level_name(e, z))
        typ = member(it, cat, level, lambda rb, b=it: beam_bars(b, rb, cover, b["run"] == b["id"], b["span"]))
        add(cat, level, it["mat"], typ, "คานคอดิน" if gb else "คาน", it["id"], it["b"], it["h"], it["Lc"], form=G.beam_formwork(it))
    for it in G.other:                              # inclined columns, round columns, concrete braces: gross section x length
        e, p = it["e"], section_properties(it["sec"])
        shape = it["sec"].get("shape", "rect")
        per = 2 * (it["b"] + it["h"]) if it["rect"] else math.pi * float(it["sec"]["d"]) if shape == "circle" else 0.0
        cat = "column" if e["type"] == "column" else "beam"
        level = "" if cat == "column" else G.level_name(e, max(G.xyz[e["i"]][2], G.xyz[e["j"]][2]))
        add(cat, level, it["mat"], e["section"], "เสา/ชิ้นส่วนอื่น (คิดเต็มความยาว)", e["id"], None, it["L"], area=p.A, form=per * it["L"])
        missing(cat, e["section"], e["id"], "not_covered", "section or position not covered by the RC design", False)
        if not per:
            warn.append(f"{e['id']}: formwork not measured (section shape '{shape}').")

    # ---- footings
    fdn = ds["fdn"]
    g_of = {n: g for g in (fdn or {}).get("groups", []) for n in g["nodes"]}
    foot, wfn, on_walls = [], ds.get("wfn"), set(wall_footing_nodes(model))
    for s in model.get("supports", []):
        f_ = s.get("footing")
        if not f_ or s["node"] in on_walls:              # this column stands on the footing of the walls
            continue
        B, L, t = float(f_["B"]), float(f_["L"]), float(f_["t"])
        g = g_of.get(s["node"])
        ident = f_.get("label") or s["node"]
        col = next((c for c in G.cols.values() if s["node"] in (c["e"]["i"], c["e"]["j"])), None)
        mat = col["mat"] if col else next((sec.get("material") for sec in model["sections"].values()
                                           if G.mats.get(sec.get("material", ""), {}).get("kind") == "concrete"), None) or "concrete"
        typ = g["name"] if g else "F"
        add("footing", "", mat, typ, "ฐานราก", ident, B, t, L, form=2 * (B + L) * t)
        foot.append({"type": typ, "id": ident, "B": B, "L": L, "t": t, "stub": (col["c1"], col["c2"]) if col else (0.0, 0.0)})
        if not g:
            missing("footing", typ, ident, "not_run", "footing not designed", False)
            continue
        rows = footing_bars(g) if g.get("rebar") else []
        ok = g["status"] == "ok"
        steel("footing", "", typ, ident, rows, ok=ok)
        if not ok:
            flag = next((x["text"] for x in g.get("flags", []) if x.get("level") == "error"), "")
            text, util = why(g)
            missing("footing", typ, ident, g["status"], text or g.get("reason") or flag or "not covered by the footing design", bool(rows), util)

    # ---- footings under walls
    strips, strip_of = [], {}
    for g in (wfn or {}).get("groups", []):
        flag = next((x["text"] for x in g["flags"] if x.get("level") == "error"), "")
        for pl, label in zip(g["places"], g["members"]):
            strip_of.update({w: g for w in pl["walls"]})
            if not g["rebar"]:
                missing("footing", g["name"], label, g["status"], flag or "not covered by the design of the footings under walls", False)
                continue
            edge = sum(abs(x1 - x0) + abs(y1 - y0) for x0, y0, x1, y1 in outline(g["rects"]))
            add("footing", "", g["segments"][0]["material"], g["name"], "ฐานรากใต้ผนัง", label, None, g["t"], area=g["area"], form=edge * g["t"])
            stub = _grown([r for q in g["segments"] for r in wall_parts(q)], 0.0)
            strips.append({"type": g["name"], "id": label, "rects": g["rects"], "area": g["area"], "t": g["t"], "stub": stub, "piles": (g["piles"] or {}).get("n", 0)})
            ok = g["status"] == "ok"
            steel("footing", "", g["name"], label, strip_bars(g), ok=ok, src="wall_footing")
            if not ok:
                text, util = why(g)
                missing("footing", g["name"], label, g["status"], text or flag or "not covered by the design of the footings under walls", True, util)
    if not wfn:
        for w in model.get("walls") or []:
            if any(w["id"] in q["walls"] for q in wall_lines(model)):
                missing("footing", "WF", w.get("label") or w["id"], "not_run", "footing under the wall not designed", False)
    else:
        for x in wfn["not_covered"]:
            missing("footing", "WF", x["label"], "not_covered", x["reason"], False)

    # ---- slabs and stairs
    sdn, stn = ds["sdn"], ds["stn"]
    slab_of = {i: g for g in (sdn or {}).get("groups", []) for i in g["members"]}
    panel = {p["id"]: p for p in (sdn or {}).get("panels", [])}
    flight_of = {i: g for g in (stn or {}).get("groups", []) for i in g["members"]}
    nc = {x["id"]: x["reason"] for x in (sdn or {}).get("not_covered", []) if "id" in x}
    lands = {}
    for s in model.get("slabs") or []:
        k = STAIR_LABEL.match(str(s.get("label", "")))
        if k and k["part"] == "landing":
            lands[k["name"]] = s
    fdone = set()
    for s in model.get("slabs") or []:
        a, t = G.slab_area(s), float(s["thickness"])
        z = [G.xyz[n][2] for n in s["corners"]]
        mat = s.get("material") or next((v.get("material") for v in model["sections"].values()), "")
        label = s.get("label") or s["id"]
        slope = max(z) - min(z) > 1e-3
        if s.get("role") in ("stair", "landing") or slope:
            g = flight_of.get(s["id"])
            k = STAIR_LABEL.match(str(s.get("label", "")))
            typ = g["name"] if g else next((flight_of[f["id"]]["name"] for f in model["slabs"] if k and f["id"] in flight_of
                                            and str(f.get("label", "")).startswith(k["name"] + " flight")), "ST")
            geo = (g or {}).get("geometry") or {}
            n = int(geo.get("n_risers") or 0)
            side = 0.0
            if slope and a["rect"]:                       # both sides of the waist; the step triangles are on the row below
                lng = math.hypot(geo["Lf"], geo["rise"]) if n else max(a["a"], a["b"])
                side = 2 * lng * t
            add("stair", "", mat, typ, "ชานพัก" if s.get("role") == "landing" else "ท้องบันได (waist)", label, None, t, area=a["net"],
                form=a["soffit"] + side + (0.0 if slope else a["free"] * t))
            if n:                                         # triangles = riser / 2 x going x width per step
                r_, gg = geo["rise"] / n, geo["Lf"] / n
                add("stair", "", mat, typ, "ขั้นบันได", label, geo["width"], r_ / 2, gg, form=r_ * geo["width"] + r_ * gg, n=n)
            elif slope:
                warn.append(f"{label}: steps not counted (stair form not covered by the stair design).")
            if g:
                z_land = G.xyz[lands[k["name"]]["corners"][0]][2] if k and k["name"] in lands else max(z)
                v = "up" if abs(z_land - max(z)) < abs(z_land - min(z)) else "down"
                ok = g["status"] == "ok"
                steel("stair", "", typ, label, stair_bars(g, v), ok=ok)
                if not ok:
                    missing("stair", typ, label, g["status"], why(g)[0] or "not covered", True, why(g)[1])
                fdone.add(k["name"] if k else label)
            elif s.get("role") != "landing" or (k and not any(str(f.get("label", "")).startswith(k["name"] + " flight") and f["id"] in flight_of
                                                              for f in model["slabs"])):
                missing("stair", typ, label, "not_covered", "stair form not covered by the stair design", False)
            continue
        level = G.level_name(s, float(np.mean(z)))
        g = slab_of.get(s["id"])
        typ = g["name"] if g else "S"
        add("slab", level, mat, typ, "พื้น", label, None, t, area=a["net"], form=a["soffit"] + a["free"] * t)
        if g and s["id"] in panel:
            ok = g["status"] == "ok"
            steel("slab", level, typ, label, slab_bars(panel[s["id"]], g), ok=ok)
            if not ok:
                missing("slab", typ, label, g["status"], why(g)[0] or "not covered", True, why(g)[1])
        else:
            missing("slab", typ, label, "not_covered" if s["id"] in nc else "not_run", nc.get(s["id"]) or "slab not designed", False)
        if not a["rect"]:
            warn.append(f"{label}: not a rectangle, area between beam faces is approximate.")

    # ---- walls
    wln = ds.get("wln")
    wall_type = {i: g for g in (wln or {}).get("groups", []) for ids in g["members"] for i in ids}
    left = {x["id"]: x["reason"] for x in (wln or {}).get("not_covered", [])}
    for w in model.get("walls") or []:
        W, H = G.wall_area(w)
        t = float(w["thickness"])
        label = w.get("label") or w["id"]
        mat = w.get("material") or next((v.get("material") for v in model["sections"].values()), "")
        g = wall_type.get(w["id"])
        typ = g["name"] if g else f"ผนังหนา {t * 100:g} ซม."
        if W * H > 0:
            add("wall", "", mat, typ, "ผนัง", label, W, t, H, form=2 * W * H)
        if not g:
            missing("wall", f"t = {t * 100:g} cm", label, "not_covered" if w["id"] in left else "not_run", left.get(w["id"]) or "wall not designed", False)
    for g in (wln or {}).get("groups", []):
        ok = g["status"] == "ok"
        for ids, label in zip(g["members"], g["labels"]):
            steel("wall", "", g["name"], label, wall_bars(g), ok=ok)
            f = strip_of.get(ids[0])
            if f and f["rebar"]:
                steel("footing", "", f["name"], label, wall_starters(g, f), ok=ok and f["status"] == "ok", src="wall")
            if not ok:
                missing("wall", g["name"], label, g["status"], why(g)[0] or "not covered", True, why(g)[1])

    piles = None
    extra = sum(q["piles"] for q in strips)
    if (fdn and fdn.get("type") == "piles" and foot) or extra:
        p, _, _ = pile_inputs(model)
        own = p["n"] * len(foot) if (fdn or {}).get("type") == "piles" else 0
        piles = {"n": own + extra, "per_footing": p["n"] if own else None, "walls": extra, "shape": p["shape"], "size": p["size"], "length": p["length"],
                 "assumed": not (model.get("connections") or {}).get("piles")}
    lean = ((fdn or {}).get("options") or (wfn or {}).get("options") or {}).get("lean", 0.05)
    return {"concrete": list(conc.values()), "bars": list(bars.values()), "missing": list(miss.values()), "footings": foot, "strips": strips,
            "piles": piles, "lean": lean, "warnings": warn, "has_concrete": bool(conc), "grades": grades}


def designs(model: dict, rc_options: dict | None = None) -> tuple[dict, dict]:
    """(finished designs of ``design_all`` with the analysis results as "res", take-off) of a model. They need a full analysis and design; the
    dialogs ask again for every changed price or option, so the last ones are kept. Do not change what comes back."""
    key = hashlib.sha1(json.dumps([model, rc_options or {}], sort_keys=True, default=str).encode()).hexdigest()
    with _LOCK:                                        # a second request for the same model waits for the first one
        if key not in _CACHE:
            from .analysis import analyze
            try:
                res = analyze(model)
            except (ModelError, ValueError, KeyError, np.linalg.LinAlgError):
                res = None                             # _designs says why
            ds = {**_designs(model, rc_options, {"results": res} if res else None), "res": res or {}}
            _CACHE[key] = ds, takeoff(model, rc_options, ds=ds)
            while len(_CACHE) > 3:
                _CACHE.popitem(last=False)
        _CACHE.move_to_end(key)
        return _CACHE[key]


def _cached(model: dict, rc_options: dict | None) -> dict:
    return designs(model, rc_options)[1]


def bar_name(bar: str, grades: dict) -> tuple[str, str]:
    g = "/".join(sorted(grades.get(bar, ())))
    th, en = ("เหล็กเส้นกลม", "Round bar") if bar.startswith("RB") else ("เหล็กข้ออ้อย", "Deformed bar")
    return f"{th} {bar}" + (f" ({g})" if g else ""), f"{en} {bar}" + (f" ({g})" if g else "")


PILE_TH = {"hexagon": "หกเหลี่ยม", "square": "สี่เหลี่ยม", "round": "กลม", "I": "รูปตัวไอ"}


def concrete_name(mat: str, mats: dict) -> tuple[str, str]:
    fck = (mats.get(mat) or {}).get("fck")
    if not fck:
        return f"คอนกรีตโครงสร้าง {mat}", f"Structural concrete {mat}"
    ksc = f"{float(fck) * KSC_PER_MPA:.0f}"
    return f"คอนกรีตโครงสร้าง fc' {ksc} กก./ตร.ซม. (ทรงกระบอก)", f"Structural concrete fc' {ksc} ksc (cylinder)"


def rc_quantities(model: dict, options: dict | None = None, rc_options: dict | None = None, have: dict | None = None) -> dict:
    """Quantities by category, item and bar size with the user's allowances and prices. ``have``: finished designs
    (keys of typical.design_all) so they are not run again."""
    o = _opts(options)
    T = copy.deepcopy(takeoff(model, rc_options, have) if have else _cached(model, rc_options))
    mats = {**MATERIALS, **(model.get("materials") or {})}
    rows = T["concrete"]
    earth: list[dict] = []
    lean_t = T["lean"] if o["lean"] is None else o["lean"]
    groups: OrderedDict = OrderedDict()
    for f in T["footings"]:
        groups.setdefault((f["type"], _r(f["B"]), _r(f["L"]), _r(f["t"]), *(_r(v) for v in f["stub"])), []).append(f["id"])
    for (typ, B, L, t, c1, c2), ids in groups.items():
        def lay(item, part, w, th, ln, n=len(ids), ids_=ids, typ_=typ):
            if w * th * ln > 0:
                earth.append({"cat": "ground", "level": "", "item": item, "type": typ_, "part": part, "n": n, "w": _r(w), "t": _r(th),
                              "L": _r(ln), "area": None, "form": 0.0, "ids": list(ids_)})
        x, m = o["lean_ext"] or 0.0, o["exc_margin"] or 0.0
        if o["exc_depth"]:
            need = t + lean_t + o["sand"]
            if o["exc_depth"] < need - 1e-9:
                raise ValueError(f"RC quantities: the excavation depth {o['exc_depth']:g} m is less than sand + lean concrete + footing {typ} ({need:.2f} m)")
            if m < x - 1e-9 and lean_t > 0:
                T["warnings"].append("Excavation: working space is less than the projection of the lean concrete.")
            lay("excavation", "ขุดดินฐานราก", B + 2 * m, o["exc_depth"], L + 2 * m)
        lay("sand", "ทรายหยาบรองพื้น", B + 2 * x, o["sand"], L + 2 * x)
        lay("lean", "คอนกรีตหยาบ (lean)", B + 2 * x, lean_t, L + 2 * x)
        if o["exc_depth"]:                                # backfill = excavation - what is built in it
            vol = (_r(B + 2 * m) * _r(o["exc_depth"]) * _r(L + 2 * m) - _r(B + 2 * x) * (_r(o["sand"]) + _r(lean_t)) * _r(L + 2 * x)
                   - B * t * L - c1 * c2 * max(o["exc_depth"] - need, 0.0))
            earth.append({"cat": "ground", "level": "", "item": "backfill", "type": typ, "part": "ถมดินกลับ (ขุด - ส่วนที่ก่อสร้าง)", "n": len(ids),
                          "w": None, "t": 1.0, "L": None, "area": _r(max(vol, 0.0)), "form": 0.0, "ids": list(ids)})
    for f in T["strips"]:                                 # the same layers along the strips under walls
        x, m, depth = o["lean_ext"] or 0.0, o["exc_margin"] or 0.0, o["exc_depth"]
        need = f["t"] + lean_t + o["sand"]
        if depth and depth < need - 1e-9:
            raise ValueError(f"RC quantities: the excavation depth {depth:g} m is less than sand + lean concrete + footing {f['type']} ({need:.2f} m)")
        A = {k: _grown(f["rects"], v) for k, v in (("excavation", m), ("sand", x), ("lean", x))}
        for item, part, th in (("excavation", "ขุดดินฐานรากใต้ผนัง", depth), ("sand", "ทรายหยาบรองพื้น", o["sand"]), ("lean", "คอนกรีตหยาบ (lean)", lean_t)):
            if th:
                earth.append({"cat": "ground", "level": "", "item": item, "type": f["type"], "part": part, "n": 1, "w": None, "t": _r(th), "L": None, "area": _r(A[item]),
                              "form": 0.0, "ids": [f["id"]]})
        if depth:
            vol = A["excavation"] * depth - A["lean"] * (o["sand"] + lean_t) - f["area"] * f["t"] - f["stub"] * max(depth - need, 0.0)
            earth.append({"cat": "ground", "level": "", "item": "backfill", "type": f["type"], "part": "ถมดินกลับ (ขุด - ส่วนที่ก่อสร้าง)", "n": 1,
                          "w": None, "t": 1.0, "L": None, "area": _r(max(vol, 0.0)), "form": 0.0, "ids": [f["id"]]})
    rows = earth + rows
    for r in rows:
        r["volume"] = r["n"] * (r["area"] * r["t"] if r["area"] is not None else r["w"] * r["t"] * r["L"])
        r["formwork"] = r["n"] * r["form"]
    allow = {b: o["allow"].get(b, o["allow"].get("all", 0.0)) for b in BARS}
    used, left = [], []
    for r in T["bars"]:
        r["length"] = r["pieces"] * r["n"] * r["L"]
        r["kg"] = r["length"] * KG_M[r["bar"]]
        (used if r["ok"] or o["include_failing"] else left).append(r)
    for x in T["missing"]:
        if x["util"]:
            hi = max(x["util"])
            x["reason"] += f" {hi:.2f}" + (" (largest)" if hi - min(x["util"]) > 0.005 else "")
            x["util"] = hi
        else:
            x["util"] = None
        if x["bars"]:
            mine = set(x["ids"])
            x["kg"] = sum(r["kg"] / r["pieces"] * sum(i in mine for i in r["ids"]) for r in T["bars"]
                          if not r["ok"] and r["cat"] == x["cat"] and r["type"] == x["type"])
        x["included"] = bool(x["bars"] and o["include_failing"])

    # ---- items of the bill
    def title(cat, level):
        en, th = CATS[cat]
        return (f"{en}, {level}", f"{th} {level.replace(' m', ' ม.') if level.startswith('z =') else 'ชั้น ' + level}") if level else (en, th)
    keys = OrderedDict()
    for r in rows + used:
        keys.setdefault((r["cat"], r["level"]))
    if T["piles"] and o["piles"]:
        keys.setdefault(("ground", ""))
    z_of = {n: z for z, n in Geometry(model).levels} if T["has_concrete"] else {}

    def order(k):
        m = re.match(r"z = (-?[\d.]+) m", k[1])
        return list(CATS).index(k[0]), z_of.get(k[1], float(m[1]) if m else 0.0), k[1]
    cats, items = [], []
    prices = o["prices"]

    def item(cat, key, th, en, unit, net, pct=0.0, bar=None):
        p = prices.get(key, {})
        qty = net * (1 + pct / 100)
        unit_cost = sum(p.values()) if p else None
        items.append({"cat": cat["key"], "key": key, "name_th": th, "name": en, "unit": unit, "net": net, "allow": pct, "qty": qty,
                      "bar": bar, "mat": p.get("mat"), "lab": p.get("lab"), "cost": qty * unit_cost if unit_cost is not None else None})
    for cat, level in sorted(keys, key=order):
        en, th = title(cat, level)
        C = {"key": f"{cat}:{level}" if level else cat, "cat": cat, "level": level, "title": en, "title_th": th}
        mine = [r for r in rows if (r["cat"], r["level"]) == (cat, level)]
        steel_ = [r for r in used if (r["cat"], r["level"]) == (cat, level)]
        for r in mine + steel_:
            r["key"], r["title_th"] = C["key"], th
        if cat == "ground":
            if T["piles"] and o["piles"]:
                p = T["piles"]
                a_th, a_en = (" (ค่าตั้งต้นของโปรแกรม ยังไม่ได้ยืนยัน)", " (program default, ASSUMED)") if p["assumed"] else ("", "")
                item(C, "pile", f"เสาเข็ม{PILE_TH.get(p['shape'], p['shape'])} ขนาด {p['size']:.2f} ม. ยาว {p['length']:g} ม.{a_th}",
                     f"Piles, {p['shape']} {p['size'] * 1000:.0f} mm, L = {p['length']:g} m{a_en}", "ต้น", p["n"])
            for k, th_, en_ in (("excavation", "ขุดดินฐานราก", "Excavation for footings"), ("backfill", "ถมดินกลับ", "Backfill"),
                                ("sand", "ทรายหยาบรองพื้น", "Sand bedding"), ("lean", "คอนกรีตหยาบรองพื้น (lean concrete)", "Lean concrete")):
                v = sum(r["volume"] for r in mine if r["item"] == k)
                if v > 0:
                    item(C, k, th_, en_, "ลบ.ม.", v, o["concrete_allow"] if k == "lean" else 0.0)
            C.update(concrete=0.0, formwork=0.0, bars={}, rebar=0.0)
            cats.append(C)
            continue
        for m in sorted({r["item"] for r in mine}):
            nm = concrete_name(m, mats)
            item(C, f"concrete:{m}", nm[0], nm[1], "ลบ.ม.", sum(r["volume"] for r in mine if r["item"] == m), o["concrete_allow"])
        fw = sum(r["formwork"] for r in mine)
        if fw > 0:
            item(C, "formwork", "ไม้แบบ", "Formwork", "ตร.ม.", fw, o["formwork_allow"])
        kg = {b: sum(r["kg"] for r in steel_ if r["bar"] == b) for b in BARS}
        for b, v in kg.items():
            if v > 0:
                item(C, f"rebar:{b}", *bar_name(b, T["grades"]), "กก.", v, allow[b], bar=b)
        C.update(concrete=sum(r["volume"] for r in mine), formwork=fw, bars={b: v for b, v in kg.items() if v > 0}, rebar=sum(kg.values()))
        cats.append(C)
    net_kg = sum(c["rebar"] for c in cats)
    total_kg = sum(i["qty"] for i in items if i["bar"])
    fw_net = sum(c["formwork"] for c in cats)
    if (o["tie_wire"] and total_kg) or (o["nails"] and fw_net):
        C = {"key": "misc", "cat": "misc", "level": "", "title": CATS["misc"][0], "title_th": CATS["misc"][1], "concrete": 0.0, "formwork": 0.0,
             "bars": {}, "rebar": 0.0}
        cats.append(C)
        if o["tie_wire"]:
            item(C, "tie_wire", f"ลวดผูกเหล็ก ({o['tie_wire']:g} กก./ตัน)", f"Tie wire ({o['tie_wire']:g} kg per ton)", "กก.", total_kg / 1000 * o["tie_wire"])
        if o["nails"]:
            item(C, "nails", f"ตะปู ({o['nails']:g} กก./ตร.ม.)", f"Nails ({o['nails']:g} kg per m²)", "กก.", fw_net * o["nails"])
    for c in cats:
        cs = [i["cost"] for i in items if i["cat"] == c["key"]]
        c["cost"] = sum(x for x in cs if x is not None) if any(x is not None for x in cs) else None
    by_bar = []
    for b in BARS:
        L = sum(r["length"] for r in used if r["bar"] == b)
        if L > 0:
            f_ = 1 + allow[b] / 100
            by_bar.append({"bar": b, "name": bar_name(b, T["grades"])[1], "kg_per_m": KG_M[b], "length": L, "kg": L * KG_M[b], "allow": allow[b], "kg_total": L * KG_M[b] * f_,
                           "stock": int(math.ceil(L * f_ / STOCK - 1e-9))})
    volume = sum(c["concrete"] for c in cats)
    costs = [i["cost"] for i in items if i["cost"] is not None]
    notes, notes_th = _notes(o, T, lean_t)
    return {"items": items, "categories": cats, "bars": by_bar, "missing": T["missing"], "warnings": T["warnings"], "piles": T["piles"],
            "detail": {"concrete": rows, "bars": used, "left_out": left}, "options": {**o, "lean_used": lean_t},
            "totals": {"concrete": volume, "formwork": fw_net, "rebar": net_kg, "rebar_total": total_kg,
                       "kg_per_m3": net_kg / volume if volume > 0 else None, "left_out": sum(r["kg"] for r in left),
                       "cost": sum(costs) if costs else None, "complete": bool(items) and len(costs) == len(items)},
            "notes": notes, "notes_th": notes_th}


def _notes(o, T, lean_t):
    zero = not any(v for v in o["allow"].values())
    en = [
        "Concrete: columns full height through the joints, beams b x h between column (or main beam) faces, slabs between beam faces, footings B x L x t, walls between column faces. "
        "Formwork: contact area.",
        "Bars: as in the designs and their detail drawings. Main bars of beams and columns over the member length (node to node); stirrups and ties = "
        "clear length / spacing + 1, with two 135° hooks of 6 db (at least 7.5 cm, practice). Masses: TIS 20 / TIS 24 nominal kg/m.",
        ("Laps, end anchorage, bar supports and waste are not designed and NOT included: enter your own % per bar size." if zero else
         "Laps, end anchorage, bar supports and waste: the user's % per bar size, not designed."),
        "Not included: slab on grade, secondary walls and lintels, masonry, openings, curing, pumping, props, ties that hold the column bars in the footing, "
        "overheads, profit and VAT.",
    ]
    th = [
        "คอนกรีต: เสาคิดเต็มความสูงผ่านรอยต่อ คานคิด b x h ระหว่างผิวเสา (หรือผิวคานหลัก) พื้นคิดพื้นที่ระหว่างผิวคาน ฐานรากคิด B x L x t ผนังคิดระหว่างผิวเสา จึงไม่นับซ้ำ "
        "ไม้แบบคิดพื้นที่สัมผัสคอนกรีต",
        "เหล็กเสริม: ตามผลออกแบบและแบบขยายในโปรแกรม เหล็กแกนคานและเสาคิดตามความยาวชิ้นส่วน (ศูนย์กลางถึงศูนย์กลาง) เหล็กปลอก = ระยะช่องว่าง / ระยะเรียง + 1 "
        "รวมของอ 135° สองข้าง ข้างละ 6 db ไม่น้อยกว่า 7.5 ซม. (แนวปฏิบัติ) น้ำหนักต่อเมตรตามค่าระบุ มอก. 20 / มอก. 24",
        ("ยังไม่รวมระยะทาบ ระยะฝังที่ปลาย เหล็กรองหนุน และเศษเสียหาย (โปรแกรมไม่ได้ออกแบบ) ให้ใส่ % เผื่อเองที่แผ่น \"เหล็กเสริม\"" if zero else
         "ระยะทาบ ระยะฝังที่ปลาย เหล็กรองหนุน และเศษเสียหาย ใช้ % เผื่อที่ผู้ใช้กำหนด ไม่ได้มาจากการออกแบบ"),
        "ไม่รวม: พื้นวางบนดิน ทับหลังและเสาเอ็น งานก่อฉาบ ช่องเปิด ค้ำยัน ค่าปั๊มคอนกรีต ค่าดำเนินการ กำไร และภาษี",
    ]
    if (T["footings"] or T["strips"]) and lean_t:
        src = o["lean"] is None
        en.append(f"Lean concrete {lean_t * 100:g} cm, {100 * (o['lean_ext'] or 0):g} cm beyond the footing" + (" (as drawn on the footing detail, practice, ASSUMED)." if src else " (user)."))
        th.append(f"คอนกรีตหยาบหนา {lean_t * 100:g} ซม. ยื่นจากขอบฐานราก {100 * (o['lean_ext'] or 0):g} ซม." + (" (ตามแบบขยายฐานราก แนวปฏิบัติ สมมติ)" if src else " (ผู้ใช้กำหนด)"))
    if o["exc_depth"]:
        en.append("Excavation: pits with vertical sides under every footing; ground beams, bulking and dewatering not included.")
        th.append("งานขุดดิน: คิดหลุมฐานรากผนังดิ่ง ไม่รวมร่องคานคอดิน การพองตัวของดิน และการสูบน้ำ")
    elif T["footings"] or T["strips"]:
        en.append("Excavation and backfill are not counted until a depth is entered.")
        th.append("ยังไม่คิดงานขุดดินและถมกลับ จนกว่าจะใส่ความลึก")
    if T["piles"] and T["piles"]["assumed"]:
        en.append("Pile type, length and number are the program's defaults (ASSUMED): enter the real ones in Connections.")
        th.append("ชนิด ความยาว และจำนวนเสาเข็มเป็นค่าตั้งต้นของโปรแกรม (สมมติ) ให้ใส่ค่าจริงในเมนู Connections")
    if T["missing"]:
        tail = ("Bars of failing parts are included at the user's request." if o["include_failing"] else "Their bars are not in the totals.")
        en.append("Some parts fail or have no reinforcement design (see the list). " + tail)
        th.append("มีชิ้นส่วนที่ออกแบบไม่ผ่านหรือยังไม่ได้ออกแบบเหล็ก (ดูรายการ) " + ("ยอดเหล็กรวมเหล็กของส่วนที่ไม่ผ่านตามที่ผู้ใช้เลือก" if o["include_failing"]
                                                                    else "ยอดเหล็กยังไม่รวมส่วนเหล่านี้"))
    return en, th


# ------------------------------------------------------------------------------------------------ Excel
S_BOQ, S_BAR, S_CON, S_DET = "BOQ คสล.", "เหล็กเสริม", "รายละเอียด", "รายละเอียดเหล็ก"
STATUS_TH = {"fail": "ไม่ผ่าน", "not_covered": "อยู่นอกขอบเขตการออกแบบ", "not_run": "ยังไม่ได้ออกแบบ"}
EARTH_TH = {"excavation": "ขุดดิน", "backfill": "ถมกลับ", "sand": "ทราย", "lean": "คอนกรีตหยาบ"}


def _ids(ids, n=8) -> str:
    u = list(OrderedDict.fromkeys(str(i) for i in ids))
    return ", ".join(u[:n]) + (f" และอีก {len(u) - n}" if len(u) > n else "")


def add_rc_sheets(wb, q: dict, currency: str = "THB", name: str = "") -> None:
    """Four sheets: the bill (contract layout), bars by size, and the measurement of every piece behind them. The bill
    reads the detail sheets with SUMIFS, so a changed number, allowance or price recalculates in Excel."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    F = lambda **k: Font(name="TH Sarabun New", size=k.pop("size", 14), **k)        # noqa: E731
    bold, head, sub, inp = F(bold=True), PatternFill("solid", fgColor="DDE7F0"), PatternFill("solid", fgColor="EEF3F7"), PatternFill("solid", fgColor="FFF4C2")
    thin = Border(*[Side(style="thin", color="B8C2CC")] * 4)

    def header(ws, r, labels, widths):
        for c, (h, w) in enumerate(zip(labels, widths), 1):
            x = ws.cell(r, c, h)
            x.font, x.fill, x.border = bold, head, thin
            x.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            ws.column_dimensions[x.column_letter].width = w

    def put(ws, r, vals, fmts=None, fill=None, font=None):
        for c, v in enumerate(vals, 1):
            x = ws.cell(r, c, v)
            x.font, x.border = font or F(), thin
            if fill:
                x.fill = fill
            if fmts and fmts[c - 1]:
                x.number_format = fmts[c - 1]
    ws, wb_, wc, wd = (wb.create_sheet(t) for t in (S_BOQ, S_BAR, S_CON, S_DET))
    title_of = {c["key"]: c["title_th"] for c in q["categories"]}

    # ---- measurement of concrete, formwork, earthwork
    header(wc, 1, ["หมวดงาน", "งาน", "แบบ", "รายการ", "จำนวน", "กว้าง (ม.)", "หนา/ลึก (ม.)", "ยาว/สูง (ม.)", "พื้นที่สุทธิ (ตร.ม.)", "ปริมาตร (ลบ.ม.)",
                   "ไม้แบบต่อชิ้น (ตร.ม.)", "ไม้แบบรวม (ตร.ม.)", "ชิ้นส่วน"], (24, 16, 12, 24, 9, 10, 11, 11, 13, 13, 13, 13, 60))
    r = 1
    for x in q["detail"]["concrete"]:
        r += 1
        vol = f"=E{r}*I{r}*G{r}" if x["area"] is not None else f"=E{r}*F{r}*G{r}*H{r}"
        put(wc, r, [x["title_th"], EARTH_TH.get(x["item"], x["item"]), x["type"], x["part"], x["n"], x["w"], x["t"], x["L"], x["area"], vol,
                    x["form"] or None, f"=E{r}*K{r}", _ids(x["ids"])],
            [None] * 5 + ["0.000"] * 4 + ["#,##0.000", "0.000", "#,##0.00", None])
    wc.freeze_panes = "A2"
    # ---- measurement of bars
    header(wd, 1, ["หมวดงาน", "แบบ", "ตำแหน่งเหล็ก", "ขนาด", "จำนวนชิ้น", "เส้นต่อชิ้น", "ยาวต่อเส้น (ม.)", "ยาวรวม (ม.)", "กก./ม.", "น้ำหนัก (กก.)", "ชิ้นส่วน"],
           (24, 12, 20, 9, 10, 10, 12, 13, 9, 13, 60))
    rb = 1
    for x in q["detail"]["bars"]:
        rb += 1
        put(wd, rb, [x["title_th"], x["type"], x["pos"], x["bar"], x["pieces"], x["n"], x["L"], f"=E{rb}*F{rb}*G{rb}", KG_M[x["bar"]], f"=H{rb}*I{rb}",
                     _ids(x["ids"])], [None] * 6 + ["0.000", "#,##0.00", "0.000", "#,##0.0", None])
    wd.freeze_panes = "A2"
    # ---- bars by size
    wb_["A1"] = "สรุปเหล็กเสริมตามขนาด"
    wb_["A1"].font = F(bold=True, size=16)
    header(wb_, 3, ["ขนาด", "กก./ม.", "ยาวสุทธิ (ม.)", "น้ำหนักสุทธิ (กก.)", "เผื่อทาบ/เศษ (%)", "น้ำหนักรวมเผื่อ (กก.)", "ตัน", f"จำนวนเส้น ({STOCK:g} ม.) ไม่คิดเศษตัด"],
           (12, 10, 14, 16, 16, 18, 10, 16))
    cell_of, r = {}, 3
    for x in q["bars"]:
        r += 1
        cell_of[x["bar"]] = f"'{S_BAR}'!$E${r}"
        put(wb_, r, [x["bar"], x["kg_per_m"], f"=SUMIFS('{S_DET}'!$H$2:$H${rb},'{S_DET}'!$D$2:$D${rb},A{r})", f"=C{r}*B{r}", x["allow"], f"=D{r}*(1+E{r}/100)",
                     f"=F{r}/1000", f"=ROUNDUP(C{r}*(1+E{r}/100)/{STOCK:g},0)"], [None, "0.000", "#,##0.0", "#,##0.0", "0.0", "#,##0.0", "0.000", "#,##0"])
        wb_.cell(r, 5).fill = inp
    if q["bars"]:
        r += 1
        put(wb_, r, ["รวม", None, None, f"=SUM(D4:D{r - 1})", None, f"=SUM(F4:F{r - 1})", f"=SUM(G4:G{r - 1})", None],
            [None, None, None, "#,##0.0", None, "#,##0.0", "0.000", None], fill=sub, font=bold)
    wb_.cell(r + 2, 1, "ช่องสีเหลืองแก้ได้: % เผื่อระยะทาบ ระยะฝัง และเศษเสียหายเป็นค่าของผู้ใช้ โปรแกรมไม่ได้ออกแบบให้").font = F()
    # ---- the bill
    ws["A1"] = f"บัญชีแสดงปริมาณงานและราคา (BOQ) งานโครงสร้าง คสล.: {name}"
    ws["A1"].font = F(bold=True, size=16)
    ws["B2"], ws["B3"] = "เผื่อคอนกรีต (%)", "เผื่อไม้แบบ (%)"
    ws["D2"], ws["D3"] = q["options"]["concrete_allow"], q["options"]["formwork_allow"]
    for a in ("B2", "B3"):
        ws[a].font = bold
    for a in ("D2", "D3"):
        ws[a].font, ws[a].fill, ws[a].border = F(), inp, thin
    header(ws, 5, ["ลำดับ", "รายการ", "หน่วย", "ปริมาณ", f"ค่าวัสดุ/หน่วย ({currency})", f"ค่าวัสดุ ({currency})", f"ค่าแรง/หน่วย ({currency})", f"ค่าแรง ({currency})",
                   f"รวม ({currency})", "หมายเหตุ"], (8, 58, 9, 13, 15, 15, 15, 15, 16, 30))
    r, subs = 5, []
    refs: dict[str, list[str]] = {"bar": [], "form": []}
    lastc = len(q["detail"]["concrete"]) + 1
    fmts = [None, None, None] + ["#,##0.00"] * 6 + [None]
    for k, c in enumerate(q["categories"], 1):
        r += 1
        put(ws, r, [k, title_of[c["key"]]] + [None] * 8, fill=sub, font=bold)
        ws.cell(r, 1).alignment = Alignment(horizontal="center")
        r0 = r + 1
        for n, i in enumerate((i for i in q["items"] if i["cat"] == c["key"]), 1):
            r += 1
            if i["bar"]:
                qty = (f"=SUMIFS('{S_DET}'!$J$2:$J${rb},'{S_DET}'!$A$2:$A${rb},$B${r0 - 1},'{S_DET}'!$D$2:$D${rb},\"{i['bar']}\")"
                       f"*(1+{cell_of[i['bar']]}/100)")
                refs["bar"].append(f"D{r}")
            elif i["key"] == "formwork":
                qty = f"=SUMIFS('{S_CON}'!$L$2:$L${lastc},'{S_CON}'!$A$2:$A${lastc},$B${r0 - 1})*(1+$D$3/100)"
                refs["form"].append(f"D{r}")
            elif i["key"] == "pile":
                qty = i["qty"]
            elif i["key"] == "tie_wire":
                qty = f"=({'+'.join(refs['bar']) or 0})/1000*{q['options']['tie_wire']:g}"
            elif i["key"] == "nails":
                qty = f"=({'+'.join(refs['form']) or 0})/(1+$D$3/100)*{q['options']['nails']:g}"
            else:
                what = EARTH_TH.get(i["key"], i["key"].split(":", 1)[-1])
                qty = f"=SUMIFS('{S_CON}'!$J$2:$J${lastc},'{S_CON}'!$A$2:$A${lastc},$B${r0 - 1},'{S_CON}'!$B$2:$B${lastc},\"{what}\")"
                if i["key"] == "lean" or i["key"].startswith("concrete:"):
                    qty += "*(1+$D$2/100)"
            put(ws, r, [f"{k}.{n}", i["name_th"], i["unit"], qty, i["mat"], f'=IF(E{r}="","",D{r}*E{r})', i["lab"], f'=IF(G{r}="","",D{r}*G{r})',
                        f'=IF(COUNT(F{r},H{r})=0,"",SUM(F{r},H{r}))', "รวม % เผื่อแล้ว" if i["allow"] else None], fmts)
            ws.cell(r, 2).alignment = Alignment(wrap_text=True, vertical="top")
            ws.cell(r, 1).alignment = Alignment(horizontal="center", vertical="top")
            for col in (5, 7):
                ws.cell(r, col).fill = inp
        r += 1
        part = lambda col: f'=IF(COUNT({col}{r0}:{col}{r - 1})=0,"",SUM({col}{r0}:{col}{r - 1}))'       # noqa: E731, B023
        put(ws, r, [None, f"รวม{title_of[c['key']]}", None, None, None, part("F"), None, part("H"), part("I"), None], fmts, font=bold)
        subs.append(r)
    r += 1
    of = lambda col: ",".join(f"{col}{s}" for s in subs)                              # noqa: E731
    tot = lambda col: f'=IF(COUNT({of(col)})=0,"",SUM({of(col)}))'                    # noqa: E731
    open_ = f"SUMPRODUCT(ISNUMBER(D6:D{r - 1})*(1-ISNUMBER(I6:I{r - 1})))"
    put(ws, r, [None, "รวมงานโครงสร้าง คสล. (ไม่รวมค่าดำเนินการ กำไร และภาษี)", None, None, None, tot("F"), None, tot("H"), tot("I"),
                f'=IF({open_}=0,"",{open_}&" รายการยังไม่มีราคา")'], fmts, fill=head, font=bold)
    r += 1

    def line(row, text, **font):                          # long text over the width of the table
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=10)
        x = ws.cell(row, 2, text)
        x.font, x.alignment = F(**font), Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 20 * math.ceil(len(text) / 170)
    if q["missing"]:
        r += 1
        ws.cell(r, 2, "เหล็กเสริมที่ยังไม่มีในยอด (ต้องแก้ขนาดหรือออกแบบเพิ่ม)" if not q["options"]["include_failing"] else
                "ชิ้นส่วนที่ไม่ผ่านหรือยังไม่ได้ออกแบบ").font = F(bold=True, color="C0142B")
        for x in q["missing"]:
            r += 1
            kg = f" (เหล็กที่จัดไว้แต่ไม่ผ่าน {x['kg']:,.0f} กก. {'รวมในยอดแล้ว' if x['included'] else 'ไม่รวมในยอด'})" if x.get("kg") else ""
            line(r, f"{CATS[x['cat']][1]} {x['type']}: {len(set(x['ids']))} ชิ้น {STATUS_TH.get(x['status'], x['status'])} {x['reason']}{kg}: "
                    f"{_ids(x['ids'], 6)}", color="C0142B")
        r += 1
    r += 1
    ws.cell(r, 2, "หมายเหตุ").font = bold
    for t in q["notes_th"]:
        r += 1
        line(r, f"• {t}")
    for w in q["warnings"]:
        r += 1
        line(r, f"• {w}", color="C0142B")
    ws.freeze_panes = "C6"
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "5:5"


__all__ = ["rc_quantities", "takeoff", "add_rc_sheets", "Geometry", "count", "stirrup_length", "footing_bars", "slab_bars", "stair_bars",
           "beam_bars", "column_bars", "KG_M", "DEFAULTS"]
