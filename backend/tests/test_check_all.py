"""One-click check of every part, and the table of loads on the foundations."""
import io
import math

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from structural.analysis import analyze
from structural.api import app
from structural.calcsheet import KG
from structural.check_all import check_all
from structural.column_loads import column_loads, column_loads_xlsx
from structural.footing_design import footing_design
from structural.generator import generate
from structural.serviceability import deflection_checks
from structural.steel_design import steel_design

client = TestClient(app)


@pytest.fixture(scope="module")
def warehouse():
    m = generate({"type": "warehouse", "standard": "TH", "n_bays": 3})
    return m, check_all(m)


def test_rows_repeat_the_design_modules(warehouse):
    m, out = warehouse
    rows = {r["label"]: r for r in out["rows"]}
    st = steel_design(m)
    assert rows["Steel members"]["max_util"] == pytest.approx(st["summary"]["max_util"])
    assert rows["Steel members"]["n"] == st["summary"]["n_checked"] and rows["Steel members"]["n_fail"] == st["summary"]["fail"] == 0
    w = rows["Steel members"]["worst"]
    assert st["members"][w["element"]]["util"] == w["util"]
    d = deflection_checks(m, analyze(m))
    drift = [i for i in d["items"] if i["kind"] == "drift"]
    assert rows["Drift of columns"]["n"] == len(drift) and rows["Drift of columns"]["max_util"] == pytest.approx(max(i["util"] for i in drift))


def test_not_covered_is_never_a_pass(warehouse):
    """The pile caps of the light warehouse get tension piles: the footing row says so and the whole check is not a pass."""
    m, out = warehouse
    f = next(r for r in out["rows"] if r["label"] == "Footings")
    g = footing_design(m)["groups"][0]
    assert g["status"] == "not_covered" and f["status"] == "not_covered"
    assert f["not_covered"] == [next(x["text"] for x in g["flags"] if x["level"] == "error")]
    assert out["status"] == "incomplete" and {t["key"] for t in out["todo"]} == {"wind", "seismic", "connections"}


def test_failing_member_is_listed_first():
    m = generate({"type": "truss2d", "standard": "TH", "live_load": 1.5})
    out = check_all(m)
    r = next(x for x in out["rows"] if x["label"] == "Steel members")
    st = steel_design(m)
    assert out["status"] == "fail" and r["status"] == "fail" and r["n_fail"] == st["summary"]["fail"] > 0
    assert r["failing"][0]["util"] == pytest.approx(st["summary"]["max_util"]) == r["max_util"]


@pytest.mark.parametrize("extra", [{}, {"balconies": [{"floor": 2, "line": "A", "from": "1", "to": "3", "depth": -1.2}]}])
def test_starting_sizes_of_the_house_pass(extra):
    out = check_all(generate({"type": "house", "standard": "TH", **extra}))        # {} and the house of the form, which has a balcony
    assert out["status"] == "ok", [(r["label"], r["failing"]) for r in out["rows"] if r["status"] != "ok"]


def test_unstable_model_stops_at_the_analysis():
    m = generate({"type": "truss2d"})
    m["supports"][0]["dofs"] = [0, 1, 1, 0, 0, 0]                       # rollers at both ends: free to slide
    out = check_all(m)
    assert out["status"] == "fail" and [r["key"] for r in out["rows"]] == ["analysis"] and out["rows"][0]["failing"]


def test_api_returns_the_results_of_the_same_run(warehouse):
    m, out = warehouse
    r = client.post("/api/check-all", json={"model": m})
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == out["status"] and set(d["results"]["cases"]) == {c["id"] for c in m["load_cases"]}
    assert client.post("/api/check-all", json={"model": {}}).status_code in (400, 422)


# ------------------------------------------------------------------------------------------------ foundation loads
def test_support_loads_by_hand():
    """Portal of one 6 x 5 m bay, one storey: the corner columns share the vertical load equally."""
    m = generate({"x_spans": [6], "y_spans": [5], "story_heights": [3], "secondary_beams": "none", "slab_model": "tributary", "wind_pressure": 1.0, "seismic_cs": 0.0,
                  "live_load": 2.0, "roof_live_load": 1.0, "sdl": 1.5, "standard": "TH"})
    q = column_loads(m, {"pile_safe_load": 30, "footing_percent": 10, "min_piles": 1})
    assert {r["grid"] for r in q["rows"]} == {"A1", "A2", "B1", "B2"}
    L = 6 * 5 * 1.0 / 4                                                 # roof live load 1 kN/m2 on 30 m2
    assert all(r["L"] == pytest.approx(L, rel=1e-6) for r in q["rows"])
    res = analyze(m)
    for r in q["rows"]:
        D = sum(res["cases"][c]["reactions"][r["node"]][2] for c in ("DL", "SDL"))
        assert r["D"] == pytest.approx(D) and r["Umax"] == pytest.approx(max(1.4 * D + 1.7 * L, 0.75 * (1.4 * D + 1.7 * L + 1.7 * r["Wmax"])))
        assert r["piles"] == math.ceil((r["D"] + r["L"]) * 1.1 / 30)
        assert r["Wmin"] <= 0 <= r["Wmax"] and r["Wh"] > 0 and r["Eh"] == 0
    assert sum(r["Wmax"] + r["Wmin"] for r in q["rows"]) == pytest.approx(0, abs=1e-6)      # horizontal wind has no vertical resultant


def test_no_pile_count_without_a_safe_load():
    m = generate({"type": "truss2d"})
    q = column_loads(m)
    assert all(r["piles"] is None for r in q["rows"]) and q["totals"]["piles"] is None
    with pytest.raises(ValueError):
        column_loads(m, {"pile_safe_load": -5})


def test_excel_has_live_formulas():
    m = generate({"type": "warehouse", "standard": "TH", "n_bays": 2})
    q = column_loads(m, {"pile_safe_load": 50})
    ws = load_workbook(io.BytesIO(column_loads_xlsx(m, {"pile_safe_load": 50}))).active
    head = [c.value for c in ws[6]]
    assert ws["D2"].value == round(50 * KG) and "E กดสูงสุด (กก.)" not in head and "W แรงราบ (กก.)" in head
    row = {h: c.value for h, c in zip(head, ws[7])}
    assert row["D (กก.)"] == pytest.approx(q["rows"][0]["D"] * KG, abs=0.6) and str(row["D+L (กก.)"]).startswith("=") and "ROUNDUP" in row["จำนวนเข็ม (ต้น)"]
    r = client.post("/api/column-loads/xlsx", json={"model": m})
    assert r.status_code == 200 and r.content[:2] == b"PK"
