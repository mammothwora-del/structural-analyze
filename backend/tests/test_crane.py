"""Overhead crane: moving loads against closed forms and a brute-force envelope, wheel loads and beam checks by hand,
and the crane cases on a warehouse (equilibrium, combinations, column splitting)."""
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.crane import (G0, apply_crane, crane_design, crane_sheet, max_deflection, max_moment, max_reaction, moment_envelope,
                              runway_bays, split_member, wheel_loads, clean, wheel_offsets)
from structural.generator import generate
from structural.steel_design import steel_design

client = TestClient(app)


def warehouse(**kw):
    return generate({"type": "warehouse", "standard": "TH", "span": 15.0, "n_bays": 4, **kw})


# ------------------------------------------------------------------------------------------------ moving loads
def brute_force(off, P, L, n=3001):
    """Independent envelope: slide the train in small steps, statics from the support reactions."""
    s = np.linspace(-off[-1], L, n)[:, None]
    w = s + np.asarray(off)
    on = (w >= 0) & (w <= L)
    R0 = (P * (1 - w / L) * on).sum(axis=1)
    M = np.stack([R0 * w[:, k] - (P * np.clip(w[:, [k]] - w, 0, None) * on).sum(axis=1) for k in range(len(off))], axis=1)
    return float(np.where(on, M, 0).max())


@pytest.mark.parametrize("L, a", [(6.0, 2.5), (8.0, 3.0), (6.0, 3.4), (6.0, 3.6), (6.0, 5.0), (10.0, 0.8)])
def test_two_wheels_moment_closed_form(L, a):
    P = 50.0
    two, one = P / (2 * L) * (L - a / 2) ** 2, P * L / 4
    expected = two if a < (2 - math.sqrt(2)) * L else one
    assert expected == pytest.approx(max(two if a < L else 0.0, one))          # 0.586 L is where the two are equal
    m = max_moment([0.0, a], P, L)
    assert m["M"] == pytest.approx(expected, rel=1e-12)
    if a < 0.58 * L:
        assert m["x"] in (pytest.approx(L / 2 + a / 4), pytest.approx(L / 2 - a / 4))


@pytest.mark.parametrize("off, L", [([0, 2.5], 6), ([0, 0.6, 3.0, 3.6], 7.0), ([0, 0.6, 3.0, 3.6], 12.0), ([0, 1.2, 6.0, 7.2], 9.0), ([0, 1.0, 5.0, 6.0], 5.5)])
def test_moment_against_brute_force(off, L):
    exact, scan = max_moment(off, 40.0, L)["M"], brute_force(off, 40.0, L)
    assert scan <= exact * (1 + 1e-9)
    assert scan == pytest.approx(exact, rel=1e-3)
    env = moment_envelope(off, 40.0, L, 401)
    assert max(v for _, v in env) == pytest.approx(exact, rel=1e-4)


def test_shear_and_column_reaction():
    P, L, a = 40.0, 6.0, 2.5
    assert max_reaction([0, a], P, 0.0, L)["R"] == pytest.approx(P * (2 - a / L))
    assert max_reaction([0, a], P, L, L)["R"] == pytest.approx(P * (2 - a / L))
    # unequal spans: the second wheel goes to the longer span; four wheels: an inner wheel at the column
    assert max_reaction([0, a], P, 4.0, 8.0)["R"] == pytest.approx(P * (2 - a / 8))
    assert max_reaction([0, 1, 4, 5], P, L, L)["R"] == pytest.approx(P * (1 + (1 - 1 / 6) + (1 - 3 / 6) + (1 - 4 / 6)))


def test_deflection_closed_form():
    P, L, a, EI = 40.0, 6.0, 2.5, 47400.0
    c = (L - a) / 2                                              # both wheels symmetric about midspan
    assert max_deflection([0, a], P, L, EI) == pytest.approx(P * c * (3 * L ** 2 - 4 * c ** 2) / (24 * EI), rel=1e-3)
    assert max_deflection([0, 5.9], P, L, EI) == pytest.approx(P * L ** 3 / (48 * EI), rel=2e-2)


# ------------------------------------------------------------------------------------------------ wheel loads and beam
def test_wheel_loads_by_hand():
    w = wheel_loads(clean({"capacity": 10, "span": 20, "bridge": 8, "trolley": 1, "approach": 1.0, "wheels": 2}))
    assert w["Pmax"] == pytest.approx((4 + 11 * 19 / 20) / 2 * G0)        # 7.225 t
    assert w["Pmin"] == pytest.approx((4 + 11 * 1 / 20) / 2 * G0)
    assert 2 * (w["Pmax"] + w["Pmin"]) == pytest.approx((8 + 11) * G0)    # the crane and its load
    assert w["Hw"] == pytest.approx(0.20 * 11 / 2 / 2 * G0)
    m = wheel_loads(clean({"capacity": 10, "span": 20, "wheel_max": 7.5, "wheel_min": 2.2}))
    assert (m["Pmax"], m["Pmin"], m["source"]) == (pytest.approx(7.5 * G0), pytest.approx(2.2 * G0), "manufacturer")
    assert wheel_offsets(4, 3.0, 0.6) == [0.0, 0.6, 3.0, 3.6]


def test_runway_beam_by_hand():
    """H 400x200x8x13 SS400, L = 6 m, two wheels of 40 kN at 2.5 m, worked here with the table properties."""
    r = crane_design({"capacity": 5, "trolley": 0.5, "wheel_max": 40 / G0, "wheel_min": 10 / G0, "wheelbase": 2.5, "beam_span": 6, "operation": "pendant",
                      "section": "H 400x200x8x13", "material": "SS400", "standard": "TH", "rail_weight": 22, "rail_height": 0.093})
    ck = {c["id"]: c for c in r["checks"]}
    E, G, Fy = 200e6, 200e6 / 2.6, 245e3
    A, Ix, Iy, Sx = 84.12e-4, 23700e-8, 1740e-8, 1190e-6                 # TIS 1227 table
    h, b, tw, tf = 0.4, 0.2, 0.008, 0.013
    w = A * 77.0 + 22 * G0 / 1000
    Mcr = 40 / 12 * (6 - 1.25) ** 2
    Mu = 1.4 * w * 36 / 8 + 1.7 * 1.10 * Mcr
    # F2-2: inelastic lateral-torsional buckling; F1-1 at the quarter points (wheels at 2.375 and 4.875 m), / 1.4 for the top flange load
    m = lambda x: 1.4 * w * x * (6 - x) / 2 + 1.7 * 1.1 * 40 * ((x * (6 - 2.375) if x <= 2.375 else 2.375 * (6 - x)) + (x * 1.125 if x <= 4.875 else 4.875 * (6 - x))) / 6
    Cb = 12.5 * m(2.375) / (2.5 * m(2.375) + 3 * m(1.5) + 4 * m(3) + 3 * m(4.5)) / 1.4
    assert 0.8 < Cb < 0.9
    Ix_dim = (b * h ** 3 - (b - tw) * (h - 2 * tf) ** 3) / 12
    Zx = (b * tf * (h - tf) + tw * (h - 2 * tf) ** 2 / 4) * Sx / (Ix_dim / (h / 2))
    J = (2 * b * tf ** 3 + (h - tf) * tw ** 3) / 3
    ho, ry = h - tf, math.sqrt(Iy / A)
    Cw = (tf * b ** 3 / 12) * ho ** 2 / 2
    rts = math.sqrt(math.sqrt(Iy * Cw) / Sx)
    Lp = 1.76 * ry * math.sqrt(E / Fy)
    q = J / (Sx * ho)
    Lr = 1.95 * rts * E / (0.7 * Fy) * math.sqrt(q + math.sqrt(q ** 2 + 6.76 * (0.7 * Fy / E) ** 2))
    assert Lp < 6 < Lr
    Mp = Fy * Zx
    phiM = 0.9 * Cb * (Mp - (Mp - 0.7 * Fy * Sx) * (6 - Lp) / (Lr - Lp))
    assert ck["flexure"]["demand"] == pytest.approx(Mu, rel=1e-6)
    assert ck["flexure"]["capacity"] == pytest.approx(phiM, rel=1e-6)
    # lateral: 20 % of 5.5 t, half on this runway, two wheels; top flange Zt = 130 cm3
    Hw = 0.2 * 5.5 * G0 / 4
    Muy = 1.7 * Mcr * Hw / 40
    phiMt = 0.9 * Fy * 0.013 * 0.2 ** 2 / 4
    assert ck["biaxial"]["ratio"] == pytest.approx(Mu / phiM + Muy / phiMt, rel=1e-6)
    assert ck["shear"]["demand"] == pytest.approx(1.4 * w * 3 + 1.7 * 1.1 * 40 * (2 - 2.5 / 6), rel=1e-6)
    assert ck["shear"]["capacity"] == pytest.approx(0.6 * Fy * 0.4 * 0.008, rel=1e-6)
    # J10.2 / J10.3: k = 13 + 16 mm fillet, bearing 2 x 93 mm
    assert ck["web_yielding"]["capacity"] == pytest.approx(Fy * tw * (5 * 0.029 + 0.186), rel=1e-6)
    crip = 0.75 * 0.8 * tw ** 2 * (1 + 3 * 0.186 / 0.4 * (8 / 13) ** 1.5) * math.sqrt(E * Fy * 13 / 8)
    assert ck["web_crippling"]["capacity"] == pytest.approx(crip, rel=1e-6)
    assert ck["web_yielding"]["demand"] == pytest.approx(1.7 * 1.1 * 40)
    c = (6 - 2.5) / 2
    assert ck["deflection_v"]["demand"] == pytest.approx(1000 * 40 * c * (108 - 4 * c * c) / (24 * E * Ix), rel=1e-3)
    assert ck["deflection_h"]["demand"] == pytest.approx(1000 * Hw * c * (108 - 4 * c * c) / (24 * E * 0.013 * 0.2 ** 3 / 12), rel=1e-3)
    assert ck["deflection_v"]["capacity"] == pytest.approx(10.0)
    assert G > 0


def test_suggested_size_is_the_lightest_that_passes():
    inp = {"capacity": 10, "span": 18, "bridge": 7, "trolley": 1, "beam_span": 8, "wheelbase": 3}
    r = crane_design(inp)
    masses = [c["mass"] for c in r["candidates"]]
    assert masses == sorted(masses) and all(c["util"] <= 1 for c in r["candidates"])
    s = crane_design({**inp, "section": r["suggested"]})
    assert s["status"] == "ok" and s["util"] == pytest.approx(r["candidates"][0]["util"])
    assert crane_design({**inp, "section": "H 200x100x5.5x8"})["status"] == "fail"
    # the heavier service class only tightens the vertical deflection limit; the factors follow the standard
    e = crane_design({**inp, "service_class": "E"})
    lim = {c["id"]: c["capacity"] for c in e["checks"]}
    assert lim["deflection_v"] == pytest.approx(8.0) and lim["deflection_h"] == pytest.approx(20.0)
    assert crane_design({**inp, "standard": "ASCE7"})["Pu"] == pytest.approx(r["Pu"] * 1.6 / 1.7)


@pytest.mark.parametrize("bad", [{"span": 0}, {"approach": 9}, {"wheels": 3}, {"section": "SHS 100x100x3.2"}, {"material": "C25/30"}, {"wheel_min": 3}, {"lateral_share": 0.3}])
def test_bad_input_is_refused(bad):
    with pytest.raises(ValueError):
        crane_design({"capacity": 5, "span": 15, **bad})


# ------------------------------------------------------------------------------------------------ on a model
def test_bays_of_the_generators():
    b = runway_bays(warehouse())
    assert [(x["id"], x["width"], x["bay"], len(x["frames"])) for x in b] == [("y:A-B", 15.0, 6.0, 5)]
    assert b[0]["clear"] == pytest.approx(6.0)                   # underside of the trusses, not the top of the columns
    assert [x["name"] for x in runway_bays(warehouse(spans=[12, 18]))] == ["A–B", "B–C"]
    assert runway_bays(generate({"type": "truss2d"})) == []


@pytest.mark.parametrize("roof", ["pitched", "portal"])
def test_crane_cases_in_equilibrium(roof):
    m = warehouse(roof=roof)
    before = analyze(m)
    a = apply_crane(m, {"capacity": 5, "span": 13.8}, {"level": 4.5, "longitudinal": True})
    out, s = a["model"], a["summary"]
    res = analyze(out)
    assert res["ok"]
    imp = 1.10
    total = (3.5 + 5 + 0.6) * G0 * imp                          # crane, trolley and load, with impact
    H = 0.2 * 5.6 * G0
    assert len(s["cases"]) == 8 and s["ecc"] == pytest.approx(0.6)
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]]) for n in out["nodes"]}
    for c in s["cases"]:
        R = np.array(res["cases"][c["id"]]["equilibrium"]["reactions"][:3])
        assert R[2] == pytest.approx(total, rel=1e-5)
        assert R == pytest.approx(-np.array(c["resultant"]), abs=1e-3)
        lat = "lateral" in c["name"]
        assert abs(R[0]) == pytest.approx(H if lat else 0.0, abs=1e-3)
        # the resultant acts where the crane stands: moments of the applied loads about the origin
        F = np.zeros(3)
        M = np.zeros(3)
        for l in out["loads"]:
            if l["case"] == c["id"]:
                F += l["values"][:3]
                M += np.array(l["values"][3:]) + np.cross(xyz[l["node"]], l["values"][:3])
        near = 0.6 if "line A" in c["name"] else 15 - 0.6
        hook = near + 1.0 if near < 7 else near - 1.0
        x_exp = (5.6 * hook + 3.5 * 7.5) / 9.1
        z_rail = 4.5 + 0.45 + 0.093
        assert M[1] == pytest.approx(-F[2] * x_exp + F[0] * z_rail, rel=1e-6)
    # the runway beams are added to the dead load; splitting the columns changes nothing else
    w = 0.009676 * 7850 * G0 / 1000 + 22 * G0 / 1000
    assert res["cases"]["SDL"]["equilibrium"]["reactions"][2] - before["cases"]["SDL"]["equilibrium"]["reactions"][2] == pytest.approx(2 * 24 * w, rel=1e-4)
    for cid in ("DL", "LL", "WX"):
        for nid, r in before["cases"][cid]["reactions"].items():
            assert res["cases"][cid]["reactions"][nid] == pytest.approx(r, abs=2e-3 + 1e-3 * max(map(abs, r)))


def test_combinations_and_reapply():
    m = warehouse()
    a = apply_crane(m, {"capacity": 5, "span": 13.8}, {"level": 4.5})
    out = a["model"]
    ids = [c["id"] for c in a["summary"]["cases"]]
    com = {c["id"]: c["factors"] for c in out["combinations"]}
    assert com["TH1-CR1"] == {"DL": 1.4, "SDL": 1.4, "LL": 1.7, "CR1": 1.7}
    assert com["TH2-CR3"]["CR3"] == pytest.approx(1.275) and com["THS-CR2"]["CR2"] == 1.0
    assert "TH3-CR1" not in com                                  # 0.9D + 1.3W has no live load
    assert "TH2-CR1" not in {c["id"] for c in apply_crane(m, {"span": 13.8}, {"wind": False})["model"]["combinations"]}
    assert all(c["type"] == "crane" for c in out["load_cases"] if c["id"] in ids)
    again = apply_crane(out, {"capacity": 3, "span": 13.8}, {"level": 4.5})["model"]
    assert len(again["nodes"]) == len(out["nodes"]) and len(again["elements"]) == len(out["elements"])
    assert len(again["loads"]) == len(out["loads"]) and len(again["combinations"]) == len(out["combinations"])
    each = apply_crane(m, {"span": 13.8}, {"frames": "each"})["summary"]
    assert len(each["cases"]) == 5 * 4
    assert m["load_cases"] == warehouse()["load_cases"]          # the input model is not changed


def test_columns_keep_their_design_lengths():
    m = warehouse()
    out = apply_crane(m, {"capacity": 5, "span": 13.8}, {"level": 4.5})["model"]
    d0, d1 = steel_design(m, "EIT")["members"], steel_design(out, "EIT")["members"]
    e = {x["id"]: x for x in out["elements"]}
    lo, up = e["C1"], e["C1-2"]
    assert lo["j"] == up["i"]
    assert lo["design"]["Ky"] * 4.5 == pytest.approx(6.0) and up["design"]["Kz"] * 1.5 == pytest.approx(6.0)
    assert lo["design"]["Lb"] == up["design"]["Lb"] == pytest.approx(6.0)
    phi = lambda d, eid: next(c["capacity"] for c in d[eid]["checks"] if c["id"] == "compression")   # noqa: E731
    assert phi(d1, "C1") == pytest.approx(phi(d0, "C1")) and phi(d1, "C1-2") == pytest.approx(phi(d0, "C1"))


def test_split_divides_member_loads():
    m = warehouse()
    c = next(e for e in m["elements"] if e["id"] == "C1")
    m["loads"] += [{"case": "LL", "kind": "dist", "element": "C1", "direction": [1, 0, 0], "points": [[0, 1.0], [1, 3.0]], "relative": True},
                   {"case": "LL", "kind": "point", "element": "C1", "direction": [1, 0, 0], "a": 5.0, "P": 7.0}]
    ref = analyze(m)["cases"]["LL"]["reactions"]
    m["nodes"].append({"id": "NX", "x": 0.0, "y": 0.0, "z": 4.0, "level": 1})
    new = split_member(m, "C1", next(n for n in m["nodes"] if n["id"] == "NX"))
    assert new == "C1-2" and c["j"] == "NX"
    out = analyze(m)["cases"]["LL"]["reactions"]
    for nid, r in ref.items():
        assert out[nid] == pytest.approx(r, abs=1e-3 + 1e-4 * max(map(abs, r)))


def test_refused_positions():
    m = warehouse()
    for at in ({"level": 9.0}, {"bay": "y:B-C"}, {"frames": ["9"]}, {"ecc": -0.2}):
        with pytest.raises(ValueError):
            apply_crane(m, {"span": 13.8}, at)
    w = apply_crane(m, {"span": 12.0}, {"ecc": 0.6, "level": 5.8})["summary"]["warnings"]
    assert len(w) == 2 and "crane span" in w[0] and "rail top" in w[1]


def test_endpoints():
    m = warehouse()
    r = client.post("/api/tools/crane", json={"input": {"capacity": 5}, "model": m})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok" and j["bays"][0]["name"] == "A–B" and j["svg"]["beam"].startswith("<svg")
    h = client.post("/api/tools/crane/sheet", json={"input": {"capacity": 5}, "info": {"project": "โรงงานทดสอบ"}})
    assert h.status_code == 200 and "โรงงานทดสอบ" in h.text and "คานรางเครน" in h.text
    a = client.post("/api/tools/crane/apply", json={"model": m, "input": {"span": 13.8}, "at": {}})
    assert a.status_code == 200 and len(a.json()["summary"]["cases"]) == 4
    assert client.post("/api/tools/crane", json={"input": {"span": -1}}).status_code == 400
    assert "ตัน" in crane_sheet({"wheels": 4, "wheelbase": 3.0, "wheel_max": 4.0})
