"""Pile loads under the footings and slab / detail inputs (foundations.py)."""
import numpy as np
import pytest

from structural.analysis import analyze
from structural.connections import connection_checks
from structural.foundations import pile_checks, pile_inputs, pile_layout, service_combinations
from structural.structures import generate_warehouse


def model(**conn):
    m = generate_warehouse({"roof": "mono", "standard": "TH",
                            "column": {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.0045, "material": "SS400"}})
    for s in m["supports"]:
        s["footing"] = {"B": 1.5, "L": 1.5, "t": 0.5, "type": "isolated"}
    m["connections"] = conn
    return m


def test_layouts_are_centred():
    for n in (1, 2, 3, 4, 5, 6):
        pts = np.array(pile_layout(n, 0.75))
        assert len(pts) == n and np.allclose(pts.mean(axis=0), 0, atol=1e-12)
    with pytest.raises(ValueError):
        pile_inputs({"connections": {"piles": {"n": 7}}})
    with pytest.raises(ValueError):
        pile_inputs({"connections": {"piles": {"safe_load": -5}}})


def test_pile_loads_balance_the_reaction_and_footing_weight():
    m = model(piles={"safe_load": 150, "n": 4, "spacing": 0.75})
    res = analyze(m)
    r = pile_checks(m, res)
    combos = {c: (f, w) for c, f, w in service_combinations(m)[0]}
    W = 1.5 * 1.5 * 0.5 * 24
    xy = pile_layout(4, 0.75)
    for f in r["footings"]:
        assert f["footing_weight"] == pytest.approx(W)
        for row in f["rows"]:
            fac, _ = combos[row["combo"]]
            R = sum(k * np.asarray(res["cases"][c]["reactions"][f["node"]]) for c, k in fac.items())
            dead = max(k for c, k in fac.items() if c in ("DL", "SDL"))          # 0.6 D + W: 0.6 of the footing weight too
            assert sum(row["loads"]) == pytest.approx(R[2] + dead * W)           # vertical equilibrium
            assert sum(P * x for P, (x, _) in zip(row["loads"], xy)) == pytest.approx(row["My"])
            assert -sum(P * y for P, (_, y) in zip(row["loads"], xy)) == pytest.approx(row["Mx"])
            assert row["ratio"] == pytest.approx(row["max"] / 150)
        assert f["status"] in ("ok", "fail")


def test_no_safe_load_means_not_checked_and_wind_combos_added():
    m = model()
    r = pile_checks(m, analyze(m))
    assert all(f["status"] == "not_checked" and f["util"] is None for f in r["footings"])
    assert any(c.startswith("0.6D+") for c in r["combinations"])
    assert any("NOT GIVEN" in n for n in r["notes"])


def test_edge_distance_flag_and_api_output():
    m = model(piles={"spacing": 1.4, "safe_load": 100})
    out = connection_checks(m)
    assert "piles" in out and out["summary"]["piles"]["n"] == len(m["supports"])
    assert all(any("edge" in fl["text"] for fl in f["flags"]) for f in out["piles"]["footings"])
    assert out["inputs"]["slab"]["mesh_d"] == pytest.approx(0.004)
    assert out["inputs"]["details"]["piles"] is True
    m2 = model(details={"slab": False})
    assert connection_checks(m2)["inputs"]["details"]["slab"] is False
