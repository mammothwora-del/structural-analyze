"""Thai calculation sheet report: spreadsheet-style pages (header block, grey section bars, "item | symbol | = | value |
unit | ✓" rows, yellow input cells), returned as one self-contained HTML document that the browser prints to PDF.

Every number comes from the analysis and design modules at the time of the request. Inputs and assumptions are marked
(yellow cells, "(สมมติ)"), values from the FEM are green, values worked out on the page are black.
"""
from __future__ import annotations

import base64
import datetime
import html
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from .analysis import analyze
from .generator import TH_WIND, low_wind_factor
from .sections import MATERIALS, member_section, section_properties

KG = 101.97162           # kg per kN
KSC = 1 / 98.0665        # ksc per kN/m²
FONTS = Path(__file__).with_name("fonts")
ROWS_PER_PAGE = 30


class CalcSheetError(ValueError):
    pass


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def f(v, d=2) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "–"
    v = round(float(v), d) + 0.0      # no "-0"
    return f"{v:,.{d}f}"


def ratio(v) -> str:
    """Demand / capacity to two decimals; a ratio just over the limit never prints as the limit itself."""
    t = f(v)
    return ">1.00" if v is not None and v > 1 and t == "1.00" else t


TH_TERMS = [
    ("Flexural buckling, major axis", "การโก่งเดาะแบบดัด แกนหลัก"), ("Flexural buckling, minor axis", "การโก่งเดาะแบบดัด แกนรอง"),
    ("Torsional-flexural buckling", "การโก่งเดาะแบบดัด-บิด"), ("Torsional buckling", "การโก่งเดาะแบบบิด"),
    ("Buckling interaction (Annex B)", "การโก่งเดาะร่วมกับโมเมนต์ (Annex B)"),
    ("Buckling interaction", "การโก่งเดาะร่วมกับโมเมนต์"), ("Compression resistance", "กำลังอัดของหน้าตัด"),
    ("Cross-section: bending + axial + shear", "หน้าตัด: โมเมนต์ร่วมกับแรงตามแกนและแรงเฉือน"),
    ("Biaxial bending with LTB (axial tension neglected)", "โมเมนต์ 2 แกนร่วมกับการโก่งเดาะทางข้าง (ไม่คิดแรงดึงช่วย)"),
    ("Biaxial bending with LTB", "โมเมนต์ 2 แกนร่วมกับการโก่งเดาะทางข้าง"),
    ("Axial + bending interaction with shear and torsion", "แรงตามแกน โมเมนต์ แรงเฉือน และแรงบิดร่วมกัน H3-6"),
    ("Lateral-torsional buckling", "การโก่งเดาะทางข้าง"),
    ("lateral-torsional buckling", "การโก่งเดาะทางข้าง"), ("local buckling", "การโก่งเฉพาะที่"), ("yielding", "การคราก"),
    ("flexural-torsional", "การโก่งเดาะแบบดัด-บิด"), ("flexural, minor axis", "แกนรอง"), ("flexural, major axis", "แกนหลัก"),
    ("Axial + biaxial bending (P-M, load contour)", "แรงอัดร่วมกับโมเมนต์ 2 แกน (P-M)"),
    ("Axial + bending interaction", "ปฏิสัมพันธ์แรงตามแกน-โมเมนต์ H1"), ("Major-axis bending", "โมเมนต์แกนหลัก"),
    ("Minor-axis bending", "โมเมนต์แกนรอง"), ("Compression", "แรงอัด"), ("Tension", "แรงดึง"), ("Shear", "แรงเฉือน"),
    ("Flexure", "โมเมนต์ดัด"), ("Bending", "โมเมนต์ดัด"), ("Torsion", "แรงบิด"), ("ties, 2 legs", "เหล็กปลอก 2 ขา"),
    ("stirrups", "เหล็กปลอก"), ("Slenderness", "ความชะลูด"), ("distortional buckling", "การโก่งเดาะบิดเบี้ยวของปีก"),
]


def th(t: str) -> str:
    for a, b in TH_TERMS:
        t = t.replace(a, b)
    return t


ROLE_TH = {"column": "เสา", "beam": "คาน", "main": "คานหลัก", "secondary": "คานซอย", "purlin": "แป", "eave": "คานขอบ",
           "girt": "แปผนัง", "rafter": "จันทัน", "chord": "คอร์ดโครงถัก", "web": "ท่อนค้ำโครงถัก", "brace": "ค้ำยัน",
           "tie": "เหล็กยึด", "roof brace": "ค้ำยันหลังคา", "wall brace": "ค้ำยันผนัง", "vertical brace": "ค้ำยันแนวดิ่ง",
           "truss": "โครงถัก", "rib": "ซี่โครง", "ring": "วงแหวน", "arch": "โค้ง", "diagonal": "ค้ำทแยง"}


def member_name(e: dict) -> str:
    if e.get("group", "").startswith("LT-"):
        line = e["group"][3:]
        return f"{'คอร์ด' if e.get('role') == 'chord' else 'ท่อนค้ำ'}โครงถักแนว {line}"
    return ROLE_TH.get(e.get("role") or "", ROLE_TH.get(e.get("type") or "", e.get("type") or "ชิ้นส่วน"))


# ------------------------------------------------------------------------------------------------ page parts
def bar(t):
    return f'<div class="bar">{t}</div>'


def row(label, sym, val, unit="", kind="calc", ok=None, note=""):
    cls = {"in": "in", "fem": "fem"}.get(kind, "calc")
    mark = '<span class="ok">✓</span>' if ok is True else ('<span class="ng">✗</span>' if ok is False else "")
    out = (f'<tr><td class="lab">{label}</td><td class="sym">{sym}</td><td class="eq">{"=" if (sym or val != "") else ""}</td>'
           f'<td class="val {cls}">{val}</td><td class="unit">{unit}</td><td class="mk">{mark}</td></tr>')
    if note:
        out += f'<tr><td colspan="6" class="note">{note}</td></tr>'
    return out


def rows(*r):
    return '<table class="calc">' + "".join(r) + "</table>"


def mark(ok: bool) -> str:
    return '<span class="ok">✓</span>' if ok else '<span class="ng">✗</span>'


def grid_table(header, body_rows, align=None):
    align = align or ["l"] * len(header)
    h = "".join(f"<th>{c}</th>" for c in header)
    b = "".join("<tr>" + "".join(f'<td class="{a}">{c}</td>' for c, a in zip(r, align)) + "</tr>" for r in body_rows)
    return f'<table class="grid"><tr>{h}</tr>{b}</table>'


@lru_cache(maxsize=2)
def _font_b64(name: str) -> str:
    return base64.b64encode((FONTS / name).read_bytes()).decode()


# ------------------------------------------------------------------------------------------------ the report
class Sheet:
    def __init__(self, model: dict, info: dict):
        self.m = model
        self.info = info
        self.pages: list[tuple[str, str, str, str, bool]] = []
        self.nodes = {n["id"]: n for n in model["nodes"]}
        self.els = {e["id"]: e for e in model["elements"]}
        g = model.get("grid") or {}
        self.gx = {round(float(x["pos"]), 6): x["name"] for x in g.get("x", [])}
        self.gy = {round(float(y["pos"]), 6): y["name"] for y in g.get("y", [])}
        self.mats = {**MATERIALS, **(model.get("materials") or {})}
        self.steel_code = "EIT"

    def page(self, desc, t1, t2, body, toc=True):
        self.pages.append((desc, t1, t2, body, toc))

    def table_pages(self, desc, t1, t2, intro, header, body_rows, align=None, after="", per=ROWS_PER_PAGE):
        chunks = [body_rows[i:i + per] for i in range(0, max(len(body_rows), 1), per)] or [[]]
        for k, ch in enumerate(chunks):
            last = k == len(chunks) - 1
            self.page(desc + (" (ต่อ)" if k else ""), t1 + (" (ต่อ)" if k else ""), t2,
                      (intro if k == 0 else "") + grid_table(header, ch, align) + (after if last else ""), toc=k == 0)

    def where(self, nid):
        n = self.nodes[nid]
        gx, gy = self.gx.get(round(n["x"], 6)), self.gy.get(round(n["y"], 6))
        if gx and gy:
            return f"{gx}/{gy}"
        if gx or gy:
            return f"{gx or 'x = %.2f' % n['x']}, {gy or 'y = %.2f' % n['y']}"
        return f"{nid} ({n['x']:.2f}, {n['y']:.2f})"

    # ---------------------------------------------------------------- drawing of the model
    def svg(self) -> str:
        m, nodes = self.m, self.nodes
        az, el = math.radians(-58), math.radians(24)

        def pr(x, y, z):
            u = x * math.cos(az) - y * math.sin(az)
            v = (x * math.sin(az) + y * math.cos(az)) * math.sin(el) + z * math.cos(el)
            return u, -v
        pts = [pr(n["x"], n["y"], n["z"]) for n in m["nodes"]] + [pr(n["x"], n["y"], 0.0) for n in m["nodes"]]
        if not pts:
            return ""
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        size = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
        pad = 0.12 * size
        x0, y0 = min(xs) - pad, min(ys) - pad
        W, H = max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad
        k = size / 30.0                          # drawing scale for line widths and text
        out = []
        for s in m.get("slabs") or []:
            c = [nodes[n] for n in s.get("corners", []) if n in nodes]
            if len(c) >= 3:
                p = " ".join(f"{a:.3f},{b:.3f}" for a, b in (pr(n["x"], n["y"], n["z"]) for n in c))
                out.append(f'<polygon points="{p}" fill="#cfe8cf" fill-opacity="0.35" stroke="none"/>')
        order = []
        for e in m["elements"]:
            a, b = nodes.get(e["i"]), nodes.get(e["j"])
            if not a or not b:
                continue
            if e.get("group"):
                c, lw, z = "#e8590c", 0.16, 3
            elif e["type"] == "column":
                c, lw, z = "#d62728", 0.16, 2
            elif e["type"] == "brace":
                c, lw, z = "#2b9348", 0.05, 0
            elif e["type"] == "truss":
                c, lw, z = "#1f4e9c", 0.07, 1
            else:
                c, lw, z = "#555555" if e.get("role") in ("main", "secondary", "beam", None) else "#8a8a8a", 0.08, 1
            p, q = pr(a["x"], a["y"], a["z"]), pr(b["x"], b["y"], b["z"])
            order.append((z, f'<line x1="{p[0]:.3f}" y1="{p[1]:.3f}" x2="{q[0]:.3f}" y2="{q[1]:.3f}" stroke="{c}" '
                             f'stroke-width="{lw * k:.3f}" stroke-linecap="round"/>'))
        out += [o for _, o in sorted(order, key=lambda t: t[0])]
        for s in m.get("supports", []):
            n = nodes.get(s["node"])
            if n and not s.get("lateral"):
                p = pr(n["x"], n["y"], n["z"])
                out.append(f'<rect x="{p[0] - 0.25 * k:.3f}" y="{p[1] - 0.12 * k:.3f}" width="{0.5 * k:.3f}" height="{0.24 * k:.3f}" fill="#555"/>')
        g = m.get("grid") or {}
        gxs, gys = g.get("x", []), g.get("y", [])
        if gxs and gys:
            ylo, yhi = min(v["pos"] for v in gys), max(v["pos"] for v in gys)
            xlo, xhi = min(v["pos"] for v in gxs), max(v["pos"] for v in gxs)
            off = 0.06 * size

            def bubble(t, x, y):
                p = pr(x, y, 0.0)
                return (f'<circle cx="{p[0]:.3f}" cy="{p[1]:.3f}" r="{0.45 * k:.3f}" fill="white" stroke="#333" stroke-width="{0.04 * k:.3f}"/>'
                        f'<text x="{p[0]:.3f}" y="{p[1] + 0.2 * k:.3f}" font-size="{0.6 * k:.3f}" text-anchor="middle">{esc(t)}</text>')
            for v in gxs:
                p, q = pr(v["pos"], ylo - off / 2, 0), pr(v["pos"], yhi + off / 2, 0)
                out.append(f'<line x1="{p[0]:.3f}" y1="{p[1]:.3f}" x2="{q[0]:.3f}" y2="{q[1]:.3f}" stroke="#999" stroke-width="{0.03 * k:.3f}" stroke-dasharray="{0.3 * k:.3f} {0.2 * k:.3f}"/>')
                out.append(bubble(v["name"], v["pos"], ylo - off))
            for v in gys:
                p, q = pr(xlo - off / 2, v["pos"], 0), pr(xhi + off / 2, v["pos"], 0)
                out.append(f'<line x1="{p[0]:.3f}" y1="{p[1]:.3f}" x2="{q[0]:.3f}" y2="{q[1]:.3f}" stroke="#999" stroke-width="{0.03 * k:.3f}" stroke-dasharray="{0.3 * k:.3f} {0.2 * k:.3f}"/>')
                out.append(bubble(v["name"], xlo - off, v["pos"]))
        kinds = {("column" if e["type"] == "column" else "group" if e.get("group") else e["type"]) for e in m["elements"]}
        leg = [(c, t) for key, c, t in (("column", "#d62728", "เสา"), ("beam", "#555555", "คาน / แป"), ("truss", "#1f4e9c", "โครงถัก"),
                                        ("group", "#e8590c", "โครงถักแนวยาว"), ("brace", "#2b9348", "ค้ำยัน")) if key in kinds]
        kl = 1.6 * k
        lx, ly = x0 + 0.3 * kl, y0 + 0.8 * kl
        for i, (c, t) in enumerate(leg):
            out.append(f'<line x1="{lx:.3f}" y1="{ly + i * 0.8 * kl:.3f}" x2="{lx + 1.2 * kl:.3f}" y2="{ly + i * 0.8 * kl:.3f}" stroke="{c}" stroke-width="{0.15 * kl:.3f}"/>'
                       f'<text x="{lx + 1.5 * kl:.3f}" y="{ly + i * 0.8 * kl + 0.2 * kl:.3f}" font-size="{0.55 * kl:.3f}">{t}</text>')
        return (f'<svg class="model" viewBox="{x0:.3f} {y0:.3f} {W:.3f} {H:.3f}" xmlns="http://www.w3.org/2000/svg" '
                f'font-family="Sarabun">{"".join(out)}</svg>')

    # ---------------------------------------------------------------- steel member sheet
    def steel_sheet(self, r):
        from .steel_design import design_section, geometry
        e = self.els[r["id"]]
        sec = member_section(self.m, e)
        mat = self.mats.get(sec.get("material", ""), {})
        if sec.get("shape") == "lipchannel":
            from .calcsheet_coldformed import lipchannel_sheet
            return lipchannel_sheet(self, r, e, sec, mat)
        prm = r["params"]
        E_ksc, fy_ksc = float(mat.get("E", 200000)) * 1000 * KSC, float(prm.get("fy") or mat.get("fy", 0)) * 1000 * KSC
        g = geometry(design_section(sec, self.steel_code))
        ck = {c["id"]: c for c in r["checks"]}
        L = float(prm["L"])
        ni, nj = self.nodes[e["i"]], self.nodes[e["j"]]
        where = f"{esc(e.get('label') or e['id'])} ({self.where(e['i'])} – {self.where(e['j'])}, z = {ni['z']:.2f} – {nj['z']:.2f} ม.)"
        cm = 100.0
        if g.shape in ("I", "H", "channel"):
            dims = [row("ความลึก", "d", f(g.h * cm), "ซม."), row("ความกว้างปีก", "bf", f(g.b * cm), "ซม."),
                    row("ความหนาเอว", "tw", f(g.tw * cm), "ซม."), row("ความหนาปีก", "tf", f(g.tf * cm), "ซม.")]
        elif g.shape in ("pipe",):
            dims = [row("เส้นผ่านศูนย์กลางภายนอก", "D", f(g.h * cm), "ซม."), row("ความหนา", "t", f(g.t * cm), "ซม.")]
        else:
            dims = [row("ขนาด", "b × h", f"{f(g.b * cm, 1)} × {f(g.h * cm, 1)}", "ซม."),
                    row("ความหนา", "t", f((g.t or g.tw or g.tf) * cm), "ซม.")]
        part_a = [bar("1. หน้าตัด / Section"),
                  rows(row("หน้าตัดที่ใช้", "", esc(sec.get("name") or e["section"]), "", "in"),
                       row("ชิ้นส่วนที่วิกฤตในกลุ่มหน้าตัดนี้", "", esc(e["id"]), "", "fem", note=where),
                       *dims,
                       row("พื้นที่หน้าตัด", "A", f(g.A * 1e4), "ตร.ซม."),
                       row("น้ำหนัก", "w", f(geometry(sec).A * float(mat.get("density", 77.0)) * KG), "กก./ม."),
                       row("รัศมีไจเรชัน แกนหลัก / แกนรอง", "rx / ry", f"{f(g.ry * cm)} / {f(g.rz * cm)}", "ซม."),
                       row("โมดูลัสหน้าตัดยืดหยุ่น แกนหลัก / แกนรอง", "Sx / Sy", f"{f(g.Sy * 1e6, 1)} / {f(g.Sz * 1e6, 1)}", "ลบ.ซม."),
                       row("โมดูลัสหน้าตัดพลาสติก แกนหลัก / แกนรอง", "Zx / Zy", f"{f(g.Zy * 1e6, 1)} / {f(g.Zz * 1e6, 1)}", "ลบ.ซม."),
                       row("กำลังที่จุดคราก / โมดูลัสยืดหยุ่น", "Fy / E", f"{f(fy_ksc, 0)} / {f(E_ksc, 0)}", "กก./ตร.ซม.", "in")),
                  bar("2. ความยาวและตัวคูณความยาวประสิทธิผล / Length"),
                  rows(row("ความยาวชิ้นส่วน (จากแบบจำลอง)", "L", f(L * 100, 0), "ซม.", "fem"),
                       row("ตัวคูณความยาวประสิทธิผล แกนหลัก / แกนรอง", "Kx / Ky", f"{prm['Ky']:.2f} / {prm['Kz']:.2f}", "", "in",
                           note=("K = 1.0 เป็นค่าตั้งต้น (ปลายถูกยึดไม่ให้เซ) ผู้ออกแบบแก้ได้ในค่าออกแบบของชิ้นส่วน"
                                 if not (e.get("design") or {}).get("Ky") and not (e.get("design") or {}).get("Kz")
                                 else "ค่าที่กำหนดในค่าออกแบบของชิ้นส่วน")),
                       row("ความยาวไม่มีค้ำยันด้านข้าง", "Lb", f((prm.get("Lb") or L) * 100, 0), "ซม.", "in"))]
        part_b = []
        if self.steel_code == "EC3":
            groups = [("กำลังรับแรงตามแนวแกน / Axial", ("compression", "buckling", "tension")),
                      ("กำลังรับโมเมนต์ดัด / Bending", ("bending_y", "bending_z", "ltb")),
                      ("กำลังรับแรงเฉือน / Shear", ("shear_z", "shear_y"))]
            done = {i for _, ids in groups for i in ids}
            groups.append(("แรงร่วมและรายการอื่น / Combined", tuple(i for i in ck if i not in done)))
            n = 3
            for title, ids in groups:
                cs = [ck[i] for i in ids if i in ck]
                if cs:
                    (part_a if n == 3 else part_b).append(bar(f"{n}. {title} (EN 1993-1-1)") + rows(*[self._generic_check(c) for c in cs]))
                    n += 1
            part_b.append('<p class="small">ค่าที่ต้องการ / กำลังออกแบบ (γM0 = γM1 = 1.00) ข้อกำหนดในวงเล็บเหลี่ยมเป็นข้อของ EN 1993-1-1 '
                          'แกน y = แกนหลัก แกน z = แกนรอง</p>')
            part_b.append(self._steel_result(r, sec))
            return "".join(part_a), "".join(part_b)
        n = 3
        tgt = part_a
        if "compression" in ck:
            c = ck["compression"]
            d = c.get("detail", {})
            klr = d.get("KL/r")
            r_ = [row(f"แรงอัดประลัยสูงสุด ({esc(c['combo'])})", "Pu", f(abs(c["demand"]) * KG, 0), "กก.", "fem")]
            twist = "torsional" in c["name"]                          # E4: Fe does not come from KL/r
            if klr is not None:
                r_ += [row("ความชะลูดมากที่สุดของสองแกน", "KL/r", f(klr, 1), "",
                           note="AISC E2 แนะนำไม่เกิน 200" + (" (เกินค่าแนะนำ)" if klr > 200 else ""))]
            if d.get("Fe"):
                r_ += [row("หน่วยแรงวิกฤตยืดหยุ่น " + ("Fe จากการโก่งเดาะแบบบิดหรือดัด-บิด (E4)" if twist else "Fe = π²E / (KL/r)² (E3-4)"),
                           "Fe", f(d["Fe"] * KSC, 0), "กก./ตร.ซม.")]
            if d.get("Fcr") and d.get("Fe"):
                fyfe = fy_ksc / (d["Fe"] * KSC)
                form = "≤ 2.25  →  Fcr = 0.658^(Fy/Fe) Fy" if fyfe <= 2.25 else "> 2.25  →  Fcr = 0.877 Fe"
                r_ += [row(f"Fy/Fe = {fyfe:.2f} {form}", "Fcr", f(d["Fcr"] * KSC, 0), "กก./ตร.ซม.")]
            if "Ae/A" in d:
                r_ += [row("สัดส่วนพื้นที่ประสิทธิผล (ชิ้นส่วนบาง, E7)", "Ae/A", f(d["Ae/A"]), "")]
            r_ += [row(f"กำลังรับแรงอัดออกแบบ φPn = 0.90 Fcr Ae [AISC {esc(c['clause'])}]", "φPn", f(c["capacity"] * KG, 0), "กก."),
                   row("อัตราส่วน Pu / φPn", "", ratio(c["ratio"]), "", ok=c["ratio"] <= 1)]
            tgt += [bar(f"{n}. กำลังรับแรงอัด / Compression (AISC 360-16 บท E)"), rows(*r_)]
            n += 1
        if "tension" in ck:
            c = ck["tension"]
            tgt += [bar(f"{n}. กำลังรับแรงดึง / Tension (AISC 360-16 บท D)"),
                    rows(row(f"แรงดึงประลัยสูงสุด ({esc(c['combo'])})", "Tu", f(abs(c["demand"]) * KG, 0), "กก.", "fem"),
                         row("กำลังรับแรงดึงออกแบบ φTn = 0.90 Fy Ag", "φTn", f(c["capacity"] * KG, 0), "กก."),
                         row("อัตราส่วน Tu / φTn", "", ratio(c["ratio"]), "", ok=c["ratio"] <= 1))]
            n += 1
        tgt = part_b
        fl = [k for k in ("flexure_y", "flexure_z") if k in ck]
        if fl:
            r_ = []
            for k in fl:
                c = ck[k]
                d = c.get("detail", {})
                ax, s_ = ("แกนหลัก", "x") if k == "flexure_y" else ("แกนรอง", "y")
                r_ += [row(f"โมเมนต์ประลัย{ax} ({esc(c['combo'])})", f"Mu{s_}", f(abs(c["demand"]) * KG, 0), "กก.-ม.", "fem")]
                if d.get("Mp"):
                    r_ += [row("โมเมนต์พลาสติก Mp = Fy Z", "Mp", f(d["Mp"] * KG, 0), "กก.-ม.")]
                if d.get("Lp") and d.get("Lr"):
                    r_ += [row("ระยะ Lp / Lr" + (" (F7-12, F7-13)" if g.shape == "box" else " (F2-5, F2-6)"), "Lp / Lr", f"{d['Lp'] * 100:,.0f} / {d['Lr'] * 100:,.0f}", "ซม.")]
                if d.get("Cb"):
                    r_ += [row("ตัวคูณโมเมนต์ไม่สม่ำเสมอ (จากแผนภาพโมเมนต์)", "Cb", f(d["Cb"]), "", "fem")]
                mode = th(c["name"].split("(")[-1].rstrip(")")) if "(" in c["name"] else ""
                r_ += [row(f"กำลังรับโมเมนต์ออกแบบ{ax} φMn = 0.90 Mn" + (f" [{mode}]" if mode else ""), "φMn", f(c["capacity"] * KG, 0), "กก.-ม."),
                       row(f"อัตราส่วน Mu / φMn {ax}", "", ratio(c["ratio"]), "", ok=c["ratio"] <= 1)]
            tgt += [bar(f"{n}. กำลังรับโมเมนต์ดัด / Flexure (AISC 360-16 บท F)"), rows(*r_)]
            n += 1
        sh = [k for k in ("shear_z", "shear_y") if k in ck]
        if sh:
            r_ = [row(f"แรงเฉือน {esc(ck[k]['name'].split()[-1])} ({esc(ck[k]['combo'])}) / กำลัง φVn [AISC {esc(ck[k]['clause'])}]",
                      "Vu / φVn", f"{abs(ck[k]['demand']) * KG:,.0f} / {ck[k]['capacity'] * KG:,.0f}", "กก.", ok=ck[k]["ratio"] <= 1)
                  for k in sh]
            tgt += [bar(f"{n}. กำลังรับแรงเฉือน / Shear (AISC 360-16 บท G)"), rows(*r_)]
            n += 1
        if "interaction" in ck:
            c = ck["interaction"]
            d = c.get("detail", {})
            pr_ = d.get("Pr/Pc", 0.0)
            vt = d.get("Vr/Vc + Tr/Tc")
            tgt += [bar(f"{n}. แรงตามแนวแกนร่วมกับโมเมนต์ดัด / Combined forces (AISC 360-16 {'H3.2' if vt is not None else 'H1'})"),
                    rows(row(f"สัดส่วนที่จุดวิกฤต ({esc(c['combo'])}, x = {c.get('x', 0):.2f} ม.)", "Pr/Pc", f(pr_, 3), "", "fem"),
                         row("", "Mrx/Mcx", f(d.get("Mry/Mcy", 0.0), 3), "", "fem"),
                         row("", "Mry/Mcy", f(d.get("Mrz/Mcz", 0.0), 3), "", "fem"),
                         *([row("แรงเฉือนและแรงบิด", "Vr/Vc + Tr/Tc", f(vt, 3), "", "fem")] if vt is not None else []),
                         row("H3-6: Pr/Pc + Mrx/Mcx + Mry/Mcy + (Vr/Vc + Tr/Tc)²" if vt is not None else
                             "Pr/Pc ≥ 0.2 → H1-1a: Pr/Pc + 8/9 (Mrx/Mcx + Mry/Mcy)" if pr_ >= 0.2 else
                             "Pr/Pc < 0.2 → H1-1b: Pr/(2Pc) + (Mrx/Mcx + Mry/Mcy)", "U", f(c["demand"], 3), "≤ 1.00", ok=c["demand"] <= 1))]
            n += 1
        others = [c for c in r["checks"] if c["id"] not in ("compression", "tension", "flexure_y", "flexure_z", "shear_y", "shear_z", "interaction")]
        if others:
            tgt += [bar(f"{n}. รายการตรวจอื่น"), rows(*[self._generic_check(c) for c in others])]
        tgt += [self._steel_result(r, sec)]
        return "".join(part_a), "".join(part_b)

    @staticmethod
    def _steel_result(r, sec):
        gov = r["governing"]
        ok = r["util"] <= 1
        out = (f'<div class="res {"" if ok else "bad"}">{"ใช้" if ok else "ไม่ผ่าน:"} {esc(sec.get("name") or r["section"])}'
               f'{" ได้" if ok else ""}  อัตราส่วนสูงสุด {ratio(r["util"])} ({esc(th(gov["name"]))}, {esc(gov["combo"])})</div>')
        if r.get("notes"):
            out += f'<p class="small">หมายเหตุจากโปรแกรม: {esc(" ".join(r["notes"]))}</p>'
        return out

    @staticmethod
    def _generic_check(c):
        unit, k, dd = {"force": ("กก.", KG, 0), "moment": ("กก.-ม.", KG, 0)}.get(c.get("unit"), ("", 1.0, 3))
        return row(f"{esc(th(c['name']))} ({esc(c.get('combo', ''))}) [{esc(c.get('clause', ''))}]", "",
                   f"{abs(c['demand']) * k:,.{dd}f} / {c['capacity'] * k:,.{dd}f}", unit, ok=c["ratio"] <= 1,
                   note=f"อัตราส่วน {ratio(c['ratio'])}" + ("; " + "; ".join(f"{esc(a)} = {f(b, 3) if isinstance(b, (int, float)) else esc(b)}"
                                                                     for a, b in (c.get("detail") or {}).items()) if c.get("detail") else ""))

    def rc_sheet(self, r):
        e = self.els[r["id"]]
        sec = member_section(self.m, e)
        prm = r.get("params", {})
        ni, nj = self.nodes[e["i"]], self.nodes[e["j"]]
        body = [bar("1. หน้าตัดและวัสดุ"),
                rows(row("หน้าตัดที่ใช้", "", esc(sec.get("name") or e["section"]), "", "in"),
                     row("ชิ้นส่วนที่วิกฤตในกลุ่มหน้าตัดนี้", "", esc(e["id"]), "", "fem",
                         note=f"{esc(e.get('label') or '')} ({self.where(e['i'])} – {self.where(e['j'])}, z = {ni['z']:.2f} – {nj['z']:.2f} ม.)"),
                     row("ขนาด b × h", "", f"{f(sec.get('b', 0) * 100, 0)} × {f(sec.get('h', 0) * 100, 0)}", "ซม."),
                     *( [row("กำลังอัดคอนกรีต", "f'c", f(prm["fc_ksc"], 0), "กก./ตร.ซม.", "in")] if "fc_ksc" in prm else []),
                     *( [row("กำลังครากเหล็กเสริมหลัก / เหล็กปลอก", "fy / fyt", f"{f(prm['fy_ksc'], 0)} / {f(prm.get('fyt_ksc', 0), 0)}", "กก./ตร.ซม.", "in")]
                        if "fy_ksc" in prm else []),
                     row("ความยาวชิ้นส่วน", "L", f(float(prm.get("L", 0)) * 100, 0), "ซม.", "fem")),
                bar("2. รายการตรวจ (ค่าประลัย / กำลังออกแบบ)"),
                rows(*[self._generic_check(c) for c in r["checks"]])]
        ok = r["util"] <= 1
        body.append(f'<div class="res {"" if ok else "bad"}">{"ใช้" if ok else "ไม่ผ่าน:"} {esc(sec.get("name") or e["section"])}{" ได้" if ok else ""}'
                    f'  อัตราส่วนสูงสุด {ratio(r["util"])} ({esc(th(r["governing"]["name"]))})</div>')
        if r.get("notes"):
            body.append(f'<p class="small">หมายเหตุจากโปรแกรม: {esc(" ".join(r["notes"]))}</p>')
        return "".join(body)

    # ---------------------------------------------------------------- html
    def header(self, desc):
        i = self.info
        return (f'<div class="hdr"><table><tr><td class="hl">Project :</td><td class="hv">{esc(i["project"])}</td>'
                f'<td class="hl">Engineering Design :</td><td class="hv c">{esc(i["engineer"])}</td></tr>'
                f'<tr><td class="hl">Owner :</td><td class="hv">{esc(i["owner"])}</td><td class="hl">Design Description :</td>'
                f'<td class="hv c blue">{esc(desc)}</td></tr>'
                f'<tr><td class="hl">Location :</td><td class="hv">{esc(i["location"])}</td><td class="hl">Date :</td>'
                f'<td class="hv c">{esc(i["date"])}</td></tr></table></div>')

    def html(self, cover_rows) -> str:
        i = self.info
        toc = [(p[1], k + 1) for k, p in enumerate(self.pages) if p[4]]
        toc_html = "".join(f'<tr><td>{n + 1}. {t}</td><td class="r">{pn}</td></tr>' for n, (t, pn) in enumerate(toc))
        info_rows = "".join(f'<tr><td class="il">{a} :</td><td class="iv in">{esc(b)}</td></tr>' if a else '<tr><td class="sp" colspan="2"></td></tr>'
                            for a, b in cover_rows)
        cover = (f'<section class="pg cover"><div class="ctitle"><div class="t1">รายการคำนวณออกแบบโครงสร้าง</div>'
                 f'<div class="t2">{esc(i["title"])}</div></div>{self.svg()}'
                 f'<div class="cap">แบบจำลอง 3 มิติจากโปรแกรม (ภาพประกอบ)</div><table class="info">{info_rows}</table>'
                 f'<table class="sign"><tr><td class="il">ออกแบบ คำนวณ และจัดทำรายการคำนวณโดย :</td><td class="iv in sm">{esc(i["engineer"])}</td>'
                 f'<td class="il">ทะเบียนเลขที่ :</td><td class="iv in sm2">{esc(i["license"])}</td></tr>'
                 f'<tr><td class="il">วันที่ :</td><td class="iv in sm">{esc(i["date"])}</td><td class="il">ฉบับ :</td>'
                 f'<td class="iv in sm2">{esc(i["revision"])}</td></tr></table></section>'
                 f'<section class="pg"><div class="tocb">สารบัญ</div><table class="toc"><tr><th class="l">หัวข้อรายการคำนวณ</th>'
                 f'<th class="r">หน้าที่</th></tr>{toc_html}</table></section>')
        body = "".join(f'<section class="pg">{self.header(d)}<div class="ttl"><div class="th">{t1}</div><div class="en">{t2}</div></div>'
                       f'{b}<div class="pno">PAGE : {k + 1}</div></section>' for k, (d, t1, t2, b, _) in enumerate(self.pages))
        css = CSS.replace("@@REG@@", _font_b64("Sarabun-Regular.ttf")).replace("@@BOLD@@", _font_b64("Sarabun-Bold.ttf"))
        return (f'<!doctype html><html lang="th"><head><meta charset="utf-8"><title>{esc(i["title"])} – รายการคำนวณ</title>'
                f'<style>{css}</style></head><body><div class="toolbar"><button onclick="window.print()">พิมพ์ / บันทึกเป็น PDF</button>'
                f'<span>ในหน้าพิมพ์ เลือก "Save as PDF" ขนาด A4 ขอบ "None" และเปิด "Background graphics"</span></div>{cover}{body}</body></html>')


def build_calcsheet(model: dict, info: dict | None = None, steel_code: str | None = None, rc_options: dict | None = None,
                    deflection: dict | None = None, sheets: str = "governing") -> str:
    """Return the calculation sheet report as one HTML document. ``sheets``: "governing" (a member sheet for the critical
    member of every section) or "none"."""
    if not model.get("elements"):
        raise CalcSheetError("The model has no members")
    info = dict(info or {})
    today = datetime.date.today().strftime("%d-%b-%y")
    title = info.get("title") or model.get("name") or "โครงสร้าง"
    I = {"title": title, "project": info.get("project") or title, "owner": info.get("owner") or "-", "location": info.get("location") or "-",
         "engineer": info.get("engineer") or "", "license": info.get("license") or "", "revision": info.get("revision") or "R0",
         "date": info.get("date") or today}
    S = Sheet(model, I)
    res = analyze(model)
    mats = S.mats
    kind = lambda e: mats.get(model["sections"].get(e["section"], {}).get("material", ""), {}).get("kind")  # noqa: E731
    has_steel = any(kind(e) == "steel" for e in model["elements"])
    has_conc = any(kind(e) == "concrete" for e in model["elements"])
    notes_err = []
    steel = rc = defl = None
    if has_steel:
        from .steel_design import steel_design
        try:
            steel = steel_design(model, steel_code or None, results=res)
            S.steel_code = steel["code"]
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบเหล็กไม่ได้: {exc}")
    if has_conc:
        from .rc_design import rc_design
        try:
            rc = rc_design(model, rc_options or {}, results=res)
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบ คสล. ไม่ได้: {exc}")
    fdn = None
    if any(sp.get("footing") for sp in model.get("supports", [])):
        from .footing_design import footing_design
        try:
            fdn = footing_design(model, None, res, rc)
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบฐานรากไม่ได้: {exc}")
    sdn = None
    if model.get("slabs") and has_conc:
        from .slab_design import slab_design
        try:
            sdn = slab_design(model, None, res)
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบพื้นไม่ได้: {exc}")
    stn = None
    if model.get("slabs") and has_conc:
        from .stair_design import find_stairs, stair_design
        if find_stairs(model):
            try:
                stn = stair_design(model, None, res)
            except (ValueError, KeyError) as exc:
                notes_err.append(f"ออกแบบบันไดไม่ได้: {exc}")
    wln = wfn = None
    if model.get("walls"):
        from .wall_design import wall_design
        from .wall_footing import wall_footing_design, wall_lines
        try:
            wln = wall_design(model, None, res)
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบผนังไม่ได้: {exc}")
        if wall_lines(model):
            try:
                wfn = wall_footing_design(model, None, res, wln)
            except (ValueError, KeyError) as exc:
                notes_err.append(f"ออกแบบฐานรากใต้ผนังไม่ได้: {exc}")
    eqd = None
    if rc or wln:
        from .ductile import ductile_design, wanted
        from .typical import with_eq_walls
        try:
            if wanted(model):
                eqd = ductile_design(model, None, res, {"rc": rc, "sdn": sdn, "wln": wln}, rc_options)
                wln = with_eq_walls(wln, eqd)
        except (ValueError, KeyError) as exc:
            notes_err.append(f"ออกแบบรายละเอียดต้านแผ่นดินไหวไม่ได้: {exc}")
    dopt = deflection or {}
    from .serviceability import deflection_checks
    try:
        defl = deflection_checks(model, res, dopt.get("limits") or None, dopt.get("wind_factor"))
    except (ValueError, KeyError) as exc:
        notes_err.append(f"ตรวจการแอ่นตัวไม่ได้: {exc}")

    # ---- governing member per section
    def governing(design):
        best = {}
        for r in (design or {}).get("members", {}).values():
            if r.get("util") is None or r["id"] not in S.els:
                continue
            s = S.els[r["id"]]["section"]
            if s not in best or r["util"] > best[s]["util"]:
                best[s] = r
        return best
    g_steel, g_rc = governing(steel), governing(rc)
    unit_of = {"force": ("กก.", KG, 0), "moment": ("กก.-ม.", KG, 0)}

    def srow(s, r):
        gv = r["governing"]
        u, k, dd = unit_of.get(gv.get("unit"), ("", 1.0, 2))
        e = S.els[r["id"]]
        return [f"{member_name(e)} {esc(s)} ({esc(th(gv['name'].split('(')[0].strip()))})", esc(model["sections"][s].get("name") or s),
                f"{abs(gv['demand']) * k:,.{dd}f} {u}", f"{gv['capacity'] * k:,.{dd}f} {u}", ratio(r["util"]), mark(r["util"] <= 1)]
    sum_rows = [srow(s, r) for s, r in sorted(g_steel.items(), key=lambda kv: -kv[1]["util"])]
    sum_rows += [srow(s, r) for s, r in sorted(g_rc.items(), key=lambda kv: -kv[1]["util"])]
    from .calcsheet_footing import add_footing_pages, footing_summary_rows
    sum_rows += footing_summary_rows(fdn)
    from .calcsheet_slab import add_slab_pages, slab_summary_rows
    sum_rows += slab_summary_rows(sdn)
    from .calcsheet_stair import add_stair_pages, stair_summary_rows
    sum_rows += stair_summary_rows(stn)
    from .calcsheet_wall import add_wall_footing_pages, add_wall_pages, wall_summary_rows
    sum_rows += wall_summary_rows(wln, wfn)
    dmax = {}
    if defl:
        for it in defl["items"]:
            el0 = S.els.get(it["elements"][0], {}) if it.get("elements") else {}
            if it["kind"] == "drift":
                key = "การเซของเสา"
            elif it["kind"] == "truss":
                key = (f"โครงถักแนว {el0['group'][3:]}" if str(el0.get("group", "")).startswith("LT-") else "โครงถัก")
            else:
                key = ("คานยื่น " if it["kind"] == "cantilever" else "") + ROLE_TH.get(it.get("role") or "", it.get("role") or "คาน")
            if key not in dmax or it["util"] > dmax[key]["util"]:
                dmax[key] = it
    for key, it in dmax.items():
        sum_rows.append([f"การแอ่นตัว: {esc(key)}", esc(it["limit"]), f"{it['delta'] * 1000:.1f} มม.", f"{it['allow'] * 1000:.1f} มม.",
                         ratio(it["util"]), mark(it["util"] <= 1)])
    n_chk = sum((d or {}).get("summary", {}).get("n_checked", 0) for d in (steel, rc))
    n_fail = sum((d or {}).get("summary", {}).get("fail", 0) for d in (steel, rc))
    n_nc = sum((d or {}).get("summary", {}).get("not_covered", 0) for d in (steel, rc))
    d_fail = (defl or {}).get("summary", {}).get("fail", 0)
    lead = f'<p class="lead">{esc(title)}: ตรวจชิ้นส่วน {n_chk:,} ชิ้น ผ่าน {n_chk - n_fail:,} ไม่ผ่าน {n_fail:,}'
    lead += (f" ตรวจไม่ได้ {n_nc:,}" if n_nc else "") + (f" การแอ่นตัวไม่ผ่าน {d_fail}" if d_fail else "")
    clean = not (n_fail or n_nc or d_fail or notes_err)
    for dsg, lab in ((fdn, "ฐานราก"), (sdn, "พื้น"), (stn, "บันได"), (wln, "ผนัง"), (wfn, "ฐานรากใต้ผนัง")):
        gs = (dsg or {}).get("groups", [])
        bad = [g["name"] for g in gs if g["status"] == "fail"]
        part = [g["name"] for g in gs if g["status"] not in ("ok", "fail")] + [
            n_.get("label", "") for n_ in (dsg or {}).get("not_covered", []) if isinstance(n_, dict)]
        lead += (f" {lab}ไม่ผ่าน {len(bad)} แบบ ({esc(', '.join(bad[:6]))}{' ...' if len(bad) > 6 else ''})" if bad else "")
        lead += f" {lab}ตรวจไม่ครบ {len(part)} แบบ" if part else ""
        clean = clean and not bad and not part
    lead += (" ทุกรายการที่ตรวจผ่าน" if clean else "") + "</p>"
    after = ('<p class="small">ค่าที่ต้องการ/ค่าที่รับได้ เป็นค่าของชิ้นส่วนที่วิกฤตในแต่ละกลุ่มหน้าตัด (แรงประลัย เทียบ กำลังออกแบบ) '
             'ไม่รวมการตรวจรอยต่อ แผ่นฐานเหล็ก และพุก (ตรวจในหน้าต่าง Connections ของโปรแกรม)'
             + (' ฐานรากแสดงอัตราส่วนสูงสุดของแต่ละแบบ รายละเอียดอยู่ในรายการคำนวณฐานราก' if fdn and fdn.get("groups") else ' ไม่มีฐานรากในแบบจำลอง')
             + '</p>'
             + "".join(f'<p class="small ng">{esc(t)}</p>' for t in notes_err))
    S.table_pages("สรุปผลการออกแบบ", "สรุปผลการออกแบบ", "Design Summary", lead,
                  ["รายการ", "ขนาด / เกณฑ์", "ค่าที่ต้องการ", "ค่าที่รับได้", "อัตราส่วน", "ผล"], sum_rows,
                  ["l", "l", "r", "r", "r", "c"], after, per=26)

    # ---- criteria
    used = {model["sections"][e["section"]].get("material") for e in model["elements"] if e["section"] in model["sections"]}
    crit = []
    k = 1
    for mid in sorted(x for x in used if x):
        mt = mats.get(mid, {})
        if mt.get("kind") == "steel":
            crit += [bar(f"{k}. เหล็กรูปพรรณ {esc(mid)}"),
                     rows(row("หน่วยแรงดึงที่จุดคราก (Yield stress)", "Fy", f(float(mt.get("fy", 0)) * 1000 * KSC, 0), "กก./ตร.ซม.", "in"),
                          row("โมดูลัสยืดหยุ่น (Modulus of elasticity)", "Es", f(float(mt.get("E", 0)) * 1000 * KSC, 0), "กก./ตร.ซม.", "in"),
                          row("หน่วยน้ำหนัก", "γs", f(float(mt.get("density", 0)) * KG, 0), "กก./ลบ.ม.", "in"))]
        elif mt.get("kind") == "concrete":
            fck = mt.get("fck") or mt.get("fc")
            crit += [bar(f"{k}. คอนกรีต {esc(mid)}"),
                     rows(*( [row("กำลังอัดคอนกรีต", "f'c", f(float(fck) * 1000 * KSC, 0), "กก./ตร.ซม.", "in")] if fck else []),
                          row("โมดูลัสยืดหยุ่น", "Ec", f(float(mt.get("E", 0)) * 1000 * KSC, 0), "กก./ตร.ซม.", "in"),
                          row("หน่วยน้ำหนัก", "γc", f(float(mt.get("density", 0)) * KG, 0), "กก./ลบ.ม.", "in"))]
        else:
            continue
        k += 1
    method = [row("การวิเคราะห์โครงสร้าง", "", "ไฟไนต์เอลิเมนต์ 3 มิติ เชิงเส้น", "", "txt",
                  note="ไม่รวมผลอันดับสอง ดูการโก่งเดาะและ P-Delta ได้ในโหมด Stability ของโปรแกรม")]
    if steel:
        method += [row("ออกแบบเหล็ก", "", esc(steel.get("code_name") or steel.get("code")), "", "txt"),
                   row("ตัวคูณความปลอดภัยของวัสดุ", "γM0 / γM1", "1.00 / 1.00", "", note="ค่าแนะนำของ EN 1993-1-1 6.1 ตรวจ National Annex") if S.steel_code == "EC3"
                   else row("ตัวคูณลดกำลัง แรงอัด / แรงดึง / โมเมนต์ดัด", "φ", "0.90 / 0.90 / 0.90", "")]
    if rc:
        method += [row("ออกแบบคอนกรีตเสริมเหล็ก", "", esc(rc.get("code_name") or rc.get("code")), "", "txt"),
                   row("ตัวคูณลดกำลัง ดัด / เฉือนและบิด / เสาปลอกเดี่ยว", "φ", "0.90 / 0.85 / 0.70", "",
                       note="กฎกระทรวง พ.ศ. 2566 ข้อ 8 ให้ใช้ค่านี้เมื่อระบุมาตรฐานงานก่อสร้างและการควบคุมคุณภาพวัสดุเป็นอย่างดี ถ้าไม่ระบุต้องใช้ 0.75 / 0.70 / 0.60 ซึ่งโปรแกรมยังไม่ได้คิด")]
    if defl:
        lm = defl["limits"]
        method += [row("เกณฑ์การแอ่นตัว พื้น บรรทุกจร / รวม", "", f"L/{lm['floor_live']:g} / L/{lm['floor_total']:g}", "", "in"),
                   row("เกณฑ์การแอ่นตัว หลังคา บรรทุกจร / รวม", "", f"L/{lm['roof_live']:g} / L/{lm['roof_total']:g}", "", "in"),
                   row("เกณฑ์การเซ หลายชั้น / ชั้นเดียว", "", f"H/{lm['drift_multi']:g} / H/{lm['drift_single']:g}", "", "in")]
    crit += [bar(f"{k}. วิธีวิเคราะห์ ออกแบบ และเกณฑ์"), rows(*method), bar(f"{k + 1}. ความหมายของสีในรายการคำนวณ"),
             '<table class="legend"><tr><td class="val in">1.00</td><td>ช่องสีเหลือง ตัวเลขสีน้ำเงิน = ข้อมูลที่ผู้ออกแบบป้อน หรือค่าสมมติ</td></tr>'
             '<tr><td class="val fem">1.00</td><td>ตัวเลขสีเขียว = ค่าจากการวิเคราะห์โครงสร้างด้วยโปรแกรม (FEM)</td></tr>'
             '<tr><td class="val calc">1.00</td><td>ตัวเลขสีดำ = ค่าที่คำนวณในหน้านั้น</td></tr></table>']
    S.page("ข้อกำหนดในการออกแบบ", "รายการข้อกำหนดในการออกแบบทางวิศวกรรม", "List of Criteria Design", "".join(crit))

    # ---- loads
    gen = model.get("generator") or {}
    L_in = []
    q = lambda v: float(v) * KG  # noqa: E731   kN/m² -> kg/m²
    for key, lab, sym in (("sdl", "น้ำหนักบรรทุกคงที่เพิ่มเติม (สมมติ)", "q,SDL"), ("live_load", "น้ำหนักบรรทุกจร", "q,LL"),
                          ("roof_live_load", "น้ำหนักบรรทุกจรหลังคา", "q,LL,roof")):
        if gen.get(key):
            L_in.append(row(lab, sym, f(q(gen[key]), 1), "กก./ตร.ม.", "in"))
    lc_rows = []
    for c in model.get("load_cases", []):
        eq = res["cases"].get(c["id"], {}).get("equilibrium", {})
        ap = eq.get("applied") or [0.0] * 6
        lc_rows.append([esc(c["id"]), esc(c.get("name", "")), esc(c.get("type", "")), "✓" if c.get("self_weight") else "",
                        f'<span class="fem">{f(-ap[2] * KG, 0)}</span>', f'<span class="fem">{f(math.hypot(ap[0], ap[1]) * KG, 0)}</span>'])
    body = ""
    if L_in:
        body += bar("1. น้ำหนักบรรทุกที่ป้อน (จากตัวสร้างแบบจำลอง)") + rows(*L_in)
    wd = model.get("wind")
    if wd:
        wp = wd.get("params", {})
        body += bar("น้ำหนักลม มยผ. 1311-50 (วิธีอย่างง่ายสำหรับอาคารเตี้ย)") + rows(
            row("เขตความเร็วลม / ประเภทภูมิประเทศ / ความดันภายใน", "", esc(f"{wp.get('zone', '')} / {wp.get('exposure', '')} / {wp.get('internal', '')}"), "", "in"),
            row("ความเร็วลมอ้างอิง", "V50", f(wd.get("V"), 1), "ม./วินาที"),
            row("ค่าประกอบความสำคัญ", "Iw", f(wd.get("Iw")), ""),
            row("ค่าประกอบสภาพภูมิประเทศที่ความสูง h", "Ce", f(wd.get("Ce"), 3), "", note=f"h = {f(wd.get('h'))} ม."),
            row("หน่วยแรงลมอ้างอิง q = ½ ρ V²", "q", f(q(wd.get("q") or 0), 1), "กก./ตร.ม."),
            row("ความชันหลังคา", "θ", f(wd.get("slope"), 1), "องศา", "fem"))
    sd = model.get("seismic")
    if sd:
        dx, dy = sd["dirs"]
        sp = sd["params"]
        site = f" {esc(sp['district'])} {esc(sp['province'])}" if sp.get("district") else ""
        haz = {"spectral": lambda: [row(f"Ss / S1 ของพื้นที่{site or ' (ผู้ใช้กำหนด)'}", "Ss / S1", f"{f(sp['Ss'], 3)} / {f(sp['S1'], 3)}", "g", "in"),
                                    row(f"ค่าสัมประสิทธิ์ชั้นดินประเภท {esc(sp['site_class'])}", "Fa / Fv", f"{f(sd['Fa'], 3)} / {f(sd['Fv'], 3)}", "")],
               "basin": lambda: [row(f"แอ่งกรุงเทพ{site}", "", f"โซน {sp['zone']}", "", "in")],
               "spectrum": lambda: [row("สเปกตรัมการออกแบบ (ผู้ใช้กำหนด)", "", f"{len(sp['spectrum'])} จุด", "", "in")]}[sp["mode"]]()
        TH = {"system": "ระบบโครงสร้างต้านแรงด้านข้าง", "torsion": "ความไม่สม่ำเสมอเชิงการบิด", "method": "การใช้วิธีแรงสถิตเทียบเท่า", "drift": "การเคลื่อนตัวสัมพัทธ์ระหว่างชั้น", "pdelta": "ผลของ P-Delta"}
        extra = [] if sd.get("version") is None else [
            row("ประเภทการออกแบบต้านทานแผ่นดินไหว", "", esc(sd["category_th"]), ""),
            row("อัตราส่วนความหน่วง", "", f(sd["damping"], 1), "%"),
            row("ตัวคูณแรงแผ่นดินไหวสำหรับออกแบบกำลัง (ข้อ 2.3.1.2)", "", f(sd["over"], 1), "")]
        ck = [row(TH.get(c["key"], c["name"]) + f" ({esc(c['clause'])})", "", esc(c["th"]), "", ok={"ok": True, "fail": False}.get(c["status"]),
                  note=f"อัตราส่วนต่อค่าที่ยอมให้ {f(c['util'])}" if c["util"] is not None else "") for c in sd.get("checks") or []]
        body += bar("แรงแผ่นดินไหว มยผ. 1301/1302-61 (วิธีแรงสถิตเทียบเท่า)") + rows(
            *haz, row("ความเร่งตอบสนองสำหรับออกแบบ (ความหน่วง 5%)", "SDS / SD1", f"{f(sd['SDS'], 3)} / {f(sd['SD1'], 3)}", "g"), *extra[:2],
            row("ตัวประกอบความสำคัญ / ปรับผลตอบสนอง", "I / R", f"{f(sp['I'])} / {f(sp['R'], 1)}", "", "in"),
            row("คาบการสั่นพื้นฐาน แกน X / Y", "T", f"{f(dx['T'])} / {f(dy['T'])}", "วินาที"),
            row("สัมประสิทธิ์แรงแผ่นดินไหว Cs = Sa·I/R ≥ 0.01 แกน X / Y", "Cs", f"{f(dx['Cs'], 4)} / {f(dy['Cs'], 4)}", ""),
            row("น้ำหนักประสิทธิผลของอาคาร", "W", f(sd["W"] * KG, 0), "กก.", "fem"),
            row("แรงเฉือนที่ฐาน V = Cs·W แกน X / Y", "V", f"{f(dx['V'] * KG, 0)} / {f(dy['V'] * KG, 0)}", "กก."), *extra[2:], *ck)
    body += bar("กรณีน้ำหนักบรรทุก (ผลรวมแรงจากการวิเคราะห์)") + grid_table(
        ["กรณี", "ชื่อ", "ประเภท", "น้ำหนักตัวเอง", "แรงดิ่งรวม (กก.)", "แรงราบรวม (กก.)"], lc_rows, ["c", "l", "c", "c", "r", "r"])
    S.page("น้ำหนักบรรทุก", "รายการน้ำหนักบรรทุกสำหรับออกแบบ", "List of Load Design", body)
    cb_rows = [[esc(c["id"]), esc(c.get("name", "")), esc(" + ".join(f"{v:g}·{k}" for k, v in c.get("factors", {}).items()))]
               for c in model.get("combinations", [])]
    if cb_rows:
        S.table_pages("สมการน้ำหนักบรรทุก", "สมการน้ำหนักบรรทุก", "Load Combinations", "", ["ชื่อ", "สมการ", "ตัวคูณ"], cb_rows,
                      ["c", "l", "l"], per=34)

    # ---- reactions
    case_ids = {c["id"] for c in model.get("load_cases", [])}

    def comb(fac):
        out = {}
        for c, v in fac.items():
            for nid, r in res["cases"].get(c, {}).get("reactions", {}).items():
                out[nid] = out.get(nid, np.zeros(6)) + float(v) * np.asarray(r[:6], dtype=float)
        return out
    svc = comb({c["id"]: 1.0 for c in model.get("load_cases", []) if c.get("type") in ("dead", "sdl", "live", "roof_live")})
    from .steel_design import design_combinations
    uls = {cid: comb({k: v for k, v in fac.items() if k in case_ids}) for cid, fac in design_combinations(model)[0]}      # no SLS
    rt = []
    for s in model.get("supports", []):
        nid = s["node"]
        if s.get("lateral") or nid not in S.nodes:
            continue
        vals = [(cid, R[nid]) for cid, R in uls.items() if nid in R]
        if not vals:
            continue
        hi = max(vals, key=lambda t: t[1][2])
        lo = min(vals, key=lambda t: t[1][2])
        hmax = max(math.hypot(v[0], v[1]) for _, v in vals)
        rt.append([esc(S.where(nid)), f'<span class="fem">{svc.get(nid, np.zeros(6))[2] * KG:,.0f}</span>',
                   f'<span class="fem">{hi[1][2] * KG:,.0f}</span>', esc(hi[0]), f'<span class="fem">{lo[1][2] * KG:,.0f}</span>',
                   f'<span class="fem">{hmax * KG:,.0f}</span>'])
    if rt:
        app_dl = -sum(res["cases"][c["id"]]["equilibrium"]["applied"][2] for c in model.get("load_cases", [])
                      if c.get("type") in ("dead", "sdl", "live", "roof_live") and c["id"] in res["cases"]) * KG
        tot = sum(v[2] for v in svc.values()) * KG
        S.table_pages("แรงปฏิกิริยาที่ฐาน", "แรงปฏิกิริยาที่ฐาน", "Support Reactions",
                      '<p class="lead">แรงปฏิกิริยาจากการวิเคราะห์ (ค่าบวก = กดลงฐานราก) สำหรับออกแบบฐานราก</p>',
                      ["ตำแหน่ง", "ใช้งาน D+L (กก.)", "ประลัยสูงสุด (กก.)", "สมการ", "ประลัยต่ำสุด (กก.)", "แรงราบสูงสุด (กก.)"], rt,
                      ["c", "r", "r", "c", "r", "r"],
                      f'<p class="small">ตรวจสมดุล: ผลรวมแรงปฏิกิริยาแนวดิ่ง D+L = {tot:,.0f} กก. น้ำหนักที่กระทำ D+L = {app_dl:,.0f} กก.</p>')

    # ---- member sheets
    if sheets != "none":
        code_en = esc((steel or {}).get("code_name") or "")
        for s, r in sorted(g_steel.items(), key=lambda kv: (S.els[kv[1]["id"]]["type"] != "column", -kv[1]["util"])):
            nm = f"{member_name(S.els[r['id']])} {s}"
            a, b = S.steel_sheet(r)
            cold = model["sections"][S.els[r["id"]]["section"]].get("shape") == "lipchannel"
            en = f"Steel member {s} ({'AISI S100-16 LRFD' if cold else code_en})"
            S.page(nm, f"รายการคำนวณออกแบบ{nm}", en, a)
            S.page(nm + " (ต่อ)", f"รายการคำนวณออกแบบ{nm} (ต่อ)", en, b, toc=False)
        for s, r in sorted(g_rc.items(), key=lambda kv: -kv[1]["util"]):
            nm = f"{member_name(S.els[r['id']])} คสล. {s}"
            S.page(nm, f"รายการคำนวณออกแบบ{nm}", f"RC member {s} ({esc(rc.get('code_name') or '')})", S.rc_sheet(r))

    # ---- footings, slabs
    add_footing_pages(S, fdn)
    add_slab_pages(S, sdn)
    add_stair_pages(S, stn)
    add_wall_pages(S, wln)
    add_wall_footing_pages(S, wfn)
    from .calcsheet_typical import add_typical_pages
    from .report_seismic import add_seismic_pages
    from .typical import typical_sheet
    add_seismic_pages(S, eqd)
    add_typical_pages(S, typical_sheet(model, rc, fdn, sdn, stn, wln=wln, wfn=wfn, eqd=eqd))

    # ---- deflection
    if dmax:
        drows = [[esc(k), esc(it["combo"]), f"{it['L']:.2f}", f'<span class="fem">{it["delta"] * 1000:.1f}</span>', esc(it["limit"]),
                  f"{it['allow'] * 1000:.1f}", ratio(it["util"]), mark(it["util"] <= 1)] for k, it in dmax.items()]
        S.table_pages("การแอ่นตัวและการเซ", "การแอ่นตัวและการเซ", "Deflection and Drift (Serviceability)",
                      '<p class="lead">การแอ่นตัวสัมพัทธ์ (หักการทรุดตัวของจุดรองรับ) ภายใต้สมการน้ำหนักใช้งาน แสดงค่าวิกฤตของแต่ละกลุ่ม</p>',
                      ["รายการ", "สมการ", "ช่วง (ม.)", "Δ (มม.)", "เกณฑ์", "ยอมให้ (มม.)", "อัตราส่วน", "ผล"], drows,
                      ["l", "c", "r", "r", "c", "r", "r", "c"],
                      '<p class="small">• การแอ่นตัวจากการวิเคราะห์เชิงเส้น ใช้คุณสมบัติหน้าตัดเต็ม (คอนกรีตไม่รวมการแตกร้าวและการคืบ)</p>'
                      '<p class="small">• เกณฑ์เป็นค่าที่ตั้งในแท็บ Deflection (ค่าตั้งต้น IBC 2018 ตาราง 1604.3) ผู้ออกแบบแก้ได้ตามข้อกำหนดของโครงการ</p>'
                      '<p class="small">• ไม่ได้ตรวจการเซจากแผ่นดินไหวและการสั่นสะเทือน</p>')

    # ---- appendix: sections
    sec_rows = []
    for sid, s in model["sections"].items():
        if not any(e["section"] == sid for e in model["elements"]):
            continue
        try:
            g = section_properties(s)
            dens = float(mats.get(s.get("material", ""), {}).get("density", 77.0))
            sec_rows.append([esc(sid), esc(s.get("name") or sid), f"{g.A * 1e4:,.2f}", f"{g.A * dens * KG:,.2f}", f"{g.Iy * 1e8:,.0f}",
                             f"{g.Iz * 1e8:,.0f}", f"{math.sqrt(g.Iy / g.A) * 100:,.2f}", f"{math.sqrt(g.Iz / g.A) * 100:,.2f}"])
        except (ValueError, KeyError, ZeroDivisionError):
            sec_rows.append([esc(sid), esc(s.get("name") or sid)] + ["–"] * 6)
    S.table_pages("ภาคผนวก", "ตารางคุณสมบัติหน้าตัดที่ใช้", "Section Properties", "",
                  ["รหัส", "หน้าตัด", "A (ตร.ซม.)", "w (กก./ม.)", "Ix (ซม.⁴)", "Iy (ซม.⁴)", "rx (ซม.)", "ry (ซม.)"], sec_rows,
                  ["l", "l", "r", "r", "r", "r", "r", "r"])

    theory = []
    if steel:
        theory.append("งานเหล็ก: วิธีตัวคูณน้ำหนักบรรทุกและความต้านทาน (LRFD)")
    if rc:
        theory.append("งานคอนกรีต: วิธีกำลัง (SDM)")
    std = model.get("settings", {}).get("standard", "")
    cover_rows = [("ชื่องาน / โครงการ", I["project"]), ("ชื่อเจ้าของโครงการ", I["owner"]), ("ที่ตั้งโครงการ / สถานที่ก่อสร้าง", I["location"]),
                  ("", ""), ("ทฤษฎีที่ใช้ในการออกแบบ", "   ".join(theory) or "-"),
                  ("อ้างอิงมาตรฐานการออกแบบ", " และ ".join(x for x in ((steel or {}).get("code_name"), (rc or {}).get("code_name")) if x) or "-")]
    if std == "TH":
        low = low_wind_factor(model)
        cover_rows.append(("ข้อกำหนดในการออกแบบ", "กฎกระทรวงกำหนดการออกแบบโครงสร้างอาคารฯ พ.ศ. 2566 (สมการน้ำหนักบรรทุก)" if not low else
                           f"สมการที่มีแรงลม {len(low)} ชุดใช้ตัวคูณแรงลมต่ำกว่า {TH_WIND:g} ของกฎกระทรวง พ.ศ. 2566 ข้อ 7 ต้องแก้ก่อนใช้"))
    return S.html(cover_rows)


CSS = r"""
@font-face { font-family: "Sarabun"; src: url(data:font/ttf;base64,@@REG@@) format("truetype"); font-weight: 400; }
@font-face { font-family: "Sarabun"; src: url(data:font/ttf;base64,@@BOLD@@) format("truetype"); font-weight: 700; }
@page { size: A4; margin: 0; }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
html { background: #6b7280; }
body { margin: 0; font-family: "Sarabun", sans-serif; font-size: 10.5pt; color: #111; }
.toolbar { position: sticky; top: 0; z-index: 5; background: #111827; color: #e5e7eb; padding: 8px 16px; display: flex; gap: 14px; align-items: center; font-size: 10pt; }
.toolbar button { font-family: inherit; font-size: 11pt; font-weight: 700; background: #38bdf8; color: #0b1220; border: 0; border-radius: 4px; padding: 6px 14px; cursor: pointer; }
.pg { width: 210mm; height: 297mm; padding: 14mm 12mm 12mm 14mm; position: relative; overflow: hidden; background: white; margin: 12px auto; box-shadow: 0 2px 10px rgba(0,0,0,.35); }
@media print { html { background: white; } .toolbar { display: none; } .pg { margin: 0; box-shadow: none; page-break-after: always; break-after: page; } }
.hdr table { width: 100%; border-collapse: collapse; font-size: 9.5pt; }
.hdr td { padding: 1px 4px; }
.hl { text-align: right; font-weight: 700; white-space: nowrap; width: 1%; }
.hv { background: #fff4c2; color: #3a8f00; border-bottom: 1px solid #333; }
.hv.c { text-align: center; } .hv.blue { color: #1a3fd1; }
.hdr { border-bottom: 3px double #222; padding-bottom: 3px; }
.ttl { text-align: center; border-bottom: 1.5px solid #222; margin-bottom: 8px; padding: 4px 0; }
.ttl .th { font-weight: 700; font-size: 14pt; } .ttl .en { font-size: 11.5pt; }
.bar { background: #e6e6e6; font-weight: 700; padding: 2px 4px; margin-top: 8px; }
table.calc { width: 100%; border-collapse: collapse; }
table.calc td { padding: 1.5px 3px; vertical-align: bottom; }
td.lab { padding-left: 18px !important; width: 58%; }
td.sym { font-style: italic; text-align: center; width: 9%; white-space: nowrap; }
td.eq { width: 3%; text-align: center; }
td.val { width: 15%; text-align: right; border-bottom: 1px solid #222; white-space: nowrap; }
td.val.in { background: #fff4c2; color: #1a3fd1; border: 1px solid #999; }
td.val.fem, .fem { color: #1f8a1f; }
td.unit { width: 11%; white-space: nowrap; padding-left: 4px; }
td.mk { width: 4%; text-align: center; }
td.note { font-size: 9pt; color: #555; font-style: italic; padding-left: 30px !important; }
.ok { color: #1f9d1f; font-weight: 700; font-size: 12pt; }
.ng { color: #d01b1b; font-weight: 700; }
.res { background: #dff2d8; text-align: center; font-weight: 700; padding: 4px; margin-top: 10px; }
.res.bad { background: #f8d7d7; }
table.grid { width: 100%; border-collapse: collapse; font-size: 9.5pt; margin-top: 4px; }
table.grid th { background: #dce9f5; border: 1px solid #9aa; padding: 3px; font-weight: 700; }
table.grid td { border: 1px solid #9aa; padding: 2px 4px; }
.r { text-align: right; } .c { text-align: center; } .l { text-align: left; }
.lead { font-weight: 700; margin: 4px 0 6px; }
.small { font-size: 9pt; color: #444; margin: 4px 0; }
.fig { text-align: center; margin: 4px 0 8px; }
.fig svg { max-width: 100%; height: auto; max-height: 105mm; }
table.typ { border-collapse: collapse; } table.typ td { padding: 0; vertical-align: top; }
table.typ svg { max-width: none !important; display: block; } .nw { white-space: nowrap; }
.pno { position: absolute; bottom: 10mm; right: 12mm; font-weight: 700; }
table.legend td { padding: 2px 6px; } table.legend td.val { width: 60px; }
.cover .ctitle { background: #fff1b8; text-align: center; padding: 8px; border-bottom: 3px double #222; margin: 0 14mm; }
.cover .t1 { font-weight: 700; font-size: 20pt; } .cover .t2 { font-weight: 700; font-size: 13pt; }
.cover svg.model { display: block; width: 165mm; height: 105mm; margin: 6mm auto 0; border: 1px solid #ddd; }
.cover .cap { text-align: center; font-size: 9pt; color: #555; margin-bottom: 8mm; }
table.info, table.sign { margin: 0 auto 4mm; border-collapse: collapse; font-size: 10pt; }
td.il { text-align: right; font-weight: 700; padding: 2px 6px; white-space: nowrap; }
table.info td.iv { width: 110mm; text-align: center; color: #1a3fd1; border: 1px solid #aaa; padding: 2px 6px; }
td.in { background: #fff4c2; }
table.sign td.iv { text-align: center; color: #1a3fd1; border: 1px solid #aaa; padding: 2px 6px; }
td.sm { width: 45mm; } td.sm2 { width: 30mm; } td.sp { height: 4mm; }
.tocb { background: #fff1b8; text-align: center; font-weight: 700; font-size: 14pt; padding: 4px; margin-bottom: 8px; }
table.toc { width: 100%; } table.toc td { padding: 2px 4px; }
"""
