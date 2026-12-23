"""Stair pages of the Thai calculation sheet (calcsheet.py): for every stair type of stair_design.py a design sheet
(geometry, loads, simply supported hand calculation beside the FEM), a reinforcement sheet and a detail sheet."""
from __future__ import annotations

import math

from .calcsheet import KG, bar, esc, f, grid_table, mark, ratio, row, rows

NAME_TH = {"flexure_bot": "การดัด เหล็กล่าง (เหล็กหลัก)", "flexure_top0": "การดัด เหล็กบนที่คานพื้น",
           "flexure_top1": "การดัด เหล็กบนที่คานชานพัก", "spacing_bot": "ระยะเรียงเหล็กล่าง", "spacing_top0": "ระยะเรียงเหล็กบนที่คานพื้น",
           "spacing_top1": "ระยะเรียงเหล็กบนที่คานชานพัก", "spacing_dist": "ระยะเรียงเหล็กกระจาย", "as_min": "เหล็กเสริมน้อยสุด (เหล็กหลัก)",
           "as_min_dist": "เหล็กเสริมน้อยสุด (เหล็กกระจาย)", "shear": "แรงเฉือนที่ผิวคาน", "thickness": "ความหนาท้องบันไดน้อยสุด",
           "rho_max_bot": "อัตราส่วนเหล็กสูงสุด เหล็กล่าง", "rho_max_top0": "อัตราส่วนเหล็กสูงสุด เหล็กบน (คานพื้น)",
           "rho_max_top1": "อัตราส่วนเหล็กสูงสุด เหล็กบน (คานชานพัก)"}


def name_th(c: dict) -> str:
    return NAME_TH.get(c.get("id", ""), c.get("name", ""))


def _kg(v):
    return "–" if v is None else f"{abs(v) * KG:,.0f}"


def _ok(c):
    return c["ratio"] <= 1 + 1e-9


def _bars(rb):
    sm = f"{rb['s'] / 100:.3f}"
    return f"{rb['bar']} @ {sm[:-1] if sm.endswith('0') else sm} ม."


def stair_sheet(g: dict, sd: dict) -> tuple[str, str]:
    G, c, rb = g["geometry"], g["comparison"], g["rebar"]
    ck = {k["id"]: k for k in g["checks"]}
    tc = g["t"] * 100
    th = math.radians(G["angle"])
    body = [bar("1. ข้อมูลบันไดและวัสดุ"),
            rows(row("ชนิด", "", "บันไดพาดทางยาว (ช่วงบันได + ชานพัก)", "", "in",
                     note="แต่ละช่วงบันไดกับครึ่งชานพัก พาดจากคานพื้นถึงคานชานพัก"),
                 row("ช่วงบันไดในกลุ่มนี้", "", f"{len(g['members'])} ช่วง", "", "fem", note=esc(", ".join(g["labels"]))),
                 row("ระยะราบช่วงบันได / ชานพัก", "Lf / Ld", f"{G['Lf']:.2f} / {G['Ld']:.2f}", "ม.", "in"),
                 row("ช่วงพาดราบ (ศูนย์กลางคาน)", "L = Lf + Ld", f(G["Lr"], 2), "ม."),
                 row("ความกว้างบันได / ความสูงช่วง", "b / H", f"{G['width']:.2f} / {G['rise']:.2f}", "ม.", "in"),
                 *([row("ลูกตั้ง / ลูกนอน", "R / T", f"{G['riser'] * 1000:.0f} / {G['going'] * 1000:.0f}", "มม.", "in",
                        note=f"{G['n_risers']} ขั้นต่อช่วง")] if G.get("riser") and G.get("going") else []),
                 row("มุมเอียง", "θ = atan(H/Lf)", f(G["angle"], 1), "องศา", note=f"cos θ = {math.cos(th):.3f}"),
                 row("ความหนาท้องบันได (ข้อมูลจากแบบจำลอง)", "t", f(tc, 1), "ซม.", "in"),
                 row("คานรองรับ: คานพื้น / คานชานพัก (กว้าง)", "", f"{G['sup_beam'][0] * 100:.0f} / {G['land_beam'][0] * 100:.0f}", "ซม.", "in"),
                 row("กำลังอัดคอนกรีต / กำลังครากเหล็ก", "f'c / fy", f"{g['fc']:.0f} / {g['fy']:.0f}", "กก./ตร.ซม.", "in",
                     note=esc(g["grade"])),
                 row("ระยะหุ้มคอนกรีต", "covering", f(g["cover"], 1), "ซม.", "in"))]
    body += [bar("2. น้ำหนักบรรทุกประลัยต่อพื้นที่ราบ (ต่อความกว้าง 1 ม.)"),
             rows(row("ช่วงบันได: น้ำหนักท้องบันได t/cos θ + ขั้นบันได + วัสดุปิดผิว + น้ำหนักจร", "wf", _kg(c.get("wf")), "กก./ตร.ม.", "fem",
                      note=f"สมการ {esc(c['combo'])}; น้ำหนักบนพื้นเอียงคิดต่อพื้นที่จริง หารด้วย cos θ เป็นต่อพื้นที่ราบ"),
                  row("ชานพัก: น้ำหนักพื้น + วัสดุปิดผิว + น้ำหนักจร", "wl", _kg(c.get("wl")), "กก./ตร.ม.", "fem"))]
    body += [bar("3. การคำนวณด้วยมือ: แผ่นพาดช่วงเดียวบนช่วงราบ L"),
             rows(row("แรงปฏิกิริยาที่คานพื้น", "R0", _kg(c.get("R0")), "กก./ม.", note="R0 = [wf Lf (L − Lf/2) + wl Ld Ld/2] / L"),
                  row("แรงปฏิกิริยาที่คานชานพัก", "R1", _kg(c.get("R1")), "กก./ม.", note="R1 = wf Lf + wl Ld − R0"),
                  row("ตำแหน่งแรงเฉือนเป็นศูนย์ (จากคานพื้น)", "x", f(c.get("x"), 2), "ม.",
                      note="x = R0/wf (อยู่ในช่วงบันได) หรือ Lf + (R0 − wf Lf)/wl"),
                  row("โมเมนต์บวกสูงสุด", "M", _kg(c["M_hand"]), "กก.-ม./ม.", note="M = R0 x − ∫ w ds ถึง x (ปลายทั้งสองเป็นจุดหมุน)"))]
    trs = [["โมเมนต์บวก", _kg(c["M_hand"]), _kg(c["M_fem"]), _kg(rb["bot"]["Mu"])],
           ["โมเมนต์ลบที่คานพื้น", "0 (จุดหมุน)", _kg(c["neg0_fem"]), _kg(rb["top0"]["Mu"]) if rb["top0"]["Mu"] > 0 else "½ As,min"],
           ["โมเมนต์ลบที่คานชานพัก", "0 (จุดหมุน)", _kg(c["neg1_fem"]), _kg(rb["top1"]["Mu"]) if rb["top1"]["Mu"] > 0 else "½ As,min"],
           ["แรงเฉือนที่ผิวคาน (กก./ม.)", _kg(c["V_hand"]), _kg(c["V_fem"]), _kg(max(c["V_hand"], c["V_fem"] or 0)) if g["source"] != "fem" else _kg(c["V_fem"])]]
    if c.get("N_fem") is not None:
        trs.append(["แรงอัดตามแนวบันได FEM (กก./ม.)", "–", _kg(c["N_fem"]), "ไม่ใช้"])
    src = {"max": "ค่ามากของ FEM และการคำนวณมือ (ค่าเริ่มต้นสำหรับบันได)", "fem": "FEM (ตัวเลือก)", "hand": "การคำนวณมือ (ไม่มีผล FEM, สมมติ)"}
    body += [bar("4. โมเมนต์ออกแบบ: การคำนวณมือเทียบ FEM"),
             grid_table(["รายการ (กก.-ม./ม.)", "แผ่นพาดช่วงเดียว (มือ)", "FEM (Wood-Armer เฉลี่ยตามความกว้าง)", "ใช้ออกแบบ"], trs, ["l", "r", "r", "r"]),
             f'<p class="small">ใช้ออกแบบ: {src[g["source"]]} FEM แสดงค่าวิกฤตจากทุกสมการ ในแบบจำลองท้องบันไดรับแรงส่วนหนึ่งเป็นแรงอัดแบบค้ำเอียง '
             'ระหว่างคานพื้นกับชานพัก ซึ่งต้องอาศัยคานชานพักและเสาช่วงกลางความสูงรับแรงผลักทางราบ</p>']
    part_a, body = "".join(body), []
    # ---- bars
    rt = {"SR24": 0.0025, "SD30": 0.0020}.get(g["grade"], 0.0018)
    b0 = rb["bot"]
    cf = ck.get("flexure_bot")
    parts = [row("เหล็กเสริมน้อยสุด (กันร้าว, ACI 7.12)", "As,min = ρt b t", f(b0["As_min"], 2), "ตร.ซม./ม.", note=f"ρt = {rt}")]
    if cf:
        Rn = b0["Mu"] * KG * 100 / (0.9 * 100 * b0["d"] ** 2)
        parts += [row("เหล็กล่าง: โมเมนต์ออกแบบ", "Mu", _kg(b0["Mu"]), "กก.-ม./ม.", "fem", note=f"{esc(b0['combo'])} {esc(b0['where'])}"),
                  row("ความลึกประสิทธิผล (ตั้งฉากกับท้องบันได)", "d = t − covering − db/2", f(b0["d"], 2), "ซม."),
                  row("", "Rn = Mu/(φ b d²)", f(Rn, 2), "กก./ตร.ซม."),
                  row("เหล็กเสริมที่ต้องการ", "As,req", f(b0["As_req"] or 0, 2), "ตร.ซม./ม.",
                      note="ρ = 0.85f'c/fy [1 − √(1 − 2Rn/0.85f'c)]"),
                  row("เลือกเหล็กล่าง (เหล็กหลักตามแนวบันได)", "", _bars(b0), "", "calc", note=f"As = {b0['As']:.2f} ตร.ซม./ม."),
                  row("กำลังดัด", "φMn = 0.9 As fy (d − a/2)", f"{_kg(cf['demand'])} ≤ {_kg(cf['capacity'])}", "กก.-ม./ม.", ok=_ok(cf),
                      note=f"a = {cf['detail']['a (cm)']:.2f} ซม.")]
    body += [bar("5. เหล็กเสริม (ต่อความกว้าง 1 ม.) φ = 0.90"), rows(*parts)]
    trs = []
    for key, lab in (("bot", "ล่าง (หลัก)"), ("top0", "บน ที่คานพื้น"), ("top1", "บน ที่คานชานพัก")):
        r_ = rb[key]
        cfx, cs = ck.get(f"flexure_{key}"), ck.get(f"spacing_{key}")
        trs.append([lab, _kg(r_["Mu"]) if r_["Mu"] > 0 else "–", f(r_["d"], 1),
                    f(r_["As_req"], 2) if r_["Mu"] > 0 and r_["As_req"] is not None else "–", _bars(r_)[:-3], f(r_["As"], 2),
                    _kg(cfx["capacity"]) if cfx else "–", f"{cs['demand']:.1f} ≤ {cs['capacity']:.1f}" if cs else "–",
                    f"{cfx['ratio']:.2f}" if cfx else "–", mark(all(_ok(k) for k in (cfx, cs) if k))])
    ds = rb["dist"]
    cs = ck.get("spacing_dist")
    trs.append(["เหล็กกระจาย (ตามขวาง)", "–", "–", f(ds["As_min"], 2), _bars(ds)[:-3], f(ds["As"], 2), "–",
                f"{cs['demand']:.1f} ≤ {cs['capacity']:.1f}" if cs else "–", "–", mark(ds["As"] >= ds["As_min"] - 1e-9)])
    body.append(grid_table(["ตำแหน่ง", "Mu (กก.-ม./ม.)", "d (ซม.)", "As,req", "เหล็กที่ใช้ (ม.)", "As", "φMn (กก.-ม./ม.)",
                            "s ≤ s,max (ซม.)", "Mu/φMn", "ผล"], trs, ["l", "r", "r", "r", "c", "r", "r", "c", "r", "c"]))
    parts = []
    c_ = ck.get("shear")
    if c_:
        parts.append(row("แรงเฉือนที่ผิวคาน (ปลอดภัย ไม่ลดที่ระยะ d)", "Vu ≤ φ 0.53√f'c b d", f"{_kg(c_['demand'])} ≤ {_kg(c_['capacity'])}",
                         "กก./ม.", ok=_ok(c_), note=f"{esc(c_['combo'])} {esc(c_['where'])}"))
    c_ = ck.get("thickness")
    if c_:
        parts.append(row("ความหนาท้องบันไดน้อยสุด (ไม่ได้คำนวณการแอ่นตัว)", "ln/20 × (0.4 + fy/7030)", f"{c_['demand']:.1f} ≤ {c_['capacity']:.1f}",
                         "ซม.", ok=_ok(c_), note=f"ACI ตาราง 9.5(a) แผ่นทางเดียวช่วงเดียว ln = {c_['detail']['ln (m)']:.2f} ม. (ช่วงว่างราบ)"))
    body += [bar("6. แรงเฉือนและความหนา"), rows(*parts)]
    ok = g["status"] == "ok"
    gv = g["checks"][0]
    body.append(f'<div class="res {"" if ok else "bad"}">{g["name"]}: เหล็กล่าง {_bars(rb["bot"])}, เหล็กบน {_bars(rb["top0"])} / '
                f'{_bars(rb["top1"])}, เหล็กกระจาย {_bars(rb["dist"])} {"ผ่าน" if ok else "ไม่ผ่าน"} อัตราส่วนสูงสุด {ratio(g["util"])} '
                f'({esc(name_th(gv))})</div>')
    for fl in g["flags"]:
        body.append(f'<p class="small">{"⚠" if fl["level"] != "info" else "ℹ"} {esc(fl.get("text_th") or fl["text"])}</p>')
    return part_a, "".join(body)


def stair_detail(g: dict) -> str:
    rb = g["rebar"]
    G = g["geometry"]
    ln = G["Lr"] - G["sup_beam"][0] / 2 - G["land_beam"][0] / 2
    ext = g["top_ext"] * ln
    figs = g.get("figures") or {}
    sched = [["ST-B", _bars(rb["bot"]), "ล่าง ตามแนวบันได (ชั้นนอก)", "ปลายเข้าคานทั้งสองข้าง ไขว้กันที่หักมุมชานพัก ≥ ld"],
             ["ST-T1", _bars(rb["top0"]), "บน ที่คานพื้น", f"ต่อเข้าพื้น ยื่นเลยผิวคาน {ext:.2f} ม."],
             ["ST-T2", _bars(rb["top1"]), "บน ที่คานชานพัก", f"งอลงในคาน ยื่นเลยผิวคาน {ext:.2f} ม."],
             ["ST-D", _bars(rb["dist"]), "เหล็กกระจาย ตามขวาง (วางบนเหล็กหลัก)", "ตลอดความกว้างบันได"]]
    return ("".join(f'<div class="fig">{figs[v]}</div>' for v in ("up", "down") if v in figs)
            + grid_table(["เครื่องหมาย", "ขนาด @ ระยะ", "ตำแหน่ง", "ความยาว / ปลายเหล็ก"], sched, ["c", "c", "l", "l"])
            + '<p class="small">ขอบเขต: รูปแสดงเหล็กที่ออกแบบในรายการคำนวณนี้ ระยะยื่นเหล็กบน การไขว้เหล็กที่หักมุม และการงอปลายเหล็ก '
              'เป็นรายละเอียดตามแนวปฏิบัติ (สมมติ) คานชานพักออกแบบในหัวข้อคาน คสล.</p>')


def thai_notes(sd: dict) -> list[str]:
    o = sd["options"]
    return ["ออกแบบตาม วสท. 1008-38 วิธีกำลัง (อ้างอิง ACI 318-95) ด้วยแรงประลัยจากทุกสมการน้ำหนักบรรทุกของแบบจำลอง",
            "แต่ละช่วงบันไดกับครึ่งชานพักพาดทางยาวจากคานพื้นถึงคานชานพัก น้ำหนักต่อพื้นที่ราบ: ท้องบันได t/cos θ ขั้นบันได (ครึ่งลูกตั้ง) "
            "วัสดุปิดผิว และน้ำหนักจรตามแบบจำลอง",
            ("โมเมนต์ออกแบบ: ค่ามากของ FEM กับแผ่นพาดช่วงเดียว (ค่าเริ่มต้น) เพราะใน FEM ท้องบันไดรับแรงเป็นค้ำเอียงด้วย"
             if o["moments"] == "max" else "โมเมนต์ออกแบบ: FEM (ตัวเลือก) ท้องบันไดใน FEM รับแรงเป็นค้ำเอียงด้วย ควรตรวจสอบ"),
            f"เหล็ก {esc(o['grade'])} เหล็กหลักเลือกขนาดเล็กสุดใน {esc(', '.join(o['bars']))} ระยะเรียง {o['s_min'] * 100:.0f} ซม. ถึง "
            f"min({o['s_max'] * 100:.0f} ซม., 3t, 45 ซม.) เหล็กกระจาย {esc(o['dist_bar'])} ระยะหุ้ม {o['cover'] * 1000:.0f} มม.",
            "ไม่ได้ตรวจ: การแอ่นตัวโดยการคำนวณ (ใช้เกณฑ์ความหนาน้อยสุด) การสั่นสะเทือน บันไดรูปแบบอื่น"]


def add_stair_pages(S, sd: dict | None) -> None:
    if not sd or not sd.get("groups"):
        return
    sched = []
    for g in sd["groups"]:
        rb, G = g["rebar"], g["geometry"]
        sched.append([esc(g["name"]), f"{G['Lf']:.2f} + {G['Ld']:.2f}", f"{g['t'] * 100:.0f}", _bars(rb["bot"]),
                      f"{_bars(rb['top0'])} / {_bars(rb['top1'])}", _bars(rb["dist"]), str(len(g["members"])), ratio(g["util"]),
                      mark(g["status"] == "ok")])
    nc = "".join(f'<p class="small ng">⚠ {esc(n["label"])}: {esc(n["reason"])}</p>' for n in sd.get("not_covered", []))
    S.table_pages("บันได", "ตารางบันได", "Stair Schedule",
                  f'<p class="lead">บันได คสล. {sd["summary"]["n_strips"]} ช่วง จัดเป็น {len(sd["groups"])} แบบ '
                  'ความหนาตามแบบจำลอง เหล็กเสริมออกแบบโดยโปรแกรม</p>' + nc,
                  ["แบบ", "Lf + Ld (ม.)", "t (ซม.)", "เหล็กล่าง", "เหล็กบน (คานพื้น / ชานพัก)", "เหล็กกระจาย", "จำนวน", "อัตราส่วน", "ผล"],
                  sched, ["c", "c", "c", "c", "c", "c", "c", "r", "c"],
                  "".join(f'<p class="small">• {t}</p>' for t in thai_notes(sd)))
    for g in sd["groups"]:
        a, b = stair_sheet(g, sd)
        en = f"RC stair {g['name']} ({esc(sd['code_name'])})"
        S.page(f"บันได {g['name']}", f"รายการคำนวณออกแบบบันได {g['name']}", en, a)
        S.page(f"บันได {g['name']} (ต่อ)", f"รายการคำนวณออกแบบบันได {g['name']} (ต่อ)", en, b, toc=False)
        S.page(f"บันได {g['name']} (รูปขยาย)", f"รูปขยายเหล็กเสริมบันได {g['name']}", "Stair reinforcement detail", stair_detail(g), toc=False)


def stair_summary_rows(sd: dict | None) -> list[list[str]]:
    out = []
    for g in (sd or {}).get("groups", []):
        out.append([f"บันได {esc(g['name'])} ({esc(name_th(g['checks'][0]))})", f"t = {g['t'] * 100:.0f} ซม.", "", "",
                    ratio(g["util"]), mark(g["status"] == "ok")])
    return out
