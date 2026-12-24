"""Reinforcement detail of a designed stair type (stair_design.py): section along the run of a flight and its landing.

Two variants: "up" (the flight rises from the floor beam to the landing: the soffit has a re-entrant corner at the knee,
bottom bars are crossed there) and "down" (the flight comes down from the floor above to the landing: convex soffit
corner, the bottom bar follows the soffit round the knee)."""
from __future__ import annotations

import math

from .rc_design import BARS
from .rebar_draw import BAR, CONC, DIM, HIDDEN, INK, Fig

TOP = "#1d6fb8"


def _intersect(p, d, q, e):
    """Intersection of lines p + a d and q + b e."""
    den = d[0] * e[1] - d[1] * e[0]
    a = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + a * d[0], p[1] + a * d[1])


def _bs(b):
    sm = f"{b['s'] / 100:.3f}"
    return f"{b['bar']} @ {sm[:-1] if sm.endswith('0') else sm}"


def section(g: dict, variant: str = "up") -> Fig:
    G = g["geometry"]
    Lf, Lr, H = G["Lf"], G["Lr"], G["rise"]
    t = g["t"]
    c = g["cover"] / 100
    rb = g["rebar"]
    db = BARS[rb["bot"]["bar"]][0] / 100
    bw0, h0 = G["sup_beam"][0], max(G["sup_beam"][1], 2.5 * t)
    bw1, h1 = G["land_beam"][0], max(G["land_beam"][1], 2.5 * t)
    n = int(G.get("n_risers") or max(1, math.ceil(H / 0.18 - 1e-9)))
    r, gg = H / n, Lf / n
    th = math.atan2(H, Lf)
    tan, cos = math.tan(th), math.cos(th)
    up = variant == "up"
    zs = -H if up else H                            # level of the floor beam end, landing = 0
    title = (f"SECTION  {g['name']}  -  FLIGHT RISING FROM THE FLOOR BEAM TO THE LANDING" if up else
             f"SECTION  {g['name']}  -  FLIGHT COMING DOWN FROM THE FLOOR ABOVE TO THE LANDING")
    F = Fig(title)
    # ---- concrete outline
    top = [(-bw0 / 2 - 0.45, zs), (0.0, zs)]
    if up:
        for k in range(n):
            top += [(k * gg, zs + (k + 1) * r), ((k + 1) * gg, zs + (k + 1) * r)]
        soffit = lambda s: zs + tan * s - t / cos                       # noqa: E731
        s_k = (H - t + t / cos) / tan
    else:
        for j in range(n):                      # from the floor above down to the landing: tread, then riser down
            top += [((j + 1) * gg, H - j * r), ((j + 1) * gg, H - (j + 1) * r)]
        soffit = lambda s: H - tan * s - t / cos                        # noqa: E731
        s_k = Lf - (t / cos - t) / tan
    top += [(Lr + bw1 / 2, 0.0)]
    bot = [(Lr + bw1 / 2, -h1), (Lr - bw1 / 2, -h1), (Lr - bw1 / 2, -t), (s_k, -t),
           (bw0 / 2, soffit(bw0 / 2)), (bw0 / 2, zs - h0), (-bw0 / 2, zs - h0), (-bw0 / 2, zs - t), (-bw0 / 2 - 0.45, zs - t)]
    F.poly(top + bot, w=0.9, color=INK)
    F.line(-bw0 / 2 - 0.45, zs, -bw0 / 2 - 0.45, zs - t, w=0.4, color=CONC, dash=(2, 2))
    F.text(0, zs - h0, f"BEAM {bw0 * 1000:.0f}", size=5, color=HIDDEN, dy_pt=8)
    F.text(Lr, -h1, f"LANDING BEAM {bw1 * 1000:.0f}", size=5, color=HIDDEN, dy_pt=8)
    # ---- bars (offsets from the faces to the bar centre)
    ob = c + db / 2
    dirf = (1.0, tan if up else -tan)                               # flight direction, s increasing
    pb = (0.0, soffit(0.0) + ob / cos)                              # point on the bottom bar line of the flight
    land_b = (0.0, -t + ob)
    x_beam0 = -bw0 / 2 + 0.04
    x_beam1 = Lr + bw1 / 2 - 0.04
    hook = min(0.10, h0 - 2 * c)
    if up:
        # flight bottom bar: from the floor beam, straight past the knee up to the top of the landing
        a = (x_beam0, pb[1] + tan * (x_beam0 - pb[0]))
        e1 = _intersect(pb, dirf, (0.0, -ob), (1.0, 0.0))
        F.poly([(a[0], a[1] + hook), a, e1], w=1.1, color=BAR, closed=False)
        # landing bottom bar: from the landing beam, straight past the knee into the flight up to its top face
        topf = (0.0, zs - ob / cos)                                  # bar line under the step inner corners
        e2 = _intersect(land_b, (1.0, 0.0), topf, dirf)
        F.poly([(x_beam1, land_b[1] + hook), (x_beam1, land_b[1]), e2], w=1.1, color=BAR, closed=False)
        knee_txt = ["BOTTOM BARS CROSSED AT THE KNEE,", "EACH >= ld PAST THE CROSSING"]
    else:
        a = (x_beam0, pb[1] - tan * (x_beam0 - pb[0]))
        kb = _intersect(pb, dirf, land_b, (1.0, 0.0))
        F.poly([(a[0], a[1] + hook), a, kb, (x_beam1, land_b[1]), (x_beam1, land_b[1] + hook)], w=1.1, color=BAR, closed=False)
        knee_txt = "BOTTOM BAR BENT ROUND THE KNEE (CONVEX SOFFIT)"
    # distribution bars on the main bars
    sd = rb["dist"]["s"] / 100
    k = 0
    while True:
        s = 0.15 + k * sd
        if s > Lr - bw1 / 2 - 0.05:
            break
        if s < s_k - 0.05:
            z = pb[1] + (tan if up else -tan) * s + (db + BARS[rb["dist"]["bar"]][0] / 100) / 2 / cos
            F.dot(s, z, size_pt=2.0)
        elif s > s_k + 0.05:
            F.dot(s, land_b[1] + (db + BARS[rb["dist"]["bar"]][0] / 100) / 2, size_pt=2.0)
        k += 1
    # top bars at the floor beam (continuing into the floor slab) and at the landing beam
    ln = Lr - bw0 / 2 - bw1 / 2
    ext = g["top_ext"] * ln
    ot = c + db / 2
    s0 = bw0 / 2 + ext
    z_in = lambda s: (zs + (tan if up else -tan) * s) - ot / cos     # noqa: E731
    F.poly([(-bw0 / 2 - 0.40, zs - ot), (0.0, z_in(0.0)), (s0, z_in(s0))], w=1.1, color=TOP, closed=False)
    s1 = Lr - bw1 / 2 - ext
    F.poly([(s1, -ot), (x_beam1, -ot), (x_beam1, -ot - min(0.15, h1 - 2 * c))], w=1.1, color=TOP, closed=False)
    # ---- labels and dimensions
    b, t0, t1, ds = rb["bot"], rb["top0"], rb["top1"], rb["dist"]
    sm = Lf * 0.45
    F.leader(sm, pb[1] + (tan if up else -tan) * sm, sm + 0.35, zs - h0 * 0.9 if up else -h0 * 1.2,
             f"BOTTOM {_bs(b)} (MAIN)", size=6, color=BAR, dy_pt=7, anchor="middle")
    F.leader(Lr - bw1 / 2 - 0.25, land_b[1], Lr - 0.2, -h1 - (0.75 if up else 0.25), f"{_bs(ds)} (DISTRIBUTION)", size=6,
             color=BAR, dy_pt=7, anchor="middle")
    F.leader(s0 * 0.6, z_in(s0 * 0.6), s0 * 0.6 - 0.3, (zs + 0.55) if up else H + 0.45,
             f"TOP {_bs(t0)}, {ext + bw0 / 2:.2f} m FROM BEAM C/L", size=6, color=TOP, anchor="end" if up else "middle")
    F.leader((s1 + x_beam1) / 2, -ot, (s1 + x_beam1) / 2, 0.45, f"TOP {_bs(t1)}, {ext + bw1 / 2:.2f} m FROM BEAM C/L", size=6,
             color=TOP, anchor="middle")
    if up:
        F.leader(s_k + 0.02, -t + 0.03, s_k + 0.12, -t - 0.40, knee_txt[0], size=5, color=BAR, anchor="start", dy_pt=7)
        F.text(s_k + 0.12, -t - 0.40, knee_txt[1], size=5, color=BAR, anchor="start", dy_pt=13.5)
    else:
        F.leader(s_k - 0.02, -t + 0.03, s_k - 0.35, -t - 0.55, knee_txt, size=5, color=BAR, anchor="end", dy_pt=7)
    zlow = min(zs - h0, -h1) - (0.35 if up else 0.75)
    F.dim(0.0, zlow, Lf, zlow, f"{Lf * 1000:.0f} (FLIGHT)", off=0, size=5.5)
    F.dim(Lf, zlow, Lr, zlow, f"{(Lr - Lf) * 1000:.0f} (LANDING)", off=0, size=5.5)
    F.dim(0.0, zlow - 0.3, Lr, zlow - 0.3, f"{Lr * 1000:.0f} (SPAN, C/L)", off=0, size=6)
    F.dim(Lr + bw1 / 2 + 0.3, 0.0, Lr + bw1 / 2 + 0.3, zs, f"{H * 1000:.0f}", off=0, size=5.5)
    F.text(Lf * 0.72, soffit(Lf * 0.72) - 0.16, f"WAIST t = {t * 1000:.0f}", size=5, color=DIM, angle=math.degrees(th) * (1 if up else -1),
           dy_pt=6)
    F.text(Lf / 2, (zs + 0.0) / 2 + (0.55 if up else 0.55), f"{n} RISERS {r * 1000:.0f} / GOING {gg * 1000:.0f}", size=5.5,
           color=DIM, anchor="end" if up else "start")
    return F


def stair_figs(g: dict) -> dict:
    return {v: section(g, v) for v in g.get("variants", ["up"])}


def stair_figures(g: dict) -> dict:
    out = {}
    for v, F in stair_figs(g).items():
        out[v] = F.svg(560, F.fit_height(560, 360))
    return out


__all__ = ["stair_figs", "stair_figures"]
