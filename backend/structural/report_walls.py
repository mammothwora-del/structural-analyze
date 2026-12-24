"""Sections of the PDF report for the RC walls and the footings under them (wall_design.py, wall_footing.py)."""
from __future__ import annotations

import html


def _checks(d, g, st, nm):
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph

    from .report import STATUS, _esc, _f, _num, _table, tr
    rows = [[tr("Check ").strip(), tr("Clause"), tr("Combo"), tr("Where"), tr("Demand"), tr("Capacity"), tr("Unit"), tr("Ratio")]]
    for c in g["checks"]:
        dg = 4 if c["unit"] == "ratio" else 2
        rows.append([Paragraph(_esc(nm(c)), st["cell"]), Paragraph(_esc(c.get("clause", "")), st["cell"]), Paragraph(_esc(c.get("combo", "")), st["cell"]),
                     Paragraph(_esc(c.get("where", "")), st["cell"]), _f(abs(c["demand"]), dg), _f(c["capacity"], dg), c["unit"].replace("ratio", ""), _f(c["ratio"], 3)])
    d.add(_table(rows, widths=[44 * mm, 20 * mm, 23 * mm, 25 * mm, 17 * mm, 17 * mm, 14 * mm, 12 * mm], align_right_from=4, styles_extra=[("ALIGN", (6, 0), (6, -1), "LEFT")]
                 + [("TEXTCOLOR", (-1, k), (-1, k), STATUS["fail"][1]) for k, r in enumerate(rows[1:], 1) if _num(r[-1]) > 1.0]))


def _flags(d, g):
    from .report import _th
    if g["flags"]:
        d.bullets([(f"{f['where']}: " if f.get("where") else "") + (f.get("text_th") if _th() and f.get("text_th") else f["text"]) for f in g["flags"]], "muted")


def _figs(d, figs, h=235):
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Table

    from .report import _FB, _FN
    figs[0].paper_size(50)
    if len(figs) == 2 and figs[0]._extent[0] > 1.5 * figs[0]._extent[1]:  # a long plan: over the section, not beside it
        d.add(KeepTogether([F.drawing(w, F.fit_height(w, 200), font=_FN(), font_bold=_FB()) for F, w in zip(figs, (440, 300))]))
        return
    w = [262, 238]
    ht = max(F.fit_height(x, h) for F, x in zip(figs, w))
    d.add(KeepTogether([Table([[F.drawing(x, ht, font=_FN(), font_bold=_FB()) for F, x in zip(figs, w)]], colWidths=[92 * mm, 84 * mm])]))


def _notes(d, title, en, th):
    from .report import _th, tr
    d.h2(tr(title), "ASSUMED")
    d.bullets([html.unescape(t) for t in th] if _th() else en)


def walls(d, wd, st):
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, PageBreak, Paragraph

    from .calcsheet_wall import name_th, wall_notes_th
    from .member_draw import spacing
    from .report import _esc, _f, _status, _status_styles, _table, _tag, _th, _u, tr
    from .wall_draw import wall_figs
    nm = lambda c: name_th(c) if _th() else c["name"]                    # noqa: E731
    at = lambda rb: f"{rb['bar']} @ {spacing(rb['s'] / 100)}"            # noqa: E731
    o = wd["options"]
    d.story.append(PageBreak())
    d.h1(tr("RC wall design: {code}", code=wd["code_name"]), "CALCULATED")
    d.p(_esc(tr("WALL_INTRO", "Number of walls: {n}, types: {g}. Thicknesses are model input; bars {grade}, cover {cover} cm, are chosen by the program for the forces of the shell analysis.",
                n=wd["summary"]["n_walls"], g=len(wd["groups"]), grade=o["grade"], cover=_f(o["cover"] * 100, 1))) + " " + _tag("INPUT"), "small")
    if wd["not_covered"]:
        d.bullets([f"{n['label']}: {n['reason']}" for n in wd["not_covered"]], "muted")
    if not wd["groups"]:
        return
    rows = [[tr(h) for h in ("Type", "Walls", "Lw × H (m)", "t (mm)", "Vertical bars", "Horizontal bars", "Layers", "Wall ends", "Util.", "Governing", "Status")]]
    for g in wd["groups"]:
        rb = g["rebar"]
        rows.append([g["name"], str(g["n"]), f"{g['lw']:.2f} × {g['H']:.2f}", f"{g['t'] * 1000:.0f}", at(rb["v"]), at(rb["h"]), str(rb["layers"]),
                     f"{rb['ends']['n']}-{rb['ends']['bar']}" if rb["ends"] else "–", _u(g["util"]), Paragraph(_esc(nm(g["governing"])), st["cell"]), _status(g["status"])])
    d.add(_table(rows, widths=[12 * mm, 11 * mm, 21 * mm, 11 * mm, 22 * mm, 22 * mm, 11 * mm, 17 * mm, 10 * mm, 27 * mm, 17 * mm], styles_extra=_status_styles(rows)))
    for g in wd["groups"]:
        d.story.append(CondPageBreak(300))
        d.h2(tr("Wall {name}: {members}", name=g["name"], members=", ".join(g["labels"][:12]) + (" …" if len(g["labels"]) > 12 else "")))
        _figs(d, list(wall_figs(g).values()))
        h = g["hand"]
        d.p(_esc(tr("WALL_HAND", "Axial force {lo} to {hi} kN, in-plane shear {v} kN, in-plane moment {m} kN·m (largest of all combinations). Hand check of the strip by the empirical "
                    "formula 14.5.2: Pu = {pu} kN/m, φPnw = {pnw} kN/m ({app}).", lo=_f(g["demands"]["C"][0], 0), hi=_f(g["demands"]["C"][1], 0), v=_f(g["demands"]["V"], 0),
                    m=_f(g["demands"]["M"], 0), pu=_f(h["Pu"], 0), pnw=_f(h["phiPnw"], 0), app=tr("eccentricity within h/6") if h["applies"] else tr("not valid: eccentricity over h/6"))), "muted")
        _checks(d, g, st, nm)
        _flags(d, g)
        d.gap(5)
    _notes(d, "Wall design notes and assumptions", wd["notes"], wall_notes_th(wd))


def wall_footings(d, fd, st):
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, PageBreak, Paragraph

    from .calcsheet_wall import name_th, wall_footing_notes_th
    from .member_draw import spacing
    from .report import _esc, _f, _status, _status_styles, _table, _tag, _th, _u, tr
    from .wall_footing_draw import wall_footing_figs
    nm = lambda c: name_th(c) if _th() else c["name"]                    # noqa: E731
    o = fd["options"]
    d.story.append(PageBreak())
    d.h1(tr("Footings under walls: {code}", code=fd["code_name"]), "CALCULATED")
    d.p(_esc(tr("WFOOT_INTRO", "Number of footings: {n} ({kind}), types: {g}, together with the columns on the wall lines. Sizes, piles and bars {grade} are chosen by the program.",
                n=fd["summary"]["n_footings"], kind=tr("pile caps along the walls") if fd["type"] == "piles" else tr("strip footings on soil"), g=len(fd["groups"]), grade=o["grade"]))
        + " " + _tag("INPUT"), "small")
    if fd["not_covered"]:
        d.bullets([f"{n['label']}: {n['reason']}" for n in fd["not_covered"]], "muted")
    if not fd["groups"]:
        return
    rows = [[tr(h) for h in ("Type", "Number", "B × t (m)", "Piles", "Bars across", "Bars along", "Util.", "Governing", "Status")]]
    for g in fd["groups"]:
        rb = g["rebar"]
        rows.append([g["name"], str(g["n"]), f"{g['B']:.2f} × {g['t']:.2f}" if rb else "–", str(g["piles"]["n"]) if g["piles"] else "–",
                     f"{rb['T']['bar']} @ {spacing(rb['T']['s'] / 100)}" if rb else "–",
                     Paragraph(_esc(f"{rb['L']['n']}-{rb['L']['bar']}" + (f", {tr('top')} {rb['top']['n']}-{rb['top']['bar']}" if rb["top"] else "")) if rb else "–", st["cell"]),
                     _u(g["util"]), Paragraph(_esc(nm(g["governing"]) if g["governing"] else "–"), st["cell"]), _status(g["status"])])
    d.add(_table(rows, widths=[12 * mm, 14 * mm, 24 * mm, 12 * mm, 25 * mm, 32 * mm, 11 * mm, 33 * mm, 18 * mm], styles_extra=_status_styles(rows)))
    for g in fd["groups"]:
        d.story.append(CondPageBreak(300))
        d.h2(tr("Footing {name}: {members}", name=g["name"], members="; ".join(g["members"][:6]) + (" …" if len(g["members"]) > 6 else "")))
        if g["rebar"]:
            _figs(d, list(wall_footing_figs(g, o).values()))
        s = g["service"]
        if s and g["piles"]:
            d.p(_esc(tr("WFOOT_PILES", "Service pile loads {lo} to {hi} kN ({combo}).", lo=_f(s["min"], 0), hi=_f(s["max"], 0), combo=s["combo"])), "muted")
        if g["checks"]:
            _checks(d, g, st, nm)
        _flags(d, g)
        d.gap(5)
    _notes(d, "Notes and assumptions for the footings under walls", fd["notes"], wall_footing_notes_th(fd))


__all__ = ["walls", "wall_footings"]
