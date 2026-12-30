"""Bar cut list (bar_list.py, bar_shapes.py, bar_cutting.py): cut lengths by hand, numbers against the take-off, laps, and the cutting plan against an exact search."""
import io
import itertools
import math
import random
from collections import Counter, defaultdict

import numpy as np
import pytest

from structural import bar_shapes as S
from structural.bar_cutting import cutting_plan
from structural.bar_list import bar_list, options, split
from structural.bar_list_out import bar_list_pdf, bar_list_xlsx
from structural.detailing import lengths
from structural.generator import generate
from structural.house import generate_house
from structural.rc_quantities import KG_M, designs


@pytest.fixture(scope="module")
def house():
    m = generate_house({})
    return m, bar_list(m)


@pytest.fixture(scope="module")
def building():
    m = generate({"n_levels": 3, "n_x": 3, "n_y": 2})
    return m, bar_list(m)


def pick(r, part, pos=None, bar=None):
    return [x for x in r["rows"] if x["part"] == part and pos in (None, x["pos"]) and bar in (None, x["bar"])]


# ------------------------------------------------------------------ cut lengths by hand
def test_ninety_degree_hook():
    """DB16: bend diameter 6 db = 96 mm, centre line radius 56 mm; leg 12 db + 48 + 16 = 256 mm outside, 255 in the list."""
    assert S.hook90("DB16") == pytest.approx(0.256)
    b = S.hooked("DB16", 2.0, S.hook90("DB16"))
    assert b["dims"] == [255, 2000] and b["kind"] == "L"
    assert b["cut"] == pytest.approx((255 - 8 - 56) / 1000 + (2000 - 8 - 56) / 1000 + math.pi / 2 * 0.056, abs=1e-9)
    u = S.hooked("DB16", 2.0, 0.255, 0.255)
    assert u["kind"] == "U" and u["cut"] == pytest.approx(2 * (0.255 - 0.064) + (2.0 - 0.128) + math.pi * 0.056, abs=1e-9)
    assert S.hook90("DB28") == pytest.approx(17 * 0.028)                      # above DB25 the bend is 8 db


def test_stirrup_and_crosstie():
    """RB9, 4 db bend: radius 22.5 mm, tail 75 mm. Straights between the tangent points, three quarter bends, two bends of 135 degrees."""
    s = S.stirrup("RB9", 0.12, 0.47)
    a, b = 0.111, 0.461
    assert s["cut"] == pytest.approx(2 * (a - 0.045) + 2 * (b - 0.045) + 3 * math.pi / 2 * 0.0225 + 2 * 0.75 * math.pi * 0.0225 + 0.15, abs=1e-9)
    c = S.crosstie("RB9", 0.32)
    assert c["cut"] == pytest.approx(0.32 - 0.009 - 0.045 + 2 * 0.75 * math.pi * 0.0225 + 0.15, abs=1e-9)


@pytest.mark.parametrize("turns", [[90, 90], [35, -35], [59, -31.5, -90], [-90, 45]])
def test_bent_bar_against_a_drawn_centre_line(turns):
    """The centre line drawn as straights and arcs, its length and its outside legs measured."""
    bar, legs = "DB12", [0.3, 1.2, 0.8, 0.25][:len(turns) + 1]
    r, db = S.radius(bar), 0.012
    t = [r * math.tan(math.radians(abs(a)) / 2) for a in turns] + [0.0]
    L = sum(v - (t[k - 1] if k else 0) - t[k] for k, v in enumerate(legs)) + sum(r * math.radians(abs(a)) for a in turns)
    P, d = [(0.0, 0.0)], 0.0
    for v, a in zip(legs, [*turns, 0]):
        P.append((P[-1][0] + v * math.cos(d), P[-1][1] + v * math.sin(d)))
        d += math.radians(a)
    b = S.polyline(bar, P)
    assert b["cut"] == pytest.approx(L, abs=0.0051 * len(legs))               # dimensions are rounded to 5 mm
    e = [0.0] + [db / 2 * math.tan(math.radians(abs(a)) / 2) for a in turns] + [0.0]
    assert b["dims"] == pytest.approx([1000 * (v + e[k] + e[k + 1]) for k, v in enumerate(legs)], abs=2.6)
    assert [abs(x) for x in b["turns"]] == pytest.approx([abs(a) for a in turns], abs=0.5)


def test_a_bar_turned_over_has_the_same_mark():
    from structural.bar_list import _marks
    r = {"cat": "stair", "bar": "DB10", "grade": "SD40", "kind": "bent", "cut": 1.73}
    rows = [{**r, "dims": [500, 1225], "turns": [31.0]}, {**r, "dims": [500, 1225], "turns": [-31.0]}, {**r, "dims": [1225, 500], "turns": [31.0]}, {**r, "dims": [500, 1225], "turns": [29.0]}]
    _marks(rows)
    assert [x["mark"] for x in rows] == ["601", "601", "601", "602"]


def test_long_bars_are_split_with_laps_in_their_zones():
    zones = [(8.0, 9.5), (14.0, 15.5), (20.0, 21.5)]
    parts, wrong = split("DB20", 0.0, 27.0, 0.32, 0.32, 10.0, 0.9, zones)
    assert wrong == 0 and parts[0][0] == 0.0 and parts[-1][1] == 27.0
    for k, (a, b, h0, h1) in enumerate(parts):
        assert S.hooked("DB20", b - a, h0, h1)["cut"] <= 10.0 + 1e-6
        assert (h0 > 0) == (k == 0) and (h1 > 0) == (k == len(parts) - 1)
    for p, q in zip(parts, parts[1:]):
        assert p[1] - q[0] == pytest.approx(0.9)
        assert any(a - 1e-9 <= q[0] and p[1] <= b + 1e-9 for a, b in zones)
    assert split("DB20", 0.0, 9.0, 0.32, 0.32, 10.0, 0.9)[0] == [(0.0, 9.0, 0.32, 0.32)]
    assert split("DB20", 0.0, 24.0, 0.0, 0.0, 10.0, 0.9, [(0.5, 1.6)])[1] > 0    # no zone in reach: said so


# ------------------------------------------------------------------ the cutting plan
def _exact(demand, stocks):
    """Least length bought, by a search over every way to fill a bar (small cases only)."""
    from functools import lru_cache
    L = sorted(demand, reverse=True)

    @lru_cache(None)
    def best(left):
        if not any(left):
            return 0
        k = next(i for i, n in enumerate(left) if n)                          # the longest piece left goes on the next bar
        out = math.inf
        for s in stocks:
            for q in itertools.product(*(range(min(n, s // l) + 1) for n, l in zip(left, L))):
                if q[k] and sum(a * l for a, l in zip(q, L)) <= s:
                    out = min(out, s + best(tuple(n - a for n, a in zip(left, q))))
        return out
    return best(tuple(demand[l] for l in L))


def test_plan_is_the_best_there_is_in_small_cases():
    rnd = random.Random(7)
    for k in range(25):
        demand = {rnd.randrange(150, 950, 10): rnd.randint(1, 4) for _ in range(rnd.randint(2, 4))}
        stocks = [1000] if k % 2 else [1000, 1200]
        p = cutting_plan(demand, stocks)
        assert Counter(v for _, cuts in p["bars"] for v in cuts) == Counter(demand)
        assert all(sum(cuts) <= s and s in stocks for s, cuts in p["bars"])
        assert p["lower"] <= p["bought"] == sum(s for s, _ in p["bars"]) == _exact(demand, tuple(stocks))


def test_plan_of_a_large_job_is_close_to_the_lower_bound():
    rnd = random.Random(3)
    demand = {rnd.randrange(600, 9900, 10): rnd.randint(5, 300) for _ in range(35)}
    p = cutting_plan(demand, [10000, 12000])
    assert Counter(v for _, cuts in p["bars"] for v in cuts) == Counter(demand)
    assert p["used"] <= p["lower"] <= p["bought"] <= 1.005 * p["lower"]
    q = cutting_plan({10500: 3, 4000: 5}, [10000])
    assert q["too_long"] == {10500: 3} and sum(len(c) for _, c in q["bars"]) == 5


# ------------------------------------------------------------------ whole models
@pytest.mark.parametrize("which", ["house", "building"])
def test_sums_marks_and_plan(which, request):
    m, r = request.getfixturevalue(which)
    rows, t = r["rows"], r["totals"]
    assert rows and not r["errors"]
    for x in rows:
        assert x["total"] == x["n"] * x["pieces"] and x["pieces"] == len(x["where"])
        assert x["kg"] == pytest.approx(x["total"] * x["cut"] * KG_M[x["bar"]]) and x["cut"] <= 10.0
        assert round(x["cut"] * 100, 6) == round(x["cut"] * 100)              # whole centimetres
        assert x["pos_th"] and x["title_th"] and x["shape_th"]
    shapes = defaultdict(set)                                                 # one mark = one bar
    for x in rows:
        shapes[x["mark"]].add((x["cat"], x["bar"], x["grade"], x["kind"], tuple(x["dims"]), tuple(map(abs, x["turns"])), x["cut"]))
    assert all(len(v) == 1 for v in shapes.values()) and len(set.union(*shapes.values())) == len(shapes) == t["marks"]
    made = Counter()
    for p in r["plan"]:
        for q in p["patterns"]:
            assert q["rest"] >= -1e-9 and sum(c["cut"] * c["n"] for c in q["cuts"]) + q["rest"] == pytest.approx(q["stock"])
            for c in q["cuts"]:
                made[c["mark"]] += c["n"] * q["n"]
        assert p["used"] <= p["lower"] + 1e-9 <= p["bought"] + 2e-9 and p["bought"] <= 1.01 * p["lower"]
    assert made == Counter({k: sum(x["total"] for x in rows if x["mark"] == k) for k in shapes})
    assert t["kg"] == pytest.approx(sum(x["kg"] for x in rows)) == pytest.approx(sum(c["kg"] for c in r["categories"]))
    assert t["bought_kg"] == pytest.approx(sum(x["kg"] for x in r["order"])) and t["bars"] == sum(x["n"] for x in r["order"])
    for c in r["compare"]:                                                    # what the BOQ needs on top of its net weight
        assert c["boq_kg"] * (1 + c["allow"] / 100) >= c["bought_kg"] - 1e-6 >= c["list_kg"] - 1e-3


@pytest.mark.parametrize("which", ["house", "building"])
def test_numbers_of_bars_are_those_of_the_take_off(which, request):
    """Bars that the two lists count one by one: stirrups, ties, mats, bottom bars of slabs, distribution bars of stairs."""
    m, r = request.getfixturevalue(which)
    same = lambda pos: pos.startswith(("stirrups", "inner", "ties", "crossties", "bottom")) or pos == "distribution"           # noqa: E731
    mine, boq = Counter(), Counter()
    for x in r["rows"]:
        if same(x["pos"]) and not (x["cat"] in ("beam", "ground_beam") and x["pos"] == "bottom") and x["cat"] != "stair" or x["pos"] == "distribution":
            mine[x["cat"], x["bar"], "tie" if x["kind"] in ("stirrup", "crosstie") else "bar"] += x["total"]
    for b in designs(m)[1]["bars"]:
        if b["ok"] and (same(b["pos_en"]) and not (b["cat"] in ("beam", "ground_beam") and b["pos_en"] == "bottom") and b["cat"] != "stair" or b["pos_en"] == "distribution"):
            boq[b["cat"], b["bar"], "tie" if "ปลอก" in b["pos"] else "bar"] += b["n"] * b["pieces"]
    assert mine == boq and sum(mine.values()) > 1000


def test_column_bars_of_the_house(house):
    """CL-1: from the mat of the footing to the roof beams with a lap in both storeys."""
    m, r = house
    main = pick(r, "CL-1", "main")
    ends = [tuple(float(v) for v in x["piece"].split("EL ")[1].split(" to ")) for x in main]
    lap = lengths("DB16", 240.0, 4000.0)["lap"] / 1000
    assert [x["kind"] for x in main] == ["L", "straight", "L"] and all(x["n"] == 4 and x["pieces"] == 10 for x in main)
    for (a, b), (c, d) in zip(ends, ends[1:]):
        assert b - c == pytest.approx(lap, abs=0.011) and a < c < b < d
    z = {n["id"]: n["z"] for n in m["nodes"]}
    top = max(max(z[e["i"]], z[e["j"]]) for e in m["elements"] if e["section"] == "COL")
    assert ends[-1][1] == pytest.approx(top - 0.04, abs=0.006)
    for x, (a, b) in zip(main, ends):
        assert max(x["dims"]) == pytest.approx((b - a) * 1000, abs=11)
    fewer = bar_list(m, {"laps": "long"})
    assert fewer["totals"]["laps"] < r["totals"]["laps"] and fewer["totals"]["kg"] < r["totals"]["kg"]
    assert all(x["cut"] <= 10 for x in fewer["rows"])


def test_beam_bars_of_the_house(house):
    """Outside length of the pieces less the lap = the building between the outer column lines + half a 200 mm column at both ends - cover and stirrup."""
    m, r = house
    xyz = {n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}
    spans = _extents(m, xyz)
    # two L pieces over the whole building; found by shape, the numbers of the marks move with the loads
    parts = sorted({x["part"] for x in r["rows"] if x["part"].startswith("BL-") and x["level"] == "FL2" and x["bar"] == "DB16" and x["kind"] == "L"})
    assert len(parts) >= 4
    seen = set()
    for part in parts:
        for pos in ("top", "bottom"):
            p = pick(r, part, pos, "DB16")
            assert len(p) == 2 and all(x["kind"] == "L" for x in p)
            L = sum(max(x["dims"]) for x in p) / 1000 - lengths("DB16", 240.0, 4000.0)["lap_top" if pos == "top" else "lap"] / 1000    # top bars lie over more than 300 mm of concrete
            fits = [round(float(span), 2) for span in spans if abs(L - (span + 0.2 - 2 * (0.04 + 0.009))) < 0.012]
            assert fits, (part, pos, L)
            seen.update(fits)
    assert seen == {11.0, 11.5}                                                # beam lines in both directions
    assert r["warnings"] and "B-2" in r["warnings"][-1]                       # hooks longer than the 200 mm columns allow


def _extents(m, xyz):
    """Lengths of the floor plan in x and y between the outer column lines."""
    C = np.array([xyz[e["i"]][:2] for e in m["elements"] if e["type"] == "column"])
    return np.ptp(C[:, 0]), np.ptp(C[:, 1])


def test_footing_bars_of_the_house(house):
    m, r = house
    g = designs(m)[0]["fdn"]["groups"][0]
    c, t = g["cover"] / 100, g["t"]
    for ax, size in (("X", g["B"]), ("Y", g["L"])):
        x = next(v for v in r["rows"] if v["cat"] == "footing" and v["pos"] == f"bottom, along {ax}")
        assert x["dims"][1] == pytest.approx((size - 2 * c) * 1000, abs=1) and x["n"] == g["rebar"][ax.lower()]["n"]
        assert x["dims"][0] / 1000 <= t - c and x["total"] == x["n"] * sum(1 for s in m["supports"] if s.get("footing"))


def test_options(house):
    m, r = house
    both = bar_list(m, {"stock": {"all": [10, 12]}})
    assert {b["stock"] for b in both["order"]} == {10.0, 12.0} and both["totals"]["bought_kg"] < r["totals"]["bought_kg"]
    one = bar_list(m, {"stock": {"DB16": [12]}})
    assert {(b["bar"], b["stock"]) for b in one["order"]} == {("RB9", 10.0), ("DB10", 10.0), ("DB12", 10.0), ("DB16", 12.0)}
    phase = bar_list(m, {"group": "phase"})
    assert {p["key"] for p in phase["plan"]} == {c["key"] for c in r["categories"]}
    assert phase["totals"]["kg"] == pytest.approx(r["totals"]["kg"]) and phase["totals"]["bought_kg"] > r["totals"]["bought_kg"]
    assert bar_list(m, {"keep": 0.3})["totals"]["spare_kg"] > r["totals"]["spare_kg"]
    fine = bar_list(m, {"round": 1})
    assert r["totals"]["kg"] - 0.01 * r["totals"]["pieces"] * 1.6 < fine["totals"]["kg"] < r["totals"]["kg"]
    for bad in ({"stock": {"all": [2]}}, {"stock": {"DB99": [10]}}, {"laps": "none"}, {"round": 7}, {"keep": 0}, {"group": "x"}):
        with pytest.raises(ValueError):
            options(bad)
    assert options({"stock": {"all": []}})["stock"] == {"all": [10.0]}


def test_failing_parts_are_left_out_and_said_so():
    m = generate_house({"stair_thickness": 0.15})                             # waist too thin
    r = bar_list(m)
    assert not any(x["cat"] == "stair" for x in r["rows"]) and any(x["cat"] == "stair" and not x["included"] for x in r["missing"])
    q = bar_list(m, {"include_failing": True})
    assert any(x["cat"] == "stair" for x in q["rows"]) and all(x["included"] for x in q["missing"] if x["cat"] == "stair")


def test_seismic_frame_and_walls():
    import test_ductile as D
    import test_wall_outputs as W
    r = bar_list(D.frame(level="special"), {"include_failing": True})
    assert {"ties", "stirrups", "top", "bottom", "main"} <= {x["pos"] for x in r["rows"]}
    assert "2h" in " ".join(r["notes"])
    m = W._model()
    w = bar_list(m, {"include_failing": True})
    v = [x for x in w["rows"] if x["cat"] == "wall" and x["pos"].startswith("vertical")]
    start = [x for x in w["rows"] if x["pos"].endswith("starters in the footing")]
    assert v and sum(x["total"] for x in v) == sum(b["n"] * b["pieces"] for b in designs(m)[1]["bars"] if b["cat"] == "wall" and b["pos_en"].startswith("vertical"))
    assert start and all(x["kind"] == "L" for x in start)


def test_model_without_concrete():
    from structural.structures import generate_truss2d
    r = bar_list(generate_truss2d({}))
    assert r["rows"] == r["plan"] == r["order"] == [] and r["totals"]["bars"] == 0


# ------------------------------------------------------------------ files
def test_excel_file(house):
    import openpyxl
    m, r = house
    wb = openpyxl.load_workbook(io.BytesIO(bar_list_xlsx(m)))
    assert wb.sheetnames == ["สรุปสั่งซื้อ", "รายการตัดดัด", "แผนตัด"]
    order, lst, cut = wb.worksheets
    assert len(lst._images) == len(r["rows"])                                 # a picture of every shape
    f = [c.value for s in wb.worksheets for row in s.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert any("SUMIFS" in x or "SUMIF" in x for x in f) and not any("#REF" in x for x in f)
    head = {c.value: c.column for c in lst[3] if c.value}
    marks = [str(lst.cell(k, 1).value) for k in range(4, lst.max_row + 1) if isinstance(lst.cell(k, head["ยาวตัด (ม.)"]).value, (int, float))]
    assert Counter(marks) == Counter(x["mark"] for x in r["rows"])


@pytest.mark.parametrize("lang", ["th", "en"])
def test_pdf_file(house, lang):
    import pypdf
    m, r = house
    pages = pypdf.PdfReader(io.BytesIO(bar_list_pdf(m, lang=lang, project={"project": "Test house 7"}))).pages
    txt = " ".join(p.extract_text() for p in pages)
    assert len(pages) >= 5 and "Test house 7" in txt
    assert all(x["mark"] in txt for x in r["rows"]) and f"{r['totals']['bars']:,}" in txt


def test_api(house):
    from fastapi.testclient import TestClient

    from structural.api import app
    m, r = house
    with TestClient(app) as c:
        q = c.post("/api/bar-list", json={"model": m, "options": {}, "rc_options": {}})
        assert q.status_code == 200 and q.json()["totals"]["bars"] == r["totals"]["bars"]
        x = c.post("/api/bar-list/xlsx", json={"model": m})
        assert x.content[:2] == b"PK" and x.headers["content-disposition"].endswith('bar-cut-list.xlsx"')
        p = c.post("/api/bar-list/pdf", json={"model": m, "lang": "en"})
        assert p.content[:4] == b"%PDF"
        bad = c.post("/api/bar-list", json={"model": m, "options": {"stock": {"all": [1]}}})
        assert 400 <= bad.status_code < 500 and "3 and 18 m" in bad.text
