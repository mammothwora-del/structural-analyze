"""Pile loads under the column footings, and the slab-on-grade detail inputs.

Piles: the pile type, size, length, number per footing, spacing and safe load are the user's INPUT
(model["connections"]["piles"]). The program distributes each column base reaction, plus the footing weight, to the piles
of a rigid pile cap (P_i = N / n + My x_i / sum x^2 + Mx y_i / sum y^2) for the service combinations and compares the
largest pile load with the safe load. Pile capacity is never assumed: without a safe load the loads are reported and
the check is marked "not checked".

Slab on grade: thickness, wire mesh and the anti-crack bars around the columns are drawing inputs only. The slab is not
analysed or designed here.
"""
from __future__ import annotations

import copy
import math

import numpy as np

PILE_DEFAULTS = {"enabled": True, "shape": "hexagon", "size": 0.25, "length": 6.0, "n": 4, "spacing": 0.75,
                 "safe_load": None, "wind_increase": 1.0, "concrete_density": 24.0}
SLAB_DEFAULTS = {"enabled": True, "t": 0.10, "mesh_d": 0.004, "mesh_s": 0.20, "bar": "DB12", "bar_n": 2, "bar_L": 1.0,
                 "isolation_joint": True, "subbase": 0.10}
DETAIL_KEYS = ("base_plate", "truss_joints", "piles", "slab")
SHAPES = ("hexagon", "square", "round", "I")


def pile_inputs(model: dict) -> tuple[dict, dict, dict]:
    c = model.get("connections") or {}
    p = copy.deepcopy(PILE_DEFAULTS)
    p.update({k: v for k, v in (c.get("piles") or {}).items() if k in p})
    s = copy.deepcopy(SLAB_DEFAULTS)
    s.update({k: v for k, v in (c.get("slab") or {}).items() if k in s})
    d = {k: True for k in DETAIL_KEYS}
    d.update({k: bool(v) for k, v in (c.get("details") or {}).items() if k in d})
    if p["shape"] not in SHAPES:
        raise ValueError(f"pile shape must be one of {', '.join(SHAPES)}")
    for k in ("size", "length", "spacing", "wind_increase", "concrete_density"):
        p[k] = float(p[k])
        if not p[k] > 0:
            raise ValueError(f"piles: {k} must be > 0")
    p["n"] = int(p["n"])
    if p["n"] not in PATTERNS:
        raise ValueError(f"piles per footing must be one of {sorted(PATTERNS)}")
    if p["safe_load"] in ("", None):
        p["safe_load"] = None
    else:
        p["safe_load"] = float(p["safe_load"])
        if not p["safe_load"] > 0:
            raise ValueError("piles: safe load must be > 0 (kN)")
    for k in ("t", "mesh_d", "mesh_s", "bar_L", "subbase"):
        s[k] = float(s[k])
        if not s[k] >= 0:
            raise ValueError(f"slab: {k} must be >= 0")
    s["bar_n"] = int(s["bar_n"])
    return p, s, d


PATTERNS = {
    1: [(0, 0)],
    2: [(-0.5, 0), (0.5, 0)],
    3: [(-0.5, -math.sqrt(3) / 6), (0.5, -math.sqrt(3) / 6), (0, math.sqrt(3) / 3)],
    4: [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)],
    5: [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5), (0, 0)],
    6: [(-1, -0.5), (0, -0.5), (1, -0.5), (-1, 0.5), (0, 0.5), (1, 0.5)],
}


def pile_layout(n: int, s: float) -> list[tuple[float, float]]:
    """Pile centres (m) about the footing centre for n piles at spacing s."""
    return [(x * s, y * s) for x, y in PATTERNS[n]]


def pedestal_at(model: dict, nid: str, density: float) -> tuple[float, float]:
    """(height m, weight kN) of the concrete pedestal between a steel column's base plate and the footing (the support node
    is under the plate, on top of the pedestal); (0, 0) without one."""
    ped = ((model.get("connections") or {}).get("base_plate") or {}).get("pedestal")
    if not ped:
        return 0.0, 0.0
    from .sections import MATERIALS
    mats = {**MATERIALS, **model.get("materials", {})}
    for e in model["elements"]:
        if nid in (e["i"], e["j"]) and "column" in (e.get("type"), e.get("role")):
            sec = model["sections"].get(e["section"], {})
            if mats.get(sec.get("material", ""), {}).get("kind") == "steel":
                h = float(ped.get("h") or 0.0)
                return h, float(ped["bx"]) * float(ped["by"]) * h * density
    return 0.0, 0.0


def at_footing_top(R, h: float, W: float = 0.0) -> np.ndarray:
    """Support reaction [Rx, Ry, Rz, Mx, My, Mz] at the top of a pedestal of height h, moved to the top of the footing, with
    the (factored) pedestal weight W added."""
    R = np.array(R[:6], dtype=float)
    R[3] -= h * R[1]
    R[4] += h * R[0]
    R[2] += W
    return R


def dead_factor(model: dict, factors: dict, default: float) -> float:
    """Factor of the dead load in a combination: also the factor of the footing's own weight."""
    dead = {c["id"] for c in model.get("load_cases", []) if c.get("type") in ("dead", "sdl")}
    return max((float(factors[c]) for c in factors if c in dead), default=default)


def service_combinations(model: dict) -> tuple[list[tuple[str, dict, bool]], list[str]]:
    """Service (allowable-load) combinations: the model's SLS combinations; when it has none, D + L and, for every wind
    case, D + W, D + 0.75 L + 0.75 W and 0.6 D + W; for every seismic case the same with 0.7 E (ASSUMED, ASCE 7 basic ASD
    form). Returns (id, factors, has_wind)."""
    from .steel_design import SLS_WORDS
    cases = {c["id"]: c for c in model.get("load_cases", [])}
    wind = {k for k, c in cases.items() if c.get("type") == "wind"}
    quake = {k for k, c in cases.items() if c.get("type") == "seismic"}
    out = []
    for c in model.get("combinations", []):
        text = f"{c['id']} {c.get('name', '')}".lower()
        if any(w in text for w in SLS_WORDS):
            f = {k: float(v) for k, v in c["factors"].items() if k in cases}
            out.append((c["id"], f, any(k in wind for k in f)))
    notes = []
    dead = [k for k, c in cases.items() if c.get("type") in ("dead", "sdl")]
    live = [k for k, c in cases.items() if c.get("type") in ("live", "roof_live")]
    if not out:
        out.append(("D+L", {**{k: 1.0 for k in dead}, **{k: 1.0 for k in live}}, False))
        notes.append("No service combination in the model: D + L used (ASSUMED).")
    if wind and not any(w for *_, w in out):
        for wk in sorted(wind):
            out.append((f"D+{wk}", {**{k: 1.0 for k in dead}, wk: 1.0}, True))
            out.append((f"D+0.75(L+{wk})", {**{k: 1.0 for k in dead}, **{k: 0.75 for k in live}, wk: 0.75}, True))
            out.append((f"0.6D+{wk}", {**{k: 0.6 for k in dead}, wk: 1.0}, True))
        notes.append("Wind service combinations D + W, D + 0.75 (L + W) and 0.6 D + W added for the pile loads (ASSUMED, ASCE 7 basic "
                     "allowable stress form); the model has no service combination with wind.")
    if quake and not any(k in quake for _, f, _w in out for k in f):
        for ek in sorted(quake):
            out.append((f"D+0.7{ek}", {**{k: 1.0 for k in dead}, ek: 0.7}, False))
            out.append((f"D+0.75(L+0.7{ek})", {**{k: 1.0 for k in dead}, **{k: 0.75 for k in live}, ek: 0.525}, False))
            out.append((f"0.6D+0.7{ek}", {**{k: 0.6 for k in dead}, ek: 0.7}, False))
        notes.append("Seismic service combinations D + 0.7 E, D + 0.75 (L + 0.7 E) and 0.6 D + 0.7 E added for the pile loads (ASSUMED, "
                     "ASCE 7 basic allowable stress form, E at strength level); no increase of the safe load.")
    return out, notes


def pile_checks(model: dict, results: dict) -> dict:
    p, slab, details = pile_inputs(model)
    from .wall_footing import on_wall_footings
    combos, notes = service_combinations(model)
    shared, wnote = on_wall_footings(model)                      # columns that stand on the footing of a wall: designed there
    notes += wnote
    layout = pile_layout(p["n"], p["spacing"])
    sx2 = sum(x * x for x, _ in layout) or math.inf
    sy2 = sum(y * y for _, y in layout) or math.inf
    out = []
    for s in model.get("supports", []):
        f = s.get("footing")
        if not f or s["node"] in shared:
            continue
        B, L, t = float(f["B"]), float(f["L"]), float(f["t"])
        W = B * L * t * p["concrete_density"]
        hp, Wp = pedestal_at(model, s["node"], p["concrete_density"])
        flags = []
        edge = min(B / 2 - max(abs(x) for x, _ in layout), L / 2 - max(abs(y) for _, y in layout))
        if edge < p["size"]:
            flags.append({"level": "warn", "text": f"pile centre to footing edge {edge * 1000:.0f} mm < pile size "
                          f"{p['size'] * 1000:.0f} mm: enlarge the footing or reduce the spacing"})
        if p["n"] > 1 and p["spacing"] < 2.5 * p["size"] - 1e-9:
            flags.append({"level": "warn", "text": f"pile spacing {p['spacing'] * 1000:.0f} mm < 2.5 x pile size"})
        rows, worst, least, loose = [], None, None, None
        for cid, fac, has_w in combos:
            R = None
            for c, k in fac.items():
                r = results["cases"].get(c, {}).get("reactions", {}).get(s["node"])
                if r is not None:
                    R = k * np.asarray(r, dtype=float) + (0 if R is None else R)
            if R is None:
                continue
            fd = dead_factor(model, fac, 1.0)                    # the footing's own weight is dead load too (0.6 D + W)
            R = at_footing_top(R, hp, fd * Wp)
            N = R[2] + fd * W                                    # downward on the pile cap (kN)
            Mx = -R[3] + t * R[1]                                # moment on the cap about its base (kN*m), footing.ts
            My = -R[4] - t * R[0]
            free = math.hypot(Mx if sy2 == math.inf else 0.0, My if sx2 == math.inf else 0.0)     # no pile lever arm
            if free > 0.01 and (loose is None or free > loose[0]):
                loose = (free, cid)
            loads = [N / p["n"] + My * x / sx2 - Mx * y / sy2 for x, y in layout]
            allow = p["safe_load"] * (p["wind_increase"] if has_w else 1.0) if p["safe_load"] else None
            row = {"combo": cid, "N": float(N), "Mx": float(Mx), "My": float(My), "loads": [float(v) for v in loads],
                   "max": float(max(loads)), "min": float(min(loads)), "allow": allow,
                   "ratio": float(max(loads) / allow) if allow else None}
            rows.append(row)
            if worst is None or (row["ratio"] or row["max"]) > (worst["ratio"] or worst["max"]):
                worst = row
            if least is None or row["min"] < least["min"]:
                least = row
        if least and least["min"] < 0:
            flags.append({"level": "warn", "text": f"pile in tension {least['min']:.1f} kN ({least['combo']}): the pile "
                          "tension capacity and its connection to the cap are not checked"})
        if loose:
            flags.append({"level": "warn", "text": f"{'one pile' if p['n'] == 1 else 'piles in one row'}: a moment of "
                          f"{loose[0]:.1f} kN*m ({loose[1]}) is not taken by the piles; tie beams must carry it (not checked)"})
        if p["safe_load"] is None:
            status, util = "not_checked", None
        else:
            util = worst["ratio"] if worst else 0.0
            status = "fail" if util > 1.0 + 1e-9 else "not_checked" if loose else "ok"
        out.append({"node": s["node"], "label": f.get("label") or s["node"], "footing": {"B": B, "L": L, "t": t},
                    "footing_weight": W, "pedestal": {"h": hp, "weight": Wp}, "status": status, "util": util, "governing": worst, "rows": rows,
                    "flags": flags})
    u = [i["util"] for i in out if i["util"] is not None]
    notes += [
        f"Piles: {p['n']} x {p['shape']} {p['size'] * 1000:.0f} mm, length {p['length']:g} m, spacing "
        f"{p['spacing'] * 1000:.0f} mm (INPUT). Rigid pile cap; footing weight B L t x {p['concrete_density']:g} kN/m3 "
        "added (with the dead load factor of the combination), and the pedestal under a steel column with its height in the "
        "lever arm of the horizontal reactions; soil above the footing and the slab are not added.",
        ("Safe load per pile " + (f"{p['safe_load']:g} kN (INPUT)" if p["safe_load"] else "NOT GIVEN: pile loads "
         "are shown but not checked") + (f"; increase {p['wind_increase']:g} for wind combinations (INPUT)."
                                          if p["wind_increase"] != 1 else ".")),
        "Pile capacity, settlement, group efficiency, negative skin friction and the pile cap (punching, bending) are "
        "not checked here.",
    ]
    return {"inputs": p, "layout": layout, "combinations": [c for c, *_ in combos], "footings": out, "notes": notes,
            "summary": {"n": len(out), "ok": sum(i["status"] == "ok" for i in out),
                        "fail": sum(i["status"] == "fail" for i in out),
                        "not_checked": sum(i["status"] == "not_checked" for i in out),
                        "max_util": max(u) if u else None,
                        "max_load": max((i["governing"]["max"] for i in out if i["governing"]), default=None)},
            "slab": slab, "details": details}


__all__ = ["pile_checks", "pile_inputs", "pile_layout", "service_combinations", "pedestal_at", "at_footing_top", "dead_factor",
           "PILE_DEFAULTS", "SLAB_DEFAULTS"]
