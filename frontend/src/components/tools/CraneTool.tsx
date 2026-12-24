import { useEffect, useRef, useState } from "react";
import { post, postBlob } from "../../lib/api";
import type { Model } from "../../lib/types";
import { useStore } from "../../store";
import { KG } from "../rebarCommon";
import { CheckTable, ErrorBox, Field, Head, Notes, Num, Select, openSheet, sheetInfo, type ToolCheck } from "./kit";
import { tr } from "../../lib/lang";
import { checkName } from "../../lib/checks";

interface CraneInput {
  capacity: number; span: number; bridge: number; trolley: number; approach: number;
  wheels: number; wheelbase: number; bogie: number; wheel_max: number | null; wheel_min: number | null;
  operation: "pendant" | "cab" | "remote" | "hand"; impact: number | null; lateral: number; lateral_share: number; longitudinal: number;
  beam_span: number; beam_span_2: number | null; rail_weight: number; rail_height: number;
  section: string; material: string; lb: number | null; standard: "TH" | "ASCE7" | "EN1990"; service_class: string; defl_v: number | null; defl_h: number;
}
interface Bay {
  id: string; name: string; runway: "x" | "y"; left_name: string; right_name: string; width: number; bay: number; z0: number; z1: number; clear: number;
  frames: { name: string; pos: number }[];
}
interface At { bay: string | null; level: number | null; ecc: number | null; frames: "worst" | "each" | string[]; impact: boolean; wind: boolean; longitudinal: boolean }
interface CraneResult {
  input: CraneInput; loads: { Pmax: number; Pmin: number; source: "manufacturer" | "estimate"; est_max: number; Hw: number; H_total: number };
  factors: { name: string }; moving: { M: { M: number; x: number }; V: { R: number } };
  column: { Rmax: number; Rmin: number; Rmax_impact: number; Rmin_impact: number; lateral: number; longitudinal: number; dead: number; L1: number; L2: number };
  checks: ToolCheck[]; status: "ok" | "fail" | "not_covered"; util: number | null; reason: string;
  candidates: { name: string; mass: number; util: number; governing: string }[]; suggested: string | null;
  notes: string[]; svg: { section: string; beam: string }; bays: Bay[]; sections: { name: string; mass: number }[];
}
interface ApplyResult { model: Model; summary: { cases: { id: string; name: string }[]; n_combinations: number; warnings: string[]; notes: string[]; level: number; ecc: number; removed_cases: string[]; dead_case: string | null } }
type CraneModel = Model & { crane?: { input: Partial<CraneInput>; at: Partial<At> } };

const START: CraneInput = {
  capacity: 5, span: 13.8, bridge: 3.5, trolley: 0.6, approach: 1, wheels: 2, wheelbase: 2.5, bogie: 0.6, wheel_max: null, wheel_min: null,
  operation: "pendant", impact: null, lateral: 0.2, lateral_share: 0.5, longitudinal: 0.1, beam_span: 6, beam_span_2: null, rail_weight: 22, rail_height: 0.093,
  section: "H 450x200x9x14", material: "SS400", lb: null, standard: "TH", service_class: "C", defl_v: null, defl_h: 400,
};
const kN = (v: number) => `${v.toFixed(1)} kN (${(v * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg)`;

/** Overhead crane: runway beam under moving wheel loads, and the crane load cases on the columns (server: crane.py). */
export function CraneTool({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as CraneModel | null;
  const std = model?.settings.standard;
  const [p, setP] = useState<CraneInput>({ ...START, standard: std === "ASCE7" || std === "EN1990" ? std : "TH", ...(model?.crane?.input ?? {}) });
  const [at, setAt] = useState<At>({ bay: null, level: null, ecc: null, frames: "worst", impact: true, wind: true, longitudinal: false, ...(model?.crane?.at ?? {}) });
  const [r, setR] = useState<CraneResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [added, setAdded] = useState<ApplyResult["summary"] | null>(null);
  const first = useRef(true);
  const seq = useRef(0);
  const set = <K extends keyof CraneInput>(k: K, v: CraneInput[K]) => setP((q) => ({ ...q, [k]: v }));
  const need = (k: keyof CraneInput) => (v: number | null) => { if (v != null) set(k, v as never); };

  useEffect(() => {
    const id = ++seq.current;
    const t = setTimeout(async () => {
      try {
        const res = await post<CraneResult>("/api/tools/crane", { input: p, model });
        if (id !== seq.current) return;
        setR(res); setErr(null);
        // the first time, take the crane span and the runway beam span from the model's bay
        if (first.current && res.bays.length && !model?.crane) {
          const b = res.bays[0];
          setP((q) => ({ ...q, span: +(b.width - 1.2).toFixed(2), beam_span: b.bay }));
        }
        first.current = false;
      } catch (e) { if (id === seq.current) setErr((e as Error).message); }
    }, 250);
    return () => clearTimeout(t);
  }, [p]); // eslint-disable-line react-hooks/exhaustive-deps

  const bays = r?.bays ?? [];
  const bay = bays.find((b) => b.id === at.bay) ?? bays[0];
  const pickBay = (id: string) => {
    const b = bays.find((x) => x.id === id);
    setAt({ ...at, bay: id, level: null, ecc: null, frames: "worst" });
    if (b) setP({ ...p, span: +(b.width - 1.2).toFixed(2), beam_span: b.bay });
  };
  const sheet = async () => {
    setBusy(true);
    try { await openSheet("crane-runway", () => postBlob("/api/tools/crane/sheet", { input: p, info: sheetInfo() })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const apply = async () => {
    if (!model || !bay) return;
    setBusy(true); setErr(null);
    try {
      const a = await post<ApplyResult>("/api/tools/crane/apply", { model, input: p, at: { ...at, bay: bay.id } });
      const next = a.model as CraneModel;
      s.editModel((m) => {
        m.nodes = next.nodes; m.elements = next.elements; m.load_cases = next.load_cases; m.loads = next.loads;
        m.combinations = next.combinations; m.notes = next.notes; (m as CraneModel).crane = next.crane;
      });
      setAdded(a.summary);
      s.set({ log: [...useStore.getState().log, ...a.summary.cases.map((c) => `${c.id}: ${c.name}`),
        tr(`เพิ่มกรณีแรงเครน ${a.summary.cases.length} กรณี และชุดรวมแรง ${a.summary.n_combinations} ชุด ที่ระดับราง ${a.summary.level} ม.${a.summary.removed_cases.length ? ` แทนที่ ${a.summary.removed_cases.join(", ")}` : ""} ให้วิเคราะห์ใหม่`, `${a.summary.cases.length} crane load cases and ${a.summary.n_combinations} combinations added at the runway level ${a.summary.level} m${a.summary.removed_cases.length ? `, replacing ${a.summary.removed_cases.join(", ")}` : ""}. Run the analysis.`),
        ...a.summary.warnings.map((w) => `[WARNING] ${w}`)] });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const man = p.wheel_max != null;
  return (
    <>
      <div className="grid grid-cols-1 md:grid-cols-[360px_1fr] gap-6">
        <div>
          <Head tag="INPUT">{tr("เครน", "Crane")}</Head>
          <div className="grid grid-cols-2 items-end gap-2">
            <Field label={tr("พิกัดยก (ตัน)", "Rated capacity (t)")}><Num value={p.capacity} onChange={need("capacity")} step={0.5} min={0} /></Field>
            <Field label={tr("ช่วงเครน S (ม.)", "Crane span S (m)")}><Num value={p.span} onChange={need("span")} step={0.1} min={0} /></Field>
            <Field label={tr("แรงกดล้อสูงสุดจากผู้ผลิต (ตัน)", "Max. wheel load (t), from maker")} hint={tr("ค่าสถิต ไม่รวมแรงกระแทก ถ้าใส่จะใช้แทนค่าประมาณ", "Static, without impact. When given it replaces the estimate.")}><Num value={p.wheel_max} onChange={(v) => setP({ ...p, wheel_max: v, wheel_min: v == null ? null : p.wheel_min })} allowNull placeholder={tr("ประมาณให้", "estimate")} /></Field>
            <Field label={tr("แรงกดล้อต่ำสุดจากผู้ผลิต (ตัน)", "Min. wheel load (t), from maker")}><Num value={p.wheel_min} onChange={(v) => set("wheel_min", v)} allowNull placeholder={man ? tr("คิดจากน้ำหนัก", "from the weights") : tr("ประมาณให้", "estimate")} /></Field>
            <Field label={tr("น้ำหนักสะพานเครน (ตัน)", "Bridge weight (t)")}><Num value={p.bridge} onChange={need("bridge")} min={0} /></Field>
            <Field label={tr("น้ำหนักรอก (ตัน)", "Trolley + hoist (t)")}><Num value={p.trolley} onChange={need("trolley")} min={0} /></Field>
            <Field label={tr("ระยะเข้าใกล้ของตะขอ a (ม.)", "Hook approach a (m)")} hint={tr("ระยะน้อยสุดจากรางถึงตะขอ", "Smallest distance from the runway to the hook")}><Num value={p.approach} onChange={need("approach")} min={0} /></Field>
            <Field label={tr("ล้อต่อข้าง", "Wheels per side")}><Select value={String(p.wheels) as "2" | "4"} onChange={(v) => set("wheels", +v)} options={[["2", tr("2 ล้อ", "2 wheels")], ["4", tr("4 ล้อ (2 โบกี้)", "4 wheels (2 bogies)")]]} /></Field>
            <Field label={p.wheels === 4 ? tr("ระยะศูนย์โบกี้ (ม.)", "Bogie centres (m)") : tr("ระยะล้อ (ม.)", "Wheelbase (m)")}><Num value={p.wheelbase} onChange={need("wheelbase")} min={0} /></Field>
            {p.wheels === 4 && <Field label={tr("ระยะล้อในโบกี้ (ม.)", "Wheels in a bogie (m)")}><Num value={p.bogie} onChange={need("bogie")} min={0} /></Field>}
            <Field label={tr("การควบคุม", "Operation")}><Select value={p.operation} onChange={(v) => setP({ ...p, operation: v, impact: null })}
              options={[["pendant", tr("สายกด (10 %)", "Pendant (10 %)")], ["remote", tr("รีโมต (25 %)", "Remote control (25 %)")], ["cab", tr("ห้องคนขับ (25 %)", "Cab (25 %)")], ["hand", tr("รอกมือ (0 %)", "Hand geared (0 %)")]]} /></Field>
            <Field label={tr("แรงกระแทกแนวดิ่ง (%)", "Vertical impact (%)")}><Num value={p.impact == null ? null : p.impact * 100} onChange={(v) => set("impact", v == null ? null : v / 100)} step={1} min={0} allowNull placeholder={r ? ((r.input.impact ?? 0) * 100).toFixed(0) : ""} /></Field>
            <Field label={tr("แรงด้านข้าง (% ของน้ำหนักยก + รอก)", "Lateral (% of lift + trolley)")}><Num value={p.lateral * 100} onChange={(v) => v != null && set("lateral", v / 100)} step={1} min={0} /></Field>
            <Field label={tr("แรงตามราง (% ของแรงล้อ)", "Longitudinal (% of wheels)")}><Num value={p.longitudinal * 100} onChange={(v) => v != null && set("longitudinal", v / 100)} step={1} min={0} /></Field>
          </div>
          <Head tag="INPUT">{tr("คานรางเครน", "Runway beam")}</Head>
          <div className="grid grid-cols-2 items-end gap-2">
            <Field label={tr("ช่วงคาน L (ม.)", "Beam span L (m)")}><Num value={p.beam_span} onChange={need("beam_span")} min={0} /></Field>
            <Field label={tr("ระยะค้ำยัน Lb (ม.)", "Unbraced length Lb (m)")}><Num value={p.lb} onChange={(v) => set("lb", v)} allowNull placeholder={`${p.beam_span}`} /></Field>
            <div className="col-span-2"><Field label={tr("หน้าตัด", "Section")}><Select value={p.section} onChange={(v) => set("section", v)}
              options={(r?.sections ?? [{ name: p.section, mass: 0 }]).map((x) => [x.name, `${x.name}${x.mass ? `, ${x.mass.toFixed(1)} kg/m` : ""}`])} /></Field></div>
            <Field label={tr("ชั้นเหล็ก", "Steel")}><Select value={p.material} onChange={(v) => set("material", v)} options={["SS400", "SM520", "A992", "S275", "S355"].map((x) => [x, x])} /></Field>
            <Field label={tr("ตัวคูณน้ำหนัก", "Load factors")}><Select value={p.standard} onChange={(v) => set("standard", v)} options={[["TH", tr("ไทย 1.4D + 1.7L", "Thai 1.4D + 1.7L")], ["ASCE7", "ASCE 7 1.2D + 1.6L"], ["EN1990", "EN 1.35G + 1.5Q"]]} /></Field>
            <Field label={tr("ราง สูง (มม.)", "Rail height (mm)")}><Num value={p.rail_height * 1000} onChange={(v) => v != null && set("rail_height", v / 1000)} step={1} min={0} /></Field>
            <Field label={tr("ราง หนัก (กก./ม.)", "Rail weight (kg/m)")}><Num value={p.rail_weight} onChange={need("rail_weight")} step={1} min={0} /></Field>
            <Field label={tr("ชั้นการใช้งาน (CMAA)", "Service class (CMAA)")}><Select value={p.service_class} onChange={(v) => setP({ ...p, service_class: v, defl_v: null })}
              options={[["A", tr("A สำรอง: L/600", "A standby: L/600")], ["B", tr("B เบา: L/600", "B light: L/600")], ["C", tr("C ปานกลาง: L/600", "C moderate: L/600")], ["D", tr("D หนัก: L/800", "D heavy: L/800")], ["E", tr("E หนักมาก: L/1000", "E severe: L/1000")], ["F", tr("F ต่อเนื่อง: L/1000", "F continuous: L/1000")]]} /></Field>
            <Field label={tr("ช่วงคานถัดไปที่เสา (ม.)", "Next beam span at the column (m)")} hint={tr("0 = เสาริม", "0 = end column")}><Num value={p.beam_span_2} onChange={(v) => set("beam_span_2", v)} allowNull placeholder={`${p.beam_span}`} min={0} /></Field>
          </div>
        </div>
        <div>
          {err && <ErrorBox>{err}</ErrorBox>}
          {r && (
            <>
              <div className="flex items-center justify-between mt-3 mb-1">
                <span className="font-semibold text-ink-200">{r.input.section} {r.input.material}: {r.status === "not_covered" ? tr("ไม่ครอบคลุม", "not covered") : `${tr("อัตราส่วน", "ratio")} ${(r.util ?? 0).toFixed(2)}`}</span>
                <span className={`tag ${r.status === "ok" ? "bg-emerald-500/15 text-emerald-300" : r.status === "fail" ? "bg-red-500/15 text-red-300" : "bg-amber-500/15 text-amber-300"}`}>{r.status === "ok" ? tr("ผ่าน", "PASS") : r.status === "fail" ? tr("ไม่ผ่าน", "FAIL") : tr("ไม่ครอบคลุม", "NOT COVERED")}</span>
              </div>
              {r.reason && <div className="text-amber-300 mb-1">{r.reason}</div>}
              <CheckTable checks={r.checks} />
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-1 my-2 text-center">
                {([[tr("Pmax ต่อล้อ", "Pmax per wheel"), kN(r.loads.Pmax)], [tr("Pmin ต่อล้อ", "Pmin per wheel"), kN(r.loads.Pmin)], [tr("แรงข้างต่อล้อ", "Lateral per wheel"), kN(r.loads.Hw)], [tr("โมเมนต์จากเครน", "Crane moment"), `${r.moving.M.M.toFixed(1)} kN·m`]] as [string, string][]).map(([k, v]) => (
                  <div key={k} className="rounded bg-ink-800/80 py-1"><div className="num text-ink-200">{v}</div><div className="text-[11px] text-ink-400">{k}</div></div>
                ))}
              </div>
              {r.loads.source === "estimate" && <div className="text-amber-300 mb-2">{tr("แรงกดล้อเป็นค่าประมาณจากน้ำหนัก ออกแบบขั้นสุดท้ายให้ใส่ค่าของผู้ผลิต", "Wheel loads are estimated from the weights. Enter the maker's wheel loads for the final design.")}</div>}
              <div className="grid grid-cols-1 gap-2">
                <div className="rounded bg-white overflow-hidden" dangerouslySetInnerHTML={{ __html: r.svg.section }} />
                <div className="rounded bg-white overflow-hidden" dangerouslySetInnerHTML={{ __html: r.svg.beam }} />
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div>
                  <Head tag="CALCULATED">{tr("ขนาดเบาสุดที่ผ่าน", "Lightest sizes that pass")}</Head>
                  {r.candidates.length ? (
                    <table className="w-full"><tbody>
                      {r.candidates.slice(0, 6).map((c) => (
                        <tr key={c.name} className="border-t border-ink-800" title={`${tr("ตัวกำหนด", "Governing")}: ${checkName(c.governing)}`}>
                          <td className="py-0.5 text-ink-200">{c.name}</td><td className="num text-right text-ink-300 whitespace-nowrap">{c.mass.toFixed(1)} kg/m</td>
                          <td className="num text-right text-emerald-300">{c.util.toFixed(2)}</td>
                          <td className="text-right"><button className="btn" disabled={c.name === p.section} onClick={() => set("section", c.name)}>{c.name === p.section ? tr("ใช้อยู่", "Used") : tr("ใช้", "Use")}</button></td>
                        </tr>
                      ))}
                    </tbody></table>
                  ) : <div className="text-red-300">{tr("ไม่มีเหล็ก H หรือ I ในตารางที่ผ่าน ลองลดช่วงหรือระยะค้ำยัน", "No H or I size of the catalogue passes. Reduce the span or the unbraced length.")}</div>}
                </div>
                <div>
                  <Head tag="CALCULATED">{tr("แรงลงเสา (ไม่คูณตัวคูณ)", "Loads on a column, unfactored")}</Head>
                  <table className="w-full"><tbody>
                    {([[tr("แนวดิ่ง ฝั่งตะขอ รวมกระแทก", "Vertical, hook side, incl. impact"), r.column.Rmax_impact], [tr("แนวดิ่ง ฝั่งไกล รวมกระแทก", "Vertical, far side, incl. impact"), r.column.Rmin_impact], [tr("ด้านข้าง ± (ได้สองทิศ)", "Lateral ± (either direction)"), r.column.lateral],
                      [tr("ตามราง ± (ต่อราง)", "Longitudinal ± (per runway)"), r.column.longitudinal], [tr("คานราง + ราง", "Runway beam + rail"), r.column.dead]] as [string, number][]).map(([k, v]) => (
                      <tr key={k} className="border-t border-ink-800"><td className="py-0.5 text-ink-300">{k}</td><td className="num text-right text-ink-200 whitespace-nowrap">{kN(v)}</td></tr>
                    ))}
                  </tbody></table>
                </div>
              </div>
            </>
          )}
        </div>
      </div>

      <Head tag="INPUT">{tr("ใส่แรงเครนในโมเดล", "Add the crane to the model")}</Head>
      {bay ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mb-2">
            <Field label={tr("ช่วงที่เครนวิ่ง", "Crane bay")}><Select value={bay.id} onChange={pickBay} options={bays.map((b) => [b.id, tr(`แนว ${b.name} กว้าง ${b.width.toFixed(2)} ม. วิ่งตาม ${b.runway.toUpperCase()}`, `Lines ${b.name}, ${b.width.toFixed(2)} m, along ${b.runway.toUpperCase()}`)])} /></Field>
            <Field label={tr("ระดับหูช้าง (ม.)", "Bracket level (m)")}><Num value={at.level} onChange={(v) => setAt({ ...at, level: v })} allowNull placeholder={(bay.z0 + 0.7 * (bay.clear - bay.z0)).toFixed(2)} /></Field>
            <Field label={tr("ศูนย์เสาถึงราง e (ม.)", "Column axis to runway e (m)")}><Num value={at.ecc} onChange={(v) => setAt({ ...at, ecc: v })} step={0.05} allowNull placeholder={((bay.width - p.span) / 2).toFixed(2)} /></Field>
            <Field label={tr("โครงที่รับแรง", "Loaded frame")}><Select value={typeof at.frames === "string" ? at.frames : at.frames[0]} onChange={(v) => setAt({ ...at, frames: v === "worst" || v === "each" ? v : [v] })}
              options={[["worst", tr("โครงในที่วิกฤตสุด", "Worst inner frame")], ["each", tr("ทุกโครง ทีละโครง", "Every frame, one at a time")], ...bay.frames.map((x): [string, string] => [x.name, tr(`โครง ${x.name}`, `Frame ${x.name}`)])]} /></Field>
          </div>
          <div className="space-y-1 mb-2">
            {([["impact", tr("รวมแรงกระแทกแนวดิ่งในแรงลงเสา", "Include the vertical impact in the column loads")], ["wind", tr("ใส่ในชุดรวมแรงที่มีลมและน้ำหนักจรด้วย", "Also in the combinations with wind and live load")],
              ["longitudinal", tr("เพิ่มกรณีแรงเบรกตามรางที่เสาที่รับแรง", "Add cases with the longitudinal (braking) force on the loaded columns")]] as ["impact" | "wind" | "longitudinal", string][]).map(([k, l]) => (
              <label key={k} className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={at[k]} onChange={(e) => setAt({ ...at, [k]: e.target.checked })} /><span>{l}</span></label>
            ))}
          </div>
        </>
      ) : <div className="text-ink-400 mb-2">{model ? tr("โมเดลนี้ไม่มีแนวเสาสองแนวที่มีอย่างน้อยสองโครง จึงวางเครนไม่ได้", "This model has no two column lines with at least two frames, so the crane cannot be placed in it.") : tr("เปิดหรือสร้างโมเดลโกดังก่อน จึงจะใส่แรงเครนลงเสาได้", "Open or generate a warehouse to add the crane loads to its columns.")}</div>}
      {added && (
        <div className="my-2 rounded bg-emerald-500/15 p-1.5 text-emerald-300">
          {tr(`เพิ่ม ${added.cases.map((c) => c.id).join(", ")} และชุดรวมแรง ${added.n_combinations} ชุดแล้ว ให้วิเคราะห์ แล้วออกแบบเหล็กใหม่`, `Added ${added.cases.map((c) => c.id).join(", ")} and ${added.n_combinations} combinations. Run the analysis, then the steel design.`)}
          {added.warnings.map((w) => <div key={w} className="text-amber-300">{w}</div>)}
        </div>
      )}
      {r && <Notes items={r.notes} />}
      <div className="sticky -bottom-4 z-10 mt-3 flex gap-2 border-t border-ink-800 bg-ink-900 py-3">
        <button className="btn flex-1" onClick={onDone}>{tr("ปิด", "Close")}</button>
        <button className="btn flex-1" disabled={!r || busy || r.status === "not_covered"} onClick={sheet}>{tr("เปิดรายการคำนวณ", "Calculation sheet")}</button>
        <button className="btn-primary flex-1" disabled={!bay || !!err || busy} onClick={apply}>{model?.crane ? tr("แทนที่แรงเครนเดิม", "Replace the crane loads") : tr("เพิ่มแรงเครนในโมเดล", "Add crane loads to the model")}</button>
      </div>
    </>
  );
}
