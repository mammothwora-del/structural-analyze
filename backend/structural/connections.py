"""Connection checks: column base plates with cast-in hooked anchor rods (J-bolts) and truss-to-column joints.

The sizes are the user's INPUT (model["connections"]); this module only CHECKS them against the analysis results of
every ultimate combination. Nothing here picks or designs a size.

Base plate (each support with a steel column):
  * AISC Design Guide 1 (2nd ed.), LRFD: concrete bearing (AISC 360-16 J8), plate bending on the compression and
    tension sides. Moments about both axes: a balanced stress state that carries both at once (see _plate_state).
  * ACI 318-19 chapter 17 for the anchors: steel tension and shear (17.6.1, 17.7.1, grout pad factor 0.8),
    pullout of a hooked bolt (17.6.3.2.1 Np = 0.9 fc' eh da), concrete breakout in tension (17.6.2) and shear
    (17.7.2), pryout (17.7.3), tension-shear interaction (17.8).
  * Fillet weld column-to-plate all round (AISC 360-16 J2.4, elastic weld-line method) with the base metal
    (J4.2) and the minimum / maximum fillet sizes (Table J2.4, J2.2b).

Truss-to-column joints (each node where a column meets truss chords):
  * "side": the column continues through the joint (or the chord ends on it): the chord is welded all round to the
    column face. AISC 360-16 K3 (Table K3.2, T-connection, branch axial force) with the chord as branch and the column
    as main member, plus the fillet weld around the chord (K5 effective length).
  * "cap": the column stops under a chord: the column is welded to a cap plate and the chord sits on it. AISC K3 with the
    column as branch and the chord as main member, plus the fillet weld column-to-cap plate.

Units: input lengths m, stresses MPa, forces from the analysis kN and kN*m. The checks are written in N and mm.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .sections import MATERIALS

FU = {"SS400": 400.0, "SM400": 400.0, "SM490": 490.0, "SS490": 490.0, "SS540": 540.0, "S235": 360.0, "S275": 430.0,
      "S355": 510.0, "A36": 400.0, "A992": 450.0, "A500B": 400.0, "STKR400": 400.0, "STKR490": 490.0}
PITCH = {12: 1.75, 16: 2.0, 20: 2.5, 22: 2.5, 24: 3.0, 27: 3.0, 30: 3.5, 33: 3.5, 36: 4.0, 42: 4.5}  # ISO coarse, mm

DEFAULTS = {
    "base_plate": {
        "Bx": 0.30, "By": 0.30, "t": 0.020, "fy": 245.0, "fu": 400.0,          # plate (SS400)
        "bolt_d": 0.020, "nx": 2, "ny": 2, "gx": 0.22, "gy": 0.22,            # J-bolts: rows of nx along X, ny along Y
        "bolt_fy": 245.0, "bolt_fu": 400.0, "hef": 0.40, "eh": 0.08,          # rod grade, embedment, hook length
        "grout": 0.025, "fc": 23.5,                                            # grout pad, concrete fc' (MPa)
        "pedestal": None,                                                      # {"bx", "by", "h"} m, else the footing
        "weld": 0.006, "FEXX": 480.0,
    },
    "truss_column": {"weld": 0.005, "FEXX": 480.0, "cap_t": 0.012, "corner_r": None},
}
LABELS = {
    "Bx": "plate width along X", "By": "plate width along Y", "t": "plate thickness", "bolt_d": "J-bolt diameter",
    "gx": "bolt spacing along X", "gy": "bolt spacing along Y", "hef": "J-bolt embedment", "eh": "hook length",
    "weld": "fillet weld size", "cap_t": "cap plate thickness",
}


def connection_inputs(model: dict) -> dict:
    """User input merged over the defaults, validated."""
    c = model.get("connections") or {}
    out = copy.deepcopy(DEFAULTS)
    for k in out:
        for kk, v in (c.get(k) or {}).items():
            if kk in out[k]:
                out[k][kk] = v
    bp, tc = out["base_plate"], out["truss_column"]
    for k in ("Bx", "By", "t", "bolt_d", "gx", "gy", "hef", "eh", "fy", "fu", "bolt_fy", "bolt_fu", "fc", "weld", "FEXX"):
        bp[k] = float(bp[k])
        if not bp[k] > 0:
            raise ValueError(f"base plate: {LABELS.get(k, k)} must be > 0")
    bp["grout"] = float(bp["grout"] or 0)
    bp["nx"], bp["ny"] = int(bp["nx"]), int(bp["ny"])
    if bp["nx"] < 2 or bp["ny"] < 2:
        raise ValueError("base plate: at least 2 bolts along each side (4 in all)")
    if bp["gx"] >= bp["Bx"] or bp["gy"] >= bp["By"]:
        raise ValueError("base plate: the bolts must lie inside the plate (spacing < plate width)")
    for k in ("weld", "FEXX", "cap_t"):
        tc[k] = float(tc[k])
        if not tc[k] > 0:
            raise ValueError(f"truss-to-column joint: {LABELS.get(k, k)} must be > 0")
    return out


# ---------------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------------
def _chk(name, clause, demand, capacity, unit, combo, kind="CALCULATED", note=""):
    ratio = (demand / capacity) if capacity > 0 else (math.inf if demand > 0 else 0.0)
    return {"name": name, "clause": clause, "demand": demand, "capacity": capacity, "unit": unit, "ratio": ratio,
            "combo": combo, "kind": kind, "note": note}


def _worst(checks: list[dict]) -> list[dict]:
    """Keep the governing combination of every check (by name)."""
    best = {}
    for c in checks:
        if c["name"] not in best or c["ratio"] > best[c["name"]]["ratio"]:
            best[c["name"]] = c
    return sorted(best.values(), key=lambda c: -c["ratio"])


def _status(checks, flags):
    if any(f["level"] == "error" for f in flags):
        return "not_covered", None
    util = max((c["ratio"] for c in checks), default=0.0)
    return ("ok" if util <= 1.0 + 1e-9 else "fail"), util


def _fu(sec: dict, mat: dict) -> float:
    if mat.get("fu"):
        return float(mat["fu"])
    return FU.get(sec.get("material", ""), round(float(mat.get("fy", 245)) / 0.62))


def _ase(d_mm: float) -> float:
    """Effective tensile stress area of a threaded rod (ACI 318-19 R17.6.1.2), mm2."""
    p = PITCH.get(int(round(d_mm)), 0.125 * d_mm)
    return math.pi / 4 * (d_mm - 0.9382 * p) ** 2


def min_fillet(t_thin_mm: float) -> float:
    """AISC 360-16 Table J2.4: minimum fillet size by the thinner part joined (mm)."""
    return 3.0 if t_thin_mm <= 6 else 5.0 if t_thin_mm <= 13 else 6.0 if t_thin_mm <= 19 else 8.0


def max_fillet(t_edge_mm: float) -> float:
    """AISC 360-16 J2.2b: along an edge, t for t < 6 mm, else t - 2 mm."""
    return t_edge_mm if t_edge_mm < 6 else t_edge_mm - 2.0


def _box_dims(sec: dict):
    """(b along local y, h along local z, t) in mm for box sections, None otherwise."""
    if sec.get("shape") != "box":
        return None
    return float(sec["b"]) * 1000, float(sec["h"]) * 1000, float(sec["t"]) * 1000


def _box_dims_xy(sec: dict, R):
    """(dimension along global X, along global Y, t) in mm of a box column with the local axes R (rows x, y, z), or None
    when it is not a box, not vertical, or turned to another angle than 0 / 90 deg. For an unrolled column local z = X,
    so the depth h lies along X and the width b along Y."""
    d = _box_dims(sec)
    if d is None or abs(R[0][2]) < 0.999:
        return None
    if abs(R[2][0]) > 0.999:
        return d[1], d[0], d[2]
    if abs(R[2][1]) > 0.999:
        return d
    return None


def _weld_rect(P, Vx, Vy, Mx, My, bx, by):
    """Max resultant force per unit length (N/mm) in an all-round fillet weld on a bx x by rectangle (elastic method).
    P normal to the weld plane (N), V in-plane (N), M about the in-plane axes (N*mm); Mx bends about X (varies along Y)."""
    L = 2 * (bx + by)
    Sx = bx * by + by ** 2 / 3          # weld-line section modulus about X (mm2)
    Sy = bx * by + bx ** 2 / 3
    fn = abs(P) / L + abs(Mx) / Sx + abs(My) / Sy
    fv = math.hypot(Vx, Vy) / L
    return math.hypot(fn, fv)


def design_combinations(model):
    from .steel_design import design_combinations as dc
    return dc(model)


def _combine(vecs: dict, factors: dict):
    out = None
    for c, f in factors.items():
        v = vecs.get(c)
        if v is None:
            continue
        v = f * np.asarray(v, dtype=float)
        out = v if out is None else out + v
    return out


# ---------------------------------------------------------------------------------------------------------------
# base plate
# ---------------------------------------------------------------------------------------------------------------
def _dg1_axis(Pu, Mu, N, B, l_comp, f, x_t, fp_max, Fy):
    """AISC DG1 uniaxial base plate with moment, LRFD (N, mm). Pu > 0 compression. N = plate length in the bending
    direction, B = width, l_comp = compression cantilever, f = plate centre to the tension bolt row, x_t = bolt row to the
    column wall centre. Returns the tension of the bolt row, the bearing ratio and the plate thickness required.
    Net uplift with Mu > |Pu| f: one edge still bears on the concrete, same equilibrium as the large-moment case."""
    Mu = abs(Mu)
    qmax = fp_max * B
    out = {"T_row": 0.0, "fp": 0.0, "bear": 0.0, "tp_c": 0.0, "tp_t": 0.0, "Y": None, "case": ""}
    if Pu <= 0 and Mu <= -Pu * f:                         # uplift: rods take the net tension and the moment
        out["T_row"] = -Pu / 2 + Mu / (2 * f)
        out["case"] = "uplift"
        out["tp_t"] = 2.11 * math.sqrt(max(out["T_row"], 0) * max(x_t, 0) / (B * Fy))
        return out
    if Pu > 0 and Mu / Pu <= N / 2 - Pu / (2 * qmax):
        Y = N - 2 * Mu / Pu
        fp = Pu / (Y * B)
        out.update(case="small moment", Y=Y, fp=fp, bear=fp / fp_max)
    else:
        a = f + N / 2
        need = 2 * (Mu + Pu * f) / qmax                   # DG1 eq. 3.4.4: (f + N/2)^2 >= 2 Pu (e + f) / q_max
        Y = a - math.sqrt(max(a ** 2 - need, 0.0))
        out.update(case="large moment" if Pu > 0 else "uplift with bearing on one edge", Y=Y, fp=fp_max, bear=need / a ** 2,
                   T_row=max(qmax * Y - Pu, 0.0))
        if Pu > qmax * a:                                 # the block would pass the rods: they cannot be in tension
            out.update(case="bearing exceeded", Y=N, T_row=0.0,
                       bear=max(need / a ** 2, Pu / (qmax * N), Pu / (qmax * max(N - 2 * Mu / Pu, 0.05 * N))))
    fp = out["fp"]
    l = l_comp
    if Y >= l:
        out["tp_c"] = 1.5 * l * math.sqrt(fp / Fy)
    else:
        out["tp_c"] = 2.11 * math.sqrt(fp * Y * (l - Y / 2) / Fy)
    if out["T_row"] > 0:
        out["tp_t"] = 2.11 * math.sqrt(out["T_row"] * max(x_t, 0) / (B * Fy))
    return out


def _plate_state(Pu, Mx, My, Bx, By, gx, gy, nx, ny, l_comp, xt, yt, fp_max, Fy):
    """Base plate under Pu (> 0 compression) with moments about X (Mx) and Y (My): bearing ratio, rod tension and plate
    thickness (N, mm).

    Net uplift with every rod in tension: the rods alone, elastic (U). Otherwise, one moment: AISC DG1 uniaxial method. Two
    moments: DG1 has no biaxial method, and adding two uniaxial solutions would use Pu twice. Any stress state that balances
    Pu, Mx and My with bearing <= fp_max is a safe one (lower bound); the one with the smallest corner rod tension is taken from
      A. a uniform block centred under the resultant, no rod in tension;
      B. rods on one side only: the other moment is carried by shifting the block (width reduced by 2e);
      C. a block at fp_max in one corner and rods in both opposite rows (three equations, the block length along X is the
         free variable);
      D. only when none of these fits: any distribution of bearing stress on a 20 x 20 grid (linear programme), which also
         gives the bearing ratio of a plate that is too small.
    Returns bear, T_corner (per rod), T_rowY (row at x = gx/2), T_rowX (row at y = gy/2), tp, case, rods_only."""
    def pack(bear, TY, TX, tp_c, case):
        T = TY / ny + TX / nx
        tp_t = 2.11 * math.sqrt(max(T * ny * max(xt, 0) / (By * Fy), T * nx * max(yt, 0) / (Bx * Fy)))
        return {"bear": bear, "T_corner": T, "T_rowY": TY, "T_rowX": TX, "tp": max(tp_c, tp_t), "case": case, "rods_only": False}

    def tp_comp(fp, Y):
        return 1.5 * l_comp * math.sqrt(fp / Fy) if Y >= l_comp else 2.11 * math.sqrt(fp * Y * (l_comp - Y / 2) / Fy)
    Mx, My = abs(Mx), abs(My)
    n = 2 * nx + 2 * ny - 4
    if Pu <= 0 and My / (gx * ny) + Mx / (gy * nx) <= -Pu / n * (1 + 1e-9):
        T = -Pu / n + My / (gx * ny) + Mx / (gy * nx)
        tp_t = 2.11 * math.sqrt(max(T * ny * max(xt, 0) / (By * Fy), T * nx * max(yt, 0) / (Bx * Fy)))
        return {"bear": 0.0, "T_corner": T, "T_rowY": -Pu * ny / n + My / gx, "T_rowX": -Pu * nx / n + Mx / gy, "tp": tp_t,
                "case": "uplift, all rods in tension", "rods_only": True}
    if My <= 1e-4 * Bx * max(abs(Pu), Mx / By) or Mx <= 1e-4 * By * max(abs(Pu), My / Bx):
        ux = _dg1_axis(Pu, My, Bx, By, l_comp, gx / 2, xt, fp_max, Fy)
        uy = _dg1_axis(Pu, Mx, By, Bx, l_comp, gy / 2, yt, fp_max, Fy)
        if Pu <= 0:                                       # one axis carries the net uplift, the other moment is nil
            u, ax = (ux, "X") if My / gx >= Mx / gy else (uy, "Y")
            return pack(u["bear"], u["T_row"] if ax == "X" else 0.0, u["T_row"] if ax == "Y" else 0.0, u["tp_c"], f"{ax}: {u['case']}")
        return pack(max(ux["bear"], uy["bear"]), ux["T_row"], uy["T_row"], max(ux["tp_c"], uy["tp_c"]), f"X: {ux['case']}, Y: {uy['case']}")
    out = []
    if Pu > 0:
        wx, wy = Bx - 2 * My / Pu, By - 2 * Mx / Pu
        if wx > 0 and wy > 0 and Pu <= fp_max * wx * wy:
            fp = Pu / (wx * wy)
            return pack(fp / fp_max, 0.0, 0.0, max(tp_comp(fp, wx), tp_comp(fp, wy)), "biaxial: block under the resultant, no rod tension")
        if wy > 0:
            r = _dg1_axis(Pu, My, Bx, wy, l_comp, gx / 2, xt, fp_max, Fy)
            out.append(pack(r["bear"], r["T_row"], 0.0, max(tp_comp(r["fp"], r["Y"]), tp_comp(r["fp"], wy)), "biaxial: rods along X"))
        if wx > 0:
            r = _dg1_axis(Pu, Mx, By, wx, l_comp, gy / 2, yt, fp_max, Fy)
            out.append(pack(r["bear"], 0.0, r["T_row"], max(tp_comp(r["fp"], r["Y"]), tp_comp(r["fp"], wx)), "biaxial: rods along Y"))
    # C: fp Yx Yy = P + T1 + T2;  T1 fx = My - C (Bx - Yx) / 2;  T2 fy = Mx - C (By - Yy) / 2
    fx, fy = gx / 2, gy / 2
    Yx = np.linspace(0.01, 1.0, 100) * Bx
    k = fp_max * Yx
    qa, qb, qc = k / (2 * fy), -k * (1 + (Bx - Yx) / (2 * fx) + By / (2 * fy)), Pu + My / fx + Mx / fy
    if qc > 0:
        disc = qb ** 2 - 4 * qa * qc
        ok = disc >= 0
        Yy = np.where(ok, (-qb - np.sqrt(np.maximum(disc, 0.0))) / (2 * qa), np.inf)
        ok &= Yy <= By
        Yf = np.where(ok, Yy, 0.0)
        C = k * Yf
        T1, T2 = (My - C * (Bx - Yx) / 2) / fx, (Mx - C * (By - Yf) / 2) / fy
        ok &= (T1 >= 0) & (T2 >= 0)
        if ok.any():
            i = int(np.argmin(np.where(ok, T1 / ny + T2 / nx, np.inf)))
            need = float((4 * qa * qc / qb ** 2)[i])
            out.append(pack(need, float(T1[i]), float(T2[i]), max(tp_comp(fp_max, float(Yx[i])), tp_comp(fp_max, float(Yy[i]))),
                            "biaxial: corner block, rods in both directions"))
    fit = [o for o in out if o["bear"] <= 1.0]
    if fit:
        return min(fit, key=lambda o: o["T_corner"])
    bear, G = _plate_grid(Pu, My, Mx, Bx, By, gx, gy, fp_max)
    Y = min(Bx, By)                                       # block shape not defined: full cantilever at the peak stress
    r = pack(bear, float(G[0] + G[1]), float(G[0] + G[2]), tp_comp(fp_max, Y) if bear > 1e-6 else 0.0,
             "biaxial: stress distribution on a grid")
    r["T_corner"] = max(r["T_corner"], float(G.max()) / max(min(nx, ny) / 2, 1.0))
    return r


def _plate_grid(P, MY, MX, Bx, By, gx, gy, fp_max, n=20):
    """Smallest peak bearing stress / fp_max that can balance P (> 0 compression), MY and MX (both >= 0), with the rods as four
    corner groups, then (when that ratio is <= 1) the smallest largest rod group at fp_max. Returns (ratio, group tensions
    at (-x, -y), (-x, +y), (+x, -y), (+x, +y), the compression corner being (+x, +y))."""
    from scipy.optimize import linprog
    xs, ys = ((np.arange(n) + 0.5) / n - 0.5) * Bx, ((np.arange(n) + 0.5) / n - 0.5) * By
    X, Y = (v.ravel() for v in np.meshgrid(xs, ys))
    m = n * n
    S = max(abs(P), MY / Bx, MX / By)                                                  # force scale
    rx, ry = np.array([-1, -1, 1, 1]) * gx / 2, np.array([-1, 1, -1, 1]) * gy / 2
    c0 = fp_max * Bx * By / m / S
    A = np.zeros((3, m + 5))
    for i, (cx, tx) in enumerate(((np.ones(m), np.ones(4)), (X / Bx, rx / Bx), (Y / By, ry / By))):
        A[i, :m], A[i, m:m + 4] = c0 * cx, -tx
    b = [P / S, MY / S / Bx, MX / S / By]
    cap = np.hstack([np.eye(m), np.zeros((m, 4)), -np.ones((m, 1))])                   # stress <= z
    cost = np.zeros(m + 5)
    cost[-1] = 1.0
    r = linprog(cost, A_ub=cap, b_ub=np.zeros(m), A_eq=A, b_eq=b, bounds=(0, None), method="highs")
    if r.status != 0:
        return math.inf, np.zeros(4)
    if r.x[-1] > 1.0:
        return float(r.x[-1]), r.x[m:m + 4] * S
    top = np.hstack([np.zeros((4, m)), np.eye(4), -np.ones((4, 1))])                    # rod group <= t
    q = linprog(cost, A_ub=top, b_ub=np.zeros(4), A_eq=A, b_eq=b, bounds=[(0, 1)] * m + [(0, None)] * 5, method="highs")
    return float(r.x[-1]), (q.x if q.status == 0 else r.x)[m:m + 4] * S


def _breakout_area(hef, s1, s2, c1a, c1b, c2a, c2b, n1=2, n2=2):
    """Projected tension breakout area ANc (ACI 17.6.2.1) of a rectangular bolt group: overall sizes s1, s2 with n1, n2 rods,
    edge distances on both sides of each direction (mm), each limited to 1.5 hef; gaps between rods count up to 3 hef."""
    h = 1.5 * hef
    g1, g2 = min(s1, (n1 - 1) * 2 * h), min(s2, (n2 - 1) * 2 * h)
    return (min(c1a, h) + g1 + min(c1b, h)) * (min(c2a, h) + g2 + min(c2b, h))


def check_base_plate(sup: dict, col_sec: dict, col_mat: dict, R_by_combo: list, bp: dict, axes=None) -> dict:
    """All base plate checks of one support. R_by_combo: [(combo, [Rx, Ry, Rz, Mx, My, Mz])] in kN, kN*m. ``axes``: local
    axes of the column (rows x, y, z), default an unrolled vertical column (depth h along X)."""
    flags, checks = [], []
    dims = _box_dims_xy(col_sec, axes if axes is not None else ((0, 0, 1), (0, -1, 0), (1, 0, 0)))
    if dims is None:
        flags.append({"level": "error", "text": "inclined column, or a box turned to another angle than 0 / 90 degrees: not covered"
                      if _box_dims(col_sec) else f"column section '{col_sec.get('name', col_sec.get('shape'))}' is not a box "
                      "(SHS/RHS): base plate checks here are written for hollow sections only"})
        return {"checks": [], "flags": flags}
    cb, ch, ct = dims
    if abs(cb - ch) > 1e-6:
        flags.append({"level": "info", "text": f"rectangular column: {cb:.0f} mm along global X, {ch:.0f} mm along Y"})
    Bx, By, tp = bp["Bx"] * 1000, bp["By"] * 1000, bp["t"] * 1000
    gx, gy, d = bp["gx"] * 1000, bp["gy"] * 1000, bp["bolt_d"] * 1000
    nx, ny = bp["nx"], bp["ny"]
    n = 2 * nx + 2 * ny - 4
    Fy, fc = bp["fy"], bp["fc"]
    hef, eh = bp["hef"] * 1000, bp["eh"] * 1000
    w, FEXX = bp["weld"] * 1000, bp["FEXX"]
    fya, futa = bp["bolt_fy"], min(bp["bolt_fu"], 1.9 * bp["bolt_fy"], 860.0)
    if Bx < cb + 2 * w or By < ch + 2 * w:
        flags.append({"level": "error", "text": "the plate is smaller than the column plus the weld"})
    if gx < cb + d or gy < ch + d:
        flags.append({"level": "warn", "text": "bolt spacing leaves less than d/2 between rod and column wall"})
    edge = min((Bx - gx) / 2, (By - gy) / 2)
    if edge < 1.5 * d:
        flags.append({"level": "warn", "text": f"bolt edge distance in the plate {edge:.0f} mm < 1.5 d (AISC Table J3.4 order)"})
    # concrete support: pedestal or footing
    ped = bp.get("pedestal") or None
    foot = sup.get("footing") or None
    if ped:
        cx, cy, depth = float(ped["bx"]) * 1000, float(ped["by"]) * 1000, float(ped.get("h") or 0) * 1000
        depth += float(foot["t"]) * 1000 if foot else 0
        conc = f"pedestal {cx:.0f} x {cy:.0f} mm (INPUT)"
    elif foot:
        cx, cy, depth = float(foot["B"]) * 1000, float(foot["L"]) * 1000, float(foot["t"]) * 1000
        conc = f"footing {cx:.0f} x {cy:.0f} x {depth:.0f} mm (model input)"
    else:
        cx = cy = depth = None
        conc = "no footing or pedestal size: A2 = A1 and no edge reduction (ASSUMED)"
        flags.append({"level": "warn", "text": "no footing or pedestal size: concrete edge effects not checked"})
    if cx:
        # A2: the part of the support geometrically similar to and concentric with the plate (J8)
        ratio_a = min(cx / Bx, cy / By, 2.0) if cx >= Bx and cy >= By else 1.0
        if cx < Bx or cy < By:
            flags.append({"level": "error", "text": "the plate is larger than the concrete below it"})
    else:
        ratio_a = 1.0
    fp_max = 0.65 * 0.85 * fc * ratio_a                   # J8, phi_c = 0.65
    if cx and hef > depth - 75:
        flags.append({"level": "error", "text": f"embedment {hef:.0f} mm does not fit in {depth:.0f} mm of concrete less 75 mm cover"})
    if eh < 3 * d:
        flags.append({"level": "error", "text": f"hook length eh = {eh:.0f} mm < 3 da (ACI 17.6.3.2.1): pullout strength not defined"})
    eh_eff = min(eh, 4.5 * d)
    # cantilevers (DG1 for HSS: m = (N - 0.95 d)/2, n = (B - 0.95 b)/2); compression side uses the larger (conservative)
    mx, my = (Bx - 0.95 * cb) / 2, (By - 0.95 * ch) / 2   # m along X, n along Y
    l_comp = max(mx, my)
    # anchors
    Ase = _ase(d)
    phi_Nsa = 0.75 * Ase * futa
    grout = bp["grout"] > 0
    phi_Vsa = 0.65 * 0.6 * Ase * futa * (0.8 if grout else 1.0)
    phi_Np = 0.70 * 1.0 * 0.9 * fc * eh_eff * d             # psi_c,P = 1.0 (cracked concrete ASSUMED)
    lam = 1.0
    Nb = 10 * lam * math.sqrt(fc) * hef ** 1.5              # kc = 10 cast-in (SI)
    big = 1e9
    ex = (cx - gx) / 2 if cx else big                       # edge distance outer rod to concrete edge, along X
    ey = (cy - gy) / 2 if cy else big
    cmin = min(ex, ey)
    psi_ed = 1.0 if cmin >= 1.5 * hef else 0.7 + 0.3 * cmin / (1.5 * hef)
    ANco = 9 * hef ** 2
    ANc_all = _breakout_area(hef, gx, gy, ex, ex, ey, ey, nx, ny)
    phi_Ncbg_all = 0.70 * ANc_all / ANco * psi_ed * Nb
    # one tension row (moment about Y -> row along Y at +gx/2): breakout spreads 1.5 hef inwards at most to the other row
    ANc_rowY = _breakout_area(hef, 0, gy, ex, min(gx, 1.5 * hef), ey, ey, 2, ny)
    ANc_rowX = _breakout_area(hef, gx, 0, ex, ex, ey, min(gy, 1.5 * hef), nx, 2)
    phi_Ncb_rowY = 0.70 * ANc_rowY / ANco * psi_ed * Nb
    phi_Ncb_rowX = 0.70 * ANc_rowX / ANco * psi_ed * Nb
    phi_Ncb_1 = 0.70 * _breakout_area(hef, 0, 0, ex, min(gx, 1.5 * hef), ey, min(gy, 1.5 * hef)) / ANco * psi_ed * Nb   # corner rod
    # shear breakout towards the edge, all shear on the front row (conservative), per direction
    def vcb(ca1, ca2, s_perp, n_row, ha, parallel=False):
        if ca1 >= big / 2:
            return big
        gap = s_perp / (n_row - 1)
        if ca2 < 1.5 * ca1 and ha < 1.5 * ca1:                  # narrow and thin member, 17.7.2.1.2
            ca1 = min(ca1, max(ca2 / 1.5, ha / 1.5, gap / 3))
        s_perp = (n_row - 1) * min(gap, 3 * ca1)                # rods further apart than 3 ca1 break out one by one
        le = min(hef, 8 * d)
        Vb = min(0.6 * (le / d) ** 0.2 * math.sqrt(d) * lam * math.sqrt(fc) * ca1 ** 1.5, 3.7 * lam * math.sqrt(fc) * ca1 ** 1.5)
        AVc = (min(1.5 * ca1, ca2) * 2 + s_perp) * min(1.5 * ca1, ha)
        AVco = 4.5 * ca1 ** 2
        psi_edV = 1.0 if parallel or ca2 >= 1.5 * ca1 else 0.7 + 0.3 * ca2 / (1.5 * ca1)
        psi_h = max(1.0, math.sqrt(1.5 * ca1 / ha)) if ha < 1.5 * ca1 else 1.0
        return 0.70 * AVc / AVco * psi_edV * psi_h * Vb
    ha = depth if depth else big
    # shear along X: towards the X edge, or parallel to the Y edge (17.7.2.1(c): twice the value for that edge, psi_ed = 1)
    phi_Vcb_x = min(vcb(ex, ey, gy, ny, ha), 2 * vcb(ey, ex, gx, nx, ha, parallel=True))
    phi_Vcb_y = min(vcb(ey, ex, gx, nx, ha), 2 * vcb(ex, ey, gy, ny, ha, parallel=True))
    phi_Vcp = 0.70 * 2.0 * (ANc_all / ANco * psi_ed * Nb)  # kcp = 2 (hef >= 65 mm)
    # weld
    phi_rw = 0.75 * 0.6 * FEXX * 0.707 * w                 # N/mm, directional increase not used
    phi_bm = min(0.75 * 0.6 * _fu(col_sec, col_mat) * ct, 1.0 * 0.6 * float(col_mat.get("fy", 245)) * ct)   # J4.2 shear
    tmin = min(ct, tp)
    if w < min_fillet(tmin):
        flags.append({"level": "warn", "text": f"weld {w:.0f} mm < minimum {min_fillet(tmin):.0f} mm for t = {tmin:.1f} mm (AISC Table J2.4)"})
    for combo, R in R_by_combo:
        Rx, Ry, Pu, Mx, My = (float(v) * 1000 for v in R[:5])      # N, N*m
        Mx, My = Mx * 1000, My * 1000                               # N*mm
        xt, yt = gx / 2 - cb / 2 + ct / 2, gy / 2 - ch / 2 + ct / 2
        st = _plate_state(Pu, Mx, My, Bx, By, gx, gy, nx, ny, l_comp, xt, yt, fp_max, Fy)
        if not st["rods_only"]:
            checks.append(_chk("Concrete bearing", "AISC 360-16 J8; DG1 3.3-3.4", st["bear"], 1.0, "ratio", combo,
                               note=f"fp,max = {fp_max:.1f} MPa, sqrt(A2/A1) = {ratio_a:.2f}; {conc}; {st['case']}"))
        tp_req, case = st["tp"], st["case"]
        T_bolt, T_rowY, T_rowX = st["T_corner"], st["T_rowY"], st["T_rowX"]
        T_group = -Pu if st["rods_only"] else 0.0                   # every rod in tension: the whole group breaks out
        checks.append(_chk("Plate bending (thickness)", "AISC DG1 3.3 / 3.4 (LRFD)", tp_req, tp, "mm", combo,
                           note=f"{case}; cantilever m = {mx:.0f}, n = {my:.0f} mm"))
        V = math.hypot(Rx, Ry)
        V_bolt = V / n
        if T_bolt > 0:
            checks.append(_chk("J-bolt steel tension", "ACI 318-19 17.6.1", T_bolt / 1000, phi_Nsa / 1000, "kN", combo,
                               note=f"Ase = {Ase:.0f} mm2, futa = {futa:.0f} MPa; corner rod, X and Y added"))
            checks.append(_chk("J-bolt hook pullout", "ACI 318-19 17.6.3.2.1", T_bolt / 1000, phi_Np / 1000, "kN", combo,
                               note=f"Np = 0.9 fc' eh da, eh = {eh_eff:.0f} mm; cracked concrete ASSUMED"))
            # rows under both moments share the concrete near the corner, so their ratios add; the net uplift acts on the whole
            # group, with 1 / psi_ec = 1 + 2 e'N / (3 hef) in both directions (17.6.2.3)
            if T_group > 0:
                ecc = (1 + abs(My) / T_group / (1.5 * hef)) * (1 + abs(Mx) / T_group / (1.5 * hef))
                br = max(T_rowY / phi_Ncb_rowY + abs(Mx) / gy / phi_Ncb_rowX, T_rowX / phi_Ncb_rowX + abs(My) / gx / phi_Ncb_rowY,
                         T_group * ecc / phi_Ncbg_all, T_bolt / phi_Ncb_1)
            else:
                br = max(T_rowY / phi_Ncb_rowY + T_rowX / phi_Ncb_rowX, T_bolt / phi_Ncb_1)
            checks.append(_chk("Concrete breakout, tension", "ACI 318-19 17.6.2", br, 1.0, "ratio", combo,
                               note=f"hef = {hef:.0f} mm; psi_ed = {psi_ed:.2f}; tension rows as groups, both directions added"))
        if V > 0:
            checks.append(_chk("J-bolt steel shear", "ACI 318-19 17.7.1", V_bolt / 1000, phi_Vsa / 1000, "kN", combo,
                               note=("grout pad factor 0.8; " if grout else "") + f"shear shared by all {n} rods (ASSUMED; "
                               "plate washers welded, DG1 3.5); friction not used"))
            vb = abs(Rx) / phi_Vcb_x + abs(Ry) / phi_Vcb_y
            checks.append(_chk("Concrete breakout, shear", "ACI 318-19 17.7.2", vb, 1.0, "ratio", combo,
                               note="all shear on the row nearest the edge; X and Y components added"))
            checks.append(_chk("Concrete pryout", "ACI 318-19 17.7.3", V / 1000, phi_Vcp / 1000, "kN", combo))
        # interaction (governing tension and shear ratios of this combination)
        rN = max([c["ratio"] for c in checks if c["combo"] == combo and c["name"] in
                  ("J-bolt steel tension", "J-bolt hook pullout", "Concrete breakout, tension")] or [0])
        rV = max([c["ratio"] for c in checks if c["combo"] == combo and c["name"] in
                  ("J-bolt steel shear", "Concrete breakout, shear", "Concrete pryout")] or [0])
        if rN > 0.2 and rV > 0.2:
            checks.append(_chk("Tension-shear interaction", "ACI 318-19 17.8.3", rN + rV, 1.2, "sum", combo))
        # weld column to plate
        fw = _weld_rect(Pu, Rx, Ry, Mx, My, cb, ch)
        checks.append(_chk("Weld column to plate", "AISC 360-16 J2.4", fw, phi_rw, "N/mm", combo,
                           note=f"fillet {w:.0f} mm all round, E{FEXX:.0f} MPa; elastic weld-line method"))
        checks.append(_chk("Column wall at the weld", "AISC 360-16 J4.2", fw, phi_bm, "N/mm", combo))
    return {"checks": _worst(checks), "flags": flags,
            "geometry": {"Bx": Bx, "By": By, "t": tp, "gx": gx, "gy": gy, "d": d, "n": n, "nx": nx, "ny": ny,
                         "hef": hef, "eh": eh, "grout": bp["grout"] * 1000, "weld": w, "col_b": cb, "col_h": ch,
                         "col_t": ct, "concrete": conc, "fc": fc}}


# ---------------------------------------------------------------------------------------------------------------
# AISC 360-16 K3: rectangular HSS T-connection, branch axial force
# ---------------------------------------------------------------------------------------------------------------
def k3_t_axial(Pu, main, branch, Fy, Fu, Fyb, E, U, k=None, cross=0.0):
    """Checks of a branch (Bb x Hb x tb) welded at 90 deg to the face of a main member (B x H x t), mm and MPa.
    Pu in N (> 0 tension). U = stress ratio of the main member at the joint (0 when its face is in tension everywhere);
    Q_f = 1.3 - 0.4 U / beta <= 1 follows the main member's stress, whatever the sign of Pu. cross: part of the branch
    compression that goes straight through to a branch pushing on the opposite face (cross-connection, 0 to 1); that part
    uses the sidewall buckling of a cross-connection, mixed in proportion (K3). Returns (checks, flags)."""
    B, H, t = main
    Bb, Hb, tb = branch
    beta, eta, gamma = Bb / B, Hb / B, B / (2 * t)
    flags, out = [], []
    lam_b = min(35.0, 1.25 * math.sqrt(E / Fyb)) if Pu < 0 else 35.0
    lim = [(B / t <= 35 and H / t <= 35, f"main member wall slenderness B/t = {B / t:.1f} > 35"),
           (max(Bb, Hb) / tb <= lam_b, f"branch wall slenderness {max(Bb, Hb) / tb:.1f} > {lam_b:.1f}"),
           (0.25 <= beta <= 1.0 + 1e-9, f"width ratio beta = Bb/B = {beta:.2f} outside 0.25 to 1.0"),
           (0.5 <= Hb / Bb <= 2.0 and 0.5 <= H / B <= 2.0, "aspect ratio outside 0.5 to 2.0"),
           (Fy <= 360 and Fyb <= 360, "Fy > 360 MPa"),
           (Fy / Fu <= 0.8, "Fy/Fu > 0.8")]
    for ok, why in lim:
        if not ok:
            flags.append({"level": "error", "text": f"outside AISC 360-16 Table K3.2A limits: {why}"})
    if flags:
        return out, flags
    beta = min(beta, 1.0)
    k = k if k else 1.5 * t                                    # outside corner radius (ASSUMED 1.5 t when not given)
    lb = Hb
    Qf = max(min(1.0, 1.3 - 0.4 * U / beta), 0.0)
    P = abs(Pu)

    def plast(b):
        return Fy * t ** 2 * (2 * eta / (1 - b) + 4 / math.sqrt(1 - b)) * Qf
    side_y = 2 * Fy * t * (5 * k + lb)
    if beta <= 0.85:
        out.append(("Main wall plastification", "AISC 360-16 K3, Table K3.2", P, 1.0 * plast(beta)))
    else:
        # beta between 0.85 and 1.0: linear interpolation between plastification at 0.85 and sidewall yielding at 1.0
        # (AISC 360-16 Commentary K3)
        r = (beta - 0.85) / 0.15
        rn = (1 - r) * plast(0.85) + r * side_y
        out.append(("Main sidewall local yielding", "AISC 360-16 K3, Table K3.2 (interpolated, Commentary)", P, 1.0 * rn))
        if Pu < 0:
            crip = 1.6 * t ** 2 * (1 + 3 * lb / (H - 3 * t)) * math.sqrt(E * Fy) * Qf
            cap = 0.75 * crip
            if cross > 0:
                buck = 0.90 * 48 * t ** 3 / (H - 3 * t) * math.sqrt(E * Fy) * Qf              # J10.5 on two walls
                cap = (1 - cross) * cap + cross * min(cap, buck)
            out.append(("Main sidewall local crippling" + (" / buckling (cross-connection)" if cross > 0 else ""),
                        "AISC 360-16 K3, Table K3.2", P, cap))
        beoi = min(10 / (B / t) * (Fy * t) / (Fyb * tb) * Bb, Bb)
        out.append(("Branch uneven load distribution", "AISC 360-16 K3, Table K3.2", P,
                    0.95 * Fyb * tb * (2 * Hb + 2 * beoi - 4 * tb)))
    if 0.85 < beta <= 1 - 1 / gamma or B / t < 10:
        beop = min(5 * beta / gamma, beta)
        out.append(("Main wall punching shear", "AISC 360-16 K3, Table K3.2", P, 0.95 * 0.6 * Fy * t * B * (2 * eta + 2 * beop)))
    return out, flags


def k5_weld(B, t, Bb, Hb, tb, Fy, Fyb):
    """Effective weld lines of a T-connection (theta = 90 deg), AISC 360-16 K5: length le and moduli Sip (moment along Hb),
    Sop (along Bb) per unit throat, mm / mm2. For theta > 50 deg beoi / 2 is limited to Bb / 4."""
    beoi = min(10 / (B / t) * (Fy * t) / (Fyb * tb) * Bb, Bb, Bb / 2)
    return 2 * Hb + 2 * beoi, Hb ** 2 / 3 + beoi * Hb, Hb * Bb + Bb ** 2 / 3 - (Bb - beoi) ** 3 / (3 * Bb), beoi


def _end_forces(cases, eid, factors, at_i: bool):
    """Combined local end forces [N, Vy, Vz, T, My, Mz] (kN, kN*m) of an element at end i or j, N > 0 tension."""
    acc = None
    for c, f in factors.items():
        st = cases.get(c, {}).get("elements", {}).get(eid)
        if st is None:
            continue
        idx = 0 if at_i else -1
        v = np.array([st[k][idx] for k in ("N", "Vy", "Vz", "T", "My", "Mz")], dtype=float) * f
        acc = v if acc is None else acc + v
    return acc


def _unit(a, b):
    v = b - a
    return v / np.linalg.norm(v)


# ---------------------------------------------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------------------------------------------
def connection_checks(model: dict, results: dict | None = None) -> dict:
    from .analysis import analyze
    from .solver import local_axes
    from .steel_design import design_section, resolve_code
    inp = connection_inputs(model)
    bp, tc = inp["base_plate"], inp["truss_column"]
    res = results or analyze(model)
    combos, notes = design_combinations(model)
    mats = {**MATERIALS, **model.get("materials", {})}
    secs = model["sections"]
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}
    els = model["elements"]
    by_node = {}
    for e in els:
        by_node.setdefault(e["i"], []).append(e)
        by_node.setdefault(e["j"], []).append(e)

    code = resolve_code(model)

    def _wall(sec):
        return design_section(sec, code)

    def axes_of(e):
        return local_axes(xyz[e["i"]], xyz[e["j"]], float(e.get("roll", 0.0) or 0.0))[1]

    def is_col(e):
        if e.get("role") == "column" or e.get("type") == "column":
            return True
        return False

    # ---- base plates
    bases = []
    for s in model.get("supports", []):
        nid = s["node"]
        col = next((e for e in by_node.get(nid, []) if is_col(e)), None)
        if col is None:
            continue
        sec = secs.get(col["section"], {})
        mat = mats.get(sec.get("material", ""), {})
        if mat.get("kind") != "steel":
            continue
        R = []
        for cid, fac in combos:
            r = _combine({c: res["cases"][c]["reactions"].get(nid) for c in fac if c in res["cases"]}, fac)
            if r is not None:
                R.append((cid, r.tolist()))
        out = check_base_plate(s, _wall(sec), mat, R, bp, axes_of(col))
        status, util = _status(out["checks"], out["flags"])
        lab = (s.get("footing") or {}).get("label") or nid
        bases.append({"node": nid, "label": lab, "column": col["id"], "section": sec.get("name", col["section"]),
                      "support": s.get("type"), "status": status, "util": util, **out,
                      "reactions": {cid: r for cid, r in R}})

    # ---- truss-to-column joints
    joints = []
    for nid, here in by_node.items():
        cols = [e for e in here if is_col(e)]
        chords = [e for e in here if e.get("type") == "truss" and e.get("role") == "chord"]
        if not cols or not chords:
            continue
        p = xyz[nid]
        col_below = next((e for e in cols if min(xyz[e["i"]][2], xyz[e["j"]][2]) < p[2] - 1e-6), None)
        col_above = next((e for e in cols if max(xyz[e["i"]][2], xyz[e["j"]][2]) > p[2] + 1e-6), None)
        col = col_below or col_above
        csec = _wall(secs.get(col["section"], {}))
        cmat = mats.get(csec.get("material", ""), {})
        cdims = _box_dims_xy(csec, axes_of(col))                # (along X, along Y, t)
        webs = [e["id"] for e in here if e.get("type") == "truss" and e.get("role") == "web"]
        # pair collinear chords (through chord)
        dirs = {e["id"]: _unit(p, xyz[e["j"] if e["i"] == nid else e["i"]]) for e in chords}
        through, ends = [], []
        used = set()
        for a in chords:
            if a["id"] in used:
                continue
            mate = next((b for b in chords if b["id"] != a["id"] and b["id"] not in used and b["section"] == a["section"]
                         and float(dirs[a["id"]] @ dirs[b["id"]]) < -0.999), None)
            if mate:
                used |= {a["id"], mate["id"]}
                through.append((a, mate))
            else:
                ends.append(a)
        kind = "side" if col_above is not None else "cap"
        flags, checks = [], []
        group = sorted({(e.get("group") or "T1") for e in chords})
        if cdims is None:
            flags.append({"level": "error", "text": "column is not a vertical box section at 0 / 90 degrees: K3 checks are written for "
                          "SHS/RHS"})
        Fy_c = float(cmat.get("fy", 245)); Fu_c = _fu(csec, cmat)
        E = float(cmat.get("E", 200000))
        w, FEXX = tc["weld"] * 1000, tc["FEXX"]
        phi_rw = 0.75 * 0.6 * FEXX * 0.707 * w
        members = []
        if kind == "side":
            # every chord ends at the column face (a column running through cuts the chords)
            side = [c for pair in through for c in pair] + ends
            # a chord on the opposite face (same direction in plan) makes a cross-connection when both push
            opposite = {a["id"]: b for a in side for b in side
                        if a["id"] != b["id"] and float(dirs[a["id"]] @ dirs[b["id"]]) < -0.9}
            for e in side:
                bsec = _wall(secs.get(e["section"], {}))
                bmat = mats.get(bsec.get("material", ""), {})
                bd = _box_dims(bsec)
                members.append(e["id"])
                if bd is None or cdims is None:
                    flags.append({"level": "error", "text": f"{e['id']}: chord or column not a box section (K3 not covered)"})
                    continue
                at_i = e["i"] == nid
                # main member: the face of the column the chord meets; face width across the chord's plane
                d = dirs[e["id"]]
                B = cdims[1] if abs(d[0]) >= abs(d[1]) else cdims[0]
                H = cdims[0] if abs(d[0]) >= abs(d[1]) else cdims[1]
                main = (B, H, cdims[2])
                br = (bd[0], bd[1], bd[2])
                if br[0] > B + 1e-6:
                    flags.append({"level": "error", "text": f"{e['id']}: chord {bd[0]:.0f} mm is wider than the column face "
                                  f"{B:.0f} mm (beta > 1): needs a plate or stiffened detail, not covered here"})
                    continue
                for cid, fac in combos:
                    f = _end_forces(res["cases"], e["id"], fac, at_i)
                    if f is None:
                        continue
                    Pu = f[0] * 1000
                    U = _face_util(res["cases"], col_below or col, fac, csec, cmat, nid)
                    cross = 0.0
                    if Pu < 0 and e["id"] in opposite:
                        o = opposite[e["id"]]
                        fo = _end_forces(res["cases"], o["id"], fac, o["i"] == nid)
                        cross = min(max(-fo[0] * 1000 / -Pu, 0.0), 1.0) if fo is not None else 0.0
                    ks, kf = k3_t_axial(Pu, main, br, Fy_c, Fu_c, float(bmat.get("fy", 245)), E, U, cross=cross)
                    for fl in kf:
                        if fl not in flags:
                            flags.append(fl)
                    for name, clause, dem, cap in ks:
                        checks.append(_chk(f"{name}", clause, dem / 1000, cap / 1000, "kN", cid,
                                           note=f"chord {e['id']} into column face; Qf with column U = {U:.2f}"))
                    le, Sip, Sop, _ = k5_weld(B, main[2], br[0], br[1], br[2], Fy_c, float(bmat.get("fy", 245)))
                    fw = math.hypot(abs(Pu) / le + abs(f[4]) * 1e6 / Sip + abs(f[5]) * 1e6 / Sop,
                                    math.hypot(f[1], f[2]) * 1000 / le)
                    checks.append(_chk("Weld chord to column", "AISC 360-16 K5, J2.4", fw, phi_rw, "N/mm", cid,
                                       note=f"{e['id']}: fillet {w:.0f} mm all round, effective length {le:.0f} mm"))
                tmin = min(br[2], cdims[2])
                if w < min_fillet(tmin):
                    flags.append({"level": "warn", "text": f"weld {w:.0f} mm < minimum {min_fillet(tmin):.0f} mm (Table J2.4)"})
        else:
            if len(through) > 1:
                flags.append({"level": "warn", "text": "two through chords cross on the same column at the same level: "
                              "decide which chord runs through; the other is cut and welded to it (not checked here)"})
            mains = [pair[0] for pair in through] + ends
            if cdims is None:
                mains = []
            for e in mains:
                msec = _wall(secs.get(e["section"], {}))
                mmat = mats.get(msec.get("material", ""), {})
                md = _box_dims(msec)
                members.append(e["id"])
                if md is None:
                    flags.append({"level": "error", "text": f"{e['id']}: chord is not a box section (K3 not covered)"})
                    continue
                d = dirs[e["id"]]
                # the column pushes on the chord's bottom face; its width is the chord's dimension across the chord
                main = (md[0], md[1], md[2])
                bb = cdims[1] if abs(d[0]) >= abs(d[1]) else cdims[0]
                hb = cdims[0] if abs(d[0]) >= abs(d[1]) else cdims[1]
                br = (bb, hb, cdims[2])
                if bb > md[0] + 1e-6:
                    flags.append({"level": "error", "text": f"{e['id']}: column {bb:.0f} mm is wider than the chord "
                                  f"{md[0]:.0f} mm (beta > 1): not covered here"})
                    continue
                for cid, fac in combos:
                    fcol = _end_forces(res["cases"], col["id"], fac, at_i=(col["i"] == nid))
                    if fcol is None:
                        continue
                    Pu = fcol[0] * 1000                         # column axial at its top, > 0 tension
                    U = _face_util(res["cases"], e, fac, msec, mmat, nid)
                    ks, kf = k3_t_axial(Pu, main, br, float(mmat.get("fy", 245)), _fu(msec, mmat), Fy_c, E, U)
                    for fl in kf:
                        if fl not in flags:
                            flags.append(fl)
                    red = 0.5 if e in ends else 1.0             # chord ends over the column: AISC K1.2 / Table K1.2
                    for name, clause, dem, cap in ks:
                        checks.append(_chk(name, clause + (", x0.5 near the chord end (K1)" if red < 1 else ""),
                                           dem / 1000, red * cap / 1000, "kN", cid,
                                           note=f"column {col['id']} on chord {e['id']} through the cap plate; Qf with chord U = {U:.2f}"))
                    fw = _weld_rect(Pu, fcol[1] * 1000, fcol[2] * 1000, fcol[4] * 1e6, fcol[5] * 1e6,
                                    *_box_dims(csec)[:2])       # local axes: My varies along h, Mz along b
                    checks.append(_chk("Weld column to cap plate", "AISC 360-16 J2.4", fw, phi_rw, "N/mm", cid,
                                       note=f"fillet {w:.0f} mm all round"))
            tcap = tc["cap_t"] * 1000
            if cdims and w < min_fillet(min(cdims[2], tcap)):
                flags.append({"level": "warn", "text": f"weld {w:.0f} mm < minimum {min_fillet(min(cdims[2], tcap)):.0f} mm (Table J2.4)"})
            if cdims and tcap < cdims[2]:
                flags.append({"level": "warn", "text": "cap plate thinner than the column wall"})
        if webs:
            flags.append({"level": "info", "text": f"web members {', '.join(webs)} also meet here: their welds are not checked"})
        checks = _worst(checks)
        status, util = _status(checks, flags)
        joints.append({"node": nid, "kind": kind, "column": col["id"], "column_section": csec.get("name", col["section"]),
                       "chords": members, "groups": group, "z": float(p[2]), "x": float(p[0]), "y": float(p[1]),
                       "status": status, "util": util, "checks": checks, "flags": flags})
    joints.sort(key=lambda j: (j["kind"], j["x"], j["y"], j["z"]))

    def summary(items):
        u = [i["util"] for i in items if i["util"] is not None]
        return {"n": len(items), "ok": sum(i["status"] == "ok" for i in items), "fail": sum(i["status"] == "fail" for i in items),
                "not_covered": sum(i["status"] == "not_covered" for i in items), "max_util": max(u) if u else None}
    notes += [
        "Sizes are INPUT. These checks compare them with the forces of every ultimate combination; nothing is designed here.",
        "Base plate: AISC Design Guide 1 for one moment. With moments about both axes: the balanced stress state (bearing up to "
        "fp,max) with the smallest corner rod tension, a safe lower-bound solution. Torsion Mz at the base is not checked.",
        "Anchors: cracked concrete, no supplementary reinforcement (condition B, phi = 0.70), cast-in hooked rods, normal-"
        "weight concrete. Shear is resisted by the rods only (no friction, no shear lug).",
        "Truss joints: AISC 360-16 K3 for branch axial force only; chord end moments enter the weld check only. "
        "Gusset plates, web member welds and bolted splices are not checked.",
        "Weld strength 0.60 FEXX on the throat 0.707 w; the directional strength increase is not used (conservative).",
    ]
    from .foundations import pile_checks
    piles = pile_checks(model, res)
    inp = {**inp, "piles": piles["inputs"], "slab": piles["slab"], "details": piles["details"]}
    return {"inputs": inp, "combinations": [c for c, _ in combos], "base_plates": bases, "joints": joints,
            "piles": piles, "summary": {"base_plates": summary(bases), "joints": summary(joints), "piles": piles["summary"]},
            "notes": notes}


def _face_util(cases, e, fac, sec, mat, nid):
    """U = |Pro / (Fy Ag)| + |Mro / (Fy S)| of the main member at the joint (AISC K3, Qf); 0 when the whole section is in
    tension there (connecting surface in tension: Qf = 1)."""
    from .sections import section_properties
    f = _end_forces(cases, e["id"], fac, at_i=(e["i"] == nid))
    if f is None:
        return 0.0
    p = section_properties(sec)
    Fy = float(mat.get("fy", 245)) * 1000                     # kN/m2
    n, m = f[0] / (Fy * p.A), abs(f[4]) / (Fy * p.Sy) + abs(f[5]) / (Fy * p.Sz)
    return 0.0 if n >= m else abs(n) + m


__all__ = ["connection_checks", "connection_inputs", "check_base_plate", "k3_t_axial", "k5_weld", "DEFAULTS"]
