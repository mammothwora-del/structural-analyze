"""Warehouse long truss along the inner column lines (structures.generate_warehouse, long_truss options)."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.serviceability import deflection_checks
from structural.steel_design import steel_design
from structural.structures import generate_warehouse

BASE = {"spans": [7.5, 7.5], "bay": 5.0, "n_bays": 4, "standard": "TH", "sdl": 0.3, "live_load": 0.5}


def wh(**kw):
    return generate_warehouse({**BASE, "long_truss": True, **kw})


def xyz(m):
    return {n["id"]: np.array([n["x"], n["y"], n["z"]]) for n in m["nodes"]}


def ok(res):
    assert not [w for w in res["warnings"] if w["level"] == "error"], res["warnings"]
    for c in res["cases"].values():
        assert c["equilibrium"]["ok"], c["equilibrium"]


@pytest.mark.parametrize("mode,kept", [("ends", {0.0, 20.0}), ("alternate", {0.0, 10.0, 20.0}), ("all", {0.0, 5.0, 10.0, 15.0, 20.0})])
@pytest.mark.parametrize("layout", ["repeat", "continuous"])
def test_columns_on_line_b_are_left_out_and_the_model_is_stable(layout, mode, kept):
    m = wh(roof_layout=layout, long_truss_columns=mode)
    P = xyz(m)
    on_b = lambda n: abs(P[n][0] - 7.5) < 1e-6  # noqa: E731
    bases_b = {P[s["node"]][1] for s in m["supports"] if on_b(s["node"])}
    assert bases_b == kept
    cols_b = {P[e["i"]][1] for e in m["elements"] if e["type"] == "column" and on_b(e["i"])}
    assert cols_b == kept
    lt = [e for e in m["elements"] if e.get("group") == "LT-B"]
    assert lt and {e["section"] for e in lt} == {"LTC", "LTW"} and {"LTC", "LTW"} <= set(m["sections"])
    assert all(on_b(e["i"]) and on_b(e["j"]) for e in lt)
    # chords: 2 panels per bay, top and bottom, continuous; webs pin-ended
    chords = [e for e in lt if e["role"] == "chord"]
    assert len(chords) == 2 * 2 * 4 and all(not e.get("truss") and e["releases"]["i"] == [0] * 6 for e in chords)
    assert all(e.get("truss") for e in lt if e["role"] == "web")
    # the top chord replaces the purlin on line B: no purlin there, the top chord carries its line load
    assert not [e for e in m["elements"] if e["role"] == "purlin" and on_b(e["i"])]
    top = {e["id"] for e in chords if "top" in e["label"]}
    ll = [ld for ld in m["loads"] if ld["case"] == "LL" and ld["element"] in top]
    assert len(ll) == len(top)
    res = analyze(m)
    ok(res)
    assert sum(v[2] for v in res["cases"]["LL"]["reactions"].values()) == pytest.approx(0.5 * 15 * 20, rel=1e-5)
    assert sum(v[2] for v in res["cases"]["SDL"]["reactions"].values()) == pytest.approx(0.3 * 15 * 20, rel=1e-5)


def test_pratt_diagonals_in_tension_and_chords_as_a_beam():
    m = wh()
    res = analyze(m)
    E = res["cases"]["LL"]["elements"]
    P = xyz(m)
    lt = [e for e in m["elements"] if e.get("group") == "LT-B"]
    diag = [e for e in lt if "diagonal" in e["label"]]
    assert len(diag) == 8 and all(E[e["id"]]["N"][0] > 0 for e in diag)
    mid_vert = [e for e in lt if e["label"] == "Long truss B vertical"]
    assert mid_vert and all(E[e["id"]]["N"][0] < 0 for e in mid_vert)
    at_mid = lambda e: abs(P[e["j"]][1] - 10.0) < 1e-6 or abs(P[e["i"]][1] - 10.0) < 1e-6  # noqa: E731
    tops = [E[e["id"]]["N"][0] for e in lt if "top chord" in e["label"] and at_mid(e)]
    bots = [E[e["id"]]["N"][0] for e in lt if "bottom chord" in e["label"] and at_mid(e)]
    assert all(n < 0 for n in tops) and all(n > 0 for n in bots)
    # Pratt geometry: diagonals slope down towards midspan
    for e in diag:
        hi, lo = (e["i"], e["j"]) if P[e["i"]][2] > P[e["j"]][2] else (e["j"], e["i"])
        assert abs(P[lo][1] - 10.0) < abs(P[hi][1] - 10.0)


def test_long_truss_carries_the_frames_without_columns():
    """The roof trusses at the middle frames push down on the long truss (only axial members join it there), and
    its top chord carries the roof line load of the purlin it replaces."""
    m = wh(roof_layout="continuous")
    res = analyze(m)
    for case in ("SDL", "LL"):
        E = res["cases"][case]["elements"]
        P = xyz(m)
        lt = {e["id"] for e in m["elements"] if e.get("group") == "LT-B"}
        lt_nodes = {n for e in m["elements"] if e["id"] in lt for n in (e["i"], e["j"])}
        inner = {n for n in lt_nodes if 0 < P[n][1] < 20}
        down = 0.0
        for e in m["elements"]:
            if e["id"] in lt:
                continue
            for a, b in ((e["i"], e["j"]), (e["j"], e["i"])):
                if a in inner:
                    assert e.get("truss") or e["type"] == "truss"      # only axial members join it between the ends
                    u = (P[b] - P[a]) / np.linalg.norm(P[b] - P[a])
                    down -= E[e["id"]]["N"][0] * u[2]
        assert down > 0      # the roof trusses at grids 2-4 rest on it
        line = sum(ld["points"][0][1] * 2.5 for ld in m["loads"] if ld["case"] == case and ld["element"] in lt)
        assert line == pytest.approx({"SDL": 0.3, "LL": 0.5}[case] * 20 * next(
            float(ld["label"].split("× ")[1].split(" m")[0]) for ld in m["loads"] if ld["element"] in lt), rel=1e-2)


def test_deflection_check_treats_the_long_truss_as_its_own_truss():
    for mode, span in (("ends", 20.0), ("alternate", 10.0)):
        m = wh(long_truss_columns=mode)
        r = deflection_checks(m, analyze(m))
        lt = [i for i in r["items"] if i["kind"] == "truss" and all(x.startswith("L") for x in i["elements"])]
        assert len(lt) == 1 and lt[0]["L"] == pytest.approx(span)
        assert lt[0]["limit"].startswith("L/")


def test_deeper_truss_lowers_the_bottom_chord_and_keeps_the_eave_strut():
    m = wh(long_truss_depth=2.0)
    P = xyz(m)
    lt = [e for e in m["elements"] if e.get("group") == "LT-B"]
    zs = {round(P[n][2], 6) for e in lt for n in (e["i"], e["j"])}
    assert min(zs) == pytest.approx(7.0 - 2.0) and max(zs) == pytest.approx(7.0)
    assert [e for e in m["elements"] if e["role"] == "eave" and abs(P[e["i"]][0] - 7.5) < 1e-6]
    ok(analyze(m))


def test_steel_design_covers_the_long_truss_with_its_buckling_lengths():
    m = wh()
    d = steel_design(m)
    lt = [e for e in m["elements"] if e.get("group") == "LT-B"]
    chord = next(e for e in lt if e["role"] == "chord")
    assert chord["design"] == {"Ky": 2.0, "Kz": 2.0, "Lb": 5.0}
    row = d["members"][chord["id"]]
    assert row["params"]["Ky"] == 2.0 and row["params"]["Lb"] == 5.0
    assert all(d["members"][e["id"]]["status"] in ("ok", "fail") for e in lt)


def test_bad_inputs_are_explained():
    with pytest.raises(ValueError, match="truss roof"):
        wh(roof="portal")
    with pytest.raises(ValueError, match="no interior column line"):
        generate_warehouse({"span": 20, "long_truss": True})
    with pytest.raises(ValueError, match="not a column line"):
        wh(long_truss_lines="D")
    with pytest.raises(ValueError, match="depth at least"):
        wh(roof_layout="continuous", long_truss_depth=1.0)
    with pytest.raises(ValueError, match="long_truss_columns"):
        wh(long_truss_columns="some")


def test_three_spans_pick_one_line_and_api():
    m = generate_warehouse({**BASE, "spans": [7.5, 7.5, 7.5], "long_truss": True, "long_truss_lines": "C"})
    assert {e["group"] for e in m["elements"] if e.get("group")} == {"LT-C"}
    with TestClient(app) as c:
        r = c.post("/api/generate", json={"type": "warehouse", **BASE, "long_truss": True})
        assert r.status_code == 200 and any(e.get("group") == "LT-B" for e in r.json()["elements"])


@pytest.mark.parametrize("mode", ["all", "ends"])
def test_side_wall_lines(mode):
    """Long trusses on the side walls A and C as well as the interior line B (mono roof over both spans)."""
    m = wh(roof="mono", roof_layout="continuous", long_truss_lines="A, B, C", long_truss_columns=mode)
    groups = {e["group"] for e in m["elements"] if e.get("group")}
    assert groups == {"LT-A", "LT-B", "LT-C"}
    P = xyz(m)
    for line, x in (("A", 0.0), ("C", 15.0)):
        lt = [e for e in m["elements"] if e.get("group") == f"LT-{line}"]
        assert all(abs(P[e["i"]][0] - x) < 1e-9 and abs(P[e["j"]][0] - x) < 1e-9 for e in lt)
        chords = [e for e in lt if e["role"] == "chord"]
        assert len(chords) == 2 * 4 * 2   # top and bottom, 4 bays x 2 panels
    cols = {(round(P[e["i"]][0], 3), round(P[e["i"]][1], 3)) for e in m["elements"] if e["role"] == "column" and P[e["i"]][2] == 0}
    assert len(cols) == (15 if mode == "all" else 6)
    # no purlin left on the lines whose top chord replaces it, no wall brace on a missing column
    assert not [e for e in m["elements"] if e["role"] == "purlin" and abs(P[e["i"]][0]) < 1e-9 and abs(P[e["j"]][0]) < 1e-9]
    res = analyze(m)
    ok(res)
    d = steel_design(m)
    assert all(d["members"][e["id"]]["status"] in ("ok", "fail") for e in m["elements"] if e.get("group"))
