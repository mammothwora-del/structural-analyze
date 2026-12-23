"""Reinforced concrete slab design (EIT 1008-38 / ACI 318-95 strength design) from the shell FEM moments.

Design moments (the user's choice, 2026-12-21): the FEM bending moments of each slab panel, combined for every ultimate
combination, turned into reinforcement moments by Wood-Armer (bottom Mx + |Mxy|, top Mx - |Mxy|) and averaged over the
middle strip (central half of the panel width, as in the coefficient method). Positive moments: the largest strip
average anywhere in the span; negative moments: the most negative strip average at the faces of the supporting beams.
The same bars are used across the full panel width (the coefficient method allows 2/3 in the edge strips: not used).

Hand check shown alongside (not used for design): the moment coefficient method of EIT / ACI 318-63 Method 2,
M = C w S^2, for panels supported on four edges, and w L^2 / 2 for cantilevers.

Checks per panel type: flexure in both directions top and bottom, minimum steel (7.12 / 13.4.1), bar spacing (2t for
two-way slabs, 13.4.2; 3t one-way, 7.6.5; 45 cm), one-way shear (11.3), minimum thickness (two-way: perimeter / 180 of
the Method 2 practice; one-way and cantilevers: ACI 9.5.2.1 table with the fy factor).

Not covered (reported): sloping slabs (stairs: see the stair design), non-rectangular panels, slabs without FEM results
(slab analysis = tributary: then the coefficient moments are used and labelled), openings, deflection by calculation,
punching at columns (flat plates), crack control.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .footing_design import _chk
from .rc_design import BARS, GRADES, KGF_PER_KN, KSC_PER_MPA, PHI_B, PHI_V, as_required, rho_balanced
from .sections import MATERIALS
from .steel_design import design_combinations

RHO_TEMP = {"SR24": 0.0025, "SD30": 0.0020, "SD40": 0.0018, "SD50": 0.0018}
DEFAULTS = {
    "grade": "SD40",
    "bars": ["DB10", "DB12", "DB16"],
    "cover": 0.02,                  # m clear cover, slabs not exposed to weather or earth (ACI 7.7.1 c, 20 mm practice)
    "s_min": 0.10, "s_max": 0.30,   # m practice limits (code limits 2t / 3t / 45 cm apply too)
    "top_ext": 0.30,                # top bars beyond the support face, x clear span (ACI Fig. 13.4.8 value, practice)
    "strip": 0.5,                   # middle strip width / panel width
    "moments": "fem",               # "fem": FEM strip moments (the user's choice); "max": larger of FEM and coefficients
}
SKIP_ROLES = ("stair", "landing")

# EIT / ACI 318-63 Method 2 moment coefficients, columns m = S/L = 1.0, 0.9, 0.8, 0.7, 0.6, 0.5 and less; last = long span
M_COLS = (1.0, 0.9, 0.8, 0.7, 0.6, 0.5)
COEF = {
    1: {"neg_cont": (0.033, 0.040, 0.048, 0.055, 0.063, 0.083, 0.033), "neg_disc": None,
        "pos": (0.025, 0.030, 0.036, 0.041, 0.047, 0.062, 0.025)},
    2: {"neg_cont": (0.041, 0.048, 0.055, 0.062, 0.069, 0.085, 0.041), "neg_disc": (0.021, 0.024, 0.027, 0.031, 0.035, 0.042, 0.021),
        "pos": (0.031, 0.036, 0.041, 0.047, 0.052, 0.064, 0.031)},
    3: {"neg_cont": (0.049, 0.057, 0.064, 0.071, 0.078, 0.090, 0.049), "neg_disc": (0.025, 0.028, 0.032, 0.036, 0.039, 0.045, 0.025),
        "pos": (0.037, 0.043, 0.048, 0.054, 0.059, 0.068, 0.037)},
    4: {"neg_cont": (0.058, 0.066, 0.074, 0.082, 0.090, 0.098, 0.058), "neg_disc": (0.029, 0.033, 0.037, 0.041, 0.045, 0.049, 0.029),
        "pos": (0.044, 0.050, 0.056, 0.062, 0.068, 0.074, 0.044)},
    5: {"neg_cont": None, "neg_disc": (0.033, 0.038, 0.043, 0.047, 0.053, 0.055, 0.033),
        "pos": (0.050, 0.057, 0.064, 0.072, 0.080, 0.083, 0.050)},
}
CASE_TEXT = {1: "interior panel", 2: "one edge discontinuous", 3: "two edges discontinuous", 4: "three edges discontinuous",
             5: "four edges discontinuous"}


def coef(case: int, kind: str, m: float, long: bool = False) -> float | None:
    """Method 2 coefficient, linear between the m columns; m <= 0.5 uses the 0.5 column."""
    row = COEF[case][kind]
    if row is None:
        return None
    if long:
        return row[6]
    m = min(max(m, 0.5), 1.0)
    return float(np.interp(m, M_COLS[::-1], row[5::-1]))


def _opts(model, options):
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in ((model.get("slab_design") or {}) | (options or {})).items() if k in o})
    if o["grade"] not in GRADES:
        raise ValueError(f"unknown rebar grade {o['grade']!r}")
    o["bars"] = sorted([b for b in o["bars"] if b in BARS], key=lambda b: BARS[b][0]) or ["DB10", "DB12"]
    for k in ("cover", "s_min", "s_max", "top_ext", "strip"):
        o[k] = float(o[k])
        if not o[k] > 0:
            raise ValueError(f"slab design: {k} must be > 0")
    if o["moments"] not in ("fem", "max"):
        raise ValueError("slab design: moments must be 'fem' or 'max'")
    if o["strip"] > 1:
        raise ValueError("slab design: strip must be <= 1 (fraction of the panel width)")
    return o


# --------------------------------------------------------------------------------------------- geometry
class Panel:
    def __init__(self, slab, xyz):
        self.s = slab
        C = np.array([xyz[n] for n in slab["corners"]], dtype=float)
        self.C = C
        self.ok, self.reason = True, ""
        if len(C) != 4:
            self.ok, self.reason = False, "not a 4-corner panel"
            return
        if np.ptp(C[:, 2]) > 1e-3:
            self.ok, self.reason = False, "sloping slab (stairs and ramps: see the stair design)"
            return
        e1, e2 = C[1] - C[0], C[3] - C[0]
        self.a, self.b = float(np.linalg.norm(e1)), float(np.linalg.norm(e2))
        self.e1, self.e2 = e1 / self.a, e2 / self.b
        if abs(self.e1 @ self.e2) > 1e-3 or np.linalg.norm(C[0] + e1 + e2 - C[2]) > 1e-3:
            self.ok, self.reason = False, "not a rectangular panel"
            return
        self.o = C[0]

    def uv(self, p):
        d = np.asarray(p, dtype=float) - self.o
        return float(d @ self.e1), float(d @ self.e2)

    def edges(self):
        """Edges as (name, p0, p1, axis normal to the edge (0: u, 1: v), position along that axis)."""
        C = self.C
        return [("v=0", C[0], C[1], 1, 0.0), ("u=a", C[1], C[2], 0, self.a), ("v=b", C[2], C[3], 1, self.b),
                ("u=0", C[3], C[0], 0, 0.0)]


def _on_segment(p, a, b, tol=1e-3):
    ab = b - a
    L = np.linalg.norm(ab)
    t = float((p - a) @ ab / L ** 2)
    return np.linalg.norm(a + t * ab - p) < tol, t


def _overlap(p0, p1, q0, q1, tol=1e-3):
    """Length of the collinear overlap of segment q on segment p (0 if not collinear)."""
    on0, t0 = _on_segment(q0, p0, p1, tol)
    on1, t1 = _on_segment(q1, p0, p1, tol)
    if not (on0 and on1):
        return 0.0
    lo, hi = max(min(t0, t1), 0.0), min(max(t0, t1), 1.0)
    return max(hi - lo, 0.0) * float(np.linalg.norm(p1 - p0))


def _edge_info(P, model, xyz, panels):
    """Per edge: supported (beam / wall below), beam width, continuous (another slab on the other side)."""
    out = []
    secs = model["sections"]
    for name, p0, p1, ax, pos in P.edges():
        L = float(np.linalg.norm(p1 - p0))
        cover, bw, bh = 0.0, 0.0, 0.0
        for e in model["elements"]:
            if e.get("type", "beam") != "beam":            # columns, braces, trusses do not carry a slab edge
                continue
            ov = _overlap(p0, p1, xyz[e["i"]], xyz[e["j"]])
            if ov > 1e-6:
                cover += ov
                bw = max(bw, float(secs.get(e["section"], {}).get("b") or 0.0))
                bh = max(bh, float(secs.get(e["section"], {}).get("h") or 0.0))
        for w in model.get("walls", []):
            W = [np.asarray(xyz[n], dtype=float) for n in w.get("corners", [])]
            for k in range(len(W)):
                ov = _overlap(p0, p1, W[k], W[(k + 1) % len(W)])
                if ov > 1e-6:
                    cover += ov
                    bw = max(bw, float(w.get("thickness") or 0.0))
        cont = None
        for Q in panels:
            if Q is P or not Q.ok:
                continue
            for _n, q0, q1, *_r in Q.edges():
                if _overlap(p0, p1, q0, q1) > 0.5 * L:
                    cont = Q.s["id"]
        out.append({"edge": name, "axis": ax, "pos": pos, "L": L, "supported": cover >= 0.95 * L, "bw": bw, "bh": bh,
                    "continuous": cont})
    return out


# --------------------------------------------------------------------------------------------- FEM strip moments
def _strip_avg(vs, vals, lo, hi):
    order = np.argsort(vs)
    xs = np.linspace(lo, hi, 41)
    f = np.interp(xs, np.asarray(vs)[order], np.asarray(vals)[order])
    return float((f.sum() - (f[0] + f[-1]) / 2) / (len(f) - 1))       # trapezoid rule over the strip


def _fem_moments(P, uv, R, M, faces, strip):
    """Strip-averaged Wood-Armer moments for bars along u (axis 0) and v (axis 1) for one combination.

    M: (n, 8) nodal resultants in the shell local axes. Returns {axis: (pos, neg, |Q|max)} in kN m/m and kN/m."""
    ex, ey = R[0], R[1]
    out = {}
    for ax, (e, span, width) in enumerate(((P.e1, P.a, P.b), (P.e2, P.b, P.a))):
        c, s = float(e @ ex), float(e @ ey)
        Mx, My, Mxy = M[:, 3], M[:, 4], M[:, 5]
        m11 = c * c * Mx + s * s * My + 2 * c * s * Mxy
        m12 = -c * s * Mx + c * s * My + (c * c - s * s) * Mxy
        q1 = np.abs(c * M[:, 6] + s * M[:, 7])
        bot = np.maximum(m11 + np.abs(m12), 0.0)
        top = np.minimum(m11 - np.abs(m12), 0.0)
        along = uv[:, ax]
        across = uv[:, 1 - ax]
        lo, hi = width * (1 - strip) / 2, width * (1 + strip) / 2
        lines = {}
        for k, x in enumerate(np.round(along, 4)):
            lines.setdefault(float(x), []).append(k)
        xs = sorted(lines)
        b_avg, t_avg, q_avg = [], [], []
        for x in xs:
            idx = lines[x]
            if len(idx) < 2:
                b_avg.append(0.0), t_avg.append(0.0), q_avg.append(0.0)
                continue
            b_avg.append(_strip_avg(across[idx], bot[idx], lo, hi))
            t_avg.append(_strip_avg(across[idx], top[idx], lo, hi))
            q_avg.append(_strip_avg(across[idx], q1[idx], lo, hi))
        xs = np.array(xs)
        f0, f1 = faces[ax]
        inside = (xs >= f0 - 1e-6) & (xs <= span - f1 + 1e-6)
        pos = max([b for b, i in zip(b_avg, inside) if i] or [0.0])
        neg_pts = [float(np.interp(f0, xs, t_avg)), float(np.interp(span - f1, xs, t_avg))] + [t for t, i in zip(t_avg, inside) if i]
        neg = min(neg_pts)
        q = max([float(np.interp(f0, xs, q_avg)), float(np.interp(span - f1, xs, q_avg))] + [v for v, i in zip(q_avg, inside) if i])
        out[ax] = (pos, neg, q)
    return out


def _panel_load(model, sid, t, density, fac):
    """Factored uniform load (kN/m2) of a combination on one panel: self weight (cases with self_weight) + area loads."""
    cases = {c["id"]: c for c in model.get("load_cases", [])}
    w = 0.0
    for c, k in fac.items():
        if cases.get(c, {}).get("self_weight"):
            w += k * density * t
    for ld in model.get("loads", []):
        if ld.get("kind") == "area" and ld.get("case") in fac:
            if sid in (ld.get("slabs") or [ld.get("slab")]):
                w += fac[ld["case"]] * float(ld["q"])
    return w


# --------------------------------------------------------------------------------------------- bars
def bars_per_m(As_req, opt, smax):
    """Smallest bar with spacing >= s_min (rounded down to 2.5 cm, <= smax). Returns (name, s cm, As cm2/m)."""
    smin = opt["s_min"] * 100
    for name in opt["bars"]:
        ab = BARS[name][1]
        s = min(math.floor(ab * 100 / max(As_req, 1e-9) / 2.5) * 2.5, smax)
        if s >= smin - 1e-9:
            return name, s, ab * 100 / s
    name = opt["bars"][-1]
    return name, smin, BARS[name][1] * 100 / smin


def min_thickness(kind, ln, perim, fy, cont_ends=0):
    """cm. Two-way: perimeter / 180 >= 9 cm (Method 2 practice). One-way / cantilever: ACI 318-95 Table 9.5(a) x
    (0.4 + fy / 7030) for fy in ksc."""
    if kind == "two-way":
        return max(perim * 100 / 180, 9.0)
    k = 0.4 + fy / 7030
    div = {"cantilever": 10}.get(kind) or {0: 20, 1: 24, 2: 28}[min(cont_ends, 2)]
    return ln * 100 / div * k


# --------------------------------------------------------------------------------------------- main
def slab_design(model: dict, options: dict | None = None, results: dict | None = None) -> dict:
    from .analysis import analyze
    opt = _opts(model, options)
    res = results or analyze(model)
    combos, cnotes = design_combinations(model)
    mats = {**MATERIALS, **model.get("materials", {})}
    fy = GRADES[opt["grade"]]
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    mesh = res.get("mesh") or {}
    for k, v in (mesh.get("nodes") or {}).items():
        xyz[k] = np.asarray(v, dtype=float)
    fem = res.get("slab_model") == "shell" and bool(mesh)
    slabs = [s for s in model.get("slabs", []) if s.get("role") not in SKIP_ROLES and not str(s.get("label", "")).startswith("Stair")]
    panels = [Panel(s, xyz) for s in slabs]
    items = []
    for P in panels:
        s = P.s
        it = {"id": s["id"], "label": s.get("label") or s["id"], "t": float(s.get("thickness", 0.2)), "flags": []}
        if not P.ok:
            it.update(status="not_covered", reason=P.reason)
            items.append(it)
            continue
        mat = mats.get(s.get("material", ""), {})
        fc = float(mat.get("fck", 24.0)) * KSC_PER_MPA if mat.get("kind") == "concrete" else 240.0
        edges = _edge_info(P, model, xyz, panels)
        sup = [e for e in edges if e["supported"]]
        it.update(a=P.a, b=P.b, fc=fc, edges=edges)
        # kind
        sup_axes = [e["axis"] for e in sup]
        if len(sup) == 4:
            m = min(P.a, P.b) / max(P.a, P.b)
            kind = "two-way" if m >= 0.5 else "one-way"
        elif len(sup) == 2 and sup_axes[0] == sup_axes[1]:
            kind = "one-way"
        elif len(sup) == 1:
            kind = "cantilever"
        elif len(sup) == 3:
            kind = "two-way"
            it["flags"].append({"level": "info", "text": "three supported edges and one free edge: designed from the FEM "
                                "moments; the coefficient table (four supported edges) does not apply, no hand check",
                                "text_th": "รองรับ 3 ด้าน ขอบอิสระ 1 ด้าน: ออกแบบด้วยโมเมนต์ FEM ตารางสัมประสิทธิ์ (รองรับ 4 ด้าน) ใช้ไม่ได้ ไม่มีการตรวจด้วยมือ"})
        else:
            it.update(status="not_covered", reason=f"{len(sup)} supported edges: support layout not covered")
            items.append(it)
            continue
        it["kind"] = kind
        # faces: half beam width at each supported edge, per axis (start, end)
        faces = {0: [0.0, 0.0], 1: [0.0, 0.0]}
        for e in edges:
            if e["supported"]:
                faces[e["axis"]][0 if e["pos"] == 0 else 1] = e["bw"] / 2
        it["faces"] = faces
        # demands per combination
        env = {}
        w_env = (0.0, "")
        group = (mesh.get("groups") or {}).get(s["id"]) if fem else None
        if group:
            R = np.array(group["axes"], dtype=float)
            uv = np.array([P.uv(xyz[n]) for n in group["nodes"]])
        for cid, fac in combos:
            w = _panel_load(model, s["id"], it["t"], float(s.get("density", 25.0)), fac)
            if w > w_env[0]:
                w_env = (w, cid)
            if not group:
                continue
            Mn = None
            for c, k in fac.items():
                pr = res["cases"].get(c, {}).get("panel_results", {}).get(s["id"])
                if pr is not None:
                    Mn = k * np.asarray(pr, dtype=float) + (0 if Mn is None else Mn)
            if Mn is None:
                continue
            fm = _fem_moments(P, uv, R, Mn, faces, opt["strip"])
            for ax in (0, 1):
                pos, neg, q = fm[ax]
                for key, v in ((f"pos{ax}", pos), (f"neg{ax}", -neg), (f"q{ax}", q)):
                    if key not in env or v > env[key][0]:
                        env[key] = (v, cid)
        it["w"] = {"value": w_env[0], "combo": w_env[1]}
        it["coef"] = _coef_moments(P, edges, kind, w_env[0])
        if not env:
            if not fem:
                it["flags"].append({"level": "warn", "text": "slab analysis = tributary (no FEM moments): coefficient-method "
                                    "moments used for the design (ASSUMED)",
                                    "text_th": "แบบจำลองพื้นแบบกระจายน้ำหนัก (ไม่มีโมเมนต์ FEM): ใช้โมเมนต์จากวิธีสัมประสิทธิ์ในการออกแบบ (สมมติ)"})
                env = _env_from_coef(it["coef"], w_env[1])
            if not env:
                it.update(status="not_covered", reason="no FEM results and no coefficient moments for this support layout")
                items.append(it)
                continue
            it["source"] = "coefficient"
        else:
            it["source"] = "fem"
            it["fem_env"] = {k: float(v[0]) for k, v in env.items()}
            if opt["moments"] == "max":
                cenv = _env_from_coef(it["coef"], w_env[1])
                for k, (v, cid) in cenv.items():
                    if k in env and v > env[k][0]:
                        env[k] = (v, f"{cid} (coef.)")
                if cenv:
                    it["source"] = "max"
        it["env"] = {k: {"value": float(v[0]), "combo": v[1]} for k, v in env.items()}
        items.append(it)

    # ---- types: equal size, thickness, kind and similar demands -> design the envelope of the group
    groups: dict[tuple, list] = {}
    for it in items:
        if "env" not in it:
            continue
        a, b = sorted((it["a"], it["b"]))
        s_ax = 0 if it["a"] <= it["b"] else 1
        pattern = tuple(tuple(sorted((e["supported"], e["continuous"] is not None) for e in it["edges"] if e["axis"] == ax))
                        for ax in (s_ax, 1 - s_ax))      # support and continuity at the ends of the short, long span
        key = (round(a, 3), round(b, 3), round(it["t"], 4), it["kind"], round(it["fc"], 0), pattern)
        groups.setdefault(key, []).append(it)
    out_groups = []
    for k, (key, members) in enumerate(sorted(groups.items(), key=lambda kv: (kv[0][3], -kv[0][1] * kv[0][0]))):
        out_groups.append(_design_type(f"SL{k + 1}", members, opt, fy))
    counts = {"ok": 0, "fail": 0, "not_covered": 0}
    for g in out_groups:
        counts[g["status"]] += 1
    nc = [it for it in items if it.get("status") == "not_covered"]
    utils = [g["util"] for g in out_groups if g["util"] is not None]
    notes = list(cnotes) + [
        ("Design moments: shell FEM moments per ultimate combination, Wood-Armer (bottom Mx + |Mxy|, top Mx - |Mxy|), "
         f"averaged over the middle strip ({opt['strip'] * 100:.0f}% of the panel width); positive anywhere in the span, "
         "negative at the faces of the supporting beams. The same bars are used across the whole panel width "
         "(no 2/3 reduction in the edge strips). FEM moments are for the load cases as modelled (live load on all panels at "
         "once): pattern (checkerboard) live loading is not analysed; the coefficient method includes it."
         + (" Design moment = the larger of the FEM and the coefficient moment at each position (option)." if opt["moments"] == "max"
            else "") if fem else
         "Slab analysis = tributary: no FEM moments; coefficient-method moments (EIT / ACI 318-63 Method 2) used (ASSUMED)."),
        "Hand check shown alongside, not used for the design: EIT / ACI 318-63 Method 2 coefficients M = C w S^2 "
        "(four supported edges; continuity from neighbouring panels) and w L^2 / 2 for cantilevers.",
        f"Bars {opt['grade']} (fy = {fy:.0f} ksc), clear cover {opt['cover'] * 100:.1f} cm; bars along the short span (one-way slabs: along "
        f"the span between the supports) in the outer layers. Sizes from {', '.join(opt['bars'])}, spacing {opt['s_min'] * 100:.0f} cm to "
        f"min({opt['s_max'] * 100:.0f} cm, 2t two-way / 3t one-way, 45 cm).",
        f"Top bars extend {opt['top_ext']:.2f} x clear span beyond the support faces; bottom bars run into the supports "
        "(ACI Fig. 13.4.8 values, practice, ASSUMED). Cantilever top bars anchored into the back span by at least ld.",
        "Panels of the same size, thickness, kind and continuity form one type (SL1, SL2, ...) designed for the "
        "largest demand of the group.",
        "Not checked: deflection by calculation (minimum thickness rule only), crack widths, openings, punching at "
        "columns without beams, sloping slabs (stairs: see the stair design).",
    ]
    return {"code": "EIT1008", "code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "options": opt,
            "fem": fem, "groups": out_groups, "panels": [{k: v for k, v in it.items() if k not in ("env", "fem_env")} for it in items],
            "not_covered": [{"id": it["id"], "label": it["label"], "reason": it.get("reason", "")} for it in nc],
            "summary": {**counts, "n": len(out_groups), "n_panels": len(items), "n_not_covered": len(nc),
                        "max_util": max(utils) if utils else None},
            "notes": notes}


def _coef_moments(P, edges, kind, w):
    """Method 2 (four edges supported) or cantilever hand-check moments, kN m/m."""
    if kind == "cantilever":
        sup = next(e for e in edges if e["supported"])
        Lc = P.a if sup["axis"] == 0 else P.b
        return {"kind": "cantilever", "L": Lc, "w": w, "axis": sup["axis"], "neg": w * Lc ** 2 / 2}
    if len([e for e in edges if e["supported"]]) != 4:
        return None
    short_ax = 0 if P.a <= P.b else 1
    S, L = min(P.a, P.b), max(P.a, P.b)
    m = S / L
    ndisc = sum(1 for e in edges if e["continuous"] is None)
    case = {0: 1, 1: 2, 2: 3, 3: 4, 4: 5}[ndisc]
    out = {"kind": "method2", "case": case, "case_text": CASE_TEXT[case], "m": m, "S": S, "L": L, "w": w, "short_axis": short_ax}
    for name, long in (("short", False), ("long", True)):
        ax = short_ax if not long else 1 - short_ax
        ends = [e["continuous"] is not None for e in edges if e["axis"] == ax]     # the two ends of this span
        r = {}
        for k in ("neg_cont", "neg_disc", "pos"):
            C = coef(case, k, m, long)
            present = k == "pos" or (k == "neg_cont" and any(ends)) or (k == "neg_disc" and not all(ends))
            r[k] = None if C is None or not present else {"C": C, "M": C * w * S ** 2}
        out[name] = r
    return out


def _env_from_coef(cf, combo):
    if not cf:
        return {}
    if cf["kind"] == "cantilever":
        ax = cf["axis"]
        return {f"neg{ax}": (cf["neg"], combo), f"pos{ax}": (0.0, combo), f"neg{1 - ax}": (0.0, combo), f"pos{1 - ax}": (0.0, combo),
                f"q{ax}": (cf["w"] * cf["L"], combo), f"q{1 - ax}": (0.0, combo)}
    sa = cf["short_axis"]
    env = {}
    for ax, name in ((sa, "short"), (1 - sa, "long")):
        r = cf[name]
        env[f"pos{ax}"] = (r["pos"]["M"], combo)
        env[f"neg{ax}"] = (max((r[k]["M"] for k in ("neg_cont", "neg_disc") if r[k]), default=0.0), combo)
        env[f"q{ax}"] = (cf["w"] * cf["S"] / 2, combo)
    return env


def _design_type(name, members, opt, fy):
    it0 = max(members, key=lambda i: max(i["env"].get(k, {"value": 0})["value"] for k in ("pos0", "pos1", "neg0", "neg1")))
    t = it0["t"]
    tc = t * 100
    fc = it0["fc"]
    kind = it0["kind"]
    cover = opt["cover"] * 100
    # orientation: axis 0 of every member may be the long or the short span: work in (short, long)
    def sl(it):
        return (0, 1) if it["a"] <= it["b"] else (1, 0)
    env = {}
    for it in members:
        s_ax, l_ax = sl(it)
        for tag, ax in (("S", s_ax), ("L", l_ax)):
            for q in ("pos", "neg", "q"):
                v = it["env"].get(f"{q}{ax}")
                if v and (f"{q}{tag}" not in env or v["value"] > env[f"{q}{tag}"][0]):
                    env[f"{q}{tag}"] = (v["value"], v["combo"], it["id"])
    S, L = sorted((it0["a"], it0["b"]))
    rho_t = RHO_TEMP[opt["grade"]]
    As_min = rho_t * 100 * tc
    smax_main = min(opt["s_max"] * 100, (2 if kind == "two-way" else 3) * tc, 45.0)
    smax_temp = min(opt["s_max"] * 100, 5 * tc, 45.0)
    checks, rebar, flags = [], {}, []
    # main span: the short one, except where only the two edges across the long span are supported (or one, cantilever)
    sup_ax = {e["axis"] for e in it0["edges"] if e["supported"]}
    main_ax = sup_ax.pop() if kind in ("one-way", "cantilever") and len(sup_ax) == 1 else sl(it0)[0]
    main_tag = "S" if main_ax == sl(it0)[0] else "L"
    layers = (main_tag, "L" if main_tag == "S" else "S")                       # outer, inner layer on both faces

    def depths(bars):
        """Effective depth of each layer on each face from its own bars."""
        out = {}
        for face in ("bot", "top"):
            do, di = (bars[f"{tag}_{face}"] for tag in layers)
            out[f"{layers[0]}_{face}"] = tc - cover - do / 2
            out[f"{layers[1]}_{face}"] = tc - cover - do - di / 2
        return out
    # start with the smallest bar; repeat with the smaller depths until the bars fit the depth they were chosen for
    db0 = BARS[opt["bars"][0]][0]
    d_of = depths({f"{tag}_{face}": db0 for tag in "SL" for face in ("bot", "top")})
    for _ in range(12):
        rebar = {}
        for tag in ("S", "L"):
            main = kind != "one-way" or tag == main_tag
            for face, q in (("bot", "pos"), ("top", "neg")):
                d_ = d_of[f"{tag}_{face}"]
                Mu = env.get(f"{q}{tag}", (0.0, "", ""))[0]
                As_req = as_required(Mu * KGF_PER_KN * 100, 100.0, d_, fc, fy) if Mu > 0 else 0.0
                need_min = face == "bot" or Mu > 0
                As_d = max(As_req, As_min if need_min else 0.0)
                if face == "top" and Mu <= 0 and kind != "cantilever":
                    As_d = As_min * 0.5        # nominal top bars at the supports (practice, flagged)
                nm, s, As = bars_per_m(As_d, opt, smax_main if main else smax_temp)
                rebar[f"{tag}_{face}"] = {"bar": nm, "s": s, "As": As, "As_req": As_req if math.isfinite(As_req) else None,
                                          "As_min": As_min if need_min else 0.0, "d": d_, "Mu": Mu,
                                          "combo": env.get(f"{q}{tag}", (0, "", ""))[1], "where": env.get(f"{q}{tag}", (0, "", ""))[2]}
        true_d = depths({k: BARS[rb["bar"]][0] for k, rb in rebar.items()})
        for k, rb in rebar.items():
            rb["d"] = true_d[k]
        if all(true_d[k] >= d_of[k] - 1e-9 for k in d_of):
            break
        d_of = {k: min(true_d[k], d_of[k]) for k in d_of}
    for key, rb in rebar.items():
        tag, face = key.split("_")
        lab = f"{'short' if tag == 'S' else 'long'} span, {'bottom' if face == 'bot' else 'top'}"
        b_, d_ = 100.0, rb["d"]
        a = rb["As"] * fy / (0.85 * fc * b_)
        phiMn = PHI_B * rb["As"] * fy * (d_ - a / 2) / 100 / KGF_PER_KN
        if rb["Mu"] > 0:
            checks.append(_chk(f"flexure_{tag}{face}", f"Flexure, {lab}", "10.2 / 13.5", rb["Mu"], phiMn, "kN·m/m",
                               {"d (cm)": d_, "As (cm²/m)": rb["As"], "As req (cm²/m)": rb["As_req"], "a (cm)": a,
                                "bars": f"{rb['bar']} @ {rb['s']:.1f} cm"}, rb["combo"], where=rb["where"]))
            rho = rb["As"] / (b_ * d_)
            checks.append(_chk(f"rho_max_{tag}{face}", f"Max. steel ratio, {lab}", "10.3.3", rho, 0.75 * rho_balanced(fc, fy), "ratio"))
        if face == "bot":
            checks.append(_chk(f"as_min_{tag}", f"Min. steel (shrinkage/temp.), {lab}", "7.12 / 13.4.1", As_min, rb["As"], "cm²/m",
                               {"rho_t": rho_t, "t (cm)": tc}, ratio=As_min / rb["As"]))
        main = kind != "one-way" or tag == main_tag
        smax = smax_main if main else smax_temp
        checks.append(_chk(f"spacing_{tag}{face}", f"Bar spacing, {lab}", "13.4.2" if kind == "two-way" and main else "7.6.5 / 7.12",
                           rb["s"], smax, "cm"))
    if rebar[f"{main_tag}_top"]["Mu"] <= 0 and kind != "cantilever":
        flags.append({"level": "info", "text": "no negative moment at the supports from the analysis: nominal top bars "
                      "(half the minimum steel) at the supports to control cracking (practice, ASSUMED)",
                      "text_th": "ไม่มีโมเมนต์ลบที่ขอบรองรับจากการวิเคราะห์: ใส่เหล็กบนกันร้าว ½ As,min ที่ขอบ (แนวปฏิบัติ สมมติ)"})
    # shear
    for tag in ("S", "L"):
        v = env.get(f"q{tag}")
        if not v:
            continue
        d_ = min(rebar[f"{tag}_bot"]["d"], rebar[f"{tag}_top"]["d"])
        phiVc = PHI_V * 0.53 * math.sqrt(fc) * 100 * d_ / KGF_PER_KN
        checks.append(_chk(f"shear_{tag}", f"One-way shear, {'short' if tag == 'S' else 'long'} span", "11.3.1.1", v[0], phiVc,
                           "kN/m", {"d (cm)": d_, "at": "support face (conservative, not at d)"}, v[1], where=v[2]))
    # minimum thickness
    ln_s = (it0["a"], it0["b"])[main_ax] - sum(it0["faces"][main_ax])
    cont_ends = sum(1 for e in it0["edges"] if e["axis"] == main_ax and e["supported"] and e["continuous"])
    if kind == "cantilever":
        sup = next(e for e in it0["edges"] if e["supported"])
        ln = (it0["a"] if sup["axis"] == 0 else it0["b"]) - sup["bw"] / 2
        hmin = min_thickness("cantilever", ln, 0, fy)
    else:
        hmin = min_thickness(kind, ln_s, 2 * (S + L), fy, cont_ends)
    checks.append(_chk("thickness", "Minimum thickness (deflection not calculated)",
                       "Method 2 practice: perimeter/180" if kind == "two-way" else "9.5.2.1 Table 9.5(a)", hmin, tc, "cm",
                       {"h min (cm)": hmin}, ratio=hmin / tc))
    checks.sort(key=lambda c: -c["ratio"])
    status = "ok" if checks[0]["ratio"] <= 1 + 1e-9 else "fail"
    cf = it0.get("coef")
    comp = []
    if cf and cf["kind"] == "method2":
        sa = cf["short_axis"]
        for tag, name_ in (("S", "short"), ("L", "long")):
            r = cf[name_]
            ax = sa if tag == "S" else 1 - sa
            fe = it0.get("fem_env")
            fem_pos = fe.get(f"pos{ax}") if fe else None
            fem_neg = fe.get(f"neg{ax}") if fe else None
            comp.append({"dir": name_, "pos_coef": r["pos"]["M"], "pos_C": r["pos"]["C"], "pos_fem": fem_pos,
                         "neg_cont": r["neg_cont"], "neg_disc": r["neg_disc"], "neg_fem": fem_neg})
        if it0["source"] == "fem":                   # with "max" the larger value is designed for: no flag
            for c in comp:
                if c["pos_fem"] is not None and c["pos_coef"] > 0 and c["pos_fem"] < 0.7 * c["pos_coef"]:
                    flags.append({"level": "info", "text": f"FEM positive moment ({c['dir']} span) is "
                                  f"{c['pos_fem'] / c['pos_coef'] * 100:.0f}% of the coefficient value: the FEM sees stiffer "
                                  "supports or more continuity than the table assumes, and the table includes pattern live loading "
                                  "that the FEM load cases do not; review before relying on it",
                                  "text_th": f"โมเมนต์บวก FEM ({'ด้านสั้น' if c['dir'] == 'short' else 'ด้านยาว'}) เท่ากับ "
                                  f"{c['pos_fem'] / c['pos_coef'] * 100:.0f}% ของค่าจากสัมประสิทธิ์: แบบจำลองมีจุดรองรับแข็งหรือความต่อเนื่อง"
                                  "มากกว่าที่ตารางสมมติ และตารางรวมผลการจัดน้ำหนักจรแบบสลับช่องซึ่ง FEM ไม่ได้วิเคราะห์ ควรตรวจสอบก่อนใช้"})
                nc = c["neg_cont"]
                if c["neg_fem"] is not None and nc and nc["M"] > 0 and c["neg_fem"] < 0.7 * nc["M"]:
                    flags.append({"level": "info", "text": f"FEM negative moment at the supports ({c['dir']} span) is "
                                  f"{c['neg_fem'] / nc['M'] * 100:.0f}% of the coefficient value at a continuous edge: the "
                                  "supporting beams deflect or rotate in the FEM (the table assumes rigid supports); the top bars "
                                  "follow the FEM, review before relying on it",
                                  "text_th": f"โมเมนต์ลบ FEM ที่ขอบรองรับ ({'ด้านสั้น' if c['dir'] == 'short' else 'ด้านยาว'}) เท่ากับ "
                                  f"{c['neg_fem'] / nc['M'] * 100:.0f}% ของค่าจากสัมประสิทธิ์ที่ขอบต่อเนื่อง: คานรองรับในแบบจำลองแอ่น"
                                  "หรือหมุนได้ (ตารางสมมติจุดรองรับแข็ง) เหล็กบนออกแบบตาม FEM ควรตรวจสอบก่อนใช้"})
    elif cf and cf["kind"] == "cantilever":
        ax = cf["axis"]
        comp.append({"dir": "cantilever", "neg_coef": cf["neg"], "neg_fem": (it0.get("fem_env") or {}).get(f"neg{ax}")})
    for it in members:
        flags += [dict(f_, where=it["id"]) for f_ in it["flags"]]
    g = {"name": name, "kind": kind, "S": S, "L": L, "t": t, "fc": fc, "fy": fy, "grade": opt["grade"], "cover": cover,
         "members": [it["id"] for it in members], "labels": [it["label"] for it in members], "governing_panel": it0["id"],
         "status": status, "util": checks[0]["ratio"], "governing": checks[0], "checks": checks, "rebar": rebar,
         "flags": flags, "coef": cf, "comparison": comp, "w": it0["w"], "source": it0["source"],
         "edges": it0["edges"], "faces": it0["faces"], "short_axis": sl(it0)[0], "main_axis": main_ax,
         "outer": layers[0],
         "demands": {k: {"value": v[0], "combo": v[1], "where": v[2]} for k, v in env.items()},
         "top_ext": opt["top_ext"]}
    from .slab_draw import slab_figures
    g["figures"] = slab_figures(g)
    return g


__all__ = ["slab_design", "coef", "COEF", "bars_per_m", "min_thickness", "DEFAULTS"]
