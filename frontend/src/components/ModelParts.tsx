/** Left panel, step 1: parts of the model with what is shown, and its sections and materials. */
import { useState } from "react";
import { tr } from "../lib/lang";
import type { Section } from "../lib/types";
import { useScene, useStore, useU } from "../store";
import { elementColorKey, TYPE_LABELS, typeLabel } from "../three/Members";
import { Icon } from "./icons";
import { SectionEditor } from "./SectionEditor";
import { Field, Num } from "./tools/kit";
import { Group } from "./ui";

export function Parts() {
  const { model, hiddenTypes, set, maxLevel, exploded, isolated, selectMembers } = useStore();
  const c = useScene();
  if (!model) return null;
  const levels = Math.max(0, ...model.elements.map((e) => e.level ?? 0));
  const count = (k: string) => k === "slab" ? model.slabs.length : k === "wall" ? (model.walls?.length ?? 0) : k === "masonry" ? model.loads.filter((l) => l.wall).length : k === "footing" ? model.supports.filter((s) => !s.lateral).length :
    model.elements.filter((e) => elementColorKey(e) === k).length;
  const all: [string, string, string][] = [
    ...Object.keys(TYPE_LABELS).map((k) => [k, typeLabel(k), c.type[k]] as [string, string, string]),
    ["slab", tr("พื้น", "Slabs"), c.slab], ["wall", tr("ผนัง คสล.", "RC walls"), c.wall], ["masonry", tr("ผนังก่อ (น้ำหนัก)", "Masonry walls (loads)"), c.masonry], ["footing", tr("ฐานรากและจุดรองรับ", "Supports & footings"), c.footing]];
  const types = all.filter(([k]) => count(k) > 0);
  const hidden = types.some(([k]) => hiddenTypes[k]) || maxLevel !== null || !!isolated;
  return (
    <div className="-mt-3">
      <Group id="parts.show" icon="eye" title={tr("แสดงหรือซ่อน", "Show or hide")}>
        {types.map(([k, label, color]) => {
          const on = !hiddenTypes[k], member = k in TYPE_LABELS;
          return (
            <div key={k} className={`group flex items-center gap-2 rounded px-1 py-1 text-[12.5px] hover:bg-ink-800 ${on ? "text-ink-200" : "text-ink-500"}`}>
              <button type="button" aria-pressed={on} title={on ? tr("ซ่อน", "Hide") : tr("แสดง", "Show")} className="flex flex-1 items-center gap-2 text-left" onClick={() => set({ hiddenTypes: { ...hiddenTypes, [k]: on } })}>
                <Icon name="eye" size={16} className={on ? "text-ink-300" : "opacity-30"} />
                <span className="h-3 w-3 rounded-[3px]" style={{ background: color, opacity: on ? 1 : 0.35 }} /><span className="flex-1">{label}</span>
              </button>
              {member && on && <button type="button" className="text-[11.5px] text-accent opacity-0 hover:underline focus-visible:opacity-100 group-hover:opacity-100" onClick={() => selectMembers(model.elements.filter((e) => elementColorKey(e) === k).map((e) => e.id))}>{tr("เลือก", "select")}</button>}
              <span className="num w-8 text-right text-ink-400">{count(k)}</span>
            </div>
          );
        })}
        {hidden && <button className="btn mt-2 w-full" onClick={() => set({ isolated: null, maxLevel: null, hiddenTypes: {} })}>{tr("แสดงทุกชิ้นส่วน", "Show everything")}{isolated ? ` (${tr("แยกดูอยู่", "isolated")} ${isolated.length})` : ""}</button>}
      </Group>
      <Group id="parts.levels" icon="layers" title={tr("ดูทีละชั้น", "Level by level")}>
        <label className="block text-[12px] text-ink-300"><span className="flex justify-between"><span>{tr("แสดงถึงชั้น", "Show up to level")}</span><b className="font-medium text-ink-100">{maxLevel === null ? tr("ทุกชั้น", "All") : maxLevel}</b></span>
          <input type="range" min={1} max={Math.max(levels, 1)} value={maxLevel ?? levels} onChange={(e) => set({ maxLevel: +e.target.value >= levels ? null : +e.target.value })} className="w-full accent-sky-400" /></label>
        <label className="mt-1 block text-[12px] text-ink-300"><span className="flex justify-between"><span>{tr("แยกชั้นออกจากกัน", "Pull the levels apart")}</span><b className="font-medium text-ink-100">{exploded ? `+${exploded} m` : tr("ปิด", "Off")}</b></span>
          <input type="range" min={0} max={6} step={0.25} value={exploded} onChange={(e) => set({ exploded: +e.target.value })} className="w-full accent-sky-400" /></label>
      </Group>
      <Group id="parts.summary" icon="info" title={tr("ข้อมูลโมเดล", "About the model")}>
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[12px] [&_dd]:num [&_dd]:text-right [&_dd]:text-ink-100 [&_dt]:text-ink-400">
          <dt>{tr("ชิ้นส่วน", "Members")}</dt><dd>{model.elements.length}</dd><dt>{tr("จุดต่อ", "Nodes")}</dt><dd>{model.nodes.length}</dd>
          <dt>{tr("แผ่นพื้น", "Slab panels")}</dt><dd>{model.slabs.length}</dd><dt>{tr("จุดรองรับ", "Supports")}</dt><dd>{model.supports.length}</dd>
          <dt>{tr("กรณีน้ำหนัก", "Load cases")}</dt><dd>{model.load_cases.length}</dd><dt>{tr("ชุดรวมน้ำหนัก", "Combinations")}</dt><dd>{model.combinations.length}</dd>
        </dl>
        {!!model.notes?.length && (<>
          <div className="mb-1 mt-3 text-[12px] font-semibold text-amber-300">{tr("สมมติฐานในโมเดลนี้", "Assumptions in this model")}</div>
          <ul className="list-disc space-y-1 pl-4 text-[11.5px] leading-snug text-ink-300">{model.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </>)}
      </Group>
      <Group id="parts.node" icon="nodeload" title={tr("เพิ่มจุดต่อตามพิกัด", "Add a node by coordinates")} open={false}><AddNode /></Group>
    </div>
  );
}

function AddNode() {
  const { model, editModel, set } = useStore();
  const u = useU();
  const [c, setC] = useState({ x: 0, y: 0, z: 0 });
  if (!model) return null;
  const add = () => {
    let k = model.nodes.length + 1;
    while (model.nodes.some((n) => n.id === `N${k}`)) k++;
    const id = `N${k}`;
    const lv = model.grid?.levels ?? [];
    const level = lv.reduce((best, l, i) => (Math.abs(l.z - c.z) < Math.abs(lv[best].z - c.z) ? i : best), 0);
    editModel((m) => { m.nodes.push({ id, x: c.x, y: c.y, z: c.z, level }); });
    set({ selection: { kind: "node", id }, mode: "model" });
  };
  return (
    <div>
      <div className="grid grid-cols-3 gap-1">
        {(["x", "y", "z"] as const).map((k) => (
          <label key={k} className="text-[12px] text-ink-300">{k} ({u.u("length")})
            <input className="input num" type="number" step="any" value={+u.c("length", c[k]).toFixed(4)} onChange={(e) => setC({ ...c, [k]: u.si("length", +e.target.value) })} />
          </label>
        ))}
      </div>
      <button className="btn mt-1.5 w-full" onClick={add}>{tr("เพิ่มจุดต่อ", "Add node")}</button>
      <div className="mt-1.5 text-[11.5px] leading-snug text-ink-400">{tr("วาดชิ้นส่วนในภาพง่ายกว่า จุดต่อเกิดเองที่ปลายเส้น", "Drawing members in the view is easier: nodes are made at their ends")}</div>
    </div>
  );
}

export function Sections() {
  const { model, editModel, redesign, busy, steelBusy, selectMembers } = useStore();
  const [edit, setEdit] = useState<string | null>(null);
  const [newId, setNewId] = useState("");
  const u = useU();
  if (!model) return null;
  const steelMat = Object.keys(model.materials).find((k) => model.materials[k].kind === "steel") ?? Object.keys(model.materials)[0];
  const save = (k: string, sec: Section, rerun: boolean) => {
    editModel((m) => { m.sections[k] = sec; });
    setEdit(null);
    if (rerun) redesign();
  };
  return (
    <div className="-mt-3">
      <Group id="sections.list" icon="section" title={tr("หน้าตัดในโมเดล", "Sections")}>
        <div className="mb-2 text-[11.5px] leading-snug text-ink-400">{tr("คลิกหน้าตัดเพื่อแก้ขนาดของทุกชิ้นที่ใช้ร่วมกัน ขนาดเริ่มต้นยังไม่ได้ออกแบบ ให้โปรแกรมแนะนำขนาดได้ที่ขั้นที่ 4", "Click a section to change its shape and size for every member that uses it. The first sizes are starting values, not designed; step 4 can suggest sizes")}</div>
        {Object.entries(model.sections).map(([k, s]) => {
          const used = model.elements.filter((e) => e.section === k).length, steel = model.materials[s.material]?.kind === "steel";
          return (
            <div key={k} className="group border-t border-ink-800 first:border-t-0">
              <div className="flex items-center gap-2 py-1.5">
                <button className="flex min-w-0 flex-1 items-center gap-2 text-left" aria-expanded={edit === k} onClick={() => setEdit(edit === k ? null : k)}>
                  <Icon name={steel ? "section" : "rc"} size={20} className={edit === k ? "text-accent" : "text-ink-300"} />
                  <span className="min-w-0 leading-tight"><b className="block text-[12.5px] font-semibold text-ink-100">{k}</b><span className="block truncate text-[11.5px] text-ink-400">{s.name}</span></span>
                </button>
                {used > 0 ? <button className="shrink-0 text-[11.5px] text-accent hover:underline" title={tr("เลือกชิ้นที่ใช้หน้าตัดนี้", "Select the members that use it")} onClick={() => selectMembers(model.elements.filter((e) => e.section === k).map((e) => e.id))}>{tr(`ใช้ ${used} ชิ้น`, `${used} used`)}</button>
                  : <span className="shrink-0 text-[11.5px] text-ink-500">{tr("ไม่ได้ใช้", "not used")}</span>}
              </div>
              {edit === k && (
                <SectionEditor model={model} value={s} onCancel={() => setEdit(null)} onSave={(sec) => save(k, sec, false)}
                  onSaveRedesign={busy || steelBusy ? undefined : (sec) => save(k, sec, true)} />
              )}
            </div>
          );
        })}
      </Group>
      <Group id="sections.new" icon="plus" title={tr("เพิ่มหน้าตัดใหม่", "Add a section")} open={false}>
        <input className="input mb-1" placeholder={tr("ตั้งชื่อ เช่น COL2", "Name, e.g. COL2")} aria-label={tr("ชื่อหน้าตัด", "Section name")} value={newId} onChange={(e) => setNewId(e.target.value.trim())} />
        {newId && model.sections[newId] && <div className="text-[12px] text-red-300">{tr("ชื่อนี้ใช้แล้ว", "That name is already used")}</div>}
        {newId && !model.sections[newId] && (
          <SectionEditor key="new" model={model} value={{ shape: "I", material: steelMat, ...{ h: 0.3, bf: 0.15, tw: 0.0065, tf: 0.009 } }} saveLabel={tr("เพิ่มหน้าตัด", "Add section")}
            onSave={(sec) => { editModel((m) => { m.sections[newId] = sec; }); setNewId(""); }} />
        )}
        <div className="mt-1 text-[11.5px] leading-snug text-ink-400">{tr("ถ้าจะแก้เฉพาะบางชิ้น ให้เลือกชิ้นนั้นในภาพ แล้วเปลี่ยนขนาดที่แผงขวา", "To change only some members, select them in the view and change their size in the right panel")}</div>
      </Group>
      <Group id="sections.materials" icon="layers" title={tr("วัสดุ", "Materials")}>
        {Object.entries(model.materials).map(([k, m]) => (
          <div key={k} className="flex justify-between gap-2 border-t border-ink-800 py-1 text-[12px] first:border-t-0"><span className="text-ink-200">{m.name}</span><span className="num shrink-0 text-ink-400">E {u.f("modulus", m.E, 0)} {u.u("modulus")}</span></div>
        ))}
      </Group>
      <Group id="sections.soil" icon="foundation" title={tr("ดินใต้ฐานราก", "Soil under the footings")}>
        <Field label={`${tr("แรงแบกทานที่ยอมให้ ใส่จากผลเจาะดิน", "Allowable bearing pressure, from the soil report")} (${u.u("soil")})`}>
          <Num value={+u.c("soil", model.settings.allowable_bearing).toFixed(3)} min={0} step={u.sys === "MKS" ? 1 : 10} onChange={(v) => v && editModel((m) => { m.settings.allowable_bearing = u.si("soil", v); })} />
        </Field>
      </Group>
    </div>
  );
}
