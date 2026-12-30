export type Vec3 = [number, number, number];

export interface Node { id: string; x: number; y: number; z: number; level?: number; grid?: string }
export interface Section { name?: string; shape: "rect" | "I" | "circle" | "pipe" | "box" | "channel" | "angle" | "lipchannel" | "general"; material: string; b?: number; h?: number; bf?: number; tf?: number; tw?: number; d?: number; t?: number; c?: number; A?: number; Iy?: number; Iz?: number; J?: number;
  /** "rolled" | "welded" (I) or "cold" | "hot" (hollow); catalog = standard size name when picked from the tables */
  fab?: string; catalog?: string }
export interface Material { name: string; kind: string; E: number; nu: number; density: number; fck?: number; fy?: number }
/** End releases: 6 flags per end in local axes [ux, uy, uz, rx, ry, rz], 1 = released (only rotations allowed). */
export interface Releases { i?: number[]; j?: number[] }
export interface Element { id: string; type: "column" | "beam" | "brace" | "truss"; role?: string; i: string; j: string; section: string; level?: number; label?: string; roll?: number; truss?: boolean; releases?: Releases;
  /** steel design settings: effective length factors, unbraced length for LTB (m), moment gradient factor */
  design?: { Ky?: number; Kz?: number; Lb?: number; Cb?: number } }
export interface Slab { id: string; corners: string[]; thickness: number; density?: number; material?: string; span_type?: string; level?: number; label?: string }
export interface Wall { id: string; corners: string[]; thickness: number; density?: number; material?: string; level?: number; base_support?: string | null; label?: string }
export interface Footing { B: number; L: number; t: number; type?: string; label?: string }
export interface Support { node: string; type?: "fixed" | "pinned" | "roller"; dofs?: number[]; footing?: Footing; lateral?: boolean }
export interface LoadCase { id: string; name: string; type: string; self_weight?: boolean; sls_factor?: number }
export interface Load {
  case: string; kind: "nodal" | "dist" | "point" | "area"; label?: string;
  node?: string; values?: number[];
  element?: string; direction?: number[]; points?: number[][]; a?: number; P?: number;
  slab?: string; slabs?: string[]; q?: number; relative?: boolean;
  source?: { type: string; slab: string; edge: number; q: number };
  /** masonry wall drawn on the member (a load, no stiffness): height, thickness and height of its foot above the member, m */
  wall?: { h: number; t: number; z: number; name: string };
}
export interface Combination { id: string; name: string; factors: Record<string, number> }
export interface Model {
  name: string;
  settings: { standard: string; allowable_bearing: number; stress_limit_concrete: number; stress_limit_steel: number; slab_model?: "shell" | "tributary"; mesh_size?: number; mesh_grading?: boolean };
  grid?: { x: { name: string; pos: number }[]; y: { name: string; pos: number }[]; levels: { name: string; z: number }[] };
  materials: Record<string, Material>;
  sections: Record<string, Section>;
  nodes: Node[]; elements: Element[]; slabs: Slab[]; walls?: Wall[]; supports: Support[];
  load_cases: LoadCase[]; loads: Load[]; combinations: Combination[];
  generator?: Record<string, unknown>;
  /** lines drawn in the 3D view that are not members yet (not analysed), end points in m */
  sketch?: { id: string; a: Vec3; b: Vec3 }[];
  notes?: string[];
  wind?: Record<string, unknown>;
  /** connection sizes (INPUT) for the base plate and truss-to-column checks (backend connections.py); lengths m, MPa */
  /** RC footing design options (backend footing_design.py) */
  foundation_design?: Partial<FootingOptions>;
  slab_design?: Partial<SlabOptions>;
  stair_design?: Partial<StairOptions>;
  wall_design?: Partial<WallOptions>;
  /** level of the seismic details (backend ductile.py) */
  ductile?: Partial<import("./ductile").DuctileOptions>;
  wall_footing?: Partial<Pick<WallFootingOptions, WallFootingKey>>;
  connections?: { base_plate?: Partial<BasePlateInput>; truss_column?: Partial<TrussColumnInput>; piles?: Partial<PileInput>; slab?: Partial<SlabInput>; details?: Partial<DetailSwitches> };
}

export interface Stations {
  x: number[]; N: number[]; Vy: number[]; Vz: number[]; T: number[]; My: number[]; Mz: number[];
  disp: number[][]; sigma_max: number[]; sigma_min: number[];
  end_i: number[]; end_j: number[];
}
export interface CaseResult {
  case: string;
  displacements: Record<string, number[]>;
  reactions: Record<string, number[]>;
  elements: Record<string, Stations>;
  equilibrium: { applied: number[]; reactions: number[]; force_error: number; moment_error: number; ok: boolean; residual: number };
  warnings: Warning[];
  /** per slab/wall panel, per panel node: nodal-averaged [Nx, Ny, Nxy, Mx, My, Mxy, Qx, Qy] (local axes) */
  panel_results?: Record<string, number[][]>;
  /** force (global, kN) each panel delivers to a member along its length: member -> panel -> [Fx, Fy, Fz] */
  panel_transfer?: Record<string, Record<string, number[]>>;
  /** force (global) the shells exert on each node of the user's model */
  shell_node_force?: Record<string, number[]>;
}
export interface MeshGroup { kind: "slab" | "wall"; t: number; nodes: string[]; quads: number[][]; axes: number[][] }
export interface Mesh { size: number; nodes: Record<string, number[]>; groups: Record<string, MeshGroup>;
  /** nodes along the base of each wall on the ground that no support of the model holds */
  wall_base?: Record<string, string[]> }
export interface Warning { level: "info" | "warning" | "error"; code: string; message: string; message_th?: string; case?: string; nodes?: string[]; dofs?: string[] }
export interface ElementInfo { L: number; axes: number[][]; releases?: number[][]; props: { A: number; Iy: number; Iz: number; J: number; Sy: number; Sz: number; b: number; h: number }; E: number; G: number; material: string }
export interface TribEdge { edge: number; length: number; tributary_area: number; fraction: number; polygon: number[][]; segments: { element: string; s0: number; s1: number; points: number[][] }[]; lost_area: number }
export interface Tributary { mode: string; area: number; lx: number; ly: number; effective_area: number; edges: TribEdge[]; z: number }
export interface Results {
  ok: boolean; warnings: Warning[]; log: string[];
  elements: Record<string, ElementInfo>;
  unstable_dofs: number[];
  tributary: Record<string, Tributary>;
  member_loads: Record<string, Load[]>;
  nodal_loads: Load[];
  cases: Record<string, CaseResult>;
  mesh?: Mesh | null;
  slab_model?: "shell" | "tributary";
  solver: { type: string; ndof: number; nnz: number; time_ms: number };
}

export type Mode = "model" | "loads" | "loadpath" | "stress" | "deformation" | "forces" | "reactions" | "stability" | "design";
export type ForceComp = "N" | "Vy" | "Vz" | "T" | "My" | "Mz";

export interface BucklingMode {
  factor: number;
  /** normalised mode displacement (max translation = 1) per node */
  nodes: Record<string, number[]>;
  /** per member, points from end i to end j: [x, y, z, ux, uy, uz] */
  members: Record<string, number[][]>;
}
export interface BucklingResult { kind: "buckling"; load: string; load_name: string; factors: Record<string, number>; n_seg: number; modes: BucklingMode[]; notes: string[]; warnings: Warning[]; ndof: number; time_ms: number }
export interface PDeltaResult {
  kind: "pdelta"; load: string; load_name: string; factors: Record<string, number>; converged: boolean; iterations: number; history: number[];
  amplification: number; max_disp_linear: number; max_disp_pdelta: number; result: CaseResult; warnings: Warning[]; notes: string[]; time_ms: number;
}

export interface SteelCheck { id: string; name: string; clause: string; demand: number; capacity: number; unit: "force" | "moment" | "ratio"; ratio: number; combo: string; x: number; detail: Record<string, number | string> }
export interface SteelMember {
  id: string; section: string; material: string; status: "ok" | "fail" | "not_covered" | "skipped"; util: number | null;
  reason?: string; governing?: SteelCheck | null; checks?: SteelCheck[]; notes?: string[];
  params?: { L: number; Ky: number; Kz: number; Lb: number; Cb: number | null; fy: number };
  props?: Record<string, number | string | null>;
}
export interface SteelDesignResult {
  code: "AISC360" | "EC3" | "EIT"; code_name: string; combinations: string[]; members: Record<string, SteelMember>;
  summary: { ok: number; fail: number; not_covered: number; skipped: number; max_util: number | null; n_checked: number };
  notes: string[];
}

export interface RcMember extends Omit<SteelMember, "params" | "props"> {
  kind?: "beam" | "column";
  params?: { fc_ksc: number; fy_ksc: number; fyt_ksc: number; L: number };
  /** beams: bottom/top/stirrups/side; columns: bars/layout/rho_percent/ties. sketch = [y, z, db] in m from the centre */
  rebar?: Record<string, string | number> & { sketch?: number[][] };
}
export interface TypicalItem {
  name: string; size: string; main: string[]; secondary: string[]; n: number; util: number; status: "ok" | "fail";
  /** element ids (beams and columns only) */
  members: string[]; figures: Record<string, string>;
}
export type TypicalPart = "footings" | "columns" | "beams" | "slabs" | "stairs";
export interface TypicalResult {
  code_name: string;
  categories: { key: TypicalPart; title: string; title_th: string; items: TypicalItem[] }[];
  excluded: { id: string; kind: string; section: string; status: string; util: number | null; check: string | null; reason: string | null }[];
  not_covered: { part: string; label: string; reason: string }[];
  errors: string[]; notes: string[]; notes_th?: string[]; summary: { n: number; ok: number; fail: number };
}
export interface RcDesignResult {
  code: "EIT1008"; code_name: string; combinations: string[]; members: Record<string, RcMember>;
  options: { main_grade: string; tie_grade: string; cover: number };
  summary: SteelDesignResult["summary"]; notes: string[];
}

/** Standard steel size (nominal dimensions in m, A in m², mass in kg/m). source "table" = supplier's table properties. */
export interface CatalogEntry { family: "H" | "I" | "C" | "L" | "LC" | "SHS" | "RHS" | "CHS"; name: string; shape: "I" | "box" | "pipe" | "channel" | "angle" | "lipchannel"; fab: string;
  h?: number; bf?: number; tw?: number; tf?: number; b?: number; t?: number; d?: number; c?: number; A: number; mass: number; source?: "table" | "nominal" }
export interface SteelCatalog { families: Record<string, string>; sections: CatalogEntry[] }
export interface SuggestGroup {
  section: string; locked: boolean; families: string[]; from: string; to: string; changed: boolean; n_members: number;
  max_util: number | null; n_fail: number; mass_before: number | null; mass_after: number | null; largest_too_small: boolean;
  defl_util?: number | null;
}
export interface SuggestResult {
  code: string; code_name: string; target: number; converged: boolean; limit_slenderness: boolean; iterations: number; groups: SuggestGroup[];
  sections: Record<string, Section>; design: SteelDesignResult; notes: string[];
  check_deflection?: boolean; deflection?: DeflectionResult | null;
}

/** Deflection limits as L/n (H/n for drift). */
export interface DeflectionLimits { floor_live: number; floor_total: number; roof_live: number; roof_total: number; drift_multi: number; drift_single: number }
/** One beam span, cantilever, truss or column storey with its worst serviceability combination (lengths in m). */
export interface DeflectionItem {
  id: string; kind: "beam" | "cantilever" | "truss" | "drift"; roof: boolean; elements: string[]; role: string; L: number;
  util: number; delta: number; allow: number; limit: string; which: "total" | "live" | "wind" | "drift"; combo: string;
  axis: "y" | "z" | "A"; at: string | null; status: "ok" | "fail";
}
export interface DeflectionResult {
  combinations: { id: string; name: string; kind: "total" | "live" | "wind" }[]; limits: DeflectionLimits; drift_limit: number;
  items: DeflectionItem[]; members: Record<string, { id: string; util: number; status: "ok" | "fail"; span: string; kind: string }>;
  summary: { n: number; ok: number; fail: number; max_util: number | null }; notes: string[];
}

/** DPT 1311-50 wind generator (backend wind.py); pressures in kN/m², lengths in m, forces in kN. */
export interface WindParams { zone: "1" | "2" | "3" | "4A" | "4B"; importance: "low" | "normal" | "high" | "very_high"; exposure: "A" | "B";
  internal: "1" | "2" | "3"; use_tf: boolean; ridge: "auto" | "x" | "y"; roof_slope: number | null; all_corners: boolean; replace: boolean }
export interface WindCaseSummary { id: string; name: string; case: 1 | 2; cpi: number; zones: Record<string, { cpcg: number; p: number }>; resultant: number[]; n_loads: number }
export interface WindSummary {
  params: WindParams; V50: number; TF: number; tf_used: number; V: number; q: number; Iw: number; Iw_sls: number; h: number; He: number; H: number;
  Ce: number; slope: number; ridge: "x" | "y"; Ds: number; z_edge: number; y_end: number; B_across: number; B_along: number; cpi: [number, number];
  sls_factor: number; cases: WindCaseSummary[]; notes: string[]; zone_name: string; removed_cases: string[];
}

/** Bill of quantities (backend boq.py). Lengths m, mass kg, volume m³, prices per kg / per m³ in the chosen currency. */
export interface BoqOptions { allowance: number; currency: string; prices: Record<string, number>; concrete_price: number | null; rc?: import("./boqTypes").RcBoqOptions }
export interface BoqRow { section: string; description: string; family: string; material: string; kind: string; A: number; kg_per_m: number;
  mass_source: string; n: number; length: number; roles: string[]; mass?: number; mass_total?: number; volume?: number; unit_price?: number | null; cost: number | null }
export interface BoqResult {
  currency: string; allowance: number; rows: BoqRow[]; families: { family: string; mass: number; mass_total: number; length: number; cost: number | null }[];
  by_type: { role: string; length: number; mass: number }[];
  totals: { steel_mass: number; steel_mass_total: number; steel_length: number; concrete_volume: number; cost: number | null; complete: boolean }; notes: string[];
  rc: import("./boqTypes").RcBoqResult | null;
}

/** Report title block, kept in the project file. style: the standard PDF or the Thai calculation sheet. */
export interface ReportInfo {
  engineer: string; project: string; lang?: "en" | "th";
  style?: "pdf" | "calcsheet"; owner?: string; location?: string; license?: string; revision?: string; sheets?: "governing" | "none";
  /** title block of the drawings */
  office?: string; drawn?: string; checked?: string; approved?: string;
}

/** Connection checks (backend connections.py). Lengths m, stresses MPa. */
export interface BasePlateInput {
  Bx: number; By: number; t: number; fy: number; fu: number; bolt_d: number; nx: number; ny: number; gx: number; gy: number;
  bolt_fy: number; bolt_fu: number; hef: number; eh: number; grout: number; fc: number; pedestal: { bx: number; by: number; h: number } | null;
  weld: number; FEXX: number;
}
export interface TrussColumnInput { weld: number; FEXX: number; cap_t: number; corner_r: number | null }
export interface ConnCheck { name: string; clause: string; demand: number; capacity: number; unit: string; ratio: number; combo: string; kind: string; note: string }
export interface ConnFlag { level: "error" | "warn" | "info"; text: string }
export interface ConnItem { node: string; status: "ok" | "fail" | "not_covered"; util: number | null; checks: ConnCheck[]; flags: ConnFlag[] }
export interface BasePlateResult extends ConnItem { label: string; column: string; section: string; support?: string; geometry?: Record<string, number | string> }
export interface JointResult extends ConnItem { kind: "side" | "cap"; column: string; column_section: string; chords: string[]; groups: string[]; x: number; y: number; z: number }
export interface ConnSummary { n: number; ok: number; fail: number; not_covered: number; max_util: number | null }
/** Piles under the footings (backend foundations.py): sizes m, safe load kN per pile (null = not given, loads not checked). */
export interface PileInput { enabled: boolean; shape: "hexagon" | "square" | "round" | "I"; size: number; length: number; n: number; spacing: number;
  safe_load: number | null; wind_increase: number; concrete_density: number }
/** Slab-on-grade drawing inputs (not analysed). */
export interface SlabInput { enabled: boolean; t: number; mesh_d: number; mesh_s: number; bar: string; bar_n: number; bar_L: number; isolation_joint: boolean; subbase: number }
export interface DetailSwitches { base_plate: boolean; truss_joints: boolean; piles: boolean; slab: boolean }
export interface PileRow { combo: string; N: number; Mx: number; My: number; loads: number[]; max: number; min: number; allow: number | null; ratio: number | null }
export interface PileFooting { node: string; label: string; footing: { B: number; L: number; t: number }; footing_weight: number;
  status: "ok" | "fail" | "not_checked"; util: number | null; governing: PileRow | null; rows: PileRow[]; flags: ConnFlag[] }
export interface PileResult { inputs: PileInput; layout: [number, number][]; combinations: string[]; footings: PileFooting[]; notes: string[];
  summary: { n: number; ok: number; fail: number; not_checked: number; max_util: number | null; max_load: number | null } }
export interface ConnectionResult {
  inputs: { base_plate: BasePlateInput; truss_column: TrussColumnInput; piles: PileInput; slab: SlabInput; details: DetailSwitches }; combinations: string[];
  base_plates: BasePlateResult[]; joints: JointResult[]; piles: PileResult;
  summary: { base_plates: ConnSummary; joints: ConnSummary; piles: PileResult["summary"] }; notes: string[];
}

/** RC footing design (backend footing_design.py). Lengths m; bar data cm, cm². */
export interface FootingOptions {
  type: "auto" | "spread" | "piles"; grade: "SR24" | "SD30" | "SD40" | "SD50"; cover: number; bars: string[];
  s_min: number; s_max: number; fc: number | null; hooks: "always" | "auto"; lean: number; pile_embed: number; fs_overturning: number;
}
export interface FootingCheck { id: string; name: string; clause: string; demand: number; capacity: number; unit: string; ratio: number; detail: Record<string, unknown>; combo: string; where: string }
export interface FootingBars { bar: string; n: number; s: number; As_req: number | null; As_min: number; As_design: number; As_prov: number; d: number; width: number; hook?: boolean; ldh?: number; avail?: number }
export interface FootingGroup {
  name: string; type: "spread" | "piles"; B: number; L: number; t: number; members: string[]; nodes: string[];
  column: { kind: string; c1: number; c2: number; section: string };
  status: "ok" | "fail" | "not_covered"; util: number | null; governing?: FootingCheck; checks: FootingCheck[];
  flags: { level: string; text: string; where?: string }[]; fc: number; fy: number; grade: string; cover: number;
  rebar: { x?: FootingBars; y?: FootingBars; dowels?: { As_min: number; n?: number; bar?: string; source: string } | null };
  figures?: { plan: string; section: string }; reason?: string;
}
export interface FootingResult {
  code: string; code_name: string; type: "spread" | "piles"; options: FootingOptions; groups: FootingGroup[];
  footings: { node: string; label: string; flags: { level: string; text: string }[] }[];
  summary: { ok: number; fail: number; not_covered: number; n: number; n_footings: number; max_util: number | null }; notes: string[]; notes_th?: string[];
}

/** RC slab design (backend slab_design.py). Lengths m (cover, s_min, s_max), bar data cm, cm²/m, moments kN·m/m. */
export interface SlabOptions {
  grade: "SR24" | "SD30" | "SD40" | "SD50"; bars: string[]; cover: number; s_min: number; s_max: number; top_ext: number; strip: number; moments: "fem" | "max";
}
export interface SlabBars { bar: string; s: number; As: number; As_req: number | null; As_min: number; d: number; Mu: number; combo: string; where: string }
export interface SlabCoefRow { C: number; M: number }
export interface SlabComparison {
  dir: "short" | "long" | "cantilever"; pos_coef?: number; pos_C?: number; pos_fem?: number | null;
  neg_cont?: SlabCoefRow | null; neg_disc?: SlabCoefRow | null; neg_fem?: number | null; neg_coef?: number;
}
export interface SlabGroup {
  name: string; kind: "two-way" | "one-way" | "cantilever"; S: number; L: number; t: number; fc: number; fy: number; grade: string; cover: number;
  members: string[]; labels: string[]; governing_panel: string; status: "ok" | "fail" | "not_covered"; util: number | null;
  checks: FootingCheck[]; rebar: Record<"S_bot" | "S_top" | "L_bot" | "L_top", SlabBars>;
  flags: { level: string; text: string; where?: string }[]; source: "fem" | "coefficient" | "max";
  coef: { kind: string; case?: number; case_text?: string; m?: number; w: number } | null; comparison: SlabComparison[];
  w: { value: number; combo: string }; figures?: { plan: string; section: string };
}
export interface SlabResult {
  code: string; code_name: string; options: SlabOptions; fem: boolean; groups: SlabGroup[];
  not_covered: { id: string; label: string; reason: string }[];
  summary: { ok: number; fail: number; not_covered: number; n: number; n_panels: number; n_not_covered: number; max_util: number | null };
  notes: string[]; notes_th?: string[];
}

/** RC stair design (backend stair_design.py): flight + half landing strips spanning along the run. */
export interface StairOptions {
  grade: "SR24" | "SD30" | "SD40" | "SD50"; bars: string[]; dist_bar: string; cover: number; s_min: number; s_max: number;
  top_ext: number; moments: "max" | "fem";
}
export interface StairGroup {
  name: string; t: number; fc: number; fy: number; grade: string; cover: number; status: "ok" | "fail"; util: number;
  checks: FootingCheck[]; flags: { level: string; text: string }[]; members: string[]; labels: string[];
  source: "fem" | "max" | "hand"; variants: ("up" | "down")[];
  rebar: { bot: SlabBars; top0: SlabBars; top1: SlabBars; dist: { bar: string; s: number; As: number; As_min: number } };
  comparison: { M_hand: number; combo: string; wf?: number; wl?: number; x?: number; R0?: number; R1?: number;
    M_fem: number | null; neg0_fem: number | null; neg1_fem: number | null; V_hand: number; V_fem: number | null; N_fem?: number | null };
  geometry: { Lf: number; Ld: number; Lr: number; width: number; rise: number; angle: number; riser?: number; going?: number; n_risers?: number;
    sup_beam: [number, number]; land_beam: [number, number] };
  figures?: Record<string, string>;
}
export interface StairResult {
  code: string; code_name: string; options: StairOptions; fem?: boolean; groups: StairGroup[];
  not_covered: { id: string; label: string; reason: string }[];
  summary: { ok: number; fail: number; n: number; n_strips: number; n_not_covered: number; max_util: number | null }; notes: string[]; notes_th?: string[];
}

/** RC wall design (backend wall_design.py). Lengths m; bar data cm, cm² per metre of wall. */
export interface WallOptions {
  grade: "SR24" | "SD30" | "SD40" | "SD50"; bars: string[]; cover: number; s_min: number; s_max: number; layers: "auto" | 1 | 2; joint_mu: number; strip: number;
}
type Flag = { level: string; text: string; where?: string };
export interface WallGroup {
  name: string; lw: number; H: number; t: number; fc: number; fy: number; grade: string; ends: ("free" | "column" | "wall")[]; lu: number; k: number;
  members: string[][]; labels: string[]; n: number; on_ground: boolean; status: "ok" | "fail"; util: number; checks: FootingCheck[]; flags: Flag[];
  rebar: { layers: 1 | 2; v: { bar: string; s: number; As: number; n: number }; h: { bar: string; s: number; As: number };
    ends: { n: number; bar: string; As: number; tie: { bar: string; s: number } | null } | null; cover: number; length: Record<string, { lap: number; ldh: number }> };
  hand: { clause: string; phiPnw: number; Pu: number; applies: boolean } | null;
  figures?: { elevation: string; section: string };
}
export interface WallResult {
  code: string; code_name: string; options: WallOptions; groups: WallGroup[]; not_covered: { id: string; label: string; reason: string }[];
  summary: { ok: number; fail: number; not_covered: number; n: number; n_walls: number; n_not_covered: number; max_util: number | null }; notes: string[]; notes_th?: string[];
}

/** Footings under RC walls (backend wall_footing.py): strips on soil or pile caps along the walls. The other options are those of the footings. */
export type WallFootingKey = "B" | "t" | "rows" | "pile_step" | "gap";
export interface WallFootingOptions extends FootingOptions { B: number | null; t: number | null; rows: number | null; pile_step: number | null; gap: number }
export interface WallFootingGroup {
  name: string; type: "spread" | "piles"; B: number; t: number; area: number; length: number; members: string[]; n: number; status: "ok" | "fail" | "not_covered"; util: number | null;
  /** rectangles of the plan (x0, y0, x1, y1), m, in the axes of each place: origin at the top of the footing, ex along x */
  rects: [number, number, number, number][]; places: { origin: Vec3; ex: Vec3; walls: string[]; nodes: string[] }[];
  checks: FootingCheck[]; flags: Flag[]; fc: number; grade: string; cover: number;
  rebar: { T?: { bar: string; s: number; As: number; hook: boolean }; L?: { bar: string; n: number; s: number; As: number }; top?: { bar: string; n?: number; s?: number } | null;
    wall?: { bar: string; s: number; layers: number } | null };
  piles: { layout: [number, number][]; size: number; shape: string; rows: number; n: number } | null;
  /** none when the footing has no size */
  figures: { plan?: string; section?: string };
}
export interface WallFootingResult {
  code: string; code_name: string; type: "spread" | "piles"; options: WallFootingOptions; groups: WallFootingGroup[];
  not_covered: { id: string; label: string; reason: string }[];
  summary: { ok: number; fail: number; not_covered: number; n: number; n_footings: number; n_not_covered: number; max_util: number | null }; notes: string[]; notes_th?: string[];
}
