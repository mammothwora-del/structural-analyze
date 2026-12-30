import { shownName } from "./lib/names";
import { create } from "zustand";
import { api } from "./lib/api";
import type { PathDir, TraceResult } from "./lib/loadpath";
import type { ShellComp } from "./lib/shells";
import type { BarListOptions } from "./lib/barTypes";
import type { BoqOptions, ReportInfo, BucklingResult, DeflectionLimits, DeflectionResult, ForceComp, Load, Mode, Model, PDeltaResult, RcDesignResult, Results, SteelDesignResult, WallFootingGroup } from "./lib/types";
import { U, type UnitSystem } from "./lib/units";
import { download } from "./lib/download";
import { applyTheme, initialTheme, scene, type Theme } from "./lib/theme";
import { projectFile, readProjectFile, safeName, type ProjectSettings } from "./lib/project";
import { applyLang, lang as firstLang, tr, type Lang } from "./lib/lang";
import { STEP_OF, type Step } from "./lib/steps";
import { checkAll, rememberStandard, takeRecovery, type CheckAllResult, type Recovery } from "./lib/workflow";

export type Selection = { kind: "element" | "node" | "slab" | "wall"; id: string } | null;

export type StructType = "blank" | "house" | "building" | "truss2d" | "warehouse" | "space_truss" | "lattice_roof";

/** Short message over the 3D view, gone by itself after a few seconds. */
export interface Notice { id: number; tone: "ok" | "info" | "warn" | "bad"; text: string; until: number; action?: { label: string; run: () => void } }

interface State {
  /** step of the work whose tools are shown; it follows the mode of the 3D view */
  step: Step;
  lang: Lang;                   // language of the screen (kept in this browser)
  leftOpen: boolean;
  rightOpen: boolean;
  bottomOpen: boolean;
  leftTab: "generate" | "parts" | "sections";
  notices: Notice[];
  searchOpen: boolean;
  /** group of a side panel that a command asks for: it unfolds and scrolls into view */
  focus: { id: string; n: number };
  model: Model | null;
  /** counts the models opened or generated: the camera then frames the whole model. An edit does not move the camera. */
  fit: number;
  results: Results | null;
  resultsStale: boolean;
  busy: boolean;
  error: string | null;
  backendOk: boolean | null;
  mode: Mode;
  view: "3d" | "dashboard" | "typical";
  loadSel: string;              // case or combination id
  selection: Selection;
  multi: string[];              // multi-selected element ids
  boxSelect: boolean;           // drag a box in the 3D view to select members
  forceComp: ForceComp;
  shellComp: ShellComp;
  deformScale: number;
  animate: boolean;
  showLabels: boolean;
  showSlabs: boolean;
  showDims: boolean;            // dimension lines between grid lines
  labelSize: number;            // scale of grid names and dimension text (1 = default)
  hiddenTypes: Record<string, boolean>;
  maxLevel: number | null;      // section cut: show up to this level
  exploded: number;             // exploded view factor (m per level)
  ortho: boolean;
  pathDir: PathDir;
  trace: TraceResult | null;
  isolated: string[] | null;
  bottomTab: string;
  colorTransform: "linear" | "sqrt";
  units: UnitSystem;
  theme: Theme;                 // light or dark screen (kept in this browser, not in the project file)
  log: string[];
  history: Model[];
  /** models taken back with undo, for redo */
  future: Model[];
  /** generator form in the left panel; genRun = make its model once when the form (re)opens */
  genType: StructType;
  genKey: number;
  genRun: "user" | "startup" | null;
  /** the model the program made by itself at start: nothing of the user's to save */
  pristine: Model | null;
  recovery: Recovery | null;
  /** one-click check of every part */
  check: CheckAllResult | null;
  checkBusy: boolean;
  checkError: string | null;
  rebarTab: "footings" | "slabs" | "stairs" | "walls" | "wall_footings" | "ductile";
  /** footings under walls as designed last, drawn in 3D; cleared whenever the model changes */
  wallFootings: WallFootingGroup[] | null;
  /** stability results, cleared whenever the model changes */
  buckling: BucklingResult | null;
  pdelta: PDeltaResult | null;
  bucklingMode: number;
  stabBusy: boolean;
  stabError: string | null;
  steel: SteelDesignResult | null;
  steelCode: string;            // "" = from the model's standard
  steelBusy: boolean;
  steelError: string | null;
  designTab: "steel" | "rc" | "defl";
  rc: RcDesignResult | null;
  /** deflection and drift check; limits as L/n (only the ones the user changed), wind factor null = default */
  defl: DeflectionResult | null;
  deflBusy: boolean;
  deflError: string | null;
  deflSettings: { limits: Partial<DeflectionLimits>; wind_factor: number | null };
  rcOptions: { main_grade: string; tie_grade: string; cover: number };
  rcBusy: boolean;
  rcError: string | null;
  dialog: null | "dxf" | "report" | "wind" | "boq" | "connections" | "rebar" | "drawings" | "purlin" | "wall" | "solar" | "crane" | "seismic" | "start" | "columnloads" | "barlist";
  boqSettings: BoqOptions;
  barSettings: BarListOptions;
  reportInfo: ReportInfo;
  set: (p: Partial<State>) => void;
  setTheme: (t: Theme) => void;
  setLang: (l: Lang) => void;
  /** open a step; its first view of the model comes with it */
  goStep: (s: Step) => void;
  goMode: (m: Mode) => void;
  focusOn: (id: string) => void;
  notify: (tone: Notice["tone"], text: string, action?: Notice["action"]) => void;
  /** select these members (replacing the selection, or added to it) */
  selectMembers: (ids: string[], add?: boolean) => void;
  setModel: (m: Model, keepResults?: boolean) => void;
  editModel: (fn: (m: Model) => void) => void;
  /** editModel for a changed copy that is made already */
  commitModel: (next: Model) => void;
  undo: () => void;
  redo: () => void;
  startGenerator: (t: StructType, by?: "user" | "startup") => void;
  generate: (params: Record<string, unknown>, startup?: boolean) => Promise<void>;
  runCheckAll: () => Promise<void>;
  analyze: () => Promise<void>;
  addLoad: (l: Load) => void;
  runBuckling: (nSeg: number, nModes: number) => Promise<void>;
  runPDelta: () => Promise<void>;
  runSteel: () => Promise<void>;
  runRc: () => Promise<void>;
  runDefl: () => Promise<void>;
  /** analyse, then re-run the steel design (and the RC design if it was shown) */
  redesign: () => Promise<void>;
  saveProject: () => void;
  openProject: (text: string, fileName: string) => void;
}

/** Id under which a P-Delta result is added to the result cases (selectable like a load case). */
export const pdeltaId = (load: string) => `PD:${load}`;
/** The load case or combination behind a selection (a P-Delta result id maps back to its load). */
export const baseLoad = (sel: string) => (sel.startsWith("PD:") ? sel.slice(3) : sel);
const NO_STAB = { buckling: null, pdelta: null, stabError: null, steel: null, steelError: null, rc: null, rcError: null, defl: null, deflError: null, check: null, checkError: null, wallFootings: null };

/** Settings saved with a project (and with the autosave copy). */
export const projectSettings = (s: Pick<State, "units" | "steelCode" | "rcOptions" | "reportInfo" | "deflSettings" | "boqSettings" | "barSettings">): ProjectSettings =>
  ({ units: s.units, steelCode: s.steelCode, rcOptions: s.rcOptions, report: s.reportInfo, deflection: s.deflSettings, boq: s.boqSettings, barList: s.barSettings });

const flag = (k: string, d: boolean) => { try { const v = localStorage.getItem(k); return v === null ? d : v === "1"; } catch { return d; } };
let noticeId = 0;

const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
/** Undo or redo across a "Generate" brings back another structure. */
const other = (a: Model, b: Model) => a.name !== b.name || JSON.stringify(a.generator) !== JSON.stringify(b.generator);

/** What is selected, without the things that undo or redo takes away. */
const stillThere = ({ selection: s, multi }: Pick<State, "selection" | "multi">, m: Model): Pick<State, "selection" | "multi"> => {
  const list = s && { element: m.elements, node: m.nodes, slab: m.slabs, wall: m.walls ?? [] }[s.kind] as { id: string }[] | null;
  return { selection: list?.some((x) => x.id === s!.id) ? s : null, multi: multi.filter((id) => m.elements.some((e) => e.id === id)) };
};

export const useStore = create<State>((set, get) => ({
  step: "model", lang: firstLang(), leftOpen: flag("panel.left", true), rightOpen: flag("panel.right", globalThis.innerWidth >= 1200), bottomOpen: false, leftTab: "generate", notices: [], searchOpen: false, focus: { id: "", n: 0 },
  model: null, fit: 0, results: null, resultsStale: false, busy: false, error: null, backendOk: null,
  mode: "model", view: "3d", loadSel: "DL", selection: null, multi: [], boxSelect: false,
  forceComp: "My", shellComp: "vm", deformScale: 50, animate: true, showLabels: false, showSlabs: true,
  showDims: true, labelSize: (() => { try { return Math.min(3, Math.max(0.6, +(localStorage.getItem("labelSize") ?? 1) || 1)); } catch { return 1; } })(),
  hiddenTypes: {}, maxLevel: null, exploded: 0, ortho: false, pathDir: "auto", trace: null, isolated: null,
  bottomTab: "log", log: [], history: [], future: [], genType: "building", genKey: 0, genRun: null, pristine: null, recovery: takeRecovery(), check: null, checkBusy: false, checkError: null, rebarTab: "footings", wallFootings: null, buckling: null, pdelta: null, bucklingMode: 0, stabBusy: false, stabError: null, steel: null, steelCode: "", steelBusy: false, steelError: null,
  designTab: "steel", rc: null, rcOptions: { main_grade: "SD40", tie_grade: "SR24", cover: 0.04 }, rcBusy: false, rcError: null, defl: null, deflBusy: false, deflError: null, deflSettings: { limits: {}, wind_factor: null }, boqSettings: { allowance: 0, currency: "THB", prices: {}, concrete_price: null }, barSettings: {}, dialog: null, reportInfo: { engineer: "", project: "" }, colorTransform: "sqrt", units: (() => { try { return (localStorage.getItem("units") as UnitSystem) || "SI"; } catch { return "SI"; } })(),
  theme: initialTheme,
  set: (p) => set(p),
  setTheme: (t) => { applyTheme(t); set({ theme: t }); },
  setLang: (l) => { applyLang(l); set({ lang: l }); },
  goMode: (m) => set({ mode: m, view: "3d", step: STEP_OF[m] }),
  goStep: (step) => {
    const { mode, results, model } = get();
    // the documents are about the whole model: the view stays as it is
    if (step === "docs") { set({ step }); return; }
    if (STEP_OF[mode] === step) { set({ step, view: "3d" }); return; }
    set({ step, view: "3d", mode: step === "results" ? (model && results ? "loadpath" : "deformation") : step });
  },
  focusOn: (id) => set({ focus: { id, n: get().focus.n + 1 } }),
  notify: (tone, text, action) => {
    const n = { id: ++noticeId, tone, text, action, until: Date.now() + (tone === "bad" ? 14000 : action ? 9000 : 5000) };
    set({ notices: [...get().notices.slice(-2), n] });
  },
  selectMembers: (ids, add = false) => {
    const st = get();
    const prev = add ? [...(st.selection?.kind === "element" ? [st.selection.id] : []), ...st.multi.filter((x) => st.model?.elements.some((e) => e.id === x))] : [];
    const all = [...new Set([...prev, ...ids])];
    if (all.length === 1) set({ selection: { kind: "element", id: all[0] }, multi: [] });
    else set({ selection: null, multi: all });
  },
  setModel: (m, keepResults = false) => set({ ...NO_STAB, model: m, fit: get().fit + 1, results: keepResults ? get().results : null, resultsStale: false, trace: null, selection: null }),
  editModel: (fn) => {
    const m = get().model;
    if (!m) return;
    const next = clone(m);
    fn(next);
    get().commitModel(next);
  },
  commitModel: (next) => {
    const m = get().model;
    if (m) set({ ...NO_STAB, model: next, history: [...get().history.slice(-30), m], future: [], resultsStale: !!get().results, trace: null });
  },
  undo: () => {
    const { history: h, model, future, fit } = get();
    if (!h.length || !model) return;
    set({ ...NO_STAB, ...stillThere(get(), h[h.length - 1]), model: h[h.length - 1], fit: other(h[h.length - 1], model) ? fit + 1 : fit, history: h.slice(0, -1), future: [...future, model], resultsStale: !!get().results, trace: null });
  },
  redo: () => {
    const { history, model, future: f, fit } = get();
    if (!f.length || !model) return;
    set({ ...NO_STAB, ...stillThere(get(), f[f.length - 1]), model: f[f.length - 1], fit: other(f[f.length - 1], model) ? fit + 1 : fit, future: f.slice(0, -1), history: [...history, model], resultsStale: !!get().results, trace: null });
  },
  startGenerator: (t, by = "user") => set({ genType: t, genKey: get().genKey + 1, genRun: by }),
  generate: async (params, startup = false) => {
    const { model: old, pristine, history } = get();
    set({ busy: true, error: null });
    if (!startup) rememberStandard(params.standard);
    try {
      const m = await api.generate(params);
      set({ ...NO_STAB, model: m, fit: get().fit + 1, results: null, resultsStale: false, selection: null, trace: null, isolated: null, mode: "model", step: "model", pristine: startup ? m : pristine,
        // undo brings back the model that this one replaces (the program's own start model is not worth keeping)
        history: old && old !== pristine ? [...history.slice(-30), old] : [], future: [],
        log: [...get().log, `New model "${m.name}": ${m.elements.length} members${m.slabs.length ? `, ${m.slabs.length} slab panels` : ""}${m.walls?.length ? `, ${m.walls.length} walls` : ""}, ${m.supports.length} supports.`] });
      if (!startup) get().notify("ok", tr(`สร้างแล้ว: ${shownName(m.name)}, ${m.elements.length} ชิ้นส่วน`, `Made "${m.name}": ${m.elements.length} members`),
        old && old !== pristine ? { label: tr("เอาโมเดลเดิมคืน", "Bring the old model back"), run: () => get().undo() } : undefined);
    } catch (e) {
      set({ error: String((e as Error).message) });
    } finally {
      set({ busy: false });
    }
  },
  analyze: async () => {
    const m = get().model;
    if (!m) return;
    set({ busy: true, error: null });
    try {
      const r = await api.analyze(m);
      const want = baseLoad(get().loadSel);
      const loadSel = r.cases[want] || m.combinations.some((c) => c.id === want) ? want : m.load_cases[0]?.id;
      set({ results: r, resultsStale: false, loadSel, trace: null, pdelta: null, log: [...get().log, "— Analysis —", ...r.log, ...r.warnings.map((w) => `[${w.level.toUpperCase()}] ${w.case ? w.case + ": " : ""}${w.message}`)],
        mode: get().mode === "model" || get().mode === "loads" ? "loadpath" : get().mode, bottomTab: r.warnings.length ? "warnings" : get().bottomTab });
      const n = r.warnings.filter((w) => w.level !== "info").length;
      if (!r.ok) get().notify("bad", tr("โครงสร้างไม่เสถียรหรือแรงไม่สมดุล ผลชุดนี้ใช้ไม่ได้", "The structure is unstable or not in equilibrium: do not use these results"), { label: tr("ดูสาเหตุ", "See why"), run: () => set({ bottomTab: "warnings", bottomOpen: true }) });
      else if (n) get().notify("warn", tr(`วิเคราะห์เสร็จ มีคำเตือน ${n} ข้อ`, `Analysis done, ${n} warning${n > 1 ? "s" : ""}`), { label: tr("ดูคำเตือน", "See them"), run: () => set({ bottomTab: "warnings", bottomOpen: true }) });
      else get().notify("ok", tr("วิเคราะห์เสร็จ แรงสมดุลทุกกรณี", "Analysis done, every load case is in equilibrium"));
    } catch (e) {
      const msg = String((e as Error).message);
      set({ error: msg, log: [...get().log, `[ERROR] Analysis failed: ${msg}`], bottomTab: "log", bottomOpen: true });
    } finally {
      set({ busy: false });
    }
  },
  runCheckAll: async () => {
    const m = get().model;
    if (!m || get().checkBusy) return;
    set({ checkBusy: true, check: null, checkError: null, bottomTab: "check", bottomOpen: true });
    try {
      const { results, ...check } = await checkAll(m, get().steelCode || undefined, get().rcOptions, get().deflSettings);
      if (get().model !== m) { set({ checkError: tr("โมเดลเปลี่ยนระหว่างตรวจ ให้ตรวจใหม่", "The model changed during the check: run it again.") }); return; }
      const want = baseLoad(get().loadSel);
      set({ check, checkBusy: false, results, resultsStale: false, pdelta: null, trace: null, loadSel: results.cases[want] || m.combinations.some((c) => c.id === want) ? want : m.load_cases[0]?.id,
        log: [...get().log, "— Check of every part —", ...check.rows.map((r) => `${r.label}: ${r.status === "ok" ? "pass" : r.status === "fail" ? `${r.n_fail} of ${r.n} over the limit` : `not covered (${r.not_covered[0] ?? ""})`}${r.max_util != null ? `, max ${r.max_util.toFixed(2)}` : ""}`), ...check.errors.map((e) => `[ERROR] ${e}`)] });
      // the next step, with every member in the colour of its ratio; someone who is making documents stays there
      const worst = check.rows.filter((r) => r.part === "steel" || r.action === "rc").sort((a, b) => (b.max_util ?? 0) - (a.max_util ?? 0))[0];
      if (results.ok && get().step !== "docs") {
        set({ step: "design", mode: "design", view: "3d", designTab: worst?.part === "steel" || !worst ? "steel" : "rc" });
        await (worst ? worst.part === "steel" ? get().runSteel() : get().runRc() : undefined);
      }
    } catch (e) {
      const msg = String((e as Error).message);
      set({ checkError: msg, log: [...get().log, `[ERROR] Check failed: ${msg}`] });
    } finally {
      set({ checkBusy: false });
    }
  },
  addLoad: (l) => get().editModel((m) => { m.loads.push(l); }),
  runBuckling: async (nSeg, nModes) => {
    const m = get().model;
    if (!m) return;
    const load = baseLoad(get().loadSel);
    set({ stabBusy: true, stabError: null });
    try {
      const r = await api.buckling(m, load, nModes, nSeg);
      set({ buckling: r, bucklingMode: 0, log: [...get().log, `— Buckling (${load}) —`, r.modes.length
        ? `Elastic critical load factors: ${r.modes.map((x) => x.factor.toFixed(3)).join(", ")} (${r.ndof} DOF, ${r.time_ms.toFixed(0)} ms)`
        : "No buckling mode found (no compression)."] });
    } catch (e) {
      const msg = String((e as Error).message);
      set({ stabError: msg, log: [...get().log, `[ERROR] Buckling failed: ${msg}`] });
    } finally {
      set({ stabBusy: false });
    }
  },
  runSteel: async () => {
    const m = get().model;
    if (!m) return;
    set({ steelBusy: true, steelError: null, mode: "design", designTab: "steel" });
    try {
      const r = await api.steelDesign(m, get().steelCode || undefined);
      const s = r.summary;
      set({ steel: r, log: [...get().log, `— Steel design (${r.code_name}) —`,
        `${s.n_checked} members checked for ${r.combinations.join(", ")}: ${s.ok} OK, ${s.fail} over 1.0, ${s.not_covered} not covered${s.skipped ? `, ${s.skipped} not steel` : ""}.${s.max_util != null ? ` Max utilisation ${s.max_util.toFixed(2)}.` : ""}`] });
    } catch (e) {
      const msg = String((e as Error).message);
      set({ steelError: msg, log: [...get().log, `[ERROR] Steel design failed: ${msg}`] });
    } finally {
      set({ steelBusy: false });
    }
  },
  redesign: async () => {
    const tab = get().designTab;
    await get().analyze();
    if (get().error) return;
    if (tab === "rc") await get().runRc(); else if (tab === "defl") await get().runDefl(); else await get().runSteel();
  },
  runRc: async () => {
    const m = get().model;
    if (!m) return;
    set({ rcBusy: true, rcError: null, mode: "design", designTab: "rc" });
    try {
      const r = await api.rcDesign(m, get().rcOptions);
      const s = r.summary;
      set({ rc: r, log: [...get().log, `— RC design (${r.code_name}) —`,
        `${s.n_checked} members designed for ${r.combinations.join(", ")}: ${s.ok} OK, ${s.fail} over 1.0, ${s.not_covered} not covered${s.skipped ? `, ${s.skipped} not concrete` : ""}.${s.max_util != null ? ` Max utilisation ${s.max_util.toFixed(2)}.` : ""}`] });
    } catch (e) {
      const msg = String((e as Error).message);
      set({ rcError: msg, log: [...get().log, `[ERROR] RC design failed: ${msg}`] });
    } finally {
      set({ rcBusy: false });
    }
  },
  runDefl: async () => {
    const m = get().model;
    if (!m) return;
    set({ deflBusy: true, deflError: null, mode: "design", designTab: "defl" });
    try {
      const { limits, wind_factor } = get().deflSettings;
      const r = await api.deflection(m, limits, wind_factor);
      const s = r.summary;
      set({ defl: r, log: [...get().log, "— Deflection and drift check —",
        `${s.n} spans, trusses and storeys checked for ${r.combinations.map((c) => c.id).join(", ")}: ${s.ok} within the limit, ${s.fail} over.${s.max_util != null ? ` Max deflection / limit ${s.max_util.toFixed(2)}.` : ""}`] });
    } catch (e) {
      const msg = String((e as Error).message);
      set({ deflError: msg, log: [...get().log, `[ERROR] Deflection check failed: ${msg}`] });
    } finally {
      set({ deflBusy: false });
    }
  },
  saveProject: () => {
    const { model, log } = get();
    if (!model) return;
    const name = `${safeName(model.name)}.sproj`;
    download(name, projectFile(model, projectSettings(get())));
    set({ log: [...log, `Project saved as ${name} (model and settings; results are recalculated after opening).`] });
    get().notify("ok", tr(`บันทึกเป็นไฟล์ ${name} ในโฟลเดอร์ดาวน์โหลดแล้ว`, `Saved as ${name} in your downloads folder`));
  },
  openProject: (text, fileName) => {
    try {
      const { model, settings, savedAt } = readProjectFile(text);
      get().setModel(model);
      set({
        history: [], future: [], isolated: null, maxLevel: null, mode: "model", view: "3d", step: "model", loadSel: model.load_cases[0]?.id ?? "DL", error: null,
        ...(settings.units ? { units: settings.units } : {}),
        ...(settings.steelCode != null ? { steelCode: settings.steelCode } : {}),
        ...(settings.rcOptions ? { rcOptions: settings.rcOptions } : {}),
        deflSettings: settings.deflection ?? { limits: {}, wind_factor: null },
        boqSettings: settings.boq ?? { allowance: 0, currency: "THB", prices: {}, concrete_price: null },
        barSettings: settings.barList ?? {},
        reportInfo: { engineer: "", project: "", ...settings.report },
        log: [...get().log, `Opened ${fileName}: "${model.name}", ${model.elements.length} members, ${model.nodes.length} nodes${savedAt ? ` (saved ${new Date(savedAt).toLocaleString()})` : ""}. Run the analysis to calculate results.`],
      });
    } catch (e) {
      set({ error: `Could not open ${fileName}: ${(e as Error).message}` });
    }
  },
  runPDelta: async () => {
    const m = get().model;
    if (!m) return;
    const load = baseLoad(get().loadSel);
    if (!get().results || get().resultsStale) await get().analyze();
    if (!get().results) return;
    set({ stabBusy: true, stabError: null, mode: "stability", loadSel: load });
    try {
      const r = await api.pdelta(m, load);
      const results = get().results!;
      set({ pdelta: r, results: { ...results, cases: { ...results.cases, [pdeltaId(load)]: { ...r.result, case: pdeltaId(load) } } },
        log: [...get().log, `— P-Delta (${load}) —`, `${r.converged ? "Converged" : "NOT converged"} in ${r.iterations} iterations; max displacement × ${r.amplification.toFixed(3)} vs linear.`,
          ...r.warnings.filter((w) => w.level !== "info").map((w) => `[${w.level.toUpperCase()}] ${w.message}`)] });
    } catch (e) {
      const msg = String((e as Error).message);
      set({ stabError: msg, log: [...get().log, `[ERROR] P-Delta failed: ${msg}`] });
    } finally {
      set({ stabBusy: false });
    }
  },
}));

// the step follows the mode, whatever sets it; the folded panels are remembered
useStore.subscribe((s, p) => {
  if (s.mode !== p.mode || s.view !== p.view) {
    const step = s.view === "dashboard" ? "results" : s.view === "typical" ? "design" : STEP_OF[s.mode];
    if (s.step === p.step && s.step !== step) useStore.setState({ step });
  }
  if (s.leftOpen !== p.leftOpen || s.rightOpen !== p.rightOpen) {
    try { localStorage.setItem("panel.left", s.leftOpen ? "1" : "0"); localStorage.setItem("panel.right", s.rightOpen ? "1" : "0"); } catch { /* storage unavailable */ }
  }
});

/** Unit formatter bound to the selected display system. */
export const useU = () => U(useStore((s) => s.units));

/** Colours of the 3D view and of drawn shapes for the selected theme. */
export const useScene = () => { useStore((s) => s.theme); return scene(); };
