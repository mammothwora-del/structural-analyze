# Seismic loads (แรงแผ่นดินไหว, มยผ. 1301/1302-61)

**Loads → Seismic loads** (`backend/structural/seismic.py`, `seismic_hazard.json`). Equivalent static method of DPT 1301/1302-61, chapters 1 to 3.
The tool writes the seismic load cases and their combinations to the model, and says which rules of the standard the building meets.

The values below were read from the text of the standard (171-page PDF, 2561).

## Input
- **Province and district (จังหวัด, อำเภอ).** Ss and S1 come from Table 1.4-1 (816 districts). Districts of the Bangkok basin give their zone
  (Fig. 1.4-5, ten zones). You can also type Ss and S1, choose a zone, or paste your own design spectrum.
- **Site class** A to E. Class D when there is no soil data (cl. 1.4.2). Not needed in the basin.
- **Lateral system** (Table 2.3-1), importance (Table 1.5-1), share of the live load in the weight.

Two districts are not in the table because they are newer than its list: เวียงเก่า (ขอนแก่น) and กัลยาณิวัฒนา (เชียงใหม่). Use the district they were part of.

## Method
| Step | Rule | Clause |
|---|---|---|
| Site factors, SDS, SD1 | Fa, Fv, factor 2/3 | Tables 1.4-2, 1.4-3; 1.4.4 |
| Damping | 5 % for concrete up to 60 m; 2.5 % for steel and for concrete above 60 m. For 2.5 % the spectrum is divided by 0.85; the basin has its own table | 1.4, 1.4.5.1, Table 1.4-4 |
| Design category ก to ง | The more severe of the two tables, with 5 % values. Only Table 1.6-1 when T < 0.8 Ts. In the basin: Table 1.6-1 up to T = 0.5 s, Table 1.6-2 above | 1.6 |
| Base shear | `V = Cs W`, `Cs = Sa I / R`, at least 0.01 | 3.2 |
| Period | `0.02 H` concrete, `0.03 H` steel; from the model at most 1.5 times that | 3.3 |
| Storey forces | `w h^k`, k = 1 up to 0.5 s and 2 from 2.5 s. Shared to the nodes by weight; no rigid diaphragm is assumed | 3.4 |
| Accidental torsion | 5 % of the plan width, both sides. In ค and ง with torsional irregularity × Ax (1 to 3) at every storey | 3.5.2, 3.5.3 |
| Combinations (Thai) | `0.75(1.4D + 1.7L) + 1.0E` and `0.9D + 1.0E` | 2.5.2 |
| Two directions | 100 % + 30 % in category ง. The 30 % has no accidental torsion | 2.6.3 |
| Drift | `Cd δe / I`, with I of beams × 0.35, columns × 0.70, slabs × 0.25, walls × 0.35 | 2.8.3, 3.7 |

## Rules that get a PASS or a FAIL
- **Lateral system.** An ordinary RC frame is allowed in ข only. Ordinary steel frames, ordinary braced frames and steel without seismic detailing are not allowed in ง.
  Limited-ductility (intermediate) frames up to 40 m and ordinary shear walls up to 60 m are allowed in ง with the seismic force **× 1.4 for strength**: the program puts the 1.4 in the
  combinations, not in the drift (cl. 2.3.1.2).
- **Static method** (Table 2.7-1), using the height, number of storeys, importance and torsional irregularity.
- **Torsion in plan** (cl. 2.4.2.1): edge drift against the average, for storeys with a floor slab.
- **Storey drift** (Table 2.11-1, "all other structures": 0.020, 0.015, 0.010 for importance I-II, III, IV) and **P-Delta** (cl. 3.8, θ up to 0.1).

**ตรวจทั้งหมด** (Check all) repeats these rules with the members as they are now. It says so when the weight of the model has changed by more than 2 % since the loads were made.

## Choices made in the program
- For 2.5 % damping the standard gives a lower Sa below T0 on the curve of the dynamic method. The program keeps the flat part from T = 0, which is not smaller.
- Basin spectra are linear between the periods of the table.
- The period from the model uses gross stiffness, which gives a shorter period and not a smaller force.
- Drift is taken at the worst column, not at the centre of mass.
- Walls count as cracked (0.35). The same factor is used for the torsion constant of beams and columns.
- For a dual system of limited-ductility frame and ordinary walls the lower height limit (40 m) is used.

## Not included
Response spectrum and time history analysis (chapter 4), Ω0 combinations for walls or columns that stop above the ground,
soft storey, mass, set-back and re-entrant corner irregularities, distance to the neighbour building, precast walls, foundation flexibility, non-structural parts,
soil liquefaction, site class F.

The hoops, joints, strong columns and special walls of chapter 5.2 are a separate step that uses the system chosen here: see [seismic-detailing.md](seismic-detailing.md).

## Tests
`backend/tests/test_seismic.py`: the published Chiang Mai example (Fa, Fv, SDS and SD1 with 2.5 % damping), storey forces by hand, equilibrium after analysis, portal stiffness with cracked members,
Ax and θ by hand, the 1.4 rule, combinations, and spot checks of the district table.
