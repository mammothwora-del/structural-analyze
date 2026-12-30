# Lip channel purlins (แปเหล็กตัวซี)

**Design → Purlins (แปตัวซี)** (`backend/structural/purlin.py`, member checks in `coldformed.py`, dialog
`frontend/src/components/tools/PurlinTool.tsx`; `GET /api/tools/purlin/options`, `POST /api/tools/purlin`, `POST /api/tools/purlin/sheet`).
Picks or checks a C-lip purlin without a 3D model and prints a Thai calculation sheet. The same member checks (AISI S100-16 LRFD) run on
lip channels in the 3D model with the AISC and Thai EIT steel design; EN 1993 reports them as not covered.

## Input
| Input | Default | Meaning |
|---|---|---|
| Span, spacing, slope | 6.0 m, 1.0 m, 10° | spacing is measured along the slope |
| Spans | 1 | 1, 2 or 3 equal spans; continuous means one piece, or splices that carry the full moment |
| Sag rods per span | 1 | brace the purlin sideways and against twist |
| Roofing | 5 kg/m² | without the purlin, which is added |
| Live load | 0.5 kN/m² (the regulation asks for at least 50 kg/m²) | per m² of plan |
| Wind up / down | none | strength-level pressure from Loads → Wind loads (DPT 1311-50); type it, uplift often governs |
| Steel | SSCS400, Fy 245 MPa | grades and yield strengths of the TIS 1228 draft: SSCS330 205, SSCS400 245, SSCS490 285, SSCS540 400; or your own Fy |
| Size | lightest that passes | every supplier size of the catalogue is checked; a least thickness can be set |

## Method
- **Loads:** normal to the roof `(D s + w) cos α + L s cos² α ± W s`, parallel to it `(D s + w) sin α + L s cos α sin α`.
  Combinations: 1.4D + 1.7L, 0.75(1.4D + 1.7L) + 1.6W, 0.9D + 1.6W (Ministerial Regulation B.E. 2566, clause 7). Live load on every pattern of loaded spans.
- **Moments:** three-moment equation, constant EI. Normal to the roof between rafters, parallel to it between rafters and sag rods.
- **Strength, AISI S100-16 effective width method:** F2 lateral-torsional buckling, F3 local, F4 distortional; H1.2 two axes; G2.1 shear; H2 bending
  with shear. φb 0.90, φv 0.95. Corners with an inside radius of 1.0 t, which reproduces the supplier's areas.
- **Deflection:** effective inertia at the service stress. L/240 live, L/180 total, L/240 wind (editable).
- **Under uplift** the bottom flange is in compression and is braced only at the sag rods. The factor R of I6.2.1 is used only when you type it.

## Assumed
- The sheeting is screwed to the top flange and braces it. Untick this for clip-fixed (boltless) sheets or tiles.
- Sag rods hold the purlin against sideways movement and twist. A rod near the top flange alone does not do that.
- The purlin carries all of the load parallel to the roof; the load does not twist the section.

## Not checked
Web crippling at the rafters (use a cleat bolted through the web), screws, cleats, laps, the sag rods and their anchorage at the ridge, bolt holes.
Edge-zone wind suction counts only if you type the edge-zone pressure.

## Tests
`backend/tests/test_coldformed.py`: effective widths, distortional and lateral-torsional buckling worked by hand, elastic buckling stresses against a
finite strip program, supplier areas within 0.3 %, continuous-beam coefficients, one purlin worked by hand, lightest size, API.
