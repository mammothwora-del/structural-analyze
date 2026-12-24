/** Small parts of the right panel: rows, tags, buttons on the selected part, load list, table of checks. */
import { useState, type ReactNode } from "react";
import { fmtCheck } from "../DesignPanel";
import { Icon, type IconName } from "../icons";
import { Group, Tip } from "../ui";
import { tr } from "../../lib/lang";
import { shownName } from "../../lib/names";
import { dropAreaLoads } from "../../lib/panels";
import type { Load, Model, SteelCheck } from "../../lib/types";
import type { UnitsApi } from "../../lib/units";
import { useStore, useU } from "../../store";
import { checkName } from "../../lib/checks";

export const Row = ({ k, v, unit, title }: { k: ReactNode; v: ReactNode; unit?: string; title?: string }) => (
  <div title={title} className="flex items-baseline justify-between gap-2 border-b border-ink-800/80 py-[3px] text-[12.5px]">
    <span className="text-ink-400">{k}</span>
    <span className="num text-right text-ink-100">{v}{unit && <span className="text-[11.5px] text-ink-400"> {unit}</span>}</span>
  </div>
);
/** Row with a control in place of a value. */
export const Edit = ({ k, children }: { k: ReactNode; children: ReactNode }) => (
  <div className="flex items-center justify-between gap-2 border-b border-ink-800/80 py-1 text-[12.5px]"><span className="shrink-0 text-ink-400">{k}</span>{children}</div>
);
export const Note = ({ children }: { children: ReactNode }) => <div className="mt-1.5 text-[11.5px] leading-snug text-ink-400">{children}</div>;
export const Sub = ({ children }: { children: ReactNode }) => <div className="mb-0.5 mt-2.5 flex items-center gap-2 text-[12.5px] font-semibold text-ink-200">{children}</div>;
export const Calc = () => <span className="tag bg-emerald-500/15 text-emerald-300" title={tr("ค่าจากการวิเคราะห์ของโปรแกรม", "Value from the program's analysis")}>{tr("คำนวณจริง", "CALCULATED")}</span>;
export const Assumed = ({ t }: { t?: string }) => <span className="tag bg-amber-500/15 text-amber-300">{t ?? tr("สมมติ", "ASSUMED")}</span>;

/** What can be done with the selected part: icon over a short name. */
export function Actions({ items }: { items: ([IconName, string, string, () => void, boolean?] | null | false)[] }) {
  return (
    <div className="my-2.5 flex gap-1">
      {items.map((x) => x && (
        <Tip key={x[1]} title={x[2]} className="min-w-0 flex-1">
          <button type="button" onClick={x[3]} className={`flex w-full flex-col items-center gap-0.5 rounded-md bg-ink-800 px-1 pb-1 pt-1.5 text-[11.5px] leading-tight hover:bg-ink-700 ${x[4] ? "text-red-300" : "text-ink-200"}`}>
            <Icon name={x[0]} size={20} mono={x[4]} /><span className="max-w-full truncate">{x[1]}</span>
          </button>
        </Tip>
      ))}
    </div>
  );
}

/** Demand over capacity as a bar; the end of the track is the limit 1.0. */
export function UtilBar({ util, label, tag }: { util: number; label: ReactNode; tag?: ReactNode }) {
  const tone = util > 1 ? ["bg-red-400", "text-red-300"] : util > 0.9 ? ["bg-amber-400", "text-amber-300"] : ["bg-emerald-400", "text-emerald-300"];
  return (
    <div className="mb-2.5">
      <div className="flex items-baseline justify-between gap-2 text-[12.5px]"><span className="min-w-0 truncate text-ink-300">{label}</span><span className="flex shrink-0 items-baseline gap-1.5"><b className={`num text-[17px] font-semibold ${tone[1]}`}>{util.toFixed(2)}</b>{tag}</span></div>
      <div className="mt-0.5 h-[5px] overflow-hidden rounded-full bg-ink-700"><div className={`h-full rounded-full ${tone[0]}`} style={{ width: `${Math.min(100, util * 100)}%` }} /></div>
    </div>
  );
}

/** Link to another part of the model. */
export const Go = ({ kind, id, children }: { kind: "element" | "slab" | "wall" | "node"; id: string; children?: ReactNode }) => (
  <button type="button" className="text-accent hover:underline" onClick={() => useStore.getState().set({ selection: { kind, id }, multi: [] })}>{children ?? id}</button>
);

/** Checks of one member: demand, capacity, ratio; the tooltip has the clause and the values in between. */
export function CheckTable({ checks, u, place }: { checks: SteelCheck[]; u: UnitsApi; place?: boolean }) {
  return (
    <table className="mt-1 w-full text-[12px]">
      <thead className="text-ink-400"><tr><th className="py-1 text-left font-medium">{tr("ข้อที่ตรวจ", "Check")}</th><th className="text-right font-medium">{tr("แรง / กำลัง", "Demand / capacity")}</th><th className="pl-1.5 text-right font-medium">{tr("อัตราส่วน", "Ratio")}</th></tr></thead>
      <tbody>
        {checks.map((c) => {
          const f = fmtCheck(c, u);
          const tip = [`${c.clause} · ${c.combo}${place ? ` · x = ${u.f("length", c.x, 2)} ${u.u("length")}` : ""}`, ...Object.entries(c.detail).map(([k, v]) => `${k} = ${typeof v === "number" ? ((Math.abs(v) < 1e-3 && v !== 0) || Math.abs(v) > 1e5 ? v.toExponential(3) : v.toFixed(3)) : v}`)].join("\n");
          return (
            <tr key={c.id} className="border-t border-ink-800 align-top" title={tip}>
              <td className="py-1 text-ink-200">{checkName(c.name)}<div className="text-[11px] text-ink-500">{c.clause}{c.combo ? `, ${c.combo}` : ""}</div></td>
              <td className="num whitespace-nowrap py-1 text-right text-ink-300">{f.d} / {f.cap}<div className="text-[11px] text-ink-500">{f.unit}</div></td>
              <td className={`num py-1 pl-1.5 text-right font-semibold ${c.ratio > 1 ? "text-red-300" : c.ratio > 0.9 ? "text-amber-300" : "text-ink-100"}`}>{c.ratio.toFixed(2)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
export const Notes = ({ notes }: { notes?: string[] }) => (notes?.length ? <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11.5px] leading-snug text-ink-400">{notes.map((n, k) => <li key={k}>{n}</li>)}</ul> : null);

/** The loads put on one member or slab, whatever the case, each with a button to take it away. */
export function LoadsOn({ model, member, slab }: { model: Model; member?: string; slab?: string }) {
  const u = useU();
  const { editModel } = useStore();
  const mine = model.loads.map((l, k) => ({ l, k })).filter(({ l }) => (member ? l.element === member : l.kind === "area" && (l.slabs ?? [l.slab]).includes(slab)));
  if (!mine.length) return <div className="text-[12px] text-ink-400">{tr("ยังไม่มีน้ำหนักที่ใส่โดยตรง", "No load has been put on it directly")}</div>;
  const size = (l: Load) => l.kind === "area" ? u.w("areaLoad", l.q ?? 0) : l.kind === "point" ? u.w("force", l.P ?? 0)
    : (() => { const w = (l.points ?? []).map((p) => p[1]), lo = Math.min(...w), hi = Math.max(...w); return hi - lo < 1e-9 ? u.w("lineLoad", hi) : `${u.f("lineLoad", lo)} – ${u.w("lineLoad", hi)}`; })();
  return (
    <div className="max-h-44 overflow-y-auto">
      {mine.map(({ l, k }) => (
        <div key={k} className="flex items-center gap-2 border-b border-ink-800/80 py-[3px] text-[12.5px]">
          <b className="num shrink-0 font-semibold text-ink-200">{l.case}</b>
          <span className="min-w-0 flex-1 truncate text-ink-400" title={l.label}>{l.label}</span>
          <span className="num shrink-0 text-ink-100">{size(l)}</span>
          <button type="button" className="rounded p-0.5 text-ink-500 hover:bg-red-500/15 hover:text-red-300" title={tr("เอาน้ำหนักนี้ออก", "Take this load away")} aria-label={tr(`เอาน้ำหนัก ${l.label ?? l.case} ออก`, `Remove load ${l.label ?? l.case}`)}
            onClick={() => editModel((m) => { if (slab) dropAreaLoads(m, new Set([slab]), k); else m.loads.splice(k, 1); })}><Icon name="close" size={12} /></button>
        </div>
      ))}
    </div>
  );
}

/** Case to which a new load goes: never the self-weight, which the program works out itself. */
const firstCase = (model: Model) => model.load_cases.find((x) => !x.self_weight && x.type?.toLowerCase() === "live")?.id ?? model.load_cases.find((x) => !x.self_weight)?.id ?? model.load_cases[0]?.id ?? "LL";
export function useCase(model: Model) {
  const [c, setC] = useState(() => firstCase(model));
  const known = model.load_cases.some((x) => x.id === c) ? c : firstCase(model);
  return [known, <label key="case" className="block text-[12px] text-ink-300">{tr("กรณีน้ำหนัก", "Load case")}<select className="input mt-0.5" value={known} onChange={(e) => setC(e.target.value)}>{model.load_cases.map((x) => <option key={x.id} value={x.id}>{x.id} {shownName(x.name)}</option>)}</select></label>] as const;
}

/** Folding part for the loads on the selection; the ribbon button "add load" opens it (id addload). */
export const AddGroup = ({ sum, children }: { sum?: ReactNode; children: ReactNode }) => <Group id="addload" icon="nodeload" title={tr("น้ำหนักที่ใส่", "Loads on it")} sum={sum}>{children}</Group>;
