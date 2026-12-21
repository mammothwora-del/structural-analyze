"""RC slab design: coefficient table, strip moments, bar choice, code formulas and two generated models."""
import copy
import math

import numpy as np
import pytest

from structural.analysis import analyze
from structural.generator import generate
from structural.rc_design import BARS, KGF_PER_KN, PHI_B
from structural.slab_design import (DEFAULTS, Panel, _fem_moments, _strip_avg, bars_per_m, coef, min_thickness,
                                    slab_design)


def test_method2_coefficients_published_values():
    # EIT / ACI 318-63 Method 2, case 3 (two edges discontinuous), m = 0.6: textbook example values
    assert coef(3, "neg_cont", 0.6) == pytest.approx(0.078)
    assert coef(3, "pos", 0.6) == pytest.approx(0.059)
    assert coef(3, "neg_cont", 0.6, long=True) == pytest.approx(0.049)
    assert coef(3, "pos", 0.6, long=True) == pytest.approx(0.037)
    assert coef(1, "pos", 1.0) == pytest.approx(0.025)
    assert coef(5, "pos", 0.5) == pytest.approx(0.083)
    # linear between the columns, m < 0.5 uses the 0.5 column, no discontinuous edge in case 1
    assert coef(2, "pos", 0.85) == pytest.approx((0.036 + 0.041) / 2)
    assert coef(4, "neg_disc", 0.3) == pytest.approx(0.049)
    assert coef(1, "neg_disc", 0.8) is None


def test_strip_average_and_sine_panel():
    # linear data: average over [lo, hi] = value at the middle
    assert _strip_avg([0, 1, 2, 3, 4], [0, 1, 2, 3, 4], 1.0, 3.0) == pytest.approx(2.0)
    # simply supported sine field M = M0 sin(pi u / a) sin(pi v / b): the middle-strip average at u = a / 2 is
    # M0 * 2 sqrt(2) / pi = 0.9003 M0
    a, b, M0 = 4.0, 5.0, 10.0
    us, vs = np.linspace(0, a, 17), np.linspace(0, b, 21)
    U, V = np.meshgrid(us, vs, indexing="ij")
    uv = np.c_[U.ravel(), V.ravel()]
    M = np.zeros((len(uv), 8))
    M[:, 3] = M0 * np.sin(np.pi * uv[:, 0] / a) * np.sin(np.pi * uv[:, 1] / b)
    P = Panel({"corners": [1, 2, 3, 4]}, {1: [0, 0, 0], 2: [a, 0, 0], 3: [a, b, 0], 4: [0, b, 0]})
    out = _fem_moments(P, uv, np.eye(3), M, {0: [0.0, 0.0], 1: [0.0, 0.0]}, 0.5)
    # (0.2% low: linear interpolation between nodes 0.25 m apart on a curved field)
    assert out[0][0] == pytest.approx(M0 * 2 * math.sqrt(2) / math.pi, rel=5e-3)
    assert out[0][1] == pytest.approx(0.0, abs=1e-12)
    assert out[1][0] == pytest.approx(0.0, abs=1e-12)
    # same field with the shell axes turned 90 degrees (local x = global y): the moment about the panel u axis is now My
    M2 = np.zeros_like(M)
    M2[:, 4] = M[:, 3]
    R = np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]], dtype=float)
    out2 = _fem_moments(P, uv, R, M2, {0: [0.0, 0.0], 1: [0.0, 0.0]}, 0.5)
    assert out2[0][0] == pytest.approx(out[0][0])
    # Wood-Armer: a uniform twisting moment alone needs |Mxy| top and bottom in both directions
    M3 = np.zeros_like(M)
    M3[:, 5] = 3.0
    out3 = _fem_moments(P, uv, np.eye(3), M3, {0: [0.0, 0.0], 1: [0.0, 0.0]}, 0.5)
    for ax in (0, 1):
        assert out3[ax][0] == pytest.approx(3.0)
        assert out3[ax][1] == pytest.approx(-3.0)


def test_bar_choice_and_min_thickness():
    opt = copy.deepcopy(DEFAULTS)
    # DB10 = 0.785 cm2: 1.8 cm2/m needs s <= 43.6 cm, capped by s_max 20 cm -> 3.93 cm2/m
    nm, s, As = bars_per_m(1.8, opt, 20.0)
    assert (nm, s) == ("DB10", 20.0) and As == pytest.approx(BARS["DB10"][1] * 5)
    # 6 cm2/m: DB10 would need 13.0 -> 12.5 cm (>= s_min 10 cm)
    assert bars_per_m(6.0, opt, 20.0)[:2] == ("DB10", 12.5)
    # 9 cm2/m: DB10 @ 8.7 < s_min -> DB12 @ 12.5
    assert bars_per_m(9.0, opt, 20.0)[:2] == ("DB12", 12.5)
    assert min_thickness("two-way", 4.0, 18.0, 4000) == pytest.approx(10.0)
    assert min_thickness("two-way", 2.0, 8.0, 4000) == pytest.approx(9.0)
    assert min_thickness("one-way", 3.0, 0, 4000, 0) == pytest.approx(300 / 20 * (0.4 + 4000 / 7030))
    assert min_thickness("one-way", 3.0, 0, 4000, 2) == pytest.approx(300 / 28 * (0.4 + 4000 / 7030))
    assert min_thickness("cantilever", 1.5, 0, 4000) == pytest.approx(150 / 10 * (0.4 + 4000 / 7030))


@pytest.fixture(scope="module")
def building():
    m = generate({"x_spans": [5.0, 5.0], "y_spans": [4.0], "story_heights": [3.5], "standard": "TH"})
    return m, analyze(m)


def test_building_slabs_fem(building):
    m, res = building
    out = slab_design(m, None, res)
    assert out["fem"] and out["summary"]["n_not_covered"] == 0
    assert out["summary"]["n_panels"] == len(m["slabs"])
    assert sorted(sum((g["members"] for g in out["groups"]), [])) == sorted(s["id"] for s in m["slabs"])
    cases = set()
    for g in out["groups"]:
        assert g["source"] == "fem" and g["kind"] == "two-way"
        cases.add(g["coef"]["case"])
        # every flexure check: phi Mn from the chosen bars, recomputed here
        for c in g["checks"]:
            if c["id"].startswith("flexure"):
                rb = g["rebar"][c["id"][8] + "_" + c["id"][9:]]
                a = rb["As"] * g["fy"] / (0.85 * g["fc"] * 100)
                phiMn = PHI_B * rb["As"] * g["fy"] * (rb["d"] - a / 2) / 100 / KGF_PER_KN
                assert c["capacity"] == pytest.approx(phiMn)
                assert rb["As"] >= rb["As_req"] - 1e-9
        for k in ("S_bot", "L_bot"):
            assert g["rebar"][k]["As"] >= g["rebar"][k]["As_min"] - 1e-9
        # FEM and the hand check agree in order of magnitude for this regular frame
        short = next(c for c in g["comparison"] if c["dir"] == "short")
        assert 0.5 < short["pos_fem"] / short["pos_coef"] < 2.0
        assert "<svg" in g["figures"]["plan"] and "<svg" in g["figures"]["section"]
    # end panels: three discontinuous edges (case 4); inner panels: two (case 3)
    assert cases == {3, 4}


def test_tributary_falls_back_to_coefficients(building):
    m, _ = building
    m2 = copy.deepcopy(m)
    m2.setdefault("settings", {})["slab_model"] = "tributary"
    out = slab_design(m2)
    assert not out["fem"]
    for g in out["groups"]:
        assert g["source"] == "coefficient"
        assert any("ASSUMED" in f["text"] for f in g["flags"])
        # design moment = coefficient moment of the governing panel
        cf = g["coef"]
        short = cf["short"]
        assert g["rebar"]["S_bot"]["Mu"] == pytest.approx(short["pos"]["M"])


def test_options_and_api(building):
    m, res = building
    out = slab_design(m, {"grade": "SD30", "bars": ["DB12"], "cover": 0.025}, res)
    g = out["groups"][0]
    assert g["fy"] == 3000 and g["rebar"]["S_bot"]["bar"] == "DB12"
    assert g["rebar"]["S_bot"]["d"] == pytest.approx(18 - 2.5 - BARS["DB12"][0] / 2)
    with pytest.raises(ValueError):
        slab_design(m, {"strip": 1.5}, res)
    from fastapi.testclient import TestClient

    from structural.api import app
    r = TestClient(app).post("/api/design/slabs", json={"model": m, "options": {}})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["n"] == len(out["groups"])


def test_coefficient_rows_follow_edges_and_max_option(building):
    m, res = building
    out = slab_design(m, None, res)
    end = next(g for g in out["groups"] if g["coef"]["case"] == 4)
    # end panel: the short span has one continuous end (secondary beam) and one discontinuous end; the long span has two
    # discontinuous ends (outer beams), so no continuous-edge coefficient there
    short = next(c for c in end["comparison"] if c["dir"] == "short")
    long_ = next(c for c in end["comparison"] if c["dir"] == "long")
    assert short["neg_cont"] and short["neg_disc"] and long_["neg_cont"] is None and long_["neg_disc"]
    mx = slab_design(m, {"moments": "max"}, res)
    for g, gm in zip(out["groups"], mx["groups"]):
        assert gm["source"] == "max" and gm["comparison"] == g["comparison"]
        for c in gm["comparison"]:
            tag = "S" if c["dir"] == "short" else "L"
            assert gm["rebar"][f"{tag}_bot"]["Mu"] == pytest.approx(max(c["pos_fem"], c["pos_coef"]))
            negs = [c["neg_fem"]] + [c[k]["M"] for k in ("neg_cont", "neg_disc") if c[k]]
            assert gm["rebar"][f"{tag}_top"]["Mu"] == pytest.approx(max(negs))
    with pytest.raises(ValueError):
        slab_design(m, {"moments": "both"}, res)
