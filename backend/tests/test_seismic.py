"""Seismic loads, equivalent static method (seismic.py): formulas, weights, totals, eccentricity, period, drift, combinations."""
import math

import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.generator import generate
from structural.seismic import (design_category, design_sa, generate_seismic, k_exponent, node_weights, site_factors, spectrum_sa)

SMALL = {"standard": "TH", "x_spans": [5.0, 5.0], "y_spans": [4.0], "story_heights": [3.5, 3.0], "slab_model": "tributary", "secondary_beams": "none"}


def _small(**kw):
    return generate({**SMALL, **kw})


def test_site_factors_match_the_published_chiang_mai_values():
    # NCCE26 paper STR16 (Chiang Mai, site class D): Ss 0.963, S1 0.248 -> Fa 1.118, Fv 1.904
    Fa, Fv = site_factors(0.963, 0.248, "D")
    assert Fa == pytest.approx(1.118, abs=0.005)
    assert Fv == pytest.approx(1.904, abs=0.001)
    # its S_DS 0.842 and S_D1 0.370 are 2/3 Fa Ss and 2/3 Fv S1 raised for 2.5 % damping (divided by 0.85)
    assert 2 / 3 * Fa * 0.963 / 0.85 == pytest.approx(0.842, rel=0.01)
    assert 2 / 3 * Fv * 0.248 / 0.85 == pytest.approx(0.370, rel=0.01)
    with pytest.raises(ValueError):
        site_factors(0.5, 0.2, "F")


def test_spectrum_shapes_k_and_category():
    assert design_sa(0.1, 0.6, 0.3) == design_sa(0.5, 0.6, 0.3) == 0.6
    assert design_sa(1.0, 0.6, 0.3) == pytest.approx(0.3)
    assert design_sa(2.0, 0.6, 0.3) == pytest.approx(0.15)
    assert design_sa(0.6, 0.2, 0.3) == pytest.approx(0.25) and design_sa(2.0, 0.2, 0.3) == pytest.approx(0.15)
    pts = [(0.0, 0.1), (0.5, 0.2), (1.0, 0.25), (2.0, 0.2)]
    assert spectrum_sa(0.75, pts) == pytest.approx(0.225) and spectrum_sa(4.0, pts) == pytest.approx(0.1)
    assert [k_exponent(t) for t in (0.3, 0.5, 1.5, 2.5, 4.0)] == [1.0, 1.0, 1.5, 2.0, 2.0]
    assert [design_category(s, d, 1.0) for s, d in ((0.1, 0.05), (0.2, 0.05), (0.2, 0.15), (0.4, 0.1), (0.6, 0.1))] == list("ABCCD")


def test_weights_add_up_to_the_applied_dead_load():
    for m in (_small(), generate({"standard": "TH", "x_spans": [5.0], "y_spans": [4.0], "story_heights": [3.5], "mesh_size": 1.5})):
        r = analyze(m)
        dead = -sum(r["cases"][c]["equilibrium"]["applied"][2] for c in ("DL", "SDL"))
        live = -r["cases"]["LL"]["equilibrium"]["applied"][2]
        assert sum(node_weights(m).values()) == pytest.approx(dead, rel=1e-6)
        assert sum(node_weights(m, 0.25).values()) == pytest.approx(dead + 0.25 * live, rel=1e-6)


def test_base_shear_storey_forces_and_reactions_by_hand():
    m = _small()
    out = generate_seismic(m, {"Ss": 0.6, "S1": 0.15, "site_class": "D", "system": "rc_imrf", "I": 1.25, "torsion": False})
    s = out["summary"]
    Fa, Fv = 1.4 - 0.4 * 0.2, 2.4 - 0.5 * 0.4            # interpolated between the table columns
    SDS = 2 / 3 * Fa * 0.6
    assert (s["Fa"], s["Fv"], s["SDS"]) == pytest.approx((Fa, Fv, SDS))
    T = 0.02 * 6.5
    Cs = SDS * 1.25 / 5
    d = s["dirs"][0]
    assert (d["T"], d["Cs"], d["k"]) == pytest.approx((T, Cs, 1.0))
    # storey weights by hand: slab + SDL (10 x 4 m), beams 2x10 + 3x4 m of 0.3 x 0.6, columns 6 of 0.4 x 0.4 (half up, half down)
    g = 25.0
    floor = 40 * (0.18 * g + 1.5) + (20 + 12) * 0.18 * g
    col = 6 * 0.16 * g
    w1, w2 = floor + col * (3.5 + 3.0) / 2, floor + col * 3.0 / 2
    assert [x["W"] for x in s["storeys"]] == pytest.approx([w1, w2], rel=1e-6)
    assert s["W"] == pytest.approx(w1 + w2, rel=1e-6)
    V = Cs * (w1 + w2)
    f2 = V * w2 * 6.5 / (w1 * 3.5 + w2 * 6.5)
    assert d["F"] == pytest.approx([V - f2, f2], rel=1e-6)
    r = analyze(out["model"])
    for cid, ax in (("EX", 0), ("EY", 1)):
        assert r["cases"][cid]["equilibrium"]["reactions"][ax] == pytest.approx(-V, rel=1e-5)


def test_floor_of_one_percent_and_period_cap():
    s = generate_seismic(_small(), {"Ss": 0.02, "S1": 0.01, "period": 3.0})["summary"]
    assert s["dirs"][0]["Cs"] == 0.01 and s["category"] == "A"
    assert s["dirs"][0]["T"] == pytest.approx(1.5 * 0.13)


def test_accidental_eccentricity_moves_the_resultant_by_five_percent():
    m = _small()
    out = generate_seismic(m, {"Ss": 0.6, "S1": 0.15})
    xyz = {n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}
    top = max(p[2] for p in xyz.values())
    for cid, ax, width in (("EX1", 0, 4.0), ("EX2", 0, -4.0), ("EY1", 1, 10.0), ("EY2", 1, -10.0)):
        fs = [(l["values"][ax], xyz[l["node"]][1 - ax]) for l in out["model"]["loads"] if l["case"] == cid and xyz[l["node"]][2] == top]
        F = sum(f for f, _ in fs)
        assert sum(f * p for f, p in fs) / F - abs(width) / 2 == pytest.approx(0.05 * width)
        assert min(f for f, _ in fs) > 0


def test_model_period_equals_the_single_mass_formula():
    """A light portal with one heavy storey: Rayleigh's T must be 2π √(W / (g k))."""
    m = _small(x_spans=[5.0], story_heights=[3.0], sdl=30.0)
    s = generate_seismic(m, {"Ss": 0.6, "S1": 0.15, "period": "analysis", "torsion": False, "system": "rc_imrf", "drift_stiffness": 1.0})["summary"]
    d = s["dirs"][0]
    r = analyze({**m, "load_cases": [{"id": "U", "name": "U", "type": "seismic"}], "combinations": [],
                 "loads": [{"case": "U", "kind": "nodal", "node": n["id"], "values": [25.0, 0, 0, 0, 0, 0]} for n in m["nodes"] if n["z"] > 0]})
    disp = [v[0] for n, v in r["cases"]["U"]["displacements"].items() if abs(v[0]) > 1e-9]
    k = 100.0 / (sum(disp) / len(disp))
    assert d["T_model"] == pytest.approx(2 * math.pi * math.sqrt(s["W"] / (9.80665 * k)), rel=0.005)
    # drift: the elastic storey displacement × Cd / I
    top = next(x for x in s["drift"] if x["dir"] == "X")
    assert top["elastic"] == pytest.approx(d["V"] / k, rel=0.005)
    assert top["drift"] == pytest.approx(4.5 * top["elastic"])
    assert top["util"] == pytest.approx(top["drift"] / 3.0 / 0.020)


def test_combinations_signs_vertical_term_and_replacement():
    m = _small()
    a = generate_seismic(m, {"Ss": 0.6, "S1": 0.15})
    combos = {c["id"]: c["factors"] for c in a["model"]["combinations"] if any(k.startswith("E") for k in c["factors"])}
    assert len(combos) == 2 * 4 * 2 == a["summary"]["n_combinations"]
    v = 0.2 * a["summary"]["SDS"]
    assert combos["TH4+EX1"] == pytest.approx({"DL": 1.2 + v, "SDL": 1.2 + v, "LL": 1.0, "EX1": 1.0}, abs=1e-4)
    assert combos["TH5-EY2"] == pytest.approx({"DL": 0.9 - v, "SDL": 0.9 - v, "EY2": -1.0}, abs=1e-4)
    assert a["summary"]["removed_cases"] == ["EX"]
    assert not [l for l in a["model"]["loads"] if l["case"] == "EX"]
    b = generate_seismic(a["model"], {"Ss": 0.6, "S1": 0.15, "torsion": False, "orthogonal": True, "vertical": False})["model"]
    assert [c["id"] for c in b["load_cases"] if c["type"] == "seismic"] == ["EX", "EY"]
    f = {c["id"]: c["factors"] for c in b["combinations"]}
    assert f["TH4+EXn"] == {"DL": 1.2, "SDL": 1.2, "LL": 1.0, "EX": 1.0, "EY": -0.3}
    assert sum(1 for c in b["combinations"] if "EX" in c["factors"]) == 16


@pytest.mark.parametrize("p", [{"type": "warehouse", "standard": "TH"}, {"type": "house", "mesh_size": 1.5}])
def test_other_structures(p):
    out = generate_seismic(generate(p), {"mode": "spectrum", "spectrum": [[0, 0.1], [0.5, 0.2], [2, 0.2], [4, 0.05]]})
    s = out["summary"]
    assert s["W"] > 0 and all(x["h"] > 0 for x in s["storeys"])
    r = analyze(out["model"])
    assert r["cases"]["EX1"]["equilibrium"]["reactions"][0] == pytest.approx(-s["dirs"][0]["V"], rel=1e-4)


def test_api_and_input_errors():
    c = TestClient(app)
    r = c.post("/api/loads/seismic", json={"model": _small(), "params": {"Ss": 0.6, "S1": 0.15}})
    assert r.status_code == 200 and r.json()["summary"]["cases"] == ["EX1", "EX2", "EY1", "EY2"]
    for bad in ({}, {"Ss": 96, "S1": 0.2}, {"mode": "spectrum", "spectrum": [[0, 0.1]]}, {"Ss": 0.5, "S1": 0.2, "system": "x"}, {"Ss": 0.5, "S1": 0.2, "site_class": "F"}):
        assert c.post("/api/loads/seismic", json={"model": _small(), "params": bad}).status_code == 400
    assert "rc_imrf" in c.get("/api/loads/seismic/systems").json()


def test_house_ground_is_the_ground_beam_level_and_the_calc_sheet_shows_the_forces():
    from structural.calcsheet import build_calcsheet
    m = generate({"type": "house", "mesh_size": 1.5})
    out = generate_seismic(m, {"Ss": 0.6, "S1": 0.15})
    assert out["summary"]["params"]["ground_z"] == pytest.approx(m["generator"]["footing_depth"])
    doc = build_calcsheet(generate_seismic(_small(), {"Ss": 0.6, "S1": 0.15})["model"], sheets="none")
    assert "วิธีแรงสถิตเทียบเท่า" in doc and "0.0" in doc
