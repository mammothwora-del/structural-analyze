"""Reinforcement detail drawings of a designed footing type: plan and section A-A (see footing_design.py)."""
from __future__ import annotations

import math

from .member_draw import spacing
from .rc_design import BARS
from .rebar_draw import BAR, CONC, DIM, HIDDEN, INK, Fig


def _pile(F: Fig, x, y, size, shape, dash=(2, 1.5)):
    r = size / 2
    if shape == "hexagon":
        R = r / math.cos(math.pi / 6)            # size = across flats
        F.poly([(x + R * math.cos(math.pi / 3 * k), y + R * math.sin(math.pi / 3 * k)) for k in range(6)],
               w=0.5, color=HIDDEN, dash=dash)
    elif shape == "round":
        F.circle(x, y, r, color=HIDDEN, dash=dash)
    else:
        F.rect(x - r, y - r, x + r, y + r, w=0.5, color=HIDDEN, dash=dash)


def _positions(n, half, cover):
    a = half - cover
    return [0.0] if n <= 1 else [-a + 2 * a * k / (n - 1) for k in range(n)]


def plan(g: dict, opt: dict, shape: str = "hexagon") -> Fig:
    B, L = g["B"], g["L"]
    c = g["cover"] / 100
    col = g["column"]
    rx, ry = g["rebar"]["x"], g["rebar"]["y"]
    F = Fig(f"PLAN  {g['name']}  ({B:.2f} x {L:.2f} x {g['t']:.2f} m)")
    F.rect(-B / 2, -L / 2, B / 2, L / 2, w=1.0)
    for y in _positions(ry["n"], B / 2, c):            # bars along Y, laid across X (upper layer)
        F.line(y, -L / 2 + c, y, L / 2 - c, w=0.45, color=BAR)
    for y in _positions(rx["n"], L / 2, c):            # bars along X, bottom layer
        F.line(-B / 2 + c, y, B / 2 - c, y, w=0.45, color=BAR)
    if g.get("piles"):
        for x, y in g["piles"]["layout"]:
            _pile(F, x, y, g["piles"]["size"], shape)
    c1, c2 = col["c1"], col["c2"]
    if col["kind"] == "steel":
        F.rect(-c1 / 2, -c2 / 2, c1 / 2, c2 / 2, w=0.7, fill="#ffffff")
        F.text(0, -c2 / 2, "BASE PLATE", size=5.5, dy_pt=8)
    else:
        F.rect(-c1 / 2, -c2 / 2, c1 / 2, c2 / 2, w=0.8, fill="#ffffff")
        F.hatch(-c1 / 2, -c2 / 2, c1 / 2, c2 / 2, max(c1, c2) / 6, color=INK, w=0.35)
    # section mark A-A along X
    e = 0.10 * max(B, L)
    F.line(-B / 2 - e, 0, -B / 2 - 0.02 * max(B, L), 0, w=0.9, color=INK)
    F.line(B / 2 + 0.02 * max(B, L), 0, B / 2 + e, 0, w=0.9, color=INK)
    F.text(-B / 2 - e, 0, "A", size=8, dy_pt=-3, bold=True, anchor="start")
    F.text(B / 2 + e, 0, "A", size=8, dy_pt=-3, bold=True, anchor="end")
    # bar labels
    ylab = _positions(rx["n"], L / 2, c)[-1]
    F.leader(B / 4, ylab, B / 2 + 0.06 * B, L / 2 + 0.10 * L,
             f"{rx['n']}-{rx['bar']} @ {spacing(rx['s'] / 100)} (BOTTOM, ALONG X)", size=6, color=BAR, dy_pt=-3)
    xlab = _positions(ry["n"], B / 2, c)[0]
    F.leader(xlab, -L / 2 + c, -B / 2 + 0.03 * B, -L / 2 - 0.12 * L,
             f"{ry['n']}-{ry['bar']} @ {spacing(ry['s'] / 100)} (BOTTOM, ALONG Y)", size=6, color=BAR, anchor="start", dy_pt=6)
    F.dim(-B / 2, -L / 2, B / 2, -L / 2, f"{B * 1000:.0f}", off=-0.22 * max(B, L))
    F.dim(-B / 2, L / 2, -B / 2, -L / 2, f"{L * 1000:.0f}", off=-0.20 * max(B, L))
    if g.get("piles"):                                 # edge, pile centres, edge: along X on top, along Y on the right
        xs = [-B / 2, *sorted({round(x, 4) for x, _ in g["piles"]["layout"]}), B / 2]
        ys = [-L / 2, *sorted({round(y, 4) for _, y in g["piles"]["layout"]}), L / 2]
        for a, b in zip(xs, xs[1:]):
            F.dim(a, L / 2, b, L / 2, f"{(b - a) * 1000:.0f}", off=0.06 * max(B, L), size=5.5)
        for a, b in zip(ys, ys[1:]):
            F.dim(B / 2, a, B / 2, b, f"{(b - a) * 1000:.0f}", off=-0.17 * max(B, L), size=5.5)
    return F


def section(g: dict, opt: dict, shape: str = "hexagon") -> Fig:
    B, t = g["B"], g["t"]
    c = g["cover"] / 100
    col = g["column"]
    rx, ry = g["rebar"]["x"], g["rebar"]["y"]
    dbx, dby = BARS[rx["bar"]][0] / 100, BARS[ry["bar"]][0] / 100
    F = Fig(f"SECTION A-A  {g['name']}")
    lean = opt.get("lean", 0.05)
    # piles below
    if g.get("piles"):
        emb = opt.get("pile_embed", 0.05)
        size = g["piles"]["size"]
        for x in sorted({round(x, 4) for x, _ in g["piles"]["layout"]}):
            F.poly([(x - size / 2, -lean - 0.7), (x - size / 2, emb), (x + size / 2, emb), (x + size / 2, -lean - 0.7)],
                   w=0.6, color=CONC, closed=False)
            # break line
            F.poly([(x - size / 2 - 0.03, -lean - 0.7), (x - size / 6, -lean - 0.66), (x + size / 6, -lean - 0.74),
                    (x + size / 2 + 0.03, -lean - 0.7)], w=0.4, color=CONC, closed=False)
        F.text(max(max(x for x, _ in g["piles"]["layout"]) + size / 2, B / 2) + 0.03, -lean - 0.45,
               f"PILE {shape.upper()} {size * 1000:.0f} mm", size=5.5, anchor="start", color=HIDDEN)
    if lean > 0:
        F.rect(-B / 2 - 0.05, -lean, B / 2 + 0.05, 0, w=0.4, color=HIDDEN)
        F.text(-B / 2 - 0.05, -lean / 2, f"LEAN CONCRETE {lean * 1000:.0f} (PRACTICE) ", size=5, anchor="end", color=HIDDEN,
               dy_pt=1.8)
    F.rect(-B / 2, 0, B / 2, t, w=1.0, color=INK)
    # column stub
    c1 = col["c1"]
    hcol = max(0.5, 1.2 * c1)
    if col["kind"] == "steel":
        tp = 0.02
        grout = 0.025
        F.rect(-c1 / 2, t + grout, c1 / 2, t + grout + tp, w=0.6, fill="#dddddd")
        F.rect(-c1 / 4, t + grout + tp, c1 / 4, t + grout + tp + hcol, w=0.6)
        F.text(c1 / 2 + 0.04, t + grout + tp, "BASE PLATE, SYMBOL ONLY: SEE THE CONNECTION DESIGN", size=5.5, anchor="start",
               dy_pt=1.5)
    else:
        F.poly([(-c1 / 2, t + hcol), (-c1 / 2, t), (c1 / 2, t), (c1 / 2, t + hcol)], w=0.9, closed=False)
        F.poly([(-c1 / 2 - 0.03, t + hcol), (-c1 / 6, t + hcol + 0.04), (c1 / 6, t + hcol - 0.04), (c1 / 2 + 0.03, t + hcol)],
               w=0.4, closed=False)
    # bottom bars along X (in the plane of the section)
    zx = c + dbx / 2
    leg = min(rx.get("hook_leg", 12 * dbx * 100) / 100, t - 2 * c)
    xa = B / 2 - c
    if rx.get("hook"):
        F.poly([(-xa, zx + leg), (-xa, zx), (xa, zx), (xa, zx + leg)], w=1.1, color=BAR, closed=False)
    else:
        F.line(-xa, zx, xa, zx, w=1.1, color=BAR)
    # bars along Y cut by the section
    zy = c + dbx + dby / 2
    for x in _positions(ry["n"], B / 2, c):
        F.dot(x, zy, size_pt=2.6)
    # column bars (dowels) with a 90-degree bend on the bottom mat
    dw = g["rebar"].get("dowels")
    if col["kind"] in ("rc", "pedestal"):
        z0 = c + dbx + dby + 0.01
        inset = 0.04 + 0.01 + 0.008
        nm = (dw or {}).get("bar") or "DB16"
        dbd = BARS[nm][0] / 100
        for sgn in (-1, 1):
            xb = sgn * (c1 / 2 - inset)
            F.poly([(xb, t + hcol - 0.05), (xb, z0), (xb + sgn * 12 * dbd, z0)], w=0.9, color=BAR, closed=False)
        # ties in the footing (practice: 2-3 ties to hold the dowels)
        for z in (t - 0.08, t - 0.08 - min(0.15, (t - z0) / 2)):
            if z > z0 + 0.05:
                F.line(-c1 / 2 + inset, z, c1 / 2 - inset, z, w=0.5, color=BAR)
        lab = (f"{dw['n']}-{dw['bar']} COLUMN BARS, 90° BEND ON THE MAT" if dw and dw.get("bar")
               else "COLUMN BARS DOWN TO THE MAT, 90° BEND (SIZE FROM COLUMN DESIGN)")
        F.leader(c1 / 2 - inset, t + hcol * 0.55, c1 / 2 + 0.12 * B, t + hcol * 0.85, lab, size=5.5, color=BAR)
    # labels and dimensions
    F.leader(B / 2 - 0.2 * B, zx, B / 2 + 0.07 * B, -0.10 - lean,
             f"{rx['n']}-{rx['bar']} @ {spacing(rx['s'] / 100)}" + (" 90° HOOKS" if rx.get("hook") else ""), size=6, color=BAR)
    F.leader(_positions(ry["n"], B / 2, c)[1] if ry["n"] > 1 else 0.0, zy, -B / 2 - 0.02 * B, t + 0.10,
             f"{ry['n']}-{ry['bar']} @ {spacing(ry['s'] / 100)}", size=6, color=BAR, anchor="end")
    F.dim(B / 2, 0, B / 2, t, f"{t * 1000:.0f}", off=-0.10 * B)
    F.dim(-B / 2, 0, B / 2, 0, f"{B * 1000:.0f}", off=-(lean + 0.08 + (0.75 if g.get("piles") else 0.0)))
    F.text(0.24 * B, zx, f"COVER {g['cover'] * 10:.0f}", size=5, anchor="start", color=DIM, dy_pt=-9)
    return F


def footing_figs(g: dict, opt: dict, shape: str = "hexagon") -> dict:
    return {"plan": plan(g, opt, shape), "section": section(g, opt, shape)}


def footing_figures(g: dict, opt: dict, shape: str = "hexagon") -> dict:
    """SVG strings of the plan and section."""
    if not g.get("rebar") or "x" not in g["rebar"]:
        return {}
    f = footing_figs(g, opt, shape)
    return {"plan": f["plan"].svg(420, 330), "section": f["section"].svg(420, 300)}


__all__ = ["footing_figs", "footing_figures"]
