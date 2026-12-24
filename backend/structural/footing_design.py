"""Reinforced concrete footing design (spread footings on soil and pile caps) to EIT 1008-38 (ACI 318-95 strength design).

Sizes are the model's (support["footing"]: B along global X, L along Y, thickness t); the footing is centred under the
support node. The program chooses the bottom bars in each direction and checks the footing for the factored loads of every
ultimate combination:

  * spread footing: linear net soil pressure from the column load and moments (the footing weight balances its own
    soil pressure); flexure at the column face (ACI 15.4.2), one-way shear at d (15.5.2, 11.3), two-way shear at d/2
    (11.12.2) with the moment transferred by eccentric shear (11.12.6), service bearing q <= allowable;
  * pile cap: factored pile reactions of a rigid cap (column load + factored cap weight), pile reactions counted by
    ACI 15.5.4 at the shear sections, flexure at the column face, one-way shear at d, two-way shear around the column
    and around the most loaded pile;
  * both: minimum steel (shrinkage and temperature, 10.5.4 / 7.12), bar spacing, the central band of a rectangular
    footing (15.4.4.2), development of the bottom bars beyond the column face (12.2 straight, 12.5 hook),
    bearing at the column base (10.17), dowels >= 0.005 Ag (15.8.2.1), the depth above the bottom bars (15.7).

Equations in kgf, cm, ksc like rc_design.py; results returned in kN, m (bar data in cm, cm2).
Not covered (reported): footings with a net uplift or with partial soil contact under factored loads, combined and strip
footings, eccentric footings, deep pile caps by strut-and-tie, top reinforcement, settlement.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .foundations import at_footing_top, dead_factor, pedestal_at, pile_inputs, pile_layout, service_combinations
from .rc_design import BARS, GRADES, KGF_PER_KN, KSC_PER_MPA, PHI_B, PHI_V, beta1, rho_balanced
from .sections import MATERIALS
from .steel_design import design_combinations

PHI_BEAR = 0.70
RHO_TEMP = {"SR24": 0.0025, "SD30": 0.0020, "SD40": 0.0018, "SD50": 0.0018}
DEFAULTS = {
    "type": "auto",                 # auto: pile cap when the model's piles are enabled, else spread footing
    "grade": "SD40",
    "cover": 0.075,                 # m, concrete cast against earth (ACI 7.7.1 a)
    "bars": ["DB12", "DB16", "DB20", "DB25"],
    "s_min": 0.10, "s_max": 0.30,   # m, practice limits (code limit min(3t, 45 cm) applies too)
    "fc": None,                     # ksc; None = the column's concrete, else 240 ksc (ASSUMED)
    "hooks": "always",              # always: 90-degree hooks at every bar end (practice); auto: only where needed
    "lean": 0.05,                   # m lean concrete under the footing (drawing only)
    "pile_embed": 0.05,             # m pile head into the cap (drawing only)
    "fs_overturning": 1.5,          # spread footings, service loads (practice value, ASSUMED)
}
FC_DEFAULT = 240.0


def _opts(model: dict, options: dict | None) -> dict:
    o = copy.deepcopy(DEFAULTS)
    o.update({k: v for k, v in ((model.get("foundation_design") or {}) | (options or {})).items() if k in o})
    if o["type"] not in ("auto", "spread", "piles"):
        raise ValueError("footing type must be auto, spread or piles")
    if o["grade"] not in GRADES:
        raise ValueError(f"unknown rebar grade {o['grade']!r}")
    o["bars"] = [b for b in o["bars"] if b in BARS] or ["DB12", "DB16", "DB20"]
    o["bars"].sort(key=lambda b: BARS[b][0])
    for k in ("cover", "s_min", "s_max", "lean", "pile_embed", "fs_overturning"):
        o[k] = float(o[k])
        if o[k] < 0 or (k in ("cover", "s_min", "s_max") and o[k] <= 0):
            raise ValueError(f"footing design: {k} must be > 0")
    if o["fc"] not in (None, ""):
        o["fc"] = float(o["fc"])
        if not o["fc"] > 0:
            raise ValueError("footing design: fc' must be > 0")
    else:
        o["fc"] = None
    if o["hooks"] not in ("always", "auto"):
        raise ValueError("hooks must be always or auto")
    return o


# --------------------------------------------------------------------------------------------- pressure integrals
def _force(q, x1, x2, y1, y2):
    """Integral of q = q0 + gx x + gy y over a rectangle."""
    q0, gx, gy = q
    if x2 <= x1 or y2 <= y1:
        return 0.0
    return (x2 - x1) * (y2 - y1) * (q0 + gx * (x1 + x2) / 2 + gy * (y1 + y2) / 2)


def _moment_x(q, x1, x2, y1, y2, xf):
    """Integral of q (x - xf) over a rectangle."""
    q0, gx, gy = q
    if x2 <= x1 or y2 <= y1:
        return 0.0
    w, h = x2 - x1, y2 - y1
    xc, yc = (x1 + x2) / 2, (y1 + y2) / 2
    return h * ((q0 + gy * yc) * w * (xc - xf) + gx * ((x2 ** 3 - x1 ** 3) / 3 - xf * w * xc))


def _frac(u: float, dp: float) -> float:
    """ACI 15.5.4: share of a pile reaction on the far side of a section, u = pile centre beyond the section."""
    if dp <= 0:
        return 1.0 if u > 0 else 0.0
    return min(max(u / dp + 0.5, 0.0), 1.0)


def _vc2(fc, beta_c, alpha_s, b0, d):
    """ACI 318-95 11.12.2.1 two-way shear stress (ksc)."""
    r = math.sqrt(fc)
    return min(0.53 * (1 + 2 / beta_c) * r, 0.27 * (alpha_s * d / b0 + 2) * r, 1.06 * r)


def _jc(b1, b2, d):
    """ACI R11.12.6.2 polar property of an interior critical section, bending across b1."""
    return d * b1 ** 3 / 6 + b1 * d ** 3 / 6 + d * b2 * b1 ** 2 / 2


def ld_straight(name: str, fc: float, fy: float) -> float:
    """ACI 318-95 12.2.2 (clear spacing >= db, cover >= db, no transverse steel counted), alpha = beta = lambda = 1:
    ld/db = fy / (25 sqrt fc') psi up to #6, / 20 above; in ksc 0.1509 and 0.1886 fy / sqrt fc'; >= 30 cm (cm)."""
    db = BARS[name][0]
    k = 0.1509 if db <= 2.0 + 1e-9 else 0.1886
    return max(k * fy / math.sqrt(fc) * db, 30.0)


def ld_hook(name: str, fc: float, fy: float) -> float:
    """ACI 318-95 12.5: ldh = 1200 db / sqrt fc' psi x fy / 60000 = 0.0754 fy db / sqrt fc' (ksc), >= 8 db, >= 15 cm."""
    db = BARS[name][0]
    return max(0.0754 * fy * db / math.sqrt(fc), 8 * db, 15.0)


def ld_compression(name: str, fc: float, fy: float) -> float:
    """ACI 318-95 12.3: ldb = 0.02 fy db / sqrt fc' psi >= 0.0003 fy db; in ksc 0.0754 and 0.00427; >= 20 cm."""
    db = BARS[name][0]
    return max(0.0754 * fy * db / math.sqrt(fc), 0.00427 * fy * db, 20.0)


def _chk(cid, name, clause, demand, capacity, unit, detail=None, combo="", ratio=None, where=""):
    r = ratio if ratio is not None else (abs(demand) / capacity if capacity > 0 else (0.0 if demand == 0 else math.inf))
    return {"id": cid, "name": name, "clause": clause, "demand": float(demand), "capacity": float(capacity), "unit": unit,
            "ratio": float(r), "detail": detail or {}, "combo": combo, "where": where}


# --------------------------------------------------------------------------------------------- column at the support
def _outer_xy(sec, R):
    """Outer dimensions (m) of a column section along global X and Y. b lies along local y and h along local z (R: local axes);
    for an unrolled column h is along X. Round sections: square of the same area (ACI 15.3). Turned to another angle than
    0 / 90 degrees: the enclosing rectangle, reduced to the area b h."""
    if sec.get("shape") == "pipe" or (sec.get("d") and not sec.get("h")):
        a = math.sqrt(math.pi) / 2 * float(sec["d"])
        return a, a
    h = float(sec.get("h") or sec.get("b") or 0.1)
    b = float(sec.get("b") or sec.get("bf") or h)
    ey, ez = R[1], R[2]
    c1, c2 = abs(ey[0]) * b + abs(ez[0]) * h, abs(ey[1]) * b + abs(ez[1]) * h
    k = math.sqrt(b * h / (c1 * c2))
    return c1 * k, c2 * k


def _column_at(model, nid, mats, conn):
    """(kind, c1, c2, flex_half_x, flex_half_y, element, fc_ksc). c1, c2 = loaded area along X, Y (m); fx, fy = half distance
    between the lines from which bending and shear are taken: the column face, or for a steel base plate halfway between
    the column face and the plate edge (ACI 15.4.2 (c), 15.5.2)."""
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    col = next((e for e in model["elements"] if nid in (e["i"], e["j"]) and (e.get("type") == "column" or e.get("role") == "column")), None)
    if col is None:
        return None
    sec = model["sections"].get(col["section"], {})
    mat = mats.get(sec.get("material", ""), {})
    from .solver import local_axes
    _, R = local_axes(xyz[col["i"]], xyz[col["j"]], float(col.get("roll", 0.0)))
    if mat.get("kind") == "concrete" and sec.get("shape", "rect") == "rect":
        b, h = float(sec["b"]), float(sec["h"])
        c1, c2 = _outer_xy(sec, R)
        return {"kind": "rc", "c1": c1, "c2": c2, "fx": c1 / 2, "fy": c2 / 2, "element": col,
                "fc": float(mat["fck"]) * KSC_PER_MPA, "section": sec.get("name") or col["section"], "b": b, "h": h}
    if mat.get("kind") == "steel":
        bp = conn["base_plate"]
        ped = bp.get("pedestal")
        if ped:
            c1, c2 = float(ped["bx"]), float(ped["by"])
            return {"kind": "pedestal", "c1": c1, "c2": c2, "fx": c1 / 2, "fy": c2 / 2, "element": col, "fc": None,
                    "section": f"pedestal {c1 * 100:.0f}x{c2 * 100:.0f} cm under {sec.get('name') or col['section']}"}
        sx, sy = _outer_xy(sec, R)
        c1, c2 = bp["Bx"], bp["By"]
        # ACI 15.4.2 (c): halfway between the column face and the edge of the base plate
        return {"kind": "steel", "c1": c1, "c2": c2, "fx": min((sx + c1) / 4, c1 / 2), "fy": min((sy + c2) / 4, c2 / 2),
                "small_plate": f"{sx * 1000:.0f} x {sy * 1000:.0f} mm" if sx > c1 + 1e-9 or sy > c2 + 1e-9 else None,
                "element": col, "fc": None, "section": f"{sec.get('name') or col['section']} on base plate "
                f"{c1 * 1000:.0f}x{c2 * 1000:.0f} mm"}
    return {"kind": "other", "element": col, "section": sec.get("name") or col["section"]}


def _combo_R(res, fac, nid):
    R = None
    for c, k in fac.items():
        r = res["cases"].get(c, {}).get("reactions", {}).get(nid)
        if r is not None:
            R = k * np.asarray(r[:6], dtype=float) + (0 if R is None else R)
    return R


# --------------------------------------------------------------------------------------------- demands
class _Pressure:
    """Soil pressure under a rigid rectangular footing (B along X, L along Y, centred at 0) for a vertical load N and
    base moments (int q x dA = Mby, int q y dA = -Mbx). Full contact: linear. Partial contact: q = max(0, a + b x + c y)
    solved on a grid (no tension between footing and soil)."""
    NG = 120

    def __init__(self, B, L, N, Mbx, Mby):
        self.B, self.L = B, L
        A, Ix, Iy = B * L, B * L ** 3 / 12, L * B ** 3 / 12
        self.lin = (N / A, Mby / Iy, -Mbx / Ix)
        q0, gx, gy = self.lin
        self.corners = [q0 + gx * sx * B / 2 + gy * sy * L / 2 for sx in (-1, 1) for sy in (-1, 1)]
        self.partial = min(self.corners) < -1e-9
        self.ok = True
        self.ex = Mby / N if N > 0 else math.inf
        self.ey = -Mbx / N if N > 0 else math.inf
        if not self.partial:
            self.qmax, self.qmin = max(self.corners), min(self.corners)
            return
        if N <= 0 or abs(self.ex) >= B / 2 or abs(self.ey) >= L / 2:
            self.ok = False
            self.qmax, self.qmin = math.inf, 0.0
            return
        from scipy.optimize import least_squares
        n = self.NG
        self.hx, self.hy = B / n, L / n
        self.xc = -B / 2 + self.hx * (np.arange(n) + 0.5)
        self.yc = -L / 2 + self.hy * (np.arange(n) + 0.5)
        X, Y = np.meshgrid(self.xc, self.yc, indexing="ij")
        dA = self.hx * self.hy
        target = np.array([N, Mby, -Mbx])
        scale = np.array([N, N * B, N * L])

        def resid(p):
            q = np.maximum(p[0] + p[1] * X + p[2] * Y, 0.0)
            return (np.array([q.sum(), (q * X).sum(), (q * Y).sum()]) * dA - target) / scale
        best = None
        for start in (np.array(self.lin), np.array([2 * self.lin[0], 2 * self.lin[1], 2 * self.lin[2]]),
                      np.array([4 * self.lin[0], 3 * self.lin[1], 3 * self.lin[2]])):
            sol = least_squares(resid, start, xtol=1e-12, ftol=1e-12, gtol=1e-12, max_nfev=400)
            if best is None or sol.cost < best.cost:
                best = sol
            if sol.cost < 1e-14:
                break
        self.p = best.x
        self.grid = np.maximum(self.p[0] + self.p[1] * X + self.p[2] * Y, 0.0)
        if np.max(np.abs(resid(self.p))) > 1e-4:
            self.ok = False
        self.qmax = float(self.grid.max())
        self.qmin = 0.0
        self.contact = float((self.grid > 0).mean())

    @staticmethod
    def _w(c, h, a, b):
        """Overlap fraction of cells centred at c (size h) with [a, b]."""
        return np.clip((np.minimum(c + h / 2, b) - np.maximum(c - h / 2, a)) / h, 0.0, 1.0)

    def force(self, x1, x2, y1, y2, axis="x"):
        """Integral of q over a rectangle; with axis "y" the rectangle is given in swapped coordinates (y, x)."""
        if axis == "y":
            x1, x2, y1, y2 = y1, y2, x1, x2
        if not self.partial:
            return _force(self.lin, x1, x2, y1, y2)
        wx, wy = self._w(self.xc, self.hx, x1, x2), self._w(self.yc, self.hy, y1, y2)
        return float(wx @ self.grid @ wy) * self.hx * self.hy

    def moment(self, s1, s2, t1, t2, sf, axis="x"):
        """Integral of q (s - sf) over s in [s1, s2], t in [t1, t2]; s = x for axis "x", y for axis "y"."""
        if not self.partial:
            q0, gx, gy = self.lin
            q = (q0, gx, gy) if axis == "x" else (q0, gy, gx)
            return _moment_x(q, s1, s2, t1, t2, sf)
        if axis == "x":
            ws, wt = self._w(self.xc, self.hx, s1, s2), self._w(self.yc, self.hy, t1, t2)
            return float((ws * (self.xc - sf)) @ self.grid @ wt) * self.hx * self.hy
        ws, wt = self._w(self.yc, self.hy, s1, s2), self._w(self.xc, self.hx, t1, t2)
        return float(wt @ self.grid @ (ws * (self.yc - sf))) * self.hx * self.hy


def _spread_demands(B, L, t, col, d, R, w_area=0.0):
    """Factored demands of one combination on a spread footing (kN, m). d = (dx, dy, davg).

    The soil pressure carries the column load plus the footing weight (w_area per m2, factored); the weight is then
    taken off as a downward load at every section, so with full contact the design pressure is the column load alone."""
    dx, dy, da = d
    P = float(R[2])
    Mbx, Mby = -R[3] + t * R[1], -R[4] - t * R[0]           # moments at the footing base (footing.ts)
    N = P + w_area * B * L
    pr = _Pressure(B, L, N, Mbx, Mby)
    out = {"P": P, "N": N, "Mbx": float(Mbx), "Mby": float(Mby), "q": pr.lin, "qmax": pr.qmax, "qmin": pr.qmin,
           "partial": pr.partial, "contact": getattr(pr, "contact", 1.0), "ex": pr.ex, "ey": pr.ey}
    if P <= 0 or N <= 0:
        out["uplift"] = True
        return out
    if not pr.ok:
        out["overturn"] = True
        return out
    fx, fy = col["fx"], col["fy"]
    a1, a2 = 2 * fx, 2 * fy                                 # shear sections start from the same line (15.5.2)
    w = w_area

    def mom(axis, sec, half, width):
        """Largest net moment at a section ``sec`` from the centre, either side."""
        best = -math.inf
        for sg in (1, -1):
            lo, hi = (sec, half) if sg > 0 else (-half, -sec)
            m_ = pr.moment(lo, hi, -width / 2, width / 2, sg * sec, axis) * sg
            best = max(best, m_ - w * width * (half - sec) ** 2 / 2)
        return best

    def shear(axis, sec, half, width):
        if sec >= half:
            return 0.0
        return max(pr.force(sec, half, -width / 2, width / 2, axis), pr.force(-half, -sec, -width / 2, width / 2, axis)) \
            - w * width * (half - sec)
    MuX = mom("x", fx, B / 2, L)
    MuY = mom("y", fy, L / 2, B)
    VuX = shear("x", a1 / 2 + dx, B / 2, L)
    VuY = shear("y", a2 / 2 + dy, L / 2, B)
    b1, b2 = min(a1 + da, B), min(a2 + da, L)
    Vp = N - pr.force(-b1 / 2, b1 / 2, -b2 / 2, b2 / 2) - w * (B * L - b1 * b2)
    out.update(MuX=max(MuX, 0.0), MuY=max(MuY, 0.0), VuX=max(VuX, 0.0), VuY=max(VuY, 0.0), Vp=max(Vp, 0.0),
               Mt_y=float(abs(R[4])), Mt_x=float(abs(R[3])), b1=b1, b2=b2)
    return out


def _cap_demands(B, L, t, col, d, R, layout, dp, w_area):
    """Factored demands of one combination on a pile cap. w_area = factored cap weight per area (kN/m2)."""
    dx, dy, da = d
    n = len(layout)
    W = w_area * B * L
    Ptot = float(R[2]) + W
    Mbx, Mby = -R[3] + t * R[1], -R[4] - t * R[0]
    sx2 = sum(x * x for x, _ in layout)
    sy2 = sum(y * y for _, y in layout)
    P = [Ptot / n + (Mby * x / sx2 if sx2 > 0 else 0.0) - (Mbx * y / sy2 if sy2 > 0 else 0.0) for x, y in layout]
    out = {"P": float(R[2]), "Mbx": float(Mbx), "Mby": float(Mby), "piles": [float(v) for v in P], "W": W,
           "M_unresisted": float(math.hypot(Mbx if sy2 == 0 else 0.0, Mby if sx2 == 0 else 0.0))}
    if R[2] <= 0:
        out["uplift"] = True
        return out
    fx, fy = col["fx"], col["fy"]
    a1, a2 = 2 * fx, 2 * fy                                 # shear sections start from the same line (15.5.2)

    def side(coord, sec, half_len, width, sign):
        """Moment about and force beyond the section ``sec`` on one side (sign) along one axis."""
        M = V = 0.0
        for (x, y), Pi in zip(layout, P):
            u = sign * (x if coord == 0 else y) - sec
            V += _frac(u, dp) * Pi
            # moment of the part of the pile reaction beyond the section (reaction spread over the pile width)
            M += Pi * (u if u >= dp / 2 else max(u + dp / 2, 0.0) ** 2 / (2 * dp) if dp > 0 else 0.0)
        ext = max(half_len - sec, 0.0)
        return M - w_area * width * ext ** 2 / 2, V - w_area * width * ext
    mx, my = [side(0, fx, B / 2, L, s_)[0] for s_ in (1, -1)], [side(1, fy, L / 2, B, s_)[0] for s_ in (1, -1)]
    MuX, MuY = max(mx), max(my)
    VuX = max(side(0, a1 / 2 + dx, B / 2, L, s_)[1] for s_ in (1, -1)) if a1 / 2 + dx < B / 2 else 0.0
    VuY = max(side(1, a2 / 2 + dy, L / 2, B, s_)[1] for s_ in (1, -1)) if a2 / 2 + dy < L / 2 else 0.0
    b1, b2 = min(a1 + da, B), min(a2 + da, L)
    Vp = 0.0
    for (x, y), Pi in zip(layout, P):
        u = max(abs(x) - b1 / 2, abs(y) - b2 / 2)
        Vp += _frac(u, dp) * Pi
    Vp -= w_area * (B * L - b1 * b2)
    out.update(MuX=max(MuX, 0.0), MuY=max(MuY, 0.0), VuX=max(VuX, 0.0), VuY=max(VuY, 0.0), Vp=max(Vp, 0.0), b1=b1, b2=b2,
               Mt_y=float(abs(R[4])), Mt_x=float(abs(R[3])), Mtop=max(0.0, -min(mx + my)) if min(P) < 0 else 0.0,
               Pmax=max(P), Pmin=min(P), imax=int(np.argmax(P)))
    return out


def _pile_b0(x, y, B, L, a, d):
    """Critical perimeter at d/2 around a square pile of side a at (x, y), cut by the cap edges (cm in, cm out).
    Returns (b0, alpha_s, kind)."""
    s = a + d
    ex, ey = B / 2 - abs(x), L / 2 - abs(y)
    opts = [(4 * s, 40, "interior")]
    if ex < s / 2 + d:                 # the perimeter reaches the edge normal to X
        opts.append((s + 2 * (ex + s / 2), 30, "edge"))
    if ey < s / 2 + d:
        opts.append((s + 2 * (ey + s / 2), 30, "edge"))
    if ex < s / 2 + d and ey < s / 2 + d:
        opts.append(((ex + s / 2) + (ey + s / 2), 20, "corner"))
    return min(opts, key=lambda o: o[0])


# --------------------------------------------------------------------------------------------- bars
def choose_bars(As_req, width, n_width, opt, smax):
    """Smallest bar (by diameter) giving a spacing >= s_min; spacing rounded down to 2.5 cm and limited to smax.
    width: section width carrying As_req (cm); n_width: length across which the bars are laid (cm, less covers).
    Returns (name, n, s_cm, As_prov) with As_prov = n x bar area >= As_req when the spacing allows it."""
    smin = opt["s_min"] * 100

    def lay(name, s):
        ab = BARS[name][1]
        n = int(math.floor(n_width / s + 1e-9)) + 1
        while (n * ab < As_req and n_width / n >= smin - 1e-9) or n_width / max(n - 1, 1) > smax + 1e-9:
            n += 1
        return name, n, n_width / max(n - 1, 1), n * ab
    for name in opt["bars"]:
        ab = BARS[name][1]
        s = min(math.floor(ab * width / max(As_req, 1e-9) / 2.5) * 2.5, smax)
        if s >= smin - 1e-9:
            out = lay(name, s)
            if out[3] >= As_req - 1e-9:
                return out
    return lay(opt["bars"][-1], smin)


# --------------------------------------------------------------------------------------------- main
def footing_design(model: dict, options: dict | None = None, results: dict | None = None, rc: dict | None = None) -> dict:
    from .analysis import analyze
    from .connections import connection_inputs
    from .wall_footing import on_wall_footings
    opt = _opts(model, options)
    res = results or analyze(model)
    combos, cnotes = design_combinations(model)
    mats = {**MATERIALS, **model.get("materials", {})}
    shared, wnote = on_wall_footings(model)                      # columns that stand on the footing of a wall: designed there
    piles, _slab, _det = pile_inputs(model)
    kind = opt["type"] if opt["type"] != "auto" else ("piles" if piles["enabled"] else "spread")
    conn = connection_inputs(model)
    fy = GRADES[opt["grade"]]
    cover = opt["cover"] * 100
    layout = pile_layout(piles["n"], piles["spacing"]) if kind == "piles" else []
    dp = piles["size"]
    gamma = piles["concrete_density"]
    qa = (model.get("settings") or {}).get("allowable_bearing")
    svc, snotes = service_combinations(model)
    notes = list(cnotes) + wnote

    # ---- per support
    items = []
    for s in model.get("supports", []):
        f = s.get("footing")
        if not f or s.get("lateral") or s["node"] in shared:
            continue
        nid = s["node"]
        B, L, t = float(f["B"]), float(f["L"]), float(f["t"])
        col = _column_at(model, nid, mats, conn)
        it = {"node": nid, "label": f.get("label") or nid, "B": B, "L": L, "t": t, "flags": [], "rows": []}
        if col is None or col["kind"] == "other":
            it["flags"].append({"level": "error", "text": "no RC or steel column at this support: footing not designed"})
            it["column"] = None
            items.append(it)
            continue
        it["column"] = {k: v for k, v in col.items() if k != "element"} | {"id": col["element"]["id"]}
        if col["c1"] > B + 1e-9 or col["c2"] > L + 1e-9:
            it["flags"].append({"level": "error", "text": "the column (or base plate) is larger than the footing"})
            items.append(it)
            continue
        if col.get("small_plate"):
            it["flags"].append({"level": "warn", "text": f"the base plate {col['c1'] * 1000:.0f} x {col['c2'] * 1000:.0f} mm (Connections "
                                f"input) is smaller than the column {col['small_plate']}: enlarge the plate"})
        hp, Wp = pedestal_at(model, nid, gamma)                   # steel column on a pedestal: its height and weight
        for cid, fac in combos:
            R = _combo_R(res, fac, nid)
            if R is None:
                continue
            fd = dead_factor(model, fac, 0.0)
            it["rows"].append((cid, at_footing_top(R, hp, fd * Wp), fd))
        # service bearing (spread footings)
        if kind == "spread":
            W = B * L * t * gamma
            srows = []
            for cid, fac, _w in svc:
                R = _combo_R(res, fac, nid)
                if R is None:
                    continue
                fd = dead_factor(model, fac, 1.0)                  # the footing's own weight is dead load too
                R = at_footing_top(R, hp, fd * Wp)
                N = float(R[2]) + fd * W
                pr = _Pressure(B, L, N, -R[3] + t * R[1], -R[4] - t * R[0])
                fs = min((B / 2) / abs(pr.ex) if pr.ex else math.inf, (L / 2) / abs(pr.ey) if pr.ey else math.inf) \
                    if N > 0 else 0.0
                # with the dead load already reduced (0.6 D + W) the safety is in the combination: 1.0 is enough
                srows.append((cid, pr.qmax if pr.ok else math.inf, pr.qmin, N, pr.partial, pr.ok, fs,
                              opt["fs_overturning"] if fd >= 1 - 1e-9 else 1.0))
            it["service"] = srows
        items.append(it)

    # ---- groups of equal geometry
    groups: dict[tuple, list] = {}
    for it in items:
        if it.get("column") is None or not it["rows"]:
            continue
        c = it["column"]
        key = (round(it["B"], 4), round(it["L"], 4), round(it["t"], 4), round(c["c1"], 4), round(c["c2"], 4),
               round(c["fx"], 4), round(c["fy"], 4), c["kind"], round(c.get("fc") or 0, 1))
        groups.setdefault(key, []).append(it)
    out_groups = []
    for gi, (key, members) in enumerate(sorted(groups.items(), key=lambda kv: (-kv[0][0] * kv[0][1], kv[0]))):
        out_groups.append(_design_group(f"F{gi + 1}", members, kind, opt, fy, cover, layout, dp, gamma, qa, model, rc,
                                        piles["shape"]))
    for it in items:
        it.pop("rows", None)
    counts = {"ok": 0, "fail": 0, "not_covered": 0}
    for g in out_groups:
        counts[g["status"]] = counts.get(g["status"], 0) + 1
    utils = [g["util"] for g in out_groups if g["util"] is not None]
    fc_note = (f"Concrete fc' = {opt['fc']:g} ksc (INPUT)." if opt["fc"] else
               f"Concrete fc' of each footing = its column's concrete; under steel columns {FC_DEFAULT:g} ksc (ASSUMED).")
    notes += [
        f"Footing type: {'pile cap' if kind == 'piles' else 'spread footing on soil'}"
        + (" (piles are enabled in Connections)" if opt["type"] == "auto" and kind == "piles" else "")
        + (" (piles are off in Connections)" if opt["type"] == "auto" and kind == "spread" else "") + ".",
        f"Bottom bars {opt['grade']} (fy = {fy:.0f} ksc), clear cover {cover:.1f} cm (ACI 7.7.1, cast against earth). " + fc_note,
        "Footing sizes are the model's input; the footing is centred under the column. Bars: smallest size in "
        f"{', '.join(opt['bars'])} at a spacing of at least {opt['s_min'] * 100:.0f} cm (practice), at most "
        f"min({opt['s_max'] * 100:.0f} cm, 3t, 45 cm).",
        "Footings of equal size and column share one design (type F1, F2, ...) for the largest demand of the group.",
        ("Bar ends: 90-degree standard hooks at every bar end (practice); the development check uses the hook length."
         if opt["hooks"] == "always" else "Bar ends: straight where ld fits beyond the column face, else 90-degree hooks."),
    ]
    if kind == "spread":
        notes.append("Net factored soil pressure from the column forces only (the footing's own weight is balanced by its "
                     "own soil pressure); moments of the horizontal reactions about the footing base included.")
        notes.append("Two-way shear: unbalanced column moments transferred by eccentric shear, gamma_v of ACI 11.12.6.2, "
                     "both directions added (conservative).")
        notes += snotes
        notes.append(f"Overturning: FS = {opt['fs_overturning']:g} for service combinations with the full dead load, 1.0 for those with a "
                     "reduced dead load (0.6 D + W), where the safety is in the load factors. The footing weight takes the dead "
                     "load factor of the combination.")
        notes.append(("Service bearing: footing weight added, soil above the footing and the floor slab not added; "
                      f"allowable bearing {qa:g} kN/m2 (INPUT)." if qa else "Service bearing not checked: no allowable "
                      "bearing pressure in the model settings."))
    else:
        notes.append(f"Pile cap on {piles['n']} x {piles['shape']} {dp * 1000:.0f} mm piles at {piles['spacing'] * 1000:.0f} mm "
                     "(Connections input). Factored pile reactions of a rigid cap from the column forces plus the cap "
                     "weight times the combination's dead load factor; the cap weight is deducted again at each section.")
        notes.append("Piles taken as squares of side = pile size for the punching perimeters; reactions of piles cut by a "
                     "shear section counted by ACI 15.5.4. Two-way shear around the column includes the column "
                     "moments by eccentric shear (11.12.6, both directions added). Pile capacity: see the pile check in Connections.")
    return {"code": "EIT1008", "code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "type": kind,
            "options": opt, "groups": out_groups, "footings": items, "layout": layout,
            "summary": {**counts, "n": len(out_groups), "n_footings": len(items), "max_util": max(utils) if utils else None},
            "notes": notes}


def _design_group(name, members, kind, opt, fy, cover, layout, dp, gamma, qa, model, rc, pshape="hexagon"):
    it0 = members[0]
    B, L, t = it0["B"], it0["L"], it0["t"]
    col = it0["column"]
    fc = opt["fc"] or col.get("fc") or FC_DEFAULT
    texts: dict = {}                                       # the same remark at several supports is printed once
    for it in members:
        for f_ in it["flags"]:
            texts.setdefault((f_["level"], f_["text"]), []).append(it["label"])
    flags = [{"level": lv, "text": tx, "where": ", ".join(wh[:3]) + (f" and {len(wh) - 3} more" if len(wh) > 3 else "")}
             for (lv, tx), wh in texts.items()]
    Bc, Lc, tc = B * 100, L * 100, t * 100
    # effective depths: X bars in the bottom layer; the layer order is decided after the bars are known (start DB16)
    db0 = BARS[opt["bars"][min(1, len(opt["bars"]) - 1)]][0]
    checks = []
    nc_reasons = []

    def depths(dbx, dby):
        dx = tc - cover - dbx / 2
        dy = tc - cover - dbx - dby / 2
        return dx, dy, (dx + dy) / 2

    dx, dy, da = depths(db0, db0)
    # ---- demands for every footing of the group and every combination
    env = {}

    def keep(k, v, combo, where, extra=None):
        if k not in env or v > env[k][0]:
            env[k] = (v, combo, where, extra or {})

    for _iter in range(2):          # second pass with the chosen bar sizes
        env.clear()
        for it in members:
            colm = it["column"]
            for cid, R, fd in it["rows"]:
                if kind == "piles":
                    w_area = fd * gamma * t
                    dm = _cap_demands(B, L, t, colm, (dx / 100, dy / 100, da / 100), R, layout, dp, w_area)
                else:
                    dm = _spread_demands(B, L, t, colm, (dx / 100, dy / 100, da / 100), R, fd * gamma * t)
                if dm.get("uplift"):
                    nc_reasons.append(f"net uplift at {it['label']} ({cid}): top bars and anchorage not designed")
                    continue
                if dm.get("overturn"):
                    nc_reasons.append(f"resultant outside the footing at {it['label']} ({cid}): overturning, not designed")
                    continue
                if dm.get("partial"):
                    keep("partial", 1.0 - dm["contact"], cid, it["label"], dm)
                keep("MuX", dm["MuX"], cid, it["label"], dm)
                keep("MuY", dm["MuY"], cid, it["label"], dm)
                keep("VuX", dm["VuX"], cid, it["label"], dm)
                keep("VuY", dm["VuY"], cid, it["label"], dm)
                keep("P", dm["P"], cid, it["label"], dm)
                b1, b2 = dm["b1"] * 100, dm["b2"] * 100
                b0 = 2 * (b1 + b2)
                K = KGF_PER_KN
                gy = 1 - 1 / (1 + 2 / 3 * math.sqrt(b1 / b2))              # moment about Y: bending across b1 (X)
                gx = 1 - 1 / (1 + 2 / 3 * math.sqrt(b2 / b1))
                vu = (dm["Vp"] * K / (b0 * da) + gy * dm["Mt_y"] * K * 100 * (b1 / 2) / _jc(b1, b2, da)
                      + gx * dm["Mt_x"] * K * 100 * (b2 / 2) / _jc(b2, b1, da))
                keep("vp", vu, cid, it["label"], {**dm, "b0": b0, "gx": gx, "gy": gy})
                if kind == "piles":
                    if dm["Pmin"] < 0:
                        keep("Pten", -dm["Pmin"], cid, it["label"], dm)
                        keep("Mtop", dm["Mtop"], cid, it["label"], dm)
                    keep("Ppile", dm["Pmax"], cid, it["label"], dm)
                    if dm.get("M_unresisted", 0) > 0.01:
                        keep("Mun", dm["M_unresisted"], cid, it["label"], dm)
        if not env:
            break
        # ---- bars
        rebar = {}
        smax = min(opt["s_max"] * 100, 3 * tc, 45.0)
        rho_t = RHO_TEMP[opt["grade"]]
        for axis, Mk, width, span, d_, along in (("x", "MuX", Lc, Bc, dx, "X"), ("y", "MuY", Bc, Lc, dy, "Y")):
            Mu = env[Mk][0] * KGF_PER_KN * 100
            from .rc_design import as_required
            As_req = as_required(Mu, width, d_, fc, fy)
            As_min = rho_t * width * tc
            As_d = max(As_req, As_min)
            band = None
            beta = max(B, L) / min(B, L)
            short = (axis == "x" and B < L - 1e-9) or (axis == "y" and L < B - 1e-9)
            if short and beta > 1 + 1e-9:
                # ACI 15.4.4.2: 2/(beta+1) of the short-direction steel within the central band = short side
                As_band = As_d * 2 / (beta + 1)
                band_w = min(B, L) * 100
                band = {"beta": beta, "As_band": As_band, "band_w": band_w}
                As_d = max(As_d, As_band * width / band_w)            # uniform spacing set by the band (conservative)
            nm, n, s_act, As_prov = choose_bars(As_d, width, width - 2 * cover, opt, smax)
            rebar[axis] = {"bar": nm, "n": n, "s": s_act, "As_req": As_req if math.isfinite(As_req) else None,
                           "As_min": As_min, "As_design": As_d, "As_prov": n * BARS[nm][1], "band": band,
                           "d": d_, "width": width, "span": span, "Mu": env[Mk][0], "along": along}
        new = depths(BARS[rebar["x"]["bar"]][0], BARS[rebar["y"]["bar"]][0])
        if all(abs(a - b) < 1e-9 for a, b in zip(new, (dx, dy, da))):
            break
        dx, dy, da = new
    if not env:
        return {"name": name, "type": kind, "B": B, "L": L, "t": t, "column": col, "members": [m["label"] for m in members],
                "nodes": [m["node"] for m in members], "status": "not_covered", "util": None, "checks": [], "flags": flags,
                "reason": "; ".join(sorted(set(nc_reasons))) or "no factored results", "rebar": {}, "fc": fc, "fy": fy}
    for r_ in sorted(set(nc_reasons)):
        flags.append({"level": "error", "text": r_, "where": ""})
    if "partial" in env:
        v, cmb, wh, _ = env["partial"]
        flags.append({"level": "info", "where": wh, "text": f"partial soil contact under factored loads (least contact "
                      f"{(1 - v) * 100:.0f}% of the base, {cmb}): designed with the no-tension soil pressure"})

    rebar["x"]["d"], rebar["y"]["d"] = dx, dy
    # ---- flexure
    for axis, Mk, lab in (("x", "MuX", "X"), ("y", "MuY", "Y")):
        rb = rebar[axis]
        Mu, cmb, wh, _ = env[Mk]
        As = rb["As_prov"]
        b_, d_ = rb["width"], rb["d"]
        a = As * fy / (0.85 * fc * b_)
        phiMn = PHI_B * As * fy * (d_ - a / 2) / 100 / KGF_PER_KN
        sec = col["fx"] if axis == "x" else col["fy"]
        checks.append(_chk(f"flexure_{axis}", f"Flexure, bars along {lab}", "15.4.2 / 10.2", Mu, phiMn, "kN·m",
                           {"b (cm)": b_, "d (cm)": d_, "section from centre (m)": sec, "As prov (cm²)": As,
                            "As req (cm²)": rb["As_req"], "a (cm)": a}, cmb, where=wh))
        rho = As / (b_ * d_)
        rmax = 0.75 * rho_balanced(fc, fy)
        checks.append(_chk(f"rho_max_{axis}", f"Max. steel ratio, bars along {lab}", "10.3.3", rho, rmax, "ratio",
                           {"rho": rho, "0.75 rho_b": rmax}))
        checks.append(_chk(f"as_min_{axis}", f"Min. steel (shrinkage/temp.), bars along {lab}", "10.5.4 / 7.12.2",
                           rb["As_min"], As, "cm²", {"rho_t": RHO_TEMP[opt["grade"]], "t (cm)": tc},
                           ratio=rb["As_min"] / As))
        if rb["band"]:
            bd = rb["band"]
            in_band = bd["band_w"] / rb["s"] * BARS[rb["bar"]][1]                   # steel per width x band width
            checks.append(_chk(f"band_{axis}", f"Central band, bars along {lab}", "15.4.4.2", bd["As_band"], in_band, "cm²",
                               {"beta": bd["beta"], "band width (cm)": bd["band_w"]}))
        smax = min(opt["s_max"] * 100, 3 * tc, 45.0)
        checks.append(_chk(f"spacing_{axis}", f"Bar spacing, bars along {lab}", "10.5.4 / 7.6", rb["s"], smax, "cm",
                           {"s min (practice, cm)": opt["s_min"] * 100}))
    # ---- one-way shear (Vc = 0.53 sqrt fc' b d, 11.3.1.1)
    for axis, Vk, lab, width, d_ in (("x", "VuX", "X", Lc, dx), ("y", "VuY", "Y", Bc, dy)):
        Vu, cmb, wh, _ = env[Vk]
        phiVc = PHI_V * 0.53 * math.sqrt(fc) * width * d_ / KGF_PER_KN
        checks.append(_chk(f"shear_{axis}", f"One-way shear, section normal to {lab}", "15.5.2 / 11.3.1.1", Vu, phiVc, "kN",
                           {"b (cm)": width, "d (cm)": d_, "section at d from the column face": True},
                           cmb if Vu > 1e-9 else "", where=wh if Vu > 1e-9 else ""))
    # ---- two-way shear around the column
    a1, a2 = 2 * col["fx"] * 100, 2 * col["fy"] * 100         # = the column (RC, pedestal); reduced plate (15.5.2)
    bc = max(a1, a2) / min(a1, a2)
    b1, b2 = min(a1 + da, Bc), min(a2 + da, Lc)
    b0 = 2 * (b1 + b2)
    vc = _vc2(fc, bc, 40, b0, da)
    if a1 + da >= Bc - 1e-9 or a2 + da >= Lc - 1e-9:
        flags.append({"level": "info", "where": "", "text": "the two-way shear perimeter at d/2 lies outside the footing: "
                      "two-way shear around the column does not govern (one-way shear checked)"})
    else:
        vu, cmb, wh, dm = env["vp"]
        clause = "11.12.2.1 / 11.12.6" if kind == "spread" else "15.5.4 / 11.12.2.1 / 11.12.6"
        checks.append(_chk("punching", "Two-way shear at d/2 around the column", clause, vu, PHI_V * vc, "ksc",
                           {"b0 (cm)": b0, "d (cm)": da, "Vu (kN)": dm["Vp"], "gamma_v (My)": dm["gy"],
                            "gamma_v (Mx)": dm["gx"], "Mu,y (kN·m)": dm["Mt_y"], "Mu,x (kN·m)": dm["Mt_x"], "beta_c": bc,
                            "vc (ksc)": vc}, cmb, where=wh))
    if kind == "piles":
        if "Pten" in env:
            v, cmb, wh, _ = env["Pten"]
            top = env["Mtop"][0]
            flags.append({"level": "error" if top > 0 else "warn", "where": wh, "text": f"pile in tension {v:.1f} kN under "
                          f"factored loads ({cmb}): the pile's tension capacity and its connection to the cap are not checked"
                          + (f"; the cap then bends upwards ({top:.1f} kN·m) and its top bars are not designed" if top > 0 else "")})
        Pp, cmb, wh, dm = env["Ppile"]
        xp, yp = layout[dm["imax"]]
        a = dp * 100
        b0p, als, pk = _pile_b0(xp * 100, yp * 100, Bc, Lc, a, da)
        vcp = _vc2(fc, 1.0, als, b0p, da)
        checks.append(_chk("punching_pile", f"Two-way shear around the most loaded pile ({pk})", "11.12.2.1", Pp,
                           PHI_V * vcp * b0p * da / KGF_PER_KN, "kN",
                           {"b0 (cm)": b0p, "d (cm)": da, "alpha_s": als, "vc (ksc)": vcp, "pile at (m)": f"{xp:+.3f}, {yp:+.3f}"},
                           cmb, where=wh))
        farx = max(abs(x) * 100 - a1 / 2 for x, _ in layout)
        fary = max(abs(y) * 100 - a2 / 2 for _, y in layout)
        if len(layout) > 1 and farx < dx and fary < dy:
            flags.append({"level": "info", "where": "", "text": "all piles lie within d of the column face: one-way shear "
                          "at d is small by ACI 15.5.4; deep cap action (ACI 11.8, strut-and-tie) is not checked"})
        if "Mun" in env:
            Mu_, cmb, wh, _ = env["Mun"]
            flags.append({"level": "warn", "where": wh, "text": ("one pile" if len(layout) == 1 else f"{len(layout)} piles in one row")
                          + f": a moment of {Mu_:.1f} kN·m ({cmb}) " + ("" if len(layout) == 1 else "across the row ")
                          + "is not taken by the piles; tie beams must carry it (not checked)"})
    # ---- development of the bottom bars beyond the critical section
    for axis, lab in (("x", "X"), ("y", "Y")):
        rb = rebar[axis]
        half = (Bc if axis == "x" else Lc) / 2
        sec = (col["fx"] if axis == "x" else col["fy"]) * 100
        avail = half - sec - cover
        lds, ldh = ld_straight(rb["bar"], fc, fy), ld_hook(rb["bar"], fc, fy)
        hooked = opt["hooks"] == "always" or lds > avail
        need = ldh if hooked else lds
        rb.update(hook=hooked, ld=lds, ldh=ldh, avail=avail, hook_leg=12 * BARS[rb["bar"]][0])
        checks.append(_chk(f"anchorage_{axis}", f"Development beyond the column face, bars along {lab}",
                           "12.5 (hook)" if hooked else "12.2.2", need, avail, "cm",
                           {"ld straight (cm)": lds, "ldh hook (cm)": ldh, "hooked": hooked}))
    # ---- depth above the bottom bars (15.7)
    dmin = 30.0 if kind == "piles" else 15.0
    checks.append(_chk("depth", "Depth above the bottom bars", "15.7", dmin, min(dx, dy), "cm", {"d min (cm)": dmin},
                       ratio=dmin / min(dx, dy)))
    # ---- column base: bearing and dowels (RC columns)
    Pu, cmb, wh, _ = env["P"]
    if col["kind"] in ("rc", "pedestal"):
        A1 = a1 * a2
        fcc = col.get("fc") or fc
        scale = min(Bc / a1, Lc / a2)
        A2 = A1 * scale ** 2
        k_ = min(math.sqrt(A2 / A1), 2.0)
        phiPn_col = PHI_BEAR * 0.85 * fcc * A1 / KGF_PER_KN
        phiPn_ft = PHI_BEAR * 0.85 * fc * A1 * k_ / KGF_PER_KN
        checks.append(_chk("bearing", "Bearing at the column base", "10.17.1", Pu, min(phiPn_col, phiPn_ft), "kN",
                           {"A1 (cm²)": A1, "sqrt(A2/A1) <= 2": k_, "phi Pn column (kN)": phiPn_col,
                            "phi Pn footing (kN)": phiPn_ft}, cmb, where=wh))
        dowel = {"As_min": 0.005 * A1}
        cbar = None
        if rc and col.get("id") in (rc.get("members") or {}):
            r_ = rc["members"][col["id"]].get("rebar") or {}
            txt = str(r_.get("bars") or "")
            if "-" in txt:
                n_, nm_ = txt.split("-", 1)
                if nm_ in BARS:
                    cbar = (int(n_), nm_)
        if cbar:
            n_, nm_ = cbar
            dowel.update(n=n_, bar=nm_, As=n_ * BARS[nm_][1], source="column bars from the RC design")
            checks.append(_chk("dowels", "Dowels (column bars into the footing)", "15.8.2.1", dowel["As_min"], dowel["As"], "cm²",
                               {"bars": f"{n_}-{nm_}"}, ratio=dowel["As_min"] / dowel["As"]))
            ldc = ld_compression(nm_, fc, fy)
            avail_c = tc - cover - BARS[rebar["x"]["bar"]][0] - BARS[rebar["y"]["bar"]][0]
            dowel.update(ldc=ldc, avail=avail_c)
            checks.append(_chk("dowel_ld", "Dowel embedment (compression development)", "12.3 / 15.8.2.3", ldc, avail_c, "cm",
                               {"ldc (cm)": ldc, "available (cm)": avail_c, "bar": nm_}))
        else:
            dowel.update(source="column bars not known: run the RC design; at least 0.005 Ag")
        rebar["dowels"] = dowel
    else:
        rebar["dowels"] = None
        flags.append({"level": "info", "where": "", "text": "steel column: bearing under the base plate and the anchor bolts are "
                      "checked in Connections (base plate)"})
    # ---- service bearing
    service = None
    if kind == "spread":
        rows = [(it["label"], *r_) for it in members for r_ in (it.get("service") or [])]
        if rows:
            wh, cid, qmax, qmin, N, partial, ok_, *_ = max(rows, key=lambda r_: r_[2])
            wo = min(rows, key=lambda r_: r_[7] / r_[8])
            fs_req = wo[8]
            if math.isfinite(wo[7]):
                checks.append(_chk("overturning", "Overturning (service), FS = (B/2) / e", "practice (ASSUMED)", fs_req,
                                   wo[7], "", {"FS": wo[7], "FS required": fs_req}, wo[1], ratio=fs_req / max(wo[7], 1e-9),
                                   where=wo[0]))
            service = {"where": wh, "combo": cid, "qmax": qmax, "qmin": qmin, "N": N, "qa": qa, "partial": partial}
            bad = [r_ for r_ in rows if not r_[6]]
            if bad:
                flags.append({"level": "error", "where": bad[0][0], "text": f"service resultant outside the footing "
                              f"({bad[0][1]}): overturning; bearing not checked"})
            elif qa:
                checks.append(_chk("bearing_soil", "Soil bearing (service)", "allowable (INPUT)", qmax, float(qa), "kN/m²",
                                   {"N incl. footing (kN)": N, "q min (kN/m²)": qmin,
                                    "partial contact": "yes (no tension)" if partial else "no"}, cid, where=wh))
    checks.sort(key=lambda c_: -c_["ratio"])
    worst = checks[0]
    status = "ok" if worst["ratio"] <= 1 + 1e-9 and not any(f_["level"] == "error" for f_ in flags) else "fail"
    if any(f_["level"] == "error" for f_ in flags) and worst["ratio"] <= 1 + 1e-9:
        status = "not_covered"
    g = {"name": name, "type": kind, "B": B, "L": L, "t": t, "column": col, "members": [m["label"] for m in members],
         "nodes": [m["node"] for m in members], "status": status, "util": worst["ratio"], "governing": worst,
         "checks": checks, "flags": flags, "rebar": rebar, "fc": fc, "fy": fy, "grade": opt["grade"], "cover": cover,
         "d": {"x": dx, "y": dy, "avg": da}, "service": service,
         "piles": {"layout": layout, "size": dp, "shape": pshape} if kind == "piles" else None,
         "demands": {k: {"value": v[0], "combo": v[1], "where": v[2]} for k, v in env.items()}}
    from .footing_draw import footing_figures
    g["figures"] = footing_figures(g, opt, pshape)
    return g


def design_foundations(model: dict, options: dict | None = None, rc_options: dict | None = None, results: dict | None = None) -> dict:
    """Analysis + RC design of the columns (for the dowel bars) + footing design, as the API and the reports use it."""
    from .analysis import analyze
    res = results or analyze(model)
    rc = None
    mats = {**MATERIALS, **model.get("materials", {})}
    if any(mats.get(model["sections"].get(e["section"], {}).get("material", ""), {}).get("kind") == "concrete"
           and e.get("type") == "column" for e in model["elements"]):
        from .rc_design import rc_design
        try:
            rc = rc_design(model, rc_options or {}, results=res)
        except (ValueError, KeyError):
            rc = None
    return footing_design(model, options, res, rc)


__all__ = ["footing_design", "design_foundations", "ld_straight", "ld_hook", "ld_compression", "choose_bars", "DEFAULTS"]
