import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { download } from "../lib/download";
import { safeName } from "../lib/project";
import type { Model, TypicalPart, TypicalResult } from "../lib/types";
import { useStore } from "../store";
import { checkName, noteText } from "../lib/checks";
import { tr } from "../lib/lang";
import { barText } from "../lib/names";
import { Icon, type IconName } from "./icons";
import { Failed, NotCovered, ratio, tone } from "./rebarCommon";
import { Notes } from "./tools/kit";
import { Empty, Spinner } from "./ui";

const PART_ICON: Record<TypicalPart, IconName> = { footings: "footing", columns: "column", beams: "beam", slabs: "slab", stairs: "stair" };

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

  if (!model) return <div className="grid flex-1 place-items-center"><Empty icon="detail" title={tr("ยังไม่มีโมเดล", "No model yet")}>{tr("สร้างหรือเปิดโมเดลก่อน แล้วกลับมาดูแบบขยายได้ที่หน้านี้", "Make or open a model first, then come back for its details.")}</Empty></div>;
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
  const title = (c: { title: string; title_th: string }) => tr(c.title_th, c.title);
  return (
    <div className="flex-1 overflow-auto px-5 py-4 text-[12.5px]">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Icon name="detail" size={24} className="text-ink-200" />
        <h2 className="text-[17px] font-semibold text-ink-100">{tr("แบบขยายเหล็กเสริม", "Typical reinforcement details")}</h2>
        {res && <span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span>}
        {res && <span className="text-ink-300">{tr(`${res.summary.n} แบบ ผ่าน ${res.summary.ok}`, `${res.summary.n} types, ${res.summary.ok} OK`)}{res.summary.fail > 0 && <b className="ml-1.5 font-semibold text-red-300">{tr(`ไม่ผ่าน ${res.summary.fail}`, `${res.summary.fail} fail`)}</b>}</span>}
        <div className="flex-1" />
        <button className="btn flex items-center gap-1.5" onClick={() => set({ dialog: "rebar" })}><Icon name="rc" size={17} />{tr("ตัวเลือกเหล็กเสริม", "Reinforcement options")}</button>
        <button className="btn flex items-center gap-1.5" onClick={() => set({ dialog: "drawings" })}><Icon name="drawing" size={17} />{tr("แบบก่อสร้าง A3", "Drawings, A3")}</button>
        <button className="btn-primary flex items-center gap-1.5" disabled={!res || pdf || !res.categories.length} onClick={makePdf}>{pdf ? <Spinner /> : <Icon name="report" size={17} mono />}{pdf ? tr("กำลังเขียน PDF", "Writing the PDF") : tr("PDF ของหน้านี้", "PDF of this page")}</button>
      </div>
      <Failed err={err} />
      {busy && <div className="grid h-[60%] place-items-center"><Empty icon="detail" title={<span className="flex items-center gap-2"><Spinner size={15} />{tr("กำลังออกแบบส่วน คสล. ทั้งหมด", "Designing all RC parts")}</span>}>{tr("วิเคราะห์โมเดล แล้วออกแบบฐานราก เสา คาน พื้น และบันได เพื่อรวมไว้ในหน้าเดียว", "The model is analyzed, then footings, columns, beams, slabs and stairs are designed and put on one page.")}</Empty></div>}
      {res && !res.categories.length && !res.excluded.length && <Empty icon="rc" title={tr("โมเดลนี้ไม่มีส่วนที่เป็น คสล.", "This model has no reinforced concrete parts to detail")} />}
      {res && (res.categories.length > 0 || res.excluded.length > 0) && (
        <>
          <div className="mb-3 flex flex-wrap gap-1.5">
            {[{ key: "all" as const, title: "All", title_th: "ทั้งหมด", items: null }, ...res.categories].map((c) => (
              <button key={c.key} type="button" aria-pressed={part === c.key} onClick={() => setPart(c.key)}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] ${part === c.key ? "bg-accent font-semibold text-ink-950" : "bg-ink-800 text-ink-300 hover:text-ink-100"}`}>{c.key !== "all" && <Icon name={PART_ICON[c.key] ?? "rc"} size={18} mono={part === c.key} />}{title(c)}{c.items && <span className="num opacity-70">{c.items.length}</span>}</button>
            ))}
          </div>
          {res.errors.map((e) => <Failed key={e} err={e} />)}
          {res.excluded.length > 0 && (
            <div className="mb-3 flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 leading-snug text-amber-200">
              <Icon name="alert" size={17} className="mt-px" />
              <span className="flex-1"><b className="font-semibold">{tr(`คานหรือเสา ${res.excluded.length} ชิ้นยังไม่มีแบบขยาย ต้องเปลี่ยนหน้าตัดก่อน`, `${res.excluded.length} beams or columns have no type yet: change their section first`)}</b><br />
                {res.excluded.slice(0, 12).map((x) => `${x.id} (${x.section}: ${x.status === "fail" ? `${checkName(x.check)} ${ratio(x.util)}` : noteText(x.reason)})`).join(", ")}{res.excluded.length > 12 ? " …" : ""}</span>
              <button className="btn shrink-0" onClick={() => show(res.excluded.map((x) => x.id))}>{tr("ดูในภาพ 3 มิติ", "Show in 3D")}</button>
            </div>
          )}
          <NotCovered items={res.not_covered} />
          <table className="mb-5 w-full">
            <thead className="text-left text-ink-400"><tr>{[tr("ส่วน", "Part"), tr("แบบ", "Type"), tr("ขนาด", "Size"), tr("เหล็กหลัก (ม.)", "Main bars (m)"), tr("เหล็กปลอก / เหล็กอื่น (ม.)", "Stirrups / other bars (m)"), tr("จำนวน", "Number"), tr("อัตราส่วน", "Ratio")].map((h, k) => <th key={h} className={`py-1 pr-3 font-medium ${k === 6 ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
            <tbody>
              {cats.flatMap((c) => c.items.map((i, k) => (
                <tr key={`${c.key}-${i.name}`} className={`border-t align-top ${k === 0 ? "border-ink-600" : "border-ink-800"}`}>
                  <td className="py-1.5 pr-3 text-ink-300">{k === 0 ? title(c) : ""}</td>
                  <td className="py-1.5 pr-3 font-semibold text-ink-100">{i.name}</td>
                  <td className="whitespace-nowrap py-1.5 pr-3 text-ink-300">{barText(i.size)}</td>
                  <td className="py-1.5 pr-3 text-ink-200">{i.main.map((x) => <div key={x}>{barText(x)}</div>)}</td>
                  <td className="py-1.5 pr-3 text-ink-200">{i.secondary.map((x) => <div key={x}>{barText(x)}</div>)}</td>
                  <td className="py-1.5 pr-3 text-ink-300">{i.members.length ? <button className="text-accent underline-offset-2 hover:underline" title={tr("เลือกชิ้นเหล่านี้ในภาพ 3 มิติ", "Select these members in the 3D view")} onClick={() => show(i.members)}>{i.n}</button> : i.n}</td>
                  <td className={`num py-1.5 text-right font-semibold ${tone(i)}`}>{ratio(i.util)}</td>
                </tr>
              )))}
            </tbody>
          </table>
          {cats.map((c) => {
            const small = c.key === "beams" || c.key === "columns";
            return (
              <section key={c.key} className="mb-6">
                <h3 className="mb-2 flex items-center gap-2 text-[14px] font-semibold text-ink-100"><Icon name={PART_ICON[c.key] ?? "rc"} size={20} />{title(c)}</h3>
                <div className="grid gap-2.5" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${small ? 250 : 400}px), 1fr))` }}>
                  {c.items.flatMap((i) => Object.entries(i.figures).map(([k, svg]) => (
                    <div key={`${i.name}-${k}`} className={`grid place-items-center rounded-md bg-white p-1.5 ${i.status === "ok" ? "" : "ring-2 ring-red-500"}`} dangerouslySetInnerHTML={{ __html: svg }} />
                  )))}
                </div>
              </section>
            );
          })}
          <Notes items={res.notes} th={res.notes_th} />
        </>
      )}
    </div>
  );
}
