"""Typical reinforcement details: grouping of beams and columns into types, the drawings, the page, reports and API."""
import copy
import re

import pytest
from fastapi.testclient import TestClient

from structural.api import app
from structural.generator import generate
from structural.house import generate_house
from structural.member_draw import beam_section, crossties, spacing
from structural.typical import design_all, member_types, paper_rows, to_thai, typical_sheet


@pytest.fixture(scope="module")
def building():
    m = generate({"x_spans": [6.0, 5.0], "y_spans": [5.0], "story_heights": [3.5, 3.2], "standard": "TH"})
    return m, design_all(m)


def test_every_member_is_in_one_type_or_listed(building):
    m, ds = building
    t = member_types(m, ds["rc"])
    ids = [i for k in ("beams", "columns") for g in t[k] for i in g["members"]] + [x["id"] for x in t["excluded"]]
    designed = [k for k, r in ds["rc"]["members"].items() if r["status"] != "skipped"]
    assert sorted(ids) == sorted(designed)
    names = [g["name"] for k in ("beams", "columns") for g in t[k]]
    assert len(names) == len(set(names))


def test_types_cover_the_demands_of_their_members(building):
    """phi Mn, stirrups and side bars of a beam type are enough for each member of the type on its own."""
    m, ds = building
    for g in member_types(m, ds["rc"])["beams"]:
        rb = g["rebar"]
        assert g["util"] <= 1 + 1e-9
        for i in g["members"]:
            r = ds["rc"]["members"][i]
            assert all(g["demands"][k] >= r["demands"][k] - 1e-9 for k in r["demands"])
            assert rb["torsion"] == r["rebar"]["torsion"]
            assert rb["tie_s"] <= r["rebar"]["tie_s"] + 1e-9
            caps = {c["id"]: c["capacity"] for c in g["checks"]}
            for face, key in (("bottom", "Mpos"), ("top", "Mneg")):
                if r["demands"][key] > 0:
                    assert caps[f"flexure_{face}"] >= r["demands"][key]


def test_columns_keep_their_bars(building):
    m, ds = building
    for g in member_types(m, ds["rc"])["columns"]:
        for i in g["members"]:
            rb = ds["rc"]["members"][i]["rebar"]
            assert rb["bars"] == g["rebar"]["bars"] and g["rebar"]["tie_s"] <= rb["tie_s"]


def test_failing_member_is_excluded_not_drawn(building):
    m, ds = building
    rc = copy.deepcopy(ds["rc"])
    bid = next(k for k, r in rc["members"].items() if r.get("kind") == "beam")
    rc["members"][bid]["status"] = "fail"
    t = member_types(m, rc)
    assert [x["id"] for x in t["excluded"]] == [bid]
    assert all(bid not in g["members"] for g in t["beams"])


def test_crossties_aci_7_10_5_3():
    # 40 x 40, 3 bars per face: (40 - 2*5.7)/2 = 14.3 cm, 12.7 cm clear -> no crosstie
    assert crossties(0.4, 0.4, 3, 3, 0.016, 0.057) == ([], [])
    # 60 x 60, 3 bars per face: 24.3 cm spacing, 22.7 cm clear -> one crosstie each way
    ys, zs = crossties(0.6, 0.6, 3, 3, 0.016, 0.057)
    assert ys == pytest.approx([0.0]) and zs == pytest.approx([0.0])
    # 4 bars per face: both inner bars tied
    assert len(crossties(0.4, 0.4, 4, 2, 0.016, 0.057)[0]) == 2


def test_drawing_shows_the_designed_bars(building):
    m, ds = building
    assert spacing(0.175) == "0.175" and spacing(0.15) == "0.15"
    g = member_types(m, ds["rc"])["beams"][0]
    F = beam_section(g)
    assert sum(1 for it in F.items if it[0] == "circle") == len(g["rebar"]["sketch"])
    svg = F.svg(250, 200)
    assert g["rebar"]["tie_bar"] in svg and g["rebar"]["top"].split(" ")[0] in svg


def test_house_sheet_marks_failing_types():
    m = generate_house({"stair_thickness": 0.15})
    ds = design_all(m)
    ty = typical_sheet(m, ds["rc"], ds["fdn"], ds["sdn"], ds["stn"], ds["errors"])
    assert [c["key"] for c in ty["categories"]] == ["footings", "columns", "beams", "slabs", "stairs"] and not ty["errors"]
    items = {i["name"]: i for c in ty["categories"] for i in c["items"]}
    st = items["ST1"]                                          # 15 cm waist is below the minimum thickness
    assert st["status"] == "fail" and all("N.G." in F.title for F in st["figs"].values())
    assert all("N.G." not in F.title for F in items["SL1"]["figs"].values())
    drawn = [F for c in ty["categories"] for r in paper_rows(c) for F, _, _ in r]
    assert len(drawn) == sum(len(i["figs"]) for i in items.values())
    # the spacing on a slab drawing is the designed one, not rounded (0.175 / 0.225 stay)
    for i in (x for c in ty["categories"] if c["key"] == "slabs" for x in c["items"]):
        s = i["main"][0].split("@ ")[1]
        assert re.search(rf"BOTTOM DB\d+ @ {re.escape(s)}<", i["figs"]["plan"].svg(420, 380))


def test_api_and_reports(building):
    m, _ = building
    c = TestClient(app)
    r = c.post("/api/design/typical", json={"model": m, "rc_options": {"main_grade": "SD40"}})
    assert r.status_code == 200
    d = r.json()
    assert d["summary"]["n"] > 3 and all(i["figures"] and "figs" not in i for k in d["categories"] for i in k["items"])
    assert c.post("/api/design/typical", json={"model": m, "rc_options": {"main_grade": "X"}}).status_code == 400
    from structural.report import INCLUDE_DEFAULTS, build_report
    pdf = build_report(m, {k: k == "typical" for k in INCLUDE_DEFAULTS}, lang="th")
    assert pdf[:4] == b"%PDF" and len(pdf) > 30000
    from structural.calcsheet import build_calcsheet
    html = build_calcsheet(m, {"title": "x"}, sheets="none")
    assert "ตารางแบบเหล็กเสริมทั่วไป" in html and "COLUMN COL" in html
    assert to_thai("Top, short: DB10 @ 0.20") == "บน ด้านสั้น: DB10 @ 0.20"
