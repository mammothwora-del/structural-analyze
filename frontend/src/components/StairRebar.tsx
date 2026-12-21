import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Model, SlabBars, StairOptions, StairResult } from "../lib/types";
import { useStore } from "../store";
import { Checks, KG, pct, tone } from "./rebarCommon";

const BAR_SIZES = ["DB10", "DB12", "DB16", "DB20"];
const bs = (b: { bar: string; s: number }) => {
  const m = (b.s / 100).toFixed(3);
  return `${b.bar} @ ${m.endsWith("0") ? m.slice(0, -1) : m}`;
};
const km = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(2)} (${(v * KG).toFixed(0)})`);

/** Stair reinforcement: each flight with its half landing spans from the floor beam to the landing beam. */
export function StairTab({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [opt, setOpt] = useState<Partial<StairOptions>>(model.stair_design ?? {});
  const [res, setRes] = useState<StairResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const run = async (o: Partial<StairOptions>) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.stairs(model, o);
      setRes(r); setOpt(r.options); setOpen((p) => p ?? r.groups[0]?.name ?? null);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { s.editModel((m) => { m.stair_design = { ...opt }; }); run(opt); };
  const num = (k: keyof StairOptions, label: string, scale: number, step: number) => (
    <label key={k} className="text-ink-400">{label}
      <input className="input mt-0.5" type="number" step={step}
        value={opt[k] == null ? "" : +((opt[k] as number) * scale).toFixed(2)}
        onChange={(e) => setOpt({ ...opt, [k]: (+e.target.value || 0) / scale })} />
    </label>
  );
  const bars = opt.bars ?? ["DB10", "DB12", "DB16"];
  return (
    <>
      <div className="text-ink-500 mb-2">Each flight with its half of the landing spans along the run from the floor beam to the landing beam. Waist thickness comes from the model. Moments: shell FEM (Wood-Armer, averaged across the flight) and a simply supported hand check on the horizontal span; by default the larger is used, because in the FEM the flight also acts as an inclined strut. EIT 1008-38 / ACI 318-95 strength design. Options below are starting values, not a design.</div>
      <div className="font-semibold text-ink-200 mb-1">Stairs <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <label className="text-ink-400">Bar grade
          <select className="input mt-0.5" value={opt.grade ?? "SD40"} onChange={(e) => setOpt({ ...opt, grade: e.target.value as StairOptions["grade"] })}>
            {["SD40", "SD30", "SD50", "SR24"].map((g) => <option key={g}>{g}</option>)}
          </select>
        </label>
        <label className="text-ink-400">Design moments
          <select className="input mt-0.5" value={opt.moments ?? "max"} onChange={(e) => setOpt({ ...opt, moments: e.target.value as StairOptions["moments"] })}>
            <option value="max">Larger of FEM and simply supported</option><option value="fem">FEM only</option>
          </select>
        </label>
        {num("cover", "Clear cover (mm)", 1000, 5)}
        {num("top_ext", "Top bars past beam face (× clear span)", 1, 0.05)}
        {num("s_min", "Min. bar spacing (mm)", 1000, 25)}
        {num("s_max", "Max. bar spacing (mm)", 1000, 25)}
        <label className="text-ink-400">Distribution bar
          <select className="input mt-0.5" value={opt.dist_bar ?? "DB10"} onChange={(e) => setOpt({ ...opt, dist_bar: e.target.value })}>
            {["DB10", "DB12"].map((g) => <option key={g}>{g}</option>)}
          </select>
        </label>
      </div>
      <div className="text-ink-400 mb-2">Main bar sizes to choose from:
        {BAR_SIZES.map((b) => (
          <label key={b} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={bars.includes(b)}
            onChange={(e) => setOpt({ ...opt, bars: e.target.checked ? [...bars, b] : bars.filter((x) => x !== b) })} />{b}</label>
        ))}
      </div>
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
      {busy && !res && <div className="text-ink-400 mb-2">Designing stairs…</div>}
      {res && res.summary.n === 0 && !res.not_covered.length && <div className="text-ink-400 mb-2">This model has no stair slabs (flights and landings in shell slab mode).</div>}
      {res && (res.summary.n > 0 || res.not_covered.length > 0) && (
        <>
          <div className="flex items-center justify-between mb-1 mt-1">
            <span className="font-semibold text-ink-200">{res.summary.n_strips} flights in {res.summary.n} types · ok {res.summary.ok} · fail {res.summary.fail}{res.summary.n_not_covered ? ` · not covered ${res.summary.n_not_covered}` : ""}</span>
            <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>
          </div>
          {res.not_covered.map((n) => <div key={n.id} className="text-amber-300">⚠ {n.label}: {n.reason}</div>)}
          <table className="w-full mb-2">
            <tbody>
              {res.groups.map((g) => {
                const G = g.geometry, c = g.comparison;
                return [
                  <tr key={g.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => setOpen(open === g.name ? null : g.name)}>
                    <td className="text-ink-200">{open === g.name ? "▾" : "▸"} {g.name} · flight {G.Lf.toFixed(2)} + landing {G.Ld.toFixed(2)} m · waist {(g.t * 1000).toFixed(0)} mm</td>
                    <td className="text-ink-400">B {bs(g.rebar.bot)} · T {bs(g.rebar.top0)} / {bs(g.rebar.top1)} · dist. {bs(g.rebar.dist)}</td>
                    <td className="text-ink-500">{g.members.length} flights</td>
                    <td className={`num text-right ${tone(g)}`}>{pct(g.util)}</td>
                  </tr>,
                  open === g.name && (
                    <tr key={`${g.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                      <div className="text-ink-500 mb-1">{g.labels.join(", ")} · width {G.width.toFixed(2)} m · rise {G.rise.toFixed(2)} m · {G.angle.toFixed(1)}°{G.n_risers ? ` · ${G.n_risers} risers ${((G.riser ?? 0) * 1000).toFixed(0)} / going ${((G.going ?? 0) * 1000).toFixed(0)} mm` : ""} · fc' {g.fc.toFixed(0)} ksc · {g.grade}</div>
                      {g.flags.map((f, k) => <div key={k} className={f.level === "warn" ? "text-amber-200/80" : "text-ink-500"}>{f.level === "info" ? "ℹ" : "⚠"} {f.text}</div>)}
                      {g.figures && Object.entries(g.figures).map(([v, svg]) => <div key={v} className="rounded bg-white p-1 my-1.5" dangerouslySetInnerHTML={{ __html: svg }} />)}
                      <table className="w-full mb-1">
                        <thead><tr className="text-ink-500"><th className="text-left font-normal">kN·m/m (kg-m/m), kN/m</th><th className="text-right font-normal">Simply supported (hand)</th><th className="text-right font-normal">FEM</th><th className="text-right font-normal">Used</th></tr></thead>
                        <tbody className="text-ink-300">
                          <tr className="border-t border-ink-800"><td>Positive moment</td><td className="num text-right">{km(c.M_hand)}</td><td className="num text-right">{km(c.M_fem)}</td><td className="num text-right">{km((g.rebar.bot as SlabBars).Mu)}</td></tr>
                          <tr className="border-t border-ink-800"><td>Negative at floor beam / landing beam</td><td className="num text-right">0 (pinned)</td><td className="num text-right">{km(c.neg0_fem)} / {km(c.neg1_fem)}</td><td className="num text-right">{km(g.rebar.top0.Mu)} / {km(g.rebar.top1.Mu)}</td></tr>
                          <tr className="border-t border-ink-800"><td>Shear at the beam faces</td><td className="num text-right">{c.V_hand.toFixed(1)}</td><td className="num text-right">{c.V_fem == null ? "–" : c.V_fem.toFixed(1)}</td><td></td></tr>
                          {c.N_fem != null && <tr className="border-t border-ink-800"><td>FEM axial compression along the flight (strut action)</td><td></td><td className="num text-right">{c.N_fem.toFixed(1)}</td><td></td></tr>}
                        </tbody>
                      </table>
                      {c.wf != null && <div className="text-ink-500 mb-1">Hand check loads per plan area ({c.combo}): flight {c.wf.toFixed(2)} kN/m², landing {(c.wl ?? 0).toFixed(2)} kN/m²; reactions {(c.R0 ?? 0).toFixed(1)} / {(c.R1 ?? 0).toFixed(1)} kN/m; largest moment at {(c.x ?? 0).toFixed(2)} m from the floor beam.</div>}
                      <Checks checks={g.checks} />
                    </td></tr>
                  ),
                ];
              })}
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
