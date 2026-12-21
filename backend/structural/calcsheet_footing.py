"""Footing pages of the Thai calculation sheet (calcsheet.py): one design sheet and one reinforcement detail sheet for
every footing type of footing_design.py, plus a footing schedule."""
from __future__ import annotations

from .calcsheet import KG, bar, esc, f, grid_table, mark, row, rows
from .rc_design import BARS

TYPE_TH = {"piles": "ฐานรากบนเสาเข็ม (Pile cap)", "spread": "ฐานแผ่บนดิน (Spread footing)"}


NAME_TH = {"flexure": "การดัด", "shear": "แรงเฉือนทางเดียว", "punching": "แรงเฉือนทะลุรอบเสา", "punching_pile": "แรงเฉือนทะลุรอบเข็ม",
           "as_min": "เหล็กเสริมน้อยสุด", "rho_max": "อัตราส่วนเหล็กสูงสุด", "spacing": "ระยะเรียงเหล็ก", "anchorage": "ระยะฝังเหล็ก",
           "depth": "ความลึกเหนือเหล็กล่าง", "bearing": "แรงแบกทานที่โคนเสา", "dowels": "เหล็กเดือย", "dowel_ld": "ระยะฝังเหล็กเดือย",
           "bearing_soil": "แรงแบกทานของดิน", "overturning": "การพลิกคว่ำ", "band": "เหล็กแถบกลางด้านสั้น"}


def name_th(c: dict) -> str:
    cid = c.get("id", "")
    if cid in NAME_TH:
        return NAME_TH[cid]
    base, _, ax = cid.rpartition("_")
    if base in NAME_TH and ax in ("x", "y"):
        return f"{NAME_TH[base]} แนว {ax.upper()}"
    return c.get("name", cid)


def _kg(v):
    return f"{abs(v) * KG:,.0f}"


def _ok(c):
    return c["ratio"] <= 1 + 1e-9


def footing_sheet(g: dict, fd: dict) -> tuple[str, str]:
    ck = {c["id"]: c for c in g["checks"]}
    col = g["column"]
    opt = fd["options"]
    fc, fy = g["fc"], g["fy"]
    rx, ry = g["rebar"]["x"], g["rebar"]["y"]
    cover = g["cover"]
    tc = g["t"] * 100
    body = [bar("1. ข้อมูลฐานรากและวัสดุ"),
            rows(row("ชนิดฐานราก", "", TYPE_TH[g["type"]], "", "in"),
                 row("ฐานรากในกลุ่มนี้", "", f"{len(g['members'])} ฐาน", "", "fem", note=esc(", ".join(g["members"]))),
                 row("ขนาดฐานราก (ข้อมูลจากแบบจำลอง)", "B × L × t", f"{g['B'] * 100:.0f} × {g['L'] * 100:.0f} × {tc:.0f}", "ซม.", "in"),
                 row("เสา / พื้นที่รับแรงที่โคนเสา", "c1 × c2", f"{col['c1'] * 100:.0f} × {col['c2'] * 100:.0f}", "ซม.", "in",
                     note=esc(col.get("section") or "")),
                 row("กำลังอัดคอนกรีตฐานราก", "f'c", f(fc, 0), "กก./ตร.ซม.", "in",
                     note="" if opt.get("fc") else ("ตามคอนกรีตของเสา" if col.get("fc") else "ค่าสมมติ 240 กก./ตร.ซม. (เสาเหล็ก)")),
                 row(f"กำลังครากเหล็กเสริม {esc(g['grade'])}", "fy", f(fy, 0), "กก./ตร.ซม.", "in"),
                 row("ระยะหุ้มคอนกรีต (หล่อติดดิน ACI 7.7.1)", "covering", f(cover, 1), "ซม.", "in"),
                 *([row("เสาเข็ม", "", f"{len(g['piles']['layout'])} ต้น {esc(g['piles']['shape'])} {g['piles']['size'] * 1000:.0f} มม.", "", "in",
                        note="ตำแหน่งเข็ม (ม.): " + ", ".join(f"({x:+.3f}, {y:+.3f})" for x, y in g["piles"]["layout"]))]
                   if g.get("piles") else []))]
    dx, dy, da = g["d"]["x"], g["d"]["y"], g["d"]["avg"]
    dbx, dby = BARS[rx["bar"]][0], BARS[ry["bar"]][0]
    body += [bar("2. ความลึกประสิทธิผล (เหล็กแนว X อยู่ชั้นล่าง)"),
             rows(row("เหล็กแนว X", "dx = t − covering − db/2", f(dx, 1), "ซม.", note=f"{tc:.0f} − {cover:.1f} − {dbx:.1f}/2"),
                  row("เหล็กแนว Y", "dy = dx − (dbx + dby)/2", f(dy, 1), "ซม."),
                  row("ค่าเฉลี่ย (เฉือนสองทาง)", "d", f(da, 1), "ซม."))]
    # ---- loads
    dm = fd["_demands"]
    P = dm.get("P", {})
    if P:
        body += [bar("3. แรงกระทำประลัยจากการวิเคราะห์"),
                 rows(row("แรงอัดประลัยสูงสุดที่โคนเสา", "Pu", _kg(P["value"]), "กก.", "fem", note=f"{esc(P['combo'])} ที่ {esc(P['where'])}"),
                      *([row("น้ำหนักฐานรากรวมในแรงเข็ม (ตัวคูณน้ำหนักบรรทุกคงที่ของสมการ)", "", "รวม", "", note="และหักออกที่หน้าตัดตรวจ")]
                        if g["type"] == "piles" else
                        [row("แรงดันดินสุทธิประลัย", "qu = Pu/A ± M/S", "", "", note="น้ำหนักฐานรากหักล้างกับแรงดันดินของตัวเอง กรณีดินรับแรงไม่เต็มฐานคำนวณแบบดินไม่รับแรงดึง")]))]
    # ---- two-way shear
    n = 4
    parts = []
    c = ck.get("punching")
    if c:
        d_ = c["detail"]
        if g["type"] == "spread":
            parts += [row("เส้นรอบรูปวิกฤตที่ d/2", "b0", f(d_["b0 (cm)"], 1), "ซม."),
                      row("แรงเฉือนประลัย", "Vu", _kg(d_["Vu (kN)"]), "กก.", note=esc(c["combo"]) + " " + esc(c["where"])),
                      row("โมเมนต์ถ่ายเข้าฐาน (ACI 11.12.6)", "γv", f"{d_['gamma_v (My)']:.2f} / {d_['gamma_v (Mx)']:.2f}", ""),
                      row("หน่วยแรงเฉือนประลัย", "vu = Vu/(b0 d) + γv Mu c/Jc", f(c["demand"], 2), "กก./ตร.ซม."),
                      row("กำลังเฉือนคอนกรีต", "vc", f(d_["vc (ksc)"], 2), "กก./ตร.ซม.",
                          note="vc = min[0.53(1 + 2/βc), 0.27(αs d/b0 + 2), 1.06] √f'c ; αs = 40"),
                      row("ตรวจ", "vu ≤ φvc", f"{c['demand']:.2f} ≤ {c['capacity']:.2f}", "กก./ตร.ซม.", ok=_ok(c))]
        else:
            parts += [row("เส้นรอบรูปวิกฤตที่ d/2 รอบเสา", "b0", f(d_["b0 (cm)"], 1), "ซม."),
                      row("แรงเข็มนอกเส้นรอบรูป (ACI 15.5.4) หักน้ำหนักฐาน", "Vu", _kg(c["demand"]), "กก.", "fem",
                          note=esc(c["combo"]) + " " + esc(c["where"])),
                      row("กำลังเฉือนคอนกรีต", "vc", f(d_["vc (ksc)"], 2), "กก./ตร.ซม.",
                          note="vc = min[0.53(1 + 2/βc), 0.27(αs d/b0 + 2), 1.06] √f'c"),
                      row("ตรวจ", "Vu ≤ φ vc b0 d", f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", "กก.", ok=_ok(c))]
    c = ck.get("punching_pile")
    if c:
        d_ = c["detail"]
        parts += [row("แรงเข็มประลัยสูงสุด", "Pu,pile", _kg(c["demand"]), "กก.", "fem", note=f"เข็มที่ {esc(d_['pile at (m)'])} ม. {esc(c['combo'])}"),
                  row("เส้นรอบรูปวิกฤตรอบเข็ม (ตัดที่ขอบฐาน)", "b0", f(d_["b0 (cm)"], 1), "ซม.", note=f"αs = {d_['alpha_s']}"),
                  row("ตรวจแรงเฉือนทะลุรอบเข็ม", "Pu ≤ φ vc b0 d", f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", "กก.", ok=_ok(c))]
    if parts:
        body += [bar(f"{n}. แรงเฉือนแบบสองทาง (เจาะทะลุ) φ = 0.85"), rows(*parts)]
        n += 1
    # ---- one-way shear
    parts = []
    for ax in ("x", "y"):
        c = ck.get(f"shear_{ax}")
        if c:
            d_ = c["detail"]
            parts.append(row(f"หน้าตัดตั้งฉากแนว {ax.upper()} ที่ระยะ d จากผิวเสา", "Vu ≤ φ 0.53√f'c b d",
                             f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", "กก.", ok=_ok(c),
                             note=f"b = {d_['b (cm)']:.0f} ซม., d = {d_['d (cm)']:.1f} ซม. {esc(c['combo'])}"))
    body += [bar(f"{n}. แรงเฉือนทางเดียว (ACI 15.5.2, 11.3.1.1) φ = 0.85"), rows(*parts)]
    n += 1
    part_a, body = "".join(body), []
    # ---- flexure
    parts = []
    rt = {"SR24": 0.0025, "SD30": 0.0020}.get(g["grade"], 0.0018)
    for ax, rb in (("x", rx), ("y", ry)):
        c = ck[f"flexure_{ax}"]
        d_ = c["detail"]
        parts += [row(f"โมเมนต์ประลัยที่ผิวเสา เหล็กแนว {ax.upper()}", "Mu", _kg(c["demand"]), "กก.-ม.", "fem",
                      note=f"{esc(c['combo'])} {esc(c['where'])}; หน้าตัดห่างศูนย์ {d_['section from centre (m)']:.3f} ม."),
                  row("เหล็กเสริมที่ต้องการ", "As,req", f(rb["As_req"] or 0, 2), "ตร.ซม.",
                      note=f"Rn = Mu/(φ b d²), ρ = 0.85f'c/fy [1 − √(1 − 2Rn/0.85f'c)], b = {rb['width']:.0f} ซม., d = {rb['d']:.1f} ซม."),
                  row("เหล็กเสริมน้อยสุด (กันร้าว)", "As,min = ρt b t", f(rb["As_min"], 2), "ตร.ซม.", note=f"ρt = {rt}"),
                  *([row("แถบกลางฐานด้านสั้น (ACI 15.4.4.2)", "2/(β+1)", f(2 / (rb['band']['beta'] + 1), 3), "",
                         note="ใช้ระยะเรียงในแถบกลางตลอดความกว้าง (ปลอดภัย)")] if rb.get("band") else []),
                  row("เลือกเหล็กเสริมล่าง", "", f"{rb['n']}-{rb['bar']} @ {rb['s']:.1f} ซม.", "", "calc",
                      note=f"As = {rb['As_prov']:.2f} ตร.ซม."),
                  row("กำลังดัดที่ได้", "φMn = 0.9 As fy (d − a/2)", _kg(c["capacity"]), "กก.-ม.", ok=_ok(c),
                      note=f"a = As fy/(0.85 f'c b) = {d_['a (cm)']:.2f} ซม.")]
    body += [bar(f"{n}. โมเมนต์ดัดและเหล็กเสริมล่าง φ = 0.90"), rows(*parts)]
    n += 1
    # ---- detailing
    parts = []
    for ax, rb in (("x", rx), ("y", ry)):
        c = ck[f"anchorage_{ax}"]
        d_ = c["detail"]
        parts.append(row(f"ระยะฝังเหล็กแนว {ax.upper()} " + ("ปลายงอฉาก (ACI 12.5)" if d_["hooked"] else "ปลายตรง (ACI 12.2)"),
                         "ldh ≤ ระยะที่มี" if d_["hooked"] else "ld ≤ ระยะที่มี", f"{c['demand']:.1f} ≤ {c['capacity']:.1f}", "ซม.",
                         ok=_ok(c), note="ldh = 0.0754 fy db/√f'c ≥ 8db, 15 ซม. ; ระยะที่มี = จากหน้าตัดวิกฤตถึงปลายเหล็กหักระยะหุ้ม"))
        cs = ck.get(f"spacing_{ax}")
        if cs:
            parts.append(row(f"ระยะเรียงเหล็กแนว {ax.upper()}", "s ≤ min(3t, 45 ซม., ค่าที่ตั้ง)", f"{cs['demand']:.1f} ≤ {cs['capacity']:.1f}", "ซม.", ok=_ok(cs)))
    c = ck.get("depth")
    if c:
        parts.append(row("ความลึกเหนือเหล็กล่าง (ACI 15.7)", "d ≥ " + ("30 ซม. บนเข็ม" if g["type"] == "piles" else "15 ซม. บนดิน"),
                         f"{c['capacity']:.1f}", "ซม.", ok=_ok(c)))
    body += [bar(f"{n}. ระยะฝังและรายละเอียดเหล็กเสริม"), rows(*parts)]
    n += 1
    parts = []
    c = ck.get("bearing")
    if c:
        d_ = c["detail"]
        parts.append(row("แรงแบกทานที่โคนเสา (ACI 10.17)", "Pu ≤ φ 0.85 f'c A1 √(A2/A1)", f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}",
                         "กก.", ok=_ok(c), note=f"φ = 0.70, √(A2/A1) = {d_['sqrt(A2/A1) <= 2']:.2f} ≤ 2; ใช้ค่าน้อยของเสาและฐาน"))
    c = ck.get("dowels")
    if c:
        parts.append(row("เหล็กเดือย (เหล็กยืนเสา) ≥ 0.005 Ag", "As ≥ As,min", f"{c['capacity']:.2f} ≥ {c['demand']:.2f}", "ตร.ซม.",
                         ok=_ok(c), note=esc(c["detail"].get("bars", ""))))
    elif g["rebar"].get("dowels"):
        parts.append(row("เหล็กเดือยน้อยสุด 0.005 Ag", "As,min", f(g["rebar"]["dowels"]["As_min"], 2), "ตร.ซม.",
                         note="ขนาดเหล็กเสาไม่ทราบ: ออกแบบเสา คสล. ก่อน"))
    c = ck.get("dowel_ld")
    if c:
        parts.append(row("ระยะฝังเหล็กเดือยรับแรงอัด (ACI 12.3)", "ldc ≤ t − covering − 2 ชั้นเหล็ก", f"{c['demand']:.1f} ≤ {c['capacity']:.1f}",
                         "ซม.", ok=_ok(c), note="ldc = 0.0754 fy db/√f'c ≥ 0.00427 fy db, 20 ซม. ไม่ใช้การลดตาม As,req/As,prov (ACI 12.3.3)"))
    if parts:
        body += [bar(f"{n}. โคนเสาและเหล็กเดือย"), rows(*parts)]
        n += 1
    parts = []
    c = ck.get("bearing_soil")
    if c:
        d_ = c["detail"]
        parts.append(row("แรงดันดินสูงสุด (น้ำหนักใช้งาน รวมน้ำหนักฐาน)", "q ≤ qa", f"{c['demand'] * KG / 1000:.2f} ≤ {c['capacity'] * KG / 1000:.2f}",
                         "ตัน/ตร.ม.", ok=_ok(c), note=f"{esc(c['combo'])} {esc(c['where'])}; qa เป็นข้อมูลที่ป้อน; "
                         f"ดินรับแรงไม่เต็มฐาน: {'ใช่ (ดินไม่รับแรงดึง)' if d_.get('partial contact', 'no') != 'no' else 'ไม่'}"))
    c = ck.get("overturning")
    if c:
        parts.append(row("การพลิกคว่ำ (น้ำหนักใช้งาน)", "FS = (B/2)/e ≥ FS ที่ต้องการ", f"{c['capacity']:.2f} ≥ {c['demand']:.2f}", "",
                         ok=_ok(c), note=f"{esc(c['combo'])} {esc(c['where'])}; FS ที่ต้องการเป็นค่าตามแนวปฏิบัติ (สมมติ) ไม่รวมดินถมบนฐาน"))
    if parts:
        body += [bar(f"{n}. ดินใต้ฐานราก"), rows(*parts)]
    ok = g["status"] == "ok"
    gv = g.get("governing") or {}
    body.append(f'<div class="res {"" if ok else "bad"}">{g["name"]}: เหล็กล่างแนว X {rx["n"]}-{rx["bar"]} @ {rx["s"] / 100:.2f} ม., '
                f'แนว Y {ry["n"]}-{ry["bar"]} @ {ry["s"] / 100:.2f} ม. {"ผ่าน" if ok else "ไม่ผ่าน" if g["status"] == "fail" else "ตรวจไม่ครบ"} '
                f'อัตราส่วนสูงสุด {g["util"]:.2f} ({esc(name_th(gv))})</div>')
    for fl in g["flags"]:
        body.append(f'<p class="small{" ng" if fl["level"] == "error" else ""}">{"⚠" if fl["level"] != "info" else "ℹ"} '
                    f'{esc((fl.get("where") + ": ") if fl.get("where") else "")}{esc(fl["text"])}</p>')
    return part_a, "".join(body)


def footing_detail(g: dict) -> str:
    rx, ry = g["rebar"]["x"], g["rebar"]["y"]
    figs = g.get("figures") or {}
    sched = [["F-X", f"{rx['n']}-{rx['bar']}", f"{rx['s'] / 100:.2f}", "ล่าง แนว X (ชั้นล่างสุด)", "งอฉาก 90° ทั้งสองปลาย" if rx.get("hook") else "ปลายตรง"],
             ["F-Y", f"{ry['n']}-{ry['bar']}", f"{ry['s'] / 100:.2f}", "ล่าง แนว Y (วางบนเหล็ก X)", "งอฉาก 90° ทั้งสองปลาย" if ry.get("hook") else "ปลายตรง"]]
    dw = g["rebar"].get("dowels")
    if dw and dw.get("bar"):
        sched.append(["D", f"{dw['n']}-{dw['bar']}", "-", "เหล็กยืนเสาลงถึงตะแกรงล่าง", "งอฉากวางบนตะแกรง 12db"])
    return (f'<div class="fig">{figs.get("plan", "")}</div><div class="fig">{figs.get("section", "")}</div>'
            + grid_table(["เครื่องหมาย", "จำนวน-ขนาด", "ระยะ (ม.)", "ตำแหน่ง", "ปลายเหล็ก"], sched, ["c", "c", "c", "l", "l"])
            + '<p class="small">ขอบเขต: รูปแสดงเฉพาะเหล็กเสริมที่ออกแบบในรายการคำนวณนี้ คอนกรีตหยาบรองพื้น ปลอกยึดเหล็กเดือย และระยะฝังหัวเข็ม '
              'เป็นรายละเอียดตามแนวปฏิบัติ (สมมติ) ให้ผู้ออกแบบตรวจและแก้ตามโครงการ</p>')


def add_footing_pages(S, fd: dict | None) -> None:
    """Add the footing schedule and the sheets of every footing type to Sheet S."""
    if not fd or not fd.get("groups"):
        return
    sched = []
    for g in fd["groups"]:
        rx, ry = g["rebar"].get("x"), g["rebar"].get("y")
        sched.append([esc(g["name"]), f"{g['B']:.2f} × {g['L']:.2f} × {g['t']:.2f}",
                      f"{rx['n']}-{rx['bar']} @ {rx['s'] / 100:.2f}" if rx else "-", f"{ry['n']}-{ry['bar']} @ {ry['s'] / 100:.2f}" if ry else "-",
                      str(len(g["members"])), f"{g['util']:.2f}" if g["util"] is not None else "-",
                      mark(g["status"] == "ok") if g["status"] != "not_covered" else "ตรวจไม่ครบ"])
    S.table_pages("ฐานราก", "ตารางฐานราก", "Footing Schedule",
                  f'<p class="lead">{esc(TYPE_TH[fd["type"]])}: {len(fd["footings"])} ฐาน จัดเป็น {len(fd["groups"])} แบบ '
                  'ขนาดฐานตามแบบจำลอง เหล็กเสริมออกแบบโดยโปรแกรม</p>',
                  ["แบบ", "B × L × t (ม.)", "เหล็กล่างแนว X", "เหล็กล่างแนว Y", "จำนวนฐาน", "อัตราส่วน", "ผล"], sched,
                  ["c", "c", "c", "c", "c", "r", "c"],
                  "".join(f'<p class="small">• {t}</p>' for t in thai_notes(fd)))
    for g in fd["groups"]:
        if not g["rebar"].get("x"):
            continue
        fd["_demands"] = g.get("demands") or {}
        a, b = footing_sheet(g, fd)
        en = f"RC footing {g['name']} ({esc(fd['code_name'])})"
        S.page(f"ฐานราก {g['name']}", f"รายการคำนวณออกแบบฐานราก {g['name']}", en, a)
        S.page(f"ฐานราก {g['name']} (ต่อ)", f"รายการคำนวณออกแบบฐานราก {g['name']} (ต่อ)", en, b, toc=False)
        S.page(f"ฐานราก {g['name']} (รูปขยาย)", f"รูปขยายเหล็กเสริมฐานราก {g['name']}", "Footing reinforcement detail",
               footing_detail(g), toc=False)
    fd.pop("_demands", None)


def thai_notes(fd: dict) -> list[str]:
    o = fd["options"]
    out = [
        "ออกแบบตาม วสท. 1008-38 วิธีกำลัง (อ้างอิง ACI 318-95) ด้วยแรงประลัยจากทุกสมการน้ำหนักบรรทุกของแบบจำลอง",
        "ขนาดฐานราก (B × L × t) เป็นข้อมูลจากแบบจำลอง ฐานอยู่กึ่งกลางใต้เสา โปรแกรมเลือกขนาดและระยะเหล็กเสริมล่าง "
        f"(เล็กสุดใน {esc(', '.join(o['bars']))} ระยะเรียงไม่น้อยกว่า {o['s_min'] * 100:.0f} ซม. ไม่เกิน min({o['s_max'] * 100:.0f} ซม., 3t, 45 ซม.))",
        "ฐานรากที่ขนาดและเสาเหมือนกันใช้แบบเดียวกัน (F1, F2, ...) ออกแบบด้วยแรงที่วิกฤตที่สุดในกลุ่ม",
        ("ปลายเหล็กงอฉาก 90° ทุกปลาย (ตามแนวปฏิบัติ) ตรวจระยะฝังด้วยความยาวของขอ" if o["hooks"] == "always"
         else "ปลายเหล็กตรงเมื่อระยะฝังพอ มิฉะนั้นงอฉาก 90°"),
    ]
    if fd["type"] == "piles":
        out += ["ฐานรากบนเข็ม: แรงในเข็มประลัยจากแรงที่โคนเสาและน้ำหนักฐาน (คูณตัวคูณน้ำหนักคงที่ของสมการ) ฐานแข็งเกร็ง "
                "หักน้ำหนักฐานที่หน้าตัดตรวจ นับแรงเข็มที่หน้าตัดผ่านตาม ACI 15.5.4 เข็มคิดเป็นสี่เหลี่ยมด้านเท่าขนาดเข็มในการหาเส้นรอบรูปวิกฤต",
                "กำลังรับน้ำหนักของเข็มตรวจในหน้าต่าง Connections (Safe load ที่ผู้ออกแบบป้อน)"]
    else:
        out += ["ฐานแผ่: แรงดันดินสุทธิประลัยจากแรงที่โคนเสา (น้ำหนักฐานหักล้างกับแรงดันดินของตัวเอง) กรณีดินรับแรงไม่เต็มฐาน "
                "คำนวณแรงดันดินแบบดินไม่รับแรงดึง แรงเฉือนสองทางรวมโมเมนต์ถ่ายด้วยแรงเฉือนเยื้องศูนย์ (ACI 11.12.6)",
                "แรงดันดินใช้งานรวมน้ำหนักฐาน ไม่รวมดินถมบนฐานและพื้น เทียบกับแรงแบกทานที่ยอมให้ที่ผู้ออกแบบป้อน"]
    out.append("ไม่ได้ออกแบบ: เหล็กบนกรณีแรงถอน ฐานรากร่วมและฐานยื่น ฐานบนเข็มแบบลึก (strut-and-tie) การทรุดตัว และการเลื่อนไถล")
    return out


def footing_summary_rows(fd: dict | None) -> list[list[str]]:
    out = []
    for g in (fd or {}).get("groups", []):
        if g["util"] is None:
            continue
        gv = g.get("governing") or {}
        out.append([f"ฐานราก {esc(g['name'])} ({esc(name_th(gv))})", f"{g['B']:.2f}×{g['L']:.2f}×{g['t']:.2f} ม.",
                    "", "", f"{g['util']:.2f}", mark(g["status"] == "ok")])
    return out
