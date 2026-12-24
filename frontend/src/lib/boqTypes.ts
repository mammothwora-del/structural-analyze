/** Reinforced concrete part of the bill of quantities (backend rc_quantities.py). Lengths m, area m², volume m³, mass kg. */
export interface RcPrice { mat?: number; lab?: number }

/** Saved with the project inside the BOQ settings. Everything is optional: missing = the backend's default. */
export interface RcBoqOptions {
  enabled?: boolean;
  /** % per bar size for laps, anchorage and waste, e.g. { DB16: 7 } */
  allow?: Record<string, number>;
  concrete_allow?: number; formwork_allow?: number;
  lean?: number | null; sand?: number; exc_depth?: number | null; exc_margin?: number;
  tie_wire?: number | null; nails?: number | null;
  include_failing?: boolean;
  /** by item key: "concrete:<material>", "formwork", "rebar:DB16", "lean", "pile", … */
  prices?: Record<string, RcPrice>;
}

export interface RcItem { cat: string; key: string; name: string; name_th: string; unit: string; net: number; allow: number; qty: number; bar: string | null;
  mat: number | null; lab: number | null; cost: number | null }
export interface RcCategory { key: string; cat: string; level: string; title: string; title_th: string; concrete: number; formwork: number; rebar: number;
  bars: Record<string, number>; cost: number | null }
export interface RcBar { bar: string; name: string; kg_per_m: number; length: number; kg: number; allow: number; kg_total: number; stock: number }
export interface RcMissing { cat: string; type: string; status: string; reason: string; ids: string[]; bars: boolean; kg?: number; included: boolean }
export interface RcBoqResult {
  items: RcItem[]; categories: RcCategory[]; bars: RcBar[]; missing: RcMissing[]; warnings: string[]; notes: string[]; notes_th?: string[];
  options: { lean_used: number; include_failing: boolean };
  totals: { concrete: number; formwork: number; rebar: number; rebar_total: number; kg_per_m3: number | null; left_out: number; cost: number | null; complete: boolean };
}
