"""Seismic loads, equivalent static method (seismic.py): formulas, weights, totals, eccentricity, period, drift, combinations."""
import math

import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.generator import generate
from structural.sections import MATERIALS
from structural.check_all import check_all
from structural.seismic import (BASIN, SYSTEMS, _displacements, basin_sa, cracked_model, design_category, design_sa, generate_seismic, hazard_table, k_exponent,
                                node_weights, recheck, site_factors, spectrum_sa)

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
    a = generate_seismic(m, {"Ss": 0.4, "S1": 0.12})
    combos = {c["id"]: c["factors"] for c in a["model"]["combinations"] if any(k.startswith("E") for k in c["factors"])}
    assert len(combos) == 2 * 4 * 2 == a["summary"]["n_combinations"]
    # DPT 1301/1302-61 cl. 2.5.2: 0.75(1.4D + 1.7L) + 1.0E and 0.9D + 1.0E, no vertical term
    assert a["summary"]["category"] == "C"
    assert combos["TH4+EX1"] == pytest.approx({"DL": 1.05, "SDL": 1.05, "LL": 1.275, "EX1": 1.0})
    assert combos["TH5-EY2"] == pytest.approx({"DL": 0.9, "SDL": 0.9, "EY2": -1.0})
    assert a["summary"]["removed_cases"] == ["EX"]
    assert not [l for l in a["model"]["loads"] if l["case"] == "EX"]
    b = generate_seismic(a["model"], {"Ss": 0.4, "S1": 0.12, "torsion": False, "orthogonal": True, "vertical": True})
    v, b = 0.2 * b["summary"]["SDS"], b["model"]
    assert [c["id"] for c in b["load_cases"] if c["type"] == "seismic"] == ["EX", "EY"]
    f = {c["id"]: c["factors"] for c in b["combinations"]}
    assert f["TH4+EXn"] == pytest.approx({"DL": 1.05 + v, "SDL": 1.05 + v, "LL": 1.275, "EX": 1.0, "EY": -0.3}, abs=1e-4)
    assert f["TH5+EXn"] == pytest.approx({"DL": 0.9 - v, "SDL": 0.9 - v, "EX": 1.0, "EY": -0.3}, abs=1e-4)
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


# ---------------------------------------------------------------- rules of DPT 1301/1302-61 (values read from the standard)
def test_hazard_table_covers_every_province():
    h = hazard_table()
    D, B = h["districts"], h["basin"]
    assert sum(map(len, D.values())) == 816 and len(set(D) | set(B)) == 77
    assert not [(p, a) for p in B for a in B[p] if a in D.get(p, {})]
    assert all(0.02 < s < 1.1 and 0.01 < o < 0.34 for v in D.values() for s, o in v.values())
    # spot checks against the printed table; Mueang Chiang Mai is also the example of the NCCE26 paper
    for p, a, v in (("เชียงใหม่", "เมืองเชียงใหม่", [0.963, 0.248]), ("กระบี่", "เกาะลันตา", [0.143, 0.089]), ("กำแพงเพชร", "โกสัมพีนคร", [0.469, 0.133]),
                    ("เชียงราย", "ดอยหลวง", [1.015, 0.329]), ("กาญจนบุรี", "เมืองกาญจนบุรี", [0.642, 0.241]), ("ขอนแก่น", "น้ำพอง", [0.064, 0.032])):
        assert D[p][a] == v
    assert B["กรุงเทพมหานคร"] == {"ทั้งจังหวัด": 5} and B["ชลบุรี"]["พานทอง"] == 10 and B["นครนายก"]["องครักษ์"] == 9


def test_system_table_and_category_rules():
    assert SYSTEMS["rc_omrf"][1:4] == (3.0, 3.0, 2.5) and SYSTEMS["rc_omrf"][5] == "ynn"
    assert SYSTEMS["rc_imrf"][1:4] == (5.0, 3.0, 4.5) and SYSTEMS["rc_imrf"][5:] == ("yy*", 40.0)
    assert SYSTEMS["steel_ocbf"][1:4] == (3.5, 2.0, 3.5) and SYSTEMS["steel_ocbf"][5] == "yyn"
    # S_DS 0.30 (ข) and S_D1 0.15 (ค), Ts = 0.5 s: only the first table below 0.8 Ts
    assert design_category(0.30, 0.15, 1.0) == "C" and design_category(0.30, 0.15, 1.0, 0.39) == "B" and design_category(0.30, 0.15, 1.0, 0.41) == "C"
    # Bangkok basin, zone 1: S_DS 0.360 (ค), S_D1 0.181 (ค); zone 10: 0.179 (ข), 0.049 (ก)
    assert design_category(0.179, 0.049, 1.0, 0.5, basin=True) == "B" and design_category(0.179, 0.049, 1.0, 0.51, basin=True) == "A"
    assert design_category(0.30, 0.15, 1.5) == "D"


def test_damping_of_steel_and_high_concrete():
    P = {"Ss": 0.963, "S1": 0.248, "torsion": False}
    rc, st = (generate_seismic(_small(), {**P, "system": k})["summary"] for k in ("rc_smrf", "steel_smrf"))
    assert rc["damping"] == 5 and st["damping"] == 2.5
    assert st["dirs"][0]["Sa"] == pytest.approx(rc["dirs"][0]["Sa"] / 0.85)          # T is on the flat part for both
    assert st["dirs"][0]["Sa"] == pytest.approx(0.842, rel=0.01)                      # the published value of the paper
    assert st["SDS"] == rc["SDS"] and st["category"] == rc["category"] == "D"         # the category uses 5 %
    assert generate_seismic(_small(), {**P, "system": "steel_smrf", "damping": 5})["summary"]["dirs"][0]["Sa"] == pytest.approx(rc["dirs"][0]["Sa"])
    high = generate_seismic(_small(story_heights=[21.0, 21.0, 21.0]), P)["summary"]
    assert high["H"] == pytest.approx(63.0) and high["damping"] == 2.5


def test_bangkok_basin_spectrum():
    assert basin_sa(0.2, 5, 5.0) == 0.191 and basin_sa(1.0, 5, 5.0) == 0.199 and basin_sa(1.0, 5, 2.5) == 0.250
    assert basin_sa(1.5, 3, 5.0) == pytest.approx((0.265 + 0.166) / 2)
    assert all(a > b for z in range(1, 11) for a, b in zip(BASIN[2.5][z], BASIN[5.0][z]))
    s = generate_seismic(_small(), {"mode": "basin", "province": "กรุงเทพมหานคร", "district": "ทั้งจังหวัด", "torsion": False})["summary"]
    assert s["params"]["zone"] == 5 and s["Fa"] is None and s["category_th"] == "ข"
    assert s["dirs"][0]["Cs"] == pytest.approx(0.191 / 3)
    with pytest.raises(ValueError, match="zone 5"):
        generate_seismic(_small(), {"province": "กรุงเทพมหานคร", "district": "ทั้งจังหวัด"})


def test_system_not_allowed_and_forty_percent_more_force():
    cm = {"province": "เชียงใหม่", "district": "เมืองเชียงใหม่"}
    chk = lambda out: {c["key"]: c for c in out["summary"]["checks"]}      # noqa: E731
    a = generate_seismic(_small(), cm)
    assert a["summary"]["category_th"] == "ง" and chk(a)["system"]["status"] == "fail" and "limited-ductility" in chk(a)["system"]["text"]
    b = generate_seismic(_small(), {**cm, "system": "rc_imrf"})
    assert b["summary"]["over"] == 1.4 and chk(b)["system"]["status"] == "ok"
    f = {c["id"]: c for c in b["model"]["combinations"]}
    # category ง: 100 % + 30 % by itself; the 30 % direction without accidental torsion (half of each eccentricity)
    assert f["TH4+EX1p"]["factors"] == pytest.approx({"DL": 1.05, "SDL": 1.05, "LL": 1.275, "EX1": 1.4, "EY1": 0.21, "EY2": 0.21})
    assert "1.4(" in f["TH4+EX1p"]["name"] and len([k for k in f if k.startswith(("TH4", "TH5"))]) == 32 == b["summary"]["n_combinations"]
    # the drift does not carry the 1.4
    c = generate_seismic(_small(), {**cm, "system": "rc_imrf", "R": 5.0 / 1.4})
    assert max(d["util"] for d in c["summary"]["drift"]) == pytest.approx(1.4 * max(d["util"] for d in b["summary"]["drift"]), rel=1e-6)
    high = generate_seismic(_small(story_heights=[14.0, 14.0, 14.0]), {**cm, "system": "rc_imrf"})
    assert chk(high)["system"]["status"] == "fail" and "40 m" in chk(high)["system"]["text"]
    assert generate_seismic(_small(), {**cm, "system": "rc_smrf"})["summary"]["over"] == 1.0


def test_drift_limit_follows_the_importance():
    for i, lim in ((1.0, 0.020), (1.25, 0.015), (1.5, 0.010)):
        assert generate_seismic(_small(), {"Ss": 0.6, "S1": 0.15, "I": i})["summary"]["drift"][0]["limit"] == lim


def test_choices_left_on_auto_stay_auto_for_the_next_run():
    a = generate_seismic(_small(), {"Ss": 0.6, "S1": 0.15})["model"]["seismic"]
    assert a["params"]["orthogonal"] is True and a["params"]["drift_limit"] == 0.020 and a["params"]["period_type"] == "concrete"
    assert a["input"]["orthogonal"] is None and a["input"]["drift_limit"] is None and a["input"]["system"] == a["input"]["period_type"] == "auto"
    b = generate_seismic(_small(), {**a["input"], "I": 1.5, "Ss": 0.1, "S1": 0.05, "system": "steel_none"})["summary"]
    assert b["params"]["drift_limit"] == 0.010 and b["params"]["orthogonal"] is False and b["Ta"] == pytest.approx(0.03 * b["H"])


def test_cracked_stiffness_and_the_fast_solver():
    """The displacement solver equals the full analysis, and a portal with gross and with cracked members has the closed-form stiffness."""
    m = _small(x_spans=[5.0], story_heights=[3.0])
    lat = {**m, "load_cases": [{"id": "EX", "name": "EX", "type": "seismic"}], "combinations": [],
           "loads": [{"case": "EX", "kind": "nodal", "node": n["id"], "values": [25.0, 0, 0, 0, 0, 0]} for n in m["nodes"] if n["z"] > 0]}
    full = analyze(lat)["cases"]["EX"]["displacements"]
    fast = _displacements(lat)["EX"]
    assert all(list(fast[n]) == pytest.approx(v, rel=1e-5, abs=1e-12) for n, v in full.items())
    top = [n["id"] for n in m["nodes"] if n["z"] > 0][0]
    # fixed-base portal: k = (12 E Ic / h³) (1 + 6 r) / (4 + 6 r) · 2 with r = (Ib / L) / (Ic / h); axial strain is small
    col = next(e for e in m["elements"] if e["type"] == "column")
    E = {**MATERIALS, **m["materials"]}[m["sections"][col["section"]]["material"]]["E"] * 1000
    Ic, Ib, h, L = 0.4 ** 4 / 12, 0.3 * 0.6 ** 3 / 12, 3.0, 5.0
    for model, fc, fb in ((lat, 1.0, 1.0), (cracked_model(lat), 0.70, 0.35)):
        r = (fb * Ib / L) / (fc * Ic / h)
        k = 24 * E * fc * Ic / h ** 3 * (1 + 6 * r) / (4 + 6 * r)
        assert _displacements(model)["EX"][top][0] == pytest.approx(50.0 / k, rel=0.02)
    assert all(e["section"] in m["sections"] for e in m["elements"])      # the model itself is not changed


def _eccentric():
    """Three storeys, columns of the line y = 0 much stiffer than the others: the plan turns."""
    m = _small(x_spans=[5.0], y_spans=[8.0], story_heights=[3.0, 3.0, 3.0])
    y = {n["id"]: n["y"] for n in m["nodes"]}
    m["sections"]["BIG"] = {**m["sections"][next(e["section"] for e in m["elements"] if e["type"] == "column")], "b": 0.8, "h": 0.8}
    for e in m["elements"]:
        if e["type"] == "column" and y[e["i"]] == 0:
            e["section"] = "BIG"
    return m


def test_torsional_irregularity_is_found_and_amplified():
    m = _eccentric()
    P = {"province": "เชียงใหม่", "district": "เมืองเชียงใหม่", "system": "rc_smrf"}
    out = generate_seismic(m, P)
    s = out["summary"]
    c = {x["key"]: x for x in s["checks"]}
    assert s["amplified"] and "1ข" in c["torsion"]["text"]
    assert c["method"]["status"] == "fail"                                 # Table 2.7-1: 3 storeys, category ง, irregular in torsion
    # Ax of every storey by hand from the unamplified run, and the resultant moved by 5 % × Ax
    plain = generate_seismic(m, {**P, "orthogonal": False, "ground_z": 0.0, "torsion": False})
    xyz = {n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}
    assert not plain["summary"]["amplified"] and {x["key"]: x["status"] for x in plain["summary"]["checks"]}["torsion"] == "not_covered"
    ax = {(round(t["z"], 3), t["dir"]): t["Ax"] for t in m_t(out)}
    assert 1.0 < max(ax.values()) <= 3.0
    top = 9.0
    cm = {round(q["z"], 3): q["cm"] for q in s["storeys"]}
    for cid, sg in (("EX1", 1), ("EX2", -1)):
        fs = [(l["values"][0], xyz[l["node"]][1]) for l in out["model"]["loads"] if l["case"] == cid and xyz[l["node"]][2] == top]
        F = sum(f for f, _ in fs)
        assert sum(f * q for f, q in fs) / F - cm[top][1] == pytest.approx(sg * 0.05 * 8.0 * ax[(top, "X")], rel=1e-6)
    two = generate_seismic(_small(), P)["summary"]
    assert not two["amplified"] and {x["key"]: x["status"] for x in two["checks"]}["method"] == "ok"


def m_t(out):
    return out["model"]["seismic"]["torsion"]


def test_p_delta_coefficient_by_hand():
    m = _small(x_spans=[5.0], story_heights=[3.0], sdl=30.0)
    s = generate_seismic(m, {"Ss": 0.6, "S1": 0.15, "torsion": False, "system": "rc_imrf"})["summary"]
    d = next(x for x in s["drift"] if x["dir"] == "X")
    t = next(x for x in s["pdelta"] if x["dir"] == "X")
    assert t["theta"] == pytest.approx(s["W"] * d["drift"] / (s["dirs"][0]["V"] * 3.0 * 4.5))
    assert t["limit"] == pytest.approx(0.5 / 4.5)


def test_check_all_repeats_the_rules_and_finds_old_loads():
    m = generate_seismic(_small(), {"Ss": 0.6, "S1": 0.15, "system": "rc_imrf"})["model"]
    assert recheck(m) == m["seismic"]["checks"]
    row = next(r for r in check_all(m)["rows"] if r["key"] == "seismic")
    assert row["status"] == "ok" and row["n"] == 5 and row["max_util"] == pytest.approx(max(c["util"] or 0 for c in m["seismic"]["checks"]))
    heavy = {**m, "loads": [{**l, "q": 2 * l["q"]} if l["case"] == "SDL" else l for l in m["loads"]]}
    assert recheck(heavy)[0]["key"] == "stale" and "has changed" in recheck(heavy)[0]["text"]
    old = {**m, "seismic": {k: v for k, v in m["seismic"].items() if k != "version"}}
    assert "older version" in recheck(old)[0]["text"]
    was = {**m, "combinations": m["combinations"] + [{"id": "TH4", "name": "1.2D + 1.0L + 1.0E (DPT 1301/1302)", "factors": {"DL": 1.2}}]}
    assert any(t["key"] == "seismic" and "2.5.2" in t["text"] for t in check_all(was)["todo"])


def test_hazard_api():
    c = TestClient(app)
    assert c.get("/api/loads/seismic/hazard").json()["districts"]["แม่ฮ่องสอน"]
    r = c.post("/api/loads/seismic", json={"model": _small(), "params": {"province": "น่าน", "district": "เมืองน่าน"}})
    assert r.status_code == 200 and r.json()["summary"]["params"]["Ss"] == hazard_table()["districts"]["น่าน"]["เมืองน่าน"][0]
