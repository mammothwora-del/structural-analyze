/** Load rules of the Ministerial Regulation on structural design, B.E. 2566 (2023), in force since 4 March 2024. */
import type { Model } from "./types";

/** Wind factor of the strength combinations, clause 7: 0.75(1.4D + 1.7L) + 1.6W and 0.9D + 1.6W. */
export const TH_WIND = 1.6;

const isLow = (f: number) => Math.abs(f) > 1 + 1e-6 && Math.abs(f) < TH_WIND - 1e-6; // 1.0 and less: service combinations
const windCases = (m: Model) => new Set(m.load_cases.filter((c) => c.type === "wind").map((c) => c.id));

/** Combinations of a Thai model with a wind factor under 1.6 (same rule as low_wind_factor in generator.py). */
export function lowWind(m: Model): string[] {
  if (m.settings?.standard !== "TH") return [];
  const wind = windCases(m);
  return m.combinations.filter((c) => Object.entries(c.factors).some(([k, f]) => wind.has(k) && isLow(f))).map((c) => c.id);
}

/** Raise those factors to 1.6 and write the new equation in the name of the combinations that the program made. */
export function raiseWind(m: Model): void {
  const low = new Set(lowWind(m)), wind = windCases(m);
  for (const c of m.combinations) {
    if (!low.has(c.id)) continue;
    for (const [k, f] of Object.entries(c.factors)) if (wind.has(k) && isLow(f)) c.factors[k] = Math.sign(f) * TH_WIND;
    c.name = c.name.replace("0.75(1.4D + 1.7L + 1.7W)", "0.75(1.4D + 1.7L) + 1.6W").replace("0.9D + 1.3W", "0.9D + 1.6W");
  }
}
