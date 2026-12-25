import { useEffect, useRef, useState, type ReactNode } from "react";
import { BarListDialog } from "./BarListDialog";
import { BoqDialog } from "./BoqDialog";
import { ColumnLoadsDialog } from "./ColumnLoadsDialog";
import { ConnectionsDialog } from "./ConnectionsDialog";
import { DrawingsDialog } from "./DrawingsDialog";
import { RebarDialog } from "./RebarDialog";
import { Home } from "./Home";
import { WindDialog } from "./WindDialog";
import { CraneTool } from "./tools/CraneTool";
import { PurlinTool } from "./tools/PurlinTool";
import { SeismicDialog } from "./tools/SeismicDialog";
import { SolarTool } from "./tools/SolarTool";
import { WallTool } from "./tools/WallTool";
import { api, type DxfOptions } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import { tp, tr, type Pair } from "../lib/lang";
import { shownName } from "../lib/names";
import { useStore } from "../store";
import { CODE_OPTIONS } from "./DesignPanel";
import { Icon, type IconName } from "./icons";
import { Segments, Spinner } from "./ui";

/** Window over the program: icon and name, one line on what it is for, the way out at the right. */
function Modal({ icon, title, sub, onClose, children, size = "s" }: { icon: IconName; title: string; sub?: string; onClose: () => void; children: ReactNode; size?: "s" | "m" | "l" }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/55" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} tabIndex={-1} role="dialog" aria-modal aria-label={title} className={`${{ s: "w-[520px]", m: "w-[720px]", l: "w-[980px]" }[size]} flex max-h-[92vh] max-w-[95vw] flex-col rounded-lg border border-ink-700 bg-ink-900 text-[12.5px] text-ink-200 shadow-2xl focus:outline-none`}>
        <div className="flex items-start gap-3 border-b border-ink-800 px-5 pb-3 pt-3.5">
          <Icon name={icon} size={28} weight={1.4} className="mt-0.5 text-ink-200" />
          <div className="min-w-0 flex-1">
            <div className="text-[16px] font-semibold leading-snug text-ink-100">{title}</div>
            {sub && <div className="text-[12.5px] leading-snug text-ink-400">{sub}</div>}
          </div>
          <button type="button" className="-mr-1.5 rounded p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100" onClick={onClose} aria-label={tr("ปิด", "Close")} title={tr("ปิด (Esc)", "Close (Esc)")}><Icon name="close" size={16} /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </div>
  );
}

const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <label className="block text-ink-300">{label}<div className="mt-0.5">{children}</div></label>
);
const Tick = ({ on, onChange, children, disabled }: { on: boolean; onChange: (v: boolean) => void; children: ReactNode; disabled?: boolean }) => (
  <label className={`flex items-start gap-2 ${disabled ? "opacity-60" : "cursor-pointer"}`}><input type="checkbox" className="mt-[3px] accent-sky-400" disabled={disabled} checked={on} onChange={(e) => onChange(e.target.checked)} /><span>{children}</span></label>
);
const Fail = ({ children }: { children: ReactNode }) => <div className="mb-3 flex items-start gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-red-200"><Icon name="alert" size={17} className="mt-px" /><span>{children}</span></div>;

export function FileDialogs() {
  const dialog = useStore((s) => s.dialog);
  const close = () => useStore.setState({ dialog: null });
  const W: Partial<Record<NonNullable<typeof dialog>, [IconName, string, string, "s" | "m" | "l", ReactNode]>> = {
    dxf: ["dxf", tr("นำเข้าโครงจากไฟล์ DXF", "Import a DXF wireframe"), tr("เส้นทุกเส้นในไฟล์จะกลายเป็นชิ้นส่วน", "Every line in the file becomes a member"), "s", <DxfDialog onDone={close} />],
    report: ["report", tr("รายการคำนวณ", "Calculation report"), tr("โปรแกรมคำนวณใหม่จากโมเดลปัจจุบันทุกครั้งที่ออกเอกสาร", "Worked out again from the current model each time it is made"), "m", <ReportDialog onDone={close} />],
    drawings: ["drawing", tr("แบบโครงสร้าง A3", "Structural drawings, A3"), tr("ผังฐานราก ผังคาน รูปด้าน และแบบขยาย เป็น PDF ชุดเดียว", "Foundation plan, framing plans, elevations and details in one PDF"), "m", <DrawingsDialog onDone={close} />],
    boq: ["boq", tr("ปริมาณและราคา (BOQ)", "Quantities and cost (BOQ)"), tr("ถอดปริมาณคอนกรีต เหล็กเสริม ไม้แบบ และเหล็กรูปพรรณจากโมเดล", "Concrete, bars, formwork and steel taken off the model"), "m", <BoqDialog onDone={close} />],
    barlist: ["barlist", tr("รายการตัดเหล็กเส้น (Bar cut list)", "Bar cut list"), tr("เหล็กเสริมทุกเส้นของงาน คสล. พร้อมรูปดัด ความยาวตัด และแผนตัดที่เหลือเศษน้อย", "Every bar of the concrete work with its shape and cut length, and a cutting plan with little waste"), "l", <BarListDialog onDone={close} />],
    columnloads: ["foundation", tr("ตารางน้ำหนักลงฐานราก", "Loads on the foundations"), tr("แรงที่โคนเสาและผนังแต่ละจุด พร้อมจำนวนเสาเข็ม", "Load at the foot of every column and wall, with the number of piles"), "l", <ColumnLoadsDialog onDone={close} />],
    wind: ["wind", tr("แรงลม มยผ. 1311-50", "Wind loads, DPT 1311-50"), tr("อาคารเตี้ย วิธีอย่างง่าย", "Low-rise buildings, simplified method"), "m", <WindDialog onDone={close} />],
    seismic: ["seismic", tr("แรงแผ่นดินไหว มยผ. 1301/1302-61", "Seismic loads, DPT 1301/1302-61"), tr("แรงสถิตเทียบเท่า และข้อกำหนดของระบบรับแรง", "Equivalent static forces and the rules of the lateral system"), "m", <SeismicDialog onDone={close} />],
    connections: ["joint", tr("จุดต่อ แผ่นฐาน และเสาเข็ม", "Connections, base plates and piles"), tr("แผ่นฐานเสา สลักยึด จุดต่อโครงถักกับเสา และแรงลงเข็ม", "Base plates with J-bolts, truss-to-column joints and the load on the piles"), "m", <ConnectionsDialog onDone={close} />],
    rebar: ["rc", tr("เหล็กเสริม คสล.", "Reinforcement"), tr("ฐานราก พื้น บันได ผนัง และรายละเอียดต้านแผ่นดินไหว", "Footings, slabs, stairs, walls and seismic details"), "l", <RebarDialog onDone={close} />],
    purlin: ["purlin", tr("ออกแบบแป เหล็กตัวซี", "Purlin design, lip channel"), tr("เครื่องมือแยก ไม่ต้องมีโมเดล", "Separate tool: no model needed"), "l", <PurlinTool onDone={close} />],
    wall: ["retaining", tr("กำแพงกันดิน คสล.", "RC cantilever retaining wall"), tr("เครื่องมือแยก ไม่ต้องมีโมเดล", "Separate tool: no model needed"), "l", <WallTool onDone={close} />],
    solar: ["solar", tr("ติดโซลาร์บนหลังคาเดิม", "Solar panels on an existing roof"), tr("ตรวจโมเดลที่เปิดอยู่ ก่อนและหลังมีแผง", "Checks the open model before and after the panels"), "l", <SolarTool onDone={close} />],
    crane: ["crane", tr("เครนโรงงาน: คานรางและแรงลงเสา", "Overhead crane: runway beam and column loads"), tr("เครื่องมือแยก ไม่ต้องมีโมเดล", "Separate tool: no model needed"), "l", <CraneTool onDone={close} />],
  };
  if (dialog === "start") return <Home onDone={close} />;
  const w = dialog && W[dialog];
  return w ? <Modal key={dialog} icon={w[0]} title={w[1]} sub={w[2]} size={w[3]} onClose={close}>{w[4]}</Modal> : null;
}

function DxfDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const [file, setFile] = useState<File | null>(null);
  const [opt, setOpt] = useState<Omit<DxfOptions, "name" | "tol"> & { tolMm: number }>({
    units: "auto", material: "steel", support: "fixed", standard: s.model?.settings.standard ?? "EN1990", tolMm: 5, connect_crossings: true,
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    if (!file) return;
    setBusy(true); setErr(null);
    try {
      const text = await file.text();
      const { tolMm, ...rest } = opt;
      const m = await api.importDxf(text, { ...rest, tol: Math.max(tolMm, 0.1) / 1000, name: file.name.replace(/\.dxf$/i, "") });
      s.setModel(m);
      s.set({ history: [], isolated: null, maxLevel: null, mode: "model", step: "model", view: "3d", loadSel: m.load_cases[0]?.id ?? "DL",
        log: [...useStore.getState().log, `— DXF import (${file.name}) —`, ...(m.notes ?? [])] });
      s.notify("ok", tr(`นำเข้า ${file.name} แล้ว: ${m.elements.length} ชิ้นส่วน ตรวจหน้าตัด ฐานรองรับ และใส่น้ำหนักก่อนวิเคราะห์`, `Imported ${file.name}: ${m.elements.length} members. Set the sections, supports and loads before the analysis`));
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const set = (k: string, v: string | number | boolean) => setOpt({ ...opt, [k]: v });
  return (
    <>
      <p className="mb-3 leading-relaxed text-ink-300">
        {tr("อ่านเส้น LINE และ POLYLINE ในไฟล์ DXF แบบ ASCII ให้วาดโครงเป็น 3 มิติ (หรือรูปด้านในระนาบ X-Z) โดยแกน Z ชี้ขึ้น ชื่อเลเยอร์ที่มีคำว่า COL, BEAM, BRAC หรือ TRUSS ใช้กำหนดชนิด ถ้าไม่มี เส้นตั้งเป็นเสา เส้นราบเป็นคาน เส้นเอียงเป็นค้ำยันปลายหมุน",
          "Reads the LINE and POLYLINE entities of an ASCII DXF. Draw the frame in 3D (or as an elevation in the X-Z plane) with Z up. Layer names containing COL, BEAM, BRAC or TRUSS set the member type; otherwise vertical lines become columns, horizontal lines beams and inclined lines pinned braces.")}
      </p>
      <label className="mb-3 flex cursor-pointer items-center gap-3 rounded-md border border-dashed border-ink-600 p-2.5 hover:border-ink-500 focus-within:border-accent">
        <input type="file" accept=".dxf" className="sr-only" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <span className="btn flex shrink-0 items-center gap-2"><Icon name="open" size={17} />{tr("เลือกไฟล์ DXF", "Choose a DXF file")}</span>
        <span className={`truncate ${file ? "font-semibold text-ink-100" : "text-ink-400"}`}>{file ? file.name : tr("ยังไม่ได้เลือก", "None chosen yet")}</span>
      </label>
      <div className="mb-3 grid grid-cols-2 gap-2.5">
        <Field label={tr("หน่วยในแบบ", "Drawing units")}>
          <select className="input" value={opt.units} onChange={(e) => set("units", e.target.value)}>
            {[["auto", tr("ตามไฟล์ ($INSUNITS)", "From the file ($INSUNITS)")], ["mm", "mm"], ["cm", "cm"], ["dm", "dm"], ["m", "m"], ["in", "inch"], ["ft", "foot"], ["yd", "yard"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label={tr("ปลายเส้นห่างกันไม่เกินนี้ถือว่าต่อกัน (mm)", "Merge tolerance (mm)")}><input className="input num" type="number" min="0.1" step="1" value={opt.tolMm} onChange={(e) => set("tolMm", +e.target.value)} /></Field>
        <Field label={tr("วัสดุ", "Material")}>
          <select className="input" value={opt.material} onChange={(e) => set("material", e.target.value)}><option value="steel">{tr("เหล็กรูปพรรณ", "Steel")}</option><option value="concrete">{tr("คอนกรีตเสริมเหล็ก", "Reinforced concrete")}</option></select>
        </Field>
        <Field label={tr("ฐานรองรับที่จุดต่ำสุด", "Supports at the lowest nodes")}>
          <select className="input" value={opt.support} onChange={(e) => set("support", e.target.value)}><option value="fixed">{tr("ยึดแน่น", "Fixed")}</option><option value="pinned">{tr("หมุนได้", "Pinned")}</option></select>
        </Field>
        <Field label={tr("มาตรฐานออกแบบ", "Design standard")}>
          <select className="input" value={opt.standard} onChange={(e) => set("standard", e.target.value)}>
            <option value="TH">{tr("ไทย (มยผ. / วสท.)", "Thai (DPT / EIT)")}</option><option value="EN1990">Eurocode (EN 1990)</option><option value="ASCE7">ASCE 7</option>
          </select>
        </Field>
      </div>
      <div className="mb-3"><Tick on={opt.connect_crossings !== false} onChange={(v) => set("connect_crossings", v)}>{tr("ต่อเส้นที่ตัดกันใน 3 มิติให้เป็นจุดต่อ (คานที่เขียนยาวผ่านแนวเสา ค้ำยันกากบาท) เส้นที่ซ้อนกันแค่ในภาพ 2 มิติจะไม่ต่อ ส่วนเส้นที่มีปลายเส้นอื่นมาชนจะถูกแบ่งเสมอ",
        "Connect members that cross in 3D (beams drawn through grid lines, X-bracing). Lines that only cross in a 2D view stay apart. A member is always split where another member ends on it.")}</Tick></div>
      <div className="mb-3 flex items-start gap-2 rounded-md bg-amber-500/10 px-3 py-2 leading-snug text-amber-200"><Icon name="alert" size={17} className="mt-px" /><span>{tr("หลังนำเข้า หน้าตัดและฐานรองรับเป็นค่าสมมติ และมีแค่น้ำหนักตัวเอง ต้องกำหนดหน้าตัด ฐาน และน้ำหนักจริงก่อนใช้ผล โมเดลที่เปิดอยู่จะถูกแทนที่ ให้บันทึกก่อนถ้ายังต้องใช้",
        "ASSUMED after the import: the sections and supports, with self-weight as the only load. Give the real sections, supports and loads before using any result. The open model is replaced: save it first if you need it.")}</span></div>
      {err && <Fail>{err}</Fail>}
      <div className="dialog-foot justify-end">
        <button className="btn" onClick={onDone}>{tr("ยกเลิก", "Cancel")}</button>
        <button className="btn-primary flex items-center gap-2" disabled={!file || busy} onClick={run}>{busy && <Spinner />}{busy ? tr("กำลังนำเข้า", "Importing") : tr("นำเข้า", "Import")}</button>
      </div>
    </>
  );
}

const PARTS: [string, IconName, Pair, boolean][] = [
  ["model", "section", ["โมเดล: วัสดุ หน้าตัด ฐานรองรับ", "Model: materials, sections, supports"], true],
  ["loads", "loads", ["กรณีน้ำหนักและชุดรวม", "Load cases and combinations"], true],
  ["analysis", "reaction", ["ผลวิเคราะห์: สมดุล แรงลงฐาน ค่าสูงสุด", "Analysis: equilibrium, reactions, extreme forces"], true],
  ["members", "table", ["แรงสูงสุดของแต่ละชิ้น (ตาราง)", "Force envelope of every member (table)"], true],
  ["steel", "section", ["ออกแบบชิ้นส่วนเหล็ก", "Steel member design"], true],
  ["rc", "rc", ["ออกแบบคานและเสา คสล.", "RC beam and column design"], true],
  ["footings", "footing", ["ฐานราก คสล. พร้อมแบบขยาย", "RC footings with details"], true],
  ["slabs", "slab", ["พื้น คสล. พร้อมแบบขยาย", "RC slabs with details"], true],
  ["stairs", "stair", ["บันได คสล. พร้อมแบบขยาย", "RC stairs with details"], true],
  ["walls", "wall", ["ผนัง คสล. และฐานรากใต้ผนัง", "RC walls and the footings under them"], true],
  ["ductile", "hoops", ["เหล็กต้านแผ่นดินไหว: เหล็กปลอก ข้อต่อ ผนัง (เมื่อระบบรับแรงกำหนด)", "Seismic details: hoops, joints, special walls (when the seismic system needs them)"], true],
  ["typical", "detail", ["แบบขยายเหล็กเสริมรวมทุกส่วน", "Typical details of all RC parts together"], true],
  ["deflection", "deflection", ["การแอ่นและการเซ", "Deflection and drift"], true],
  ["boq", "boq", ["ปริมาณและราคา (BOQ)", "Quantities and cost (BOQ)"], true],
  ["stability", "buckling", ["แรงวิกฤตการโก่งเดาะของโครง", "Elastic critical buckling"], false],
];

function ReportDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model!;
  const [inc, setInc] = useState<Record<string, boolean>>(Object.fromEntries(PARTS.map(([k, , , v]) => [k, v])));
  const [title, setTitle] = useState(model.name);
  const [info, setInfo] = useState({ ...s.reportInfo, lang: s.reportInfo.lang ?? (model.settings.standard === "TH" ? "th" as const : "en" as const) });
  const [image, setImage] = useState(s.view === "3d");
  const ulsCombos = model.combinations.filter((c) => !/sls|serv|characteristic|ths/i.test(`${c.id} ${c.name}`));
  const [stabLoad, setStabLoad] = useState(ulsCombos[0]?.id ?? model.load_cases[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sheet = info.style === "calcsheet";
  const run = async () => {
    setBusy(true); setErr(null);
    s.set({ reportInfo: info });
    if (sheet) {
      // open the tab now (inside the click) so pop-up blockers allow it, then fill it when the server answers
      const tab = window.open("", "_blank");
      if (tab) tab.document.write('<p style="font-family:sans-serif;padding:24px">กำลังคำนวณและจัดหน้ารายการคำนวณ…</p>');
      try {
        const doc = await api.calcSheet({
          model, steel_code: s.steelCode || undefined, rc_options: s.rcOptions, deflection: s.deflSettings, sheets: info.sheets ?? "governing",
          info: { title, project: info.project || title, owner: info.owner, location: info.location, engineer: info.engineer, license: info.license, revision: info.revision },
        });
        const url = URL.createObjectURL(new Blob([doc], { type: "text/html" }));
        if (tab) tab.location.href = url; else download(`${safeName(title)}-calc-sheet.html`, doc);
        s.set({ log: [...useStore.getState().log, `Calculation sheet (Thai) created${tab ? " in a new tab: use its Print button to save it as PDF" : " and downloaded as HTML (pop-up blocked)"}. The server re-ran the analysis and the designs for it.`] });
        onDone();
      } catch (e) {
        tab?.close();
        setErr((e as Error).message);
      } finally {
        setBusy(false);
      }
      return;
    }
    try {
      const canvas = image ? document.querySelector<HTMLCanvasElement>("main canvas") : null;
      const pdf = await api.report({
        model, include: inc, steel_code: s.steelCode || undefined, rc_options: s.rcOptions, stability_load: stabLoad || undefined,
        image: canvas ? canvas.toDataURL("image/png") : undefined, project: { title, project: info.project, engineer: info.engineer }, lang: info.lang,
        deflection: s.deflSettings, boq: s.boqSettings,
      });
      download(`${safeName(title)}-report${info.lang === "th" ? "-th" : ""}.pdf`, pdf);
      s.set({ log: [...useStore.getState().log, `PDF calculation report created (${(pdf.size / 1024).toFixed(0)} kB). The server re-ran the analysis${inc.steel || inc.rc ? " and the designs" : ""} for it.`] });
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const code = tp(CODE_OPTIONS.find(([k]) => k === s.steelCode)?.[1] ?? CODE_OPTIONS[0][1]);
  const extra: Record<string, string> = {
    steel: code, rc: `${s.rcOptions.main_grade} / ${s.rcOptions.tie_grade}, ${tr("ระยะหุ้ม", "cover")} ${(s.rcOptions.cover * 100).toFixed(1)} cm`,
    deflection: tr("เกณฑ์จากขั้นออกแบบ แท็บการแอ่น", "limits from the Deflection tab"), boq: tr("ราคาจากหน้าต่าง BOQ", "prices from the BOQ window"),
  };
  const text = (k: "project" | "engineer" | "owner" | "location" | "license" | "revision", label: string, hint?: string) => (
    <Field label={label}><input className="input" value={info[k] ?? ""} placeholder={hint} onChange={(e) => setInfo({ ...info, [k]: e.target.value })} /></Field>
  );
  return (
    <>
      <div className="mb-3"><Segments label={tr("รูปแบบเอกสาร", "Style of the document")} value={info.style ?? "pdf"} onChange={(k) => setInfo({ ...info, style: k })}
        options={[["pdf", <><Icon name="report" size={16} mono />{tr("รายงาน PDF", "PDF report")}</>], ["calcsheet", <><Icon name="table" size={16} mono />{tr("รายการคำนวณแบบไทย (ตาราง)", "Thai calculation sheet")}</>]]} /></div>
      <div className="mb-3.5 grid grid-cols-2 gap-2.5">
        <div className="col-span-2"><Field label={tr("ชื่อเอกสาร", "Title")}><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} /></Field></div>
        {text("project", tr("ชื่อโครงการ", "Project"), shownName(model.name))}{text("engineer", tr("วิศวกรผู้ออกแบบ", "Engineer"))}
        {sheet && <>{text("owner", tr("เจ้าของงาน", "Owner"))}{text("location", tr("สถานที่ก่อสร้าง", "Location"))}{text("license", tr("เลขทะเบียน กว.", "Licence number"))}{text("revision", tr("ครั้งที่แก้ไข", "Revision"), "R0")}</>}
        {!sheet && <div className="col-span-2">
          <div className="mb-0.5 text-ink-300">{tr("ภาษาในรายงาน", "Language of the report")}</div>
          <Segments small label={tr("ภาษาในรายงาน", "Language of the report")} value={info.lang ?? "th"} onChange={(k) => setInfo({ ...info, lang: k })} options={[["th", "ภาษาไทย"], ["en", "English"]]} />
          {info.lang === "th" && <div className="mt-1 text-[11.5px] text-ink-400">{tr("หัวข้อ ตาราง และชื่อข้อตรวจเป็นภาษาไทย ส่วนเลขข้อกำหนดและหมายเหตุการออกแบบยังเป็นภาษาอังกฤษ", "Headings, tables and check names in Thai. Clause numbers and the design notes stay in English.")}</div>}
        </div>}
      </div>
      {sheet ? (
        <div className="mb-3.5 space-y-2">
          <Tick on={(info.sheets ?? "governing") === "governing"} onChange={(v) => setInfo({ ...info, sheets: v ? "governing" : "none" })}>{tr("ใส่หน้าคำนวณของชิ้นที่วิกฤตที่สุดในแต่ละหน้าตัด", "Calculation pages for the critical member of every section")}</Tick>
          <p className="leading-relaxed text-ink-400">{tr("หน้าตารางแบบสเปรดชีต หน่วย กก. และ ซม.: ปก สารบัญ สรุปผล เกณฑ์ น้ำหนัก ชุดรวม แรงลงฐาน หน้าคำนวณชิ้นส่วน แบบขยาย การแอ่น และตารางหน้าตัด สีเหลือง = ค่าที่ใส่หรือสมมติ สีเขียว = จากการวิเคราะห์ สีดำ = คำนวณในหน้านั้น เอกสารเปิดในแท็บใหม่ กดปุ่มพิมพ์แล้วเลือกบันทึกเป็น PDF (A4 เปิดกราฟิกพื้นหลัง)",
            "Spreadsheet-style pages in Thai, kg and cm: cover, contents, summary, criteria, loads, combinations, reactions, member sheets, typical details, deflection and the section table. Yellow = input or assumed, green = from the analysis, black = worked out on the page. It opens in a new tab: press its Print button and save it as PDF (A4, background graphics on).")}</p>
        </div>
      ) : (<>
      <div className="mb-1.5 flex items-center justify-between text-[13px] font-semibold text-ink-100">{tr("หัวข้อในรายงาน", "Contents")}
        <span className="flex gap-3 text-[12px] font-medium"><button type="button" className="text-accent hover:underline" onClick={() => setInc(Object.fromEntries(PARTS.map(([k]) => [k, true])))}>{tr("เลือกทั้งหมด", "All")}</button><button type="button" className="text-accent hover:underline" onClick={() => setInc(Object.fromEntries(PARTS.map(([k]) => [k, false])))}>{tr("ไม่เลือกเลย", "None")}</button></span></div>
      <div className="mb-3 grid grid-cols-2 gap-1">
        {PARTS.map(([k, icon, label]) => (
          <button key={k} type="button" role="checkbox" aria-checked={!!inc[k]} onClick={() => setInc({ ...inc, [k]: !inc[k] })} className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-left leading-tight ${inc[k] ? "bg-ink-800 text-ink-100" : "text-ink-400 hover:bg-ink-800/60"}`}>
            <span className={`grid h-4 w-4 shrink-0 place-items-center rounded border ${inc[k] ? "border-accent bg-accent text-ink-950" : "border-ink-500"}`}>{inc[k] && <Icon name="check" size={13} weight={2.6} />}</span>
            <Icon name={icon} size={19} /><span className="min-w-0">{tp(label)}{inc[k] && extra[k] && <span className="block truncate text-[11.5px] text-ink-400">{extra[k]}</span>}</span>
          </button>
        ))}
      </div>
      {inc.stability && <div className="mb-3"><Field label={tr("น้ำหนักที่ใช้หาแรงวิกฤต", "Buckling load")}>
        <select className="input" value={stabLoad} onChange={(e) => setStabLoad(e.target.value)}>
          {[...model.combinations, ...model.load_cases].map((c) => <option key={c.id} value={c.id}>{c.id} – {shownName(c.name)}</option>)}
        </select>
      </Field></div>}
      <Tick on={image} disabled={s.view !== "3d"} onChange={setImage}>{tr("ใส่ภาพ 3 มิติตามที่เห็นบนจอตอนนี้", "Picture of the 3D view as it is on the screen")}{s.view !== "3d" && tr(" (กลับไปหน้าภาพ 3 มิติก่อน)", " (go back to the 3D view first)")}</Tick>
      <p className="my-3 text-[12px] leading-relaxed text-ink-400">{tr("แต่ละส่วนมีป้ายบอกว่าเป็นค่าที่ใส่ ค่าสมมติ หรือค่าคำนวณ รายงานไม่ได้รับรองว่าโครงสร้างปลอดภัยหรือถูกต้องตามกฎหมาย มาตรฐานเหล็กและค่าของ คสล. ใช้ตามที่ตั้งไว้ในขั้นออกแบบ",
        "Each part is labelled INPUT, ASSUMED or CALCULATED. The report does not state that the structure is safe or code-compliant. The steel code and the RC options are the ones of the design step.")}</p>
      </>)}
      {err && <Fail>{err}</Fail>}
      <div className="dialog-foot justify-end">
        <button className="btn" onClick={onDone}>{tr("ยกเลิก", "Cancel")}</button>
        <button className="btn-primary flex items-center gap-2" disabled={busy} onClick={run}>{busy && <Spinner />}{busy ? (sheet ? tr("กำลังคำนวณ", "Calculating") : tr("กำลังคำนวณและจัดหน้า", "Calculating and writing the PDF")) : sheet ? tr("เปิดรายการคำนวณ", "Open the calculation sheet") : tr("สร้าง PDF", "Create the PDF")}</button>
      </div>
    </>
  );
}
