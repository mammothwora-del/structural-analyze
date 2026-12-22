"""House generator: plan per storey, ground beams, floor openings, balconies, floating columns, pitched roofs."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.house import KG, generate_house

FAST = {"slab_model": "tributary"}


def _xyz(m):
    return {n["id"]: np.array([n["x"], n["y"], n["z"]]) for n in m["nodes"]}


def _total(m, case):
    r = analyze(m)
    assert r["ok"], r["warnings"]
    eq = r["cases"][case]["equilibrium"]
    assert eq["ok"]
    return -eq["applied"][2], r


@pytest.fixture(scope="module")
def house():
    return generate_house({})


def test_default_house_analyses_in_equilibrium(house):
    r = analyze(house)
    assert r["ok"] and not r["unstable_dofs"]
    for c in r["cases"].values():
        assert c["equilibrium"]["ok"]
    roles = {e["role"] for e in house["elements"]}
    assert {"column", "main", "rafter", "purlin", "post"} <= roles
    assert {s["name"] for s in house["grid"]["levels"]} == {"Base", "FL1", "FL2", "Roof"}


def test_columns_follow_the_plan(house):
    # storey 2 only covers X bays 1-2: no storey-2 column on grid line 4; footings under every ground column
    xyz = _xyz(house)
    s2 = [e for e in house["elements"] if e["role"] == "column" and "storey 2" in e["label"]]
    assert s2 and all(xyz[e["i"]][0] < 8.0 + 1e-6 for e in s2)
    assert len(house["supports"]) == 16
    stubs = [e for e in house["elements"] if e["label"].startswith("Stub column")]
    assert len(stubs) == 16 and all(abs(xyz[e["j"]][2] - 1.5) < 1e-9 for e in stubs)


def test_floor_opening_has_no_slab(house):
    labels = {s["label"] for s in house["slabs"]}
    assert "Floor slab storey 1 bay B1" not in labels and "Floor slab storey 2 bay B1" not in labels
    assert "Floor slab storey 1 bay A1" in labels


def test_live_load_total_matches_hand_calculation():
    p = {**FAST, "overhang": 0.0, "roof_type": "gable", "lower_roof_type": "gable", "wind_pressure": 0}
    m = generate_house(p)
    total, _ = _total(m, "LL")
    floors = (11.5 * 11 - 4 * 3) + (8 * 8 + 4 * 3)           # storey 1 and 2 floors without the openings
    roof = 11.5 * 11                                           # plan area of the two roofs
    stair = 4 * 3                                              # stair in the opening B1: flights + landing, plan
    assert total == pytest.approx(floors * 150 * KG + roof * 30 * KG + stair * 300 * KG, rel=1e-6)


def test_wall_load_total():
    m = generate_house({**FAST, "roof_type": "flat", "lower_roof_type": "flat", "wind_pressure": 0, "sdl": 0, "roof_sdl": 0,
                        "stairs": "none"})
    total, _ = _total(m, "SDL")
    # outside walls: storey 1 = perimeter 2(11.5 + 11) x 3 m, storey 2 = 2(8 + 11) x 3 m
    assert total == pytest.approx((45 + 38) * 3.0 * 180 * KG, rel=1e-6)


def test_pitched_roof_covering_is_per_sloped_area():
    m = generate_house({**FAST, "x_spans": [6.0], "y_spans": [8.0], "story_heights": [3.0], "plan": [["#"]],
                        "roof_type": "gable", "ridge": "x", "overhang": 0.0, "roof_pitch": 30.0, "sdl": 0, "wall_load": 0,
                        "wind_pressure": 0})
    total, _ = _total(m, "SDL")
    assert total == pytest.approx(6 * 8 / np.cos(np.radians(30)) * 70 * KG, rel=1e-6)


@pytest.mark.parametrize("roof", ["hip", "gable", "shed", "flat"])
def test_each_roof_type_is_stable(roof):
    m = generate_house({**FAST, "roof_type": roof, "lower_roof_type": roof})
    r = analyze(m)
    assert r["ok"] and not r["unstable_dofs"]
    assert all(c["equilibrium"]["ok"] for c in r["cases"].values())
    if roof == "flat":
        assert not any(e["role"] == "rafter" for e in m["elements"])


def test_hip_roof_geometry():
    m = generate_house({**FAST, "x_spans": [6.0, 6.0], "y_spans": [8.0], "story_heights": [3.0], "plan": [["##"]],
                        "roof_type": "hip", "overhang": 0.0, "roof_pitch": 30.0})
    xyz = _xyz(m)
    zr = 1.5 + 3.0 + 4.0 * np.tan(np.radians(30))
    ridge = [e for e in m["elements"] if e["label"].startswith("Ridge beam")]
    ends = sorted({round(xyz[n][0], 6) for e in ridge for n in (e["i"], e["j"])})
    assert ends[0] == pytest.approx(4.0) and ends[-1] == pytest.approx(8.0)
    assert all(abs(xyz[n][2] - zr) < 1e-9 for e in ridge for n in (e["i"], e["j"]))
    assert m["roofs"][0]["hips"] == 4 and m["roofs"][0]["gable_ends"] == 0 and m["roofs"][0]["valleys"] == 0
    hips = [e for e in m["elements"] if e["label"].startswith("Hip rafter")]
    assert hips and all(e["section"] == "HP" for e in hips)


def test_lower_shed_roof_slopes_away_from_upper_storey(house):
    lower = next(r for r in house["roofs"] if r["storey"] == 1)
    assert lower["type"] == "shed" and lower["high_side"] == "-x"


def test_floating_column():
    p = {**FAST, "x_spans": [4.0, 4.0], "y_spans": [4.0, 4.0], "story_heights": [3.0, 3.0],
         "plan": [["##", "##"], ["##", "##"]], "floating_columns": ["B2@2"]}
    m = generate_house(p)
    xyz = _xyz(m)
    at = lambda e: (round(xyz[e["i"]][0], 6), round(xyz[e["i"]][1], 6))
    cols = [e for e in m["elements"] if e["type"] == "column" and e["role"] == "column" and at(e) == (4.0, 4.0)]
    assert len(cols) == 1 and "storey 2" in cols[0]["label"]
    assert len(m["supports"]) == 8
    r = analyze(m)
    assert r["ok"] and not r["unstable_dofs"]
    with pytest.raises(ValueError, match="no beam passes"):
        generate_house({**p, "floating_columns": ["A1@2"]})


def test_balcony():
    p = {**FAST, "balconies": [{"floor": 2, "line": "A", "from": "1", "to": "3", "depth": -1.5}]}
    m = generate_house(p)
    bal = [s for s in m["slabs"] if s["label"].startswith("Balcony")]
    assert len(bal) == 2
    xyz = _xyz(m)
    assert all(min(xyz[c][1] for c in s["corners"]) == pytest.approx(-1.5) for s in bal)
    r = analyze(m)
    assert r["ok"] and not r["unstable_dofs"]
    with pytest.raises(ValueError, match="no beam"):
        generate_house({**FAST, "balconies": [{"floor": 3, "line": "4", "from": "A", "to": "D", "depth": 1.0}]})


def test_without_ground_beams_columns_start_at_footings():
    m = generate_house({**FAST, "footing_depth": 0})
    assert not any(e["section"] == "GB" for e in m["elements"])
    assert not any(s["label"].startswith("Floor slab storey 1") for s in m["slabs"])
    assert analyze(m)["ok"]


def test_bad_plan_is_rejected():
    with pytest.raises(ValueError, match="bay map"):
        generate_house({"plan": [["##", "##"]]})


def test_api_generates_house():
    r = TestClient(app).post("/api/generate", json={"type": "house", "story_heights": [3.0]})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Generated house"


def _roof_live(m):
    """Total roof live load (kN): member loads on roof members and nodal roof loads."""
    xyz = _xyz(m)
    els = {e["id"]: e for e in m["elements"]}
    tot = 0.0
    for ld in m["loads"]:
        if ld["case"] != "LL":
            continue
        if ld["kind"] == "dist" and els[ld["element"]]["role"] in ("purlin", "eave", "rafter"):
            e = els[ld["element"]]
            L = np.linalg.norm(xyz[e["j"]] - xyz[e["i"]])
            pts = ld["points"]
            tot += L * sum(0.5 * (a[1] + b[1]) * (b[0] - a[0]) for a, b in zip(pts[:-1], pts[1:]))
        elif ld["kind"] == "nodal" and "Roof" in ld["label"]:
            tot -= ld["values"][2]
    return tot


ONE = {**FAST, "story_heights": [3.0], "wind_pressure": 0}
L_SHAPE = {**ONE, "x_spans": [4.0, 4.0], "y_spans": [4.0, 4.0], "plan": [["##", "#."]]}
U_SHAPE = {**ONE, "x_spans": [4.0, 4.0, 4.0], "y_spans": [4.0, 4.0], "plan": [["###", "#.#"]]}
T_SHAPE = {**ONE, "x_spans": [4.0, 4.0, 4.0], "y_spans": [4.0, 4.0], "plan": [["###", ".#."]]}


@pytest.mark.parametrize("shape, area, perimeter, convex, reentrant", [
    (L_SHAPE, 48.0, 32.0, 5, 1), (U_SHAPE, 80.0, 48.0, 6, 2), (T_SHAPE, 64.0, 40.0, 6, 2)])
@pytest.mark.parametrize("overhang", [0.0, 1.0])
def test_roof_load_equals_plan_area(shape, area, perimeter, convex, reentrant, overhang):
    # hip roof: the purlins carry the roof live load of the whole plan, overhang included
    # (outline offset by o: area + perimeter o + (convex - re-entrant corners) o²)
    m = generate_house({**shape, "roof_type": "hip", "overhang": overhang})
    expect = area + perimeter * overhang + (convex - reentrant) * overhang ** 2
    assert _roof_live(m) == pytest.approx(expect * 30 * KG, rel=1e-6)


def test_l_shaped_house_has_one_roof_with_a_valley():
    m = generate_house({**L_SHAPE, "roof_type": "hip"})
    assert len(m["roofs"]) == 1
    r = m["roofs"][0]
    assert r["valleys"] >= 1 and r["hips"] >= 5 and r["ridges"] >= 2
    xyz = _xyz(m)
    zr = 1.5 + 3.0 + 2.0 * np.tan(np.radians(30))
    valley = [e for e in m["elements"] if e["label"].startswith("Valley rafter (")]
    # the valley runs at 45 degrees from the re-entrant corner (4, 4) up to where the two ridges meet, 2 m from the eaves
    top = max((xyz[n] for e in valley for n in (e["i"], e["j"])), key=lambda v: v[2])
    assert top[:2] == pytest.approx([2.0, 2.0]) and top[2] == pytest.approx(zr)
    res = analyze(m)
    assert res["ok"] and not res["unstable_dofs"]
    g = generate_house({**L_SHAPE, "roof_type": "gable"})
    assert g["roofs"][0]["gable_ends"] == 2


def test_purlins_carry_the_roof_and_frame_into_rafters():
    m = generate_house({**ONE, "x_spans": [6.0], "y_spans": [8.0], "plan": [["#"]], "roof_type": "hip"})
    els = {e["id"]: e for e in m["elements"]}
    loaded = {ld["element"] for ld in m["loads"] if ld["kind"] == "dist" and ld["case"] in ("SDL", "LL")}
    assert all(els[x]["role"] in ("purlin", "eave") for x in loaded if els[x]["level"] > 2)
    count = {}
    for e in m["elements"]:
        for n in (e["i"], e["j"]):
            count[n] = count.get(n, 0) + 1
    purlin_nodes = {n for e in m["elements"] if e["role"] == "purlin" for n in (e["i"], e["j"])}
    assert all(count[n] >= 3 for n in purlin_nodes)   # every purlin node is on a rafter or a hip


def test_lower_roof_against_the_upper_wall():
    p = {**FAST, "x_spans": [4.0, 4.0, 4.0], "y_spans": [4.0, 4.0], "story_heights": [3.0, 3.0],
         "plan": [["###", "###"], ["##.", "##."]], "wind_pressure": 0}
    for kind in ("hip", "gable"):
        m = generate_house({**p, "lower_roof_type": kind})
        low = next(r for r in m["roofs"] if r["storey"] == 1)
        assert low["walls"] == 1
        assert any(e["label"].startswith("Roof beam along wall") for e in m["elements"])
        res = analyze(m)
        assert res["ok"] and not res["unstable_dofs"]


def test_steel_design_and_deflection_run_on_a_house():
    # member loads stay two-point so every load case shares the result stations (combinations add up)
    from structural.serviceability import deflection_checks
    from structural.steel_design import steel_design
    m = generate_house({**L_SHAPE, "story_heights": [3.0, 3.0], "plan": [["##", "#."], ["##", ".."]]})
    assert all(len(ld["points"]) == 2 for ld in m["loads"] if ld["kind"] == "dist")
    r = steel_design(m)
    assert r["summary"]["n_checked"] > 0 and r["summary"]["fail"] == 0
    assert deflection_checks(m)["items"]
