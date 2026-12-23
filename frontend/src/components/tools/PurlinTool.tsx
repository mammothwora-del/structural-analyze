import { useEffect, useMemo, useRef, useState } from "react";
import { post, postBlob } from "../../lib/api";
import { freeSectionId } from "../../lib/select";
import type { Model, Section } from "../../lib/types";
import type { UnitsApi } from "../../lib/units";
import { useStore, useU } from "../../store";
import { CheckTable, ErrorBox, Field, Head, Notes, Num, openSheet, Select, sheetInfo, type ToolCheck } from "./kit";

type Grade = "SSCS330" | "SSCS400" | "SSCS490" | "SSCS540";
/** Request of POST /api/tools/purlin (SI: m, kN/m², MPa). */
interface Inputs {
  span: number; spacing: number; slope: number; spans: number; sag_rods: number; dead: number; live: number; wind_up: number; wind_down: number;
  grade: Grade; fy: number | null; sheeting: boolean; R: number | null; defl_live: number; defl_total: number; defl_wind: number; t_min: number | null; section: string;
}
interface Result {
  inputs: Inputs & { fy: number }; auto: string | null; figure: string; notes: string[];
  selected: { name: string; section: Section; mass: number; util: number; ok: boolean; governing: string; checks: ToolCheck[];
    reactions: { down: number; up: number; parallel: number }; strength: { phiMnx: number; phiMny: number; phiVn: number; Lb: number } };
  candidates: { name: string; mass: number; util: number | null; ok: boolean; governing: string }[];
}

const GRADES: [Grade | "own", string][] = [["SSCS400", "SSCS400, Fy 245 MPa (2500 ksc)"], ["SSCS330", "SSCS330, Fy 205 MPa (2090 ksc)"],
  ["SSCS490", "SSCS490, Fy 285 MPa (2905 ksc)"], ["SSCS540", "SSCS540, Fy 400 MPa (4080 ksc)"], ["own", "Other: type Fy"]];
const KG = 1000 / 9.80665;

const isPurlin = (e: { role?: string }) => e.role === "purlin";

/** Span, spacing and slope of the purlins of the open model, and its roof loads: the starting values of the dialog. */
function fromModel(model: Model | null): Partial<Inputs> | null {
  const pur = model?.elements.filter(isPurlin) ?? [];
  if (!model || !pur.length) return null;
  const xyz = new Map(model.nodes.map((n) => [n.id, [n.x, n.y, n.z]]));
  const line = pur.map((e) => {
    const [a, b] = [xyz.get(e.i)!, xyz.get(e.j)!];
    const d = b.map((v, k) => v - a[k]);
    const L = Math.hypot(...d);
    return { L, u: d.map((v) => v / L), m: a.map((v, k) => (v + b[k]) / 2) };
  });
  const out: Partial<Inputs> = { span: +Math.max(...line.map((q) => q.L)).toFixed(3) };
  // distance and slope to the nearest parallel neighbour; the widest one counts
  let best = 0;
  for (const p of line) {
    let near = Infinity, rise = 0;
    for (const q of line) {
      const d = q.m.map((v, k) => v - p.m[k]), D = Math.hypot(...d);
      if (D < 1e-6 || D >= near || Math.abs(d.reduce((s, v, k) => s + v * p.u[k], 0)) > 0.05) continue;
      near = D; rise = Math.abs(d[2]);
    }
    if (near < Infinity && near > best) { best = near; out.spacing = +near.toFixed(3); out.slope = +(Math.asin(Math.min(1, rise / near)) * 180 / Math.PI).toFixed(2); }
  }
  const g = model.generator as { sdl?: number; live_load?: number } | undefined;
  if (typeof g?.sdl === "number") out.dead = g.sdl;
  if (typeof g?.live_load === "number") out.live = g.live_load;
  return out;
}

/** Checks in the units of the app; kg and kg·m (not tonnes) in the metric system, as purlins are designed in Thailand. */
function shown(c: ToolCheck, u: UnitsApi): ToolCheck {
  if (c.unit !== "kN" && c.unit !== "kN·m") return c;
  if (u.sys === "MKS") return { ...c, demand: c.demand * KG, capacity: c.capacity * KG, unit: c.unit === "kN" ? "kg" : "kg·m" };
  const k = c.unit === "kN" ? "force" : "moment";
  return { ...c, demand: u.c(k, c.demand), capacity: u.c(k, c.capacity), unit: u.u(k) };
}

/** Lip channel purlins (แปเหล็กตัวซี): the lightest size that passes, its checks, and every other size for comparison. */
export function PurlinTool({ onDone }: { onDone: () => void }) {
  const u = useU();
  const { model, editModel, set } = useStore();
  const start = useMemo(() => fromModel(model), []);  // eslint-disable-line react-hooks/exhaustive-deps
  const [p, setP] = useState<Inputs>({ span: 6, spacing: 1, slope: 10, spans: 1, sag_rods: 1, dead: 0.05, live: 0.3, wind_up: 0, wind_down: 0,
    grade: "SSCS400", fy: null, sheeting: true, R: null, defl_live: 240, defl_total: 180, defl_wind: 240, t_min: null, section: "auto", ...start });
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const put = <K extends keyof Inputs>(k: K) => (v: Inputs[K] | null) => setP((q) => ({ ...q, [k]: v }));
  const load = (k: "dead" | "live" | "wind_up" | "wind_down") => (
    <Num value={+u.c("areaLoad", p[k]).toFixed(2)} min={0} step={u.sys === "SI" ? 0.05 : 5} onChange={(v) => put(k)(u.si("areaLoad", v ?? 0))} />
  );
  const len = (k: "span" | "spacing") => <Num value={+u.c("length", p[k]).toFixed(3)} min={0} step={k === "span" ? 0.5 : 0.05} onChange={(v) => put(k)(u.si("length", v ?? 0))} />;

  const turn = useRef(0);
  useEffect(() => {
    const id = ++turn.current;
    setBusy(true);
    const h = setTimeout(async () => {
      try {
        const r = await post<Result>("/api/tools/purlin", { inputs: p });
        if (id === turn.current) { setRes(r); setErr(null); }
      } catch (e) {
        if (id === turn.current) { setErr((e as Error).message); setRes(null); }
      } finally { if (id === turn.current) setBusy(false); }
    }, 300);
    return () => clearTimeout(h);
  }, [p]);

  // keep the chosen size in view in the list of sizes
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = list.current, row = box?.querySelector<HTMLElement>("[data-sel]");
    if (box && row) box.scrollTop = row.offsetTop - box.clientHeight / 2;
  }, [res?.selected.name, res?.candidates.length]);

  const pur = model?.elements.filter(isPurlin) ?? [];
  const ids = [...new Set(pur.map((e) => e.section))];
  const sheet = async () => {
    try { await openSheet("purlin", () => postBlob("/api/tools/purlin/sheet", { inputs: { ...p, section: res?.selected.name ?? p.section }, info: sheetInfo() })); }
    catch (e) { setErr((e as Error).message); }
  };
  const apply = () => {
    if (!res) return;
    const { section, name, strength } = res.selected;
    const fy = res.inputs.fy;
    let target = ids[0], mat = "";
    editModel((m) => {
      // the model's own steel with this Fy, or a new material for the cold-formed grade
      const [id0] = Object.entries(m.materials).find(([, q]) => q.kind === "steel" && Math.abs((q.fy ?? 0) - fy) < 0.5) ?? [];
      mat = id0 ?? (p.fy ? `CF-Fy${Math.round(fy)}` : p.grade);
      if (!id0) m.materials[mat] = { name: p.fy ? `Cold-formed steel, Fy ${fy} MPa` : `Steel ${p.grade} (TIS 1228)`, kind: "steel", E: 200000, nu: 0.3, density: 77, fy };
      // purlins may share the section with other members: those keep it
      if (m.elements.some((e) => !isPurlin(e) && e.section === target)) target = freeSectionId(m, target);
      m.sections[target] = { ...section, material: mat, name: `${name} ${mat}` };
      for (const e of m.elements) if (isPurlin(e)) { e.section = target; e.design = { ...e.design, Lb: +strength.Lb.toFixed(4) }; }
    });
    set({ log: [...useStore.getState().log, `Purlins: section ${target} is now ${name} ${mat} on ${pur.length} members, unbraced length Lb = ${strength.Lb.toFixed(2)} m. Run the analysis and the steel design again.`] });
    onDone();
  };

  const sel = res?.selected;
  const force = (v: number) => (u.sys === "MKS" ? `${(v * KG).toFixed(0)} kg` : u.w("force", v));
  const moment = (v: number) => (u.sys === "MKS" ? `${(v * KG).toFixed(0)} kg·m` : u.w("moment", v));
  return (
    <div className="grid grid-cols-[250px_1fr] gap-4">
      <div>
        {start && <div className="text-ink-400">Span, spacing, slope{start.dead != null ? " and roof loads" : ""} are read from the purlins of the open model.</div>}
        <Head tag="INPUT">Layout</Head>
        <div className="grid grid-cols-2 gap-2">
          <Field label={`Span, rafter to rafter (${u.u("length")})`}>{len("span")}</Field>
          <Field label={`Spacing on the slope (${u.u("length")})`}>{len("spacing")}</Field>
          <Field label="Roof slope (degrees)"><Num value={p.slope} min={0} max={60} step={1} onChange={put("slope")} /></Field>
          <Field label="Continuity" hint="With 4 or more spans the moment over the inner rafters is up to 7 % larger than with 3"><Select value={String(p.spans)} onChange={(v) => put("spans")(+v)} options={[["1", "Simple span"], ["2", "2 spans"], ["3", "3 spans"]]} /></Field>
          <Field label="Sag rods per span" hint="Rods that hold the purlin sideways and stop it twisting"><Select value={String(p.sag_rods)} onChange={(v) => put("sag_rods")(+v)} options={[["0", "None"], ["1", "1"], ["2", "2"], ["3", "3"]]} /></Field>
          <Field label="Least thickness (mm)"><Num value={p.t_min} allowNull min={0} step={0.1} placeholder="any" onChange={put("t_min")} /></Field>
        </div>
        <Head tag="INPUT">Loads ({u.u("areaLoad")})</Head>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Dead, without the purlin" hint="Roofing, insulation, ceiling, services, per m² of roof slope">{load("dead")}</Field>
          <Field label="Roof live load (plan)" hint="Per m² of horizontal area">{load("live")}</Field>
          <Field label="Wind uplift (ลมยก)" hint="Net strength-level pressure of the wind dialog (external and internal), positive upwards">{load("wind_up")}</Field>
          <Field label="Wind down (ลมกด)" hint="Net strength-level pressure of the wind dialog, positive downwards">{load("wind_down")}</Field>
        </div>
        <div className="text-[10px] text-ink-500 mt-1">Wind: the strength-level net pressure of Loads &gt; Wind loads (DPT 1311-50). Deflection uses 0.75 of it.</div>
        <Head tag="INPUT">Steel and size</Head>
        <Field label="Steel grade (TIS 1228)">
          <Select value={p.fy != null ? "own" : p.grade} options={GRADES}
            onChange={(v) => setP((q) => (v === "own" ? { ...q, fy: res?.inputs.fy ?? 245 } : { ...q, grade: v, fy: null }))} />
        </Field>
        {p.fy != null && <div className="mt-2"><Field label={`Fy (${u.u("stress")})`}><Num value={+u.c("stress", p.fy).toFixed(1)} min={0} step={5} onChange={(v) => put("fy")(u.si("stress", v ?? 0))} /></Field></div>}
        <div className="mt-2">
          <Field label="Size">
            <Select value={p.section} onChange={put("section")} options={[["auto", "Auto: lightest size that passes"], ...(res?.candidates ?? []).map((c): [string, string] => [c.name, `${c.name}, ${c.mass.toFixed(2)} kg/m`]),
              ...(p.section !== "auto" && !res?.candidates.some((c) => c.name === p.section) ? [[p.section, p.section] as [string, string]] : [])]} />
          </Field>
        </div>
        <Head tag="ASSUMED">Bracing and limits</Head>
        <label className="flex items-start gap-1.5 text-ink-300 cursor-pointer">
          <input type="checkbox" className="accent-sky-400 mt-0.5" checked={p.sheeting} onChange={(e) => put("sheeting")(e.target.checked)} /> Roof sheet screwed to the top flange (braces it)
        </label>
        <div className="grid grid-cols-3 gap-2 mt-2">
          <Field label="Live, L /"><Num value={p.defl_live} min={1} step={10} onChange={(v) => put("defl_live")(v ?? 240)} /></Field>
          <Field label="D + L, L /"><Num value={p.defl_total} min={1} step={10} onChange={(v) => put("defl_total")(v ?? 180)} /></Field>
          <Field label="Wind, L /"><Num value={p.defl_wind} min={1} step={10} onChange={(v) => put("defl_wind")(v ?? 240)} /></Field>
        </div>
        {p.sheeting && (
          <div className="mt-2">
            <Field label="Uplift factor R, S100 I6.2.1 (optional)" hint="Only for through-fastened sheeting that meets the conditions of I6.2.1. Empty: lateral-torsional buckling between sag rods is checked instead.">
              <Num value={p.R} allowNull min={0} max={1} step={0.05} placeholder="not used" onChange={put("R")} />
            </Field>
          </div>
        )}
      </div>

      <div className={`min-w-0 ${busy && res ? "opacity-60" : ""}`}>
        {err && <ErrorBox>{err}</ErrorBox>}
        {!res && !err && <div className="text-ink-400">Calculating…</div>}
        {res && sel && (
          <>
            {!res.auto && <ErrorBox>No size in the table passes. Add sag rods, reduce the spacing or the span, or use continuous purlins. The size closest to passing is shown.</ErrorBox>}
            <div className="flex items-baseline justify-between gap-2">
              <div>
                <span className="text-base font-semibold text-ink-100">{sel.name}</span>
                <span className="text-ink-400"> · {sel.mass.toFixed(2)} kg/m · {(sel.mass / res.inputs.spacing).toFixed(2)} kg/m² of roof</span>
              </div>
              <span className={`tag ${sel.ok ? "bg-emerald-500/15 text-emerald-300" : "bg-red-500/15 text-red-300"}`}>{sel.ok ? "PASS" : "FAIL"} {(sel.util * 100).toFixed(0)}%</span>
            </div>
            <div className="text-ink-400 mb-1.5">
              {sel.name === res.auto ? "Lightest size that passes" : res.auto ? `Your choice. The lightest size that passes is ${res.auto}` : "Closest to passing"}. Governed by: {sel.governing}.
            </div>
            <div className="rounded bg-white p-1 grid place-items-center" dangerouslySetInnerHTML={{ __html: res.figure }} />
            <Head tag="CALCULATED">Checks, demand / capacity</Head>
            <div className="[&_.num]:whitespace-nowrap [&_.num]:pl-2"><CheckTable checks={sel.checks.map((c) => shown(c, u))} /></div>
            <div className="text-ink-400">
              Section strength: φMnx {moment(sel.strength.phiMnx)}, φMny {moment(sel.strength.phiMny)}, φVn {force(sel.strength.phiVn)}. Bottom flange unbraced over {u.w("length", sel.strength.Lb)}.
              Force on a rafter (factored): {force(sel.reactions.down)} down{sel.reactions.up > 0 ? `, ${force(sel.reactions.up)} uplift on the cleat and its bolts` : ""}
              {sel.reactions.parallel > 0 ? `, ${force(sel.reactions.parallel)} down the slope${res?.inputs.sag_rods ? " (the sag rods carry the rest)" : ""}` : ""}.
            </div>
            <Head tag="CALCULATED">All sizes, lightest first (click to select)</Head>
            <div ref={list} className="relative max-h-52 overflow-y-auto rounded border border-ink-700">
              <table className="w-full">
                <tbody>
                  {res.candidates.map((c) => (
                    <tr key={c.name} data-sel={c.name === sel.name || undefined} onClick={() => c.util != null && put("section")(c.name)}
                      className={`border-t border-ink-800 cursor-pointer hover:bg-ink-800 ${c.name === sel.name ? "bg-accent/20" : ""}`}>
                      <td className="px-1.5 py-0.5 text-ink-200 whitespace-nowrap">{c.name}{c.name === res.auto && <span className="tag bg-sky-500/15 text-sky-300 ml-1.5">lightest</span>}</td>
                      <td className="num text-right text-ink-300 whitespace-nowrap">{c.mass.toFixed(2)} kg/m</td>
                      <td className="px-2 text-ink-400 truncate max-w-0 w-full">{c.governing}</td>
                      <td className={`num text-right px-1.5 ${c.ok ? "text-emerald-300" : "text-red-300"}`}>{c.util == null ? "–" : `${(c.util * 100).toFixed(0)}%`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Notes items={res.notes} />
            {pur.length > 0 && (
              <div className="text-[10px] text-ink-400 mt-1">
                Changes {pur.length} purlins (section {ids.join(", ")}) and sets their unbraced length to {u.w("length", sel.strength.Lb)}. Undo takes it back. The 3D model keeps purlins upright,
                so its own check has no bending parallel to the roof: that part is checked here.
              </div>
            )}
            <div className="flex flex-wrap gap-2 mt-2 py-2 sticky -bottom-4 z-10 bg-ink-900">
              <button className="btn-primary" onClick={sheet}>รายการคำนวณ (calc sheet)</button>
              {pur.length > 0 && <button className="btn" onClick={apply}>Use this size for the model&apos;s purlins</button>}
              <button className="btn" onClick={onDone}>Close</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
