"""Reinforcement detail drawings of a designed slab type: plan and section A-A (see slab_design.py)."""
from __future__ import annotations

from .rc_design import BARS
from .member_draw import spacing
from .rebar_draw import BAR, CONC, DIM, HIDDEN, INK, Fig


def _axes(g):
    """(drawing-x axis index in panel coordinates, spans along drawing x and y)."""
    sa = g["short_axis"]
    if g["kind"] == "cantilever":
        sup = next(e for e in g["edges"] if e["supported"])
        ax = sup["axis"]
    else:
        ax = g.get("main_axis", sa)
    a_b = (g["S"], g["L"]) if sa == 0 else (g["L"], g["S"])      # spans along panel u, v
    return ax, a_b[ax], a_b[1 - ax]


def _tag(g, ax):
    return "S" if ax == g["short_axis"] else "L"


def _edge(g, ax, end):
    """Edge whose normal is panel axis ``ax`` at the start (0) or end (1)."""
    for e in g["edges"]:
        if e["axis"] == ax and ((e["pos"] == 0) == (end == 0)):
            return e
    return None


def _xs(n_len, s, c):
    out, x = [], c
    while x <= n_len - c + 1e-9:
        out.append(x)
        x += s
    return out


TOP = "#1d6fb8"


def _spread(F, a, b, at, along_x, color):
    """Distribution line: the range over which a bar repeats, with end ticks."""
    if along_x:
        F.line(a, at, b, at, w=0.3, color=color)
        for v in (a, b):
            F.circle(v, at, 0.025, w=0.4, color=color)
    else:
        F.line(at, a, at, b, w=0.3, color=color)
        for v in (a, b):
            F.circle(at, v, 0.025, w=0.4, color=color)


def plan(g: dict) -> Fig:
    """Plan with one representative bar of each set (the usual way bars are shown on slab plans)."""
    ax, Dx, Dy = _axes(g)
    c = g["cover"] / 100
    rb = g["rebar"]
    tx, ty = _tag(g, ax), _tag(g, 1 - ax)
    F = Fig(f"PLAN  {g['name']}  ({g['S']:.2f} x {g['L']:.2f} m, t = {g['t'] * 1000:.0f} mm, {g['kind'].upper()})")
    F.rect(0, 0, Dx, Dy, w=0.9)
    ends = {}
    for eax, end in ((ax, 0), (ax, 1), (1 - ax, 0), (1 - ax, 1)):
        e = _edge(g, eax, end)
        ends[(eax, end)] = e
        if not e or not e["supported"]:
            continue
        hw = e["bw"] / 2
        if eax == ax:
            x0 = 0 if end == 0 else Dx
            F.line(x0 - hw, -hw, x0 - hw, Dy + hw, w=0.4, color=HIDDEN, dash=(3, 2))
            F.line(x0 + hw, -hw, x0 + hw, Dy + hw, w=0.4, color=HIDDEN, dash=(3, 2))
        else:
            y0 = 0 if end == 0 else Dy
            F.line(-hw, y0 - hw, Dx + hw, y0 - hw, w=0.4, color=HIDDEN, dash=(3, 2))
            F.line(-hw, y0 + hw, Dx + hw, y0 + hw, w=0.4, color=HIDDEN, dash=(3, 2))
    off = 0.04 * max(Dx, Dy)
    for (eax, end), e in ends.items():
        txt = "FREE" if not e or not e["supported"] else ("CONT." if e["continuous"] else "DISC.")
        if eax == ax:
            F.text(-off - 0.15 if end == 0 else Dx + off + 0.15, Dy / 2, txt, size=5.5, color=DIM, angle=90)
        else:
            F.text(Dx / 2, -off - 0.12 if end == 0 else Dy + off + 0.12, txt, size=5.5, color=DIM)
    # bottom bars: one bar of each direction + its distribution line
    bx, by = rb[f"{tx}_bot"], rb[f"{ty}_bot"]
    yb = 0.42 * Dy
    F.line(c, yb, Dx - c, yb, w=1.1, color=BAR)
    _spread(F, c, Dy - c, 0.62 * Dx, False, BAR)
    F.text(0.98 * Dx, yb, f"BOTTOM {bx['bar']} @ {spacing(bx['s'] / 100)}", size=6, color=BAR, anchor="end", dy_pt=-2)
    xb = 0.40 * Dx
    F.line(xb, c, xb, Dy - c, w=1.1, color=BAR)
    _spread(F, c, Dx - c, 0.62 * Dy, True, BAR)
    F.text(xb, 0.76 * Dy, f"BOTTOM {by['bar']} @ {spacing(by['s'] / 100)}", size=6, color=BAR, angle=90, dy_pt=-3)
    # top bars at supported edges: one bar per edge, with its length past the support face
    pos = {(ax, 0): 0.20, (ax, 1): 0.78, (1 - ax, 0): 0.80, (1 - ax, 1): 0.18}
    for (eax, end), e in ends.items():
        if not e or not e["supported"]:
            continue
        tb = rb[f"{_tag(g, eax)}_top"]
        hw = e["bw"] / 2
        span = Dx if eax == ax else Dy
        faces = g["faces"][eax]
        ln = span - faces[0] - faces[1]
        cant = g["kind"] == "cantilever"
        ext = (span - c) if cant else hw + g["top_ext"] * ln
        sgn = 1 if end == 0 else -1
        e0 = 0 if end == 0 else span
        back = e0 - sgn * (hw + (0.25 if e["continuous"] else -0.04))
        tip = e0 + sgn * ext
        q = pos[(eax, end)] * (Dy if eax == ax else Dx)
        label = f"TOP {tb['bar']} @ {spacing(tb['s'] / 100)}"
        if eax == ax:
            F.line(back, q, tip, q, w=1.1, color=TOP)
            if not e["continuous"]:
                F.line(back, q - 0.06, back, q + 0.06, w=1.1, color=TOP)
            F.text((e0 + tip) / 2, q, label, size=6, color=TOP, dy_pt=-2.5)
            F.dim(e0, q, tip, q, f"{ext * 1000:.0f}", off=-0.18 * sgn, size=5.5)
        else:
            F.line(q, back, q, tip, w=1.1, color=TOP)
            if not e["continuous"]:
                F.line(q - 0.06, back, q + 0.06, back, w=1.1, color=TOP)
            F.text(q, (e0 + tip) / 2, label, size=6, color=TOP, angle=90, dy_pt=-3)
            F.dim(q, e0, q, tip, f"{ext * 1000:.0f}", off=0.18 * sgn, size=5.5)
    m = off + 0.45
    ya = 0.57 * Dy                                     # cut line of section A-A (along drawing x)
    F.line(-m - 0.25, ya, -m, ya, w=0.9)
    F.line(Dx + m, ya, Dx + m + 0.25, ya, w=0.9)
    F.text(-m - 0.25, ya, "A", size=8, bold=True, anchor="end", dy_pt=3)
    F.text(Dx + m + 0.25, ya, "A", size=8, bold=True, anchor="start", dy_pt=3)
    F.dim(0, 0, Dx, 0, f"{Dx * 1000:.0f}", off=-(off + 0.45))
    F.dim(0, Dy, 0, 0, f"{Dy * 1000:.0f}", off=-(m + 0.55))
    F.text(Dx / 2, -(off + 0.85), "ONE BAR OF EACH SET SHOWN: REPEAT AT THE SPACING GIVEN",
           size=5, color=HIDDEN)
    return F


def section(g: dict) -> Fig:
    """Section along the drawing x axis (bars of axis ``ax`` in the plane of the section)."""
    ax, Dx, Dy = _axes(g)
    t = g["t"]
    c = g["cover"] / 100
    rb = g["rebar"]
    tx, ty = _tag(g, ax), _tag(g, 1 - ax)
    bx, by = rb[f"{tx}_bot"], rb[f"{ty}_bot"]
    dbx, dby = BARS[bx["bar"]][0] / 100, BARS[by["bar"]][0] / 100
    F = Fig(f"SECTION A-A  {g['name']}")
    xt, xb = [], []                                   # ends of the top and bottom faces of the slab
    for end in (0, 1):
        e = _edge(g, ax, end)
        sgn = -1 if end == 0 else 1
        x0 = 0 if end == 0 else Dx
        if e and e["supported"]:
            xt.append(x0 + sgn * e["bw"] / 2)
            xb.append(x0 - sgn * e["bw"] / 2)
        else:
            xt.append(x0)
            xb.append(x0)
    F.line(xt[0], t, xt[1], t, w=0.9)
    F.line(xb[0], 0, xb[1], 0, w=0.9)
    for end in (0, 1):
        e = _edge(g, ax, end)
        if not (e and e["supported"]):
            F.line(xt[end], 0, xt[end], t, w=0.9)
        elif not e["continuous"]:
            F.line(xt[end], t - max(e.get("bh") or 0.0, 2.5 * t), xt[end], t, w=0.9)
    faces = g["faces"][ax]
    ln = Dx - faces[0] - faces[1]
    zb = c + (dbx / 2 if tx == g.get("outer", "S") else dby + dbx / 2)
    zbo = c + (dby / 2 if tx == g.get("outer", "S") else dbx + dby / 2)
    x_in = []
    for end in (0, 1):
        e = _edge(g, ax, end)
        x0 = 0 if end == 0 else Dx
        if e and e["supported"]:
            hw, bh = e["bw"] / 2, max(e.get("bh") or 0.0, 2.5 * t)
            F.poly([(x0 - hw, 0), (x0 - hw, t - bh), (x0 + hw, t - bh), (x0 + hw, 0)], w=0.8, color=CONC, closed=False)
            F.text(x0, t - bh, f"BEAM {e['bw'] * 1000:.0f}", size=5, color=HIDDEN, dy_pt=8)
            if e["continuous"]:
                F.line(x0 + (-1 if end == 0 else 1) * (hw + 0.25), 0, x0 + (-1 if end == 0 else 1) * (hw + 0.25), t,
                       w=0.4, color=CONC, dash=(2, 2))
                F.line(x0 - hw - 0.25 if end == 0 else x0 + hw, t, x0 - hw if end == 0 else x0 + hw + 0.25, t, w=0.9)
                F.line(x0 - hw - 0.25 if end == 0 else x0 + hw, 0, x0 - hw if end == 0 else x0 + hw + 0.25, 0, w=0.9)
            x_in.append(x0 + (-1 if end == 0 else 1) * max(hw - 0.04, 0.0))
        else:
            x_in.append(x0 + (c if end == 0 else -c))
    # bottom bars along the section
    F.line(x_in[0], zb, x_in[1], zb, w=1.0, color=BAR)
    for x in _xs(Dx, by["s"] / 100, c):
        F.dot(x, zbo, size_pt=2.2)
    # top bars at supported edges
    zt = t - c - (dbx / 2 if tx == g.get("outer", "S") else dby + dbx / 2)
    for end in (0, 1):
        e = _edge(g, ax, end)
        if not e or not e["supported"]:
            continue
        tb = rb[f"{tx}_top"]
        hw = e["bw"] / 2
        x0 = 0 if end == 0 else Dx
        sgn = 1 if end == 0 else -1
        ext = hw + g["top_ext"] * ln if g["kind"] != "cantilever" else Dx - c
        tip = x0 + sgn * ext
        if g["kind"] == "cantilever":
            tip = Dx - c if end == 0 else c
        if e["continuous"]:
            back = x0 - sgn * (hw + 0.25)
            F.line(back, zt, tip, zt, w=1.0, color=TOP)
        else:
            back = x0 - sgn * max(hw - 0.04, 0.0)
            hook = min(0.15, (e.get("bh") or 2.5 * t) - 2 * c)
            back_len = max(ext, 0.0) if g["kind"] == "cantilever" else 0.0
            F.poly([(back - sgn * back_len, zt - hook), (back - sgn * back_len, zt), (tip, zt)], w=1.0, color=TOP, closed=False)
        F.line(tip, zt - 0.01, tip, zt + 0.01, w=0.5, color=TOP)
        F.dim(x0, t, tip, t, f"{abs(tip - x0) * 1000:.0f}", off=0.12 if end == 0 else -0.12, size=5.5)
        F.leader(x0 + sgn * ext * 0.6, zt, x0 + sgn * ext * 0.6, t + 0.32, f"TOP {tb['bar']} @ {spacing(tb['s'] / 100)}", size=6,
                 color=TOP, anchor="middle")
    F.leader(Dx * 0.5, zb, Dx * 0.5, -0.25, f"BOTTOM {bx['bar']} @ {spacing(bx['s'] / 100)}", size=6, color=BAR, anchor="middle",
             dy_pt=7)
    xc = _xs(Dx, by["s"] / 100, c)
    F.leader(xc[min(len(xc) // 2 + 1, len(xc) - 1)], zbo, Dx * 0.68, -0.4,
             f"{by['bar']} @ {spacing(by['s'] / 100)} (ACROSS)", size=6, color=BAR, anchor="start",
             dy_pt=8 if Dx < 2.0 else -1.5)            # short spans: under the other label
    e1 = _edge(g, ax, 1)
    xr = Dx + (e1["bw"] / 2 + (0.25 if e1["continuous"] else 0.0) if e1 and e1["supported"] else 0.0)
    F.dim(xr, 0, xr, t, f"{t * 1000:.0f}", off=-0.15)
    low = max([max(e.get("bh") or 0.0, 2.5 * t) - t for e in (_edge(g, ax, 0), e1) if e and e["supported"]] or [0.0])
    F.dim(0, 0, Dx, 0, f"{Dx * 1000:.0f} (C/L)", off=-max(0.75 if Dx < 2.0 else 0.55, low + 0.25))    # under the beam names
    F.text(Dx * 0.25, zb, f"COVER {g['cover'] * 10:.0f}", size=5, color=DIM, dy_pt=8)
    return F


def slab_figs(g: dict) -> dict:
    return {"plan": plan(g), "section": section(g)}


def slab_figures(g: dict) -> dict:
    f = slab_figs(g)
    return {"plan": f["plan"].svg(420, f["plan"].fit_height(420, 380)),
            "section": f["section"].svg(520, f["section"].fit_height(520, 230))}


__all__ = ["slab_figs", "slab_figures"]
