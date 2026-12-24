import { command, runCommand } from "../lib/commands";
import { tp, tr } from "../lib/lang";
import { stepStatus, STEPS, type Step, type StepStatus } from "../lib/steps";
import { useStore } from "../store";
import { Icon } from "./icons";
import { Key, Spinner, Tip } from "./ui";

const TONE: Record<StepStatus["tone"], { ring: string; text: string }> = {
  todo: { ring: "border-ink-600 text-ink-300", text: "text-ink-400" },
  busy: { ring: "border-accent text-accent", text: "text-accent" },
  ok: { ring: "border-emerald-500 bg-emerald-500/15 text-emerald-300", text: "text-ink-300" },
  warn: { ring: "border-amber-500 bg-amber-500/15 text-amber-300", text: "text-amber-300" },
  bad: { ring: "border-red-500 bg-red-500/15 text-red-300", text: "text-red-300" },
};

/** The work from left to right: each step opens its own tools, and says how far it is. */
function Steps() {
  const s = useStore();
  return (
    <nav aria-label={tr("ขั้นตอนการทำงาน", "Steps of the work")} className="flex min-w-0 flex-1 items-end self-stretch pl-1">
      {STEPS.map(({ id, label }, k) => {
        const st = stepStatus(id, s), on = s.step === id, t = TONE[st.tone];
        return (
          <div key={id} className="flex min-w-0 items-end self-stretch">
            {k > 0 && <span className="mb-[25px] h-px w-3 shrink-0 bg-ink-600 min-[1500px]:w-6" />}
            <button type="button" aria-current={on ? "step" : undefined} onClick={() => s.goStep(id as Step)}
              className={`relative flex h-[50px] min-w-0 items-center gap-2 rounded-t-lg px-2.5 text-left transition-colors min-[1500px]:px-3.5 ${on ? "bg-ink-800" : "hover:bg-ink-800/60"}`}>
              {on && <span className="absolute inset-x-2.5 top-0 h-[2.5px] rounded-b bg-accent" />}
              <span className={`grid h-[24px] w-[24px] shrink-0 place-items-center rounded-full border-[1.5px] text-[12.5px] font-semibold ${t.ring}`}>
                {st.tone === "busy" ? <Spinner size={11} /> : st.tone === "ok" ? <Icon name="check" size={14} weight={2.4} /> : st.tone === "bad" ? "!" : k + 1}
              </span>
              <span className="min-w-0 leading-tight">
                <span className={`block truncate text-[13.5px] font-semibold ${on ? "text-ink-100" : "text-ink-200"}`}>{tp(label)}</span>
                <span className={`block truncate text-[11.5px] ${t.text}`}>{st.text}</span>
              </span>
            </button>
          </div>
        );
      })}
    </nav>
  );
}

function Quick({ id }: { id: string }) {
  const s = useStore(), c = command(id), why = c.off?.(s);
  return (
    <Tip title={tp(c.label)} text={why ? tp(why) : c.hint && tp(c.hint)} keys={c.keys}>
      <button type="button" aria-label={tp(c.label)} aria-disabled={!!why} onClick={() => runCommand(c)}
        className={`rounded-md p-1.5 ${why ? "text-ink-600" : "text-ink-300 hover:bg-ink-800 hover:text-ink-100"}`}><Icon name={c.icon} size={19} /></button>
    </Tip>
  );
}

/** A frame, the load on it and its bending moment: what the program is about. */
export function Logo({ short }: { short?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <svg width="27" height="27" viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d="M3 21h4M17 21h4M5 21V8.5h14V21" className="stroke-ink-100" /><path d="M12 1.8v4.4M10 4.4l2 2 2-2" className="stroke-action" /><path d="M5 13c4.5 0 6-1.7 7-4.5 1 2.8 2.5 4.5 7 4.5" className="stroke-accent" />
      </svg>
      <span className={short ? "hidden text-left text-[13px] font-semibold leading-[1.15] text-ink-100 min-[1560px]:block" : "text-[15px] font-semibold text-ink-100"}>Structural{short ? <br /> : " "}Analyze</span>
    </span>
  );
}

export function Lang() {
  const { lang, setLang } = useStore();
  return (
    <div role="group" aria-label={tr("ภาษา", "Language")} className="ml-1 flex shrink-0 rounded-md bg-ink-800 p-0.5 text-[12px]">
      {([["th", "ไทย"], ["en", "EN"]] as const).map(([l, name]) => <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)} className={`rounded-[5px] px-1.5 py-0.5 ${lang === l ? "bg-accent font-semibold text-ink-950" : "text-ink-300 hover:text-ink-100"}`}>{name}</button>)}
    </div>
  );
}

export function Theme() {
  const { theme, setTheme } = useStore();
  const title = theme === "dark" ? tr("เปลี่ยนเป็นจอสว่าง", "Light screen") : tr("เปลี่ยนเป็นจอมืด", "Dark screen");
  return (
    <Tip title={title}>
      <button type="button" aria-label={title} onClick={() => setTheme(theme === "dark" ? "light" : "dark")} className="rounded-md p-1.5 text-ink-300 hover:bg-ink-800 hover:text-ink-100"><Icon name={theme === "dark" ? "sun" : "moon"} size={19} /></button>
    </Tip>
  );
}

export function TopBar() {
  const s = useStore();
  return (
    <header className="flex h-[54px] shrink-0 items-center gap-1 bg-ink-900 pl-3 pr-3 whitespace-nowrap">
      <button type="button" onClick={() => s.set({ dialog: "start" })} aria-label={tr("หน้าแรก", "Home")} className="mr-1 shrink-0 rounded-md"><Logo short /></button>
      <div className="flex shrink-0 items-center"><Quick id="home" /><Quick id="open" /><Quick id="save" /><span className="mx-1 h-5 w-px bg-ink-700" /><Quick id="undo" /><Quick id="redo" /></div>
      <Steps />
      <button type="button" onClick={() => s.set({ searchOpen: true })}
        className="flex h-8 shrink-0 items-center gap-2 rounded-md border border-ink-700 bg-ink-950/40 px-2 text-[12.5px] text-ink-400 hover:border-ink-600 hover:text-ink-200">
        <Icon name="search" size={16} /><span className="max-[1279px]:hidden min-[1500px]:pr-6">{tr("ค้นหาคำสั่ง", "Find a command")}</span><Key>Ctrl K</Key>
      </button>
      <Lang /><Theme />
    </header>
  );
}
