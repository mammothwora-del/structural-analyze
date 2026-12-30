import { useDraw } from "../drawStore";
import { command, runCommand, type Command } from "../lib/commands";
import { tp, tr } from "../lib/lang";
import { nextAction, type Step } from "../lib/steps";
import { useStore } from "../store";
import { Icon } from "./icons";
import { Key, Spinner, Tip } from "./ui";

/** Buttons of each step (ids of lib/commands.ts), in groups. */
const RIBBON: Record<Step, string[][]> = {
  model: [["new", "dxf"], ["select", "boxselect"], ["draw-column", "draw-beam", "draw-slab", "draw-wall", "draw-brace", "draw-truss", "draw-sketch"], ["delete"]],
  loads: [["loads", "addload"], ["wind", "seismic", "crane", "solar"], ["table-cases", "table-combos"]],
  results: [["loadpath", "deformation", "forces", "stress", "reactions", "stability"], ["dashboard", "table-members", "table-reactions", "table-warnings"]],
  design: [["design-steel", "design-rc", "design-defl"], ["rebar-footings", "rebar-slabs", "rebar-stairs", "rebar-walls", "rebar-wall_footings", "rebar-ductile"], ["connections", "typical"], ["purlin", "retaining"]],
  docs: [["report", "drawings", "boq", "barlist", "columnloads"], ["png", "csv", "json"], ["save", "table-log"]],
};
const SHORT: Record<string, [string, string]> = {
  "design-rc": ["คาน เสา", "Beam, column"], "rebar-slabs": ["พื้น", "Slabs"], "rebar-walls": ["ผนัง", "Walls"], "rebar-wall_footings": ["ฐานใต้ผนัง", "Wall base"], connections: ["จุดต่อ เสาเข็ม", "Connections"],
  "table-cases": ["กรณีน้ำหนัก", "Cases"], "table-members": ["ตารางแรง", "Forces table"], "table-reactions": ["ตารางที่ฐาน", "Base table"], purlin: ["แปตัวซี", "Purlins"], retaining: ["กำแพงกันดิน", "Retaining"],
  drawings: ["แบบ A3", "Drawings"], boq: ["ราคา BOQ", "BOQ"], barlist: ["รายการตัดเหล็ก", "Bar cut list"], columnloads: ["น้ำหนักลงฐาน", "Base loads"], "table-log": ["บันทึกคำนวณ", "Log"], csv: ["ผล CSV", "CSV"], report: ["รายการคำนวณ", "Report"], typical: ["แบบขยาย", "Details"],
};

function Tool({ c }: { c: Command }) {
  const s = useStore();
  useDraw((d) => d.tool);                                   // which drawing tool is on
  const why = c.off?.(s), on = !why && c.on?.(s);
  return (
    <Tip title={tp(c.label)} text={<>{c.hint && tp(c.hint)}{why && <span className="mt-1 block text-amber-300">{tp(why)}</span>}</>} keys={c.keys}>
      <button type="button" aria-pressed={!!on} aria-disabled={!!why} aria-label={tp(c.label)} onClick={() => runCommand(c)}
        className={`flex h-[54px] min-w-[56px] flex-col items-center justify-center gap-[3px] rounded-md px-1.5 text-[12px] leading-none transition-colors ${on ? "bg-accent font-semibold text-ink-950" : why ? "text-ink-500" : "text-ink-200 hover:bg-ink-700"}`}>
        <Icon name={c.icon} size={24} weight={1.5} mono={!!why} /><span className="whitespace-nowrap leading-[1.25]">{tp(SHORT[c.id] ?? c.short ?? c.label)}</span>
      </button>
    </Tip>
  );
}

/** The two runs that every step leads to; the one that is due is filled. */
function Run({ id, next, busy, label }: { id: "analyze" | "checkall"; next: boolean; busy: boolean; label: string }) {
  const s = useStore(), c = command(id), why = busy ? null : c.off?.(s);
  return (
    <Tip title={tp(c.label)} text={why ? tp(why) : tp(c.hint!)} keys={c.keys}>
      <button type="button" disabled={busy} aria-disabled={!!why} onClick={() => runCommand(c)}
        className={`flex h-[40px] items-center gap-2 rounded-lg px-3 text-[13.5px] font-semibold whitespace-nowrap transition-[filter,background-color] ${why ? "border border-ink-700 text-ink-500" : next ? "bg-accent text-ink-950 hover:brightness-110" : "border border-ink-600 bg-ink-900 text-ink-100 hover:bg-ink-700"}`}>
        {busy ? <Spinner size={16} /> : <Icon name={c.icon} size={19} mono={next} />}{busy ? label : tp(c.label)}
        <span className="max-[1439px]:hidden">{next && !why ? <span className="text-[11px] font-medium opacity-70">{c.keys}</span> : <Key>{c.keys}</Key>}</span>
      </button>
    </Tip>
  );
}

export function Ribbon() {
  const s = useStore();
  const next = nextAction(s);
  return (
    <div className="flex h-[64px] shrink-0 items-center border-b border-ink-700 bg-ink-800 px-2">
      <div role="toolbar" aria-label={tr("เครื่องมือของขั้นตอนนี้", "Tools of this step")} className="flex min-w-0 flex-1 items-center overflow-x-auto [scrollbar-width:none]">
        {RIBBON[s.step].map((ids, k) => (
          <div key={k} className="flex items-center gap-0.5">
            {k > 0 && <span className="mx-1.5 h-9 w-px bg-ink-700" />}
            {ids.map((id) => <Tool key={id} c={command(id)} />)}
          </div>
        ))}
      </div>
      <div className="flex shrink-0 items-center gap-2 border-l border-ink-700 pl-3 ml-2">
        <Run id="analyze" next={next === "analyze"} busy={s.busy} label={tr("กำลังคำนวณ", "Solving")} />
        <Run id="checkall" next={next === "check"} busy={s.checkBusy} label={tr("กำลังตรวจ", "Checking")} />
      </div>
    </div>
  );
}
