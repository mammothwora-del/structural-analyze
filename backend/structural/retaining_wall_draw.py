"""Drawings of the retaining wall tool: section with bars and dimensions, and the pressure diagram (rebar_draw.Fig)."""
from __future__ import annotations

import math

from .rc_design import BARS
from .rebar_draw import BAR, CONC, DIM, HIDDEN, INK, Fig

SOIL = "#8a6d3b"
WATER = "#1f78b4"
FILL = "#f3f3f1"


def _outline(r):
    g, o = r["geometry"], r["inputs"]
    pts = [(0, 0)]
    if g["key_x"] is not None and o["key"]:
        kx, kb, kh = g["key_x"], o["key_b"], o["key_h"]
        pts += [(kx, 0), (kx, -kh), (kx + kb, -kh), (kx + kb, 0)]
    pts += [(g["B"], 0), (g["B"], o["tb"]), (g["xb0"], o["tb"]), (g["xb1"], g["Ht"]), (g["xf1"], g["Ht"]), (g["xf0"], o["tb"]), (0, o["tb"])]
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-9:
            out.append(p)
    return out


def _ground(F, x1, y1, x2, y2, s):
    """Ground line with the usual short strokes below it."""
    F.line(x1, y1, x2, y2, w=0.9, color=SOIL)
    L = math.hypot(x2 - x1, y2 - y1)
    n = max(int(L / (0.22 * s)), 1)
    for k in range(n):
        t = (k + 0.6) / n
        x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        F.line(x, y, x - 0.05 * s, y - 0.07 * s, w=0.4, color=SOIL)


def _water(F, x, y, s, txt):
    F.poly([(x, y), (x - 0.05 * s, y + 0.08 * s), (x + 0.05 * s, y + 0.08 * s)], w=0.5, color=WATER)
    F.line(x - 0.12 * s, y, x + 0.12 * s, y, w=0.7, color=WATER)
    F.line(x - 0.07 * s, y - 0.03 * s, x + 0.07 * s, y - 0.03 * s, w=0.5, color=WATER)
    F.text(x + 0.16 * s, y, txt, size=6.5, anchor="start", color=WATER, dy_pt=-1.5)


def section_fig(r: dict, lang: str = "en") -> Fig:
    L = (lambda en, th: th) if lang == "th" else (lambda en, th: en)      # noqa: E731
    o, g = r["inputs"], r["geometry"]
    d = {k: {**v, "label": v["label"].replace(" m", L(" m", " ม."))} for k, v in r["design"].items()}
    B, Ht, tb = g["B"], g["Ht"], o["tb"]
    s = Ht / 3.0                                   # drawing unit for symbols
    F = Fig()
    F.poly(_outline(r), w=1.1, color=CONC, fill=FILL)
    # ground and water
    x_end = B + 0.35 * s
    tan = math.tan(math.radians(o["beta"]))
    _ground(F, g["xb1"], Ht, x_end, Ht + (x_end - g["xb1"]) * tan, s)
    yf = o["Df"]
    xs = g["xf0"] + (g["xf1"] - g["xf0"]) * max(yf - tb, 0) / max(g["hs"], 1e-9)
    _ground(F, -0.45 * s, yf, xs if yf > tb else 0.0, yf, s)
    if o["hw"]:
        _water(F, B - 0.12 * s if o["heel"] > 0.6 else x_end, o["hw"], s, L("water level", "ระดับน้ำ"))
        F.line(g["xb0"], o["hw"], x_end, o["hw"], w=0.4, color=WATER, dash=(4, 2))
    if o["q"] > 0:
        n = 6
        for k in range(n + 1):
            x = g["xb1"] + (x_end - g["xb1"]) * k / n
            y = Ht + (x - g["xb1"]) * tan
            F.line(x, y + 0.20 * s, x, y + 0.03 * s, w=0.4, color=HIDDEN)
            F.items.append(("arrow", (x, y + 0.02 * s), (x, y + 0.2 * s), HIDDEN))
        ya, yb = Ht + 0.2 * s, Ht + (x_end - g["xb1"]) * tan + 0.2 * s
        F.line(g["xb1"], ya, x_end, yb, w=0.4, color=HIDDEN)
        F.text((g["xb1"] + x_end) / 2, (ya + yb) / 2, f"q = {o['q']:,.0f} {L('kg/m²', 'กก./ตร.ม.')}", size=7, color=INK, dy_pt=-5)

    # ---- bars (true positions)
    cs, ct, cb = o["cover_stem"], o["cover_top"], o["cover_bot"]
    dia = lambda b: BARS[b["bar"]][0] / 100                     # noqa: E731
    st, fr, hz, hl, te, lo = d["stem"], d["stem_front"], d["stem_horizontal"], d["heel"], d["toe"], d["base_long"]
    y_foot = cb + dia(te) + dia(st) / 2                         # hooks of the stem bars sit on the bottom mat
    back = lambda y: g["xb0"] + (g["xb1"] - g["xb0"]) * (y - tb) / g["hs"] - cs - dia(st) / 2 if y > tb else g["xb0"] - cs - dia(st) / 2     # noqa: E731
    face = lambda y: g["xf0"] + (g["xf1"] - g["xf0"]) * (y - tb) / g["hs"] + cs + dia(fr) / 2 if y > tb else g["xf0"] + cs + dia(fr) / 2     # noqa: E731
    top = Ht - 0.05
    hook = 12 * dia(st)
    room_front = back(0) - 0.05
    F.poly([(back(top), top), (back(tb), tb), (back(tb), y_foot), (max(back(tb) - max(hook, 0.15), back(tb) - room_front), y_foot)], w=1.5, color=BAR, closed=False)
    F.poly([(face(top), top), (face(tb), tb), (face(tb), y_foot), (min(face(tb) + 0.15, B - 0.05), y_foot)], w=0.9, color=BAR, closed=False)
    ytop, ybot = tb - ct - dia(hl) / 2, cb + dia(te) / 2
    e = 0.075
    for y, bar_, sg in ((ytop, hl, -1), (ybot, te, 1)):
        hk = min(12 * dia(bar_), tb - ct - cb)
        F.poly([(e, y + sg * hk), (e, y), (B - e, y), (B - e, y + sg * hk)], w=1.4, color=BAR, closed=False)

    def dots(x1, y1, x2, y2, spacing):
        n = max(int(math.dist((x1, y1), (x2, y2)) / spacing + 1e-6), 1)
        for k in range(n + 1):
            t = k / n
            F.dot(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, size_pt=2.4)
    dh = dia(hz)
    dots(back(tb + 0.08) - (dia(st) + dh) / 2 - 0.004, tb + 0.08, back(top) - (dia(st) + dh) / 2 - 0.004, top - 0.03, hz["s"] / 100)
    dots(face(tb + 0.08) + (dia(fr) + dh) / 2 + 0.004, tb + 0.08, face(top) + (dia(fr) + dh) / 2 + 0.004, top - 0.03, hz["s"] / 100)
    dots(e + 0.05, ytop - (dia(hl) + dia(lo)) / 2, B - e - 0.05, ytop - (dia(hl) + dia(lo)) / 2, lo["s"] / 100)
    dots(e + 0.05, ybot + (dia(te) + dia(lo)) / 2, B - e - 0.05, ybot + (dia(te) + dia(lo)) / 2, lo["s"] / 100)
    if o["key"] and g["key_x"] is not None:
        kx, kb, kh = g["key_x"], o["key_b"], o["key_h"]
        F.poly([(kx + cb, ytop - 0.03), (kx + cb, -kh + cb), (kx + kb - cb, -kh + cb), (kx + kb - cb, ytop - 0.03)], w=1.1, color=BAR, closed=False)
        if o["foundation"] != "piles":
            F.leader(kx + kb - cb, -kh * 0.5, kx + kb + 0.25 * s, -kh * 0.75, f"(7) {d['key']['label']}", size=7, color=BAR)
        elif kx + kb / 2 < B / 2:                               # clear of the piles
            F.leader(kx + cb, -kh * 0.6, -0.15 * s, -0.35 * s, f"(7) {d['key']['label']}", size=7, color=BAR, anchor="end")
        else:
            F.leader(kx + kb - cb, -kh * 0.6, B + 0.25 * s, -0.35 * s, f"(7) {d['key']['label']}", size=7, color=BAR)

    # piles
    if o["foundation"] == "piles":
        dp = o["pile_size"]
        for p in o["piles"]:
            x = p["x"]
            F.poly([(x - dp / 2, 0.05), (x - dp / 2, -0.75 * s), (x - 0.1 * dp, -0.70 * s), (x + 0.1 * dp, -0.80 * s), (x + dp / 2, -0.75 * s), (x + dp / 2, 0.05)],
                   w=0.8, color=CONC, fill="#ffffff")
            F.text(x, -0.86 * s, f"@ {p['s']:.2f} {L('m', 'ม.')}", size=6.5, dy_pt=3)

    # ---- labels
    lx = g["xf0"] - 0.30 * s
    ym = tb + 0.62 * g["hs"]
    F.leader(face(ym), ym, lx, ym + 0.12 * s, f"(2) {fr['label']}", size=7, color=BAR, anchor="end")
    yh = tb + 0.42 * g["hs"]
    F.leader(face(yh) + (dia(fr) + dh) / 2, yh, lx, yh + 0.12 * s, f"(3) {hz['label']} {L('each face', 'สองด้าน')}", size=7, color=BAR, anchor="end")
    yb = tb + 0.50 * g["hs"]
    rx = g["xb0"] + 0.30 * s
    F.leader(back(yb), yb, rx, yb + 0.10 * s, f"(1) {st['label']}", size=7, color=BAR)
    xh = g["xb0"] + 0.55 * max(o["heel"], 0.1)
    F.leader(xh, ytop, xh + 0.18 * s, tb + 0.24 * s, f"(4) {hl['label']}", size=7, color=BAR)
    below = -0.22 * s
    if o["foundation"] == "piles":
        F.leader(B * 0.62, ybot, B + 0.25 * s, 0.02 * s, f"(5) {te['label']}", size=7, color=BAR)
        F.leader(B - e - 0.05, tb / 2, B + 0.25 * s, tb * 0.5 + 0.10 * s, f"(6) {lo['label']} {L('T&B', 'บน-ล่าง')}", size=7, color=BAR)
        ydim = -1.10 * s
    else:
        F.leader(B * 0.80, ybot, B + 0.25 * s, 0.0, f"(5) {te['label']}", size=7, color=BAR)
        F.leader(B - e - 0.05, ytop - 0.03, B + 0.25 * s, tb * 0.5 + 0.10 * s, f"(6) {lo['label']} {L('T&B', 'บน-ล่าง')}", size=7, color=BAR)
        ydim = below - (o["key_h"] if o["key"] else 0.0)
    # dimensions
    f2 = lambda v: f"{v:.2f}"                                  # noqa: E731
    xs_ = [0, g["xf0"], g["xb0"], B]
    for a, b in zip(xs_[:-1], xs_[1:]):
        if b - a > 1e-6:
            F.dim(a, ydim, b, ydim, f2(b - a))
    F.dim(0, ydim - 0.16 * s, B, ydim - 0.16 * s, f"B = {f2(B)}")
    xd = -1.40 * s
    F.dim(xd, yf, xd, Ht, f"H = {f2(o['H'])}")
    if yf > 0:
        F.dim(xd, 0, xd, yf, f"Df = {f2(yf)}")
    F.dim(-0.60 * s, 0, -0.60 * s, tb, f2(tb))
    F.dim(g["xf1"], Ht + (0.36 if o["q"] > 0 else 0.12) * s, g["xb1"], Ht + (0.36 if o["q"] > 0 else 0.12) * s, f2(o["t_top"]))
    return F


def pressure_fig(r: dict, lang: str = "en") -> Fig:
    """Active, surcharge and water pressure on the plane at the heel, and the base pressure (or pile loads), case with the
    larger bearing pressure."""
    L = (lambda en, th: th) if lang == "th" else (lambda en, th: en)      # noqa: E731
    o, g = r["inputs"], r["geometry"]
    B, Hv = g["B"], g["Hv"]
    s = g["Ht"] / 3.0
    F = Fig()
    F.poly(_outline(r), w=0.9, color=CONC, fill=FILL)
    F.line(B, 0, B, Hv, w=0.5, color=HIDDEN, dash=(3, 2))
    F.line(g["xb1"], g["Ht"], B, Hv, w=0.7, color=SOIL)
    Ka, q = r["Ka"], o["q"] / 1000
    zw = None if not o["hw"] else Hv - o["hw"]

    def soilp(z):
        if zw is None or z <= zw:
            return Ka * o["gamma"] * z
        return Ka * (o["gamma"] * zw + (o["gamma_sat"] - 1.0) * (z - zw))
    pw = o["hw"] or 0.0
    pmax = max(soilp(Hv), Ka * q, pw, 1e-6)
    k = 0.85 * s / pmax                                        # m of drawing per t/m2
    x0 = B + 0.12 * s
    zs = [0.0] + ([zw] if zw else []) + [Hv]

    def block(x0, f, color, title, value, gap=0.45):
        pts = [(x0, Hv - z) for z in zs] + [(x0 + k * f(z), Hv - z) for z in reversed(zs)]
        F.poly(pts, w=0.8, color=color, fill="#ffffff")
        for j in range(1, 8):
            z = Hv * j / 8
            w = k * f(z)
            if w > 0.03 * s:
                F.line(x0 + w, Hv - z, x0, Hv - z, w=0.4, color=color)
                F.items.append(("arrow", (x0, Hv - z), (x0 + w, Hv - z), color))
        F.text(x0 + 0.02 * s, Hv + 0.05 * s, title, size=6.5, anchor="start", color=color, dy_pt=-3)
        F.text(x0 + k * f(Hv), 0, f"{value:.2f}", size=6.5, color=color, dy_pt=9)
        return x0 + max(k * f(z) for z in zs) + gap * s
    x0 = block(x0, soilp, SOIL, L("soil", "ดิน"), soilp(Hv))
    if q > 0:
        x0 = block(x0, lambda z: Ka * q, "#6c3483", L("surcharge", "นน.บรรทุก"), Ka * q, gap=0.75)
    if zw is not None:
        block(x0, lambda z: max(z - zw, 0.0), WATER, L("water", "น้ำ"), pw)
    F.text(B + 0.12 * s, -0.20 * s, L("pressure on the heel plane, t/m²", "แรงดันที่ระนาบปลายส้น, ตัน/ตร.ม."), size=6.5, anchor="start", dy_pt=6)
    if o["foundation"] == "piles":
        for p in r["piles"]["rows"]:
            v = max(p["A"], p["B"], key=abs)
            F.line(p["x"], -0.65 * s, p["x"], -0.05 * s, w=1.0, color=DIM)
            F.items.append(("arrow", (p["x"], -0.04 * s) if v >= 0 else (p["x"], -0.65 * s), (p["x"], -0.65 * s) if v >= 0 else (p["x"], -0.04 * s), DIM))
            F.text(p["x"], -0.72 * s, f"{v:.1f}", size=7, color=DIM, dy_pt=4)
        F.text(B / 2, -0.95 * s, L("largest load per pile, t", "แรงในเสาเข็มสูงสุด, ตัน/ต้น"), size=6.5, color=DIM, dy_pt=6)
        return F
    ok = [c for c in r["cases"] if c["bearing"]["qmax"] is not None]
    if not ok:
        F.text(B / 2, -0.3 * s, L("the resultant is outside the base", "แรงลัพธ์อยู่นอกฐาน"), size=8, color=BAR)
        return F
    c = max(ok, key=lambda c: c["bearing"]["qmax"])
    b = c["bearing"]
    kq = 0.7 * s / b["qmax"]
    con = b["contact"]
    y0 = -0.06 * s - (o["key_h"] if o["key"] else 0.0)
    if con >= B - 1e-9:
        pts = [(0, y0), (0, y0 - kq * b["q0"]), (B, y0 - kq * b["q1"]), (B, y0)]
    elif b["q0"] > 0:
        pts = [(0, y0), (0, y0 - kq * b["q0"]), (con, y0)]
    else:
        pts = [(B, y0), (B, y0 - kq * b["q1"]), (B - con, y0)]
    F.poly(pts, w=0.8, color=DIM, fill="#ffffff")
    q_at = lambda x: b["q0"] + (b["q1"] - b["q0"]) * x / B if con >= B - 1e-9 else (b["q0"] * max(1 - x / con, 0) if b["q0"] > 0 else b["q1"] * max(1 - (B - x) / con, 0))      # noqa: E731
    for j in range(9):
        x = B * j / 8
        v = kq * q_at(x)
        if v > 0.04 * s:
            F.line(x, y0 - v, x, y0, w=0.4, color=DIM)
            F.items.append(("arrow", (x, y0), (x, y0 - v), DIM))
    F.text(0, y0 - kq * b["q0"], f"{b['q0']:.2f}", size=7, color=DIM, dy_pt=9)
    F.text(B, y0 - kq * b["q1"], f"{b['q1']:.2f}", size=7, color=DIM, dy_pt=9)
    F.text(B / 2, y0 - 0.80 * s, L(f"bearing pressure, case {c['id']}, t/m²", f"แรงแบกทานใต้ฐาน กรณี {c['id']}, ตัน/ตร.ม."), size=6.5, color=DIM, dy_pt=8)
    return F


__all__ = ["section_fig", "pressure_fig"]
