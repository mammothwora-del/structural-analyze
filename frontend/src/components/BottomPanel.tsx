import { useEffect, useRef, useState } from "react";
import { combinedResult } from "../lib/combine";
import { noteText } from "../lib/checks";
import { selected } from "../lib/commands";
import { tp, tr, type Pair } from "../lib/lang";
import { SYSTEM_LABEL, type UnitSystem } from "../lib/units";
import { useStore, useU } from "../store";
import { CheckAllPanel } from "./CheckAllPanel";
import { Icon, type IconName } from "./icons";

const TABS: { id: string; icon: IconName; label: Pair }[] = [
  { id: "check", icon: "checkall", label: ["ผลตรวจทั้งหมด", "Check of every part"] }, { id: "warnings", icon: "alert", label: ["คำเตือน", "Warnings"] },
  { id: "cases", icon: "cases", label: ["กรณีน้ำหนัก", "Load cases"] }, { id: "combos", icon: "combo", label: ["ชุดรวม", "Combinations"] },
  { id: "reactions", icon: "reaction", label: ["แรงที่ฐาน", "Reactions"] }, { id: "members", icon: "member", label: ["แรงในชิ้นส่วน", "Member forces"] }, { id: "log", icon: "log", label: ["บันทึก", "Log"] },
];
const HEIGHT = 250;

/** Tables, folded to one line until one is opened. The same line shows what is selected, the units and whether the solver answers. */
export function BottomPanel() {
  const { bottomTab, bottomOpen, set, results, check } = useStore();
  const nWarn = results?.warnings.filter((w) => w.level !== "info").length ?? 0;
  const [h, setH] = useState(HEIGHT);
  const drag = (e: React.PointerEvent<HTMLDivElement>) => {
    const y0 = e.clientY, h0 = h, el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    const move = (m: PointerEvent) => setH(Math.max(120, Math.min(window.innerHeight * 0.6, h0 + y0 - m.clientY)));
    const up = () => { el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); };
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", up);
  };
  return (
    <div className="relative flex min-h-0 shrink-0 flex-col border-t border-ink-700 bg-ink-900" style={{ height: bottomOpen ? h : undefined }}>
      {bottomOpen && <div title={tr("ลากเพื่อปรับความสูง ดับเบิลคลิกเพื่อคืนค่า", "Drag to change the height; double-click to reset")} onPointerDown={drag} onDoubleClick={() => setH(HEIGHT)} className="absolute inset-x-0 -top-1 z-20 h-2 cursor-row-resize hover:bg-accent/40" />}
      <div className={`flex h-[34px] shrink-0 items-stretch px-1.5 ${bottomOpen ? "border-b border-ink-800" : ""}`}>
        <div className="flex min-w-0 flex-1 items-stretch overflow-x-auto [scrollbar-width:none]">
          {TABS.map((t) => {
            const on = bottomOpen && bottomTab === t.id;
            return (
              <button key={t.id} type="button" aria-expanded={on} onClick={() => set({ bottomTab: t.id, bottomOpen: !on })}
                className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 px-2 min-[1500px]:px-2.5 text-[12.5px] ${on ? "border-accent font-semibold text-ink-100" : "border-transparent text-ink-300 hover:bg-ink-800 hover:text-ink-100"}`}>
                <Icon name={t.icon} size={16} />{tp(t.label)}
                {t.id === "warnings" && nWarn > 0 && <span className="tag bg-amber-500/20 text-amber-300">{nWarn}</span>}
                {t.id === "check" && check && <span className={`tag ${check.status === "ok" ? "bg-emerald-500/15 text-emerald-300" : check.status === "fail" ? "bg-red-500/15 text-red-300" : "bg-amber-500/15 text-amber-300"}`}>{check.status === "ok" ? tr("ผ่าน", "pass") : check.status === "fail" ? tr(`ไม่ผ่าน ${check.counts.fail}`, `${check.counts.fail} fail`) : tr("ไม่ครบ", "incomplete")}</span>}
              </button>
            );
          })}
        </div>
        <Status />
        {bottomOpen && <button type="button" aria-label={tr("พับตาราง", "Fold the tables")} title={tr("พับตาราง", "Fold the tables")} className="ml-1 rounded px-1.5 text-ink-400 hover:text-ink-100" onClick={() => set({ bottomOpen: false })}><Icon name="down" size={16} /></button>}
      </div>
      {bottomOpen && (
        <div className="flex-1 overflow-auto px-3 py-2 text-[12.5px] [&_td]:py-1 [&_td]:pr-3 [&_th]:py-1 [&_th]:pr-3">
          {bottomTab === "check" && <CheckAllPanel />}
          {bottomTab === "log" && <Log />}
          {bottomTab === "warnings" && <Warnings />}
          {bottomTab === "cases" && <Cases />}
          {bottomTab === "combos" && <Combos />}
          {bottomTab === "reactions" && <Reactions />}
          {bottomTab === "members" && <Members />}
        </div>
      )}
    </div>
  );
}

function Status() {
  const s = useStore();
  const { els, panel } = selected(s), node = s.selection?.kind === "node" ? s.selection.id : null;
  const what = panel ?? node ?? (els.length === 1 ? els[0] : els.length ? tr(`${els.length} ชิ้น`, `${els.length} members`) : null);
  return (
    <div className="flex shrink-0 items-center gap-2.5 pl-3 text-[12px] text-ink-300">
      {what && <span className="max-w-[180px] truncate">{tr("เลือกอยู่", "Selected")} <b className="font-semibold text-ink-100">{what}</b></span>}
      <label className="flex items-center gap-1.5">{tr("หน่วย", "Units")}
        <select className="input !w-auto !py-0.5" value={s.units} onChange={(e) => { const v = e.target.value as UnitSystem; s.set({ units: v }); try { localStorage.setItem("units", v); } catch { /* storage unavailable */ } }}>
          {(Object.keys(SYSTEM_LABEL) as UnitSystem[]).map((k) => <option key={k} value={k}>{tp(SYSTEM_LABEL[k])}</option>)}
        </select>
      </label>
      <span className="flex items-center gap-1.5 pr-1.5" title={s.backendOk ? tr("ตัวคำนวณทำงานอยู่ในเครื่องนี้", "The solver is running on this computer") : tr("ต่อกับตัวคำนวณไม่ได้ เปิด run.bat หรือ run.sh ใหม่", "The solver does not answer: start run.bat or run.sh again")}>
        <span className={`h-2 w-2 rounded-full ${s.backendOk === null ? "bg-ink-500" : s.backendOk ? "bg-emerald-400" : "bg-red-400"}`} />{s.backendOk === false && tr("ตัวคำนวณไม่ตอบ", "Solver offline")}
      </span>
    </div>
  );
}

function Log() {
  const log = useStore((s) => s.log);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [log.length]);
  return (
    <div className="font-mono text-[12px] leading-relaxed">
      {log.length === 0 && <div className="text-ink-400">{tr("ยังไม่มีข้อความ", "No messages yet.")}</div>}
      {log.map((l, k) => <div key={k} className={l.includes("ERROR") || l.includes("FAILED") ? "text-red-300" : l.includes("WARNING") ? "text-amber-300" : l.includes("EQUILIBRIUM OK") ? "text-emerald-300" : "text-ink-300"}>{l}</div>)}
      <div ref={end} />
    </div>
  );
}

function Warnings() {
  const { results } = useStore();
  if (!results) return <div className="text-ink-400">{tr("วิเคราะห์ก่อน (F5) แล้วคำเตือนเรื่องเสถียรภาพและโมเดลจะอยู่ที่นี่", "Run the analysis to see stability and model warnings.")}</div>;
  if (!results.warnings.length) return <div className="text-emerald-300">{tr("ไม่มีคำเตือน โครงสร้างเสถียร ต่อกันครบ มีจุดรองรับ และแรงสมดุลทุกกรณี", "No warnings. Structure is stable, connected and supported; equilibrium satisfied for all load cases.")}</div>;
  return (
    <div className="space-y-1">
      {results.warnings.map((w, k) => (
        <div key={k} className={`rounded px-2 py-1 border ${w.level === "error" ? "border-red-500/40 bg-red-500/10 text-red-200" : w.level === "warning" ? "border-amber-500/40 bg-amber-500/10 text-amber-200" : "border-ink-700 text-ink-300"}`}>
          <b className="mr-2">{w.level === "error" ? tr("ผิดพลาด", "Error") : w.level === "warning" ? tr("เตือน", "Warning") : tr("ข้อมูล", "Note")}</b>{w.case && <span className="mr-2">[{w.case}]</span>}{noteText(w.message, w.message_th)}
          {w.nodes && <span className="text-ink-400"> ({tr("จุดต่อ", "nodes")} {w.nodes.slice(0, 12).join(", ")})</span>}
        </div>
      ))}
    </div>
  );
}

function Cases() {
  const u = useU();
  const { model, results, set, loadSel, editModel } = useStore();
  if (!model) return null;
  return (
    <table className="w-full">
      <thead className="text-ink-400 text-left"><tr><th className="font-medium">{tr("รหัส", "ID")}</th><th className="font-medium">{tr("ชื่อ", "Name")}</th><th className="font-medium">{tr("ประเภท", "Type")}</th><th className="font-medium">{tr("น้ำหนักตัวเอง", "Self-wt")}</th><th className="font-medium">{tr("จำนวนแรง", "Loads")}</th><th className="text-right font-medium">ΣFx</th><th className="text-right font-medium">ΣFz ({u.u("force")})</th><th className="text-right font-medium">{tr("สมดุล", "Equilibrium")}</th></tr></thead>
      <tbody>
        {model.load_cases.map((c) => {
          const r = results?.cases[c.id];
          return (
            <tr key={c.id} onClick={() => set({ loadSel: c.id })} className={`cursor-pointer border-t border-ink-800 ${loadSel === c.id ? "bg-accent/10" : "hover:bg-ink-800"}`}>
              <td className="font-semibold">{c.id}</td><td>{c.name}</td><td>{c.type}</td>
              <td><input type="checkbox" checked={!!c.self_weight} onChange={(e) => { e.stopPropagation(); editModel((m) => { m.load_cases.find((x) => x.id === c.id)!.self_weight = e.target.checked; }); }} /></td>
              <td className="num">{model.loads.filter((l) => l.case === c.id).length}</td>
              <td className="text-right num">{r ? u.f("force", r.equilibrium.applied[0], 1) : "–"}</td>
              <td className="text-right num">{r ? u.f("force", r.equilibrium.applied[2], 1) : "–"}</td>
              <td className="text-right">{r ? (r.equilibrium.ok ? <span className="text-emerald-300">{tr("สมดุล", "OK")} ({r.equilibrium.force_error.toExponential(1)} kN)</span> : <span className="text-red-300">{tr("ไม่สมดุล", "FAILED")}</span>) : "–"}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Combos() {
  const { model, set, loadSel, editModel } = useStore();
  const [txt, setTxt] = useState("");
  if (!model) return null;
  const cases = model.load_cases.map((c) => c.id);
  return (
    <div>
      <table className="w-full">
        <thead className="text-ink-400 text-left"><tr><th className="font-medium">{tr("รหัส", "ID")}</th><th className="font-medium">{tr("ชื่อ", "Name")}</th>{cases.map((c) => <th key={c} className="text-right font-medium">{c}</th>)}<th></th></tr></thead>
        <tbody>
          {model.combinations.map((c) => (
            <tr key={c.id} onClick={() => set({ loadSel: c.id })} className={`cursor-pointer border-t border-ink-800 ${loadSel === c.id ? "bg-accent/10" : "hover:bg-ink-800"}`}>
              <td className="font-semibold">{c.id}</td><td>{c.name}</td>
              {cases.map((k) => (
                <td key={k} className="text-right">
                  <input className="input !w-14 text-right num" type="number" step={0.05} value={c.factors[k] ?? 0} onClick={(e) => e.stopPropagation()}
                    onChange={(e) => editModel((m) => { const cc = m.combinations.find((x) => x.id === c.id)!; const v = +e.target.value; if (v) cc.factors[k] = v; else delete cc.factors[k]; })} />
                </td>
              ))}
              <td className="text-right"><button aria-label={tr(`ลบชุดรวม ${c.id}`, `Delete combination ${c.id}`)} className="px-1 text-ink-400 hover:text-red-300" onClick={(e) => { e.stopPropagation(); editModel((m) => { m.combinations = m.combinations.filter((x) => x.id !== c.id); }); }}><Icon name="trash" size={15} /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 flex gap-1 items-center">
        <input className="input !w-40" placeholder={tr("ชื่อชุดรวมใหม่", "New combination id")} value={txt} onChange={(e) => setTxt(e.target.value)} />
        <button className="btn" disabled={!txt || model.combinations.some((c) => c.id === txt) || cases.includes(txt)} onClick={() => { editModel((m) => { m.combinations.push({ id: txt, name: txt, factors: { DL: 1 } }); }); setTxt(""); }}>{tr("เพิ่ม", "Add")}</button>
        <span className="text-ink-400 ml-2">{tr("ผลของชุดรวมได้จากการรวมผลแต่ละกรณีแบบเชิงเส้น", "Combinations are evaluated by exact linear superposition of the case results.")}</span>
      </div>
    </div>
  );
}

function Reactions() {
  const u = useU();
  const { model, results, loadSel, set } = useStore();
  if (!model || !results) return <div className="text-ink-400">{tr("วิเคราะห์ก่อน (F5)", "Run the analysis first (F5).")}</div>;
  const res = combinedResult(model, results, loadSel);
  if (!res) return null;
  const rows = Object.entries(res.reactions);
  const sum = [0, 1, 2, 3, 4, 5].map((k) => rows.reduce((s, [, r]) => s + r[k], 0));
  return (
    <table className="w-full num">
      <thead className="text-ink-400"><tr><th className="text-left font-medium">{tr("จุดรองรับ", "Support")} ({loadSel})</th>{["Rx", "Ry", `Rz (${u.u("force")})`, "Mx", "My", `Mz (${u.u("moment")})`].map((h) => <th key={h} className="text-right font-medium">{h}</th>)}</tr></thead>
      <tbody>
        {rows.map(([n, r]) => (
          <tr key={n} className="border-t border-ink-800 hover:bg-ink-800 cursor-pointer" onClick={() => set({ selection: { kind: "node", id: n } })}>
            <td>{n} {model.nodes.find((x) => x.id === n)?.grid}</td>{r.map((v, k) => <td key={k} className="text-right">{u.f(k < 3 ? "force" : "moment", v)}</td>)}
          </tr>
        ))}
        <tr className="border-t-2 border-ink-600 font-semibold"><td>{tr("รวมแรงที่ฐาน", "Σ reactions")}</td>{sum.map((v, k) => <td key={k} className="text-right">{k < 3 ? u.f("force", v) : ""}</td>)}</tr>
        <tr className="text-ink-400"><td>{tr("รวมแรงที่ใส่", "Σ applied")}</td>{res.equilibrium.applied.map((v, k) => <td key={k} className="text-right">{k < 3 ? u.f("force", v) : ""}</td>)}</tr>
      </tbody>
    </table>
  );
}

function Members() {
  const u = useU();
  const { model, results, loadSel, set } = useStore();
  const [sort, setSort] = useState<"N" | "V" | "M" | "id">("M");
  if (!model || !results) return <div className="text-ink-400">{tr("วิเคราะห์ก่อน (F5)", "Run the analysis first (F5).")}</div>;
  const res = combinedResult(model, results, loadSel);
  if (!res) return null;
  const rows = model.elements.map((e) => {
    const st = res.elements[e.id];
    const mx = (a: number[]) => a.reduce((m, v) => (Math.abs(v) > Math.abs(m) ? v : m), 0);
    return { e, N: mx(st.N), V: Math.max(Math.abs(mx(st.Vy)), Math.abs(mx(st.Vz))), M: Math.max(Math.abs(mx(st.My)), Math.abs(mx(st.Mz))), T: mx(st.T),
      s: Math.max(...st.sigma_max.map(Math.abs), ...st.sigma_min.map(Math.abs)) / 1000, u: Math.max(...st.disp.map((d) => Math.hypot(d[0], d[1], d[2]))) * 1000 };
  }).sort((a, b) => (sort === "id" ? 0 : Math.abs(b[sort]) - Math.abs(a[sort])));
  return (
    <table className="w-full num">
      <thead className="text-ink-400"><tr>
        <th className="text-left font-medium cursor-pointer" onClick={() => setSort("id")}>{tr("ชิ้นส่วน", "Member")}</th><th className="text-left font-medium">{tr("ประเภท", "Type")}</th>
        <th className="text-right font-medium cursor-pointer" onClick={() => setSort("N")}>N {tr("มากสุด", "max")} ({u.u("force")})</th>
        <th className="text-right font-medium cursor-pointer" onClick={() => setSort("V")}>V {tr("มากสุด", "max")} ({u.u("force")})</th>
        <th className="text-right font-medium cursor-pointer" onClick={() => setSort("M")}>M {tr("มากสุด", "max")} ({u.u("moment")})</th>
        <th className="text-right font-medium">T ({u.u("moment")})</th><th className="text-right font-medium">|σ| {tr("มากสุด", "max")} ({u.u("stress")})</th><th className="text-right font-medium">|u| {tr("มากสุด", "max")} ({u.u("disp")})</th>
      </tr></thead>
      <tbody>
        {rows.slice(0, 300).map((r) => (
          <tr key={r.e.id} className="border-t border-ink-800 hover:bg-ink-800 cursor-pointer" onClick={() => set({ selection: { kind: "element", id: r.e.id } })}>
            <td>{r.e.id}</td><td className="text-ink-400">{r.e.label}</td>
            <td className="text-right">{u.f("force", r.N)}</td><td className="text-right">{u.f("force", r.V)}</td><td className="text-right">{u.f("moment", r.M)}</td>
            <td className="text-right">{u.f("moment", r.T)}</td><td className="text-right">{u.f("stress", r.s)}</td><td className="text-right">{u.f("disp", r.u / 1000)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
