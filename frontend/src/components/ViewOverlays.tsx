/** What lies over the 3D view: camera buttons, heading with the choices of the mode, messages about missing results. */
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import type { ViewName } from "../drawStore";
import { command, runCommand } from "../lib/commands";
import { compLabel } from "../lib/display";
import { tp, tr, type Pair } from "../lib/lang";
import type { FlowData, PathDir } from "../lib/loadpath";
import { shellLabel, SHELL_COMPS, type ShellComp } from "../lib/shells";
import type { BucklingResult, ForceComp, Mode } from "../lib/types";
import { useStore, useU } from "../store";
import { Icon, type IconName } from "./icons";
import { LoadSelect } from "./LoadSelect";
import { Empty, Segments, Spinner, Switch, Tip } from "./ui";

export const MODES: { id: Mode; label: Pair; icon: IconName; needs?: boolean; key: string }[] = [
  { id: "model", label: ["โมเดล", "Model"], icon: "building", key: "1" },
  { id: "loads", label: ["น้ำหนักที่ใส่", "Applied loads"], icon: "loads", key: "2" },
  { id: "loadpath", label: ["เส้นทางแรง", "Load path"], icon: "loadpath", needs: true, key: "3" },
  { id: "stress", label: ["หน่วยแรง", "Stress"], icon: "stress", needs: true, key: "4" },
  { id: "deformation", label: ["การเสียรูป", "Deformation"], icon: "deform", needs: true, key: "5" },
  { id: "forces", label: ["แรงภายใน", "Internal forces"], icon: "moment", needs: true, key: "6" },
  { id: "reactions", label: ["แรงลงฐาน", "Reactions"], icon: "reaction", needs: true, key: "7" },
  { id: "stability", label: ["เสถียรภาพ", "Stability"], icon: "buckling", key: "8" },
  { id: "design", label: ["ผลตรวจกำลัง", "Design"], icon: "checkall", key: "9" },
];

/** Plate that carries the controls over the 3D view. */
export const plate = "rounded-lg border border-ink-700 bg-ink-900/95 shadow-lg backdrop-blur";

/* ------------------------------------------------------------------ camera and display */
export function ViewTools({ onView, wrap }: { onView: (v: ViewName) => void; wrap: RefObject<HTMLDivElement> }) {
  const { ortho, set, showLabels, animate, showSlabs, showDims, labelSize } = useStore();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } };
    window.addEventListener("pointerdown", away, true); window.addEventListener("keydown", esc, true);
    return () => { window.removeEventListener("pointerdown", away, true); window.removeEventListener("keydown", esc, true); };
  }, [open]);
  const setSize = (v: number) => { set({ labelSize: v }); try { localStorage.setItem("labelSize", String(v)); } catch { /* storage unavailable */ } };
  const B = ({ icon, title, text, on, expanded, onClick }: { icon: IconName; title: string; text?: string; on?: boolean; expanded?: boolean; onClick: () => void }) => (
    <Tip side="right" title={title} text={text}>
      <button type="button" aria-label={title} aria-pressed={on} aria-expanded={expanded} onClick={onClick}
        className={`grid h-9 w-9 place-items-center rounded-md ${on || expanded ? "bg-accent text-ink-950" : "text-ink-200 hover:bg-ink-700"}`}><Icon name={icon} size={22} weight={1.4} /></button>
    </Tip>
  );
  return (
    <div ref={box} className={`absolute left-2 top-2 z-[25] flex flex-col p-0.5 ${plate}`}>
      <B icon="iso" title={tr("มุมเฉียง 3 มิติ", "Isometric view")} onClick={() => onView("iso")} />
      <B icon="top" title={tr("แปลน มองจากด้านบน", "Plan view")} onClick={() => onView("top")} />
      <B icon="front" title={tr("รูปด้านหน้า (X-Z)", "Front elevation (X-Z)")} onClick={() => onView("front")} />
      <B icon="side" title={tr("รูปด้านข้าง (Y-Z)", "Side elevation (Y-Z)")} onClick={() => onView("right")} />
      <span className="mx-1.5 my-0.5 h-px bg-ink-700" />
      <B icon={ortho ? "ortho" : "persp"} on={ortho} title={ortho ? tr("ภาพขนาน ไม่มีระยะลึก", "Parallel projection") : tr("ภาพมีระยะลึก", "Perspective")} text={tr("คลิกเพื่อสลับ", "Click to switch")} onClick={() => set({ ortho: !ortho })} />
      <B icon="eye" expanded={open} title={tr("ตั้งค่าการแสดงผล", "What is shown")} text={tr("ตัวเลข แผ่นพื้น เส้นบอกระยะ ภาพเคลื่อนไหว ขนาดตัวหนังสือ", "Numbers, slabs, dimensions, animation, text size")} onClick={() => setOpen(!open)} />
      <B icon="full" title={tr("เต็มจอ", "Full screen")} onClick={() => { if (document.fullscreenElement) document.exitFullscreen(); else wrap.current?.requestFullscreen(); }} />
      {open && (
        <div className={`absolute left-full top-0 ml-1.5 w-[232px] p-2 ${plate} !bg-ink-900`}>
          <Switch on={showLabels} onChange={(v) => set({ showLabels: v })}><Icon name="labels" />{tr("ตัวเลขบนภาพ", "Numbers")}</Switch>
          <Switch on={showSlabs} onChange={(v) => set({ showSlabs: v })}><Icon name="slab" />{tr("แผ่นพื้น", "Slabs")}</Switch>
          <Switch on={showDims} onChange={(v) => set({ showDims: v })}><Icon name="dims" />{tr("เส้นบอกระยะ", "Dimensions")}</Switch>
          <Switch on={animate} onChange={(v) => set({ animate: v })}><Icon name="play" />{tr("ภาพเคลื่อนไหว", "Animation")}</Switch>
          <label className="mt-1 block px-1.5 text-[12.5px] text-ink-200"><span className="flex items-center gap-2"><Icon name="text" /><span className="flex-1">{tr("ขนาดชื่อกริดและระยะ", "Grid and dimension text")}</span><span className="num text-ink-400">{Math.round(labelSize * 100)}%</span></span>
            <input type="range" min={0.6} max={3} step={0.1} value={labelSize} className="w-full accent-sky-400" onChange={(e) => setSize(+e.target.value)} /></label>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ heading */
const Label = ({ children }: { children: ReactNode }) => <span className="whitespace-nowrap text-[12px] text-ink-400">{children}</span>;

/** Name of what is shown, the load that it is for, and the choices of the mode. */
export function ViewHead({ flows, hasMesh }: { flows: FlowData | null; hasMesh: boolean }) {
  const { mode, set, forceComp, shellComp, deformScale, animate, pathDir, model } = useStore();
  const m = MODES.find((x) => x.id === mode)!;
  if (mode === "model") return null;
  return (
    <div className={`absolute left-[58px] top-2 z-20 flex max-w-[calc(100%-290px)] flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-1.5 ${plate}`}>
      <span className="flex items-center gap-2 whitespace-nowrap text-[14px] font-semibold text-ink-100"><Icon name={m.icon} size={20} />{tp(m.label)}</span>
      {mode !== "design" && mode !== "stability" && <LoadSelect className="!w-[172px]" />}
      {mode === "forces" && (
        <div className="w-[230px]"><Segments small label={tr("แรงที่แสดง", "Force shown")} value={forceComp} onChange={(c) => set({ forceComp: c })}
          options={(["My", "Vz", "N", "Mz", "Vy", "T"] as ForceComp[]).map((c) => [c, c, compLabel(c)] as const)} /></div>
      )}
      {mode === "stress" && hasMesh && (
        <label className="flex items-center gap-1.5"><Label>{tr("ในพื้นและผนัง", "In slabs and walls")}</Label>
          <select className="input !w-auto" value={shellComp} onChange={(e) => set({ shellComp: e.target.value as ShellComp })}>{SHELL_COMPS.map((c) => <option key={c} value={c}>{shellLabel(c)}</option>)}</select></label>
      )}
      {mode === "deformation" && (
        <span className="flex items-center gap-2">
          <Label>{tr("ขยาย", "Scale")}</Label>
          <input type="range" min={1} max={500} value={deformScale} aria-label={tr("ขยายการโก่งตัว", "Scale of the deformation")} onChange={(e) => set({ deformScale: +e.target.value })} className="w-28 accent-sky-400" />
          <span className="num w-10 text-[12px] text-ink-200">×{deformScale}</span>
          <button type="button" className="btn flex items-center gap-1 !px-2" onClick={() => set({ animate: !animate })}><Icon name={animate ? "pause" : "play"} size={14} />{animate ? tr("หยุด", "Pause") : tr("เล่น", "Play")}</button>
        </span>
      )}
      {mode === "loadpath" && flows && (
        <label className="flex items-center gap-1.5" title={`d = [${flows.d.map((v) => v.toFixed(2)).join(", ")}]`}><Label>{tr("ทิศของแรง", "Direction")}</Label>
          <select className="input !w-auto" value={pathDir} onChange={(e) => set({ pathDir: e.target.value as PathDir, trace: null })}>
            <option value="auto">{tr("อัตโนมัติ", "Auto (resultant)")}</option><option value="-Z">{tr("ลงดิน −Z", "Gravity −Z")}</option>
            <option value="+X">+X</option><option value="-X">−X</option><option value="+Y">+Y</option><option value="-Y">−Y</option>
          </select></label>
      )}
      {mode === "loads" && !model?.loads.length && <span className="text-[12px] text-amber-300">{tr("โมเดลนี้ยังมีแค่น้ำหนักตัวเอง", "Self-weight only so far")}</span>}
    </div>
  );
}

/* ------------------------------------------------------------------ messages in the view */
const Middle = ({ children, high }: { children: ReactNode; high?: boolean }) => <div className={`pointer-events-none absolute inset-x-0 z-20 flex justify-center px-4 ${high ? "top-[64px]" : "top-1/2 -translate-y-1/2"}`}><div className={`pointer-events-auto ${plate}`}>{children}</div></div>;

/** A mode that shows results, but there are none: the button that gets them. */
export function NoResults({ stale }: { stale: boolean }) {
  const busy = useStore((s) => s.busy || s.checkBusy);
  if (busy) return null;
  return (
    <Middle high>
      <div className="flex items-center gap-4 px-4 py-3">
        <Icon name="loadpath" size={34} weight={1.3} />
        <div className="max-w-[330px]"><div className="text-[14px] font-semibold text-ink-100">{stale ? tr("โมเดลเปลี่ยนหลังวิเคราะห์ครั้งก่อน", "The model changed since the last analysis") : tr("ยังไม่มีผลวิเคราะห์", "No results yet")}</div>
          <div className="text-[12.5px] leading-snug text-ink-300">{stale ? tr("ผลเดิมใช้ไม่ได้แล้ว วิเคราะห์อีกครั้งเพื่อดูภาพนี้", "The old results no longer fit. Analyze again to see this view") : tr("วิเคราะห์ก่อน แล้วภาพนี้จะแสดงแรงในโครงสร้าง", "Run the analysis and this view shows the forces in the structure")}</div></div>
        <button type="button" className="btn-primary flex items-center gap-2 whitespace-nowrap !px-4 !py-2" onClick={() => runCommand(command("analyze"))}><Icon name="play" size={16} mono />{tr("วิเคราะห์", "Analyze")}</button>
      </div>
    </Middle>
  );
}

/** Work that the server is doing now. */
export function BusyPill() {
  const { busy, check, checkBusy, steelBusy, rcBusy, deflBusy, stabBusy, model } = useStore();
  const text = checkBusy ? tr("กำลังตรวจทุกส่วนของโมเดล", "Checking every part of the model") : check && (steelBusy || rcBusy) ? tr("กำลังลงสีชิ้นส่วนตามอัตราส่วน", "Colouring the members by ratio") : steelBusy ? tr("กำลังตรวจเหล็ก", "Checking the steel") : rcBusy ? tr("กำลังออกแบบคอนกรีต", "Designing the concrete")
    : deflBusy ? tr("กำลังตรวจการแอ่น", "Checking the deflection") : stabBusy ? tr("กำลังคำนวณเสถียรภาพ", "Solving the stability") : busy ? (model ? tr("กำลังคำนวณ", "Working") : tr("กำลังสร้างโมเดล", "Making the model")) : null;
  if (!text) return null;
  return <Middle high><div role="status" className="flex items-center gap-2.5 px-4 py-2 text-[13px] font-medium text-ink-100"><Spinner size={15} />{text}</div></Middle>;
}

/** Grid without members: how to begin. */
export function EmptyGrid() {
  const go = (id: string) => runCommand(command(id));
  return (
    <Middle>
      <Empty icon="sketch" title={tr("กริดเปล่าพร้อมวาด", "An empty grid to draw on")} action={
        <div className="flex gap-2">
          <button className="btn-primary flex items-center gap-1.5 !px-3" onClick={() => go("draw-column")}><Icon name="column" size={18} mono />{tr("วาดเสา", "Draw columns")}</button>
          <button className="btn flex items-center gap-1.5 !px-3" onClick={() => go("draw-beam")}><Icon name="beam" size={18} />{tr("วาดคาน", "Draw beams")}</button>
          <button className="btn flex items-center gap-1.5 !px-3" onClick={() => go("draw-sketch")}><Icon name="sketch" size={18} />{tr("ร่างเส้นก่อน", "Sketch first")}</button>
        </div>}>{tr("เลือกเครื่องมือแล้วคลิกหรือลากบนเส้นกริด เส้นจะกลายเป็นชิ้นส่วนทันที", "Pick a tool, then click or drag on the grid lines. Each line is a member at once")}</Empty>
    </Middle>
  );
}

export function NoModel() {
  const { backendOk, set } = useStore();
  if (backendOk === false)
    return <Empty icon="alert" title={tr("ต่อกับตัวคำนวณไม่ได้", "The solver does not answer")}>{tr("หน้าต่างดำที่เปิดโปรแกรมอาจถูกปิดไป เปิด run.bat (Windows) หรือ run.sh ใหม่ แล้วโหลดหน้านี้อีกครั้ง", "Its window may have been closed. Start run.bat (Windows) or run.sh again, then reload this page")}</Empty>;
  if (backendOk === null) return <div className="flex items-center gap-2 text-[13px] text-ink-300"><Spinner />{tr("กำลังเปิดโปรแกรม", "Starting")}</div>;
  return <Empty icon="building" title={tr("ยังไม่มีโมเดล", "No model yet")} action={<button className="btn-primary !px-4" onClick={() => set({ dialog: "start" })}>{tr("เลือกงานที่จะทำ", "Choose what to make")}</button>}>{tr("เลือกแบบสำเร็จที่แผงซ้าย หรือเปิดไฟล์งานเดิม", "Pick a template in the left panel or open a file")}</Empty>;
}

/* ------------------------------------------------------------------ line at the bottom of the view */
const Foot = ({ children }: { children: ReactNode }) => <div className={`absolute bottom-3 left-1/2 z-[15] flex max-w-[calc(100%-290px)] -translate-x-1/2 flex-wrap items-center justify-center gap-x-3 gap-y-1 px-3 py-1.5 text-[12px] text-ink-300 ${plate}`}>{children}</div>;
const Real = () => <b className="font-semibold text-emerald-300">{tr("คำนวณจริง", "CALCULATED")}</b>;

export function LoadPathBadge() {
  const { trace, set, results } = useStore();
  const u = useU();
  return (
    <Foot>
      {trace ? (<>
        <span>{trace.direction === "down" ? tr("ตามแรงลงจาก", "Tracing down from") : tr("ตามแรงขึ้นไปที่", "Tracing up to")} <b className="text-accent">{trace.start}</b> ({u.w("force", trace.total)}, {tr("แบ่งตามสัดส่วน", "proportional sharing")})</span>
        <button className="btn" onClick={() => set({ trace: null })}>{tr("เลิกตามแรง", "Clear trace")}</button>
      </>) : (<>
        {results?.slab_model === "shell" ? <span><Real /> {tr("แรงในชิ้นส่วน และแรงจากพื้นลงคาน (FEM)", "member forces and slab to beam transfer (FEM)")}</span>
          : <><span><Real /> {tr("แรงในชิ้นส่วน (FEM)", "member forces (FEM)")}</span><span><b className="font-semibold text-amber-300">{tr("สมมติ", "ASSUMED")}</b> {tr("แรงจากพื้นลงคานตามพื้นที่รับน้ำหนัก", "slab to beam by tributary areas")}</span></>}
      </>)}
    </Foot>
  );
}

export function BucklingBadge({ mode, n }: { mode: BucklingResult["modes"][number]; n: number }) {
  return (
    <Foot>
      <span><Real /> {tr(`โหมดโก่งเดาะที่ ${n}`, `buckling mode ${n}`)}, α<sub>cr</sub> = <b className="num text-ink-100">{mode.factor.toFixed(3)}</b></span>
      <span className="text-ink-400">{tr("รูปขยายเพื่อให้เห็น โหมดไม่มีขนาดจริง สี = ระยะเคลื่อนสัมพัทธ์", "shape scaled for display (a mode has no size); colour = relative amplitude")}</span>
    </Foot>
  );
}
