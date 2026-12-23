"""Solar panels (or any other added roof load) on an existing roof: the same model checked before and after.

What is done
  * The roof is found in the model: purlin lines of a one-way roof (warehouses, portal frames), the roof covering loads
    of a generated house roof (hips, valleys, sheds), exposed RC roof slabs, or the panel points of a generated truss.
  * The panels are one new dead load case ``PV`` (kg/m² of roof surface, along the slope), on the whole roof, on the
    side that faces one direction, or inside a rectangle in plan. A one-way roof hands it to the purlins, half the
    distance to the next line on each side, measured along the slope (ASSUMED one-way sheeting, as in wind.py).
  * ``PV`` takes the dead load factor in every combination. Where the dead load helps (its factor is 1.0 or less and a
    wind or seismic case is in the combination) the combination is kept without the panels as well, so the worse governs.
  * The frame is linear, so one analysis with the extra cases gives the state before and after. Steel members: every
    member checked again by steel_design. RC members and roof slabs: the real bars are not known, so the bars the
    program selects for the loads BEFORE the panels are taken as the existing bars (ASSUMED) and the new forces are
    compared with their capacity. Deflection: serviceability.py with the panels as dead load.
  * The largest uniform panel load is found by repeated full checks until the highest utilisation of the members that
    feel the panels (their weight or the extra wind on them) is 1.0, and confirmed with one more run. The extra wind is not scaled.

Not covered: the clamps and rails, the roof sheeting and its screws, connections, footings, and the real condition of
the building (corrosion, changes on site). Local wind pressure on the array is the user's input, none by default.
"""
from __future__ import annotations

import copy
import math
import re

import numpy as np
from fastapi import APIRouter
from fastapi.responses import Response

from .analysis import _r, analyze
from .api_util import api_errors
from .rc_design import GRADES, KGF_PER_KN, rc_design
from .rebar_draw import Fig
from .sections import MATERIALS
from .serviceability import deflection_checks
from .steel_design import SLS_WORDS, steel_design
from .wind import _geometry

router = APIRouter()

KG = 9.80665e-3                 # kN per kg
EXEMPT = 20.0                   # kg/m2, see BACKGROUND
SEARCH_MAX = 200.0              # kg/m2, end of the search for the allowable panel load
TOL = 1e-3
DEFAULTS = {"load": 15.0, "area": {"mode": "all"}, "exclude_live": False, "roof_live": None, "uplift": 0.0, "down": 0.0,
            "limits": None, "wind_factor": None}
SIDES = {"x+": np.array([1.0, 0.0]), "x-": np.array([-1.0, 0.0]), "y+": np.array([0.0, 1.0]), "y-": np.array([0.0, -1.0])}
PV, PV_LL, PV_UP, PV_DN = "PV", "PVLL", "PVU", "PVD"
BACKGROUND = ("Background, not legal advice: Ministerial Regulation No. 72 B.E. 2568 (2025) is reported to treat rooftop solar of up "
              "to 20 kg/m² as not a building modification, whatever the area, and to need a permit above that. Confirm it in the Royal Gazette text. "
              "The exemption is about the permit: it says nothing about whether this roof is strong enough.")
BACKGROUND_TH = ("ข้อมูลประกอบ ไม่ใช่คำแนะนำทางกฎหมาย: มีรายงานว่ากฎกระทรวง ฉบับที่ 72 (พ.ศ. 2568) ให้การติดตั้งแผงโซลาร์บนหลังคาที่มีน้ำหนักรวม"
                 "ไม่เกิน 20 กก./ตร.ม. ไม่ถือเป็นการดัดแปลงอาคาร โดยไม่จำกัดพื้นที่ และถ้าหนักกว่านั้นต้องขออนุญาต ต้องตรวจสอบกับข้อความในราชกิจจานุเบกษา ข้อยกเว้นนี้เป็นเรื่องใบอนุญาตเท่านั้น "
                 "ไม่ได้บอกว่าหลังคานี้แข็งแรงพอหรือไม่")


# ------------------------------------------------------------------------------------------------- the roof surface
def _xyz(model):
    return {n["id"]: np.array([n["x"], n["y"], n["z"]], dtype=float) for n in model["nodes"]}


def _interp(pts, x, k):
    for a, b in zip(pts[:-1], pts[1:]):
        if a[0] - 1e-12 <= x <= b[0] + 1e-12:
            t = 0.0 if b[0] - a[0] < 1e-12 else (x - a[0]) / (b[0] - a[0])
            return a[k] + t * (b[k] - a[k])
    return pts[-1][k] if x > pts[-1][0] else pts[0][k]


def _facing(d):
    """Side of the roof ("x+" ...) from a plan vector pointing down the slope."""
    if d is None:
        return None
    return max(SIDES, key=lambda s: float(SIDES[s] @ np.asarray(d[:2], dtype=float)))


def _strips(model, xyz) -> list[dict]:
    """One-way roof: half strips on both sides of every purlin line, [x along the member, sloped width, plan width]."""
    if not any(e["type"] == "beam" and e.get("role") == "purlin" for e in model["elements"]):
        return []
    g = _geometry(model, "auto", None)
    ui, vi = g["ui"], g["vi"]
    lines: dict[tuple, list] = {}
    for e in model["elements"]:
        a, b = xyz[e["i"]], xyz[e["j"]]
        long_top = str(e.get("group") or "").startswith("LT-") and e.get("role") == "chord"
        if not ((e["type"] == "beam" and e.get("role") in ("purlin", "eave")) or long_top):
            continue
        if abs(a[ui] - b[ui]) > TOL or abs(a[2] - b[2]) > TOL or abs(a[vi] - b[vi]) < 1e-6:
            continue
        lines.setdefault((round(float(a[ui]), 3), round(float(a[2]), 3)), []).append(e)
    key_of = {n: k for k, els in lines.items() for e in els for n in (e["i"], e["j"])}
    # two lines are neighbours when a rafter or a top chord joins them (webs are not on the roof surface)
    nb: dict[tuple, set] = {k: set() for k in lines}
    for e in model["elements"]:
        if e.get("role") in ("rafter", "chord") and not e.get("group"):
            ka, kb = key_of.get(e["i"]), key_of.get(e["j"])
            if ka and kb and ka != kb and abs(ka[0] - kb[0]) > TOL:
                nb[ka].add(kb)
                nb[kb].add(ka)
    # a line under the roof surface (eave strut, bottom chord of a long truss) only counts where nothing is above it
    out = []
    ev = np.eye(3)[vi]
    for k, els in lines.items():
        total = sum(abs(float(xyz[e["j"]][vi] - xyz[e["i"]][vi])) for e in els)
        ends = [float(xyz[n][vi]) for e in els for n in (e["i"], e["j"])]
        share = max(1, round(total / max(max(ends) - min(ends), 1e-9)))       # parallel members share the strip
        for kb in sorted(nb[k]):
            if any(o[0] == k[0] and o[1] > k[1] + TOL and kb in nb[o] for o in lines) or \
                    any(o[0] == kb[0] and o[1] > kb[1] + TOL and k in nb[o] for o in lines):
                continue
            du, dz = kb[0] - k[0], kb[1] - k[1]
            t_vec = du * np.eye(3)[ui] + np.array([0, 0, dz])
            nrm = np.cross(t_vec, ev)
            nrm = nrm / np.linalg.norm(nrm) * (1 if nrm[2] > 0 else -1)
            down = None if abs(dz) < 1e-6 else np.eye(3)[ui][:2] * (math.copysign(1.0, du) if dz < 0 else -math.copysign(1.0, du))
            half_s, half_p = math.hypot(du, dz) / 2 / share, abs(du) / 2 / share
            for e in els:
                out.append({"kind": "dist", "element": e["id"], "pts": [[0.0, half_s, half_p], [1.0, half_s, half_p]],
                            "L": float(np.linalg.norm(xyz[e["j"]] - xyz[e["i"]])), "normal": nrm, "facing": _facing(down),
                            "across": (ui, *sorted((k[0], k[0] + du / 2)))})
    return out


def _covering(model, xyz) -> list[dict]:
    """Generated house roof: the sloped areas behind its own "Roof covering" loads (hips, valleys and sheds included)."""
    gen = model.get("generator") or {}
    if gen.get("type") != "house":
        return []
    types = {c["id"]: c.get("type") for c in model["load_cases"]}
    cos = math.cos(math.radians(float(gen.get("roof_pitch") or 0.0)))
    sin = math.sqrt(1 - cos ** 2)
    q, word, kind, f = float(gen.get("roof_sdl") or 0.0), "Roof covering", "sdl", 1.0
    if q <= 0:
        q, word, kind, f = float(gen.get("roof_live_load") or 0.0), "Roof live", "live", 1.0 / cos      # plan area
    loads = [l for l in model["loads"] if types.get(l["case"]) == kind and str(l.get("label", "")).startswith(word)]
    if q <= 0 or not loads:
        return []
    els = {e["id"]: e for e in model["elements"]}
    at: dict[str, list] = {}
    for e in model["elements"]:
        if e.get("role") == "rafter":
            at.setdefault(e["i"], []).append(e["j"])
            at.setdefault(e["j"], []).append(e["i"])

    def downslope(e):
        t = xyz[e["j"]] - xyz[e["i"]]
        t = t[:2] / max(np.linalg.norm(t[:2]), 1e-9)
        for n in (e["i"], e["j"]):
            for m in at.get(n, []):
                d = xyz[m] - xyz[n]
                L = float(np.linalg.norm(d[:2]))
                if L > 1e-6 and abs(d[2]) > 1e-6 and abs(float(d[:2] @ t)) < 0.05 * L:
                    return d[:2] / L * (1 if d[2] < 0 else -1)
        return None

    def normal(d):
        return np.array([0, 0, 1.0]) if d is None else np.array([d[0] * sin, d[1] * sin, cos])
    lines = {}
    for l in loads:
        if l["kind"] == "dist" and l["element"] in els:
            lines[l["element"]] = downslope(els[l["element"]])
    for i, d in list(lines.items()):     # the corner pieces of a hip eave meet no rafter: they continue the next piece of the line
        if d is None:
            e = els[i]
            t = xyz[e["j"]] - xyz[e["i"]]
            for o, do in lines.items():
                f_, v = els[o], xyz[els[o]["j"]] - xyz[els[o]["i"]]
                if do is not None and {e["i"], e["j"]} & {f_["i"], f_["j"]} and np.linalg.norm(np.cross(t, v)) < 1e-6 * np.linalg.norm(t) * np.linalg.norm(v):
                    lines[i] = do
                    break
    out, faces = [], {}
    for l in loads:
        if l["kind"] != "dist" or l["element"] not in els:
            continue
        e = els[l["element"]]
        L = float(np.linalg.norm(xyz[e["j"]] - xyz[e["i"]]))
        d = lines[e["id"]]
        s = [[float(x) if l.get("relative") else float(x) / L, f * float(w) / q] for x, w in l["points"]]
        out.append({"kind": "dist", "element": e["id"], "pts": [[x, w, w * cos] for x, w in s], "L": L, "normal": normal(d),
                    "facing": _facing(d)})
        for n in (e["i"], e["j"]):
            if not any(np.allclose(o, d) for o in faces.get(n, []) if d is not None) and d is not None:
                faces.setdefault(n, []).append(d)
    seen: dict[str, int] = {}
    for l in loads:                      # the triangles beyond the purlin ends, lumped by the generator at their nodes
        if l["kind"] != "nodal" or l["node"] not in xyz:
            continue
        fs = faces.get(l["node"]) or [None]
        d = fs[seen.get(l["node"], 0) % len(fs)]
        seen[l["node"]] = seen.get(l["node"], 0) + 1
        A = f * -float(l["values"][2]) / q
        out.append({"kind": "nodal", "node": l["node"], "A": A, "Ap": A * cos, "normal": normal(d), "facing": _facing(d)})
    return out


def _panel_points(model, xyz) -> list[dict]:
    """Generated single truss or space truss: its roof load is lumped at the top chord nodes by tributary length."""
    gen = model.get("generator") or {}
    if gen.get("type") not in ("truss2d", "space_truss"):
        return []
    types = {c["id"]: c.get("type") for c in model["load_cases"]}
    kind, q = ("sdl", float(gen.get("sdl") or 0.0)) if gen.get("sdl") else ("live", float(gen.get("live_load") or 0.0))
    loads = [l for l in model["loads"] if l["kind"] == "nodal" and types.get(l["case"]) == kind and l["node"] in xyz]
    if q <= 0 or not loads:
        return []
    top = {l["node"] for l in loads}
    out = []
    for l in loads:
        n = l["node"]
        Ap = -float(l["values"][2]) / q
        halves = []
        for e in model["elements"]:
            if e.get("role") == "chord" and n in (e["i"], e["j"]):
                m = e["j"] if e["i"] == n else e["i"]
                if m in top:
                    d = xyz[m] - xyz[n]
                    halves.append((float(np.linalg.norm(d[:2])), d))
        if gen["type"] == "space_truss" or not halves:
            out.append({"kind": "nodal", "node": n, "A": Ap, "Ap": Ap, "normal": np.array([0, 0, 1.0]), "facing": None})
            continue
        tot = sum(h for h, _ in halves)
        for h, d in halves:
            u = d[:2] / h
            slope = d[2] / h
            nrm = np.array([-slope * u[0], -slope * u[1], 1.0])
            out.append({"kind": "nodal", "node": n, "A": Ap * h / tot * math.hypot(1, slope), "Ap": Ap * h / tot,
                        "normal": nrm / np.linalg.norm(nrm),
                        "facing": _facing(u if d[2] < 0 else -u) if abs(slope) > 1e-6 else None})
    return out


def _roof_slabs(model, xyz, pitched: bool) -> list[dict]:
    """RC roof slabs: the role "roof" of a house, otherwise horizontal panels with no other panel above them."""
    slabs = [s for s in model.get("slabs", []) if len(s.get("corners", [])) >= 3]
    house = (model.get("generator") or {}).get("type") == "house"
    if house:
        slabs = [s for s in slabs if s.get("role") == "roof"]
    elif pitched:
        return []
    box = {}
    for s in slabs:
        C = np.array([xyz[n] for n in s["corners"]])
        if np.ptp(C[:, 2]) < 0.02:
            box[s["id"]] = (C[:, 0].min(), C[:, 0].max(), C[:, 1].min(), C[:, 1].max(), C[:, 2].mean(), C)
    out = []
    for sid, (x0, x1, y0, y1, z, C) in box.items():
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if any(o[4] > z + 0.5 and o[0] - TOL <= cx <= o[1] + TOL and o[2] - TOL <= cy <= o[3] + TOL for o in box.values()):
            continue
        P, Q = C[:, 0], C[:, 1]
        A = 0.5 * abs(float(P @ np.roll(Q, -1) - Q @ np.roll(P, -1)))
        out.append({"kind": "slab", "slab": sid, "A": A, "Ap": A, "box": (x0, x1, y0, y1), "normal": np.array([0, 0, 1.0]), "facing": None})
    return out


def find_roof(model: dict) -> dict:
    """Patches of roof surface and the members, nodes or slabs that carry them."""
    xyz = _xyz(model)
    p = _covering(model, xyz)
    how = "house"
    if not p:
        p, how = _strips(model, xyz), "purlins"
    if not p:
        p, how = _panel_points(model, xyz), "panel points"
    slabs = _roof_slabs(model, xyz, bool(p))
    methods = ([how] if p else []) + (["slabs"] if slabs else [])
    p = p + slabs
    if not p:
        raise ValueError("no roof was found in this model. It needs purlins (members with the role 'purlin') joined by rafters or "
                         "top chords, RC roof slabs, or a roof made by the house or truss generator. Lattice vaults and domes are not covered")
    gen = model.get("generator") or {}
    if "slabs" in methods and len(methods) == 1:
        live = gen.get("flat_roof_live_load") if gen.get("type") == "house" else gen.get("roof_live_load")
    else:
        live = gen.get("roof_live_load") if gen.get("type") == "house" else gen.get("live_load")
    return {"patches": p, "methods": methods, "xyz": xyz, "area": sum(_area(q) for q in p), "plan_area": sum(_area(q, 2) for q in p),
            "live": None if live is None else float(live),
            "sides": [s for s in SIDES if any(q["facing"] == s for q in p)]}


def _area(q, k=1):
    if q["kind"] != "dist":
        return q["A"] if k == 1 else q["Ap"]
    return q["L"] * sum(0.5 * (a[k] + b[k]) * (b[0] - a[0]) for a, b in zip(q["pts"][:-1], q["pts"][1:]))


def select_area(roof: dict, model: dict, area: dict) -> list[dict]:
    """The patches (or parts of them) under the panels."""
    mode = area.get("mode") or "all"
    if mode == "all":
        return roof["patches"]
    if mode == "side":
        side = area.get("side")
        out = [q for q in roof["patches"] if q["facing"] == side]
        if not out:
            raise ValueError(f"no part of the roof slopes towards {side}. Sides in this model: {', '.join(roof['sides']) or 'none (flat roof)'}")
        return out
    if mode != "rect":
        raise ValueError(f"unknown area '{mode}': use all, side or rect")
    lim = {k: (float(area[k]) if area.get(k) not in (None, "") else d) for k, d in (("x0", -1e9), ("x1", 1e9), ("y0", -1e9), ("y1", 1e9))}
    x0, x1 = sorted((lim["x0"], lim["x1"]))
    y0, y1 = sorted((lim["y0"], lim["y1"]))
    xyz, els, out = roof["xyz"], {e["id"]: e for e in model["elements"]}, []
    lo, hi = (x0, y0), (x1, y1)
    for q in roof["patches"]:
        if q["kind"] == "slab":
            a0, a1, b0, b1 = q["box"]
            f = max(0.0, min(a1, x1) - max(a0, x0)) * max(0.0, min(b1, y1) - max(b0, y0)) / max((a1 - a0) * (b1 - b0), 1e-9)
            if f > 1e-6:
                out.append({**q, "A": q["A"] * f, "Ap": q["Ap"] * f, "part": f})
        elif q["kind"] == "nodal":
            x, y = xyz[q["node"]][:2]
            if x0 - TOL <= x <= x1 + TOL and y0 - TOL <= y <= y1 + TOL:
                out.append(q)
        else:
            e = els[q["element"]]
            a, b = xyz[e["i"]], xyz[e["j"]]
            t0, t1, f, across = 0.0, 1.0, 1.0, q.get("across")
            for ax in (0, 1):
                if q.get("across") and q["across"][0] == ax:            # part of the strip width inside the rectangle
                    u0, u1 = q["across"][1:]
                    across = (ax, max(u0, lo[ax]), min(u1, hi[ax]))
                    f = float(max(0.0, across[2] - across[1]) / max(u1 - u0, 1e-9))
                    continue
                d = b[ax] - a[ax]
                if abs(d) < 1e-9:
                    if not lo[ax] - TOL <= a[ax] <= hi[ax] + TOL:
                        f = 0.0
                    continue
                s0, s1 = sorted(((lo[ax] - a[ax]) / d, (hi[ax] - a[ax]) / d))
                t0, t1 = max(t0, s0), min(t1, s1)
            if f <= 1e-6 or t1 - t0 <= 1e-6:
                continue
            xs = [t0] + [p[0] for p in q["pts"] if t0 + 1e-9 < p[0] < t1 - 1e-9] + [t1]
            out.append({**q, **({"across": across} if across else {}), "pts": [[x, f * _interp(q["pts"], x, 1), f * _interp(q["pts"], x, 2)] for x in xs]})
    if not out:
        raise ValueError("the rectangle does not cover any part of the roof")
    return out


# ------------------------------------------------------------------------------------------------- loads and combinations
def remove_panels(model: dict) -> dict:
    """The model without the load cases and combinations a former run of this tool added."""
    ids = set((model.get("solar") or {}).get("cases") or [])
    m = copy.deepcopy(model)
    if not ids:
        return m
    m["load_cases"] = [c for c in m["load_cases"] if c["id"] not in ids]
    m["loads"] = [l for l in m["loads"] if l["case"] not in ids]
    m["combinations"] = [{**c, "factors": {k: v for k, v in c["factors"].items() if k not in ids}}
                         for c in m.get("combinations", []) if not c.get("solar_variant")]
    m["notes"] = [n for n in m.get("notes", []) if not n.startswith("Solar:")]
    m.pop("solar", None)
    return m


def _is_sls(c):
    text = f"{c['id']} {c.get('name', '')}".lower()
    return any(w in text for w in SLS_WORDS)


def add_panels(base: dict, params: dict, roof: dict | None = None) -> tuple[dict, dict]:
    """(model with the panel load cases and combinations, facts about them). ``base`` has no panels in it."""
    p = {**DEFAULTS, **{k: v for k, v in params.items() if k in DEFAULTS}}
    load = float(p["load"] or 0)
    if not load > 0:
        raise ValueError("the panel load must be larger than 0 kg/m²")
    up, dn = abs(float(p["uplift"] or 0)), abs(float(p["down"] or 0))
    if any(c["id"] in (PV, PV_LL, PV_UP, PV_DN) for c in base["load_cases"]):
        raise ValueError(f"the model already has a load case named {PV}, {PV_LL}, {PV_UP} or {PV_DN}: rename or delete it first")
    types = {c["id"]: c.get("type") for c in base["load_cases"]}
    roof = roof or find_roof(base)
    under = select_area(roof, base, p["area"] or {})
    live = p["roof_live"] if p["roof_live"] not in (None, "") else roof["live"]
    if p["exclude_live"] and not live:
        raise ValueError("enter the roof live load of the model (kg/m² of plan area) to leave it out under the panels")
    live = float(live or 0.0)
    m = copy.deepcopy(base)
    cases = [(PV, "Solar panels and rails", "sdl", load * KG, 1, None)]
    if p["exclude_live"]:
        cases.append((PV_LL, "Roof live load left out under the panels", "live", -live, 2, None))
    if up:
        cases.append((PV_UP, "Extra wind uplift on the panels (user value)", "wind", up * KG, 1, 1.0))
    if dn:
        cases.append((PV_DN, "Extra wind pressure on the panels (user value)", "wind", dn * KG, 1, -1.0))
    for cid, name, typ, q, k, sgn in cases:
        m["load_cases"].append({"id": cid, "name": name, "type": typ})
        for s in under:
            direction = [0, 0, -1] if sgn is None else [float(v) for v in sgn * s["normal"]]
            if s["kind"] == "dist":
                pts = [[float(x[0]), float(q * x[k])] for x in s["pts"]]
                m["loads"].append({"case": cid, "kind": "dist", "element": s["element"], "direction": direction, "points": pts,
                                   "relative": True, "label": f"{name}: {q / KG:.1f} kg/m² × {max(x[k] for x in s['pts']):.2f} m"})
            elif s["kind"] == "nodal":
                F = q * (s["A"] if k == 1 else s["Ap"])
                m["loads"].append({"case": cid, "kind": "nodal", "node": s["node"], "values": [float(F * v) for v in direction] + [0, 0, 0],
                                   "label": f"{name}: {q / KG:.1f} kg/m² × {s['A']:.2f} m²"})
            else:      # area loads act downwards; a partly covered slab carries the same total spread over the panel
                w = float(q * s.get("part", 1.0) * (1.0 if sgn is None else -sgn))
                m["loads"].append({"case": cid, "kind": "area", "slabs": [s["slab"]], "q": w, "label": f"{name}: {w / KG:.1f} kg/m² on the slab"})
    out, skipped, kept = [], [], []
    for c in m.get("combinations", []):
        fac = {k: float(v) for k, v in c["factors"].items()}
        dead = [fac[k] for t in ("sdl", "dead") for k in fac if types.get(k) == t and fac[k]]
        if not dead:
            skipped.append(c["id"])
            out.append(c)
            continue
        fd = dead[0]
        fl = next((fac[k] for k in fac if types.get(k) == "live"), 0.0)
        wind = next((fac[k] for k in fac if types.get(k) == "wind"), 0.0)
        lateral = wind or any(types.get(k) == "seismic" for k in fac)
        new = {**fac, PV: fd, **({PV_LL: fl} if p["exclude_live"] and fl else {})}
        out.append({**c, "factors": new})
        if lateral and fd <= 1.0 + 1e-9 and not _is_sls(c):
            out.append({**c, "id": f"{c['id']}-noPV", "name": f"{c.get('name', c['id'])} [panels taken off]", "factors": fac, "solar_variant": True})
            kept.append(c["id"])
        if wind and not _is_sls(c):
            for cid, on in ((PV_UP, up), (PV_DN, dn)):
                if on:
                    out.append({**c, "id": f"{c['id']}+{cid}", "name": f"{c.get('name', c['id'])} + {cid}", "factors": {**new, cid: abs(wind)},
                                "solar_variant": True})
    if not any(PV in c["factors"] and not _is_sls(c) for c in out):
        raise ValueError("the model has no ultimate load combination with a dead load, so the panels cannot be combined with the other loads")
    m["combinations"] = out
    if (up or dn) and not any(t == "wind" for t in types.values()):
        raise ValueError("the model has no wind case, so the extra wind on the panels has no combination to act in. Generate the wind loads first")
    area, plan = sum(_area(s) for s in under), sum(_area(s, 2) for s in under)
    info = {"load": load, "cases": [c[0] for c in cases], "area": area, "plan_area": plan, "roof_area": roof["area"], "methods": roof["methods"],
            "weight_kg": load * area, "weight_kN": load * KG * area, "live": live / KG if live else None, "uplift": up, "down": dn,
            "combos_without": kept, "combos_skipped": skipped, "n_parts": len(under)}
    m["solar"] = {"params": p, "cases": info["cases"], "area": round(area, 3), "weight_kg": round(info["weight_kg"], 1)}
    m["notes"] = m.get("notes", []) + [f"Solar: {load:g} kg/m² of panels on {area:.0f} m² of roof surface (load case {PV}, user value). Wind or seismic "
                                       "loads generated later rebuild their combinations: run Tools > Solar panels again after that."]
    info["_under"] = under
    return m, info


def _scaled(model: dict, k: float) -> dict:
    """The same model with the panel load times k (through the combination factors, the analysis stays valid)."""
    return {**model, "combinations": [{**c, "factors": {a: (v * k if a == PV else v) for a, v in c["factors"].items()}}
                                      for c in model["combinations"]]}


def _still(model: dict) -> dict:
    """The same model without the extra wind on the panels (the deflection check takes every wind case of the model on its own)."""
    off = (PV_UP, PV_DN)
    return {**model, "load_cases": [c for c in model["load_cases"] if c["id"] not in off],
            "combinations": [{**c, "factors": {a: v for a, v in c["factors"].items() if a not in off}} for c in model["combinations"]]}


# ------------------------------------------------------------------------------------------------- checks
class _Checker:
    """Strength of every member for a set of combinations; RC with the bars selected for the loads before the panels."""

    def __init__(self, base, res, code, rc_options, roof_slabs):
        mats = {**MATERIALS, **(base.get("materials") or {})}
        kind = {e["id"]: mats.get(base["sections"].get(e["section"], {}).get("material", ""), {}).get("kind") for e in base["elements"]}
        self.res, self.code, self.opt = res, code or None, dict(rc_options or {})
        self.steel_ids = {k for k, v in kind.items() if v == "steel"}
        self.rc_ids = {k for k, v in kind.items() if v == "concrete"}
        self.slab_ids = roof_slabs
        self.sec = {e["id"]: e["section"] for e in base["elements"]}
        self.fallback: set[str] = set()        # RC members where the new check needs more than flexure and shear
        self.rc0 = self._rc(base, self.rc_ids) if self.rc_ids else None
        self.slab0 = self._slab(base) if self.slab_ids else None
        self.steel_name = self.rc_name = ""

    def _sub(self, m, ids):
        return {**m, "elements": [e for e in m["elements"] if e["id"] in ids]}

    def _rc(self, m, ids, extra=None):
        return rc_design(self._sub(m, ids), {**self.opt, **(extra or {})}, self.res)

    def _slab(self, m):
        from .slab_design import slab_design
        return slab_design({**m, "slabs": [s if s["id"] in self.slab_ids else {**s, "role": "stair"} for s in m["slabs"]]}, None, self.res)

    def run(self, m, ids=None) -> dict:
        """{id: {"kind", "group", "util", "check", "combo", "status", "reason"}} for members and roof slab types."""
        out = {}
        st = self.steel_ids if ids is None else self.steel_ids & ids
        if st:
            d = steel_design(self._sub(m, st), self.code, self.res)
            self.steel_name = d["code_name"]
            for i, r in d["members"].items():
                g = r.get("governing") or {}
                out[i] = {"kind": "steel", "group": self.sec[i], "name": r["section"], "util": r.get("util"), "check": g.get("name", ""),
                          "combo": g.get("combo", ""), "reason": r.get("reason", "")}
        rc = self.rc_ids if ids is None else self.rc_ids & ids
        if rc:
            out.update(self._rc_rows(m, rc))
        if self.slab_ids and (ids is None or any(str(i).startswith("slab:") for i in ids)):
            out.update(self._slab_rows(m))
        return out

    def _rc_rows(self, m, ids):
        out, d = {}, self._rc(m, ids)
        self.rc_name = d["code_name"]
        cols: dict[tuple, set] = {}
        for i in ids:
            r0, r1 = self.rc0["members"][i], d["members"][i]
            row = {"kind": "rc", "group": self.sec[i], "name": r0["section"], "util": None, "check": "", "combo": "", "reason": ""}
            out[i] = row
            if r0["status"] == "not_covered":
                row["reason"] = r0["reason"]
                continue
            if r0["kind"] == "column":
                rb = r0["rebar"]
                cols.setdefault((rb["bars"].split("-", 1)[1], rb["nb"], rb["nh"]), set()).add(i)
                continue
            row.update(self._beam(i, r0, r1))
        for (bar, nb, nh), group in cols.items():      # the column bars stay: the same layout, checked for the new forces
            r = self._rc(m, group, {"column_bars": [bar], "column_layouts": [(nb, nh)]})
            for i in group:
                x, r0 = r["members"][i], self.rc0["members"][i]
                if x["status"] == "not_covered":
                    out[i]["reason"] = x["reason"]
                    continue
                cap0 = next(c["capacity"] for c in r0["checks"] if c["id"] == "shear")
                ck = [(c["ratio"], c) for c in x["checks"] if c["id"] in ("pm", "axial")]
                ck += [(c["demand"] / max(cap0, 1e-9), c) for c in x["checks"] if c["id"] == "shear"]
                u, c = max(ck, key=lambda t: t[0])
                out[i].update(util=u, check=c["name"], combo=c.get("combo") or "")
        return out

    def _beam(self, i, r0, r1):
        d0, d1, rb, prm = r0["demands"], r1.get("demands"), r0["rebar"], r0["params"]
        if d1 is None:
            return {"reason": r1.get("reason", "")}
        cap = {c["id"]: c for c in r0["checks"]}
        combo = {c["id"]: c.get("combo") for c in (r1.get("checks") or [])}
        rows = []
        for face, key in (("bottom", "Mpos"), ("top", "Mneg")):
            c = cap.get(f"flexure_{face}")
            phi = c["capacity"] if c else self._phi_mn(rb[f"{face}_As_cm2"], rb["d"], prm, i)
            rows.append((d1[key] / phi, f"Flexure, {'positive (bottom bars)' if face == 'bottom' else 'negative (top bars)'}", combo.get(f"flexure_{face}")))
        rows.append((d1["Vu"] / cap["shear"]["capacity"], "Shear", combo.get("shear")))
        t0, t1, v0 = d0["Tu"], d1["Tu"], max(d0["Vu"], 1e-9)
        if rb.get("torsion"):
            rt = t1 / max(t0, 1e-9)
            for cid, f in (("torsion", rt), ("torsion_long", rt), ("vt_section", max(rt, d1["Vu"] / v0))):
                if cid in cap:
                    rows.append((cap[cid]["ratio"] * f, cap[cid]["name"], combo.get(cid)))
        elif (r1.get("rebar") or {}).get("torsion"):
            self.fallback.add(i)
        u, name, cb = max(rows, key=lambda t: t[0])
        return {"util": float(u), "check": name, "combo": cb or ""}

    def _phi_mn(self, As, d, prm, i):
        a = self._width[i]
        T = As * prm["fy_ksc"]
        return max(0.9 * T * (d * 100 - T / (0.85 * prm["fc_ksc"] * a) / 2) / 100 / KGF_PER_KN, 1e-9)

    def set_widths(self, model):
        self._width = {e["id"]: float(model["sections"][e["section"]].get("b") or 0.2) * 100 for e in model["elements"] if e["id"] in self.rc_ids}

    def _slab_rows(self, m):
        d = self._slab(m)
        g0 = {g["name"]: g for g in self.slab0["groups"]}
        out = {}
        for g in d["groups"]:
            o = g0.get(g["name"])
            row = {"kind": "slab", "group": f"slab {g['name']}", "name": f"RC slab {g['S']:g} × {g['L']:g} m, t = {g['t'] * 1000:.0f} mm",
                   "util": None, "check": "", "combo": "", "reason": "", "slabs": g["members"]}
            out[f"slab:{g['name']}"] = row
            cap = {c["id"]: c["capacity"] for c in o["checks"]} if o else {}
            rows = []
            for c in g["checks"]:
                if c["id"].startswith(("flexure_", "shear_")):
                    k = cap.get(c["id"])
                    rows.append((c["demand"] / k if k else c["ratio"], c["name"], c.get("combo", "")))
            if rows:
                u, name, cb = max(rows, key=lambda t: t[0])
                row.update(util=float(u), check=name, combo=cb)
            else:
                row["reason"] = "no design moment"
        for x in d["not_covered"]:
            out[f"slab:{x['id']}"] = {"kind": "slab", "group": f"slab {x['id']}", "name": x["label"], "util": None, "check": "", "combo": "",
                                      "reason": x["reason"], "slabs": [x["id"]]}
        return out


def _defl(model, res, p):
    d = deflection_checks(model, res, p.get("limits") or None, None if p.get("wind_factor") in (None, "") else float(p["wind_factor"]))
    out = {}
    for it in d["items"]:
        out[tuple(sorted(it["elements"]))] = it
    return out


def _with_sls(m: dict, base: dict) -> dict:
    """Give the total deflection check its own D + L (+ panels) combination when the model has none."""
    if any(_is_sls(c) for c in m["combinations"]):
        return m
    f = {c["id"]: 1.0 for c in base["load_cases"] if c.get("type") in ("dead", "sdl", "live")}
    f.update({c["id"]: 1.0 for c in m["load_cases"] if c["id"] in (PV, PV_LL)})
    return {**m, "combinations": m["combinations"] + [{"id": "SLS-DL", "name": "D + L (service, added for the check)", "factors": f}]}


def _status(b, a, eps=1e-6):
    if a is None or b is None:
        return "not_checked"
    if b > 1 + eps:
        return "over_before"
    return "fails_with_panels" if a > 1 + eps else "ok"


def _worst(states):
    return next((s for s in ("fails_with_panels", "over_before", "ok") if s in states), "not_checked")


def _search(g, hi_max: float, k0: float, u0: float, tol=0.002):
    """Largest k with g(k) <= 1 (g grows with k). Returns (k or None when it is above hi_max, g(k), number of runs)."""
    n = 0
    lo, glo = 0.0, u0
    hi, ghi = None, None
    k = max(k0, 1e-3)
    while hi is None:
        v = g(k)
        n += 1
        if v > 1:
            hi, ghi = k, v
        else:
            lo, glo = k, v
            if k >= hi_max - 1e-9:
                return None, v, n
            # aim a little past the straight-line crossing
            slope = (v - u0) / k
            k = min(hi_max, max(1.3 * k, 1.05 * (1 - u0) / slope if slope > 1e-9 else 4 * k))
    for _ in range(30):
        if 1 - glo <= tol:
            break
        k = lo + (hi - lo) * min(max((1 - 0.3 * tol - glo) / (ghi - glo), 0.02), 0.98)
        v = g(k)
        n += 1
        if v > 1:
            hi, ghi = k, v
        else:
            lo, glo = k, v
        if hi - lo < 1e-4 * hi_max:
            break
    return lo, glo, n


def _largest(g, hi_max: float, k0: float, u0: float, u1: float):
    """Largest k with g(k) <= 1 for a convex g: g(0) = u0 may be above 1 when the wind on the panels needs their weight to hold the roof
    down. u1 = g(k0) is known. Returns (k: None above hi_max, 0.0 when no weight works; number of runs; "fails" | "needs_weight" | None)."""
    if u0 <= 1 + 1e-6:
        k, _, n = _search(g, hi_max, k0, u0)
        return k, n, None
    n, start, us = 0, k0, u1
    if us > 1 + 1e-6:                                          # the lowest point by golden section, until a value of 1.0 or less is met
        a, b, r = 0.0, hi_max, (math.sqrt(5) - 1) / 2
        x1, x2 = b - r * (b - a), a + r * (b - a)
        f1, f2 = g(x1), g(x2)
        n = 2
        while min(f1, f2) > 1 and n < 14:
            if f1 < f2:
                b, x2, f2 = x2, x1, f1
                x1 = b - r * (b - a)
                f1 = g(x1)
            else:
                a, x1, f1 = x1, x2, f2
                x2 = a + r * (b - a)
                f2 = g(x2)
            n += 1
        start, us = (x1, f1) if f1 < f2 else (x2, f2)
        if us > 1:
            return 0.0, n, "fails"
    if start >= hi_max - 1e-9:
        return None, n, "needs_weight"
    k, _, n2 = _search(lambda t: g(start + t), hi_max - start, min(0.5 * start, hi_max - start), us)
    return (None if k is None else start + k), n + n2, "needs_weight"


def _where(model, xyz, nid):
    gr = model.get("grid") or {}
    x, y, _ = xyz[nid]
    f = lambda ax, v: next((a["name"] for a in gr.get(ax, []) if abs(a["pos"] - v) < 0.01), None)  # noqa: E731
    a, b = f("x", x), f("y", y)
    return f"{a}/{b}" if a and b else f"({x:.2f}, {y:.2f})"


def run_solar(model: dict, params: dict | None = None, steel_code: str | None = None, rc_options: dict | None = None) -> dict:
    p = {**DEFAULTS, **{k: v for k, v in (params or {}).items() if k in DEFAULTS}}
    base = remove_panels(model)
    roof = find_roof(base)
    m, info = add_panels(base, p, roof)
    if rc_options:
        for k in ("main_grade", "tie_grade"):
            if k in rc_options and rc_options[k] not in GRADES:
                raise ValueError(f"unknown rebar grade {rc_options[k]!r}")
    res = analyze(m)
    if not res["ok"]:
        raise ValueError("the analysis of this model reports errors, so it cannot be checked: " +
                         "; ".join(w["message"] for w in res["warnings"] if w["level"] == "error")[:300])
    xyz = roof["xyz"]
    under = info.pop("_under")
    roof_slabs = {q["slab"] for q in roof["patches"] if q["kind"] == "slab"}
    chk = _Checker(base, res, steel_code, rc_options, roof_slabs)
    chk.set_widths(base)
    before, after = chk.run(base), chk.run(m)
    torsion = sorted(chk.fallback)           # the search below tries heavier panels and may add more
    # ---- strength table, one row per section (or slab type)
    groups: dict[tuple, dict] = {}
    for i, a in after.items():
        b = before[i]
        g = groups.setdefault((a["kind"], a["group"]), {"kind": a["kind"], "group": a["group"], "name": a["name"], "n": 0, "not_checked": 0,
                                                       "before": None, "after": None, "increase": 0.0, "increase_at": None, "reason": ""})
        g["n"] += 1
        g.setdefault("states", set()).add(_status(b["util"], a["util"]))
        if a["util"] is None or b["util"] is None:
            g["not_checked"] += 1
            g["reason"] = g["reason"] or a["reason"] or b["reason"]
            continue
        for key, r in (("before", b), ("after", a)):
            if g[key] is None or r["util"] > g[key]["util"]:
                g[key] = {"id": i, "util": r["util"], "check": r["check"], "combo": r["combo"], **({"slabs": r["slabs"]} if "slabs" in r else {})}
        if a["util"] - b["util"] > g["increase"]:
            g["increase"], g["increase_at"] = a["util"] - b["util"], i
    rows = []
    for g in groups.values():
        g["status"] = _worst(g.pop("states"))
        rows.append(g)
    order = {"fails_with_panels": 0, "over_before": 1, "ok": 2, "not_checked": 3}
    rows.sort(key=lambda g: (order[g["status"]], -(g["after"]["util"] if g["after"] else 0)))
    # ---- deflection
    bs, ms = _with_sls(base, base), _with_sls(m, base)
    d0, d1 = _defl(bs, res, p), _defl(ms, res, p)
    dg: dict[str, dict] = {}
    for key, a in d1.items():
        b = d0.get(key)
        if b is None:
            continue
        name = {"drift": "Column drift", "truss": "Truss deflection"}.get(a["kind"], f"{a['role']} deflection" + (" (cantilever)" if a["kind"] == "cantilever" else ""))
        g = dg.setdefault(name, {"kind": "deflection", "group": name, "name": name[0].upper() + name[1:], "n": 0, "not_checked": 0, "before": None,
                                 "after": None, "increase": 0.0, "increase_at": None, "reason": ""})
        g["n"] += 1
        g.setdefault("states", set()).add(_status(b["util"], a["util"]))
        for k_, r in (("before", b), ("after", a)):
            if g[k_] is None or r["util"] > g[k_]["util"]:
                g[k_] = {"id": r["elements"][len(r["elements"]) // 2], "util": r["util"], "combo": r["combo"], "elements": r["elements"],
                         "check": f"{r['delta'] * 1000:.1f} mm of {r['allow'] * 1000:.1f} mm ({r['limit']})"}
        if a["util"] - b["util"] > g["increase"]:
            g["increase"], g["increase_at"] = a["util"] - b["util"], a["elements"][0]
    drows = []
    for g in dg.values():
        g["status"] = _worst(g.pop("states"))
        drows.append(g)
    drows.sort(key=lambda g: (order[g["status"]], -g["after"]["util"]))

    # ---- largest uniform panel load on the same area
    kmax = max(SEARCH_MAX / info["load"], 1.0)
    # three states: bare = no panels and no extra wind on them, zero = the extra wind alone, top = the heaviest panels of the search.
    # A member feels the panels when their weight or their wind raises its ratio; the extra uplift counts in full at every weight.
    zero, top = chk.run(_scaled(m, 0.0)), chk.run(_scaled(m, kmax))
    bare = chk.run(_still(_scaled(m, 0.0))) if up_dn(info) else zero
    raised = lambda new, old, i: old[i]["util"] is not None and (new[i]["util"] is None or new[i]["util"] > old[i]["util"] + 0.002)   # noqa: E731
    felt = {i for i in top if raised(top, bare, i) or raised(zero, bare, i)}
    over0 = sorted((i for i in felt if bare[i]["util"] > 1 + 1e-6), key=lambda i: -bare[i]["util"])
    dz, dt = _defl(_scaled(ms, 0.0), res, p), _defl(_scaled(ms, kmax), res, p)
    db = _defl(_still(_scaled(ms, 0.0)), res, p) if up_dn(info) else dz
    dfelt = {k for k in dt if max(dt[k]["util"], dz[k]["util"]) > db[k]["util"] + 0.002}
    dover = {k for k in dfelt if db[k]["util"] > 1 + 1e-6}
    q0 = info["load"]

    def largest(ids, keys):
        """Panel load at which the first of these members (deflection spans) reaches 1.0; None = not reached in the search."""
        top_of = lambda run: max((9.99 if run[i]["util"] is None else run[i]["util"] for i in ids), default=0.0)  # noqa: E731
        sag = lambda d: max((d[k]["util"] for k in keys), default=0.0)  # noqa: E731
        o = {"strength": None, "deflection": None, "wind": None}
        if ids:
            k, n, how = _largest(lambda k: top_of(chk.run(_scaled(m, k), ids)), kmax, 1.0, top_of(zero), top_of(after))
            o["strength"], o["wind"] = None if k is None else k * q0, how
            if k or how == "fails":          # confirm with a complete run at that load (at the entered load when no weight works)
                full = chk.run(_scaled(m, k)) if k else after
                i = max((i for i in ids if full[i]["util"] is not None), key=lambda i: full[i]["util"])
                o["check"] = {"util": full[i]["util"], "id": i, "group": full[i]["group"], "check": full[i]["check"], "combo": full[i]["combo"], "runs": n + 3}
        if keys:
            k, _, how = _largest(lambda k: sag(_defl(_scaled(ms, k), res, p)), kmax, 1.0, sag(dz), sag(d1))
            o["deflection"] = None if k is None else k * q0
            o["wind"] = "fails" if "fails" in (how, o["wind"]) else how or o["wind"]
        cand = [v for v in (o["strength"], o["deflection"]) if v is not None]
        o["value"] = min(cand) if cand else None
        o["governs"] = None if not cand else ("strength" if o["strength"] is not None and o["strength"] <= o["value"] + 1e-9 else "deflection")
        return o
    allow = {"searched_to": kmax * q0, "already_over": over0[:20], "n_already_over": len(over0) + len(dover), "wind": None, "others": None}
    if over0 or dover:                       # no reserve: also give the answer for the members that are fine today
        allow.update(strength=0.0 if over0 else None, deflection=0.0 if dover else None, value=0.0, governs="strength" if over0 else "deflection",
                     others=largest(felt - set(over0), dfelt - dover))
    else:
        allow.update(largest(felt, dfelt))

    # ---- reactions (service, D + L) and the panel case on its own
    svc = [c["id"] for c in base["load_cases"] if c.get("type") in ("dead", "sdl", "live")]
    react = []
    for s in m.get("supports", []):
        n = s["node"]
        if s.get("lateral") or n not in xyz:
            continue
        z = lambda c: res["cases"].get(c, {}).get("reactions", {}).get(n, [0] * 6)[2]  # noqa: E731
        b, a = sum(z(c) for c in svc), z(PV)
        extra = z(PV_LL) if PV_LL in info["cases"] else 0.0
        react.append({"node": n, "at": _where(base, xyz, n), "before": b, "panels": a, "live_removed": extra, "after": b + a + extra,
                      "increase": (a / b if b > 1e-6 else None),
                      **{k_: z(c) for k_, c in (("wind_up", PV_UP), ("wind_down", PV_DN)) if c in info["cases"]}})
    react.sort(key=lambda r: -r["panels"])
    eq = res["cases"][PV]["equilibrium"]
    info["reaction_total"] = sum(r["panels"] for r in react)
    info["equilibrium_ok"] = bool(eq["ok"])

    mx = lambda run: max(((r["util"], i) for i, r in run.items() if r["util"] is not None), default=(None, None))  # noqa: E731
    ub, ua = mx(before), mx(after)
    n_fail = sum(1 for i, r in after.items() if r["util"] is not None and r["util"] > 1 + 1e-6 and before[i]["util"] is not None and before[i]["util"] <= 1 + 1e-6)
    n_over = sum(1 for r in before.values() if r["util"] is not None and r["util"] > 1 + 1e-6)
    nc = [i for i, r in after.items() if r["util"] is None]
    d_fail = [g["group"] for g in drows if g["status"] == "fails_with_panels"]
    warn = []
    if info["load"] > EXEMPT:
        warn.append(f"{info['load']:g} kg/m² is over the 20 kg/m² of the reported permit exemption (see the background note): ask the local authority about a permit.")
    if n_over:
        warn.append(f"{n_over} member(s) or slab type(s) are over 1.0 already before the panels. Check the model against the real building first.")
    if nc:
        why = sorted({after[i]["reason"] or before[i]["reason"] for i in nc})
        warn.append(f"{len(nc)} member(s) or slab type(s) are NOT CHECKED: {'; '.join(why)[:300]}. The allowable panel load does not cover them.")
    if torsion:
        warn.append(f"{len(torsion)} RC beam(s) pass the torsion threshold with the panels ({', '.join(torsion[:8])}{' …' if len(torsion) > 8 else ''}); "
                    "torsion was not in the assumed bars: check them in the RC design.")
    if chk.fallback:
        warn.append(f"The largest panel load does not include torsion in {len(chk.fallback)} RC beam(s) that only pass the torsion threshold with panels on the roof.")
    how = (allow["others"] or allow)["wind"]
    if how == "fails":
        warn.append("The extra wind on the panels puts members or spans over 1.0 whatever the panels weigh, so the largest panel load is given as 0. "
                    "Strengthen the roof or reduce the uplift.")
    elif how == "needs_weight":
        warn.append("The largest panel load counts on the weight of the panels against the extra uplift: much lighter panels with the same uplift put members over 1.0. "
                    "Check again with the real weight.")
    if any(c.get("type") == "seismic" for c in base["load_cases"]):
        dead = sum(
            r_[2] for c in base["load_cases"] if c.get("type") in ("dead", "sdl") or c.get("self_weight")
            for r_ in res["cases"].get(c["id"], {}).get("reactions", {}).values())
        warn.append(f"The seismic cases were made without the panels: {info['weight_kN']:.1f} kN of panels adds {100 * info['weight_kN'] / dead if dead > 0 else 0:.0f} % to the dead load "
                    f"of {dead:.0f} kN, and more than that to the force at the roof. Add the panels to the model, make the seismic loads again and repeat this check.")
    part = [s_["part"] for s_ in under if s_["kind"] == "slab" and s_.get("part", 1.0) < 1 - 1e-6]
    if part:
        warn.append(f"{len(part)} roof slab(s) are only partly covered: the panel weight is spread over the whole slab (ASSUMED). A strip of panels at midspan bends the "
                    f"slab up to {2 - min(part):.1f} times as much as that. Cover the whole slab in the input to be on the safe side.")
    if info["combos_skipped"]:
        warn.append(f"No dead load in {', '.join(info['combos_skipped'])}: the panels are not in these combinations.")
    notes = [
        f"Panel load {info['load']:g} kg/m² of roof surface is the user's value (panels, rails, clamps and any ballast). Take it from the supplier's data sheet.",
        {"purlins": "ASSUMED load path: the sheeting spans one way and hands the panels to the purlins, half the distance to the next purlin on each side, measured along the slope.",
         "house": "Load path of the generated house roof: the panels go to the purlins in the same bands as the roof covering; the triangles at hips and valleys go to the nearest purlin end.",
         "panel points": "The panels are lumped at the top chord panel points by tributary length, like the generated roof load.",
         "slabs": "The panels are a uniform load on the roof slabs. Feet or ballast blocks give point loads: check them separately."}[info["methods"][0]],
        "The panels take the dead load factor in every combination." + (
            f" Combinations where the dead load helps ({', '.join(info['combos_without'][:6])}{' …' if len(info['combos_without']) > 6 else ''}) are checked with and without the panels."
            if info["combos_without"] else ""),
        ("The roof live load under the panels is left out (your choice): nobody walks or stores there once they are fixed. Keep it if maintenance crews step between the panels."
         if p["exclude_live"] else "The roof live load stays on the whole roof, also under the panels (conservative, for access during installation and maintenance)."),
        ("Extra wind on the panels as entered, normal to the roof, added to every wind combination. Deflection takes it alone, not together with the building wind."
         if up_dn(info) else "ASSUMED: panels parallel to the roof and close to it take no wind of their own beyond the wind already on the roof. Tilted panels need the extra wind entered."),
    ]
    if chk.rc_ids or chk.slab_ids:
        notes.append("RC: the real bars are unknown. The bars this program selects for the loads before the panels are taken as the existing bars (ASSUMED). "
                     "Compare them with the as-built drawings before using the RC results.")
    notes += ["Not checked: clamps, rails, roof sheeting and its screws, connections, anchors and footings (use the added support loads, the extra uplift included) and the condition of the existing building.",
              "A deflection limit is a comfort and drainage limit, not a strength limit.", BACKGROUND]
    m["solar"]["params"] = p
    return {"model": m, "info": info, "roof": _roof_summary(roof), "code": {"steel": chk.steel_name, "rc": chk.rc_name},
            "summary": {"max_before": ub[0], "max_before_at": ub[1], "max_after": ua[0], "max_after_at": ua[1], "n_checked": sum(1 for r in after.values() if r["util"] is not None),
                        "n_fail": n_fail, "n_over_before": n_over, "n_not_checked": len(nc), "deflection_fail": d_fail,
                        "ok": not n_fail and not n_over and not d_fail and not nc and not torsion},
            "groups": rows, "deflection": drows, "allowable": allow, "reactions": react,
            "members": {i: {"kind": a["kind"], "group": a["group"], "before": before[i]["util"], "after": a["util"], "check": a["check"], "combo": a["combo"],
                            "status": _status(before[i]["util"], a["util"]), "reason": a["reason"]} for i, a in after.items()},
            "warnings": warn, "notes": notes, "figure": plan_figure(base, roof, under).svg(520, 330)}


def up_dn(info):
    return bool(info["uplift"] or info["down"])


def _roof_summary(roof):
    return {"area": roof["area"], "plan_area": roof["plan_area"], "methods": roof["methods"], "sides": roof["sides"],
            "live": roof["live"] / KG if roof["live"] else None}


FIG_TITLE = "Roof plan: panel area"


def plan_figure(model, roof, under) -> Fig:
    """Roof plan with the part under the panels."""
    F = Fig(FIG_TITLE)
    xyz, els = roof["xyz"], {e["id"]: e for e in model["elements"]}
    blue, pale = "#2563a8", "#cfe3f7"
    xs, ys, over = [], [], []
    for q in under:
        if q["kind"] == "slab":
            x0, x1, y0, y1 = q["box"]
            F.rect(x0, y0, x1, y1, w=0.5, color=blue, fill=pale)
        elif q["kind"] == "dist":
            e = els[q["element"]]
            a, b = xyz[e["i"]], xyz[e["j"]]
            p0, p1 = a + (b - a) * q["pts"][0][0], a + (b - a) * q["pts"][-1][0]
            if q.get("across"):
                ax, u0, u1 = q["across"]
                c = [(u0, p0[1 - ax]), (u1, p0[1 - ax]), (u1, p1[1 - ax]), (u0, p1[1 - ax])]
                F.poly([(u, v) if ax == 0 else (v, u) for u, v in c], w=0.2, color=pale, fill=pale)
            else:
                over.append((p0[0], p0[1], p1[0], p1[1]))
        else:
            x, y = xyz[q["node"]][:2]
            F.dot(x, y, 5, color=blue)
    for q in roof["patches"]:
        if q["kind"] == "dist":
            e = els[q["element"]]
            a, b = xyz[e["i"]], xyz[e["j"]]
            F.line(a[0], a[1], b[0], b[1], w=0.6, color="#666666")
            xs += [a[0], b[0]]
            ys += [a[1], b[1]]
        elif q["kind"] == "slab":
            x0, x1, y0, y1 = q["box"]
            F.rect(x0, y0, x1, y1, w=0.5, color="#666666")
            xs += [x0, x1]
            ys += [y0, y1]
        else:
            xs.append(xyz[q["node"]][0])
            ys.append(xyz[q["node"]][1])
    for x0, y0, x1, y1 in over:
        F.line(x0, y0, x1, y1, w=2.2, color=blue)
    X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
    off = 0.06 * max(X1 - X0, Y1 - Y0, 1.0)
    g = model.get("grid") or {}
    for a in g.get("x", []):
        if X0 - off <= a["pos"] <= X1 + off:
            F.line(a["pos"], Y0 - off, a["pos"], Y1 + off / 2, w=0.3, color="#999999", dash=(6, 3))
            F.text(a["pos"], Y0 - 1.6 * off, a["name"], size=8, bold=True)
    for a in g.get("y", []):
        if Y0 - off <= a["pos"] <= Y1 + off and Y1 - Y0 > 1e-6:
            F.line(X0 - off, a["pos"], X1 + off / 2, a["pos"], w=0.3, color="#999999", dash=(6, 3))
            F.text(X0 - 1.6 * off, a["pos"], a["name"], size=8, bold=True, dy_pt=3)
    return F


# ------------------------------------------------------------------------------------------------- Thai sheet
CHECK_TH = {"fails_with_panels": "ไม่ผ่านเมื่อติดแผง", "over_before": "เกินอยู่ก่อนแล้ว", "ok": "ผ่าน", "not_checked": "ไม่ได้ตรวจ"}
METHOD_TH = {"purlins": "แปรับน้ำหนักจากแผ่นหลังคาทางเดียว ครึ่งระยะถึงแปข้างเคียงแต่ละด้าน วัดตามความลาด (สมมติ)",
             "house": "แปรับน้ำหนักในแถบเดียวกับวัสดุมุงของตัวสร้างบ้าน ส่วนสามเหลี่ยมที่ตะเข้ลงปลายแปที่ใกล้ที่สุด",
             "panel points": "ลงที่จุดต่อคอร์ดบนตามความยาวรับน้ำหนัก", "slabs": "น้ำหนักแผ่สม่ำเสมอบนพื้นหลังคา คสล."}
DEFL_TH = {"Column drift": "การเซของเสา", "Truss deflection": "การแอ่นของโครงถัก"}


def solar_sheet(r: dict, info: dict | None = None) -> str:
    from .calcsheet import ROLE_TH, th
    from .report_i18n import check_name_th
    from .tool_sheet import KG as KGF, ToolSheet, bar, esc, f, fr, grid_table, mark, row, rows
    i, a, s = r["info"], r["allowable"], r["summary"]
    p = r["model"]["solar"]["params"]
    ar = p["area"] or {}
    where = {"all": "ทั้งหลังคา", "side": f"ด้านที่ลาดไปทาง {str(ar.get('side'))[::-1].upper()}",
             "rect": "ในกรอบ " + ", ".join(f"{k} = {ar[k]:g} ม." for k in ("x0", "x1", "y0", "y1") if ar.get(k) not in (None, ""))}[ar.get("mode") or "all"]
    S = ToolSheet("ตรวจหลังคาเดิมก่อนติดตั้งแผงโซลาร์", info)
    lim = lambda o, k="value": "มากกว่า " + f(a["searched_to"], 0) if o[k] is None else f(o[k], 1)  # noqa: E731

    def why(o):
        t = f"จากกำลัง {lim(o, 'strength')} จากการแอ่นตัว {lim(o, 'deflection')} กก./ตร.ม."
        c = o.get("check")
        return t + (f" ตรวจซ้ำที่ค่าจากกำลัง: {c['util']:.3f} ({esc(c['group'])}, {esc(c['combo'])})" if c else "")
    good = s["ok"]
    body = (bar("1. น้ำหนักแผงและพื้นที่ติดตั้ง")
            + rows(row("น้ำหนักแผงรวมรางและอุปกรณ์จับยึด (ค่าที่ป้อน)", "w", f(i["load"], 1), "กก./ตร.ม.", "in"),
                   row("พื้นที่ติดตั้ง", "", esc(where), "", "in"),
                   row("พื้นที่ผิวหลังคาทั้งหมด (วัดตามความลาด)", "", f(i["roof_area"], 1), "ตร.ม."),
                   row("พื้นที่ผิวหลังคาใต้แผง (วัดตามความลาด)", "A", f(i["area"], 1), "ตร.ม."),
                   row("น้ำหนักเพิ่มรวม", "W = w A", f(i["weight_kg"], 0), "กก."),
                   row("ผลรวมแรงปฏิกิริยาจากแผง (ตรวจสมดุล)", "ΣR", f(i["reaction_total"] * KGF, 0), "กก.", "fem",
                       ok=abs(i["reaction_total"] - i["weight_kN"]) <= 0.005 * i["weight_kN"] + 0.01),
                   row("น้ำหนักบรรทุกจรหลังคาใต้แผง", "", "ไม่คิด" if p["exclude_live"] else "คิดเต็ม", "", "in"),
                   row("แรงลมเพิ่มบนแผง ยกขึ้น / กดลง", "", f"{f(i['uplift'], 1)} / {f(i['down'], 1)}", "กก./ตร.ม.", "in",
                       note="" if up_dn(i) else "สมมติว่าแผงวางขนานและชิดหลังคา จึงไม่มีแรงลมเพิ่มจากแรงลมบนหลังคาเดิม"))
            + f'<p class="small">การถ่ายน้ำหนัก: {esc("; ".join(METHOD_TH[x] for x in i["methods"]))}</p>'
            + f'<div class="fig">{r["figure"].replace(FIG_TITLE, "ผังหลังคา: สีฟ้าคือพื้นที่ใต้แผง")}</div>'
            + bar("2. สรุปผล")
            + rows(row("อัตราส่วนกำลังสูงสุด ก่อนติดแผง", "", fr(s["max_before"]), "", "fem", ok=(s["max_before"] or 0) <= 1),
                   row("อัตราส่วนกำลังสูงสุด หลังติดแผง", "", fr(s["max_after"]), "", "fem", ok=(s["max_after"] or 0) <= 1),
                   row("จำนวนชิ้นส่วนที่ไม่ผ่านเพราะแผง", "", str(s["n_fail"]), "ชิ้น", ok=s["n_fail"] == 0),
                   *([row("อัตราส่วนการแอ่นตัวสูงสุดต่อเกณฑ์ ก่อน / หลัง", "", " / ".join(f(max(g[k]["util"] for g in r["deflection"])) for k in ("before", "after")), "", "fem",
                          ok=not any(g["status"] != "ok" for g in r["deflection"]))] if r["deflection"] else []),
                   row("น้ำหนักแผงสม่ำเสมอมากที่สุดที่รับได้บนพื้นที่เดียวกัน", "w,max", lim(a), "กก./ตร.ม.",
                       note=f"มี {a['n_already_over']} รายการที่เกิน 1.0 อยู่แล้วและรับน้ำหนักจากแผงเพิ่ม" if a["others"] else why(a)),
                   *([row("ถ้าแก้ไขรายการที่เกินอยู่แล้วก่อน: ค่าจากชิ้นส่วนที่เหลือ", "w,max", lim(a["others"]), "กก./ตร.ม.", note=why(a["others"]))]
                     if a["others"] else [])))
    if not s["n_checked"]:
        verdict = "ไม่มีชิ้นส่วนที่ตรวจได้"
    elif good:
        verdict = "ชิ้นส่วนที่ตรวจผ่านทั้งก่อนและหลังติดแผง ตามรายการและข้อสมมติในเอกสารนี้"
    else:
        verdict = "ต้องแก้ไขหรือตรวจเพิ่มก่อนติดตั้ง ดูตารางหน้าถัดไป"
    body += f'<div class="res {"" if good else "bad"}">{verdict}</div>'
    S.page("ติดโซลาร์บนหลังคาเดิม", "ตรวจหลังคาเดิมก่อนติดตั้งแผงโซลาร์", "Existing Roof with Solar Panels", body)

    def tbl(rs, defl):
        out = []
        for g in rs:
            b_, a_ = g["before"], g["after"]
            if defl:
                nm = DEFL_TH.get(g["group"]) or "การแอ่นของ" + ROLE_TH.get(g["group"].split(" deflection")[0], g["group"].split(" deflection")[0])
            else:
                nm = g["group"] if g["group"] == g["name"] else f"{g['group']}: {g['name']}"
                if g["kind"] == "slab":
                    nm = nm.replace("slab ", "พื้น ", 1).replace("RC slab ", "").replace(" m,", " ม.").replace("t = ", "หนา ").replace(" mm", " มม.")
            chk = "–" if not a_ else (a_["check"].replace(" of ", " จาก ").replace(" mm", " มม.") if defl else th(check_name_th(a_["check"])))
            for en, t_ in (("long span", "ช่วงยาว"), ("short span", "ช่วงสั้น"), ("bottom", "เหล็กล่าง"), ("top", "เหล็กบน")):
                chk = re.sub(rf"\b{en}\b", t_, chk)
            out.append([esc(nm), str(g["n"]), fr(b_["util"]) if b_ else "–", fr(a_["util"]) if a_ else "–", f"+{g['increase']:.2f}",
                        esc("" if not a_ else f"{', '.join(a_.get('slabs') or [a_['id']])}: ") + esc(chk), esc(a_["combo"]) if a_ else "–",
                        mark(g["status"] == "ok") + f" {CHECK_TH[g['status']]}" + (f" ({g['not_checked']} ไม่ได้ตรวจ)" if g["not_checked"] and a_ else "")])
        return out
    head = ["กลุ่มหน้าตัด", "จำนวน", "ก่อน", "หลัง", "เพิ่มมากสุด", "ชิ้นวิกฤตหลังติดแผง / รายการตรวจ", "สมการ", "ผล"]
    al = ["l", "r", "r", "r", "r", "l", "c", "l"]
    body = bar(f"3. กำลังของชิ้นส่วน (อัตราส่วนแรง / กำลัง) {esc(' และ '.join(x for x in (r['code']['steel'], r['code']['rc']) if x))}") + grid_table(head, tbl(r["groups"], False), al)
    if r["deflection"]:
        body += bar("4. การแอ่นตัวและการเซ (อัตราส่วนต่อเกณฑ์)") + grid_table(["รายการ"] + head[1:], tbl(r["deflection"], True), al)
    S.page("ก่อนและหลังติดแผง", "เปรียบเทียบก่อนและหลังติดตั้งแผง", "Before and After", body)

    per = 26
    wk = [(k, h) for k, h in (("wind_up", "ลมยกแผง (กก.)"), ("wind_down", "ลมกดแผง (กก.)")) if any(k in x for x in r["reactions"])]
    rx = [[esc(x["at"]), f(x["before"] * KGF, 0), f(x["panels"] * KGF, 0), f(x["after"] * KGF, 0), f"{x['increase'] * 100:.1f}%" if x["increase"] is not None else "–"]
          + [f(x[k] * KGF, 0) for k, _ in wk] for x in r["reactions"]]
    chunks = [rx[k:k + per] for k in range(0, len(rx), per)] or [[]]
    for k, ch in enumerate(chunks):
        body = bar("5. แรงลงฐานรากที่เพิ่ม (น้ำหนักใช้งาน D + L)") + grid_table(["ตำแหน่ง", "ก่อน (กก.)", "จากแผง (กก.)", "หลัง (กก.)", "เพิ่ม"] + [h for _, h in wk], ch,
                                                                                              ["c", "r", "r", "r", "r"] + ["r"] * len(wk))
        if k == len(chunks) - 1:
            n = ["แผงใช้ตัวคูณน้ำหนักบรรทุกคงที่ในทุกสมการ" + (f" สมการที่น้ำหนักคงที่ช่วยต้านแรง ({', '.join(i['combos_without'][:6])}) ตรวจทั้งมีแผงและไม่มีแผง" if i["combos_without"] else "")]
            if r["code"]["rc"] or any(g["kind"] == "slab" for g in r["groups"]):
                n.append("งาน คสล.: ไม่ทราบเหล็กเสริมจริง จึงสมมติว่าเหล็กเดิมเท่ากับเหล็กที่โปรแกรมเลือกสำหรับน้ำหนักก่อนติดแผง ต้องเทียบกับแบบก่อสร้างจริงก่อนใช้ผล")
            if wk:
                n.append("แรงลมที่แผงเพิ่ม (ค่าลบ = แรงถอน) ไม่รวมในช่อง \"หลัง\" ต้องใช้ตรวจสลักยึดและฐานรากร่วมกับแรงลมของอาคาร")
            how = (a["others"] or a)["wind"]
            if how:
                n.append("แรงลมที่แผงเพิ่มทำให้บางรายการเกิน 1.0 ไม่ว่าแผงจะหนักเท่าใด จึงให้น้ำหนักแผงสูงสุดเป็น 0" if how == "fails" else
                         "น้ำหนักแผงสูงสุดนี้อาศัยน้ำหนักแผงช่วยต้านแรงลมยก ถ้าแผงเบากว่านี้มากแต่แรงยกเท่าเดิม บางรายการจะเกิน 1.0 ต้องตรวจด้วยน้ำหนักจริง")
            if any("seismic cases were made" in w for w in r["warnings"]):
                n.append("แรงแผ่นดินไหวในแบบจำลองยังไม่รวมน้ำหนักแผง ต้องสร้างแรงแผ่นดินไหวใหม่หลังเพิ่มแผงแล้วตรวจซ้ำ")
            if any("partly covered" in w for w in r["warnings"]):
                n.append("พื้นหลังคาที่แผงคลุมบางส่วนคิดน้ำหนักเฉลี่ยทั้งแผ่น (สมมติ) ถ้าแผงวางเป็นแถบกลางช่วง โมเมนต์จริงมากกว่านี้ได้ถึงเกือบ 2 เท่าของส่วนที่มาจากแผง")
            if s["n_not_checked"]:
                n.append(f"มีชิ้นส่วน {s['n_not_checked']} ชิ้นที่ไม่ได้ตรวจ น้ำหนักแผงสูงสุดที่รับได้ไม่รวมชิ้นส่วนเหล่านี้")
            n += ["ไม่ได้ตรวจ: อุปกรณ์จับยึดและราง แผ่นหลังคาและสกรู จุดต่อ ฐานราก และสภาพจริงของอาคาร (สนิม การต่อเติม) ต้องสำรวจหน้างาน", BACKGROUND_TH]
            body += bar("หมายเหตุ") + "".join(f'<p class="small">• {esc(t)}</p>' for t in n)
        S.page("แรงลงฐานราก" + (" (ต่อ)" if k else ""), "แรงลงฐานรากและหมายเหตุ" + (" (ต่อ)" if k else ""), "Reactions and Notes", body)
    return S.html()


# ------------------------------------------------------------------------------------------------- API
@router.post("/api/tools/solar/roof")
def solar_roof(req: dict):
    """{"model"} -> the roof found in the model: area, sides, how the panels would be carried (no analysis)."""
    with api_errors("Solar roof check"):
        base = remove_panels(req["model"])
        roof = find_roof(base)
        return _r({**_roof_summary(roof), "grid": {k: (base.get("grid") or {}).get(k, []) for k in ("x", "y")},
                   "has_wind": any(c.get("type") == "wind" for c in base["load_cases"]), "background": BACKGROUND})


@router.post("/api/tools/solar")
def solar_check(req: dict):
    """{"model", "params": {"load": kg/m², "area": {"mode": "all" | "side" | "rect", "side": "x+", "x0", "x1", "y0", "y1"},
    "exclude_live", "roof_live" (kN/m²), "uplift", "down" (kg/m²), "limits", "wind_factor"}, "steel_code", "rc_options"}
    -> before / after checks, allowable panel load, reactions and the model with the PV load case."""
    with api_errors("Solar roof check"):
        return _r(run_solar(req["model"], req.get("params"), req.get("steel_code") or None, req.get("rc_options")))


@router.post("/api/tools/solar/sheet")
def solar_calc_sheet(req: dict):
    """Same request plus "info" (project, owner, location, engineer, license, revision) -> Thai calculation sheet (HTML)."""
    with api_errors("Solar roof check"):
        r = run_solar(req["model"], req.get("params"), req.get("steel_code") or None, req.get("rc_options"))
        return Response(solar_sheet(r, req.get("info")), media_type="text/html; charset=utf-8")


__all__ = ["run_solar", "add_panels", "remove_panels", "find_roof", "select_area", "solar_sheet"]
