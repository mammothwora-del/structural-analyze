"""Structural drawings as one A3 PDF: index and notes, standard bar details, foundation and piling plans, framing plan of every
level, roof plans, grid elevations, beam and column schedules with long sections (drawing_rc.py), footing, slab and stair
details, steel sections, pieces, trusses and entered joints (drawing_steel.py), each view at a stated standard scale.

The model is analysed and designed again for the set, so marks (F1, B-1, SL1, ...) and bars are those of the designs and the
same as on the typical details page (typical.py). Parts that fail a check or have no design are drawn in red with "N.G." or
"NOT DESIGNED", listed on the first sheet, and keep the set at PRELIMINARY. So do beam bars whose hooks do not fit in the
column (detailing.py). Hoops, joints and boundary elements for earthquakes come from ductile.py and have their own sheet
(drawing_seismic.py) when the model asks for them. Bar cut-offs, gussets and web welds are not designed: they are not drawn,
and the notes say so; the same holds for joint shear and seismic hoops of a model without a seismic level.
"""
from __future__ import annotations

import datetime as _dt
import io

from .drawing_sheet import (AREA, INFO_KEYS, INK, MM, RED, SCALES, Cell, H, Rec, Sheet, W, fit_scale, frame, pack, resolve, split_rows, table, wrap_text)
from .drawing_views import Ctx, elevation, floor_plan, foundation_plan, natural, ng_text, pile_list, piling_plan, roof_plan, size_text

STATUS = {"preliminary": "PRELIMINARY - NOT FOR CONSTRUCTION", "approval": "ISSUED FOR APPROVAL", "construction": "ISSUED FOR CONSTRUCTION"}
PARTS = ("foundation", "framing", "elevations", "members", "details", "steel")
DETAIL = {                           # (part, figure): allowed scales, largest view (mm)
    "footings": ((20, 25, 30, 40, 50, 75, 100), 132, 95), "slabs/plan": ((40, 50, 75, 100, 150), 135, 150),
    "slabs/section": ((25, 30, 40, 50, 75, 100, 150), 135, 70), "stairs": ((20, 25, 30, 40, 50, 75, 100), 190, 150),
    "wall_footings/plan": ((25, 30, 40, 50, 75, 100, 125, 150, 200, 250, 300), 190, 120), "wall_footings/section": ((20, 25, 30, 40, 50), 120, 95),
    "walls/elevation": ((25, 30, 40, 50, 75, 100, 125, 150, 200), 135, 110), "walls/section": ((10, 15, 20, 25, 30, 40, 50), 135, 60)}


class DrawingError(ValueError):
    pass


def _design(model, rc_options, steel_code):
    from .analysis import analyze
    from .sections import MATERIALS
    from .steel_design import steel_design
    from .typical import design_all, types_of
    res = analyze(model)
    ds = {**design_all(model, rc_options, res), "res": res}
    mats = {**MATERIALS, **model.get("materials", {})}
    steel = None
    if any(mats.get(model["sections"][e["section"]].get("material", ""), {}).get("kind") == "steel" for e in model["elements"]):
        try:
            steel = steel_design(model, steel_code, res)
        except (ValueError, KeyError) as exc:
            ds["errors"].append(f"Steel members: {exc}")
    defl = None
    from .serviceability import deflection_checks
    try:
        defl = deflection_checks(model, res)
    except (ValueError, KeyError) as exc:
        ds["errors"].append(f"Deflection check: {exc}")
    if any(g.get("piles") for g in (ds["fdn"] or {}).get("groups", [])):
        from .foundations import pile_checks
        ds["piles"] = pile_checks(model, res)
    from .drawing_steel import entered
    if any(entered(model).values()):
        from .connections import connection_checks
        try:
            ds["conn"] = connection_checks(model, res)
        except (ValueError, KeyError) as exc:
            ds["errors"].append(f"Base plates and joints: {exc}")
    return ds, steel, types_of(model, ds), defl


def open_points(ctx: Ctx, ds: dict, steel: dict | None, defl: dict | None = None) -> list[str]:
    """Everything that fails or has no finished design, in words for the first sheet."""
    out = list(ds["errors"])
    nc = [i for i, r in ((steel or {}).get("members") or {}).items() if r.get("status") == "not_covered"]
    for m in ctx.members:
        if m.ng and m.id not in nc:
            out.append(f"{m.id} ({m.sid}): {m.note or 'NOT DESIGNED'}")
    for part, label in (("fdn", "Footing"), ("sdn", "Slab"), ("stn", "Stair"), ("wln", "Wall"), ("wfn", "Footing under walls")):
        for g in (ds.get(part) or {}).get("groups", []):
            if g["status"] != "ok":
                gv = (g.get("governing") or {}).get("name", "")
                out.append(f"{label} {g['name']}: " + (f"{ng_text(g['util'])}, {gv}" if g["status"] == "fail" else "NOT COVERED by the design, see the footing design page"
                                                      if part == "fdn" else "NOT COVERED by the design" + (f", {g['flags'][0]['text']}" if part == "wfn" and g["flags"] else "")))
        left = (ds.get(part) or {}).get("not_covered", []) if part != "fdn" else []
        out += [f"{n['label']}: NOT DESIGNED, {n['reason']}" for n in left[:12]]
        if len(left) > 12:
            out.append(f"{label}: {len(left) - 12} more NOT DESIGNED, see the design pages of the program")
    from .drawing_seismic import seismic_points
    out += seismic_points(ds.get("eqd"))
    if nc:
        out.append(f"{len(nc)} steel members NOT COVERED by the design: {', '.join(nc[:8])}{' ...' if len(nc) > 8 else ''}")
    bare = [s for s in ctx.model.get("slabs", []) if s["id"] not in ctx.slab_mark]
    listed = {n["label"] for part in ("sdn", "stn") for n in (ds.get(part) or {}).get("not_covered", [])}
    bare = [s for s in bare if s.get("label", s["id"]) not in listed]
    if bare:
        out.append(f"{len(bare)} slab panels: NOT DESIGNED")
    late = sorted((i for i in (defl or {}).get("items", []) if i["status"] == "fail"), key=lambda i: -i["util"])
    for i in late[:12]:
        where = ", ".join(i["elements"][:3]) + (" ..." if len(i["elements"]) > 3 else "")
        out.append(f"Deflection of {where} ({i['kind']}): {i['delta'] * 1000:.1f} mm, limit {i['limit']} = {i['allow'] * 1000:.1f} mm")
    if len(late) > 12:
        out.append(f"Deflection: {len(late) - 12} more spans over the limit")
    if any((g or {}).get("piles") for g in ctx.footing.values()) or any(q.piles for q in ctx.strips):
        from .foundations import pile_inputs
        safe = pile_inputs(ctx.model)[0]["safe_load"]
        if not safe:
            out.append("Piles: no safe load entered, the pile loads are NOT CHECKED")
        fts = (ds.get("piles") or {}).get("footings", []) if safe else []
        over = sorted((i for i in fts if i["status"] == "fail"), key=lambda i: -i["util"])
        if over:
            g = over[0]["governing"]
            out.append(f"Piles of {len(over)} footings: largest load {g['max']:.0f} kN, allowed {g['allow']:.0f} kN ({ng_text(over[0]['util'])})")
        if any(i["status"] == "not_checked" for i in fts):
            out.append("Piles in one row or alone: a column moment is not taken by the piles (NOT CHECKED)")
    named = {n["id"] for n in (ds.get("wln") or {}).get("not_covered", [])}
    bare = [w for w in ctx.model.get("walls", []) if w["id"] not in ctx.wall_mark and w["id"] not in named]
    if bare:
        out.append(f"{len(bare)} wall panels: NOT DESIGNED (no reinforcement)")
    return out


def _notes(ctx, ds, steel, lang) -> list[str]:
    from .typical import EQ_NOTES, NOTES
    th = lang == "th"
    eq = ds.get("eqd") or {}
    hoops, eq_walls = any(t["rebar"].get("hoop") for k in ("beams", "columns") for t in eq.get(k, [])), bool(eq.get("walls"))
    o = (ds.get("rc") or {}).get("options") or {}
    out = []

    def add(en, t):
        out.append(t if th else en)
    add("Drawn from the analysis model. Plan positions are member centrelines; member sizes are true to scale. Dimensions in mm, levels in m "
        "(z of the model). Use written dimensions, do not scale.",
        "เขียนจากโมเดลวิเคราะห์ ตำแหน่งในแปลนคือแนวศูนย์กลางชิ้นส่วน ขนาดหน้าตัดตามมาตราส่วนจริง ระยะเป็นมิลลิเมตร ระดับเป็นเมตร (ค่า z ของโมเดล) ให้ใช้ระยะที่เขียนกำกับ ห้ามวัดจากแบบ")
    if ds.get("rc"):
        add(f"RC design: {ds['rc'].get('code_name', 'EIT 1008-38')}. Main bars {o.get('main_grade', '')}, ties and stirrups {o.get('tie_grade', '')}. "
            f"Clear cover of beams and columns {float(o.get('cover', 0.04)) * 1000:.0f} mm.",
            f"ออกแบบ ค.ส.ล. ตาม {ds['rc'].get('code_name', 'EIT 1008-38')} เหล็กเสริมหลัก {o.get('main_grade', '')} เหล็กปลอก {o.get('tie_grade', '')} "
            f"ระยะหุ้มคานและเสา {float(o.get('cover', 0.04)) * 1000:.0f} มม.")
        add("Tops of beams are drawn at the level of the floor (assumed).", "หลังคานเขียนที่ระดับพื้นของชั้นนั้น (สมมติ)")
    if ds.get("fdn"):
        add("Footing sizes, piles and allowable bearing are input values of the model; confirm them with the soil report.",
            "ขนาดฐานราก เสาเข็ม และหน่วยแรงแบกทานเป็นค่าที่ป้อนในโมเดล ต้องยืนยันกับผลสำรวจดิน")
    if ds.get("wln") and ds["wln"]["groups"]:
        w = ds["wln"]["options"]
        add(f"RC walls (WL): bars {w['grade']} from the forces of the analysis, clear cover {float(w['cover']) * 1000:.0f} mm, outer bars horizontal. Lintels, deep beams, bars at "
            "openings that are not in the model" + (" are not designed. Boundary elements for earthquakes: see the sheets SEISMIC DETAILS." if eq_walls else " and seismic boundary elements are not designed."),
            f"ผนัง คสล. (WL): เหล็ก {w['grade']} ตามแรงจากการวิเคราะห์ ระยะหุ้ม {float(w['cover']) * 1000:.0f} มม. เหล็กนอนอยู่ด้านนอก ยังไม่ได้ออกแบบคานทับหลัง คานลึก "
            + ("และเหล็กเสริมรอบช่องเปิดที่ไม่มีในโมเดล ชิ้นส่วนขอบเขตต้านแผ่นดินไหวดูแผ่นรายละเอียดเหล็กเสริมต้านแผ่นดินไหว" if eq_walls else "เหล็กเสริมรอบช่องเปิดที่ไม่มีในโมเดล และ boundary element ต้านแผ่นดินไหว"))
    if ds.get("wfn") and ds["wfn"]["groups"]:
        add("Footings under walls (WF): width, thickness, bars" + (" and pile positions" if ds["wfn"]["type"] == "piles" else "") + " chosen by the program. Lean concrete and pile embedment are practice (assumed). "
            "Sliding and settlement are not checked.",
            "ฐานรากใต้ผนัง (WF): โปรแกรมเลือกความกว้าง ความหนา เหล็กเสริม" + ("และตำแหน่งเข็ม" if ds["wfn"]["type"] == "piles" else "") + " คอนกรีตหยาบและระยะฝังหัวเข็มเป็นแนวปฏิบัติ (สมมติ) "
            "ยังไม่ได้ตรวจการเลื่อนไถลและการทรุดตัว")
    if steel:
        on = _entered(ctx, ds)
        add(f"Steel members checked to {steel.get('code_name', '')}. " + ("Base plates and joints at the columns are drawn with the sizes entered in the program. " if any(on.values()) else
            "Base plates and joints have no sizes in the program (Analyze, Connections): they are not drawn. ") + "Gussets, web welds and splices are not designed.",
            f"ตรวจชิ้นส่วนเหล็กตาม {steel.get('code_name', '')} " + ("แผ่นรองเสาและจุดต่อที่เสาเขียนตามขนาดที่ป้อนในโปรแกรม " if any(on.values()) else
            "ยังไม่ได้ป้อนขนาดแผ่นรองเสาและจุดต่อในโปรแกรม (Analyze, Connections) จึงไม่ได้เขียน ") + "ยังไม่ได้ออกแบบแผ่นประกับ รอยเชื่อมเหล็กค้ำยันโครงถัก และรอยต่อความยาว")
    if ds.get("rc") or ds.get("sdn"):
        out.extend(n[1 if th else 0] for k, n in enumerate(EQ_NOTES if hoops else NOTES) if k != 2)
    if ds.get("rc") and hoops:
        lv = eq["levels"]
        add(f"Seismic details to DPT 1301/1302-61 chapter 5.2 (frame: {lv['frame']}, walls: {lv['wall']}): hoops, joints and their checks are on the sheets SEISMIC DETAILS, with the clauses that are not checked. "
            "Beam bars are constant along the span. Development, hook and lap lengths are calculated (ACI 318-95, chapter 12). Bar cut-offs are not designed. Bar bends are practice (assumed).",
            f"รายละเอียดต้านแผ่นดินไหวตาม มยผ. 1301/1302-61 บทที่ 5.2 (โครง: {lv['frame_th']} กำแพง: {lv['wall_th']}) เหล็กปลอก ข้อต่อ ผลตรวจ และข้อที่ยังไม่ได้ตรวจ ดูแผ่นรายละเอียดเหล็กเสริมต้านแผ่นดินไหว "
            "เหล็กคานใช้เท่ากันตลอดช่วง ระยะฝัง ของอ และระยะทาบคำนวณตาม ACI 318-95 บทที่ 12 ยังไม่ได้ออกแบบการตัดเหล็ก การดัดปลายเหล็กเขียนตามแนวปฏิบัติ (สมมติ)")
    elif ds.get("rc"):
        add("Beam bars are constant along the span. Development, hook and lap lengths are calculated (ACI 318-95, chapter 12) and the hooks at beam ends are "
            "compared with the column size. Bar cut-offs, joint shear and seismic hoops are not designed. Lap positions and bar bends are practice (assumed).",
            "เหล็กคานใช้เท่ากันตลอดช่วง ระยะฝัง ของอ และระยะทาบคำนวณตาม ACI 318-95 บทที่ 12 และเทียบของอที่ปลายคานกับขนาดเสาแล้ว "
            "ยังไม่ได้ออกแบบการตัดเหล็ก แรงเฉือนในจุดต่อ และเหล็กปลอกต้านแผ่นดินไหว ตำแหน่งทาบและการดัดปลายเหล็กเขียนตามแนวปฏิบัติ (สมมติ)")
    return out


def _entered(ctx, ds) -> dict:
    from .drawing_steel import entered
    return entered(ctx.model) if ds.get("conn") else {}


def _materials(ctx, ds) -> list[list]:
    from .sections import MATERIALS
    mats = {**MATERIALS, **ctx.model.get("materials", {})}
    used: dict = {}
    for m in ctx.members:
        used.setdefault(m.sec.get("material", ""), set()).add("members")
    for key, lab in (("slabs", "slabs"), ("walls", "walls")):
        for s in ctx.model.get(key, []):
            used.setdefault(s.get("material", ""), set()).add(lab)
    rows = []
    for k, w in used.items():
        q = mats.get(k, {})
        v = f"fck = {q['fck']:g} MPa" if q.get("fck") else f"fy = {q['fy']:g} MPa" if q.get("fy") else ""
        rows.append([q.get("name", k), v, ", ".join(sorted(w))])
    return rows


def _loads(ctx) -> list[list]:
    """One row per load case: its loads by label, with the size of area and line loads and the sum of point loads."""
    rows = []
    for lc in ctx.model.get("load_cases", []):
        by: dict = {}
        for ld in ctx.model.get("loads", []):
            if ld.get("case") == lc["id"]:
                by.setdefault((ld.get("kind"), str(ld.get("label") or "")), []).append(ld)
        out = ["Self weight"] if lc.get("self_weight") else []
        for (kind, label), ls in by.items():
            if kind == "area":
                q = sorted({round(abs(float(ld.get("q") or 0)), 2) for ld in ls})
                t = f"{q[0]:g}" + (f" to {q[-1]:g}" if len(q) > 1 else "") + " kN/m²"
            elif kind == "dist":
                q = sorted({round(abs(float(v)), 2) for ld in ls for _, v in ld.get("points", [])})
                t = (f"{q[0]:g}" + (f" to {q[-1]:g}" if len(q) > 1 else "") + " kN/m") if q else ""
            elif kind == "nodal":
                f = [sum(float(ld["values"][k]) for ld in ls) for k in range(3)]
                t = f"{len(ls)} point loads, sum " + ", ".join(f"{a} {v:.1f}" for a, v in zip("XYZ", f) if abs(v) > 0.05) + " kN"
            else:
                t = f"{len(ls)} loads on members"
            out += wrap_text(f"{label}: {t}" if label else t, 78, 6.0)
        rows.append([[lc["id"]], wrap_text(str(lc.get("name", "")), 34, 6.0), out[:7] + ([f"... {len(out) - 7} more lines in the model"] if len(out) > 7 else []) or ["none"]])
    return rows


def _combinations(ctx) -> list[list]:
    return [[str(c["id"]), " + ".join(f"{float(f):g} {k}" for k, f in c["factors"].items()).replace("+ -", "- ")] for c in ctx.model.get("combinations", [])]


def _stack(recs, x, y_top, gap=5.0):
    out, y = [], y_top
    for r in recs:
        h = r.size()[1]
        out.append((r, x, y - h))
        y -= h + gap
    return out, y


def _legend(rows) -> Rec:
    """rows: [(draw(rec, x, y), text)]"""
    R = Rec()
    R.text(0, 0, "LEGEND", 7.6, "start", True)
    for k, (fn, s) in enumerate(rows):
        y = -5.4 - 5.2 * k
        fn(R, 0, y)
        R.text(14, y - 0.8, s, 6, "start")
    return R


def _sw_line(color=INK, dash=None, w=0.2):
    def f(R, x, y):
        R.line(x, y - 0.9, x + 11, y - 0.9, w=w, color=color, dash=dash)
        R.line(x, y + 0.9, x + 11, y + 0.9, w=w, color=color, dash=dash)
    return f


def _sw_box(fill, color=INK, dash=None):
    def f(R, x, y):
        R.rect(x + 3.7, y - 1.6, x + 7.3, y + 1.8, w=0.25, fill=fill, color=color, dash=dash)
    return f


def _red(R, x, y):
    R.rect(x, y - 1.2, x + 11, y + 1.4, w=0.25, fill="#fbdcdc", color=RED)


def _plan_sheet(title, en, build, side, key="", area=AREA):
    x0, y0, x1, y1 = area
    side = [r for r in side if r]
    sw = min(max([r.size()[0] for r in side] + [40.0]), 150.0)
    pw = x1 - x0 - sw - 8
    rec, _ = fit_scale(build, pw, y1 - y0)
    w, h = rec.size()
    placed, _ = _stack(side, x1 - sw, y1)
    placed.append((rec, x0 + (pw - w) / 2, y0 + (y1 - y0 - h) / 2))
    return Sheet(title, en, placed, key)


def _see(keys: set, rows: list[tuple]) -> Rec | None:
    """Cross-references; only to sheets that are in the set (see drawing_sheet.resolve)."""
    rows = [[t, f"{{@{k}}}"] for k, t in rows if k in keys]
    return table("SEE ALSO  ดูแผ่น", [("What", 34), ("Sheet", 24)], rows) if rows else None


def _piece_table(ctx, ms):
    """Pieces on a roof plan with the true (sloping) lengths."""
    from .drawing_steel import pieces
    ids = {m.id for m in ms}
    rows, red = [], set()
    for p in pieces(ctx):
        n = sum(1 for c in p["members"] if ids & set(c))
        if n:
            if p["ng"]:
                red.add(len(rows))
            rows.append([p["mark"], p["role"], f"{p['L']:,.0f}", str(n)])
    if not rows:
        return None
    n = 40
    tabs = [table("PIECES ON THIS PLAN" if not k else "(CONT.)", [("Mark", 13), ("Use", 16), ("Length (mm)", 16), ("Pcs", 7)], part, red={i - n * k for i in red if n * k <= i < n * k + n})
            for k, part in enumerate(split_rows(rows, n)[:2])]
    return tabs[0] if len(tabs) == 1 else Cell(tabs, gap=3.0)


def _pile_tables(ctx, piles, checks=None, walls=None) -> list[Rec]:
    """Data of the piles and the coordinate tables."""
    from .foundations import pile_inputs
    p, _, _ = pile_inputs(ctx.model)
    given = (ctx.model.get("connections") or {}).get("piles") or {}
    f = lambda k, t: t + ("" if k in given else "  (default, not entered)")                            # noqa: E731
    rows = [["Shape, size", f("size", f"{p['shape']} {p['size'] * 1000:.0f} mm")], ["Length", f("length", f"{p['length']:g} m")],
            ["Safe load", f"{p['safe_load']:g} kN per pile" if p["safe_load"] else "NOT ENTERED: piles not checked"], ["Number", f"{len(piles)} piles"]]
    tops = [i["governing"] for i in (checks or {}).get("footings", []) if i["governing"]]
    tops += [{"max": g["service"]["max"], "combo": g["service"]["combo"], "ratio": next((c["ratio"] for c in g["checks"] if c["id"] == "pile_load"), None)}
             for g in (walls or {}).get("groups", []) if g["piles"] and g["service"]]
    top = max(tops, key=lambda g: g["ratio"] or g["max"], default=None)
    if top:
        rows.append(["Largest load", f"{top['max']:.0f} kN on a pile ({top['combo']}, service load)"])
    bad = (set() if p["safe_load"] else {2}) | ({4} if top and (top["ratio"] or 0) > 1 + 1e-9 else set())
    data = table("PILES  เสาเข็ม", [("Item", 18), ("Value (input of the model)", 46)], rows, red=bad)
    rows = [[str(q["no"]), q["footing"], f"{q['x']:.3f}", f"{q['y']:.3f}"] for q in piles]
    return [data] + [table("PILE POSITIONS (m)" + (" (CONT.)" if k else ""), [("No.", 8), ("Footing", 11), ("X", 13), ("Y", 13)], part) for k, part in enumerate(split_rows(rows, 40))]


def _member_table(ms, title="MEMBERS ON THIS PLAN"):
    seen = {}
    for m in ms:
        k = (m.mark, size_text(m.sec))
        seen.setdefault(k, [0, False])
        seen[k][1] |= m.ng
    keys = sorted(seen, key=lambda k: natural(k[0]))
    rows, red = [list(k) for k in keys], {i for i, k in enumerate(keys) if seen[k][1]}
    return table(title, [("Mark", 14), ("Section (b × h, mm)", 34)], rows, red=red) if rows else None


def _slab_table(ctx, slabs):
    seen = {}
    for s, _ in slabs:
        mk = ctx.slab_mark.get(s["id"])
        if mk:
            seen[mk[0]] = mk
    rows, red = [], set()
    from .typical import _s
    for i, (n, (_, bad, g)) in enumerate(sorted(seen.items(), key=lambda kv: natural(kv[0]))):
        rb = g["rebar"]
        if "S_bot" in rb:
            rows.append([n, f"{g['t'] * 1000:.0f}", [f"S {_s(rb['S_bot'])}", f"L {_s(rb['L_bot'])}"], [f"S {_s(rb['S_top'])}", f"L {_s(rb['L_top'])}"]])
        else:
            rows.append([n, f"{g['t'] * 1000:.0f}", [_s(rb["bot"])], [f"{_s(rb['top0'])}", f"{_s(rb['top1'])}"]])
        if bad:
            red.add(i)
    return table("SLABS AND STAIRS (S / L = short / long span)", [("Mark", 10), ("t", 7), ("Bottom (m)", 22), ("Top (m)", 22)], rows, red=red) if rows else None


def _footing_table(ds):
    rows, red = [], set()
    for i, g in enumerate((ds.get("fdn") or {}).get("groups", [])):
        rx, ry = g["rebar"].get("x"), g["rebar"].get("y")
        pl = g.get("piles")
        rows.append([g["name"], f"{g['B'] * 1000:.0f} × {g['L'] * 1000:.0f} × {g['t'] * 1000:.0f}",
                     [f"X {rx['n']}-{rx['bar']}", f"Y {ry['n']}-{ry['bar']}"] if rx else ["-"],
                     f"{len(pl['layout'])} × {pl['size'] * 1000:.0f}" if pl else "-", str(len(g["nodes"]))])
        if g["status"] != "ok":
            red.add(i)
    return table("FOOTINGS", [("Mark", 9), ("B × L × t (mm)", 26), ("Bottom bars", 18), ("Piles (mm)", 14), ("No.", 6)], rows, red=red) if rows else None


def _wall_footing_table(ds):
    from .wall_footing_draw import bar_texts
    rows, red = [], set()
    for i, g in enumerate((ds.get("wfn") or {}).get("groups", [])):
        if g["status"] != "ok":
            red.add(i)
        if not g["rebar"]:
            rows.append([g["name"], "NOT DESIGNED", ["-"], "-", str(g["n"])])
            continue
        tx, pl = bar_texts(g), g["piles"]
        rows.append([g["name"], f"{g['B'] * 1000:.0f} × {g['t'] * 1000:.0f}", [f"ACROSS {tx['T']}", f"ALONG {tx['L']}"] + ([f"TOP {tx['top']}"] if tx["top"] else []),
                     f"{pl['n']} × {pl['size'] * 1000:.0f}" if pl else "-", str(g["n"])])
    return table("FOOTINGS UNDER WALLS", [("Mark", 9), ("Width × t (mm)", 20), ("Bars (m)", 24), ("Piles (mm)", 14), ("No.", 6)], rows, red=red) if rows else None


def _wall_table(ctx, ds, marks: set):
    from .typical import _s
    rows, red = [], set()
    for g in (ds.get("wln") or {}).get("groups", []):
        if g["name"] in marks:
            rb, e = g["rebar"], g["rebar"]["ends"]
            if g["status"] != "ok":
                red.add(len(rows))
            rows.append([g["name"], f"{g['t'] * 1000:.0f}", [f"V {_s(rb['v'])}", f"H {_s(rb['h'])}"], "E.F." if rb["layers"] == 2 else "1 LAYER",
                         [f"{q['n']}-{q['bar']} HOOPED" for q in (g.get("boundary") or {}).get("zones", [])] or (f"{e['n']}-{e['bar']}" if e else "-")])
    return table("RC WALLS (V / H = vertical / horizontal)", [("Mark", 10), ("t", 7), ("Bars (m)", 22), ("Layers", 12), ("Wall ends", 14)], rows, red=red) if rows else None


def _details(cat) -> tuple[list[Rec], list[Rec]]:
    """(schedules, details at one scale per kind of figure) of a category of the typical details."""
    kinds: dict = {}
    for it in cat["items"]:
        for k, F in it["figs"].items():
            key = f"{cat['key']}/{k}"
            kinds.setdefault(key if key in DETAIL else cat["key"], []).append(F)
    titles = {id(F): F.title for fs in kinds.values() for F in fs}
    scale = {}
    for key, fs in kinds.items():
        scales, wmax, hmax = DETAIL[key]
        for F in fs:
            F.title = ""
        for s in scales:
            if all(w / MM <= wmax and h / MM <= hmax for w, h, _ in (F.paper_size(s) for F in fs)):
                break
        scale.update({id(F): s for F in fs})
    recs = []
    for it in cat["items"]:
        views = []
        for F in it["figs"].values():
            R = Rec(titles[id(F)], f"SCALE 1:{scale[id(F)]}", it["status"] != "ok")
            R.fig(F, scale[id(F)])
            views.append(R)
        recs.append(views[0] if len(views) == 1 else Cell(views, down=cat["key"] == "slabs"))
    rows = [[it["name"], it["size"], it["main"], it["secondary"] or ["-"], str(it["n"])] for it in cat["items"]]
    red = {i for i, it in enumerate(cat["items"]) if it["status"] != "ok"}
    tabs = [table(f"SCHEDULE OF {cat['title'].upper()}" + (" (CONT.)" if k else ""),
                  [("Mark", 12), ("Size", 24), ("Main bars (m)", 28), ("Stirrups / other bars (m)", 24), ("No.", 8)], part,
                  red={i - 22 * k for i in red if 22 * k <= i < 22 * k + 22}) for k, part in enumerate(split_rows(rows, 22))]
    return tabs, recs


def _detail_sheets(cats) -> list[tuple]:
    """[(Thai title, English title, placed, key)]: footings and walls apart, slabs and stairs share sheets."""
    sets: dict = {}
    for c in cats:
        sets.setdefault({"stairs": "slabs", "wall_footings": "footings"}.get(c["key"], c["key"]), []).append(c)
    out = []
    for key, cs in sets.items():
        items, owner = [], {}
        for c in cs:
            tabs, recs = _details(c)
            owner.update({id(r): c for r in tabs + recs})
            items += tabs + recs
        out += [([c for c in cs if any(owner[id(r)] is c for r, _, _ in p)], p, key) for p in pack(items)]
    names = [("แบบขยาย" + " ".join(c["title_th"] for c in on), "DETAILS: " + ", ".join(c["title"].upper() for c in on)) for on, _, _ in out]
    sheets = []
    for k, (n, (_, p, key)) in enumerate(zip(names, out)):
        sfx = f" {names[:k + 1].count(n)}" if names.count(n) > 1 else ""
        sheets.append((n[0] + sfx, n[1] + sfx, p, key))
    return sheets


def _index_sheet(ctx, ds, steel, sheets, points, lang, title) -> list[tuple]:
    x0, y0, x1, y1 = AREA
    placed = []
    head = Rec()
    head.text(0, 0, title, 15, "start", True)
    head.text(0, -6.5, "STRUCTURAL DRAWINGS  แบบโครงสร้าง", 9, "start", color="#444444")
    placed.append((head, x0, y1 - 13))
    top = y1 - 21
    col = [x0, x0 + 128, x0 + 262]
    if len(sheets) <= 18:
        lst = table("DRAWING LIST  สารบัญแบบ", [("No.", 12), ("Title", 60)], [[s.no, [s.title, s.title_en]] for s in sheets])
    else:
        lst = table("DRAWING LIST  สารบัญแบบ", [("No.", 11), ("Title", 40), ("ชื่อแผ่น", 40)], [[s.no, s.title_en, s.title] for s in sheets], size=5.6 if len(sheets) < 40 else 5.0,
                    row_h=4.6 if len(sheets) < 40 else 205.0 / len(sheets))
    ab = table("ABBREVIATIONS  คำย่อ", [("Text", 14), ("Meaning  ความหมาย", 60)], ABBREVIATIONS)
    a, ya = _stack([lst], col[0], top)
    if ya - ab.size()[1] > y0:
        a += _stack([ab], col[0], ya)[0]
    n = Rec()
    n.text(0, 0, "GENERAL NOTES  หมายเหตุทั่วไป", 7.6, "start", True)
    y = -3.0
    for k, s in enumerate(_notes(ctx, ds, steel, lang)):
        n.text(0, y - 3.0, f"{k + 1}.", 6.6, "start")
        y -= n.para(5, y, 118, s, 6.6) + 1.2
    b, yn = _stack([n], col[1], top)
    cb = _combinations(ctx)
    if cb:
        room = int((yn - y0 - 12) / 4.6)
        rows = [[i, wrap_text(t, 92, 6.2)[0]] for i, t in cb]
        if room >= 4:
            b += _stack([table("LOAD COMBINATIONS OF THE MODEL  การรวมน้ำหนัก", [("Name", 18), ("Factors", 60)],
                               rows if len(rows) <= room else rows[:room - 1] + [["...", f"{len(rows) - room + 1} more in the model"]])], col[1], yn)[0]
    mt = table("MATERIALS  วัสดุ", [("Material", 34), ("Strength", 28), ("Used in", 24)], _materials(ctx, ds))
    ld = table("LOAD CASES  น้ำหนักบรรทุก", [("Case", 9), ("Name", 26), ("Loads in the model", 34)], _loads(ctx), size=6.0)
    c, yb = _stack([mt, ld], col[2], top)
    p = Rec()
    p.text(0, 0, "OPEN POINTS  จุดที่ยังไม่ผ่านหรือยังไม่ได้ออกแบบ" if points else "All designed parts pass their checks in the program.", 7.6, "start", True, color=RED if points else INK)
    y = -3.0
    room = yb - y0 - 8
    for k, s in enumerate(points):
        h = p.para(0, y, 126, s, 6.2, color=RED)
        y -= h + 0.5
        if -y > room and k < len(points) - 1:
            p.para(0, y, 126, f"... and {len(points) - k - 1} more, see the design pages of the program", 6.2, color=RED)
            break
    d, _ = _stack([p], col[2], yb)
    return placed + a + b + c + d


ABBREVIATIONS = [["C.L.", "centreline  แนวศูนย์กลาง"], ["EL", "level in m, z of the model  ระดับ (ม.)"], ["E.F.", "each face  แต่ละด้าน"], ["DB / RB", "deformed / round bar  เหล็กข้ออ้อย / เหล็กกลม"],
                 ["@", "spacing in m  ระยะห่าง (ม.)"], ["Ld, Ldh, Ls", "development, hook, lap length  ระยะฝัง ของอ ระยะทาบ"], ["PL", "plate  แผ่นเหล็ก"],
                 ["N.G.", "no good: the check fails  ไม่ผ่าน"], ["N.T.S.", "not to scale  ไม่ตามมาตราส่วน"]]


def _elevation_title(names: list[str]) -> str:
    """Grid names, or positions ("x = 0.00 m") for a model without a grid; long lists give the first and last."""
    if not names[0]:
        return "ELEVATION"
    more = len(names) > 6
    text = ", ".join(names[:2] + ["..."] + names[-1:] if more else names) + (f" ({len(names)} FRAMES)" if more else "")
    if any("=" in n for n in names):
        return "ELEVATION AT " + text
    return ("ELEVATION ON GRID " if len(names) == 1 else "ELEVATION ON GRIDS ") + text


def _plans(ctx: Ctx, ds: dict, inc: dict, keys: set, flat: bool) -> list[Sheet]:
    """Foundation, piling, framing and roof plans and the frame elevations."""
    model = ctx.model
    sheets: list[Sheet] = []
    nogood = (_red, "Red: check fails (N.G.) or not designed")
    footings = inc["foundation"] and not flat and (any(s.get("footing") for s in model.get("supports", [])) or bool(ctx.on_walls))
    piles = pile_list(ctx) if footings else []
    if footings:
        cols = {s["node"] for s in model["supports"]}
        ms = [m for m in ctx.members if m.col and (m.i in cols or m.j in cols)]
        has_rc = any(m.rc for m in ms)
        side = [_footing_table(ds), _wall_footing_table(ds), _member_table(ms, "COLUMNS ON THE FOOTINGS"),
                _legend([(_sw_box("#3b4452" if has_rc else (ctx.colors[ms[0].sid] if ms else INK)), "Column"), (_sw_box("#ffffff"), "Footing outline"),
                         *([(_sw_box("#c9ced6"), "RC wall")] if ctx.on_walls else []),
                         *([(_sw_box("#ffffff", "#6b7280", (0.9, 0.6)), "Pile below the footing")] if piles else []), nogood]),
                _see(keys | ({"piles"} if piles else set()), [("piles", "Pile positions"), ("footings", "Footing details"), ("columns", "Column bars"), ("walls", "Wall bars"), ("plates", "Base plates and bolts")])]
        sheets.append(_plan_sheet("แปลนฐานรากและเสา", "FOUNDATION AND COLUMN PLAN", foundation_plan(ctx, "FOUNDATION PLAN"), side, "foundation"))
    if piles:
        data, *tabs = _pile_tables(ctx, piles, ds.get("piles"), ds.get("wfn"))
        org = Rec()
        org.text(0, 0, "X, Y: coordinates of the model" + (f"; grid {ctx.gx[0][0]}-{ctx.gy[0][0]} is at ({ctx.gx[0][1]:.3f}, {ctx.gy[0][1]:.3f})" if ctx.gx and ctx.gy else "") + ".", 6, "start")
        beside = tabs if len(tabs) <= 2 else []
        sheets.append(_plan_sheet("ผังตำแหน่งเสาเข็ม", "PILING PLAN", piling_plan(ctx, piles, "PILING PLAN"), [data, Cell(beside, gap=4.0) if len(beside) > 1 else beside[0] if beside else None, org], "piles"))
        if not beside:
            pg = pack(tabs)
            sheets += [Sheet("ตารางพิกัดเสาเข็ม" + (f" {k + 1}" if len(pg) > 1 else ""), "PILE POSITIONS" + (f" {k + 1}" if len(pg) > 1 else ""), q, "piles") for k, q in enumerate(pg)]
    if inc["framing"] and not flat:
        for f in ctx.floors():
            ms = f["beams"] + f["mid"] + f["up"]
            what = ("แปลนคานและพื้น", "FLOOR FRAMING PLAN") if f["slabs"] else ("แปลนคาน", "BEAM PLAN")
            leg = [(_sw_line(), "Beam at true width"), *([(_sw_line(dash=(1.2, 0.7)), "Beam below this level, mark in ( ): " + ", ".join(f"EL {z:+.2f}" for z in sorted({round(float(m.a[2]), 2) for m in f["mid"]})[:4]))] if f["mid"] else []),
                   (_sw_box("#3b4452"), "Column going up"), (_sw_box("#ffffff", dash=(0.8, 0.5)), "Column ending at this level"), *([(_sw_box("#c9ced6"), "RC wall, mark and thickness")] if f["walls"] else []), nogood]
            see = [("beams", "Beam bars, elevations"), ("columns", "Column bars, elevations"), ("slabs", "Slab and stair details"), ("walls", "Wall bars"), ("standard", "Hooks, laps, cover"), ("seismic", "Seismic hoops, joints")]
            sheets.append(_plan_sheet(f"{what[0]} {f['name']} ระดับ {f['z']:+.2f}", f"{what[1]} {f['name']} (EL {f['z']:+.3f})",
                                      floor_plan(ctx, f, f"{what[1]} {f['name']}  EL {f['z']:+.3f}"),
                                      [_member_table(ms), _slab_table(ctx, f["slabs"]), _wall_table(ctx, ds, {t for w in f["walls"] for t in w[2].split()}), _legend(leg), _see(keys, see)], "framing"))
        rf = ctx.roofs()
        n = sum(not r["ties"] for r in rf)
        i = 0
        for r in rf:
            if r["ties"]:
                th, en = "แปลนค้ำยันระดับคอร์ดล่าง", "BOTTOM CHORD PLAN: TIES"
            else:
                i += 1
                th, en = "แปลนโครงหลังคา" + (f" {i}" if n > 1 else ""), "ROOF FRAMING PLAN" + (f" {i}" if n > 1 else "")
            lv = f"EL {r['z0']:+.2f}" + (f" TO {r['z1']:+.2f}" if r["z1"] - r["z0"] > 0.01 else "")
            pt = _piece_table(ctx, r["members"])
            sids = list(dict.fromkeys(m.sid for m in r["members"]))
            leg = [(_sw_line(ctx.colors.get(q, INK), w=0.25), f"{q}: {size_text(model['sections'][q])}") for q in sids]
            leg += [(_sw_line("#b6bcc6"), "Beams or chords below")] if r["under"] else []
            leg += [(_sw_box("#ffffff", dash=(0.8, 0.5)), "Column below"), nogood]
            sheets.append(_plan_sheet(th, f"{en} ({lv})", roof_plan(ctx, r, f"{en}  {lv}"),
                                      [_legend(leg), pt, _see(keys, [("steel", "Sections and pieces"), ("trusses", "Truss details"), ("joints", "Joints at columns")])], "roof"))
    if inc["elevations"]:
        aw, ah = AREA[2] - AREA[0], AREA[3] - AREA[1]
        see = [k for k in ("columns", "beams", "walls", "steel", "trusses") if k in keys]
        note = "   SEE " + ", ".join(f"{{@{k}}}" for k in see) if see else ""
        builds = [elevation(ctx, e, _elevation_title(e["names"])) for e in ctx.elevations()]
        if builds:
            half = len(builds) > 1
            start = max(_scale_index(b, (aw - 12) / 2 if half else aw, (ah - 8) / (2 if len(builds) > 2 else 1)) for b in builds)
            if len(builds) > 2 and SCALES[start] > 100:    # two on a sheet instead of four, when that gives a larger scale
                two = max(_scale_index(b, (aw - 12) / 2, ah) for b in builds)
                start = two if two < start and len(builds) <= 8 else start
            if half and SCALES[start] > 125:               # wide frames: one above the other reads better than tiny pairs
                start = min(start, max(_scale_index(b, aw, (ah - 8) / 2) for b in builds))
            recs = [b(SCALES[start]) for b in builds]
            for r in recs:
                r.sub += note
            pages = pack(recs)
            for k, p in enumerate(pages):
                sheets.append(Sheet("รูปด้านโครงสร้างตามแนวเสา" + (f" {k + 1}" if len(pages) > 1 else ""),
                                    "FRAME ELEVATIONS" + (f" {k + 1}" if len(pages) > 1 else ""), p, "elevations"))
    return sheets


def build_drawings(model: dict, rc_options: dict | None = None, steel_code: str | None = None, info: dict | None = None,
                   include: dict | None = None, status: str = "preliminary", lang: str = "th") -> bytes:
    """A3 drawing set as PDF. ``info``: title block fields (INFO_KEYS, ``title``, ``date``); empty ones stay blank."""
    from reportlab.pdfgen.canvas import Canvas

    from .detailing import anchorage_points, beam_lines, column_stacks, end_anchorage
    from .drawing_rc import beam_sheets, column_sheets, standard_sheet
    from .drawing_steel import connection_points, steel_sheets
    from .report import _register_thai
    if status not in STATUS:
        raise DrawingError(f"Unknown issue status {status!r}")
    if not model.get("elements"):
        raise DrawingError("The model has no members to draw")
    _register_thai()
    info = {k: str(v or "").strip() for k, v in (info or {}).items()}
    inc = {**{k: True for k in PARTS}, **(include or {})}
    ds, steel, types, defl = _design(model, rc_options, steel_code)
    ctx = Ctx(model, ds, steel, types)
    lines, ends, stacks = [], [], []
    if types:
        lines, stacks = beam_lines(ctx), column_stacks(ctx)
        ends = end_anchorage(ctx, lines)
        for k, q in enumerate(stacks):
            q["name"] = f"CL-{k + 1}"
    points = open_points(ctx, ds, steel, defl) + anchorage_points(ends) + connection_points(ctx, ds.get("conn"))
    title = info.get("title") or model.get("name") or "Structural model"
    flat = ctx.flat is not None
    # schedules and details first: the plans refer to them
    std, late = [], []
    if inc["members"] and types:
        late = column_sheets(ctx, ds, stacks) + beam_sheets(ctx, ds, lines)
        std = standard_sheet(ctx, ds, lang) if late else []
    if inc["members"]:
        from .drawing_seismic import seismic_sheets
        late += seismic_sheets(ctx, ds, lang)
    if inc["details"]:
        from .typical import typical_sheet
        ty = typical_sheet(model, None, ds["fdn"], ds["sdn"], ds["stn"], wln=ds["wln"], wfn=ds["wfn"], eqd=ds.get("eqd"))
        late += [Sheet(*q) for q in _detail_sheets(ty["categories"])]
    if inc["steel"]:
        late += steel_sheets(ctx, ds.get("conn"))
    keys = {s.key for s in std + late if s.key}
    sheets = std + _plans(ctx, ds, inc, keys, flat) + late
    if not sheets:
        raise DrawingError("Nothing to draw: choose at least one part the model has")
    first = Sheet("สารบัญแบบและหมายเหตุ", "DRAWING LIST AND GENERAL NOTES", [])
    sheets.insert(0, first)
    for k, s in enumerate(sheets):
        s.no = f"S-{k + 1:02d}"
    first.placed = _index_sheet(ctx, ds, steel, sheets, points, lang, title)
    resolve(sheets)

    forced = bool(points)
    st = (STATUS["preliminary"] if forced else STATUS[status], RED if forced or status == "preliminary" else INK)
    th = lang == "th"
    hoops = any(t["rebar"].get("hoop") for t in (types or {}).get("beams", []))
    left = ([("การตัดเหล็ก", "bar cut-offs")] + ([] if hoops else [("แรงเฉือนในจุดต่อ", "joint shear"), ("รายละเอียดต้านแผ่นดินไหว", "seismic detailing")]) if types else []) + \
        ([("แผ่นประกับ รอยเชื่อม และรอยต่อเหล็ก", "steel gussets, welds and splices")] if steel else [])
    left += [("แผ่นรองเสาและจุดต่อที่เสา", "base plates and joints at columns")] if steel and not ds.get("conn") else []
    left = left or [("จุดต่อ", "joints")]
    tb = [("มีจุดที่ยังไม่ผ่านหรือยังไม่ได้ออกแบบ ดูแผ่น S-01" if th else "Some parts fail or are not designed: see sheet S-01.")] if points else []
    tb += (["เขียนจากโมเดลด้วยโปรแกรม Structural Analyze ระยะเป็นมิลลิเมตร ระดับเป็นเมตร ห้ามวัดจากแบบ",
            "ยังไม่ได้ออกแบบและไม่แสดง: " + ", ".join(n[0] for n in left),
            "วิศวกรผู้ออกแบบต้องตรวจสอบก่อนใช้งาน"] if th else
           ["Drawn from the model by Structural Analyze. Dimensions in mm, levels in m. Do not scale.",
            "Not designed, not shown: " + ", ".join(n[1] for n in left) + ".",
            "To be checked by the responsible engineer before use."])
    date = info.get("date") or _dt.date.today().isoformat()
    tbinfo = {k: info.get(k, "") for k in INFO_KEYS}
    tbinfo["project"] = tbinfo["project"] or title
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(W * MM, H * MM))
    c.setTitle(f"{title}: structural drawings")
    c.setAuthor(info.get("engineer") or "Structural Analyze")
    c.setSubject("Structural drawings")
    for k, s in enumerate(sheets):
        for rec, x, y in s.placed:
            rec.draw(c, x, y)
        frame(c, s, k + 1, len(sheets), tbinfo, st, tb, date)
        c.bookmarkPage(s.no)
        c.addOutlineEntry(f"{s.no} {s.title_en}", s.no, 0)
        c.showPage()
    c.save()
    return buf.getvalue()


def _scale_index(build, w, h) -> int:
    _, s = fit_scale(build, w, h)
    return SCALES.index(s)
