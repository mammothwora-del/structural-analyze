import { post } from "./api";
import type { Model } from "./types";

export interface SeismicParams {
  mode: "spectral" | "spectrum"; Ss: number | null; S1: number | null; site_class: string; spectrum: [number, number][]; SDS: number | null;
  I: number; system: string; R: number | null; omega0: number | null; Cd: number | null;
  period: "approx" | "analysis" | number; period_type: "auto" | "concrete" | "steel"; ground_z: number | null; live_share: number;
  torsion: boolean; vertical: boolean; orthogonal: boolean; drift_limit: number; drift_stiffness: number | null; replace: boolean; location: string;
}
export interface SeismicDir { dir: "X" | "Y"; T: number; T_model: number | null; Sa: number; Cs: number; k: number; V: number; F: number[] }
export interface SeismicDrift { z: number; dir: "X" | "Y"; element: string; case: string; h: number; elastic: number; drift: number; ratio: number; limit: number; util: number }
export interface SeismicSummary {
  params: SeismicParams; system_name: string; Fa: number | null; Fv: number | null; SDS: number; SD1: number; category: string;
  H: number; Ta: number; W: number; W_below: number; dirs: SeismicDir[];
  storeys: { z: number; h: number; W: number; cm: [number, number]; Fx: number; Fy: number }[];
  drift: SeismicDrift[]; cases: string[]; n_combinations: number; removed_cases: string[]; notes: string[];
}
export type SeismicSystems = Record<string, { name: string; R: number; omega0: number; Cd: number; kind: "concrete" | "steel" }>;

export const SEISMIC_DEFAULTS: SeismicParams = {
  mode: "spectral", Ss: null, S1: null, site_class: "D", spectrum: [], SDS: null, I: 1, system: "auto", R: null, omega0: null, Cd: null,
  period: "approx", period_type: "auto", ground_z: null, live_share: 0, torsion: true, vertical: true, orthogonal: false,
  drift_limit: 0.02, drift_stiffness: null, replace: true, location: "",
};

export const seismicLoads = (model: Model, params: SeismicParams) => post<{ model: Model; summary: SeismicSummary }>("/api/loads/seismic", { model, params });
export const seismicSystems = async (): Promise<SeismicSystems> => {
  const base = (import.meta as unknown as { env: Record<string, string> }).env.VITE_API_URL ?? "";
  const r = await fetch(`${base}/api/loads/seismic/systems`);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
};

/** "0.1 0.25" / "0.1, 0.25" / tab separated lines -> points of a spectrum (pasted from Excel or typed from the standard). */
export function parseSpectrum(text: string): [number, number][] {
  return text.split(/\n|;/).map((l) => l.trim().split(/[\s,]+/).map(Number)).filter((v) => v.length >= 2 && v.every(Number.isFinite)).map((v) => [v[0], v[1]]);
}
