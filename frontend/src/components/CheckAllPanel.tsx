/** Table of CHECK ALL: every part of the structure with its result, and what is still missing. */
import { command, runCommand } from "../lib/commands";
import { tr, tp, type Pair } from "../lib/lang";
import { partLabel, todoText } from "../lib/names";
import type { CheckRow } from "../lib/workflow";
import { useStore } from "../store";
import { Icon, type IconName } from "./icons";
import { Spinner } from "./ui";
import { partCheck } from "../lib/checks";

const TAG: Record<CheckRow["status"], [Pair, string]> = {
  ok: [["ผ่าน", "PASS"], "bg-emerald-500/15 text-emerald-300"], fail: [["ไม่ผ่าน", "FAIL"], "bg-red-500/15 text-red-300"], not_covered: [["ไม่ครอบคลุม", "NOT COVERED"], "bg-amber-500/15 text-amber-300"],
};
const PART_ICON: Record<string, IconName> = {
  analysis: "axial", steel: "section", rc_column: "column", rc_beam: "beam", footings: "footing", slabs: "slab", stairs: "stair", walls: "wall", wall_footings: "wallfooting", base_plate: "joint", truss_column: "truss", piles: "foundation", defl: "deflection", seismic: "seismic", ductile_beam: "hoops", ductile_column: "hoops", ductile_joint: "hoops", ductile_wall: "hoops", ductile: "hoops",
};

/** Open the panel or dialog where the part of this row is designed, with the worst member selected. */
export function openCheck(r: CheckRow, element?: string | null) {
  const s = useStore.getState();
  const id = element ?? r.failing.find((f) => f.element)?.element ?? r.worst?.element;
  if (id && s.model?.elements.some((e) => e.id === id)) s.set({ selection: { kind: "element", id }, multi: [] });
  if (r.action === "warnings") s.set({ bottomTab: "warnings" });
  else if (r.action === "connections") s.set({ dialog: "connections" });
  else if (r.action === "seismic") s.set({ dialog: "seismic" });
  else if (r.action === "footings" || r.action === "slabs" || r.action === "stairs" || r.action === "walls" || r.action === "wall_footings" || r.action === "ductile") s.set({ dialog: "rebar", rebarTab: r.action });
  else {
    s.set({ mode: "design", step: "design", designTab: r.action, view: "3d" });
    if (r.action === "steel" && !s.steel) s.runSteel();
    if (r.action === "rc" && !s.rc) s.runRc();
    if (r.action === "defl" && !s.defl) s.runDefl();
  }
}

function Row({ r }: { r: CheckRow }) {
  const [text, cls] = TAG[r.status];
  const u = r.max_util, it = r.failing[0] ?? r.worst;
  const why = r.status === "not_covered" ? partCheck(r.not_covered[0] ?? "") : r.part === "analysis" ? r.failing[0]?.detail ?? tr("เสถียร มีฐานรองรับ แรงสมดุลทุกกรณีน้ำหนัก", "stable, supported, in equilibrium for every load case") : it ? partCheck(`${it.name}: ${it.detail}`) : "";
  return (
    <tr className="cursor-pointer border-t border-ink-800 hover:bg-ink-800" onClick={() => openCheck(r)} title={tr("คลิกเพื่อเปิดผลออกแบบของส่วนนี้", "Click to open the design of this part")}>
      <td className="whitespace-nowrap text-ink-100"><button type="button" className="flex items-center gap-2 text-left"><Icon name={PART_ICON[r.part] ?? "member"} size={18} />{partLabel(r.label)}</button></td>
      <td className="whitespace-nowrap"><span className={`tag ${cls}`}>{tp(text)}</span></td>
      <td className="num whitespace-nowrap text-right text-ink-300">{r.n}{r.n_fail ? <b className="font-semibold text-red-300"> ({tr(`ไม่ผ่าน ${r.n_fail}`, `${r.n_fail} fail`)})</b> : null}</td>
      <td>
        {u != null && (
          <span className="flex w-32 items-center gap-2">
            <span className="h-[5px] flex-1 overflow-hidden rounded-full bg-ink-700"><span className={`block h-full rounded-full ${u > 1 ? "bg-red-400" : u > 0.9 ? "bg-amber-400" : "bg-emerald-400"}`} style={{ width: `${Math.min(100, u * 100)}%` }} /></span>
            <b className={`num w-9 text-right font-semibold ${u > 1 ? "text-red-300" : u > 0.9 ? "text-amber-300" : "text-ink-100"}`}>{u.toFixed(2)}</b>
          </span>
        )}
      </td>
      <td className="w-full max-w-0 truncate text-ink-400" title={r.status === "not_covered" ? r.not_covered.map(partCheck).join("\n") : r.failing.map((f) => partCheck(`${f.name}: ${f.detail}`)).join("\n") || why}>{why}</td>
    </tr>
  );
}

const TODO: Record<"wind" | "seismic" | "connections", [IconName, Pair]> = { wind: ["wind", ["คิดแรงลม", "Wind loads"]], seismic: ["seismic", ["คิดแรงแผ่นดินไหว", "Seismic loads"]], connections: ["joint", ["ใส่จุดต่อและเสาเข็ม", "Connections and piles"]] };

/** Bottom tab: pass / fail per part from one run, what is still missing, and the documents to make next. */
export function CheckAllPanel() {
  const { model, check, checkBusy, checkError, runCheckAll, set } = useStore();
  if (!model) return <div className="text-ink-400">{tr("สร้างหรือเปิดโมเดลก่อน", "Make or open a model first")}</div>;
  const head: [IconName, string, string] | null = !check ? null : check.status === "ok" ? ["check", tr("ทุกข้อที่คำนวณผ่าน", "Every calculated check passes"), "text-emerald-300"]
    : check.status === "fail" ? ["alert", tr(`ไม่ผ่าน ${check.counts.fail} ส่วน`, `${check.counts.fail} part${check.counts.fail > 1 ? "s" : ""} over the limit`), "text-red-300"] : ["alert", tr("ไม่มีส่วนที่เกิน แต่บางส่วนยังไม่ครอบคลุม", "No part over the limit, but some parts are not covered"), "text-amber-300"];
  return (
    <div className="flex min-h-full gap-5">
      <div className="min-w-0 flex-1">
        <div className="mb-1.5 flex items-center gap-3">
          <button className="btn-primary flex items-center gap-2 !py-1" disabled={checkBusy} onClick={() => runCheckAll()}>{checkBusy ? <Spinner /> : <Icon name="checkall" size={17} mono />}{checkBusy ? tr("กำลังตรวจ", "Checking") : check ? tr("ตรวจอีกครั้ง", "Check again") : tr("ตรวจทั้งหมด (F6)", "Check everything (F6)")}</button>
          {head && <span className={`flex items-center gap-1.5 text-[13.5px] font-semibold ${head[2]}`}><Icon name={head[0]} size={18} />{head[1]}</span>}
          {!check && !checkBusy && <span className="text-ink-400">{tr("วิเคราะห์ แล้วตรวจเหล็ก คสล. ฐานราก พื้น บันได ผนัง เหล็กต้านแผ่นดินไหว จุดต่อ และการแอ่น ในครั้งเดียว", "Runs the analysis, then the steel, RC, footing, slab, stair, wall, seismic detail, connection and deflection checks in one go")}</span>}
          {checkBusy && <span className="text-ink-400">{tr("โมเดลที่มีพื้นหลายแผ่นอาจใช้ 10 ถึง 20 วินาที", "A model with many slabs can take 10 to 20 seconds")}</span>}
        </div>
        {checkError && <div className="rounded-md border border-red-500/40 bg-red-500/10 px-2.5 py-1.5 text-red-200">{checkError}</div>}
        {check && (
          <>
            <table className="w-full">
              <thead className="text-left text-ink-400"><tr><th className="font-medium">{tr("ส่วน", "Part")}</th><th className="font-medium">{tr("ผล", "Result")}</th><th className="text-right font-medium">{tr("จำนวน", "Items")}</th><th className="whitespace-nowrap font-medium">{tr("แรง / กำลัง", "Demand / capacity")}</th><th className="font-medium">{tr("จุดที่ควบคุม", "Governing item")}</th></tr></thead>
              <tbody>{check.rows.map((r) => <Row key={r.label} r={r} />)}</tbody>
            </table>
            {check.errors.map((e) => <div key={e} className="mt-1 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-amber-200">{tr("ไม่ได้ตรวจ", "Not checked")}: {e}</div>)}
          </>
        )}
      </div>
      <div className="w-[320px] shrink-0">
        <div className="mb-1 text-[13px] font-semibold text-ink-100">{tr("สิ่งที่ยังขาด", "Still to add")}</div>
        {check && !check.todo.length ? <div className="text-ink-300">{tr("โมเดลมีลม แผ่นดินไหว จุดต่อ และเสาเข็มแล้ว", "Wind, seismic, connections and piles are in the model")}</div>
          : (check?.todo ?? (["wind", "seismic", "connections"] as const).map((key) => ({ key, text: "" }))).map((t) => (
            <button key={t.key} type="button" className="flex w-full items-start gap-2 rounded-md px-1.5 py-1.5 text-left leading-snug text-ink-300 hover:bg-ink-800" onClick={() => set({ dialog: t.key })}>
              <Icon name={TODO[t.key][0]} size={19} className="mt-px text-ink-200" /><span><b className="font-semibold text-ink-100">{tp(TODO[t.key][1])}</b>{t.text && <span className="block text-[12px]">{todoText(t)}</span>}</span>
            </button>
          ))}
        {check && (
          <>
            <div className="mb-1 mt-2.5 text-[13px] font-semibold text-ink-100">{tr("ออกเอกสารต่อ", "Next: documents")}</div>
            <div className="flex flex-wrap gap-1">{["report", "drawings", "boq", "barlist", "columnloads"].map((id) => { const c = command(id); return <button key={id} className="btn flex items-center gap-1.5 !px-2" title={c.hint && tp(c.hint)} onClick={() => runCommand(c)}><Icon name={c.icon} size={16} />{tp(c.short ?? c.label)}</button>; })}</div>
          </>
        )}
        <div className="mt-2.5 text-[11.5px] leading-snug text-ink-400">{tr("ผ่าน = ข้อที่ตรวจในแต่ละส่วนไม่เกิน 1.00 ไม่ได้แปลว่าทั้งโครงสร้างปลอดภัย ให้อ่านหมายเหตุและส่วนที่ไม่ครอบคลุมด้วย", "PASS means the checks of each design panel are at or below 1.00. It is not a statement that the structure is safe: read the notes and the items not covered.")}</div>
      </div>
    </div>
  );
}
