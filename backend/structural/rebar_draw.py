"""Small 2D drawing kit for reinforcement details (footings, slabs, stairs).

A ``Fig`` collects primitives in model units (metres, y up) and renders them either as an SVG string (calc sheet,
browser) or as a reportlab ``Drawing`` (PDF report). Text sizes and line weights are given in output points, so a
detail reads the same whatever its scale.
"""
from __future__ import annotations

import math
from html import escape

INK = "#111111"
BAR = "#c0392b"         # reinforcement
CONC = "#7f8c8d"        # concrete outline in sections
DIM = "#1f4e9e"
HIDDEN = "#555555"


class Fig:
    def __init__(self, title: str = ""):
        self.title = title
        self.title_color = INK
        self.items: list[tuple] = []

    # ---- primitives (model units)
    def line(self, x1, y1, x2, y2, w=0.6, color=INK, dash=None):
        self.items.append(("line", (x1, y1, x2, y2), w, color, dash))

    def poly(self, pts, w=0.6, color=INK, fill=None, closed=True, dash=None):
        self.items.append(("poly", [tuple(p) for p in pts], w, color, fill, closed, dash))

    def rect(self, x1, y1, x2, y2, **kw):
        self.poly([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], **kw)

    def circle(self, x, y, r, w=0.5, color=INK, fill=None, dash=None):
        self.items.append(("circle", (x, y, r), w, color, fill, dash))

    def dot(self, x, y, size_pt=2.2, color=BAR):
        """A bar seen end-on: a filled circle with a fixed size on paper."""
        self.items.append(("dot", (x, y), size_pt, color))

    def text(self, x, y, s, size=7.0, anchor="middle", color=INK, angle=0.0, dy_pt=0.0, bold=False):
        self.items.append(("text", (x, y), str(s), size, anchor, color, angle, dy_pt, bold))

    def hatch(self, x1, y1, x2, y2, step, color=HIDDEN, w=0.3):
        """45-degree hatch lines inside a rectangle (step in model units, measured along x)."""
        xa, xb = sorted((x1, x2))
        ya, yb = sorted((y1, y2))
        c = xa - yb + step / 2
        while c < xb - ya:
            u1, u2 = max(xa, ya + c), min(xb, yb + c)        # points with x - y = c
            if u2 > u1:
                self.line(u1, u1 - c, u2, u2 - c, w=w, color=color)
            c += step

    def dim(self, x1, y1, x2, y2, text, off=0.0, size=6.5, color=DIM):
        """Aligned dimension between two points, offset ``off`` (model units) to the left of the direction 1 -> 2."""
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        a1 = (x1 + nx * off, y1 + ny * off)
        a2 = (x2 + nx * off, y2 + ny * off)
        self.line(x1, y1, *a1, w=0.3, color=color)
        self.line(x2, y2, *a2, w=0.3, color=color)
        self.line(*a1, *a2, w=0.4, color=color)
        self.items.append(("tick", a1, (dx / L, dy / L), color))
        self.items.append(("tick", a2, (dx / L, dy / L), color))
        ang = math.degrees(math.atan2(dy, dx))
        if ang > 90.01 or ang < -89.99:
            ang -= 180 if ang > 0 else -180
        self.text((a1[0] + a2[0]) / 2, (a1[1] + a2[1]) / 2, text, size=size, color=color, angle=ang, dy_pt=-1.5)

    def leader(self, x1, y1, x2, y2, text, size=6.5, color=INK, anchor="start", dy_pt=-1.5):
        self.line(x1, y1, x2, y2, w=0.35, color=color)
        self.items.append(("arrow", (x1, y1), (x2, y2), color))
        self.text(x2, y2, text, size=size, anchor=anchor, color=color, dy_pt=dy_pt)

    # ---- extents
    def bounds(self):
        xs, ys = [], []
        for it in self.items:
            k = it[0]
            if k == "line":
                xs += [it[1][0], it[1][2]]
                ys += [it[1][1], it[1][3]]
            elif k == "poly":
                xs += [p[0] for p in it[1]]
                ys += [p[1] for p in it[1]]
            elif k == "circle":
                x, y, r = it[1]
                xs += [x - r, x + r]
                ys += [y - r, y + r]
            elif k in ("dot", "text", "tick"):
                xs.append(it[1][0])
                ys.append(it[1][1])
        if not xs:
            return 0.0, 0.0, 1.0, 1.0
        return min(xs), min(ys), max(xs), max(ys)

    def _text_box(self, it, k):
        (x, y), txt, size = it[1], it[2], it[3]
        anchor, angle = it[4], it[6]
        w, h = size * sum(0.68 if ch.isupper() else 0.56 for ch in txt) / k, 1.1 * size / k
        if abs(angle) > 45:
            w, h = h, w
            return x - w / 2, y - h / 2, x + w / 2, y + h / 2
        x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        return x0, y - h / 2, x0 + w, y + h / 2

    def _map(self, width_pt, height_pt, pad_pt, fixed=None):
        """Scale (points per metre) and offsets that fit the figure in the box, or centre it there at the scale ``fixed``."""
        top = 14 if self.title else 0
        x0, y0, x1, y1 = self.bounds()
        k = fixed
        for _ in range(3):
            if k:
                bx = [self._text_box(it, k) for it in self.items if it[0] == "text"]
                if bx:
                    gx0, gy0, gx1, gy1 = self.bounds()
                    x0, y0 = min([gx0] + [b[0] for b in bx]), min([gy0] + [b[1] for b in bx])
                    x1, y1 = max([gx1] + [b[2] for b in bx]), max([gy1] + [b[3] for b in bx])
            w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
            if fixed:
                self._extent = (k * w, k * h)
                break
            k = min((width_pt - 2 * pad_pt) / w, (height_pt - 2 * pad_pt - top) / h)
        ox = (width_pt - k * w) / 2 - k * x0
        oy = (height_pt + top - k * h) / 2 + k * y1          # svg y down
        self._fit = (k, h, top)
        return k, ox, oy

    def fit_height(self, width_pt, max_height_pt, pad_pt=8, min_height_pt=80):
        """Paper height that fits the drawing at ``width_pt`` without empty bands above and below."""
        self._map(width_pt, max_height_pt, pad_pt)
        k, h, top = self._fit
        return float(min(max_height_pt, max(min_height_pt, k * h + 2 * pad_pt + top + 2)))

    def paper_size(self, scale: float, pad_pt=4) -> tuple[float, float, float]:
        """(width, height, points per metre) of the figure, texts included, drawn at 1:``scale``."""
        k = 72 / 0.0254 / scale
        self._map(1.0, 1.0, pad_pt, fixed=k)
        top = 14 if self.title else 0
        return self._extent[0] + 2 * pad_pt, self._extent[1] + 2 * pad_pt + top, k

    # ---- SVG
    def svg(self, width_pt=520, height_pt=300, pad_pt=8) -> str:
        k, ox, oy = self._map(width_pt, height_pt, pad_pt)
        X = lambda x: ox + k * x          # noqa: E731
        Y = lambda y: oy - k * y          # noqa: E731
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_pt:.0f} {height_pt:.0f}" width="100%" '
               f'style="max-width:{width_pt:.0f}px;background:#fff" font-family="Sarabun, sans-serif">']
        if self.title:
            out.append(f'<text x="{width_pt / 2:.1f}" y="12" font-size="9" font-weight="bold" text-anchor="middle" '
                       f'fill="{self.title_color}" text-decoration="underline">{escape(self.title)}</text>')

        def da(dash):
            return f' stroke-dasharray="{" ".join(str(v) for v in dash)}"' if dash else ""
        for it in self.items:
            t = it[0]
            if t == "line":
                (x1, y1, x2, y2), w, c, dash = it[1:]
                out.append(f'<line x1="{X(x1):.2f}" y1="{Y(y1):.2f}" x2="{X(x2):.2f}" y2="{Y(y2):.2f}" stroke="{c}" '
                           f'stroke-width="{w}"{da(dash)} stroke-linecap="round"/>')
            elif t == "poly":
                pts, w, c, fill, closed, dash = it[1:]
                tag = "polygon" if closed else "polyline"
                p = " ".join(f"{X(a):.2f},{Y(b):.2f}" for a, b in pts)
                out.append(f'<{tag} points="{p}" stroke="{c}" stroke-width="{w}" fill="{fill or "none"}"{da(dash)} '
                           f'stroke-linejoin="round"/>')
            elif t == "circle":
                (x, y, r), w, c, fill, dash = it[1:]
                out.append(f'<circle cx="{X(x):.2f}" cy="{Y(y):.2f}" r="{k * r:.2f}" stroke="{c}" stroke-width="{w}" '
                           f'fill="{fill or "none"}"{da(dash)}/>')
            elif t == "dot":
                (x, y), s, c = it[1:]
                out.append(f'<circle cx="{X(x):.2f}" cy="{Y(y):.2f}" r="{s / 2:.2f}" fill="{c}"/>')
            elif t == "tick":
                (x, y), (ux, uy), c = it[1:]
                # 45-degree architectural tick
                a, b = (ux - uy) * 2.5, (uy + ux) * 2.5
                out.append(f'<line x1="{X(x) - a:.2f}" y1="{Y(y) + b:.2f}" x2="{X(x) + a:.2f}" y2="{Y(y) - b:.2f}" '
                           f'stroke="{c}" stroke-width="0.7"/>')
            elif t == "arrow":
                (x1, y1), (x2, y2), c = it[1:]
                ang = math.atan2(-(Y(y2) - Y(y1)), X(x2) - X(x1))
                px, py = X(x1), Y(y1)
                h1 = (px + 4 * math.cos(ang + 0.35), py - 4 * math.sin(ang + 0.35))
                h2 = (px + 4 * math.cos(ang - 0.35), py - 4 * math.sin(ang - 0.35))
                out.append(f'<polygon points="{px:.2f},{py:.2f} {h1[0]:.2f},{h1[1]:.2f} {h2[0]:.2f},{h2[1]:.2f}" fill="{c}"/>')
            elif t == "text":
                (x, y), s, size, anchor, c, angle, dy, bold = it[1:]
                rot = f' transform="rotate({-angle:.1f} {X(x):.2f} {Y(y):.2f})"' if angle else ""
                fw = ' font-weight="bold"' if bold else ""
                out.append(f'<text x="{X(x):.2f}" y="{Y(y) + dy:.2f}" font-size="{size}" text-anchor="{anchor}" fill="{c}"{fw}'
                           f'{rot}>{escape(s)}</text>')
        out.append("</svg>")
        return "".join(out)

    # ---- reportlab
    def drawing(self, width_pt=480, height_pt=260, pad_pt=8, font="Helvetica", font_bold="Helvetica-Bold",
                fixed=None):
        from reportlab.graphics.shapes import Circle, Drawing, Group, Line, PolyLine, Polygon, String
        from reportlab.lib.colors import HexColor, white

        k, ox, oy0 = self._map(width_pt, height_pt, pad_pt, fixed)
        X = lambda x: ox + k * x                           # noqa: E731
        Y = lambda y: height_pt - (oy0 - k * y)            # noqa: E731   reportlab y up
        d = Drawing(width_pt, height_pt)
        if self.title:
            d.add(String(width_pt / 2, height_pt - 11, self.title, fontName=font_bold, fontSize=9, textAnchor="middle",
                         fillColor=HexColor(self.title_color)))
        for it in self.items:
            t = it[0]
            if t == "line":
                (x1, y1, x2, y2), w, c, dash = it[1:]
                d.add(Line(X(x1), Y(y1), X(x2), Y(y2), strokeColor=HexColor(c), strokeWidth=w, strokeDashArray=dash,
                           strokeLineCap=1))
            elif t == "poly":
                pts, w, c, fill, closed, dash = it[1:]
                flat = [v for a, b in pts for v in (X(a), Y(b))]
                if closed:
                    d.add(Polygon(flat, strokeColor=HexColor(c), strokeWidth=w, fillColor=HexColor(fill) if fill else None,
                                  strokeDashArray=dash, strokeLineJoin=1))
                else:
                    d.add(PolyLine(flat, strokeColor=HexColor(c), strokeWidth=w, strokeDashArray=dash, strokeLineJoin=1))
            elif t == "circle":
                (x, y, r), w, c, fill, dash = it[1:]
                d.add(Circle(X(x), Y(y), k * r, strokeColor=HexColor(c), strokeWidth=w,
                             fillColor=HexColor(fill) if fill else None, strokeDashArray=dash))
            elif t == "dot":
                (x, y), s, c = it[1:]
                d.add(Circle(X(x), Y(y), s / 2, strokeColor=None, fillColor=HexColor(c)))
            elif t == "tick":
                (x, y), (ux, uy), c = it[1:]
                a, b = (ux - uy) * 2.5, (uy + ux) * 2.5
                d.add(Line(X(x) - a, Y(y) - b, X(x) + a, Y(y) + b, strokeColor=HexColor(c), strokeWidth=0.7))
            elif t == "arrow":
                (x1, y1), (x2, y2), c = it[1:]
                ang = math.atan2(Y(y2) - Y(y1), X(x2) - X(x1))
                px, py = X(x1), Y(y1)
                d.add(Polygon([px, py, px + 4 * math.cos(ang + 0.35), py + 4 * math.sin(ang + 0.35),
                               px + 4 * math.cos(ang - 0.35), py + 4 * math.sin(ang - 0.35)],
                              fillColor=HexColor(c), strokeColor=None))
            elif t == "text":
                (x, y), s, size, anchor, c, angle, dy, bold = it[1:]
                st = String(0, -dy, s, fontName=font_bold if bold else font, fontSize=size,
                            textAnchor=anchor, fillColor=HexColor(c))
                g = Group(st)
                g.translate(X(x), Y(y))
                if angle:
                    g.rotate(angle)
                d.add(g)
        _ = white
        return d


def bar_label(name: str, s: float | None = None, n: int | None = None, where: str = "") -> str:
    """'7-DB16 @ 0.15 m' style bar mark."""
    out = (f"{n}-" if n else "") + name + (f" @ {s:.2f}" if s else "")
    return out + (f" {where}" if where else "")


__all__ = ["Fig", "bar_label", "BAR", "CONC", "DIM", "INK", "HIDDEN"]
