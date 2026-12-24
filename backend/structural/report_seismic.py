"""Seismic details of the concrete frame and the special walls (ductile.py) in the PDF report and on the Thai calculation sheet: one line
per type, then every check of the governing beam, column, joint and wall and of those that fail."""
from __future__ import annotations

from .member_draw import spacing, tie_text

PARTS = (("beams", "Beams", "คาน"), ("columns", "Columns", "เสา"), ("joints", "Beam-column joints", "ข้อต่อคาน-เสา"), ("walls", "Special walls", "กำแพงเหนียวพิเศษ"))
ONE = {"beams": "Beam", "columns": "Column", "joints": "Joint", "walls": "Special wall"}
LATIN = str.maketrans("กขคง", "ABCD")              # the English report has no Thai letters
UNIT_TH = {"kN": "กก.", "kN·m": "กก.-ม.", "cm": "ซม.", "mm": "มม.", "m": "ม.", "cm²": "ตร.ซม.", "bars": "เส้น", "legs": "ขา"}


def _duct(i: dict) -> dict:
    return i.get("ductile") or i


def shown(items: list[dict], most=4) -> list[dict]:
    """The governing item and those that fail, worst first: their checks are printed in full."""
    q = sorted((i for i in items if _duct(i)["util"] is not None), key=lambda i: -_duct(i)["util"])
    return q[:max(1, min(most, sum(_duct(i)["status"] == "fail" for i in q)))]


def _bars(key: str, i: dict, th: bool) -> tuple[str, str, str]:
    """(size, main bars, hoops) of a type."""
    if key == "beams":
        rb = i["rebar"]
        return f"{i['b'] * 1000:.0f} × {i['h'] * 1000:.0f}", f"{str(rb['top']).split(' ')[0]} / {str(rb['bottom']).split(' ')[0]}", tie_text(rb) + f", {int(rb.get('legs', 2))} " + ("ขา" if th else "legs")
    if key == "columns":
        rb, q = i["rebar"], i["rebar"].get("hoop")
        return f"{i['b'] * 1000:.0f} × {i['h'] * 1000:.0f}", rb["bars"], tie_text(rb) + (f", l0 {q['zone'] * 1000:.0f}" if q and not q["full"] else "")
    if key == "joints":
        t = i.get("ties")
        return f"{i['b'] * 1000:.0f} × {i['h'] * 1000:.0f}", i["column"] + (f" / {i['above']}" if i["above"] else ""), f"{t['n']}-{t['bar']} @ {spacing(t['s'])}" if t else "-"
    rb, b = i["rebar"], i.get("boundary") or {}
    z = (b.get("zones") or [None])[0]
    return (f"{i['lw'] * 1000:.0f} × {i['t'] * 1000:.0f}", f"V {rb['v']['bar']} @ {spacing(rb['v']['s'] / 100)}, H {rb['h']['bar']} @ {spacing(rb['h']['s'] / 100)}",
            f"{z['n']}-{z['bar']}, {z['hoop']['bar']} @ {spacing(z['hoop']['s'])}" if z else "-")


def _count(key, i) -> int:
    return i["n"] if key in ("joints", "walls") else len(i["members"])


def _detail(c: dict, digits="{:.4g}") -> str:
    return "; ".join(f"{k} = {digits.format(v) if isinstance(v, float) else v}" for k, v in c["detail"].items())


def _limits(eqd: dict, th: bool) -> list[str]:
    seen: dict = {}
    for n in eqd["not_covered"]:
        seen.setdefault(n["reason_th"] if th else n["reason"], []).append(n["label"])
    return [f"{', '.join(v[:10])}{' …' if len(v) > 10 else ''}: {k if th else k.translate(LATIN)}" for k, v in seen.items()]


def figures(eqd: dict, key: str, i: dict) -> list:
    from .ductile_draw import beam_hoops, column_hoops, joint_plan
    from .member_draw import beam_section, column_section
    from .wall_draw import wall_figs
    if key == "beams":
        return [beam_section(i)] + ([beam_hoops(i)] if i["rebar"].get("hoop") else [])
    if key == "columns":
        return [column_section(i)] + ([column_hoops(i)] if i["rebar"].get("hoop") else [])
    if key == "joints":
        t = {k: {x["name"]: x for x in eqd["types"][k]} for k in ("beams", "columns")}
        return [joint_plan(i, t["columns"][i["column"]], t["beams"])]
    return list(wall_figs(i).values())


# ------------------------------------------------------------------------------------------------------------- PDF report
def seismic(d, eqd: dict, st) -> None:
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, KeepTogether, PageBreak, Paragraph, Table

    from .report import _FB, _FN, STATUS, _esc, _f, _num, _status, _status_styles, _table, _th, _u, tr
    th = _th()
    lv = eqd["levels"]
    nm = lambda c: c["name_th"] if th else c["name"]                                       # noqa: E731
    cl = lambda c: c["clause"] if th else c["clause"].translate(LATIN)                      # noqa: E731
    d.story.append(PageBreak())
    d.h1(tr("Seismic reinforcement details: DPT 1301/1302-61 chapter 5.2"), "CALCULATED")
    d.p(_esc(tr("EQD_INTRO", "Ductility of the frame: {frame}; of the walls: {wall}. {why} The bars of this section replace those of the member design where they differ. "
                "Ratios are demand / capacity.", frame=lv["frame_th"] if th else lv["frame"], wall=lv["wall_th"] if th else lv["wall"], why=lv["why_th"] if th else lv["why"].translate(LATIN))), "small")
    left = _limits(eqd, th)
    if left:
        d.bullets(left, "muted")
    for key, en, name_th in PARTS:
        items = eqd[key]
        if not items:
            continue
        d.h2(name_th if th else en)
        rows = [[tr(h) for h in ("Type", "Number", "Size", "Main bars" if key != "joints" else "Column below / above", "Hoops" if key != "walls" else "Boundary elements", "Util.", "Governing", "Status")]]
        for i in items:
            q, (size, main, hoops) = _duct(i), _bars(key, i, th)
            rows.append([i["name"], str(_count(key, i)), size, Paragraph(_esc(main), st["cell"]), Paragraph(_esc(hoops), st["cell"]), _u(q["util"]),
                         Paragraph(_esc(f"{nm(q['governing'])} ({cl(q['governing'])})"), st["cell"]) if q["governing"] else "", _status(q["status"])])
        d.add(_table(rows, widths=[17 * mm, 13 * mm, 22 * mm, 28 * mm, 36 * mm, 11 * mm, 35 * mm, 17 * mm], styles_extra=_status_styles(rows)))
        for i in shown(items):
            q = _duct(i)
            figs = figures(eqd, key, i)
            w = (262, 238) if len(figs) == 2 else (262,)
            ht = max(min(F.fit_height(x, 215), 215) for F, x in zip(figs, w))
            d.story.append(CondPageBreak(ht + 90))
            d.gap(4)
            d.p("<b>" + _esc(tr("{part} {name}: all checks", part=name_th if th else ONE[key], name=i["name"])) + "</b>", "small")
            d.add(KeepTogether([Table([[F.drawing(x, ht, font=_FN(), font_bold=_FB()) for F, x in zip(figs, w)]], colWidths=[92 * mm, 84 * mm][:len(figs)], hAlign="LEFT")]))
            rows = [[tr("Check ").strip(), tr("Clause"), tr("Demand"), tr("Capacity"), tr("Unit"), tr("Ratio")]]
            for c in q["checks"]:
                det, dg = _detail(c), 4 if c["unit"] in ("", "ratio") else 2
                rows.append([Paragraph(_esc(nm(c)) + (f'<br/><font size="5.6" color="#6b7280">{_esc(det + (f"; {c["combo"]}" if c["combo"] else "") + (f"; {c["where"]}" if c["where"] else ""))}</font>' if det or c["where"] else ""), st["cell"]),
                             Paragraph(_esc(cl(c)), st["cell"]), _f(c["demand"], dg), _f(c["capacity"], dg), c["unit"].replace("ratio", ""), _f(c["ratio"], 3)])
            d.add(_table(rows, widths=[86 * mm, 30 * mm, 18 * mm, 18 * mm, 13 * mm, 13 * mm], align_right_from=2, styles_extra=[("ALIGN", (4, 0), (4, -1), "LEFT")]
                         + [("TEXTCOLOR", (-1, k), (-1, k), STATUS["fail"][1]) for k, r in enumerate(rows[1:], 1) if _num(r[-1]) > 1.0]))
    d.h2(tr("Seismic details: notes and assumptions"), "ASSUMED")
    d.bullets(eqd["notes_th"] if th else eqd["notes"])
    d.h2(tr("Clauses of the standard that are not checked"), "ASSUMED")
    d.bullets([f"{c['clause']}: {c['text_th'] if th else c['text']}" for c in eqd["clauses"]])


# ------------------------------------------------------------------------------------------------- Thai calculation sheet
def add_seismic_pages(S, eqd: dict | None) -> None:
    if not eqd or not (any(eqd[k] for k, _, _ in PARTS) or eqd["not_covered"]):
        return
    from .calcsheet import KG, bar, esc, grid_table, mark, ratio
    lv = eqd["levels"]
    part = '<span class="ng">ตรวจไม่ครบ</span>'
    lead = f'<p class="lead">ระดับความเหนียวของโครงต้านแรงดัด: {lv["frame_th"]} กำแพง: {lv["wall_th"]} ({esc(lv["why_th"])})</p>'
    rows = []
    for key, _, name in PARTS:
        for k, i in enumerate(eqd[key]):
            q, (size, main, hoops) = _duct(i), _bars(key, i, True)
            rows.append([name if k == 0 else "", f'<span class="nw">{esc(i["name"])}</span>', f'<span class="nw">{esc(size)}</span>', esc(main), esc(hoops), str(_count(key, i)), ratio(q["util"]) if q["util"] is not None else "-",
                         mark(q["status"] == "ok") if q["status"] in ("ok", "fail") else part])
    after = "".join(f'<p class="small ng">⚠ {esc(t)}</p>' for t in _limits(eqd, True))
    after += '<p class="small">• เหล็กในตารางนี้ใช้แทนเหล็กจากการออกแบบชิ้นส่วนในกรณีที่ต่างกัน อัตราส่วน = แรงที่ต้องการ / กำลังที่มี</p>'
    title = "รายละเอียดเหล็กเสริมต้านแผ่นดินไหว"
    S.table_pages(title, f"{title} มยผ. 1301/1302-61 บทที่ 5.2", "Seismic Reinforcement Details", lead,
                  ["ส่วน", "แบบ", "ขนาด (มม.)", "เหล็กหลัก", "เหล็กปลอก (ม.)", "จำนวน", "อัตราส่วน", "ผล"], rows, ["l", "c", "l", "l", "l", "r", "r", "c"], after, per=26)

    def conv(c, v):
        return f"{v * KG:,.0f}" if c["unit"] in ("kN", "kN·m") else f"{v:,.4f}" if c["unit"] in ("", "ratio") else f"{v:,.2f}".rstrip("0").rstrip(".")
    for key, en, name in PARTS:
        for i in shown(eqd[key], 2):
            q = _duct(i)
            figs = figures(eqd, key, i)
            pics = '<table class="typ"><tr>' + "".join(f'<td style="width:{w}pt">{F.svg(w, 190)}</td>' for F, w in zip(figs, (240, 240))) + "</tr></table>"
            trs = [[esc(c["name_th"]) + (f'<br><span class="small">{esc(c["where"])} {esc(c["combo"])}</span>' if c["where"] or c["combo"] else ""), esc(c["clause"]), conv(c, c["demand"]), conv(c, c["capacity"]),
                    UNIT_TH.get(c["unit"], c["unit"].replace("ratio", "")), ratio(c["ratio"]), mark(c["ratio"] <= 1 + 1e-9)] for c in q["checks"]]
            head = ["รายการตรวจ", "ข้อกำหนด", "ค่าที่ต้องการ", "ค่าที่มี", "หน่วย", "อัตราส่วน", "ผล"]
            for n, ch in enumerate([trs[:13]] + [trs[k:k + 24] for k in range(13, len(trs), 24)]):
                more = " (ต่อ)" if n else ""
                S.page(f"ต้านแผ่นดินไหว {name} {i['name']}{more}", f"รายการตรวจเหล็กเสริมต้านแผ่นดินไหว {name} {i['name']}{more}", f"Seismic details, {en.lower()} {i['name']}",
                       ("" if n else pics) + bar("ผลการตรวจทุกข้อ") + grid_table(head, ch, ["l", "l", "r", "r", "c", "r", "c"]), toc=n == 0)
    S.page("หมายเหตุรายละเอียดต้านแผ่นดินไหว", "หมายเหตุและข้อที่ยังไม่ได้ตรวจ", "Seismic Details: Notes and Clauses Not Checked",
           bar("หลักการและสมมติฐาน") + "".join(f'<p class="small">• {esc(t)}</p>' for t in eqd["notes_th"]) + bar("ข้อของ มยผ. 1301/1302-61 ที่ยังไม่ได้ตรวจ")
           + "".join(f'<p class="small">• ข้อ {esc(c["clause"])}: {esc(c["text_th"])}</p>' for c in eqd["clauses"]))


__all__ = ["seismic", "add_seismic_pages"]
