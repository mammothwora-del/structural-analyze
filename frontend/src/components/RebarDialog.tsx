import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { FootingCheck, FootingGroup, FootingOptions, FootingResult, Model } from "../lib/types";
import { useStore } from "../store";

const BAR_SIZES = ["DB12", "DB16", "DB20", "DB25", "DB28"];
const KG = 101.97162;
const pct = (u: number | null | undefined) => (u == null ? "–" : `${(u * 100).toFixed(0)}%`);
const tone = (g: FootingGroup) => (g.status === "not_covered" ? "text-amber-300" : g.status === "fail" ? "text-red-300" : "text-emerald-300");

/** Display value of a check in Thai practice units (kg, kg-m, ksc) next to SI. */
function val(c: FootingCheck, v: number) {
  const a = Math.abs(v);
  switch (c.unit) {
    case "kN": return `${a.toFixed(1)} kN (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg)`;
    case "kN·m": return `${a.toFixed(1)} kN·m (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg-m)`;
    case "kN/m²": return `${a.toFixed(1)} kN/m² (${(a * KG / 1000).toFixed(2)} t/m²)`;
    case "ratio": return a.toFixed(4);
    case "": return a.toFixed(2);
    default: return `${a.toFixed(c.unit === "cm²" ? 2 : 1)} ${c.unit}`;
  }
}

function Checks({ checks }: { checks: FootingCheck[] }) {
  return (
    <table className="w-full mb-1">
      <tbody>
        {checks.map((c) => (
          <tr key={c.id} className="border-t border-ink-800" title={Object.entries(c.detail).map(([k, v]) => `${k}: ${typeof v === "number" ? +v.toFixed(3) : String(v)}`).join("\n")}>
            <td className="text-ink-300">{c.name} <span className="text-ink-500">[{c.clause}]</span></td>
            <td className="text-ink-500">{c.combo}{c.where ? ` · ${c.where}` : ""}</td>
            <td className="num text-right text-ink-300">{val(c, c.demand)} / {val(c, c.capacity)}</td>
            <td className={`num text-right ${c.ratio > 1 ? "text-red-300" : "text-ink-200"}`}>{(c.ratio * 100).toFixed(0)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Reinforcement design of the RC footings (spread footings or pile caps) with plan and section details. */
export function RebarDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [opt, setOpt] = useState<Partial<FootingOptions>>(model.foundation_design ?? {});
  const [res, setRes] = useState<FootingResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const run = async (o: Partial<FootingOptions>) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.foundations(model, o, s.rcOptions);
      setRes(r); setOpt(r.options); setOpen((p) => p ?? r.groups[0]?.name ?? null);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { s.editModel((m) => { m.foundation_design = { ...opt }; }); run(opt); };
  const num = (k: keyof FootingOptions, label: string, scale: number, step: number, placeholder?: string) => (
    <label key={k} className="text-ink-400">{label}
      <input className="input mt-0.5" type="number" step={step} placeholder={placeholder}
        value={opt[k] == null ? "" : +((opt[k] as number) * scale).toFixed(2)}
        onChange={(e) => setOpt({ ...opt, [k]: e.target.value === "" ? null : (+e.target.value || 0) / scale })} />
    </label>
  );
  const bars = opt.bars ?? ["DB12", "DB16", "DB20", "DB25"];
  return (
    <>
      <div className="text-ink-500 mb-2">Footing sizes come from the model. The program chooses the bottom bars and checks each footing type for every ultimate combination (EIT 1008-38 / ACI 318-95 strength design). Options below are starting values, not a design.</div>
      <div className="font-semibold text-ink-200 mb-1">Footings <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <label className="text-ink-400">Footing type
          <select className="input mt-0.5" value={opt.type ?? "auto"} onChange={(e) => setOpt({ ...opt, type: e.target.value as FootingOptions["type"] })}>
            <option value="auto">Auto (piles if on in Connections)</option><option value="piles">Pile cap (ฐานรากบนเข็ม)</option><option value="spread">Spread footing on soil (ฐานแผ่)</option>
          </select>
        </label>
        <label className="text-ink-400">Bar grade
          <select className="input mt-0.5" value={opt.grade ?? "SD40"} onChange={(e) => setOpt({ ...opt, grade: e.target.value as FootingOptions["grade"] })}>
            {["SD40", "SD30", "SD50", "SR24"].map((g) => <option key={g}>{g}</option>)}
          </select>
        </label>
        {num("cover", "Clear cover (mm)", 1000, 5)}
        {num("fc", "Concrete fc' (ksc)", 1, 10, "column's")}
        {num("s_min", "Min. bar spacing (mm)", 1000, 25)}
        {num("s_max", "Max. bar spacing (mm)", 1000, 25)}
        <label className="text-ink-400">Bar ends
          <select className="input mt-0.5" value={opt.hooks ?? "always"} onChange={(e) => setOpt({ ...opt, hooks: e.target.value as FootingOptions["hooks"] })}>
            <option value="always">90° hooks at all ends</option><option value="auto">Hooks only where needed</option>
          </select>
        </label>
        {num("fs_overturning", "FS overturning (soil)", 1, 0.1)}
      </div>
      <div className="text-ink-400 mb-2">Bar sizes to choose from:
        {BAR_SIZES.map((b) => (
          <label key={b} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={bars.includes(b)}
            onChange={(e) => setOpt({ ...opt, bars: e.target.checked ? [...bars, b] : bars.filter((x) => x !== b) })} />{b}</label>
        ))}
      </div>
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
      {busy && !res && <div className="text-ink-400 mb-2">Designing footings…</div>}
      {res && (
        <>
          <div className="flex items-center justify-between mb-1 mt-1">
            <span className="font-semibold text-ink-200">{res.type === "piles" ? "Pile caps" : "Spread footings"}: {res.summary.n_footings} footings in {res.summary.n} types · ok {res.summary.ok} · fail {res.summary.fail}{res.summary.not_covered ? ` · not covered ${res.summary.not_covered}` : ""}</span>
            <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>
          </div>
          <table className="w-full mb-2">
            <tbody>
              {res.groups.map((g) => {
                const x = g.rebar.x, y = g.rebar.y;
                return [
                  <tr key={g.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => setOpen(open === g.name ? null : g.name)}>
                    <td className="text-ink-200">{open === g.name ? "▾" : "▸"} {g.name} · {g.B.toFixed(2)}×{g.L.toFixed(2)}×{g.t.toFixed(2)} m</td>
                    <td className="text-ink-400">{x && y ? `X: ${x.n}-${x.bar} @ ${(x.s / 100).toFixed(2)} · Y: ${y.n}-${y.bar} @ ${(y.s / 100).toFixed(2)}` : g.reason}</td>
                    <td className="text-ink-500">{g.members.length} footings</td>
                    <td className={`num text-right ${tone(g)}`}>{g.status === "not_covered" ? "not covered" : pct(g.util)}</td>
                  </tr>,
                  open === g.name && (
                    <tr key={`${g.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                      <div className="text-ink-500 mb-1">{g.members.join(", ")} · column {g.column?.section} · fc' {g.fc.toFixed(0)} ksc · {g.grade} · cover {(g.cover * 10).toFixed(0)} mm</div>
                      {g.flags.map((f, k) => <div key={k} className={f.level === "error" ? "text-amber-300" : f.level === "warn" ? "text-amber-200/80" : "text-ink-500"}>{f.level === "info" ? "ℹ" : "⚠"} {f.where ? `${f.where}: ` : ""}{f.text}</div>)}
                      {g.figures && (
                        <div className="grid grid-cols-2 gap-1.5 my-1.5">
                          <div className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: g.figures.plan }} />
                          <div className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: g.figures.section }} />
                        </div>
                      )}
                      {g.rebar.dowels && <div className="text-ink-400 mb-1">Dowels: at least 0.005 Ag = {g.rebar.dowels.As_min.toFixed(2)} cm²{g.rebar.dowels.bar ? ` · column bars ${g.rebar.dowels.n}-${g.rebar.dowels.bar}` : ` · ${g.rebar.dowels.source}`}</div>}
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
