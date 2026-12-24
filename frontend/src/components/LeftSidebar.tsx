import { useEffect, useState } from "react";
import type { Section } from "../lib/types";
import { defaultStandard } from "../lib/workflow";
import { useScene, useStore, useU, type StructType } from "../store";
import { elementColorKey, TYPE_LABELS } from "../three/Members";
import { GenPreview, isRoofTruss, PicturePicker, TRUSS_TYPES, TrussTypePicker } from "./GenPreview";
import { SectionEditor } from "./SectionEditor";

const list = (s: string) => s.split(/[,\s]+/).filter(Boolean).map(Number).filter((x) => x > 0);

export function LeftSidebar() {
  const [tab, setTab] = useState<"generate" | "model" | "sections">("generate");
  return (
    <aside className="w-[270px] shrink-0 border-r border-ink-800 bg-ink-900 flex flex-col min-h-0">
      <div className="flex border-b border-ink-800">
        {(["generate", "model", "sections"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`flex-1 py-2 text-[11px] uppercase tracking-wider font-semibold ${tab === t ? "text-accent border-b-2 border-accent" : "text-ink-400 hover:text-ink-200"}`}>
            {t === "generate" ? "Generate" : t === "model" ? "Model" : "Sections"}
          </button>
        ))}
      </div>
      <div className="flex-1 overflow-y-auto p-3">
        {tab === "generate" && <Generator />}
        {tab === "model" && <ModelTree />}
        {tab === "sections" && <Sections />}
      </div>
    </aside>
  );
}

const F = ({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) => (
  <label className="block mb-2">
    <div className="flex justify-between text-[11px] text-ink-400 mb-0.5"><span>{label}</span>{hint && <span className="text-ink-500">{hint}</span>}</div>
    {children}
  </label>
);

const OCCUPANCY: Record<string, { label: string; q: number }[]> = {
  // Thai Ministerial Regulation No. 6 (B.E. 2527) live loads, kg/m² — verify against the regulation in force.
  TH: [
    { label: "Residence / house (150 kg/m²)", q: 150 }, { label: "School, condo, hotel, hospital (200)", q: 200 },
    { label: "Office, bank (250)", q: 250 }, { label: "Commercial, assembly hall (300)", q: 300 },
    { label: "Market, dept. store, car park (400)", q: 400 }, { label: "Warehouse, factory, library (500)", q: 500 },
  ],
  EN1990: [
    { label: "Residential, cat. A (1.5 kN/m²)", q: 1.5 / 0.00980665 }, { label: "Office, cat. B (3.0)", q: 3.0 / 0.00980665 },
    { label: "Assembly, cat. C3 (5.0)", q: 5.0 / 0.00980665 }, { label: "Shopping, cat. D1 (4.0)", q: 4.0 / 0.00980665 },
  ],
  ASCE7: [
    { label: "Residential (40 psf)", q: 40 * 4.88243 }, { label: "Office (50 psf)", q: 50 * 4.88243 },
    { label: "Corridors above 1st floor (80 psf)", q: 80 * 4.88243 }, { label: "Assembly, movable seats (100 psf)", q: 100 * 4.88243 },
  ],
};
const MATS: Record<string, string[]> = { TH: ["TH-fc240", "TH-fc280", "TH-fc320", "TH-fc210", "TH-fc180"], EN1990: ["C30/37", "C25/30", "C40/50"], ASCE7: ["C30/37", "C25/30", "C40/50"] };
const KGM2 = 0.00980665; // kN/m² per kg/m²

const STRUCT_LABEL: Record<StructType, string> = {
  blank: "Blank: draw it yourself (วาดเอง)",
  house: "House (plan per storey, balconies, pitched roof)",
  building: "Multi-storey building (frame, slabs, walls, bracing)",
  truss2d: "Planar truss (12 types)",
  warehouse: "Steel warehouse (roof trusses or portal frame)",
  space_truss: "Space truss roof (double-layer grid)",
  lattice_roof: "Lattice roof (barrel vault, dome)",
};

function Generator() {
  const { genType: type, genKey, set } = useStore();
  return (
    <div>
      <div className="panel-title mb-2">Structure type</div>
      <select className="input mb-3" value={type} onChange={(e) => set({ genType: e.target.value as StructType })}>
        {(Object.keys(STRUCT_LABEL) as StructType[]).map((t) => <option key={t} value={t}>{STRUCT_LABEL[t]}</option>)}
      </select>
      {type === "blank" && <BlankGen key={genKey} />}
      {type === "house" && <HouseGen key={genKey} />}
      {type === "building" && <BuildingGen key={genKey} />}
      {type === "truss2d" && <TrussGen key={genKey} />}
      {type === "warehouse" && <WarehouseGen key={genKey} />}
      {type === "space_truss" && <SpaceGen key={genKey} />}
      {type === "lattice_roof" && <LatticeGen key={genKey} />}
    </div>
  );
}

/** The start screen asks for the model of the form that it opens: make it once, with the sizes shown in the form. */
function useGenRun(params: Record<string, unknown>) {
  const { genRun, set, generate } = useStore();
  useEffect(() => {
    if (!genRun || !useStore.getState().genRun) return;       // the second look: effects run twice in development
    set({ genRun: null });
    generate(params, genRun === "startup");
  }, [genRun]); // eslint-disable-line react-hooks/exhaustive-deps
}

const STD_OPTIONS = (
  <>
    <option value="TH">Thai — EIT 1008 / Ministerial Regulation, DPT 1301/1302</option>
    <option value="EN1990">Eurocode EN 1990</option>
    <option value="ASCE7">ASCE 7 LRFD</option>
  </>
);
const STEEL_FOR: Record<string, string> = { TH: "SS400", EN1990: "S355", ASCE7: "A992" };

/** Number input bound to an SI state value, shown in the selected unit system. */
function useSI<T extends Record<string, unknown>>(init: T) {
  const u = useU();
  const [p, setP] = useState(init);
  const num = (k: keyof T, kind: Parameters<typeof u.c>[0] | null, step?: number) => (
    <input className="input" type="number" step={step ?? "any"} value={kind ? +u.c(kind, p[k] as number).toFixed(4) : (p[k] as number)}
      onChange={(e) => setP({ ...p, [k]: kind ? u.si(kind, +e.target.value) : +e.target.value })} />
  );
  return { p, setP, num, u };
}

function GenNote({ children }: { children: React.ReactNode }) {
  return <div className="text-[10px] text-ink-400 leading-snug mb-2">{children}</div>;
}

/** Grid, levels and starting sizes only: the members are drawn in the 3D view (components/DrawBar.tsx). */
function BlankGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({ x: [4, 4, 4], y: [4, 4], h: [3, 3], support: "fixed", standard: defaultStandard() as string, qa: 100 });
  const L = u.u("length");
  const [text, setText] = useState<Record<string, string>>({});
  const spans = (k: "x" | "y" | "h") => (
    <input className="input" value={text[k + u.sys] ?? p[k].map((v) => +u.c("length", v).toFixed(3)).join(", ")} onChange={(e) => {
      setText({ ...text, [k + u.sys]: e.target.value });
      const v = list(e.target.value).map((x) => u.si("length", x));
      if (v.length) setP({ ...p, [k]: v });
    }} />
  );
  const params = { type: "blank", x_spans: p.x, y_spans: p.y, story_heights: p.h, support: p.support, standard: p.standard, allowable_bearing: p.qa };
  useGenRun(params);
  return (
    <div>
      <div className="mb-2 rounded border border-accent/40 bg-accent/10 p-2 text-[11px] leading-snug text-ink-200">
        ได้เส้นกริดเปล่าไว้วาดเอง: เลือกเสา คาน ค้ำยัน โครงถัก พื้น หรือผนัง กับวัสดุและขนาดที่แถบเครื่องมือเหนือภาพ 3 มิติ แล้วลากเส้นหรือสี่เหลี่ยม สิ่งที่ลากเป็นชิ้นส่วนทันที
      </div>
      <F label="Standard (combinations, materials)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <F label={`X spans (${L})`} hint="grid 1, 2, 3…">{spans("x")}</F>
      <F label={`Y spans (${L})`} hint="grid A, B, C…">{spans("y")}</F>
      <F label={`Storey heights (${L})`} hint="bottom → top">{spans("h")}</F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Column bases"><select className="input" value={p.support} onChange={(e) => setP({ ...p, support: e.target.value })}><option value="fixed">fixed</option><option value="pinned">pinned</option></select></F>
        <F label={`Soil bearing (${u.u("soil")})`}>{num("qa", "soil")}</F>
      </div>
      <GenNote>The grid only helps to place the lines: members can also be drawn off the grid. Section sizes and footings are starting values, not designed. The model has self-weight only: add the other loads to the members, then run the checks.</GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Start a blank model</button>
    </div>
  );
}

function TrussGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({ truss_type: "pratt", span: 18, height: 2, panels: 6, eave_depth: 0, bottom_rise: 0, spacing: 6, sdl: 0.5, live_load: 0.5, standard: defaultStandard() as string,
    chB: 0.15, chT: 0.008, wD: 0.1016, wT: 0.005 });
  const L = u.u("length"), D = u.u("dim");
  const params = { type: "truss2d", truss_type: p.truss_type, span: p.span, height: p.height, panels: Math.round(p.panels),
    eave_depth: isRoofTruss(p.truss_type) ? p.eave_depth : 0, bottom_rise: p.bottom_rise, spacing: p.spacing, sdl: p.sdl, live_load: p.live_load, standard: p.standard,
    chord: { shape: "box", b: p.chB, h: p.chB, t: p.chT }, web: { shape: "pipe", d: p.wD, t: p.wT } };
  useGenRun(params);
  return (
    <div>
      <div className="text-[11px] text-ink-400 mb-1">Truss type</div>
      <TrussTypePicker value={p.truss_type} onChange={(v) => setP({ ...p, truss_type: v, height: isRoofTruss(v) && !isRoofTruss(p.truss_type) ? 3 : !isRoofTruss(v) && isRoofTruss(p.truss_type) ? 2 : p.height })} />
      <div className="text-[10px] text-ink-400 -mt-1 mb-2">{TRUSS_TYPES.find((t) => t.key === p.truss_type)?.hint}</div>
      <GenPreview params={params} view="front" height={110} />
      <F label="Standard (combinations, steel)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label={`Span (${L})`}>{num("span", "length")}</F>
        <F label={isRoofTruss(p.truss_type) ? `Rise (${L})` : `Depth (${L})`}>{num("height", "length")}</F>
        {p.truss_type !== "fink" && p.truss_type !== "fan" && <F label="Panels">{num("panels", null, 1)}</F>}
        {isRoofTruss(p.truss_type) && <F label={`Depth at supports (${L})`}>{num("eave_depth", "length")}</F>}
        {p.truss_type === "scissors" && <F label={`Bottom chord rise (${L})`} hint="0 = rise/2">{num("bottom_rise", "length")}</F>}
        <F label={`Truss spacing (${L})`}>{num("spacing", "length")}</F>
        <F label={`Roof SDL (${u.u("areaLoad")})`}>{num("sdl", "areaLoad")}</F>
        <F label={`Roof live (${u.u("areaLoad")})`}>{num("live_load", "areaLoad")}</F>
        <F label={`Chord box b=h (${D})`}>{num("chB", "dim")}</F>
        <F label={`Chord wall t (${D})`}>{num("chT", "dim")}</F>
        <F label={`Web tube d (${D})`}>{num("wD", "dim")}</F>
        <F label={`Web wall t (${D})`}>{num("wT", "dim")}</F>
      </div>
      <GenNote>Pin-jointed members (axial force only under nodal loads). Roof load = q × spacing, lumped at the top-chord panel points by tributary length (assumed). Left support pinned, right roller; out-of-plane restraint assumed at every node. Steel: {STEEL_FOR[p.standard]}.</GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Generate truss</button>
    </div>
  );
}

function WarehouseGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({ roof: "pitched", spans: [20] as number[], roof_layout: "repeat", bay: 6, n_bays: 5, eave_height: 6, rise: 2, eave_depth: 1, panels: 8, support: "fixed", sdl: 0.3, live_load: 0.5,
    wind_pressure: 0.8, standard: defaultStandard() as string, roof_bracing: true, wall_bracing: true,
    long_truss: false, long_truss_columns: "ends", long_truss_panels: 2, long_truss_depth: 0, long_truss_lines: "" });
  const [spanText, setSpanText] = useState<Record<string, string>>({});
  const L = u.u("length"), A = u.u("areaLoad");
  const portal = p.roof === "portal";
  const multi = p.spans.length > 1;
  const canContinue = p.roof !== "fink" && p.roof !== "fan";
  const layout = multi && canContinue ? p.roof_layout : "repeat";
  const canLong = multi && !portal;
  const innerLines = p.spans.slice(1).map((_, k) => String.fromCharCode(66 + k));
  const params = { type: "warehouse", ...p, roof_layout: layout, span: p.spans[0], n_spans: p.spans.length, n_bays: Math.round(p.n_bays), panels: Math.round(p.panels), eave_depth: portal ? 0 : p.eave_depth,
    long_truss: canLong && p.long_truss, long_truss_panels: Math.max(1, Math.round(p.long_truss_panels)), long_truss_depth: p.long_truss_depth > 0 ? p.long_truss_depth : null,
    long_truss_lines: p.long_truss_lines.trim() || null };
  const roofs = [...WAREHOUSE_ROOFS.map(([key, label, hint]) => ({ key, label, hint,
    params: { type: "warehouse", roof: key, span: 16, n_bays: 1, eave_height: 5, rise: 2.5, eave_depth: key === "portal" ? 0 : 0.8, panels: 6, roof_bracing: false, wall_bracing: false, wind_pressure: 0 } }))];
  const spanValue = spanText[u.sys] ?? p.spans.map((v) => +u.c("length", v).toFixed(3)).join(", ");
  const setSpans = (txt: string) => {
    setSpanText({ [u.sys]: txt });
    const v = list(txt).map((x) => u.si("length", x));
    if (v.length) setP({ ...p, spans: v });
  };
  const width = p.spans.reduce((a, b) => a + b, 0);
  useGenRun(params);
  return (
    <div>
      <div className="text-[11px] text-ink-400 mb-1">Roof structure</div>
      <PicturePicker options={roofs} value={p.roof} onChange={(v) => setP({ ...p, roof: v })} cols={4} height={30} />
      <GenPreview params={params} />
      <F label="Standard (combinations, steel)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        <div className="col-span-2">
          <F label={`Span lengths (${L})`} hint={multi ? `${p.spans.length} spans, ${+u.c("length", width).toFixed(2)} ${L}` : "e.g. 20, 15"}>
            <input className="input" value={spanValue} onChange={(e) => setSpans(e.target.value)} />
          </F>
        </div>
        {multi && (
          <div className="col-span-2 mb-2">
            <div className="text-[11px] text-ink-400 mb-0.5">Roof over the spans</div>
            <div className="flex rounded border border-ink-700 overflow-hidden text-[11px]">
              {([["repeat", portal ? "Frame per span" : "Truss per span"], ["continuous", portal ? "One rafter, middle columns" : "One truss, middle columns"]] as const).map(([k, l]) => (
                <button key={k} type="button" disabled={k === "continuous" && !canContinue} onClick={() => setP({ ...p, roof_layout: k })}
                  className={`flex-1 py-1 ${layout === k ? "bg-accent text-ink-950 font-semibold" : "text-ink-300 hover:bg-ink-800"} disabled:opacity-40 disabled:hover:bg-transparent`}>{l}</button>
              ))}
            </div>
            <div className="text-[10px] text-ink-500 mt-0.5">
              {!canContinue ? "Fink and fan trusses have a fixed panel layout: one truss per span only."
                : layout === "continuous" ? `One ${portal ? "rafter" : "truss"} over the full width, carried by a column on every inner grid line. Panel points are placed on the column lines; the rise is over the full width.`
                : `A separate ${portal ? "frame" : "truss"} on each span${p.roof === "mono" ? " (saw-tooth)" : ""}, sharing the inner columns.`}
            </div>
          </div>
        )}
        <F label={`Bay spacing (${L})`}>{num("bay", "length")}</F>
        <F label="Number of bays">{num("n_bays", null, 1)}</F>
        <F label={`Eave height (${L})`}>{num("eave_height", "length")}</F>
        <F label={`Roof rise (${L})`}>{num("rise", "length")}</F>
        {!portal && <F label={`Truss depth at eave (${L})`}>{num("eave_depth", "length")}</F>}
        {p.roof !== "fink" && p.roof !== "fan" && <F label={portal ? "Purlin spaces per span" : "Truss panels per span"}>{num("panels", null, 1)}</F>}
        <F label="Column bases"><select className="input" value={p.support} onChange={(e) => setP({ ...p, support: e.target.value })}><option value="fixed">fixed</option><option value="pinned">pinned</option></select></F>
        <F label={`Roof SDL (${A})`}>{num("sdl", "areaLoad")}</F>
        <F label={`Roof live (${A})`}>{num("live_load", "areaLoad")}</F>
        <F label={`Wind net (${A})`}>{num("wind_pressure", "areaLoad")}</F>
      </div>
      <label className="flex items-center gap-2 text-[11px] mb-1"><input type="checkbox" className="accent-sky-400" checked={p.roof_bracing} onChange={(e) => setP({ ...p, roof_bracing: e.target.checked })} />Roof bracing in end bays</label>
      <label className="flex items-center gap-2 text-[11px] mb-2"><input type="checkbox" className="accent-sky-400" checked={p.wall_bracing} onChange={(e) => setP({ ...p, wall_bracing: e.target.checked })} />Wall bracing in end bays</label>
      {canLong && (
        <div className="mb-2 rounded border border-ink-700 p-1.5">
          <label className="flex items-center gap-2 text-[11px]"><input type="checkbox" className="accent-sky-400" checked={p.long_truss} onChange={(e) => setP({ ...p, long_truss: e.target.checked })} />
            Truss along the inner column line{innerLines.length > 1 ? "s" : ""} ({innerLines.join(", ")})</label>
          {p.long_truss && (
            <div className="mt-1.5">
              <F label={`Columns kept on line ${innerLines.join(", ")}`}><select className="input" value={p.long_truss_columns} onChange={(e) => setP({ ...p, long_truss_columns: e.target.value })}>
                <option value="ends">End frames only (truss spans the full length)</option>
                <option value="alternate">Every 2nd frame (truss spans 2 bays)</option>
                <option value="all">All frames (truss only stiffens the line)</option>
              </select></F>
              <div className="grid grid-cols-2 gap-x-2">
                <F label="Panels per bay">{num("long_truss_panels", null, 1)}</F>
                <F label={`Depth (${L}), 0 = roof truss depth`}>{num("long_truss_depth", "length")}</F>
                {innerLines.length > 1 && <div className="col-span-2"><F label="Lines (empty = all inner lines)"><input className="input" placeholder={innerLines.join(", ")} value={p.long_truss_lines} onChange={(e) => setP({ ...p, long_truss_lines: e.target.value })} /></F></div>}
              </div>
              <div className="text-[10px] text-ink-500 leading-snug">Pratt truss between the frames: top chord at the roof truss top on that line (it replaces the purlin there), bottom chord at the roof truss bottom chord, or lower when you give a larger depth. The roof trusses where a column is left out rest on it. Sizes are starting values: run the analysis, then Design, or Suggest sizes.</div>
            </div>
          )}
        </div>
      )}
      <GenNote>{portal ? "Portal frames: I-section rafters rigidly connected to the columns (no haunches modelled)" : "Roof trusses on steel columns, bottom-chord ties with vertical bracing in the end bays"}, simply supported purlins and eave struts. Roof sheeting spans one way to the purlins (assumed). Several spans share the internal columns, or carry one continuous roof on middle columns. Untick a bracing option to see the stability check report the mechanism. Steel: {STEEL_FOR[p.standard]}.</GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Generate warehouse</button>
    </div>
  );
}

const WAREHOUSE_ROOFS: [string, string, string][] = [
  ["pitched", "Pratt", "pitched Pratt roof truss"], ["howe_roof", "Howe", "pitched Howe roof truss"], ["fink", "Fink", "Fink (W) roof truss"],
  ["fan", "Fan", "fan roof truss"], ["scissors", "Scissors", "scissors truss (raised bottom chord)"], ["bowstring", "Bowstring", "curved top chord"],
  ["mono", "Mono", "mono-pitch truss (lean-to / saw-tooth when multi-span)"], ["portal", "Portal", "portal frame with I-section rafters, no truss"],
];

const LATTICE_SHAPES = [
  { key: "barrel", label: "Barrel vault", hint: "cylindrical lattice shell", params: { type: "lattice_roof", shape: "barrel", span: 24, rise: 6, length: 30, n_arc: 8, n_long: 6 }, view: "iso" as const },
  { key: "dome", label: "Dome", hint: "spherical lattice dome", params: { type: "lattice_roof", shape: "dome", diameter: 24, dome_rise: 7, n_rings: 4, n_sectors: 12 }, view: "iso" as const },
];
const LATTICE_PATTERNS: Record<string, [string, string, string][]> = {
  barrel: [["braced", "Braced", "quads with one diagonal (herringbone)"], ["cross", "Cross-braced", "quads with X diagonals"], ["ribbed", "Ribbed", "arches and longitudinals only (frame action)"]],
  dome: [["schwedler", "Schwedler", "ribs, rings and one diagonal per panel"], ["lamella", "Lamella", "rotated rings, fully triangulated"], ["ribbed", "Ribbed", "ribs and rings only (frame action)"]],
};

function LatticeGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({ shape: "barrel", pattern: "braced", span: 24, rise: 6, length: 36, n_arc: 12, n_long: 12, diameter: 30, dome_rise: 7.5, n_rings: 6, n_sectors: 16,
    support_height: 0, sdl: 0.3, live_load: 0.5, standard: defaultStandard() as string, d: 0.1397, t: 0.0063 });
  const L = u.u("length"), A = u.u("areaLoad"), D = u.u("dim");
  const barrel = p.shape === "barrel";
  const { d, t, ...rest } = p;
  const params = { type: "lattice_roof", ...rest, n_arc: Math.round(p.n_arc), n_long: Math.round(p.n_long), n_rings: Math.round(p.n_rings), n_sectors: Math.round(p.n_sectors),
    member: { shape: "pipe", d, t } };
  const patterns = LATTICE_PATTERNS[p.shape].map(([key, label, hint]) => ({ key, label, hint, view: "iso" as const,
    params: barrel ? { type: "lattice_roof", shape: "barrel", pattern: key, span: 24, rise: 6, length: 24, n_arc: 6, n_long: 4 }
      : { type: "lattice_roof", shape: "dome", pattern: key, diameter: 24, dome_rise: 7, n_rings: 3, n_sectors: 10 } }));
  useGenRun(params);
  return (
    <div>
      <PicturePicker options={LATTICE_SHAPES} value={p.shape} onChange={(v) => setP({ ...p, shape: v, pattern: LATTICE_PATTERNS[v][0][0] })} cols={2} height={44} />
      <div className="text-[11px] text-ink-400 mb-1">Pattern</div>
      <PicturePicker options={patterns} value={p.pattern} onChange={(v) => setP({ ...p, pattern: v })} cols={3} height={34} />
      <GenPreview params={params} />
      <F label="Standard (combinations, steel)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        {barrel ? <>
          <F label={`Span (${L})`}>{num("span", "length")}</F>
          <F label={`Rise (${L})`}>{num("rise", "length")}</F>
          <F label={`Length (${L})`}>{num("length", "length")}</F>
          <F label="Segments across">{num("n_arc", null, 1)}</F>
          <F label="Bays along">{num("n_long", null, 1)}</F>
        </> : <>
          <F label={`Diameter (${L})`}>{num("diameter", "length")}</F>
          <F label={`Rise (${L})`}>{num("dome_rise", "length")}</F>
          <F label="Rings">{num("n_rings", null, 1)}</F>
          <F label="Sectors">{num("n_sectors", null, 1)}</F>
        </>}
        <F label={`Support level (${L})`}>{num("support_height", "length")}</F>
        <F label={`Roof SDL (${A})`}>{num("sdl", "areaLoad")}</F>
        <F label={`Roof live (${A})`}>{num("live_load", "areaLoad")}</F>
        <F label={`Tube d (${D})`}>{num("d", "dim")}</F>
        <F label={`Tube wall t (${D})`}>{num("t", "dim")}</F>
      </div>
      <GenNote>Single-layer steel tube lattice with rigid joints, pinned along the springing line (ring beam or walls assumed rigid). Roof load lumped at the nodes by tributary plan area (assumed). Linear analysis only: buckling and snap-through, which usually govern lattice shells, are NOT checked. Steel: {STEEL_FOR[p.standard]}.</GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Generate {barrel ? "barrel vault" : "dome"}</button>
    </div>
  );
}

function SpaceGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({ nx: 8, ny: 6, module: 2, depth: 1.5, column_height: 5, supports: "perimeter", sdl: 0.5, live_load: 0.75, standard: defaultStandard() as string });
  const L = u.u("length"), A = u.u("areaLoad");
  const params = { type: "space_truss", ...p, nx: Math.round(p.nx), ny: Math.round(p.ny) };
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <F label="Standard (combinations, steel)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Modules in X">{num("nx", null, 1)}</F>
        <F label="Modules in Y">{num("ny", null, 1)}</F>
        <F label={`Module size (${L})`}>{num("module", "length")}</F>
        <F label={`Grid depth (${L})`}>{num("depth", "length")}</F>
        <F label={`Column height (${L})`} hint="0 = on supports">{num("column_height", "length")}</F>
        <F label="Supports"><select className="input" value={p.supports} onChange={(e) => setP({ ...p, supports: e.target.value })}><option value="perimeter">perimeter (every 2nd node)</option><option value="corners">4 corners</option></select></F>
        <F label={`Roof SDL (${A})`}>{num("sdl", "areaLoad")}</F>
        <F label={`Roof live (${A})`}>{num("live_load", "areaLoad")}</F>
      </div>
      <GenNote>Square-on-square double-layer grid of pin-jointed tubes. Roof load lumped at the top nodes by tributary plan area (assumed). Steel: {STEEL_FOR[p.standard]}.</GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Generate space truss</button>
    </div>
  );
}

function BuildingGen() {
  const { generate, busy } = useStore();
  const u = useU();
  // state is kept in SI (m, kN/m², kN/m³...) and shown in the selected unit system
  const preset = (std: string) => ({ standard: std, mat: MATS[std][0], ll: std === "TH" ? 250 * KGM2 : std === "ASCE7" ? 50 * 0.04788 : 3.0, rll: std === "TH" ? 50 * KGM2 : std === "ASCE7" ? 20 * 0.04788 : 1.0, sdl: std === "TH" ? 150 * KGM2 : 1.5 });
  const [p, setP] = useState({
    x: [6, 6, 6], y: [5, 5], h: [4, 3.5, 3.5, 3.5], colB: 0.4, colH: 0.4, mbB: 0.3, mbH: 0.6, sbB: 0.25, sbH: 0.45,
    sec: "y", slab: 0.18, support: "fixed", fB: 2.0, fT: 0.6, wind: 1.0, cs: 0.08, qa: 250, ...preset(defaultStandard()),
    slabModel: "shell", mesh: 1.0, grade: true, walls: "none", wallT: 0.2, bracing: "none",
  });
  const [lists, setLists] = useState<Record<string, string>>({});
  const listText = (k: "x" | "y" | "h") => lists[k + u.sys] ?? p[k].map((v) => +u.c("length", v).toFixed(3)).join(", ");
  const num = (k: keyof typeof p, kind: Parameters<typeof u.c>[0] | null, step?: number) => (
    <input className="input" type="number" step={step ?? "any"} value={kind ? +u.c(kind, p[k] as number).toFixed(4) : (p[k] as number)}
      onChange={(e) => setP({ ...p, [k]: kind ? u.si(kind, +e.target.value) : +e.target.value })} />
  );
  const setStd = (std: string) => setP({ ...p, ...preset(std) });
  const params = {
    x_spans: p.x, y_spans: p.y, story_heights: p.h,
    column: { shape: "rect", b: p.colB, h: p.colH, material: p.mat },
    main_beam: { shape: "rect", b: p.mbB, h: p.mbH, material: p.mat },
    secondary_beam: { shape: "rect", b: p.sbB, h: p.sbH, material: p.mat },
    secondary_beams: p.sec, slab_thickness: p.slab, sdl: p.sdl, live_load: p.ll, roof_live_load: p.rll,
    support: p.support, footing: { B: p.fB, L: p.fB, t: p.fT }, wind_pressure: p.wind, seismic_cs: p.cs, standard: p.standard, allowable_bearing: p.qa,
    slab_model: p.slabModel, mesh_size: p.mesh, mesh_grading: p.grade, walls: p.walls, wall_thickness: p.wallT, bracing: p.bracing,
  };
  const run = () => generate(params);
  const listInput = (k: "x" | "y" | "h") => (
    <input className="input" value={listText(k)} onChange={(e) => {
      setLists({ ...lists, [k + u.sys]: e.target.value });
      const v = list(e.target.value).map((x) => u.si("length", x));
      if (v.length) setP({ ...p, [k]: v });
    }} />
  );
  const L = u.u("length"), D = u.u("dim"), A = u.u("areaLoad");
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <div className="panel-title mb-2">Design standard</div>
      <F label="Standard (combinations, presets)">
        <select className="input" value={p.standard} onChange={(e) => setStd(e.target.value)}>
          <option value="TH">Thai — EIT 1008 / Ministerial Regulation, DPT 1301/1302</option>
          <option value="EN1990">Eurocode EN 1990</option>
          <option value="ASCE7">ASCE 7 LRFD</option>
        </select>
      </F>
      <div className="panel-title mt-3 mb-2">Grid & storeys</div>
      <F label={`X spans (${L})`} hint="grid 1, 2, 3…">{listInput("x")}</F>
      <F label={`Y spans (${L})`} hint="grid A, B, C…">{listInput("y")}</F>
      <F label={`Storey heights (${L})`} hint="bottom → top">{listInput("h")}</F>
      <div className="panel-title mt-3 mb-2">Members ({D})</div>
      <F label="Material"><select className="input" value={p.mat} onChange={(e) => setP({ ...p, mat: e.target.value })}>{[...MATS[p.standard], ...Object.values(MATS).flat().filter((m) => !MATS[p.standard].includes(m))].filter((m, i, a) => a.indexOf(m) === i).map((m) => <option key={m} value={m}>{m}</option>)}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Column b">{num("colB", "dim")}</F>
        <F label="Column h">{num("colH", "dim")}</F>
        <F label="Main beam b">{num("mbB", "dim")}</F>
        <F label="Main beam h">{num("mbH", "dim")}</F>
        <F label="Sec. beam b">{num("sbB", "dim")}</F>
        <F label="Sec. beam h">{num("sbH", "dim")}</F>
      </div>
      <F label="Secondary beams"><select className="input" value={p.sec} onChange={(e) => setP({ ...p, sec: e.target.value })}><option value="none">none</option><option value="y">run along Y (mid-bay)</option><option value="x">run along X (mid-bay)</option></select></F>
      <F label={`Slab thickness (${D})`}>{num("slab", "dim")}</F>
      <F label="Slab analysis">
        <select className="input" value={p.slabModel} onChange={(e) => setP({ ...p, slabModel: e.target.value })}>
          <option value="shell">Shell FEM (plate + membrane) — calculated</option>
          <option value="tributary">Tributary areas (45°) — assumed</option>
        </select>
      </F>
      <F label="Shear walls (shell FEM)">
        <select className="input" value={p.walls} onChange={(e) => setP({ ...p, walls: e.target.value })}>
          <option value="none">none</option>
          <option value="x">outer frames, parallel to X (middle bay)</option>
          <option value="xy">outer frames, X and Y (middle bays)</option>
        </select>
      </F>
      {p.walls !== "none" && <F label={`Wall thickness (${D})`}>{num("wallT", "dim")}</F>}
      <F label="Steel bracing (end bays of outer frames)">
        <select className="input" value={p.bracing} onChange={(e) => setP({ ...p, bracing: e.target.value })}>
          <option value="none">none</option><option value="x">X-bracing</option><option value="diagonal">single diagonal</option>
        </select>
      </F>
      {(p.slabModel === "shell" || p.walls !== "none") && <>
        <F label={`Shell mesh size (${L})`} hint="smaller = more accurate, slower">{num("mesh", "length")}</F>
        <label className="flex items-center gap-2 text-[11px] mb-2"><input type="checkbox" className="accent-sky-400" checked={p.grade} onChange={(e) => setP({ ...p, grade: e.target.checked })} />Finer mesh next to beams (¼ and ½ size)</label>
      </>}
      <div className="panel-title mt-3 mb-2">Foundations</div>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Support"><select className="input" value={p.support} onChange={(e) => setP({ ...p, support: e.target.value })}><option value="fixed">fixed</option><option value="pinned">pinned</option></select></F>
        <F label={`q allow (${u.u("soil")})`}>{num("qa", "soil")}</F>
        <F label={`Footing B=L (${L})`}>{num("fB", "length")}</F>
        <F label={`Footing t (${L})`}>{num("fT", "length")}</F>
      </div>
      <div className="panel-title mt-3 mb-2">Loads ({A})</div>
      <F label="Occupancy preset (live load)">
        <select className="input" value="" onChange={(e) => e.target.value && setP({ ...p, ll: +e.target.value * KGM2 })}>
          <option value="">Choose…</option>
          {OCCUPANCY[p.standard].map((o) => <option key={o.label} value={o.q}>{o.label}</option>)}
        </select>
      </F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="SDL">{num("sdl", "areaLoad")}</F>
        <F label="Live">{num("ll", "areaLoad")}</F>
        <F label="Roof live">{num("rll", "areaLoad")}</F>
        <F label="Wind net">{num("wind", "areaLoad")}</F>
        <F label="Seismic Cs">{num("cs", null, 0.01)}</F>
      </div>
      <div className="text-[10px] text-ink-400 leading-snug mb-2">
        {p.standard === "TH" ? "Thai presets: load factors per EIT 1008-38 strength design (1.4D+1.7L …), seismic combos in DPT 1301/1302 style, live loads per Ministerial Regulation No. 6. Verify against the editions in force. " : ""}
        Wind and seismic generators are simplified (uniform net pressure; ELF with user Cs) — not a DPT 1311 / DPT 1301 / code calculation. Self-weight is in case DL.
      </div>
      <button className="btn-primary w-full" disabled={busy} onClick={run}>Generate building</button>
    </div>
  );
}

function ModelTree() {
  const { model, hiddenTypes, set, maxLevel, exploded, isolated } = useStore();
  const c = useScene();
  if (!model) return null;
  const levels = Math.max(0, ...model.elements.map((e) => e.level ?? 0));
  const count = (k: string) => k === "slab" ? model.slabs.length : k === "wall" ? (model.walls?.length ?? 0) : k === "masonry" ? model.loads.filter((l) => l.wall).length : k === "footing" ? model.supports.filter((s) => !s.lateral).length :
    model.elements.filter((e) => elementColorKey(e) === k).length;
  const all: [string, string, string][] = [
    ...Object.keys(TYPE_LABELS).map((k) => [k, TYPE_LABELS[k], c.type[k]] as [string, string, string]),
    ["slab", "Slabs", c.slab], ["wall", "Walls", c.wall], ["masonry", "Masonry walls (loads)", c.masonry], ["footing", "Supports & footings", c.footing]];
  const types = all.filter(([k]) => count(k) > 0);
  return (
    <div>
      <div className="panel-title mb-2">Structural components</div>
      {types.map(([k, label, color]) => (
        <label key={k} className="flex items-center gap-2 py-1 cursor-pointer">
          <input type="checkbox" checked={!hiddenTypes[k]} onChange={() => set({ hiddenTypes: { ...hiddenTypes, [k]: !hiddenTypes[k] } })} className="accent-sky-400" />
          <span className="w-3 h-3 rounded-sm" style={{ background: color }} />
          <span className="flex-1">{label}</span>
          <span className="num text-ink-400">{count(k)}</span>
        </label>
      ))}
      <div className="panel-title mt-4 mb-1">Section cut (show up to level)</div>
      <input type="range" min={1} max={levels} value={maxLevel ?? levels} onChange={(e) => set({ maxLevel: +e.target.value >= levels ? null : +e.target.value })} className="w-full accent-sky-400" />
      <div className="text-ink-400 text-[11px]">{maxLevel === null ? "All levels" : `Levels 1–${maxLevel}`}</div>
      <div className="panel-title mt-4 mb-1">Exploded view</div>
      <input type="range" min={0} max={6} step={0.25} value={exploded} onChange={(e) => set({ exploded: +e.target.value })} className="w-full accent-sky-400" />
      <div className="text-ink-400 text-[11px]">{exploded ? `+${exploded} m per level` : "Off"}</div>
      {isolated && <button className="btn mt-3 w-full" onClick={() => set({ isolated: null })}>Show all ({isolated.length} isolated)</button>}
      <div className="panel-title mt-4 mb-1">Model summary</div>
      <div className="text-[11px] text-ink-300 space-y-0.5">
        <div>Nodes: <span className="num">{model.nodes.length}</span></div>
        <div>Frame members: <span className="num">{model.elements.length}</span></div>
        <div>Slab panels: <span className="num">{model.slabs.length}</span></div>
        <div>Supports: <span className="num">{model.supports.length}</span></div>
        <div>Load cases: <span className="num">{model.load_cases.length}</span>, combinations: <span className="num">{model.combinations.length}</span></div>
      </div>
      {model.notes?.length ? (<>
        <div className="panel-title mt-4 mb-1">Model assumptions</div>
        <ul className="text-[10px] text-amber-200/80 leading-snug list-disc pl-4 space-y-0.5">{model.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      </>) : null}
      <AddNode />
      <div className="mt-4 text-[10px] text-ink-400 leading-snug">Editing: draw members, slabs and walls with the toolbar above the 3D view (เสา คาน ค้ำยัน โครงถัก พื้น ผนัง); nodes are made at their ends. A node can also be added here; set end releases (pin / truss), sections, supports and loads in the right panel. Slabs and shear walls are analysed with shell elements.</div>
    </div>
  );
}

function AddNode() {
  const { model, editModel, set } = useStore();
  const u = useU();
  const [c, setC] = useState({ x: 0, y: 0, z: 0 });
  if (!model) return null;
  const add = () => {
    let k = model.nodes.length + 1;
    while (model.nodes.some((n) => n.id === `N${k}`)) k++;
    const id = `N${k}`;
    const lv = model.grid?.levels ?? [];
    const level = lv.reduce((best, l, i) => (Math.abs(l.z - c.z) < Math.abs(lv[best].z - c.z) ? i : best), 0);
    editModel((m) => { m.nodes.push({ id, x: c.x, y: c.y, z: c.z, level }); });
    set({ selection: { kind: "node", id }, mode: "model" });
  };
  return (
    <div>
      <div className="panel-title mt-4 mb-1">Add node ({u.u("length")})</div>
      <div className="grid grid-cols-3 gap-1">
        {(["x", "y", "z"] as const).map((k) => (
          <input key={k} className="input" type="number" step="any" title={k} placeholder={k} value={+u.c("length", c[k]).toFixed(4)}
            onChange={(e) => setC({ ...c, [k]: u.si("length", +e.target.value) })} />
        ))}
      </div>
      <button className="btn mt-1 w-full" onClick={add}>Add node</button>
    </div>
  );
}

function Sections() {
  const { model, editModel, redesign, busy, steelBusy, selectMembers } = useStore();
  const [edit, setEdit] = useState<string | null>(null);
  const [newId, setNewId] = useState("");
  if (!model) return null;
  const steelMat = Object.keys(model.materials).find((k) => model.materials[k].kind === "steel") ?? Object.keys(model.materials)[0];
  const save = (k: string, sec: Section, rerun: boolean) => {
    editModel((m) => { m.sections[k] = sec; });
    setEdit(null);
    if (rerun) redesign();
  };
  return (
    <div>
      <div className="panel-title mb-2">Materials</div>
      {Object.entries(model.materials).map(([k, m]) => (
        <div key={k} className="flex justify-between text-[11px] py-0.5 border-b border-ink-800"><span>{m.name}</span><span className="num text-ink-400">E {+(m.E / 1000).toFixed(1)} GPa · γ {+m.density.toFixed(2)}</span></div>
      ))}
      <div className="panel-title mt-4 mb-1">Sections</div>
      <div className="text-[10px] text-ink-500 mb-1.5">The generator's sizes are starting values, not designed. Click a section to change its shape and size for every member that uses it, or use Suggest sizes in Design mode.</div>
      {Object.entries(model.sections).map(([k, s]) => {
        const used = model.elements.filter((e) => e.section === k).length;
        return (
          <div key={k} className="border-b border-ink-800">
            <button className={`w-full flex justify-between gap-1 text-left text-[11px] py-1 ${edit === k ? "text-accent" : "hover:text-ink-100"}`} onClick={() => setEdit(edit === k ? null : k)}>
              <span className="truncate"><b className="text-ink-200">{k}</b> {s.name}</span>
              <span className="shrink-0 text-ink-400">{used} used {edit === k ? "▾" : "✎"}</span>
            </button>
            {used > 0 && edit !== k && (
              <button className="text-[10px] text-ink-500 hover:text-accent -mt-1 mb-1" onClick={() => selectMembers(model.elements.filter((e) => e.section === k).map((e) => e.id))}>
                select these {used} members
              </button>
            )}
            {edit === k && (
              <SectionEditor model={model} value={s} onCancel={() => setEdit(null)} onSave={(sec) => save(k, sec, false)}
                onSaveRedesign={busy || steelBusy ? undefined : (sec) => save(k, sec, true)} />
            )}
          </div>
        );
      })}
      <div className="panel-title mt-4 mb-1">New section</div>
      <input className="input mb-1" placeholder="id, e.g. COL2" value={newId} onChange={(e) => setNewId(e.target.value.trim())} />
      {newId && model.sections[newId] && <div className="text-[10px] text-red-300">That id is already used.</div>}
      {newId && !model.sections[newId] && (
        <SectionEditor key="new" model={model} value={{ shape: "I", material: steelMat, ...{ h: 0.3, bf: 0.15, tw: 0.0065, tf: 0.009 } }} saveLabel="Add section"
          onSave={(sec) => { editModel((m) => { m.sections[newId] = sec; }); setNewId(""); }} />
      )}
      <div className="text-[10px] text-ink-400 mt-2">To change only some members: select them (shift-click, Box select, or Select members in the right panel), then change their size in the right panel.</div>
    </div>
  );
}

type Balcony = { floor: number; line: string; from: string; to: string; depth: number };
type Canopy = Balcony & { height: number; thickness: number };
const BAY_NEXT: Record<string, string> = { "#": "o", o: ".", ".": "#" };
const BAY_STYLE: Record<string, string> = { "#": "bg-sky-500/70 text-black", o: "bg-amber-500/80 text-black", ".": "bg-ink-800 text-ink-500" };
const ROOF_LABEL: Record<string, string> = { hip: "Hip (ปั้นหยา)", gable: "Gable (จั่ว)", shed: "Shed (เพิงหมาแหงน)", flat: "Flat RC slab" };

/** Resize a storey bay map to ny rows of nx characters, keeping what was there. */
function fitMap(m: string[] | undefined, nx: number, ny: number, fill: string) {
  return Array.from({ length: ny }, (_, j) => Array.from({ length: nx }, (_, i) => m?.[j]?.[i] ?? fill).join(""));
}

function PlanEditor({ maps, setMaps, nx, ny, storey }: { maps: string[][]; setMaps: (m: string[][]) => void; nx: number; ny: number; storey: number }) {
  const m = maps[storey];
  const yNames = Array.from({ length: ny + 1 }, (_, j) => String.fromCharCode(65 + j));
  const flip = (i: number, j: number) => {
    const rows = m.map((r, jj) => (jj === j ? r.slice(0, i) + BAY_NEXT[r[i]] + r.slice(i + 1) : r));
    setMaps(maps.map((x, k) => (k === storey ? rows : x)));
  };
  const cell = Math.max(14, Math.min(30, Math.floor(200 / Math.max(nx, ny))));
  return (
    <div className="inline-block">
      {Array.from({ length: ny }, (_, r) => ny - 1 - r).map((j) => (
        <div key={j} className="flex items-center">
          <div className="w-6 text-[9px] text-ink-500 text-right pr-1">{yNames[j]}-{yNames[j + 1]}</div>
          {Array.from({ length: nx }, (_, i) => (
            <button key={i} type="button" onClick={() => flip(i, j)} title={`Bay ${yNames[j]}${i + 1}: click to change`}
              className={`m-[1px] rounded-sm text-[10px] font-semibold ${BAY_STYLE[m[j][i]]}`} style={{ width: cell, height: cell }}>
              {m[j][i] === "o" ? "o" : ""}
            </button>
          ))}
        </div>
      ))}
      <div className="flex pl-6">{Array.from({ length: nx }, (_, i) => <div key={i} className="text-[9px] text-ink-500 text-center" style={{ width: cell + 2 }}>{i + 1}-{i + 2}</div>)}</div>
    </div>
  );
}

function HouseGen() {
  const { generate, busy } = useStore();
  const { p, setP, num, u } = useSI({
    x: [4, 4, 3.5], y: [4, 3, 4], h: [3, 3], footing_depth: 1.5, ground_slab: "suspended",
    roof_type: "hip", lower_roof_type: "shed", roof_pitch: 30, overhang: 1.0, rafter_spacing: 1.0, purlin_spacing: 1.0, ridge: "auto",
    colB: 0.2, colH: 0.2, bB: 0.2, bH: 0.4, gbB: 0.2, gbH: 0.55, stB: 0.2, stH: 0.5, mat: "TH-fc240", slab: 0.1,
    rH: 0.1, rB: 0.05, rT: 0.0023, hH: 0.15, hB: 0.05, hT: 0.0032, gH: 0.1, gB: 0.1, gT: 0.0032, pH: 0.1, pB: 0.1, pT: 0.0032, uH: 0.05, uB: 0.05, uT: 0.0023,
    sdl: 100 * KGM2, ll: 150 * KGM2, bll: 150 * KGM2, rsdl: 70 * KGM2, rll: 30 * KGM2, frll: 100 * KGM2, wall: 180 * KGM2, walls_on: "perimeter",
    support: "fixed", fB: 1.2, fT: 0.45, qa: 100, wind: 0.5, cs: 0, standard: defaultStandard() as string, slabModel: "shell", mesh: 0.5, grade: true, floating: "",
    stairs: "auto", stairT: 0.2, sll: 300 * KGM2, maxSpan: 4.5, sbB: 0.2, sbH: 0.3, secLines: "", wallLines: "", csdl: 50 * KGM2, cll: 100 * KGM2,
  });
  const nx = p.x.length, ny = p.y.length, ns = p.h.length;
  const [rawMaps, setMaps] = useState<string[][]>([["###", "o##", "###"], ["##.", "o#.", "##."]]);
  const maps = Array.from({ length: ns }, (_, k) => fitMap(rawMaps[k] ?? rawMaps[rawMaps.length - 1], nx, ny, "#"));
  const [storey, setStorey] = useState(0);
  const st = Math.min(storey, ns - 1);
  const [balconies, setBalconies] = useState<Balcony[]>([{ floor: 2, line: "A", from: "1", to: "3", depth: -1.2 }]);
  const [canopies, setCanopies] = useState<Canopy[]>([]);
  const specs = (t: string) => t.split(/[,;\n]+/).map((x) => x.trim()).filter(Boolean);
  const [lists, setLists] = useState<Record<string, string>>({});
  const listText = (k: "x" | "y" | "h") => lists[k + u.sys] ?? p[k].map((v) => +u.c("length", v).toFixed(3)).join(", ");
  const listInput = (k: "x" | "y" | "h") => (
    <input className="input" value={listText(k)} onChange={(e) => {
      setLists({ ...lists, [k + u.sys]: e.target.value });
      const v = list(e.target.value).map((x) => u.si("length", x));
      if (v.length) setP({ ...p, [k]: v });
    }} />
  );
  const box = (h: number, b: number, t: number) => ({ shape: "box", h, b, t });
  const params = {
    type: "house", x_spans: p.x, y_spans: p.y, story_heights: p.h, plan: maps,
    footing_depth: p.footing_depth, ground_slab: p.ground_slab,
    floating_columns: p.floating.split(/[,\s]+/).filter(Boolean),
    roof_type: p.roof_type, lower_roof_type: p.lower_roof_type, roof_pitch: p.roof_pitch, overhang: p.overhang, rafter_spacing: p.rafter_spacing, purlin_spacing: p.purlin_spacing, ridge: p.ridge,
    balconies: balconies.filter((b) => b.depth !== 0),
    canopies: canopies.filter((c) => c.depth !== 0),
    stairs: p.stairs, stair_thickness: p.stairT, stair_live_load: p.sll, max_slab_span: p.maxSpan,
    secondary_beams: specs(p.secLines), inner_walls: specs(p.wallLines), secondary_beam: { shape: "rect", b: p.sbB, h: p.sbH, material: p.mat },
    canopy_sdl: p.csdl, canopy_live_load: p.cll,
    column: { shape: "rect", b: p.colB, h: p.colH, material: p.mat }, beam: { shape: "rect", b: p.bB, h: p.bH, material: p.mat },
    ground_beam: { shape: "rect", b: p.gbB, h: p.gbH, material: p.mat }, stair_beam: { shape: "rect", b: p.stB, h: p.stH, material: p.mat },
    rafter: box(p.rH, p.rB, p.rT), hip: box(p.hH, p.hB, p.hT), ridge_beam: box(p.gH, p.gB, p.gT), post: box(p.pH, p.pB, p.pT), purlin: box(p.uH, p.uB, p.uT),
    slab_thickness: p.slab, sdl: p.sdl, live_load: p.ll, balcony_live_load: p.bll, roof_sdl: p.rsdl, roof_live_load: p.rll, flat_roof_live_load: p.frll,
    wall_load: p.wall, walls_on: p.walls_on, support: p.support, footing: { B: p.fB, L: p.fB, t: p.fT }, allowable_bearing: p.qa,
    wind_pressure: p.wind, seismic_cs: p.cs, standard: p.standard, slab_model: p.slabModel, mesh_size: p.mesh, mesh_grading: p.grade,
  };
  const L = u.u("length"), D = u.u("dim"), A = u.u("areaLoad");
  const xNames = Array.from({ length: nx + 1 }, (_, i) => String(i + 1));
  const yNames = Array.from({ length: ny + 1 }, (_, j) => String.fromCharCode(65 + j));
  const setB = (k: number, b: Partial<Balcony>) => setBalconies(balconies.map((x, i) => (i === k ? { ...x, ...b } : x)));
  const setC = (k: number, c: Partial<Canopy>) => setCanopies(canopies.map((x, i) => (i === k ? { ...x, ...c } : x)));
  const roofSel = (k: "roof_type" | "lower_roof_type") => (
    <select className="input" value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })}>
      {Object.entries(ROOF_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  const steelRow = (label: string, h: keyof typeof p, b: keyof typeof p, t: keyof typeof p) => (
    <div className="grid grid-cols-3 gap-x-1">
      <F label={`${label} h`}>{num(h, "dim")}</F><F label="b">{num(b, "dim")}</F><F label="t">{num(t, "dim")}</F>
    </div>
  );
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <F label="Standard (combinations, presets)"><select className="input" value={p.standard} onChange={(e) => setP({ ...p, standard: e.target.value })}>{STD_OPTIONS}</select></F>
      <div className="panel-title mt-3 mb-2">Grid & storeys</div>
      <F label={`X spans (${L})`} hint="grid 1, 2, 3…">{listInput("x")}</F>
      <F label={`Y spans (${L})`} hint="grid A, B, C…">{listInput("y")}</F>
      <F label={`Storey heights (${L})`} hint="from ground beam, bottom → top">{listInput("h")}</F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label={`Footing to ground beam (${L})`} hint="0 = none">{num("footing_depth", "length")}</F>
        <F label="Ground floor slab"><select className="input" value={p.ground_slab} onChange={(e) => setP({ ...p, ground_slab: e.target.value })}>
          <option value="suspended">on ground beams</option><option value="on_grade">on grade (not modelled)</option></select></F>
      </div>
      <div className="panel-title mt-3 mb-1">Plan of each storey</div>
      <div className="flex gap-1 mb-1">
        {Array.from({ length: ns }, (_, k) => (
          <button key={k} type="button" onClick={() => setStorey(k)} className={`px-2 py-0.5 rounded text-[11px] ${k === st ? "bg-accent text-ink-950 font-semibold" : "bg-ink-800 text-ink-300"}`}>Storey {k + 1}</button>
        ))}
      </div>
      <PlanEditor maps={maps} setMaps={setMaps} nx={nx} ny={ny} storey={st} />
      <div className="text-[10px] text-ink-400 leading-snug mb-2 mt-1">
        Click a bay: <span className="text-sky-400">room</span> → <span className="text-amber-400">room with floor opening</span> (stair, double height) → none.
        A bay with no room above gets a roof. Columns run down to the footings.
      </div>
      <F label="Floating columns (start on beams)" hint="e.g. B2@2"><input className="input" placeholder="grid@floor, …" value={p.floating} onChange={(e) => setP({ ...p, floating: e.target.value })} /></F>
      <div className="panel-title mt-3 mb-2">Balconies (cantilever)</div>
      {balconies.map((b, k) => (
        <div key={k} className="grid grid-cols-[2.2rem_2.6rem_2.4rem_2.4rem_1fr_1.2rem] gap-1 items-end mb-1">
          <F label="Floor"><input className="input" type="number" value={b.floor} onChange={(e) => setB(k, { floor: Math.round(+e.target.value) })} /></F>
          <F label="Line"><select className="input" value={b.line} onChange={(e) => setB(k, { line: e.target.value, from: yNames.includes(e.target.value) ? "1" : "A", to: yNames.includes(e.target.value) ? String(nx + 1) : yNames[ny] })}>{[...yNames, ...xNames].map((n) => <option key={n}>{n}</option>)}</select></F>
          <F label="From"><select className="input" value={b.from} onChange={(e) => setB(k, { from: e.target.value })}>{(yNames.includes(b.line) ? xNames : yNames).map((n) => <option key={n}>{n}</option>)}</select></F>
          <F label="To"><select className="input" value={b.to} onChange={(e) => setB(k, { to: e.target.value })}>{(yNames.includes(b.line) ? xNames : yNames).map((n) => <option key={n}>{n}</option>)}</select></F>
          <F label={`Depth (${L})`} hint="±"><input className="input" type="number" step="any" value={+u.c("length", b.depth).toFixed(3)} onChange={(e) => setB(k, { depth: u.si("length", +e.target.value) })} /></F>
          <button type="button" className="mb-2 text-ink-400 hover:text-red-400" title="Remove" onClick={() => setBalconies(balconies.filter((_, i) => i !== k))}>×</button>
        </div>
      ))}
      <button type="button" className="text-[11px] text-accent mb-1" onClick={() => setBalconies([...balconies, { floor: 2, line: yNames[ny], from: "1", to: "2", depth: 1.2 }])}>+ Add balcony</button>
      <div className="text-[10px] text-ink-400 leading-snug mb-2">Depth + points towards higher X / Y, − towards lower. Floor 1 = ground floor, floor {ns + 1} = roof deck.</div>
      <div className="panel-title mt-3 mb-2">Canopies (RC slab on a lintel beam)</div>
      {canopies.map((c, k) => (
        <div key={k} className="mb-1">
          <div className="grid grid-cols-[2.2rem_2.6rem_2.4rem_2.4rem_1fr_1.2rem] gap-1 items-end">
            <F label="Floor"><input className="input" type="number" value={c.floor} onChange={(e) => setC(k, { floor: Math.round(+e.target.value) })} /></F>
            <F label="Line"><select className="input" value={c.line} onChange={(e) => setC(k, { line: e.target.value, from: yNames.includes(e.target.value) ? "1" : "A", to: yNames.includes(e.target.value) ? String(nx + 1) : yNames[ny] })}>{[...yNames, ...xNames].map((n) => <option key={n}>{n}</option>)}</select></F>
            <F label="From"><select className="input" value={c.from} onChange={(e) => setC(k, { from: e.target.value })}>{(yNames.includes(c.line) ? xNames : yNames).map((n) => <option key={n}>{n}</option>)}</select></F>
            <F label="To"><select className="input" value={c.to} onChange={(e) => setC(k, { to: e.target.value })}>{(yNames.includes(c.line) ? xNames : yNames).map((n) => <option key={n}>{n}</option>)}</select></F>
            <F label={`Depth (${L})`} hint="±"><input className="input" type="number" step="any" value={+u.c("length", c.depth).toFixed(3)} onChange={(e) => setC(k, { depth: u.si("length", +e.target.value) })} /></F>
            <button type="button" className="mb-2 text-ink-400 hover:text-red-400" title="Remove" onClick={() => setCanopies(canopies.filter((_, i) => i !== k))}>×</button>
          </div>
          <div className="grid grid-cols-2 gap-x-2">
            <F label={`Height above floor (${L})`}><input className="input" type="number" step="any" value={+u.c("length", c.height).toFixed(3)} onChange={(e) => setC(k, { height: u.si("length", +e.target.value) })} /></F>
            <F label={`Slab t (${D})`}><input className="input" type="number" step="any" value={+u.c("dim", c.thickness).toFixed(4)} onChange={(e) => setC(k, { thickness: u.si("dim", +e.target.value) })} /></F>
          </div>
        </div>
      ))}
      <button type="button" className="text-[11px] text-accent mb-1" onClick={() => setCanopies([...canopies, { floor: 1, line: "A", from: "1", to: String(nx + 1), depth: -1.0, height: 2.2, thickness: 0.1 }])}>+ Add canopy</button>
      <div className="panel-title mt-3 mb-2">Stairs and extra beams</div>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Stairs" hint="in floor openings"><select className="input" value={p.stairs} onChange={(e) => setP({ ...p, stairs: e.target.value })}><option value="auto">dog-leg in each opening</option><option value="none">none</option></select></F>
        <F label={`Stair waist t (${D})`}>{num("stairT", "dim")}</F>
        <F label={`Max slab span (${L})`} hint="0 = no auto beams">{num("maxSpan", "length")}</F>
      </div>
      <F label="Secondary beams (m)" hint="x=6.0 A-B@2, …"><input className="input" placeholder="x=… grid-grid@floor" value={p.secLines} onChange={(e) => setP({ ...p, secLines: e.target.value })} /></F>
      <F label="Walls off the grid (m)" hint="beam under each"><input className="input" placeholder="x=2.0 A-C@2, y=5.5 1-2@2" value={p.wallLines} onChange={(e) => setP({ ...p, wallLines: e.target.value })} /></F>
      <div className="text-[10px] text-ink-400 leading-snug mb-2">A stair goes in the bay below each floor opening (marked o): two flights and a half landing on a beam between the far columns. A room whose shorter side is longer than the max slab span gets secondary beams (a starting value, not a code limit). Lines: x=2.0 A-C@2 = at x 2.0 m from grid A to C on floor 2.</div>
      <div className="panel-title mt-3 mb-2">Roof</div>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Main roof">{roofSel("roof_type")}</F>
        <F label="Lower roofs">{roofSel("lower_roof_type")}</F>
        <F label="Pitch (°)">{num("roof_pitch", null, 1)}</F>
        <F label={`Eave overhang (${L})`}>{num("overhang", "length")}</F>
        <F label={`Rafter spacing ≤ (${L})`}>{num("rafter_spacing", "length")}</F>
        <F label={`Purlin spacing (${L})`} hint="plan">{num("purlin_spacing", "length")}</F>
        <F label="Ridge"><select className="input" value={p.ridge} onChange={(e) => setP({ ...p, ridge: e.target.value })}><option value="auto">along longer side</option><option value="x">along X</option><option value="y">along Y</option></select></F>
      </div>
      <div className="panel-title mt-3 mb-2">RC members ({D})</div>
      <F label="Concrete"><select className="input" value={p.mat} onChange={(e) => setP({ ...p, mat: e.target.value })}>{Object.values(MATS).flat().filter((m, i, a) => a.indexOf(m) === i).map((m) => <option key={m} value={m}>{m}</option>)}</select></F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Column b">{num("colB", "dim")}</F><F label="Column h">{num("colH", "dim")}</F>
        <F label="Beam b">{num("bB", "dim")}</F><F label="Beam h">{num("bH", "dim")}</F>
        <F label="Ground beam b">{num("gbB", "dim")}</F><F label="Ground beam h">{num("gbH", "dim")}</F>
        <F label="Stair landing beam b">{num("stB", "dim")}</F><F label="Stair landing beam h">{num("stH", "dim")}</F>
        <F label="Secondary beam b">{num("sbB", "dim")}</F><F label="Secondary beam h">{num("sbH", "dim")}</F>
        <F label="Slab t">{num("slab", "dim")}</F>
        <F label="Slab analysis"><select className="input" value={p.slabModel} onChange={(e) => setP({ ...p, slabModel: e.target.value })}><option value="shell">Shell FEM</option><option value="tributary">Tributary (45°)</option></select></F>
      </div>
      {p.slabModel === "shell" && <F label={`Shell mesh size (${L})`} hint="smaller = more accurate, slower">{num("mesh", "length")}</F>}
      {p.slabModel === "shell" && <label className="flex items-center gap-2 text-[11px] mb-2"><input type="checkbox" className="accent-sky-400" checked={p.grade} onChange={(e) => setP({ ...p, grade: e.target.checked })} />Finer mesh next to beams (¼ and ½ size)</label>}
      <div className="panel-title mt-3 mb-2">Roof steel, box sections ({D}, {STEEL_FOR[p.standard]})</div>
      {steelRow("Rafter", "rH", "rB", "rT")}
      {steelRow("Hip / valley", "hH", "hB", "hT")}
      {steelRow("Ridge beam", "gH", "gB", "gT")}
      {steelRow("King post", "pH", "pB", "pT")}
      {steelRow("Purlin", "uH", "uB", "uT")}
      <div className="panel-title mt-3 mb-2">Foundations</div>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Support"><select className="input" value={p.support} onChange={(e) => setP({ ...p, support: e.target.value })}><option value="fixed">fixed</option><option value="pinned">pinned</option></select></F>
        <F label={`q allow (${u.u("soil")})`}>{num("qa", "soil")}</F>
        <F label={`Footing B=L (${L})`}>{num("fB", "length")}</F>
        <F label={`Footing t (${L})`}>{num("fT", "length")}</F>
      </div>
      <div className="panel-title mt-3 mb-2">Loads ({A})</div>
      <F label="Occupancy preset (floor live load)">
        <select className="input" value="" onChange={(e) => e.target.value && setP({ ...p, ll: +e.target.value * KGM2 })}>
          <option value="">Choose…</option>
          {OCCUPANCY[p.standard].map((o) => <option key={o.label} value={o.q}>{o.label}</option>)}
        </select>
      </F>
      <div className="grid grid-cols-2 gap-x-2">
        <F label="Floor finishes">{num("sdl", "areaLoad")}</F>
        <F label="Floor live">{num("ll", "areaLoad")}</F>
        <F label="Balcony live">{num("bll", "areaLoad")}</F>
        <F label="Roof covering" hint="sloped">{num("rsdl", "areaLoad")}</F>
        <F label="Roof live" hint="plan">{num("rll", "areaLoad")}</F>
        <F label="RC roof live">{num("frll", "areaLoad")}</F>
        <F label="Stair live" hint="starting value">{num("sll", "areaLoad")}</F>
        <F label="Canopy finishes">{num("csdl", "areaLoad")}</F>
        <F label="Canopy live">{num("cll", "areaLoad")}</F>
        <F label="Wall (per m² of wall)">{num("wall", "areaLoad")}</F>
        <F label="Walls on"><select className="input" value={p.walls_on} onChange={(e) => setP({ ...p, walls_on: e.target.value })}><option value="perimeter">outside walls</option><option value="all">all bay edges</option><option value="none">none</option></select></F>
        <F label="Wind net">{num("wind", "areaLoad")}</F>
        <F label="Seismic Cs">{num("cs", null, 0.01)}</F>
      </div>
      <GenNote>
        Starting values, not a design: defaults are typical Thai house values (walls: half-brick 180 kg/m², roof tiles + purlins 70 kg/m², roof live 30 kg/m², floor live 150 kg/m², Ministerial Regulation No. 6) — check them for your project.
        Roof: one roof over each connected part of the plan (L, T, U shapes get valleys), equal pitch on every slope. Steel rafters from the beams (wall plates) to the ridge, hips and valleys; ridge beam on king posts standing on the beams; purlins and a fascia at the overhang tip. Tiles are not modelled: their load goes to the purlins by tributary band (assumed). A gable roof has gable ends at the short end edges. Where a roof meets a higher part of the house, a steel beam runs along that wall.
        Stairs: waist slab as shells, steps as load (riser/2 of concrete, risers ≤ 18 cm); in tributary mode each flight + landing spans one way to its beams (assumed). Canopies cantilever from a lintel beam on the columns. Stair geometry is not checked against building regulations.
        Wind and seismic are the simplified generators (uniform net pressure on the walls; ELF with your Cs), not DPT 1311 / 1301 calculations.
      </GenNote>
      <button className="btn-primary w-full" disabled={busy} onClick={() => generate(params)}>Generate house</button>
    </div>
  );
}
