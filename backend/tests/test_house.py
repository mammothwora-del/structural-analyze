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
    assert total == pytest.approx(floors * 150 * KG + roof * 30 * KG, rel=1e-6)


def test_wall_load_total():
    m = generate_house({**FAST, "roof_type": "flat", "lower_roof_type": "flat", "wind_pressure": 0, "sdl": 0, "roof_sdl": 0})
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
    assert m["roofs"][0]["ends"] == ["hip", "hip"]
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
