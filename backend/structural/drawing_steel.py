"""Structural steel sheets of the structural drawings: sections drawn to scale with their weights, the piece list, trusses at a
larger scale, and the base plates and truss-to-column joints whose sizes were entered in the program.

Lengths are node to node, not cutting lengths. Joints are drawn only when their sizes are in model["connections"], as input
that connections.py has checked; nothing here picks a plate, a bolt or a weld.
"""
from __future__ import annotations

import math
import re
from collections import OrderedDict

import numpy as np

from .boq import mass_per_m
from .drawing_rc import _arc, _break, _grid_name, _sheets, _vbreak
from .drawing_sheet import AREA, BLUE, GREY, INK, RED, Cell, Rec, Sheet, matrix, split_rows, table, text_width, wrap_text
from .drawing_views import NG_FILL, Labels, _bar, _readable, _union, chains, natural, ng_text
from .sections import MATERIALS, shape_rects

AW, AH = AREA[2] - AREA[0], AREA[3] - AREA[1]
CUT = "#8b95a5"                                    # cut steel in a section
MAX_TRUSSES = 12


# ------------------------------------------------------------------------------------------------------------------ pieces
def pieces(ctx) -> list[dict]:
    """Straight steel pieces with equal section, use and length under one mark (``Member.piece``). Members in one line that
    are not hinged to each other count as one piece."""
    if getattr(ctx, "pieces", None) is not None:
        return ctx.pieces
    mats = {**MATERIALS, **ctx.model.get("materials", {})}
    ms = [m for m in ctx.members if not m.rc and mats.get(m.sec.get("material", ""), {}).get("kind") == "steel"]
    groups: dict = {}
    for c, a, b in chains(ms, lambda m: (m.sid, m.role, m.group, m.sec.get("material")), lambda n, p, q: p.pin.get(n) or q.pin.get(n)):
        L = round(float(np.linalg.norm(b - a)) * 1000)
        groups.setdefault((c[0].sid, c[0].sec.get("material"), L, c[0].role or c[0].type), []).append(c)
    out, count = [], {}
    for (sid, mat, L, role), cs in sorted(groups.items(), key=lambda kv: (natural(kv[0][0]), -kv[0][2], kv[0][3])):
        count[sid] = count.get(sid, 0) + 1
        sec = cs[0][0].sec
        kgm, src = mass_per_m(sec, mats.get(mat, {}))
        p = {"mark": f"{sid}-{count[sid]}", "sid": sid, "sec": sec, "material": mat, "L": L, "role": role, "n": len(cs), "kgm": kgm, "source": src,
             "kg": kgm * L / 1000, "ng": any(m.ng for c in cs for m in c), "members": [[m.id for m in c] for c in cs]}
        for c in cs:
            for m in c:
                m.piece = p["mark"]
        out.append(p)
    ctx.pieces = out
    return out


def short(sec: dict) -> str:
    """Section name without the grade."""
    s, g = str(sec.get("name") or sec.get("shape") or ""), str(sec.get("material") or "")
    return s[:-len(g)].strip() if g and s.endswith(g) else s


def section_figure(sec: dict, scale: float) -> Rec:
    """The section at true scale with its outside dimensions and walls."""
    R, k, s = Rec(), 1000.0 / scale, sec.get("shape")
    f = lambda v: float(sec[v])                                                                         # noqa: E731
    mm = lambda v: f"{float(sec[v]) * 1000:g}"                                                          # noqa: E731
    if s in ("pipe", "circle"):
        r = f("d") / 2 * k
        R.circle(0, 0, r, w=0.18, fill=CUT)
        if s == "pipe":
            R.circle(0, 0, r - f("t") * k, w=0.13, fill="#ffffff")
        R.dim(-r, -r - 4, r, -r - 4, f"Ø {mm('d')}", 5.6)
        if s == "pipe":
            R.leader(r * 0.71, r * 0.71, r + 2.5, r + 1.5, f"t {mm('t')}", 5.6, shelf=1.5)
        return R
    if s in ("box", "rect"):
        b, h = f("b") / 2 * k, f("h") / 2 * k
        R.rect(-b, -h, b, h, w=0.18, fill=CUT)
        if s == "box":
            t = f("t") * k
            R.rect(-b + t, -h + t, b - t, h - t, w=0.13, fill="#ffffff")
            R.leader(b - t / 2, h * 0.5, b + 3, h * 0.5 + 2, f"t {mm('t')}", 5.6, shelf=1.5)
        x0, x1, y0, y1, wl, hl = -b, b, -h, h, mm("b"), mm("h")
    elif s == "I":
        b, h, tf, tw = f("bf") / 2 * k, f("h") / 2 * k, f("tf") * k, f("tw") / 2 * k
        R.poly([(-b, -h), (b, -h), (b, -h + tf), (tw, -h + tf), (tw, h - tf), (b, h - tf), (b, h), (-b, h), (-b, h - tf), (-tw, h - tf), (-tw, -h + tf),
                (-b, -h + tf)], w=0.18, fill=CUT)
        R.leader(b * 0.7, h - tf / 2, b + 3, h + 2, f"tf {mm('tf')}", 5.6, shelf=1.5)
        R.leader(tw, 0, b + 3, 0, f"tw {mm('tw')}", 5.6, shelf=1.5)
        x0, x1, y0, y1, wl, hl = -b, b, -h, h, mm("bf"), mm("h")
    elif s in ("channel", "angle", "lipchannel"):
        rs = [tuple(v * k for v in r) for r in shape_rects(sec)]
        _union(R, [([(a, c), (b, c), (b, d), (a, d)], INK, CUT) for a, b, c, d in rs], w=0.18)
        x0, x1, y0, y1 = min(r[0] for r in rs), max(r[1] for r in rs), min(r[2] for r in rs), max(r[3] for r in rs)
        wl, hl = mm("b"), mm("h") if sec.get("h") else mm("b")
        ts = [f"tw {mm('tw')}, tf {mm('tf')}"] if s == "channel" else [f"t {mm('t')}"] + ([f"lip {mm('c')}"] if s == "lipchannel" else [])
        R.leader(x1 - 0.1, y1 - (0.4 if s != "angle" else y1 - 0.4), x1 + 3, (y1 if s != "angle" else 0) + 3, ts, 5.6, shelf=1.5)
    else:
        return R
    R.dim(x0, y0 - 4, x1, y0 - 4, wl, 5.6)
    R.dim(x0 - 3, y0, x0 - 3, y1, hl, 5.6)
    return R


def section_schedule(ctx) -> list[Rec]:
    """One column per section: drawn section, size, grade, use, pieces, length and weight."""
    by: OrderedDict = OrderedDict()
    for p in pieces(ctx):
        by.setdefault((p["sid"], p["material"]), []).append(p)
    if not by:
        return []
    mats = {**MATERIALS, **ctx.model.get("materials", {})}
    rows = []
    for (sid, mat), ps in by.items():
        n, L = sum(p["n"] for p in ps), sum(p["n"] * p["L"] for p in ps) / 1000
        use = list(dict.fromkeys(p["role"] for p in ps))
        rows.append([sid, ps[0]["sec"], short(ps[0]["sec"]) or "-", [mat, f"fy {mats.get(mat, {}).get('fy', 0):g} MPa"],
                     use[:4], f"{ps[0]['kgm']:.2f}" + ("" if ps[0]["source"] == "table" else " *"), str(n), f"{L:.1f}", f"{L * ps[0]['kgm']:,.0f}"])
    total = sum(p["n"] * p["kg"] for p in pieces(ctx))

    def build(scale, part, more):
        labels = ["MARK", ["SECTION", f"SCALE 1:{scale}"], "SIZE (mm)", "GRADE", "USED AS", "WEIGHT (kg/m)", "PIECES", "LENGTH (m)", "WEIGHT (kg)"]
        cells = [[r[0], [section_figure(r[1], scale)], *r[2:]] for r in part]
        return matrix("STEEL SECTIONS  หน้าตัดเหล็กรูปพรรณ" + (" (CONT.)" if more else ""), [(lab, [c[i] for c in cells]) for i, lab in enumerate(labels)], len(part))
    parts = split_rows(rows, 10)
    scale = next((s for s in (5, 10, 15, 20, 25) if all(build(s, p, 0).size()[0] <= AW and build(s, p, 0).size()[1] <= 120 for p in parts)), 25)
    out = [build(scale, p, k) for k, p in enumerate(parts)]
    R, n = out[-1], Rec()
    n.text(0, 0, f"TOTAL STEEL WEIGHT OF THE MODEL: {total:,.0f} kg, without plates, bolts, welds and waste.", 6.4, "start", True)
    n.text(0, -3.4, "* area of the section x density; the others are from the supplier table.", 6, "start")
    n.text(0, -6.4, "Lengths are node to node along the centreline, not cutting lengths: the joints decide what is cut off.", 6, "start")
    n.text(0, -9.4, "Members in one line count as one piece; splices for the stock length are not designed. Marks are those of the roof plans and truss drawings.", 6, "start")
    R.put(n, 0, R.bounds()[1] - 5)
    return out


def piece_list(ctx, room=0.0) -> list[Rec]:
    """Tables of the pieces; the first ones only as high as ``room`` so that they fill the sheet of the sections."""
    rows = [[p["mark"], short(p["sec"]), p["role"], f"{p['L']:,.0f}", str(p["n"]), f"{p['kg']:.1f}", f"{p['kg'] * p['n']:,.0f}"] for p in pieces(ctx)]
    bad = {i for i, p in enumerate(pieces(ctx)) if p["ng"]}
    cols = [("Mark", 13), ("Section", 26), ("Use", 18), ("Length (mm)", 17), ("Pcs", 8), ("kg / pc", 11), ("kg", 11)]
    title, out, k = "STEEL PIECES  รายการชิ้นส่วน", [], 0
    n = int((room - 12) / 4.6)
    while k < len(rows):
        first = n >= 10 and sum(t.size()[0] + 9 for t in out) + (out[0].size()[0] if out else 0) <= AW
        q = n if first else 48
        out.append(table(title + (" (CONT.)" if k else ""), cols, rows[k:k + q], red={i - k for i in bad if k <= i < k + q}))
        k += q
    return out


# ----------------------------------------------------------------------------------------------------------------- trusses
def trusses(ctx) -> list[dict]:
    """Trusses in vertical planes (chords and webs of truss members), equal ones under one name:
    [{"name", "at": [grid names], "n", "d", "s0", "members", "ng"}]."""
    grid = {0: ctx.gx, 1: ctx.gy}
    ms = [m for m in ctx.members if m.type == "truss" and not m.rc]
    planes: dict = {}
    for m in ms:
        d = (m.b - m.a)[:2]
        run = math.hypot(*d)
        if m.role != "chord" or run < 1e-6:
            continue
        d = d / run
        if d[0] < -1e-9 or (abs(d[0]) < 1e-9 and d[1] < 0):
            d = -d
        off = float(d[0] * m.a[1] - d[1] * m.a[0])
        planes.setdefault((m.group, round(math.atan2(d[1], d[0]), 3) + 0.0, round(off, 2) + 0.0), (d, []))[1].append(m)
    found = []
    for (grp, _, _), (d, ch) in planes.items():
        on = {n for m in ch for n in (m.i, m.j)}
        webs = [m for m in ms if m.role == "web" and m.group == grp and m.i in on and m.j in on]
        up: dict = {}

        def root(n):
            while up.setdefault(n, n) != n:
                n = up[n]
            return n
        for m in ch + webs:
            up[root(m.i)] = root(m.j)
        parts: dict = {}
        for m in ch + webs:
            parts.setdefault(root(m.i), []).append(m)
        for part in parts.values():
            if sum(m.role == "web" for m in part) >= 2 and any(m.role == "chord" for m in part):
                found.append((grp, d, part))
    same: OrderedDict = OrderedDict()
    for grp, d, part in found:
        s = lambda p: float(p[:2] @ d)                                                                  # noqa: E731
        s0, z0 = min(min(s(m.a), s(m.b)) for m in part), min(min(m.a[2], m.b[2]) for m in part)
        end = lambda p: (round(s(p) - s0, 2) + 0.0, round(float(p[2] - z0), 2) + 0.0)                   # noqa: E731
        sig = (tuple(np.round(d, 3) + 0.0),) + tuple(sorted((m.sid, m.role, m.label, *sorted((end(m.a), end(m.b)))) for m in part))
        ax = 1 if abs(d[1]) < 1e-3 else 0 if abs(d[0]) < 1e-3 else None               # the coordinate that is constant
        at = ""
        if ax is not None:
            v = float(part[0].a[ax])
            at = next((f"GRID {n}" for n, p in grid[ax] if abs(p - v) < 0.02), f"{'xy'[ax]} = {v:.2f}")
        if sig in same:
            same[sig]["at"].append(at)
            same[sig]["groups"].append(grp)
            same[sig]["all"].append(part)
        else:
            same[sig] = {"at": [at], "groups": [grp], "d": d, "s0": s0, "members": part, "all": [part], "ng": any(m.ng for m in part)}
    out = sorted(same.values(), key=lambda t: (-len(t["at"]), t["groups"][0]))
    for k, t in enumerate(out):
        g = list(dict.fromkeys(t["groups"]))
        t["name"], t["n"] = "TRUSS " + (", ".join(g) if all(g) else f"T{k + 1}"), len(t["at"])
    return out


def _where(at: list[str]) -> str:
    g = [a[5:] for a in at if a.startswith("GRID ")]
    names = ([f"GRID{'S' if len(g) > 1 else ''} {', '.join(g if len(g) < 7 else g[:2] + ['...'] + g[-1:])}"] if g else []) + [a for a in at if a and not a.startswith("GRID ")][:4]
    return ", ".join(names)


def truss_view(ctx, T: dict):
    """Truss at a larger scale: true member depths, centrelines, panel points, depths, levels and piece marks."""
    pieces(ctx)
    d, s0, ms = T["d"], T["s0"], T["members"]
    chords, webs = [m for m in ms if m.role == "chord"], [m for m in ms if m.role != "chord"]
    S = lambda p: float(p[:2] @ d) - s0                                                                 # noqa: E731

    def level(s):
        """Heights of the chords over a point."""
        out = []
        for m in chords:
            (a, za), (b, zb) = sorted(((S(m.a), float(m.a[2])), (S(m.b), float(m.b[2]))))
            if a - 1e-6 <= s <= b + 1e-6:
                out.append(za + (zb - za) * (s - a) / max(b - a, 1e-9))
        return min(out), max(out)
    top, bot = set(), set()
    for m in chords:
        z = float(m.a[2] + m.b[2]) / 2
        lo, hi = level((S(m.a) + S(m.b)) / 2)
        for on, side in ((z >= hi - 0.01, top), (z <= lo + 0.01, bot)):
            if on:
                side.update((round(S(p), 4), round(float(p[2]), 4)) for p in (m.a, m.b))
    nodes = {n for m in ms for n in (m.i, m.j)}
    cols = [m for m in ctx.members if m.col and (m.i in nodes or m.j in nodes)]
    z0, z1 = min(float(min(m.a[2], m.b[2])) for m in ms), max(float(max(m.a[2], m.b[2])) for m in ms)
    crossing = [(n, p) for ax, g in ((0, ctx.gx), (1, ctx.gy)) if abs(d[ax]) > 0.999 for n, p in g]
    grid = [(n, p - s0) for n, p in crossing]

    def build(scale):
        k = 1000.0 / scale
        R = Rec(f"{T['name']}" + (f"  ({T['n']} No.)" if T["n"] > 1 else ""), f"{_where(T['at'])}   SCALE 1:{scale:g}".strip(), T["ng"])
        Q = lambda p: np.array([S(p) * k, float(p[2]) * k])                                             # noqa: E731
        lab = Labels()
        for m in cols:
            pts = m.plan_outline()
            w = max(q[0] * d[0] + q[1] * d[1] for q in pts) - min(q[0] * d[0] + q[1] * d[1] for q in pts)
            a, b = max(float(min(m.a[2], m.b[2])), z0 - 0.45), min(float(max(m.a[2], m.b[2])), z1 + 0.45)
            if b - a < 1e-3:
                continue
            x = S(m.a) * k
            R.rect(x - w * k / 2, a * k, x + w * k / 2, b * k, w=0.13, color=GREY, fill="#f3f4f6")
            for y, cut in ((a, float(min(m.a[2], m.b[2])) < z0 - 0.46), (b, float(max(m.a[2], m.b[2])) > z1 + 0.46)):
                if cut:
                    _break(R, x - w * k / 2, x + w * k / 2, y * k)
        for group in (webs, chords):
            back = -max(m.depth for m in chords) / 2 * k if group is webs else 0.0           # the webs end inside the chords
            _union(R, [(_bar(Q(m.a), Q(m.b), m.depth * k, back, back), RED if m.ng else INK, NG_FILL if m.ng else None) for m in group], w=0.16)
        for m in ms:
            R.line(*Q(m.a), *Q(m.b), w=0.07, color=GREY, dash=(2.5, 0.7, 0.5, 0.7))
        x0, y0, x1, y1 = R.bounds()
        # one mark per piece; the chords with size and slope
        for g, size in ((chords, 6.2), (webs, 5.6)):
            for c, a, b in chains(g, lambda m: m.piece, lambda *_: False):
                m, p, q = c[0], Q(a), Q(b)
                if p[0] > q[0]:
                    p, q = q, p
                L = float(np.linalg.norm(q - p))
                u = (q - p) / L
                ang = _readable(math.degrees(math.atan2(u[1], u[0])))
                r = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
                n = np.array([-r[1], r[0]])
                w = m.depth * k / 2
                s = f"{m.piece} {m.note}".strip()
                if m.role == "chord":
                    s += f"   {short(m.sec)}   L = {float(np.linalg.norm(b - a)) * 1000:,.0f}"
                    s += f"   SLOPE {math.degrees(math.asin(min(1.0, abs(u[1])))):.1f}°" if abs(u[1]) > 2e-3 else ""
                    if text_width(s, size) > L:
                        s = f"{m.piece} {m.note}".strip()
                over = m.role == "chord" and any(abs(z - float(a[2])) < 0.02 or abs(z - float(b[2])) < 0.02 for _, z in top)
                off = [w + 1.0, -w - 2.9]
                cand = [(*(p + u * L * t + n * o), "middle", ang) for t in (0.5, 0.4, 0.6, 0.3, 0.7) for o in (off if over or m.role != "chord" else off[::-1])]
                if m.role != "chord" and L > text_width(s, size) + 4 and w * 2 > 2.6:
                    cand.insert(0, (*(p + u * L * 0.5 - n * 0.75), "middle", ang))
                lab.put(cand, s, size, m.role == "chord", RED if m.ng else INK, must=m.role == "chord" or m.ng)
        # depths between the chord centrelines, panel points, levels, grid
        ends = [min(v for v, _ in top | bot), max(v for v, _ in top | bot)]
        deep = max(sorted(v for v, _ in top | bot), key=lambda v: round(level(v)[1] - level(v)[0], 3))
        xl, xr = min(x0, -2.0) - 5, x1 + 5
        for s, x in ((ends[0], xl), (ends[1], xr)):
            lo, hi = level(s)
            if hi - lo > 0.02:
                R.dim(x, lo * k, x, hi * k, f"{(hi - lo) * 1000:.0f}")
        lo, hi = level(deep)
        if hi - lo > max((level(e)[1] - level(e)[0]) for e in ends) + 0.02:
            R.dim(deep * k, lo * k, deep * k, hi * k, f"{(hi - lo) * 1000:.0f}")
        for s, x, an in ((ends[0], xl - 5, "end"), (ends[1], xr + 5, "start")):
            for z in sorted({round(v, 3) for v in level(s)}):
                R.text(x, z * k - 0.8, f"C.L. EL {z:+.3f}", 5.6, an, color=BLUE)
        yb, yt = min(y0, lab.rec.bounds()[1] if lab.rec.ops else y0) - 4.5, max(y1, lab.rec.bounds()[3] if lab.rec.ops else y1) + 4.5
        sb, st = sorted({v for v, _ in bot} | set(ends)), sorted({v for v, _ in top} | set(ends))
        yo = yb - 5.0 if len(sb) > 2 else yb
        for n, v in grid:
            if ends[0] - 0.02 <= v <= ends[1] + 0.02:
                R.line(v * k, y1 + 1.5, v * k, yo - 2, w=0.1, color=GREY, dash=(4, 0.8, 0.6, 0.8))
                R.circle(v * k, yo - 5.2, 3.2, w=0.25)
                R.text(v * k, yo - 6.3, n, 7.5, bold=True)
        for vs, y in ((sb, yb), (st, yt)):
            if y == yb or st != sb:
                for a, b in zip(vs, vs[1:]):
                    R.dim(a * k, y, b * k, y, f"{(b - a) * 1000:.0f}", 5.6)
        if len(sb) > 2:
            R.dim(sb[0] * k, yo, sb[-1] * k, yo, f"{(sb[-1] - sb[0]) * 1000:.0f}")
        lab.flush(R)
        return R
    return build


def truss_table(ctx, T: dict) -> Rec:
    ids, rows, red, total = {m.id for m in T["members"]}, [], set(), 0.0
    for p in pieces(ctx):
        n = sum(1 for c in p["members"] if set(c) & ids)
        if n:
            if any(m.ng for m in T["members"] if m.piece == p["mark"]):
                red.add(len(rows))
            rows.append([p["mark"], short(p["sec"]), p["role"], f"{p['L']:,.0f}", str(n), f"{p['kg'] * n:.0f}"])
            total += p["kg"] * n
    rows.append(["TOTAL", "", "", "", "", f"{total:,.0f}"])
    return table(f"PIECES OF ONE {T['name'].split(',')[0]}", [("Mark", 13), ("Section", 26), ("Use", 12), ("Length (mm)", 17), ("Pcs", 8), ("kg", 10)], rows, red=red)


# ------------------------------------------------------------------------------------------------ base plates and joints
def weld(R: Rec, x, y, tx, ty, size: float, tail: str = ""):
    """Fillet weld symbol, welded all round: arrow at (x, y), reference line from (tx, ty)."""
    right = tx >= x
    e = 12.0 if right else -12.0
    R.leader(x, y, tx, ty, "", shelf=0)
    R.line(tx, ty, tx + e, ty, w=0.15)
    R.circle(tx, ty, 0.9, w=0.15, fill="#ffffff")
    m = tx + e * 0.55
    R.poly([(m, ty), (m, ty - 2.0), (m + 2.0, ty)], w=0.15)
    R.text(m - 0.7, ty - 2.2, f"{size:g}", 5.8, "end")
    if tail:
        R.text(tx + e + (0.8 if right else -0.8), ty - 0.8, tail, 5.6, "start" if right else "end")


def key_plan(ctx, T: dict, width=60.0, height=32.0) -> Rec:
    """Where the trusses of this type stand: columns and grid small, the trusses as heavy lines."""
    R = Rec()
    x0, y0, x1, y1 = float(ctx.lo[0]), float(ctx.lo[1]), float(ctx.hi[0]), float(ctx.hi[1])
    k = min(width / max(x1 - x0, 1e-3), height / max(y1 - y0, 1e-3))
    for ax, g in ((0, ctx.gx), (1, ctx.gy)):
        for n, p in g:
            a, b = ((p * k, y0 * k - 2), (p * k, y1 * k + 2)) if ax == 0 else ((x0 * k - 2, p * k), (x1 * k + 2, p * k))
            R.line(*a, *b, w=0.09, color=GREY, dash=(3, 0.7, 0.5, 0.7))
            c = (p * k, y1 * k + 4.4) if ax == 0 else (x0 * k - 4.4, p * k)
            R.circle(*c, 2.4, w=0.18)
            R.text(c[0], c[1] - 0.8, n, 5.6, bold=True)
    for m in ctx.members:
        if m.col:
            R.rect(m.a[0] * k - 0.6, m.a[1] * k - 0.6, m.a[0] * k + 0.6, m.a[1] * k + 0.6, w=0.1, fill=INK)
    for part in T["all"]:
        s = [(float(p[:2] @ T["d"]), p) for m in part for p in (m.a, m.b)]
        a, b = min(s, key=lambda q: q[0])[1], max(s, key=lambda q: q[0])[1]
        R.line(a[0] * k, a[1] * k, b[0] * k, b[1] * k, w=0.8, color=RED if T["ng"] else BLUE)
    _, y, _, _ = R.bounds()
    R.text((x0 + x1) / 2 * k, y - 4, f"KEY PLAN: {T['name']}", 6.4, bold=True)
    return R


def _status_text(items) -> tuple[str, bool]:
    bad = [i for i in items if i["status"] == "fail"]
    if bad:
        w = max(bad, key=lambda i: i["util"] or 0)
        c = max(w["checks"], key=lambda c: c["ratio"], default=None)
        return ng_text(w["util"]) + (f", {c['name']}" if c and c["ratio"] > 1 else ""), True
    if any(i["status"] == "not_covered" for i in items):
        return "NOT COVERED by the check", True
    return f"checked, largest ratio {max((i['util'] or 0) for i in items):.2f}", False


def base_plate_groups(conn: dict) -> list[dict]:
    """Equal base plates (column, plate, concrete) -> [{"name", "items", "status", "g"}]."""
    by: OrderedDict = OrderedDict()
    for b in conn["base_plates"]:
        g = b.get("geometry")
        by.setdefault((b["section"], tuple((k, v) for k, v in (g or {}).items())), []).append(b)
    out = []
    for k, items in enumerate(by.values()):
        text, bad = _status_text(items)
        out.append({"name": f"BP-{k + 1}", "items": items, "text": text, "bad": bad, "g": items[0].get("geometry")})
    return out


def _bolts(g):
    xs = [-g["gx"] / 2 + g["gx"] * i / (g["nx"] - 1) for i in range(g["nx"])]
    ys = [-g["gy"] / 2 + g["gy"] * i / (g["ny"] - 1) for i in range(g["ny"])]
    return sorted({(round(x, 3), round(y, 3)) for x in xs for y in (ys[0], ys[-1])} | {(round(x, 3), round(y, 3)) for x in (xs[0], xs[-1]) for y in ys})


def base_plate_plan(q: dict, scale=5) -> Rec:
    g, k = q["g"], 1 / scale
    R = Rec(f"{q['name']}  BASE PLATE PLAN", f"SCALE 1:{scale}", q["bad"])
    Bx, By, cb, ch, t = (g[v] * k / 2 for v in ("Bx", "By", "col_b", "col_h", "col_t"))
    R.rect(-Bx, -By, Bx, By, w=0.35)
    R.rect(-cb, -ch, cb, ch, w=0.25, fill=CUT)
    R.rect(-cb + 2 * t, -ch + 2 * t, cb - 2 * t, ch - 2 * t, w=0.18, fill="#ffffff")
    for x, y in _bolts(g):
        r = g["d"] * k / 2
        R.circle(x * k, y * k, r, w=0.25, fill="#ffffff")
        for a, b in ((1, 0), (0, 1)):
            R.line(x * k - a * (r + 1), y * k - b * (r + 1), x * k + a * (r + 1), y * k + b * (r + 1), w=0.09, color=GREY)
    for a, b in ((Bx + 4, 0), (0, By + 4)):
        R.line(-a, -b, a, b, w=0.09, color=GREY, dash=(4, 0.8, 0.6, 0.8))
    for x, s in ((-Bx - 6, -1), (Bx + 6, 1)):                       # section mark
        R.line(x - 2, 0, x + 2, 0, w=0.5)
        R.text(x + s * 3.4, -1.1, "1", 7.5, bold=True)
    gx, gy = g["gx"] * k / 2, g["gy"] * k / 2
    f = lambda v: f"{v:.0f}"                                                                            # noqa: E731
    for y, vs in ((-By - 5, (-Bx, -gx, gx, Bx)), (-By - 10, (-Bx, Bx))):
        for a, b in zip(vs, vs[1:]):
            R.dim(a, y, b, y, f((b - a) * scale))
    for x, vs in ((-Bx - 14, (-By, -gy, gy, By)), (-Bx - 19, (-By, By))):
        for a, b in zip(vs, vs[1:]):
            R.dim(x, a, x, b, f((b - a) * scale))
    R.leader(gx, gy, Bx + 5, By + 3, [f"{g['n']}-M{g['d']:.0f} J-BOLT", f"{g['nx']} rows along X, {g['ny']} along Y"], shelf=2)
    R.leader(Bx * 0.6, -By, Bx + 5, -By - 2, f"PL {g['Bx']:.0f} × {g['By']:.0f} × {g['t']:.0f}", shelf=2)
    weld(R, cb, ch * 0.35, Bx + 5, By - 6, g["weld"])
    R.text(0, By + 5.5, "Y", 6, color=BLUE)
    R.text(Bx + 13.5, -1, "X", 6, color=BLUE)
    return R


def base_plate_section(q: dict, bp: dict, scale=10) -> Rec:
    g, k = q["g"], 1 / scale
    R = Rec("SECTION 1-1", f"SCALE 1:{scale}", q["bad"])
    ped = bp.get("pedestal") or None
    b0 = min(float(ped["bx"]) * 1000 if ped else 1e9, 800.0)
    foot = q["items"][0].get("footing") or {}
    hp = float(ped.get("h") or 0) * 1000 if ped else 0.0
    B, t = float(foot.get("B") or 0.8) * 1000, float(foot.get("t") or 0) * 1000
    deep = g["hef"] + 120
    # concrete: pedestal on the footing, or the footing alone
    clip = 420.0
    half = min(b0 / 2, clip) if ped else min(B / 2, clip)
    low = -max(deep, min(hp, deep + 60)) if ped else -(t or deep)
    R.rect(-half * k, low * k, half * k, 0, w=0, fill="#f1f2f4")
    R.line(-half * k, 0, half * k, 0, w=0.35)
    for s in (-1, 1):
        if ped or B / 2 <= clip:
            R.line(s * half * k, low * k, s * half * k, 0, w=0.35)
        else:
            _vbreak(R, s * half * k, low * k, 0)
    if not ped and t:
        R.line(-half * k, low * k, half * k, low * k, w=0.35)
    else:
        _break(R, -half * k, half * k, low * k)
    yg, yp = g["grout"], g["grout"] + g["t"]
    Bx, cb, ct = g["Bx"] / 2, g["col_b"] / 2, g["col_t"]
    if g["grout"]:
        R.rect(-(Bx + 15) * k, 0, (Bx + 15) * k, yg * k, w=0.13, fill="#dfe3e8")
    R.rect(-Bx * k, yg * k, Bx * k, yp * k, w=0.25, fill=CUT)
    zt = yp + 260
    for s in (-1, 1):
        R.rect(s * cb * k, yp * k, s * (cb - ct) * k, zt * k, w=0.2, fill=CUT)
    _break(R, -cb * k, cb * k, zt * k)
    d, r = g["d"], 1.5 * g["d"]
    for s in (-1, 1):
        x = s * g["gx"] / 2
        R.poly([(x * k, (yp + 2.6 * d) * k), (x * k, (-g["hef"] + r) * k)]
               + [((x - s * r + s * a) * k, (-g["hef"] + r + b) * k) for a, b in _arc(0, 0, r, 0, -90)] + [((x - s * g["eh"]) * k, -g["hef"] * k)],
               w=d * k, color="#3b4452", closed=False)
        R.rect((x - 1.6 * d) * k, yp * k, (x + 1.6 * d) * k, (yp + 0.35 * d) * k, w=0.15, fill="#ffffff")
        R.rect((x - 0.85 * d) * k, (yp + 0.35 * d) * k, (x + 0.85 * d) * k, (yp + 1.2 * d) * k, w=0.15, fill="#ffffff")
    xr = max(half, Bx + 15) * k + 5
    R.dim(xr, -g["hef"] * k, xr, 0, f"hef {g['hef']:.0f}")
    xe = -g["gx"] / 2
    R.dim(xe * k, (-g["hef"] - 45) * k, (xe + g["eh"]) * k, (-g["hef"] - 45) * k, f"eh {g['eh']:.0f}", 5.6)
    R.dim(-g["gx"] / 2 * k, (zt + 40) * k, g["gx"] / 2 * k, (zt + 40) * k, f"{g['gx']:.0f}")
    xl = (Bx + 40) * k
    R.leader(Bx * k, (yg + g["t"] / 2) * k, xl + 4, (yp + 75) * k, f"PL t = {g['t']:.0f}", shelf=2)
    if g["grout"]:
        R.leader((Bx + 15) * k, yg / 2 * k, xl + 4, (yp + 20) * k, f"GROUT {g['grout']:.0f}", shelf=2)
    weld(R, cb * k, yp * k, xl + 4, (yp + 150) * k, g["weld"])
    R.leader(-(cb - ct / 2) * k, (yp + 200) * k, -(Bx + 40) * k, (yp + 225) * k, short_name(q["items"][0]["section"]), shelf=2)
    R.leader((-g["gx"] / 2 - 1.6 * d) * k, (yp + 0.2 * d) * k, -(Bx + 40) * k, (yp + 90) * k, ["PLATE WASHER, WELDED", "(needed by the shear check)"], 5.4, shelf=2)
    R.text(0, low * k - 4, f"PEDESTAL {float(ped['bx']) * 1000:.0f} × {float(ped['by']) * 1000:.0f}" if ped else
           f"FOOTING t = {t:.0f}" if t else "CONCRETE SIZE NOT IN THE MODEL", 5.8, bold=True)
    return R


def short_name(s: str) -> str:
    return s.rsplit(" ", 1)[0] if s.rsplit(" ", 1)[-1][:2] in ("SS", "SM", "ST", "S2", "S3", "A3", "A5", "A9") else s


def base_plate_table(q: dict, bp: dict) -> Rec:
    g, names = q["g"], sorted({re.sub(r"^Footing ", "", str(i["label"])) for i in q["items"]}, key=natural)
    lines = [names[i:i + 7] for i in range(0, len(names), 7)]
    rows = [["Columns", [f"{len(q['items'])} No., {short_name(q['items'][0]['section'])}"] + [", ".join(v) for v in lines[:4]] + (["..."] if len(lines) > 4 else [])],
            ["Plate", f"{g['Bx']:.0f} × {g['By']:.0f} × {g['t']:.0f} mm, fy {bp['fy']:g} MPa"],
            ["J-bolts", [f"{g['n']}-M{g['d']:.0f}, fy {bp['bolt_fy']:g}, fu {bp['bolt_fu']:g} MPa", f"embedment hef {g['hef']:.0f}, hook eh {g['eh']:.0f} mm"]],
            ["Spacing", f"X {g['gx']:.0f}, Y {g['gy']:.0f} mm"], ["Grout", f"{g['grout']:.0f} mm" if g["grout"] else "none"],
            ["Weld", f"fillet {g['weld']:.0f} mm all round, FEXX {bp['FEXX']:g} MPa"], ["Concrete", f"fc' {g['fc']:g} MPa (cylinder)"], ["Check", q["text"]]]
    return table(f"{q['name']}  (sizes entered in the program)", [("Item", 16), ("Value", 70)], rows + _flag_rows(q["items"], 78), red={7} if q["bad"] else None)


def joint_groups(ctx, conn: dict) -> list[dict]:
    """Equal truss-to-column joints; one drawing each."""
    sec = {m.id: m for m in ctx.members}
    by: OrderedDict = OrderedDict()
    for j in conn["joints"]:
        by.setdefault((j["kind"], j["column_section"], tuple(sorted({sec[c].sid for c in j["chords"]}))), []).append(j)
    out = []
    for k, items in enumerate(by.values()):
        text, bad = _status_text(items)
        out.append({"name": f"J-{k + 1}", "items": items, "text": text, "bad": bad, "kind": items[0]["kind"]})
    return out


def joint_views(ctx, q: dict, tc: dict, scale=10) -> list[Rec]:
    """The joint seen across each truss that meets the column: column, chord, true sizes and slope."""
    k = 1000.0 / scale
    side = q["kind"] == "side"
    by = {m.id: m for m in ctx.members}
    j = max(q["items"], key=lambda i: (len(i["chords"]), i["util"] or 0))
    col, p, planes = by[j["column"]], ctx.xyz[j["node"]], []
    for m in ctx.members:
        if m.type != "truss" or m.role != "chord" or j["node"] not in (m.i, m.j):
            continue
        v = (m.b if m.i == j["node"] else m.a) - p
        d = v[:2] / np.linalg.norm(v[:2])
        pl = next((x for x in planes if abs(float(x[0] @ d)) > 0.9), None)
        if pl is None:
            planes.append(pl := (d, []))
        pl[1].append((m, v))
    out = []
    for i, (d0, chords) in enumerate(planes):
        R = Rec(f"{q['name']}  {'CHORD ON THE COLUMN FACE' if side else 'CHORD ON THE CAP PLATE'}" + (f", VIEW {i + 1}" if len(planes) > 1 else ""), f"SCALE 1:{scale}", q["bad"])
        pts = col.plan_outline()
        w = (max(a * d0[0] + b * d0[1] for a, b in pts) - min(a * d0[0] + b * d0[1] for a, b in pts)) * k / 2
        m0, v0 = chords[0]
        s0 = float(v0[:2] @ d0)
        g = float(v0[2]) / s0                                      # slope of the chord
        hc, cap = m0.depth * k / 2 * math.hypot(1, g), tc["cap_t"] * k * math.hypot(1, g)
        if side:
            ylow, ytop = -hc - 22.0, hc + 18.0
            R.rect(-w, ylow, w, ytop, w=0.25, fill="#f3f4f6")
            _break(R, -w, w, ytop)
        else:
            ylow = -hc - cap - 30.0
            R.poly([(-w, ylow), (w, ylow), (w, w * g - hc - cap), (-w, -w * g - hc - cap)], w=0.25, fill="#f3f4f6")
            e = w + 2
            R.poly([(-e, -e * g - hc - cap), (e, e * g - hc - cap), (e, e * g - hc), (-e, -e * g - hc)], w=0.2, fill=CUT)
        _break(R, -w, w, ylow)
        through = not side and len(chords) > 1
        for m, v in chords:
            s, z = float(v[:2] @ d0), float(v[2])
            u = np.array([s, z]) / math.hypot(s, z)
            sgn = 1 if s > 0 else -1
            h = m.depth * k / 2 * math.hypot(1, z / s)
            xa, xb = sgn * w if side else 0.0 if through else -sgn * w, sgn * (w + 34.0)
            ya, yb = xa * z / s, xb * z / s
            R.poly([(xa, ya - h), (xb, yb - h), (xb, yb + h), (xa, ya + h)], w=0, fill="#ffffff")
            for f in (-h, h):
                R.line(xa, ya + f, xb, yb + f, w=0.25)
            if not through:
                R.line(xa, ya - h, xa, ya + h, w=0.25)
            _vbreak(R, xb, yb - h, yb + h)
            at = u * (w + 20.0)
            R.text(float(at[0]), float(at[1]) - 0.8, short(m.sec), 5.8, bold=True)
        R.text(0, ylow - 4.2, short(col.sec), 5.8, bold=True)
        sgn = 1 if s0 > 0 else -1
        if side:
            y = sgn * w * g + hc
            weld(R, sgn * w, y, sgn * (w + 9), y + 8, tc["weld"] * 1000)
        else:
            weld(R, w, w * g - hc - cap, w + 10, -hc - cap - 11, tc["weld"] * 1000)
            R.leader(-w - 2, -(w + 2) * g - hc - cap / 2, -w - 9, -hc - cap - 9, [f"CAP PL t = {tc['cap_t'] * 1000:.0f}", "plan size: not in the program"], 5.6, shelf=2)
        out.append(R)
    return out


def _flag_rows(items, width) -> list:
    """Warnings of the check; member names in front of a text are left out so equal ones show once."""
    seen = dict.fromkeys(re.sub(r"^[^\s:]+: ", "", f["text"]) for i in items for f in i["flags"] if f["level"] in ("warn", "error"))
    return [["Note", wrap_text(s, width)] for s in list(seen)[:4]]


def joint_table(ctx, q: dict, tc: dict) -> Rec:
    names = [_grid_name(ctx, i["x"], i["y"]) for i in q["items"]]
    at = wrap_text(", ".join(names), 74)
    zs = sorted({round(i["z"], 2) for i in q["items"]})
    lv = f"EL {zs[0]:+.2f}" + (f" to {zs[-1]:+.2f}" if len(zs) > 1 else "")
    rows = [["Joints", [f"{len(names)} No., {lv}, columns"] + at[:3] + (["..."] if len(at) > 3 else [])],
            ["Weld", f"fillet {tc['weld'] * 1000:.0f} mm all round, FEXX {tc['FEXX']:g} MPa"], ["Check", q["text"]]]
    return table(q["name"] + "  (sizes entered in the program)", [("Item", 14), ("Value", 60)], rows + _flag_rows(q["items"], 74), red={2} if q["bad"] else None)


def entered(model: dict) -> dict:
    """Which joints have sizes in the model."""
    c = model.get("connections") or {}
    return {"base_plate": bool(c.get("base_plate")), "truss_column": bool(c.get("truss_column"))}


def connection_points(ctx, conn: dict | None) -> list[str]:
    """Open points of the joints whose sizes were entered."""
    on = entered(ctx.model)
    out = []
    for q, lab in ([(q, "Base plate") for q in base_plate_groups(conn)] if conn and on["base_plate"] else []) + \
                  ([(q, "Truss-to-column joint") for q in joint_groups(ctx, conn)] if conn and on["truss_column"] else []):
        if q["bad"]:
            n = sum(i["status"] in ("fail", "not_covered") for i in q["items"])
            why = next((re.sub(r"^[^\s:]+: ", "", f["text"]) for i in q["items"] for f in i["flags"] if f["level"] == "error"), "")
            out.append(f"{lab} {q['name']} ({n} of {len(q['items'])}): {q['text']}" + (f", {why}" if why and "NOT" in q["text"] else ""))
    return out


# ------------------------------------------------------------------------------------------------------------------ sheets
def steel_sheets(ctx, conn: dict | None = None) -> list[Sheet]:
    """Sections and pieces, trusses, base plates and joints."""
    if not pieces(ctx):
        return []
    tabs = section_schedule(ctx)
    out = _sheets(tabs + piece_list(ctx, AH - sum(t.size()[1] + 8 for t in tabs)), "หน้าตัดเหล็กและรายการชิ้นส่วน", "STEEL SECTIONS AND PIECE LIST", "steel")
    ts = trusses(ctx) if ctx.flat is None else []
    if ts:
        from .drawing_sheet import fit_scale
        builds = [truss_view(ctx, t) for t in ts[:MAX_TRUSSES]]
        note = Rec()
        note.text(0, 0, "Gussets, web welds and splices are not designed and not drawn."
                  + ("  Joints at the columns: {@joints}." if conn and entered(ctx.model)["truss_column"] else "")
                  + (f"  {len(ts) - MAX_TRUSSES} more truss types are on the elevations only." if len(ts) > MAX_TRUSSES else ""), 5.8, "start")
        cells = [Cell([fit_scale(b, AW, AH * 0.62, largest=25)[0], Cell([truss_table(ctx, t), key_plan(ctx, t)], gap=35.0), note], down=True, gap=3.5) for b, t in zip(builds, ts)]
        out += _sheets(cells, "แบบขยายโครงถัก", "TRUSS DETAILS", "trusses")
    on = entered(ctx.model)
    if conn and on["base_plate"]:
        bp, cells = conn["inputs"]["base_plate"], []
        sup = {s["node"]: s for s in ctx.model.get("supports", [])}
        for q in base_plate_groups(conn):
            if q["g"]:
                q["items"][0]["footing"] = (sup.get(q["items"][0]["node"]) or {}).get("footing")
                cells.append(Cell([base_plate_plan(q), base_plate_section(q, bp), base_plate_table(q, bp)], gap=12.0))
        if cells:
            out += _sheets(cells, "แบบขยายแผ่นรองเสาและสลักยึด", "BASE PLATES AND ANCHOR BOLTS", "plates")
    if conn and on["truss_column"]:
        tc = conn["inputs"]["truss_column"]
        cells = [Cell([Cell(joint_views(ctx, q, tc), gap=14.0), joint_table(ctx, q, tc)], down=True, gap=5.0) for q in joint_groups(ctx, conn) if q["items"][0]["chords"]]
        if cells:
            out += _sheets(cells, "แบบขยายจุดต่อโครงถักกับเสา", "TRUSS-TO-COLUMN JOINTS", "joints")
    return out


__all__ = ["pieces", "section_figure", "section_schedule", "piece_list", "trusses", "truss_view", "base_plate_groups", "joint_groups", "connection_points",
           "entered", "steel_sheets"]
