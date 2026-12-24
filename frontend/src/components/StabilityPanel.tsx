import { useState } from "react";
import { tr } from "../lib/lang";
import { baseLoad, pdeltaId, useStore, useU } from "../store";
import { Icon } from "./icons";
import { LoadSelect } from "./LoadSelect";
import { Spinner } from "./ui";

const Calc = () => <span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span>;

/** Linear buckling and P-Delta for the chosen load case or combination. */
export function StabilityPanel() {
  const s = useStore();
  const u = useU();
  const { model, buckling, pdelta, bucklingMode, stabBusy, stabError, set } = s;
  const [nSeg, setNSeg] = useState(4);
  const [nModes, setNModes] = useState(4);
  if (!model) return null;
  const load = baseLoad(s.loadSel);
  const isCombo = model.combinations.some((c) => c.id === load), factored = model.combinations.find((c) => Object.values(c.factors).some((f) => f > 1));
  const showPd = (m: "forces" | "deformation" | "stress") => set({ loadSel: pdeltaId(pdelta!.load), mode: m });

  return (
    <div className="text-[12px]">
      <label className="mb-2 block text-[12px] text-ink-300">{tr("น้ำหนักที่ใช้ตรวจ", "Load to check")}
        <LoadSelect className="mt-0.5" base />
        {!isCombo && <span className="mt-1 block text-[11.5px] leading-snug text-amber-300">{tr("ปกติใช้ชุดรวมที่คูณตัวคูณแล้ว (ULS)", "A factored (ULS) combination is the usual choice")}
          {factored && <button className="ml-1.5 font-semibold underline underline-offset-2 hover:text-ink-100" onClick={(e) => { e.preventDefault(); set({ loadSel: factored.id }); }}>{tr(`ใช้ ${factored.id}`, `Use ${factored.id}`)}</button>}</span>}
      </label>
      <div className="mb-2 grid grid-cols-2 gap-1.5">
        <button className="btn-primary flex items-center justify-center gap-1.5" disabled={stabBusy} onClick={() => s.runBuckling(nSeg, nModes)} title={tr("ตัวคูณน้ำหนักวิกฤตแบบยืดหยุ่น (eigenvalue)", "Elastic critical load factors (eigenvalue buckling)")}><Icon name="buckling" size={16} mono />{tr("โก่งเดาะ", "Buckling")}</button>
        <button className="btn-primary flex items-center justify-center gap-1.5" disabled={stabBusy} onClick={() => s.runPDelta()} title={tr("วิเคราะห์อันดับสองบนรูปที่เสียรูปแล้ว", "Second-order analysis on the deformed shape")}><Icon name="deform" size={16} mono />P-Delta</button>
      </div>
      <div className="mb-2 grid grid-cols-2 gap-1.5 text-ink-300">
        <label>{tr("แบ่งชิ้นส่วนเป็น", "Segments per member")}<select className="input mt-0.5" value={nSeg} onChange={(e) => setNSeg(+e.target.value)}>{[2, 4, 6, 8].map((n) => <option key={n}>{n}</option>)}</select></label>
        <label>{tr("จำนวนโหมด", "Modes")}<select className="input mt-0.5" value={nModes} onChange={(e) => setNModes(+e.target.value)}>{[1, 2, 4, 6, 10].map((n) => <option key={n}>{n}</option>)}</select></label>
      </div>
      {stabBusy && <div className="mb-2 flex items-center gap-2 text-ink-300"><Spinner />{tr("กำลังคำนวณ", "Solving")}</div>}
      {stabError && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-2 text-red-200">{stabError}</div>}

      {buckling && (
        <div className="mb-3 border-t border-ink-800 pt-2">
          <div className="mb-1 flex items-center justify-between"><span className="text-[13px] font-semibold text-ink-100">{tr("โก่งเดาะ", "Buckling")}, {buckling.load}</span><Calc /></div>
          {buckling.modes.length ? (
            <table className="num w-full">
              <thead className="text-ink-400"><tr><th className="text-left font-medium">{tr("โหมด", "Mode")}</th><th className="text-right font-medium">{tr("ตัวคูณวิกฤต", "Load factor")} α<sub>cr</sub></th><th /></tr></thead>
              <tbody>
                {buckling.modes.map((m, k) => (
                  <tr key={k} onClick={() => set({ bucklingMode: k, mode: "stability" })} className={`cursor-pointer border-t border-ink-800 ${bucklingMode === k ? "bg-accent/15" : "hover:bg-ink-800"}`}>
                    <td className="py-1 pl-1">{k + 1}</td>
                    <td className={`text-right ${m.factor < 1 ? "text-red-300" : m.factor < 10 ? "text-amber-200" : "text-ink-200"}`}>{m.factor.toFixed(3)}</td>
                    <td className="pr-1 text-right text-red-300">{m.factor < 1 ? tr("ต่ำกว่าน้ำหนักนี้", "below load") : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="text-ink-400">{tr("ไม่มีโหมดโก่งเดาะ (ไม่มีแรงอัดจากน้ำหนักนี้)", "No buckling mode (no compression under this load).")}</div>}
          {buckling.modes.length > 0 && (
            <div className="mt-1 leading-snug text-ink-400">
              {tr("คือจำนวนเท่าของน้ำหนักนี้ที่ทำให้โครงสร้างสมบูรณ์แบบเริ่มโก่งเดาะ", "The multiple of this load at which the ideal elastic structure buckles.")}
              {buckling.modes[0].factor < 10 && tr(" ต่ำกว่า 10 แล้ว EN 1993-1-1 §5.2.1 ให้คิดผลอันดับสอง (P-Delta)", " Below 10, EN 1993-1-1 §5.2.1 asks for second-order effects (P-Delta).")}
            </div>
          )}
          <ScaleSlider />
          <Notes notes={buckling.notes} />
        </div>
      )}

      {pdelta && (
        <div className="mb-3 border-t border-ink-800 pt-2">
          <div className="mb-1 flex items-center justify-between"><span className="text-[13px] font-semibold text-ink-100">P-Delta, {pdelta.load}</span><Calc /></div>
          <table className="w-full">
            <tbody>
              <Row k={tr("ลู่เข้า", "Converged")} v={pdelta.converged ? tr(`ใช่ ${pdelta.iterations} รอบ`, `yes, ${pdelta.iterations} iterations`) : tr(`ไม่ลู่เข้า (${pdelta.iterations} รอบ)`, `NO (${pdelta.iterations} iterations)`)} bad={!pdelta.converged} />
              <Row k={tr("เคลื่อนตัวมากสุด เชิงเส้น", "Max displacement, linear")} v={u.w("disp", pdelta.max_disp_linear, 1)} />
              <Row k={tr("เคลื่อนตัวมากสุด P-Delta", "Max displacement, P-Delta")} v={u.w("disp", pdelta.max_disp_pdelta, 1)} />
              <Row k={tr("ขยายขึ้น", "Amplification")} v={`× ${pdelta.amplification.toFixed(3)}`} bad={pdelta.amplification > 1.5} />
            </tbody>
          </table>
          <div className="mt-1.5 text-ink-400">{tr("ดูผลอันดับสองในภาพ", "See the second-order results")}</div>
          <div className="mt-1 flex gap-1">
            <button className="btn flex-1" onClick={() => showPd("forces")}>{tr("แรงภายใน", "Forces")}</button>
            <button className="btn flex-1" onClick={() => showPd("deformation")}>{tr("การโก่งตัว", "Deformation")}</button>
            <button className="btn flex-1" onClick={() => showPd("stress")}>{tr("หน่วยแรง", "Stress")}</button>
          </div>
          {pdelta.warnings.filter((w) => w.level !== "info").map((w, k) => <div key={k} className="mt-1 text-amber-300">{w.message}</div>)}
          <Notes notes={pdelta.notes} />
        </div>
      )}

      <div className="border-t border-ink-800 pt-2 text-[11.5px] leading-snug text-ink-400">
        {tr("เป็นการวิเคราะห์แบบยืดหยุ่นของรูปทรงสมบูรณ์ ยังไม่รวมความคลาดเคลื่อนของรูปทรง หน่วยแรงตกค้าง และการคราก ผลนี้ใช้ประกอบการออกแบบ ไม่ใช่การรับรองว่าโครงสร้างปลอดภัย",
          "Elastic analysis of the perfect geometry: no imperfections, residual stresses or yielding. These results feed design checks; they are not a design check themselves and do not show that the structure is safe.")}
      </div>
    </div>
  );
}

function Row({ k, v, bad }: { k: string; v: string; bad?: boolean }) {
  return <tr className="border-t border-ink-800"><td className="py-0.5 text-ink-400">{k}</td><td className={`num text-right whitespace-nowrap ${bad ? "text-amber-300" : "text-ink-200"}`}>{v}</td></tr>;
}

function Notes({ notes }: { notes: string[] }) {
  return <ul className="mt-1.5 list-disc pl-4 space-y-0.5 text-[11.5px] leading-snug text-ink-400">{notes.map((n, k) => <li key={k}>{n}</li>)}</ul>;
}

function ScaleSlider() {
  const { deformScale, set } = useStore();
  return (
    <label className="mt-1.5 flex items-center gap-2 text-ink-400">
      {tr("ขยายรูปโก่ง", "Shape scale")}
      <input type="range" min={5} max={300} value={deformScale} onChange={(e) => set({ deformScale: +e.target.value })} className="flex-1 accent-sky-400" />
    </label>
  );
}
