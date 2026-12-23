"""Slab pages of the Thai calculation sheet (calcsheet.py): a slab schedule, then for every slab type of slab_design.py
two design sheets (moments: FEM with the coefficient method alongside; reinforcement and checks) and a detail sheet."""
from __future__ import annotations

from .calcsheet import KG, bar, esc, f, grid_table, mark, ratio, row, rows

KIND_TH = {"two-way": "พื้นสองทาง (Two-way slab)", "one-way": "พื้นทางเดียว (One-way slab)", "cantilever": "พื้นยื่น (Cantilever slab)"}
TAG_TH = {"S": "ด้านสั้น", "L": "ด้านยาว"}
FACE_TH = {"bot": "เหล็กล่าง", "top": "เหล็กบน"}
CASE_TH = {1: "แผ่นพื้นภายใน (ต่อเนื่องทุกด้าน)", 2: "ไม่ต่อเนื่อง 1 ด้าน", 3: "ไม่ต่อเนื่อง 2 ด้าน", 4: "ไม่ต่อเนื่อง 3 ด้าน",
           5: "ไม่ต่อเนื่องทั้ง 4 ด้าน"}


def name_th(c: dict) -> str:
    cid = c.get("id", "")
    base, _, k = cid.partition("_")
    if base == "thickness":
        return "ความหนาน้อยสุด"
    if base == "shear":
        return f"แรงเฉือน{TAG_TH.get(k, '')}"
    if base == "as":                       # as_min_S
        return f"เหล็กเสริมน้อยสุด{TAG_TH.get(cid[-1], '')}"
    if base == "rho":
        k = cid.split("_")[-1]
    tag, face = k[:1], k[1:]
    what = {"flexure": "การดัด", "spacing": "ระยะเรียงเหล็ก", "rho": "อัตราส่วนเหล็กสูงสุด"}.get(base)
    if what and tag in TAG_TH and face in FACE_TH:
        return f"{what} {FACE_TH[face]}{TAG_TH[tag]}"
    return c.get("name", cid)


def _kg(v):
    return f"{abs(v) * KG:,.0f}"


def _ok(c):
    return c["ratio"] <= 1 + 1e-9


def _bars(rb):
    sm = f"{rb['s'] / 100:.3f}"
    return f"{rb['bar']} @ {sm[:-1] if sm.endswith('0') else sm} ม."


def _edges_text(g):
    sa = g["short_axis"]
    out = []
    for ax, tag in ((sa, "S"), (1 - sa, "L")):
        ends = []
        for e in g["edges"]:
            if e["axis"] == ax:
                ends.append("อิสระ" if not e["supported"] else ("ต่อเนื่อง" if e["continuous"] else "ไม่ต่อเนื่อง"))
        out.append(f"ปลาย{TAG_TH[tag]}: {' / '.join(ends)}")
    return "; ".join(out)


def slab_sheet(g: dict, sd: dict) -> tuple[str, str]:
    ck = {c["id"]: c for c in g["checks"]}
    fc, fy, tc = g["fc"], g["fy"], g["t"] * 100
    w = g["w"]
    body = [bar("1. ข้อมูลพื้นและวัสดุ"),
            rows(row("ชนิดพื้น", "", KIND_TH[g["kind"]], "", "in", note=f"m = S/L = {g['S'] / g['L']:.2f}" if g["kind"] != "cantilever" else ""),
                 row("แผ่นพื้นในกลุ่มนี้", "", f"{len(g['members'])} แผ่น", "", "fem", note=esc(", ".join(g["labels"]))),
                 row("ขนาดแผ่นพื้น (ศูนย์กลางคาน)", "S × L", f"{g['S']:.2f} × {g['L']:.2f}", "ม.", "in", note=esc(_edges_text(g))),
                 row("ความหนาพื้น (ข้อมูลจากแบบจำลอง)", "t", f(tc, 1), "ซม.", "in"),
                 row("กำลังอัดคอนกรีต", "f'c", f(fc, 0), "กก./ตร.ซม.", "in"),
                 row(f"กำลังครากเหล็กเสริม {esc(g['grade'])}", "fy", f(fy, 0), "กก./ตร.ซม.", "in"),
                 row("ระยะหุ้มคอนกรีต", "covering", f(g["cover"], 1), "ซม.", "in"))]
    body += [bar("2. น้ำหนักบรรทุกประลัย"),
             rows(row("น้ำหนักแผ่สม่ำเสมอประลัย (น้ำหนักพื้น + น้ำหนักบรรทุกบนพื้น)", "wu", _kg(w["value"]), "กก./ตร.ม.", "fem",
                      note=f"สมการ {esc(w['combo'])}"))]
    c = ck.get("thickness")
    if c:
        body += [bar("3. ความหนาน้อยสุด (ไม่ได้คำนวณการแอ่นตัว)"),
                 rows(row("ความหนาน้อยสุด", "เส้นรอบรูป/180 ≥ 9 ซม." if g["kind"] == "two-way" else "ACI ตาราง 9.5(a) × (0.4 + fy/7030)",
                          f"{c['demand']:.1f} ≤ {c['capacity']:.1f}", "ซม.", ok=_ok(c),
                          note=("วิธีสัมประสิทธิ์โมเมนต์ (ACI 318-63 วิธีที่ 2) ตามแนวปฏิบัติ" if g["kind"] == "two-way" else "")))]
    # ---- moments
    head = ["ทิศทาง / ตำแหน่ง", "สัมประสิทธิ์ C", "M = C wu S² (กก.-ม./ม.)", "FEM แถบกลาง (กก.-ม./ม.)", "ใช้ออกแบบ"]
    trs = []
    def used(fem, co):
        if g["source"] == "max":
            return "FEM" if fem is not None and fem >= co else "สัมประสิทธิ์"
        return "FEM" if g["source"] == "fem" else "สัมประสิทธิ์"
    dm = g["demands"]
    for cmp in g["comparison"]:
        if cmp["dir"] == "cantilever":
            trs.append(["พื้นยื่น โมเมนต์ลบที่ขอบรองรับ", "w L²/2", _kg(cmp["neg_coef"]),
                        "–" if cmp["neg_fem"] is None else _kg(cmp["neg_fem"]), used(cmp["neg_fem"], cmp["neg_coef"])])
            continue
        tag = "S" if cmp["dir"] == "short" else "L"
        trs.append([f"{TAG_TH[tag]} บวก (กลางช่วง)", f"{cmp['pos_C']:.3f}", _kg(cmp["pos_coef"]),
                    _kg(cmp["pos_fem"]) if cmp["pos_fem"] is not None else "–", used(cmp["pos_fem"], cmp["pos_coef"])])
        first = True
        for k, lab in (("neg_cont", "ลบ ขอบต่อเนื่อง"), ("neg_disc", "ลบ ขอบไม่ต่อเนื่อง")):
            if cmp[k]:
                fem = ("–" if cmp["neg_fem"] is None else _kg(cmp["neg_fem"])) if first else "″"
                trs.append([f"{TAG_TH[tag]} {lab}", f"{cmp[k]['C']:.3f}", _kg(cmp[k]["M"]), fem, used(cmp["neg_fem"], cmp[k]["M"])])
                first = False
    cf = g.get("coef") or {}
    intro = ""
    if cf.get("case"):
        intro = (f'<p class="small">วิธีสัมประสิทธิ์ (วสท. / ACI 318-63 วิธีที่ 2) กรณีที่ {cf["case"]} {CASE_TH[cf["case"]]}, '
                 f'm = {cf["m"]:.2f}, S = {cf["S"]:.2f} ม., wu = {_kg(cf["w"])} กก./ตร.ม. (สอดแทรกเชิงเส้นระหว่างคอลัมน์ m)</p>')
    if g["source"] in ("fem", "max"):
        fem_txt = ("FEM แถบกลาง = โมเมนต์จากแบบจำลองแผ่นเปลือก (shell) แปลงเป็นโมเมนต์สำหรับเหล็กเสริมด้วยวิธี Wood-Armer "
                   f"(ล่าง Mx + |Mxy|, บน Mx − |Mxy|) เฉลี่ยในแถบกลางกว้าง {sd['options']['strip'] * 100:.0f}% ของความกว้างแผ่น "
                   "ค่าบวกสูงสุดในช่วง ค่าลบที่ผิวคาน ค่าวิกฤตจากทุกสมการน้ำหนักบรรทุก (ค่าลบแสดงค่าสูงสุดของทั้งสองขอบ) "
                   "FEM ใช้น้ำหนักจรเต็มทุกช่องพร้อมกัน ไม่ได้วิเคราะห์การจัดน้ำหนักจรแบบสลับช่อง ซึ่งวิธีสัมประสิทธิ์รวมไว้แล้ว"
                   + (" ใช้ค่ามากของ FEM และสัมประสิทธิ์ในการออกแบบ (ตัวเลือก)" if g["source"] == "max" else ""))
    else:
        fem_txt = "ไม่มีผล FEM ของพื้น (แบบจำลองพื้นแบบกระจายน้ำหนัก): ใช้โมเมนต์จากวิธีสัมประสิทธิ์ในการออกแบบ (สมมติ)"
    body += [bar("4. โมเมนต์ดัดออกแบบ: FEM เทียบวิธีสัมประสิทธิ์"),
             (grid_table(head, trs, ["l", "c", "r", "r", "c"]) if trs else
              '<p class="small">ไม่มีการตรวจด้วยวิธีสัมประสิทธิ์สำหรับการรองรับแบบนี้ (ตารางใช้กับพื้นที่รองรับครบ 4 ด้าน)</p>'),
             intro, f'<p class="small">{fem_txt}</p>']
    dtab = [[f"{TAG_TH[k[-1]]} {'บวก' if k.startswith('pos') else 'ลบ'}", _kg(v["value"]), esc(v["combo"]), esc(v["where"])]
            for k, v in sorted(dm.items(), key=lambda kv: (kv[0][-1] != "S", kv[0][:3] != "pos")) if k[:3] in ("pos", "neg")]
    if dtab:
        body.append(grid_table(["โมเมนต์ออกแบบ", "Mu (กก.-ม./ม.)", "สมการ", "แผ่นที่วิกฤต"], dtab, ["l", "r", "c", "c"]))
    part_a, body = "".join(body), []
    # ---- reinforcement
    rt = {"SR24": 0.0025, "SD30": 0.0020}.get(g["grade"], 0.0018)
    mt = g.get("outer", "S")                 # main span: bars in the outer layer
    r0 = g["rebar"][f"{mt}_bot"]
    c0 = ck.get(f"flexure_{mt}bot")
    parts = [row("เหล็กเสริมน้อยสุด (กันร้าว, ACI 7.12)", "As,min = ρt b t", f(r0["As_min"], 2), "ตร.ซม./ม.",
                 note=f"ρt = {rt}, b = 100 ซม., t = {tc:.0f} ซม.")]
    if c0:                                   # worked example: main span, bottom
        Rn = r0["Mu"] * KG * 100 / (0.9 * 100 * r0["d"] ** 2)
        parts += [row(f"ตัวอย่าง เหล็กล่าง{TAG_TH[mt]}: โมเมนต์ออกแบบ", "Mu", _kg(r0["Mu"]), "กก.-ม./ม.", "fem",
                      note=f"{esc(r0['combo'])} {esc(r0['where'])}"),
                  row(f"ความลึกประสิทธิผล (เหล็ก{TAG_TH[mt]}อยู่ชั้นนอก)", "d = t − covering − db/2", f(r0["d"], 2), "ซม."),
                  row("", "Rn = Mu/(φ b d²)", f(Rn, 2), "กก./ตร.ซม."),
                  row("เหล็กเสริมที่ต้องการ", "As,req = ρ b d", f(r0["As_req"] or 0, 2), "ตร.ซม./ม.",
                      note="ρ = 0.85f'c/fy [1 − √(1 − 2Rn/0.85f'c)]"),
                  row("เลือกเหล็ก (ขนาดเล็กสุดที่ระยะเรียงไม่น้อยกว่าค่าต่ำสุด)", "", _bars(r0), "", "calc",
                      note=f"As = {r0['As']:.2f} ≥ max(As,req, As,min) ตร.ซม./ม."),
                  row("กำลังดัด", "φMn = 0.9 As fy (d − a/2)", f"{_kg(c0['demand'])} ≤ {_kg(c0['capacity'])}", "กก.-ม./ม.",
                      ok=_ok(c0), note=f"a = As fy/(0.85 f'c b) = {c0['detail']['a (cm)']:.2f} ซม.")]
    body += [bar("5. เหล็กเสริม (ต่อความกว้าง 1 ม.) φ = 0.90"), rows(*parts)]
    trs = []
    for key in ("S_bot", "S_top", "L_bot", "L_top"):
        rb = g["rebar"][key]
        tag, face = key.split("_")
        cfx = ck.get(f"flexure_{tag}{face}")
        cs = ck.get(f"spacing_{tag}{face}")
        trs.append([f"{'ล่าง' if face == 'bot' else 'บน'} {TAG_TH[tag]}", _kg(rb["Mu"]) if rb["Mu"] > 0 else "–", f(rb["d"], 1),
                    f(rb["As_req"], 2) if rb["Mu"] > 0 and rb["As_req"] is not None else "–", f(rb["As_min"], 2) if rb["As_min"] else "–",
                    _bars(rb)[:-3], f(rb["As"], 2), _kg(cfx["capacity"]) if cfx else "–",
                    f"{cs['demand']:.1f} ≤ {cs['capacity']:.1f}" if cs else "–",
                    f"{cfx['ratio']:.2f}" if cfx else "–",
                    mark(all(_ok(c) for c in (cfx, cs) if c))])
    body.append(grid_table(["ตำแหน่ง", "Mu (กก.-ม./ม.)", "d (ซม.)", "As,req", "As,min", "เหล็กที่ใช้ (ม.)", "As", "φMn (กก.-ม./ม.)",
                            "s ≤ s,max (ซม.)", "Mu/φMn", "ผล"], trs, ["l", "r", "r", "r", "r", "c", "r", "r", "c", "r", "c"]))
    body.append('<p class="small">As ตร.ซม./ม. ; s,max = min(2t พื้นสองทาง ACI 13.4.2 / 3t ทางเดียว / 5t เหล็กกันร้าว, 45 ซม., ค่าที่ตั้ง) ; '
                'เหล็กบนที่ไม่มีโมเมนต์ลบจากการวิเคราะห์ใช้ ½ As,min ตามแนวปฏิบัติ (สมมติ)</p>')
    parts = []
    for tag in ("S", "L"):
        c = ck.get(f"shear_{tag}")
        if c:
            parts.append(row(f"แรงเฉือน{TAG_TH[tag]} ที่ผิวคาน (ปลอดภัย ไม่ลดที่ระยะ d)", "Vu ≤ φ 0.53√f'c b d",
                             f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", "กก./ม.", ok=_ok(c),
                             note=f"d = {c['detail']['d (cm)']:.1f} ซม. {esc(c['combo'])} {esc(c['where'])}"))
    if parts:
        body += [bar("6. แรงเฉือนทางเดียว (ACI 11.3.1.1) φ = 0.85"), rows(*parts)]
    ok = g["status"] == "ok"
    gv = g.get("governing") or {}
    rb = g["rebar"]
    body.append(f'<div class="res {"" if ok else "bad"}">{g["name"]}: ล่าง{TAG_TH["S"]} {_bars(rb["S_bot"])}, ล่าง{TAG_TH["L"]} '
                f'{_bars(rb["L_bot"])}, บน{TAG_TH["S"]} {_bars(rb["S_top"])}, บน{TAG_TH["L"]} {_bars(rb["L_top"])} '
                f'{"ผ่าน" if ok else "ไม่ผ่าน"} อัตราส่วนสูงสุด {ratio(g["util"])} ({esc(name_th(gv))})</div>')
    for fl in g["flags"]:
        body.append(f'<p class="small">{"⚠" if fl["level"] != "info" else "ℹ"} '
                    f'{esc((fl.get("where") + ": ") if fl.get("where") else "")}{esc(fl.get("text_th") or fl["text"])}</p>')
    return part_a, "".join(body)


def slab_detail(g: dict) -> str:
    rb = g["rebar"]
    figs = g.get("figures") or {}
    ext = f"{g['top_ext']:.2f} × ช่วงว่าง จากผิวคาน"
    sched = [["B-S", _bars(rb["S_bot"]), "ล่าง ด้านสั้น (ชั้นล่างสุด)", "ยาวตลอดช่วง ปลายเข้าคาน"],
             ["B-L", _bars(rb["L_bot"]), "ล่าง ด้านยาว (วางบนเหล็ก B-S)", "ยาวตลอดช่วง ปลายเข้าคาน"],
             ["T-S", _bars(rb["S_top"]), "บน ขอบรองรับ ตั้งฉากกับคานด้านยาว", ext],
             ["T-L", _bars(rb["L_top"]), "บน ขอบรองรับ ตั้งฉากกับคานด้านสั้น", ext]]
    return (f'<div class="fig">{figs.get("plan", "")}</div><div class="fig">{figs.get("section", "")}</div>'
            + grid_table(["เครื่องหมาย", "ขนาด @ ระยะ", "ตำแหน่ง", "ความยาว / ปลายเหล็ก"], sched, ["c", "c", "l", "l"])
            + '<p class="small">ขอบเขต: รูปแสดงเหล็กที่ออกแบบในรายการคำนวณนี้ แสดงเหล็กแต่ละชุด 1 เส้น ให้เรียงตามระยะที่กำหนด '
              'ระยะยื่นเหล็กบนและการงอขอที่ขอบไม่ต่อเนื่องเป็นรายละเอียดตามแนวปฏิบัติ (ACI รูป 13.4.8, สมมติ) '
              'เหล็กรับมุม ช่องเปิด และรอยต่อการเท ไม่ได้ออกแบบ</p>')


def thai_notes(sd: dict) -> list[str]:
    o = sd["options"]
    out = ["ออกแบบตาม วสท. 1008-38 วิธีกำลัง (อ้างอิง ACI 318-95) ด้วยแรงประลัยจากทุกสมการน้ำหนักบรรทุกของแบบจำลอง"]
    if sd["fem"]:
        out.append("โมเมนต์ออกแบบจากแบบจำลองแผ่นเปลือก (FEM) เฉลี่ยในแถบกลาง แสดงโมเมนต์จากวิธีสัมประสิทธิ์ (วสท. / ACI 318-63 วิธีที่ 2) "
                   "เทียบเป็นการตรวจสอบด้วยมือ ใช้เหล็กเท่ากันตลอดความกว้างแผ่น (ไม่ลด 2/3 ในแถบริม)")
    else:
        out.append("ไม่มีผล FEM ของพื้น: ใช้โมเมนต์จากวิธีสัมประสิทธิ์ (สมมติ)")
    out += [f"เหล็ก {esc(o['grade'])} เลือกขนาดเล็กสุดใน {esc(', '.join(o['bars']))} ระยะเรียง {o['s_min'] * 100:.0f} ซม. ถึง "
            f"min({o['s_max'] * 100:.0f} ซม., 2t สองทาง / 3t ทางเดียว, 45 ซม.) ระยะหุ้ม {o['cover'] * 1000:.0f} มม.",
            f"เหล็กบนยื่นจากผิวคาน {o['top_ext']:.2f} × ช่วงว่าง (ACI รูป 13.4.8 แนวปฏิบัติ สมมติ)",
            "แผ่นพื้นขนาด ความหนา ชนิด และความต่อเนื่องเหมือนกันใช้แบบเดียวกัน (SL1, SL2, ...) ออกแบบด้วยค่าวิกฤตในกลุ่ม",
            "ไม่ได้ตรวจ: การแอ่นตัวโดยการคำนวณ (ใช้เกณฑ์ความหนาน้อยสุด) ความกว้างรอยร้าว ช่องเปิด แรงเฉือนทะลุรอบเสาที่ไม่มีคาน "
            "พื้นลาดเอียง (บันได)"]
    return out


def add_slab_pages(S, sd: dict | None) -> None:
    if not sd or not sd.get("groups"):
        return
    sched = []
    for g in sd["groups"]:
        rb = g["rebar"]
        sched.append([esc(g["name"]), f"{g['S']:.2f} × {g['L']:.2f}", f"{g['t'] * 100:.0f}", esc(g["kind"]),
                      _bars(rb["S_bot"]), _bars(rb["L_bot"]), _bars(rb["S_top"]), _bars(rb["L_top"]),
                      str(len(g["members"])), ratio(g["util"]), mark(g["status"] == "ok")])
    nc = "".join(f'<p class="small ng">⚠ {esc(n["label"])}: {esc(n["reason"])}</p>' for n in sd.get("not_covered", []))
    S.table_pages("พื้น", "ตารางพื้น", "Slab Schedule",
                  f'<p class="lead">พื้น คสล. {sd["summary"]["n_panels"]} แผ่น จัดเป็น {len(sd["groups"])} แบบ '
                  'ความหนาตามแบบจำลอง เหล็กเสริมออกแบบโดยโปรแกรม</p>' + nc,
                  ["แบบ", "S × L (ม.)", "t (ซม.)", "ชนิด", "ล่าง ด้านสั้น", "ล่าง ด้านยาว", "บน ด้านสั้น", "บน ด้านยาว", "จำนวน", "อัตราส่วน", "ผล"],
                  sched, ["c", "c", "c", "c", "c", "c", "c", "c", "c", "r", "c"],
                  "".join(f'<p class="small">• {t}</p>' for t in thai_notes(sd)))
    for g in sd["groups"]:
        a, b = slab_sheet(g, sd)
        en = f"RC slab {g['name']} ({esc(sd['code_name'])})"
        S.page(f"พื้น {g['name']}", f"รายการคำนวณออกแบบพื้น {g['name']}", en, a)
        S.page(f"พื้น {g['name']} (ต่อ)", f"รายการคำนวณออกแบบพื้น {g['name']} (ต่อ)", en, b, toc=False)
        S.page(f"พื้น {g['name']} (รูปขยาย)", f"รูปขยายเหล็กเสริมพื้น {g['name']}", "Slab reinforcement detail", slab_detail(g), toc=False)


def slab_summary_rows(sd: dict | None) -> list[list[str]]:
    out = []
    for g in (sd or {}).get("groups", []):
        gv = g.get("governing") or {}
        out.append([f"พื้น {esc(g['name'])} ({esc(name_th(gv))})", f"t = {g['t'] * 100:.0f} ซม.", "", "", ratio(g["util"]),
                    mark(g["status"] == "ok")])
    return out
