"""Shapes of bent bars: cut length, outside dimensions and a small sketch.

A bar is a line of straight legs along its centre line, joined by bends. The cut length is the length of that centre line:

  cut = sum of the legs up to the sharp corners - sum over the bends of (2 r tan(a/2) - r a),    r = D/2 + db/2

with D the inside bend diameter of ACI 318-95 (EIT 1008-38) 7.2 (detailing.bend_diameter) and a the angle the bar turns. The dimensions
A, B, C ... of a schedule are outside to outside: a leg to its sharp corners + db/2 tan(a/2) at every bend. The bar does not stretch.
Lengths in metres, dimensions in whole mm.
"""
from __future__ import annotations

import io
import math
from functools import lru_cache

from .detailing import bend_diameter, tie_hook
from .rc_design import BARS

NAMES = {"straight": ("straight", "ตรง"), "L": ("one 90° hook", "งอฉากปลายเดียว"), "U": ("90° hooks at both ends", "งอฉากสองปลาย"),
         "Z": ("bent both ways", "งอสลับทาง"), "bent": ("bent", "งอหลายช่วง"), "stirrup": ("closed stirrup, 135° hooks", "ปลอกปิด ของอ 135°"),
         "crosstie": ("crosstie, 135° hooks", "ปลอกขาเดียว ของอ 135°")}
STEP = 5          # mm, dimensions of bent bars


def db_(bar: str) -> float:
    return BARS[bar][0] / 100


def radius(bar: str, tie=False) -> float:
    """Bend radius of the centre line, m."""
    return bend_diameter(bar, tie) / 2000 + db_(bar) / 2


def hook90(bar: str) -> float:
    """Outside length of the leg of a standard 90-degree hook: 12 db after the bend (ACI 7.1.2), m."""
    return 12 * db_(bar) + bend_diameter(bar) / 1000 / 2 + db_(bar)


def _mm(v: float, step: int = STEP) -> int:
    return int(round(v * 1000 / step)) * step


def straight(L: float) -> dict:
    return {"kind": "straight", "dims": [_mm(L, 1)], "turns": [], "cut": round(L, 6)}


def bent(bar: str, outer: list[float], turns: list[float], tie=False) -> dict:
    """Open bar with the outside leg lengths ``outer`` (m) and the angles between them (degrees, + turns left)."""
    dims, r, db = [_mm(v) for v in outer], radius(bar, tie), db_(bar)
    t = [math.radians(abs(a)) for a in turns]
    legs = [d / 1000 - db / 2 * sum(math.tan(a / 2) for a in t[max(k - 1, 0):k + 1]) for k, d in enumerate(dims)]
    cut = sum(legs) - sum(r * (2 * math.tan(a / 2) - a) for a in t)
    square = all(abs(abs(a) - 90) < 0.5 for a in turns)
    same = all(a * turns[0] > 0 for a in turns)
    kind = "L" if square and len(turns) == 1 else "U" if square and len(turns) == 2 and same else "Z" if square and len(turns) == 2 else "bent"
    return {"kind": kind, "dims": dims, "turns": [math.copysign(math.floor(abs(a) + 0.5), a) for a in turns], "cut": cut}


def hooked(bar: str, length: float, leg0=0.0, leg1=0.0) -> dict:
    """Bar of the outside length ``length`` with 90-degree legs (outside length, 0 = none) at the start and the end, both on the same side."""
    if leg0 <= 0 and leg1 <= 0:
        return straight(length)
    if leg0 <= 0:                                  # the hook first, so that equal bars get one mark
        leg0, leg1 = leg1, 0.0
    if leg1 > leg0:
        leg0, leg1 = leg1, leg0
    return bent(bar, [leg0, length] + ([leg1] if leg1 > 0 else []), [-90.0] * (2 if leg1 > 0 else 1))


def hook_extra(bar: str, leg: float) -> float:
    """What a 90-degree leg adds to the outside length of the bar, m."""
    return bent(bar, [leg, 1.0], [-90.0])["cut"] - 1.0 if leg > 0 else 0.0


def polyline(bar: str, pts: list[tuple[float, float]]) -> dict:
    """Bar along the centre line points of a detail drawing (corners sharp); corners below 3 degrees are straight."""
    P = [pts[0]]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        if abs(_turn(a, b, c)) >= 3:
            P.append(b)
    P.append(pts[-1])
    if len(P) == 2:
        return straight(math.dist(*P))
    turns = [_turn(a, b, c) for a, b, c in zip(P, P[1:], P[2:])]
    e = [0.0] + [db_(bar) / 2 * math.tan(math.radians(abs(t)) / 2) for t in turns] + [0.0]
    return bent(bar, [math.dist(a, b) + e[k] + e[k + 1] for k, (a, b) in enumerate(zip(P, P[1:]))], turns)


def _turn(a, b, c) -> float:
    d = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
    return (d + 180) % 360 - 180


def stirrup(bar: str, w: float, h: float) -> dict:
    """Closed stirrup, outside w x h, with two 135-degree hooks at one corner: three bends of 90 and two of 135 degrees."""
    r, db, tail, dims = radius(bar, True), db_(bar), tie_hook(bar)["tail135"], [_mm(w, 1), _mm(h, 1)]
    a, b = dims[0] / 1000 - db, dims[1] / 1000 - db
    return {"kind": "stirrup", "dims": [*dims, tail], "turns": [], "cut": 2 * (a + b) + (3 * math.pi - 8) * r + 2 * tail / 1000}


def crosstie(bar: str, w: float) -> dict:
    """One leg with two 135-degree hooks, outside length w."""
    r, db, tail, d = radius(bar, True), db_(bar), tie_hook(bar)["tail135"], _mm(w, 1)
    return {"kind": "crosstie", "dims": [d, tail], "turns": [], "cut": d / 1000 - db - 2 * r + 1.5 * math.pi * r + 2 * tail / 1000}


# --------------------------------------------------------------------------------------------------------------------- sketch
def sketch(s: dict, up=False) -> dict:
    """Not to scale: {"w", "h", "lines": [[(x, y), ...]], "labels": [(x, y, text, anchor)]}, y down, dimensions in mm. ``up``: 90-degree hooks point up, as at
    bottom bars."""
    if s["kind"] == "stirrup":
        w, h, t = s["dims"]
        k = max(min(h / max(w, 1), 1.35), 0.42)
        W, H = (26.0, 26.0 * k) if k >= 1 else (min(26.0 / k, 52.0), 26.0)
        x, y, q = 9.0, 2.0, 6.5
        lines = [[(x + q + 1.5, y + q - 1.0), (x + 2.5, y), (x + W, y), (x + W, y + H), (x, y + H), (x, y + 2.5), (x + q - 1.0, y + q + 1.5)]]
        labels = [(x + W / 2, y + H + 7.0, str(w), "middle"), (x + W + 2.0, y + H / 2 + 2.2, str(h), "start"), (x + q + 3.5, y + q + 5.0, str(t), "start")]
        return _box(lines, labels)
    if s["kind"] == "crosstie":
        w, t = s["dims"]
        return _box([[(8.0, 9.5), (2.0, 5.0), (4.0, 2.0), (58.0, 2.0), (60.0, 5.0), (54.0, 9.5)]], [(31.0, 11.0, str(w), "middle"), (62.5, 11.0, str(t), "start")])
    d, turns = s["dims"], [-t for t in s["turns"]] if up and s["kind"] in ("L", "U") else s["turns"]
    if s["kind"] == "straight":
        return _box([[(0.0, 9.0), (70.0, 9.0)]], [(35.0, 6.5, str(d[0]), "middle")])
    main = max(range(len(d)), key=lambda k: d[k])
    draw = [70.0 if k == main else max(min(70.0 * v / d[main], 46.0), 12.0) for k, v in enumerate(d)]
    ang = [0.0] * len(d)
    for k in range(main + 1, len(d)):
        ang[k] = ang[k - 1] + turns[k - 1]
    for k in range(main - 1, -1, -1):
        ang[k] = ang[k + 1] - turns[k]
    pts = [(0.0, 0.0)]
    for v, a in zip(draw, ang):
        x, y = pts[-1]
        pts.append((x + v * math.cos(math.radians(a)), y - v * math.sin(math.radians(a))))
    cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    labels = []
    for k, ((x0, y0), (x1, y1)) in enumerate(zip(pts, pts[1:])):
        mx, my, L = (x0 + x1) / 2, (y0 + y1) / 2, math.dist((x0, y0), (x1, y1))
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L
        if (mx - cx) * nx + (my - cy) * ny < 0:
            nx, ny = -nx, -ny
        side = "middle" if abs(nx) < 0.5 else "start" if nx > 0 else "end"
        labels.append((mx + 2.2 * nx, my + 2.2 * ny + (2.2 if abs(ny) < 0.5 else 5.2 if ny > 0 else 0.0), str(d[k]), side))
    for k, t in enumerate(turns):                                                     # inside the corner: how far the bar is bent from straight
        if abs(abs(t) - 90) < 0.5:
            continue
        (x0, y0), (x, y), (x1, y1) = pts[k:k + 3]
        a, b = math.dist((x0, y0), (x, y)), math.dist((x, y), (x1, y1))
        ux, uy = (x0 - x) / a + (x1 - x) / b, (y0 - y) / a + (y1 - y) / b
        u = max(math.hypot(ux, uy), 1e-6)
        r = min(8.0 / max(math.cos(math.radians(abs(t)) / 2), 0.4), 17.0)
        labels.append((x + r * ux / u, y + r * uy / u + 2.2, f"{abs(t):.0f}°", "middle"))
    return _box([pts], labels)


def _box(lines, labels) -> dict:
    """Move the sketch into the box from (0, 0)."""
    wide = lambda t: 3.7 * len(t)                                                                        # noqa: E731  about 6.5 units high text
    xs = [p[0] for ln in lines for p in ln] + [x + wide(t) * q for x, _, t, a in labels for q in {"start": (0, 1), "middle": (-0.5, 0.5), "end": (-1, 0)}[a]]
    ys = [p[1] for ln in lines for p in ln] + [y + q for _, y, _, _ in labels for q in (-5.0, 0.8)]
    x0, y0 = min(xs) - 1.5, min(ys) - 1.5
    return {"w": round(max(xs) - x0 + 1.5, 1), "h": round(max(ys) - y0 + 1.5, 1), "lines": [[(round(x - x0, 1), round(y - y0, 1)) for x, y in ln] for ln in lines],
            "labels": [(round(x - x0, 1), round(y - y0, 1), t, a) for x, y, t, a in labels]}


@lru_cache(maxsize=8)
def _font(size: int):
    from PIL import ImageFont

    from .report import FONT_DIR
    return ImageFont.truetype(str(FONT_DIR / "Sarabun-Regular.ttf"), size)


def png(k: dict, scale: float = 5.0) -> tuple[bytes, float, float]:
    """The sketch as a picture for Excel: (PNG, width, height) with the size in sketch units."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (max(int(k["w"] * scale), 1), max(int(k["h"] * scale), 1)), "white")
    g = ImageDraw.Draw(im)
    for ln in k["lines"]:
        g.line([(x * scale, y * scale) for x, y in ln], fill="#b3261e", width=max(int(0.9 * scale), 1), joint="curve")
    f = _font(int(6.6 * scale))
    for x, y, t, a in k["labels"]:
        g.text((x * scale, y * scale), t, fill="#111827", font=f, anchor={"start": "ls", "middle": "ms", "end": "rs"}[a])
    out = io.BytesIO()
    im.quantize(16).save(out, "PNG", optimize=True)
    return out.getvalue(), k["w"], k["h"]


__all__ = ["straight", "bent", "hooked", "hook90", "hook_extra", "polyline", "stirrup", "crosstie", "radius", "sketch", "png", "NAMES"]
