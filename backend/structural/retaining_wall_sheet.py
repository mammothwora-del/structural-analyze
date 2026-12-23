"""Thai calculation sheet of the retaining wall tool (kg, cm, ksc as in Thai practice; forces per metre of wall)."""
from __future__ import annotations

from .rc_design import GRADES
from .retaining_wall import RHO_TEMP
from .retaining_wall_draw import pressure_fig, section_fig
from .tool_sheet import ToolSheet, bar, esc, f, fr, grid_table, mark, row, rows

KG = 1000.0          # kg per tonne
UNIT_TH = {"t·m/m": "ตัน-ม./ม.", "t/m": "ตัน/ม.", "t/m²": "ตัน/ตร.ม.", "cm²/m": "ตร.ซม./ม.", "cm": "ซม.", "m": "ม.", "t": "ตัน"}


def _checks(checks):
    out = []
    for c in checks:
        d = 1 if c["unit"] == "cm" else 3 if c["unit"] == "m" else 2
        out.append([esc(c["name_th"]), esc(c["combo"].replace("case", "กรณี")), f(c["demand"], d), f(c["capacity"], d), UNIT_TH.get(c["unit"], c["unit"]) or "FS",
                    fr(c["ratio"]), mark(c["ratio"] <= 1 + 1e-9)])
    return grid_table(["รายการตรวจสอบ", "กรณี / สมการ", "ค่าที่เกิดขึ้น / ต้องการ", "ค่าที่ยอมให้ / มีอยู่", "หน่วย", "อัตราส่วน", "ผล"], out,
                      ["l", "c", "r", "r", "c", "r", "c"])


def _figure(F, w, h) -> str:
    """Full page width, with the text at its true size (points)."""
    return f'<div class="fig">{F.svg(w, h).replace(f"max-width:{w:.0f}px", "max-width:none;max-height:none;width:185mm", 1)}</div>'


def build_sheet(r: dict, info: dict | None = None) -> str:
    o, g, d = r["inputs"], r["geometry"], r["design"]
    piles = o["foundation"] == "piles"
    S = ToolSheet((info or {}).get("title") or "กำแพงกันดิน คสล.", info)
    T = "รายการคำนวณกำแพงกันดิน คสล. แบบยื่น"
    fy = GRADES[o["grade"]]

    # ---- 1 inputs
    b = bar("1. ขนาดกำแพง (ข้อมูลที่ป้อน)") + rows(
        row("ความสูงดินที่กั้น วัดจากระดับดินด้านหน้า", "H", f(o["H"]), "ม.", "in"),
        row("ความลึกใต้ฐานจากระดับดินด้านหน้า", "Df", f(o["Df"]), "ม.", "in"),
        row("ความหนาผนังที่ยอด / ที่โคน", "t", f"{f(o['t_top'])} / {f(o['t_bot'])}", "ม.", "in"),
        row("ความหนาฐาน", "tb", f(o["tb"]), "ม.", "in"),
        row("ความยาวปลายฐานด้านหน้า (Toe) / ส้นฐานด้านดิน (Heel)", "", f"{f(o['toe'])} / {f(o['heel'])}", "ม.", "in"),
        row("ความกว้างฐานรวม", "B", f(g["B"]), "ม."),
        *([row("เดือยรับแรงเฉือน (Key) กว้าง × ลึก", "", f"{f(o['key_b'])} × {f(o['key_h'])}", "ม.", "in")] if o["key"] else []))
    b += bar("2. ดินถมและน้ำหนักบรรทุก (ข้อมูลที่ป้อน)") + rows(
        row("หน่วยน้ำหนักดินถม", "γ", f(o["gamma"]), "ตัน/ลบ.ม.", "in"),
        row("มุมเสียดทานภายในของดินถม", "φ", f(o["phi"], 1), "องศา", "in"),
        row("ความลาดของผิวดินด้านหลัง", "β", f(o["beta"], 1), "องศา", "in"),
        row("น้ำหนักบรรทุกบนผิวดิน", "q", f(o["q"], 0), "กก./ตร.ม.", "in"),
        *([row("ระดับน้ำหลังกำแพง สูงจากใต้ฐาน", "hw", f(o["hw"]), "ม.", "in"),
           row("หน่วยน้ำหนักดินอิ่มน้ำ", "γsat", f(o["gamma_sat"]), "ตัน/ลบ.ม.", "in")] if o["hw"] else
          [row("ระดับน้ำหลังกำแพง", "", "ไม่มี", "", "in", note="สมมติว่ามีระบบระบายน้ำ (รูระบายน้ำและชั้นกรอง) ทำงานได้")]))
    if piles:
        b += bar("3. ฐานรากเสาเข็ม (ข้อมูลที่ป้อน)") + rows(
            *[row(f"แถว {k + 1}: ระยะจากปลายฐานด้านหน้า / ระยะเรียงตามยาวกำแพง", "", f"{f(p['x'])} / {f(p['s'])}", "ม.", "in") for k, p in enumerate(o["piles"])],
            row("ขนาดเสาเข็ม", "", f(o["pile_size"]), "ม.", "in"),
            row("กำลังรับน้ำหนักปลอดภัย อัด / ถอน / แรงราบ ต่อต้น", "", f"{f(o['pile_safe'], 1)} / {f(o['pile_tension'], 1)} / {f(o['pile_lateral'], 1)}", "ตัน", "in"))
    else:
        b += bar("3. ดินใต้ฐาน (ข้อมูลที่ป้อน)") + rows(
            row("แรงแบกทานที่ยอมให้", "qa", f(o["qa"]), "ตัน/ตร.ม.", "in"),
            row("สัมประสิทธิ์แรงเสียดทานใต้ฐาน", "μ", f(o["mu"]), "", "in"),
            *([row("แรงยึดเกาะใต้ฐาน", "ca", f(o["ca"]), "ตัน/ตร.ม.", "in")] if o["ca"] else []),
            row("แรงดันดินเชิงรับด้านหน้า", "", f"คิด × {o['passive_factor']:g}" if o["passive"] else "ไม่คิด", "", "in"),
            row("อัตราส่วนความปลอดภัยที่ต้องการ พลิกคว่ำ / เลื่อนไถล", "FS", f"{f(o['fs_ot'])} / {f(o['fs_sl'])}", "", "in"))
    b += bar("4. วัสดุ (ข้อมูลที่ป้อน)") + rows(
        row("กำลังอัดคอนกรีตทรงกระบอก", "fc'", f(o["fc"], 0), "กก./ตร.ซม.", "in"),
        row("กำลังครากของเหล็กเสริม", "fy", f"{esc(o['grade'])} ({fy:,.0f})", "กก./ตร.ซม.", "in"),
        row("ระยะหุ้มเหล็ก ผนังด้านดิน / บนฐาน / ใต้ฐาน", "", f"{o['cover_stem'] * 100:.1f} / {o['cover_top'] * 100:.1f} / {o['cover_bot'] * 100:.1f}", "ซม.", "in"))
    S.page("ข้อมูลออกแบบ", T, "RC Cantilever Retaining Wall: design data", b)

    # ---- 2 drawings
    S.page("รูปตัดและแรงดัน", "รูปตัด เหล็กเสริม และแรงดันที่กระทำ", "Section, reinforcement and pressures",
           bar("รูปตัดกำแพงและเหล็กเสริม (มิติเป็นเมตร)") + _figure(section_fig(r, "th"), 525, 345)
           + bar("แรงดันด้านข้างและแรงใต้ฐาน (ใช้งาน)") + _figure(pressure_fig(r, "th"), 525, 240))

    # ---- 3 loads
    cb = "Ka = cosβ (cosβ − √(cos²β − cos²φ)) / (cosβ + √(cos²β − cos²φ))" if o["beta"] else "Ka = (1 − sinφ) / (1 + sinφ)"
    b = bar("5. แรงดันดินด้านข้าง (ทฤษฎี Rankine ที่ระนาบปลายส้นฐาน)") + rows(
        row(cb, "Ka", f(r["Ka"], 3), ""),
        row("ความสูงของระนาบที่ดินกระทำ", "Hv", f(g["Hv"]), "ม."))
    b += grid_table(["แรงในแนวราบ (ต่อความยาว 1 ม.)", "P (กก.)", "ส่วนราบ (กก.)", "แขนเหนือใต้ฐาน (ม.)", "โมเมนต์พลิกคว่ำ (กก.-ม.)"],
                    [[esc(h["name_th"]), f(h["P"] * KG, 0), f(h["H"] * KG, 0), f(h["y"], 3), f(h["M"] * KG, 0)] for h in r["forces"]]
                    + ([["แรงยกตัวของน้ำใต้ฐาน (แนวดิ่ง)", f(r["uplift"]["U"] * KG, 0), "–", "–", f(r["uplift"]["M"] * KG, 0)]] if r["uplift"]["U"] else [])
                    + [["<b>รวม</b>", "", f(r["cases"][0]["H"] * KG, 0), "", f"<b>{f(r['cases'][0]['Mo'] * KG, 0)}</b>"]], ["l", "r", "r", "r", "r"])
    b += bar("6. น้ำหนักในแนวดิ่งและโมเมนต์ต้านรอบปลายฐานด้านหน้า")
    used = lambda c, w: "✓" if w["id"] in c["loads"] else "–"          # noqa: E731
    A, Bc = r["cases"]
    b += grid_table(["รายการ (ต่อความยาว 1 ม.)", "W (กก.)", "x (ม.)", "W·x (กก.-ม.)", "กรณี A", "กรณี B"],
                    [[esc(w["name_th"]), f(w["V"] * KG, 0), f(w["x"], 3), f(w["M"] * KG, 0), used(A, w), used(Bc, w)] for w in r["loads"]]
                    + [["<b>รวมกรณี A</b> (ไม่คิดน้ำหนักบรรทุกบนส้น)", f(A["V"] * KG, 0), "", f(A["MR"] * KG, 0), "✓", ""],
                       ["<b>รวมกรณี B</b> (คิดน้ำหนักบรรทุกบนส้น)", f(Bc["V"] * KG, 0), "", f(Bc["MR"] * KG, 0), "", "✓"]], ["l", "r", "r", "r", "c", "c"])
    b += ('<p class="small">• กรณี A ใช้ตรวจการพลิกคว่ำและการเลื่อนไถล (น้ำหนักบรรทุกอยู่หลังกำแพงเท่านั้น จึงไม่ช่วยต้าน) '
          "กรณี B ใช้ตรวจแรงแบกทาน เลือกค่าที่มากกว่าจากสองกรณี</p>")
    S.page("แรงที่กระทำ", "แรงที่กระทำต่อกำแพง", "Loads on the wall", b)

    # ---- 4 stability
    if not piles:
        cells = lambda fn, d=2: [f(fn(c), d) for c in (A, Bc)]          # noqa: E731
        tb = [["แรงดิ่งสุทธิ N = ΣW − U (กก.)", *cells(lambda c: c["N"] * KG, 0)],
              ["โมเมนต์ต้าน MR (กก.-ม.)", *cells(lambda c: c["MR"] * KG, 0)],
              ["โมเมนต์พลิกคว่ำ Mo (กก.-ม.)", *cells(lambda c: c["Mo"] * KG, 0)],
              ["FS พลิกคว่ำ = MR / Mo", *cells(lambda c: c["fs_ot"])],
              ["แรงต้านการเลื่อน = μN" + (" + ca·B" if o["ca"] else "") + (" + Pp" if o["passive"] else "") + " (กก.)", *cells(lambda c: c["FR"] * KG, 0)],
              ["FS เลื่อนไถล = แรงต้าน / ΣH", *cells(lambda c: c.get("fs_base", c["fs_sl"]))],
              *([["FS เลื่อนไถลที่ระดับใต้เดือย = " + " / ".join(f"{A[k] * KG:,.0f}" for k in ("key_FR", "key_H")) + " (กรณี A)", *cells(lambda c: c["fs_key"])]] if "fs_key" in A else []),
              ["ตำแหน่งแรงลัพธ์ x = (MR − Mo) / N (ม.)", *cells(lambda c: c["xR"], 3)],
              ["ระยะเยื้องศูนย์ e = B/2 − x (ม.)", *cells(lambda c: c["e"], 3)],
              ["หน่วยแรงใต้ฐานที่ปลายด้านหน้า (ตัน/ตร.ม.)", *cells(lambda c: c["bearing"]["q0"])],
              ["หน่วยแรงใต้ฐานที่ส้น (ตัน/ตร.ม.)", *cells(lambda c: c["bearing"]["q1"])],
              ["ความยาวฐานที่สัมผัสดิน (ม.)", *cells(lambda c: c["bearing"]["contact"])]]
        b = bar("7. เสถียรภาพที่น้ำหนักใช้งาน") + grid_table(["รายการ", "กรณี A", "กรณี B"], tb, ["l", "r", "r"])
        if o["passive"]:
            b += f'<p class="small">• แรงดันดินเชิงรับ Pp = {f(r["Pp"] * KG, 0)} กก./ม. (Kp = {f(r["Kp"], 3)}) คิด × {o["passive_factor"]:g} = {f(r["Pp_used"] * KG, 0)} กก./ม.</p>'
    else:
        p = r["piles"]
        b = bar("7. แรงในเสาเข็มที่น้ำหนักใช้งาน (ฐานแข็งเกร็ง)") + rows(
            row("จำนวนเสาเข็มต่อความยาวกำแพง 1 ม.", "Σn", f(p["n_per_m"], 3), "ต้น/ม."),
            row("จุดศูนย์ถ่วงกลุ่มเข็มจากปลายฐานด้านหน้า", "xg", f(p["xg"], 3), "ม."),
            row("Σ n (x − xg)²", "I", f(p["Ip"], 3), "ม.²/ม."),
            row("แรงดิ่ง N กรณี A / B", "N", f"{f(A['N'])} / {f(Bc['N'])}", "ตัน/ม."),
            row("โมเมนต์รอบปลายฐาน MR − Mo กรณี A / B", "M", f"{f(A['MR'] - A['Mo'])} / {f(Bc['MR'] - Bc['Mo'])}", "ตัน-ม./ม."),
            row("แรงราบต่อเสาเข็ม 1 ต้น", "H/n", f(p["H_per_pile"]), "ตัน"))
        b += grid_table(["แถว", "x (ม.)", "ระยะเรียง (ม.)", "P กรณี A (ตัน/ต้น)", "P กรณี B (ตัน/ต้น)"],
                        [[k + 1, f(q["x"]), f(q["s"]), f(q["A"]), f(q["B"])] for k, q in enumerate(p["rows"])], ["c", "r", "r", "r", "r"])
        b += '<p class="small">• P = N/Σn + (M − N·xg)(x − xg)/I</p>'
    b += bar("8. ผลตรวจเสถียรภาพ") + _checks(r["stability"])
    b += "".join(f'<p class="small ng">⚠ {esc(w)}</p>' for w in r["warnings_th"])
    S.page("เสถียรภาพ", "การตรวจสอบเสถียรภาพ", "Stability checks", b)

    # ---- 5 strength
    def member(n, title, x, extra=()):
        a_s = x["As_req"]
        return bar(f"{n}. {title}") + rows(
            *extra,
            row("โมเมนต์ประลัย", "Mu", f(x["Mu"] * KG, 0), "กก.-ม./ม."),
            row("ความลึกประสิทธิผล", "d", f(x["d"], 1), "ซม."),
            row("เหล็กเสริมที่ต้องการ / เหล็กเสริมน้อยสุด", "As", f"{f(a_s)} / {f(x['As_min'])}", "ตร.ซม./ม."),
            row(f"ใช้ {esc(x['label'].replace(' m', ' ม.'))}", "As", f(x["As"]), "ตร.ซม./ม."),
            row("กำลังรับโมเมนต์ φMn = 0.90 As fy (d − a/2)", "φMn", f(x["phiMn"] * KG, 0), "กก.-ม./ม.", ok=x["Mu"] <= x["phiMn"] + 1e-9),
            row("แรงเฉือนประลัย / φVc = 0.85 (0.53) √fc' b d", "Vu / φVc", f"{x['Vu'] * KG:,.0f} / {x['phiVc'] * KG:,.0f}", "กก./ม.", ok=x["Vu"] <= x["phiVc"] + 1e-9))
    st = d["stem"]
    b = '<p class="lead">วิธีกำลัง วสท. 1008-38: 1.4 น้ำหนักคงที่และน้ำหนักดิน, 1.7 แรงดันดิน น้ำ และน้ำหนักบรรทุก, 0.9 น้ำหนักคงที่ที่ช่วยต้าน</p>'
    b += member(9, "ผนัง (คานยื่นจากฐาน)", st, (row("โมเมนต์ / แรงเฉือนใช้งานที่โคนผนัง", "M / V", f"{st['M'] * KG:,.0f} / {st['V'] * KG:,.0f}", "กก.-ม., กก."),))
    if o["heel"] > 0:
        note = "ไม่หักแรงแบกทานใต้ฐาน" if o["heel_bearing"] == "neglect" and not piles else ("หักแรงในเสาเข็มประลัยชุดเดียวกัน" if piles else "หักแรงแบกทานที่สมดุลกับน้ำหนักประลัยชุดเดียวกัน")
        b += member(10, "ส้นฐาน (เหล็กบน)", d["heel"], (row("สมการน้ำหนักบรรทุกที่วิกฤต", "", esc(d["heel"]["combo"].replace(", bearing neglected", "")), "", note=note),))
    if o["toe"] > 0:
        b += member(11, "ปลายฐานด้านหน้า (เหล็กล่าง)", d["toe"], (row("สมการน้ำหนักบรรทุกที่วิกฤต", "", esc(d["toe"]["combo"].replace("case", "กรณี")), ""),))
    S.page("ออกแบบเหล็กเสริม", "การออกแบบเหล็กเสริม", "Reinforcement design (EIT 1008-38 strength design)", b)
    b = ""
    if o["key"]:
        b += member(12, "เดือยรับแรงเฉือน (Key) แรงดันดินเชิงรับเต็มค่า × 1.7", d["key"])
    hz, lo = d["stem_horizontal"], d["base_long"]
    b += bar("13. เหล็กกันร้าวและเหล็กตามยาว") + rows(
        row(f"เหล็กนอนผนัง {0.20 if fy >= 4000 else 0.25:.2f}% ของหน้าตัด แบ่งสองด้าน ด้านละ", "As", f(hz["As_req"]), "ตร.ซม./ม.", note=f"ใช้ {esc(hz['label'][:-1])}ม. ทั้งสองด้าน"),
        row(f"เหล็กตามยาวฐาน {RHO_TEMP[o['grade']] * 100:.2f}% แบ่งบนและล่าง ชั้นละ", "As", f(lo["As_req"]), "ตร.ซม./ม.", note=f"ใช้ {esc(lo['label'][:-1])}ม. บนและล่าง"),
        row(f"ระยะทาบเหล็กยืนผนัง (Class B = 1.3 ld) {esc(st['bar'])}", "", f(st["lap"], 0), "ซม.", note="ถ้าต่อเหล็กเดือยจากฐานขึ้นผนัง ทาบไม่น้อยกว่าค่านี้"))
    c14 = bar("14. ผลตรวจกำลังและระยะฝังเหล็ก") + _checks(r["strength"])
    if len(r["strength"]) > 18:
        S.page("เดือยและเหล็กกันร้าว", "เดือย เหล็กกันร้าว และเหล็กตามยาว", "Key and distribution bars", b)
        b = ""
    S.page("ผลตรวจกำลัง", "ผลตรวจกำลังและรายละเอียดเหล็ก", "Strength checks", b + c14)

    # ---- 6 schedule
    q = r["quantities"]
    b = bar("15. ตารางเหล็กเสริม") + grid_table(["เบอร์", "ตำแหน่ง", "เหล็กเสริม", "As (ตร.ซม./ม.)", "น้ำหนัก (กก./ม.)"],
                                                [[x["mark"], esc(x["where_th"]), esc(x["label"].replace(" m", " ม.")), f(x["As"]), f(x["kg_per_m"], 1)] for x in r["schedule"]],
                                                ["c", "l", "c", "r", "r"])
    b += bar("16. ปริมาณงานต่อความยาวกำแพง 1 ม. (ประมาณ)") + rows(
        row("คอนกรีต", "", f(q["concrete"]), "ลบ.ม."),
        row("เหล็กเสริม (ไม่รวมระยะทาบและเศษ)", "", f(q["steel"], 0), "กก."))
    b += bar("หมายเหตุและข้อจำกัด") + "".join(f'<p class="small">• {esc(n)}</p>' for n in r["notes_th"])
    ok = r["status"] == "ok"
    worst = max(r["stability"] + r["strength"], key=lambda c: c["ratio"])
    b += (f'<div class="res {"" if ok else "bad"}">{"ผ่านทุกรายการที่ตรวจ" if ok else "ไม่ผ่าน"} อัตราส่วนสูงสุด {fr(worst["ratio"])} ({esc(worst["name_th"])})</div>')
    S.page("ตารางเหล็กและหมายเหตุ", "ตารางเหล็กเสริม ปริมาณ และข้อจำกัด", "Bar schedule, quantities and limits", b)
    return S.html()


__all__ = ["build_sheet"]
