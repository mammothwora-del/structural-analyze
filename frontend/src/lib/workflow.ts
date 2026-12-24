import { post, postBlob } from "./api";
import { projectFile, type ProjectSettings } from "./project";
import type { DeflectionLimits, Model, Results } from "./types";

/* ---------------------------------------------------------------- check everything */
export interface CheckItem { name: string; util: number | null; detail: string; element: string | null }
export interface CheckRow {
  part: string; key: string; label: string; n: number; n_fail: number; n_not_covered: number; status: "ok" | "fail" | "not_covered";
  max_util: number | null; worst: CheckItem | null; failing: CheckItem[]; not_covered: string[];
  action: "warnings" | "steel" | "rc" | "defl" | "footings" | "slabs" | "stairs" | "walls" | "wall_footings" | "ductile" | "connections" | "seismic";
}
export interface CheckAllResult {
  rows: CheckRow[]; errors: string[]; warnings: string[]; todo: { key: "wind" | "seismic" | "connections"; text: string }[];
  status: "ok" | "fail" | "incomplete"; counts: Record<"ok" | "fail" | "not_covered", number>;
}
export const checkAll = (model: Model, steel_code: string | undefined, rc_options: Record<string, unknown>,
  deflection: { limits: Partial<DeflectionLimits>; wind_factor: number | null }) =>
  post<CheckAllResult & { results: Results }>("/api/check-all", { model, steel_code, rc_options, deflection });

/* ---------------------------------------------------------------- loads on the foundations */
export interface ColumnLoadOptions { pile_safe_load: number | null; footing_percent: number; min_piles: number }
export interface ColumnLoadRow {
  node: string; grid: string; x: number; y: number; D: number; L: number; DL: number; Wmax: number; Wmin: number; Wh: number;
  Emax: number; Emin: number; Eh: number; Umax?: number; Umax_combo?: string; Umin?: number; Umin_combo?: string; Uh?: number; Um?: number;
  service: number; piles: number | null;
}
/** what a wall brings to the ground along its base (kN): in no row of the supports */
export interface WallBaseLoad { id: string; label: string; length: number; D: number; L: number; DL: number; per_m: number }
export interface ColumnLoads {
  rows: ColumnLoadRow[]; walls: WallBaseLoad[]; totals: { D: number; L: number; DL: number; service: number; piles: number | null }; notes: string[]; has: { W: boolean; E: boolean };
}
export const columnLoads = (model: Model, options: ColumnLoadOptions) => post<ColumnLoads>("/api/column-loads", { model, options });
export const columnLoadsXlsx = (model: Model, options: ColumnLoadOptions) => postBlob("/api/column-loads/xlsx", { model, options });

/* ---------------------------------------------------------------- preferences and autosave (this browser only) */
const get = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k: string, v: string) => { try { localStorage.setItem(k, v); return true; } catch { return false; } };

export type Standard = "TH" | "EN1990" | "ASCE7";
export const defaultStandard = (): Standard => {
  const s = get("standard");
  return s === "EN1990" || s === "ASCE7" ? s : "TH";
};
export const rememberStandard = (s: unknown) => { if (s === "TH" || s === "EN1990" || s === "ASCE7") put("standard", s); };
export const startHidden = () => get("startHidden") === "1";
export const hideStart = (hide: boolean) => put("startHidden", hide ? "1" : "0");

const CURRENT = "autosave", LAST = "autosave.last";
export interface Recovery { text: string; name: string; savedAt: string; members: number }

/** Call once at start: the copy from the last session moves to its own slot, so that this session cannot overwrite it. */
export function takeRecovery(): Recovery | null {
  const now = get(CURRENT);
  if (now) { if (put(LAST, now)) { try { localStorage.removeItem(CURRENT); } catch { /* ignore */ } } }
  const text = now ?? get(LAST);
  if (!text) return null;
  try {
    const d = JSON.parse(text);
    return { text, name: d.model.name ?? "Model", savedAt: d.saved_at, members: d.model.elements.length };
  } catch { return null; }
}

/** False when the browser refused it (storage full or blocked). */
export const autosave = (model: Model, settings: ProjectSettings) => put(CURRENT, JSON.stringify(JSON.parse(projectFile(model, settings))));
