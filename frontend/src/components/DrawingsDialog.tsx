import { useState } from "react";
import { api, type DrawingPart, type DrawingsRequest } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import type { ReportInfo } from "../lib/types";
import { tp, tr, type Pair } from "../lib/lang";
import { useStore } from "../store";
import { Icon, type IconName } from "./icons";
import { ErrorBox } from "./tools/kit";
import { Spinner } from "./ui";

const PARTS: [DrawingPart, IconName, Pair, Pair][] = [
  ["foundation", "foundation", ["แปลนฐานรากและผังเสาเข็ม", "Foundation plan"], ["ตำแหน่งฐาน เสาตอม่อ และเข็ม", "with the pile positions"]],
  ["framing", "building", ["แปลนคาน พื้น หลังคา", "Framing plans"], ["ทุกชั้นและหลังคา", "every level and the roof"]],
  ["elevations", "front", ["รูปด้านตามแนวเสา", "Frame elevations"], ["ทุกแนวกริด", "on the grid lines"]],
  ["members", "rc", ["ตารางเหล็กคานและเสา", "Beam and column schedules"], ["รูปตัด รูปขยาย ขอ และระยะทาบ", "bar elevations, hooks and laps"]],
  ["details", "detail", ["แบบขยายฐานราก พื้น บันได ผนัง", "Footing, slab, stair and wall details"], ["พร้อมเหล็กเสริม", "with their bars"]],
  ["steel", "truss", ["งานเหล็กรูปพรรณ", "Structural steel"], ["หน้าตัด รายการชิ้น โครงถัก แผ่นฐาน", "sections, piece list, trusses, base plates"]],
];
type Key = Exclude<keyof ReportInfo, "lang" | "style" | "sheets">;
const FIELDS: [Key, Pair][] = [
  ["project", ["โครงการ", "Project"]], ["owner", ["เจ้าของ", "Owner"]], ["location", ["สถานที่", "Location"]], ["office", ["สำนักงาน", "Office"]],
  ["engineer", ["วิศวกรผู้ออกแบบ", "Design engineer"]], ["license", ["เลขทะเบียน กว.", "Licence number"]], ["drawn", ["เขียนแบบ", "Drawn"]], ["checked", ["ตรวจ", "Checked"]],
  ["approved", ["อนุมัติ", "Approved"]], ["revision", ["แก้ไขครั้งที่", "Revision"]],
];

/** A3 drawing set: title block fields, parts and issue status. The server analyses and designs the model again for it. */
export function DrawingsDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model!;
  const [info, setInfo] = useState<ReportInfo>({ ...s.reportInfo });
  const [title, setTitle] = useState(model.name);
  const [inc, setInc] = useState<Record<DrawingPart, boolean>>({ foundation: true, framing: true, elevations: true, members: true, details: true, steel: true });
  const [status, setStatus] = useState<DrawingsRequest["status"]>("preliminary");
  const [lang, setLang] = useState<"en" | "th">(info.lang ?? "th");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    s.set({ reportInfo: info });
    try {
      const now = new Date();
      const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
      const pdf = await api.drawings({
        model, rc_options: s.rcOptions, steel_code: s.steelCode || undefined, include: inc, status, lang,
        info: { title, date, ...Object.fromEntries(FIELDS.map(([k]) => [k, info[k] ?? ""])) },
      });
      download(`${safeName(title)}-drawings.pdf`, pdf);
      s.set({ log: [...useStore.getState().log, `Structural drawings created (${(pdf.size / 1024).toFixed(0)} kB). The server re-ran the analysis and the designs for them.`] });
      onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const label = "block text-ink-300";
  return (
    <>
      <label className={`${label} mb-2`}>{tr("ชื่อชุดแบบ", "Title of the set")}<input className="input mt-0.5" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <div className="grid grid-cols-2 gap-2 mb-3">
        {FIELDS.map(([k, l]) => (
          <label key={k} className={label}>{tp(l)}
            <input className="input mt-0.5" value={info[k] ?? ""} placeholder={k === "project" ? title : ""} onChange={(e) => setInfo({ ...info, [k]: e.target.value })} />
          </label>
        ))}
        <label className={label}>{tr("สถานะของแบบ", "Issue status")}
          <select className="input mt-0.5" value={status} onChange={(e) => setStatus(e.target.value as DrawingsRequest["status"])}>
            <option value="preliminary">{tr("แบบร่าง ห้ามใช้ก่อสร้าง", "Preliminary, not for construction")}</option><option value="approval">{tr("เพื่อขออนุมัติ", "Issued for approval")}</option>
            <option value="construction">{tr("เพื่อก่อสร้าง", "Issued for construction")}</option>
          </select>
        </label>
        <label className={label}>{tr("ภาษาในแบบ", "Language of the notes")}
          <select className="input mt-0.5" value={lang} onChange={(e) => setLang(e.target.value as "en" | "th")}><option value="th">ไทย</option><option value="en">English</option></select>
        </label>
      </div>
      <div className="mb-1 text-[11.5px] text-ink-400">{tr("ช่องที่เว้นว่างจะว่างบนแบบ ไว้เขียนมือได้", "Fields left empty stay blank on the sheets, to fill in by hand.")}</div>
      <div className="mb-1.5 mt-3 text-[13px] font-semibold text-ink-100">{tr("แผ่นที่จะเขียน", "Sheets to draw")}</div>
      <div className="mb-3 grid grid-cols-2 gap-1.5">
        {PARTS.map(([k, icon, name, sub]) => (
          <button key={k} type="button" role="checkbox" aria-checked={inc[k]} onClick={() => setInc({ ...inc, [k]: !inc[k] })} className={`flex items-center gap-2.5 rounded-md px-2.5 py-2 text-left leading-tight ${inc[k] ? "bg-ink-800 text-ink-100" : "text-ink-400 hover:bg-ink-800/60"}`}>
            <span className={`grid h-4 w-4 shrink-0 place-items-center rounded border ${inc[k] ? "border-accent bg-accent text-ink-950" : "border-ink-500"}`}>{inc[k] && <Icon name="check" size={13} weight={2.6} />}</span>
            <Icon name={icon} size={24} weight={1.4} /><span><b className="font-semibold">{tp(name)}</b><span className="block text-[11.5px] text-ink-400">{tp(sub)}</span></span>
          </button>
        ))}
      </div>
      <div className="mb-3 flex items-start gap-2 rounded-md bg-amber-500/10 px-3 py-2 leading-snug text-amber-200"><Icon name="alert" size={17} className="mt-px" /><span>
        {tr("ส่วนที่ไม่ผ่านการตรวจหรือยังไม่มีผลออกแบบจะเขียนด้วยสีแดงและรวมไว้ในแผ่น S-01 และทั้งชุดจะยังเป็นแบบร่างไม่ว่าเลือกสถานะใด ความยาวฝัง ขอ และระยะทาบคำนวณให้ เหล็กปลอกต้านแผ่นดินไหวและข้อต่อคาน-เสาออกแบบและเขียนให้เมื่อระบบรับแผ่นดินไหวหรือระดับที่เลือกในหน้าเหล็กแผ่นดินไหวกำหนดไว้ ส่วนจุดหยุดเหล็ก แผ่นประกับโครงถัก รอยเชื่อม และจุดต่อความยาว ไม่ได้ออกแบบจึงไม่ได้เขียน แผ่นฐานและจุดต่อโครงถักกับเสาเขียนตามขนาดที่ใส่ในหน้าต่างจุดต่อเท่านั้น วิศวกรผู้รับผิดชอบต้องตรวจแบบก่อนใช้",
          "Parts that fail a check or have no design are drawn in red and listed on sheet S-01, and the set then stays PRELIMINARY whatever status is chosen. Development, hook and lap lengths are calculated. Seismic hoops and joints are designed and drawn when the seismic system, or the level chosen under Seismic bars, asks for them. Bar cut-offs, truss gussets, welds and splices are not designed and not drawn; base plates and truss-to-column joints only with the sizes entered in the connections window. The responsible engineer has to check the drawings before use.")}
      </span></div>
      {err && <ErrorBox>{err}</ErrorBox>}
      <div className="dialog-foot justify-end">
        <button className="btn" onClick={onDone}>{tr("ยกเลิก", "Cancel")}</button>
        <button className="btn-primary" disabled={busy || !Object.values(inc).some(Boolean)} onClick={run}>{busy ? <span className="flex items-center gap-2"><Spinner />{tr("กำลังเขียนแบบ", "Drawing")}</span> : tr("สร้างแบบ PDF", "Create the PDF")}</button>
      </div>
    </>
  );
}
