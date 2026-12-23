"""Thai calculation sheet for the stand-alone tools (purlin, retaining wall, crane runway, solar on a roof).

Same look as calcsheet.py (header block, grey bars, "item | symbol | = | value | unit | mark" rows, yellow input cells),
without a cover, a table of contents or a model. Build the page bodies with bar / rows / row / grid_table / mark / f / esc
(re-exported here), add them with ``ToolSheet.page`` and return ``ToolSheet.html()``; the browser prints it to PDF."""
from __future__ import annotations

import datetime

from .calcsheet import CSS, KG, KSC, Sheet, _font_b64, bar, esc, f, grid_table, mark, ratio as fr, row, rows

__all__ = ["ToolSheet", "KG", "KSC", "bar", "esc", "f", "fr", "grid_table", "mark", "row", "rows"]


class ToolSheet:
    def __init__(self, title: str, info: dict | None = None):
        info = info or {}
        self.info = {"title": title, "project": info.get("project") or "-", "owner": info.get("owner") or "-",
                     "location": info.get("location") or "-", "engineer": info.get("engineer") or "",
                     "license": info.get("license") or "", "revision": info.get("revision") or "R0",
                     "date": info.get("date") or datetime.date.today().strftime("%d-%b-%y")}
        self.pages: list[tuple[str, str, str, str]] = []

    header = Sheet.header

    def page(self, desc: str, title_th: str, title_en: str, body: str) -> None:
        self.pages.append((desc, title_th, title_en, body))

    def html(self) -> str:
        body = "".join(f'<section class="pg">{self.header(d)}<div class="ttl"><div class="th">{t1}</div><div class="en">{t2}</div></div>'
                       f'{b}<div class="pno">PAGE : {k + 1}</div></section>' for k, (d, t1, t2, b) in enumerate(self.pages))
        css = CSS.replace("@@REG@@", _font_b64("Sarabun-Regular.ttf")).replace("@@BOLD@@", _font_b64("Sarabun-Bold.ttf"))
        return (f'<!doctype html><html lang="th"><head><meta charset="utf-8"><title>{esc(self.info["title"])} – รายการคำนวณ</title>'
                f'<style>{css}</style></head><body><div class="toolbar"><button onclick="window.print()">พิมพ์ / บันทึกเป็น PDF</button>'
                f'<span>ในหน้าพิมพ์ เลือก "Save as PDF" ขนาด A4 ขอบ "None" และเปิด "Background graphics"</span></div>{body}</body></html>')
