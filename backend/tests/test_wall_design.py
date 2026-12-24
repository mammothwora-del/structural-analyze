"""RC walls: forces of the section cuts against statics, the section and the slenderness against other methods and a published
example, the choice of the bars, and what is refused."""
import json
import math

import numpy as np
import pytest

from structural.analysis import analyze
from structural.rc_design import BARS, KGF_PER_KN, Interaction
from structural.wall_design import Section, _bar_columns, magnified, wall_design, wall_piers
from test_draw_panels import _box, _floor, _wall_x, _wall_y

COMBOS = [{"id": "U1", "name": "1.4D + 1.7L", "factors": {"DL": 1.4, "LL": 1.7}}, {"id": "U2", "name": "0.9D + 1.3W", "factors": {"DL": 0.9, "LL": 1.3}}]


def _model(slabs, walls, loads=(), members=()):
    m, ids = _box([], slabs, walls)
    at = {tuple(float(v) for v in k): n for k, n in ids.items()}
    m["combinations"] = COMBOS
    if loads:
        m["loads"] = [{"case": "LL", "kind": "nodal", "node": at[p], "values": [*f, 0, 0, 0]} for p, f in loads]
    for i, (t, a, b, sec) in enumerate(members):
        for p in (a, b):
            if p not in at:
                at[p] = f"M{len(at)}"
                m["nodes"].append({"id": at[p], "x": p[0], "y": p[1], "z": p[2]})
        m["elements"].append({"id": f"E{i}", "type": t, "i": at[a], "j": at[b], "section": sec})
    return m, at


def _shear_wall(H=3.0, L=3.0, F=(100.0, 20.0, -50.0)):
    return _model([], [_wall_y(0, 0, L, 0, H)], [((L, 0.0, H), F)])


def test_section_cuts_are_in_equilibrium_with_the_loads():
    m, _ = _shear_wall()
    r = analyze(m)
    ax = r["mesh"]["wall_axes"]["W1"]
    sx, sy = ax["ex"][0], ax["n"][1]
    for z, C, V, Vo, Mi, Mo in r["cases"]["LL"]["wall_cuts"]["W1"]:
        assert C == pytest.approx(50, abs=1e-6)
        assert abs(V) == pytest.approx(100, abs=1e-6) and abs(Vo) == pytest.approx(20, abs=1e-6)
        assert Mi * sx == pytest.approx(100 * (3 - z) + 50 * 1.5, abs=1e-5)               # the overturning moment presses the far end
        assert Mo * sy == pytest.approx(20 * (3 - z), abs=1e-5)
    for z, C, *_ in r["cases"]["DL"]["wall_cuts"]["W1"]:
        assert C == pytest.approx(23.5 * 0.2 * 3 * (3 - z), rel=1e-6)


@pytest.mark.parametrize("P", [-20e3, 0.0, 30e3, 90e3, 200e3])
def test_the_section_agrees_with_the_column_diagram(P):
    b, h, fc, fy, a = 25.0, 60.0, 240.0, 4000.0, 6.0
    z = [-24.0, -8.0, 8.0, 24.0]
    old = Interaction(b, h, z, a, fc, fy).moment_at(P)
    new = Section(b, h, [30 - v for v in z], [a] * 4, fc, fy)
    assert float(new.moment(P)) == pytest.approx(old, rel=0.004)


def test_slender_wall_of_the_published_example():
    """Bearing wall of the StructurePoint / PCA example "Slender wall by Chapter 10": 6.5 in, 16 ft, #4 @ 24 in at mid-depth,
    fc' 4000 psi, fy 60 ksi, per foot: Pu 3.759 kip, Mu 21.684 in-kip, beta_d 0.872 -> delta 1.314, Mc 28.50 in-kip, Mn 31.805 in-kip."""
    kip, inch, ft = 453.592, 2.54, 30.48
    f, m_ = kip * 100 / ft, kip * inch * 100 / ft
    h, fc = 6.5 * inch, 4000 * 0.070307
    Mc, delta, ei = magnified(np.array([3.759 * f]), np.array([21.684 * m_]), h, fc, 192 * inch, 1.0, np.array([0.872]), 0.00128)
    Ec_ratio = 15100 * math.sqrt(fc) / (3605e3 * 0.070307)                       # 15100 sqrt(fc') of the program against 57000 sqrt(fc') psi
    assert Ec_ratio == pytest.approx(1.0, abs=0.005)
    assert ei[0] == pytest.approx(0.1 / 1.265, rel=0.002)
    assert delta[0] == pytest.approx(1.314, abs=0.006)
    assert Mc[0] / m_ == pytest.approx(28.50, rel=0.005)
    s = Section(100.0, h, [h / 2], [0.100 * inch ** 2 * 100 / ft], fc, 60000 * 0.070307)
    # the example has phi = 0.90 (ACI 318-05); ACI 318-95 9.3.2.2 lowers it with the axial load, so the nominal moments are compared
    phi = 0.9 / (1 + 0.2 * (3.759 / 0.9) / (0.1 * 4 * 6.5 * 12))
    assert float(s.moment(3.759 / 0.9 * phi * f)) / phi / m_ == pytest.approx(31.805, rel=0.005)


def test_the_chosen_bars_pass_every_combination_and_every_line():
    m, _ = _shear_wall(H=3.0, L=3.0, F=(180.0, 0.0, -50.0))
    r = analyze(m)
    g = wall_design(m, None, r)["groups"][0]
    assert g["status"] == "ok" and g["util"] <= 1
    rb = g["rebar"]
    x, a, _ = _bar_columns(300, rb["layers"], (rb["v"]["bar"], rb["v"]["s"]), (rb["ends"]["n"], rb["ends"]["bar"]), rb["cover"], BARS[rb["h"]["bar"]][0])
    assert a.sum() == pytest.approx(rb["As_total"]) and min(x) > 2 and max(x) < 298
    ia = Interaction(20, 300, [150 - v for v in x], 1.0, g["fc"], g["fy"])                    # the old scalar method with the same bars
    ia.layers = [(float(v), float(s)) for v, s in zip(x, a)]
    ia.P0 = 0.85 * g["fc"] * (6000 - a.sum()) + g["fy"] * a.sum()
    ia.Pmax, ia.Pt_tension = 0.70 * 0.80 * ia.P0, 0.9 * g["fy"] * a.sum()
    worst = 0.0
    for c in COMBOS:
        q = sum(k * np.array(r["cases"][n]["wall_cuts"]["W1"])[:, 1:] for n, k in c["factors"].items())
        for C, _, _, Mi, _ in q:
            worst = max(worst, abs(Mi) * KGF_PER_KN * 100 / ia.moment_at(C * KGF_PER_KN))
    pm = next(c for c in g["checks"] if c["id"] == "pm_in")
    assert worst == pytest.approx(pm["ratio"], rel=0.01)


def test_in_plane_shear_and_its_horizontal_steel_by_hand():
    m, _ = _shear_wall(H=3.0, L=2.0, F=(260.0, 0.0, -50.0))
    d = wall_design(m, {"bars": ["DB10", "DB12", "DB16"]})
    g = d["groups"][0]
    fc, t, dd = g["fc"], 20.0, 160.0
    Vu = 1.7 * 260 * KGF_PER_KN
    top = next(c for c in g["checks"] if c["id"] == "shear_in")
    N = 1.7 * 50 * KGF_PER_KN                                                    # compression: the concrete share is not raised for it
    assert N > 0
    Vc = 0.53 * math.sqrt(fc) * t * dd
    assert top["demand"] == pytest.approx(1.7 * 260, rel=1e-6)
    assert top["detail"]["Vc (kN)"] == pytest.approx(Vc / KGF_PER_KN, rel=1e-6)
    As = (Vu / 0.85 - Vc) / (g["fy"] * dd) * 100                                 # cm2 per metre of height
    assert g["shear_steel"] and g["rebar"]["h"]["As"] >= max(As, 0.0025 * 20 * 100) - 1e-6
    assert g["rebar"]["h"]["s"] <= 200 / 5 and g["rebar"]["v"]["s"] <= 30
    assert Vu <= 0.85 * 2.65 * math.sqrt(fc) * t * dd                            # 11.10.3


def test_a_heavily_loaded_wall_fails_and_says_so():
    m, _ = _shear_wall(F=(1500.0, 0.0, 0.0))
    d = wall_design(m)
    assert d["groups"][0]["status"] == "fail" and d["summary"]["fail"] == 1 and d["groups"][0]["util"] > 1
    json.dumps(d, allow_nan=False)


def _reasons(d):
    return " | ".join(b["reason"] for b in d["not_covered"])


def test_a_lintel_over_a_door_is_not_designed_as_a_wall():
    m, _ = _model([_floor(0, 5, 0, 4, 3)], [_wall_y(0, 0, 2), _wall_y(0, 3, 5), _wall_y(0, 2, 3, 2.1, 3), _wall_y(4, 0, 5)])
    d = wall_design(m)
    assert "lintel or deep beam" in _reasons(d) and d["summary"]["n_not_covered"] == 1
    assert sorted(i for g in d["groups"] for t in g["members"] for i in t) == ["W1", "W2", "W4"]


def test_panels_in_line_are_one_wall_and_a_column_divides_them():
    walls = [_wall_y(0, 0, 2), _wall_y(0, 2, 5), _wall_y(4, 0, 5)]
    m, _ = _model([_floor(0, 5, 0, 4, 3)], walls)
    P, _ = wall_piers(m, analyze(m))
    assert sorted(len(p.ids) for p in P) == [1, 2] and all(p.lw == pytest.approx(5) for p in P)
    m, _ = _model([_floor(0, 5, 0, 4, 3)], walls, members=[("column", (2.0, 0.0, 0.0), (2.0, 0.0, 3.0), "R")])
    P, _ = wall_piers(m, analyze(m))
    assert sorted(round(p.lw, 3) for p in P) == [2, 3, 5]
    assert sorted(e for p in P if p.lw < 4 for e in p.ends) == ["column", "column", "free", "free"]


def test_height_and_k_follow_the_floors():
    m, _ = _model([_floor(0, 5, 0, 4, 3)], [_wall_y(0, 0, 5), _wall_y(4, 0, 5), _wall_y(0, 0, 5, 3, 6)])
    P, _ = wall_piers(m, analyze(m))
    by = {p.ids[0]: p for p in P}
    assert (by["W1"].lu, by["W1"].k, by["W1"].free_top) == (3, 1.0, False)
    assert (by["W3"].lu, by["W3"].k, by["W3"].free_top) == (3, 2.0, True)              # parapet wall above the floor


def test_short_and_slender_walls_are_refused():
    m, _ = _model([], [_wall_y(0, 0, 0.7), _wall_y(4, 0, 5, 0, 4)])
    d = wall_design(m)
    r = _reasons(d)
    assert "column" in r and "> 100" in r and not d["groups"] and d["summary"]["max_util"] is None


def test_slab_moments_reach_the_wall():
    """A slab on two walls bends them: the strips take the FEM moment, and more load gives more use of the wall."""
    m, _ = _model([_floor(0, 5, 0, 4, 3)], [_wall_y(0, 0, 5), _wall_y(4, 0, 5)])
    u = []
    for q in (2.0, 20.0):
        for ld in m["loads"]:
            if ld["case"] == "LL":
                ld["q"] = q
        g = wall_design(m)["groups"][0]
        u.append(next(c for c in g["checks"] if c["id"] == "pm_out"))
        assert g["n"] == 2
    assert u[1]["ratio"] > u[0]["ratio"] > 0 and u[1]["detail"]["Mu FEM (kN·m/m)"] > 0


def test_options_are_checked_and_used():
    m, _ = _shear_wall()
    with pytest.raises(ValueError, match="layers"):
        wall_design(m, {"layers": 3})
    with pytest.raises(ValueError, match="grade"):
        wall_design(m, {"grade": "SD99"})
    m["wall_design"] = {"grade": "SD50", "bars": ["DB12"], "layers": 1}
    g = wall_design(m)["groups"][0]
    assert g["grade"] == "SD50" and g["rebar"]["v"]["bar"] == "DB12" and g["rebar"]["layers"] == 1
    assert next(c for c in g["checks"] if c["id"] == "rho_v")["detail"]["rho min"] in (0.0012, 0.0025)


def test_cross_walls_and_figures():
    m, _ = _model([_floor(0, 5, 0, 4, 3)], [_wall_y(0, 0, 5), _wall_x(0, 0, 4), _wall_y(4, 0, 5)])
    d = wall_design(m)
    assert any("wall" in g["ends"] for g in d["groups"]) and any("T:" in f["text"] for g in d["groups"] for f in g["flags"])
    assert all(v.startswith("<svg") and "nan" not in v for g in d["groups"] for v in g["figures"].values())
    json.dumps(d, allow_nan=False)


def test_cover_that_leaves_no_room_for_the_bars_is_refused():
    m, _ = _shear_wall()                                                          # 20 cm
    r = analyze(m)
    d = wall_design(m, {"cover": 0.09, "layers": 2}, r)
    assert not d["groups"] and "no room for two layers of DB10 in a wall of 20 cm" in _reasons(d)
    one = wall_design(m, {"cover": 0.075}, r)["groups"][0]                        # auto: one layer in the middle keeps 7.5 cm
    assert one["rebar"]["layers"] == 1 and 10 - 1.5 * BARS[one["rebar"]["v"]["bar"]][0] >= 7.5
    json.dumps(d, allow_nan=False)
