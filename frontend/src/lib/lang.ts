/**
 * Language of the screen. Every text on the screen is written as a pair next to where it is used: tr("ไทย", "English").
 * The components read the language while they draw, and App draws the whole tree again when it changes, so there is no
 * dictionary to keep in step. From the server, names of generated parts (lib/names.ts) and of checks (lib/checks.ts) are
 * translated for the screen; notes, warnings and clause numbers stay as the server sends them.
 */
export type Lang = "th" | "en";
export type Pair = readonly [th: string, en: string];

const stored = (): Lang => { try { return localStorage.getItem("lang") === "en" ? "en" : "th"; } catch { return "th"; } };
let current: Lang = stored();

export const lang = () => current;
export const tr = <T,>(th: T, en: T): T => (current === "th" ? th : en);
/** The text of a pair that is kept in a table. */
export const tp = (p: Pair) => p[current === "th" ? 0 : 1];

export function applyLang(l: Lang) {
  current = l;
  document.documentElement.lang = l;
  try { localStorage.setItem("lang", l); } catch { /* storage unavailable */ }
}
