import { useEffect, useRef, useState, type ReactNode } from "react";
import { checkName, noteText } from "../lib/checks";
import { lang, tr } from "../lib/lang";
import { shownName } from "../lib/names";
import type { FootingCheck, Model } from "../lib/types";
import { useStore } from "../store";
import { Icon } from "./icons";
import { ErrorBox, Field, Head, Num as NumInput, Select } from "./tools/kit";
import { Empty, Spinner } from "./ui";

export const KG = 101.97162;
export const ratio = (u: number | null | undefined) => (u == null ? "–" : u >= 99 ? "> 99" : u.toFixed(2));
export const tone = (g: { status: string; util?: number | null }) => (g.status === "not_covered" ? "text-amber-300" : g.status === "fail" ? "text-red-300" : "text-emerald-300");
export const mm = (m: number) => (m * 1000).toFixed(0);
/** Spacing in metres the way drawings write it: 0.15, 0.175. */
export const at = (bar: string, cm: number) => `${bar} @ ${(cm / 100).toFixed(3).replace(/0$/, "")}`;
/** 3 footings, ฐาน 3 จุด: number with its unit. */
export const count = (n: number, th: string, one: string) => tr(`${n} ${th}`, `${n} ${one}${n === 1 ? "" : "s"}`);
export const names = (list: string[]) => list.map((x) => shownName(x)).join(", ");

/** Demand and capacity of a check in SI, with the kg units of Thai practice under it. */
function values(c: FootingCheck): [string, string?] {
  const a = Math.abs(c.demand), b = Math.abs(c.capacity), n = (v: number, d: number) => v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
  const two = (d: number, unit: string, k: number, dk: number, kg: string): [string, string] => [`${n(a, d)} / ${n(b, d)} ${unit}`, `${n(a * k, dk)} / ${n(b * k, dk)} ${kg}`];
  switch (c.unit) {
    case "kN": return two(1, "kN", KG, 0, "kg");
    case "kN·m": return two(1, "kN·m", KG, 0, "kg-m");
    case "kN·m/m": return two(2, "kN·m/m", KG, 0, "kg-m/m");
    case "kN/m": return two(1, "kN/m", KG, 0, "kg/m");
    case "kN/m²": return two(1, "kN/m²", KG / 1000, 2, "t/m²");
    case "ratio": return [`${n(a, 4)} / ${n(b, 4)}`];
    case "": return [`${n(a, a < 0.1 ? 4 : 2)} / ${n(b, b < 0.1 ? 4 : 2)}`];
    case "bars": case "legs": case "layers": return [`${n(a, 0)} / ${n(b, 0)} ${{ bars: tr("เส้น", "bars"), legs: tr("ขา", "legs"), layers: tr("ชั้น", "layers") }[c.unit]}`];
    default: return [`${n(a, c.unit.startsWith("cm²") ? 2 : 1)} / ${n(b, c.unit.startsWith("cm²") ? 2 : 1)} ${c.unit}`];
  }
}

/** Every check of one type. The numbers behind a check show when the pointer rests on its line. */
export function Checks({ checks }: { checks: (FootingCheck & { name_th?: string })[] }) {
  return (
    <table className="w-full">
      <thead className="text-ink-400"><tr><th className="pb-1 text-left font-medium">{tr("ข้อที่ตรวจ", "Check")}</th><th className="pb-1 text-right font-medium">{tr("แรง / กำลัง", "Demand / capacity")}</th><th className="pb-1 pl-3 text-right font-medium">{tr("อัตราส่วน", "Ratio")}</th></tr></thead>
      <tbody>
        {checks.map((c, k) => {
          const [si, kg] = values(c);
          return (
            <tr key={`${c.id}-${k}`} className="border-t border-ink-800 align-top" title={Object.entries(c.detail).map(([q, v]) => `${q}: ${typeof v === "number" ? +v.toFixed(3) : String(v)}`).join("\n")}>
              <td className="py-1 text-ink-200">{lang() === "th" && c.name_th ? c.name_th : checkName(c.name)}<span className="block text-[11.5px] text-ink-400">{[c.clause, c.combo, checkName(shownName(c.where))].filter(Boolean).join(", ")}</span></td>
              <td className="num whitespace-nowrap py-1 pl-3 text-right text-ink-300">{si}{kg && <span className="block text-[11.5px] text-ink-400">{kg}</span>}</td>
              <td className={`num w-16 py-1 text-right font-semibold ${c.ratio > 1 + 1e-9 ? "text-red-300" : c.ratio > 0.9 ? "text-amber-300" : "text-emerald-300"}`}>{ratio(c.ratio)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Run a design, keep its result and the options it used, and save them to the model on request. */
export function useDesign<O extends object, R extends { options: O; groups: { name: string; status: string }[] }>(first: Partial<O>, call: (o: Partial<O>) => Promise<R>, write: (m: Model, o: Partial<O>) => void, skip = false) {
  const [opt, put] = useState<Partial<O>>(first);
  const [res, setRes] = useState<R | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(!skip);
  const [open, setOpen] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const alive = useRef(true);
  const run = async (o: Partial<O>) => {
    setBusy(true); setErr(null);
    try {
      const r = await call(o);
      if (!alive.current) return;
      setRes(r); put(r.options); setDirty(false);
      setOpen((p) => p ?? (r.groups.find((g) => g.status === "fail") ?? r.groups[0])?.name ?? null);
    } catch (e) { if (alive.current) setErr((e as Error).message); } finally { if (alive.current) setBusy(false); }
  };
  useEffect(() => { alive.current = true; if (!skip) run(opt); return () => { alive.current = false; }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const setOpt = (o: Partial<O>) => { put(o); setDirty(true); };
  const save = () => { useStore.getState().editModel((m) => write(m, opt)); run(opt); };
  return { opt, setOpt, res, err, busy, open, dirty, toggle: (n: string) => setOpen((p) => (p === n ? null : n)), save };
}

/* ---- options */
export const Intro = ({ children }: { children: ReactNode }) => <p className="mb-3 max-w-[860px] leading-relaxed text-ink-300">{children}</p>;
/** Always said beside the options: what they are. */
export const START = () => tr("ค่าในช่องด้านล่างเป็นค่าเริ่มต้น ไม่ใช่ค่าที่ออกแบบแล้ว", "The options below are starting values, not a design.");
export const Options = ({ title, children }: { title: string; children: ReactNode }) => <><Head tag="INPUT">{title}</Head><div className="mb-2 grid grid-cols-4 items-end gap-x-2.5 gap-y-2">{children}</div></>;
export function Num<O extends object>({ opt, setOpt, k, label, scale = 1, step, placeholder }: { opt: Partial<O>; setOpt: (o: Partial<O>) => void; k: keyof O; label: string; scale?: number; step: number; placeholder?: string }) {
  const v = opt[k] as number | null | undefined;
  return <Field label={label}><NumInput value={v == null ? null : +(v * scale).toFixed(3)} step={step} min={0} placeholder={placeholder ?? (v === undefined ? "…" : undefined)} allowNull={!!placeholder} onChange={(x) => setOpt({ ...opt, [k]: x == null ? null : x / scale })} /></Field>;
}
export const Pick = <T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) => <Field label={label}><Select value={value} options={options} onChange={onChange} /></Field>;
export const GRADES = ["SD40", "SD30", "SD50", "SR24"].map((g) => [g, g] as [string, string]);
/** Bar sizes that the program may choose from. */
export const Bars = ({ sizes, bars, onChange, label }: { sizes: string[]; bars: string[]; onChange: (b: string[]) => void; label?: string }) => (
  <div className="mb-2 flex flex-wrap items-center gap-1.5 text-ink-300">
    <span className="mr-1">{label ?? tr("ขนาดเหล็กที่ให้เลือกใช้", "Bar sizes to choose from")}</span>
    {sizes.map((b) => {
      const on = bars.includes(b);
      return (
        <button key={b} type="button" role="checkbox" aria-checked={on} onClick={() => onChange(on ? bars.filter((x) => x !== b) : sizes.filter((x) => x === b || bars.includes(x)))}
          className={`num flex items-center gap-1.5 rounded-md border px-2 py-0.5 ${on ? "border-accent/60 bg-accent/15 font-semibold text-ink-100" : "border-ink-700 text-ink-400 hover:text-ink-200"}`}>{on && <Icon name="check" size={13} weight={2.4} />}{b}</button>
      );
    })}
  </div>
);

/* ---- results */
type Counts = { ok: number; fail: number; nc?: number };
/** What was designed, with the number of types that pass, fail and are not covered. */
export function Result({ title, sum, children }: { title: ReactNode; sum: Counts; children?: ReactNode }) {
  const chip = (n: number, cls: string, th: string, en: string) => n > 0 && <span className={`tag ${cls}`}>{tr(th, en)} {n}</span>;
  return (
    <>
      <Head tag="CALCULATED"><span className="flex flex-wrap items-center gap-2">{title}
        {chip(sum.ok, "bg-emerald-500/15 text-emerald-300", "ผ่าน", "OK")}{chip(sum.fail, "bg-red-500/15 text-red-300", "ไม่ผ่าน", "FAIL")}{chip(sum.nc ?? 0, "bg-amber-500/15 text-amber-300", "ไม่ครอบคลุม", "NOT COVERED")}
      </span></Head>
      {children}
    </>
  );
}
export const NotCovered = ({ items }: { items: { id?: string; label: string; reason: string }[] }) => (items.length ? (
  <div className="mb-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-amber-200">
    <div className="flex items-center gap-1.5 font-semibold"><Icon name="alert" size={16} />{tr("ส่วนที่ยังไม่ครอบคลุม", "Not covered")}</div>
    <ul className="mt-0.5 list-disc space-y-0.5 pl-6 leading-snug">{items.map((n, k) => <li key={n.id ?? k}>{shownName(n.label)}: {noteText(n.reason)}</li>)}</ul>
  </div>
) : null);

/** One type of a part: a line with its bars, opened to the drawings and every check. */
export function Type({ g, size, bars, n, open, toggle, children }: { g: { name: string; status: string; util: number | null }; size: ReactNode; bars: ReactNode; n: string; open: boolean; toggle: () => void; children: ReactNode }) {
  return (
    <div className={`border-t border-ink-800 ${open ? "bg-ink-850" : ""}`}>
      <button type="button" aria-expanded={open} onClick={toggle} className="grid w-full grid-cols-[14px_minmax(0,17rem)_minmax(0,1fr)_auto_5.5rem] items-center gap-x-3 px-2 py-1.5 text-left hover:bg-ink-800">
        <Icon name="down" size={14} className={`text-ink-500 transition-transform ${open ? "" : "-rotate-90"}`} />
        <span className="leading-snug"><b className="mr-1.5 font-semibold text-ink-100">{g.name}</b><span className="text-ink-300">{size}</span></span>
        <span className="leading-snug text-ink-300">{bars}</span>
        <span className="whitespace-nowrap text-ink-400">{n}</span>
        <span className={`num text-right font-semibold ${tone(g)}`}>{g.status === "not_covered" ? tr("ไม่ครอบคลุม", "not covered") : ratio(g.util)}</span>
      </button>
      {open && <div className="space-y-2 px-3 pb-3 pl-9">{children}</div>}
    </div>
  );
}
export const Facts = ({ children }: { children: ReactNode }) => <div className="leading-snug text-ink-400">{children}</div>;
const LEVEL: Record<string, string> = { error: "text-red-300", warn: "text-amber-300", info: "text-ink-300" };
export const Flags = ({ flags }: { flags: { level: string; text: string; text_th?: string; where?: string }[] }) => (flags.length ? (
  <ul className="space-y-1">{flags.map((f, k) => (
    <li key={k} className={`flex items-start gap-1.5 leading-snug ${LEVEL[f.level] ?? LEVEL.info}`}><Icon name={f.level === "info" ? "info" : "alert"} size={15} className="mt-px" /><span>{f.where ? `${f.where.split(", ").map(shownName).join(", ")}: ` : ""}{noteText(f.text, f.text_th)}</span></li>
  ))}</ul>
) : null);
/** Reinforcement drawings: on white in both screen modes, as they are printed. */
export const Figures = ({ svg, wide }: { svg: (string | undefined)[]; wide?: boolean }) => {
  const s = svg.filter((x): x is string => !!x);
  return s.length ? <div className={`grid items-start gap-2 ${wide ? "" : s.length > 1 ? "grid-cols-2" : "grid-cols-[minmax(0,26rem)]"}`}>{s.map((x, k) => <div key={k} className="rounded-md bg-white p-1.5" dangerouslySetInnerHTML={{ __html: x }} />)}</div> : null;
};
export const Working = ({ children }: { children: ReactNode }) => <div className="flex items-center gap-2 py-4 text-ink-300"><Spinner />{children}</div>;
export const Nothing = ({ icon, title, children }: { icon: Parameters<typeof Empty>[0]["icon"]; title: string; children?: ReactNode }) => <Empty icon={icon} title={title}>{children}</Empty>;
export const Failed = ({ err }: { err: string | null }) => (err ? <ErrorBox>{err}</ErrorBox> : null);
export const Foot = ({ busy, dirty, onDone, save }: { busy: boolean; dirty?: boolean; onDone: () => void; save?: () => void }) => (
  <div className="dialog-foot items-center justify-end">
    {dirty && !busy && <span className="mr-auto text-amber-300">{tr("แก้ตัวเลือกแล้ว ผลด้านบนยังเป็นของค่าเดิม", "Options changed. The result above is still that of the old ones.")}</span>}
    <button className="btn" onClick={onDone}>{tr("ปิด", "Close")}</button>
    {save && <button className="btn-primary flex items-center gap-2" disabled={busy} onClick={save}>{busy ? <><Spinner />{tr("กำลังออกแบบ", "Designing")}</> : tr("บันทึกค่าและออกแบบใหม่", "Save the options and design")}</button>}
  </div>
);
