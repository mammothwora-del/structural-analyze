"""Slabs and walls drawn as rectangles: same results as the building of the generator, panels, columns and beams that
meet inside a panel are joined, and the force under walls on the ground is reported (tests/data/drawn_panels.json is
written by frontend/tests/panels.test.ts from the drawing rules of frontend/src/lib/panels.ts)."""
import copy
import io
import json
from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook

from structural.analysis import analyze
from structural.check_all import check_all
from structural.column_loads import column_loads, column_loads_xlsx
from structural.generator import generate

DATA = Path(__file__).parent / "data"
GAMMA = 23.5


def _drawn():
    return json.loads((DATA / "drawn_panels.json").read_text(encoding="utf8"))


def _uz(m, r, case):
    """Vertical displacement of every joint and mesh node, by place."""
    xyz = {**{n["id"]: (n["x"], n["y"], n["z"]) for n in m["nodes"]}, **r["mesh"]["nodes"]}
    d = r["cases"][case]["displacements"]
    return {tuple(round(float(v), 4) for v in p): d[k][2] for k, p in xyz.items() if k in d}


def test_drawn_floor_and_walls_are_in_equilibrium():
    m = _drawn()
    r = analyze(m)
    assert r["ok"] and not [w for w in r["warnings"] if w["level"] != "info"], r["warnings"]
    assert all(c["equilibrium"]["ok"] for c in r["cases"].values())
    assert r["cases"]["LL"]["equilibrium"]["applied"][2] == pytest.approx(-2 * 8 * 4)
    assert r["cases"]["SDL"]["equilibrium"]["applied"][2] == pytest.approx(-1.2 * 8 * 4)


def test_the_drawn_building_is_the_building_of_the_generator():
    """Three bays with walls in the middle one: the panels cut from big rectangles against those of the generator."""
    g = generate({"type": "building", "x_spans": [4, 5, 4], "y_spans": [4], "story_heights": [3, 3], "walls": "x", "slab_thickness": 0.12,
                  "wind_pressure": 0, "seismic_cs": 0, "slab_model": "shell", "mesh_size": 0.5})
    at = {(n["x"], n["y"], n["z"]): n["id"] for n in g["nodes"]}
    d = copy.deepcopy(g)
    s, w = g["slabs"][0], g["walls"][0]
    # as addSlabs / addWalls write them: ids in drawing order, corners from the lower left, counter-clockwise from above
    d["slabs"] = [{**s, "id": f"S{i * 2 + k + 1}", "level": k + 1, "corners": [at[a, 0, z], at[b, 0, z], at[b, 4, z], at[a, 4, z]]}
                  for i, (a, b) in enumerate(((0, 4), (4, 9), (9, 13))) for k, z in enumerate((3, 6))]
    d["walls"] = [{**w, "id": f"W{i + 1}", "base_support": "fixed" if z == 0 else None, "corners": [at[4, y, z], at[9, y, z], at[9, y, z + 3], at[4, y, z + 3]]}
                  for i, (y, z) in enumerate(((0, 0), (0, 3), (4, 0), (4, 3)))]
    level = {s["id"]: s["level"] for s in g["slabs"]}
    d["loads"] = [{**ld, "slabs": [s["id"] for s in d["slabs"] if s["level"] in {level[i] for i in ld["slabs"]}]} if ld["kind"] == "area" else ld for ld in g["loads"]]
    a, b = analyze(d), analyze(g)
    assert a["ok"] and b["ok"]
    for c in ("DL", "LL"):
        for n, v in b["cases"][c]["reactions"].items():
            if n in {x["node"] for x in g["supports"]}:
                assert a["cases"][c]["reactions"][n] == pytest.approx(v, abs=1e-6)
        for e in g["elements"]:
            assert np.allclose(a["cases"][c]["elements"][e["id"]]["My"], b["cases"][c]["elements"][e["id"]]["My"], atol=1e-6)


def _box(nodes, slabs=(), walls=(), **more):
    """A model of panels only: corners by coordinates."""
    ids, out = {}, []
    def nid(p):
        if tuple(p) not in ids:
            ids[tuple(p)] = f"N{len(ids) + 1}"
            out.append({"id": ids[tuple(p)], "x": p[0], "y": p[1], "z": p[2]})
        return ids[tuple(p)]
    for p in nodes:
        nid(p)
    panel = lambda k, i, c, t, **m: {"id": f"{k}{i + 1}", "corners": [nid(p) for p in c], "thickness": t, "material": "C", "density": GAMMA, **m}     # noqa: E731
    m = {"materials": {"C": {"name": "C", "E": 25e3, "G": 10e3, "density": GAMMA, "type": "concrete", "fc": 24}}, "sections": {
            "R": {"name": "R", "shape": "rect", "material": "C", "b": 0.3, "h": 0.3}},
         "slabs": [panel("S", i, c, 0.15) for i, c in enumerate(slabs)],
         "walls": [panel("W", i, c, 0.2, base_support="fixed" if min(p[2] for p in c) == 0 else None) for i, c in enumerate(walls)],
         "elements": [], "supports": [], "load_cases": [{"id": "DL", "name": "Dead", "type": "dead", "self_weight": True}, {"id": "LL", "name": "Live", "type": "live"}],
         "combinations": [], "loads": [], "settings": {"slab_model": "shell", "mesh_size": 0.5}, **more}
    m["nodes"] = out
    if m["slabs"]:
        m["loads"] = [*m["loads"], {"case": "LL", "kind": "area", "slabs": [s["id"] for s in m["slabs"]], "q": 2.0}]
    return m, ids


def _floor(x0, x1, y0=0, y1=4, z=3):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


def _wall_x(x, y0=0, y1=4, z0=0, z1=3):
    return [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]


def _wall_y(y, x0, x1, z0=0, z1=3):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


@pytest.mark.parametrize("x", [2.7, 3.123])
def test_a_wall_under_the_middle_of_a_slab_carries_it(x):
    """The slab drawn over the wall in one piece, and in two pieces that end on the wall."""
    ends = [_wall_x(0), _wall_x(x), _wall_x(6)]
    one, _ = _box([], [_floor(0, 6)], ends)
    two, _ = _box([], [_floor(0, x), _floor(x, 6)], ends)
    a, b = analyze(one), analyze(two)
    assert a["ok"] and b["ok"] and a["cases"]["LL"]["equilibrium"]["ok"]
    ua, ub = _uz(one, a, "LL"), _uz(two, b, "LL")
    assert ua.keys() == ub.keys() and all(ua[p] == pytest.approx(ub[p], abs=1e-9) for p in ua)
    assert min(ua.values()) < -1e-5
    on = [v for p, v in ua.items() if p[0] == x and p[2] == 3]
    assert len(on) > 5 and min(on) > 0.1 * min(ua.values())                      # held along the wall


def test_two_walls_that_meet_in_a_t_are_joined():
    """Pushed along the web: with the flange joined in its middle, as with a flange drawn in two halves."""
    push = lambda ids: [{"case": "LL", "kind": "nodal", "node": ids[3.0, 0, 3], "values": [100, 0, 0, 0, 0, 0]}]      # noqa: E731
    web = _wall_y(0, 0, 3)
    m1, i1 = _box([], [], [web, _wall_x(0, -2, 2)])
    m2, i2 = _box([], [], [web, _wall_x(0, -2, 0), _wall_x(0, 0, 2)])
    alone, i3 = _box([], [], [web])
    u = []
    for m, ids in ((m1, i1), (m2, i2), (alone, i3)):
        ids = {tuple(float(v) for v in k): n for k, n in ids.items()}
        m["loads"] = push(ids)
        r = analyze(m)
        assert r["ok"] and r["cases"]["LL"]["equilibrium"]["ok"]
        u.append(r["cases"]["LL"]["displacements"][ids[3.0, 0.0, 3.0]][0])
    assert u[0] == pytest.approx(u[1], rel=1e-6)
    assert u[0] < 0.9 * u[2]


def _with(m, *members):
    ids = {(n["x"], n["y"], n["z"]): n["id"] for n in m["nodes"]}
    m["elements"] += [{"id": e, "type": t, "i": ids[a], "j": ids[b], "section": "R"} for e, t, a, b in members]
    return m


def test_panel_corner_on_a_beam_is_joined_without_a_joint_in_the_beam():
    """A slab that starts at the third point of a beam: its corner lies on the beam, which stays one member."""
    top = [(0, 0, 3), (6, 0, 3)]
    m, ids = _box(top + [(0, 0, 0), (6, 0, 0)], [_floor(2, 5)], [_wall_y(4, 2, 5)])
    _with(m, ("B", "beam", *top), ("C1", "column", (0, 0, 0), (0, 0, 3)), ("C2", "column", (6, 0, 0), (6, 0, 3)))
    m["supports"] = [{"node": ids[x, 0, 0], "type": "fixed"} for x in (0, 6)]
    r = analyze(m)
    assert r["ok"] and r["cases"]["LL"]["equilibrium"]["ok"]
    V = r["cases"]["LL"]["elements"]["B"]
    ends = sum(r["cases"]["LL"]["reactions"][ids[x, 0, 0]][2] for x in (0, 6))
    assert 0.3 * 24 < ends < 0.7 * 24                                            # about half of the slab's load goes to the beam
    # the corner of the slab moves with the beam
    x = np.array(V["x"])
    assert r["cases"]["LL"]["displacements"][ids[2, 0, 3]][2] == pytest.approx(float(np.interp(2.0, x, [d[2] for d in V["disp"]])), rel=0.03)


def test_panel_corner_on_a_column_is_held_by_it():
    """Four columns over two storeys in one piece, with only the corners of the slab on them."""
    at = [(x, y) for x in (0, 6) for y in (0, 4)]
    m, ids = _box([(x, y, z) for x, y in at for z in (0, 5)], [_floor(0, 6)])
    _with(m, *((f"C{k}", "column", (x, y, 0), (x, y, 5)) for k, (x, y) in enumerate(at)))
    m["supports"] = [{"node": ids[x, y, 0], "type": "fixed"} for x, y in at]
    r = analyze(m)
    assert r["ok"] and r["cases"]["LL"]["equilibrium"]["ok"]
    assert [v[2] for v in r["cases"]["LL"]["reactions"].values()] == pytest.approx([12.0] * 4, rel=1e-6)


def test_a_column_that_passes_through_a_slab_holds_it():
    """One column over two storeys drawn without a joint at the floor: same as a column with one."""
    around = [_wall_x(0), _wall_x(6)]
    p = [(2.7, 1.9, 0), (2.7, 1.9, 5)]
    m, ids = _box(p, [_floor(0, 6)], around)
    _with(m, ("C", "column", *p))
    m["supports"] = [{"node": ids[p[0]], "type": "fixed"}]
    k, idk = _box([p[0], (2.7, 1.9, 3), p[1]], [_floor(0, 6)], around)
    _with(k, ("C", "column", p[0], (2.7, 1.9, 3)), ("C-2", "column", (2.7, 1.9, 3), p[1]))
    k["supports"] = [{"node": idk[p[0]], "type": "fixed"}]
    a, b = analyze(m), analyze(k)
    ra, rb = a["cases"]["LL"]["reactions"][ids[p[0]]][2], b["cases"]["LL"]["reactions"][idk[p[0]]][2]
    assert a["ok"] and ra == pytest.approx(rb, rel=1e-6) and ra > 10             # of 48 kN
    # a brace passes through a hole and carries nothing of the slab
    m["elements"][0].update(type="brace", releases=None)
    c = analyze(m)
    assert abs(c["cases"]["LL"]["reactions"][ids[p[0]]][2]) < 1e-6


def test_the_force_under_the_walls_is_reported_and_adds_up():
    m = _drawn()
    r = analyze(m)
    q = column_loads(m)
    assert [w["id"] for w in q["walls"]] == ["W1", "W2"]
    for case, key in (("DL", "D"), ("LL", "L")):
        total = -sum(r["cases"][c]["equilibrium"]["applied"][2] for c in ((case, "SDL") if case == "DL" else (case,)))
        assert sum(w[key] for w in q["walls"]) + q["totals"][key] == pytest.approx(total, rel=1e-5)
    w = q["walls"][0]
    assert w["length"] == 4 and w["per_m"] == pytest.approx((w["D"] + w["L"]) / 4) and w["D"] > 0.8 * 0.2 * 4 * 3 * GAMMA * 0.7
    assert any("NOT in the rows" in n for n in q["notes"])
    ws = load_workbook(io.BytesIO(column_loads_xlsx(m))).active
    text = [[c.value for c in row] for row in ws.iter_rows()]
    k = next(i for i, row in enumerate(text) if row[0] == "ผนังที่ลงดิน")
    assert [text[k + 1][0], text[k + 2][0]] == ["W1", "W2"] and text[k + 1][1] == 4
    # a model without walls: as before
    m["walls"] = []
    assert column_loads(m)["walls"] == []


def test_check_all_covers_the_walls_and_their_footings():
    """Piles without a safe load and strips without a bearing pressure are missing inputs, not a pass."""
    m = _drawn()
    m["settings"]["mesh_size"] = 1.0
    rows = {r["part"]: r for r in check_all(m)["rows"]}
    assert rows["walls"]["status"] == "ok" and rows["walls"]["max_util"] > 0 and rows["walls"]["n"] == 1
    assert rows["wall_footings"]["status"] == "not_covered" and rows["wall_footings"]["not_covered"] == ["the safe load of a pile is not entered"]
    m["connections"] = {"piles": {"safe_load": 200.0}}
    rows = {r["part"]: r for r in check_all(m)["rows"]}
    assert rows["wall_footings"]["status"] == "ok"
    m["connections"] = {"piles": {"enabled": False}}
    m["settings"].pop("allowable_bearing", None)
    rows = {r["part"]: r for r in check_all(m)["rows"]}
    assert rows["wall_footings"]["status"] == "not_covered" and "no allowable bearing pressure" in rows["wall_footings"]["not_covered"][0]
    m["settings"]["allowable_bearing"] = 100.0
    assert next(r for r in check_all(m)["rows"] if r["part"] == "wall_footings")["status"] == "ok"
    m["walls"][0]["base_support"] = None                                          # hangs between its columns: not designed here
    r = next(r for r in check_all(m)["rows"] if r["part"] == "walls")
    assert r["status"] == "not_covered" and r["n_not_covered"] == 1


def test_masonry_is_a_plain_line_load_for_the_analysis():
    m = _drawn()
    beam = next(e for e in m["elements"] if e["type"] == "beam")
    ld = {"case": "SDL", "kind": "dist", "element": beam["id"], "direction": [0, 0, -1], "points": [[0, 5.0], [4, 5.0]]}
    a = copy.deepcopy(m)
    a["loads"].append(ld)
    m["loads"].append({**ld, "wall": {"h": 2.8, "t": 0.1, "z": 0, "name": "Half-brick wall 10 cm"}, "label": "Wall"})
    x, y = analyze(m), analyze(a)
    assert x["ok"] and x["cases"]["SDL"]["reactions"] == y["cases"]["SDL"]["reactions"]
    assert x["cases"]["SDL"]["equilibrium"]["applied"][2] == pytest.approx(-(1.2 * 32 + 20))
