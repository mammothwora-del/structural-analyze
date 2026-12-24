"""Second full recheck, part 2: members, footings, slabs, loads, diagrams and printed sheets. Every expected value is worked
out here by hand or from the code equation, not with the program's own functions."""
import math
import re

import numpy as np
import pytest

from structural.analysis import analyze
from structural.boq import quantities
from structural.calcsheet import build_calcsheet, ratio
from structural.check_all import check_all
from structural.column_loads import column_loads
from structural.connections import _dg1_axis, _plate_state, k3_t_axial
from structural.drawing_views import Ctx
from structural.drawings import open_points
from structural.dxf_import import import_dxf
from structural.footing_design import design_foundations
from structural.foundations import pile_checks, service_combinations
from structural.generator import default_combinations, generate
from structural.rc_design import DEFAULTS as RC_DEFAULTS
from structural.rc_design import Interaction, design_column, end_moments, rc_design
from structural.retaining_wall import wall_design
from structural.serviceability import deflection_checks
from structural.slab_design import slab_design
from structural.slabs import distribute, expand_area_loads
from structural.stability import pdelta
from structural.steel_design import Forces, Params, check_member, free_nodes, steel_design
from structural.steel_sizing import suggest_sections
from structural.wall_design import wall_design as rc_wall_design
from structural.wind import generate_wind

KGF = 101.971621
SS400 = {"kind": "steel", "fy": 245.0, "E": 200000.0, "nu": 0.3}
S275 = {"kind": "steel", "fy": 275.0, "E": 210000.0, "nu": 0.3}
S355 = {"kind": "steel", "fy": 355.0, "E": 210000.0, "nu": 0.3}
STIFF = {"M": {"kind": "steel", "E": 200000.0, "nu": 0.3, "density": 0.0}}
GEN = {"s": {"shape": "general", "A": 1e-2, "Iy": 1e-4, "Iz": 1e-4, "J": 1e-4, "b": 0.2, "h": 0.3, "material": "M"}}
EI = 2e4


def forces(L=4.0, n=11, **kw):
    x = np.linspace(0, L, n)
    f = {k: np.zeros(n) for k in ("N", "Vy", "Vz", "T", "My", "Mz")}
    for k, v in kw.items():
        f[k] = v(x / L) if callable(v) else np.full(n, float(v))
    return Forces(x, **f)


def by_id(r):
    return {c["id"]: c for c in r["checks"]}


def model(nodes, elements, supports, loads, sections=GEN, materials=STIFF, cases=(("LL", "live"),), combos=(), **kw):
    return {"name": "t", "settings": {"standard": "TH"}, "materials": dict(materials), "sections": dict(sections),
            "nodes": [{"id": n, "x": x, "y": y, "z": z} for n, (x, y, z) in nodes.items()],
            "elements": [{"id": e, "type": t, "role": t if t == "column" else "main", "i": i, "j": j, "section": s}
                         for e, (t, i, j, s) in elements.items()],
            "supports": supports, "load_cases": [{"id": c, "name": c, "type": t} for c, t in cases], "loads": loads,
            "combinations": [{"id": c, "name": n, "factors": f} for c, n, f in combos], "slabs": [], **kw}


# ------------------------------------------------------------------ steel members
def test_cb_is_one_without_the_diagram_between_lateral_supports():
    """F1: Cb = 1 for a cantilever with a free end, and when Lb is not the length of the member whose diagram is known."""
    sec = {"shape": "I", "h": 0.4, "bf": 0.2, "tw": 0.008, "tf": 0.013, "material": "SS400"}
    f = [("U", forces(My=lambda r: 40 * (1 - r)))]
    cb = lambda **kw: by_id(check_member(sec, SS400, Params(L=4.0, **kw), f, "AISC360"))["flexure_y"]["detail"]["Cb"]  # noqa: E731
    assert cb() == pytest.approx(12.5 / (2.5 + 3 * 0.75 + 4 * 0.5 + 3 * 0.25))
    assert cb(free_end=True) == 1.0 and cb(Lb=8.0) == 1.0 and cb(Cb=1.3) == 1.3
    m = model({"a": (0, 0, 0), "b": (3, 0, 0), "c": (6, 0, 0)}, {"B1": ("beam", "a", "b", "s"), "B2": ("beam", "b", "c", "s")},
              [{"node": "a", "type": "fixed"}], [])
    assert free_nodes(m) == {"c"}


def test_ec3_lateral_torsional_buckling_of_a_flat_bar():
    """Bar 10 x 200, L = 3 m, uniform moment 5 kNm. Mcr = pi/L sqrt(E Iz G It), buckling curve d."""
    b, h, L, E, G = 0.010, 0.200, 3.0, 210e6, 210e6 / 2.6
    It = h * b ** 3 / 3 * (1 - 0.63 * b / h)
    Mcr = math.pi / L * math.sqrt(E * h * b ** 3 / 12 * G * It)
    lam = math.sqrt(b * h ** 2 / 4 * 275e3 / Mcr)
    phi = 0.5 * (1 + 0.76 * (lam - 0.2) + lam ** 2)
    MbRd = b * h ** 2 / 4 * 275e3 / (phi + math.sqrt(phi ** 2 - lam ** 2))
    c = by_id(check_member({"shape": "rect", "b": b, "h": h, "material": "S275"}, S275, Params(L=L), [("U", forces(L, My=5.0))], "EC3"))["ltb"]
    assert c["capacity"] == pytest.approx(MbRd, rel=0.01) and c["ratio"] > 1.4


def test_ec3_torsion_of_a_hollow_section():
    f = [("U", forces(T=60.0))]
    c = by_id(check_member({"shape": "box", "b": 0.2, "h": 0.2, "t": 0.008, "material": "S355"}, S355, Params(L=4.0), f, "EC3"))["torsion"]
    assert c["capacity"] == pytest.approx(2 * 0.192 ** 2 * 0.008 * 355e3 / math.sqrt(3), rel=0.01)


def test_torsion_interaction_names_its_equation():
    """Hollow section with Tr > 0.2 Tc: H3-6 governs and is printed as such."""
    sec = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006, "material": "SS400"}
    c = by_id(check_member(sec, SS400, Params(L=3.0), [("U", forces(3.0, T=15.0, My=10.0))], "AISC360"))["interaction"]
    d = c["detail"]
    assert c["clause"] == "H3-6"
    assert c["ratio"] == pytest.approx(d["Pr/Pc"] + d["Mry/Mcy"] + d["Mrz/Mcz"] + d["Vr/Vc + Tr/Tc"] ** 2)


def test_sizes_are_kept_when_no_candidate_can_be_checked():
    """EN 1993-1-1 checks of channels are not implemented: the section stays instead of the largest one of the table."""
    ch = {"CH": {"shape": "channel", "h": 0.15, "b": 0.075, "tw": 0.0065, "tf": 0.010, "material": "SS400"}}
    m = model({"a": (0, 0, 0), "b": (4, 0, 0)}, {"P1": ("beam", "a", "b", "CH")},
              [{"node": "a", "dofs": [1, 1, 1, 1, 0, 0]}, {"node": "b", "dofs": [0, 1, 1, 0, 0, 0]}],
              [{"case": "LL", "kind": "dist", "element": "P1", "direction": [0, 0, -1], "points": [[0, 1.0], [4, 1.0]]}],
              sections=ch, materials={}, combos=(("U", "1.5Q", {"LL": 1.5}),))
    r = suggest_sections(m, code="EC3")
    assert r["sections"]["CH"]["h"] == 0.15 and any("left as it is in: CH" in n for n in r["notes"])


# ------------------------------------------------------------------ connections
def test_uplift_with_a_large_moment_presses_one_edge():
    """Net uplift 5 kN with 20 kNm: M > |P| f, so one edge bears. Equilibrium of the block and one row of rods."""
    P, M, N, B, f, fp = -5e3, 20e6, 300.0, 300.0, 110.0, 25.97
    s = _dg1_axis(P, M, N, B, 78.75, f, 38.0, fp, 245.0)
    C = fp * B * s["Y"]
    assert s["T_row"] == pytest.approx(C - P)                                       # vertical: T = C + uplift
    assert s["T_row"] * f + C * (N / 2 - s["Y"] / 2) == pytest.approx(M)            # moment about the plate centre
    assert s["tp_c"] == pytest.approx(2.11 * math.sqrt(fp * s["Y"] * (78.75 - s["Y"] / 2) / 245.0))
    below = _dg1_axis(P, 0.99 * -P * f, N, B, 78.75, f, 38.0, fp, 245.0)
    assert below["case"] == "uplift" and below["fp"] == 0


def test_uplift_with_two_moments_is_in_equilibrium():
    """Moments about the compression edge, the other row being centred: T (B + g) / 2 + T' B / 2 = M + U B / 2 + C (distance of
    the bearing from the edge)."""
    U, Mx, My, B, g = 20e3, 15e6, 18e6, 400.0, 300.0
    s = _plate_state(-U, Mx, My, B, B, g, g, 2, 2, 100.0, 50.0, 50.0, 20.0, 245.0)
    TY, TX = s["T_rowY"], s["T_rowX"]
    for T, T2, M in ((TY, TX, My), (TX, TY, Mx)):
        least = M + U * B / 2
        assert least <= T * (B + g) / 2 + T2 * B / 2 <= 1.35 * least
    assert s["bear"] <= 1.0


def test_cross_connection_uses_sidewall_buckling():
    """Branches 150 x 150 pushing on both faces of a 150 x 150 x 4.5 member: J10.5 on the two side walls."""
    kw = dict(Fy=245.0, Fu=400.0, Fyb=245.0, E=200000.0, U=0.0, k=6.75)
    cap = {}
    for x in (0.0, 0.5, 1.0):
        checks, flags = k3_t_axial(-100e3, (150.0, 150.0, 4.5), (150.0, 150.0, 4.5), cross=x, **kw)
        assert not flags
        cap[x] = next(c[3] for c in checks if "crippling" in c[0])
    buck = 0.90 * 48 * 4.5 ** 3 / (150 - 13.5) * math.sqrt(200000.0 * 245.0)
    assert cap[1.0] == pytest.approx(buck) and cap[0.0] > 1.5 * buck
    assert cap[0.5] == pytest.approx((cap[0.0] + buck) / 2)


# ------------------------------------------------------------------ foundations
def one_column(sec, F, B=1.5, L=1.5, t=0.5, H=3.0, conn=None, cases=(("D", "dead"),), loads=None, combos=(("TH1", "1.4D", {"D": 1.4}),), qa=1000.0):
    m = model({"P": (0, 0, 0), "Q": (0, 0, H)}, {"K": ("column", "P", "Q", "C")},
              [{"node": "P", "dofs": [1] * 6, "footing": {"B": B, "L": L, "t": t, "label": "F"}}],
              loads or [{"case": "D", "kind": "nodal", "node": "Q", "values": F}], sections={"C": sec}, materials={}, cases=cases,
              combos=combos)
    m["settings"]["allowable_bearing"] = qa
    if conn:
        m["connections"] = conn
    return m


SHS = {"shape": "box", "b": 0.15, "h": 0.15, "t": 0.006, "material": "SS400"}


def test_pile_moments_include_the_height_of_the_pedestal():
    """5 kN at the top of a 0.6 m pedestal on a 0.5 m cap: moment at the pile heads 5 (3.5 + 0.6 + 0.5); the piles carry the
    pedestal too."""
    m = one_column(SHS, [5.0, 0, -100.0, 0, 0, 0], H=3.5,
                   conn={"base_plate": {"pedestal": {"bx": 0.4, "by": 0.4, "h": 0.6}}, "piles": {"safe_load": 200, "n": 4, "spacing": 0.75}})
    row = pile_checks(m, analyze(m))["footings"][0]["rows"][0]
    assert abs(row["My"]) == pytest.approx(5.0 * (3.5 + 0.6 + 0.5))
    assert sum(row["loads"]) == pytest.approx(100 + 24 * (1.5 * 1.5 * 0.5 + 0.4 * 0.4 * 0.6))


def test_seismic_service_combinations_are_added():
    m = one_column(SHS, None, loads=[], cases=(("D", "dead"), ("L", "live"), ("EX", "seismic")))
    got = {c: f for c, f, _ in service_combinations(m)[0]}
    assert got["D+0.7EX"] == {"D": 1.0, "EX": 0.7} and got["0.6D+0.7EX"] == {"D": 0.6, "EX": 0.7}
    assert got["D+0.75(L+0.7EX)"] == {"D": 1.0, "L": 0.75, "EX": pytest.approx(0.525)}


def test_one_pile_cannot_take_a_moment():
    kw = dict(conn={"piles": {"safe_load": 200, "n": 1}})
    bent = pile_checks(m := one_column(SHS, [5.0, 0, -100.0, 0, 0, 0], **kw), analyze(m))["footings"][0]
    assert bent["status"] == "not_checked"
    axial = pile_checks(m := one_column(SHS, [0, 0, -100.0, 0, 0, 0], **kw), analyze(m))["footings"][0]
    assert axial["status"] == "ok"


def test_punching_under_a_steel_column_starts_halfway_to_the_plate_edge():
    """SHS 150 on a 300 mm plate, footing 1.0 x 1.0 x 0.25 m, Pu = 525 kN: perimeter from (150 + 300)/2 = 225 mm (ACI 15.4.2 c)."""
    m = one_column(SHS, [0, 0, -375.0, 0, 0, 0], B=1.0, L=1.0, t=0.25)
    g = design_foundations(m, {"type": "spread"})["groups"][0]
    d = g["d"]["avg"]
    c = next(k for k in g["checks"] if k["id"] == "punching")
    side = 22.5 + d
    vu = 525 * KGF * (1 - (side / 100) ** 2) / (4 * side * d)
    vc = 0.85 * min(1.06, 0.27 * (40 * d / (4 * side) + 2)) * math.sqrt(g["fc"])
    assert c["demand"] == pytest.approx(vu, rel=1e-3) and c["capacity"] == pytest.approx(vc, rel=0.01)
    assert c["ratio"] > 1.2 and g["status"] == "fail"


def test_steel_column_sides_follow_the_column_axes():
    """RHS 300 deep (along X) x 150 wide on a 450 x 300 plate: half lines at (300 + 450)/4 and (150 + 300)/4."""
    rhs = {"shape": "box", "b": 0.15, "h": 0.30, "t": 0.008, "material": "SS400"}
    bp = {"base_plate": {"Bx": 0.45, "By": 0.30, "gx": 0.35, "gy": 0.20}}
    g = design_foundations(one_column(rhs, [0, 0, -100.0, 0, 0, 0], conn=bp), {"type": "spread"})["groups"][0]
    assert (g["column"]["fx"], g["column"]["fy"]) == (pytest.approx(0.1875), pytest.approx(0.1125))


def test_plate_smaller_than_the_column_is_flagged_once():
    i400 = {"shape": "I", "h": 0.4, "bf": 0.2, "tw": 0.008, "tf": 0.013, "material": "SS400"}
    g = design_foundations(one_column(i400, [0, 0, -100.0, 0, 0, 0]), {"type": "spread"})["groups"][0]
    assert sum("smaller than the column" in f["text"] for f in g["flags"]) == 1


# ------------------------------------------------------------------ reinforced concrete
def test_column_with_a_load_between_its_ends_uses_the_largest_moment():
    """Pin-ended 30 x 30 column with a lateral load: M = w L^2 / 8 at mid-height, end moments zero. ACI 10.12.3.1: Cm = 1."""
    x = np.linspace(0, 4, 21)
    assert end_moments(x, 5 * x) == (0.0, 20.0)
    peak = 40 * 1.4 * 16 / 8
    assert end_moments(x, 40 * 1.4 * x * (4 - x) / 2) == (pytest.approx(peak), pytest.approx(peak))
    c30 = {"shape": "rect", "b": 0.3, "h": 0.3, "material": "TH-fc240"}
    m = model({"P": (0, 0, 0), "Q": (0, 0, 4)}, {"K": ("column", "P", "Q", "C")},
              [{"node": "P", "dofs": [1, 1, 1, 0, 0, 1]}, {"node": "Q", "dofs": [1, 1, 0, 0, 0, 0]}],
              [{"case": "D", "kind": "nodal", "node": "Q", "values": [0, 0, -200.0, 0, 0, 0]},
               {"case": "D", "kind": "dist", "element": "K", "direction": [1, 0, 0], "points": [[0, 40.0], [4, 40.0]]}],
              sections={"C": c30}, materials={}, cases=(("D", "dead"),), combos=(("TH1", "1.4D", {"D": 1.4}),))
    got = by_id(rc_design(m)["members"]["K"])["pm"]
    Mu = peak * KGF * 100
    want = {c["id"]: c for c in design_column(30, 30, [("U", 280 * KGF, Mu, Mu, 0, 0, 0, 0, 1.0)], 240, 4000, 2400, RC_DEFAULTS, 400.0)[0]}["pm"]
    assert got["ratio"] == pytest.approx(want["ratio"], rel=0.02) and got["ratio"] > 1.0


def test_slender_column_has_the_minimum_moment_even_when_not_magnified():
    """10.12.3.2: M2 >= Pu (1.5 + 0.03 h) cm for a slender column, about one axis at a time. 25 x 25, Pu = 40 t, M2 = 0.2 t m."""
    ck = {c["id"]: c for c in design_column(25, 25, [("U", 40e3, 2e4, -1e4, 0, 0, 0, 0, 0.7)], 240, 4000, 2400, RC_DEFAULTS, 400.0)[0]}
    d = ck["pm"]["detail"]
    least = 40e3 * (1.5 + 0.03 * 25) / KGF / 100                       # 8.83 kNm
    M = {a: d[f"Mc{a} (kN·m)"] / d[f"delta_{a}"] for a in "yz"}
    assert max(M.values()) == pytest.approx(least) and min(M.values()) == pytest.approx(2e4 / KGF / 100)


def test_strength_reduction_between_tension_and_compression():
    """9.3.2.2: phi from 0.90 down to 0.70 linearly in phi Pn up to 0.10 fc' Ag: phi = 0.9 / (1 + 0.2 Pn / P0.1)."""
    it = Interaction(40.0, 40.0, [-14.0, -14.0, 14.0, 14.0], 2.0, 240.0, 4000.0)
    for f in (0.0, 0.3, 0.7, 1.0):
        Pn = f * 0.1 * 240 * 1600 / 0.7
        phi = it.phi(Pn)
        assert phi == pytest.approx(0.9 - 0.2 * phi * Pn / (0.1 * 240 * 1600), abs=1e-6)


def slab_model(a, b, t):
    """Slab a (X) by b (Y) on beams along x = 0 and x = a only: it spans along X, whatever the longer side is."""
    P = {"A": (0, 0), "B": (a, 0), "C": (a, b), "D": (0, b)}
    m = model({**{n: (*p, 3.0) for n, p in P.items()}, **{n + "0": (*p, 0.0) for n, p in P.items()}},
              {"B1": ("beam", "A", "D", "B"), "B2": ("beam", "B", "C", "B"), **{f"C{n}": ("column", n + "0", n, "C") for n in P}},
              [{"node": n + "0", "dofs": [1] * 6} for n in P], [{"case": "L", "kind": "area", "slabs": ["S1"], "q": 2.0}],
              sections={"B": {"shape": "rect", "b": 0.3, "h": 0.5, "material": "TH-fc240"}, "C": {"shape": "rect", "b": 0.3, "h": 0.3, "material": "TH-fc240"}},
              materials={}, cases=(("D", "dead"), ("L", "live")), combos=(("TH1", "1.4D+1.7L", {"D": 1.4, "L": 1.7}),))
    m["settings"].update(slab_model="shell", mesh_size=0.5, mesh_grading=True)
    m["load_cases"][0]["self_weight"] = True
    m["slabs"] = [{"id": "S1", "label": "S1", "corners": list("ABCD"), "thickness": t, "material": "TH-fc240", "density": 23.5}]
    return m


@pytest.mark.parametrize("a, b", [(5.0, 3.0), (3.0, 5.0)])
def test_one_way_slab_spans_between_its_supported_edges(a, b):
    g = slab_design(slab_model(a, b, 0.16))["groups"][0]
    ck = {c["id"]: c for c in g["checks"]}
    assert ck["thickness"]["demand"] == pytest.approx((a - 0.3) * 100 / 20 * (0.4 + 4000 / 7030), rel=0.01)
    main = "L" if a > b else "S"                                      # S, L: shorter and longer side
    other = "S" if main == "L" else "L"
    rb = g["rebar"]
    assert rb[f"{main}_bot"]["Mu"] > rb[f"{other}_bot"]["Mu"]
    assert rb[f"{main}_bot"]["d"] > rb[f"{other}_bot"]["d"]           # main bars in the outer layer


# ------------------------------------------------------------------ analysis results
def test_pdelta_diagram_is_that_of_the_deflected_member():
    """Pin-ended beam-column, uniform load and P = 0.5 Pe: Mmax = w L^2 / 8 x 2 (sec u - 1) / u^2, zero at the pins."""
    L, w = 8.0, 10.0
    P = 0.5 * math.pi ** 2 * EI / L ** 2
    m = model({"a": (0, 0, 0), "b": (0, 0, L)}, {"C": ("column", "a", "b", "s")},
              [{"node": "a", "dofs": [1, 1, 1, 0, 0, 1]}, {"node": "b", "dofs": [1, 1, 0, 0, 0, 0]}],
              [{"case": "LL", "kind": "nodal", "node": "b", "values": [0, 0, -P, 0, 0, 0]},
               {"case": "LL", "kind": "dist", "element": "C", "direction": [1, 0, 0], "points": [[0, w], [L, w]]}])
    st = pdelta(m, "LL")["result"]["elements"]["C"]
    u = math.pi / 2 * math.sqrt(0.5)
    M = np.array(st["My"])
    assert np.abs(M).max() == pytest.approx(w * L * L / 8 * 2 * (1 / math.cos(u) - 1) / u ** 2, rel=0.01)
    assert abs(M[0]) < 0.01 * np.abs(M).max() and abs(M[-1]) < 0.01 * np.abs(M).max()


def test_stations_agree_between_cases_and_follow_the_axial_load():
    """Column under its own axial line load n: u(x) = n x (L - x/2) / EA; every case has the same stations."""
    L, n = 6.0, 50.0
    m = model({"a": (0, 0, 0), "b": (0, 0, L)}, {"C": ("column", "a", "b", "s")}, [{"node": "a", "type": "fixed"}],
              [{"case": "LL", "kind": "dist", "element": "C", "direction": [0, 0, -1], "points": [[0, n], [L, n]]},
               {"case": "W", "kind": "point", "element": "C", "a": 2.3, "P": 10.0, "direction": [1, 0, 0]}],
              cases=(("LL", "live"), ("W", "wind")))
    r = analyze(m)["cases"]
    s = [r[c]["elements"]["C"] for c in ("LL", "W")]
    assert s[0]["x"] == s[1]["x"]
    x = np.array(s[0]["x"])
    assert np.array(s[0]["disp"])[:, 2] == pytest.approx(-n * x * (L - x / 2) / (2e8 * 1e-2), abs=1e-9)


def test_cantilevers_joined_by_an_edge_beam_are_still_cantilevers():
    nodes = {"a": (0, 0, 0), "b": (0, 4, 0), "c": (2, 0, 0), "d": (2, 4, 0)}
    els = {"B1": ("beam", "a", "c", "s"), "B2": ("beam", "b", "d", "s"), "B3": ("beam", "c", "d", "s")}
    m = model(nodes, els, [{"node": "a", "type": "fixed"}, {"node": "b", "type": "fixed"}],
              [{"case": "LL", "kind": "nodal", "node": n, "values": [0, 0, -100.0, 0, 0, 0]} for n in "cd"])
    items = [i for i in deflection_checks(m)["items"] if i["kind"] == "cantilever"]
    assert {i["elements"][0] for i in items} == {"B1", "B2"}
    assert all(i["delta"] == pytest.approx(100 * 8 / (3 * EI), rel=0.02) and i["status"] == "fail" for i in items)


def test_a_post_on_a_beam_does_not_support_it():
    """8 m beam with a post standing at mid-span: one span of 8 m, delta = P L^3 / 48 EI."""
    nodes = {"a": (0, 0, 0), "m": (4, 0, 0), "b": (8, 0, 0), "p": (4, 0, 3)}
    els = {"B1": ("beam", "a", "m", "s"), "B2": ("beam", "m", "b", "s"), "K": ("column", "m", "p", "s")}
    m = model(nodes, els, [{"node": "a", "dofs": [1, 1, 1, 1, 0, 1]}, {"node": "b", "dofs": [0, 1, 1, 0, 0, 0]}],
              [{"case": "LL", "kind": "nodal", "node": "p", "values": [0, 0, -50.0, 0, 0, 0]}])
    (it,) = [i for i in deflection_checks(m)["items"] if i["kind"] == "beam"]
    assert it["L"] == pytest.approx(8.0) and it["delta"] == pytest.approx(50 * 512 / (48 * EI), rel=1e-3)


# ------------------------------------------------------------------ loads
def panel(corners, edges, q=2.0):
    m = model({f"n{k}": (*c, 0.0) for k, c in enumerate(corners)}, {f"B{k}": ("beam", f"n{k}", f"n{(k + 1) % 4}", "s") for k in edges},
              [{"node": f"n{k}", "type": "fixed"} for k in range(4)], [{"case": "LL", "kind": "area", "slabs": ["S"], "q": q}])
    m["settings"]["slab_model"] = "tributary"
    m["slabs"] = [{"id": "S", "corners": [f"n{k}" for k in range(4)], "thickness": 0.1}]
    return m


def applied(m):
    out = 0.0
    for l in expand_area_loads(m)[0]["loads"]:
        p = l["points"]
        out += sum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in zip(p[:-1], p[1:]))
    return out


def test_slab_load_without_a_beam_is_reported():
    """5 x 5 m, 2 kN/m2, one of four edge beams missing: its triangle, a quarter of the load, is not carried."""
    m = panel([(0, 0), (5, 0), (5, 5), (0, 5)], (0, 1, 2))
    info, warn = distribute(m)
    assert applied(m) == pytest.approx(37.5) and info["S"]["effective_area"] == pytest.approx(18.75)
    assert any("25.0%" in w["message"] for w in warn)


@pytest.mark.parametrize("corners, area", [([(0, 0), (6, 0), (4, 5), (1, 5)], 22.5), ([(0, 0), (5, 0), (7, 4), (2, 4)], 20.0)])
def test_load_of_a_slab_that_is_not_a_rectangle(corners, area):
    m = panel(corners, range(4), 10.0)
    assert applied(m) == pytest.approx(10 * area)
    assert any(w["code"] == "slab_not_rectangular" for w in distribute(m)[1])
    assert not distribute(panel([(0, 0), (5, 0), (5, 4), (0, 4)], range(4)))[1]


def test_asce_combination_with_roof_live_load_and_half_wind():
    f = {c["id"]: c["factors"] for c in default_combinations("ASCE7", {"DL", "SDL", "LL", "WX"})}
    assert f["LRFD3"] == {"DL": 1.2, "SDL": 1.2, "LL": 1.6, "WX": 0.5}
    floors = {c["id"] for c in generate({"type": "building", "standard": "ASCE7"})["combinations"]}
    assert "LRFD3" not in floors and "LRFD4" in floors


def test_wind_on_a_house_loads_all_four_walls():
    """The wind forces in the model balance the reported wall and roof resultants, and both directions push the walls."""
    w = generate_wind(generate({"type": "house"}), {})
    m, s = w["model"], w["summary"]
    r = analyze(m)["cases"]
    H = {c["id"]: np.array(r[c["id"]]["equilibrium"]["applied"][:3]) for c in m["load_cases"] if c["type"] == "wind"}
    assert max(abs(v[0]) for v in H.values()) > 40 and max(abs(v[1]) for v in H.values()) > 20
    assert all(a > 50 for a in np.ravel(list(s["wall_area"].values()) if isinstance(s["wall_area"], dict) else s["wall_area"]))
    assert any("NOT LOADED" in n for n in s["notes"])


# ------------------------------------------------------------------ files
def test_dxf_units_and_frames_drawn_in_elevation():
    def dxf(unit, *ent):
        return "\n".join(["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", str(unit), "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES",
                          *map(str, ent), "0", "ENDSEC", "0", "EOF"])
    line = (0, "LINE", 8, "COL", 10, 0, 20, 0, 30, 0, 11, 0, 21, 0, 31, 40)
    z = lambda t: max(n["z"] for n in import_dxf(t)["nodes"])  # noqa: E731
    assert z(dxf(14, *line)) == pytest.approx(4.0) and z(dxf(10, *line)) == pytest.approx(40 * 0.9144)
    assert any("does not say its units" in n for n in import_dxf(dxf(0, *line))["notes"])
    # LWPOLYLINE with normal (0, -1, 0): object x is world x, object y is world z
    m = import_dxf(dxf(6, 0, "LWPOLYLINE", 8, "FRAME", 90, 3, 70, 0, 210, 0, 220, -1, 230, 0, 10, 0, 20, 0, 10, 0, 20, 4, 10, 6, 20, 4))
    pts = sorted((round(n["x"], 6), round(n["y"], 6), round(n["z"], 6)) for n in m["nodes"])
    assert pts == [(0, 0, 0), (0, 0, 4), (6, 0, 4)]


def test_member_material_counts_in_quantities_and_design():
    m = model({"a": (0, 0, 0), "b": (4, 0, 0), "c": (8, 0, 0)}, {"B1": ("beam", "a", "b", "I"), "B2": ("beam", "b", "c", "I")},
              [{"node": "a", "type": "fixed"}, {"node": "c", "type": "fixed"}],
              [{"case": "LL", "kind": "nodal", "node": "b", "values": [0, 0, -50.0, 0, 0, 0]}],
              sections={"I": {"shape": "I", "h": 0.3, "bf": 0.15, "tw": 0.0065, "tf": 0.009, "material": "S275"}}, materials={},
              combos=(("U", "1.6L", {"LL": 1.6}),))
    m["elements"][1]["material"] = "S355"
    d = steel_design(m, "EC3")["members"]
    assert d["B1"]["params"]["fy"] == 275.0 and d["B2"]["params"]["fy"] == 355.0
    assert {r["material"] for r in quantities(m)["rows"]} == {"S275", "S355"}


# ------------------------------------------------------------------ printed sheets
def test_a_ratio_over_the_limit_never_prints_as_the_limit():
    assert [ratio(v) for v in (0.996, 1.0, 1.004, 1.006)] == ["1.00", "1.00", ">1.00", "1.01"]


@pytest.fixture(scope="module")
def ec3_house():
    m = generate({"type": "warehouse", "standard": "EN1990"})
    return m, build_calcsheet(m)


def test_ec3_design_is_printed_as_ec3(ec3_house):
    _, h = ec3_house
    text = re.sub(r"<style>.*?</style>", "", h, flags=re.S)
    assert "AISC" not in text.split("แบบขยาย")[0].replace("AISC บท", "") and "φPn" not in text
    assert "γM0" in text and "6.3.3" in text and "chi_z" in text


def test_summary_says_when_a_footing_is_not_complete(ec3_house):
    m, h = ec3_house
    lead = re.search(r'<p class="lead">([^<]*)', h).group(1)
    assert "ฐานรากตรวจไม่ครบ 1 แบบ" in lead and "ทุกรายการที่ตรวจผ่าน" not in lead


def test_reaction_table_uses_ultimate_combinations_only():
    m = one_column(SHS, [0, 0, -100.0, 0, 0, 0], combos=(("U1", "1.4D", {"D": 1.4}), ("SLS1", "D (service)", {"D": 0.5})))
    h = build_calcsheet(m)
    row = re.findall(r"<tr>(?:(?!</tr>).)*?U1(?:(?!</tr>).)*?</tr>", h.split("Support Reactions")[1], flags=re.S)[0]
    nums = [float(v.replace(",", "")) for v in re.findall(r">([\d,]+)</span>", row)]
    assert nums[1] == pytest.approx(140 * 101.97, rel=1e-3) and nums[2] == pytest.approx(140 * 101.97, rel=1e-3)


def test_drawings_list_deflections_and_members_not_covered():
    """A cantilever that sags too far and a lip channel keep the set preliminary; the lip channel is marked."""
    lc = {"shape": "lipchannel", "h": 0.15, "b": 0.05, "c": 0.02, "t": 0.0032, "material": "SS400"}
    m = model({"a": (0, 0, 0), "b": (3, 0, 0)}, {"P1": ("beam", "a", "b", "LC")}, [{"node": "a", "type": "fixed"}],
              [{"case": "LL", "kind": "nodal", "node": "b", "values": [0, 0, -5.0, 0, 0, 0]}], sections={"LC": lc}, materials={},
              combos=(("U", "1.6L", {"LL": 1.6}),))
    res = analyze(m)
    steel = steel_design(m, "EC3", res)                               # no EN 1993-1-3 rules here
    ctx = Ctx(m, {}, steel, None)
    assert ctx.members[0].ng and "NOT COVERED" in ctx.members[0].note
    pts = open_points(ctx, {"errors": []}, steel, deflection_checks(m, res))
    assert any(p.startswith("Deflection of P1") for p in pts) and sum("NOT COVERED" in p for p in pts) == 1


# ------------------------------------------------------------------------------------------------ the tools of PR #32
def test_wall_toe_is_designed_for_the_factored_bearing_pressure():
    """0.9 D + 1.7 H moves the resultant towards the toe: 5.83 t·m/m by hand, 1.7 × the service pressure gives 4.85."""
    r = wall_design({"H": 3, "Df": 1, "t_bot": .3, "tb": .3, "toe": .8, "heel": .9, "phi": 35, "q": 500, "qa": 40, "mu": .6, "passive": True,
                     "full_contact": False})
    t = r["design"]["toe"]
    fd, lh = 0.9, 1.7
    N = fd * sum(w["V"] for w in r["loads"] if w["group"] == "D")
    M = fd * sum(w["M"] for w in r["loads"] if w["group"] == "D") - lh * sum(h["M"] for h in r["forces"])
    x = M / N                                                               # triangle of pressure over 3x
    q0 = 2 * N / (3 * x)
    m = N * (0.8 - x) if 3 * x < 0.8 else q0 * 0.8 ** 2 / 2 - q0 / (3 * x) * 0.8 ** 3 / 6
    m -= fd * 0.3 * 2.4 * 0.8 ** 2 / 2
    assert t["combo"] == "0.9D + 1.7H" and t["toe_M"] == pytest.approx(m, rel=1e-3) and t["toe_M"] == pytest.approx(5.83, abs=0.01)


def test_wall_toe_when_the_factored_loads_overturn_it():
    r = wall_design({"H": 3, "Df": 1, "t_bot": .3, "tb": .4, "toe": .3, "heel": .7, "phi": 30, "qa": 60, "mu": .6, "full_contact": False})
    N = 1.4 * sum(w["V"] for w in r["loads"] if w["group"] in ("D", "toe")) + 1.7 * sum(w["V"] for w in r["loads"] if w["group"] == "q")
    w = 1.4 * (0.4 * 2.4 + 0.6 * 1.8)
    assert r["design"]["toe"]["toe_M"] == pytest.approx(N * 0.3 - w * 0.3 ** 2 / 2, rel=1e-6)
    assert any("in front of the base" in t for t in r["warnings"])


def test_wall_toe_shear_on_piles_counts_the_water_uplift():
    r = wall_design({"H": 3, "toe": 1.6, "heel": 1.2, "hw": 3, "foundation": "piles", "piles": [{"x": .3, "s": .8}, {"x": 2.7, "s": 1.2}]})
    t = r["design"]["toe"]
    sec = 1.6 - t["d"] / 100
    B = r["geometry"]["B"]
    want = max(p["P"][0] / 0.8 - f * (0.4 * 2.4 + (0.4 * 1.8 if "L" in p["combo"] else 0)) * sec + 1.7 * 3.0 * sec / B * sec / 2
               for p, f in zip(r["piles"]["factored"], (1.4, 1.4, 0.9)))
    assert t["Vu"] == pytest.approx(want, rel=1e-6) and t["Vu"] == pytest.approx(8.86, abs=0.01)


def test_wall_key_is_checked_on_the_level_of_its_underside():
    """Default wall, key 0.3 × 0.8 m, passive × 0.5: base level 2.35, key level (N + soil between) tan 30° + 0.5 Pp over the active pressure on 4.6 m."""
    r = wall_design({"passive": True, "key": True, "key_h": 0.8})
    a = r["cases"][0]
    H = (1.8 * 4.6 ** 2 / 2 + 0.5 * 4.6) / 3
    Pp = 0.5 * 3 * 1.8 * 1.6 ** 2 / 2
    N = a["N"] + (2.8 - 0.3) * 0.8 * 1.8
    assert a["fs_key"] == pytest.approx((N * math.tan(math.radians(30)) + Pp) / H) and a["fs_sl"] == min(a["fs_key"], a["fs_base"]) < 2.35


def test_wall_stem_with_a_sloping_back_under_a_slope():
    """The soil stands (t_bot − t_top)·tanβ higher over the back of the foot of the stem."""
    r = wall_design({"H": 5, "Df": 1, "t_top": .2, "t_bot": .5, "batter": "back", "beta": 20, "tb": .6, "toe": 1, "heel": 4.5, "phi": 30, "q": 0,
                     "qa": 60, "mu": .6, "passive": True})
    h = 5.4 + 0.3 * math.tan(math.radians(20))
    assert r["design"]["stem"]["M"] == pytest.approx(r["Ka"] * 1.8 * h ** 3 / 6 * math.cos(math.radians(20)), rel=1e-9)


def test_check_all_counts_piles_and_walls():
    """Piles that fail, connections outside the checks, RC walls and the footings under them are rows, never a silent pass."""
    m = generate({"standard": "TH", "n_levels": 1, "n_x": 2, "n_y": 1, "mesh_size": 1.5, "walls": "xy"})
    out = check_all(m)
    row = {r["part"]: r for r in out["rows"]}
    d = rc_wall_design(m)                                                            # the walls have a design now: the row carries its result
    assert d["summary"]["n_walls"] == len(m["walls"]) and not d["not_covered"]
    assert (row["walls"]["status"], row["walls"]["n"]) == ("ok", len(d["groups"])) and row["walls"]["max_util"] == pytest.approx(d["summary"]["max_util"])
    assert row["wall_footings"]["status"] == "not_covered" and "tension" in row["wall_footings"]["not_covered"][0] and out["status"] != "ok"      # no safe pile load, piles in tension
    assert "piles" not in row and any("pile" in t["text"] for t in out["todo"])
    m["connections"] = {"piles": {"n": 4, "safe_load": 5}}
    row = {r["part"]: r for r in check_all(m)["rows"]}
    pc = pile_checks(m, analyze(m))
    assert row["piles"]["status"] == "fail" and row["piles"]["max_util"] == pytest.approx(pc["summary"]["max_util"]) and row["piles"]["n_fail"] == pc["summary"]["fail"]
    m["connections"] = {"piles": {"n": 1}}
    assert {r["part"]: r["status"] for r in check_all(m)["rows"]}["piles"] == "not_covered"


def test_foundation_loads_take_the_earthquake_in_both_directions():
    m = generate({"standard": "TH", "n_levels": 2, "n_x": 2, "n_y": 1, "mesh_size": 1.5, "seismic_cs": 0.08})
    res = analyze(m)
    for r in column_loads(m)["rows"]:
        v = [c["reactions"][r["node"]][2] for i, c in res["cases"].items() if i == "EX"]
        assert r["Emax"] == pytest.approx(max(abs(x) for x in v)) and r["Emin"] == pytest.approx(-r["Emax"])


def test_solar_uplift_never_raises_the_largest_panel_load():
    """130 kg/m² of uplift on a light truss roof: 12 webs fail at any panel weight, so the answer is 0 and not 77 kg/m²."""
    from structural.solar import run_solar
    box = lambda b, h, t: {"shape": "box", "b": b, "h": h, "t": t}                # noqa: E731
    m = generate({"type": "warehouse", "standard": "TH", "roof": "fink", "web": {"shape": "pipe", "d": 0.0889, "t": 0.004}, "chord": box(.15, .15, .006),
                  "purlin": box(.15, .25, .006), "brace": {"shape": "pipe", "d": 0.1143, "t": 0.0045}})
    a = run_solar(m, {"load": 15})["allowable"]
    r = run_solar(m, {"load": 15, "uplift": 130})
    b = r["allowable"]
    assert a["n_already_over"] == 0 and a["wind"] is None and a["value"] == pytest.approx(18.1, abs=0.3)
    assert r["summary"]["n_fail"] == 12 and b["strength"] == 0 == b["value"] and b["n_already_over"] == 0 and b["wind"] == "fails" and b["others"] is None
    assert b["check"]["util"] == pytest.approx(4.49, abs=0.01) and any("whatever the panels weigh" in w for w in r["warnings"])
    up = sum(v[2] for v in analyze(r["model"])["cases"]["PVU"]["reactions"].values())
    assert sum(x["wind_up"] for x in r["reactions"]) == pytest.approx(up) and up < 0


def test_solar_search_with_a_least_and_a_largest_weight():
    from structural.solar import _largest
    g = lambda k: max(1.3 - 0.5 * k, 0.4 + 0.1 * k)                               # noqa: E731   1.0 or less from 0.6 to 6.0
    k, _, how = _largest(g, 10, 1.0, g(0), g(1))
    assert k == pytest.approx(6, abs=0.03) and how == "needs_weight"
    g2 = lambda k: max(3 - 0.5 * k, 0.4 + 0.1 * k)                                # noqa: E731   from 4.0; the entered load 1.0 fails
    k, _, how = _largest(g2, 10, 1.0, g2(0), g2(1))
    assert k == pytest.approx(6, abs=0.03) and how == "needs_weight"
    assert _largest(lambda k: 1.2 + abs(k - 3), 10, 1.0, 4.2, 3.2)[::2] == (0.0, "fails")
    assert _largest(lambda k: 0.2 + 0.1 * k, 10, 1.0, 0.2, 0.3)[0] == pytest.approx(8, abs=0.03)


def test_solar_says_when_the_seismic_mass_is_out_of_date():
    from structural.seismic import generate_seismic
    from structural.solar import run_solar
    m = generate({"type": "warehouse", "standard": "TH", "roof": "portal", "n_bays": 3})
    q = generate_seismic(m, {"Ss": 0.3, "S1": 0.1})["model"]
    assert any("seismic cases were made without the panels" in w for w in run_solar(q, {"load": 15})["warnings"])


def test_purlin_two_spans_peak_and_force_down_the_slope():
    from structural.purlin import _inputs, check_size
    from structural.steel_catalog import CATALOG
    e = next(c for c in CATALOG if c["name"].startswith("LC 150x65x20x2.3"))
    p = _inputs({"span": 6, "spacing": 1.2, "spans": 2, "sag_rods": 0, "dead": 0.5, "live": 0, "slope": 0.0})
    c = check_size(e, p)
    w = 1.4 * c["loads"]["normal"]["D"]
    big = max(k["demand"] for k in c["checks"] if k["id"].startswith("major"))
    assert big == pytest.approx(w * 36 / 8, rel=1e-6)                       # at the middle support
    assert next(k["demand"] for k in c["checks"] if k["id"] == "major_top") == pytest.approx(9 * w * 36 / 128, rel=1e-6)
    p = _inputs({"span": 6, "spacing": 1.2, "spans": 1, "sag_rods": 0, "dead": 0.05, "live": 0.3, "slope": 30.0})
    c = check_size(e, p)
    qp = c["loads"]["parallel"]
    assert c["reactions"]["parallel"] == pytest.approx((1.4 * qp["D"] + 1.7 * qp["L"]) * 3, rel=1e-6)


def test_crane_beam_of_thick_ss400():
    from structural.crane import crane_design
    r = crane_design({"section": "H 594x302x14x23", "beam_span": 10, "span": 20})
    assert r["checks"][0]["detail"]["Fy"] == 235e3 and r["checks"][0]["detail"]["Cb"] < 1


def test_rc_column_split_at_a_bracket_keeps_its_length():
    """8 m column 300x300 split at 5.6 m: both parts are checked for kLu = 8 m with Cm = 1.0."""
    P = [{"case": "LL", "kind": "nodal", "node": "t", "values": [0.5, 0, -150.0, 0, 0, 0]}]
    sec = {"C": {"shape": "rect", "b": 0.3, "h": 0.3, "material": "TH-fc240"}}
    sup = [{"node": "a", "type": "fixed"}]
    one = model({"a": (0, 0, 0), "t": (0, 0, 8)}, {"C1": ("column", "a", "t", "C")}, sup, P, sections=sec, materials={}, combos=(("U", "1.7L", {"LL": 1.7}),))
    two = model({"a": (0, 0, 0), "b": (0, 0, 5.6), "t": (0, 0, 8)}, {"C1": ("column", "a", "b", "C"), "C2": ("column", "b", "t", "C")}, sup, P,
                sections=sec, materials={}, combos=(("U", "1.7L", {"LL": 1.7}),))
    for e, l in zip(two["elements"], (5.6, 2.4)):
        e["design"] = {"Ky": 8 / l, "Kz": 8 / l}
    kl = lambda m, i: next(c for c in rc_design(m)["members"][i]["checks"] if c["id"] == "pm")["detail"]["kLu/r y"]          # noqa: E731
    assert kl(one, "C1") == pytest.approx(8 / 0.09) == pytest.approx(kl(two, "C1")) == pytest.approx(kl(two, "C2"))


def test_seismic_vertical_effect_upwards_with_en1990():
    """G + 0.3Q + E is the only seismic combination of the EN set: with ±0.2 S_DS·G the light side is written too, without live load."""
    from structural.seismic import generate_seismic
    m = generate({"standard": "EN1990", "n_levels": 2, "n_x": 2, "n_y": 1, "mesh_size": 1.5})
    q = generate_seismic(m, {"Ss": 0.6, "S1": 0.2, "vertical": True})
    f = {c["id"]: c["factors"] for c in q["model"]["combinations"]}
    v = 0.2 * q["summary"]["SDS"]
    assert v > 0.02 and len(f) > 8
    full, light = ([x for i, x in f.items() if i.startswith(k)] for k in ("SEIS1+", "SEIS1u+"))
    assert full and len(full) == len(light) and all(x["DL"] == pytest.approx(1 + v, abs=1e-4) and "LL" in x for x in full)
    assert all(x["DL"] == pytest.approx(1 - v, abs=1e-4) and "LL" not in x for x in light)
    f = generate_seismic(m, {"Ss": 0.6, "S1": 0.2})["model"]["combinations"]
    assert not any(c["id"].startswith("SEIS1u") for c in f)
