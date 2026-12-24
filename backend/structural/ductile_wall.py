"""Special (ductile) concrete walls to DPT 1301/1302-61 (มยผ. 1301/1302-61) 5.2.11: distributed steel and shear strength, used by wall_design.py when
the seismic system asks for special walls, and boundary elements at the ends of the wall, used by ductile.py.

* Shear 5.2.11.4: Vn = Acv (ac sqrt(fc') + rho_t fy), at most 2.12 Acv sqrt(fc'). The standard gives no strength reduction factor here; phi = 0.60 of
  ACI 318-95 9.3.4.1 is used for all walls (0.85 would be allowed only where the wall is shown to yield in bending first).
* Boundary elements 5.2.11.6.3: where the elastic compressive stress of the gross section under the factored seismic combinations is above 0.2 fc', carried
  on over the storeys where it stays above 0.15 fc'. The displacement method 5.2.11.6.2 is an alternative that is not used.
* Length 5.2.11.6.4 (1): c from strain compatibility at the largest factored axial force of the seismic combinations and nominal strength.

The section is the wall between its end columns with these columns (forces of the shell cuts and of the column members added). Walls that meet the end from
the side are not counted as a flange (reported).

Equations in kgf, cm, ksc; results in kN and m."""
from __future__ import annotations

import math

import numpy as np

from .rc_design import BARS, EPS_CU, ES, KGF_PER_KN, beta1
from .solver import local_axes

K = KGF_PER_KN
PHI_VS = 0.60
AC = (0.795, 0.53)                    # 5.2.11.4.1: hw/lw <= 1.5 and >= 2.0
BE_STEP = 20.0                        # cm, largest distance between the bars of a boundary element along the wall
FAR = 1e-3


def alpha_c(q: float) -> float:
    return float(np.interp(q, [1.5, 2.0], AC))


# --------------------------------------------------------------------------------------------- for wall_design.py
def end_columns(model: dict, P) -> list[list[dict]]:
    """Columns that stand at the two ends of a wall along its height: [[{"id", "lo", "hi", "up", "hc", "bc"}], [...]]; hc along the wall."""
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    out = []
    for s in (P.s0, P.s1):
        p, here = P.at(s, 0.0)[:2], []
        for e in model["elements"]:
            if "column" not in (e.get("type"), e.get("role")) or e["i"] not in xyz or e["j"] not in xyz:
                continue
            a, b = xyz[e["i"]], xyz[e["j"]]
            if np.hypot(*(a[:2] - p)) > FAR or np.hypot(*(b[:2] - p)) > FAR or min(max(a[2], b[2]), P.z1) - max(min(a[2], b[2]), P.z0) < FAR:
                continue
            sec = model["sections"][e["section"]]
            w, h = float(sec.get("b") or sec.get("bf") or sec.get("d") or 0.0), float(sec.get("h") or sec.get("d") or 0.0)
            _, R = local_axes(a, b, float(e.get("roll", 0.0)))
            cy, cz = abs(float(R[1] @ P.ex)), abs(float(R[2] @ P.ex))
            here.append({"id": e["id"], "lo": float(min(a[2], b[2])), "hi": float(max(a[2], b[2])), "up": bool(b[2] > a[2]), "hc": w * cy + h * cz, "bc": w * cz + h * cy, "axis": "h" if cz > cy else "b",
                         "straight": max(cy, cz) > 0.999})
        out.append(here)
    return out


def section_forces(P, D, res: dict, combos, quake: set, cols) -> list[dict]:
    """Factored forces of the wall with its end columns at every cut of the seismic combinations (kN, m about the middle of the wall), and the stress of the
    gross section (kPa) at both ends."""
    rects = [[0.0, P.lw, P.t]]
    for k, here in enumerate(cols):
        if here:
            c, x = here[0], 0.0 if k == 0 else P.lw
            rects[0][k] = x + (c["hc"] / 2 if k == 0 else -c["hc"] / 2)
            rects.append([x - c["hc"] / 2, x + c["hc"] / 2, c["bc"]])
    A = sum((b - a) * w for a, b, w in rects)
    xc = sum((b - a) * w * (a + b) / 2 for a, b, w in rects) / A
    I_ = sum(w * (b - a) ** 3 / 12 + (b - a) * w * ((a + b) / 2 - xc) ** 2 for a, b, w in rects)
    x0, x1 = min(r[0] for r in rects), max(r[1] for r in rects)
    fac_of = dict(combos)
    out = []
    z = np.asarray(D["z"], dtype=float)

    def col(c, key, fac):
        q = np.zeros(len(z))
        for case, f in fac.items():
            r = (res["cases"].get(case) or {}).get("elements", {}).get(c["id"])
            if r is None:
                continue
            x = np.asarray(r["x"], dtype=float)
            h = c["lo"] + x if c["up"] else c["hi"] - x
            o = np.argsort(h, kind="stable")
            q += f * np.interp(z, h[o], np.asarray(r[key], dtype=float)[o])
        return np.where((z >= c["lo"] - FAR) & (z <= c["hi"] + FAR), q, 0.0)
    for i, cid in enumerate(D["combo"]):
        fac = fac_of[cid]
        if not quake & set(fac):
            continue
        C, M, Mc = D["cut"][i][:, 0].copy(), D["cut"][i][:, 3] + D["cut"][i][:, 0] * (P.lw / 2 - xc), np.zeros(len(z))
        for k, here in enumerate(cols):
            for c in here:
                N = -col(c, "N", fac)
                C += N
                M += N * ((0.0 if k == 0 else P.lw) - xc)
                Mc += np.abs(col(c, "My" if c["axis"] == "h" else "Mz", fac))                 # sign left open: added to the side that is worse
        for j in range(len(z)):
            s1, s0 = C[j] / A + (M[j] + Mc[j]) * (x1 - xc) / I_, C[j] / A + (-M[j] + Mc[j]) * (xc - x0) / I_
            out.append({"combo": cid, "z": float(z[j]), "C": float(C[j]), "M": float(abs(M[j]) + Mc[j]), "s": (float(s0), float(s1))})
    return out


def demands(P, D, res, model, combos, quake) -> dict:
    """What the special rules need of one wall: columns at its ends, stresses, largest axial force."""
    cols = end_columns(model, P)
    f = section_forces(P, D, res, combos, quake, cols)
    top = max(f, key=lambda q: max(q["s"]), default=None)
    fc = P.fc / K * 1e4                                                                            # ksc to kPa
    return {"cols": cols, "stress": max(top["s"]) / fc if top else 0.0, "combo": top["combo"] if top else "", "z": top["z"] if top else P.z0, "C": max((q["C"] for q in f), default=0.0),
            "Cmin": min((q["C"] for q in f), default=0.0), "need": False, "hw_lw": P.hw / P.lw}


def mark_boundaries(piers) -> None:
    """5.2.11.6.3 for all walls: needed above 0.2 fc', carried on to the walls above and below where the stress is still 0.15 fc' or more."""
    have = [P for P in piers if getattr(P, "sp", None)]
    for P in have:
        P.sp["need"] = P.sp["stress"] > 0.20 + 1e-9
    by = {i: P for P in have for i in P.ids}
    todo = [P for P in have if P.sp["need"]]
    while todo:
        P = todo.pop()
        for q in P.below + P.above:
            Q = by.get(q["id"])
            if Q is not None and not Q.sp["need"] and Q.sp["stress"] >= 0.15 - 1e-9:
                Q.sp["need"] = True
                todo.append(Q)


# --------------------------------------------------------------------------------------------- strain compatibility of the whole section
def neutral_axis(rects, x, As, fc, fy, P) -> tuple[float, float]:
    """(c, Mn about the middle) for compression at the low end; rects [(xa, xb, width)] and bars in cm from the compressed face, P kgf."""
    x, As = np.asarray(x, float), np.asarray(As, float)
    L = max(r[1] for r in rects)

    def force(c):
        a = min(beta1(fc) * c, L)
        fs = np.clip(ES * EPS_CU * (c - x) / c, -fy, fy) - np.where(x < a, 0.85 * fc, 0.0)
        cc = [(0.85 * fc * w * max(min(b, a) - s, 0.0), (s + min(b, a)) / 2) for s, b, w in rects]
        return sum(f for f, _ in cc) + float(fs @ As), sum(f * (L / 2 - m) for f, m in cc) + float((fs * As) @ (L / 2 - x))
    lo, hi = 1e-3 * L, 20 * L
    if force(hi)[0] < P:
        return L, 0.0
    for _ in range(80):
        c = math.sqrt(lo * hi)
        if force(c)[0] < P:
            lo = c
        else:
            hi = c
    return hi, force(hi)[1]


# --------------------------------------------------------------------------------------------- boundary elements
def _end_bars(g, k, length, hc, bar):
    """Positions (cm from the end of the wall panel) of the bars of a boundary region at one end: those of the design, then the same size at <= 20 cm."""
    rb = g["rebar"]
    db = BARS[bar][0]
    x0 = rb["cover"] + BARS[rb["h"]["bar"]][0] + db / 2
    e = rb["ends"]
    if hc:                                                                         # the web beside a column
        a, b = hc / 2 + 5.0, hc / 2 + length - 5.0
        n = max(math.ceil((b - a) / BE_STEP - 1e-9), 1)
        return [a + (b - a) * i / n for i in range(n + 1)]
    xs = [x0 + i * (e["step"] if e else 10.0) for i in range(e["cols"] if e else 1)]
    last = length - rb["cover"] - db / 2 - 1.0
    if last - xs[-1] > 4.0:
        n = math.ceil((last - xs[-1]) / BE_STEP - 1e-9)
        a = xs[-1]
        xs += [a + (last - a) * (i + 1) / n for i in range(n)]
    return xs


def _hoops(g, xs, length, bars, free: bool, tied: bool):
    """Hoops around the bars at ``xs`` in a length of the wall (cm): bar, spacing, limits and the steel ratios. ``tied``: only 5.2.11.6.5 (1)."""
    from .ductile import floor_s
    rb, t, fc, fy = g["rebar"], g["t"] * 100, g["fc"], g["fy"]
    c, legs = rb["cover"], len(xs)
    step = max(np.diff(xs)) if len(xs) > 1 else 0.0
    best = None
    for tie in bars:
        ds, Ab = BARS[tie]
        hx = max(step, t - 2 * c - ds)
        s0 = min(max(10 + (35 - hx) / 3, 10.0), 15.0)
        db = BARS[g["be_bar"]][0]
        lim = {"thickness / 4": min(t, length) / 4, "6 db": 6 * db, "s0 (5.2-16)": s0} if not tied else {"200 mm": 20.0, "16 db": 16 * db, "48 dh": 48 * ds, "thickness": t}
        core = length - (c if free else 0.0) - ds, t - 2 * c - ds
        r = max(0.3 * (t * length / ((length - (c if free else 0.0)) * (t - 2 * c)) - 1), 0.09) * fc / fy if not tied else 0.0
        s = min(lim.values())
        if not tied:
            s = min(s, legs * Ab / (r * core[0]), 2 * Ab / (r * core[1]))
        q = {"bar": tie, "s": max(floor_s(s), 5.0), "limits": lim, "s_lim": min(lim.values()), "hx": hx, "Ash": [r * core[0], r * core[1]], "Ab": Ab, "legs": [legs, 2], "ok": floor_s(s) >= 5.0 - 1e-9}
        w = Ab / q["s"]
        if best is None or (q["ok"], -w) > (best[0], -best[1]):
            best = (q["ok"], w, q)
    return best[2]


def special_walls(model: dict, res: dict, wln: dict, opt: dict, column=None) -> tuple[list[dict], list[dict], dict]:
    """(types of special walls with "ductile" checks and "boundary" bars, not covered, {column element: reason for hoops over the whole height}).

    ``wln``: a wall_design made with the special rules. ``column``: element id -> its bars [(across, along h) offsets cm, area cm2] or None."""
    from .ductile import _chk, _judge
    out, nc, ends = [], [], {}
    bars = [b for b in opt["hoops"]]
    for b in wln["not_covered"]:
        nc.append({"part": "walls", "label": b["label"], "reason": b["reason"] + "; coupling beams (5.2.11.7) are not covered", "reason_th": "ผนังนี้ยังไม่ได้ออกแบบ รวมถึงคานยึดควบ (ข้อ 5.2.11.7)"})
    for g0 in wln["groups"]:
        sp = g0.get("special")
        if not sp:
            continue
        g = {**g0, "rebar": dict(g0["rebar"])}
        rb, t, lw, fc, fy = g["rebar"], g["t"] * 100, g["lw"] * 100, g["fc"], g["fy"]
        r, Acv = math.sqrt(fc), t * lw
        Vu = sp["Vu"] * K
        ch = []
        rho_t, rho_l = rb["h"]["As"] / (100 * t), rb["v"]["As"] / (100 * t)
        small = Vu <= 0.265 * Acv * r
        lo = 0.0025 if not small else None
        if lo:
            ch.append(_chk("rho_min", "Horizontal steel of the web", "เหล็กนอนในผนัง ρt ≥ 0.0025", "5.2.11.2.1", lo, rho_t, ""))
            ch.append(_chk("rho_min", "Vertical steel of the web", "เหล็กยืนในผนัง ρl ≥ 0.0025", "5.2.11.2.1", lo, rho_l, ""))
        ch.append(_chk("tie_s", "Spacing of the web bars", "ระยะเรียงเหล็กในผนัง ≤ 450 มม.", "5.2.11.2.1", max(rb["v"]["s"], rb["h"]["s"]), 45.0, "cm"))
        if Vu > 0.53 * Acv * r:
            ch.append(_chk("curtains", "Two layers of bars", "เหล็กผนัง 2 ชั้น", "5.2.11.2.2", 2, rb["layers"], "layers"))
        used = sp.get("As_other", 0.0) / (100 * t)
        Vn = Acv * (sp["ac"] * r + max(rho_t - used, 0.0) * fy)
        top = 2.12 * Acv * r
        ch.append(_chk("shear", "Shear strength of the wall", "กำลังรับแรงเฉือนของผนัง", "5.2.11.4 (5.2-18)", Vu / K, PHI_VS * min(Vn, top) / K, "kN",
                       {"alpha_c": sp["ac"], "hw / lw": sp["hw_lw"], "rho_t": rho_t, "Vn (kN)": Vn / K, "Vn max (kN)": top / K, "phi": PHI_VS}, sp["combo"], where=sp["where"]))
        if sp["hw_lw"] <= 2.0:
            ch.append(_chk("rho_min", "Vertical steel not less than the horizontal", "ρl ≥ ρt เมื่อ hw/lw ≤ 2.0", "5.2.11.4.3", rho_t, rho_l, ""))
        # ---- section with the end columns
        ecs = sp["cols"]                                                                              # per end: {"ids", "hc", "bc"} or None
        free = [ec is None for ec in ecs]
        e = rb["ends"]
        be_bar = e["bar"] if e else max(rb["v"]["bar"], "DB12", key=lambda b: BARS[b][0])
        g["be_bar"] = be_bar
        hc = [0.0 if ec is None else ec["hc"] * 100 for ec in ecs]
        x_, a_ = _web_bars(g)
        c = 0.0
        for side in (0, 1):
            h0, h1 = hc[side], hc[1 - side]
            L0 = lw + h0 / 2 + h1 / 2
            rects = [(h0, L0 - h1, t)] + ([(0.0, h0, ecs[side]["bc"] * 100)] if h0 else []) + ([(L0 - h1, L0, ecs[1 - side]["bc"] * 100)] if h1 else [])
            xs = (x_ if side == 0 else lw - x_) + h0 / 2
            keep = (xs > h0) & (xs < L0 - h1)
            X, A = list(xs[keep]), list(a_[keep])
            for ec, at in ((ecs[side], h0 / 2), (ecs[1 - side], L0 - h1 / 2)):
                for i in (ec or {}).get("ids", [])[:1]:
                    for off, area in (column(i, ec["axis"]) if column else None) or [(0.0, 0.01 * ec["hc"] * ec["bc"] * 1e4)]:
                        X.append(at + off), A.append(area)
            c = max(c, neutral_axis(rects, X, A, fc, fy, max(sp["C"], 0.0) * K)[0])
            Lt = L0
        lbe = max(c - 0.1 * Lt, c / 2)
        reg = []
        need = sp["need"]
        for k in (0, 1):
            if not free[k]:
                if need:
                    length = math.ceil(max(lbe - hc[k], 30.0) / 5 - 1e-9) * 5.0
                    reg.append((k, length))
                continue
            own = 2 * (rb["cover"] + BARS[rb["h"]["bar"]][0]) + BARS[be_bar][0] + ((e["cols"] - 1) * e["step"] if e else 0.0)
            length = math.ceil(max(lbe, own, 30.0 if need else 0.0) / 5 - 1e-9) * 5.0
            if need or (e and e["As"] / (t * own) > 28 / fy):
                reg.append((k, min(length, math.floor(lw / 2))))
        zones = []
        for k, length in reg:
            xs = _end_bars(g, k, length, hc[k], be_bar)
            tied = not need
            q = _hoops(g, xs, length, bars if need else ["RB9", *bars], free[k], tied)
            zones.append({"end": k, "len": length / 100, "x": [v / 100 for v in xs], "bar": be_bar, "n": 2 * len(xs), "hoop": {"bar": q["bar"], "s": q["s"] / 100}, "tied": tied, "column": None if free[k] else ecs[k]["hc"], "_q": q})
        info = {"stress": sp["stress"], "limit": 0.2, "need": need, "c": c / 100, "length": lbe / 100, "Pu": sp["C"], "combo": sp["stress_combo"]}
        if zones:
            z = max(zones, key=lambda z: z["_q"]["s"] / z["_q"]["s_lim"])
            q = z["_q"]
            if need:
                ch.append(_chk("hoop_s", "Hoop spacing of the boundary element", "ระยะเหล็กปลอกชิ้นส่วนขอบเขต", "5.2.11.6.4 (3), 5.2.9.4.2", q["s"], q["s_lim"], "cm", {f"{k} (cm)": v for k, v in q["limits"].items()}))
                ch.append(_chk("legs", "Distance between hoop legs and crossties", "ระยะห่างขาปลอกและเหล็กยึดขวาง ≤ 350 มม.", "5.2.9.4.3", q["hx"] * 10, 350, "mm"))
                for i, (lab, th) in enumerate((("across the thickness", "ขวางความหนา"), ("along the wall", "ตามแนวผนัง"))):
                    z1 = max(zones, key=lambda z: z["_q"]["Ash"][i] * z["_q"]["s"] / (z["_q"]["legs"][i] * z["_q"]["Ab"]))
                    q1 = z1["_q"]
                    ch.append(_chk("ash", f"Confining steel Ash, legs {lab}", f"เหล็กโอบรัด Ash ขา{th}", "5.2.11.6.4 (3), 5.2.9.4.1", q1["Ash"][i] * q1["s"], q1["legs"][i] * q1["Ab"], "cm²",
                                   {"legs": q1["legs"][i], "s (cm)": q1["s"]}))
                from .ductile import hook_length
                ldh = hook_length(rb["h"]["bar"], fc, fy, "special")[0]
                room = min((z["len"] * 100 - rb["cover"] - BARS[z["hoop"]["bar"]][0]) if free[z["end"]] else (hc[z["end"]] - 5.0) for z in zones)
                ch.append(_chk("anchor", "Horizontal bars hooked inside the boundary element, for fy", "เหล็กนอนฝังในแกนชิ้นส่วนขอบเขต รับแรงถึง fy", "5.2.11.6.4 (5), 5.2.10.4.1", ldh * 10, room * 10, "mm"))
            else:
                ch.append(_chk("hoop_s", "Ties of the end bars", "ระยะเหล็กปลอกที่ปลายผนัง ≤ 200 มม.", "5.2.11.6.5 (1)", q["s"], q["s_lim"], "cm", {f"{k} (cm)": v for k, v in q["limits"].items()}))
        for z in zones:
            z.pop("_q")
        g["boundary"] = {"zones": zones, **info, "ubar": bool(not need and not small and any(free)), "column_ends": [not f for f in free]}
        if need:
            for ec in ecs:
                for i in (ec or {}).get("all_ids", []):
                    ends[i] = f"boundary element of wall {g['name']} (5.2.11.6.4)"
        for f in sp["flags"]:
            nc.append({"part": "walls", **f})
        g["ductile"] = {"level": "special", **_judge({"checks": ch}), "info": info}
        out.append(g)
    return out, nc, ends


def _web_bars(g):
    from .wall_design import _bar_columns
    rb = g["rebar"]
    e = rb["ends"]
    x, a, _ = _bar_columns(g["lw"] * 100, rb["layers"], (rb["v"]["bar"], rb["v"]["s"]), (e["n"], e["bar"]) if e else None, rb["cover"], BARS[rb["h"]["bar"]][0])
    return x, a


def type_state(ms, g) -> dict:
    """What a wall type needs later: ``ms`` [(pier, demands)] with P.sp of ``demands`` above."""
    best = None
    for P, D in ms:
        V = np.abs(D["cut"][:, :, 1])
        i = np.unravel_index(int(np.argmax(V)), V.shape)
        if best is None or V[i] > best[0]:
            best = (float(V[i]), D["combo"][i[0]], f"{P.label}, z = {D['z'][i[1]]:.2f} m")
    top = max((P for P, _ in ms), key=lambda P: P.sp["stress"])
    q = max(P.sp["hw_lw"] for P, _ in ms)
    cols = []
    for k in (0, 1):
        here = [P.sp["cols"][k] for P, _ in ms]
        one = min((c[0] for c in here if c), key=lambda c: c["hc"], default=None)
        cols.append(None if one is None else {"ids": [one["id"]], "all_ids": [c["id"] for cs in here for c in cs], "hc": one["hc"], "bc": one["bc"], "axis": one["axis"]})
    flags = []
    for P, _ in ms:
        if not (P.on_ground or P.below):
            flags.append({"label": P.label, "reason": "the wall does not go down to the ground: overstrength forces (2.5.3) and the columns under it (5.2.11.9) are not covered",
                          "reason_th": "ผนังไม่ต่อเนื่องถึงฐานราก: ยังไม่ครอบคลุมแรงคูณกำลังส่วนเกิน (ข้อ 2.5.3) และเสาที่รองรับ (ข้อ 5.2.11.9)"})
        if "wall" in P.ends:
            flags.append({"label": P.label, "reason": "a wall meets its end from the side: the flange (5.2.11.5.2) is not counted, each wall is checked as a rectangle",
                          "reason_th": "มีผนังชนที่ปลาย: ไม่ได้คิดความกว้างปีก (ข้อ 5.2.11.5.2) ตรวจแต่ละแผ่นเป็นหน้าตัดสี่เหลี่ยม"})
        if any(c and not c[0]["straight"] for c in P.sp["cols"]):
            flags.append({"label": P.label, "reason": "the column at its end stands at an angle to the wall", "reason_th": "เสาที่ปลายผนังวางเฉียงกับผนัง"})
    ext = {c["combo"]: float(c["detail"].get("for net tension (cm²/m)", 0) + c["detail"].get("for bending (cm²/m)", 0)) for c in g["checks"] if c["id"] == "h_steel"}
    return {"Vu": best[0], "combo": best[1], "where": best[2], "ac": alpha_c(q), "hw_lw": q, "stress": top.sp["stress"], "stress_combo": top.sp["combo"], "C": max(P.sp["C"] for P, _ in ms), "need": top.sp["need"] or any(P.sp["need"] for P, _ in ms),
            "cols": cols, "flags": flags, "As_other": max(ext.values(), default=0.0)}


__all__ = ["alpha_c", "demands", "mark_boundaries", "type_state", "special_walls", "neutral_axis", "PHI_VS"]
