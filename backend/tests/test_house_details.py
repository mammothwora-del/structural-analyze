"""House details: stairs, secondary beams, beams under off-grid walls, canopies (loads checked by hand)."""
import math

import numpy as np
import pytest

from structural.analysis import analyze
from structural.house import KG, generate_house
from structural.mesh import build_fe_model

GAMMA = 23.5        # TH-fc240 density used by the generator (kN/m3)
LOW = {"wind_pressure": 0}


def _totals(p):
    m = generate_house(p)
    r = analyze(m)
    assert r["ok"] and not r["unstable_dofs"], [w["message"][:200] for w in r["warnings"] if w["level"] != "info"]
    for c in r["cases"].values():
        assert c["equilibrium"]["ok"]
    return m, {c: -r["cases"][c]["equilibrium"]["applied"][2] for c in ("DL", "SDL", "LL")}


@pytest.mark.parametrize("mode", ["shell", "tributary"])
def test_stair_loads_by_hand(mode):
    # default plan: opening in bay B1 on floor 2 (x 0-4, y 4-7), storey 3 m -> flights rise 1.5 m
    _, a = _totals({**LOW, "slab_model": mode, "stairs": "none"})
    m, b = _totals({**LOW, "slab_model": mode})
    st, = m["stairs"]
    assert (st["bay"], st["run"], st["landing"], st["flight_run"]) == ("B1", "+x", 1.5, 2.5)
    assert st["riser"] <= 0.18 and st["risers_per_flight"] * st["riser"] == pytest.approx(1.5, abs=1e-3)
    assert st["angle"] == pytest.approx(math.degrees(math.atan2(1.5, 2.5)), abs=0.05)
    t, W, Lf, Ld = 0.15, 3.0, 2.5, 1.5
    sloped = 2 * math.hypot(Lf, 1.5) * W / 2 + Ld * W
    dl = GAMMA * (t * sloped + 0.2 * 0.4 * W)                    # waist + landing slab + landing beam
    sdl = GAMMA * (1.5 / st["risers_per_flight"]) / 2 * Lf * W + 100 * KG * (Lf + Ld) * W   # steps over the flights + finishes
    ll = 300 * KG * (Lf + Ld) * W
    assert b["DL"] - a["DL"] == pytest.approx(dl, abs=0.012)  # totals are rounded to 6 digits
    assert b["SDL"] - a["SDL"] == pytest.approx(sdl, abs=0.012)  # totals are rounded to 6 digits
    assert b["LL"] - a["LL"] == pytest.approx(ll, abs=0.012)  # totals are rounded to 6 digits


def test_stair_flights_share_nodes_with_landing_and_beams():
    m = generate_house(LOW)
    fe, meta, _ = build_fe_model(m, True)
    st = {s["label"].split()[-1] if "landing" in s["label"] else s["label"][-8:]: s["id"] for s in m["slabs"] if "Stair" in s["label"]}
    g = meta["groups"]
    land = set(g[st["landing"]]["nodes"])
    for f in ("flight 1", "flight 2"):
        shared = set(g[st[f]]["nodes"]) & land
        assert len(shared) >= 7          # the whole 1.5 m edge, graded 0.5 m mesh
    # the landing beam is split at the mesh nodes (it carries the landing)
    assert any(p.startswith("B") for p in meta["split"])
    lb = [e for e in m["elements"] if "landing beam" in e["label"]]
    assert lb and all(e["id"] in meta["split"] for e in lb)


def test_explicit_stair_and_errors():
    m = generate_house({**LOW, "stairs": [{"floor": 2, "bay": "B1", "run": "-x", "landing": 1.2}]})
    assert m["stairs"][0]["run"] == "-x" and m["stairs"][0]["landing"] == 1.2
    with pytest.raises(ValueError, match="mark the bay 'o'"):
        generate_house({**LOW, "stairs": [{"floor": 2, "bay": "A1"}]})
    with pytest.raises(ValueError, match="landing depth"):
        generate_house({**LOW, "stairs": [{"floor": 2, "bay": "B1", "landing": 3.8}]})


BIG = {**LOW, "x_spans": [6.0], "y_spans": [5.0], "story_heights": [3.0, 3.0], "plan": [["#"], ["#"]], "stairs": "none"}


@pytest.mark.parametrize("mode", ["shell", "tributary"])
def test_secondary_beams_in_a_large_room(mode):
    _, a = _totals({**BIG, "slab_model": mode, "max_slab_span": 0})
    m, b = _totals({**BIG, "slab_model": mode})
    sb = [e for e in m["elements"] if e["role"] == "secondary"]
    assert len(sb) == 2 and m["sections"]["SB"]["h"] == 0.3            # one across each slab (floor 1 and 2)
    nodes = {n["id"]: n for n in m["nodes"]}
    assert all(nodes[e["i"]]["x"] == nodes[e["j"]]["x"] == 3.0 for e in sb)
    assert len(m["slabs"]) == 4 and {s["label"][-7:] for s in m["slabs"]} == {"panel 1", "panel 2"}
    assert b["DL"] - a["DL"] == pytest.approx(2 * GAMMA * 0.2 * 0.3 * 5.0, abs=0.012)  # totals are rounded to 6 digits
    assert b["SDL"] == pytest.approx(a["SDL"]) and b["LL"] == pytest.approx(a["LL"])
    # 4 x 4 m rooms stay as they are
    assert not [e for e in generate_house(LOW)["elements"] if e["role"] == "secondary"]


@pytest.mark.parametrize("mode", ["shell", "tributary"])
def test_beam_under_an_off_grid_wall(mode):
    _, a = _totals({**BIG, "slab_model": mode})
    m, b = _totals({**BIG, "slab_model": mode, "inner_walls": ["x=2.0 A-B@2"]})
    wb = [e for e in m["elements"] if e["label"].startswith("Beam under wall")]
    assert len(wb) == 1
    wl = [ld for ld in m["loads"] if ld.get("element") == wb[0]["id"] and ld["case"] == "SDL"]
    assert wl and wl[0]["points"][0][1] == pytest.approx(180 * KG * 3.0)
    assert len([s for s in m["slabs"] if "storey 2" in s["label"]]) == 3      # 2.0 + 1.0 + 3.0 m panels
    assert b["SDL"] - a["SDL"] == pytest.approx(180 * KG * 3.0 * 5.0, abs=0.012)  # totals are rounded to 6 digits
    assert b["DL"] - a["DL"] == pytest.approx(GAMMA * 0.2 * 0.3 * 5.0, abs=0.012)  # totals are rounded to 6 digits


def test_wall_on_a_grid_line_and_bad_lines():
    p = {**LOW, "stairs": "none", "walls_on": "none"}
    m = generate_house({**p, "inner_walls": ["x=4 A-B@2"]})
    loaded = [ld for ld in m["loads"] if ld["case"] == "SDL" and ld["kind"] == "dist" and "Wall" in ld["label"]]
    assert len(loaded) == 1 and loaded[0]["points"][0][1] == pytest.approx(180 * KG * 3.0)
    with pytest.raises(ValueError, match="write it as"):
        generate_house({**p, "inner_walls": ["2.0 A-C"]})
    with pytest.raises(ValueError, match="grid line; beams on grid lines"):
        generate_house({**p, "secondary_beams": ["x=4 A-B@2"]})
    with pytest.raises(ValueError, match="floor 1 has no beams"):
        generate_house({**p, "footing_depth": 0, "inner_walls": ["x=2 A-B@1"]})


@pytest.mark.parametrize("mode", ["shell", "tributary"])
def test_canopy_loads_by_hand(mode):
    base = {**LOW, "slab_model": mode, "stairs": "none"}
    _, a = _totals(base)
    m, b = _totals({**base, "canopies": [{"floor": 1, "line": "A", "from": "1", "to": "3", "depth": -1.0,
                                          "height": 2.2, "thickness": 0.1}]})
    area = 8.0 * 1.0
    assert b["DL"] - a["DL"] == pytest.approx(GAMMA * (0.1 * area + 0.2 * 0.3 * 8.0), abs=0.012)  # totals are rounded to 6 digits
    assert b["SDL"] - a["SDL"] == pytest.approx(50 * KG * area, abs=0.012)  # totals are rounded to 6 digits
    assert b["LL"] - a["LL"] == pytest.approx(100 * KG * area, abs=0.012)  # totals are rounded to 6 digits
    lintel = [e for e in m["elements"] if "lintel" in e["label"]]
    nodes = {n["id"]: n for n in m["nodes"]}
    assert lintel and all(nodes[e["i"]]["z"] == pytest.approx(1.5 + 2.2) for e in lintel)
    # the columns of line A are split at the lintel
    assert any(nodes[e["j"]]["z"] == pytest.approx(3.7) for e in m["elements"] if e["role"] == "column")


def test_canopy_needs_columns():
    with pytest.raises(ValueError, match="no column"):
        generate_house({**LOW, "plan": [["###", "o##", "###"], ["##.", "o#.", "##."]],
                        "canopies": [{"floor": 2, "line": "4", "from": "A", "to": "D"}]})


def test_rc_and_steel_design_run_on_a_detailed_house():
    from structural.rc_design import rc_design
    from structural.steel_design import steel_design
    m = generate_house({**LOW, "x_spans": [4.0, 5.0], "y_spans": [3.0, 5.0], "plan": [["o#", "##"], ["o#", "##"]],
                        "inner_walls": ["y=6.0 2-3@2"],
                        "canopies": [{"floor": 1, "line": "A", "from": "1", "to": "3", "depth": -0.8}]})
    assert m["stairs"] and m["canopies"]
    r = rc_design(m, {})
    assert r["members"] if "members" in r else r
    s = steel_design(m)
    assert s["summary"]["n_checked"] > 0
