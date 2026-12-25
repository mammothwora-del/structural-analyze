/**
 * Every command of the program in one table: the ribbon draws its buttons from it and Ctrl+K searches it.
 * A new command goes here, then into RIBBON (components/Ribbon.tsx) if it deserves a button.
 */
import { setTool, useDraw } from "../drawStore";
import type { IconName } from "../components/icons";
import { useStore } from "../store";
import { elementColorKey } from "../three/Members";
import { combinedResult } from "./combine";
import { download } from "./download";
import type { DrawTool } from "./draw";
import { removeMembers } from "./draw";
import type { Pair } from "./lang";
import { tr } from "./lang";
import { removePanels } from "./panels";
import { safeName } from "./project";
import { visibleMembers } from "./select";
import type { Step } from "./steps";
import type { Mode } from "./types";

type S = ReturnType<typeof useStore.getState>;

export interface Command {
  id: string;
  icon: IconName;
  label: Pair;
  /** what it does, for the tooltip and the search */
  hint?: Pair;
  /** short name under the icon, when the label is too long for a button */
  short?: Pair;
  keys?: string;
  /** more words to find it by */
  words?: string;
  step: Step | "file" | "edit" | "view";
  run: () => void;
  /** why it cannot be used now; null = it can */
  off?: (s: S) => Pair | null;
  on?: (s: S) => boolean;
}

const st = () => useStore.getState();
const NO_MODEL: Pair = ["สร้างหรือเปิดโมเดลก่อน", "Make or open a model first"];
const NO_RESULTS: Pair = ["กดวิเคราะห์ (F5) ก่อน", "Run the analysis (F5) first"];
const needModel = (s: S) => (s.model ? null : NO_MODEL);
const needResults = (s: S) => (!s.model ? NO_MODEL : !s.results ? NO_RESULTS : null);

/** Open a table of the panel at the bottom. */
export const openTable = (tab: string) => { const s = st(); s.set({ bottomTab: tab, bottomOpen: !(s.bottomOpen && s.bottomTab === tab) }); };

/** Members and panel that are selected now. */
export function selected(s: Pick<S, "selection" | "multi" | "model"> = st()) {
  const els = [...new Set([...(s.selection?.kind === "element" ? [s.selection.id] : []), ...s.multi])].filter((x) => s.model?.elements.some((e) => e.id === x));
  const panel = s.selection && (s.selection.kind === "slab" || s.selection.kind === "wall") && s.model && [...s.model.slabs, ...(s.model.walls ?? [])].some((p) => p.id === s.selection!.id) ? s.selection.id : null;
  return { els, panel };
}

export function deleteSelected() {
  const s = st(), { els, panel } = selected(s);
  if (!els.length && !panel) return;
  s.editModel((m) => { if (panel) removePanels(m, [panel]); else removeMembers(m, els); });
  s.set({ selection: null, multi: [] });
  s.notify("info", panel ? tr(`ลบ ${panel} แล้ว`, `Deleted ${panel}`) : tr(`ลบ ${els.length} ชิ้นส่วนแล้ว`, `Deleted ${els.length} member${els.length > 1 ? "s" : ""}`), { label: tr("เอาคืน", "Undo"), run: () => st().undo() });
}

export function exportCsv() {
  const { model, results, loadSel } = st();
  if (!model || !results) return;
  const res = combinedResult(model, results, loadSel)!;
  const lines = [`# Structural Analyze results - ${loadSel} - units kN, m`, "", "REACTIONS", "node,Rx,Ry,Rz,Mx,My,Mz"];
  for (const [n, r] of Object.entries(res.reactions)) lines.push([n, ...r.map((v) => v.toFixed(4))].join(","));
  lines.push("", "MEMBER STATIONS", "element,x,N,Vy,Vz,T,My,Mz,ux_mm,uy_mm,uz_mm,sigma_max_MPa,sigma_min_MPa");
  for (const [id, r] of Object.entries(res.elements)) {
    r.x.forEach((x, k) => lines.push([id, x.toFixed(4), r.N[k], r.Vy[k], r.Vz[k], r.T[k], r.My[k], r.Mz[k], ...r.disp[k].map((d) => d * 1000), r.sigma_max[k] / 1000, r.sigma_min[k] / 1000].map((v) => (typeof v === "number" ? +v.toFixed(5) : v)).join(",")));
  }
  lines.push("", "NODE DISPLACEMENTS (mm, mrad)", "node,ux,uy,uz,rx,ry,rz");
  for (const [n, d] of Object.entries(res.displacements)) lines.push([n, ...d.map((v) => (v * 1000).toFixed(5))].join(","));
  download(`results_${loadSel}.csv`, lines.join("\n"), "text/csv");
}

/** The hidden file input of the top bar. */
export const pickProject = () => document.getElementById("open-project")?.click();

const mode = (id: Mode, icon: IconName, label: Pair, hint: Pair, keys: string, words = "", short?: Pair): Command => ({
  id, icon, label, hint, keys, words, short, step: id === "loads" ? "loads" : id === "design" ? "design" : "results", off: needModel,
  run: () => st().goMode(id), on: (s) => s.view === "3d" && s.mode === id,
});
const tool = (id: DrawTool, icon: IconName, label: Pair, hint: Pair, words: string): Command => ({
  id: `draw-${id}`, icon, label, hint, words: `วาด draw ${words}`, step: "model", off: needModel,
  run: () => setTool(useDraw.getState().tool === id && st().mode === "model" ? null : id), on: (s) => s.mode === "model" && useDraw.getState().tool === id,
});
const dialog = (id: string, d: S["dialog"], icon: IconName, step: Command["step"], label: Pair, hint: Pair, words = "", short?: Pair, free = false): Command => ({
  id, icon, label, hint, words, short, step, off: free ? undefined : needModel, run: () => st().set({ dialog: d }), on: (s) => s.dialog === d && d !== "rebar",
});
const rebar = (tab: S["rebarTab"], icon: IconName, label: Pair, hint: Pair, words = ""): Command => ({
  id: `rebar-${tab}`, icon, label, hint, words: `เหล็กเสริม reinforcement rebar ${words}`, step: "design", off: needModel,
  run: () => st().set({ dialog: "rebar", rebarTab: tab }), on: (s) => s.dialog === "rebar" && s.rebarTab === tab,
});
const design = (tab: S["designTab"], icon: IconName, label: Pair, hint: Pair, words: string): Command => ({
  id: `design-${tab}`, icon, label, hint, words, step: "design", off: needModel,
  run: () => { st().goMode("design"); st().set({ designTab: tab, leftOpen: true }); }, on: (s) => s.view === "3d" && s.mode === "design" && s.designTab === tab,
});
const table = (tab: string, icon: IconName, step: Step, label: Pair, hint: Pair, words = "", off = needResults): Command => ({
  id: `table-${tab}`, icon, label, hint, words: `ตาราง table ${words}`, step, off, run: () => openTable(tab), on: (s) => s.bottomOpen && s.bottomTab === tab,
});

export const COMMANDS: Command[] = [
  /* ---- file and edit */
  { id: "home", icon: "home", label: ["หน้าแรก", "Home"], hint: ["เริ่มโมเดลใหม่ เปิดงานเดิม หรือใช้เครื่องมือเฉพาะเรื่อง", "Start a new model, open a file, or use a tool for one job"], words: "start new เริ่ม ใหม่", step: "file", run: () => st().set({ dialog: "start" }), on: (s) => s.dialog === "start" },
  { id: "open", icon: "open", label: ["เปิดงาน", "Open"], hint: ["เปิดไฟล์โปรเจกต์ .sproj หรือโมเดล .json", "Open a project (.sproj) or a model (.json)"], words: "file load ไฟล์ project", keys: "Ctrl+O", step: "file", run: pickProject },
  { id: "save", icon: "save", label: ["บันทึกงาน", "Save"], hint: ["บันทึกโมเดลและการตั้งค่าเป็นไฟล์ .sproj", "Save the model and its settings as a .sproj file"], keys: "Ctrl+S", words: "file project ไฟล์ เซฟ", step: "file", off: needModel, run: () => st().saveProject() },
  { id: "undo", icon: "undo", label: ["ย้อนกลับ", "Undo"], keys: "Ctrl+Z", step: "edit", off: (s) => (s.history.length ? null : ["ยังไม่มีอะไรให้ย้อน", "Nothing to undo"]), run: () => { useDraw.setState({ start: null, typed: "", msg: null }); st().undo(); } },
  { id: "redo", icon: "redo", label: ["ทำซ้ำ", "Redo"], keys: "Ctrl+Y", step: "edit", off: (s) => (s.future.length ? null : ["ยังไม่มีอะไรให้ทำซ้ำ", "Nothing to redo"]), run: () => { useDraw.setState({ start: null, typed: "", msg: null }); st().redo(); } },

  /* ---- 1 model */
  { id: "new", icon: "plus", label: ["โมเดลใหม่", "New model"], hint: ["เลือกชนิดโครงสร้าง: บ้าน อาคาร โกดัง โครงถัก โดม หรือวาดเองทั้งหมด", "Pick a kind of structure: house, building, warehouse, truss, dome, or draw it all yourself"], words: "start home เริ่ม", step: "model", run: () => st().set({ dialog: "start" }) },
  dialog("dxf", "dxf", "dxf", "model", ["นำเข้า DXF", "Import DXF"], ["ใช้เส้นจากไฟล์ CAD เป็นแนวชิ้นส่วน", "Use the lines of a CAD file as members"], "autocad cad เส้น", undefined, true),
  { id: "select", icon: "cursor", label: ["เลือก", "Select"], hint: ["คลิกชิ้นส่วนในภาพเพื่อดูและแก้ กด Shift ค้างเพื่อเลือกหลายชิ้น", "Click a member to see and change it. Hold Shift to select more than one"], keys: "Esc", step: "model", off: needModel, run: () => { st().set({ boxSelect: false }); setTool(null); }, on: (s) => s.mode === "model" && !s.boxSelect && !useDraw.getState().tool },
  { id: "boxselect", icon: "boxselect", label: ["เลือกในกรอบ", "Box select"], hint: ["ลากกรอบครอบชิ้นส่วน ลากไปทางขวาได้ชิ้นที่อยู่ในกรอบทั้งชิ้น ลากไปทางซ้ายได้ทุกชิ้นที่กรอบแตะ", "Drag a box over members: to the right = fully inside, to the left = touched"], keys: "B", step: "model", off: needModel, run: () => st().set({ boxSelect: !st().boxSelect, view: "3d" }), on: (s) => s.boxSelect },
  { id: "selectall", icon: "checkall", label: ["เลือกทุกชิ้นที่เห็น", "Select every member shown"], keys: "Ctrl+A", step: "edit", off: needModel, run: () => { const s = st(); if (s.model) s.selectMembers(visibleMembers(s.model, s.hiddenTypes, s.maxLevel, s.isolated, elementColorKey).map((x) => x.id)); } },
  tool("column", "column", ["เสา", "Column"], ["คลิกตำแหน่งเสาบนแปลน หรือลากในรูปด้าน", "Click the place of the column in a plan, or drag in an elevation"], ""),
  tool("beam", "beam", ["คาน", "Beam"], ["ลากจากหัวเสาถึงหัวเสา หรือพิมพ์ความยาว", "Drag from column to column, or type the length"], "ตง จันทัน อะเส แป purlin rafter"),
  tool("slab", "slab", ["พื้น", "Slab"], ["ลากสี่เหลี่ยมบนแปลน ใส่น้ำหนักจรและวัสดุปูผิวได้", "Drag a rectangle in a plan, with its finishes and live load"], ""),
  tool("wall", "wall", ["ผนัง", "Wall"], ["ผนัง คสล. ช่วยรับแรง ผนังก่อเป็นน้ำหนักลงคาน", "Concrete walls carry force; masonry is a load on the beam"], "อิฐ masonry brick shear"),
  tool("brace", "brace", ["ค้ำยัน", "Brace"], ["ชิ้นส่วนทแยง รับแรงตามแนวแกนอย่างเดียว", "Diagonal member with axial force only"], ""),
  tool("truss", "truss", ["โครงถัก", "Truss"], ["คอร์ดและตัวแทรก รับแรงตามแนวแกนอย่างเดียว", "Chords and webs with axial force only"], "ทรัส"),
  tool("sketch", "sketch", ["เส้นร่าง", "Sketch"], ["ร่างเส้นไว้ก่อน แล้วค่อยแปลงเป็นชิ้นส่วนพร้อมกันหลายเส้น", "Draw lines first and turn many of them into members later"], "line"),
  { id: "delete", icon: "trash", label: ["ลบ", "Delete"], hint: ["ลบสิ่งที่เลือกอยู่", "Delete what is selected"], keys: "Del", words: "remove", step: "model", off: (s) => { const x = selected(s); return x.els.length || x.panel ? null : ["เลือกชิ้นส่วนในภาพก่อน", "Select something in the 3D view first"]; }, run: deleteSelected },
  { id: "form", icon: "building", label: ["แก้ขนาดจากแบบฟอร์ม", "Sizes in the form"], hint: ["ช่วงเสา ความสูงชั้น หน้าตัด แล้วสร้างโมเดลใหม่", "Spans, storey heights and sections, then make the model again"], words: "generate generator สร้าง ช่วงเสา span", step: "model", run: () => { st().goStep("model"); st().set({ leftTab: "generate", leftOpen: true }); } },
  { id: "parts", icon: "layers", label: ["ซ่อนหรือแสดงชิ้นส่วน", "Show or hide parts"], hint: ["ปิดชิ้นส่วนที่บัง ตัดดูทีละชั้น แยกชั้นออกจากกัน", "Hide what is in the way, cut at a level, pull the levels apart"], words: "layer level ชั้น section cut exploded", step: "model", off: needModel, run: () => { st().goStep("model"); st().set({ leftTab: "parts", leftOpen: true }); } },
  { id: "sections", icon: "section", label: ["หน้าตัดและวัสดุ", "Sections and materials"], hint: ["แก้ขนาดหน้าตัดทุกชิ้นที่ใช้ร่วมกัน หรือเพิ่มหน้าตัดใหม่", "Change a section for every member that uses it, or add one"], words: "size ขนาด", step: "model", off: needModel, run: () => { st().goStep("model"); st().set({ leftTab: "sections", leftOpen: true }); } },

  /* ---- 2 loads */
  mode("loads", "loads", ["ดูน้ำหนักบนโมเดล", "Loads on the model"], ["ลูกศรของน้ำหนักทุกชนิดในกรณีที่เลือก", "Arrows of every load in the chosen case"], "2", "น้ำหนัก", ["ดูน้ำหนัก", "Show loads"]),
  { id: "addload", icon: "nodeload", label: ["ใส่น้ำหนักให้ชิ้นที่เลือก", "Add a load"], hint: ["เลือกคาน พื้น หรือจุดต่อในภาพก่อน แล้วใส่ค่าที่แผงขวา", "Select a beam, slab or node first, then give the value in the right panel"], short: ["ใส่น้ำหนัก", "Add load"], words: "udl point nodal แรง", step: "loads", off: (s) => (s.selection && s.selection.kind !== "wall") || s.multi.length ? null : ["เลือกคาน พื้น หรือจุดต่อในภาพก่อน", "Select a beam, slab or node in the 3D view first"], run: () => { st().set({ rightOpen: true }); setTimeout(() => st().focusOn("addload"), 40); } },
  dialog("wind", "wind", "wind", "loads", ["แรงลม มยผ. 1311-50", "Wind, Thai DPT 1311-50"], ["คำนวณแรงลมตามขนาดอาคาร แล้วใส่เป็นกรณีน้ำหนัก", "Works out the wind on this building and adds it as load cases"], "ลม", ["แรงลม", "Wind"]),
  dialog("seismic", "seismic", "seismic", "loads", ["แรงแผ่นดินไหว มยผ. 1301/1302-61", "Seismic, Thai DPT 1301/1302-61"], ["แรงแผ่นดินไหวตามจังหวัดและชั้นดิน แล้วใส่เป็นกรณีน้ำหนัก", "Earthquake forces from the province and soil, added as load cases"], "earthquake quake", ["แผ่นดินไหว", "Seismic"]),
  dialog("crane", "crane", "crane", "loads", ["คานรางเครน", "Crane runway"], ["ออกแบบคานราง แล้วใส่แรงเครนลงเสาโกดัง", "Runway beam design, and the crane loads on the warehouse columns"], "เครน โรงงาน overhead", undefined, true),
  dialog("solar", "solar", "solar", "loads", ["โซลาร์บนหลังคา", "Solar panels"], ["ตรวจโมเดลที่เปิดอยู่ ก่อนและหลังติดแผง", "Checks the open model before and after the panels"], "โซลาร์เซลล์ pv roof", ["โซลาร์", "Solar"]),
  table("cases", "cases", "loads", ["กรณีน้ำหนัก", "Load cases"], ["รายชื่อกรณีน้ำหนักและผลรวมแรง", "List of the load cases and their totals"], "", needModel),
  table("combos", "combo", "loads", ["ชุดรวมน้ำหนัก", "Combinations"], ["แก้ตัวคูณ หรือเพิ่มชุดรวมใหม่", "Change the factors or add a combination"], "ตัวคูณ factor uls", needModel),

  /* ---- 3 analysis */
  { id: "analyze", icon: "play", label: ["วิเคราะห์", "Analyze"], hint: ["คำนวณแรง หน่วยแรง และการเสียรูปของทุกกรณีน้ำหนัก", "Forces, stresses and displacements of every load case"], keys: "F5", words: "run solve คำนวณ", step: "results", off: (s) => needModel(s) ?? (s.busy ? ["กำลังคำนวณอยู่", "Already running"] : null), run: () => st().analyze() },
  mode("loadpath", "loadpath", ["เส้นทางของแรง", "Load path"], ["แรงไหลจากพื้นลงคาน เสา จนถึงฐานรากทางไหน เท่าไร", "How the load travels from the slabs down to the foundations"], "3", "flow", ["เส้นทางแรง", "Load path"]),
  mode("deformation", "deform", ["การเสียรูป", "Deformation"], ["รูปร่างหลังรับแรง ขยายให้เห็นชัด", "The shape under load, scaled up"], "5", "displacement แอ่น โก่ง"),
  mode("forces", "moment", ["แรงภายใน", "Internal forces"], ["ไดอะแกรมแรงตามแนวแกน แรงเฉือน แรงบิด และโมเมนต์", "Diagrams of axial force, shear, torsion and moment"], "6", "moment shear axial bmd sfd โมเมนต์ เฉือน", ["แรงภายใน", "Forces"]),
  mode("stress", "stress", ["หน่วยแรง", "Stress"], ["หน่วยแรงเทียบกับค่าที่ตั้งไว้ ยังไม่ใช่การตรวจตามมาตรฐาน", "Stress against the limit that you set, not a code check"], "4", ""),
  mode("reactions", "reaction", ["แรงลงฐานราก", "Foundation reactions"], ["แรงปฏิกิริยาและแรงกดบนดินใต้ฐานราก", "Reactions and the pressure under the footings"], "7", "reaction ปฏิกิริยา soil", ["แรงลงฐาน", "Reactions"]),
  mode("stability", "buckling", ["เสถียรภาพ", "Stability"], ["การโก่งเดาะทั้งโครงสร้าง และผลของ P-Delta", "Buckling of the whole structure, and P-Delta"], "8", "buckling pdelta p-delta โก่งเดาะ"),
  { id: "dashboard", icon: "dashboard", label: ["สรุปผลทั้งหมด", "Summary"], hint: ["ค่าสูงสุด น้ำหนักรวมแต่ละชั้น และการตรวจสมดุล ในหน้าเดียว", "Extreme values, load per storey and the equilibrium check on one page"], short: ["สรุปผล", "Summary"], words: "dashboard", step: "results", off: needResults, run: () => st().set({ view: "dashboard" }), on: (s) => s.view === "dashboard" },
  table("members", "table", "results", ["ตารางแรงในชิ้นส่วน", "Member forces table"], ["ค่าสูงสุดของทุกชิ้น เรียงลำดับได้", "The extremes of every member, sortable"], "", needResults),
  table("reactions", "foundation", "results", ["ตารางแรงที่ฐาน", "Reactions table"], ["แรงปฏิกิริยาทุกจุดรองรับ", "Reactions of every support"], "reaction", needResults),
  table("warnings", "alert", "results", ["คำเตือน", "Warnings"], ["สิ่งที่โปรแกรมพบตอนวิเคราะห์", "What the analysis found"], "error ผิดพลาด", needResults),

  /* ---- 4 design */
  { id: "checkall", icon: "checkall", label: ["ตรวจทั้งหมด", "Check all"], hint: ["ตรวจเหล็ก คสล. ฐานราก พื้น บันได ผนัง จุดต่อ และการแอ่น ในครั้งเดียว", "Steel, RC, footings, slabs, stairs, walls, connections and deflection in one run"], keys: "F6", words: "verify design", step: "design", off: (s) => needModel(s) ?? (s.busy || s.checkBusy ? ["กำลังคำนวณอยู่", "Already running"] : null), run: () => st().runCheckAll() },
  design("steel", "section", ["เหล็กรูปพรรณ", "Steel"], ["ตรวจชิ้นส่วนเหล็ก และให้โปรแกรมแนะนำขนาดที่เบาที่สุดที่ผ่าน", "Checks the steel members and suggests the lightest size that passes"], "aisc member h-beam"),
  design("rc", "rc", ["คาน เสา คสล.", "RC beams, columns"], ["เหล็กแกน เหล็กปลอก ตาม วสท. 1008-38", "Bars, stirrups and ties to EIT 1008-38"], "concrete reinforcement เหล็กเสริม คอนกรีต"),
  design("defl", "deflection", ["การแอ่นตัว", "Deflection"], ["การแอ่นของคานและการโยกของชั้น เทียบกับพิกัด L/n", "Deflection of the spans and storey drift against L/n"], "drift serviceability"),
  rebar("footings", "footing", ["ฐานราก", "Footings"], ["ขนาดและเหล็กของฐานรากแผ่ใต้เสา", "Size and bars of the pad footings"], "foundation"),
  rebar("slabs", "slab", ["พื้น คสล.", "RC slabs"], ["เหล็กล่างและเหล็กบนของพื้นแต่ละแผ่น", "Bottom and top bars of each slab"]),
  rebar("stairs", "stair", ["บันได", "Stairs"], ["เหล็กบันได คสล. พาดทางเดียว", "Bars of a one-way RC stair"]),
  rebar("walls", "wall", ["ผนัง คสล.", "RC walls"], ["เหล็กตั้งและเหล็กนอนของผนังรับแรง", "Vertical and horizontal bars of the walls"], "shear wall"),
  rebar("wall_footings", "wallfooting", ["ฐานใต้ผนัง", "Wall footings"], ["ฐานรากแถบใต้ผนัง คสล.", "Strip footings under the walls"]),
  rebar("ductile", "hoops", ["เหล็กแผ่นดินไหว", "Seismic bars"], ["เหล็กปลอกคานเสา ข้อต่อ และผนังเหนียว ตาม มยผ. 1301/1302-61", "Hoops of beams and columns, joints and special walls, DPT 1301/1302-61"], "ductile seismic earthquake ความเหนียว ข้อต่อ joint"),
  dialog("connections", "connections", "joint", "design", ["จุดต่อและเสาเข็ม", "Connections, piles"], ["แผ่นฐานเสา จุดต่อโครงถัก เสาเข็ม และตัวเลือกในแบบ", "Base plates, truss joints, piles and drawing options"], "base plate bolt แผ่นเพลท สลักเกลียว เข็ม"),
  { id: "typical", icon: "detail", label: ["แบบขยายเหล็ก", "Typical details"], hint: ["แบบขยายการเสริมเหล็กทุกส่วนในหน้าเดียว", "Reinforcement details of every part on one page"], words: "typical reinforcement detail drawing", step: "design", off: needModel, run: () => st().set({ view: "typical" }), on: (s) => s.view === "typical" },
  dialog("purlin", "purlin", "purlin", "design", ["แปเหล็กตัวซี", "Lip channel purlins"], ["เลือกขนาดและระยะแปจากช่วงเสาและแรงลม ไม่ต้องมีโมเดล", "Size and spacing from the span and the wind; no model needed"], "purlin c-channel", undefined, true),
  dialog("retaining", "wall", "retaining", "design", ["กำแพงกันดิน", "Retaining wall"], ["เสถียรภาพ แรงดันดิน และเหล็กเสริม ไม่ต้องมีโมเดล", "Stability, soil pressure and bars; no model needed"], "", undefined, true),

  /* ---- 5 documents */
  dialog("report", "report", "report", "docs", ["รายการคำนวณ", "Calculation report"], ["PDF รายการคำนวณ เลือกหัวข้อได้", "Calculation report as a PDF, with the parts that you pick"], "pdf"),
  dialog("drawings", "drawings", "drawing", "docs", ["แบบก่อสร้าง A3", "Drawings, A3"], ["แปลน รูปด้าน และแบบขยาย เป็น PDF", "Plans, elevations and details as a PDF"], "pdf dxf shop drawing แปลน"),
  dialog("boq", "boq", "boq", "docs", ["ปริมาณและราคา BOQ", "Quantities, BOQ"], ["น้ำหนักเหล็ก คอนกรีต ไม้แบบ และราคา เป็น Excel", "Steel, concrete, formwork and cost as an Excel file"], "cost ราคา excel ถอดแบบ"),
  dialog("barlist", "barlist", "barlist", "docs", ["รายการตัดเหล็กเส้น", "Bar cut list"], ["เหล็กเสริม คสล. ทุกเส้น รูปดัด ความยาวตัด และแผนตัด เป็น Excel และ PDF", "Every bar of the concrete work, its shape, cut length and cutting plan, as Excel and PDF"], "bar cut list bending schedule bbs cutting ตัดเหล็ก ดัดเหล็ก เหล็กเส้น เศษเหล็ก"),
  dialog("columnloads", "columnloads", "foundation", "docs", ["ตารางน้ำหนักลงฐานราก", "Foundation loads"], ["น้ำหนักลงฐานแต่ละต้น และจำนวนเสาเข็ม เป็น Excel", "Load on each foundation and the number of piles, as an Excel file"], "excel เสาเข็ม pile column loads"),
  { id: "png", icon: "image", label: ["ภาพ 3 มิติ", "3D picture"], hint: ["บันทึกภาพที่เห็นอยู่เป็น PNG พื้นหลังโปร่งใส", "Save the view as a PNG with a clear background"], words: "png image screenshot รูป", step: "docs", off: (s) => needModel(s) ?? (s.view === "3d" ? null : ["กลับไปที่ภาพ 3 มิติก่อน", "Go back to the 3D view first"]), run: () => { document.querySelector<HTMLCanvasElement>("main canvas")?.toBlob((b) => b && download("viewport.png", b)); } },
  { id: "csv", icon: "csv", label: ["ผลคำนวณ CSV", "Results, CSV"], hint: ["แรง หน่วยแรง และการเคลื่อนที่ของกรณีที่เลือก", "Forces, stresses and displacements of the chosen load"], words: "excel export", step: "docs", off: needResults, run: exportCsv },
  { id: "json", icon: "code", label: ["โมเดล JSON", "Model, JSON"], hint: ["เฉพาะโมเดล สำหรับโปรแกรมอื่น", "The model only, for other programs"], words: "export", step: "docs", off: needModel, run: () => { const m = st().model; if (m) download(`${safeName(m.name)}.json`, JSON.stringify(m, null, 1)); } },
  table("log", "log", "docs", ["บันทึกการคำนวณ", "Calculation log"], ["ข้อความทั้งหมดจากตัวคำนวณ", "Every message of the solver"], "ข้อความ message", () => null),

  /* ---- view */
  { id: "showall", icon: "eye", label: ["แสดงทุกชิ้นส่วน", "Show everything"], hint: ["เลิกแยกดูและเลิกซ่อน", "End isolation and hiding"], words: "isolate แยกดู", step: "view", off: needModel, run: () => st().set({ isolated: null, maxLevel: null, hiddenTypes: {} }) },
  { id: "labels", icon: "labels", label: ["ตัวเลขบนโมเดล", "Values on the model"], step: "view", run: () => st().set({ showLabels: !st().showLabels }), on: (s) => s.showLabels },
  { id: "theme", icon: "sun", label: ["สลับจอสว่างหรือมืด", "Light or dark screen"], words: "light dark theme", step: "view", run: () => st().setTheme(st().theme === "dark" ? "light" : "dark") },
  { id: "lang", icon: "text", label: ["Switch to English", "เปลี่ยนเป็นภาษาไทย"], words: "language ภาษา thai english", step: "view", run: () => st().setLang(st().lang === "th" ? "en" : "th") },
];

export const command = (id: string) => COMMANDS.find((c) => c.id === id)!;

/** Run a command unless something is missing for it; then say what. */
export function runCommand(c: Command) {
  const why = c.off?.(st());
  if (why) st().notify("info", tr(why[0], why[1]));
  else c.run();
}

const plain = (s: string) => s.toLowerCase().replace(/[\s.\-/,]+/g, "");

/** Thai is written without spaces: "เหล็กเสริมพื้น" is three words, and a command may have them in another order. */
const thaiWords = (q: string) => (typeof Intl !== "undefined" && "Segmenter" in Intl ? [...new Intl.Segmenter("th", { granularity: "word" }).segment(q)].filter((x) => x.isWordLike).map((x) => plain(x.segment)) : [plain(q)]);

/** Commands that match every word that was typed, the best first. When there are none: those with most of the words. */
export function searchCommands(q: string, s: S = st()): Command[] {
  const find = (words: string[], least: number) => {
    const total = words.reduce((a, w) => a + w.length, 0);
    return COMMANDS.map((c, k) => {
      const label = plain(c.label[0]) + " " + plain(c.label[1]), more = plain(c.words ?? ""), all = `${label} ${more} ${plain(c.hint?.join(" ") ?? "")}`;
      const hit = words.filter((w) => all.includes(w)), share = hit.reduce((a, w) => a + w.length, 0) / total;
      if (share < least) return null;
      const rank = hit.reduce((a, w) => a + (plain(c.label[0]).startsWith(w) || plain(c.label[1]).startsWith(w) ? 0 : label.includes(w) ? 1 : more.includes(w) ? 2 : 3), 0);
      return { c, share, rank: rank * 1000 + (c.off?.(s) ? 500 : 0) + k };
    }).filter((x) => x !== null).sort((a, b) => b.share - a.share || a.rank - b.rank).map((x) => x.c);
  };
  const words = q.trim().split(/\s+/).map(plain).filter(Boolean);
  if (!words.length) return [];
  const exact = find(words, 1);
  return exact.length ? exact : find(thaiWords(q), 0.55).slice(0, 8);
}
