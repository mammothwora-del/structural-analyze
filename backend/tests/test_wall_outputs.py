"""RC walls and the footings under them in the PDF report, the Thai calculation sheet, the A3 drawings, the quantities and the API."""
import io
import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from structural import drawings as D
from structural.analysis import analyze
from structural.api import app
from structural.calcsheet import build_calcsheet
from structural.drawing_views import Ctx, elevation, floor_plan, foundation_plan, pile_list
from structural.rc_design import BARS
from structural.rc_quantities import _grown, rc_quantities, strip_bars, takeoff, wall_bars
from structural.report import _register_thai, build_report
from structural.typical import design_all

pypdf = pytest.importorskip("pypdf")
DATA = Path(__file__).parent / "data" / "drawn_panels.json"


def _model(**more):
    """Two bays of columns and beams with slabs; one wall between columns on both long sides; pads of 1.50 m under the columns."""
    m = json.loads(DATA.read_text())
    m["settings"]["mesh_size"] = 1.0
    m["connections"] = {"piles": {"safe_load": 200.0}}
    return {**m, **more}


@pytest.fixture(scope="module")
def m():
    return _model()


@pytest.fixture(scope="module")
def ds(m):
    return D._design(m, None, None)


@pytest.fixture(scope="module")
def ctx(m, ds):
    _register_thai()
    d, steel, types, _ = ds
    return Ctx(m, d, steel, types)


def _texts(R):
    return [o[3] for o in R.ops if o[0] == "text"]


def _pdf(b):
    return [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(b)).pages]


def test_the_report_has_a_section_for_walls_and_one_for_their_footings(m):
    txt = "\n".join(_pdf(build_report(m, None, None, None, None, None, None, lang="en")))
    assert "RC wall design: EIT 1008-38" in txt and "Footings under walls: EIT 1008-38" in txt
    assert "WL1" in txt and "WF1" in txt and "SECTION A-A" in txt
    assert "RC walls and the footings under them only as listed in their sections" in " ".join(txt.split())
    off = "\n".join(_pdf(build_report(m, {"walls": False, "typical": False}, None, None, None, None, None, lang="en")))
    assert "RC wall design" not in off and "Footings under walls:" not in off


def test_the_calculation_sheet_shows_both_with_the_numbers_of_the_design(m, ds):
    h = build_calcsheet(m, {})
    g, f = ds[0]["wln"]["groups"][0], ds[0]["wfn"]["groups"][0]
    assert "รายการคำนวณออกแบบผนัง คสล. WL1" in h and "รายการคำนวณออกแบบฐานรากใต้ผนัง WF1" in h
    assert f"{g['lw'] * 100:.0f} × {g['H'] * 100:.0f} × {g['t'] * 100:.0f}" in h and f"{f['B'] * 100:.0f} × {f['t'] * 100:.0f}" in h
    c = next(c for c in f["checks"] if c["id"] == "flexure_T")
    assert f"{c['demand'] * 101.971621:,.0f} ≤ {c['capacity'] * 101.971621:,.0f}" in h


def test_the_plans_show_the_strip_instead_of_the_pads(m, ds, ctx):
    d = ds[0]
    on = {n for g in d["wfn"]["groups"] for p in g["places"] for n in p["nodes"]}
    assert len(on) == 4 and not on & set(ctx.footing) and len(ctx.footing) == 2
    t = _texts(foundation_plan(ctx, "P")(50))
    assert t.count("WF1") == 2 and t.count("F1") == 2 and not any("NOT" in s for s in t)
    # the strip on paper is where its walls are, at true size
    q, g = ctx.strips[0], d["wfn"]["groups"][0]
    xs, ys = [p[0] for r in q.rects for p in r], [p[1] for r in q.rects for p in r]
    C = [ctx.xyz[c] for w in m["walls"] if w["id"] in g["places"][0]["walls"] for c in w["corners"]]
    assert min(xs) < min(c[0] for c in C) and max(xs) > max(c[0] for c in C)
    assert max(ys) - min(ys) == pytest.approx(g["B"]) and (max(ys) + min(ys)) / 2 == pytest.approx(C[0][1])
    piles = pile_list(ctx)
    assert len(piles) == 2 * g["piles"]["n"] + 2 * 4 and [p["no"] for p in piles] == list(range(1, len(piles) + 1))
    assert all(min(xs) <= p["x"] <= max(xs) for p in piles if p.get("strip") is q)


def test_walls_have_their_mark_on_floor_plans_and_elevations(ctx):
    f = ctx.floors()[-1]
    assert _texts(floor_plan(ctx, f, "P")(50)).count("WL1 200") == 2
    e = {tuple(x["names"]): x for x in ctx.elevations()}
    assert ("1", "2") in e and ("3",) in e                        # equal frames, but on other footings
    side = next(x for x in e.values() if x["walls"])
    t = _texts(elevation(ctx, side, "E")(75))
    assert "WL1" in t and "WF1" in t and t.count("F1") == 1


def test_drawing_set_with_walls(m, ds, monkeypatch):
    monkeypatch.setattr(D, "_design", lambda *a: ds)
    txt = _pdf(D.build_drawings(m, lang="en"))
    assert any("DETAILS: RC WALLS" in p for p in txt) and any("FOOTINGS UNDER WALLS" in p and "PLAN WF1" in p.replace("  ", " ") for p in txt)
    assert "All designed parts pass" in txt[0] and not any("NOT DESIGNED" in p for p in txt[2:])


def test_open_points_name_walls_without_a_design():
    m = _model(foundation_design={"type": "spread"})
    m["walls"][0]["thickness"] = 0.09                             # kLu/r = 111
    m["settings"]["allowable_bearing"] = 0
    d, steel, types, defl = D._design(m, None, None)
    pts = D.open_points(Ctx(m, d, steel, types), d, steel, defl)
    assert any(m["walls"][0]["label"] in p and "NOT DESIGNED, kLu/r" in p for p in pts)
    assert any(p.startswith("Footing under walls WF") and "NOT COVERED" in p for p in pts)
    _register_thai()
    t = _texts(foundation_plan(Ctx(m, d, steel, types), "P")(50))
    assert any("FOOTING NOT DESIGNED" in s for s in t)


def test_quantities_of_walls_and_strips(m, ds):
    d = ds[0]
    T = takeoff(m, None, {k: d[k] for k in ("rc", "fdn", "sdn", "stn", "wln", "wfn")} | {"results": d["res"]})
    g, w = d["wfn"]["groups"][0], d["wln"]["groups"][0]
    foot = [r for r in T["concrete"] if r["cat"] == "footing"]
    assert {(r["type"], r["n"]) for r in foot} == {("F1", 2), ("WF1", 2)}
    s = next(r for r in foot if r["type"] == "WF1")
    assert s["area"] == pytest.approx(g["area"]) and s["t"] == pytest.approx(g["t"])
    L = g["area"] / g["B"]
    assert s["form"] == pytest.approx(2 * (L + g["B"]) * g["t"], rel=1e-4)
    # vertical bars of the take-off are those of the design
    rows = wall_bars(w)
    assert sum(n * BARS[b][1] for _, en, b, n, _ in rows if en.startswith("vertical")) == pytest.approx(w["rebar"]["As_total"])
    assert not T["missing"] and T["piles"]["n"] == 2 * 4 + 2 * g["piles"]["n"]
    pos = {(r["cat"], r["pos_en"]): r for r in T["bars"]}
    c, t = g["cover"] / 100, g["t"]
    a = pos["footing", "bottom, across"]
    assert a["L"] == pytest.approx(g["B"] - 2 * c + (2 * min(12 * BARS[a["bar"]][0] / 100, t - 2 * c) if g["rebar"]["T"]["hook"] else 0), abs=1e-3)
    assert (a["n"] - 1) * g["rebar"]["T"]["s"] / 100 >= L - 2 * c - g["rebar"]["T"]["s"] / 100
    assert pos["wall", "horizontal"]["pieces"] == 2 and pos["footing", "wall bars in the footing"]["n"] == rows[0][3]


def test_earthwork_along_strips(m):
    q = rc_quantities(m, {"exc_depth": 1.0, "exc_margin": 0.3, "lean": 0.05, "lean_ext": 0.05})
    f = takeoff(m)["strips"][0]
    (x0, y0, x1, y1), = f["rects"]
    e = {r["item"]: r for r in q["detail"]["concrete"] if r["cat"] == "ground" and r["type"] == "WF1"}
    A = lambda d: (x1 - x0 + 2 * d) * (y1 - y0 + 2 * d)                 # noqa: E731
    assert e["excavation"]["volume"] == pytest.approx(A(0.3), rel=1e-4) and e["lean"]["volume"] == pytest.approx(0.05 * A(0.05), rel=1e-4)
    assert e["backfill"]["volume"] == pytest.approx(A(0.3) - 0.05 * A(0.05) - f["area"] * f["t"] - f["stub"] * (0.95 - f["t"]), rel=1e-3)
    assert _grown([(0, 0, 4, 1), (0, 0, 1, 4)], 0.0) == 7 and _grown([(0, 0, 4, 1), (0, 0, 1, 4)], 0.5) == 5 * 2 + 5 * 2 - 4


def test_walls_that_fail_keep_their_concrete_but_not_their_bars(m, ds):
    import copy
    d = {k: copy.deepcopy(ds[0][k]) for k in ("rc", "fdn", "sdn", "stn", "wln", "wfn")} | {"results": ds[0]["res"]}
    g = d["wln"]["groups"][0]
    g["status"], g["util"] = "fail", 1.4
    q = rc_quantities(m, None, None, d)
    wall = next(c for c in q["categories"] if c["key"] == "wall")
    assert wall["concrete"] > 0 and wall["rebar"] == 0 and q["totals"]["left_out"] > 0
    assert any(x["cat"] == "wall" and x["type"] == "WL1" and x["status"] == "fail" for x in q["missing"])


def test_strip_bars_of_two_strips():
    g = {"cover": 7.5, "t": 0.4, "B": 1.0, "segments": [{"axis": 0}, {"axis": 1}], "rects": [(0, 0, 4, 1), (0, 0, 1, 3)],
         "rebar": {"T": {"bar": "DB12", "s": 20.0, "hook": False}, "L": {"bar": "DB12", "n": 5}, "top": {"bar": "DB16", "n": 3}}}
    r = [(en, n, round(L, 3)) for _, en, _, n, L in strip_bars(g)]
    assert ("bottom, along", 5, 3.85) in r and ("bottom, along", 5, 2.85) in r and ("top, along", 3, 3.85) in r
    assert [n for en, n, L in r if en == "bottom, across"] == [math.ceil(4 / 0.2 - 1e-9) + 1, math.ceil(3 / 0.2 - 1e-9) + 1]


def test_shaft_wall_without_floors_is_held_by_its_cross_walls():
    """Three walls of a lift shaft over three storeys; no slab in the shaft: 9 m between floors, but 2.4 m between the cross walls."""
    from structural.wall_design import wall_piers
    from test_draw_panels import _box, _floor, _wall_x, _wall_y
    walls, slabs = [], []
    for k in range(3):
        z = 3.0 * k
        walls += [_wall_y(0, 4, 6.4, z, z + 3), _wall_x(4, 0, 3, z, z + 3), _wall_x(6.4, 0, 3, z, z + 3)]
        slabs += [_floor(0, 4, 0, 3, z + 3), _floor(6.4, 10.4, 0, 3, z + 3)]
    m, _ = _box([], slabs, walls)
    P = {p.label: p for p in wall_piers(m, analyze(m))[0]}
    back = [p for p in P.values() if p.lw == pytest.approx(2.4)]
    assert len(back) == 3 and all(p.reason is None and p.by_walls and p.lu == pytest.approx(2.4) and p.k == 1.0 for p in back)
    side = [p for p in P.values() if p.lw == pytest.approx(3.0)]
    assert len(side) == 6 and all(not p.by_walls and p.lu == pytest.approx(3.0) for p in side)
    # a stub that is shorter than a fifth of the height does not hold it
    short = [_wall_y(0, 4, 6.4, 3.0 * k, 3.0 * k + 3) for k in range(3)] + [_wall_x(x, 0, 1.5, 3.0 * k, 3.0 * k + 3) for k in range(3) for x in (4, 6.4)]
    m2, _ = _box([], [_floor(0, 4, 0, 1.5, 9)], short)
    assert all(p.reason and "kLu/r" in p.reason for p in wall_piers(m2, analyze(m2))[0] if p.lw == pytest.approx(2.4))


def test_api_of_both_designs(m):
    with TestClient(app) as c:
        w = c.post("/api/design/walls", json={"model": m, "options": {"bars": ["DB12"]}})
        assert w.status_code == 200 and w.json()["groups"][0]["rebar"]["v"]["bar"] == "DB12"
        f = c.post("/api/design/wall-footings", json={"model": m, "options": {"t": 0.5}})
        assert f.status_code == 200 and f.json()["groups"][0]["t"] == 0.5
        assert c.post("/api/design/walls", json={"model": m, "options": {"grade": "XX"}}).status_code == 400
        t = c.post("/api/design/typical", json={"model": m}).json()
        assert {"walls", "wall_footings"} <= {k["key"] for k in t["categories"]}


def test_typical_design_runs_both(m):
    d = design_all(m, None)
    assert d["wln"]["groups"] and d["wfn"]["groups"] and not d["errors"]
