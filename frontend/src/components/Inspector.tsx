/** Right panel: the part that is selected in the 3D view, or how far the job is while nothing is selected. */
import { command, deleteSelected, runCommand } from "../lib/commands";
import { tr } from "../lib/lang";
import { shownName } from "../lib/names";
import { nextAction } from "../lib/steps";
import type { Model } from "../lib/types";
import { useStore, useU } from "../store";
import { BulkDesign, BulkSection, QuickSelect } from "./BulkEdit";
import { Icon, type IconName } from "./icons";
import { AddMemberLoad, EndReleases, memberKind, MemberPanel } from "./inspector/member";
import { NodePanel } from "./inspector/node";
import { SlabPanel, WallPanel } from "./inspector/panel";
import { Actions, AddGroup, Row } from "./inspector/parts";
import { FoldedEdge, Group, Key, PanelHead, Spinner } from "./ui";

export function Inspector() {
  const { model, results, selection, multi, resultsStale, rightOpen, view, set } = useStore();
  if (!model) return null;
  const usable = results && !resultsStale ? results : null;
  const els = multi.filter((id) => model.elements.some((e) => e.id === id)), nodes = multi.filter((id) => model.nodes.some((n) => n.id === id));
  const id = selection?.id ?? "";
  let head: [IconName, string] = ["info", tr("ภาพรวมของงาน", "Overview")], body = <Overview model={model} />, picked = true;
  if (nodes.length === 2 && !els.length) [head, body] = [["dims", tr("เลือกไว้ 2 จุด", "2 nodes selected")], <NodePanel key={nodes[1]} model={model} results={usable} id={nodes[1]} />];
  else if (multi.length > 1) [head, body] = [["boxselect", tr(`เลือกไว้ ${els.length} ชิ้น`, `${els.length} members selected`)], <MultiPanel model={model} els={els} />];
  else if (selection?.kind === "element" && model.elements.some((e) => e.id === id)) { const [icon, name] = memberKind(model, id); [head, body] = [[icon, `${name} ${id}`], <MemberPanel model={model} results={usable} id={id} />]; }
  else if (selection?.kind === "node" && model.nodes.some((n) => n.id === id)) [head, body] = [["dims", `${tr("จุดต่อ", "Node")} ${id}`], <NodePanel model={model} results={usable} id={id} />];
  else if (selection?.kind === "slab" && model.slabs.some((x) => x.id === id)) [head, body] = [["slab", `${tr("พื้น", "Slab")} ${id}`], <SlabPanel model={model} results={usable} id={id} />];
  else if (selection?.kind === "wall" && model.walls?.some((x) => x.id === id)) [head, body] = [["wall", `${tr("ผนัง", "Wall")} ${id}`], <WallPanel model={model} results={usable} id={id} />];
  else picked = false;
  // the documents and the full-page views do not need it
  if (view !== "3d") return null;
  if (!rightOpen) return <FoldedEdge side="right" icon={head[0]} title={head[1]} />;
  return (
    <aside aria-label={head[1]} className="flex w-[312px] shrink-0 flex-col border-l border-ink-800 bg-ink-900 max-[1300px]:w-[284px]">
      <PanelHead icon={head[0]} title={head[1]} side="right">
        {picked && <button type="button" title={tr("เลิกเลือก (Esc)", "Clear the selection (Esc)")} aria-label={tr("เลิกเลือก", "Clear the selection")} className="rounded p-1 text-ink-400 hover:bg-ink-800 hover:text-ink-100" onClick={() => set({ selection: null, multi: [], trace: null })}><Icon name="close" size={14} /></button>}
      </PanelHead>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4 pt-2.5">{body}</div>
    </aside>
  );
}

/** Nothing selected: what the model is, what to do next, the members that are used the most. */
function Overview({ model }: { model: Model }) {
  const s = useStore(), u = useU();
  const next = nextAction(s);
  const xs = model.nodes.map((n) => n.x), ys = model.nodes.map((n) => n.y), zs = model.nodes.map((n) => n.z);
  const span = (a: number[]) => (a.length ? Math.max(...a) - Math.min(...a) : 0);
  const worst = Object.entries({ ...(s.steel?.members ?? {}), ...Object.fromEntries(Object.entries(s.rc?.members ?? {}).filter(([, m]) => m.util != null)) })
    .filter(([id, m]) => m.util != null && model.elements.some((e) => e.id === id)).map(([id, m]) => [id, m.util!] as const).sort((a, b) => b[1] - a[1]).slice(0, 6);
  return (
    <>
      <div className="text-[12.5px] leading-relaxed text-ink-300">{tr("คลิกเสา คาน พื้น หรือจุดต่อในภาพ 3 มิติ แล้วขนาด แรง และผลตรวจของชิ้นนั้นจะมาอยู่ตรงนี้", "Click a column, beam, slab or node in the 3D view. Its size, forces and checks then show here.")}</div>
      {next && (
        <div className="mt-3 rounded-md border border-accent/40 bg-accent/10 p-3">
          <div className="text-[13px] font-semibold text-ink-100">{next === "analyze" ? (s.resultsStale ? tr("โมเดลเปลี่ยนแล้ว ผลเดิมใช้ไม่ได้", "The model changed: the old results no longer apply") : tr("โมเดลพร้อมวิเคราะห์", "Ready for the analysis")) : tr("วิเคราะห์แล้ว ขั้นต่อไปคือตรวจ", "Analyzed. Next: the checks")}</div>
          <div className="mb-2 mt-0.5 text-[12px] leading-snug text-ink-300">{next === "analyze" ? tr("คำนวณแรง การเสียรูป และแรงลงฐานของทุกกรณีน้ำหนัก", "Forces, movements and reactions for every load case") : tr("ตรวจกำลังของทุกส่วนตามมาตรฐานของโมเดล", "Strength of every part to the model's standard")}</div>
          <button className="btn-primary flex w-full items-center justify-center gap-2" disabled={s.busy || s.checkBusy} onClick={() => runCommand(command(next === "analyze" ? "analyze" : "checkall"))}>
            {s.busy || s.checkBusy ? <Spinner /> : <Icon name={next === "analyze" ? "play" : "checkall"} size={18} mono />}{next === "analyze" ? tr("วิเคราะห์", "Analyze") : tr("ตรวจทั้งหมด", "Check all")}<span className="text-[11.5px] font-normal">{next === "analyze" ? "F5" : "F6"}</span>
          </button>
        </div>
      )}
      <div className="mt-3">
        {worst.length > 0 && s.mode !== "design" && (
          <Group id="over.worst" icon="checkall" title={tr("ชิ้นที่รับแรงใกล้ขีดจำกัดที่สุด", "Closest to the limit")}>
            {worst.map(([id, v]) => (
              <button key={id} type="button" className="flex w-full items-center gap-2 rounded px-1 py-1 text-left text-[12.5px] hover:bg-ink-800" onClick={() => s.set({ selection: { kind: "element", id }, multi: [] })}>
                <Icon name={memberKind(model, id)[0]} size={17} /><span className="w-[92px] truncate text-ink-200">{id}</span>
                <span className="h-[5px] flex-1 overflow-hidden rounded-full bg-ink-700"><span className={`block h-full ${v > 1 ? "bg-red-400" : v > 0.9 ? "bg-amber-400" : "bg-emerald-400"}`} style={{ width: `${Math.min(100, v * 100)}%` }} /></span>
                <b className={`num w-9 text-right font-semibold ${v > 1 ? "text-red-300" : v > 0.9 ? "text-amber-300" : "text-ink-100"}`}>{v.toFixed(2)}</b>
              </button>
            ))}
          </Group>
        )}
        <Group id="over.job" icon="building" title={tr("โมเดลนี้", "This model")} sum={shownName(model.name)}>
          <div className="mb-1 text-[12.5px] leading-snug text-ink-200">{shownName(model.name)}</div>
          <Row k={tr("แนว X × แนว Y × สูง", "X × Y × height")} v={`${u.f("length", span(xs), 1)} × ${u.f("length", span(ys), 1)} × ${u.f("length", span(zs), 1)}`} unit={u.u("length")} />
          <Row k={tr("เสา คาน ค้ำยัน", "Members")} v={model.elements.length} />
          {model.slabs.length > 0 && <Row k={tr("แผ่นพื้น", "Slab panels")} v={model.slabs.length} />}
          {!!model.walls?.length && <Row k={tr("ผนัง", "Walls")} v={model.walls.length} />}
          <Row k={tr("ฐานรองรับ", "Supports")} v={model.supports.length} />
          <Row k={tr("กรณี / ชุดรวมน้ำหนัก", "Load cases / combinations")} v={`${model.load_cases.length} / ${model.combinations.length}`} />
        </Group>
        {model.elements.length > 0 && <Group id="over.pick" icon="boxselect" title={tr("เลือกหลายชิ้นพร้อมกัน", "Select many members")}><QuickSelect model={model} /></Group>}
        <Group id="over.keys" icon="help" title={tr("ปุ่มลัด", "Keyboard")} open={false}>
          {([["F5", tr("วิเคราะห์", "Analyze")], ["F6", tr("ตรวจทั้งหมด", "Check all")], ["Ctrl K", tr("ค้นหาคำสั่ง", "Search the commands")], ["1 – 9", tr("เปลี่ยนมุมมองผล", "Change what the 3D view shows")], ["B", tr("ลากกรอบเลือก", "Box select")], ["Ctrl A", tr("เลือกทุกชิ้นที่เห็น", "Select all members shown")], ["Shift", tr("ค้างไว้แล้วคลิก เพื่อเลือกเพิ่ม", "Hold and click to add to the selection")], ["Del", tr("ลบที่เลือก", "Delete the selection")], ["Ctrl Z", tr("ย้อนกลับ", "Undo")], ["Ctrl S", tr("บันทึกโปรเจกต์", "Save the project")]] as const)
            .map(([k, t]) => <div key={k} className="flex items-center justify-between border-b border-ink-800/80 py-1 text-[12.5px] text-ink-300"><span>{t}</span><Key>{k}</Key></div>)}
        </Group>
      </div>
    </>
  );
}

function MultiPanel({ model, els }: { model: Model; els: string[] }) {
  const { editModel, set, focusOn } = useStore();
  const key = els.join(",");
  const steel = els.some((id) => model.materials[model.sections[model.elements.find((e) => e.id === id)?.section ?? ""]?.material ?? ""]?.kind === "steel");
  return (
    <div>
      <div className="flex max-h-[68px] flex-wrap gap-1 overflow-y-auto">{els.map((e) => <button key={e} type="button" className="rounded bg-ink-800 px-1.5 py-0.5 text-[12px] text-ink-200 hover:bg-ink-700" title={tr("ดูเฉพาะชิ้นนี้", "Look at this one")} onClick={() => set({ selection: { kind: "element", id: e }, multi: [] })}>{e}</button>)}</div>
      <Actions items={[
        ["isolate", tr("ดูเฉพาะที่เลือก", "Isolate"), tr("ซ่อนชิ้นอื่นทั้งหมด", "Hide all other members"), () => set({ isolated: els })],
        ["nodeload", tr("ใส่น้ำหนัก", "Add load"), tr("ใส่น้ำหนักเท่ากันให้ทุกชิ้นที่เลือก", "The same load on every selected member"), () => focusOn("addload")],
        ["trash", tr("ลบทั้งหมด", "Delete all"), tr("ลบทุกชิ้นที่เลือก (Del)", "Delete the selected members (Del)"), deleteSelected, true],
      ]} />
      <Group id="many.size" icon="section" title={tr("ขนาดและวัสดุ", "Size and material")}>
        <BulkSection key={key} model={model} ids={els} />
        <label className="mt-2.5 block text-[12px] text-ink-300">{tr("หรือใช้หน้าตัดที่มีอยู่แล้ว", "Or give them a section that is there")}
          <select className="input mt-0.5" value="" onChange={(e) => e.target.value && editModel((m) => { for (const x of m.elements) if (els.includes(x.id)) x.section = e.target.value; })}>
            <option value="" disabled>{tr("เลือกหน้าตัด", "Choose a section")}</option>
            {Object.entries(model.sections).map(([k, s]) => <option key={k} value={k}>{k} – {s.name}</option>)}
          </select>
        </label>
      </Group>
      {steel && <Group id="many.steel" icon="checkall" title={tr("ค่าที่ใช้ตรวจเหล็ก", "Steel design settings")} open={false}><BulkDesign key={key} model={model} ids={els} /></Group>}
      {els.length > 0 && <AddGroup><AddMemberLoad model={model} ids={els} /></AddGroup>}
      {els.length > 0 && <EndReleases ids={els} />}
      <Group id="many.pick" icon="boxselect" title={tr("เปลี่ยนชิ้นที่เลือก", "Change the selection")} open={false}><QuickSelect model={model} compact /></Group>
    </div>
  );
}
