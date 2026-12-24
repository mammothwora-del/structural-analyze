"""Paper side of the structural drawings: recorded primitives in millimetres, tables, sheet packing and the title block.

Everything on a sheet is a ``Rec``: a list of primitives in paper millimetres (y up) that knows its own extent, texts
included. Views are built once per trial scale, placed by ``pack`` and replayed on the PDF canvas by ``Sheet.draw``.
"""
from __future__ import annotations

import math
import re

from reportlab.graphics import renderPDF
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph

MM = 72 / 25.4
W, H = 420.0, 297.0                 # A3 landscape
EDGE = 10.0                         # border to paper edge
TB_H = 32.0                         # title block strip along the bottom
AREA = (EDGE + 4, EDGE + TB_H + 3, W - EDGE - 4, H - EDGE - 4)      # x0, y0, x1, y1 for views
F, FB = "Sarabun", "Sarabun-Bold"
INK, GREY, LIGHT, RED, BLUE = "#111111", "#6b7280", "#b6bcc6", "#c0142b", "#1f4e9e"
SCALES = (5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 1000, 1500, 2000)


def text_width(s: str, size: float, bold=False) -> float:
    return pdfmetrics.stringWidth(s, FB if bold else F, size) / MM


def _clean(s) -> str:
    """Characters the bundled font does not have are spelled out."""
    cmap = pdfmetrics.getFont(F).face.charToGlyph
    alt = {"≥": ">=", "≤": "<=", "→": "->", "φ": "phi ", "−": "-", "√": "sqrt"}
    return "".join(ch if ord(ch) in cmap else alt.get(ch, "?") for ch in str(s))


def wrap_text(s: str, width: float, size=6.2) -> list[str]:
    """Lines of at most ``width`` mm, broken at spaces."""
    out, line = [], ""
    for w in str(s).split(" "):
        if line and text_width(f"{line} {w}", size) > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    return out + [line]


class Rec:
    def __init__(self, title="", sub="", ng=False):
        self.title, self.sub, self.ng = title, sub, ng
        self.ops: list[tuple] = []

    # ---- primitives, paper mm; line weights in mm, text sizes in points
    def line(self, x1, y1, x2, y2, w=0.18, color=INK, dash=None):
        self.ops.append(("line", x1, y1, x2, y2, w, color, dash))

    def poly(self, pts, w=0.18, color=INK, fill=None, closed=True, dash=None):
        self.ops.append(("poly", [(float(a), float(b)) for a, b in pts], w, color, fill, closed, dash))

    def rect(self, x1, y1, x2, y2, **kw):
        self.poly([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], **kw)

    def circle(self, x, y, r, w=0.18, color=INK, fill=None, dash=None):
        self.ops.append(("circle", x, y, r, w, color, fill, dash))

    def text(self, x, y, s, size=6.5, anchor="middle", bold=False, angle=0.0, color=INK):
        if s not in ("", None):
            self.ops.append(("text", x, y, _clean(s), size, anchor, bold, angle, color))

    def para(self, x, top, width, s, size=6.5, bold=False, color=INK, leading=1.45) -> float:
        """Wrapped text from ``top`` down; returns its height."""
        st = ParagraphStyle("p", fontName=FB if bold else F, fontSize=size, leading=size * leading, textColor=HexColor(color),
                            alignment=TA_LEFT, shaping=1, splitLongWords=0)
        p = Paragraph(_clean(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), st)
        h = p.wrap(width * MM, 1e6)[1] / MM
        self.ops.append(("para", x, top - h, width, h, p))
        return h

    def fig(self, F_, scale: float):
        """A reinforcement detail (rebar_draw.Fig) at a true scale, lower left corner at the origin."""
        w, h, k = F_.paper_size(scale)
        self.ops.append(("fig", 0.0, 0.0, w / MM, h / MM, F_.drawing(w, h, pad_pt=4, font=F, font_bold=FB, fixed=k)))

    def dim(self, x1, y1, x2, y2, s, size=6.0, color=BLUE):
        """Dimension line between two paper points with 45-degree ticks, text above (left of a vertical one)."""
        self.line(x1, y1, x2, y2, w=0.13, color=color)
        vert = abs(x2 - x1) < abs(y2 - y1)
        for x, y in ((x1, y1), (x2, y2)):
            self.line(x - 0.8, y - 0.8, x + 0.8, y + 0.8, w=0.25, color=color)
        room = math.hypot(x2 - x1, y2 - y1)
        size = max(4.2, min(size, size * room / max(text_width(s, size) + 0.8, 1e-6)))
        at = (x1 - 0.8, (y1 + y2) / 2, s, size, "middle", False, 90) if vert else ((x1 + x2) / 2, y1 + 0.8, s, size, "middle", False, 0)
        self.rect(*self.text_box(*at), w=0, fill="#ffffff")
        self.text(*at, color=color)

    def leader(self, x1, y1, x2, y2, s, size=5.8, color=INK, shelf=3.0):
        """Arrow at (x1, y1), a line to (x2, y2) and a short shelf that carries the text."""
        right = x2 >= x1
        xe = x2 + (shelf if right else -shelf)
        self.poly([(x1, y1), (x2, y2), (xe, y2)], w=0.13, color=color, closed=False)
        d = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / d, (y2 - y1) / d
        self.poly([(x1, y1), (x1 + 1.5 * ux - 0.4 * uy, y1 + 1.5 * uy + 0.4 * ux), (x1 + 1.5 * ux + 0.4 * uy, y1 + 1.5 * uy - 0.4 * ux)], w=0, fill=color)
        for k, t in enumerate(s if isinstance(s, list) else [s]):
            self.text(xe + (0.8 if right else -0.8), y2 - 0.7 - k * 0.45 * size, t, size, "start" if right else "end", color=color)

    def hatch(self, x1, y1, x2, y2, step, color=GREY, w=0.09):
        """45-degree hatch inside a rectangle."""
        c = x1 - y2 + step / 2
        while c < x2 - y1:
            u1, u2 = max(x1, y1 + c), min(x2, y2 + c)
            if u2 > u1:
                self.line(u1, u1 - c, u2, u2 - c, w=w, color=color)
            c += step

    def put(self, other, dx, dy):
        """Copy the primitives of another record, moved by (dx, dy)."""
        for o in other.ops:
            k = o[0]
            if k == "line":
                self.ops.append((k, o[1] + dx, o[2] + dy, o[3] + dx, o[4] + dy, *o[5:]))
            elif k == "poly":
                self.ops.append((k, [(a + dx, b + dy) for a, b in o[1]], *o[2:]))
            else:
                self.ops.append((k, o[1] + dx, o[2] + dy, *o[3:]))
        return self

    # ---- extent
    @staticmethod
    def text_box(x, y, s, size, anchor, bold, angle):
        w, h = text_width(s, size, bold), 0.36 * size
        x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[anchor]
        c, sn = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        pts = [(x + u * c - v * sn, y + u * sn + v * c) for u in (x0, x0 + w) for v in (-0.25 * h, h)]
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    def bounds(self):
        b = [math.inf, math.inf, -math.inf, -math.inf]

        def add(x0, y0, x1, y1):
            b[0], b[1], b[2], b[3] = min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)
        for o in self.ops:
            k = o[0]
            if k == "line":
                add(min(o[1], o[3]), min(o[2], o[4]), max(o[1], o[3]), max(o[2], o[4]))
            elif k == "poly":
                xs, ys = [p[0] for p in o[1]], [p[1] for p in o[1]]
                add(min(xs), min(ys), max(xs), max(ys))
            elif k == "circle":
                add(o[1] - o[3], o[2] - o[3], o[1] + o[3], o[2] + o[3])
            elif k == "text":
                add(*self.text_box(*o[1:8]))
            elif k in ("para", "fig"):
                add(o[1], o[2], o[1] + o[3], o[2] + o[4])
        return tuple(b) if self.ops else (0.0, 0.0, 0.0, 0.0)

    def size(self):
        x0, y0, x1, y1 = self.bounds()
        tw = max(text_width(self.title, 8, True), text_width(self.sub, 6.5)) if self.title else 0
        return max(x1 - x0, tw), y1 - y0 + (10.0 if self.title else 0.0)

    # ---- output
    def draw(self, c, x, y):
        """Replay with the lower left corner of the extent (view title included) at paper point (x, y)."""
        x0, y0, x1, y1 = self.bounds()
        w, _ = self.size()
        dx = x - x0 + (w - (x1 - x0)) / 2
        dy = y - y0 + (10.0 if self.title else 0.0)
        for o in self.ops:
            k = o[0]
            if k == "line":
                _pen(c, o[5], o[6], o[7])
                c.line((o[1] + dx) * MM, (o[2] + dy) * MM, (o[3] + dx) * MM, (o[4] + dy) * MM)
            elif k == "poly":
                _, pts, lw, color, fill, closed, dash = o
                p = c.beginPath()
                p.moveTo((pts[0][0] + dx) * MM, (pts[0][1] + dy) * MM)
                for a, b in pts[1:]:
                    p.lineTo((a + dx) * MM, (b + dy) * MM)
                if closed:
                    p.close()
                _pen(c, lw, color, dash)
                if fill:
                    c.setFillColor(HexColor(fill))
                c.drawPath(p, stroke=1 if lw else 0, fill=1 if fill else 0)
            elif k == "circle":
                _pen(c, o[4], o[5], o[7])
                if o[6]:
                    c.setFillColor(HexColor(o[6]))
                c.circle((o[1] + dx) * MM, (o[2] + dy) * MM, o[3] * MM, stroke=1, fill=1 if o[6] else 0)
            elif k == "text":
                _text(c, o[1] + dx, o[2] + dy, *o[3:])
            elif k == "para":
                o[5].drawOn(c, (o[1] + dx) * MM, (o[2] + dy) * MM)
            elif k == "fig":
                renderPDF.draw(o[5], c, (o[1] + dx) * MM, (o[2] + dy) * MM)
        if self.title:
            xm = x + w / 2
            color = RED if self.ng else INK
            tw = text_width(self.title, 8, True)
            _text(c, xm, y + 5.2, self.title, 8, "middle", True, 0, color)
            _pen(c, 0.35, color, None)
            c.line((xm - tw / 2) * MM, (y + 4.2) * MM, (xm + tw / 2) * MM, (y + 4.2) * MM)
            _text(c, xm, y + 1.2, self.sub, 6.5, "middle", False, 0, INK)


def _pen(c, w, color, dash):
    c.setLineWidth(max(w, 0.01) * MM)
    c.setStrokeColor(HexColor(color or INK))
    c.setDash([d * MM for d in dash] if dash else [])
    c.setLineJoin(0)


def _text(c, x, y, s, size, anchor, bold, angle, color):
    c.setFont(FB if bold else F, size)
    c.setFillColor(HexColor(color))
    fn = {"start": c.drawString, "middle": c.drawCentredString, "end": c.drawRightString}[anchor]
    if angle:
        c.saveState()
        c.translate(x * MM, y * MM)
        c.rotate(angle)
        fn(0, 0, s, shaping=True)
        c.restoreState()
    else:
        fn(x * MM, y * MM, s, shaping=True)


def table(title: str, cols: list[tuple], rows: list[list], size=6.2, row_h=4.6, red: set | None = None) -> Rec:
    """Schedule: ``cols`` = [(header, smallest width mm)], cells are strings or lists of strings (several lines)."""
    R = Rec()
    lines = [[c if isinstance(c, list) else [c] for c in r] for r in rows]
    widths = []
    for k, (h, w0) in enumerate(cols):
        need = [text_width(_clean(h), size, True)] + [text_width(_clean(s), size) for r in lines for s in r[k]]
        widths.append(max(w0, max(need) + 2.6))
    total = sum(widths)
    y = 0.0
    if title:
        R.text(0, 1.6, title, 7.6, "start", True)
    top = y
    R.rect(0, y - row_h - 0.6, total, y, w=0.13, fill="#e8ecf2")
    x = 0.0
    for (h, _), w in zip(cols, widths):
        R.text(x + 1.3, y - row_h + 1.0, h, size, "start", True)
        x += w
    y -= row_h + 0.6
    for i, r in enumerate(lines):
        n = max(len(c) for c in r)
        h = n * (row_h - 1.0) + 1.0
        color = RED if red and i in red else INK
        x = 0.0
        for c, w in zip(r, widths):
            for j, s in enumerate(c):
                R.text(x + 1.3, y - (j + 1) * (row_h - 1.0) + 0.4, s, size, "start", color=color)
            x += w
        y -= h
        R.line(0, y, total, y, w=0.1, color=GREY)
    x = 0.0
    for w in widths[:-1]:
        x += w
        R.line(x, top, x, y, w=0.1, color=GREY)
    R.rect(0, y, total, top, w=0.3)
    return R


def matrix(title: str, rows: list[tuple], ncols: int, size=6.2, line_h=3.3, label_w=0.0, min_w=30.0) -> Rec:
    """Schedule with one column per part: ``rows`` = [(label, [cell, ...])]; a cell is a string, a list of strings, a Rec or a
    list that mixes them (from the top down). ``ncols`` columns, all as wide as the widest needs."""
    rows = [(lab if isinstance(lab, list) else [lab], [c if isinstance(c, list) else [c] for c in cells]) for lab, cells in rows]

    def dims(c):
        w = h = 0.0
        for it in c:
            a, b = it.size() if isinstance(it, Rec) else (text_width(_clean(it), size, True), line_h)
            w, h = max(w, a), h + b + (1.5 if isinstance(it, Rec) else 0.0)
        return w, h
    lw = max([label_w] + [text_width(_clean(s), size, True) + 3 for lab, _ in rows for s in lab])
    cw = max([min_w] + [dims(c)[0] + 4 for _, cells in rows for c in cells])
    R, y = Rec(), 0.0
    if title:
        R.text(0, 1.6, title, 7.6, "start", True)
    total = lw + cw * ncols
    for i, (lab, cells) in enumerate(rows):
        h = max([dims(c)[1] for c in cells] + [len(lab) * line_h]) + 1.8
        R.rect(0, y - h, lw if i else total, y, w=0, fill="#e8ecf2")
        for k, s in enumerate(lab):
            R.text(1.3, y - h / 2 + (len(lab) / 2 - k - 0.5) * line_h - 0.8, s, size, "start", True)
        for j, c in enumerate(cells):
            xm, t = lw + cw * (j + 0.5), y - (h - dims(c)[1]) / 2
            for it in c:
                if isinstance(it, Rec):
                    a, b = it.size()
                    x0, y0, _, _ = it.bounds()
                    R.put(it, xm - a / 2 - x0, t - b - 0.75 - y0)
                    t -= b + 1.5
                else:
                    R.text(xm, t - line_h + 0.9, it, size, "middle", i == 0, color=RED if "N.G." in it or "NOT " in it else INK)
                    t -= line_h
        y -= h
        R.line(0, y, total, y, w=0.13)
    for x in [lw + cw * j for j in range(ncols)]:
        R.line(x, 0, x, y, w=0.13)
    R.rect(0, y, total, 0, w=0.35)
    return R


def panel(rec, title: str, w: float, h: float, th: str = "") -> Rec:
    """A framed cell with a heading strip and the drawing (or a list of (rec, x, y) from the top left) in it."""
    R = Rec()
    R.rect(0, 0, w, h, w=0.3)
    R.line(0, h - 6, w, h - 6, w=0.15)
    R.text(2, h - 4.4, title, 7.2, "start", True)
    if th:
        R.text(2 + text_width(title, 7.2, True) + 3, h - 4.4, th, 6.4, "start", color="#444444")
    if isinstance(rec, list):
        for r, x, y in rec:
            _, _, _, y1 = r.bounds()
            R.put(r, x - r.bounds()[0], h - 6 - y - y1)
    else:
        x0, y0, x1, y1 = rec.bounds()
        R.put(rec, (w - (x1 - x0)) / 2 - x0, (h - 6 - (y1 - y0)) / 2 - y0)
    return R


class Cell:
    """Views that stay together on a sheet, side by side or (``down``) one below the other."""
    title = ""

    def __init__(self, recs: list, down=False, gap=7.0):
        self.recs, self.down, self.gap = recs, down, gap

    def size(self):
        s = [r.size() for r in self.recs]
        g = self.gap * (len(s) - 1)
        return (max(a for a, _ in s), sum(b for _, b in s) + g) if self.down else (sum(a for a, _ in s) + g, max(b for _, b in s))

    def draw(self, c, x, y):
        w, h = self.size()
        top = y + h
        for r in self.recs:
            a, b = r.size()
            if self.down:
                r.draw(c, x + (w - a) / 2, top - b)
                top -= b + self.gap
            else:
                r.draw(c, x, y)
                x += a + self.gap


def split_rows(rows: list, n: int) -> list[list]:
    return [rows[k:k + n] for k in range(0, len(rows), n)] or [[]]


def pack(items: list[Rec], area=AREA, gap=(9.0, 8.0)) -> list[list[tuple]]:
    """Rows from the top left, as text is set; a new sheet when the next row does not fit. -> [[(rec, x, y)], ...]"""
    x0, y0, x1, y1 = area
    pages, rows, row, used = [], [], [], 0.0

    def flush_rows():
        nonlocal rows
        if not rows:
            return
        placed, y = [], y1
        free = (y1 - y0) - sum(r[1] for r in rows) - gap[1] * (len(rows) - 1)
        extra = min(free / len(rows), 10.0) if len(rows) > 1 else 0.0
        for rr, h in rows:
            xx = x0
            spare = (x1 - x0) - sum(r.size()[0] for r in rr) - gap[0] * (len(rr) - 1)
            s = min(spare / max(len(rr), 1), 45.0)
            for r in rr:
                w, hh = r.size()
                placed.append((r, xx + s / 2, y - h if r.title else y - hh))
                xx += w + gap[0] + s
            y -= h + gap[1] + extra
        pages.append(placed)
        rows = []

    def flush_row():
        nonlocal row, used
        if not row:
            return
        h = max(r.size()[1] for r in row)
        if rows and sum(r[1] for r in rows) + gap[1] * len(rows) + h > y1 - y0 + 1e-6:
            flush_rows()
        rows.append((row, h))
        row, used = [], 0.0
    for it in items:
        w, _ = it.size()
        if row and used + gap[0] + w > x1 - x0 + 1e-6:
            flush_row()
        row.append(it)
        used += w + (gap[0] if len(row) > 1 else 0.0)
    flush_row()
    flush_rows()
    return pages


def fit_scale(build, w, h, largest=50):
    """First scale of the standard list, from 1:``largest`` on, at which ``build(scale)`` fits w x h -> (rec, scale)."""
    for s in SCALES[SCALES.index(largest):]:
        r = build(s)
        a, b = r.size()
        if a <= w and b <= h:
            return r, s
    return r, s


class Sheet:
    def __init__(self, title: str, title_en: str, placed: list[tuple], key: str = ""):
        self.title, self.title_en, self.placed, self.key = title, title_en, placed, key
        self.no = ""

    def recs(self):
        todo = [r for r, _, _ in self.placed]
        while todo:
            r = todo.pop(0)
            if isinstance(r, Cell):
                todo = list(r.recs) + todo
            else:
                yield r

    def scale(self) -> str:
        """The scale of the sheet when all its views and drawn schedules share one, else AS SHOWN."""
        s = {m for r in self.recs() for t in [r.sub if r.title else "", *(o[3] for o in r.ops if o[0] == "text")]
             for m in re.findall(r"(?:SCALE|SECTIONS) (1:\d+)", t)}
        return s.pop() if len(s) == 1 else "AS SHOWN"


REF = re.compile(r"\{@(\w+)\}")


def resolve(sheets: list[Sheet]) -> None:
    """Sheet numbers for the marks {@key} in the texts: '{@beams}' -> 'S-12' or 'S-12, S-13' or 'S-12 to S-15'; '-' without one."""
    nos: dict = {}
    for s in sheets:
        if s.key:
            nos.setdefault(s.key, []).append(s.no)
    names = {k: v[0] if len(v) == 1 else ", ".join(v) if len(v) == 2 else f"{v[0]} to {v[-1]}" for k, v in nos.items()}
    for s in sheets:
        for r in s.recs():
            r.sub = REF.sub(lambda m: names.get(m[1], "-"), r.sub)
            r.ops = [(*o[:3], REF.sub(lambda m: names.get(m[1], "-"), o[3]), *o[4:]) if o[0] == "text" and "{@" in o[3] else o for o in r.ops]


INFO_KEYS = ("office", "owner", "project", "location", "engineer", "license", "drawn", "checked", "approved", "revision")


def frame(c, sheet: Sheet, k: int, n: int, info: dict, status: tuple[str, str], notes: list[str], date: str):
    """Border and title block. Blank fields get a hairline to write on; nothing is invented."""
    x0, y0, x1 = EDGE, EDGE, W - EDGE
    yt = y0 + TB_H
    _pen(c, 0.7, INK, None)
    c.rect(x0 * MM, y0 * MM, (x1 - x0) * MM, (H - 2 * EDGE) * MM)
    _pen(c, 0.5, INK, None)
    c.line(x0 * MM, yt * MM, x1 * MM, yt * MM)
    X = [x0, 116, 178, 260, 330, 377, x1]
    for x in X[1:-1]:
        c.line(x * MM, y0 * MM, x * MM, yt * MM)

    def thin(a, b, d, e):
        _pen(c, 0.18, INK, None)
        c.line(a * MM, b * MM, d * MM, e * MM)

    def label(x, y, th, en):
        _text(c, x + 1.2, y - 2.6, f"{th}  {en}", 5.2, "start", False, 0, GREY)

    def value(x, y, w, s, size=7.6, bold=True):
        s = _clean(s or "")
        if s:
            while size > 4.5 and text_width(s, size, bold) > w - 2.4:
                size -= 0.25
            _text(c, x + 1.2, y, s, size, "start", bold, 0, INK)
        else:
            _pen(c, 0.1, "#999999", None)
            c.line((x + 1.2) * MM, (y - 0.4) * MM, (x + w - 1.2) * MM, (y - 0.4) * MM)

    # 1. issue status and notes
    _text(c, x0 + 2, yt - 4.6, status[0], 8.5, "start", True, 0, status[1])
    r = Rec()
    top = 0.0
    for s in notes:
        top -= r.para(0, top, X[1] - x0 - 4, s, 5.7, leading=1.38)
    bx = r.bounds()
    r.draw(c, x0 + 2, yt - 6.4 - (bx[3] - bx[1]))
    # 2. revisions
    xa, xb = X[1], X[2]
    label(xa, yt, "แก้ไข", "REVISIONS")
    cw = (9, 16, 29, 8)
    hy = yt - 6.5
    thin(xa, hy, xb, hy)
    cx = xa
    for lab, w in zip(("REV", "DATE", "DESCRIPTION", "BY"), cw):
        _text(c, cx + 1, hy + 0.9, lab, 5, "start", False, 0, INK)
        cx += w
    rh = (hy - y0) / 5
    for j in range(1, 5):
        thin(xa, hy - j * rh, xb, hy - j * rh)
    cx = xa
    for s, w in zip((info.get("revision") or "", date if info.get("revision") else "", "", ""), cw):
        _text(c, cx + 1, hy - rh + 1.3, _clean(s), 5.8, "start", False, 0, INK)
        cx += w
        if w != cw[-1]:
            thin(cx, y0, cx, hy + 3.8)
    # 3. office, owner, project, location
    xa, xb = X[2], X[3]
    ph = TB_H / 4
    for j, (th, en, key) in enumerate((("สำนักงาน", "OFFICE", "office"), ("เจ้าของ", "OWNER", "owner"),
                                       ("โครงการ", "PROJECT", "project"), ("สถานที่", "LOCATION", "location"))):
        t = yt - j * ph
        if j:
            thin(xa, t, xb, t)
        label(xa, t, th, en)
        value(xa, t - ph + 1.4, xb - xa, info.get(key), 7.4)
    # 4. engineer, drawn, checked, approved
    xa, xb = X[3], X[4]
    eh = 15.0
    label(xa, yt, "วิศวกรผู้ออกแบบ", "DESIGN ENGINEER")
    value(xa, yt - 7, 44, info.get("engineer"), 7.2)
    _text(c, xa + 1.2, yt - 11.4, "กว. LICENCE", 5.2, "start", False, 0, INK)
    value(xa + 15, yt - 11.4, 29, info.get("license"), 6.6, False)
    thin(xa + 45, yt, xa + 45, yt - eh)
    _text(c, xa + 46, yt - 2.6, "ลงนาม SIGN", 5.2, "start", False, 0, GREY)
    thin(xa, yt - eh, xb, yt - eh)
    sh = (TB_H - eh) / 3
    for j, (th, en, key) in enumerate((("เขียนแบบ", "DRAWN", "drawn"), ("ตรวจ", "CHECKED", "checked"), ("อนุมัติ", "APPROVED", "approved"))):
        t = yt - eh - j * sh
        if j:
            thin(xa, t, xb, t)
        _text(c, xa + 1.2, t - sh + 1.6, f"{th} {en}", 5.2, "start", False, 0, INK)
        value(xa + 22, t - sh + 1.6, 26, info.get(key), 6.4, False)
    thin(xa + 48, yt - eh, xa + 48, y0)
    _text(c, xa + 49, yt - eh - 2.2, "SIGN / DATE", 4.6, "start", False, 0, GREY)
    # 5. sheet title, scale, date
    xa, xb = X[4], X[5]
    label(xa, yt, "ชื่อแผ่น", "SHEET TITLE")
    r = Rec()
    size = min(8.2, 8.2 * (xb - xa - 3.0) / max(text_width(t, 8.2, True) for t in sheet.title.split(" ")))       # Thai has no spaces to wrap at
    h1 = r.para(0, 0, xb - xa - 2.4, sheet.title, size, True)
    r.para(0, -h1, xb - xa - 2.4, sheet.title_en, 6.2)
    bx = r.bounds()
    r.draw(c, xa + 1.2, yt - 3.6 - (bx[3] - bx[1]))
    yb = y0 + 9
    thin(xa, yb, xb, yb)
    thin((xa + xb) / 2, y0, (xa + xb) / 2, yb)
    label(xa, yb, "มาตราส่วน", "SCALE")
    label((xa + xb) / 2, yb, "วันที่", "DATE")
    _text(c, xa + 1.2, y0 + 2, f"{sheet.scale()} (A3)", 6.2, "start", True, 0, INK)
    _text(c, (xa + xb) / 2 + 1.2, y0 + 2, date, 6.2, "start", True, 0, INK)
    # 6. sheet number
    xa, xb = X[5], X[6]
    label(xa, yt, "แผ่นที่", "SHEET No.")
    _text(c, (xa + xb) / 2, yt - 15, sheet.no, 21, "middle", True, 0, INK)
    _text(c, (xa + xb) / 2, yt - 21, f"{k} / {n}", 7, "middle", False, 0, INK)
