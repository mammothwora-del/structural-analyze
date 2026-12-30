"""Cold-formed lip channel purlins (C-lip): quick design tool.

One line of purlins on a sloping roof, 1, 2 or 3 equal spans over the rafters, checked with AISI S100-16 LRFD
(coldformed.py) for the Thai strength combinations of the generator (COMBOS["TH"]). No 3D model is needed.

Loads (kN/m2, per m2 of roof slope except the live load, which is per m2 of plan):
  normal to the roof    wn = (D s + w_self) cos a + L s cos^2 a -/+ W s
  parallel to the roof  wp = (D s + w_self) sin a + L s cos a sin a
s = purlin spacing along the slope, a = roof slope. W is the strength-level pressure of the wind dialog (DPT 1311-50).

Analysis: continuous beam, constant EI, by the three-moment equation; live load on all patterns of loaded spans.
Normal to the roof the purlin spans between rafters; parallel to it, between rafters and sag rods.

ASSUMED (stated in the notes): the sheeting is screwed to the top flange and braces it (switchable); sag rods hold the
purlin against sideways movement and twist, so the bottom flange is unbraced between them; the sheeting takes no part of
the load parallel to the roof; loads pass through the shear centre or the twist is held by the sheeting and sag rods.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
from fastapi import APIRouter
from fastapi.responses import Response

from . import coldformed as cf
from .api_util import api_errors
from .generator import COMBOS
from .rebar_draw import BAR, DIM, HIDDEN, Fig
from .sections import MATERIALS, section_properties
from .steel_catalog import as_section, family
from .steel_design import NotCovered

router = APIRouter()

G0 = 9.80665
# TIS 1228 (cold-formed structural steel), minimum yield strength in MPa
GRADES = {"SSCS330": 205.0, "SSCS400": 245.0, "SSCS490": 285.0, "SSCS540": 400.0}
DEFAULTS = {"span": 6.0, "spacing": 1.0, "slope": 10.0, "spans": 1, "sag_rods": 1, "dead": 0.05, "live": 0.50,
            "wind_up": 0.0, "wind_down": 0.0, "wind_sls": 0.75, "grade": "SSCS400", "fy": None, "section": "auto",
            "sheeting": True, "R": None, "defl_live": 240.0, "defl_total": 180.0, "defl_wind": 240.0, "t_min": None}
E, NU = MATERIALS["SS400"]["E"] * 1000, 0.3
GS = E / (2 * (1 + NU))
N_SUB = 24                                   # stations per part between braced points
CASE = {"DL": "D", "SDL": "D", "LL": "L", "WX": "W"}


def _combos() -> list[tuple[str, str, dict]]:
    """The generator's Thai strength combinations with dead, live and wind."""
    out = []
    for cid, name, fac in COMBOS["TH"]:
        if "EX" in fac or "service" in name.lower():
            continue
        out.append((cid, name, {CASE[k]: v for k, v in fac.items()}))
    return out


def _inputs(req: dict) -> dict:
    p = {**DEFAULTS, **{k: v for k, v in (req or {}).items() if k in DEFAULTS and v is not None}}
    for k in ("span", "spacing", "slope", "dead", "live", "wind_up", "wind_down", "wind_sls", "defl_live", "defl_total", "defl_wind"):
        p[k] = float(p[k])
    p["spans"], p["sag_rods"] = int(p["spans"]), int(p["sag_rods"])
    p["fy"] = float(p["fy"]) if p["fy"] else None
    p["R"] = float(p["R"]) if p["R"] else None
    p["t_min"] = float(p["t_min"]) if p["t_min"] else None
    p["sheeting"] = bool(p["sheeting"])
    bad = [m for ok, m in (
        (0.5 <= p["span"] <= 15, "span must be between 0.5 and 15 m"), (0.2 <= p["spacing"] <= 5, "spacing must be between 0.2 and 5 m"),
        (0 <= p["slope"] <= 60, "roof slope must be between 0 and 60 degrees"), (p["spans"] in (1, 2, 3), "spans must be 1, 2 or 3"),
        (0 <= p["sag_rods"] <= 3, "sag rods per span must be 0 to 3"),
        (min(p["dead"], p["live"], p["wind_up"], p["wind_down"]) >= 0, "loads are entered as positive values"),
        (p["grade"] in GRADES or p["fy"], f"unknown steel grade {p['grade']!r}"),
        (p["fy"] is None or 150 <= p["fy"] <= 552, "Fy must be between 150 and 552 MPa"),
        (p["R"] is None or 0 < p["R"] <= 1, "R must be between 0 and 1"),
        (min(p["defl_live"], p["defl_total"], p["defl_wind"]) > 0, "deflection limits are entered as the n of L/n")) if not ok]
    if bad:
        raise ValueError("; ".join(bad))
    p["fy"] = p["fy"] or GRADES[p["grade"]]
    return p


# ------------------------------------------------------------------------------------------------ continuous beam
def beam(L: float, w: list[float], n_st: int) -> dict:
    """Equal spans L on simple supports, uniform load w[i] on span i (kN/m, positive down). Rows = spans, columns = stations:
    M sagging positive, V, and d = EI times the downward deflection."""
    n = len(w)
    M = np.zeros(n + 1)
    if n > 1:
        A = 4 * np.eye(n - 1) + np.eye(n - 1, k=1) + np.eye(n - 1, k=-1)
        M[1:n] = np.linalg.solve(A, [-(w[i] + w[i + 1]) * L ** 2 / 4 for i in range(n - 1)])
    x = np.linspace(0, L, n_st)
    a, b, q = M[:-1, None], M[1:, None], np.asarray(w, float)[:, None]
    return {"x": x, "M": a * (1 - x / L) + b * x / L + q * x * (L - x) / 2, "V": q * (L / 2 - x) + (b - a) / L,
            "d": q * x * (L ** 3 - 2 * L * x ** 2 + x ** 3) / 24 + a * x * (L - x) * (2 * L - x) / (6 * L) + b * x * (L - x) * (L + x) / (6 * L)}


def _unit_beams(p: dict) -> dict:
    """Unit-load solutions for every live-load pattern: {pattern: (normal, parallel)}; the first pattern has all spans."""
    ns, nb = p["spans"], p["sag_rods"] + 1
    out = {}
    for pat in sorted(itertools.product((1, 0), repeat=ns), reverse=True):
        if not any(pat):
            continue
        maj = beam(p["span"], list(pat), nb * N_SUB + 1)
        sub = beam(p["span"] / nb, [v for v in pat for _ in range(nb)], N_SUB + 1)
        # the parallel-direction result on the stations of the spans (the sag-rod sections take the larger side)
        My, Vy = np.zeros_like(maj["M"]), np.zeros_like(maj["M"])
        for i in range(ns):
            for k in range(nb):
                sl = slice(k * N_SUB, (k + 1) * N_SUB + 1)
                for dst, src in ((My, sub["M"][i * nb + k]), (Vy, sub["V"][i * nb + k])):
                    cur = dst[i, sl]
                    dst[i, sl] = np.where(np.abs(src) > np.abs(cur), src, cur)
        out[pat] = (maj, {"M": My, "V": Vy})
    return out


def _cb(M: np.ndarray) -> float:
    m = np.abs(M)
    mx = m.max()
    if mx < 1e-12:
        return 1.0
    q = len(m) // 4
    return min(12.5 * mx / (2.5 * mx + 3 * m[q] + 4 * m[2 * q] + 3 * m[3 * q]), 3.0)


# ------------------------------------------------------------------------------------------------ one size
def check_size(entry_or_sec: dict, p: dict, units: dict | None = None) -> dict:
    """All checks of one lip channel for the inputs ``p`` (from _inputs)."""
    sec = entry_or_sec if "material" in entry_or_sec else as_section(entry_or_sec, "SS400")
    s = cf.lipc(sec)
    Fy, L, nb = p["fy"] * 1000, p["span"], p["sag_rods"] + 1
    units = units or _unit_beams(p)
    pats = list(units)
    ca, sa, sp_ = math.cos(math.radians(p["slope"])), math.sin(math.radians(p["slope"])), p["spacing"]
    mass = section_properties(sec).A * 7850.0
    sw = mass * G0 / 1000
    qn = {"D": (p["dead"] * sp_ + sw) * ca, "L": p["live"] * sp_ * ca ** 2, "Wd": p["wind_down"] * sp_, "Wu": -p["wind_up"] * sp_}
    qp = {"D": (p["dead"] * sp_ + sw) * sa, "L": p["live"] * sp_ * ca * sa, "Wd": 0.0, "Wu": 0.0}
    Lb = L / nb
    minor = cf.flexure_minor(s, Fy, E, GS, L, Lb)
    vz, vy = cf.shear(s, Fy, E, "z"), cf.shear(s, Fy, E, "y")
    Mnlo = cf.effective_major(s, Fy, E)["Se"] * Fy
    checks: dict[str, dict] = {}
    memo: dict = {}

    def major(sag: bool, cb: float, wind_up: bool):
        lb = 0.0 if sag and p["sheeting"] else Lb
        R = p["R"] if (not sag and wind_up and p["sheeting"]) else None
        cb = 1.0 if lb == 0 or R else max(math.floor(cb * 20) / 20, 1.0)
        key = (lb, cb, R)
        if key not in memo:
            memo[key] = cf.flexure_major(s, Fy, E, GS, lb, cb, R=R)
        return memo[key]

    def keep(cid, name, clause, d, c, unit, combo, where, **extra):
        r = abs(d) / c if c > 0 else math.inf
        if cid not in checks or r > checks[cid]["ratio"]:
            checks[cid] = {"id": cid, "name": name, "clause": clause, "demand": float(abs(d)), "capacity": float(c), "unit": unit,
                           "ratio": float(r), "combo": combo, "where": f"{combo}, {where}", **extra}

    every = tuple([1] * p["spans"])
    base_n, base_p = units[every]
    reactions = {"down": 0.0, "up": 0.0, "parallel": 0.0}
    combos = []
    for cid, name, fac in _combos():
        winds = [k for k in ("Wd", "Wu") if abs(qn[k]) > 0] if "W" in fac else [None]
        combos += [(cid, name, fac, w) for w in winds]
    x = base_n["x"]
    for cid, name, fac, wd in combos:
        # every live-load pattern, also under uplift: live load on the next span unloads it and raises the moment in this one
        for pat in (pats if fac.get("L") and p["live"] > 0 else [every]):
            un, up = units[pat]
            dead_n, live_n = fac.get("D", 0) * qn["D"] + (fac["W"] * qn[wd] if wd else 0.0), fac.get("L", 0) * qn["L"]
            dead_p, live_p = fac.get("D", 0) * qp["D"], fac.get("L", 0) * qp["L"]
            M, V = dead_n * base_n["M"] + live_n * un["M"], dead_n * base_n["V"] + live_n * un["V"]
            Mp, Vp = dead_p * base_p["M"] + live_p * up["M"], dead_p * base_p["V"] + live_p * up["V"]
            tag = cid + {"Wd": " (wind down)", "Wu": " (uplift)", None: ""}[wd]
            R = np.concatenate([V[:, 0], [0.0]]) - np.concatenate([[0.0], V[:, -1]])
            reactions["down"], reactions["up"] = max(reactions["down"], float(R.max())), max(reactions["up"], float(-R.min()))
            # down the slope, on the rafter itself; with sag rods they carry the rest up to the ridge or the eave
            Rp = np.concatenate([Vp[:, 0], [0.0]]) - np.concatenate([[0.0], Vp[:, -1]])
            reactions["parallel"] = max(reactions["parallel"], float(np.abs(Rp).max()))
            for i in range(p["spans"]):
                for k in range(nb):
                    sl = slice(k * N_SUB, (k + 1) * N_SUB + 1)
                    m, mp = M[i, sl], np.abs(Mp[i, sl])
                    cb = _cb(m)
                    for sag in (True, False):
                        sel = m > 1e-12 if sag else m < -1e-12
                        if not sel.any():
                            continue
                        cap = major(sag, cb, wd == "Wu")
                        mm = np.where(sel, np.abs(m), 0.0)
                        j = int(np.argmax(mm))
                        wh = f"span {i + 1}, x = {x[sl][j]:.2f} m"
                        side = "top flange compressed" if sag else "bottom flange compressed"
                        keep("major_top" if sag else "major_bottom", f"Bending normal to the roof, {side} ({cap['limit']})", cap["clause"],
                             mm[j], cap["phiMn"], "kN·m", tag, wh, strength=cap)
                        inter = np.where(sel, mm / cap["phiMn"] + mp / minor["phiMn"], 0.0)
                        j = int(np.argmax(inter))
                        keep("biaxial", "Biaxial bending", "S100 H1.2", inter[j], 1.0, "", tag, f"span {i + 1}, x = {x[sl][j]:.2f} m",
                             parts=[float(mm[j] / cap["phiMn"]), float(mp[j] / minor["phiMn"])])
            if np.abs(Mp).max() > 1e-9:
                i, j = np.unravel_index(int(np.argmax(np.abs(Mp))), Mp.shape)
                keep("minor", f"Bending parallel to the roof ({minor['limit']})", minor["clause"], Mp[i, j], minor["phiMn"], "kN·m", tag,
                     f"span {i + 1}, x = {x[j]:.2f} m", strength=minor)
                i, j = np.unravel_index(int(np.argmax(np.abs(Vp))), Vp.shape)
                keep("shear_flange", "Shear parallel to the roof (flanges)", vy["clause"], Vp[i, j], vy["phiVn"], "kN", tag, f"span {i + 1}")
            i, j = np.unravel_index(int(np.argmax(np.abs(V))), V.shape)
            keep("shear", "Shear of the web", vz["clause"], V[i, j], vz["phiVn"], "kN", tag, f"span {i + 1}, x = {x[j]:.2f} m", strength=vz)
            mv = np.sqrt((M / (cf.PHI_B * Mnlo)) ** 2 + (V / vz["phiVn"]) ** 2)
            i, j = np.unravel_index(int(np.argmax(mv)), mv.shape)
            keep("bending_shear", "Bending + shear of the web", "S100 H2", mv[i, j], 1.0, "", tag, f"span {i + 1}, x = {x[j]:.2f} m")
    if not any(k.startswith("major") for k in checks):
        raise ValueError("there is no load normal to the roof")

    # deflection normal to the roof, unfactored, with the effective inertia at the service stress (S100 L2, App. 1)
    def deflection(cid, name, lim, parts, combo):
        best = None
        for pat in (pats if any(c == "L" for c, _ in parts) else [every]):
            d = sum(v * (units[pat] if c == "L" else units[every])[0]["d"] for c, v in parts)
            M = sum(v * (units[pat] if c == "L" else units[every])[0]["M"] for c, v in parts)
            if best is None or np.abs(d).max() > np.abs(best[0]).max():
                best = (d, M)
        d, M = best
        Ie = cf.effective_major(s, max(round(float(np.abs(M).max()) / s.Sx, -3), 1000.0), E)["Ie"]
        i, j = np.unravel_index(int(np.argmax(np.abs(d))), d.shape)
        keep(cid, f"Deflection, {name} (L/{lim:g})", "", float(np.abs(d).max()) / (E * Ie) * 1000, L / lim * 1000, "mm", combo,
             f"span {i + 1}, x = {x[j]:.2f} m", Ie=Ie)
    if qn["L"] > 0:
        deflection("defl_live", "live load", p["defl_live"], [("L", qn["L"])], "L")
    deflection("defl_total", "dead + live load", p["defl_total"], [("D", qn["D"]), ("L", qn["L"])], "D + L")
    for k, nm in (("Wu", "wind uplift"), ("Wd", "wind down")):
        if qn[k]:
            deflection("defl_" + k.lower(), nm, p["defl_wind"], [("W", p["wind_sls"] * qn[k])], f"{p['wind_sls']:g}W")

    lst = sorted(checks.values(), key=lambda c: -c["ratio"])
    return {"name": sec.get("catalog") or sec.get("name"), "section": sec, "mass": mass, "util": lst[0]["ratio"], "ok": lst[0]["ratio"] <= 1 + 1e-9,
            "governing": lst[0]["name"], "checks": lst, "loads": {"normal": qn, "parallel": qp, "self": sw}, "reactions": reactions,
            "strength": {"phiMnx": cf.PHI_B * Mnlo, "phiMny": minor["phiMn"], "phiVn": vz["phiVn"], "Lb": Lb}}


# ------------------------------------------------------------------------------------------------ the tool
def notes(p: dict) -> list[str]:
    n = [
        "AISI S100-16 (LRFD) effective width method with the Thai load factors 1.4D + 1.7L, 0.75(1.4D + 1.7L) + 1.6W and 0.9D + 1.6W (Ministerial Regulation B.E. 2566, clause 7).",
        ("ASSUMED: the roof sheeting is screwed to the top flange and braces it. Untick this for clip-fixed (boltless) sheeting or tiles."
         if p["sheeting"] else "The top flange is not braced by the roofing: its unbraced length is the distance between rafters and sag rods."),
        "ASSUMED: sag rods stop the purlin from moving sideways and twisting, so the bottom flange (uplift, and at inner supports) is unbraced "
        f"over {p['span'] / (p['sag_rods'] + 1):.2f} m. Rods at mid-depth or near the bottom flange, tied to the ridge, do this; a rod only near the top flange does not.",
        "ASSUMED: all of the load parallel to the roof is carried by the purlin's minor axis between rafters and sag rods (none by the sheeting).",
        "Not checked: web crippling at the rafters (use a cleat bolted through the web), screws, cleats and laps, the sag rods and their anchorage at "
        "the ridge, cladding edge-zone suction unless you typed the edge-zone pressure.",
    ]
    if p["R"]:
        n.append(f"Under uplift the factor R = {p['R']:g} of S100 I6.2.1 (through-fastened sheeting) is used in place of the lateral-torsional and "
                 "distortional checks. R is your value: confirm that the roof meets the conditions of I6.2.1 (depth, spans, screw spacing, sheet).")
    if p["wind_up"] == 0:
        n.append("No wind uplift was entered. Uplift often governs light roofs: take the pressure from Loads > Wind loads (DPT 1311-50).")
    if p["spans"] == 3:
        n.append("With 4 or more equal spans the moment over the inner rafters is up to 7 % larger than the 3-span value used here.")
    if p["spans"] > 1:
        n.append("Continuous purlin: one piece over the inner rafters, or splices that carry the full moment there. Bars that stop at each rafter are simple spans.")
    return n


def run(req: dict) -> dict:
    p = _inputs(req)
    units = _unit_beams(p)
    cands = []
    for e in family("LC"):
        if p["t_min"] and e["t"] * 1000 < p["t_min"] - 1e-9:
            continue
        try:
            cands.append(check_size(e, p, units))
        except NotCovered as exc:
            cands.append({"name": e["name"], "mass": e["mass"], "util": None, "ok": False, "governing": str(exc)})
    cands.sort(key=lambda c: (c["mass"], c["util"] if c["util"] is not None else 99))
    auto = next((c for c in cands if c["ok"]), None)
    want = req.get("section") or "auto"
    if want == "auto":
        sel = auto or min((c for c in cands if c["util"] is not None), key=lambda c: c["util"])
    else:
        sel = next((c for c in cands if c["name"] == want), None)
        if sel is None:
            ent = next((e for e in family("LC") if e["name"] == want), None)
            if ent is None:
                raise ValueError(f"unknown lip channel size {want!r}")
            sel = check_size(ent, p, units)
        if sel["util"] is None:
            raise ValueError(sel["governing"])
    return {"inputs": p, "auto": auto["name"] if auto else None, "selected": sel, "figure": figure(p).svg(560, 150),
            "candidates": [{k: c[k] for k in ("name", "mass", "util", "ok", "governing")} for c in cands], "notes": notes(p)}


def figure(p: dict) -> Fig:
    """The purlin line: rafters, sag rods and the shape of the bending moment for a uniform load."""
    F = Fig()
    L, ns, nb = p["span"], p["spans"], p["sag_rods"] + 1
    tot = L * ns
    u = tot / 24
    F.rect(0, 0, tot, 0.35 * u, w=0.8, fill="#dfe6ee")
    b = beam(L, [1.0] * ns, 41)
    k = 2.2 * u / np.abs(b["M"]).max()
    pts = [(i * L + x, -2.6 * u - k * m) for i in range(ns) for x, m in zip(b["x"], b["M"][i])]
    F.line(0, -2.6 * u, tot, -2.6 * u, w=0.4, color=HIDDEN)
    F.poly(pts, w=0.9, color=BAR, closed=False)
    F.text(tot + 0.4 * u, -2.6 * u, "M", size=7, color=BAR, anchor="start")
    for i in range(ns + 1):
        x = i * L
        F.poly([(x, 0), (x - 0.35 * u, -0.6 * u), (x + 0.35 * u, -0.6 * u)], w=0.7, fill="#ffffff")
    for i in range(ns):
        for r in range(1, nb):
            x = i * L + r * L / nb
            F.line(x, -0.5 * u, x, 0.9 * u, w=0.8, color=DIM, dash=(3, 2))
        F.dim(i * L, 0.35 * u, (i + 1) * L, 0.35 * u, f"{L:.2f} m", off=1.6 * u)
    if nb > 1:
        F.text(L / nb, 1.0 * u, "sag rod", size=6.5, color=DIM, dy_pt=-1)
    return F


# ------------------------------------------------------------------------------------------------ Thai sheet
CHECK_TH = {"major_top": "โมเมนต์ตั้งฉากหลังคา ปีกบนรับแรงอัด", "major_bottom": "โมเมนต์ตั้งฉากหลังคา ปีกล่างรับแรงอัด", "minor": "โมเมนต์ขนานหลังคา",
            "biaxial": "โมเมนต์สองแกน Mx/φMnx + My/φMny", "shear": "แรงเฉือนของเอว", "shear_flange": "แรงเฉือนของปีก",
            "bending_shear": "โมเมนต์ร่วมแรงเฉือนของเอว", "defl_live": "การแอ่นตัว น้ำหนักจร", "defl_total": "การแอ่นตัว D + L",
            "defl_wu": "การแอ่นตัว ลมยก", "defl_wd": "การแอ่นตัว ลมกด"}


def sheet(req: dict, info: dict | None = None) -> str:
    from .calcsheet_coldformed import flexure_rows, limit_th, section_rows
    from .tool_sheet import KG, ToolSheet, bar, esc, f, fr, grid_table, mark, row, rows
    res = run(req)
    p, sel = res["inputs"], res["selected"]
    ck = {c["id"]: c for c in sel["checks"]}
    qn, qp = sel["loads"]["normal"], sel["loads"]["parallel"]
    c = cf.lipc(sel["section"])
    S = ToolSheet("รายการคำนวณแปเหล็กตัวซี", info)
    span_th = {1: "ช่วงเดียว", 2: "ต่อเนื่อง 2 ช่วง", 3: "ต่อเนื่อง 3 ช่วง"}[p["spans"]]
    kg = lambda v: v * KG                                                   # noqa: E731
    th_where = lambda t: esc(t.replace("wind down", "ลมกด").replace("uplift", "ลมยก").replace("span ", "ช่วงที่ ").replace(" m", " ม."))   # noqa: E731
    a = [bar("1. ข้อมูลออกแบบ"),
         rows(row("ช่วงแป (ระยะห่างจันทันหรือโครงถัก)", "L", f(p["span"]), "ม.", "in"), row("ระยะห่างแป วัดตามความลาด", "s", f(p["spacing"]), "ม.", "in"),
              row("ความลาดหลังคา", "α", f(p["slope"], 1), "องศา", "in"), row("ลักษณะช่วง", "", span_th, "", "in"),
              row("จำนวน sag rod ต่อช่วง", "", str(p["sag_rods"]), "เส้น", "in"),
              row("ปีกบนยึดกับแผ่นหลังคาด้วยสกรู (สมมติ)", "", "ใช่" if p["sheeting"] else "ไม่ใช่", "", "in"),
              row("ความยาวปีกล่างไม่มีค้ำยัน = L / (จำนวน sag rod + 1)", "Lb", f(sel["strength"]["Lb"]), "ม.")),
         f'<div class="fig">{figure(p).svg(560, 130)}</div>',
         bar("2. น้ำหนักบรรทุก"),
         rows(row("น้ำหนักวัสดุมุงและอุปกรณ์ (ไม่รวมแป)", "D", f(kg(p["dead"]), 1), "กก./ม.²", "in"),
              row("น้ำหนักบรรทุกจรหลังคา (ต่อพื้นที่ราบ)", "LL", f(kg(p["live"]), 1), "กก./ม.²", "in"),
              row("แรงลมยก / ลมกด (ระดับกำลัง มยผ. 1311-50)", "W", f"{f(kg(p['wind_up']), 1)} / {f(kg(p['wind_down']), 1)}", "กก./ม.²", "in"),
              row("น้ำหนักแป", "w", f(sel["mass"]), "กก./ม."),
              row("คงที่ ตั้งฉาก (D s + w) cos α / ขนาน (D s + w) sin α", "wD", f"{f(kg(qn['D']), 1)} / {f(kg(qp['D']), 1)}", "กก./ม."),
              row("จร ตั้งฉาก LL s cos²α / ขนาน LL s cos α sin α", "wL", f"{f(kg(qn['L']), 1)} / {f(kg(qp['L']), 1)}", "กก./ม."),
              row("ลม ตั้งฉาก ยก / กด = W s", "wW", f"{f(kg(-qn['Wu']), 1)} / {f(kg(qn['Wd']), 1)}", "กก./ม."),
              row("สมการน้ำหนัก (LRFD)", "", "TH1, TH2, TH3", "", note="1.4D + 1.7L,  0.75(1.4D + 1.7L) + 1.6W,  0.9D + 1.6W  กฎกระทรวง พ.ศ. 2566 ข้อ 7")),
         ]
    S.page("ข้อมูลและน้ำหนัก", "ออกแบบแปเหล็กตัวซี: ข้อมูลและน้ำหนักบรรทุก", "Lip channel purlin: input and loads", "".join(a))
    b = [bar("3. หน้าตัด"), section_rows(c, f"{sel['name']} ({p['grade'] if p['fy'] == GRADES.get(p['grade']) else 'กำหนดเอง'})", p["fy"] * 1000, E, sel["mass"])]
    n = 4
    for cid, t in (("major_top", "โมเมนต์ตั้งฉากหลังคา ปีกบนรับแรงอัด"), ("major_bottom", "โมเมนต์ตั้งฉากหลังคา ปีกล่างรับแรงอัด")):
        if cid in ck:
            q = ck[cid]
            b += [bar(f"{n}. {t} (AISI S100-16)"), rows(*flexure_rows(q["strength"], q["demand"], th_where(q["combo"]), kind="calc"))]
            n += 1
    S.page("กำลังรับโมเมนต์", "ออกแบบแปเหล็กตัวซี: กำลังรับโมเมนต์", "Lip channel purlin: section and bending strength", "".join(b))
    d = []
    if "minor" in ck:
        q = ck["minor"]
        d += [bar(f"{n}. โมเมนต์ขนานหลังคา (แกนรอง)"),
              rows(row(f"โมเมนต์ประลัย ({th_where(q['where'])})", "Muy", f(kg(q["demand"]), 1), "กก.-ม."),
                   row(f"กำลังออกแบบ φMny = 0.90 Mny [{limit_th(q['strength']['limit'])}]", "φMny", f(kg(q["capacity"]), 1), "กก.-ม."),
                   row("อัตราส่วน", "", fr(q["ratio"]), "", ok=q["ratio"] <= 1))]
        n += 1
    if "biaxial" in ck:
        q = ck["biaxial"]
        d += [bar(f"{n}. โมเมนต์สองแกน (H1.2)"),
              rows(row(f"Mx/φMnx + My/φMny ({th_where(q['where'])})", "", f"{q['parts'][0]:.2f} + {q['parts'][1]:.2f} = {q['ratio']:.2f}", "≤ 1.00", ok=q["ratio"] <= 1))]
        n += 1
    v = ck["shear"]
    d += [bar(f"{n}. แรงเฉือน (G2.1, H2)"),
          rows(row(f"แรงเฉือนประลัย ({th_where(v['where'])})", "Vu", f(kg(v["demand"]), 0), "กก."),
               row("กำลังออกแบบ φVn = 0.95 Vn (kv = 5.34)", "φVn", f(kg(v["capacity"]), 0), "กก."),
               row("อัตราส่วน", "", fr(v["ratio"]), "", ok=v["ratio"] <= 1),
               row("โมเมนต์ร่วมแรงเฉือน √((M/φMnlo)² + (V/φVn)²)", "", fr(ck["bending_shear"]["ratio"]), "≤ 1.00", ok=ck["bending_shear"]["ratio"] <= 1))]
    n += 1
    d += [bar(f"{n}. การแอ่นตัวตั้งฉากหลังคา (น้ำหนักใช้งาน)"),
          rows(*[row(f"{CHECK_TH[k]} ({esc(ck[k]['combo'])})  Δ / ยอมให้", "", f"{ck[k]['demand']:.1f} / {ck[k]['capacity']:.1f}", "มม.", ok=ck[k]["ratio"] <= 1)
                 for k in ("defl_live", "defl_total", "defl_wu", "defl_wd") if k in ck])]
    n += 1
    d += [bar(f"{n}. แรงที่จุดรองรับต่อแป (ประลัย) สำหรับออกแบบจุดยึด"),
          rows(row("แรงกดสูงสุด / แรงยกสูงสุด", "R", f"{f(kg(sel['reactions']['down']), 0)} / {f(kg(sel['reactions']['up']), 0)}", "กก."),
               row("แรงตามแนวลาดหลังคาที่จันทัน" + (" (ส่วนที่เหลือลงเหล็กยึดแป)" if p["sag_rods"] else ""), "", f(kg(sel["reactions"]["parallel"]), 0), "กก."))]
    g = sel["checks"][0]
    d += [f'<div class="res {"" if sel["ok"] else "bad"}">{"ใช้" if sel["ok"] else "ไม่ผ่าน:"} {esc(sel["name"])} @ {p["spacing"]:.2f} ม.{" ได้" if sel["ok"] else ""}'
          f'  อัตราส่วนสูงสุด {fr(sel["util"])} ({CHECK_TH.get(g["id"], esc(g["name"]))}, {th_where(g["combo"])})</div>',
          '<p class="small">• สมมติ: แผ่นหลังคายึดสกรูช่วยค้ำปีกบน (ตามที่เลือกในข้อ 1) sag rod กันการเคลื่อนตัวด้านข้างและการบิดของแป '
          'และแปรับแรงในแนวขนานหลังคาทั้งหมด</p>'
          '<p class="small">• ไม่ได้ตรวจการยับของเอวที่จุดรองรับ (web crippling) สกรู เพลทยึดแป การต่อทาบ ตัว sag rod และจุดยึดที่สันหลังคา</p>']
    if p["R"]:
        d.append(f'<p class="small">• ลมยกใช้ตัวคูณ R = {p["R"]:g} ตาม S100 I6.2.1 (ค่าที่ผู้ออกแบบกำหนด) แทนการตรวจ LTB และ distortional</p>')
    near = [q for q in res["candidates"] if q["util"] is not None]
    i0 = next((i for i, q in enumerate(near) if q["name"] == sel["name"]), 0)
    near = near[max(0, i0 - 5):i0 + 6]
    d += [bar(f"{n + 1}. ขนาดใกล้เคียง เรียงตามน้ำหนัก"),
          grid_table(["หน้าตัด", "กก./ม.", "อัตราส่วนสูงสุด", "ผล"],
                     [[("<b>%s</b>" if q["name"] == sel["name"] else "%s") % esc(q["name"]), f(q["mass"]), fr(q["util"]), mark(q["ok"])] for q in near],
                     ["l", "r", "r", "c"])]
    S.page("ผลการออกแบบ", "ออกแบบแปเหล็กตัวซี: ตรวจสอบและสรุปผล", "Lip channel purlin: checks and result", "".join(d))
    return S.html()


@router.get("/api/tools/purlin/options")
def options():
    """Defaults, steel grades (MPa) and the lip channel sizes for the dialog."""
    return {"defaults": DEFAULTS, "grades": GRADES, "sizes": [e["name"] for e in family("LC")]}


@router.post("/api/tools/purlin")
def run_purlin(req: dict):
    """{"inputs": {span, spacing, slope, spans, sag_rods, dead, live, wind_up, wind_down (kN/m2), grade | fy, sheeting, R,
    defl_live, defl_total, defl_wind, t_min, "section": "auto" | catalogue name}} -> checks of the chosen size and all sizes"""
    from .analysis import _r
    with api_errors("Purlin design"):
        return _r(run(req.get("inputs") or {}))


@router.post("/api/tools/purlin/sheet")
def purlin_sheet(req: dict):
    """Same inputs plus {"info": {project, owner, location, engineer, license, revision}} -> Thai calculation sheet (HTML)."""
    with api_errors("Purlin design"):
        return Response(sheet(req.get("inputs") or {}, req.get("info") or {}), media_type="text/html; charset=utf-8")


__all__ = ["router", "run", "check_size", "beam", "GRADES", "DEFAULTS"]
