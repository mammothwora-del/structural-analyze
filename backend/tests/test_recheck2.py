"""Second full recheck: gaps found by recomputing steel (EN 1993-1-1, AISC 360-16), base plates, anchors and HSS joints with
separate scripts. Every expected value is worked out here from the code equation, not with the program's functions."""
import math

import numpy as np
import pytest

from structural.connections import (_dg1_axis, _plate_state, check_base_plate, connection_checks, connection_inputs, k3_t_axial,
                                    k5_weld)
from structural.steel_design import (Forces, Params, aisc_flexure, aisc_torsion_capacity, check_member, design_fy,
                                     equivalent_moment_factor, geometry)

S355 = {"kind": "steel", "fy": 355.0, "E": 210000.0, "nu": 0.3}
SS400 = {"kind": "steel", "fy": 245.0, "E": 200000.0, "nu": 0.3}


def forces(L=4.0, n=11, **kw):
    x = np.linspace(0, L, n)
    f = {k: np.zeros(n) for k in ("N", "Vy", "Vz", "T", "My", "Mz")}
    for k, v in kw.items():
        f[k] = v(x / L) if callable(v) else np.full(n, float(v))
    return Forces(x, **f)


def by_id(r):
    return {c["id"]: c for c in r["checks"]}


# ------------------------------------------------------------------ EN 1993-1-1
def test_ec3_hollow_section_near_the_squash_load():
    """6.2.9.1(6): alpha = beta = 1.66 / (1 - 1.13 n^2) <= 6. The bracket is negative above n = 0.94: the limit 6 applies."""
    sec = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.008, "material": "S355"}
    g = geometry(sec)
    Npl, Mpl = g.A * 355e3, g.Zy * 355e3
    n = 0.96
    MN = Mpl * (1 - n) / (1 - 0.5 * min((g.A - 2 * 0.15 * 0.008) / g.A, 0.5))
    f = forces(N=n * Npl, My=1.2 * MN, Mz=0.3 * MN)                 # tension: no buckling check behind it
    c = by_id(check_member(sec, S355, Params(L=4.0), [("U", f)], "EC3"))["section"]
    assert c["ratio"] == pytest.approx(1.2 ** 6 + 0.3 ** 6, rel=1e-6)


def test_ec3_shear_area_of_a_welded_section_is_the_web_only():
    sec = {"shape": "I", "h": 0.6, "bf": 0.25, "tf": 0.02, "tw": 0.010, "material": "S355"}
    f = [("U", forces(Vz=100.0))]
    v = {fab: by_id(check_member({**sec, "fab": fab}, S355, Params(L=4.0), f, "EC3"))["shear_z"]["capacity"]
         for fab in ("welded", "rolled")}
    assert v["welded"] == pytest.approx(0.56 * 0.010 * 355e3 / math.sqrt(3))                  # 6.2.6(3)(d)
    assert v["rolled"] == pytest.approx((0.56 * 0.010 + 0.010 * 0.020) * 355e3 / math.sqrt(3))  # (a), r = 0


def test_ec3_equivalent_moment_factor_table_b3():
    def cm(fun):
        return equivalent_moment_factor(forces(My=fun), "My")[0]
    assert cm(lambda r: 10 * (1 - r) - 4 * r) == pytest.approx(max(0.6 + 0.4 * -0.4, 0.4))      # linear, psi = -0.4
    # end moment -10, far end +5, uniform load: peak in the span +9 -> alpha_s = -0.9, psi = -0.5: 0.1 (1 - psi) - 0.8 alpha_s
    for a in np.linspace(20, 60, 4001):                              # parabola sagging a r (1 - r) that peaks at +9
        r = np.linspace(0, 1, 11)
        if (-10 + 15 * r + a * r * (1 - r)).max() >= 9.0:
            break
    f = lambda r: -10 + 15 * r + a * r * (1 - r)  # noqa: E731
    assert cm(f) == pytest.approx(0.1 * 1.5 + 0.8 * 0.9, abs=1e-3)   # 0.87; the linear formula would give 0.40
    # fixed ends with a uniform load: psi = 1, alpha_s = -0.5
    assert cm(lambda r: -10 + 60 * r * (1 - r)) == pytest.approx(0.1 + 0.4)
    # sagging span moment on the same side as the end moment
    assert cm(lambda r: 10 - 20 * r * (1 - r)) == pytest.approx(0.2 + 0.8 * 0.5)
    assert cm(lambda r: 40 * r * (1 - r)) == 1.0                     # span moment governs


def test_ec3_sway_member_uses_cm_of_0_9():
    sec = {"shape": "I", "h": 0.3, "bf": 0.3, "tf": 0.015, "tw": 0.010, "material": "S355"}
    f = [("U", forces(N=-300.0, My=lambda r: 60 * (1 - 2 * r)))]
    braced = by_id(check_member(sec, S355, Params(L=4.0), f, "EC3"))["interaction"]["detail"]
    sway = by_id(check_member(sec, S355, Params(L=4.0, Ky=2.0), f, "EC3"))["interaction"]["detail"]
    assert braced["Cmy"] == pytest.approx(0.4) and sway["Cmy"] == pytest.approx(0.9)


def test_ec3_class_of_a_box_shares_the_axial_force_between_two_webs():
    """c/t = 55 with N = 0.2 A fy and My: alpha = 0.5 (1 + N / (2 c t fy)), limit 396 eps / (13 alpha - 1)."""
    t = 0.005
    sec = {"shape": "box", "b": 0.12, "h": 0.12 * 1.0, "t": t, "material": "S"}
    sec["h"] = 38 * t + 3 * t
    mat = {"kind": "steel", "fy": 235.0, "E": 210000.0, "nu": 0.3}
    g = geometry(sec)
    N = 0.35 * g.A * 235e3
    c = 38 * t
    alpha = 0.5 * (1 + N / (2 * c * t * 235e3))
    assert 38 <= 396 / (13 * alpha - 1) and 38 > 33                  # class 1 in bending + N; class 2 only when all in compression
    r = check_member(sec, mat, Params(L=1.0), [("U", forces(N=-N, My=0.4 * g.Zy * 235e3))], "EC3")
    assert r["props"]["class"] == 1


# ------------------------------------------------------------------ AISC 360-16
def test_aisc_rectangular_hss_lateral_torsional_buckling():
    sec = {"shape": "box", "b": 0.05, "h": 0.15, "t": 0.0032, "material": "SS400"}
    g, E, Fy, Lb = geometry(sec), 200e6, 245e3, 9.0
    Mp, JA = Fy * g.Zy, math.sqrt(g.J * g.A)
    Lp, Lr = 0.13 * E * g.rz * JA / Mp, 2 * E * g.rz * JA / (0.7 * Fy * g.Sy)
    assert Lp < Lb < Lr
    Mn = Mp - (Mp - 0.7 * Fy * g.Sy) * (Lb - Lp) / (Lr - Lp)
    r = aisc_flexure(g, Fy, E, "y", Params(L=Lb), 1.0)
    assert r["phiMn"] == pytest.approx(0.9 * Mn) and r["limit"] == "lateral-torsional buckling" and Mn < 0.95 * Mp
    assert aisc_flexure(g, Fy, E, "z", Params(L=Lb), 1.0)["limit"] != r["limit"]       # never about the minor axis


def test_aisc_torsion_of_a_slender_hollow_section():
    E, Fy = 200e6, 345e3
    g = geometry({"shape": "box", "b": 0.3, "h": 0.3, "t": 0.0035, "material": "A992"})
    lam = (0.3 - 3 * 0.0035) / 0.0035
    assert lam > 3.07 * math.sqrt(E / Fy)
    C = 2 * 0.2965 ** 2 * 0.0035 - 4.5 * (4 - math.pi) * 0.0035 ** 3
    assert aisc_torsion_capacity(g, Fy, E, 5.0) == pytest.approx(0.9 * 0.458 * math.pi ** 2 * E / lam ** 2 * C)


def test_ss400_yield_strength_by_thickness():
    I = {"shape": "I", "h": 0.7, "bf": 0.3, "tf": 0.024, "tw": 0.013, "material": "SS400"}
    assert design_fy(I, SS400) == 235.0 and design_fy({**I, "tf": 0.016}, SS400) == 245.0
    assert design_fy(I, {**SS400, "fy": 250.0}) == 250.0             # a value typed by the user stays
    r = check_member(I, SS400, Params(L=3.0), [("U", forces(N=100.0))], "EIT")
    assert by_id(r)["tension"]["capacity"] == pytest.approx(0.9 * 235e3 * geometry(I).A)
    assert any("235" in n for n in r["notes"])


def test_aisc_design_wall_thickness_of_hollow_sections():
    sec = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006, "material": "SS400"}
    f = [("U", forces(N=100.0))]
    cap = {c: by_id(check_member(sec, SS400, Params(L=3.0), f, c))["tension"]["capacity"] for c in ("AISC360", "EIT")}
    t = 0.93 * 0.006
    assert cap["AISC360"] == pytest.approx(0.9 * 245e3 * (0.15 ** 2 - (0.15 - 2 * t) ** 2))     # B4.2
    assert cap["EIT"] == pytest.approx(0.9 * 245e3 * (0.15 ** 2 - 0.138 ** 2))
    nominal = check_member({**sec, "t_design": 0.006}, SS400, Params(L=3.0), f, "AISC360")
    assert by_id(nominal)["tension"]["capacity"] == pytest.approx(cap["EIT"])


# ------------------------------------------------------------------ base plates and anchors
def bp(**kw):
    return connection_inputs({"connections": {"base_plate": kw}})["base_plate"]


def checks(r):
    return {c["name"]: c for c in r["checks"]}


def test_axial_load_above_the_bearing_capacity_never_passes():
    for f in (50.0, 90.0, 110.0, 140.0):                             # rods close to the centre used to hide it
        for k in (1.01, 1.2, 2.0):
            r = _dg1_axis(k * 10.0 * 300 * 300, 0.0, 300.0, 300.0, 80.0, f, 40.0, 10.0, 245.0)
            assert r["bear"] >= k - 1e-9 and r["T_row"] == 0.0


def equilibrium_block(P, ex, ey, B, fp):
    """Largest compression block of the plate under the resultant: P must fit in fp (B - 2 ex)(B - 2 ey)."""
    return P / (fp * (B - 2 * ex) * (B - 2 * ey))


def test_biaxial_moment_on_a_base_plate():
    B, g, fp = 400.0, 300.0, 15.0
    args = dict(Bx=B, By=B, gx=g, gy=g, nx=2, ny=2, l_comp=100.0, xt=60.0, yt=60.0, fp_max=fp, Fy=245.0)
    # both moments small: block centred under the resultant (Meyerhof), not the larger of two uniaxial ratios
    P = 500e3
    s = _plate_state(P, P * 60, P * 60, **args)
    assert s["T_corner"] == 0 and s["bear"] == pytest.approx(equilibrium_block(P, 60, 60, B, fp))
    assert s["bear"] > 1.4 * _dg1_axis(P, P * 60, B, B, 100, g / 2, 60, fp, 245)["bear"]
    # no rod tension about each axis alone, but the two moments together lift the corner
    P = 900e3
    u = _dg1_axis(P, P * 80, B, B, 100, g / 2, 60, fp, 245)
    assert u["case"] == "small moment" and u["T_row"] == 0
    s = _plate_state(P, P * 80, P * 80, **args)
    assert s["T_corner"] > 0 and equilibrium_block(P, 80, 80, B, fp) > 1
    # one moment only: exactly the DG1 result
    P = 100e3
    u = _dg1_axis(P, 40e6, B, B, 100, g / 2, 60, fp, 245)
    s = _plate_state(P, 0.0, 40e6, **args)
    assert s["T_corner"] == pytest.approx(u["T_row"] / 2) and s["bear"] == pytest.approx(u["bear"])
    # equal moments: symmetric, and the rods and the block balance P, Mx and My
    s = _plate_state(P, 25e6, 25e6, **args)
    assert s["T_rowY"] == pytest.approx(s["T_rowX"], rel=0.12)       # the block length is stepped by 1 %
    C = P + s["T_rowY"] + s["T_rowX"]
    arm = (2 * 25e6 - (s["T_rowY"] + s["T_rowX"]) * g / 2) / C        # sum of both eccentricities of the block
    side = C / fp                                                     # Yx Yy, with (B - Yx)/2 + (B - Yy)/2 = arm
    Ysum = 2 * (B - arm)
    assert Ysum ** 2 / 4 >= side * (1 - 1e-6)                         # a rectangle with that area and perimeter exists


def test_rectangular_column_and_pedestal_follow_the_plate_axes():
    """Unrolled column: depth h along X. Pedestal much longer along Y: A2 is similar to the plate, so no increase."""
    sec = {"shape": "box", "b": 0.10, "h": 0.20, "t": 0.006, "material": "SS400"}
    sup = {"node": "N", "footing": {"B": 1.5, "L": 1.5, "t": 0.6}}
    b = bp(Bx=0.36, By=0.30, gx=0.28, gy=0.22, hef=0.30, pedestal={"bx": 0.36, "by": 0.90, "h": 0.5})
    r = check_base_plate(sup, sec, SS400, [("U", [0, 0, 400.0, 0, 0, 0])], b)
    assert (r["geometry"]["col_b"], r["geometry"]["col_h"]) == (200.0, 100.0)
    fpm = 0.65 * 0.85 * b["fc"]
    assert checks(r)["Concrete bearing"]["demand"] == pytest.approx(400e3 / (360 * 300) / fpm)
    rolled = check_base_plate(sup, sec, SS400, [("U", [0, 0, 400.0, 0, 0, 0])], b, axes=((0, 0, 1), (1, 0, 0), (0, 1, 0)))
    assert (rolled["geometry"]["col_b"], rolled["geometry"]["col_h"]) == (100.0, 200.0)


def test_shear_breakout_parallel_to_a_near_edge():
    sec = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006, "material": "SS400"}
    b = bp(hef=0.30, pedestal={"bx": 1.6, "by": 0.32, "h": 0.8})
    r = check_base_plate({"node": "N"}, sec, SS400, [("U", [30.0, 0, 200.0, 0, 0, 0])], b)
    ca1, d, fc = (320 - 220) / 2, 20.0, b["fc"]                       # towards the near Y edge, 17.7.2.1(c): twice, psi_ed = 1
    Vb = min(0.6 * (160 / d) ** 0.2 * math.sqrt(d) * math.sqrt(fc) * ca1 ** 1.5, 3.7 * math.sqrt(fc) * ca1 ** 1.5)
    AVc = (2 * 1.5 * ca1 + min(220, 3 * ca1)) * 1.5 * ca1             # rods further apart than 3 ca1: gap counted to 3 ca1
    assert checks(r)["Concrete breakout, shear"]["demand"] == pytest.approx(30e3 / (2 * 0.70 * AVc / (4.5 * ca1 ** 2) * Vb))


# ------------------------------------------------------------------ HSS joints
def test_k3_chord_stress_factor_does_not_depend_on_the_branch_sign():
    main, branch = (200.0, 200.0, 6.0), (100.0, 100.0, 4.0)
    cap = {s: k3_t_axial(s * 50e3, main, branch, 245, 400, 245, 200000, U=0.6)[0][0][3] for s in (1, -1)}
    rn = 245 * 36 * (2 * 0.5 / 0.5 + 4 / math.sqrt(0.5))
    assert cap[1] == cap[-1] == pytest.approx(rn * (1.3 - 0.4 * 0.6 / 0.5))


def test_k3_punching_shear_of_a_stocky_wall():
    ks, fl = k3_t_axial(50e3, (100.0, 100.0, 12.0), (60.0, 60.0, 4.0), 245, 400, 245, 200000, U=0.0)
    assert fl == []
    gamma, beta, eta = 100 / 24, 0.6, 0.6
    p = next(k for k in ks if k[0] == "Main wall punching shear")     # B/t = 8.3 < 10
    assert p[3] == pytest.approx(0.95 * 0.6 * 245 * 12 * 100 * (2 * eta + 2 * min(5 * beta / gamma, beta)))


def test_k5_effective_weld_of_a_t_joint():
    le, Sip, Sop, beoi = k5_weld(150.0, 6.0, 100.0, 100.0, 4.0, 245.0, 245.0)
    assert beoi == pytest.approx(50.0)                                # 10/25 x 6/4 x 100 = 60, limited to Bb/2 at 90 degrees
    assert le == pytest.approx(300.0)
    # weld lines: two of 100 mm along Hb, and at each face only 25 mm next to each corner
    assert Sip == pytest.approx((2 * 100 ** 3 / 12 + 2 * 50 * 50 ** 2) / 50)
    assert Sop == pytest.approx((2 * 100 * 50 ** 2 + 2 * (100 ** 3 - 50 ** 3) / 12) / 50)
