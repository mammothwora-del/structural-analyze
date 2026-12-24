import { useEffect, useState } from "react";
import { post, postBlob } from "../../lib/api";
import type { Model } from "../../lib/types";
import { useStore, useU } from "../../store";
import { ErrorBox, Field, Head, Notes, Num, Select, openSheet, sheetInfo } from "./kit";
import { tp, tr, type Pair } from "../../lib/lang";
import { checkName } from "../../lib/checks";

type Side = "x+" | "x-" | "y+" | "y-";
type Mode = "all" | "side" | "rect";
interface Area { mode: Mode; side?: Side; x0?: number | null; x1?: number | null; y0?: number | null; y1?: number | null }
interface Params { load: number; area: Area; exclude_live: boolean; roof_live: number | null; uplift: number; down: number }
interface Roof {
  area: number; plan_area: number; methods: string[]; sides: Side[]; live: number | null; has_wind: boolean; background: string;
  grid: { x: { name: string; pos: number }[]; y: { name: string; pos: number }[] };
}
type Status = "ok" | "fails_with_panels" | "over_before" | "not_checked";
interface State { id: string; util: number; check: string; combo: string; elements?: string[]; slabs?: string[] }
interface Row {
  kind: "steel" | "rc" | "slab" | "deflection"; group: string; name: string; n: number; not_checked: number; before: State | null; after: State | null;
  increase: number; increase_at: string | null; status: Status; reason: string;
}
interface Allow {
  value: number | null; governs: "strength" | "deflection" | null; strength: number | null; deflection: number | null;
  check?: { util: number; id: string; group: string; check: string; combo: string };
}
interface Result {
  model: Model & { solar?: unknown };
  info: { load: number; area: number; plan_area: number; roof_area: number; weight_kg: number; weight_kN: number; reaction_total: number; combos_without: string[] };
  code: { steel: string; rc: string };
  summary: { max_before: number | null; max_before_at: string | null; max_after: number | null; max_after_at: string | null; n_checked: number; n_fail: number;
    n_over_before: number; n_not_checked: number; deflection_fail: string[]; ok: boolean };
  groups: Row[]; deflection: Row[];
  allowable: Allow & { searched_to: number; n_already_over: number; wind: "fails" | "needs_weight" | null; others: Allow | null };
  reactions: { node: string; at: string; before: number; panels: number; live_removed: number; after: number; increase: number | null; wind_up?: number; wind_down?: number }[];
  warnings: string[]; notes: string[]; figure: string;
}

const KG = 9.80665e-3;
const SIDE: Record<Side, Pair> = { "x+": ["ด้านลาดไปทาง +X", "Slope facing +X"], "x-": ["ด้านลาดไปทาง −X", "Slope facing −X"], "y+": ["ด้านลาดไปทาง +Y", "Slope facing +Y"], "y-": ["ด้านลาดไปทาง −Y", "Slope facing −Y"] };
const HOW: Record<string, Pair> = {
  purlins: ["น้ำหนักแผ่ตามแนวแป ตามความกว้างรับแรงตามแนวเอียง (สมมติแผ่นหลังคารับแรงทางเดียว)", "line loads on the purlins, by tributary width along the slope (one-way sheeting, assumed)"], house: ["น้ำหนักแผ่ตามแนวแปของหลังคาบ้าน", "line loads on the purlins of the generated house roof"],
  "panel points": ["น้ำหนักที่จุดต่อคอร์ดบน", "loads at the top chord panel points"], slabs: ["น้ำหนักแผ่บนพื้นหลังคาคอนกรีต", "area load on the RC roof slabs"],
};
const STATUS: Record<Status, [Pair, string]> = {
  ok: [["ผ่าน → ผ่าน", "OK → OK"], "bg-emerald-500/15 text-emerald-300"], fails_with_panels: [["ผ่าน → เกิน", "OK → over"], "bg-red-500/15 text-red-300"],
  over_before: [["เกินอยู่ก่อนแล้ว", "Over before panels"], "bg-amber-500/15 text-amber-300"], not_checked: [["ไม่ได้ตรวจ", "Not checked"], "bg-ink-800 text-ink-400"],
};
const DEFAULTS: Params = { load: 15, area: { mode: "all" }, exclude_live: false, roof_live: null, uplift: 0, down: 0 };
const n0 = (v: number, d = 0) => v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const tone = (v: number | null | undefined) => (v == null ? "text-ink-400" : v > 1 ? "text-red-300" : "text-emerald-300");

/** Last run, kept while the page is open: a click on a member closes the dialog to show the 3D view, and reopening brings the result back. */
let last: { model: Model; p: Params; res: Result } | null = null;

/** Solar panels on an existing roof: the same model checked before and after (server: solar.py). */
export function SolarTool({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const u = useU();
  const model = s.model as Model & { solar?: { params?: Partial<Params> } };
  const kept = last && last.model === model ? last : null;
  const [p, setP] = useState<Params>(() => kept?.p ?? { ...DEFAULTS, ...(model.solar?.params ?? {}) });
  const [roof, setRoof] = useState<Roof | null>(null);
  const [res, setRes] = useState<Result | null>(kept?.res ?? null);
  const [busy, setBusy] = useState<"run" | "sheet" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [allReactions, setAllReactions] = useState(false);
  useEffect(() => { post<Roof>("/api/tools/solar/roof", { model }).then(setRoof).catch((e) => setErr((e as Error).message)); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const set = (d: Partial<Params>) => { setP({ ...p, ...d }); setRes(null); };
  const area = (d: Partial<Area>) => set({ area: { ...p.area, ...d } });
  const body = () => ({ model, params: { ...p, ...s.deflSettings }, steel_code: s.steelCode || null, rc_options: s.rcOptions });
  const run = async () => {
    setBusy("run"); setErr(null);
    try { const r = await post<Result>("/api/tools/solar", body()); setRes(r); last = { model, p, res: r }; } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(null); }
  };
  const sheet = async () => {
    setBusy("sheet"); setErr(null);
    try { await openSheet("solar-roof", () => postBlob("/api/tools/solar/sheet", { ...body(), info: sheetInfo() })); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  const apply = () => {
    if (!res) return;
    const r = res.model;
    s.editModel((m) => {
      m.load_cases = r.load_cases; m.loads = r.loads; m.combinations = r.combinations; m.notes = r.notes;
      (m as typeof model).solar = r.solar as typeof model.solar;
    });
    s.set({ log: [...useStore.getState().log, tr(`กรณีน้ำหนัก PV: ${res.info.load} กก./ม² บนผิวหลังคา ${n0(res.info.area, 1)} ม² = ${n0(res.info.weight_kg)} กก. คิดด้วยตัวคูณน้ำหนักคงที่ทุกชุดรวมแรง${res.info.combos_without.length ? " ชุดที่น้ำหนักคงที่ช่วยต้านแรงจะมีแบบไม่รวมแผงด้วย" : ""} ให้วิเคราะห์ใหม่`,
        `Load case PV: ${res.info.load} kg/m² on ${n0(res.info.area, 1)} m² of roof surface = ${n0(res.info.weight_kg)} kg. It takes the dead load factor in every combination${res.info.combos_without.length ? "; combinations where the dead load helps are kept without the panels too" : ""}. Run the analysis.`)] });
    onDone();
  };
  const show = (st: State | null) => {
    if (!st) return;
    const ids = st.elements ?? [st.id];
    if (!model.elements.some((e) => ids.includes(e.id))) return;
    s.selectMembers(ids);
    s.set({ view: "3d" });
    onDone();
  };
  const lim = (v: number | null) => (v == null ? `> ${n0(res?.allowable.searched_to ?? 200)}` : n0(v, 1));
  const edge = (k: "x0" | "x1" | "y0" | "y1", label: string) => {
    const g = roof?.grid[k[0] as "x" | "y"] ?? [];
    return (
      <Field key={k} label={label}>
        <div className="flex gap-1">
          <Num value={p.area[k] ?? null} onChange={(v) => area({ [k]: v })} step={0.5} allowNull placeholder={tr("ขอบหลังคา", "roof edge")} />
          {g.length > 0 && (
            <select className="input !w-20" aria-label={`${label}, ${tr("แนวกริด", "grid line")}`} value={g.find((a) => a.pos === p.area[k])?.name ?? ""} onChange={(e) => area({ [k]: g.find((a) => a.name === e.target.value)?.pos ?? null })}>
              <option value="">{tr("กริด", "grid")}</option>{g.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}
            </select>
          )}
        </div>
      </Field>
    );
  };
  const table = (rows: Row[], first: string) => (
    <table className="w-full mb-2">
      <thead><tr className="text-ink-400 text-[11px]">
        <th className="text-left font-normal">{first}</th><th className="text-right font-normal">{tr("จำนวน", "No.")}</th><th className="text-right font-normal">{tr("ก่อน", "Before")}</th><th className="text-right font-normal">{tr("หลัง", "After")}</th>
        <th className="text-right font-normal pr-2" title={tr("ค่าที่เพิ่มมากสุดของชิ้นส่วนหนึ่งในกลุ่ม", "Largest increase of any one member in the group")}>{tr("เพิ่มสุด", "Max +")}</th><th className="text-left font-normal">{tr("ตัววิกฤตเมื่อมีแผง", "Critical with panels")}</th><th className="text-right font-normal">{tr("สถานะ", "Status")}</th></tr></thead>
      <tbody>
        {rows.map((g) => (
          <tr key={g.kind + g.group} className="border-t border-ink-800 align-top">
            <td className="py-0.5 text-ink-200">{g.kind === "deflection" ? g.name : g.group}{g.kind !== "deflection" && g.name !== g.group && <span className="text-ink-400"> · {g.name}</span>}</td>
            <td className="num text-right text-ink-300">{g.n}</td>
            <td className={`num text-right ${tone(g.before?.util)}`}>{g.before ? g.before.util.toFixed(2) : "–"}</td>
            <td className={`num text-right ${tone(g.after?.util)}`}>{g.after ? g.after.util.toFixed(2) : "–"}</td>
            <td className="num text-right text-ink-300 pr-2">{g.after ? `+${g.increase.toFixed(2)}` : "–"}</td>
            <td className="text-ink-400">
              {!g.after ? g.reason : g.kind === "slab" ? <span className="text-ink-300">{g.after.slabs?.join(", ")}</span>
                : <button className="font-mono text-sky-300 hover:underline" title={tr("เลือกในภาพ 3 มิติ (ปิดหน้าต่างนี้ ผลยังอยู่)", "Select it in the 3D view (closes this window, the result is kept)")} onClick={() => show(g.after)}>{g.after.id}</button>}
              {g.after && <> · {checkName(g.after.check)} · {g.after.combo}</>}
              {g.after && g.not_checked > 0 && <span className="text-amber-300"> · {tr(`ไม่ได้ตรวจ ${g.not_checked}`, `${g.not_checked} not checked`)}: {g.reason}</span>}
            </td>
            <td className="text-right whitespace-nowrap pl-2"><span className={`tag ${STATUS[g.status][1]}`}>{tp(STATUS[g.status][0])}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  const a = res?.allowable, sm = res?.summary;
  const windCols = ([["wind_up", tr("ลมยกแผง", "Panel uplift")], ["wind_down", tr("ลมกดแผง", "Panel wind down")]] as ["wind_up" | "wind_down", string][]).filter(([k]) => res?.reactions.some((r) => r[k] != null));
  const cards: [string, string, string, string][] = res && a && sm ? [
    [tr("น้ำหนักที่เพิ่ม", "Added weight"), `${n0(res.info.weight_kg)} kg`, tr(`${res.info.load} กก./ม² × ผิวหลังคา ${n0(res.info.area, 1)} ม²`, `${res.info.load} kg/m² × ${n0(res.info.area, 1)} m² of roof surface`), "text-ink-100"],
    [tr("อัตราส่วนกำลัง ก่อน → หลัง", "Strength ratio, before → after"), `${sm.max_before?.toFixed(2) ?? "–"} → ${sm.max_after?.toFixed(2) ?? "–"}`, tr(`สูงสุดจาก ${sm.n_checked} ชิ้นที่ตรวจ เกณฑ์ 1.0`, `largest of ${sm.n_checked} checked members, limit 1.0`), tone(sm.max_after)],
    [tr("อัตราส่วนแอ่นตัว ก่อน → หลัง", "Deflection ratio, before → after"), res.deflection.length ? `${Math.max(...res.deflection.map((g) => g.before?.util ?? 0)).toFixed(2)} → ${Math.max(...res.deflection.map((g) => g.after?.util ?? 0)).toFixed(2)}` : "–",
      tr("น้ำหนักใช้งาน เกณฑ์ 1.0", "service loads, limit 1.0"), res.deflection.length ? tone(Math.max(...res.deflection.map((g) => g.after?.util ?? 0))) : "text-ink-400"],
    [tr("น้ำหนักแผงมากสุดบนพื้นที่นี้", "Largest panel load on this area"), `${lim(a.value)} kg/m²`,
      a.others ? tr(`${a.n_already_over} รายการเกิน 1.0 อยู่ก่อนติดแผง ส่วนที่เหลือรับได้ ${lim(a.others.value)}`, `${a.n_already_over} item(s) are over 1.0 before the panels; the others allow ${lim(a.others.value)}`) : a.wind === "fails" ? tr("แรงลมที่เพิ่มบนแผงเกินกำลัง ไม่ว่าแผงหนักเท่าใด", "the extra wind on the panels is too much at any weight") : a.value == null ? tr("ค้นหาแล้วยังไม่ถึงขีดจำกัด", "no limit reached in the search") : tr(`${a.governs === "strength" ? "กำลัง" : a.governs === "deflection" ? "การแอ่นตัว" : a.governs} เป็นตัวกำหนด (กำลัง ${lim(a.strength)}, แอ่นตัว ${lim(a.deflection)})`, `${a.governs} governs (strength ${lim(a.strength)}, deflection ${lim(a.deflection)})`),
      a.value != null && a.value < res.info.load ? "text-red-300" : "text-emerald-300"],
  ] : [];
  return (
    <>
      <div className="grid grid-cols-[320px_1fr] gap-6">
        <div>
          <Head tag="INPUT">{tr("แผงโซลาร์", "Panels")}</Head>
          <Field label={tr("น้ำหนักแผงรวมรางและตัวจับ (กก./ม² ของผิวหลังคา)", "Panel load with rails and clamps (kg/m² of roof surface)")} hint={tr("แผงกระจกมีกรอบรวมรางมักหนักราว 12 ถึง 18 กก./ม² เป็นค่าแนะเท่านั้น ให้ใช้ข้อมูลของผู้ขาย", "Framed glass panels with rails are often around 12 to 18 kg/m². This is only a hint: use the supplier's data sheet.")}>
            <Num value={p.load} onChange={(v) => set({ load: v ?? 0 })} step={1} min={0} /></Field>
          <div className="text-[11px] text-ink-400 mt-0.5">{tr("ค่าแนะ: แผงมีกรอบบนรางมักราว 12 ถึง 18 ให้ใช้ข้อมูลของผู้ขาย", "Hint only: often about 12 to 18 for framed panels on rails. Use the supplier's data sheet.")}</div>
          <div className="mt-2"><Field label={tr("วางตรงไหน", "Where")}><Select value={p.area.mode} onChange={(mode) => area({ mode, side: p.area.side ?? roof?.sides[0] })}
            options={[["all", tr("ทั้งหลังคา", "Whole roof")], ...(roof?.sides.length || p.area.mode === "side" ? [["side", tr("หลังคาด้านเดียว", "One side of the roof")] as [Mode, string]] : []), ["rect", tr("บางส่วนของแปลน ระหว่างแนว", "Part of the plan, between lines")]]} /></Field></div>
          {p.area.mode === "side" && <div className="mt-1"><Select value={p.area.side ?? "x+"} onChange={(side) => area({ side })} options={(roof?.sides ?? [p.area.side ?? "x+"]).map((k) => [k, tp(SIDE[k])])} /></div>}
          {p.area.mode === "rect" && <div className="grid grid-cols-2 items-end gap-2 mt-1">{edge("x0", tr("จาก X (ม.)", "From X (m)"))}{edge("x1", tr("ถึง X (ม.)", "To X (m)"))}{edge("y0", tr("จาก Y (ม.)", "From Y (m)"))}{edge("y1", tr("ถึง Y (ม.)", "To Y (m)"))}</div>}
          <Head tag="INPUT">{tr("น้ำหนักจรหลังคา", "Roof live load")}</Head>
          <label className="flex items-start gap-2 cursor-pointer"><input type="checkbox" className="mt-0.5" checked={p.exclude_live} onChange={(e) => set({ exclude_live: e.target.checked })} />
            <span>{tr("ตัดน้ำหนักจรใต้แผงออก ถ้าไม่เลือกจะคงไว้ทั้งหลังคา ซึ่งเผื่อทางปลอดภัยและรวมคนงานตอนติดตั้งและล้างแผง", "Leave out the roof live load under the panels. Off keeps it on the whole roof, which is conservative and covers crews during installation and cleaning.")}</span></label>
          {p.exclude_live && <div className="mt-1"><Field label={tr("น้ำหนักจรหลังคาในโมเดล (กก./ม² แนวราบ)", "Roof live load in the model (kg/m² of plan)")}><Num value={p.roof_live == null ? null : p.roof_live / KG} onChange={(v) => set({ roof_live: v == null ? null : v * KG })} step={5} min={0} allowNull
            placeholder={roof?.live ? tr(`${n0(roof.live, 1)} จากตัวสร้างโมเดล`, `${n0(roof.live, 1)} from the generator`) : tr("ต้องใส่", "required")} /></Field></div>}
          <Head tag={p.uplift || p.down ? "INPUT" : "ASSUMED"}>{tr("แรงลมที่เพิ่มบนแผง", "Extra wind on the panels")}</Head>
          <div className="grid grid-cols-2 items-end gap-2">
            <Field label={tr("ลมยก (กก./ม²)", "Uplift (kg/m²)")}><Num value={p.uplift} onChange={(v) => set({ uplift: v ?? 0 })} step={5} min={0} /></Field>
            <Field label={tr("ลมกด (กก./ม²)", "Pressure (kg/m²)")}><Num value={p.down} onChange={(v) => set({ down: v ?? 0 })} step={5} min={0} /></Field>
          </div>
          <div className="text-[11px] text-ink-400 mt-0.5">{tr("0 คือสมมติว่าแผงขนานและชิดหลังคา ไม่มีลมเฉพาะแผง ถ้าแผงยกเอียงให้ใส่ค่า", "0 assumes panels parallel and close to the roof, with no wind of their own. Enter values for tilted panels.")}{roof && !roof.has_wind ? ` ${tr("โมเดลนี้ยังไม่มีกรณีแรงลม ให้สร้างแรงลมก่อน", "The model has no wind case yet: generate the wind loads first.")}` : ""}</div>
          <button className="btn-primary w-full mt-3" disabled={!!busy || !roof} onClick={run}>{busy === "run" ? tr("กำลังตรวจหลังคา", "Checking the roof") : tr("ตรวจก่อนและหลังติดแผง", "Check before and after")}</button>
          {roof && <div className="text-[11px] text-ink-400 mt-2">{tr("พบหลังคา ผิวเอียง", "Roof found:")} {n0(roof.area, 1)} {tr("ม² แนวราบ", "m² of surface,")} {n0(roof.plan_area, 1)} {tr("ม² น้ำหนักแผงใส่เป็น", "m² in plan. Panels go in as")} {roof.methods.map((k) => (HOW[k] ? tp(HOW[k]) : k)).join(tr(" และ ", " and "))}</div>}
        </div>
        <div>
          {err && <ErrorBox>{err}</ErrorBox>}
          {!res && !err && (
            <div className="text-ink-400 space-y-2 mt-3">
              <p>{tr("โมเดลต้องเป็นอาคารตามสภาพปัจจุบัน เครื่องมือจะเพิ่มแผงเป็นกรณีน้ำหนักคงที่ ตรวจทุกชิ้นส่วนสองรอบ คือไม่มีแผงและมีแผง แล้วหาน้ำหนักแผงแผ่สม่ำเสมอมากสุดที่ทุกข้อยังไม่เกิน 1.0", "The model must be the building as it stands today. The tool adds the panels as a dead load case and checks every member twice, without and with the panels, then finds the largest uniform panel load that keeps every checked item at or below 1.0.")}</p>
              <p>{tr("บ้านหรืออาคารที่มีชิ้นส่วนคอนกรีตมากใช้เวลาราวสิบวินาที", "A house or a building with many RC members takes about ten seconds.")}</p>
              {roof && <p>{roof.background}</p>}
            </div>
          )}
          {res && sm && a && (
            <>
              <Head tag="CALCULATED">{tr("ผลตรวจ", "Result")}</Head>
              <div className="grid grid-cols-2 gap-1.5 mb-2">
                {cards.map(([k, v, d, c]) => (
                  <div key={k} className="rounded bg-ink-800/80 px-2 py-1.5">
                    <div className="text-[11px] text-ink-400">{k}</div><div className={`num text-sm ${c}`}>{v}</div><div className="text-[11px] text-ink-400">{d}</div>
                  </div>
                ))}
              </div>
              <div className={`mb-2 rounded border p-1.5 ${sm.ok ? "border-ink-700 bg-emerald-500/15 text-emerald-300" : "border-amber-500/40 bg-amber-500/10 text-amber-200"}`}>
                {sm.ok ? tr("ทุกข้อที่ตรวจยังไม่เกิน 1.0 เมื่อมีแผง ดูหมายเหตุว่าข้อใดไม่ได้ตรวจ", "Every checked item stays at or below 1.0 with the panels. See the notes for what is not checked.")
                  : [sm.n_fail ? tr(`${sm.n_fail} ชิ้นเกิน 1.0 เพราะแผง`, `${sm.n_fail} member(s) go over 1.0 because of the panels.`) : "", sm.deflection_fail.length ? `${tr("แอ่นตัวเกินเกณฑ์เมื่อมีแผง", "Over the deflection limit with the panels")}: ${sm.deflection_fail.join(", ")}` : "", ...res.warnings].filter(Boolean).join(" ")}
              </div>
              {sm.ok && res.warnings.map((w) => <div key={w} className="mb-2 rounded border border-amber-500/40 bg-amber-500/10 p-1.5 text-amber-200">{w}</div>)}
              <div className="rounded bg-white p-1 flex justify-center" dangerouslySetInnerHTML={{ __html: res.figure }} />
              {a.check && <div className="text-ink-400 mt-1">{tr("ตรวจซ้ำที่", "Checked again at")} {lim(a.strength)} kg/m²: {tr("อัตราส่วนกำลังสูงสุด", "highest strength ratio")} {a.check.util.toFixed(3)}, {a.check.id} ({a.check.group}, {a.check.combo})</div>}
              {a.others?.check && <div className="text-ink-400 mt-1">{tr("ชิ้นส่วนที่ผ่านอยู่วันนี้ ตรวจซ้ำที่", "Members that are fine today, checked again at")} {lim(a.others.strength)} kg/m²: {tr("อัตราส่วนกำลังสูงสุด", "highest strength ratio")} {a.others.check.util.toFixed(3)}, {a.others.check.id} ({a.others.check.group}, {a.others.check.combo})</div>}
            </>
          )}
        </div>
      </div>
      {res && (
        <>
          <Head tag="CALCULATED">{tr("กำลังแยกตามหน้าตัด (แรง / กำลัง)", "Strength by section (demand / capacity)")}, {[res.code.steel, res.code.rc].filter(Boolean).join(tr(" และ ", " and "))}</Head>
          {table(res.groups, tr("หน้าตัด", "Section"))}
          {res.deflection.length > 0 && <><Head tag="CALCULATED">{tr("การแอ่นตัวและการโยกตัว (น้ำหนักใช้งาน เทียบกับเกณฑ์)", "Deflection and drift (service loads, ratio to the limit)")}</Head>{table(res.deflection, tr("ข้อที่ตรวจ", "Check"))}</>}
          <Head tag="CALCULATED">{tr("น้ำหนักเพิ่มลงจุดรองรับ D + L ไม่คูณตัวคูณ", "Added load on the supports, D + L without factors")} ({u.u("force")})</Head>
          <table className="w-full mb-1">
            <thead><tr className="text-ink-400 text-[11px]"><th className="text-left font-normal">{tr("จุดรองรับ", "Support")}</th><th className="text-right font-normal">{tr("ก่อน", "Before")}</th><th className="text-right font-normal">{tr("แผง", "Panels")}</th>
              {res.reactions.some((r) => r.live_removed) && <th className="text-right font-normal">{tr("น้ำหนักจรที่ตัดออก", "Live load left out")}</th>}<th className="text-right font-normal">{tr("หลัง", "After")}</th><th className="text-right font-normal">{tr("แผง / ก่อน", "Panels / before")}</th>
              {windCols.map(([k, t]) => <th key={k} className="text-right font-normal" title={tr("แรงลมที่ใส่เพิ่มสำหรับแผง ไม่รวมในช่อง หลัง", "The extra wind entered for the panels, not in the column After")}>{t}</th>)}</tr></thead>
            <tbody>
              {(allReactions ? res.reactions : res.reactions.slice(0, 8)).map((r) => (
                <tr key={r.node} className="border-t border-ink-800">
                  <td className="py-0.5 text-ink-200">{r.at} <span className="text-ink-400 font-mono">{r.node}</span></td><td className="num text-right text-ink-300">{u.f("force", r.before)}</td>
                  <td className="num text-right text-ink-100">+{u.f("force", r.panels)}</td>{res.reactions.some((x) => x.live_removed) && <td className="num text-right text-ink-300">{u.f("force", r.live_removed)}</td>}
                  <td className="num text-right text-ink-300">{u.f("force", r.after)}</td><td className="num text-right text-ink-300">{r.increase == null ? "–" : `+${(r.increase * 100).toFixed(1)}%`}</td>
                  {windCols.map(([k]) => <td key={k} className="num text-right text-ink-100">{u.f("force", r[k] ?? 0)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-ink-400 mb-1">{tr("ผลรวมแรงปฏิกิริยาจากแผง", "Sum of the panel reactions")} {u.f("force", res.info.reaction_total)}, {tr("น้ำหนักแผง", "panel weight")} {u.f("force", res.info.weight_kN)} {u.u("force")}
            {res.reactions.length > 8 && <button className="ml-2 text-sky-300 hover:underline" onClick={() => setAllReactions(!allReactions)}>{allReactions ? tr("แสดง 8 จุด", "Show 8") : tr(`แสดงทั้งหมด ${res.reactions.length} จุด`, `Show all ${res.reactions.length}`)}</button>}</div>
          <Head>{tr("หมายเหตุและขอบเขต", "Notes and limits")}</Head>
          <Notes items={res.notes} />
        </>
      )}
      <div className="sticky -bottom-4 z-10 mt-3 flex gap-2 border-t border-ink-800 bg-ink-900 py-3">
        <button className="btn flex-1" onClick={onDone}>{tr("ปิด", "Close")}</button>
        <button className="btn flex-1" disabled={!res || !!busy} onClick={sheet}>{busy === "sheet" ? tr("กำลังเตรียม", "Preparing") : tr("เปิดรายการคำนวณ", "Open the calculation sheet")}</button>
        <button className="btn-primary flex-1" disabled={!res || !!busy} onClick={apply}>{tr("เพิ่มกรณีน้ำหนัก PV ในโมเดล", "Add the PV load case to the model")}</button>
      </div>
    </>
  );
}
