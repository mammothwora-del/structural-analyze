import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Model, WindParams, WindSummary } from "../lib/types";
import { tp, tr, type Pair } from "../lib/lang";
import { useStore, useU } from "../store";
import { ErrorBox, Field, Head, Notes } from "./tools/kit";
import { Spinner } from "./ui";

const ZONES: [WindParams["zone"], Pair][] = [
  ["1", ["กลุ่ม 1: ภาคกลาง กรุงเทพฯ, V50 25 m/s", "Zone 1: central (Bangkok), V50 25 m/s"]], ["2", ["กลุ่ม 2: เหนือตอนล่าง ชายแดนตะวันออก-ตะวันตก, 27 m/s", "Zone 2: lower north, east-west border, 27 m/s"]],
  ["3", ["กลุ่ม 3: เหนือตอนบน, 29 m/s", "Zone 3: upper north, 29 m/s"]], ["4A", ["กลุ่ม 4A: ใต้ฝั่งตะวันออก, 25 m/s, TF 1.2", "Zone 4A: south, east coast, 25 m/s, TF 1.2"]],
  ["4B", ["กลุ่ม 4B: เพชรบุรี ใต้ฝั่งตะวันตก, 25 m/s, TF 1.08", "Zone 4B: Phetchaburi, south west coast, 25 m/s, TF 1.08"]],
];
const IMPORTANCE: [WindParams["importance"], Pair][] = [
  ["low", ["น้อย: การเกษตร ชั่วคราว โรงเก็บของเล็ก (Iw 0.8)", "Low: farm, temporary, minor storage (Iw 0.8)"]], ["normal", ["ปกติ (Iw 1.0)", "Normal (Iw 1.0)"]],
  ["high", ["มาก: ชุมนุมคนเกิน 300 โรงเรียน โรงพยาบาล (Iw 1.15)", "High: assembly > 300, schools, hospitals (Iw 1.15)"]], ["very_high", ["สูงมาก: อาคารจำเป็นต่อสาธารณะ (Iw 1.15)", "Very high: essential facilities (Iw 1.15)"]],
];
const INTERNAL: [WindParams["internal"], Pair][] = [
  ["1", ["1: ไม่มีช่องเปิดใหญ่ (Cpi −0.15 ถึง 0)", "1: no large openings (Cpi −0.15 to 0)"]], ["2", ["2: มีช่องเปิดแต่ปิดตอนพายุ (−0.45 ถึง +0.3)", "2: openings closed in a storm (−0.45 to +0.3)"]],
  ["3", ["3: ช่องเปิดใหญ่ เช่น ประตูโกดัง (−0.7 ถึง +0.7)", "3: large openings, e.g. warehouse doors (−0.7 to +0.7)"]],
];
const ZONE_ORDER = ["1", "1E", "2", "2E", "3", "3E", "4", "4E", "5", "5E", "6", "6E"];
const ZONE_ROLE: Record<string, Pair> = { "1": ["ผนังด้านต้นลม", "windward wall"], "2": ["หลังคาด้านต้นลม", "windward roof"], "3": ["หลังคาด้านท้ายลม", "leeward roof"], "4": ["ผนังด้านท้ายลม", "leeward wall"], "5": ["ผนังหัวท้ายด้านต้นลม", "windward end wall"], "6": ["ผนังหัวท้ายด้านท้ายลม", "leeward end wall"] };
const ROLE2: Record<string, Pair> = { "1": ["ผนังข้าง (ฝั่งมุม)", "side wall (corner side)"], "2": ["หลังคาครึ่งฝั่งมุม", "roof half (corner side)"], "3": ["หลังคาครึ่งฝั่งไกล", "roof half (far side)"], "4": ["ผนังข้าง (ฝั่งไกล)", "side wall (far side)"], "5": ["ผนังหัวท้ายด้านต้นลม", "windward end wall"], "6": ["ผนังหัวท้ายด้านท้ายลม", "leeward end wall"] };

/** Generate DPT 1311-50 wind load cases on the model (server: wind.py), with a preview of the pressures first. */
export function WindDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const u = useU();
  const model = s.model as Model;
  const prev = (model.wind?.params ?? {}) as Partial<WindParams>;
  const [p, setP] = useState<WindParams>({ zone: "1", importance: "normal", exposure: "A", internal: "1", use_tf: true, ridge: "auto",
    roof_slope: null, all_corners: false, replace: true, ...prev });
  const [res, setRes] = useState<{ model: Model; summary: WindSummary } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = <K extends keyof WindParams>(k: K, v: WindParams[K]) => { setP({ ...p, [k]: v }); setRes(null); };
  const preview = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api.wind(model, p)); } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(false); }
  };
  useEffect(() => { preview(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const apply = () => {
    if (!res) return;
    const r = res.model;
    s.editModel((m) => { m.load_cases = r.load_cases; m.loads = r.loads; m.combinations = r.combinations; m.notes = r.notes; m.wind = r.wind; });
    const w = res.summary;
    s.set({ log: [...useStore.getState().log, "— Wind loads, DPT 1311-50 (low-rise method) —",
      `V = ${w.V.toFixed(1)} m/s, q = ${w.q.toFixed(3)} kN/m², Iw = ${w.Iw}, Ce = ${w.Ce.toFixed(3)} at h = ${w.h.toFixed(2)} m, roof slope ${w.slope.toFixed(1)}°.`,
      `${w.cases.length} wind load cases added (${w.cases.map((c) => c.id).join(", ")})${w.removed_cases.length ? `, replacing ${w.removed_cases.join(", ")}` : ""}. Combinations rebuilt for every wind case. Run the analysis.`] });
    s.notify("ok", tr(`เพิ่มกรณีลม ${w.cases.length} กรณีแล้ว วิเคราะห์ใหม่เพื่อดูผล`, `${w.cases.length} wind cases added. Analyse again to see their effect`));
    onDone();
  };
  const w = res?.summary;
  const ext = w?.cases.filter((c, k, a) => a.findIndex((d) => d.case === c.case) === k) ?? [];
  return (
    <>
      <div className="mb-3 grid grid-cols-2 gap-2.5">
        <Field label={tr("กลุ่มความเร็วลม", "Wind zone")}><select className="input" value={p.zone} onChange={(e) => set("zone", e.target.value as WindParams["zone"])}>{ZONES.map(([k, l]) => <option key={k} value={k}>{tp(l)}</option>)}</select></Field>
        <Field label={tr("ความสำคัญของอาคาร", "Importance")}><select className="input" value={p.importance} onChange={(e) => set("importance", e.target.value as WindParams["importance"])}>{IMPORTANCE.map(([k, l]) => <option key={k} value={k}>{tp(l)}</option>)}</select></Field>
        <Field label={tr("สภาพภูมิประเทศ", "Exposure")}><select className="input" value={p.exposure} onChange={(e) => set("exposure", e.target.value as WindParams["exposure"])}>
          <option value="A">{tr("A: โล่ง", "A: open terrain")}</option><option value="B">{tr("B: ชานเมือง มีต้นไม้ ใจกลางเมืองเล็ก", "B: suburban, wooded, small town centre")}</option></select></Field>
        <Field label={tr("แรงดันภายใน", "Internal pressure")}><select className="input" value={p.internal} onChange={(e) => set("internal", e.target.value as WindParams["internal"])}>{INTERNAL.map(([k, l]) => <option key={k} value={k}>{tp(l)}</option>)}</select></Field>
        <Field label={tr("แนวสันหลังคา", "Ridge direction")}><select className="input" value={p.ridge} onChange={(e) => set("ridge", e.target.value as WindParams["ridge"])}>
          <option value="auto">{tr("ดูจากแนวแป (อัตโนมัติ)", "From the purlins (auto)")}</option><option value="x">{tr("ตามแนว X", "Along X")}</option><option value="y">{tr("ตามแนว Y", "Along Y")}</option></select></Field>
        <Field label={tr("ความชันหลังคา (°) เว้นว่าง = ตามโมเดล", "Roof slope (°), empty = from the model")}><input className="input" type="number" min={0} max={60} step={0.5} value={p.roof_slope ?? ""} placeholder={w ? w.slope.toFixed(1) : "auto"}
          onChange={(e) => set("roof_slope", e.target.value === "" ? null : +e.target.value)} /></Field>
      </div>
      <div className="mb-3 space-y-1.5">
        <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p.use_tf} onChange={(e) => set("use_tf", e.target.checked)} />
          <span>{tr("ใช้ตัวคูณพายุไต้ฝุ่น TF (กลุ่ม 4A, 4B) มาตรฐานบังคับเฉพาะอาคารสำคัญสูงมาก นอกนั้นให้ผู้ออกแบบเลือก", "Apply the typhoon factor TF (zones 4A, 4B). The standard requires it for very-high importance and leaves it to the designer otherwise.")}</span></label>
        <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p.all_corners} onChange={(e) => set("all_corners", e.target.checked)} />
          <span>{tr("คิดลมเข้าทั้งสี่มุม (8 ทิศแทน 4 ทิศ ใช้กับโครงสร้างที่ไม่สมมาตร)", "All four corners as the windward corner (8 directions instead of 4; for a structure that is not symmetric)")}</span></label>
        <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p.replace} onChange={(e) => set("replace", e.target.checked)} />
          <span>{tr("แทนที่กรณีลมเดิม", "Replace the existing wind cases")} ({model.load_cases.filter((c) => c.type === "wind").map((c) => c.id).join(", ") || tr("ไม่มี", "none")}) {tr("และชุดรวมของมัน", "and their combinations")}</span></label>
      </div>
      <button className="btn w-full mb-2" disabled={busy} onClick={preview}>{busy ? <span className="inline-flex items-center gap-2"><Spinner />{tr("กำลังคำนวณ", "Calculating")}</span> : tr("คำนวณแรงดันลม", "Calculate the pressures")}</button>
      {err && <ErrorBox>{err}</ErrorBox>}
      {w && (
        <>
          <Head tag="CALCULATED">{w.zone_name}</Head>
          <div className="grid grid-cols-4 gap-1 mb-2 text-center">
            {([["V", `${w.V.toFixed(1)} m/s`], ["q", `${u.f("areaLoad", w.q)} ${u.u("areaLoad")}`], ["Iw · Ce", `${w.Iw} · ${w.Ce.toFixed(3)}`], ["h", `${w.h.toFixed(2)} m`],
              [tr("ความชันหลังคา", "Roof slope"), `${w.slope.toFixed(1)}°`], [tr("ช่วงขอบ y", "End zone y"), `${w.y_end.toFixed(2)} m`], [tr("ช่วงขอบ z", "Edge z"), `${w.z_edge.toFixed(2)} m`], [tr("ตัวคูณสภาวะใช้งาน", "SLS factor"), w.sls_factor.toFixed(3)]] as [string, string][]).map(([k, v]) => (
              <div key={k} className="rounded-md bg-ink-800/80 py-1.5"><div className="num text-[14px] font-semibold text-ink-100">{v}</div><div className="text-[11px] text-ink-400">{k}</div></div>
            ))}
          </div>
          {ext.map((c) => (
            <div key={c.case} className="mb-2">
              <div className="text-ink-300 mb-0.5"><b className="font-semibold text-ink-100">{tr(`กรณี ${c.case}: ลม${c.case === 1 ? "ตั้งฉากกับ" : "ขนานกับ"}สันหลังคา`, `Load case ${c.case}: wind ${c.case === 1 ? "perpendicular" : "parallel"} to the ridge`)}</b><div className="text-[12px] text-ink-400">{tr("CpCg จากรูป ข.1 (รวม Cg แล้ว) แรงดันสุทธิ", "CpCg from Figure ข.1 (includes Cg). Net pressure")} p = Iw·q·Ce·(CpCg − 2.0·Cpi), Cpi = {c.cpi.toFixed(2)}, {tr("บวก = กดเข้าหาผิว", "positive towards the surface")} ({u.u("areaLoad")})</div></div>
              <table className="w-full">
                <thead><tr className="text-ink-400 text-[11px]"><th className="text-left font-normal">{tr("โซน", "Zone")}</th><th className="text-left font-normal">{tr("ผิว", "Surface")}</th><th className="text-right font-normal">CpCg</th><th className="text-right font-normal">p</th></tr></thead>
                <tbody>
                  {ZONE_ORDER.filter((z) => c.zones[z]).map((z) => (
                    <tr key={z} className="border-t border-ink-800">
                      <td className="font-mono text-ink-200">{z}</td>
                      <td className="text-ink-400">{tp((c.case === 1 ? ZONE_ROLE : ROLE2)[z.replace("E", "")])}{z.endsWith("E") ? tr(" (ช่วงขอบ)", " (end zone)") : ""}</td>
                      <td className="num text-right text-ink-300">{c.zones[z].cpcg.toFixed(2)}</td>
                      <td className={`num text-right ${c.zones[z].p < 0 ? "text-sky-300" : "text-amber-200"}`}>{u.f("areaLoad", c.zones[z].p)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
          <div className="mb-0.5 font-semibold text-ink-100">{tr(`กรณีน้ำหนักที่จะเพิ่ม ${w.cases.length} กรณี และแรงลัพธ์`, `Load cases to add (${w.cases.length}) with their resultants`)} ({u.u("force")})</div>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400 text-[11px]"><th className="text-left font-normal">{tr("กรณี", "Case")}</th><th className="text-left font-normal">{tr("ชื่อ", "Name")}</th><th className="text-right font-normal">Fx</th><th className="text-right font-normal">Fy</th><th className="text-right font-normal">Fz</th></tr></thead>
            <tbody>
              {w.cases.map((c) => (
                <tr key={c.id} className="border-t border-ink-800">
                  <td className="font-mono text-ink-200">{c.id}</td><td className="text-ink-400">{c.name.replace(/^Wind /, "")}</td>
                  {c.resultant.map((f, k) => <td key={k} className="num text-right text-ink-300">{u.f("force", f)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          <Notes items={w.notes} />
        </>
      )}
      <div className="mt-3 flex gap-2">
        <button className="btn flex-1" onClick={onDone}>{tr("ยกเลิก", "Cancel")}</button>
        <button className="btn-primary flex-1" disabled={!res || busy} onClick={apply}>{tr(`เพิ่มกรณีลม ${w?.cases.length ?? ""} กรณี`, `Add ${w?.cases.length ?? ""} wind load cases`)}</button>
      </div>
    </>
  );
}
