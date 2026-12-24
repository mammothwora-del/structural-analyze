"""Footings under RC walls on the ground: strip footings on soil or pile caps along the walls (EIT 1008-38 / ACI 318-95).

Walls on the ground that touch each other (in line, L, T, box) and the columns that stand on their lines get ONE footing: a
strip under every wall line, joined where the lines meet. How the analysis shares the load between a wall and the columns at
its ends is that of a base that does not settle, so only the footing of both together has a meaningful load. The columns on the
strips therefore have no pad of their own (``wall_footing_nodes``; footing_design.py and foundations.py leave them out).

The footing is taken as rigid (the wall above is a deep beam along it):
  * on soil: linear pressure under the whole plan area (overlaps of the strips counted once), no tension;
  * on piles: P_i = a + b x_i + c y_i from the equilibrium of the group.

Width, thickness and pile positions are chosen by the program (or typed in): the smallest strip that carries the service load
on the allowable bearing pressure, or two rows of the model's piles along the walls, close enough for the safe load of a pile when that
is given; then the thickness that passes every check.

Checks: bearing or pile load (service), overturning, bending across the strip at the wall face (15.4.2), one-way shear at d
(15.5.2), bending along the strip at its ends and across door openings between two walls of one line, two-way shear at columns
and piles (11.12), minimum steel, spacing, anchorage of the bars (12.2, 12.5), wall bars into the footing (15.8), depth (15.7).

Not covered (reported): walls that meet at another angle than 90 degrees, uplift, piles in tension, sliding, settlement and
the stiffness of the soil, strips that run into the pad of another column.

Equations in kgf, cm, ksc like footing_design.py; results in kN and m (bar data in cm, cm2)."""
from __future__ import annotations

import math

import numpy as np

from .footing_design import FC_DEFAULT, RHO_TEMP, _chk, _column_at, _combo_R, _frac, _pile_b0, _vc2, choose_bars, ld_compression, ld_hook, ld_straight
from .footing_design import _opts as footing_opts
from .foundations import at_footing_top, dead_factor, pedestal_at, pile_inputs, service_combinations
from .rc_design import BARS, GRADES, KGF_PER_KN, KSC_PER_MPA, PHI_B, PHI_V, as_required, rho_balanced
from .sections import MATERIALS
from .steel_design import design_combinations

K = KGF_PER_KN
TOL = 1e-3
DEFAULTS = {"B": None, "t": None,        # m; None: chosen by the program
            "rows": None,                # rows of piles; None: 2, then 3
            "pile_step": None,           # m, largest distance of piles along the wall; None: from the safe load, else 1.50
            "gap": 2.5}                  # m, longest opening between two walls of one line that the strip runs through
B_MIN, B_MAX, B_STEP, T_STEP, T_MAX = 0.60, 4.0, 0.05, 0.05, 1.5
T_MIN = {"spread": 0.30, "piles": 0.40}
PILE_STEP = (2.0, 1.75, 1.5, 1.25, 1.0, 0.875, 0.75)


def _opts(model: dict, options: dict | None) -> dict:
    given = (model.get("wall_footing") or {}) | (options or {})
    o = {**footing_opts(model, {k: v for k, v in (options or {}).items() if k not in DEFAULTS}), **DEFAULTS}
    for k in DEFAULTS:
        v = given.get(k)
        if v in (None, ""):
            continue
        o[k] = float(v)
        if not o[k] > 0:
            raise ValueError(f"wall footing: {k} must be > 0")
    if o["rows"] is not None:
        o["rows"] = int(o["rows"])
        if o["rows"] not in (1, 2, 3, 4):
            raise ValueError("wall footing: rows of piles must be 1 to 4")
    return o


# --------------------------------------------------------------------------------------------- plan
def _touch(a, b) -> bool:
    """Do two wall lines meet, cross or lie end to end?"""
    if abs(a["z"] - b["z"]) > TOL:
        return False
    if abs(a["ex"] @ b["n"]) < 1e-6:                                           # parallel
        lo, hi = _on(a, b)
        return _dist(a, b) < 0.02 and min(a["s1"], hi) - max(a["s0"], lo) > -0.02
    p = np.linalg.solve(np.array([a["n"][:2], b["n"][:2]]), [a["d"], b["d"]])
    return all(q["s0"] - 0.02 <= p @ q["ex"][:2] <= q["s1"] + 0.02 for q in (a, b))


def _on(a, b):
    """The ends of line b as distances along line a."""
    p = [(b["ex"] * s + b["n"] * b["d"]) @ a["ex"] for s in (b["s0"], b["s1"])]
    return min(p), max(p)


def _dist(a, b):
    return abs((b["ex"] * b["s0"] + b["n"] * b["d"]) @ a["n"] - a["d"])


def wall_lines(model: dict, gap: float = DEFAULTS["gap"]) -> list[dict]:
    """Lines of walls on the ground (base support set): walls end to end or with an opening of at most ``gap`` are one line."""
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    runs: dict[tuple, list] = {}
    for w in model.get("walls") or []:
        bs = w.get("base_support")
        if not bs or str(bs) == "none" or any(c not in xyz for c in w["corners"]):
            continue
        C = np.array([xyz[c] for c in w["corners"]])
        foot = C[C[:, 2] < C[:, 2].min() + TOL]
        if len(foot) != 2:
            continue
        ex = foot[1] - foot[0]
        ex = ex / np.linalg.norm(ex)
        if next(v for v in ex if abs(v) > 1e-9) < 0:
            ex = -ex
        n = np.array([-ex[1], ex[0], 0.0])
        s = sorted(float(p @ ex) for p in foot)
        d, z = float(foot[0] @ n), float(foot[0, 2])
        runs.setdefault((*np.round(ex, 4), round(d, 3), round(z, 3)), []).append(
            {"id": w["id"], "label": w.get("label") or w["id"], "ex": ex, "n": n, "d": d, "z": z, "s0": s[0], "s1": s[1], "t": float(w.get("thickness", 0.2)),
             "material": w.get("material")})
    out = []
    for ps in runs.values():
        ps.sort(key=lambda p: p["s0"])
        cur = None
        for p in ps:
            if cur is not None and p["s0"] - cur["s1"] <= gap + TOL:
                if p["s0"] - cur["s1"] > TOL:
                    cur["gaps"].append((cur["s1"], p["s0"]))
                cur["s1"] = max(cur["s1"], p["s1"])
                cur["t"], cur["tmin"] = max(cur["t"], p["t"]), min(cur["tmin"], p["t"])
                cur["walls"].append(p["id"]), cur["labels"].append(p["label"])
            else:
                cur = {**{k: p[k] for k in ("ex", "n", "d", "z", "s0", "s1", "t", "material")}, "tmin": p["t"], "walls": [p["id"]], "labels": [p["label"]], "gaps": []}
                out.append(cur)
    return out


class Plan:
    """Wall lines that meet, with the columns on them, in axes along the longest line. ``reason`` when it cannot be designed."""

    def __init__(self, lines, model):
        self.lines = sorted(lines, key=lambda a: -(a["s1"] - a["s0"]))
        a = self.lines[0]
        self.ex, self.ey, self.z = a["ex"], a["n"], a["z"]
        self.walls = [w for q in self.lines for w in q["walls"]]
        name = {i: n for q in self.lines for i, n in zip(q["walls"], q["labels"])}
        order = {w["id"]: k for k, w in enumerate(model.get("walls") or [])}
        self.walls.sort(key=lambda w: order.get(w, 0))
        self.labels = [name[w] for w in self.walls]
        self.reason = None
        if any(min(abs(q["ex"] @ self.ey), abs(q["ex"] @ self.ex)) > 1e-3 for q in self.lines):
            self.reason = "walls that meet at another angle than 90 degrees: the footing under them is not designed"
        ends = np.array([q["ex"] * s + q["n"] * q["d"] for q in self.lines for s in (q["s0"], q["s1"])])
        u, v = ends @ self.ex, ends @ self.ey
        self.o = self.ex * (u.min() + u.max()) / 2 + self.ey * (v.min() + v.max()) / 2 + np.array([0, 0, self.z])
        self.segs = []
        for q in self.lines:
            along = abs(q["ex"] @ self.ex) > 0.5                                # along x of the plan, else along y
            p = [self.xy(q["ex"] * s + q["n"] * q["d"]) for s in (q["s0"], q["s1"])]
            k = 0 if along else 1
            g = [sorted(self.xy(q["ex"] * s + q["n"] * q["d"])[k] for s in ab) for ab in q["gaps"]]
            self.segs.append({"axis": k, "a": min(p[0][k], p[1][k]), "b": max(p[0][k], p[1][k]), "c": p[0][1 - k], "t": q["t"], "tmin": q["tmin"], "gaps": g,
                              "walls": q["walls"], "labels": q["labels"], "material": q["material"]})
        for s in self.segs:                                                    # does another line pass through or end at the ends of this one?
            s["joined"] = [any(o is not s and o["axis"] != s["axis"] and abs(o["c"] - e) < 0.02 and o["a"] - 0.02 <= s["c"] <= o["b"] + 0.02 for o in self.segs) for e in (s["a"], s["b"])]
            s["cross"] = sorted(o["c"] for o in self.segs if o["axis"] != s["axis"] and s["a"] - 0.02 <= o["c"] <= s["b"] + 0.02 and o["a"] - 0.02 <= s["c"] <= o["b"] + 0.02)
        self.cols = []

    def xy(self, p):
        d = np.asarray(p, dtype=float) - self.o if hasattr(self, "o") else np.asarray(p, dtype=float)
        return float(d @ self.ex), float(d @ self.ey)

    def seg_of(self, x, y):
        for s in self.segs:
            u, v = (x, y) if s["axis"] == 0 else (y, x)
            if abs(v - s["c"]) < 0.02 and s["a"] - 0.02 <= u <= s["b"] + 0.02:
                return s, u
        return None, None


def wall_plans(model: dict, gap: float | None = None) -> list[Plan]:
    """The footings under walls: one per set of wall lines that meet, with the supports (columns) that stand on them."""
    gap = float(gap or (model.get("wall_footing") or {}).get("gap") or DEFAULTS["gap"])
    lines = wall_lines(model, gap)
    left, out = list(range(len(lines))), []
    while left:
        comp, todo = [], [left.pop(0)]
        while todo:
            i = todo.pop()
            comp.append(i)
            near = [j for j in left if _touch(lines[i], lines[j])]
            left = [j for j in left if j not in near]
            todo += near
        P = Plan([lines[i] for i in comp], model)
        xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
        for s in model.get("supports", []):
            p = xyz.get(s["node"])
            if p is None or s.get("lateral") or abs(p[2] - P.z) > TOL:
                continue
            x, y = P.xy(p)
            seg, u = P.seg_of(x, y)
            if seg is not None:
                P.cols.append({"node": s["node"], "x": x, "y": y, "label": (s.get("footing") or {}).get("label") or s["node"]})
        out.append(P)
    return out


def wall_footing_nodes(model: dict) -> dict[str, int]:
    """Supports that stand on the footing of a wall: {node: number of the plan}. They have no pad of their own."""
    if not model.get("walls"):
        return {}
    return {c["node"]: k for k, P in enumerate(wall_plans(model)) if not P.reason for c in P.cols}


def on_wall_footings(model: dict) -> tuple[dict[str, int], list[str]]:
    """(``wall_footing_nodes``, a note that names the columns) for the designs of single footings."""
    on = wall_footing_nodes(model)
    names = [(s.get("footing") or {}).get("label") or s["node"] for s in model.get("supports", []) if s["node"] in on and s.get("footing")]
    if not names:
        return on, []
    return on, [f"No footing of their own for {', '.join(names[:12])}{f' and {len(names) - 12} more' if len(names) > 12 else ''}: these columns stand on the footing of a wall "
                "and are designed with it (footings under walls)."]


# --------------------------------------------------------------------------------------------- pressure and piles
class Area:
    """Union of the strips as rectangular cells: area, moments, linear or no-tension pressure."""

    def __init__(self, rects):
        xs = sorted({round(v, 6) for r in rects for v in (r[0], r[2])})
        ys = sorted({round(v, 6) for r in rects for v in (r[1], r[3])})
        cells = []
        for x1, x2 in zip(xs, xs[1:]):
            for y1, y2 in zip(ys, ys[1:]):
                if any(r[0] <= (x1 + x2) / 2 <= r[2] and r[1] <= (y1 + y2) / 2 <= r[3] for r in rects):
                    cells.append((x1, y1, x2, y2))
        self.rects = rects
        C = np.array(cells)
        w, h, x, y = C[:, 2] - C[:, 0], C[:, 3] - C[:, 1], (C[:, 0] + C[:, 2]) / 2, (C[:, 1] + C[:, 3]) / 2
        a = w * h
        self.A = float(a.sum())
        self.G = np.array([[a.sum(), a @ x, a @ y], [a @ x, a @ (x * x + w * w / 12), a @ (x * y)], [a @ y, a @ (x * y), a @ (y * y + h * h / 12)]])
        self.cx, self.cy = self.G[0, 1] / self.A, self.G[0, 2] / self.A
        self.corners = np.array([(r[i], r[j]) for r in rects for i, j in ((0, 1), (2, 1), (2, 3), (0, 3))])
        self.ext = (C[:, 0].min(), C[:, 1].min(), C[:, 2].max(), C[:, 3].max())
        # fine cells for partial contact and for section cuts
        step = max(math.sqrt(self.A / 4000), 0.05)
        X, Y, DA = [], [], []
        for x1, y1, x2, y2 in cells:
            nx, ny = max(int(math.ceil((x2 - x1) / step)), 1), max(int(math.ceil((y2 - y1) / step)), 1)
            gx, gy = np.meshgrid(x1 + (np.arange(nx) + 0.5) * (x2 - x1) / nx, y1 + (np.arange(ny) + 0.5) * (y2 - y1) / ny, indexing="ij")
            X.append(gx.ravel()), Y.append(gy.ravel()), DA.append(np.full(nx * ny, (x2 - x1) * (y2 - y1) / nx / ny))
        self.X, self.Y, self.dA = np.concatenate(X), np.concatenate(Y), np.concatenate(DA)

    def pressure(self, N, Sx, Sy) -> dict:
        """N and its first moments (int q x dA = Sx, int q y dA = Sy) -> q = max(0, a + b x + c y)."""
        out = {"ok": False, "partial": False, "contact": 1.0, "p": None, "qmax": math.inf, "qmin": 0.0}
        if N <= 0:
            return out
        p = np.linalg.solve(self.G, [N, Sx, Sy])
        q = p[0] + self.corners @ p[1:]
        if q.min() >= -1e-9 * max(q.max(), 1):
            return {**out, "ok": True, "p": p, "qmax": float(q.max()), "qmin": float(max(q.min(), 0.0))}
        x0, y0, x1, y1 = self.ext
        if not (x0 < Sx / N < x1 and y0 < Sy / N < y1):
            return out
        F = np.column_stack([np.ones_like(self.X), self.X, self.Y])
        rhs = np.array([N, Sx, Sy])
        for _ in range(400):                                                    # Newton steps with half steps: the set in contact settles
            qc = F @ p
            on = qc > 0
            r = F[on].T @ (qc[on] * self.dA[on]) - rhs
            if np.max(np.abs(r) / np.array([N, N * max(x1 - x0, 1), N * max(y1 - y0, 1)])) < 1e-6:
                q = np.maximum(p[0] + self.corners @ p[1:], 0)
                return {**out, "ok": True, "partial": True, "p": p, "qmax": float(q.max()), "contact": float(self.dA[on].sum() / self.A)}
            J = (F[on] * self.dA[on][:, None]).T @ F[on]
            try:
                p = p - 0.7 * np.linalg.solve(J, r)
            except np.linalg.LinAlgError:
                break
        return out

    def beyond(self, pr, axis, s, w):
        """Net upward force of the soil on the part of the footing below coordinate ``s`` of an axis, and its moment about s."""
        U = self.X if axis == 0 else self.Y
        q = np.maximum(pr["p"][0] + pr["p"][1] * self.X + pr["p"][2] * self.Y, 0) - w
        on = U < s
        f = q[on] * self.dA[on]
        return float(f.sum()), float(f @ (s - U[on]))


def _pile_group(xy, N, Sx, Sy):
    """Pile loads of a rigid cap; (loads, moment that the group cannot take)."""
    x, y = xy[:, 0], xy[:, 1]
    G = np.array([[len(x), x.sum(), y.sum()], [x.sum(), x @ x, x @ y], [y.sum(), x @ y, y @ y]])
    p, *_ = np.linalg.lstsq(G, [N, Sx, Sy], rcond=1e-9)
    P = p[0] + p[1] * x + p[2] * y
    return P, float(np.hypot(Sx - P @ x, Sy - P @ y))


def _rects(P, B, over):
    out = []
    for s in P.segs:
        e = [B / 2 if j else over(s, k) for k, j in enumerate(s["joined"])]
        a, b, c = s["a"] - e[0], s["b"] + e[1], s["c"]
        s["e"] = e
        out.append((a, c - B / 2, b, c + B / 2) if s["axis"] == 0 else (c - B / 2, a, c + B / 2, b))
    return [tuple(round(v, 6) for v in r) for r in out]


def _stations(P, sp, step):
    """Pile positions along each line: a pair at +- sp/2 of every end, crossing and column, equal spaces of at most ``step`` between."""
    out = []
    for s in P.segs:
        hard = sorted({round(v, 4) for v in [s["a"], s["b"], *s["cross"], *(c["x"] if s["axis"] == 0 else c["y"] for c in P.cols if P.seg_of(c["x"], c["y"])[0] is s)]})
        keep = [hard[0]]
        for h in hard[1:]:
            if h - keep[-1] > 0.05:
                keep.append(h)
        st = [keep[0] - sp / 2]
        for h0, h1 in zip(keep, keep[1:]):
            lo, hi = h0 + sp / 2, h1 - sp / 2
            if hi - lo < sp - 1e-6:
                st.append((lo + hi) / 2)                                        # no room for a pair at both points: one in the middle
            else:
                n = max(int(math.ceil((hi - lo) / step - 1e-6)), 1)
                n = min(n, max(int((hi - lo) / sp + 1e-6), 1))
                st += [lo + (hi - lo) * k / n for k in range(n + 1)]
        st.append(keep[-1] + sp / 2)
        out.append(st)
    return out


def _piles(P, rows, sp, step):
    """[(x, y, segment, offset across, station number)], piles that two lines share only once."""
    off = [(r - (rows - 1) / 2) * sp for r in range(rows)]
    out = []
    for k, (s, st) in enumerate(zip(P.segs, _stations(P, sp, step))):
        for i, u in enumerate(st):
            for o in off:
                x, y = (u, s["c"] + o) if s["axis"] == 0 else (s["c"] + o, u)
                if all(math.hypot(x - q[0], y - q[1]) > 0.5 * sp for q in out):
                    out.append((round(x, 4), round(y, 4), k, round(o, 4), i))
    return out


# --------------------------------------------------------------------------------------------- main
def wall_footing_design(model: dict, options: dict | None = None, results: dict | None = None, walls: dict | None = None) -> dict:
    """``walls``: result of wall_design (for the wall bars that go into the footing)."""
    from .analysis import analyze
    from .connections import connection_inputs
    opt = _opts(model, options)
    res = results or analyze(model)
    combos, cnotes = design_combinations(model)
    svc, snotes = service_combinations(model)
    pin, _, _ = pile_inputs(model)
    kind = opt["type"] if opt["type"] != "auto" else ("piles" if pin["enabled"] else "spread")
    qa = (model.get("settings") or {}).get("allowable_bearing")
    qa = float(qa) if qa else None
    mats = {**MATERIALS, **model.get("materials", {})}
    conn = connection_inputs(model)
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    for k, v in ((res.get("mesh") or {}).get("nodes") or {}).items():
        xyz[k] = np.asarray(v, dtype=float)
    base = (res.get("mesh") or {}).get("wall_base") or {}
    ctx = {"model": model, "opt": opt, "kind": kind, "qa": qa, "pin": pin, "gamma": pin["concrete_density"], "fy": GRADES[opt["grade"]], "walls": walls}
    groups, bad = [], []
    pads = [(s["node"], xyz[s["node"]], s["footing"]) for s in model.get("supports", []) if s.get("footing") and not s.get("lateral") and s["node"] in xyz]
    plans = wall_plans(model, opt["gap"])
    for P in plans:
        item = {"id": P.walls[0], "ids": P.walls, "label": " + ".join(P.labels[:4]) + (f" + {len(P.labels) - 4} more" if len(P.labels) > 4 else "")}
        if P.reason:
            bad.append({**item, "reason": P.reason})
            continue
        fc = None
        for s in P.segs:
            m = mats.get(s["material"] or "", {})
            if m.get("fck") or m.get("fc"):
                fc = min(fc or 1e9, float(m.get("fck") or m["fc"]) * KSC_PER_MPA)
        nodes = sorted({n for w in P.walls for n in base.get(w, [])} | {c["node"] for c in P.cols})
        for c in P.cols:
            col = _column_at(model, c["node"], mats, conn)
            if col and col["kind"] != "other":
                ax = abs(P.ex[0]) > 0.707
                c1, c2 = (col["c1"], col["c2"]) if ax else (col["c2"], col["c1"])
                c.update(kind=col["kind"], cx=c1, cy=c2, section=col["section"], id=col["element"]["id"])
                fc = min(fc or 1e9, col.get("fc") or 1e9)
            c["ped"] = pedestal_at(model, c["node"], ctx["gamma"])
        ped = {c["node"]: c["ped"] for c in P.cols}
        at = np.array([P.xy(xyz[n]) for n in nodes])

        def loads(cs, default):
            out = []
            for cid, fac, *w in cs:
                R, fd = np.zeros((len(nodes), 6)), dead_factor(model, fac, default)
                for i, n in enumerate(nodes):
                    r = _combo_R(res, fac, n)
                    if r is not None:
                        h, W = ped.get(n, (0.0, 0.0))
                        R[i] = at_footing_top(r, h, fd * W)
                out.append((cid, R, fd, bool(w and w[0])))
            return out
        L = {"nodes": nodes, "at": at, "uls": loads(combos, 0.0), "sls": loads(svc, 1.0)}
        g = _size(P, L, opt["fc"] or (fc if fc and fc < 1e9 else FC_DEFAULT), ctx)
        g.update(item)
        on = {c["node"] for c in P.cols}
        for n, p, f in pads:                                                   # the pad of another column in the way
            if n in on or abs(p[2] - P.z) > 1.0:
                continue
            x, y = P.xy(p)
            hx, hy = (float(f["B"]) / 2, float(f["L"]) / 2) if abs(P.ex[0]) > 0.707 else (float(f["L"]) / 2, float(f["B"]) / 2)
            if any(r[0] < x + hx - TOL and r[2] > x - hx + TOL and r[1] < y + hy - TOL and r[3] > y - hy + TOL for r in g["rects"]):
                g["flags"].append({"level": "error", "where": f.get("label") or n, "text": f"the strip runs into the footing of {f.get('label') or n}: make one footing of "
                                   "both (not designed)", "text_th": f"ฐานแถบชนกับฐานราก {f.get('label') or n} ต้องทำเป็นฐานร่วม (ยังไม่ออกแบบ)"})
        groups.append((P, g))
    for i, (P, g) in enumerate(groups):                                       # two strips that overlap
        for Q, h in groups[i + 1:]:
            if abs(P.z - Q.z) < 1.0 and _overlap(P, g, Q, h):
                for a, b in ((g, h), (h, g)):
                    a["flags"].append({"level": "error", "where": b["label"], "text": f"the strip overlaps the one under {b['label']}: make one mat of both (not designed)",
                                       "text_th": f"ฐานแถบซ้อนกับฐานใต้ {b['label']} ต้องทำเป็นฐานแผ่ร่วม (ยังไม่ออกแบบ)"})
    # equal footings are one type
    types: dict[str, dict] = {}
    for P, g in groups:
        _status(g)
        rb = g["rebar"]
        key = repr((g["type"], g["B"], g["t"], g["status"], [(s["axis"], round(s["a"], 3), round(s["b"], 3), round(s["c"], 3), s["t"], s["gaps"]) for s in P.segs],
                    [(round(c["x"], 3), round(c["y"], 3), c.get("cx"), c.get("cy")) for c in P.cols], [(k, v and (v["bar"], v["s"])) for k, v in rb.items() if k != "wall"],
                    len((g["piles"] or {}).get("layout", [])), sorted({f["text"] for f in g["flags"] if f["level"] == "error"})))
        if key in types:
            q = types[key]
            q["places"].append(g["places"][0]), q["ids"].extend(g["ids"]), q["members"].append(g["label"]), q["nodes"].extend(g["nodes"])
            if (g["util"] or 0) > (q["util"] or 0):
                q.update({k: g[k] for k in ("util", "governing", "checks", "service")})
        else:
            types[key] = {**g, "members": [g["label"]]}
    out = sorted(types.values(), key=lambda g: (-g["length"], -g["B"]))
    from .wall_footing_draw import wall_footing_figures
    for i, g in enumerate(out):
        g["name"] = f"WF{i + 1}"
        g["n"] = len(g["places"])
        g["figures"] = wall_footing_figures(g, opt)
    counts = {"ok": 0, "fail": 0, "not_covered": 0}
    for g in out:
        counts[g["status"]] += 1
    utils = [g["util"] for g in out if g["util"] is not None]
    notes = list(cnotes) + [
        "One footing under all walls on the ground that meet, together with the columns on their lines: these columns have no pad of their own. The load is shared "
        "between wall and columns as for a base that does not settle, so only the sum on the common footing is used.",
        f"Footing type: {'pile caps along the walls' if kind == 'piles' else 'strip footings on soil'}"
        + ((" (piles are enabled in Connections)" if kind == "piles" else " (piles are off in Connections)") if opt["type"] == "auto" else "") + ". Rigid footing: "
        + ("pile loads from the equilibrium of the group." if kind == "piles" else "linear soil pressure, no tension."),
        ("Width and thickness " + ("typed in" if opt["B"] and opt["t"] else "chosen by the program where they are not typed in") + f": width in steps of {B_STEP * 100:.0f} cm, "
         f"thickness in steps of {T_STEP * 100:.0f} cm."),
        f"Bars {opt['grade']} (fy = {ctx['fy']:.0f} ksc), clear cover {opt['cover'] * 100:.1f} cm (7.7.1, cast against earth). Bars across the strip in the bottom layer.",
        "The wall is a deep beam along its footing: bending along the strip is checked at its ends"
        + (", between the piles (w s²/10)" if kind == "piles" else "") + " and across openings between two walls of one line.",
        ("Piles: " + f"{pin['shape']} {pin['size'] * 1000:.0f} mm at {pin['spacing'] * 1000:.0f} mm across the wall (Connections input). "
         + (f"Safe load {pin['safe_load']:g} kN per pile (INPUT)." if pin["safe_load"] else "Safe load NOT GIVEN: the pile loads are shown but not checked.")) if kind == "piles" else
        (f"Allowable bearing {qa:g} kN/m² (INPUT); footing weight added, soil above the footing not added. Overturning FS = {opt['fs_overturning']:g} with the full dead load, "
         "1.0 with 0.6 D." if qa else "No allowable bearing pressure in the model settings: the width cannot be chosen."),
        *snotes,
        "Not checked: sliding (H / N is shown), settlement, soil stiffness, pile capacity, piles in tension, tie beams to other footings.",
    ]
    return {"code": "EIT1008", "code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "type": kind, "options": opt, "groups": out, "not_covered": bad,
            "summary": {**counts, "n": len(out), "n_footings": len(groups), "n_not_covered": len(bad), "max_util": max(utils) if utils else None}, "notes": notes}


def _overlap(P, g, Q, h) -> bool:
    def corners(P, r):
        return np.array([(P.o + P.ex * x + P.ey * y)[:2] for x, y in ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))])
    for r in g["rects"]:
        A = corners(P, r)
        for s in h["rects"]:
            B = corners(Q, s)
            sep = False
            for C in (A, B):
                for k in range(2):
                    n = C[k + 1] - C[k]
                    a, b = A @ n / np.linalg.norm(n), B @ n / np.linalg.norm(n)
                    sep |= a.max() < b.min() + 1e-3 or b.max() < a.min() + 1e-3
            if not sep:
                return True
    return False


def _status(g):
    err = any(f["level"] == "error" for f in g["flags"])
    g["checks"].sort(key=lambda c: (c["ratio"] <= 1 + 1e-9, c["id"] in RULE, -c["ratio"]))
    w = g["checks"][0] if g["checks"] else None
    g["util"], g["governing"] = (w["ratio"], w) if w else (None, None)
    g["status"] = "fail" if w and w["ratio"] > 1 + 1e-9 else "not_covered" if err or not w else "ok"


RULE = {"as_min_T", "as_min_L", "spacing_T", "spacing_L", "depth", "anchorage_T", "dowel_ld"}
WIDTH = {"bearing_soil", "overturning", "overturning_u"}


def _over(P):
    """Free end of a strip beyond the end of the wall line: as wide as the side, at least 10 cm past a column there."""
    def f(s, k, a):
        end = s["a"] if k == 0 else s["b"]
        c = max((q.get("cx" if s["axis"] == 0 else "cy") or 0.0 for q in P.cols if P.seg_of(q["x"], q["y"])[0] is s and abs((q["x"] if s["axis"] == 0 else q["y"]) - end) < 0.02), default=0.0)
        return max(a, c / 2 + 0.10)
    return f


def _least_width(rows, pin) -> float:
    """Width that holds the rows of piles with 5 cm of concrete beside them."""
    return (rows - 1) * pin["spacing"] + pin["size"] + 0.10


def _size(P, L, fc, ctx) -> dict:
    """Smallest footing that passes; when none does, the one that comes closest."""
    opt, kind, pin = ctx["opt"], ctx["kind"], ctx["pin"]
    tw = max(s["t"] for s in P.segs)
    # narrowest strip: 15 cm of hooked bar on both sides of the wall, 5 cm beside a column
    narrow = max([tw + 2 * (opt["cover"] + 0.15)] + [((c.get("cy") if P.seg_of(c["x"], c["y"])[0]["axis"] == 0 else c.get("cx")) or 0.0) + 0.10 for c in P.cols])
    up = lambda v: math.ceil(v / B_STEP - 1e-9) * B_STEP                            # noqa: E731
    t = opt["t"] or max(T_MIN[kind], math.ceil((opt["cover"] + 0.15) / T_STEP - 1e-9) * T_STEP)
    layouts, k = [], 0
    if kind == "piles":
        sp, dp = pin["spacing"], pin["size"]
        steps = [opt["pile_step"]] if opt["pile_step"] else [s for s in PILE_STEP if s >= sp - 1e-9 and (pin["safe_load"] or s <= 1.5)] or [sp]
        for r in ([opt["rows"]] if opt["rows"] else [2, 3]):
            for st in steps:
                xy = _piles(P, r, sp, max(st, sp))
                if not layouts or layouts[-1][0] != r or len(xy) > len(layouts[-1][1]):
                    layouts.append((r, xy))
        layouts.sort(key=lambda q: (len(q[1]), q[0]))
        layouts = [q for q in layouts if not opt["B"] or opt["B"] >= _least_width(q[0], pin) - 1e-9] or layouts[:1]
        B = lambda: opt["B"] or max(up((layouts[k][0] - 1) * sp + 2 * max(dp, 0.15)), up(narrow)) + wide      # noqa: E731
    else:
        B = lambda: opt["B"] or max(B_MIN, up(narrow)) + wide                       # noqa: E731
    wide, best = 0.0, None
    while True:
        b = round(B(), 4)
        if kind == "piles":
            rows, xy = layouts[k]
            g = _evaluate(P, L, b, t, fc, ctx, lambda s, e: sp / 2 + max((b - (rows - 1) * sp) / 2, 0.15), xy, rows)      # noqa: B023
        else:
            g = _evaluate(P, L, b, t, fc, ctx, lambda s, e: _over(P)(s, e, (b - tw) / 2), None, 0)          # noqa: B023
        bad = {c["id"]: c["ratio"] for c in g["checks"] if c["ratio"] > 1 + 1e-9}
        if not bad or g["stop"]:
            return g
        worst = max(bad.values())
        if best is None or worst < best[0] - 1e-6:
            best = (worst, g)
        step = B_STEP if b < 2 else 2 * B_STEP
        if "pile_load" in bad and k < len(layouts) - 1:
            k += 1
        elif not opt["B"] and b < B_MAX - 1e-9 and (set(bad) & WIDTH if kind == "spread" else set()) | (set(bad) & {"anchorage_T"} if set(bad) <= {"anchorage_T"} else set()):
            wide += step
        elif set(bad) - WIDTH - {"pile_load"} and not opt["t"] and t < T_MAX - 1e-9:
            t = round(t + T_STEP, 4)
        else:
            return best[1]


def _evaluate(P, L, B, t, fc, ctx, over, piles, rows) -> dict:
    opt, kind, pin, gamma, fy = ctx["opt"], ctx["kind"], ctx["pin"], ctx["gamma"], ctx["fy"]
    rects = _rects(P, B, over)
    A = Area(rects)
    tw = min(s["tmin"] for s in P.segs)
    cover, tc, Bc = opt["cover"] * 100, t * 100, B * 100
    g = {"type": kind, "B": B, "t": t, "tw": tw, "rects": rects, "area": A.A, "volume": A.A * t, "length": sum(s["b"] - s["a"] for s in P.segs), "fc": fc, "fy": fy,
         "grade": opt["grade"], "cover": cover, "segments": P.segs, "nodes": [c["node"] for c in P.cols],
         "columns": [{k: c.get(k) for k in ("node", "label", "x", "y", "cx", "cy", "section", "kind")} for c in P.cols], "flags": [], "checks": [], "rebar": {}, "piles": None, "service": None,
         "places": [{"origin": [float(v) for v in P.o], "ex": [float(v) for v in P.ex], "walls": P.walls, "nodes": [c["node"] for c in P.cols]}], "stop": False}
    checks, flags = g["checks"], g["flags"]
    if B < max(s["t"] for s in P.segs) + max(0.10, 2 * opt["cover"] + 0.05) - 1e-9:
        flags.append({"level": "error", "where": "", "text": f"the strip of {B:.2f} m typed in is hardly wider than the wall, with no room for bars: not designed", "text_th":
                      f"ความกว้างฐานที่ป้อน {B:.2f} ม. แทบไม่กว้างกว่าผนัง ไม่มีที่ใส่เหล็ก จึงไม่ออกแบบ"})
        return {**g, "stop": True}
    if opt["t"] and tc - cover - 1.5 * max(BARS[b][0] for b in opt["bars"]) < 5.0:
        flags.append({"level": "error", "where": "", "text": f"the thickness of {t:.2f} m typed in leaves no depth above the bars with {cover:.1f} cm of cover: not designed",
                      "text_th": f"ความหนาฐานที่ป้อน {t:.2f} ม. ไม่เหลือความลึกเหนือเหล็กเมื่อหักระยะหุ้ม {cover:.1f} ซม. จึงไม่ออกแบบ"})
        return {**g, "stop": True}
    if kind == "piles" and B < _least_width(rows, pin) - 1e-9:
        need = _least_width(rows, pin)
        flags.append({"level": "error", "where": "", "text": f"the strip of {B:.2f} m typed in does not hold {rows} row(s) of piles, which need {need:.2f} m: not designed",
                      "text_th": f"ความกว้างฐานที่ป้อน {B:.2f} ม. ใส่เสาเข็ม {rows} แถวไม่ได้ ต้องกว้างอย่างน้อย {need:.2f} ม. จึงไม่ออกแบบ"})
        return {**g, "stop": True}
    xy = np.array([(q[0], q[1]) for q in piles]) if piles else None

    def resultant(R, W):
        """N, int q x dA, int q y dA at the base of the footing, from the reactions at its top and its weight W."""
        m = np.column_stack([-R[:, 4] - t * R[:, 0], R[:, 3] - t * R[:, 1]])          # global X, Y (see footing_design._spread_demands)
        mx, my = m @ P.ex[:2], m @ P.ey[:2]
        return R[:, 2].sum() + W, R[:, 2] @ L["at"][:, 0] + mx.sum() + W * A.cx, R[:, 2] @ L["at"][:, 1] + my.sum() + W * A.cy, mx, my
    # ---- service loads
    best = {}
    for cid, R, fd, wind in L["sls"]:
        W = fd * gamma * t * A.A
        N, Sx, Sy, *_ = resultant(R, W)
        H = float(np.hypot(R[:, 0].sum(), R[:, 1].sum()))
        if N > 0 and (H / N) > best.get("HN", (0.0,))[0]:
            best["HN"] = (float(H / N), cid)
        if kind == "piles":
            p, un = _pile_group(xy, N, Sx, Sy)
            allow = pin["safe_load"] * (pin["wind_increase"] if wind else 1.0) if pin["safe_load"] else None
            v = float(p.max()) / (allow or 1.0)
            if v > best.get("pile", (-1.0,))[0]:
                best["pile"] = (v, cid, float(p.max()), float(p.min()), allow, N)
            if p.min() < best.get("low", (0.0,))[0]:
                best["low"] = (float(p.min()), cid)
            if un > max(best.get("un", (0.01,))[0], 0.02 * N * B):
                best["un"] = (un, cid)
            continue
        pr = A.pressure(N, Sx, Sy)
        if not pr["ok"]:
            best["over"] = (cid,)
            continue
        if pr["qmax"] > best.get("q", (-1.0,))[0]:
            best["q"] = (pr["qmax"], cid, pr["qmin"], N, pr["partial"])
        x0, y0, x1, y1 = A.ext
        req = opt["fs_overturning"] if fd >= 1 - 1e-9 else 1.0
        for u, c, lo, hi in ((Sx / N, A.cx, x0, x1), (Sy / N, A.cy, y0, y1)):
            fs = (hi - c) / (u - c) if u > c + 1e-9 else (c - lo) / (c - u) if u < c - 1e-9 else math.inf
            if req / fs > best.get("fs", (0.0,))[0]:
                best["fs"] = (req / fs, cid, fs, req)
    g["HN"] = {"value": best["HN"][0], "combo": best["HN"][1]} if "HN" in best else None
    if kind == "piles":
        v, cid, pmax, pmin, allow, N = best["pile"]
        g["service"] = {"combo": cid, "max": pmax, "min": pmin, "allow": allow, "N": float(N)}
        if allow:
            checks.append(_chk("pile_load", "Load on the most loaded pile (service)", "safe load (INPUT)", pmax, allow, "kN", {"N incl. footing (kN)": N, "piles": len(piles)}, cid))
        else:
            g["pile_load"] = "not_checked"
            flags.append({"level": "warn", "where": "", "text": f"largest pile load {pmax:.0f} kN ({cid}, service): NOT CHECKED, no safe load is given in Connections",
                          "text_th": f"แรงลงเสาเข็มสูงสุด {pmax:.0f} kN ({cid} ใช้งาน) ยังไม่ได้ตรวจ เพราะไม่ได้ป้อนน้ำหนักปลอดภัยของเข็ม"})
        if "low" in best and best["low"][0] < -0.5:
            flags.append({"level": "error", "where": "", "text": f"a pile is in tension: {-best['low'][0]:.0f} kN ({best['low'][1]}, service). The pile, its bars into the cap and top bars "
                          "are not designed", "text_th": f"มีเสาเข็มรับแรงดึง {-best['low'][0]:.0f} kN ({best['low'][1]} ใช้งาน) ยังไม่ออกแบบเข็มรับแรงดึงและเหล็กบน"})
        if "un" in best:
            flags.append({"level": "error", "where": "", "text": f"piles in one row do not take a moment of {best['un'][0]:.1f} kN·m across the wall ({best['un'][1]})",
                          "text_th": f"เสาเข็มแถวเดียวรับโมเมนต์ขวางผนัง {best['un'][0]:.1f} kN·m ไม่ได้ ({best['un'][1]})"})
    else:
        if "over" in best or "q" not in best:
            checks.append(_chk("overturning", "Overturning (service)", "practice (ASSUMED)", opt["fs_overturning"], 0.0, "", {"FS": 0.0}, best.get("over", ("",))[0], ratio=99.0))
            g["note"] = "resultant outside the footing"
        else:
            v, cid, qmin, N, partial = best["q"]
            g["service"] = {"combo": cid, "qmax": v, "qmin": qmin, "qa": ctx["qa"], "N": float(N), "partial": partial}
            if ctx["qa"]:
                checks.append(_chk("bearing_soil", "Soil bearing (service)", "allowable (INPUT)", v, ctx["qa"], "kN/m²",
                                   {"N incl. footing (kN)": N, "q min (kN/m²)": qmin, "partial contact": "yes (no tension)" if partial else "no"}, cid))
            else:
                flags.append({"level": "error", "where": "", "text": "no allowable bearing pressure in the model settings: the width of the footing cannot be " + ("checked" if opt["B"] else "chosen"),
                              "text_th": "ไม่ได้ป้อนหน่วยแรงแบกทานที่ยอมให้ จึง" + ("ตรวจ" if opt["B"] else "เลือก") + "ความกว้างฐานไม่ได้"})
            if "fs" in best:
                r, cid, fs, req = best["fs"]
                checks.append(_chk("overturning", "Overturning (service), FS = edge distance / e", "practice (ASSUMED)", req, fs, "", {"FS": fs, "FS required": req}, cid, ratio=r))
        if not ctx["qa"] and not opt["B"]:
            checks.clear()                                                      # nothing to choose the width from: no size, no bars
            return {**g, "stop": True}
        if any(c["ratio"] > 1 + 1e-9 for c in checks) and not opt["B"] and B < B_MAX - 1e-9:
            return g                                                            # wider first, no need for the bars yet
    # ---- factored loads
    db = [BARS[b][0] for b in opt["bars"]]
    dbT = dbL = db[min(1, len(db) - 1)]
    a_side = B / 2 - tw / 2
    U = []
    for cid, R, fd, _ in L["uls"]:
        w = fd * gamma * t
        N, Sx, Sy, mx, my = resultant(R, w * A.A)
        q = {"cid": cid, "R": R, "w": w, "mx": mx, "my": my, "N": N, "fc": fc}
        if N <= 0 or R[:, 2].sum() <= 0:
            flags.append({"level": "error", "where": "", "text": f"net uplift under factored loads ({cid}): top bars and anchorage are not designed",
                          "text_th": f"เกิดแรงยกสุทธิภายใต้น้ำหนักประลัย ({cid}) ยังไม่ออกแบบเหล็กบนและการยึดรั้ง"})
            continue
        if kind == "piles":
            q["P"], _ = _pile_group(xy, N, Sx, Sy)
            if q["P"].min() < -0.5 and not any(f["level"] == "error" and "tension" in f["text"] for f in flags):
                flags.append({"level": "error", "where": "", "text": f"a pile is in tension under factored loads: {-q['P'].min():.0f} kN ({cid}). The pile, its bars into the cap and top "
                              "bars are not designed", "text_th": f"มีเสาเข็มรับแรงดึงภายใต้น้ำหนักประลัย {-q['P'].min():.0f} kN ({cid}) ยังไม่ออกแบบเข็มรับแรงดึงและเหล็กบน"})
        else:
            q["pr"] = A.pressure(N, Sx, Sy)
            if not q["pr"]["ok"]:
                checks[:] = [c for c in checks if c["id"] != "overturning_u"] + [
                    _chk("overturning_u", "Resultant inside the footing (factored loads)", "statics", 1.0, 0.0, "", {}, cid, ratio=99.0)]
                continue
        U.append(q)
    if not U or any(c["id"] == "overturning_u" for c in checks):
        g["stop"] = kind == "piles" or not U or bool(opt["B"]) or B >= B_MAX - 1e-9
        if g["stop"]:
            flags.append({"level": "error", "where": "", "text": "the resultant lies outside the footing: the walls overturn on a footing of their own. Tie them to other "
                          "footings, make a mat, or use piles in tension (not designed)", "text_th": "แรงลัพธ์อยู่นอกฐาน ผนังพลิกคว่ำถ้าใช้ฐานของตัวเอง ต้องยึดกับฐานอื่น "
                          "ทำเป็นฐานแผ่ร่วม หรือใช้เข็มรับแรงดึง (ยังไม่ออกแบบ)"})
        return g
    env: dict[str, tuple] = {}

    def keep(k, v, cid, **more):
        if v > env.get(k, (0.0,))[0]:
            env[k] = (float(v), cid, more)
    smax = min(opt["s_max"] * 100, 3 * tc, 45.0)
    rho = RHO_TEMP[opt["grade"]]
    for _ in range(3):
        dT = tc - cover - dbT / 2
        dL = tc - cover - dbT - dbL / 2
        dt_top = tc - cover - dbL / 2
        env.clear()
        for q in U:
            _demands(P, q, A, L, B, t, tw, a_side, dT / 100, dL / 100, piles, rows, pin, kind, keep)
        MT = env.get("MT", (0.0, "", {}))[0] * K                                   # kN·m/m -> kgf·cm per cm ... per 100 cm: x 100 / 100
        As_T = as_required(MT * 100, 100.0, dT, fc, fy)
        nT = _per_m(max(As_T, rho * 100 * tc), opt, smax)
        ML = env.get("ML", (0.0, "", {}))[0] * K * 100
        As_L = as_required(ML, Bc, dL, fc, fy)
        barL = choose_bars(max(As_L, rho * Bc * tc), Bc, Bc - 2 * cover, opt, smax)
        ok = abs(BARS[nT[0]][0] - dbT) < 1e-9 and abs(BARS[barL[0]][0] - dbL) < 1e-9
        dbT, dbL = BARS[nT[0]][0], BARS[barL[0]][0]
        if ok:
            break
    g["d"] = {"T": dT, "L": dL}
    hook = opt["hooks"] == "always"
    rbT = {"bar": nT[0], "s": nT[1], "As": nT[2], "As_req": As_T if math.isfinite(As_T) else None, "As_min": rho * 100 * tc, "d": dT}
    rbL = {"bar": barL[0], "n": barL[1], "s": barL[2], "As": barL[1] * BARS[barL[0]][1], "As_req": As_L if math.isfinite(As_L) else None, "As_min": rho * Bc * tc, "d": dL}
    g["rebar"] = {"T": rbT, "L": rbL, "top": None}

    def flex(cid, name, clause, M, b, d, As, unit, more):
        a = As * fy / (0.85 * fc * b)
        phi = PHI_B * As * fy * max(d - a / 2, 1e-6) / 100 / K
        v, combo, det = M
        checks.append(_chk(cid, name, clause, v, phi, unit, {"d (cm)": d, "As (cm²)": As, "As req (cm²)": more, **det}, combo))
        checks.append(_chk(f"rho_max_{cid.split('_')[1]}", f"Max. steel ratio, {name[0].lower() + name[1:]}", "10.3.3", As / (b * d), 0.75 * rho_balanced(fc, fy), "ratio"))
    if "MT" in env:
        flex("flexure_T", "Bending across the strip, at the wall face", "15.4.2 / 10.2", env["MT"], 100.0, dT, rbT["As"], "kN·m/m", rbT["As_req"])
    if "ML" in env:
        flex("flexure_L", "Bending along the strip, bottom bars", "10.2", env["ML"], Bc, dL, rbL["As"], "kN·m", rbL["As_req"])
    if "Mtop" in env:
        As = as_required(env["Mtop"][0] * K * 100, Bc, dt_top, fc, fy)
        b = choose_bars(max(As, rho * Bc * tc), Bc, Bc - 2 * cover, opt, smax)
        g["rebar"]["top"] = {"bar": b[0], "n": b[1], "s": b[2], "As": b[1] * BARS[b[0]][1], "As_req": As if math.isfinite(As) else None, "d": dt_top}
        flex("flexure_top", "Bending along the strip, top bars over the openings", "10.2", env["Mtop"], Bc, dt_top, g["rebar"]["top"]["As"], "kN·m", g["rebar"]["top"]["As_req"])
    v = PHI_V * 0.53 * math.sqrt(fc)
    e = env.get("VT", (0.0, "", {}))
    checks.append(_chk("shear_T", "One-way shear across the strip, at d from the wall", "15.5.2 / 11.3.1.1", e[0], v * 100 * dT / K, "kN/m", {"d (cm)": dT, **e[2]}, e[1]))
    if "VL" in env:
        e = env["VL"]
        checks.append(_chk("shear_L", "One-way shear along the strip", "11.3.1.1", e[0], v * Bc * dL / K, "kN", {"d (cm)": dL, "b (cm)": Bc, **e[2]}, e[1]))
    if "vp" in env:
        e = env["vp"]
        checks.append(_chk("punching", "Two-way shear at a column on the strip", "11.12.2.1", e[2]["vu (ksc)"], e[2]["phi vc (ksc)"], "ksc",
                           {k: x for k, x in e[2].items() if k not in ("vu (ksc)", "phi vc (ksc)", "where")}, e[1], where=e[2]["where"]))
    if "vpile" in env:
        e = env["vpile"]
        checks.append(_chk("punching_pile", f"Two-way shear around a pile ({e[2]['kind']})", "11.12.2.1", e[2]["P"], e[2]["cap"], "kN", {"b0 (cm)": e[2]["b0"], "d (cm)": e[2]["d"]}, e[1]))
    checks.append(_chk("as_min_T", "Min. steel across the strip", "10.5.4 / 7.12.2", rbT["As_min"], rbT["As"], "cm²/m", {"rho_t": rho}))
    checks.append(_chk("as_min_L", "Min. steel along the strip", "10.5.4 / 7.12.2", rbL["As_min"], rbL["As"], "cm²", {"rho_t": rho}))
    checks.append(_chk("spacing_T", "Bar spacing across the strip", "10.5.4 / 7.6", rbT["s"], smax, "cm"))
    checks.append(_chk("spacing_L", "Bar spacing along the strip", "10.5.4 / 7.6", rbL["s"], smax, "cm"))
    # ---- anchorage of the bars across the strip beyond the wall face, less where more steel is there than needed (12.2.5, 12.5.3.4)
    use = min((rbT["As_req"] or rbT["As"]) / rbT["As"], 1.0)
    avail = a_side * 100 - cover
    lds, ldh = ld_straight(rbT["bar"], fc, fy), ld_hook(rbT["bar"], fc, fy)
    hook = hook or max(lds * use, 30.0) > avail
    need = max(ldh * use, 8 * BARS[rbT["bar"]][0], 15.0) if hook else max(lds * use, 30.0)
    rbT.update(hook=hook, ldh=ldh, ld=lds, avail=avail)
    checks.append(_chk("anchorage_T", "Anchorage of the bars beyond the wall face", "12.5" if hook else "12.2.2", need, avail, "cm",
                       {"ld straight (cm)": lds, "ldh hook (cm)": ldh, "As req / As": use, "hooked": hook}))
    dmin = 30.0 if kind == "piles" else 15.0
    checks.append(_chk("depth", "Depth above the bottom bars", "15.7", dmin, dL, "cm", {}))
    # ---- vertical bars of the walls into the footing
    types = [q for q in (ctx["walls"] or {}).get("groups", []) if any(set(m) & set(P.walls) for m in q["members"])]
    room = tc - cover - dbT - dbL
    names = {q["rebar"]["v"]["bar"] for q in types} | {q["rebar"]["ends"]["bar"] for q in types if q["rebar"].get("ends") and not q["rebar"]["ends"]["nominal"]}
    bar = max(names, key=lambda b: BARS[b][0]) if names else None
    if bar:
        nd = max(ld_hook(bar, fc, fy), ld_compression(bar, fc, fy))
        checks.append(_chk("dowel_ld", "Wall bars into the footing, 90° hook on the mat", "15.8.2 / 12.3 / 12.5", nd, room, "cm", {"bar": bar, "available (cm)": room}))
        g["rebar"]["wall"] = {"bar": bar, "need": nd, "avail": room, "types": [q["name"] for q in types], "v": types[0]["rebar"]["v"]["bar"], "s": types[0]["rebar"]["v"]["s"],
                              "layers": types[0]["rebar"]["layers"], "cover": types[0]["rebar"]["cover"] + BARS[types[0]["rebar"]["h"]["bar"]][0]}
    else:
        flags.append({"level": "warn", "where": "", "text": "the bars of the walls are not known (no wall design): their anchorage in the footing is not checked",
                      "text_th": "ไม่มีผลออกแบบผนัง จึงยังไม่ตรวจระยะฝังเหล็กผนังในฐานราก"})
    if piles:
        off = max(abs(q[3]) for q in piles)
        edge = B / 2 - off
        if edge < pin["size"] - 1e-9:
            flags.append({"level": "warn", "where": "", "text": f"pile centre to the edge {edge * 1000:.0f} mm is less than the pile size: make the footing wider",
                          "text_th": f"ระยะศูนย์กลางเข็มถึงขอบฐาน {edge * 1000:.0f} มม. น้อยกว่าขนาดเข็ม ควรขยายฐาน"})
        D = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1]) + 1e9 * np.eye(len(xy))
        if D.min() < 2.5 * pin["size"] - 1e-6:
            flags.append({"level": "warn", "where": "", "text": f"piles only {D.min() * 1000:.0f} mm apart, less than 2.5 x the pile size", "text_th":
                          f"เสาเข็มห่างกันเพียง {D.min() * 1000:.0f} มม. น้อยกว่า 2.5 เท่าของขนาดเข็ม"})
        g["piles"] = {"layout": [[q[0], q[1]] for q in piles], "size": pin["size"], "shape": pin["shape"], "rows": rows, "n": len(piles),
                      "loads": [round(float(v), 2) for v in max((q["P"] for q in U), key=lambda p: p.max())]}
    if kind == "spread" and any(q["pr"]["partial"] for q in U):
        w = min(U, key=lambda q: q["pr"]["contact"])
        flags.append({"level": "info", "where": "", "text": f"partial soil contact under factored loads ({w['pr']['contact'] * 100:.0f}% of the base, {w['cid']}): designed with the no-tension "
                      "pressure", "text_th": f"ฐานสัมผัสดินบางส่วนภายใต้น้ำหนักประลัย ({w['pr']['contact'] * 100:.0f}% ของพื้นที่ {w['cid']}) ออกแบบด้วยหน่วยแรงแบบไม่รับแรงดึง"})
    return g


def _per_m(As, opt, smax):
    from .slab_design import bars_per_m
    return bars_per_m(As if math.isfinite(As) else 1e6, opt, smax)


def _demands(P, q, A, L, B, t, tw, a, dT, dL, piles, rows, pin, kind, keep):
    """Factored bending and shear of one combination (kN, m): across the strip per metre, along it for the whole width."""
    cid, R, w = q["cid"], q["R"], q["w"]
    cols = [(c, i) for c in P.cols for i, n in enumerate(L["nodes"]) if n == c["node"] and c.get("cx")]
    if kind == "spread":
        net = max(q["pr"]["qmax"] - w, 0.0)
        keep("MT", net * a * a / 2, cid, **{"net pressure (kN/m²)": net, "side (m)": a})
        keep("VT", net * max(a - dT, 0.0), cid, **{"net pressure (kN/m²)": net})
    else:
        dp, pl = pin["size"], q["P"]
        for k, s in enumerate(P.segs):
            mine = [(i, p) for i, p in enumerate(piles) if p[2] == k]
            st = sorted({round(p[0] if s["axis"] == 0 else p[1], 4) for _, p in mine})
            for j, u in enumerate(st):
                left = (u - st[j - 1]) / 2 if j else B / 2 - (rows - 1) * pin["spacing"] / 2
                right = (st[j + 1] - u) / 2 if j < len(st) - 1 else B / 2 - (rows - 1) * pin["spacing"] / 2
                here = [(p[3], float(pl[i])) for i, p in mine if abs((p[0] if s["axis"] == 0 else p[1]) - u) < 1e-3]
                for sg in (1, -1):
                    side = [(sg * o - tw / 2, v) for o, v in here if sg * o - tw / 2 > -dp / 2]
                    if not side:
                        continue
                    b = min(left + right, dp + 2 * max(max(o for o, _ in side), 0.0))
                    M = sum(v * (o if o >= dp / 2 else max(o + dp / 2, 0.0) ** 2 / (2 * dp)) for o, v in side) / b - w * a * a / 2
                    V = sum(v * _frac(o - dT, dp) for o, v in side) / b - w * max(a - dT, 0.0)
                    keep("MT", M, cid, **{"pile loads (kN)": ", ".join(f"{v:.0f}" for _, v in side), "width per pile (m)": b})
                    keep("VT", V, cid, **{"width per pile (m)": b})
                tot = sum(v for _, v in here)
                span = max(u - st[j - 1] if j else 0.0, st[j + 1] - u if j < len(st) - 1 else 0.0)
                keep("ML", tot / max(left + right, 1e-6) * span ** 2 / 10, cid, **{"spacing of the piles (m)": span, "between piles": "w s²/10"})
                for lo, end in ((True, s["a"]), (False, s["b"])):                # piles beyond the end of the wall
                    if s["joined"][0 if lo else 1]:
                        continue
                    c = max((c_["cx" if s["axis"] == 0 else "cy"] for c_, _ in cols if P.seg_of(c_["x"], c_["y"])[0] is s and
                             abs((c_["x"] if s["axis"] == 0 else c_["y"]) - end) < 0.02), default=0.0) / 2
                    arm = (end - u if lo else u - end) - c
                    if arm > 0:
                        ov = s["e"][0 if lo else 1] - c
                        keep("ML", tot * arm - w * B * ov ** 2 / 2, cid, **{"end beyond the wall (m)": ov})
                        keep("VL", tot * _frac(arm - dL, dp) - w * B * max(ov - dL, 0.0), cid, at="d from the end of the wall")
        i = int(np.argmax(pl))                                                  # two-way shear around piles: the worst of load and place
        for i, p in enumerate(piles):
            s = P.segs[p[2]]
            u = p[0] if s["axis"] == 0 else p[1]
            de = min(u - (s["a"] - s["e"][0]) if not s["joined"][0] else 99.0, (s["b"] + s["e"][1]) - u if not s["joined"][1] else 99.0, 99.0)
            d = (dT + dL) / 2 * 100
            b0, als, kd = _pile_b0(p[3] * 100, (100 - max(de, 0.0)) * 100, B * 100, 20000.0, dp * 100, d)
            cap = PHI_V * _vc2(q["fc"], 1.0, als, b0, d) * b0 * d / K
            keep("vpile", float(pl[i]) / cap, cid, P=float(pl[i]), cap=cap, b0=b0, d=d, kind=kd)
    d = (dT + dL) / 2
    for s in P.segs:
        k = s["axis"]
        if kind == "spread":
            for lo in (0, 1):                                                 # free end of the strip beyond the wall or its column
                if s["joined"][lo]:
                    continue
                end = s["a"] if lo == 0 else s["b"]
                c = max((c_["cx" if k == 0 else "cy"] for c_, _ in cols if P.seg_of(c_["x"], c_["y"])[0] is s and abs((c_["x"] if k == 0 else c_["y"]) - end) < 0.02), default=0.0) / 2
                ov = s["e"][lo] - c
                net = max(q["pr"]["qmax"] - w, 0.0)
                keep("ML", net * B * ov ** 2 / 2, cid, **{"end beyond the wall (m)": ov})
                keep("VL", net * B * max(ov - dL, 0.0), cid, at="d from the end of the wall")
        for g0, g1 in s["gaps"]:                                                # openings: forces of the strip as a beam, and the span itself
            others = [o for o in P.segs if o is not s and o["axis"] == k and o["a"] < g0 and o["b"] > g1]
            solid = any(all(b <= g0 or a_ >= g1 for a_, b in o["gaps"]) for o in others)
            if kind == "spread":
                line = max(q["pr"]["qmax"] - w, 0.0) * B
            else:
                line = max((q["P"].sum() - w * A.A) / max(sum(x["b"] - x["a"] for x in P.segs), 1e-6), 0.0)
            span = g1 - g0
            keep("ML", line * span ** 2 / 8, cid, **{"opening (m)": span})
            keep("Mtop", line * span ** 2 / 8, cid, **{"opening (m)": span})
            keep("VL", line * max(span / 2 - dL, 0.0), cid, at="opening")
            if solid:
                continue                                                        # a wall without an opening beside it carries the difference
            pos = L["at"][:, k]
            for at in (g0, (g0 + g1) / 2, g1):
                on = pos < at - 1e-6 if at > g0 + 1e-9 else pos < at + 1e-6
                if kind == "spread":
                    F, M = A.beyond(q["pr"], k, at, w)
                else:
                    x = np.array([p[k] for p in piles])
                    lt = x < at
                    F = float(q["P"][lt].sum())
                    M = float(q["P"][lt] @ (at - x[lt]))
                    F0, M0 = A.beyond({"p": np.zeros(3)}, k, at, w)
                    F, M = F + F0, M + M0
                m = q["mx"] if k == 0 else q["my"]
                F -= float(R[on, 2].sum())
                M += float(m[on].sum()) - float(R[on, 2] @ (at - pos[on]))
                keep("ML" if M > 0 else "Mtop", abs(M), cid, **{"opening (m)": span})
                keep("VL", abs(F), cid, at="opening")
    for c, i in cols:                                                         # two-way shear at the columns: the wall enters from one or two sides
        s, u = P.seg_of(c["x"], c["y"])
        if s is None or c["cx"] is None:
            continue
        along, across = (c["cx"], c["cy"]) if s["axis"] == 0 else (c["cy"], c["cx"])
        if across + d >= B - 1e-6 or s["cross"] and min(abs(u - x) for x in s["cross"]) < 0.05:
            continue                                                          # the perimeter leaves the strip, or a corner of two walls: no punching there
        load = float(R[i, 2])
        if load <= 0:
            continue
        lo, hi = u - s["a"] < 0.02, s["b"] - u < 0.02
        if lo or hi:
            e = s["e"][0 if lo else 1]
            out = min(along / 2 + d / 2, e)
            front = across + d if along / 2 + d / 2 < e - 1e-6 else 0.0
            b0, ln, al = 2 * (out + along / 2) + front, out + along / 2, 30 if front else 20
        else:
            b0, ln, al = 2 * (along + d), along + d, 20
        if kind == "spread":
            pr = q["pr"]["p"]
            under = max(pr[0] + pr[1] * c["x"] + pr[2] * c["y"] - w, 0.0) * ln * (across + d)
        else:
            hx, hy = ((along + d) / 2, (across + d) / 2) if s["axis"] == 0 else ((across + d) / 2, (along + d) / 2)
            under = sum(float(v) * (1 - _frac(max(abs(p[0] - c["x"]) - hx, abs(p[1] - c["y"]) - hy), pin["size"])) for p, v in zip(piles, q["P"]))
        Vp = max(load - under, 0.0)
        bc = max(along, across) / min(along, across)
        cap = PHI_V * _vc2(q["fc"], bc, al, b0 * 100, d * 100)
        vu = Vp * K / (b0 * 100 * d * 100)
        keep("vp", vu / cap, cid, **{"vu (ksc)": vu, "phi vc (ksc)": cap, "Vu (kN)": Vp, "b0 (cm)": b0 * 100, "d (cm)": d * 100, "where": c["label"]})


def design_wall_footings(model: dict, options: dict | None = None, wall_options: dict | None = None, results: dict | None = None) -> dict:
    """Analysis + wall design (for the bars into the footing) + footing design, as the API uses it."""
    from .analysis import analyze
    from .wall_design import wall_design
    res = results or analyze(model)
    try:
        w = wall_design(model, wall_options, res)
    except (ValueError, KeyError):
        w = None
    return wall_footing_design(model, options, res, w)


__all__ = ["wall_footing_design", "design_wall_footings", "wall_plans", "wall_lines", "wall_footing_nodes", "on_wall_footings", "Area", "DEFAULTS"]
