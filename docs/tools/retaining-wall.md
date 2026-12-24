# RC cantilever retaining wall (กำแพงกันดิน คสล.)

Design → Retaining (กำแพงกันดิน). A stand-alone calculation of a 1 m strip of wall. It needs no model and changes none.
Units: m, t/m³, kg/m² (surcharge), t/m² (soil pressure), ksc.

Code: `backend/structural/retaining_wall.py` (calculation), `retaining_wall_draw.py` (drawings), `retaining_wall_sheet.py` (Thai sheet),
`frontend/src/components/tools/WallTool.tsx`. Tests: `backend/tests/test_retaining_wall.py`.

## Method

**Earth pressure.** Rankine active pressure on the vertical plane at the end of the heel, cohesionless backfill, even ground slope β,
uniform surcharge. The resultant is parallel to the slope, so it has a vertical part, which is counted.

**Water (optional).** Hydrostatic behind the wall, buoyant soil below the water level, no water in front. Uplift under the base falls
linearly from the full head at the heel to zero at the toe and is counted in the overturning moment.

**Stability, service loads.**

| Case | Surcharge | Used for |
|---|---|---|
| A | behind the heel plane only, so its weight does not help | overturning, sliding |
| B | also over the heel, with the soil on the toe | bearing pressure |

Eccentricity and bearing use the larger value of the two cases. If the base opens (e > B/6), the pressure is a triangle: qmax = 2N/3a.
Passive pressure in front is off by default. If it is switched on, it is multiplied by a factor (default 0.5).
A shear key adds passive depth, so it does nothing while passive pressure is off (the tool says so). With a key, sliding is also checked on
the level of the underside of the key: friction tan φ of the foundation soil, weight of the soil between, and active pressure down to that level.
The smaller factor of safety counts, so a very deep key does not raise it without limit.

**Piles instead of soil.** Rigid cap, vertical piles in two or more rows, P = N/Σn + M·x/Σn·x². The horizontal load is shared equally.
Checks: compression, uplift, horizontal load per pile, punching.

**Strength, EIT 1008-38 (ACI 318-95).** 1.4 dead load and soil weight, 1.7 earth and water pressure and surcharge, 0.9 on dead load that helps.

- Stem: cantilever, 1.7H, pressure over the height of the soil at the back of its foot. Minimum steel 10.5, or 4/3 of the steel required.
- Toe: the larger of 1.7 × service bearing pressure less 0.9 × slab weight, and the bearing pressure in equilibrium with the factored loads
  (1.4D + 1.7(H + L), 1.4D + 1.7H, 0.9D + 1.7H, ACI 15.2.1). If the factored resultant falls in front of the base, the whole load is put at the
  end of the toe and the tool says so. Shear at d from the stem.
- Heel: factored weight above less the bearing pressure in equilibrium with the same factored loads, largest value over the whole heel,
  for 1.4D + 1.7(H + L), 1.4D + 1.7H and 0.9D + 1.7H. "Neglect it" leaves the bearing pressure out, which gives a much thicker base.
- Key: full passive pressure × 1.7.
- Hooks and straight lengths of the main bars, distribution bars, lap length for the stem bars.

**Suggest dimensions** tries base widths in 5 cm steps and takes the narrowest one that passes every check with your soil values.
It is a starting proposal. It works for a base on soil only.

## Assumptions to confirm

- Soil values, allowable bearing pressure, base friction and safe pile loads are inputs. Take them from the soil investigation.
- Without a water level the backfill must stay drained: weep holes and a filter.
- Main stem bars run the full height. No curtailment is designed.

## Not checked

Global slope stability, settlement, drainage, compaction pressure, earthquake, crack width, movement joints, point or line loads near
the wall, lateral bending of the piles.

## How it was checked

- The default wall is worked out by hand in the tests: loads, moments, factors of safety, bearing pressure, stem bars, toe and heel moments.
- The cantilever wall example in B. M. Das, *Principles of Foundation Engineering* (6 m stem, 10° backfill) is repeated by hand in a test and
  agrees with the tool. The printed results quoted there (FS 2.98, e 0.406 m, q 189.2 / 45.99 kN/m²) are from memory: **compare them with the
  book before citing them.**
- Pile loads: ΣP and ΣP·x equal the applied load and moment, service and factored.
