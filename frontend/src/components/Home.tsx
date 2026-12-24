/** First screen: go on with the last work, or choose what to make. The form of the choice opens in the left panel. */
import { useState } from "react";
import { command, pickProject, runCommand } from "../lib/commands";
import { tp, tr, type Pair } from "../lib/lang";
import { defaultStandard, hideStart, rememberStandard, startHidden, type Standard } from "../lib/workflow";
import { useStore, type StructType } from "../store";
import { STRUCTURES } from "./forms";
import { Icon } from "./icons";
import { Lang, Logo, Theme } from "./TopBar";

/** Pictures of the models with their first sizes, taken from the 3D view of the program (scripts/pictures.mjs). */
const PICTURES = import.meta.glob<string>("../assets/models/*.webp", { eager: true, query: "?url", import: "default" });
const picture = (t: StructType, theme: string) => PICTURES[`../assets/models/${t}-${theme}.webp`];

const ABOUT: Record<StructType, Pair> = {
  house: ["เสา คาน พื้น บันได ระเบียง หลังคาเหล็ก วาดผังแต่ละชั้นได้", "Frame, slabs, stairs, balconies and steel roof, with a plan for each storey"],
  building: ["หอพัก อาคารพาณิชย์ สำนักงาน ใส่ผนังรับแรงเฉือนได้", "Flats, shops, offices, with shear walls if needed"],
  warehouse: ["โครงถักหรือพอร์ทัลเฟรม หลายช่วง พร้อมค้ำยัน", "Trusses or portal frames, several spans, with bracing"],
  truss2d: ["12 แบบ ตรวจเหล็กทุกท่อน", "12 shapes, with a check of every member"],
  space_truss: ["หลังคาช่วงกว้าง โครงสองชั้นบนเสา", "Double-layer grid on columns for wide roofs"],
  lattice_roof: ["โครงตาข่ายท่อเหล็กชั้นเดียว", "Single-layer lattice of steel tubes"],
  blank: ["ลากเส้นเป็นเสา คาน พื้น ผนัง บนกริดของคุณเอง", "Draw columns, beams, slabs and walls on your own grid"],
};
const TOOLS = ["purlin", "retaining", "crane", "solar"] as const;

export function Home({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const [std, setStd] = useState<Standard>(defaultStandard());
  const [hide, setHide] = useState(startHidden());
  const make = (t: StructType) => { rememberStandard(std); s.set({ leftTab: "generate", leftOpen: true }); s.startGenerator(t); onDone(); };
  const r = s.recovery, off = !s.backendOk;
  const row = "flex items-center gap-3 rounded-lg border border-ink-700 bg-ink-900 px-3 py-2.5 text-left transition-colors hover:border-accent hover:bg-ink-850 disabled:opacity-40";
  return (
    <div role="dialog" aria-label={tr("เริ่มงาน", "Start")} className="fixed inset-0 z-[90] flex flex-col overflow-y-auto bg-ink-950 text-ink-200">
      <header className="flex h-[54px] shrink-0 items-center gap-3 border-b border-ink-800 bg-ink-900 px-4">
        <Logo />
        <span className="flex-1" />
        <Lang /><Theme />
        <button type="button" className="btn flex items-center gap-1.5 !px-3 !py-1.5" onClick={onDone}>{s.model ? tr("ไปที่โมเดลที่เปิดอยู่", "Go to the open model") : tr("ปิด", "Close")}<Icon name="right" size={14} /></button>
      </header>
      <main className="mx-auto w-full max-w-[1180px] flex-1 px-6 pb-8 pt-7">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <h1 className="text-[27px] font-semibold leading-tight text-ink-100">{tr("วันนี้จะออกแบบอะไร", "What are you designing today?")}</h1>
          <label className="flex items-center gap-2 text-[13px] text-ink-300">{tr("ใช้มาตรฐาน", "Standard")}
            <select className="input !w-auto !py-1.5" value={std} onChange={(e) => { const v = e.target.value as Standard; setStd(v); rememberStandard(v); }}>
              <option value="TH">{tr("ไทย (วสท. กฎกระทรวง มยผ.)", "Thai (EIT, Ministerial Reg., DPT)")}</option><option value="EN1990">Eurocode EN 1990</option><option value="ASCE7">ASCE 7 LRFD</option>
            </select>
          </label>
        </div>
        {r && (
          <button type="button" className="mb-4 flex w-full items-center gap-3 rounded-lg bg-accent px-4 py-3 text-left text-ink-950 hover:brightness-110" onClick={() => { s.openProject(r.text, tr("งานที่บันทึกอัตโนมัติ", "Autosaved work")); onDone(); }}>
            <Icon name="clock" size={24} mono />
            <span className="flex-1 leading-snug"><b className="block text-[15px] font-semibold">{tr("ทำงานล่าสุดต่อ", "Go on with your last work")}: {r.name}</b>
              <span className="text-[12.5px]">{tr(`${r.members} ชิ้นส่วน บันทึกอัตโนมัติเมื่อ`, `${r.members} members, saved automatically`)} {new Date(r.savedAt).toLocaleString(tr("th-TH", "en-GB"), { dateStyle: "medium", timeStyle: "short" })}</span></span>
            <Icon name="right" size={20} />
          </button>
        )}
        <div className="grid grid-cols-4 gap-3 max-[900px]:grid-cols-2">
          {STRUCTURES.map((t) => (
            <button key={t.id} type="button" data-structure={t.id} disabled={off} onClick={() => make(t.id)} className="group flex flex-col overflow-hidden rounded-lg border border-ink-700 bg-ink-900 text-left transition-colors hover:border-accent disabled:opacity-40">
              <span className="viewport-bg block h-[132px] w-full overflow-hidden">
                {picture(t.id, s.theme) && <img src={picture(t.id, s.theme)} alt="" className="h-full w-full object-contain p-1.5 transition-transform duration-300 group-hover:scale-[1.05]" />}
              </span>
              <span className="block px-3 pb-3 pt-2.5"><span className="flex items-center gap-2 text-[15px] font-semibold text-ink-100"><Icon name={t.icon} size={20} />{tp(t.name)}</span>
                <span className="mt-0.5 block text-[12.5px] leading-snug text-ink-300">{tp(ABOUT[t.id])}</span></span>
            </button>
          ))}
          <div className="flex flex-col gap-2">
            <button type="button" className={`${row} flex-1`} onClick={pickProject}><Icon name="open" size={26} weight={1.4} /><span className="leading-snug"><b className="block text-[14px] font-semibold text-ink-100">{tr("เปิดงานเดิม", "Open a project")}</b><span className="text-[12px] text-ink-400">{tr("ไฟล์ .sproj ที่บันทึกไว้", "A saved .sproj file")}</span></span></button>
            <button type="button" className={`${row} flex-1`} disabled={off} onClick={() => s.set({ dialog: "dxf" })}><Icon name="dxf" size={26} weight={1.4} /><span className="leading-snug"><b className="block text-[14px] font-semibold text-ink-100">{tr("นำเข้าเส้นจาก DXF", "Import lines from DXF")}</b><span className="text-[12px] text-ink-400">{tr("เส้นในแบบ CAD เป็นโครงสร้าง", "CAD lines become members")}</span></span></button>
          </div>
        </div>
        <h2 className="mb-2 mt-7 text-[16px] font-semibold text-ink-100">{tr("ออกแบบชิ้นเดียว ไม่ต้องสร้างโมเดล", "One part only, without a model")}</h2>
        <div className="grid grid-cols-4 gap-3 max-[900px]:grid-cols-2">
          {TOOLS.map((id) => {
            const c = command(id), why = c.off?.(s);
            return (
              <button key={id} type="button" disabled={off || !!why} title={why ? tp(why) : undefined} className={row} onClick={() => runCommand(c)}>
                <Icon name={c.icon} size={28} weight={1.4} /><span className="leading-snug"><b className="block text-[14px] font-semibold text-ink-100">{tp(c.label)}</b><span className="block text-[12px] text-ink-400">{c.hint && tp(c.hint)}</span></span>
              </button>
            );
          })}
        </div>
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-ink-800 pt-3 text-[12.5px] text-ink-400">
          <span>{tr("ขนาดเริ่มต้นของทุกแบบเป็นค่าตั้งต้น ยังไม่ใช่ค่าที่ออกแบบแล้ว", "The first sizes of every template are starting values, not a design")}</span>
          <label className="flex cursor-pointer items-center gap-2 text-ink-300"><input type="checkbox" className="accent-sky-400" checked={hide} onChange={(e) => { setHide(e.target.checked); hideStart(e.target.checked); }} />{tr("ไม่ต้องแสดงหน้านี้ตอนเปิดโปรแกรม", "Do not show this at start")}</label>
        </div>
        {s.backendOk === false && <div className="mt-3 flex items-center gap-2 rounded-lg bg-red-500/10 px-3 py-2 text-[13px] text-red-300"><Icon name="alert" />{tr("ต่อกับตัวคำนวณไม่ได้ เปิด run.bat (Windows) หรือ run.sh ใหม่ แล้วโหลดหน้านี้อีกครั้ง", "The solver does not answer. Start run.bat (Windows) or run.sh again, then reload this page")}</div>}
      </main>
    </div>
  );
}
