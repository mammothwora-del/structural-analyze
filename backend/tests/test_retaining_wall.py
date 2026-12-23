"""RC cantilever retaining wall tool. The expected numbers are worked out by hand in the comments, not copied from the program."""
import math
import re

import pytest
from fastapi.testclient import TestClient

from structural.api import app
from structural.retaining_wall import _bearing, rankine_ka, rankine_kp, suggest_dimensions, wall_design

client = TestClient(app)
ap = pytest.approx


def by_id(r, key="strength"):
    return {c["id"]: c for c in r[key]}


# H 3.0, Df 0.8, stem 0.20/0.25 (sloping front face), base 0.40 thick, toe 0.40, heel 2.15, gamma 1.8, phi 30, q 500 kg/m2
WALL = {"H": 3.0, "Df": 0.8, "t_top": 0.20, "t_bot": 0.25, "tb": 0.40, "toe": 0.40, "heel": 2.15, "gamma": 1.8, "phi": 30, "beta": 0,
        "q": 500, "gamma_c": 2.4, "mu": 0.45, "qa": 10, "fc": 240, "grade": "SD40"}


def test_hand_calculation_stability():
    """B = 0.40 + 0.25 + 2.15 = 2.80 m, total height 3.80 m, stem 3.40 m, Ka = tan²(45 − 15) = 1/3.
    Vertical (t/m, arm from the toe end):
      stem 0.20 × 3.40 × 2.4       = 1.632  × 0.550                  = 0.8976
      taper 0.05 × 3.40/2 × 2.4    = 0.204  × (0.40 + 2/3 × 0.05)    = 0.0884
      base 2.80 × 0.40 × 2.4       = 2.688  × 1.40                   = 3.7632
      soil 2.15 × 3.40 × 1.8       = 13.158 × (0.65 + 1.075)         = 22.6976
      case A                         17.682                            27.4468
      toe soil 0.40 × 0.40 × 1.8   = 0.288  × 0.20                   = 0.0576
      surcharge 2.15 × 0.5         = 1.075  × 1.725                  = 1.8544
      case B                         19.045                            29.3587
    Horizontal: soil 1.8 × 3.8²/6 = 4.332 at 3.8/3; surcharge 0.5 × 3.8/3 = 0.6333 at 1.90
      H = 4.9653, Mo = 5.4872 + 1.2033 = 6.6905"""
    r = wall_design(WALL)
    A, B = r["cases"]
    assert r["Ka"] == ap(1 / 3)
    assert (A["V"], A["MR"], A["Mo"], A["H"]) == ap((17.682, 27.4468, 6.6905, 4.9653), abs=2e-4)
    assert (B["V"], B["MR"], B["Mo"]) == ap((19.045, 29.3587, 6.6905), abs=2e-4)
    assert A["fs_ot"] == ap(27.4468 / 6.6905, rel=1e-4)                    # 4.10
    assert A["fs_sl"] == ap(0.45 * 17.682 / 4.9653, rel=1e-4)              # 1.60, no passive pressure
    # case B: x = 22.6682/19.045 = 1.19024, e = 0.20976 < 2.8/6; q = 6.8018 (1 ± 0.44949)
    b = B["bearing"]
    assert b["e"] == ap(0.20976, abs=1e-4)
    assert (b["q0"], b["q1"]) == ap((9.8591, 3.7445), abs=1e-3)
    ch = by_id(r, "stability")
    assert ch["bearing"]["demand"] == ap(9.8591, abs=1e-3) and ch["bearing"]["combo"] == "case B"
    assert ch["overturning"]["combo"] == ch["sliding"]["combo"] == "case A"


def test_hand_calculation_stem_bars():
    """At the top of the base, h = 3.40 m: P = 1.8 × 3.4²/6 + 0.5 × 3.4/3 = 3.468 + 0.56667, M = 3.468 × 3.4/3 + 0.56667 × 1.7 = 4.89373.
    Mu = 8.31935 t·m, Vu = 6.8589 t. DB16: d = 25 − 5 − 0.8 = 19.2 cm.
    Rn = 831935/(0.9 × 100 × 19.2²) = 25.075 ksc, m = 4000/(0.85 × 240) = 19.608
    rho = (1 − √(1 − 2 × 19.608 × 25.075/4000))/19.608 = 0.0067110, As = 12.885 cm²/m -> DB16 @ 0.15 = 13.40
    phi Vc = 0.85 × 0.53 √240 × 100 × 19.2 = 13,400 kg"""
    r = wall_design(WALL)
    s = r["design"]["stem"]
    assert (s["M"], s["V"], s["Mu"], s["Vu"]) == ap((4.89373, 4.03467, 8.31935, 6.85893), abs=1e-4)
    m = 4000 / (0.85 * 240)
    rn = 8.31935e5 / (0.9 * 100 * 19.2 ** 2)
    As = (1 - math.sqrt(1 - 2 * m * rn / 4000)) / m * 100 * 19.2
    assert s["d"] == ap(19.2) and s["As_req"] == ap(As, rel=1e-3) and As == ap(12.885, abs=0.01)
    assert (s["bar"], s["s"]) == ("DB16", 15.0)
    a = s["As"] * 4000 / (0.85 * 240 * 100)
    assert s["phiMn"] == ap(0.9 * s["As"] * 4000 * (19.2 - a / 2) / 1e5)
    assert s["phiVc"] == ap(0.85 * 0.53 * math.sqrt(240) * 100 * 19.2 / 1000)
    c = by_id(r)
    assert c["stem_flexure"]["ratio"] < 1 and c["stem_shear"]["ratio"] == ap(6.85893 / 13.3999, rel=1e-3)


def test_hand_calculation_toe_and_heel():
    """Toe, case B service pressure: 9.8591 at the end, 9.8591 − 0.4 × (9.8591 − 3.7445)/2.8 = 8.9856 at the stem.
      M = 0.4²/6 × (2 × 9.8591 + 8.9856) = 0.76544; Mu = 1.7 M − 0.9 × 0.96 × 0.4²/2 = 1.23212 t·m
    Heel, 0.9D + 1.7H: N = 0.9 × 17.682 = 15.9138, M = 0.9 × 27.4468 − 1.7 × 6.6905 = 13.32827, x = 0.83753 < 2.8/3
      so the base opens: contact 3x = 2.51258, qmax = 2N/3x = 12.6673
      down on the heel: 0.9 × (3.4 × 1.8 + 0.96) × 2.15²/2 = 14.7270
      up: the triangle beyond the stem face is 2.51258 − 0.65 = 1.86258 long, 12.6673 × 1.86258/2.51258 = 9.39032 high,
      M = 9.39032 × 1.86258²/6 = 5.42946;  Mu = 9.2975 t·m"""
    r = wall_design(WALL)
    c = by_id(r)
    assert r["design"]["toe"]["toe_M"] == ap(1.23212, abs=1e-4)
    assert r["design"]["heel"]["Mu"] == ap(9.2975, abs=2e-3)
    assert c["heel_flexure"]["combo"] == "0.9D + 1.7H"
    # bearing neglected: 1.4 × 7.08 × 2.15²/2 + 1.7 × 0.5 × 2.15²/2 = 22.9087 + 1.9646
    n = wall_design({**WALL, "heel_bearing": "neglect"})["design"]["heel"]
    assert n["Mu"] == ap(24.8733, abs=1e-3)
    assert n["Vu"] == ap(1.4 * 7.08 * 2.15 + 1.7 * 0.5 * 2.15, abs=1e-6)


def test_published_example_das():
    """B. M. Das, Principles of Foundation Engineering, chapter on retaining walls, the cantilever wall with a 10° backfill:
    stem 6 m, 0.5 m at the top and 0.7 m at the base, base 4.0 × 0.7 m (toe 0.7, heel 2.6), gamma 18, phi 30°, concrete 23.58 kN/m³.
    Printed results as we remember them (the book was not at hand when this test was written): sum V 470.45 kN, resisting moment
    1128.98 kN·m, overturning 379.25 kN·m, FS 2.98, e 0.406 m, q 189.2 and 45.99 kN/m². The sums are repeated here in the open,
    so the test does not rest on that memory. (The units cancel: kN are put in where the tool expects tonnes.)"""
    r = wall_design({"H": 5.2, "Df": 1.5, "t_top": 0.5, "t_bot": 0.7, "tb": 0.7, "toe": 0.7, "heel": 2.6, "gamma": 18, "phi": 30, "beta": 10,
                     "q": 0, "gamma_c": 23.58, "toe_soil": "none", "qa": 200})
    A = r["cases"][0]
    H = 6.7 + 2.6 * math.tan(math.radians(10))                              # 7.158 m
    c10, c30 = math.cos(math.radians(10)), math.cos(math.radians(30))
    Ka = c10 * (c10 - math.sqrt(c10 ** 2 - c30 ** 2)) / (c10 + math.sqrt(c10 ** 2 - c30 ** 2))
    assert Ka == ap(0.3495, abs=1e-4)
    Pa = 0.5 * 18 * H * H * Ka
    Pv, Ph = Pa * math.sin(math.radians(10)), Pa * c10
    W = [(6 * 0.5 * 23.58, 1.15), (0.5 * 0.2 * 6 * 23.58, 0.7 + 0.4 / 3), (4 * 0.7 * 23.58, 2.0), (6 * 2.6 * 18, 2.7),
         (0.5 * 2.6 * (H - 6.7) * 18, 1.4 + 2.6 * 2 / 3), (Pv, 4.0)]
    V, MR, Mo = sum(w for w, _ in W), sum(w * x for w, x in W), Ph * H / 3
    assert (A["V"], A["MR"], A["Mo"]) == ap((V, MR, Mo), rel=1e-6)
    assert V == ap(470.45, rel=1e-3) and MR == ap(1128.98, rel=1e-3) and Mo == ap(379.25, rel=2e-3)
    assert A["fs_ot"] == ap(2.98, abs=0.01) and A["e"] == ap(0.406, abs=0.002)
    assert (A["bearing"]["q0"], A["bearing"]["q1"]) == ap((189.2, 45.99), rel=4e-3)


def test_rankine_coefficients():
    assert rankine_ka(30) == ap(math.tan(math.radians(30)) ** 2)
    assert rankine_ka(35) * rankine_kp(35) == ap(1.0)
    assert rankine_ka(30, 29.999) == ap(math.cos(math.radians(30)), abs=0.02)   # slope at the friction angle: Ka -> cos(beta)
    assert rankine_ka(30, 15) > rankine_ka(30, 0)


def test_water_behind_the_wall():
    """Water 1.8 m above the underside: dry soil 2.0 m, buoyant (2.0 − 1.0) below.
    Soil: Ka × [1.8 × 2²/2 + 1.8 × 2 × 1.8 + 1.0 × 1.8²/2] = (3.6 + 6.48 + 1.62)/3 = 3.90 t; water 1.8²/2 = 1.62 t at 0.60 m
    Soil moment: [3.6 × (1.8 + 2/3) + 6.48 × 0.9 + 1.62 × 0.6]/3 = 5.2280
    Uplift 1.8 × 2.8/2 = 2.52 t at 2/3 × 2.8 from the toe = 4.704 t·m"""
    r = wall_design({**WALL, "q": 0, "hw": 1.8, "gamma_sat": 2.0})
    f = {x["id"]: x for x in r["forces"]}
    assert (f["soil"]["H"], f["soil"]["M"]) == ap((3.90, 5.2280), abs=1e-4)
    assert (f["water"]["H"], f["water"]["M"]) == ap((1.62, 0.972), abs=1e-6)
    assert (r["uplift"]["U"], r["uplift"]["M"]) == ap((2.52, 4.704), abs=1e-6)
    A = r["cases"][0]
    assert A["Mo"] == ap(5.2280 + 0.972 + 4.704, abs=1e-4)
    # soil on the heel: 1.4 m saturated, 2.0 m moist
    assert A["V"] == ap(1.632 + 0.204 + 2.688 + 2.15 * (1.4 * 2.0 + 2.0 * 1.8), abs=1e-6)
    assert A["N"] == ap(A["V"] - 2.52) and A["friction"] == ap(0.45 * A["N"])
    dry = wall_design({**WALL, "q": 0})
    assert A["fs_sl"] < dry["cases"][0]["fs_sl"] and A["fs_ot"] < dry["cases"][0]["fs_ot"]


def test_partial_contact():
    b = _bearing(10.0, 0.5, 3.0)                  # e = 1.0 > 0.5: qmax = 2N/(3a), contact 3a
    assert b["qmax"] == ap(2 * 10 / 1.5) and b["contact"] == ap(1.5) and b["q1"] == 0.0
    assert b["qmax"] * b["contact"] / 2 == ap(10.0)                # equilibrium
    b = _bearing(10.0, 2.5, 3.0)                  # towards the heel
    assert b["q0"] == 0.0 and b["q1"] == ap(2 * 10 / 1.5)
    assert not _bearing(10.0, -0.1, 3.0)["ok"]
    r = wall_design({**WALL, "heel": 1.2})
    c = by_id(r, "stability")
    assert c["eccentricity"]["ratio"] > 1 and r["status"] == "fail"
    assert by_id(wall_design({**WALL, "heel": 1.2, "full_contact": False}), "stability")["eccentricity"]["ratio"] < c["eccentricity"]["ratio"]


def test_wall_that_falls_over_gives_a_plain_failure():
    r = wall_design({**WALL, "H": 6, "heel": 0.3, "toe": 0.1})
    assert r["status"] == "fail" and r["cases"][0]["bearing"]["qmax"] is None
    assert client.post("/api/tools/retaining-wall", json={"inputs": {**WALL, "H": 6, "heel": 0.3, "toe": 0.1}}).status_code == 200
    assert client.post("/api/tools/retaining-wall/sheet", json={"inputs": {**WALL, "H": 6, "heel": 0.3, "toe": 0.1}}).status_code == 200


def test_passive_and_key():
    """D = 0.8 + 0.4 = 1.2 m, Kp = 3: Pp = 3 × 1.8 × 1.2²/2 = 3.888; counted × 0.5 = 1.944 t."""
    k = {**WALL, "key": True, "key_h": 0.4, "key_b": 0.3}
    r = wall_design({**k, "passive": True})
    assert r["Pp"] == ap(3.888) and r["Pp_used"] == ap(1.944)
    A = r["cases"][0]
    assert A["fs_sl"] == ap((0.45 * (17.682 + 0.288) + 1.944) / 4.9653, rel=1e-4)
    # key, full passive pressure: 4.32 to 6.48 over 0.4 m: V = 2.16, M = 4.32 × 0.08 + 2.16 × 0.4²/3 = 0.4608
    d = r["design"]["key"]
    assert (d["V"], d["M"], d["Mu"]) == ap((2.16, 0.4608, 1.7 * 0.4608))
    off = wall_design(k)
    assert off["Pp_used"] == 0 and any("key" in w.lower() for w in off["warnings"])


def test_piles_are_in_equilibrium():
    rows = [{"x": 0.3, "s": 0.8}, {"x": 1.4, "s": 1.6}, {"x": 2.5, "s": 0.8}]
    r = wall_design({**WALL, "foundation": "piles", "piles": rows, "hw": 1.0})
    for c in r["cases"]:
        n = [p / q["s"] for p, q in zip(c["piles"], rows)]
        assert sum(n) == ap(c["N"])
        assert sum(v * q["x"] for v, q in zip(n, rows)) == ap(c["MR"] - c["Mo"])
    D = r["cases"][0]
    f = {x["combo"]: x for x in r["piles"]["factored"]}["0.9D + 1.7H"]
    n = [p / q["s"] for p, q in zip(f["P"], rows)]
    assert sum(n) == ap(0.9 * D["V"] - 1.7 * D["U"])
    assert sum(v * q["x"] for v, q in zip(n, rows)) == ap(0.9 * D["MR"] - 1.7 * D["Mo"])
    assert r["piles"]["H_per_pile"] == ap(D["H"] / (1 / 0.8 + 1 / 1.6 + 1 / 0.8))
    # both rows behind the resultant (x = 20.756/17.682 = 1.174 m in case A): the back row is pulled, 17.682 × (1.4 − 1.17388)/1.2 = 3.332 t,
    # and with no tension capacity that must fail, not pass quietly
    t = wall_design({**WALL, "foundation": "piles", "piles": [{"x": 1.4, "s": 1}, {"x": 2.6, "s": 1}]})
    u = by_id(t, "stability")["pile_t"]
    assert u["demand"] == ap(3.332, abs=2e-3) and u["ratio"] > 1 and t["status"] == "fail"


def test_wall_in_front_of_the_heel_section_is_in_equilibrium():
    """Free body of everything in front of the back face of the stem, 0.9D + 1.7H, moments about that face at the underside of the base.
    Piles, so that the reactions under the base are known."""
    rows = [{"x": 0.2, "s": 1.0}, {"x": 2.6, "s": 1.0}]
    r = wall_design({**WALL, "foundation": "piles", "piles": rows, "toe_soil": "none"})
    P = {x["combo"]: x for x in r["piles"]["factored"]}["0.9D + 1.7H"]["P"]
    xb = 0.65
    down = 0.9 * (3.4 * 1.8 + 0.96) * 2.15 ** 2 / 2
    heel = down - P[1] * (2.6 - xb)                                          # in the heel at that face, tension at the top
    W = 0.9 * (1.632 * (0.65 - 0.55) + 0.204 * (0.65 - 0.40 - 0.05 * 2 / 3) + 0.96 * 0.65 ** 2 / 2)
    full = 1.7 * (4.332 * 3.8 / 3 + 0.63333 * 1.9)                           # whole earth pressure about the underside
    assert P[0] * (xb - 0.2) - W + heel == ap(full, abs=1e-3)
    assert r["design"]["heel"]["Mu"] >= heel - 1e-6                          # the design covers this section


def test_sloping_back_face_and_ground_slope():
    r = wall_design({**WALL, "batter": "back", "t_bot": 0.40, "beta": 10})
    w = {x["id"]: x for x in r["loads"]}
    B, tan = 0.4 + 0.4 + 2.15, math.tan(math.radians(10))
    # soil: rectangle on the heel + triangle over the sloping face + wedge above the top (from the back of the top, 2.35 m)
    area = 2.15 * 3.4 + 0.20 * 3.4 / 2 + 2.35 ** 2 * tan / 2
    assert w["soil"]["V"] == ap(area * 1.8)
    xc = (2.15 * 3.4 * (0.8 + 1.075) + 0.34 * (0.6 + 0.2 * 2 / 3) + 2.35 ** 2 * tan / 2 * (0.6 + 2.35 * 2 / 3)) / area
    assert w["soil"]["x"] == ap(xc)
    Hv = 3.8 + 2.35 * tan
    P = rankine_ka(30, 10) * (1.8 * Hv ** 2 / 2 + 0.5 * Hv)
    assert w["pav"]["V"] == ap(P * math.sin(math.radians(10))) and w["pav"]["x"] == ap(B)
    assert r["cases"][0]["H"] == ap(P * math.cos(math.radians(10)))


@pytest.mark.parametrize("inp", [{}, {"H": 2.0, "Df": 0.6}, {"H": 6.0, "Df": 1.2, "q": 1000, "mu": 0.5, "qa": 18}, {"H": 4.0, "hw": 1.5, "qa": 15, "mu": 0.55}])
def test_suggested_dimensions_pass_every_check(inp):
    r = suggest_dimensions(inp)
    assert r["suggested"] and r["status"] == "ok" and r["util"] <= 1 + 1e-9
    again = wall_design(r["inputs"])                              # and they still pass when sent back as inputs
    assert again["status"] == "ok" and again["util"] == ap(r["util"])


def test_suggest_says_when_nothing_works():
    with pytest.raises(ValueError, match="no base width"):
        suggest_dimensions({"H": 6, "mu": 0.1})
    with pytest.raises(ValueError, match="pile"):
        suggest_dimensions({"foundation": "piles"})


@pytest.mark.parametrize("bad", [{"H": 0}, {"H": None}, {"phi": 60}, {"beta": 30}, {"t_bot": 0.1}, {"hw": 9}, {"grade": "X"}, {"q": -1}, {"qa": 0},
                                 {"passive_factor": 2}, {"key": True, "key_x": 2.7}, {"foundation": "piles", "piles": [{"x": 1, "s": 1}]},
                                 {"foundation": "piles", "piles": [{"x": 1, "s": 1}, {"x": 9, "s": 1}]}])
def test_bad_inputs_get_a_message(bad):
    with pytest.raises(ValueError):
        wall_design(bad)
    a = client.post("/api/tools/retaining-wall", json={"inputs": bad})
    assert a.status_code in (400, 422) and a.json()["detail"]


def test_api_and_thai_sheet():
    a = client.post("/api/tools/retaining-wall", json={"inputs": WALL, "lang": "en"})
    assert a.status_code == 200
    d = a.json()
    assert d["status"] == "ok" and d["section_svg"].startswith("<svg") and "DB16 @ 0.15 m" in d["section_svg"] and "<svg" in d["pressure_svg"]
    assert "NOT checked" in " ".join(d["notes"])
    assert client.post("/api/tools/retaining-wall", json={"suggest": True}).json()["suggested"]
    for extra in ({}, {"foundation": "piles", "key": True, "passive": True, "hw": 1.5, "beta": 5}, {"heel_bearing": "neglect", "tb": 0.6}):
        s = client.post("/api/tools/retaining-wall/sheet", json={"inputs": {**WALL, **extra}, "info": {"project": "บ้าน <b>A</b>"}})
        assert s.status_code == 200 and "text/html" in s.headers["content-type"]
        assert "กำแพงกันดิน" in s.text and "<svg" in s.text and "<b>A</b>" not in s.text
        assert not re.search(r">\s*(nan|None|inf)\s*<", s.text)
