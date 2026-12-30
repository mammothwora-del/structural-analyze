import { Fragment, useEffect, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { allowFromPlan, readLengths, type BarListOptions, type BarListResult, type BarRow, type CutPattern } from "../lib/barTypes";
import { noteText } from "../lib/checks";
import { download } from "../lib/download";
import { lang, tp, tr, type Pair } from "../lib/lang";
import { safeName } from "../lib/project";
import type { Model } from "../lib/types";
import { useStore } from "../store";
import { Icon } from "./icons";
import { ErrorBox, Field, Head, Notes, Num, Select, sheetInfo } from "./tools/kit";
import { Segments, Spinner } from "./ui";

const n = (v: number, d = 0) => v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const STATUS: Record<string, Pair> = { fail: ["ไม่ผ่าน", "fails"], not_covered: ["ไม่ครอบคลุม", "not covered"], not_run: ["ยังไม่ได้ออกแบบ", "not designed"] };
const STOCKS: Record<string, number[]> = { "10": [10], "12": [12], both: [10, 12] };
type Tab = "list" | "plan" | "order";

const Th = ({ children, left }: { children?: ReactNode; left?: boolean }) => <th className={`pb-1 ${left ? "text-left" : "pl-3 text-right"} font-normal`}>{children}</th>;
const Amber = ({ children }: { children: ReactNode }) => <div className="mb-2 rounded border border-amber-500/40 bg-amber-500/10 px-2 py-1.5 text-amber-300">{children}</div>;

/** Shape of a bar with its outside dimensions in mm, as the server drew it. */
function Shape({ r }: { r: BarRow }) {
  const s = r.sketch, k = 1.35;
  return (
    <svg width={s.w * k} height={s.h * k} viewBox={`0 0 ${s.w} ${s.h}`} role="img" aria-label={tr(r.shape_th, r.shape)} className="inline-block overflow-visible text-ink-200">
      {s.lines.map((l, i) => <polyline key={i} points={l.map((p) => p.join(",")).join(" ")} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />)}
      {s.labels.map(([x, y, t, a], i) => <text key={i} x={x} y={y} textAnchor={a} fontSize={7.6} fill="currentColor" className="num">{t}</text>)}
    </svg>
  );
}

/** One cutting pattern to scale: how a stock bar is divided, what is left at the end. */
function Strip({ p, longest, keep }: { p: CutPattern; longest: number; keep: number }) {
  const share = (c: CutPattern["cuts"][0]) => (c.cut * c.n) / longest;
  return (
    <div className="flex items-center gap-3 border-t border-ink-800 py-1">
      <div className="num w-14 shrink-0 text-right font-semibold text-ink-100">{n(p.n)} ×</div>
      <div className="min-w-0 flex-1">
        <div className="flex h-[22px] gap-px" style={{ width: `${(p.stock / longest) * 100}%` }}>
          {p.cuts.map((c) => (
            <div key={`${c.mark}-${c.cut}`} className="relative flex min-w-0 overflow-hidden rounded-[3px] bg-sky-500/20" style={{ width: `${(c.cut * c.n / p.stock) * 100}%` }}
              title={`${tr("เบอร์", "Mark")} ${c.mark}: ${c.n} × ${n(c.cut, 2)} ${tr("ม.", "m")}`}>
              {Array.from({ length: c.n }, (_, i) => <span key={i} className={`flex-1 ${i ? "border-l border-ink-900" : ""}`} />)}
              {share(c) > 0.045 && (
                <span className="absolute inset-0 flex items-center justify-center"><span className={`num whitespace-nowrap rounded px-1 text-[11px] text-ink-100 ${c.n > 1 ? "bg-ink-900/60" : ""}`}>{c.n > 1 ? `${c.n} × ` : ""}{n(c.cut, 2)}{share(c) > 0.095 && <span className="ml-1 text-ink-400">#{c.mark}</span>}</span></span>
              )}
            </div>
          ))}
          {p.rest > 0.004 && <div className={`rounded-[3px] ${p.rest >= keep ? "border border-emerald-500/50 bg-emerald-500/15" : "bg-ink-800"}`} style={{ width: `${(p.rest / p.stock) * 100}%` }} title={tr("เศษปลาย", "offcut")} />}
        </div>
      </div>
      <div className={`num w-24 shrink-0 text-right text-[12px] ${p.rest >= keep ? "text-emerald-300" : "text-ink-400"}`}>{p.rest > 0.004 ? `${tr("เหลือ", "left")} ${n(p.rest, 2)} ${tr("ม.", "m")}` : tr("พอดี", "none left")}</div>
    </div>
  );
}

/** Lengths of one bar size, typed by the user; empty = the lengths for all sizes. */
function Lengths({ value, placeholder, onChange, label }: { value: number[] | undefined; placeholder: string; onChange: (v: number[] | undefined) => void; label: string }) {
  const [text, setText] = useState<string | null>(null);
  const bad = !!text?.trim() && !readLengths(text);
  return (
    <input className={`input !h-[26px] ${bad ? "!border-red-500" : ""}`} aria-label={label} aria-invalid={bad} title={bad ? tr("ใส่ความยาว 3 ถึง 18 ม. คั่นด้วยเครื่องหมายจุลภาค", "Lengths from 3 to 18 m, with commas between them") : undefined}
      placeholder={placeholder} value={text ?? value?.join(", ") ?? ""} onChange={(e) => setText(e.target.value)}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      onBlur={() => { if (text != null) { const v = readLengths(text); if (v || !text.trim()) onChange(v ?? undefined); } setText(null); }} />
  );
}

/** Bar cut list of the RC work: every bar with its shape and cut length, the plan for cutting it from stock bars, and the order; Excel and PDF. */
export function BarListDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const o = s.barSettings;
  const [res, setRes] = useState<BarListResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(true);
  const [busy, setBusy] = useState<"" | "xlsx" | "pdf">("");
  const [tab, setTab] = useState<Tab>("list");
  const [cat, setCat] = useState("all");
  const [pdfLang, setPdfLang] = useState<"th" | "en">(() => s.reportInfo.lang ?? lang());
  const [sent, setSent] = useState<BarListResult | null>(null);      // the result whose percentages went into the BOQ
  const all = o.stock?.all ?? [10];
  const preset = Object.keys(STOCKS).find((k) => STOCKS[k].join() === all.join());
  const [own, setOwn] = useState(!preset);
  useEffect(() => {
    let live = true;
    setWaiting(true);
    const t = setTimeout(async () => {
      try { const r = await api.barList(model, o, s.rcOptions); if (live) { setRes(r); setErr(null); } }
      catch (e) { if (live) setErr((e as Error).message); }
      if (live) setWaiting(false);
    }, res ? 300 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [o, model]); // eslint-disable-line react-hooks/exhaustive-deps
  const update = (p: Partial<BarListOptions>) => s.set({ barSettings: { ...o, ...p } });
  const setStock = (key: string, v: number[] | undefined) => {
    const stock = { ...o.stock };
    if (v) stock[key] = v; else delete stock[key];
    update({ stock });
  };
  const file = async (kind: "xlsx" | "pdf") => {
    setBusy(kind);
    try {
      download(`${safeName(model.name)}-bar-cut-list.${kind}`, await api.barListFile(kind, model, o, s.rcOptions, pdfLang, sheetInfo()));
      if (res) s.set({ log: [...useStore.getState().log, `Bar cut list exported (${kind === "pdf" ? "PDF" : "Excel"}): ${res.totals.marks} marks, ${n(res.totals.pieces)} pieces, ${n(res.totals.bars)} stock bars, ${n(res.totals.bought_kg)} kg.`] });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const toBoq = () => {
    if (!res) return;
    const b = s.boqSettings;
    s.set({ boqSettings: { ...b, rc: { ...b.rc, enabled: true, allow: allowFromPlan(b.rc?.allow, res.compare) } } });
    setSent(res);
  };

  const t = res?.totals;
  const rows = res?.rows.filter((r) => cat === "all" || r.key === cat) ?? [];
  const failing = res?.missing.filter((m) => m.bars) ?? [];
  const left = res?.missing.filter((m) => !m.included) ?? [];
  const wait = <span className="flex items-center gap-2 py-6 text-ink-400"><Spinner />{tr("กำลังออกแบบเหล็กทุกส่วนและหาแผนตัด ครั้งแรกใช้ประมาณ 10 วินาที", "Designing the bars of every part and working out the cutting plan. The first time takes about 10 seconds")}</span>;
  return (
    <>
      <Head tag="INPUT">{tr("เหล็กเส้นที่ซื้อ และวิธีตัด", "Bars to buy, and how to cut")}</Head>
      <div className="grid grid-cols-4 gap-2 mb-1">
        <div className="col-span-2 text-ink-300">{tr("ความยาวเหล็กเส้นที่ร้านมี", "Stock length that your supplier has")}
          <div className="mt-0.5 flex gap-2">
            <div className="flex-1"><Segments label={tr("ความยาวเหล็กเส้น", "Stock length")} value={own ? "own" : preset ?? "own"} options={[["10", tr("10 ม.", "10 m")], ["12", tr("12 ม.", "12 m")], ["both", tr("10 และ 12 ม.", "10 and 12 m")], ["own", tr("กำหนดเอง", "Other")]]}
              onChange={(v) => { setOwn(v === "own"); if (v !== "own") setStock("all", STOCKS[v]); }} /></div>
            {own && <div className="w-28"><Lengths value={all} placeholder="6, 10, 12" label={tr("ความยาวเหล็กเส้น เมตร", "Stock lengths in m")} onChange={(v) => v && setStock("all", v)} /></div>}
          </div>
        </div>
        <Field label={tr("ทาบเหล็กเสา", "Laps of column bars")} hint={tr("แบบก่อสร้างของโปรแกรมทาบทุกชั้น", "The drawings of the program show a lap in every storey")}>
          <Select value={o.laps ?? "drawn"} onChange={(v) => update({ laps: v })} options={[["drawn", tr("ทุกชั้น ตามแบบ", "Every storey, as drawn")], ["long", tr("เมื่อหมดความยาวเส้น", "Where the stock bar ends")]]} />
        </Field>
        <Field label={tr("คิดแผนตัด", "Cutting plan for")} hint={tr("ตัดรวมทั้งงานเหลือเศษน้อยที่สุด แยกหมวดสั่งของเป็นงวดได้", "The whole job together leaves the least waste; kinds of work apart can be ordered in stages")}>
          <Select value={o.group ?? "all"} onChange={(v) => update({ group: v })} options={[["all", tr("รวมทั้งงาน", "The whole job")], ["phase", tr("แยกหมวดงานและชั้น", "Each kind of work and floor")]]} />
        </Field>
        <Field label={tr("ปัดความยาวตัดขึ้นทีละ", "Round cut lengths up to")}>
          <Select value={String(o.round ?? 10)} onChange={(v) => update({ round: +v })} options={["1", "5", "10", "20", "50"].map((k) => [k, `${k} ${tr("มม.", "mm")}`])} />
        </Field>
        <Field label={tr("เก็บเศษที่ยาวตั้งแต่ (ม.)", "Keep offcuts from (m)")}><Num value={o.keep ?? 1} step={0.1} min={0.1} max={18} onChange={(v) => v && v > 0 && v <= 18 && update({ keep: v })} /></Field>
      </div>

      {err && <ErrorBox>{err}</ErrorBox>}
      {!res && !err && wait}
      {res && t && (
        <div className={`mt-4 border-t border-ink-800 pt-3 transition-opacity ${waiting ? "opacity-60" : ""}`} aria-busy={waiting}>
          <Head tag="CALCULATED">{tr("เหล็กเสริมงาน คสล.", "Bars of the concrete work")}{waiting && <span className="ml-2 inline-block align-middle"><Spinner /></span>}</Head>
          {t.pieces > 0 && (
            <div className="grid grid-cols-4 gap-1 mb-2 text-center">
              {([[tr("เหล็กที่ต้องซื้อ", "Bars to buy"), `${n(t.bought_kg / 1000, 2)} ${tr("ตัน", "t")}`, tr(`${n(t.bars)} เส้น`, `${n(t.bars)} stock bars`)],
                [tr("เหล็กที่ใช้จริง", "Bars cut"), `${n(t.kg / 1000, 2)} ${tr("ตัน", "t")}`, tr(`${n(t.pieces)} ท่อน ${n(t.marks)} เบอร์`, `${n(t.pieces)} pieces, ${n(t.marks)} marks`)],
                [tr("เศษจากการตัด", "Cutting waste"), `${n(t.waste * 100, 1)}%`, tr(`เก็บใช้ต่อได้ ${n(t.spare_kg)} กก.`, `${n(t.spare_kg)} kg can be kept`)],
                [tr("ระยะทาบ", "Laps"), `${n(t.lap_kg)} ${tr("กก.", "kg")}`, tr(`${n(t.laps)} จุด`, `${n(t.laps)} laps`)]] as const).map(([k, v, d]) => (
                <div key={k} className="rounded-md bg-ink-800/80 py-1.5"><div className="text-[11.5px] text-ink-400">{k}</div><div className="num text-[16px] font-semibold text-ink-100">{v}</div><div className="num text-[11.5px] text-ink-400">{d}</div></div>
              ))}
            </div>
          )}
          {res.errors.map((e) => <ErrorBox key={e}>{e}</ErrorBox>)}
          {res.missing.length > 0 && (
            <Amber>
              {left.length > 0 ? tr("ส่วนเหล่านี้ยังไม่อยู่ในรายการตัด เพราะไม่ผ่านการตรวจหรือยังไม่มีเหล็กที่ออกแบบ", "These parts are not in the list: they fail their checks or have no designed bars.")
                : tr("ส่วนเหล่านี้ไม่ผ่านการตรวจ เหล็กอยู่ในรายการตามที่เป็นอยู่ ห้ามใช้ตัดจริงจนกว่าจะแก้", "These parts fail their checks. Their bars are in the list as they stand: do not cut them before the design is changed.")}
              <ul className="list-disc pl-4 mt-0.5">
                {res.missing.slice(0, 8).map((m, k) => <li key={k} title={m.ids.join(", ")}>{m.type} × {new Set(m.ids).size}, {STATUS[m.status] ? tp(STATUS[m.status]) : m.status}: {noteText(m.reason)}</li>)}
                {res.missing.length > 8 && <li>{tr(`และอีก ${res.missing.length - 8} รายการ ดูในไฟล์ Excel`, `and ${res.missing.length - 8} more, listed in the Excel file`)}</li>}
              </ul>
              {failing.length > 0 && (
                <label className="mt-1 flex items-center gap-1.5 text-ink-200"><input type="checkbox" checked={!!o.include_failing} onChange={(e) => update({ include_failing: e.target.checked })} />
                  {tr("รวมเหล็กของส่วนที่ไม่ผ่านด้วย (ค่าชั่วคราว ไว้ประมาณปริมาณ)", "Include the bars of failing parts as they stand (provisional, for quantities only)")}</label>
              )}
            </Amber>
          )}
          {(lang() === "th" ? res.warnings_th : res.warnings).map((w) => <Amber key={w}>{w}</Amber>)}
          {t.pieces === 0 && !res.missing.length && <div className="py-6 text-ink-400">{tr("โมเดลนี้ไม่มีงานคอนกรีตเสริมเหล็กที่ออกแบบได้", "This model has no reinforced concrete part that could be designed.")}</div>}

          {t.pieces > 0 && (
            <>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <div className="w-[430px]"><Segments label={tr("มุมมอง", "View")} value={tab} onChange={setTab} options={[["list", tr("รายการตัดดัด", "Bending list")], ["plan", tr("แผนตัด", "Cutting plan")], ["order", tr("สั่งซื้อ และเทียบ BOQ", "Order, and the BOQ")]]} /></div>
                {tab === "list" && <div className="ml-auto w-60"><Select value={cat} onChange={setCat} options={[["all", tr("ทุกหมวดงาน", "Every kind of work")], ...res.categories.map((c) => [c.key, tr(c.title_th, c.title)] as [string, string])]} /></div>}
              </div>

              {tab === "list" && (
                <table className="w-full">
                  <thead className="text-[12px] text-ink-400"><tr><Th left>{tr("เบอร์", "Mark")}</Th><Th left>{tr("ส่วน และตำแหน่ง", "Part and place")}</Th><Th left>{tr("เหล็ก", "Bar")}</Th><Th left>{tr("รูปดัด ระยะนอก มม.", "Shape, outside mm")}</Th><Th>{tr("ยาวตัด ม.", "Cut m")}</Th><Th>{tr("จำนวน", "No.")}</Th><Th>{tr("รวม ม.", "Total m")}</Th><Th>{tr("กก.", "kg")}</Th></tr></thead>
                  <tbody>
                    {res.categories.filter((c) => cat === "all" || c.key === cat).map((c) => (
                      <Fragment key={c.key}>
                        <tr className="border-t border-ink-700 bg-ink-800/50"><td colSpan={7} className="px-1 py-1 font-semibold text-ink-100">{tr(c.title_th, c.title)}</td><td className="num py-1 text-right font-semibold text-ink-100">{n(c.kg)}</td></tr>
                        {rows.filter((r) => r.key === c.key).map((r, k) => (
                          <tr key={k} className="border-t border-ink-800 align-middle">
                            <td className="num py-1 pr-2 font-semibold text-ink-100">{r.mark}</td>
                            <td className="py-1 pr-2" title={r.where.join(", ")}><span className="text-ink-200">{r.part}, {tr(r.pos_th, r.pos)}</span>
                              <span className="block max-w-[340px] truncate text-[11.5px] text-ink-400">{[tr(r.piece_th, r.piece), r.where.slice(0, 3).join(", ") + (r.where.length > 3 ? tr(` และอีก ${r.where.length - 3}`, ` and ${r.where.length - 3} more`) : "")].filter(Boolean).join(" | ")}</span></td>
                            <td className="num whitespace-nowrap py-1 text-ink-200">{r.bar}<span className="block text-[11.5px] text-ink-400">{r.grade}</span></td>
                            <td className="py-0.5"><Shape r={r} /></td>
                            <td className="num pl-3 text-right font-semibold text-ink-100">{n(r.cut, 2)}</td>
                            <td className="num pl-3 text-right text-ink-200">{n(r.total)}{r.pieces > 1 && <span className="block text-[11.5px] text-ink-400">{r.n} × {r.pieces}</span>}</td>
                            <td className="num pl-3 text-right text-ink-300">{n(r.length, 1)}</td><td className="num pl-3 text-right text-ink-200">{n(r.kg, 1)}</td>
                          </tr>
                        ))}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              )}

              {tab === "plan" && res.plan.map((p) => (
                <div key={`${p.bar}-${p.grade}-${p.key}`} className="mb-4">
                  <div className="mb-1 flex flex-wrap items-baseline gap-x-3"><span className="text-[14px] font-semibold text-ink-100">{p.bar} {p.grade}{p.key && `, ${tr(p.title_th, p.title)}`}</span>
                    <span className="num text-ink-300">{p.bars.map((b) => tr(`${n(b.n)} เส้น ยาว ${b.stock} ม.`, `${n(b.n)} bars of ${b.stock} m`)).join(" + ")}</span>
                    <span className="num ml-auto text-ink-400">{tr("เศษ", "waste")} {n(p.waste * 100, 1)}%{p.bought - p.lower < 0.001 ? tr(" น้อยที่สุดเท่าที่ทำได้", ", the least possible") : tr(`, ขั้นต่ำตามทฤษฎี ${n(p.lower)} ม. ซื้อ ${n(p.bought)} ม.`, `, lower bound ${n(p.lower)} m, bought ${n(p.bought)} m`)}</span></div>
                  {p.patterns.map((q, k) => <Strip key={k} p={q} longest={Math.max(...p.stock)} keep={res.options.keep} />)}
                </div>
              ))}

              {tab === "order" && (
                <>
                  <table className="mb-3 w-full">
                    <thead className="text-[12px] text-ink-400"><tr><Th left>{tr("เหล็ก", "Bar")}</Th><Th left>{tr("ชั้นคุณภาพ", "Grade")}</Th><Th>{tr("ยาวเส้นละ ม.", "Length m")}</Th><Th>{tr("จำนวนเส้น", "Bars")}</Th><Th>{tr("รวม ม.", "Total m")}</Th><Th>{tr("กก./ม.", "kg/m")}</Th><Th>{tr("น้ำหนัก กก.", "Weight kg")}</Th></tr></thead>
                    <tbody>
                      {res.order.map((r) => (
                        <tr key={`${r.bar}-${r.grade}-${r.stock}`} className="border-t border-ink-800"><td className="py-1 text-ink-100">{r.bar}</td><td className="text-ink-300">{r.grade}</td><td className="num text-right text-ink-300">{r.stock}</td>
                          <td className="num text-right text-[14px] font-semibold text-ink-100">{n(r.n)}</td><td className="num text-right text-ink-300">{n(r.length)}</td><td className="num text-right text-ink-400">{n(r.kg_per_m, 3)}</td><td className="num text-right text-ink-200">{n(r.kg)}</td></tr>
                      ))}
                      <tr className="border-t border-ink-600 font-semibold"><td colSpan={3} className="py-1 text-ink-200">{tr("รวม", "Total")}</td><td className="num text-right text-ink-100">{n(t.bars)}</td><td className="num text-right">{n(res.order.reduce((a, r) => a + r.length, 0))}</td><td /><td className="num text-right text-ink-100">{n(t.bought_kg)}</td></tr>
                    </tbody>
                  </table>
                  <Head>{tr("เทียบกับปริมาณสุทธิใน BOQ", "Against the net quantities of the BOQ")}</Head>
                  <table className="mb-1 w-full">
                    <thead className="text-[12px] text-ink-400"><tr><Th left>{tr("เหล็ก", "Bar")}</Th><Th>{tr("BOQ สุทธิ กก.", "BOQ net kg")}</Th><Th>{tr("ตามรายการตัด กก.", "Cut list kg")}</Th><Th>{tr("ที่ต้องซื้อ กก.", "To buy kg")}</Th><Th>{tr("ต้องเผื่อใน BOQ", "BOQ allowance")}</Th><Th>{tr("ยาวเส้นเฉพาะขนาดนี้ (ม.)", "Stock of this size (m)")}</Th></tr></thead>
                    <tbody>
                      {res.compare.map((c) => (
                        <tr key={c.bar} className="border-t border-ink-800"><td className="py-1 text-ink-100">{c.bar}</td><td className="num text-right text-ink-300">{n(c.boq_kg)}</td><td className="num text-right text-ink-300">{n(c.list_kg)}</td><td className="num text-right text-ink-200">{n(c.bought_kg)}</td>
                          <td className="num text-right font-semibold text-ink-100">{n(c.allow, 1)}%</td><td className="w-40 py-0.5 pl-6"><Lengths value={o.stock?.[c.bar]} placeholder={all.join(", ")} label={`${tr("ความยาวเหล็กเส้น", "Stock lengths")} ${c.bar}`} onChange={(v) => setStock(c.bar, v)} /></td></tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="mb-2 flex items-start gap-3 text-ink-400"><span className="flex-1">{tr("BOQ วัดจากศูนย์กลางถึงศูนย์กลาง ยังไม่รวมระยะทาบ ของอ และเศษ เปอร์เซ็นต์นี้คือส่วนที่ต้องเผื่อเพื่อให้ได้เท่ากับเหล็กที่ซื้อจริงตามแผนตัด", "The BOQ measures from node to node, without laps, hooks and waste. This allowance brings it to what the cutting plan buys.")}</span>
                    {sent === res
                      ? <span className="flex shrink-0 items-center gap-2 text-emerald-300">{tr("ใส่ใน BOQ แล้ว", "In the BOQ now")}<button className="btn flex items-center gap-1.5" onClick={() => s.set({ dialog: "boq" })}><Icon name="boq" size={16} />{tr("เปิด BOQ", "Open the BOQ")}</button></span>
                      : <button className="btn flex shrink-0 items-center gap-1.5" onClick={toBoq} disabled={waiting}><Icon name="boq" size={16} />{tr("ใช้เปอร์เซ็นต์นี้ใน BOQ", "Use these in the BOQ")}</button>}</div>
                </>
              )}
              <Notes items={res.notes} th={res.notes_th} />
            </>
          )}
        </div>
      )}
      <div className="dialog-foot items-center">
        <button className="btn flex-1" onClick={onDone}>{tr("ปิด", "Close")}</button>
        <div className="w-32"><Segments label={tr("ภาษาในไฟล์ PDF", "Language of the PDF")} value={pdfLang} onChange={setPdfLang} options={[["th", "ไทย", tr("PDF ภาษาไทย", "PDF in Thai")], ["en", "Eng", tr("PDF ภาษาอังกฤษ", "PDF in English")]]} /></div>
        <button className="btn-primary flex-1" disabled={!t?.pieces || !!busy || waiting} onClick={() => file("pdf")}>{busy === "pdf" ? tr("กำลังทำไฟล์", "Preparing") : tr("ดาวน์โหลด PDF", "Download PDF")}</button>
        <button className="btn-primary flex-1" disabled={!t?.pieces || !!busy || waiting} onClick={() => file("xlsx")}>{busy === "xlsx" ? tr("กำลังทำไฟล์", "Preparing") : tr("ดาวน์โหลด Excel (.xlsx)", "Download Excel (.xlsx)")}</button>
      </div>
    </>
  );
}
