"""Cold-formed lip channel (AISI S100-16) pages of the Thai calculation sheets: the member sheet of calcsheet.py and the
strength blocks shared with the purlin tool."""
from __future__ import annotations

import math

from .calcsheet import KG, KSC, bar, esc, f, ratio as fr, row, rows

LIMIT_TH = {"yielding": "การคราก", "local buckling": "การโก่งเดาะเฉพาะที่", "distortional buckling": "การโก่งเดาะบิดเบี้ยวของปีก (distortional)",
            "lateral-torsional buckling": "การโก่งเดาะทางข้าง (LTB)",
            "lateral-torsional buckling + local buckling": "การโก่งเดาะทางข้างร่วมกับเฉพาะที่",
            "flexural, minor axis": "การโก่งเดาะแกนรอง", "flexural, major axis": "การโก่งเดาะแกนหลัก",
            "flexural-torsional": "การโก่งเดาะดัดร่วมบิด"}
ksc = lambda v: v * KSC                 # noqa: E731


def limit_th(t: str) -> str:
    if t.startswith("tension flange on sheeting"):
        return "ปีกรับแรงดึงยึดกับแผ่นหลังคา " + t.split(", ")[-1]
    return LIMIT_TH.get(t, t)


def section_rows(c, name: str, Fy: float, E: float, mass: float):
    """Section block. ``c``: coldformed.LipC."""
    cm = 100.0
    return rows(
        row("หน้าตัดที่ใช้", "", esc(name), "", "in"),
        row("ความลึก × ปีก × ขอบ × หนา", "H×B×C×t", f"{c.h * 1000:g}×{c.b * 1000:g}×{c.c * 1000:g}×{c.t * 1000:g}", "มม."),
        row("รัศมีดัดโค้งภายใน (สมมติ R = t ให้พื้นที่ตรงกับตารางผู้ผลิต)", "R", f(c.r * 1000, 1), "มม.", "in"),
        row("ความกว้างแบนราบ เอว / ปีก / ขอบ", "h / w / d", f"{c.hw * 1000:.1f} / {c.w * 1000:.1f} / {c.d * 1000:.1f}", "มม."),
        row("พื้นที่หน้าตัด / น้ำหนัก", "A / w", f"{f(c.A * 1e4)} / {f(mass)}", "ซม.² / กก./ม."),
        row("โมเมนต์ความเฉื่อย แกนหลัก / แกนรอง", "Ix / Iy", f"{f(c.Ix * 1e8, 1)} / {f(c.Iy * 1e8, 1)}", "ซม.⁴"),
        row("โมดูลัสหน้าตัดเต็ม แกนหลัก / แกนรอง", "Sx / Sy", f"{f(c.Sx * 1e6, 1)} / {f(c.Sy_ * 1e6, 2)}", "ซม.³"),
        row("รัศมีไจเรชัน แกนหลัก / แกนรอง / เชิงขั้ว", "rx / ry / ro", f"{f(c.rx * cm)} / {f(c.ry * cm)} / {f(c.ro * cm)}", "ซม."),
        row("ค่าคงที่การบิด / การบิดโก่ง", "J / Cw", f"{f(c.J * 1e8, 3)} / {f(c.Cw * 1e12, 0)}", "ซม.⁴ / ซม.⁶"),
        row("กำลังที่จุดคราก / โมดูลัสยืดหยุ่น", "Fy / E", f"{f(ksc(Fy), 0)} / {f(ksc(E), 0)}", "กก./ซม.²", "in"))


def flexure_rows(m: dict, Mu: float, combo: str, ax: str = "แกนหลัก", sub: str = "x", kind: str = "fem"):
    r = [row(f"โมเมนต์ประลัย{ax} ({esc(combo)})", f"Mu{sub}", f(abs(Mu) * KG, 1), "กก.-ม.", kind)]
    if m.get("Lb") is not None and "R" not in m:
        r.append(row("ความยาวไม่มีค้ำยันของปีกรับแรงอัด / ตัวคูณโมเมนต์", "Lb / Cb", f"{m['Lb'] * 100:,.0f} / {m['Cb']:.2f}", "ซม."))
    if m.get("Fcre"):
        r.append(row("หน่วยแรงโก่งเดาะทางข้างยืดหยุ่น (F2.1.1)", "Fcre", f(ksc(m["Fcre"]), 0), "กก./ซม.²"))
    if m.get("Fn"):
        r.append(row("หน่วยแรงระบุ (F2.1)", "Fn", f(ksc(m["Fn"]), 0), "กก./ซม.²"))
    if m.get("Se"):
        r.append(row("โมดูลัสหน้าตัดประสิทธิผลที่ Fn (ภาคผนวก 1)", "Se", f(m["Se"] * 1e6, 1), "ซม.³"))
    if m.get("Mnl"):
        r.append(row("กำลังจากการโก่งเดาะเฉพาะที่ Mnl = Se Fn (F3)", "Mnl", f(m["Mnl"] * KG, 1), "กก.-ม."))
    if m.get("Fcrd"):
        r.append(row("หน่วยแรงโก่งเดาะบิดเบี้ยวของปีก (ภาคผนวก 2, kφ = 0)", "Fcrd", f(ksc(m["Fcrd"]), 0), "กก./ซม.²"))
    if m.get("Mnd"):
        r.append(row("กำลังจากการโก่งเดาะบิดเบี้ยว (F4)", "Mnd", f(m["Mnd"] * KG, 1), "กก.-ม."))
    ratio = abs(Mu) / m["phiMn"] if m["phiMn"] > 0 else math.inf
    r += [row(f"กำลังออกแบบ φMn = 0.90 Mn [{limit_th(m['limit'])}]", f"φMn{sub}", f(m["phiMn"] * KG, 1), "กก.-ม."),
          row(f"อัตราส่วน Mu / φMn {ax}", "", f(ratio), "", ok=ratio <= 1)]
    return r


def lipchannel_sheet(S, r: dict, e: dict, sec: dict, mat: dict) -> tuple[str, str]:
    """(page a, page b) of the governing member of a lip channel section."""
    from .coldformed import lipc
    from .sections import section_properties
    c = lipc(sec)
    Fy, E = float(mat.get("fy", 0)) * 1000, float(mat.get("E", 200000)) * 1000
    prm, ck = r["params"], {q["id"]: q for q in r["checks"]}
    ni, nj = S.nodes[e["i"]], S.nodes[e["j"]]
    where = f"{esc(e.get('label') or e['id'])} ({S.where(e['i'])} – {S.where(e['j'])}, z = {ni['z']:.2f} – {nj['z']:.2f} ม.)"
    L = float(prm["L"])
    a = [bar("1. หน้าตัดเหล็กขึ้นรูปเย็น / Cold-formed section"),
         section_rows(c, sec.get("name") or e["section"], Fy, E, section_properties(sec).A * 7850.0),
         bar("2. ชิ้นส่วนที่วิกฤตและความยาว"),
         rows(row("ชิ้นส่วนที่วิกฤตในกลุ่มหน้าตัดนี้", "", esc(e["id"]), "", "fem", note=where),
              row("ความยาวชิ้นส่วน (จากแบบจำลอง)", "L", f(L * 100, 0), "ซม.", "fem"),
              row("ตัวคูณความยาวประสิทธิผล แกนหลัก / แกนรอง", "Kx / Ky", f"{prm['Ky']:.2f} / {prm['Kz']:.2f}", "", "in"),
              row("ความยาวไม่มีค้ำยันด้านข้าง", "Lb", f((prm.get("Lb") or L) * 100, 0), "ซม.", "in"))]
    n = 3
    if "flexure_y" in ck:
        q = ck["flexure_y"]
        m = {**q["detail"], "phiMn": q["capacity"], "limit": q["name"].split("(", 1)[-1].rstrip(")")}
        a += [bar(f"{n}. โมเมนต์ดัดแกนหลัก (AISI S100-16 F2, F3, F4)"), rows(*flexure_rows(m, q["demand"], q["combo"]))]
        n += 1
    b = []
    if "flexure_z" in ck:
        q = ck["flexure_z"]
        b += [bar(f"{n}. โมเมนต์ดัดแกนรอง (AISI S100-16 F2, F3)"),
              rows(row(f"โมเมนต์ประลัยแกนรอง ({esc(q['combo'])})", "Muy", f(abs(q["demand"]) * KG, 1), "กก.-ม.", "fem"),
                   row("กำลังออกแบบ φMn = 0.90 Mn (ด้านที่กำลังน้อยกว่า)", "φMny", f(q["capacity"] * KG, 1), "กก.-ม."),
                   row("อัตราส่วน Muy / φMny", "", fr(q["ratio"]), "", ok=q["ratio"] <= 1))]
        n += 1
    ax = [k for k in ("compression", "tension") if k in ck]
    if ax:
        rr = []
        for k in ax:
            q, d = ck[k], ck[k].get("detail", {})
            if k == "compression":
                rr += [row(f"แรงอัดประลัย ({esc(q['combo'])})", "Pu", f(q["demand"] * KG, 0), "กก.", "fem"),
                       row("ความชะลูดสูงสุด", "KL/r", f(d["KL/r"], 1), "", ok=d["KL/r"] <= 200, note="ค่าแนะนำไม่เกิน 200"),
                       row("หน่วยแรงโก่งเดาะยืดหยุ่น / หน่วยแรงระบุ (E2)", "Fcre / Fn", f"{f(ksc(d['Fe']), 0)} / {f(ksc(d['Fcr']), 0)}", "กก./ซม.²"),
                       row("สัดส่วนพื้นที่ประสิทธิผล (E3)", "Ae/A", f(d["Ae/A"]), ""),
                       row("กำลังจากการโก่งเดาะบิดเบี้ยว (E4)", "Pnd", f(d["Pnd"] * KG, 0), "กก."),
                       row(f"กำลังออกแบบ φPn = 0.85 Pn [{limit_th(q['name'].split(', ', 1)[-1])}]", "φPn", f(q["capacity"] * KG, 0), "กก.")]
            else:
                rr += [row(f"แรงดึงประลัย ({esc(q['combo'])})", "Tu", f(q["demand"] * KG, 0), "กก.", "fem"),
                       row("กำลังออกแบบ φTn = 0.90 A Fy (D2)", "φTn", f(q["capacity"] * KG, 0), "กก.")]
            rr.append(row("อัตราส่วน", "", fr(q["ratio"]), "", ok=q["ratio"] <= 1))
        b += [bar(f"{n}. แรงตามแนวแกน (AISI S100-16 D2, E2 ถึง E4)"), rows(*rr)]
        n += 1
    rr = [row(f"แรงเฉือน{'เอว' if k == 'shear_z' else 'ปีก'} ({esc(ck[k]['combo'])}) / กำลัง φVn (φ = 0.95)", "Vu / φVn",
              f"{abs(ck[k]['demand']) * KG:,.0f} / {ck[k]['capacity'] * KG:,.0f}", "กก.", ok=ck[k]["ratio"] <= 1)
          for k in ("shear_z", "shear_y") if k in ck]
    if "bending_shear" in ck:
        q = ck["bending_shear"]
        rr.append(row(f"โมเมนต์ร่วมแรงเฉือน √((M/φMnlo)² + (V/φVn)²) ({esc(q['combo'])}) (H2)", "", fr(q["ratio"]), "≤ 1.00", ok=q["ratio"] <= 1))
    b += [bar(f"{n}. แรงเฉือน (AISI S100-16 G2, H2)"), rows(*rr)]
    n += 1
    if "interaction" in ck:
        q, d = ck["interaction"], ck["interaction"]["detail"]
        b += [bar(f"{n}. แรงตามแนวแกนร่วมกับโมเมนต์สองแกน (AISI S100-16 H1)"),
              rows(row(f"สัดส่วนที่จุดวิกฤต ({esc(q['combo'])}, x = {q.get('x', 0):.2f} ม.)", "P/φPn", f(d["Pr/Pc"], 3), "", "fem"),
                   row("", "Mx/φMnx", f(d["Mry/Mcy"], 3), "", "fem"), row("", "My/φMny", f(d["Mrz/Mcz"], 3), "", "fem"),
                   row("ผลรวม", "", f(q["demand"], 3), "≤ 1.00", ok=q["demand"] <= 1))]
    gov, ok = r["governing"], r["util"] <= 1
    b += [f'<div class="res {"" if ok else "bad"}">{"ใช้" if ok else "ไม่ผ่าน:"} {esc(sec.get("name") or e["section"])}'
          f'{" ได้" if ok else ""}  อัตราส่วนสูงสุด {fr(r["util"])} ({esc(gov["name"])}, {esc(gov["combo"])})</div>',
          '<p class="small">• ใช้ AISI S100-16 (LRFD) วิธีความกว้างประสิทธิผล ไม่ได้ตรวจการยับของเอวที่จุดรองรับ (web crippling) '
          'แรงบิดจากน้ำหนักที่ไม่ผ่านศูนย์กลางแรงเฉือน รูเจาะ และรอยต่อ</p>']
    return "".join(a), "".join(b)
