import { useEffect, useRef, useState } from "react";
import { post, postBlob } from "../../lib/api";
import { useStore } from "../../store";
import { CheckTable, ErrorBox, Field, Head, Notes, Num, openSheet, Select, sheetInfo, type ToolCheck } from "./kit";

interface Pile { x: number; s: number }
interface WallInputs {
  H: number; Df: number; t_top: number; t_bot: number; batter: "front" | "back"; tb: number; toe: number; heel: number;
  key: boolean; key_b: number; key_h: number; key_x: number | null;
  gamma: number; gamma_sat: number; phi: number; beta: number; q: number; hw: number | null;
  foundation: "soil" | "piles"; qa: number; mu: number; ca: number; passive: boolean; passive_factor: number; gamma_f: number; phi_f: number; c_f: number;
  toe_soil: "bearing" | "all" | "none"; piles: Pile[]; pile_size: number; pile_safe: number; pile_tension: number; pile_lateral: number;
  heel_bearing: "count" | "neglect"; fs_ot: number; fs_sl: number; full_contact: boolean; fc: number; grade: string;
  cover_stem: number; cover_top: number; cover_bot: number;
}
type WallCheck = ToolCheck & { combo: string };
interface WallCase { id: "A" | "B"; N: number; MR: number; Mo: number; H: number; e: number; fs_ot: number; fs_sl: number; bearing: { q0: number | null; q1: number | null; contact: number } }
interface WallResult {
  inputs: WallInputs; geometry: { B: number; Ht: number }; Ka: number; cases: WallCase[]; stability: WallCheck[]; strength: WallCheck[];
  schedule: { mark: string; where: string; where_th: string; label: string; As: number; kg_per_m: number }[];
  quantities: { concrete: number; steel: number }; warnings: string[]; notes: string[]; util: number; status: "ok" | "fail";
  section_svg: string; pressure_svg: string; suggested?: boolean;
}

const KEY = "wallTool";
const stored = (): Partial<WallInputs> => { try { return JSON.parse(localStorage.getItem(KEY) ?? "{}") ?? {}; } catch { return {}; } };
/** The server's example values: it fills every input that is not sent. */
const defaults = () => post<WallResult>("/api/tools/retaining-wall", { inputs: {} }).then((r) => r.inputs);
const withCase = (c: WallCheck[]) => c.map((x) => ({ ...x, where: x.combo || undefined }));
const GRADES: [string, string][] = [["SD30", "SD30"], ["SD40", "SD40"], ["SD50", "SD50"]];

/** RC cantilever retaining wall: inputs on the left, drawing, checks and bars on the right. Needs no model (server: retaining_wall.py). */
export function WallTool({ onDone }: { onDone: () => void }) {
  const units = useStore((s) => s.units);
  const [p, setP] = useState<WallInputs | null>(null);
  const [res, setRes] = useState<WallResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = useRef(0);

  useEffect(() => {
    defaults().then((d) => setP({ ...d, ...stored() })).catch((e) => setErr((e as Error).message));
  }, []);

  const calc = async (inputs: WallInputs, suggest = false) => {
    const id = ++run.current;
    setBusy(true);
    try {
      const r = await post<WallResult>("/api/tools/retaining-wall", { inputs, suggest });
      if (id !== run.current) return;                    // a newer calculation is on its way
      setRes(r); setErr(null);
      if (suggest) setP(r.inputs);
    } catch (e) { if (id === run.current) { setErr((e as Error).message); setRes(null); } } finally { if (id === run.current) setBusy(false); }
  };
  useEffect(() => {
    if (!p) return;
    try { localStorage.setItem(KEY, JSON.stringify(p)); } catch { /* private window: keep going */ }
    if (res?.suggested && res.inputs === p) return;       // these are the numbers just calculated
    const t = setTimeout(() => calc(p), 350);
    return () => clearTimeout(t);
  }, [p]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!p) return <div className="text-ink-400">{err ? <ErrorBox>{err}</ErrorBox> : "Loading…"}</div>;
  const set = <K extends keyof WallInputs>(k: K, v: WallInputs[K]) => setP({ ...p, [k]: v });
  const num = (k: keyof WallInputs, label: string, step: number, hint?: string) => (
    <Field label={label} hint={hint}><Num value={p[k] as number} step={step} min={0} onChange={(v) => v != null && set(k, v as never)} /></Field>
  );
  const check = (k: keyof WallInputs, label: string) => (
    <label className="flex items-start gap-2 cursor-pointer mt-1.5"><input type="checkbox" className="mt-0.5" checked={p[k] as boolean} onChange={(e) => set(k, e.target.checked as never)} /><span>{label}</span></label>
  );
  const piles = p.foundation === "piles";
  const setPile = (k: number, v: Partial<Pile>) => set("piles", p.piles.map((x, i) => (i === k ? { ...x, ...v } : x)));
  const sheet = async () => {
    try { await openSheet("retaining-wall", () => postBlob("/api/tools/retaining-wall/sheet", { inputs: p, info: sheetInfo() })); } catch (e) { setErr((e as Error).message); }
  };
  const n1 = (v: number | null, d = 2) => (v == null ? "–" : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));

  return (
    <div className="grid grid-cols-[270px_1fr] gap-4">
      <div>
        <button className="btn w-full" disabled={busy || piles} title={piles ? "Only for a base on soil: the pile layout is your choice" : undefined}
          onClick={() => calc(p, true)}>Suggest dimensions (เสนอขนาดเริ่มต้น)</button>
        <div className="text-[11px] text-ink-400 mt-1">Narrowest base that passes every check here, with your soil values. A starting proposal: review it.</div>
        <Head tag="INPUT">Wall (กำแพง), m</Head>
        <div className="grid grid-cols-2 gap-2">
          {num("H", "Retained height H", 0.1, "From the ground in front to the top of the wall")}
          {num("Df", "Underside of base Df", 0.1, "Depth of the underside of the base below the ground in front")}
          {num("t_top", "Stem, top", 0.05)}{num("t_bot", "Stem, bottom", 0.05)}
          {num("toe", "Toe (front)", 0.05)}{num("heel", "Heel (earth side)", 0.05)}
          {num("tb", "Base thickness", 0.05)}
          <Field label="Sloping face"><Select value={p.batter} onChange={(v) => set("batter", v)} options={[["front", "Front"], ["back", "Earth side"]]} /></Field>
        </div>
        {check("key", "Shear key under the base (เดือย)")}
        {p.key && <div className="grid grid-cols-2 gap-2 mt-1">{num("key_b", "Key width", 0.05)}{num("key_h", "Key depth", 0.05)}
          <Field label="Key from the toe end" hint="Front face of the key, measured from the toe end. Empty = under the stem.">
            <Num value={p.key_x} allowNull step={0.05} min={0} placeholder="under the stem" onChange={(v) => set("key_x", v)} /></Field></div>}
        <Head tag="INPUT">Backfill (ดินถม)</Head>
        <div className="grid grid-cols-2 gap-2">
          {num("gamma", "Unit weight, t/m³", 0.05)}{num("phi", "Friction angle φ, °", 1)}
          {num("beta", "Ground slope β, °", 1)}{num("q", "Surcharge, kg/m²", 100)}
          <Field label="Water level, m" hint="Height of the water behind the wall above the underside of the base. Empty = drained, no water.">
            <Num value={p.hw} allowNull step={0.1} min={0} placeholder="no water" onChange={(v) => set("hw", v)} /></Field>
          {p.hw ? num("gamma_sat", "Saturated, t/m³", 0.05) : null}
        </div>
        <Head tag="INPUT">Foundation (ฐานราก)</Head>
        <Select value={p.foundation} onChange={(v) => set("foundation", v)} options={[["soil", "On soil (ฐานแผ่)"], ["piles", "On piles (เสาเข็ม)"]]} />
        {!piles ? (
          <div className="grid grid-cols-2 gap-2 mt-2">
            {num("qa", "Bearing qa, t/m²", 1, "Allowable bearing pressure of the soil")}{num("mu", "Base friction μ", 0.05, "μ = tan δ between the base and the soil")}
            {num("ca", "Adhesion, t/m²", 0.1)}
            {num("fs_ot", "FS overturning", 0.1)}{num("fs_sl", "FS sliding", 0.1)}
          </div>
        ) : (
          <>
            <table className="w-full mt-2">
              <thead><tr className="text-ink-400"><th className="text-left font-normal">Row, from the toe (m)</th><th className="text-left font-normal">Spacing along wall (m)</th><th /></tr></thead>
              <tbody>{p.piles.map((r, k) => (
                <tr key={k}><td className="pr-1 py-0.5"><Num value={r.x} step={0.05} min={0} onChange={(v) => v != null && setPile(k, { x: v })} /></td>
                  <td className="pr-1"><Num value={r.s} step={0.1} min={0} onChange={(v) => v != null && setPile(k, { s: v })} /></td>
                  <td><button className="btn" aria-label={`Remove pile row ${k + 1}`} disabled={p.piles.length < 3} onClick={() => set("piles", p.piles.filter((_, i) => i !== k))}>✕</button></td></tr>))}</tbody>
            </table>
            <button className="btn mt-1" onClick={() => set("piles", [...p.piles, { x: +(p.toe + p.t_bot + p.heel / 2).toFixed(2), s: 1 }])}>Add a pile row</button>
            <div className="grid grid-cols-2 gap-2 mt-2">
              {num("pile_size", "Pile size, m", 0.01)}{num("pile_safe", "Safe load, t/pile", 1)}
              {num("pile_tension", "Safe uplift, t/pile", 0.5)}{num("pile_lateral", "Safe horizontal, t/pile", 0.1)}
            </div>
          </>
        )}
        {check("passive", "Count passive pressure in front (แรงดันดินเชิงรับ)")}
        {p.passive && <div className="grid grid-cols-2 gap-2 mt-1">{num("passive_factor", "Used fraction, 0 to 1", 0.1)}{num("phi_f", "φ of that soil, °", 1)}{num("gamma_f", "Unit weight, t/m³", 0.05)}{num("c_f", "Cohesion, t/m²", 0.1)}</div>}
        <Head tag="INPUT">Concrete and bars</Head>
        <div className="grid grid-cols-2 gap-2">
          {num("fc", "fc′, ksc", 10)}
          <Field label="Main bars"><Select value={p.grade} onChange={(v) => set("grade", v)} options={GRADES} /></Field>
          {num("cover_stem", "Cover, stem, m", 0.005)}{num("cover_bot", "Cover, base bottom, m", 0.005)}
        </div>
        <div className="mt-2"><Field label="Heel strength"><Select value={p.heel_bearing} onChange={(v) => set("heel_bearing", v)}
          options={[["count", "Count the bearing pressure"], ["neglect", "Neglect it (conservative)"]]} /></Field></div>
        <button className="btn mt-3 w-full" onClick={() => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } defaults().then(setP).catch((e) => setErr((e as Error).message)); }}>Back to the example values</button>
      </div>

      <div className={busy ? "opacity-70" : ""}>
        {err && <ErrorBox>{err}</ErrorBox>}
        {res && (
          <>
            <div className="flex items-center gap-2 mb-2">
              <span className={`tag whitespace-nowrap ${res.status === "ok" ? "bg-emerald-500/15 text-emerald-300" : "bg-red-500/15 text-red-300"}`}>{res.status === "ok" ? "PASSES THE CHECKS LISTED" : "FAILS"}</span>
              <span className="text-ink-300">highest ratio {(res.util * 100).toFixed(0)}% · base {n1(res.geometry.B)} m · concrete {n1(res.quantities.concrete)} m³ and steel {n1(res.quantities.steel, 0)} kg per metre of wall</span>
            </div>
            <div className="rounded border border-ink-700 bg-white p-1" dangerouslySetInnerHTML={{ __html: res.section_svg }} />
            {res.warnings.map((w) => <div key={w} className="my-2 rounded border border-amber-500/40 bg-amber-500/10 p-1.5 text-amber-200">{w}</div>)}
            <Head tag="CALCULATED">Stability, service loads (เสถียรภาพ)</Head>
            <CheckTable checks={withCase(res.stability)} />
            <div className="text-ink-400">Ka = {n1(res.Ka, 3)} · case A: surcharge behind the wall only; case B: also on the heel. {!piles && res.cases.map((c) => `Case ${c.id}: N ${n1(c.N)} t, H ${n1(c.H)} t, e ${n1(c.e)} m, bearing ${n1(c.bearing.q0)} (toe) to ${n1(c.bearing.q1)} (heel) t/m². `)}</div>
            <div className="mt-2 rounded border border-ink-700 bg-white p-1" dangerouslySetInnerHTML={{ __html: res.pressure_svg }} />
            <Head tag="CALCULATED">Strength, EIT 1008-38 (กำลัง)</Head>
            <CheckTable checks={withCase(res.strength)} />
            <Head tag="CALCULATED">Bars (เหล็กเสริม)</Head>
            <table className="w-full">
              <tbody>{res.schedule.map((b) => (
                <tr key={b.mark} className="border-t border-ink-800"><td className="py-0.5 num text-ink-400 w-8">({b.mark})</td><td className="text-ink-200">{b.where} <span className="text-ink-400">{b.where_th}</span></td>
                  <td className="num text-right text-ink-200">{b.label}</td><td className="num text-right text-ink-400">{n1(b.As)} cm²/m</td></tr>))}</tbody>
            </table>
            <Notes items={res.notes} />
            {units !== "MKS" && <div className="text-ink-400">This tool works in tonnes, metres and ksc whatever unit system the model uses.</div>}
          </>
        )}
        <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
          <button className="btn flex-1" onClick={onDone}>Close</button>
          <button className="btn-primary flex-1" disabled={!res || busy} onClick={sheet}>Thai calculation sheet (รายการคำนวณ)</button>
        </div>
      </div>
    </div>
  );
}
