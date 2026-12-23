"""Pitched steel roofs for the house generator.

Hip and gable roofs (``region_roof``) cover one connected group of roof bays, of any rectilinear shape (L, T, U...),
as a single roof with equal pitch on every slope. The roof surface is the straight skeleton of the plan outline:
each eave edge rises inwards at the roof pitch, its two ends move along 45-degree lines (inwards at a convex corner:
hip; outwards at a re-entrant corner: valley), and the height at a point is that of the first slope to reach it.
Edges with no slope are
  * gable ends (``gable`` roofs: the short end edges of the plan; the ridge runs to them),
  * walls, where the roof meets a higher part of the house: a steel beam follows the roof along the wall.
Members:
  * rafters perpendicular to each eave at ``rafter_spacing`` or less (and on every grid line), from the wall-plate
    beam up to the ridge, a hip or a valley (jack rafters), continuous over the eave into the overhang;
  * ridge beams, hip and valley rafters along the skeleton; king posts under the ridge where it crosses a beam line;
  * purlins parallel to each eave at ``purlin_spacing`` (plan), and a fascia purlin at the overhang tip.
The roof load goes to the purlins by tributary band (roof covering per sloped area, roof live per plan area),
and from them to the rafters through the frame analysis.

Shed roofs (``shed_roof``) stay one plane per rectangle of roof bays, sloping away from the higher part of the house,
with roof beams on posts on every grid line they cross, rafters and purlins.
"""
from __future__ import annotations

import math

import numpy as np

KG = 0.00980665
TOL = 1e-6


def _cross(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def _bisect(ok, a, b, n=60):
    """Largest x in [a, b] with ok(x), given ok(a) and not ok(b)."""
    for _ in range(n):
        m = 0.5 * (a + b)
        if ok(m):
            a = m
        else:
            b = m
    return a


def _span(lines, lo=-math.inf, hi=math.inf):
    """The part of [lo, hi] where m t + k >= 0 for every (m, k), or None."""
    for m, k in lines:
        if m > 1e-12:
            lo = max(lo, -k / m)
        elif m < -1e-12:
            hi = min(hi, -k / m)
        elif k < 0:
            return None
    return (lo, hi) if lo <= hi else None


class _Edge:
    def __init__(self, p0, d, n, L, wall):
        self.p0, self.d, self.n, self.L, self.wall = np.array(p0, float), np.array(d, float), np.array(n, float), L, wall
        self.f = (float(p0[0]), float(p0[1]), float(d[0]), float(d[1]), float(n[0]), float(n[1]))
        self.kind = "eave"
        self.eps = [0, 0]
        self.nb = [None, None]
        self.convex = [False, False]

    def end(self, k):
        return self.p0 + (self.L if k else 0.0) * self.d


class _Outline:
    """Boundary edges of a set of bays, with corner types and the skeleton height function."""

    def __init__(self, bays, xs, ys, wall_out):
        S = set(bays)
        self.bays = [(xs[i], xs[i + 1], ys[j], ys[j + 1]) for i, j in S]
        units = {}
        for i, j in S:
            for orient, c, a, b, ns, out in (("h", ys[j], xs[i], xs[i + 1], 1, (i, j - 1)), ("h", ys[j + 1], xs[i], xs[i + 1], -1, (i, j + 1)),
                                             ("v", xs[i], ys[j], ys[j + 1], 1, (i - 1, j)), ("v", xs[i + 1], ys[j], ys[j + 1], -1, (i + 1, j))):
                if out in S:
                    continue
                units.setdefault((orient, c, ns, bool(wall_out(*out))), []).append((a, b))
        self.edges = []
        for (orient, c, ns, wall), segs in units.items():
            segs.sort()
            runs = [list(segs[0])]
            for a, b in segs[1:]:
                if abs(a - runs[-1][1]) < TOL:
                    runs[-1][1] = b
                else:
                    runs.append([a, b])
            for a, b in runs:
                if orient == "h":
                    self.edges.append(_Edge((a, c), (1, 0), (0, ns), b - a, wall))
                else:
                    self.edges.append(_Edge((c, a), (0, 1), (ns, 0), b - a, wall))
        at = {}
        for e in self.edges:
            for k in (0, 1):
                at.setdefault(tuple(np.round(e.end(k), 6)), []).append(e)
        for e in self.edges:
            for k in (0, 1):
                others = [f for f in at[tuple(np.round(e.end(k), 6))] if f is not e]
                perp = [f for f in others if abs(f.d @ e.d) < 0.5]
                nb = perp[0] if perp else (others[0] if others else None)
                e.nb[k] = nb
                into = e.d if k == 0 else -e.d
                e.convex[k] = bool(nb is not None and abs(nb.d @ e.d) < 0.5 and nb.n @ into > 0)

    def classify(self, kind, ridge):
        for e in self.edges:
            e.kind = "wall" if e.wall else "eave"
        if kind == "gable":
            # a gable end: an end edge (convex corners at both ends) no longer than the edges beside it. When it is as
            # long as a side that could also be an end (a square block), the ridge direction decides.
            cand = lambda f: f.kind == "eave" and all(f.convex) and all(nb is not None for nb in f.nb)
            for e in self.edges:
                if not cand(e):
                    continue
                adj = min(nb.L for nb in e.nb)
                tied = [nb for nb in e.nb if abs(nb.L - e.L) < TOL]
                along_x = abs(e.d[0]) > 0.5            # edge runs along X: gable if the ridge runs along Y
                if e.L < adj - TOL or (tied and not any(cand(nb) for nb in tied)) or \
                        (tied and e.L <= adj + TOL and along_x == (ridge == "y")):
                    e.kind = "gable"
        for e in self.edges:
            for k in (0, 1):
                nb = e.nb[k]
                if e.kind != "eave" or nb is None or nb.kind != "eave" or abs(nb.d @ e.d) > 0.5:
                    e.eps[k] = 0
                else:
                    e.eps[k] = 1 if e.convex[k] else -1
        self.eaves = [e for e in self.edges if e.kind == "eave"]

    def inside(self, q):
        x, y = float(q[0]), float(q[1])
        return any(a - 1e-9 <= x <= b + 1e-9 and c - 1e-9 <= y <= d + 1e-9 for a, b, c, d in self.bays)

    def reach(self, e, q):
        """Offset distance at which the slope of eave e reaches plan point q, or None if it never does."""
        rx, ry = float(q[0]) - e.f[0], float(q[1]) - e.f[1]
        s = rx * e.f[4] + ry * e.f[5]
        if s < -1e-9:
            return None
        a = rx * e.f[2] + ry * e.f[3]
        if a < s * e.eps[0] - 1e-9 or a > e.L - s * e.eps[1] + 1e-9:
            return None
        return s

    def height(self, q):
        """(offset s of the roof surface at q, eaves whose slope reaches q at that offset)."""
        found = [(s, e) for e in self.eaves if (s := self.reach(e, q)) is not None]
        if not found:
            return math.inf, []
        s0 = min(s for s, _ in found)
        return s0, [e for s, e in found if s - s0 < 1e-7]

    def on_line(self, q0, u, s0, ds, own=None):
        """(ok, end) along the line q0 + t u. ok(t): the point is inside the outline and no slope is lower there than the
        height s0 + t ds (and, with ``own``, that eave reaches it). end(t): how far ok holds on from t, given ok(t).
        Everything is linear in t, so the parts of the line that fail are worked out once, as intervals."""
        x, y, ux, uy = float(q0[0]), float(q0[1]), float(u[0]), float(u[1])
        free = [r for a, b, c, d in self.bays
                if (r := _span([(ux, x - a + 1e-9), (-ux, b - x + 1e-9), (uy, y - c + 1e-9), (-uy, d - y + 1e-9)]))]
        if own is not None:
            r = _span(self._reach_lines(own, x, y, ux, uy)[1])
            free = [(max(a, r[0]), min(b, r[1])) for a, b in free] if r else []
        cut = []
        for f in self.eaves:
            (g, c), lines = self._reach_lines(f, x, y, ux, uy)
            m, k = ds - g, s0 - c - 1e-9          # this slope is lower where m t + k > 0
            if (m > 0 or m < 0 or k > 0) and (r := _span(lines + [(m, k)])):
                cut.append((*r, m, k))

        def ok(t):
            for a, b, m, k in cut:
                if a <= t <= b and m * t + k > 0:
                    return False
            for a, b in free:
                if a <= t <= b:
                    return True
            return False

        def end(t):
            stop, grown = t, True
            while grown:                                  # out of the outline (the bays overlap at their edges)
                grown = False
                for a, b in free:
                    if a <= stop < b:
                        stop, grown = b, True
            # a slope that is lower only at a point (three slopes meeting, within the tolerance) is no end
            return min([stop, *(a for a, b, _, _ in cut if b - a > 1e-6 and b > t)])
        return ok, end

    @staticmethod
    def _reach_lines(e, x, y, ux, uy):
        """``reach`` along the line (x + t ux, y + t uy): the offset g t + c, and the conditions m t + k >= 0 for it."""
        px, py, dx, dy, nx, ny = e.f
        g, c = ux * nx + uy * ny, (x - px) * nx + (y - py) * ny
        h, a = ux * dx + uy * dy, (x - px) * dx + (y - py) * dy
        return (g, c), [(g, c + 1e-9), (h - g * e.eps[0], a - c * e.eps[0] + 1e-9),
                        (-h - g * e.eps[1], e.L - a - c * e.eps[1] + 1e-9)]

    def top(self, e, a):
        """Offset s* where the rafter of eave e at position a meets the ridge, a hip or a valley (or a wall)."""
        ok, end = self.on_line(e.p0 + a * e.d, e.n, 0.0, 1.0, own=e)
        # start a little above the tolerance: at an inner corner, 1e-9 would leave the rafter there to rounding
        return end(1e-7) if ok(1e-7) else 0.0


def _positions(L, grid, spacing):
    pts = sorted({0.0, L, *[g for g in grid if TOL < g < L - TOL]})
    out = []
    for a, b in zip(pts[:-1], pts[1:]):
        m = max(1, math.ceil((b - a) / spacing - 1e-9))
        out += [a + (b - a) * k / m for k in range(m)]
    return out + [L]


def _line_x(p, d, q, r):
    """Intersection of lines p + s d and q + u r (2-D), or None when parallel."""
    A = np.array([[d[0], -r[0]], [d[1], -r[1]]])
    if abs(np.linalg.det(A)) < 1e-9:
        return None
    s, _ = np.linalg.solve(A, q - p)
    return p + s * d


class _Face:
    """The slope of one eave edge in (a, s) coordinates: a along the eave, s = horizontal offset inwards."""

    def __init__(self, ol, e, o, tops):
        self.ol, self.e, self.o, self.cache = ol, e, o, dict(tops)

    def limits(self, a):
        e = self.e
        lowc = max([-math.inf] + ([-a] if e.eps[0] == -1 else []) + ([a - e.L] if e.eps[1] == -1 else []))
        highc = min([math.inf] + ([a] if e.eps[0] == 1 else []) + ([e.L - a] if e.eps[1] == 1 else []))
        return lowc, highc

    def stop(self, a):
        """Top of the slope at a (ridge, hip, valley or wall); 0 where the slope does not rise above the eave."""
        key = round(a, 9)
        if key not in self.cache:
            e, ol = self.e, self.ol
            lowc, _ = self.limits(a)
            s0 = max(0.0, lowc) + 1e-7
            ok, end = ol.on_line(e.p0 + a * e.d, e.n, 0.0, 1.0, own=e)
            self.cache[key] = end(s0) if ok(s0) else 0.0
        return self.cache[key]

    def band(self, a, low, high):
        """Width of the slope at a between offsets low and high (the overhang included)."""
        lowc, highc = self.limits(a)
        if (a < -1e-9 and self.e.eps[0] == 0) or (a > self.e.L + 1e-9 and self.e.eps[1] == 0):
            return 0.0                                     # past a gable end or a wall: no roof there
        bottom = max(lowc, -self.o)
        if max(low, bottom) >= min(high, highc):
            return 0.0
        top = min(highc, max(0.0, self.stop(a)))
        if a < -1e-9 or a > self.e.L + 1e-9:
            top = min(top, 0.0) if self.stop(a) <= 0 else top
        return max(0.0, min(high, top) - max(low, bottom))


def region_roof(M, p, kind, k, lv, bays, xs, ys, ze, room, secs, on_beam, label):
    """Hip or gable roof over one connected group of roof bays (any rectilinear outline)."""
    t = math.tan(math.radians(float(p["roof_pitch"])))
    cos = math.cos(math.radians(float(p["roof_pitch"])))
    o = float(p.get("overhang") or 0.0)
    s_raf = max(0.2, float(p.get("rafter_spacing") or 1.0))
    s_pur = max(0.2, float(p.get("purlin_spacing") or 1.0))
    q_sdl, q_ll = float(p.get("roof_sdl") or 0.0), float(p.get("roof_live_load") or 0.0)
    lvl = lv + 1
    ol = _Outline(bays, xs, ys, lambda i, j: room(k, i, j))
    ridge = p.get("ridge", "auto")
    if ridge == "auto":
        xs_b = [b[0] for b in ol.bays] + [b[1] for b in ol.bays]
        ys_b = [b[2] for b in ol.bays] + [b[3] for b in ol.bays]
        ridge = "x" if max(xs_b) - min(xs_b) >= max(ys_b) - min(ys_b) - TOL else "y"
    ol.classify(kind, ridge)
    if not ol.eaves:
        raise ValueError(f"Storey {k} roof {label}: no free edge to slope from; use a flat or shed roof there")
    where = f"storey {k} roof {label}"
    pt = lambda q, s: M.point((float(q[0]), float(q[1]), ze + s * t), lvl if abs(s) > 1e-9 else lv)

    def member(prefix, a, b, sec, role, name, loads=(), etype="beam"):
        secs.add(sec)
        M.add(prefix, a, b, sec, etype, role, lvl, f"{name} ({where})", loads=loads, mass_levels=(lv,))

    grid_x = lambda e: [((g - e.p0[0]) if abs(e.d[0]) > 0.5 else (g - e.p0[1])) for g in (xs if abs(e.d[0]) > 0.5 else ys)]

    # rafters (and their overhangs)
    tops = {}
    for e in ol.eaves:
        for a in _positions(e.L, grid_x(e), s_raf):
            s = ol.top(e, a)
            tops[(id(e), round(a, 9))] = s
            q = e.p0 + a * e.d
            at_wall = (a < TOL and e.nb[0] is not None and e.nb[0].kind == "wall") or \
                (a > e.L - TOL and e.nb[1] is not None and e.nb[1].kind == "wall")
            if s > 0.01 and not at_wall:   # along a wall the roof beam on the wall takes its place
                member("R", pt(q, 0.0), pt(q + s * e.n, s), "RF", "rafter", "Rafter")
            if o and (TOL < a < e.L - TOL or e.eps[0 if a < TOL else 1] == 0):
                member("R", pt(q - o * e.n, -o), pt(q, 0.0), "RF", "rafter", "Rafter overhang")

    # skeleton: candidate lines (hip / valley diagonals, ridge mid-lines, walls), vertices, members
    lines = []
    corners = {}
    for e in ol.edges:
        for kk in (0, 1):
            corners[tuple(np.round(e.end(kk), 9))] = e.end(kk)
    for e in ol.eaves:
        for kk in (0, 1):
            nb = e.nb[kk]
            if nb is not None and nb.kind == "eave" and abs(nb.d @ e.d) < 0.5:
                d = e.n + nb.n
                lines.append((e.end(kk), d / np.linalg.norm(d), "hip" if e.convex[kk] else "valley", None))
    for a_, e in enumerate(ol.eaves):
        for f in ol.eaves[a_ + 1:]:
            if e.n @ f.n < -0.5 and e.n @ (f.p0 - e.p0) > TOL:
                dist = float(e.n @ (f.p0 - e.p0))
                lines.append((e.p0 + 0.5 * dist * e.n, e.d, "ridge", None))
    for e in ol.edges:
        if e.kind != "eave":
            lines.append((e.p0, e.d, e.kind, e))
    uniq = []
    for ln in lines:
        if not any(abs(ln[1] @ u[1]) > 1 - 1e-9 and abs(_cross(ln[1], ln[0] - u[0])) < 1e-7 and ln[2] == u[2] for u in uniq):
            uniq.append(ln)
    lines = uniq
    cand = dict(corners)
    for a_, (p1, d1, _, _) in enumerate(lines):
        for (p2, d2, _, _) in lines[a_ + 1:]:
            x = _line_x(p1, d1, p2, d2)
            if x is not None:
                cand.setdefault(tuple(np.round(x, 9)), x)

    def on_edge(q, e):
        r = q - e.p0
        return abs(r @ e.n) < 1e-7 and -1e-7 <= r @ e.d <= e.L + 1e-7

    verts = []
    for key, q in cand.items():
        if not ol.inside(q):
            continue
        s, ow = ol.height(q)
        if key in corners:
            if math.isfinite(s):
                verts.append((q, s))   # 0 at an eave corner; the roof height where a gable or wall meets a wall
        elif len(ow) >= 3 or (len(ow) >= 2 and any(on_edge(q, e) for e in ol.edges if e.kind != "eave")):
            verts.append((q, s))
    info = {"storey": k, "type": kind, "bays": label, "ridge": ridge, "pitch": p["roof_pitch"],
            "eaves": len(ol.eaves), "gable_ends": sum(e.kind == "gable" for e in ol.edges),
            "walls": sum(e.kind == "wall" for e in ol.edges), "hips": 0, "valleys": 0, "ridges": 0}
    level_members = []   # horizontal skeleton members (for king posts)
    for p0, d, lk, edge in lines:
        if lk == "gable":
            continue
        on = sorted(((float((q - p0) @ d), q, s) for q, s in verts if abs(_cross(d, q - p0)) < 1e-6), key=lambda r: r[0])
        for (ua, qa, sa), (ub, qb, sb) in zip(on[:-1], on[1:]):
            if ub - ua < 1e-6:
                continue
            m = 0.5 * (qa + qb)
            sm, ow = ol.height(m)
            if lk == "wall":
                if not on_edge(m, edge) or not ow or abs(sm - 0.5 * (sa + sb)) > 1e-6:
                    continue
                member("P", pt(qa, sa), pt(qb, sb), "RG", "purlin", "Roof beam along wall")
                level_members.append((qa, qb, sa, sb))
                continue
            if len(ow) < 2 or abs(sm - 0.5 * (sa + sb)) > 1e-6:
                continue
            if abs(sa - sb) < 1e-9:
                member("P", pt(qa, sa), pt(qb, sb), "RG", "purlin", "Ridge beam")
                level_members.append((qa, qb, sa, sb))
                info["ridges"] += 1
            else:
                # a valley is a fold down into the roof: the surface beside it is higher than on it
                side = np.array([-d[1], d[0]]) * 0.01
                valley = ol.height(m + side)[0] > sm and ol.height(m - side)[0] > sm
                member("H", pt(qa, sa), pt(qb, sb), "HP", "rafter", "Valley rafter" if valley else "Hip rafter")
                info["valleys" if valley else "hips"] += 1

    # hip and valley overhangs at the eave corners (out to where the fascias meet)
    if o:
        done = set()
        for e in ol.eaves:
            for kk in (0, 1):
                nb = e.nb[kk]
                c = e.end(kk)
                key = tuple(np.round(c, 6))
                if nb is None or nb.kind != "eave" or abs(nb.d @ e.d) > 0.5 or key in done:
                    continue
                done.add(key)
                member("H", pt(c - o * (e.n + nb.n), -o), pt(c, 0.0), "HP", "rafter",
                       "Hip rafter overhang" if e.convex[kk] else "Valley rafter overhang")

    # king posts where the ridge (or a roof beam along a wall) crosses a beam line
    for qa, qb, sa, sb in level_members:
        d = qb - qa
        ax = 0 if abs(d[0]) > abs(d[1]) else 1
        grid = xs if ax == 0 else ys
        for g in grid:
            u = (g - qa[ax]) / d[ax] if abs(d[ax]) > TOL else None
            if u is None or u < -1e-9 or u > 1 + 1e-9:
                continue
            q = qa + u * d
            if on_beam(q[0], q[1]) and sa + u * (sb - sa) > 1e-6:
                member("K", pt(q, 0.0), pt(q, sa + u * (sb - sa)), "PO", "post", "King post", etype="column")

    # purlins parallel to each eave, and the fascia at the overhang tip; each takes the roof load of its band of the
    # slope (half-way to the next purlin, or up to the ridge / hip / valley)
    for e in ol.eaves:
        ras = sorted(a for (eid, a) in tops if eid == id(e))
        smax = max([tops[(id(e), a)] for a in ras] + [0.0])
        S = ([-o] if o else []) + [s_pur * kk for kk in range(1, int(smax / s_pur) + 2) if s_pur * kk < smax - 1e-6]
        face = _Face(ol, e, o, {round(a, 9): tops[(id(e), a)] for a in ras})
        a_lo, a_hi = -(smax + o + 0.1), e.L + smax + o + 0.1
        da = 0.02
        grid = np.arange(a_lo + da / 2, a_hi, da)   # cell mid-points
        for kk, s in enumerate(S):
            low = 0.5 * (S[kk - 1] + s) if kk > 0 else (s if s < 0 else 0.0)
            high = 0.5 * (s + S[kk + 1]) if kk + 1 < len(S) else math.inf
            band = lambda a: face.band(a, low, high)
            lo, hi = s * e.eps[0], e.L - s * e.eps[1]
            if s < 0:
                runs = [(lo, hi)] if hi - lo > 0.05 else []
            else:
                owned, _ = ol.on_line(e.p0 + s * e.n, e.d, s, 0.0)
                samp = sorted({lo, hi, *[a for a in ras if lo < a < hi], *np.linspace(lo, hi, max(2, int((hi - lo) / 0.25) + 1)).tolist()}) if hi > lo else []
                runs, start = [], None
                for idx, a in enumerate(samp):
                    f = owned(a)
                    if f and start is None:
                        start = a if idx == 0 else _bisect(lambda x: not owned(x), samp[idx - 1], a)
                    if not f and start is not None:
                        runs.append((start, _bisect(owned, samp[idx - 1], a)))
                        start = None
                if start is not None:
                    runs.append((start, samp[-1]))
                runs = [r for r in runs if r[1] - r[0] >= 0.05]
            if not runs:
                continue
            # band area outside the purlin's runs (e.g. the triangle between its end and a hip) goes to the nearest end
            ends = [(r[0], kk_) for kk_, r in enumerate(runs)] + [(r[1], kk_) for kk_, r in enumerate(runs)]
            extra = {}
            beyond = np.ones(len(grid), bool)
            for r in runs:
                beyond &= (grid < r[0] - 1e-6) | (grid > r[1] + 1e-6)
            for a in grid[beyond].tolist():
                w = band(a)
                if w > 0:
                    near = min(ends, key=lambda x: abs(x[0] - a))[0]
                    extra[near] = extra.get(near, 0.0) + w * da
            for a_end, area in extra.items():
                q = e.p0 + a_end * e.d + s * e.n
                if q_sdl:
                    M.nodal.append((pt(q, s), "SDL", q_sdl * area / cos, f"Roof covering beyond the purlin end ({where})", lv))
                if q_ll:
                    M.nodal.append((pt(q, s), "LL", q_ll * area, f"Roof live beyond the purlin end ({where})", lv))
            for a0, a1 in runs:
                pts = [a0] + [a for a in ras if a0 + 1e-6 < a < a1 - 1e-6] + [a1]
                for a, b in zip(pts[:-1], pts[1:]):
                    n_ = max(1, int(math.ceil((b - a) / 0.1)))
                    prof = [(k_ / n_, band(a + (b - a) * k_ / n_)) for k_ in range(n_ + 1)]
                    loads = []
                    if q_sdl:
                        loads.append(("SDL", "direct", [(x, q_sdl * w / cos) for x, w in prof],
                                      f"Roof covering {q_sdl / KG:.0f} kg/m² over the purlin band (sloped area)"))
                    if q_ll:
                        loads.append(("LL", "direct", [(x, q_ll * w) for x, w in prof],
                                      f"Roof live {q_ll / KG:.0f} kg/m² over the purlin band (plan)"))
                    qa_, qb_ = e.p0 + a * e.d + s * e.n, e.p0 + b * e.d + s * e.n
                    member("U", pt(qa_, s), pt(qb_, s), "PL", "eave" if s < 0 else "purlin",
                           "Fascia" if s < 0 else "Purlin", loads=loads)
    return info


def shed_roof(M, p, k, lv, rect, xs, ys, ze, room, secs, xg, yg):
    """Single-slope roof over one rectangle of roof bays, sloping away from the higher part of the house."""
    i0, i1, j0, j1 = rect
    X0, X1, Y0, Y1 = xs[i0], xs[i1], ys[j0], ys[j1]
    side_blocked = {
        "-y": any(room(k, i, j0 - 1) for i in range(i0, i1)), "+y": any(room(k, i, j1) for i in range(i0, i1)),
        "-x": any(room(k, i0 - 1, j) for j in range(j0, j1)), "+x": any(room(k, i1, j) for j in range(j0, j1)),
    }
    ridge = p.get("ridge", "auto")
    if ridge == "auto":
        hits = [sd for sd, v in side_blocked.items() if v]
        if len(hits) == 1:
            ridge = "x" if hits[0][1] == "y" else "y"   # slope away from the higher part of the house
        else:
            ridge = "x" if X1 - X0 >= Y1 - Y0 - TOL else "y"
    if ridge == "x":
        U0, U1, V0, V1, ug, vg = X0, X1, Y0, Y1, xs, ys
        P = lambda u, v, z: (u, v, z)
        free0, free1 = not side_blocked["-y"], not side_blocked["+y"]
    else:
        U0, U1, V0, V1, ug, vg = Y0, Y1, X0, X1, ys, xs
        P = lambda u, v, z: (v, u, z)
        free0, free1 = not side_blocked["-x"], not side_blocked["+x"]
    lo, hi, free_lo, free_hi = (V1, V0, free1, free0) if (free1 and not free0) else (V0, V1, free0, free1)
    sgn = 1 if hi > lo else -1
    W = abs(hi - lo)
    t = math.tan(math.radians(float(p["roof_pitch"])))
    cos = math.cos(math.radians(float(p["roof_pitch"])))
    o = float(p.get("overhang") or 0.0)
    s_raf = max(0.2, float(p.get("rafter_spacing") or 1.0))
    s_pur = max(0.2, float(p.get("purlin_spacing") or 1.0))
    q_sdl, q_ll = float(p.get("roof_sdl") or 0.0), float(p.get("roof_live_load") or 0.0)
    lvl = lv + 1
    where = f"storey {k} roof {xg[i0]}-{xg[i1]}/{yg[j0]}-{yg[j1]}"
    # s = horizontal distance up the slope from the low eave
    node = lambda u, s: M.point(P(u, lo + sgn * s, ze + s * t), lvl if abs(s) > 1e-9 else lv)

    def member(prefix, a, b, sec, role, name, loads=(), etype="beam"):
        secs.add(sec)
        M.add(prefix, a, b, sec, etype, role, lvl, f"{name} ({where})", loads=loads, mass_levels=(lv,))

    supp = sorted(abs(v - lo) for v in vg if min(lo, hi) - TOL < v < max(lo, hi) + TOL and abs(v - lo) > TOL)
    upos = [U0 + a for a in _positions(U1 - U0, [g - U0 for g in ug], s_raf)]
    for u in upos:
        member("R", node(u, 0.0), node(u, W), "RF", "rafter", "Rafter")
        if o and free_lo:
            member("R", node(u, -o), node(u, 0.0), "RF", "rafter", "Rafter overhang")
        if o and free_hi:
            member("R", node(u, W), node(u, W + o), "RF", "rafter", "Rafter overhang")
    S = sorted({*supp, *[s_pur * kk for kk in range(1, int(W / s_pur) + 1) if s_pur * kk < W - 1e-6 and
                         all(abs(s_pur * kk - sv) > 0.05 for sv in supp)],
                *([-o] if o and free_lo else []), *([W + o] if o and free_hi else [])})
    for kk, s in enumerate(S):
        low = 0.5 * (S[kk - 1] + s) if kk > 0 else min(s, 0.0)
        high = 0.5 * (s + S[kk + 1]) if kk + 1 < len(S) else max(s, W)
        band = max(0.0, high - low)
        loads = []
        if q_sdl:
            loads.append(("SDL", "direct", (q_sdl * band / cos,) * 2, f"Roof covering {q_sdl / KG:.0f} kg/m² × {band:.2f} m band (sloped area)"))
        if q_ll:
            loads.append(("LL", "direct", (q_ll * band,) * 2, f"Roof live {q_ll / KG:.0f} kg/m² × {band:.2f} m band (plan)"))
        support = any(abs(s - sv) < 1e-6 for sv in supp)
        for ua, ub in zip(upos[:-1], upos[1:]):   # a node at every rafter
            member("P" if support else "U", node(ua, s), node(ub, s), "RG" if support else "PL",
                   "purlin" if support else ("eave" if s < 0 or s > W else "purlin"),
                   "Roof beam on posts" if support else ("Fascia" if s < 0 or s > W else "Purlin"), loads=loads)
        if support:
            for u in [g for g in ug if U0 - TOL < g < U1 + TOL]:
                member("K", M.point(P(u, lo + sgn * s, ze), lv), node(u, s), "PO", "post", "Post", etype="column")
    return {"storey": k, "type": "shed", "bays": f"{xg[i0]}-{xg[i1]}/{yg[j0]}-{yg[j1]}", "ridge": ridge,
            "pitch": p["roof_pitch"], "high_side": ("+" if sgn > 0 else "-") + ("y" if ridge == "x" else "x")}
