import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { baseLevel, dist, dropSketch, joinTouching, planeLines, startMaterial, starter, TOL } from "../lib/draw";
import type { DrawTool, MemberKind, PanelKind, Plane } from "../lib/draw";
import { KG, MASONRY } from "../lib/panels";
import type { Kind } from "../lib/units";
import { freeSectionId, sameSection } from "../lib/select";
import type { Model, Section } from "../lib/types";
import { byCorners, canDrawOn, caseOf, columnTo, isPanel, KIND, kindOf, lookAt, makeMembers, masonryFor, panelFor, planeKey, resetDrawing, ROLES, sectionFor, setPlane, setTool, useDraw, wallTo } from "../drawStore";
import { useScene, useStore, useU } from "../store";
import { openJoints } from "../three/DrawLayer";
import { tp, tr, type Pair } from "../lib/lang";
import { Icon } from "./icons";
import { SectionEditor } from "./SectionEditor";

/* ------------------------------------------------------------------ small parts */
const Field = ({ label, title, children }: { label: string; title?: string; children: ReactNode }) => (
  <label className="flex items-center gap-1 text-[12px] text-ink-400 whitespace-nowrap" title={title}>{label}{children}</label>
);
const Pick = ({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: [string, string][]; label: string }) => (
  <select aria-label={label} className="input !w-auto !py-1" value={value} onChange={(e) => onChange(e.target.value)}>
    {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
  </select>
);
const Check = ({ on, onChange, children, title }: { on: boolean; onChange: (v: boolean) => void; children: ReactNode; title: string }) => (
  <label title={title} className="flex items-center gap-1.5 text-[12px] text-ink-200 whitespace-nowrap cursor-pointer">
    <input type="checkbox" className="accent-sky-400" checked={on} onChange={(e) => onChange(e.target.checked)} />{children}
  </label>
);

/** Number in the display unit; written to the store when the field is left or Enter is pressed. null = empty field. */
function NumberInput({ value, onChange, label, kind = "length", digits = 3 }: { value: number | null; onChange: (si: number) => void; label: string; kind?: Kind; digits?: number }) {
  const u = useU();
  const shown = value === null ? "" : String(+u.c(kind, value).toFixed(digits));
  const [t, setT] = useState(shown);
  useEffect(() => setT(shown), [shown]);
  const done = () => { const v = parseFloat(t); if (Number.isFinite(v) && t !== shown) onChange(u.si(kind, v)); setT(shown); };
  return <input aria-label={label} className="input !w-14 !py-1 num" value={t} onChange={(e) => setT(e.target.value)} onBlur={done} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />;
}

/* ------------------------------------------------------------------ section and options of the members */
const newConcrete = (m: Model): Section => ({ shape: "rect", b: 0.2, h: 0.4, material: startMaterial(m, "concrete") });

/** Material and size that the lines become: the sections of the model, or a new size. */
function SectionPicker({ model, kind }: { model: Model; kind: MemberKind }) {
  const d = useDraw();
  const editModel = useStore((s) => s.editModel);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Section | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as globalThis.Node)) { setOpen(false); setDraft(null); } };
    window.addEventListener("pointerdown", away, true);
    return () => window.removeEventListener("pointerdown", away, true);
  }, [open]);
  const key = `${kind}/${d.role[kind]}`, { id, section: sec, isNew } = sectionFor(model, d, kind);
  const choose = (k: string) => { d.set({ sections: { ...d.sections, [key]: k } }); setOpen(false); setDraft(null); };
  const save = (s: Section) => {
    const same = Object.keys(model.sections).find((k) => sameSection(model.sections[k] as unknown as Record<string, unknown>, s as unknown as Record<string, unknown>));
    if (same) { choose(same); return; }
    const root = model.materials[s.material]?.kind === "steel" ? "ST" : "RC";
    const k = model.sections[`${root}-1`] ? freeSectionId(model, `${root}-1`) : `${root}-1`;
    editModel((m) => { m.sections[k] = s; });
    choose(k);
  };
  const steel = (s: Section) => model.materials[s.material]?.kind === "steel";
  const groups: ["concrete" | "steel", string[]][] = [["concrete", Object.keys(model.sections).filter((k) => !steel(model.sections[k]))], ["steel", Object.keys(model.sections).filter((k) => steel(model.sections[k]))]];
  return (
    <div ref={box} className="relative">
      <button type="button" aria-expanded={open} title={tr("วัสดุและขนาดของชิ้นที่จะวาด", "Material and size of the new members")} onClick={() => { setOpen(!open); setDraft(null); }}
        className="flex items-center gap-1.5 rounded-md border border-ink-600 bg-ink-800 px-2 py-1 text-[12.5px] text-ink-100 hover:bg-ink-700 max-w-[340px] whitespace-nowrap">
        <Icon name={sec && !steel(sec) ? "rc" : "section"} size={17} /><span className="text-ink-400">{tr("ขนาด", "Size")}</span>
        <b className="truncate font-semibold">{sec ? sec.name ?? id : tr("เลือก", "choose")}</b>{isNew && <span className="text-[12px] text-ink-400" title={tr("โมเดลยังไม่มีชิ้นแบบนี้ เป็นขนาดเริ่มต้น ยังไม่ได้ออกแบบ", "The model has no such member yet: a starting size, not designed")}>{tr("ค่าเริ่มต้น", "starting size")}</span>}<Icon name="down" size={13} className="text-ink-400" />
      </button>
      {open && (
        <div className="absolute left-0 top-full mt-1 z-30 w-[290px] max-h-[56vh] overflow-y-auto rounded-md border border-ink-700 bg-ink-900 p-2 shadow-xl">
          {!draft && groups.map(([label, ids]) => (
            <div key={label} className="mb-1.5">
              <div className="flex items-center justify-between mb-0.5">
                <span className="text-[12.5px] font-semibold text-ink-200">{label === "steel" ? tr("เหล็ก", "Steel") : tr("คอนกรีต", "Concrete")}</span>
                <button type="button" className="text-[12px] font-medium text-accent hover:underline" onClick={() => setDraft(label === "steel" ? starter(model, d.role[kind]) : newConcrete(model))}>{tr("ขนาดใหม่", "New size")}</button>
              </div>
              {ids.map((k) => (
                <button key={k} type="button" onClick={() => choose(k)}
                  className={`flex w-full justify-between gap-2 rounded px-1.5 py-1 text-left text-[12.5px] ${k === id ? "bg-accent/20 text-accent" : "text-ink-200 hover:bg-ink-800"}`}>
                  <span className="truncate">{model.sections[k].name ?? k}</span><span className="text-ink-400 shrink-0">{k}</span>
                </button>
              ))}
              {!ids.length && <div className="text-[12px] text-ink-400 px-1.5">{tr("ยังไม่มี", "none yet")}</div>}
            </div>
          ))}
          {draft && <SectionEditor model={model} value={draft} saveLabel={tr("ใช้ขนาดนี้", "Use this size")} onSave={save} onCancel={() => setDraft(null)} />}
        </div>
      )}
    </div>
  );
}

function MemberOptions({ model, kind }: { model: Model; kind: MemberKind }) {
  const d = useDraw(), u = useU();
  const role = d.role[kind], roles = ROLES[kind];
  const levels = planeLines(model).z;
  const plan = d.tool === "column" && d.plane.kind === "level" ? d.plane.at : null;
  const to = plan !== null ? columnTo(model, plan, d.other) : null;
  const atBase = kind === "column" && (plan === null || Math.min(plan, to ?? plan) <= baseLevel(model) + TOL);
  return (
    <>
      <SectionPicker model={model} kind={kind} />
      {roles && <Field label={tr("ชนิด", "Type")}><Pick label={tr("ชนิดของชิ้นส่วน", "Type of member")} value={role} options={roles.map(([k, l]) => [k, tp(l)])} onChange={(v) => d.set({ role: { ...d.role, [kind]: v } })} /></Field>}
      {kind === "beam" && (
        <Field label={tr("ปลาย", "Ends")} title={tr("ยึดแน่น: ถ่ายโมเมนต์ ข้อหมุน: วางบนที่รองรับธรรมดา ปลายไม่มีโมเมนต์", "Rigid: moment connection. Hinged: simply supported, no moment at the ends")}>
          <Pick label={tr("ปลายคาน", "Beam ends")} value={d.pinned[role] ? "pin" : "rigid"} options={[["rigid", tr("ยึดแน่น", "rigid")], ["pin", tr("ข้อหมุน", "hinged")]]} onChange={(v) => d.set({ pinned: { ...d.pinned, [role]: v === "pin" } })} />
        </Field>
      )}
      {plan !== null && to !== null && (
        <Field label={tr("ถึงระดับ", "To level")} title={tr("เสายืนระหว่างแปลนนี้กับระดับที่เลือก", "The column stands between the plan and this level")}>
          <Pick label={tr("ปลายอีกด้านของเสา", "Other end of the column")} value={String(to)} options={levels.filter((l) => Math.abs(l.pos - plan) > TOL).map((l) => [String(l.pos), `${l.name} ${u.f("length", l.pos, 2)}`])} onChange={(v) => d.set({ other: +v })} />
        </Field>
      )}
      {atBase && (
        <Field label={tr("ฐาน", "Base")} title={tr("จุดรองรับใต้เสาที่ลงถึงระดับล่างสุด พร้อมฐานรากขนาดเริ่มต้น", "Support put under a column that reaches the lowest level, with a footing of a starting size")}>
          <Pick label={tr("ฐานรองรับ", "Support")} value={d.base} options={[["fixed", tr("ยึดแน่น", "fixed")], ["pinned", tr("หมุนได้", "pinned")], ["none", tr("ไม่ใส่", "none")]]} onChange={(v) => d.set({ base: v as typeof d.base })} />
        </Field>
      )}
      <Check on={d.connect[kind]} onChange={(v) => d.set({ connect: { ...d.connect, [kind]: v } })}
        title={tr("เปิด: ต่อกับทุกชิ้นที่เส้นตัดผ่าน ปิด: ผ่านกันโดยไม่ต่อ ปลายทั้งสองต่อเสมอ", "On: the line is joined to every member that it crosses. Off: members that cross pass each other. The two ends are always joined.")}>{tr("ต่อจุดตัด", "Join crossings")}</Check>
    </>
  );
}

/* ------------------------------------------------------------------ material, thickness and loads of slabs and walls */
function PanelOptions({ model, kind }: { model: Model; kind: PanelKind }) {
  const d = useDraw(), u = useU();
  const { t, material, isNew } = panelFor(model, d, kind), brick = kind === "wall" ? masonryFor(d) : null;
  const own = (p: { t?: number; material?: string }) => d.set({ panel: { ...d.panel, [kind]: { ...d.panel[kind], ...p } } });
  const concrete = Object.keys(model.materials).filter((k) => model.materials[k].kind === "concrete");
  const plan = kind === "wall" && d.plane.kind === "level" ? d.plane.at : null, to = plan !== null ? wallTo(model, plan, d) : null;
  const names = concrete.map((k) => <option key={k} value={k}>{kind === "wall" ? tr("คสล. ", "RC ") : ""}{model.materials[k].name || k}</option>);
  const load = (key: "sdl" | "live", type: "sdl" | "live", label: string, title: string) => {
    const c = caseOf(model, type);
    return c && <Field label={label} title={`${title} (${tr("กรณี", "load case")} ${c}). 0 = ${tr("ไม่มี", "none")}`}><NumberInput label={label} kind="areaLoad" digits={2} value={d.slabLoads[key]} onChange={(v) => d.set({ slabLoads: { ...d.slabLoads, [key]: Math.max(0, v) } })} /></Field>;
  };
  return (
    <>
      <Field label={tr("วัสดุ", "Material")} title={kind === "wall" ? tr("ผนังคอนกรีตคำนวณด้วย shell ผนังก่อเป็นน้ำหนักลงคานใต้ผนัง", "Concrete walls are analysed with shell elements. Masonry is a load on the beam under it") : tr("คอนกรีตของพื้น", "Concrete of the slab")}>
        <select aria-label={tr("วัสดุของแผ่น", "Material of the panel")} className="input !w-auto !py-1 max-w-[250px]" value={brick ? `m:${brick.key}` : material}
          onChange={(e) => { const v = e.target.value; if (v.startsWith("m:")) d.set({ masonry: v.slice(2) }); else { if (kind === "wall") d.set({ masonry: null }); own({ material: v }); } }}>
          {kind === "slab" ? names : (
            <>
              <optgroup label={tr("คอนกรีตเสริมเหล็ก: ช่วยรับแรง", "Reinforced concrete: carries load")}>{names}</optgroup>
              <optgroup label={tr("ผนังก่อ: เป็นน้ำหนักลงคานอย่างเดียว", "Masonry: a load on the beam only")}>{MASONRY.map((x) => <option key={x.key} value={`m:${x.key}`}>{tp(x.label)}</option>)}</optgroup>
            </>
          )}
        </select>
      </Field>
      {brick ? (
        <Field label={`${tr("หนัก", "Weight")} (${u.u("areaLoad")})`} title={tr("น้ำหนักต่อพื้นที่ผนัง รวมปูนฉาบ เป็นค่าทั่วไป แก้ให้ตรงกับผนังที่ใช้จริง", "Weight per area of wall, plaster included. A usual value to start with: change it to the wall that is used")}>
          <NumberInput label={tr("น้ำหนักผนัง", "Weight of the wall")} kind="areaLoad" digits={2} value={brick.kg === null ? null : brick.kg * KG} onChange={(v) => { if (v > 0) d.set({ masonryKg: { ...d.masonryKg, [brick.key]: v / KG } }); }} />
        </Field>
      ) : (
        <Field label={`${tr("หนา", "Thickness")} (${u.u("dim")})`} title={isNew ? tr("ความหนาเริ่มต้น ยังไม่ได้ออกแบบ", "A starting thickness, not designed") : tr("ความหนา", "Thickness")}>
          <NumberInput label={tr("ความหนา", "Thickness")} kind="dim" digits={2} value={t} onChange={(v) => { if (v >= 0.03 && v <= 3) own({ t: v }); }} />
          {isNew && <span className="text-[12px]">{tr("ค่าเริ่มต้น", "starting value")}</span>}
        </Field>
      )}
      {kind === "slab" && load("sdl", "sdl", `${tr("วัสดุปูผิว", "Finishes")} (${u.u("areaLoad")})`, tr("น้ำหนักวัสดุปูผิวบนพื้น", "Floor finishes put on the slab"))}
      {kind === "slab" && load("live", "live", `${tr("น้ำหนักจร", "Live load")} (${u.u("areaLoad")})`, tr("น้ำหนักจรบนพื้น", "Live load put on the slab"))}
      {plan !== null && to !== null && (
        <Field label={tr("ถึงระดับ", "To level")} title={tr("ผนังยืนระหว่างแปลนนี้กับระดับที่เลือก", "The wall stands between the plan and this level")}>
          <Pick label={tr("ปลายอีกด้านของผนัง", "Other end of the wall")} value={String(to)} options={planeLines(model).z.filter((l) => Math.abs(l.pos - plan) > TOL).map((l) => [String(l.pos), `${l.name} ${u.f("length", l.pos, 2)}`])} onChange={(v) => d.set({ other: +v })} />
        </Field>
      )}
      {kind === "wall" && !brick && (
        <Field label={tr("ฐาน", "Base")} title={tr("จุดรองรับตลอดตีนผนังที่ตั้งบนระดับล่างสุด ฐานรากใต้ผนังออกแบบที่ขั้น 4", "Support along the foot of a wall that stands on the lowest level. Its footing is designed in step 4")}>
          <Pick label={tr("ฐานรองรับ", "Support")} value={d.base} options={[["fixed", tr("ยึดแน่น", "fixed")], ["pinned", tr("หมุนได้", "pinned")], ["none", tr("ไม่ใส่", "none")]]} onChange={(v) => d.set({ base: v as typeof d.base })} />
        </Field>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ working plane */
function PlanePicker({ model }: { model: Model }) {
  const { plane, tool } = useDraw(), u = useU();
  const g = useMemo(() => planeLines(model), [model]);
  const L = u.u("length"), pos = (v: number) => `${u.f("length", v, 2)} ${L}`;
  const list = plane.kind === "level" ? g.z : plane.kind === "x" ? g.x : plane.kind === "y" ? g.y : [];
  const own = plane.kind !== "free" && !list.some((l) => Math.abs(l.pos - plane.at) <= TOL);
  return (
    <>
      <Field label={tr("วาดบน", "Draw on")} title={tr("ระนาบที่เคอร์เซอร์เคลื่อนที่", "Plane that the cursor moves on")}>
        <select aria-label={tr("ระนาบที่วาด", "Working plane")} className="input !w-[176px] !py-1" value={own ? "own" : planeKey(plane)}
          onChange={(e) => { const [k, v] = e.target.value.split(":"); setPlane(k === "free" ? { kind: "free" } : { kind: k as "level" | "x" | "y", at: +v }); }}>
          <optgroup label={tr("แปลน (ระดับพื้น)", "Floor plans")}>{g.z.map((l) => <option key={l.pos} value={`level:${l.pos}`}>{tr("แปลน", "Plan")} {l.name} {pos(l.pos)}</option>)}</optgroup>
          {tool !== "slab" && <optgroup label={tr("รูปตั้งตามแนว A, B, C", "Elevations on lines A, B, C")}>{g.y.map((l) => <option key={l.pos} value={`y:${l.pos}`}>{tr("แนว", "Line")} {l.name || "y"} (y = {pos(l.pos)})</option>)}</optgroup>}
          {tool !== "slab" && <optgroup label={tr("รูปตั้งตามแนว 1, 2, 3", "Elevations on lines 1, 2, 3")}>{g.x.map((l) => <option key={l.pos} value={`x:${l.pos}`}>{tr("แนว", "Line")} {l.name || "x"} (x = {pos(l.pos)})</option>)}</optgroup>}
          {canDrawOn(tool, { kind: "free" }) && <option value="free">{tr("3 มิติ (จับจุดต่อที่มีอยู่)", "3D (between existing joints)")}</option>}
          {own && <option value="own">{plane.kind === "level" ? tr("แปลน z", "Plan z") : `${tr("รูปตั้ง", "Elevation")} ${plane.kind}`} = {pos((plane as { at: number }).at)}</option>}
        </select>
        {plane.kind !== "free" && <NumberInput label={tr("ตำแหน่งของระนาบ", "Position of the plane")} value={plane.at} onChange={(at) => { if (Math.abs(at - plane.at) > 1e-6) setPlane({ kind: plane.kind, at }); }} />}
      </Field>
      <button type="button" className="btn !px-2" title={tr("หมุนกล้องให้ตั้งฉากกับระนาบที่วาด", "Turn the camera straight to the working plane")} onClick={() => lookAt(plane)}>{tr("มองตรง", "Face it")}</button>
    </>
  );
}

function StepPicker() {
  const { step, set } = useDraw(), u = useU();
  const list = u.sys === "IMP" ? [0.25, 0.5, 1, 2] : [0.05, 0.1, 0.25, 0.5, 1];
  const now = +u.c("length", step).toFixed(4);
  const all = !step || list.includes(now) ? list : [...list, now].sort((a, b) => a - b);
  return (
    <Field label={tr("ปัดทีละ", "Step")} title={tr("ความยาวปัดลงตัวตามค่านี้", "Lengths are rounded to this step")}>
      <Pick label={tr("ปัดความยาวทีละ", "Length step")} value={String(step ? now : 0)} options={[["0", tr("ไม่ปัด", "off")], ...all.map((v) => [String(v), `${v} ${u.u("length")}`] as [string, string])]} onChange={(v) => set({ step: u.si("length", +v) })} />
    </Field>
  );
}

/* ------------------------------------------------------------------ sketch lines to members */
function ConvertRow({ model }: { model: Model }) {
  const { picked, target, set } = useDraw();
  const commitModel = useStore((s) => s.commitModel), selectMembers = useStore((s) => s.selectMembers);
  const lines = model.sketch ?? [];
  const mine = lines.filter((l) => picked.includes(l.id));
  const steep = (l: (typeof lines)[number]) => Math.abs(l.b[2] - l.a[2]) / dist(l.a, l.b);
  const sets: [string, (typeof lines)][] = [[tr("ทั้งหมด", "All"), lines], [tr("เส้นตั้ง", "Vertical"), lines.filter((l) => steep(l) > 0.999)], [tr("เส้นนอน", "Horizontal"), lines.filter((l) => steep(l) < 0.001)], [tr("เส้นเอียง", "Inclined"), lines.filter((l) => steep(l) >= 0.001 && steep(l) <= 0.999)]];
  return (
    <>
      <span className="flex items-center gap-1.5 whitespace-nowrap text-[13px] font-semibold text-ink-100"><Icon name="sketch" />{tr("แปลงเส้นร่างเป็นชิ้นส่วน", "Turn sketch lines into members")}</span>
      <span className="whitespace-nowrap text-[12px] text-ink-400">{tr("เลือกเส้น", "Choose")}</span>
      {sets.filter(([, l], k) => !k || (l.length && l.length < lines.length)).map(([label, l]) => (
        <button key={label} type="button" className="btn !px-2" onClick={() => set({ picked: l.map((x) => x.id), msg: null })}>{label} {l.length}</button>
      ))}
      {!mine.length && <span className="whitespace-nowrap text-[12px] text-ink-400">{tr("หรือคลิกเส้นในภาพ", "or click lines in the view")}</span>}
      <Field label={tr("แปลงเป็น", "Into")}><Pick label={tr("แปลงเป็น", "Into")} value={target} options={Object.entries(KIND).map(([k, l]) => [k, tp(l)])} onChange={(v) => set({ target: v as MemberKind })} /></Field>
      <MemberOptions model={model} kind={target} />
      <button type="button" className="btn-primary !py-1" disabled={!mine.length} onClick={() => { const ids = makeMembers(mine, target); set({ picked: [] }); if (ids.length) selectMembers(ids); }}>{tr(`แปลง ${mine.length} เส้น`, `Convert ${mine.length}`)}</button>
      <button type="button" className="btn !px-2" disabled={!mine.length} title={tr("ลบเส้นร่างที่เลือก", "Delete the chosen sketch lines")} onClick={() => {
        const next: Model = JSON.parse(JSON.stringify(model));
        dropSketch(next, picked); commitModel(next); set({ picked: [], msg: null });
      }}>{tr("ลบเส้นร่าง", "Delete lines")}</button>
    </>
  );
}

/* ------------------------------------------------------------------ status line */
const SNAP: Record<string, Pair> = { node: ["จุดต่อ", "joint"], grid: ["จุดตัดกริด", "grid crossing"], end: ["ปลายเส้นร่าง", "end of a sketch line"], mid: ["กึ่งกลาง", "middle of"], cross: ["จุดตัดของชิ้นส่วน", "crossing of members"], perp: ["ตั้งฉากกับ", "square to"], member: ["บน", "on"], line: ["บนเส้นกริด", "on a grid line"] };
const TONE = { ok: "text-emerald-300", info: "text-ink-300", warn: "text-amber-300" };

const Ring = ({ color }: { color: string }) => <span className="mr-1 inline-block h-2.5 w-2.5 rounded-full border-2 align-[-1px]" style={{ borderColor: color }} />;

/** Ends of drawn members that need a look (ringed in the 3D view while a tool is on). */
function Joints({ model, loose, touch }: { model: Model } & ReturnType<typeof openJoints>) {
  const editModel = useStore((s) => s.editModel), c = useScene();
  return (
    <>
      {!!loose.length && <span className="text-ink-300" title={tr("ปลายชิ้นที่วาดแล้วไม่ได้ต่อกับอะไร ถูกต้องถ้าเป็นคานยื่น", "Ends of drawn members that nothing else is connected to: right for a cantilever")}><Ring color={c.loose} />{tr(`ปลายลอย ${loose.length} จุด`, `${loose.length} free end${loose.length > 1 ? "s" : ""}`)}</span>}
      {!!touch.length && (
        <span className="text-ink-300" title={tr("จุดต่ออยู่บนชิ้นส่วนแต่ไม่ได้เชื่อมกัน แรงจึงไม่ผ่าน", "These joints lie on a member but are not joined to it: no force passes between them")}><Ring color={c.unjoined} />{tr(`แตะแต่ไม่ต่อกัน ${new Set(touch.map((t) => t.node)).size} จุด`, `${new Set(touch.map((t) => t.node)).size} touching but not joined`)}
          <button type="button" className="ml-1 text-accent hover:underline" onClick={() => editModel((m) => { joinTouching(m); })}>{tr("ต่อให้", "Join them")}</button>
        </span>
      )}
    </>
  );
}

function Status({ model, joints }: { model: Model; joints: ReturnType<typeof openJoints> }) {
  const { tool, plane, start, hover, msg, edgeOn } = useDraw(), u = useU();
  const hint = edgeOn ? tr("มองระนาบนี้จากด้านข้างอยู่ กด “มองตรง” ก่อนวาด", "The plane is seen from the side: press Face it first")
    : tool === "column" && plane.kind === "level" ? tr("คลิกตำแหน่งเสาบนแปลน", "Click the places of the columns in the plan")
    : plane.kind === "free" ? tr("คลิกจุดต่อหรือชิ้นส่วนเดิม แล้วคลิกอีกจุด", "Click a joint or a member, then another one")
    : byCorners(tool, plane) ? (start ? tr("คลิกมุมตรงข้าม หรือพิมพ์ขนาด เช่น 4x3 แล้วกด Enter", "Click the other corner, or type a size such as 4x3 and press Enter") : tr("ลากจากมุมหนึ่งไปอีกมุม หรือคลิกทีละมุม", "Drag from corner to corner, or click both corners"))
    : tool === "wall" ? (start ? tr("คลิกปลายผนัง หรือพิมพ์ความยาวแล้วกด Enter (Esc จบ)", "Click the end of the wall, or type its length and press Enter (Esc ends)") : tr("ลากเส้นแนวผนังบนแปลน", "Drag the line of the wall in the plan"))
    : start ? tr("คลิกจุดถัดไป หรือพิมพ์ความยาวแล้วกด Enter (Esc จบเส้น)", "Click the next point, or type a length and press Enter (Esc ends the line)") : tr("คลิกจุดเริ่ม หรือกดค้างแล้วลาก", "Click the start point, or press and drag");
  const at = hover && `x ${u.f("length", hover.p[0], 2)}  y ${u.f("length", hover.p[1], 2)}  z ${u.f("length", hover.p[2], 2)}`;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-0.5 px-3 py-1.5 text-[12px]">
      <span className={edgeOn ? "text-amber-300" : "font-medium text-ink-100"}>{hint}</span>
      {at && <span className="num text-ink-400 whitespace-pre">{at}{SNAP[hover.kind] ? `  ${tp(SNAP[hover.kind])}${hover.ref ? ` ${hover.ref}` : ""}` : ""}</span>}
      {msg && <span className={TONE[msg.tone]} role="status">{msg.text}</span>}
      <Joints model={model} {...joints} />
      <span className="text-ink-500 max-[1700px]:hidden">{tr("ปุ่มกลางหมุน ปุ่มขวาเลื่อน ล้อซูม", "Middle button rotates, right button pans, wheel zooms")}</span>
    </div>
  );
}

/* ------------------------------------------------------------------ options of the tool that is on */
const TOOLS: Record<DrawTool, Pair> = {
  sketch: ["ร่างเส้น", "Sketch"], column: ["วาดเสา", "Columns"], beam: ["วาดคาน", "Beams"], brace: ["วาดค้ำยัน", "Braces"], truss: ["วาดโครงถัก", "Truss members"], slab: ["วาดพื้น", "Slabs"], wall: ["วาดผนัง", "Walls"],
};

/** Options and messages of drawing, over the 3D view. The tools themselves are in the ribbon; nothing shows while none is on. */
export function DrawBar({ model }: { model: Model }) {
  const s = useStore(), d = useDraw();
  const { tool } = d;
  useEffect(() => { resetDrawing(useStore.getState().model); }, [s.fit]);
  // undo can take a chosen sketch line away
  useEffect(() => { const ids = new Set(model.sketch?.map((l) => l.id)); if (d.picked.some((x) => !ids.has(x))) d.set({ picked: d.picked.filter((x) => ids.has(x)) }); }, [model]); // eslint-disable-line react-hooks/exhaustive-deps
  // Ctrl+Z and Ctrl+Y: the message about the last line is no longer true
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && /^[zy]$/i.test(e.key)) useDraw.setState({ start: null, typed: "", msg: null }); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const sketches = model.sketch?.length ?? 0;
  const joints = openJoints(model);
  if (!tool && !sketches && !joints.touch.length && !d.msg) return null;
  const line = "flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-1.5";
  return (
    <div className="pointer-events-none absolute left-[58px] right-2 top-2 z-20 flex">
      <div role="toolbar" aria-label={tr("ตัวเลือกการวาด", "Drawing options")}
        // a menu or a tick box that keeps the focus would take the keys meant for drawing (Esc, digits)
        onChange={(e) => { const t = e.target as unknown as HTMLInputElement; if (t.tagName === "SELECT" || t.type === "checkbox") t.blur(); }}
        className="pointer-events-auto max-w-full divide-y divide-ink-700 rounded-lg border border-ink-700 bg-ink-900/95 shadow-lg backdrop-blur">
        {tool && (
          <div className={line}>
            <span className="flex items-center gap-1.5 whitespace-nowrap text-[14px] font-semibold text-ink-100"><Icon name={tool} size={20} />{tp(TOOLS[tool])}</span>
            <PlanePicker model={model} />
            {isPanel(tool) ? <PanelOptions model={model} kind={tool} /> : tool !== "sketch" && <MemberOptions model={model} kind={kindOf(d)} />}
            <StepPicker />
            {!(tool === "column" && d.plane.kind === "level") && d.plane.kind !== "free" && !isPanel(tool) && <Check on={!!d.ortho[tool]} onChange={(v) => d.set({ ortho: { ...d.ortho, [tool]: v } })} title={tr("เส้นวิ่งตามสองแกนของระนาบ กด Shift ค้างเพื่อสลับชั่วคราว", "Lines run along the two directions of the plane; hold Shift for the opposite")}>{tr("เส้นตรงตามแกน", "Along the axes")}</Check>}
            <button type="button" className="btn flex items-center gap-1 !px-2" onClick={() => setTool(null)}><Icon name="check" size={14} />{tr("วาดเสร็จ", "Done")}</button>
          </div>
        )}
        {!tool && !!sketches && <div className={line}><ConvertRow model={model} /></div>}
        {!tool && !!joints.touch.length && <div className={`${line} text-[12px]`}><Joints model={model} loose={[]} touch={joints.touch} /></div>}
        {tool ? <Status model={model} joints={joints} />
          : d.msg && <div role="status" className={`${line} text-[12px] ${TONE[d.msg.tone]}`}>{d.msg.text}<button type="button" aria-label={tr("ปิดข้อความ", "Dismiss")} className="text-ink-500 hover:text-ink-100" onClick={() => d.set({ msg: null })}><Icon name="close" size={13} /></button></div>}
      </div>
    </div>
  );
}
