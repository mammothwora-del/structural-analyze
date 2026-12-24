import { tp, tr } from "../lib/lang";
import { useMemo, useState } from "react";
import { freeSectionId, sameSection, sectionsOf, visibleMembers } from "../lib/select";
import type { Model, Section } from "../lib/types";
import { useScene, useStore, useU } from "../store";
import { elementColorKey, typeLabel } from "../three/Members";
import { Icon } from "./icons";
import { DESIGN_FIELDS, designBlank } from "./inspector/member";
import { SectionEditor } from "./SectionEditor";

type DKey = "Ky" | "Kz" | "Lb" | "Cb";

const chip = "inline-flex items-center gap-1 rounded-md bg-ink-800 px-2 py-0.5 text-[12px] text-ink-200 hover:bg-ink-700 hover:text-ink-100";

/** Select all members of a type, a section or a level (only members shown in the 3D view). */
export function QuickSelect({ model, compact = false }: { model: Model; compact?: boolean }) {
  const { hiddenTypes, maxLevel, isolated, selectMembers, set, boxSelect } = useStore();
  const sc = useScene();
  const [add, setAdd] = useState(false);
  const vis = useMemo(() => visibleMembers(model, hiddenTypes, maxLevel, isolated, elementColorKey), [model, hiddenTypes, maxLevel, isolated]);
  const byType = useMemo(() => {
    const m: Record<string, string[]> = {};
    for (const e of vis) (m[elementColorKey(e)] ??= []).push(e.id);
    return m;
  }, [vis]);
  const bySec = useMemo(() => {
    const m: Record<string, string[]> = {};
    for (const e of vis) (m[e.section] ??= []).push(e.id);
    return m;
  }, [vis]);
  const levels = useMemo(() => [...new Set(vis.map((e) => e.level ?? 0))].sort((a, b) => a - b), [vis]);
  const pick = (ids: string[], ev?: React.MouseEvent) => selectMembers(ids, add || !!ev?.shiftKey || !!ev?.ctrlKey);
  return (
    <div className="text-[12px]">
      <div className="flex flex-wrap gap-1 mb-2">
        <button className={chip} onClick={(e) => pick(vis.map((x) => x.id), e)}>{tr("ทั้งหมด", "All")} {vis.length}</button>
        {Object.entries(byType).map(([k, ids]) => (
          <button key={k} className={chip} onClick={(e) => pick(ids, e)} title={tr("เลือกทุกชิ้นที่แสดงอยู่", "Select all that are shown")}>
            <span className="h-2 w-2 rounded-sm" style={{ background: sc.type[k] }} />{typeLabel(k)} {ids.length}
          </button>
        ))}
      </div>
      <div className="flex gap-1 mb-1.5">
        <select className="input flex-1" value="" onChange={(e) => e.target.value && pick(bySec[e.target.value])}>
          <option value="">{tr("ตามหน้าตัด", "By section")}</option>
          {Object.entries(bySec).map(([k, ids]) => <option key={k} value={k}>{k} – {model.sections[k]?.name ?? k} ({ids.length})</option>)}
        </select>
        {levels.length > 1 && (
          <select className="input !w-28" value="" onChange={(e) => e.target.value !== "" && pick(vis.filter((x) => (x.level ?? 0) === +e.target.value).map((x) => x.id))}>
            <option value="">{tr("ตามชั้น", "By level")}</option>
            {levels.map((l) => <option key={l} value={l}>{tr("ชั้น", "Level")} {l}</option>)}
          </select>
        )}
      </div>
      <div className="flex items-center justify-between gap-2">
        <label className="flex cursor-pointer items-center gap-1.5 text-ink-300">
          <input type="checkbox" className="accent-sky-400" checked={add} onChange={(e) => setAdd(e.target.checked)} /> {tr("เลือกเพิ่มจากเดิม", "Add to the selection")}
        </label>
        <button className={`${chip} ${boxSelect ? "!bg-accent/20 !text-accent !border-accent/50" : ""}`} onClick={() => set({ boxSelect: !boxSelect })}
          title={tr("ลากกรอบคลุมชิ้นส่วนในภาพ 3 มิติ (B)", "Drag a box over the members in the 3D view (B)")}><Icon name="boxselect" size={15} />{tr("ลากกรอบ", "Box select")}</button>
      </div>
      {!compact && (
        <div className="mt-2 text-[11.5px] leading-snug text-ink-400">
          {tr("เลือกเฉพาะชิ้นที่เห็นในภาพ จึงซ่อนส่วนอื่นหรือตัดชั้นก่อนได้ กด Shift ค้างไว้เพื่อเลือกเพิ่ม ลากกรอบจากซ้ายไปขวา = ชิ้นที่อยู่ในกรอบทั้งชิ้น จากขวาไปซ้าย = ชิ้นที่กรอบแตะ",
            "Only members shown in the 3D view are picked, so hide parts or cut a level first to narrow it down. Hold Shift to add. A box from left to right takes members fully inside it, from right to left those it touches.")}
        </div>
      )}
    </div>
  );
}

/** Change the shape, size and material of every selected member at once. */
export function BulkSection({ model, ids }: { model: Model; ids: string[] }) {
  const { editModel, redesign, busy, steelBusy, selectMembers } = useStore();
  const [open, setOpen] = useState(false);
  const secs = sectionsOf(model, ids);
  if (!secs.length) return null;
  const main = secs[0];
  // the selection is every member of one section: change that section itself
  const whole = secs.length === 1 && main.n === main.total;
  const start = model.sections[main.id];
  const apply = (sec: Section, rerun: boolean) => {
    let target = main.id;
    editModel((m) => {
      if (whole) {
        m.sections[main.id] = sec;
        return;
      }
      const same = Object.entries(m.sections).find(([, s]) => sameSection(s as unknown as Record<string, unknown>, sec as unknown as Record<string, unknown>));
      target = same ? same[0] : freeSectionId(m, main.id);
      if (!same) m.sections[target] = sec;
      const set = new Set(ids);
      for (const e of m.elements) if (set.has(e.id)) e.section = target;
    });
    setOpen(false);
    selectMembers(ids);
    if (rerun) redesign();
  };
  const others = secs.reduce((a, s) => a + (s.total - s.n), 0);
  return (
    <div>
      <div className="mb-1.5 text-[12px] text-ink-300">
        {secs.map((s) => (
          <div key={s.id} className="flex justify-between gap-2">
            <span className="truncate"><b className="text-ink-200">{s.id}</b> {model.sections[s.id]?.name}</span>
            <span className="shrink-0 text-ink-400">{s.n === s.total ? tr(`ครบ ${s.n} ชิ้น`, `all ${s.n}`) : tr(`${s.n} จาก ${s.total}`, `${s.n} of ${s.total}`)}</span>
          </div>
        ))}
      </div>
      {!open ? (
        <button className="btn-primary w-full" onClick={() => setOpen(true)}>{tr("เปลี่ยนขนาด รูปร่าง หรือเกรด", "Change size, shape or grade")}</button>
      ) : (
        <>
          <div className="mb-1 text-[11.5px] leading-snug text-ink-400">
            {whole
              ? tr(`แก้ที่หน้าตัด ${main.id} โดยตรง เพราะใช้กับ ${ids.length} ชิ้นนี้เท่านั้น`, `Section ${main.id} itself is changed: only these ${ids.length} members use it.`)
              : <>{tr(`${ids.length} ชิ้นที่เลือกจะใช้หน้าตัดเดียวกัน`, `The ${ids.length} selected members get one section`)}{others > 0 && tr(` อีก ${others} ชิ้นของ ${secs.map((s) => s.id).join(", ")} คงเดิม`, ` (the other ${others} of ${secs.map((s) => s.id).join(", ")} keep theirs)`)}{tr(" โปรแกรมสร้างหน้าตัดใหม่ให้ หรือใช้ตัวที่ขนาดตรงกันถ้ามี", ". A new section is made, or one of the same size is used if there is one.")}</>}
          </div>
          <SectionEditor model={model} value={start} onCancel={() => setOpen(false)} saveLabel={tr(`ใช้กับ ${ids.length} ชิ้น`, `Apply to ${ids.length} members`)}
            onSave={(s) => apply(s, false)} onSaveRedesign={busy || steelBusy ? undefined : (s) => apply(s, true)} />
        </>
      )}
    </div>
  );
}

/** Steel design settings (effective length factors, unbraced length, Cb) for every selected member. */
export function BulkDesign({ model, ids }: { model: Model; ids: string[] }) {
  const u = useU();
  const { editModel } = useStore();
  const els = model.elements.filter((e) => ids.includes(e.id));
  const [vals, setVals] = useState<Record<DKey, string>>({ Ky: "", Kz: "", Lb: "", Cb: "" });
  const common = (k: DKey) => {
    const v = new Set(els.map((e) => e.design?.[k] ?? null));
    if (v.size !== 1) return tr("ต่างกัน", "mixed");
    const x = [...v][0];
    return x == null ? designBlank(k) : k === "Lb" ? u.f("length", x, 3) : String(x);
  };
  const ok = (Object.keys(vals) as DKey[]).some((k) => vals[k] !== "" && isFinite(+vals[k]) && +vals[k] > 0);
  const apply = () => editModel((m) => {
    for (const e of m.elements) {
      if (!ids.includes(e.id)) continue;
      const nd = { ...(e.design ?? {}) };
      for (const k of Object.keys(vals) as DKey[]) {
        const v = vals[k];
        if (v !== "" && isFinite(+v) && +v > 0) nd[k] = k === "Lb" ? u.si("length", +v) : +v;
      }
      if (Object.keys(nd).length) e.design = nd; else delete e.design;
    }
  });
  const reset = () => editModel((m) => { for (const e of m.elements) if (ids.includes(e.id)) delete e.design; });
  const F = ({ k, label, hint, unit }: { k: DKey; label: string; hint: string; unit?: string }) => (
    <label key={k} className="flex items-center justify-between gap-2 py-0.5" title={hint}>
      <span className="text-ink-400">{label}</span>
      <span className="flex items-center gap-1">
        <input className="input !w-20 text-right" placeholder={common(k)} value={vals[k]} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
        <span className="w-6 text-ink-400">{unit}</span>
      </span>
    </label>
  );
  return (
    <div className="text-[12px]">
      {DESIGN_FIELDS.map(([k, label, hint]) => F({ k, label: tp(label), hint: tp(hint), unit: k === "Lb" ? u.u("length") : undefined }))}
      <div className="mb-1.5 text-[11.5px] leading-snug text-ink-400">{tr("ตัวเลขสีจางคือค่าตอนนี้ ช่องที่เว้นว่างจะคงค่าเดิม", "The faint value is the current one. Blank fields are left as they are.")}</div>
      <div className="flex gap-1">
        <button className="btn-primary flex-1" disabled={!ok} onClick={() => { apply(); setVals({ Ky: "", Kz: "", Lb: "", Cb: "" }); }}>{tr(`ใช้กับ ${els.length} ชิ้น`, `Apply to ${els.length} members`)}</button>
        <button className="btn" onClick={reset} title={tr("K = 1.0, Lb = ความยาวชิ้น, Cb จากไดอะแกรมโมเมนต์", "K = 1.0, unbraced length = member length, Cb from the moment diagram")}>{tr("ค่าเริ่มต้น", "Reset")}</button>
      </div>
    </div>
  );
}
