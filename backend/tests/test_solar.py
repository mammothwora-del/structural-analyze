"""Solar panels on an existing roof (solar.py): loads, combinations, before / after and the allowable load by hand."""
import math
import re

import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.generator import generate
from structural.rc_design import rc_design
from structural.serviceability import deflection_checks
from structural.solar import add_panels, find_roof, remove_panels, run_solar, solar_sheet
from structural.steel_design import steel_design
from structural.wind import generate_wind

G = 9.80665e-3          # kN per kg
SLOPE = math.hypot(10, 2) / 10          # default warehouse: half span 10 m, rise 2 m
FLAT = {"standard": "TH", "x_spans": [5, 5], "y_spans": [5], "story_heights": [3.5, 3.5]}


@pytest.fixture(scope="module")
def shed():
    return generate({"type": "warehouse", "standard": "TH"})          # 20 m span, 5 bays of 6 m, purlins every 2.5 m in plan


@pytest.fixture(scope="module")
def run(shed):
    return run_solar(shed, {"load": 15})


def _reaction(model, case):
    r = analyze(model)
    return sum(v[2] for v in r["cases"][case]["reactions"].values()), r


def test_total_load_is_the_load_times_the_sloped_area(run):
    i, W = run["info"], 15 * G * 20 * SLOPE * 30
    assert i["area"] == pytest.approx(20 * SLOPE * 30) and i["plan_area"] == pytest.approx(600)
    assert i["weight_kN"] == pytest.approx(W) and i["weight_kg"] == pytest.approx(15 * 611.88, rel=1e-4)
    assert sum(r["panels"] for r in run["reactions"]) == pytest.approx(W, rel=1e-6)


def test_purlin_moment_by_hand(run):
    """An interior purlin takes 2.5 m of plan width = 2.5495 m along the slope; the bay is simply supported."""
    m = run["model"]
    xyz = {n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}
    p = next(e for e in m["elements"] if e["role"] == "purlin" and abs(xyz[e["i"]][0] - 2.5) < 1e-6)
    res = analyze(m)
    w = 15 * G * 2.5 * SLOPE
    st = res["cases"]["PV"]["elements"][p["id"]]
    assert max(math.hypot(a, b) for a, b in zip(st["My"], st["Mz"])) == pytest.approx(w * 6 ** 2 / 8, rel=1e-4)
    # factored: the panels carry the dead load factor 1.4 of 1.4D + 1.7L
    def top(mod):
        f = next(c["factors"] for c in mod["combinations"] if c["id"] == "TH1")
        return max(abs(sum(k * res["cases"][c]["elements"][p["id"]]["My"][x] for c, k in f.items())) for x in range(len(st["My"])))
    assert top(m) - top(remove_panels(m)) == pytest.approx(1.4 * w * 6 ** 2 / 8, rel=1e-3)


def test_before_and_after_are_the_ordinary_design_results(shed, run):
    """The table must agree with the design and deflection modules run on the two models on their own."""
    for mod, key in ((shed, "before"), (run["model"], "after")):
        res = analyze(mod)
        d = steel_design(mod, None, res)
        for i, r in run["members"].items():
            assert r[key] == pytest.approx(d["members"][i]["util"], abs=1e-3)
        worst = max(x["util"] for x in deflection_checks(mod, res, None, None)["items"])
        assert max(g[key]["util"] for g in run["deflection"]) == pytest.approx(worst, abs=1e-3)
    assert run["summary"]["deflection_fail"] == ["purlin deflection"] and not run["summary"]["ok"] and run["summary"]["n_fail"] == 0


def test_combinations(shed):
    m, i = add_panels(shed, {"load": 15, "uplift": 40})
    c = {x["id"]: x["factors"] for x in m["combinations"]}
    assert c["TH1"]["PV"] == 1.4 and c["TH2"]["PV"] == pytest.approx(1.05) and c["TH3"]["PV"] == 0.9 and c["THS"]["PV"] == 1.0
    assert "PV" not in c["TH3-noPV"] and {k: v for k, v in c["TH3"].items() if k != "PV"} == c["TH3-noPV"] and i["combos_without"] == ["TH3"]
    assert c["TH3+PVU"] == {**c["TH3"], "PVU": 1.3} and "TH1+PVU" not in c
    up = sum(v[2] for v in analyze(m)["cases"]["PVU"]["reactions"].values())
    assert up == pytest.approx(-40 * G * 600)              # normal pressure: the vertical part acts on the plan area
    assert remove_panels(m)["combinations"] == shed["combinations"] and remove_panels(m)["loads"] == shed["loads"]
    # wind generated afterwards keeps the panels in, with the dead load factor
    w = generate_wind(m, {"zone": "1"})["model"]
    assert all(x["factors"].get("PV") == x["factors"]["SDL"] for x in w["combinations"] if "SDL" in x["factors"])


def test_allowable_load_checked_by_a_new_run(shed, run):
    a = run["allowable"]
    assert a["governs"] == "deflection" and a["value"] == a["deflection"] < 15 < a["strength"]
    r = run_solar(shed, {"load": a["strength"]})
    assert r["summary"]["max_after"] == pytest.approx(1.0, abs=0.01) and r["summary"]["n_fail"] == 0
    r = run_solar(shed, {"load": a["deflection"]})
    assert max(g["after"]["util"] for g in r["deflection"]) == pytest.approx(1.0, abs=0.01) and r["summary"]["ok"]
    assert r["allowable"]["value"] == pytest.approx(a["value"], rel=0.01)              # does not depend on the load it starts from
    assert run_solar(shed, {"load": 1.05 * a["strength"]})["summary"]["n_fail"] > 0


def test_part_of_the_roof(shed):
    one = add_panels(shed, {"load": 10, "area": {"mode": "side", "side": "x+"}})[0]
    f, _ = _reaction(one, "PV")
    assert f == pytest.approx(10 * G * 10 * SLOPE * 30, rel=1e-6)
    # 6 m x 12 m in plan, edges between purlin lines and inside a bay
    m, i = add_panels(shed, {"load": 10, "area": {"mode": "rect", "x0": 1, "x1": 7, "y0": 3, "y1": 15}})
    assert i["plan_area"] == pytest.approx(72) and i["area"] == pytest.approx(72 * SLOPE)
    assert _reaction(m, "PV")[0] == pytest.approx(10 * G * 72 * SLOPE, rel=1e-5)
    with pytest.raises(ValueError, match="no part of the roof slopes"):
        add_panels(shed, {"area": {"mode": "side", "side": "y+"}})
    with pytest.raises(ValueError, match="does not cover"):
        add_panels(shed, {"area": {"mode": "rect", "x0": 50}})


def test_live_load_left_out_under_the_panels(shed):
    m, _ = add_panels(shed, {"load": 10, "exclude_live": True, "area": {"mode": "side", "side": "x-"}})
    c = analyze(m)["cases"]
    z = lambda k: sum(v[2] for v in c[k]["reactions"].values())  # noqa: E731
    assert z("PVLL") == pytest.approx(-z("LL") / 2, rel=1e-6)                       # half of the roof loses its live load
    assert all(x["factors"].get("PVLL") == x["factors"].get("LL") for x in m["combinations"] if not x.get("solar_variant"))


@pytest.mark.parametrize("params,area", [
    ({"roof": "portal"}, 20 * SLOPE * 30),
    ({"roof": "mono", "n_spans": 2, "spans": [12, 10]}, (math.hypot(12, 2) + math.hypot(10, 2)) * 30),          # two lines over the middle column
    ({"roof": "mono", "n_spans": 2, "spans": [10, 10], "roof_layout": "continuous", "long_truss": True}, None),
])
def test_other_warehouses_carry_the_whole_roof(params, area):
    m = generate({"type": "warehouse", "standard": "TH", **params})
    n, i = add_panels(m, {"load": 10})
    assert i["plan_area"] == pytest.approx(20 * 30 if len(params) == 1 or area is None else 22 * 30)
    if area:
        assert i["area"] == pytest.approx(area)
    assert _reaction(n, "PV")[0] == pytest.approx(10 * G * i["area"], rel=1e-6)


def test_house_roof_area_and_sides():
    """Hip roof: plan area with the eaves, divided by cos(pitch); the four sides add up to the whole."""
    m = generate({"type": "house"})
    g, roof = m["generator"], find_roof(m)
    assert roof["methods"] == ["house"] and set(roof["sides"]) == {"x+", "x-", "y+", "y-"}
    assert roof["area"] == pytest.approx(roof["plan_area"] / math.cos(math.radians(g["roof_pitch"])))
    parts = [add_panels(m, {"load": 10, "area": {"mode": "side", "side": s}}, roof)[1]["area"] for s in roof["sides"]]
    assert sum(parts) == pytest.approx(roof["area"])
    n, i = add_panels(m, {"load": 10}, roof)
    res = analyze(n)["cases"]
    assert sum(v[2] for v in res["PV"]["reactions"].values()) == pytest.approx(10 * G * roof["area"], rel=1e-6)


def test_flat_rc_roof():
    m = generate(FLAT)
    r = run_solar(m, {"load": 60})
    i = r["info"]
    assert i["methods"] == ["slabs"] and i["area"] == pytest.approx(50)                    # top storey only
    assert i["reaction_total"] == pytest.approx(60 * G * 50, rel=1e-6)
    kinds = {g["kind"] for g in r["groups"]}
    assert kinds == {"rc", "slab"} and r["code"]["rc"] and not r["code"]["steel"]
    # before = the RC design's own ratios
    d = rc_design(m, None, analyze(m))["members"]
    for k, x in r["members"].items():
        if x["kind"] == "rc" and x["before"] is not None:
            assert x["before"] == pytest.approx(max(c["ratio"] for c in d[k]["checks"] if c["id"] not in ("spacing", "rho", "min_steel", "max_steel")), abs=0.02), k
    # slab: the panels are 1.4 x 60 kg/m2 on top of the factored slab load, bending grows in the same proportion
    s = generate(FLAT)["generator"]
    t = m["sections"][m["slabs"][0]["section"]]["t"] if m["slabs"][0].get("section") else s["slab_thickness"]
    q = 1.4 * (24 * t + s["sdl"]) + 1.7 * s.get("roof_live_load", s["live_load"])
    g = next(g for g in r["groups"] if g["kind"] == "slab")
    assert g["after"]["util"] / g["before"]["util"] == pytest.approx(1 + 1.4 * 60 * G / q, abs=0.03)
    half = add_panels(m, {"load": 60, "area": {"mode": "rect", "x1": 7.5}})[1]
    assert half["area"] == pytest.approx(37.5)


def test_already_over_members_do_not_hide_the_rest():
    m = generate({"type": "truss2d", "truss_type": "howe", "standard": "TH", "web": {"shape": "pipe", "d": 0.0889, "t": 0.005}})      # webs too small as they stand
    r = run_solar(m, {"load": 15})
    a = r["allowable"]
    assert r["summary"]["n_over_before"] > 0 and a["value"] == 0 and a["governs"] == "strength" and "over_before" in {g["status"] for g in r["groups"]}
    assert a["others"]["value"] > 15 and a["others"]["check"]["util"] == pytest.approx(1.0, abs=0.01)


def test_wrong_input():
    m = generate({"type": "warehouse", "standard": "TH"})
    with pytest.raises(ValueError, match="larger than 0"):
        run_solar(m, {"load": 0})
    m["combinations"] = [c for c in m["combinations"] if c["id"] == "THS"]
    with pytest.raises(ValueError, match="no ultimate load combination"):
        run_solar(m, {})


def test_api_and_sheet(shed):
    api = TestClient(app)
    r = api.post("/api/tools/solar/roof", json={"model": shed})
    assert r.status_code == 200 and r.json()["sides"] == ["x+", "x-"] and "not legal advice" in r.json()["background"]
    r = api.post("/api/tools/solar", json={"model": shed, "params": {"load": 25}})
    assert r.status_code == 200
    d = r.json()
    assert any("over the 20 kg/m²" in w for w in d["warnings"]) and d["model"]["solar"]["cases"] == ["PV"]
    again = api.post("/api/tools/solar", json={"model": d["model"], "params": {"load": 25}}).json()          # panels are replaced, not doubled
    assert again["summary"] == d["summary"] and len(again["model"]["loads"]) == len(d["model"]["loads"])
    h = api.post("/api/tools/solar/sheet", json={"model": shed, "params": {"load": 25}, "info": {"project": "โรงงานทดสอบ"}})
    assert h.status_code == 200 and "แผงโซลาร์" in h.text and "โรงงานทดสอบ" in h.text and "ราชกิจจานุเบกษา" in h.text
    assert api.post("/api/tools/solar", json={"model": shed, "params": {"load": -1}}).status_code == 400


def test_sheet_says_what_is_not_checked(run):
    h = solar_sheet(run)
    text = re.sub(r"<[^>]+>", " ", h.split("<section", 1)[1])
    assert "ไม่ได้ตรวจ" in text and "11.5" in text and not re.search(r"\bnan\b|None|[{}]", text)
