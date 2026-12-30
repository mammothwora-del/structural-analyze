"""The bar cut list as an Excel workbook with live formulas and as a PDF for the bending yard, and its API routes."""
from __future__ import annotations

import datetime
import io
import math
from collections import OrderedDict

from fastapi import APIRouter, Response

from .analysis import _r
from .api_util import api_errors
from .bar_list import bar_list
from .bar_shapes import png
from .rc_quantities import CATS, KG_M, STATUS_TH, _ids

router = APIRouter()
S_ORDER, S_LIST, S_CUT = "สรุปสั่งซื้อ", "รายการตัดดัด", "แผนตัด"
LETTERS = "ABCDE"


def _cuts(p: dict) -> str:
    return " + ".join((f"{c['n']} × " if c["n"] > 1 else "") + f"{c['cut']:.2f} ({c['mark']})" for c in p["cuts"])


def _missing(q: dict, th=True) -> list[str]:
    out = []
    for x in q["missing"]:
        cat = CATS[x["cat"]][1 if th else 0]
        n = len(set(x["ids"]))
        out.append(f"{cat} {x['type']}: {n} ชิ้น {STATUS_TH.get(x['status'], x['status'])} {x['reason']}: {_ids(x['ids'], 6)}" if th else
                   f"{cat} {x['type']}: {n} pieces, {x['status'].replace('_', ' ')}, {x['reason']}")
    return out


# --------------------------------------------------------------------------------------------------------------------- Excel
def bar_list_xlsx(model: dict, options: dict | None = None, rc_options: dict | None = None) -> bytes:
    """Three sheets: bars to buy, the list with the shapes, the cutting plan. Numbers of bars and weights are formulas on the other sheets."""
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins
    q = bar_list(model, options, rc_options)
    F = lambda **k: Font(name="TH Sarabun New", size=k.pop("size", 14), **k)                                         # noqa: E731
    bold, head, sub = F(bold=True), PatternFill("solid", fgColor="DDE7F0"), PatternFill("solid", fgColor="EEF3F7")
    thin = Border(*[Side(style="thin", color="B8C2CC")] * 4)
    mid = Alignment(vertical="center", horizontal="center", wrap_text=True)
    left = Alignment(vertical="center", wrap_text=True)
    wb = Workbook()
    ws, wl, wc = wb.active, wb.create_sheet(S_LIST), wb.create_sheet(S_CUT)
    ws.title = S_ORDER
    name = str(model.get("name") or "")

    def header(w, r, labels, widths=None):
        for c, h in enumerate(labels, 1):
            x = w.cell(r, c, h)
            x.font, x.fill, x.border, x.alignment = bold, head, thin, mid
            if widths:
                w.column_dimensions[get_column_letter(c)].width = widths[c - 1]

    def put(w, r, vals, fmts=(), fill=None, font=None, wide=()):
        for c, v in enumerate(vals, 1):
            x = w.cell(r, c, v)
            x.font, x.border, x.alignment = font or F(), thin, left if c in wide else mid
            if fill:
                x.fill = fill
            if len(fmts) >= c and fmts[c - 1]:
                x.number_format = fmts[c - 1]

    # ---- the list
    wl["A1"] = f"รายการตัดดัดเหล็กเสริม (Bar cut list): {name}"
    wl["A1"].font = F(bold=True, size=16)
    header(wl, 3, ["เบอร์เหล็ก", "ชิ้นส่วน", "ตำแหน่งเหล็ก", "ขนาด", "ชั้นคุณภาพ", "รูปร่าง (มม. นอกถึงนอก)", *LETTERS[:4], "ยาวตัด (ม.)", "ท่อน/ชุด", "จำนวนชุด", "รวม (ท่อน)",
                   "ยาวรวม (ม.)", "กก./ม.", "น้ำหนัก (กก.)", "อยู่ที่"], (10, 13, 26, 9, 10, 27, 9, 9, 9, 9, 10, 9, 9, 10, 12, 9, 12, 48))
    r, key, seen = 3, None, {}
    for x in q["rows"]:
        if x["key"] != key:
            key, r = x["key"], r + 1
            put(wl, r, [x["title_th"]] + [None] * 17, fill=sub, font=bold)
            wl.cell(r, 1).alignment = Alignment(vertical="center")
            wl.merge_cells(start_row=r, start_column=1, end_row=r, end_column=18)
            wl.row_dimensions[r].height = 22
        r += 1
        d = (x["dims"] + [None] * 4)[:4]
        pos = x["pos_th"] + (f" ({x['piece_th']})" if x["piece_th"] else "")
        put(wl, r, [x["mark"], x["part"], pos, x["bar"], x["grade"], None, *d, x["cut"], x["n"], x["pieces"], f"=L{r}*M{r}", f"=N{r}*K{r}", KG_M[x["bar"]], f"=O{r}*P{r}",
                    _ids(x["where"], 5)], (None,) * 10 + ("0.00", None, None, "#,##0", "#,##0.00", "0.000", "#,##0.0"), wide=(3, 18))
        wl.cell(r, 1).font = bold
        look = x["mark"], str(x["sketch"])
        if look not in seen:
            seen[look] = png(x["sketch"])
        data, w, h = seen[look]
        img = Image(io.BytesIO(data))
        s = min(1.75, 176 / w, 74 / h)
        img.width, img.height = w * s, h * s
        high = max((img.height + 8) * 0.75, 21, 19 * math.ceil(max(len(pos) / 24, len(_ids(x["where"], 5)) / 46)))
        wl.row_dimensions[r].height = high
        img.anchor = _centred(img, r, 6, 190, high / 0.75)
        wl.add_image(img)
    end = max(r, 4)
    wl.row_dimensions[1].height, wl.row_dimensions[2].height, wl.row_dimensions[3].height = 26, 8, 42           # all fixed: the pictures sit on them
    wl.freeze_panes = "B4"

    # ---- the plan
    wc["A1"] = f"แผนตัดเหล็กเส้น (Cutting plan): {name}"
    wc["A1"].font = F(bold=True, size=16)
    wc["A2"] = "การตัด: จำนวน × ความยาวตัด ม. (เบอร์เหล็ก)"
    wc["A2"].font = F()
    phase = q["options"]["group"] == "phase"
    header(wc, 3, ["ขนาด", "ชั้นคุณภาพ", "หมวดงาน", "แบบตัดที่", "เหล็กเส้นยาว (ม.)", "จำนวนเส้น", "ตัดเป็น", "ใช้ต่อเส้น (ม.)", "เศษต่อเส้น (ม.)", "เศษรวม (ม.)"],
           (9, 11, 28 if phase else 12, 10, 14, 11, 90, 13, 13, 12))
    k = 3
    for p in q["plan"]:
        for n, t in enumerate(p["patterns"], 1):
            k += 1
            put(wc, k, [p["bar"], p["grade"], p["title_th"] or "ทั้งงาน", n, t["stock"], t["n"], _cuts(t), round(t["stock"] - t["rest"], 3), f"=E{k}-H{k}", f"=F{k}*I{k}"],
                (None,) * 4 + ("0.0", "#,##0", None, "0.00", "0.00", "0.00"), wide=(3, 7), fill=sub if n == 1 else None)
            wc.row_dimensions[k].height = 21 * math.ceil(len(_cuts(t)) / 95)
    wc.freeze_panes = "A4"
    k = max(k, 4)

    # ---- what to buy
    ws["A1"] = f"สรุปเหล็กเส้นที่ต้องสั่งซื้อ: {name}"
    ws["A1"].font = F(bold=True, size=16)
    header(ws, 3, ["ขนาด", "ชั้นคุณภาพ", "เหล็กเส้นยาว (ม.)", "จำนวน (เส้น)", "กก./ม.", "น้ำหนัก (กก.)", "ตัน"], (12, 13, 16, 16, 16, 16, 16))
    r = 3
    for x in q["order"]:
        r += 1
        put(ws, r, [x["bar"], x["grade"], x["stock"], f"=SUMIFS('{S_CUT}'!$F$4:$F${k},'{S_CUT}'!$A$4:$A${k},A{r},'{S_CUT}'!$B$4:$B${k},B{r},'{S_CUT}'!$E$4:$E${k},C{r})",
                    x["kg_per_m"], f"=D{r}*C{r}*E{r}", f"=F{r}/1000"], (None, None, "0.0", "#,##0", "0.000", "#,##0.0", "0.000"))
    if q["order"]:
        r += 1
        put(ws, r, ["รวม", None, None, f"=SUM(D4:D{r - 1})", None, f"=SUM(F4:F{r - 1})", f"=SUM(G4:G{r - 1})"], (None,) * 3 + ("#,##0", None, "#,##0.0", "0.000"), fill=sub, font=bold)
    last = r - 1
    r += 2
    ws.cell(r, 1, "เทียบกับ BOQ (ความยาวศูนย์กลางถึงศูนย์กลาง ยังไม่รวมทาบ ของอ และเศษ)").font = bold
    r += 1
    header(ws, r, ["ขนาด", "BOQ สุทธิ (กก.)", "ตามรายการตัด (กก.)", "ซื้อจริง (กก.)", "เศษจากการตัด (%)", "ซื้อมากกว่า BOQ (%)"])
    r0 = r + 1
    for x in q["compare"]:
        r += 1
        put(ws, r, [x["bar"], x["boq_kg"], f"=SUMIFS('{S_LIST}'!$Q$4:$Q${end},'{S_LIST}'!$D$4:$D${end},A{r})", f"=SUMIFS($F$4:$F${last},$A$4:$A${last},A{r})",
                    f"=IF(D{r}=0,0,(1-C{r}/D{r})*100)", f"=IF(B{r}=0,\"\",(D{r}/B{r}-1)*100)"], (None, "#,##0.0", "#,##0.0", "#,##0.0", "0.0", "0.0"))
    if q["compare"]:
        r += 1
        s = [f"=SUM({c}{r0}:{c}{r - 1})" for c in "BCD"]
        put(ws, r, ["รวม", *s, f"=IF(D{r}=0,0,(1-C{r}/D{r})*100)", f"=IF(B{r}=0,\"\",(D{r}/B{r}-1)*100)"], (None, "#,##0.0", "#,##0.0", "#,##0.0", "0.0", "0.0"), fill=sub, font=bold)
    r += 1

    def line(text, **font):
        nonlocal r
        r += 1
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=12)
        x = ws.cell(r, 1, text)
        x.font, x.alignment = F(**font), Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[r].height = 20 * math.ceil(len(text) / 150)
    if q["missing"]:
        line("เหล็กที่ยังไม่มีในรายการ (ไม่ผ่านหรือยังไม่ได้ออกแบบ)" if not q["options"]["include_failing"] else "ชิ้นส่วนที่ไม่ผ่านหรือยังไม่ได้ออกแบบ", bold=True, color="C0142B")
        for t in _missing(q):
            line(t, color="C0142B")
    for t in q["errors"] + q["warnings_th"]:
        line(f"• {t}", color="C0142B")
    line("หมายเหตุ", bold=True)
    for t in q["notes_th"]:
        line(f"• {t}")
    for w, rows in ((ws, None), (wl, "3:3"), (wc, "3:3")):
        w.page_setup.orientation, w.page_setup.paperSize, w.page_setup.fitToWidth, w.page_setup.fitToHeight = "landscape", 9, 1, 0
        w.sheet_properties.pageSetUpPr.fitToPage = True
        w.page_margins = PageMargins(left=0.4, right=0.4, top=0.45, bottom=0.45)
        w.oddFooter.right.text = "&P / &N"
        if rows:
            w.print_title_rows = rows
        else:
            w.page_setup.fitToHeight = 1
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _centred(img, row: int, col: int, cell_w: float, cell_h: float):
    """Anchor that puts the picture in the middle of its cell (pixels)."""
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU as emu
    at = AnchorMarker(col=col - 1, colOff=emu(max((cell_w - img.width) / 2, 2)), row=row - 1, rowOff=emu(max((cell_h - img.height) / 2, 2)))
    return OneCellAnchor(_from=at, ext=XDRPositiveSize2D(emu(img.width), emu(img.height)))


# --------------------------------------------------------------------------------------------------------------------- PDF
STEEL, INK, MUTED, FILL, REST = "#b3261e", "#1f2937", "#6b7280", ("#dbe7f3", "#eef4fa"), "#f3f4f6"


def _sketch(k: dict, font: str, wmax: float, hmax: float):
    from reportlab.graphics.shapes import Drawing, PolyLine, String
    from reportlab.lib.colors import HexColor
    s = min(1.0, wmax / k["w"], hmax / k["h"])
    D = Drawing(k["w"] * s, k["h"] * s)
    for ln in k["lines"]:
        D.add(PolyLine([v for x, y in ln for v in (x * s, (k["h"] - y) * s)], strokeColor=HexColor(STEEL), strokeWidth=1.1, strokeLineJoin=1, strokeLineCap=1))
    for x, y, t, a in k["labels"]:
        D.add(String(x * s, (k["h"] - y) * s, t, fontName=font, fontSize=6.6 * s, textAnchor=a, fillColor=HexColor(INK)))
    return D


def _strip(p: dict, longest: float, width: float, font: str, bold: str):
    """One stock bar to scale with its pieces: number x length over the bar mark."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth
    H, k = 17.0, width / longest
    D, x = Drawing(width, H), 0.0

    def text(x0, w, a, b):
        size = min(6.2, 6.2 * (w - 1.0) / max(stringWidth(a, bold, 6.2), stringWidth(b, font, 5.6), 1e-6))
        if size >= 2.6:
            D.add(String(x0 + w / 2, H / 2 + 1.4, a, fontName=bold, fontSize=size, textAnchor="middle", fillColor=HexColor(INK)))
            D.add(String(x0 + w / 2, H / 2 - 5.6, b, fontName=font, fontSize=size * 0.92, textAnchor="middle", fillColor=HexColor(STEEL)))
    for j, c in enumerate(p["cuts"]):
        w = c["cut"] * k
        D.add(Rect(x, 0.5, w * c["n"], H - 1, fillColor=HexColor(FILL[j % 2]), strokeColor=HexColor(INK), strokeWidth=0.4))
        for i in range(1, c["n"]):
            D.add(Line(x + i * w, 0.5, x + i * w, H - 0.5, strokeColor=HexColor(MUTED), strokeWidth=0.3))
        one = stringWidth(f"{c['cut']:.2f}", bold, 6.2) + 2 < w
        for i in range(c["n"] if one else 1):
            text(x + i * w, w if one else w * c["n"], f"{c['cut']:.2f}" if one else f"{c['n']} × {c['cut']:.2f}", c["mark"])
        x += w * c["n"]
    if p["rest"] > 1e-6:
        w = p["rest"] * k
        D.add(Rect(x, 0.5, w, H - 1, fillColor=HexColor(REST), strokeColor=HexColor(MUTED), strokeWidth=0.4, strokeDashArray=(1.5, 1.2)))
        t = f"{p['rest']:.2f}"
        if stringWidth(t, font, 5.6) + 2 < w:
            D.add(String(x + w / 2, H / 2 - 2, t, fontName=font, fontSize=5.6, textAnchor="middle", fillColor=HexColor(MUTED)))
    return D


def bar_list_pdf(model: dict, options: dict | None = None, rc_options: dict | None = None, lang: str = "th", project: dict | None = None) -> bytes:
    """A4 landscape: bars to buy, the bending list with the shapes, the cutting plan drawn to scale, notes."""
    from . import report as R
    if lang not in R.LANGS:
        raise ValueError(f"unknown language {lang!r}")
    if lang == "th":
        R._register_thai()
    q = bar_list(model, options, rc_options)
    token = R._LANG.set(lang)
    try:
        return _pdf(R, model, q, lang == "th", project or {})
    finally:
        R._LANG.reset(token)


def _pdf(R, model, q, th, project) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st, T = R._styles(), (lambda a, b: a if th else b)
    size = landscape(A4)
    W, font, bold = size[0] - 24 * mm, R._FN(), R._FB()
    title = project.get("project") or model.get("name") or ""
    story = []
    p = lambda t, s="base": story.append(Paragraph(R._esc(t), st[s]))                                                # noqa: E731
    tot, num = q["totals"], lambda v, d=0: f"{v:,.{d}f}"                                                             # noqa: E731
    story.append(Paragraph(R._esc(T("รายการตัดดัดเหล็กเสริม (Bar cut list)", "Bar cut list")), st["title"]))
    p(title, "h2")
    who = [f"{T(a, b)} {project[k]}" for k, a, b in (("owner", "เจ้าของ", "Owner"), ("location", "สถานที่", "Location"), ("engineer", "วิศวกร", "Engineer"), ("license", "ใบอนุญาต", "License"),
                                                     ("revision", "แก้ไขครั้งที่", "Revision")) if project.get(k)]
    if who:
        p(", ".join(who))
    p(T(f"เหล็ก {tot['marks']} เบอร์ รวม {num(tot['pieces'])} ท่อน หนัก {num(tot['kg'])} กก. ตัดจากเหล็กเส้น {num(tot['bars'])} เส้น หนัก {num(tot['bought_kg'])} กก. เศษ {tot['waste'] * 100:.1f}%"
        f" (ยาวพอเก็บไว้ใช้ {num(tot['spare_kg'])} กก.)",
        f"{tot['marks']} bar marks, {num(tot['pieces'])} pieces, {num(tot['kg'])} kg, cut from {num(tot['bars'])} stock bars, {num(tot['bought_kg'])} kg; offcuts {tot['waste'] * 100:.1f}%"
        f" ({num(tot['spare_kg'])} kg long enough to keep)"))
    story.append(Spacer(1, 6))
    order = [[T("ขนาด", "Bar"), T("ชั้นคุณภาพ", "Grade"), T("ยาว (ม.)", "Length (m)"), T("จำนวน (เส้น)", "Bars"), T("น้ำหนัก (กก.)", "Weight (kg)")]]
    order += [[x["bar"], x["grade"], f"{x['stock']:g}", num(x["n"]), num(x["kg"], 1)] for x in q["order"]]
    order.append([T("รวม", "Total"), "", "", num(tot["bars"]), num(tot["bought_kg"], 1)])
    comp = [[T("ขนาด", "Bar"), T("BOQ สุทธิ (กก.)", "Take-off (kg)"), T("ตามรายการตัด (กก.)", "Cut list (kg)"), T("ซื้อจริง (กก.)", "Bought (kg)"), T("เศษ (%)", "Offcuts (%)"),
             T("มากกว่า BOQ (%)", "Over take-off (%)")]]
    pc = lambda a, b: f"{(a / b - 1) * 100:.1f}" if b else "–"                                                       # noqa: E731
    comp += [[x["bar"], num(x["boq_kg"], 1), num(x["list_kg"], 1), num(x["bought_kg"], 1), f"{(1 - x['list_kg'] / x['bought_kg']) * 100:.1f}" if x["bought_kg"] else "–",
              pc(x["bought_kg"], x["boq_kg"])] for x in q["compare"]]
    comp.append([T("รวม", "Total"), num(tot["boq_kg"], 1), num(tot["kg"], 1), num(tot["bought_kg"], 1), f"{tot['waste'] * 100:.1f}", pc(tot["bought_kg"], tot["boq_kg"])])
    strong = lambda rows: [("FONT", (0, len(rows) - 1), (-1, len(rows) - 1), bold, 7.5 if th else 7)]                 # noqa: E731
    a = R._table(order, [26 * mm, 24 * mm, 20 * mm, 24 * mm, 26 * mm], align_right_from=2, styles_extra=strong(order))
    b = R._table(comp, [18 * mm, 26 * mm, 28 * mm, 24 * mm, 20 * mm, 27 * mm], align_right_from=1, styles_extra=strong(comp))
    story.append(Table([[Paragraph(R._esc(T("เหล็กเส้นที่ต้องซื้อ", "Bars to buy")), st["h2"]), Paragraph(R._esc(T("เทียบกับ BOQ", "Against the quantity take-off")), st["h2"])], [a, b]],
                       colWidths=[126 * mm, W - 126 * mm], style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])))
    p(T("BOQ คิดความยาวศูนย์กลางถึงศูนย์กลาง ไม่รวมทาบ ของอ และเศษ", "The take-off counts bars node to node, without laps, hooks and offcuts."), "muted")
    red = R.ParagraphStyle("red", parent=st["note"], textColor=R.colors.HexColor("#b91c1c"))
    miss = _missing(q, th)
    if miss:
        story.append(Paragraph(R._esc(T("ยังไม่มีในรายการ: ไม่ผ่านหรือยังไม่ได้ออกแบบ", "Not in the list: fails or not designed") if not q["options"]["include_failing"] else
                                      T("ชิ้นส่วนที่ไม่ผ่านหรือยังไม่ได้ออกแบบ", "Parts that fail or are not designed")), st["h2"]))
    for t in miss + q["errors"] + (q["warnings_th"] if th else q["warnings"]):
        story.append(Paragraph(R._esc(t), red, bulletText="•"))
    p(T("หมายเหตุ", "Notes"), "h2")
    for t in q["notes_th"] if th else q["notes"]:
        story.append(Paragraph(R._esc(t), st["note"], bulletText="•"))

    # ---- the list
    story.append(PageBreak())
    p(T("รายการตัดดัด (ระยะนอกถึงนอก มม.)", "Bending list (outside dimensions, mm)"), "h1")
    head = [T("เบอร์", "Mark"), T("ชิ้นส่วน", "Part"), T("ตำแหน่ง", "Position"), T("ขนาด", "Bar"), T("รูปร่าง", "Shape"), T("ยาวตัด (ม.)", "Cut (m)"), T("ท่อน x ชุด", "No. x sets"),
            T("รวม", "Total"), T("น้ำหนัก (กก.)", "Weight (kg)"), T("อยู่ที่", "Where")]
    widths = [v * mm for v in (12, 22, 46, 13, 38, 16, 20, 14, 18)]
    widths.append(W - sum(widths))
    groups: OrderedDict = OrderedDict()
    for x in q["rows"]:
        groups.setdefault(x["key"], []).append(x)
    for rows in groups.values():
        story.append(CondPageBreak(32 * mm))
        kg = sum(x["kg"] for x in rows)
        p((rows[0]["title_th"] if th else rows[0]["title"]) + f": {num(kg)} " + T("กก.", "kg"), "h2")
        body = [head]
        for x in rows:
            piece = x["piece_th"] if th else x["piece"]
            body.append([x["mark"], x["part"], (x["pos_th"] if th else x["pos"]) + (f", {piece}" if piece else ""), x["bar"], _sketch(x["sketch"], font, 36 * mm, 15 * mm), f"{x['cut']:.2f}",
                         f"{x['n']} x {x['pieces']}", num(x["total"]), num(x["kg"], 1), Paragraph(R._esc(_ids(x["where"], 5) if th else ", ".join(list(OrderedDict.fromkeys(x["where"]))[:5])), st["cell"])])
            if not th:
                body[-1][2] = Paragraph(R._esc(body[-1][2]), st["cell"])
        story.append(R._table(body, widths, styles_extra=[("ALIGN", (4, 1), (4, -1), "CENTER"), ("ALIGN", (5, 0), (8, -1), "RIGHT"), ("FONT", (0, 1), (0, -1), bold, 8), ("LINEBELOW", (0, 1), (-1, -1), 0.3, R.GRID)]))

    # ---- the plan
    story.append(PageBreak())
    p(T("แผนตัดเหล็กเส้น", "Cutting plan"), "h1")
    p(T("แต่ละแถบคือเหล็กเส้น 1 เส้นตามสัดส่วน ตัวเลขบน = ความยาวตัด (ม.) ตัวเลขแดง = เบอร์เหล็ก ช่องเส้นประ = เศษ", "Every strip is one stock bar to scale: cut length (m) over the bar mark in red; dashed = offcut."), "muted")
    longest = max([t["stock"] for x in q["plan"] for t in x["patterns"]], default=1.0)
    sw = W - 58 * mm
    for x in q["plan"]:
        story.append(CondPageBreak(30 * mm))
        n = " + ".join(f"{num(b['n'])} × {b['stock']:g} " + T("ม.", "m") for b in x["bars"])
        tail = (x["title_th"] if th else x["title"])
        p(f"{x['bar']} {x['grade']}" + (f", {tail}" if tail else "") + f": {n}, " + T(f"เศษ {x['waste'] * 100:.1f}%", f"offcuts {x['waste'] * 100:.1f}%"), "h2")
        body = [[T("แบบที่", "No."), T("จำนวนเส้น", "Bars"), T("ตัดเป็น (ม.)", "Cut into (m)"), T("เศษ/เส้น (ม.)", "Offcut (m)")]]
        body += [[str(k), f"{num(t['n'])} × {t['stock']:g} " + T("ม.", "m"), _strip(t, longest, sw - 6, font, bold), f"{t['rest']:.2f}"] for k, t in enumerate(x["patterns"], 1)]
        story.append(R._table(body, [13 * mm, 25 * mm, sw, 20 * mm], styles_extra=[("ALIGN", (3, 0), (3, -1), "RIGHT")]))
    head_, foot = R._t(T("รายการตัดดัดเหล็กเสริม: ", "Bar cut list: ") + title), T("ตรวจกับแบบที่อนุมัติและระยะจริงหน้างานก่อนตัด", "Check against the approved drawings and the site before cutting.")
    day = datetime.datetime.now().strftime("%Y-%m-%d")

    def page(c, doc):
        c.saveState()
        w, h = doc.pagesize
        c.setStrokeColor(R.ACCENT)
        c.setLineWidth(0.8)
        c.line(12 * mm, h - 11 * mm, w - 12 * mm, h - 11 * mm)
        c.setFont(font, 7.5)
        c.setFillColor(R.MUTED)
        c.drawString(12 * mm, h - 9.5 * mm, head_, shaping=th)
        c.drawRightString(w - 12 * mm, h - 9.5 * mm, day)
        c.drawString(12 * mm, 7 * mm, foot, shaping=th)
        c.drawRightString(w - 12 * mm, 7 * mm, T(f"หน้า {doc.page}", f"Page {doc.page}"), shaping=th)
        c.restoreState()
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=size, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=15 * mm, bottomMargin=12 * mm, title=head_, author="Structural Analyze",
                      creator="Structural Analyze").build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


# --------------------------------------------------------------------------------------------------------------------- API
def _file(req, tail):
    name = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in (req["model"].get("name") or "model"))[:60]
    return {"Content-Disposition": f'attachment; filename="{name}-{tail}"'}


@router.post("/api/bar-list")
def run_bar_list(req: dict):
    """{"model": {...}, "options": {"stock": {"all": [10], "DB25": [10, 12]}, "laps": "drawn" | "long", "round": 10, "group": "all" | "phase", "keep": 1.0,
    "include_failing": false}, "rc_options": {...}} -> bending list, cutting plan and bars to buy; see bar_list.py."""
    with api_errors("The bar cut list"):
        return _r(bar_list(req["model"], req.get("options") or {}, req.get("rc_options") or {}))


@router.post("/api/bar-list/xlsx")
def run_bar_list_xlsx(req: dict):
    with api_errors("The bar cut list"):
        data = bar_list_xlsx(req["model"], req.get("options") or {}, req.get("rc_options") or {})
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=_file(req, "bar-cut-list.xlsx"))


@router.post("/api/bar-list/pdf")
def run_bar_list_pdf(req: dict):
    """The request of /api/bar-list with "lang": "th" | "en" and "project": {"project", "owner", "location",
    "engineer", "license", "revision"}, all optional."""
    with api_errors("The bar cut list"):
        data = bar_list_pdf(req["model"], req.get("options") or {}, req.get("rc_options") or {}, req.get("lang") or "th", req.get("project"))
    return Response(data, media_type="application/pdf", headers=_file(req, "bar-cut-list.pdf"))


__all__ = ["bar_list_xlsx", "bar_list_pdf", "router"]
