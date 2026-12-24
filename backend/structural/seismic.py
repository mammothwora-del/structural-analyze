"""Seismic loads by the equivalent static method of DPT 1301/1302-61 (มยผ. 1301/1302-61), chapters 1 to 3.

    V = Cs · W,   Cs = Sa(T) · I / R   (at least 0.01)                                                          cl. 3.2
    F_x = C_vx · V,   C_vx = w_x h_x^k / Σ w_i h_i^k,   k = 1 (T ≤ 0.5 s) … 2 (T ≥ 2.5 s), linear in between     cl. 3.4
    T_a = 0.02 H (concrete) or 0.03 H (steel); a period from the model is capped at 1.5 T_a                      cl. 3.3

Hazard, three ways to give it:
  * ``spectral``: Ss and S1 of the district (Table 1.4-1, in ``seismic_hazard.json``, or typed) with the site class:
    S_MS = Fa Ss, S_M1 = Fv S1, S_DS = 2/3 S_MS, S_D1 = 2/3 S_M1 (Tables 1.4-2, 1.4-3; Figures 1.4-1, 1.4-2).
  * ``basin``: one of the ten zones of the Bangkok basin (Tables 1.4-4 and 1.4-5), used directly, linear between the periods.
  * ``spectrum``: points (T, Sa) typed by the user, used as they are.

Damping (cl. 1.4): 5 % for concrete up to 60 m; 2.5 % for steel and for concrete above 60 m. For 2.5 % the national spectrum is
divided by 0.85 (cl. 1.4.5.1). The standard gives a lower value below T0 for the dynamic curve; here the flat part is kept from T = 0,
which is not smaller. The design category always uses the 5 % values (cl. 1.6).

Rules applied from chapter 2 and 3: systems allowed per design category (Table 2.3-1), + 40 % seismic force for strength where cl. 2.3.1.2
asks for it, combinations of cl. 2.5.2, 100 % + 30 % in category ง (cl. 2.6), where the static method may be used (Table 2.7-1, only the
torsional irregularity is evaluated), cracked stiffness (cl. 2.8.3), drift limits (Table 2.11-1), torsional irregularity and
its amplification A_x (cl. 2.4.2.1, 3.5.3), P-Delta coefficient θ (cl. 3.8).

Weight: every dead and superimposed dead case of the model (self-weight included) plus a chosen share of the live load,
lumped at the nodes above the ground level and grouped by storey. The storey force is shared between the nodes of the
storey in proportion to the weight they carry, tilted linearly so that its resultant passes through the centre of mass
moved by the accidental eccentricity (5 % of the plan width). No rigid diaphragm is assumed.
"""
from __future__ import annotations

import copy
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter

from .api_util import api_errors
from .generator import COMBOS
from .mesh import build_fe_model
from .sections import MATERIALS, section_properties
from .slabs import expand_area_loads
from .solver import DOF, FrameModel, MemberLoadLocal, ModelError

router = APIRouter()
G = 9.80665
VERSION = 2                       # of the method: seismic cases made with another one are reported as out of date

_SS = (0.25, 0.5, 0.75, 1.0, 1.25)
_FA = {"A": (0.8,) * 5, "B": (1.0,) * 5, "C": (1.2, 1.2, 1.1, 1.0, 1.0), "D": (1.6, 1.4, 1.2, 1.1, 1.0), "E": (2.5, 1.7, 1.2, 0.9, 0.9)}
_S1 = (0.1, 0.2, 0.3, 0.4, 0.5)
_FV = {"A": (0.8,) * 5, "B": (1.0,) * 5, "C": (1.7, 1.6, 1.5, 1.4, 1.3), "D": (2.4, 2.0, 1.8, 1.6, 1.5), "E": (3.5, 3.2, 2.8, 2.4, 2.4)}

# Table 2.3-1 (precast walls left out: cl. 2.3.1.3): name, R, Ω0, Cd, material of the frame, use in design categories ข ค ง
# (y allowed, n not allowed, * allowed up to the height that follows with 1.4 E for strength: cl. 2.3.1.2)
SYSTEMS = {
    "rc_omrf": ("RC ordinary moment frame (โครงต้านแรงดัด คสล. แบบธรรมดา)", 3.0, 3.0, 2.5, "concrete", "ynn", None),
    "rc_imrf": ("RC limited-ductility / intermediate moment frame (ความเหนียวจำกัด)", 5.0, 3.0, 4.5, "concrete", "yy*", 40.0),
    "rc_smrf": ("RC special moment frame (ความเหนียวพิเศษ)", 8.0, 3.0, 5.5, "concrete", "yyy", None),
    "rc_wall": ("RC ordinary shear walls, building frame (กำแพงแบบธรรมดา)", 5.0, 2.5, 4.5, "concrete", "yy*", 60.0),
    "rc_wall_special": ("RC special shear walls, building frame", 6.0, 2.5, 5.0, "concrete", "yyy", None),
    "rc_bearing": ("RC ordinary bearing walls (ระบบกำแพงรับน้ำหนัก)", 4.0, 2.5, 4.0, "concrete", "yy*", 60.0),
    "rc_bearing_special": ("RC special bearing walls", 5.0, 2.5, 5.0, "concrete", "yyy", None),
    "rc_interactive": ("RC ordinary frame + ordinary walls, interactive (ระบบปฏิสัมพันธ์)", 4.5, 2.5, 4.0, "concrete", "ynn", None),
    "dual_im_ow": ("Dual: limited-ductility frame + RC ordinary walls", 5.5, 2.5, 4.5, "concrete", "yy*", 40.0),
    "dual_im_sw": ("Dual: limited-ductility frame + RC special walls", 6.5, 2.5, 5.0, "concrete", "yyy", None),
    "dual_sp_ow": ("Dual: special frame + RC ordinary walls", 6.0, 2.5, 5.0, "concrete", "yy*", 60.0),
    "dual_sp_sw": ("Dual: special frame + RC special walls", 7.0, 2.5, 5.5, "concrete", "yyy", None),
    "steel_none": ("Steel, not detailed for seismic (โครงเหล็กที่ไม่มีรายละเอียดรับแผ่นดินไหว)", 3.0, 3.0, 3.0, "steel", "yyn", None),
    "steel_omrf": ("Steel ordinary moment frame (โครงต้านแรงดัดเหล็กธรรมดา)", 3.5, 3.0, 3.0, "steel", "yyn", None),
    "steel_imrf": ("Steel intermediate moment frame", 4.5, 3.0, 4.0, "steel", "yy*", 40.0),
    "steel_smrf": ("Steel special moment frame", 8.0, 3.0, 5.5, "steel", "yyy", None),
    "steel_stmf": ("Steel special truss moment frame (โครงถักต้านแรงดัด)", 7.0, 3.0, 5.5, "steel", "yyy", None),
    "steel_ocbf": ("Steel ordinary concentrically braced frame (โครงแกงแนงธรรมดา)", 3.5, 2.0, 3.5, "steel", "yyn", None),
    "steel_scbf": ("Steel special concentrically braced frame", 6.0, 2.0, 5.0, "steel", "yyy", None),
    "steel_ebf_m": ("Steel eccentrically braced frame, moment connections", 8.0, 2.0, 4.0, "steel", "yyy", None),
    "steel_ebf": ("Steel eccentrically braced frame, shear connections", 7.0, 2.0, 4.0, "steel", "yyy", None),
}
TH_CAT = {"A": "ก", "B": "ข", "C": "ค", "D": "ง"}
OVER = 1.4                        # cl. 2.3.1.2

# Tables 1.4-4 (2.5 % damping) and 1.4-5 (5 %): design Sa (g) of the zones of the Bangkok basin for the static method
BASIN_T = (0.01, 0.2, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
BASIN = {
    2.5: {1: (.451, .451, .451, .233, .110, .053, .042, .031, .029), 2: (.439, .439, .439, .249, .196, .108, .058, .038, .030),
          3: (.320, .320, .320, .353, .217, .109, .064, .044, .034), 4: (.330, .330, .330, .264, .218, .100, .039, .029, .027),
          5: (.220, .220, .220, .250, .223, .126, .067, .047, .038), 6: (.340, .340, .340, .198, .207, .093, .053, .040, .035),
          7: (.291, .291, .291, .231, .177, .103, .064, .046, .040), 8: (.210, .210, .210, .097, .055, .033, .018, .012, .011),
          9: (.269, .269, .269, .194, .144, .061, .026, .017, .013), 10: (.225, .225, .225, .059, .047, .031, .017, .012, .010)},
    5.0: {1: (.360, .360, .360, .181, .085, .041, .034, .024, .022), 2: (.352, .352, .352, .193, .151, .084, .047, .030, .024),
          3: (.262, .262, .262, .265, .166, .085, .052, .035, .026), 4: (.287, .287, .287, .207, .163, .078, .032, .023, .020),
          5: (.191, .191, .191, .199, .168, .094, .053, .037, .028), 6: (.272, .272, .272, .154, .150, .077, .042, .031, .026),
          7: (.246, .246, .246, .181, .132, .084, .051, .036, .030), 8: (.162, .162, .162, .075, .041, .025, .015, .010, .008),
          9: (.214, .214, .214, .156, .107, .048, .022, .014, .011), 10: (.179, .179, .179, .049, .035, .023, .014, .010, .008)},
}
CRACKED = {"beam": 0.35, "column": 0.70, "wall": 0.35, "slab": 0.25}       # cl. 2.8.3, share of the gross I (walls: cracked)

DEFAULTS = {
    "mode": "spectral", "province": "", "district": "", "zone": None, "Ss": None, "S1": None, "site_class": "D", "spectrum": [], "SDS": None,
    "I": 1.0, "system": "auto", "R": None, "omega0": None, "Cd": None,
    "damping": "auto",             # auto | 5 | 2.5 (% of critical)
    "period": "approx",            # approx | analysis | a number (s)
    "period_type": "auto",         # concrete (0.02 H) | steel (0.03 H)
    "ground_z": None, "live_share": 0.0, "torsion": True,
    "vertical": None,              # None: only with the ASCE 7 combinations (DPT 1301/1302-61 has no vertical term)
    "orthogonal": None,            # None: in design category ง
    "drift_limit": None,           # None: Table 2.11-1 "all other structures"
    "drift_stiffness": None,       # None: cl. 2.8.3 per member; a number: one factor for everything
    "replace": True, "location": "",
}


@lru_cache(maxsize=1)
def hazard_table() -> dict:
    """{"source", "districts": {province: {district: [Ss, S1]}}, "basin": {province: {district: zone}}}"""
    return json.loads((Path(__file__).parent / "seismic_hazard.json").read_text(encoding="utf-8"))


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


def category_letters(SDS: float, SD1: float, importance: float) -> tuple[str, str]:
    """Design category by Table 1.6-1 (S_DS) and by Table 1.6-2 (S_D1): A, B, C, D for ก ข ค ง."""
    hi = importance >= 1.5
    a = ("A" if SDS < 0.167 else ("C" if hi else "B") if SDS < 0.33 else ("D" if hi else "C") if SDS < 0.5 else "D")
    b = ("A" if SD1 < 0.067 else ("C" if hi else "B") if SD1 < 0.133 else ("D" if hi else "C") if SD1 < 0.2 else "D")
    return a, b


def design_category(SDS: float, SD1: float, importance: float, Ta: float | None = None, basin: bool = False) -> str:
    """cl. 1.6: the more severe of the two tables. With T_a < 0.8 Ts only Table 1.6-1 is needed; in the Bangkok basin Table 1.6-1 for
    T_a ≤ 0.5 s and Table 1.6-2 above."""
    a, b = category_letters(SDS, SD1, importance)
    if Ta is None:
        return max(a, b)
    if basin:
        return a if Ta <= 0.5 else b
    return a if Ta < 0.8 * corner_period(SDS, SD1) else max(a, b)


def corner_period(SDS: float, SD1: float) -> float:
    return SD1 / SDS if SD1 <= SDS else 1.0


def basin_sa(T: float, zone: int, damping: float) -> float:
    return spectrum_sa(T, list(zip(BASIN_T, BASIN[damping][zone])))


def drift_limit(importance: float) -> float:
    """Table 2.11-1, all other structures: 0.020, 0.015 and 0.010 of the storey height for importance I-II, III and IV."""
    return 0.010 if importance >= 1.5 else 0.015 if importance >= 1.25 else 0.020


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


def _choices(params: dict | None) -> dict:
    return copy.deepcopy({**DEFAULTS, **{k: v for k, v in (params or {}).items() if k in DEFAULTS}})


def _params(model: dict, params: dict | None) -> dict:
    p = _choices(params)
    mats = model.get("materials") or {}
    kinds = {{**MATERIALS, **mats}.get(model["sections"][e["section"]].get("material", ""), {}).get("kind")
             for e in model["elements"] if e["type"] == "column"}
    kind = "steel" if kinds == {"steel"} else "concrete"
    if p["system"] in ("auto", None, ""):
        p["system"] = "steel_none" if kind == "steel" else "rc_omrf"
    if p["system"] not in SYSTEMS:
        raise ValueError(f"unknown structural system '{p['system']}'")
    _, R, om, cd, skind = SYSTEMS[p["system"]][:5]
    p["R"], p["omega0"], p["Cd"] = float(p["R"] or R), float(p["omega0"] or om), float(p["Cd"] or cd)
    if p["period_type"] not in ("concrete", "steel"):
        p["period_type"] = skind
    p["I"] = float(p["I"])
    p["drift_limit"] = p["drift_limit"] or drift_limit(p["I"])
    for k in ("R", "I", "drift_limit", "drift_stiffness"):
        if k == "drift_stiffness" and p[k] in (None, ""):
            p[k] = None
            continue
        p[k] = float(p[k])
        if p[k] <= 0:
            raise ValueError(f"{k} must be larger than 0")
    if p["damping"] not in ("auto", None, "") and float(p["damping"]) not in (5.0, 2.5):
        raise ValueError("damping must be auto, 5 or 2.5 (%)")
    p["live_share"] = min(1.0, max(0.0, float(p["live_share"] or 0)))
    haz, at = hazard_table(), (p["province"], p["district"])
    if p["mode"] == "spectral":
        if (not p["Ss"] or not p["S1"]) and all(at):
            zone = haz["basin"].get(at[0], {}).get(at[1])
            if zone:
                raise ValueError(f"{at[1]}, {at[0]} is in zone {zone} of the Bangkok basin: use the basin spectrum, not Ss and S1")
            v = haz["districts"].get(at[0], {}).get(at[1])
            if not v:
                raise ValueError(f"{at[1]}, {at[0]} is not in Table 1.4-1: type Ss and S1")
            p["Ss"], p["S1"] = v
        if not p["Ss"] or not p["S1"]:
            raise ValueError("choose the district, or give Ss and S1 (DPT 1301/1302-61 Table 1.4-1)")
        p["Ss"], p["S1"] = float(p["Ss"]), float(p["S1"])
        if haz["districts"].get(at[0], {}).get(at[1]) != [p["Ss"], p["S1"]]:
            p["province"] = p["district"] = ""                       # typed values: not those of the district
        if not (0 < p["Ss"] <= 3 and 0 < p["S1"] <= 3):
            raise ValueError("Ss and S1 are in g (for example 0.963 and 0.248)")
    elif p["mode"] == "basin":
        p["zone"] = int(p["zone"] or haz["basin"].get(at[0], {}).get(at[1]) or 0)
        if p["zone"] not in BASIN[5.0]:
            raise ValueError("choose the district, or a zone 1 to 10 of the Bangkok basin (DPT 1301/1302-61 Figure 1.4-5)")
        if haz["basin"].get(at[0], {}).get(at[1]) != p["zone"]:
            p["province"] = p["district"] = ""
    elif p["mode"] == "spectrum":
        pts = sorted((float(a), float(b)) for a, b in p["spectrum"] or [])
        if len(pts) < 2 or any(b <= 0 or a < 0 for a, b in pts) or len({a for a, _ in pts}) != len(pts):
            raise ValueError("give at least two points (period in s, Sa in g) of the design spectrum")
        p["spectrum"] = [list(t) for t in pts]
    else:
        raise ValueError("mode must be 'spectral', 'basin' or 'spectrum'")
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


def _hazard(p: dict, H: float, kind: str) -> dict:
    """Spectrum of the site: S_DS and S_D1 at 5 % damping (for the category), and Sa(T) at the damping of the building."""
    d = p["damping"]
    damping = float(d) if d not in ("auto", None, "") else 2.5 if kind == "steel" or H > 60.0 else 5.0
    Fa = Fv = None
    if p["mode"] == "spectral":
        Fa, Fv = site_factors(p["Ss"], p["S1"], p["site_class"])
        SDS, SD1 = 2 / 3 * Fa * p["Ss"], 2 / 3 * Fv * p["S1"]
        up = 0.85 if damping == 2.5 else 1.0
        sa = lambda T: design_sa(T, SDS, SD1) / up                       # noqa: E731
    elif p["mode"] == "basin":
        z = BASIN[5.0][p["zone"]]
        SDS, SD1 = z[1], z[3]
        sa = lambda T: basin_sa(T, p["zone"], damping)                   # noqa: E731
    else:
        sa = lambda T: spectrum_sa(T, p["spectrum"])                     # noqa: E731
        SDS, SD1 = float(p["SDS"] or sa(0.2)), sa(1.0)
    return {"damping": damping, "Fa": Fa, "Fv": Fv, "SDS": SDS, "SD1": SD1, "sa": sa}


def generate_seismic(model: dict, params: dict | None = None) -> dict:
    """Return {"model": model with the seismic cases, loads and combinations, "summary": {...}}."""
    p = _params(model, params)
    m = copy.deepcopy(model)
    old = {c["id"] for c in m.get("load_cases", []) if c.get("type") == "seismic"} if p["replace"] else set()
    m["load_cases"] = [c for c in m.get("load_cases", []) if c["id"] not in old]
    m["loads"] = [l for l in m.get("loads", []) if l.get("case") not in old]
    m["combinations"] = [c for c in m.get("combinations", []) if not old & set(c.get("factors", {}))]

    w = node_weights(m, p["live_share"])
    st, xyz, H, low = _storeys(m, w, p)
    W = sum(s["W"] for s in st)
    sys_name, _, _, _, kind, allowed, hmax = SYSTEMS[p["system"]]
    hz = _hazard(p, H, kind)
    sa, SDS, SD1 = hz["sa"], hz["SDS"], hz["SD1"]
    Ta = (0.02 if p["period_type"] == "concrete" else 0.03) * H
    letters = category_letters(SDS, SD1, p["I"])
    cat = design_category(SDS, SD1, p["I"], None if p["mode"] == "spectrum" else Ta, p["mode"] == "basin")
    use = "y" if cat == "A" else allowed["BCD".index(cat)]
    over = OVER if use == "*" and cat == "D" else 1.0

    def forces(T):
        Cs = max(sa(T) * p["I"] / p["R"], 0.01)
        k = k_exponent(T)
        den = sum(s["W"] * s["h"] ** k for s in st)
        return Cs, k, [Cs * W * s["W"] * s["h"] ** k / den for s in st]

    # period of the model by Rayleigh's method, from the static deflections under the storey forces (gross stiffness: the shorter period)
    T_model: list[float | None] = [None, None]
    want = p["period"]
    if want == "analysis":
        _, _, F0 = forces(Ta)
        unit = {}
        for ax, cid in ((0, "_EX"), (1, "_EY")):
            unit[cid] = {}
            for s, F in zip(st, F0):
                unit[cid].update(_share(s, w, xyz, F, ax, 0.0))
        r = _displacements(_with_cases(m, unit, only=True))
        for ax, cid in ((0, "_EX"), (1, "_EY")):
            d = r[cid]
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

    dirs = []
    for ax, name in ((0, "X"), (1, "Y")):
        Cs, k, Fx = forces(T[ax])
        dirs.append({"dir": name, "T": T[ax], "T_model": T_model[ax], "Sa": sa(T[ax]), "Cs": Cs, "k": k, "V": Cs * W, "F": Fx})

    def apply(Ax: dict) -> dict:
        """{case id: {node: force}}; Ax: amplification of the accidental torsion per (storey index, direction)."""
        out = {}
        for ax, name in ((0, "X"), (1, "Y")):
            for tag, sg in ((("1", 1.0), ("2", -1.0)) if p["torsion"] else (("", 0.0),)):
                fs = out[f"E{name}{tag}"] = {}
                for i, (s, F) in enumerate(zip(st, dirs[ax]["F"])):
                    width = float(s["hi"][1 - ax] - s["lo"][1 - ax])
                    fs.update(_share(s, w, xyz, F, ax, sg * 0.05 * width * Ax.get((i, name), 1.0)))
        return out

    applied = apply({})
    ev = _evaluate(_with_cases(m, applied, only=True), list(applied), p, st, xyz, dirs, W)
    tors = ev["torsion"]
    amplified = bool(p["torsion"] and cat in "CD" and tors and max(t["ratio"] for t in tors) > 1.2)
    if amplified:                                                    # cl. 3.5.3: every storey
        Ax = {(t["storey"], t["dir"]): t["Ax"] for t in tors}
        applied = apply(Ax)
        ev = {**_evaluate(_with_cases(m, applied, only=True), list(applied), p, st, xyz, dirs, W), "torsion": tors}

    new_cases = [{"id": cid, "name": f"Seismic {cid[1]} (DPT 1301/1302, Cs = {dirs['XY'.index(cid[1])]['Cs']:.4f}"
                  + (f", eccentricity {'+' if cid[2] == '1' else '−'}5 %{' × Ax' if amplified else ''}" if len(cid) > 2 else "") + ")", "type": "seismic"}
                 for cid in applied]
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
    p["vertical"] = std == "ASCE7" if p["vertical"] is None else bool(p["vertical"])
    p["orthogonal"] = cat == "D" if p["orthogonal"] is None else bool(p["orthogonal"])
    v = 0.2 * SDS if p["vertical"] else 0.0
    n_combo = 0
    todo = [t for t in COMBOS.get(std, COMBOS["EN1990"]) if "EX" in t[2]]
    if v and all(fac.get("DL", 1.0) > 0.95 for *_, fac in todo):         # EN 1990 has one combination: the vertical effect upwards needs its own
        todo += [(f"{tid}u", f"{tname} (vertical effect upwards)", {"DL": fac["DL"], "EX": fac["EX"]}) for tid, tname, fac in todo]
    for tid, tname, fac in todo:
        fd = fac.get("DL", 1.0)
        fd += v if fd > 0.95 and "upwards" not in tname else -v
        base = {**{c: round(fd, 4) for c in deads}, **({c: fac["LL"] for c in lives} if "LL" in fac else {})}
        fe = fac["EX"] * over
        for cid in applied:
            other = [c for c in applied if c[1] != cid[1]]              # both eccentricities at half: no accidental torsion (cl. 3.5.2)
            for s1, t1 in ((1, "+"), (-1, "−")):
                for s2 in ((1, -1) if p["orthogonal"] else (0,)):
                    f = {**base, cid: round(s1 * fe, 4)}
                    nm = f"{t1}{cid}"
                    if s2:
                        f.update({c: round(0.3 * s2 * fe / len(other), 4) for c in other})
                        nm += f"{'+' if s2 > 0 else '−'}0.3{other[0][:2]}"
                    if over > 1:
                        nm = f"{over:g}({nm})"
                    ident = f"{tid}{t1.replace('−', '-')}{cid}" + (f"{'p' if s2 > 0 else 'n'}" if s2 else "")
                    m["combinations"].append({"id": ident, "name": f"{tname} [E = {nm}]", "factors": {k: q for k, q in f.items() if k in present}})
                    n_combo += 1

    storeys = [{"z": s["z"], "h": s["h"], "W": s["W"], "cm": [float(s["cm"][0]), float(s["cm"][1])],
                "Fx": dirs[0]["F"][i], "Fy": dirs[1]["F"][i]} for i, s in enumerate(st)]
    base = {"category": cat, "use": use, "over": over, "hmax": hmax, "H": H, "Ts": corner_period(SDS, SD1), "amplified": amplified}
    checks = _checks(base, ev, p, dirs, len(st))
    two = p["mode"] != "spectrum"
    rule = ("" if letters[0] == letters[1] or not two else
            f" Table 1.6-1 gives {TH_CAT[letters[0]]} and Table 1.6-2 gives {TH_CAT[letters[1]]}; "
            + (f"T = {Ta:.2f} s decides which table applies in the basin (0.5 s)." if p["mode"] == "basin" else
               f"T = {Ta:.2f} s is below 0.8 Ts = {0.8 * base['Ts']:.2f} s, so only Table 1.6-1 is used." if Ta < 0.8 * base["Ts"] else "the more severe one is used."))
    share = f" + {p['live_share']:.0%} of the live load" if p["live_share"] else ""
    notes = [
        "Equivalent static method of DPT 1301/1302-61 chapter 3: V = Cs·W, Cs = Sa·I/R ≥ 0.01, T = "
        + (f"{0.02 if p['period_type'] == 'concrete' else 0.03}·H" if want in ("approx", None, "") else "from the model (Rayleigh), at most 1.5·Ta" if want == "analysis" else "given, at most 1.5·Ta") + ".",
        {"spectral": f"Ss and S1: {'Table 1.4-1, ' + p['district'] + ', ' + p['province'] if p['district'] else 'your input, to read from Table 1.4-1'}. Fa, Fv: Tables 1.4-2 and 1.4-3, site class {p['site_class']}."
                     + (" No soil data means class D." if p["site_class"] == "D" else ""),
         "basin": f"Design spectrum of zone {p['zone']} of the Bangkok basin, Tables 1.4-4 and 1.4-5 (soft soil included, no Fa or Fv), linear between the periods of the table.",
         "spectrum": "The design spectrum is your input; it is used as it is, without Fa, Fv, 2/3 or a damping correction."}[p["mode"]],
        f"Damping {hz['damping']:g} %" + (" (cl. 1.4: steel, or concrete above 60 m)" if hz["damping"] == 2.5 else " (cl. 1.4: concrete up to 60 m)")
        + (": the spectrum is divided by 0.85 (cl. 1.4.5.1)." if hz["damping"] == 2.5 and p["mode"] == "spectral" else ": check that your spectrum is for this damping." if p["mode"] == "spectrum" else "."),
        f"R, Ω0 and Cd: {'Table 2.3-1' if (p['R'], p['omega0'], p['Cd']) == SYSTEMS[p['system']][1:4] else 'changed by you'}. They only hold with the detailing the standard asks for this system (chapter 5): see the seismic details of the RC design, with the clauses that are not checked; steel details are not checked.",
        f"Seismic weight (cl. 2.8.2): dead and superimposed dead cases{share} above z = {p['ground_z']:g} m. Include partitions of at least 0.48 kN/m² and fixed equipment in the SDL case, and add 25 % of the live load for storage.",
        "Storey forces are shared by nodal weight, with the resultant "
        + (f"5 % of the plan width{' × Ax' if amplified else ''} away from the centre of mass (cl. 3.5.2). " if p["torsion"] else "at the centre of mass (accidental torsion is off). ") + "No rigid diaphragm is assumed.",
        "Combinations: " + ("0.75(1.4D + 1.7L) + 1.0E and 0.9D + 1.0E (cl. 2.5.2)" if std == "TH" else f"those of the model's standard ({std})")
        + (f", E × {over:g} for strength in category ง (cl. 2.3.1.2)" if over > 1 else "") + (", 100 % of one direction with 30 % of the other (cl. 2.6.3)" if p["orthogonal"] else "")
        + (f", ± {v:.3f}·D for the vertical effect (ASCE 7, not in the DPT text)" if v else "") + ".",
        "Drift: δ = Cd·δe/I, "
        + (f"stiffness × {p['drift_stiffness']:g} (your value)." if p["drift_stiffness"] else "cracked concrete of cl. 2.8.3: beams 0.35, columns 0.70, slabs 0.25, walls 0.35 of the gross stiffness; steel gross.")
        + " The largest column of each storey is shown, without the 40 % increase.",
        "Not included: ductile details of steel frames (chapter 5.1; those of concrete are in RC design, seismic details), Ω0 combinations for walls or columns that stop above the ground, the other irregularities of cl. 2.4.2 (soft storey, mass, "
        "set-back, re-entrant corners), distance to the neighbour building (cl. 2.11.3), liquefaction, and non-structural parts.",
    ]
    if rule:
        notes.insert(2, f"Design category {TH_CAT[cat]}:{rule}")
    if cat == "A":
        notes.insert(0, "Design category ก: the standard does not ask for a seismic design. Check that the Ministerial Regulation does not ask for more at this site; the forces here are for information.")
    m["notes"] = [n for n in m.get("notes", []) if not n.startswith("Seismic:")] + [
        f"Seismic: DPT 1301/1302-61 static method, category {TH_CAT[cat]}, Cs = {dirs[0]['Cs']:.4f} (X) / {dirs[1]['Cs']:.4f} (Y), W = {W:.0f} kN."]
    # "input" keeps the choices as made (auto stays auto); "params" has the values used
    summary = {"version": VERSION, "input": _choices(params), "params": p, "system_name": sys_name, "Fa": hz["Fa"], "Fv": hz["Fv"], "SDS": SDS, "SD1": SD1, "damping": hz["damping"], **base,
               "category_th": TH_CAT[cat], "Ta": Ta, "W": W, "W_below": low, "R_over_I": p["R"] / p["I"], "dirs": dirs, "storeys": storeys,
               "drift": ev["drift"], "torsion": ev["torsion"], "pdelta": ev["pdelta"], "checks": checks, "cases": [c["id"] for c in new_cases],
               "n_combinations": n_combo, "removed_cases": sorted(old), "notes": notes}
    m["seismic"] = {k: x for k, x in summary.items() if k not in ("notes", "removed_cases", "n_combinations", "W_below", "R_over_I")}
    return {"model": m, "summary": summary}


def _displacements(model: dict) -> dict[str, dict[str, np.ndarray]]:
    """{case: {node: [ux, uy, uz, rx, ry, rz]}} of a model with nodal loads only: the solver without the member recovery."""
    fm = _fe(model)
    out, ok = {}, not any(x["level"] == "error" for x in fm.warnings)
    for c in model["load_cases"]:
        F = fm._case_loads(c["id"])[0][fm.free]
        u = np.zeros(fm.ndof)
        u[fm.free] = fm.lu.solve(F)
        ok &= float(np.linalg.norm((fm.K @ u)[fm.free] - F)) <= 1e-6 * max(float(np.linalg.norm(F)), 1e-12)
        out[c["id"]] = {n: u[DOF * k: DOF * k + 6] for n, k in fm.nidx.items()}
    if not ok:
        raise ValueError("the structure is not stable under horizontal load (see the analysis warnings): add bracing or frames first")
    return out


def _with_cases(model: dict, cases: dict, only: bool = False) -> dict:
    """The model with nodal cases {id: {node: force}}; the axis comes from the second last letter of X / Y in the id."""
    m = dict(model)
    m["load_cases"] = ([] if only else list(model["load_cases"])) + [{"id": c, "name": c, "type": "seismic"} for c in cases]
    m["loads"] = ([] if only else list(model["loads"])) + [
        {"case": c, "kind": "nodal", "node": n, "values": [f if a == (0 if "X" in c else 1) else 0.0 for a in range(6)]}
        for c, fs in cases.items() for n, f in fs.items()]
    m["combinations"] = []
    return m


def cracked_model(model: dict) -> dict:
    """The model with the effective stiffness of cl. 2.8.3: I (and J) of concrete beams × 0.35 and columns × 0.70, area unchanged;
    slabs × 0.25 and walls × 0.35 through the modulus of the shell. Steel members keep their gross stiffness."""
    m = dict(model)
    mats = {**MATERIALS, **(model.get("materials") or {})}
    concrete = lambda k: mats.get(k or "", {}).get("kind") == "concrete"                    # noqa: E731
    secs, els = dict(model["sections"]), []
    for e in model["elements"]:
        sec = model["sections"][e["section"]]
        if concrete(sec.get("material")):
            f = CRACKED["column" if e["type"] == "column" else "beam"]
            key = f"{e['section']}|{f}"
            if key not in secs:
                q = section_properties(sec)
                secs[key] = {"name": key, "shape": "general", "material": sec["material"], "A": q.A, "Iy": q.Iy * f, "Iz": q.Iz * f, "J": q.J * f, "b": q.b, "h": q.h}
            e = {**e, "section": key}
        els.append(e)
    m["sections"], m["elements"] = secs, els
    new = dict(model.get("materials") or {})
    default = next((k for k, x in (model.get("materials") or {}).items() if x.get("kind") == "concrete"), "C30/37")
    for part, kind in (("slabs", "slab"), ("walls", "wall")):
        out = []
        for s in model.get(part) or []:
            mat = s.get("material") or default
            if concrete(mat):
                key = f"{mat}|{kind}"
                new[key] = {**mats[mat], **{q: mats[mat][q] * CRACKED[kind] for q in ("E", "G") if q in mats[mat]}}
                s = {**s, "material": key}
            out.append(s)
        if part in model:
            m[part] = out
    m["materials"] = new
    return m


def _evaluate(lat: dict, cases: list[str], p: dict, st: list, xyz: dict, dirs: list, W: float) -> dict:
    """Drift, torsional irregularity and P-Delta of the seismic cases in ``lat`` (a model that has the lateral cases only)."""
    r = _displacements(lat if p["drift_stiffness"] else cracked_model(lat))
    soft = p["drift_stiffness"] or 1.0
    cols = []
    for e in lat["elements"]:
        if e["type"] != "column":
            continue
        a, b = sorted((e["i"], e["j"]), key=lambda n: xyz[n][2])
        h = float(xyz[b][2] - xyz[a][2])
        if h >= 0.5 and xyz[b][2] > p["ground_z"] + 0.05:
            cols.append((e["id"], a, b, h))
    worst: dict[tuple, dict] = {}
    for eid, a, b, h in cols:
        for cid in cases:
            ax = 0 if cid[1] == "X" else 1
            d = r[cid]
            de = abs(d[b][ax] - d[a][ax]) / soft
            D = p["Cd"] * de / p["I"]
            key = (round(float(xyz[b][2]), 3), "XY"[ax])
            if key not in worst or D / h > worst[key]["ratio"]:
                worst[key] = {"z": key[0], "dir": key[1], "element": eid, "case": cid, "h": h, "elastic": de, "drift": D,
                              "ratio": D / h, "limit": p["drift_limit"], "util": D / h / p["drift_limit"]}
    drift = [worst[k] for k in sorted(worst)]

    # torsional irregularity: storeys with a floor slab only (rigid or semi-rigid diaphragm, cl. 2.4.2.1)
    slab_z = {round(sum(float(xyz[c][2]) for c in s["corners"]) / len(s["corners"]), 2) for s in lat.get("slabs") or []}
    torsion = []
    for i, s in enumerate(st):
        if not any(abs(z - s["z"]) < 0.05 for z in slab_z):
            continue
        here = [c for c in cols if abs(xyz[c[2]][2] - s["z"]) < 0.05]
        for ax, name in ((0, "X"), (1, "Y")):
            pos = [float(xyz[b][1 - ax]) for _, _, b, _ in here]
            if not pos or max(pos) - min(pos) < 0.5 * float(s["hi"][1 - ax] - s["lo"][1 - ax]) or max(pos) - min(pos) < 0.5:
                continue
            best = {"ratio": 1.0, "Ax": 1.0}
            for cid in (c for c in cases if c[1] == name):
                d = r[cid]
                edge = [[c for c, q in zip(here, pos) if abs(q - lim) < 0.05] for lim in (min(pos), max(pos))]
                dr = [max(abs(d[b][ax] - d[a][ax]) / h for _, a, b, h in g) for g in edge]
                dx = [max(abs(d[b][ax]) for _, _, b, _ in g) for g in edge]
                ratio = 2 * max(dr) / sum(dr) if sum(dr) > 1e-12 else 1.0
                amp = (2 * max(dx) / sum(dx) / 1.2) ** 2 if sum(dx) > 1e-12 else 1.0
                best = {"ratio": max(best["ratio"], ratio), "Ax": max(best["Ax"], min(3.0, amp))}
            torsion.append({"storey": i, "z": s["z"], "dir": name, **best})

    # P-Delta: θ = P Δ / (V h Cd), P and V at and above the storey, β = 1
    pd = []
    lim = min(0.25, 0.5 / p["Cd"])
    for i, s in enumerate(st):
        P = sum(x["W"] for x in st[i:])
        for ax, name in ((0, "X"), (1, "Y")):
            V = sum(dirs[ax]["F"][i:])
            near = [d["ratio"] for d in drift if d["dir"] == name and min(range(len(st)), key=lambda k: abs(st[k]["z"] - d["z"])) == i]
            if near and V > 0:
                pd.append({"z": s["z"], "dir": name, "theta": P * max(near) / (V * p["Cd"]), "limit": lim})
    return {"drift": drift, "torsion": torsion, "pdelta": pd}


def _checks(b: dict, ev: dict, p: dict, dirs: list, n: int) -> list[dict]:
    """Rules of the standard: {"key", "name", "clause", "status": ok | note | fail | not_covered, "util", "text", "th": short Thai result}."""
    cat, th = b["category"], TH_CAT[b["category"]]
    out = []
    add = lambda key, name, clause, status, text, util=None, short=None: out.append(           # noqa: E731
        {"key": key, "name": name, "clause": clause, "status": status, "text": text, "util": util,
         "th": short or {"ok": "ผ่านเกณฑ์", "fail": "ไม่ผ่านเกณฑ์", "not_covered": "ไม่ได้ตรวจ"}[status]})
    others = [v[0].split(" (")[0] for v in SYSTEMS.values() if cat != "A" and v[4] == SYSTEMS[p["system"]][4] and v[5]["BCD".index(cat)] != "n"]
    if cat == "A":
        add("system", "Lateral system", "Table 2.3-1", "ok", "Category ก: any system, no seismic design is asked for.")
    elif b["use"] == "n":
        add("system", "Lateral system", "Table 2.3-1", "fail", f"NOT ALLOWED in design category {th}. Allowed: {'; '.join(others)}. Each needs its own ductile detailing (chapter 5).")
    elif b["use"] == "*" and b["H"] > b["hmax"]:
        add("system", "Lateral system", "2.3.1.2", "fail", f"Category ง: allowed up to {b['hmax']:g} m, the building is {b['H']:.1f} m high. A special verification of the limit states is needed.")
    elif b["use"] == "*":
        add("system", "Lateral system", "2.3.1.2", "ok", f"Allowed in category ง up to {b['hmax']:g} m with the seismic force × {b['over']:g} for strength: applied in the combinations.")
    else:
        add("system", "Lateral system", "Table 2.3-1", "ok", f"Allowed in design category {th}.")

    worst = max(ev["torsion"], key=lambda t: t["ratio"], default=None)
    irregular = bool(worst and worst["ratio"] > 1.2)
    if worst is None:
        text = "No storey with a floor slab: the rule is for rigid and semi-rigid diaphragms only."
    else:
        where = f"largest edge drift / average = {worst['ratio']:.2f} ({worst['dir']}, z = {worst['z']:g} m)"
        text = (f"Irregular, type {'1ข (> 1.4)' if worst['ratio'] > 1.4 else '1ก (> 1.2)'}: {where}." if irregular else f"Regular: {where}, limit 1.2.")
        if irregular and b["amplified"]:
            text += f" Accidental torsion multiplied by Ax up to {max(t['Ax'] for t in ev['torsion']):.2f} (cl. 3.5.3)."
    if worst is not None and not p["torsion"] and cat != "A":
        add("torsion", "Torsion in plan", "2.4.2.1", "not_covered", "Accidental torsion is switched off, so the rule cannot be judged. It is required for rigid and semi-rigid floors (cl. 3.5.2).")
    else:
        add("torsion", "Torsion in plan", "2.4.2.1", "note" if irregular or worst is None else "ok", text, None,
            ("ไม่สม่ำเสมอแบบ " + ("1ข" if worst["ratio"] > 1.4 else "1ก")) if irregular else "ไม่มีพื้นแข็ง" if worst is None else "สม่ำเสมอ")

    if cat == "D":
        T, H = max(d["T"] for d in dirs), b["H"]
        ok = (p["I"] <= 1.0 and n <= 2) or (not irregular and (H <= 50.0 or (p["mode"] != "basin" and T < 3.5 * b["Ts"])))
        add("method", "Static method", "Table 2.7-1", "ok" if ok else "fail",
            ("Allowed in category ง for this building" + ("." if p["I"] <= 1.0 and n <= 2 else ", if it has no soft storey, mass or set-back irregularity (types 1 to 3 in height: check by hand)."))
            if ok else "NOT ALLOWED in category ง for this building (" + ("torsional irregularity" if irregular else "height over 50 m") + "): a response spectrum or time history analysis is needed.")
    elif cat != "A":
        add("method", "Static method", "Table 2.7-1", "ok", f"Allowed for every building in category {th}.")

    d = max(ev["drift"], key=lambda x: x["util"], default=None)
    if d:
        add("drift", "Storey drift", "Table 2.11-1", "ok" if d["util"] <= 1.0 or cat == "A" else "fail",
            f"Δ/h = {d['ratio']:.4f}, limit {d['limit']:.3f} ({d['element']}, {d['case']}).", d["util"])
    t = max(ev["pdelta"], key=lambda x: x["theta"], default=None)
    if t:
        q = t["theta"]
        add("pdelta", "P-Delta", "3.8", "ok" if q <= 0.1 or cat == "A" else "fail",
            f"θ = {q:.3f} at z = {t['z']:g} m ({t['dir']}): " + ("at most 0.1, second-order effects may be left out." if q <= 0.1 else
             f"over 0.1. Multiply the seismic forces and drifts by {1 / (1 - q):.2f}, or make the structure stiffer." if q <= t["limit"] else f"over the limit {t['limit']:.2f}: make the structure stiffer."), q / 0.1)
    return out


def recheck(model: dict) -> list[dict]:
    """The rules of the standard for the seismic cases already in the model, with the members as they are now. Says when the loads are out of date."""
    sd = model["seismic"]
    ids = [c for c in sd.get("cases") or [] if any(k["id"] == c for k in model["load_cases"])]
    stale = lambda why: [{"key": "stale", "name": "Seismic loads", "clause": "", "status": "fail", "util": None, "th": "ต้องคำนวณใหม่",      # noqa: E731
                          "text": f"{why}. Run Loads > Seismic loads again."}]
    if sd.get("version") != VERSION or not ids:
        return stale("Made with an older version of the program" if ids or "cases" not in sd else "The seismic cases were deleted")
    p = sd["params"]
    w = node_weights(model, p["live_share"])
    st, xyz, H, _ = _storeys(model, w, dict(p))
    W = sum(s["W"] for s in st)
    if len(st) != len(sd["storeys"]) or abs(H - sd["H"]) > 0.02 * sd["H"] or abs(W - sd["W"]) > 0.02 * sd["W"]:
        return stale(f"The model has changed: seismic weight {W:.0f} kN now, {sd['W']:.0f} kN when the loads were made")
    lat = {**model, "load_cases": [c for c in model["load_cases"] if c["id"] in ids], "loads": [l for l in model["loads"] if l.get("case") in ids], "combinations": []}
    ev = _evaluate(lat, ids, p, st, xyz, sd["dirs"], W)
    if sd["amplified"]:
        ev["torsion"] = sd["torsion"]
    return _checks(sd, ev, p, sd["dirs"], len(st))


@router.post("/api/loads/seismic")
def run_seismic(req: dict):
    """{"model": {...}, "params": {see DEFAULTS}} -> {"model", "summary"}: equivalent static seismic cases and combinations."""
    from .analysis import _r
    with api_errors("Seismic loads"):
        return _r(generate_seismic(req["model"], req.get("params") or {}))


@router.get("/api/loads/seismic/systems")
def seismic_systems():
    return {k: {"name": v[0], "R": v[1], "omega0": v[2], "Cd": v[3], "kind": v[4], "allowed": dict(zip("BCD", v[5])), "hmax": v[6]} for k, v in SYSTEMS.items()}


@router.get("/api/loads/seismic/hazard")
def seismic_hazard():
    """Districts of Table 1.4-1 with Ss and S1, and the districts of the ten Bangkok basin zones."""
    return hazard_table()


__all__ = ["generate_seismic", "recheck", "node_weights", "design_sa", "spectrum_sa", "basin_sa", "site_factors", "k_exponent", "design_category", "category_letters",
           "cracked_model", "drift_limit", "hazard_table", "SYSTEMS", "BASIN", "router"]
