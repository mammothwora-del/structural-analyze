"""RC footing design (footing_design.py): hand calculations for spread footings and pile caps."""
import math

import numpy as np
import pytest

from structural.analysis import analyze
from structural.footing_design import (_cap_demands, _frac, _pile_b0, _Pressure, _spread_demands, _vc2, choose_bars,
                                       design_foundations, footing_design, ld_compression, ld_hook, ld_straight)
from structural.generator import generate
from structural.rc_design import BARS, KGF_PER_KN
from structural.structures import generate_warehouse

COL = {"c1": 0.4, "c2": 0.4, "fx": 0.2, "fy": 0.2}


def test_full_contact_pressure_is_linear_and_balances_the_load():
    p = _Pressure(2.0, 1.5, 300.0, 10.0, 20.0)
    assert not p.partial
    assert p.force(-1, 1, -0.75, 0.75) == pytest.approx(300.0)
    assert p.moment(-1, 1, -0.75, 0.75, 0.0) == pytest.approx(20.0)                  # int q x = Mby
    assert p.moment(-0.75, 0.75, -1, 1, 0.0, "y") == pytest.approx(-10.0)            # int q y = -Mbx
    assert p.qmax == pytest.approx(300 / 3 + 20 / (1.5 * 8 / 12) + 10 / (2 * 1.5 ** 3 / 12 / 0.75))


def test_partial_contact_matches_the_triangular_closed_form():
    # e = 0.6 m > B/6: q max = 2 N / (3 L (B/2 - e)), contact length 3 (B/2 - e)
    B, L, N, e = 2.0, 1.5, 100.0, 0.6
    p = _Pressure(B, L, N, 0.0, N * e)
    assert p.partial and p.ok
    assert p.qmax == pytest.approx(2 * N / (3 * L * (B / 2 - e)), rel=0.02)
    assert p.contact == pytest.approx(3 * (B / 2 - e) / B, abs=0.01)
    assert p.force(-1, 1, -0.75, 0.75) == pytest.approx(N, rel=1e-4)
    assert p.moment(-1, 1, -0.75, 0.75, 0.0) == pytest.approx(N * e, rel=1e-4)
    assert not _Pressure(B, L, N, 0.0, N * 1.1).ok                                   # resultant outside: overturning


def test_spread_footing_hand_calc():
    # 2.0 x 2.0 x 0.5 m footing, 0.4 x 0.4 column, Pu = 500 kN centred: net qu = 125 kN/m2 (weight cancels)
    w = 1.4 * 24 * 0.5
    d = (0.42, 0.40, 0.41)
    dm = _spread_demands(2.0, 2.0, 0.5, COL, d, np.array([0, 0, 500.0, 0, 0, 0]), w)
    assert dm["MuX"] == pytest.approx(125 * 2.0 * 0.8 ** 2 / 2)                       # 80 kN m at the column face
    assert dm["MuY"] == pytest.approx(80.0)
    assert dm["VuX"] == pytest.approx(125 * 2.0 * (1.0 - 0.2 - 0.42))
    assert dm["VuY"] == pytest.approx(125 * 2.0 * (1.0 - 0.2 - 0.40))
    assert dm["Vp"] == pytest.approx(500 - 125 * (0.4 + 0.41) ** 2)
    # a column moment raises the flexure on one side: q = P/A + M x / Iy
    dm2 = _spread_demands(2.0, 2.0, 0.5, COL, d, np.array([0, 0, 500.0, 0, -60.0, 0]), w)
    Iy = 2.0 * 2.0 ** 3 / 12
    gx = 60 / Iy
    q_face, q_edge = 125 + gx * 0.2, 125 + gx * 1.0
    M = 2.0 * (q_face * 0.8 ** 2 / 2 + (q_edge - q_face) * 0.8 ** 2 / 3)
    assert dm2["MuX"] == pytest.approx(M)


def test_pile_cap_hand_calc():
    # 4 piles at 0.75 m under a 1.2 x 1.2 x 0.4 cap, 0.2 m column, Pu = 400 kN: 100 kN per pile without the cap weight
    col = {"c1": 0.2, "c2": 0.2, "fx": 0.1, "fy": 0.1}
    lay = [(-0.375, -0.375), (0.375, -0.375), (0.375, 0.375), (-0.375, 0.375)]
    dm = _cap_demands(1.2, 1.2, 0.4, col, (0.32, 0.31, 0.315), np.array([0, 0, 400.0, 0, 0, 0]), lay, 0.25, 0.0)
    assert dm["piles"] == pytest.approx([100.0] * 4)
    assert dm["MuX"] == pytest.approx(2 * 100 * (0.375 - 0.1))
    # one-way shear at d: section at 0.1 + 0.32 = 0.42, pile centre 0.045 inside it -> 15.5.4 share 0.5 - 0.045/0.25
    assert dm["VuX"] == pytest.approx(2 * 100 * (0.5 - 0.045 / 0.25))
    # with the factored cap weight: piles carry it, and it is deducted again at the section
    w = 1.4 * 24 * 0.4
    dmw = _cap_demands(1.2, 1.2, 0.4, col, (0.32, 0.31, 0.315), np.array([0, 0, 400.0, 0, 0, 0]), lay, 0.25, w)
    Pi = 100 + w * 1.44 / 4
    assert dmw["piles"][0] == pytest.approx(Pi)
    assert dmw["MuX"] == pytest.approx(2 * Pi * 0.275 - w * 1.2 * 0.5 ** 2 / 2)
    assert _frac(0.2, 0.25) == 1.0 and _frac(-0.2, 0.25) == 0.0 and _frac(0.0, 0.25) == 0.5


def test_code_formulas_in_ksc():
    fc, fy = 240.0, 4000.0
    r = math.sqrt(fc)
    assert ld_straight("DB16", fc, fy) == pytest.approx(0.1509 * fy / r * 1.6)        # 62.3 cm
    assert ld_straight("DB25", fc, fy) == pytest.approx(0.1886 * fy / r * 2.5)
    assert ld_hook("DB16", fc, fy) == pytest.approx(0.0754 * fy * 1.6 / r)            # 31.2 cm
    assert ld_hook("DB12", 400, 2400) == pytest.approx(15.0)                          # 15 cm floor
    assert ld_compression("DB20", fc, fy) == pytest.approx(0.0754 * fy * 2.0 / r)
    assert _vc2(fc, 1.0, 40, 400, 40) == pytest.approx(1.06 * r)
    assert _vc2(fc, 4.0, 40, 400, 40) == pytest.approx(0.53 * 1.5 * r)
    # corner pile: two sides from the cap edges to the critical section
    b0, a_s, kind = _pile_b0(37.5, 37.5, 120, 120, 25, 31)
    assert kind == "corner" and a_s == 20 and b0 == pytest.approx(2 * (22.5 + 28))


def test_bar_choice():
    opt = {"bars": ["DB12", "DB16", "DB20"], "s_min": 0.10}
    nm, n, s, As = choose_bars(8.64, 120, 105, opt, 30)
    assert (nm, n) == ("DB12", 8) and s == pytest.approx(15.0) and As >= 8.64
    nm, n, s, As = choose_bars(21.6, 200, 185, opt, 30)            # DB12 would need < 10 cm: next size
    assert nm == "DB16" and As >= 21.6 and s >= 10


def rc_building():
    return generate({"x_spans": [5.0, 5.0], "y_spans": [4.0], "story_heights": [3.5], "standard": "TH"})


def test_rc_building_design_is_consistent():
    m = rc_building()
    res = analyze(m)
    out = design_foundations(m, {"type": "spread"}, results=res)
    assert out["type"] == "spread" and out["groups"]
    assert out["summary"]["n_footings"] == len([s for s in m["supports"] if s.get("footing")])
    for g in out["groups"]:
        assert g["status"] in ("ok", "fail", "not_covered")
        for ax in ("x", "y"):
            rb = g["rebar"][ax]
            c = next(c for c in g["checks"] if c["id"] == f"flexure_{ax}")
            As, b, d = rb["As_prov"], rb["width"], rb["d"]
            a = As * g["fy"] / (0.85 * g["fc"] * b)
            assert c["capacity"] == pytest.approx(0.9 * As * g["fy"] * (d - a / 2) / 100 / KGF_PER_KN)
            assert rb["As_prov"] == pytest.approx(rb["n"] * BARS[rb["bar"]][1])
            assert rb["As_prov"] >= rb["As_design"] - 1e-6
        assert {"flexure_x", "shear_x", "anchorage_x", "depth", "bearing"} <= {c["id"] for c in g["checks"]}
        assert g["figures"]["plan"].startswith("<svg") and "SECTION A-A" in g["figures"]["section"]
    caps = footing_design(m, {"type": "piles"}, results=res)
    assert caps["type"] == "piles"
    assert any(c["id"] == "punching_pile" for c in caps["groups"][0]["checks"])


def test_steel_columns_partial_contact_and_overturning():
    m = generate_warehouse({"roof": "mono", "standard": "TH",
                            "column": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.0045, "material": "SS400"}})
    res = analyze(m)
    out = footing_design(m, {"type": "spread"}, results=res)
    g = out["groups"][0]
    assert g["column"]["kind"] == "steel"
    ids = {c["id"] for c in g["checks"]}
    assert "overturning" in ids and "bearing" not in ids                # base plate bearing is in Connections
    assert any("steel column" in f["text"] for f in g["flags"])


def test_api_endpoint():
    from fastapi.testclient import TestClient

    from structural.api import app
    m = rc_building()
    r = TestClient(app).post("/api/design/foundations", json={"model": m, "options": {"type": "piles", "cover": 0.075}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["groups"][0]["rebar"]["x"]["bar"].startswith("DB")
    r = TestClient(app).post("/api/design/foundations", json={"model": m, "options": {"type": "raft"}})
    assert r.status_code == 400
