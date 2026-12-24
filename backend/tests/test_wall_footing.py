"""Footings under RC walls: statics of the common footing, soil pressure and pile loads against closed forms, the choice of the
size, which columns share the footing, and what is refused."""
import json
import math

import numpy as np
import pytest
from structural.analysis import analyze
from structural.rc_design import BARS, KGF_PER_KN
from structural.wall_design import wall_design
from structural.wall_footing import Area, _pile_group, wall_footing_design, wall_footing_nodes, wall_plans
from structural.wall_footing_draw import outline
from test_draw_panels import _floor, _wall_x, _wall_y
from test_wall_design import _model

GAMMA_C = 24.0


def _spread(m, qa=100.0, **o):
    m["settings"]["allowable_bearing"] = qa
    m["foundation_design"] = {"type": "spread"}
    m["wall_footing"] = o
    return m


def _piles(m, safe=None, **o):
    m["connections"] = {"piles": {"size": 0.22, "spacing": 0.66, **({"safe_load": safe} if safe else {})}}
    m["wall_footing"] = o
    return m


def _one(m):
    r = analyze(m)
    d = wall_footing_design(m, None, r, wall_design(m, None, r))
    json.dumps(d, allow_nan=False)
    assert len(d["groups"]) == 1, d["not_covered"]
    return r, d, d["groups"][0]


def _chk(g, k):
    return next(c for c in g["checks"] if c["id"] == k)


# ------------------------------------------------------------------------------------------- pressure and piles
def test_linear_and_no_tension_pressure():
    a = Area([(-2.0, -0.5, 2.0, 0.5)])
    p = a.pressure(400.0, 400 * 0.2, 0.0)
    assert (p["qmax"], p["qmin"]) == (pytest.approx(100 * (1 + 6 * 0.2 / 4)), pytest.approx(100 * (1 - 6 * 0.2 / 4)))
    p = a.pressure(400.0, 400 * 1.2, 0.0)                                         # e > L/6: triangle over 3 (L/2 - e)
    assert p["partial"] and p["qmax"] == pytest.approx(2 * 400 / (3 * 0.8 * 1.0), rel=0.01)
    assert p["contact"] == pytest.approx(3 * 0.8 / 4, abs=0.02)
    assert not a.pressure(400.0, 400 * 2.05, 0.0)["ok"] and not a.pressure(-10.0, 0, 0)["ok"]


def test_area_of_strips_that_cross_is_counted_once():
    a = Area([(-3, -0.5, 3, 0.5), (-0.5, -0.5, 0.5, 4)])
    assert a.A == pytest.approx(6 + 1 * 3.5)
    assert a.cy == pytest.approx(3.5 * 2.25 / 9.5)
    e = outline(a.rects)
    assert len(e) == 8 and sum(abs(x2 - x1) + abs(y2 - y1) for x1, y1, x2, y2 in e) == pytest.approx(2 * (6 + 4.5))
    p = a.pressure(950.0, 0.0, 950 * a.cy)
    assert p["qmax"] == pytest.approx(100) and p["qmin"] == pytest.approx(100)
    F, M = a.beyond(p, 0, -0.5, 0.0)
    assert F == pytest.approx(250, rel=1e-6) and M == pytest.approx(250 * 1.25, rel=1e-6)


def test_pile_group_is_in_equilibrium():
    xy = np.array([(-2, -0.3), (-2, 0.3), (2, -0.3), (2, 0.3), (0, 3.0), (0.6, 3.0)])
    P, un = _pile_group(xy, 600.0, 90.0, 300.0)
    assert (P.sum(), P @ xy[:, 0], P @ xy[:, 1]) == (pytest.approx(600), pytest.approx(90), pytest.approx(300)) and un < 1e-6
    P, un = _pile_group(np.array([(-1.0, 0.0), (1.0, 0.0)]), 100.0, 0.0, 12.0)
    assert un == pytest.approx(12) and P.sum() == pytest.approx(100)


# ------------------------------------------------------------------------------------------- strip on soil
def _wall(N=400.0, H=0.0, V=0.0, L=4.0):
    """One free wall; the loads in the middle of its top spread evenly over the rigid footing."""
    return _model([], [_wall_y(0, 0, L)], [((0.0, 0.0, 3.0), (H / 2, V / 2, -N / 2)), ((L, 0.0, 3.0), (H / 2, V / 2, -N / 2))])[0]


def test_strip_under_a_concentric_wall_by_hand():
    m = _spread(_wall(), 100.0)
    _, d, g = _one(m)
    B, t = g["B"], g["t"]
    A = B * (4 + (B - 0.2))
    assert g["area"] == pytest.approx(A)
    D = 23.5 * 0.2 * 4 * 3
    assert g["service"]["qmax"] == pytest.approx((D + 400 + GAMMA_C * t * A) / A, rel=1e-6)
    assert _chk(g, "bearing_soil")["ratio"] <= 1
    B2 = B - 0.05                                                                 # the next narrower strip does not carry the load
    A2 = B2 * (4 + B2 - 0.2)
    assert (D + 400 + GAMMA_C * t * A2) / A2 > 100
    net, a = (1.4 * D + 1.7 * 400) / A, B / 2 - 0.1
    assert _chk(g, "flexure_T")["demand"] == pytest.approx(net * a * a / 2, rel=1e-6)
    dT = g["d"]["T"]
    assert _chk(g, "shear_T")["demand"] == pytest.approx(net * (a - dT / 100), rel=1e-6)
    As = g["rebar"]["T"]["As"]
    x = As * g["fy"] / (0.85 * g["fc"] * 100)
    assert _chk(g, "flexure_T")["capacity"] == pytest.approx(0.9 * As * g["fy"] * (dT - x / 2) / 100 / KGF_PER_KN, rel=1e-6)
    assert dT == pytest.approx(t * 100 - 7.5 - BARS[g["rebar"]["T"]["bar"]][0] / 2)
    assert g["status"] == "ok" and d["summary"]["n_not_covered"] == 0


def test_lateral_load_tips_the_strip_to_the_right_side():
    """H at the top along +x: the resultant moves to +x by H (3 + t) / N, and the pressure is that of a rigid strip."""
    m = _spread(_wall(H=20.0), 200.0, B=1.0, t=0.4)
    r, _, g = _one(m)
    B, L, t = 1.0, 4.8, 0.4
    N = 23.5 * 0.2 * 4 * 3 + 400 + GAMMA_C * B * L * t
    M = 20 * (3 + t)
    assert g["service"]["qmax"] == pytest.approx(N / (B * L) + M * 6 / (B * L ** 2), rel=1e-4)
    fs = _chk(g, "overturning")["capacity"]
    assert fs == pytest.approx((L / 2) / (M / N), rel=1e-4)
    P = wall_plans(m)[0]
    from structural.wall_footing import _rects
    a = Area(_rects(P, B, lambda s, e: 0.4))
    R = {k: np.array(v) for k, v in r["cases"]["LL"]["reactions"].items()}
    xyz = {**{n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}, **r["mesh"]["nodes"]}
    Sx = sum(v[2] * P.xy(np.array(xyz[k]))[0] - v[4] - t * v[0] for k, v in R.items())       # moment of the reactions about the middle of the base
    assert Sx == pytest.approx(M, rel=1e-5) and a.A == pytest.approx(B * L)


def test_load_across_the_wall_needs_a_wider_strip():
    B = [_one(_spread(_wall(V=v), 100.0))[2]["B"] for v in (0.0, 15.0)]
    assert B[1] > B[0]
    m = _spread(_wall(N=60.0, V=400.0), 100.0)
    _, d, g = _one(m)
    assert g["status"] == "fail" and any("outside the footing" in f["text"] for f in g["flags"]) and g["figures"] == {}


def test_without_a_bearing_pressure_the_width_is_not_designed():
    m = _spread(_wall(), None)
    _, d, g = _one(m)
    assert g["status"] == "not_covered" and any("allowable bearing" in f["text"] for f in g["flags"]) and not g["rebar"]
    _, d, g = _one(_spread(_wall(), None, B=1.2))
    assert g["status"] == "not_covered" and g["rebar"] and "cannot be checked" in g["flags"][0]["text"]


def test_the_strip_runs_through_a_door_as_a_beam():
    doors = lambda gap: _spread(_model([_floor(0, 8, 0, 4, 3)], [_wall_y(0, 0, 4 - gap / 2), _wall_y(0, 4 + gap / 2, 8), _wall_y(4, 0, 8)])[0], 60.0)      # noqa: E731
    d = {}
    for gap in (1.0, 3.0):
        m = doors(gap)
        r = analyze(m)
        d[gap] = wall_footing_design(m, None, r, wall_design(m, None, r))
    one = next(g for g in d[1.0]["groups"] if len(g["places"][0]["walls"]) == 2)
    assert one["segments"][0]["gaps"] == [[pytest.approx(-0.5), pytest.approx(0.5)]] and one["rebar"]["top"]
    net = _chk(one, "flexure_top")
    q = _chk(one, "flexure_T")["detail"]["net pressure (kN/m²)"]
    assert net["demand"] >= q * one["B"] * 1.0 ** 2 / 8 * 0.999                     # at least the span of the opening
    assert sum(len(g["places"]) for g in d[1.0]["groups"]) == 2 and sum(len(g["places"]) for g in d[3.0]["groups"]) == 3      # too wide: two footings


def test_walls_that_meet_share_one_footing_and_crooked_ones_are_refused():
    m = _spread(_model([_floor(0, 5, 0, 4, 3)], [_wall_y(0, 0, 5), _wall_x(0, 0, 4), _wall_y(4, 0, 5)])[0], 80.0)
    _, d, g = _one(m)
    B = g["B"]
    assert g["area"] == pytest.approx(2 * B * (5 + B / 2 + (B - 0.2) / 2) + B * (4 - B)) and len(g["segments"]) == 3
    skew = [(5.0, 0.0, 0.0), (8.0, 3.0, 0.0), (8.0, 3.0, 3.0), (5.0, 0.0, 3.0)]
    m = _spread(_model([], [_wall_y(0, 0, 5), skew])[0])
    r = analyze(m)
    d = wall_footing_design(m, None, r)
    assert not d["groups"] and "90 degrees" in d["not_covered"][0]["reason"]


def test_overlapping_strips_are_an_error():
    m = _spread(_model([_floor(0, 5, 0, 0.8, 3)], [_wall_y(0, 0, 5), _wall_y(0.8, 0, 5)])[0], 25.0)
    r = analyze(m)
    d = wall_footing_design(m, None, r, wall_design(m, None, r))
    assert d["summary"]["ok"] == 0 and all(any("overlaps" in f["text"] for f in g["flags"]) for g in d["groups"])


# ------------------------------------------------------------------------------------------- piles
def test_piles_along_a_wall_by_hand():
    m = _piles(_wall(N=800.0), 150.0)
    _, d, g = _one(m)
    xy = np.array(g["piles"]["layout"])
    D = 23.5 * 0.2 * 4 * 3
    W = GAMMA_C * g["volume"]
    n = len(xy)
    assert g["service"]["max"] == pytest.approx((D + 800 + W) / n, rel=1e-5) and g["service"]["max"] <= 150
    assert abs(xy.sum(axis=0)).max() < 1e-6 and g["B"] == pytest.approx(0.66 + 2 * 0.22)
    gap = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1)) + 9 * np.eye(n)
    assert gap.min() >= 0.66 - 1e-6
    P = (1.4 * D + 1.7 * 800 + 1.4 * W) / n
    u = 0.33 - 0.1
    b = _chk(g, "flexure_T")["detail"]["width per pile (m)"]
    a = g["B"] / 2 - 0.1
    assert b <= 0.22 + 2 * u + 1e-9
    assert _chk(g, "flexure_T")["demand"] == pytest.approx(P * u / b - 1.4 * GAMMA_C * g["t"] * a * a / 2, rel=1e-5)
    assert g["status"] == "ok" and _chk(g, "depth")["ratio"] <= 1
    weak = _one(_piles(_wall(N=800.0), 60.0))[2]
    assert weak["piles"]["n"] > n and weak["service"]["max"] <= 60


def test_pile_load_without_a_safe_load_is_not_called_checked():
    m = _piles(_wall())
    _, d, g = _one(m)
    assert g["pile_load"] == "not_checked" and not any(c["id"] == "pile_load" for c in g["checks"])
    assert any("NOT CHECKED" in f["text"] and f["level"] == "warn" for f in g["flags"]) and any("NOT GIVEN" in n for n in d["notes"])


def test_piles_in_tension_are_not_covered():
    m = _piles(_wall(N=30.0, H=60.0), 300.0)
    _, d, g = _one(m)
    assert g["status"] == "not_covered" and any("tension" in f["text"] for f in g["flags"])


# ------------------------------------------------------------------------------------------- columns on the strip
def _frame(**more):
    """A wall between two columns of a frame, and two columns away from it; pads under all of them."""
    cols = [(0.0, 0.0), (5.0, 0.0), (0.0, 5.0), (5.0, 5.0)]
    mem = [("column", (x, y, 0.0), (x, y, 3.0), "R") for x, y in cols]
    mem += [("beam", (cols[a][0], cols[a][1], 3.0), (cols[b][0], cols[b][1], 3.0), "R") for a, b in ((0, 1), (1, 3), (3, 2), (2, 0))]
    m, at = _model([_floor(0, 5, 0, 5, 3)], [_wall_y(0, 0, 5)], members=mem)
    m["materials"]["C"].update(kind="concrete", fck=24)
    m["supports"] = [{"node": at[x, y, 0.0], "type": "fixed", "dofs": [1] * 6, "footing": {"B": 1.0, "L": 1.0, "t": 0.4, "label": f"P{i + 1}"}} for i, (x, y) in enumerate(cols)]
    m["loads"] = [{"case": "LL", "kind": "area", "slabs": ["S1"], "q": 20.0}]
    m.update(more)
    return m, at


def test_columns_at_the_ends_of_a_wall_stand_on_its_footing():
    m, at = _frame()
    on = wall_footing_nodes(m)
    assert set(on) == {at[0.0, 0.0, 0.0], at[5.0, 0.0, 0.0]}
    r, d, g = _one(_spread(m, 60.0))
    assert {c["label"] for c in g["columns"]} == {"P1", "P2"} and g["columns"][0]["cx"] == pytest.approx(0.3)
    R = sum(np.array(v)[2] for k, v in r["cases"]["LL"]["reactions"].items() if k in on or k in r["mesh"]["wall_base"]["W1"])
    D = sum(np.array(v)[2] for k, v in r["cases"]["DL"]["reactions"].items() if k in on or k in r["mesh"]["wall_base"]["W1"])
    assert g["service"]["N"] == pytest.approx(R + D + GAMMA_C * g["volume"], rel=1e-6)                     # wall and columns together
    assert g["B"] >= 0.3 + 0.1 and min(r_[0] for r_ in g["rects"]) <= -2.5 - 0.25 + 1e-9


def test_these_columns_have_no_pad_of_their_own():
    from structural.footing_design import footing_design
    from structural.foundations import pile_checks
    m, at = _frame()
    r = analyze(m)
    d = footing_design(m, None, r)
    assert sorted(f["label"] for f in d["footings"]) == ["P3", "P4"] and any("P1, P2" in n and "wall" in n for n in d["notes"])
    q = pile_checks(m, r)
    assert sorted(f["label"] for f in q["footings"]) == ["P3", "P4"]


def test_a_pad_in_the_way_is_an_error():
    m, at = _frame()
    m["supports"][2]["footing"].update(L=9.5)
    _, d, g = _one(_spread(m, 60.0))
    assert g["status"] != "ok" and any("P3" in f["text"] for f in g["flags"])


def test_wall_bars_need_room_in_the_footing_and_figures_are_drawn():
    _, d, g = _one(_spread(_wall()))
    w, c = g["rebar"]["wall"], _chk(g, "dowel_ld")
    assert w["bar"] in BARS and c["ratio"] <= 1 and c["capacity"] == pytest.approx(g["t"] * 100 - 7.5 - BARS[g["rebar"]["T"]["bar"]][0] - BARS[g["rebar"]["L"]["bar"]][0])
    assert all(v.startswith("<svg") and "nan" not in v for v in g["figures"].values()) and set(g["figures"]) == {"plan", "section"}


def test_typed_in_sizes_are_kept_and_checked():
    _, _, g = _one(_spread(_wall(N=900.0), 100.0, B=0.8, t=0.3))
    assert (g["B"], g["t"], g["status"]) == (0.8, 0.3, "fail") and g["governing"]["id"] == "bearing_soil"
    _, _, g = _one(_spread(_wall(), 100.0, B=0.2))
    assert g["status"] == "not_covered" and "hardly wider than the wall" in g["flags"][0]["text"]
    with pytest.raises(ValueError, match="must be > 0"):
        _one(_spread(_wall(), 100.0, t=-1))
    assert math.isfinite(g["area"])


# ------------------------------------------------------------------------------------------- sizes typed in that cannot work
@pytest.mark.parametrize("typed, says", [({"B": 0.30}, "no room for bars"), ({"B": 0.60}, "does not hold 2 row(s) of piles, which need 0.98 m"),
                                         ({"B": 0.90, "rows": 3}, "3 row(s) of piles, which need 1.64 m"), ({"t": 0.12}, "no depth above the bars")])
def test_impossible_sizes_are_refused_with_the_reason(typed, says):
    m = _piles(_wall(), 400.0, **typed)
    r = analyze(m)
    d = wall_footing_design(m, None, r, wall_design(m, None, r))
    json.dumps(d, allow_nan=False)
    assert d["summary"]["ok"] == 0 and all(g["status"] == "not_covered" and not g["rebar"] and not g["figures"] for g in d["groups"])
    assert all(any(says in f["text"] for f in g["flags"]) for g in d["groups"]), [f["text"] for g in d["groups"] for f in g["flags"]]


def test_a_typed_width_keeps_the_rows_of_piles_that_fit():
    m = _piles(_wall(), 60.0, B=1.0)                                     # two rows need 0.98 m, three 1.64 m
    r = analyze(m)
    d = wall_footing_design(m, None, r, wall_design(m, None, r))
    assert d["groups"] and all(g["B"] == 1.0 and g["piles"]["rows"] == 2 for g in d["groups"])
