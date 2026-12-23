"""Thai calculation sheet: typical reinforcement details of all RC parts (typical.py), schedule first, then the drawings."""
from __future__ import annotations

from .calcsheet import bar, esc, mark, ratio
from .report_i18n import check_name_th
from .typical import paper_rows, to_thai

PAGE_PT = 640.0          # height for the drawings on one page (points)
BAR_PT = 26.0
NOTES_PT = 150.0


def _lines(items) -> str:
    return "<br>".join(f'<span class="nw">{esc(to_thai(x))}</span>' for x in items) or "–"


def _figure_pages(cats: list[dict], notes: list[str]) -> list[str]:
    """Fill pages with the drawing rows, then the notes; a part repeats its heading on a new page."""
    pages, body, used = [], "", 0.0
    for c in cats:
        for k, r in enumerate(paper_rows(c)):
            h = r[0][2] + 4
            head = bar(f"{c['title_th']} ({c['title']})" + ("" if k == 0 else " (ต่อ)"))
            if used and used + h + (BAR_PT if k == 0 else 0) > PAGE_PT:
                pages.append(body)
                body, used = "", 0.0
            if k == 0 or not used:
                body += head
                used += BAR_PT
            body += ('<table class="typ"><tr>' + "".join(f'<td style="width:{w}pt">{F.svg(w, ht)}</td>' for F, w, ht in r) + "</tr></table>")
            used += h
    if used + NOTES_PT > PAGE_PT:
        pages.append(body)
        body = ""
    return pages + [body + bar("หมายเหตุแบบขยาย") + "".join(f'<p class="small">• {esc(t)}</p>' for t in notes)]


def add_typical_pages(S, ty: dict) -> None:
    if not ty["categories"] and not ty["excluded"]:
        return
    sched = []
    for c in ty["categories"]:
        sched += [[c["title_th"] if k == 0 else "", f'<span class="nw">{esc(i["name"])}</span>', esc(to_thai(i["size"])), _lines(i["main"]), _lines(i["secondary"]),
                   str(i["n"]), ratio(i["util"]), mark(i["status"] == "ok")] for k, i in enumerate(c["items"])]
    fail = ty["summary"]["fail"]
    lead = (f'<p class="lead">รวมแบบเหล็กเสริม {ty["summary"]["n"]} แบบ'
            + (f' ไม่ผ่าน {fail} แบบ (รูปมีเครื่องหมาย N.G. ห้ามนำไปใช้ก่อนแก้ขนาด)' if fail else "") + "</p>")
    after = ""
    if ty["excluded"]:
        def why(x):
            return f"{check_name_th(x['check'])} {ratio(x['util'])}" if x["status"] == "fail" and x["check"] else str(x["reason"])
        shown = ", ".join(f"{x['id']} ({x['section']}: {why(x)})" for x in ty["excluded"][:12])
        more = len(ty["excluded"]) - 12
        after += (f'<p class="small ng">⚠ ชิ้นส่วนที่ยังไม่มีแบบ ต้องแก้ขนาดหน้าตัดก่อน: {esc(shown)}'
                  + (f" และอีก {more} ชิ้น" if more > 0 else "") + "</p>")
    after += "".join(f'<p class="small ng">⚠ {esc(x["label"])}: {esc(x["reason"])}</p>' for x in ty["not_covered"][:10])
    S.table_pages("แบบขยายเหล็กเสริมทั่วไป", "ตารางแบบเหล็กเสริมทั่วไป", "Typical Reinforcement Schedule", lead,
                  ["ส่วน", "แบบ", "ขนาด", "เหล็กหลัก", "เหล็กปลอก / เหล็กอื่น", "จำนวน", "อัตราส่วน", "ผล"], sched,
                  ["l", "c", "l", "l", "l", "r", "r", "c"], after, per=14)
    for k, body in enumerate(_figure_pages(ty["categories"], ty["notes_th"])):
        S.page("แบบขยายเหล็กเสริมทั่วไป" + (" (ต่อ)" if k else ""), "แบบขยายเหล็กเสริมทั่วไป" + (" (ต่อ)" if k else ""),
               "Typical Reinforcement Details", body, toc=k == 0)


__all__ = ["add_typical_pages"]
