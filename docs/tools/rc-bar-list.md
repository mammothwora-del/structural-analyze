# Bar cut list of the reinforced concrete work (รายการตัดเหล็กเส้น)

**เอกสาร > รายการตัดเหล็ก** (Documents > Bar cut list): `backend/structural/bar_list.py`, `bar_shapes.py`, `bar_cutting.py`, `bar_list_out.py`;
`POST /api/bar-list`, `/api/bar-list/xlsx`, `/api/bar-list/pdf`.

Every designed bar of footings, ground beams, columns, beams, slabs, stairs and walls with its mark, size, grade, shape, outside dimensions, cut length,
number and weight; a plan for cutting them from the stock bars you can buy; and the order. Nothing is designed here: sizes and spacings come from
the designs, the shapes from the detail drawings.

## Cut lengths
* Along the centre line of the bar: legs up to the sharp corners less 2 r tan(a/2) - r a at every bend, r = D/2 + db/2. Rounded up to 10 mm (your choice).
* Bend diameters of EIT 1008-38 (ACI 318-95) 7.2: 6 db for main bars, 8 db above DB25, 4 db for stirrups and ties.
* 90° hooks with 12 db after the bend, 135° hooks of stirrups and ties with 6 db and at least 75 mm.
* Dimensions in the sketches are outside to outside, mm. An angle is how far the bar is bent from straight.
* Marks: 1xx footings, 2xx ground beams, 3xx columns, 4xx beams, 5xx slabs, 6xx stairs, 7xx walls. Bars that are cut and bent alike within one kind of work
  have one mark.

## Where bars run and where they are lapped
| Bar | Rule |
|---|---|
| Beams | Bars run through the supports of the line (BL-1 ... of the drawings) and are hooked at its ends. Where the bars change, each runs Ld past the support. No bar is cut off inside a span: the design gives no cut-off points |
| Laps of beam bars | Class B, 1.3 Ld. Top bars in the middle third of a span, bottom bars at the supports. Frames with seismic hoops: outside 2h from the supports |
| Columns | From a 90° hook on the mat of the footing to a hook under the top. A lap at mid-height of every storey as on the drawings, or only where the stock bar ends (your choice) |
| Slabs | Bottom bars from beam to beam; one top bar over a shared beam for both panels; top bars hooked into the beam at the edge of the floor |
| Footings, stairs, walls | As on their detail drawings; starter bars of walls in their footing |

Places of laps are practice (assumed), with all bars of a layer lapped at one place.

## Cutting plan
Buys the least length of bars: first-fit decreasing, then column generation and an integer programme over the patterns (`scipy.optimize`). The lower bound that no plan
can beat is shown beside the result. A cut takes no length (shear). Offcuts of 1 m or more count as usable (your choice).
The whole job is cut together, or every kind of work and floor by itself, to order in stages.

## Your input
Stock lengths for all sizes and for single sizes. **It starts with 10 m.** TIS 20-2559 and TIS 24-2559 do not fix a length: ask your supplier.
The settings are saved with the project.

## Against the BOQ
The BOQ measures main bars node to node, without laps, hooks and waste. The last tab shows by bar size how much more the cutting plan buys. One button puts these
percentages into the BOQ as allowances; nothing is changed without it.

## Shown as a warning
Parts that fail or have no design (left out; one switch adds failing parts as provisional), hooks that do not fit into their support, laps outside the usual zone,
beam ends on steel columns, columns without a footing, sloping beams (no anchorage at the ends).

## Not included
Bar supports, spacers and chairs, ties that hold the column bars in the footing, extra hoops at laps, hanger bars for inner stirrup legs, bars across the top bars
of slabs, bars at openings, slab on grade, lintels and secondary posts, pedestals of steel columns.

## Files
Excel in Thai with three sheets (order, bending list with a picture of every shape, cutting plan); weights and totals are live formulas. PDF, A4 landscape, in Thai or
English, with the shapes and the cutting strips to scale.

## Tests
`backend/tests/test_bar_list.py`: cut lengths of hooks, stirrups, crossties and bent bars by hand; laps inside their zones and no piece longer than the stock bar; the plan against
an exact search in 25 small cases and against the lower bound in a large one; numbers of stirrups, ties and mats equal to the take-off of the BOQ; column and
beam bars of the default house from end to end; options, failing parts, seismic frames, walls, Excel, PDF and API.
