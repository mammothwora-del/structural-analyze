"""Overhead travelling crane (top running): runway beam design and the crane loads on the columns of a model.

Loads (defaults, all editable; ASCE 7-16 section 4.9, the same percentages as IBC 1607):
  * static wheel loads: the manufacturer's maximum / minimum wheel load when given; otherwise estimated from the weights,
        Pmax = [bridge/2 + (capacity + trolley)·(S − a)/S] / n,  Pmin = [bridge/2 + (capacity + trolley)·a/S] / n
    with S the crane span, a the hook approach and n the wheels of one end truck;
  * vertical impact on the wheel loads (4.9.3): 25 % cab or remote operated, 10 % pendant operated, 0 % hand geared;
  * lateral force (4.9.4): 20 % of (rated capacity + trolley and hoist), at the top of the rail, shared by the two runways
    (half each by default) and equally by the wheels of a side;
  * longitudinal force (4.9.5): 10 % of the maximum wheel loads, along the runway.

Runway beam: simple span between columns. The wheels are moved over the beam:
  * moment: the largest moment is under a wheel; for every group of neighbouring wheels on the span the wheel and the
    resultant of the group are placed at equal distances from midspan (exact). For two equal wheels at spacing a this is
    P (L − a/2)² / (2L), or P·L/4 for one wheel on the beam when that is larger (a > 0.586 L);
  * shear: a wheel at the support; column reaction: a wheel at the column, both neighbouring spans loaded.
Resistance to AISC 360-16 LRFD (functions of steel_design.py): F2/F3 with Cb = Cb(F1-1) / 1.4, at most 1.0, because the
load on the top flange tips the beam (see cb_top_flange), the lateral force resisted by the top flange alone (AISC Design
Guide 7 approach), H1 for the combination, G2 shear, web local yielding (J10.2) and web crippling (J10.3) under a wheel with the bearing length 2 x the rail height (45-degree spread, ASSUMED).
Crane loads are live loads: 1.4D + 1.7L (Thai), 1.2D + 1.6L (ASCE 7) or 1.35G + 1.5Q (EN 1990).
Deflection: static wheel loads without impact; vertical L/600 (CMAA class A-C), L/800 (D), L/1000 (E, F), lateral L/400
(AISC Design Guide 7 recommendations).

Internal units kN, m.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from fastapi import APIRouter
from fastapi.responses import Response

from .api_util import api_errors
from .sections import MATERIALS, material_props
from .steel_catalog import CATALOG, as_section
from .steel_design import NotCovered, Params, aisc_compression, aisc_flexure, aisc_shear, design_fy, geometry
from .steel_tables import H as _H_ROWS, I as _I_ROWS

router = APIRouter()
G0 = 9.80665                      # kN per tonne
IMPACT = {"cab": 0.25, "remote": 0.25, "pendant": 0.10, "hand": 0.0}
FACTORS = {"TH": (1.4, 1.7, "1.4D + 1.7L (Thai EIT 1008 / Ministerial Regulation)"),
           "ASCE7": (1.2, 1.6, "1.2D + 1.6L (ASCE 7)"), "EN1990": (1.35, 1.5, "1.35G + 1.5Q (EN 1990)")}
CLASS_LIMIT = {"A": 600, "B": 600, "C": 600, "D": 800, "E": 1000, "F": 1000}       # vertical deflection L / n
DEFAULTS = {
    "capacity": 5.0, "span": 13.8, "bridge": 3.5, "trolley": 0.6, "approach": 1.0,          # t, m
    "wheels": 2, "wheelbase": 2.5, "bogie": 0.6,                                             # wheels per end truck
    "wheel_max": None, "wheel_min": None,                                                    # t, static, manufacturer
    "operation": "pendant", "impact": None, "lateral": 0.20, "lateral_share": 0.5, "longitudinal": 0.10,
    "beam_span": 6.0, "beam_span_2": None, "rail_weight": 22.0, "rail_height": 0.093,        # kg/m, m
    "section": "H 450x200x9x14", "material": "SS400", "lb": None, "standard": "TH",
    "service_class": "C", "defl_v": None, "defl_h": 400.0,
}
_FILLET = {f"H {r[0]:g}x{r[1]:g}x{r[2]:g}x{r[3]:g}": r[4] / 1000 for r in _H_ROWS}
_FILLET.update({f"I {r[0]:g}x{r[1]:g}x{r[2]:g}x{r[3]:g}": r[4] / 1000 for r in _I_ROWS})
_BY_NAME = {e["name"]: e for e in CATALOG if e["shape"] == "I"}


# ------------------------------------------------------------------------------------------------ moving loads
def wheel_offsets(n: int, wheelbase: float, bogie: float = 0.0) -> list[float]:
    """Wheel positions along the runway from the first wheel. 4 wheels = two bogies, ``wheelbase`` between their centres."""
    if n == 2:
        return [0.0, wheelbase]
    if n == 4:
        if not 0 < bogie < wheelbase:
            raise ValueError("the wheel spacing in a bogie must be positive and smaller than the distance between the bogies")
        return [0.0, bogie, wheelbase, wheelbase + bogie]
    raise ValueError("wheels per end truck must be 2 or 4")


def moment_at(x: float, wheels, P: float, L: float) -> float:
    """Moment at x of a simple span L with equal loads P at the wheel positions (wheels off the span do not count)."""
    return sum(P * (w * (L - x) if w <= x else x * (L - w)) / L for w in wheels if 0 <= w <= L)


def max_moment(off: list[float], P: float, L: float) -> dict:
    """Largest moment of equal wheel loads P moving over a simple span L: value, section x and wheel positions."""
    best = {"M": 0.0, "x": L / 2, "wheels": []}
    n = len(off)
    starts = {(0.0 - o) for o in off} | {(L - o) for o in off}                    # a wheel enters or leaves the span
    for i in range(n):
        for j in range(i, n):
            c = sum(off[i:j + 1]) / (j - i + 1)                                   # resultant of the wheels i..j
            starts |= {L / 2 + (off[k] - c) / 2 - off[k] for k in range(i, j + 1)}   # wheel k and resultant about midspan
    for s in starts:
        w = [s + o for o in off]
        for x in w:
            if 0 <= x <= L:
                M = moment_at(x, w, P, L)
                if M > best["M"] + 1e-9 * max(1.0, best["M"]):
                    best = {"M": M, "x": x, "wheels": [v for v in w if -1e-9 <= v <= L + 1e-9]}
    return best


def moment_envelope(off: list[float], P: float, L: float, n: int = 41) -> list[list[float]]:
    """[x, largest moment at x]: the influence line of the moment at x peaks at x, so a wheel stands there."""
    trains = [off, [-o for o in off]]
    return [[x, max(moment_at(x, [x - t[k] + o for o in t], P, L) for t in trains for k in range(len(t)))]
            for x in np.linspace(0, L, n)]


def max_reaction(off: list[float], P: float, L1: float, L2: float = 0.0) -> dict:
    """Largest reaction at a support between simple spans L1 (negative side) and L2 (positive side): a wheel stands at
    the support. L2 = 0 (or L1 = 0): end support, which is also the largest shear of the beam."""
    best = {"R": 0.0, "wheels": []}
    for t in (off, [-o for o in off]):
        for k in range(len(t)):
            w = [o - t[k] for o in t]
            R = sum(P * max(0.0, 1 - abs(v) / (L2 if v > 0 else L1)) if v and (L2 if v > 0 else L1) else (P if v == 0 else 0.0) for v in w)
            if R > best["R"] + 1e-12:
                best = {"R": R, "wheels": sorted(w)}
    return best


def max_deflection(off: list[float], P: float, L: float, EI: float) -> float:
    """Largest deflection of a simple span under the moving wheels (positions and sections scanned at L/200)."""
    x = np.linspace(0, L, 101)[:, None, None]
    s = np.linspace(-off[-1], L, 401)
    a = (s[:, None] + np.asarray(off)[None, :])[None, :, :]                       # wheel positions
    on = (a >= 0) & (a <= L)
    b = L - a
    left = b * x * (L * L - b * b - x * x)                                        # x <= a
    right = a * (L - x) * (L * L - a * a - (L - x) ** 2)                          # x >= a
    d = np.where(x <= a, left, right) * on * P / (6 * EI * L)
    return float(d.sum(axis=2).max())


# ------------------------------------------------------------------------------------------------ loads
def clean(inp: dict | None) -> dict:
    p = {**DEFAULTS, **{k: v for k, v in (inp or {}).items() if v is not None and v != ""}}
    for k in ("capacity", "span", "bridge", "trolley", "approach", "wheelbase", "bogie", "lateral", "lateral_share", "longitudinal",
              "beam_span", "rail_weight", "rail_height", "defl_h"):
        p[k] = float(p[k])
    p["wheels"] = int(p["wheels"])
    for k in ("capacity", "span", "beam_span", "wheelbase", "defl_h"):
        if p[k] <= 0:
            raise ValueError(f"{k} must be larger than zero")
    for k in ("bridge", "trolley", "approach", "lateral", "longitudinal", "rail_weight", "rail_height"):
        if p[k] < 0:
            raise ValueError(f"{k} must not be negative")
    if not 0.5 <= p["lateral_share"] <= 1:
        raise ValueError("the lateral share of one runway must be between 0.5 and 1")
    if p["approach"] >= p["span"] / 2:
        raise ValueError("the hook approach must be smaller than half the crane span")
    if p["operation"] not in IMPACT:
        raise ValueError(f"unknown crane operation '{p['operation']}'")
    p["impact"] = IMPACT[p["operation"]] if p["impact"] is None else float(p["impact"])
    if p["standard"] not in FACTORS:
        raise ValueError(f"unknown combination standard '{p['standard']}'")
    if p["service_class"] not in CLASS_LIMIT:
        raise ValueError("the service class must be A to F")
    p["defl_v"] = float(p["defl_v"] or CLASS_LIMIT[p["service_class"]])
    p["lb"] = float(p["lb"]) if p["lb"] else p["beam_span"]
    p["beam_span_2"] = p["beam_span"] if p["beam_span_2"] is None else float(p["beam_span_2"])      # 0 = end column
    for k in ("wheel_max", "wheel_min"):
        p[k] = float(p[k]) if p[k] else None
    if p["wheel_min"] and not p["wheel_max"]:
        raise ValueError("give the maximum wheel load together with the minimum")
    if p["wheel_min"] and p["wheel_min"] > p["wheel_max"]:
        raise ValueError("the minimum wheel load is larger than the maximum")
    return p


def wheel_loads(p: dict) -> dict:
    """Static wheel loads and horizontal forces per wheel (kN)."""
    n, S, a = p["wheels"], p["span"], p["approach"]
    lift = p["capacity"] + p["trolley"]
    est_max = (p["bridge"] / 2 + lift * (S - a) / S) / n
    est_min = (p["bridge"] / 2 + lift * a / S) / n
    Pmax = p["wheel_max"] or est_max
    if p["wheel_max"]:
        # the two sides carry the crane and the load together, when no minimum is given
        Pmin = p["wheel_min"] or max((p["bridge"] + lift) / n - Pmax, 0.0)
    else:
        Pmin = est_min
    H_total = p["lateral"] * lift
    return {"Pmax": Pmax * G0, "Pmin": Pmin * G0, "source": "manufacturer" if p["wheel_max"] else "estimate",
            "est_max": est_max * G0, "est_min": est_min * G0, "H_total": H_total * G0,
            "Hw": H_total * p["lateral_share"] / n * G0, "Lw_max": p["longitudinal"] * Pmax * G0,
            "Lw_min": p["longitudinal"] * Pmin * G0, "off": wheel_offsets(n, p["wheelbase"], p["bogie"])}


def _chk(cid, name, clause, demand, capacity, unit, detail=None, where=""):
    return {"id": cid, "name": name, "clause": clause, "demand": float(demand), "capacity": float(capacity), "unit": unit,
            "ratio": float(demand / capacity) if capacity > 0 else math.inf, "detail": detail or {}, "where": where}


def cb_top_flange(p: dict, wl: dict, mv: dict, w: float, Lb: float) -> float:
    """Moment gradient factor for wheels on the top flange: Eq. F1-1 for the crane at its worst position and the beam weight, divided by
    1.4 for the load above the shear centre (rule of Helwig, Frank and Yura, 1997, from memory), at most 1.0. An energy solution of seven
    H sections on spans of 6 to 12 m gave 0.79 to 0.96 times F2-4 with Cb = 1.0 for this load, close to this rule."""
    L, x0 = p["beam_span"], mv["M"]["x"]
    gD, gL, _ = FACTORS[p["standard"]]
    a = min(max(x0 - Lb / 2, 0.0), L - Lb)
    M = [gD * w * x * (L - x) / 2 + gL * (1 + p["impact"]) * moment_at(x, mv["M"]["wheels"], wl["Pmax"], L)
         for x in (a + Lb / 4, a + Lb / 2, a + 3 * Lb / 4, x0)]
    return min(1.0, 12.5 * M[3] / (2.5 * M[3] + 3 * M[0] + 4 * M[1] + 3 * M[2]) / 1.4)


def check_section(sec: dict, name: str, p: dict, wl: dict, mv: dict) -> dict:
    """All runway beam checks for one I-section (raises NotCovered)."""
    mat = MATERIALS[p["material"]]
    Fy, mp = design_fy(sec, mat) * 1000, material_props(mat)                    # SS400 by thickness (JIS G 3101)
    E, G = mp["E"], mp["G"]
    g = geometry(sec)
    L, Lb = p["beam_span"], min(p["lb"], p["beam_span"])
    gD, gL, _ = FACTORS[p["standard"]]
    imp = 1 + p["impact"]
    w = g.A * mp["density"] + p["rail_weight"] * G0 / 1000
    Md, Vd = w * L ** 2 / 8, w * L / 2
    M_LL, M_lat, V_LL = mv["M"]["M"], mv["M"]["M"] * wl["Hw"] / wl["Pmax"], mv["V"]["R"]
    Mux, Muy = gD * Md + gL * imp * M_LL, gL * M_lat
    Vu = gD * Vd + gL * imp * V_LL
    Cb = cb_top_flange(p, wl, mv, w, Lb)
    fx = aisc_flexure(g, Fy, E, "y", Params(L=L, Lb=Lb), Cb)
    # top flange alone, bending in its own plane (F6 for one flange)
    Zt, St = g.tf * g.b ** 2 / 4, g.tf * g.b ** 2 / 6
    lf, lp, lr = g.b / (2 * g.tf), 0.38 * math.sqrt(E / Fy), math.sqrt(E / Fy)
    Mpt = min(Fy * Zt, 1.6 * Fy * St)
    if lf > lr:
        raise NotCovered("slender flange")
    Mnt = Mpt if lf <= lp else Mpt - (Mpt - 0.7 * Fy * St) * (lf - lp) / (lr - lp)
    phiMt = 0.9 * Mnt
    sh = aisc_shear(g, Fy, E, "z", L)
    comp = aisc_compression(g, Fy, E, G, Params(L=L, Kz=Lb / L, Kt=Lb / L))
    # longitudinal force: axial force in the beam and its couple about the beam axis
    n = len(wl["off"])
    HL = wl["Lw_max"] * n
    xc = mv["M"]["x"]
    M_long = HL * (g.h / 2 + p["rail_height"]) * max(xc, L - xc) / L
    pr = gL * HL / comp["phiPn"]
    mx2 = (Mux + gL * M_long) / fx["phiMn"]
    h1_long = pr + 8 / 9 * mx2 if pr >= 0.2 else pr / 2 + mx2
    # wheel on the web
    Pu = gL * imp * wl["Pmax"]
    k = g.tf + _FILLET.get(name, 0.0)
    lbr = 2 * p["rail_height"]
    Ry = 1.0 * Fy * g.tw * (5 * k + lbr)                                                                    # J10-2
    Rc = 0.75 * 0.80 * g.tw ** 2 * (1 + 3 * (lbr / g.h) * (g.tw / g.tf) ** 1.5) * math.sqrt(E * Fy * g.tf / g.tw)     # J10-4
    dv = max_deflection(wl["off"], wl["Pmax"], L, E * g.Iy)
    It = g.tf * g.b ** 3 / 12
    dh = max_deflection(wl["off"], wl["Hw"], L, E * It)
    ck = [
        _chk("flexure", f"Vertical bending ({fx['limit']})", f"AISC {fx['clause']}", Mux, fx["phiMn"], "kN·m",
             {"Lp": fx["Lp"], "Lr": fx["Lr"], "Lb": Lb, "Cb": Cb, "Fy": Fy, "Mp": fx["Mp"], "Md": Md, "M_LL": M_LL}),
        _chk("biaxial", "Vertical + lateral bending (lateral on the top flange)", "AISC H1-1b, DG7", Mux / fx["phiMn"] + Muy / phiMt, 1.0, "",
             {"Mux": Mux, "Muy": Muy, "phiMnx": fx["phiMn"], "phiMnt": phiMt, "Zt": Zt}),
        _chk("longitudinal", "Vertical bending + longitudinal force", "AISC H1-1", h1_long, 1.0, "",
             {"Pu": gL * HL, "phiPn": comp["phiPn"], "M_long": M_long}),
        _chk("shear", "Shear, a wheel at the support", f"AISC {sh['clause']}", Vu, sh["phiVn"], "kN", {"Vd": Vd, "V_LL": V_LL}),
        _chk("web_yielding", "Web local yielding under a wheel", "AISC J10.2", Pu, Ry, "kN", {"k": k, "lb": lbr}),
        _chk("web_crippling", "Web crippling under a wheel", "AISC J10.3", Pu, Rc, "kN", {"lb": lbr}),
        _chk("deflection_v", f"Vertical deflection, L/{p['defl_v']:g}", "AISC DG7 / CMAA", dv * 1000, L / p["defl_v"] * 1000, "mm"),
        _chk("deflection_h", f"Lateral deflection of the top flange, L/{p['defl_h']:g}", "AISC DG7", dh * 1000, L / p["defl_h"] * 1000, "mm", {"It": It}),
    ]
    gov = max(ck, key=lambda c: c["ratio"])
    return {"checks": ck, "util": gov["ratio"], "governing": gov["id"], "status": "ok" if gov["ratio"] <= 1 + 1e-9 else "fail", "w": w,
            "Mux": Mux, "Muy": Muy, "Vu": Vu, "Pu": Pu, "HL": HL}


def crane_design(inp: dict | None) -> dict:
    p = clean(inp)
    if MATERIALS.get(p["material"], {}).get("kind") != "steel":
        raise ValueError(f"unknown steel grade '{p['material']}'")
    if p["section"] not in _BY_NAME:
        raise ValueError(f"'{p['section']}' is not an H or I size of the catalogue")
    wl = wheel_loads(p)
    L, L2 = p["beam_span"], p["beam_span_2"]
    off = wl["off"]
    mv = {"M": max_moment(off, wl["Pmax"], L), "V": max_reaction(off, wl["Pmax"], 0.0, L),
          "envelope": moment_envelope(off, wl["Pmax"], L)}
    ratio = lambda q: q / wl["Pmax"]                              # noqa: E731
    R = max_reaction(off, wl["Pmax"], L, L2)
    res, why = None, ""
    try:
        res = check_section(as_section(_BY_NAME[p["section"]], p["material"]), p["section"], p, wl, mv)
    except NotCovered as exc:
        why = str(exc)
    cand = []
    for e in _BY_NAME.values():
        try:
            c = check_section(as_section(e, p["material"]), e["name"], p, wl, mv)
        except NotCovered:
            continue
        cand.append({"name": e["name"], "mass": e["mass"], "util": c["util"], "governing": next(k["name"] for k in c["checks"] if k["id"] == c["governing"])})
    cand.sort(key=lambda c: c["mass"])
    passing = [c for c in cand if c["util"] <= 1 + 1e-9]
    w = res["w"] if res else _BY_NAME[p["section"]]["mass"] * G0 / 1000 + p["rail_weight"] * G0 / 1000
    imp = 1 + p["impact"]
    column = {"Rmax": R["R"], "Rmin": R["R"] * ratio(wl["Pmin"]), "Rmax_impact": R["R"] * imp, "Rmin_impact": R["R"] * ratio(wl["Pmin"]) * imp,
              "lateral": R["R"] * ratio(wl["Hw"]), "longitudinal": wl["Lw_max"] * len(off), "longitudinal_min": wl["Lw_min"] * len(off),
              "dead": w * (L + L2) / 2, "wheels": R["wheels"], "L1": L, "L2": L2}
    gD, gL, combo = FACTORS[p["standard"]]
    notes = [
        ("Wheel loads: maximum given by the manufacturer (INPUT)." if wl["source"] == "manufacturer" else
         "Wheel loads ESTIMATED from the weights and the hook approach. Use the crane manufacturer's wheel loads for the final design."),
        f"Impact {p['impact'] * 100:g} % on the vertical wheel loads, lateral {p['lateral'] * 100:g} % of (capacity + trolley) with "
        f"{p['lateral_share'] * 100:g} % of it on one runway, longitudinal {p['longitudinal'] * 100:g} % of the maximum wheel loads. Defaults: ASCE 7-16 section 4.9.",
        f"The crane is a live load: {combo}. Lateral and longitudinal forces are not taken together.",
        "Simple spans, one crane on the runway. The largest dead load moment (midspan) is added to the largest crane moment (slightly off midspan): conservative.",
        "Cb = Cb (F1-1) / 1.4, at most 1.0, because the wheels stand on the top flange (the load tips the beam; ASSUMED rule). The top flange alone resists the lateral force; the height of the rail above it is neglected (Design Guide 7 approach).",
        f"Bearing length of a wheel on the web = 2 × rail height = {2 * p['rail_height'] * 1000:.0f} mm (45° spread through the rail, ASSUMED). Bearing stiffeners at the supports ASSUMED.",
        "Deflections: static wheel loads without impact, no dead load.",
        "NOT checked: fatigue (needs the number of load cycles; see AISC 360 Appendix 3 and Design Guide 7 for the service class), web sidesway "
        "buckling (J10.4), stiffeners, the rail and its clips, the bracket and its welds, end stops and the bumper force.",
    ]
    if p["standard"] == "EN1990":
        notes.append("EN 1990 load factors are used with AISC 360 resistances: for a Eurocode design check EN 1993-6 separately.")
    out = {"input": p, "loads": wl, "factors": {"D": gD, "L": gL, "name": combo}, "moving": mv, "column": column,
           "checks": res["checks"] if res else [], "status": res["status"] if res else "not_covered", "util": res["util"] if res else None,
           "reason": why, "w": w, "Mux": res and res["Mux"], "Muy": res and res["Muy"], "Vu": res and res["Vu"], "Pu": res and res["Pu"],
           "candidates": passing[:8], "suggested": passing[0]["name"] if passing else None, "notes": notes}
    out["svg"] = {"section": section_figure(out).svg(520, 230), "beam": beam_figure(out).svg(520, 230)}
    return out


# ------------------------------------------------------------------------------------------------ drawings
def section_figure(r: dict, title="Crane and runways (not to scale vertically)"):
    from .rebar_draw import CONC, DIM, Fig
    p, wl = r["input"], r["loads"]
    S, a = p["span"], p["approach"]
    u = S / 14.0                                    # drawing unit
    F = Fig(title)
    e = 0.9 * u
    for x, s in ((0.0, -1), (S, 1)):                # column, bracket, runway beam, rail
        F.rect(x + s * e - 0.18 * u, -3.4 * u, x + s * e + 0.18 * u, 2.4 * u, w=0.8, color=CONC, fill="#eef1f3")
        F.poly([(x + s * (e - 0.18 * u), -0.9 * u), (x - s * 0.35 * u, -0.9 * u), (x - s * 0.35 * u, -1.1 * u), (x + s * (e - 0.18 * u), -1.7 * u)], w=0.6)
        for y0, y1, b in ((-0.9, -0.82, 0.24), (-0.82, -0.1, 0.03), (-0.1, 0.0, 0.24), (0.0, 0.14, 0.05)):
            F.rect(x - b * u, y0 * u, x + b * u, y1 * u, w=0.5, fill="#c9d3dc")
    F.rect(-0.4 * u, 0.35 * u, S + 0.4 * u, 0.95 * u, w=0.9, fill="#ffe9a8")
    for x in (0.0, S):
        F.circle(x, 0.26 * u, 0.13 * u, w=0.7, fill="#ffffff")
    F.rect(a - 0.45 * u, 0.95 * u, a + 0.45 * u, 1.35 * u, w=0.8, fill="#f6c177")
    F.line(a, 0.95 * u, a, -1.5 * u, w=0.7)
    F.rect(a - 0.4 * u, -2.1 * u, a + 0.4 * u, -1.5 * u, w=0.7, fill="#dfe6ec")
    F.text(a + 0.55 * u, -1.85 * u, f"{p['capacity']:g} t", size=7.5, anchor="start", bold=True)
    F.text(S / 2, 0.6 * u, f"bridge {p['bridge']:g} t, trolley {p['trolley']:g} t", size=7)
    n = p["wheels"]
    F.text(-0.65 * u, -2.6 * u, f"Pmax = {wl['Pmax']:.1f} kN per wheel (× {n})", size=7.5, anchor="start", color="#b3261e", bold=True)
    F.text(-0.65 * u, -3.1 * u, f"± H = {wl['Hw']:.1f} kN per wheel", size=7, anchor="start")
    F.text(S + 0.65 * u, -2.6 * u, f"Pmin = {wl['Pmin']:.1f} kN per wheel (× {n})", size=7.5, anchor="end", color="#b3261e", bold=True)
    F.dim(0, 1.7 * u, a, 1.7 * u, f"a = {a:g}", off=0.2 * u, color=DIM)
    F.dim(0, 2.3 * u, S, 2.3 * u, f"crane span S = {S:g} m", off=0.3 * u, color=DIM)
    return F


def beam_figure(r: dict, title="Runway beam: wheel positions and envelope of the crane moment"):
    from .rebar_draw import BAR, DIM, HIDDEN, INK, Fig
    p, mv, wl = r["input"], r["moving"], r["loads"]
    L = p["beam_span"]
    F = Fig(title)
    top, Mm = 0.16 * L, mv["M"]["M"]
    F.rect(0, -0.018 * L, L, 0.018 * L, w=0.7, fill="#c9d3dc")
    for x in (0.0, L):
        F.poly([(x, -0.018 * L), (x - 0.022 * L, -0.055 * L), (x + 0.022 * L, -0.055 * L)], w=0.7)
    for x in mv["M"]["wheels"]:
        F.leader(x, 0.018 * L, x, top, f"{wl['Pmax']:.1f} kN", color=BAR, anchor="middle", dy_pt=-3)
    F.line(L / 2, -0.06 * L, L / 2, 0.1 * L, w=0.3, color=HIDDEN, dash=(3, 2))
    k = 0.2 * L / Mm if Mm else 0.0
    y0 = -0.1 * L
    F.line(0, y0, L, y0, w=0.6)
    F.poly([(x, y0 - k * M) for x, M in mv["envelope"]], w=1.1, color=DIM, closed=False)
    xm = mv["M"]["x"]
    F.line(xm, y0, xm, y0 - k * Mm, w=0.5, color=DIM, dash=(2, 2))
    F.text(L / 2, y0 - 0.1 * L, f"Mmax = {Mm:.1f} kN·m at x = {xm:.2f} m (static, no impact)", size=7.5, color=INK, bold=True)
    xs = [0.0, *mv["M"]["wheels"], L]
    for a_, b_ in zip(xs[:-1], xs[1:]):
        if b_ - a_ > 1e-6:
            F.dim(a_, top + 0.05 * L, b_, top + 0.05 * L, f"{b_ - a_:.2f}", off=0.02 * L)
    F.dim(0, y0 - 0.24 * L, L, y0 - 0.24 * L, f"L = {L:g} m", off=0.0)
    return F


# ------------------------------------------------------------------------------------------------ loads on a model
def runway_bays(model: dict) -> list[dict]:
    """Bays a crane can run in: two neighbouring column lines with at least two frames in common."""
    xyz = {n["id"]: (float(n["x"]), float(n["y"]), float(n["z"])) for n in model.get("nodes", [])}
    stacks: dict[tuple, list[float]] = {}
    for e in model.get("elements", []):
        if e.get("type") != "column":
            continue
        a, b = xyz[e["i"]], xyz[e["j"]]
        if abs(a[0] - b[0]) > 1e-4 or abs(a[1] - b[1]) > 1e-4:
            continue
        k = (round(a[0], 4), round(a[1], 4))
        lo, hi = sorted((a[2], b[2]))
        s = stacks.setdefault(k, [lo, hi])
        s[0], s[1] = min(s[0], lo), max(s[1], hi)
    # underside of the floor or roof structure: the lowest node of a column where a member leaves across the bay
    under: dict[tuple, list[tuple[float, int]]] = {}
    for e in model.get("elements", []):
        if e.get("type") not in ("beam", "truss"):
            continue
        a, b = xyz[e["i"]], xyz[e["j"]]
        for q in (a, b):
            for k in (0, 1):
                if abs(a[k] - b[k]) > 0.05:
                    under.setdefault((round(q[0], 4), round(q[1], 4)), []).append((q[2], k))
    grid = model.get("grid") or {}
    names = {ax: {round(float(v["pos"]), 4): str(v["name"]) for v in grid.get(ax, [])} for ax in ("x", "y")}
    warehouse = (model.get("generator") or {}).get("type") == "warehouse"
    out = []
    for run, k in (("y", 0), ("x", 1)):                # runway direction, index of the coordinate across it
        if warehouse and run == "x":
            continue
        lines: dict[float, dict[float, list[float]]] = {}
        for key, s in stacks.items():
            lines.setdefault(key[k], {})[key[1 - k]] = s
        order = sorted(lines)
        across, along = ("x", "y") if run == "y" else ("y", "x")
        for a, b in zip(order[:-1], order[1:]):
            common = sorted(set(lines[a]) & set(lines[b]))
            if len(common) < 2:
                continue
            st = [lines[q][v] for q in (a, b) for v in common]
            z0 = max(t[0] for t in st)
            clear = [z for q in (a, b) for v in common for z, kk in under.get((q, v) if k == 0 else (v, q), []) if kk == k and z > z0 + 0.5]
            na, nb = names[across].get(a, f"{a:g}"), names[across].get(b, f"{b:g}")
            out.append({"id": f"{run}:{na}-{nb}", "name": f"{na}–{nb}", "runway": run, "left": a, "right": b, "left_name": na, "right_name": nb,
                        "width": b - a, "frames": [{"name": names[along].get(v, f"{v:g}"), "pos": v} for v in common],
                        "z0": z0, "z1": min(t[1] for t in st), "clear": min([*clear, min(t[1] for t in st)]),
                        "bay": max(q - p_ for p_, q in zip(common[:-1], common[1:])),
                        "missing": [names[along].get(v, f"{v:g}") for v in sorted(set(lines[a]) ^ set(lines[b])) if common[0] < v < common[-1]]})
    return out


def split_member(m: dict, eid: str, node: dict) -> str:
    """Split a straight member at a node on its axis: the first part keeps the id, the loads are divided, and the steel
    design lengths stay those of the undivided member (KL and Lb unchanged, Cb = 1.0 unless set). Returns the new id."""
    e = next(x for x in m["elements"] if x["id"] == eid)
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in m["nodes"]}
    a, b = xyz[e["i"]], xyz[e["j"]]
    s, L = float(np.linalg.norm(xyz[node["id"]] - a)), float(np.linalg.norm(b - a))
    ids = {x["id"] for x in m["elements"]}
    k = 2
    while f"{eid}-{k}" in ids:
        k += 1
    new = copy.deepcopy(e)
    new["id"], new["i"], e["j"] = f"{eid}-{k}", node["id"], node["id"]
    if e.get("releases"):
        e["releases"] = {**e["releases"], "j": [0] * 6}
        new["releases"] = {**new["releases"], "i": [0] * 6}
    d = e.get("design") or {}
    for part, l in ((e, s), (new, L - s)):
        part["design"] = {**d, "Ky": float(d.get("Ky") or 1.0) * L / l, "Kz": float(d.get("Kz") or 1.0) * L / l,
                          "Lb": float(d.get("Lb") or L), "Cb": float(d.get("Cb") or 1.0)}
        if d.get("Kt"):
            part["design"]["Kt"] = float(d["Kt"]) * L / l
    m["elements"].insert(m["elements"].index(e) + 1, new)
    loads = []
    for ld in m["loads"]:
        if ld.get("element") != eid or ld["kind"] not in ("dist", "point"):
            loads.append(ld)
            continue
        f = L if ld.get("relative") else 1.0
        base = {k_: v for k_, v in ld.items() if k_ != "relative"}
        if ld["kind"] == "point":
            x = float(ld["a"]) * f
            loads.append({**base, "a": x} if x <= s else {**base, "element": new["id"], "a": x - s})
            continue
        pts = [(float(x) * f, float(w)) for x, w in ld["points"]]
        for name, lo, hi in ((eid, 0.0, s), (new["id"], s, L)):
            part = []
            for (x0, w0), (x1, w1) in zip(pts[:-1], pts[1:]):
                u0, u1 = max(x0, lo), min(x1, hi)
                if u1 - u0 > 1e-9:
                    at = lambda u: w0 + (w1 - w0) * (u - x0) / (x1 - x0)        # noqa: E731, B023
                    part += [[u0 - lo, at(u0)], [u1 - lo, at(u1)]]
            if part:
                loads.append({**base, "element": name, "points": [q for i, q in enumerate(part) if not i or q != part[i - 1]]})
    m["loads"] = loads
    return new["id"]


def _runway_node(m: dict, x: float, y: float, z: float) -> str:
    """Node on the column at (x, y) at height z; the column is split there when it has no node yet."""
    for n in m["nodes"]:
        if abs(n["x"] - x) < 1e-3 and abs(n["y"] - y) < 1e-3 and abs(n["z"] - z) < 1e-3:
            return n["id"]
    xyz = {n["id"]: n for n in m["nodes"]}
    for e in m["elements"]:
        if e["type"] != "column":
            continue
        a, b = xyz[e["i"]], xyz[e["j"]]
        if all(abs(q["x"] - x) < 1e-3 and abs(q["y"] - y) < 1e-3 for q in (a, b)) and min(a["z"], b["z"]) < z < max(a["z"], b["z"]):
            k = len(m["nodes"]) + 1
            while f"N{k}" in xyz:
                k += 1
            node = {"id": f"N{k}", "x": a["x"], "y": a["y"], "z": z, "level": max(a.get("level") or 0, b.get("level") or 0), "grid": a.get("grid", "")}
            m["nodes"].append(node)
            split_member(m, e["id"], node)
            return node["id"]
    raise ValueError(f"no column at ({x:g}, {y:g}) at the height {z:g} m")


def apply_crane(model: dict, inp: dict | None, at: dict | None) -> dict:
    """Add the crane load cases to the model. ``at``: {"bay": id of runway_bays, "level": height of the bracket (underside of
    the runway beam), "ecc": column axis to runway axis (default (bay width − crane span) / 2), "frames": "worst" | "each" |
    [names], "impact": true, "wind": true, "longitudinal": false}."""
    at = {"bay": None, "level": None, "ecc": None, "frames": "worst", "impact": True, "wind": True, "longitudinal": False, **(at or {})}
    p = clean(inp)
    wl = wheel_loads(p)
    bays = runway_bays(model)
    if not bays:
        raise ValueError("the model has no two column lines with at least two frames for a runway")
    bay = next((b for b in bays if b["id"] == at["bay"]), None) if at["bay"] else bays[0]
    if bay is None:
        raise ValueError(f"unknown crane bay '{at['bay']}'")
    level = float(at["level"]) if at["level"] not in (None, "") else round(bay["z0"] + 0.7 * (bay["clear"] - bay["z0"]), 2)
    if not bay["z0"] < level < bay["z1"]:
        raise ValueError(f"the runway level must be between {bay['z0']:g} and {bay['z1']:g} m on the columns of this bay")
    ecc = float(at["ecc"]) if at["ecc"] not in (None, "") else (bay["width"] - p["span"]) / 2
    if ecc < 0:
        raise ValueError(f"the crane span {p['span']:g} m does not fit between the column lines ({bay['width']:g} m)")
    warn = []
    if abs(bay["width"] - 2 * ecc - p["span"]) > 0.05:
        warn.append(f"Column lines {bay['width']:g} m apart and eccentricity {ecc:g} m leave {bay['width'] - 2 * ecc:.2f} m between the runways, not the crane span {p['span']:g} m.")
    sec = _BY_NAME.get(p["section"])
    if not sec:
        raise ValueError(f"'{p['section']}' is not an H or I size of the catalogue")
    h_rail = sec["h"] + p["rail_height"]                                      # rail top above the bracket
    if level + h_rail > bay["clear"] - 1e-6:
        warn.append(f"The rail top at {level + h_rail:.2f} m reaches the structure above ({bay['clear']:g} m) before the crane bridge itself is counted: lower the runway or raise the building.")
    if bay["missing"]:
        warn.append(f"Some columns stand on only one of the two lines ({', '.join(bay['missing'])}): the runway beams are taken to span up to {bay['bay']:g} m between the frames with both columns.")
    ys = [f["pos"] for f in bay["frames"]]
    off, n = wl["off"], len(wl["off"])
    if off[-1] > ys[-1] - ys[0]:
        raise ValueError("the runway is shorter than the wheelbase of the crane")

    def shares(wheels):
        """Lever rule: reaction share of each frame for unit loads at the wheel positions along the runway."""
        out: dict[float, float] = {}
        for w in wheels:
            k = min(max(int(np.searchsorted(ys, w)), 1), len(ys) - 1)
            a, b = ys[k - 1], ys[k]
            t = min(max((w - a) / (b - a), 0.0), 1.0)
            for y, v in ((a, 1 - t), (b, t)):
                if v > 1e-12:
                    out[y] = out.get(y, 0.0) + v
        return out

    def worst_at(y):
        best = None
        for t in (off, [-o for o in off]):
            for k in range(n):
                w = [y - t[k] + o for o in t]
                if min(w) < ys[0] - 1e-9 or max(w) > ys[-1] + 1e-9:
                    continue
                s = shares(w)
                if best is None or s.get(y, 0.0) > best[1].get(y, 0.0) + 1e-12:
                    best = (sorted(w), s)
        return best

    pos = {y: worst_at(y) for y in ys}
    pos = {y: v for y, v in pos.items() if v}
    mid = (ys[0] + ys[-1]) / 2
    if at["frames"] == "worst":
        chosen = [min(pos, key=lambda y: (-round(pos[y][1][y], 6), abs(y - mid), y))]
    elif at["frames"] == "each":
        chosen = sorted(pos)
    else:
        want = {str(v) for v in at["frames"]}
        chosen = [f["pos"] for f in bay["frames"] if f["name"] in want and f["pos"] in pos]
        if not chosen:
            raise ValueError("choose at least one frame of this bay")
    fname = {f["pos"]: f["name"] for f in bay["frames"]}

    m = copy.deepcopy(model)
    m.setdefault("combinations", [])
    old = {c["id"] for c in m["load_cases"] if c.get("type") == "crane"}
    m["load_cases"] = [c for c in m["load_cases"] if c["id"] not in old]
    m["loads"] = [l for l in m["loads"] if l["case"] not in old and not l.get("crane")]
    m["combinations"] = [c for c in m["combinations"] if not set(c["factors"]) & old]
    # axes: u across the bay (left to right), v along the runway
    ex, ey, ez = np.eye(3)
    u, v = (ex, ey) if bay["runway"] == "y" else (ey, ex)
    node = {}
    for side, line in (("L", bay["left"]), ("R", bay["right"])):
        for y in ys:
            X = line * u + y * v
            node[side, y] = _runway_node(m, float(X[0]), float(X[1]), level)
    arm = {"L": ecc * u, "R": -ecc * u}

    def nodal(case, side, y, F, r, label, **extra):
        F = np.asarray(F, dtype=float)
        val = [float(q) + 0.0 for q in (*F, *np.cross(r, F))]
        m["loads"].append({"case": case, "kind": "nodal", "node": node[side, y], "values": val, "label": label, **extra})

    # runway beam and rail in the dead load
    dead = next((c["id"] for t in ("sdl", "dead") for c in m["load_cases"] if c.get("type") == t), None)
    w = sec["mass"] * G0 / 1000 + p["rail_weight"] * G0 / 1000
    if dead:
        for k, y in enumerate(ys):
            trib = ((y - ys[k - 1]) if k else 0) / 2 + ((ys[k + 1] - y) if k < len(ys) - 1 else 0) / 2
            for side in "LR":
                nodal(dead, side, y, -w * trib * ez, arm[side], f"Runway beam {p['section']} + rail", crane=True)
    else:
        warn.append("The model has no dead load case: the weight of the runway beam and rail was not added.")
    imp = 1 + p["impact"] if at["impact"] else 1.0
    taken = {c["id"] for c in m["load_cases"]}
    cases, k = [], 1
    ax = "X" if bay["runway"] == "y" else "Y"
    along = "Y" if bay["runway"] == "y" else "X"
    kinds = [("lat", 1), ("lat", -1)] + ([("long", 1), ("long", -1)] if at["longitudinal"] else [])
    for yf in chosen:
        wheels, sh = pos[yf]
        for big in "LR":
            for kind, sgn in kinds:
                while f"CR{k}" in taken:
                    k += 1
                cid = f"CR{k}"
                taken.add(cid)
                line = bay["left_name"] if big == "L" else bay["right_name"]
                name = (f"Crane {p['capacity']:g} t at frame {fname[yf]}, hook near line {line}, "
                        f"{'lateral' if kind == 'lat' else 'longitudinal'} {'+' if sgn > 0 else '−'}{ax if kind == 'lat' else along}")
                tot = np.zeros(3)
                for side in "LR":
                    P = (wl["Pmax"] if side == big else wl["Pmin"]) * imp
                    Lw = wl["Lw_max"] if side == big else wl["Lw_min"]
                    for y, s in sorted(sh.items()):
                        Fv = -P * s * ez
                        nodal(cid, side, y, Fv, arm[side], "Crane wheel loads" + (f" incl. {p['impact'] * 100:g} % impact" if at["impact"] else ""))
                        Fh = sgn * (wl["Hw"] * s * u if kind == "lat" else Lw * s * v)
                        nodal(cid, side, y, Fh, arm[side] + h_rail * ez, f"Crane {'lateral' if kind == 'lat' else 'longitudinal'} force at the rail")
                        tot += Fv + Fh
                m["load_cases"].append({"id": cid, "name": name, "type": "crane"})
                cases.append({"id": cid, "name": name, "resultant": [float(q) for q in tot], "frame": fname[yf],
                              "R_near": wl["Pmax"] * imp * sh[yf], "R_far": wl["Pmin"] * imp * sh[yf], "H": wl["Hw"] * sh[yf] if kind == "lat" else 0.0})
    # combinations: every combination with a live load, once per crane case, with the live load factor on the crane
    typ = {c["id"]: c.get("type") for c in m["load_cases"]}
    base = []
    for c in m["combinations"]:
        fl = [f for q, f in c["factors"].items() if typ.get(q) in ("live", "roof_live") and f > 0]
        t = {typ.get(q) for q in c["factors"]}
        if fl and "seismic" not in t and (at["wind"] or "wind" not in t):
            base.append((c, max(fl)))
    for c, f in base:
        for cr in cases:
            m["combinations"].append({"id": f"{c['id']}-{cr['id']}", "name": f"{c['name']} + {f:g} crane [{cr['id']}]", "factors": {**c["factors"], cr["id"]: f}})
    if not base:
        warn.append("The model has no combination with live load, so the crane cases are not in any combination yet.")
    if at["longitudinal"]:
        warn.append("The longitudinal force acts on the loaded columns in their weak direction. A real runway carries it to a braced bay: model bracing up to the runway level.")
    info = (f"Crane: {p['capacity']:g} t in bay {bay['name']}, runway level {level:g} m, eccentricity {ecc:g} m; load cases "
            f"{', '.join(c['id'] for c in cases)} (one crane; wheel loads {'from the manufacturer' if wl['source'] == 'manufacturer' else 'ESTIMATED'}). "
            "Columns split at the runway level; their buckling lengths stay those of the undivided column.")
    m["notes"] = [t for t in m.get("notes") or [] if not t.startswith("Crane:")] + [info]
    m["crane"] = {"input": {q: (inp or {}).get(q) for q in DEFAULTS if (inp or {}).get(q) is not None}, "at": {**at, "bay": bay["id"], "level": level, "ecc": ecc}}
    notes = [
        "Each case: the hook at its closest approach to one runway, a wheel at the loaded frame, the other wheels at their spacing; the runway "
        "beams (simple spans) share every wheel load between two frames.",
        f"Wheel loads {'include' if at['impact'] else 'do not include'} the vertical impact. The brackets take the vertical load at the eccentricity; the horizontal force acts at the rail top, {h_rail:.2f} m above the bracket.",
        "Crane cases have the type 'crane', because only one of them acts at a time (load cases of type 'live' are added together in the L-alone deflection check).",
        "The crane is not combined with earthquake. A combination of crane and dead load without roof live load is not added.",
        "The runway beams are not members of the model: they are designed in this tool, and give the columns no bracing.",
    ]
    return {"model": m, "summary": {"bay": bay, "level": level, "ecc": ecc, "cases": cases, "n_combinations": len(base) * len(cases), "dead_case": dead,
                                    "removed_cases": sorted(old), "warnings": warn, "notes": notes, "total_vertical": n * (wl["Pmax"] + wl["Pmin"]) * imp}}


# ------------------------------------------------------------------------------------------------ Thai calculation sheet
CHECK_TH = {"flexure": "โมเมนต์ดัดแนวดิ่ง", "biaxial": "โมเมนต์แนวดิ่งร่วมกับแนวราบ (ปีกบนรับแรงราบ)", "longitudinal": "โมเมนต์แนวดิ่งร่วมกับแรงตามแนวราง",
            "shear": "แรงเฉือน (ล้ออยู่ที่จุดรองรับ)", "web_yielding": "เอวครากเฉพาะที่ใต้ล้อ", "web_crippling": "เอวยู่ใต้ล้อ",
            "deflection_v": "การแอ่นตัวแนวดิ่ง", "deflection_h": "การแอ่นตัวแนวราบของปีกบน"}
OPER_TH = {"pendant": "ควบคุมด้วยปุ่มกดแบบสาย (pendant)", "cab": "ควบคุมจากห้องขับ", "remote": "ควบคุมด้วยรีโมต", "hand": "ขับเคลื่อนด้วยมือ"}


def crane_sheet(inp: dict | None, info: dict | None = None) -> str:
    from .tool_sheet import KG, KSC, ToolSheet, bar, esc, f, fr, grid_table, mark, row, rows
    r = crane_design(inp)
    if r["status"] == "not_covered":
        raise ValueError(f"this section is outside the implemented checks: {r['reason']}")
    p, wl, mv, col = r["input"], r["loads"], r["moving"], r["column"]
    S, a, n, L = p["span"], p["approach"], p["wheels"], p["beam_span"]
    lift = p["capacity"] + p["trolley"]
    sec = as_section(_BY_NAME[p["section"]], p["material"])
    g = geometry(sec)
    fy = design_fy(sec, MATERIALS[p["material"]])
    ck = {c["id"]: c for c in r["checks"]}
    kg = lambda v, d=0: f(v * KG, d)                                     # noqa: E731
    T = ToolSheet("รายการคำนวณคานรางเครน", info)
    man = wl["source"] == "manufacturer"
    body = bar("1. ข้อมูลเครน") + rows(
        row("พิกัดยกของเครน", "C", f(p["capacity"]), "ตัน", "in"), row("ช่วงเครน (ระยะระหว่างราง)", "S", f(S), "ม.", "in"),
        row("น้ำหนักสะพานเครน", "Wb", f(p["bridge"]), "ตัน", "in"), row("น้ำหนักรอกและชุดเคลื่อนที่", "Wt", f(p["trolley"]), "ตัน", "in"),
        row("ระยะตะขอเข้าใกล้รางน้อยสุด", "a", f(a), "ม.", "in"),
        row(f"จำนวนล้อต่อราง / ระยะ{'ศูนย์กลางชุดล้อ' if n == 4 else 'ห่างล้อ'}", "n / s", f"{n} / {f(p['wheelbase'])}", "ม.", "in"),
        row("การควบคุมเครน", "", OPER_TH[p["operation"]], "", "in"))
    body += bar("2. น้ำหนักลงล้อ (สถิต ไม่รวมแรงกระแทก)")
    if man:
        body += rows(row("น้ำหนักลงล้อสูงสุด (จากผู้ผลิต)", "Pmax", kg(wl["Pmax"]), "กก.", "in"),
                     row("น้ำหนักลงล้อต่ำสุด (จากผู้ผลิต)" if p["wheel_min"] else "น้ำหนักลงล้อต่ำสุด = (Wb + C + Wt)/n − Pmax", "Pmin", kg(wl["Pmin"]), "กก.", "in" if p["wheel_min"] else "calc"))
    else:
        body += rows(row("Pmax = [Wb/2 + (C + Wt)(S − a)/S] / n", "Pmax", kg(wl["Pmax"]), "กก.", note=f"= [{p['bridge']:g}/2 + {lift:g} × ({S:g} − {a:g})/{S:g}] / {n} ตัน (ประมาณจากน้ำหนัก ต้องยืนยันกับผู้ผลิตเครน)"),
                     row("Pmin = [Wb/2 + (C + Wt) a/S] / n", "Pmin", kg(wl["Pmin"]), "กก."))
    body += rows(row("แรงกระแทกแนวดิ่ง (ASCE 7-16 4.9.3)", "I", f(p["impact"] * 100, 0), "%", "in"),
                 row(f"แรงราบขวางราง {p['lateral'] * 100:g}% ของ (C + Wt) (4.9.4) ต่อล้อ", "Hw", kg(wl["Hw"]), "กก.", note=f"แบ่งให้รางหนึ่งข้าง {p['lateral_share'] * 100:g}% และเฉลี่ยทุกล้อ"),
                 row(f"แรงตามแนวราง {p['longitudinal'] * 100:g}% ของน้ำหนักลงล้อ (4.9.5) ต่อราง", "HL", kg(wl["Lw_max"] * n), "กก."))
    body += f'<div class="fig">{section_figure(r, "หน้าตัดเครนและคานราง (แนวดิ่งไม่ตามมาตราส่วน)").svg(560, 235)}</div>'
    T.page("คานรางเครน", "ข้อมูลเครนและน้ำหนักลงล้อ", "Crane data and wheel loads", body)

    gD, gL = r["factors"]["D"], r["factors"]["L"]
    M = mv["M"]
    two = n == 2 and len(M["wheels"]) == 2
    imp = 1 + p["impact"]
    d = ck["flexure"]["detail"]
    b2 = bar("3. แรงจากน้ำหนักบรรทุกเคลื่อนที่ (คานช่วงเดียว)") + f'<div class="fig">{beam_figure(r, "ตำแหน่งล้อวิกฤตและเส้นขอบเขตโมเมนต์จากเครน").svg(560, 235)}</div>' + rows(
        row("ความยาวช่วงคานราง", "L", f(L), "ม.", "in"),
        row("โมเมนต์สูงสุด P (L − s/2)² / 2L" if two else ("โมเมนต์สูงสุด P L/4 (ล้อเดียวกลางช่วง)" if len(M["wheels"]) == 1 else "โมเมนต์สูงสุดใต้ล้อ (วางล้อกับแรงลัพธ์ห่างกึ่งกลางช่วงเท่ากัน)"), "M,cr", kg(M["M"]), "กก.-ม.", note=f"ที่ x = {M['x']:.2f} ม."),
        row("แรงเฉือนสูงสุด (ล้ออยู่ที่จุดรองรับ)", "V,cr", kg(mv["V"]["R"]), "กก."),
        row(f"น้ำหนักคาน {esc(p['section'])} + ราง {p['rail_weight']:g} กก./ม.", "w", kg(r["w"], 1), "กก./ม."),
        row("โมเมนต์จากน้ำหนักคงที่ w L²/8", "Md", kg(d["Md"]), "กก.-ม."),
        row(f"โมเมนต์ประลัย {gD:g} Md + {gL:g} × {imp:g} M,cr", "Mux", kg(r["Mux"]), "กก.-ม."),
        row(f"โมเมนต์ประลัยแนวราบ {gL:g} M,cr Hw/Pmax", "Muy", kg(r["Muy"]), "กก.-ม."),
        row(f"แรงเฉือนประลัย {gD:g} Vd + {gL:g} × {imp:g} V,cr", "Vu", kg(r["Vu"]), "กก."))
    T.page("คานรางเครน", "แรงภายในคานรางเครน", "Moving loads on the runway beam", b2)

    bx, lo, wy = ck["biaxial"]["detail"], ck["longitudinal"]["detail"], ck["web_yielding"]["detail"]
    c_ = lambda k: ck[k]                                                  # noqa: E731
    ok = lambda k: ck[k]["ratio"] <= 1 + 1e-9                             # noqa: E731
    b3 = bar("4. หน้าตัดคานราง") + rows(
        row("หน้าตัด / ชั้นคุณภาพเหล็ก", "", f"{esc(p['section'])} / {esc(p['material'])}", "", "in"),
        row("กำลังคราก", "Fy", f(fy * 1000 * KSC, 0), "กก./ตร.ซม.", "in"),
        row("โมดูลัสพลาสติก / โมเมนต์ความเฉื่อย", "Zx / Ix", f"{f(g.Zy * 1e6, 0)} / {f(g.Iy * 1e8, 0)}", "ซม.³ / ซม.⁴"),
        row("โมดูลัสพลาสติกของปีกบน tf bf²/4", "Zt", f(bx["Zt"] * 1e6, 1), "ลบ.ซม."),
        row("ระยะไม่มีค้ำยันด้านข้าง (Lp / Lr)", "Lb", f"{f(d['Lb'])} ({f(d['Lp'])} / {f(d['Lr'])})", "ม.", "in"))
    b3 += bar("5. ตรวจสอบกำลัง (AISC 360-16 LRFD)") + rows(
        row(f"φMnx (Cb = Cb,F1-1 / 1.4 = {f(d['Cb'])} น้ำหนักอยู่ที่ปีกบน) [F2/F3]", "φMnx", kg(bx["phiMnx"]), "กก.-ม."),
        row("Mux / φMnx", "", fr(c_("flexure")["ratio"]), "≤ 1.00", ok=ok("flexure")),
        row("φMn ของปีกบนรับแรงราบ 0.90 Fy Zt", "φMnt", kg(bx["phiMnt"]), "กก.-ม."),
        row("Mux/φMnx + Muy/φMnt [H1-1b]", "", fr(c_("biaxial")["ratio"]), "≤ 1.00", ok=ok("biaxial")),
        row(f"แรงตามแนวราง Pu = {kg(lo['Pu'])} กก. ร่วมกับ Mux [H1-1]", "", fr(c_("longitudinal")["ratio"]), "≤ 1.00", ok=ok("longitudinal")),
        row("Vu / φVn [G2.1]", "", f"{kg(r['Vu'])} / {kg(c_('shear')['capacity'])}", "กก.", ok=ok("shear")),
        row("น้ำหนักล้อประลัย", "Pu", kg(r["Pu"]), "กก."),
        row(f"เอวคราก φRn = Fy tw (5k + lb), k = {wy['k'] * 100:.1f} ซม., lb = {wy['lb'] * 100:.1f} ซม. [J10.2]", "φRn", kg(c_("web_yielding")["capacity"]), "กก.", ok=ok("web_yielding")),
        row("เอวยู่ใต้ล้อ [J10.3]", "φRn", kg(c_("web_crippling")["capacity"]), "กก.", ok=ok("web_crippling")))
    dv, dh = c_("deflection_v"), c_("deflection_h")
    b3 += bar("6. การแอ่นตัว (น้ำหนักล้อสถิต ไม่รวมแรงกระแทก)") + rows(
        row(f"แนวดิ่ง / ยอมให้ L/{p['defl_v']:g}", "Δv", f"{f(dv['demand'], 1)} / {f(dv['capacity'], 1)}", "มม.", ok=ok("deflection_v")),
        row(f"แนวราบของปีกบน / ยอมให้ L/{p['defl_h']:g}", "Δh", f"{f(dh['demand'], 1)} / {f(dh['capacity'], 1)}", "มม.", ok=ok("deflection_h")))
    good = r["status"] == "ok"
    gov = max(r["checks"], key=lambda c: c["ratio"])
    b3 += (f'<div class="res {"" if good else "bad"}">{esc(p["section"])} {"ใช้ได้" if good else "ไม่ผ่าน"} อัตราส่วนสูงสุด {fr(r["util"])} ({CHECK_TH[gov["id"]]})</div>')
    T.page("คานรางเครน", f"ตรวจสอบหน้าตัด {esc(p['section'])}", "Runway beam checks", b3)

    rows_ = [["แรงดิ่ง ด้านตะขอเข้าใกล้ (Pmax)", kg(col["Rmax"]), kg(col["Rmax_impact"])], ["แรงดิ่ง ด้านตรงข้าม (Pmin)", kg(col["Rmin"]), kg(col["Rmin_impact"])],
             ["แรงราบขวางราง (±) ต่อเสา", kg(col["lateral"]), "–"], ["แรงตามแนวราง (±) ต่อราง", kg(col["longitudinal"]), "–"],
             ["น้ำหนักคานรางและราง", kg(col["dead"]), "–"]]
    b4 = bar("7. แรงลงเสา (หูช้าง) ที่ระดับคานราง ไม่คูณตัวคูณน้ำหนัก") + grid_table(["แรง", "สถิต (กก.)", f"รวมแรงกระแทก {p['impact'] * 100:g}% (กก.)"], rows_, ["l", "r", "r"])
    b4 += f'<p class="small">ช่วงคานรางสองข้างของเสา {col["L1"]:g} และ {col["L2"]:g} ม. ล้อหนึ่งอยู่ที่เสา</p>'
    b4 += bar("8. สรุปการตรวจสอบ") + grid_table(["รายการ", "มาตรฐาน", "แรงที่เกิด", "กำลัง / ยอมให้", "หน่วย", "อัตราส่วน", "ผล"],
                                             [[CHECK_TH[c["id"]], esc(c["clause"]), f(c["demand"]), f(c["capacity"]), esc(c["unit"]), fr(c["ratio"]), mark(c["ratio"] <= 1 + 1e-9)] for c in r["checks"]],
                                             ["l", "l", "r", "r", "c", "r", "c"])
    b4 += bar("หมายเหตุและข้อจำกัด") + "".join(f'<p class="small">• {t}</p>' for t in (
        "น้ำหนักลงล้อเป็นค่าจากผู้ผลิต" if man else "น้ำหนักลงล้อเป็นค่าประมาณ ต้องใช้ค่าจากผู้ผลิตเครนในการออกแบบขั้นสุดท้าย",
        f"เครนเป็นน้ำหนักบรรทุกจร ใช้สมการ {esc(r['factors']['name'])} แรงราบขวางรางและแรงตามแนวรางไม่กระทำพร้อมกัน",
        "คานช่วงเดียว มีเครนหนึ่งตัวบนราง ปีกบนรับแรงราบทั้งหมด (แนวทาง AISC Design Guide 7) สมมติมีแผ่นเสริมเอวที่จุดรองรับ",
        "ระยะกดของล้อบนเอว = 2 × ความสูงราง (กระจาย 45° สมมติ)",
        "ไม่ได้ตรวจ: ความล้า (fatigue), การโก่งเอวด้านข้าง J10.4, รางและตัวยึดราง, หูช้างและรอยเชื่อม, ตัวกันชนปลายราง"))
    T.page("คานรางเครน", "แรงลงเสาและสรุป", "Column loads and summary", b4)
    return T.html()


# ------------------------------------------------------------------------------------------------ routes
@router.post("/api/tools/crane")
def run_crane(req: dict):
    """{"input": {... see DEFAULTS}, "model": optional} -> runway beam design, column loads and the bays of the model."""
    from .analysis import _r
    with api_errors("Crane runway design"):
        out = crane_design(req.get("input"))
        out["bays"] = runway_bays(req["model"]) if req.get("model") else []
        out["sections"] = [{"name": e["name"], "mass": e["mass"]} for e in sorted(_BY_NAME.values(), key=lambda e: e["mass"])]
        return _r(out)


@router.post("/api/tools/crane/sheet")
def run_crane_sheet(req: dict):
    with api_errors("The crane calculation sheet"):
        return Response(crane_sheet(req.get("input"), req.get("info")), media_type="text/html; charset=utf-8")


@router.post("/api/tools/crane/apply")
def run_crane_apply(req: dict):
    """{"model": {...}, "input": {...}, "at": {"bay", "level", "ecc", "frames", "impact", "wind", "longitudinal"}} -> {"model", "summary"}"""
    with api_errors("The crane loads"):
        return apply_crane(req["model"], req.get("input"), req.get("at"))


__all__ = ["router", "crane_design", "apply_crane", "crane_sheet", "runway_bays", "max_moment", "max_reaction", "wheel_loads"]
