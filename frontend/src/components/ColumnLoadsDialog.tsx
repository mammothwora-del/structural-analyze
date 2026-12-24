import { useEffect, useState } from "react";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import { columnLoads, columnLoadsXlsx, type ColumnLoadOptions, type ColumnLoads } from "../lib/workflow";
import { tr } from "../lib/lang";
import { useStore, useU } from "../store";
import { ErrorBox, Field, Head, Notes, Num } from "./tools/kit";

/** ตารางน้ำหนักลงฐานราก: loads per support and the number of piles from a safe load the user gives. */
export function ColumnLoadsDialog({ onDone }: { onDone: () => void }) {
  const { model } = useStore();
  const u = useU();
  const [opt, setOpt] = useState<ColumnLoadOptions>({ pile_safe_load: null, footing_percent: 10, min_piles: 1 });
  const [res, setRes] = useState<ColumnLoads | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    setBusy(true);
    const t = setTimeout(async () => {
      try { const r = await columnLoads(model!, opt); if (live) { setRes(r); setErr(null); } }
      catch (e) { if (live) setErr((e as Error).message); } finally { if (live) setBusy(false); }
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [model, opt]);
  const F = u.u("force");
  const n = (v: number | undefined) => (v == null ? "" : u.f("force", v));
  const cols: [string, (r: ColumnLoads["rows"][number]) => string][] = [
    ["D", (r) => n(r.D)], ["L", (r) => n(r.L)], ["D+L", (r) => n(r.DL)],
    ...(res?.has.W ? [["W max", (r) => n(r.Wmax)], ["W min", (r) => n(r.Wmin)], [tr("W ราบ", "W horiz."), (r) => n(r.Wh)]] as typeof cols : []),
    ...(res?.has.E ? [["E max", (r) => n(r.Emax)], ["E min", (r) => n(r.Emin)], [tr("E ราบ", "E horiz."), (r) => n(r.Eh)]] as typeof cols : []),
    ["Nu max", (r) => n(r.Umax)], ["Nu min", (r) => n(r.Umin)],
    ["piles", (r) => (r.piles == null ? "–" : String(r.piles))],
  ];
  const xlsx = async () => {
    setBusy(true); setErr(null);
    try { download(`${safeName(model!.name)}-foundation-loads.xlsx`, await columnLoadsXlsx(model!, opt)); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div>
      <Head tag="INPUT">{tr("เสาเข็ม (ไม่ใส่ก็ได้)", "Piles (optional)")}</Head>
      <div className="grid grid-cols-3 gap-2">
        <Field label={`${tr("น้ำหนักปลอดภัยต่อเข็ม", "Safe load per pile")} (${F})`} hint={tr("จากรายงานดินหรือผู้ผลิตเข็ม เว้นว่าง = ไม่คิดจำนวนเข็ม", "From the soil report or the pile supplier. Empty = no pile count.")}>
          <Num value={opt.pile_safe_load == null ? null : u.c("force", opt.pile_safe_load)} allowNull step={1} placeholder={tr("จากรายงานดิน", "from the soil report")} onChange={(v) => setOpt({ ...opt, pile_safe_load: v == null || v <= 0 ? null : u.si("force", v) })} />
        </Field>
        <Field label={tr("เผื่อน้ำหนักฐานราก (%)", "Allowance for the footing weight (%)")}><Num value={opt.footing_percent} step={1} min={0} onChange={(v) => setOpt({ ...opt, footing_percent: Math.max(0, v ?? 0) })} /></Field>
        <Field label={tr("เข็มอย่างน้อยต่อฐาน", "Least piles per footing")}><Num value={opt.min_piles} step={1} min={1} onChange={(v) => setOpt({ ...opt, min_piles: Math.max(1, Math.round(v ?? 1)) })} /></Field>
      </div>
      {err && <ErrorBox>{err}</ErrorBox>}
      <Head tag="CALCULATED">{tr("แรงลงฐานแต่ละจุด ลงล่างเป็นบวก", "Loads per support, positive downwards")} ({F}){busy && tr(" กำลังคำนวณ", " calculating")}</Head>
      {res && (
        <div className="max-h-[46vh] overflow-auto border border-ink-800 rounded-md">
          <table className="w-full">
            <thead className="text-ink-400 text-right sticky top-0 bg-ink-900"><tr><th className="text-left px-2 py-1 font-medium">{tr("เสา", "Column")}</th>{cols.map(([h]) => <th key={h} className="px-2 font-medium">{h === "piles" ? tr("จำนวนเข็ม", "Piles") : h}</th>)}</tr></thead>
            <tbody>
              {res.rows.map((r) => (
                <tr key={r.node} className="border-t border-ink-800"><td className="px-2 text-ink-200">{r.grid}</td>{cols.map(([h, f]) => <td key={h} className="num whitespace-nowrap px-2 py-1 text-right text-ink-300">{f(r)}</td>)}</tr>
              ))}
              <tr className="border-t border-ink-700 font-semibold text-ink-200"><td className="px-2">{tr("รวม", "Total")}</td>
                {cols.map(([h]) => <td key={h} className="num whitespace-nowrap px-2 py-1 text-right">{h === "D" ? n(res.totals.D) : h === "L" ? n(res.totals.L) : h === "D+L" ? n(res.totals.DL) : h === "piles" ? res.totals.piles ?? "–" : ""}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
      {!!res?.walls.length && (
        <>
          <Head tag="CALCULATED">{tr("แรงใต้ผนัง (ไม่รวมในตารางบน)", "Under the walls, not in the table above")}</Head>
          <div className="max-h-[24vh] overflow-auto border border-ink-800 rounded">
            <table className="w-full">
              <thead className="text-ink-400 text-right sticky top-0 bg-ink-900"><tr><th className="text-left px-2 py-1 font-medium">{tr("ผนัง", "Wall")}</th>{[`${tr("ยาว", "Length")} (${u.u("length")})`, `D (${F})`, `L (${F})`, `D+L (${F})`, `D+L (${u.u("lineLoad")})`].map((h) => <th key={h} className="px-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>{res.walls.map((w) => (
                <tr key={w.id} className="border-t border-ink-800"><td className="px-2 text-ink-200">{w.id}</td>{[u.f("length", w.length, 2), n(w.D), n(w.L), n(w.DL), u.f("lineLoad", w.per_m)].map((v, k) => <td key={k} className="num whitespace-nowrap px-2 py-1 text-right text-ink-300">{v}</td>)}</tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
      {res && <Notes items={res.notes} />}
      <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
        <button className="btn flex-1" onClick={onDone}>{tr("ปิด", "Close")}</button>
        <button className="btn-primary flex-1" disabled={busy || !res} onClick={xlsx}>{tr("ดาวน์โหลด Excel ภาษาไทย หน่วย กก.", "Download Excel, Thai, kg")}</button>
      </div>
    </div>
  );
}
