# Quantities of reinforced concrete work (ถอดปริมาณงานโครงสร้าง คสล.)

**เอกสาร > ราคา BOQ** (Documents > BOQ, cost), tick "Reinforced concrete work" (`backend/structural/rc_quantities.py`, `POST /api/boq` and
`/api/boq/xlsx` with `options.rc`). Concrete, formwork and bars by size for footings, ground beams, columns, beams, slabs, stairs and walls.

## Rules of measurement (each joint is counted once)
| Part | Concrete | Formwork |
|---|---|---|
| Footings | B × L × t | four sides |
| Footings under walls | plan area of the strips (counted once where two cross) × t | sides around the strips |
| Columns | full height, node to node, through the joints | sides less the beams, slabs and walls that touch them |
| Beams | b × h between column faces, or the face of the beam that runs through | soffit and both sides below the slab, less the beams that frame in |
| Slabs | thickness × area between beam faces, to the outer face of a wall below | soffit and open edges |
| Stairs | waist, landing and triangular steps | soffit, risers and both sides |
| Walls | thickness × area between columns, below the beam or slab | both faces |

**Bars** are the ones the program designed (the same as on the typical details). Main bars of beams and columns: node to node. Stirrups and ties: clear
length / spacing + 1, centre-line length plus two hooks of 6 db (at least 7.5 cm, practice). Footing, slab, stair and wall bars: lengths on their
details; vertical wall bars: storey height, plus the hooked part in the footing. Where two strips cross, both mats run through. Masses: nominal kg/m of TIS 20 and TIS 24.

## Your input
Percentages per bar size for laps, anchorage and waste, percentages for concrete and formwork, tie wire, nails, sand, excavation depth and working space,
material and labour prices. All start empty or at zero, because the BOQ counts bars node to node. The [bar cut list](rc-bar-list.md) works out laps, hooks and waste
and can put its percentages here with one button. Lean concrete starts at 5 cm
with 5 cm beyond the footing (as drawn on the footing detail, ASSUMED).

## Parts that fail
They keep their concrete and formwork. Their bars are left out of the totals and listed in red with the reason; one switch adds them.

## Excel
Four sheets in Thai: the bill (materials, labour, total), bars by size, and two measurement sheets with one line per kind of piece. The bill reads the
measurement sheets with formulas, so a changed count, percentage or price recalculates. Steel sheets follow when the model has steel members.

## Not included
Slab on grade, lintels and secondary posts, masonry, openings, props, pumping, curing, overheads, profit and VAT. Extra
vertical bars at the corner of two walls are not counted. Round or inclined columns: section × length, without joint deductions.

## Tests
`backend/tests/test_rc_quantities.py`: volume and formwork of 14 frames (corners without columns, crossing beams of unequal depth, beams across a
panel, cantilevers, walls, flat slab) and of the default house against the measured union of the solids, within 0.01 % and 0.05 %.
Stirrups, footing bars, excavation, allowances and prices by hand. The workbook of the default house was recalculated in LibreOffice: every
quantity and cost equals the program's. Walls and their footings: `tests/test_wall_outputs.py`.
