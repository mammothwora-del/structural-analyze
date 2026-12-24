# Seismic details of concrete frames and walls (เหล็กเสริมเหนียวต้านแผ่นดินไหว, มยผ. 1301/1302-61 ข้อ 5.2)

**RC reinforcement and details → Seismic details (เหล็กต้านแผ่นดินไหว)** (`backend/structural/ductile.py`, `ductile_wall.py`; `POST /api/design/ductile`).
Designs and checks the hoops of beams and columns, the beam-column joints, the strong column and the special walls. The same bars go to the drawings,
the bar schedules, the quantities, the PDF report, the Thai calculation sheet and CHECK ALL.

The rules below were read from the text of DPT 1301/1302-61 chapter 5.2 (the 171-page PDF, 2561).

## Which level
The level follows the lateral system chosen in **Loads → Seismic loads** (Table 2.3-1). It can also be set by hand in the tab
(`model.ductile = {"frame", "wall"}`).

| Level | Frame | Walls |
|---|---|---|
| Ordinary (ธรรมดา) | 5.2.6: two continuous bars top and bottom, short columns for shear | strength design only |
| Intermediate (ความเหนียวปานกลาง / จำกัด) | 5.2.7 | – |
| Special (ความเหนียวพิเศษ) | 5.2.8 beams, 5.2.9 columns, 5.2.10 joints | 5.2.11 |

A model without a seismic load case is drawn as before. When the seismic loads were not made with DPT 1301/1302-61 and no level is chosen, the details are
reported **not covered**.

## Rules that are designed and checked
| Part | Intermediate | Special |
|---|---|---|
| Beam bars | 5.2.7.3.1: Mn+ ≥ 1/3 Mn− at the joint face, 1/5 along the beam | 5.2.8.1, 5.2.8.2: size limits, ρ up to 0.025, Mn+ ≥ 1/2 Mn−, 1/4 along the beam |
| Beam hoops in 2h | 5.2.7.3.2: d/4, 8 db, 24 dh, 300 mm, the first at 50 mm | 5.2.8.3: the same limits, and a hoop leg at every other bar |
| Beam shear | 5.2.7.2: from Mn at both ends, or E × 2 | 5.2.8.4: from Mpr (1.25 fy), Vc = 0 where the sway part governs |
| Column hoops | 5.2.7.4: 8 db, 24 dh, half the smaller side, 300 mm over ℓo | 5.2.9.4: Ash of eq. 5.2-14 and 5.2-15, sx, legs up to 350 mm apart |
| Column shear | 5.2.7.2 | 5.2.9.5: from Mpr of the column |
| Strong column | – | 5.2.9.2.2: ΣMnc ≥ 6/5 ΣMnb, bars are added up to 4 % |
| Joint shear | 5.2.7.5: φVn, φ = 0.85, 1.7 / 1.25 / 1.0 √fc' Aj | 5.2.10: the beam bars at 1.25 fy |
| Bars in the joint | hooks for fy by ACI 318-95 12.5 (the standard gives no length) | 5.2.10.4 hooks; 20 db through interior columns |

Special walls: distributed steel and two curtains (5.2.11.2), shear (5.2.11.4), boundary elements where the stress of the gross section is above 0.2 fc' up to
where it is below 0.15 fc' (5.2.11.6.3), their length and hoops (5.2.11.6.4), and the ends of walls without boundary elements (5.2.11.6.5).

The program may use smaller beam bars, more bottom bars, more column bars, and other hoops than the design for strength. It does **not** change the size of members: a joint or a column that is too small is
shown as **N.G.** with its ratio and the column size that would be enough for the joint.

## Choices where the text is open
- **Joint shear counts the side bars.** Figure 5.2-5 shows top and bottom bars only. Side bars for torsion yield too, and the beam strength used for the shear of the column includes
  them, so they are counted in the pull. This is safer, and it makes small columns with deep, twisted beams fail the joint check sooner. Slab bars are not counted there.
- **Vc = 0 in beams (5.2.8.4.2).** The printed text asks for the whole shear to come from the sway; the half of ACI 318 and of 5.2.9.5.3 is used (safer).
- **c1 of eq. 5.2-6 is not defined.** The larger side of the column is used.
- **5.2.11.6.4 (3)** leaves out one of the hoop equations for boundary elements. Both are kept (safer).
- **5.2.11.6.5** is printed for walls that need boundary elements; ACI 318 has it for walls that do not. It is applied to walls without them.
- **Wall shear has no φ in the text.** φ = 0.60 of ACI 318-95 9.3.4.1. The limit 2.12 √fc' is used for every wall.
- **Displacement method 5.2.11.6.2** is not used; the stress rule 5.2.11.6.3 is used for all walls.
- **Laps.** The drawings give the hoop spacing over beam laps (d/4, 100 mm, 5.2.8.2.3). Laps and DB12 hanger bars for inner hoop legs are not in the quantities.

## Not checked
These clauses are listed in the tab, in the report and on the drawings, never as a pass:
- 2.3.5: the frame of a dual system takes at least 25 % of the seismic force.
- 2.5.3, 5.2.9.4.5: overstrength forces of columns under walls that stop above the ground.
- 2.11.5, 5.2.2: members outside the seismic system at the design displacement.
- 5.2.3, 5.2.4: piles. 5.2.5: columns beside masonry walls (short columns; masonry is not in the model).
- 5.2.7.4.3, 5.2.9.4.1 (1): spiral columns. 5.2.11.7: coupling beams. 5.2.12: flat plates in the frame.
- 5.2.11.5.2: the flange of walls that meet at a corner is not counted; this is reported at the wall.
- Section 5.1 (steel structures).

Equations that come from ACI 318-95 were **not compared with the printed text of EIT 1008-38**, and the results were not compared with ACI 318-14 chapter 18.

## On the drawings
Beam and column schedules with the hoops of the hinge zones and of the middle, hooks of 135°, crossties; a sheet for every kind of joint with its hoops and hooks;
boundary elements of walls; general notes with the clauses. The column schedule of a tall building is split over several tables. A failed check is red with its ratio and keeps the set at PRELIMINARY.

## Tests
`backend/tests/test_ductile.py` (25): moment strengths by a separate strain-compatibility calculation, hoop spacing and shear by hand for the three levels, joints, strong column,
special walls and their boundary elements, quantities, drawings, report, calculation sheet, CHECK ALL and the API.
