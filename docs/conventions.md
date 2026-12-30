# Units and sign conventions

## Units
Internal (solver and saved model files): kN, m, rad. Material input: E in MPa, density in kN/m³.
The **Units** selector only changes display and input:
* SI: kN, kN·m, MPa, kN/m², kN/m, m, mm.
* Metric (MKS, Thai practice): tf, tf·m, ksc (kgf/cm²), kg/m², t/m², kg/m; 1 tf = 9.80665 kN.
* Imperial: kip, kip·ft, ksi, psf, ksf, kip/ft, ft, in.

## Global axes
Z is vertical (up). Gravity acts in −Z. Grid lines 1, 2, 3… are along X, A, B, C… along Y.

## Element local axes (`solver.local_axes`)
* local x: from node i to node j.
* Non-vertical members: local z lies in the vertical plane and points up; local y = z × x.
* Vertical members: local z = global +X, local y = z × x.
* Section width b is along local y, depth h along local z.
* Iy (major) is about local y (bending in the x–z plane); Iz (minor) about local z.

## Element end forces
`end_i`, `end_j` = [Fx, Fy, Fz, Mx, My, Mz] in local axes: the force/moment the **node exerts on the member**.

## Internal forces (diagrams)
Forces on the cut face of the i-side part (exerted by the j-side part):
* N > 0 tension.
* Sagging of a horizontal beam under gravity gives My < 0 (diagram drawn on the tension side).
* Obtained by statics of the free body [0, x] using end_i and the member loads — exact for the applied load shapes.
* All load cases of a member have the same stations (every load point of every case is one), so combinations add station by station.

## Deflected shape
Integrated from end i: u' = N/EA, θz' = Mz/EIz, v' = θz, θy' = My/EIy, w' = −θy.
The integrated values at end j are checked against the FE nodal solution (`end_check`).

## Default house sizes
Sizes of the default house were changed on 2026-12-23 so that every check of the program passes with the default loads, also with the balcony of the form (`tests/test_check_all.py`): footings 0.45 m
thick, stair waist 0.20 m, ground beams 0.20 × 0.55 m, beams under stair landings 0.20 × 0.50 m. They are starting values, not a design for a site.

## Load path quantities (`frontend/src/lib/loadpath.ts`)
* d: load-path direction (default gravity −Z when vertical load exists, otherwise the applied resultant).
* flow(x) = −(Rᵀ[N, Vy, Vz]) · d — force along d carried across the section; positive = toward end j.
* t_end = −(Rᵀ f_end) · d — positive: member delivers load to its node; negative: node delivers load into member.
* Member equilibrium: t_i + t_j = load applied directly on the member (exact).
* Node equilibrium: Σt + P·d + S·d + R·d = 0 (exact), S = force from slab/wall shells on the node.
* Slab/wall load flux (shell FEM): φ = −(d_x [n_x, n_xy] + d_y [n_xy, n_y] + d_z [v_x, v_y]) in panel axes, i.e. the
  traction on a cut projected on d, in kN/m. For a horizontal slab under gravity φ = (v_x, v_y).
* Trace up/down uses proportional sharing at nodes/members — an attribution convention (labelled in the UI).

## Shell elements (slabs and walls, Phase 2)
* Flat 4-node shell (`backend/structural/shell.py`): bilinear membrane + Reissner–Mindlin plate with MITC4 transverse
  shear (no shear locking), 2×2 Gauss, κ = 5/6. Drilling rotation: weak rigid-body-consistent penalty (γ = 10⁻³ G).
* Panel axes: z = normal (right-hand rule on the corner order; up for generated slabs), x = global X projected on the
  panel (global Y if the panel is perpendicular to X), y = z × x.
* Resultants per unit width: n_x, n_y, n_xy (tension +), m_x, m_y, m_xy (**+ = tension at the −z face**, i.e. sagging
  of a slab), v_x, v_y (force in +z on a face with outward normal +x / +y).
* Surface stresses: σ = n/t ± 6m/t²; σv = von Mises, max of top and bottom. Elastic, uncracked, no design check.
* Mesh (`backend/structural/mesh.py`): axis-aligned panels share global mesh lines (conforming mesh). Sloping
  rectangular panels with one pair of sides along a global axis (stair flights) take the global lines along that
  axis and their own division across it, so they share nodes with the panels and beams beside them. Beams and
  columns are split at mesh nodes on them and reported back under their own ids. Slab/wall nodal results are
  averaged per panel.
* A member under an axis-aligned panel, parallel to its sides, gets a mesh line of its own, and so does every member joint
  on a panel. A beam added under an existing slab therefore carries the slab exactly as if the slab had been divided at the
  beam (tested to 1e-5). A member under a slab that is not parallel to its edges is only joined at its ends: warning
  `beam_not_on_slab`. In tributary mode a slab loads the members on its edges only, so any member inside a panel gets the
  same warning.
* Panels that meet inside each other share nodes: a mesh line runs through a slab over a wall that ends under it, through a wall
  where another wall meets it (T), and at every column or beam that passes through a panel (braces and truss members pass
  through a hole). A member is also joined to a panel corner that lies on it, without being divided in the model.
* Slabs are modelled in the plane of the beam centrelines (no offset, no T-beam action). Wall base nodes get the
  wall's base support.

### Shell mesh size and grading
`settings.mesh_size` h is the target element size (0.1 m to 10 m). With `settings.mesh_grading` (default on) the
first two elements next to every panel edge are h/4 and h/2 wide (not below 0.1 m), then equal elements of at most h.
Beams sit on the panel edges, and the slab bends sharply next to them: with coarse elements there the slab is too
stiff along the beam, carries part of the beam's load to the columns itself, and the beam moments come out too low.

Convergence checks, beam bending moments in load case SDL (walls + finishes) on a two-storey room with one square
floor slab on four beams (slab 100 mm, beams 0.2 × 0.4 m), against a uniform 0.1 m mesh:

| Slab | uniform 1.0 m | uniform 0.5 m | graded 1.0 m | graded 0.5 m |
|---|---|---|---|---|
| 2.0 m | end −109 %, mid −21 % | −17 %, −1.5 % | −1.8 %, −1.8 % | −0.5 %, −1.2 % |
| 2.5 m | −65 %, −1.7 % | −13 %, −1.2 % | −2.0 %, −3.3 % | −0.5 %, −0.3 % |
| 3.0 m | −83 %, −1.9 % | −9.9 %, −0.7 % | −1.5 %, −2.3 % | −0.5 %, −0.5 % |
| 4.0 m | −57 %, −7.6 % | −6.7 %, −0.4 % | −1.4 %, −1.9 % | −0.4 %, −0.4 % |
| 5.0 m | −44 %, −1.7 % | −5.1 %, −0.3 % | −1.2 %, −1.4 % | −0.4 %, −0.3 % |

(negative = smaller than the converged value). On the generated models, largest difference over all beams relative
to the largest beam moment, against a graded 0.25 m mesh: default house uniform 1.0 m 23 %, uniform 0.5 m 3 %, graded
1.0 m 2.4 %, graded 0.5 m 0.4 %; default building uniform 1.0 m 16 %, graded 1.0 m 1.2 %. Column moments changed by
up to 3.3 % (uniform 1.0 m), roof steel members and displacements by less than 1 %. The error depends on the width of
the elements along the beams more than on their number: about 2 % at 0.25 m, 3-4 % at 0.375 m, 5-17 % at 0.5 m. A slab
panel whose elements along its edges are wider than 0.30 m gets a `coarse_mesh` warning.

The house generator uses 0.5 m graded (analysis about 8 s for the default house on the test machine), the building
generator 1.0 m graded.
Hogging slab moments over beams next to columns keep growing as the mesh is refined (point-support singularity), so
peak slab m⁻ values stay mesh-dependent. Frame members need no splitting for linear analysis (exact element loads;
results at 11 stations per member). Buckling and P-Delta subdivide them (4 and 2 segments): for the house, 8 and 4
segments changed the first three buckling factors and the P-Delta amplification by less than 0.1 %.

## End releases and trusses (Phase 3)
* `element.releases = {"i": [ux,uy,uz,rx,ry,rz], "j": [...]}` in **local** element axes, 1 = released. Only
  rotations can be released (translations raise a model error). Torsion released at both ends is kept at end i.
* `truss: true` (or `type: "truss"`) = releases i `[0,0,0,0,1,1]`, j `[0,0,0,1,1,1]`.
* Element stiffness and fixed-end forces are condensed: K* = Kcc − Krcᵀ Krr⁻¹ Krc, P* = Pc − Krcᵀ Krr⁻¹ Pr; the
  released end rotations are recovered after the solve for the deflected shape.
* A load on a truss member (e.g. self-weight) still bends it between its ends as a simply supported beam; the
  member stays pin-ended. Joint rotations with zero stiffness (all connected members pinned) are fixed and reported.
* Generated roof loads: planar and space trusses lump q × tributary length/area at the top nodes; the warehouse
  spreads q × purlin spacing as line loads on the purlins (sheeting spanning one way). All three are **assumed**.
* Bracing is linear elastic in tension and compression. No tension-only behaviour.
* Warehouse spans: `spans` (a list, or text such as "20, 15") replaces `span` × `n_spans`. With
  `roof_layout: "continuous"` one roof truss or rafter spans the full width. Its panel points include every inner
  column line, and the ridge for symmetric roofs. Each stretch between them gets equal panels, close to (mean span) /
  panels. Inner columns stop at the bottom chord, and the post above them stays a truss web. The truss is
  continuous over those columns, so the bottom chord next to them is in compression under gravity. That force
  comes out of the analysis and is not assumed. `roof_layout: "repeat"` (the default) keeps one roof per span.
* Warehouse long truss (`long_truss: true`, truss roofs with 2 or more spans): a Pratt truss along each inner column
  line (`long_truss_lines`, default all), between the frames. Top chord at the highest roof truss node on that line,
  bottom chord at the roof truss bottom chord, or at top − `long_truss_depth` when that is deeper.
  `long_truss_panels` panels per bay. `long_truss_columns`: `ends` keeps the inner columns only at the end frames,
  `alternate` at every 2nd frame, `all` at every frame. Where a column is left out, the column part above the long
  truss bottom chord becomes a truss vertical and the footing is removed. Diagonals slope down towards the middle of
  each stretch between kept columns (tension under gravity). Chords are continuous in bending, with torsion released
  at one end; webs are pin-ended. The top chord replaces the purlin on that line and carries the same assumed roof
  line load. Members carry `group: "LT-<line>"`, so the deflection check treats each long truss as a truss of its
  own (span between kept columns). Chord design settings: K<sub>y</sub> = K<sub>z</sub> = panels per bay, so the
  buckling length is one bay about both axes (out of plane the chords are braced only at the frames; conservative in
  plane). **Calculated**: the share of roof load the long truss takes. The roof trusses on both sides of the line
  share the top and bottom nodes, so they act as one truss continuous over the long truss, and the load divides by
  stiffness between the long truss and lines A/C (and the end-bay bracing). A detail where the trusses only bear on
  the long truss sends it more load than this model does.

## Buckling and P-Delta (`structural/stability.py`)
* Geometric stiffness of a frame member with axial force N (tension positive):
  K<sub>G</sub> = N ∫ (N<sub>v</sub>'ᵀN<sub>v</sub>' + N<sub>w</sub>'ᵀN<sub>w</sub>') dx with the cubic Hermite shape functions of the
  elastic element, plus N (I<sub>y</sub> + I<sub>z</sub>) / (A L) on the twist DOFs. Released ends are condensed with the same
  transformation as the elastic stiffness.
* Members are subdivided (buckling: 4 segments by default, P-Delta: 2). End releases stay at the member ends.
  Pin-ended members keep a small internal spring on the twist of the interior nodes (a pin-ended rod's twist carries no load).
* Buckling: (−K<sub>G</sub>) φ = μ K φ, α<sub>cr</sub> = 1/μ for the largest μ. Mode shapes are normalised to a maximum
  translation of 1 (dimensionless; the display scale is arbitrary).
* P-Delta: N from the previous iteration, until max |ΔN| / max |N| < 1e-5. The number of negative pivots of
  K + K<sub>G</sub> (Sylvester's law of inertia) detects a load above the lowest buckling load.
* P-Delta results are for one load case or combination: second-order results do not superpose.
* The moment diagram of a P-Delta result is that of the deflected member: the axial force N₀ of the last iteration times the
  deflection from the chord is added at every station, so it agrees with the second-order end moments.
* Shells (slabs, walls) contribute elastic stiffness only.

## What is calculated vs. assumed
| Item | Status |
|---|---|
| Frame displacements, reactions, end forces, N/V/M/T diagrams | Calculated (FEM, verified by tests) |
| Elastic extreme-fibre stress N/A ± My/Sy ± Mz/Sz | Calculated |
| Slab bending, membrane forces, deflection; shear walls | Calculated (shell FEM, verified by plate benchmarks) |
| Slab → beam load distribution | Slab analysis = Shell FEM: **calculated**. Slab analysis = Tributary: **assumed** 45° tributary areas; on a panel that is not a rectangle the strips are scaled to its area (total right, share of each beam approximate, warned) |
| Truss member forces, pinned-end members | Calculated (FEM with condensed end releases, verified against method of joints) |
| Roof load to truss nodes / purlins | **Assumed** tributary lumping (trusses) or one-way sheeting (warehouse) |
| Out-of-plane restraint of planar trusses | **Assumed** lateral restraint at every node (purlins/bracing not modelled) |
| Portal frame knees and ridge | **Assumed** rigid, no haunches modelled |
| Lattice roofs (vault, dome) | Linear FEM with rigid joints; linear buckling available in Stability mode; **snap-through / imperfection sensitivity NOT checked** |
| Lattice roof supports | **Assumed** pinned along the springing line (rigid ring beam / walls) |
| Bracing behaviour | Linear, tension and compression; **no** tension-only |
| Elastic critical load factors α<sub>cr</sub>, buckling modes | Calculated (eigenvalue buckling of the perfect elastic structure; verified against Euler) |
| P-Delta (second-order) displacements and forces | Calculated (geometric stiffness iteration; verified against the exact beam-column solution) |
| Imperfections, residual stresses, yielding, plate/shell buckling | **Not** included in the stability analysis |
| Footing soil pressure | **Assumed** rigid footing; linear pressure, no-tension (partial contact) pressure in the footing design |
| Wind / seismic loads of the model generators | **Simplified** (net pressure / ELF with user Cs), not code calculations; use the Loads step for DPT 1311 wind and DPT 1301/1302 seismic loads |
| Seismic loads, DPT 1301/1302-61 equivalent static method | Calculated with the tables of the standard: Ss, S1 and basin zones per district, Fa, Fv, R, Ω0, Cd, drift limits. Rules that are not evaluated are listed in `docs/tools/seismic.md` |
| Load combinations (Thai, EN 1990, ASCE 7) | Presets of the factors only; editable; verify against the edition in force. Thai: Ministerial Regulation B.E. 2566, clause 7, see "Thai loads" below |
| Thai live loads (Ministerial Regulation B.E. 2566, clause 11) | Minimum values as presets; the reduction by number of floors (clause 13) is **not** used, which is on the safe side |
| Strength reduction factors of concrete (same regulation, clause 8) | Only the higher set (0.90, 0.85, 0.70), allowed when construction standards and quality control of the materials are specified; the lower set (0.75, 0.70, 0.60) is **not** available |
| Stress ratio | vs. user-defined limit, **not** a design check |
| Steel member utilisation (AISC 360-16 LRFD, EN 1993-1-1, Thai EIT via AISC) | Calculated for the listed clauses only (verified against hand calculations); members outside them are reported **not covered** |
| Effective length factors K, unbraced length, Cb / C1 | **Assumed** K = 1.0 and unbraced length = member length unless set per member; Cb / C1 from the moment diagram |
| Hollow-section buckling curve (EN 1993) | **Assumed** cold-formed (curve c) unless the section says `fab: "hot"` |
| Connections, net section, web crippling, open-section torsion, seismic detailing of steel | **Not** checked |
| RC beam and column reinforcement (EIT 1008-38 / ACI 318-95) | Calculated for the listed clauses (verified against hand calculations); members outside them reported **not covered** |
| RC column slenderness | **Assumed** nonsway (braced), k = 1.0, Lu = member length |
| RC deflection and cracking; anchorage outside the drawings and the seismic details | **Not** designed |
| Seismic details of RC frames and special walls: hoops, joints, strong column, boundary elements (DPT 1301/1302-61 chapter 5.2) | Calculated for the listed clauses (verified against hand calculations) at the level of the lateral system; the clauses that are not checked are listed with every result ([seismic-detailing.md](tools/seismic-detailing.md)) |
| Seismic details: side bars counted in the joint shear, φ = 0.60 for the shear of special walls, c1 of eq. 5.2-6, DB12 hanger bars | **Assumed** where the text of the standard is open, on the safe side |
| RC wall bars and checks (straight walls of the shell model; ACI 318-95 14, 11.10, 10.12 as the base of EIT 1008-38) | Calculated for the listed clauses (verified against hand calculations and one published slender-wall example); the clause numbers were **not compared with the printed EIT text**; thickness is model **input** |
| RC walls: cover 20 mm, two layers from 200 mm, 2-DB16 at free ends, μ = 0.6 at joints, averaging over 1 m, cross walls as side support | **Assumed**, editable except the last |
| Lintels, deep beams, coupling beams, openings that are not in the model, second-order analysis over kLu/r = 100 | **Not** designed; such walls are reported **not covered** |
| Footings under RC walls (strips on soil, pile caps along the walls) | Calculated: width, thickness, bars and pile positions are chosen by the program; allowable bearing, pile size and safe load are **input** |
| Rigid footing under walls, openings up to 2.5 m bridged by the footing | **Assumed** |
| Sliding and settlement of wall footings, piles in tension, soil stiffness | **Not** checked |
| RC footing bottom bars and checks (spread footings, pile caps; EIT 1008-38 / ACI 318-95) | Calculated for the listed clauses (verified against hand calculations); footing sizes are model **input** |
| Footing bar spacing limits 10-30 cm, 90° hooks at every bar end, lean concrete, pile head embedment, FS overturning 1.5 | **Assumed** practice values, editable |
| Pile capacity, settlement, sliding, deep pile caps (strut-and-tie), top bars under uplift, combined footings | **Not** checked |
| RC slab bars and checks (flat rectangular panels; EIT 1008-38 / ACI 318-95) | Calculated for the listed clauses from the shell FEM moments (strip averages verified against a closed-form field); slab thickness is model **input** |
| Slab coefficient-method moments (EIT / ACI 318-63 Method 2) | Calculated hand check shown beside the FEM; design moments only with the "max" option or without FEM |
| Slab top-bar extension 0.30 × clear span, nominal top bars ½ As,min where the FEM gives no negative moment, 20 mm cover, spacing 10-30 cm | **Assumed** practice values, editable |
| Slab deflection by calculation, crack widths, openings, punching at columns without beams, pattern live loading in the FEM | **Not** checked |
| RC stair bars and checks (dog-leg flights with a landing between two beams; EIT 1008-38 / ACI 318-95) | Calculated for the listed clauses; design moments = larger of the shell FEM and the simply supported hand check (default); waist thickness is model **input** |
| Stair top-bar extension 0.25 × clear span, bars crossed at the knee, distribution DB10, 20 mm cover, spacing 10-30 cm | **Assumed** practice values, editable |
| Stair deflection by calculation, vibration, other stair forms (single flights, cantilever treads, spiral) | **Not** checked |
| Typical details: beam and column types | Calculated: every beam type is designed for the envelope of its members' demands; column types keep the designed bars. Members without a passing design are listed, not drawn |
| Typical details: stirrup hooks, bar bends, bars constant along the span | **Assumed** practice, not designed; anchorage, laps, cut-offs, joints and seismic hoops come from the seismic details when the model has seismic loads, else they are neither designed nor drawn |
| Deflection of beam spans, cantilevers and planar trusses; storey drift | Calculated (linear, gross sections; verified against 5wL⁴/384EI, PL³/3EI) |
| Deflection and drift limits (L/360, L/240, L/180, H/400, H/200) and the wind factor for deflection | **Assumed** defaults, editable |
| Vibration, ponding, long-term concrete deflection | **Not** checked (seismic drift: in the seismic load dialog and CHECK ALL) |
| Wind pressures, DPT 1311-50 low-rise method (q, Iw, Ce, CpCg Figure ข.1, Cpi) | Calculated from the standard's values (resultants verified by hand calculation) |
| Wind load path to the frame (walls to columns, sheeting to purlins), zone 5E/6E strip width | **Assumed** |
| Steel mass and concrete volume of the members (BOQ) | Calculated (centre-line lengths; table kg/m or area × density) |
| BOQ allowance and unit prices | **Input** by the user; none assumed |
| Concrete, formwork and bars of the RC work (BOQ) | Calculated by the rules of `docs/tools/rc-boq.md` (tested against the measured union of the solids); laps, anchorage and waste are **input** in % |
| Bar cut list and cutting plan of the RC work | Calculated by the rules of `docs/tools/rc-bar-list.md`; stock lengths are **input** (10 m to start with), the places of laps are practice (assumed) |
| Sizes and weights that the drawing toolbar offers first (sections, 120 mm slab, 200 mm wall, footings, masonry kg/m²) | **Assumed** starting values, not designed |
| Masonry walls | A line load on the beam below; no stiffness or strength is counted (**assumed**) |
| Force under concrete walls on the ground (Foundation loads table) | Calculated |
| Lip channel members and purlins (AISI S100-16 LRFD) | Calculated; top flange braced by screwed sheeting and sag rods that stop twist are **assumed** (`docs/tools/purlin.md`) |
| RC cantilever retaining wall | Calculated from the soil values the user types (`docs/tools/retaining-wall.md`) |
| Overhead crane loads and runway beam | Calculated; impact, lateral and longitudinal percentages are ASCE 7 defaults, editable; fatigue **not** checked (`docs/tools/crane.md`) |
| Solar panels on an existing roof | Calculated before and after; the existing bars of RC parts are **assumed** to be those the design selects (`docs/tools/solar.md`) |
| Check everything (F6) | Runs the design modules once; a part without a design is "not covered", never "passes" |
| Number of piles in the foundation load table | Service load / the safe load the **user** types, rounded up; footing weight as the user's % |

## Steel design (`structural/steel_design.py`)
* Design forces: linear superposition of the load-case results for each ultimate combination (combinations whose id
  or name contains SLS, SERV, service or characteristic are skipped). First-order forces.
* Axes: y = major (My, Vz), z = minor (Mz, Vy). Compression N < 0.
* Section properties for design ignore fillet and corner radii, except sizes from the supplier tables
  (`steel_tables.py`): those use the table's A, I and S; Z = Z_dims · S_table / S_dims; J, Cw and the shear centre from
  the dimensions. Flat widths of hollow sections are b − 3t.
* Channel (`shape: channel`, h, b, tw, tf): y = major axis (the axis of symmetry), z = minor; Sz is the smaller
  modulus (to the flange tips). Shear centre e = 3b'²tf / (6b'tf + h'tw) from the web centre-line, Cw =
  tf b'³ h'² / 12 · (3b'tf + 2h'tw) / (6b'tf + h'tw) with centre-line b' = b − tw/2, h' = h − tf.
* Equal angle (`shape: angle`, b, t): principal axes. y = u (major, along the axis of symmetry through the heel),
  z = v (minor). Su = Iu / (b/√2) (leg tips); Sv = Iv / max(√2·c, (b + t)/√2 − √2·c). The shear centre is at the
  heel: x0 = √2 (c − t/2). Set the member roll so that local y is the u axis.
* Channels and angles are singly symmetric about the major axis, so flexural-torsional buckling (AISC E4-3) couples
  torsion with major-axis buckling.
* Lip channel (`shape: lipchannel`, h, b, c, t): properties from the table (or square-cornered plates) in the analysis.
  AISC and EIT designs check it to AISI S100-16 LRFD (`coldformed.py`, see `docs/tools/purlin.md`); EN 1993: not covered.
* EN 1993 class: the worst class over all stations and combinations, ignoring actions below 1 % of the resistance.
* Member checks use the largest moments along the member with C_m from Table B.3 (linear and span-load rows, the larger of the
  α_s forms; 0.9 when K > 1 is set for that axis, 1.0 for LTB when Lb is not the member length). Cross-section checks are made at
  every station, with the reduced yield strength where V > 0.5 V_pl (6.2.10) and 6.2.9.1 (5), (6).
* C_b (AISC F1-1) and C1 (EC3) come from the moment diagram only when the unbraced length is the member's own length; otherwise
  (subdivided beams, braces between the ends) 1.0 is used. AISC C_b = 1.0 for a cantilever with a free end. A value set by the user wins.
* AISC 360 hollow sections: design wall 0.93 t (B4.2) unless the section has `t_design`; the Thai EIT option uses the nominal wall.
* SS400: Fy = 245 MPa up to 16 mm, 235 up to 40 mm, 215 above (JIS G 3101), when the material keeps the 245 MPa of the library.
* EC3 torsion of hollow sections: 2 A_m t f_y / (√3 γ_M0), added to the shear stress; flat bars are checked for LTB.
* A member's own `material` replaces that of its section in the analysis, the steel and RC design and the BOQ.

## Suggested steel sizes (`structural/steel_sizing.py`)
* A group is a section id. Every member of the group gets the same size, and the group's worst member governs.
* Candidates are standard sizes of the chosen family, lightest first, from `steel_catalog.py`. "Same shape" means:
  I to H + I-beam, channel to C, angle to L, box to SHS + RHS, pipe to CHS, lip channel to LC (not with EN 1993). The first candidate passes when every member of the group meets the target
  utilisation with the current forces and, if asked, KL/r ≤ 200 (members ever in compression) or L/r ≤ 300 (members
  only in tension).
* Repeat: analyse, size every group, until no group changes (at most 6 passes). A group that returns to a size it had
  in an earlier pass only moves to heavier sizes from then on (it keeps its current size while that still passes). The final model is then analysed and
  checked by `steel_design()`. Only that result is reported, as **calculated**.
* A group where even the largest size fails keeps the largest size and is flagged. A group for which no candidate can be checked (not
  covered by the code option) keeps its present size, with a note.
* With `check_deflection`, every pass also runs `deflection_checks()`. A span or storey with ratio r > 1 sets, for each
  section in it, a minimum of r × the current Iy or Iz (the axis of the deflection) or A (trusses). Candidates below it
  are skipped. The final deflection check of the final model is reported.

## Wind loads (`structural/wind.py`)
* u = across the ridge, v = along it. Walls: at every level, the outermost main columns (role column; not posts or balcony
  overhangs) of each column line, so stepped plans are loaded storey by storey. Each column carries ∫p over its tributary strip along
  the wall (kN/m), as a uniform load on every column element of the line, directed inwards for positive p. The height is measured
  from the ground: columns below it (footing depth of the generator) are not loaded. Gable triangles above the columns have zero height
  at the side walls. Roof faces that slope along the ridge (hip ends) are not loaded; the summary says so. Roof: purlin lines (role purlin; eave struts when there are none) on the
  upper roof profile; each carries two half strips (to the neighbour on each side), each with its own normal and zone.
  Several purlin lines at one position (two trusses meeting) share the strip.
* Sign: p > 0 towards the surface. Net p = Iw·q·Ce(h)·(CpCg − 2.0·Cpi).
* Case 1 W1/W2: wind ±u, end zones at v = min (W1) or v = max (W2). Case 2: wind ±v, end zones at the windward gable,
  zones 1/2 on the reference-corner side (u = min for +v, u = max for −v). "All corners" adds the mirrored variants.
* Load cases carry `sls_factor` = 0.75 / Iw / TF² (serviceability pressure / strength pressure), used by
  `sls_combinations` unless a wind factor is given.

## Deflection and drift (`structural/serviceability.py`)
* Beam span: chain of `type: beam` elements (roles rib, ring, arch, longitudinal, diagonal, lattice excluded) with the
  same role, turning less than 35° at each node; stops at a vertical support (one that restrains uz; lateral
  restraints do not count), at a truss, at a column that goes down from the node (a post standing on the beam is no support), or at a
  branch. A beam holds another one only where it is itself held: beams joined at their free ends by an edge beam stay cantilevers.
  Deflection at every result station = displacement − linear interpolation of the end displacements (cantilever: − root
  displacement), component perpendicular to the chord. Axis "y" (bending about local y, Iy) when the local-z component dominates.
* Truss: connected `type: truss` elements; planar when the plan offset from the principal line is ≤ max(5 % of the
  length, 0.3 m). Vertical deflection relative to the bracketing supports, limit on that support-to-support span.
* Drift: collinear column stacks (within 10°), split at the highest node of each level. Horizontal relative
  displacement / height. Multi-storey (any column with level ≥ 2): drift_multi, otherwise drift_single.
* Limits: "total" combinations use the total limit; "live" the live limit; "wind" the live limit for roof members only
  (roles purlin, eave, rafter, girt, roof beam, and trusses). Drift uses every serviceability combination.

## Project files, DXF import and PDF report

- `.sproj` = `{"format": "structural-analyze-project", "version": 1, "saved_at", "model", "settings"}`. Results are
  never saved, so an opened project is always recalculated by the current solver. A newer file version is refused.
- DXF (`structural/dxf_import.py`): coordinates scaled to m (`$INSUNITS` 1 in, 2 ft, 4 mm, 5 cm, 6 m; mm when absent).
  Nodes merged on a grid of the tolerance (default 5 mm). Split at end nodes lying on a member and, unless
  `connect_crossings` is false, at true 3D intersections (closest distance <= tolerance inside both lines). Columns are
  oriented bottom to top. Braces are pinned (ry, rz released; rx at end i) only at the ends of the drawn line and stay
  continuous through crossings, so an X-brace crossing node is stable. ASSUMED: default sections per type and material,
  supports at the lowest level, load case DL with self-weight, the standard's default combinations.
- PDF (`structural/report.py`, reportlab): everything is recomputed on the server from the model sent; the screenshot
  is the only thing taken from the browser. Labels: INPUT (model data), ASSUMED (defaults and simplifications),
  CALCULATED (analysis and design results). Greek letters are spelled out (alpha_cr, rho, phi): the fonts lack them.
  `lang="th"`: text from `structural/report_i18n.py` (missing keys fall back to English), Sarabun font, shaped with
  uharfbuzz (refused with a clear message if it is not installed). Thai words cannot be split inside a word, so table
  columns are widened to the longest Thai header word.
  Forces in kN, moments in kN·m; combination results are linear sums of the load-case results.
- Thai calculation sheet (`structural/calcsheet.py`, POST /api/report/calcsheet): one HTML document, fonts embedded as
  base64, A4 pages of fixed height printed by the browser (`@page { size: A4; margin: 0 }`). Long tables are split
  (30 rows per page; 26 on the summary). Units: 1 kN = 101.97 kg, 1 ksc = 98.0665 kN/m². Member sheets show the values
  of the steel and RC design results (capacities, KL/r, Fe, Fcr, Mp, Lp, Lr, Cb, H1 ratios) without recalculating them;
  only the labels with formulas (for example Fcr = 0.877 Fe when KL/r > 4.71√(E/Fy)) are chosen on the page from those
  values. Colours: yellow + blue = INPUT/ASSUMED, green = CALCULATED by the FEM, black = CALCULATED on the page.

## Drawing members (`frontend/src/lib/draw.ts`, `drawStore.ts`, `three/DrawLayer.tsx`, `components/DrawBar.tsx`)
The toolbar above the 3D view turns a line into members at once, or keeps it as a sketch line (`model.sketch`) that is
converted later. Sketch lines are saved with the project but are not analysed (info `sketch_lines` in the analysis).

* **Where the cursor is**: on a working plane (floor plan at a level, elevation on a grid line, or any height or position
  typed in). In "3 มิติ" there is no plane: only existing joints and members can be picked. The cursor catches, in this order,
  joints and line ends, grid crossings, middles and crossings of members, a member, a grid line, then steps of the chosen
  length. Points closer than 1 mm are one point; lines shorter than 50 mm are not drawn.
* **Joints**: the two ends of a line are always joined to what is there, and a member that an end lies on is divided at that
  point. With "ต่อจุดตัด" on, the line is also joined to the members that it crosses and the joints that it passes; off, they
  pass each other without contact (default for braces, so that an X brace is not joined in the middle). Parts that have a
  member between the same two joints already are left out.
* **Dividing a member**: the first part keeps the id, the second gets `-2`. The loads are divided at the point (same total, same
  shape), end releases stay at the old ends. The results do not change (tested).
* **Columns** run upwards and are divided at the levels. One that reaches the lowest level gets the chosen support and the footing
  size that most columns have (a starting size, not designed). Other members run along +x, or +y.
* **Ends**: beams rigid or hinged at the two ends of the drawn line (purlins start hinged), braces and truss members pinned at the
  two ends of the line. Parts of one line are continuous with each other.
* **Buckling lengths** (steel design; can be changed per member): beams = length of the part between joints, as in the generated
  models, i.e. a beam that frames in is taken as lateral support. Columns and braces = the whole drawn length between floors:
  a joint in between is not taken as a support. Truss members = between the truss members that meet them, in their plane only.
* **Sizes** are the ones chosen in the toolbar; what it offers first is a starting value, not designed. Members drawn have
  self-weight only: other loads are put on by hand.
* Joints that lie on a drawn member without being joined to it, and drawn ends that hold on to nothing, are counted in the
  toolbar and ringed in the view.
* **Slabs and walls**: see the next section.
* The blank model (`type: "blank"`, `backend/structural/blank.py`) has a grid, levels, load cases, combinations and starting
  sections, and no members.

### Drawing slabs and walls (`frontend/src/lib/panels.ts`)
A slab is a rectangle on a floor plan. A wall is a rectangle on an elevation, or a line on a floor plan that is given a height
("ถึงระดับ": concrete walls hang down to the level below as the columns do, masonry stands on the plan). Sides run along the global
x, y and z axes; the shortest side is 0.10 m. "4x3" + Enter gives the size.

* **Dividing**: a slab becomes one panel between the beams and walls that run right through the rectangle; a beam that stops inside
  does not divide it (the mesh still joins the two). A concrete wall becomes one panel per storey between the columns and beams
  in its plane. A building put together in this way gives the results of the same building from the generator (tested).
* **No panel twice**: where there is a slab or wall already, only the rest of the rectangle is added. A stair hole or door is left
  open by drawing round it. A rectangle over a panel that is not a rectangle itself is refused.
* **Slab loads**: self-weight from thickness and density, and the finishes and live load typed in the toolbar (0 at first: the slab
  then has its own weight only). Sides without a beam or wall under them are counted in the message.
* A slab on the lowest level is a suspended slab like any other. Slabs on grade are not modelled.
* **Concrete walls** are shell elements that carry vertical and horizontal load. On the lowest level they stand on a line of supports
  (fixed, pinned or none). Their bars and the footings under them are designed (see [RC wall design](#rc-wall-design-structuralwall_designpy)
  and the section after it) and CHECK ALL covers both. The force under each wall, between the column supports, is listed in the Foundation loads table (`wall_base_loads`); together with
  the supports it is the whole load of the model (tested). The share of a wall and of the columns at its ends is that of a base
  that does not settle: a column at the free corner of two walls can even show a small uplift. That is why
  the program designs the footing of the wall together with those columns.
* **Masonry** is a line load w × height in the superimposed dead load case on the first level beam at or below its foot, and
  nothing else: no stiffness, no strength, no infill effect on sway. The height is the one drawn: beam depth and openings are not
  taken off. A part without a beam under it is reported and not added; on the lowest level it stands on the ground and loads
  nothing. The load keeps its rectangle (`load.wall`), so it follows a beam that is divided later and is shown in the view.
  Wall loads of the house generator count as walls that are there already.
* Weights of masonry offered at first are starting values to be changed to the wall that is used, plaster included: half-brick 10 cm
  180 kg/m², full-brick 20 cm plastered 360 kg/m², concrete block 10 cm 150 kg/m² (100-150), 15 cm 180 kg/m² (170-180). Source: a
  Thai text on building loads, table 1-2 (<https://www.academia.edu/33694563/Loads>); it names no standard. No sourced weight was
  found for lightweight (AAC) blocks: the user types the one of the maker.

Tests: `frontend/tests/panels.test.ts` (rules), `backend/tests/test_draw_panels.py` (analysis of the drawn panels).

## House generator (`type: "house"`, `backend/structural/house.py`)
* `plan`: one bay map per storey, bottom to top. Row j = Y bay j (row 0 between grid A and B), character i = X bay i:
  `#` room (floor slab), `o` room with a floor opening (stair hole, double height: beams, no slab), `.` no room.
* A column stands at a grid point in a storey when a bay next to it has a room in that storey or any storey above,
  so upper columns always run down to a footing. `floating_columns: ["B2@2"]` starts the column on the floor-2
  beams instead (a beam must pass through the point, or the generator refuses).
* `footing_depth` > 0: ground beams on every grid line of the footprint at that height, stub columns below. The
  ground floor slab sits on them (`ground_slab: "suspended"`) or is on grade and not modelled.
* Roofs: the bays of a storey with no room above. Hip and gable roofs (`backend/structural/house_roof.py`) cover each
  connected group of those bays as one roof with equal pitch on every slope, whatever its rectilinear outline
  (L, T, U...): the surface is the straight skeleton of the outline. Each eave edge rises inwards at the pitch; its
  ends move along 45° lines (inwards at a convex corner: a hip; outwards at a re-entrant corner: a valley). Edges with
  no slope: gable ends (gable roofs: end edges with convex corners at both ends, no longer than the edges beside them;
  a tie with a side that could also be an end is decided by `ridge`), and walls, where the roof meets a room of the
  same storey under a higher roof (a steel beam follows the roof along that wall, on posts where it crosses a beam).
  Members: rafters perpendicular to each eave at `rafter_spacing` or less and on every grid line, continuous over the
  wall plate into the overhang; ridge beams, hip and valley rafters along the skeleton; king posts where the ridge
  crosses a beam line; purlins parallel to each eave every `purlin_spacing` (plan) and a fascia purlin at the
  overhang tip. Hip and valley overhangs run out to where the fascias meet. Rigid joints throughout (assumed).
  Shed roofs stay one plane per rectangle of roof bays, sloping away from the higher part of the house, with roof
  beams on posts on every grid line they cross.
* Roof loads: tiles and battens are not modelled. Each purlin takes the roof covering (per sloped area) and roof
  live load (per plan area) of its band of the slope: half-way to the next purlin, or up to the ridge, hip or valley
  (**assumed**: one-way spanning roof covering). The band area beyond a purlin's end (between it and a hip) is a
  nodal load at that end. On each purlin part (between two rafters) the band load is a linear load with the same total
  and centroid as the band profile: every load case of a member must keep two-point loads so that combinations share
  the result stations. The purlin loads add up to the plan area of the roof including the overhang (tested for L, T
  and U outlines).
* Walls: `wall_load` (per m² of wall) × storey height as a line load on the beams under the outside walls (or all
  bay edges), in case SDL. Gable-end walls and parapets are not included.
* Balconies: cantilever beams from the grid points of a beam line, an edge beam and a slab; floor live load
  `balcony_live_load`.
* Secondary beams (`backend/structural/house_details.py`): a slab bay whose shorter side is longer than
  `max_slab_span` (4.5 m, a starting value, **not** a code limit) gets equally spaced beams (section `SB`) across its
  longer side, as few as bring the panels' shorter side within the limit; `secondary_beams: ["x=6.0 A-B@2"]` adds
  others. The slab is split into panels between them. Rigid joints with the grid beams (monolithic, assumed).
* Walls off the grid: `inner_walls: ["x=2.0 A-C@2"]` puts a beam (`SB`) under the wall on that floor between the beams
  at its ends, splits the slab along it and loads it with `wall_load` × storey height. A wall on a grid line goes on
  the beams already there.
* Stairs (`stairs: "auto"`): one dog-leg stair in the bay below each floor opening (`o`, storey ≥ 2). Flight 1 rises
  on half of the bay width from the beam at the start line to a half landing (depth min(width/2, 0.4 × run)), flight 2
  returns to the floor beam at the start line; the landing sits on a landing beam between the columns at the far end,
  half-way up (the columns are split there). Shell mode: waist slab `stair_thickness` (15 cm) as sloping shells that
  share mesh nodes with the landing and the beams; steps as load (concrete riser/2 thick per plan area, risers ≤ 18 cm,
  case SDL); finishes `sdl` and `stair_live_load` (300 kg/m², a starting value) per plan area, applied on the sloping
  shells × cos θ. The shells are fixed to the beams, so the beams take the slab's end moments as torsion (compatibility
  torsion; no redistribution is applied in the RC design). Tributary mode: each half (flight + landing) spans one way
  from its floor beam to the landing beam (**assumed**), its end reactions are line loads on those beams; no torsion.
  The geometry (riser, going, angle) is reported in `model.stairs`; it is not checked against building regulations.
* Canopies: `canopies: [{floor, line, from, to, depth, height, thickness}]`, an RC slab cantilevering from a lintel
  beam (`SB`) between the columns of a grid line, `height` above that floor; loads `canopy_sdl` (50 kg/m²) and
  `canopy_live_load` (100 kg/m²), both starting values. Tributary mode: the canopy load goes on the lintel as a line
  load and its torsion on the lintel is not included.
* Load totals of stairs, secondary beams, walls off the grid and canopies are checked against hand calculations in
  `backend/tests/test_house_details.py`, in both slab modes.
* Wind and seismic: the same simplified generators as the building (net facade pressure lumped at the windward
  columns of each level above the ground beams; ELF with Cs, ground-beam level excluded). No wind on the roof.

## RC footing design (`structural/footing_design.py`)
- Footing sizes come from `support.footing` (B along X, L along Y, t); the footing is centred under the column. Options in
  `model.foundation_design` (type auto/spread/piles, grade, cover, bar sizes, spacing limits, fc', hooks, FS overturning).
- Type auto = pile cap when the piles in `model.connections.piles` are enabled (the default), else spread footing.
- Loaded area: RC column b × h projected on X/Y through the element's local axes; steel column = base plate or the pedestal when one
  is given. Under a base plate, flexure, one-way shear and punching all start halfway between the column face (true orientation of the
  section) and the plate edge (ACI 15.4.2 c, 15.5.2). A plate smaller than the column is flagged.
- With a pedestal the support is at the plate: column shears act at the pedestal height above the footing, and its weight is added.
- The weight of footing and pedestal takes the dead load factor of each combination (0.6 in 0.6 D + W). Overturning needs FS 1.5, or
  1.0 when the combination already reduces the dead load. When the model has no service combination with seismic load, D + 0.7 E,
  D + 0.75 (L + 0.7 E) and 0.6 D + 0.7 E are added (ASSUMED).
- One pile, or piles in one row, cannot take a moment across the row: that is reported and the footing is "not checked".
- Spread footing: soil pressure carries the column load plus the factored footing weight; the weight is taken off again
  at every section, so with full contact the design pressure is the column load alone. Partial contact is solved on a
  120 × 120 grid with no tension (verified against the triangular closed form). Two-way shear adds the eccentric-shear
  term of ACI 11.12.6 for both column moments. Service bearing and overturning use the service combinations of
  `foundations.service_combinations`.
- Pile cap: rigid-cap pile reactions from the column forces plus the cap weight × the combination's largest dead load
  factor; pile reactions at a section counted by ACI 15.5.4 (full beyond dp/2, none inside dp/2, linear between); piles
  treated as squares of side = pile size for punching perimeters (corner/edge perimeters cut at the cap edges).
- Bars: smallest size with spacing ≥ s_min, spacing rounded down to 2.5 cm and ≤ min(s_max, 3t, 45 cm); As ≥ ρt b t
  (SR24 0.0025, SD30 0.0020, SD40/SD50 0.0018); short direction of a rectangular footing uses the central-band spacing
  (15.4.4.2) over the full width. X bars are the bottom layer.
- Development: ld = 0.1509 (≤ DB20) or 0.1886 fy db/√fc' ≥ 30 cm; ldh = 0.0754 fy db/√fc' ≥ 8db, 15 cm; dowel
  ldc = 0.0754 fy db/√fc' ≥ 0.00427 fy db, 20 cm, without the As,req/As,prov reduction (conservative). Column bar size
  from the RC column design when available.
- Footings with the same size and column form one type (F1, F2, ...) designed for the largest demand of the group.

## RC slab design (`structural/slab_design.py`)
- Flat rectangular 4-corner panels; stairs and landings (`role` stair/landing or label "Stair…") are left to the stair
  design, other sloping or non-rectangular panels are reported not covered. An edge is supported when beams (or walls)
  cover ≥ 95 % of it, continuous when another panel shares more than half of it. 4 supported edges: two-way when
  S/L ≥ 0.5, else one-way; 2 opposite edges: one-way; 1 edge: cantilever; 3 edges: two-way from the FEM, no hand check.
- Design moments (user's choice 2026-12-21): shell FEM resultants per ultimate combination, turned into bar moments by
  Wood-Armer (bottom m + |mxy|, top m − |mxy|) in the panel axes, averaged over the middle strip (default 50 % of the
  width, trapezoid rule on 41 points of the nodal values). Positive: largest strip average in the span; negative: at the
  faces of the supporting beams (half the beam width from the edge). Same bars across the whole width.
- Hand check: Method 2 coefficients (cases 1-5, columns m = 1.0 … 0.5, linear between) with M = C w S², only for the
  edge types the panel has; cantilevers w L²/2. Option `moments: "max"` designs for the larger of the two. The FEM has
  no pattern live loading, so its positive moments can be well below the table (flagged below 70 %); flexible beams also
  lower the negative moments (flagged). Slab analysis = tributary: coefficient moments are used, labelled ASSUMED.
- Bars: short-span bars in the outer layers; smallest size with spacing ≥ s_min, rounded down to 2.5 cm and
  ≤ min(s_max, 2t two-way / 3t one-way main bars / 5t temperature bars, 45 cm); As ≥ ρt b t. One-way shear checked at
  the support face (conservative). Minimum thickness: two-way perimeter/180 ≥ 9 cm (Method 2 practice), one-way and
  cantilever ACI 318-95 Table 9.5(a) × (0.4 + fy/7030).
- One-way slabs and cantilevers span between their supported edges, also when that is the longer side: minimum thickness, main bars and the
  outer layer follow that direction (`main_axis`). The effective depth is that of each layer and face with its own bars; shear uses the
  smaller of the bottom and top depths.
- Panels with the same size, thickness, kind and support/continuity pattern form one type (SL1, SL2, ...) designed for
  the envelope of the group. Drawings (`slab_draw.py`) show one bar of each set with its spread and length.

## RC wall design (`structural/wall_design.py`)
- A wall is one storey of panels side by side in a vertical plane; a column on the line divides it. Walls with the same length, thickness, height
  and concrete form one type (WL1, WL2, ...). Thickness is model input, bars are chosen; options in `model.wall_design` (grade, bars, cover, spacing
  limits, layers, μ of the joint, averaging width).
- **In-plane forces**: N, V and M on every horizontal line of the mesh from the nodal forces of the shell elements above that line, so they are in exact
  equilibrium with the loads (tested). Columns at the ends keep their own forces and design.
- **Out-of-plane forces**: M, N and V per metre from the FEM, averaged over strips 1 m wide; |Mxy| is added (Wood-Armer).
- **Strength**: strain compatibility with every vertical bar (10.2, 10.3), 0.8 P0 cap, φ as for tied columns; in the plane, across it, and the sum of
  both ratios (linear contour, conservative). Across the wall the moment is magnified (10.12) with Cm = 1, at least the eccentricity 1.5 cm + 0.03 h, and the
  EI of the PCA notes for walls with little steel. Unsupported height = from floor to floor (a slab along half of the wall or a beam from the
  side), k = 1.0, or 2.0 when the top is free. Between two cross walls (each at least a fifth of that height long) that are closer than the floors, their
  distance counts instead (ASSUMED after 14.5.3). kLu/r over 100 is not covered. The empirical formula 14.5.2 is shown beside it as a hand check.
- **Shear**: in the plane 11.10 (Vc = 0.53 √fc' h d with d = 0.8 lw, reduced under net tension; horizontal bars for the rest, φVn at most 2.65 √fc' h d), across the
  wall 11.3, joint at the foot by shear friction 11.7 with 0.9 D.
- **Minimum steel** 14.3: SD40 (4000 ksc) is below the 60 000 psi of the lower values, so 0.0015 vertical and 0.0025 horizontal. Spacing at most 3 h and
  45 cm; two layers above 25 cm (the program starts at 20 cm); 2-DB16 at free ends and beside openings.
- On screen: Design > Walls (ผนัง), or the button in the panel of a selected wall; a CHECK ALL row opens it too.
- **Not covered** (listed with the reason, never passed): a cover that leaves no room for the bars, panels that span between supports (lintels, deep beams), walls shorter than 4 h, not vertical, or
  too slender. **Not designed**: bearing under single beams, openings not in the model.
- With a special wall system the shear, the distributed steel and the boundary elements follow DPT 1301/1302-61 5.2.11 (`structural/ductile_wall.py`,
  [seismic-detailing.md](tools/seismic-detailing.md)); ordinary walls have the strength design only.

## Footings under RC walls (`structural/wall_footing.py`)
- Walls with a base support that meet, and the columns on their lines, share one footing (WF1, ...): these columns have no pad of their own in the footing
  design, the pile checks, the drawings and the quantities. Openings up to 2.5 m between two walls of a line are bridged by the footing. Walls that
  meet at another angle than 90° are not covered.
- Type as for the columns: strips on soil, or piles in 2 to 3 rows along the walls. The program takes the smallest width, thickness and pile group that passes every
  check; values typed in (`model.wall_footing`: B, t, rows, pile_step) are kept and checked. A width that does not hold the piles or the bars, or a thickness
  without depth above the bars, is "not covered" with the reason.
- On screen: Design > Wall base (ฐานใต้ผนัง). The last design is drawn in the 3D view in place of the pads of the columns on it, until
  the model changes (`wallFootings` in the store).
- **Rigid footing**: the wall is a deep beam along it. Soil pressure is linear over the union of the strips (where two strips cross the area counts once), without
  tension (cells of the plan area, tested against the closed form); pile loads follow from the equilibrium of the group (tested).
- **Checks**: service bearing or pile load, overturning FS 1.5, one-way shear across and along, punching of columns and piles, bending across at the wall face
  and along the strip (ends and openings, there with top bars), minimum steel, spacing, anchorage, depth above the bars (15.7), wall bars into the footing.
- Without an allowable bearing pressure no width is chosen, without a safe pile load the piles are "not checked", a pile in tension is "not covered".
- **Not checked**: sliding (H / N is shown), settlement, soil stiffness, tie beams, footings that run into another footing (reported as an error).

## RC stair design (`structural/stair_design.py`)
- A stair is the set of panels with `role` stair/landing labelled "<stair> flight n" / "<stair> landing" (house
  generator dog-leg stairs). Each flight with its half of the landing is one strip spanning along the run from the floor
  beam at the free end of the flight to the landing beam at the far edge of the landing (horizontal span = run + landing
  depth, centre lines). A support is a beam covering ≥ 95 % of the edge; strips without both beams are not covered.
- Design moments: shell FEM (Wood-Armer for bars along the run, averaged across the flight width, trapezoid rule) per
  ultimate combination, positive anywhere, negative at the two beam faces; hand check = simply supported strip on the
  horizontal span with the flight load per plan area (waist / cos θ, steps riser/2, finishes, live) and the landing
  load. **Default `moments: "max"`** (larger of the two), unlike slabs: in the FEM the flight also works as an inclined
  strut between the floor beam and the landing (axial compression about 44 kN/m in the default house, held by the
  landing beam and the mid-height columns), which takes the FEM positive moment down to about 31 % of the simply
  supported value (8.7 against 27.8 kN·m/m). That arching needs horizontal restraint that cracking and flexible supports
  reduce, so the usual design basis (the simply supported strip) is kept; `moments: "fem"` gives a warning.
- Bars: bottom main bars along the run crossed at the knee (rising flight) or bent round the convex knee (flight coming
  down to the landing), top bars at both supports 0.25 × clear span past the beam face (nominal ½ As,min where the FEM
  gives no hogging), distribution bars across the width at temperature steel; spacing ≤ min(s_max, 3t, 45 cm) main and
  ≤ min(s_max, 5t, 45 cm) distribution. One-way shear at the support faces.
- Minimum waist: ACI 318-95 Table 9.5(a) simply supported one-way slab, ln/20 × (0.4 + fy/7030) with ln = clear
  horizontal span. The default house waist (15 cm, ln 3.80 m) is below the 18.4 cm it needs and is reported as a fail:
  use `stair_thickness` ≈ 0.20 m or check deflection by calculation (not implemented).
- Flights with the same geometry (run, landing depth, rise, width, waist, concrete) form one type (ST1, ...). Drawings
  (`stair_draw.py`) give both sections (rising / coming down) with bar marks and lengths.

## Typical reinforcement details (`structural/typical.py`)
- One page with the reinforcement of every designed part: footings, columns, beams, slabs, stairs. The same collection feeds
  the Typical view (`POST /api/design/typical`), the PDF report (`include.typical`) and the Thai calculation sheet.
- Columns: members with the same section and the same bars form one type; ties take the closest spacing of the group.
- Beams: grouped by section, with and without torsion bars apart. A type is designed again (`design_beam`) for the largest
  M+, M-, V, T of its members taken together; if no arrangement passes, the group is split by its demands and tried again.
  A single beam in the member tables can therefore have fewer bars than its type.
- Footings, slabs and stairs keep the types of their own designs.
- A footing, slab or stair type that fails a check is drawn with a red title and "N.G. <ratio>". Beams and columns that fail
  or are not covered get no type; they are listed with the reason.
- Column crossties follow ACI 318-95 7.10.5.3 and are not counted in the shear check.

## Structural drawings (`structural/drawings.py`, `drawing_views.py`, `drawing_rc.py`, `drawing_steel.py`, `detailing.py`, `drawing_sheet.py`)

*เอกสาร > แบบ A3* (Documents > Drawings), `POST /api/drawings`. The server re-runs the analysis and the designs and draws the set from
the model. `include` turns the parts on and off:

| Part | Sheets |
|---|---|
| always | drawing list, notes, load cases and combinations, abbreviations, open points |
| `foundation` | foundation and column plan; piling plan with numbered piles and their coordinates |
| `framing` | one beam/slab plan per floor, bottom chord ties, roof framing plans with piece marks and a piece table |
| `elevations` | frame elevations on the grid lines, levels and overall sizes |
| `members` | standard details (hooks, bends, Ld / Ldh / Ls tables, cover, bar marks), column schedule and column elevations, beam schedule and the long section of every beam line |
| `details` | footings, slabs, stairs, walls and the footings under them |
| `steel` | drawn section schedule with weights, piece list, truss details with key plan; base plates and truss-to-column joints when their sizes are entered |

- **Scale**: every view is at a standard scale printed under it (plans and elevations from 1:50, details from 1:10) when the sheet
  is printed on A3 at 100 %. Members are drawn at their section width or depth, not as single lines.
  The title block shows the scale when all views of the sheet share it, else AS SHOWN.
- **Marks** are the type names of the Typical page (`B-1`, `COL-2`, `F1`, `SL3`, `ST1`). Steel members use the section name, steel
  pieces a number after it (`RF-2`): members in one line without a hinge between them are one piece, equal sections and lengths share a
  mark. Lengths are node to node on the centreline, not cutting lengths. The weights add up to the steel weight of the BOQ.
- **Sheet references** are written `{@key}` in the code (`{@beams}`) and replaced by the sheet numbers once the set is numbered.
- **Bar lengths** (`detailing.py`, ACI 318-95): Ld 12.2.2, top bars x 1.3, Class B lap 1.3 Ld, compression lap 12.16.1, Ldh 12.5, bends and
  tails 7.1 and 7.2, rounded up to 10 mm. The 0.7 and 0.8 factors for side cover and ties around hooks are not used.
- **Anchorage at beam ends**: hook length needed = Ldh x As required / As provided at the face of the support (12.5.3.4; torsion steel
  included), at least 8 db and 150 mm, against the depth of the support less cover and tie. Too short, or a steel support: an open point.
- **Piles**: size and length not entered are marked as defaults; the largest service load on a pile is printed on the
  piling plan. Without a safe load it is an open point (not checked), with one it is an open point when it is over the safe load.
- **ASSUMED**: plan positions are the member centrelines of the model (no eccentricity); the top of RC beams is at the floor level;
  lap positions, the first stirrup at 50 mm, ties through the joints and lean concrete are practice.
- **Not drawn because not designed**: bar cut-offs (beam bars are constant along a type), gussets, web welds,
  splices, lintels over openings in RC walls, and base plates or truss-to-column joints without entered sizes. ACI 318-95 12.11.2 is not checked.
- **Seismic details** (`drawing_seismic.py`, when the model has seismic loads): hoops of the hinge zones and of the middle in the schedules and elevations,
  135° hooks, a sheet of the joints with their hoops and checks, boundary elements of walls, notes with the clauses that are not checked.
- **Open points**: a part whose check fails is red with its ratio (`N.G. 1.20`); a part the design does not cover is red `NOT COVERED`
  or `NOT DESIGNED`. Spans over the default deflection limits are listed too. All are listed on S-01, and any one of them keeps every sheet at "PRELIMINARY - NOT FOR CONSTRUCTION",
  whatever issue status was chosen. "Issued for construction" is the user's statement, not a check by the program.
- **Title block**: empty fields print as a line to fill in by hand; no name is made up.
- **Floors and roofs**: beams with the role main/secondary go on floor plans, all other horizontal and sloping members on roof plans. Members
  without a role (DXF) are floor beams only at a level that has slabs, concrete beams or beams in two directions.
- Equal frames (also with equal footings) share one elevation, titled with all their grid names. RC walls show with their mark (WL) on plans and elevations,
  the footings under them (WF) on the foundation plan, the piling plan and the elevations.

Tests: `tests/test_drawings.py` (paper size, true sizes, marks, open points, title block, other model types, API),
`tests/test_drawing_details.py` (bar lengths by hand, anchorage, beam and column lines, piece weights against the BOQ, trusses, piles,
connections, sheet references, scales).

## Full recheck of the calculations (2026-12-22)
Separate scripts (not using the program's design functions) recomputed:
- frame analysis: a dense stiffness solver against the default building and house (tributary slabs): displacements,
  reactions and member end forces agree within rounding; load totals by hand equal the reactions in every case;
- floor statics with shell slabs (default building, 1.0 m mesh): slab + beam moments add up to 97.4 % of w B l^2 / 8;
- every RC beam and column of three models from the drawn bars: phi Mn, P-M ratio, shear, V + T within 0.1 %, Al within 1 %;
- footings (spread and pile cap) by numerical integration, the stair hand moment, steel members, and wind resultants.

Corrected because of it (`tests/test_recheck.py`):
- RC columns with practically no end moments (below 5 % of Pu (1.5 + 0.03 h)) now use M1/M2 = 1.0; round-off signs could count
  as double curvature and skip the slenderness magnification;
- RC column ties follow the minimum shear steel (11.5.5) and d/2, d/4 (11.5.4) once Vu > phi Vc / 2;
- RC beams include their axial tension (bars, phi Mn, Vc by 11-8);
- pile caps: column moments in the two-way shear stress (11.12.6), the part of a pile cut by the flexure section, and an error
  when a pile goes into tension under factored loads and the cap bends upwards;
- footing bar spacing no longer exceeds its limit when the last space is rounded;
- AISC welded I-sections use the built-up flange limits with kc (Table B4.1) and phi = 0.90 in shear.

## Second full recheck (2026-12-23)
Separate programs recomputed what the first recheck had only read, and the output against the results: EN 1993-1-1 and AISC 360-16 members
(random sections and forces), base plates, anchors and hollow-section joints (rod tension against a linear programme), RC beams, columns, slabs and footings
from the drawn bars, frame, shell, buckling, P-Delta, wind and deflection, and every number of the calculation sheet, report, drawings and screen.

Corrected because of it (`tests/test_recheck2.py`, `tests/test_recheck3.py`). Results that were on the unsafe side:
- **Wind on houses and stepped plans**: walls behind a balcony, a post or a setback got no load (default house: 16 kN instead of 60 kN across the
  ridge, zero net force along it).
- **Base plates**: two moments at once used the axial load twice; net uplift with a large moment had no bearing edge; Pu above the bearing capacity
  passed; shear breakout parallel to a near edge; branches pushing on both faces of a hollow section (sidewall buckling).
- **Footings**: steel column sides taken along the wrong axes; punching and shear under a steel column started at the plate edge; the
  shear at the top of a pedestal had no lever arm; the footing weight was not reduced in 0.6 D + W; seismic service combinations missing; one pile
  passed with a moment.
- **RC columns**: a load between the ends was ignored in the slenderness (C_m); the minimum moment of slender columns was skipped when it was
  not magnified.
- **One-way slabs** supported on their short edges were checked for the short span. Effective depth of the inner layer.
- **Steel**: C_b/C1 of a partial diagram, free cantilevers, 0.93 t of hollow sections (AISC), SS400 above 16 mm, LTB of rectangular hollow
  sections (F7.4) and flat bars, torsion of thin or EC3 hollow sections, C_m of Table B.3, welded shear area, V + N + M (6.2.10).
- **Diagrams**: P-Delta moments between the ends lacked N·δ. Different stations between load cases stopped the RC design of some models.
- **Deflection**: balconies closed by an edge beam and beams carrying a post were taken as supported there.
- **Loads**: the lost load of a slab edge without a beam was reported as zero; panels that are not rectangles carried the wrong total; ASCE 7 lacked
  1.2 D + 1.6 L_r + 0.5 W.
- **Sheets**: EC3 designs printed as AISC; "all items pass" ignored failing or incomplete footings, slabs and stairs; a ratio of 1.004 printed as
  1.00; drawings did not list deflection failures; members not covered were not red.

- **Tools of PR #32** (recomputed after they were merged): the toe of the retaining wall used 1.7 × the service pressure only, now also the
  pressure of the factored loads; toe shear on piles left out the water uplift; stem height with a sloping back; a deep key raised the sliding
  safety without limit. Runway beams used C_b = 1.0 with the wheels on the top flange and 245 MPa above 16 mm. RC columns split at a crane
  bracket lost their slenderness. The largest solar panel load ignored members that fail from the extra uplift. The foundation load table
  showed one direction of the earthquake. CHECK ALL had no line for piles, base plates, truss joints and RC walls (walls are designed since, see above).

On the safe side before: central-band check of footings, roof area past gable ends, partial phi of columns between tension and compression.

Limits that stay: RC columns are nonsway with k = 1; no pattern live load in the slab FEM; the wind generators of the building and warehouse forms push +X
only (use the DPT 1311-50 tool); hip ends get no wind; punching perimeters of piles that overlap are checked one by one; S460 uses the buckling
curves of S235 to S420; hollow-section joint equations, cold-formed rules and the C_b / 1.4 rule for top flange loads were checked against
secondary sources or own solutions, not the printed standards.

## Thai loads: Ministerial Regulation B.E. 2566 (2023)

The Ministerial Regulation on structural design of buildings and on the materials used, B.E. 2566, is in force since 4 March 2024 and
repeals No. 6 (B.E. 2527). Until 2026-12-31 the Thai presets were still 150 kg/m² for houses, 30 kg/m² for roofs and the wind factors of ACI 318-95.

| Value | Before | Now | Clause |
|---|---|---|---|
| Combinations with wind | 0.75(1.4D + 1.7L + 1.7W), 0.9D + 1.3W | 0.75(1.4D + 1.7L) + 1.6W, 0.9D + 1.6W | 7 |
| House: rooms, balconies, stairs | 150 (stairs 300) | 200 (stairs stay 300) | 11 |
| Roof | 30 | 50 | 11 |
| Top slab of a house / of a building | 100 / 50 | 200, taken as a roof deck | 11 |
| Purlin tool, live load | 30 | 0.5 kN/m² (51) | 11 |

The landing beam of the default house grew from 0.20 x 0.50 to 0.20 x 0.55 m: at the new live load the old one was at 1.005 in shear + torsion.

The values were read from two copies that agree (Building Safety Association, bsa.or.th, and Association of Siamese Architects, download.asa.or.th);
the Royal Gazette print (vol. 140, part 54 Ko, 6 September 2023) was not compared.

Projects saved before keep their own numbers. The program names combinations with a wind factor between 1.0 and 1.6 in the Loads step (with a button
that raises them), in the warnings, in CHECK ALL and on the cover of the Thai calculation sheet; house live loads under the minimum are a warning.
Clauses 6 (allowable stress), 13 (reduction by floors) and the combinations with soil, fluid and temperature are not made by the program.
