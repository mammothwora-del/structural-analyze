/** Small parts that every panel uses: tooltips, folding groups, switches, panel heads, messages. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { tr } from "../lib/lang";
import { useStore } from "../store";
import { Icon, type IconName } from "./icons";

const recall = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const keep = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } };

/** Explanation that opens after a short stay of the pointer, or at once when the keyboard lands on the button. */
export function Tip({ title, text, keys, side = "bottom", children, className = "" }: { title: ReactNode; text?: ReactNode; keys?: string; side?: "bottom" | "right" | "top" | "left"; children: ReactNode; className?: string }) {
  const at = useRef<HTMLSpanElement>(null), timer = useRef<ReturnType<typeof setTimeout>>();
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const show = (wait: number) => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const r = at.current?.getBoundingClientRect();
      if (!r) return;
      const W = 250;
      const x = side === "right" ? r.right + 8 : side === "left" ? r.left - 8 : Math.min(Math.max(r.left + r.width / 2, W / 2 + 6), window.innerWidth - W / 2 - 6);
      setPos({ x, y: side === "bottom" ? r.bottom + 7 : side === "top" ? r.top - 7 : r.top + r.height / 2 });
    }, wait);
  };
  const hide = () => { clearTimeout(timer.current); setPos(null); };
  useEffect(() => () => clearTimeout(timer.current), []);
  const shift = { bottom: "translate(-50%, 0)", top: "translate(-50%, -100%)", right: "translate(0, -50%)", left: "translate(-100%, -50%)" }[side];
  return (
    <span ref={at} className={`inline-flex ${className}`} onPointerEnter={(e) => e.pointerType !== "touch" && show(380)} onPointerLeave={hide} onPointerDown={hide}
      onFocus={(e) => (e.target as HTMLElement).matches?.(":focus-visible") && show(0)} onBlur={hide}>
      {children}
      {pos && createPortal(
        <span role="tooltip" className="pointer-events-none fixed z-[200] w-max max-w-[250px] rounded-md border border-ink-600 bg-ink-850 px-2.5 py-1.5 text-[12px] leading-snug text-ink-300 shadow-xl" style={{ left: pos.x, top: pos.y, transform: shift }}>
          <span className="flex items-baseline justify-between gap-3 font-semibold text-ink-100">{title}{keys && <Key>{keys}</Key>}</span>
          {text && <span className="mt-0.5 block whitespace-normal">{text}</span>}
        </span>, document.fullscreenElement ?? document.body)}
    </span>
  );
}

export const Key = ({ children }: { children: ReactNode }) => <kbd className="rounded border border-ink-600 bg-ink-800 px-1 text-[11px] font-medium leading-[16px] text-ink-300 whitespace-nowrap font-sans">{children}</kbd>;

/** Folding part of a panel; whether it is open is remembered in this browser. `sum` is shown while it is closed. */
export function Group({ id, icon, title, sum, tag, open: first = true, children, className = "" }: { id: string; icon?: IconName; title: ReactNode; sum?: ReactNode; tag?: ReactNode; open?: boolean; children: ReactNode; className?: string }) {
  const [open, setOpen] = useState(() => { const v = recall(`fold.${id}`); return v === null ? first : v === "1"; });
  const at = useRef<HTMLElement>(null), focus = useStore((s) => s.focus), seen = useRef(focus.n);
  useEffect(() => {
    if (focus.id !== id || focus.n === seen.current) return;
    seen.current = focus.n;
    setOpen(true);
    setTimeout(() => at.current?.scrollIntoView({ block: "start", behavior: "smooth" }), 30);
  }, [focus, id]);
  return (
    <section ref={at} className={`border-t border-ink-800 ${className}`}>
      <button type="button" aria-expanded={open} onClick={() => { keep(`fold.${id}`, open ? "0" : "1"); setOpen(!open); }}
        className="group flex w-full items-center gap-2 py-2 text-left">
        {icon && <Icon name={icon} size={17} className="text-ink-300" />}
        <span className="text-[13px] font-semibold text-ink-200 whitespace-nowrap">{title}</span>
        {tag}
        <span className="min-w-0 flex-1 truncate text-right text-[12px] text-ink-400">{!open && sum}</span>
        <Icon name="down" size={14} className={`text-ink-500 transition-transform group-hover:text-ink-200 ${open ? "" : "-rotate-90"}`} />
      </button>
      {open && <div className="pb-3">{children}</div>}
    </section>
  );
}

export function Switch({ on, onChange, children, title }: { on: boolean; onChange: (v: boolean) => void; children: ReactNode; title?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} title={title} onClick={() => onChange(!on)} className="flex w-full items-center gap-2 rounded px-1.5 py-1 text-left text-[12.5px] text-ink-200 hover:bg-ink-800">
      <span className="flex flex-1 items-center gap-2">{children}</span>
      <span className={`relative h-[16px] w-[28px] shrink-0 rounded-full transition-colors ${on ? "bg-accent" : "bg-ink-600"}`}><span className={`absolute top-[2px] h-[12px] w-[12px] rounded-full bg-white transition-[left] ${on ? "left-[14px]" : "left-[2px]"}`} /></span>
    </button>
  );
}

export function Segments<T extends string>({ value, options, onChange, label, small }: { value: T; options: readonly (readonly [T, ReactNode, string?])[]; onChange: (v: T) => void; label: string; small?: boolean }) {
  return (
    <div role="group" aria-label={label} className="flex rounded-md bg-ink-800 p-0.5">
      {options.map(([k, l, hint]) => (
        <button key={k} type="button" title={hint} aria-pressed={value === k} onClick={() => onChange(k)}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-[5px] ${small ? "px-1.5 py-0.5 text-[12px]" : "px-2 py-1 text-[12.5px]"} whitespace-nowrap transition-colors ${value === k ? "bg-accent text-ink-950 font-semibold" : "text-ink-300 hover:text-ink-100"}`}>{l}</button>
      ))}
    </div>
  );
}

/** Head of a side panel: what the panel is for, with the button that folds it away. */
export function PanelHead({ icon, title, side, children }: { icon: IconName; title: ReactNode; side: "left" | "right"; children?: ReactNode }) {
  const set = useStore((s) => s.set);
  return (
    <div className="flex h-10 shrink-0 items-center gap-2 border-b border-ink-800 px-3">
      <Icon name={icon} size={18} className="text-ink-300" />
      <div className="min-w-0 flex-1 truncate text-[13.5px] font-semibold text-ink-100">{title}</div>
      {children}
      <Tip title={tr("พับแผงนี้", "Fold this panel")} text={tr("ภาพ 3 มิติจะกว้างขึ้น เปิดคืนได้จากขอบจอ", "The 3D view gets wider. Open it again from the edge of the screen")}>
        <button type="button" aria-label={tr("พับแผงนี้", "Fold this panel")} className="rounded p-1 text-ink-400 hover:bg-ink-800 hover:text-ink-100" onClick={() => set(side === "left" ? { leftOpen: false } : { rightOpen: false })}>
          <Icon name={side === "left" ? "panelL" : "panelR"} size={16} />
        </button>
      </Tip>
    </div>
  );
}

/** Edge of a folded panel. */
export function FoldedEdge({ side, icon, title }: { side: "left" | "right"; icon: IconName; title: string }) {
  const set = useStore((s) => s.set);
  return (
    <button type="button" aria-label={tr(`เปิดแผง ${title}`, `Open panel: ${title}`)} onClick={() => set(side === "left" ? { leftOpen: true } : { rightOpen: true })}
      className={`flex w-9 shrink-0 flex-col items-center gap-3 bg-ink-900 pt-3 text-ink-300 hover:bg-ink-800 hover:text-ink-100 ${side === "left" ? "border-r" : "border-l"} border-ink-800`}>
      <Icon name={side === "left" ? "right" : "left"} size={16} />
      <Icon name={icon} size={18} />
      <span className="text-[12px] font-medium [writing-mode:vertical-rl]">{title}</span>
    </button>
  );
}

/** Nothing to show yet: what is missing and the button that gets it. */
export function Empty({ icon, title, children, action }: { icon: IconName; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1.5 px-6 py-5 text-center">
      <Icon name={icon} size={38} weight={1.2} className="text-ink-400" />
      <div className="text-[15px] font-semibold text-ink-100">{title}</div>
      {children && <div className="max-w-[340px] text-[12.5px] leading-relaxed text-ink-300">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

const NOTE = { ok: ["check", "text-emerald-300"], info: ["info", "text-accent"], warn: ["alert", "text-amber-300"], bad: ["alert", "text-red-300"] } as const;

/** Short messages about what just happened, at the bottom of the 3D view. */
export function Notices() {
  const { notices, set } = useStore();
  useEffect(() => {
    if (!notices.length) return;
    const wait = Math.max(0, Math.min(...notices.map((n) => n.until)) - Date.now());
    const t = setTimeout(() => set({ notices: useStore.getState().notices.filter((n) => n.until > Date.now() + 20) }), wait + 30);
    return () => clearTimeout(t);
  }, [notices, set]);
  return (
    <div className="pointer-events-none absolute bottom-[58px] right-3 z-30 flex w-[330px] max-w-[60%] flex-col gap-1.5" aria-live="polite">
      {notices.map((n) => (
        <div key={n.id} className="notice pointer-events-auto flex items-start gap-2 rounded-md border border-ink-600 bg-ink-850 px-3 py-2 text-[12.5px] leading-snug text-ink-200 shadow-xl">
          <Icon name={NOTE[n.tone][0]} size={17} className={`mt-px ${NOTE[n.tone][1]}`} />
          <div className="flex-1">{n.text}{n.action && <button className="ml-2 font-semibold text-accent hover:underline" onClick={() => { n.action!.run(); set({ notices: useStore.getState().notices.filter((x) => x.id !== n.id) }); }}>{n.action.label}</button>}</div>
          <button aria-label={tr("ปิดข้อความ", "Dismiss")} className="text-ink-500 hover:text-ink-100" onClick={() => set({ notices: useStore.getState().notices.filter((x) => x.id !== n.id) })}><Icon name="close" size={13} /></button>
        </div>
      ))}
    </div>
  );
}

export const Spinner = ({ size = 13 }: { size?: number }) => <span className="inline-block animate-spin rounded-full border-2 border-current border-t-transparent" style={{ width: size, height: size }} />;
