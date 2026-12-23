"""Cross-section details of RC beam and column types: concrete, stirrup / tie, bars at the designed positions, labels."""
from __future__ import annotations

import math

from .rc_design import BARS
from .rebar_draw import BAR, DIM, Fig

TIE = "#1f6f8b"         # stirrups and ties
CROSSTIE_CLEAR = 0.15   # m, ACI 318-95 7.10.5.3


def spacing(s: float) -> str:
    """Bar spacing in m without a trailing zero of the third decimal: 0.15, 0.175."""
    t = f"{s:.3f}"
    return t[:-1] if t.endswith("0") else t


def _hoop(F: Fig, y, z, r, w=1.1):
    """Closed stirrup (centre line half sizes y, z; bend radius r) with a 135-degree hook in the top left corner."""
    pts = []
    for cy, cz, a0 in ((y - r, z - r, 0), (-y + r, z - r, 90), (-y + r, -z + r, 180), (y - r, -z + r, 270)):
        pts += [(cy + r * math.cos(math.radians(a0 + k * 22.5)), cz + r * math.sin(math.radians(a0 + k * 22.5))) for k in range(5)]
    F.poly(pts, w=w, color=TIE)
    leg = min(0.055, 0.45 * min(y, z))
    for dy, dz in ((0.0, -r), (r, 0.0)):
        F.line(-y + dy, z + dz, -y + dy + 0.71 * leg, z + dz - 0.71 * leg, w=w, color=TIE)


def _outline(F: Fig, b, h):
    F.rect(-b / 2, -h / 2, b / 2, h / 2, w=1.2, fill="#f4f5f6")


def _bars(F: Fig, sketch):
    for y, z, db in sketch:
        F.circle(y, z, db / 2, w=0.4, color=BAR, fill=BAR)


def _dims(F: Fig, b, h):
    off = 0.09 * max(b, h)
    F.dim(-b / 2, -h / 2, b / 2, -h / 2, f"{b * 1000:.0f}", off=-1.3 * off)
    F.dim(-b / 2, -h / 2, -b / 2, h / 2, f"{h * 1000:.0f}", off=off)


def beam_section(t: dict, labels=True) -> Fig:
    """``labels=False``: concrete, bars and dimensions only, for the cells of a schedule."""
    b, h, rb = t["b"], t["h"], t["rebar"]
    ds = BARS[rb["tie_bar"]][0] / 100
    e = t["cover"] + ds / 2
    F = Fig(f"BEAM {t['name']}  ({b * 1000:.0f} x {h * 1000:.0f})")
    _outline(F, b, h)
    _hoop(F, b / 2 - e, h / 2 - e, (max(p[2] for p in rb["sketch"]) + ds) / 2)
    legs = int(rb.get("legs", 2))
    for k in range(1, legs - 1):                       # inner legs, evenly spread
        y = -(b / 2 - e) + 2 * (b / 2 - e) * k / (legs - 1)
        F.line(y, -h / 2 + e, y, h / 2 - e, w=1.0, color=TIE)
    _bars(F, rb["sketch"])
    if not labels:
        _dims(F, b, h)
        return F
    xl = b / 2 + 0.22 * max(b, h)
    top = [p for p in rb["sketch"] if p[1] > 0]
    bot = [p for p in rb["sketch"] if p[1] < 0]
    zt, zb = max(p[1] for p in top), min(p[1] for p in bot)

    def mark(face):
        s = str(rb[face])
        return s.replace(" (constructive)", " (HANGER)").replace(" (2 layers)", " (2 LAYERS)")
    F.leader(max(p[0] for p in top), zt, xl, h / 2 - 0.02 * h, f"TOP {mark('top')}", size=6.5, color=BAR)
    F.leader(max(p[0] for p in bot), zb, xl, -h / 2 + 0.02 * h, f"BOTTOM {mark('bottom')}", size=6.5, color=BAR)
    if rb.get("side"):
        sides = [p for p in rb["sketch"] if zb + 0.02 < p[1] < zt - 0.02 and p[0] > 0 and p[0] >= max(q[0] for q in rb["sketch"]) - 0.02]
        z0 = min(sides, key=lambda p: abs(p[1]))
        F.leader(z0[0], z0[1], xl, z0[1] - 0.10 * h, f"SIDE {rb['side'].split(' ')[0]} EACH FACE", size=6.5, color=BAR)
    F.leader(b / 2 - e, 0.20 * h, xl, 0.24 * h, f"STIRRUPS {rb['tie_bar']} @ {spacing(rb['tie_s'])}"
             + (f", {legs} LEGS" if legs > 2 else ""), size=6.5, color=TIE)
    if rb.get("torsion"):
        F.text(xl, 0.24 * h, "(CLOSED, TORSION)", size=5.5, color=TIE, anchor="start", dy_pt=6)
    _dims(F, b, h)
    F.text(0, -h / 2, f"COVER {t['cover'] * 1000:.0f}", size=5.5, color=DIM, dy_pt=-4)
    return F


def crossties(b, h, nb, nh, db, edge) -> tuple[list[float], list[float]]:
    """Positions of the crossties (y of those along h, z of those along b) that ACI 318-95 7.10.5.3 asks for: every corner
    and alternate bar held by a tie corner, no bar more than 15 cm clear from a held bar. Bars between the corners are all
    tied unless there is one per face within 15 cm clear of the corner bars."""
    out = []
    for width, n in ((b, nb), (h, nh)):
        if n <= 2:
            out.append([])
            continue
        step = (width - 2 * edge) / (n - 1)
        out.append([] if n == 3 and step - db <= CROSSTIE_CLEAR + 1e-9
                   else [-width / 2 + edge + k * step for k in range(1, n - 1)])
    return out[0], out[1]


def column_section(t: dict, labels=True) -> Fig:
    b, h, rb = t["b"], t["h"], t["rebar"]
    ds = BARS[rb["tie_bar"]][0] / 100
    db = rb["sketch"][0][2]
    e = t["cover"] + ds / 2
    F = Fig(f"COLUMN {t['name']}  ({b * 1000:.0f} x {h * 1000:.0f})")
    _outline(F, b, h)
    _hoop(F, b / 2 - e, h / 2 - e, (db + ds) / 2)
    ys, zs = crossties(b, h, rb["nb"], rb["nh"], db, t["cover"] + ds + db / 2)
    o = (db + ds) / 2                                  # crosstie runs beside the bar it holds
    for y in ys:
        F.line(y + o, -h / 2 + e, y + o, h / 2 - e, w=0.9, color=TIE)
    for z in zs:
        F.line(-b / 2 + e, z + o, b / 2 - e, z + o, w=0.9, color=TIE)
    _bars(F, rb["sketch"])
    if not labels:
        _dims(F, b, h)
        return F
    xl = b / 2 + 0.22 * max(b, h)
    y0, z0, _ = max(rb["sketch"], key=lambda p: (round(p[0], 4), p[1]))
    F.leader(y0, z0, xl, h / 2 - 0.02 * h, str(rb["bars"]), size=6.5, color=BAR)
    zt = 0.10 * h if not zs else 0.18 * h
    F.leader(b / 2 - e, zt, xl, zt + 0.04 * h, f"TIES {rb['tie_bar']} @ {spacing(rb['tie_s'])}", size=6.5, color=TIE)
    if ys or zs:
        F.text(xl, zt + 0.04 * h, "+ CROSSTIES, SAME SPACING", size=5.5, color=TIE, anchor="start", dy_pt=7)
    _dims(F, b, h)
    F.text(0, -h / 2, f"COVER {t['cover'] * 1000:.0f}", size=5.5, color=DIM, dy_pt=-4)
    return F


__all__ = ["beam_section", "column_section", "crossties", "spacing"]
