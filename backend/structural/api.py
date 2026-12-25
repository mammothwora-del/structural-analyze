"""FastAPI application exposing the generator and the solver."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import bar_list_out, check_all, column_loads, crane, ductile, purlin, retaining_wall, seismic, solar
from .analysis import _r, analyze
from .generator import DEFAULTS, generate as generate_structure
from .structures import LATTICE_DEFAULTS, SPACE_DEFAULTS, TRUSS_DEFAULTS, WAREHOUSE_DEFAULTS
from .sections import MATERIALS, section_properties
from .solver import ModelError

app = FastAPI(title="Structural Analyze API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
for _tool in (check_all, column_loads, purlin, retaining_wall, solar, crane, seismic, ductile, bar_list_out):      # each tool module has its own routes
    app.include_router(_tool.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/defaults")
def defaults():
    return {"generator": DEFAULTS, "truss2d": TRUSS_DEFAULTS, "warehouse": WAREHOUSE_DEFAULTS,
            "space_truss": SPACE_DEFAULTS, "lattice_roof": LATTICE_DEFAULTS, "materials": MATERIALS}


@app.post("/api/generate")
def generate(params: dict | None = None):
    try:
        return generate_structure(params or {})
    except (KeyError, ValueError, IndexError) as exc:
        raise HTTPException(400, f"Invalid generator parameters: {exc}") from exc


@app.post("/api/section-properties")
def section_props(section: dict):
    try:
        return section_properties(section).as_dict()
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/analyze")
def run_analysis(model: dict):
    try:
        return analyze(model)
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid model: {exc!r}") from exc


@app.post("/api/stability")
def run_stability(req: dict):
    """{"model": {...}, "load": case or combination id, "kind": "buckling" | "pdelta", "n_modes": 4, "n_seg": 4}"""
    from .analysis import _r
    from .stability import buckling, pdelta
    try:
        model, load = req["model"], req["load"]
        if req.get("kind", "buckling") == "pdelta":
            return pdelta(model, load, n_seg=int(req.get("n_seg", 2)))
        return _r(buckling(model, load, n_modes=int(req.get("n_modes", 4)), n_seg=int(req.get("n_seg", 4))))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc!r}") from exc


@app.post("/api/design/steel")
def run_steel_design(req: dict):
    """{"model": {...}, "code": "AISC360" | "EC3" | "EIT" (default from the model's standard)}"""
    from .steel_design import steel_design
    try:
        return _r(steel_design(req["model"], req.get("code") or None))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc!r}") from exc


@app.post("/api/design/steel/suggest")
def run_steel_suggest(req: dict):
    """{"model": {...}, "code": ..., "target": 1.0, "groups": {"COL": "keep" | "lock" | "H" | "SHS" | "RHS" | "CHS"},
    "limit_slenderness": true, "check_deflection": false, "limits": {...}, "wind_factor": null}"""
    from .steel_sizing import suggest_sections
    try:
        return _r(suggest_sections(req["model"], req.get("code") or None, float(req.get("target") or 1.0), req.get("groups") or {},
                                   limit_slenderness=bool(req.get("limit_slenderness", True)),
                                   check_deflection=bool(req.get("check_deflection", False)),
                                   deflection_limits=req.get("limits") or None,
                                   wind_factor=_opt_float(req.get("wind_factor"))))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc}") from exc


def _opt_float(v):
    return None if v in (None, "") else float(v)


@app.post("/api/design/deflection")
def run_deflection(req: dict):
    """{"model": {...}, "limits": {"floor_live": 360, "floor_total": 240, "roof_live": 240, "roof_total": 180,
    "drift_multi": 400, "drift_single": 200}, "wind_factor": 1.0}  (limits as L/n; all optional)"""
    from .serviceability import deflection_checks
    try:
        return _r(deflection_checks(req["model"], None, req.get("limits") or None, _opt_float(req.get("wind_factor"))))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc}") from exc


@app.post("/api/loads/wind")
def run_wind(req: dict):
    """{"model": {...}, "params": {"zone": "1"|"2"|"3"|"4A"|"4B", "importance": "low"|"normal"|"high"|"very_high",
    "exposure": "A"|"B", "internal": "1"|"2"|"3", "use_tf": true, "ridge": "auto"|"x"|"y", "roof_slope": null,
    "all_corners": false, "replace": true}} -> {"model", "summary"} (DPT 1311-50 low-rise method)"""
    from .wind import generate_wind
    try:
        return _r(generate_wind(req["model"], req.get("params") or {}))
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Wind loads could not be generated: {exc}") from exc


@app.post("/api/boq")
def run_boq(req: dict):
    """{"model": {...}, "options": {"allowance": 0, "currency": "THB", "prices": {"steel" | family: price per kg},
    "concrete_price": price per m3, "rc": {options of rc_quantities.py}}} -> quantities by section, family and member type,
    with "rc" also concrete, formwork and reinforcement by category"""
    from .boq import quantities
    try:
        return _r(quantities(req["model"], req.get("options") or {}))
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Quantities could not be calculated: {exc}") from exc


@app.post("/api/boq/xlsx")
def run_boq_xlsx(req: dict):
    """Same request as /api/boq; returns an Excel workbook with live formulas."""
    from .boq import boq_xlsx
    try:
        data = boq_xlsx(req["model"], req.get("options") or {})
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Quantities could not be calculated: {exc}") from exc
    name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (req["model"].get("name") or "model"))[:60]
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}-BOQ.xlsx"'})


@app.post("/api/design/connections")
def run_connections(req: dict):
    """{"model": {... "connections": {"base_plate": {...}, "truss_column": {...}}}} -> base plate and truss-to-column
    joint checks for every ultimate combination (sizes are the user's input; see connections.py)."""
    from .connections import connection_checks
    try:
        return _r(connection_checks(req["model"]))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Connection checks could not be run: {exc}") from exc


@app.post("/api/design/foundations")
def run_foundation_design(req: dict):
    """{"model": {...}, "options": {"type": "auto" | "spread" | "piles", "grade": "SD40", "cover": 0.075, ...},
     "rc_options": {...}} -> RC footing design with bar sizes, checks and detail drawings (SVG); see footing_design.py.
    Options are merged over model["foundation_design"]."""
    from .api_util import with_thai_notes
    from .calcsheet_footing import thai_notes
    from .footing_design import design_foundations
    try:
        return _r(with_thai_notes(design_foundations(req["model"], req.get("options") or {}, req.get("rc_options") or {}), thai_notes))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Footing design could not be run: {exc}") from exc


@app.post("/api/design/slabs")
def run_slab_design(req: dict):
    """{"model": {...}, "options": {"grade": "SD40", "bars": [...], "cover": 0.02, "top_ext": 0.30, "strip": 0.5, ...}}
    -> RC slab design per panel type: FEM strip moments, coefficient-method hand check, bars, checks and detail
    drawings (SVG); see slab_design.py. Options are merged over model["slab_design"]."""
    from .api_util import with_thai_notes
    from .calcsheet_slab import thai_notes
    from .slab_design import slab_design
    try:
        return _r(with_thai_notes(slab_design(req["model"], req.get("options") or {}), thai_notes))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Slab design could not be run: {exc}") from exc


@app.post("/api/design/stairs")
def run_stair_design(req: dict):
    """{"model": {...}, "options": {"grade": "SD40", "bars": [...], "cover": 0.02, "moments": "max" | "fem", ...}}
    -> RC stair design (flight + half landing strips): FEM and simply supported moments, bars, checks and the section
    drawing (SVG); see stair_design.py. Options are merged over model["stair_design"]."""
    from .api_util import with_thai_notes
    from .calcsheet_stair import thai_notes
    from .stair_design import stair_design
    try:
        return _r(with_thai_notes(stair_design(req["model"], req.get("options") or {}), thai_notes))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Stair design could not be run: {exc}") from exc


@app.post("/api/design/walls")
def run_wall_design(req: dict):
    """{"model": {...}, "options": {"grade": "SD40", "bars": [...], "cover": 0.02, "layers": "auto", ...}} -> RC wall design per type:
    bars, checks and detail drawings (SVG); see wall_design.py. Options are merged over model["wall_design"]."""
    from .api_util import api_errors, with_thai_notes
    from .calcsheet_wall import wall_notes_th
    from .wall_design import wall_design
    with api_errors("The wall design"):
        return _r(with_thai_notes(wall_design(req["model"], req.get("options") or {}), wall_notes_th))


@app.post("/api/design/wall-footings")
def run_wall_footing_design(req: dict):
    """{"model": {...}, "options": {"B", "t", "rows", "pile_step", "gap", "type", "grade", ...}} -> footings under the walls on the ground
    (strips on soil or pile caps along the walls) with sizes, bars, checks and drawings (SVG); see wall_footing.py. Options are merged
    over model["foundation_design"] and model["wall_footing"]."""
    from .api_util import api_errors, with_thai_notes
    from .calcsheet_wall import wall_footing_notes_th
    from .wall_footing import design_wall_footings
    with api_errors("The design of the footings under walls"):
        return _r(with_thai_notes(design_wall_footings(req["model"], req.get("options") or {}), wall_footing_notes_th))


@app.post("/api/design/typical")
def run_typical_details(req: dict):
    """{"model": {...}, "rc_options": {...}} -> typical reinforcement details of every RC part that was designed (footings,
    columns, beams, slabs, stairs) with a schedule and drawings (SVG); see typical.py."""
    from .rc_design import GRADES
    from .typical import typical_details
    try:
        opt = req.get("rc_options") or {}
        for k in ("main_grade", "tie_grade"):
            if k in opt and opt[k] not in GRADES:
                raise ValueError(f"unknown rebar grade {opt[k]!r}")
        return _r(typical_details(req["model"], opt))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Typical details could not be made: {exc}") from exc


@app.get("/api/sections/catalog")
def section_catalog():
    """Standard steel section sizes (nominal dimensions in m, area in m², mass in kg/m)."""
    from .steel_catalog import CATALOG, FAMILIES
    return {"families": FAMILIES, "sections": CATALOG}


@app.post("/api/design/rc")
def run_rc_design(req: dict):
    """{"model": {...}, "options": {"main_grade": "SD40", "tie_grade": "SR24", "cover": 0.04, ...}}"""
    from .rc_design import GRADES, rc_design
    try:
        opt = req.get("options") or {}
        for k in ("main_grade", "tie_grade"):
            if k in opt and opt[k] not in GRADES:
                raise ValueError(f"unknown rebar grade {opt[k]!r}")
        return _r(rc_design(req["model"], opt))
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc!r}") from exc


@app.post("/api/import/dxf")
def import_dxf_file(req: dict):
    """{"dxf": text of an ASCII DXF file, "options": {"units": "auto", "material": "steel", "support": "fixed", ...}}"""
    from .dxf_import import DXFError, import_dxf
    text = req.get("dxf")
    if not isinstance(text, str):
        raise HTTPException(400, "Send the DXF file as text in the field 'dxf'")
    if len(text) > 50_000_000:
        raise HTTPException(413, "DXF file larger than 50 MB")
    try:
        return import_dxf(text, req.get("options") or {})
    except DXFError as exc:
        raise HTTPException(400, f"Could not import the DXF file: {exc}") from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Could not import the DXF file: {exc!r}") from exc


@app.post("/api/report")
def make_report(req: dict):
    """{"model": {...}, "include": {...}, "steel_code": "", "rc_options": {...}, "image": base64 PNG, "project": {...},
     "lang": "en" | "th"}

    Re-runs the analysis and the designs on the server and returns a PDF."""
    from .report import ReportError, build_report
    try:
        pdf = build_report(req["model"], req.get("include"), req.get("steel_code") or None, req.get("rc_options"),
                           req.get("image"), req.get("stability_load") or None, req.get("project"),
                           lang=req.get("lang") or "en", deflection=req.get("deflection") or None,
                           boq=req.get("boq") or None)
    except (ModelError, ReportError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc!r}") from exc
    name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (req["model"].get("name") or "model"))[:60]
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}-report{"-th" if req.get("lang") == "th" else ""}.pdf"'})


@app.post("/api/drawings")
def make_drawings(req: dict):
    """{"model": {...}, "rc_options": {...}, "steel_code": "", "info": {title block fields, "title", "date"},
     "include": {"foundation", "framing", "elevations", "members", "details", "steel"} (each true unless given), "status": "preliminary" | "approval" | "construction",
     "lang": "th" | "en"}

    Structural drawings as an A3 PDF. Re-runs the analysis and the designs; parts that fail keep the set at PRELIMINARY."""
    from .drawings import DrawingError, build_drawings
    from .rc_design import GRADES
    from .report import ReportError
    try:
        opt = req.get("rc_options") or {}
        for k in ("main_grade", "tie_grade"):
            if k in opt and opt[k] not in GRADES:
                raise ValueError(f"unknown rebar grade {opt[k]!r}")
        pdf = build_drawings(req["model"], opt, req.get("steel_code") or None, req.get("info"), req.get("include"),
                             req.get("status") or "preliminary", req.get("lang") or "th")
    except (ModelError, ReportError, DrawingError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"The drawings could not be made: {exc!r}") from exc
    name = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in (req["model"].get("name") or "model"))[:60]
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}-drawings.pdf"'})


@app.post("/api/report/calcsheet")
def make_calcsheet(req: dict):
    """{"model": {...}, "info": {"title", "project", "owner", "location", "engineer", "license", "revision", "date"},
     "steel_code": "", "rc_options": {...}, "deflection": {...}, "sheets": "governing" | "none"}

    Thai calculation sheet report as one HTML document (the browser prints it to PDF). Re-runs analysis and designs."""
    from .calcsheet import CalcSheetError, build_calcsheet
    try:
        doc = build_calcsheet(req["model"], req.get("info"), req.get("steel_code") or None, req.get("rc_options"),
                              req.get("deflection") or None, req.get("sheets") or "governing")
    except (ModelError, CalcSheetError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        raise HTTPException(400, f"Invalid request: {exc!r}") from exc
    return Response(doc, media_type="text/html; charset=utf-8")


# Serve the built frontend (frontend/dist) when present.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(_dist / "index.html")
