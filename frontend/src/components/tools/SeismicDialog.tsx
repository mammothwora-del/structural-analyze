import { useEffect, useState } from "react";
import { allowedText, driftLimit, parseSpectrum, seismicHazard, seismicLoads, seismicSystems, SEISMIC_DEFAULTS, type SeismicCheck, type SeismicHazard, type SeismicParams, type SeismicSummary, type SeismicSystems } from "../../lib/seismic";
import { tp, tr, type Pair } from "../../lib/lang";
import type { Model } from "../../lib/types";
import { useStore, useU } from "../../store";
import { Spinner } from "../ui";
import { ErrorBox, Field, Head, Notes, Num, Select } from "./kit";
import { checkName } from "../../lib/checks";

const STATUS: Record<SeismicCheck["status"], [Pair, string]> = {
  ok: [["ผ่าน", "PASS"], "bg-emerald-500/15 text-emerald-300"], note: [["หมายเหตุ", "NOTE"], "bg-sky-500/15 text-sky-300"], fail: [["ไม่ผ่าน", "FAIL"], "bg-red-500/15 text-red-300"], not_covered: [["ไม่ได้ตรวจ", "NOT CHECKED"], "bg-amber-500/15 text-amber-300"],
};
const byThai = (a: string, b: string) => a.localeCompare(b, "th");

/** Equivalent static seismic cases to DPT 1301/1302-61 (server: seismic.py), with a preview before they are added. */
export function SeismicDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const u = useU();
  const model = s.model as Model;
  // choices of the last run; one made by an older version of the method starts again from the defaults
  const last = (model as Model & { seismic?: { version?: number; input?: Partial<SeismicParams> } }).seismic;
  const prev = last?.version ? last.input : undefined;
  const [p, setP] = useState<SeismicParams>({ ...SEISMIC_DEFAULTS, ...prev });
  const [text, setText] = useState((prev?.spectrum ?? []).map((v) => v.join("  ")).join("\n"));
  const [systems, setSystems] = useState<SeismicSystems>({});
  const [haz, setHaz] = useState<SeismicHazard | null>(null);
  const [res, setRes] = useState<{ model: Model; summary: SeismicSummary } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (v: Partial<SeismicParams>) => { setP({ ...p, ...v }); setRes(null); };
  useEffect(() => { seismicSystems().then(setSystems).catch(() => undefined); seismicHazard().then(setHaz).catch(() => undefined); }, []);
  const ready = p.mode === "spectral" ? !!p.Ss && !!p.S1 : p.mode === "basin" ? !!p.zone : parseSpectrum(text).length >= 2;
  const provinces = haz ? [...new Set([...Object.keys(haz.districts), ...Object.keys(haz.basin)])].sort(byThai) : [];
  const districts = haz && p.province ? [...Object.keys(haz.districts[p.province] ?? {}), ...Object.keys(haz.basin[p.province] ?? {})].sort(byThai) : [];
  /** A district sets its own hazard: Ss and S1 of Table 1.4-1, or its zone in the Bangkok basin. */
  const place = (province: string, district: string) => {
    const zone = haz?.basin[province]?.[district];
    const v = haz?.districts[province]?.[district];
    set({ province, district, ...(zone ? { mode: "basin" as const, zone, Ss: null, S1: null } : v ? { mode: "spectral" as const, Ss: v[0], S1: v[1], zone: null } : { Ss: null, S1: null, zone: null }) });
  };
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await seismicLoads(model, { ...p, spectrum: parseSpectrum(text) })); } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(false); }
  };
  const apply = () => {
    if (!res) return;
    const r = res.model as Model & { seismic?: unknown };
    s.editModel((m) => { m.load_cases = r.load_cases; m.loads = r.loads; m.combinations = r.combinations; m.notes = r.notes; (m as Model & { seismic?: unknown }).seismic = r.seismic; });
    const w = res.summary;
    s.set({ log: [...useStore.getState().log, "— Seismic loads, DPT 1301/1302-61 static method —",
      `W = ${w.W.toFixed(0)} kN, ${w.dirs.map((d) => `${d.dir}: T = ${d.T.toFixed(2)} s, Cs = ${d.Cs.toFixed(4)}, V = ${d.V.toFixed(0)} kN`).join("; ")}.`,
      `${w.cases.length} seismic load cases added (${w.cases.join(", ")})${w.removed_cases.length ? `, replacing ${w.removed_cases.join(", ")}` : ""}, ${w.n_combinations} combinations. Run the analysis.`] });
    s.notify("ok", tr(`เพิ่มแผ่นดินไหว ${w.cases.length} กรณีแล้ว วิเคราะห์ใหม่เพื่อดูผล`, `${w.cases.length} seismic cases added. Analyse again to see their effect`));
    onDone();
  };
  const w = res?.summary;
  const sys = systems[p.system];
  const tri = (k: "vertical" | "orthogonal", label: string, auto: string) => (
    <div className="flex items-center gap-2"><span className="w-40 shrink-0"><Select value={p[k] == null ? "auto" : p[k] ? "yes" : "no"} onChange={(v) => set({ [k]: v === "auto" ? null : v === "yes" })}
      options={[["auto", `${tr("อัตโนมัติ", "Auto")}: ${auto}`], ["yes", tr("ใช้", "Yes")], ["no", tr("ไม่ใช้", "No")]]} /></span><span>{label}</span></div>
  );
  const chk = (k: "torsion" | "replace", label: string) => (
    <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p[k]} onChange={(e) => set({ [k]: e.target.checked })} /><span>{label}</span></label>
  );
  return (
    <>
      <div className="grid grid-cols-3 gap-2.5 mb-2.5">
        <Field label={tr("จังหวัด", "Province")}><Select value={p.province} onChange={(v) => { const d = haz ? [...Object.keys(haz.districts[v] ?? {}), ...Object.keys(haz.basin[v] ?? {})] : []; place(v, d.length === 1 ? d[0] : ""); }}
          options={[["", haz ? tr("เลือก", "Choose…") : tr("กำลังโหลด", "Loading…")], ...provinces.map((x) => [x, x] as [string, string])]} /></Field>
        <Field label={tr("อำเภอ", "District")}><Select value={p.district} onChange={(v) => place(p.province, v)}
          options={[["", p.province ? tr("เลือก", "Choose…") : tr("เลือกจังหวัดก่อน", "Province first")], ...districts.map((x) => [x, x] as [string, string])]} /></Field>
        <Field label={tr("ความรุนแรงแผ่นดินไหว", "Hazard")}><Select value={p.mode} onChange={(v) => set({ mode: v, province: "", district: "" })} options={[
          ["spectral", tr("Ss และ S1 (ตาราง 1.4-1)", "Ss and S1 (Table 1.4-1)")], ["basin", tr("โซนแอ่งกรุงเทพ", "Bangkok basin zone")], ["spectrum", tr("ใส่สเปกตรัมเอง", "Own design spectrum")]]} /></Field>
      </div>
      {p.mode === "spectral" ? (
        <div className="grid grid-cols-3 gap-2.5 mb-2.5">
          <Field label="Ss (g)"><Num value={p.Ss} step={0.001} min={0} allowNull placeholder={tr("ตามอำเภอ", "from the district")} onChange={(v) => set({ Ss: v, province: "", district: "" })} /></Field>
          <Field label="S1 (g)"><Num value={p.S1} step={0.001} min={0} allowNull placeholder={tr("ตามอำเภอ", "from the district")} onChange={(v) => set({ S1: v, province: "", district: "" })} /></Field>
          <Field label={tr("ประเภทชั้นดิน", "Site class")}><Select value={p.site_class} onChange={(v) => set({ site_class: v })} options={[
            ["A", tr("A: หินแข็ง", "A: hard rock")], ["B", tr("B: หิน", "B: rock")], ["C", tr("C: ดินแน่นมาก", "C: very dense soil")], ["D", tr("D: ดินแข็ง (ใช้เมื่อไม่ทราบ)", "D: stiff soil (default when unknown)")], ["E", tr("E: ดินอ่อน", "E: soft soil")]]} /></Field>
        </div>
      ) : p.mode === "basin" ? (
        <div className="grid grid-cols-3 gap-2.5 mb-2.5">
          <Field label={tr("โซน", "Zone")}><Select value={String(p.zone ?? "")} onChange={(v) => set({ zone: v ? +v : null, province: "", district: "" })}
            options={[["", tr("เลือก", "Choose…")], ...Array.from({ length: 10 }, (_, k) => [String(k + 1), `${tr("โซน", "Zone")} ${k + 1}`] as [string, string])]} /></Field>
          <div className="col-span-2 text-ink-400 self-end pb-1">{tr("สเปกตรัมจากตาราง 1.4-4 และ 1.4-5 รวมผลของดินอ่อนแล้ว จึงไม่ต้องเลือกประเภทชั้นดิน", "Design spectrum of Tables 1.4-4 and 1.4-5. It includes the soft soil, so no site class is needed.")}</div>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-2.5 mb-2.5">
          <div className="col-span-2"><Field label={tr("คาบ T (วินาที) และ Sa (g) บรรทัดละคู่", "Period T (s) and Sa (g), one pair per line")}>
            <textarea className="input h-24 font-mono" value={text} placeholder={"0.0  Sa\n0.2  Sa\n1.0  Sa\n2.0  Sa"} onChange={(e) => { setText(e.target.value); setRes(null); }} /></Field></div>
          <div className="text-ink-400">{tr("พิมพ์หรือวางสเปกตรัมออกแบบตามความหน่วงของอาคาร โปรแกรมใช้ค่านี้ตรง ๆ จำนวนจุดที่อ่านได้", "Type or paste a design spectrum, for the damping of the building. It is used as it is. Points read")}: <span className="num text-ink-200">{parseSpectrum(text).length}</span></div>
        </div>
      )}
      <div className="grid grid-cols-3 gap-2.5 mb-2.5">
        <Field label={tr("ความสำคัญ I", "Importance I")}><Select value={String(p.I)} onChange={(v) => set({ I: +v })} options={[["1", tr("I, II: 1.0 ทั่วไป", "I, II: 1.0, ordinary")], ["1.25", tr("III: 1.25 ชุมนุมคน โรงเรียน", "III: 1.25, assembly, schools")], ["1.5", tr("IV: 1.5 โรงพยาบาล อาคารจำเป็น", "IV: 1.5, hospitals, essential")]]} /></Field>
        <div className="col-span-2"><Field label={tr("ระบบรับแรงด้านข้าง", "Lateral system")}><Select value={p.system} onChange={(v) => set({ system: v, R: null, Cd: null, omega0: null })}
          options={[["auto", tr("อัตโนมัติ: โครงข้อแข็งธรรมดาตามวัสดุเสา", "Auto: ordinary frame of the column material")], ...Object.entries(systems).map(([k, v]) => [k, `${v.name}, R ${v.R} [${allowedText(v.allowed)}]`] as [string, string])]} />
          <div className="mt-0.5 text-[11px]">{tr("[ ] = ประเภทการออกแบบที่ตาราง 2.3-1 ให้ใช้ได้, * = จำกัดความสูง และใช้ 1.4E ในประเภท ง", "[ ] = design categories where Table 2.3-1 allows it; * = height limit and 1.4 E in")}</div></Field></div>
        <Field label="R"><Num value={p.R ?? sys?.R ?? null} step={0.5} min={1} allowNull placeholder={tr("อัตโนมัติ", "auto")} onChange={(v) => set({ R: v })} /></Field>
        <Field label="Cd"><Num value={p.Cd ?? sys?.Cd ?? null} step={0.5} min={1} allowNull placeholder={tr("อัตโนมัติ", "auto")} onChange={(v) => set({ Cd: v })} /></Field>
        <Field label={tr("น้ำหนักจรที่รวมใน W (%)", "Live load in W (%)")}><Num value={p.live_share * 100} step={5} min={0} max={100} onChange={(v) => set({ live_share: (v ?? 0) / 100 })} /></Field>
        <Field label={tr("คาบ T", "Period T")}><Select value={typeof p.period === "number" ? "given" : p.period} onChange={(v) => set({ period: v === "given" ? 0.5 : v })}
          options={[["approx", tr("0.02H คอนกรีต, 0.03H เหล็ก", "0.02H concrete, 0.03H steel")], ["analysis", tr("จากโมเดล ไม่เกิน 1.5 Ta", "From the model, max 1.5 Ta")], ["given", tr("กำหนดเอง", "Given")]]} /></Field>
        {typeof p.period === "number" && <Field label="T (s)"><Num value={p.period} step={0.05} min={0.05} onChange={(v) => set({ period: v ?? 0.5 })} /></Field>}
        <Field label={tr("ขีดจำกัดการเคลื่อนตัว Δ/h", "Drift limit Δ/h")} hint={tr("ตาราง 2.11-1 อาคารไม่เกิน 4 ชั้นที่ผนังกั้น ฝ้า และผนังภายนอกยืดตามได้: 0.025, 0.020, 0.015 สำหรับ I-II, III, IV", "Table 2.11-1. Up to 4 storeys with partitions, ceilings and cladding made to follow the drift: 0.025, 0.020, 0.015 for I-II, III, IV.")}>
          <Num value={p.drift_limit} step={0.005} min={0.005} allowNull placeholder={`${driftLimit(p.I)} (Table 2.11-1)`} onChange={(v) => set({ drift_limit: v })} /></Field>
        <Field label={tr("ความหน่วง", "Damping")}><Select value={String(p.damping)} onChange={(v) => set({ damping: v === "auto" ? "auto" : (+v as 5 | 2.5) })}
          options={[["auto", tr("อัตโนมัติ: เหล็ก 2.5 %, คอนกรีต 5 %", "Auto: steel 2.5 %, concrete 5 %")], ["5", "5 %"], ["2.5", "2.5 %"]]} /></Field>
        <Field label={tr("ระดับดิน z (ม.)", "Ground level z (m)")}><Num value={p.ground_z} step={0.5} allowNull placeholder={tr("อัตโนมัติ", "auto")} onChange={(v) => set({ ground_z: v })} /></Field>
      </div>
      <div className="space-y-1 mb-2">
        {chk("torsion", tr("แรงบิดโดยบังเอิญ: แรงแต่ละชั้นเยื้องศูนย์กลางมวล 5 % ทั้งสองข้าง", "Accidental torsion: storey forces 5 % off the centre of mass, both sides"))}
        {tri("orthogonal", tr("รวมแรง 100 % ของทิศหนึ่งกับ 30 % ของอีกทิศ", "100 % of one direction with 30 % of the other"), tr("เมื่อเป็นประเภท ง", "category"))}
        {tri("vertical", tr("ผลแนวดิ่ง ± 0.2·S_DS·D (ASCE 7 ไม่มีใน มยผ.)", "Vertical effect ± 0.2·S_DS·D (ASCE 7, not in the DPT text)"), tr("เฉพาะ ASCE 7", "ASCE 7 only"))}
        {chk("replace", `${tr("แทนที่กรณีแผ่นดินไหวเดิม", "Replace the existing seismic cases")} (${model.load_cases.filter((c) => c.type === "seismic").map((c) => c.id).join(", ") || tr("ไม่มี", "none")})`)}
      </div>
      <button className="btn w-full mb-2" disabled={busy || !ready} onClick={run}>{busy ? <span className="inline-flex items-center gap-2"><Spinner />{tr("กำลังคำนวณ", "Calculating")}</span> : ready ? tr("คำนวณแรงแผ่นดินไหว", "Calculate the seismic forces") : p.mode === "spectral" ? tr("เลือกจังหวัดและอำเภอก่อน", "Choose the province and district first") : p.mode === "basin" ? tr("เลือกโซนก่อน", "Choose the zone first") : tr("ใส่สเปกตรัมก่อน", "Type the spectrum first")}</button>
      {err && <ErrorBox>{err}</ErrorBox>}
      {w && (
        <>
          <Head tag="CALCULATED">{w.system_name}</Head>
          <div className="grid grid-cols-4 gap-1 mb-2 text-center">
            {([[tr("S_DS / S_D1 (g)", "S_DS / S_D1 (g)"), `${w.SDS.toFixed(3)} / ${w.SD1.toFixed(3)}`], [tr("Fa / Fv, ความหน่วง", "Fa / Fv · damping"), `${w.Fa != null ? `${w.Fa.toFixed(2)} / ${w.Fv!.toFixed(2)}` : "–"} · ${w.damping} %`], [tr("ประเภทการออกแบบ", "Design category"), w.category_th],
              [tr("น้ำหนักประสิทธิผล W", "Seismic weight W"), `${u.f("force", w.W)} ${u.u("force")}`]] as [string, string][]).map(([k, v]) => (
              <div key={k} className="rounded-md bg-ink-800/80 px-1 py-1.5"><div className="num text-[14px] font-semibold text-ink-100">{v}</div><div className="text-[11px] text-ink-400">{k}</div></div>
            ))}
          </div>
          <table className="w-full mb-2">
            <tbody>{w.checks.map((c) => (
              <tr key={c.key} className="border-t border-ink-800 align-top">
                <td className="py-0.5 pr-2 whitespace-nowrap text-ink-200">{checkName(c.name)} <span className="text-ink-400">[{c.clause}]</span></td>
                <td className="py-0.5 pr-2 whitespace-nowrap"><span className={`tag ${STATUS[c.status][1]}`}>{tp(STATUS[c.status][0])}</span></td>
                <td className={`py-0.5 ${c.status === "fail" ? "text-red-200" : "text-ink-300"}`}>{c.text}</td></tr>
            ))}</tbody>
          </table>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400"><th className="text-left font-normal">{tr("ทิศ", "Direction")}</th>{["T (s)", tr("T จากโมเดล (s)", "T model (s)"), "Sa (g)", "Cs", "k", `V (${u.u("force")})`].map((h) => <th key={h} className="text-right font-normal">{h}</th>)}</tr></thead>
            <tbody>{w.dirs.map((d) => (
              <tr key={d.dir} className="border-t border-ink-800"><td>{d.dir}</td>
                {[d.T.toFixed(2), d.T_model != null ? d.T_model.toFixed(2) : "–", d.Sa.toFixed(3), d.Cs.toFixed(4), d.k.toFixed(2), u.f("force", d.V)].map((v, i) => <td key={i} className="num text-right text-ink-300">{v}</td>)}</tr>
            ))}</tbody>
          </table>
          <div className="mb-0.5 font-semibold text-ink-100">{tr("แรงแต่ละชั้นและการเคลื่อนตัว", "Storey forces and drift")} <span className="font-normal text-ink-400">(Δ = Cd·δe/I, {w.params.drift_stiffness ? `${tr("สติฟเนส", "stiffness")} × ${w.params.drift_stiffness}` : tr("คอนกรีตแตกร้าวตามข้อ 2.8.3", "cracked concrete to cl. 2.8.3")})</span></div>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400">{["z (m)", `W (${u.u("force")})`, `Fx (${u.u("force")})`, `Fy (${u.u("force")})`].map((h) => <th key={h} className="text-right font-normal">{h}</th>)}</tr></thead>
            <tbody>{[...w.storeys].reverse().map((d) => (
              <tr key={d.z} className="border-t border-ink-800">{[d.z.toFixed(2), u.f("force", d.W), u.f("force", d.Fx), u.f("force", d.Fy)].map((v, i) => <td key={i} className="num text-right text-ink-300">{v}</td>)}</tr>
            ))}</tbody>
          </table>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400">{[tr("ระดับบนของชั้น z (ม.)", "Storey top z (m)"), tr("ทิศ", "Direction"), tr("เสา", "Column"), tr("การเคลื่อนตัว (mm)", "Drift (mm)"), "Δ/h", tr("ขีดจำกัด", "Limit")].map((h, i) => <th key={h} className={`font-normal ${i > 2 || i === 0 ? "text-right" : "text-left pl-3"}`}>{h}</th>)}<th /></tr></thead>
            <tbody>{[...w.drift].reverse().map((d) => (
              <tr key={`${d.z}${d.dir}`} className="border-t border-ink-800 text-ink-300">
                <td className="num text-right">{d.z.toFixed(2)}</td><td className="pl-3">{d.dir}</td><td className="font-mono pl-3">{d.element}</td><td className="num text-right">{(d.drift * 1000).toFixed(1)}</td>
                <td className="num text-right">{d.ratio.toFixed(4)}</td><td className="num text-right">{d.limit.toFixed(3)}</td><td className={`num text-right ${d.util > 1 ? "text-red-300" : "text-emerald-300"}`}>{d.util.toFixed(2)}</td></tr>
            ))}</tbody>
          </table>
          <Notes items={w.notes} />
        </>
      )}
      <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
        <button className="btn flex-1" onClick={onDone}>{tr("ยกเลิก", "Cancel")}</button>
        <button className="btn-primary flex-1" disabled={!res || busy} onClick={apply}>{w ? tr(`เพิ่มแผ่นดินไหว ${w.cases.length} กรณี ${w.n_combinations} ชุดรวม`, `Add ${w.cases.length} seismic cases, ${w.n_combinations} combinations`) : tr("เพิ่มกรณีแผ่นดินไหว", "Add the seismic load cases")}</button>
      </div>
    </>
  );
}
