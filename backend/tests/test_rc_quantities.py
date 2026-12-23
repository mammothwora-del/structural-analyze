"""Reinforced concrete take-off (rc_quantities.py): the joint rules against the measured union of the solids, and hand counts."""
import io
import math

import numpy as np
import pytest

from structural.boq import boq_xlsx, quantities
from structural.generator import generate
from structural.house import generate_house
from structural.rc_quantities import KG_M, Geometry, count, rc_quantities, stirrup_length


# ------------------------------------------------------------------ reference: every part as a box, volume and faces of the union
def _boxes(m, G):
    out, at = [], {}
    for c in G.cols.values():
        p, q = G.xyz[c["e"]["i"]], G.xyz[c["e"]["j"]]
        out.append((p[0] - c["c1"] / 2, p[0] + c["c1"] / 2, p[1] - c["c2"] / 2, p[1] + c["c2"] / 2, min(p[2], q[2]), max(p[2], q[2])))
    along = lambda b: 0 if abs(G.xyz[b["e"]["j"]][0] - G.xyz[b["e"]["i"]][0]) > 1e-9 else 1           # noqa: E731
    for b in G.beams.values():
        for n in (b["e"]["i"], b["e"]["j"]):
            at.setdefault(n, []).append(b)
    for b in G.beams.values():
        ax = along(b)
        i, j = sorted((b["e"]["i"], b["e"]["j"]), key=lambda n: G.xyz[n][ax])

        def corner(n):                                     # beams meeting at a corner without a column fill the corner
            other = [k["b"] for k in at[n] if along(k) != ax]
            through = any(k is not b and along(k) == ax for k in at[n])
            return max(other) / 2 if other and not through and not G.col_at.get(n) else 0.0
        lo, hi = G.xyz[i][ax] - corner(i), G.xyz[j][ax] + corner(j)
        c, z = G.xyz[i][1 - ax], G.xyz[i][2]
        s = (c - b["b"] / 2, c + b["b"] / 2)
        out.append((*((lo, hi, *s) if ax == 0 else (*s, lo, hi)), z - b["h"], z))
    for s in m.get("slabs") or []:
        C = np.array([G.xyz[n] for n in s["corners"]])
        if np.ptp(C[:, 2]) < 1e-6:
            out.append((C[:, 0].min(), C[:, 0].max(), C[:, 1].min(), C[:, 1].max(), C[0, 2] - s["thickness"], C[0, 2]))
    for w in m.get("walls") or []:
        C, t = np.array([G.xyz[n] for n in w["corners"]]), w["thickness"] / 2
        a, b = C.min(0), C.max(0)
        k = 0 if b[0] - a[0] < 1e-9 else 1
        a[k], b[k] = a[k] - t, b[k] + t
        out.append((a[0], b[0], a[1], b[1], a[2], b[2]))
    return out


def _union(boxes):
    """(volume, area of vertical faces and undersides) of the union of axis-aligned boxes."""
    ax = [np.unique(np.round([v for b in boxes for v in b[2 * k:2 * k + 2]], 6)) for k in range(3)]
    P = np.zeros([len(a) + 1 for a in ax], bool)
    for b in boxes:
        i = [np.searchsorted(ax[k], np.round(b[2 * k:2 * k + 2], 6)) + 1 for k in range(3)]
        P[i[0][0]:i[0][1], i[1][0]:i[1][1], i[2][0]:i[2][1]] = True
    V = P[1:-1, 1:-1, 1:-1]
    dx, dy, dz = (np.diff(a) for a in ax)
    X, Y, Z = dx[:, None, None], dy[None, :, None], dz[None, None, :]
    vol = (V * X * Y * Z).sum()
    fx = ((V & ~P[:-2, 1:-1, 1:-1]) * 1.0 + (V & ~P[2:, 1:-1, 1:-1])) * Y * Z
    fy = ((V & ~P[1:-1, :-2, 1:-1]) * 1.0 + (V & ~P[1:-1, 2:, 1:-1])) * X * Z
    fz = (V & ~P[1:-1, 1:-1, :-2]) * X * Y
    return vol, fx.sum() + fy.sum() + fz.sum()


def _reference(m):
    G = Geometry(m)
    vol, form = _union(_boxes(m, G))
    tops = {c["top"] for c in G.cols.values()}
    feet = [n for c in G.cols.values() for n in (c["e"]["i"], c["e"]["j"]) if n != c["top"] and n not in tops]
    form -= sum(G.col_at[n][0]["b"] * G.col_at[n][0]["h"] for n in feet)          # columns stand on something
    for w in m.get("walls") or []:                                                # and so do walls
        W, _ = G.wall_area(w)
        form -= W * w["thickness"]
    return vol, form


def _taken_off(m):
    G = Geometry(m)
    vol = sum(c["b"] * c["h"] * c["L"] for c in G.cols.values()) + sum(b["b"] * b["h"] * b["Lc"] for b in G.beams.values())
    form = sum(map(G.column_formwork, G.cols.values())) + sum(map(G.beam_formwork, G.beams.values()))
    for s in m.get("slabs") or []:
        if np.ptp([G.xyz[n][2] for n in s["corners"]]) < 1e-6:
            a = G.slab_area(s)
            vol, form = vol + a["net"] * s["thickness"], form + a["soffit"] + a["free"] * s["thickness"]
    for w in m.get("walls") or []:
        W, H = G.wall_area(w)
        vol, form = vol + W * H * w["thickness"], form + 2 * W * H
    return vol, form


def _model(els, slabs=(), walls=(), col=(0.3, 0.3), extra=None):
    xyz = {"A": (0, 0, 0), "B": (6, 0, 0), "C": (6, 5, 0), "D": (0, 5, 0), "a": (0, 0, 3), "b": (6, 0, 3), "c": (6, 5, 3), "d": (0, 5, 3),
           "m": (3, 0, 3), "n": (3, 5, 3), "o": (3, 2.5, 3), "p": (0, 2.5, 3), "q": (6, 2.5, 3), "e": (8, 0, 3), "f": (8, 5, 3)}
    size = {"C": col, "B": (0.2, 0.5), "D": (0.25, 0.6), "S": (0.15, 0.3), **(extra or {})}
    return {"name": "t", "nodes": [{"id": k, "x": v[0], "y": v[1], "z": v[2]} for k, v in xyz.items()],
            "sections": {k: {"shape": "rect", "b": v[0], "h": v[1], "material": "TH-fc240"} for k, v in size.items()},
            "elements": [{"id": f"E{k}", "i": e[0], "j": e[1], "type": "column" if e[2] == "C" else "beam", "section": e[2]} for k, e in enumerate(els)],
            "slabs": [{"id": f"S{k}", "corners": list(c), "thickness": t} for k, (c, t) in enumerate(slabs)],
            "walls": [{"id": f"W{k}", "corners": list(c), "thickness": t} for k, (c, t) in enumerate(walls)], "supports": [], "loads": []}


COLS = [("A", "a", "C"), ("B", "b", "C"), ("C", "c", "C"), ("D", "d", "C")]
EDGE = [("a", "m"), ("m", "b"), ("b", "q"), ("q", "c"), ("c", "n"), ("n", "d"), ("d", "p"), ("p", "a")]
D = [(*e, "D") for e in EDGE]
MID = [("m", "o", "B"), ("o", "n", "B")]
FOUR = [(("a", "m", "o", "p"), 0.12), (("m", "b", "q", "o"), 0.12), (("o", "q", "c", "n"), 0.12), (("p", "o", "n", "d"), 0.12)]
WHOLE = [(("a", "b", "c", "d"), 0.15)]
CASES = {
    "frame": _model(COLS + D),
    "secondary beam": _model(COLS + D + MID),
    "crossing beams": _model(COLS + D + MID + [("p", "o", "B"), ("o", "q", "B")], FOUR),
    "crossing, unequal depth": _model(COLS + D + MID + [("p", "o", "S"), ("o", "q", "S")], FOUR),
    "beam across a panel": _model(COLS + D + MID, WHOLE),
    "two beams across a panel": _model(COLS + D + MID + [("p", "o", "B"), ("o", "q", "B")], WHOLE),
    "cantilever, corner without column": _model(COLS + D + [("b", "e", "B"), ("c", "f", "B"), ("e", "f", "S")], FOUR + [(("b", "e", "f", "c"), 0.12)]),
    "cantilever slab": _model(COLS + D, FOUR + [(("b", "e", "f", "c"), 0.12)]),
    "wall under a beam": _model(COLS + D, WHOLE, [(("A", "B", "b", "a"), 0.15)]),
    "walls at a corner": _model(COLS + D, WHOLE, [(("A", "B", "b", "a"), 0.15), (("A", "D", "d", "a"), 0.2)]),
    "wall under a slab": _model(COLS + D[2:], WHOLE, [(("A", "B", "b", "a"), 0.15)]),
    "flat slab": _model(COLS, WHOLE),
    "wide columns": _model(COLS + D + MID, FOUR, col=(0.5, 0.4)),
    "building": generate({"n_levels": 3, "n_x": 3, "n_y": 2}),
}


@pytest.mark.parametrize("name", CASES)
def test_joint_rules_against_the_union_of_the_solids(name):
    G = Geometry(CASES[name])
    assert len(G.cols) + len(G.beams) == len(CASES[name]["elements"])          # nothing dropped on the way
    (vol, form), (vr, fr) = _taken_off(CASES[name]), _reference(CASES[name])
    print(f"{name}: volume {vol:.4f} / {vr:.4f} ({100 * (vol / vr - 1):+.2f}%), formwork {form:.3f} / {fr:.3f} ({100 * (form / fr - 1):+.2f}%)")
    assert vol == pytest.approx(vr, rel=1e-4)
    assert form == pytest.approx(fr, rel=5e-4)


# ------------------------------------------------------------------ default house: geometry, bars counted by hand, allowances, Excel
@pytest.fixture(scope="module")
def house():
    m = generate_house({})
    return m, rc_quantities(m)


def test_house_concrete_against_the_union_of_the_solids(house):
    m, q = house
    G = Geometry(m)
    flat = {**m, "slabs": [s for s in m["slabs"] if np.ptp([G.xyz[n][2] for n in s["corners"]]) < 1e-6]}
    assert _taken_off(flat) == pytest.approx(_reference(flat), rel=1e-4)
    stair = [r for r in q["detail"]["concrete"] if r["cat"] == "stair"]
    foot = [r for r in q["detail"]["concrete"] if r["cat"] == "footing"]
    assert sum(r["volume"] for r in foot) == pytest.approx(16 * 1.2 * 1.2 * 0.45) and sum(r["formwork"] for r in foot) == pytest.approx(16 * 4 * 1.2 * 0.45)
    landing = sum(r["volume"] for r in stair if r["part"] == "ชานพัก")
    assert q["totals"]["concrete"] == pytest.approx(_taken_off(flat)[0] + 16 * 0.648 + sum(r["volume"] for r in stair) - landing, rel=1e-6)


def test_stair_steps_and_waist(house):
    m, q = house
    from structural.stair_design import LABEL
    xyz = {n["id"]: np.array([n["x"], n["y"], n["z"]]) for n in m["nodes"]}
    flights = [np.array([xyz[c] for c in s["corners"]]) for s in m["slabs"] if s.get("role") == "stair" and LABEL.match(s["label"])]
    rise = sum(np.ptp(C[:, 2]) for C in flights)
    step = [r for r in q["detail"]["concrete"] if r["part"] == "ขั้นบันได"]
    # one triangle per step, riser / 2 x going x width: over all flights the risers add up to the storey height
    assert rise == pytest.approx(3.0) and sum(r["n"] * 2 * r["t"] for r in step) == pytest.approx(rise, rel=1e-3)
    for r in step:
        assert 0.15 <= 2 * r["t"] <= 0.20 and 0.20 <= r["L"] <= 0.32
        assert r["form"] == pytest.approx(2 * r["t"] * (r["w"] + r["L"]), rel=1e-3)            # riser face + two side triangles


def test_bars_by_hand(house):
    _, q = house
    assert count(5.7, 0.15) == 39 and count(3.0, 0.2) == 16
    # 20 x 50 cm, 4 cm cover, RB9: 2 x ((20 - 8 - 0.9) + (50 - 8 - 0.9)) + 2 x 7.5 cm
    assert stirrup_length(0.2, 0.5, 0.04, "RB9") == pytest.approx(2 * (0.111 + 0.411) + 0.15)
    # footing 1.20 x 1.20 x 0.45, cover 7.5 cm, 9-DB12 each way with 12 db hooks
    rows = {(r["cat"], r["pos_en"]): r for r in q["detail"]["bars"] if r["cat"] == "footing"}
    x = rows["footing", "bottom, along X"]
    assert (x["pieces"], x["n"], x["bar"]) == (16, 9, "DB12") and x["L"] == pytest.approx(1.2 - 0.15 + 2 * 0.144, abs=1e-3)
    d = rows["footing", "column bars in the footing"]                    # 4-DB16 on the mat of two DB12 layers + 1 cm, 12 db leg
    assert (d["pieces"], d["n"]) == (16, 4) and d["L"] == pytest.approx(0.45 - 0.075 - 0.024 - 0.01 + 12 * 0.016, abs=1e-3)
    # columns: 4 bars per column over the full height
    cols = [r for r in q["detail"]["bars"] if r["cat"] == "column" and r["pos_en"] == "main"]
    assert sum(r["length"] for r in cols) == pytest.approx(sum(r["pieces"] * r["n"] * r["L"] for r in cols)) and all(r["n"] >= 4 for r in cols)
    for bar, kg in KG_M.items():                                         # nominal masses of TIS 20 / TIS 24 against the steel area
        dia = float(bar[2:]) / 1000
        assert kg == pytest.approx(math.pi * dia ** 2 / 4 * 7850, rel=0.005)


def test_totals_allowances_and_prices(house):
    m, q = house
    t = q["totals"]
    assert t["rebar"] == pytest.approx(sum(b["kg"] for b in q["bars"])) == pytest.approx(sum(r["kg"] for r in q["detail"]["bars"]))
    assert t["concrete"] == pytest.approx(sum(r["volume"] for r in q["detail"]["concrete"] if r["cat"] != "ground"))
    assert t["cost"] is None and not t["complete"] and not q["missing"]
    p = rc_quantities(m, {"allow": {"all": 5, "DB16": 12}, "concrete_allow": 3, "prices": {"formwork": {"mat": 200, "lab": 150}}, "tie_wire": 15,
                          "exc_depth": 1.5, "exc_margin": 0.3})
    kg = {b["bar"]: b["kg"] for b in q["bars"]}
    assert p["totals"]["rebar"] == pytest.approx(t["rebar"])
    assert p["totals"]["rebar_total"] == pytest.approx(sum(v * (1.12 if b == "DB16" else 1.05) for b, v in kg.items()))
    assert p["totals"]["cost"] == pytest.approx(350 * t["formwork"])
    wire = next(i for i in p["items"] if i["key"] == "tie_wire")
    assert wire["qty"] == pytest.approx(0.015 * p["totals"]["rebar_total"])
    vol = {i["key"]: i["net"] for i in p["items"] if i["cat"] == "ground"}
    lean, dig = 16 * 1.3 * 1.3 * 0.05, 16 * 1.8 * 1.8 * 1.5
    assert vol["lean"] == pytest.approx(lean) and vol["excavation"] == pytest.approx(dig)
    assert vol["backfill"] == pytest.approx(dig - lean - 16 * 1.2 * 1.2 * 0.45 - 16 * 0.2 * 0.2 * (1.5 - 0.5), rel=1e-3)
    for bad in ({"allow": {"DB99": 5}}, {"allow": {"DB12": -1}}, {"exc_depth": 0.2}):
        with pytest.raises(ValueError):
            rc_quantities(m, bad)


def test_failing_parts_are_left_out_and_listed():
    m = generate_house({"stair_thickness": 0.15})                         # waist too thin for one-way strips without a deflection check
    q = rc_quantities(m)
    assert "stair" in [x["cat"] for x in q["missing"]] and q["totals"]["left_out"] > 0
    assert not any(r["cat"] == "stair" for r in q["detail"]["bars"]) and q["totals"]["rebar"] > 0 and any(r["cat"] == "stair" for r in q["detail"]["concrete"])
    w = rc_quantities(m, {"include_failing": True})
    assert w["totals"]["rebar"] == pytest.approx(q["totals"]["rebar"] + q["totals"]["left_out"]) and w["totals"]["left_out"] == 0


def test_inside_the_boq_and_excel(house):
    from openpyxl import load_workbook
    m, q = house
    b = quantities(m, {"rc": {"enabled": True}})
    assert b["totals"]["concrete_volume"] == pytest.approx(q["totals"]["concrete"]) and all(r["kind"] == "steel" for r in b["rows"])
    assert quantities(m)["rc"] is None
    wb = load_workbook(io.BytesIO(boq_xlsx(m, {"rc": {"enabled": True, "allow": {"all": 7}}})))
    assert wb.sheetnames[:4] == ["BOQ คสล.", "เหล็กเสริม", "รายละเอียด", "รายละเอียดเหล็ก"]
    det = wb["รายละเอียดเหล็ก"]
    kg = sum(r[4] * r[5] * r[6] * r[8] for r in det.iter_rows(min_row=2, values_only=True))      # inputs of the formulas in the sheet
    assert kg == pytest.approx(q["totals"]["rebar"], rel=1e-6)
    con = wb["รายละเอียด"]
    vol = sum(r[4] * r[6] * (r[8] if r[8] is not None else r[5] * r[7]) for r in con.iter_rows(min_row=2, values_only=True) if "ฐานราก" in r[0])
    assert vol == pytest.approx(16 * 0.648)
