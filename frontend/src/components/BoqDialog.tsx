import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import type { BoqOptions, BoqResult, Model } from "../lib/types";
import type { RcBoqOptions } from "../lib/boqTypes";
import { tr } from "../lib/lang";
import { useStore } from "../store";
import { BoqRc } from "./BoqRc";
import { Spinner } from "./ui";
import { ErrorBox, Head, Notes } from "./tools/kit";

const kg = (v: number) => (v >= 10000 ? `${(v / 1000).toFixed(2)} t` : `${v.toFixed(0)} kg`);
const money = (v: number | null | undefined) => (v == null ? "–" : v.toLocaleString(undefined, { maximumFractionDigits: 0 }));

/** Steel mass per section and the reinforced concrete work (concrete, formwork, bars), with optional prices; Excel export with live formulas. */
export function BoqDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [hasRc] = useState(() => !!model.walls?.length || model.supports.some((p) => p.footing) || model.elements.some((e) => model.materials?.[model.sections[e.section]?.material]?.kind === "concrete"));
  // the reinforced concrete part is on from the first opening for models that have any
  const [o, setO] = useState<BoqOptions>(() => (hasRc && !s.boqSettings.rc ? { ...s.boqSettings, rc: { enabled: true } } : s.boqSettings));
  const rcOn = hasRc && o.rc?.enabled !== false;
  const [res, setRes] = useState<BoqResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const request = (opt: BoqOptions, rc: boolean): BoqOptions => ({ ...opt, rc: rc ? { ...opt.rc, rc_options: s.rcOptions } as RcBoqOptions : undefined });
  useEffect(() => { if (o !== s.boqSettings) s.set({ boqSettings: o }); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let live = true;
    const t = setTimeout(async () => {
      setWaiting(true);
      try {
        if (rcOn && !res) { const first = await api.boq(model, request(o, false)); if (live) setRes(first); }     // steel at once, the RC designs take longer
        const r = await api.boq(model, request(o, rcOn));
        if (live) { setRes(r); setErr(null); }
      } catch (e) { if (live) setErr((e as Error).message); }
      if (live) setWaiting(false);
    }, res ? 250 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [o, model]); // eslint-disable-line react-hooks/exhaustive-deps
  const update = (p: Partial<BoqOptions>) => { const next = { ...o, ...p }; setO(next); s.set({ boqSettings: next }); };
  const setPrice = (k: string, v: string) => {
    const prices = { ...o.prices };
    if (v === "" || !(+v >= 0)) delete prices[k]; else prices[k] = +v;
    update({ prices });
  };
  const excel = async () => {
    setBusy(true);
    try {
      download(`${safeName(model.name)}-BOQ.xlsx`, await api.boqXlsx(model, request(o, rcOn)));
      s.set({ log: [...useStore.getState().log, `Quantities exported to Excel${res ? `: ${[steel.length ? `steel ${kg(res.totals.steel_mass)}${o.allowance ? ` (+${o.allowance}% allowance)` : ""}` : "",
        res.rc ? `concrete ${res.rc.totals.concrete.toFixed(1)} m³, bars ${kg(res.rc.totals.rebar_total)}` : ""].filter(Boolean).join(", ")}` : ""}.`] });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const steel = res?.rows.filter((r) => r.kind === "steel") ?? [];
  const conc = rcOn ? [] : res?.rows.filter((r) => r.kind === "concrete") ?? [];
  const showSteel = !rcOn || !res || steel.length > 0;
  const cur = o.currency || "";
  return (
    <>
      <div className="grid grid-cols-4 gap-2 mb-2">
        {showSteel && <label className="text-ink-300">{tr("เผื่อเหล็ก (%)", "Steel allowance (%)")}<input className="input mt-0.5" type="number" min={0} max={100} step={1} value={o.allowance} onChange={(e) => update({ allowance: Math.min(100, Math.max(0, +e.target.value || 0)) })} /></label>}
        <label className="text-ink-300">{tr("สกุลเงิน", "Currency")}<input className="input mt-0.5" value={o.currency} maxLength={8} onChange={(e) => update({ currency: e.target.value })} /></label>
        {showSteel && <label className="text-ink-300">{tr("ราคาเหล็ก / กก.", "Steel price / kg")}<input className="input mt-0.5" type="number" min={0} step={0.5} placeholder={tr("ยังไม่ใส่", "none")} value={o.prices.steel ?? ""} onChange={(e) => setPrice("steel", e.target.value)} /></label>}
        {!rcOn && <label className="text-ink-300">{tr("คอนกรีต / ลบ.ม.", "Concrete / m³")}<input className="input mt-0.5" type="number" min={0} step={100} placeholder={tr("ยังไม่ใส่", "none")} value={o.concrete_price ?? ""} onChange={(e) => update({ concrete_price: e.target.value === "" ? null : Math.max(0, +e.target.value) })} /></label>}
      </div>
      <div className="text-ink-400 mb-2">{tr("ใส่ราคาของคุณเอง โปรแกรมไม่สมมติราคาให้ ช่องค่างานจึงว่างจนกว่าจะใส่", "Prices are your own figures: nothing is assumed, so costs stay empty until you enter them.")}{showSteel && tr(" ค่าเผื่อเหล็กใช้แทนจุดต่อ แผ่นเหล็ก สลัก และเศษ ซึ่งไม่มีในโมเดล ราคาของแต่ละกลุ่มด้านล่างใช้แทนราคาเหล็กรวม", " The steel allowance covers connections, plates, bolts and waste, which are not in the model. A price per family below replaces the steel price for that family.")}</div>
      {hasRc && (
        <label className="flex items-center gap-1.5 mb-2 text-ink-200">
          <input type="checkbox" checked={rcOn} onChange={(e) => update({ rc: { ...o.rc, enabled: e.target.checked } })} />
          {tr("รวมงาน คสล.: คอนกรีต ไม้แบบ เหล็กเสริม", "Reinforced concrete work with formwork and bars")}
        </label>
      )}
      {err && <ErrorBox>{err}</ErrorBox>}
      {res && (
        <>
          {showSteel && <Head tag="CALCULATED">{tr("เหล็กรูปพรรณ", "Structural steel")} {kg(res.totals.steel_mass)}{res.allowance ? tr(`, รวมค่าเผื่อ ${kg(res.totals.steel_mass_total)}`, `, ${kg(res.totals.steel_mass_total)} with allowance`) : ""}{!rcOn && res.totals.concrete_volume ? tr(`, คอนกรีต ${res.totals.concrete_volume.toFixed(2)} ลบ.ม.`, `, concrete ${res.totals.concrete_volume.toFixed(2)} m³`) : ""}</Head>}
          {steel.length > 0 && (
            <table className="w-full mb-2">
              <thead><tr className="text-ink-400 text-[11px]"><th className="text-left font-normal">{tr("หน้าตัด", "Section")}</th><th className="text-left font-normal">{tr("ขนาด", "Size")}</th><th className="text-right font-normal">{tr("จำนวน", "No.")}</th><th className="text-right font-normal">{tr("ความยาว ม.", "Length m")}</th><th className="text-right font-normal">{tr("กก./ม.", "kg/m")}</th><th className="text-right font-normal">{o.allowance ? `kg +${o.allowance}%` : tr("น้ำหนัก กก.", "Mass kg")}</th><th className="text-right font-normal">{tr("ค่างาน", "Cost")} {cur}</th></tr></thead>
              <tbody>
                {steel.map((r) => (
                  <tr key={r.section} className="border-t border-ink-800" title={`kg/m from ${r.mass_source}; ${r.roles.join(", ")}`}>
                    <td className="font-mono text-ink-200">{r.section}</td><td className="text-ink-300">{r.description}</td>
                    <td className="num text-right text-ink-400">{r.n}</td><td className="num text-right text-ink-300">{r.length.toFixed(1)}</td>
                    <td className="num text-right text-ink-400">{r.kg_per_m.toFixed(2)}</td><td className="num text-right text-ink-200">{(r.mass_total ?? 0).toFixed(0)}</td>
                    <td className="num text-right text-ink-200">{money(r.cost)}</td>
                  </tr>
                ))}
                <tr className="border-t border-ink-600 font-semibold">
                  <td className="text-ink-200" colSpan={3}>{tr("รวมเหล็ก", "Total steel")}</td><td className="num text-right">{res.totals.steel_length.toFixed(1)}</td><td />
                  <td className="num text-right">{res.totals.steel_mass_total.toFixed(0)}</td><td className="num text-right">{money(steel.every((r) => r.cost != null) ? steel.reduce((a, r) => a + (r.cost ?? 0), 0) : null)}</td>
                </tr>
              </tbody>
            </table>
          )}
          {res.families.length > 1 && (
            <div className="grid grid-cols-4 gap-1.5 mb-2">
              {res.families.map((f) => (
                <label key={f.family} className="text-ink-300">{f.family} ({kg(f.mass_total)}) / kg
                  <input className="input mt-0.5 !py-0" type="number" min={0} step={0.5} placeholder={o.prices.steel != null ? String(o.prices.steel) : tr("ยังไม่ใส่", "none")} value={o.prices[f.family] ?? ""} onChange={(e) => setPrice(f.family, e.target.value)} />
                </label>
              ))}
            </div>
          )}
          {conc.length > 0 && (
            <table className="w-full mb-2">
              <thead><tr className="text-ink-400 text-[11px]"><th className="text-left font-normal">{tr("คอนกรีต", "Concrete")}</th><th className="text-left font-normal">{tr("หน้าตัด", "Section")}</th><th className="text-right font-normal">{tr("จำนวน", "No.")}</th><th className="text-right font-normal">{tr("ความยาว ม.", "Length m")}</th><th className="text-right font-normal">{tr("ปริมาตร ลบ.ม.", "Volume m³")}</th><th className="text-right font-normal">{tr("ค่างาน", "Cost")} {cur}</th></tr></thead>
              <tbody>
                {conc.map((r) => (
                  <tr key={r.section} className="border-t border-ink-800">
                    <td className="font-mono text-ink-200">{r.section}</td><td className="text-ink-300">{r.description}</td><td className="num text-right text-ink-400">{r.n}</td>
                    <td className="num text-right text-ink-300">{r.length.toFixed(1)}</td><td className="num text-right text-ink-200">{(r.volume ?? 0).toFixed(2)}</td><td className="num text-right text-ink-200">{money(r.cost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {res.by_type.length > 0 && <div className="text-ink-400 mb-2">{tr("แยกตามชนิด", "By member type")}: {res.by_type.map((t) => `${t.role} ${kg(t.mass)}`).join(", ")}</div>}
          {rcOn && (
            <>
              {res.rc && <Notes items={res.notes} />}
              <Head tag="CALCULATED">{tr("งานโครงสร้าง คสล.", "Reinforced concrete work")}</Head>
              {res.rc ? <BoqRc r={res.rc} o={o.rc ?? {}} currency={cur} set={(p) => update({ rc: { ...o.rc, enabled: true, ...p } })} />
                : <div className="text-ink-400 mb-2">{waiting ? <span className="flex items-center gap-2"><Spinner />{tr("กำลังวิเคราะห์และออกแบบเหล็กทุกส่วน ครั้งแรกใช้ประมาณ 10 วินาที", "Analysing the model and designing the bars of every part. The first time takes about 10 seconds")}</span> : tr("ไม่มีส่วน คสล. ให้ถอดปริมาณ", "No reinforced concrete part could be measured.")}</div>}
            </>
          )}
          {res.totals.cost != null && (!rcOn || res.rc != null) && <div className="text-ink-200 mb-2">{tr("รวมค่างาน", "Total cost")}: <b className="text-[15px]">{money(res.totals.cost)} {cur}</b>{!res.totals.complete && <span className="text-amber-300"> {tr("(บางรายการยังไม่มีราคา)", "(some items have no price)")}</span>}</div>}
          {!rcOn && <Notes items={res.notes} />}
        </>
      )}
      <div className="flex gap-2 mt-3 py-2 sticky -bottom-4 z-10 bg-ink-900">
        <button className="btn flex-1" onClick={onDone}>{tr("ปิด", "Close")}</button>
        <button className="btn-primary flex-1" disabled={!res || busy || (rcOn && !res.rc && waiting)} onClick={excel}>{busy ? tr("กำลังทำไฟล์", "Preparing") : tr("ดาวน์โหลด Excel (.xlsx)", "Download Excel (.xlsx)")}</button>
      </div>
    </>
  );
}
