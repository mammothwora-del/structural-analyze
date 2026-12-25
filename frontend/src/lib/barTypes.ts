import type { RcMissing } from "./boqTypes";

/** Bar cut list of the reinforced concrete work (backend bar_list.py). Lengths m, dimensions of the shapes mm, weights kg. */

/** Saved with the project. Everything is optional: missing = the backend's default. */
export interface BarListOptions {
  /** stock bars that can be bought, m: "all" and single sizes, e.g. { all: [10], DB25: [10, 12] } */
  stock?: Record<string, number[]>;
  /** column bars: a lap in every storey as on the drawings, or only where the stock bar ends */
  laps?: "drawn" | "long";
  /** mm */
  round?: number;
  /** cut the whole job together, or every kind of work and floor by itself */
  group?: "all" | "phase";
  /** m, a shorter offcut is scrap */
  keep?: number;
  include_failing?: boolean;
}

export interface BarSketch { w: number; h: number; lines: [number, number][][]; labels: [number, number, string, "start" | "middle" | "end"][] }
export interface BarRow { mark: string; cat: string; level: string; key: string; title: string; title_th: string; part: string; pos: string; pos_th: string; piece: string; piece_th: string;
  bar: string; grade: string; kind: string; shape: string; shape_th: string; dims: number[]; cut: number; n: number; pieces: number; total: number; length: number; kg: number;
  where: string[]; sketch: BarSketch }
export interface CutPattern { stock: number; n: number; cuts: { cut: number; mark: string; n: number }[]; rest: number }
export interface CutPlan { bar: string; grade: string; key: string; title: string; title_th: string; stock: number[]; patterns: CutPattern[]; bars: { stock: number; n: number }[];
  pieces: number; used_kg: number; bought_kg: number; spare_kg: number; bought: number; lower: number; waste: number; too_long: number[] }
export interface BarListResult {
  options: Required<Omit<BarListOptions, "stock">> & { stock: Record<string, number[]> };
  rows: BarRow[];
  categories: { key: string; cat: string; title: string; title_th: string; kg: number; pieces: number; marks: number }[];
  plan: CutPlan[];
  order: { bar: string; grade: string; stock: number; n: number; length: number; kg_per_m: number; kg: number }[];
  compare: { bar: string; boq_kg: number; list_kg: number; bought_kg: number; lap_kg: number; allow: number }[];
  totals: { marks: number; pieces: number; kg: number; bought_kg: number; bars: number; lap_kg: number; laps: number; spare_kg: number; boq_kg: number; lower_kg: number; waste: number };
  missing: RcMissing[]; errors: string[]; warnings: string[]; warnings_th: string[]; notes: string[]; notes_th: string[];
}

/** Lengths typed by the user, "10, 12": sorted, without repeats; null when something in it is no length between 3 and 18 m. */
export function readLengths(text: string): number[] | null {
  const parts = text.split(/[\s,;/]+/).filter(Boolean);
  const v = parts.map(Number);
  if (!v.length || v.some((x) => !(x >= 3 && x <= 18))) return null;
  return [...new Set(v)].sort((a, b) => a - b);
}

/** Allowances of the BOQ after taking over what the cutting plan buys, in % of the net weight; other sizes keep theirs. */
export const allowFromPlan = (old: Record<string, number> | undefined, compare: BarListResult["compare"]): Record<string, number> =>
  ({ ...old, ...Object.fromEntries(compare.filter((c) => c.boq_kg > 0).map((c) => [c.bar, Math.min(100, c.allow)])) });
