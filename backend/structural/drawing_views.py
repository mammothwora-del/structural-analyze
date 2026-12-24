"""Plans and grid elevations of the structural drawings, drawn from the model at true member sizes (see drawings.py).

A view is built in paper millimetres for one scale (1:n, so 1 m = 1000 / n mm). Member outlines of one layer show as the
outline of their union: all outlines first at double weight, then all fills without a line on top.
"""
from __future__ import annotations

import math
import re
from collections import OrderedDict

import numpy as np

from .drawing_sheet import BLUE, GREY, INK, LIGHT, RED, Rec, text_width
from .sections import MATERIALS, member_section
from .solver import local_axes

TOL = 0.02
FLOOR_ROLES = {"main", "secondary"}                             # other named roles belong to roofs, trusses and vaults
UPRIGHT_ROLES = {"web", "vertical brace", "wall brace"}         # they lie in vertical planes: shown on elevations only
STEEL_COLORS = ("#8a1c1c", "#1d6fb8", "#2f7d32", "#8a5a00", "#6a1b9a", "#00796b", "#455a64", "#ad1457")
NG_FILL = "#fbdcdc"


def ng_text(util: float) -> str:
    """'N.G. 1.20'; three decimals where two would round to 1.00."""
    return f"N.G. {util:.2f}" if util >= 1.005 else f"N.G. {util:.3f}"


def bears(s: dict) -> bool:
    """True for a support that carries vertical load (not only a sideways restraint)."""
    return bool(s["dofs"][2]) if s.get("dofs") else True


def natural(name: str) -> tuple:
    """Sort key: B-2 before B-10."""
    return tuple(int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(name)))


def size_text(sec: dict) -> str:
    """Section size in mm, or the section name for shapes other than rectangles."""
    if sec.get("shape") == "rect":
        return f"{float(sec['b']) * 1000:.0f} × {float(sec['h']) * 1000:.0f}"
    return str(sec.get("name") or sec.get("shape") or "")


class Member:
    def __init__(self, e, xyz, sec, concrete, mark):
        self.id, self.sid, self.sec, self.rc = e["id"], e["section"], sec, concrete
        self.i, self.j = e["i"], e["j"]
        self.a, self.b = xyz[e["i"]], xyz[e["j"]]
        self.type, self.role, self.level = e.get("type", "beam"), e.get("role") or "", e.get("level")
        self.group, self.piece, rel = e.get("group") or "", "", e.get("releases") or {}
        self.pin = {n: any((rel.get(k) or [0] * 6)[4:6]) for k, n in (("i", e["i"]), ("j", e["j"]))}      # bending released at the end
        d = self.b - self.a
        self.L = float(np.linalg.norm(d))
        run = math.hypot(d[0], d[1])
        self.vert = run < 1e-3 * self.L
        self.horiz = abs(d[2]) < 1e-3 * self.L
        self.col = self.vert and self.type not in ("truss", "brace") and self.role != "web"
        self.slope = abs(d[2]) / max(run, 1e-9)
        dia = sec.get("d")
        self.width = float(sec.get("b") or sec.get("bf") or dia or sec.get("h") or 0.1)
        self.depth = float(sec.get("h") or dia or sec.get("b") or 0.1)
        _, R = local_axes(self.a, self.b, float(e.get("roll", 0.0)))
        self.ey, self.ez = R[1], R[2]
        if abs(float(e.get("roll", 0.0)) % 180 - 90) < 1:
            self.width, self.depth = self.depth, self.width
        self.mark, self.ng, self.note = mark          # name, True when the design fails or is missing, what to add to the label

    @property
    def label(self):
        return f"{self.mark} {self.note}" if self.note else self.mark

    def outline(self):
        """Cross-section polygon in (y, z) of the section, metres."""
        s, w, h = self.sec, float(self.sec.get("b") or self.sec.get("bf") or 0), float(self.sec.get("h") or 0)
        if s.get("shape") in ("pipe", "circle"):
            r = float(s["d"]) / 2
            return [(r * math.cos(k * math.pi / 12), r * math.sin(k * math.pi / 12)) for k in range(24)]
        if s.get("shape") == "I":
            t, f, bf = float(s["tw"]) / 2, float(s["tf"]), float(s["bf"]) / 2
            a = h / 2
            return [(-bf, -a), (bf, -a), (bf, -a + f), (t, -a + f), (t, a - f), (bf, a - f), (bf, a), (-bf, a), (-bf, a - f),
                    (-t, a - f), (-t, -a + f), (-bf, -a + f)]
        w, h = w or self.width, h or self.depth
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]

    def plan_outline(self):
        """Outline of a vertical member on plan (metres)."""
        return [(self.a[0] + y * self.ey[0] + z * self.ez[0], self.a[1] + y * self.ey[1] + z * self.ez[1]) for y, z in self.outline()]


class Strip:
    """A footing under walls at its place in the building (metres of the model)."""

    def __init__(self, g, place):
        self.group, self.name, self.bad, self.t = g, g["name"], g["status"] != "ok", float(g["t"])
        self.nodes, self.z = place["nodes"], float(place["origin"][2])
        (ox, oy), (cx, cy) = place["origin"][:2], place["ex"][:2]
        at = lambda x, y: (ox + cx * x - cy * y, oy + cy * x + cx * y)                       # noqa: E731
        from .wall_footing_draw import outline
        self.rects = [[at(*q) for q in ((a, b), (c, b), (c, d), (a, d))] for a, b, c, d in g["rects"]]
        self.edges = [(at(*e[:2]), at(*e[2:])) for e in outline(g["rects"])]
        self.piles = [at(*p) for p in (g["piles"] or {}).get("layout", [])]

    @property
    def note(self):
        u = self.group["util"]
        return "" if not self.bad else f" {ng_text(u)}" if self.group["status"] == "fail" else " NOT COVERED"


class Ctx:
    """Model, grid and marks shared by all views."""

    def __init__(self, model: dict, ds: dict, steel: dict | None, types: dict | None):
        self.model, self.ds, self.types = model, ds, types or {}
        self.xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
        mats = {**MATERIALS, **model.get("materials", {})}
        marks = {}
        for t in (types or {}).get("beams", []) + (types or {}).get("columns", []):
            for m in t["members"]:
                marks[m] = (t["name"], t["status"] == "fail", ng_text(t["util"]) if t["status"] == "fail" else "")
        for x in (types or {}).get("excluded", []):
            marks[x["id"]] = (x["section"], True, ng_text(x["util"]) if x["status"] == "fail" and x["util"] else "NOT COVERED")
        self.members = []
        for e in model["elements"]:
            sec = member_section(model, e)
            conc = mats.get(sec.get("material", ""), {}).get("kind") == "concrete"
            mk = marks.get(e["id"])
            if mk is None and conc:
                mk = (e["section"], True, "NOT DESIGNED")
            if mk is None:
                r = (steel or {}).get("members", {}).get(e["id"]) or {}
                bad = r.get("status") in ("fail", "not_covered")
                mk = (e["section"], bad, "" if not bad else ng_text(r["util"]) if r["status"] == "fail" else "NOT COVERED")
            self.members.append(Member(e, self.xyz, sec, conc, mk))
        g = model.get("grid") or {}
        self.gx = [(str(a["name"]), float(a["pos"])) for a in g.get("x") or []]
        self.gy = [(str(a["name"]), float(a["pos"])) for a in g.get("y") or []]
        P = np.array(list(self.xyz.values()))
        self.lo, self.hi = P.min(axis=0), P.max(axis=0)
        self.flat = 0 if self.hi[0] - self.lo[0] < 0.01 else 1 if self.hi[1] - self.lo[1] < 0.01 else None
        self.colors = {}
        for m in self.members:
            if not m.rc and m.sid not in self.colors:
                self.colors[m.sid] = STEEL_COLORS[len(self.colors) % len(STEEL_COLORS)]
        # members without a role (imports): a level is a floor when it has slabs, concrete beams or beams in two directions
        zs: dict = {}
        for m in self.members:
            if m.type == "beam" and m.horiz and not m.role:
                zs.setdefault(round(float(m.a[2]), 2), []).append(m)
        slab_z = {round(float(self.xyz[c][2]), 2) for s in model.get("slabs", []) for c in s["corners"]}
        self.floor_z = {z for z, ms in zs.items() if z in slab_z or any(m.rc for m in ms)
                        or any(abs(_cross(ms[0].b - ms[0].a, m.b - m.a)) > 1e-3 for m in ms)}
        lv = [(str(a.get("name") or ""), float(a["z"])) for a in g.get("levels") or []]
        if not lv:
            lv = [("Base", float(self.lo[2]))]
        for z in sorted({round(float(m.a[2]), 3) for m in self.members if self.is_floor(m)}):
            if z > max(v for _, v in lv) + TOL or (not g.get("levels") and z > self.lo[2] + TOL):
                lv.append((f"LEVEL {len(lv)}", z))
        self.levels = sorted(lv, key=lambda t: t[1])
        self.slab_mark, self.panel = {}, {}
        for part in ("sdn", "stn"):
            for gr in (ds.get(part) or {}).get("groups", []):
                for s in gr["members"]:
                    self.slab_mark[s] = (gr["name"], gr["status"] != "ok", gr)
        # a landing belongs to the stair type of its flights
        from .stair_design import find_stairs
        for st in find_stairs(model).values():
            mk = next((self.slab_mark[f["id"]] for f in st["flights"] if f["id"] in self.slab_mark), None)
            if mk and st.get("landing"):
                self.slab_mark.setdefault(st["landing"]["id"], mk)
        self.footing = {}
        for gr in (ds.get("fdn") or {}).get("groups", []):
            for n in gr["nodes"]:
                self.footing[n] = gr
        self.wall_mark = {i: (gr["name"], gr["status"] != "ok") for gr in (ds.get("wln") or {}).get("groups", []) for ids in gr["members"] for i in ids}
        self.strips = [Strip(gr, pl) for gr in (ds.get("wfn") or {}).get("groups", []) if gr["rebar"] for pl in gr["places"]]
        self.no_strip = [(gr["name"], pl) for gr in (ds.get("wfn") or {}).get("groups", []) if not gr["rebar"] for pl in gr["places"]]
        self.on_strip = {n: s.group for s in self.strips for n in s.nodes}
        self.on_walls = set(self.on_strip) | {n for _, pl in self.no_strip for n in pl["nodes"]}

    def is_floor(self, m) -> bool:
        return m.type == "beam" and m.horiz and (m.role in FLOOR_ROLES or (not m.role and round(float(m.a[2]), 2) in self.floor_z))

    # ---- what goes on which plan
    def floors(self) -> list[dict]:
        out = OrderedDict((k, {"name": n, "z": z, "beams": [], "mid": [], "slabs": []}) for k, (n, z) in enumerate(self.levels))

        def level_of(z):
            """(index, True when z is on the level): the level at or above z."""
            for k, (_, zl) in enumerate(self.levels):
                if z <= zl + TOL:
                    return k, abs(z - zl) <= TOL
            return len(self.levels) - 1, False
        for m in self.members:
            if self.is_floor(m):
                k, on = level_of(m.a[2])
                out[k]["beams" if on else "mid"].append(m)
        for s in self.model.get("slabs", []):
            C = [self.xyz[c] for c in s["corners"]]
            k, _ = level_of(max(c[2] for c in C))
            out[k]["slabs"].append((s, C))
        for f in out.values():
            f["up"] = [m for m in self.members if m.col and abs(min(m.a[2], m.b[2]) - f["z"]) <= TOL]
            f["down"] = [m for m in self.members if m.col and abs(max(m.a[2], m.b[2]) - f["z"]) <= TOL]
            f["walls"] = self.walls_at(f["z"])
        return [f for f in out.values() if f["beams"] or f["mid"] or f["slabs"]]

    def walls_at(self, z):
        """[(ends on plan, thickness, text, True when red)] of the walls cut or ending at the level z."""
        out: dict = {}
        for w in self.model.get("walls", []):
            C = [self.xyz[c] for c in w["corners"]]
            lo, hi = min(c[2] for c in C), max(c[2] for c in C)
            if lo - TOL <= z <= hi + TOL:
                p = max(((a, b) for a in C for b in C), key=lambda q: math.hypot(*(q[0] - q[1])[:2]))
                key = tuple(sorted((tuple(np.round(p[0][:2], 3)), tuple(np.round(p[1][:2], 3)))))
                q = out.setdefault(key, {"t": float(w["thickness"]), "up": None, "down": None})
                q["t"] = max(q["t"], float(w["thickness"]))
                q["down" if hi <= z + TOL else "up"] = self.wall_mark.get(w["id"], ("WALL", True))
        res = []
        for key, q in out.items():
            up, dn = q["up"], q["down"]
            name = (up or dn)[0] if not (up and dn) or up[0] == dn[0] else f"{up[0]} UP, {dn[0]} BELOW"
            lost = any(m and m[0] == "WALL" for m in (up, dn))
            res.append((key, q["t"], f"{name} {q['t'] * 1000:.0f}" + (" NOT DESIGNED" if lost else ""), any(m and m[1] for m in (up, dn))))
        return res

    def roofs(self) -> list[dict]:
        """Sloping and roof members, one plan per roof (storey), ties at the bottom chords on their own plan."""
        ms = [m for m in self.members if not m.vert and not self.is_floor(m) and m.role not in UPRIGHT_ROLES
              and not (m.type == "brace" and m.slope > 0.5)]
        ties = [m for m in ms if m.role == "tie"]
        rest = [m for m in ms if m.role != "tie"]
        groups: dict = {}
        for m in rest:
            groups.setdefault(m.level, []).append(m)
        out = []
        for lv, g in sorted(groups.items(), key=lambda kv: min(m.a[2] for m in kv[1])):
            under = [m for m in self.members if self.is_floor(m) and m.rc and isinstance(lv, int) and m.level == lv - 1]
            z0, z1 = min(min(m.a[2], m.b[2]) for m in g), max(max(m.a[2], m.b[2]) for m in g)
            up = [m for m in self.members if m.col and max(m.a[2], m.b[2]) >= z0 - 0.6 and min(m.a[2], m.b[2]) < z1
                  and (not isinstance(lv, int) or m.level is None or m.level >= lv - 1)]
            out.append({"members": g, "under": under, "cols": up, "z0": z0, "z1": z1, "ties": False})
        if ties:
            ch = [m for m in rest if m.role == "chord"]
            zt = [m.a[2] for m in ties]
            out.insert(0, {"members": ties, "under": [m for m in ch if min(m.a[2], m.b[2]) <= max(zt) + TOL], "ties": True,
                           "cols": [m for m in self.members if m.col], "z0": min(zt), "z1": max(zt)})
        return out

    def walls_on(self, ax, p) -> list[tuple]:
        """[(corners, (mark, red))] of the walls in the plane of a grid line."""
        out = []
        for w in self.model.get("walls", []):
            C = [self.xyz[c] for c in w["corners"]]
            if all(abs(c[ax] - p) < 0.01 for c in C):
                out.append((C, self.wall_mark.get(w["id"], ("WALL NOT DESIGNED", True))))
        return out

    def elevations(self) -> list[dict]:
        """Frames on the grid lines; equal frames share one drawing."""
        lines = [(0, n, p) for n, p in self.gx] + [(1, n, p) for n, p in self.gy]
        if self.flat is not None:
            lines = [(self.flat, "", float(self.lo[self.flat]))]
        elif not lines:
            cols = [m for m in self.members if m.col]
            for ax in (0, 1):
                lines += [(ax, f"{'xy'[ax]} = {p:.2f} m", p) for p in sorted({round(float(m.a[ax]), 3) for m in cols})]
        same: OrderedDict = OrderedDict()
        for ax, name, p in lines:
            ms = [m for m in self.members if abs(m.a[ax] - p) < 0.01 and abs(m.b[ax] - p) < 0.01]
            ws = self.walls_on(ax, p)
            if len(ms) < 3 and not ws and self.flat is None:
                continue
            o = 1 - ax
            sig = (ax,) + tuple(sorted((round(float(min(m.a[o], m.b[o])), 2), round(float(max(m.a[o], m.b[o])), 2), round(float(m.a[2] + m.b[2]), 2),
                                        round(float((m.b[o] - m.a[o]) * (m.b[2] - m.a[2])), 2), m.label) for m in ms)) + \
                tuple(sorted((round(min(c[o] for c in C), 2), round(max(c[o] for c in C), 2), round(min(c[2] for c in C), 2), round(max(c[2] for c in C), 2), mk[0]) for C, mk in ws)) + \
                tuple(sorted({(round(float(self.xyz[n][o]), 2), g["name"]) for m in ms for n in (m.i, m.j) for g in (self.footing.get(n) or self.on_strip.get(n),) if g}))
            if sig in same:
                same[sig]["names"].append(name)
            else:
                same[sig] = {"axis": ax, "names": [name], "members": ms, "walls": ws, "at": p}
        return list(same.values())


class Labels:
    """Keeps texts off each other: boxes already used on the view. The texts wait in ``rec`` and go on the view after the
    grid lines, each on a white patch."""

    def __init__(self):
        self.boxes = []
        self.rec = Rec()

    def flush(self, R):
        R.ops += self.rec.ops
        self.rec = Rec()

    def hits(self, b, pad=0.3):
        return sum(1 for q in self.boxes if b[0] < q[2] + pad and b[2] > q[0] - pad and b[1] < q[3] + pad and b[3] > q[1] - pad)

    def block(self, x0, y0, x1, y1):
        self.boxes.append((x0, y0, x1, y1))

    def put(self, cands, s, size, bold=False, color=INK, must=True) -> bool:
        best = None
        for c in cands:
            x, y, anchor, ang = c
            b = Rec.text_box(x, y, s, size, anchor, bold, ang)
            n = self.hits(b)
            if best is None or n < best[0]:
                best = (n, c, b)
            if n == 0:
                break
        if best is None or (best[0] and not must):
            return False
        x, y, anchor, ang = best[1]
        if ang % 90 == 0:
            self.rec.rect(*best[2], w=0, fill="#ffffff")
        self.rec.text(x, y, s, size, anchor, bold, ang, color)
        self.boxes.append(best[2])
        return True


def _cross(u, v) -> float:
    """Plan part of the cross product."""
    return float(u[0] * v[1] - u[1] * v[0])


def _readable(ang):
    return ang - 180 if ang > 90.01 else ang + 180 if ang <= -89.99 else ang


def bearings(ms: list[Member]):
    """breaks(node, member) for plans: a beam run also stops where it meets a deeper beam."""
    at: dict = {}
    for m in ms:
        for n in (m.i, m.j):
            at.setdefault(n, []).append(m)
    return lambda n, m: any(x.depth > m.depth + 1e-6 and abs(_cross(m.b - m.a, x.b - x.a)) > 1e-6 for x in at.get(n, []))


def chains(ms: list[Member], same, cut) -> list[tuple]:
    """Collinear members that touch and have the same ``same(member)`` -> [([members], start, end)]; ``cut(node, m1, m2)`` ends
    a chain between two of them."""
    by = {}
    for m in ms:
        d = (m.b - m.a) / m.L
        k = next((v for v in d if abs(v) > 1e-6), 1.0)
        d = d if k > 0 else -d
        p0 = m.a - (m.a @ d) * d
        t = sorted(((m.a @ d, m.i), (m.b @ d, m.j)))
        by.setdefault((same(m), tuple(np.round(d, 3) + 0.0), tuple(np.round(p0, 2) + 0.0)), []).append((t[0], t[1], m, d, p0))
    out = []
    for seg in by.values():
        seg.sort(key=lambda s: s[0][0])
        cur = None
        for t0, t1, m, d, p0 in seg:
            if cur and abs(cur[1][0] - t0[0]) < 0.01 and not cut(t0[1], cur[2][-1], m):
                cur[1] = t1
                cur[2].append(m)
            else:
                if cur:
                    out.append((cur[2], cur[4] + cur[0][0] * cur[3], cur[4] + cur[1][0] * cur[3]))
                cur = [t0, t1, [m], d, p0]
        out.append((cur[2], cur[4] + cur[0][0] * cur[3], cur[4] + cur[1][0] * cur[3]))
    return out


def runs(ms: list[Member], breaks: set, stop=None, name=lambda m: m.label) -> list[tuple]:
    """Collinear members that touch and carry the same label -> [(member, start, end)]; a run stops at ``breaks`` nodes and
    where ``stop(node, member)`` says so."""
    return [(c[0], a, b) for c, a, b in chains(ms, name, lambda n, _, m: n in breaks or bool(stop and stop(n, m)))]


def _bar(p, q, w, e0=0.0, e1=0.0):
    """Outline of a straight piece of width w (mm) between paper points, lengthened by e0 and e1."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    L = float(np.linalg.norm(q - p))
    if L < 1e-6:
        return None
    d = (q - p) / L
    n = np.array([-d[1], d[0]]) * w / 2
    p, q = p - d * e0, q + d * e1
    return [p + n, q + n, q - n, p - n]


def _union(R: Rec, polys: list[tuple], w=0.2, dash=None):
    """polys: [(points, colour, fill)] -> only the outline of the union shows."""
    for pts, color, _ in polys:
        R.poly(pts, w=2 * w, color=color, dash=dash)
    for pts, _, fill in polys:
        if len(pts) == 4:                              # a hair narrower than the outline: thin members keep their lines on a screen
            P = [np.asarray(p, float) for p in pts]
            n = P[0] - P[3]
            n = n * min(0.05, 0.1 * float(np.linalg.norm(n))) / max(float(np.linalg.norm(n)), 1e-9)
            pts = [P[0] - n, P[1] - n, P[2] + n, P[3] + n]
        R.poly(pts, w=0, fill=fill or "#ffffff")


def _joint_bounds(*recs):
    b = [r.bounds() for r in recs if r.ops] or [(0.0, 0.0, 0.0, 0.0)]
    return min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b)


class Plan:
    """Shared frame of all plans: mapping to paper, grid with bubbles, dimension chains."""

    def __init__(self, ctx: Ctx, scale: float, title: str, sub: str = ""):
        self.ctx, self.k = ctx, 1000.0 / scale
        self.R = Rec(title, (sub + "   " if sub else "") + f"SCALE 1:{scale:g}")
        self.lab = Labels()
        self.over = []                                # drawn after the grid lines

    def P(self, p):
        return float(p[0]) * self.k, float(p[1]) * self.k

    def grid(self, xs_extra=(), ys_extra=()):
        """Grid lines, bubbles at the top and the left, chains: beams off the grid, grid, overall."""
        R, ctx = self.R, self.ctx
        x0, y0, x1, y1 = _joint_bounds(R, self.lab.rec)
        gx, gy = ctx.gx, ctx.gy
        ends = {0: (float(ctx.lo[0]), float(ctx.hi[0])), 1: (float(ctx.lo[1]), float(ctx.hi[1]))}
        for ax, g, extra in ((0, gx, xs_extra), (1, gy, ys_extra)):
            pos = [p for _, p in g] or sorted({round(float(m.a[ax]), 3) for m in ctx.members if m.col} | {round(v, 3) for v in ends[ax]})
            allp = sorted({round(p, 3) for p in pos} | {round(p, 3) for p in extra})
            chains = ([allp] if len(allp) > len({round(p, 3) for p in pos}) else []) + [pos] + ([[pos[0], pos[-1]]] if len(pos) > 2 else [])
            base = (y1 if ax == 0 else -x0) + 5.0
            far = base + 5.6 * (len(chains) - 1) + 3.5
            for n, p in g:
                q = p * self.k
                if ax == 0:
                    R.line(q, y0 - 4, q, far, w=0.1, color=GREY, dash=(4, 0.8, 0.6, 0.8))
                    R.circle(q, far + 3.4, 3.4, w=0.25)
                    R.text(q, far + 2.3, n, 8, bold=True)
                else:
                    R.line(x1 + 4, q, -far, q, w=0.1, color=GREY, dash=(4, 0.8, 0.6, 0.8))
                    R.circle(-far - 3.4, q, 3.4, w=0.25)
                    R.text(-far - 3.4, q - 1.1, n, 8, bold=True)
            for c, ch in enumerate(chains):
                at = base + 5.6 * c
                for a, b in zip(ch, ch[1:]):
                    if b - a < 1e-3:
                        continue
                    s = f"{(b - a) * 1000:.0f}"
                    if ax == 0:
                        R.dim(a * self.k, at, b * self.k, at, s)
                    else:
                        R.dim(-at, a * self.k, -at, b * self.k, s)
        self.lab.flush(R)

    def beams(self, ms: list[Member], cols=(), dash=None, grey=False, corner=True):
        """Beam outlines on plan at the true width. Ends run to the far face of the member they meet, so corners close."""
        at: dict = {}
        for m in list(ms) + list(cols):
            for n in (m.i, m.j):
                at.setdefault(n, []).append(m)
        polys = []
        for m in ms:
            ext = []
            for n in (m.i, m.j):
                o = [x for x in at[n] if x is not m and not x.vert and m.rc and abs(_cross(m.b - m.a, x.b - x.a)) > 1e-6]
                ext.append(max([x.width / 2 * self.k for x in o], default=0.0) if corner else 0.0)
            pts = _bar(self.P(m.a), self.P(m.b), m.width * self.k, *ext)
            if pts:
                color = LIGHT if grey else RED if m.ng else INK if m.rc else self.ctx.colors[m.sid]
                polys.append((pts, color, NG_FILL if m.ng and not grey else None))
        _union(self.R, polys, w=0.12 if grey else 0.2 if all(m.rc for m in ms) else 0.16, dash=dash)

    def beam_labels(self, ms, breaks, size=6.5, every=0.0, below=False, stop=None, name=lambda m: m.label):
        """One label per run beside the beam; with ``every`` (mm) equal labels closer than that are left out.
        Marks of beams below the level are in brackets."""
        seen: dict = {}
        for m, a, b in sorted(runs(ms, breaks, stop, name), key=lambda r: -float(np.linalg.norm(r[2] - r[1]))):
            p, q = np.array(self.P(a)), np.array(self.P(b))
            L = float(np.linalg.norm(q - p))
            if L < 1e-6:
                continue
            s = f"({m.mark}) {m.note}".strip() if below else name(m)
            mid = (p + q) / 2
            if every and any(np.linalg.norm(mid - o) < every for o in seen.get(s, [])):
                continue
            d = (q - p) / L
            ang = _readable(math.degrees(math.atan2(d[1], d[0])))
            u = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            n = np.array([-u[1], u[0]])
            off = m.width * self.k / 2
            c = []
            for t in (0.5, 0.36, 0.64, 0.25, 0.75, 0.15, 0.85):
                for o in (off + 0.8, -off - 0.8 - 0.36 * size * 0.75):
                    c.append((*(p + d * L * t + n * o), "middle", ang))
            color = RED if m.ng else INK if m.rc else self.ctx.colors[m.sid]
            first = s not in seen
            if self.lab.put(c, s, size, True, color, must=m.rc or m.ng or first):
                seen.setdefault(s, []).append(mid)

    def columns(self, up, down=(), labels=True):
        """Columns that go up are filled; those that stop here are dashed."""
        tops = {tuple(np.round(m.a[:2], 3)) for m in up}
        for m in down:
            if tuple(np.round(m.a[:2], 3)) not in tops:
                self._col(m, None, (0.8, 0.5) if m.rc else None)
        for m in up:
            self._col(m, "#3b4452" if m.rc else self.ctx.colors[m.sid], None)
        if labels:
            for m in up:
                x, y = self.P(m.a)
                w, h = m.width * self.k / 2 + 0.8, m.depth * self.k / 2 + 0.8
                w = max(w, h)
                c = [(x + w, y + w, "start", 0), (x - w, y + w, "end", 0), (x + w, y - w - 1.9, "start", 0), (x - w, y - w - 1.9, "end", 0)]
                self.lab.put(c, m.label, 6.5, True, RED if m.ng else INK)

    def _col(self, m, fill, dash):
        pts = [self.P(p) for p in m.plan_outline()]
        self.R.poly(pts, w=0.25, color=RED if m.ng else INK, fill=fill or "#ffffff", dash=dash)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.lab.block(min(xs), min(ys), max(xs), max(ys))

    def walls(self, ws, labels=True):
        for (p, q), t, text, bad in ws:
            pts = _bar((p[0] * self.k, p[1] * self.k), (q[0] * self.k, q[1] * self.k), t * self.k)
            self.R.poly(pts, w=0.3, fill="#c9ced6", color=RED if bad else INK)
            if not labels:
                continue
            mid = (np.array(p) + np.array(q)) / 2 * self.k
            ang = _readable(math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])))
            n = np.array([-math.sin(math.radians(ang)), math.cos(math.radians(ang))]) * (t * self.k / 2 + 0.8)
            self.lab.put([(*(mid + n), "middle", ang), (*(mid - n - n / np.linalg.norm(n) * 1.7), "middle", ang)], text, 5.8, True, RED if bad else INK)

    def strip_label(self, q, text, size, color):
        """Name of a footing under walls beside its longest strip."""
        r = max(q.rects, key=lambda r: np.linalg.norm(np.subtract(r[1], r[0])) * np.linalg.norm(np.subtract(r[3], r[0])))
        P = [np.array(self.P(p)) for p in r]
        c = []
        for t in (0.25, 0.5, 0.75):
            for a, b in ((P[0], P[1]), (P[1], P[2]), (P[2], P[3]), (P[3], P[0])):
                if np.linalg.norm(b - a) < 0.6 * max(np.linalg.norm(P[1] - P[0]), np.linalg.norm(P[2] - P[1])):
                    continue                                       # not at the short ends
                d = (b - a) / np.linalg.norm(b - a)
                n = np.array([d[1], -d[0]])                        # out of the strip
                ang = _readable(math.degrees(math.atan2(d[1], d[0])))
                up = np.array([-math.sin(math.radians(ang)), math.cos(math.radians(ang))])
                off = 1.0 if n @ up > 0 else 1.0 + 0.36 * size * 0.75
                c.append((*(a + (b - a) * t + n * off), "middle", ang))
        self.lab.put(c, text, size, True, color)

    # ---- slabs
    def slab(self, s, C):
        if max(c[2] for c in C) - min(c[2] for c in C) > 0.05 or s.get("role") == "landing":
            return self._stair(s, C)
        P = [np.array(self.P(c)) for c in C]
        mid = sum(P) / len(P)
        mk = self.ctx.slab_mark.get(s["id"])
        name, bad, g = mk if mk else ("SLAB", True, None)
        color = RED if bad else INK
        s2 = f"t = {float(s['thickness']) * 1000:.0f}" + ("" if g else ", NOT DESIGNED")
        L0, L1 = np.linalg.norm(P[1] - P[0]), np.linalg.norm(P[2] - P[1])
        room = min(L0, L1)
        size = 7.5 if room > 16 else 6.0
        u, v = (P[1] - P[0]) / L0, (P[2] - P[1]) / L1
        short, long_ = (u, v) if L0 <= L1 + 1e-6 else (v, u)
        if g is not None and room > 9:                 # span arrows: S = direction of the "short" bars of the type
            a = 0.30 * room
            at = mid + (np.array([0, -1]) * 0.24 * abs((P[2] - P[0])[1]))
            self._arrow(at - short * a / 2, at + short * a / 2, color)
            self.R.text(*(at + short * (a / 2 + 1.8) - np.array([0, 0.8])), "S", 5, color=color)
            if g["kind"] == "two-way":
                self._arrow(at - long_ * a / 2, at + long_ * a / 2, color)
        w = max(text_width(name, size, True), text_width(s2, size - 1.2)) / 2 + 2.2
        x, y = mid
        self.R.poly([(x - w, y), (x - w + 1.5, y + 3.6), (x + w - 1.5, y + 3.6), (x + w, y), (x + w - 1.5, y - 3.6), (x - w + 1.5, y - 3.6)],
                    w=0.2, color=color, fill="#ffffff")
        self.R.line(x - w, y, x + w, y, w=0.12, color=color)
        self.R.text(x, y + 0.9, name, size, bold=True, color=color)
        self.R.text(x, y - 2.6, s2, size - 1.2, color=color)
        self.lab.block(x - w, y - 3.6, x + w, y + 3.6)

    def _arrow(self, p, q, color):
        self.R.line(*p, *q, w=0.15, color=color)
        d = (q - p) / np.linalg.norm(q - p)
        n = np.array([-d[1], d[0]])
        for e, s in ((p, 1), (q, -1)):
            self.R.poly([e, e + s * d * 1.6 + n * 0.5, e + s * d * 1.6 - n * 0.5], w=0, fill=color)

    def _stair(self, s, C):
        P = [np.array(self.P(c)) for c in C]
        name, bad, g = self.ctx.slab_mark.get(s["id"], ("STAIR" if s.get("role") != "landing" else "LANDING", True, None))
        color = RED if bad else INK
        self.R.poly(P, w=0.2, color=color, fill="#ffffff")
        self.lab.block(min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P))
        z = [c[2] for c in C]
        mid = sum(P) / len(P)
        if max(z) - min(z) > 0.05 and len(P) == 4:
            lo = [k for k in range(4) if z[k] < (max(z) + min(z)) / 2]
            hi = [k for k in range(4) if k not in lo]
            if len(lo) == 2:
                n = int(((g or {}).get("geometry") or {}).get("n_risers") or max(1, math.ceil((max(z) - min(z)) / 0.18)))
                a0, a1 = P[lo[0]], P[lo[1]]
                b0, b1 = (P[hi[0]], P[hi[1]]) if np.linalg.norm(P[hi[0]] - a0) < np.linalg.norm(P[hi[1]] - a0) else (P[hi[1]], P[hi[0]])
                for k in range(1, n):
                    t = k / n
                    self.R.line(*(a0 + (b0 - a0) * t), *(a1 + (b1 - a1) * t), w=0.12, color=color)
                p, q = (a0 + a1) / 2, (b0 + b1) / 2
                self.R.line(*(p + (q - p) * 0.06), *(p + (q - p) * 0.94), w=0.2, color=BLUE)
                e, d = p + (q - p) * 0.94, (q - p) / np.linalg.norm(q - p)
                m = np.array([-d[1], d[0]])
                self.R.poly([e, e - d * 2.2 + m * 0.7, e - d * 2.2 - m * 0.7], w=0, fill=BLUE)
                u = p + (q - p) * 0.12
                b = self.R.text_box(*u, "UP", 5.5, "middle", True, 0)
                self.R.poly([(b[0] - 0.3, b[1] - 0.2), (b[2] + 0.3, b[1] - 0.2), (b[2] + 0.3, b[3] + 0.2), (b[0] - 0.3, b[3] + 0.2)], w=0, fill="#ffffff")
                self.R.text(*u, "UP", 5.5, bold=True, color=BLUE)
        txt = f"{name} (LANDING EL {max(z):+.2f})" if s.get("role") == "landing" else name
        ang = 90 if s.get("role") == "landing" and np.ptp([p[1] for p in P]) > np.ptp([p[0] for p in P]) else 0
        b = self.R.text_box(*mid, txt, 6, "middle", True, ang)
        self.R.poly([(b[0] - 0.4, b[1] - 0.3), (b[2] + 0.4, b[1] - 0.3), (b[2] + 0.4, b[3] + 0.3), (b[0] - 0.4, b[3] + 0.3)], w=0, fill="#ffffff")
        self.R.text(*mid, txt, 6, bold=True, angle=ang, color=color)

    def voids(self, slabs, beams):
        """Cross in a grid bay with beams all round and no slab."""
        gx, gy = [p for _, p in self.ctx.gx], [p for _, p in self.ctx.gy]
        if not slabs:
            return
        for x0, x1 in zip(gx, gx[1:]):
            for y0, y1 in zip(gy, gy[1:]):
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                if any(_inside((cx + dx, cy + dy), C) for _, C in slabs for dx in (0.01, -0.01) for dy in (0.01, -0.01)):
                    continue
                if all(_covered(p, q, beams) for p, q in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)))):
                    k = self.k
                    self.R.line(x0 * k, y0 * k, x1 * k, y1 * k, w=0.1, color=GREY, dash=(2, 1.2))
                    self.R.line(x0 * k, y1 * k, x1 * k, y0 * k, w=0.1, color=GREY, dash=(2, 1.2))
                    self.lab.put([(cx * k, cy * k + 1.2, "middle", 0)], "NO SLAB", 6, color=GREY)


def _inside(p, C):
    s = 0
    for a, b in zip(C, list(C[1:]) + [C[0]]):
        v = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if abs(v) > 1e-9:
            if s and (v > 0) != (s > 0):
                return False
            s = v
    return True


def _covered(p, q, beams):
    p, q = np.array(p, float), np.array(q, float)
    L = float(np.linalg.norm(q - p))
    d = (q - p) / L
    tot = 0.0
    for m in beams:
        t = []
        for e in (m.a[:2], m.b[:2]):
            r = e - p
            if abs(r[0] * d[1] - r[1] * d[0]) > 0.01:
                break
            t.append(float(r @ d))
        else:
            tot += max(0.0, min(max(t), L) - max(min(t), 0.0))
    return tot > 0.98 * L


# ---------------------------------------------------------------------------------------------------------------- views
def foundation_plan(ctx: Ctx, title: str):
    sup = [s for s in ctx.model.get("supports", []) if s["node"] in ctx.xyz and bears(s)]
    col_at: dict = {}
    for m in ctx.members:
        if m.col:
            col_at.setdefault(m.i if m.a[2] < m.b[2] else m.j, m)

    def build(scale):
        V = Plan(ctx, scale, title)
        for q in ctx.strips:
            for r in q.rects:
                V.R.poly([V.P(p) for p in r], w=0, fill="#ffffff")
            for a, b in q.edges:
                V.R.line(*V.P(a), *V.P(b), w=0.35, color=RED if q.bad else INK)
            pl = q.group["piles"] or {}
            for p in q.piles:
                _pile(V, *V.P(p), pl["size"] * V.k / 2, pl["shape"])
        for s in sup:
            f = s.get("footing")
            if not f or s["node"] in ctx.on_walls:
                continue
            x, y = V.P(ctx.xyz[s["node"]])
            b, h = float(f["B"]) * V.k / 2, float(f["L"]) * V.k / 2
            g = ctx.footing.get(s["node"])
            bad = g is None or g["status"] != "ok"
            color = RED if bad else INK
            V.R.rect(x - b, y - h, x + b, y + h, w=0.35, color=color, fill="#ffffff")
            pl = (g or {}).get("piles")
            if pl:
                for px, py in pl["layout"]:
                    _pile(V, x + px * V.k, y + py * V.k, pl["size"] * V.k / 2, pl.get("shape", "hexagon"))
            V.lab.block(x - b, y - h, x + b, y + h)
            name = g["name"] if g else "FOOTING"
            note = "" if not bad else f" {ng_text(g['util'])}" if g and g["status"] == "fail" else " NOT COVERED"
            V.over.append((x, y, b, h, name + note, color))
        V.walls([w for z in dict.fromkeys(round(float(ctx.xyz[n][2]), 2) for n in ctx.on_walls) for w in ctx.walls_at(z)], labels=False)
        for q in ctx.strips:
            for r in q.rects:
                P = [V.P(p) for p in r]
                xs, ys = [p[0] for p in P], [p[1] for p in P]
                V.lab.block(min(xs), min(ys), max(xs), max(ys))
        V.columns([col_at[s["node"]] for s in sup if s["node"] in col_at], labels=False)
        for q in ctx.strips:
            V.strip_label(q, q.name + q.note, 6.8, RED if q.bad else INK)
        for name, pl in ctx.no_strip:
            P = np.mean([V.P(ctx.xyz[n]) for n in pl["nodes"]], axis=0)
            V.lab.put([(P[0], P[1] + d, "middle", 0) for d in (3, -5, 7, -9)], f"{name} FOOTING NOT DESIGNED", 6.8, True, RED)
        bare = [s for s in sup if not s.get("footing") and s["node"] not in col_at and s["node"] not in ctx.on_walls]
        for s in bare:
            x, y = V.P(ctx.xyz[s["node"]])
            V.R.poly([(x, y), (x - 1.6, y - 2.6), (x + 1.6, y - 2.6)], w=0.25)
        for x, y, b, h, s, color in V.over:
            V.lab.put([(x + b, y + h + 1, "end", 0), (x - b, y + h + 1, "start", 0), (x + b, y - h - 2.9, "end", 0), (x - b, y - h - 2.9, "start", 0)],
                      s, 6.8, True, color)
        for s in sup:
            m = col_at.get(s["node"])
            if m:
                x, y = V.P(m.a)
                f = s.get("footing") if s["node"] not in ctx.on_walls else None
                b = float(f["B"]) * V.k / 2 if f else m.width * V.k / 2
                V.lab.put([(x + b + 1, y + 0.9, "start", 0), (x - b - 1, y + 0.9, "end", 0), (x + b + 1, y - 2.8, "start", 0)], m.label, 6.2, False,
                          RED if m.ng else INK)
        V.grid()
        return V.R
    return build


def pile_list(ctx: Ctx) -> list[dict]:
    """Every pile with its number and place: footings from the top left as text is read, then the piles of each in the same way."""
    out = []
    at = [(ctx.xyz[n], n, g) for n, g in ctx.footing.items() if (g or {}).get("piles")]
    for p, n, g in sorted(at, key=lambda t: (-round(float(t[0][1]), 2), round(float(t[0][0]), 2))):
        for x, y in sorted(g["piles"]["layout"], key=lambda q: (-round(q[1], 3), round(q[0], 3))):
            out.append({"no": len(out) + 1, "node": n, "footing": g["name"], "x": float(p[0]) + x, "y": float(p[1]) + y, "size": g["piles"]["size"],
                        "shape": g["piles"].get("shape", "hexagon")})
    for q in sorted(ctx.strips, key=lambda q: (-max(p[1] for r in q.rects for p in r), min(p[0] for r in q.rects for p in r))):
        for x, y in sorted(q.piles, key=lambda p: (-round(p[1], 3), round(p[0], 3))):
            out.append({"no": len(out) + 1, "strip": q, "footing": q.name, "x": float(x), "y": float(y), "size": q.group["piles"]["size"], "shape": q.group["piles"]["shape"]})
    return out


def piling_plan(ctx: Ctx, piles: list[dict], title: str):
    """Piles solid at true size with their numbers; footings thin and dashed."""
    feet = {s["node"]: s["footing"] for s in ctx.model.get("supports", []) if s.get("footing")}

    def build(scale):
        V = Plan(ctx, scale, title)
        for q in ctx.strips:
            for a, b in q.edges:
                V.R.line(*V.P(a), *V.P(b), w=0.13, color=GREY, dash=(1.6, 0.8))
        for n in dict.fromkeys(p["node"] for p in piles if "node" in p):
            x, y = V.P(ctx.xyz[n])
            b, h = float(feet[n]["B"]) * V.k / 2, float(feet[n]["L"]) * V.k / 2
            V.R.rect(x - b, y - h, x + b, y + h, w=0.13, color=GREY, dash=(1.6, 0.8))
            V.over.append((x, y, b, h, ctx.footing[n]["name"]))
        for p in piles:
            x, y = V.P((p["x"], p["y"]))
            r = p["size"] * V.k / 2
            _pile(V, x, y, r, p["shape"], solid=True)
            V.lab.block(x - r, y - r, x + r, y + r)
        for p in piles:
            x, y = V.P((p["x"], p["y"]))
            r = p["size"] * V.k / 2 + 0.7
            on = [(x, y + r, "middle", 0), (x, y - r - 1.7, "middle", 0)]
            V.lab.put([*(on if "node" in p and p["y"] < ctx.xyz[p["node"]][1] - 1e-6 else on[::-1]), (x + r, y - 0.7, "start", 0), (x - r, y - 0.7, "end", 0)], str(p["no"]), 5.4, True)
        for x, y, b, h, s in V.over:
            V.lab.put([(x + b + 0.8, y + h - 1.5, "start", 0), (x - b - 0.8, y + h - 1.5, "end", 0), (x + b, y + h + 1, "end", 0), (x + b, y - h - 2.4, "end", 0)],
                      s, 5.8, False, GREY)
        for q in ctx.strips:
            V.strip_label(q, q.name, 5.8, GREY)
        V.grid()
        return V.R
    return build


def _pile(V, x, y, r, shape, solid=False):
    if solid:
        if shape == "round":
            V.R.circle(x, y, r, w=0.25, fill="#dfe3e8")
        else:
            n, r0, a0 = (6, r / math.cos(math.pi / 6), 0.0) if shape == "hexagon" else (4, r * math.sqrt(2), math.pi / 4)
            V.R.poly([(x + r0 * math.cos(a0 + 2 * math.pi * k / n), y + r0 * math.sin(a0 + 2 * math.pi * k / n)) for k in range(n)], w=0.25, fill="#dfe3e8")
        V.R.line(x - r * 0.45, y, x + r * 0.45, y, w=0.1)
        V.R.line(x, y - r * 0.45, x, y + r * 0.45, w=0.1)
    elif shape == "round":
        V.R.circle(x, y, r, w=0.15, color=GREY, dash=(0.9, 0.6))
    else:
        n, r0, a0 = (6, r / math.cos(math.pi / 6), 0.0) if shape == "hexagon" else (4, r * math.sqrt(2), math.pi / 4)
        V.R.poly([(x + r0 * math.cos(a0 + 2 * math.pi * k / n), y + r0 * math.sin(a0 + 2 * math.pi * k / n)) for k in range(n)],
                 w=0.15, color=GREY, dash=(0.9, 0.6))


def floor_plan(ctx: Ctx, f: dict, title: str):
    def build(scale):
        V = Plan(ctx, scale, title)
        if f["mid"]:
            V.beams(f["mid"], dash=(1.2, 0.7))
        stairs = [(s, C) for s, C in f["slabs"] if max(c[2] for c in C) - min(c[2] for c in C) > 0.05 or s.get("role") == "landing"]
        for s, C in stairs:
            V.slab(s, C)
        if f["mid"]:                                   # over the stair: its landing beams are what carries it
            V.beams(f["mid"], dash=(1.2, 0.7))
        V.beams(f["beams"], f["up"] + f["down"])
        V.walls(f["walls"])
        V.voids(f["slabs"], f["beams"])
        for s, C in f["slabs"]:
            if not any(s is q for q, _ in stairs):
                V.slab(s, C)
        V.columns(f["up"], f["down"])
        breaks = {n for m in f["up"] + f["down"] for n in (m.i, m.j)}
        V.beam_labels(f["beams"], breaks, stop=bearings(f["beams"]))
        V.beam_labels(f["mid"], breaks, size=6, below=True)
        ms = f["beams"] + f["mid"]
        V.grid({float(m.a[0]) for m in ms if abs(m.a[0] - m.b[0]) < 1e-3}, {float(m.a[1]) for m in ms if abs(m.a[1] - m.b[1]) < 1e-3})
        return V.R
    return build


ORDER = {"eave": 0, "purlin": 1, "roof brace": 0, "tie": 0, "rafter": 2, "chord": 3}


def roof_plan(ctx: Ctx, r: dict, title: str):
    def build(scale):
        V = Plan(ctx, scale, title)
        if r["under"]:
            V.beams(r["under"], grey=True)
        layers: dict = {}
        for m in r["members"]:
            layers.setdefault((ORDER.get(m.role, 1), m.width), []).append(m)
        for _, ms in sorted(layers.items(), key=lambda kv: kv[0]):
            V.beams(ms, corner=False)
        V.columns([], r["cols"], labels=False)
        order = sorted({m.sid for m in r["members"]}, key=lambda s: sum(m.sid == s for m in r["members"]))
        for sid in order:                              # the rare sections first, they need their label most
            V.beam_labels([m for m in r["members"] if m.sid == sid], set(), size=5.6, every=32.0,
                          name=lambda m: f"{m.piece} {m.note}".strip() if m.piece else m.label)
        off = [m for m in r["members"] if m.role in ("rafter", "purlin", "chord", "tie")]
        xs = {round(float(m.a[0]), 3) for m in off if abs(m.a[0] - m.b[0]) < 1e-3}
        ys = {round(float(m.a[1]), 3) for m in off if abs(m.a[1] - m.b[1]) < 1e-3}
        V.grid(xs, ys)
        return V.R
    return build


def _joined(spans) -> list[tuple]:
    """Overlapping intervals as one."""
    out: list = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def elevation(ctx: Ctx, e: dict, title: str):
    ax, o = e["axis"], 1 - e["axis"]
    grid = ctx.gy if ax == 0 else ctx.gx
    sup = {s["node"]: s for s in ctx.model.get("supports", [])}

    def build(scale):
        k = 1000.0 / scale
        R = Rec(title, f"SCALE 1:{scale:g}")
        lab = Labels()
        Q = lambda p: (float(p[o]) * k, float(p[2]) * k)                                    # noqa: E731

        def seen_width(m):
            if m.vert:                                 # width across the line of sight
                pts = m.plan_outline()
                return max(p[o] for p in pts) - min(p[o] for p in pts)
            return m.depth
        nodes = {}
        for m in e["members"]:
            for n in (m.i, m.j):
                nodes[n] = ctx.xyz[n]
        for q in ctx.strips:                           # footings under walls: along the frame, or cut by it
            seen_r = [r for r in q.rects if min(p[ax] for p in r) - 1e-6 <= e["at"] <= max(p[ax] for p in r) + 1e-6]
            for lo, hi in _joined([(min(p[o] for p in r), max(p[o] for p in r)) for r in seen_r]):
                R.rect(lo * k, (q.z - q.t) * k, hi * k, q.z * k, w=0.3, color=RED if q.bad else INK, fill="#eef0f3")
                lab.put([((lo + hi) / 2 * k, (q.z - q.t / 2) * k - 0.8, "middle", 0), ((lo + hi) / 2 * k, (q.z - q.t) * k - 2.8, "middle", 0)], q.name, 6, True, RED if q.bad else INK)
        for C, mk in e["walls"]:
            us, vs = [float(c[o]) for c in C], [float(c[2]) for c in C]
            R.rect(min(us) * k, min(vs) * k, max(us) * k, max(vs) * k, w=0.2, color=RED if mk[1] else INK, fill=NG_FILL if mk[1] else "#e3e6ea")
            nodes.update({("wall", tuple(c)): c for c in C})
        for n, p in nodes.items():
            if n in ctx.on_walls:
                continue
            f = (sup.get(n) or {}).get("footing")
            if f:
                b, t = float(f["B" if o == 0 else "L"]) * k / 2, float(f["t"]) * k
                x, z = Q(p)
                R.rect(x - b, z - t, x + b, z, w=0.3, color=INK, fill="#eef0f3")
                g = ctx.footing.get(n)
                if g:
                    lab.put([(x, z - t / 2 - 0.8, "middle", 0)], g["name"], 6, True, RED if g["status"] != "ok" else INK)
            elif n in sup and bears(sup[n]):
                x, z = Q(p)
                R.poly([(x, z), (x - 1.5, z - 2.4), (x + 1.5, z - 2.4)], w=0.25)
        layer = lambda m: 4 if m.col and m.rc else 3 if m.col else 2 if m.type == "beam" or m.role == "chord" else 1 if m.role == "web" else 0   # noqa: E731
        for lv in range(5):
            polys = []
            for m in e["members"]:
                if layer(m) != lv:
                    continue
                a, b = np.array(Q(m.a)), np.array(Q(m.b))
                if m.rc and m.horiz:                   # floor level = top of the beam
                    a, b = a - (0, m.depth * k / 2), b - (0, m.depth * k / 2)
                pts = _bar(a, b, seen_width(m) * k)
                if pts:
                    polys.append((pts, RED if m.ng else INK if m.rc else ctx.colors[m.sid], NG_FILL if m.ng else None))
                if m.vert:
                    lab.block(min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
            _union(R, polys, w=0.2 if lv in (2, 4) else 0.12)
        breaks = {n for m in e["members"] if m.col for n in (m.i, m.j)}
        seen: dict = {}
        for m, a, b in sorted(runs(e["members"], breaks), key=lambda r: (not r[0].ng, -float(np.linalg.norm(r[2] - r[1])))):
            p, q = np.array(Q(a)), np.array(Q(b))
            L = float(np.linalg.norm(q - p))
            mid = (p + q) / 2
            if not m.rc and any(np.linalg.norm(mid - s) < 22 for s in seen.get(m.label, [])):
                continue
            d = (q - p) / L
            ang = _readable(math.degrees(math.atan2(d[1], d[0])))
            u = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            n = np.array([-u[1], u[0]])
            w, size = seen_width(m) * k, 5.8
            shift = -m.depth * k / 2 if m.rc and m.horiz else 0.0
            c = []
            for t in (0.5, 0.35, 0.65, 0.22, 0.78):
                base = p + d * L * t + np.array([0.0, shift])
                if m.rc and m.horiz and w > 2.6:
                    c.append((*(base - n * 0.75), "middle", ang))
                c += [(*(base + n * (w / 2 + 1.0)), "middle", ang), (*(base - n * (w / 2 + 2.6)), "middle", ang)]
            if lab.put(c, m.label, size, True, RED if m.ng else INK if m.rc else ctx.colors[m.sid], must=m.ng or m.label not in seen):
                seen.setdefault(m.label, []).append(mid)
        for C, mk in e["walls"]:
            u, v = sum(float(c[o]) for c in C) / len(C) * k, sum(float(c[2]) for c in C) / len(C) * k
            lab.put([(u, v + d, "middle", 0) for d in (-0.8, 2.5, -4.1)], mk[0], 6.2, True, RED if mk[1] else INK)
        # levels on the right, grid and spans below
        x0, y0, x1, y1 = _joint_bounds(R, lab.rec)
        lo, hi = min(p[2] for p in nodes.values()), max(p[2] for p in nodes.values())
        zs = [(n, z) for n, z in ctx.levels if lo - TOL <= z <= hi + TOL]
        if hi > max([z for _, z in zs], default=lo) + 0.15:
            zs.append(("TOP", float(hi)))
        last = -1e9
        for n, z in zs:
            y = z * k
            R.line(x1 + 2, y, x1 + 9, y, w=0.15, color=BLUE)
            R.poly([(x1 + 4, y), (x1 + 3, y + 1.6), (x1 + 5, y + 1.6)], w=0.15, color=BLUE)
            if y - last > 2.4:
                R.text(x1 + 9.8, y - 0.8, f"{n}  EL {z:+.3f}", 5.8, "start", color=BLUE)
                last = y
        for (_, za), (_, zb) in zip(zs, zs[1:]):
            R.dim(x0 - 4, za * k, x0 - 4, zb * k, f"{(zb - za) * 1000:.0f}")
        if len(zs) > 2:
            R.dim(x0 - 9, zs[0][1] * k, x0 - 9, zs[-1][1] * k, f"{(zs[-1][1] - zs[0][1]) * 1000:.0f}")
        here = [(n, p) for n, p in grid if x0 - 0.5 <= p * k <= x1 + 0.5]
        yb, chain = y0 - 5, y0 - 5
        if len(here) > 2:
            yb -= 5.0
        for n, p in here:
            R.line(p * k, y1 + 2, p * k, yb - 2.5, w=0.1, color=GREY, dash=(4, 0.8, 0.6, 0.8))
            R.circle(p * k, yb - 5.7, 3.2, w=0.25)
            R.text(p * k, yb - 6.8, n, 7.5, bold=True)
        for (_, a), (_, b) in zip(here, here[1:]):
            R.dim(a * k, chain, b * k, chain, f"{(b - a) * 1000:.0f}")
        if len(here) > 2:
            R.dim(here[0][1] * k, yb, here[-1][1] * k, yb, f"{(here[-1][1] - here[0][1]) * 1000:.0f}")
        if not here:
            a, b = min(p[o] for p in nodes.values()), max(p[o] for p in nodes.values())
            R.dim(a * k, yb, b * k, yb, f"{(b - a) * 1000:.0f}")
        lab.flush(R)
        return R
    return build
