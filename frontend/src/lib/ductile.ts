import { post } from "./api";
import type { FootingCheck, Model } from "./types";

/** Seismic reinforcement details of the concrete frame and the special walls (backend ductile.py). Lengths m, sketch in m. */
export type DuctileLevel = "ordinary" | "intermediate" | "special";
export interface DuctileOptions { frame: "auto" | "none" | DuctileLevel; wall: "auto" | "none" | "ordinary" | "special"; hoops: string[] }
export interface DuctileCheck extends FootingCheck { name_th: string; advice?: { Aj: number; side: number; fc: number } }
interface Judged { checks: DuctileCheck[]; governing: DuctileCheck | null; util: number | null; status: "ok" | "fail" | "not_covered" }
export interface Hoop { bar: string; grade: string; s: number; s_mid: number; zone: number; full?: string | null; lap_s?: number | null; legs: number | [number, number]; ok: boolean }
export interface DuctileType {
  name: string; section: string; b: number; h: number; fc: number; members: string[]; figures: { section: string; hoops?: string };
  rebar: { top?: string; bottom?: string; side?: string; bars?: string; bars0?: string; tie_bar: string; tie_s: number; legs?: number; hoop?: Hoop };
  ductile: Judged & { level: string };
}
export interface DuctileJoint extends Judged {
  name: string; column: string; above: string | null; n: number; nodes: string[]; b: number; h: number; case: string; case_th: string;
  ties?: { bar: string; s: number; n: number; legs: [number, number] }; figures: { plan: string };
}
export interface DuctileZone { end: number; len: number; n: number; bar: string; hoop: { bar: string; s: number }; tied: boolean }
export interface DuctileWall {
  name: string; lw: number; H: number; t: number; n: number; labels: string[]; figures: { elevation: string; section: string };
  rebar: { v: { bar: string; s: number }; h: { bar: string; s: number }; layers: number }; ductile: Judged;
  boundary?: { zones: DuctileZone[]; stress: number | null; limit: number; need: boolean; column_ends: boolean[] };
}
export interface DuctileResult {
  code_name: string; options: DuctileOptions;
  levels: { frame: string; wall: string; frame_th: string; wall_th: string; frame_by: "choice" | "system"; wall_by: "choice" | "system"; frame_auto: string; wall_auto: string; why: string; why_th: string };
  beams: DuctileType[]; columns: DuctileType[]; joints: DuctileJoint[]; walls: DuctileWall[];
  not_covered: { part: string; label: string; reason: string; reason_th: string }[];
  notes: string[]; notes_th: string[]; clauses: { clause: string; text: string; text_th: string }[];
  summary: { n: number; ok: number; fail: number; not_covered: number; max_util: number | null };
}
export const ductileDesign = (model: Model, options: Partial<DuctileOptions>, rc_options: Record<string, unknown>) =>
  post<DuctileResult>("/api/design/ductile", { model, options, rc_options });
