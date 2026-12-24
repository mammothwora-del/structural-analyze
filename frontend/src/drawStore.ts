/**
 * State of the drawing tools (toolbar components/DrawBar.tsx, 3D layer three/DrawLayer.tsx). It has its own store because it
 * changes with every movement of the mouse; the model itself is only changed through the main store (undo, autosave).
 */
import { create } from "zustand";
import { addMembers, addSketch, baseLevel, dropSketch, fits, MIN_LENGTH, dist, planeLines, startMaterial, startSection, TOL } from "./lib/draw";
import type { AddReport, DrawTool, MemberKind, PanelKind, Plane, Snap } from "./lib/draw";
import { addMasonry, addSlabs, addWalls, KG, MASONRY, rectOn, startPanel, wallOn } from "./lib/panels";
import type { Rect } from "./lib/panels";
import type { Model, Vec3 } from "./lib/types";
import { U } from "./lib/units";
import { tp, tr, type Pair } from "./lib/lang";
import { useStore } from "./store";
import { elementColorKey } from "./three/Members";

export type ViewName = "iso" | "top" | "front" | "right";

export const KIND: Record<MemberKind, Pair> = { column: ["เสา", "column"], beam: ["คาน", "beam"], brace: ["ค้ำยัน", "brace"], truss: ["โครงถัก", "truss member"] };
export const ROLES: Partial<Record<MemberKind, [string, Pair][]>> = {
  beam: [["main", ["คานหลัก", "main beam"]], ["secondary", ["คานรอง / ตง", "secondary beam"]], ["rafter", ["จันทัน / อะเส", "rafter"]], ["purlin", ["แป", "purlin"]]],
  truss: [["chord", ["คอร์ด (บน-ล่าง)", "chord"]], ["web", ["ตัวแทรก (web)", "web"]]],
};

export interface Message { text: string; tone: "ok" | "info" | "warn" }

interface DrawState {
  /** null = select mode: nothing is drawn */
  tool: DrawTool | null;
  plane: Plane;
  /** kind of member that sketch lines are turned into */
  target: MemberKind;
  role: Record<MemberKind, string>;
  /** section chosen by hand, per kind and role ("beam/main"); else the one that the model uses most */
  sections: Record<string, string>;
  /** join the line to the members that it crosses */
  connect: Record<MemberKind, boolean>;
  /** hinges at both ends of a drawn beam */
  pinned: Record<string, boolean>;
  base: "fixed" | "pinned" | "none";
  /** thickness (m) and concrete of the slabs and walls, chosen by hand; else those of most panels of the model */
  panel: Partial<Record<PanelKind, { t?: number; material?: string }>>;
  /** masonry drawn with the wall tool (key of MASONRY); null = concrete wall */
  masonry: string | null;
  /** weights of masonry changed by hand, kg per m² of wall */
  masonryKg: Record<string, number>;
  /** area loads put on the slabs that are drawn, kN/m² */
  slabLoads: { sdl: number; live: number };
  /** other end of a column placed in a floor plan; null = the next level */
  other: number | null;
  step: number;
  ortho: Partial<Record<DrawTool, boolean>>;
  start: Vec3 | null;
  hover: Snap | null;
  /** length being typed, in the display unit */
  typed: string;
  /** the plane is seen from the side, so the cursor has no position on it */
  edgeOn: boolean;
  picked: string[];
  msg: Message | null;
  /** view asked for by the toolbar */
  view: { name: ViewName; nonce: number };
  /** plane that the camera was turned to last */
  aligned: string;
  set: (p: Partial<DrawState>) => void;
}

export const useDraw = create<DrawState>((set) => ({
  tool: null, plane: { kind: "level", at: 0 }, target: "beam",
  role: { column: "column", beam: "main", brace: "brace", truss: "chord" }, sections: {},
  connect: { column: true, beam: true, brace: false, truss: true }, pinned: { purlin: true }, base: "fixed", other: null, step: 0.25,
  panel: {}, masonry: null, masonryKg: {}, slabLoads: { sdl: 0, live: 0 },
  ortho: { sketch: true, column: true, beam: true, brace: false, truss: false },
  start: null, hover: null, typed: "", edgeOn: false, picked: [], msg: null, view: { name: "iso", nonce: 0 }, aligned: "",
  set: (p) => set(p),
}));

export const planeKey = (p: Plane) => (p.kind === "free" ? "free" : `${p.kind}:${p.at}`);
export const roleOf = (d: Pick<DrawState, "role">, kind: MemberKind) => d.role[kind];
export const sectionFor = (m: Model, d: Pick<DrawState, "role" | "sections">, kind: MemberKind) => {
  const own = d.sections[`${kind}/${d.role[kind]}`];
  return own && m.sections[own] ? { id: own, section: m.sections[own] } : startSection(m, kind, d.role[kind]);
};
/** Kind whose size and options the toolbar shows: the tool itself, or the kind that sketch lines are turned into. */
export const kindOf = (d: Pick<DrawState, "tool" | "target">): MemberKind => (d.tool && d.tool !== "sketch" && !isPanel(d.tool) ? d.tool : d.target);
export function isPanel(t: DrawTool | null): t is PanelKind { return t === "slab" || t === "wall"; }

/** Drawn as a rectangle between two corners: slabs, and walls in an elevation. A wall in a floor plan is a line. */
export const byCorners = (tool: DrawTool | null, plane: Plane) => (tool === "slab" && plane.kind === "level") || (tool === "wall" && (plane.kind === "x" || plane.kind === "y"));
/** The planes that a tool can draw on. */
export const canDrawOn = (tool: DrawTool | null, plane: Plane) => (tool === "slab" ? plane.kind === "level" : tool === "wall" ? plane.kind !== "free" : true);

export const panelFor = (m: Model, d: Pick<DrawState, "panel">, kind: PanelKind) => {
  const st = startPanel(m, kind, startMaterial(m, "concrete")), own = d.panel[kind] ?? {};
  const material = own.material && m.materials[own.material] ? own.material : st.material;
  return { t: own.t ?? st.t, material, isNew: st.isNew && own.t === undefined };
};
/** Masonry chosen in the toolbar with its weight in kg/m² (null: not given yet). */
export const masonryFor = (d: Pick<DrawState, "masonry" | "masonryKg">) => {
  const x = MASONRY.find((q) => q.key === d.masonry);
  return x ? { ...x, kg: d.masonryKg[x.key] ?? x.kg } : null;
};
/** Load case for the finishes and masonry, and for the live load. */
export const caseOf = (m: Model, type: "sdl" | "live") => (m.load_cases.find((c) => c.type === type) ?? (type === "sdl" ? m.load_cases.find((c) => c.type === "dead") : undefined))?.id;

/** Other end of a wall drawn in the floor plan at height z: concrete walls hang under the plan as the columns do, masonry stands on it. */
export function wallTo(m: Model, z: number, d: Pick<DrawState, "other" | "masonry">): number | null {
  if (d.other !== null && Math.abs(d.other - z) > MIN_LENGTH) return d.other;
  return (d.masonry ? planeLines(m).z.map((l) => l.pos).find((v) => v > z + TOL) : undefined) ?? columnTo(m, z, null);
}

/** First plane to draw on: the lowest floor above the bases. */
export function firstPlane(m: Model): Plane {
  const z = planeLines(m).z.map((l) => l.pos), lo = baseLevel(m);
  return { kind: "level", at: z.find((v) => v > lo + TOL) ?? z[0] ?? lo };
}

/** Other end of a column that is placed in the floor plan at height z. */
export function columnTo(m: Model, z: number, other: number | null): number | null {
  if (other !== null && Math.abs(other - z) > MIN_LENGTH) return other;
  const lv = planeLines(m).z.map((l) => l.pos);
  return [...lv].reverse().find((v) => v < z - TOL) ?? lv.find((v) => v > z + TOL) ?? null;
}

/** Look straight at the working plane. */
export function lookAt(p: Plane) {
  const name: ViewName = p.kind === "level" ? "top" : p.kind === "y" ? "front" : p.kind === "x" ? "right" : "iso";
  useDraw.setState({ view: { name, nonce: useDraw.getState().view.nonce + 1 }, aligned: planeKey(p) });
}

export function setPlane(p: Plane) {
  const st = useDraw.getState();
  if (planeKey(p) === planeKey(st.plane) && planeKey(p) === st.aligned) return;
  useDraw.setState({ plane: p, start: null, hover: null, typed: "", edgeOn: false, other: null });
  lookAt(p);
}

/** Choose a tool; the parts of the 3D view that would hide the working plane or the new members are switched off. */
export function setTool(tool: DrawTool | null) {
  const d = useDraw.getState(), model = useStore.getState().model;
  if (!model) return;
  const plane = canDrawOn(tool, d.plane) ? d.plane : firstPlane(model);
  useDraw.setState({ tool, plane, start: null, hover: null, typed: "", msg: null, picked: [], other: tool === d.tool ? d.other : null });
  if (!tool) return;
  useStore.setState({ mode: "model", view: "3d", boxSelect: false, exploded: 0, isolated: null, maxLevel: null, trace: null, selection: null, multi: [] });
  if (d.aligned !== planeKey(plane)) lookAt(plane);
}

/** A new model: its own levels, and nothing left over from the old one. */
export function resetDrawing(m: Model | null) {
  if (!m) return;
  const base = (m.generator?.support === "pinned" || m.supports[0]?.type === "pinned") ? "pinned" : "fixed";
  useDraw.setState({ plane: firstPlane(m), aligned: "", start: null, hover: null, typed: "", picked: [], sections: {}, panel: {}, other: null, msg: null, edgeOn: false, base });
  if (useDraw.getState().tool) lookAt(useDraw.getState().plane);
}

/** What was done, in words. `skipped` = lines left out because of their slope. */
function report(kind: MemberKind, role: string, r: AddReport, skipped: number): Message {
  if (!r.added.length) return { text: tr("มีชิ้นส่วนอยู่แล้วทุกช่วง จึงลบเฉพาะเส้นร่างที่ซ้ำ", "There are members on every line already: only the sketch lines were removed"), tone: "info" };
  const name = tp((kind === "beam" ? ({ secondary: ["คานรอง", "secondary beam"], rafter: ["จันทัน", "rafter"], purlin: ["แป", "purlin"] } as Record<string, Pair>)[role] : null) ?? KIND[kind]);
  const parts = [r.added.length === 1 ? tr(`เพิ่ม${name} ${r.added[0]}`, `Added ${name} ${r.added[0]}`) : tr(`เพิ่ม${name} ${r.added.length} ท่อน`, `Added ${r.added.length} × ${name}`)];
  if (r.divided.length) parts.push(tr(`แบ่งชิ้นเดิม ${r.divided.length} ชิ้นที่จุดต่อ`, `divided ${r.divided.length} at the joints`));
  if (r.supports.length) parts.push(tr(`ใส่ฐานรองรับ ${r.supports.length} จุด`, `${r.supports.length} support${r.supports.length > 1 ? "s" : ""} added`));
  if (r.duplicates) parts.push(tr(`ข้าม ${r.duplicates} ช่วงที่มีชิ้นส่วนอยู่แล้ว`, `skipped ${r.duplicates} where a member is already`));
  if (r.passed) parts.push(tr(`ผ่านชิ้นอื่น ${r.passed} จุดโดยไม่ต่อกัน`, `passes ${r.passed} member${r.passed > 1 ? "s" : ""} without a joint`));
  if (skipped) parts.push(kind === "column" ? tr(`ไม่ได้แปลง ${skipped} เส้น เพราะไม่ใช่เส้นตั้ง`, `${skipped} line${skipped > 1 ? "s" : ""} left out: not vertical`) : tr(`ไม่ได้แปลง ${skipped} เส้น เพราะเป็นเส้นตั้ง`, `${skipped} line${skipped > 1 ? "s" : ""} left out: vertical`));
  return { text: parts.join(", "), tone: skipped || r.passed ? "warn" : "ok" };
}

/** Make members from lines, in one step that undo takes back. Returns the ids of the new members. */
export function makeMembers(lines: { id?: string; a: Vec3; b: Vec3 }[], kind: MemberKind): string[] {
  const s = useStore.getState(), d = useDraw.getState();
  if (!s.model) return [];
  const { id: section, section: size, isNew } = sectionFor(s.model, d, kind), role = roleOf(d, kind);
  const good = lines.filter((l) => fits(kind, l.a, l.b));
  const say = (text: string, tone: Message["tone"] = "warn") => { useDraw.setState({ msg: { text, tone } }); return []; };
  if (!section || !size) return say(tr("โมเดลนี้ยังไม่มีหน้าตัด เพิ่มที่ปุ่ม “ขนาด” ก่อน", "The model has no section yet: add one with the Size button"));
  if (!good.length) return say(kind === "column" ? tr("เส้นนี้เอียงเกินไปสำหรับเสา ใช้ค้ำยันหรือโครงถักแทน", "Too inclined for a column: use a brace or a truss member") : tr("เส้นตั้งใช้เครื่องมือเสา ไม่ใช่คาน", "A vertical line is a column, not a beam"));
  const next: Model = JSON.parse(JSON.stringify(s.model));
  if (isNew) next.sections[section] = size;
  const r = addMembers(next, good.map((l) => [l.a, l.b]), { kind, role, section, connect: d.connect[kind], pinned: kind === "beam" && !!d.pinned[role], base: d.base });
  const used = good.flatMap((l) => (l.id ? [l.id] : []));
  if (!r.added.length && !used.length) return say(r.duplicates ? tr("มีชิ้นส่วนอยู่แล้วตรงนี้ ไม่ได้เพิ่มซ้ำ", "There is a member here already") : tr("เส้นสั้นเกินไป", "The line is too short"), "info");
  dropSketch(next, used);
  s.commitModel(next);
  const key = r.added.length ? elementColorKey(next.elements.find((e) => e.id === r.added[0])!) : "";
  if (s.hiddenTypes[key]) s.set({ hiddenTypes: { ...s.hiddenTypes, [key]: false } });
  useDraw.setState({ msg: report(kind, role, r, lines.length - good.length) });
  return r.added;
}

/** The rectangle that two points stand for with the slab or wall tool; null when it is too small or not along the axes. */
export function panelRect(m: Model, d: Pick<DrawState, "tool" | "plane" | "other" | "masonry">, a: Vec3, b: Vec3): Rect | null {
  if (byCorners(d.tool, d.plane)) return rectOn(d.plane, a, b);
  if (d.tool !== "wall" || d.plane.kind !== "level") return null;
  const z = wallTo(m, d.plane.at, d);
  return z === null ? null : wallOn(a, b, d.plane.at, z);
}

/** Slab, concrete wall or masonry between two points, in one step that undo takes back. */
function makePanel(a: Vec3, b: Vec3): boolean {
  const s = useStore.getState(), d = useDraw.getState(), m = s.model!, u = U(s.units);
  const say = (text: string, tone: Message["tone"] = "warn", done = false) => { useDraw.setState({ msg: { text, tone } }); return done; };
  const len = (v: number) => `${u.f("length", v, 2)} ${u.u("length")}`, m2 = (v: number) => `${(v * u.c("length", 1) ** 2).toFixed(1)} ${u.u("length")}²`;
  const r = panelRect(m, d, a, b);
  if (!r) return say(d.tool === "wall" && d.plane.kind === "level" ? (wallTo(m, d.plane.at, d) === null ? tr("โมเดลมีระดับเดียว เลือกแนวตั้งแล้วลากสี่เหลี่ยมแทน", "The model has one level only: choose an elevation and drag a rectangle") : tr("ผนังต้องขนานกับแกน x หรือ y", "A wall must be parallel to the x or y axis")) : tr("สี่เหลี่ยมเล็กเกินไป ด้านต้องยาวอย่างน้อย 0.10 ม.", "Too small: each side needs at least 0.10 m"));
  const next: Model = JSON.parse(JSON.stringify(m));
  const show = (key: string) => { if (s.hiddenTypes[key]) s.set({ hiddenTypes: { ...s.hiddenTypes, [key]: false } }); };
  if (d.tool === "slab") {
    const { t, material } = panelFor(m, d, "slab");
    const loads = ([["sdl", d.slabLoads.sdl, "Floor finishes"], ["live", d.slabLoads.live, "Floor live load"]] as const).flatMap(([type, q, label]) => { const c = caseOf(m, type); return q && c ? [{ case: c, q, label }] : []; });
    const rep = addSlabs(next, r, { t, material, loads });
    if (rep.blocked.length) return say(tr(`ทับแผ่นพื้น ${rep.blocked.join(", ")} ที่ไม่ใช่สี่เหลี่ยมมุมฉาก จึงไม่ได้เพิ่ม`, `Not added: it overlaps ${rep.blocked.join(", ")}, which is not a rectangle`), "warn", true);
    if (!rep.added.length) return say(tr("มีแผ่นพื้นอยู่แล้วตรงนี้ ไม่ได้เพิ่มซ้ำ", "There is a slab here already"), "info", true);
    s.commitModel(next);
    show("slab");
    if (!s.showSlabs) s.set({ showSlabs: true });
    const parts = [rep.added.length === 1 ? tr(`เพิ่มพื้น ${rep.added[0]}`, `Added slab ${rep.added[0]}`) : tr(`เพิ่มพื้น ${rep.added.length} แผ่น แบ่งตามแนวคาน`, `Added ${rep.added.length} slab panels, divided at the beams`)];
    if (rep.already > 0.01) parts.push(tr(`ข้าม ${m2(rep.already)} ที่มีพื้นอยู่แล้ว`, `skipped ${m2(rep.already)} with a slab already`));
    if (!loads.length) parts.push(tr("มีแค่น้ำหนักตัวเอง", "self-weight only"));
    if (rep.open) parts.push(tr(`ขอบ ${rep.open} ด้านไม่มีคานหรือผนังรับ`, `${rep.open} edge${rep.open > 1 ? "s" : ""} without a beam or wall under it`));
    if (r.at <= baseLevel(m) + TOL) parts.push(tr("พื้นชั้นล่างสุดคิดเป็นพื้นยก ไม่ได้วางบนดิน", "a slab on the lowest level is taken as suspended, not on the ground"));
    return say(parts.join(", "), rep.open || r.at <= baseLevel(m) + TOL ? "warn" : "ok", true);
  }
  const brick = masonryFor(d);
  if (brick) {
    const c = caseOf(m, "sdl");
    if (!brick.kg) return say(tr("ใส่น้ำหนักผนังต่อตารางเมตรก่อน", "Give the weight of the wall per area first"));
    if (!c) return say(tr("โมเดลนี้ไม่มีกรณีน้ำหนักบรรทุกคงที่", "The model has no dead load case"));
    const rep = addMasonry(next, r, { w: brick.kg * KG, t: brick.t, name: brick.name, case: c });
    const none = [rep.missing > TOL ? tr(`ยาว ${len(rep.missing)} ไม่มีคานรับ วาดคานก่อน`, `${len(rep.missing)} without a beam under it: draw the beam first`) : "", rep.ground > TOL ? tr(`ยาว ${len(rep.ground)} ตั้งบนดิน ไม่ลงโครงสร้าง`, `${len(rep.ground)} stands on the ground: no load on the structure`) : "", rep.already > 0.01 ? tr(`ข้าม ${m2(rep.already)} ที่มีผนังหรือน้ำหนักผนังอยู่แล้ว`, `skipped ${m2(rep.already)} with a wall or its load already`) : ""].filter(Boolean);
    if (!rep.beams.length) return say(`${tr("ไม่ได้เพิ่มผนัง", "No wall added")}: ${none.join(", ")}`, "warn", true);
    s.commitModel(next);
    show("masonry");
    return say([tr(`ผนังก่อหนัก ${u.w("force", rep.total, 1)} ลงคาน ${rep.beams.length > 3 ? `${rep.beams.length} ท่อน` : rep.beams.join(", ")} (กรณี ${c}) ไม่ช่วยรับแรง`, `Masonry of ${u.w("force", rep.total, 1)} on ${rep.beams.length > 3 ? `${rep.beams.length} beams` : rep.beams.join(", ")} (case ${c}); it carries no load itself`), ...none].join(", "), rep.missing > TOL ? "warn" : "ok", true);
  }
  const { t, material } = panelFor(m, d, "wall");
  const rep = addWalls(next, r, { t, material, base: d.base });
  if (rep.blocked.length) return say(tr(`ทับผนัง ${rep.blocked.join(", ")} ที่ไม่ใช่สี่เหลี่ยมมุมฉาก จึงไม่ได้เพิ่ม`, `Not added: it overlaps wall ${rep.blocked.join(", ")}, which is not a rectangle`), "warn", true);
  if (!rep.added.length) return say(tr("มีผนังอยู่แล้วตรงนี้ ไม่ได้เพิ่มซ้ำ", "There is a wall here already"), "info", true);
  s.commitModel(next);
  show("wall");
  const parts = [rep.added.length === 1 ? tr(`เพิ่มผนัง คสล. ${rep.added[0]}`, `Added RC wall ${rep.added[0]}`) : tr(`เพิ่มผนัง คสล. ${rep.added.length} แผ่น แบ่งตามชั้นและแนวเสา`, `Added ${rep.added.length} RC wall panels, divided at floors and columns`)];
  if (rep.already > 0.01) parts.push(tr(`ข้าม ${m2(rep.already)} ที่มีผนังอยู่แล้ว`, `skipped ${m2(rep.already)} with a wall already`));
  parts.push(rep.ground ? tr("ยังไม่ออกแบบเหล็กผนังและฐานรากใต้ผนัง", "its bars and the footing under it are not designed yet") : tr("ยังไม่ออกแบบเหล็กผนัง", "its bars are not designed yet"));
  return say(parts.join(", "), "ok", true);
}

/** End of a line that is being drawn: make the sketch line or the member. False = refused, the start point is kept. */
export function finishLine(a: Vec3, b: Vec3): boolean {
  const { tool } = useDraw.getState();
  const s = useStore.getState();
  if (!tool || !s.model || dist(a, b) < MIN_LENGTH) return false;
  if (isPanel(tool)) return makePanel(a, b);
  if (tool !== "sketch") { makeMembers([{ a, b }], tool); return fits(tool, a, b); }
  const next: Model = JSON.parse(JSON.stringify(s.model));
  if (!addSketch(next, a, b)) { useDraw.setState({ msg: { text: tr("มีเส้นร่างนี้อยู่แล้ว", "This sketch line is there already"), tone: "info" } }); return true; }
  s.commitModel(next);
  useDraw.setState({ msg: { text: tr(`เส้นร่าง ${next.sketch!.length} เส้น ยังไม่นำไปคำนวณจนกว่าจะแปลงเป็นชิ้นส่วน`, `${next.sketch!.length} sketch line${next.sketch!.length > 1 ? "s" : ""}: not analysed until turned into members`), tone: "info" } });
  return true;
}
