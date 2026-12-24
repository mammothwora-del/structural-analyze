import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { FootingOptions, Model, WallFootingKey, WallFootingOptions, WallFootingResult, WallOptions, WallResult } from "../lib/types";
import { useStore } from "../store";
import { Checks, KG, pct, tone } from "./rebarCommon";

/** Bar and spacing (cm) the way drawings write it: DB12 @ 0.15, DB12 @ 0.175. */
const at = (bar: string, s: number) => `${bar} @ ${(s / 100).toFixed(3).replace(/0$/, "")}`;
const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
const mm = (m: number) => (m * 1000).toFixed(0);
const ENDS = { free: "free", column: "column", wall: "cross wall" };
type Flag = { level: string; text: string; where?: string };

/** Run a design, keep its result and the options it used, and save them to the model on request. */
function useDesign<O extends object, R extends { options: O; groups: { name: string }[] }>(first: Partial<O>, call: (o: Partial<O>) => Promise<R>, write: (m: Model, o: Partial<O>) => void) {
  const [opt, setOpt] = useState<Partial<O>>(first);
  const [res, setRes] = useState<R | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const run = async (o: Partial<O>) => {
    setBusy(true); setErr(null);
    try {
      const r = await call(o);
      setRes(r); setOpt(r.options); setOpen((p) => p ?? r.groups[0]?.name ?? null);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { useStore.getState().editModel((m) => write(m, opt)); run(opt); };
  return { opt, setOpt, res, err, busy, open, toggle: (n: string) => setOpen((p) => (p === n ? null : n)), save };
}

function Num<O extends object>({ opt, setOpt, k, label, scale = 1, step, placeholder }: { opt: Partial<O>; setOpt: (o: Partial<O>) => void; k: keyof O; label: string; scale?: number; step: number; placeholder?: string }) {
  return (
    <label className="text-ink-400">{label}
      <input className="input mt-0.5" type="number" step={step} placeholder={placeholder} value={opt[k] == null ? "" : +((opt[k] as number) * scale).toFixed(2)}
        onChange={(e) => setOpt({ ...opt, [k]: e.target.value === "" ? null : +e.target.value / scale })} />
    </label>
  );
}

function Pick({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <label className="text-ink-400">{label}
      <select className="input mt-0.5" value={value} onChange={(e) => onChange(e.target.value)}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
    </label>
  );
}

const GRADES = ["SD40", "SD30", "SD50", "SR24"].map((g) => [g, g] as [string, string]);
const Bars = ({ sizes, bars, onChange }: { sizes: string[]; bars: string[]; onChange: (b: string[]) => void }) => (
  <div className="text-ink-400 mb-2">Bar sizes to choose from:
    {sizes.map((b) => (
      <label key={b} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={bars.includes(b)}
        onChange={(e) => onChange(e.target.checked ? [...bars, b] : bars.filter((x) => x !== b))} />{b}</label>
    ))}
  </div>
);
const Flags = ({ flags }: { flags: Flag[] }) => <>{flags.map((f, k) => (
  <div key={k} className={f.level === "error" ? "text-amber-300" : f.level === "warn" ? "text-amber-200/80" : "text-ink-500"}>{f.level === "info" ? "ℹ" : "⚠"} {f.where ? `${f.where}: ` : ""}{f.text}</div>
))}</>;
const Figure = ({ svg }: { svg: string }) => <div className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: svg }} />;
const Notes = ({ items }: { items: string[] }) => <ul className="list-disc pl-4 space-y-0.5 text-ink-500 mb-2">{items.map((n, k) => <li key={k}>{n}</li>)}</ul>;
const Buttons = ({ busy, onDone, save }: { busy: boolean; onDone: () => void; save: () => void }) => (
  <div className="flex gap-2">
    <button className="btn flex-1" onClick={onDone}>Close</button>
    <button className="btn-primary flex-1" disabled={busy} onClick={save}>{busy ? "Designing…" : "Save options to the model and design"}</button>
  </div>
);
const Failed = ({ err }: { err: string | null }) => (err ? <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div> : null);
const NotCovered = ({ items }: { items: { id: string; label: string; reason: string }[] }) => <>{items.map((n) => <div key={n.id} className="text-amber-300">⚠ {n.label} not covered: {n.reason}</div>)}</>;
const Calculated = ({ children }: { children: React.ReactNode }) => (
  <div className="flex items-center justify-between mb-1 mt-1">
    <span className="font-semibold text-ink-200">{children}</span>
    <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>
  </div>
);
const Input = ({ children }: { children: React.ReactNode }) => <div className="font-semibold text-ink-200 mb-1">{children} <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>;

/** RC walls: vertical and horizontal bars and the bars at the ends, from the forces of the analysis in and across the plane. */
export function WallTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, toggle, save } = useDesign<WallOptions, WallResult>(model.wall_design ?? {}, (o) => api.walls(useStore.getState().model as Model, o), (m, o) => { m.wall_design = { ...o }; });
  const num = { opt, setOpt };
  return (
    <>
      <div className="text-ink-500 mb-2">Thickness and concrete come from the model. The program chooses the bars and checks every storey of each wall for every ultimate combination: axial force with bending in and across the plane, slenderness, shear, and the joint at the base (EIT 1008-38 / ACI 318-95 strength design). Options below are starting values, not a design.</div>
      <Input>Walls</Input>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <Pick label="Bar grade" value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as WallOptions["grade"] })} />
        <Pick label="Layers of bars" value={String(opt.layers ?? "auto")} options={[["auto", "Auto (two from 20 cm)"], ["1", "One, in the middle"], ["2", "Two, one per face"]]}
          onChange={(v) => setOpt({ ...opt, layers: v === "auto" ? v : (+v as 1 | 2) })} />
        <Num {...num} k="cover" label="Clear cover (mm)" scale={1000} step={5} />
        <Pick label="Joint under the wall" value={(opt.joint_mu ?? 0.6) < 0.99 ? "0.6" : "1"} options={[["0.6", "Not roughened (μ = 0.6)"], ["1", "Roughened to 6 mm (μ = 1.0)"]]} onChange={(v) => setOpt({ ...opt, joint_mu: +v })} />
        <Num {...num} k="s_min" label="Min. bar spacing (mm)" scale={1000} step={25} />
        <Num {...num} k="s_max" label="Max. bar spacing (mm)" scale={1000} step={25} />
      </div>
      <Bars sizes={["DB10", "DB12", "DB16", "DB20"]} bars={opt.bars ?? ["DB10", "DB12", "DB16"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <div className="text-ink-400 mb-2">Designing walls…</div>}
      {res && !res.groups.length && !res.not_covered.length && <div className="text-ink-400 mb-2">This model has no reinforced concrete walls. Draw one with the Wall tool in the drawing toolbar (ผนัง).</div>}
      {res && (res.groups.length > 0 || res.not_covered.length > 0) && (
        <>
          <Calculated>{count(res.summary.n_walls, "wall")} in {count(res.summary.n, "type")} · ok {res.summary.ok} · fail {res.summary.fail}{res.summary.n_not_covered ? ` · not covered ${res.summary.n_not_covered}` : ""}</Calculated>
          <NotCovered items={res.not_covered} />
          <table className="w-full mb-2">
            <tbody>
              {res.groups.map((g) => {
                const r = g.rebar, tie = r.ends?.tie;
                return [
                  <tr key={g.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => toggle(g.name)}>
                    <td className="text-ink-200">{open === g.name ? "▾" : "▸"} {g.name} · {g.lw.toFixed(2)} × {g.H.toFixed(2)} m high · {mm(g.t)} mm</td>
                    <td className="text-ink-400">V: {at(r.v.bar, r.v.s)} · H: {at(r.h.bar, r.h.s)} · {r.layers === 2 ? "two layers" : "one layer"}{r.ends ? ` · ends ${r.ends.n}-${r.ends.bar}` : ""}</td>
                    <td className="text-ink-500">{count(g.n, "wall")}</td>
                    <td className={`num text-right ${tone(g)}`}>{pct(g.util)}</td>
                  </tr>,
                  open === g.name && (
                    <tr key={`${g.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                      <div className="text-ink-500 mb-1">{g.labels.join(", ")} · ends: {g.ends.map((e) => ENDS[e]).join(" / ")} · k Lu = {(g.k * g.lu).toFixed(2)} m · fc' {g.fc.toFixed(0)} ksc · {g.grade} · cover {(r.cover * 10).toFixed(0)} mm</div>
                      <Flags flags={g.flags} />
                      {g.figures && <div className="grid grid-cols-2 gap-1.5 my-1.5 items-start"><Figure svg={g.figures.elevation} /><Figure svg={g.figures.section} /></div>}
                      <div className="text-ink-400 mb-1">Steel per metre: vertical {r.v.As.toFixed(2)} cm², horizontal {r.h.As.toFixed(2)} cm²{tie ? ` · ends tied with ${at(tie.bar, tie.s)}` : ""} · laps {Object.entries(r.length).map(([b, l]) => `${b} ${(Math.ceil(l.lap / 5) * 5 / 100).toFixed(2)} m`).join(", ")}</div>
                      <Checks checks={g.checks} />
                      {g.hand?.applies && <div className="text-ink-500">Hand check of the axial force with the formula of {g.hand.clause}: Pu {g.hand.Pu.toFixed(0)} kN ({(g.hand.Pu * KG / 1000).toFixed(1)} t), φPnw {g.hand.phiPnw.toFixed(0)} kN ({(g.hand.phiPnw * KG / 1000).toFixed(1)} t). Not part of the result.</div>}
                    </td></tr>
                  ),
                ];
              })}
            </tbody>
          </table>
          <Notes items={res.notes} />
        </>
      )}
      <Buttons busy={busy} onDone={onDone} save={save} />
    </>
  );
}

const KEYS: WallFootingKey[] = ["B", "t", "rows", "pile_step", "gap"];

/** Footings under the RC walls that stand on the ground: a strip on soil, or a pile cap along the walls. */
export function WallFootingTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, toggle, save } = useDesign<WallFootingOptions, WallFootingResult>(
    { ...model.foundation_design, ...model.wall_footing },
    async (o) => {
      const m = useStore.getState().model as Model, r = await api.wallFootings(m, o);
      if (useStore.getState().model === m) useStore.setState({ wallFootings: r.groups });
      return r;
    },
    (m, o) => {
      const own = Object.fromEntries(KEYS.map((k) => [k, o[k]])), rest = Object.fromEntries(Object.entries(o).filter(([k]) => !KEYS.includes(k as WallFootingKey)));
      m.wall_footing = own; m.foundation_design = { ...m.foundation_design, ...rest };
    });
  const num = { opt, setOpt };
  const piles = res?.type === "piles";
  return (
    <>
      <div className="text-ink-500 mb-2">One footing under all walls that meet on the ground, together with the columns on their lines. The program chooses the width, the thickness and the piles from the service loads, then the bars for every ultimate combination (EIT 1008-38 / ACI 318-95). Type a size to use it instead. Allowable bearing pressure is in the model settings; pile size and safe load are in Connections. Options below are starting values, not a design.</div>
      <Input>Footings under walls</Input>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <Num {...num} k="B" label="Width (m)" step={0.05} placeholder="chosen by the program" />
        <Num {...num} k="t" label="Thickness (m)" step={0.05} placeholder="chosen by the program" />
        <Num {...num} k="rows" label="Rows of piles (1 to 4)" step={1} placeholder="chosen by the program" />
        <Num {...num} k="pile_step" label="Pile spacing along the wall (m)" step={0.05} placeholder="chosen by the program" />
        <Num {...num} k="gap" label="Strip runs through openings up to (m)" step={0.1} />
      </div>
      <Input>Shared with the column footings (ใช้ร่วมกับฐานรากเสา)</Input>
      <div className="grid grid-cols-4 gap-1.5 mb-1.5">
        <Pick label="Footing type" value={opt.type ?? "auto"} options={[["auto", "Auto (piles if on in Connections)"], ["piles", "Pile cap (ฐานรากบนเข็ม)"], ["spread", "Strip on soil (ฐานแผ่)"]]}
          onChange={(v) => setOpt({ ...opt, type: v as FootingOptions["type"] })} />
        <Pick label="Bar grade" value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as FootingOptions["grade"] })} />
        <Num {...num} k="cover" label="Clear cover (mm)" scale={1000} step={5} />
        <Num {...num} k="fc" label="Concrete fc' (ksc)" step={10} placeholder="wall's" />
      </div>
      <Bars sizes={["DB12", "DB16", "DB20", "DB25", "DB28"]} bars={opt.bars ?? ["DB12", "DB16", "DB20", "DB25"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <div className="text-ink-400 mb-2">Designing footings under walls…</div>}
      {res && !res.groups.length && !res.not_covered.length && <div className="text-ink-400 mb-2">No reinforced concrete wall of this model stands on the ground.</div>}
      {res && (res.groups.length > 0 || res.not_covered.length > 0) && (
        <>
          <Calculated>{piles ? "Pile caps along the walls" : "Strip footings on soil"}: {count(res.summary.n_footings, "footing")} in {count(res.summary.n, "type")} · ok {res.summary.ok} · fail {res.summary.fail}{res.summary.not_covered + res.summary.n_not_covered ? ` · not covered ${res.summary.not_covered + res.summary.n_not_covered}` : ""}</Calculated>
          <NotCovered items={res.not_covered} />
          <table className="w-full mb-2">
            <tbody>
              {res.groups.map((g) => {
                const { T, L, top, wall } = g.rebar;
                return [
                  <tr key={g.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => toggle(g.name)}>
                    <td className="text-ink-200">{open === g.name ? "▾" : "▸"} {g.name} · width {g.B.toFixed(2)} · thickness {g.t.toFixed(2)} m · {g.length.toFixed(2)} m of wall{g.piles ? ` · ${g.piles.n} piles` : ""}</td>
                    <td className="text-ink-400">{T && L ? `Across: ${at(T.bar, T.s)} · Along: ${L.n}-${L.bar}${top?.n ? ` · Top: ${top.n}-${top.bar}` : ""}` : "no bars: see below"}</td>
                    <td className="text-ink-500">{count(g.n, "footing")}</td>
                    <td className={`num text-right ${tone(g)}`}>{g.status === "not_covered" ? "not covered" : pct(g.util)}</td>
                  </tr>,
                  open === g.name && (
                    <tr key={`${g.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                      <div className="text-ink-500 mb-1">{g.members.join(", ")} · fc' {g.fc.toFixed(0)} ksc · {g.grade} · cover {(g.cover * 10).toFixed(0)} mm{g.piles ? ` · ${g.piles.shape} piles ${mm(g.piles.size)} mm in ${g.piles.rows} ${g.piles.rows === 1 ? "row" : "rows"}` : ""}</div>
                      <Flags flags={g.flags} />
                      {g.figures.plan && g.figures.section && <div className="grid grid-cols-2 gap-1.5 my-1.5 items-start"><Figure svg={g.figures.plan} /><Figure svg={g.figures.section} /></div>}
                      {wall && <div className="text-ink-400 mb-1">Wall bars into the footing: {at(wall.bar, wall.s)} in {wall.layers === 2 ? "both layers" : "one layer"}, as in the wall above.</div>}
                      <Checks checks={g.checks} />
                    </td></tr>
                  ),
                ];
              })}
            </tbody>
          </table>
          {res.groups.some((g) => g.rebar.T) && <div className="text-ink-400 mb-1">These footings are now drawn in the 3D view, until the model changes.</div>}
          <Notes items={res.notes} />
        </>
      )}
      <Buttons busy={busy} onDone={onDone} save={save} />
    </>
  );
}
