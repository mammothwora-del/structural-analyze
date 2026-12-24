"""Typical reinforcement details on one page: footings, footings under walls, columns, walls, beams, slabs and stairs.

Footing, wall, slab and stair types come straight from their own design modules. RC beams and columns are designed member by
member (rc_design.py), so this module gathers them into types first:

* Columns: members with the same section and the same bars form one type; the ties take the closest spacing of the group.
  Nothing is redesigned, every member keeps the bars it was checked with.
* Beams: members with the same section form one type, split into beams with and without torsion reinforcement. Each type
  is designed again (rc_design.design_beam) for the largest demand of its members, so its bars cover all of them. If that
  envelope does not pass, the group is split by required stirrups until every part passes.
* Beams and columns that fail or are not covered by the member design get no type: they are listed with the reason, because
  their section has to change first.
"""
from __future__ import annotations

from collections import OrderedDict

from .member_draw import beam_section, column_section, spacing, tie_text
from .rc_design import DEFAULTS, GRADES, KGF_PER_KN, NotCovered, design_beam

TITLES = OrderedDict([("footings", ("Footings", "ฐานราก")), ("wall_footings", ("Footings under walls", "ฐานรากใต้ผนัง")),
                      ("columns", ("Columns", "เสา")), ("walls", ("RC walls", "ผนัง คสล.")), ("beams", ("Beams", "คาน")),
                      ("slabs", ("Slabs", "พื้น")), ("stairs", ("Stairs", "บันได"))])
DEMANDS = ("Mpos", "Mneg", "Vu", "Tu", "Nmax", "Nten", "Mlat")


def _names(sid: str, n: int) -> list[str]:
    return [sid] if n == 1 else [f"{sid}-{k + 1}" for k in range(n)]


def _beam_type(ms: list[dict], sec: dict, opt: dict) -> dict | None:
    """One design for the largest demands of the members, or None when that envelope does not pass."""
    K = KGF_PER_KN
    env = {k: max(m["demands"][k] for m in ms) for k in DEMANDS}
    p = ms[0]["params"]
    try:
        checks, rebar, _ = design_beam(float(sec["b"]) * 100, float(sec["h"]) * 100, env["Mpos"] * K * 100, env["Mneg"] * K * 100,
                                       env["Vu"] * K, env["Tu"] * K * 100, env["Nmax"] * K, env["Mlat"] * K * 100, p["fc_ksc"],
                                       GRADES[opt["main_grade"]], GRADES[opt["tie_grade"]], opt, max(m["params"]["L"] for m in ms) * 100,
                                       env["Nten"] * K)
    except NotCovered:
        return None
    checks.sort(key=lambda c: -c["ratio"])
    if checks[0]["ratio"] > 1 + 1e-9:
        return None
    return {"checks": checks, "rebar": rebar, "util": checks[0]["ratio"], "demands": env, "members": [m["id"] for m in ms]}


def _split_beams(ms: list[dict], sec: dict, opt: dict) -> list[dict]:
    t = _beam_type(ms, sec, opt)
    if t:
        return [t]
    if len(ms) == 1:                                   # the member design itself passed
        m = ms[0]
        return [{"checks": m["checks"], "rebar": m["rebar"], "util": m["util"], "demands": m["demands"], "members": [m["id"]]}]
    ms = sorted(ms, key=lambda m: (-m["rebar"]["tie_s"], m["util"]))
    k = len(ms) // 2
    return _split_beams(ms[:k], sec, opt) + _split_beams(ms[k:], sec, opt)


def member_types(model: dict, rc: dict) -> dict:
    """{"beams": [...], "columns": [...], "excluded": [...]} from the member-by-member RC design."""
    opt = {**DEFAULTS, **rc["options"]}
    groups: OrderedDict = OrderedDict()
    excluded = []
    for e in model["elements"]:
        m = rc["members"].get(e["id"])
        if not m or m["status"] == "skipped":
            continue
        if m["status"] != "ok":
            gv = m.get("governing") or {}
            excluded.append({"id": e["id"], "kind": m.get("kind", e["type"]), "section": e["section"], "status": m["status"],
                             "util": m.get("util"), "check": gv.get("name"), "reason": m.get("reason")})
            continue
        groups.setdefault((m["kind"], e["section"]), []).append(m)
    out = {"beams": [], "columns": [], "excluded": excluded}
    for (kind, sid), ms in groups.items():
        sec = model["sections"][sid]
        base = {"section": sid, "b": float(sec["b"]), "h": float(sec["h"]), "cover": opt["cover"], "fc": ms[0]["params"]["fc_ksc"],
                "status": "ok"}
        types = []
        if kind == "beam":
            for torsion in (False, True):
                part = [m for m in ms if m["rebar"]["torsion"] is torsion]
                if part:
                    types += _split_beams(part, sec, opt)
        else:
            sets: OrderedDict = OrderedDict()
            for m in ms:
                sets.setdefault((m["rebar"]["bars"], m["rebar"]["nb"], m["rebar"]["nh"]), []).append(m)
            for part in sorted(sets.values(), key=lambda p: p[0]["rebar"]["As_cm2"]):
                tight = min(part, key=lambda m: m["rebar"]["tie_s"])
                types.append({"rebar": tight["rebar"], "util": max(m["util"] for m in part), "members": [m["id"] for m in part],
                              "checks": max(part, key=lambda m: m["util"])["checks"]})
        for nm, t in zip(_names(sid, len(types)), types):
            out["beams" if kind == "beam" else "columns"].append({**base, "name": nm, **t})
    return out


def _s(rb: dict) -> str:
    """'DB10 @ 0.175' of a slab or stair bar set (spacing in cm)."""
    return f"{rb['bar']} @ {spacing(rb['s'] / 100)}"


def _item(name, size, main, secondary, n, util, status, figs, members=()):
    if status != "ok":                                 # a failing type must not look like a finished detail
        for F in figs.values():
            F.title += f"  N.G. {util:.{2 if util >= 1.005 else 3}f}" if status == "fail" else "  NOT COVERED"
            F.title_color = "#c0142b"
    return {"name": name, "size": size, "main": main, "secondary": secondary, "n": n, "util": util, "status": status,
            "members": list(members), "figs": figs}


def _footings(fd: dict) -> list[dict]:
    from .footing_draw import footing_figs
    out = []
    for g in fd["groups"]:
        rx, ry = g["rebar"].get("x"), g["rebar"].get("y")
        if not rx:
            continue
        out.append(_item(g["name"], f"{g['B']:.2f} × {g['L']:.2f} × {g['t']:.2f} m",
                         [f"X: {rx['n']}-{rx['bar']} @ {spacing(rx['s'] / 100)}", f"Y: {ry['n']}-{ry['bar']} @ {spacing(ry['s'] / 100)}"], [],
                         len(g["members"]), g["util"], g["status"],
                         footing_figs(g, fd["options"], (g.get("piles") or {}).get("shape", "hexagon"))))
    return out


def _walls(wd: dict) -> list[dict]:
    from .wall_draw import wall_figs
    out = []
    for g in wd["groups"]:
        rb = g["rebar"]
        two, e = " each face" if rb["layers"] == 2 else " (one layer)", rb["ends"]
        out.append(_item(g["name"], f"{g['lw']:.2f} × {g['H']:.2f} m, t {g['t'] * 1000:.0f} mm", [f"Vertical: {_s(rb['v'])}{two}"] + ([f"Ends: {e['n']}-{e['bar']}"] if e else []),
                         [f"Horizontal: {_s(rb['h'])}{two}"], g["n"], g["util"], g["status"], wall_figs(g), [i for m in g["members"] for i in m]))
    return out


def _wall_footings(fd: dict) -> list[dict]:
    from .wall_footing_draw import wall_footing_figs
    out = []
    for g in fd["groups"]:
        rb = g["rebar"]
        if rb:
            out.append(_item(g["name"], f"{g['B']:.2f} m wide, t {g['t']:.2f} m" + (f", {g['piles']['n']} piles" if g["piles"] else ""),
                             [f"Across: {_s(rb['T'])}"], [f"Along: {rb['L']['n']}-{rb['L']['bar']}"] + ([f"Along, top: {rb['top']['n']}-{rb['top']['bar']}"] if rb["top"] else []),
                             g["n"], g["util"], g["status"], wall_footing_figs(g, fd["options"]), g["ids"]))
    return out


def _members(types: list[dict], kind: str) -> list[dict]:
    out = []
    for t in types:
        rb = t["rebar"]
        tie = tie_text(rb)
        if kind == "beams":
            main = [f"Top: {rb['top']}", f"Bottom: {rb['bottom']}"] + ([f"Side: {rb['side'].split(' ')[0]} each face"] if rb.get("side") else [])
            fig = beam_section(t)
        else:
            main, fig = [rb["bars"]], column_section(t)
        out.append(_item(t["name"], f"{t['b'] * 1000:.0f} × {t['h'] * 1000:.0f} mm", main, [tie], len(t["members"]), t["util"], t["status"],
                         {"section": fig}, t["members"]))
    return out


def _slabs(sd: dict) -> list[dict]:
    from .slab_draw import slab_figs
    return [_item(g["name"], f"{g['S']:.2f} × {g['L']:.2f} m, t {g['t'] * 1000:.0f} mm",
                  [f"Bottom, short: {_s(g['rebar']['S_bot'])}", f"Bottom, long: {_s(g['rebar']['L_bot'])}"],
                  [f"Top, short: {_s(g['rebar']['S_top'])}", f"Top, long: {_s(g['rebar']['L_top'])}"],
                  len(g["members"]), g["util"], g["status"], slab_figs(g)) for g in sd["groups"]]


def _stairs(sd: dict) -> list[dict]:
    from .stair_draw import stair_figs
    out = []
    for g in sd["groups"]:
        rb, G = g["rebar"], g["geometry"]
        out.append(_item(g["name"], f"{G['Lf']:.2f} + {G['Ld']:.2f} m, waist {g['t'] * 1000:.0f} mm",
                         [f"Bottom: {_s(rb['bot'])}", f"Top: {_s(rb['top0'])} / {_s(rb['top1'])}"],
                         [f"Distribution: {_s(rb['dist'])}"], len(g["members"]), g["util"], g["status"], stair_figs(g)))
    return out


NOTES = [
    ("Beam types are designed for the largest demands of all beams with that section (beams with and without torsion bars "
     "apart), so a single beam in the member tables can have fewer bars than its type.",
     "แบบคานออกแบบด้วยแรงมากสุดของคานทุกตัวที่ใช้หน้าตัดนั้น (แยกคานที่ต้องเสริมเหล็กรับแรงบิด) คานบางตัวในตารางรายชิ้นจึงอาจใช้เหล็กน้อยกว่าแบบ"),
    ("Column types gather the columns with the same section and bars; ties at the closest spacing of the group.",
     "แบบเสารวมเสาที่หน้าตัดและเหล็กยืนเหมือนกัน เหล็กปลอกใช้ระยะถี่สุดของกลุ่ม"),
    ("Beam bars are constant along the span. Anchorage, laps, bar cut-offs, beam-column joints and seismic hoops are not designed "
     "and not drawn. Hooks and bar bends are drawn by practice (assumed).",
     "เหล็กคานใช้เท่ากันตลอดช่วง ยังไม่ได้ออกแบบและไม่ได้แสดงระยะฝัง ระยะทาบ การตัดเหล็ก รอยต่อคาน-เสา และเหล็กปลอกต้านแผ่นดินไหว "
     "ของอและการดัดปลายเหล็กเขียนตามแนวปฏิบัติ (สมมติ)"),
    ("Column crossties are drawn where ACI 318-95 7.10.5.3 asks for them (bars more than 15 cm clear from a tied bar, or two or "
     "more bars between the corners); they are not counted in the shear check.",
     "เหล็กปลอกขวาง (crosstie) ของเสาแสดงตาม ACI 318-95 ข้อ 7.10.5.3 (เหล็กห่างจากเหล็กที่ยึดแล้วเกิน 15 ซม. หรือมีเหล็กระหว่างมุมตั้งแต่ 2 เส้น) "
     "ไม่นำไปคิดกำลังรับแรงเฉือน"),
]


EQ_NOTES = [
    NOTES[0],
    NOTES[1],
    ("Hoops of beams and columns, joints and special walls follow DPT 1301/1302-61 chapter 5.2 for the level of the seismic system; the checks, and the clauses that are "
     "not checked, are on the page for seismic details. Two spacings (0.10 / 0.20): within 2h or l0 of the supports / elsewhere. Beam bars are constant along the span; "
     "bar cut-offs are not designed. Bends are drawn by practice (assumed).",
     "เหล็กปลอกคานและเสา ข้อต่อ และผนังเหนียวพิเศษ เป็นไปตาม มยผ. 1301/1302-61 บทที่ 5.2 ตามระดับความเหนียวของระบบต้านแผ่นดินไหว ผลตรวจและข้อที่ยังไม่ได้ตรวจดูในหน้ารายละเอียดต้านแผ่นดินไหว "
     "ระยะสองค่า (0.10 / 0.20) หมายถึงภายใน 2h หรือ l0 จากจุดรองรับ / บริเวณอื่น เหล็กคานใช้เท่ากันตลอดช่วง ยังไม่ได้ออกแบบการตัดเหล็ก การดัดเหล็กเขียนตามแนวปฏิบัติ (สมมติ)"),
    ("Column crossties are those of the seismic design: they count for shear and confinement and have the size and spacing of the hoops.",
     "เหล็กยึดขวาง (crosstie) ของเสามาจากการออกแบบต้านแผ่นดินไหว นำมาคิดกำลังเฉือนและการโอบรัด ใช้ขนาดและระยะเท่าเหล็กปลอก"),
]


def types_of(model: dict, ds: dict) -> dict | None:
    """Beam and column types of a set of designs: those with seismic details where they were designed (ductile.py)."""
    return (ds.get("eqd") or {}).get("types") or (member_types(model, ds["rc"]) if ds.get("rc") else None)


def with_eq_walls(wln: dict | None, eqd: dict | None) -> dict | None:
    """The wall design with the boundary elements of the seismic details: the same walls."""
    if not wln or not (eqd or {}).get("walls"):
        return wln
    eq = {g["name"]: g for g in eqd["walls"]}
    return {**wln, "groups": [eq.get(g["name"], g) for g in wln["groups"]]}


def typical_sheet(model: dict, rc=None, fdn=None, sdn=None, stn=None, errors=(), wln=None, wfn=None, eqd=None) -> dict:
    """Collect the finished designs into categories; ``figs`` of every item are rebar_draw.Fig objects."""
    parts, excluded = {}, []
    if fdn and fdn.get("groups"):
        parts["footings"] = _footings(fdn)
    eq = bool(eqd and (eqd.get("types") or eqd.get("walls")))
    if rc:
        mt = types_of(model, {"rc": rc, "eqd": eqd})
        excluded = mt["excluded"]
        parts["columns"], parts["beams"] = _members(mt["columns"], "columns"), _members(mt["beams"], "beams")
    if sdn and sdn.get("groups"):
        parts["slabs"] = _slabs(sdn)
    if stn and stn.get("groups"):
        parts["stairs"] = _stairs(stn)
    if wln and wln.get("groups"):
        parts["walls"] = _walls(wln)
    if wfn and wfn.get("groups"):
        parts["wall_footings"] = _wall_footings(wfn)
    not_covered = [{"part": k, "label": n["label"], "reason": n["reason"]}
                   for k, r in (("slabs", sdn), ("stairs", stn), ("walls", wln), ("wall_footings", wfn)) for n in (r or {}).get("not_covered", [])]
    not_covered += [{"part": "footings", "label": g["name"], "reason": g.get("reason", "")}
                    for g in (fdn or {}).get("groups", []) if g["status"] == "not_covered"]
    not_covered += [{"part": "wall_footings", "label": f"{g['name']} ({g['label']})", "reason": next((f["text"] for f in g["flags"] if f["level"] == "error"), "")}
                    for g in (wfn or {}).get("groups", []) if g["status"] == "not_covered"]
    cats = [{"key": k, "title": TITLES[k][0], "title_th": TITLES[k][1], "items": parts[k]} for k in TITLES if parts.get(k)]
    items = [i for c in cats for i in c["items"]]
    return {"code_name": "EIT 1008-38 (strength design, ACI 318-95 based)", "categories": cats, "excluded": excluded,
            "not_covered": not_covered, "errors": list(errors),
            "summary": {"n": len(items), "ok": sum(i["status"] == "ok" for i in items), "fail": sum(i["status"] == "fail" for i in items)},
            "notes": [n[0] for n in (EQ_NOTES if eq else NOTES)], "notes_th": [n[1] for n in (EQ_NOTES if eq else NOTES)]}


def design_all(model: dict, rc_options: dict | None = None, results: dict | None = None, have: dict | None = None) -> dict:
    """Run every RC design the model has (``have``: finished ones by the same keys, not run again). A part that cannot run
    is reported in ``errors``, the others still show."""
    from .analysis import analyze
    from .footing_design import footing_design
    from .rc_design import rc_design
    from .sections import MATERIALS
    from .slab_design import slab_design
    from .stair_design import find_stairs, stair_design
    res = results or analyze(model)
    mats = {**MATERIALS, **model.get("materials", {})}
    conc = any(mats.get(model["sections"].get(e["section"], {}).get("material", ""), {}).get("kind") == "concrete"
               for e in model["elements"])
    out: dict = {"rc": None, "fdn": None, "sdn": None, "stn": None, "wln": None, "wfn": None, "eqd": None, "errors": [], **(have or {})}

    def run(key, label, fn):
        if out[key] is not None:
            return
        try:
            out[key] = fn()
        except (ValueError, KeyError) as exc:
            out["errors"].append(f"{label}: {exc}")
    if conc:
        run("rc", "Beams and columns", lambda: rc_design(model, rc_options or {}, results=res))
    if any(sp.get("footing") for sp in model.get("supports", [])):
        run("fdn", "Footings", lambda: footing_design(model, None, res, out["rc"]))
    if model.get("slabs") and conc:
        run("sdn", "Slabs", lambda: slab_design(model, None, res))
        if find_stairs(model):
            run("stn", "Stairs", lambda: stair_design(model, None, res))
    if model.get("walls"):
        from .wall_design import wall_design
        from .wall_footing import wall_footing_design, wall_lines
        run("wln", "RC walls", lambda: wall_design(model, None, res))
        if wall_lines(model):
            run("wfn", "Footings under walls", lambda: wall_footing_design(model, None, res, out["wln"]))
    from .ductile import ductile_design, wanted
    if (out["rc"] or out["wln"]) and wanted(model):
        run("eqd", "Seismic details", lambda: ductile_design(model, None, res, out, rc_options))
    out["wln"] = with_eq_walls(out["wln"], out["eqd"])
    return out


# paper size of the figures (width, largest height) in points
FIG_SIZE = {"footings": (420, 330), "columns": (250, 230), "beams": (250, 230), "slabs": (420, 380), "stairs": (560, 360),
            "walls": (430, 330), "wall_footings": (430, 330)}


def typical_details(model: dict, rc_options: dict | None = None, results: dict | None = None) -> dict:
    """The page for the API: figures as SVG strings."""
    ds = design_all(model, rc_options, results)
    out = typical_sheet(model, ds["rc"], ds["fdn"], ds["sdn"], ds["stn"], ds["errors"], ds["wln"], ds["wfn"], ds["eqd"])
    for c in out["categories"]:
        w, h = FIG_SIZE[c["key"]]
        for it in c["items"]:
            it["figures"] = {k: F.svg(w, F.fit_height(w, h)) for k, F in it.pop("figs").items()}
    return out


def paper_rows(cat: dict) -> list[list[tuple]]:
    """Rows of (Fig, width, height) in points that fill the text width of an A4 page (500 pt) for one category."""
    def row(figs, width, max_h):
        h = max(F.fit_height(width, max_h) for F in figs)
        return [(F, width, h) for F in figs]
    key, items = cat["key"], cat["items"]
    if key in ("footings", "walls", "wall_footings"):
        return [row(list(i["figs"].values()), 250, 215) for i in items]
    if key in ("columns", "beams"):
        figs = [i["figs"]["section"] for i in items]
        return [row(figs[k:k + 3], 166, 150) for k in range(0, len(figs), 3)]
    if key == "slabs":
        out = []
        for k in range(0, len(items), 2):
            pair = items[k:k + 2]
            out.append(row([i["figs"]["plan"] for i in pair], 250, 250))
            out += [row([i["figs"]["section"]], 500, 110) for i in pair]
        return out
    return [row([F], 500, 240) for i in items for F in i["figs"].values()]


_TH = [("Along, top", "ตามยาว บน"), ("Vertical", "เหล็กยืน"), ("Horizontal", "เหล็กนอน"), ("Ends", "ปลายผนัง"), ("Across", "ขวางฐาน"), ("Along", "ตามยาว"),
       (" m wide", " ม. กว้าง"), (" piles", " ต้น (เสาเข็ม)"), (" (one layer)", " (ชั้นเดียว)"), ("Bottom, short", "ล่าง ด้านสั้น"), ("Bottom, long", "ล่าง ด้านยาว"), ("Top, short", "บน ด้านสั้น"), ("Top, long", "บน ด้านยาว"),
       ("Bottom", "ล่าง"), ("Top", "บน"), ("Side", "ข้าง"), ("Distribution", "กระจาย"), (" each face", " ต่อด้าน"),
       (" (2 layers)", " (2 ชั้น)"), (" (constructive)", " (เหล็กยึด)"), ("waist", "ท้องบันได"), (" mm", " มม."), (" m", " ม.")]


def to_thai(text: str) -> str:
    """Thai words in the size and bar descriptions of the schedule."""
    for en, th in _TH:
        text = text.replace(en, th)
    return text


__all__ = ["paper_rows", "to_thai", "typical_details", "typical_sheet", "member_types", "types_of", "with_eq_walls", "design_all", "NOTES", "TITLES"]
