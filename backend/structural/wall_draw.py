"""Reinforcement drawings of a designed RC wall type: elevation of one storey and horizontal section (see wall_design.py)."""
from __future__ import annotations

import math

from .member_draw import TIE, spacing
from .rc_design import BARS
from .rebar_draw import BAR, CONC, HIDDEN, INK, Fig


def _v_positions(g: dict) -> tuple[list[float], list[float]]:
    """(end bars, other vertical bars) along the wall from its left end, m: the positions of the design."""
    from .wall_design import _bar_columns
    rb = g["rebar"]
    e = rb["ends"]
    x, _, n = _bar_columns(g["lw"] * 100, rb["layers"], (rb["v"]["bar"], rb["v"]["s"]), (e["n"], e["bar"]) if e else None, rb["cover"], BARS[rb["h"]["bar"]][0])
    k = len(x) - n
    ends, mids = sorted(v / 100 for v in x[:k]), sorted(v / 100 for v in x[k:])
    for z in (g.get("boundary") or {}).get("zones") or []:                       # the bars of a boundary element take the place of the others there
        xs = [v if z["end"] == 0 else g["lw"] - v for v in z["x"]]
        lim = z["len"] + (z["column"] or 0.0) / 2
        inside = (lambda v: v <= lim + 1e-6) if z["end"] == 0 else (lambda v: v >= g["lw"] - lim - 1e-6)
        ends, mids = sorted([v for v in ends if not inside(v)] + xs), [v for v in mids if not inside(v)]
    return ends, mids


def end_text(g: dict) -> str:
    e = g["rebar"]["ends"]
    return "" if not e else f"{e['n']}-{e['bar']} EACH END" + (f", TIES {e['tie']['bar']} @ {spacing(e['tie']['s'] / 100)}" if e.get("tie") else "")


def _column(g: dict, k: int) -> tuple[float, float]:
    """(size along the wall, size across) of the column at an end; an assumed square where the design does not know it."""
    q = ((g.get("special") or {}).get("cols") or [None, None])[k]
    return (q["hc"], q["bc"]) if q else (0.3, 0.3)


def _zone(g: dict, q: dict) -> tuple[float, float]:
    """(from, to) of a boundary element along the wall, m."""
    o = (q["column"] or 0.0) / 2
    return (o, o + q["len"]) if q["end"] == 0 else (g["lw"] - o - q["len"], g["lw"] - o)


def zone_text(g: dict) -> str:
    """'14-DB25 EACH END, HOOPS DB10 @ 0.05 + CROSSTIES' of the boundary elements."""
    z = (g.get("boundary") or {}).get("zones") or []
    if not z:
        return ""
    q = z[0]
    where = "EACH END" if len(z) == 2 else "AT ONE END"
    return f"{q['n']}-{q['bar']} {where}, HOOPS {q['hoop']['bar']} @ {spacing(q['hoop']['s'])}" + (" + CROSSTIES" if len(q["x"]) > 2 else "")


def layer_text(g: dict) -> str:
    return "EACH FACE" if g["rebar"]["layers"] == 2 else "ONE LAYER, CENTRED"


def elevation(g: dict) -> Fig:
    lw, H, rb = g["lw"], g["H"], g["rebar"]
    v, h = rb["v"], rb["h"]
    lap = rb["length"][v["bar"]]["lap"] / 100
    F = Fig(f"WALL {g['name']}  ({lw:.2f} x {H:.2f} m, t = {g['t'] * 1000:.0f} mm)")
    m = 0.06 * max(lw, H)
    F.rect(0, 0, lw, H, w=1.1)
    ends, mids = _v_positions(g)
    for x in mids:
        F.line(x, 0, x, H + lap, w=0.4, color=BAR)
    for x in ends:
        F.line(x, 0, x, H + lap, w=1.0, color=BAR)
    n = max(int(H * 100 / h["s"]), 1)
    zs = [(H - (n - 1) * h["s"] / 100) / 2 + k * h["s"] / 100 for k in range(n)]
    for z in zs:
        F.line(rb["cover"] / 100, z, lw - rb["cover"] / 100, z, w=0.4, color=TIE)
    for z, t in ((0, "FOOTING / FLOOR BELOW"), (H, "FLOOR ABOVE")):
        F.line(-m, z, lw + m, z, w=0.8, color=INK)
        F.text(lw + 1.2 * m, z, t, size=5, anchor="start", color=HIDDEN, dy_pt=1.8)
    for k, end in enumerate(g["ends"]):                       # the column at the end is not part of the wall
        if end == "column":
            x, w = 0 if k == 0 else lw, _column(g, k)[0] / 2
            F.rect(x - w, 0, x + w, H, w=0.5, color=CONC, dash=(3, 2))
    zones = (g.get("boundary") or {}).get("zones") or []
    for q in zones:                                           # hoops of the boundary elements
        a, b = _zone(g, q)
        s = q["hoop"]["s"]
        for i in range(max(int((H - 0.05) / s), 0) + 1):
            F.line(a, 0.05 + i * s, b, 0.05 + i * s, w=0.55, color=TIE)
        F.dim(a, 0, b, 0, f"{q['len'] * 1000:.0f}", off=-1.0 * m, size=5.5)
    xm = min(mids, key=lambda x: abs(x - 0.62 * lw)) if mids else lw / 2
    F.leader(xm, H * 0.70, lw + m, H * 0.78, f"VERT. {v['bar']} @ {spacing(v['s'] / 100)}", size=6, color=BAR)
    F.text(lw + m, H * 0.78, layer_text(g), size=5.5, anchor="start", color=BAR, dy_pt=6)
    zm = min(zs, key=lambda z: abs(z - 0.45 * H))
    F.leader(lw * 0.85, zm, lw + m, H * 0.50, f"HORIZ. {h['bar']} @ {spacing(h['s'] / 100)}", size=6, color=TIE)
    F.text(lw + m, H * 0.50, layer_text(g), size=5.5, anchor="start", color=TIE, dy_pt=6)
    if zones:
        q = zones[-1]
        F.leader(_zone(g, q)[0] + 0.6 * q["len"], H * 0.20, lw + m, H * 0.26, zone_text(g).split(", HOOPS")[0], size=6, color=BAR)
        F.text(lw + m, H * 0.26, "HOOPS" + zone_text(g).split(", HOOPS")[1], size=5.5, anchor="start", color=TIE, dy_pt=6)
        F.text(lw + m, H * 0.26, "END TIES (5.2.11.6.5)" if q["tied"] else "BOUNDARY ELEMENT (5.2.11.6.4)", size=5.5, anchor="start", color=INK, dy_pt=12.5)
    elif ends:
        F.leader(ends[-1], H * 0.22, lw + m, H * 0.24, end_text(g).split(", TIES")[0], size=6, color=BAR)
        if rb["ends"].get("tie"):
            F.text(lw + m, H * 0.24, "TIES" + end_text(g).split(", TIES")[1], size=5.5, anchor="start", color=TIE, dy_pt=6)
    F.dim(0, H, lw, H, f"{lw * 1000:.0f}", off=lap + 0.03 * max(lw, H))
    F.dim(0, 0, 0, H, f"{H * 1000:.0f}", off=1.4 * m)
    F.dim(0, H, 0, H + lap, f"LAP {math.ceil(lap * 100 - 1e-6) * 10}", off=1.4 * m, size=5.5)
    return F


def section(g: dict) -> Fig:
    """Horizontal section; a wall longer than 2.4 m is cut in the middle (its right part follows the same bars)."""
    lw, t, rb = g["lw"], g["t"], g["rebar"]
    c = rb["cover"] / 100
    dh, dv = BARS[rb["h"]["bar"]][0] / 100, BARS[rb["v"]["bar"]][0] / 100
    show = min(lw, max(1.6, 8 * t))
    cutx = show < lw - 1e-6
    F = Fig(f"SECTION OF {g['name']}" + ("  (ONE END)" if cutx else ""))
    if cutx:
        F.poly([(show, 0), (0, 0), (0, t), (show, t)], w=1.1, closed=False)
        F.poly([(show, -0.05), (show, t * 0.35), (show + 0.03, t * 0.42), (show - 0.03, t * 0.58), (show, t * 0.65), (show, t + 0.05)], w=0.4, closed=False)
    else:
        F.rect(0, 0, show, t, w=1.1)
    ends, mids = _v_positions(g)
    two = rb["layers"] == 2
    leg = min(12 * dh, (t - 2 * c) * 0.9) if two else 0.0
    ys = [c + dh / 2, t - c - dh / 2] if two else [t / 2 + (dv + dh) / 2]
    x1 = show if cutx else show - c
    for y in ys:
        s = 1 if y < t / 2 else -1
        pts = [(c + dh / 2, y + s * leg), (c + dh / 2, y), (x1, y)]
        if not cutx:
            pts.append((x1, y + s * leg))
        F.poly(pts if two else pts[1:3], w=0.9, color=TIE, closed=False)
    yv = [c + dh + dv / 2, t - c - dh - dv / 2] if two else [t / 2]
    for x in mids:
        if x <= show:
            for y in yv:
                F.circle(x, y, max(dv, 0.012) / 2, w=0.3, color=BAR, fill=BAR)
    e = rb["ends"]
    zones = (g.get("boundary") or {}).get("zones") or []
    if zones:                                                                     # boundary elements: hoop, crossties at every pair of bars
        for q in zones:
            a, b = _zone(g, q)
            if a > show:
                continue
            db, dt = BARS[q["bar"]][0] / 100, BARS[q["hoop"]["bar"]][0] / 100
            a, b = (a + c if q["column"] is None and q["end"] == 0 else a + 0.01), (b - c if q["column"] is None and q["end"] == 1 else b - 0.01)
            F.rect(a + dt / 2, c + dt / 2, b - dt / 2, t - c - dt / 2, w=1.1, color=TIE)
            for v in q["x"]:
                x = v if q["end"] == 0 else lw - v
                if len(q["x"]) > 2 and q["x"][0] < v < q["x"][-1]:
                    F.line(x + (db + dt) / 2, c + dt / 2, x + (db + dt) / 2, t - c - dt / 2, w=0.9, color=TIE)
                for y in (c + dt + db / 2, t - c - dt - db / 2):
                    F.circle(x, y, db / 2, w=0.3, color=BAR, fill=BAR)
            F.dim(_zone(g, q)[0], 0, _zone(g, q)[1], 0, f"{q['len'] * 1000:.0f}", off=-0.10, size=6)
        x = _zone(g, zones[0])[0] + 0.5 * zones[0]["len"] if zones[0]["end"] == 0 else show * 0.2
        F.leader(x, c + 0.02, 0.0, -0.24, zone_text(g), size=6, color=BAR, anchor="start", dy_pt=12)
    if e and not zones:
        db = BARS[e["bar"]][0] / 100
        y2 = [c + dh + db / 2, t - c - dh - db / 2] if two or t >= 0.15 - 1e-9 else [t / 2]
        xs = [x for x in ends if x <= show]
        for x in xs:
            for y in y2:
                F.circle(x, y, db / 2, w=0.3, color=BAR, fill=BAR)
        if e.get("tie") and len(xs) >= e["cols"]:
            a, b = xs[0], xs[e["cols"] - 1]
            o = db / 2 + 0.004
            F.rect(a - o, y2[0] - o, b + o, y2[-1] + o, w=0.8, color=TIE)
    for k, end in enumerate(g["ends"][:1 if cutx else 2]):
        if end == "column":
            x, (wx, wy) = 0 if k == 0 else show, _column(g, k)
            F.rect(x - wx / 2, t / 2 - wy / 2, x + wx / 2, t / 2 + wy / 2, w=0.6, color=CONC, dash=(3, 2))
            F.text(x, t / 2 + wy / 2, "COLUMN", size=5, color=HIDDEN, dy_pt=-3)
    xi = [x for x in mids if x <= show] or [show / 2]
    F.leader(xi[len(xi) // 2], yv[-1], show * 0.55, t + 0.16, f"VERT. {rb['v']['bar']} @ {spacing(rb['v']['s'] / 100)} {layer_text(g)}", size=6, color=BAR)
    F.leader(show * 0.72, ys[0], show * 0.55, -0.16, f"HORIZ. {rb['h']['bar']} @ {spacing(rb['h']['s'] / 100)} {layer_text(g)}", size=6, color=TIE, dy_pt=5)
    if e and not zones:
        F.leader(ends[0], c + dh + BARS[e["bar"]][0] / 200, 0.0, -0.16, end_text(g), size=6, color=BAR, anchor="start", dy_pt=12)
    F.dim(0, 0, 0, t, f"{t * 1000:.0f}", off=0.22)
    F.text(show, t, f"COVER {rb['cover'] * 10:.0f}", size=5, anchor="end", dy_pt=-3, color=HIDDEN)
    return F


def wall_figs(g: dict) -> dict:
    return {"elevation": elevation(g), "section": section(g)}


def wall_figures(g: dict) -> dict:
    f = wall_figs(g)
    return {"elevation": f["elevation"].svg(430, 330), "section": f["section"].svg(430, 190)}


__all__ = ["wall_figs", "wall_figures", "end_text", "layer_text", "zone_text"]
