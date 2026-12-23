"""Cold-formed lip channels: AISI S100-16 strengths, design in a model, Suggest sizes and the purlin tool.

Independent references: closed-form hand calculations written out in the tests, and elastic buckling stresses from the
finite strip method, run once with the open-source program pyCUFSM 0.2.0 (sharp-corner centre-line model of the same sizes, simply
supported, E = 200 GPa, nu = 0.3). The finite strip numbers are quoted in FSM below."""
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from structural import coldformed as cf
from structural.api import app
from structural.calcsheet import build_calcsheet
from structural.purlin import _inputs, beam, check_size, run
from structural.sections import MATERIALS
from structural.steel_catalog import CATALOG, as_section, family
from structural.steel_design import Forces, NotCovered, Params, check_member, geometry, steel_design
from structural.steel_sizing import suggest_sections
from structural.structures import generate_warehouse

E, G, FY = 200e6, 200e6 / 2.6, 245e3
client = TestClient(app)


def _lc(name, **kw):
    return cf.lipc({**as_section(next(e for e in CATALOG if e["name"] == name), "SS400"), **kw})


def _free(h, b, c, t, **kw):
    return cf.lipc({"shape": "lipchannel", "material": "SS400", "h": h, "b": b, "c": c, "t": t, **kw})


# size: (Fcrd bending, Fcrd compression, LTB at 2.5 m and 4 m, compression at 2.5 m and 4 m), MPa, pyCUFSM
FSM = {"LC 100x50x20x2.3": (1156, 652, 219.5, 105.2, 100.1, 46.0), "LC 125x50x20x2.3": (1021, 510, 201.0, 92.9, 114.2, 44.9),
       "LC 150x65x20x2.3": (656, 366, 283.1, 123.1, 144.2, 67.3), "LC 150x50x20x3.2": (1360, 578, 199.7, 96.9, 106.0, 41.7),
       "LC 150x75x25x3.2": (928, 556, 396.9, 177.9, 174.2, 84.1), "LC 200x75x20x3.2": (685, 344, 343.3, 148.7, 204.9, 89.5)}


# ------------------------------------------------------------------------------------------------ section model
def test_bend_radius_reproduces_the_supplier_areas():
    """Inside radius R = t: centre-line length x t equals the table area (known misprinted rows aside)."""
    for e in family("LC"):
        s = _lc(e["name"])
        if e["name"].startswith(("LC 90x45x15", "LC 120x60x25")):
            continue
        assert s.Am == pytest.approx(e["A"], rel=0.003), e["name"]
        # by hand: straight lengths less four corners of centre-line radius 1.5 t
        L = (s.h - s.t) + 2 * (s.b - s.t) + 2 * (s.c - s.t / 2) - 4 * (2 - math.pi / 2) * 1.5 * s.t
        assert s.Am == pytest.approx(L * s.t, rel=2e-3)


@pytest.mark.parametrize("name", list(FSM))
def test_elastic_buckling_against_finite_strips(name):
    s = _lc(name)
    db, dc, m25, m40, p25, p40 = FSM[name]
    b, c = (cf.distortional_stress(s, E, G, k)["Fcrd"] / 1000 for k in (True, False))
    assert 0.84 < b / db < 1.0                     # the closed form is conservative in bending
    assert 0.98 < c / dc < 1.10
    for L, m, p in ((2.5, m25, p25), (4.0, m40, p40)):
        assert cf.ltb_stress(s, E, G, L, L, 1.0) / 1000 == pytest.approx(m, rel=0.05)
        assert cf.compression(s, FY, E, G, L, L, L)["Fcre"] / 1000 == pytest.approx(p, rel=0.04)


def test_lateral_torsional_buckling_is_the_classical_formula():
    s, L = _lc("LC 150x65x20x3.2"), 4.5
    Mcr = math.pi / L * math.sqrt(E * s.Iy * (G * s.J + math.pi ** 2 * E * s.Cw / L ** 2))
    m = cf.flexure_major(s, FY, E, G, L)
    assert m["Fcre"] * s.Sx == pytest.approx(Mcr, rel=1e-9)
    assert m["Fcre"] <= 0.56 * FY and m["Fn"] == m["Fcre"]                 # elastic range: Fn = Fcre
    assert m["phiMn"] == pytest.approx(0.9 * Mcr, rel=1e-6) and "lateral-torsional" in m["limit"]
    # inelastic range by hand, with Cb
    m = cf.flexure_major(s, FY, E, G, 2.0, 1.2)
    Fe = 1.2 * math.pi / 2 * math.sqrt(E * s.Iy * (G * s.J + math.pi ** 2 * E * s.Cw / 4)) / s.Sx
    assert 0.56 * FY < Fe < 2.78 * FY
    assert m["Fn"] == pytest.approx(10 / 9 * FY * (1 - 10 * FY / (36 * Fe)), rel=1e-9)


# ------------------------------------------------------------------------------------------------ local buckling
def test_stocky_braced_section_yields():
    s = _lc("LC 100x50x20x3.2")
    m = cf.flexure_major(s, FY, E, G, 0.0)
    assert m["phiMn"] == pytest.approx(0.9 * s.Sx * FY) and m["limit"] == "yielding"
    assert s.Sx == pytest.approx(21.3e-6, rel=0.01)                        # the supplier's Zx in cm3


def test_effective_widths_of_a_slender_section_by_hand():
    """200x75x20x1.6, Fy 400 MPa: web, flange and lip worked out from the clauses for uniform compression and bending."""
    s = _free(0.200, 0.075, 0.020, 0.0016)
    Fy, t = 400e3, 1.6                                                     # widths below in mm, stresses in MPa
    w, h, d = 75 - 4 * t, 200 - 4 * t, 20 - 2 * t                          # flat widths with R = t
    assert (s.w, s.hw, s.d) == pytest.approx((w / 1000, h / 1000, d / 1000))

    def eff(k, width, f):
        lam = math.sqrt(f / (k * math.pi ** 2 * 200e3 / (12 * 0.91) * (t / width) ** 2))
        return width if lam <= 0.673 else width * (1 - 0.22 / lam) / lam
    S = 1.28 * math.sqrt(200e3 / 400)
    Ia = min(399 * t ** 4 * (w / t / S - 0.328) ** 3, t ** 4 * (115 * w / t / S + 5))
    RI = min(d ** 3 * t / 12 / Ia, 1)
    n = max(0.582 - w / t / (4 * S), 1 / 3)
    k = min((4.82 - 5 * 20 / w) * RI ** n + 0.43, 4)
    assert 20 / w > 0.25 and RI < 1 and w / t > 0.328 * S
    bf = eff(k, w, 400)
    # uniform compression at Fy
    lost = (h - eff(4, h, 400)) + 2 * (w - bf) + 2 * (d - eff(0.43, d, 400) * RI)
    Ae = cf.effective_area(s, Fy, E)["Ae"]
    assert Ae == pytest.approx(s.A * (1 - lost * t * 1e-6 / s.Am), rel=1e-9) and Ae / s.A < 0.6
    # bending: iterate the neutral axis here with thin strips of 0.02 mm (independent of the program's segments)
    r = cf.effective_major(s, Fy, E)
    na = r["na"] * 1000
    f = lambda y: 400 * (y - na) / (100 - na)                              # noqa: E731
    psi = -f(-h / 2) / f(h / 2)
    be = eff(4 + 2 * (1 + psi) ** 3 + 2 * (1 + psi), h, f(h / 2))
    b1, b2 = be / (3 + psi), be / 2
    assert psi > 0.236 and 200 / 75 <= 4 and b1 + b2 < h / 2 - na          # the web is partly effective
    fl = r["flange"]
    assert fl["b"] * 1000 == pytest.approx(bf, rel=1e-6) and fl["b1"] == pytest.approx(fl["b"] / 2 * RI)
    f1, f2 = f(h / 2), f(h / 2 - d)
    ds = eff(0.578 / (f2 / f1 + 0.34), d, f1) * RI
    y, dy = np.arange(-h / 2 + 0.01, h / 2, 0.02), 0.02
    web = np.where((y < na + b2) | (y > h / 2 - b1), t, 0.0)
    lip = np.where((y < -h / 2 + d) | ((y > h / 2 - ds)), t, 0.0)
    a = [(web + lip) * dy, np.array([w * t, bf * t])]
    ys = [y, np.array([-(200 - t) / 2, (200 - t) / 2])]
    rc = 1.5 * t                                                           # corners: quarter arcs of radius rc
    ang = np.radians(np.arange(0.25, 90, 0.5))
    for sg in (1, -1):
        for _ in range(2):
            a.append(np.full(len(ang), rc * math.pi / 360 * t))
            ys.append(sg * (h / 2 + rc * np.sin(ang)))
    a, ys = np.concatenate(a), np.concatenate(ys)
    yc = (a * ys).sum() / a.sum()
    assert yc == pytest.approx(na, abs=0.05)                               # the program's neutral axis is the fixed point
    I = (a * (ys - yc) ** 2).sum()
    assert r["Se"] == pytest.approx(I / (100 - yc) * 1e-9 * s.Sx / (s.Ixm / 0.1), rel=2e-3)
    assert 0.6 < r["Se"] / s.Sx < 0.95


def test_distortional_strength_curve():
    s = _free(0.200, 0.075, 0.020, 0.0016)
    m = cf.flexure_major(s, 400e3, E, G, 0.0)
    My, Mcrd = s.Sx * 400e3, s.Sx * cf.distortional_stress(s, E, G, True)["Fcrd"]
    x = math.sqrt(Mcrd / My)
    assert x < 1 / 0.673
    assert m["Mnd"] == pytest.approx((1 - 0.22 * x) * x * My)
    assert m["phiMn"] == pytest.approx(0.9 * min(m["Mnd"], m["Mnl"]))
    # flange section properties against direct integration of an L of plates b and d (thin walls)
    q = cf.flange_props(s)
    b, d, t = 0.0734, 0.0192, 0.0016
    xx = np.concatenate([np.linspace(0, b, 40001), np.full(20001, b)])
    yy = np.concatenate([np.zeros(40001), np.linspace(0, -d, 20001)])
    w = np.concatenate([np.full(40001, b / 40001), np.full(20001, d / 20001)]) * t
    xc, yc = (w * xx).sum() / w.sum(), (w * yy).sum() / w.sum()
    assert q["Af"] == pytest.approx(w.sum()) and q["hxf"] == pytest.approx(-xc, rel=1e-3) and q["yof"] == pytest.approx(yc, rel=1e-3)
    assert q["xof"] == pytest.approx(b - xc, rel=1e-3)
    assert q["Iyf"] == pytest.approx((w * (xx - xc) ** 2).sum(), rel=2e-3)
    assert q["Ixf"] == pytest.approx((w * (yy - yc) ** 2).sum(), rel=2e-2)
    assert abs(q["Ixyf"]) == pytest.approx(abs((w * (xx - xc) * (yy - yc)).sum()), rel=2e-3)


def test_compression_and_shear_by_hand():
    s = _lc("LC 100x50x20x2.3")
    L = 3.0
    c = cf.compression(s, FY, E, G, L, L, L)
    sx, sy = math.pi ** 2 * E * s.Ix / (s.A * L ** 2), math.pi ** 2 * E * s.Iy / (s.A * L ** 2)
    ro2 = (s.Ix + s.Iy) / s.A + s.x0 ** 2
    st = (G * s.J + math.pi ** 2 * E * s.Cw / L ** 2) / (s.A * ro2)
    # the coupled mode solves (F - sx)(F - st) = F^2 x0^2 / ro2
    F = c["Fcre"]
    assert min(sy, F) == pytest.approx(F)
    if F < sy:
        assert (F - sx) * (F - st) == pytest.approx(F ** 2 * s.x0 ** 2 / ro2, rel=1e-6)
    lam2 = FY / F
    Fn = 0.658 ** lam2 * FY if lam2 <= 2.25 else 0.877 * F
    assert c["phiPn"] == pytest.approx(0.85 * Fn * cf.effective_area(s, Fn, E)["Ae"])
    v = cf.shear(s, FY, E, "z")                                            # h/t = 90.8/2.3: yields
    assert v["phiVn"] == pytest.approx(0.95 * 0.6 * FY * 0.0908 * 0.0023)
    thin = _free(0.250, 0.075, 0.020, 0.0014)                              # h/t = 174.6: elastic shear buckling
    v = cf.shear(thin, 400e3, E, "z")
    hw = 0.250 - 4 * 0.0014
    assert v["lambda_v"] > 1.227
    assert v["phiVn"] == pytest.approx(0.95 * 5.34 * math.pi ** 2 * E / (12 * 0.91) * (0.0014 / hw) ** 2 * hw * 0.0014)


def test_minor_axis_bending_never_above_first_yield():
    for e in family("LC"):
        s = _lc(e["name"])
        m = cf.flexure_minor(s, FY, E, G, 0.5, 0.5)
        assert 0.75 * s.Sy_ * FY < m["Mn"] <= 1.0001 * s.Sy_ * FY, e["name"]
    s = _lc("LC 150x50x20x4.5")                                            # stocky: exactly S Fy
    assert cf.flexure_minor(s, FY, E, G, 0.1, 0.1)["Mn"] == pytest.approx(s.Sy_ * FY, rel=5e-3)


def test_outside_the_scope_is_not_covered():
    for bad in (dict(h=0.4, b=0.075, c=0.02, t=0.0016), dict(h=0.2, b=0.12, c=0.02, t=0.0016), dict(h=0.1, b=0.03, c=0.02, t=0.002)):
        with pytest.raises(NotCovered):
            _free(**bad)


# ------------------------------------------------------------------------------------------------ members of a model
def test_member_check_interaction_by_hand():
    sec = as_section(next(e for e in CATALOG if e["name"] == "LC 150x65x20x3.2"), "SS400")
    x = np.linspace(0, 3, 5)
    f = Forces(x, N=np.full(5, -10.0), Vy=np.zeros(5), Vz=np.array([4, 2, 0, -2, -4.0]), T=np.zeros(5),
               My=np.array([0, 2.25, 3, 2.25, 0]), Mz=np.array([0, 0.15, 0.2, 0.15, 0]))
    r = check_member(sec, MATERIALS["SS400"], Params(L=3.0, Lb=1.0), [("U1", f)], "EIT")
    ck = {c["id"]: c for c in r["checks"]}
    s = cf.lipc(sec)
    Pn = cf.compression(s, FY, E, G, 3, 3, 3)["phiPn"]
    Mx, Mz = cf.flexure_major(s, FY, E, G, 1.0)["phiMn"], cf.flexure_minor(s, FY, E, G, 3.0, 1.0)["phiMn"]
    assert ck["interaction"]["ratio"] == pytest.approx(10 / Pn + 3 / Mx + 0.2 / Mz)
    assert ck["bending_shear"]["ratio"] == pytest.approx(3 / (0.9 * s.Sx * FY), rel=1e-6)
    assert all(c["clause"].startswith("S100") for c in r["checks"])
    g = geometry(sec)
    assert g.shape == "lipchannel" and g.x0 == pytest.approx(-s.x0) and g.t == 0.0032


@pytest.fixture(scope="module")
def warehouse():
    m = generate_warehouse({"standard": "TH"})
    pur = sorted({e["section"] for e in m["elements"] if e.get("role") == "purlin"})
    assert pur
    for sid in pur:
        m["sections"][sid] = as_section(next(e for e in CATALOG if e["name"] == "LC 150x50x20x2.3"), "SS400")
    for e in m["elements"]:
        if e.get("role") == "purlin":
            e["design"] = {"Lb": 2.0}
    return m, pur


def test_purlins_of_a_warehouse(warehouse):
    m, pur = warehouse
    d = steel_design(m)
    mem = [d["members"][e["id"]] for e in m["elements"] if e["section"] in pur]
    assert mem and all(x["status"] in ("ok", "fail") and x["util"] > 0 for x in mem)
    assert all("phiMny" in x["props"] for x in mem)
    ec = steel_design(m, "EC3")["members"]
    assert ec[mem[0]["id"]]["status"] == "not_covered"
    doc = build_calcsheet(m, {"title": "t"})
    assert "AISI S100-16 LRFD" in doc and "โมดูลัสหน้าตัดประสิทธิผล" in doc


def test_suggest_lip_channels(warehouse):
    m, pur = warehouse
    lock = {s: "lock" for s in m["sections"] if s not in pur}
    r = suggest_sections(m, groups=lock, limit_slenderness=False)
    for sid in pur:
        row = next(g for g in r["groups"] if g["section"] == sid)
        assert row["families"] == ["LC"] and row["to"].startswith("LC ") and row["max_util"] <= 1.0
        # a lighter size of the catalogue does not pass
        fam = family("LC")
        k = [e["name"] for e in fam].index(r["sections"][sid]["catalog"])
        if k:
            m2 = {**m, "sections": {**r["sections"], sid: as_section(fam[k - 1], "SS400")}}
            d = steel_design(m2)
            assert max(d["members"][e["id"]]["util"] for e in m["elements"] if e["section"] == sid) > 1.0


# ------------------------------------------------------------------------------------------------ the purlin tool
def test_continuous_beam_coefficients():
    b1, b2, b3 = (beam(4.0, [3.0] * n, 401) for n in (1, 2, 3))
    q = 3.0 * 16
    assert b1["M"].max() == pytest.approx(q / 8) and b1["d"].max() == pytest.approx(5 * 3 * 4 ** 4 / 384)
    assert b2["M"].min() == pytest.approx(-q / 8) and b2["M"].max() == pytest.approx(9 * q / 128, rel=1e-4)
    assert b2["d"].max() == pytest.approx(3 * 4 ** 4 / 184.6, rel=2e-3)
    assert b3["M"].min() == pytest.approx(-0.1 * q) and b3["M"].max() == pytest.approx(0.08 * q, rel=1e-4)
    assert beam(4.0, [3.0, 0, 3.0], 401)["M"].max() == pytest.approx(0.1013 * q, rel=2e-3)      # alternate spans


def test_simple_purlin_by_hand():
    """6 m span at 1.2 m, 10 degrees, one sag rod, 5 + 30 kg/m2 and 80 kg/m2 uplift."""
    k = 9.80665 / 1000
    p = _inputs({"span": 6, "spacing": 1.2, "slope": 10, "spans": 1, "sag_rods": 1, "dead": 5 * k, "live": 30 * k, "wind_up": 80 * k})
    r = check_size(next(e for e in CATALOG if e["name"] == "LC 150x50x20x3.2"), p)
    ck = {c["id"]: c for c in r["checks"]}
    s = _lc("LC 150x50x20x3.2")
    ca, sa = math.cos(math.radians(10)), math.sin(math.radians(10))
    sw = 8.607e-4 * 7850 * k
    D, Lv = 5 * k * 1.2 + sw, 30 * k * 1.2 * ca
    wn, wp = 1.4 * D * ca + 1.7 * Lv * ca, 1.4 * D * sa + 1.7 * Lv * sa
    assert ck["major_top"]["demand"] == pytest.approx(wn * 36 / 8) and ck["major_top"]["capacity"] == pytest.approx(0.9 * s.Sx * FY)
    assert ck["minor"]["demand"] == pytest.approx(wp * 9 / 8)              # two 3 m parts over the sag rod: wL2/8 there
    up = 1.3 * 80 * k * 1.2 - 0.9 * D * ca
    assert ck["major_bottom"]["demand"] == pytest.approx(up * 36 / 8) and "TH3" in ck["major_bottom"]["where"]
    cap = ck["major_bottom"]["strength"]
    assert cap["Lb"] == 3.0 and cap["Cb"] == pytest.approx(1.25)           # half of a parabola: 12.5/9.625 = 1.299, rounded down to 0.05
    assert ck["shear"]["demand"] == pytest.approx(max(wn, up) * 3)
    assert ck["defl_live"]["demand"] == pytest.approx(5 * Lv * ca * 6 ** 4 / (384 * E * 280e-8) * 1000, rel=2e-3)
    assert r["reactions"]["up"] == pytest.approx(up * 3) and r["reactions"]["down"] == pytest.approx(wn * 3)


def test_auto_size_is_the_lightest_that_passes():
    r = run({"span": 6, "spacing": 1.2, "wind_up": 0.8, "sag_rods": 1})
    c = r["candidates"]
    k = next(i for i, q in enumerate(c) if q["name"] == r["auto"])
    assert c[k]["ok"] and c[k]["util"] <= 1 and k > 0
    assert all(not q["ok"] and q["util"] > 1 for q in c[:k])               # every lighter size fails
    assert r["selected"]["name"] == r["auto"]
    # more sag rods and the sheeting help, less bracing does not
    u = lambda **kw: run({"span": 6, "spacing": 1.2, "wind_up": 0.8, "section": r["auto"], **kw})["selected"]   # noqa: E731
    cap = lambda q, i: next(x for x in q["checks"] if x["id"] == i)["capacity"]                                     # noqa: E731
    assert cap(u(sag_rods=2), "major_bottom") > cap(u(sag_rods=0), "major_bottom")
    assert cap(u(sheeting=False, sag_rods=0), "major_top") < cap(u(sag_rods=0), "major_top")
    s = _lc(r["auto"])
    assert cap(u(R=0.6), "major_bottom") == pytest.approx(0.9 * 0.6 * cf.effective_major(s, FY, E)["Se"] * FY)
    assert run({"span": 6, "spacing": 1.2, "t_min": 3.0})["selected"]["section"]["t"] >= 0.003


def test_purlin_api():
    d = client.get("/api/tools/purlin/options").json()
    assert d["grades"]["SSCS400"] == 245 and len(d["sizes"]) == len(family("LC"))
    q = client.post("/api/tools/purlin", json={"inputs": {"spans": 3, "sag_rods": 2, "wind_up": 1.0}})
    assert q.status_code == 200 and q.json()["selected"]["ok"] and "<svg" in q.json()["figure"]
    q = client.post("/api/tools/purlin/sheet", json={"inputs": {"wind_up": 1.0, "R": 0.6}, "info": {"project": "โกดัง ก"}})
    assert q.status_code == 200 and "โกดัง ก" in q.text and "กก." in q.text and "I6.2.1" in q.text
    for bad in ({"span": 50}, {"spans": 9}, {"section": "LC 1x1"}, {"dead": -1}):
        assert client.post("/api/tools/purlin", json={"inputs": bad}).status_code == 400
