import { useRef, useState, type ReactNode } from "react";
import { defaultStandard, hideStart, rememberStandard, startHidden, type Standard } from "../lib/workflow";
import { useStore, type StructType } from "../store";

const MODELS: [StructType, string, string, string][] = [
  ["blank", "วาดเอง", "Draw it yourself", "ลากเส้นในภาพ 3 มิติ เส้นกลายเป็นเสา คาน ค้ำยัน หรือโครงถัก สี่เหลี่ยมกลายเป็นพื้นหรือผนัง ตามวัสดุและขนาดที่เลือก"],
  ["house", "บ้านพักอาศัย", "House", "คาน เสา พื้น บันได ระเบียง หลังคาโครงเหล็ก วาดผังแต่ละชั้นได้"],
  ["building", "อาคาร คสล. หลายชั้น", "Multi-storey RC building", "หอพัก อาคารพาณิชย์ สำนักงาน มีผนังรับแรงเฉือนได้"],
  ["warehouse", "โกดัง โรงงาน โครงเหล็ก", "Steel warehouse", "โครงถักหรือพอร์ทัลเฟรม หลายช่วง มีค้ำยันหลังคาและผนัง"],
  ["truss2d", "โครงถักเดี่ยว", "Planar truss", "12 แบบ พร้อมเช็กหน้าตัดเหล็ก"],
];
type Tool = "purlin" | "wall" | "crane" | "solar";
const TOOLS: [Tool, string, string, boolean][] = [
  ["purlin", "แปเหล็กตัวซี", "เลือกขนาดและระยะแปจากช่วงเสาและแรงลม", false],
  ["wall", "กำแพงกันดิน คสล.", "เสถียรภาพ แรงดันดิน และเหล็กเสริม", false],
  ["crane", "คานรางเครน", "ออกแบบคานราง และใส่แรงเครนลงโมเดลโกดัง", false],
  ["solar", "ติดโซลาร์บนหลังคาเดิม", "เทียบโครงสร้างก่อนและหลังติดแผง ใช้กับโมเดลที่เปิดอยู่", true],
];

function Card({ title, sub, text, onClick, disabled }: { title: string; sub?: string; text: ReactNode; onClick: () => void; disabled?: boolean }) {
  return (
    <button disabled={disabled} onClick={onClick}
      className="text-left rounded-md border border-ink-700 bg-ink-850 p-2.5 hover:border-accent hover:bg-ink-800 disabled:opacity-40 transition-colors">
      <div className="text-[13px] font-semibold text-ink-200">{title}</div>
      {sub && <div className="text-[11px] text-accent">{sub}</div>}
      <div className="text-[11px] text-ink-400 mt-1 leading-snug">{text}</div>
    </button>
  );
}

/** First screen: pick the job. The generator form on the left opens with the same sizes as the model that is made. */
export function StartDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const file = useRef<HTMLInputElement>(null);
  const [std, setStd] = useState<Standard>(defaultStandard());
  const [hide, setHide] = useState(startHidden());
  const make = (t: StructType) => { rememberStandard(std); s.startGenerator(t); onDone(); };
  const r = s.recovery;
  return (
    <div>
      {r && (
        <div className="mb-3 flex items-center gap-3 rounded-md border border-sky-500/40 bg-sky-500/10 px-3 py-2">
          <div className="flex-1 text-sky-200">มีงานที่บันทึกอัตโนมัติไว้: <b>{r.name}</b> ({r.members} ชิ้นส่วน, {new Date(r.savedAt).toLocaleString("th-TH")})</div>
          <button className="btn-primary" onClick={() => { s.openProject(r.text, "งานที่บันทึกอัตโนมัติ (autosave)"); onDone(); }}>เปิดงานล่าสุดต่อ</button>
        </div>
      )}
      <div className="flex items-end justify-between mb-1.5">
        <div className="panel-title">เริ่มโมเดลใหม่ / New model</div>
        <label className="flex items-center gap-2 text-ink-400">มาตรฐาน
          <select className="input !w-56" value={std} onChange={(e) => { const v = e.target.value as Standard; setStd(v); rememberStandard(v); }}>
            <option value="TH">ไทย (วสท. / กฎกระทรวง)</option><option value="EN1990">Eurocode EN 1990</option><option value="ASCE7">ASCE 7 LRFD</option>
          </select>
        </label>
      </div>
      <div className="grid grid-cols-5 gap-2 mb-3">
        {MODELS.map(([t, th, en, text]) => <Card key={t} title={th} sub={en} text={text} onClick={() => make(t)} disabled={!s.backendOk} />)}
      </div>
      <div className="panel-title mb-1.5">เครื่องมือเฉพาะเรื่อง ไม่ต้องสร้างโมเดล / Quick tools</div>
      <div className="grid grid-cols-4 gap-2 mb-3">
        {TOOLS.map(([k, title, text, needs]) => <Card key={k} title={title} text={text} disabled={!s.backendOk || (needs && !s.model)} onClick={() => s.set({ dialog: k })} />)}
      </div>
      <div className="panel-title mb-1.5">เปิดงานเดิม / Open</div>
      <div className="flex gap-2 mb-3">
        <button className="btn" onClick={() => file.current?.click()}>เปิดโปรเจกต์ (.sproj, .json)…</button>
        <button className="btn" onClick={() => s.set({ dialog: "dxf" })}>นำเข้าเส้นจาก DXF…</button>
        <input ref={file} type="file" accept=".sproj,.json" className="hidden" onChange={async (e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          s.openProject(await f.text(), f.name); onDone();
        }} />
      </div>
      <div className="rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-ink-300 leading-relaxed">
        <b className="text-ink-200">ลำดับการทำงาน</b> สร้างโมเดลและปรับขนาดที่แถบซ้าย หรือวาดเพิ่มด้วยแถบเครื่องมือเหนือภาพ 3 มิติ จากนั้นเติมแรงลมและแรงแผ่นดินไหวที่เมนู Loads กดปุ่ม <b>CHECK ALL</b> (F6) เพื่อตรวจทุกส่วนในครั้งเดียว
        แก้ส่วนที่ไม่ผ่าน แล้วทำรายการคำนวณ แบบ A3 และ BOQ ที่เมนู Export ขนาดเริ่มต้นทุกตัวเป็นค่าตั้งต้น ไม่ใช่ค่าที่ออกแบบแล้ว
      </div>
      <div className="flex items-center justify-between mt-3">
        <label className="flex items-center gap-2 text-ink-400"><input type="checkbox" className="accent-sky-400" checked={hide} onChange={(e) => { setHide(e.target.checked); hideStart(e.target.checked); }} />ไม่ต้องแสดงหน้านี้ตอนเปิดโปรแกรม (เปิดได้ที่เมนู File)</label>
        <button className="btn" onClick={onDone}>ปิด</button>
      </div>
    </div>
  );
}
