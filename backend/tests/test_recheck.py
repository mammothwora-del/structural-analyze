"""Regression tests for the gaps found by the full recheck of 2026-12-22 (expected values worked out by hand)."""
import math

import numpy as np
import pytest

from structural.footing_design import DEFAULTS as F_DEFAULTS
from structural.footing_design import _cap_demands, choose_bars, footing_design
from structural.generator import generate
from structural.rc_design import DEFAULTS, beam_capacity, design_beam, design_column
from structural.steel_design import _kc, aisc_flexure, aisc_shear, geometry, Params

FC, FY, FYT = 240.0, 4000.0, 2400.0


def _col(Pu, Mi, Mj, V=0.0, b=40.0, h=40.0, L=400.0, bd=0.8):
    checks, rebar, _ = design_column(b, h, [("U", Pu, Mi, Mj, 0.0, 0.0, 0.0, V, bd)], FC, FY, FYT, DEFAULTS, L)
    return {c["id"]: c for c in checks}, rebar


def test_column_without_end_moments_is_not_treated_as_double_curvature():
    """Round-off end moments of opposite sign must not raise the slenderness limit: M1/M2 = 1, limit 22 < kLu/r = 33.3,
    so the minimum eccentricity 1.5 + 0.03 h applies."""
    noise, _ = _col(150e3, 1e-7, -2e-7)
    zero, _ = _col(150e3, 0.0, 0.0)
    assert noise["pm"]["ratio"] == pytest.approx(zero["pm"]["ratio"], rel=1e-9)
    d = noise["pm"]["detail"]
    Pc = math.pi ** 2 * 0.4 * 15100 * math.sqrt(FC) * 40 ** 4 / 12 / 1.8 / 400 ** 2
    delta = 1 / (1 - 150e3 / (0.75 * Pc))
    assert d["delta_y"] == pytest.approx(delta, rel=1e-6)
    assert d["Mcy (kN·m)"] == pytest.approx(delta * 150e3 * 2.7 / 100 / 101.971621, rel=1e-6)
    # real double curvature keeps the higher limit
    real, _ = _col(150e3, 6e5, -6e5)
    assert real["pm"]["detail"]["delta_y"] == 1.0


def test_column_ties_give_the_minimum_shear_steel():
    """11.5.5: once Vu > phi Vc / 2, s <= d / 2 and Av fy / (3.5 b); RB9, b = 40: 2 x 0.636 x 2400 / 140 = 21.8 -> 20 cm."""
    _, low = _col(50e3, 5e5, -5e5, V=1e3)
    chk, high = _col(50e3, 5e5, -5e5, V=8e3)
    assert low["tie_s"] == pytest.approx(0.25)                       # 16 db of DB16 = 25.6 cm
    assert high["tie_s"] <= 0.20 and chk["shear"]["ratio"] < 1       # d / 2 = 17.1 -> 15 cm
    assert high["tie_s"] == pytest.approx(0.15)


def test_beam_with_axial_tension():
    b, h, N = 20.0, 40.0, 5000.0
    args = (b, h, 3e5, 3e5, 4000.0, 0.0, N, 0.0, FC, FY, FYT, DEFAULTS, 400.0)
    c0 = {c["id"]: c for c in design_beam(*args)[0]}
    c1 = {c["id"]: c for c in design_beam(*args, N)[0]}
    assert c1["flexure_bottom"]["capacity"] < c0["flexure_bottom"]["capacity"]
    assert c1["shear"]["detail"]["Vc (kN)"] == pytest.approx(c0["shear"]["detail"]["Vc (kN)"] * (1 - N / (35 * b * h)))
    # section equilibrium by hand: N at mid-depth, top bars near the neutral axis ignored in the lever arm
    cap, c, _ = beam_capacity(b, h, [(35.0, 4.022)], [(5.0, 4.022)], FC, FY, -N / 0.9)
    a = 0.85 * c
    fs_top = max(-FY, min(FY, 2.04e6 * 0.003 * (c - 5.0) / c)) - (0.85 * FC if a > 5 else 0)
    Cc = 0.85 * FC * a * b
    assert Cc + 4.022 * fs_top - 4.022 * FY == pytest.approx(-N / 0.9, abs=5)
    assert cap == pytest.approx(0.9 * (Cc * (20 - a / 2) + 4.022 * fs_top * 15 + 4.022 * FY * 15), rel=1e-6)


COL = {"c1": 0.4, "c2": 0.4, "fx": 0.2, "fy": 0.2}


def test_pile_cut_by_the_flexure_section_uses_the_part_beyond_it():
    """Pile 0.30 wide centred 0.05 beyond the column face: P x (0.05 + 0.15)^2 / (2 x 0.30)."""
    R = np.array([0, 0, 200.0, 0, 0, 0])
    dm = _cap_demands(1.4, 1.4, 0.5, COL, (0.4, 0.4, 0.4), R, [(-0.25, 0.0), (0.25, 0.0)], 0.30, 0.0)
    assert dm["MuX"] == pytest.approx(100 * 0.2 ** 2 / 0.6)


def test_pile_cap_column_moment_and_pile_tension():
    m = generate({"standard": "TH"})
    fd = footing_design(m, {"type": "piles"})
    g = fd["groups"][0]
    c = next(c for c in g["checks"] if c["id"] == "punching")
    d = c["detail"]
    # vu = Vu / (b0 d) + gamma_v M c / J in both directions, square critical section
    b0, da = d["b0 (cm)"], d["d (cm)"]
    b1 = b0 / 4
    J = da * b1 ** 3 / 6 + b1 * da ** 3 / 6 + da * b1 ** 3 / 2
    K = 101.971621
    vu = d["Vu (kN)"] * K / (b0 * da) + 0.4 * (d["Mu,y (kN·m)"] + d["Mu,x (kN·m)"]) * K * 100 * b1 / 2 / J
    assert c["unit"] == "ksc" and c["demand"] == pytest.approx(vu, rel=1e-6)
    assert any("pile in tension" in f["text"] for f in g["flags"])


def test_footing_bar_spacing_never_exceeds_the_limit():
    opt = {**F_DEFAULTS}
    for w in range(60, 401, 5):
        for t in range(20, 101, 10):
            smax = min(30.0, 3.0 * t, 45.0)
            assert choose_bars(0.0018 * w * t, w, w - 15, opt, smax)[2] <= smax + 1e-9


def test_welded_i_section_flange_limits():
    sec = {"shape": "I", "h": 0.8, "bf": 0.3, "tf": 0.010, "tw": 0.010, "material": "SM520"}
    E, Fy = 200e6, 355e3
    p = Params(L=0.5)
    rolled, welded = geometry({**sec, "fab": "rolled"}), geometry({**sec, "fab": "welded"})
    kc = 4 / math.sqrt(780 / 10)
    assert _kc(welded) == pytest.approx(kc)
    lf, lr = 15.0, 0.95 * math.sqrt(kc * E / (0.7 * Fy))
    lp = 0.38 * math.sqrt(E / Fy)
    Mp = Fy * welded.Zy
    Mn = Mp - (Mp - 0.7 * Fy * welded.Sy) * (lf - lp) / (lr - lp)
    assert lf < lr and aisc_flexure(welded, Fy, E, "y", p, 1.0)["phiMn"] == pytest.approx(0.9 * Mn)
    assert aisc_flexure(rolled, Fy, E, "y", p, 1.0)["phiMn"] > 0.9 * Mn
    stocky = {**sec, "h": 0.4}
    assert aisc_shear(geometry({**stocky, "fab": "welded"}), Fy, E, "z", 5)["phi"] == 0.9
    assert aisc_shear(geometry({**stocky, "fab": "rolled"}), Fy, E, "z", 5)["phi"] == 1.0
