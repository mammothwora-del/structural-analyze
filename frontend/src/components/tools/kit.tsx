import { useState, type ReactNode } from "react";
import { download } from "../../lib/download";
import { safeName } from "../../lib/project";
import { useStore } from "../../store";

/** Shared pieces of the practical tools' dialogs. */
export const Field = ({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) => (
  <label className="block text-ink-400" title={hint}>{label}<div className="mt-0.5">{children}</div></label>
);

/** Number input that lets the user clear and retype the value; empty gives null (only where allowNull is set). */
export function Num({ value, onChange, step = 0.1, min, max, allowNull, placeholder }: {
  value: number | null; onChange: (v: number | null) => void; step?: number; min?: number; max?: number; allowNull?: boolean; placeholder?: string;
}) {
  const [text, setText] = useState<string | null>(null);
  return (
    <input className="input" type="number" step={step} min={min} max={max} placeholder={placeholder}
      value={text ?? (value == null ? "" : String(+value.toFixed(6)))}
      onChange={(e) => {
        setText(e.target.value);
        if (e.target.value === "") { if (allowNull) onChange(null); return; }
        const v = +e.target.value;
        if (Number.isFinite(v)) onChange(v);
      }}
      onBlur={() => setText(null)} />
  );
}

export const Select = <T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: [T, string][] }) => (
  <select className="input" value={value} onChange={(e) => onChange(e.target.value as T)}>{options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
);

export const Head = ({ children, tag }: { children: ReactNode; tag?: "INPUT" | "ASSUMED" | "CALCULATED" }) => (
  <div className="flex items-center justify-between mt-3 mb-1">
    <span className="font-semibold text-ink-200">{children}</span>
    {tag && <span className={`tag ${tag === "CALCULATED" ? "bg-emerald-500/15 text-emerald-300" : tag === "ASSUMED" ? "bg-amber-500/15 text-amber-300" : "bg-sky-500/15 text-sky-300"}`}>{tag}</span>}
  </div>
);

export const ErrorBox = ({ children }: { children: ReactNode }) => (
  <div className="my-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{children}</div>
);
export const Notes = ({ items }: { items: string[] }) => (
  <ul className="list-disc pl-4 space-y-0.5 text-ink-400 my-2">{items.map((n, k) => <li key={k}>{n}</li>)}</ul>
);

/** Server check: name, clause, demand and capacity in a display unit, ratio = demand / capacity. */
export interface ToolCheck { id: string; name: string; clause?: string; demand: number; capacity: number; unit: string; ratio: number; where?: string }

export function CheckTable({ checks }: { checks: ToolCheck[] }) {
  const n = (v: number) => Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 2 });
  return (
    <table className="w-full mb-1">
      <tbody>
        {checks.map((c) => (
          <tr key={c.id} className="border-t border-ink-800">
            <td className="py-0.5 text-ink-200">{c.name}{c.clause ? <span className="text-ink-400"> [{c.clause}]</span> : null}{c.where ? <span className="text-ink-400"> · {c.where}</span> : null}</td>
            <td className="num text-right text-ink-300 whitespace-nowrap pl-2">{n(c.demand)} / {n(c.capacity)} {c.unit}</td>
            <td className={`num text-right w-14 ${c.ratio > 1 ? "text-red-300" : "text-emerald-300"}`}>{(c.ratio * 100).toFixed(0)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Open an HTML calculation sheet in a new tab. The tab opens inside the click, so pop-up blockers allow it. */
export async function openSheet(name: string, make: () => Promise<Blob>) {
  const tab = window.open("", "_blank");
  if (tab) tab.document.write("<p style='font-family:sans-serif;padding:24px'>กำลังทำรายการคำนวณ…</p>");
  try {
    const doc = await make();
    if (tab) tab.location.href = URL.createObjectURL(new Blob([doc], { type: "text/html" }));
    else download(`${safeName(name)}-calc-sheet.html`, doc);
  } catch (e) { tab?.close(); throw e; }
}

/** Header fields for a calculation sheet, from the project information the user typed in the report dialog. */
export const sheetInfo = () => {
  const { reportInfo: i, model } = useStore.getState();
  return { project: i.project || model?.name, owner: i.owner, location: i.location, engineer: i.engineer, license: i.license, revision: i.revision };
};
