# Overhead crane: runway beam and column loads (เครนโรงงาน)

**Tools → Overhead crane runway and column loads** (`backend/structural/crane.py`, `POST /api/tools/crane`,
`/api/tools/crane/sheet`, `/api/tools/crane/apply`). Top running bridge crane, simply supported runway beams of H or I section.

## Loads
| Item | Default | Applies to | Source |
|---|---|---|---|
| Wheel loads | estimated: `[bridge/2 + (C + trolley)(S − a)/S] / n` | per wheel | statics; **the maker's wheel loads replace it (preferred)** |
| Vertical impact | pendant 10 %, cab or remote 25 %, hand geared 0 % | vertical wheel loads | ASCE 7-16 §4.9.3 |
| Lateral | 20 % of rated capacity + trolley and hoist, half on each runway | top of the rail | ASCE 7-16 §4.9.4 |
| Longitudinal | 10 % of the maximum wheel loads | along the runway | ASCE 7-16 §4.9.5 |

The percentages were compared with the same clauses in a building code online (Massachusetts 780 CMR 1607.12.2 to 1607.12.4); the ASCE 7-16
text itself was not opened. ASCE 7-22 is reported to tie the impact to the service class of the crane. All are inputs.

The crane is a live load: 1.4D + 1.7L (Thai), 1.2D + 1.6L (ASCE 7) or 1.35G + 1.5Q. EN factors are used with AISC resistances.

## Runway beam (AISC 360-16 LRFD)
- **Moment:** exact. For every group of neighbouring wheels on the span, a wheel and the resultant are placed at equal
  distances from midspan. Two equal wheels: `P(L − s/2)²/2L`, or `PL/4` when only one wheel governs (s > 0.586 L).
- **Shear and column reaction:** a wheel at the support (influence line; both neighbouring spans for the column).
- **Checks:** F2/F3 with Cb = Cb(F1-1) / 1.4, at most 1.0, because the wheels stand on the top flange and tip the beam (an energy solution of
  seven H sections gave 0.79 to 0.96 of F2-4 with Cb = 1.0); Fy of SS400 by thickness (235 MPa above 16 mm);
  H1-1b with the lateral force on the top flange alone (Zt = tf·bf²/4, AISC Design Guide 7
  approach); longitudinal force as axial force plus its couple (H1-1); G2 shear; web local yielding J10.2 and crippling J10.3
  with a bearing length of 2 × rail height (ASSUMED); deflection without impact, vertical L/600 (CMAA A–C), L/800 (D),
  L/1000 (E, F), lateral L/400. These are the limits of AISC Design Guide 3 as quoted in a metal building handbook; some makers ask for L/1000.
- **Suggested size:** every H and I size of the catalogue is checked; the lightest that pass are listed.

## Crane load cases on the model
- Pick the bay between two column lines, the bracket level, the eccentricity e and the loaded frame. The columns are split at
  the bracket level. Their steel design lengths (K·L, Lb) stay those of the undivided column, with Cb = 1.0.
  RC columns keep the unbraced length of the undivided column too, with Cm = 1.0.
- Four cases per frame: hook near the left or the right runway, lateral force in either direction. Longitudinal cases are optional.
- Every wheel load is shared between two frames by the simple-span runway beams, so a case carries the whole crane and its load.
  The bracket eccentricity and the height of the rail give moments at the column node.
- The weight of the runway beams and rails goes into the SDL case (or DL).
- Combinations: each combination with live load is copied once per crane case with the live load factor. Not with earthquake.
- The cases have the type `crane`, not `live`: only one acts at a time, and `live` cases are summed in the L-alone deflection
  check and in the service reactions.
- Using the tool again replaces the crane cases, loads and combinations.

## Not checked
Fatigue (needs the number of load cycles: AISC 360 Appendix 3, Design Guide 7), web sidesway buckling (J10.4), bearing
stiffeners (ASSUMED at the supports), rail and clips, brackets and welds, end stops and bumper force, two cranes on one runway,
channel caps, continuous runway beams. The height of the rail above the flange is neglected in the lateral check.

## Tests
`backend/tests/test_crane.py`: closed forms and a separate sliding-train envelope, wheel loads and one H section worked by hand
from the TIS table properties, equilibrium and position of the resultant of every case after analysis, combinations, column
splitting. No published worked example was available to compare with.
