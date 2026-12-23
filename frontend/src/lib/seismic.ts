import { post } from "./api";
import type { Model } from "./types";

export interface SeismicParams {
  mode: "spectral" | "basin" | "spectrum"; province: string; district: string; zone: number | null;
  Ss: number | null; S1: number | null; site_class: string; spectrum: [number, number][]; SDS: number | null;
  I: number; system: string; R: number | null; omega0: number | null; Cd: number | null; damping: "auto" | 5 | 2.5;
  period: "approx" | "analysis" | number; period_type: "auto" | "concrete" | "steel"; ground_z: number | null; live_share: number;
  torsion: boolean; vertical: boolean | null; orthogonal: boolean | null; drift_limit: number | null; drift_stiffness: number | null; replace: boolean; location: string;
}
export interface SeismicDir { dir: "X" | "Y"; T: number; T_model: number | null; Sa: number; Cs: number; k: number; V: number; F: number[] }
export interface SeismicDrift { z: number; dir: "X" | "Y"; element: string; case: string; h: number; elastic: number; drift: number; ratio: number; limit: number; util: number }
/** A rule of the standard applied to this building. */
export interface SeismicCheck { key: string; name: string; clause: string; status: "ok" | "note" | "fail" | "not_covered"; util: number | null; text: string; th: string }
export interface SeismicSummary {
  version: number; params: SeismicParams; system_name: string; Fa: number | null; Fv: number | null; SDS: number; SD1: number; damping: number; category: string; category_th: string; over: number;
  H: number; Ta: number; W: number; W_below: number; dirs: SeismicDir[];
  storeys: { z: number; h: number; W: number; cm: [number, number]; Fx: number; Fy: number }[];
  drift: SeismicDrift[]; checks: SeismicCheck[]; cases: string[]; n_combinations: number; removed_cases: string[]; notes: string[];
}
type Use = "y" | "n" | "*";
export type SeismicSystems = Record<string, { name: string; R: number; omega0: number; Cd: number; kind: "concrete" | "steel"; allowed: { B: Use; C: Use; D: Use }; hmax: number | null }>;
/** Districts of Table 1.4-1 ([Ss, S1]) and districts of the Bangkok basin (zone). */
export interface SeismicHazard { source: string; districts: Record<string, Record<string, [number, number]>>; basin: Record<string, Record<string, number>> }

export const SEISMIC_DEFAULTS: SeismicParams = {
  mode: "spectral", province: "", district: "", zone: null, Ss: null, S1: null, site_class: "D", spectrum: [], SDS: null,
  I: 1, system: "auto", R: null, omega0: null, Cd: null, damping: "auto",
  period: "approx", period_type: "auto", ground_z: null, live_share: 0, torsion: true, vertical: null, orthogonal: null,
  drift_limit: null, drift_stiffness: null, replace: true, location: "",
};
/** Drift limit of DPT 1301/1302-61 Table 2.11-1, all other structures. */
export const driftLimit = (I: number) => (I >= 1.5 ? 0.01 : I >= 1.25 ? 0.015 : 0.02);
/** "yyn" of a system in words: where Table 2.3-1 allows it. */
export const allowedText = (a: { B: Use; C: Use; D: Use }) => (["B", "C", "D"] as const).filter((k) => a[k] !== "n").map((k) => ({ B: "ข", C: "ค", D: "ง" })[k] + (a[k] === "*" ? "*" : "")).join(" ");

export const seismicLoads = (model: Model, params: SeismicParams) => post<{ model: Model; summary: SeismicSummary }>("/api/loads/seismic", { model, params });
const get = async <T,>(path: string): Promise<T> => {
  const base = (import.meta as unknown as { env: Record<string, string> }).env.VITE_API_URL ?? "";
  const r = await fetch(`${base}${path}`);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
};
export const seismicSystems = () => get<SeismicSystems>("/api/loads/seismic/systems");
export const seismicHazard = () => get<SeismicHazard>("/api/loads/seismic/hazard");

/** "0.1 0.25" / "0.1, 0.25" / tab separated lines -> points of a spectrum (pasted from Excel or typed from the standard). */
export function parseSpectrum(text: string): [number, number][] {
  return text.split(/\n|;/).map((l) => l.trim().split(/[\s,]+/).map(Number)).filter((v) => v.length >= 2 && v.every(Number.isFinite)).map((v) => [v[0], v[1]]);
}
