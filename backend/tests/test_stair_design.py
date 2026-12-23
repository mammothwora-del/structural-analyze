"""RC stair design: simply supported hand check, strip geometry, FEM strut action flag, options and API."""
import math

import pytest

from structural.analysis import analyze
from structural.house import generate_house
from structural.rc_design import KGF_PER_KN, PHI_B
from structural.stair_design import simply_supported, stair_design


def test_simply_supported_two_loads():
    # uniform load: R = wL/2, M = wL^2/8 at mid-span
    r = simply_supported(10.0, 10.0, 2.5, 4.0)
    assert r["R0"] == pytest.approx(20.0) and r["R1"] == pytest.approx(20.0)
    assert r["M"] == pytest.approx(10.0 * 16 / 8) and r["x"] == pytest.approx(2.0)
    # flight 15 kN/m2 on 2.5 m, landing 11 kN/m2 on 1.5 m: R1 = (15 x 2.5 x 1.25 + 11 x 1.5 x 3.25) / 4
    r = simply_supported(15.0, 11.0, 2.5, 4.0)
    R1 = (15 * 2.5 * 1.25 + 11 * 1.5 * 3.25) / 4
    R0 = 15 * 2.5 + 11 * 1.5 - R1
    assert r["R1"] == pytest.approx(R1) and r["R0"] == pytest.approx(R0)
    x = R0 / 15                                    # zero shear inside the flight
    assert r["x"] == pytest.approx(x) and r["M"] == pytest.approx(R0 * x - 15 * x * x / 2)
    # zero shear inside the landing when the landing is much heavier
    r = simply_supported(1.0, 30.0, 1.0, 4.0)
    assert r["x"] > 1.0
    M = r["R0"] * r["x"] - 1.0 * (r["x"] - 0.5) - 30.0 * (r["x"] - 1.0) ** 2 / 2
    assert r["M"] == pytest.approx(M)


@pytest.fixture(scope="module")
def house():
    m = generate_house({})
    return m, analyze(m)


def test_house_stair(house):
    m, res = house
    out = stair_design(m, None, res)
    assert out["summary"]["n_strips"] == 2 and out["summary"]["n_not_covered"] == 0
    g = out["groups"][0]
    st = m["stairs"][0]
    G = g["geometry"]
    assert G["Lf"] == pytest.approx(st["flight_run"]) and G["Ld"] == pytest.approx(st["landing"])
    assert G["width"] == pytest.approx(st["width"]) and G["angle"] == pytest.approx(st["angle"], abs=0.05)
    assert set(g["variants"]) == {"up", "down"}
    # hand loads per plan area: waist / cos + steps and finishes + live load, factored
    th = math.radians(G["angle"])
    c = g["comparison"]
    t = g["t"]
    assert c["wf"] > c["wl"] > 0
    assert c["wf"] - c["wl"] > 1.4 * 25 * t * (1 / math.cos(th) - 1)       # at least the extra waist weight
    # default "max": the bottom bars carry the larger of FEM and hand moments; the FEM flight works partly as a strut
    assert g["source"] == "max"
    assert g["rebar"]["bot"]["Mu"] == pytest.approx(max(c["M_hand"], c["M_fem"]))
    assert c["N_fem"] > 0 and c["M_fem"] < c["M_hand"]
    assert any("strut" in f["text"] for f in g["flags"])
    fx = next(k for k in g["checks"] if k["id"] == "flexure_bot")
    rb = g["rebar"]["bot"]
    a = rb["As"] * g["fy"] / (0.85 * g["fc"] * 100)
    assert fx["capacity"] == pytest.approx(PHI_B * rb["As"] * g["fy"] * (rb["d"] - a / 2) / 100 / KGF_PER_KN)
    # the ACI table minimum of a 3.8 m clear span (simply supported one-way slab) is 18.4 cm: the default 20 cm waist passes
    th_chk = next(k for k in g["checks"] if k["id"] == "thickness")
    assert th_chk["demand"] == pytest.approx(380 / 20 * (0.4 + 4000 / 7030), rel=1e-3) and th_chk["ratio"] == pytest.approx(18.41 / 20, rel=1e-3)
    assert "<svg" in g["figures"]["up"] and "<svg" in g["figures"]["down"]


def test_thin_waist_fails():
    m = generate_house({"stair_thickness": 0.15})
    g = stair_design(m)["groups"][0]
    assert g["status"] == "fail" and next(k for k in g["checks"] if k["id"] == "thickness")["ratio"] == pytest.approx(18.41 / 15, rel=1e-3)


def test_fem_option_and_api(house):
    m, res = house
    out = stair_design(m, {"moments": "fem"}, res)
    g = out["groups"][0]
    assert g["source"] == "fem" and g["rebar"]["bot"]["Mu"] == pytest.approx(g["comparison"]["M_fem"])
    assert any(f["level"] == "warn" and "strut" in f["text"] for f in g["flags"])
    with pytest.raises(ValueError):
        stair_design(m, {"moments": "x"}, res)
    m2 = dict(m, slabs=[s for s in m["slabs"] if s.get("role") not in ("stair", "landing")])
    assert stair_design(m2, None, res)["summary"]["n"] == 0
    from fastapi.testclient import TestClient

    from structural.api import app
    r = TestClient(app).post("/api/design/stairs", json={"model": m, "options": {"bars": ["DB12"]}})
    assert r.status_code == 200
    assert r.json()["groups"][0]["rebar"]["bot"]["bar"] == "DB12"
