/**
 * Light and dark mode. The colours of panels and text are CSS variables behind the Tailwind classes (tailwind.config.js);
 * this file has the colours that are drawn: the 3D view, its labels and the small previews.
 */
export type Theme = "dark" | "light";

const DARK = {
  // labels in the 3D view
  label: "#d3dce6", labelBg: "rgba(11,15,20,0.78)", labelBorder: "rgba(127,147,171,0.25)",
  labelMember: "#e6edf5", labelReaction: "#7ef0b0", labelUplift: "#ff7ad9", labelTributary: "#ffd9a0",
  labelArea: "#ffb870", labelNodal: "#ff8fa3", labelLine: "#ffe08a",
  // grid lines and dimensions
  grid: "#3d5168", gridName: "#9fc3e6", dim: "#7fa6c9", dimText: "#d8e8f7", dimOverall: "#c7d6e6", dimOverallText: "#ffffff",
  // members and panels without a result colour
  selected: "#3fb6ff", neutral: "#5b6b7e", untraced: "#2a3442", noValue: "#586a80",
  slab: "#8fa3b8", wall: "#a7b4c2", masonry: "#d08a6a", footing: "#6b7a8c", node: "#c8d3df", hinge: "#ffffff",
  support: "#29d17a", supportGlow: "#0c4d2b", meshEdge: "#0b0f14", diagramLine: "#ffffff", fade: "#1b2430",
  // drawing: lines that are not members yet, member ends that nothing holds, joints that touch a member without being joined
  sketch: "#f3a6e8", loose: "#ffc53d", unjoined: "#ff4d6d",
  // applied loads
  loadArea: "#ff9d3b", loadNodal: "#ff4d6d", loadLine: "#ffd166",
  tributaryLow: "#5a4326", tributaryHigh: "#f0a14a", tributaryOpacity: 0.3,
  // light on the model
  sky: "#bcd3ff", ground: "#1a1f26", ambient: 0.55, key: 1.1, fill: 0.35,
  /** members by type (legend: TYPE_LABELS in three/Members.tsx) */
  type: {
    column: "#7fb6dc", main: "#d6a45e", secondary: "#b68fe0", brace: "#6fd3b0", chord: "#e0b25a", web: "#e58f6f",
    purlin: "#9fb7c9", rafter: "#d98b4a", rib: "#e6c06a", ring: "#8fc3e6", lattice: "#c792ea",
  } as Record<string, string>,
  /** engineering contour scale: blue (low), green (moderate), yellow (high), orange (very high), red (critical) */
  ramp: ["#1b1fa8", "#1446ff", "#0a8cff", "#00c8e6", "#00d68f", "#16d93a", "#9be21d", "#f2e600", "#ffb000", "#ff6a00", "#e0161b"],
};

export type Scene = typeof DARK;

const LIGHT: Scene = {
  label: "#1c2a38", labelBg: "rgba(255,255,255,0.88)", labelBorder: "rgba(73,90,108,0.35)",
  labelMember: "#1c2a38", labelReaction: "#065f46", labelUplift: "#a21caf", labelTributary: "#7c3a00",
  labelArea: "#8a3d00", labelNodal: "#a8123a", labelLine: "#6b4e00",
  grid: "#8fa2b5", gridName: "#1d5a8c", dim: "#4b7aa3", dimText: "#1f4a6e", dimOverall: "#2f4d68", dimOverallText: "#0a131d",
  selected: "#0a84ff", neutral: "#93a2b2", untraced: "#d3dbe4", noValue: "#b7c2ce",
  slab: "#7d93a9", wall: "#8796a6", masonry: "#b5623f", footing: "#8b99a8", node: "#3d4f62", hinge: "#1c2a38",
  support: "#12a05a", supportGlow: "#000000", meshEdge: "#0b0f14", diagramLine: "#1c2a38", fade: "#dfe6ed",
  sketch: "#b0359c", loose: "#b86e00", unjoined: "#d6204a",
  loadArea: "#e06c00", loadNodal: "#d6204a", loadLine: "#b88a00",
  tributaryLow: "#f0cf9f", tributaryHigh: "#cf6f0a", tributaryOpacity: 0.45,
  sky: "#ffffff", ground: "#c4ced8", ambient: 1.7, key: 1.6, fill: 0.8,
  type: {
    column: "#3f7fae", main: "#b0762a", secondary: "#8557bd", brace: "#23936c", chord: "#a87a14", web: "#c25a34",
    purlin: "#5f7d94", rafter: "#a85a18", rib: "#a5821f", ring: "#3f86b5", lattice: "#9648c4",
  },
  // same order of hues; cyan to yellow are deeper so that thin lines and small arrows show on white
  ramp: ["#1b1fa8", "#1446ff", "#0a84f5", "#00a3c4", "#00a876", "#12a82c", "#79b000", "#dcb800", "#f59300", "#f25a00", "#d01217"],
};

const SCENES: Record<Theme, Scene> = { dark: DARK, light: LIGHT };

const stored = (): Theme => { try { return localStorage.getItem("theme") === "light" ? "light" : "dark"; } catch { return "dark"; } };
let current: Theme = stored();

/** The colours of the theme in use. In a component use the hook useScene() of the store, which also redraws it on a change. */
export const scene = () => SCENES[current];
export const initialTheme = current;

export function applyTheme(t: Theme) {
  current = t;
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch { /* storage unavailable */ }
}
