import { useStore } from "../store";
import type { CheckRow } from "../lib/workflow";

const TAG: Record<CheckRow["status"], [string, string]> = {
  ok: ["PASS", "bg-emerald-500/15 text-emerald-300"], fail: ["FAIL", "bg-red-500/15 text-red-300"], not_covered: ["NOT COVERED", "bg-amber-500/15 text-amber-300"],
};

/** Open the panel or dialog where the part of this row is designed, with the worst member selected. */
export function openCheck(r: CheckRow, element?: string | null) {
  const s = useStore.getState();
  const id = element ?? r.failing.find((f) => f.element)?.element ?? r.worst?.element;
  if (id && s.model?.elements.some((e) => e.id === id)) s.set({ selection: { kind: "element", id }, multi: [] });
  if (r.action === "warnings") s.set({ bottomTab: "warnings" });
  else if (r.action === "connections") s.set({ dialog: "connections" });
  else if (r.action === "seismic") s.set({ dialog: "seismic" });
  else if (r.action === "footings" || r.action === "slabs" || r.action === "stairs" || r.action === "walls" || r.action === "wall_footings" || r.action === "ductile") s.set({ dialog: "rebar", rebarTab: r.action });
  else {
    s.set({ mode: "design", designTab: r.action, view: "3d" });
    if (r.action === "steel" && !s.steel) s.runSteel();
    if (r.action === "rc" && !s.rc) s.runRc();
    if (r.action === "defl" && !s.defl) s.runDefl();
  }
}

function Row({ r }: { r: CheckRow }) {
  const [text, cls] = TAG[r.status];
  const u = r.max_util;
  const it = r.failing[0] ?? r.worst;
  return (
    <tr className="border-t border-ink-800 hover:bg-ink-800 cursor-pointer" onClick={() => openCheck(r)} title="Click to open the design of this part">
      <td className="py-0.5 pr-2 text-ink-200 whitespace-nowrap">{r.label}</td>
      <td className="pr-2 whitespace-nowrap"><span className={`tag ${cls}`}>{text}</span></td>
      <td className="num text-right pr-3 text-ink-300 whitespace-nowrap">{r.n}{r.n_fail ? <span className="text-red-300"> · {r.n_fail} fail</span> : null}</td>
      <td className="pr-3">
        {u != null && (
          <span className="w-28 flex items-center gap-1.5">
            <span className="flex-1 h-1.5 rounded bg-ink-800 overflow-hidden"><span className={`block h-full rounded ${u > 1 ? "bg-red-400" : u > 0.9 ? "bg-amber-400" : "bg-emerald-400"}`} style={{ width: `${Math.min(100, u * 100)}%` }} /></span>
            <span className={`num w-9 text-right ${u > 1 ? "text-red-300" : "text-ink-200"}`}>{(u * 100).toFixed(0)}%</span>
          </span>
        )}
      </td>
      <td className="text-ink-400 w-full max-w-0 truncate" title={r.status === "not_covered" ? r.not_covered.join("\n") : r.failing.map((f) => `${f.name}: ${f.detail}`).join("\n")}>
        {r.status === "not_covered" ? r.not_covered[0] : r.part === "analysis" ? r.failing[0]?.detail ?? "stable, supported, in equilibrium for every load case" : it ? `${it.name}: ${it.detail}` : ""}
      </td>
    </tr>
  );
}

const Step = ({ n, title, children }: { n: number; title: string; children: React.ReactNode }) => (
  <div className="rounded border border-ink-700 bg-ink-850 px-2 py-1.5">
    <div className="text-ink-200 font-semibold mb-1"><span className="text-accent">{n}</span> {title}</div>
    <div className="flex flex-wrap gap-1">{children}</div>
  </div>
);

/** Bottom tab: pass / fail per part from one run, what is still missing, and the documents to make next. */
export function CheckAllPanel() {
  const { model, check, checkBusy, checkError, runCheckAll, set } = useStore();
  if (!model) return <div className="text-ink-400">Make or open a model first.</div>;
  const B = ({ label, on, title }: { label: string; on: () => void; title?: string }) => <button className="btn !py-0.5 !px-1.5 text-[11px]" title={title} onClick={on}>{label}</button>;
  const head = !check ? null : check.status === "ok" ? ["Every calculated check passes", "text-emerald-300"]
    : check.status === "fail" ? [`${check.counts.fail} part${check.counts.fail > 1 ? "s" : ""} over the limit`, "text-red-300"] : ["No part over the limit, but some parts are not covered", "text-amber-300"];
  return (
    <div className="flex gap-3 min-h-full">
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-3 mb-1">
          <button className="btn-primary !py-0.5" disabled={checkBusy} onClick={() => runCheckAll()}>{checkBusy ? "Checking…" : check ? "Check again" : "Check everything (F6)"}</button>
          {head && <span className={`font-semibold ${head[1]}`}>{head[0]}</span>}
          {!check && !checkBusy && <span className="text-ink-400">Runs the analysis, steel, RC, footing, slab, stair, wall, seismic detail, connection and deflection checks of this model in one go (ตรวจทุกส่วนในครั้งเดียว).</span>}
          {checkBusy && <span className="text-ink-400">A model with many slabs can take 10 to 20 seconds.</span>}
        </div>
        {checkError && <div className="rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{checkError}</div>}
        {check && (
          <>
            <table className="w-full">
              <thead className="text-ink-400 text-left"><tr><th className="font-medium">Part</th><th className="font-medium">Result</th><th className="font-medium text-right pr-3">Items</th><th className="font-medium whitespace-nowrap pr-3">Demand / capacity</th><th className="font-medium">Governing item</th></tr></thead>
              <tbody>{check.rows.map((r) => <Row key={r.label} r={r} />)}</tbody>
            </table>
            {check.errors.map((e) => <div key={e} className="mt-1 rounded border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-amber-200">Not checked: {e}</div>)}
          </>
        )}
      </div>
      <div className="w-[300px] shrink-0 space-y-1.5">
        <Step n={1} title="Still to add">
          {check ? (check.todo.length ? check.todo.map((t) => (
            <div key={t.key} className="w-full text-ink-300"><button className="text-accent hover:underline" onClick={() => set({ dialog: t.key })}>{t.key === "wind" ? "Wind loads…" : t.key === "seismic" ? "Seismic loads…" : "Connections and piles…"}</button> {t.text}</div>
          )) : <span className="text-ink-300">Wind, seismic, connections and piles are in the model.</span>) : <><B label="Wind…" on={() => set({ dialog: "wind" })} /><B label="Seismic…" on={() => set({ dialog: "seismic" })} /><B label="Connections…" on={() => set({ dialog: "connections" })} /></>}
        </Step>
        <Step n={2} title="Documents">
          <B label="Calculation report" on={() => set({ dialog: "report" })} />
          <B label="Drawings A3" on={() => set({ dialog: "drawings" })} />
          <B label="BOQ" on={() => set({ dialog: "boq" })} />
          <B label="Foundation loads" title="ตารางน้ำหนักลงฐานราก" on={() => set({ dialog: "columnloads" })} />
        </Step>
        <div className="text-[10px] text-ink-400 leading-snug">PASS means the checks listed in each design panel are at or below 100 %. It is not a statement that the structure is safe: read the notes and the items not covered.</div>
      </div>
    </div>
  );
}
