import { useState } from "react";
import { api, type DrawingPart, type DrawingsRequest } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import type { ReportInfo } from "../lib/types";
import { useStore } from "../store";

const PARTS: [DrawingPart, string][] = [
  ["foundation", "Foundation plan and pile positions (แปลนฐานราก ผังเสาเข็ม)"],
  ["framing", "Framing plan of every level and roof (แปลนคาน พื้น หลังคา)"],
  ["elevations", "Frame elevations on the grid lines (รูปด้านตามแนวเสา)"],
  ["members", "Beam and column schedules, bar elevations, hooks and laps (ตารางเหล็กคาน เสา)"],
  ["details", "Footing, slab, stair and wall details (แบบขยายฐานราก พื้น บันได ผนัง)"],
  ["steel", "Steel sections, piece list, trusses, base plates (งานเหล็กรูปพรรณ)"],
];
type Key = Exclude<keyof ReportInfo, "lang" | "style" | "sheets">;
const FIELDS: [Key, string][] = [
  ["project", "Project (โครงการ)"], ["owner", "Owner (เจ้าของ)"], ["location", "Location (สถานที่)"], ["office", "Office (สำนักงาน)"],
  ["engineer", "Design engineer (วิศวกรผู้ออกแบบ)"], ["license", "Licence no. (กว.)"], ["drawn", "Drawn (เขียนแบบ)"], ["checked", "Checked (ตรวจ)"],
  ["approved", "Approved (อนุมัติ)"], ["revision", "Revision (แก้ไขครั้งที่)"],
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
  const label = "block text-ink-400";
  return (
    <>
      <p className="text-ink-400 mb-3">
        Plans, elevations, schedules and details drawn to scale from the model, with the bars of the current design. Title block fields left
        empty stay blank on the sheets, to fill in by hand.
      </p>
      <label className={`${label} mb-2`}>Title of the set<input className="input mt-0.5" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <div className="grid grid-cols-2 gap-2 mb-3">
        {FIELDS.map(([k, l]) => (
          <label key={k} className={label}>{l}
            <input className="input mt-0.5" value={info[k] ?? ""} placeholder={k === "project" ? title : ""} onChange={(e) => setInfo({ ...info, [k]: e.target.value })} />
          </label>
        ))}
        <label className={label}>Issue status
          <select className="input mt-0.5" value={status} onChange={(e) => setStatus(e.target.value as DrawingsRequest["status"])}>
            <option value="preliminary">Preliminary, not for construction</option><option value="approval">Issued for approval</option>
            <option value="construction">Issued for construction</option>
          </select>
        </label>
        <label className={label}>Language of the notes
          <select className="input mt-0.5" value={lang} onChange={(e) => setLang(e.target.value as "en" | "th")}><option value="th">ไทย</option><option value="en">English</option></select>
        </label>
      </div>
      <div className="mb-3 space-y-1">
        {PARTS.map(([k, l]) => (
          <label key={k} className="flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={inc[k]} onChange={(e) => setInc({ ...inc, [k]: e.target.checked })} />{l}</label>
        ))}
      </div>
      <div className="mb-3 rounded border border-amber-500/30 bg-amber-500/10 p-2 text-amber-200">
        Parts that fail a check or have no design are drawn in red and listed on sheet S-01, and the set then stays PRELIMINARY whatever status is
        chosen. Development, hook and lap lengths are calculated. Seismic hoops and joints are designed and drawn
        when the seismic system or the level under Reinforcement, Seismic details, asks for them. Bar cut-offs, truss gussets, welds and splices are not designed and not drawn; base plates and truss-to-column joints only with the sizes entered under Analyze → Connections. The
        responsible engineer has to check the drawings before use.
      </div>
      {err && <div className="mb-3 rounded border border-red-500/40 bg-red-500/10 p-2 text-red-200">{err}</div>}
      <div className="flex justify-end gap-2">
        <button className="btn" onClick={onDone}>Cancel</button>
        <button className="btn-primary" disabled={busy || !Object.values(inc).some(Boolean)} onClick={run}>{busy ? "Drawing…" : "Create PDF"}</button>
      </div>
    </>
  );
}
