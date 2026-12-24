"""Seismic details of concrete (DPT 1301/1302-61 chapter 5.2) against hand calculation: a two-storey frame of four columns and one wall whose
forces follow from statics. The strengths are worked out again here with their own strain compatibility, not with the functions of the program."""
import io
import math

import pytest
from fastapi.testclient import TestClient

from structural import drawings
from structural.analysis import analyze
from structural.api import app
from structural.calcsheet import build_calcsheet
from structural.check_all import check_all
from structural.drawing_sheet import AREA
from structural.drawings import build_drawings
from structural.ductile import Curve, beam_mn, ductile_design, hook_length, levels
from structural.rc_design import BARS, KGF_PER_KN as K, KSC_PER_MPA
from structural.rc_quantities import takeoff
from structural.report import build_report
from structural.sections import MATERIALS
from structural.typical import design_all
from test_wall_design import _model as wall_model, _wall_y

pypdf = pytest.importorskip("pypdf")
FC = MATERIALS["TH-fc240"]["fck"] * KSC_PER_MPA        # 240 ksc
FY, FYT = 4000.0, 2400.0                               # SD40, SR24
KM = K * 100
RB9, DB10, DB12, DB16, DB20, DB25 = (math.pi / 4 * d ** 2 for d in (0.9, 1.0, 1.2, 1.6, 2.0, 2.5))
W_D, W_L, SPANS, H = 14.0, 6.0, (6.0, 5.0), 3.5


def frame(level="auto", system=None, category="D", P=600.0, E=25.0, col=0.4, floors=2, **more):
    """Four columns 400 x 400, beams 250 x 500 on every floor, line loads on the beams, a point load on every column, no self weight."""
    X, Y = SPANS
    P0 = [(0, 0), (X, 0), (X, Y), (0, Y)]
    N = lambda k, f: f"N{k}{f}"                                                                                    # noqa: E731
    beams = [(f"B{k}{f}", N(k, f), N((k + 1) % 4, f)) for f in range(1, floors + 1) for k in range(4)]
    m = {"name": "Frame", "settings": {"standard": "TH"},
         "materials": {},
         "sections": {"COL": {"name": "COL", "shape": "rect", "material": "TH-fc240", "b": col, "h": col}, "BM": {"name": "BM", "shape": "rect", "material": "TH-fc240", "b": 0.25, "h": 0.5}},
         "nodes": [{"id": N(k, f), "x": x, "y": y, "z": f * H} for k, (x, y) in enumerate(P0) for f in range(floors + 1)], "slabs": [],
         "elements": [{"id": f"C{k}{f}", "type": "column", "i": N(k, f - 1), "j": N(k, f), "section": "COL"} for f in range(1, floors + 1) for k in range(4)]
         + [{"id": i, "type": "beam", "i": a, "j": b, "section": "BM"} for i, a, b in beams],
         "supports": [{"node": N(k, 0), "dofs": [1] * 6} for k in range(4)],
         "load_cases": [{"id": "DL", "name": "Dead", "type": "dead", "self_weight": False}, {"id": "LL", "name": "Live", "type": "live"},
                        {"id": "EX", "name": "EX", "type": "seismic"}, {"id": "EY", "name": "EY", "type": "seismic"}],
         "combinations": [{"id": "U1", "name": "1.4D + 1.7L", "factors": {"DL": 1.4, "LL": 1.7}}]
         + [{"id": f"{e}{i}", "name": f"{e}{i}", "factors": {"DL": d, "LL": q, e: s}} for e in ("EX", "EY") for i, (d, q, s) in enumerate(((1.05, 1.275, 1.0), (1.05, 1.275, -1.0), (0.9, 0.0, 1.0), (0.9, 0.0, -1.0)))],
         "loads": [{"case": c, "kind": "dist", "element": i, "direction": [0, 0, -1], "points": [[0, w], [X if i[1] in "02" else Y, w]]}
                   for c, w in (("DL", W_D), ("LL", W_L)) for i, a, b in beams]
         + [{"case": "DL", "kind": "nodal", "node": N(k, floors), "values": [0, 0, -P, 0, 0, 0]} for k in range(4)]
         + [{"case": c, "kind": "nodal", "node": N(k, f), "values": [E * f / 2 if c == "EX" else 0, E * f / 2 if c == "EY" else 0, 0, 0, 0, 0]} for c in ("EX", "EY") for k in range(4) for f in range(1, floors + 1)],
         "ductile": {"frame": level}, **more}
    if system:
        m["seismic"] = {"params": {"system": system}, "category": category}
    return m


def bending(bars, b, h, fc, fy, P=0.0):
    """Nominal moment (kgf cm) about mid-depth for the axial force P: bars [(depth from the compressed face cm, area)], by bisection on c."""
    b1 = 0.85 if fc <= 280 else max(0.85 - 0.05 * (fc - 280) / 70, 0.65)

    def at(c):
        a = min(b1 * c, h)
        N, M = 0.85 * fc * a * b, 0.85 * fc * a * b * (h - a) / 2
        for d, A in bars:
            f = max(-fy, min(fy, 2.04e6 * 0.003 * (c - d) / c)) - (0.85 * fc if d < a else 0)
            N, M = N + f * A, M + f * A * (h / 2 - d)
        return N, M
    lo, hi = 1e-3, 50 * h
    for _ in range(200):
        c = (lo + hi) / 2
        lo, hi = (c, hi) if at(c)[0] < P else (lo, c)
    return at(hi)[1]


def rows(t, h):
    """Bars of a beam as [(depth from the top cm, area)]."""
    return [(h / 2 - z * 100, math.pi / 4 * (db * 100) ** 2) for _, z, db in t["rebar"]["sketch"]]


def check(t, cid, **kw):
    return next(c for c in (t.get("ductile") or t)["checks"] if c["id"] == cid and all(w in c["name"] for w in kw.values()))


@pytest.fixture(scope="module", params=["intermediate", "special"])
def made(request):
    m = frame(request.param)
    return request.param, m, analyze(m), ductile_design(m)


# ------------------------------------------------------------------------------------------------------------------- level
def test_the_level_follows_the_seismic_system_and_the_choice():
    for system, want in (("rc_omrf", "ordinary"), ("rc_imrf", "intermediate"), ("rc_smrf", "special"), ("rc_wall_special", "gravity"), ("steel_smf", "none")):
        assert levels(frame(system=system))["frame"] == want, system
    assert levels(frame(system="dual_sp_sw"))["wall"] == "special" and levels(frame(system="rc_wall"))["wall"] == "ordinary"
    assert levels(frame(system="rc_smrf", category="A"))["frame"] == "none"
    assert levels(frame())["frame"] == "unknown"                                    # a seismic case of unknown origin is not guessed
    m = frame()
    m["load_cases"] = m["load_cases"][:2]
    assert levels(m)["frame"] == "none"
    q = levels(frame("special", system="rc_omrf"))
    assert q["frame"] == "special" and q["frame_by"] == "choice"
    with pytest.raises(ValueError, match="unknown ductility level"):
        levels(frame("very"))


def test_an_unknown_level_and_a_frame_outside_the_system_are_listed_not_passed():
    for m, word in ((frame(), "not known"), (frame(system="rc_wall_special"), "2.11.5")):
        out = ductile_design(m)
        assert not out["beams"] and not out["joints"] and any(word in n["reason"] for n in out["not_covered"]), out["not_covered"]


# --------------------------------------------------------------------------------------------------------------- strengths
def test_strength_of_a_beam_with_bottom_bars_only():
    d, As = 45.0, 3 * DB20
    rb = {"sketch": [[y, 0.25 - d / 100, 0.02] for y in (-0.08, 0, 0.08)]}
    a = As * FY / (0.85 * 240 * 30)
    assert beam_mn(30, 50, rb, 240, FY)[0] == pytest.approx(As * FY * (d - a / 2), rel=2e-3)


def test_curve_of_a_column_at_pure_bending_balance_and_above():
    x = (6.0, 20.0, 34.0)
    A = (3 * DB20, 2 * DB20, 3 * DB20)
    q = Curve(40, 40, [20 - v for v in x], A, 240, FY)
    cb = 0.003 / (0.003 + FY / 2.04e6) * 34
    a = 0.85 * cb
    f2 = 2.04e6 * 0.003 * (cb - 20) / cb
    Pb = 0.85 * 240 * 40 * a + A[0] * (FY - 0.85 * 240) + A[1] * f2 - A[2] * FY
    Mb = 0.85 * 240 * 40 * a * (20 - a / 2) + (A[0] * (FY - 0.85 * 240) + A[2] * FY) * 14
    assert float(q.mn(Pb)) == pytest.approx(Mb, rel=5e-3)
    for P in (0.0, 40e3, 120e3, 250e3):
        assert float(q.mn(P)) == pytest.approx(bending(list(zip(x, A)), 40, 40, 240, FY, P), rel=5e-3)


def test_hook_lengths():
    assert hook_length("DB20", 240, FY, "special")[0] == pytest.approx(FY * 2.0 / (17 * math.sqrt(240)))            # 5.2-17: 304 mm
    assert hook_length("DB12", 400, 3000, "special")[0] == 15.0                                                      # at least 150 mm
    assert hook_length("DB20", 240, FY, "intermediate")[0] == pytest.approx(0.7 * 318 / (4200 * 0.0703) ** 0 * 2.0 / math.sqrt(240) * FY / 4218, rel=0.02)


# ------------------------------------------------------------------------------------------------------------------- frame
def test_shear_of_the_beams_from_the_strengths_at_their_ends(made):
    lv, m, res, out = made
    k = 1.25 if lv == "special" else 1.0
    strength = {t["name"]: t for t in out["types"]["beams"]}
    for t in out["beams"]:
        c = check(t, "shear_end")
        ln = c["detail"]["clear span (m)"]
        assert ln in (pytest.approx(5.6), pytest.approx(4.6))
        up = rows(t, 50)
        sag, hog = bending(up, 25, 50, FC, FY * k) / KM, bending([(50 - d, A) for d, A in up], 25, 50, FC, FY * k) / KM
        wu = 1.05 * W_D + 1.275 * W_L
        strong = (sag + hog) / ln + wu * ln / 2
        assert c["detail"]["sway part (kN)"] == pytest.approx((sag + hog) / ln, rel=1e-2)
        if lv == "special":
            assert c["demand"] == pytest.approx(strong, rel=1e-2)
        else:                                                                       # or the seismic force doubled, whichever is less
            twice = max(abs(sum(f * (2 if cs[0] == "E" else 1) * x for cs, f in q["factors"].items() for x in [_end_shear(res, i, cs)[e]]))
                        for q in m["combinations"][1:] for i in t["members"] for e in (0, 1))
            assert c["demand"] == pytest.approx(min(strong, twice), rel=2e-2)
        d = t["rebar"]["d"] * 100
        h = t["rebar"]["hoop"]
        Av, fyt = {"RB9": (RB9, FYT), "DB10": (DB10, FY), "DB12": (DB12, FY)}[h["bar"]]
        zero = lv == "special" and (sag + hog) / ln >= strong / 2
        Vc = 0.0 if zero else 0.53 * math.sqrt(FC) * 25 * d
        torsion = next((q["detail"]["At/s req (cm2/cm)"] for q in strength[t["name"]]["checks"] if q["id"] == "torsion"), 0.0)
        cap = 0.85 * (Vc + h["legs"] * (Av / (h["s"] * 100) - torsion) * fyt * d) / K
        assert c["capacity"] == pytest.approx(cap, rel=1e-2) and c["ratio"] <= 1


def _end_shear(res, i, case):
    """Shear of a beam at the two column faces (kN); the diagram is linear under a line load."""
    q = res["cases"][case]["elements"][i]
    L, V = q["x"][-1], q["Vz"]
    return [V[0] + (V[-1] - V[0]) * x / L for x in (0.2, L - 0.2)]


def test_hoops_of_the_beams_keep_the_limits(made):
    lv, _, _, out = made
    for t in out["beams"]:
        r, h = t["rebar"], t["rebar"]["hoop"]
        db = min(float(r[f].split(" ")[0].split("DB")[1]) for f in ("top", "bottom")) / 10
        dh = {"RB9": 0.9, "DB10": 1.0, "DB12": 1.2}[h["bar"]]
        d = r["d"] * 100
        assert h["s"] * 100 <= min(d / 4, 8 * db, 24 * dh, 30) + 1e-9 and h["s_mid"] * 100 <= d / 2 + 1e-9                   # 5.2.7.3.2, 5.2.8.3.2
        assert h["zone"] == pytest.approx(1.0) and h["first"] <= 0.05                                                         # 2h
        sag, hog = t["ductile"]["Mn"]
        assert sag >= hog * (1 / 2 if lv == "special" else 1 / 3) - 0.1                                                       # 5.2.7.3.1, 5.2.8.2.2
        if lv == "special":
            assert h["lap_s"] <= min(d / 4, 10) / 100 + 1e-9
            for f in ("top", "bottom"):
                assert 14 / FY - 1e-9 <= r[f"{f}_As_cm2"] / (25 * d) <= 0.025 or check(t, "rho_min", f=f)["ratio"] <= 1


def test_hoops_of_the_columns(made):
    lv, m, res, out = made
    seen = 0
    for t in out["columns"]:
        r, h = t["rebar"], t["rebar"]["hoop"]
        n, name = r["bars"].split("-")
        db = float(name[2:]) / 10
        dh, Ab, fyt = {"RB9": (0.9, RB9, FYT), "DB10": (1.0, DB10, FY), "DB12": (1.2, DB12, FY)}[h["bar"]]
        s = h["s"] * 100
        assert h["zone"] == pytest.approx(max(3.0 / 6, 0.4, 0.5))                                                             # clear height 3.0 m
        if lv == "special":
            hc = 40 - 8 - dh
            gaps = [sorted([-hc / 2, *(100 * v for v in c), hc / 2]) for c in h["cross"]]
            hx = max(b - a for g in gaps for a, b in zip(g, g[1:]))
            assert s <= min(10, 6 * db, min(max(10 + (35 - hx) / 3, 10), 15)) + 1e-9 and hx <= 35                              # 5.2.9.4.2, 5.2-16
            ash = max(0.3 * (1600 / 32 ** 2 - 1), 0.09) * s * hc * FC / fyt                                                   # 5.2-14, 5.2-15
            for legs, side in zip(h["legs"], "zy"):
                c = check(t, f"ash_{side}")
                assert c["demand"] == pytest.approx(ash, rel=1e-3) and c["capacity"] == pytest.approx(legs * Ab, rel=1e-3) and legs * Ab >= ash - 1e-9
            assert h["s_mid"] * 100 <= min(6 * db, 15) + 1e-9
        else:
            assert s <= min(8 * db, 24 * dh, 20, 30) + 1e-9
            assert min(h["legs"]) * Ab >= 3.5 * 40 * s / fyt - 1e-9                                                          # joint, 5.2-6
        # shear: twice the largest strength for the axial forces of the seismic combinations, over the clear height
        lays = [[(20 - p[i] * 100, math.pi / 4 * (p[2] * 100) ** 2) for p in r["sketch"]] for i in (0, 1)]                    # sway along both sides
        Ps = [-sum(f * res["cases"][c]["elements"][i]["N"][0] for c, f in q["factors"].items()) * K for q in m["combinations"][1:] for i in t["members"]]
        k = 1.25 if lv == "special" else 1.0
        M = max(bending(lay, 40, 40, FC, FY * k, min(Ps) + (max(Ps) - min(Ps)) * j / 20) for lay in lays for j in range(21))
        c = check(t, "shear_end")
        assert max(q["detail"]["2 M / Hc (kN)"] for q in t["ductile"]["checks"] if q["id"] == "shear_end") == pytest.approx(2 * M / 300 / K, rel=1e-2)
        if lv == "special":
            assert c["demand"] == pytest.approx(c["detail"]["2 M / Hc (kN)"])
        else:
            assert c["demand"] <= c["detail"]["2 M / Hc (kN)"] + 1e-6
        seen += 1
    assert seen


def test_shear_in_the_joints(made):
    lv, _, _, out = made
    fs = FY * (1.25 if lv == "special" else 1.0)
    bt = {t["name"]: t for t in out["beams"]}
    assert sum(j["n"] for j in out["joints"]) == 8
    for j in out["joints"]:
        Aj = 40 * min(25 + 40, 25 + 2 * 7.5, 40)                                                                              # 5.2.7.5.2: the whole column
        assert j["k"] == 3.2                                                                                                  # corner joints
        for side in "hb":
            c = check(j, "shear", w=f"along the {side} side")
            t = bt[next(n for k, n in j["beams"].items() if k[0] == side)]
            up = rows(t, 50)
            web = sum(A for d, A in up if 15 < d < 35)
            want = 0.0
            for top, lay in (("top", [(50 - d, A) for d, A in up]), ("bottom", up)):                                          # the only beam hogs or sags
                V = t["rebar"][f"{top}_As_cm2"] * fs + web * fs - (bending(lay, 25, 50, FC, fs) / 350 if j["above"] else 0.0)
                want = max(want, V)
            assert c["demand"] == pytest.approx(want / K, rel=1e-2)
            assert c["capacity"] == pytest.approx(0.85 * 3.2 * math.sqrt(FC) * Aj / K, rel=1e-6)


def test_columns_are_stronger_than_the_beams(made):
    lv, m, res, out = made
    strong = [c for j in out["joints"] for c in j["checks"] if c["id"] == "strong"]
    if lv != "special":
        assert not strong
        return
    assert strong and all(c["ratio"] <= 1 for c in strong)
    bt = {t["name"]: t for t in out["beams"]}
    for j in out["joints"]:
        for side in "hb":
            c = check(j, "strong", w=f"along the {side} side")
            up = rows(bt[next(n for k, n in j["beams"].items() if k[0] == side)], 50)
            hog = max(bending([(50 - d, A) for d, A in up], 25, 50, FC, FY), bending(up, 25, 50, FC, FY))
            assert c["demand"] == pytest.approx(1.2 * hog / KM, rel=1e-2)                                                     # no slab here


def test_a_joint_that_is_too_small_fails_and_says_what_would_do():
    m = frame("special", col=0.35, P=300.0, E=30.0)
    out = ductile_design(m)
    bad = [c for j in out["joints"] for c in j["checks"] if c["id"] == "shear" and c["ratio"] > 1]
    assert bad and out["summary"]["fail"]
    for c in bad:
        side = c["advice"]["side"] / 10
        assert side ** 2 >= c["detail"]["Aj (cm²)"] * c["ratio"] - 1e-6 and (side - 5) ** 2 < c["detail"]["Aj (cm²)"] * c["ratio"]
        assert c["advice"]["fc"] == pytest.approx(FC * c["ratio"] ** 2, rel=1e-6)
    assert [t for t in out["columns"] if t["rebar"]["hoop"]["full"]]                                                          # 5.2.9.2.3


def test_bars_that_cannot_be_anchored_in_a_small_column_are_not_used():
    """Hooks of 5.2-17 in a 300 mm column: 300 - 40 - tie - bar leaves about 230 mm, so nothing thicker than DB16 fits for SD40 and fc' 245."""
    out = ductile_design(frame("special", col=0.3, P=150.0, E=10.0))
    for t in out["beams"]:
        for f in ("top", "bottom"):
            c = check(t, "hook", f=f)
            db = float(c["detail"]["bar"][2:]) / 10
            assert c["demand"] == pytest.approx(10 * max(FY * db / (17 * math.sqrt(FC)), 8 * db, 15), rel=1e-6)
            assert c["capacity"] < 240 and (c["ratio"] <= 1 or out["summary"]["fail"])


def test_an_ordinary_frame_gets_continuous_bars_and_no_special_hoops():
    out = ductile_design(frame("ordinary"))
    assert out["beams"] and not out["joints"]
    for t in out["beams"]:
        assert {c["id"] for c in t["ductile"]["checks"]} <= {"bars2", "hook"} and not t["rebar"].get("hoop")
    assert all(check(t, "short")["capacity"] == pytest.approx(3.0 / 0.4) for t in out["columns"])


# -------------------------------------------------------------------------------------------------------------------- walls
def _wall(F, L=3.0, H=3.0, t=0.25):
    m, _ = wall_model([], [_wall_y(0, 0, L, 0, H)], [((L, 0.0, H), F)])
    m["walls"][0]["thickness"] = t
    m["load_cases"] = [{"id": "DL", "type": "dead", "name": "DL", "self_weight": True}, {"id": "LL", "type": "seismic", "name": "EQ"}]
    m["combinations"] = [{"id": "E1", "name": "a", "factors": {"DL": 1.05, "LL": 1}}, {"id": "E2", "name": "b", "factors": {"DL": 0.9, "LL": -1}}]
    m["ductile"] = {"wall": "special", "frame": "none"}
    return m


@pytest.mark.parametrize("F, need", [((700.0, 0.0, -2500.0), True), ((300.0, 0.0, -300.0), False)])
def test_a_special_wall(F, need):
    V, N, L, H, t = F[0], -F[2], 3.0, 3.0, 0.25
    g = ductile_design(_wall(F))["walls"][0]
    r = g["rebar"]
    Acv = 25 * 300
    c = check(g, "shear")
    rho = r["h"]["As"] / (100 * 25)
    assert rho == pytest.approx(r["layers"] * BARS[r["h"]["bar"]][1] / (r["h"]["s"] * 25))
    ac = 0.795                                                                                                                 # hw / lw = 1.0
    used = g["special"]["As_other"] / 2500                                                                                     # bars taken by the pull along the wall
    Vn = min(Acv * (ac * math.sqrt(g["fc"]) + (rho - used) * FY), 2.12 * Acv * math.sqrt(g["fc"]))
    assert c["demand"] == pytest.approx(V, rel=1e-3) and c["capacity"] == pytest.approx(0.6 * Vn / K, rel=1e-6)
    assert min(rho, r["v"]["As"] / 2500) >= 0.0025 - 1e-9 and r["layers"] == 2 and max(r["v"]["s"], r["h"]["s"]) <= 45
    # stress at the far end of the base: N at the end of the wall, V at the top, self weight
    W = 1.05 * 23.5 * t * L * H
    s = (N + W) / (t * L) + 6 * (V * H + N * L / 2) / (t * L ** 2)
    b = g["boundary"]
    assert b["stress"] == pytest.approx(s / 24e3, rel=0.03) and b["need"] is need and (b["stress"] > 0.2) is need
    if need:
        z = b["zones"][0]
        assert {q["end"] for q in b["zones"]} == {0, 1} and z["len"] >= max(b["c"] - 0.1 * L, b["c"] / 2) - 1e-9 and z["len"] >= 0.3
        hc, tc = z["len"] * 100, 25.0
        q = check(g, "hoop_s")
        assert q["capacity"] <= min(tc / 4, 6 * BARS[z["bar"]][0], 15) + 1e-9 and q["ratio"] <= 1 and hc >= 30
        assert all(x["ratio"] <= 1 for x in g["ductile"]["checks"] if x["id"] == "ash")
    else:
        assert not [q for q in g["ductile"]["checks"] if q["id"] == "ash"]


# ------------------------------------------------------------------------------------------------------------------ outputs
@pytest.fixture(scope="module")
def special():
    m = frame("special")
    return m, design_all(m)


def test_the_quantities_count_the_closer_hoops(special):
    m, ds = special
    t = ds["eqd"]["columns"][0]
    h = t["rebar"]["hoop"]
    s, s2 = h["s"], h["s_mid"]
    lap = h["lap"]
    zone = lambda a: math.ceil(a / s - 1e-6)                                                                        # noqa: E731
    first = h["first"]
    if s2 > s + 1e-9:
        n = 2 * zone(h["zone"] - first) + math.ceil(lap / h["lap_s"] - 1e-6) + 2 * math.ceil(((3.0 - lap) / 2 - h["zone"]) / s2 - 1e-6) + 1
    else:
        n = zone(3.0 - 2 * first) + 1
    n += math.ceil(0.5 / s - 1e-6) - 1                                                                              # through the joint
    bars = [r for r in takeoff(m, None, ds)["bars"] if r["cat"] == "column"]
    assert [(r["bar"], r["pieces"], r["n"]) for r in bars if r["pos_en"] == "ties"] == [(h["bar"], 8, n)]
    assert sum(r["n"] for r in bars if r["pos_en"] == "crossties") == n * (sum(h["legs"]) - 4)


def test_drawings_reports_and_check_all_show_the_same_hoops(special):
    m, ds = special
    eq = ds["eqd"]
    pdf = lambda b: " ".join(" ".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(b)).pages).split())      # noqa: E731
    h = eq["columns"][0]["rebar"]["hoop"]
    txt = pdf(build_drawings(m, lang="en"))
    assert "SEISMIC DETAILS" in txt and f"{h['bar']} @ {h['s']:.3f}".rstrip("0") in txt and "J1" in txt and "5.2.11.7" in txt
    rep = pdf(build_report(m, lang="en"))
    assert "eismic" in rep and "5.2-11" in rep and "5.2.12" in rep and "Clauses" in rep
    th = build_calcsheet(m, {})
    assert "รายละเอียดเหล็กเสริมต้านแผ่นดินไหว" in th and "ข้อของ มยผ. 1301/1302-61 ที่ยังไม่ได้ตรวจ" in th
    out = check_all(m)
    rows_ = {r["label"]: r for r in out["rows"] if r["action"] == "ductile"}
    assert rows_["Beam-column joints"]["n"] == 8 or rows_["Beam-column joints"]["n"] == len(eq["joints"])
    assert rows_["Seismic hoops of beams"]["status"] == "ok" and rows_["Seismic hoops of columns"]["status"] == "ok"


def test_the_column_schedule_of_a_tall_building_stays_on_its_sheets(monkeypatch):
    """Seven storeys: the schedule is split by storeys, nothing reaches into the title block."""
    placed = []
    old = drawings.frame
    monkeypatch.setattr(drawings, "frame", lambda c, s, *a: (placed.append(s), old(c, s, *a))[1])
    m = frame("intermediate", floors=7, P=100.0, E=4.0)
    txt = " ".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(build_drawings(m, lang="en"))).pages)
    assert "COLUMN SCHEDULE" in txt and "(CONT.)" in txt and all(f"{H * k:+.2f}" in txt for k in range(8))
    x0, y0, x1, y1 = AREA
    for s in placed:
        for r, x, y in s.placed:
            w, h = r.size()
            assert x >= x0 - 1 and y >= y0 - 1 and x + w <= x1 + 1 and y + h <= y1 + 1, (s.no, s.title_en)


def test_a_model_without_seismic_loads_is_drawn_as_before():
    m = frame()
    m["load_cases"], m["combinations"] = m["load_cases"][:2], m["combinations"][:1]
    m["loads"] = [q for q in m["loads"] if q["case"][0] != "E"]
    ds = design_all(m)
    assert not (ds["eqd"] or {}).get("beams")
    txt = " ".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(build_drawings(m, lang="en"))).pages)
    assert "SEISMIC DETAILS" not in txt and "HOOPS" not in txt
    assert not [r for r in check_all(m)["rows"] if r["action"] == "ductile"]


def test_api_and_its_errors():
    c = TestClient(app)
    m = frame()
    r = c.post("/api/design/ductile", json={"model": m, "options": {"frame": "intermediate"}, "rc_options": {}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["summary"]["n"] and out["joints"][0]["figures"]["plan"].startswith("<svg") and "hoops" in out["beams"][0]["figures"] and "types" not in out
    assert {q["clause"] for q in out["clauses"]} >= {"5.2.11.7", "5.2.12"} and len(out["notes"]) == len(out["notes_th"])
    r = c.post("/api/design/ductile", json={"model": m, "options": {"frame": "super"}, "rc_options": {}})
    assert r.status_code == 400 and "unknown ductility level" in r.text
