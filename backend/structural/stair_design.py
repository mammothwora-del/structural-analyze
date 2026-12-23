"""Reinforced concrete stair design (EIT 1008-38 / ACI 318-95 strength design): waist slab spanning along the run.

A stair is a set of slab panels with ``role`` stair (sloping flights) and landing (horizontal), labelled with a common
prefix "<stair> flight 1", "<stair> flight 2", "<stair> landing" (the house generator's dog-leg stair). Each flight and
its half of the landing form one strip that spans along the run from the floor beam at the free end of the flight to the
landing beam at the far edge of the landing (horizontal span Lr = flight run + landing depth, centre lines).

Design moments, as chosen for the slabs (2026-12-21): the shell FEM moments, turned into moments for bars along the run
by Wood-Armer and averaged across the flight width, per ultimate combination; positive anywhere along the strip,
negative at the faces of the two supporting beams. Hand check shown alongside: the strip as a simply supported beam on
its horizontal span with the flight load (per plan area: waist / cos(theta) + steps + finishes + live load) and the
landing load. Option ``moments: "max"`` designs for the larger of the two.

Checks: flexure (bottom main bars; top bars at both supports), minimum steel and spacing of the main and distribution
bars, one-way shear at the support faces, minimum waist thickness (ACI 318-95 Table 9.5(a), simply supported one-way
slab on the horizontal span: deflection not calculated). Not covered: other stair forms (single flights between floors,
cantilever treads, spiral stairs), stairs without both supporting beams, the landing beam itself (RC beam design).
"""
from __future__ import annotations

import copy
import math
import re

import numpy as np

from .footing_design import _chk
from .rc_design import BARS, GRADES, KGF_PER_KN, KSC_PER_MPA, PHI_B, PHI_V, as_required, rho_balanced
from .sections import MATERIALS
from .slab_design import RHO_TEMP, _overlap, bars_per_m, min_thickness
from .steel_design import design_combinations

DEFAULTS = {
    "grade": "SD40",
    "bars": ["DB10", "DB12", "DB16"],
    "dist_bar": "DB10",             # distribution bars across the width (temperature steel)
    "cover": 0.02,                  # m clear cover (ACI 7.7.1 c, 20 mm practice)
    "s_min": 0.10, "s_max": 0.30,   # m practice limits (code limits 3t / 5t / 45 cm apply too)
    "top_ext": 0.25,                # top bars beyond the support face, x clear span (practice)
    "moments": "max",               # "max": larger of FEM and the simply supported hand check (default, see notes);
                                    # "fem": FEM only (the slabs' choice; the FEM flight also works as an inclined strut)
}
LABEL = re.compile(r"^(?P<name>.+?) (?P<part>flight \d+|landing)$")


def _opts(model, options):
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in ((model.get("stair_design") or {}) | (options or {})).items() if k in o})
    if o["grade"] not in GRADES:
        raise ValueError(f"unknown rebar grade {o['grade']!r}")
    if o["moments"] not in ("fem", "max"):
        raise ValueError("stair design: moments must be 'fem' or 'max'")
    o["bars"] = sorted([b for b in o["bars"] if b in BARS], key=lambda b: BARS[b][0]) or ["DB10", "DB12"]
    if o["dist_bar"] not in BARS:
        raise ValueError(f"unknown bar {o['dist_bar']!r}")
    for k in ("cover", "s_min", "s_max", "top_ext"):
        o[k] = float(o[k])
        if not o[k] > 0:
            raise ValueError(f"stair design: {k} must be > 0")
    return o


def _edges(C):
    return [(C[k], C[(k + 1) % 4]) for k in range(4)]


def _beam_on(model, xyz, a, b):
    """(width, depth, element id) of the beams covering >= 95 % of segment a-b, or None."""
    L = float(np.linalg.norm(b - a))
    cover, bw, bh, eid = 0.0, 0.0, 0.0, None
    for e in model["elements"]:
        if e.get("type", "beam") != "beam":
            continue
        ov = _overlap(a, b, xyz[e["i"]], xyz[e["j"]])
        if ov > 1e-6:
            cover += ov
            sec = model["sections"].get(e["section"], {})
            bw, bh = max(bw, float(sec.get("b") or 0.0)), max(bh, float(sec.get("h") or 0.0))
            eid = eid or e["id"]
    return (bw, bh, eid) if cover >= 0.95 * L else None


class Strip:
    """One flight and its half of the landing, spanning along the run (plan coordinate s from the floor beam)."""

    def __init__(self, name, flight, landing, model, xyz):
        self.name, self.flight, self.landing = name, flight, landing
        self.ok, self.reason = True, ""
        F = np.array([xyz[n] for n in flight["corners"]], dtype=float)
        Lc = np.array([xyz[n] for n in landing["corners"]], dtype=float)
        if len(F) != 4 or len(Lc) != 4 or np.ptp(Lc[:, 2]) > 1e-3:
            self.ok, self.reason = False, "flight or landing is not a 4-corner panel / landing not horizontal"
            return
        # knee = flight edge lying on the landing's edge; support = the opposite flight edge
        knee = sup = None
        for k, (a, b) in enumerate(_edges(F)):
            if abs(a[2] - b[2]) > 1e-3:
                continue
            for c, d in _edges(Lc):
                if _overlap(c, d, a, b) > 0.95 * np.linalg.norm(b - a):
                    knee = k
        if knee is None:
            self.ok, self.reason = False, "flight does not meet the landing along a level edge"
            return
        ka, kb = _edges(F)[knee]
        sa, sb = _edges(F)[(knee + 2) % 4]
        km, sm = (ka + kb) / 2, (sa + sb) / 2
        d = km - sm
        self.Lf = float(np.hypot(d[0], d[1]))
        self.dz = float(d[2])                     # + flight rises from the floor beam to the landing
        self.u = np.array([d[0], d[1], 0.0]) / self.Lf
        self.v = (kb - ka) / np.linalg.norm(kb - ka)
        self.v[2] = 0.0
        self.width = float(np.linalg.norm(kb - ka))
        self.O = sm.copy()                         # support edge midpoint (s = 0)
        self.t0 = float((sa - sm) @ self.v)
        self.theta = math.atan2(abs(self.dz), self.Lf)
        # landing far edge: the landing edge parallel to the knee and farthest along u
        far = max(_edges(Lc), key=lambda e: float(((e[0] + e[1]) / 2 - sm) @ self.u))
        self.Lr = float(((far[0] + far[1]) / 2 - sm) @ self.u)
        self.Ld = self.Lr - self.Lf
        self.z_sup, self.z_land = float(sm[2]), float(km[2])
        self.sup_beam = _beam_on(model, xyz, sa, sb)
        far_a, far_b = far
        # the landing beam under this flight's half of the far edge
        ta, tb = sorted(((ka - sm) @ self.v, (kb - sm) @ self.v))
        pa = sm + self.Lr * self.u + ta * self.v
        pb = sm + self.Lr * self.u + tb * self.v
        pa[2] = pb[2] = far_a[2]
        self.land_beam = _beam_on(model, xyz, pa, pb)
        self.trange = (ta, tb)
        if not self.sup_beam:
            self.ok, self.reason = False, "no beam under the free end of the flight (floor beam): support not covered"
        elif not self.land_beam:
            self.ok, self.reason = False, "no beam under the far edge of the landing: support not covered"
        elif self.Ld <= 0:
            self.ok, self.reason = False, "landing depth along the run <= 0"

    def st(self, p):
        """(s, t) plan coordinates of a point: s along the run from the support edge, t across from the strip centre."""
        q = np.asarray(p, dtype=float) - self.O
        return float(q[:2] @ self.u[:2]), float(q[:2] @ self.v[:2])


def _strip_moments(S, res_mesh, xyz, Mn_f, Mn_l):
    """Width-averaged Wood-Armer moments for bars along the run, for one combination.

    Returns (pos max, neg at support face (<= 0), neg at landing-beam face, |V| at the faces, largest axial compression
    of the flight along the run)."""
    lines = {}
    for tag, slab, Mn, d3 in (("f", S.flight, Mn_f, np.array([*S.u[:2] * S.Lf, S.dz]) / math.hypot(S.Lf, S.dz)),
                              ("l", S.landing, Mn_l, S.u)):
        if Mn is None:
            continue
        g = res_mesh["groups"][slab["id"]]
        R = np.array(g["axes"], dtype=float)
        c, s_ = float(d3 @ R[0]), float(d3 @ R[1])
        nrm = math.hypot(c, s_)
        c, s_ = c / nrm, s_ / nrm
        Mx, My, Mxy = Mn[:, 3], Mn[:, 4], Mn[:, 5]
        m11 = c * c * Mx + s_ * s_ * My + 2 * c * s_ * Mxy
        m12 = -c * s_ * Mx + c * s_ * My + (c * c - s_ * s_) * Mxy
        q1 = np.abs(c * Mn[:, 6] + s_ * Mn[:, 7])
        n11 = c * c * Mn[:, 0] + s_ * s_ * Mn[:, 1] + 2 * c * s_ * Mn[:, 2]          # membrane force along the run
        bot, top = np.maximum(m11 + np.abs(m12), 0.0), np.minimum(m11 - np.abs(m12), 0.0)
        lo, hi = S.trange
        for k, nid in enumerate(g["nodes"]):
            s, t = S.st(xyz[nid])
            if t < lo - 1e-6 or t > hi + 1e-6:
                continue
            lines.setdefault((tag, round(s, 4)), []).append((t, bot[k], top[k], q1[k], n11[k] if tag == "f" else 0.0))
    prof = []
    for (tag, s), pts in sorted(lines.items(), key=lambda kv: kv[0][1]):
        if len(pts) < 2:
            continue
        pts.sort()
        ts = np.array([p[0] for p in pts])
        vals = np.array([p[1:] for p in pts])
        w = np.diff(ts)
        if w.sum() <= 0:
            continue
        avg = ((vals[1:] + vals[:-1]) / 2 * w[:, None]).sum(axis=0) / w.sum()
        prof.append((s, *avg))
    if not prof:
        return None
    P = np.array(prof)
    f0, f1 = S.sup_beam[0] / 2, S.Lr - S.land_beam[0] / 2
    inside = (P[:, 0] >= f0 - 1e-6) & (P[:, 0] <= f1 + 1e-6)
    pos = float(P[inside, 1].max()) if inside.any() else 0.0
    neg0 = float(np.interp(f0, P[:, 0], P[:, 2]))
    neg1 = float(np.interp(f1, P[:, 0], P[:, 2]))
    v = max(float(np.interp(f0, P[:, 0], P[:, 3])), float(np.interp(f1, P[:, 0], P[:, 3])))
    ncomp = float(max(-P[:, 4].min(), 0.0))                  # largest axial compression in the flight (kN/m)
    return pos, neg0, neg1, v, ncomp


def _plan_loads(model, slab, t, density, fac, cos):
    """Factored load per plan area (kN/m2) on a slab: self weight and area loads, both acting per true area."""
    cases = {c["id"]: c for c in model.get("load_cases", [])}
    w = 0.0
    for c, k in fac.items():
        if cases.get(c, {}).get("self_weight"):
            w += k * density * t
    for ld in model.get("loads", []):
        if ld.get("kind") == "area" and ld.get("case") in fac and slab["id"] in (ld.get("slabs") or [ld.get("slab")]):
            w += fac[ld["case"]] * float(ld["q"])
    return w / cos


def simply_supported(wf, wl, Lf, Lr):
    """Reactions and largest moment of a simply supported span Lr: load wf on [0, Lf], wl on [Lf, Lr] (per m width)."""
    Ld = Lr - Lf
    F = wf * Lf + wl * Ld
    R1 = (wf * Lf * Lf / 2 + wl * Ld * (Lf + Ld / 2)) / Lr
    R0 = F - R1
    if R0 <= wf * Lf:
        x = R0 / wf if wf > 0 else 0.0
        M = R0 * x - wf * x * x / 2
    else:
        x = Lf + (R0 - wf * Lf) / wl
        M = R0 * x - wf * Lf * (x - Lf / 2) - wl * (x - Lf) ** 2 / 2
    return {"R0": R0, "R1": R1, "M": M, "x": x}


def find_stairs(model):
    out = {}
    for s in model.get("slabs", []):
        if s.get("role") not in ("stair", "landing") and not str(s.get("label", "")).startswith("Stair"):
            continue
        m = LABEL.match(str(s.get("label", "")))
        if not m:
            out.setdefault(str(s.get("label") or s["id"]), {"flights": [], "landing": None, "bad": True})
            continue
        st = out.setdefault(m["name"], {"flights": [], "landing": None})
        if m["part"] == "landing":
            st["landing"] = s
        else:
            st["flights"].append(s)
    return out


def stair_design(model: dict, options: dict | None = None, results: dict | None = None) -> dict:
    from .analysis import analyze
    opt = _opts(model, options)
    stairs = find_stairs(model)
    out = {"code": "EIT1008", "code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "options": opt,
           "groups": [], "not_covered": [], "notes": []}
    if not stairs:
        out["summary"] = {"ok": 0, "fail": 0, "n": 0, "n_strips": 0, "n_not_covered": 0, "max_util": None}
        return out
    res = results or analyze(model)
    combos, cnotes = design_combinations(model)
    mats = {**MATERIALS, **model.get("materials", {})}
    fy = GRADES[opt["grade"]]
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    mesh = res.get("mesh") or {}
    for k, v in (mesh.get("nodes") or {}).items():
        xyz[k] = np.asarray(v, dtype=float)
    fem = res.get("slab_model") == "shell" and bool(mesh)
    info = {f"Stair floor {i['floor'] - 1}-{i['floor']} bay {i['bay']}": i for i in model.get("stairs", []) or []}
    strips = []
    for name, st in stairs.items():
        if st.get("bad") or not st["landing"] or not st["flights"]:
            out["not_covered"].append({"id": name, "label": name, "reason": "stair form not covered (needs flights and a "
                                       "landing labelled '<stair> flight n' / '<stair> landing')"})
            continue
        for fl in sorted(st["flights"], key=lambda s: s.get("label", "")):
            S = Strip(name, fl, st["landing"], model, xyz)
            if not S.ok:
                out["not_covered"].append({"id": fl["id"], "label": fl.get("label", fl["id"]), "reason": S.reason})
                continue
            S.info = info.get(name, {})
            strips.append(S)
    items = []
    for S in strips:
        t = float(S.flight.get("thickness", 0.15))
        dens = float(S.flight.get("density", 25.0))
        mat = mats.get(S.flight.get("material", ""), {})
        fc = float(mat.get("fck", 24.0)) * KSC_PER_MPA if mat.get("kind") == "concrete" else 240.0
        cos = math.cos(S.theta)
        env, hand = {}, {"M": (0.0, ""), "V": (0.0, "")}
        fem_env = {}
        for cid, fac in combos:
            wf = _plan_loads(model, S.flight, t, dens, fac, cos)
            wl = _plan_loads(model, S.landing, float(S.landing.get("thickness", t)), float(S.landing.get("density", 25.0)), fac, 1.0)
            ss = simply_supported(wf, wl, S.Lf, S.Lr)
            if ss["M"] > hand["M"][0]:
                hand = {**hand, "M": (ss["M"], cid), "wf": wf, "wl": wl, "ss": ss}
            vmax = max(ss["R0"] - wf * S.sup_beam[0] / 2, ss["R1"] - wl * S.land_beam[0] / 2)
            if vmax > hand["V"][0]:
                hand["V"] = (vmax, cid)
            if not fem:
                continue
            Ms = []
            for slab in (S.flight, S.landing):
                Mn = None
                for c, k in fac.items():
                    pr = res["cases"].get(c, {}).get("panel_results", {}).get(slab["id"])
                    if pr is not None:
                        Mn = k * np.asarray(pr, dtype=float) + (0 if Mn is None else Mn)
                Ms.append(Mn)
            sm = _strip_moments(S, mesh, xyz, *Ms)
            if sm is None:
                continue
            pos, n0, n1, v, ncomp = sm
            for key, val in (("pos", pos), ("neg0", -n0), ("neg1", -n1), ("v", v), ("N", ncomp)):
                if key not in fem_env or val > fem_env[key][0]:
                    fem_env[key] = (val, cid)
        hand_env = {"pos": hand["M"], "neg0": (0.0, hand["M"][1]), "neg1": (0.0, hand["M"][1]), "v": hand["V"]}
        if fem_env:
            src = "fem"
            env = dict(fem_env)
            env.pop("N", None)
            if opt["moments"] == "max":
                src = "max"
                for k, (val, cid) in hand_env.items():
                    if val > env[k][0]:
                        env[k] = (val, f"{cid} (hand)")
        else:
            src = "hand"
            env = dict(hand_env)
        items.append({"S": S, "t": t, "fc": fc, "env": env, "fem_env": fem_env, "hand": hand, "source": src})

    # ---- types: same geometry, thickness and concrete -> one design (envelope)
    groups: dict[tuple, list] = {}
    for it in items:
        S = it["S"]
        key = (round(S.Lf, 3), round(S.Ld, 3), round(S.width, 3), round(abs(S.dz), 3), round(it["t"], 4), round(it["fc"], 0))
        groups.setdefault(key, []).append(it)
    for k, members in enumerate(groups.values()):
        out["groups"].append(_design_type(f"ST{k + 1}", members, opt, fy))
    counts = {"ok": 0, "fail": 0}
    for g in out["groups"]:
        counts[g["status"]] += 1
    utils = [g["util"] for g in out["groups"]]
    out["summary"] = {**counts, "n": len(out["groups"]), "n_strips": len(items), "n_not_covered": len(out["not_covered"]),
                      "max_util": max(utils) if utils else None}
    out["fem"] = fem
    out["notes"] = list(cnotes) + [
        "Each flight with its half of the landing spans along the run from the floor beam to the landing beam "
        "(horizontal span = flight run + landing depth, centre lines); loads per plan area: waist / cos(theta), steps "
        "(riser / 2 of concrete), finishes and live load as in the model.",
        ("Design moments: shell FEM moments per ultimate combination, Wood-Armer for bars along the run, averaged across "
         "the flight width; positive anywhere along the strip, negative at the faces of the two beams."
         + (" The larger of the FEM and the simply supported hand check is used (default for stairs: the FEM flight also "
            "carries load as an inclined strut, which needs horizontal restraint at the landing)." if opt["moments"] == "max"
            else " FEM only (option): the FEM flight also carries load as an inclined strut between the floor and the landing.")
         if fem else "Slab analysis = tributary: no FEM moments; simply supported hand-check moments used (ASSUMED)."),
        "Hand check (shown alongside): simply supported strip on the horizontal span, exact largest moment for the "
        "flight and landing loads.",
        f"Bars {opt['grade']} (fy = {fy:.0f} ksc), clear cover {opt['cover'] * 100:.1f} cm; main bars along the run "
        f"(bottom, outer layer), sizes from {', '.join(opt['bars'])}, spacing {opt['s_min'] * 100:.0f} cm to "
        f"min({opt['s_max'] * 100:.0f} cm, 3t, 45 cm); distribution bars {opt['dist_bar']} across the width "
        "(temperature steel, <= 5t, 45 cm).",
        f"Top bars at both supports extend {opt['top_ext']:.2f} x clear span beyond the beam faces; bottom bars crossed "
        "at the knee (flight bars continued past the knee into the landing, landing bars into the flight, each by at "
        "least ld) (practice, ASSUMED).",
        "Not checked: deflection by calculation (minimum thickness rule only), vibration, the landing beam (see RC "
        "beam design), stair forms other than flights with a landing beam.",
    ]
    return out


def _design_type(name, members, opt, fy):
    it0 = max(members, key=lambda i: i["env"]["pos"][0])
    S0 = it0["S"]
    t, fc = it0["t"], it0["fc"]
    tc = t * 100
    cover = opt["cover"] * 100
    env = {}
    for it in members:
        for k, v in it["env"].items():
            if k not in env or v[0] > env[k][0]:
                env[k] = (v[0], v[1], it["S"].flight["id"])
    rho_t = RHO_TEMP[opt["grade"]]
    As_min = rho_t * 100 * tc
    smax_main = min(opt["s_max"] * 100, 3 * tc, 45.0)
    smax_dist = min(opt["s_max"] * 100, 5 * tc, 45.0)
    db0 = BARS[opt["bars"][0]][0]
    rebar, checks, flags = {}, [], []
    d_ = tc - cover - db0 / 2
    for _ in range(2):
        rebar = {}
        for key, q in (("bot", "pos"), ("top0", "neg0"), ("top1", "neg1")):
            Mu = env.get(q, (0.0, "", ""))[0]
            As_req = as_required(Mu * KGF_PER_KN * 100, 100.0, d_, fc, fy) if Mu > 0 else 0.0
            As_d = max(As_req, As_min) if (key == "bot" or Mu > 0) else As_min * 0.5
            nm, s, As = bars_per_m(As_d, opt, smax_main)
            rebar[key] = {"bar": nm, "s": s, "As": As, "As_req": As_req if math.isfinite(As_req) else None,
                          "As_min": As_min if key == "bot" or Mu > 0 else 0.0, "d": d_, "Mu": Mu,
                          "combo": env.get(q, (0, "", ""))[1], "where": env.get(q, (0, "", ""))[2]}
        d_new = tc - cover - BARS[rebar["bot"]["bar"]][0] / 2
        if abs(d_new - d_) < 1e-9:
            break
        d_ = d_new
    ab = BARS[opt["dist_bar"]][1]
    s_d = min(math.floor(ab * 100 / As_min / 2.5) * 2.5, smax_dist)
    rebar["dist"] = {"bar": opt["dist_bar"], "s": s_d, "As": ab * 100 / s_d, "As_min": As_min}
    lab = {"bot": "bottom (main, along the run)", "top0": "top at the floor beam", "top1": "top at the landing beam"}
    for key in ("bot", "top0", "top1"):
        rb = rebar[key]
        if rb["Mu"] > 0:
            a = rb["As"] * fy / (0.85 * fc * 100)
            phiMn = PHI_B * rb["As"] * fy * (rb["d"] - a / 2) / 100 / KGF_PER_KN
            checks.append(_chk(f"flexure_{key}", f"Flexure, {lab[key]}", "10.2", rb["Mu"], phiMn, "kN·m/m",
                               {"d (cm)": rb["d"], "As (cm²/m)": rb["As"], "As req (cm²/m)": rb["As_req"], "a (cm)": a,
                                "bars": f"{rb['bar']} @ {rb['s']:.1f} cm"}, rb["combo"], where=rb["where"]))
            checks.append(_chk(f"rho_max_{key}", f"Max. steel ratio, {lab[key]}", "10.3.3", rb["As"] / (100 * rb["d"]),
                               0.75 * rho_balanced(fc, fy), "ratio"))
        checks.append(_chk(f"spacing_{key}", f"Bar spacing, {lab[key]}", "7.6.5", rb["s"], smax_main, "cm"))
    checks.append(_chk("as_min", "Min. steel (shrinkage/temp.), main bars", "7.12", As_min, rebar["bot"]["As"], "cm²/m",
                       {"rho_t": rho_t, "t (cm)": tc}, ratio=As_min / rebar["bot"]["As"]))
    checks.append(_chk("as_min_dist", "Min. steel, distribution bars", "7.12", As_min, rebar["dist"]["As"], "cm²/m",
                       {"rho_t": rho_t}, ratio=As_min / rebar["dist"]["As"]))
    checks.append(_chk("spacing_dist", "Bar spacing, distribution bars", "7.12.2.2", s_d, smax_dist, "cm"))
    v = env.get("v")
    if v:
        phiVc = PHI_V * 0.53 * math.sqrt(fc) * 100 * rebar["bot"]["d"] / KGF_PER_KN
        checks.append(_chk("shear", "One-way shear at the support faces", "11.3.1.1", v[0], phiVc, "kN/m",
                           {"d (cm)": rebar["bot"]["d"], "at": "support face (conservative, not at d)"}, v[1], where=v[2]))
    ln = S0.Lr - S0.sup_beam[0] / 2 - S0.land_beam[0] / 2
    hmin = min_thickness("one-way", ln, 0, fy, 0)
    checks.append(_chk("thickness", "Minimum waist thickness (deflection not calculated)", "9.5.2.1 Table 9.5(a)", hmin, tc, "cm",
                       {"h min (cm)": hmin, "ln (m)": ln}, ratio=hmin / tc))
    checks.sort(key=lambda c: -c["ratio"])
    status = "ok" if checks[0]["ratio"] <= 1 + 1e-9 else "fail"
    if rebar["top0"]["Mu"] <= 0 or rebar["top1"]["Mu"] <= 0:
        flags.append({"level": "info", "text": "no negative moment at a support from the analysis: nominal top bars (half "
                      "the minimum steel) there (practice, ASSUMED)",
                      "text_th": "ไม่มีโมเมนต์ลบที่ขอบรองรับจากการวิเคราะห์: ใส่เหล็กบน ½ As,min (แนวปฏิบัติ สมมติ)"})
    if checks[0]["id"] == "thickness" and status == "fail":
        flags.append({"level": "warn", "text": f"waist {tc:.0f} cm is below the ACI table minimum {hmin:.1f} cm for a simply "
                      f"supported one-way slab of clear span {ln:.2f} m: use a thicker waist or check deflection by calculation",
                      "text_th": f"ความหนาท้องบันได {tc:.0f} ซม. น้อยกว่าค่าต่ำสุดตามตาราง ACI {hmin:.1f} ซม. (พื้นทางเดียวช่วงเดียว "
                      f"ช่วงว่าง {ln:.2f} ม.): เพิ่มความหนา หรือคำนวณการแอ่นตัว"})
    h = it0["hand"]
    fe: dict = {}                                 # largest FEM values of all flights of the type, as used in the design
    for it in members:
        for k, v in it["fem_env"].items():
            if k not in fe or v[0] > fe[k][0]:
                fe[k] = v
    comp = {"M_hand": h["M"][0], "combo": h["M"][1], "wf": h.get("wf"), "wl": h.get("wl"), "x": (h.get("ss") or {}).get("x"),
            "R0": (h.get("ss") or {}).get("R0"), "R1": (h.get("ss") or {}).get("R1"),
            "M_fem": fe.get("pos", (None,))[0], "neg0_fem": fe.get("neg0", (None,))[0], "neg1_fem": fe.get("neg1", (None,))[0],
            "V_hand": h["V"][0], "V_fem": fe.get("v", (None,))[0]}
    comp["N_fem"] = fe.get("N", (None,))[0]
    if comp["M_fem"] is not None and comp["M_hand"] > 0 and comp["M_fem"] < 0.7 * comp["M_hand"]:
        pct = comp["M_fem"] / comp["M_hand"] * 100
        nn = comp["N_fem"] or 0.0
        used = ("the hand value is used (option max)" if it0["source"] == "max" else
                "the design follows the FEM (option fem): review before relying on it")
        used_th = ("ใช้ค่าจากการคำนวณมือในการออกแบบ (ตัวเลือก max)" if it0["source"] == "max" else
                   "ออกแบบตาม FEM (ตัวเลือก fem) ควรตรวจสอบก่อนใช้")
        flags.append({"level": "warn" if it0["source"] == "fem" else "info",
                      "text": f"FEM positive moment is {pct:.0f}% of the simply supported hand value: in the FEM the flight "
                      f"also works as an inclined strut (axial compression up to {nn:.0f} kN/m) between the floor beam and "
                      "the landing, held horizontally by the landing beam and the columns at mid-height; cracking and "
                      f"flexible supports reduce this, and the usual design basis is the simply supported strip; {used}",
                      "text_th": f"โมเมนต์บวก FEM เท่ากับ {pct:.0f}% ของค่าคานช่วงเดียวจากการคำนวณมือ: ในแบบจำลอง ท้องบันได"
                      f"ทำงานเป็นค้ำเอียงด้วย (แรงอัดตามแนวบันไดสูงสุด {nn:.0f} kN/ม.) ระหว่างคานพื้นกับชานพัก โดยมีคานชานพักและเสา"
                      f"ช่วงกลางความสูงรับแรงผลักทางราบ การแตกร้าวและจุดรองรับที่ไม่แข็งทำให้ผลนี้ลดลง และวิธีออกแบบปกติคือ"
                      f"แผ่นพาดช่วงเดียว: {used_th}"})
    inf = S0.info or {}
    riser = inf.get("riser") or (abs(S0.dz) / inf["risers_per_flight"] if inf.get("risers_per_flight") else None)
    going = inf.get("going")
    g = {"name": name, "t": t, "fc": fc, "fy": fy, "grade": opt["grade"], "cover": cover, "status": status,
         "util": checks[0]["ratio"], "governing": checks[0], "checks": checks, "rebar": rebar, "flags": flags,
         "variants": sorted({"up" if it["S"].dz > 0 else "down" for it in members}, reverse=True),
         "members": [it["S"].flight["id"] for it in members], "labels": [it["S"].flight.get("label", "") for it in members],
         "source": it0["source"], "comparison": comp,
         "geometry": {"Lf": S0.Lf, "Ld": S0.Ld, "Lr": S0.Lr, "width": S0.width, "rise": abs(S0.dz), "angle": math.degrees(S0.theta),
                      "riser": riser, "going": going, "n_risers": inf.get("risers_per_flight"),
                      "sup_beam": S0.sup_beam[:2], "land_beam": S0.land_beam[:2]},
         "top_ext": opt["top_ext"], "demands": {k: {"value": v[0], "combo": v[1], "where": v[2]} for k, v in env.items()}}
    from .stair_draw import stair_figures
    g["figures"] = stair_figures(g)
    return g


__all__ = ["stair_design", "simply_supported", "find_stairs", "DEFAULTS"]
