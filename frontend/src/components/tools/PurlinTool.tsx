import { useEffect, useMemo, useRef, useState } from "react";
import { post, postBlob } from "../../lib/api";
import { freeSectionId } from "../../lib/select";
import type { Model, Section } from "../../lib/types";
import type { UnitsApi } from "../../lib/units";
import { useStore, useU } from "../../store";
import { CheckTable, ErrorBox, Field, Head, Notes, Num, openSheet, Select, sheetInfo, type ToolCheck } from "./kit";
import { tr } from "../../lib/lang";
import { Spinner } from "../ui";
import { checkName } from "../../lib/checks";

type Grade = "SSCS330" | "SSCS400" | "SSCS490" | "SSCS540";
/** Request of POST /api/tools/purlin (SI: m, kN/m², MPa). */
interface Inputs {
  span: number; spacing: number; slope: number; spans: number; sag_rods: number; dead: number; live: number; wind_up: number; wind_down: number;
  grade: Grade; fy: number | null; sheeting: boolean; R: number | null; defl_live: number; defl_total: number; defl_wind: number; t_min: number | null; section: string;
}
interface Result {
  inputs: Inputs & { fy: number }; auto: string | null; figure: string; notes: string[];
  selected: { name: string; section: Section; mass: number; util: number; ok: boolean; governing: string; checks: ToolCheck[];
    reactions: { down: number; up: number; parallel: number }; strength: { phiMnx: number; phiMny: number; phiVn: number; Lb: number } };
  candidates: { name: string; mass: number; util: number | null; ok: boolean; governing: string }[];
}

const grades = (): [Grade | "own", string][] => [["SSCS400", "SSCS400, Fy 245 MPa (2500 ksc)"], ["SSCS330", "SSCS330, Fy 205 MPa (2090 ksc)"],
  ["SSCS490", "SSCS490, Fy 285 MPa (2905 ksc)"], ["SSCS540", "SSCS540, Fy 400 MPa (4080 ksc)"], ["own", tr("อื่น ๆ: ใส่ Fy เอง", "Other: type Fy")]];
const KG = 1000 / 9.80665;

const isPurlin = (e: { role?: string }) => e.role === "purlin";

/** Span, spacing and slope of the purlins of the open model, and its roof loads: the starting values of the dialog. */
function fromModel(model: Model | null): Partial<Inputs> | null {
  const pur = model?.elements.filter(isPurlin) ?? [];
  if (!model || !pur.length) return null;
  const xyz = new Map(model.nodes.map((n) => [n.id, [n.x, n.y, n.z]]));
  const line = pur.map((e) => {
    const [a, b] = [xyz.get(e.i)!, xyz.get(e.j)!];
    const d = b.map((v, k) => v - a[k]);
    const L = Math.hypot(...d);
    return { L, u: d.map((v) => v / L), m: a.map((v, k) => (v + b[k]) / 2) };
  });
  const out: Partial<Inputs> = { span: +Math.max(...line.map((q) => q.L)).toFixed(3) };
  // distance and slope to the nearest parallel neighbour; the widest one counts
  let best = 0;
  for (const p of line) {
    let near = Infinity, rise = 0;
    for (const q of line) {
      const d = q.m.map((v, k) => v - p.m[k]), D = Math.hypot(...d);
      if (D < 1e-6 || D >= near || Math.abs(d.reduce((s, v, k) => s + v * p.u[k], 0)) > 0.05) continue;
      near = D; rise = Math.abs(d[2]);
    }
    if (near < Infinity && near > best) { best = near; out.spacing = +near.toFixed(3); out.slope = +(Math.asin(Math.min(1, rise / near)) * 180 / Math.PI).toFixed(2); }
  }
  const g = model.generator as { sdl?: number; live_load?: number } | undefined;
  if (typeof g?.sdl === "number") out.dead = g.sdl;
  if (typeof g?.live_load === "number") out.live = g.live_load;
  return out;
}

/** Checks in the units of the app; kg and kg·m (not tonnes) in the metric system, as purlins are designed in Thailand. */
function shown(c: ToolCheck, u: UnitsApi): ToolCheck {
  if (c.unit !== "kN" && c.unit !== "kN·m") return c;
  if (u.sys === "MKS") return { ...c, demand: c.demand * KG, capacity: c.capacity * KG, unit: c.unit === "kN" ? "kg" : "kg·m" };
  const k = c.unit === "kN" ? "force" : "moment";
  return { ...c, demand: u.c(k, c.demand), capacity: u.c(k, c.capacity), unit: u.u(k) };
}

/** Lip channel purlins (แปเหล็กตัวซี): the lightest size that passes, its checks, and every other size for comparison. */
export function PurlinTool({ onDone }: { onDone: () => void }) {
  const u = useU();
  const { model, editModel, set } = useStore();
  const start = useMemo(() => fromModel(model), []);  // eslint-disable-line react-hooks/exhaustive-deps
  const [p, setP] = useState<Inputs>({ span: 6, spacing: 1, slope: 10, spans: 1, sag_rods: 1, dead: 0.05, live: 0.3, wind_up: 0, wind_down: 0,
    grade: "SSCS400", fy: null, sheeting: true, R: null, defl_live: 240, defl_total: 180, defl_wind: 240, t_min: null, section: "auto", ...start });
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const put = <K extends keyof Inputs>(k: K) => (v: Inputs[K] | null) => setP((q) => ({ ...q, [k]: v }));
  const load = (k: "dead" | "live" | "wind_up" | "wind_down") => (
    <Num value={+u.c("areaLoad", p[k]).toFixed(2)} min={0} step={u.sys === "SI" ? 0.05 : 5} onChange={(v) => put(k)(u.si("areaLoad", v ?? 0))} />
  );
  const len = (k: "span" | "spacing") => <Num value={+u.c("length", p[k]).toFixed(3)} min={0} step={k === "span" ? 0.5 : 0.05} onChange={(v) => put(k)(u.si("length", v ?? 0))} />;

  const turn = useRef(0);
  useEffect(() => {
    const id = ++turn.current;
    setBusy(true);
    const h = setTimeout(async () => {
      try {
        const r = await post<Result>("/api/tools/purlin", { inputs: p });
        if (id === turn.current) { setRes(r); setErr(null); }
      } catch (e) {
        if (id === turn.current) { setErr((e as Error).message); setRes(null); }
      } finally { if (id === turn.current) setBusy(false); }
    }, 300);
    return () => clearTimeout(h);
  }, [p]);

  // keep the chosen size in view in the list of sizes
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = list.current, row = box?.querySelector<HTMLElement>("[data-sel]");
    if (box && row) box.scrollTop = row.offsetTop - box.clientHeight / 2;
  }, [res?.selected.name, res?.candidates.length]);

  const pur = model?.elements.filter(isPurlin) ?? [];
  const ids = [...new Set(pur.map((e) => e.section))];
  const sheet = async () => {
    try { await openSheet("purlin", () => postBlob("/api/tools/purlin/sheet", { inputs: { ...p, section: res?.selected.name ?? p.section }, info: sheetInfo() })); }
    catch (e) { setErr((e as Error).message); }
  };
  const apply = () => {
    if (!res) return;
    const { section, name, strength } = res.selected;
    const fy = res.inputs.fy;
    let target = ids[0], mat = "";
    editModel((m) => {
      // the model's own steel with this Fy, or a new material for the cold-formed grade
      const [id0] = Object.entries(m.materials).find(([, q]) => q.kind === "steel" && Math.abs((q.fy ?? 0) - fy) < 0.5) ?? [];
      mat = id0 ?? (p.fy ? `CF-Fy${Math.round(fy)}` : p.grade);
      if (!id0) m.materials[mat] = { name: p.fy ? `Cold-formed steel, Fy ${fy} MPa` : `Steel ${p.grade} (TIS 1228)`, kind: "steel", E: 200000, nu: 0.3, density: 77, fy };
      // purlins may share the section with other members: those keep it
      if (m.elements.some((e) => !isPurlin(e) && e.section === target)) target = freeSectionId(m, target);
      m.sections[target] = { ...section, material: mat, name: `${name} ${mat}` };
      for (const e of m.elements) if (isPurlin(e)) { e.section = target; e.design = { ...e.design, Lb: +strength.Lb.toFixed(4) }; }
    });
    set({ log: [...useStore.getState().log, tr(`แป: หน้าตัด ${target} เปลี่ยนเป็น ${name} ${mat} รวม ${pur.length} ตัว ระยะค้ำยัน Lb = ${strength.Lb.toFixed(2)} ม. ให้วิเคราะห์และออกแบบเหล็กใหม่`, `Purlins: section ${target} is now ${name} ${mat} on ${pur.length} members, unbraced length Lb = ${strength.Lb.toFixed(2)} m. Run the analysis and the steel design again.`)] });
    onDone();
  };

  const sel = res?.selected;
  const force = (v: number) => (u.sys === "MKS" ? `${(v * KG).toFixed(0)} kg` : u.w("force", v));
  const moment = (v: number) => (u.sys === "MKS" ? `${(v * KG).toFixed(0)} kg·m` : u.w("moment", v));
  return (
    <div className="grid grid-cols-[300px_1fr] gap-6">
      <div>
        {start && <div className="mb-2 text-ink-400">{start.dead != null ? tr("ช่วง ระยะห่าง ความชัน และน้ำหนักหลังคา อ่านจากแปในโมเดลที่เปิดอยู่", "Span, spacing, slope and roof loads are read from the purlins of the open model.") : tr("ช่วง ระยะห่าง และความชัน อ่านจากแปในโมเดลที่เปิดอยู่", "Span, spacing and slope are read from the purlins of the open model.")}</div>}
        <Head tag="INPUT">{tr("รูปแบบแป", "Layout")}</Head>
        <div className="grid grid-cols-2 items-end gap-2">
          <Field label={`${tr("ช่วงแป จันทันถึงจันทัน", "Span, rafter to rafter")} (${u.u("length")})`}>{len("span")}</Field>
          <Field label={`${tr("ระยะห่างตามแนวเอียง", "Spacing on the slope")} (${u.u("length")})`}>{len("spacing")}</Field>
          <Field label={tr("ความชันหลังคา (องศา)", "Roof slope (degrees)")}><Num value={p.slope} min={0} max={60} step={1} onChange={put("slope")} /></Field>
          <Field label={tr("ความต่อเนื่อง", "Continuity")} hint={tr("แปต่อเนื่อง 4 ช่วงขึ้นไป โมเมนต์เหนือจันทันตัวในมากกว่ากรณี 3 ช่วงได้ถึง 7 %", "With 4 or more spans the moment over the inner rafters is up to 7 % larger than with 3")}><Select value={String(p.spans)} onChange={(v) => put("spans")(+v)} options={[["1", tr("ช่วงเดี่ยว", "Simple span")], ["2", tr("ต่อเนื่อง 2 ช่วง", "2 spans")], ["3", tr("ต่อเนื่อง 3 ช่วง", "3 spans")]]} /></Field>
          <Field label={tr("เหล็กยึดแป (sag rod) ต่อช่วง", "Sag rods per span")} hint={tr("เหล็กเส้นที่ยึดแปทางข้างและกันแปบิด", "Rods that hold the purlin sideways and stop it twisting")}><Select value={String(p.sag_rods)} onChange={(v) => put("sag_rods")(+v)} options={[["0", "None"], ["1", "1"], ["2", "2"], ["3", "3"]]} /></Field>
          <Field label={tr("ความหนาน้อยสุด (มม.)", "Least thickness (mm)")}><Num value={p.t_min} allowNull min={0} step={0.1} placeholder={tr("ไม่กำหนด", "any")} onChange={put("t_min")} /></Field>
        </div>
        <Head tag="INPUT">{tr("น้ำหนักบรรทุก", "Loads")} ({u.u("areaLoad")})</Head>
        <div className="grid grid-cols-2 items-end gap-2">
          <Field label={tr("น้ำหนักคงที่ ไม่รวมแป", "Dead, without the purlin")} hint={tr("แผ่นหลังคา ฉนวน ฝ้า งานระบบ ต่อ ม² ตามแนวเอียง", "Roofing, insulation, ceiling, services, per m² of roof slope")}>{load("dead")}</Field>
          <Field label={tr("น้ำหนักจรหลังคา (ตามแนวราบ)", "Roof live load (plan)")} hint={tr("ต่อ ม² ของพื้นที่ราบ", "Per m² of horizontal area")}>{load("live")}</Field>
          <Field label={tr("ลมยก", "Wind uplift")} hint={tr("แรงดันสุทธิระดับกำลังจากหน้าต่างแรงลม (ภายนอกและภายใน) ค่าบวกคือยกขึ้น", "Net strength-level pressure of the wind dialog (external and internal), positive upwards")}>{load("wind_up")}</Field>
          <Field label={tr("ลมกด", "Wind down")} hint={tr("แรงดันสุทธิระดับกำลังจากหน้าต่างแรงลม ค่าบวกคือกดลง", "Net strength-level pressure of the wind dialog, positive downwards")}>{load("wind_down")}</Field>
        </div>
        <div className="text-[11px] text-ink-400 mt-1">{tr("แรงลม: ใช้แรงดันสุทธิระดับกำลังจากขั้นน้ำหนัก > แรงลม (มยผ. 1311-50) การแอ่นตัวใช้ 0.75 เท่า", "Wind: the strength-level net pressure of the Loads step > Wind (DPT 1311-50). Deflection uses 0.75 of it.")}</div>
        <Head tag="INPUT">{tr("เหล็กและขนาด", "Steel and size")}</Head>
        <Field label={tr("ชั้นคุณภาพเหล็ก (มอก. 1228)", "Steel grade (TIS 1228)")}>
          <Select value={p.fy != null ? "own" : p.grade} options={grades()}
            onChange={(v) => setP((q) => (v === "own" ? { ...q, fy: res?.inputs.fy ?? 245 } : { ...q, grade: v, fy: null }))} />
        </Field>
        {p.fy != null && <div className="mt-2"><Field label={`Fy (${u.u("stress")})`}><Num value={+u.c("stress", p.fy).toFixed(1)} min={0} step={5} onChange={(v) => put("fy")(u.si("stress", v ?? 0))} /></Field></div>}
        <div className="mt-2">
          <Field label={tr("ขนาด", "Size")}>
            <Select value={p.section} onChange={put("section")} options={[["auto", tr("อัตโนมัติ: ขนาดเบาสุดที่ผ่าน", "Auto: lightest size that passes")], ...(res?.candidates ?? []).map((c): [string, string] => [c.name, `${c.name}, ${c.mass.toFixed(2)} kg/m`]),
              ...(p.section !== "auto" && !res?.candidates.some((c) => c.name === p.section) ? [[p.section, p.section] as [string, string]] : [])]} />
          </Field>
        </div>
        <Head tag="ASSUMED">{tr("การค้ำยันและเกณฑ์แอ่นตัว", "Bracing and limits")}</Head>
        <label className="flex items-start gap-1.5 text-ink-300 cursor-pointer">
          <input type="checkbox" className="accent-sky-400 mt-0.5" checked={p.sheeting} onChange={(e) => put("sheeting")(e.target.checked)} /> {tr("แผ่นหลังคายึดสกรูกับปีกบน (ช่วยค้ำปีกบน)", "Roof sheet screwed to the top flange (braces it)")}
        </label>
        <div className="grid grid-cols-3 items-end gap-2 mt-2">
          <Field label={tr("จร L /", "Live, L /")}><Num value={p.defl_live} min={1} step={10} onChange={(v) => put("defl_live")(v ?? 240)} /></Field>
          <Field label={tr(tr("D + L, L /", "D + L, L /"), "D + L, L /")}><Num value={p.defl_total} min={1} step={10} onChange={(v) => put("defl_total")(v ?? 180)} /></Field>
          <Field label={tr("ลม L /", "Wind, L /")}><Num value={p.defl_wind} min={1} step={10} onChange={(v) => put("defl_wind")(v ?? 240)} /></Field>
        </div>
        {p.sheeting && (
          <div className="mt-2">
            <Field label={tr("ค่า R กรณีลมยก, S100 I6.2.1 (ไม่บังคับ)", "Uplift factor R, S100 I6.2.1 (optional)")} hint={tr("ใช้ได้เฉพาะแผ่นหลังคาแบบยึดสกรูทะลุที่เข้าเงื่อนไข I6.2.1 ถ้าเว้นว่างจะตรวจการโก่งด้านข้างระหว่าง sag rod แทน", "Only for through-fastened sheeting that meets the conditions of I6.2.1. Empty: lateral-torsional buckling between sag rods is checked instead.")}>
              <Num value={p.R} allowNull min={0} max={1} step={0.05} placeholder={tr("ไม่ใช้", "not used")} onChange={put("R")} />
            </Field>
          </div>
        )}
      </div>

      <div className={`min-w-0 ${busy && res ? "opacity-60" : ""}`}>
        {err && <ErrorBox>{err}</ErrorBox>}
        {!res && !err && <div className="text-ink-400"><span className="flex items-center gap-2"><Spinner />{tr("กำลังคำนวณ", "Calculating")}</span></div>}
        {res && sel && (
          <>
            {!res.auto && <ErrorBox>{tr("ไม่มีขนาดใดในตารางที่ผ่าน ลองเพิ่ม sag rod ลดระยะห่างหรือช่วง หรือใช้แปต่อเนื่อง ด้านล่างคือขนาดที่ใกล้ผ่านที่สุด", "No size in the table passes. Add sag rods, reduce the spacing or the span, or use continuous purlins. The size closest to passing is shown.")}</ErrorBox>}
            <div className="flex items-baseline justify-between gap-2">
              <div>
                <span className="text-base font-semibold text-ink-100">{sel.name}</span>
                <span className="text-ink-400"> · {sel.mass.toFixed(2)} kg/m · {(sel.mass / res.inputs.spacing).toFixed(2)} {tr("กก./ม² ของหลังคา", "kg/m² of roof")}</span>
              </div>
              <span className={`tag ${sel.ok ? "bg-emerald-500/15 text-emerald-300" : "bg-red-500/15 text-red-300"}`}>{sel.ok ? tr("ผ่าน", "PASS") : tr("ไม่ผ่าน", "FAIL")} {sel.util.toFixed(2)}</span>
            </div>
            <div className="text-ink-400 mb-1.5">
              {sel.name === res.auto ? tr("ขนาดเบาสุดที่ผ่าน", "Lightest size that passes.") : res.auto ? tr(`ขนาดที่คุณเลือก (ขนาดเบาสุดที่ผ่านคือ ${res.auto})`, `Your choice. The lightest size that passes is ${res.auto}.`) : tr("ใกล้ผ่านที่สุด", "Closest to passing.")} {tr("ตัวกำหนด", "Governed by")}: {checkName(sel.governing)}
            </div>
            <div className="rounded bg-white p-1 grid place-items-center" dangerouslySetInnerHTML={{ __html: res.figure }} />
            <Head tag="CALCULATED">{tr("ผลตรวจ แรง / กำลัง", "Checks, demand / capacity")}</Head>
            <div className="[&_.num]:whitespace-nowrap [&_.num]:pl-2"><CheckTable checks={sel.checks.map((c) => shown(c, u))} /></div>
            <div className="text-ink-400">
              <div>{tr("กำลังหน้าตัด", "Section strength")}: φMnx {moment(sel.strength.phiMnx)}, φMny {moment(sel.strength.phiMny)}, φVn {force(sel.strength.phiVn)}. {tr("ปีกล่างไม่มีค้ำยันยาว", "Bottom flange unbraced over")} {u.w("length", sel.strength.Lb)}</div>
              <div>{tr("แรงลงจันทัน (คูณตัวคูณแล้ว)", "Force on a rafter (factored)")}: {tr("กดลง", "down")} {force(sel.reactions.down)}{sel.reactions.up > 0 ? `, ${tr("ยกขึ้นที่แผ่นรองแปและสลัก", "uplift on the cleat and its bolts")} ${force(sel.reactions.up)}` : ""}
              {sel.reactions.parallel > 0 ? `, ${tr("ตามแนวเอียง", "down the slope")} ${force(sel.reactions.parallel)}${res?.inputs.sag_rods ? ` (${tr("ที่เหลือ sag rod รับ", "the sag rods carry the rest")})` : ""}` : ""}</div>
            </div>
            <Head tag="CALCULATED">{tr("ทุกขนาด เรียงจากเบาสุด (คลิกเพื่อเลือก)", "All sizes, lightest first (click to select)")}</Head>
            <div ref={list} className="relative max-h-52 overflow-y-auto rounded border border-ink-700">
              <table className="w-full">
                <tbody>
                  {res.candidates.map((c) => (
                    <tr key={c.name} data-sel={c.name === sel.name || undefined} onClick={() => c.util != null && put("section")(c.name)}
                      className={`border-t border-ink-800 cursor-pointer hover:bg-ink-800 ${c.name === sel.name ? "bg-accent/20" : ""}`}>
                      <td className="px-1.5 py-0.5 text-ink-200 whitespace-nowrap">{c.name}{c.name === res.auto && <span className="tag bg-sky-500/15 text-sky-300 ml-1.5">{tr("เบาสุด", "lightest")}</span>}</td>
                      <td className="num text-right text-ink-300 whitespace-nowrap">{c.mass.toFixed(2)} kg/m</td>
                      <td className="px-2 text-ink-400 truncate max-w-0 w-full">{checkName(c.governing)}</td>
                      <td className={`num text-right px-1.5 ${c.ok ? "text-emerald-300" : "text-red-300"}`}>{c.util == null ? "–" : c.util.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Notes items={res.notes} />
            {pur.length > 0 && (
              <div className="text-[11px] text-ink-400 mt-1">
                {tr(`เปลี่ยนแป ${pur.length} ตัว (หน้าตัด ${ids.join(", ")}) และตั้งระยะค้ำยันเป็น ${u.w("length", sel.strength.Lb)} กดเลิกทำเพื่อย้อนกลับได้ โมเดล 3 มิติวางแปตั้งตรง การตรวจในโมเดลจึงไม่มีโมเมนต์ขนานหลังคา ส่วนนั้นตรวจที่นี่`,
                  `Changes ${pur.length} purlins (section ${ids.join(", ")}) and sets their unbraced length to ${u.w("length", sel.strength.Lb)}. Undo takes it back. The 3D model keeps purlins upright, so its own check has no bending parallel to the roof: that part is checked here.`)}
              </div>
            )}
            <div className="sticky -bottom-4 z-10 mt-3 flex flex-wrap gap-2 border-t border-ink-800 bg-ink-900 py-3">
              <button className="btn-primary" onClick={sheet}>{tr("เปิดรายการคำนวณ", "Open the calculation sheet")}</button>
              {pur.length > 0 && <button className="btn" onClick={apply}>{tr("ใช้ขนาดนี้กับแปในโมเดล", "Use this size for the model's purlins")}</button>}
              <button className="btn" onClick={onDone}>{tr("ปิด", "Close")}</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
