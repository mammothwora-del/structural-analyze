"""Detail sheets of the structural drawings: bar lengths, anchorage at beam ends, beam and column lines, steel pieces, trusses,
piles, connections, sheet references and scales."""
import copy
import io
import math

import numpy as np
import pytest

from structural import detailing as Dt
from structural import drawing_rc as Rc
from structural import drawing_steel as St
from structural import drawings as D
from structural.boq import quantities
from structural.drawing_sheet import AREA, Rec, Sheet, resolve
from structural.drawing_views import Ctx, pile_list, piling_plan
from structural.generator import generate
from structural.house import generate_house
from structural.report import _register_thai

pypdf = pytest.importorskip("pypdf")
EMPTY = {"rc": None, "fdn": None, "sdn": None, "stn": None}


def pages(pdf):
    return [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages]


def context(m):
    _register_thai()
    d = D._design(m, None, None)
    return Ctx(m, *d[:3]), d


@pytest.fixture(scope="module")
def building():
    return context(generate({"x_spans": [6.0, 5.0], "y_spans": [5.0], "story_heights": [3.5, 3.2], "standard": "TH"}))


@pytest.fixture(scope="module")
def house():
    return context(generate_house({}))


@pytest.fixture(scope="module")
def warehouse():
    """Default warehouse on box columns, with base plate and joint sizes entered."""
    m = generate({"type": "warehouse"})
    old = m["sections"]["COL"]
    m["sections"]["COL"] = {"shape": "box", "h": 0.25, "b": 0.25, "t": 0.012, "material": old["material"], "name": "SHS 250x250x12"}
    m["connections"] = {"base_plate": {"Bx": 0.5, "By": 0.5, "gx": 0.39, "gy": 0.39, "t": 0.03}, "truss_column": {"weld": 0.008}}
    return context(m)


def texts(rec):
    return [o[3] for o in rec.ops if o[0] == "text"]


# ------------------------------------------------------------------------------------------------------------- bar lengths
def test_bar_lengths_by_hand():
    """ACI 318-95 in psi and inches of db: fc' 240 ksc = 3414 psi, fy 4000 ksc = 56893 psi."""
    rf, fy = math.sqrt(240 * 14.2233), 4000 * 14.2233
    for bar, db, k in (("DB16", 16, 25), ("DB25", 25, 20)):
        q = Dt.lengths(bar, 240, 4000)
        ld = fy / (k * rf) * db
        assert q["ld"] == pytest.approx(ld, abs=10) and q["ld"] >= ld - 1e-6
        assert q["ld_top"] == pytest.approx(1.3 * ld, abs=10)
        assert q["lap"] == pytest.approx(1.3 * ld, abs=10)
        assert q["lap_top"] == pytest.approx(1.69 * ld, abs=10)
        assert q["ldh"] == pytest.approx(1200 / rf * fy / 60000 * db, abs=10)
        assert q["tail90"] == pytest.approx(12 * db, abs=10)
        assert q["bend"] == 6 * db
        assert all(v % 10 == 0 for kk, v in q.items() if kk in ("ld", "ld_top", "ldh", "lap", "lap_top", "lap_c"))
    assert Dt.lap_compression("DB16", 240, 4000) == pytest.approx(0.0005 * fy * 1.6)
    assert Dt.lap_compression("DB16", 200, 4000) == pytest.approx(0.0005 * fy * 1.6 * 4 / 3)        # below 3000 psi
    assert Dt.lap_compression("DB12", 240, 2400) == 30.0
    assert Dt.bend_diameter("DB28") == 8 * 28 and Dt.bend_diameter("RB9", tie=True) == 36


def test_hook_length_follows_the_stress_and_keeps_the_minimum():
    full = Dt.hook_need("DB16", 240, 4000, 1.0)
    assert Dt.hook_need("DB16", 240, 4000, 0.6) == pytest.approx(0.6 * full)
    assert Dt.hook_need("DB16", 240, 4000, 1.4) == pytest.approx(full)               # never more than fy
    assert Dt.hook_need("DB16", 240, 4000, 0.05) == 150 and Dt.hook_need("DB25", 240, 4000, 0.05) == 200


# --------------------------------------------------------------------------------------------------- beam lines and columns
def test_beam_lines_hold_every_beam_once(building, house):
    for ctx, _ in (building, house):
        lines = Dt.beam_lines(ctx)
        ids = [m.id for ln in lines for m in ln.members]
        assert len(ids) == len(set(ids))
        assert set(ids) == {m.id for m in ctx.members if m.rc and m.type == "beam" and m.horiz}
        groups = Rc.group_lines(ctx, lines)
        assert sum(len(g["lines"]) if "lines" in g else 1 for g in groups) <= len(lines)
        for ln in lines:
            for sp in ln.spans:
                assert sp["a"] < sp["b"] and sp["parts"]


def test_clear_span_is_grid_less_columns(building):
    ctx, _ = building
    ln = next(q for q in Dt.beam_lines(ctx) if q.axis == 0 and len(q.spans) == 2)
    c = ctx.model["sections"]["COL"]["h"]
    assert [round(s["b"] - s["a"], 3) for s in ln.spans] == [round(6.0 - c, 3), round(5.0 - c, 3)]
    assert [round(s["cb"] - s["ca"], 3) for s in ln.spans] == [6.0, 5.0]


def test_column_stacks_run_from_the_footing_to_the_roof(building):
    ctx, _ = building
    st = Dt.column_stacks(ctx)
    assert sum(len(q["at"]) for q in st) == 6
    for q in st:
        assert q["footing"] and [(p["z0"], p["z1"]) for p in q["parts"]] == [(0.0, 3.5), (3.5, 6.7)]


def test_anchorage_at_beam_ends(house, building):
    """200 mm columns of the house leave 200 - 40 - 9 = 151 mm for a hook; 400 mm columns are enough for the building."""
    ctx, _ = house
    ends = Dt.end_anchorage(ctx, Dt.beam_lines(ctx))
    at_col = [e for e in ends if e["support"]["col"] is not None and e["support"]["w"] == pytest.approx(0.2)]
    assert at_col and all(e["avail"] == pytest.approx(151) for e in at_col)
    for e in ends:
        assert e["status"] == ("ok" if max(e["need"].values()) <= e["avail"] + 0.5 else "short")
        assert min(e["need"].values()) >= 150 - 1e-9
    short = [e for e in ends if e["status"] == "short"]
    pts = Dt.anchorage_points(ends)
    assert short and len(pts) == len({(e["mark"], e["support"]["name"], round(e["support"]["w"], 3)) for e in short})
    assert all("151 mm available" in p for p in pts)
    ctx, _ = building
    ends = Dt.end_anchorage(ctx, Dt.beam_lines(ctx))
    assert ends and all(e["status"] == "ok" for e in ends) and not Dt.anchorage_points(ends)


def test_short_anchorage_is_an_open_point_and_red(house):
    ctx, d = house
    m = ctx.model
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(D, "_design", lambda *a: d)
        off = {k: False for k in D.PARTS}
        txt = pages(D.build_drawings(m, lang="en", status="construction", include={**off, "members": True}))
    assert "Bar anchorage, beam" in txt[0]
    assert all("PRELIMINARY - NOT FOR CONSTRUCTION" in t for t in txt)
    assert "STANDARD REINFORCEMENT DETAILS" in txt[1] and any("BEAM SCHEDULE" in t for t in txt[2:]) and any("COLUMN SCHEDULE" in t for t in txt[2:])


def test_schedule_shows_the_bars_of_the_types(building):
    ctx, (ds, _, types, _) = building
    tx = [s for r in Rc.beam_schedule(ctx, ds) for s in texts(r)]
    for t in types["beams"]:
        assert t["name"] in tx and t["rebar"]["top"].split(" ")[0] in tx and t["rebar"]["bottom"].split(" ")[0] in tx


def test_stirrups_drawn_in_the_long_section_are_the_number_written(building):
    ctx, (ds, _, types, _) = building
    lines = Dt.beam_lines(ctx)
    Dt.end_anchorage(ctx, lines)
    g = next(q for q in Rc.group_lines(ctx, lines) if len(q["line"].spans) == 1)
    rec = Rc.beam_line_view(ctx, ds, g)(50)
    t = next(t for t in types["beams"] if t["name"] == g["line"].members[0].mark)
    sp = g["line"].spans[0]
    s = t["rebar"]["stirrup_s"] if "stirrup_s" in t["rebar"] else t["rebar"]["tie_s"]
    n = next(int(x.split("-")[0]) for x in texts(rec) if f"-{t['rebar']['tie_bar']} @" in x)
    assert (n - 1) * s >= (sp["b"] - sp["a"]) - 0.1 - 2 * s                 # covers the clear span ...
    assert (n - 2) * s <= (sp["b"] - sp["a"]) - 0.1 + 1e-6                  # ... without spare ones
    assert sum(o[0] == "line" and o[6] == Rc.TIE and abs(o[1] - o[3]) < 1e-9 for o in rec.ops) == n


# ------------------------------------------------------------------------------------------------------------------- steel
@pytest.mark.parametrize("make", [lambda: generate({"type": "warehouse"}), lambda: generate_house({}), lambda: generate({"type": "truss2d"})])
def test_pieces_weigh_what_the_boq_says(make):
    """Every steel member is in one piece, and lengths and weights add up to the bill of quantities."""
    m = make()
    c = Ctx(m, EMPTY, None, None)
    ps = St.pieces(c)
    ids = [i for p in ps for mem in p["members"] for i in mem]
    assert len(ids) == len(set(ids)) and set(ids) == {q.id for q in c.members if not q.rc}
    assert sum(p["kg"] * p["n"] for p in ps) == pytest.approx(quantities(m)["totals"]["steel_mass"], rel=1e-4)
    assert len({p["mark"] for p in ps}) == len(ps)
    by = {q.id: q for q in c.members}
    for p in ps:
        for mem in p["members"]:
            assert sum(by[i].L for i in mem) * 1000 == pytest.approx(p["L"], abs=0.6)


def test_hinge_ends_a_piece():
    m = generate({"type": "warehouse"})
    c = Ctx(m, EMPTY, None, None)
    chord = next(p for p in St.pieces(c) if p["role"] == "chord" and len(p["members"][0]) > 1)
    a, b = chord["members"][0][:2]
    m = copy.deepcopy(m)
    ea, eb = (next(e for e in m["elements"] if e["id"] == i) for i in (a, b))
    node = ({ea["i"], ea["j"]} & {eb["i"], eb["j"]}).pop()
    end = "i" if eb["i"] == node else "j"
    eb["releases"] = {"i": [0] * 6, "j": [0] * 6, end: [0, 0, 0, 0, 1, 1]}
    c2 = Ctx(m, EMPTY, None, None)
    assert not any({a, b} <= set(mem) for p in St.pieces(c2) for mem in p["members"])


def test_trusses_of_the_warehouse(warehouse):
    ctx, _ = warehouse
    ts = St.trusses(ctx)
    assert len(ts) == 1 and ts[0]["n"] == 6 and ts[0]["at"] == [f"GRID {i}" for i in range(1, 7)]
    used = {i for part in ts[0]["all"] for i in (m.id for m in part)}
    assert used == {m.id for m in ctx.members if m.role in ("chord", "web")}
    tx = texts(St.truss_table(ctx, ts[0]))
    kg = sum(p["kg"] * sum(1 for mem in p["members"] if set(mem) & {m.id for m in ts[0]["members"]}) for p in St.pieces(ctx))
    assert f"{kg:,.0f}" in tx


def test_truss_is_drawn_at_true_size(warehouse):
    ctx, _ = warehouse
    t = St.trusses(ctx)[0]
    for scale in (50, 100):
        rec = St.truss_view(ctx, t)(scale)
        xs = [o[1] for o in rec.ops if o[0] == "circle"]
        assert max(xs) - min(xs) == pytest.approx(20000 / scale)             # grid A to B


def test_connections_are_drawn_only_when_entered(warehouse):
    ctx, (ds, steel, types, defl) = warehouse
    assert [s.key for s in St.steel_sheets(ctx, ds["conn"])].count("plates") >= 1
    assert "joints" in [s.key for s in St.steel_sheets(ctx, ds["conn"])]
    m = {k: v for k, v in ctx.model.items() if k != "connections"}
    c2 = Ctx(m, {k: v for k, v in ds.items() if k != "conn"}, steel, types)
    assert {s.key for s in St.steel_sheets(c2, None)} == {"steel", "trusses"}
    assert St.connection_points(c2, None) == []


def test_failed_connection_is_an_open_point(warehouse):
    ctx, (ds, *_) = warehouse
    conn = copy.deepcopy(ds["conn"])
    q = St.base_plate_groups(conn)[0]
    want = sum(len(x["items"]) for x in St.base_plate_groups(conn) if x["bad"])
    pts = [p for p in St.connection_points(ctx, conn) if p.startswith("Base plate")]
    assert sum(int(p.split(" of ")[1].split(")")[0]) for p in pts) == want
    for it in q["items"]:
        it["status"] = "fail"
    assert any(p.startswith(f"Base plate {q['name']}") for p in St.connection_points(ctx, conn))


def test_section_figures_are_true_to_scale():
    box = St.section_figure({"shape": "box", "h": 0.2, "b": 0.1, "t": 0.006}, 5)
    pts = [p for o in box.ops if o[0] == "poly" for p in o[1]]
    assert max(p[0] for p in pts) - min(p[0] for p in pts) >= 20 - 1e-6
    assert any(abs(max(p[1] for p in o[1]) - min(p[1] for p in o[1]) - 40) < 1e-6 for o in box.ops if o[0] == "poly")


# ------------------------------------------------------------------------------------------------------------------- piles
def test_pile_list(building):
    ctx, (ds, *_) = building
    ps = pile_list(ctx)
    assert [p["no"] for p in ps] == list(range(1, len(ps) + 1))
    assert len(ps) == sum(len(g["piles"]["layout"]) * len(g["nodes"]) for g in ds["fdn"]["groups"])
    for n in {p["node"] for p in ps}:
        own = [p for p in ps if p["node"] == n]
        assert np.mean([p["x"] for p in own]) == pytest.approx(ctx.xyz[n][0]) and np.mean([p["y"] for p in own]) == pytest.approx(ctx.xyz[n][1])
    tx = texts(piling_plan(ctx, ps, "T")(50))
    assert all(str(p["no"]) in tx for p in ps)


def test_pile_loads_against_the_safe_load(building):
    """Without a safe load: not checked. With one: an open point only when the largest pile load is over it."""
    ctx, (ds, steel, types, defl) = building
    assert any("no safe load" in p for p in D.open_points(ctx, ds, steel, defl))
    from structural.foundations import pile_checks
    top = ds["piles"]["summary"]["max_load"]
    for safe, bad in ((top * 1.1, False), (top / 1.27, True)):
        m = {**ctx.model, "connections": {"piles": {"safe_load": safe}}}
        d2 = {**ds, "piles": pile_checks(m, ds["res"])}
        c2 = Ctx(m, d2, steel, types)
        pts = [p for p in D.open_points(c2, d2, steel, defl) if "ile" in p]
        assert bool(pts) == bad and all("N.G. 1.27" in p for p in pts)
        tab = texts(D._pile_tables(c2, pile_list(c2), d2["piles"])[0])
        assert any(t.startswith(f"{top:.0f} kN") for t in tab) and "NOT ENTERED: piles not checked" not in tab


# ------------------------------------------------------------------------------------------------------------------ sheets
def test_references_become_sheet_numbers():
    def sheet(no, key, *txt):
        r = Rec("V", "SEE {@beams}")
        for t in txt:
            r.text(0, 0, t)
        s = Sheet("t", "T", [(r, 0, 0)], key)
        s.no = no
        return s, r
    a, ra = sheet("S-02", "standard", "{@beams}; {@steel}; {@columns}", "{@none}")
    b = [sheet(f"S-{k:02d}", "beams")[0] for k in (4, 5, 6)] + [sheet("S-07", "steel")[0], sheet("S-08", "columns")[0], sheet("S-09", "columns")[0]]
    resolve([a, *b])
    assert texts(ra) == ["S-04 to S-06; S-07; S-08, S-09", "-"] and ra.sub == "SEE S-04 to S-06"


def test_no_open_reference_is_printed(building):
    ctx, d = building
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(D, "_design", lambda *a: d)
        txt = pages(D.build_drawings(ctx.model, lang="en"))
        less = pages(D.build_drawings(ctx.model, lang="en", include={"members": False, "steel": False}))
    assert not any("{@" in t for t in txt + less)
    assert len(less) < len(txt) and not any("BEAM SCHEDULE" in t for t in less)


def test_title_block_scale():
    def view(s):
        r = Rec("V", f"SCALE 1:{s}")
        r.line(0, 0, 10, 10)
        return r
    assert Sheet("t", "T", [(view(50), 0, 0), (view(50), 0, 0)]).scale() == "1:50"
    assert Sheet("t", "T", [(view(50), 0, 0), (view(20), 0, 0)]).scale() == "AS SHOWN"
    drawn = Rec()                                                              # a schedule with drawn sections
    drawn.text(0, 0, "SCALE 1:10")
    assert Sheet("t", "T", [(view(50), 0, 0), (drawn, 0, 0)]).scale() == "AS SHOWN"


def test_all_views_stay_inside_the_frame(building, warehouse):
    ctx, (ds, *_) = building
    lines, stacks = Dt.beam_lines(ctx), Dt.column_stacks(ctx)
    Dt.end_anchorage(ctx, lines)
    for k, q in enumerate(stacks):
        q["name"] = f"CL-{k + 1}"
    sheets = Rc.column_sheets(ctx, ds, stacks) + Rc.beam_sheets(ctx, ds, lines) + St.steel_sheets(warehouse[0], warehouse[1][0]["conn"])
    assert {s.key for s in sheets} >= {"columns", "beams", "steel", "trusses", "plates"}
    for s in sheets:
        for r, x, y in s.placed:
            w, h = r.size()
            assert x >= AREA[0] - 0.5 and y >= AREA[1] - 0.5 and x + w <= AREA[2] + 0.5 and y + h <= AREA[3] + 0.5, (s.title_en, r.title)
