import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { baseLevel, dist, dropSketch, joinTouching, planeLines, removeMembers, startMaterial, starter, TOL } from "../lib/draw";
import type { DrawTool, MemberKind, PanelKind, Plane } from "../lib/draw";
import { KG, MASONRY, removePanels } from "../lib/panels";
import type { Kind } from "../lib/units";
import { freeSectionId, sameSection } from "../lib/select";
import type { Model, Section } from "../lib/types";
import { byCorners, canDrawOn, caseOf, columnTo, isPanel, KIND_TH, kindOf, lookAt, makeMembers, masonryFor, panelFor, planeKey, resetDrawing, ROLES, sectionFor, setPlane, setTool, useDraw, wallTo } from "../drawStore";
import { useScene, useStore, useU } from "../store";
import { openJoints } from "../three/DrawLayer";
import { SectionEditor } from "./SectionEditor";

/* ------------------------------------------------------------------ small parts */
const ICON: Record<string, string> = {
  select: "M5 3l13 8-6 1.2L9 18z",
  sketch: "M4 19l3-1L18 7l-2-2L5 16zM14 21h6",
  column: "M9 3h6M9 21h6M10.5 3v18M13.5 3v18",
  beam: "M3 9v6M21 9v6M3 10.5h18M3 13.5h18",
  brace: "M5 20L19 4M5 4v16h14",
  truss: "M2 18h20L12 6zM12 6v12M7 12l5 6 5-6",
  slab: "M2 13l9-6 11 4-9 7zM2 13v3l11 5v-3M13 21l9-7v-3",
  wall: "M3 5h18v14H3zM3 12h18M9 5v7M15 12v7",
  undo: "M9 7L4 12l5 5M4 12h10a6 6 0 0 1 6 6",
  redo: "M15 7l5 5-5 5M20 12H10a6 6 0 0 0-6 6",
  del: "M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13",
};
const Icon = ({ name }: { name: string }) => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={ICON[name]} /></svg>
);

function ToolButton({ icon, label, title, on, disabled, onClick }: { icon: string; label?: string; title: string; on?: boolean; disabled?: boolean; onClick: () => void }) {
  return (
    <button type="button" title={title} aria-label={title} aria-pressed={on} disabled={disabled} onClick={onClick}
      className={`flex items-center gap-1 rounded px-2 max-[1359px]:px-1 py-1 text-xs whitespace-nowrap transition-colors disabled:opacity-35 ${on ? "bg-accent text-ink-950 font-semibold" : "text-ink-200 hover:bg-ink-700"}`}>
      <Icon name={icon} />{label}
    </button>
  );
}

const Field = ({ label, title, children }: { label: string; title?: string; children: ReactNode }) => (
  <label className="flex items-center gap-1 text-[11px] text-ink-400 whitespace-nowrap" title={title}>{label}{children}</label>
);
const Pick = ({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: [string, string][]; label: string }) => (
  <select aria-label={label} className="input !w-auto !py-1" value={value} onChange={(e) => onChange(e.target.value)}>
    {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
  </select>
);
const Check = ({ on, onChange, children, title }: { on: boolean; onChange: (v: boolean) => void; children: ReactNode; title: string }) => (
  <label title={title} className="flex items-center gap-1 text-[11px] text-ink-300 whitespace-nowrap cursor-pointer">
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
  const groups: [string, string[]][] = [["คอนกรีต", Object.keys(model.sections).filter((k) => !steel(model.sections[k]))], ["เหล็ก", Object.keys(model.sections).filter((k) => steel(model.sections[k]))]];
  return (
    <div ref={box} className="relative">
      <button type="button" aria-expanded={open} title="Material and size of the new members" onClick={() => { setOpen(!open); setDraft(null); }}
        className="flex items-center gap-1.5 rounded border border-accent/60 bg-accent/10 px-2 py-1 text-xs text-ink-200 hover:bg-accent/20 max-w-[340px] whitespace-nowrap">
        <span className="text-ink-400 text-[11px]">วัสดุ/ขนาด</span>
        <b className="truncate">{sec ? sec.name ?? id : "เลือก"}</b>{isNew && <span className="text-ink-400 text-[11px]" title="The model has no such member yet: a starting size, not designed">ค่าเริ่มต้น</span>}<span className="text-ink-400">▾</span>
      </button>
      {open && (
        <div className="absolute left-0 top-full mt-1 z-30 w-[290px] max-h-[56vh] overflow-y-auto rounded-md border border-ink-700 bg-ink-900 p-2 shadow-xl">
          {!draft && groups.map(([label, ids]) => (
            <div key={label} className="mb-1.5">
              <div className="flex items-center justify-between mb-0.5">
                <span className="panel-title">{label}</span>
                <button type="button" className="text-[11px] text-accent hover:underline" onClick={() => setDraft(label === "เหล็ก" ? starter(model, d.role[kind]) : newConcrete(model))}>+ ขนาดใหม่</button>
              </div>
              {ids.map((k) => (
                <button key={k} type="button" onClick={() => choose(k)}
                  className={`flex w-full justify-between gap-2 rounded px-1.5 py-1 text-left text-xs ${k === id ? "bg-accent/20 text-accent" : "text-ink-200 hover:bg-ink-800"}`}>
                  <span className="truncate">{model.sections[k].name ?? k}</span><span className="text-ink-400 shrink-0">{k}</span>
                </button>
              ))}
              {!ids.length && <div className="text-[11px] text-ink-400 px-1.5">ยังไม่มี</div>}
            </div>
          ))}
          {draft && <SectionEditor model={model} value={draft} saveLabel="ใช้ขนาดนี้" onSave={save} onCancel={() => setDraft(null)} />}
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
      {roles && <Field label="ชนิด"><Pick label="ชนิดของชิ้นส่วน" value={role} options={roles} onChange={(v) => d.set({ role: { ...d.role, [kind]: v } })} /></Field>}
      {kind === "beam" && (
        <Field label="ปลาย" title="Rigid: moment connection. Hinged: simply supported, no moment at the ends">
          <Pick label="ปลายคาน" value={d.pinned[role] ? "pin" : "rigid"} options={[["rigid", "ยึดแน่น"], ["pin", "ข้อหมุน"]]} onChange={(v) => d.set({ pinned: { ...d.pinned, [role]: v === "pin" } })} />
        </Field>
      )}
      {plan !== null && to !== null && (
        <Field label="ถึงระดับ" title="The column stands between the plan and this level">
          <Pick label="ปลายอีกด้านของเสา" value={String(to)} options={levels.filter((l) => Math.abs(l.pos - plan) > TOL).map((l) => [String(l.pos), `${l.name} ${u.f("length", l.pos, 2)}`])} onChange={(v) => d.set({ other: +v })} />
        </Field>
      )}
      {atBase && (
        <Field label="ฐาน" title="Support put under a column that reaches the lowest level, with a footing of a starting size">
          <Pick label="ฐานรองรับ" value={d.base} options={[["fixed", "ยึดแน่น"], ["pinned", "หมุนได้"], ["none", "ไม่ใส่"]]} onChange={(v) => d.set({ base: v as typeof d.base })} />
        </Field>
      )}
      <Check on={d.connect[kind]} onChange={(v) => d.set({ connect: { ...d.connect, [kind]: v } })}
        title="On: the line is joined to every member that it crosses. Off: members that cross pass each other. The two ends are always joined.">ต่อจุดตัด</Check>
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
  const names = concrete.map((k) => <option key={k} value={k}>{kind === "wall" ? "คสล. " : ""}{model.materials[k].name || k}</option>);
  const load = (key: "sdl" | "live", type: "sdl" | "live", label: string, title: string) => {
    const c = caseOf(model, type);
    return c && <Field label={label} title={`${title} (load case ${c}). 0 = none`}><NumberInput label={label} kind="areaLoad" digits={2} value={d.slabLoads[key]} onChange={(v) => d.set({ slabLoads: { ...d.slabLoads, [key]: Math.max(0, v) } })} /></Field>;
  };
  return (
    <>
      <Field label="วัสดุ" title={kind === "wall" ? "Concrete walls are analysed with shell elements. Masonry is a load on the beam under it" : "Concrete of the slab"}>
        <select aria-label="วัสดุของแผ่น" className="input !w-auto !py-1 max-w-[250px]" value={brick ? `m:${brick.key}` : material}
          onChange={(e) => { const v = e.target.value; if (v.startsWith("m:")) d.set({ masonry: v.slice(2) }); else { if (kind === "wall") d.set({ masonry: null }); own({ material: v }); } }}>
          {kind === "slab" ? names : (
            <>
              <optgroup label="คอนกรีตเสริมเหล็ก: ช่วยรับแรง">{names}</optgroup>
              <optgroup label="ผนังก่อ: เป็นน้ำหนักลงคานอย่างเดียว">{MASONRY.map((x) => <option key={x.key} value={`m:${x.key}`}>{x.label}</option>)}</optgroup>
            </>
          )}
        </select>
      </Field>
      {brick ? (
        <Field label={`หนัก (${u.u("areaLoad")})`} title="Weight per area of wall, plaster included. A usual value to start with: change it to the wall that is used">
          <NumberInput label="น้ำหนักผนัง" kind="areaLoad" digits={2} value={brick.kg === null ? null : brick.kg * KG} onChange={(v) => { if (v > 0) d.set({ masonryKg: { ...d.masonryKg, [brick.key]: v / KG } }); }} />
        </Field>
      ) : (
        <Field label={`หนา (${u.u("dim")})`} title={isNew ? "A starting thickness, not designed" : "Thickness"}>
          <NumberInput label="ความหนา" kind="dim" digits={2} value={t} onChange={(v) => { if (v >= 0.03 && v <= 3) own({ t: v }); }} />
          {isNew && <span>ค่าเริ่มต้น</span>}
        </Field>
      )}
      {kind === "slab" && load("sdl", "sdl", `วัสดุปูผิว (${u.u("areaLoad")})`, "Floor finishes put on the slab")}
      {kind === "slab" && load("live", "live", `น้ำหนักจร (${u.u("areaLoad")})`, "Live load put on the slab")}
      {plan !== null && to !== null && (
        <Field label="ถึงระดับ" title="The wall stands between the plan and this level">
          <Pick label="ปลายอีกด้านของผนัง" value={String(to)} options={planeLines(model).z.filter((l) => Math.abs(l.pos - plan) > TOL).map((l) => [String(l.pos), `${l.name} ${u.f("length", l.pos, 2)}`])} onChange={(v) => d.set({ other: +v })} />
        </Field>
      )}
      {kind === "wall" && !brick && (
        <Field label="ฐาน" title="Support along the foot of a wall that stands on the lowest level. Its footing is designed in Analyze, RC reinforcement and details">
          <Pick label="ฐานรองรับ" value={d.base} options={[["fixed", "ยึดแน่น"], ["pinned", "หมุนได้"], ["none", "ไม่ใส่"]]} onChange={(v) => d.set({ base: v as typeof d.base })} />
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
      <Field label="ระนาบ" title="Plane that the cursor moves on">
        <select aria-label="ระนาบที่วาด" className="input !w-[168px] !py-1" value={own ? "own" : planeKey(plane)}
          onChange={(e) => { const [k, v] = e.target.value.split(":"); setPlane(k === "free" ? { kind: "free" } : { kind: k as "level" | "x" | "y", at: +v }); }}>
          <optgroup label="แปลน (ระดับพื้น)">{g.z.map((l) => <option key={l.pos} value={`level:${l.pos}`}>แปลน {l.name} {pos(l.pos)}</option>)}</optgroup>
          {tool !== "slab" && <optgroup label="รูปตั้งตามแนว A, B, C">{g.y.map((l) => <option key={l.pos} value={`y:${l.pos}`}>แนว {l.name || "y"} (y = {pos(l.pos)})</option>)}</optgroup>}
          {tool !== "slab" && <optgroup label="รูปตั้งตามแนว 1, 2, 3">{g.x.map((l) => <option key={l.pos} value={`x:${l.pos}`}>แนว {l.name || "x"} (x = {pos(l.pos)})</option>)}</optgroup>}
          {canDrawOn(tool, { kind: "free" }) && <option value="free">3 มิติ (จับจุดต่อที่มีอยู่)</option>}
          {own && <option value="own">{plane.kind === "level" ? "แปลน z" : `รูปตั้ง ${plane.kind}`} = {pos((plane as { at: number }).at)}</option>}
        </select>
        {plane.kind !== "free" && <NumberInput label="ตำแหน่งของระนาบ" value={plane.at} onChange={(at) => { if (Math.abs(at - plane.at) > 1e-6) setPlane({ kind: plane.kind, at }); }} />}
      </Field>
      <button type="button" className="btn !px-2" title="Turn the camera straight to the working plane" onClick={() => lookAt(plane)}>มองตรง</button>
    </>
  );
}

function StepPicker() {
  const { step, set } = useDraw(), u = useU();
  const list = u.sys === "IMP" ? [0.25, 0.5, 1, 2] : [0.05, 0.1, 0.25, 0.5, 1];
  const now = +u.c("length", step).toFixed(4);
  const all = !step || list.includes(now) ? list : [...list, now].sort((a, b) => a - b);
  return (
    <Field label="จังหวะ" title="Lengths are rounded to this step">
      <Pick label="จังหวะความยาว" value={String(step ? now : 0)} options={[["0", "ไม่ล็อก"], ...all.map((v) => [String(v), `${v} ${u.u("length")}`] as [string, string])]} onChange={(v) => set({ step: u.si("length", +v) })} />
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
  const sets: [string, (typeof lines)][] = [["ทั้งหมด", lines], ["เส้นตั้ง", lines.filter((l) => steep(l) > 0.999)], ["เส้นนอน", lines.filter((l) => steep(l) < 0.001)], ["เส้นเอียง", lines.filter((l) => steep(l) >= 0.001 && steep(l) <= 0.999)]];
  return (
    <>
      <span className="text-[11px] text-ink-400 whitespace-nowrap">เลือกเส้นร่าง</span>
      {sets.filter(([, l], k) => !k || (l.length && l.length < lines.length)).map(([label, l]) => (
        <button key={label} type="button" className="btn !px-2" onClick={() => set({ picked: l.map((x) => x.id), msg: null })}>{label} {l.length}</button>
      ))}
      {!mine.length && <span className="text-[11px] text-ink-400 whitespace-nowrap">หรือคลิกเส้นในภาพ</span>}
      <Field label="แปลงเป็น"><Pick label="แปลงเป็น" value={target} options={Object.entries(KIND_TH) as [string, string][]} onChange={(v) => set({ target: v as MemberKind })} /></Field>
      <MemberOptions model={model} kind={target} />
      <button type="button" className="btn-primary !py-1" disabled={!mine.length} onClick={() => { const ids = makeMembers(mine, target); set({ picked: [] }); if (ids.length) selectMembers(ids); }}>แปลง {mine.length} เส้น</button>
      <button type="button" className="btn !px-2" disabled={!mine.length} title="Delete the chosen sketch lines" onClick={() => {
        const next: Model = JSON.parse(JSON.stringify(model));
        dropSketch(next, picked); commitModel(next); set({ picked: [], msg: null });
      }}>ลบเส้นร่าง</button>
    </>
  );
}

/* ------------------------------------------------------------------ status line */
const SNAP_TH: Record<string, string> = { node: "จุดต่อ", grid: "จุดตัดกริด", end: "ปลายเส้นร่าง", mid: "กึ่งกลาง", cross: "จุดตัดของชิ้นส่วน", perp: "ตั้งฉากกับ", member: "บน", line: "บนเส้นกริด", step: "", free: "" };
const TONE = { ok: "text-emerald-300", info: "text-ink-300", warn: "text-amber-300" };

const Ring = ({ color }: { color: string }) => <span className="mr-1 inline-block h-2.5 w-2.5 rounded-full border-2 align-[-1px]" style={{ borderColor: color }} />;

/** Ends of drawn members that need a look (ringed in the 3D view while a tool is on). */
function Joints({ model, loose, touch }: { model: Model } & ReturnType<typeof openJoints>) {
  const editModel = useStore((s) => s.editModel), c = useScene();
  return (
    <>
      {!!loose.length && <span className="text-ink-300" title="Ends of drawn members that nothing else is connected to: right for a cantilever"><Ring color={c.loose} />ปลายลอย {loose.length} จุด</span>}
      {!!touch.length && (
        <span className="text-ink-300" title="These joints lie on a member but are not joined to it: no force passes between them"><Ring color={c.unjoined} />แตะแต่ไม่ต่อกัน {new Set(touch.map((t) => t.node)).size} จุด
          <button type="button" className="ml-1 text-accent hover:underline" onClick={() => editModel((m) => { joinTouching(m); })}>ต่อให้</button>
        </span>
      )}
    </>
  );
}

function Status({ model, joints }: { model: Model; joints: ReturnType<typeof openJoints> }) {
  const { tool, plane, start, hover, msg, edgeOn } = useDraw(), u = useU();
  const hint = edgeOn ? "มองระนาบนี้จากด้านข้างอยู่ กด “มองตรง” ก่อนวาด"
    : tool === "column" && plane.kind === "level" ? "คลิกตำแหน่งเสาบนแปลน"
    : plane.kind === "free" ? "คลิกจุดต่อหรือชิ้นส่วนเดิม แล้วคลิกอีกจุด"
    : byCorners(tool, plane) ? (start ? "คลิกมุมตรงข้าม หรือพิมพ์ขนาด เช่น 4x3 แล้วกด Enter" : "ลากจากมุมหนึ่งไปอีกมุม หรือคลิกทีละมุม")
    : tool === "wall" ? (start ? "คลิกปลายผนัง หรือพิมพ์ความยาวแล้วกด Enter · Esc จบ" : "ลากเส้นแนวผนังบนแปลน")
    : start ? "คลิกจุดถัดไป หรือพิมพ์ความยาวแล้วกด Enter · Esc จบเส้น" : "คลิกจุดเริ่ม หรือกดค้างแล้วลาก";
  const at = hover && `x ${u.f("length", hover.p[0], 2)}  y ${u.f("length", hover.p[1], 2)}  z ${u.f("length", hover.p[2], 2)}`;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 border-t border-ink-700 px-2 py-1 text-[11px]">
      <span className={edgeOn ? "text-amber-300" : "text-ink-300"}>{hint}</span>
      {at && <span className="num text-ink-400 whitespace-pre">{at}{hover.kind in SNAP_TH && SNAP_TH[hover.kind] ? `  ${SNAP_TH[hover.kind]}${hover.ref ? ` ${hover.ref}` : ""}` : ""}</span>}
      {msg && <span className={TONE[msg.tone]} role="status">{msg.text}</span>}
      <Joints model={model} {...joints} />
    </div>
  );
}

/* ------------------------------------------------------------------ toolbar */
const TOOLS: [DrawTool, string, string][] = [
  ["sketch", "เส้นร่าง", "Sketch: draw lines first, choose the material later"],
  ["column", "เสา", "Draw columns"], ["beam", "คาน", "Draw beams"], ["brace", "ค้ำยัน", "Draw braces (axial force only)"], ["truss", "โครงถัก", "Draw truss members (axial force only)"],
  ["slab", "พื้น", "Draw slabs: drag a rectangle"], ["wall", "ผนัง", "Draw walls: a line in a floor plan, a rectangle in an elevation"],
];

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
  const chosen = new Set([...(s.selection?.kind === "element" ? [s.selection.id] : []), ...s.multi].filter((x) => model.elements.some((e) => e.id === x)));
  const panel = (s.selection?.kind === "slab" || s.selection?.kind === "wall") && [...model.slabs, ...(model.walls ?? [])].some((p) => p.id === s.selection!.id) ? s.selection.id : null;
  const remove = () => { s.editModel((m) => { if (panel) removePanels(m, [panel]); else removeMembers(m, chosen); }); s.set({ selection: null, multi: [] }); };
  const sketches = model.sketch?.length ?? 0;
  const joints = openJoints(model);
  return (
    <div className="absolute z-20 left-[104px] right-2 top-[46px] flex justify-center pointer-events-none">
      <div role="toolbar" aria-label="เครื่องมือวาด"
        // a menu or a tick box that keeps the focus would take the keys meant for drawing (Esc, digits)
        onChange={(e) => { const t = e.target as unknown as HTMLInputElement; if (t.tagName === "SELECT" || t.type === "checkbox") t.blur(); }}
        className="pointer-events-auto max-w-full rounded-md border border-ink-700 bg-ink-900/95 shadow-lg backdrop-blur">
        <div className="flex flex-wrap items-center gap-0.5 p-1">
          <ToolButton icon="select" label="เลือก" title="Select members (Esc)" on={!tool} onClick={() => setTool(null)} />
          <span className="mx-0.5 h-5 w-px bg-ink-700" />
          {TOOLS.map(([k, label, title]) => <ToolButton key={k} icon={k} label={label} title={title} on={tool === k} onClick={() => setTool(tool === k ? null : k)} />)}
          <span className="mx-0.5 h-5 w-px bg-ink-700" />
          <ToolButton icon="undo" title="Undo (Ctrl+Z)" disabled={!s.history.length} onClick={() => { d.set({ start: null, msg: null }); s.undo(); }} />
          <ToolButton icon="redo" title="Redo (Ctrl+Y)" disabled={!s.future.length} onClick={() => { d.set({ start: null, msg: null }); s.redo(); }} />
          <ToolButton icon="del" label={panel ? `ลบ ${panel}` : chosen.size ? `ลบ ${chosen.size}` : undefined} title="Delete what is selected (Del)" disabled={!panel && !chosen.size} onClick={remove} />
          {tool && <span className="ml-auto pl-2 pr-1.5 text-[11px] text-ink-400 whitespace-nowrap max-[1599px]:hidden" title="Middle mouse button, or Alt + drag: rotate. Right button: pan. Wheel: zoom. Shift: straight lines on/off">ปุ่มกลาง/Alt หมุน · ขวา เลื่อน · ล้อ ซูม</span>}
        </div>
        {tool && (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-ink-700 px-2 py-1.5">
            <PlanePicker model={model} />
            <StepPicker />
            {!(tool === "column" && d.plane.kind === "level") && d.plane.kind !== "free" && !isPanel(tool) && <Check on={!!d.ortho[tool]} onChange={(v) => d.set({ ortho: { ...d.ortho, [tool]: v } })} title="Lines run along the two directions of the plane; hold Shift for the opposite">เส้นตรงแนวแกน</Check>}
            {isPanel(tool) ? <PanelOptions model={model} kind={tool} /> : tool !== "sketch" && <MemberOptions model={model} kind={kindOf(d)} />}
          </div>
        )}
        {!tool && !!sketches && <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-ink-700 px-2 py-1.5"><ConvertRow model={model} /></div>}
        {!tool && !!joints.touch.length && <div className="border-t border-ink-700 px-2 py-1 text-[11px]"><Joints model={model} loose={[]} touch={joints.touch} /></div>}
        {tool ? <Status model={model} joints={joints} />
          : d.msg ? <div role="status" className={`border-t border-ink-700 px-2 py-1 text-[11px] ${TONE[d.msg.tone]}`}>{d.msg.text}</div>
          : !model.elements.length && !sketches && <div className="border-t border-ink-700 px-2 py-1 text-[11px] text-ink-300">โมเดลนี้ยังว่างอยู่ เลือก “เสา” หรือ “คาน” แล้ววาดบนเส้นกริดได้เลย</div>}
      </div>
    </div>
  );
}
