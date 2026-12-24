"""Loads on the foundations (ตารางน้ำหนักลงฐานราก): one row per support for the geotechnical engineer or the pile contractor.

Vertical loads are positive downwards. Service values are unfactored sums of the load cases of a type; wind and seismic
columns show the largest and the smallest vertical effect and the largest horizontal force of any single case (seismic: both signs). Factored values
are the envelope of the model's ultimate combinations. The number of piles is only worked out from a safe load the user gives:
N = service load / safe load, rounded up; the footing weight is added as a percentage the user gives."""
from __future__ import annotations

import io
import math

import numpy as np
from fastapi import APIRouter
from fastapi.responses import Response

from .analysis import _r, analyze
from .api_util import api_errors
from .calcsheet import KG
from .solver import ModelError
from .steel_design import design_combinations

router = APIRouter()


def wall_base_loads(model: dict, res: dict) -> list[dict]:
    """Service force that each wall brings to the ground along its base, between the supports of the model (kN, downwards +).

    No footing of the model takes it. The ends of a wall that stand on a column support are in the load of that support."""
    types = {c["id"]: c.get("type") or ("dead" if c.get("self_weight") else "other") for c in model["load_cases"]}
    xyz = {n["id"]: (n["x"], n["y"], n["z"]) for n in model["nodes"]}
    walls = {w["id"]: w for w in model.get("walls") or []}
    out = []
    for wid, nodes in ((res.get("mesh") or {}).get("wall_base") or {}).items():
        total = lambda ts: sum(res["cases"][c]["reactions"].get(n, (0, 0, 0.0))[2]                  # noqa: E731
                               for c, t in types.items() if t in ts and c in res["cases"] for n in nodes)
        C = [xyz[n] for n in walls[wid]["corners"]]
        z0 = min(c[2] for c in C)
        foot = [c for c in C if c[2] < z0 + 1e-6]
        D, L = float(total(("dead", "sdl"))), float(total(("live", "roof_live")))
        length = max(math.dist(p, q) for p in foot for q in foot)
        out.append({"id": wid, "label": walls[wid].get("label") or wid, "length": length, "D": D, "L": L, "DL": D + L, "per_m": (D + L) / length})
    return out


def column_loads(model: dict, options: dict | None = None) -> dict:
    opt = {"pile_safe_load": None, "footing_percent": 0.0, "min_piles": 1, **{k: v for k, v in (options or {}).items() if v not in (None, "")}}
    safe = float(opt["pile_safe_load"]) if opt["pile_safe_load"] else None
    if safe is not None and safe <= 0:
        raise ValueError("the safe load of a pile must be larger than 0")
    pct = float(opt["footing_percent"])
    res = analyze(model)
    if not res["ok"]:
        raise ModelError("The analysis failed (see the warnings), so the support loads are not valid")
    types = {c["id"]: c.get("type") or ("dead" if c.get("self_weight") else "other") for c in model["load_cases"]}
    grp = {"D": ("dead", "sdl"), "L": ("live", "roof_live")}
    lateral = {"W": [c for c, t in types.items() if t == "wind"], "E": [c for c, t in types.items() if t == "seismic"]}
    combos = design_combinations(model)[0]
    gx = {round(float(g["pos"]), 4): g["name"] for g in (model.get("grid") or {}).get("x", [])}
    gy = {round(float(g["pos"]), 4): g["name"] for g in (model.get("grid") or {}).get("y", [])}
    xyz = {n["id"]: n for n in model["nodes"]}
    R = {c: {n: np.asarray(r, dtype=float) for n, r in v["reactions"].items()} for c, v in res["cases"].items()}
    zero = np.zeros(6)
    rows = []
    for s in model.get("supports", []):
        n = s["node"]
        if s.get("lateral") or n not in xyz:
            continue
        at = lambda c: R.get(c, {}).get(n, zero)                      # noqa: E731
        p = xyz[n]
        a, b = gx.get(round(p["x"], 4)), gy.get(round(p["y"], 4))
        D, L = (sum((at(c) for c, t in types.items() if t in grp[k]), zero) for k in "DL")
        row = {"node": n, "grid": (f"{b}{a}" if str(b).isalpha() else f"{a}{b}") if a and b else p.get("grid") or n, "x": p["x"], "y": p["y"], "D": float(D[2]), "L": float(L[2]),
               "DL": float(D[2] + L[2])}
        for k, cs in lateral.items():
            v = [at(c) for c in cs]
            if k == "E":                                       # the cases hold one direction; the combinations use both signs
                v += [-x for x in v]
            row[f"{k}max"] = float(max([x[2] for x in v] + [0.0]))
            row[f"{k}min"] = float(min([x[2] for x in v] + [0.0]))
            row[f"{k}h"] = float(max([math.hypot(x[0], x[1]) for x in v] + [0.0]))
        U = [(cid, sum((f * at(c) for c, f in fac.items()), zero)) for cid, fac in combos]
        if U:
            hi, lo = max(U, key=lambda t: t[1][2]), min(U, key=lambda t: t[1][2])
            row.update(Umax=float(hi[1][2]), Umax_combo=hi[0], Umin=float(lo[1][2]), Umin_combo=lo[0],
                       Uh=float(max(math.hypot(x[0], x[1]) for _, x in U)), Um=float(max(math.hypot(x[3], x[4]) for _, x in U)))
        service = row["DL"] * (1 + pct / 100)
        row["service"] = service
        row["piles"] = max(int(opt["min_piles"]), math.ceil(service / safe - 1e-9)) if safe and service > 0 else None
        rows.append(row)
    if not rows:
        raise ValueError("the model has no supports")
    tot = {k: float(sum(r[k] for r in rows)) for k in ("D", "L", "DL", "service")}
    notes = ["Vertical loads are positive downwards; a negative value is uplift.",
             "D: dead and superimposed dead cases. L: live and roof live cases, without live load reduction.",
             "Wind and seismic: the largest and smallest effect of any single case (seismic cases in both directions, ±), unfactored as the case is defined"
             + (" (the DPT 1311-50 wind cases are at strength level)." if model.get("wind") else "."),
             f"Factored: the envelope of {len(combos)} ultimate combinations of the model; the largest H and M need not occur together with the largest N."]
    if safe:
        notes.append(f"Piles: (D + L) × (1 + {pct:g} %) / {safe:.0f} kN safe load, rounded up. The safe load is your input. Pile spacing, moments on the group, wind and "
                     "seismic are not in this count: check them in the footing design.")
    walls = wall_base_loads(model, res)
    if walls:
        notes.append(f"Walls on the ground: {len(walls)} wall(s) bring D + L = {sum(w['DL'] for w in walls):.0f} kN to the ground between the supports. It is NOT in "
                     "the rows of the supports and the program designs no footing for it: see the list of walls. How the load is shared between a wall and the columns at its ends is that of a "
                     "base that does not settle: design the footing of the wall together with those columns.")
    return {"rows": rows, "walls": walls, "totals": {**tot, "piles": sum(r["piles"] or 0 for r in rows) if safe else None}, "options": opt, "notes": notes,
            "has": {"W": bool(lateral["W"]), "E": bool(lateral["E"])}}


HEAD = [("ฐานราก", "grid", 0), ("X (ม.)", "x", 1), ("Y (ม.)", "y", 1), ("D (กก.)", "D", KG), ("L (กก.)", "L", KG), ("D+L (กก.)", None, KG),
        ("W กดสูงสุด (กก.)", "Wmax", KG), ("W ถอนสูงสุด (กก.)", "Wmin", KG), ("W แรงราบ (กก.)", "Wh", KG),
        ("E กดสูงสุด (กก.)", "Emax", KG), ("E ถอนสูงสุด (กก.)", "Emin", KG), ("E แรงราบ (กก.)", "Eh", KG),
        ("Nu สูงสุด (กก.)", "Umax", KG), ("สมการ", "Umax_combo", 0), ("Nu ต่ำสุด (กก.)", "Umin", KG), ("สมการ", "Umin_combo", 0),
        ("Hu (กก.)", "Uh", KG), ("Mu (กก.-ม.)", "Um", KG)]


def column_loads_xlsx(model: dict, options: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    q = column_loads(model, options)
    wb = Workbook()
    ws = wb.active
    ws.title = "น้ำหนักลงฐานราก"
    bold, fill = Font(bold=True), PatternFill("solid", fgColor="DCE9F5")
    ws["A1"] = f"ตารางน้ำหนักลงฐานราก: {model.get('name') or ''}"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"], ws["A3"], ws["A4"] = "น้ำหนักปลอดภัยต่อเข็ม (กก./ต้น)", "เผื่อน้ำหนักฐานราก (%)", "จำนวนเข็มขั้นต่ำต่อฐาน"
    inp = PatternFill("solid", fgColor="FFF4C2")
    for r, v in ((2, round(float(q["options"]["pile_safe_load"]) * KG) if q["options"]["pile_safe_load"] else None),
                 (3, float(q["options"]["footing_percent"])), (4, int(q["options"]["min_piles"]))):
        ws.cell(r, 4, v).fill = inp
    keep = [h for h in HEAD if not (h[1] and h[1][0] == "W" and not q["has"]["W"]) and not (h[1] and h[1][0] == "E" and not q["has"]["E"])]
    r0 = 6
    for c, (t, _, _) in enumerate(keep + [("จำนวนเข็ม (ต้น)", None, 0)], 1):
        cell = ws.cell(r0, c, t)
        cell.font, cell.fill, cell.alignment = bold, fill, Alignment(wrap_text=True, horizontal="center", vertical="center")
    col = {h[1] or "DL": get_column_letter(i) for i, h in enumerate(keep, 1) if h[1] not in ("Umax_combo", "Umin_combo")}
    pc = len(keep) + 1
    for k, row in enumerate(q["rows"], r0 + 1):
        for c, (_, key, sc) in enumerate(keep, 1):
            if key is None:
                ws.cell(k, c, f"={col['D']}{k}+{col['L']}{k}")
            else:
                v = row.get(key)
                ws.cell(k, c, v if sc == 0 or v is None else round(v * sc, 0 if sc == KG else 3))
            if sc == KG:
                ws.cell(k, c).number_format = "#,##0"
        ws.cell(k, pc, f'=IF($D$2="","",MAX($D$4,ROUNDUP({col["DL"]}{k}*(1+$D$3/100)/$D$2,0)))')
    last = r0 + len(q["rows"])
    ws.cell(last + 1, 1, "รวม").font = bold
    for L in (col["D"], col["L"], col["DL"], get_column_letter(pc)):
        ws[f"{L}{last + 1}"] = f"=SUM({L}{r0 + 1}:{L}{last})"
        ws[f"{L}{last + 1}"].font = bold
        ws[f"{L}{last + 1}"].number_format = "#,##0"
    notes = ["ค่าบวก = แรงกดลงฐานราก ค่าลบ = แรงถอน", "D = น้ำหนักบรรทุกคงที่ทั้งหมด L = น้ำหนักบรรทุกจร (ไม่ลดค่า) เป็นค่าใช้งาน ไม่คูณตัวคูณ",
             "W, E = ค่ามากสุดของแต่ละกรณีเดี่ยว (แผ่นดินไหวคิดทั้งสองทิศ ±) ไม่คูณตัวคูณ (กรณีลม มยผ. 1311-50 เป็นระดับกำลัง)",
             "Nu, Hu, Mu = ค่าครอบคลุมจากสมการรวมน้ำหนักประลัย ค่าสูงสุดของแต่ละตัวอาจไม่ได้เกิดพร้อมกัน",
             "จำนวนเข็มคิดจากแรงดิ่ง D+L เท่านั้น ช่องสีเหลืองเป็นค่าที่ผู้ใช้กำหนด ยังไม่รวมโมเมนต์ ลม แผ่นดินไหว และระยะห่างเข็ม"]
    if q["walls"]:
        notes.append("แรงใต้ผนังด้านล่างไม่รวมอยู่ในตารางฐานรากข้างบน และโปรแกรมยังไม่ออกแบบฐานรากใต้ผนัง ปลายผนังที่ตั้งบนฐานเสานับอยู่ในฐานเสานั้นแล้ว")
        notes.append("สัดส่วนแรงระหว่างผนังกับเสาที่ปลายผนังคิดจากฐานที่ไม่ทรุด ให้ออกแบบฐานรากใต้ผนังร่วมกับเสาปลายผนัง")
    for i, n in enumerate(notes):
        ws.cell(last + 3 + i, 1, n)
    if q["walls"]:
        k = last + 4 + len(notes)
        for c, t in enumerate(("ผนังที่ลงดิน", "ยาว (ม.)", "D (กก.)", "L (กก.)", "D+L (กก.)", "D+L (กก./ม.)"), 1):
            cell = ws.cell(k, c, t)
            cell.font, cell.fill, cell.alignment = bold, fill, Alignment(wrap_text=True, horizontal="center", vertical="center")
        for r, w in enumerate(q["walls"], k + 1):
            for c, v in enumerate((w["id"], round(w["length"], 3), round(w["D"] * KG), round(w["L"] * KG), f"=C{r}+D{r}", f"=E{r}/B{r}"), 1):
                ws.cell(r, c, v)
                if c > 2:
                    ws.cell(r, c).number_format = "#,##0"
    for c in range(1, pc + 1):
        ws.column_dimensions[get_column_letter(c)].width = 13
    ws.row_dimensions[r0].height = 34
    ws.freeze_panes = ws.cell(r0 + 1, 2)
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.post("/api/column-loads")
def run_column_loads(req: dict):
    """{"model", "options": {"pile_safe_load": kN, "footing_percent": 10, "min_piles": 1}} -> loads per support."""
    with api_errors("The foundation load table"):
        return _r(column_loads(req["model"], req.get("options") or {}))


@router.post("/api/column-loads/xlsx")
def run_column_loads_xlsx(req: dict):
    with api_errors("The foundation load table"):
        data = column_loads_xlsx(req["model"], req.get("options") or {})
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="foundation-loads.xlsx"'})


__all__ = ["column_loads", "column_loads_xlsx", "router"]
