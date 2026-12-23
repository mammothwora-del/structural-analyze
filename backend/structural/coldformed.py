"""Cold-formed lip channel (C-lip) members to AISI S100-16, LRFD, effective width method.

Section ``shape: lipchannel`` (h, b, c = lip, t, all out to out, metres). Internal units kN, m (stress kN/m2).
Axes as in sections.py: y = major axis (My, bending in the depth, about the axis of symmetry), z = minor axis (Mz).

Corners: inside bend radius R = 1.0 t unless the section has its own ``r``. With R = t the area worked out here equals the
supplier's table (A / t = centre-line length with rounded corners), so that is the radius those sizes are rolled with.
Gross A, I and S are the smaller of the model's section properties (the supplier's for a table size) and those of the rounded
centre-line model below: they agree within 1 % except for the rows flagged in steel_tables.py (LC 90x45x15, LC 120x60x25).
Effective properties are the gross value times (effective / gross) of the centre-line model. J, Cw, the shear centre and j
come from that model too.

Clauses (AISI S100-16):
  * Effective width, Appendix 1: 1.1 uniformly compressed stiffened element, 1.1.2 web under a stress gradient, 1.2.1 and
    1.2.2 lips (unstiffened, uniform or gradient), 1.3 flange with a simple lip edge stiffener.
  * D2 tension (yielding of the gross section) phi 0.90.
  * E2 yielding and global buckling (flexural, flexural-torsional), E3 local buckling interacting (Ae at Fn), E4 distortional
    buckling; phi_c 0.85.
  * F2 yielding and global (lateral-torsional) buckling, F3 local buckling interacting (Se at Fn), F4 distortional
    buckling; phi_b 0.90. Elastic distortional stress in closed form (Appendix 2, 2.3.1.3 compression / 2.3.3.3 bending)
    with no rotational restraint from the sheeting (k_phi = 0) and beta = 1, both conservative.
  * G2.1 shear of webs without stiffeners (kv = 5.34), phi_v 0.95; H2 bending + shear; H1.1 / H1.2 axial + biaxial bending.

Not included: the inelastic reserve (F2.4), web crippling (G5), torsion from loads off the shear centre (H4), bolt holes and
net-section rupture, connections (J), distortional buckling in minor-axis bending (no closed form in the standard).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from .sections import section_properties

PHI_B, PHI_C, PHI_V, PHI_T = 0.90, 0.85, 0.95, 0.90
NU = 0.3
R_OVER_T = 1.0
KV = 5.34


def _not_covered(msg: str):
    from .steel_design import NotCovered
    return NotCovered(msg)


# ------------------------------------------------------------------------------------------------ section model
@dataclass(frozen=True)
class LipC:
    """Rounded centre-line model. x from the web centre-line towards the lips, y up from mid-depth."""
    h: float
    b: float
    c: float
    t: float
    r: float
    hw: float            # flat width of the web
    w: float             # flat width of a flange
    d: float             # flat width of a lip
    # properties of the centre-line model
    Am: float
    Ixm: float
    Iym: float
    xcm: float           # centroid from the web centre-line
    # gross properties used in the strengths
    A: float
    Ix: float
    Iy: float
    Sx: float            # major
    Sy_: float           # minor, as given (extreme fibre)
    J: float
    Cw: float
    x0: float            # centroid to shear centre, NEGATIVE (behind the web), AISI sign convention
    j: float             # half of the monosymmetry constant, bending about the minor axis

    @property
    def rx(self):
        return math.sqrt(self.Ix / self.A)

    @property
    def ry(self):
        return math.sqrt(self.Iy / self.A)

    @property
    def ro(self):
        return math.sqrt(self.rx ** 2 + self.ry ** 2 + self.x0 ** 2)


def _centreline(h, b, c, t, r, n=8):
    """Points of the rounded centre-line, from the tip of the bottom lip to the tip of the top lip."""
    rc = r + t / 2
    xw, xl = 0.0, b - t                         # web and lip centre-lines
    yb, yt = -(h - t) / 2, (h - t) / 2          # flange centre-lines
    tip = h / 2 - c

    def arc(cx, cy, a0, a1):
        return [(cx + rc * math.cos(a), cy + rc * math.sin(a)) for a in np.radians(np.linspace(a0, a1, n + 1))]
    return np.array([(xl, -tip)] + arc(xl - rc, yb + rc, 0, -90) + arc(xw + rc, yb + rc, 270, 180)
                    + arc(xw + rc, yt - rc, 180, 90) + arc(xl - rc, yt - rc, 90, 0) + [(xl, tip)])


def _line_props(seg: np.ndarray, t: np.ndarray):
    """A, xc, yc, Ix (about the x axis through the centroid), Iy of thin segments (x1, y1, x2, y2)."""
    x1, y1, x2, y2 = seg.T
    L = np.hypot(x2 - x1, y2 - y1)
    a = L * t
    A = a.sum()
    xc, yc = (a * (x1 + x2) / 2).sum() / A, (a * (y1 + y2) / 2).sum() / A
    Ix = (a * (y1 ** 2 + y1 * y2 + y2 ** 2) / 3).sum() - A * yc ** 2
    Iy = (a * (x1 ** 2 + x1 * x2 + x2 ** 2) / 3).sum() - A * xc ** 2
    return A, xc, yc, Ix, Iy


@lru_cache(maxsize=2048)
def _model(h, b, c, t, r):
    P = _centreline(h, b, c, t, r)
    seg = np.hstack([P[:-1], P[1:]])
    A, xc, yc, Ix, Iy = _line_props(seg, np.full(len(seg), t))
    Q = P - [xc, yc]
    x1, y1, x2, y2 = Q[:-1, 0], Q[:-1, 1], Q[1:, 0], Q[1:, 1]
    a = np.hypot(x2 - x1, y2 - y1) * t

    def integ(u1, u2, v1, v2):                  # integral of u v over segments, both linear
        return (a * (2 * u1 * v1 + 2 * u2 * v2 + u1 * v2 + u2 * v1) / 6).sum()
    om = np.concatenate([[0.0], np.cumsum(x1 * y2 - x2 * y1)])
    xs = integ(om[:-1], om[1:], y1, y2) / Ix    # shear centre from the centroid (symmetric section: ys = 0)
    om = np.concatenate([[0.0], np.cumsum((x1 - xs) * y2 - (x2 - xs) * y1)])
    om = om - (a * (om[:-1] + om[1:]) / 2).sum() / A
    Cw = integ(om[:-1], om[1:], om[:-1], om[1:])
    # integrals for j by Simpson on each straight segment (exact for cubics)
    xm, ym = (x1 + x2) / 2, (y1 + y2) / 2
    cub = lambda x, y: x ** 3 + x * y ** 2      # noqa: E731
    I3 = (a * (cub(x1, y1) + 4 * cub(xm, ym) + cub(x2, y2)) / 6).sum()
    J = (np.hypot(x2 - x1, y2 - y1)).sum() * t ** 3 / 3
    return A, Ix, Iy, xc, J, Cw, xs, I3 / (2 * Iy) - xs


def lipc(sec: dict) -> LipC:
    """Section model with the applicability limits of the effective width method (S100-16 Table B4.1-1)."""
    h, b, c, t = (float(sec[k]) for k in ("h", "b", "c", "t"))
    r = float(sec.get("r") or R_OVER_T * t)
    hw, w, d = h - 2 * (r + t), b - 2 * (r + t), c - (r + t)
    if hw <= 0 or w <= 0 or d <= 0:
        raise _not_covered("lip channel: the flat widths are zero or negative with the bend radius "
                           f"R = {r * 1000:.1f} mm; check the dimensions")
    if hw / t > 200:
        raise _not_covered(f"lip channel web h/t = {hw / t:.0f} > 200 (AISI S100 B4.1, web without stiffeners)")
    if w / t > 60:
        raise _not_covered(f"lip channel flange w/t = {w / t:.0f} > 60 (AISI S100 B4.1, simple lip stiffener)")
    if c / w > 0.8:
        raise _not_covered(f"lip channel lip / flange flat width D/w = {c / w:.2f} > 0.8 (AISI S100 App. 1, Table 1.3-1)")
    if r / t > 10:
        raise _not_covered(f"lip channel bend radius R/t = {r / t:.0f} > 10 (AISI S100 B4.1)")
    if t > 0.0254:
        raise _not_covered("lip channel thicker than 25.4 mm (outside AISI S100 A1.1)")
    A, Ix, Iy, xc, J, Cw, xs, j = _model(h, b, c, t, r)
    p = section_properties(sec)
    Sx, Sy = Ix / (h / 2), Iy / (b - t / 2 - xc)
    return LipC(h, b, c, t, r, hw, w, d, A, Ix, Iy, xc, min(p.A, A), min(p.Iy, Ix), min(p.Iz, Iy), min(p.Sy, Sx), min(p.Sz, Sy),
                J, Cw, xs, j)


# ------------------------------------------------------------------------------------------------ effective widths
def rho(k: float, width: float, t: float, f: float, E: float) -> float:
    """Local reduction factor (App. 1, 1.1-1 to 1.1-4)."""
    if f <= 0 or width <= 0:
        return 1.0
    Fcrl = k * math.pi ** 2 * E / (12 * (1 - NU ** 2)) * (t / width) ** 2
    lam = math.sqrt(f / Fcrl)
    return 1.0 if lam <= 0.673 else (1 - 0.22 / lam) / lam


def flange_with_lip(s: LipC, f: float, E: float, lip_eff: float) -> dict:
    """Uniformly compressed flange with a simple lip at 90 degrees (App. 1, 1.3). ``lip_eff``: effective width of the lip
    as an unstiffened element (d's). Returns the flange widths next to the lip (b1) and next to the web (b2), and ds."""
    t, w, d, D = s.t, s.w, s.d, s.c
    S = 1.28 * math.sqrt(E / f)                                                          # 1.3-7
    if w / t <= 0.328 * S:
        return {"b": w, "b1": w / 2, "b2": w / 2, "ds": lip_eff, "RI": 1.0, "k": 4.0, "Ia": 0.0}
    Is = d ** 3 * t / 12                                                                 # 1.3-10 with theta = 90 deg
    Ia = t ** 4 * min(399 * (w / t / S - 0.328) ** 3, 115 * w / t / S + 5)               # 1.3-8
    RI = min(Is / Ia, 1.0)                                                               # 1.3-9
    n = max(0.582 - w / t / (4 * S), 1 / 3)                                              # 1.3-11
    k = min((3.57 if D / w <= 0.25 else 4.82 - 5 * D / w) * RI ** n + 0.43, 4.0)         # Table 1.3-1
    b = rho(k, w, t, f, E) * w
    b1 = b / 2 * RI                                                                      # 1.3-5
    return {"b": b, "b1": b1, "b2": b - b1, "ds": lip_eff * RI, "RI": RI, "k": k, "Ia": Ia}


def web_gradient(width: float, t: float, f1: float, f2: float, E: float, h_o: float, b_o: float) -> tuple[float, float]:
    """Stiffened element under a stress gradient (App. 1, 1.1.2). f1 = larger compression (> 0), f2 = the other edge
    (tension < 0). Returns the effective widths b1 next to f1 and b2 (next to b1's far side: the neutral axis or f2)."""
    if f1 <= 0:
        return width, 0.0
    psi = abs(f2 / f1)
    if f2 < 0:
        k = 4 + 2 * (1 + psi) ** 3 + 2 * (1 + psi)                                       # 1.1.2-2
        be = rho(k, width, t, f1, E) * width
        b1 = be / (3 + psi)
        if h_o / b_o <= 4:
            b2 = be / 2 if psi > 0.236 else be - b1
        else:
            b2 = be / (1 + psi) - b1
        return b1, max(b2, 0.0)
    k = 4 + 2 * (1 - psi) ** 3 + 2 * (1 - psi)                                           # 1.1.2-7
    be = rho(k, width, t, f1, E) * width
    b1 = be / (3 - psi)
    return b1, be - b1


def lip_gradient(d: float, t: float, f1: float, f2: float, E: float) -> float:
    """Effective width of a lip whose stress falls from f1 at the corner to f2 at the tip (App. 1, 1.2.2)."""
    if f1 <= 0:
        return d
    psi = f2 / f1
    k = 0.578 / (psi + 0.34) if psi >= 0 else 1.70 + 5 * abs(psi) + 17.1 * psi ** 2
    return rho(k, d, t, f1, E) * d


def _corners(s: LipC):
    """Straight chords of the four corners, always fully effective: rows (x1, y1, x2, y2)."""
    P = _centreline(s.h, s.b, s.c, s.t, s.r)
    n = 9
    out = []
    for k in range(4):
        q = P[1 + k * n:1 + (k + 1) * n]
        out.append(np.hstack([q[:-1], q[1:]]))
    return np.vstack(out)


_corner_cache = lru_cache(maxsize=2048)(_corners)


def _assemble(s: LipC, flats: list[tuple[float, float, float, float]]):
    seg = np.vstack([_corner_cache(s), np.array([q for q in flats if abs(q[2] - q[0]) + abs(q[3] - q[1]) > 1e-12])])
    return _line_props(seg, np.full(len(seg), s.t))


@lru_cache(maxsize=20000)
def effective_major(s: LipC, f: float, E: float) -> dict:
    """Effective section in major-axis bending with the stress f at the extreme compression fibre.
    ``Se`` and ``Ie`` are scaled to the gross properties used in the design (the supplier's for a table size)."""
    t, r = s.t, s.r
    xl, yf, wt = s.b - t, (s.h - t) / 2, s.hw / 2
    x1, x2 = r + t / 2, r + t / 2 + s.w                       # ends of the flange flats (from the web centre-line)
    ytop, na = s.h / 2, 0.0
    lip_top = wt                                              # corner end of the lip flat (same level as the web flat)
    out = {}
    for _ in range(60):
        st = lambda y: f * (y - na) / (ytop - na)             # noqa: E731   compression positive
        ds0 = lip_gradient(s.d, t, st(lip_top), st(lip_top - s.d), E)
        fl = flange_with_lip(s, f, E, ds0)
        b1, b2 = web_gradient(s.hw, t, st(wt), st(-wt), E, s.h, s.b)
        flats = [(xl, -wt, xl, -wt + s.d), (x1, -yf, x2, -yf)]                         # tension lip and flange, full
        flats += [(x2 - fl["b1"], yf, x2, yf), (x1, yf, x1 + fl["b2"], yf)]
        flats += [(xl, lip_top, xl, lip_top - fl["ds"])]
        comp = wt - max(na, -wt)                                                       # compression part of the web
        if b1 + b2 >= comp - 1e-12:
            flats.append((0.0, -wt, 0.0, wt))
            web_full = True
        else:
            flats += [(0.0, wt - b1, 0.0, wt), (0.0, -wt, 0.0, na + b2)]
            web_full = False
        A, xc, yc, Ix, Iy = _assemble(s, flats)
        out = {"Ae": A, "na": yc, "I": Ix, "web_full": web_full, "flange": fl, "b1w": b1, "b2w": b2}
        if abs(yc - na) < 1e-9:
            break
        na = 0.5 * (na + yc) if _ > 30 else yc
    Se = out["I"] / (ytop - out["na"])
    out["Se"] = min(Se / (s.Ixm / (s.h / 2)), 1.0) * s.Sx
    out["Ie"] = min(out["I"] / s.Ixm, 1.0) * s.Ix
    out["full"] = out["Se"] >= s.Sx * (1 - 1e-6)
    return out


@lru_cache(maxsize=20000)
def effective_area(s: LipC, f: float, E: float) -> dict:
    """Effective area in uniform compression at the stress f."""
    t = s.t
    bw = rho(4.0, s.hw, t, f, E) * s.hw
    ds0 = rho(0.43, s.d, t, f, E) * s.d
    fl = flange_with_lip(s, f, E, ds0)
    lost = (s.hw - bw) + 2 * (s.w - fl["b"]) + 2 * (s.d - fl["ds"])
    return {"Ae": s.A * (1 - lost * t / s.Am), "web": bw, "flange": fl["b"], "lip": fl["ds"], "RI": fl["RI"]}


@lru_cache(maxsize=20000)
def effective_minor(s: LipC, f_c: float, Fy: float, E: float, lips_compressed: bool) -> dict:
    """Minor-axis bending: nominal moment with first yield (Fy) or the global stress f_c in the extreme compression fibre.

    Lips in compression: the lips are uniformly compressed unstiffened elements and the flange flats are taken as uniformly
    compressed at the lip-side stress (conservative: the stress really falls towards the web). Web in compression: the web is
    a uniformly compressed stiffened element, the flange flats have a stress gradient."""
    t, r = s.t, s.r
    xl, yf, wt = s.b - t, (s.h - t) / 2, s.hw / 2
    x1, x2 = r + t / 2, r + t / 2 + s.w
    xmin, xmax = -t / 2, s.b - t / 2
    na = s.xcm
    kap, I = 0.0, s.Iym
    for it in range(60):
        cc, ct = ((xmax - na), (na - xmin)) if lips_compressed else ((na - xmin), (xmax - na))
        kap = min(f_c / cc, Fy / ct)                                                    # stress per unit distance
        flats = []
        if lips_compressed:
            fl_ = kap * (xl - na)
            ds0 = rho(0.43, s.d, t, fl_, E) * s.d
            ff = max(kap * (x2 - na), 1e-6)
            e = flange_with_lip(s, ff, E, ds0)
            gap = (max(x1 + e["b2"], na), x2 - e["b1"])                                  # ineffective, compression side only
            for sg in (1, -1):
                flats.append((xl, sg * wt, xl, sg * (wt - e["ds"])))
                if gap[1] > gap[0]:
                    flats += [(x1, sg * yf, gap[0], sg * yf), (gap[1], sg * yf, x2, sg * yf)]
                else:
                    flats.append((x1, sg * yf, x2, sg * yf))
            flats.append((0.0, -wt, 0.0, wt))
        else:
            bw = rho(4.0, s.hw, t, kap * na, E) * s.hw
            flats += [(0.0, wt - bw / 2, 0.0, wt), (0.0, -wt, 0.0, -wt + bw / 2)]
            b1, b2 = web_gradient(s.w, t, kap * (na - x1), kap * (na - x2), E, s.b, s.h)
            comp = max(na - x1, 0.0)
            for sg in (1, -1):
                flats.append((xl, sg * wt, xl, sg * (wt - s.d)))
                if b1 + b2 >= comp - 1e-12:
                    flats.append((x1, sg * yf, x2, sg * yf))
                else:
                    flats += [(x1, sg * yf, x1 + b1, sg * yf), (na - b2, sg * yf, x2, sg * yf)]
        A, xc, yc, Ix, I = _assemble(s, flats)
        if abs(xc - na) < 1e-9:
            break
        na = 0.5 * (na + xc) if it > 30 else xc
    cc, ct = ((xmax - na), (na - xmin)) if lips_compressed else ((na - xmin), (xmax - na))
    kap = min(f_c / cc, Fy / ct)
    gross = s.Iym / max(xmax - s.xcm, s.xcm - xmin)                                       # S of the model, extreme fibre
    return {"Mn": kap * I * min(s.Iy / s.Iym, s.Sy_ / gross), "I/Ig": I / s.Iym, "na": na}


# ------------------------------------------------------------------------------------------------ elastic buckling
def flange_props(s: LipC) -> dict:
    """Compression flange + lip about its own centroid, sharp centre-line corners (App. 2, Table 2.3.1.3-1)."""
    b, d, t = s.b - s.t, s.c - s.t / 2, s.t
    q = b + d
    return {"b": b, "d": d, "Af": q * t, "Jf": q * t ** 3 / 3,
            "Ixf": t * (t ** 2 * b ** 2 + 4 * b * d ** 3 + t ** 2 * b * d + d ** 4) / (12 * q),
            "Iyf": t * (b ** 4 + 4 * d * b ** 3) / (12 * q), "Ixyf": t * b ** 2 * d ** 2 / (4 * q),
            "xof": b ** 2 / (2 * q), "yof": -d ** 2 / (2 * q), "hxf": -(b ** 2 + 2 * d * b) / (2 * q), "Cwf": 0.0}


def distortional_stress(s: LipC, E: float, G: float, bending: bool, Lm: float | None = None, k_phi: float = 0.0) -> dict:
    """Elastic distortional buckling stress Fcrd in closed form (App. 2, 2.3.3.3 bending / 2.3.1.3 compression), beta = 1.
    ``k_phi``: rotational restraint of the flange, kN*m/rad per m. ``Lm``: spacing of restraints of the flange."""
    q = flange_props(s)
    ho, t, D = s.h, s.t, E * s.t ** 3 / (12 * (1 - NU ** 2))
    e = q["xof"] - q["hxf"]
    warp = q["Ixf"] * e ** 2 + q["Cwf"] - q["Ixyf"] ** 2 / q["Iyf"] * e ** 2
    pi = math.pi
    if bending:
        Lcr = (4 * pi ** 4 * ho * (1 - NU ** 2) / t ** 3 * warp + pi ** 4 * ho ** 4 / 720) ** 0.25     # 2.3.3.3-6
    else:
        Lcr = (6 * pi ** 4 * ho * (1 - NU ** 2) / t ** 3 * warp) ** 0.25                               # 2.3.1.3-5
    L = min(Lcr, Lm) if Lm else Lcr
    a = pi / L
    k_fe = a ** 4 * E * warp + a ** 2 * G * q["Jf"]
    kg_f = a ** 2 * (q["Af"] * (e ** 2 * (q["Ixyf"] / q["Iyf"]) ** 2 - 2 * q["yof"] * e * q["Ixyf"] / q["Iyf"]
                                + q["hxf"] ** 2 + q["yof"] ** 2) + q["Ixf"] + q["Iyf"])
    if bending:
        k_we = D * (3 / ho + a ** 2 * 19 * ho / 60 + a ** 4 * ho ** 3 / 240)
        xi, m = 2.0, L / ho                                                # xi = (f1 - f2) / f1 = 2 for equal flanges
        kg_w = (ho * t * pi ** 2 / 13440 * ((45360 * (1 - xi) + 62160) * m ** 2 + 448 * pi ** 2
                                            + (53 + 3 * (1 - xi)) * pi ** 4 / m ** 2)
                / (pi ** 4 + 28 * pi ** 2 * m ** 2 + 420 * m ** 4))
    else:
        k_we = 2 * D / ho                                                  # = E t^3 / (6 ho (1 - nu^2))
        kg_w = a ** 2 * t * ho ** 3 / 60
    return {"Fcrd": (k_fe + k_we + k_phi) / (kg_f + kg_w), "Lcr": Lcr, "L": L}


def ltb_stress(s: LipC, E: float, G: float, Ly: float, Lt: float, Cb: float) -> float:
    """Fcre for bending about the axis of symmetry (F2.1.1-1)."""
    if Ly <= 1e-9 and Lt <= 1e-9:
        return math.inf
    s_ey = math.pi ** 2 * E / (max(Ly, 1e-6) / s.ry) ** 2
    s_t = (G * s.J + math.pi ** 2 * E * s.Cw / max(Lt, 1e-6) ** 2) / (s.A * s.ro ** 2)
    return Cb * s.ro * s.A / s.Sx * math.sqrt(s_ey * s_t)


def ltb_stress_minor(s: LipC, E: float, G: float, Lx: float, Lt: float, lips_compressed: bool) -> float:
    """Fcre for bending about the axis perpendicular to the axis of symmetry (F2.1.2), C_TF = 1."""
    if Lt <= 1e-9:
        return math.inf
    s_ex = math.pi ** 2 * E / (max(Lx, 1e-6) / s.rx) ** 2
    s_t = (G * s.J + math.pi ** 2 * E * s.Cw / Lt ** 2) / (s.A * s.ro ** 2)
    Cs = -1.0 if lips_compressed else 1.0                 # +1: compression on the shear centre side (the web)
    cf = (s.b - s.t / 2 - s.xcm) if lips_compressed else (s.xcm + s.t / 2)
    return Cs * s.A * s_ex / (s.Iy / cf) * (s.j + Cs * math.sqrt(s.j ** 2 + s.ro ** 2 * s_t / s_ex))


def global_bending_stress(Fcre: float, Fy: float) -> float:
    """Fn (F2.1-3 to F2.1-5)."""
    if Fcre >= 2.78 * Fy:
        return Fy
    if Fcre > 0.56 * Fy:
        return 10 / 9 * Fy * (1 - 10 * Fy / (36 * Fcre))
    return Fcre


# ------------------------------------------------------------------------------------------------ strengths
def flexure_major(s: LipC, Fy, E, G, Lb: float, Cb: float = 1.0, Lt: float | None = None, R: float | None = None) -> dict:
    """Major-axis bending. ``Lb`` = unbraced length of the compression flange (0 = continuously braced). ``R``: reduction
    factor for the tension flange screwed to sheeting (I6.2.1), used instead of the buckling checks when given."""
    My = s.Sx * Fy
    eff_y = effective_major(s, Fy, E)
    if R is not None:
        Mn = R * eff_y["Se"] * Fy
        return {"phiMn": PHI_B * Mn, "Mn": Mn, "limit": f"tension flange on sheeting, R = {R:g}", "clause": "S100 I6.2.1",
                "My": My, "Se": eff_y["Se"], "Mnlo": eff_y["Se"] * Fy, "Lb": Lb, "Cb": Cb, "R": R, "Fn": Fy}
    Fcre = ltb_stress(s, E, G, Lb, Lb if Lt is None else Lt, Cb)
    Fn = global_bending_stress(Fcre, Fy)
    eff = eff_y if Fn >= Fy else effective_major(s, Fn, E)
    Mne, Mnl = s.Sx * Fn, eff["Se"] * Fn
    dist = distortional_stress(s, E, G, True)
    Mcrd = s.Sx * dist["Fcrd"]
    lam = math.sqrt(My / Mcrd)
    Mnd = My if lam <= 0.673 else (1 - 0.22 / lam) / lam * My                            # F4.1-1, F4.1-2
    Mn = min(Mnl, Mnd)
    if Mnd < Mnl:
        lim, cl = "distortional buckling", "S100 F4"
    elif Fn < Fy:
        lim, cl = "lateral-torsional buckling" + ("" if eff["full"] else " + local buckling"), "S100 F2/F3"
    else:
        lim, cl = ("yielding", "S100 F2") if eff["full"] else ("local buckling", "S100 F3")
    return {"phiMn": PHI_B * Mn, "Mn": Mn, "limit": lim, "clause": cl, "My": My, "Mne": Mne, "Mnl": Mnl, "Mnd": Mnd,
            "Fcre": Fcre if math.isfinite(Fcre) else None, "Fn": Fn, "Se": eff["Se"], "Fcrd": dist["Fcrd"], "Lcrd": dist["Lcr"],
            "Mnlo": eff_y["Se"] * Fy, "Lb": Lb, "Cb": Cb}


def flexure_minor(s: LipC, Fy, E, G, Lx: float, Lt: float) -> dict:
    """Minor-axis bending: the smaller strength of the two directions (lips or web in compression), because the direction is
    not tracked between the model's local axes and the way the purlin is laid."""
    res = []
    for lips in (True, False):
        Fcre = ltb_stress_minor(s, E, G, Lx, Lt, lips)
        Fn = global_bending_stress(Fcre, Fy)
        m = effective_minor(s, Fn, Fy, E, lips)
        lim = "lateral-torsional buckling" if Fn < Fy else ("yielding" if m["I/Ig"] > 1 - 1e-6 else "local buckling")
        res.append({"phiMn": PHI_B * m["Mn"], "Mn": m["Mn"], "clause": "S100 F2/F3", "Fn": Fn, "I/Ig": m["I/Ig"],
                    "limit": lim, "side": "lips" if lips else "web"})
    return min(res, key=lambda q: q["Mn"])


def shear(s: LipC, Fy, E, direction: str) -> dict:
    """G2.1. direction "z": web. "y": the two flanges (the standard gives the web only; the same equations are used on the
    flange flats, supported by the web and the lip)."""
    flat, n = (s.hw, 1) if direction == "z" else (s.w, 2)
    Aw = n * flat * s.t
    Vy = 0.6 * Fy * Aw
    Vcr = Aw * math.pi ** 2 * E * KV / (12 * (1 - NU ** 2) * (flat / s.t) ** 2)
    lam = math.sqrt(Vy / Vcr)
    Vn = Vy if lam <= 0.815 else (0.815 * math.sqrt(Vcr * Vy) if lam <= 1.227 else Vcr)
    return {"phiVn": PHI_V * Vn, "Vn": Vn, "Vy": Vy, "Vcr": Vcr, "lambda_v": lam, "clause": "S100 G2.1"}


def compression(s: LipC, Fy, E, G, KLx: float, KLy: float, KLt: float) -> dict:
    s_ex = math.pi ** 2 * E / (max(KLx, 1e-6) / s.rx) ** 2
    s_ey = math.pi ** 2 * E / (max(KLy, 1e-6) / s.ry) ** 2
    s_t = (G * s.J + math.pi ** 2 * E * s.Cw / max(KLt, 1e-6) ** 2) / (s.A * s.ro ** 2)
    beta = 1 - (s.x0 / s.ro) ** 2
    s_ft = ((s_ex + s_t) - math.sqrt((s_ex + s_t) ** 2 - 4 * beta * s_ex * s_t)) / (2 * beta)       # E2.2-1
    Fcre, mode = min((s_ey, "flexural, minor axis"), (s_ft, "flexural-torsional"), (s_ex, "flexural, major axis"))
    lam = math.sqrt(Fy / Fcre)
    Fn = 0.658 ** (lam ** 2) * Fy if lam <= 1.5 else 0.877 / lam ** 2 * Fy                          # E2-2, E2-3
    eff = effective_area(s, Fn, E)
    Pnl = eff["Ae"] * Fn
    Py = s.A * Fy
    dist = distortional_stress(s, E, G, False)
    Pcrd = s.A * dist["Fcrd"]
    ld = math.sqrt(Py / Pcrd)
    Pnd = Py if ld <= 0.561 else (1 - 0.25 * (Pcrd / Py) ** 0.6) * (Pcrd / Py) ** 0.6 * Py          # E4.1-1, E4.1-2
    Pn = min(Pnl, Pnd)
    if Pnd < Pnl:
        mode = "distortional buckling"
    return {"phiPn": PHI_C * Pn, "Pn": Pn, "Fcre": Fcre, "Fn": Fn, "Ae": eff["Ae"], "Pnl": Pnl, "Pnd": Pnd, "Fcrd": dist["Fcrd"],
            "mode": mode, "clause": "S100 E4" if Pnd < Pnl else "S100 E2/E3", "KL_r": max(KLx / s.rx, KLy / s.ry)}


# ------------------------------------------------------------------------------------------------ member check
NOTE_ALL = [
    "Cold-formed lip channel: AISI S100-16 LRFD, effective width method (local, distortional and global buckling). "
    "The Thai EIT steel standard has no cold-formed chapter, so the same equations are used for it.",
    "Lip channel: inside bend radius taken as R = t (this reproduces the supplier's table areas). Distortional buckling "
    "without rotational restraint from the sheeting (k_phi = 0, conservative).",
    "Lip channel: not checked: web crippling at supports (S100 G5), twisting from loads that miss the shear centre "
    "(S100 H4; sheeting and sag rods normally hold it), bolt holes and screws.",
]


def check(s: LipC, Fy: float, E: float, G: float, p, forces, chk, gradient) -> dict:
    """All checks of one member. ``p``: steel_design.Params, ``forces``: [(combination, Forces)], ``chk`` and ``gradient``:
    steel_design's check record builder and Cb function (passed in to avoid a circular import)."""
    if Fy > 552e3:
        raise _not_covered("cold-formed lip channel: Fy above 552 MPa (80 ksi) is outside the effective width limits used here")
    checks: dict[str, dict] = {}

    def keep(c, combo, x):
        c["combo"], c["x"] = combo, float(x)
        if c["id"] not in checks or c["ratio"] > checks[c["id"]]["ratio"]:
            checks[c["id"]] = c

    phiTn = PHI_T * Fy * s.A
    comp = compression(s, Fy, E, G, p.Ky * p.L, p.Kz * p.L, p.Kt * p.L)
    Lb = p.Llt
    fz = flexure_minor(s, Fy, E, G, p.Ky * p.L, Lb)
    vz, vy = shear(s, Fy, E, "z"), shear(s, Fy, E, "y")
    phiMnlo = PHI_B * effective_major(s, Fy, E)["Se"] * Fy
    fy0 = None
    for combo, f in forces:
        Cb = p.Cb if p.Cb is not None else (gradient(f, "My", p.L) if p.own_diagram and not p.free_end else 1.0)
        fy_ = flexure_major(s, Fy, E, G, Lb, Cb)
        fy0 = fy0 or fy_
        k = int(np.argmax(f.N))
        if f.N[k] > 0:
            keep(chk("tension", "Tension (gross yielding)", "S100 D2", f.N[k], phiTn, "force"), combo, f.x[k])
        k = int(np.argmin(f.N))
        if f.N[k] < 0:
            keep(chk("compression", f"Compression, {comp['mode']}", comp["clause"], -f.N[k], comp["phiPn"], "force",
                     {"Fcr": comp["Fn"], "Fe": comp["Fcre"], "Ae/A": comp["Ae"] / s.A, "KL/r": comp["KL_r"], "Fcrd": comp["Fcrd"],
                      "Pnl": comp["Pnl"], "Pnd": comp["Pnd"]}), combo, f.x[k])
        k = int(np.argmax(np.abs(f.My)))
        keep(chk("flexure_y", f"Major-axis bending ({fy_['limit']})", fy_["clause"], f.My[k], fy_["phiMn"], "moment",
                 {kk: fy_[kk] for kk in ("Fcre", "Fn", "Se", "Mne", "Mnl", "Mnd", "Fcrd", "Lb", "Cb") if fy_.get(kk) is not None}),
             combo, f.x[k])
        k = int(np.argmax(np.abs(f.Mz)))
        keep(chk("flexure_z", f"Minor-axis bending ({fz['limit']})", fz["clause"], f.Mz[k], fz["phiMn"], "moment",
                 {"Fn": fz["Fn"], "I/Ig": fz["I/Ig"], "compressed side": fz["side"]}), combo, f.x[k])
        k = int(np.argmax(np.abs(f.Vz)))
        keep(chk("shear_z", "Shear Vz", vz["clause"], f.Vz[k], vz["phiVn"], "force", {"lambda_v": vz["lambda_v"]}), combo, f.x[k])
        k = int(np.argmax(np.abs(f.Vy)))
        keep(chk("shear_y", "Shear Vy (flanges)", vy["clause"], f.Vy[k], vy["phiVn"], "force", {"lambda_v": vy["lambda_v"]}), combo, f.x[k])
        bv = np.sqrt((f.My / phiMnlo) ** 2 + (f.Vz / vz["phiVn"]) ** 2)                               # H2-1
        k = int(np.argmax(bv))
        keep(chk("bending_shear", "Bending + shear of the web", "S100 H2", bv[k], 1.0, "ratio",
                 {"M/phiMnlo": float(abs(f.My[k]) / phiMnlo), "V/phiVn": float(abs(f.Vz[k]) / vz["phiVn"])}, ratio=float(bv[k])), combo, f.x[k])
        m = np.abs(f.My) / fy_["phiMn"] + np.abs(f.Mz) / fz["phiMn"]
        mt = np.abs(f.My) / (PHI_B * s.Sx * Fy) + np.abs(f.Mz) / (PHI_B * s.Sy_ * Fy)
        inter = np.where(f.N < 0, -f.N / comp["phiPn"] + m,                                           # H1.2-1
                         np.maximum(m - f.N / phiTn, mt + f.N / phiTn))                               # H1.1-2, H1.1-1
        k = int(np.argmax(inter))
        pr = -f.N[k] / comp["phiPn"] if f.N[k] < 0 else f.N[k] / phiTn
        keep(chk("interaction", "Axial + bending interaction", "S100 H1.2" if f.N[k] < 0 else "S100 H1.1", inter[k], 1.0, "ratio",
                 {"Pr/Pc": float(pr), "Mry/Mcy": float(abs(f.My[k]) / fy_["phiMn"]), "Mrz/Mcz": float(abs(f.Mz[k]) / fz["phiMn"])},
                 ratio=float(inter[k])), combo, f.x[k])
    notes = list(p.notes) + NOTE_ALL
    if comp["KL_r"] > 200 and "compression" in checks:
        notes.append(f"KL/r = {comp['KL_r']:.0f} > 200 (recommended upper limit for compression members).")
    return {"checks": list(checks.values()), "notes": notes,
            "props": {"phiPn": comp["phiPn"], "phiTn": phiTn, "phiMny": fy0["phiMn"], "phiMnz": fz["phiMn"], "KL_r": comp["KL_r"],
                      "buckling_mode": comp["mode"]}}


__all__ = ["LipC", "lipc", "check", "compression", "distortional_stress", "effective_area", "effective_major", "effective_minor",
           "flange_props", "flexure_major", "flexure_minor", "global_bending_stress", "ltb_stress", "shear", "rho"]
