"""Empty model with a grid, for drawing the members by hand in the 3D view (``type: "blank"``).

Grid lines and levels to snap to, load cases and combinations of the standard, and a set of sections to draw with. The
sections, the support type and the footing size are starting values, not designed. There are no loads but the self-weight.
"""
from __future__ import annotations

import string

from .generator import STEEL_BY_STD, _cum, _sec_name, default_combinations
from .sections import MATERIALS
from .steel_catalog import CATALOG, as_section

BLANK_DEFAULTS = {
    "type": "blank",
    "x_spans": [4.0, 4.0, 4.0],
    "y_spans": [4.0, 4.0],
    "story_heights": [3.0, 3.0],
    "standard": "TH",
    "support": "fixed",
    "footing": {"B": 1.5, "L": 1.5, "t": 0.45},
    "allowable_bearing": 100.0,
}
CONCRETE_BY_STD = {"TH": "TH-fc240", "EN1990": "C30/37", "ASCE7": "C30/37"}
# id: (b, h) of the concrete sections, or the catalogue size of the steel ones
CONCRETE = {"COL": (0.25, 0.25), "BM": (0.2, 0.4), "SB": (0.2, 0.3)}
STEEL = {"SCOL": "H 150x150x7x10", "SBM": "H 200x100x5.5x8", "PUR": "LC 100x50x20x2.3", "BR": "CHS 60.5x3.2",
         "CH": "SHS 75x75x3.2", "WEB": "SHS 50x50x2.3"}
#: section that each drawing tool starts with
START = {"column": "COL", "main": "BM", "secondary": "SB", "rafter": "SBM", "purlin": "PUR", "brace": "BR", "chord": "CH", "web": "WEB"}


def _letters(k: int) -> str:
    return string.ascii_uppercase[k] if k < 26 else string.ascii_uppercase[k // 26 - 1] + string.ascii_uppercase[k % 26]


def generate_blank(params: dict | None = None) -> dict:
    p = {**BLANK_DEFAULTS, **(params or {})}
    for k, what in (("x_spans", "X span"), ("y_spans", "Y span"), ("story_heights", "storey height")):
        v = [float(x) for x in p[k] or []]
        if not v or min(v) <= 0:
            raise ValueError(f"give at least one {what}, larger than 0")
        p[k] = v
    if p["support"] not in ("fixed", "pinned"):
        raise ValueError("support must be 'fixed' or 'pinned'")
    std = p["standard"]
    conc, steel = CONCRETE_BY_STD.get(std, "C30/37"), STEEL_BY_STD.get(std, "S355")
    sections = {}
    for k, (b, h) in CONCRETE.items():
        s = {"shape": "rect", "b": b, "h": h, "material": conc}
        sections[k] = {**s, "name": _sec_name(s)}
    sizes = {e["name"]: e for e in CATALOG}
    for k, name in STEEL.items():
        sections[k] = as_section(sizes[name], steel)
    xs, ys, zs = _cum(p["x_spans"]), _cum(p["y_spans"]), _cum(p["story_heights"])
    cases = [{"id": "DL", "name": "Dead load (self weight)", "type": "dead", "self_weight": True},
             {"id": "SDL", "name": "Superimposed dead load", "type": "sdl"},
             {"id": "LL", "name": "Live load", "type": "live"}]
    return {
        "name": "Drawn model", "units": {"force": "kN", "length": "m"},
        "settings": {"standard": std, "allowable_bearing": float(p["allowable_bearing"]),
                     "stress_limit_concrete": 0.6 * MATERIALS[conc]["fck"] * 1000, "stress_limit_steel": 1000.0 * MATERIALS[steel]["fy"],
                     "slab_model": "shell", "mesh_size": 0.5, "mesh_grading": True},
        "grid": {"x": [{"name": str(k + 1), "pos": v} for k, v in enumerate(xs)],
                 "y": [{"name": _letters(k), "pos": v} for k, v in enumerate(ys)],
                 "levels": [{"name": "Base" if k == 0 else f"L{k}", "z": z} for k, z in enumerate(zs)]},
        "materials": dict(MATERIALS), "sections": sections,
        "nodes": [], "elements": [], "slabs": [], "walls": [], "supports": [],
        "load_cases": cases, "loads": [], "combinations": default_combinations(std, {c["id"] for c in cases}, roof_live=False),
        "generator": {**p, "sections": START},
        "notes": ["Members drawn by hand. The sections listed at the start, the support type and the footing size are starting "
                  "values, not designed.",
                  "No loads are applied except the self-weight of the members (case DL): add the loads of the project."],
    }
