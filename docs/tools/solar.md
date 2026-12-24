# Solar panels on an existing roof (ติดโซลาร์บนหลังคาเดิม)

Loads → Solar panels (โซลาร์บนหลังคา). Backend `backend/structural/solar.py`, dialog `frontend/src/components/tools/SolarTool.tsx`,
tests `backend/tests/test_solar.py`.

The model must be the building as it stands today. The tool adds the panels, checks every member without and with them, and
finds the largest uniform panel load. The same way it can check any other added roof load given in kg/m² (ceiling, insulation, new sheeting).

## Input

| Input | Meaning |
|---|---|
| Panel load, kg/m² | Panels, rails, clamps and ballast per m² of roof **surface** (along the slope). User value; the 12 to 18 in the dialog is only a hint |
| Where | Whole roof, one side (the way it slopes), or a rectangle in plan with grid lines or coordinates |
| Leave out the roof live load | Off by default. On: the live load under the panels is taken away with a negative live case `PVLL` |
| Extra wind | 0 by default: ASSUMED that panels parallel and close to the roof take no wind of their own. Uplift and pressure act normal to the roof in every wind combination (`PVU`, `PVD`) |

## Method

1. **Roof surface.** Warehouses and portal frames: purlin lines joined by rafters or top chords; each line takes half the sloped distance to
   its neighbours (ASSUMED one-way sheeting). Generated houses: the bands of the generator's own roof covering, hips, valleys and sheds included.
   Generated trusses: top chord panel points. RC: the slabs with role `roof`, or horizontal slabs with nothing above them.
2. **Loads.** Load case `PV`, type superimposed dead load. It gets the dead load factor in every combination. Where that factor is 1.0 or less
   and wind or seismic acts, a copy without panels (`…-noPV`) is kept, so the worse of the two governs.
3. **Checks.** One linear analysis gives both states. Steel: `steel_design` for every member. Deflection and drift: `serviceability`.
   RC: the real bars are unknown, so the bars selected for the loads **before** the panels are taken as the existing bars (ASSUMED) and the new
   forces are compared with their capacity. RC roof slabs the same way.
   A slab that is only partly covered gets the panel weight spread over the whole slab (ASSUMED); a strip at midspan can bend it almost twice as
   much as that, and the tool says so.
4. **Largest panel load.** Repeated full checks with the panel load scaled until the highest ratio of the items that feel the panels is
   1.0 (0.998 to 1.0), for strength and for deflection; the lower one is reported and the strength value is confirmed by one more run. The search stops
   at 200 kg/m². Items over 1.0 before the panels give 0; the value for the other items is then shown as well.
   The extra wind is not scaled with the weight. If no panel weight brings every item to 1.0 or less against it, the answer is 0. If the roof only
   passes because the panels hold it down, the tool says so.
5. **Supports.** The table lists D + L and, when extra wind is entered, its uplift and pressure on every support for the anchors and footings.

"Add the PV load case to the model" writes the cases, loads and combinations to the model. A new run replaces them. Wind loads generated later keep
`PV` with the dead load factor; seismic cases made before the panels do not have their mass (the tool warns): make the seismic loads again; run the tool again after that to restore the copies without panels and the extra wind.

## Checked by hand (tests)

Default Thai warehouse 20 × 30 m, rise 2 m, 15 kg/m²: surface 2 × √(10² + 2²) × 30 = 611.9 m², weight 9,178 kg = sum of the reactions.
Interior purlin: w = 15 × 2.5495 m = 38.2 kg/m, added moment wL²/8 at L = 6 m (× 1.4 in 1.4D + 1.7L). The before and after ratios equal those of the ordinary
design run on the two models. A new run at the reported largest load gives 1.00 ± 0.01.

## Not covered

Clamps, rails, roof sheeting and its screws, connections, footings (the added support loads are listed), point loads from feet or ballast on slabs,
corrosion and changes on site, lattice vaults and domes. Torsion in RC beams that pass the torsion threshold only with the panels is reported, not checked.
Members the design modules do not cover are listed as not checked.

## Permit background, not legal advice

Ministerial Regulation No. 72 B.E. 2568 (2025) is reported (Tilleke & Gibbins, November 2025) to treat rooftop solar up to 20 kg/m² as not a building
modification, without an area limit, engineer's certificate or notice; above that a permit is needed. Confirm it in the Royal Gazette text.
The exemption says nothing about whether a roof is strong enough.
