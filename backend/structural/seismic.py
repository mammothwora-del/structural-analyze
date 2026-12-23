"""Seismic loads by the equivalent static (lateral force) method, for Thai practice (DPT 1301/1302-61, มยผ. 1301/1302-61).

    V = Cs · W,   Cs = Sa(T) · I / R   (at least 0.01)
    F_x = C_vx · V,   C_vx = w_x h_x^k / Σ w_i h_i^k,   k = 1 (T ≤ 0.5 s) … 2 (T ≥ 2.5 s), linear in between
    T_a = 0.02 H (concrete) or 0.03 H (steel); a period from the model is capped at 1.5 T_a

Hazard, two ways to give it (the numbers are always the user's, read from the standard; none is built in):
  * ``spectral``: Ss and S1 of the district (Table 1.4-1) with the site class: S_MS = Fa Ss, S_M1 = Fv S1,
    S_DS = 2/3 S_MS, S_D1 = 2/3 S_M1. Fa and Fv are the site factors of ASCE 7-05 Tables 11.4-1/-2, which DPT 1302 follows.
  * ``spectrum``: points (T, Sa) of a design spectrum, for example a Bangkok basin zone, used directly (no Fa, Fv, 2/3).

What was checked against published use of the standard: V, Cs, the 0.01 floor, T = 0.02H / 0.03H and k (NCCE27 paper STR37),
and Fa, Fv and the 2/3 factor for Chiang Mai (NCCE26 paper STR16). The standard itself could not be opened here, so R, Ω0,
Cd (ASCE 7-05 Table 12.2-1), the drift limits (ASCE 7-05 Table 12.12-1), the design category limits (Tables 11.6-1/-2), the
1.5 T_a cap and the vertical term 0.2 S_DS D are labelled as ASCE 7-05 values to compare with the DPT text.

Weight: every dead and superimposed dead case of the model (self-weight included) plus a chosen share of the live load,
lumped at the nodes above the ground level and grouped by storey. The storey force is shared between the nodes of the
storey in proportion to the weight they carry, tilted linearly so that its resultant passes through the centre of mass
moved by the accidental eccentricity (5 % of the plan width). No rigid diaphragm is assumed.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from fastapi import APIRouter

from .api_util import api_errors
from .generator import COMBOS
from .mesh import build_fe_model
from .slabs import expand_area_loads
from .solver import DOF, FrameModel, MemberLoadLocal, ModelError

router = APIRouter()
G = 9.80665

_SS = (0.25, 0.5, 0.75, 1.0, 1.25)
_FA = {"A": (0.8,) * 5, "B": (1.0,) * 5, "C": (1.2, 1.2, 1.1, 1.0, 1.0), "D": (1.6, 1.4, 1.2, 1.1, 1.0), "E": (2.5, 1.7, 1.2, 0.9, 0.9)}
_S1 = (0.1, 0.2, 0.3, 0.4, 0.5)
_FV = {"A": (0.8,) * 5, "B": (1.0,) * 5, "C": (1.7, 1.6, 1.5, 1.4, 1.3), "D": (2.4, 2.0, 1.8, 1.6, 1.5), "E": (3.5, 3.2, 2.8, 2.4, 2.4)}

# R, Ω0, Cd: ASCE 7-05 Table 12.2-1 (starting values, editable)
SYSTEMS = {
    "rc_omrf": ("RC ordinary moment frame (ความเหนียวธรรมดา)", 3.0, 3.0, 2.5, "concrete"),
    "rc_imrf": ("RC intermediate moment frame (ความเหนียวจำกัด)", 5.0, 3.0, 4.5, "concrete"),
    "rc_smrf": ("RC special moment frame (ความเหนียวพิเศษ)", 8.0, 3.0, 5.5, "concrete"),
    "rc_wall": ("RC ordinary shear walls, building frame", 5.0, 2.5, 4.5, "concrete"),
    "steel_omrf": ("Steel ordinary moment frame", 3.5, 3.0, 3.0, "steel"),
    "steel_ocbf": ("Steel ordinary concentrically braced frame", 3.25, 2.0, 3.25, "steel"),
    "steel_none": ("Steel, not detailed for seismic", 3.0, 3.0, 3.0, "steel"),
}
DEFAULTS = {
    "mode": "spectral", "Ss": None, "S1": None, "site_class": "D", "spectrum": [], "SDS": None,
    "I": 1.0, "system": "auto", "R": None, "omega0": None, "Cd": None,
    "period": "approx",            # approx | analysis | a number (s)
    "period_type": "auto",         # concrete (0.02 H) | steel (0.03 H)
    "ground_z": None, "live_share": 0.0, "torsion": True, "vertical": True, "orthogonal": False,
    "drift_limit": 0.020, "drift_stiffness": None, "replace": True, "location": "",
}


def site_factors(Ss: float, S1: float, site: str) -> tuple[float, float]:
    if site not in _FA:
        raise ValueError("Site class must be A to E (class F needs a site-specific study)")
    return float(np.interp(Ss, _SS, _FA[site])), float(np.interp(S1, _S1, _FV[site]))


def design_sa(T: float, SDS: float, SD1: float) -> float:
    """Design spectral acceleration (g) for the static method: flat at S_DS, then S_D1 / T. Where S_D1 > S_DS the curve
    rises linearly from S_DS at 0.2 s to S_D1 at 1.0 s first."""
    if SD1 > SDS:
        return SDS if T <= 0.2 else SDS + (SD1 - SDS) * (T - 0.2) / 0.8 if T <= 1.0 else SD1 / T
    return SDS if T <= SD1 / SDS else SD1 / T


def spectrum_sa(T: float, pts: list) -> float:
    ts, sa = zip(*pts)
    return float(sa[-1] * ts[-1] / T) if T > ts[-1] else float(np.interp(T, ts, sa))


def k_exponent(T: float) -> float:
    return float(min(2.0, max(1.0, 1.0 + (T - 0.5) / 2.0)))


def design_category(SDS: float, SD1: float, importance: float) -> str:
    """ASCE 7-05 Tables 11.6-1 and 11.6-2 (DPT letters ก ข ค ง)."""
    hi = importance >= 1.5
    a = ("A" if SDS < 0.167 else ("C" if hi else "B") if SDS < 0.33 else ("D" if hi else "C") if SDS < 0.5 else "D")
    b = ("A" if SD1 < 0.067 else ("C" if hi else "B") if SD1 < 0.133 else ("D" if hi else "C") if SD1 < 0.2 else "D")
    return max(a, b)


def _fe(model: dict):
    shells = model.get("settings", {}).get("slab_model") == "shell" and bool(model.get("slabs"))
    am = copy.deepcopy(model) if shells else expand_area_loads(model)[0]
    try:
        fe, _, _ = build_fe_model(am, shells)
    except ValueError as exc:
        raise ModelError(str(exc)) from exc
    return FrameModel(fe)


def node_weights(model: dict, live_share: float = 0.0) -> dict[str, float]:
    """Weight (kN) lumped at every model node: statically equivalent nodal forces of the dead and SDL cases (and
    ``live_share`` of the live cases). Weight at a slab mesh node goes to the nearest model node of the same height."""
    fm = _fe(model)
    F = np.zeros(fm.ndof)
    for c in model.get("load_cases", []):
        s = 1.0 if c.get("type") in ("dead", "sdl") or c.get("self_weight") else live_share if c.get("type") in ("live", "roof_live") else 0.0
        if not s:
            continue
        f, member, _ = fm._case_loads(c["id"])
        f = f.copy()
        for k, mlo in member.items():
            e = fm.elements[k]
            f[e["dofs"]] += e["T"].T @ _lump(mlo, e["L"])
        F += s * f
    W = {n: -float(F[DOF * k + 2]) for n, k in fm.nidx.items()}
    own = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"] if n["id"] in W}
    ids = list(own)
    P = np.array([own[n] for n in ids])
    out = {n: W[n] for n in ids}
    for n, w in W.items():
        if n in own or abs(w) < 1e-12:
            continue
        p = fm.node_xyz[n]
        # nearest in plan among the nodes at (almost) the same height, otherwise nearest in space
        d = np.hypot(P[:, 0] - p[0], P[:, 1] - p[1]) + 1e3 * (np.abs(P[:, 2] - p[2]) > 0.05) + np.abs(P[:, 2] - p[2])
        out[ids[int(np.argmin(d))]] += w
    return out


def _lump(mlo: MemberLoadLocal, L: float) -> np.ndarray:
    """End forces statically equivalent to the member loads (no end moments), local axes, as nodal loads."""
    f = np.zeros(12)
    for a, b, qa, qb in mlo.dist:
        q = (np.asarray(qa) + np.asarray(qb)) / 2 * (b - a)
        first = ((np.asarray(qa) * (2 * a + b) + np.asarray(qb) * (a + 2 * b)) / 6) * (b - a)       # ∫ q x dx
        f[6:9] += first / L
        f[0:3] += q - first / L
    for a, P in mlo.point:
        f[6:9] += np.asarray(P) * a / L
        f[0:3] += np.asarray(P) * (1 - a / L)
    return f


def _params(model: dict, params: dict | None) -> dict:
    p = {**DEFAULTS, **{k: v for k, v in (params or {}).items() if k in DEFAULTS}}
    mats = model.get("materials") or {}
    from .sections import MATERIALS
    kinds = {{**MATERIALS, **mats}.get(model["sections"][e["section"]].get("material", ""), {}).get("kind")
             for e in model["elements"] if e["type"] == "column"}
    kind = "steel" if kinds == {"steel"} else "concrete"
    if p["system"] in ("auto", None, ""):
        p["system"] = "steel_none" if kind == "steel" else "rc_omrf"
    if p["system"] not in SYSTEMS:
        raise ValueError(f"unknown structural system '{p['system']}'")
    _, R, om, cd, skind = SYSTEMS[p["system"]]
    p["R"], p["omega0"], p["Cd"] = float(p["R"] or R), float(p["omega0"] or om), float(p["Cd"] or cd)
    if p["period_type"] not in ("concrete", "steel"):
        p["period_type"] = skind
    if p["drift_stiffness"] in (None, ""):
        p["drift_stiffness"] = 0.5 if skind == "concrete" else 1.0
    for k in ("R", "I", "drift_limit", "drift_stiffness"):
        p[k] = float(p[k])
        if p[k] <= 0:
            raise ValueError(f"{k} must be larger than 0")
    p["live_share"] = min(1.0, max(0.0, float(p["live_share"] or 0)))
    if p["mode"] == "spectral":
        if not p["Ss"] or not p["S1"]:
            raise ValueError("give Ss and S1 of the district (DPT 1301/1302-61 Table 1.4-1)")
        p["Ss"], p["S1"] = float(p["Ss"]), float(p["S1"])
        if not (0 < p["Ss"] <= 3 and 0 < p["S1"] <= 3):
            raise ValueError("Ss and S1 are in g (for example 0.963 and 0.248)")
    elif p["mode"] == "spectrum":
        pts = sorted((float(a), float(b)) for a, b in p["spectrum"] or [])
        if len(pts) < 2 or any(b <= 0 or a < 0 for a, b in pts) or len({a for a, _ in pts}) != len(pts):
            raise ValueError("give at least two points (period in s, Sa in g) of the design spectrum")
        p["spectrum"] = [list(t) for t in pts]
    else:
        raise ValueError("mode must be 'spectral' or 'spectrum'")
    return p


def _storeys(model: dict, w: dict, p: dict):
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    sup = [xyz[s["node"]][2] for s in model.get("supports", []) if s["node"] in xyz]
    if not sup:
        raise ValueError("the model has no supports")
    levels = sorted({round(float(v["z"]), 4) for v in (model.get("grid") or {}).get("levels", [])})
    if not levels:
        levels = sorted({round(float(max(xyz[e["i"]][2], xyz[e["j"]][2])), 4) for e in model["elements"] if e["type"] == "column"})
    if p["ground_z"] in (None, ""):
        gen = model.get("generator") or {}
        depth = float(gen.get("footing_depth") or 0.0) if gen.get("type") == "house" else 0.0     # house: z = 0 is the footing
        p["ground_z"] = depth or (0.0 if min(sup) < -1e-6 and any(abs(v) < 1e-3 for v in levels) else float(min(sup)))
    z0 = p["ground_z"] = float(p["ground_z"])
    ups = [z for z in levels if z > z0 + 0.05]
    if not ups:
        raise ValueError("no level above the ground was found")
    groups: dict[float, list[str]] = {z: [] for z in ups}
    low = 0.0
    for n, wt in w.items():
        z = float(xyz[n][2])
        if z <= z0 + 0.05:
            low += wt
            continue
        groups[min(ups, key=lambda v: abs(v - z))].append(n)
    out = []
    for z in ups:
        ids = [n for n in groups[z] if w[n] > 1e-9]
        W = sum(w[n] for n in ids)
        if W <= 0:
            continue
        c = sum(w[n] * xyz[n] for n in ids) / W
        P = np.array([xyz[n] for n in ids])
        out.append({"z": z, "nodes": ids, "W": W, "cm": c, "h": float(c[2]) - z0, "lo": P.min(axis=0), "hi": P.max(axis=0)})
    if not out:
        raise ValueError("the model has no weight above the ground: check the dead load cases")
    top = max(float(xyz[n][2]) for s in out for n in s["nodes"])
    return out, xyz, top - z0, low


def _share(st: dict, w: dict, xyz: dict, F: float, axis: int, ecc: float) -> dict[str, float]:
    """Storey force F along ``axis`` shared by weight, tilted so its resultant is ``ecc`` away from the centre of mass."""
    o = 1 - axis
    s = np.array([w[n] / st["W"] for n in st["nodes"]])
    d = np.array([xyz[n][o] for n in st["nodes"]]) - st["cm"][o]
    I2 = float((s * d * d).sum())
    f = s * (1 + (ecc / I2 * d if I2 > 1e-9 else 0.0))
    return {n: float(F * v) for n, v in zip(st["nodes"], f)}


def generate_seismic(model: dict, params: dict | None = None) -> dict:
    """Return {"model": model with the seismic cases, loads and combinations, "summary": {...}}."""
    from .analysis import analyze
    p = _params(model, params)
    m = copy.deepcopy(model)
    old = {c["id"] for c in m.get("load_cases", []) if c.get("type") == "seismic"} if p["replace"] else set()
    m["load_cases"] = [c for c in m.get("load_cases", []) if c["id"] not in old]
    m["loads"] = [l for l in m.get("loads", []) if l.get("case") not in old]
    m["combinations"] = [c for c in m.get("combinations", []) if not old & set(c.get("factors", {}))]

    w = node_weights(m, p["live_share"])
    st, xyz, H, low = _storeys(m, w, p)
    W = sum(s["W"] for s in st)

    if p["mode"] == "spectral":
        Fa, Fv = site_factors(p["Ss"], p["S1"], p["site_class"])
        SDS, SD1 = 2 / 3 * Fa * p["Ss"], 2 / 3 * Fv * p["S1"]
        sa = lambda T: design_sa(T, SDS, SD1)                       # noqa: E731
    else:
        Fa = Fv = None
        sa = lambda T: spectrum_sa(T, p["spectrum"])                # noqa: E731
        SDS, SD1 = float(p["SDS"] or sa(0.2)), sa(1.0)
    cat = design_category(SDS, SD1, p["I"])

    Ta = (0.02 if p["period_type"] == "concrete" else 0.03) * H

    def forces(T):
        Cs = max(sa(T) * p["I"] / p["R"], 0.01)
        k = k_exponent(T)
        den = sum(s["W"] * s["h"] ** k for s in st)
        return Cs, k, [Cs * W * s["W"] * s["h"] ** k / den for s in st]

    # period of the model by Rayleigh's method, from the static deflections under the storey forces
    _, _, F0 = forces(Ta)
    unit = {}
    for ax, cid in ((0, "_EX"), (1, "_EY")):
        fs = {}
        for s, F in zip(st, F0):
            fs.update(_share(s, w, xyz, F, ax, 0.0))
        unit[cid] = fs
    T_model: list[float | None] = [None, None]
    want = p["period"]
    if want == "analysis":
        r = analyze(_with_cases(m, unit, only=True))
        for ax, cid in ((0, "_EX"), (1, "_EY")):
            d = r["cases"][cid]["displacements"]
            num = sum(w[n] * d[n][ax] ** 2 for n in unit[cid])
            den = sum(unit[cid][n] * d[n][ax] for n in unit[cid])
            T_model[ax] = 2 * math.pi * math.sqrt(num / (G * den)) if den > 0 else None
        T = [min(t or Ta, 1.5 * Ta) for t in T_model]
    elif want in ("approx", None, ""):
        T = [Ta, Ta]
    else:
        T = [min(float(want), 1.5 * Ta)] * 2
        if T[0] <= 0:
            raise ValueError("the period must be larger than 0")

    dirs, new_cases, applied = [], [], {}
    for ax, name in ((0, "X"), (1, "Y")):
        Cs, k, Fx = forces(T[ax])
        dirs.append({"dir": name, "T": T[ax], "T_model": T_model[ax], "Sa": sa(T[ax]), "Cs": Cs, "k": k, "V": Cs * W, "F": Fx})
        for tag, sg in ((("1", 1.0), ("2", -1.0)) if p["torsion"] else (("", 0.0),)):
            cid = f"E{name}{tag}"
            fs: dict[str, float] = {}
            for s, F in zip(st, Fx):
                width = float(s["hi"][1 - ax] - s["lo"][1 - ax])
                fs.update(_share(s, w, xyz, F, ax, sg * 0.05 * width))
            applied[cid] = fs
            new_cases.append({"id": cid, "name": f"Seismic {name} (DPT 1301/1302, Cs = {Cs:.4f}"
                              + (f", eccentricity {'+' if sg > 0 else '−'}5 %" if sg else "") + ")", "type": "seismic"})
    clash = {c["id"] for c in m["load_cases"]} & set(applied)
    if clash:
        raise ValueError(f"load case ids {', '.join(sorted(clash))} already exist; tick 'replace' or rename them")
    m["load_cases"] += new_cases
    for cid, fs in applied.items():
        ax = 0 if cid[1] == "X" else 1
        m["loads"] += [{"case": cid, "kind": "nodal", "node": n, "values": [f if a == ax else 0.0 for a in range(6)],
                        "label": "Seismic storey force"} for n, f in fs.items() if abs(f) > 1e-9]

    # combinations: every seismic combination of the standard, for both signs of every case
    std = m.get("settings", {}).get("standard", "EN1990")
    present = {c["id"] for c in m["load_cases"]}
    lives = [c["id"] for c in m["load_cases"] if c.get("type") in ("live", "roof_live")]
    deads = [c["id"] for c in m["load_cases"] if c.get("type") in ("dead", "sdl") or c.get("self_weight")]
    v = 0.2 * SDS if p["vertical"] else 0.0
    n_combo = 0
    for tid, tname, fac in COMBOS.get(std, COMBOS["EN1990"]):
        if "EX" not in fac:
            continue
        fd = fac.get("DL", 1.0)
        fd += v if fd > 0.95 else -v
        base = {**{c: round(fd, 4) for c in deads}, **({c: fac["LL"] for c in lives} if "LL" in fac else {})}
        for cid in applied:
            other = [c for c in applied if c[1] != cid[1]][:1]
            for s1, t1 in ((1, "+"), (-1, "−")):
                for s2 in ((1, -1) if p["orthogonal"] else (0,)):
                    f = {**base, cid: s1 * fac["EX"]}
                    nm = f"{t1}{cid}"
                    if s2:
                        f[other[0]] = round(0.3 * s2 * fac["EX"], 4)
                        nm += f"{'+' if s2 > 0 else '−'}0.3{other[0]}"
                    ident = f"{tid}{t1.replace('−', '-')}{cid}" + (f"{'p' if s2 > 0 else 'n'}" if s2 else "")
                    m["combinations"].append({"id": ident, "name": f"{tname} [E = {nm}]", "factors": {k: q for k, q in f.items() if k in present}})
                    n_combo += 1

    drift = _drift(m, applied, p, xyz, analyze)
    storeys = [{"z": s["z"], "h": s["h"], "W": s["W"], "cm": [float(s["cm"][0]), float(s["cm"][1])],
                "Fx": dirs[0]["F"][i], "Fy": dirs[1]["F"][i]} for i, s in enumerate(st)]
    R_i = p["R"] / p["I"]
    notes = [
        "Equivalent static method: V = Cs·W, Cs = Sa·I/R ≥ 0.01, T = "
        + (f"{0.02 if p['period_type'] == 'concrete' else 0.03}·H" if want in ("approx", None, "") else "from the model (Rayleigh), at most 1.5·Ta" if want == "analysis" else "given, at most 1.5·Ta") + ".",
        ("Ss and S1 are your input: read them from DPT 1301/1302-61 Table 1.4-1 for the district. Fa and Fv: ASCE 7-05 tables, which the standard follows."
         if p["mode"] == "spectral" else "The design spectrum is your input (for example the Bangkok basin zone of the site); it is used without Fa, Fv or the 2/3 factor."),
        "R, Ω0, Cd, the drift limit, the design category and the vertical term 0.2·S_DS·D are ASCE 7-05 values: compare them with the tables of the DPT text for the project.",
        f"Seismic weight: dead and superimposed dead cases{f' + {p['live_share']:.0%} of the live load' if p['live_share'] else ''} above z = {p['ground_z']:g} m. Add 25 % of the live load for storage.",
        "Storey forces are shared by nodal weight, with the resultant "
        + ("5 % of the plan width away from the centre of mass (accidental torsion, not amplified). " if p["torsion"] else "at the centre of mass (accidental torsion is off). ") + "No rigid diaphragm is assumed.",
        "ASSUMED for the drift check: "
        + (f"stiffness × {p['drift_stiffness']:g} for cracked concrete. " if p["drift_stiffness"] != 1 else "gross stiffness. ") + "δ = Cd·δe/I.",
        "Not included: capacity design and ductile detailing (hoops, joints, strong column), Ω0 load combinations, irregularity limits of the static method, soil liquefaction, and non-structural parts.",
    ]
    if cat == "A":
        notes.insert(0, "Design category A (ก): the standard asks for only a small notional lateral force; the forces here are larger than needed or equal.")
    m["notes"] = [n for n in m.get("notes", []) if not n.startswith("Seismic:")] + [
        f"Seismic: DPT 1301/1302-61 static method, Cs = {dirs[0]['Cs']:.4f} (X) / {dirs[1]['Cs']:.4f} (Y), W = {W:.0f} kN."]
    summary = {"params": p, "system_name": SYSTEMS[p["system"]][0], "Fa": Fa, "Fv": Fv, "SDS": SDS, "SD1": SD1, "category": cat,
               "H": H, "Ta": Ta, "W": W, "W_below": low, "R_over_I": R_i, "dirs": dirs, "storeys": storeys, "drift": drift, "cases": [c["id"] for c in new_cases],
               "n_combinations": n_combo, "removed_cases": sorted(old), "notes": notes}
    m["seismic"] = {k: summary[k] for k in ("params", "system_name", "Fa", "Fv", "SDS", "SD1", "category", "H", "Ta", "W", "dirs", "storeys", "drift")}
    return {"model": m, "summary": summary}


def _with_cases(model: dict, cases: dict, only: bool = False) -> dict:
    """The model with nodal cases {id: {node: force}}; the axis comes from the second last letter of X / Y in the id."""
    m = dict(model)
    m["load_cases"] = ([] if only else list(model["load_cases"])) + [{"id": c, "name": c, "type": "seismic"} for c in cases]
    m["loads"] = ([] if only else list(model["loads"])) + [
        {"case": c, "kind": "nodal", "node": n, "values": [f if a == (0 if "X" in c else 1) else 0.0 for a in range(6)]}
        for c, fs in cases.items() for n, f in fs.items()]
    m["combinations"] = []
    return m


def _drift(m: dict, applied: dict, p: dict, xyz: dict, analyze) -> list[dict]:
    r = analyze(_with_cases(m, applied, only=True))
    if not r["ok"]:
        raise ValueError("the structure is not stable under horizontal load (see the analysis warnings): add bracing or frames first")
    worst: dict[tuple, dict] = {}
    for e in m["elements"]:
        if e["type"] != "column":
            continue
        a, b = sorted((e["i"], e["j"]), key=lambda n: xyz[n][2])
        h = float(xyz[b][2] - xyz[a][2])
        if h < 0.5 or xyz[b][2] <= p["ground_z"] + 0.05:
            continue
        for cid in applied:
            ax = 0 if cid[1] == "X" else 1
            d = r["cases"][cid]["displacements"]
            de = abs(d[b][ax] - d[a][ax])
            D = p["Cd"] * de / p["I"] / p["drift_stiffness"]
            key = (round(float(xyz[b][2]), 3), "XY"[ax])
            if key not in worst or D / h > worst[key]["ratio"]:
                worst[key] = {"z": key[0], "dir": key[1], "element": e["id"], "case": cid, "h": h, "elastic": de, "drift": D,
                              "ratio": D / h, "limit": p["drift_limit"], "util": D / h / p["drift_limit"]}
    return [worst[k] for k in sorted(worst)]


@router.post("/api/loads/seismic")
def run_seismic(req: dict):
    """{"model": {...}, "params": {see DEFAULTS}} -> {"model", "summary"}: equivalent static seismic cases and combinations."""
    from .analysis import _r
    with api_errors("Seismic loads"):
        return _r(generate_seismic(req["model"], req.get("params") or {}))


@router.get("/api/loads/seismic/systems")
def seismic_systems():
    return {k: {"name": v[0], "R": v[1], "omega0": v[2], "Cd": v[3], "kind": v[4]} for k, v in SYSTEMS.items()}


__all__ = ["generate_seismic", "node_weights", "design_sa", "spectrum_sa", "site_factors", "k_exponent", "design_category", "SYSTEMS", "router"]
