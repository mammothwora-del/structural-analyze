"""Structural drawing set (A3 PDF): sheets, true scale, marks, open points, title block, other model types and the API."""
import io
import math

import pytest
from fastapi.testclient import TestClient

from structural import drawings as D
from structural.api import app
from structural.drawing_sheet import AREA, SCALES, Rec, fit_scale, pack
from structural.drawing_views import Ctx, bears, elevation, floor_plan, foundation_plan, natural, ng_text, roof_plan
from structural.generator import generate
from structural.house import generate_house
from structural.report import _register_thai

pypdf = pytest.importorskip("pypdf")


def pages(pdf):
    return [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages]


@pytest.fixture(scope="module")
def building():
    m = generate({"x_spans": [6.0, 5.0], "y_spans": [5.0], "story_heights": [3.5, 3.2], "standard": "TH"})
    return m, D._design(m, None, None)


@pytest.fixture(scope="module")
def ctx(building):
    _register_thai()
    m, (ds, steel, types, _) = building
    return Ctx(m, ds, steel, types)


@pytest.fixture()
def cached(building, monkeypatch):
    """Drawings of the building without running the design again."""
    m, d = building
    monkeypatch.setattr(D, "_design", lambda *a: d)
    return m


def polys(rec):
    return [o[1] for o in rec.ops if o[0] == "poly"]


def boxes(rec):
    return [(max(p[0] for p in q) - min(p[0] for p in q), max(p[1] for p in q) - min(p[1] for p in q)) for q in polys(rec)]


def has(rec, w, h):
    return any(abs(a - w) < 1e-6 and abs(b - h) < 1e-6 for a, b in boxes(rec))


def test_set_is_a3_with_every_sheet_listed(cached):
    pdf = D.build_drawings(cached, lang="en")
    r = pypdf.PdfReader(io.BytesIO(pdf))
    for p in r.pages:
        assert float(p.mediabox.width) == pytest.approx(420 / 25.4 * 72, abs=0.1)
        assert float(p.mediabox.height) == pytest.approx(297 / 25.4 * 72, abs=0.1)
    txt = pages(pdf)
    n = len(txt)
    for k, t in enumerate(txt, 1):
        assert f"S-{k:02d}" in t and f"{k} / {n}" in t
        assert f"S-{k:02d}" in txt[0]
    for name in ("FOUNDATION AND COLUMN PLAN", "FLOOR FRAMING PLAN", "FRAME ELEVATIONS", "DETAILS: "):
        assert name in txt[0] and sum(name in t for t in txt[1:]) >= 1


def test_members_are_drawn_at_true_size(ctx):
    """Outline sizes on paper times the scale give the section sizes; the grid distances give the spans."""
    f = ctx.floors()[0]
    for scale in (50, 100):
        rec = floor_plan(ctx, f, "T")(scale)
        cols = [m for m in ctx.members if m.col and abs(m.a[2] - f["z"]) < 1e-6]
        assert cols
        s = ctx.model["sections"][cols[0].sid]
        assert has(rec, s["b"] * 1000 / scale, s["h"] * 1000 / scale) or has(rec, s["h"] * 1000 / scale, s["b"] * 1000 / scale)
        circles = sorted({round(o[1], 4) for o in rec.ops if o[0] == "circle"})
        gaps = [(b - a) * scale / 1000 for a, b in zip(circles, circles[1:])]
        assert any(abs(g - 6.0) < 1e-3 for g in gaps) and any(abs(g - 5.0) < 1e-3 for g in gaps)
    ft = ctx.model["supports"][0]["footing"]
    rec = foundation_plan(ctx, "T")(75)
    assert has(rec, ft["B"] * 1000 / 75, ft["L"] * 1000 / 75)


def test_elevation_heights_are_true(ctx):
    e = ctx.elevations()[0]
    rec = elevation(ctx, e, "T")(100)
    s = {ctx.model["sections"][m.sid]["h"] for m in ctx.members if m.type == "beam"}
    hs = [round(h, 6) for _, h in boxes(rec)]
    assert any(any(abs(h - d * 10) < 1e-6 for h in hs) for d in s)            # beam depth
    assert any(abs(h - z) < 1e-6 for h in hs for z in (35.0, 32.0, 67.0))      # storey heights 3.5 and 3.2 m at 1:100


def test_marks_are_those_of_the_typical_page(building, ctx):
    _, (ds, _, types, _) = building
    want = {i: g["name"] for k in ("beams", "columns") for g in types[k] for i in g["members"]}
    assert want
    for m in ctx.members:
        if m.id in want:
            assert m.mark == want[m.id] and not m.ng
    for g in ds["fdn"]["groups"]:
        assert all(ctx.footing[n]["name"] == g["name"] for n in g["nodes"])


def test_open_point_forces_preliminary(cached, building, monkeypatch):
    """A set with a failing part is never issued for construction, and the part is listed on the first sheet."""
    m, (ds, steel, types, _) = building
    bad = {**ds, "fdn": {**ds["fdn"], "groups": [{**g, "status": "fail", "util": 1.27} for g in ds["fdn"]["groups"]]}}
    monkeypatch.setattr(D, "_design", lambda *a: (bad, steel, types, None))
    txt = pages(D.build_drawings(m, lang="en", status="construction", include={"details": False}))
    assert "N.G. 1.27" in txt[0] and "OPEN POINTS" in txt[0]
    assert all("PRELIMINARY - NOT FOR CONSTRUCTION" in t and "ISSUED FOR CONSTRUCTION" not in t for t in txt)


def test_status_used_when_nothing_is_open(cached, monkeypatch):
    monkeypatch.setattr(D, "open_points", lambda *a: [])
    kw = dict(lang="en", include={"details": False, "framing": False})
    assert "ISSUED FOR CONSTRUCTION" in pages(D.build_drawings(cached, status="construction", **kw))[1]
    assert "PRELIMINARY" in pages(D.build_drawings(cached, **kw))[1]
    with pytest.raises(D.DrawingError):
        D.build_drawings(cached, status="approved by nobody")


def test_title_block_prints_only_what_is_given(cached):
    kw = dict(lang="en", include={"details": False, "framing": False, "elevations": False})
    blank = pages(D.build_drawings(cached, **kw))[1]
    full = pages(D.build_drawings(cached, info={"engineer": "Engineer X", "license": "LIC-123", "checked": "CK", "title": "Block A"}, **kw))[1]
    for s in ("Engineer X", "LIC-123", "Block A"):
        assert s in full and s not in blank


def test_parts_can_be_left_out(cached):
    off = {k: False for k in D.PARTS}
    txt = pages(D.build_drawings(cached, lang="en", include={**off, "foundation": True}))
    assert len(txt) == 3 and "FOUNDATION" in txt[1] and "PILING PLAN" in txt[2]
    with pytest.raises(D.DrawingError):
        D.build_drawings(cached, include=off)


def test_house_plans_cover_every_member():
    """Each horizontal or sloping member of the default house is on exactly one kind of plan."""
    m = generate_house({})
    c = Ctx(m, {"rc": None, "fdn": None, "sdn": None, "stn": None}, None, None)
    floor = [x.id for f in c.floors() for x in f["beams"] + f["mid"]]
    roof = [x.id for r in c.roofs() for x in r["members"]]
    flat = {x.id for x in c.members if not x.col}
    assert set(floor) | set(roof) == flat
    assert not set(floor) & set(roof)
    assert len(floor) == len(set(floor)) and len(roof) == len(set(roof))
    assert all(x.role in ("main", "secondary") for x in c.members if x.id in set(floor))


@pytest.mark.parametrize("params,plans", [({"type": "truss2d"}, 0), ({"type": "space_truss"}, 1), ({"type": "lattice_roof"}, 1),
                                          ({"type": "warehouse"}, 2)])
def test_roofs_of_other_models(params, plans):
    """Trusses, vaults and warehouses have no floor plan; a warehouse has a roof and a tie plan, and one roof plan
    when the grid and the roles are missing (imports)."""
    _register_thai()
    m = generate(params)
    empty = {"rc": None, "fdn": None, "sdn": None, "stn": None}
    c = Ctx(m, empty, None, None)
    assert not c.floors() and (c.flat is not None or len(c.roofs()) == plans)
    if params["type"] == "warehouse":
        m.pop("grid", None)
        m.pop("levels", None)
        for e in m["elements"]:
            e.pop("role", None)
        c = Ctx(m, empty, None, None)
        assert not c.floors() and len(c.roofs()) == 1
        assert roof_plan(c, c.roofs()[0], "R")(100).ops


def test_truss_pdf_and_unloaded_restraints():
    m = generate({"type": "truss2d"})
    assert sum(bears(s) for s in m["supports"]) == 2 < len(m["supports"])
    txt = pages(D.build_drawings(m, lang="en"))
    assert len(txt) == 3 and "ELEVATION" in txt[1] and "STEEL PIECES" in txt[2]


def test_views_stay_inside_the_sheet(ctx):
    w, h = AREA[2] - AREA[0], AREA[3] - AREA[1]
    build = floor_plan(ctx, ctx.floors()[0], "T")
    rec, _ = fit_scale(build, w - 70, h)
    assert rec.size()[0] <= w - 70 and rec.size()[1] <= h
    for page in pack([build(100) for _ in range(6)]):
        for r, x, y in page:
            assert x >= AREA[0] - 1e-6 and y >= AREA[1] - 1e-6
            assert x + r.size()[0] <= AREA[2] + 1e-6 and y + r.size()[1] <= AREA[3] + 1e-6
    assert list(SCALES) == sorted(SCALES)


def test_small_text_helpers():
    assert ng_text(1.2) == "N.G. 1.20" and ng_text(1.0004) == "N.G. 1.000" and ng_text(1.003) == "N.G. 1.003"
    assert sorted(["B-10", "B-2", "B"], key=natural) == ["B", "B-2", "B-10"]
    assert D._elevation_title(["A"]) == "ELEVATION ON GRID A"
    assert D._elevation_title(["x = 0.00 m"]).startswith("ELEVATION AT")
    assert "(8 FRAMES)" in D._elevation_title([str(i) for i in range(8)])
    assert math.isfinite(Rec().size()[0])


def test_api(cached):
    c = TestClient(app)
    r = c.post("/api/drawings", json={"model": cached, "lang": "en", "include": {"details": False}, "info": {"title": "Block A"}})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    assert "drawings.pdf" in r.headers["content-disposition"]
    assert c.post("/api/drawings", json={"model": cached, "status": "nope"}).status_code == 422
    assert c.post("/api/drawings", json={"model": {**cached, "elements": []}}).status_code == 422
    assert c.post("/api/drawings", json={"model": cached, "rc_options": {"main_grade": "SD99"}}).status_code == 400
