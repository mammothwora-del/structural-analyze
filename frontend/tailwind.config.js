import colors from "tailwindcss/colors.js";
import plugin from "tailwindcss/plugin.js";

/**
 * Light and dark mode: the classes stay the same (text-ink-400, bg-ink-900, text-red-300 ...), the colours behind them are
 * CSS variables that change with <html data-theme="light|dark">. Write screens with these classes only, no hex colours.
 * Colours of the 3D view and of drawn shapes are in src/lib/theme.ts.
 */
const INK = {
  //     dark       light       used for
  950: ["#0b0f14", "#eff3f7"], // page, text on accent buttons
  900: ["#10161d", "#ffffff"], // panels, inputs
  850: ["#141b24", "#ffffff"], // menus, cards
  800: ["#19222d", "#e4eaf1"], // buttons, row lines, hover
  700: ["#243040", "#c8d3de"], // borders, hover
  600: ["#33445a", "#a0b0c0"], // strong lines, active switch (not for text)
  500: ["#788ca3", "#56677a"], // hints
  400: ["#7f93ab", "#495a6c"], // secondary text
  300: ["#a9b8c9", "#36475a"],
  200: ["#d3dce6", "#1c2a38"], // main text
  100: ["#eef3f8", "#0a131d"], // emphasised text
};
// Second colour of the icons: what acts on the structure or comes out of it. The same orange as the loads in the 3D view.
const ACTION = { DEFAULT: ["#ff9d3b", "#c75a00"] };
const ACCENT = { DEFAULT: ["#3fb6ff", "#0a5bad"], dim: ["#1f6f9e", "#9cc6ea"] };

// Status colours are written for a dark background (pale text shades 50-400). In light mode the same class gives a dark shade.
// Shades 500 and up are used as tints and lines and stay as they are.
const SWAP = { 50: 950, 100: 900, 200: 800, 300: 700, 400: 600 };
const SWAP_BRIGHT = { 50: 950, 100: 950, 200: 900, 300: 800, 400: 700 }; // hues that are too bright for text on white
const HUES = {
  red: SWAP, rose: SWAP, pink: SWAP, fuchsia: SWAP, purple: SWAP, violet: SWAP, indigo: SWAP, blue: SWAP, emerald: SWAP_BRIGHT,
  orange: SWAP_BRIGHT, amber: SWAP_BRIGHT, yellow: SWAP_BRIGHT, lime: SWAP_BRIGHT, green: SWAP_BRIGHT, teal: SWAP_BRIGHT, cyan: SWAP_BRIGHT, sky: SWAP_BRIGHT,
};

const rgb = (hex) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16)).join(" ");
const vars = { dark: {}, light: {} };
const themed = (name, dark, light) => {
  vars.dark[`--${name}`] = rgb(dark);
  vars.light[`--${name}`] = rgb(light);
  return `rgb(var(--${name}) / <alpha-value>)`;
};
const table = (name, shades) => Object.fromEntries(Object.entries(shades).map(([k, [d, l]]) => [k, themed(k === "DEFAULT" ? name : `${name}-${k}`, d, l)]));
const hues = Object.fromEntries(Object.entries(HUES).map(([h, swap]) => [h, table(h, Object.fromEntries(Object.entries(swap).map(([k, to]) => [k, [colors[h][k], colors[h][to]]])))]));

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { ink: table("ink", INK), accent: table("accent", ACCENT), action: table("action", ACTION), ...hues },
      opacity: { 92: "0.92" },
      fontFamily: { sans: ["IBM Plex Sans Thai", "IBM Plex Sans", "system-ui", "sans-serif"], mono: ["IBM Plex Mono", "ui-monospace", "monospace"] },
    },
  },
  plugins: [plugin(({ addBase }) => addBase({
    ":root": { colorScheme: "dark", ...vars.dark },
    ':root[data-theme="light"]': { colorScheme: "light", ...vars.light },
  }))],
};
