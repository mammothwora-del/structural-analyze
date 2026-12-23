"""House generator details: secondary beams, beams under walls that are off the grid, stairs and canopies.

All of them work on the house generator's context (``Ctx``) and register members with its ``_Members`` builder.

Line specs (``secondary_beams``, ``inner_walls``)
    ``"x=2.0 A-C@2"``: a line at x = 2.0 m from Y grid line A to C on floor 2; ``"y=5.5 1-3@2"`` along X.
    Dicts work too: ``{"x": 2.0, "from": "A", "to": "C", "floor": 2}``. Floor ``n_storeys + 1`` is the roof.

Secondary beams (``max_slab_span``, ``secondary_beams``)
    A slab bay whose shorter side is longer than ``max_slab_span`` gets equally spaced beams across its longer side,
    as few as make the panels' shorter side no longer than ``max_slab_span`` (a starting value, not a code limit).
    The slab is split into panels between the beams.

Inner walls (``inner_walls``)
    A wall that does not stand on a grid line gets a beam under it, between the beams at its ends, on the floor it
    stands on; the slab is split along it. Wall load = ``wall_load`` x storey height on that beam. A wall on a grid
    line goes on the beams already there.

Stairs (``stairs``: ``"auto"``, ``"none"`` or a list)
    One stair per floor opening (``o`` in the bay map of storey k >= 2), in the bay below the opening, from floor k-1
    to floor k: two flights with a half landing (dog-leg). Flight 1 rises along the run on the first half of the bay
    width from the beam at the start line to the landing at mid-height; flight 2 returns on the other half to the
    floor beam at the start line. The landing (``landing`` deep, default min(width / 2, 0.4 x run)) spans to a landing
    beam between the columns at the far end of the bay, half-way up. List entries:
    ``{"floor": 2, "bay": "B1", "run": "+x" | "-x" | "+y" | "-y", "landing": 1.5}`` (bay named by its lower grid
    corner, ``run`` default along the longer side). Shell slabs: waist ``stair_thickness``; steps as load
    (concrete riser/2 thick per plan area, risers <= 0.18 m), finishes ``sdl`` and ``stair_live_load`` per plan area.
    Tributary slab mode: each half (flight + landing) spans one way from its floor beam to the landing beam
    (assumed); the reactions go on those beams as line loads.

Canopies (``canopies``)
    ``{"floor": 1, "line": "A", "from": "1", "to": "3", "depth": -1.0, "height": 2.2, "thickness": 0.1}``: an RC
    slab cantilevering ``depth`` (sign = side, as balconies) from a lintel beam on the columns of that line, ``height``
    above that floor. Loads ``canopy_sdl`` and ``canopy_live_load``. Tributary slab mode: the canopy load goes on the
    lintel as a line load; its torsion on the lintel is then not included.
"""
from __future__ import annotations

import math
import re

import numpy as np

TOL = 1e-6
MAX_RISER = 0.18   # m


class Ctx:
    """What the detail builders need from the generator."""

    def __init__(self, **kw):
        self.__dict__.update(kw)
        self.cuts = {}          # (level, i, j) -> {"x": set(), "y": set()}  lines across a bay
        self.line_loads = []    # (xyz a, xyz b, case, kN/m, label, mass level)
        self.stairs = []
        self.canopies = []
        self.pending = []       # members to add after the grid beams


def _gidx(name, names, what):
    n = str(name).strip().upper()
    if n not in names:
        raise ValueError(f"Unknown {what} grid line '{name}' (available: {', '.join(names)})")
    return names.index(n)


def _floor_level(c, fl, what):
    if not 1 <= fl <= c.ns + 1:
        raise ValueError(f"{what}: floor {fl} must be 1 to {c.ns + 1} ({c.ns + 1} = roof)")
    return c.bot(fl) if fl <= c.ns else c.top(c.ns)


def parse_line(c, spec, what):
    """-> (axis 'x' | 'y', position, a, b, floor): the line x = position from Y line a to b (or y = ... X lines)."""
    if isinstance(spec, dict):
        ax = "x" if "x" in spec else "y"
        pos, a, b, fl = spec.get(ax), spec.get("from"), spec.get("to"), spec.get("floor", 2)
    else:
        mm = re.fullmatch(r"\s*([xyXY])\s*=\s*(-?[\d.]+)\s+([A-Za-z0-9]+)\s*-\s*([A-Za-z0-9]+)\s*@\s*(\d+)\s*", str(spec))
        if not mm:
            raise ValueError(f"{what} '{spec}': write it as x=2.0 A-C@2 (a line at x = 2.0 m from grid A to C on "
                             f"floor 2) or y=5.5 1-3@2")
        ax, pos, a, b, fl = mm.group(1).lower(), mm.group(2), mm.group(3), mm.group(4), mm.group(5)
    try:
        pos, fl = float(pos), int(fl)
    except (TypeError, ValueError):
        raise ValueError(f"{what} '{spec}': position and floor must be numbers") from None
    if ax == "x":
        a, b = sorted((_gidx(a, c.yg, "Y"), _gidx(b, c.yg, "Y")))
    else:
        a, b = sorted((_gidx(a, c.xg, "X"), _gidx(b, c.xg, "X")))
    if a == b:
        raise ValueError(f"{what} '{spec}': 'from' and 'to' must be different grid lines")
    return ax, pos, a, b, fl


def _bay_of(pos, grid):
    """Index of the bay that has pos strictly inside, or None when pos is on a grid line (or outside)."""
    for i in range(len(grid) - 1):
        if grid[i] + TOL < pos < grid[i + 1] - TOL:
            return i
    return None


def _on_grid(pos, grid):
    for i, g in enumerate(grid):
        if abs(pos - g) < TOL:
            return i
    return None


def add_line(c, spec, kind, wall_lines):
    """Secondary beam or inner wall line. Walls on grid lines go into wall_lines (level, edge) -> kN/m."""
    what = "Secondary beam" if kind == "secondary" else "Inner wall"
    ax, pos, a, b, fl = parse_line(c, spec, what)
    lv = _floor_level(c, fl, f"{what} '{spec}'")
    if kind == "wall" and fl > c.ns:
        raise ValueError(f"Inner wall '{spec}': floor {fl} is the roof; walls stand on floors 1 to {c.ns}")
    es = c.edges.get(lv)
    if es is None:
        raise ValueError(f"{what} '{spec}': floor {fl} has no beams (no ground beams), so nothing would carry it")
    along, across = (c.xs, c.ys) if ax == "x" else (c.ys, c.xs)
    w = c.q_wall * c.H[fl - 1] if kind == "wall" else 0.0
    g = _on_grid(pos, along)
    if g is not None:
        if kind == "secondary":
            raise ValueError(f"Secondary beam '{spec}': {ax}={pos:g} is a grid line; beams on grid lines come from "
                             f"the bay map")
        for j in range(a, b):
            ed = ("y", g, j) if ax == "x" else ("x", j, g)
            if ed not in es:
                raise ValueError(f"Inner wall '{spec}': there is no beam along that grid line on floor {fl} "
                                 f"for the whole wall")
            wall_lines[(lv, ed)] = wall_lines.get((lv, ed), 0.0) + w
        return
    i = _bay_of(pos, along)
    if i is None:
        raise ValueError(f"{what} '{spec}': {ax}={pos:g} is outside the grid")
    for end in (a, b):
        ed = ("x", i, end) if ax == "x" else ("y", end, i)
        if ed not in es:
            raise ValueError(f"{what} '{spec}': no beam on floor {fl} along grid line "
                             f"{(c.yg if ax == 'x' else c.xg)[end]} at the {'start' if end == a else 'end'} of the "
                             f"line to carry it")
    P = (lambda s: (pos, across[s])) if ax == "x" else (lambda s: (across[s], pos))
    A, B = P(a), P(b)
    loads = [("SDL", "line", w, f"Wall {c.p['wall_load'] / c.KG:.0f} kg/m² × {c.H[fl - 1]:.2f} m high")] if w else []
    lab = f"{'Secondary beam' if kind == 'secondary' else 'Beam under wall'} {ax}={pos:g} " \
          f"{(c.yg if ax == 'x' else c.xg)[a]}-{(c.yg if ax == 'x' else c.xg)[b]} floor {fl}"
    # registered after the grid beams (so those keep their ids)
    c.pending.append(lambda: c.M.add("B", c.M.point((*A, c.zs[lv]), lv), c.M.point((*B, c.zs[lv]), lv), "SB", "beam",
                                     "secondary", lv, lab, loads=loads, mass_levels=(lv,)))
    for s in range(a, b):
        key = (lv, i, s) if ax == "x" else (lv, s, i)
        c.cuts.setdefault(key, {"x": set(), "y": set()})[ax].add(round(pos, 6))
    c.used_sb = True


def auto_secondary(c, lv, i, j):
    """Beams across the longer side of a slab bay whose shorter side exceeds max_slab_span."""
    lmax = float(c.p.get("max_slab_span") or 0.0)
    if lmax <= 0:
        return
    Lx, Ly = c.xs[i + 1] - c.xs[i], c.ys[j + 1] - c.ys[j]
    if min(Lx, Ly) <= lmax + TOL:
        return
    ax = "x" if Lx >= Ly else "y"            # cut positions along the longer side
    L, S = (Lx, Ly) if ax == "x" else (Ly, Lx)
    n = 2
    while min(S, L / n) > lmax + TOL:
        n += 1
    cut = c.cuts.setdefault((lv, i, j), {"x": set(), "y": set()})
    for k in range(1, n):
        pos = (c.xs[i] if ax == "x" else c.ys[j]) + L * k / n
        if any(abs(pos - q) < 1e-3 for q in cut[ax]):
            continue
        cut[ax].add(round(pos, 6))
        A, B = ((pos, c.ys[j]), (pos, c.ys[j + 1])) if ax == "x" else ((c.xs[i], pos), (c.xs[i + 1], pos))
        c.M.add("B", c.M.point((*A, c.zs[lv]), lv), c.M.point((*B, c.zs[lv]), lv), "SB", "beam", "secondary", lv,
                f"Secondary beam {ax}={pos:g} bay {c.yg[j]}{c.xg[i]} {c.lvname(lv)}", mass_levels=(lv,))
        c.used_sb = True


def bay_panels(c, lv, i, j):
    """Corner points of the slab panels of bay (i, j) at level lv, split along its cut lines."""
    cut = c.cuts.get((lv, i, j), {"x": set(), "y": set()})
    X = [c.xs[i]] + sorted(cut["x"]) + [c.xs[i + 1]]
    Y = [c.ys[j]] + sorted(cut["y"]) + [c.ys[j + 1]]

    def P(a, b):
        gi, gj = _on_grid(X[a], c.xs), _on_grid(Y[b], c.ys)
        return c.pt(X[a], Y[b], lv, gi, gj) if gi is not None and gj is not None else c.M.point((X[a], Y[b], c.zs[lv]), lv)

    return [[P(a, b), P(a + 1, b), P(a + 1, b + 1), P(a, b + 1)] for b in range(len(Y) - 1) for a in range(len(X) - 1)]


# ---------------------------------------------------------------------------------------------- stairs

def stair_specs(c):
    st = c.p.get("stairs", "auto")
    if st in (None, "none", False, []):
        return []
    if st == "auto":
        out = []
        for k in range(2, c.ns + 1):
            for j in range(len(c.ys) - 1):
                for i in range(len(c.xs) - 1):
                    if c.plan[k - 1][j][i] == "o" and c.room(k - 1, i, j):
                        out.append({"floor": k, "bay": f"{c.yg[j]}{c.xg[i]}"})
        return out
    if not isinstance(st, list):
        raise ValueError("stairs must be 'auto', 'none' or a list of {floor, bay, run, landing}")
    return st


def add_stair(c, spec):
    fl = int(spec.get("floor", 2))
    bay = str(spec.get("bay", "")).strip().upper()
    mm = re.fullmatch(r"([A-Z]+)(\d+)", bay)
    if not mm:
        raise ValueError(f"Stair bay '{spec.get('bay')}': name the bay by its lower grid corner, e.g. B1")
    j, i = _gidx(mm.group(1), c.yg, "Y"), _gidx(mm.group(2), c.xg, "X")
    if i >= len(c.xs) - 1 or j >= len(c.ys) - 1:
        raise ValueError(f"Stair bay {bay}: that is the last grid line; name the bay by its lower corner")
    if not 2 <= fl <= c.ns:
        raise ValueError(f"Stair in bay {bay}: floor {fl} must be 2 to {c.ns} (the stair rises from floor {fl} - 1)")
    if not c.room(fl - 1, i, j):
        raise ValueError(f"Stair in bay {bay}: the bay has no room in storey {fl - 1} for the stair")
    if c.plan[fl - 1][j][i] != "o":
        raise ValueError(f"Stair in bay {bay}: floor {fl} has a slab there; mark the bay 'o' (opening) in storey {fl}")
    x0, x1, y0, y1 = c.xs[i], c.xs[i + 1], c.ys[j], c.ys[j + 1]
    run = spec.get("run") or ("+x" if x1 - x0 >= y1 - y0 else "+y")
    if run not in ("+x", "-x", "+y", "-y"):
        raise ValueError(f"Stair in bay {bay}: run must be +x, -x, +y or -y")
    if run[1] == "x":
        u, v, Lr, W = np.array([1.0, 0.0]) * (1 if run[0] == "+" else -1), np.array([0.0, 1.0]), x1 - x0, y1 - y0
        O = np.array([x0 if run[0] == "+" else x1, y0])
    else:
        u, v, Lr, W = np.array([0.0, 1.0]) * (1 if run[0] == "+" else -1), np.array([1.0, 0.0]), y1 - y0, x1 - x0
        O = np.array([x0, y0 if run[0] == "+" else y1])
    Ld = float(spec.get("landing") or min(W / 2, 0.4 * Lr))
    if not 0.3 <= Ld <= Lr - 0.5:
        raise ValueError(f"Stair in bay {bay}: landing depth {Ld:.2f} m must be 0.3 m to {Lr - 0.5:.2f} m")
    lb, lt = c.bot(fl - 1), c.bot(fl)
    zb, zt = c.zs[lb], c.zs[lt]
    zm = 0.5 * (zb + zt)
    Lf = Lr - Ld
    rise = zm - zb
    theta = math.atan2(rise, Lf)
    n_r = max(1, math.ceil(rise / MAX_RISER - 1e-9))
    riser = rise / n_r
    going = Lf / n_r
    name = f"Stair floor {fl - 1}-{fl} bay {bay}"

    def P(s, t, z, lv):
        x, y = O + s * u + t * v
        gi, gj = _on_grid(x, c.xs), _on_grid(y, c.ys)
        if gi is not None and gj is not None and abs(z - c.zs[lv]) < TOL:
            return c.pt(float(x), float(y), lv, gi, gj)
        return c.M.point((float(x), float(y), z), lv)

    # beam at the start line under flight 1 (floor fl-1): from the bay map, or a stair base beam on the column bases
    es = c.edges.get(lb, set())
    start_edge = (("y", i if run[0] == "+" else i + 1, j) if run[1] == "x" else ("x", i, j if run[0] == "+" else j + 1))
    if start_edge not in es:
        c.M.add("B", P(0, 0, zb, lb), P(0, W, zb, lb), "B", "beam", "main", lb, f"{name} base beam", mass_levels=(lb,))
    # landing beam between the columns at the far end, half-way up
    c.M.add("B", P(Lr, 0, zm, lt), P(Lr, W, zm, lt), "STB", "beam", "main", lt, f"{name} landing beam",
            mass_levels=(lb, lt))
    # nodes at mid-width on the beams (flight edges)
    mids = [P(0, W / 2, zb, lb), P(0, W / 2, zt, lt), P(Lr, W / 2, zm, lt)]

    p = c.p
    g = c.density
    t = float(p.get("stair_thickness") or 0.20)
    sdl, ll = float(p.get("sdl") or 0.0), float(p.get("stair_live_load") or 0.0)
    steps = g * riser / 2                          # kN/m² of plan
    cos = math.cos(theta)
    info = {"floor": fl, "bay": bay, "run": run, "landing": round(Ld, 3), "flight_run": round(Lf, 3),
            "angle": round(math.degrees(theta), 1), "risers_per_flight": n_r, "riser": round(riser, 4),
            "going": round(going, 4), "width": round(W / 2, 3)}
    if c.shell:
        def quad(pts):
            # counter-clockwise in plan (slab axes z up)
            xy = [c.M.pts[q][0][:2] for q in pts]
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(xy, xy[1:] + xy[:1]))
            return pts if area > 0 else pts[::-1]
        f1 = quad([P(0, 0, zb, lb), P(Lf, 0, zm, lt), P(Lf, W / 2, zm, lt), mids[0]])
        f2 = quad([mids[1], P(Lf, W / 2, zm, lt), P(Lf, W, zm, lt), P(0, W, zt, lt)])
        land = quad([P(Lf, 0, zm, lt), P(Lr, 0, zm, lt), P(Lr, W, zm, lt), P(Lf, W, zm, lt)])
        for pts, kind, lab in ((f1, "stair", "flight 1"), (f2, "stair", "flight 2"), (land, "landing", "landing")):
            c.slab(pts, lt, f"{name} {lab}", kind, thickness=t,
                   extra={"q": {"SDL": ((steps + sdl) * cos, "Stair steps (riser/2 concrete) + finishes"),
                                "LL": (ll * cos, "Stair live load")} if kind == "stair" else
                          {"SDL": (sdl, "Stair finishes"), "LL": (ll, "Stair live load")}})
    else:
        # one-way: each half (flight + landing) spans from its floor beam (s = 0) to the landing beam (s = Lr)
        qf = {"DL": g * t / cos, "SDL": steps + sdl, "LL": ll}       # per plan area on the flight
        ql = {"DL": g * t, "SDL": sdl, "LL": ll}
        for half, (t0, t1), z0, lv0 in ((1, (0, W / 2), zb, lb), (2, (W / 2, W), zt, lt)):
            for case in ("DL", "SDL", "LL"):
                F = qf[case] * Lf + ql[case] * Ld                       # per metre of stair width
                if F <= 0:
                    continue
                Mo = qf[case] * Lf ** 2 / 2 + ql[case] * Ld * (Lf + Ld / 2)
                R1 = Mo / Lr
                R0 = F - R1
                lab = f"{name} flight {half} (one-way to the landing beam, assumed)"
                a0, b0 = O + 0 * u + t0 * v, O + t1 * v
                a1, b1 = O + Lr * u + t0 * v, O + Lr * u + t1 * v
                c.line_loads.append(((*a0, z0), (*b0, z0), case, R0, lab, lv0))
                c.line_loads.append(((*a1, zm), (*b1, zm), case, R1, lab, lt))
    c.stairs.append(info)


# ---------------------------------------------------------------------------------------------- canopies

def add_canopy(c, ck):
    fl = int(ck.get("floor", 1))
    if not 1 <= fl <= c.ns:
        raise ValueError(f"Canopy floor {fl}: must be 1 to {c.ns}")
    line = str(ck.get("line", "A")).strip().upper()
    depth = float(ck.get("depth", -1.0))
    hgt = float(ck.get("height", 2.2))
    t = float(ck.get("thickness", 0.1))
    if abs(depth) < 0.1:
        raise ValueError("Canopy depth must be at least 0.1 m")
    if not 0.3 <= hgt <= c.H[fl - 1] - 0.1:
        raise ValueError(f"Canopy on line {line}: height {hgt:g} m must be 0.3 m to {c.H[fl - 1] - 0.1:g} m above floor {fl}")
    if line in c.yg:
        gj = c.yg.index(line)
        a, b = sorted((_gidx(ck.get("from", c.xg[0]), c.xg, "X"), _gidx(ck.get("to", c.xg[-1]), c.xg, "X")))
        pts = [(c.xs[i], c.ys[gj], i, gj) for i in range(a, b + 1)]
        tip = lambda x, y: (x, y + depth)
    else:
        gi = _gidx(line, c.xg, "X or Y")
        a, b = sorted((_gidx(ck.get("from", c.yg[0]), c.yg, "Y"), _gidx(ck.get("to", c.yg[-1]), c.yg, "Y")))
        pts = [(c.xs[gi], c.ys[j], gi, j) for j in range(a, b + 1)]
        tip = lambda x, y: (x + depth, y)
    if b <= a:
        raise ValueError(f"Canopy on line {line}: 'from' and 'to' must be different grid lines")
    missing = [f"{c.yg[gj]}{c.xg[gi]}" for _, _, gi, gj in pts if not c.has_col(fl, gi, gj)]
    if missing:
        raise ValueError(f"Canopy on line {line}, floor {fl}: no column at {', '.join(missing)} in storey {fl} "
                         f"to carry the lintel beam")
    lv = c.bot(fl)
    z = c.zs[lv] + hgt
    name = f"Canopy floor {fl} line {line}"
    base = [c.M.point((x, y, z), lv) for x, y, _, _ in pts]
    for A, B in zip(base[:-1], base[1:]):
        c.M.add("B", A, B, "SB", "beam", "main", lv, f"{name} lintel beam", mass_levels=(lv,))
    c.used_sb = True
    sdl, ll = float(c.p.get("canopy_sdl") or 0.0), float(c.p.get("canopy_live_load") or 0.0)
    for (x, y, _, _), (x2, y2, _, _), A, B in zip(pts[:-1], pts[1:], base[:-1], base[1:]):
        T1, T2 = c.M.point((*tip(x, y), z), lv), c.M.point((*tip(x2, y2), z), lv)
        if c.shell:
            quad = [A, B, T2, T1]
            xy = [c.M.pts[q][0][:2] for q in quad]
            area = sum(p_[0] * q_[1] - q_[0] * p_[1] for p_, q_ in zip(xy, xy[1:] + xy[:1]))
            c.slab(quad if area > 0 else quad[::-1], lv, f"{name} slab", "canopy", thickness=t,
                   extra={"q": {"SDL": (sdl, "Canopy finishes"), "LL": (ll, "Canopy live load")}})
        else:
            lab = f"{name} slab (cantilever, line load on the lintel; torsion not included)"
            for case, q in (("DL", c.density * t), ("SDL", sdl), ("LL", ll)):
                if q > 0:
                    c.line_loads.append(((x, y, z), (x2, y2, z), case, q * abs(depth), lab, lv))
    c.canopies.append({"floor": fl, "line": line, "from": a, "to": b, "depth": depth, "height": hgt})
