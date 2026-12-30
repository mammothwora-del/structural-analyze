"""One-click check: the analysis and every design the model has, run once, with a pass / fail line per part and what to do next.

The rows are the results of the design modules (steel, RC, footings, slabs, stairs, walls and the footings under them, seismic details, deflection, seismic rules, and the base plates, truss joints
and piles once their sizes are entered); nothing is judged here.
A part without a design (not covered, or a module that could not run) is shown as such and never as a pass."""
from __future__ import annotations

from fastapi import APIRouter

from .analysis import _r, analyze
from .api_util import api_errors
from .generator import low_wind_factor
from .sections import MATERIALS

router = APIRouter()


def _row(part, key, items, action, label=None):
    """items: (name, util or None, status, detail, element id)."""
    done = [i for i in items if i[1] is not None]
    worst = max(done, key=lambda i: i[1], default=None)
    fail = [i for i in items if i[2] == "fail"]
    nc = [i for i in items if i[2] == "not_covered"]
    status = "fail" if fail else "not_covered" if nc or not items else "ok"
    pick = lambda i: {"name": i[0], "util": i[1], "detail": i[3], "element": i[4]}      # noqa: E731
    return {"part": part, "key": key, "n": len(items), "n_fail": len(fail), "n_not_covered": len(nc), "status": status,
            "max_util": worst[1] if worst else None, "worst": pick(worst) if worst else None,
            "failing": [pick(i) for i in sorted(fail, key=lambda i: -(i[1] or 0))[:12]],
            "not_covered": sorted({str(i[3]) for i in nc})[:4], "action": action, "label": label or part}


def _why(g: dict) -> str:
    flags = [f["text"] for f in g.get("flags") or [] if f.get("level") == "error"]
    if g["status"] == "not_covered" and flags:
        return flags[0]
    return (g.get("governing") or {}).get("name") or g.get("reason") or ""


def _wall_item(g: dict) -> tuple:
    if g.get("pile_load") == "not_checked" and g["status"] == "ok":
        return g["name"], g["util"], "not_covered", "the safe load of a pile is not entered", None
    return g["name"], g.get("util"), g["status"], _why(g), None


def _members(d: dict, els: dict, types) -> list[tuple]:
    out = []
    for eid, m in d["members"].items():
        if m["status"] == "skipped" or (types and els[eid]["type"] not in types):
            continue
        g = m.get("governing") or {}
        out.append((els[eid].get("label") or eid, m.get("util"), m["status"], g.get("name") or m.get("reason") or "", eid))
    return out


def check_all(model: dict, steel_code: str | None = None, rc_options: dict | None = None, deflection: dict | None = None) -> dict:
    from .connections import connection_checks
    from .serviceability import deflection_checks
    from .steel_design import steel_design
    from .typical import design_all
    res = analyze(model)
    els = {e["id"]: e for e in model["elements"]}
    mats = {**MATERIALS, **model.get("materials", {})}
    kinds = {mats.get(model["sections"].get(e["section"], {}).get("material", ""), {}).get("kind") for e in model["elements"]}
    eq = all(c["equilibrium"]["ok"] for c in res["cases"].values())
    warn = [w for w in res["warnings"] if w["level"] != "info"]
    rows, errors = [], []
    rows.append({"part": "analysis", "key": "analysis", "n": len(res["cases"]), "n_fail": 0 if res["ok"] and eq else 1, "n_not_covered": 0,
                 "status": "ok" if res["ok"] and eq else "fail", "max_util": None, "worst": None, "not_covered": [],
                 "failing": [{"name": w.get("case") or "model", "util": None, "detail": w["message"], "element": None} for w in warn if w["level"] == "error"][:6],
                 "action": "warnings", "label": "Analysis: stability and equilibrium"})
    out = {"rows": rows, "errors": errors, "warnings": [w["message"] for w in warn if w["level"] == "warning"][:8], "results": res}
    if not res["ok"]:
        return _finish(out, model)
    if "steel" in kinds:
        try:
            rows.append(_row("steel", "steel", _members(steel_design(model, steel_code or None, results=res), els, None), "steel", "Steel members"))
        except (ValueError, KeyError) as exc:
            errors.append(f"Steel members: {exc}")
    ds = design_all(model, rc_options or {}, res)
    errors += ds["errors"]
    if ds["rc"]:
        for t, lab in (("column", "RC columns"), ("beam", "RC beams")):
            it = _members(ds["rc"], els, {t})
            if it:
                rows.append(_row(f"rc_{t}", "rc", it, "rc", lab))
    for k, lab, act in (("fdn", "Footings", "footings"), ("sdn", "Slabs", "slabs"), ("stn", "Stairs", "stairs")):
        d = ds[k]
        if d and d.get("groups"):
            rows.append(_row(act, act, [(g["name"], g.get("util"), g["status"], _why(g), None)
                                        for g in d["groups"]], act, lab))
    given = model.get("connections") or {}
    if any(given.get(k) for k in ("base_plate", "truss_column", "piles")):
        try:
            cc = connection_checks(model, res)
            flag = lambda i: next((f["text"] for lv in ("error", "warn") for f in i["flags"] if f["level"] == lv), "")      # noqa: E731
            gov = lambda i: f"{i['checks'][0]['name']} ({i['checks'][0]['combo']})" if i.get("checks") else ""             # noqa: E731
            parts = [("base_plate", "Base plates and anchors", [(i["label"], i["util"], i["status"], gov(i) if i["util"] is not None else flag(i), i["column"])
                                                                for i in cc["base_plates"]]),
                     ("truss_column", "Truss joints", [(f"joint {i['node']}", i["util"], i["status"], gov(i) if i["util"] is not None else flag(i), i["column"])
                                                       for i in cc["joints"]]),
                     ("piles", "Piles", [(i["label"], i["util"], "not_covered" if i["status"] == "not_checked" else i["status"],
                                          "the safe load of a pile is not entered" if i["util"] is None else flag(i) if i["status"] == "not_checked" else
                                          f"{i['governing']['max']:.0f} kN on a pile, safe load {i['governing']['allow']:.0f} kN ({i['governing']['combo']})"
                                          if i["governing"] else "", None) for i in cc["piles"]["footings"]])]
            for k, lab, it in parts:
                if given.get(k) and it:
                    rows.append(_row(k, "connections", it, "connections", lab))
        except (ValueError, KeyError) as exc:
            errors.append(f"Connections and piles: {exc}")
    if model.get("walls"):                                     # designs that could not run are in ``errors``
        for k, lab, act in (("wln", "RC walls", "walls"), ("wfn", "Footings under walls", "wall_footings")):
            d = ds[k]
            if d and (d["groups"] or d["not_covered"]):
                rows.append(_row(act, act, [_wall_item(g) for g in d["groups"]] + [(n["label"], None, "not_covered", n["reason"], None) for n in d["not_covered"]], act, lab))
    q = ds.get("eqd")
    if q:
        why = lambda d: f"{d['governing']['name']} ({d['governing']['clause']})" if d.get("governing") else ""             # noqa: E731
        first = lambda i: (i.get("members") or [None])[0]                                                                  # noqa: E731
        parts = [("ductile_beam", "Seismic hoops of beams", [(t["name"], t["ductile"]["util"], t["ductile"]["status"], why(t["ductile"]), first(t)) for t in q["beams"]]),
                 ("ductile_column", "Seismic hoops of columns", [(t["name"], t["ductile"]["util"], t["ductile"]["status"], why(t["ductile"]), first(t)) for t in q["columns"]]),
                 ("ductile_joint", "Beam-column joints", [(f"{j['name']} ({j['column']})", j["util"], j["status"], why(j), None) for j in q["joints"]]),
                 ("ductile_wall", "Special walls", [(g["name"], g["ductile"]["util"], g["ductile"]["status"], why(g["ductile"]), None) for g in q["walls"]]
                  + [(n["label"], None, "not_covered", n["reason"], None) for n in q["not_covered"] if n["part"] == "walls"]),
                 ("ductile", "Seismic details", [(n["label"], None, "not_covered", n["reason"], None) for n in q["not_covered"] if n["part"] != "walls"])]
        for k, lab, it in parts:
            if it:
                rows.append(_row(k, "ductile", it, "ductile", lab))
    try:
        dset = deflection or {}
        d = deflection_checks(model, res, dset.get("limits") or None, dset.get("wind_factor"))
        for kind, lab in ((("beam", "cantilever", "span"), "Deflection of beams"), (("truss",), "Deflection of trusses"), (("drift",), "Drift of columns")):
            it = [(f"{i['role']} {i['elements'][0]}", i["util"], i["status"], f"{i['delta'] * 1000:.1f} mm, limit {i['limit']} ({i['combo']})", i["elements"][0])
                  for i in d["items"] if i["kind"] in kind]
            if it:
                rows.append(_row("defl", "defl", it, "defl", lab))
    except (ValueError, KeyError) as exc:
        errors.append(f"Deflection: {exc}")
    if model.get("seismic"):
        from .seismic import recheck
        try:
            rows.append(_row("seismic", "seismic", [(c["name"], c["util"], c["status"], c["text"], None) for c in recheck(model)], "seismic",
                             "Seismic rules, DPT 1301/1302-61"))
        except (ValueError, KeyError) as exc:
            errors.append(f"Seismic rules: {exc}")
    return _finish(out, model)


def _finish(out: dict, model: dict) -> dict:
    rows = out["rows"]
    types = {c.get("type") for c in model.get("load_cases", [])}
    todo = []
    if any(e["type"] == "column" for e in model["elements"]):
        if not model.get("wind"):
            todo.append({"key": "wind", "text": "Wind: " + ("only a simplified wind case is in the model" if "wind" in types else "no wind case in the model") + ". Use Loads > Wind loads for DPT 1311-50."})
        if not model.get("seismic"):
            todo.append({"key": "seismic", "text": "Seismic: " + ("only a user-coefficient case is in the model" if "seismic" in types else "no seismic case in the model") + ". Needed where the ministerial regulation applies to the site."})
    low = low_wind_factor(model)
    if low:
        text = (f"The wind factor of combination {low[0]}{f' and {len(low) - 1} more' if len(low) > 1 else ''} is under the 1.6 of the Ministerial Regulation B.E. 2566 "
                "(clause 7): raise it in the Loads step.")
        todo = [{**t, "text": f"{t['text']} {text}"} if t["key"] == "wind" else t for t in todo]
        if not any(t["key"] == "wind" for t in todo):
            todo.append({"key": "wind", "text": text})
    old = [c["id"] for c in model.get("combinations", []) if c.get("name", "").startswith("1.2D + 1.0L + 1.0E (DPT")]
    if old:
        text = (f"Combination {old[0]}{f' and {len(old) - 1} more' if len(old) > 1 else ''} from an older version uses 1.2D + 1.0L + 1.0E. DPT 1301/1302-61 cl. 2.5.2 asks for "
                "0.75(1.4D + 1.7L) + 1.0E: run Seismic loads, or generate the model again.")
        todo = [{**t, "text": f"{t['text']} {text}"} if t["key"] == "seismic" else t for t in todo]
        if not any(t["key"] == "seismic" for t in todo):
            todo.append({"key": "seismic", "text": text})
    text = []
    if any(e["type"] == "truss" or model["sections"].get(e["section"], {}).get("shape") for e in model["elements"]) and \
            any(r["key"] == "steel" for r in rows) and not model.get("connections"):
        text.append("Connections (base plates, truss joints) are not entered, so they are not checked.")
    if any(s.get("footing") for s in model.get("supports", [])) and not (model.get("connections") or {}).get("piles"):
        text.append("The number and the safe load of the piles are not entered, so the pile loads are not checked.")
    if text:
        todo.append({"key": "connections", "text": " ".join(text)})
    out["todo"] = todo
    out["status"] = ("fail" if any(r["status"] == "fail" for r in rows) else
                     "incomplete" if out["errors"] or any(r["status"] == "not_covered" for r in rows) else "ok")
    out["counts"] = {s: sum(1 for r in rows if r["status"] == s) for s in ("ok", "fail", "not_covered")}
    return out


@router.post("/api/check-all")
def run_check_all(req: dict):
    """{"model", "steel_code", "rc_options", "deflection": {"limits", "wind_factor"}} -> pass / fail per part + the analysis results."""
    with api_errors("The check"):
        out = check_all(req["model"], req.get("steel_code") or None, req.get("rc_options") or {}, req.get("deflection") or None)
        res = out.pop("results")
        return {**_r(out), "results": res}


__all__ = ["check_all", "router"]
