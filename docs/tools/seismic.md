# Seismic loads (แรงแผ่นดินไหว, DPT 1301/1302-61)

**Loads → Seismic loads** (`backend/structural/seismic.py`). Equivalent static method. The tool writes the seismic load cases and
their combinations to the model and lists storey weights, forces, shears, drift and P-Delta.

## Input
- **Hazard, always your figures from the standard:** Ss and S1 of the district with the site class, or points (T, Sa) of a design spectrum, for
  example of a Bangkok basin zone. No district table is built in.
- **Structural system** (R, Ω0, Cd), importance factor, share of the live load in the weight, accidental eccentricity (5 %).

## Method
- `V = Cs W`, `Cs = Sa(T) I / R`, at least 0.01. `T = 0.02 H` (concrete) or `0.03 H` (steel); a period from the model is capped at 1.5 times that.
- `Fx = Cvx V` with `w h^k`; k = 1 up to 0.5 s and 2 from 2.5 s. Forces go to the nodes in proportion to the weight they carry. No rigid
  diaphragm is assumed.
- Drift: elastic drift × Cd / I against the chosen limit.

## What the values rest on
- **Checked against published papers that use the standard:** V, Cs, the 0.01 floor, T, k, and Fa, Fv and the factor 2/3 for Chiang Mai.
- **ASCE 7-05 values, to compare with the DPT text:** R, Ω0 and Cd, drift limits, design category limits, the 1.5 cap, the vertical term 0.2 SDS D.

## Not included
Response spectrum and time history analysis, irregularity checks, ductile detailing (hoops, joints, strong column and weak beam), non-structural parts,
soil liquefaction, site class F.

## Tests
`backend/tests/test_seismic.py`: the Chiang Mai example of the paper, storey forces by hand, equilibrium after analysis, combinations.
