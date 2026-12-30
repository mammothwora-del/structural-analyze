/** Forms of the model generators (left panel, step 1). Each keeps its own sizes in SI and shows them in the chosen units. */
import { useEffect, useState, type ReactNode } from "react";
import { tp, tr, type Pair } from "../lib/lang";
import type { Kind } from "../lib/units";
import { defaultStandard } from "../lib/workflow";
import { useStore, useU, type StructType } from "../store";
import { GenPreview, isRoofTruss, PicturePicker, TRUSS_TYPES, TrussTypePicker } from "./GenPreview";
import { Icon, type IconName } from "./icons";
import { Group, Segments, Spinner } from "./ui";

const list = (s: string) => s.split(/[,\s]+/).filter(Boolean).map(Number).filter((x) => x > 0);

/* ------------------------------------------------------------------ parts of the forms */
export const F = ({ label, children, hint, wide }: { label: ReactNode; children: ReactNode; hint?: ReactNode; wide?: boolean }) => (
  <label className={`mb-2 block ${wide ? "col-span-2" : ""}`}>
    <span className="mb-0.5 flex justify-between gap-2 text-[12px] leading-snug text-ink-300"><span>{label}</span>{hint && <span className="text-right text-[11px] text-ink-500">{hint}</span>}</span>
    {children}
  </label>
);
const Two = ({ children }: { children: ReactNode }) => <div className="grid grid-cols-2 items-end gap-x-2">{children}</div>;
const Note = ({ children }: { children: ReactNode }) => <div className="mb-2 text-[11.5px] leading-snug text-ink-400">{children}</div>;
export const Check = ({ on, onChange, children }: { on: boolean; onChange: (v: boolean) => void; children: ReactNode }) => (
  <label className="mb-2 flex cursor-pointer items-start gap-2 text-[12px] leading-snug text-ink-200"><input type="checkbox" className="mt-0.5 accent-sky-400" checked={on} onChange={(e) => onChange(e.target.checked)} />{children}</label>
);

/** Text field with the unit written inside it. */
export function WithUnit({ unit, children }: { unit?: string; children: ReactNode }) {
  return unit ? <span className="relative block [&>input]:pr-11">{children}<span className="pointer-events-none absolute inset-y-0 right-2 flex items-center text-[11px] text-ink-500">{unit}</span></span> : <>{children}</>;
}

/** What the model takes for granted: closed, so that the form stays short. */
const Assumptions = ({ children }: { children: ReactNode }) => (
  <Group id="gen.notes" icon="info" title={tr("สิ่งที่โมเดลนี้สมมติไว้", "What this model assumes")} open={false}><div className="space-y-1.5 text-[11.5px] leading-snug text-ink-400">{children}</div></Group>
);

/** The button that makes the model: always in sight at the bottom of the panel. */
function Make({ params, label }: { params: Record<string, unknown>; label: string }) {
  const { generate, busy, model, pristine, backendOk } = useStore();
  const replaces = model && model !== pristine;
  return (
    <div className="sticky bottom-0 z-10 -mx-3 mt-2 border-t border-ink-700 bg-ink-900 px-3 pb-3 pt-2">
      <button className="btn-primary flex w-full items-center justify-center gap-2 !py-2" disabled={busy || !backendOk} onClick={() => generate(params)}>{busy ? <Spinner size={14} /> : <Icon name="play" size={16} mono />}{label}</button>
      {replaces && <div className="mt-1 text-center text-[11px] text-ink-500">{tr("แทนที่โมเดลที่เปิดอยู่ เอาคืนได้ด้วย Ctrl+Z", "Replaces the open model. Ctrl+Z brings it back")}</div>}
    </div>
  );
}

const Std = ({ value, onChange }: { value: string; onChange: (v: string) => void }) => (
  <F label={tr("มาตรฐาน", "Standard")} hint={tr("ชุดรวมน้ำหนัก วัสดุ", "combinations, materials")}>
    <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="TH">{tr("ไทย: วสท. 1008, กฎกระทรวง, มยผ. 1301/1302", "Thai: EIT 1008, Ministerial Reg., DPT 1301/1302")}</option>
      <option value="EN1990">Eurocode EN 1990</option>
      <option value="ASCE7">ASCE 7 LRFD</option>
    </select>
  </F>
);
const Bases = ({ value, onChange }: { value: string; onChange: (v: string) => void }) => (
  <F label={tr("ฐานเสา", "Column bases")}><select className="input" value={value} onChange={(e) => onChange(e.target.value)}><option value="fixed">{tr("ยึดแน่น", "fixed")}</option><option value="pinned">{tr("หมุนได้", "pinned")}</option></select></F>
);

/** The start screen asks for the model of the form that it opens: make it once, with the sizes shown in the form. */
function useGenRun(params: Record<string, unknown>) {
  const { genRun, set, generate } = useStore();
  useEffect(() => {
    if (!genRun || !useStore.getState().genRun) return;       // the second look: effects run twice in development
    set({ genRun: null });
    generate(params, genRun === "startup");
  }, [genRun]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Number input bound to an SI state value, shown in the selected unit system. */
function useSI<T extends Record<string, unknown>>(init: T) {
  const u = useU();
  const [p, setP] = useState(init);
  const num = (k: keyof T, kind: Kind | null, step?: number, unit?: string) => (
    <WithUnit unit={kind ? u.u(kind) : unit}>
      <input className="input num" type="number" step={step ?? "any"} value={kind ? +u.c(kind, p[k] as number).toFixed(4) : (p[k] as number)}
        onChange={(e) => setP({ ...p, [k]: kind ? u.si(kind, +e.target.value) : +e.target.value })} />
    </WithUnit>
  );
  return { p, setP, num, u };
}

/** Span lengths and storey heights as a list: "4, 4, 3.5". */
function useLists<T extends Record<string, unknown>>(p: T, setP: (p: T) => void) {
  const u = useU();
  const [text, setText] = useState<Record<string, string>>({});
  return (k: keyof T & string) => (
    <WithUnit unit={u.u("length")}>
      <input className="input num" value={text[k + u.sys] ?? (p[k] as number[]).map((v) => +u.c("length", v).toFixed(3)).join(", ")} onChange={(e) => {
        setText({ ...text, [k + u.sys]: e.target.value });
        const v = list(e.target.value).map((x) => u.si("length", x));
        if (v.length) setP({ ...p, [k]: v });
      }} />
    </WithUnit>
  );
}
const Grid = ({ lists, h }: { lists: (k: "x" | "y" | "h") => ReactNode; h?: ReactNode }) => (
  <>
    <F label={tr("ช่วงเสาแนว X", "Spans along X")} hint={tr("แนว 1, 2, 3 …", "grid 1, 2, 3 …")}>{lists("x")}</F>
    <F label={tr("ช่วงเสาแนว Y", "Spans along Y")} hint={tr("แนว A, B, C …", "grid A, B, C …")}>{lists("y")}</F>
    <F label={tr("ความสูงแต่ละชั้น", "Storey heights")} hint={h ?? tr("ล่างขึ้นบน", "bottom to top")}>{lists("h")}</F>
  </>
);

/* ------------------------------------------------------------------ values */
const OCCUPANCY: Record<string, { label: Pair; q: number }[]> = {
  // Minimum live loads of the Ministerial Regulation on structural design B.E. 2566 (2023), clause 11, kg/m²
  TH: [
    { label: ["บ้าน ห้องพักโรงแรม คอนโด หอพัก ห้องพิเศษโรงพยาบาล (200 กก./ม²)", "House; hotel, condo, dormitory or private hospital room (200 kg/m²)"], q: 200 },
    { label: ["สำนักงาน ห้องเรียน (250)", "Office, classroom (250)"], q: 250 },
    { label: ["ร้านค้าในตึกแถว ห้องบรรยาย ห้องผู้ป่วยรวม ที่จอดรถเก๋ง (300)", "Shophouse shop, lecture room, hospital ward, car park up to 7 seats (300)"], q: 300 },
    { label: ["ตลาด ห้างสรรพสินค้า โถงและบันไดของโรงแรม โรงเรียน โรงพยาบาล (400)", "Market, department store; halls and stairs of hotels, schools, hospitals (400)"], q: 400 },
    { label: ["โรงงาน คลังสินค้า ห้องเก็บเอกสาร (500)", "Factory, warehouse, document store (500)"], q: 500 },
    { label: ["ห้องเก็บหนังสือ (600)", "Book stacks (600)"], q: 600 }, { label: ["ที่จอดรถโดยสาร รถบรรทุกเปล่า (800)", "Parking of buses and empty trucks (800)"], q: 800 },
  ],
  EN1990: [
    { label: ["ที่พักอาศัย หมวด A (1.5 kN/m²)", "Residential, cat. A (1.5 kN/m²)"], q: 1.5 / 0.00980665 }, { label: ["สำนักงาน หมวด B (3.0)", "Office, cat. B (3.0)"], q: 3.0 / 0.00980665 },
    { label: ["ที่ชุมนุม หมวด C3 (5.0)", "Assembly, cat. C3 (5.0)"], q: 5.0 / 0.00980665 }, { label: ["ร้านค้า หมวด D1 (4.0)", "Shopping, cat. D1 (4.0)"], q: 4.0 / 0.00980665 },
  ],
  ASCE7: [
    { label: ["ที่พักอาศัย (40 psf)", "Residential (40 psf)"], q: 40 * 4.88243 }, { label: ["สำนักงาน (50 psf)", "Office (50 psf)"], q: 50 * 4.88243 },
    { label: ["ทางเดินเหนือชั้นล่าง (80 psf)", "Corridors above 1st floor (80 psf)"], q: 80 * 4.88243 }, { label: ["ที่ชุมนุม เก้าอี้เคลื่อนย้ายได้ (100 psf)", "Assembly, movable seats (100 psf)"], q: 100 * 4.88243 },
  ],
};
const MATS: Record<string, string[]> = { TH: ["TH-fc240", "TH-fc280", "TH-fc320", "TH-fc210", "TH-fc180"], EN1990: ["C30/37", "C25/30", "C40/50"], ASCE7: ["C30/37", "C25/30", "C40/50"] };
const KGM2 = 0.00980665; // kN/m² per kg/m²
const STEEL_FOR: Record<string, string> = { TH: "SS400", EN1990: "S355", ASCE7: "A992" };
const Occupancy = ({ standard, onPick }: { standard: string; onPick: (q: number) => void }) => (
  <F label={tr("ค่าน้ำหนักจรตามการใช้งาน", "Live load by use")}>
    <select className="input" value="" onChange={(e) => e.target.value && onPick(+e.target.value * KGM2)}>
      <option value="">{tr("เลือกประเภทอาคาร", "Choose a use")}</option>
      {OCCUPANCY[standard].map((o) => <option key={o.q} value={o.q}>{tp(o.label)}</option>)}
    </select>
  </F>
);
const Mesh = ({ size, grade, onGrade }: { size: ReactNode; grade: boolean; onGrade: (v: boolean) => void }) => (
  <>
    <F label={tr("ขนาดตาข่ายของแผ่นพื้น", "Mesh size of the slabs")} hint={tr("เล็ก = ละเอียดกว่า ช้ากว่า", "smaller = finer, slower")}>{size}</F>
    <Check on={grade} onChange={onGrade}>{tr("ตาข่ายละเอียดขึ้นใกล้คาน (¼ และ ½ ของขนาด)", "Finer mesh next to beams (¼ and ½ of the size)")}</Check>
  </>
);

/* ------------------------------------------------------------------ kind of structure */
export const STRUCTURES: { id: StructType; icon: IconName; label: Pair; name: Pair }[] = [
  { id: "house", icon: "house", label: ["บ้าน", "House"], name: ["บ้านพักอาศัย", "House"] },
  { id: "building", icon: "building", label: ["อาคาร", "Building"], name: ["อาคารหลายชั้น", "Multi-storey building"] },
  { id: "warehouse", icon: "warehouse", label: ["โกดัง", "Warehouse"], name: ["โกดัง โรงงานโครงเหล็ก", "Steel warehouse"] },
  { id: "truss2d", icon: "truss", label: ["โครงถัก", "Truss"], name: ["โครงถักระนาบเดียว", "Planar truss"] },
  { id: "space_truss", icon: "space", label: ["ถัก 3 มิติ", "Space truss"], name: ["หลังคาโครงถัก 3 มิติ", "Space truss roof"] },
  { id: "lattice_roof", icon: "dome", label: ["โดม โค้ง", "Dome, vault"], name: ["หลังคาโดมและหลังคาโค้ง", "Dome and barrel vault"] },
  { id: "blank", icon: "blank", label: ["วาดเอง", "Draw it"], name: ["กริดเปล่าสำหรับวาดเอง", "Empty grid to draw on"] },
];

export function Generator() {
  const { genType: type, genKey, set } = useStore();
  const Form = { blank: BlankGen, house: HouseGen, building: BuildingGen, truss2d: TrussGen, warehouse: WarehouseGen, space_truss: SpaceGen, lattice_roof: LatticeGen }[type];
  return (
    <div>
      <div role="group" aria-label={tr("ชนิดโครงสร้าง", "Kind of structure")} className="mb-3 grid grid-cols-4 gap-1">
        {STRUCTURES.map((t) => (
          <button key={t.id} type="button" title={tp(t.name)} aria-pressed={type === t.id} onClick={() => set({ genType: t.id })}
            className={`flex flex-col items-center gap-1 rounded-md px-0.5 py-1.5 text-[11.5px] leading-tight ${type === t.id ? "bg-accent font-semibold text-ink-950" : "text-ink-300 hover:bg-ink-800 hover:text-ink-100"}`}>
            <Icon name={t.icon} size={24} weight={1.4} />{tp(t.label)}
          </button>
        ))}
      </div>
      <Form key={`${type}${genKey}`} />
    </div>
  );
}

/** Grid, levels and starting sizes only: the members are drawn in the 3D view (components/DrawBar.tsx). */
function BlankGen() {
  const { p, setP, num } = useSI({ x: [4, 4, 4], y: [4, 4], h: [3, 3], support: "fixed", standard: defaultStandard() as string, qa: 100 });
  const lists = useLists(p, setP);
  const params = { type: "blank", x_spans: p.x, y_spans: p.y, story_heights: p.h, support: p.support, standard: p.standard, allowable_bearing: p.qa };
  useGenRun(params);
  return (
    <div>
      <Note>{tr("ได้เส้นกริดเปล่าไว้วาดเอง เลือก เสา คาน พื้น หรือผนัง ที่แถบเครื่องมือด้านบน แล้วลากในภาพ เส้นที่ลากเป็นชิ้นส่วนทันที", "An empty grid to draw on. Pick column, beam, slab or wall in the tools above and drag in the view: each line is a member at once")}</Note>
      <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      <Grid lists={lists} />
      <Two>
        <Bases value={p.support} onChange={(v) => setP({ ...p, support: v })} />
        <F label={tr("ดินรับน้ำหนักได้", "Soil bearing")}>{num("qa", "soil")}</F>
      </Two>
      <Assumptions><p>{tr("กริดมีไว้ช่วยจับตำแหน่ง วาดนอกกริดก็ได้ ขนาดหน้าตัดและฐานรากเป็นค่าเริ่มต้น ยังไม่ได้ออกแบบ โมเดลมีแค่น้ำหนักตัวเอง ใส่น้ำหนักอื่นให้ชิ้นส่วนก่อนแล้วค่อยตรวจ",
        "The grid only helps to place the lines: members can also be drawn off the grid. Section sizes and footings are starting values, not designed. The model has self-weight only: add the other loads to the members, then run the checks.")}</p></Assumptions>
      <Make params={params} label={tr("เริ่มกริดเปล่า", "Start a blank model")} />
    </div>
  );
}

function TrussGen() {
  const { p, setP, num } = useSI({ truss_type: "pratt", span: 18, height: 2, panels: 6, eave_depth: 0, bottom_rise: 0, spacing: 6, sdl: 0.5, live_load: 0.5, standard: defaultStandard() as string,
    chB: 0.15, chT: 0.008, wD: 0.1016, wT: 0.005 });
  const roof = isRoofTruss(p.truss_type), kind = TRUSS_TYPES.find((t) => t.key === p.truss_type);
  const params = { type: "truss2d", truss_type: p.truss_type, span: p.span, height: p.height, panels: Math.round(p.panels),
    eave_depth: roof ? p.eave_depth : 0, bottom_rise: p.bottom_rise, spacing: p.spacing, sdl: p.sdl, live_load: p.live_load, standard: p.standard,
    chord: { shape: "box", b: p.chB, h: p.chB, t: p.chT }, web: { shape: "pipe", d: p.wD, t: p.wT } };
  useGenRun(params);
  return (
    <div>
      <TrussTypePicker value={p.truss_type} onChange={(v) => setP({ ...p, truss_type: v, height: isRoofTruss(v) && !roof ? 3 : !isRoofTruss(v) && roof ? 2 : p.height })} />
      <Note>{kind && `${kind.label}: ${tp(kind.hint)}`}</Note>
      <GenPreview params={params} view="front" height={110} />
      <Group id="gen.shape" icon="truss" title={tr("รูปทรง", "Shape")}>
        <Two>
          <F label={tr("ช่วงพาด", "Span")}>{num("span", "length")}</F>
          <F label={roof ? tr("ความสูงจั่ว", "Rise") : tr("ความลึก", "Depth")}>{num("height", "length")}</F>
          {p.truss_type !== "fink" && p.truss_type !== "fan" && <F label={tr("จำนวนช่องแบ่ง", "Panels")}>{num("panels", null, 1)}</F>}
          {roof && <F label={tr("ความลึกที่หัวเสา", "Depth at supports")}>{num("eave_depth", "length")}</F>}
          {p.truss_type === "scissors" && <F label={tr("คอร์ดล่างยกขึ้น", "Bottom chord rise")} hint={tr("0 = ครึ่งจั่ว", "0 = rise/2")}>{num("bottom_rise", "length")}</F>}
          <F label={tr("ระยะห่างโครงถัก", "Truss spacing")}>{num("spacing", "length")}</F>
        </Two>
        <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักบนหลังคา", "Roof loads")}>
        <Two><F label={tr("วัสดุมุงและแป", "Roof covering")}>{num("sdl", "areaLoad")}</F><F label={tr("น้ำหนักจร", "Live load")}>{num("live_load", "areaLoad")}</F></Two>
      </Group>
      <Group id="gen.sizes" icon="section" title={tr("ขนาดเหล็ก", "Steel sizes")} tag={<span className="text-[11px] text-ink-500">{tr("ค่าเริ่มต้น", "starting values")}</span>}>
        <Two>
          <F label={tr("คอร์ด กล่อง b=h", "Chord box b=h")}>{num("chB", "dim")}</F><F label={tr("คอร์ด หนา", "Chord wall t")}>{num("chT", "dim")}</F>
          <F label={tr("ตัวแทรก ท่อ d", "Web tube d")}>{num("wD", "dim")}</F><F label={tr("ตัวแทรก หนา", "Web wall t")}>{num("wT", "dim")}</F>
        </Two>
      </Group>
      <Assumptions><p>{tr(`ทุกข้อต่อเป็นหมุด รับแรงตามแนวแกนอย่างเดียว น้ำหนักหลังคา = q × ระยะห่าง ลงที่จุดแบ่งของคอร์ดบนตามความกว้างรับน้ำหนัก (สมมติ) ฐานซ้ายเป็นหมุด ฐานขวาเลื่อนได้ และสมมติว่ามีการยึดออกนอกระนาบทุกจุดต่อ เหล็ก ${STEEL_FOR[p.standard]}`,
        `Pin-jointed members (axial force only under nodal loads). Roof load = q × spacing, lumped at the top-chord panel points by tributary length (assumed). Left support pinned, right roller; out-of-plane restraint assumed at every node. Steel: ${STEEL_FOR[p.standard]}.`)}</p></Assumptions>
      <Make params={params} label={tr("สร้างโครงถัก", "Make the truss")} />
    </div>
  );
}

const WAREHOUSE_ROOFS: [string, string, Pair][] = [
  ["pitched", "Pratt", ["โครงถักจั่วแบบ Pratt", "pitched Pratt roof truss"]], ["howe_roof", "Howe", ["โครงถักจั่วแบบ Howe", "pitched Howe roof truss"]], ["fink", "Fink", ["โครงถักรูป W", "Fink (W) roof truss"]],
  ["fan", "Fan", ["ตัวค้ำแผ่จากคอร์ดล่าง", "fan roof truss"]], ["scissors", "Scissors", ["คอร์ดล่างยกขึ้น ฝ้าโปร่ง", "scissors truss (raised bottom chord)"]], ["bowstring", "Bowstring", ["คอร์ดบนโค้ง", "curved top chord"]],
  ["mono", "Mono", ["ลาดข้างเดียว หลายช่วงเป็นฟันเลื่อย", "mono-pitch truss (lean-to, saw-tooth when multi-span)"]], ["portal", "Portal", ["พอร์ทัลเฟรม คานหลังคาเหล็ก I ไม่มีโครงถัก", "portal frame with I-section rafters, no truss"]],
];

function WarehouseGen() {
  const { p, setP, num, u } = useSI({ roof: "pitched", spans: [20] as number[], roof_layout: "repeat", bay: 6, n_bays: 5, eave_height: 6, rise: 2, eave_depth: 1, panels: 8, support: "fixed", sdl: 0.3, live_load: 0.5,
    wind_pressure: 0.8, standard: defaultStandard() as string, roof_bracing: true, wall_bracing: true,
    long_truss: false, long_truss_columns: "ends", long_truss_panels: 2, long_truss_depth: 0, long_truss_lines: "" });
  const lists = useLists(p, setP);
  const L = u.u("length");
  const portal = p.roof === "portal", multi = p.spans.length > 1, canContinue = p.roof !== "fink" && p.roof !== "fan";
  const layout = multi && canContinue ? p.roof_layout : "repeat";
  const canLong = multi && !portal;
  const innerLines = p.spans.slice(1).map((_, k) => String.fromCharCode(66 + k));
  const params = { type: "warehouse", ...p, roof_layout: layout, span: p.spans[0], n_spans: p.spans.length, n_bays: Math.round(p.n_bays), panels: Math.round(p.panels), eave_depth: portal ? 0 : p.eave_depth,
    long_truss: canLong && p.long_truss, long_truss_panels: Math.max(1, Math.round(p.long_truss_panels)), long_truss_depth: p.long_truss_depth > 0 ? p.long_truss_depth : null,
    long_truss_lines: p.long_truss_lines.trim() || null };
  const roofs = WAREHOUSE_ROOFS.map(([key, label, hint]) => ({ key, label, hint: tp(hint),
    params: { type: "warehouse", roof: key, span: 16, n_bays: 1, eave_height: 5, rise: 2.5, eave_depth: key === "portal" ? 0 : 0.8, panels: 6, roof_bracing: false, wall_bracing: false, wind_pressure: 0 } }));
  const width = p.spans.reduce((a, b) => a + b, 0);
  useGenRun(params);
  return (
    <div>
      <PicturePicker options={roofs} value={p.roof} onChange={(v) => setP({ ...p, roof: v })} cols={4} height={30} />
      <GenPreview params={params} />
      <Group id="gen.shape" icon="warehouse" title={tr("ขนาดอาคาร", "Building size")}>
        <Two>
          <F wide label={tr("ความกว้างแต่ละช่วง", "Span lengths")} hint={multi ? tr(`${p.spans.length} ช่วง รวม ${+u.c("length", width).toFixed(2)} ${L}`, `${p.spans.length} spans, ${+u.c("length", width).toFixed(2)} ${L}`) : tr("หลายช่วงใส่ 20, 15", "e.g. 20, 15")}>{lists("spans")}</F>
          {multi && (
            <div className="col-span-2 mb-2">
              <div className="mb-0.5 text-[12px] text-ink-300">{tr("หลังคาคลุมหลายช่วงแบบไหน", "Roof over the spans")}</div>
              <Segments small label={tr("หลังคาคลุมหลายช่วง", "Roof over the spans")} value={layout as "repeat" | "continuous"} onChange={(v) => { if (v === "repeat" || canContinue) setP({ ...p, roof_layout: v }); }}
                options={[["repeat", tr("แยกทีละช่วง", portal ? "Frame per span" : "Truss per span")], ["continuous", tr("ผืนเดียวตลอด", portal ? "One rafter" : "One truss")]]} />
              <div className="mt-1 text-[11.5px] leading-snug text-ink-400">
                {!canContinue ? tr("Fink และ Fan แบ่งช่องตายตัว จึงใช้ได้แบบแยกทีละช่วงเท่านั้น", "Fink and fan trusses have a fixed panel layout: one truss per span only.")
                  : layout === "continuous" ? tr("หลังคาผืนเดียวเต็มความกว้าง มีเสากลางรับทุกแนวในอาคาร ความสูงจั่ววัดทั้งความกว้าง", `One ${portal ? "rafter" : "truss"} over the full width, carried by a column on every inner grid line. Panel points are placed on the column lines; the rise is over the full width.`)
                    : tr(`แต่ละช่วงมี${portal ? "เฟรม" : "โครงถัก"}ของตัวเอง ใช้เสากลางร่วมกัน${p.roof === "mono" ? " เป็นหลังคาฟันเลื่อย" : ""}`, `A separate ${portal ? "frame" : "truss"} on each span${p.roof === "mono" ? " (saw-tooth)" : ""}, sharing the inner columns.`)}
              </div>
            </div>
          )}
          <F label={tr("ระยะห่างเฟรม", "Bay spacing")}>{num("bay", "length")}</F>
          <F label={tr("จำนวนช่วงตามยาว", "Number of bays")}>{num("n_bays", null, 1)}</F>
          <F label={tr("ความสูงหัวเสา", "Eave height")}>{num("eave_height", "length")}</F>
          <F label={tr("ความสูงจั่ว", "Roof rise")}>{num("rise", "length")}</F>
          {!portal && <F label={tr("โครงถักลึกที่หัวเสา", "Truss depth at eave")}>{num("eave_depth", "length")}</F>}
          {p.roof !== "fink" && p.roof !== "fan" && <F label={portal ? tr("ช่องแปต่อช่วง", "Purlin spaces per span") : tr("ช่องแบ่งต่อช่วง", "Truss panels per span")}>{num("panels", null, 1)}</F>}
          <Bases value={p.support} onChange={(v) => setP({ ...p, support: v })} />
        </Two>
        <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักและแรงลม", "Loads")}>
        <Two>
          <F label={tr("วัสดุหลังคา", "Roof covering")}>{num("sdl", "areaLoad")}</F><F label={tr("น้ำหนักจรหลังคา", "Roof live load")}>{num("live_load", "areaLoad")}</F>
          <F label={tr("แรงลมสุทธิ", "Net wind pressure")}>{num("wind_pressure", "areaLoad")}</F>
        </Two>
      </Group>
      <Group id="gen.bracing" icon="brace" title={tr("ค้ำยันและโครงถักตามยาว", "Bracing, long trusses")}>
        <Check on={p.roof_bracing} onChange={(v) => setP({ ...p, roof_bracing: v })}>{tr("ค้ำยันหลังคาที่ช่วงหัวท้าย", "Roof bracing in end bays")}</Check>
        <Check on={p.wall_bracing} onChange={(v) => setP({ ...p, wall_bracing: v })}>{tr("ค้ำยันผนังที่ช่วงหัวท้าย", "Wall bracing in end bays")}</Check>
        {canLong && (
          <>
            <Check on={p.long_truss} onChange={(v) => setP({ ...p, long_truss: v })}>{tr(`โครงถักตามแนวเสากลาง (แนว ${innerLines.join(", ")})`, `Truss along the inner column line${innerLines.length > 1 ? "s" : ""} (${innerLines.join(", ")})`)}</Check>
            {p.long_truss && (
              <div className="rounded-md bg-ink-800/60 p-2">
                <F label={tr(`เสาที่เหลืออยู่ในแนว ${innerLines.join(", ")}`, `Columns kept on line ${innerLines.join(", ")}`)}><select className="input" value={p.long_truss_columns} onChange={(e) => setP({ ...p, long_truss_columns: e.target.value })}>
                  <option value="ends">{tr("เฉพาะหัวท้าย โครงถักพาดตลอดความยาว", "End frames only (truss spans the full length)")}</option>
                  <option value="alternate">{tr("เว้นเฟรมเว้นเฟรม โครงถักพาด 2 ช่วง", "Every 2nd frame (truss spans 2 bays)")}</option>
                  <option value="all">{tr("ครบทุกเฟรม โครงถักช่วยให้แข็งขึ้น", "All frames (truss only stiffens the line)")}</option>
                </select></F>
                <Two>
                  <F label={tr("ช่องแบ่งต่อช่วง", "Panels per bay")}>{num("long_truss_panels", null, 1)}</F>
                  <F label={tr("ความลึก", "Depth")} hint={tr("0 = เท่าหลังคา", "0 = as the roof")}>{num("long_truss_depth", "length")}</F>
                  {innerLines.length > 1 && <F wide label={tr("เฉพาะแนว", "Lines")} hint={tr("ว่าง = ทุกแนวใน", "empty = all inner lines")}><input className="input" placeholder={innerLines.join(", ")} value={p.long_truss_lines} onChange={(e) => setP({ ...p, long_truss_lines: e.target.value })} /></F>}
                </Two>
                <div className="text-[11.5px] leading-snug text-ink-400">{tr("โครงถักแบบ Pratt ระหว่างเฟรม คอร์ดบนอยู่ระดับบนของโครงหลังคา (แทนแปตรงนั้น) คอร์ดล่างอยู่ระดับคอร์ดล่างของโครงหลังคา หรือต่ำกว่าถ้าใส่ความลึกมากกว่า โครงหลังคาตรงที่ไม่มีเสาวางบนโครงถักนี้ ขนาดเป็นค่าเริ่มต้น วิเคราะห์แล้วให้โปรแกรมแนะนำขนาดได้",
                  "Pratt truss between the frames: top chord at the roof truss top on that line (it replaces the purlin there), bottom chord at the roof truss bottom chord, or lower when you give a larger depth. The roof trusses where a column is left out rest on it. Sizes are starting values: run the analysis, then Design, or Suggest sizes.")}</div>
              </div>
            )}
          </>
        )}
      </Group>
      <Assumptions><p>{tr(`${portal ? "พอร์ทัลเฟรม: คานหลังคาเหล็ก I ต่อยึดแน่นกับเสา ไม่ได้ใส่ haunch" : "โครงถักหลังคาวางบนเสาเหล็ก มีค้ำยันคอร์ดล่างและค้ำยันตั้งที่ช่วงหัวท้าย"} แปและอะเสเป็นคานช่วงเดียว แผ่นหลังคาพาดทางเดียวลงแป (สมมติ) หลายช่วงใช้เสากลางร่วมกัน ถ้าเอาค้ำยันออก การวิเคราะห์จะรายงานว่าโครงสร้างไม่เสถียร เหล็ก ${STEEL_FOR[p.standard]}`,
        `${portal ? "Portal frames: I-section rafters rigidly connected to the columns (no haunches modelled)" : "Roof trusses on steel columns, bottom-chord ties with vertical bracing in the end bays"}, simply supported purlins and eave struts. Roof sheeting spans one way to the purlins (assumed). Several spans share the internal columns, or carry one continuous roof on middle columns. Untick a bracing option to see the stability check report the mechanism. Steel: ${STEEL_FOR[p.standard]}.`)}</p></Assumptions>
      <Make params={params} label={tr("สร้างโกดัง", "Make the warehouse")} />
    </div>
  );
}

const LATTICE_SHAPES: { key: string; label: Pair; hint: Pair; params: Record<string, unknown> }[] = [
  { key: "barrel", label: ["หลังคาโค้ง", "Barrel vault"], hint: ["โครงตาข่ายทรงกระบอก", "cylindrical lattice shell"], params: { type: "lattice_roof", shape: "barrel", span: 24, rise: 6, length: 30, n_arc: 8, n_long: 6 } },
  { key: "dome", label: ["โดม", "Dome"], hint: ["โครงตาข่ายทรงกลม", "spherical lattice dome"], params: { type: "lattice_roof", shape: "dome", diameter: 24, dome_rise: 7, n_rings: 4, n_sectors: 12 } },
];
const LATTICE_PATTERNS: Record<string, [string, string, Pair][]> = {
  barrel: [["braced", "Braced", ["ช่องสี่เหลี่ยมมีเส้นทแยงเส้นเดียว", "quads with one diagonal (herringbone)"]], ["cross", "Cross", ["ช่องสี่เหลี่ยมมีเส้นทแยงกากบาท", "quads with X diagonals"]], ["ribbed", "Ribbed", ["มีแค่ซี่โค้งกับเส้นตามยาว", "arches and longitudinals only (frame action)"]]],
  dome: [["schwedler", "Schwedler", ["ซี่ วงแหวน และเส้นทแยงเส้นเดียว", "ribs, rings and one diagonal per panel"]], ["lamella", "Lamella", ["วงแหวนเหลื่อมกัน เป็นสามเหลี่ยมทั้งหมด", "rotated rings, fully triangulated"]], ["ribbed", "Ribbed", ["มีแค่ซี่กับวงแหวน", "ribs and rings only (frame action)"]]],
};

function LatticeGen() {
  const { p, setP, num } = useSI({ shape: "barrel", pattern: "braced", span: 24, rise: 6, length: 36, n_arc: 12, n_long: 12, diameter: 30, dome_rise: 7.5, n_rings: 6, n_sectors: 16,
    support_height: 0, sdl: 0.3, live_load: 0.5, standard: defaultStandard() as string, d: 0.1397, t: 0.0063 });
  const barrel = p.shape === "barrel";
  const { d, t, ...rest } = p;
  const params = { type: "lattice_roof", ...rest, n_arc: Math.round(p.n_arc), n_long: Math.round(p.n_long), n_rings: Math.round(p.n_rings), n_sectors: Math.round(p.n_sectors), member: { shape: "pipe", d, t } };
  const patterns = LATTICE_PATTERNS[p.shape].map(([key, label, hint]) => ({ key, label, hint: tp(hint), view: "iso" as const,
    params: barrel ? { type: "lattice_roof", shape: "barrel", pattern: key, span: 24, rise: 6, length: 24, n_arc: 6, n_long: 4 }
      : { type: "lattice_roof", shape: "dome", pattern: key, diameter: 24, dome_rise: 7, n_rings: 3, n_sectors: 10 } }));
  useGenRun(params);
  return (
    <div>
      <PicturePicker options={LATTICE_SHAPES.map((s) => ({ ...s, label: tp(s.label), hint: tp(s.hint), view: "iso" as const }))} value={p.shape} onChange={(v) => setP({ ...p, shape: v, pattern: LATTICE_PATTERNS[v][0][0] })} cols={2} height={44} />
      <div className="mb-1 text-[12px] text-ink-300">{tr("ลายโครง", "Pattern")}</div>
      <PicturePicker options={patterns} value={p.pattern} onChange={(v) => setP({ ...p, pattern: v })} cols={3} height={34} />
      <GenPreview params={params} />
      <Group id="gen.shape" icon="dome" title={tr("รูปทรง", "Shape")}>
        <Two>
          {barrel ? <>
            <F label={tr("ช่วงกว้าง", "Span")}>{num("span", "length")}</F><F label={tr("ความสูงโค้ง", "Rise")}>{num("rise", "length")}</F>
            <F label={tr("ความยาว", "Length")}>{num("length", "length")}</F><F label={tr("แบ่งตามโค้ง", "Segments across")}>{num("n_arc", null, 1)}</F>
            <F label={tr("แบ่งตามยาว", "Bays along")}>{num("n_long", null, 1)}</F>
          </> : <>
            <F label={tr("เส้นผ่านศูนย์กลาง", "Diameter")}>{num("diameter", "length")}</F><F label={tr("ความสูงโดม", "Rise")}>{num("dome_rise", "length")}</F>
            <F label={tr("จำนวนวงแหวน", "Rings")}>{num("n_rings", null, 1)}</F><F label={tr("จำนวนซี่", "Sectors")}>{num("n_sectors", null, 1)}</F>
          </>}
          <F label={tr("ระดับที่รองรับ", "Support level")}>{num("support_height", "length")}</F>
        </Two>
        <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักบนหลังคา", "Roof loads")}>
        <Two><F label={tr("วัสดุหลังคา", "Roof covering")}>{num("sdl", "areaLoad")}</F><F label={tr("น้ำหนักจร", "Live load")}>{num("live_load", "areaLoad")}</F></Two>
      </Group>
      <Group id="gen.sizes" icon="section" title={tr("ขนาดท่อเหล็ก", "Steel tube")} tag={<span className="text-[11px] text-ink-500">{tr("ค่าเริ่มต้น", "starting values")}</span>}>
        <Two><F label={tr("เส้นผ่านศูนย์กลาง", "Diameter")}>{num("d", "dim")}</F><F label={tr("ความหนา", "Wall thickness")}>{num("t", "dim")}</F></Two>
      </Group>
      <Assumptions><p>{tr(`โครงท่อเหล็กชั้นเดียว ข้อต่อยึดแน่น หมุดตามแนวที่รองรับ (สมมติว่าคานวงแหวนหรือผนังแข็งพอ) น้ำหนักหลังคาลงจุดต่อตามพื้นที่บนแปลน (สมมติ) วิเคราะห์แบบเชิงเส้นเท่านั้น ยังไม่ได้ตรวจการโก่งเดาะและ snap-through ซึ่งมักเป็นตัวคุมของหลังคาแบบนี้ เหล็ก ${STEEL_FOR[p.standard]}`,
        `Single-layer steel tube lattice with rigid joints, pinned along the springing line (ring beam or walls assumed rigid). Roof load lumped at the nodes by tributary plan area (assumed). Linear analysis only: buckling and snap-through, which usually govern lattice shells, are NOT checked. Steel: ${STEEL_FOR[p.standard]}.`)}</p></Assumptions>
      <Make params={params} label={barrel ? tr("สร้างหลังคาโค้ง", "Make the barrel vault") : tr("สร้างโดม", "Make the dome")} />
    </div>
  );
}

function SpaceGen() {
  const { p, setP, num } = useSI({ nx: 8, ny: 6, module: 2, depth: 1.5, column_height: 5, supports: "perimeter", sdl: 0.5, live_load: 0.75, standard: defaultStandard() as string });
  const params = { type: "space_truss", ...p, nx: Math.round(p.nx), ny: Math.round(p.ny) };
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <Group id="gen.shape" icon="space" title={tr("รูปทรง", "Shape")}>
        <Two>
          <F label={tr("จำนวนช่องแนว X", "Modules in X")}>{num("nx", null, 1)}</F><F label={tr("จำนวนช่องแนว Y", "Modules in Y")}>{num("ny", null, 1)}</F>
          <F label={tr("ขนาดช่อง", "Module size")}>{num("module", "length")}</F><F label={tr("ความลึกโครงถัก", "Grid depth")}>{num("depth", "length")}</F>
          <F label={tr("ความสูงเสา", "Column height")} hint={tr("0 = ไม่มีเสา", "0 = none")}>{num("column_height", "length")}</F>
          <F label={tr("ตำแหน่งเสา", "Supports")}><select className="input" value={p.supports} onChange={(e) => setP({ ...p, supports: e.target.value })}><option value="perimeter">{tr("รอบนอก เว้นจุดเว้นจุด", "perimeter (every 2nd node)")}</option><option value="corners">{tr("4 มุม", "4 corners")}</option></select></F>
        </Two>
        <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักบนหลังคา", "Roof loads")}>
        <Two><F label={tr("วัสดุหลังคา", "Roof covering")}>{num("sdl", "areaLoad")}</F><F label={tr("น้ำหนักจร", "Live load")}>{num("live_load", "areaLoad")}</F></Two>
      </Group>
      <Assumptions><p>{tr(`ตาข่ายสองชั้นแบบช่องสี่เหลี่ยม ท่อเหล็กต่อด้วยหมุด น้ำหนักหลังคาลงจุดต่อชั้นบนตามพื้นที่บนแปลน (สมมติ) เหล็ก ${STEEL_FOR[p.standard]}`,
        `Square-on-square double-layer grid of pin-jointed tubes. Roof load lumped at the top nodes by tributary plan area (assumed). Steel: ${STEEL_FOR[p.standard]}.`)}</p></Assumptions>
      <Make params={params} label={tr("สร้างโครงถัก 3 มิติ", "Make the space truss")} />
    </div>
  );
}

function BuildingGen() {
  const preset = (std: string) => ({ standard: std, mat: MATS[std][0], ll: std === "TH" ? 250 * KGM2 : std === "ASCE7" ? 50 * 0.04788 : 3.0, rll: std === "TH" ? 200 * KGM2 : std === "ASCE7" ? 20 * 0.04788 : 1.0, sdl: std === "TH" ? 150 * KGM2 : 1.5 });
  // state is kept in SI (m, kN/m², kN/m³...) and shown in the selected unit system
  const { p, setP, num, u } = useSI({
    x: [6, 6, 6], y: [5, 5], h: [4, 3.5, 3.5, 3.5], colB: 0.4, colH: 0.4, mbB: 0.3, mbH: 0.6, sbB: 0.25, sbH: 0.45,
    sec: "y", slab: 0.18, support: "fixed", fB: 2.0, fT: 0.6, wind: 1.0, cs: 0.08, qa: 250, ...preset(defaultStandard()),
    slabModel: "shell", mesh: 1.0, grade: true, walls: "none", wallT: 0.2, bracing: "none",
  });
  const lists = useLists(p, setP);
  const params = {
    x_spans: p.x, y_spans: p.y, story_heights: p.h,
    column: { shape: "rect", b: p.colB, h: p.colH, material: p.mat },
    main_beam: { shape: "rect", b: p.mbB, h: p.mbH, material: p.mat },
    secondary_beam: { shape: "rect", b: p.sbB, h: p.sbH, material: p.mat },
    secondary_beams: p.sec, slab_thickness: p.slab, sdl: p.sdl, live_load: p.ll, roof_live_load: p.rll,
    support: p.support, footing: { B: p.fB, L: p.fB, t: p.fT }, wind_pressure: p.wind, seismic_cs: p.cs, standard: p.standard, allowable_bearing: p.qa,
    slab_model: p.slabModel, mesh_size: p.mesh, mesh_grading: p.grade, walls: p.walls, wall_thickness: p.wallT, bracing: p.bracing,
  };
  const dim = (b: number, h: number) => `${+u.c("dim", b).toFixed(1)}×${+u.c("dim", h).toFixed(1)}`;
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <Group id="gen.shape" icon="building" title={tr("กริดเสาและชั้น", "Grid and storeys")} sum={`${p.x.length}×${p.y.length} ${tr("ช่วง", "bays")}, ${p.h.length} ${tr("ชั้น", "storeys")}`}>
        <Grid lists={lists} />
        <Std value={p.standard} onChange={(v) => setP({ ...p, ...preset(v) })} />
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักและแรง", "Loads")} sum={`${tr("จร", "live")} ${u.w("areaLoad", p.ll, 0)}`}>
        <Occupancy standard={p.standard} onPick={(ll) => setP({ ...p, ll })} />
        <Two>
          <F label={tr("น้ำหนักจรพื้น", "Floor live load")}>{num("ll", "areaLoad")}</F><F label={tr("วัสดุปูผิว ผนังเบา", "Finishes (SDL)")}>{num("sdl", "areaLoad")}</F>
          <F label={tr("น้ำหนักจรดาดฟ้า", "Roof live load")}>{num("rll", "areaLoad")}</F><F label={tr("แรงลมสุทธิ", "Net wind pressure")}>{num("wind", "areaLoad")}</F>
          <F label={tr("แผ่นดินไหว Cs", "Seismic Cs")}>{num("cs", null, 0.01)}</F>
        </Two>
        <Note>{tr("แรงลมและแผ่นดินไหวตรงนี้เป็นค่าอย่างง่าย ถ้าจะใช้ตาม มยผ. 1311 / 1301 ให้ใช้ปุ่ม แรงลม และ แผ่นดินไหว ในขั้นที่ 2", "Wind and seismic here are simplified. For DPT 1311 / 1301, use Wind and Seismic in step 2")}</Note>
      </Group>
      <Group id="gen.sizes" icon="section" title={tr("เสา คาน พื้น", "Columns, beams, slabs")} sum={`${dim(p.colB, p.colH)}, ${dim(p.mbB, p.mbH)}`} open={false}>
        <F label={tr("คอนกรีต", "Concrete")}><select className="input" value={p.mat} onChange={(e) => setP({ ...p, mat: e.target.value })}>{[...new Set([...MATS[p.standard], ...Object.values(MATS).flat()])].map((m) => <option key={m} value={m}>{m}</option>)}</select></F>
        <Two>
          <F label={tr("เสา กว้าง", "Column b")}>{num("colB", "dim")}</F><F label={tr("เสา ลึก", "Column h")}>{num("colH", "dim")}</F>
          <F label={tr("คานหลัก กว้าง", "Main beam b")}>{num("mbB", "dim")}</F><F label={tr("คานหลัก ลึก", "Main beam h")}>{num("mbH", "dim")}</F>
          <F label={tr("คานรอง กว้าง", "Sec. beam b")}>{num("sbB", "dim")}</F><F label={tr("คานรอง ลึก", "Sec. beam h")}>{num("sbH", "dim")}</F>
          <F label={tr("แนวคานรอง", "Secondary beams")}><select className="input" value={p.sec} onChange={(e) => setP({ ...p, sec: e.target.value })}><option value="none">{tr("ไม่มี", "none")}</option><option value="y">{tr("ตามแนว Y กลางช่วง", "along Y (mid-bay)")}</option><option value="x">{tr("ตามแนว X กลางช่วง", "along X (mid-bay)")}</option></select></F>
          <F label={tr("พื้นหนา", "Slab thickness")}>{num("slab", "dim")}</F>
        </Two>
      </Group>
      <Group id="gen.bracing" icon="wall" title={tr("ผนังรับแรงและค้ำยัน", "Shear walls, bracing")} open={false} sum={p.walls === "none" && p.bracing === "none" ? tr("ไม่มี", "none") : undefined}>
        <F label={tr("ผนังรับแรงเฉือน คสล.", "RC shear walls")}><select className="input" value={p.walls} onChange={(e) => setP({ ...p, walls: e.target.value })}>
          <option value="none">{tr("ไม่มี", "none")}</option><option value="x">{tr("เฟรมนอก ขนานแกน X ช่วงกลาง", "outer frames, parallel to X (middle bay)")}</option><option value="xy">{tr("เฟรมนอก ทั้งแกน X และ Y ช่วงกลาง", "outer frames, X and Y (middle bays)")}</option></select></F>
        {p.walls !== "none" && <F label={tr("ผนังหนา", "Wall thickness")}>{num("wallT", "dim")}</F>}
        <F label={tr("ค้ำยันเหล็ก ช่วงริมของเฟรมนอก", "Steel bracing, end bays of outer frames")}><select className="input" value={p.bracing} onChange={(e) => setP({ ...p, bracing: e.target.value })}>
          <option value="none">{tr("ไม่มี", "none")}</option><option value="x">{tr("กากบาท X", "X-bracing")}</option><option value="diagonal">{tr("ทแยงเดี่ยว", "single diagonal")}</option></select></F>
      </Group>
      <Group id="gen.found" icon="footing" title={tr("ฐานราก", "Foundations")} open={false} sum={`${tr("ดินรับ", "soil")} ${u.w("soil", p.qa, 0)}`}>
        <Two>
          <Bases value={p.support} onChange={(v) => setP({ ...p, support: v })} /><F label={tr("ดินรับน้ำหนักได้", "Allowable soil")}>{num("qa", "soil")}</F>
          <F label={tr("ฐานกว้าง = ยาว", "Footing B = L")}>{num("fB", "length")}</F><F label={tr("ฐานหนา", "Footing thickness")}>{num("fT", "length")}</F>
        </Two>
      </Group>
      <Group id="gen.mesh" icon="ortho" title={tr("วิธีคำนวณแผ่นพื้น", "Slab analysis")} open={false} sum={p.slabModel === "shell" ? "Shell FEM" : tr("พื้นที่รับน้ำหนัก", "tributary")}>
        <F label={tr("แผ่นพื้นส่งแรงลงคานอย่างไร", "How the slabs load the beams")}><select className="input" value={p.slabModel} onChange={(e) => setP({ ...p, slabModel: e.target.value })}>
          <option value="shell">{tr("Shell FEM คำนวณจริง", "Shell FEM (plate + membrane), calculated")}</option><option value="tributary">{tr("แบ่งพื้นที่ 45° (สมมติ)", "Tributary areas (45°), assumed")}</option></select></F>
        {(p.slabModel === "shell" || p.walls !== "none") && <Mesh size={num("mesh", "length")} grade={p.grade} onGrade={(v) => setP({ ...p, grade: v })} />}
      </Group>
      <Assumptions>
        {p.standard === "TH" && <p>{tr("ค่าตั้งต้นแบบไทย: ตัวคูณน้ำหนัก (1.4D+1.7L ลม 1.6W) และน้ำหนักจรขั้นต่ำตามกฎกระทรวง พ.ศ. 2566 ชุดรวมแผ่นดินไหวตาม มยผ. 1301/1302 พื้นชั้นบนสุดคิดเป็นดาดฟ้า 200 กก./ม²", "Thai presets: load factors (1.4D+1.7L, wind 1.6W) and minimum live loads of the Ministerial Regulation B.E. 2566, seismic combinations of DPT 1301/1302. The top slab is taken as a roof deck, 200 kg/m².")}</p>}
        <p>{tr("แรงลมและแผ่นดินไหวในแบบฟอร์มนี้เป็นแบบง่าย (แรงดันสุทธิเท่ากันทั้งผนัง และแรงสถิตเทียบเท่าจาก Cs ที่ใส่) ไม่ใช่การคำนวณตาม มยผ. 1311 หรือ 1301 น้ำหนักตัวเองอยู่ในกรณี DL ขนาดหน้าตัดเป็นค่าเริ่มต้น ยังไม่ได้ออกแบบ", "Wind and seismic generators are simplified (uniform net pressure; ELF with user Cs), not a DPT 1311 / DPT 1301 / code calculation. Self-weight is in case DL. Section sizes are starting values, not designed.")}</p>
      </Assumptions>
      <Make params={params} label={tr("สร้างอาคาร", "Make the building")} />
    </div>
  );
}

/* ------------------------------------------------------------------ house */
type Balcony = { floor: number; line: string; from: string; to: string; depth: number };
type Canopy = Balcony & { height: number; thickness: number };
const BAY_NEXT: Record<string, string> = { "#": "o", o: ".", ".": "#" };
const BAY_STYLE: Record<string, string> = { "#": "bg-sky-500/70 text-black", o: "bg-amber-500/80 text-black", ".": "bg-ink-800 text-ink-500" };
const ROOF_LABEL: Record<string, Pair> = { hip: ["ปั้นหยา", "Hip"], gable: ["จั่ว", "Gable"], shed: ["เพิงหมาแหงน", "Shed"], flat: ["ดาดฟ้า คสล.", "Flat RC slab"] };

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
  const cell = Math.max(16, Math.min(38, Math.floor(210 / Math.max(nx, ny))));
  return (
    <div className="inline-block">
      {Array.from({ length: ny }, (_, r) => ny - 1 - r).map((j) => (
        <div key={j} className="flex items-center">
          <div className="w-8 pr-1.5 text-right text-[11px] text-ink-500">{yNames[j]}-{yNames[j + 1]}</div>
          {Array.from({ length: nx }, (_, i) => (
            <button key={i} type="button" onClick={() => flip(i, j)} title={tr(`ช่อง ${yNames[j]}${i + 1} คลิกเพื่อเปลี่ยน`, `Bay ${yNames[j]}${i + 1}: click to change`)}
              className={`m-[1px] rounded-[3px] text-[11px] font-semibold ${BAY_STYLE[m[j][i]]}`} style={{ width: cell, height: cell }}>
              {m[j][i] === "o" ? "o" : ""}
            </button>
          ))}
        </div>
      ))}
      <div className="flex pl-8">{Array.from({ length: nx }, (_, i) => <div key={i} className="text-center text-[11px] text-ink-500" style={{ width: cell + 2 }}>{i + 1}-{i + 2}</div>)}</div>
    </div>
  );
}

/** Place of a balcony or canopy: floor, grid line, from, to and how far it sticks out. */
function Edge({ v, onChange, onRemove, x, y }: { v: Balcony; onChange: (b: Partial<Balcony>) => void; onRemove: () => void; x: string[]; y: string[] }) {
  const u = useU(), along = y.includes(v.line) ? x : y;
  return (
    <div className="grid grid-cols-[2.5rem_2.9rem_2.9rem_2.9rem_1fr_1.1rem] items-end gap-1">
      <F label={tr("ชั้น", "Floor")}><input className="input num !px-1" type="number" value={v.floor} onChange={(e) => onChange({ floor: Math.round(+e.target.value) })} /></F>
      <F label={tr("แนว", "Line")}><select className="input !px-1" value={v.line} onChange={(e) => { const isY = y.includes(e.target.value); onChange({ line: e.target.value, from: isY ? "1" : "A", to: isY ? x[x.length - 1] : y[y.length - 1] }); }}>{[...y, ...x].map((n) => <option key={n}>{n}</option>)}</select></F>
      <F label={tr("จาก", "From")}><select className="input !px-1" value={v.from} onChange={(e) => onChange({ from: e.target.value })}>{along.map((n) => <option key={n}>{n}</option>)}</select></F>
      <F label={tr("ถึง", "To")}><select className="input !px-1" value={v.to} onChange={(e) => onChange({ to: e.target.value })}>{along.map((n) => <option key={n}>{n}</option>)}</select></F>
      <F label={`${tr("ยื่น", "Depth")} (${u.u("length")})`}><input className="input num !px-1" type="number" step="any" value={+u.c("length", v.depth).toFixed(3)} onChange={(e) => onChange({ depth: u.si("length", +e.target.value) })} /></F>
      <button type="button" className="mb-3.5 text-ink-400 hover:text-red-400" title={tr("เอาออก", "Remove")} aria-label={tr("เอาออก", "Remove")} onClick={onRemove}><Icon name="close" size={14} /></button>
    </div>
  );
}
const Add = ({ onClick, children }: { onClick: () => void; children: ReactNode }) => <button type="button" className="mb-2 flex items-center gap-1 text-[12.5px] font-medium text-accent hover:underline" onClick={onClick}><Icon name="plus" size={14} />{children}</button>;

function HouseGen() {
  const { p, setP, num, u } = useSI({
    x: [4, 4, 3.5], y: [4, 3, 4], h: [3, 3], footing_depth: 1.5, ground_slab: "suspended",
    roof_type: "hip", lower_roof_type: "shed", roof_pitch: 30, overhang: 1.0, rafter_spacing: 1.0, purlin_spacing: 1.0, ridge: "auto",
    colB: 0.2, colH: 0.2, bB: 0.2, bH: 0.4, gbB: 0.2, gbH: 0.55, stB: 0.2, stH: 0.55, mat: "TH-fc240", slab: 0.1,
    rH: 0.1, rB: 0.05, rT: 0.0023, hH: 0.15, hB: 0.05, hT: 0.0032, gH: 0.1, gB: 0.1, gT: 0.0032, pH: 0.1, pB: 0.1, pT: 0.0032, uH: 0.05, uB: 0.05, uT: 0.0023,
    sdl: 100 * KGM2, ll: 200 * KGM2, bll: 200 * KGM2, rsdl: 70 * KGM2, rll: 50 * KGM2, frll: 200 * KGM2, wall: 180 * KGM2, walls_on: "perimeter",
    support: "fixed", fB: 1.2, fT: 0.45, qa: 100, wind: 0.5, cs: 0, standard: defaultStandard() as string, slabModel: "shell", mesh: 0.5, grade: true, floating: "",
    stairs: "auto", stairT: 0.2, sll: 300 * KGM2, maxSpan: 4.5, sbB: 0.2, sbH: 0.3, secLines: "", wallLines: "", csdl: 50 * KGM2, cll: 100 * KGM2,
  });
  const lists = useLists(p, setP);
  const nx = p.x.length, ny = p.y.length, ns = p.h.length;
  const [rawMaps, setMaps] = useState<string[][]>([["###", "o##", "###"], ["##.", "o#.", "##."]]);
  const maps = Array.from({ length: ns }, (_, k) => fitMap(rawMaps[k] ?? rawMaps[rawMaps.length - 1], nx, ny, "#"));
  const [storey, setStorey] = useState(0);
  const st = Math.min(storey, ns - 1);
  const [balconies, setBalconies] = useState<Balcony[]>([{ floor: 2, line: "A", from: "1", to: "3", depth: -1.2 }]);
  const [canopies, setCanopies] = useState<Canopy[]>([]);
  const specs = (t: string) => t.split(/[,;\n]+/).map((x) => x.trim()).filter(Boolean);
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
  const xNames = Array.from({ length: nx + 1 }, (_, i) => String(i + 1));
  const yNames = Array.from({ length: ny + 1 }, (_, j) => String.fromCharCode(65 + j));
  const roofSel = (k: "roof_type" | "lower_roof_type") => (
    <select className="input" value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })}>
      {Object.entries(ROOF_LABEL).map(([v, l]) => <option key={v} value={v}>{tp(l)}</option>)}
    </select>
  );
  const steelRow = (label: string, h: keyof typeof p, b: keyof typeof p, t: keyof typeof p) => (
    <div className="mb-1.5">
      <div className="mb-0.5 text-[12px] text-ink-300">{label} <span className="text-[11px] text-ink-500">h × b × t</span></div>
      <div className="grid grid-cols-3 gap-x-1 [&_input]:!pr-8">{num(h, "dim")}{num(b, "dim")}{num(t, "dim")}</div>
    </div>
  );
  useGenRun(params);
  return (
    <div>
      <GenPreview params={params} />
      <Group id="gen.shape" icon="house" title={tr("กริดเสาและชั้น", "Grid and storeys")} sum={`${nx}×${ny} ${tr("ช่วง", "bays")}, ${ns} ${tr("ชั้น", "storeys")}`}>
        <Grid lists={lists} h={tr("จากคานคอดิน ล่างขึ้นบน", "from ground beam, up")} />
        <Two>
          <F label={tr("ความยาวตอม่อ", "Footing to ground beam")} hint={tr("0 = ไม่มี", "0 = none")}>{num("footing_depth", "length")}</F>
          <F label={tr("พื้นชั้นล่าง", "Ground floor slab")}><select className="input" value={p.ground_slab} onChange={(e) => setP({ ...p, ground_slab: e.target.value })}>
            <option value="suspended">{tr("วางบนคานคอดิน", "on ground beams")}</option><option value="on_grade">{tr("วางบนดิน (ไม่อยู่ในโมเดล)", "on grade (not modelled)")}</option></select></F>
        </Two>
        <Std value={p.standard} onChange={(v) => setP({ ...p, standard: v })} />
      </Group>
      <Group id="gen.plan" icon="top" title={tr("ผังห้องแต่ละชั้น", "Plan of each storey")}>
        {ns > 1 && <div className="mb-2"><Segments small label={tr("ชั้น", "Storey")} value={String(st)} onChange={(v) => setStorey(+v)} options={Array.from({ length: ns }, (_, k) => [String(k), tr(`ชั้น ${k + 1}`, `Storey ${k + 1}`)] as const)} /></div>}
        <div className="flex justify-center"><PlanEditor maps={maps} setMaps={setMaps} nx={nx} ny={ny} storey={st} /></div>
        <div className="my-2 text-[11.5px] leading-snug text-ink-400">
          {tr(<>คลิกช่องเพื่อสลับ <b className="text-sky-400">ห้อง</b> / <b className="text-amber-400">ห้องที่เจาะช่องพื้น</b> (บันได โถงสูง) / ไม่มีห้อง ช่องที่ไม่มีห้องด้านบนจะได้หลังคา</>,
            <>Click a bay to switch between <b className="text-sky-400">room</b>, <b className="text-amber-400">room with a floor opening</b> (stair, double height) and none. A bay with no room above gets a roof.</>)}
        </div>
        <F label={tr("เสาที่เริ่มบนคาน", "Columns that start on beams")} hint={tr("เช่น B2@2", "e.g. B2@2")}><input className="input" placeholder={tr("แนว@ชั้น", "grid@floor")} value={p.floating} onChange={(e) => setP({ ...p, floating: e.target.value })} /></F>
      </Group>
      <Group id="gen.roof" icon="warehouse" title={tr("หลังคา", "Roof")} sum={`${tp(ROOF_LABEL[p.roof_type])} ${p.roof_pitch}°`}>
        <Two>
          <F label={tr("หลังคาหลัก", "Main roof")}>{roofSel("roof_type")}</F><F label={tr("หลังคาชั้นล่าง", "Lower roofs")}>{roofSel("lower_roof_type")}</F>
          <F label={tr("ความลาด", "Pitch")}>{num("roof_pitch", null, 1, "°")}</F><F label={tr("ชายคายื่น", "Eave overhang")}>{num("overhang", "length")}</F>
          <F label={tr("ระยะจันทันไม่เกิน", "Rafter spacing ≤")}>{num("rafter_spacing", "length")}</F><F label={tr("ระยะแป", "Purlin spacing")} hint={tr("บนแปลน", "in plan")}>{num("purlin_spacing", "length")}</F>
          <F label={tr("แนวสันหลังคา", "Ridge")}><select className="input" value={p.ridge} onChange={(e) => setP({ ...p, ridge: e.target.value })}><option value="auto">{tr("ตามด้านยาว", "along longer side")}</option><option value="x">{tr("ตามแกน X", "along X")}</option><option value="y">{tr("ตามแกน Y", "along Y")}</option></select></F>
        </Two>
      </Group>
      <Group id="gen.balcony" icon="stair" title={tr("ระเบียง กันสาด บันได", "Balconies, canopies, stairs")} open={false} sum={tr(`ระเบียง ${balconies.length} กันสาด ${canopies.length}`, `${balconies.length} + ${canopies.length}`)}>
        <div className="mb-1 text-[12px] font-semibold text-ink-200">{tr("ระเบียงยื่น", "Balconies (cantilever)")}</div>
        {balconies.map((b, k) => <Edge key={k} v={b} x={xNames} y={yNames} onChange={(v) => setBalconies(balconies.map((q, i) => (i === k ? { ...q, ...v } : q)))} onRemove={() => setBalconies(balconies.filter((_, i) => i !== k))} />)}
        <Add onClick={() => setBalconies([...balconies, { floor: 2, line: yNames[ny], from: "1", to: "2", depth: 1.2 }])}>{tr("เพิ่มระเบียง", "Add a balcony")}</Add>
        <Note>{tr(`ระยะยื่นเป็นบวก = ไปทาง X หรือ Y ที่มากขึ้น เป็นลบ = ไปทางน้อยลง ชั้น 1 คือชั้นล่าง ชั้น ${ns + 1} คือดาดฟ้า`, `Depth + points towards higher X / Y, − towards lower. Floor 1 = ground floor, floor ${ns + 1} = roof deck.`)}</Note>
        <div className="mb-1 text-[12px] font-semibold text-ink-200">{tr("กันสาด คสล. บนคานทับหลัง", "Canopies (RC slab on a lintel beam)")}</div>
        {canopies.map((c, k) => {
          const set = (v: Partial<Canopy>) => setCanopies(canopies.map((q, i) => (i === k ? { ...q, ...v } : q)));
          return (
            <div key={k}>
              <Edge v={c} x={xNames} y={yNames} onChange={set} onRemove={() => setCanopies(canopies.filter((_, i) => i !== k))} />
              <Two>
                <F label={tr("สูงจากพื้น", "Height above floor")}><WithUnit unit={u.u("length")}><input className="input num" type="number" step="any" value={+u.c("length", c.height).toFixed(3)} onChange={(e) => set({ height: u.si("length", +e.target.value) })} /></WithUnit></F>
                <F label={tr("แผ่นหนา", "Slab thickness")}><WithUnit unit={u.u("dim")}><input className="input num" type="number" step="any" value={+u.c("dim", c.thickness).toFixed(4)} onChange={(e) => set({ thickness: u.si("dim", +e.target.value) })} /></WithUnit></F>
              </Two>
            </div>
          );
        })}
        <Add onClick={() => setCanopies([...canopies, { floor: 1, line: "A", from: "1", to: String(nx + 1), depth: -1.0, height: 2.2, thickness: 0.1 }])}>{tr("เพิ่มกันสาด", "Add a canopy")}</Add>
        <Two>
          <F label={tr("บันได", "Stairs")} hint={tr("ในช่องพื้น", "in floor openings")}><select className="input" value={p.stairs} onChange={(e) => setP({ ...p, stairs: e.target.value })}><option value="auto">{tr("หักกลับทุกช่อง", "dog-leg in each opening")}</option><option value="none">{tr("ไม่มี", "none")}</option></select></F>
          <F label={tr("ท้องบันไดหนา", "Stair waist")}>{num("stairT", "dim")}</F>
        </Two>
        <Note>{tr("บันไดอยู่ในช่องใต้ช่องเจาะพื้น (ช่องที่เป็น o) มีสองช่วงกับชานพักบนคานระหว่างเสาด้านไกล", "A stair goes in the bay below each floor opening (marked o): two flights and a half landing on a beam between the far columns.")}</Note>
      </Group>
      <Group id="gen.extra" icon="beam" title={tr("คานรองและผนังนอกแนวเสา", "Extra beams, inner walls")} open={false}>
        <F label={tr("พื้นกว้างได้ไม่เกิน ก่อนแบ่งด้วยคานรอง", "Longest slab span before a beam is added")} hint={tr("0 = ไม่แบ่งเอง", "0 = no auto beams")}>{num("maxSpan", "length")}</F>
        <F label={tr("คานรอง (ม.)", "Secondary beams (m)")} hint="x=6.0 A-B@2"><input className="input" placeholder="x=… A-B@2" value={p.secLines} onChange={(e) => setP({ ...p, secLines: e.target.value })} /></F>
        <F label={tr("ผนังนอกแนวเสา (ม.)", "Walls off the grid (m)")} hint={tr("มีคานรับใต้ผนัง", "beam under each")}><input className="input" placeholder="x=2.0 A-C@2, y=5.5 1-2@2" value={p.wallLines} onChange={(e) => setP({ ...p, wallLines: e.target.value })} /></F>
        <Note>{tr("วิธีเขียน: x=2.0 A-C@2 คือ ที่ x 2.0 ม. จากแนว A ถึง C บนชั้น 2 ระยะแบ่งพื้นเป็นค่าเริ่มต้น ไม่ใช่ข้อกำหนดของมาตรฐาน", "Lines: x=2.0 A-C@2 = at x 2.0 m from grid A to C on floor 2. The longest span is a starting value, not a code limit.")}</Note>
      </Group>
      <Group id="gen.loads" icon="loads" title={tr("น้ำหนักและแรง", "Loads")} open={false} sum={`${tr("จร", "live")} ${u.w("areaLoad", p.ll, 0)}`}>
        <Occupancy standard={p.standard} onPick={(ll) => setP({ ...p, ll })} />
        <Two>
          <F label={tr("น้ำหนักจรพื้น", "Floor live")}>{num("ll", "areaLoad")}</F><F label={tr("วัสดุปูพื้น", "Floor finishes")}>{num("sdl", "areaLoad")}</F>
          <F label={tr("น้ำหนักจรระเบียง", "Balcony live")}>{num("bll", "areaLoad")}</F><F label={tr("น้ำหนักจรบันได", "Stair live")}>{num("sll", "areaLoad")}</F>
          <F label={tr("กระเบื้องและแป", "Roof covering")} hint={tr("ตามลาด", "sloped")}>{num("rsdl", "areaLoad")}</F><F label={tr("น้ำหนักจรหลังคา", "Roof live")} hint={tr("แปลน", "plan")}>{num("rll", "areaLoad")}</F>
          <F label={tr("น้ำหนักจรดาดฟ้า", "RC roof live")}>{num("frll", "areaLoad")}</F><F label={tr("ผนัง ต่อ ม² ผนัง", "Wall, per m² of wall")}>{num("wall", "areaLoad")}</F>
          <F label={tr("ใส่ผนังที่", "Walls on")}><select className="input" value={p.walls_on} onChange={(e) => setP({ ...p, walls_on: e.target.value })}><option value="perimeter">{tr("ผนังรอบนอก", "outside walls")}</option><option value="all">{tr("ขอบทุกช่อง", "all bay edges")}</option><option value="none">{tr("ไม่มี", "none")}</option></select></F>
          <F label={tr("แรงลมสุทธิ", "Net wind pressure")}>{num("wind", "areaLoad")}</F>
          <F label={tr("ผิวกันสาด", "Canopy finishes")}>{num("csdl", "areaLoad")}</F><F label={tr("น้ำหนักจรกันสาด", "Canopy live")}>{num("cll", "areaLoad")}</F>
          <F label={tr("แผ่นดินไหว Cs", "Seismic Cs")}>{num("cs", null, 0.01)}</F>
        </Two>
      </Group>
      <Group id="gen.sizes" icon="rc" title={tr("ขนาดเสา คาน พื้น คสล.", "RC member sizes")} open={false}>
        <F label={tr("คอนกรีต", "Concrete")}><select className="input" value={p.mat} onChange={(e) => setP({ ...p, mat: e.target.value })}>{[...new Set(Object.values(MATS).flat())].map((m) => <option key={m} value={m}>{m}</option>)}</select></F>
        <Two>
          <F label={tr("เสา กว้าง", "Column b")}>{num("colB", "dim")}</F><F label={tr("เสา ลึก", "Column h")}>{num("colH", "dim")}</F>
          <F label={tr("คาน กว้าง", "Beam b")}>{num("bB", "dim")}</F><F label={tr("คาน ลึก", "Beam h")}>{num("bH", "dim")}</F>
          <F label={tr("คานคอดิน กว้าง", "Ground beam b")}>{num("gbB", "dim")}</F><F label={tr("คานคอดิน ลึก", "Ground beam h")}>{num("gbH", "dim")}</F>
          <F label={tr("คานชานพัก กว้าง", "Landing beam b")}>{num("stB", "dim")}</F><F label={tr("คานชานพัก ลึก", "Landing beam h")}>{num("stH", "dim")}</F>
          <F label={tr("คานรอง กว้าง", "Sec. beam b")}>{num("sbB", "dim")}</F><F label={tr("คานรอง ลึก", "Sec. beam h")}>{num("sbH", "dim")}</F>
          <F label={tr("พื้นหนา", "Slab thickness")}>{num("slab", "dim")}</F>
          <F label={tr("วิธีคำนวณพื้น", "Slab analysis")}><select className="input" value={p.slabModel} onChange={(e) => setP({ ...p, slabModel: e.target.value })}><option value="shell">Shell FEM</option><option value="tributary">{tr("แบ่งพื้นที่ 45°", "Tributary (45°)")}</option></select></F>
        </Two>
        {p.slabModel === "shell" && <Mesh size={num("mesh", "length")} grade={p.grade} onGrade={(v) => setP({ ...p, grade: v })} />}
      </Group>
      <Group id="gen.steel" icon="section" title={tr("ขนาดเหล็กหลังคา", "Roof steel sizes")} open={false} sum={STEEL_FOR[p.standard]}>
        {steelRow(tr("จันทัน", "Rafter"), "rH", "rB", "rT")}
        {steelRow(tr("ตะเข้สัน ตะเข้ราง", "Hip, valley"), "hH", "hB", "hT")}
        {steelRow(tr("อกไก่", "Ridge beam"), "gH", "gB", "gT")}
        {steelRow(tr("ดั้ง", "King post"), "pH", "pB", "pT")}
        {steelRow(tr("แป", "Purlin"), "uH", "uB", "uT")}
      </Group>
      <Group id="gen.found" icon="footing" title={tr("ฐานราก", "Foundations")} open={false} sum={`${tr("ดินรับ", "soil")} ${u.w("soil", p.qa, 0)}`}>
        <Two>
          <Bases value={p.support} onChange={(v) => setP({ ...p, support: v })} /><F label={tr("ดินรับน้ำหนักได้", "Allowable soil")}>{num("qa", "soil")}</F>
          <F label={tr("ฐานกว้าง = ยาว", "Footing B = L")}>{num("fB", "length")}</F><F label={tr("ฐานหนา", "Footing thickness")}>{num("fT", "length")}</F>
        </Two>
      </Group>
      <Assumptions>
        <p>{tr("ทุกค่าเป็นค่าเริ่มต้น ยังไม่ใช่การออกแบบ ใช้ค่าทั่วไปของบ้านไทย (ผนังก่อครึ่งแผ่น 180 กก./ม² กระเบื้องรวมแป 70 กก./ม² น้ำหนักจรขั้นต่ำตามกฎกระทรวง พ.ศ. 2566: หลังคา 50 กก./ม² พื้นและระเบียง 200 กก./ม² ดาดฟ้า 200 กก./ม²) ตรวจกับงานจริงอีกครั้ง",
          "Starting values, not a design: defaults are typical Thai house values (walls: half-brick 180 kg/m², roof tiles + purlins 70 kg/m², minimum live loads of the Ministerial Regulation B.E. 2566: roof 50 kg/m², floors and balconies 200 kg/m², roof deck 200 kg/m²). Check them for your project.")}</p>
        <p>{tr("หลังคา: หนึ่งผืนต่อส่วนของผังที่ติดกัน (ผังรูป L T U มีตะเข้ราง) ความลาดเท่ากันทุกด้าน จันทันเหล็กพาดจากคานถึงสัน อกไก่วางบนดั้งที่ตั้งบนคาน มีแปและเชิงชาย กระเบื้องไม่ได้อยู่ในโมเดล น้ำหนักลงแปตามแถบรับน้ำหนัก (สมมติ) หลังคาจั่วมีหน้าจั่วที่ด้านสั้น ตรงที่หลังคาชนผนังส่วนที่สูงกว่ามีคานเหล็กเลียบผนัง",
          "Roof: one roof over each connected part of the plan (L, T, U shapes get valleys), equal pitch on every slope. Steel rafters from the beams (wall plates) to the ridge, hips and valleys; ridge beam on king posts standing on the beams; purlins and a fascia at the overhang tip. Tiles are not modelled: their load goes to the purlins by tributary band (assumed). A gable roof has gable ends at the short end edges. Where a roof meets a higher part of the house, a steel beam runs along that wall.")}</p>
        <p>{tr("บันได: ท้องบันไดเป็นแผ่น shell ขั้นบันไดเป็นน้ำหนัก (ลูกตั้งไม่เกิน 18 ซม.) ถ้าเลือกแบ่งพื้นที่ บันไดพาดทางเดียวลงคาน (สมมติ) กันสาดยื่นจากคานทับหลังที่เสา ขนาดบันไดยังไม่ได้ตรวจกับกฎหมายอาคาร",
          "Stairs: waist slab as shells, steps as load (riser/2 of concrete, risers ≤ 18 cm); in tributary mode each flight + landing spans one way to its beams (assumed). Canopies cantilever from a lintel beam on the columns. Stair geometry is not checked against building regulations.")}</p>
        <p>{tr("แรงลมและแผ่นดินไหวในแบบฟอร์มนี้เป็นแบบง่าย ไม่ใช่การคำนวณตาม มยผ. 1311 / 1301", "Wind and seismic are the simplified generators (uniform net pressure on the walls; ELF with your Cs), not DPT 1311 / 1301 calculations.")}</p>
      </Assumptions>
      <Make params={params} label={tr("สร้างบ้าน", "Make the house")} />
    </div>
  );
}
