"""RC cantilever retaining wall (กำแพงกันดิน คสล.): stability and reinforcement of a 1 m strip, stand-alone tool.

Units in this module: tonne-force (t), metres; the RC equations of EIT 1008-38 in kgf, cm, ksc as in rc_design.py.
x runs from the toe end (front) to the heel end (back), y up from the underside of the base.

Earth pressure: Rankine active pressure on the vertical plane through the end of the heel, for a cohesionless backfill
with an even slope beta and a uniform surcharge. The resultant is parallel to the slope, so it has a vertical part.
Water behind the wall: hydrostatic pressure, buoyant soil below the water level, uplift under the base falling linearly
from the heel to zero at the toe (no water in front of the wall).

Stability at service loads (factors of safety are inputs):
  * case A, surcharge behind the heel plane only (no help from its weight): overturning about the toe, sliding;
    with a key: also on the level of its underside, friction tan(phi_f) of the soil and active pressure down to that level;
  * case B, surcharge over the heel as well (and the soil on the toe): bearing. The larger bearing pressure of A and B is used.
  * piles instead of soil: pile loads of a rigid cap, horizontal load shared equally.

Strength, load factors of EIT 1008-38 (ACI 318-95 9.2): 1.4 dead load and weight of soil, 1.7 earth and water pressure
and surcharge, 0.9 on dead load that helps:
  * stem: cantilever from the base, 1.7 x pressure, bending and shear at the top of the base;
  * toe on soil: the larger of 1.7 x service bearing pressure (and uplift) less 0.9 x the slab weight, and the bearing pressure in
    equilibrium with the factored loads of the heel cases below (ACI 15.2.1); shear at d from the stem;
  * heel on soil: 1.4 x (soil + slab) + 1.7 x (surcharge + vertical part of the earth pressure) less the bearing pressure
    in equilibrium with the same factored loads (ACI 15.2.1; 1.4D + 1.7H with and without the surcharge on the heel, and
    0.9D + 1.7H), or with that pressure neglected (option); the largest section force over the heel, face of the stem included;
  * piles: factored pile reactions (the rigid cap stays in equilibrium in every factored case).

NOT checked: overall (slope) stability, settlement, drainage, compaction pressure, earthquake, crack width, joints.
"""
from __future__ import annotations

import copy
import math

from fastapi import APIRouter
from fastapi.responses import Response

from .api_util import api_errors
from .footing_design import RHO_TEMP, _chk, _frac, _pile_b0, _vc2, ld_hook, ld_straight
from .rc_design import BARS, GRADES, PHI_B, PHI_V, as_required, rho_balanced, rho_min
from .slab_design import bars_per_m

router = APIRouter()

GW = 1.0                    # t/m3, water
LF_D, LF_H, LF_MIN = 1.4, 1.7, 0.9
FS_MAX = 99.0               # shown instead of infinity
DEFAULTS: dict = {
    # geometry (m)
    "H": 3.0, "Df": 0.8, "t_top": 0.20, "t_bot": 0.25, "batter": "front", "tb": 0.40, "toe": 0.40, "heel": 2.15,
    "key": False, "key_b": 0.30, "key_h": 0.40, "key_x": None,        # key_x: front face from the toe end; None = under the stem
    # backfill
    "gamma": 1.80, "gamma_sat": 2.00, "phi": 30.0, "beta": 0.0, "q": 500.0,        # q in kg/m2
    "hw": None,                                                       # water level above the underside of the base; None = none
    # foundation
    "foundation": "soil", "qa": 10.0, "mu": 0.45, "ca": 0.0,
    "passive": False, "passive_factor": 0.5, "gamma_f": 1.80, "phi_f": 30.0, "c_f": 0.0,
    "toe_soil": "bearing",                                            # weight of the soil on the toe: bearing | all | none
    "piles": [{"x": 0.30, "s": 0.8}, {"x": 1.40, "s": 0.8}, {"x": 2.50, "s": 0.8}], "pile_size": 0.22, "pile_safe": 20.0, "pile_tension": 0.0,
    "pile_lateral": 1.5,
    "heel_bearing": "count",                                          # heel strength: count the bearing pressure of the factored loads | neglect it
    # limits
    "fs_ot": 1.5, "fs_sl": 1.5, "full_contact": True,
    # materials
    "gamma_c": 2.40, "fc": 240.0, "grade": "SD40", "bars": ["DB12", "DB16", "DB20", "DB25"], "temp_bars": ["DB10", "DB12", "DB16"],
    "cover_stem": 0.05, "cover_top": 0.05, "cover_bot": 0.075, "s_min": 0.10, "s_max": 0.30,
}
NUMS = ("H", "Df", "t_top", "t_bot", "tb", "toe", "heel", "key_b", "key_h", "gamma", "gamma_sat", "phi", "beta", "q", "qa", "mu",
        "ca", "passive_factor", "gamma_f", "phi_f", "c_f", "pile_size", "pile_safe", "pile_tension", "pile_lateral", "fs_ot",
        "fs_sl", "gamma_c", "fc", "cover_stem", "cover_top", "cover_bot", "s_min", "s_max")
POSITIVE = ("H", "t_top", "t_bot", "tb", "gamma", "phi", "fs_ot", "fs_sl", "gamma_c", "fc", "cover_stem", "cover_top", "cover_bot",
            "s_min", "s_max")


# ------------------------------------------------------------------------------------------------ inputs
def wall_inputs(inp: dict | None) -> dict:
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in (inp or {}).items() if k in o})
    for k in NUMS:
        if o[k] is None or o[k] == "":
            raise ValueError(f"'{k}' is empty")
        o[k] = float(o[k])
        if not math.isfinite(o[k]) or o[k] < 0:
            raise ValueError(f"'{k}' must not be negative")
    for k in POSITIVE:
        if o[k] <= 0:
            raise ValueError(f"'{k}' must be larger than 0")
    for k in ("hw", "key_x"):
        o[k] = None if o[k] in (None, "") else float(o[k])
    for k in ("key", "passive", "full_contact"):
        o[k] = bool(o[k])
    if o["batter"] not in ("front", "back"):
        raise ValueError("batter must be front or back")
    if o["foundation"] not in ("soil", "piles"):
        raise ValueError("foundation must be soil or piles")
    if o["toe_soil"] not in ("bearing", "all", "none"):
        raise ValueError("toe_soil must be bearing, all or none")
    if o["heel_bearing"] not in ("count", "neglect"):
        raise ValueError("heel_bearing must be count or neglect")
    if o["grade"] not in GRADES:
        raise ValueError(f"unknown rebar grade {o['grade']!r}")
    for k, fb in (("bars", ["DB12", "DB16", "DB20"]), ("temp_bars", ["DB10", "DB12"])):
        o[k] = sorted([b for b in o[k] or [] if b in BARS], key=lambda b: BARS[b][0]) or fb
    if o["t_bot"] < o["t_top"]:
        raise ValueError("the stem must not be thinner at the bottom than at the top")
    if o["H"] + o["Df"] <= o["tb"]:
        raise ValueError("the base is thicker than the total height")
    if not o["phi"] < 50:
        raise ValueError("the friction angle of the backfill must be below 50°")
    if not o["beta"] < o["phi"]:
        raise ValueError("the backfill slope must be flatter than the friction angle of the backfill")
    if o["passive_factor"] > 1:
        raise ValueError("the passive resistance factor must be 1 or less")
    if o["hw"] is not None:
        if o["hw"] <= 0:
            o["hw"] = None
        elif o["hw"] > o["H"] + o["Df"]:
            raise ValueError("the water level is above the top of the wall")
        elif o["gamma_sat"] <= GW:
            raise ValueError("the saturated unit weight must be larger than that of water")
    B = o["toe"] + o["t_bot"] + o["heel"]
    if o["key"]:
        if o["key_b"] <= 0 or o["key_h"] <= 0:
            raise ValueError("the key needs a width and a depth")
        if o["key_x"] is None:
            o["key_x_used"] = o["toe"]
        else:
            o["key_x_used"] = o["key_x"]
        if o["key_x_used"] < 0 or o["key_x_used"] + o["key_b"] > B + 1e-9:
            raise ValueError("the key is outside the base")
    if o["foundation"] == "piles":
        rows = []
        for p in o["piles"] or []:
            x, s = float(p["x"]), float(p["s"])
            if not 0 < x < B:
                raise ValueError(f"the pile row at x = {x:g} m is outside the base (B = {B:.2f} m)")
            if s <= 0:
                raise ValueError("the pile spacing along the wall must be larger than 0")
            rows.append({"x": x, "s": s})
        if len({round(r["x"], 4) for r in rows}) < 2:
            raise ValueError("at least two pile rows are needed: one row cannot take the overturning moment")
        if o["pile_size"] <= 0 or o["pile_safe"] <= 0:
            raise ValueError("enter the pile size and the safe load of a pile")
        o["piles"] = sorted(rows, key=lambda r: r["x"])
    elif o["qa"] <= 0:
        raise ValueError("enter the allowable bearing pressure")
    return o


# ------------------------------------------------------------------------------------------------ earth pressure and geometry
def rankine_ka(phi: float, beta: float = 0.0) -> float:
    """Rankine active coefficient for a slope beta (degrees); the pressure Ka·gamma·z acts parallel to the slope."""
    cb, cp = math.cos(math.radians(beta)), math.cos(math.radians(phi))
    r = math.sqrt(max(cb * cb - cp * cp, 0.0))
    return cb * (cb - r) / (cb + r)


def rankine_kp(phi: float) -> float:
    return math.tan(math.radians(45 + phi / 2)) ** 2


def _poly(pts) -> tuple[float, float]:
    """Area and x of the centroid of a polygon."""
    A = Cx = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        c = x1 * y2 - x2 * y1
        A += c / 2
        Cx += (x1 + x2) * c / 6
    if abs(A) < 1e-12:
        return 0.0, 0.0
    return abs(A), Cx / A


def _clip(pts, y0, below: bool):
    """Part of a polygon below (or above) the level y0."""
    out = []
    inside = (lambda p: p[1] <= y0) if below else (lambda p: p[1] >= y0)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if inside(a):
            out.append(a)
        if inside(a) != inside(b):
            t = (y0 - a[1]) / (b[1] - a[1])
            out.append((a[0] + t * (b[0] - a[0]), y0))
    return out


def pressure_parts(h: float, zw: float | None, o: dict, Ka: float) -> dict:
    """Force (t/m) and arm above the bottom (m) of each part of the active pressure over a height h below the surface.
    zw = depth of the water below the surface (None: no water). soil: effective soil weight, q: surcharge, water: hydrostatic."""
    g, q = o["gamma"], o["q"] / 1000.0
    out = {"q": (Ka * q * h, h / 2)}
    if zw is None or zw >= h:
        out["soil"] = (Ka * g * h * h / 2, h / 3)
        out["water"] = (0.0, 0.0)
    else:
        zw = max(zw, 0.0)
        hb, gb = h - zw, o["gamma_sat"] - GW
        parts = [(Ka * g * zw * zw / 2, hb + zw / 3), (Ka * g * zw * hb, hb / 2), (Ka * gb * hb * hb / 2, hb / 3)]
        P = sum(p for p, _ in parts)
        out["soil"] = (P, sum(p * a for p, a in parts) / P if P else 0.0)
        out["water"] = (GW * hb * hb / 2, hb / 3)
    return out


def _bearing(N: float, xR: float, B: float) -> dict:
    """Soil pressure under a rigid strip of width B: resultant N at xR from the toe, no tension."""
    e = B / 2 - xR
    if N <= 0 or xR <= 0 or xR >= B:
        return {"ok": False, "e": e, "qmax": math.inf, "q0": math.inf, "q1": 0.0, "contact": 0.0}
    if abs(e) <= B / 6 + 1e-12:
        q0, q1 = N / B * (1 + 6 * e / B), N / B * (1 - 6 * e / B)
        return {"ok": True, "e": e, "qmax": max(q0, q1), "q0": q0, "q1": max(q1, 0.0), "contact": B}
    a = xR if e > 0 else B - xR
    qm = 2 * N / (3 * a)
    return {"ok": True, "e": e, "qmax": qm, "q0": qm if e > 0 else 0.0, "q1": 0.0 if e > 0 else qm, "contact": 3 * a}


def _q_at(b: dict, x: float, B: float) -> float:
    c = b["contact"]
    if c >= B - 1e-9:
        return b["q0"] + (b["q1"] - b["q0"]) * x / B
    if b["q0"] > 0:
        return b["q0"] * max(1 - x / c, 0.0)
    return b["q1"] * max(1 - (B - x) / c, 0.0)


def _integrate(fn, a, b, brk=(), n=2):
    """Integral of a piecewise-quadratic function (Simpson on each piece is exact up to cubics)."""
    pts = [a] + sorted(p for p in brk if a < p < b) + [b]
    s = 0.0
    for p, q in zip(pts[:-1], pts[1:]):
        for k in range(n):
            u, v = p + (q - p) * k / n, p + (q - p) * (k + 1) / n
            s += (v - u) / 6 * (fn(u) + 4 * fn((u + v) / 2) + fn(v))
    return s


# ------------------------------------------------------------------------------------------------ the calculation
def _flexure(Mu, d, t, o, kind) -> dict:
    """Bars per metre for Mu (t·m/m); d, t in cm. kind 'stem': minimum 10.5.1 or 4/3 As (10.5.3); 'slab': 7.12 / 10.5.4."""
    fc, fy = o["fc"], GRADES[o["grade"]]
    As = as_required(max(Mu, 0.0) * 1e5, 100.0, d, fc, fy)
    if kind == "stem":
        As_min = max(min(rho_min(fc, fy) * 100 * d, 4 / 3 * As), 0.0015 * 100 * t)      # not below the wall minimum of 14.3.2
    else:
        As_min = RHO_TEMP[o["grade"]] * 100 * t
    need = max(As, As_min) if math.isfinite(As) else 1e6
    smax = min(3 * t, 45.0, o["s_max"] * 100)
    name, s, prov = bars_per_m(need, {"bars": o["bars"], "s_min": o["s_min"]}, smax)
    a = prov * fy / (0.85 * fc * 100)
    Mn = PHI_B * prov * fy * (d - a / 2) / 1e5 if a < 2 * d else 0.0
    return {"Mu": Mu, "d": d, "As_req": As if math.isfinite(As) else None, "As_min": As_min, "bar": name, "s": s, "As": prov,
            "phiMn": Mn, "smax": smax, "rho_max": 0.75 * rho_balanced(fc, fy) * 100 * d}


def _flex_checks(part, th, f, combo) -> list[dict]:
    r = [_chk(f"{part}_flexure", f"{th[0]}: bending", "10.3", f["Mu"], f["phiMn"], "t·m/m",
              {"As required (cm²/m)": f["As_req"] or 0, "As provided (cm²/m)": f["As"], "d (cm)": f["d"]}, combo),
         _chk(f"{part}_asmin", f"{th[0]}: minimum steel", "10.5" if part == "stem" else "7.12", f["As_min"], f["As"], "cm²/m", {}, combo),
         _chk(f"{part}_rhomax", f"{th[0]}: maximum steel 0.75 ρb", "10.3.3", f["As"], f["rho_max"], "cm²/m", {}, combo)]
    for c, t in zip(r, ("โมเมนต์ดัด", "เหล็กเสริมน้อยสุด", "เหล็กเสริมมากสุด 0.75 ρb")):
        c["name_th"] = f"{th[1]}: {t}"
    return r


def _chk_case(case: str, *args, **kw) -> dict:
    return {**_chk(*args, **kw), "combo": case}


def _named(c: dict, name_th: str) -> dict:
    c["name_th"] = name_th
    return c


def wall_design(inp: dict | None) -> dict:
    o = wall_inputs(inp)
    toe, heel, tt, tb0, tb = o["toe"], o["heel"], o["t_top"], o["t_bot"], o["tb"]
    B = toe + tb0 + heel
    Ht = o["H"] + o["Df"]
    hs = Ht - tb                                           # stem above the base
    front = o["batter"] == "front"
    xf0, xb0 = toe, toe + tb0                              # stem faces at the base
    xf1, xb1 = (xb0 - tt, xb0) if front else (xf0, xf0 + tt)      # at the top
    tanb, cosb, sinb = (fn(math.radians(o["beta"])) for fn in (math.tan, math.cos, math.sin))
    Hv = Ht + (B - xb1) * tanb                             # height of the plane at the heel end
    Ka = rankine_ka(o["phi"], o["beta"])
    hw = o["hw"]
    q = o["q"] / 1000.0
    piles = o["foundation"] == "piles"
    fc, fy = o["fc"], GRADES[o["grade"]]
    warn, warn_th = [], []

    # ---- vertical loads: (id, English, Thai, V, x, group)
    gc = o["gamma_c"]
    loads = []

    def add(i, en, th, V, x, grp):
        if V > 1e-12:
            loads.append({"id": i, "name": en, "name_th": th, "V": V, "x": x, "M": V * x, "group": grp})
    add("stem1", "Stem, uniform part", "ผนังส่วนความหนาคงที่", tt * hs * gc, (xf1 + xb1) / 2, "D")
    if tb0 > tt:
        add("stem2", "Stem, tapered part", "ผนังส่วนสอบ", (tb0 - tt) * hs / 2 * gc,
            xf0 + 2 / 3 * (tb0 - tt) if front else xb1 + (tb0 - tt) / 3, "D")
    add("base", "Base slab", "ฐาน", B * tb * gc, B / 2, "D")
    if o["key"]:
        add("key", "Shear key", "เดือยรับแรงเฉือน (Key)", o["key_b"] * o["key_h"] * gc, o["key_x_used"] + o["key_b"] / 2, "D")
    soil = [(xb0, tb), (B, tb), (B, Hv), (xb1, Ht)]
    if hw is not None and hw > tb:
        A1, x1 = _poly(_clip(soil, hw, True))
        A2, x2 = _poly(_clip(soil, hw, False))
        add("soil_sat", "Backfill on the heel, saturated", "ดินถมบนส้น ใต้ระดับน้ำ", A1 * o["gamma_sat"], x1, "D")
        add("soil", "Backfill on the heel, above the water", "ดินถมบนส้น เหนือระดับน้ำ", A2 * o["gamma"], x2, "D")
    else:
        A1, x1 = _poly(soil)
        add("soil", "Backfill on the heel", "ดินถมบนส้น", A1 * o["gamma"], x1, "D")
    cov = max(o["Df"] - tb, 0.0)
    W_toe = toe * cov * o["gamma_f"]
    add("toe_soil", "Soil on the toe", "ดินบนปลายฐานด้านหน้า", W_toe, toe / 2, "toe")
    add("q", "Surcharge on the heel", "น้ำหนักบรรทุกบนผิวดินเหนือส้น", q * (B - xb1), (B + xb1) / 2, "q")

    # ---- active pressure on the plane at the heel end
    pp = pressure_parts(Hv, None if hw is None else Hv - hw, o, Ka)
    Hforces = []
    for k, en, th in (("soil", "Active earth pressure", "แรงดันดินเชิงรุก"), ("q", "Earth pressure from the surcharge", "แรงดันดินจากน้ำหนักบรรทุก"),
                      ("water", "Water pressure", "แรงดันน้ำ")):
        P, arm = pp[k]
        if P > 0:
            c = 1.0 if k == "water" else cosb
            Hforces.append({"id": k, "name": en, "name_th": th, "P": P, "H": P * c, "y": arm, "M": P * c * arm})
    Pav = {"soil": pp["soil"][0] * sinb, "q": pp["q"][0] * sinb}
    add("pav", "Vertical part of the earth pressure", "แรงดันดินส่วนแนวดิ่ง", Pav["soil"] + Pav["q"], B, "pav")
    Hsum = sum(h["H"] for h in Hforces)
    Mo_h = sum(h["M"] for h in Hforces)
    U = GW * (hw or 0.0) * B / 2                           # uplift: triangle, full head at the heel, zero at the toe
    Mu_up = U * 2 * B / 3
    u_at = lambda x: GW * (hw or 0.0) * x / B              # noqa: E731

    # ---- passive resistance (optional)
    D = o["Df"] + (o["key_h"] if o["key"] else 0.0)
    Kp = rankine_kp(o["phi_f"])
    Pp = Kp * o["gamma_f"] * D * D / 2 + 2 * o["c_f"] * math.sqrt(Kp) * D
    Pp_used = Pp * o["passive_factor"] if o["passive"] else 0.0
    if o["key"] and not o["passive"]:
        warn.append("The key works through the passive pressure of the soil in front of it. Passive resistance is switched off, so the "
                    "key adds nothing to the sliding check.")
        warn_th.append("เดือย (Key) ทำงานด้วยแรงดันดินเชิงรับ แต่ปิดการใช้แรงดันดินเชิงรับไว้ เดือยจึงไม่ช่วยในการตรวจการเลื่อนไถล")

    if o["key"] and piles and any(o["key_x_used"] - o["pile_size"] / 2 < r["x"] < o["key_x_used"] + o["key_b"] + o["pile_size"] / 2 for r in o["piles"]):
        warn.append("A pile row stands inside the key: move the key or the piles.")
        warn_th.append("แถวเสาเข็มอยู่ในแนวเดือย (Key) ต้องเลื่อนเดือยหรือเสาเข็ม")

    # ---- sliding on the level of the underside of the key: the key mobilises the soil between, but the active pressure reaches down there too
    key_plane = None
    if o["key"] and o["passive"] and not piles:
        hk = o["key_h"]
        pk = pressure_parts(Hv + hk, None if hw is None else Hv - hw, o, Ka)
        key_plane = {"H": (pk["soil"][0] + pk["q"][0]) * cosb + pk["water"][0],
                     "W": (B - o["key_b"]) * hk * max(o["gamma_f"] - (GW if hw else 0.0), 0.0) + (pk["soil"][0] + pk["q"][0]) * sinb - Pav["soil"] - Pav["q"]
                     - (o["key_b"] * hk * GW if hw else 0.0),
                     "mu": math.tan(math.radians(o["phi_f"])), "c": o["c_f"]}

    # ---- service cases
    def case(cid, with_q, with_toe):
        ls = [w for w in loads if w["group"] in ("D", "pav") or (w["group"] == "q" and with_q) or (w["group"] == "toe" and with_toe)]
        V, MR = sum(w["V"] for w in ls), sum(w["M"] for w in ls)
        Mo = Mo_h + Mu_up
        N = V - U
        xR = (MR - Mo) / N if N > 0 else -1.0
        r = {"id": cid, "V": V, "MR": MR, "Mo": Mo, "U": U, "N": N, "H": Hsum, "xR": xR, "e": B / 2 - xR,
             "loads": [w["id"] for w in ls], "fs_ot": min(MR / Mo, FS_MAX) if Mo > 0 else FS_MAX}
        r["bearing"] = _bearing(N, xR, B)
        contact = r["bearing"]["contact"]
        FR = o["mu"] * max(N, 0.0) + o["ca"] * contact + Pp_used
        r.update(friction=o["mu"] * max(N, 0.0), adhesion=o["ca"] * contact, passive=Pp_used, FR=FR,
                 fs_sl=min(FR / Hsum, FS_MAX) if Hsum > 0 else FS_MAX)
        if key_plane:
            Rk = key_plane["mu"] * max(N + key_plane["W"], 0.0) + key_plane["c"] * contact + Pp_used
            r.update(fs_base=r["fs_sl"], key_H=key_plane["H"], key_FR=Rk, fs_key=min(Rk / key_plane["H"], FS_MAX))
            r["fs_sl"] = min(r["fs_base"], r["fs_key"])
        return r
    cA = case("A", False, o["toe_soil"] == "all")
    cB = case("B", True, o["toe_soil"] in ("all", "bearing"))
    cases = [cA, cB]

    # ---- piles: rigid cap, per metre of wall
    pile_out = None
    if piles:
        rows = o["piles"]
        n = [1 / r["s"] for r in rows]
        sn = sum(n)
        xg = sum(a * r["x"] for a, r in zip(n, rows)) / sn
        Ip = sum(a * (r["x"] - xg) ** 2 for a, r in zip(n, rows))

        def react(N, M):
            """Pile loads (t per pile) for N per metre and the moment M = N xR about the toe."""
            Mg = M - N * xg
            return [N / sn + Mg * (r["x"] - xg) / Ip for r in rows]
        for c in cases:
            c["piles"] = react(c["N"], c["MR"] - c["Mo"])
        Hp = max(Hsum - Pp_used, 0.0) / sn
        pile_out = {"xg": xg, "n_per_m": sn, "Ip": Ip, "H_per_pile": Hp, "rows": [
            {"x": r["x"], "s": r["s"], "A": cA["piles"][k], "B": cB["piles"][k]} for k, r in enumerate(rows)]}

    # ---- stability checks
    st = []
    if not piles:
        st.append(_named(_chk_case("case A", "overturning", "Overturning about the toe, FS required / available", "", o["fs_ot"], cA["fs_ot"], "",
                              {"MR": cA["MR"], "Mo": cA["Mo"]}, ratio=o["fs_ot"] / max(cA["fs_ot"], 1e-9)), "การพลิกคว่ำรอบปลายฐานด้านหน้า"))
        st.append(_named(_chk_case("case A", "sliding", "Sliding, FS required / available", "", o["fs_sl"], cA["fs_sl"], "",
                              {"resistance": cA["key_FR"], "H": cA["key_H"]} if cA["fs_sl"] < cA.get("fs_base", 0) else {"resistance": cA["FR"], "H": Hsum}, ratio=o["fs_sl"] / max(cA["fs_sl"], 1e-9)), "การเลื่อนไถล"))
        w = max(cases, key=lambda c: abs(c["e"]))
        lim = B / 6 if o["full_contact"] else B / 3
        st.append(_named(_chk_case(f"case {w['id']}", "eccentricity", f"Eccentricity |e| ≤ B/{6 if o['full_contact'] else 3}", "", abs(w["e"]), lim, "m",
                              {"contact length": w["bearing"]["contact"]}), "ระยะเยื้องศูนย์ของแรงลัพธ์"))
        w = max(cases, key=lambda c: c["bearing"]["qmax"])
        qmax = min(w["bearing"]["qmax"], 1e4)
        st.append(_named(_chk_case(f"case {w['id']}", "bearing", "Bearing pressure", "", qmax, o["qa"], "t/m²", {"qmin": w["bearing"]["q1"]}),
                         "แรงแบกทานของดิน"))
    else:
        vals = [(p, c["id"], k) for c in cases for k, p in enumerate(c["piles"])]
        hi, lo = max(vals), min(vals)
        st.append(_named(_chk_case(f"case {hi[1]}", "pile_c", f"Pile load, row {hi[2] + 1}", "", max(hi[0], 0.0), o["pile_safe"], "t"), f"แรงอัดในเสาเข็ม แถว {hi[2] + 1}"))
        T = max(-lo[0], 0.0)
        st.append(_named(_chk_case(f"case {lo[1]}", "pile_t", f"Pile uplift, row {lo[2] + 1}", "", T, o["pile_tension"], "t",
                              ratio=(T / o["pile_tension"] if o["pile_tension"] > 0 else (0.0 if T < 1e-9 else FS_MAX))), f"แรงถอนในเสาเข็ม แถว {lo[2] + 1}"))
        st.append(_named(_chk_case("case A", "pile_h", "Horizontal load per pile", "", Hp, o["pile_lateral"], "t",
                              ratio=(Hp / o["pile_lateral"] if o["pile_lateral"] > 0 else (0.0 if Hp < 1e-9 else FS_MAX))), "แรงราบต่อเสาเข็ม 1 ต้น"))

    # ------------------------------------------------------------------------------------------------ strength
    phivc = lambda d: PHI_V * 0.53 * math.sqrt(fc) * 100 * d / 1000          # noqa: E731   t/m, d in cm
    c_st, c_top, c_bot = o["cover_stem"] * 100, o["cover_top"] * 100, o["cover_bot"] * 100
    stg: list[dict] = []
    design: dict = {}

    def slab_flex(Mu, t_cm, cover, kind):
        """Bars with d for the chosen bar size (repeat once the size is known)."""
        db = BARS[o["bars"][0]][0]
        for _ in range(4):
            f = _flexure(Mu, t_cm - cover - db / 2, t_cm, o, kind)
            if abs(BARS[f["bar"]][0] - db) < 1e-9:
                break
            db = max(BARS[f["bar"]][0], db)
        return f

    # stem: pressure on the vertical plane at the back of its foot (a sloping back face under a sloping fill has more soil there)
    hp0 = hs + (xb0 - xb1) * tanb
    ps = pressure_parts(hp0, None if hw is None else hp0 + tb - hw, o, Ka)
    Vs = ps["soil"][0] * cosb + ps["q"][0] * cosb + ps["water"][0]
    Ms = ps["soil"][0] * cosb * ps["soil"][1] + ps["q"][0] * cosb * ps["q"][1] + ps["water"][0] * ps["water"][1]
    f_st = slab_flex(LF_H * Ms, tb0 * 100, c_st, "stem")
    f_st.update(V=Vs, M=Ms, Vu=LF_H * Vs, phiVc=phivc(f_st["d"]))
    stg += _flex_checks("stem", ("Stem", "ผนัง"), f_st, "1.7H")
    stg.append(_named(_chk("stem_shear", "Stem: shear at the top of the base", "11.3", f_st["Vu"], f_st["phiVc"], "t/m", {}, "1.7H"), "ผนัง: แรงเฉือนที่โคนผนัง"))
    db_st = BARS[f_st["bar"]][0]
    ldh = ld_hook(f_st["bar"], fc, fy) * min(1.0, max((f_st["As_req"] or f_st["As"]) / f_st["As"], 0.0) if f_st["As_req"] else 1.0)
    ldh = max(ldh, 8 * db_st, 15.0)
    f_st["ldh"] = ldh
    f_st["lap"] = 1.3 * ld_straight(f_st["bar"], fc, fy)
    design["stem"] = f_st

    # toe and heel
    t_cm = tb * 100
    w_slab = tb * gc

    def heel_down(x, fd, qk):
        """Factored downward load on the heel beyond the section x: (shear, moment about x), t and t·m per metre."""
        ln = B - x
        pts = [(x, tb), (B, tb), (B, Hv), (x, Ht + (x - xb1) * tanb)]
        V, M = w_slab * ln, w_slab * ln ** 2 / 2
        parts = [(pts, o["gamma"])] if hw is None or hw <= tb else [(_clip(pts, hw, True), o["gamma_sat"]), (_clip(pts, hw, False), o["gamma"])]
        for poly, gm in parts:
            if len(poly) > 2:
                ar, xc = _poly(poly)
                V, M = V + ar * gm, M + ar * gm * (xc - x)
        pv = LF_H * (Pav["soil"] + Pav["q"])
        return fd * V + qk * ln + pv, fd * M + qk * ln ** 2 / 2 + pv * ln
    sections = [xb0 + heel * k / 40 for k in range(40)] if heel > 0 else []
    toe_M = heel_top_M = heel_top_V = heel_bot_M = 0.0
    toe_case = heel_case = "1.4D + 1.7(H + L)"
    dp = o["pile_size"]
    Pu_max = 0.0
    pu_row = None
    facs = [("1.4D + 1.7(H + L)", LF_D, True), ("1.4D + 1.7H", LF_D, False), ("0.9D + 1.7H", LF_MIN, False)]

    def factored(fd, wq):
        """Factored vertical load and its moment about the toe; wq: with the surcharge (and the soil on the toe)."""
        NF = MF = 0.0
        for w in loads:
            k = {"D": fd, "pav": LF_H, "q": LF_H if wq else 0.0, "toe": fd if (wq and o["toe_soil"] != "none") else 0.0}[w["group"]]
            NF += k * w["V"]
            MF += k * w["M"]
        return NF - LF_H * U, MF - LF_H * (Mo_h + Mu_up)

    def heel_env(name, fd, wq, up):
        """Envelope of the net shear and moment over the heel; up(x) = (shear, moment) of the upward reactions beyond x.
        The water uplift is left out where it helps and counted where it adds."""
        nonlocal heel_top_M, heel_top_V, heel_bot_M, heel_case
        for x in sections:
            Vd, Md = heel_down(x, fd, LF_H * q if wq else 0.0)
            Vu_, Mu_ = up(x)
            if Md - Mu_ > heel_top_M:
                heel_top_M, heel_case = Md - Mu_, name
            if o["heel_bearing"] == "count" or piles:
                heel_bot_M = max(heel_bot_M, Mu_ - Md + LF_H * _integrate(lambda t: u_at(t) * (t - x), x, B))      # noqa: B023
                heel_top_V = max(heel_top_V, Vu_ - Vd + LF_H * _integrate(u_at, x, B))
            heel_top_V = max(heel_top_V, Vd - Vu_)

    def toe_env(d):
        """Largest moment of the toe at the stem face and shear at d (m) from it: (M, V, case)."""
        sec = max(toe - d, 0.0)
        best = (0.0, "1.4D + 1.7(H + L)")
        Vmax = 0.0
        up_loads = []                                          # (case, upward pressure less the weight, line load at the toe end, breaks)
        if not piles:
            for c in cases:
                b = c["bearing"]
                if b["ok"]:
                    up_loads.append((f"1.7 q (case {c['id']}) − 0.9 D", lambda x, b=b: LF_H * (_q_at(b, x, B) + u_at(x)) - LF_MIN * w_slab, 0.0,
                                     (b["contact"], B - b["contact"])))
            for name, fd, wq in facs:
                NF, MF = factored(fd, wq)
                b = _bearing(NF, MF / NF if NF > 0 else -1.0, B)
                w = fd * (w_slab + (cov * o["gamma_f"] if wq and o["toe_soil"] != "none" else 0.0))
                if b["ok"]:
                    up_loads.append((name, lambda x, b=b, w=w: _q_at(b, x, B) + LF_H * u_at(x) - w, 0.0, (b["contact"], B - b["contact"])))
                elif NF > 0 and MF <= 0:                       # resultant in front of the base: at most the whole load at the toe end
                    up_loads.append((name, lambda x, w=w: LF_H * u_at(x) - w, NF, ()))
            for name, up, P0, brk in up_loads:
                M = P0 * toe + _integrate(lambda x: up(x) * (toe - x), 0, toe, brk)          # noqa: B023
                if M > best[0]:
                    best = (M, name)
                Vmax = max(Vmax, P0 + _integrate(up, 0, sec, brk) if sec > 0 else 0.0)
        else:
            for name, fd, wq in facs:
                P = react(*factored(fd, wq))
                w = fd * (w_slab + (cov * o["gamma_f"] if wq and o["toe_soil"] != "none" else 0.0))
                # piles in front of the stem less slab (and soil) weight; the water uplift acts up too
                M = sum(p / r["s"] * max(toe - r["x"], 0.0) for p, r in zip(P, rows)) - w * toe ** 2 / 2 + LF_H * u_at(toe) * toe ** 2 / 6
                if M > best[0]:
                    best = (M, name)
                Vmax = max(Vmax, sum(p / r["s"] * _frac(sec - r["x"], dp) for p, r in zip(P, rows)) - w * sec + LF_H * u_at(sec) * sec / 2
                           if toe > 0 else 0.0)
        return best[0], Vmax, best[1]
    toe_M, _, toe_case = toe_env(0.0) if toe > 0 else (0.0, 0.0, toe_case)
    if not piles:
        if toe > 0 and any(nm_ == toe_case for nm_, fd, wq in facs if factored(fd, wq)[1] <= 0):
            warn.append(f"Under {toe_case} the resultant falls in front of the base: the toe is designed for the whole load at its end. "
                        "A wider base gives a thinner toe.")
            warn_th.append(f"ที่น้ำหนักประลัย {toe_case} แรงลัพธ์ตกนอกฐานด้านหน้า จึงออกแบบปลายฐานให้รับแรงทั้งหมดที่ปลาย ถ้าขยายฐานจะใช้เหล็กน้อยลง")
        for name, fd, wq in facs if o["heel_bearing"] == "count" else [("1.4D + 1.7(H + L), bearing neglected", LF_D, True)]:
            NF, MF = factored(fd, wq)
            b = _bearing(NF, MF / NF if NF > 0 else -1.0, B)
            if o["heel_bearing"] == "count" and b["ok"]:
                heel_env(name, fd, wq, lambda x: (_integrate(lambda t: _q_at(b, t, B), x, B, (b["contact"], B - b["contact"])),            # noqa: B023
                                                  _integrate(lambda t: _q_at(b, t, B) * (t - x), x, B, (b["contact"], B - b["contact"]))))      # noqa: B023
            else:                                              # neglected, or the resultant is outside the base: no help
                heel_env(name, fd, wq, lambda x: (0.0, 0.0))
    else:
        fpiles = []
        for name, fd, wq in facs:
            NF, MF = factored(fd, wq)
            P = react(NF, MF)
            fpiles.append({"combo": name, "N": NF, "P": P})
            if max(P) > Pu_max:
                Pu_max, pu_row = max(P), rows[P.index(max(P))]
            heel_env(name, fd, wq, lambda x: (sum(p / r["s"] * _frac(r["x"] - x, dp) for p, r in zip(P, rows)),            # noqa: B023
                                              sum(p / r["s"] * max(r["x"] - x, 0.0) for p, r in zip(P, rows))))      # noqa: B023
        pile_out["factored"] = fpiles

    bot_M = max(toe_M, heel_bot_M)
    f_bot = slab_flex(bot_M, t_cm, c_bot, "slab")
    toe_V = toe_env(f_bot["d"] / 100)[1] if toe > 0 else 0.0   # at the effective depth of the bars used
    f_bot.update(Vu=toe_V, phiVc=phivc(f_bot["d"]), combo=toe_case, toe_M=toe_M, heel_M=heel_bot_M)
    nm = ("Base, bottom bars (toe)", "ฐาน เหล็กล่าง (ปลายด้านหน้า)")
    stg += _flex_checks("toe", nm, f_bot, toe_case)
    if toe > 0:
        stg.append(_named(_chk("toe_shear", "Toe: shear at d from the stem", "11.3", toe_V, f_bot["phiVc"], "t/m", {}, toe_case), "ปลายฐานด้านหน้า: แรงเฉือนที่ระยะ d จากผนัง"))
    design["toe"] = f_bot
    f_top = slab_flex(heel_top_M, t_cm, c_top, "slab")
    f_top.update(Vu=heel_top_V, phiVc=phivc(f_top["d"]), combo=heel_case)
    if heel > 0:
        stg += _flex_checks("heel", ("Heel, top bars", "ส้นฐาน เหล็กบน"), f_top, heel_case)
        stg.append(_named(_chk("heel_shear", "Heel: shear (largest, stem face included)", "11.3", heel_top_V, f_top["phiVc"], "t/m", {}, heel_case), "ส้นฐาน: แรงเฉือนสูงสุด (รวมที่ผิวผนัง)"))
    design["heel"] = f_top

    # anchorage (cm)
    room = t_cm - c_bot - BARS[f_bot["bar"]][0]
    stg.append(_named(_chk("stem_anchor", "Stem bars: hook in the base, ldh", "12.5", ldh, room, "cm", {"bar": f_st["bar"]}), "เหล็กผนัง: ระยะฝังงอฉากในฐาน ldh"))

    def anchor(part, f, face_len, top_bar, need_ratio):
        """Bars of the base beyond the stem face: straight if it fits, else a 90-degree hook at the end."""
        k = 1.3 if top_bar and t_cm - c_top > 30 else 1.0
        ls = max(k * ld_straight(f["bar"], fc, fy) * need_ratio, 30.0)
        avail = face_len * 100 - 7.5
        if avail >= ls:
            return ls, avail, False
        return max(ld_hook(f["bar"], fc, fy) * need_ratio, 8 * BARS[f["bar"]][0], 15.0), avail, True
    ratio = lambda f, M: min(1.0, max(M, 0.0) / f["phiMn"]) if f["phiMn"] > 0 else 1.0        # noqa: E731
    for part, f, ln, M, en, th in (("toe", f_bot, toe, toe_M, "Toe bars", "เหล็กปลายฐานด้านหน้า"), ("heel", f_top, heel, heel_top_M, "Heel bars", "เหล็กส้นฐาน")):
        f["hook"] = True
        if ln <= 0 or M <= 0:
            continue
        ld, av, hk = anchor(part, f, ln, part == "heel", ratio(f, M))
        f.update(ld=ld, ld_avail=av, hook=hk)
        stg.append(_named(_chk(f"{part}_anchor", f"{en}: anchorage beyond the stem face ({'90° hook' if hk else 'straight'})", "12.5" if hk else "12.2",
                               ld, max(av, 0.1), "cm", {"bar": f["bar"]}), f"{th}: ระยะฝังเลยผิวผนัง ({'งอฉาก' if hk else 'ปลายตรง'})"))
    # the heel bars also need their length on the toe side
    if heel > 0:
        k = 1.3 if t_cm - c_top > 30 else 1.0
        ls = max(k * ld_straight(f_top["bar"], fc, fy) * ratio(f_top, heel_top_M), 30.0)
        av = (toe + tb0) * 100 - 7.5
        hk2 = av < ls
        if hk2:
            ls = max(ld_hook(f_top["bar"], fc, fy) * ratio(f_top, heel_top_M), 8 * BARS[f_top["bar"]][0], 15.0)
        f_top["hook_toe"] = hk2
        stg.append(_named(_chk("heel_anchor2", f"Heel bars: anchorage past the stem to the toe ({'90° hook' if hk2 else 'straight'})", "12.5" if hk2 else "12.2",
                               ls, max(av, 0.1), "cm", {"bar": f_top["bar"]}), f"เหล็กส้นฐาน: ระยะฝังผ่านผนังไปด้านหน้า ({'งอฉาก' if hk2 else 'ปลายตรง'})"))
    if piles and Pu_max > 0:
        d = f_bot["d"]
        a = dp * 100
        # the pile row at x, the wall is long: no edge across the wall direction
        b0, alpha, where = _pile_b0(pu_row["x"] * 100 - B * 50, 0.0, B * 100, 1e4, a, d)
        cap = PHI_V * _vc2(fc, 1.0, alpha, b0, d) * b0 * d / 1000
        stg.append(_named(_chk("pile_punch", f"Punching at a pile ({where})", "11.12", Pu_max, cap, "t", {"b0 (cm)": b0}), "แรงเฉือนทะลุรอบหัวเสาเข็ม"))

    # key: passive pressure on its front face (full Rankine value, factor 1.7)
    if o["key"]:
        hk = o["key_h"]
        s0 = Kp * o["gamma_f"] * o["Df"] + 2 * o["c_f"] * math.sqrt(Kp)
        s1 = s0 + Kp * o["gamma_f"] * hk
        Vk = (s0 + s1) / 2 * hk
        Mk = s0 * hk * hk / 2 + (s1 - s0) * hk * hk / 3
        f_k = slab_flex(LF_H * Mk, o["key_b"] * 100, c_bot, "slab")
        f_k.update(Vu=LF_H * Vk, phiVc=phivc(f_k["d"]), M=Mk, V=Vk)
        stg += _flex_checks("key", ("Key", "เดือย"), f_k, "1.7 Pp")
        stg.append(_named(_chk("key_shear", "Key: shear at the base", "11.3", f_k["Vu"], f_k["phiVc"], "t/m", {}, "1.7 Pp"), "เดือย: แรงเฉือนที่โคนเดือย"))
        design["key"] = f_k

    # distribution bars
    topt = {"bars": o["temp_bars"], "s_min": o["s_min"]}

    def temp(As, t):
        nme, s, pr = bars_per_m(As, topt, min(3 * t, 45.0, o["s_max"] * 100))
        return {"bar": nme, "s": s, "As": pr, "As_req": As}
    tav = (tt + tb0) / 2 * 100
    wall_h = 0.0020 if fy >= 4000 else 0.0025                # ACI 14.3.3
    wall_v = 0.0012 if fy >= 4000 else 0.0015                # ACI 14.3.2
    design["stem_horizontal"] = temp(wall_h * 100 * tav / 2, tt * 100)            # each face
    design["stem_front"] = temp(wall_v * 100 * tav / 2, tt * 100)
    design["base_long"] = temp(RHO_TEMP[o["grade"]] * 100 * t_cm / 2, t_cm)       # top and bottom, each

    checks = st + stg
    util = max(c["ratio"] for c in checks)
    for v in design.values():
        sp = f"{v['s'] / 100:.3f}"
        v["label"] = f"{v['bar']} @ {sp[:-1] if sp.endswith('0') else sp} m"
    bars = [
        ("1", "Stem, vertical, back face (earth side)", "เหล็กยืนผนัง ด้านดิน", design["stem"], hs + room / 100 + 12 * db_st / 100 - 0.05),
        ("2", "Stem, vertical, front face", "เหล็กยืนผนัง ด้านหน้า", design["stem_front"], hs + room / 100 + 0.15 - 0.05),
        ("3", "Stem, horizontal, each face", "เหล็กนอนผนัง ทั้งสองด้าน", design["stem_horizontal"], None),
        ("4", "Base, top (heel bars)", "เหล็กบนฐาน (ส้นฐาน)", design["heel"], B - 0.15 + 2 * 12 * BARS[f_top["bar"]][0] / 100),
        ("5", "Base, bottom (toe bars)", "เหล็กล่างฐาน (ปลายฐานด้านหน้า)", design["toe"], B - 0.15 + 2 * 12 * BARS[f_bot["bar"]][0] / 100),
        ("6", "Base, along the wall, top and bottom", "เหล็กตามยาวฐาน บนและล่าง", design["base_long"], None),
    ]
    sched = []
    kg = lambda b: BARS[b][1] * 0.785          # noqa: E731   kg/m of bar
    steel = 0.0
    for mk, en, th, b, ln in bars:
        if ln is not None:
            m = ln * 100 / b["s"] * kg(b["bar"])
        else:
            m = 2 * (hs if mk == "3" else B) * 100 / b["s"] * kg(b["bar"])
        steel += m
        sched.append({"mark": mk, "where": en, "where_th": th, "bar": b["bar"], "s": b["s"], "label": b["label"], "As": b["As"], "kg_per_m": m})
    if o["key"]:
        k = design["key"]
        m = 2 * (o["key_h"] + tb) * 100 / k["s"] * kg(k["bar"])
        steel += m
        sched.append({"mark": "7", "where": "Key, U bars", "where_th": "เหล็กเดือยรูปตัวยู", "bar": k["bar"], "s": k["s"], "label": k["label"], "As": k["As"], "kg_per_m": m})
    conc = (tt + tb0) / 2 * hs + B * tb + (o["key_b"] * o["key_h"] if o["key"] else 0.0)

    notes, notes_th = _notes(o, piles)
    out = {"inputs": {k: v for k, v in o.items() if k != "key_x_used"},
           "geometry": {"B": B, "Ht": Ht, "hs": hs, "Hv": Hv, "xf0": xf0, "xb0": xb0, "xf1": xf1, "xb1": xb1,
                        "key_x": o.get("key_x_used")},
           "Ka": Ka, "Kp": Kp, "Pp": Pp, "Pp_used": Pp_used, "loads": loads, "forces": Hforces, "uplift": {"U": U, "M": Mu_up},
           "cases": cases, "piles": pile_out, "stability": st, "strength": stg, "design": design, "schedule": sched,
           "quantities": {"concrete": conc, "steel": steel, "steel_per_m3": steel / conc}, "warnings": warn, "warnings_th": warn_th,
           "notes": notes, "notes_th": notes_th, "util": min(util, FS_MAX), "status": "ok" if util <= 1 + 1e-9 else "fail"}
    _finite(out)
    return out


def _finite(x):
    """Replace infinities (an overturned wall has no bearing pressure) by None so the answer is valid JSON."""
    items = x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()
    for k, v in items:
        if isinstance(v, float) and not math.isfinite(v):
            x[k] = FS_MAX if k == "ratio" else None
        else:
            _finite(v)


def _notes(o, piles) -> tuple[list[str], list[str]]:
    en = ["Earth pressure: Rankine, cohesionless drained backfill, on the vertical plane at the end of the heel (ASSUMED model).",
          ("Water: hydrostatic behind the wall, none in front; uplift falls linearly from the heel to zero at the toe (ASSUMED)."
           if o["hw"] else "No water behind the wall: drains (weep holes and a filter) must keep the backfill dry (ASSUMED)."),
          (f"Passive resistance in front is counted × {o['passive_factor']:g}: make sure that this soil is never dug away."
           if o["passive"] else "Passive resistance in front of the wall is not counted (conservative)."),
          "Soil values and safe loads are your inputs: take them from the soil investigation.",
          ("Heel: the bearing pressure in equilibrium with the factored loads is counted." if o["heel_bearing"] == "count"
           else "Heel: the upward bearing pressure is neglected (conservative).") if not piles else "",
          "Main stem bars run the full height: no curtailment is designed.",
          "NOT checked: overall slope stability, settlement, compaction pressure, earthquake, crack width, movement joints, drainage."]
    th = ["แรงดันดิน: ทฤษฎี Rankine ดินถมไม่มีแรงยึดเหนี่ยวและระบายน้ำได้ คิดที่ระนาบดิ่งปลายส้นฐาน (สมมติ)",
          ("น้ำ: แรงดันสถิตด้านหลังกำแพง ไม่มีน้ำด้านหน้า แรงยกตัวใต้ฐานลดเป็นเส้นตรงจากส้นถึงศูนย์ที่ปลายด้านหน้า (สมมติ)"
           if o["hw"] else "ไม่มีน้ำด้านหลังกำแพง: ต้องมีรูระบายน้ำและชั้นกรองให้ดินถมไม่อิ่มน้ำ (สมมติ)"),
          (f"คิดแรงดันดินเชิงรับด้านหน้า × {o['passive_factor']:g} ต้องมั่นใจว่าดินด้านหน้าจะไม่ถูกขุดออก"
           if o["passive"] else "ไม่คิดแรงดันดินเชิงรับด้านหน้ากำแพง (ปลอดภัยไว้ก่อน)"),
          "คุณสมบัติดินและกำลังรับน้ำหนักเป็นค่าที่ผู้ออกแบบป้อน ต้องมาจากผลสำรวจดิน",
          ("ส้นฐาน: หักแรงแบกทานของดินที่สมดุลกับน้ำหนักบรรทุกประลัยชุดเดียวกัน" if o["heel_bearing"] == "count"
           else "ส้นฐาน: ไม่หักแรงแบกทานของดินใต้ฐาน (ปลอดภัยไว้ก่อน)") if not piles else "",
          "เหล็กยืนหลักของผนังยาวตลอดความสูง ไม่ได้ออกแบบการหยุดเหล็ก",
          "ไม่ได้ตรวจ: เสถียรภาพรวมของลาดดิน การทรุดตัว แรงดันจากการบดอัด แผ่นดินไหว ความกว้างรอยร้าว รอยต่อ และระบบระบายน้ำ"]
    if piles:
        en.insert(3, "Piles: rigid cap, vertical piles, the horizontal load shared equally; the soil under the base carries nothing. Sliding and "
                     "overturning are covered by the pile loads.")
        th.insert(3, "เสาเข็ม: ฐานแข็งเกร็ง เข็มดิ่ง แรงราบแบ่งเท่ากันทุกต้น ดินใต้ฐานไม่รับน้ำหนัก การเลื่อนไถลและพลิกคว่ำตรวจผ่านแรงในเสาเข็ม")
    return [t for t in en if t], [t for t in th if t]


# ------------------------------------------------------------------------------------------------ suggested dimensions
def suggest_dimensions(inp: dict | None) -> dict:
    """Starting proposal: usual proportions, then the narrowest base (5 cm steps) and thicknesses that pass every check."""
    o = wall_inputs({**(inp or {}), "foundation": "soil"} if (inp or {}).get("foundation") != "piles" else inp)
    if o["foundation"] == "piles":
        raise ValueError("dimensions can only be suggested for a base on soil: a pile layout is the designer's choice")
    src = {k: v for k, v in o.items() if k != "key_x_used"}
    src["key_x"] = None
    Ht = o["H"] + o["Df"]
    r5 = lambda v: round(round(v / 0.05 + 1e-9) * 0.05, 3)          # noqa: E731
    tt = max(0.20, r5(Ht / 24))
    tb0 = max(tt, r5(Ht / 14))
    tb = max(0.30, r5(Ht / 12))
    stem_ids = ("stem_flexure", "stem_shear", "stem_rhomax")
    base_ids = ("toe_flexure", "toe_shear", "toe_rhomax", "heel_flexure", "heel_shear", "heel_rhomax", "stem_anchor", "toe_anchor", "heel_anchor", "heel_anchor2")

    def run(tb0, tb, B, toe):
        return wall_design({**src, "t_top": tt, "t_bot": tb0, "tb": tb, "toe": toe, "heel": round(B - toe - tb0, 3)})

    def bad(r, ids):
        return any(c["ratio"] > 1 + 1e-9 for c in r["strength"] if c["id"] in ids)
    for _ in range(40):                                       # stem thickness: independent of the base width
        if not bad(run(tb0, tb, max(0.6 * Ht, 3 * tb0), 0.2 * Ht), stem_ids):
            break
        tb0 = r5(tb0 + 0.05)
    best = None
    for _ in range(20):
        best = None
        B = r5(0.45 * Ht)
        while B <= 1.6 * Ht + 1e-9 and best is None:
            for ratio in (1 / 3, 0.25, 0.2, 0.15, 0.1, 0.4):
                toe = r5(ratio * B)
                if B - toe - tb0 < 0.2:
                    continue
                r = run(tb0, tb, B, toe)
                if all(c["ratio"] <= 1 + 1e-9 for c in r["stability"]) and (best is None or r["util"] < best["util"]):
                    best = r
            B = r5(B + 0.05)
        if best is None:
            raise ValueError("no base width up to 1.6 × the wall height passes the stability checks with these soil values: count the passive "
                             "resistance (with a key), improve the soil, or use piles")
        if not bad(best, base_ids):
            break
        tb = r5(tb + 0.05)
    else:
        raise ValueError("no base thickness was found that passes the strength checks")
    best["suggested"] = True
    if best["status"] != "ok":
        best["warnings"].append("The proposal still fails a check: see the table.")
        best["warnings_th"].append("ขนาดที่เสนอยังไม่ผ่านบางรายการ ดูตารางตรวจสอบ")
    return best


# ------------------------------------------------------------------------------------------------ API
def _payload(req: dict) -> dict:
    from .retaining_wall_draw import pressure_fig, section_fig
    r = suggest_dimensions(req.get("inputs")) if req.get("suggest") else wall_design(req.get("inputs"))
    lang = "th" if req.get("lang") == "th" else "en"
    # no max-width: the dialog shows the drawings at its own width
    r["section_svg"] = section_fig(r, lang).svg(480, 345).replace("max-width:480px;", "", 1)
    r["pressure_svg"] = pressure_fig(r, lang).svg(480, 250).replace("max-width:480px;", "", 1)
    return r


@router.post("/api/tools/retaining-wall")
def run_wall(req: dict):
    """{"inputs": {...see DEFAULTS...}, "suggest": false, "lang": "en"} -> stability, strength, bars, drawings (SVG)."""
    with api_errors("The retaining wall design"):
        return _payload(req)


@router.post("/api/tools/retaining-wall/sheet")
def wall_sheet(req: dict):
    """{"inputs": {...}, "info": {project, owner, location, engineer, ...}} -> Thai calculation sheet (HTML)."""
    from .retaining_wall_sheet import build_sheet
    with api_errors("The retaining wall sheet"):
        doc = build_sheet(wall_design(req.get("inputs")), req.get("info"))
    return Response(doc, media_type="text/html; charset=utf-8")
