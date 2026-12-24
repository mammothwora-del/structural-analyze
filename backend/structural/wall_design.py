"""Reinforced concrete wall design (EIT 1008-38 / ACI 318-95 strength design) from the shell FEM results.

A wall is designed storey by storey. Panels of one storey that stand side by side without a column between them are one
wall. The columns at the ends of a wall are members of their own, designed for their own forces (rc_design.py).

Demands, for every ultimate combination:
  * in the plane of the wall: axial force, shear and moment on every horizontal line of the mesh, from the nodal forces of
    the elements (``wall_cuts`` of the analysis: exact equilibrium);
  * across the wall: FEM bending moments, axial force and shear per metre, averaged over strips one metre wide.

Checks: in-plane axial force and bending by strain compatibility with all vertical bars (14.4, 10.2, 10.3); out-of-plane
bending with the axial force of the strip, magnified for slenderness (10.12) with k = 1.0 between floors; in-plane shear
(11.10); out-of-plane shear (11.3); horizontal bars for shear, net horizontal tension and bending; shear friction at the
construction joint under the wall (11.7); minimum steel, spacing, number of layers (14.3). The empirical formula 14.5 is
shown as a hand check only.

The clauses are written from ACI 318-95, on which EIT 1008-38 is based; the printed EIT text was not at hand to compare. Where
the two could differ the safer value is used: 14.3 allows less steel for bars of 60 000 psi (4220 ksc) and more, so SD40
(4000 ksc) gets the higher minimum ratios 0.0015 and 0.0025.

Not covered (reported): panels that span between supports (lintels over openings, deep beams), walls that are not vertical
rectangles, piers shorter than four times their thickness (columns), kLu/r > 100. The ductile details for earthquakes are in
ductile_wall.py. Not checked: bearing under single beams, openings that are not in the model, crack widths, soil or water pressure that is not
a load of the model.

Equations in kgf, cm, ksc like rc_design.py; results in kN and m (bar data in cm, cm2)."""
from __future__ import annotations

import copy
import math

import numpy as np

from .ductile_wall import PHI_VS, alpha_c, demands as special_demands, mark_boundaries, type_state
from .footing_design import _chk, ld_compression, ld_hook, ld_straight
from .rc_design import BARS, EPS_CU, ES, GRADES, KGF_PER_KN, KSC_PER_MPA, PHI_B, PHI_C, PHI_V, as_required, beta1
from .sections import MATERIALS
from .steel_design import design_combinations

K = KGF_PER_KN
TOL = 1e-3
DEFAULTS = {
    "grade": "SD40",
    "bars": ["DB10", "DB12", "DB16"],
    "cover": 0.02,                  # m, not exposed to earth or weather (7.7.1 c: 3/4 in)
    "s_min": 0.10, "s_max": 0.30,   # m, practice (code limit min(3t, 45 cm) applies too)
    "layers": "auto",               # auto: two layers from 20 cm (practice; the code asks for them above 25 cm, 14.3.4)
    "joint_mu": 0.6,                # 11.7.4.3: 0.6 joint not roughened, 1.0 roughened to 6 mm
    "strip": 1.0,                   # m, width over which FEM forces are averaged
}
SPACINGS = (30.0, 25.0, 20.0, 17.5, 15.0, 12.5, 10.0)
END_SETS = [(4, "DB16"), (6, "DB16"), (4, "DB20"), (6, "DB20"), (8, "DB20"), (6, "DB25"), (8, "DB25"), (10, "DB25"), (12, "DB25")]
END_STEP = 10.0                     # cm between the bar columns of an end zone
RHO_V, RHO_H = {True: 0.0012, False: 0.0015}, {True: 0.0020, False: 0.0025}     # 14.3.2, 14.3.3: fy >= 4220 ksc or not
FY60 = 4218.0


def _opts(model: dict, options: dict | None) -> dict:
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in ((model.get("wall_design") or {}) | (options or {})).items() if k in o and v not in (None, "")})
    if o["grade"] not in GRADES:
        raise ValueError(f"unknown rebar grade {o['grade']!r}")
    o["bars"] = sorted([b for b in o["bars"] if b in BARS], key=lambda b: BARS[b][0]) or ["DB10", "DB12", "DB16"]
    for k in ("cover", "s_min", "s_max", "joint_mu", "strip"):
        o[k] = float(o[k])
        if not o[k] > 0:
            raise ValueError(f"wall design: {k} must be > 0")
    if str(o["layers"]) not in ("auto", "1", "2"):
        raise ValueError("wall design: layers must be auto, 1 or 2")
    o["layers"] = o["layers"] if o["layers"] == "auto" else int(o["layers"])
    return o


# --------------------------------------------------------------------------------------------- section by strain compatibility
class Section:
    """phi Pn - phi Mn curve of a rectangle ``b`` x ``h`` (cm) with bars at depths ``x`` (areas ``As``), bending along h.

    Same assumptions and phi as rc_design.Interaction, for any number of bars at once."""

    def __init__(self, b, h, x, As, fc, fy):
        x, As = np.asarray(x, dtype=float), np.asarray(As, dtype=float)
        b1, Ag, Ast = beta1(fc), b * h, float(As.sum())
        c = np.concatenate([np.geomspace(1e-3, 0.02, 24)[:-1], np.linspace(0.02, 1.3, 260), np.geomspace(1.3, 60, 40)[1:]]) * h
        a = np.minimum(b1 * c, h)
        fs = np.clip(ES * EPS_CU * (c[:, None] - x) / c[:, None], -fy, fy)
        fs = fs - np.where(x < a[:, None], 0.85 * fc, 0.0)
        P = 0.85 * fc * a * b + fs @ As
        M = 0.85 * fc * a * b * (h / 2 - a / 2) + fs @ (As * (h / 2 - x))
        self.P0 = 0.85 * fc * (Ag - Ast) + fy * Ast
        self.Pmax = PHI_C * 0.80 * self.P0                                     # 10.3.5.2
        self.Pt = PHI_B * fy * Ast
        dt = float(x.max())
        cb = 6120 * dt / (6120 + fy)
        self.Pswitch = min(0.1 * fc * Ag, PHI_C * float(np.interp(cb, c, P)))
        phi = np.where(P <= 0, 0.9, np.where(PHI_C * P >= self.Pswitch, PHI_C, 0.9 / (1 + 0.2 * np.maximum(P, 0) / max(self.Pswitch, 1e-9))))
        p, m = np.concatenate([[-self.Pt], phi * P]), np.concatenate([[0.0], np.maximum(phi * M, 0.0)])
        keep = np.concatenate([[True], np.diff(np.maximum.accumulate(p)) > 1e-9])
        self.p, self.m, self.c = p[keep], m[keep], np.concatenate([[0.0], c])[keep]

    def moment(self, P):
        """phi Mn at the factored axial force P (compression positive); 0 outside the diagram."""
        P = np.asarray(P, dtype=float)
        return np.where((P > self.p[-1]) | (P < self.p[0]), 0.0, np.interp(P, self.p, self.m))

    def ratio(self, P, M):
        P, M = np.asarray(P, dtype=float), np.abs(np.asarray(M, dtype=float))
        cap = self.moment(P)
        rm = np.where(M <= 1e-9, 0.0, M / np.maximum(cap, 1e-9))
        ra = np.where(P >= 0, P / self.Pmax, -P / max(self.Pt, 1e-9))
        return np.minimum(np.maximum(rm, ra), 99.0)


# --------------------------------------------------------------------------------------------- geometry
def _union(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1] + TOL:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _covered(iv, s0, s1):
    """Length of [s0, s1] that the intervals cover."""
    return sum(max(min(b, s1) - max(a, s0), 0.0) for a, b in _union(iv))


def _is_column(e):
    return "column" in (e.get("type"), e.get("role"))


class Pier:
    """One wall of one storey: panels side by side in one plane."""

    def __init__(self, panels):
        p = panels[0]
        self.panels = panels
        self.ids = [q["id"] for q in panels]
        self.label = " + ".join(q["label"] for q in panels[:3]) + (f" + {len(panels) - 3} more" if len(panels) > 3 else "")
        self.ex, self.n, self.d = p["ex"], p["n"], p["d"]
        self.s0, self.s1 = min(q["s0"] for q in panels), max(q["s1"] for q in panels)
        self.z0, self.z1, self.t, self.mat, self.fc = p["z0"], p["z1"], p["t"], p["mat"], p["fc"]
        self.lw, self.H = self.s1 - self.s0, self.z1 - self.z0
        self.flags, self.reason = [], None

    def at(self, s, z):
        return self.ex * s + self.n * self.d + np.array([0.0, 0.0, z])


def wall_panels(model: dict, res: dict) -> tuple[list[dict], list[dict]]:
    """(panels with their line in plan, panels that cannot be designed with the reason)."""
    mats = {**MATERIALS, **model.get("materials", {})}
    default = next((k for k, v in mats.items() if v.get("kind") == "concrete" and k in (model.get("materials") or {})), "C30/37")
    axes = (res.get("mesh") or {}).get("wall_axes") or {}
    out, bad = [], []
    for w in model.get("walls") or []:
        lab = w.get("label") or w["id"]
        ax, mat = axes.get(w["id"]), mats.get(w.get("material") or default, {})
        fck = mat.get("fck") or mat.get("fc")
        if ax is None or not fck:
            bad.append({"id": w["id"], "label": lab, "reason": "not a vertical rectangle: only such walls are designed" if ax is None else
                        "the material of the wall is not concrete with a strength fc'"})
            continue
        ex, n, mid = (np.asarray(ax[k], dtype=float) for k in ("ex", "n", "mid"))
        s = float(mid @ ex)
        bs = w.get("base_support")
        out.append({"id": w["id"], "label": lab, "ex": ex, "n": n, "d": float(mid @ n), "s0": s - ax["L"] / 2, "s1": s + ax["L"] / 2, "z0": ax["z0"],
                    "z1": ax["z1"], "t": float(w.get("thickness", 0.2)), "mat": w.get("material") or default, "fc": float(fck) * KSC_PER_MPA,
                    "base": bool(bs) and str(bs) != "none"})
    return out, bad


def _plane(p):
    return tuple(np.round(p["ex"], 4)) + (round(p["d"], 3),)


def wall_piers(model: dict, res: dict) -> tuple[list[Pier], list[dict]]:
    """Walls to design, and the panels left out with the reason."""
    panels, bad = wall_panels(model, res)
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    lines = [(e, xyz[e["i"]], xyz[e["j"]]) for e in model["elements"] if e["i"] in xyz and e["j"] in xyz]
    cols = [(a, b) for e, a, b in lines if _is_column(e)]
    beams = [(a, b) for e, a, b in lines if e.get("type") == "beam" and abs(a[2] - b[2]) < TOL]

    def column_on(p, z0, z1):
        """A column along the vertical line through p between z0 and z1."""
        return any(np.hypot(*(a[:2] - p[:2])) < TOL and np.hypot(*(b[:2] - p[:2])) < TOL and min(max(a[2], b[2]), z1) - max(min(a[2], b[2]), z0) > TOL
                   for a, b in cols)
    piers, runs = [], {}
    for p in panels:
        runs.setdefault((*_plane(p), round(p["z0"], 3), round(p["z1"], 3), round(p["t"], 4), p["mat"]), []).append(p)
    for ps in runs.values():
        ps.sort(key=lambda p: p["s0"])
        cur = [ps[0]]
        for p in ps[1:]:
            q = cur[-1]
            edge = p["ex"] * p["s0"] + p["n"] * p["d"]
            if abs(p["s0"] - q["s1"]) < TOL and not column_on(edge, p["z0"], p["z1"]):
                cur.append(p)
            else:
                piers.append(Pier(cur))
                cur = [p]
        piers.append(Pier(cur))
    slabs = [np.array([xyz[c] for c in s["corners"]]) for s in model.get("slabs") or [] if all(c in xyz for c in s["corners"])]
    flat = [C for C in slabs if np.ptp(C[:, 2]) < TOL and len(C) == 4]

    def on_slab(C, p):
        c = C.mean(axis=0)
        for k in range(4):
            e = C[(k + 1) % 4] - C[k]
            nrm = np.array([-e[1], e[0]]) / max(float(np.hypot(*e[:2])), 1e-9)
            sg = 1.0 if (c - C[k])[:2] @ nrm > 0 else -1.0
            if (p - C[k])[:2] @ nrm * sg < -TOL:
                return False
        return True

    def braced(P, z):
        """A floor holds the wall at level z: a slab along at least half of it, or a beam that meets it from the side."""
        pts = [P.at(P.s0 + f * P.lw, z) for f in (0.1, 0.3, 0.5, 0.7, 0.9)]
        if sum(any(on_slab(C, p) for C in flat if abs(C[0, 2] - z) < TOL) for p in pts) >= 3:
            return True
        for a, b in beams:
            if abs(a[2] - z) > TOL or abs((b - a) @ P.n) < TOL:
                continue
            da, db = a @ P.n - P.d, b @ P.n - P.d
            if da * db <= TOL:
                s = float((a + (b - a) * da / (da - db)) @ P.ex) if abs(da - db) > 1e-9 else float(a @ P.ex)
                if P.s0 - TOL <= s <= P.s1 + TOL:
                    return True
        return False
    for P in piers:
        same = [q for q in panels if _plane(q) == _plane(P.panels[0]) and q["id"] not in P.ids]
        P.on_ground = all(q["base"] for q in P.panels)
        iv = [(q["s0"], q["s1"]) for q in P.panels if q["base"]]
        P.below = [q for q in same if abs(q["z1"] - P.z0) < TOL and min(q["s1"], P.s1) - max(q["s0"], P.s0) > TOL]
        P.above = [q for q in same if abs(q["z0"] - P.z1) < TOL and min(q["s1"], P.s1) - max(q["s0"], P.s0) > TOL]
        walls = [(q["s0"], q["s1"]) for q in P.below]
        onb = [tuple(sorted((float(a @ P.ex), float(b @ P.ex)))) for a, b in beams
               if abs(a[2] - P.z0) < TOL and abs(a @ P.n - P.d) < TOL and abs(b @ P.n - P.d) < TOL]
        P.sup = _covered(iv + walls + onb, P.s0, P.s1) / P.lw
        P.on_beam = _covered(iv + walls, P.s0, P.s1) / P.lw < 0.95 <= P.sup
        P.ends, P.cross = [], []
        for s in (P.s0, P.s1):
            e = P.at(s, 0.0)
            other = any(q["id"] not in P.ids and abs(e @ q["n"] - q["d"]) < TOL and q["s0"] - TOL <= e @ q["ex"] <= q["s1"] + TOL
                        and min(q["z1"], P.z1) - max(q["z0"], P.z0) > 0.5 * P.H for q in panels)
            P.ends.append("column" if column_on(e, P.z0, P.z1) else "wall" if other else "free")
            P.cross.append(max((Q.lw for Q in piers if Q is not P and abs(Q.n @ P.n) < 0.72 and abs(e @ Q.n - Q.d) < TOL and Q.s0 - TOL <= e @ Q.ex <= Q.s1 + TOL
                                and min(Q.z1, P.z1) - max(Q.z0, P.z0) > 0.9 * P.H), default=0.0))
        P.brace = {round(z, 3): braced(P, z) for z in (P.z0, P.z1)}
    by_plane: dict[tuple, list] = {}
    for P in piers:
        by_plane.setdefault(_plane(P.panels[0]), []).append(P)
    for P in piers:
        # unsupported height: up and down through the panels of the same wall to the next floor
        stack = by_plane[_plane(P.panels[0])]

        def nxt(Q, up):
            c = [R for R in stack if abs((R.z0 - Q.z1) if up else (R.z1 - Q.z0)) < TOL and min(R.s1, Q.s1) - max(R.s0, Q.s0) > 0.5 * min(R.lw, Q.lw)]
            return max(c, key=lambda R: min(R.s1, Q.s1) - max(R.s0, Q.s0), default=None)
        lo, hi, free = P, P, False
        while not (lo.brace[round(lo.z0, 3)] or lo.on_ground or lo.on_beam) and nxt(lo, False):
            lo = nxt(lo, False)
        while not hi.brace[round(hi.z1, 3)]:
            if not nxt(hi, True):
                free = True
                break
            hi = nxt(hi, True)
        P.lu, P.k, P.free_top, P.by_walls = hi.z1 - lo.z0, 2.0 if free else 1.0, free, False
        if P.lw < P.k * P.lu - TOL and min(P.cross) >= P.lu / 5:            # held at both ends by cross walls that are closer than the floors
            P.flags.append({"level": "info", "text": f"held by cross walls at both ends: the unsupported length is the distance between them, {P.lw:.2f} m, "
                            f"instead of k Lu = {P.k * P.lu:.2f} m between floors (14.5.3 counts the shorter of height and length)",
                            "text_th": f"มีผนังขวางยึดปลายทั้งสองด้าน ใช้ระยะระหว่างผนังขวาง {P.lw:.2f} ม. แทน k Lu = {P.k * P.lu:.2f} ม. ระหว่างพื้น (ข้อ 14.5.3 ใช้ค่าที่สั้นกว่าระหว่างความสูงและความยาว)"})
            P.lu, P.k, P.by_walls, free = P.lw, 1.0, True, False
        lo = hi = P
        while nxt(lo, False):
            lo = nxt(lo, False)
        while nxt(hi, True):
            hi = nxt(hi, True)
        P.hw, P.z_foot = hi.z1 - lo.z0, lo.z0
        if P.sup < 0.95:
            P.reason = ("the wall has no support under it (base support: none)" if P.sup < 0.05 and not (P.ends[0] != "free" or P.ends[1] != "free" or P.above)
                        else f"only {P.sup * 100:.0f}% of its lower edge stands on a wall, a beam or the ground: it spans like a lintel or deep beam, "
                             "design its bars as a (deep) beam")
        elif P.lw < 4 * P.t - TOL:
            P.reason = f"length {P.lw:.2f} m is less than 4 x its thickness: this is a column, draw it as one"
        elif P.k * P.lu / (0.3 * P.t) > 100:
            P.reason = (f"kLu/r = {P.k * P.lu / (0.3 * P.t):.0f} > 100 (k = {P.k:g}, Lu = {P.lu:.2f} m): a second-order analysis is required "
                        "(ACI 318-95 10.11.5), make the wall thicker" + (" or hold its top with a slab or beams" if free else ""))
        if P.on_beam:
            P.flags.append({"level": "info", "text": "the wall stands on a beam: it works together with that beam (arching). The forces follow the analysis; "
                            "check the beam and its bars at the columns by hand", "text_th":
                            "ผนังตั้งบนคาน ทำงานร่วมกับคานนั้น (arching) แรงเป็นไปตามผลวิเคราะห์ ควรตรวจคานและเหล็กคานที่หัวเสาด้วยมือ"})
        if free:
            P.flags.append({"level": "info", "text": f"the top of the wall is not held by a slab or a beam from the side: k = 2.0 over {P.lu:.2f} m",
                            "text_th": f"หัวผนังไม่มีพื้นหรือคานด้านข้างยึด: ใช้ k = 2.0 ความสูง {P.lu:.2f} ม."})
    return piers, bad


# --------------------------------------------------------------------------------------------- forces
def _avg_matrix(x, width):
    """(windows x points) weights: mean of a piecewise linear f(x) over windows of ``width`` centred at the points, kept inside."""
    lo, hi = x[0], x[-1]
    b = min(width, hi - lo)
    mid = np.unique(np.round(np.clip(x, lo + b / 2, hi - b / 2), 9))
    W = np.zeros((len(mid), len(x)))
    for r, m in enumerate(mid):
        a0, a1 = m - b / 2, m + b / 2
        for i in range(len(x) - 1):
            p, q = max(x[i], a0), min(x[i + 1], a1)
            if q - p <= 1e-12:
                continue
            h = x[i + 1] - x[i]
            t = ((p + q) / 2 - x[i]) / h
            W[r, i] += (q - p) * (1 - t) / b
            W[r, i + 1] += (q - p) * t / b
    return W, mid, b


def _pier_case(P, res, xyz, case):
    """Per case: section cuts of the whole wall and nodal resultants on its (length, height) grid, axes h (along), v (up)."""
    r = res["cases"].get(case) or {}
    cuts, F = None, None
    groups = res["mesh"]["groups"]
    for p in P.panels:
        q = (r.get("wall_cuts") or {}).get(p["id"])
        v = (r.get("panel_results") or {}).get(p["id"])
        if q is None or v is None:
            return None
        q = np.array(q, dtype=float)
        q[:, 4] += q[:, 1] * ((p["s0"] + p["s1"]) / 2 - (P.s0 + P.s1) / 2)
        cuts = q if cuts is None else np.column_stack([cuts[:, 0], cuts[:, 1:] + q[:, 1:]])
        g = groups[p["id"]]
        R, v = np.array(g["axes"], dtype=float), np.asarray(v, dtype=float)
        ch, sh, cv, sv = float(P.ex @ R[0]), float(P.ex @ R[1]), float(R[0][2]), float(R[1][2])
        tens = lambda a: (ch * ch * v[:, a] + sh * sh * v[:, a + 1] + 2 * ch * sh * v[:, a + 2],                 # noqa: E731
                          cv * cv * v[:, a] + sv * sv * v[:, a + 1] + 2 * cv * sv * v[:, a + 2],
                          ch * cv * v[:, a] + sh * sv * v[:, a + 1] + (ch * sv + sh * cv) * v[:, a + 2])
        vals = np.column_stack([*tens(0), *tens(3), ch * v[:, 6] + sh * v[:, 7], cv * v[:, 6] + sv * v[:, 7]])
        if p["id"] not in P.grid:
            X = np.array([xyz[n] for n in g["nodes"]])
            P.grid[p["id"]] = (np.searchsorted(P.S, X @ P.ex - P.s0 - 1e-4), np.searchsorted(P.Z, X[:, 2] - 1e-4))
        i, j = P.grid[p["id"]]
        if F is None:
            F, n = np.zeros((len(P.S), len(P.Z), 8)), np.zeros((len(P.S), len(P.Z)))
        np.add.at(F, (i, j), vals)
        np.add.at(n, (i, j), 1)
    return cuts, F / np.maximum(n, 1)[:, :, None]


def _demands(P, res, xyz, combos, dead, strip):
    """All demands of one wall: arrays over combinations. Forces kN, m."""
    pts = np.vstack([[xyz[n] for n in res["mesh"]["groups"][p["id"]]["nodes"]] for p in P.panels])
    P.S = np.unique(np.round(pts @ P.ex - P.s0, 4))
    P.Z = np.unique(np.round(pts[:, 2], 4))
    P.grid = {}
    cases = {c: _pier_case(P, res, xyz, c) for c in sorted({c for _, f in combos for c in f} & set(res["cases"]))}
    cases = {c: v for c, v in cases.items() if v is not None}
    if not cases:
        return None
    Wv, sc, bv = _avg_matrix(P.S, strip)
    Wh, zc, bh = _avg_matrix(P.Z, strip)
    out = {"combo": [], "cut": [], "beta_d": [], "Pdead": [], "v": [], "h": [], "qv": [], "qh": [], "avg": [], "line": None, "z": None, "sc": sc, "zc": zc}
    for cid, fac in combos:
        use = [(k, *cases[c], c in dead) for c, k in fac.items() if c in cases]
        if not use:
            continue
        cut = sum(k * q[:, 1:] for k, q, _, _ in use)
        out["z"] = use[0][1][:, 0]
        D = sum((k * q[:, 1] for k, q, _, d in use if d), np.zeros(len(cut)))
        D1 = sum((q[:, 1] for _, q, _, d in use if d), np.zeros(len(cut)))
        F = sum(k * f for k, _, f, _ in use)
        C0 = cut[0, 0]
        out["combo"].append(cid)
        out["cut"].append(cut)
        out["Pdead"].append(D1)                                           # unfactored: the permanent load
        out["beta_d"].append(min(max(D[0] / C0, 0.0), 1.0) if C0 > 1e-9 else 1.0)
        line = np.repeat(np.arange(len(P.Z)), 2)[1:-1]                    # mesh line of each cut: the two cuts at a line are one level
        avg = np.full(len(P.Z), np.inf)
        np.minimum.at(avg, line, cut[:, 0] / P.lw)
        # a strip in tension: the bars that carry it belong to the in-plane bending; here only the net tension of the whole wall
        pv = np.maximum(-(Wv @ F[:, :, 1]), np.minimum(avg, 0.0))
        out["line"] = line
        out["avg"].append(avg)
        out["v"].append(np.stack([pv, np.abs(Wv @ F[:, :, 4]) + Wv @ np.abs(F[:, :, 5])]))             # compression, moment (windows, z)
        out["h"].append(np.stack([F[:, :, 0] @ Wh.T, np.abs(F[:, :, 3] @ Wh.T) + np.abs(F[:, :, 5]) @ Wh.T]))             # tension, moment (s, windows)
        out["qv"].append(np.abs(Wv @ F[:, :, 7]))
        out["qh"].append(np.abs(F[:, :, 6] @ Wh.T))
    for k in ("cut", "beta_d", "Pdead", "v", "h", "qv", "qh", "avg"):
        out[k] = np.array(out[k])
    return out


def magnified(P, M, h, fc, Lu, k, beta_d, rho):
    """Out-of-plane moment of slender walls (kgf, cm; per strip 100 cm wide): 10.12 with Cm = 1.0, M2,min = P (1.5 + 0.03 h) and
    EI of walls with little steel (PCA Notes on ACI 318, walls: EI = Ec Ig (0.5 - e/h) / beta, between 0.1 and 0.4 Ec Ig / beta,
    beta = 0.9 + 0.5 beta_d^2 - 12 rho >= 1), never more than 0.4 Ec Ig / (1 + beta_d) (10-12).

    Returns (Mc, delta, EI / Ec Ig)."""
    P, M = np.asarray(P, dtype=float), np.asarray(M, dtype=float)
    comp = P > 1e-9
    M2 = np.where(comp, np.maximum(M, P * (1.5 + 0.03 * h)), M)
    e = np.where(comp, M2 / np.maximum(P, 1e-9), np.inf)
    beta = np.maximum(0.9 + 0.5 * np.asarray(beta_d) ** 2 - 12 * rho, 1.0)
    f = np.minimum(np.clip(0.5 - e / h, 0.1, 0.4) / beta, 0.4 / (1 + np.asarray(beta_d)))
    EI = f * 15100 * math.sqrt(fc) * 100 * h ** 3 / 12
    Pc = math.pi ** 2 * EI / (k * Lu) ** 2
    slender = k * Lu / (0.3 * h) > 22                                            # 34 - 12 M1/M2 with M1/M2 = 1
    q = P / (0.75 * Pc)
    d = np.where(comp & slender, np.where(q < 0.999, 1 / np.maximum(1 - q, 1e-3), 1e3), 1.0)
    return d * M2, d, f


def _hull(P, M, n=300):
    """Few (P, M) points that cover all of them: the largest M of each step of P, at both ends of the step."""
    if len(P) <= 2 * n:
        return P, M
    lo, hi = float(P.min()), float(P.max())
    if hi - lo < 1e-9:
        return np.array([lo, hi]), np.full(2, float(M.max()))
    k = np.minimum(((P - lo) / (hi - lo) * n).astype(int), n - 1)
    m, a, b = np.full(n, -np.inf), np.full(n, np.inf), np.full(n, -np.inf)
    np.maximum.at(m, k, M), np.minimum.at(a, k, P), np.maximum.at(b, k, P)
    ok = np.isfinite(m)
    return np.concatenate([a[ok], b[ok]]), np.concatenate([m[ok], m[ok]])


# --------------------------------------------------------------------------------------------- one type of wall
def _bar_columns(lw, nl, v, ends, cover, dh):
    """(x, area) of the vertical bars along the wall (cm): end zones at both ends, evenly spaced bars between them."""
    bar, s = v
    ab = BARS[bar][1] * nl
    xs, As = [], []
    x0 = cover + dh + BARS[ends[1] if ends else bar][0] / 2
    a, b = x0, lw - x0
    if ends:
        n, eb = ends
        nc = math.ceil(n / 2)
        for i in range(nc):
            area = BARS[eb][1] * (2 if 2 * (i + 1) <= n else 1)
            xs += [x0 + i * END_STEP, lw - x0 - i * END_STEP]
            As += [area, area]
        a, b = x0 + (nc - 1) * END_STEP, lw - x0 - (nc - 1) * END_STEP
        m = max(math.ceil((b - a) / s - 1e-9) - 1, 0)
        mids = [a + (b - a) * (i + 1) / (m + 1) for i in range(m)]
    else:
        m = max(math.ceil((b - a) / s - 1e-9), 1)
        mids = [a + (b - a) * i / m for i in range(m + 1)]
    return np.array(xs + mids), np.array(As + [ab] * len(mids)), len(mids)


def _bar_fits(opt, t, bar, nl) -> bool:
    """Cover on the outer bars of one layer in the middle; 2.5 cm between two layers."""
    db = BARS[bar][0]
    return t * 50 - 1.5 * db >= opt["cover"] * 100 - 1e-9 if nl == 1 else t * 100 - 2 * opt["cover"] * 100 - 4 * db >= 2.5 - 1e-9


def _layer_options(opt, t):
    """Numbers of layers to try; empty when the cover leaves no room for the thinnest bars."""
    if opt.get("two"):                                                              # special walls with a large shear (DPT 1301/1302-61 5.2.11.2.2)
        want = [2]
    elif opt["layers"] != "auto":
        want = [opt["layers"]]
    else:
        want = [2] if t >= 0.20 - 1e-9 else [1, 2] if t >= 0.15 - 1e-9 else [1]
        if t <= 0.25 + 1e-9 and not _bar_fits(opt, t, opt["bars"][0], 2):
            want = [1]
    return [n for n in want if _bar_fits(opt, t, opt["bars"][0], n)]


def _design_type(name, members, opt, fy):
    P0 = members[0][0]
    opt = {**opt, "bars": [b for b in opt["bars"] if all(_bar_fits(opt, P0.t, b, n) for n in _layer_options(opt, P0.t))]}
    t, lw, fc, H = P0.t * 100, P0.lw * 100, P0.fc, P0.H
    cover, Ag, r = opt["cover"] * 100, t * lw, math.sqrt(fc)
    high = fy >= FY60
    rho_v0, rho_h0 = RHO_V[high], RHO_H[high]
    smax = min(opt["s_max"] * 100, 3 * t, 45.0)
    d_in = 0.8 * lw                                                               # 11.10.4
    Vmax = PHI_V * 2.65 * r * t * d_in                                            # 11.10.3
    where = lambda m, z: f"{members[m][0].label}, z = {z:.2f} m"                  # noqa: E731

    # ---- demand arrays of all members (kgf, cm)
    cut = [np.concatenate([D["cut"].reshape(-1, 5) for _, D in members])]
    tag, base, Pd, bd_all = [], [], [], []
    for m, (_, D) in enumerate(members):
        nc, nz = D["cut"].shape[:2]
        tag += [(m, c, D["z"][z]) for c in range(nc) for z in range(nz)]
        base += [z == 0 for _ in range(nc) for z in range(nz)]
        Pd += list(D["Pdead"].reshape(-1))
    cut, base, Pd = cut[0] * np.array([K, K, K, K * 100, K * 100]), np.array(base), np.array(Pd) * K
    cid = lambda k: members[tag[k][0]][1]["combo"][tag[k][1]]                     # noqa: E731
    Cu, Vu, Vo, Mi = cut[:, 0], np.abs(cut[:, 1]), np.abs(cut[:, 2]), np.abs(cut[:, 3])
    sP, sM, sMc, sd, sE, stag, Mb = [], [], [], [], [], [], []
    for m, (P, D) in enumerate(members):
        pu, mu = D["v"][:, 0] * K, D["v"][:, 1] * K * 100
        bd = np.broadcast_to(D["beta_d"][:, None, None], pu.shape)
        mc, dl, f = magnified(pu, mu, t, fc, P.lu * 100, P.k, bd, rho_v0)
        sP.append(pu.ravel()), sM.append(mu.ravel()), sMc.append(mc.ravel()), sd.append(dl.ravel()), sE.append(f.ravel())
        # for the cuts: the largest strip moment of the level with the average axial force of the wall
        pa = D["cut"][:, :, 0] * K / P.lw
        Mb.append(magnified(pa, mu.max(axis=1)[:, D["line"]], t, fc, P.lu * 100, P.k, np.broadcast_to(D["beta_d"][:, None], pa.shape), rho_v0)[0].ravel())
        c, w, z = np.unravel_index(np.arange(pu.size), pu.shape)
        stag.append(np.column_stack([np.full(pu.size, m), c, w, z]))
    sP, sM, sMc, sd, sE, stag, Mb = (np.concatenate(v) for v in (sP, sM, sMc, sd, sE, stag, Mb))
    Pa = Cu / (lw / 100)
    zs = [np.array(P.Z) for P, _ in members]
    hN = np.concatenate([D["h"][:, 0].ravel() for _, D in members]) * K
    hM = np.concatenate([D["h"][:, 1].ravel() for _, D in members]) * K * 100
    htag = [(m, D["h"].shape) for m, (_, D) in enumerate(members)]

    def hwhere(k):
        for m, sh in htag:
            n = sh[0] * sh[2] * sh[3]
            if k < n:
                c, s, z = np.unravel_index(k, (sh[0], sh[2], sh[3]))
                return members[m][1]["combo"][c], where(m, members[m][1]["zc"][z])
            k -= n
    # ---- in-plane shear (11.10): concrete share and horizontal steel
    Vc = 0.53 * r * t * d_in * np.where(Cu >= 0, 1.0, np.maximum(1 + Cu / (35 * Ag), 0.0))        # 11.10.5, 11.3.2.3
    rho_s = np.maximum(Vu / PHI_V - Vc, 0.0) / (fy * d_in * t)
    need_shear = Vu > PHI_V * Vc / 2
    shear = bool(need_shear.any())                                               # 11.10.8: shear steel of 11.10.9 or 14.3
    if shear:
        rho_h0, smax_h, smax_v = max(rho_h0, 0.0025), min(smax, lw / 5), min(smax, lw / 3)
        rho_v0 = max(rho_v0, 0.0025)
    else:
        smax_h = smax_v = smax
    smax_h, smax_v = max(smax_h, 10.0), max(smax_v, 10.0)
    hl = min(min(P.hw / P.lw for P, _ in members), 2.5)
    rho_hs = max(float(rho_s.max()), 0.0025) if shear else 0.0
    rho_n = min(max(0.0025 + 0.5 * (2.5 - hl) * (rho_hs - 0.0025), 0.0025), max(rho_hs, 0.0025)) if shear else 0.0          # 11.10.9.4
    squat = False
    if opt.get("special"):                                                       # DPT 1301/1302-61 5.2.11: special walls, see ductile_wall.py
        q = max(P.hw / P.lw for P, _ in members)
        rho_s = np.maximum(rho_s, np.maximum(Vu / PHI_VS / Ag - alpha_c(q) * r, 0.0) / fy)
        if Vu.max() > 0.265 * Ag * r:
            rho_v0, rho_h0 = max(rho_v0, 0.0025), max(rho_h0, 0.0025)
        opt["two"], squat = bool(Vu.max() > 0.53 * Ag * r and _bar_fits(opt, P0.t, opt["bars"][0], 2)), q <= 2.0
    # ---- shear friction at the joint under the wall (11.7): permanent compression 0.9 D helps, net tension is taken off
    mu = opt["joint_mu"]
    Vj = np.hypot(Vu, Vo)[base]
    Pj = np.where(Cu[base] < 0, Cu[base], np.minimum(Cu[base], 0.9 * np.maximum(Pd[base], 0)))
    Aj = np.maximum((Vj / (PHI_V * mu) - Pj) / fy, 0.0)
    Vj_max = PHI_V * min(0.2 * fc, 56.0) * Ag

    def horizontal(nl):
        """Horizontal bars for shear + net tension + bending, two rounds for the depth."""
        dh = BARS[opt["bars"][-1]][0]                                             # start on the safe side
        for _ in range(3):
            d = t - cover - dh / 2 if nl == 2 else t / 2 - dh / 2 - 0.6              # one layer: beside the vertical bars in the middle
            Rn = hM / (PHI_B * 100 * d * d)
            disc = 1 - 2 * Rn / (0.85 * fc)
            Ab = np.where(disc > 0, 0.85 * fc / fy * (1 - np.sqrt(np.maximum(disc, 0))) * 100 * d, 1e6) * nl
            At = np.maximum(hN, 0) / (PHI_B * fy)
            As_sh = float(rho_s.max()) * 100 * t
            k = int(np.argmax(Ab + At))
            need = max(As_sh + float(Ab[k] + At[k]), rho_h0 * 100 * t)
            pick = _pick(opt, need / nl, smax_h)
            new = BARS[pick[0]][0]
            if abs(new - dh) < 1e-9:
                break
            dh = new
        return {"bar": pick[0], "s": pick[1], "As": BARS[pick[0]][1] * 100 / pick[1] * nl, "As_req": need, "As_shear": As_sh, "As_tension": float(At[k]),
                "As_bending": float(Ab[k]), "k": k, "d": d}
    # ---- vertical bars: the lightest set that passes
    hull = _hull(sP, sMc)
    free = any("free" in P.ends for P, _ in members)
    ends = [(2, "DB16")] if free else [None]
    nmax = int(lw / 4 / END_STEP + 1) * 2
    ends += [e for e in END_SETS if e[0] <= max(nmax, 4)]
    cands = []
    for nl in _layer_options(opt, P0.t):
        h = horizontal(nl)
        for bar in opt["bars"]:
            for s in SPACINGS:
                if s > smax_v + 1e-9 or s < opt["s_min"] * 100 - 1e-9:
                    continue
                As = BARS[bar][1] * 100 / s * nl
                if As < max(rho_v0, rho_n) * 100 * t - 1e-9 or (squat and As < h["As"] - 1e-9) or As > 0.01 * 100 * t:               # 14.3.6: <= 1 % without ties
                    continue
                for e in ends:
                    tot = As * lw / 100 + (2 * e[0] * BARS[e[1]][1] if e else 0)
                    cands.append((tot * (1.02 if e and e[0] > 2 else 1.0), nl, (bar, s), e, As, h))
    if not cands:                                                                # thin layers or a tight spacing rule: the heaviest set, marked by its checks
        nl = _layer_options(opt, P0.t)[-1]
        v = (opt["bars"][-1], max(opt["s_min"] * 100, 10.0))
        cands = [(0, nl, v, ends[-1], BARS[v[0]][1] * 100 / v[1] * nl, horizontal(nl))]
    cands.sort(key=lambda c: c[0])

    def sections(c):
        _, nl, v, e, As, h = c
        x, a, n = _bar_columns(lw, nl, v, e, cover, BARS[h["bar"]][0])
        S1 = Section(t, lw, x, a, fc, fy)
        dv = cover + BARS[h["bar"]][0] + BARS[v[0]][0] / 2
        ys = [dv, t - dv] if nl == 2 else [t / 2]
        S2 = Section(100.0, t, ys, [As / nl] * nl, fc, fy)
        return S1, S2, x, a, n, (t - dv if nl == 2 else t / 2)

    def biaxial(S1, S2):
        """Linear load contour, as for the columns: in-plane + out-of-plane moment at the axial force of the cut."""
        return np.minimum(Mi / np.maximum(S1.moment(Cu), 1e-6) + Mb / np.maximum(S2.moment(Pa), 1e-6), 99.0)

    def worst(sec):
        S1, S2, _x, a, *_ = sec
        q = max(float(np.max(S1.ratio(Cu, Mi))), float(np.max(biaxial(S1, S2))), float(np.max(S2.ratio(*hull))))
        return max(q, float(Aj.max()) / float(a.sum()) if len(Aj) else 0.0)
    best = None
    for c in cands:
        sec = sections(c)
        q = worst(sec)
        if best is None or q < best[0] + 1e-9:                                   # none passes: the strongest one is shown
            best = (q, c, sec)
        if q <= 1.0:
            best = (q, c, sec)
            break
    _, (_, nl, v, e, As, h), (S1, S2, x, areas, n_mid, d_out) = best
    # ---- all checks with the chosen bars
    checks = []
    q = S1.ratio(Cu, Mi)
    k = int(np.argmax(q))
    checks.append(_chk("pm_in", "In-plane bending with axial force", "14.4 / 10.2, 10.3", Mi[k] / K / 100, float(S1.moment(Cu[k])) / K / 100, "kN·m",
                       {"Pu (kN)": Cu[k] / K, "phi Pn max (kN)": S1.Pmax / K, "phi Tn (kN)": S1.Pt / K, "vertical bars (cm²)": float(areas.sum())}, cid(k),
                       ratio=float(q[k]), where=where(tag[k][0], tag[k][2])))
    q = biaxial(S1, S2)
    k = int(np.argmax(q))
    checks.append(_chk("pm_bi", "In-plane + out-of-plane bending (linear load contour)", "14.4 / 10.3", q[k], 1.0, "ratio",
                       {"Pu (kN)": Cu[k] / K, "Mu in-plane (kN·m)": Mi[k] / K / 100, "phi Mn in-plane (kN·m)": float(S1.moment(Cu[k])) / K / 100,
                        "Mc out-of-plane (kN·m/m)": Mb[k] / K / 100, "phi Mn out-of-plane (kN·m/m)": float(S2.moment(Pa[k])) / K / 100}, cid(k), ratio=float(q[k]),
                       where=where(tag[k][0], tag[k][2])))
    k = int(np.argmax(Cu))
    checks.append(_chk("axial", "Axial compression", "10.3.5.2", max(Cu[k], 0) / K, S1.Pmax / K, "kN", {"rho (%)": float(areas.sum()) / Ag * 100}, cid(k),
                       where=where(tag[k][0], tag[k][2])))
    q = S2.ratio(sP, sMc)
    k = int(np.argmax(q))
    S, (m, c, w, z) = S2, stag[k]
    D = members[m][1]
    checks.append(_chk("pm_out", "Out-of-plane bending with axial force, 1 m strip", "14.4 / 10.12", sMc[k] / K / 100, float(S.moment(sP[k])) / K / 100, "kN·m/m",
                       {"Pu (kN/m)": sP[k] / K, "Mu FEM (kN·m/m)": sM[k] / K / 100, "delta": float(sd[k]), "EI / EcIg": float(sE[k]), "beta_d": float(D["beta_d"][c]),
                        "phi Pn max (kN/m)": S.Pmax / K, "strip centre from the end (m)": float(D["sc"][w])}, D["combo"][c], ratio=float(q[k]),
                       where=where(m, zs[m][z])))
    P = max((p for p, _ in members), key=lambda p: p.k * p.lu)
    checks.append(_chk("slender", "Slenderness kLu/r", "10.11.5", P.k * P.lu / (0.3 * P.t), 100.0, "", {"k": P.k, "Lu (m)": P.lu, "r (cm)": 0.3 * t}, where=P.label))
    Av_s = max(h["As"] - h["As_tension"] - h["As_bending"], 0.0) / 100                                          # cm2 per cm left for the shear
    Vn = PHI_V * (Vc + Av_s * fy * d_in)
    q = np.minimum(Vu / np.maximum(np.minimum(Vn, Vmax), 1e-9), 99.0)
    k = int(np.argmax(q))
    checks.append(_chk("shear_in", "In-plane shear", "11.10", Vu[k] / K, min(Vn[k], Vmax) / K, "kN",
                       {"Vc (kN)": Vc[k] / K, "d = 0.8 lw (cm)": d_in, "phi Vn max (kN), 11.10.3": Vmax / K, "Nu (kN)": Cu[k] / K,
                        "horizontal steel for shear (cm²/m)": Av_s * 100}, cid(k), ratio=float(q[k]), where=where(tag[k][0], tag[k][2])))
    kc, kw = hwhere(h["k"])
    if h["As_shear"] + h["As_tension"] + h["As_bending"] > 0.02 * h["As"]:
        checks.append(_chk("h_steel", "Horizontal bars: shear + net tension + bending", "11.10.9.1 / 10.2", h["As_shear"] + h["As_tension"] + h["As_bending"], h["As"], "cm²/m",
                           {"for shear (cm²/m)": h["As_shear"], "for net tension (cm²/m)": h["As_tension"], "for bending (cm²/m)": h["As_bending"]}, kc, where=kw))
    best_q = None
    for m, (P, D) in enumerate(members):
        for key, tens in (("qv", D["avg"][:, None, :]), ("qh", -D["h"][:, 0])):
            fac = np.where(tens >= 0, 1.0, np.maximum(1 + tens * K / (35 * 100 * t), 0.05))
            q = D[key] * K / (PHI_V * 0.53 * r * 100 * d_out * fac)
            i = np.unravel_index(int(np.argmax(q)), q.shape)
            if best_q is None or q[i] > best_q[0]:
                best_q = (float(q[i]), float(D[key][i]), D["combo"][i[0]], where(m, zs[m][i[2]] if key == "qv" else D["zc"][i[2]]), key)
    checks.append(_chk("shear_out", "Out-of-plane shear, 1 m strip", "11.10.1 / 11.3.1.1", best_q[1], best_q[1] / max(best_q[0], 1e-12) if best_q[0] > 0 else PHI_V * 0.53 * r * 100 * d_out / K,
                       "kN/m", {"d (cm)": d_out}, best_q[2], ratio=best_q[0], where=best_q[3]))
    if len(Aj):
        kb = np.where(base)[0]
        i = int(np.argmax(np.maximum(Aj / areas.sum(), Vj / Vj_max)))
        phiVf = min(PHI_V * mu * max(float(areas.sum()) * fy + Pj[i], 0.0), Vj_max)
        checks.append(_chk("joint", "Shear friction at the joint under the wall", "11.7.4", Vj[i] / K, phiVf / K, "kN",
                           {"mu": mu, "Avf (cm²)": float(areas.sum()), "Avf req (cm²)": float(Aj[i]), "permanent compression 0.9 D (kN)": float(Pj[i]) / K}, cid(kb[i]),
                           ratio=min(float(Vj[i] / max(phiVf, 1e-9)), 99.0), where=where(tag[kb[i]][0], tag[kb[i]][2])))
    rv = max(rho_v0, rho_n)
    checks.append(_chk("rho_v", "Min. vertical steel", "14.3.2" + (" / 11.10.9.4" if shear else ""), rv * 100 * t, As, "cm²/m", {"rho min": rv, "rho": As / (100 * t)}))
    checks.append(_chk("rho_h", "Min. horizontal steel", "14.3.3" + (" / 11.10.9.2" if shear else ""), rho_h0 * 100 * t, h["As"], "cm²/m",
                       {"rho min": rho_h0, "rho": h["As"] / (100 * t)}))
    checks.append(_chk("spacing_v", "Spacing of the vertical bars", "14.3.5" + (" / 11.10.9.5" if shear else ""), v[1], smax_v, "cm"))
    checks.append(_chk("spacing_h", "Spacing of the horizontal bars", "14.3.5" + (" / 11.10.9.3" if shear else ""), h["s"], smax_h, "cm"))
    if P0.t > 0.25 + 1e-9 and nl == 1:
        checks.append(_chk("layers", "Two layers of bars in walls thicker than 25 cm", "14.3.4", 2, 1, ""))
    # strength first: the spacing and minimum steel of a wall are at their limits as a rule, and say nothing about its reserve
    rule = {"rho_v", "rho_h", "spacing_v", "spacing_h"}
    checks.sort(key=lambda c_: (c_["ratio"] <= 1 + 1e-9, c_["id"] in rule, -c_["ratio"]))
    status = "ok" if checks[0]["ratio"] <= 1 + 1e-9 else "fail"
    flags = []
    seen = set()
    for P, _ in members:
        for f_ in P.flags:
            if f_["text"] not in seen:
                seen.add(f_["text"])
                flags.append({**f_, "where": P.label})
    # empirical formula, shown for comparison only
    P = max((p for p, _ in members), key=lambda p: p.lu)
    Pnw = 0.55 * PHI_C * fc * 100 * t * max(1 - (P.k * P.lu * 100 / (32 * t)) ** 2, 0.0)
    kmax = int(np.argmax(sP))
    hand = {"formula": "0.55 φ fc' Ag [1 - (k lc / 32 h)²]", "clause": "14.5.2", "phiPnw": Pnw / K, "Pu": max(float(sP[kmax]), 0.0) / K, "k": P.k, "lc": P.lu,
            "e": float(sM[kmax] / max(sP[kmax], 1e-9)) if sP[kmax] > 0 else None, "applies": bool(sP[kmax] > 0 and sM[kmax] / sP[kmax] <= t / 6)}
    eb = None
    if e:
        db = BARS[e[1]][0]
        s_t = math.floor(min(16 * db, 48 * BARS["RB9"][0], t) / 2.5) * 2.5
        eb = {"n": e[0], "bar": e[1], "cols": math.ceil(e[0] / 2), "step": END_STEP, "As": e[0] * BARS[e[1]][1], "nominal": e[0] == 2 and free,
              "tie": {"bar": "RB9", "s": s_t} if e[0] >= 4 else None}
    rebar = {"layers": nl, "v": {"bar": v[0], "s": v[1], "As": As, "n": n_mid, "As_min": rv * 100 * t}, "h": {k_: h[k_] for k_ in ("bar", "s", "As", "As_req")}, "ends": eb,
             "As_total": float(areas.sum()), "cover": cover, "d_out": d_out,
             "length": {b: {"lap": max(1.3 * ld_straight(b, fc, fy), 30.0), "ld": ld_straight(b, fc, fy), "ldh": ld_hook(b, fc, fy), "ldc": ld_compression(b, fc, fy)}
                        for b in sorted({v[0], h["bar"], *([e[1]] if e else [])}, key=lambda b: BARS[b][0])}}
    k = int(np.argmax(S1.ratio(Cu, Mi)))
    if any("wall" in P.ends for P, _ in members):
        flags.append({"level": "info", "where": P0.label, "text": "walls that meet at a corner or a T: each is designed for its own share of the forces, their "
                      "horizontal bars are hooked into each other and the corner gets one vertical bar per face more", "text_th":
                      "ผนังที่ชนกันเป็นมุมหรือตัว T: ออกแบบแต่ละแผ่นตามแรงของตัวเอง ให้งอเหล็กนอนเข้าหากันและเสริมเหล็กยืนที่มุม"})
    g = {"name": name, "lw": P0.lw, "H": P0.H, "t": P0.t, "fc": fc, "fy": fy, "grade": opt["grade"], "material": P0.mat, "ends": list(P0.ends), "lu": P0.lu, "k": P0.k,
         "members": [P.ids for P, _ in members], "labels": [P.label for P, _ in members], "levels": sorted({(round(P.z0, 3), round(P.z1, 3)) for P, _ in members}),
         "n": len(members), "on_ground": any(P.on_ground for P, _ in members), "status": status, "util": checks[0]["ratio"], "governing": checks[0], "checks": checks, "flags": flags,
         "rebar": rebar, "hand": hand, "shear_steel": shear,
         "demands": {"C": [float(Cu.min()) / K, float(Cu.max()) / K], "V": float(Vu.max()) / K, "M": float(Mi.max()) / K / 100, "Vo": float(Vo.max()) / K,
                     "governing_PM": {"P": float(Cu[k]) / K, "M": float(Mi[k]) / K / 100, "combo": cid(k)}},
         "curve": {"P": [round(float(p) / K, 1) for p in S1.p[::6]], "M": [round(float(m_) / K / 100, 1) for m_ in S1.m[::6]], "Pmax": S1.Pmax / K}}
    from .wall_draw import wall_figures
    g["figures"] = wall_figures(g)
    return g


def _pick(opt, As_layer, smax):
    """(bar, spacing) of one layer with the least steel >= As_layer (cm2/m); the wider spacing when two are equal."""
    best = None
    for b in opt["bars"]:
        for s in SPACINGS:
            if s > smax + 1e-9 or s < opt["s_min"] * 100 - 1e-9:
                continue
            a = BARS[b][1] * 100 / s
            if a >= As_layer - 1e-9 and (best is None or (a, -s) < best[0]):
                best = ((a, -s), b, s)
    return best[1:] if best else (opt["bars"][-1], max(min(opt["s_min"] * 100, smax), 5.0))


# --------------------------------------------------------------------------------------------- main
def wall_design(model: dict, options: dict | None = None, results: dict | None = None) -> dict:
    from .analysis import analyze
    opt = _opts(model, options)
    res = results or analyze(model)
    combos, cnotes = design_combinations(model)
    fy = GRADES[opt["grade"]]
    dead = {c["id"] for c in model.get("load_cases", []) if c.get("type") in ("dead", "sdl")}
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    for k_, v in ((res.get("mesh") or {}).get("nodes") or {}).items():
        xyz[k_] = np.asarray(v, dtype=float)
    from .ductile import levels
    special = levels(model)["wall"] == "special"
    quake = {c["id"] for c in model.get("load_cases", []) if c.get("type") == "seismic"}
    piers, bad = wall_piers(model, res)
    groups, items = {}, []
    ready = []
    for P in piers:
        it = {"ids": P.ids, "label": P.label, "lw": P.lw, "H": P.H, "t": P.t, "z0": P.z0, "z1": P.z1, "type": None}
        items.append(it)
        if not P.reason:
            D = _demands(P, res, xyz, combos, dead, opt["strip"])
            if D is None or not len(D["combo"]):
                P.reason = "no results of the analysis for this wall"
            elif not _layer_options(opt, P.t):
                P.reason = (f"clear cover {opt['cover'] * 100:.1f} cm leaves no room for {'two layers' if opt['layers'] == 2 else 'one layer'} of {opt['bars'][0]} "
                            f"in a wall of {P.t * 100:.0f} cm")
        if P.reason:
            bad += [{"id": i, "label": p["label"], "reason": P.reason} for i, p in zip(P.ids, P.panels)]
            it["reason"] = P.reason
            continue
        if special:
            P.sp = special_demands(P, D, res, model, combos, quake)
        ready.append((P, D, it))
    if special:
        mark_boundaries([P for P, *_ in ready])
    for P, D, it in ready:
        key = (round(P.lw, 3), round(P.lu, 3), P.k, round(P.t, 4), round(P.fc, 1), "free" in P.ends, *((P.sp["need"], tuple(P.ends)) if special else ()))
        groups.setdefault(key, []).append((P, D, it))
    out = []
    for i, (_, ms) in enumerate(sorted(groups.items(), key=lambda kv: (-kv[0][3], -kv[0][0], kv[0][1:]))):
        g = _design_type(f"WL{i + 1}", [(P, D) for P, D, _ in ms], {**opt, "special": special}, fy)
        if special:
            g["special"] = type_state([(P, D) for P, D, _ in ms], g)
        out.append(g)
        for *_, it in ms:
            it["type"] = g["name"]
    counts = {"ok": 0, "fail": 0, "not_covered": 0}
    for g in out:
        counts[g["status"]] += 1
    utils = [g["util"] for g in out]
    notes = list(cnotes) + [
        "In-plane forces: axial force, shear and moment on every horizontal line of the wall mesh, from the nodal forces of the shell elements (exact "
        "equilibrium). Columns at the ends of a wall are designed on their own for their own forces.",
        f"Out-of-plane forces: FEM moments (with |Mxy| added, Wood-Armer), axial force and shear per metre, averaged over strips {opt['strip']:g} m wide.",
        "Slenderness across the wall: height between floors, k = 1.0 (2.0 when the top is free), or the distance between cross walls at both ends where that is "
        "shorter (ASSUMED, after 14.5.3; EN 1992-1-1 12.6.5.1 allows about half of it), Cm = 1.0, eccentricity at least 1.5 cm + 0.03 h, "
        "EI = Ec Ig (0.5 - e/h) / beta between 0.1 and 0.4 Ec Ig / beta (PCA Notes on ACI 318, walls), at most 0.4 Ec Ig / (1 + beta_d).",
        f"Bars {opt['grade']} (fy = {fy:.0f} ksc), clear cover {opt['cover'] * 100:.1f} cm (walls against soil or weather need 4 to 5 cm, 7.7.1: change it). "
        f"Horizontal bars outside. Sizes {', '.join(opt['bars'])}, spacing {opt['s_min'] * 100:.0f} to {opt['s_max'] * 100:.0f} cm.",
        (f"Minimum steel {RHO_V[fy >= FY60]} vertical and {RHO_H[fy >= FY60]} horizontal (14.3): " + ("bars of 60 000 psi and more up to DB16." if fy >= FY60 else
         f"the lower values 0.0012 and 0.0020 of the code are for bars of 60 000 psi (4220 ksc) and more, and {opt['grade']} is below that.")),
        "Two layers of bars from 20 cm of thickness (practice); the code asks for them above 25 cm (14.3.4)." if opt["layers"] == "auto" else f"Layers of bars: {opt['layers']} (INPUT).",
        "Ends of a wall without a column or a cross wall, also beside an opening: at least 2-DB16 (14.3.7). End bars in groups of four and more are tied like a column.",
        f"Joint under every wall: shear friction with mu = {opt['joint_mu']:g} " + ("(joint not roughened, 11.7.4.3)" if opt["joint_mu"] < 0.99 else "(joint roughened to 6 mm, INPUT)") +
        " and the permanent compression 0.9 D.",
        "The empirical formula 14.5.2 is shown as a hand check only.",
        "Clauses are those of ACI 318-95, on which EIT 1008-38 is based. The printed EIT text was not compared clause by clause.",
        "Not designed: ductile detailing for earthquakes (boundary elements), lintels and deep beams, bearing under single beams, openings that are not in the model, "
        "crack widths.",
    ]
    sm = model.get("seismic") or {}
    if special:
        notes[-1] = "Not designed: lintels, coupling beams and deep beams, bearing under single beams, openings that are not in the model, crack widths."
        notes.insert(1, "Earthquake: special (ductile) walls of DPT 1301/1302-61 5.2.11. The bars of this page follow its rules for the web of the wall: steel ratios, layers and the shear "
                        "strength (5.2-18) with phi = 0.60. The boundary elements are on the page for seismic details.")
    elif quake or sm:
        notes.insert(1, "Earthquake: the walls carry the seismic forces of the load combinations with ordinary details. For special (ductile) walls of DPT 1301/1302-61 choose "
                        "a system with special walls in the seismic loads, or the level of the walls on the page for seismic details.")
    return {"code": "EIT1008", "code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "options": opt, "special": special, "groups": out, "walls": items, "not_covered": bad,
            "summary": {**counts, "n": len(out), "n_walls": len(items), "n_not_covered": len(bad), "max_util": max(utils) if utils else None}, "notes": notes}


__all__ = ["wall_design", "wall_piers", "wall_panels", "Section", "magnified", "DEFAULTS"]
