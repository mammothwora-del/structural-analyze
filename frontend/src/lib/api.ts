import type { BarListOptions, BarListResult } from "./barTypes";
import type { BoqOptions, BoqResult, ConnectionResult, FootingOptions, FootingResult, SlabOptions, SlabResult, StairOptions, StairResult, BucklingResult, WindParams, WindSummary, DeflectionLimits, DeflectionResult, Model, PDeltaResult, RcDesignResult, Results, SteelCatalog, SteelDesignResult, SuggestResult, TypicalResult, WallFootingOptions, WallFootingResult, WallOptions, WallResult } from "./types";

const BASE = (import.meta as unknown as { env: Record<string, string> }).env.VITE_API_URL ?? "";

export async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = j.detail ?? msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return r.json();
}

export async function postBlob(path: string, body: unknown): Promise<Blob> {
  const r = await fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = j.detail ?? msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return r.blob();
}

export interface CalcSheetRequest {
  model: Model;
  info: { title?: string; project?: string; owner?: string; location?: string; engineer?: string; license?: string; revision?: string };
  steel_code?: string;
  rc_options?: Record<string, unknown>;
  deflection?: { limits: Partial<DeflectionLimits>; wind_factor: number | null };
  sheets?: "governing" | "none";
}
export interface DxfOptions { units: string; material: "steel" | "concrete"; support: "fixed" | "pinned"; standard: string; tol: number; name: string; connect_crossings: boolean }
export interface ReportRequest {
  model: Model;
  include: Record<string, boolean>;
  steel_code?: string;
  rc_options?: Record<string, unknown>;
  stability_load?: string;
  image?: string;
  project?: { title?: string; project?: string; engineer?: string };
  lang?: "en" | "th";
  deflection?: { limits: Partial<DeflectionLimits>; wind_factor: number | null };
  boq?: BoqOptions;
}

export type DrawingPart = "foundation" | "framing" | "elevations" | "members" | "details" | "steel";
export interface DrawingsRequest {
  model: Model;
  rc_options?: Record<string, unknown>;
  steel_code?: string;
  info: Partial<Record<"title" | "office" | "owner" | "project" | "location" | "engineer" | "license" | "drawn" | "checked" | "approved" | "revision" | "date", string>>;
  include: Record<DrawingPart, boolean>;
  status: "preliminary" | "approval" | "construction";
  lang: "en" | "th";
}

export const api = {
  generate: (params: Record<string, unknown>) => post<Model>("/api/generate", params),
  analyze: (model: Model) => post<Results>("/api/analyze", model),
  buckling: async (model: Model, load: string, n_modes = 4, n_seg = 4) =>
    ({ ...(await post<Omit<BucklingResult, "kind">>("/api/stability", { model, load, kind: "buckling", n_modes, n_seg })), kind: "buckling" as const }),
  pdelta: async (model: Model, load: string, n_seg = 2) =>
    ({ ...(await post<Omit<PDeltaResult, "kind">>("/api/stability", { model, load, kind: "pdelta", n_seg })), kind: "pdelta" as const }),
  steelDesign: (model: Model, code?: string) => post<SteelDesignResult>("/api/design/steel", { model, code }),
  suggestSteel: (model: Model, code: string | undefined, target: number, groups: Record<string, string>, limit_slenderness = true,
    deflection?: { limits: Partial<DeflectionLimits>; wind_factor: number | null }) =>
    post<SuggestResult>("/api/design/steel/suggest", { model, code, target, groups, limit_slenderness,
      ...(deflection ? { check_deflection: true, limits: deflection.limits, wind_factor: deflection.wind_factor } : {}) }),
  connections: (model: Model) => post<ConnectionResult>("/api/design/connections", { model }),
  foundations: (model: Model, options: Partial<FootingOptions>, rc_options: Record<string, unknown>) =>
    post<FootingResult>("/api/design/foundations", { model, options, rc_options }),
  slabs: (model: Model, options: Partial<SlabOptions>) => post<SlabResult>("/api/design/slabs", { model, options }),
  stairs: (model: Model, options: Partial<StairOptions>) => post<StairResult>("/api/design/stairs", { model, options }),
  walls: (model: Model, options: Partial<WallOptions>) => post<WallResult>("/api/design/walls", { model, options }),
  wallFootings: (model: Model, options: Partial<WallFootingOptions>) => post<WallFootingResult>("/api/design/wall-footings", { model, options }),
  typical: (model: Model, rc_options: Record<string, unknown>) => post<TypicalResult>("/api/design/typical", { model, rc_options }),
  boq: (model: Model, options: BoqOptions) => post<BoqResult>("/api/boq", { model, options }),
  boqXlsx: (model: Model, options: BoqOptions) => postBlob("/api/boq/xlsx", { model, options }),
  barList: (model: Model, options: BarListOptions, rc_options: Record<string, unknown>) => post<BarListResult>("/api/bar-list", { model, options, rc_options }),
  barListFile: (kind: "xlsx" | "pdf", model: Model, options: BarListOptions, rc_options: Record<string, unknown>, lang: "th" | "en", project: Record<string, unknown>) =>
    postBlob(`/api/bar-list/${kind}`, { model, options, rc_options, lang, project }),
  wind: (model: Model, params: Partial<WindParams>) => post<{ model: Model; summary: WindSummary }>("/api/loads/wind", { model, params }),
  deflection: (model: Model, limits: Partial<DeflectionLimits>, wind_factor: number | null) =>
    post<DeflectionResult>("/api/design/deflection", { model, limits, wind_factor }),
  catalog: async (): Promise<SteelCatalog> => {
    const r = await fetch(`${BASE}/api/sections/catalog`);
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r.json();
  },
  rcDesign: (model: Model, options: Record<string, unknown>) => post<RcDesignResult>("/api/design/rc", { model, options }),
  importDxf: (dxf: string, options: Partial<DxfOptions>) => post<Model>("/api/import/dxf", { dxf, options }),
  report: (req: ReportRequest) => postBlob("/api/report", req),
  drawings: (req: DrawingsRequest) => postBlob("/api/drawings", req),
  calcSheet: (req: CalcSheetRequest) => postBlob("/api/report/calcsheet", req),
  health: async () => { try { const r = await fetch(`${BASE}/api/health`); return r.ok; } catch { return false; } },
};
