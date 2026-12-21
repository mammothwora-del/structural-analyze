import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Model, SlabBars, SlabComparison, SlabGroup, SlabOptions, SlabResult } from "../lib/types";
import { useStore } from "../store";
import { Checks, KG, pct, tone } from "./rebarCommon";

const BAR_SIZES = ["DB10", "DB12", "DB16", "DB20"];
const bar = (b: SlabBars) => `${b.bar} @ ${(b.s / 100).toFixed(3).replace(/0$/, "")}`;
const km = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(2)} (${(v * KG).toFixed(0)})`);

function Comparison({ g }: { g: SlabGroup }) {
  if (!g.comparison.length) return <div className="text-ink-500 mb-1">No coefficient-method hand check for this support layout.</div>;
  const cf = g.coef;
  const row = (c: SlabComparison) => c.dir === "cantilever"
    ? [<td key="a">cantilever, top</td>, <td key="b" className="num text-right">w L²/2 = {km(c.neg_coef)}</td>, <td key="c" className="num text-right">{km(c.neg_fem)}</td>]
    : [
      <td key="a">{c.dir} span</td>,
      <td key="b" className="num text-right">+ {c.pos_C?.toFixed(3)} → {km(c.pos_coef)}<br />− {c.neg_cont ? `cont. ${c.neg_cont.C.toFixed(3)} → ${km(c.neg_cont.M)}` : ""}{c.neg_cont && c.neg_disc ? " · " : ""}{c.neg_disc ? `disc. ${c.neg_disc.C.toFixed(3)} → ${km(c.neg_disc.M)}` : ""}</td>,
      <td key="c" className="num text-right">+ {km(c.pos_fem)}<br />− {km(c.neg_fem)}</td>,
    ];
  return (
    <>
      <div className="text-ink-400 mt-1">Moments kN·m/m (kg-m/m){cf?.case ? ` · coefficient method case ${cf.case} (${cf.case_text}), m = S/L = ${cf.m?.toFixed(2)}` : ""} · w = {g.w.value.toFixed(2)} kN/m² ({(g.w.value * KG).toFixed(0)} kg/m², {g.w.combo})</div>
      <table className="w-full mb-1">
        <thead><tr className="text-ink-500"><th className="text-left font-normal"></th><th className="text-right font-normal">Coefficients (hand check)</th><th className="text-right font-normal">FEM strip average{g.source === "fem" ? " (used)" : ""}</th></tr></thead>
        <tbody>{g.comparison.map((c) => <tr key={c.dir} className="border-t border-ink-800 text-ink-300">{row(c)}</tr>)}</tbody>
      </table>
    </>
  );
}

/** Slab reinforcement per panel type: FEM strip moments with the coefficient method shown alongside. */
export function SlabTab({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [opt, setOpt] = useState<Partial<SlabOptions>>(model.slab_design ?? {});
  const [res, setRes] = useState<SlabResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const run = async (o: Partial<SlabOptions>) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.slabs(model, o);
      setRes(r); setOpt(r.options); setOpen((p) => p ?? r.groups[0]?.name ?? null);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { if (model.slabs?.length) run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { s.editModel((m) => { m.slab_design = { ...opt }; }); run(opt); };
  const num = (k: keyof SlabOptions, label: string, scale: number, step: number) => (
    <label key={k} className="text-ink-400">{label}
      <input className="input mt-0.5" type="number" step={step}
        value={opt[k] == null ? "" : +((opt[k] as number) * scale).toFixed(2)}
        onChange={(e) => setOpt({ ...opt, [k]: (+e.target.value || 0) / scale })} />
    </label>
  );
  const bars = opt.bars ?? ["DB10", "DB12", "DB16"];
  if (!model.slabs?.length) return (
    <>
      <div className="text-ink-400 mb-2">This model has no slabs.</div>
      <button className="btn w-full" onClick={onDone}>Close</button>
    </>
  );
  return (
    <>
      <div className="text-ink-500 mb-2">Slab thicknesses come from the model. Design moments are the shell FEM moments averaged over the middle strip of each panel; the coefficient method (EIT / ACI 318-63 Method 2) is shown alongside as a hand check. EIT 1008-38 / ACI 318-95 strength design. Options below are starting values, not a design.</div>
      <div className="font-semibold text-ink-200 mb-1">Slabs <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <label className="text-ink-400">Bar grade
          <select className="input mt-0.5" value={opt.grade ?? "SD40"} onChange={(e) => setOpt({ ...opt, grade: e.target.value as SlabOptions["grade"] })}>
            {["SD40", "SD30", "SD50", "SR24"].map((g) => <option key={g}>{g}</option>)}
          </select>
        </label>
        <label className="text-ink-400">Design moments
          <select className="input mt-0.5" value={opt.moments ?? "fem"} onChange={(e) => setOpt({ ...opt, moments: e.target.value as SlabOptions["moments"] })}>
            <option value="fem">FEM strip moments</option><option value="max">Larger of FEM and coefficients</option>
          </select>
        </label>
        {num("cover", "Clear cover (mm)", 1000, 5)}
        {num("s_min", "Min. bar spacing (mm)", 1000, 25)}
        {num("s_max", "Max. bar spacing (mm)", 1000, 25)}
        {num("top_ext", "Top bars past support face (× clear span)", 1, 0.05)}
        {num("strip", "Middle strip (× panel width)", 1, 0.05)}
      </div>
      <div className="text-ink-400 mb-2">Bar sizes to choose from:
        {BAR_SIZES.map((b) => (
          <label key={b} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={bars.includes(b)}
            onChange={(e) => setOpt({ ...opt, bars: e.target.checked ? [...bars, b] : bars.filter((x) => x !== b) })} />{b}</label>
        ))}
      </div>
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
      {busy && !res && <div className="text-ink-400 mb-2">Designing slabs…</div>}
      {res && (
        <>
          <div className="flex items-center justify-between mb-1 mt-1">
            <span className="font-semibold text-ink-200">{res.summary.n_panels} panels in {res.summary.n} types · ok {res.summary.ok} · fail {res.summary.fail}{res.summary.n_not_covered ? ` · not covered ${res.summary.n_not_covered} panels` : ""}{res.fem ? "" : " · no FEM: coefficient moments (ASSUMED)"}</span>
            <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>
          </div>
          {res.not_covered.map((n) => <div key={n.id} className="text-amber-300">⚠ {n.label}: {n.reason}</div>)}
          <table className="w-full mb-2">
            <tbody>
              {res.groups.map((g) => [
                <tr key={g.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => setOpen(open === g.name ? null : g.name)}>
                  <td className="text-ink-200">{open === g.name ? "▾" : "▸"} {g.name} · {g.S.toFixed(2)}×{g.L.toFixed(2)} m · t {(g.t * 1000).toFixed(0)} mm · {g.kind}</td>
                  <td className="text-ink-400">short: B {bar(g.rebar.S_bot)} / T {bar(g.rebar.S_top)} · long: B {bar(g.rebar.L_bot)} / T {bar(g.rebar.L_top)}</td>
                  <td className="text-ink-500">{g.members.length} panels</td>
                  <td className={`num text-right ${tone(g)}`}>{pct(g.util)}</td>
                </tr>,
                open === g.name && (
                  <tr key={`${g.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                    <div className="text-ink-500 mb-1">{g.labels.join(", ")} · fc' {g.fc.toFixed(0)} ksc · {g.grade} · cover {(g.cover * 10).toFixed(0)} mm · moments from {g.source === "fem" ? "FEM" : g.source === "max" ? "larger of FEM and coefficients" : "coefficients (ASSUMED)"}</div>
                    {g.flags.map((f, k) => <div key={k} className={f.level === "warn" ? "text-amber-200/80" : "text-ink-500"}>{f.level === "info" ? "ℹ" : "⚠"} {f.where ? `${f.where}: ` : ""}{f.text}</div>)}
                    {g.figures && (
                      <div className="grid grid-cols-2 gap-1.5 my-1.5 items-start">
                        <div className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: g.figures.plan }} />
                        <div className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: g.figures.section }} />
                      </div>
                    )}
                    <Comparison g={g} />
                    <Checks checks={g.checks} />
                  </td></tr>
                ),
              ])}
            </tbody>
          </table>
          <ul className="list-disc pl-4 space-y-0.5 text-ink-500 mb-2">{res.notes.map((n, k) => <li key={k}>{n}</li>)}</ul>
        </>
      )}
      <div className="flex gap-2">
        <button className="btn flex-1" onClick={onDone}>Close</button>
        <button className="btn-primary flex-1" disabled={busy} onClick={save}>{busy ? "Designing…" : "Save options to the model and design"}</button>
      </div>
    </>
  );
}
