import { useState, type ReactNode } from "react";
import { download } from "../../lib/download";
import { safeName } from "../../lib/project";
import { lang, tr } from "../../lib/lang";
import { useStore } from "../../store";
import { Icon } from "../icons";
import { checkName } from "../../lib/checks";

/** Shared pieces of the practical tools' dialogs. */
export const Field = ({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) => (
  <label className="block text-ink-300" title={hint}>{label}<div className="mt-0.5">{children}</div></label>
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
  <div className="mb-1.5 mt-4 flex items-center justify-between gap-2 border-t border-ink-800 pt-3 first:mt-0 first:border-t-0 first:pt-0">
    <span className="text-[13px] font-semibold text-ink-100">{children}</span>
    {tag && <span className={`tag ${tag === "CALCULATED" ? "bg-emerald-500/15 text-emerald-300" : tag === "ASSUMED" ? "bg-amber-500/15 text-amber-300" : "bg-sky-500/15 text-sky-300"}`}>{tag === "CALCULATED" ? tr("คำนวณจริง", "CALCULATED") : tag === "ASSUMED" ? tr("สมมติ", "ASSUMED") : tr("ค่าที่ใส่", "INPUT")}</span>}
  </div>
);

export const ErrorBox = ({ children }: { children: ReactNode }) => (
  <div className="my-2 flex items-start gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-red-200"><Icon name="alert" size={17} className="mt-px" /><span>{children}</span></div>
);
/** Notes of the server; `th`: their Thai text where the server has one. */
export const Notes = ({ items, th }: { items: string[]; th?: string[] }) => (
  <ul className="my-2 list-disc space-y-0.5 pl-4 text-[12px] leading-snug text-ink-400">{(lang() === "th" && th?.length ? th : items).map((n, k) => <li key={k}>{n}</li>)}</ul>
);

/** Server check: name, clause, demand and capacity in a display unit, ratio = demand / capacity. */
export interface ToolCheck { id: string; name: string; clause?: string; demand: number; capacity: number; unit: string; ratio: number; where?: string }

export function CheckTable({ checks }: { checks: ToolCheck[] }) {
  const n = (v: number) => Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 2 });
  return (
    <table className="mb-1 w-full">
      <thead className="text-ink-400"><tr><th className="text-left font-medium">{tr("ข้อที่ตรวจ", "Check")}</th><th className="text-right font-medium">{tr("แรง / กำลัง", "Demand / capacity")}</th><th className="pl-3 text-right font-medium">{tr("อัตราส่วน", "Ratio")}</th></tr></thead>
      <tbody>
        {checks.map((c) => (
          <tr key={c.id} className="border-t border-ink-800">
            <td className="py-1 text-ink-200">{checkName(c.name)}{(c.clause || c.where) && <span className="block text-[11.5px] text-ink-400">{[c.clause, checkName(c.where)].filter(Boolean).join(", ")}</span>}</td>
            <td className="num text-right text-ink-300 whitespace-nowrap pl-2">{n(c.demand)} / {n(c.capacity)} {c.unit}</td>
            <td className={`num w-14 text-right font-semibold ${c.ratio > 1 ? "text-red-300" : c.ratio > 0.9 ? "text-amber-300" : "text-emerald-300"}`}>{c.ratio.toFixed(2)}</td>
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
