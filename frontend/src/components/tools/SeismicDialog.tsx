import { useEffect, useState } from "react";
import { allowedText, driftLimit, parseSpectrum, seismicHazard, seismicLoads, seismicSystems, SEISMIC_DEFAULTS, type SeismicCheck, type SeismicHazard, type SeismicParams, type SeismicSummary, type SeismicSystems } from "../../lib/seismic";
import type { Model } from "../../lib/types";
import { useStore, useU } from "../../store";
import { ErrorBox, Field, Head, Notes, Num, Select } from "./kit";

const STATUS: Record<SeismicCheck["status"], [string, string]> = {
  ok: ["PASS", "bg-emerald-500/15 text-emerald-300"], note: ["NOTE", "bg-sky-500/15 text-sky-300"], fail: ["FAIL", "bg-red-500/15 text-red-300"], not_covered: ["NOT CHECKED", "bg-amber-500/15 text-amber-300"],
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
    onDone();
  };
  const w = res?.summary;
  const sys = systems[p.system];
  const tri = (k: "vertical" | "orthogonal", label: string, auto: string) => (
    <div className="flex items-center gap-2"><span className="w-40 shrink-0"><Select value={p[k] == null ? "auto" : p[k] ? "yes" : "no"} onChange={(v) => set({ [k]: v === "auto" ? null : v === "yes" })}
      options={[["auto", `Auto: ${auto}`], ["yes", "Yes"], ["no", "No"]]} /></span><span>{label}</span></div>
  );
  const chk = (k: "torsion" | "replace", label: string) => (
    <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p[k]} onChange={(e) => set({ [k]: e.target.checked })} /><span>{label}</span></label>
  );
  return (
    <>
      <div className="grid grid-cols-3 gap-2 mb-2">
        <Field label="Province (จังหวัด)"><Select value={p.province} onChange={(v) => { const d = haz ? [...Object.keys(haz.districts[v] ?? {}), ...Object.keys(haz.basin[v] ?? {})] : []; place(v, d.length === 1 ? d[0] : ""); }}
          options={[["", haz ? "Choose…" : "Loading…"], ...provinces.map((x) => [x, x] as [string, string])]} /></Field>
        <Field label="District (อำเภอ)"><Select value={p.district} onChange={(v) => place(p.province, v)}
          options={[["", p.province ? "Choose…" : "Province first"], ...districts.map((x) => [x, x] as [string, string])]} /></Field>
        <Field label="Hazard (ความรุนแรงแผ่นดินไหว)"><Select value={p.mode} onChange={(v) => set({ mode: v, province: "", district: "" })} options={[
          ["spectral", "Ss and S1 (Table 1.4-1)"], ["basin", "Bangkok basin zone (แอ่งกรุงเทพ)"], ["spectrum", "Own design spectrum"]]} /></Field>
      </div>
      {p.mode === "spectral" ? (
        <div className="grid grid-cols-3 gap-2 mb-2">
          <Field label="Ss (g)"><Num value={p.Ss} step={0.001} min={0} allowNull placeholder="from the district" onChange={(v) => set({ Ss: v, province: "", district: "" })} /></Field>
          <Field label="S1 (g)"><Num value={p.S1} step={0.001} min={0} allowNull placeholder="from the district" onChange={(v) => set({ S1: v, province: "", district: "" })} /></Field>
          <Field label="Site class (ชั้นดิน)"><Select value={p.site_class} onChange={(v) => set({ site_class: v })} options={[
            ["A", "A: hard rock"], ["B", "B: rock"], ["C", "C: very dense soil"], ["D", "D: stiff soil (default when unknown)"], ["E", "E: soft soil"]]} /></Field>
        </div>
      ) : p.mode === "basin" ? (
        <div className="grid grid-cols-3 gap-2 mb-2">
          <Field label="Zone (โซน)"><Select value={String(p.zone ?? "")} onChange={(v) => set({ zone: v ? +v : null, province: "", district: "" })}
            options={[["", "Choose…"], ...Array.from({ length: 10 }, (_, k) => [String(k + 1), `Zone ${k + 1}`] as [string, string])]} /></Field>
          <div className="col-span-2 text-ink-400 self-end pb-1">Design spectrum of Tables 1.4-4 and 1.4-5. It includes the soft soil, so no site class is needed.</div>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-2 mb-2">
          <div className="col-span-2"><Field label="Period T (s) and Sa (g), one pair per line">
            <textarea className="input h-24 font-mono" value={text} placeholder={"0.0  Sa\n0.2  Sa\n1.0  Sa\n2.0  Sa"} onChange={(e) => { setText(e.target.value); setRes(null); }} /></Field></div>
          <div className="text-ink-400">Type or paste a design spectrum, for the damping of the building. It is used as it is. Points read: <span className="num text-ink-200">{parseSpectrum(text).length}</span></div>
        </div>
      )}
      <div className="grid grid-cols-3 gap-2 mb-2">
        <Field label="Importance I (ความสำคัญ)"><Select value={String(p.I)} onChange={(v) => set({ I: +v })} options={[["1", "I, II: 1.0, ordinary"], ["1.25", "III: 1.25, assembly, schools"], ["1.5", "IV: 1.5, hospitals, essential"]]} /></Field>
        <div className="col-span-2"><Field label="Lateral system (ระบบโครงสร้าง)"><Select value={p.system} onChange={(v) => set({ system: v, R: null, Cd: null, omega0: null })}
          options={[["auto", "Auto: ordinary frame of the column material"], ...Object.entries(systems).map(([k, v]) => [k, `${v.name}, R ${v.R} [${allowedText(v.allowed)}]`] as [string, string])]} />
          <div className="mt-0.5 text-[10px]">[ ] = design categories where Table 2.3-1 allows it; * = height limit and 1.4 E in ง</div></Field></div>
        <Field label="R"><Num value={p.R ?? sys?.R ?? null} step={0.5} min={1} allowNull placeholder="auto" onChange={(v) => set({ R: v })} /></Field>
        <Field label="Cd"><Num value={p.Cd ?? sys?.Cd ?? null} step={0.5} min={1} allowNull placeholder="auto" onChange={(v) => set({ Cd: v })} /></Field>
        <Field label="Live load in W (%)"><Num value={p.live_share * 100} step={5} min={0} max={100} onChange={(v) => set({ live_share: (v ?? 0) / 100 })} /></Field>
        <Field label="Period T"><Select value={typeof p.period === "number" ? "given" : p.period} onChange={(v) => set({ period: v === "given" ? 0.5 : v })}
          options={[["approx", "0.02H concrete, 0.03H steel"], ["analysis", "From the model, max 1.5 Ta"], ["given", "Given"]]} /></Field>
        {typeof p.period === "number" && <Field label="T (s)"><Num value={p.period} step={0.05} min={0.05} onChange={(v) => set({ period: v ?? 0.5 })} /></Field>}
        <Field label="Drift limit Δ/h" hint="Table 2.11-1. Up to 4 storeys with partitions, ceilings and cladding made to follow the drift: 0.025, 0.020, 0.015 for I-II, III, IV.">
          <Num value={p.drift_limit} step={0.005} min={0.005} allowNull placeholder={`${driftLimit(p.I)} (Table 2.11-1)`} onChange={(v) => set({ drift_limit: v })} /></Field>
        <Field label="Damping (ความหน่วง)"><Select value={String(p.damping)} onChange={(v) => set({ damping: v === "auto" ? "auto" : (+v as 5 | 2.5) })}
          options={[["auto", "Auto: steel 2.5 %, concrete 5 %"], ["5", "5 %"], ["2.5", "2.5 %"]]} /></Field>
        <Field label="Ground level z (m)"><Num value={p.ground_z} step={0.5} allowNull placeholder="auto" onChange={(v) => set({ ground_z: v })} /></Field>
      </div>
      <div className="space-y-1 mb-2">
        {chk("torsion", "Accidental torsion: storey forces 5 % off the centre of mass, both sides")}
        {tri("orthogonal", "100 % of one direction with 30 % of the other", "category ง")}
        {tri("vertical", "Vertical effect ± 0.2·S_DS·D (ASCE 7, not in the DPT text)", "ASCE 7 only")}
        {chk("replace", `Replace the model's existing seismic cases (${model.load_cases.filter((c) => c.type === "seismic").map((c) => c.id).join(", ") || "none"})`)}
      </div>
      <button className="btn w-full mb-2" disabled={busy || !ready} onClick={run}>{busy ? "Calculating…" : ready ? "Calculate seismic forces" : p.mode === "spectral" ? "Choose the province and district first" : p.mode === "basin" ? "Choose the zone first" : "Type the spectrum first"}</button>
      {err && <ErrorBox>{err}</ErrorBox>}
      {w && (
        <>
          <Head tag="CALCULATED">{w.system_name}</Head>
          <div className="grid grid-cols-4 gap-1 mb-2 text-center">
            {([["S_DS / S_D1 (g)", `${w.SDS.toFixed(3)} / ${w.SD1.toFixed(3)}`], ["Fa / Fv · damping", `${w.Fa != null ? `${w.Fa.toFixed(2)} / ${w.Fv!.toFixed(2)}` : "–"} · ${w.damping} %`], ["Design category (ประเภทการออกแบบ)", w.category_th],
              ["Seismic weight W", `${u.f("force", w.W)} ${u.u("force")}`]] as [string, string][]).map(([k, v]) => (
              <div key={k} className="rounded bg-ink-800/80 py-1"><div className="num text-[12px] text-ink-200">{v}</div><div className="text-[10px] text-ink-400">{k}</div></div>
            ))}
          </div>
          <table className="w-full mb-2">
            <tbody>{w.checks.map((c) => (
              <tr key={c.key} className="border-t border-ink-800 align-top">
                <td className="py-0.5 pr-2 whitespace-nowrap text-ink-200">{c.name} <span className="text-ink-400">[{c.clause}]</span></td>
                <td className="py-0.5 pr-2 whitespace-nowrap"><span className={`tag ${STATUS[c.status][1]}`}>{STATUS[c.status][0]}</span></td>
                <td className={`py-0.5 ${c.status === "fail" ? "text-red-200" : "text-ink-300"}`}>{c.text}</td></tr>
            ))}</tbody>
          </table>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400"><th className="text-left font-normal">Direction</th>{["T (s)", "T model (s)", "Sa (g)", "Cs", "k", `V (${u.u("force")})`].map((h) => <th key={h} className="text-right font-normal">{h}</th>)}</tr></thead>
            <tbody>{w.dirs.map((d) => (
              <tr key={d.dir} className="border-t border-ink-800"><td>{d.dir}</td>
                {[d.T.toFixed(2), d.T_model != null ? d.T_model.toFixed(2) : "–", d.Sa.toFixed(3), d.Cs.toFixed(4), d.k.toFixed(2), u.f("force", d.V)].map((v, i) => <td key={i} className="num text-right text-ink-300">{v}</td>)}</tr>
            ))}</tbody>
          </table>
          <div className="text-ink-300 mb-0.5">Storey forces and drift (Δ = Cd·δe/I, {w.params.drift_stiffness ? `stiffness × ${w.params.drift_stiffness}` : "cracked concrete to cl. 2.8.3"})</div>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400">{["z (m)", `W (${u.u("force")})`, `Fx (${u.u("force")})`, `Fy (${u.u("force")})`].map((h) => <th key={h} className="text-right font-normal">{h}</th>)}</tr></thead>
            <tbody>{[...w.storeys].reverse().map((d) => (
              <tr key={d.z} className="border-t border-ink-800">{[d.z.toFixed(2), u.f("force", d.W), u.f("force", d.Fx), u.f("force", d.Fy)].map((v, i) => <td key={i} className="num text-right text-ink-300">{v}</td>)}</tr>
            ))}</tbody>
          </table>
          <table className="w-full mb-2">
            <thead><tr className="text-ink-400">{["Storey top z (m)", "Direction", "Column", "Drift (mm)", "Δ/h", "Limit"].map((h, i) => <th key={h} className={`font-normal ${i > 2 || i === 0 ? "text-right" : "text-left pl-3"}`}>{h}</th>)}<th /></tr></thead>
            <tbody>{[...w.drift].reverse().map((d) => (
              <tr key={`${d.z}${d.dir}`} className="border-t border-ink-800 text-ink-300">
                <td className="num text-right">{d.z.toFixed(2)}</td><td className="pl-3">{d.dir}</td><td className="font-mono pl-3">{d.element}</td><td className="num text-right">{(d.drift * 1000).toFixed(1)}</td>
                <td className="num text-right">{d.ratio.toFixed(4)}</td><td className="num text-right">{d.limit.toFixed(3)}</td><td className={`num text-right ${d.util > 1 ? "text-red-300" : "text-emerald-300"}`}>{(d.util * 100).toFixed(0)}%</td></tr>
            ))}</tbody>
          </table>
          <Notes items={w.notes} />
        </>
      )}
      <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
        <button className="btn flex-1" onClick={onDone}>Cancel</button>
        <button className="btn-primary flex-1" disabled={!res || busy} onClick={apply}>Add {w ? `${w.cases.length} seismic cases, ${w.n_combinations} combinations` : "seismic load cases"}</button>
      </div>
    </>
  );
}
