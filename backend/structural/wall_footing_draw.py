"""Drawings of a footing under RC walls: plan of the strips with walls, columns and piles, and the cross section (see wall_footing.py)."""
from __future__ import annotations

from .footing_draw import _pile
from .member_draw import spacing
from .rc_design import BARS
from .rebar_draw import BAR, CONC, DIM, HIDDEN, INK, Fig


def outline(rects) -> list[tuple]:
    """Edges of the union of axis-parallel rectangles, joined where they continue: [(x1, y1, x2, y2)]."""
    xs, ys = sorted({v for r in rects for v in (r[0], r[2])}), sorted({v for r in rects for v in (r[1], r[3])})

    def full(i, j):
        if not (0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1):
            return False
        x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        return any(r[0] < x < r[2] and r[1] < y < r[3] for r in rects)
    out = []
    for i, x in enumerate(xs):
        run = None
        for j in range(len(ys)):
            side = full(i - 1, j) - full(i, j)
            if run and side != run[1]:
                out.append((x, run[0], x, ys[j]))
                run = None
            if side and not run:
                run = (ys[j], side)
    for j, y in enumerate(ys):
        run = None
        for i in range(len(xs)):
            side = full(i, j - 1) - full(i, j)
            if run and side != run[1]:
                out.append((run[0], y, xs[i], y))
                run = None
            if side and not run:
                run = (xs[i], side)
    return out


def wall_parts(s) -> list[tuple]:
    """Solid parts of a wall line between its openings as rectangles (x1, y1, x2, y2)."""
    e = [s["t"] / 2 if j else 0.0 for j in s["joined"]]                       # closed corners where two walls meet
    cuts = [s["a"] - e[0], *(v for g in s["gaps"] for v in g), s["b"] + e[1]]
    out = []
    for a, b in zip(cuts[::2], cuts[1::2]):
        out.append((a, s["c"] - s["t"] / 2, b, s["c"] + s["t"] / 2) if s["axis"] == 0 else (s["c"] - s["t"] / 2, a, s["c"] + s["t"] / 2, b))
    return out


def bar_texts(g: dict) -> dict:
    rb = g["rebar"]
    T, L, top = rb["T"], rb["L"], rb["top"]
    return {"T": f"{T['bar']} @ {spacing(T['s'] / 100)}", "L": f"{L['n']}-{L['bar']}", "top": f"{top['n']}-{top['bar']}" if top else ""}


def plan(g: dict, opt: dict) -> Fig:
    rects = g["rects"]
    x0, y0, x1, y1 = min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)
    m = 0.05 * max(x1 - x0, y1 - y0)
    B, c, tx = g["B"], g["cover"] / 100, bar_texts(g)
    F = Fig(f"PLAN  {g['name']}  (STRIP {B:.2f} m WIDE, {g['t']:.2f} m THICK)")
    for q, r in zip(g["segments"], rects):                                    # bars along the strip, and a few across it
        k = q["axis"]
        lo, hi = (r[0], r[2]) if k == 0 else (r[1], r[3])
        n = g["rebar"]["L"]["n"]
        for i in range(n):
            v = q["c"] - B / 2 + c + (B - 2 * c) * i / max(n - 1, 1)
            F.line(*((lo + c, v, hi - c, v) if k == 0 else (v, lo + c, v, hi - c)), w=0.35, color=BAR)
        s = g["rebar"]["T"]["s"] / 100
        u0 = q["a"] + 0.30 * (q["b"] - q["a"])
        for i in range(min(6, max(int((q["b"] - q["a"]) * 0.25 / s), 2))):
            u = u0 + i * s
            F.line(*((u, q["c"] - B / 2 + c, u, q["c"] + B / 2 - c) if k == 0 else (q["c"] - B / 2 + c, u, q["c"] + B / 2 - c, u)), w=0.5, color=BAR)
    for e in outline(rects):
        F.line(*e, w=1.0)
    for x, y in (g["piles"] or {}).get("layout", []):
        _pile(F, x, y, g["piles"]["size"], g["piles"]["shape"])
    solid = [r for q in g["segments"] for r in wall_parts(q)]
    for r in solid:
        F.rect(*r, w=0.1, color="#d9d9d9", fill="#d9d9d9")
    for e in outline(solid):
        F.line(*e, w=0.7)
    for q in g["segments"]:
        for a, b in q["gaps"]:
            mid = (a + b) / 2
            F.text(*((mid, q["c"]) if q["axis"] == 0 else (q["c"], mid)), "OPENING", size=5, color=HIDDEN, dy_pt=1.8, angle=0 if q["axis"] == 0 else 90)
    for q in g["columns"]:
        if q.get("cx"):
            F.rect(q["x"] - q["cx"] / 2, q["y"] - q["cy"] / 2, q["x"] + q["cx"] / 2, q["y"] + q["cy"] / 2, w=0.8, fill="#ffffff")
            F.hatch(q["x"] - q["cx"] / 2, q["y"] - q["cy"] / 2, q["x"] + q["cx"] / 2, q["y"] + q["cy"] / 2, max(q["cx"], q["cy"]) / 5, color=INK, w=0.35)
    k0 = min((k for k, q in enumerate(g["segments"]) if q["axis"] == 0), key=lambda k: g["segments"][k]["c"])       # the lowest line along x
    s0, r0 = g["segments"][k0], rects[k0]
    us = s0["a"] + 0.68 * (s0["b"] - s0["a"])
    for v, w in ((r0[1], -1), (r0[3], 1)):
        F.line(us, v + w * 0.3 * m, us, v + w * 1.3 * m, w=0.9)
        F.text(us, v + w * 1.3 * m, "A", size=8, bold=True, dy_pt=8 if w < 0 else -2)
    ub, ul = s0["a"] + 0.30 * (s0["b"] - s0["a"]), s0["a"] + 0.60 * (s0["b"] - s0["a"])
    F.leader(ub, r0[1] + c + 0.02, ub, y0 - (2.3 if g['piles'] else 1.3) * m, f"{tx['T']} (BOTTOM, ACROSS)", size=6, color=BAR, anchor="middle", dy_pt=6)
    F.leader(ul, r0[1] + c, ul, y0 - (3.3 if g['piles'] else 2.3) * m, f"{tx['L']} (BOTTOM, ALONG" + (f"; {tx['top']} TOP" if tx["top"] else "") + ")", size=6, color=BAR, anchor="middle", dy_pt=6)
    F.dim(x0, y0, x1, y0, f"{(x1 - x0) * 1000:.0f}", off=-(4.6 if g["piles"] else 3.7) * m)
    F.dim(x1, r0[1], x1, r0[3], f"{B * 1000:.0f}", off=-0.8 * m, size=6)
    if y1 - y0 > B + 1e-3:
        F.dim(x0, y0, x0, y1, f"{(y1 - y0) * 1000:.0f}", off=1.6 * m)
    if g["piles"]:
        row = sorted({round(p[0], 3) for p in g["piles"]["layout"] if abs(p[1] - s0["c"]) < B / 2})
        for a, b in zip(row, row[1:]):
            F.dim(a, y0, b, y0, f"{(b - a) * 1000:.0f}", off=-1.1 * m, size=5)
    return F


def section(g: dict, opt: dict) -> Fig:
    B, t, c, tw, rb = g["B"], g["t"], g["cover"] / 100, g["segments"][0]["t"], g["rebar"]
    T, L, top, tx = rb["T"], rb["L"], rb["top"], bar_texts(g)
    dT, dL = BARS[T["bar"]][0] / 100, BARS[L["bar"]][0] / 100
    lean = opt.get("lean", 0.05)
    F = Fig(f"SECTION A-A  {g['name']}")
    if g["piles"]:
        size, off = g["piles"]["size"], sorted({round(p[1] - g["segments"][0]["c"], 3) for p in g["piles"]["layout"] if abs(p[1] - g["segments"][0]["c"]) < B / 2})
        for x in off:
            a, b, z = x - size / 2, x + size / 2, -lean - 0.45
            F.poly([(a, z), (a, 0.05), (b, 0.05), (b, z)], w=0.6, color=CONC, closed=False)
            F.poly([(a - 0.03, z), (x - size / 6, z + 0.04), (x + size / 6, z - 0.04), (b + 0.03, z)], w=0.4, color=CONC, closed=False)
        F.text(max(off[-1] + size / 2, B / 2) + 0.04, -lean - 0.32, f"PILE {g['piles']['shape'].upper()} {size * 1000:.0f} mm", size=5.5, anchor="start", color=HIDDEN)
    if lean > 0:
        F.rect(-B / 2 - 0.05, -lean, B / 2 + 0.05, 0, w=0.4, color=HIDDEN)
        F.text(-B / 2 - 0.05, -lean / 2, f"LEAN CONCRETE {lean * 1000:.0f} ", size=5, anchor="end", color=HIDDEN, dy_pt=0)
        F.text(-B / 2 - 0.05, -lean / 2, "(PRACTICE) ", size=5, anchor="end", color=HIDDEN, dy_pt=6)
    F.rect(-B / 2, 0, B / 2, t, w=1.0)
    h = max(0.45, 0.5 * B)
    F.poly([(-tw / 2, t + h), (-tw / 2, t), (tw / 2, t), (tw / 2, t + h)], w=0.9, closed=False)
    F.poly([(-tw / 2 - 0.03, t + h), (-tw / 6, t + h + 0.03), (tw / 6, t + h - 0.03), (tw / 2 + 0.03, t + h)], w=0.4, closed=False)
    zT, zL, xa = c + dT / 2, c + dT + dL / 2, B / 2 - c
    leg = min(12 * dT, t - 2 * c)
    F.poly([(-xa, zT + leg), (-xa, zT), (xa, zT), (xa, zT + leg)] if T["hook"] else [(-xa, zT), (xa, zT)], w=1.1, color=BAR, closed=False)
    for i in range(L["n"]):
        F.dot(-xa + 2 * xa * i / max(L["n"] - 1, 1), zL, size_pt=2.6)
    if top:
        for i in range(top["n"]):
            F.dot(-xa + 2 * xa * i / max(top["n"] - 1, 1), t - c, size_pt=2.6)
        F.leader(-xa + 2 * xa / max(top["n"] - 1, 1), t - c, -B / 2 - 0.06 * B, t + 0.45 * h, f"{tx['top']} (TOP)", size=6, color=BAR, anchor="end")
    wb = rb.get("wall")
    if wb:                                                                   # wall bars with a 90 degree bend on the mat
        db, z0 = BARS[wb["v"]][0] / 100, zL + dL / 2 + BARS[wb["v"]][0] / 200
        xs = [(-1, tw / 2 - (wb["cover"] + BARS[wb["v"]][0] / 2) / 100), (1, tw / 2 - (wb["cover"] + BARS[wb["v"]][0] / 2) / 100)] if wb["layers"] == 2 else [(1, 0.0)]
        for sg, x in xs:
            F.poly([(sg * x, t + h - 0.04), (sg * x, z0), (sg * (x + max(12 * db, 0.15)), z0)], w=0.9, color=BAR, closed=False)
        F.leader(xs[-1][1], t + 0.55 * h, B / 2 + 0.05 * B, t + 0.75 * h, f"WALL BARS {wb['v']} @ {spacing(wb['s'] / 100)}", size=5.5, color=BAR)
        F.text(B / 2 + 0.05 * B, t + 0.75 * h, "90° BEND ON THE MAT", size=5.5, color=BAR, anchor="start", dy_pt=5.5)
    F.leader(0.30 * B, zT, B / 2 + 0.07 * B, -0.08 - lean, tx["T"] + (" 90° HOOKS" if T["hook"] else ""), size=6, color=BAR)
    F.leader(-xa + (2 * xa / max(L["n"] - 1, 1) if L["n"] > 2 else 0), zL, -B / 2 - 0.06 * B, t * 0.75, f"{tx['L']} (ALONG)", size=6, color=BAR, anchor="end")
    F.dim(B / 2, 0, B / 2, t, f"{t * 1000:.0f}", off=-0.08 * B)
    F.dim(-tw / 2, t, tw / 2, t, f"{tw * 1000:.0f}", off=h + 0.06)
    F.dim(-B / 2, 0, B / 2, 0, f"{B * 1000:.0f}", off=-(lean + 0.08 + (0.5 if g["piles"] else 0.0)))
    F.text(0.30 * B, 0.62 * t, f"COVER {g['cover'] * 10:.0f}", size=5, color=DIM)
    return F


def wall_footing_figs(g: dict, opt: dict) -> dict:
    return {"plan": plan(g, opt), "section": section(g, opt)}


def wall_footing_figures(g: dict, opt: dict) -> dict:
    """SVG strings of plan and section; none when nothing was designed."""
    if not g.get("rebar"):
        return {}
    f = wall_footing_figs(g, opt)
    return {"plan": f["plan"].svg(430, f["plan"].fit_height(430, 380)), "section": f["section"].svg(430, 260)}


__all__ = ["wall_footing_figs", "wall_footing_figures", "outline", "wall_parts", "bar_texts"]
