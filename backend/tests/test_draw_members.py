"""Blank model for drawing, and the statics of a frame drawn line by line (tests/data/drawn_frame.json is written by
frontend/tests/draw.test.ts from the drawing rules of frontend/src/lib/draw.ts)."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from structural.analysis import analyze
from structural.generator import generate

DATA = Path(__file__).parent / "data"


def _frame():
    return json.loads((DATA / "drawn_frame.json").read_text(encoding="utf8"))


def test_blank_model_has_grid_sections_and_cases_but_no_members():
    m = generate({"type": "blank", "x_spans": [4, 3.5], "y_spans": [5], "story_heights": [3, 2.8], "standard": "TH"})
    assert [g["pos"] for g in m["grid"]["x"]] == [0, 4, 7.5] and [g["name"] for g in m["grid"]["y"]] == ["A", "B"]
    assert [g["z"] for g in m["grid"]["levels"]] == [0, 3, 5.8]
    assert not m["nodes"] and not m["elements"] and not m["supports"] and not m["loads"]
    assert {c["id"] for c in m["load_cases"]} == {"DL", "SDL", "LL"} and m["combinations"]
    for std in ("TH", "EN1990", "ASCE7"):
        g = generate({"type": "blank", "standard": std})
        assert all(g["materials"][s["material"]] for s in g["sections"].values())
        assert set(g["generator"]["sections"].values()) <= set(g["sections"])
    with pytest.raises(ValueError):
        generate({"type": "blank", "x_spans": []})
    with pytest.raises(ValueError):
        generate({"type": "blank", "story_heights": [3, 0]})


def test_the_blank_model_of_the_drawing_test_is_the_one_of_the_generator():
    now = generate({"type": "blank", "x_spans": [4, 4], "y_spans": [4], "story_heights": [3]})
    assert json.loads(json.dumps(now)) == json.loads((DATA / "blank_model.json").read_text(encoding="utf8"))


def test_drawn_frame_is_one_connected_structure_in_equilibrium():
    m = _frame()
    r = analyze(m)
    assert r["ok"], r["warnings"]
    assert not [w for w in r["warnings"] if w["level"] != "info"]
    assert all(c["equilibrium"]["ok"] for c in r["cases"].values())
    # 6 kN/m over the 8 m beam that was divided where the secondary beam was drawn
    assert r["cases"]["LL"]["equilibrium"]["applied"][2] == pytest.approx(-48.0)


def test_dividing_a_member_does_not_change_the_results():
    """The beam drawn in one piece and the same beam in two parts with its divided load: same deflection and moments."""
    m = _frame()
    gone = {e["id"] for e in m["elements"] if e["role"] == "secondary"}
    m["elements"] = [e for e in m["elements"] if e["id"] not in gone]
    one = copy.deepcopy(m)
    a, b = (next(e for e in one["elements"] if e["id"] == i) for i in ("B1", "B1-2"))
    joint, a["j"] = a["j"], b["j"]
    one["elements"].remove(b)
    one["loads"] = [{"case": "LL", "kind": "dist", "element": "B1", "direction": [0, 0, -1], "points": [[0, 6], [1, 6]], "relative": True}]
    two, whole = analyze(m)["cases"]["LL"], analyze(one)["cases"]["LL"]
    st = whole["elements"]["B1"]
    at = lambda k: float(np.interp(3.0, st["x"], [v[2] if k == "disp" else v for v in st[k]]))      # noqa: E731
    assert two["displacements"][joint][2] == pytest.approx(at("disp"), rel=2e-2)
    assert two["elements"]["B1"]["My"][0] == pytest.approx(st["My"][0], rel=1e-6)
    assert two["elements"]["B1-2"]["My"][-1] == pytest.approx(st["My"][-1], rel=1e-6)
    for n, v in whole["reactions"].items():
        assert two["reactions"][n] == pytest.approx(v, abs=1e-6)


def _slab_bay(x, far=None, slab_model="shell"):
    """One 4 x 4 m bay with a beam drawn under its slab from (x, 0) to (far or x, 4); the edge beams are divided there."""
    m = generate({"type": "building", "x_spans": [4.0], "y_spans": [4.0], "story_heights": [3.0], "secondary_beams": "none",
                  "wind_pressure": 0, "seismic_cs": 0, "slab_model": slab_model, "mesh_size": 0.5})
    pos = {n["id"]: (n["x"], n["y"]) for n in m["nodes"]}
    for nid, px, py in (("P", x, 0.0), ("Q", x if far is None else far, 4.0)):
        m["nodes"].append({"id": nid, "x": px, "y": py, "z": 3.0, "level": 1})
        e = next(e for e in m["elements"] if e["type"] == "beam" and pos[e["i"]] == (0, py) and pos[e["j"]] == (4, py))
        m["elements"].append({**e, "id": e["id"] + "-2", "i": nid})
        e["j"] = nid
    m["elements"].append({"id": "NEW", "type": "beam", "i": "P", "j": "Q", "section": "MB", "level": 1})
    return m


@pytest.mark.parametrize("x", [1.0, 1.3, 2.0, 3.123])
def test_a_beam_drawn_under_a_slab_carries_it_like_a_beam_between_two_slabs(x):
    m = _slab_bay(x)
    two = copy.deepcopy(m)
    s = two["slabs"][0]
    at = {(n["x"], n["y"]): n["id"] for n in two["nodes"] if n["z"] == 3.0}
    c = {k: at[k] for k in ((0, 0), (4, 0), (4, 4), (0, 4))}
    two["slabs"] = [{**s, "corners": [c[0, 0], "P", "Q", c[0, 4]]}, {**s, "id": "S2", "corners": ["P", c[4, 0], c[4, 4], "Q"]}]
    for ld in two["loads"]:
        if ld["kind"] == "area":
            ld["slabs"] = [s["id"], "S2"]
    r, ref = analyze(m), analyze(two)
    assert r["ok"] and ref["ok"] and not [w for w in r["warnings"] if w["level"] == "error"]
    a, b = r["cases"]["LL"], ref["cases"]["LL"]
    assert a["panel_transfer"]["NEW"][s["id"]][2] == pytest.approx(sum(v[2] for v in b["panel_transfer"]["NEW"].values()), rel=1e-5)
    assert a["panel_transfer"]["NEW"][s["id"]][2] < -2.0                        # a real share of the 16 kN on the slab
    assert np.allclose(a["elements"]["NEW"]["My"], b["elements"]["NEW"]["My"], atol=1e-6)
    for n, v in b["reactions"].items():
        assert a["reactions"][n] == pytest.approx(v, abs=1e-6)


def test_a_beam_that_cannot_carry_the_slab_is_reported():
    codes = lambda m: [w.get("element") for w in analyze(m)["warnings"] if w["code"] == "beam_not_on_slab"]      # noqa: E731
    assert codes(_slab_bay(1.3)) == []
    assert codes(_slab_bay(1.3, slab_model="tributary")) == ["NEW"]             # load goes to the panel edges only
    skew = analyze(_slab_bay(1.3, far=2.9))
    assert skew["ok"] and [w["element"] for w in skew["warnings"] if w["code"] == "beam_not_on_slab"] == ["NEW"]


def test_sketch_lines_are_mentioned_and_change_nothing():
    m = _frame()
    ref = analyze(m)
    m["sketch"] = [{"id": "SK1", "a": [0, 0, 3], "b": [8, 4, 3]}]
    r = analyze(m)
    assert [w["code"] for w in r["warnings"]] == ["sketch_lines"] and r["ok"] and not ref["warnings"]
    assert r["cases"]["LL"]["displacements"] == ref["cases"]["LL"]["displacements"]
