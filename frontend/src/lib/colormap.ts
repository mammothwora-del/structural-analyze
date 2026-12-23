import * as THREE from "three";
import { scene, type Scene } from "./theme";

const stops = new Map<Scene, THREE.Color[]>();
/** The contour colours of the theme in use (theme.ts), equally spaced over 0..1. */
function ramp() {
  const s = scene();
  if (!stops.has(s)) stops.set(s, s.ramp.map((c) => new THREE.Color(c)));
  return stops.get(s)!;
}

export function colorAt(t: number, out = new THREE.Color()): THREE.Color {
  if (!isFinite(t)) t = 0;
  const cs = ramp();
  const x = Math.min(1, Math.max(0, t)) * (cs.length - 1);
  const k = Math.min(cs.length - 2, Math.floor(x));
  return out.copy(cs[k]).lerp(cs[k + 1], x - k);
}

export function cssColorAt(t: number) {
  return "#" + colorAt(t).getHexString();
}

export interface Scale {
  min: number; max: number; label: string; unit: string;
  /** symmetric diverging scale (for signed quantities shown with sign) */
  signed?: boolean;
  /** optional critical limit: values above are red */
  limit?: number;
  note?: string;
  /** colour mapping: linear or square-root (emphasises small values; legend values stay exact) */
  transform?: "linear" | "sqrt";
  /** physical quantity for unit conversion (values are SI) */
  kind?: import("./units").Kind;
}

export const BANDS = 11;
/** colour position of the critical limit: only values above it use the last (red) band */
const LIMIT_AT = (1 - 1 / BANDS) * 0.99999;

export function normalize(v: number, s: Scale) {
  if (s.limit != null) {
    if (v > s.limit) return 1;
    const t = Math.min(1, Math.max(0, (v - s.min) / (s.limit - s.min)));
    return LIMIT_AT * (s.transform === "sqrt" ? Math.sqrt(t) : t);
  }
  if (s.max - s.min < 1e-15) return 0;
  const t = Math.min(1, Math.max(0, (v - s.min) / (s.max - s.min)));
  return s.transform === "sqrt" ? Math.sqrt(t) : t;
}

/** inverse of normalize: colour position -> value */
export function valueAt(t: number, s: Scale) {
  if (s.limit != null) {
    if (t > LIMIT_AT + 1e-3) return Math.max(s.max, s.limit);
    const w = Math.min(1, t / LIMIT_AT);
    return s.min + (s.transform === "sqrt" ? w * w : w) * (s.limit - s.min);
  }
  const u = s.transform === "sqrt" ? t * t : t;
  return s.min + u * (s.max - s.min);
}
