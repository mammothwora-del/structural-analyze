"""Connection checks (connections.py): base plates with J-bolts and truss-to-column joints."""
import math

import pytest
from fastapi.testclient import TestClient

from structural.api import app
from structural.connections import (_dg1_axis, _ase, _weld_rect, check_base_plate, connection_checks, connection_inputs,
                                    k3_t_axial, min_fillet)
from structural.structures import generate_warehouse

COL = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.0045, "material": "SS400", "name": "SHS 150x150x4.5"}
MAT = {"kind": "steel", "fy": 245.0, "E": 200000.0}


def bp(**kw):
    m = {"connections": {"base_plate": kw}}
    return connection_inputs(m)["base_plate"]


def test_dg1_large_moment_satisfies_equilibrium():
    """Rectangular stress block: vertical and moment equilibrium about the tension rods (DG1 3.4)."""
    Pu, Mu, N, B, f, fp = 50e3, 30e6, 400.0, 400.0, 150.0, 10.0
    r = _dg1_axis(Pu, Mu, N, B, 100.0, f, 80.0, fp, 245.0)
    assert r["case"] == "large moment"
    q, Y, T = fp * B, r["Y"], r["T_row"]
    assert q * Y == pytest.approx(Pu + T)
    assert q * Y * (f + N / 2 - Y / 2) == pytest.approx(Pu * (Mu / Pu + f))
    assert r["tp_t"] == pytest.approx(2.11 * math.sqrt(T * 80.0 / (B * 245.0)))


def test_dg1_axial_and_small_moment():
    r = _dg1_axis(200e3, 0.0, 300.0, 300.0, 80.0, 110.0, 40.0, 20.0, 245.0)
    assert r["case"] == "small moment" and r["T_row"] == 0
    fp = 200e3 / (300 * 300)
    assert r["fp"] == pytest.approx(fp) and r["bear"] == pytest.approx(fp / 20.0)
    assert r["tp_c"] == pytest.approx(1.5 * 80 * math.sqrt(fp / 245))
    up = _dg1_axis(-40e3, 4e6, 300.0, 300.0, 80.0, 110.0, 40.0, 20.0, 245.0)     # uplift + moment
    assert up["case"] == "uplift" and up["T_row"] == pytest.approx(20e3 + 4e6 / 220)


def test_anchor_formulas_against_aci():
    b = bp(bolt_d=0.020, eh=0.080, fc=24.0, hef=0.30)
    sup = {"node": "N", "footing": {"B": 1.5, "L": 1.5, "t": 0.5}}
    r = check_base_plate(sup, COL, MAT, [("U", [0, 0, -20.0, 0, 0, 0])], b)    # 20 kN uplift, 4 rods
    c = {x["name"]: x for x in r["checks"]}
    assert c["J-bolt steel tension"]["demand"] == pytest.approx(5.0)
    assert c["J-bolt steel tension"]["capacity"] == pytest.approx(0.75 * _ase(20) * 400 / 1000)
    assert _ase(20) == pytest.approx(244.8, abs=0.5)                                   # M20 stress area
    assert c["J-bolt hook pullout"]["capacity"] == pytest.approx(0.70 * 0.9 * 24 * 80 * 20 / 1000)
    Nb = 10 * math.sqrt(24) * 300 ** 1.5
    ANc = (450 + 220 + 450) * (450 + 220 + 450)                                        # edges (1500-220)/2 = 640 > 1.5 hef
    assert c["Concrete breakout, tension"]["demand"] == pytest.approx(20e3 / (0.70 * ANc / (9 * 300 ** 2) * Nb))
    assert "Concrete bearing" not in c
    assert r["flags"] == []


def test_hook_too_short_and_embedment_too_deep_are_flagged():
    sup = {"node": "N", "footing": {"B": 1.5, "L": 1.5, "t": 0.5}}
    r = check_base_plate(sup, COL, MAT, [("U", [0, 0, 10.0, 0, 0, 0])], bp(eh=0.04, hef=0.48))
    txt = " ".join(f["text"] for f in r["flags"] if f["level"] == "error")
    assert "hook length" in txt and "embedment" in txt


def test_weld_rectangle():
    f = _weld_rect(100e3, 0, 0, 0, 0, 150, 150)
    assert f == pytest.approx(100e3 / 600)
    f2 = _weld_rect(0, 0, 0, 10e6, 0, 150, 150)
    assert f2 == pytest.approx(10e6 / (150 * 150 + 150 ** 2 / 3))
    assert min_fillet(4.5) == 3 and min_fillet(12) == 5 and min_fillet(20) == 8


def test_k3_plastification_and_limits():
    main, branch = (200.0, 200.0, 6.0), (100.0, 100.0, 4.0)
    ks, fl = k3_t_axial(50e3, main, branch, 245, 400, 245, 200000, U=0.0)
    assert fl == []
    beta, eta = 0.5, 0.5
    rn = 245 * 6 ** 2 * (2 * eta / (1 - beta) + 4 / math.sqrt(1 - beta))
    assert ks[0][0] == "Main wall plastification" and ks[0][3] == pytest.approx(rn)
    ks_c, _ = k3_t_axial(-50e3, main, branch, 245, 400, 245, 200000, U=0.5)    # compression: Qf = 1.3 - 0.4 U / beta
    assert ks_c[0][3] == pytest.approx(rn * (1.3 - 0.4 * 0.5 / 0.5))
    _, fl2 = k3_t_axial(10e3, (150.0, 150.0, 4.5), (200.0, 200.0, 8.0), 245, 400, 245, 200000, U=0)
    assert any("beta" in f["text"] for f in fl2)
    ks3, _ = k3_t_axial(-50e3, (150.0, 150.0, 6.0), (150.0, 150.0, 6.0), 245, 400, 245, 200000, U=0)
    names = [k[0] for k in ks3]
    assert "Main sidewall local yielding" in names and "Main sidewall local crippling" in names
    side = next(k for k in ks3 if k[0] == "Main sidewall local yielding")
    assert side[3] == pytest.approx(2 * 245 * 6 * (5 * 9 + 150))           # beta = 1: k = 1.5 t, lb = Hb


def test_warehouse_every_support_and_column_top_is_checked():
    m = generate_warehouse({"roof": "pitched", "standard": "TH",
                            "column": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006, "material": "SS400"}})
    r = connection_checks(m)
    assert len(r["base_plates"]) == len(m["supports"])
    for b in r["base_plates"]:
        assert b["status"] in ("ok", "fail", "not_covered")
        names = {c["name"] for c in b["checks"]}
        assert {"Plate bending (thickness)", "Weld column to plate"} <= names
        assert all(c["combo"] in r["combinations"] for c in b["checks"])
    assert r["joints"] and all(j["kind"] in ("side", "cap") for j in r["joints"])
    assert r["summary"]["base_plates"]["n"] == len(m["supports"])
    # a thicker plate never needs more than the thinner one
    m2 = {**m, "connections": {"base_plate": {"t": 0.03}}}
    r2 = connection_checks(m2)
    for a, b in zip(r["base_plates"], r2["base_plates"]):
        ta = next(c for c in a["checks"] if c["name"] == "Plate bending (thickness)")
        tb = next(c for c in b["checks"] if c["name"] == "Plate bending (thickness)")
        assert tb["ratio"] <= ta["ratio"] + 1e-12 and tb["capacity"] == 30


def test_non_box_column_is_not_covered():
    m = generate_warehouse({"roof": "portal", "standard": "TH"})          # H columns
    r = connection_checks(m)
    assert all(b["status"] == "not_covered" for b in r["base_plates"])


def test_invalid_input_and_api():
    with pytest.raises(ValueError):
        connection_inputs({"connections": {"base_plate": {"gx": 0.5, "Bx": 0.3}}})
    with pytest.raises(ValueError):
        connection_inputs({"connections": {"base_plate": {"nx": 1}}})
    c = TestClient(app)
    m = generate_warehouse({"roof": "mono", "standard": "TH",
                            "column": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.0045, "material": "SS400"}})
    r = c.post("/api/design/connections", json={"model": m})
    assert r.status_code == 200 and r.json()["base_plates"]
    bad = c.post("/api/design/connections", json={"model": {**m, "connections": {"base_plate": {"t": -1}}}})
    assert bad.status_code == 400
