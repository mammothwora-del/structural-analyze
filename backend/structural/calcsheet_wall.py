"""Pages of the Thai calculation sheet for the RC walls (wall_design.py) and the footings under them (wall_footing.py): schedules,
one design sheet and one reinforcement detail sheet for every type."""
from __future__ import annotations

from .calcsheet import KG, bar, esc, f, grid_table, mark, ratio, row, rows
from .member_draw import spacing

NAME_TH = {
    "pm_in": "แรงแกนร่วมกับการดัด ในระนาบ", "pm_bi": "การดัดสองแกนรวมกัน", "axial": "แรงอัดตามแนวแกน", "pm_out": "แรงแกนร่วมกับการดัด นอกระนาบ",
    "slender": "ความชะลูด kLu/r", "shear_in": "แรงเฉือนในระนาบผนัง", "h_steel": "เหล็กนอน: เฉือน ดึง และดัด", "shear_out": "แรงเฉือนนอกระนาบ",
    "joint": "แรงเฉือนที่รอยต่อใต้ผนัง", "rho_v": "เหล็กยืนน้อยสุด", "rho_h": "เหล็กนอนน้อยสุด", "spacing_v": "ระยะเรียงเหล็กยืน", "spacing_h": "ระยะเรียงเหล็กนอน",
    "layers": "จำนวนชั้นเหล็ก",
    "pile_load": "น้ำหนักลงเสาเข็ม", "bearing_soil": "แรงแบกทานของดิน", "overturning": "การพลิกคว่ำ", "flexure_T": "การดัดขวางฐานที่ผิวผนัง", "flexure_L": "การดัดตามยาวฐาน เหล็กล่าง",
    "flexure_top": "การดัดตามยาวฐาน เหล็กบน", "rho_max_T": "อัตราส่วนเหล็กสูงสุด ขวางฐาน", "rho_max_L": "อัตราส่วนเหล็กสูงสุด ตามยาว", "rho_max_top": "อัตราส่วนเหล็กสูงสุด เหล็กบน",
    "shear_T": "แรงเฉือนทางเดียวขวางฐาน", "shear_L": "แรงเฉือนทางเดียวตามยาวฐาน", "punching": "แรงเฉือนทะลุรอบเสา", "punching_pile": "แรงเฉือนทะลุรอบเข็ม",
    "as_min_T": "เหล็กน้อยสุดขวางฐาน", "as_min_L": "เหล็กน้อยสุดตามยาวฐาน", "spacing_T": "ระยะเรียงเหล็กขวางฐาน", "spacing_L": "ระยะเรียงเหล็กตามยาวฐาน",
    "anchorage_T": "ระยะฝังเหล็กเลยผิวผนัง", "depth": "ความลึกเหนือเหล็กล่าง", "dowel_ld": "ระยะฝังเหล็กผนังในฐาน"}
END_TH = {"free": "ปลายอิสระ", "column": "มีเสา", "wall": "ชนผนัง"}
PART = '<span class="ng">ตรวจไม่ครบ</span>'


def name_th(c: dict) -> str:
    return NAME_TH.get(c.get("id", ""), c.get("name", ""))


def _kg(v):
    return f"{abs(v) * KG:,.0f}"


def _ok(c):
    return c["ratio"] <= 1 + 1e-9


def _at(rb):
    return f"{rb['bar']} @ {spacing(rb['s'] / 100)}"


def _flags(g):
    return "".join(f'<p class="small{" ng" if fl["level"] == "error" else ""}">{"⚠" if fl["level"] != "info" else "ℹ"} {esc((fl.get("where") + ": ") if fl.get("where") else "")}'
                   f'{esc(fl.get("text_th") or fl["text"])}</p>' for fl in g["flags"])


def _result(g, text):
    ok, gv = g["status"] == "ok", g.get("governing") or {}
    return (f'<div class="res {"" if ok else "bad"}">{g["name"]}: {text} {"ผ่าน" if ok else "ไม่ผ่าน" if g["status"] == "fail" else "ตรวจไม่ครบ"}'
            + (f' อัตราส่วนสูงสุด {ratio(g["util"])} ({esc(name_th(gv))})' if g["util"] is not None else "") + "</div>")


def _mark(g):
    return mark(g["status"] == "ok") if g["status"] in ("ok", "fail") else PART


def _line(c, sym, kind="calc", unit="", conv=_kg, note=""):
    return row(name_th(c), sym, f"{conv(c['demand'])} ≤ {conv(c['capacity'])}", unit, kind, _ok(c), note + (f" {esc(c['combo'])}" if c["combo"] else "") + (f" {esc(c['where'])}" if c["where"] else ""))


# --------------------------------------------------------------------------------------------- walls
def wall_bars(g: dict) -> str:
    rb = g["rebar"]
    e = rb["ends"]
    return (f"เหล็กยืน {_at(rb['v'])} เหล็กนอน {_at(rb['h'])} " + ("สองชั้น" if rb["layers"] == 2 else "ชั้นเดียว") + (f" ปลายผนัง {e['n']}-{e['bar']}" if e else ""))


def wall_sheet(g: dict) -> tuple[str, str]:
    """The two pages of the calculation of a wall type."""
    ck = {c["id"]: c for c in g["checks"]}
    rb, dm = g["rebar"], g["demands"]
    kg_m = lambda v: _kg(v)                                        # noqa: E731   kN·m -> kgf·m
    cm = lambda v: f"{v:.1f}"                                      # noqa: E731
    body = [bar("1. ข้อมูลผนังและวัสดุ"),
            rows(row("ขนาดผนัง", "Lw × H × t", f"{g['lw'] * 100:.0f} × {g['H'] * 100:.0f} × {g['t'] * 100:.0f}", "ซม.", "in"),
                 row("ผนังที่ใช้แบบนี้", "", f"{g['n']} ผนัง", "", "fem", note=esc(", ".join(g["labels"][:14])) + (" …" if len(g["labels"]) > 14 else "")),
                 row("ปลายผนัง", "", " / ".join(END_TH[e] for e in g["ends"]), "", "in"),
                 row("กำลังอัดคอนกรีต / กำลังครากเหล็ก " + esc(g["grade"]), "f'c / fy", f"{g['fc']:.0f} / {g['fy']:,.0f}", "กก./ตร.ซม.", "in"),
                 row("ความสูงที่ไม่มีการยึด และตัวคูณความยาวประสิทธิผล", "Lu, k", f"{g['lu'] * 100:.0f}, {g['k']:g}", "ซม.")),
            bar("2. แรงประลัยจากการวิเคราะห์ (สมดุลของแรงที่ทุกแนวตัดของผนัง)"),
            rows(row("แรงอัดสูงสุด / ต่ำสุด (ค่าลบ = แรงดึง)", "Pu", f"{dm['C'][1] * KG:,.0f} / {dm['C'][0] * KG:,.0f}", "กก.", "fem"),
                 row("แรงเฉือนในระนาบ / นอกระนาบสูงสุด", "Vu", f"{_kg(dm['V'])} / {_kg(dm['Vo'])}", "กก.", "fem"),
                 row("โมเมนต์ในระนาบสูงสุด", "Mu", _kg(dm["M"]), "กก.-ม.", "fem"))]
    c, d = ck["pm_in"], ck["pm_in"]["detail"]
    parts = [row("แรงตามแนวแกนของสมการวิกฤต", "Pu", f"{d['Pu (kN)'] * KG:,.0f}", "กก.", "fem", note=f"{esc(c['combo'])} {esc(c['where'])}"),
             row("เหล็กยืนทั้งผนัง", "As", f(d["vertical bars (cm²)"], 2), "ตร.ซม.", note="กำลังจากความเครียดสอดคล้องของเหล็กยืนทุกเส้น (ACI 10.2, 10.3)"),
             row("ตรวจการดัดในระนาบ", "Mu ≤ φMn ที่ Pu", f"{kg_m(c['demand'])} ≤ {kg_m(c['capacity'])}", "กก.-ม.", ok=_ok(c)),
             _line(ck["axial"], "Pu ≤ φPn,max", unit="กก.")]
    body += [bar("3. แรงตามแนวแกนร่วมกับการดัดในระนาบ"), rows(*parts)]
    c, d = ck["pm_out"], ck["pm_out"]["detail"]
    parts = [row("แรงตามแนวแกนของแถบ 1 ม.", "Pu", f"{d['Pu (kN/m)'] * KG:,.0f}", "กก./ม.", "fem", note=f"{esc(c['combo'])} {esc(c['where'])}"),
             row("โมเมนต์จากการวิเคราะห์", "Mu", _kg(d["Mu FEM (kN·m/m)"]), "กก.-ม./ม.", "fem"),
             row("ตัวคูณขยายโมเมนต์ (ACI 10.12)", "δ", f(d["delta"], 3), "", note=f"EI = {d['EI / EcIg']:.3f} Ec Ig, βd = {d['beta_d']:.2f}, ความเยื้องศูนย์น้อยสุด 1.5 ซม. + 0.03t"),
             row("ตรวจการดัดนอกระนาบ", "Mc ≤ φMn", f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", "กก.-ม./ม.", ok=_ok(c)),
             _line(ck["slender"], "kLu/r ≤ 100", conv=cm)]
    c = ck["pm_bi"]
    parts.append(row("การดัดสองทิศทางรวมกัน", "Mu/φMn + Mc/φMn ≤ 1", f(c["demand"], 3), "", ok=_ok(c), note=f"{esc(c['combo'])} {esc(c['where'])}"))
    h = g["hand"]
    parts.append(row("สูตรผนังรับแรงอัด ACI 14.5.2 (แสดงเทียบเท่านั้น)", "Pu, φPnw", f"{_kg(h['Pu'])}, {_kg(h['phiPnw'])}", "กก./ม.",
                     note="ใช้ได้เมื่อความเยื้องศูนย์ ≤ t/6: " + ("เข้าเงื่อนไข" if h["applies"] else "ไม่เข้าเงื่อนไข")))
    body += [bar("4. แรงตามแนวแกนร่วมกับการดัดนอกระนาบ และการดัดรวม"), rows(*parts)]
    first, body = body, []
    c, d = ck["shear_in"], ck["shear_in"]["detail"]
    parts = [row("กำลังเฉือนของคอนกรีต", "Vc = 0.53√f'c t d", _kg(d["Vc (kN)"]), "กก.", note=f"d = 0.8Lw = {d['d = 0.8 lw (cm)']:.0f} ซม. (ACI 11.10)"),
             _line(c, "Vu ≤ φ(Vc + Vs)", unit="กก.", note=f"φVn สูงสุด {_kg(d['phi Vn max (kN), 11.10.3'])} กก.")]
    if "h_steel" in ck:
        c = ck["h_steel"]
        parts.append(_line(c, "As,req ≤ As", unit="ตร.ซม./ม.", conv=lambda v: f"{v:.2f}"))
    parts.append(_line(ck["shear_out"], "Vu ≤ φ 0.53√f'c b d", unit="กก./ม."))
    if "joint" in ck:
        c = ck["joint"]
        parts.append(_line(c, "Vu ≤ φμ(Avf fy + 0.9D)", unit="กก.", note=f"ACI 11.7 แรงเสียดทานเฉือน μ = {c['detail']['mu']:g}"))
    body += [bar("5. แรงเฉือน φ = 0.85"), rows(*parts)]
    two = lambda v: f"{v:.2f}"                                     # noqa: E731
    parts = [_line(ck["rho_v"], "As,min ≤ As", unit="ตร.ซม./ม.", conv=two, note=f"ρ น้อยสุด {ck['rho_v']['detail']['rho min']:.4f}"),
             _line(ck["rho_h"], "As,min ≤ As", unit="ตร.ซม./ม.", conv=two, note=f"ρ น้อยสุด {ck['rho_h']['detail']['rho min']:.4f}"),
             _line(ck["spacing_v"], "s ≤ min(3t, 45)", unit="ซม.", conv=cm), _line(ck["spacing_h"], "s ≤ min(3t, 45)", unit="ซม.", conv=cm)]
    if "layers" in ck:
        parts.append(_line(ck["layers"], "ผนังหนาเกิน 25 ซม.", conv=lambda v: f"{v:.0f}"))
    body += [bar("6. เหล็กเสริมน้อยสุดและระยะเรียง (ACI 14.3)"), rows(*parts), _result(g, wall_bars(g)), _flags(g)]
    return "".join(first), "".join(body)


def wall_detail(g: dict) -> str:
    rb, figs = g["rebar"], g.get("figures") or {}
    face = "ทั้งสองหน้า" if rb["layers"] == 2 else "กึ่งกลางผนัง"
    ln = rb["length"]
    sched = [["V", rb["v"]["bar"], spacing(rb["v"]["s"] / 100), f"เหล็กยืน {face}", f"ทาบ {ln[rb['v']['bar']]['lap']:.0f} ซม."],
             ["H", rb["h"]["bar"], spacing(rb["h"]["s"] / 100), f"เหล็กนอน {face} อยู่ด้านนอกเหล็กยืน", f"ทาบ {ln[rb['h']['bar']]['lap']:.0f} ซม. ปลายงอฉาก"]]
    e = rb["ends"]
    if e:
        sched.append(["E", f"{e['n']}-{e['bar']}", "-", "ปลายผนังแต่ละด้าน" + (f" ปลอก {_at(e['tie'])}" if e.get("tie") else ""), f"ทาบ {ln[e['bar']]['lap']:.0f} ซม."])
    return (f'<div class="fig">{figs.get("elevation", "")}</div><div class="fig">{figs.get("section", "")}</div>'
            + grid_table(["เครื่องหมาย", "ขนาด", "ระยะ (ม.)", "ตำแหน่ง", "หมายเหตุ"], sched, ["c", "c", "c", "l", "l"])
            + '<p class="small">ขอบเขต: รูปแสดงเฉพาะเหล็กที่ออกแบบในรายการคำนวณนี้ ไม่รวมเหล็กเสริมพิเศษรับแผ่นดินไหวแบบเหนียว (boundary element) เหล็กเสริมรอบช่องเปิดที่ไม่มีในแบบจำลอง '
              'และเหล็กคานทับหลัง</p>')


def wall_notes_th(wd: dict) -> list[str]:
    o = wd["options"]
    return [
        "แรงในระนาบ (แรงตามแนวแกน แรงเฉือน โมเมนต์) มาจากแรงที่จุดต่อของชิ้นส่วนแผ่นที่ทุกแนวตัด ซึ่งสมดุลกับน้ำหนักที่กระทำพอดี เสาที่ปลายผนังออกแบบแยกด้วยแรงของตัวเอง",
        f"แรงนอกระนาบเป็นโมเมนต์ แรงตามแนวแกน และแรงเฉือนต่อเมตรจากการวิเคราะห์ เฉลี่ยบนแถบกว้าง {o['strip']:g} ม. (รวม |Mxy| ตามวิธี Wood-Armer)",
        "ความชะลูดนอกระนาบ: ความสูงระหว่างพื้น k = 1.0 (2.0 เมื่อหัวผนังไม่มีพื้นยึด) หรือระยะระหว่างผนังขวางที่ปลายทั้งสองด้านถ้าสั้นกว่า (สมมติตามแนวข้อ 14.5.3) Cm = 1.0 ค่า EI ของผนังเหล็กน้อยตามหมายเหตุของ PCA",
        f"เหล็กเสริม {esc(o['grade'])} ระยะหุ้ม {o['cover'] * 100:.1f} ซม. (ผนังติดดินหรือโดนฝนต้องใช้ 4 ถึง 5 ซม. ให้แก้ค่านี้) เหล็กนอนอยู่ด้านนอก",
        "เหล็กน้อยสุดตาม ACI 318-95 ข้อ 14.3: เหล็กที่ fy ต่ำกว่า 4220 กก./ตร.ซม. (รวม SD40) ใช้ค่าสูง 0.0015 แนวตั้ง และ 0.0025 แนวนอน",
        "ผนังหนาตั้งแต่ 20 ซม. ใช้เหล็กสองชั้น (แนวปฏิบัติ มาตรฐานบังคับเมื่อหนาเกิน 25 ซม.) ปลายผนังที่ไม่มีเสาหรือผนังขวางใช้อย่างน้อย 2-DB16",
        "เลขข้ออ้างจาก ACI 318-95 ซึ่งเป็นฐานของ วสท. 1008-38 ยังไม่ได้เทียบกับข้อความฉบับพิมพ์ของ วสท. ทีละข้อ",
        "ไม่ได้ออกแบบ: รายละเอียดเหนียวต้านแผ่นดินไหว คานทับหลังและคานลึก แรงกดเฉพาะที่ใต้คาน ช่องเปิดที่ไม่มีในแบบจำลอง ความกว้างรอยร้าว",
    ]


def _sheets(S, desc: str, title: str, en: str, bodies: tuple[str, str]) -> None:
    for k, b in enumerate(bodies):
        more = " (ต่อ)" if k else ""
        S.page(desc + more, title + more, en, b, toc=not k)


def add_wall_pages(S, wd: dict | None) -> None:
    if not wd or not (wd["groups"] or wd["not_covered"]):
        return
    sched = [[esc(g["name"]), f"{g['lw']:.2f} × {g['H']:.2f} × {g['t']:.2f}", _at(g["rebar"]["v"]), _at(g["rebar"]["h"]), "2" if g["rebar"]["layers"] == 2 else "1",
              f"{g['rebar']['ends']['n']}-{g['rebar']['ends']['bar']}" if g["rebar"]["ends"] else "-", str(g["n"]), ratio(g["util"]), _mark(g)] for g in wd["groups"]]
    after = "".join(f'<p class="small ng">⚠ {esc(n["label"])}: {esc(n["reason"])}</p>' for n in wd["not_covered"][:12])
    S.table_pages("ผนัง คสล.", "ตารางผนัง คสล.", "RC Wall Schedule",
                  f'<p class="lead">ผนัง คสล. {wd["summary"]["n_walls"]} ผนัง จัดเป็น {len(wd["groups"])} แบบ ความหนาตามแบบจำลอง เหล็กเสริมออกแบบโดยโปรแกรม</p>',
                  ["แบบ", "Lw × H × t (ม.)", "เหล็กยืน", "เหล็กนอน", "ชั้น", "ปลายผนัง", "จำนวน", "อัตราส่วน", "ผล"], sched, ["c", "c", "c", "c", "c", "c", "c", "r", "c"],
                  after + "".join(f'<p class="small">• {t}</p>' for t in wall_notes_th(wd)))
    for g in wd["groups"]:
        _sheets(S, f"ผนัง {g['name']}", f"รายการคำนวณออกแบบผนัง คสล. {g['name']}", f"RC wall {g['name']} ({esc(wd['code_name'])})", wall_sheet(g))
        S.page(f"ผนัง {g['name']} (รูปขยาย)", f"รูปขยายเหล็กเสริมผนัง {g['name']}", "Wall reinforcement detail", wall_detail(g), toc=False)


# --------------------------------------------------------------------------------------------- footings under walls
def _size(g):
    return f"กว้าง {g['B']:.2f} หนา {g['t']:.2f} ม."


def footing_bars_th(g: dict) -> str:
    rb = g["rebar"]
    return (f"{_size(g)} เหล็กขวางฐาน {_at(rb['T'])} ม. เหล็กตามยาว {rb['L']['n']}-{rb['L']['bar']}" + (f" เหล็กบน {rb['top']['n']}-{rb['top']['bar']}" if rb["top"] else "")
            + (f" เสาเข็ม {g['piles']['n']} ต้น" if g["piles"] else ""))


def wall_footing_sheet(g: dict) -> tuple[str, str]:
    """The two pages of the calculation of a footing under walls."""
    ck = {c["id"]: c for c in g["checks"]}
    rb, svc = g["rebar"], g["service"]
    two, one = lambda v: f"{v:.2f}", lambda v: f"{v:.1f}"          # noqa: E731
    ton = lambda v: f"{v * KG / 1000:.2f}"                         # noqa: E731
    cols = ", ".join(c["label"] for c in g["columns"])
    body = [bar("1. ข้อมูลฐานรากและวัสดุ"),
            rows(row("ชนิดฐานราก", "", "ฐานเสาเข็มตามแนวผนัง" if g["piles"] else "ฐานแถบบนดิน", "", "in"),
                 row("ผนังบนฐานนี้", "", f"{len(g['places'][0]['walls'])} แผ่น", "", "fem", note=esc(" ; ".join(g["members"][:6]))),
                 *([row("เสาบนฐานเดียวกัน", "", f"{len(g['columns'])} ต้น", "", "fem", note=esc(cols))] if g["columns"] else []),
                 row("ความกว้างและความหนาที่เลือก", "B × t", f"{g['B'] * 100:.0f} × {g['t'] * 100:.0f}", "ซม."),
                 row("พื้นที่ฐานรวม (ส่วนที่ซ้อนกันคิดครั้งเดียว)", "A", f(g["area"], 2), "ตร.ม."),
                 row("กำลังอัดคอนกรีต / กำลังครากเหล็ก " + esc(g["grade"]), "f'c / fy", f"{g['fc']:.0f} / {g['fy']:,.0f}", "กก./ตร.ซม.", "in"),
                 row("ระยะหุ้มคอนกรีต (หล่อติดดิน ACI 7.7.1)", "covering", f(g["cover"], 1), "ซม.", "in"))]
    parts = []
    if g["piles"]:
        parts.append(row("เสาเข็ม", "", f"{g['piles']['n']} ต้น {esc(g['piles']['shape'])} {g['piles']['size'] * 1000:.0f} มม. {g['piles']['rows']} แถว", "", "in"))
        parts.append(row("แรงลงเข็มสูงสุด / ต่ำสุด (ใช้งาน รวมน้ำหนักฐาน)", "P = a + bx + cy", f"{svc['max'] * KG:,.0f} / {svc['min'] * KG:,.0f}", "กก.", note=esc(svc["combo"])))
        if "pile_load" in ck:
            parts.append(_line(ck["pile_load"], "Pmax ≤ น้ำหนักปลอดภัย", unit="กก."))
        else:
            parts.append(row("น้ำหนักปลอดภัยของเข็ม", "", '<span class="ng">ไม่ได้ป้อน ยังไม่ได้ตรวจ</span>', ""))
    elif svc:
        parts.append(row("หน่วยแรงใต้ฐานสูงสุด / ต่ำสุด (ใช้งาน รวมน้ำหนักฐาน)", "q", f"{ton(svc['qmax'])} / {ton(svc['qmin'])}", "ตัน/ตร.ม.", note=esc(svc["combo"]) +
                         (" ดินรับแรงไม่เต็มฐาน (ดินไม่รับแรงดึง)" if svc["partial"] else "")))
        if "bearing_soil" in ck:
            parts.append(_line(ck["bearing_soil"], "q ≤ qa", unit="ตัน/ตร.ม.", conv=ton))
        if "overturning" in ck:
            c = ck["overturning"]
            parts.append(row("การพลิกคว่ำ", "FS ≥ ที่ต้องการ", f"{c['capacity']:.2f} ≥ {c['demand']:.2f}", "", ok=_ok(c), note=esc(c["combo"])))
    if g["HN"]:
        parts.append(row("แรงราบต่อแรงดิ่งสูงสุด (แสดงเท่านั้น ไม่ได้ตรวจการเลื่อนไถล)", "H/N", f(g["HN"]["value"], 3), "", note=esc(g["HN"]["combo"])))
    body += [bar("2. ดินหรือเสาเข็มใต้ฐาน (น้ำหนักใช้งาน)"), rows(*parts)]
    parts = [_line(ck["shear_T"], "Vu ≤ φ 0.53√f'c b d", unit="กก./ม.", note="ขวางฐาน ที่ระยะ d จากผิวผนัง")]
    if "shear_L" in ck:
        parts.append(_line(ck["shear_L"], "Vu ≤ φ 0.53√f'c B d", unit="กก."))
    if "punching" in ck:
        parts.append(_line(ck["punching"], "vu ≤ φvc", unit="กก./ตร.ซม.", conv=two))
    if "punching_pile" in ck:
        parts.append(_line(ck["punching_pile"], "Pu ≤ φvc b0 d", unit="กก."))
    first, body, parts = [*body, bar("3. แรงเฉือน φ = 0.85"), rows(*parts)], [], []
    for k, r, sym, u, s in (("flexure_T", rb["T"], "wu a²/2" if not g["piles"] else "Σ Pu · u / b", "กก.-ม./ม.", _at(rb["T"]) + " ม."),
                            ("flexure_L", rb["L"], "Mu", "กก.-ม.", f"{rb['L']['n']}-{rb['L']['bar']}"), ("flexure_top", rb["top"], "Mu", "กก.-ม.", f"{rb['top']['n']}-{rb['top']['bar']}" if rb["top"] else "")):
        if k not in ck:
            continue
        c = ck[k]
        parts += [row(name_th(c), sym, _kg(c["demand"]), u, "fem", note=esc(c["combo"])),
                  row("เหล็กที่ต้องการ / น้อยสุด", "As", f"{f(r['As_req'] or 0, 2)} / {f(r.get('As_min') or rb['L']['As_min'], 2)}", "ตร.ซม."),
                  row("เลือกใช้", "", s, "", note=f"As = {r['As']:.2f} ตร.ซม., d = {r['d']:.1f} ซม."),
                  row("ตรวจกำลังดัด", "Mu ≤ φMn", f"{_kg(c['demand'])} ≤ {_kg(c['capacity'])}", u, ok=_ok(c))]
    if parts:
        body += [bar("4. การดัดและเหล็กเสริม φ = 0.90"), rows(*parts)]
    c = ck["anchorage_T"]
    parts = [_line(c, "ldh ≤ ระยะที่มี" if c["detail"]["hooked"] else "ld ≤ ระยะที่มี", unit="ซม.", conv=one, note="ลดตาม As,req/As ได้ (ACI 12.2.5, 12.5.3) แต่ไม่น้อยกว่า 15 ซม. หรือ 8db"),
             _line(ck["spacing_T"], "s ≤ min(3t, 45)", unit="ซม.", conv=one), _line(ck["spacing_L"], "s ≤ min(3t, 45)", unit="ซม.", conv=one),
             row("ความลึกเหนือเหล็กล่าง (ACI 15.7)", "d ≥ " + ("30 ซม. บนเข็ม" if g["piles"] else "15 ซม. บนดิน"), f"{ck['depth']['capacity']:.1f}", "ซม.", ok=_ok(ck["depth"]))]
    if "dowel_ld" in ck:
        parts.append(_line(ck["dowel_ld"], "max(ldc, ldh) ≤ ระยะที่มี", unit="ซม.", conv=one, note=esc(ck["dowel_ld"]["detail"]["bar"])))
    body += [bar("5. ระยะฝังและรายละเอียดเหล็กเสริม"), rows(*parts), _result(g, footing_bars_th(g)), _flags(g)]
    return "".join(first), "".join(body)


def wall_footing_detail(g: dict) -> str:
    rb, figs = g["rebar"], g.get("figures") or {}
    T, L, top, w = rb["T"], rb["L"], rb["top"], rb.get("wall")
    sched = [["T", T["bar"], spacing(T["s"] / 100), "ล่าง ขวางฐาน (ชั้นล่างสุด)", "งอฉาก 90° ทั้งสองปลาย" if T["hook"] else "ปลายตรง"],
             ["L", f"{L['n']}-{L['bar']}", spacing(L["s"] / 100), "ล่าง ตามยาวฐาน", "ต่อเนื่องตลอดแนว"]]
    if top:
        sched.append(["TOP", f"{top['n']}-{top['bar']}", spacing(top["s"] / 100), "บน ตามยาวฐาน", "เหนือช่องเปิดระหว่างผนัง"])
    if w:
        sched.append(["W", w["v"], spacing(w["s"] / 100), "เหล็กยืนผนังลงถึงตะแกรงล่าง", "งอฉากวางบนตะแกรง 12db"])
    return (f'<div class="fig">{figs.get("plan", "")}</div><div class="fig">{figs.get("section", "")}</div>'
            + grid_table(["เครื่องหมาย", "จำนวน-ขนาด", "ระยะ (ม.)", "ตำแหน่ง", "ปลายเหล็ก"], sched, ["c", "c", "c", "l", "l"])
            + '<p class="small">ขอบเขต: รูปแสดงเฉพาะเหล็กเสริมที่ออกแบบในรายการคำนวณนี้ คอนกรีตหยาบรองพื้นและระยะฝังหัวเข็มเป็นรายละเอียดตามแนวปฏิบัติ (สมมติ)</p>')


def wall_footing_notes_th(fd: dict) -> list[str]:
    o = fd["options"]
    return [
        "ผนังที่ลงดินและต่อถึงกันใช้ฐานรากร่วมกันหนึ่งฐาน รวมเสาที่อยู่บนแนวผนัง เสาเหล่านี้จึงไม่มีฐานรากเดี่ยวของตัวเอง",
        "ฐานถือว่าแข็งเกร็ง (ผนังเหนือฐานเป็นคานลึกตามแนวยาว) " + ("แรงในเข็มจากสมดุลของกลุ่มเข็ม" if fd["type"] == "piles" else "หน่วยแรงใต้ฐานกระจายเชิงเส้น ดินไม่รับแรงดึง"),
        "โปรแกรมเลือกความกว้าง ความหนา " + ("และตำแหน่งเข็ม " if fd["type"] == "piles" else "") + "ที่เล็กที่สุดที่ผ่านทุกรายการ เว้นแต่ป้อนค่าเอง",
        f"ช่องเปิดระหว่างผนังในแนวเดียวกันที่กว้างไม่เกิน {o['gap']:g} ม. ฐานวิ่งผ่านและออกแบบเป็นคาน มีเหล็กบนและล่าง",
        ("ขนาด ระยะ และน้ำหนักปลอดภัยของเข็มเป็นค่าที่ป้อนในหน้าต่าง Connections" if fd["type"] == "piles" else "หน่วยแรงแบกทานที่ยอมให้เป็นค่าที่ป้อน รวมน้ำหนักฐาน ไม่รวมดินถมบนฐาน"),
        "ไม่ได้ออกแบบ: การเลื่อนไถล การทรุดตัว ความแข็งของดิน เข็มรับแรงดึงและแรงถอน ผนังที่ชนกันมุมอื่นนอกจาก 90 องศา ฐานที่ชนกับฐานของเสาอื่น",
    ]


def add_wall_footing_pages(S, fd: dict | None) -> None:
    if not fd or not (fd["groups"] or fd["not_covered"]):
        return
    sched = []
    for g in fd["groups"]:
        rb = g["rebar"]
        sched.append([esc(g["name"]), f"{g['B']:.2f} × {g['t']:.2f}" if rb else "-", _at(rb["T"]) if rb else "-", (f"{rb['L']['n']}-{rb['L']['bar']}" + (f" / บน {rb['top']['n']}-{rb['top']['bar']}" if rb["top"] else "")) if rb else "-",
                      str(g["piles"]["n"]) if g["piles"] else "-", str(g["n"]), ratio(g["util"]) if g["util"] is not None else "-", _mark(g)])
    after = "".join(f'<p class="small ng">⚠ {esc(n["label"])}: {esc(n["reason"])}</p>' for n in fd["not_covered"][:12])
    after += "".join(f'<p class="small ng">⚠ {esc(g["name"])}: {esc(x.get("text_th") or x["text"])}</p>' for g in fd["groups"] if not g["rebar"] for x in g["flags"])
    S.table_pages("ฐานรากใต้ผนัง", "ตารางฐานรากใต้ผนัง", "Schedule of Footings under Walls",
                  f'<p class="lead">ฐานรากใต้ผนัง {fd["summary"]["n_footings"]} ฐาน จัดเป็น {len(fd["groups"])} แบบ ขนาดและเหล็กเสริมออกแบบโดยโปรแกรม</p>',
                  ["แบบ", "กว้าง × หนา (ม.)", "เหล็กขวางฐาน", "เหล็กตามยาว", "เข็ม (ต้น)", "จำนวน", "อัตราส่วน", "ผล"], sched, ["c", "c", "c", "c", "c", "c", "r", "c"],
                  after + "".join(f'<p class="small">• {t}</p>' for t in wall_footing_notes_th(fd)))
    for g in fd["groups"]:
        if g["rebar"]:
            _sheets(S, f"ฐานรากใต้ผนัง {g['name']}", f"รายการคำนวณออกแบบฐานรากใต้ผนัง {g['name']}", f"Footing under walls {g['name']} ({esc(fd['code_name'])})", wall_footing_sheet(g))
            S.page(f"ฐานรากใต้ผนัง {g['name']} (รูปขยาย)", f"รูปขยายเหล็กเสริมฐานรากใต้ผนัง {g['name']}", "Reinforcement detail of the footing under walls", wall_footing_detail(g), toc=False)


def wall_summary_rows(wd: dict | None, fd: dict | None) -> list[list[str]]:
    out = []
    for lab, d, size in (("ผนัง คสล.", wd, lambda g: f"{g['lw']:.2f}×{g['H']:.2f}×{g['t']:.2f} ม."), ("ฐานรากใต้ผนัง", fd, _size)):
        for g in (d or {}).get("groups", []):
            gv = f" ({esc(name_th(g['governing']))})" if g.get("governing") else ""
            out.append([f"{lab} {esc(g['name'])}{gv}", size(g) if g["rebar"] else "–", "", "", ratio(g["util"]) if g["util"] is not None else "–", _mark(g)])
    return out


__all__ = ["add_wall_pages", "add_wall_footing_pages", "wall_summary_rows", "name_th", "wall_notes_th", "wall_footing_notes_th"]
