import { useEffect, useMemo, useRef, useState } from "react";
import { command, COMMANDS, runCommand, searchCommands } from "../lib/commands";
import { tp, tr } from "../lib/lang";
import { STEPS } from "../lib/steps";
import type { Model } from "../lib/types";
import { useStore, type Selection } from "../store";
import { Icon, type IconName } from "./icons";
import { Key } from "./ui";

const FIRST = ["analyze", "checkall", "wind", "seismic", "report", "drawings", "boq", "form"];
const GROUP: Record<string, [string, string]> = { ...Object.fromEntries(STEPS.map((x) => [x.id, x.label])), file: ["ไฟล์", "File"], edit: ["แก้ไข", "Edit"], view: ["มุมมอง", "View"] };

interface Hit { key: string; icon: IconName; label: string; hint?: string; side?: string; keys?: string; off?: string; run: () => void }

/** Members, nodes, slabs and walls by their number: "B12" selects beam B12. */
function parts(m: Model | null, q: string): { kind: NonNullable<Selection>["kind"]; id: string; label: string; icon: IconName }[] {
  const t = q.trim().toLowerCase();
  if (!m || !t || !/\d/.test(t)) return [];
  const all = [...m.elements.map((e) => ({ kind: "element" as const, id: e.id, label: e.label ?? "", icon: (e.type === "column" ? "column" : e.type === "brace" ? "brace" : e.type === "truss" ? "truss" : "beam") as IconName })),
    ...m.slabs.map((x) => ({ kind: "slab" as const, id: x.id, label: x.label ?? "", icon: "slab" as const })), ...(m.walls ?? []).map((x) => ({ kind: "wall" as const, id: x.id, label: x.label ?? "", icon: "wall" as const })),
    ...m.nodes.map((n) => ({ kind: "node" as const, id: n.id, label: n.grid ? `Grid ${n.grid}` : "", icon: "nodeload" as const }))];
  return all.filter((x) => x.id.toLowerCase().startsWith(t)).sort((a, b) => a.id.length - b.id.length).slice(0, 5);
}

/** Ctrl+K: every command by its Thai or English name, and every part of the model by its number. */
export function CommandSearch() {
  const s = useStore();
  const [q, setQ] = useState(""), [at, setAt] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const close = () => s.set({ searchOpen: false });
  const hits = useMemo<Hit[]>(() => {
    const cmds = q.trim() ? searchCommands(q, s).slice(0, 40) : FIRST.map(command);
    return [...parts(s.model, q).map((p): Hit => ({ key: p.kind + p.id, icon: p.icon, label: p.id, hint: p.label, side: tr("ไปที่ชิ้นนี้", "Go to it"), run: () => s.set({ selection: { kind: p.kind, id: p.id }, multi: [], view: "3d", rightOpen: true }) })),
      ...cmds.map((c): Hit => { const why = c.off?.(s); return { key: c.id, icon: c.icon, label: tp(c.label), hint: why ? tp(why) : c.hint && tp(c.hint), side: tp(GROUP[c.step]), keys: c.keys, off: why ? tp(why) : undefined, run: () => runCommand(c) }; })];
  }, [q, s.model, s.lang, s.results]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setAt(0), [q]);
  useEffect(() => { list.current?.querySelector(`[data-k="${at}"]`)?.scrollIntoView({ block: "nearest" }); }, [at]);
  const go = (h?: Hit) => { if (!h) return; close(); h.run(); };
  return (
    <div className="fixed inset-0 z-[120] flex justify-center bg-black/45 pt-[11vh]" onPointerDown={(e) => e.target === e.currentTarget && close()}>
      <div role="dialog" aria-label={tr("ค้นหาคำสั่ง", "Find a command")} className="flex h-fit max-h-[66vh] w-[600px] max-w-[94vw] flex-col overflow-hidden rounded-xl border border-ink-600 bg-ink-900 shadow-2xl">
        <div className="flex items-center gap-3 border-b border-ink-700 px-4">
          <Icon name="search" size={20} className="text-ink-400" />
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} role="combobox" aria-expanded aria-controls="command-hits" aria-label={tr("ค้นหาคำสั่ง", "Find a command")}
            placeholder={tr("พิมพ์สิ่งที่อยากทำ เช่น แรงลม ฐานราก หรือเลขชิ้นส่วน B12", "What do you want to do? Try wind, footing, or a member number")}
            className="h-12 flex-1 bg-transparent text-[15px] text-ink-100 outline-none placeholder:text-ink-500"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(at + 1, hits.length - 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(at - 1, 0)); }
              if (e.key === "Enter") { e.preventDefault(); go(hits[at]); }
              if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
            }} />
          <Key>Esc</Key>
        </div>
        <div ref={list} id="command-hits" role="listbox" className="overflow-y-auto p-1.5">
          {hits.map((h, k) => (
            <button key={h.key} type="button" role="option" aria-selected={k === at} data-k={k} onPointerMove={() => setAt(k)} onClick={() => go(h)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left ${k === at ? "bg-ink-800" : ""} ${h.off ? "opacity-60" : ""}`}>
              <Icon name={h.icon} size={22} className="text-ink-200" />
              <span className="min-w-0 flex-1"><span className="block truncate text-[14px] font-medium text-ink-100">{h.label}</span>{h.hint && <span className="block truncate text-[12px] text-ink-400">{h.hint}</span>}</span>
              {h.keys && <Key>{h.keys}</Key>}<span className="w-[92px] shrink-0 truncate text-right text-[12px] text-ink-500">{h.side}</span>
            </button>
          ))}
          {!hits.length && <div className="px-4 py-6 text-center text-[13px] text-ink-300">{tr(`ไม่พบคำสั่งที่ตรงกับ “${q}” ลองคำที่สั้นลง หรือภาษาอังกฤษ`, `Nothing matches “${q}”. Try a shorter word`)}</div>}
        </div>
        <div className="border-t border-ink-700 px-4 py-2 text-[12px] text-ink-500">{q.trim() ? tr("ลูกศรขึ้นลงเพื่อเลือก Enter เพื่อทำ", "Arrows to choose, Enter to run") : tr(`คำสั่งที่ใช้บ่อย จากทั้งหมด ${COMMANDS.length} คำสั่ง`, `Used often, out of ${COMMANDS.length} commands`)}</div>
      </div>
    </div>
  );
}
