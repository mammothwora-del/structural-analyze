"""Structural drawings as one A3 PDF: index and notes, foundation plan, framing plan of every level, roof plans, grid
elevations and the reinforcement details of the designed parts, each view at a stated standard scale.

The model is analysed and designed again for the set, so marks (F1, B-1, SL1, ...) and bars are those of the designs and the
same as on the typical details page (typical.py). Parts that fail a check or have no design are drawn in red with "N.G." or
"NOT DESIGNED", listed on the first sheet, and keep the set at PRELIMINARY. Connections, anchorage, laps and bar cut-offs
are not designed by the program: they are not drawn, and the notes say so.
"""
from __future__ import annotations

import datetime as _dt
import io

from .drawing_sheet import (AREA, INFO_KEYS, INK, MM, RED, Cell, H, Rec, Sheet, W, fit_scale, frame, pack, split_rows, table)
from .drawing_views import Ctx, elevation, floor_plan, foundation_plan, natural, ng_text, roof_plan, size_text

STATUS = {"preliminary": "PRELIMINARY - NOT FOR CONSTRUCTION", "approval": "ISSUED FOR APPROVAL", "construction": "ISSUED FOR CONSTRUCTION"}
PARTS = ("foundation", "framing", "elevations", "details")
DETAIL = {                           # (part, figure): allowed scales, largest view (mm)
    "footings": ((20, 25, 30, 40, 50, 75, 100), 132, 95), "columns": ((10, 15, 20, 25, 30, 40, 50), 92, 72),
    "beams": ((10, 15, 20, 25, 30, 40, 50), 92, 72), "slabs/plan": ((40, 50, 75, 100, 150), 135, 150),
    "slabs/section": ((25, 30, 40, 50, 75, 100, 150), 135, 70), "stairs": ((20, 25, 30, 40, 50, 75, 100), 190, 150)}


class DrawingError(ValueError):
    pass


def _design(model, rc_options, steel_code):
    from .analysis import analyze
    from .sections import MATERIALS
    from .steel_design import steel_design
    from .typical import design_all, member_types
    res = analyze(model)
    ds = design_all(model, rc_options, res)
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
    return ds, steel, member_types(model, ds["rc"]) if ds["rc"] else None, defl


def open_points(ctx: Ctx, ds: dict, steel: dict | None, defl: dict | None = None) -> list[str]:
    """Everything that fails or has no finished design, in words for the first sheet."""
    out = list(ds["errors"])
    nc = [i for i, r in ((steel or {}).get("members") or {}).items() if r.get("status") == "not_covered"]
    for m in ctx.members:
        if m.ng and m.id not in nc:
            out.append(f"{m.id} ({m.sid}): {m.note or 'NOT DESIGNED'}")
    for part, label in (("fdn", "Footing"), ("sdn", "Slab"), ("stn", "Stair")):
        for g in (ds.get(part) or {}).get("groups", []):
            if g["status"] != "ok":
                gv = (g.get("governing") or {}).get("name", "")
                out.append(f"{label} {g['name']}: " + (f"{ng_text(g['util'])}, {gv}" if g["status"] == "fail" else "NOT COVERED by the design, see the footing design page"
                                                      if part == "fdn" else "NOT COVERED by the design"))
        for n in (ds.get(part) or {}).get("not_covered", []) if part != "fdn" else []:
            out.append(f"{n['label']}: NOT DESIGNED, {n['reason']}")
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
    if ctx.model.get("walls"):
        out.append(f"{len(ctx.model['walls'])} wall panels: NOT DESIGNED (no reinforcement)")
    return out


def _notes(ctx, ds, steel, lang) -> list[str]:
    from .typical import NOTES
    th = lang == "th"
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
    if steel:
        add(f"Steel members checked to {steel.get('code_name', '')}. Steel connections, base plates, gussets and welds are not on these drawings.",
            f"ตรวจชิ้นส่วนเหล็กตาม {steel.get('code_name', '')} แบบชุดนี้ไม่รวมจุดต่อ แผ่นรองเสา แผ่นประกับ และรอยเชื่อม")
    if ds.get("rc") or ds.get("sdn"):
        out.extend(n[1 if th else 0] for n in NOTES)
    return out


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
    rows = []
    for lc in ctx.model.get("load_cases", []):
        qs = sorted({round(abs(float(ld["q"])), 2) for ld in ctx.model.get("loads", []) if ld.get("case") == lc["id"] and ld.get("kind") == "area" and ld.get("q")})
        txt = ("self weight" + (" + " if qs else "")) if lc.get("self_weight") else ""
        txt += ("area " + ", ".join(f"{q:g}" for q in qs[:6]) + (" ..." if len(qs) > 6 else "") + " kN/m²") if qs else ""
        rows.append([lc["id"], str(lc.get("name", "")), txt or "see the model"])
    return rows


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


def _plan_sheet(title, en, build, side, area=AREA):
    x0, y0, x1, y1 = area
    side = [r for r in side if r]
    sw = min(max([r.size()[0] for r in side] + [40.0]), 130.0)
    pw = x1 - x0 - sw - 8
    rec, _ = fit_scale(build, pw, y1 - y0)
    w, h = rec.size()
    placed, _ = _stack(side, x1 - sw, y1)
    placed.append((rec, x0 + (pw - w) / 2, y0 + (y1 - y0 - h) / 2))
    return Sheet(title, en, placed)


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
    """[(Thai title, English title, placed)]: footings, columns and beams share sheets, and so do slabs and stairs."""
    sets: dict = {}
    for c in cats:
        sets.setdefault(c["key"] in ("slabs", "stairs"), []).append(c)
    out = []
    for cs in sets.values():
        items, owner = [], {}
        for c in cs:
            tabs, recs = _details(c)
            owner.update({id(r): c for r in tabs + recs})
            items += tabs + recs
        out += [([c for c in cs if any(owner[id(r)] is c for r, _, _ in p)], p) for p in pack(items)]
    names = [("แบบขยายเหล็กเสริม" + " ".join(c["title_th"] for c in on), "DETAILS: " + ", ".join(c["title"].upper() for c in on)) for on, _ in out]
    sheets = []
    for k, (n, (_, p)) in enumerate(zip(names, out)):
        sfx = f" {names[:k + 1].count(n)}" if names.count(n) > 1 else ""
        sheets.append((n[0] + sfx, n[1] + sfx, p))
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
    lst = table("DRAWING LIST  สารบัญแบบ", [("No.", 12), ("Title", 60)], [[s.no, [s.title, s.title_en]] for s in sheets])
    a, _ = _stack([lst], col[0], top)
    n = Rec()
    n.text(0, 0, "GENERAL NOTES  หมายเหตุทั่วไป", 7.6, "start", True)
    y = -3.0
    for k, s in enumerate(_notes(ctx, ds, steel, lang)):
        n.text(0, y - 3.0, f"{k + 1}.", 6.6, "start")
        y -= n.para(5, y, 118, s, 6.6) + 1.2
    b, _ = _stack([n], col[1], top)
    mt = table("MATERIALS  วัสดุ", [("Material", 34), ("Strength", 28), ("Used in", 24)], _materials(ctx, ds))
    ld = table("LOAD CASES  น้ำหนักบรรทุก", [("Case", 10), ("Name", 36), ("Loads in the model", 34)], _loads(ctx))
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


def _elevation_title(names: list[str]) -> str:
    """Grid names, or positions ("x = 0.00 m") for a model without a grid; long lists give the first and last."""
    if not names[0]:
        return "ELEVATION"
    more = len(names) > 6
    text = ", ".join(names[:2] + ["..."] + names[-1:] if more else names) + (f" ({len(names)} FRAMES)" if more else "")
    if any("=" in n for n in names):
        return "ELEVATION AT " + text
    return ("ELEVATION ON GRID " if len(names) == 1 else "ELEVATION ON GRIDS ") + text


def build_drawings(model: dict, rc_options: dict | None = None, steel_code: str | None = None, info: dict | None = None,
                   include: dict | None = None, status: str = "preliminary", lang: str = "th") -> bytes:
    """A3 drawing set as PDF. ``info``: title block fields (INFO_KEYS, ``title``, ``date``); empty ones stay blank."""
    from reportlab.pdfgen.canvas import Canvas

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
    points = open_points(ctx, ds, steel, defl)
    title = info.get("title") or model.get("name") or "Structural model"
    sheets: list[Sheet] = []
    flat = ctx.flat is not None
    nogood = (_red, "Red: check fails (N.G.) or not designed")

    if inc["foundation"] and not flat and any(s.get("footing") for s in model.get("supports", [])):
        cols = {s["node"] for s in model["supports"]}
        ms = [m for m in ctx.members if m.col and (m.i in cols or m.j in cols)]
        has_rc = any(m.rc for m in ms)
        side = [_footing_table(ds), _member_table(ms, "COLUMNS ON THE FOOTINGS"),
                _legend([(_sw_box("#3b4452" if has_rc else (ctx.colors[ms[0].sid] if ms else INK)), "Column"), (_sw_box("#ffffff"), "Footing outline"),
                         *([(_sw_box("#ffffff", "#6b7280", (0.9, 0.6)), "Pile below the footing")] if any((g or {}).get("piles") for g in ctx.footing.values()) else []), nogood])]
        sheets.append(_plan_sheet("แปลนฐานรากและเสา", "FOUNDATION AND COLUMN PLAN", foundation_plan(ctx, "FOUNDATION PLAN"), side))
    if inc["framing"] and not flat:
        for f in ctx.floors():
            ms = f["beams"] + f["mid"] + f["up"]
            what = ("แปลนคานและพื้น", "FLOOR FRAMING PLAN") if f["slabs"] else ("แปลนคาน", "BEAM PLAN")
            leg = [(_sw_line(), "Beam at true width"), *([(_sw_line(dash=(1.2, 0.7)), "Beam below this level, mark in ( ): " + ", ".join(f"EL {z:+.2f}" for z in sorted({round(float(m.a[2]), 2) for m in f["mid"]})[:4]))] if f["mid"] else []),
                   (_sw_box("#3b4452"), "Column going up"), (_sw_box("#ffffff", dash=(0.8, 0.5)), "Column ending at this level"), nogood]
            sheets.append(_plan_sheet(f"{what[0]} {f['name']} ระดับ {f['z']:+.2f}", f"{what[1]} {f['name']} (EL {f['z']:+.3f})",
                                      floor_plan(ctx, f, f"{what[1]} {f['name']}  EL {f['z']:+.3f}"),
                                      [_member_table(ms), _slab_table(ctx, f["slabs"]), _legend(leg)]))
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
            sids = list(dict.fromkeys(m.sid for m in r["members"]))
            leg = [(_sw_line(ctx.colors.get(s, INK), w=0.25), f"{s}: {size_text(model['sections'][s])}") for s in sids]
            leg += [(_sw_line("#b6bcc6"), "Beams or chords below")] if r["under"] else []
            leg += [(_sw_box("#ffffff", dash=(0.8, 0.5)), "Column below"), nogood]
            sheets.append(_plan_sheet(th, f"{en} ({lv})", roof_plan(ctx, r, f"{en}  {lv}"), [_legend(leg)]))
    if inc["elevations"]:
        recs = []
        aw, ah = AREA[2] - AREA[0], AREA[3] - AREA[1]
        els = ctx.elevations()
        builds = [elevation(ctx, e, _elevation_title(e["names"])) for e in els]
        if builds:
            half = len(builds) > 1
            start = max(_scale_index(b, (aw - 12) / 2 if half else aw, (ah - 8) / (2 if len(builds) > 2 else 1)) for b in builds)
            from .drawing_sheet import SCALES
            if half and SCALES[start] > 125:               # wide frames: one above the other reads better than tiny pairs
                start = min(start, max(_scale_index(b, aw, (ah - 8) / 2) for b in builds))
            recs = [b(SCALES[start]) for b in builds]
            pages = pack(recs)
            for k, p in enumerate(pages):
                sheets.append(Sheet("รูปด้านโครงสร้างตามแนวเสา" + (f" {k + 1}" if len(pages) > 1 else ""),
                                    "FRAME ELEVATIONS" + (f" {k + 1}" if len(pages) > 1 else ""), p))
    if inc["details"]:
        from .typical import typical_sheet
        ty = typical_sheet(model, ds["rc"], ds["fdn"], ds["sdn"], ds["stn"])
        sheets += [Sheet(*q) for q in _detail_sheets(ty["categories"])]
    if not sheets:
        raise DrawingError("Nothing to draw: choose at least one part the model has")
    first = Sheet("สารบัญแบบและหมายเหตุ", "DRAWING LIST AND GENERAL NOTES", [])
    sheets.insert(0, first)
    for k, s in enumerate(sheets):
        s.no = f"S-{k + 1:02d}"
    first.placed = _index_sheet(ctx, ds, steel, sheets, points, lang, title)

    forced = bool(points)
    st = (STATUS["preliminary"] if forced else STATUS[status], RED if forced or status == "preliminary" else INK)
    th = lang == "th"
    tb = [("มีจุดที่ยังไม่ผ่านหรือยังไม่ได้ออกแบบ ดูแผ่น S-01" if th else "Some parts fail or are not designed: see sheet S-01.")] if points else []
    tb += (["เขียนจากโมเดลด้วยโปรแกรม Structural Analyze ระยะเป็นมิลลิเมตร ระดับเป็นเมตร ห้ามวัดจากแบบ",
            "ยังไม่ได้ออกแบบและไม่แสดง: ระยะฝัง ระยะทาบ การตัดเหล็ก รอยต่อ และจุดต่อโครงเหล็ก",
            "วิศวกรผู้ออกแบบต้องตรวจสอบก่อนใช้งาน"] if th else
           ["Drawn from the model by Structural Analyze. Dimensions in mm, levels in m. Do not scale.",
            "Not designed, not shown: anchorage, laps, bar cut-offs, joints and steel connections.",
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
    from .drawing_sheet import SCALES
    _, s = fit_scale(build, w, h)
    return SCALES.index(s)
