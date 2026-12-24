import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import type { Model, TypicalPart, TypicalResult } from "../lib/types";
import { useStore } from "../store";
import { pct, tone } from "./rebarCommon";

/** Kept while the model and the RC options stay the same, so switching views does not design again. */
let cache: { model: Model; rc: unknown; res: TypicalResult } | null = null;

/** Every type of designed reinforcement on one page: schedule, then the drawings of footings, columns, beams, slabs, stairs. */
export function TypicalView() {
  const { model, rcOptions, reportInfo, set, selectMembers } = useStore();
  const fresh = cache && cache.model === model && cache.rc === rcOptions ? cache.res : null;
  const [res, setRes] = useState<TypicalResult | null>(fresh);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pdf, setPdf] = useState(false);
  const [part, setPart] = useState<TypicalPart | "all">("all");

  const run = useCallback(async (m: Model) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.typical(m, rcOptions);
      if (useStore.getState().model !== m) return;             // edited while the server was busy: the next run shows
      cache = { model: m, rc: rcOptions, res: r };
      setRes(r);
    } catch (e) { setRes(null); setErr((e as Error).message); } finally { setBusy(false); }
  }, [rcOptions]);
  useEffect(() => {
    if (!model) return;
    if (cache && cache.model === model && cache.rc === rcOptions) setRes(cache.res);
    else { setRes(null); run(model); }
  }, [model, rcOptions, run]);

  if (!model) return <div className="flex-1 grid place-items-center text-ink-400 text-sm">Open or generate a model first.</div>;
  const makePdf = async () => {
    setPdf(true); setErr(null);
    try {
      const only = Object.fromEntries(["model", "loads", "analysis", "members", "stability", "steel", "rc", "footings", "slabs", "stairs", "walls", "ductile", "deflection", "boq"].map((k) => [k, false]));
      const lang = reportInfo.lang ?? (model.settings.standard === "TH" ? "th" : "en");
      const blob = await api.report({ model, include: { ...only, typical: true }, rc_options: rcOptions, lang,
        project: { title: model.name, project: reportInfo.project, engineer: reportInfo.engineer } });
      download(`${safeName(model.name)}-typical-details.pdf`, blob);
    } catch (e) { setErr((e as Error).message); } finally { setPdf(false); }
  };
  const show = (ids: string[]) => { selectMembers(ids); set({ view: "3d" }); };
  const cats = (res?.categories ?? []).filter((c) => part === "all" || c.key === part);
  return (
    <div className="flex-1 overflow-auto p-3 text-xs">
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <h2 className="text-sm font-semibold text-ink-100">Typical reinforcement details (แบบขยายเหล็กเสริม)</h2>
        {res && <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>}
        {res && <span className="text-ink-400">{res.summary.n} types · ok {res.summary.ok} · fail {res.summary.fail}</span>}
        <div className="flex-1" />
        <button className="btn" onClick={() => set({ dialog: "rebar" })}>Options (footings, slabs, stairs, walls, seismic)…</button>
        <button className="btn" onClick={() => set({ dialog: "drawings" })}>Drawings, A3 (PDF)…</button>
        <button className="btn-primary" disabled={!res || pdf || !res.categories.length} onClick={makePdf}>{pdf ? "Writing the PDF…" : "PDF of this page"}</button>
      </div>
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-2 text-red-200">{err}</div>}
      {busy && <div className="text-ink-400">Analysing and designing all RC parts…</div>}
      {res && !res.categories.length && !res.excluded.length && <div className="text-ink-400">This model has no reinforced concrete parts to detail.</div>}
      {res && (res.categories.length > 0 || res.excluded.length > 0) && (
        <>
          <div className="flex flex-wrap gap-1 mb-2">
            {[{ key: "all" as const, title: "All", title_th: "ทั้งหมด" }, ...res.categories].map((c) => (
              <button key={c.key} onClick={() => setPart(c.key)}
                className={`rounded border px-2.5 py-1 ${part === c.key ? "border-sky-400 text-ink-100 bg-ink-800" : "border-ink-700 text-ink-400 hover:text-ink-200"}`}>{c.title} ({c.title_th})</button>
            ))}
          </div>
          {res.errors.map((e) => <div key={e} className="mb-1 text-red-300">⚠ {e}</div>)}
          {res.excluded.length > 0 && (
            <div className="mb-2 rounded border border-amber-500/30 bg-amber-500/10 p-2 text-amber-200">
              <button className="float-right underline" onClick={() => show(res.excluded.map((x) => x.id))}>show in 3D</button>
              {res.excluded.length} beams or columns have no type yet, change their section first:{" "}
              {res.excluded.slice(0, 12).map((x) => `${x.id} (${x.section}: ${x.status === "fail" ? `${x.check} ${pct(x.util)}` : x.reason})`).join(", ")}{res.excluded.length > 12 ? " …" : ""}
            </div>
          )}
          {res.not_covered.map((n, k) => <div key={k} className="mb-1 text-amber-300">⚠ {n.label}: {n.reason}</div>)}
          <table className="w-full mb-3">
            <thead className="text-ink-500 text-left"><tr>{["Part", "Type", "Size", "Main bars (m)", "Stirrups / other bars (m)", "Number", "Util."].map((h) => <th key={h} className="font-medium py-1 pr-3">{h}</th>)}</tr></thead>
            <tbody>
              {cats.flatMap((c) => c.items.map((i, k) => (
                <tr key={`${c.key}-${i.name}`} className="border-t border-ink-800 align-top">
                  <td className="py-1 pr-3 text-ink-400">{k === 0 ? `${c.title} (${c.title_th})` : ""}</td>
                  <td className="py-1 pr-3 font-semibold text-ink-100">{i.name}</td>
                  <td className="py-1 pr-3 text-ink-300 whitespace-nowrap">{i.size}</td>
                  <td className="py-1 pr-3 text-ink-200">{i.main.map((x) => <div key={x}>{x}</div>)}</td>
                  <td className="py-1 pr-3 text-ink-200">{i.secondary.map((x) => <div key={x}>{x}</div>)}</td>
                  <td className="py-1 pr-3 text-ink-300">{i.members.length ? <button className="underline hover:text-ink-100" title="Select these members in the 3D view" onClick={() => show(i.members)}>{i.n}</button> : i.n}</td>
                  <td className={`py-1 num ${tone(i)}`}>{pct(i.util)}</td>
                </tr>
              )))}
            </tbody>
          </table>
          {cats.map((c) => {
            const small = c.key === "beams" || c.key === "columns";
            return (
              <section key={c.key} className="mb-4">
                <div className="panel-title mb-1.5">{c.title} ({c.title_th})</div>
                <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${small ? 250 : 400}px), 1fr))` }}>
                  {c.items.flatMap((i) => Object.entries(i.figures).map(([k, svg]) => (
                    <div key={`${i.name}-${k}`} className={`rounded bg-white p-1 grid place-items-center ${i.status === "ok" ? "" : "ring-2 ring-red-500"}`} dangerouslySetInnerHTML={{ __html: svg }} />
                  )))}
                </div>
              </section>
            );
          })}
          <ul className="list-disc pl-4 space-y-0.5 text-ink-500">{res.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </>
      )}
    </div>
  );
}
