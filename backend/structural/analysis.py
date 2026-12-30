"""High-level analysis driver: model dict -> complete results for all load cases."""
from __future__ import annotations

import time

import numpy as np

import copy

from .generator import regulation_warnings
from .mesh import build_fe_model, merge_case, merge_element_info
from .slabs import expand_area_loads
from .solver import FrameModel, ModelError

ROUND = 6  # significant digits kept in the JSON output


def _r(v):
    if isinstance(v, float):
        return float(f"{v:.{ROUND}g}")
    if isinstance(v, list):
        return [_r(x) for x in v]
    if isinstance(v, dict):
        return {k: _r(x) for k, x in v.items()}
    return v


def analyze(model: dict, n_stations: int = 11) -> dict:
    t0 = time.perf_counter()
    log = []
    slab_shells = model.get("settings", {}).get("slab_model") == "shell" and bool(model.get("slabs"))
    if slab_shells:
        analysis_model, tributary, warnings = copy.deepcopy(model), {}, []
        log.append(f"Slab panels: {len(model['slabs'])}; analysed as shell elements (FEM), connected to the beams "
                   f"along their edges. Slab-to-beam load transfer is calculated.")
    else:
        analysis_model, tributary, warnings = expand_area_loads(model)
        log.append(f"Slab panels: {len(tributary)}; area loads converted to beam line loads by tributary areas "
                   f"(ASSUMPTION: slabs are not FE-analysed in this mode).")
    try:
        fe_model, meta, mw = build_fe_model(analysis_model, slab_shells)
    except ValueError as exc:
        raise ModelError(str(exc)) from exc
    warnings += mw + regulation_warnings(model)
    if model.get("sketch"):
        warnings.append({"level": "info", "code": "sketch_lines", "message": f"{len(model['sketch'])} sketch line(s) in the model are not "
                         "members and are not part of this analysis: turn them into members with the drawing toolbar, or delete them."})
    if meta:
        nw = sum(1 for g in meta["groups"].values() if g["kind"] == "wall")
        log.append(f"Shell mesh: {len(fe_model['shells'])} elements ({len(meta['groups']) - nw} slab and {nw} wall panels), "
                   f"target size {meta['mesh_size']:g} m"
                   f"{' (h/4, h/2 next to panel edges)' if meta['mesh_grading'] else ''}, {len(meta['mesh_nodes'])} new nodes; "
                   f"{len(meta['split'])} members split at mesh nodes.")
    fm = FrameModel(fe_model)
    warnings += fm.warnings
    log.append(f"Assembled {len(fm.elements)} frame + {len(fm.shells)} shell elements, {len(fm.active_nodes)} nodes, "
               f"{fm.ndof} DOF ({int(fm.restrained.sum())} restrained), nnz(K) = {fm.K.nnz}.")
    log.append(f"Sparse LU factorisation done ({'regularised - MECHANISM' if fm.regularized else 'OK'}).")
    fm.prepare_stations([c["id"] for c in fe_model.get("load_cases", [])])
    cases = {}
    for c in fe_model.get("load_cases", []):
        r = fm.solve_case(c["id"], n_stations)
        if meta:
            r = merge_case(r, meta)
        else:
            r.pop("_shell_fe", None)
            r.pop("shells", None)
        eq = r["equilibrium"]
        log.append(f"Case {c['id']}: sum applied Fz = {eq['applied'][2]:.3f} kN, sum reactions Fz = "
                   f"{eq['reactions'][2]:.3f} kN, force error {eq['force_error']:.2e} kN, moment error "
                   f"{eq['moment_error']:.2e} kNm -> {'EQUILIBRIUM OK' if eq['ok'] else 'EQUILIBRIUM FAILED'}")
        for w in r["warnings"]:
            w = {**w, "case": c["id"]}
            warnings.append(w)
        cases[c["id"]] = r
    # Member loads (as applied to each element) for inspection / load visualisation
    member_loads = {}
    for ld in analysis_model.get("loads", []):
        if ld["kind"] in ("dist", "point"):
            member_loads.setdefault(ld["element"], []).append(ld)
    dt = time.perf_counter() - t0
    log.append(f"Analysis completed in {dt * 1000:.0f} ms.")
    return _r({
        "ok": not any(w["level"] == "error" for w in warnings),
        "warnings": warnings,
        "log": log,
        "elements": merge_element_info(fm.element_info(), meta) if meta else fm.element_info(),
        "mesh": _mesh_out(meta),
        "slab_model": "shell" if slab_shells else "tributary",
        "unstable_dofs": sorted(set(fm.unstable_dofs)),
        "tributary": tributary,
        "member_loads": member_loads,
        "nodal_loads": [l for l in analysis_model.get("loads", []) if l["kind"] == "nodal"],
        "cases": cases,
        "solver": {"type": "3D linear static, Euler-Bernoulli frame" + (" + MITC4 flat shells" if meta else "")
                           + ", 6 DOF/node, sparse LU (SuperLU)",
                   "ndof": fm.ndof, "nnz": int(fm.K.nnz), "time_ms": dt * 1000},
    })


def _mesh_out(meta):
    if not meta:
        return None
    out = {"size": meta["mesh_size"], "nodes": meta["mesh_nodes"], "groups": meta["groups"]}
    if meta["wall_base"]:
        out["wall_base"] = meta["wall_base"]          # wall id -> nodes on the ground that no support of the model holds
    if meta["wall_rows"]:                             # axes of the walls: the frame of res["cases"][c]["wall_cuts"]
        out["wall_axes"] = {k: {"ex": w["ex"].tolist(), "n": w["n"].tolist(), "mid": w["mid"].tolist(), "L": w["L"], "z0": w["z0"], "z1": w["z1"]}
                            for k, w in meta["wall_rows"].items()}
    return out


__all__ = ["analyze", "ModelError"]
