"""Ductile (seismic) reinforcement of concrete frames to DPT 1301/1302-61 (มยผ. 1301/1302-61) chapter 5.2: hoops of beams and columns,
beam-column joints, strong column. Special walls are in ductile_wall.py, the drawings in ductile_draw.py.

The level of detailing follows the structural system chosen for the seismic loads (Table 2.3-1), or the user's choice in
``model["ductile"] = {"frame": "auto" | "none" | "ordinary" | "intermediate" | "special", "wall": "auto" | "none" | "special"}``.

Works on the beam and column types of the drawings (typical.member_types). For every type it

* limits the bar size of beams so that hooks fit in the end columns (and 20 db through interior columns, special frames), and adds
  bottom bars where the positive strength at the joint face is too small (5.2.7.3.1, 5.2.8.2);
* finds the shear when both ends reach their flexural strength (5.2.7.2, 5.2.8.4, 5.2.9.5) and chooses hoops for the hinge zones and
  for the rest of the member;
* special frames: gives columns more bars until the columns are stronger than the beams (5.2.9.2.2);
* checks the joints: shear, ties, bars passing or ending in them (5.2.7.5, 5.2.10).

Equations in kgf, cm, ksc as in rc_design.py; results in kN and m, spacings and zones of the ``hoop`` data in m. A rule that cannot be met is
a failed check with its reason, a part the rules here do not cover is listed in ``not_covered``: neither shows as a pass.
"""
from __future__ import annotations

import copy
import math
from collections import OrderedDict

import numpy as np
from fastapi import APIRouter

from .detailing import _along, beam_lines, split_set
from .footing_design import ld_straight
from .member_draw import crossties, spacing
from .rc_design import (BARS, DEFAULTS as RC_DEFAULTS, EPS_CU, ES, GRADES, KGF_PER_KN, PHI_B, PHI_V, NotCovered, bar_positions, beam_capacity,
                        beta1, column_forces, column_layouts, design_beam, design_column, hoop_grade, member_combinations)
from .steel_design import design_combinations

router = APIRouter()
K = KGF_PER_KN
KM = KGF_PER_KN * 100                 # kN·m to kgf·cm
PHI_J = 0.85                          # joints, 5.2.7.5.1 and 5.2.10.1.2
OPTIONS = {"frame": "auto", "wall": "auto", "hoops": ["DB10", "DB12"], "s_min": 0.05, "s_good": 0.075}
FRAME = {"rc_omrf": "ordinary", "rc_imrf": "intermediate", "rc_smrf": "special", "rc_interactive": "ordinary", "dual_im_ow": "intermediate",
         "dual_im_sw": "intermediate", "dual_sp_ow": "special", "dual_sp_sw": "special",
         "rc_wall": "gravity", "rc_wall_special": "gravity", "rc_bearing": "gravity", "rc_bearing_special": "gravity"}
WALL = {"rc_wall": "ordinary", "rc_wall_special": "special", "rc_bearing": "ordinary", "rc_bearing_special": "special", "rc_interactive": "ordinary",
        "dual_im_ow": "ordinary", "dual_im_sw": "special", "dual_sp_ow": "ordinary", "dual_sp_sw": "special"}
LEVEL_TH = {"none": "ไม่ต้องใช้", "ordinary": "ธรรมดา", "intermediate": "ความเหนียวปานกลาง (จำกัด)", "special": "ความเหนียวพิเศษ", "gravity": "ไม่เป็นส่วนของระบบต้านแผ่นดินไหว",
            "unknown": "ยังไม่ได้เลือก"}
DESIGNED = ("ordinary", "intermediate", "special")
RULES = {"hoop_s", "tie_s", "rho_min", "legs", "joint_ties", "through", "curtains"}               # limits that sit at 1.0 as a rule: listed after the strengths


# ------------------------------------------------------------------------------------------------------------------- level
def options(model: dict) -> dict:
    o = {**OPTIONS, **{k: v for k, v in (model.get("ductile") or {}).items() if k in OPTIONS and v not in (None, "")}}
    if o["frame"] not in ("auto", "none", *DESIGNED):
        raise ValueError(f"unknown ductility level of the frame '{o['frame']}'")
    if o["wall"] not in ("auto", "none", "ordinary", "special"):
        raise ValueError(f"unknown ductility level of the walls '{o['wall']}'")
    o["hoops"] = sorted((b for b in o["hoops"] if b in BARS), key=lambda b: BARS[b][0]) or OPTIONS["hoops"]
    return o


def levels(model: dict) -> dict:
    """{"frame", "wall": level, "frame_by", "wall_by": "choice" | "system" | "none", "category", "category_th", "system", "why", "why_th"}"""
    o = options(model)
    sd = model.get("seismic") or {}
    system, cat = (sd.get("params") or {}).get("system"), sd.get("category")
    quake = any(c.get("type") == "seismic" for c in model.get("load_cases", []))
    out = {"system": system, "system_name": sd.get("system_name"), "category": cat, "category_th": sd.get("category_th"), "quake": quake}
    if not quake:
        frame = wall = "none"
        why = ("No seismic load case in the model.", "โมเดลยังไม่มีแรงแผ่นดินไหว")
    elif not sd or not cat:
        frame = wall = "unknown"
        why = ("The seismic case was not made with DPT 1301/1302-61, so the ductility level is not known: run Seismic loads or choose the level.",
               "แรงแผ่นดินไหวไม่ได้มาจาก มยผ. 1301/1302-61 จึงไม่ทราบระดับความเหนียว ให้คำนวณแรงแผ่นดินไหวหรือเลือกระดับเอง")
    elif cat == "A":
        frame = wall = "none"
        why = ("Design category ก: no seismic details are asked for.", "ประเภทการออกแบบ ก ไม่ต้องใช้รายละเอียดต้านแผ่นดินไหว")
    elif system not in FRAME:
        frame = wall = "none"
        why = ("The seismic system is not a concrete one.", "ระบบต้านแผ่นดินไหวไม่ใช่คอนกรีต")
    else:
        frame, wall = FRAME[system], WALL.get(system, "none")
        if frame == "gravity" and cat != "D":
            frame = "none"
        why = (f"From the system of the seismic loads: {sd.get('system_name') or system}, category {sd.get('category_th')}.",
               f"ตามระบบโครงสร้างที่ใช้คำนวณแรงแผ่นดินไหว ประเภทการออกแบบ {sd.get('category_th')}")
    out.update(frame=frame if o["frame"] == "auto" else o["frame"], wall=wall if o["wall"] == "auto" else o["wall"], frame_by="system" if o["frame"] == "auto" else "choice",
               wall_by="system" if o["wall"] == "auto" else "choice", why=why[0], why_th=why[1], frame_auto=frame, wall_auto=wall)
    return out


def wanted(model: dict) -> bool:
    """True when the model asks for seismic details, or its level has to be chosen."""
    lv = levels(model)
    return lv["frame"] != "none" or (lv["wall"] != "none" and bool(model.get("walls")))


# ------------------------------------------------------------------------------------------------------------------- helpers
def _chk(cid, name, th, clause, demand, capacity, unit, detail=None, combo="", ratio=None, where=""):
    r = ratio if ratio is not None else (demand / capacity if capacity > 0 else (0.0 if demand <= 0 else 99.0))
    return {"id": cid, "name": name, "name_th": th, "clause": clause, "demand": float(demand), "capacity": float(capacity), "unit": unit,
            "ratio": float(min(r, 99.0)), "detail": detail or {}, "combo": combo, "where": where}


def _judge(it: dict) -> dict:
    """Sort the checks (failures, strengths, limits of spacing) and set status, util and governing."""
    it["checks"].sort(key=lambda c: (c["ratio"] <= 1 + 1e-9, c["id"] in RULES, -c["ratio"]))
    g = it["checks"][0] if it["checks"] else None
    it.update(governing=g, util=g["ratio"] if g else None, status="not_covered" if g is None else "ok" if g["ratio"] <= 1 + 1e-9 else "fail")
    return it


def floor_s(s: float) -> float:
    """Spacing in cm down to a multiple of 2.5."""
    return math.floor(s / 2.5 + 1e-9) * 2.5


class Curve:
    """Nominal (phi = 1) moment strength of a rectangle against the axial force, bars at ``z`` from the centre (cm, cm2, ksc)."""

    def __init__(self, width, depth, z, As, fc, fy):
        z, As = np.asarray(z, dtype=float), np.broadcast_to(np.asarray(As, dtype=float), (len(z),))
        c = np.concatenate([np.geomspace(1e-3, 0.05, 20)[:-1], np.linspace(0.05, 1.3, 180), np.geomspace(1.3, 40, 24)[1:]]) * depth
        a = np.minimum(beta1(fc) * c, depth)
        d = depth / 2 - z
        fs = np.clip(ES * EPS_CU * (c[:, None] - d) / c[:, None], -fy, fy) - np.where(d < a[:, None], 0.85 * fc, 0.0)
        P = 0.85 * fc * a * width + fs @ As
        M = 0.85 * fc * a * width * (depth - a) / 2 + fs @ (As * z)
        P, M = np.concatenate([[-fy * As.sum()], P]), np.concatenate([[0.0], np.maximum(M, 0.0)])
        keep = np.concatenate([[True], np.diff(np.maximum.accumulate(P)) > 1e-9])
        self.P, self.M = P[keep], M[keep]

    def mn(self, P):
        return np.interp(P, self.P, self.M)

    def biggest(self, lo, hi):
        return float(self.mn(np.linspace(lo, hi, 21)).max())

    def smallest(self, lo, hi):
        return float(self.mn(np.linspace(lo, hi, 21)).min())


def _layers(rb: dict) -> list[tuple[float, float]]:
    """[(z from mid-depth, area)] of every bar of a beam, cm."""
    out: dict = {}
    for _, z, db in rb["sketch"]:
        out[round(z * 100, 3)] = out.get(round(z * 100, 3), 0.0) + math.pi / 4 * (db * 100) ** 2
    return sorted(out.items())


def beam_mn(b, h, rb, fc, fy, extra=None) -> tuple[float, float]:
    """(Mn sagging, Mn hogging) of a beam with all its bars, kgf·cm; ``extra``: (area, depth from the bottom) of slab bars at the top."""
    lay = _layers(rb)
    sag = beam_capacity(b, h, [(h / 2 - z, a) for z, a in lay], [], fc, fy)[0] / PHI_B
    hog = beam_capacity(b, h, [(h / 2 + z, a) for z, a in lay] + ([(extra[1], extra[0])] if extra and extra[0] > 0 else []), [], fc, fy)[0] / PHI_B
    return sag, hog


def hook_length(bar: str, fc: float, fy: float, level: str) -> tuple[float, str]:
    """(ldh in cm, clause) of a 90-degree hook in the core of the column, for the full fy."""
    db = BARS[bar][0]
    if level == "special":
        return max(fy * db / (17 * math.sqrt(fc)), 8 * db, 15.0), "5.2.10.4.1 (5.2-17)"
    # ACI 318-95 12.5.2 with 0.7 (12.5.3.2): inside the column bars the side cover is >= 65 mm and the cover on the tail >= 50 mm
    return max(0.7 * 0.0754 * fy * db / math.sqrt(fc), 8 * db, 15.0), "ACI 318-95 12.5, 12.11.2"


def hook_room(w: float, cover: float, tie: str, bar: str) -> float:
    """Room for a hook inside the outer column bars, cm."""
    return w * 100 - cover - BARS[tie][0] - BARS[bar][0]


# ------------------------------------------------------------------------------------------------------------------- geometry
def _storeys(ctx) -> list[dict]:
    """Concrete columns from joint to joint: {"ms", "z0", "z1", "beam": depth of the deepest beam at the top, "foot", "top": nodes, "up", "dn"}."""
    beams: dict = {}
    for m in ctx.members:
        if m.type == "beam" and m.horiz:
            for n in (m.i, m.j):
                beams[n] = max(beams.get(n, 0.0), m.depth)
    by: OrderedDict = OrderedDict()
    for m in ctx.members:
        if m.col and m.rc:
            by.setdefault((round(float(m.a[0]), 2), round(float(m.a[1]), 2)), []).append(m)
    out = []
    for ms in by.values():
        ms.sort(key=lambda m: min(m.a[2], m.b[2]))
        prev = None
        for m in ms:
            lo, hi = (m.i, m.j) if m.a[2] < m.b[2] else (m.j, m.i)
            z0, z1 = float(min(m.a[2], m.b[2])), float(max(m.a[2], m.b[2]))
            joined = prev is not None and prev["top"] == lo
            if joined and not beams.get(lo):
                prev["ms"].append(m)
                prev.update(z1=z1, top=hi, beam=beams.get(hi, 0.0))
                continue
            st = {"ms": [m], "z0": z0, "z1": z1, "beam": beams.get(hi, 0.0), "foot": lo, "top": hi, "dn": prev if joined else None, "up": None}
            if joined:
                prev["up"] = st
            out.append(st)
            prev = st
    for s in out:
        s["Hc"] = s["z1"] - s["z0"] - s["beam"]
    return out


def _split_cases(model):
    return {c["id"] for c in model.get("load_cases", []) if c.get("type") == "seismic"}, {c["id"] for c in model.get("load_cases", []) if c.get("type") in ("dead", "sdl")}


class _Span:
    """One clear span of a beam line with its shear diagrams (kgf, cm)."""

    def __init__(self, ln, sp, res, combos, quake):
        self.ln, self.sp = ln, sp
        self.a, self.b, self.L = sp["a"], sp["b"], (sp["b"] - sp["a"]) * 100
        col = lambda v: next((s for s in ln.supports if abs(s["pos"] - v) < 1e-6), None)                       # noqa: E731
        self.sup = [col(sp["ca"]), col(sp["cb"])]
        self.free = [s is None for s in self.sup]
        self.ha, self.hb = sp["parts"][0]["m"].depth, sp["parts"][-1]["m"].depth
        za, zb = min(self.a + 2 * self.ha, self.b), max(self.b - 2 * self.hb, self.a)
        self.zone = (za, zb)
        s = np.unique(np.concatenate([np.linspace(self.a, self.b, 81), [za, zb], [p[k] for p in sp["parts"] for k in "ab"]]))
        self.s = s[(s >= self.a - 1e-9) & (s <= self.b + 1e-9)]
        ms = sorted((m for p in sp["parts"] for m in p["ms"]), key=lambda m: min(m.a @ ln.d, m.b @ ln.d))
        V, M, N = {}, {}, {}
        for case, r in res["cases"].items():
            xs, v, mm, nn = [], [], [], []
            for m in ms:
                q = r.get("elements", {}).get(m.id)
                if q is None:
                    break
                sg = 1.0 if m.a @ ln.d < m.b @ ln.d else -1.0
                x = float(m.a @ ln.d) + sg * np.asarray(q["x"], float)
                o = slice(None, None, 1 if sg > 0 else -1)
                xs.append(x[o]), v.append(-sg * np.asarray(q["Vz"], float)[o]), mm.append(-np.asarray(q["My"], float)[o]), nn.append(np.asarray(q["N"], float)[o])
            else:
                x = np.concatenate(xs) + np.arange(sum(len(q) for q in xs)) * 1e-9                       # keeps the jumps at point loads in order
                V[case], M[case] = np.interp(self.s, x, np.concatenate(v)) * K, np.interp(self.s, x, np.concatenate(mm)) * KM
                N[case] = -np.concatenate(nn) * K                                                         # compression positive
        zero = np.zeros(len(self.s))
        self.ok = bool(V)
        self.lo = self.hi = None
        self.V2, self.Vu, self.Pu, self.combo = zero, zero, 0.0, ""
        for cid, fac in combos:
            if not self.ok or not quake & set(fac):
                continue
            pick = lambda D, on, k=1.0: sum((f * k * D[c] for c, f in fac.items() if c in D and (c in quake) == on), 0 * next(iter(D.values())))      # noqa: E731
            Vg, Mg, Vq = pick(V, False), pick(M, False), pick(V, True)
            V0 = Vg - (Mg[-1] - Mg[0]) / self.L                                                          # simply supported between the faces
            self.lo = V0 if self.lo is None else np.minimum(self.lo, V0)
            self.hi = V0 if self.hi is None else np.maximum(self.hi, V0)
            self.V2 = np.maximum(self.V2, np.abs(Vg + 2 * Vq))
            v = np.abs(Vg + Vq)
            if v.max() > self.Vu.max():
                self.combo = cid
            self.Vu = np.maximum(self.Vu, v)
            self.Pu = max(self.Pu, float(np.max(pick(N, False) + pick(N, True))))
        if self.lo is None:
            self.ok, self.lo, self.hi = False, zero, zero

    def capacity(self, Ma, Mb):
        """(Ve along the span, share of the sway) for (sagging, hogging) strengths at both faces."""
        if any(self.free):
            return self.Vu, 0.0
        s1, s2 = (Ma[0] + Mb[1]) / self.L, (Ma[1] + Mb[0]) / self.L
        return np.max(np.abs([self.lo - s1, self.hi - s1, self.lo + s2, self.hi + s2]), axis=0), max(s1, s2)

    def part(self, p):
        """(mask in the hinge zones, mask between them) of a stretch with one set of bars."""
        on = (self.s >= p["a"] - 1e-9) & (self.s <= p["b"] + 1e-9)
        end = on & ((self.s <= self.zone[0] + 1e-9) | (self.s >= self.zone[1] - 1e-9))
        mid = on & (self.s >= self.zone[0] - 1e-9) & (self.s <= self.zone[1] + 1e-9)
        return end, mid if self.zone[0] < self.zone[1] - 1e-9 else on & False


# ------------------------------------------------------------------------------------------------------------------- the frame
class Frame:
    """State of one design: types of the drawings, spans, storeys and joints."""

    def __init__(self, model, res, rc, sdn, wln, level, opt):
        from .drawing_views import Ctx
        from .typical import member_types
        self.model, self.res, self.level, self.o = model, res, level, opt
        self.rc = {**RC_DEFAULTS, **rc["options"]}
        self.types = copy.deepcopy(member_types(model, rc))
        self.ctx = Ctx(model, {"rc": rc, "res": res, "sdn": sdn, "wln": wln, "stn": None, "fdn": None, "wfn": None}, None, self.types)
        self.fy = GRADES[self.rc["main_grade"]]
        self.cover = float(self.rc["cover"]) * 100
        self.combos, _ = design_combinations(model)
        self.quake, self.dead = _split_cases(model)
        self.lines = beam_lines(self.ctx)
        self.storeys = _storeys(self.ctx)
        self.bt = {t["name"]: t for t in self.types["beams"]}
        self.ct = {t["name"]: t for t in self.types["columns"]}
        self.support = {s["node"] for s in model.get("supports", [])}
        self.nc: list[dict] = []
        self.sdn, self.wln = sdn, wln
        self.full: dict = {}                                                       # column type: reason for hoops over the whole height

    def miss(self, part, label, reason, th=""):
        it = {"part": part, "label": label, "reason": reason, "reason_th": th or reason}
        if it not in self.nc:
            self.nc.append(it)

    def type_of(self, m, kind="bt"):
        return None if m.ng else getattr(self, kind).get(m.mark)

    # ------------------------------------------------------------------------------------------------ beams
    def spans(self):
        """Spans of the moment frames: at least one end in a concrete column."""
        out = []
        for ln in self.lines:
            for sp in ln.spans:
                q = _Span(ln, sp, self.res, self.combos, self.quake)
                cols = [s for s in q.sup if s and s["col"] is not None]
                if not cols or sp["b"] - sp["a"] < 0.05:
                    continue
                bad = [p["m"] for p in sp["parts"] if self.type_of(p["m"]) is None]
                if bad:
                    self.miss("beams", ", ".join(m.id for m in bad[:4]), "the beam fails its own design or has none: change its section first",
                              "คานไม่ผ่านการออกแบบของตัวเอง ต้องแก้หน้าตัดก่อน")
                    continue
                if any(not s["col"].rc for s in cols):
                    self.miss("beams", ", ".join(p["m"].id for p in sp["parts"][:3]), "concrete beam on a steel column: the connection is not designed",
                              "คานคอนกรีตต่อกับเสาเหล็ก ยังไม่ได้ออกแบบจุดต่อ")
                    continue
                if q.ok:
                    out.append(q)
        for m in self.ctx.members:
            if m.rc and m.type == "beam" and not m.horiz and not m.vert:
                self.miss("beams", m.id, "sloping beam: the rules are applied to level beams only", "คานเอียง: ใช้ข้อกำหนดกับคานในแนวราบเท่านั้น")
        return out

    def _bar_limits(self) -> dict:
        """{beam type: sizes allowed by the columns it ends in or passes}."""
        out = {n: list(self.rc["beam_bars"]) for n in {self.type_of(p["m"])["name"] for q in self.sp for p in q.sp["parts"]}}
        self.ends = []                                                              # (type, support, True when the bars end there)
        for ln in self.lines:
            for i, s in enumerate(ln.supports):
                if s["col"] is None or not s["col"].rc:
                    continue
                here = [m for m in ln.members if s["node"] in (m.i, m.j)]
                last = len(here) == 1
                for m in here:
                    t = self.type_of(m)
                    if t and t["name"] in out:
                        self.ends.append((t["name"], s, last))
        for n, s, last in self.ends:
            fc = self.bt[n]["fc"]
            ct = self.type_of(s["col"], "ct")
            tie, bar = (ct["rebar"]["tie_bar"], split_set(ct["rebar"]["bars"])[1]) if ct else ("RB9", "DB25")
            if last:
                room = hook_room(s["w"], self.cover, max(tie, "RB9" if self.level != "special" else self.o["hoops"][-1], key=lambda b: BARS[b][0]), bar)
                out[n] = [b for b in out[n] if hook_length(b, fc, self.fy, self.level)[0] <= room + 1e-9]
            elif self.level == "special":
                out[n] = [b for b in out[n] if 20 * BARS[b][0] <= s["w"] * 100 + 1e-9]
        return out

    def _beam_design(self, t, bar, legs):
        """Bars of a type with the strength ratios of its level, for one stirrup size: (checks, rebar) or None."""
        key = (t["name"], bar, legs)
        if key in self._cache:
            return self._cache[key]
        b, h, env, fc = t["b"] * 100, t["h"] * 100, t["demands"], t["fc"]
        names = self.names.get(t["name"]) or [self.rc["beam_bars"][0]]
        share = {"special": 1 / 2, "intermediate": 1 / 3}.get(self.level, 0.0)
        opt = {**self.rc, "stirrup": bar, "stirrup_legs": legs}
        Mp, Mm = env["Mpos"] * KM, env["Mneg"] * KM
        out = None
        for names_ in (names, self.rc["beam_bars"]):                              # the allowed sizes first; all sizes when these do not fit
            p, m = Mp, Mm
            try:
                for _ in range(5):
                    checks, rebar, _ = design_beam(b, h, p, m, env["Vu"] * K, env["Tu"] * KM, env["Nmax"] * K, env["Mlat"] * KM, fc, self.fy,
                                                   GRADES[hoop_grade(bar, self.rc)], {**opt, "beam_bars": names_}, t.get("L", 600.0), env["Nten"] * K)
                    sag, hog = beam_mn(b, h, rebar, fc, self.fy)
                    if sag >= share * hog - 1 and hog >= share / 2 * sag - 1:
                        break
                    if sag < share * hog - 1:
                        p = max(p, share * hog * PHI_B * 1.002)
                    else:
                        m = max(m, share / 2 * sag * PHI_B * 1.002)
                for c in checks:                                                   # the demand of the forces, not the raised one
                    if c["id"] == "flexure_bottom":
                        c.update(demand=env["Mpos"], ratio=env["Mpos"] / c["capacity"])
                    elif c["id"] == "flexure_top":
                        c.update(demand=env["Mneg"], ratio=env["Mneg"] / c["capacity"])
            except NotCovered:
                continue
            checks.sort(key=lambda c: -c["ratio"])
            if out is None or checks[0]["ratio"] <= 1 + 1e-9:
                out = (checks, rebar)
            if checks[0]["ratio"] <= 1 + 1e-9:
                break
        self._cache[key] = out
        return out

    def _legs(self, rb) -> tuple[int, list[float]]:
        """(fewest legs, y of the inner legs) that hold the bars of a beam in the hinge zone (5.2.8.3.3, ACI 318-95 7.10.5.3)."""
        rows: dict = {}
        for y, z, db in rb["sketch"]:
            rows.setdefault(round(z, 4), []).append((y, db))
        ys = max((sorted(v) for v in rows.values()), key=len)
        n = len(ys)
        clear = (ys[1][0] - ys[0][0] - ys[0][1]) if n > 1 else 0.0
        if n <= 2 or (n == 3 and clear <= 0.15 + 1e-9):
            return 2, []
        inner = list(range(2, n - 1, 2)) if n % 2 else [k for k in range(1, n - 1) if n == 4 or k in (1, n - 2) or (k % 2 == 0 and k < n / 2) or (k % 2 and k > n / 2)]
        if n == 3:
            inner = [1]
        return 2 + len(inner), [ys[k][0] for k in inner]

    def _beam_rows(self):
        """Shear of every stretch for the current bars: {type: {"end": [...], "mid": [...]}} with the largest need of steel first."""
        k = 1.25 if self.level == "special" else 1.0
        Mn = {}
        for n in self.names:
            t = self.bt[n]
            Mn[n] = beam_mn(t["b"] * 100, t["h"] * 100, t["rebar"], t["fc"], self.fy * k)
        rows: dict = {n: {"end": [], "mid": []} for n in self.names}
        for q in self.sp:
            parts = q.sp["parts"]
            na, nb = parts[0]["m"].mark, parts[-1]["m"].mark
            Ve, sway = q.capacity(Mn[na], Mn[nb])
            rule = "strength of both ends" if not any(q.free) else "analysis (cantilever)"
            end = (q.s <= q.zone[0] + 1e-9) | (q.s >= q.zone[1] - 1e-9)
            if self.level != "special" and float(q.V2[end].max()) < float(Ve[end].max()) and not any(q.free):
                Ve, rule = q.V2, "seismic force x 2"                                # 5.2.7.2: either of the two
            Ve = np.maximum(Ve, q.Vu)
            for p in parts:
                t = self.bt[p["m"].mark]
                fc, b, h, d = t["fc"], t["b"] * 100, t["h"] * 100, t["rebar"]["d"] * 100
                vc = 0.53 * math.sqrt(fc) * b * d
                for where, mask in zip(("end", "mid"), q.part(p)):
                    if not mask.any():
                        continue
                    V = float(Ve[mask].max())
                    none = where == "end" and self.level == "special" and sway >= 0.5 * float(Ve.max()) and q.Pu < b * h * fc / 20
                    rows[t["name"]][where].append({"V": V, "Vc": 0.0 if none else vc, "Vs": max(V / PHI_V - (0.0 if none else vc), 0.0), "sway": sway, "rule": rule,
                                                   "L": q.L, "Pu": q.Pu, "combo": q.combo if rule.startswith("analysis") else "", "where": p["m"].id, "d": d})
        for r in rows.values():
            for v in r.values():
                v.sort(key=lambda x: -x["Vs"])
        return rows, Mn

    def _beam_hoops(self, t, rb, checks, rows, bar, legs):
        """(s in the hinge zone, s between, limits) in cm for one stirrup; s may be 0 when nothing fits."""
        fyt, (ds, Ab) = GRADES[hoop_grade(bar, self.rc)], BARS[bar]
        d, b, fc = rb["d"] * 100, t["b"] * 100, t["fc"]
        dbs = [BARS[split_set(rb[f])[1]][0] for f in ("top", "bottom", "side") if rb.get(f)]
        At = next((c["detail"]["At/s req (cm2/cm)"] for c in checks if c["id"] == "torsion"), 0.0)
        lim = min(d / 4, 8 * min(dbs), 24 * ds, 30.0) if self.level != "ordinary" else rb["tie_s"] * 100
        need = lambda r: Ab / (r[0]["Vs"] / (fyt * d) / legs + At) if r and r[0]["Vs"] / (fyt * d) / legs + At > 0 else math.inf     # noqa: E731
        top = 2.1 * math.sqrt(fc) * b * d
        big = any(r["Vs"] > top for v in rows.values() for r in v[:1])
        deep = lambda r: (d / 4 if r and r[0]["Vs"] > 1.1 * math.sqrt(fc) * b * d else d / 2)              # noqa: E731
        s1 = 0.0 if big else floor_s(min(lim, need(rows["end"]), rb["tie_s"] * 100, deep(rows["end"])))
        s2 = max(floor_s(min(need(rows["mid"]), rb["tie_s"] * 100, deep(rows["mid"]))), s1) if not big else 0.0
        return s1, s2, {"d/4": d / 4, "8 db": 8 * min(dbs), "24 dh": 24 * ds, "limit": lim, "Vs max": top}

    def beams(self):
        self.sp = self.spans()
        self._cache: dict = {}
        self.names = self._bar_limits()
        self._demand_length()
        cfg = {n: (self.bt[n]["rebar"]["tie_bar"], int(self.bt[n]["rebar"].get("legs", 2))) for n in self.names}
        size = {}
        if self.level == "ordinary":                                                # 5.2.6 (a): two bars top and bottom, anchored; no special hoops
            self._finish_beams(cfg, {n: None for n in cfg})
            return
        start = [self.rc["stirrup"]] + [b for b in self.o["hoops"] if BARS[b][0] > BARS[self.rc["stirrup"]][0]]
        for _ in range(5):
            for n, (bar, legs) in cfg.items():
                got = self._beam_design(self.bt[n], bar, legs)
                if got:
                    self.bt[n].update(checks=got[0], rebar=dict(got[1]))
            rows, _ = self._beam_rows()
            new = {}
            for n in cfg:
                t, best = self.bt[n], None
                for bar in start:
                    for legs in range(int(self.rc["stirrup_legs"]), 5):
                        got = self._beam_design(t, bar, legs)
                        if not got or (self.level == "special" and legs < min(self._legs(got[1])[0], 4)):
                            continue
                        s1, s2, lim = self._beam_hoops(t, got[1], got[0], rows[n], bar, legs)
                        if s1 < self.o["s_min"] * 100 - 1e-9:
                            continue
                        w = BARS[bar][1] * (2 * (t["b"] + t["h"]) + (legs - 2) * t["h"]) / s1
                        key = (s1 < self.o["s_good"] * 100 - 1e-9, w)
                        if best is None or key < best[0]:
                            best = (key, bar, legs, s1, s2, lim)
                new[n] = best
            again = {n: (b[1], b[2]) if b else (start[-1], 4) for n, b in new.items()}
            size = new
            if again == cfg:
                break
            cfg = again
        self._finish_beams(cfg, size)

    def _demand_length(self):
        L = {m.id: m.L for m in self.ctx.members}
        for n in self.names:
            self.bt[n]["L"] = max(L[i] for i in self.bt[n]["members"]) * 100

    def _finish_beams(self, cfg, size):
        """Final hoops and checks of every beam type."""
        lv, special = self.level, self.level == "special"
        for n, (bar, legs) in cfg.items():
            got = self._beam_design(self.bt[n], bar, legs)
            if got:
                self.bt[n].update(checks=got[0], rebar=dict(got[1]))
        self.rows, self.Mpr = self._beam_rows()
        self.Mnb = {n: beam_mn(self.bt[n]["b"] * 100, self.bt[n]["h"] * 100, self.bt[n]["rebar"], self.bt[n]["fc"], self.fy) for n in self.names}
        spans: dict = {}
        for q in self.sp:
            top = max(max(self.Mnb[q.sp["parts"][k]["m"].mark]) for k in (0, -1))
            for p in q.sp["parts"]:
                spans.setdefault(p["m"].mark, []).append((q, top))
        for n in self.names:
            t = self.bt[n]
            rb, b, h, fc = t["rebar"], t["b"] * 100, t["h"] * 100, t["fc"]
            bar, legs = cfg[n]
            ds, Ab = BARS[bar]
            fyt, d = GRADES[hoop_grade(bar, self.rc)], rb["d"] * 100
            sag, hog = self.Mnb[n]
            ch = []
            sets = {f: split_set(rb[f]) for f in ("top", "bottom")}
            ch.append(_chk("bars2", "Continuous bars at top and bottom", "เหล็กบนและล่างต่อเนื่องอย่างน้อยด้านละ 2 เส้น", "5.2.6 (ก)" if lv == "ordinary" else "5.2.8.2.1" if special else "5.2.6, 5.2.7.3",
                           2, min(v[0] for v in sets.values()), "bars", ratio=2 / min(v[0] for v in sets.values()) if min(v[0] for v in sets.values()) < 2 else 0.0))
            if lv != "ordinary":
                Pu = max(q.Pu for q, _ in spans[n])
                ch.append(_chk("axial", "Axial compression of a beam", "แรงอัดในคานไม่เกิน 0.10 Ag fc'", "5.2.8.1.1" if special else "5.2.7.1", Pu / K, 0.1 * b * h * fc / K, "kN"))
                f1, f2 = (1 / 2, 1 / 4) if special else (1 / 3, 1 / 5)
                ch.append(_chk("m_face", f"Positive strength at the joint face, {'1/2' if special else '1/3'} of the negative one", f"กำลังรับโมเมนต์บวกที่ขอบข้อต่อ ≥ {'1/2' if special else '1/3'} ของโมเมนต์ลบ",
                               "5.2.8.2.2" if special else "5.2.7.3.1", f1 * hog / KM, sag / KM, "kN·m", {"Mn+ (kN·m)": sag / KM, "Mn- (kN·m)": hog / KM}))
                top = max(v for _, v in spans[n])
                ch.append(_chk("m_any", f"Strength at any section, {'1/4' if special else '1/5'} of the largest at the faces", f"กำลังดัดทุกหน้าตัด ≥ {'1/4' if special else '1/5'} ของค่ามากสุดที่ขอบข้อต่อ",
                               "5.2.8.2.2" if special else "5.2.7.3.1", f2 * top / KM, min(sag, hog) / KM, "kN·m"))
            if special:
                Lc = min(q.L for q, _ in spans[n] if not any(q.free)) if any(not any(q.free) for q, _ in spans[n]) else None
                if Lc:
                    ch.append(_chk("ln_d", "Clear span at least 4 d", "ช่วงว่าง ln ≥ 4d", "5.2.8.1.2", 4 * d / 100, Lc / 100, "m"))
                ch.append(_chk("bw", "Width of the beam", "ความกว้างคาน ≥ ค่าน้อยของ 0.3h และ 250 มม.", "5.2.8.1.3", min(0.3 * h, 25.0), b, "cm"))
                for f, th in (("top", "บน"), ("bottom", "ล่าง")):
                    As = rb[f"{f}_As_cm2"]
                    c = next((c for c in t["checks"] if c["id"] == f"flexure_{f}"), None)
                    need = min(14 * b * d / self.fy, 4 / 3 * c["ratio"] * As if c else math.inf)
                    ch.append(_chk("rho_min", f"Least steel, {f} bars", f"เหล็กเสริมน้อยสุด เหล็ก{th}", "5.2.8.2.1", need, As, "cm²"))
                    ch.append(_chk("rho_max", f"Steel ratio, {f} bars", f"อัตราส่วนเหล็กไม่เกิน 0.025 เหล็ก{th}", "5.2.8.2.1", As / (b * d), 0.025, "", {"As (cm²)": As}))
            got = size[n]
            hoop = None
            if lv != "ordinary":
                r = self.rows[n]
                s1, s2, lim = self._beam_hoops(t, rb, t["checks"], r, bar, legs)
                fits = got is not None and s1 >= self.o["s_min"] * 100 - 1e-9
                s1, s2 = (s1, max(s2, s1)) if fits else (self.o["s_min"] * 100, self.o["s_min"] * 100)
                zone = max(2 * h, 0.0)
                hoop = {"bar": bar, "grade": hoop_grade(bar, self.rc), "legs": legs, "s": s1 / 100, "zone": zone / 100, "first": min(0.05, s1 / 100), "s_mid": s2 / 100, "y": self._leg_y(rb, legs, t),
                        "rule": "2h", "ok": bool(fits), "lap_s": min(floor_s(min(d / 4, 10.0)), s2) / 100 if special else None}
                ch.append(_chk("hoop_s", "Hoop spacing within 2h of the supports", "ระยะเหล็กปลอกภายใน 2h จากขอบจุดรองรับ", "5.2.8.3.2" if special else "5.2.7.3.2", s1, lim["limit"], "cm",
                               {"d/4 (cm)": lim["d/4"], "8 db (cm)": lim["8 db"], "24 dh (cm)": lim["24 dh"], "limit (cm)": 30.0}))
                ch.append(_chk("tie_s", "Stirrup spacing elsewhere", "ระยะเหล็กปลอกบริเวณอื่น", "5.2.8.3.4" if special else "5.2.7.3.3", s2, d / 2, "cm"))
                if special:
                    ch.append(_chk("legs", "Bars held by hoop corners or crossties", "จำนวนขาปลอกที่ยึดเหล็กนอน", "5.2.8.3.3, ACI 318-95 7.10.5.3", min(self._legs(rb)[0], 4), legs, "legs"))
                At = next((c["detail"]["At/s req (cm2/cm)"] for c in t["checks"] if c["id"] == "torsion"), 0.0)
                for where, s, lab, th in (("end", s1, "in the hinge zone", "ในช่วง 2h"), ("mid", s2, "between the hinge zones", "นอกช่วง 2h")):
                    if not r[where]:
                        continue
                    g = r[where][0]
                    Vs = min(max(legs * (Ab / s - At), 0.0) * fyt * d, lim["Vs max"])
                    ch.append(_chk(f"shear_{where}", f"Shear {lab} ({g['rule']})", f"แรงเฉือน{th}", ("5.2.8.4" if special else "5.2.7.2") + (" (Vc = 0)" if where == "end" and special and g["Vc"] == 0 else ""),
                                   g["V"] / K, PHI_V * (g["Vc"] + Vs) / K, "kN", {"Ve (kN)": g["V"] / K, "sway part (kN)": g["sway"] / K, "Vc (kN)": g["Vc"] / K, "Vs (kN)": Vs / K,
                                                                                   "clear span (m)": g["L"] / 100, "rule": g["rule"], "s (cm)": s}, g["combo"], where=g["where"]))
            for last in (True, False):
                for f in ("top", "bottom"):
                    sup = [s for m, s, e in self.ends if m == n and e is last]
                    if not sup or (not last and not special):
                        continue
                    s = min(sup, key=lambda s: s["w"])
                    nm = sets[f][1]
                    th = "บน" if f == "top" else "ล่าง"
                    if last:
                        ct = self.type_of(s["col"], "ct")
                        need, clause = hook_length(nm, fc, self.fy, lv)
                        room = hook_room(s["w"], self.cover, ct["rebar"]["tie_bar"] if ct else "RB9", split_set(ct["rebar"]["bars"])[1] if ct else "DB25")
                        ch.append(_chk("hook", f"Hook of the {f} bars in the end column, for fy", f"ของอเหล็ก{th}ในเสาริม รับแรงถึง fy", clause, need * 10, room * 10, "mm",
                                       {"column (mm)": s["w"] * 1000, "bar": nm}, where=s["col"].id))
                    else:
                        ch.append(_chk("through", f"Column depth for the {f} bars passing through, 20 db", f"ขนาดเสา ≥ 20 เท่าของเหล็ก{th}ที่ทะลุข้อต่อ", "5.2.10.1.4", 200 * BARS[nm][0], s["w"] * 1000, "mm", {"bar": nm},
                                       where=s["col"].id))
            if special:
                for m, s, _ in self.ends:
                    if m == n:
                        c2 = self._across(s["col"], s, t)
                        over = (t["b"] - c2) / 2
                        if over > 1e-6:
                            ch.append(_chk("overhang", "Beam wider than the column", "คานยื่นเลยขอบเสา", "5.2.8.1.4", over * 1000, min(c2, 0.75 * s["w"]) * 1000, "mm", where=s["col"].id))
            if hoop:
                rb.update(tie_bar=bar, tie_s=hoop["s_mid"], legs=legs, hoop=hoop)
                rb["stirrups"] = f"{bar} @ {spacing(hoop['s'])} m within {hoop['zone']:.2f} m of the supports, @ {spacing(hoop['s_mid'])} m elsewhere, {legs} legs" + (" (closed)" if rb.get("torsion") else "")
            t["util"] = t["checks"][0]["ratio"]
            it = _judge({"checks": ch})
            t["ductile"] = {"level": lv, **it, "Mn": [sag / KM, hog / KM], "n_spans": len(spans[n])}

    @staticmethod
    def _across(col, s, t) -> float:
        """Size of the column across the beam."""
        return col.width * col.depth / s["w"] if abs(col.width * col.depth / s["w"] - col.width) < 1e-6 or abs(col.width * col.depth / s["w"] - col.depth) < 1e-6 else min(col.width, col.depth)

    def _leg_y(self, rb, legs, t):
        """Positions of the inner legs across the beam: at the bars they hold, evenly spread otherwise."""
        want, ys = self._legs(rb)
        if legs == want:
            return [round(y, 4) for y in ys]
        half = t["b"] / 2 - self.cover / 100 - BARS[rb["tie_bar"]][0] / 200
        return [round(-half + 2 * half * k / (legs - 1), 4) for k in range(1, legs - 1)]

    # ------------------------------------------------------------------------------------------------ columns
    def _column_loads(self):
        """Axial range, analysis shear and shear with the seismic part doubled of every storey (kgf)."""
        self.cs = []
        for s in self.storeys:
            t = [self.type_of(m, "ct") for m in s["ms"]]
            if any(q is None for q in t):
                self.miss("columns", ", ".join(m.id for m, q in zip(s["ms"], t) if q is None), "the column fails its own design or has none: change its section first",
                          "เสาไม่ผ่านการออกแบบของตัวเอง ต้องแก้หน้าตัดก่อน")
                continue
            Pq, Pall, Vu, V2 = [], [0.0], {"y": 0.0, "z": 0.0}, {"y": 0.0, "z": 0.0}
            for m in s["ms"]:
                el = {c: r["elements"][m.id] for c, r in self.res["cases"].items() if m.id in r.get("elements", {})}
                arr = {k: {c: np.asarray(q[k], float) * K for c, q in el.items()} for k in ("N", "Vy", "Vz")}
                for _, fac in self.combos:
                    P = -sum((f * arr["N"][c] for c, f in fac.items() if c in arr["N"]), 0.0)
                    Pall += [float(np.max(P))]
                    if not self.quake & set(fac):
                        continue
                    Pq += [float(np.min(P)), float(np.max(P))]
                    for ax in "yz":
                        A = arr[f"V{ax}"]
                        g = sum((f * A[c] for c, f in fac.items() if c in A and c not in self.quake), 0.0)
                        e = sum((f * A[c] for c, f in fac.items() if c in A and c in self.quake), 0.0)
                        Vu[ax] = max(Vu[ax], float(np.max(np.abs(g + e))))
                        V2[ax] = max(V2[ax], float(np.max(np.abs(g + 2 * e))))
            if Pq:
                s.update(P=(min(Pq), max(Pq)), Pmax=max(Pall), Vu=Vu, V2=V2, types=list(OrderedDict.fromkeys(q["name"] for q in t)))
                self.cs.append(s)

    def _curves(self, t, k=1.0, tie=None):
        """Nominal curves about both axes for the bars of a column type: {"z": sway along local z (depth h), "y": along local y}."""
        rb = t["rebar"]
        n, bar = split_set(rb["bars"])
        key = (t["name"], rb["nb"], rb["nh"], bar, tie or rb["tie_bar"], k)
        if key not in self._cv:
            b, h = t["b"] * 100, t["h"] * 100
            db, ab = BARS[bar]
            pts = bar_positions(b, h, rb["nb"], rb["nh"], self.cover + BARS[tie or rb["tie_bar"]][0] + db / 2)
            self._cv[key] = {"z": Curve(b, h, [p[1] for p in pts], ab, t["fc"], self.fy * k), "y": Curve(h, b, [p[0] for p in pts], ab, t["fc"], self.fy * k)}
        return self._cv[key]

    def _cross(self, t, tie, every):
        """Crossties of a column: those ACI 318-95 7.10.5.3 asks for, or one at every bar between the corners (m)."""
        rb = t["rebar"]
        db = BARS[split_set(rb["bars"])[1]][0] / 100
        edge = self.cover / 100 + BARS[tie][0] / 100 + db / 2
        ys, zs = crossties(t["b"], t["h"], rb["nb"], rb["nh"], db, edge)
        if every:
            ys, zs = ([-w / 2 + edge + (w - 2 * edge) * k / (n - 1) for k in range(1, n - 1)] for w, n in ((t["b"], rb["nb"]), (t["h"], rb["nh"])))
        return ys, zs

    def _hoop_limits(self, t, tie, ys, zs):
        """Spacing limits (cm) in the hinge zone and elsewhere, and the hoop steel asked for per cm of spacing in each direction."""
        b, h, fc = t["b"] * 100, t["h"] * 100, t["fc"]
        db, (ds, _) = BARS[split_set(t["rebar"]["bars"])[1]][0], BARS[tie]
        fyh = GRADES[hoop_grade(tie, self.rc)]
        e = self.cover + ds / 2
        gap = lambda w, p: max(np.diff(sorted([-w / 2 + e, w / 2 - e, *[v * 100 for v in p]])))                  # noqa: E731
        xi = max(gap(b, ys), gap(h, zs))
        base = {"8 db": 8 * db, "24 dh": 24 * ds, "side / 2": min(b, h) / 2, "300 mm": 30.0}
        out = {"xi": float(xi), "Ash": {"z": 0.0, "y": 0.0}}
        if self.level == "special" or t["name"] in self.full:
            base = {"side / 4": min(b, h) / 4, "6 db": 6 * db, "s0 (5.2-16)": min(max(10 + (35 - xi) / 3, 10.0), 15.0)}
            r = b * h / ((b - 2 * self.cover) * (h - 2 * self.cover)) - 1
            for ax, bc in (("z", b - 2 * e), ("y", h - 2 * e)):                                                    # legs along z are spread over b
                out["Ash"][ax] = max(0.3 * r, 0.09) * bc * fc / fyh
            out["mid"] = min(6 * db, 15.0)
        else:
            out["mid"] = 2 * min(base.values())
        out["limits"], out["s"] = base, min(base.values())
        return out

    def _column_need(self, t, tie, ys, zs):
        """Shear design of all storeys of a type for one hoop: [(axis, row)] with the largest steel need first."""
        b, h, fc = t["b"] * 100, t["h"] * 100, t["fc"]
        dt, db = BARS[tie][0], BARS[split_set(t["rebar"]["bars"])[1]][0]
        cv = self._curves(t, 1.25 if self.level == "special" else 1.0, tie)
        rows = []
        for s in self.by_col.get(t["name"], []):
            Hc = max(s["Hc"], 0.1) * 100
            for ax, width, depth in (("z", b, h), ("y", h, b)):
                M = cv[ax].biggest(*s["P"])
                Vm, Vu = 2 * M / Hc, s["Vu"][ax]
                V, rule = Vm, "strength of both ends"
                if self.level != "special" and s["V2"][ax] < Vm:
                    V, rule = s["V2"][ax], "seismic force x 2"
                if Vu > V:
                    V, rule = Vu, "analysis"
                d = depth - self.cover - dt - db / 2
                P = s["P"][0]
                vc = 0.53 * math.sqrt(fc) * width * d * (max(1 + P / (35 * b * h), 0.0) if P < 0 else 1 + P / (140 * b * h))
                none = self.level == "special" and P < b * h * fc / 20
                rows.append({"ax": ax, "V": V, "Vc": 0.0 if none else vc, "Vc_mid": vc, "d": d, "width": width, "rule": rule, "M": M, "Hc": Hc, "P": P, "where": s["ms"][0].id,
                             "Vs": max(V / PHI_V - (0.0 if none else vc), 0.0), "Vs_mid": max(V / PHI_V - vc, 0.0)})
        return rows

    def _column_hoops(self, t, tie, every):
        ys, zs = self._cross(t, tie, every)
        lim = self._hoop_limits(t, tie, ys, zs)
        Ab, fyh = BARS[tie][1], GRADES[hoop_grade(tie, self.rc)]
        legs = {"z": 2 + len(ys), "y": 2 + len(zs)}
        rows = self._column_need(t, tie, ys, zs) if self.level != "ordinary" or t["name"] in self.short else []
        s1, s2, big = lim["s"], min(lim["mid"], t["rebar"]["tie_s0"] * 100), False
        if self.level == "ordinary":
            s1 = s2 = t["rebar"]["tie_s0"] * 100
        for r in rows:
            Av = legs[r["ax"]] * Ab * fyh * r["d"]
            root = math.sqrt(t["fc"]) * r["width"] * r["d"]
            big |= r["Vs"] > 2.1 * root
            s1 = min(s1, Av / r["Vs"] if r["Vs"] > 0 else math.inf, r["d"] / (4 if r["Vs"] > 1.1 * root else 2))
            s2 = min(s2, Av / r["Vs_mid"] if r["Vs_mid"] > 0 else math.inf, r["d"] / (4 if r["Vs_mid"] > 1.1 * root else 2))
        for ax in "zy":
            if lim["Ash"][ax] > 0:
                s1 = min(s1, legs[ax] * Ab / lim["Ash"][ax])
        if self.level != "ordinary":                                                   # the same hoops go through the joint: 5.2-6
            s1 = min(s1, min(legs.values()) * Ab * fyh / (3.5 * max(t["b"], t["h"]) * 100))
        s1 = 0.0 if big else floor_s(min(s1, t["rebar"]["tie_s0"] * 100))
        s2 = 0.0 if big else max(floor_s(s2), s1)
        return {"tie": tie, "every": every, "ys": ys, "zs": zs, "legs": legs, "s": s1, "s_mid": s1 if t["name"] in self.full else s2, "lim": lim, "rows": rows}

    def _pick_hoops(self, t):
        rb = t["rebar"]
        ties = [rb["tie0"]] + [b for b in self.o["hoops"] if BARS[b][0] > BARS[rb["tie0"]][0]]
        best = last = None
        for tie in ties:
            for every in (False, True):
                q = self._column_hoops(t, tie, every)
                last = q
                if q["s"] < self.o["s_min"] * 100 - 1e-9 or ((self.level == "special" or t["name"] in self.full) and q["lim"]["xi"] > 35 + 1e-9):
                    continue
                w = BARS[tie][1] * (2 * (t["b"] + t["h"]) + len(q["ys"]) * t["h"] + len(q["zs"]) * t["b"]) / q["s"]
                key = (q["s"] < self.o["s_good"] * 100 - 1e-9, w)
                if best is None or key < best[0]:
                    best = (key, q)
        return (best[1], True) if best else ({**last, "s": self.o["s_min"] * 100, "s_mid": self.o["s_min"] * 100}, False)

    def columns(self):
        self._cv: dict = {}
        self._column_loads()
        self.by_col: dict = {}
        for s in self.cs:
            for n in s["types"]:
                self.by_col.setdefault(n, []).append(s)
        self.short = {n for n, v in self.by_col.items() if any(s["Hc"] / max(self.ct[n]["b"], self.ct[n]["h"]) <= 5 for s in v)}       # 5.2.6 (b)
        for t in self.ct.values():
            t["rebar"] = dict(t["rebar"])
            t["rebar"].update(tie0=t["rebar"]["tie_bar"], tie_s0=t["rebar"]["tie_s"], bars0=t["rebar"]["bars"])
        self._full_height()
        self._joint_list()
        self.hoops = {n: self._pick_hoops(self.ct[n]) for n in self.by_col}
        if self.level == "special":
            for _ in range(3):                                                         # bigger hoops push the bars inwards: once more
                self._strong_columns()
                self._settle()
                if not any(r > 1 + 1e-9 for r in self._ratios()) or not self._heavier_left:
                    break
        else:
            self._settle()
        self._finish_columns()

    def _ratios(self):
        out = []
        for J in self.joints:
            for ax in J["dirs"]:
                r = self._strong(J, ax) if ax not in J["walled"] else None
                if r:
                    out.append(r["ratio"])
        return out

    def _settle(self):
        """Hoops of every type, then more bars where a type no longer passes with the bars pushed in by bigger hoops."""
        for n in self.by_col:
            t = self.ct[n]
            for _ in range(12):
                self.hoops[n] = self._pick_hoops(t)
                rb, tie = t["rebar"], self.hoops[n][0]["tie"]
                if tie == rb["tie0"] and rb["bars"] == rb["bars0"]:
                    break
                got = self._pm(t, tie)
                if got is None or got[0]["ratio"] <= 1 + 1e-9:
                    break
                more = self._heavier(t, 0.06)                                     # 5.2.7.4.6, 5.2.9.3.1
                if not more:
                    break
                self._set_bars(t, more[0], tie)

    def _set_bars(self, t, pick, tie):
        As, _, nb, nh, bar = pick
        db = BARS[bar][0]
        pts = bar_positions(t["b"] * 100, t["h"] * 100, nb, nh, self.cover + BARS[tie][0] + db / 2)
        t["rebar"].update(bars=f"{len(pts)}-{bar}", nb=nb, nh=nh, As_cm2=As, rho_percent=100 * As / (t["b"] * t["h"] * 1e4), layout=f"{nb} per b-face × {nh} per h-face",
                          sketch=[[y / 100, z / 100, db / 100] for y, z in pts])

    def _full_height(self):
        """Columns that carry a wall ending above the ground (5.2.9.4.5): hoops over the whole height; their forces need the overstrength factor."""
        if not self.wln:
            return
        from .wall_design import wall_piers
        try:
            piers, _ = wall_piers(self.model, self.res)
        except (ValueError, KeyError):
            return
        for P in piers:
            if P.on_ground or P.below:
                continue
            for s in self.cs:
                x = np.array([*s["ms"][0].a[:2], P.z0])
                if abs(s["z1"] - P.z0) < 0.02 and abs(x @ P.n - P.d) < 0.02 and P.s0 - 0.02 <= x @ P.ex <= P.s1 + 0.02:
                    for n in s["types"]:
                        self.full[n] = "carries a wall that ends above the ground (5.2.9.4.5)"
                    self.miss("columns", ", ".join(m.id for m in s["ms"]), "the column carries a wall that ends above the ground: its forces need the overstrength factor (2.5.3), which is not applied",
                              "เสารองรับกำแพงที่ไม่ต่อเนื่องถึงฐานราก แรงต้องคูณตัวประกอบกำลังส่วนเกิน (ข้อ 2.5.3) ซึ่งโปรแกรมยังไม่ได้คูณ")

    def _finish_columns(self):
        lv = self.level
        for n, sts in self.by_col.items():
            t, (q, fits) = self.ct[n], self.hoops[n]
            rb, b, h, fc = t["rebar"], t["b"] * 100, t["h"] * 100, t["fc"]
            nbar, bar = split_set(rb["bars"])
            strict = lv == "special" or n in self.full
            Ab, fyh = BARS[q["tie"]][1], GRADES[hoop_grade(q["tie"], self.rc)]
            changed = q["tie"] != rb["tie0"] or rb["bars"] != rb["bars0"]
            ch = []
            rho = nbar * BARS[bar][1] / (b * h)
            if lv != "ordinary":
                ch.append(_chk("rho_max", "Steel ratio of the column, at most 6 %", "อัตราส่วนเหล็กยืน 1-6 %", "5.2.9.3.1" if lv == "special" else "5.2.7.4.6", 100 * rho, 6.0, "%", {"rho (%)": 100 * rho, "min (%)": 1.0},
                               ratio=max(rho / 0.06, 0.01 / rho if rho < 0.01 - 1e-9 else 0)))
            if lv == "special":
                ch.append(_chk("side", "Least side of the column", "ด้านแคบของเสา ≥ 300 มม.", "5.2.9.1 (ก)", 300, min(b, h) * 10, "mm"))
                ch.append(_chk("sides", "Ratio of the sides", "อัตราส่วนด้านแคบต่อด้านกว้าง ≥ 0.4", "5.2.9.1 (ข)", 0.4, min(b, h) / max(b, h), ""))
            hoop = None
            if lv != "ordinary" or n in self.short:
                Hs = [s["Hc"] * 100 for s in sts]
                l0 = max(max(Hs) / 6, b, h, 50.0)
                l0 = math.ceil(l0 / 5 - 1e-9) * 5.0
                full = n in self.full or lv == "ordinary"
                s1, s2 = q["s"], q["s_mid"]
                first = min(5.0, s1 / 2)
                hoop = {"bar": q["tie"], "grade": hoop_grade(q["tie"], self.rc), "s": s1 / 100, "s_mid": s2 / 100, "zone": l0 / 100, "first": first / 100, "full": self.full.get(n) or ("ordinary frame" if full else None),
                        "cross": [[round(v, 4) for v in q["ys"]], [round(v, 4) for v in q["zs"]]], "legs": [q["legs"]["z"], q["legs"]["y"]], "ok": fits, "lap_s": s1 / 100 if strict else s2 / 100, "lap": 1.3 * ld_straight(bar, fc, self.fy) / 100, "rule": "l0"}
                lim = q["lim"]
                if lv != "ordinary":
                    ch.append(_chk("hoop_s", "Hoop spacing within l0 of the joints", "ระยะเหล็กปลอกภายใน l0", "5.2.9.4.2" if strict else "5.2.7.4.1", s1, lim["s"], "cm", {f"{k} (cm)": v for k, v in lim["limits"].items()}))
                    ch.append(_chk("tie_s", "Tie spacing elsewhere", "ระยะเหล็กปลอกบริเวณอื่น", "5.2.9.4.6" if strict else "5.2.7.4.5", s2, lim["mid"], "cm"))
                if strict:
                    ch.append(_chk("legs", "Distance between hoop legs and crossties", "ระยะห่างขาปลอกและเหล็กยึดขวาง ≤ 350 มม.", "5.2.9.4.3", lim["xi"] * 10, 350, "mm"))
                    for ax in "zy":
                        ch.append(_chk(f"ash_{ax}", f"Confining steel Ash, force along the {'h' if ax == 'z' else 'b'} side", f"เหล็กโอบรัด Ash แรงตามด้าน {'h' if ax == 'z' else 'b'}", "5.2.9.4.1 (5.2-14, 5.2-15)", lim["Ash"][ax] * s1,
                                       q["legs"][ax] * Ab, "cm²", {"legs": q["legs"][ax], "s (cm)": s1}))
                for ax in "zy":
                    rows = [r for r in q["rows"] if r["ax"] == ax]
                    if not rows:
                        continue
                    for where, s, key, vck in (("end", s1, "Vs", "Vc"), ("mid", s2, "Vs_mid", "Vc_mid")):
                        if where == "mid" and full:
                            continue
                        g = max(rows, key=lambda r: r[key])
                        if g[key] <= 0:
                            g = max(rows, key=lambda r: r["V"] / max(r[vck], 1.0))
                        Vs = min(q["legs"][ax] * Ab * fyh * g["d"] / s, 2.1 * math.sqrt(fc) * g["width"] * g["d"])
                        ch.append(_chk(f"shear_{where}", f"Shear along the {'h' if ax == 'z' else 'b'} side, {'within l0' if where == 'end' else 'elsewhere'} ({g['rule']})",
                                       f"แรงเฉือนตามด้าน {'h' if ax == 'z' else 'b'} {'ภายใน l0' if where == 'end' else 'บริเวณอื่น'}", ("5.2.9.5" if lv == "special" else "5.2.7.2") + (" (Vc = 0)" if g[vck] == 0 else ""),
                                       g["V"] / K, PHI_V * (g[vck] + Vs) / K, "kN",
                                       {"2 M / Hc (kN)": 2 * g["M"] / g["Hc"] / K, "M (kN·m)": g["M"] / KM, "clear height (m)": g["Hc"] / 100, "least Pu (kN)": g["P"] / K, "Vc (kN)": g[vck] / K, "Vs (kN)": Vs / K,
                                        "rule": g["rule"], "s (cm)": s}, where=g["where"]))
                rb.update(tie_bar=q["tie"], tie_s=s2 / 100, hoop=hoop, ties=f"{q['tie']} @ {spacing(s1 / 100)} m within {l0 / 100:.2f} m of the joints, @ {spacing(s2 / 100)} m elsewhere" if not full else
                          f"{q['tie']} @ {spacing(s1 / 100)} m over the whole height")
                if q["tie"] != rb["tie0"]:
                    db = BARS[bar][0]
                    rb["sketch"] = [[y / 100, z / 100, db / 100] for y, z in bar_positions(b, h, rb["nb"], rb["nh"], self.cover + BARS[q["tie"]][0] + db / 2)]
            elif lv == "ordinary":
                ch.append(_chk("short", "Slender enough: no shear rule of 5.2.6 (ข)", "เสาไม่สั้น (ความสูงช่องว่างต่อด้านยาว > 5) ไม่ต้องใช้ข้อ 5.2.6 (ข)", "5.2.6 (ข)", 5.0, min(s["Hc"] for s in sts) / max(t["b"], t["h"]), ""))
            if changed:
                self._recheck(t)
            t["ductile"] = {"level": lv, **_judge({"checks": ch}), "Hc": max(s["Hc"] for s in sts), "more_bars": rb["bars0"] if rb["bars"] != rb["bars0"] else None}

    def _recheck(self, t):
        worst = self._pm(t, t["rebar"]["tie_bar"])
        if worst:
            t.update(checks=worst, util=worst[0]["ratio"], status="ok" if worst[0]["ratio"] <= 1 + 1e-9 else "fail")

    def _pm(self, t, tie):
        """Strength checks (P-M, shear) of the member of a type that is worst with its new bars or hoops, largest ratio first."""
        els = {e["id"]: e for e in self.model["elements"]}
        rb = t["rebar"]
        L = {m.id: m.L for m in self.ctx.members}
        opt = {**self.rc, "column_bars": [split_set(rb["bars"])[1]], "column_layouts": [(rb["nb"], rb["nh"])], "column_tie": tie}
        worst = None
        for i in t["members"]:
            f, kl = column_forces(member_combinations(self.res, self.combos, i, self.dead), els[i])
            try:
                ch, _, _ = design_column(t["b"] * 100, t["h"] * 100, f, t["fc"], self.fy, GRADES[hoop_grade(tie, self.rc)], opt, L[i] * 100 * kl)
            except NotCovered as exc:
                self.miss("columns", i, str(exc))
                continue
            ch.sort(key=lambda c: -c["ratio"])
            if worst is None or ch[0]["ratio"] > worst[0]["ratio"]:
                worst = ch
        return worst

    # ------------------------------------------------------------------------------------------------ joints
    def _joint_list(self):
        """Joints of the frames: {"node", "col": storey below, "up": storey above, "dirs": {axis: {"h", "b", "sides": {-1 / 1: beam}}}}."""
        at: dict = {}
        for m in self.ctx.members:
            for n in (m.i, m.j):
                at.setdefault(n, []).append(m)
        walls = []
        if self.model.get("walls"):
            for w in self.model["walls"]:
                C = np.array([self.ctx.xyz[c] for c in w["corners"]])
                e = max(((a, b) for a in C for b in C), key=lambda q: math.hypot(*(q[0] - q[1])[:2]))
                walls.append((e[0][:2], e[1][:2], C[:, 2].min(), C[:, 2].max()))
        self.joints = []
        for s in self.cs:
            node, col = s["top"], s["ms"][-1]
            beams = [m for m in at[node] if m.type == "beam" and m.horiz and m.rc]
            other = [m for m in at[node] if m not in beams and not m.vert and m.type != "column"]
            if not beams:
                z = s["z1"]
                if not other and any(any(math.hypot(*(self.ctx.xyz[c] - self.ctx.xyz[node])[:2]) < 0.02 and abs(self.ctx.xyz[c][2] - z) < 0.02 for c in q["corners"]) for q in self.model.get("slabs", [])):
                    self.miss("joints", f"joint {node}", "slab on a column without beams (flat plate): 5.2.12 is not covered", "พื้นไร้คานบนหัวเสา: ยังไม่ครอบคลุมข้อ 5.2.12")
                continue
            if any(m.rc for m in other):
                self.miss("joints", f"joint {node}", "a sloping concrete member meets the column: the joint is not checked", "มีชิ้นส่วนคอนกรีตเอียงเข้ามาที่ข้อต่อ ยังไม่ได้ตรวจ")
                continue
            if any(m.ng or self.type_of(m) is None for m in beams):
                self.miss("joints", f"joint {node}", "a beam of the joint fails its own design or has none", "คานที่ข้อต่อไม่ผ่านการออกแบบของตัวเอง")
                continue
            up = s["up"] if s["up"] in self.cs else None
            if s["up"] is not None and up is None:
                self.miss("joints", f"joint {node}", "the column above has no design", "เสาชั้นบนยังไม่มีผลออกแบบ")
                continue
            J = {"node": node, "s": s, "up": up, "dirs": {}, "skew": False}
            axes = {"z": col.ez[:2], "y": col.ey[:2]}
            for m in beams:
                d = (m.b - m.a)[:2] * (1 if m.i == node else -1) / m.L
                ax = next((k for k, v in axes.items() if abs(abs(float(d @ v)) - 1) < 4e-3), None)
                if ax is None:
                    J["skew"] = True
                    break
                sg = 1 if float(d @ axes[ax]) > 0 else -1
                J["dirs"].setdefault(ax, {})[sg] = m
            if J["skew"]:
                self.miss("joints", f"joint {node}", "a beam meets the column at an angle: the joint is not checked", "คานเข้าเสาในแนวเฉียง ยังไม่ได้ตรวจข้อต่อ")
                continue
            p = self.ctx.xyz[node][:2]
            J["walled"] = [ax for ax, v in axes.items() if any(z0 < s["z1"] - 0.02 and z1 > s["z0"] + 0.02 and self._on(p, a, b) and abs(abs(float((b - a) @ v)) / max(float(np.hypot(*(b - a))), 1e-9) - 1) < 4e-3
                                                               for a, b, z0, z1 in walls)]
            self.joints.append(J)

    @staticmethod
    def _on(p, a, b) -> bool:
        L = float(np.hypot(*(b - a)))
        if L < 1e-6:
            return False
        t = float((p - a) @ (b - a)) / L
        return -0.02 <= t <= L + 0.02 and abs((b - a)[0] * (p - a)[1] - (b - a)[1] * (p - a)[0]) / L < 0.02

    def _slab_steel(self, J, m, sg_vec, hf_only=False):
        """(area cm2 in terms of the main bars' fy, depth from the bottom of the beam) of slab bars parallel to the beam within the flange (ACI 318-95 8.10)."""
        node = self.ctx.xyz[J["node"]]
        d = sg_vec
        n = np.array([-d[1], d[0]])
        t = self.type_of(m)
        Ln = max((q.L / 100 for q in self.sp if any(m in p["ms"] for p in q.sp["parts"])), default=m.L)
        sides, note = [], None
        for sg in (1, -1):
            p = node[:2] + 0.35 * d + sg * (t["b"] / 2 + 0.10) * n
            for s in self.model.get("slabs", []):
                C = np.array([self.ctx.xyz[c] for c in s["corners"]])
                if abs(C[:, 2] - node[2]).max() > 0.02 or not _inside(p, C[:, :2]):
                    continue
                along = float(np.ptp(C[:, :2] @ d))
                across = float(np.ptp(C[:, :2] @ n))
                hf = float(s.get("thickness", 0.12))
                g = (self.ctx.slab_mark.get(s["id"]) or (None, None, None))[2]
                rb = (g or {}).get("rebar") or {}
                q = rb.get("S_top" if along <= across else "L_top")
                if q:
                    fys = GRADES.get(((self.sdn or {}).get("options") or {}).get("grade", self.rc["main_grade"]), self.fy)
                    a = BARS[q["bar"]][1] * 100 / q["s"] * fys / self.fy
                else:
                    a, note = 0.0018 * hf * 100 * 100, "assumed 0.0018"
                sides.append((hf, across, a))
                break
        if not sides:
            return 0.0, 0.0, None
        A = 0.0
        for hf, across, a in sides:
            clear = (across - t["b"]) / 2
            over = min(8 * hf, (Ln / 4 - t["b"]) / 2, clear) if len(sides) == 2 else min(6 * hf, Ln / 12, clear)
            A += a * max(over, 0.0)
        return A, t["h"] * 100 - 3.0, note

    def _strong(self, J, ax):
        """Sum of column strengths against 6/5 of the beam strengths for both sway directions; None when the rule does not apply."""
        if J["s"]["Pmax"] <= self._pu_limit(J["s"]) and (J["up"] is None or J["up"]["Pmax"] <= self._pu_limit(J["up"])):
            return None
        sides = J["dirs"][ax]
        col = J["s"]["ms"][-1]
        v = {"z": col.ez[:2], "y": col.ey[:2]}[ax]
        Mb, As = {}, 0.0
        note = None
        for sg, m in sides.items():
            t = self.type_of(m)
            a, dp, nt = self._slab_steel(J, m, sg * np.asarray(v, float))
            note, As = nt or note, max(As, a)
            Mb[sg] = beam_mn(t["b"] * 100, t["h"] * 100, t["rebar"], t["fc"], self.fy, (a, dp))
        S = max(Mb.get(1, (0, 0))[0] + Mb.get(-1, (0, 0))[1], Mb.get(1, (0, 0))[1] + Mb.get(-1, (0, 0))[0])
        Mc = [self._curves(self.ct[q["types"][k]], 1.0, self.hoops[q["types"][k]][0]["tie"])[ax].smallest(*q["P"]) for q, k in ((J["s"], -1), (J["up"], 0)) if q]
        return {"Mc": Mc, "Mb": S, "As": As, "note": note, "ratio": 1.2 * S / max(sum(Mc), 1e-9)}

    def _pu_limit(self, s):
        t = self.ct[s["types"][0]]
        return 0.1 * t["b"] * t["h"] * 1e4 * t["fc"]

    def _heavier(self, t, most=0.04):
        """Layouts of the column with more steel than now, up to ``most`` (4 %: 8 % at the laps), lightest first."""
        b, h = t["b"] * 100, t["h"] * 100
        now = split_set(t["rebar"]["bars"])
        As0 = now[0] * BARS[now[1]][1]
        out = []
        for bar in self.rc["column_bars"]:
            db, ab = BARS[bar]
            edge = self.cover + BARS[t["rebar"]["tie_bar"]][0] + db / 2
            for nb, nh in column_layouts():
                n = 2 * nb + 2 * nh - 4
                As = n * ab
                gb, gh = (b - 2 * edge) / (nb - 1), (h - 2 * edge) / (nh - 1)
                if As <= As0 + 1e-9 or As / (b * h) > most or min(gb, gh) - db < max(1.5 * db, 4.0) or max(gb, gh) > 35:
                    continue
                if BARS[bar][0] > BARS[now[1]][0] and h < 40 and BARS[bar][0] > 2.5:
                    continue
                out.append((As, abs(nb * h - nh * b), nb, nh, bar))
        return sorted(out)

    def _strong_columns(self):
        """More bars in the columns of joints where the beams are stronger; the old bars return where that does not help."""
        dead: set = set()
        for _ in range(200):
            todo = {}
            for J in self.joints:
                for ax in J["dirs"]:
                    if ax in J["walled"]:
                        continue
                    r = self._strong(J, ax)
                    if r and r["ratio"] > 1 + 1e-9:
                        for q, k in ((J["s"], -1), (J["up"], 0)):
                            if q and q["types"][k] not in dead:
                                todo[q["types"][k]] = max(todo.get(q["types"][k], 0), r["ratio"])
            if not todo:
                break
            for n, ratio in todo.items():
                t = self.ct[n]
                opts = self._heavier(t)
                now = split_set(t["rebar"]["bars"])
                want = now[0] * BARS[now[1]][1] * (1 + 0.5 * (ratio - 1))
                pick = next((o for o in opts if o[0] >= want), max(opts) if opts else None)
                if pick is None:
                    dead.add(n)
                    continue
                self._set_bars(t, pick, self.hoops[n][0]["tie"])
        self._heavier_left = set(self.by_col) - dead
        failing = set()
        for J in self.joints:
            for ax in J["dirs"]:
                r = self._strong(J, ax) if ax not in J["walled"] else None
                if r and r["ratio"] > 1 + 1e-9:
                    failing |= {q["types"][k] for q, k in ((J["s"], -1), (J["up"], 0)) if q}
        for n in failing:                                                              # 5.2.9.2.3: hoops over the whole height
            self.full[n] = "weaker than the beams (5.2.9.2.3)"

    def _ties_at(self, J):
        return self.ct[J["s"]["types"][-1]]

    def finish_joints(self):
        """Group equal joints and check them."""
        lv, special = self.level, self.level == "special"
        if lv == "ordinary":
            return []
        fs = 1.25 * self.fy if special else self.fy
        groups: OrderedDict = OrderedDict()
        for J in self.joints:
            t, tu = self._ties_at(J), self.ct[J["up"]["types"][0]] if J["up"] else None
            sig = [t["name"], tu["name"] if tu else ""]                                                               # mirrored joints are equal
            ch = []
            deep = max(m.depth for d in J["dirs"].values() for m in d.values())
            col = J["s"]["ms"][-1]
            face = {"z": (t["b"], tu["b"] if tu else t["b"]), "y": (t["h"], tu["h"] if tu else t["h"])}          # width of the face that beams along ax meet
            conf = {}
            for ax, sides in J["dirs"].items():
                for sg, m in sides.items():
                    q = self.type_of(m)
                    conf[(ax, sg)] = q["b"] >= 0.75 * max(face[ax]) - 1e-6 and q["h"] >= 0.75 * deep - 1e-6
            nc = sum(conf.values())
            both = any(conf.get((ax, 1)) and conf.get((ax, -1)) for ax in "zy")
            k, case, case_th = (5.4, "beams on 4 sides", "คานยึดรัด 4 ด้าน") if nc == 4 else (4.0, "beams on 3 or 2 opposite sides", "คานยึดรัด 3 ด้าน หรือ 2 ด้านตรงข้าม") if nc >= 3 or both else (3.2, "other joints", "ข้อต่ออื่น ๆ")
            dirs = {}
            for ax, sides in sorted(J["dirs"].items(), reverse=True):
                bt = {sg: self.type_of(m) for sg, m in sides.items()}
                sig += [ax, tuple(sorted(q["name"] for q in bt.values())), ax in J["walled"]]
                if ax in J["walled"]:
                    continue
                hj = min(t["h"], tu["h"] if tu else 9e9) if ax == "z" else min(t["b"], tu["b"] if tu else 9e9)
                bc = min(face[ax])
                bb = min(q["b"] for q in bt.values())
                x = max(bc - bb, 0.0) / 2
                bj = min(bb + hj, bb + 2 * x, bc)
                Aj = hj * bj * 1e4
                M = {sg: self.Mpr[q["name"]] for sg, q in bt.items()}
                web = {sg: 2 * n * BARS[nm][1] for sg, q in bt.items() if q["rebar"].get("side") for n, nm in [split_set(q["rebar"]["side"])]}       # torsion bars on both sides yield too
                best = None
                for s1, s2 in ((1, -1), (-1, 1)):                                                                   # hogging on side s1, sagging on side s2
                    T1 = bt[s1]["rebar"]["top_As_cm2"] * fs if s1 in bt else 0.0
                    T2 = bt[s2]["rebar"]["bottom_As_cm2"] * fs if s2 in bt else 0.0
                    Ts = max(web.get(s1, 0.0), web.get(s2, 0.0)) * fs                                                  # above or below the side bars of the other beam
                    Mb = (M[s1][1] if s1 in M else 0.0) + (M[s2][0] if s2 in M else 0.0)
                    H = ((J["s"]["z1"] - J["s"]["z0"]) + (J["up"]["z1"] - J["up"]["z0"])) / 2 * 100 if J["up"] else 0.0
                    Vcol = Mb / H if H else 0.0
                    if best is None or T1 + T2 + Ts - Vcol > best["V"]:
                        best = {"V": T1 + T2 + Ts - Vcol, "T1": T1, "T2": T2, "Ts": Ts, "Vcol": Vcol}
                cap = PHI_J * k * math.sqrt(t["fc"]) * Aj
                side = "h" if ax == "z" else "b"
                ch.append(_chk("shear", f"Joint shear along the {side} side of the column", f"แรงเฉือนในข้อต่อ แรงตามด้าน {side} ของเสา", "5.2.10.1, 5.2.10.3" if special else "5.2.7.5", best["V"] / K, cap / K, "kN",
                               {"T1 top bars (kN)": best["T1"] / K, "T2 bottom bars (kN)": best["T2"] / K, **({"side bars (kN)": best["Ts"] / K} if best["Ts"] else {}), "column shear (kN)": best["Vcol"] / K, "Aj (cm²)": Aj, "effective width (cm)": bj * 100, "coefficient": k,
                                "case": case, "fs (ksc)": fs}, where=J["node"]))
                need = best["V"] / cap
                if need > 1:
                    ch[-1]["advice"] = {"Aj": Aj * need, "side": math.ceil(math.sqrt(Aj * need) / 5) * 50, "fc": t["fc"] * need ** 2}
                if special:
                    r = self._strong(J, ax)
                    if r:
                        ch.append(_chk("strong", f"Columns stronger than beams, sway along the {side} side", f"เสาแข็งแรงกว่าคาน ทิศตามด้าน {side}", "5.2.9.2.2 (5.2-11)", 1.2 * r["Mb"] / KM, sum(r["Mc"]) / KM, "kN·m",
                                       {"sum Mnc (kN·m)": sum(r["Mc"]) / KM, "sum Mnb (kN·m)": r["Mb"] / KM, "slab bars in the flange (cm²)": r["As"], **({"slab bars": r["note"]} if r["note"] else {})}, where=J["node"]))
                dirs[side] = {"Aj": Aj, "V": best["V"] / K, "cap": cap / K, "beams": {str(sg): q["name"] for sg, q in bt.items()}}
            q, fits = self.hoops[t["name"]]
            Ab, fyh, s = BARS[q["tie"]][1], GRADES[hoop_grade(q["tie"], self.rc)], q["s"]
            c1 = max(t["b"], t["h"]) * 100
            if special:
                rq = max((q["lim"]["Ash"][ax] * s / (q["legs"][ax] * Ab) for ax in "zy"), default=0.0)
                ch.append(_chk("joint_ties", "Hoops through the joint, as at the column ends", "เหล็กปลอกในข้อต่อ เท่ากับที่ปลายเสา", "5.2.10.2.1", rq, 1.0, "ratio", {"s (cm)": s}, ratio=max(rq, s / q["lim"]["s"])))
            else:
                ch.append(_chk("joint_ties", "Ties in the joint", "เหล็กปลอกในข้อต่อ", "5.2.7.4.4 (5.2-6)", 3.5 * c1 * s / fyh, min(q["legs"].values()) * Ab, "cm²", {"c1 (cm)": c1, "s (cm)": s}))
            it = groups.get(tuple(sig))
            if it is None:
                it = groups[tuple(sig)] = {"column": t["name"], "above": tu["name"] if tu else None, "nodes": [], "xyz": [], "checks": [], "case": case, "case_th": case_th, "k": k, "dirs": dirs, "depth": deep,
                                           "ties": {"bar": q["tie"], "s": s / 100, "n": max(math.ceil(deep * 100 / s) - 1, 1), "legs": [q["legs"]["z"], q["legs"]["y"]]}, "walled": J["walled"], "axes": [col.ey[:2].tolist(), col.ez[:2].tolist()],
                                           "b": t["b"], "h": t["h"], "beams": {f"{'h' if ax == 'z' else 'b'}{'+' if sg > 0 else '-'}": self.type_of(m)["name"] for ax, d in J["dirs"].items() for sg, m in d.items()}}
            it["nodes"].append(J["node"])
            it["xyz"].append([round(float(v), 3) for v in self.ctx.xyz[J["node"]]])
            for c in ch:                                                                                              # the worst of equal joints
                o = next((o for o in it["checks"] if o["id"] == c["id"] and o["name"] == c["name"]), None)
                if o is None:
                    it["checks"].append(c)
                elif c["ratio"] > o["ratio"]:
                    it["checks"][it["checks"].index(o)] = c
                    for sd, v in dirs.items():
                        if f"the {sd} side" in c["name"] and c["id"] == "shear":
                            it["dirs"][sd] = v
        out = []
        for i, g in enumerate(groups.values()):
            out.append(_judge({**g, "name": f"J{i + 1}", "n": len(g["nodes"])}))
        return out


def _inside(p, C) -> bool:
    """Point in a convex or concave polygon (plan)."""
    odd = False
    for (x0, y0), (x1, y1) in zip(C, np.roll(C, -1, axis=0)):
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
            odd = not odd
    return odd


# ------------------------------------------------------------------------------------------------------------------- the design
CLAUSES = [                       # (clause, English, Thai): in the standard, not checked here
    ("2.3.5", "dual systems: the frame alone takes at least 25 % of the seismic force", "ระบบผสม: โครงต้านแรงดัดต้องรับได้อย่างน้อย 25 % ของแรงแผ่นดินไหว"),
    ("2.5.3, 5.2.9.4.5", "overstrength forces of columns under walls that stop above the ground", "แรงคูณกำลังส่วนเกินของเสาใต้กำแพงที่ไม่ต่อเนื่อง"),
    ("2.11.5, 5.2.2", "members outside the seismic system under the design displacement", "ชิ้นส่วนที่ไม่เป็นส่วนของระบบต้านแผ่นดินไหว ภายใต้การเคลื่อนที่ออกแบบ"),
    ("5.2.3, 5.2.4", "seismic details of piles", "รายละเอียดเหล็กเสริมเสาเข็ม"),
    ("5.2.5", "columns beside masonry walls (short columns); masonry is not in the model", "เสาที่ติดกับผนังอิฐก่อ (เสาสั้น) เพราะโมเดลไม่มีผนังอิฐ"),
    ("5.2.7.4.3, 5.2.9.4.1 (1)", "spiral columns", "เสาปลอกเกลียว"),
    ("5.2.11.7", "coupling beams", "คานยึดควบ"),
    ("5.2.12", "flat plates as part of the frame", "แผ่นพื้นไร้คานที่เป็นส่วนของโครงต้านแรงดัด"),
]


def _notes(lv, opt, frame) -> tuple[list[str], list[str]]:
    en, th = [], []

    def add(a, b):
        en.append(a), th.append(b)
    if lv["frame"] in ("intermediate", "special"):
        add("Beam bars are constant along each type. The design shear uses the strengths of the bars actually provided at both ends of the clear span plus the gravity shear of the seismic combinations.",
            "เหล็กคานใช้เท่ากันตลอดช่วงของแต่ละแบบ แรงเฉือนออกแบบคิดจากกำลังดัดของเหล็กที่ใส่จริงที่ปลายทั้งสอง รวมกับแรงเฉือนจากน้ำหนักบรรทุกในชุดแรงแผ่นดินไหว")
        add("Hoops: 135-degree hooks, 6 db and at least 75 mm (5.2.7.6). The hoops of the column ends go on through the joint.",
            "เหล็กปลอก: ของอ 135 องศา ยาว 6 db และไม่น้อยกว่า 75 มม. (ข้อ 5.2.7.6) เหล็กปลอกที่ปลายเสาใส่ต่อเนื่องผ่านข้อต่อ")
        add("Inner legs of beam hoops go around main bars. Where a leg meets no main bar at the top or bottom, add a DB12 hanger bar there (practice, not in the bar quantities).",
            "ขาในของเหล็กปลอกคานต้องเกี่ยวเหล็กแกน ตำแหน่งที่ไม่มีเหล็กแกนด้านบนหรือล่างให้เสริมเหล็กยึด DB12 (แนวปฏิบัติ ไม่ได้นับในปริมาณเหล็ก)")
        add("Crossties of columns count for shear and confinement; they have the size and spacing of the hoops.", "เหล็กยึดขวางของเสานำมาคิดกำลังเฉือนและการโอบรัด ใช้ขนาดและระยะเท่าเหล็กปลอก")
        add("Joint shear: the top, bottom and side bars of the beams at yield, less the shear of the column. Figure 5.2-5 shows top and bottom bars only; side bars for torsion yield too and are counted, which is safer. Slab bars are not counted there.",
            "แรงเฉือนในข้อต่อ: เหล็กบน เหล็กล่าง และเหล็กข้างของคานรับแรงถึงจุดคราก หักด้วยแรงเฉือนของเสา รูปที่ 5.2-5 แสดงเฉพาะเหล็กบนและล่าง แต่เหล็กข้างรับแรงบิดก็ครากด้วย จึงนับรวมซึ่งปลอดภัยกว่า ส่วนเหล็กของพื้นไม่ได้นับ")
    if lv["frame"] == "intermediate":
        add("Shear of beams and columns: the smaller of the shear from the strengths at both ends (5.2.7.2.1) and the shear with the seismic force doubled (5.2.7.2.2), never below the analysis.",
            "แรงเฉือนคานและเสา: ใช้ค่าน้อยระหว่างแรงเฉือนจากกำลังดัดที่ปลาย (ข้อ 5.2.7.2.1) กับแรงเฉือนเมื่อคูณแรงแผ่นดินไหว 2 เท่า (ข้อ 5.2.7.2.2) แต่ไม่น้อยกว่าผลวิเคราะห์")
        add("The standard gives no hook length for intermediate frames. Hooks are checked for the full fy by ACI 318-95 12.5 with the factor 0.7 for hooks inside the column bars.",
            "มาตรฐานไม่ได้กำหนดระยะของอสำหรับความเหนียวปานกลาง โปรแกรมตรวจที่ fy เต็มตาม ACI 318-95 ข้อ 12.5 โดยใช้ตัวลด 0.7 สำหรับของอที่อยู่ในเหล็กเสา")
        add("Joint ties (5.2-6): the text does not define c1. The larger side of the column is used for both directions.", "เหล็กปลอกในข้อต่อ (สมการ 5.2-6): ตัวมาตรฐานไม่ได้นิยาม c1 โปรแกรมใช้ด้านยาวของเสาทั้งสองทิศทาง")
    if lv["frame"] == "special":
        add("Vc of beams in the hinge zone is zero when the sway part is at least half of the design shear and Pu < Ag fc'/20. The printed text of 5.2.8.4.2 for beams asks for the whole shear; the half of ACI 318 and of 5.2.9.5.3 is used, which is safer.",
            "กำลังเฉือนคอนกรีตของคานในช่วง 2h เป็นศูนย์เมื่อแรงเฉือนจากแผ่นดินไหวตั้งแต่ครึ่งหนึ่งของแรงเฉือนออกแบบและ Pu < Ag fc'/20 ข้อความในข้อ 5.2.8.4.2 เขียนว่าตั้งแต่ค่าทั้งหมด โปรแกรมใช้ครึ่งหนึ่งตาม ACI 318 และข้อ 5.2.9.5.3 ซึ่งปลอดภัยกว่า")
        add("Column shear: the probable strength of the column itself at both ends. The limit by the strength of the beams (ACI 318) is not used.", "แรงเฉือนเสา: ใช้กำลังดัดที่เป็นไปได้ของตัวเสาเองทั้งสองปลาย ไม่ใช้ค่าจำกัดจากกำลังคานตาม ACI 318")
        add("Columns get up to 4 % of bars to be stronger than the beams (8 % where bars lap). The rule is for columns with Pu > Ag fc'/10; hoops follow the column rules at any axial force.",
            "เพิ่มเหล็กเสาได้ถึง 4 % เพื่อให้เสาแข็งแรงกว่าคาน (8 % ที่ตำแหน่งทาบ) ข้อนี้ใช้กับเสาที่ Pu > Ag fc'/10 ส่วนเหล็กปลอกใช้ข้อกำหนดเสาทุกค่าแรงอัด")
        add("Slab bars parallel to a beam within the flange width of ACI 318-95 8.10 count in the beam strength at the strong column check.", "เหล็กพื้นที่ขนานกับคานในความกว้างปีกตาม ACI 318-95 ข้อ 8.10 นำมาคิดกำลังคานตอนตรวจเสาแข็งแรงกว่าคาน")
    if lv["frame"] == "ordinary":
        add("Ordinary frames (5.2.6): two continuous bars at top and bottom, anchored for fy; columns with clear height / longer side up to 5 are designed for the shear of 5.2.7.2.",
            "โครงต้านแรงดัดธรรมดา (ข้อ 5.2.6): เหล็กบนและล่างต่อเนื่องอย่างน้อย 2 เส้นและฝังยึดรับแรงถึง fy เสาที่ความสูงช่องว่างต่อด้านยาวไม่เกิน 5 ออกแบบแรงเฉือนตามข้อ 5.2.7.2")
    if lv["wall"] == "ordinary" and frame:
        add("Ordinary walls: the standard asks for no more than the strength design.", "กำแพงแบบธรรมดา: มาตรฐานไม่ได้กำหนดรายละเอียดเพิ่มจากการออกแบบกำลัง")
    add("Laps: beams outside 2h from the supports, columns in the middle of the height, never in a joint.", "ตำแหน่งทาบ: คานอยู่นอกระยะ 2h จากขอบจุดรองรับ เสาอยู่กลางความสูง ห้ามทาบในข้อต่อ")
    return en, th


def ductile_design(model: dict, given: dict | None = None, results: dict | None = None, have: dict | None = None, rc_options: dict | None = None) -> dict:
    """Seismic details of the model. ``have``: finished designs by the keys of typical.design_all ("rc", "sdn", "wln")."""
    from .analysis import analyze
    from .rc_design import rc_design
    model = {**model, "ductile": {**(model.get("ductile") or {}), **(given or {})}}
    lv, opt = levels(model), options(model)
    have = have or {}
    out = {"code_name": "DPT 1301/1302-61 chapter 5.2 (มยผ. 1301/1302-61 บทที่ 5)", "levels": {**lv, "frame_th": LEVEL_TH[lv["frame"]], "wall_th": LEVEL_TH[lv["wall"]]}, "options": opt, "types": None, "beams": [], "columns": [],
           "joints": [], "walls": [], "not_covered": [], "notes": [], "notes_th": [], "clauses": [{"clause": a, "text": b, "text_th": c} for a, b, c in CLAUSES]}
    res = results
    has_walls = bool(model.get("walls"))
    want_wall = lv["wall"] == "special" and has_walls
    if lv["frame"] in DESIGNED or want_wall:
        res = res or analyze(model)
    wln, rc = have.get("wln"), have.get("rc")
    ends = {}
    frame_like = any(e["type"] in ("column", "beam") for e in model["elements"])
    if rc is None and frame_like and (lv["frame"] in DESIGNED or want_wall):
        rc = rc_design(model, rc_options or {}, results=res)
    if want_wall:
        from .ductile_wall import special_walls
        from .wall_design import wall_design
        if not (wln or {}).get("special"):
            wln = wall_design(model, None, res)

        def bars(i, axis):
            q = ((rc or {}).get("members", {}).get(i) or {}).get("rebar") or {}
            return [((z if axis == "h" else y) * 100, math.pi / 4 * (db * 100) ** 2) for y, z, db in q.get("sketch") or []]
        out["walls"], nc, ends = special_walls(model, res, wln, opt, bars)
        out["not_covered"] += nc
    if rc and (lv["frame"] in DESIGNED or ends):
        if any(m["status"] != "skipped" for m in rc["members"].values()):
            # without a frame level only the columns at the ends of special walls get hoops: those of the special frame
            F = Frame(model, res, rc, have.get("sdn"), wln, lv["frame"] if lv["frame"] in DESIGNED else "special", opt)
            if lv["frame"] in DESIGNED:
                F.beams()
                _wall_ends(F, ends)
                F.columns()
                out["joints"] = F.finish_joints()
            else:
                _wall_ends(F, ends)
                _only_ends(F)
            out["types"] = F.types
            out["beams"] = [_public(t) for t in F.types["beams"] if t.get("ductile")]
            out["columns"] = [_public(t) for t in F.types["columns"] if t.get("ductile")]
            out["not_covered"] += F.nc
    if lv["frame"] == "unknown":
        out["not_covered"].append({"part": "frame", "label": "ductility level", "reason": lv["why"], "reason_th": lv["why_th"]})
    elif lv["frame"] == "gravity" and frame_like:
        out["not_covered"].append({"part": "frame", "label": "beams and columns outside the seismic system", "reason": "category ง: they must carry their loads at the design displacement (2.11.5), which is not checked; choose a level for the frame to design ductile hoops",
                                   "reason_th": "ประเภท ง: ชิ้นส่วนเหล่านี้ต้องรับน้ำหนักได้ที่การเคลื่อนที่ออกแบบ (ข้อ 2.11.5) ซึ่งยังไม่ได้ตรวจ เลือกระดับความเหนียวของโครงเพื่อออกแบบเหล็กปลอกได้"})
    out["notes"], out["notes_th"] = _notes(lv, opt, has_walls)
    items = [i["ductile"] for i in out["beams"] + out["columns"]] + out["joints"] + out["walls"]
    out["summary"] = {"n": len(items), "ok": sum(i["status"] == "ok" for i in items), "fail": sum(i["status"] == "fail" for i in items), "not_covered": sum(i["status"] == "not_covered" for i in items) + len(out["not_covered"]),
                      "max_util": max((i["util"] for i in items if i["util"] is not None), default=None)}
    return out


def _wall_ends(F: Frame, ends: dict):
    """Columns at the ends of special walls that need boundary elements: hoops of 5.2.9.4 over the whole height."""
    by = {i: t["name"] for t in F.types["columns"] for i in t["members"]}
    for i, why in ends.items():
        if i in by:
            F.full[by[i]] = why


def _only_ends(F: Frame):
    """No level for the frame: hoops only for the column types in ``full``."""
    F.sp, F.names, F.ends, F.joints = [], {}, [], []
    F._cv = {}
    F._column_loads()
    F.cs = [s for s in F.cs if any(n in F.full for n in s["types"])]
    F.by_col = {}
    for s in F.cs:
        for n in s["types"]:
            if n in F.full:
                F.by_col.setdefault(n, []).append(s)
    F.nc = []
    F.short = set()
    for t in F.ct.values():
        t["rebar"] = dict(t["rebar"])
        t["rebar"].update(tie0=t["rebar"]["tie_bar"], tie_s0=t["rebar"]["tie_s"], bars0=t["rebar"]["bars"])
    F.hoops = {n: F._pick_hoops(F.ct[n]) for n in F.by_col}
    F._finish_columns()


def _public(t: dict) -> dict:
    return {k: t[k] for k in ("name", "section", "b", "h", "cover", "fc", "rebar", "members", "util", "status", "ductile")}


@router.post("/api/design/ductile")
def run_ductile(req: dict):
    """{"model": {...}, "options": {"frame", "wall", "hoops"}, "rc_options": {...}} -> seismic details of beams, columns, joints and walls with
    checks and drawings (SVG). Options are merged over model["ductile"]."""
    from .analysis import _r
    from .api_util import api_errors
    from .ductile_draw import add_figures
    with api_errors("The seismic details"):
        rco = req.get("rc_options") or {}
        for k in ("main_grade", "tie_grade"):
            if k in rco and rco[k] not in GRADES:
                raise ValueError(f"unknown rebar grade {rco[k]!r}")
        model = {**req["model"], "ductile": {**(req["model"].get("ductile") or {}), **(req.get("options") or {})}}
        have = {}
        if levels(model)["frame"] == "special" and model.get("slabs"):                 # slab bars count in the strength of the beams
            from .analysis import analyze
            from .slab_design import slab_design
            have["res"] = analyze(model)
            try:
                have["sdn"] = slab_design(model, None, have["res"])
            except (ValueError, KeyError):
                have["sdn"] = None
        out = ductile_design(model, None, have.get("res"), have, rco)
        add_figures(out)
        out.pop("types")
        return _r(out)


__all__ = ["ductile_design", "levels", "options", "wanted", "Curve", "beam_mn", "hook_length", "hoop_grade", "router", "CLAUSES", "LEVEL_TH"]
