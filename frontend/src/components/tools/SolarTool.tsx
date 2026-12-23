import { useEffect, useState } from "react";
import { post, postBlob } from "../../lib/api";
import type { Model } from "../../lib/types";
import { useStore, useU } from "../../store";
import { ErrorBox, Field, Head, Notes, Num, Select, openSheet, sheetInfo } from "./kit";

type Side = "x+" | "x-" | "y+" | "y-";
type Mode = "all" | "side" | "rect";
interface Area { mode: Mode; side?: Side; x0?: number | null; x1?: number | null; y0?: number | null; y1?: number | null }
interface Params { load: number; area: Area; exclude_live: boolean; roof_live: number | null; uplift: number; down: number }
interface Roof {
  area: number; plan_area: number; methods: string[]; sides: Side[]; live: number | null; has_wind: boolean; background: string;
  grid: { x: { name: string; pos: number }[]; y: { name: string; pos: number }[] };
}
type Status = "ok" | "fails_with_panels" | "over_before" | "not_checked";
interface State { id: string; util: number; check: string; combo: string; elements?: string[]; slabs?: string[] }
interface Row {
  kind: "steel" | "rc" | "slab" | "deflection"; group: string; name: string; n: number; not_checked: number; before: State | null; after: State | null;
  increase: number; increase_at: string | null; status: Status; reason: string;
}
interface Allow {
  value: number | null; governs: "strength" | "deflection" | null; strength: number | null; deflection: number | null;
  check?: { util: number; id: string; group: string; check: string; combo: string };
}
interface Result {
  model: Model & { solar?: unknown };
  info: { load: number; area: number; plan_area: number; roof_area: number; weight_kg: number; weight_kN: number; reaction_total: number; combos_without: string[] };
  code: { steel: string; rc: string };
  summary: { max_before: number | null; max_before_at: string | null; max_after: number | null; max_after_at: string | null; n_checked: number; n_fail: number;
    n_over_before: number; n_not_checked: number; deflection_fail: string[]; ok: boolean };
  groups: Row[]; deflection: Row[];
  allowable: Allow & { searched_to: number; n_already_over: number; wind: "fails" | "needs_weight" | null; others: Allow | null };
  reactions: { node: string; at: string; before: number; panels: number; live_removed: number; after: number; increase: number | null; wind_up?: number; wind_down?: number }[];
  warnings: string[]; notes: string[]; figure: string;
}

const KG = 9.80665e-3;
const SIDE: Record<Side, string> = { "x+": "Slope facing +X", "x-": "Slope facing −X", "y+": "Slope facing +Y", "y-": "Slope facing −Y" };
const HOW: Record<string, string> = {
  purlins: "line loads on the purlins, by tributary width along the slope (one-way sheeting, assumed)", house: "line loads on the purlins of the generated house roof",
  "panel points": "loads at the top chord panel points", slabs: "area load on the RC roof slabs",
};
const STATUS: Record<Status, [string, string]> = {
  ok: ["OK → OK", "bg-emerald-500/15 text-emerald-300"], fails_with_panels: ["OK → over", "bg-red-500/15 text-red-300"],
  over_before: ["Over before panels", "bg-amber-500/15 text-amber-300"], not_checked: ["Not checked", "bg-ink-800 text-ink-400"],
};
const DEFAULTS: Params = { load: 15, area: { mode: "all" }, exclude_live: false, roof_live: null, uplift: 0, down: 0 };
const n0 = (v: number, d = 0) => v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const tone = (v: number | null | undefined) => (v == null ? "text-ink-400" : v > 1 ? "text-red-300" : "text-emerald-300");

/** Last run, kept while the page is open: a click on a member closes the dialog to show the 3D view, and reopening brings the result back. */
let last: { model: Model; p: Params; res: Result } | null = null;

/** Solar panels on an existing roof: the same model checked before and after (server: solar.py). */
export function SolarTool({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const u = useU();
  const model = s.model as Model & { solar?: { params?: Partial<Params> } };
  const kept = last && last.model === model ? last : null;
  const [p, setP] = useState<Params>(() => kept?.p ?? { ...DEFAULTS, ...(model.solar?.params ?? {}) });
  const [roof, setRoof] = useState<Roof | null>(null);
  const [res, setRes] = useState<Result | null>(kept?.res ?? null);
  const [busy, setBusy] = useState<"run" | "sheet" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [allReactions, setAllReactions] = useState(false);
  useEffect(() => { post<Roof>("/api/tools/solar/roof", { model }).then(setRoof).catch((e) => setErr((e as Error).message)); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const set = (d: Partial<Params>) => { setP({ ...p, ...d }); setRes(null); };
  const area = (d: Partial<Area>) => set({ area: { ...p.area, ...d } });
  const body = () => ({ model, params: { ...p, ...s.deflSettings }, steel_code: s.steelCode || null, rc_options: s.rcOptions });
  const run = async () => {
    setBusy("run"); setErr(null);
    try { const r = await post<Result>("/api/tools/solar", body()); setRes(r); last = { model, p, res: r }; } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(null); }
  };
  const sheet = async () => {
    setBusy("sheet"); setErr(null);
    try { await openSheet("solar-roof", () => postBlob("/api/tools/solar/sheet", { ...body(), info: sheetInfo() })); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  const apply = () => {
    if (!res) return;
    const r = res.model;
    s.editModel((m) => {
      m.load_cases = r.load_cases; m.loads = r.loads; m.combinations = r.combinations; m.notes = r.notes;
      (m as typeof model).solar = r.solar as typeof model.solar;
    });
    s.set({ log: [...useStore.getState().log, "— Solar panels on the roof —",
      `Load case PV: ${res.info.load} kg/m² on ${n0(res.info.area, 1)} m² of roof surface = ${n0(res.info.weight_kg)} kg. It takes the dead load factor in every combination`
      + `${res.info.combos_without.length ? "; combinations where the dead load helps are kept without the panels too" : ""}. Run the analysis.`] });
    onDone();
  };
  const show = (st: State | null) => {
    if (!st) return;
    const ids = st.elements ?? [st.id];
    if (!model.elements.some((e) => ids.includes(e.id))) return;
    s.selectMembers(ids);
    s.set({ view: "3d" });
    onDone();
  };
  const lim = (v: number | null) => (v == null ? `> ${n0(res?.allowable.searched_to ?? 200)}` : n0(v, 1));
  const edge = (k: "x0" | "x1" | "y0" | "y1", label: string) => {
    const g = roof?.grid[k[0] as "x" | "y"] ?? [];
    return (
      <Field key={k} label={label}>
        <div className="flex gap-1">
          <Num value={p.area[k] ?? null} onChange={(v) => area({ [k]: v })} step={0.5} allowNull placeholder="roof edge" />
          {g.length > 0 && (
            <select className="input !w-20" aria-label={`${label}, grid line`} value={g.find((a) => a.pos === p.area[k])?.name ?? ""} onChange={(e) => area({ [k]: g.find((a) => a.name === e.target.value)?.pos ?? null })}>
              <option value="">grid</option>{g.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}
            </select>
          )}
        </div>
      </Field>
    );
  };
  const table = (rows: Row[], first: string) => (
    <table className="w-full mb-2">
      <thead><tr className="text-ink-400 text-[10px]">
        <th className="text-left font-normal">{first}</th><th className="text-right font-normal">No.</th><th className="text-right font-normal">Before</th><th className="text-right font-normal">After</th>
        <th className="text-right font-normal pr-2" title="Largest increase of any one member in the group">Max +</th><th className="text-left font-normal">Critical with panels</th><th className="text-right font-normal">Status</th></tr></thead>
      <tbody>
        {rows.map((g) => (
          <tr key={g.kind + g.group} className="border-t border-ink-800 align-top">
            <td className="py-0.5 text-ink-200">{g.kind === "deflection" ? g.name : g.group}{g.kind !== "deflection" && g.name !== g.group && <span className="text-ink-400"> · {g.name}</span>}</td>
            <td className="num text-right text-ink-300">{g.n}</td>
            <td className={`num text-right ${tone(g.before?.util)}`}>{g.before ? g.before.util.toFixed(2) : "–"}</td>
            <td className={`num text-right ${tone(g.after?.util)}`}>{g.after ? g.after.util.toFixed(2) : "–"}</td>
            <td className="num text-right text-ink-300 pr-2">{g.after ? `+${g.increase.toFixed(2)}` : "–"}</td>
            <td className="text-ink-400">
              {!g.after ? g.reason : g.kind === "slab" ? <span className="text-ink-300">{g.after.slabs?.join(", ")}</span>
                : <button className="font-mono text-sky-300 hover:underline" title="Select it in the 3D view (closes this window, the result is kept)" onClick={() => show(g.after)}>{g.after.id}</button>}
              {g.after && <> · {g.after.check} · {g.after.combo}</>}
              {g.after && g.not_checked > 0 && <span className="text-amber-300"> · {g.not_checked} not checked: {g.reason}</span>}
            </td>
            <td className="text-right whitespace-nowrap pl-2"><span className={`tag ${STATUS[g.status][1]}`}>{STATUS[g.status][0]}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  const a = res?.allowable, sm = res?.summary;
  const windCols = ([["wind_up", "Panel uplift"], ["wind_down", "Panel wind down"]] as ["wind_up" | "wind_down", string][]).filter(([k]) => res?.reactions.some((r) => r[k] != null));
  const cards: [string, string, string, string][] = res && a && sm ? [
    ["Added weight", `${n0(res.info.weight_kg)} kg`, `${res.info.load} kg/m² × ${n0(res.info.area, 1)} m² of roof surface`, "text-ink-100"],
    ["Strength ratio, before → after", `${sm.max_before?.toFixed(2) ?? "–"} → ${sm.max_after?.toFixed(2) ?? "–"}`, `largest of ${sm.n_checked} checked members, limit 1.0`, tone(sm.max_after)],
    ["Deflection ratio, before → after", res.deflection.length ? `${Math.max(...res.deflection.map((g) => g.before?.util ?? 0)).toFixed(2)} → ${Math.max(...res.deflection.map((g) => g.after?.util ?? 0)).toFixed(2)}` : "–",
      "service loads, limit 1.0", res.deflection.length ? tone(Math.max(...res.deflection.map((g) => g.after?.util ?? 0))) : "text-ink-400"],
    ["Largest panel load on this area", `${lim(a.value)} kg/m²`,
      a.others ? `${a.n_already_over} item(s) are over 1.0 before the panels; the others allow ${lim(a.others.value)}` : a.wind === "fails" ? "the extra wind on the panels is too much at any weight" : a.value == null ? "no limit reached in the search" : `${a.governs} governs (strength ${lim(a.strength)}, deflection ${lim(a.deflection)})`,
      a.value != null && a.value < res.info.load ? "text-red-300" : "text-emerald-300"],
  ] : [];
  return (
    <>
      <div className="grid grid-cols-[300px_1fr] gap-4">
        <div>
          <Head tag="INPUT">Panels (แผงโซลาร์)</Head>
          <Field label="Panel load with rails and clamps (kg/m² of roof surface)" hint="Framed glass panels with rails are often around 12 to 18 kg/m². This is only a hint: use the supplier's data sheet.">
            <Num value={p.load} onChange={(v) => set({ load: v ?? 0 })} step={1} min={0} /></Field>
          <div className="text-[10px] text-ink-400 mt-0.5">Hint only: often about 12 to 18 for framed panels on rails. Use the supplier's data sheet.</div>
          <div className="mt-2"><Field label="Where"><Select value={p.area.mode} onChange={(mode) => area({ mode, side: p.area.side ?? roof?.sides[0] })}
            options={[["all", "Whole roof (ทั้งหลังคา)"], ...(roof?.sides.length || p.area.mode === "side" ? [["side", "One side of the roof"] as [Mode, string]] : []), ["rect", "Part of the plan, between lines"]]} /></Field></div>
          {p.area.mode === "side" && <div className="mt-1"><Select value={p.area.side ?? "x+"} onChange={(side) => area({ side })} options={(roof?.sides ?? [p.area.side ?? "x+"]).map((k) => [k, SIDE[k]])} /></div>}
          {p.area.mode === "rect" && <div className="grid grid-cols-2 gap-2 mt-1">{edge("x0", "From X (m)")}{edge("x1", "To X (m)")}{edge("y0", "From Y (m)")}{edge("y1", "To Y (m)")}</div>}
          <Head tag="INPUT">Roof live load (น้ำหนักจร)</Head>
          <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p.exclude_live} onChange={(e) => set({ exclude_live: e.target.checked })} />
            <span>Leave out the roof live load under the panels. Off keeps it on the whole roof, which is conservative and covers crews during installation and cleaning.</span></label>
          {p.exclude_live && <div className="mt-1"><Field label="Roof live load in the model (kg/m² of plan)"><Num value={p.roof_live == null ? null : p.roof_live / KG} onChange={(v) => set({ roof_live: v == null ? null : v * KG })} step={5} min={0} allowNull
            placeholder={roof?.live ? `${n0(roof.live, 1)} from the generator` : "required"} /></Field></div>}
          <Head tag={p.uplift || p.down ? "INPUT" : "ASSUMED"}>Extra wind on the panels (แรงลม)</Head>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Uplift (kg/m²)"><Num value={p.uplift} onChange={(v) => set({ uplift: v ?? 0 })} step={5} min={0} /></Field>
            <Field label="Pressure (kg/m²)"><Num value={p.down} onChange={(v) => set({ down: v ?? 0 })} step={5} min={0} /></Field>
          </div>
          <div className="text-[10px] text-ink-400 mt-0.5">0 assumes panels parallel and close to the roof, with no wind of their own. Enter values for tilted panels.{roof && !roof.has_wind ? " The model has no wind case yet: generate the wind loads first." : ""}</div>
          <button className="btn-primary w-full mt-3" disabled={!!busy || !roof} onClick={run}>{busy === "run" ? "Checking the roof…" : "Check before and after"}</button>
          {roof && <div className="text-[10px] text-ink-400 mt-2">Roof found: {n0(roof.area, 1)} m² of surface, {n0(roof.plan_area, 1)} m² in plan. Panels go in as {roof.methods.map((k) => HOW[k] ?? k).join(" and ")}.</div>}
        </div>
        <div>
          {err && <ErrorBox>{err}</ErrorBox>}
          {!res && !err && (
            <div className="text-ink-400 space-y-2 mt-3">
              <p>The model must be the building as it stands today. The tool adds the panels as a dead load case and checks every member twice, without and with the panels, then finds the largest uniform panel load that keeps every checked item at or below 1.0.</p>
              <p>A house or a building with many RC members takes about ten seconds.</p>
              {roof && <p>{roof.background}</p>}
            </div>
          )}
          {res && sm && a && (
            <>
              <Head tag="CALCULATED">Result</Head>
              <div className="grid grid-cols-2 gap-1.5 mb-2">
                {cards.map(([k, v, d, c]) => (
                  <div key={k} className="rounded bg-ink-800/80 px-2 py-1.5">
                    <div className="text-[10px] text-ink-400">{k}</div><div className={`num text-sm ${c}`}>{v}</div><div className="text-[10px] text-ink-400">{d}</div>
                  </div>
                ))}
              </div>
              <div className={`mb-2 rounded border p-1.5 ${sm.ok ? "border-ink-700 bg-emerald-500/15 text-emerald-300" : "border-amber-500/40 bg-amber-500/10 text-amber-200"}`}>
                {sm.ok ? "Every checked item stays at or below 1.0 with the panels. See the notes for what is not checked."
                  : [sm.n_fail ? `${sm.n_fail} member(s) go over 1.0 because of the panels.` : "", sm.deflection_fail.length ? `Over the deflection limit with the panels: ${sm.deflection_fail.join(", ")}.` : "", ...res.warnings].filter(Boolean).join(" ")}
              </div>
              {sm.ok && res.warnings.map((w) => <div key={w} className="mb-2 rounded border border-amber-500/40 bg-amber-500/10 p-1.5 text-amber-200">{w}</div>)}
              <div className="rounded bg-white p-1 flex justify-center" dangerouslySetInnerHTML={{ __html: res.figure }} />
              {a.check && <div className="text-ink-400 mt-1">Checked again at {lim(a.strength)} kg/m²: highest strength ratio {a.check.util.toFixed(3)}, member {a.check.id} ({a.check.group}, {a.check.combo}).</div>}
              {a.others?.check && <div className="text-ink-400 mt-1">Members that are fine today, checked again at {lim(a.others.strength)} kg/m²: highest strength ratio {a.others.check.util.toFixed(3)}, member {a.others.check.id} ({a.others.check.group}, {a.others.check.combo}).</div>}
            </>
          )}
        </div>
      </div>
      {res && (
        <>
          <Head tag="CALCULATED">Strength by section (demand / capacity), {[res.code.steel, res.code.rc].filter(Boolean).join(" and ")}</Head>
          {table(res.groups, "Section")}
          {res.deflection.length > 0 && <><Head tag="CALCULATED">Deflection and drift (service loads, ratio to the limit)</Head>{table(res.deflection, "Check")}</>}
          <Head tag="CALCULATED">Added load on the supports, D + L without factors ({u.u("force")})</Head>
          <table className="w-full mb-1">
            <thead><tr className="text-ink-400 text-[10px]"><th className="text-left font-normal">Support</th><th className="text-right font-normal">Before</th><th className="text-right font-normal">Panels</th>
              {res.reactions.some((r) => r.live_removed) && <th className="text-right font-normal">Live load left out</th>}<th className="text-right font-normal">After</th><th className="text-right font-normal">Panels / before</th>
              {windCols.map(([k, t]) => <th key={k} className="text-right font-normal" title="The extra wind entered for the panels, not in the column After">{t}</th>)}</tr></thead>
            <tbody>
              {(allReactions ? res.reactions : res.reactions.slice(0, 8)).map((r) => (
                <tr key={r.node} className="border-t border-ink-800">
                  <td className="py-0.5 text-ink-200">{r.at} <span className="text-ink-400 font-mono">{r.node}</span></td><td className="num text-right text-ink-300">{u.f("force", r.before)}</td>
                  <td className="num text-right text-ink-100">+{u.f("force", r.panels)}</td>{res.reactions.some((x) => x.live_removed) && <td className="num text-right text-ink-300">{u.f("force", r.live_removed)}</td>}
                  <td className="num text-right text-ink-300">{u.f("force", r.after)}</td><td className="num text-right text-ink-300">{r.increase == null ? "–" : `+${(r.increase * 100).toFixed(1)}%`}</td>
                  {windCols.map(([k]) => <td key={k} className="num text-right text-ink-100">{u.f("force", r[k] ?? 0)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-ink-400 mb-1">Sum of the panel reactions {u.f("force", res.info.reaction_total)} = panel weight {u.f("force", res.info.weight_kN)} {u.u("force")}.
            {res.reactions.length > 8 && <button className="ml-2 text-sky-300 hover:underline" onClick={() => setAllReactions(!allReactions)}>{allReactions ? "Show 8" : `Show all ${res.reactions.length}`}</button>}</div>
          <Head>Notes and limits</Head>
          <Notes items={res.notes} />
        </>
      )}
      <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
        <button className="btn flex-1" onClick={onDone}>Close</button>
        <button className="btn flex-1" disabled={!res || !!busy} onClick={sheet}>{busy === "sheet" ? "Preparing…" : "Calculation sheet (รายการคำนวณ)"}</button>
        <button className="btn-primary flex-1" disabled={!res || !!busy} onClick={apply}>Add the PV load case to the model</button>
      </div>
    </>
  );
}
