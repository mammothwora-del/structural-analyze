/** Left panel: what is needed for the step that is open. */
import { useState } from "react";
import { command, openTable, runCommand } from "../lib/commands";
import { combinedResult } from "../lib/combine";
import { tr } from "../lib/lang";
import { lowWind, raiseWind } from "../lib/regulation";
import { shownName, todoText } from "../lib/names";
import type { Step } from "../lib/steps";
import type { Model } from "../lib/types";
import { pdeltaId, useScene, useStore, useU } from "../store";
import { DesignPanel } from "./DesignPanel";
import { Generator } from "./forms";
import { Icon, type IconName } from "./icons";
import { Parts, Sections } from "./ModelParts";
import { StabilityPanel } from "./StabilityPanel";
import { FoldedEdge, Group, PanelHead, Segments, Switch } from "./ui";

export function LeftPanel() {
  const s = useStore();
  const { step, leftOpen, leftTab, model, mode, set } = s;
  const head: Record<Step, [IconName, string]> = {
    model: ["building", tr("สร้างและจัดการโมเดล", "Make and manage the model")],
    loads: ["loads", tr("น้ำหนักและแรง", "Loads")],
    results: mode === "stability" ? ["buckling", tr("เสถียรภาพ", "Stability")] : ["deform", tr("ผลวิเคราะห์", "Analysis results")],
    design: ["checkall", tr("ออกแบบและตรวจ", "Design and checks")],
    docs: ["report", tr("เตรียมเอกสาร", "Get the documents ready")],
  };
  const [icon, title] = head[step];
  return (
    <>
      {!leftOpen && <FoldedEdge side="left" icon={icon} title={title} />}
      {/* the form of the generator stays mounted: it keeps the sizes that were typed, and the start screen runs it */}
      <aside aria-label={title} className={`${leftOpen ? "flex" : "hidden"} w-[292px] max-[1300px]:w-[270px] shrink-0 flex-col border-r border-ink-800 bg-ink-900`}>
        <PanelHead icon={icon} title={title} side="left" />
        {step === "model" && (
          <div className="px-3 pt-2.5">
            <Segments label={tr("แผงโมเดล", "Model panel")} value={leftTab} onChange={(v) => set({ leftTab: v })}
              options={[["generate", tr("แบบสำเร็จ", "Templates")], ["parts", tr("ชิ้นส่วน", "Parts")], ["sections", tr("หน้าตัด", "Sections")]]} />
          </div>
        )}
        <div className={`min-h-0 flex-1 overflow-y-auto px-3 pt-3 ${step === "model" && leftTab === "generate" ? "" : "hidden"}`}><Generator /></div>
        {!(step === "model" && leftTab === "generate") && (
          <div key={step + leftTab + (mode === "stability")} className="min-h-0 flex-1 overflow-y-auto px-3 pb-3 pt-3">
            {!model ? <div className="text-[12.5px] text-ink-400">{tr("ยังไม่มีโมเดล เริ่มที่ขั้น 1", "No model yet. Start with step 1")}</div>
              : step === "model" ? (leftTab === "parts" ? <Parts /> : <Sections />)
                : step === "loads" ? <LoadsStep model={model} />
                  : step === "results" ? (mode === "stability" ? <StabilityPanel /> : <ResultsStep model={model} />)
                    : step === "design" ? <DesignPanel model={model} /> : <DocsStep model={model} />}
          </div>
        )}
      </aside>
    </>
  );
}

/* ------------------------------------------------------------------ choice of the load that is shown */
const CASE_ICON: Record<string, IconName> = { dead: "dead", sdl: "dead", live: "live", wind: "wind", seismic: "seismic", roof: "warehouse" };
const caseIcon = (type?: string, id = ""): IconName => CASE_ICON[(type ?? "").toLowerCase()] ?? (/^W/.test(id) ? "wind" : /^E/.test(id) ? "seismic" : /^(L|R)/.test(id) ? "live" : "dead");

/** Case or combination shown in the 3D view, as a list to click. */
function LoadList({ model }: { model: Model }) {
  const { loadSel, set, results, resultsStale, pdelta } = useStore();
  const u = useU(), live = results && !resultsStale ? results : null;
  const Row = ({ id, name, icon, right }: { id: string; name: string; icon: IconName; right?: string }) => (
    <button type="button" aria-pressed={loadSel === id} title={name} onClick={() => set({ loadSel: id })}
      className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[12.5px] ${loadSel === id ? "bg-accent text-ink-950" : "text-ink-200 hover:bg-ink-800"}`}>
      <Icon name={icon} size={18} mono={loadSel === id} />
      <span className="min-w-0 flex-1 leading-tight"><b className="font-semibold">{id}</b><span className={`block truncate text-[11.5px] ${loadSel === id ? "" : "text-ink-400"}`}>{name}</span></span>
      {right && <span className="num shrink-0 text-[11.5px]">{right}</span>}
    </button>
  );
  return (
    <>
      <Group id="loads.cases" icon="loads" title={tr("กรณีน้ำหนัก", "Load cases")} tag={<span className="num text-[12px] text-ink-500">{model.load_cases.length}</span>} className="-mt-3 border-t-0">
        <div className="space-y-0.5">
          {model.load_cases.map((c) => {
            const a = live?.cases[c.id]?.equilibrium.applied, big = a && (Math.abs(a[2]) >= Math.hypot(a[0], a[1]) ? a[2] : Math.hypot(a[0], a[1]));
            return <Row key={c.id} id={c.id} name={shownName(c.name)} icon={caseIcon(c.type, c.id)} right={big != null ? u.w("force", Math.abs(big), 0) : undefined} />;
          })}
        </div>
      </Group>
      <Group id="loads.combos" icon="combo" title={tr("ชุดรวมน้ำหนัก", "Combinations")} tag={<span className="num text-[12px] text-ink-500">{model.combinations.length}</span>}>
        <div className="space-y-0.5">
          {model.combinations.map((c) => <Row key={c.id} id={c.id} name={shownName(c.name)} icon="combo" />)}
          {pdelta && <Row id={pdeltaId(pdelta.load)} name={tr("ผลอันดับสอง P-Delta", "Second-order result (P-Delta)")} icon="buckling" />}
        </div>
      </Group>
    </>
  );
}

/* ------------------------------------------------------------------ step 2 */
/** A Thai model from before the wind factor 1.6 of the Ministerial Regulation B.E. 2566: say so and raise it on request. */
function LowWind({ model }: { model: Model }) {
  const { editModel } = useStore();
  const low = lowWind(model);
  if (!low.length) return null;
  return (
    <div className="mt-2 rounded-md bg-amber-500/10 px-3 py-2 text-[12px] leading-snug text-amber-200">
      <p>{tr(`ตัวคูณแรงลมของ ${low.length} ชุดรวมต่ำกว่า 1.6 ที่กฎกระทรวง พ.ศ. 2566 กำหนด`, `The wind factor of ${low.length} combination${low.length > 1 ? "s is" : " is"} under the 1.6 of the Ministerial Regulation B.E. 2566`)}</p>
      <button className="btn mt-2 w-full" onClick={() => editModel(raiseWind)}>{tr("ปรับตัวคูณแรงลมเป็น 1.6", "Raise the wind factor to 1.6")}</button>
    </div>
  );
}

function LoadsStep({ model }: { model: Model }) {
  const { loadSel, showLabels, animate, set } = useStore();
  const sc = useScene();
  const combo = model.combinations.find((c) => c.id === loadSel);
  const cases = combo ? Object.entries(combo.factors) : [[loadSel, 1] as [string, number]];
  const items = (id: string) => model.loads.filter((l) => l.case === id).length;
  return (
    <>
      <div className="mb-3 rounded-md bg-ink-800/70 px-3 py-2 text-[12px] leading-snug text-ink-300">
        <div className="mb-1 text-[13px] font-semibold text-ink-100">{tr("กำลังแสดง", "Shown now")}: {loadSel}</div>
        {cases.map(([id, f]) => {
          const lc = model.load_cases.find((c) => c.id === id);
          return <div key={id} className="flex justify-between gap-2"><span><b className="num font-semibold text-ink-100">{f} × {id}</b> {shownName(lc?.name)}</span><span className="num shrink-0 text-ink-400">{lc?.self_weight && tr("น้ำหนักตัวเอง + ", "self-weight + ")}{tr(`${items(id)} รายการ`, `${items(id)} items`)}</span></div>;
        })}
        <div className="mt-2 grid grid-cols-3 gap-1 border-t border-ink-700 pt-2 text-[11.5px]">
          {([[sc.loadArea, tr("ลงพื้น", "on slabs")], [sc.loadLine, tr("ลงคาน", "on members")], [sc.loadNodal, tr("ลงจุด", "at points")]] as const).map(([c, l]) => <span key={l} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} />{l}</span>)}
        </div>
      </div>
      <div className="mb-2 -mx-1.5">
        <Switch on={showLabels} onChange={(v) => set({ showLabels: v })}><Icon name="labels" size={16} />{tr("แสดงตัวเลขบนลูกศร", "Show the numbers")}</Switch>
        <Switch on={animate} onChange={(v) => set({ animate: v })}><Icon name="play" size={16} />{tr("ลูกศรเคลื่อนไหว", "Moving arrows")}</Switch>
      </div>
      <LowWind model={model} />
      <div className="pt-3"><LoadList model={model} /></div>
      <button className="btn mt-1 w-full" onClick={() => openTable("combos")}>{tr("แก้ตัวคูณในตาราง", "Edit the factors in a table")}</button>
    </>
  );
}

/* ------------------------------------------------------------------ step 3 */
function ResultsStep({ model }: { model: Model }) {
  const { results, resultsStale, loadSel, set } = useStore();
  const u = useU();
  const res = results && !resultsStale ? combinedResult(model, results, loadSel) : null;
  const bad = results?.warnings.filter((w) => w.level !== "info") ?? [];
  const top = (f: (id: string) => number) => {
    let best = { id: "", v: -1 };
    for (const e of model.elements) { if (!res?.elements[e.id]) continue; const v = f(e.id); if (v > best.v) best = { id: e.id, v }; }
    return best;
  };
  const abs = (a: number[]) => Math.max(...a.map(Math.abs));
  const rows = res && model.elements.length ? ([
    ["deform", tr("โก่งตัวมากสุด", "Largest movement"), "disp", top((id) => Math.max(...res.elements[id].disp.map((d) => Math.hypot(d[0], d[1], d[2])))), () => set({ mode: "deformation" })],
    ["moment", tr("โมเมนต์มากสุด", "Largest moment"), "moment", top((id) => Math.max(abs(res.elements[id].My), abs(res.elements[id].Mz))), () => set({ mode: "forces", forceComp: "My" })],
    ["shear", tr("แรงเฉือนมากสุด", "Largest shear"), "force", top((id) => Math.max(abs(res.elements[id].Vy), abs(res.elements[id].Vz))), () => set({ mode: "forces", forceComp: "Vz" })],
    ["axial", tr("แรงตามแนวแกนมากสุด", "Largest axial force"), "force", top((id) => abs(res.elements[id].N)), () => set({ mode: "forces", forceComp: "N" })],
  ] as [IconName, string, "disp" | "moment" | "force", { id: string; v: number }, () => void][]) : [];
  return (
    <>
      {res && (
        <div className="mb-3">
          <div className="mb-1 flex items-center justify-between text-[13px] font-semibold text-ink-100">{tr(`ค่ามากสุดของ ${loadSel}`, `Largest values, ${loadSel}`)}<span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span></div>
          {rows.map(([icon, label, kind, b, go]) => (
            <button key={label} type="button" title={tr(`ไปที่ ${b.id}`, `Go to ${b.id}`)} onClick={() => { go(); set({ selection: { kind: "element", id: b.id }, multi: [] }); }}
              className="flex w-full items-center gap-2 rounded-md px-1.5 py-1.5 text-left text-[12.5px] text-ink-300 hover:bg-ink-800">
              <Icon name={icon} size={19} /><span className="min-w-0 flex-1 leading-tight">{label}<span className="block truncate text-[11.5px] text-ink-500">{b.id}</span></span><b className="num font-semibold text-ink-100">{u.w(kind, b.v)}</b>
            </button>
          ))}
          <div className={`mt-2 flex items-start gap-2 rounded-md px-2.5 py-2 text-[12px] leading-snug ${res.equilibrium.ok ? "bg-emerald-500/10 text-emerald-300" : "bg-red-500/10 text-red-300"}`}>
            <Icon name={res.equilibrium.ok ? "check" : "alert"} size={16} className="mt-px" />
            <span>{res.equilibrium.ok ? tr("แรงที่ใส่กับแรงที่ฐานสมดุลกัน", "Applied loads and support reactions are in equilibrium") : tr("แรงไม่สมดุล ผลนี้ใช้ไม่ได้", "Not in equilibrium: do not use this result")}</span>
          </div>
          {bad.length > 0 && <button className="mt-1.5 flex w-full items-start gap-2 rounded-md bg-amber-500/10 px-2.5 py-2 text-left text-[12px] leading-snug text-amber-300 hover:bg-amber-500/20" onClick={() => set({ bottomTab: "warnings", bottomOpen: true })}><Icon name="alert" size={16} className="mt-px" />{tr(`มีคำเตือน ${bad.length} ข้อ ดูรายละเอียด`, `${bad.length} warning${bad.length > 1 ? "s" : ""}: see them`)}</button>}
        </div>
      )}
      <div className="pt-3"><LoadList model={model} /></div>
    </>
  );
}

/* ------------------------------------------------------------------ step 5 */
type Tone = "ok" | "warn" | "bad" | "todo";
const TONE: Record<Tone, [IconName, string]> = { ok: ["check", "text-emerald-300"], warn: ["alert", "text-amber-300"], bad: ["alert", "text-red-300"], todo: ["circle", "text-ink-500"] };

function DocsStep({ model }: { model: Model }) {
  const s = useStore();
  const { reportInfo: info, set, results, resultsStale, check, checkBusy } = s;
  const [more, setMore] = useState(false);
  const field = (k: "project" | "engineer" | "owner" | "location" | "license", label: string) => (
    <label className="mb-2 block text-[12px] text-ink-300">{label}<input className="input mt-0.5" value={info[k] ?? ""} onChange={(e) => set({ reportInfo: { ...info, [k]: e.target.value } })} /></label>
  );
  const todo = (k: "wind" | "seismic") => { const t = check?.todo.find((x) => x.key === k); return t && todoText(t); };
  const list: [Tone, string, string | undefined, (() => void) | null][] = [
    results && !resultsStale ? (results.ok ? ["ok", tr("วิเคราะห์แล้ว แรงสมดุล", "Analyzed, in equilibrium"), undefined, null] : ["bad", tr("โครงสร้างไม่เสถียร", "The structure is unstable"), undefined, () => set({ bottomTab: "warnings", bottomOpen: true })])
      : ["todo", resultsStale ? tr("โมเดลเปลี่ยน ต้องวิเคราะห์ใหม่", "The model changed: analyse it again") : tr("ยังไม่ได้วิเคราะห์", "Not analysed yet"), undefined, () => runCommand(command("analyze"))],
    !check ? ["todo", checkBusy ? tr("กำลังตรวจทุกส่วน", "Checking every part") : tr("ยังไม่ได้ตรวจทั้งหมด", "Check all has not been run"), undefined, () => runCommand(command("checkall"))]
      : check.counts.fail ? ["bad", tr(`ไม่ผ่าน ${check.counts.fail} ส่วน`, `${check.counts.fail} part${check.counts.fail > 1 ? "s" : ""} over the limit`), undefined, () => set({ bottomTab: "check", bottomOpen: true })]
        : ["ok", tr("ส่วนที่ตรวจแล้วผ่าน", "The checked parts pass"), undefined, () => set({ bottomTab: "check", bottomOpen: true })],
    ...(check?.counts.not_covered ? [["warn", tr(`ยังไม่ครอบคลุม ${check.counts.not_covered} ส่วน ต้องตรวจเอง`, `${check.counts.not_covered} part${check.counts.not_covered > 1 ? "s" : ""} not covered: check by hand`), undefined, () => set({ bottomTab: "check", bottomOpen: true })] as [Tone, string, undefined, () => void]] : []),
    ...(todo("wind") ? [["warn", tr("แรงลมยังไม่ได้คิดตาม มยผ. 1311", "Wind is not from DPT 1311"), todo("wind"), () => set({ dialog: "wind" })] as [Tone, string, string | undefined, () => void]] : []),
    ...(todo("seismic") ? [["warn", tr("แผ่นดินไหวยังไม่ได้คิดตาม มยผ. 1301", "Seismic is not from DPT 1301"), todo("seismic"), () => set({ dialog: "seismic" })] as [Tone, string, string | undefined, () => void]] : []),
    info.project ? ["ok", tr("ใส่ชื่อโครงการแล้ว", "Project name filled in"), undefined, null] : ["todo", tr("ยังไม่ได้ใส่ชื่อโครงการ", "Project name is empty"), undefined, null],
  ];
  return (
    <>
      <div className="mb-1 text-[13px] font-semibold text-ink-100">{tr("ก่อนออกเอกสาร", "Before you print")}</div>
      <div className="mb-3">
        {list.map(([tone, text, tip, go]) => {
          const [icon, color] = TONE[tone], body = <><Icon name={icon} size={17} className={color} /><span className="flex-1">{text}</span>{go && <Icon name="right" size={14} className="text-ink-500" />}</>;
          const cls = "flex w-full items-center gap-2 border-t border-ink-800 px-1 py-2 text-left text-[12.5px] leading-snug text-ink-200 first:border-t-0";
          return go ? <button key={text} type="button" title={tip} className={`${cls} hover:bg-ink-800`} onClick={go}>{body}</button> : <div key={text} className={cls}>{body}</div>;
        })}
      </div>
      <div className="mb-1.5 border-t border-ink-800 pt-3 text-[13px] font-semibold text-ink-100">{tr("ข้อมูลบนหัวเอกสาร", "Title of the documents")}</div>
      {field("project", tr("ชื่อโครงการ", "Project"))}
      {field("engineer", tr("วิศวกรผู้ออกแบบ", "Engineer"))}
      {more ? <>{field("license", tr("เลขทะเบียน กว.", "Licence number"))}{field("owner", tr("เจ้าของงาน", "Owner"))}{field("location", tr("สถานที่ก่อสร้าง", "Location"))}</>
        : <button className="text-[12.5px] font-medium text-accent hover:underline" onClick={() => setMore(true)}>{tr("เลขทะเบียน เจ้าของ สถานที่", "Licence, owner, location")}</button>}
      <div className="mt-3 border-t border-ink-800 pt-3 text-[11.5px] leading-snug text-ink-400">{tr(`เลือกเอกสารที่แถบเครื่องมือด้านบน ใช้กับโมเดล "${shownName(model.name)}" ผลจากโปรแกรมต้องให้วิศวกรผู้รับผิดชอบตรวจก่อนใช้งาน`, `Pick a document in the tools above. It is made from the model "${shownName(model.name)}". The engineer in charge must review the results before they are used`)}</div>
    </>
  );
}
