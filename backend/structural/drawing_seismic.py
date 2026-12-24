"""Sheet "SEISMIC DETAILS" of the drawing set: the hoops of beams and columns at the joints, schedules of the ductile design with the result of
its checks, the joints in plan and the clauses that are not checked. The numbers are those of ductile.py."""
from __future__ import annotations

from .detailing import split_set, up
from .drawing_rc import AH, AW, _grid_name, _sheets, _wrap
from .drawing_sheet import MM, RED, Cell, Rec, matrix, split_rows, table, text_width, wrap_text
from .drawing_views import natural
from .member_draw import spacing
from .rc_design import BARS

SCALES = (15, 20, 25, 30, 40, 50, 60, 75, 100)
DASH = "-"


def worst(it: dict, *ids) -> dict | None:
    """The check of these ids with the largest demand / capacity."""
    return max((c for c in it["checks"] if c["id"] in ids), key=lambda c: c["ratio"], default=None)


def _pair(c, f="{:.0f}") -> str:
    return DASH if c is None else f"{f.format(c['demand'])} / {f.format(c['capacity'])}"


def _ratio(c) -> str:
    return DASH if c is None else f"{c['ratio']:.2f}"


def result(it: dict) -> list[str]:
    """Cell with the governing check: "0.91 shear ..." or "N.G. 1.21 ..."."""
    if it["status"] == "not_covered" or not it.get("governing"):
        return ["NOT COVERED"]
    g = it["governing"]
    return wrap_text(("N.G. " if it["status"] == "fail" else "") + f"{it['util']:.2f}  {g['name']}", 66, 6.2)


def _fig(F, title: str, w: float, h: float) -> Rec:
    F.title = ""
    for s in SCALES:
        a, b, _ = F.paper_size(s)
        if a / MM <= w and b / MM <= h:
            break
    R = Rec(title, f"SCALE 1:{s}")
    R.fig(F, s)
    return R


def beam_table(types: list[dict]) -> list[Rec]:
    rows, red = [], set()
    for k, t in enumerate(types):
        d, q = t["ductile"], t["rebar"].get("hoop")
        if d["status"] == "fail":
            red.add(k)
        hook = worst(d, "hook")
        rows.append([t["name"], f"{t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}", *([q["bar"], str(q["legs"]), f"{q['zone'] * 1000:.0f}", spacing(q["s"]), spacing(q["s_mid"]), spacing(q["lap_s"]) if q.get("lap_s") else DASH] if q else
                     [t["rebar"]["tie_bar"], str(int(t["rebar"].get("legs", 2))), DASH, DASH, spacing(t["rebar"]["tie_s"]), DASH]),
                     f"{d['Mn'][0]:.0f} / {d['Mn'][1]:.0f}" if d.get("Mn") else DASH, _pair(worst(d, "shear_end")), _pair(worst(d, "shear_mid")), _pair(hook), result(d)])
    cols = [("Mark", 13), ("b × h", 18), ("Hoop", 11), ("Legs", 9), ("2h", 11), ("s1 (m)", 12), ("s2 (m)", 12), ("At laps", 13), ("Mn+ / Mn- kN·m", 24), ("Ve / φVn in 2h kN", 27), ("Ve / φVn middle kN", 28), ("Hook need / room mm", 30), ("Governing check", 40)]
    return [table("BEAMS: HOOPS AND CHECKS  เหล็กปลอกคานและผลตรวจ" + (" (CONT.)" if k else ""), cols, part, red={i - 34 * k for i in red if 34 * k <= i < 34 * k + 34}) for k, part in enumerate(split_rows(rows, 34))] if rows else []


def column_table(types: list[dict]) -> list[Rec]:
    rows, red = [], set()
    for k, t in enumerate(types):
        d, q = t["ductile"], t["rebar"].get("hoop")
        if d["status"] == "fail":
            red.add(k)
        ash = worst(d, "ash_z", "ash_y")
        rows.append([t["name"], f"{t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}", t["rebar"]["bars"], *([q["bar"], f"{q['legs'][0]} / {q['legs'][1]}", "FULL" if q["full"] else f"{q['zone'] * 1000:.0f}", spacing(q["s"]), spacing(q["s_mid"])] if q else
                     [t["rebar"]["tie_bar"], DASH, DASH, DASH, spacing(t["rebar"]["tie_s"])]), _pair(worst(d, "shear_end")), _pair(worst(d, "shear_mid")), _ratio(ash), result(d)])
    cols = [("Mark", 13), ("b × h", 18), ("Bars", 16), ("Hoop", 11), ("Legs h / b", 17), ("l0", 11), ("s1 (m)", 12), ("s2 (m)", 12), ("Ve / φVn in l0 kN", 27), ("Ve / φVn middle kN", 28), ("Ash", 11), ("Governing check", 40)]
    return [table("COLUMNS: HOOPS AND CHECKS  เหล็กปลอกเสาและผลตรวจ" + (" (CONT.)" if k else ""), cols, part, red={i - 34 * k for i in red if 34 * k <= i < 34 * k + 34}) for k, part in enumerate(split_rows(rows, 34))] if rows else []


def _where(ctx, J) -> list[str]:
    by: dict = {}
    for x, y, z in J["xyz"]:
        lv = min(ctx.levels, key=lambda t: abs(t[1] - z), default=("", 1e9))
        by.setdefault(lv[0] if abs(lv[1] - z) < 0.05 else f"EL {z:+.2f}", []).append(_grid_name(ctx, x, y))
    out = []
    for lv, names in by.items():
        names = sorted(set(names), key=natural)
        out += _wrap([f"{lv}: {names[0]}"] + names[1:], 36, 6.0)
    return out if len(out) <= 7 else out[:6] + ["..."]


def joint_schedule(ctx, eqd: dict) -> list[Rec]:
    """One column per joint type: plan, hoops, shear in both directions, strong column, result."""
    from .ductile_draw import joint_plan
    Js = eqd["joints"]
    if not Js:
        return []
    beams, cols = ({t["name"]: t for t in eqd["types"][k]} for k in ("beams", "columns"))
    figs = {J["name"]: joint_plan(J, cols[J["column"]], beams) for J in Js}
    for F in figs.values():
        F.title = ""
    s = next((s for s in SCALES if all(a / MM <= 37 and b / MM <= 37 for a, b, _ in (F.paper_size(s) for F in figs.values()))), SCALES[-1])
    strong = any(worst(J, "strong") for J in Js)
    data = []
    for J in Js:
        P = Rec()
        P.fig(figs[J["name"]], s)
        c = {"plan": [P], "col": [J["column"] + (f" / {J['above']}" if J["above"] else " / NONE")], "n": [str(J["n"])] + _where(ctx, J)}
        c["ties"] = [f"{J['ties']['n']}-{J['ties']['bar']} @ {spacing(J['ties']['s'])}", f"{J['ties']['legs'][0]} / {J['ties']['legs'][1]} LEGS"] if J.get("ties") else [DASH]
        sh = [q for q in J["checks"] if q["id"] == "shear"]
        c["case"] = wrap_text(J["case"], 38, 6.2) + [f"φVn = 0.85 × {J['k']:g} √fc' Aj"]
        c["shear"] = [f"{_pair(q)} = {q['ratio']:.2f}" + (" N.G." if q["ratio"] > 1 + 1e-9 else "") for q in sh] or [DASH]
        c["strong"] = [f"{q['ratio']:.2f}" + (" N.G." if q["ratio"] > 1 + 1e-9 else "") for q in [worst(J, "strong")] if q] or [DASH]
        c["res"] = [f"N.G. {J['util']:.2f}"] if J["status"] == "fail" else [f"max. {J['util']:.2f}"] if J["util"] is not None else ["NOT COVERED"]
        adv = next((q["advice"] for q in sh if q.get("advice") and q["ratio"] > 1 + 1e-9), None)
        if adv:
            c["res"] += [f"COLUMN {adv['side']:.0f} × {adv['side']:.0f} NEEDED" if adv.get("side") else "LARGER COLUMN NEEDED"]
        data.append((J["name"], c))
    rows = [("plan", ["PLAN", f"SCALE 1:{s}"]), ("col", ["COLUMN BELOW / ABOVE"]), ("n", ["NUMBER, PLACE"]), ("ties", ["HOOPS IN THE JOINT"]), ("case", ["CONFINED BY", "SHEAR STRENGTH"]),
            ("shear", ["Vj / φVn (kN)", "EACH DIRECTION"])] + ([("strong", ["1.2 Mg / Me", "(STRONG COLUMN)"])] if strong else []) + [("res", ["RESULT"])]
    per = max(1, int((AW - 40) // 42))
    return [matrix("JOINTS  ข้อต่อคาน-เสา" + (" (CONT.)" if k else ""), [(["JOINT"], [n for n, _ in data[k:k + per]])] + [(lab, [c[key] for _, c in data[k:k + per]]) for key, lab in rows], len(data[k:k + per]), min_w=42.0)
            for k in range(0, len(data), per)]


def wall_table(eqd: dict) -> list[Rec]:
    rows, red = [], set()
    for k, g in enumerate(eqd["walls"]):
        d, b, rb = g["ductile"], g.get("boundary") or {}, g["rebar"]
        if d["status"] == "fail":
            red.add(k)
        z = [q for q in b.get("zones") or []]
        ends = ["-"] if not z else [f"{q['n']}-{q['bar']}, L {q['len'] * 1000:.0f}, {q['hoop']['bar']} @ {spacing(q['hoop']['s'])}" for q in z]
        if any(b.get("column_ends") or []):
            ends = (ends if z else []) + ["COLUMN" + ("S" if all(b["column_ends"]) else "") + " AT THE END" + ("S" if all(b["column_ends"]) else "") + (": HOOPS FULL HEIGHT" if b.get("need") else "")]
        rows.append([g["name"], f"{g['lw'] * 1000:.0f} × {g['t'] * 1000:.0f}", f"{rb['h']['bar']} @ {spacing(rb['h']['s'] / 100)}", f"{rb['v']['bar']} @ {spacing(rb['v']['s'] / 100)}", _pair(worst(d, "shear")),
                     f"{b['stress']:.2f} / {b['limit']:.2f}" if b.get("stress") is not None else DASH, "NEEDED" if b.get("need") else "NOT NEEDED", ends, result(d)])
    cols = [("Mark", 13), ("lw × t", 22), ("Horizontal", 20), ("Vertical", 20), ("Vu / φVn kN", 22), ("Stress / fc', limit", 25), ("Boundary element", 24), ("Ends", 50), ("Governing check", 40)]
    return [table("SPECIAL WALLS  กำแพงเหนียวพิเศษ" + (" (CONT.)" if k else ""), cols, part, red={i - 30 * k for i in red if 30 * k <= i < 30 * k + 30}) for k, part in enumerate(split_rows(rows, 30))] if rows else []


def left_list(eqd: dict, lang: str, width=190.0) -> Rec:
    """What the design does not cover: parts of this model, then clauses of the standard."""
    th = lang == "th"
    R = Rec()
    R.text(0, 0, "NOT CHECKED (มยผ. 1301/1302-61)  ข้อที่ยังไม่ได้ตรวจ", 7.6, "start", True)
    y = -3.0
    seen = {}
    for n in eqd["not_covered"]:
        seen.setdefault(n["reason_th"] if th else n["reason"], []).append(n["label"])
    for why, labels in seen.items():
        t = ", ".join(labels[:10]) + (f" (+{len(labels) - 10})" if len(labels) > 10 else "")
        y -= R.para(0, y, width, f"{t}: {why}", 6.2, color=RED) + 0.8
    for c in eqd["clauses"]:
        y -= R.para(0, y, width, f"{c['clause']}: {c['text_th'] if th else c['text']}", 6.2) + 0.5
    return R


def notes_list(eqd: dict, lang: str, width=190.0) -> Rec:
    th = lang == "th"
    lv = eqd["levels"]
    R = Rec()
    R.text(0, 0, "BASIS  หลักการ", 7.6, "start", True)
    y = -3.0
    head = [(f"ออกแบบตาม มยผ. 1301/1302-61 บทที่ 5.2  โครงต้านแรงดัด: {lv['frame_th']}  กำแพง: {lv['wall_th']}" if th else f"Design to DPT 1301/1302-61 chapter 5.2. Frame: {lv['frame']}. Walls: {lv['wall']}."),
            ("อัตราส่วนคือแรงที่ต้องการต่อกำลังที่มี ค่าเกิน 1.00 คือไม่ผ่าน (N.G.)" if th else "Ratios are demand / capacity: above 1.00 fails (N.G.).")]
    for k, s in enumerate(head + list(eqd["notes_th"] if th else eqd["notes"])):
        R.text(0, y - 3.0, f"{k + 1}.", 6.2, "start")
        y -= R.para(5, y, width - 5, s, 6.2) + 0.5
    return R


def seismic_sheets(ctx, ds, lang="th") -> list:
    """The sheets of the seismic details; none when nothing was designed for them."""
    eqd = ds.get("eqd")
    if not eqd or not (eqd["beams"] or eqd["columns"] or eqd["joints"] or eqd["walls"]):
        return []
    from .ductile_draw import beam_hoops, column_hoops
    types = eqd["types"] or {"beams": [], "columns": []}
    beams, cols = ([t for t in types[k] if t.get("ductile")] for k in ("beams", "columns"))
    items = []
    first = lambda ts: max((t for t in ts if t["rebar"].get("hoop")), key=lambda t: len(t["members"]), default=None)      # noqa: E731
    views = []
    if first(beams):
        t = first(beams)
        views.append(_fig(beam_hoops(t), f"BEAM {t['name']}: HOOPS AT A SUPPORT", 150, 90))
    if first(cols):
        t = first(cols)
        views.append(_fig(column_hoops(t), f"COLUMN {t['name']}: HOOPS OVER A STOREY", 110, 135))
    text = [notes_list(eqd, lang, 170.0), left_list(eqd, lang, 170.0)]
    side = Cell(text, down=True, gap=5.0)
    if len(views) == 2:
        items += [views[1], Cell([views[0], side], down=True, gap=6.0)] if views[0].size()[1] + side.size()[1] + 6 <= AH else views + [side]
    else:
        items += views + [side]
    items += beam_table(beams) + column_table(cols) + wall_table(eqd) + joint_schedule(ctx, eqd)
    return _sheets(items, "รายละเอียดเหล็กเสริมต้านแผ่นดินไหว", "SEISMIC DETAILS", "seismic")


def seismic_points(eqd: dict | None) -> list[str]:
    """What fails or is not covered, for the list of open points on the first sheet."""
    if not eqd:
        return []
    out = []
    for key, label in (("beams", "beam"), ("columns", "column")):
        for t in eqd[key]:
            d = t["ductile"]
            if d["status"] == "fail":
                bad = [c for c in d["checks"] if c["ratio"] > 1 + 1e-9]
                out.append(f"Seismic details, {label} {t['name']}: N.G. {d['util']:.2f}, " + "; ".join(dict.fromkeys(c["name"].lower() for c in bad[:3])))
    for J in eqd["joints"]:
        if J["status"] == "fail":
            bad = [c for c in J["checks"] if c["ratio"] > 1 + 1e-9]
            adv = next((c["advice"] for c in bad if c.get("advice")), {})
            out.append(f"Joint {J['name']} ({J['n']}, column {J['column']}): N.G. {J['util']:.2f}, " + "; ".join(dict.fromkeys(c["name"].lower() for c in bad[:2])) +
                       (f"; a {adv['side']:.0f} mm square column would do" if adv.get("side") else ""))
    for g in eqd["walls"]:
        if g["ductile"]["status"] == "fail":
            out.append(f"Seismic details, wall {g['name']}: N.G. {g['ductile']['util']:.2f}, {g['ductile']['governing']['name'].lower()}")
    seen: dict = {}
    for n in eqd["not_covered"]:
        seen.setdefault(n["reason"], []).append(n["label"])
    out += [f"Seismic details of {', '.join(v[:6])}{' ...' if len(v) > 6 else ''}: NOT COVERED, {k}" for k, v in seen.items()]
    return out


__all__ = ["seismic_sheets", "seismic_points"]
