"""Reinforced concrete sheets of the structural drawings: standard bar details, beam and column schedules with drawn sections,
long sections of the beam lines and column elevations (see detailing.py for the lengths).

Bars, ties and spacings are those of the design. What the design does not give and is drawn by practice says PRACTICE.
"""
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np

from .detailing import (FIRST_STIRRUP, TOP_CAST, _along, beam_lines, column_stacks, lengths, split_set, tie_hook, up)
from .drawing_sheet import AREA, BLUE, Cell, GREY, INK, MM, RED, Rec, Sheet, fit_scale, matrix, pack, panel, table, text_width
from .drawing_views import NG_FILL, natural, size_text
from .member_draw import TIE, beam_section, column_section, hoop_run, spacing, tie_text
from .rc_design import BARS, GRADES, hoop_grade
from .rc_quantities import count
from .rebar_draw import BAR

SECTION_SCALES = (10, 15, 20, 25, 30, 40, 50)
AW, AH = AREA[2] - AREA[0], AREA[3] - AREA[1]


def _arc(cx, cy, r, a0, a1, n=8):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


def _break(R, x0, x1, y, w=0.15):
    """Break line of a cut-off member."""
    m = (x0 + x1) / 2
    R.poly([(x0 - 1, y), (m - 0.9, y), (m - 0.3, y + 1.0), (m + 0.3, y - 1.0), (m + 0.9, y), (x1 + 1, y)], w=w, closed=False)


def _vbreak(R, x, y0, y1, w=0.15):
    m = (y0 + y1) / 2
    R.poly([(x, y0 - 1), (x, m - 0.9), (x + 1.0, m - 0.3), (x - 1.0, m + 0.3), (x, m + 0.9), (x, y1 + 1)], w=w, closed=False)


def _level(R, x, y, s, size=5.8):
    R.line(x, y, x + 6, y, w=0.15, color=BLUE)
    R.poly([(x + 2, y), (x + 1, y + 1.6), (x + 3, y + 1.6)], w=0.15, color=BLUE)
    R.text(x + 6.8, y - 0.8, s, size, "start", color=BLUE)


def _opts(ds):
    from .rc_design import DEFAULTS
    return {**DEFAULTS, **((ds.get("rc") or {}).get("options") or {})}


# ------------------------------------------------------------------------------------------------------- standard details
def _hooks() -> Rec:
    R = Rec()
    b = dict(w=0.9, color=BAR, closed=False)
    # 90 degrees
    R.poly([(0, 0), (30, 0)] + _arc(30, -4, 4, 90, 0)[1:] + [(34, -18)], **b)
    R.line(6, 4, 6, -20, w=0.13, color=GREY, dash=(1.5, 0.8))
    R.text(6, 5, "FACE OF SUPPORT", 5.2, color=GREY)
    R.dim(6, -22, 34.5, -22, "Ldh")
    R.dim(38, -18, 38, -4, "12 db")
    R.leader(31.2, -2.8, 20, -9, "D", 5.8, shelf=2)
    R.text(18, -28.5, "90° HOOK", 6.2, bold=True)
    # 180 degrees
    x = 52
    R.poly([(x, 0), (x + 24, 0)] + _arc(x + 24, -4, 4, 90, -90, 12)[1:] + [(x + 15, -8)], **b)
    R.line(x + 6, 4, x + 6, -20, w=0.13, color=GREY, dash=(1.5, 0.8))
    R.dim(x + 6, -22, x + 28.5, -22, "Ldh")
    R.dim(x + 15, -11.5, x + 24, -11.5, "4 db, 65")
    R.leader(x + 26.6, -4, x + 33, 2, "D", 5.8, shelf=2)
    R.text(x + 16, -28.5, "180° HOOK", 6.2, bold=True)
    # stirrup
    x, w, h, r = 96, 18, 26, 2.0
    t = dict(w=0.7, color=TIE, closed=True)
    y = -21
    R.poly(_arc(x + w - r, y + h - r, r, 0, 90) + _arc(x + r, y + h - r, r, 90, 180) + _arc(x + r, y + r, r, 180, 270) + _arc(x + w - r, y + r, r, 270, 360), **t)
    for dx, dy in ((0.3, -2.6), (2.6, -0.3)):
        R.line(x + dx, y + h + dy, x + dx + 5.2, y + h + dy - 5.2, w=0.7, color=TIE)
    for px in (x + 2.2, x + w - 2.2):
        for py in (y + 2.2, y + h - 2.2):
            R.circle(px, py, 1.1, w=0.1, color=BAR, fill=BAR)
    R.leader(x + 7.0, y + h - 6.5, x + w + 4, y + h - 9, ["135° HOOKS", "6 db, 75 mm"], 5.6, TIE)
    R.leader(x + w - 0.6, y + 0.6, x + w + 4, y + 5, "D (TIES)", 5.6, TIE)
    R.text(x + w / 2, -28.5, "STIRRUP / TIE", 6.2, bold=True)
    return R


def _typical_beam(quake=False) -> Rec:
    """Bar arrangement of a continuous beam, not to scale. ``quake``: hoops closer within 2h of the supports, no laps there (DPT 5.2.7.3, 5.2.8)."""
    R = Rec()
    X, wc, h, c = (0.0, 76.0, 152.0), 9.0, 17.0, 2.2
    for k, x in enumerate(X):
        for ya, yb in ((0, 9), (-h, -h - 11)):
            R.line(x - wc / 2, ya, x - wc / 2, yb, w=0.3)
            R.line(x + wc / 2, ya, x + wc / 2, yb, w=0.3)
        _break(R, x - wc / 2, x + wc / 2, 9)
        _break(R, x - wc / 2, x + wc / 2, -h - 11)
        if k in (0, 2):
            s = -1 if k == 0 else 1
            R.line(x + s * wc / 2, 0, x + s * wc / 2, -h, w=0.3)
        if k:
            a, b = X[k - 1] + wc / 2, x - wc / 2
            R.line(a, 0, b, 0, w=0.3)
            R.line(a, -h, b, -h, w=0.3)
            n = 17
            xt = [a + 1.6 + (b - a - 3.2) * i / (n - 1) for i in range(n)]
            if quake:
                xt = [a + 1.4 + 1.9 * i for i in range(9)] + [b - 1.4 - 1.9 * i for i in range(9)]
                xt += [a + 16.6 + (b - a - 33.2) * i / 8 for i in range(1, 8)]
            for xs in xt:
                R.line(xs, -c + 0.5, xs, -h + c - 0.5, w=0.18, color=TIE)
    xa, xb = X[0] - wc / 2 + c, X[2] + wc / 2 - c
    m1, m2 = (X[0] + X[1]) / 2, (X[1] + X[2]) / 2
    bar = dict(w=0.7, color=BAR, closed=False)
    R.poly([(xa, -c - 7), (xa, -c), (m1 + 7, -c)], **bar)
    R.poly([(m1 - 7, -c - 1.1), (m2 + 7, -c - 1.1)], **bar)
    R.poly([(m2 - 7, -c), (xb, -c), (xb, -c - 7)], **bar)
    lb = X[1] - wc / 2 - 17 - 7 if quake else X[1]                                        # middle of the bottom lap
    R.poly([(xa + 1.2, -h + c + 7), (xa + 1.2, -h + c), (lb + 7, -h + c)], **bar)
    R.poly([(lb - 7, -h + c + 1.1), (xb - 1.2, -h + c + 1.1), (xb - 1.2, -h + c + 7)], **bar)
    R.dim(m1 - 7, 3.0, m1 + 7, 3.0, "Ls (TOP)")
    R.dim(m2 - 7, 3.0, m2 + 7, 3.0, "Ls (TOP)")
    R.dim(lb - 7, -h - 3.6, lb + 7, -h - 3.6, "Ls")
    for a, b in ((X[0] + wc / 2, X[1] - wc / 2), (X[1] + wc / 2, X[2] - wc / 2)):
        t = (b - a) / 3
        if quake:
            for u, v, s in ((a, a + 17, "2h"), (a + 17, b - 17, "LAPS HERE (TOP, BOTTOM)"), (b - 17, b, "2h")):
                R.dim(u, 8.6, v, 8.6, s)
            for u, v, s in ((a, a + 17, "HOOPS s1"), (a + 17, b - 17, "s2"), (b - 17, b, "HOOPS s1")):
                R.dim(u, -h - 9.4, v, -h - 9.4, s, color=TIE)
            continue
        R.dim(a, 8.6, a + t, 8.6, "Ln / 3")
        R.dim(a + t, 8.6, a + 2 * t, 8.6, "TOP LAPS HERE")
        R.dim(a + 2 * t, 8.6, b, 8.6, "Ln / 3")
        q = (b - a) / 4
        R.dim(a, -h - 9.4, a + q, -h - 9.4, "Ln / 4")
        R.dim(b - q, -h - 9.4, b, -h - 9.4, "Ln / 4")
        R.text((a + b) / 2, -h - 10.2, "BOTTOM LAPS AT THE SUPPORTS", 5.2, color=BLUE)
    R.dim(xa, -h - 14.6, X[0] + wc / 2, -h - 14.6, "Ldh")
    R.dim(X[2] - wc / 2, -h - 14.6, xb, -h - 14.6, "Ldh")
    R.leader(X[0] + wc / 2 + 0.9, -h / 2, X[0] + 22, -h / 2 - 2, "FIRST HOOP AT 50 MAX." if quake else "FIRST STIRRUP AT 50", 5.4, TIE)
    return R


def _typical_column(quake=False) -> Rec:
    """Bar arrangement of a column from the footing to the top, not to scale. ``quake``: hoops closer over l0 at both ends (DPT 5.2.7.4, 5.2.9.4)."""
    R = Rec()
    w, c = 13.0, 2.2
    y0, y1, y2, hb = 0.0, 64.0, 122.0, 9.0
    R.rect(-17, -13, 17, 0, w=0.35)
    for a, b in ((y0, y1), (y1, y2)):
        R.line(-w / 2, a, -w / 2, b - hb, w=0.3)
        R.line(w / 2, a, w / 2, b - hb, w=0.3)
        for s in (-1, 1):
            R.line(s * w / 2, b - hb, s * 17, b - hb, w=0.3)
            R.line(s * (w / 2 if b == y1 else 0), b, s * 17, b, w=0.3)
            _vbreak(R, s * 17, b - hb, b)
    xb = w / 2 - c
    bar = dict(w=0.7, color=BAR, closed=False)
    m1, m2 = (y0 + y1 - hb) / 2, (y1 + y2 - hb) / 2
    for s in (-1, 1):
        R.poly([(s * (xb + 6), -11), (s * xb, -11), (s * xb, m1 + 7)], **bar)
        R.poly([(s * (xb - 1.1), m1 - 7), (s * (xb - 1.1), m2 + 7)], **bar)
        R.poly([(s * xb, m2 - 7), (s * xb, y2 - c), (s * (xb - 4.0), y2 - c)], **bar)
    y, l0 = -7.0, 13.0
    while y < y2 - c - 1:
        R.line(-xb - 0.6, y, xb + 0.6, y, w=0.18, color=TIE)
        y += 1.9 if quake and any(a - (hb if a else 7) - 0.5 < y < a + l0 or b - hb - l0 < y < b for a, b in ((y0, y1), (y1, y2))) else 3.6
    R.dim(-22, m1 - 7, -22, m1 + 7, "Ls")
    R.dim(-22, m2 - 7, -22, m2 + 7, "Ls")
    q = l0 if quake else (y1 - hb) / 4
    R.dim(22, y0, 22, q, "l0" if quake else "Hn / 4")
    R.dim(22, q, 22, y1 - hb - q, "LAPS AT MID-HEIGHT" if quake else "LAPS HERE")
    R.dim(22, y1 - hb - q, 22, y1 - hb, "l0" if quake else "Hn / 4")
    if quake:
        for a, b, s in ((0, q, "HOOPS s1"), (q, y1 - hb - q, "HOOPS s2"), (y1 - hb - q, y1 - hb, "HOOPS s1"), (y1 - hb, y1, "JOINT")):
            R.dim(28, a, 28, b, s, 5.4, color=TIE)
        R.text(30, y1 - hb / 2 - 0.9, "HOOPS s1", 5.0, "start", color=TIE)
    R.text(22, -4, "HOOPS THROUGH" if quake else "TIES THROUGH", 5.0, "start", color=TIE)
    R.text(22, -6.4, "THE JOINTS", 5.0, "start", color=TIE)
    R.line(xb + 0.6, -3.4, 21, -3.4, w=0.13, color=TIE)
    R.text(0, -16.5, "FOOTING", 5.4)
    return R


def _beam_end() -> Rec:
    """End of a beam in a column: where Ldh is measured."""
    R = Rec()
    wc, h, c = 16.0, 20.0, 2.6
    R.poly([(-wc, 11), (-wc, -h - 11)], w=0.3)
    for a, b in ((11, 0), (-h, -h - 11)):
        R.line(0, a, 0, b, w=0.3)
    for y in (0, -h):
        R.line(0, y, 30, y, w=0.3)
    _break(R, -wc, 0, 11)
    _break(R, -wc, 0, -h - 11)
    _vbreak(R, 30, -h, 0)
    x = -wc + c
    R.line(x - 0.9, 10, x - 0.9, -h - 10, w=0.5, color=BAR)
    R.line(-c, 10, -c, -h - 10, w=0.5, color=BAR)
    for sgn, y in ((1, -c), (-1, -h + c)):
        R.poly([(x, y - sgn * 7), (x, y), (28.5, y)], w=0.7, color=BAR, closed=False)
    for i in range(7):
        R.line(2 + 4 * i, -c + 0.5, 2 + 4 * i, -h + c - 0.5, w=0.18, color=TIE)
    R.dim(x, 4.0, 0, 4.0, "Ldh")
    R.dim(-wc, -h - 14, x, -h - 14, "")
    R.text(-wc - 0.5, -h - 17.5, "COVER + TIE", 5.2, color=BLUE)
    R.leader(0, -h / 2, 8, -h - 6, "FACE OF THE SUPPORT", 5.4)
    return R


def _bars_change() -> Rec:
    """Other bars in the next span: both run Ld past the face of the support."""
    R = Rec()
    w, h, c = 9.0, 18.0, 2.4
    for a, b in ((9, 0), (-h, -h - 9)):
        R.line(-w / 2, a, -w / 2, b, w=0.3)
        R.line(w / 2, a, w / 2, b, w=0.3)
    _break(R, -w / 2, w / 2, 9)
    _break(R, -w / 2, w / 2, -h - 9)
    for s in (-1, 1):
        for y in (0, -h):
            R.line(s * w / 2, y, s * 32, y, w=0.3)
        _vbreak(R, s * 32, -h, 0)
        for i in range(6):
            R.line(s * (w / 2 + 2 + 4 * i), -c + 0.4, s * (w / 2 + 2 + 4 * i), -h + c - 0.4, w=0.18, color=TIE)
    e = w / 2 + 18
    for y, d in ((-c, -1.0), (-h + c, 1.0)):
        R.line(-31, y, e, y, w=0.7, color=BAR)
        R.line(-e, y + d, 31, y + d, w=0.7, color=BAR)
    R.dim(w / 2, 4.0, e, 4.0, "Ld (TOP)")
    R.dim(-e, 4.0, -w / 2, 4.0, "Ld (TOP)")
    R.dim(w / 2, -h - 4.5, e, -h - 4.5, "Ld")
    R.dim(-e, -h - 4.5, -w / 2, -h - 4.5, "Ld")
    return R


def _symbols(th: bool) -> Rec:
    """Marks used on the sheets."""
    R = Rec()

    def bubble(x, y):
        R.line(x - 6, y, x - 3, y, w=0.1, color=GREY, dash=(2, 0.6, 0.5, 0.6))
        R.circle(x, y, 3.0, w=0.25)
        R.text(x, y - 1.1, "A", 7.5, bold=True)

    def level(x, y):
        _level(R, x - 5, y, "", 5.8)

    def slab(x, y):
        R.poly([(x - 6, y), (x - 4.6, y + 3.2), (x + 4.6, y + 3.2), (x + 6, y), (x + 4.6, y - 3.2), (x - 4.6, y - 3.2)], w=0.2)
        R.line(x - 6, y, x + 6, y, w=0.12)
        R.text(x, y + 0.7, "SL1", 6, bold=True)
        R.text(x, y - 2.4, "t = 100", 4.8)

    def cut(x, y):
        for s in (-1, 1):
            R.line(x + s * 5.5, y, x + s * 2.6, y, w=0.45)
            R.text(x + s * 4, y + 0.8, "A", 6, bold=True)

    def bar(x, y):
        R.line(x - 6, y + 1.2, x + 6, y + 1.2, w=0.7, color=BAR)
        R.line(x - 6, y - 1.2, x + 6, y - 1.2, w=0.4, color=TIE)

    def red(x, y):
        R.rect(x - 6, y - 1.6, x + 6, y + 1.6, w=0.25, fill=NG_FILL, color=RED)
    rows = [(bubble, "แนวเสา (Grid)", "grid line"), (level, "ระดับ EL เป็นเมตร ตามค่า z ของโมเดล", "level EL in metres, z of the model"),
            (slab, "ชื่อแผ่นพื้นและความหนา (มม.)", "slab mark and thickness (mm)"), (cut, "แนวตัด", "section line"),
            (bar, "เหล็กเสริมหลัก (แดง) เหล็กปลอก (เขียว)", "main bars (red), stirrups and ties (green)"),
            (red, "ไม่ผ่านการตรวจ (N.G.) หรือยังไม่ได้ออกแบบ", "check fails (N.G.) or not designed")]
    for k, (fn, a, b) in enumerate(rows):
        y = -8.4 * k
        fn(8, y)
        R.text(20, y - 1.0, a if th else b, 6.4, "start")
    return R


def _quake_notes(ds, ctx) -> list[tuple[str, str]]:
    """Notes of the standard sheet for hoops designed to DPT 1301/1302-61 (Thai, English)."""
    lv = ds["eqd"]["levels"]
    out = [("เหล็กปลอกคาน เสา และข้อต่อ ออกแบบตาม มยผ. 1301/1302-61 บทที่ 5.2 ระดับ" + (f"{lv['frame_th']}" if lv["frame"] in ("intermediate", "special") else "เสาปลายกำแพงเหนียวพิเศษ") +
            " ปลายเหล็กปลอกงอ 135 องศา ยาว 6 db และไม่น้อยกว่า 75 มม. ผลตรวจดูแผ่น {@seismic}",
            "Hoops of beams, columns and joints are designed to DPT 1301/1302-61 chapter 5.2, " + (f"{lv['frame']} level" if lv["frame"] in ("intermediate", "special") else "columns at the ends of special walls") +
            ". Hoop ends: 135 degrees, 6 db and at least 75 mm. Checks: sheet {@seismic}."),
           ("ห้ามทาบเหล็กในข้อต่อและภายใน 2h จากขอบจุดรองรับของคาน เสาทาบที่กลางความสูง เหล็กปลอก s1 ใส่ต่อเนื่องผ่านข้อต่อ",
            "No laps in the joints or within 2h of the beam supports; columns lap at mid-height. The hoops s1 go on through the joints.")]
    if any((t["rebar"].get("hoop") or {}).get("legs", 2) > 2 for t in ctx.types.get("beams", [])):
        out.append(("ขาในของเหล็กปลอกคานต้องเกี่ยวเหล็กแกน ตำแหน่งที่ไม่มีเหล็กแกนให้เสริมเหล็กยึด DB12 (แนวปฏิบัติ ไม่ได้นับในตารางปริมาณ)",
                    "Inner legs of beam hoops go around main bars; where there is none add a DB12 hanger bar (practice, not in the bar quantities)."))
    laps = sorted({t["rebar"]["hoop"]["lap_s"] for t in ctx.types.get("beams", []) if (t["rebar"].get("hoop") or {}).get("lap_s")})
    if laps:
        out.append((f"ตลอดระยะทาบของเหล็กคาน เหล็กปลอกห่างกันไม่เกินค่า LAP ในตารางคาน ({spacing(laps[0])} ม. ขึ้นไป ข้อ 5.2.8.2.3) เหล็กปลอกส่วนนี้ไม่ได้นับในตารางปริมาณ",
                    f"Over laps of beam bars the hoops are at most at the LAP spacing of the beam schedule ({spacing(laps[0])} m or more, 5.2.8.2.3); these extra hoops are not in the bar quantities."))
    return out


def standard_sheet(ctx, ds, lang="th") -> list[Sheet]:
    """One sheet with covers, hooks, development and lap lengths and the usual bar arrangement."""
    if not (ctx.types.get("beams") or ctx.types.get("columns")):
        return []
    th = lang == "th"
    o = _opts(ds)
    fy, fyt = GRADES[o["main_grade"]], GRADES[o["tie_grade"]]
    fcs = sorted({round(t["fc"]) for k in ("beams", "columns") for t in ctx.types.get(k, [])})
    qb, qc = (any(t["rebar"].get("hoop") for t in ctx.types.get(k, [])) for k in ("beams", "columns"))                 # hoops of the seismic design
    x0, y0, x1, y1 = AREA
    placed = []

    def at(r, x, top):
        placed.append((r, x, top - r.size()[1]))
    lw, rw = 160.0, AW - 160.0 - 4
    at(panel(_hooks(), "HOOKS AND BENDS", lw, 60, "ของอและการดัดปลายเหล็ก"), x0, y1)
    at(panel(_typical_beam(qb), "BEAM BARS, SEISMIC HOOPS (N.T.S.)" if qb else "BEAM BARS, USUAL ARRANGEMENT (N.T.S.)", rw, 66, "การจัดเหล็กคานต้านแผ่นดินไหว" if qb else "การจัดเหล็กคานทั่วไป"), x1 - rw, y1)
    at(panel(_typical_column(qc), "COLUMN BARS (N.T.S.)", 76, AH - 70, "การจัดเหล็กเสา"), x1 - 76, y1 - 70)
    mw = rw - 80
    at(panel(_beam_end(), "BEAM END IN A COLUMN (N.T.S.)", (mw - 4) / 2, 72, ""), x1 - rw, y1 - 70)
    at(panel(_bars_change(), "BARS CHANGE AT A SUPPORT (N.T.S.)", (mw - 4) / 2, 72, ""), x1 - rw + (mw + 4) / 2, y1 - 70)
    at(panel(_symbols(th), "SYMBOLS", mw, AH - 70 - 76, "สัญลักษณ์"), x1 - rw, y1 - 146)
    used = {split_set(t["rebar"][f])[1] for t in ctx.types.get("beams", []) for f in ("top", "bottom", "side") if t["rebar"].get(f)}
    used |= {split_set(t["rebar"]["bars"])[1] for t in ctx.types.get("columns", [])}
    names = [n for n in BARS if n.startswith("DB") and (n in used or n in ("DB12", "DB16", "DB20", "DB25") or n in o["beam_bars"] + o["column_bars"])]
    top = y1 - 66
    for fc in fcs[:2]:
        rows = []
        for n in names:
            L = lengths(n, fc, fy)
            rows.append([n, *(str(L[k]) for k in ("ld", "ld_top", "ldh", "lap", "lap_top", "lap_c", "bend", "tail90", "tail180"))])
        t = table(f"BAR LENGTHS (mm)  ระยะฝังและระยะทาบ:  fc' = {fc:.0f} ksc, {o['main_grade']} (fy = {fy:.0f} ksc)",
                  [("Bar", 14), ("Ld", 15), ("Ld top", 16), ("Ldh", 15), ("Ls", 15), ("Ls top", 16), ("Ls compr.", 18), ("D bend", 16), ("Tail 90°", 17), ("Tail 180°", 18)], rows)
        at(t, x0, top)
        top -= t.size()[1] + 6
    tk = [tie_hook(n) for n in BARS if n in {o["stirrup"]} | {t["rebar"]["tie_bar"] for k in ("beams", "columns") for t in ctx.types.get(k, [])}]
    if qb or qc:
        tt = table("HOOPS, STIRRUPS, TIES (mm)", [("Bar", 11), ("Grade", 11), ("D bend", 13), ("Tail 135°", 15)], [[k["bar"], hoop_grade(k["bar"], o), str(k["bend"]), str(k["tail135"])] for k in tk])
    else:
        tt = table(f"STIRRUPS AND TIES (mm), {o['tie_grade']}", [("Bar", 13), ("D bend", 15), ("Tail 135°", 17)], [[k["bar"], str(k["bend"]), str(k["tail135"])] for k in tk])
    cov = [["คาน เสา" if th else "Beams, columns", f"{float(o['cover']) * 1000:.0f}"]]
    if (ds.get("fdn") or {}).get("groups"):
        cov.append(["ฐานราก (ติดดิน)" if th else "Footings (against soil)", f"{ds['fdn']['groups'][0]['cover'] * 10:.0f}"])
    for key, lab in (("sdn", "พื้น" if th else "Slabs"), ("stn", "บันได" if th else "Stairs")):
        c = ((ds.get(key) or {}).get("options") or {}).get("cover")
        if c:
            cov.append([lab, f"{float(c) * 1000:.0f}"])
    ct = table("CLEAR COVER (mm)  ระยะหุ้ม", [("Part", 36), ("Cover", 13)], cov)
    b0 = next(iter(ctx.types.get("beams") or ctx.types.get("columns")))["rebar"]
    ex = [[str(b0.get("top") or b0.get("bars")).split(" ")[0], "จำนวนเส้น - ขนาด (มม.)" if th else "number of bars - size (mm)"],
          [tie_text(b0), ("ขนาด @ ระยะ s1 ใน 2h หรือ l0 / s2 ที่อื่น (ม.)" if th else "size @ s1 within 2h or l0 / s2 elsewhere (m)") if b0.get("hoop") else "ขนาด @ ระยะห่าง (ม.)" if th else "size @ spacing (m)"],
          ["DB / RB", f"ข้ออ้อย {o['main_grade']} / กลม {o['tie_grade']} (fy {fyt:.0f} ksc)" if th else f"deformed {o['main_grade']} / round {o['tie_grade']} (fy {fyt:.0f} ksc)"],
          ["Ld, Ldh, Ls", "ระยะฝังตรง ระยะฝังของอ ระยะทาบ" if th else "development, hook, lap length"],
          ["Ln, Hn", "ช่วงว่างคาน ความสูงว่างเสา" if th else "clear span, clear height"], ["E.F.", "แต่ละด้าน" if th else "each face"]]
    if qc:
        ex.append(["l0", "ช่วงปลายเสาที่ใส่เหล็กปลอกถี่ ดูตารางเสา" if th else "end zone of a column with close hoops, see the schedule"])
    et = table("READING THE BAR MARKS  การอ่านสัญลักษณ์", [("Mark", 20), ("Meaning", 48)], ex)
    at(tt, x0, top)
    at(ct, x0, top - tt.size()[1] - 6)
    at(et, x0 + 58, top)
    n = Rec()
    n.text(0, 0, "NOTES  หมายเหตุ", 7.6, "start", True)
    y = -3.0
    items = [
        (f"ระยะฝัง Ld ตาม ACI 318-95 ข้อ 12.2.2 (มีเหล็กปลอกไม่น้อยกว่าขั้นต่ำ ระยะช่องว่างและระยะหุ้มไม่น้อยกว่า db) เหล็กบนที่มีคอนกรีตใต้เหล็กเกิน {TOP_CAST * 1000:.0f} มม. คูณ 1.3",
         f"Ld by ACI 318-95 12.2.2 (at least minimum stirrups or ties, clear spacing and cover not less than db); top bars with more than {TOP_CAST * 1000:.0f} mm of concrete below x 1.3."),
        ("ระยะทาบ Ls เป็นแบบ Class B = 1.3 Ld (12.15) ใช้กับเสาด้วย ส่วน Ls compr. ใช้ได้เฉพาะเหล็กเสาที่รับแรงอัดเท่านั้น (12.16.1)",
         "Laps Ls are Class B = 1.3 Ld (12.15), also for columns; Ls compr. only for column bars that stay in compression (12.16.1)."),
        ("ของอ Ldh เป็นค่าที่ fy เต็ม ไม่ใช้ตัวลด 0.7 และ 0.8 ที่ปลายคานของโครงต้านแผ่นดินไหวใช้ค่าที่ fy เต็มสำหรับของอที่อยู่ในแกนเสา (ดูหมายเหตุของแผ่นต้านแผ่นดินไหว)",
         "Ldh is for full fy, without the 0.7 and 0.8 factors; at the ends of seismic beams it is that for full fy inside the core of the column (see the notes of the seismic sheets).") if qb else
        ("ของอ Ldh เป็นค่าที่ fy เต็ม ไม่ใช้ตัวลด 0.7 และ 0.8 ที่ปลายคานใช้ค่าที่ลดตามเหล็กที่ต้องการต่อเหล็กที่ใส่ (12.5.3.4) ดูแผ่น {@beams}",
         "Ldh is for full fy, without the 0.7 and 0.8 factors; at beam ends it is reduced by As required / As provided (12.5.3.4), see sheet {@beams}."),
        *(_quake_notes(ds, ctx) if qb or qc else [
            ("ตำแหน่งทาบ เหล็กปลอกตัวแรกที่ 50 มม. และเหล็กปลอกในจุดต่อ เขียนตามแนวปฏิบัติ (สมมติ) ยังไม่ได้ตรวจแรงเฉือนในจุดต่อคาน-เสาและข้อกำหนดต้านแผ่นดินไหว",
             "Lap positions, the first stirrup at 50 mm and ties through the joints are practice (assumed). Joint shear and seismic detailing are not checked."),
            ("คานในโครงที่รับลมหรือแผ่นดินไหว: ACI 318-95 ข้อ 12.11.2 ให้ยึดเหล็กล่างที่จุดรองรับให้ได้ถึง fy ข้อนี้โปรแกรมยังไม่ตรวจ",
             "Frames that carry wind or earthquake: ACI 318-95 12.11.2 asks for bottom bars anchored for fy at the supports; the program does not check it.")]),
    ]
    for k, (a, b) in enumerate(items):
        s = (a if th else b).replace("{@beams}", "รูปด้านยาวคาน" if th else "BEAM ELEVATIONS").replace("{@seismic}", "รายละเอียดเหล็กเสริมต้านแผ่นดินไหว" if th else "SEISMIC DETAILS")
        n.text(0, y - 3.0, f"{k + 1}.", 6.4, "start")
        y -= n.para(5, y, lw - 7, s, 6.2) + 0.6
    low = top - max(tt.size()[1] + 6 + ct.size()[1], et.size()[1]) - 5
    at(n, x0, low)
    return [Sheet("รายละเอียดมาตรฐานเหล็กเสริม", "STANDARD REINFORCEMENT DETAILS", placed, "standard")]


# -------------------------------------------------------------------------------------------------------------- schedules
def _section_cells(types: list[dict], fig, wmax: float, hmax: float) -> tuple[dict, int]:
    """{type name: Rec of the section} at one scale."""
    figs = {t["name"]: fig(t, False) for t in types}
    for F in figs.values():
        F.title = ""
    for s in SECTION_SCALES:
        if all(w / MM <= wmax and h / MM <= hmax for w, h, _ in (F.paper_size(s) for F in figs.values())):
            break
    out = {}
    for k, F in figs.items():
        out[k] = Rec()
        out[k].fig(F, s)
    return out, s


def _fc_text(t):
    return f"fc' = {t['fc']:.0f} ksc"


def _quake_cell(t) -> list[str]:
    """Result of the seismic checks in a schedule: only what fails is marked."""
    d = t.get("ductile")
    if not d:
        return ["-"]
    return [f"N.G. {d['util']:.2f}"] + _wrap(d["governing"]["name"].split(" "), 38, 5.8, " ") if d["status"] == "fail" else [f"max. {d['util']:.2f}"] if d["util"] is not None else ["NOT COVERED"]


def beam_schedule(ctx, ds) -> list[Rec]:
    types = ctx.types.get("beams", [])
    if not types:
        return []
    fy = GRADES[_opts(ds)["main_grade"]]
    figs, s = _section_cells(types, beam_section, 46, 78)
    cols = []
    for t in types:
        rb = t["rebar"]
        cell = {"SECTION": [figs[t["name"]]], "SIZE": [f"{t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}", _fc_text(t)]}
        for f in ("top", "bottom"):
            cell[f] = [str(rb[f]).replace(" (constructive)", "").replace(" (2 layers)", ", 2 LAYERS")] + (["(HANGER BARS)"] if "constructive" in str(rb[f]) else [])
        cell["side"] = [f"{rb['side'].split(' ')[0]} E.F."] if rb.get("side") else ["-"]
        cell["ties"] = [tie_text(rb), f"{int(rb.get('legs', 2))} LEGS" + (", CLOSED" if rb.get("torsion") else "")]
        if rb.get("hoop"):
            cell["ties"].append(f"2h = {rb['hoop']['zone'] * 1000:.0f}" + (f", LAP @ {spacing(rb['hoop']['lap_s'])}" if rb["hoop"].get("lap_s") else ""))
        cell["quake"] = _quake_cell(t)
        lt, lb = (lengths(split_set(rb[f])[1], t["fc"], fy) for f in ("top", "bottom"))
        cast = t["h"] - t["cover"] - (BARS[rb["tie_bar"]][0] + lt["db"] / 10) / 100
        cell["lap"] = [f"TOP {lt['lap_top' if cast > TOP_CAST else 'lap']}", f"BOTTOM {lb['lap']}"]
        cell["n"] = [str(len(t["members"]))]
        cols.append((t["name"], cell))
    rows = [("SECTION", ["SECTION", f"SCALE 1:{s}"]), ("SIZE", ["b × h (mm)", "CONCRETE"]), ("top", ["TOP BARS"]), ("bottom", ["BOTTOM BARS"]), ("side", ["SIDE BARS"]),
            ("ties", ["HOOPS (m)", "IN 2h / ELSEWHERE"] if any(t["rebar"].get("hoop") for t in types) else ["STIRRUPS (m)"]), ("lap", ["LAP Ls (mm)"]), ("n", ["MEMBERS"])]
    if any(t.get("ductile") for t in types):
        rows.insert(-1, ("quake", ["SEISMIC CHECKS", "DEMAND / CAPACITY"]))
    out = []
    per = max(1, int((AW - 26) // max(44.0, max(r.size()[0] for r in figs.values()) + 5)))
    for k in range(0, len(cols), per):
        part = cols[k:k + per]
        R = matrix("BEAM SCHEDULE  ตารางเหล็กคาน" + (" (CONT.)" if k else ""), [(["MARK"], [c[0] for c in part])] + [(lab, [c[1][key] for c in part]) for key, lab in rows], len(part),
                   min_w=44.0)
        out.append(R)
    return out


def _grid_name(ctx, x, y) -> str:
    gx = next((n for n, p in ctx.gx if abs(p - x) < 0.05), None)
    gy = next((n for n, p in ctx.gy if abs(p - y) < 0.05), None)
    if gx is None or gy is None:
        return f"({x:.2f}, {y:.2f})"
    return f"{gy}-{gx}" if gx[:1].isdigit() and not gy[:1].isdigit() else f"{gx}-{gy}"


def _wrap(names: list[str], width: float, size=6.2, sep=", ") -> list[str]:
    out = [""]
    for n in names:
        t = f"{out[-1]}{sep}{n}" if out[-1] else n
        if out[-1] and text_width(t, size, True) > width:
            out[-1] += sep.strip()
            out.append(n)
        else:
            out[-1] = t
    return out


def _storeys(ctx, stacks) -> list[tuple[str, float, float]]:
    zs = sorted({round(p[k], 2) for s in stacks for p in s["parts"] for k in ("z0", "z1")})
    lv = [(n, z) for n, z in ctx.levels if any(abs(z - q) < 0.05 for q in zs)]
    for z in (zs[0], zs[-1]):
        if all(abs(z - q) > 0.05 for _, q in lv):
            lv.append(("FOOT" if z == zs[0] else "TOP", z))
    lv.sort(key=lambda t: t[1])
    return [(f"{a[0]} - {b[0]}", a[1], b[1]) for a, b in zip(lv, lv[1:])]


def column_schedule(ctx, ds, stacks) -> list[Rec]:
    """Matrix: one column per stack of concrete columns, one row per storey (top storey first). Tall buildings: smaller sections, then the
    storeys in parts, each no higher than a sheet."""
    types = {t["name"]: t for t in ctx.types.get("columns", [])}
    if not types or not stacks:
        return []
    st = _storeys(ctx, stacks)[::-1]
    high = lambda recs: max(r.size()[1] for r in recs) > AH                                     # noqa: E731
    for size in (44, 34):
        out = _column_matrices(ctx, types, stacks, [st], size)
        if not high(out):
            return out
    for n in range(2, len(st) + 1):
        k = math.ceil(len(st) / n)
        out = _column_matrices(ctx, types, stacks, [st[i:i + k] for i in range(0, len(st), k)], 44)
        if not high(out):
            break
    return out


def _column_matrices(ctx, types, stacks, parts, size) -> list[Rec]:
    figs, s = _section_cells(list(types.values()), column_section, size, size)
    out = []
    per = max(1, min(int((AW - 26) // 46), 8))
    for k, st in ((k, st) for k in range(0, len(stacks), per) for st in parts):
        part = stacks[k:k + per]
        rows = [(["COLUMN LINE"], [q["name"] for q in part]),
                (["GRID"], [_wrap(sorted((_grid_name(ctx, *p) for p in q["at"]), key=natural), 40) for q in part])]
        for name, z0, z1 in st:
            cells = []
            for q in part:
                here = [p for p in q["parts"] if p["z0"] < z1 - 0.05 and p["z1"] > z0 + 0.05]
                marks = list(OrderedDict((p["m"].label, p["m"]) for p in here).values())
                c = []
                for m in marks:
                    t = types.get(m.mark) if not m.ng else None
                    if t:
                        c += [figs[m.mark], f"{m.mark}  {t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}", t["rebar"]["bars"], tie_text(t["rebar"])]
                        if t["rebar"].get("hoop"):
                            c.append("FULL HEIGHT" if t["rebar"]["hoop"]["full"] else f"l0 = {t['rebar']['hoop']['zone'] * 1000:.0f}")
                        if (t.get("ductile") or {}).get("status") == "fail":
                            c += _quake_cell(t)
                    else:
                        c += [f"{m.label}", size_text(m.sec)]
                cells.append(c or ["-"])
            rows.append(([name, f"{z0:+.2f}", f"{z1:+.2f}"], cells))
        if st is parts[-1]:
            rows.append((["FOOTING"], [(q["footing"] or {}).get("name", "-") for q in part]))
        rows.append((["COLUMNS"], [str(len(q["at"])) for q in part]))
        out.append(matrix("COLUMN SCHEDULE  ตารางเหล็กเสา" + (" (CONT.)" if out else "") + f"   SECTIONS 1:{s}", rows, len(part), min_w=46.0))
    return out


# ------------------------------------------------------------------------------------------------------- column elevations
def joint_run(z0: float, z1: float, s: float) -> list[float]:
    """Levels of the hoops inside a joint from z0 to z1, at most ``s`` apart."""
    n = max(math.ceil((z1 - z0) / s - 1e-6), 1)
    return [z0 + (z1 - z0) * k / n for k in range(1, n)]


def column_view(ctx, ds, q: dict):
    """Elevation of one stack of columns seen along Y: bars, ties, laps and levels."""
    o = _opts(ds)
    fy = GRADES[o["main_grade"]]
    types = {t["name"]: t for t in ctx.types.get("columns", [])}
    X = np.array([1.0, 0.0, 0.0])

    def build(scale):
        k = 1000.0 / scale
        names = _wrap(sorted((_grid_name(ctx, *p) for p in q["at"]), key=natural), 60, 6.5)
        R = Rec(f"COLUMN {q['name']}", f"{names[0]}{' ...' if len(names) > 1 else ''}   SCALE 1:{scale:g}")
        parts, z00 = q["parts"], q["parts"][0]["z0"]
        Z = lambda z: (z - z00) * k                                                      # noqa: E731
        half = max(_along(p["m"], X) for p in parts) * k / 2
        ft = q["footing"]
        side = max(half + 9, 14.0)
        if ft:
            b, t = ft["B"] * k / 2, ft["t"] * k
            side = max(side, min(b, half + 14) + 3)
            bb = min(b, half + 14)
            R.poly([(-bb, 0), (-bb, -t), (bb, -t), (bb, 0)], w=0.35, closed=b <= bb + 1e-6, fill="#f4f5f6")
            if b > bb:
                R.line(-bb, 0, bb, 0, w=0.35)
                _vbreak(R, -bb, -t, 0)
                _vbreak(R, bb, -t, 0)
            R.text(0, -t - 2.8, ft["name"], 6.2, bold=True, color=RED if ft["status"] != "ok" else INK)
        xr, xl = side + 3, -side - 4
        zs = [z00]
        for i, p in enumerate(parts):
            m, w = p["m"], _along(p["m"], X) * k / 2
            t = types.get(m.mark) if not m.ng else None
            z0, z1 = p["z0"], p["z1"]
            foot = z0 if i else z00
            R.rect(-w, Z(foot), w, Z(z1), w=0.3, color=RED if m.ng else INK, fill=NG_FILL if m.ng else "#ffffff")
            if p["beam"]:
                for s in (-1, 1):
                    R.poly([(s * w, Z(z1)), (s * (w + 7), Z(z1)), (s * (w + 7), Z(z1) - p["beam"] * k), (s * w, Z(z1) - p["beam"] * k)], w=0.25, fill="#f4f5f6")
                    R.line(s * (w + 7), Z(z1) + 0.6, s * (w + 7), Z(z1) - p["beam"] * k - 0.6, w=0.5, color="#ffffff")
                    _vbreak(R, s * (w + 7), Z(z1) - p["beam"] * k, Z(z1))
            zs.append(z1)
            clear = (z1 - p["beam"], foot)
            Hn = clear[0] - clear[1]
            if t:
                rb = t["rebar"]
                sk = {round(pt[0 if abs(m.ey[0]) > 0.7 else 1], 3) for pt in rb["sketch"]}
                n = max(count(max(Hn, 0.0), rb["tie_s"]), 0)
                bot = foot - (ft["t"] - ft["cover"] / 100 - 0.05 if ft and not i else 0.0)
                top = z1 - (t["cover"] if i == len(parts) - 1 else 0.0)
                n_bar, bar = split_set(rb["bars"])
                L = lengths(bar, t["fc"], fy)
                lap = L["lap"] / 1000
                mid = (clear[0] + clear[1]) / 2
                spliced = Hn >= lap + 0.4
                tail = min(L["tail90"] / 1000 * k, 7.0 if ft is None else ft["B"] * k / 2)
                for x in sorted(sk):
                    xp, s = x * k, 1 if x > 0 else -1
                    off = -s * max(0.5, L["db"] / 1000 * k)
                    lo, hi = Z(bot), Z(top)
                    if spliced:
                        a, b = Z(mid - lap / 2), Z(mid + lap / 2)
                        R.line(xp, lo, xp, b, w=0.35, color=BAR)
                        R.line(xp + off, a, xp + off, hi if i < len(parts) - 1 else hi - 1, w=0.35, color=BAR)
                        if i < len(parts) - 1:                         # back to the line of the next storey
                            pass
                    else:
                        R.line(xp, lo, xp, hi, w=0.35, color=BAR)
                    if not i and ft and abs(x) == max(abs(v) for v in sk):
                        R.line(xp, lo, xp + s * tail, lo, w=0.35, color=BAR)
                    if i == len(parts) - 1 and abs(x) == max(abs(v) for v in sk):
                        xe = xp + off if spliced else xp
                        R.poly([(xe, hi - 1), (xe, hi), (xe - s * min(tail, abs(xe)), hi)], w=0.35, color=BAR, closed=False)
                step = (Hn - 0.1) / max(n - 1, 1)
                wt = w - (t["cover"]) * k
                hoop = rb.get("hoop")
                if hoop and Hn > 0:                                    # designed for earthquakes: close at the ends and through the joint
                    at = hoop_run(clear[1], clear[0], clear[1], clear[0], rb, (mid - lap / 2, mid + lap / 2) if spliced else None)
                    n = len(at)
                    for z in at + joint_run(clear[0], z1, hoop["s"]):
                        R.line(-wt, Z(z), wt, Z(z), w=0.12, color=TIE)
                    if not hoop["full"] and 2 * hoop["zone"] < Hn:
                        for a, b in ((clear[1], clear[1] + hoop["zone"]), (clear[0] - hoop["zone"], clear[0])):
                            R.dim(w + 3.6, Z(a), w + 3.6, Z(b), f"l0 {hoop['zone'] * 1000:.0f}", 5.2, color=TIE)
                for j in range(0 if hoop else n):
                    y = Z(foot + 0.05 + j * step)
                    R.line(-wt, y, wt, y, w=0.12, color=TIE)
                if p["beam"] and not hoop:                             # in the joint, same spacing (practice)
                    for j in range(1, max(int(p["beam"] / rb["tie_s"]), 0) + 1):
                        y = Z(clear[0] - 0.05 + j * min(rb["tie_s"], p["beam"] / 2))
                        if y < Z(z1) - 1:
                            R.line(-wt, y, wt, y, w=0.12, color=TIE)
                ym = Z(mid)
                R.text(xr, ym + 2.4, f"{m.mark}  {t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}", 6, "start", True)
                R.text(xr, ym - 0.2, rb["bars"], 6, "start", color=BAR)
                R.text(xr, ym - 2.8, f"{n}-{tie_text(rb)}", 6, "start", color=TIE)
                if hoop:
                    jn = len(joint_run(clear[0], z1, hoop["s"])) if p["beam"] else 0
                    R.text(xr, ym - 5.4, ("FULL HEIGHT" if hoop["full"] else "l0 / ELSEWHERE") + (f", + {jn} IN JOINT" if jn else ""), 5.2, "start", color=TIE)
                if (t.get("ductile") or {}).get("status") == "fail":
                    R.text(xr, ym + 5.0, f"SEISMIC N.G. {t['ductile']['util']:.2f}", 5.6, "start", True, color=RED)
                if spliced:
                    a, b = Z(mid - lap / 2), Z(mid + lap / 2)
                    R.dim(-w - 3.2, a, -w - 3.2, b, f"Ls {L['lap']}", 5.6)
            else:
                R.text(xr, Z((z0 + z1) / 2), m.label, 6, "start", True, color=RED)
            if p["beam"]:
                R.dim(xl, Z(clear[1]), xl, Z(clear[0]), f"{Hn * 1000:.0f}")
                R.dim(xl, Z(clear[0]), xl, Z(z1), f"{p['beam'] * 1000:.0f}", 5.2)
            else:
                R.dim(xl, Z(clear[1]), xl, Z(clear[0]), f"{Hn * 1000:.0f}")
        for z in zs:
            name = next((n for n, v in ctx.levels if abs(v - z) < 0.03), "")
            _level(R, xr, Z(z), f"{name}  EL {z:+.3f}".strip())
        return R
    return build


# ------------------------------------------------------------------------------------------------------------ beam lines
def _bounds_m(ln):
    a = min([ln.lo] + [s["pos"] - s["w"] / 2 for s in ln.supports])
    b = max([ln.hi] + [s["pos"] + s["w"] / 2 for s in ln.supports])
    return a, b


def line_place(ctx, ln) -> tuple[str, str]:
    """(level, grid line) of a beam line in words."""
    lv = min(ctx.levels, key=lambda t: abs(t[1] - ln.z), default=("", 0.0))
    level = lv[0] if abs(lv[1] - ln.z) < 0.05 else f"EL {ln.z:+.2f}"
    if ln.axis is None:
        return level, f"FROM ({ln.members[0].a[0]:.1f}, {ln.members[0].a[1]:.1f})"
    grid = ctx.gy if ln.axis == 0 else ctx.gx
    return level, next((f"GRID {n}" for n, p in grid if abs(p - ln.offset) < 0.03), f"{'yx'[ln.axis]} = {ln.offset:.2f} m")


def group_lines(ctx, lines) -> list[dict]:
    """Equal beam lines share one drawing: [{"name", "line": the first one, "lines": all of them, "where": [text], "need"}]."""
    out: OrderedDict = OrderedDict()
    for ln in lines:
        level, where = line_place(ctx, ln)
        key = (ln.axis, tuple(round(v, 2) for v in _bounds_m(ln)), tuple((round(s["pos"], 2), round(s["w"], 3), s["name"], bool(s["col"]), s.get("above"), s.get("below")) for s in ln.supports),
               tuple((round(p["a"], 2), round(p["b"], 2), p["m"].label, p["m"].depth) for s in ln.spans for p in s["parts"]),
               tuple((round(c["pos"], 2), c["name"]) for c in ln.crossing), tuple((e or {}).get("status") for e in ln.ends))
        it = out.setdefault(key, {"line": ln, "lines": [], "where": OrderedDict(), "need": [{}, {}]})
        it["lines"].append(ln)
        it["where"].setdefault(level, []).append(where)
        for k, e in enumerate(ln.ends):
            for f, v in ((e or {}).get("need") or {}).items():
                it["need"][k][f] = max(it["need"][k].get(f, 0.0), v)
    res = []
    for k, it in enumerate(sorted(out.values(), key=lambda i: (i["line"].z, i["line"].axis if i["line"].axis is not None else 2, i["line"].p0[1], i["line"].p0[0]))):
        txt = []
        for lv, ws in it["where"].items():
            g = [w[5:] for w in ws if w.startswith("GRID ")]
            rest = [w for w in ws if not w.startswith("GRID ")]
            txt.append((("GRIDS " if len(g) > 1 else "GRID ") + ", ".join(g) if g else "") + (", " if g and rest else "") + ", ".join(rest) + f" AT {lv}")
        res.append({**it, "name": f"BL-{k + 1}", "where": txt})
    return res


def beam_line_view(ctx, ds, g: dict):
    """Long section of a beam line at true scale: bars, hooks, stirrups, supports and clear spans."""
    ln = g["line"]
    types = {t["name"]: t for t in ctx.types.get("beams", [])}

    def build(scale):
        k = 1000.0 / scale
        wh = g["where"][:4] + (["..."] if len(g["where"]) > 4 else [])
        R = Rec(f"BEAM LINE {g['name']}: " + "; ".join(wh), f"SCALE 1:{scale:g}")
        dmax = max(m.depth for m in ln.members) * k
        X = lambda s: s * k                                                               # noqa: E731
        z0, z1 = _bounds_m(ln)
        for s in ln.supports:                                                              # columns and support beams
            a, b = X(s["pos"] - s["w"] / 2), X(s["pos"] + s["w"] / 2)
            if s["col"] is not None:
                color = INK if s["col"].rc else ctx.colors.get(s["col"].sid, INK)
                for on, y, yb in ((s["above"], 0, 6.0), (s["below"], -dmax, -dmax - 6.0)):
                    if on:
                        R.line(a, y, a, yb, w=0.25, color=color)
                        R.line(b, y, b, yb, w=0.25, color=color)
                        _break(R, a, b, yb)
            else:
                R.rect(a, -s["beam"].depth * k, b, 0, w=0.2, color=GREY, dash=(1.2, 0.7))
        bots = []
        for sp in ln.spans:
            for j, p in enumerate(sp["parts"]):
                m, x0, x1, y = p["m"], X(p["a"]), X(p["b"]), -p["m"].depth * k
                R.rect(x0, y, x1, 0, w=0, fill=NG_FILL if m.ng else "#ffffff")
                for yy in (0, y):
                    R.line(x0, yy, x1, yy, w=0.3, color=RED if m.ng else INK)
                if j and abs(sp["parts"][j - 1]["m"].depth - m.depth) > 1e-6:          # step in the depth
                    R.line(x0, y, x0, -sp["parts"][j - 1]["m"].depth * k, w=0.3)
        for v, on in ((ln.lo, ln.free[0]), (ln.hi, ln.free[1])):
            if on:
                R.line(X(v), 0, X(v), -next(m.depth for m in ln.members if min(abs(m.a @ ln.d - v), abs(m.b @ ln.d - v)) < 0.02) * k, w=0.3)
        for s in ln.supports:                                                              # beam through the support
            here = [m for m in ln.members if s["node"] in (m.i, m.j)]
            d = max(m.depth for m in here) * k
            a, b = X(s["pos"] - s["w"] / 2), X(s["pos"] + s["w"] / 2)
            if s["col"] is not None:
                R.rect(a, -d, b, 0, w=0.0, fill="#f4f5f6")
                for x, end in ((a, s is ln.supports[0] and not ln.free[0]), (b, s is ln.supports[-1] and not ln.free[1])):
                    if end:
                        R.line(x, 0, x, -d, w=0.3)
                if not s["above"]:
                    R.line(a, 0, b, 0, w=0.3)
                if not s["below"]:
                    R.line(a, -d, b, -d, w=0.3)
        for c in ln.crossing:
            w = c["w"] * k / 2
            R.rect(X(c["pos"]) - w, -c["beam"].depth * k, X(c["pos"]) + w, 0, w=0.15, color=GREY, dash=(1.0, 0.7))
        # bars
        for i, sp in enumerate(ln.spans):
            for j, p in enumerate(sp["parts"]):
                m = p["m"]
                t = types.get(m.mark) if not m.ng else None
                xm, room = X((p["a"] + p["b"]) / 2), X(p["b"] - p["a"])
                y = -m.depth * k
                if t is None:
                    R.text(xm, y / 2 - 0.8, m.label, 6, bold=True, color=RED)
                    bots.append(y - 3.2)
                    R.text(xm, y - 3.2, f"{m.mark}  {size_text(m.sec)}", 6, bold=True, color=RED)
                    continue
                rb = t["rebar"]
                ds_ = BARS[rb["tie_bar"]][0] / 100
                for f, sgn in (("top", 1), ("bottom", -1)):
                    pts = [q for q in rb["sketch"] if q[1] * sgn > 0 and abs(q[1]) > m.depth / 2 - t["cover"] - ds_ - 0.09]
                    for z in sorted({round(q[1], 4) for q in pts}):
                        if abs(z) < 0.02:
                            continue
                        zz = (z - m.depth / 2) * k
                        xa, xb = X(p["a"]), X(p["b"])
                        first, last = i == 0 and j == 0, i == len(ln.spans) - 1 and j == len(sp["parts"]) - 1
                        if not first:
                            xa = X(sp["ca"]) if j == 0 else xa
                        if not last:
                            xb = X(sp["cb"]) if j == len(sp["parts"]) - 1 else xb
                        name = split_set(rb[f])[1]
                        tail = lengths(name, t["fc"], GRADES[_opts(ds)["main_grade"]])["tail90"] / 1000 * k
                        tail = min(tail, m.depth * k - 1.2)
                        inset = (t["cover"] + ds_) * k
                        path = [(xa, zz), (xb, zz)]
                        if first:
                            e = (X(ln.supports[0]["pos"] - ln.supports[0]["w"] / 2) + inset) if not ln.free[0] and ln.supports else X(ln.lo) + t["cover"] * k
                            path = [(e, zz - sgn * tail), (e, zz)] + path[1:]
                        if last:
                            e = (X(ln.supports[-1]["pos"] + ln.supports[-1]["w"] / 2) - inset) if not ln.free[1] and ln.supports else X(ln.hi) - t["cover"] * k
                            path = path[:-1] + [(e, zz), (e, zz - sgn * tail)]
                        R.poly(path, w=0.35, color=BAR, closed=False)
                if rb.get("side"):
                    for z in sorted({round(q[1], 4) for q in rb["sketch"] if abs(q[1]) < m.depth / 2 - t["cover"] - ds_ - 0.09 or abs(q[1]) < 0.02}):
                        zz = (z - m.depth / 2) * k
                        R.line(X(p["a"]) if j or i else X(p["a"]) - 0.1 * k, zz, X(p["b"]), zz, w=0.2, color=BAR, dash=(1.6, 0.6))
                hoop = rb.get("hoop")
                at = hoop_run(p["a"], p["b"], sp["a"], sp["b"], rb) if hoop else []
                for x in at:
                    R.line(X(x), -t["cover"] * k, X(x), y + t["cover"] * k, w=0.09, color=TIE)
                if hoop and 2 * hoop["zone"] < sp["b"] - sp["a"]:
                    for on, a, b in ((j == 0, sp["a"], sp["a"] + hoop["zone"]), (j == len(sp["parts"]) - 1, sp["b"] - hoop["zone"], sp["b"])):
                        if on:
                            R.dim(X(a), 4.6, X(b), 4.6, f"2h = {hoop['zone'] * 1000:.0f}", 5.2, color=TIE)
                n = len(at) if hoop else count(p["b"] - p["a"], rb["tie_s"])
                a0 = p["a"] + (FIRST_STIRRUP / 1000 if j == 0 else rb["tie_s"] / 2)
                b0 = p["b"] - (FIRST_STIRRUP / 1000 if j == len(sp["parts"]) - 1 else rb["tie_s"] / 2)
                for q in range(0 if hoop else n):
                    x = X(a0 + (b0 - a0) * q / max(n - 1, 1))
                    R.line(x, -t["cover"] * k, x, y + t["cover"] * k, w=0.09, color=TIE)
                # texts of the span
                def fit(s, size=5.9, bold=False):
                    return max(3.8, min(size, size * (room - 1.0) / max(text_width(s, size, bold), 1e-6)))
                f = lambda v: str(rb[v]).replace(" (constructive)", "").replace(" (2 layers)", " 2 LAYERS")    # noqa: E731
                s1 = f"{m.mark}  {t['b'] * 1000:.0f} × {t['h'] * 1000:.0f}"
                R.text(xm, 1.2, f"TOP {f('top')}", fit(f"TOP {f('top')}"), color=BAR)
                bars = [f"BOTTOM {f('bottom')}"] + ([f"SIDE {rb['side'].split(' ')[0]} E.F."] if rb.get("side") else [])
                if len(bars) > 1 and text_width(",  ".join(bars), 5.9) < room - 1:
                    bars = [",  ".join(bars)]
                s3 = f"{n}-{tie_text(rb)}" + (f", {int(rb['legs'])} LEGS" if int(rb.get("legs", 2)) > 2 else "") + (" CLOSED" if rb.get("torsion") else "")
                R.text(xm, y - 3.0, s1, fit(s1, 6.2, True), bold=True)
                yt = y - 3.0
                bad = [(f"SEISMIC N.G. {t['ductile']['util']:.2f}", RED)] if (t.get("ductile") or {}).get("status") == "fail" else []
                for t_, c_ in [(b_, BAR) for b_ in bars] + [(s3, TIE)] + bad:
                    yt -= 2.6
                    R.text(xm, yt, t_, fit(t_), color=c_)
                bots.append(yt - 1.2)
        # hooks at the ends: needed / available
        for side, e in enumerate(ln.ends):
            if not e or not e["status"]:
                continue
            x = X(e["support"]["pos"]) + (-1 if side == 0 else 1) * (e["support"]["w"] * k / 2 + 1.2)
            need = g["need"][side]
            bad = e["status"] == "short"
            R.text(x, -dmax / 2 + 0.6, "Ldh (mm)", 4.8, "end" if side == 0 else "start", color=RED if bad else INK)
            R.text(x, -dmax / 2 - 1.8, f"{up(max(need.values()))} / {e['avail']:.0f}" if e["rc_support"] else "NOT DESIGNED", 5.4, "end" if side == 0 else "start", True, color=RED if bad else INK)
        # grid bubbles; dimensions: clear spans, supports and stretches with other bars, then centre to centre
        low = min(bots + [-dmax - 7.0]) - 3.0
        if ln.axis is not None:
            for n, v in (ctx.gx if ln.axis == 0 else ctx.gy):
                if z0 - 0.3 <= v <= z1 + 0.3:
                    R.line(X(v), 7.2, X(v), low - 6.0, w=0.09, color=GREY, dash=(4, 0.8, 0.6, 0.8))
                    R.circle(X(v), low - 8.8, 2.7, w=0.22)
                    R.text(X(v), low - 9.8, n, 6.4, bold=True)
        free = {round(v, 4) for v, on in ((ln.lo, ln.free[0]), (ln.hi, ln.free[1])) if on}
        edges = {round(v, 4) for s in ln.supports for v in (s["pos"] - s["w"] / 2, s["pos"] + s["w"] / 2)} | free
        edges = sorted(edges | {round(p["b"], 4) for sp in ln.spans for p in sp["parts"][:-1]})
        cc = sorted({round(s["pos"], 4) for s in ln.supports} | free)
        for y, vs in ((low, edges), (low - 4.6, cc)):
            for a, b in zip(vs, vs[1:]):
                R.dim(X(a), y, X(b), y, f"{(b - a) * 1000:.0f}", 5.6)
        return R
    return build


# ----------------------------------------------------------------------------------------------------------------- sheets
def _sheets(items, th, en, key, area=AREA) -> list[Sheet]:
    pages = pack(items, area)
    many = len(pages) > 1
    return [Sheet(th + (f" {k + 1}" if many else ""), en + (f" {k + 1}" if many else ""), p, key) for k, p in enumerate(pages)]


def _fill_rows(items, width=AW, gap=9.0) -> list:
    """Order that fills the rows of ``pack``: after the first view of a row come later ones that still fit beside it."""
    rest, out = list(items), []
    while rest:
        used = 0.0
        for it in list(rest):
            w = it.size()[0]
            if not used or used + gap + w <= width:
                used += w + (gap if used else 0.0)
                out.append(it)
                rest.remove(it)
    return out


def column_sheets(ctx, ds, stacks) -> list[Sheet]:
    """Column schedule with the column elevations."""
    tabs = column_schedule(ctx, ds, stacks)
    if not tabs:
        return []
    views = [column_view(ctx, ds, q) for q in stacks if any(not p["m"].ng for p in q["parts"])]
    s = max((fit_scale(v, AW / 3, AH, largest=40)[1] for v in views), default=50)
    return _sheets(tabs + [v(s) for v in views], "ตารางเหล็กและรูปด้านเสา", "COLUMN SCHEDULE AND ELEVATIONS", "columns")


def beam_sheets(ctx, ds, lines) -> list[Sheet]:
    """Beam schedule, then the long section of every beam line."""
    gs = [g for g in group_lines(ctx, lines) if any(not m.ng for m in g["line"].members)]
    if not gs:
        return []
    builds = [beam_line_view(ctx, ds, g) for g in gs]
    s = max(fit_scale(b, AW, AH)[1] for b in builds)
    n = Rec()
    quake = any(t["rebar"].get("hoop") for t in ctx.types.get("beams", []))
    n.text(0, 0, "Ldh a / b:  a = hook length needed at the face of the support for the bars at this end, b = room in the support (column or beam depth - cover - tie" + (" - column bar" if quake else "") + "). Red: a > b.", 5.8, "start")
    n.text(0, -2.8, ("Hoops a / b: a = spacing within 2h of the supports, b = elsewhere; first hoop at most 50 mm from the face." if quake else "Stirrup numbers are per clear span, first stirrup 50 mm from the face (practice).") +
           " Bars run through the supports; where the bars change, each runs Ld past the face of the support or the point of change.  Laps and hooks: {@standard}.", 5.8, "start")
    recs = beam_schedule(ctx, ds)
    recs[-1] = Cell([recs[-1], n], down=True, gap=3.0)
    return _sheets(recs + _fill_rows([b(s) for b in builds]), "ตารางเหล็กและรูปด้านคาน", "BEAM SCHEDULE AND ELEVATIONS", "beams")


__all__ = ["standard_sheet", "beam_schedule", "column_schedule", "column_view", "group_lines", "beam_line_view", "column_sheets", "beam_sheets",
           "beam_lines", "column_stacks"]
