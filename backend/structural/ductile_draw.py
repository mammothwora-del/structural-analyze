"""Drawings of the seismic details: hinge zones of beams and columns, joints in plan (ductile.py). Boundary elements of walls are in wall_draw.py."""
from __future__ import annotations

import math

from .member_draw import TIE, _hoop, beam_section, column_section, column_ties, hoop_run, spacing
from .rc_design import BARS
from .rebar_draw import BAR, DIM, HIDDEN, INK, Fig

FILL = "#f4f5f6"


def _zig(F: Fig, x0, y0, x1, y1):
    """Break line between two points, along x or y."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    u, n = (dx / L, dy / L), (-dy / L, dx / L)
    a = 0.06 * L
    pts = [(0, 0), (0.42, 0), (0.46, a), (0.54, -a), (0.58, 0), (1, 0)]
    F.poly([(x0 + u[0] * s * L + n[0] * o, y0 + u[1] * s * L + n[1] * o) for s, o in pts], w=0.4, closed=False, color=HIDDEN)


def beam_hoops(t: dict) -> Fig:
    """One end of a beam at its support: hoops over 2h and beyond."""
    rb, h, q = t["rebar"], t["h"], t["rebar"]["hoop"]
    c, ds = t["cover"], BARS[q["bar"]][0] / 100
    wc = max(0.7 * h, 0.35)
    end = q["zone"] + max(3.2 * q["s_mid"], 0.35 * h)
    F = Fig(f"BEAM {t['name']}: HOOPS AT THE SUPPORTS")
    F.rect(-wc, -h * 1.45, 0, h * 0.45, w=0, fill=FILL)
    for x in (-wc, 0):
        F.line(x, 0 if x == 0 else h * 0.45, x, h * 0.45, w=1.0)
        F.line(x, -h if x == 0 else h * 0.45, x, -h * 1.45, w=1.0)
    F.line(0, 0, 0, -h, w=0.4, color=HIDDEN, dash=(3, 2))
    _zig(F, -wc, h * 0.45, 0, h * 0.45)
    _zig(F, -wc, -h * 1.45, 0, -h * 1.45)
    for y in (0, -h):
        F.line(0, y, end, y, w=1.0)
    _zig(F, end, -h, end, 0)
    for z in sorted({round(p[1], 3) for p in rb["sketch"]}):
        F.line(-wc + 0.06, z - h / 2, end, z - h / 2, w=1.0, color=BAR)
    xs = [x for x in hoop_run(0.0, 40.0, 0.0, 40.0, rb) if x <= end - 0.02]
    for x in xs:
        F.line(x, -c - ds / 2, x, -h + c + ds / 2, w=1.0 if x <= q["zone"] + 1e-6 else 0.7, color=TIE)
    up = 0.16 * h
    F.dim(0, 0, q["zone"], 0, f"2h = {q['zone'] * 1000:.0f}", off=up)
    F.dim(0, -h, q["first"], -h, f"{q['first'] * 1000:.0f}", off=-0.10 * h, size=5.5)
    F.dim(0, -h, 0, 0, f"{h * 1000:.0f}", off=wc + 0.12 * h)
    F.text(q["zone"] / 2, -h * 1.27, f"{q['bar']} @ {spacing(q['s'])}, {q['legs']} LEGS", size=7, color=TIE, bold=True)
    F.text((q["zone"] + end) / 2, -h * 1.27 - (0.16 * h if q["zone"] < 1.0 else 0), f"@ {spacing(q['s_mid'])}", size=7, color=TIE)
    return F


def column_hoops(t: dict) -> Fig:
    """One storey of a column: hoops over l0 at both ends, over the lap in the middle and through the joint."""
    rb, q = t["rebar"], t["rebar"]["hoop"]
    H, w, c = t["ductile"]["Hc"], t["h"], t["cover"]
    ds, hb = BARS[q["bar"]][0] / 100, 0.5
    F = Fig(f"COLUMN {t['name']}: HOOPS OVER THE HEIGHT")
    for z0, z1 in ((-hb, 0.0), (H, H + hb)):
        F.rect(-w * 1.3, z0, w * 1.3, z1, w=0, fill=FILL)
        for z in (z0, z1):
            for s in (-1, 1):
                F.line(s * w / 2, z, s * w * 1.3, z, w=0.9)
        for s in (-1, 1):
            _zig(F, s * w * 1.3, z0, s * w * 1.3, z1)
    for s in (-1, 1):
        F.line(s * w / 2, 0, s * w / 2, H, w=1.0)
    lap = ((H - q["lap"]) / 2, (H + q["lap"]) / 2)
    xs = sorted({round(p[1], 3) for p in rb["sketch"]})
    for k, x in enumerate(xs):
        o = 0.012 * (1 if x <= 0 else -1)
        F.line(x, -hb, x, lap[1], w=1.0, color=BAR)
        F.line(x + o, lap[0], x + o, H + hb, w=1.0, color=BAR)
    wt = w / 2 - c
    for z in hoop_run(0.0, H, 0.0, H, rb, lap) + [z for z in _joint(H, hb, q["s"])] + [-v for v in _joint(0.0, hb, q["s"])]:
        F.line(-wt, z, wt, z, w=0.7, color=TIE)
    x = w * 1.3 + 0.10 * H
    if not q["full"]:
        for a, b in ((0.0, q["zone"]), (H - q["zone"], H)):
            F.dim(w / 2, a, w / 2, b, f"l0 = {q['zone'] * 1000:.0f}", off=-(w * 0.8 + 0.05 * H))
            F.text(x + 0.03 * H, (a + b) / 2, f"{q['bar']} @ {spacing(q['s'])}", size=7, anchor="start", color=TIE, bold=True, dy_pt=2)
        F.text(x + 0.03 * H, H / 2 + 0.03 * H, f"{q['bar']} @ {spacing(q['s_mid'])}", size=7, anchor="start", color=TIE, dy_pt=2)
    else:
        F.text(x + 0.03 * H, H / 2 + 0.03 * H, f"{q['bar']} @ {spacing(q['s'])} FULL HEIGHT", size=7, anchor="start", color=TIE, bold=True, dy_pt=2)
    if q["lap"] < H - 2 * q["zone"]:
        F.dim(-w / 2, lap[0], -w / 2, lap[1], f"LAP {math.ceil(q['lap'] * 100 - 1e-6) * 10}", off=w * 0.8 + 0.04 * H, size=6)
    F.text(x + 0.03 * H, H + hb / 2, "JOINT: SAME HOOPS", size=6, anchor="start", color=TIE, dy_pt=2)
    F.text(x + 0.03 * H, H / 2 - 0.06 * H, "LAPS AT MID-HEIGHT", size=5.5, anchor="start", color=DIM)
    return F


def _joint(z0, hb, s):
    n = max(math.ceil(hb / s - 1e-6), 1)
    return [z0 + hb * k / n for k in range(1, n)]


def joint_plan(J: dict, col: dict, beams: dict) -> Fig:
    """Plan of a joint: column with its bars and hoops, the beams on its sides, the effective area Aj."""
    b, h, rb = col["b"], col["h"], col["rebar"]
    F = Fig(f"JOINT {J['name']}")
    out = 0.55 * max(b, h)
    # x of the paper = local z (side h), y = local y (side b)
    for side, name in J["beams"].items():
        t, s = beams.get(name), 1 if side[1] == "+" else -1
        w = (t["b"] if t else 0.25) / 2
        if side[0] == "h":
            F.rect(s * h / 2, -w, s * (h / 2 + out), w, w=0.8, fill="#ffffff")
            _zig(F, s * (h / 2 + out), -w, s * (h / 2 + out), w)
            F.text(s * (h / 2 + out * 0.55), w, name, size=6, bold=True, dy_pt=-3)
            F.text(s * (h / 2 + out * 0.55), -w, f"b {2 * w * 1000:.0f}", size=5.5, color=HIDDEN, dy_pt=8)
        else:
            F.rect(-w, s * b / 2, w, s * (b / 2 + out), w=0.8, fill="#ffffff")
            _zig(F, -w, s * (b / 2 + out), w, s * (b / 2 + out))
            F.text(w + 0.04 * h, s * (b / 2 + out * 0.6), name, size=6, bold=True, anchor="start")
            F.text(w + 0.04 * h, s * (b / 2 + out * 0.6), f"b {2 * w * 1000:.0f}", size=5.5, color=HIDDEN, anchor="start", dy_pt=7)
    F.rect(-h / 2, -b / 2, h / 2, b / 2, w=1.2, fill=FILL)
    ds, db = BARS[rb["tie_bar"]][0] / 100, rb["sketch"][0][2]
    e = col["cover"] + ds / 2
    _hoop(F, h / 2 - e, b / 2 - e, (db + ds) / 2)
    ys, zs = column_ties(col)
    o = (db + ds) / 2
    for y in ys:
        F.line(-h / 2 + e, y + o, h / 2 - e, y + o, w=0.8, color=TIE)
    for z in zs:
        F.line(z + o, -b / 2 + e, z + o, b / 2 - e, w=0.8, color=TIE)
    for y, z, d in rb["sketch"]:
        F.circle(z, y, d / 2, w=0.3, color=BAR, fill=BAR)
    F.dim(-h / 2, -b / 2 - out, h / 2, -b / 2 - out, f"{h * 1000:.0f}", off=-0.34 * h)
    F.dim(-h / 2 - out, -b / 2, -h / 2 - out, b / 2, f"{b * 1000:.0f}", off=0.12 * h)
    return F


def add_figures(out: dict) -> None:
    """SVG figures of every beam, column, joint and wall of a ductile_design result."""
    from .wall_draw import wall_figures
    beams, cols = ({t["name"]: t for t in (out.get("types") or {}).get(k, [])} for k in ("beams", "columns"))
    for t in out["beams"]:
        t["figures"] = {"section": beam_section(t).svg(330, 230)}
        if t["rebar"].get("hoop"):
            t["figures"]["hoops"] = beam_hoops(t).svg(420, 230)
    for t in out["columns"]:
        t["figures"] = {"section": column_section(t).svg(330, 230)}
        if t["rebar"].get("hoop"):
            t["figures"]["hoops"] = column_hoops(t).svg(330, 420)
    for J in out["joints"]:
        J["figures"] = {"plan": joint_plan(J, cols[J["column"]], beams).svg(330, 260)}
    for g in out["walls"]:
        g["figures"] = wall_figures(g)


__all__ = ["beam_hoops", "column_hoops", "joint_plan", "add_figures", "INK"]
