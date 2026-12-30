"""Load factors and minimum live loads of the Ministerial Regulation on structural design, B.E. 2566 (2023), clauses 7 and 11."""
import pytest

from structural.analysis import analyze
from structural.check_all import _finish
from structural.generator import COMBOS, generate, low_wind_factor, regulation_warnings

KG = 0.00980665
OLD = {"TH2": ("0.75(1.4D + 1.7L + 1.7W)", 1.275), "TH3": ("0.9D + 1.3W", 1.3)}


def small(**extra):
    return generate({"type": "building", "standard": "TH", "x_spans": [5], "y_spans": [5], "story_heights": [3], "slab_model": "tributary", **extra})


def as_saved_before(model):
    for c in model["combinations"]:
        if c["id"] in OLD:
            c["name"], c["factors"]["WX"] = OLD[c["id"]]
    return model


def test_factors_of_clause_7():
    f = {cid: (name, fac) for cid, name, fac in COMBOS["TH"]}
    assert f["TH1"][1] == {"DL": 1.4, "SDL": 1.4, "LL": 1.7}
    assert f["TH2"] == ("0.75(1.4D + 1.7L) + 1.6W", {"DL": pytest.approx(0.75 * 1.4), "SDL": pytest.approx(0.75 * 1.4), "LL": pytest.approx(0.75 * 1.7), "WX": 1.6})
    assert f["TH3"] == ("0.9D + 1.6W", {"DL": 0.9, "SDL": 0.9, "WX": 1.6})
    assert f["TH4"][1]["EX"] == f["TH5"][1]["EX"] == 1.0


def test_old_wind_factor_is_reported_and_new_models_are_clean():
    m = small()
    assert low_wind_factor(m) == [] and regulation_warnings(m) == []
    old = as_saved_before(small())
    assert low_wind_factor(old) == ["TH2", "TH3"]
    w = [w for w in analyze(old)["warnings"] if w["code"] == "low_wind_factor"]
    assert len(w) == 1 and w[0]["level"] == "warning" and "TH2, TH3" in w[0]["message"] and "TH2, TH3" in w[0]["message_th"]
    todo = {t["key"]: t["text"] for t in _finish({"rows": [], "errors": []}, old)["todo"]}
    assert "wind factor of combination TH2 and 1 more is under the 1.6" in todo["wind"]


def test_service_wind_and_other_standards_are_left_alone():
    m = small()
    m["combinations"].append({"id": "SLS-W", "name": "D + 0.75W", "factors": {"DL": 1.0, "WX": 0.75}})
    m["combinations"].append({"id": "SLS-W1", "name": "D + W", "factors": {"DL": 1.0, "WX": 1.0}})
    assert low_wind_factor(m) == []
    assert low_wind_factor(generate({"type": "building", "standard": "EN1990", "x_spans": [5], "y_spans": [5], "story_heights": [3]})) == []


def test_live_loads_of_the_house():
    m = generate({"type": "house", "standard": "TH"})
    g = m["generator"]
    assert [round(g[k] / KG) for k in ("live_load", "balcony_live_load", "roof_live_load", "flat_roof_live_load")] == [200, 200, 50, 200]
    assert regulation_warnings(m) == []
    w = regulation_warnings(generate({"type": "house", "standard": "TH", "live_load": 150 * KG, "roof_live_load": 30 * KG}))
    assert [x["code"] for x in w] == ["low_live_load"]
    assert "floor 150 (minimum 200), roof 30 (minimum 50) kg/m²" in w[0]["message"] and "พื้น 150 (ขั้นต่ำ 200)" in w[0]["message_th"]
