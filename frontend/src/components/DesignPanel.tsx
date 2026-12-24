import { cssColorAt } from "../lib/colormap";
import type { Display } from "../lib/display";
import { useState } from "react";
import { api } from "../lib/api";
import type { DeflectionLimits, DeflectionResult, Model, RcDesignResult, SteelCheck, SteelDesignResult, SteelMember, SuggestResult } from "../lib/types";
import type { UnitsApi } from "../lib/units";
import { tp, tr, type Pair } from "../lib/lang";
import { useStore, useU } from "../store";
import { Icon } from "./icons";
import { Group, Segments, Spinner } from "./ui";
import { checkName } from "../lib/checks";

export const CODE_OPTIONS: [string, Pair][] = [
  ["", ["ตามมาตรฐานของโมเดล", "From the model's standard"]],
  ["AISC360", ["AISC 360-16 (LRFD)", "AISC 360-16 (LRFD)"]],
  ["EC3", ["EN 1993-1-1 (Eurocode 3)", "EN 1993-1-1 (Eurocode 3)"]],
  ["EIT", ["วสท. (LRFD แนว AISC)", "Thai EIT (AISC-based LRFD)"]],
];

const UTIL_STOPS = [0, 0.5, 0.75, 0.9, 1.0];

/** Colour members by utilisation (members not checked stay grey). */
export function designDisplay(steel: SteelDesignResult | RcDesignResult | null): Display | null {
  if (!steel) return null;
  const values: Record<string, number[]> = {};
  for (const [id, m] of Object.entries(steel.members)) if (m.util != null) values[id] = [m.util, m.util];
  return { values, res: null, scale: { min: 0, max: 1, label: tr("อัตราส่วนแรงต่อกำลัง", "Utilisation"), unit: "–", limit: 1, note: steel.code_name } };
}

/** Colour members by deflection / limit of the worst span or storey they belong to. */
export function deflDisplay(d: DeflectionResult | null): Display | null {
  if (!d) return null;
  const values: Record<string, number[]> = {};
  for (const [id, m] of Object.entries(d.members)) values[id] = [m.util, m.util];
  return { values, res: null, scale: { min: 0, max: 1, label: tr("การแอ่นต่อค่าที่ยอมให้", "Deflection / limit"), unit: "–", limit: 1, note: tr("สภาวะใช้งาน", "Serviceability") } };
}

export const statusTag = (m: Pick<SteelMember, "status">) =>
  m.status === "ok" ? <span className="tag bg-emerald-500/15 text-emerald-300">{tr("ผ่าน", "OK")}</span>
    : m.status === "fail" ? <span className="tag bg-red-500/15 text-red-300">{tr("เกิน 1.0", "OVER 1.0")}</span>
      : m.status === "not_covered" ? <span className="tag bg-amber-500/15 text-amber-300">{tr("ไม่ครอบคลุม", "NOT COVERED")}</span>
        : <span className="tag bg-ink-700 text-ink-300">{tr("ข้าม", "SKIPPED")}</span>;

export function fmtCheck(c: SteelCheck, u: UnitsApi) {
  if (c.unit === "ratio") { const dg = c.capacity < 0.1 ? 4 : 3; return { d: c.demand.toFixed(dg), cap: c.capacity.toFixed(dg), unit: "" }; }
  return { d: u.f(c.unit, Math.abs(c.demand)), cap: u.f(c.unit, c.capacity), unit: u.u(c.unit) };
}

/** Design mode: steel members or RC beams and columns. */
export function DesignPanel({ model }: { model: Model }) {
  const { designTab, set } = useStore();
  return (
    <div className="text-[12px]">
      <div className="mb-3"><Segments label={tr("ตรวจอะไร", "What to check")} value={designTab} onChange={(k) => set({ designTab: k, mode: "design", view: "3d" })}
        options={[["steel", tr("เหล็ก", "Steel"), tr("เหล็กรูปพรรณ", "Steel members")], ["rc", tr("คอนกรีต", "Concrete"), tr("คาน เสา คสล. ตาม วสท. 1008", "RC beams and columns to EIT 1008")], ["defl", tr("การแอ่น", "Deflection"), tr("การแอ่นตัวและการเคลื่อนตัวระหว่างชั้น", "Deflection and storey drift")]]} /></div>
      {designTab === "steel" ? <SteelTab model={model} /> : designTab === "rc" ? <RcTab /> : <DeflTab model={model} />}
      <div className="mt-3 border-t border-ink-800 pt-2 text-[11.5px] leading-snug text-ink-400">
        {designTab === "defl"
          ? tr("ค่าไม่เกิน 1.0 แปลว่าการแอ่นที่คำนวณได้อยู่ในเกณฑ์ที่แสดง เกณฑ์เป็นค่าเริ่มต้นด้านการใช้งาน ให้ตรวจกับข้อกำหนดของงาน ไม่ใช่การตรวจความปลอดภัย", "A ratio at or below 1.0 means the calculated deflection is within the limit shown. The limits are serviceability defaults to check against the project's requirements, not a safety check.")
          : tr("ค่าไม่เกิน 1.0 แปลว่าชิ้นส่วนผ่านข้อที่ตรวจ ไม่ได้แปลว่าทั้งโครงสร้างปลอดภัย จุดต่อ เสถียรภาพรวม และเรื่องในหมายเหตุ ต้องตรวจแยก", "A utilisation at or below 1.0 means the member passes the checks listed for it. It is not a statement that the structure is safe: connections, stability of the whole structure and the items in the notes must be checked separately.")}
      </div>
    </div>
  );
}

function Summary({ r }: { r: SteelDesignResult | RcDesignResult }) {
  const { set } = useStore();
  const worst = Object.values(r.members).filter((m) => m.util != null).sort((a, b) => b.util! - a.util!).slice(0, 12);
  const nc = Object.values(r.members).filter((m) => m.status === "not_covered");
  return (
    <>
      <div className="flex items-center justify-between mb-1">
        <span className="font-semibold text-ink-200">{r.code_name}</span>
        <span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span>
      </div>
      <div className="text-ink-400 mb-1.5">{tr("ชุดรวม", "Combinations")}: <span className="text-ink-300">{r.combinations.join(", ")}</span></div>
      <div className="grid grid-cols-4 gap-1 mb-2 text-center">
        {([[tr("ผ่าน", "OK"), r.summary.ok, "text-emerald-300"], [tr("เกิน 1.0", "Over 1.0"), r.summary.fail, "text-red-300"], [tr("ไม่ครอบคลุม", "Not covered"), r.summary.not_covered, "text-amber-300"], [tr("มากสุด", "Max"), r.summary.max_util != null ? r.summary.max_util.toFixed(2) : "–", r.summary.max_util != null && r.summary.max_util > 1 ? "text-red-300" : "text-ink-100"]] as [string, number | string, string][]).map(([k, v, c]) => (
          <div key={k} className="rounded bg-ink-800/80 py-1"><div className={`num text-[17px] font-semibold ${c}`}>{v}</div><div className="text-[11px] text-ink-400">{k}</div></div>
        ))}
      </div>
      <div className="flex items-center gap-0.5 mb-0.5">
        {UTIL_STOPS.slice(0, -1).map((a, k) => <div key={a} className="h-2 flex-1" style={{ background: `linear-gradient(90deg, ${cssColorAt(a)}, ${cssColorAt(UTIL_STOPS[k + 1])})` }} />)}
        <div className="h-2 w-6" style={{ background: cssColorAt(1) }} />
      </div>
      <div className="flex justify-between text-[11px] text-ink-500 num mb-2"><span>0</span><span>0.5</span><span>0.75</span><span>0.9</span><span>≥1.0</span></div>
      <div className="mb-0.5 text-[13px] font-semibold text-ink-100">{tr("ชิ้นที่รับแรงหนักสุด", "Highest utilisation")}</div>
      <table className="w-full mb-2">
        <tbody>
          {worst.map((m) => (
            <tr key={m.id} onClick={() => set({ selection: { kind: "element", id: m.id }, multi: [] })} className="cursor-pointer border-t border-ink-800 hover:bg-ink-800">
              <td className="py-0.5 text-ink-200">{m.id}</td>
              <td className="text-ink-400 truncate max-w-[120px]" title={m.governing ? `${checkName(m.governing.name)}, ${m.governing.clause}, ${m.governing.combo}` : ""}>{checkName(m.governing?.name)}</td>
              <td className={`num text-right ${m.util! > 1 ? "text-red-300" : m.util! > 0.9 ? "text-amber-200" : "text-ink-200"}`}>{m.util!.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {nc.length > 0 && (
        <div className="mb-2">
          <div className="text-amber-300 mb-0.5">{tr(`ไม่ครอบคลุม ${nc.length} ชิ้น: อยู่นอกข้อที่โปรแกรมทำได้ ต้องตรวจเอง`, `Not covered (${nc.length}): outside the implemented clauses, check by hand`)}</div>
          {nc.slice(0, 6).map((m) => (
            <div key={m.id} className="cursor-pointer text-ink-400 hover:text-ink-200" onClick={() => set({ selection: { kind: "element", id: m.id }, multi: [] })}>
              <span className="text-ink-300">{m.id}</span> {m.reason}
            </div>
          ))}
          {nc.length > 6 && <div className="text-ink-500">{tr(`และอีก ${nc.length - 6} ชิ้น`, `and ${nc.length - 6} more`)}</div>}
        </div>
      )}
      <CheckNotes notes={r.notes} />
    </>
  );
}

/** Notes of a check: closed, but with their number in sight. */
const CheckNotes = ({ notes }: { notes: string[] }) => notes.length ? (
  <Group id="design.notes" icon="info" title={tr("หมายเหตุและขอบเขต", "Notes and limits")} open={false} sum={tr(`${notes.length} ข้อ`, String(notes.length))}>
    <ul className="list-disc space-y-1 pl-4 text-[11.5px] leading-snug text-ink-400">{notes.map((n, k) => <li key={k}>{n}</li>)}</ul>
  </Group>
) : null;

function RcTab() {
  const s = useStore();
  const { rc, rcBusy, rcError, rcOptions, set } = s;
  const opt = (k: keyof typeof rcOptions, v: string | number) => set({ rcOptions: { ...rcOptions, [k]: v }, rc: null });
  return (
    <>
      <div className="grid grid-cols-3 gap-1 mb-1.5">
        <label className="text-ink-400">{tr("เหล็กหลัก", "Main bars")}<select className="input" value={rcOptions.main_grade} onChange={(e) => opt("main_grade", e.target.value)}>{["SD30", "SD40", "SD50"].map((g) => <option key={g}>{g}</option>)}</select></label>
        <label className="text-ink-400">{tr("เหล็กปลอก", "Stirrups")}<select className="input" value={rcOptions.tie_grade} onChange={(e) => opt("tie_grade", e.target.value)}>{["SR24", "SD30", "SD40"].map((g) => <option key={g}>{g}</option>)}</select></label>
        <label className="text-ink-400">{tr("หุ้ม (ซม.)", "Cover (cm)")}<input className="input" type="number" step="0.5" min="2" value={rcOptions.cover * 100} onChange={(e) => opt("cover", Math.max(+e.target.value, 1) / 100)} /></label>
      </div>
      <button className="btn-primary mb-2 flex w-full items-center justify-center gap-2 !py-2" disabled={rcBusy} onClick={() => s.runRc()}>{rcBusy ? <><Spinner /> {tr("กำลังออกแบบ", "Designing")}</> : tr("ออกแบบคานและเสา คสล.", "Design RC beams and columns")}</button>
      {rcError && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{rcError}</div>}
      {!rc && !rcBusy && <div className="text-ink-400">{tr("ออกแบบเหล็กหลัก เหล็กปลอกของคานและเสาคอนกรีตหน้าตัดสี่เหลี่ยมทุกชิ้น ตาม วสท. 1008-38 วิธีกำลัง ทุกชุดรวม ULS จากการวิเคราะห์ใหม่ ส่วนพื้น ผนัง และฐานรากอยู่ที่ปุ่มเหล็กเสริมด้านบน", "Designs the longitudinal bars, stirrups and ties of every rectangular concrete beam and column to EIT 1008-38 (strength design) for all ultimate combinations, from a fresh linear analysis. Slabs, walls and footings have their own buttons in the tools above.")}</div>}
      {rc && <Summary r={rc} />}
    </>
  );
}

/** Steel member design: code choice, summary, worst members. */
function SteelTab({ model }: { model: Model }) {
  const s = useStore();
  const { steel, steelBusy, steelError, steelCode, set } = s;
  const std = model.settings.standard;
  return (
    <>
      <select className="input mb-1.5" value={steelCode} onChange={(e) => set({ steelCode: e.target.value, steel: null })}>
        {CODE_OPTIONS.map(([k, label]) => <option key={k} value={k}>{k ? tp(label) : `${tp(label)} (${std === "ASCE7" ? "AISC 360" : std === "TH" ? "Thai EIT" : "EN 1993"})`}</option>)}
      </select>
      <button className="btn-primary mb-2 flex w-full items-center justify-center gap-2 !py-2" disabled={steelBusy} onClick={() => s.runSteel()}>{steelBusy ? <><Spinner /> {tr("กำลังตรวจ", "Checking")}</> : tr("ตรวจชิ้นส่วนเหล็ก", "Check steel members")}</button>
      {steelError && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{steelError}</div>}
      {!steel && !steelBusy && <div className="text-ink-400">{tr("ตรวจชิ้นส่วนเหล็กทุกชิ้นกับทุกชุดรวม ULS จากการวิเคราะห์ใหม่ ชิ้นส่วนคอนกรีตอยู่ที่แท็บคอนกรีต", "Checks every steel member for all ultimate (ULS) combinations of the model, from a fresh linear analysis. Concrete members are left for RC design.")}</div>}

      <SuggestSizes model={model} />
      {steel && <Summary r={steel} />}
    </>
  );
}

export const DEFL_DEFAULTS: DeflectionLimits = { floor_live: 360, floor_total: 240, roof_live: 240, roof_total: 180, drift_multi: 400, drift_single: 200 };
const DEFL_FIELDS: [keyof DeflectionLimits, Pair, string][] = [
  ["floor_live", ["พื้น น้ำหนักจร", "Floor, live"], "L/"], ["floor_total", ["พื้น รวม", "Floor, total"], "L/"], ["roof_live", ["หลังคา จรหรือลม", "Roof, live or wind"], "L/"],
  ["roof_total", ["หลังคา รวม", "Roof, total"], "L/"], ["drift_multi", ["เคลื่อนตัว 2 ชั้นขึ้นไป", "Drift, 2+ levels"], "H/"], ["drift_single", ["เคลื่อนตัว ชั้นเดียว", "Drift, 1 level"], "H/"],
];
const KIND_LABEL: Record<string, Pair> = { beam: ["ช่วงคาน", "span"], cantilever: ["คานยื่น", "cantilever"], truss: ["โครงถัก", "truss"], drift: ["เคลื่อนตัวระหว่างชั้น", "storey drift"] };

/** Deflection of beam spans, cantilevers and trusses, and column drift, against L/n limits. */
function DeflTab({ model }: { model: Model }) {
  const s = useStore();
  const u = useU();
  const { defl, deflBusy, deflError, deflSettings, set } = s;
  const lim = { ...DEFL_DEFAULTS, ...deflSettings.limits };
  const setLim = (k: keyof DeflectionLimits, v: number) =>
    set({ deflSettings: { ...deflSettings, limits: { ...deflSettings.limits, [k]: v > 0 ? v : DEFL_DEFAULTS[k] } }, defl: null });
  const std = model.settings.standard;
  const [show, setShow] = useState(15);
  const pick = (ids: string[]) => set({ selection: { kind: "element", id: ids[0] }, multi: ids.length > 1 ? ids : [] });
  return (
    <>
      <div className="grid grid-cols-2 gap-x-1.5 gap-y-1 mb-1.5">
        {DEFL_FIELDS.map(([k, label, pre]) => (
          <label key={k} className="text-ink-300">{tp(label)}
            <div className="flex items-center gap-1"><span className="text-ink-500">{pre}</span>
              <input className="input !py-0 text-right" type="number" min={50} step={10} value={lim[k]} onChange={(e) => setLim(k, +e.target.value)} />
            </div>
          </label>
        ))}
      </div>
      <label className="flex items-center justify-between gap-2 mb-1.5 text-ink-400">
        <span>{tr("ตัวคูณแรงลมสำหรับการแอ่น", "Wind factor for deflection")}</span>
        <input className="input !w-16 !py-0 text-right" type="number" min={0.1} max={1.5} step={0.1} placeholder={std === "ASCE7" ? "0.6" : "1.0"}
          value={deflSettings.wind_factor ?? ""} onChange={(e) => set({ deflSettings: { ...deflSettings, wind_factor: e.target.value === "" ? null : +e.target.value }, defl: null })} />
      </label>
      <button className="btn-primary mb-2 flex w-full items-center justify-center gap-2 !py-2" disabled={deflBusy} onClick={() => s.runDefl()}>{deflBusy ? <><Spinner /> {tr("กำลังตรวจ", "Checking")}</> : tr("ตรวจการแอ่นและเคลื่อนตัว", "Check deflection and drift")}</button>
      {deflError && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{deflError}</div>}
      {!defl && !deflBusy && <div className="text-ink-400">{tr(`หาช่วงคาน (หลายชิ้นต่อกันเป็นเส้นตรงนับเป็นช่วงเดียว) คานยื่น โครงถัก และความสูงชั้น แล้วเทียบการแอ่นหรือเคลื่อนตัวกับเกณฑ์ด้านบน ใช้ชุดรวมสภาวะใช้งาน เกณฑ์เริ่มต้น (สมมติ) มาจาก IBC 2018 ตาราง 1604.3 และค่าที่ใช้กันทั่วไปสำหรับการเคลื่อนตัว ช่องตัวคูณแรงลมถ้าว่างไว้ใช้ ${std === "ASCE7" ? "0.6 เพราะแรงลม ASCE 7 เป็นระดับกำลัง" : "1.0"}`,
        `Finds beam spans (several members in a line count as one span), cantilevers, planar trusses and column storeys, then compares their deflection or drift from a fresh linear analysis with the limits above, for the serviceability combinations. Defaults (ASSUMED): IBC 2018 Table 1604.3 for members, common practice for drift. Leave the wind factor empty for the default (${std === "ASCE7" ? "0.6, as ASCE 7 wind is strength level" : "1.0"}).`)}</div>}
      {defl && (
        <>
          <div className="flex items-center justify-between mb-1">
            <span className="font-semibold text-ink-200">{tr("สภาวะใช้งาน", "Serviceability")}</span>
            <span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span>
          </div>
          <div className="text-ink-400 mb-1.5">{tr("ชุดรวม", "Combinations")}: {defl.combinations.map((c) => <span key={c.id} className="text-ink-300" title={c.name}>{c.id} </span>)}</div>
          <div className="grid grid-cols-3 gap-1 mb-2 text-center">
            {([[tr("อยู่ในเกณฑ์", "Within"), defl.summary.ok, "text-emerald-300"], [tr("เกิน", "Over"), defl.summary.fail, "text-red-300"], [tr("มากสุด", "Max"), defl.summary.max_util != null ? defl.summary.max_util.toFixed(2) : "–", defl.summary.max_util != null && defl.summary.max_util > 1 ? "text-red-300" : "text-ink-100"]] as [string, number | string, string][]).map(([k, v, c]) => (
              <div key={k} className="rounded bg-ink-800/80 py-1"><div className={`num text-[17px] font-semibold ${c}`}>{v}</div><div className="text-[11px] text-ink-400">{k}</div></div>
            ))}
          </div>
          <table className="w-full mb-1">
            <thead><tr className="text-ink-500 text-[11px]"><th className="text-left font-normal">{tr("รายการ", "Item")}</th><th className="text-right font-normal">δ / {tr("ยอมให้", "allowed")} ({u.u("disp")})</th><th className="text-right font-normal">{tr("สัดส่วน", "Ratio")}</th></tr></thead>
            <tbody>
              {defl.items.slice(0, show).map((it) => (
                <tr key={it.id} onClick={() => pick(it.elements)} className="cursor-pointer border-t border-ink-800 hover:bg-ink-800 align-top"
                  title={`${it.elements.length} member(s): ${it.elements.slice(0, 8).join(", ")}${it.elements.length > 8 ? "…" : ""}\nCombination ${it.combo} (${it.which})`}>
                  <td className="py-0.5"><span className="text-ink-200">{it.role} {KIND_LABEL[it.kind] && tp(KIND_LABEL[it.kind])}</span>
                    <div className="text-[11px] text-ink-500">{it.kind === "drift" ? "H" : "L"} = {u.f("length", it.L)} {u.u("length")} · {it.limit} · {it.combo}</div></td>
                  <td className="num text-right text-ink-300">{u.f("disp", it.delta)} / {u.f("disp", it.allow)}</td>
                  <td className={`num text-right ${it.util > 1 ? "text-red-300" : it.util > 0.9 ? "text-amber-200" : "text-ink-200"}`}>{it.util.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {defl.items.length > show && <button className="text-accent mb-1" onClick={() => setShow(show + 30)}>{tr(`ดูเพิ่ม (เหลือ ${defl.items.length - show})`, `Show more (${defl.items.length - show} left)`)}</button>}
          <CheckNotes notes={defl.notes} />
        </>
      )}
    </>
  );
}

const FAMILY_OPTIONS: [string, Pair][] = [["keep", ["ทรงเดิม", "Same shape"]], ["H", ["เหล็ก H", "H section"]], ["I", ["เหล็ก I", "I-beam"]], ["C", ["รางน้ำ C", "Channel"]], ["L", ["เหล็กฉาก", "Equal angle"]],
  ["LC", ["ตัวซี (light lip)", "Lip channel"]], ["SHS", ["กล่องจัตุรัส", "SHS"]], ["RHS", ["กล่องแบน", "RHS"]], ["CHS", ["ท่อกลม", "CHS (pipe)"]], ["lock", ["ใช้ขนาดนี้", "Keep this size"]]];

/** Lightest standard size per section group that passes, worked out on the server with fresh analyses. */
function SuggestSizes({ model }: { model: Model }) {
  const s = useStore();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState(1.0);
  const [slender, setSlender] = useState(true);
  const [withDefl, setWithDefl] = useState(false);
  const [groups, setGroups] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<SuggestResult | null>(null);
  const steelSecs = Object.entries(model.sections).filter(([k, sec]) => model.materials[sec.material]?.kind === "steel" && model.elements.some((e) => e.section === k));
  if (!steelSecs.length) return null;
  const run = async () => {
    setBusy(true); setErr(null); setRes(null);
    try {
      setRes(await api.suggestSteel(model, s.steelCode || undefined, target, groups, slender, withDefl ? s.deflSettings : undefined));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const apply = async () => {
    if (!res) return;
    const r = res;
    s.editModel((m) => { Object.assign(m.sections, r.sections); });
    s.set({ steel: r.design, ...(r.deflection ? { defl: r.deflection } : {}), log: [...useStore.getState().log, `— Suggested sizes applied (${r.code_name}, target ${r.target}) —`,
      ...r.groups.filter((g) => g.changed).map((g) => `${g.section}: ${g.from} → ${g.to} (max utilisation ${g.max_util?.toFixed(2) ?? "–"})`)] });
    setRes(null);
    await s.analyze();
    s.set({ mode: "design", designTab: "steel" });
  };
  const kg = (v: number | null) => (v == null ? "–" : v >= 10000 ? `${(v / 1000).toFixed(1)} t` : `${v.toFixed(0)} kg`);
  const tot = (k: "mass_before" | "mass_after") => res ? res.groups.reduce((a, g) => a + (g[k] ?? 0), 0) : 0;
  return (
    <div className="mb-3 rounded-md bg-ink-800/60 p-2">
      <button className="flex w-full items-center gap-2 text-left text-[13px] font-semibold text-ink-100" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="section" size={18} /><span className="flex-1">{tr("ให้โปรแกรมแนะนำขนาด", "Suggest sizes")}</span><Icon name="down" size={14} className={`text-ink-500 transition-transform ${open ? "" : "-rotate-90"}`} />
      </button>
      {open && (
        <div className="mt-1.5">
          <div className="text-ink-400 mb-1.5">{tr("หาขนาดมาตรฐานที่เบาที่สุดที่ผ่านการตรวจ ของแต่ละกลุ่มหน้าตัด วิเคราะห์ซ้ำทุกครั้งที่ขนาดเปลี่ยนจนนิ่ง แล้วตรวจโมเดลสุดท้ายอีกรอบ", "For each section group, the lightest standard size that passes the steel checks. The model is analysed again after every change until the sizes stop changing, then the final model is checked.")}</div>
          <table className="w-full mb-1.5">
            <tbody>
              {steelSecs.map(([k, sec]) => (
                <tr key={k} className="border-t border-ink-800">
                  <td className="py-0.5 pr-1"><b className="text-ink-200">{k}</b> <span className="text-ink-500 truncate">{sec.catalog ?? sec.shape}</span></td>
                  <td className="w-[104px]">
                    <select className="input !py-0" value={groups[k] ?? "keep"} onChange={(e) => setGroups({ ...groups, [k]: e.target.value })}>
                      {FAMILY_OPTIONS.map(([v, l]) => <option key={v} value={v}>{tp(l)}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <label className="flex items-center justify-between gap-2 mb-1.5 text-ink-400">
            <span>{tr("ใช้กำลังได้ไม่เกิน", "Target utilisation")}</span>
            <input className="input !w-16 text-right" type="number" min={0.3} max={1} step={0.05} value={target} onChange={(e) => setTarget(Math.min(1, Math.max(0.3, +e.target.value || 1)))} />
          </label>
          <label className="flex items-start gap-1.5 mb-1.5 text-ink-400 cursor-pointer">
            <input type="checkbox" className="mt-0.5 accent-sky-400" checked={slender} onChange={(e) => setSlender(e.target.checked)} />
            <span>{tr("คุมความชะลูด: KL/r ≤ 200 ตัวอัด, L/r ≤ 300 ตัวดึง (AISC user notes)", "Limit slenderness: KL/r ≤ 200 in compression, L/r ≤ 300 in tension (AISC user notes)")}</span>
          </label>
          <label className="flex items-start gap-1.5 mb-1.5 text-ink-400 cursor-pointer">
            <input type="checkbox" className="mt-0.5 accent-sky-400" checked={withDefl} onChange={(e) => setWithDefl(e.target.checked)} />
            <span>{tr("ให้การแอ่นอยู่ในเกณฑ์ด้วย (ตามที่ตั้งในแท็บการแอ่น)", "Also meet the deflection and drift limits (as set in the Deflection tab)")}</span>
          </label>
          <button className="btn-primary mb-1 flex w-full items-center justify-center gap-2" disabled={busy || s.busy} onClick={run}>{busy ? <><Spinner /> {tr("กำลังหาขนาด วิเคราะห์หลายรอบ", "Sizing, analysing several times")}</> : tr("หาขนาดที่แนะนำ", "Suggest sizes")}</button>
          {err && <div className="mb-1 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
          {res && (
            <>
              <div className="flex items-center justify-between mt-1 mb-0.5">
                <span className="text-ink-300">{res.converged ? tr(`ขนาดนิ่งใน ${res.iterations} รอบ`, `Settled after ${res.iterations} passes`) : tr(`ครบ ${res.iterations} รอบแล้วขนาดยังไม่นิ่ง`, `Still changing after ${res.iterations} passes`)}</span>
                <span className="tag bg-emerald-500/15 text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</span>
              </div>
              <table className="w-full mb-1">
                <thead><tr className="text-ink-500 text-[11px]"><th className="text-left font-normal">{tr("กลุ่ม", "Group")}</th><th className="text-left font-normal">{tr("ขนาดที่แนะนำ", "Suggested")}</th><th className="text-right font-normal">{tr("ใช้กำลัง", "Util.")}</th></tr></thead>
                <tbody>
                  {res.groups.map((g) => (
                    <tr key={g.section} className="border-t border-ink-800 align-top" title={`${tr("เดิม", "was")} ${g.from}`}>
                      <td className="py-0.5 text-ink-200">{g.section}</td>
                      <td className={g.changed ? "text-accent" : "text-ink-400"}>{g.to.replace(/ \S+$/, "")}{g.locked ? tr(" (คงเดิม)", " (kept)") : ""}{g.largest_too_small ? <span className="text-red-300">{tr(" ใหญ่สุดแล้วยังไม่พอ", " largest, still too small")}</span> : ""}
                        <div className="text-[11px] text-ink-500">{tr("เดิม", "was")} {g.from.replace(/ \S+$/, "")}, {kg(g.mass_before)} → {kg(g.mass_after)}</div></td>
                      <td className={`num text-right ${g.max_util != null && g.max_util > 1 ? "text-red-300" : "text-ink-200"}`}>{g.max_util?.toFixed(2) ?? "–"}
                        {g.defl_util != null && <div className={`text-[11px] ${g.defl_util > 1 ? "text-red-300" : "text-ink-500"}`} title={tr("การแอ่น / ค่าที่ยอมให้", "deflection / limit")}>δ {g.defl_util.toFixed(2)}</div>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="text-ink-400 mb-1">{tr("น้ำหนักเหล็กกลุ่มเหล่านี้", "Steel weight of these groups")}: {kg(tot("mass_before"))} → <b className="text-ink-200">{kg(tot("mass_after"))}</b>. {tr(`ตรวจรอบสุดท้าย: ผ่าน ${res.design.summary.ok} เกิน 1.0 ${res.design.summary.fail} มากสุด ${res.design.summary.max_util?.toFixed(2) ?? "–"}`, `Final check: ${res.design.summary.ok} OK, ${res.design.summary.fail} over 1.0, max ${res.design.summary.max_util?.toFixed(2) ?? "–"}.`)}{res.deflection ? tr(` การแอ่น: อยู่ในเกณฑ์ ${res.deflection.summary.ok} เกิน ${res.deflection.summary.fail}`, ` Deflection: ${res.deflection.summary.ok} within, ${res.deflection.summary.fail} over the limit.`) : ""}</div>
              <ul className="list-disc pl-4 space-y-0.5 text-ink-500 mb-1.5">{res.notes.map((n, k) => <li key={k}>{n}</li>)}</ul>
              <div className="flex gap-1">
                <button className="btn flex-1" onClick={() => setRes(null)}>{tr("ไม่เอา", "Discard")}</button>
                <button className="btn-primary flex-1" disabled={s.busy} onClick={apply}>{tr("ใช้ขนาดนี้ แล้วตรวจใหม่", "Apply and check again")}</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
