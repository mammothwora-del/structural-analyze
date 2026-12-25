/**
 * Icons of the program, on a 24 x 24 grid. Two colours with a meaning: the structure is drawn in the colour of the text,
 * what acts on it or comes out of it (load, force, bars, movement) in the colour of the loads in the 3D view.
 *   s = lines of the structure, a = lines of the action, f = faint fill, F = strong fill, d = dots (bars, bolts) in the action colour
 */
interface Glyph { s?: string; a?: string; f?: string; F?: string; d?: [number, number, number][] }

export const GLYPHS = {
  /* ---- general */
  home: { s: "M4 11 12 4l8 7M6 9.5V20h12V9.5M10 20v-5.5h4V20" },
  open: { s: "M3 18.5V6a1 1 0 0 1 1-1h5l2 2.5h7a1 1 0 0 1 1 1V10M3 18.5 5.6 11a1.4 1.4 0 0 1 1.3-1H21l-2.6 8.5a.8.8 0 0 1-.8.5H3.5" },
  save: { s: "M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 4v5h7V4M7.5 20v-6h9v6" },
  undo: { s: "M9 6 4 11l5 5M4 11h10a5.5 5.5 0 0 1 0 11h-3" },
  redo: { s: "m15 6 5 5-5 5M20 11H10a5.5 5.5 0 0 0 0 11h3" },
  trash: { s: "M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10.2 11v5.5M13.8 11v5.5" },
  search: { s: "M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13ZM15.3 15.3 21 21" },
  sun: { s: "M12 7.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9ZM12 2v2.3M12 19.7V22M2 12h2.3M19.7 12H22M4.9 4.9l1.7 1.7M17.4 17.4l1.7 1.7M4.9 19.1l1.7-1.7M17.4 6.6l1.7-1.7" },
  moon: { s: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z" },
  close: { s: "M6 6l12 12M18 6 6 18" },
  check: { s: "m5 12.5 4.7 4.7L19.5 7.3" },
  alert: { s: "M12 4 2.8 19.5h18.4zM12 10v4.6M12 17v.1" },
  info: { s: "M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17ZM12 11v5.5M12 7.8v.1" },
  circle: { s: "M12 4.5a7.5 7.5 0 1 1 0 15 7.5 7.5 0 0 1 0-15Z" },
  play: { s: "M7.5 5.2v13.6L18.5 12z", f: "M7.5 5.2v13.6L18.5 12z" },
  pause: { s: "M8 5v14M16 5v14" },
  plus: { s: "M12 5v14M5 12h14" },
  down: { s: "m6 9 6 6 6-6" },
  right: { s: "m9 6 6 6-6 6" },
  left: { s: "m15 6-6 6 6 6" },
  eye: { s: "M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12ZM12 9.2a2.8 2.8 0 1 1 0 5.6 2.8 2.8 0 0 1 0-5.6Z" },
  full: { s: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" },
  cursor: { s: "M5.5 3.5 19 11.2l-5.9 1.6-2.9 5.7z", f: "M5.5 3.5 19 11.2l-5.9 1.6-2.9 5.7z" },
  boxselect: { s: "M4 7V4h3M10.5 4h3M17 4h3v3M20 10.5v3M4 10.5v3M4 17v3h3", a: "m12 11 8.5 4.6-3.8 1.1-1.8 3.8z" },
  layers: { s: "m12 3.5 9 4.7-9 4.7-9-4.7zM3 12.2l9 4.7 9-4.7M3 16.2l9 4.7 9-4.7" },
  image: { s: "M4 5h16v14H4zM4 16l4.8-4.8 3.7 3.7 2.6-2.6L20 16.5M15.4 8.6v.1" },
  table: { s: "M4 5h16v14H4zM4 9.7h16M4 14.3h16M10 5v14" },
  code: { s: "M8 7l-5 5 5 5M16 7l5 5-5 5M13.8 4.5l-3.6 15" },
  help: { s: "M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17ZM9.6 9.4a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2.9-1.2 1.8M12 16.6v.1" },
  clock: { s: "M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17ZM12 7.5V12l3 2" },
  text: { s: "M3.5 18 8 6.5 12.5 18M5 14.5h6M14.5 18l3-7.5 3 7.5M15.5 15.6h4" },
  isolate: { s: "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4", f: "M9 9h6v6H9z", a: "M9 9h6v6H9z" },
  panelL: { s: "M4 5h16v14H4zM9.5 5v14", f: "M4 5h5.5v14H4z" },
  panelR: { s: "M4 5h16v14H4zM14.5 5v14", f: "M14.5 5H20v14h-5.5z" },
  panelB: { s: "M4 5h16v14H4zM4 14h16", f: "M4 14h16v5H4z" },
  log: { s: "M5 4h14v16H5zM8 8.5h8M8 12h8M8 15.5h5" },
  dxf: { s: "M6 3.5h8.5L19 8v12.5H6zM14.5 3.5V8H19", a: "M9 17.5 12.5 12l3.5 5.5M9 12.5h1M15 12.5h1" },
  tools: { s: "M14.6 6.6a4 4 0 0 0-5.3 5.2L4 17.1 6.9 20l5.3-5.3a4 4 0 0 0 5.2-5.3l-2.5 2.5-2.4-.4-.4-2.4z" },

  /* ---- structures */
  blank: { s: "M4 4v16h16M4 14.7h5M4 9.3h3M9.3 20v-3M14.7 20v-3", a: "m10.5 13.8 7.7-7.7 1.9 1.9-7.7 7.7-2.6.7z" },
  house: { s: "M2.5 11.5 12 4l9.5 7.5M5 9.7V20h14V9.7M5 15h14M12 15v5", f: "M2.5 11.5 12 4l9.5 7.5z" },
  building: { s: "M5 21V4h14v17M5 9.6h14M5 15.3h14M12 4v17M3 21h18", f: "M5 4h14v5.6H5z" },
  warehouse: { s: "M3 20V9.5L12 5l9 4.5V20M3 9.5h18M6 9.5v-1.4M9 9.5V6.6M12 9.5V5M15 9.5V6.6M18 9.5v-1.4M6 9.5l3-3M9 9.5 12 5l3 4.5M18 9.5l-3-3M1.8 20h2.4M19.8 20h2.4" },
  truss: { s: "M2 17.5h20L12 7zM12 7v10.5M7 12.3v5.2M17 12.3v5.2M7 12.3l5 5.2 5-5.2" },
  space: { s: "M3 8.5h18M6 15.5h12M3 8.5l3 7 3-7 3 7 3-7 3 7 3-7M7 20.5v-5M17 20.5v-5" },
  dome: { s: "M2.5 18.5a9.5 9.5 0 0 1 19 0zM12 9v9.5M12 9c-3 1.8-4.8 5-4.8 9.5M12 9c3 1.8 4.8 5 4.8 9.5M4.2 13.2h15.6" },

  /* ---- members */
  sketch: { s: "M4 20 20 4", a: "M4 18a2 2 0 1 1 0 4 2 2 0 0 1 0-4ZM20 2a2 2 0 1 1 0 4 2 2 0 0 1 0-4Z" },
  column: { s: "M9.3 3h5.4v14H9.3zM4.5 17h15v3.8h-15z", f: "M9.3 3h5.4v14H9.3z" },
  beam: { s: "M3 9.5h18v4.5H3zM5 14v6.5M19 14v6.5M5 9.5V4M19 9.5V4", f: "M3 9.5h18v4.5H3z" },
  brace: { s: "M5 3v18M19 3v18M5 5h14", a: "M5 20 19 5.5" },
  member: { s: "M3 17.5h18M3 17.5 12 7l9 10.5", a: "M12 7v10.5" },
  slab: { s: "m2.5 11.5 8.7-6 10.3 4.2-8.7 6zM2.5 11.5v3l10.3 4.2 8.7-6v-3M12.8 15.7v3", f: "m2.5 11.5 8.7-6 10.3 4.2-8.7 6z" },
  wall: { s: "M4 7.5 16 3v13.5L4 21zM16 3l4 2v13.2l-4-1.7M4 21l4 .8 12-3.6", f: "M4 7.5 16 3v13.5L4 21z" },
  stair: { s: "M3 20h4.5v-4.5H12V11h4.5V6.5H21M3 20.5 21 9.8", f: "M3 20h4.5v-4.5H12V11h4.5V6.5H21v3.3L3 20.5z" },
  footing: { s: "M10 3v9M14 3v9M10 12l-5.5 4.2v3.3h15v-3.3L14 12M10 12h4", a: "M7 17.4h10", d: [[8, 17.4, 0], [16, 17.4, 0]] },
  wallfooting: { s: "M10.2 3v11.5M13.8 3v11.5M3.5 14.5h17v4.5h-17z", f: "M3.5 14.5h17v4.5h-17z", a: "M5.5 21.8v-1M9.8 21.8v-1M14.2 21.8v-1M18.5 21.8v-1M12 5v9.5" },
  section: { s: "M5 4h14v3.2h-5.2v9.6H19V20H5v-3.2h5.2V7.2H5z", f: "M5 4h14v3.2h-5.2v9.6H19V20H5v-3.2h5.2V7.2H5z" },
  rc: { s: "M5 3.5h14v17H5z", f: "M5 3.5h14v17H5z", a: "M7.6 6.1h8.8v11.8H7.6z", d: [[9, 7.5, 1.1], [15, 7.5, 1.1], [9, 16.5, 1.1], [12, 16.5, 1.1], [15, 16.5, 1.1]] },
  hoops: { s: "M8 2.5v19M16 2.5v19M8 9.5H2.5M8 15.5H2.5M16 9.5h5.5M16 15.5h5.5", f: "M8 2.5h8v19H8z", a: "M8 4.8h8M8 7.6h8M8 11h8M8 14h8M8 17.4h8M8 20.2h8" },
  joint: { s: "M9.5 3v11M14.5 3v11M4.5 14h15v2.6h-15zM3 20.5h18", d: [[7, 12.6, 0]], a: "M7 11.8v8M17 11.8v8M5.8 11.8h2.4M15.8 11.8h2.4" },
  detail: { s: "M3 9h18v6.5H3zM7 15.5V21M11 15.5V21", a: "M5 11h14M5 13.5h14M5 11v2.5M9 11v2.5M13 11v2.5M17 11v2.5M19 11v2.5" },

  /* ---- loads */
  loads: { s: "M3 17h18M5.5 17l-2 4h4zM18.5 17l-2 4h4z", a: "M5 4v9M12 4v9M19 4v9M3 4h18M3.2 11 5 13.2 6.8 11M10.2 11l1.8 2.2 1.8-2.2M17.2 11l1.8 2.2L20.8 11" },
  wind: { s: "M14.5 21V9.5l3.8-3 3.7 3V21M13 21h10", a: "M2 9h6.2a2.3 2.3 0 1 0-2.2-3M2 13h8.2M2 17h5.4a2 2 0 1 1-1.9 2.7M8.4 11.2l1.9 1.8-1.9 1.8" },
  seismic: { s: "M7.5 14.5V5h9v9.5M7.5 9.7h9M12 5v9.5", a: "M2 18.5h3.2l1.6-2.6 2.2 5.1 2.4-6.4 2.3 6.4 2-3.9 1.4 1.4H22" },
  dead: { s: "M3 19h18M6 15.5h12V19H6z", a: "M12 3v8.5M9.4 9 12 11.7 14.6 9" },
  live: { s: "M3 19h18M12 6.2a1.9 1.9 0 1 1 0 3.8 1.9 1.9 0 0 1 0-3.8ZM8.6 19v-3.6a3.4 3.4 0 0 1 6.8 0V19", a: "M5 5v6M3.4 9.4 5 11l1.6-1.6M19 5v6M17.4 9.4 19 11l1.6-1.6" },
  combo: { s: "M17 5H7l5.5 7L7 19h10", a: "M19 9.5v5M16.5 12h5" },
  cases: { s: "M8 6h13M8 12h13M8 18h13", d: [[4.2, 6, 1.4], [4.2, 12, 1.4], [4.2, 18, 1.4]] },
  nodeload: { s: "M3 16h18M12 14.4a1.6 1.6 0 1 1 0 3.2 1.6 1.6 0 0 1 0-3.2Z", a: "M12 3v9M9.4 9.6 12 12.4l2.6-2.8" },

  /* ---- results */
  loadpath: { s: "M4 4h16v3.4H4zM5.5 7.4V21M18.5 7.4V21M3 21h5M16 21h5", a: "M8 10.5h1.5a2.5 2.5 0 0 1 2.5 2.5v6M9.6 16.8 12 19.4l2.4-2.6" },
  stress: { s: "M3 9.5h18v5.5H3z", a: "M6.5 9.5V15M10 9.5V15M12 9.5V15M14 9.5V15M17.5 9.5V15M12 3v3.6M10.3 5l1.7 1.8L13.7 5" },
  deform: { s: "M3 7.5h18M3 5.5v4M21 5.5v4", a: "M3 7.5c3.5 10 14.5 10 18 0M12 9.6v3M10.4 11l1.6 1.8 1.6-1.8" },
  shear: { s: "M3.5 9.5H12v5H3.5zM12 9.5h8.5v5H12z", a: "M8 2.5v4.6M6.2 5.4 8 7.2l1.8-1.8M16 21.5v-4.6M14.2 18.6 16 16.8l1.8 1.8" },
  axial: { s: "M7.5 9h9v6h-9z", a: "M7.5 12H2M4 9.9 1.9 12 4 14.1M16.5 12H22M20 9.9l2.1 2.1-2.1 2.1" },
  moment: { s: "M3 8h18M3 8v0M5 8l-1.8 3M19 8l1.8 3", a: "M3 8c4 13.5 14 13.5 18 0M7.4 8v6.2M12 8v9.8M16.6 8v6.2" },
  reaction: { s: "M12 2.5v6M7 8.5h10v3.8H7zM3 12.3h18", a: "M7 21.5v-6M12 21.5v-6M17 21.5v-6M5.4 17.3 7 15.4l1.6 1.9M10.4 17.3l1.6-1.9 1.6 1.9M15.4 17.3l1.6-1.9 1.6 1.9" },
  buckling: { s: "M7 21h10M12 21V8", a: "M12 21c7-4.5 7-8.5 0-13M12 2v4.6M10 4.9l2 2.1 2-2.1" },
  dashboard: { s: "M4 4h7v7H4zM4 14h7v6H4zM14 4h6v4h-6z", a: "M14 20v-4M17 20v-8.5M20 20v-6" },
  deflection: { s: "M3 6v5M21 6v5M3 8.5h18", a: "M3 8.5c4 6 14 6 18 0M12 15.5v3M8 20h8M10.2 17l1.8 2 1.8-2" },

  /* ---- documents */
  report: { s: "M6 3.5h8.5L19 8v12.5H6zM14.5 3.5V8H19", a: "M15.2 11.5H9.4l3 3-3 3h5.8" },
  drawing: { s: "M3 4.5h18v15H3zM14 15h7M14 15v4.5", a: "M6 15.5V9l4-2.5L14 9v3M6 12h8" },
  boq: { s: "M5 3.5h14v17H5zM8 7.5h8M8 11.5h3M8 15.5h3", a: "M14 15.8h3M15.5 11v0M14 12.6h3M14.2 10.4h2.6" },
  barlist: { s: "M2.5 5h8.5M16 5h5.5M2.5 10h4.5M12 10h9.5M4 20.5v-5.5h16v5.5", a: "M15 2.5l-3 5M11 7.5l-3 5" },
  foundation: { s: "M4 4h16v16H4zM4 12h16M12 4v16", a: "M8 6v4M6.6 8.7 8 10.3l1.4-1.6M16 6v4M14.6 8.7l1.4 1.6 1.4-1.6M8 14v4M6.6 16.7 8 18.3l1.4-1.6M16 14v4M14.6 16.7l1.4 1.6 1.4-1.6" },
  csv: { s: "M6 3.5h8.5L19 8v12.5H6zM14.5 3.5V8H19", a: "M9 12.5h7M9 16.5h7M12.5 10.5v8" },
  checkall: { s: "M8 5H5v15.5h14V5h-3M8.5 3.5h7v3.3h-7z", a: "m8.3 13.4 2.7 2.8 4.9-5.4" },

  /* ---- tools for one job */
  purlin: { s: "M15.5 8.5V5H7v14h8.5v-3.5", f: "M15.5 8.5V5H7v14h8.5v-3.5", a: "M11.2 1v2.4M9.6 2.2l1.6 1.6 1.6-1.6" },
  retaining: { s: "M8 4h3.2l1.3 12.5H20V20H4v-3.5h3.6z", f: "M8 4h3.2l1.3 12.5H20V20H4v-3.5h3.6z", a: "M21 6h-5.2M21 9.6h-4.4M21 13.2h-3.4M17.3 4.6 15.6 6l1.7 1.4" },
  crane: { s: "M4 21V6M20 21V6M2.5 6h19v3h-19zM10 9v1.6h4V9", a: "M12 10.6v5M12 15.6c2.6 0 2.6 4 0 4a2 2 0 0 1-1.8-1.2" },
  solar: { s: "M2.5 19 8 10h13.5L18 19zM11.4 10 8.6 19M16.6 10l-2.9 9M5.2 14.5h14.6", a: "M5.5 3.2a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6ZM10.6 5.5h1.6M9.2 2.4l1-.8" },

  /* ---- view */
  iso: { s: "m12 3 8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9" },
  top: { s: "m12 3 8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9", F: "m12 3 8 4.5L12 12 4 7.5z" },
  front: { s: "m12 3 8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9", F: "m4 7.5 8 4.5v9l-8-4.5z" },
  side: { s: "m12 3 8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9", F: "m12 12 8-4.5v9L12 21z" },
  persp: { s: "M3 5.5 21 9v6L3 18.5zM9 6.7v10.6M15 7.8v8.4M3 12h18" },
  ortho: { s: "M4 5h16v14H4zM9.3 5v14M14.7 5v14M4 12h16" },
  labels: { s: "M4 7.5V17M2.5 9 4 7.5M8 9.4a2.3 2.3 0 1 1 4 1.7L8 17h4.4M16 8h4l-2.4 3.4a2.8 2.8 0 1 1-2 4.8" },
  dims: { s: "M4 6v12M20 6v12", a: "M4 12h16M6.6 9.6 4.2 12l2.4 2.4M17.4 9.6l2.4 2.4-2.4 2.4" },
} satisfies Record<string, Glyph>;

export type IconName = keyof typeof GLYPHS;

/** `mono`: both colours the same, for icons on a coloured button. */
export function Icon({ name, size = 18, mono, className = "", weight = 1.6 }: { name: IconName; size?: number; mono?: boolean; className?: string; weight?: number }) {
  const g: Glyph = GLYPHS[name];
  const act = mono ? "" : "icon-action";
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={weight} strokeLinecap="round" strokeLinejoin="round" aria-hidden className={`shrink-0 ${className}`}>
      {g.f && <path d={g.f} fill="currentColor" fillOpacity={0.24} stroke="none" />}
      {g.F && <path d={g.F} fill="currentColor" stroke="none" />}
      {g.s && <path d={g.s} />}
      {g.a && <path d={g.a} className={act} />}
      {g.d?.map(([x, y, r], k) => r > 0 && <circle key={k} cx={x} cy={y} r={r} fill="currentColor" stroke="none" className={act} />)}
    </svg>
  );
}
