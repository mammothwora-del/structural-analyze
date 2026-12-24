/** Right panel for a slab or a wall: thickness, loads, FEM results. */
import { useEffect, useState } from "react";
import { combinedResult } from "../../lib/combine";
import { deleteSelected } from "../../lib/commands";
import { tr } from "../../lib/lang";
import { shownName } from "../../lib/names";
import { surfaceStress } from "../../lib/shells";
import type { Model, Results } from "../../lib/types";
import { useStore, useU } from "../../store";
import { Group } from "../ui";
import { Actions, AddGroup, Assumed, Calc, Edit, Go, LoadsOn, Note, Row, useCase } from "./parts";

/** Thickness and concrete of a slab or wall panel, for one panel or for all of its level that are like it. */
function PanelEdit({ model, kind, id }: { model: Model; kind: "slab" | "wall"; id: string }) {
  const u = useU();
  const { editModel } = useStore();
  const list = (m: Model) => (kind === "slab" ? m.slabs : m.walls ?? []);
  const p = list(model).find((x) => x.id === id)!;
  const alike = list(model).filter((x) => x.level === p.level && x.thickness === p.thickness && x.material === p.material).map((x) => x.id);
  const [all, setAll] = useState(false);
  const shown = String(+u.c("dim", p.thickness).toFixed(2));
  const [t, setT] = useState(shown);
  useEffect(() => setT(shown), [shown, id]);
  const change = (v: { thickness?: number; material?: string; density?: number }) => { const ids = new Set(all ? alike : [id]); editModel((m) => { for (const x of list(m)) if (ids.has(x.id)) Object.assign(x, v); }); };
  const done = () => { const v = u.si("dim", parseFloat(t)); if (v >= 0.03 && v <= 3 && t !== shown) change({ thickness: v }); else setT(shown); };
  return (
    <>
      <Edit k={`${tr("ความหนา", "Thickness")} (${u.u("dim")})`}>
        <input aria-label={tr("ความหนา", "Thickness")} className="input num !w-32 text-right" value={t} onChange={(e) => setT(e.target.value)} onBlur={done} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
      </Edit>
      <Edit k={tr("วัสดุ", "Material")}>
        <select aria-label={tr("วัสดุ", "Material")} className="input !w-44" value={p.material ?? ""} onChange={(e) => change({ material: e.target.value, density: model.materials[e.target.value].density })}>
          {!p.material && <option value="">{tr("คอนกรีตค่าเริ่มต้น", "default concrete")}</option>}
          {Object.keys(model.materials).filter((k) => model.materials[k].kind === "concrete" || k === p.material).map((k) => <option key={k} value={k}>{model.materials[k].name}</option>)}
        </select>
      </Edit>
      {alike.length > 1 && <label className="flex cursor-pointer items-center gap-2 py-1.5 text-[12px] text-ink-300"><input type="checkbox" className="accent-sky-400" checked={all} onChange={(e) => setAll(e.target.checked)} />{tr(`เปลี่ยนทั้ง ${alike.length} แผ่นที่เหมือนกันในชั้นนี้`, `Change all ${alike.length} like it on this level`)}</label>}
    </>
  );
}

const trash = (): ["trash", string, string, () => void, boolean] => ["trash", tr("ลบ", "Delete"), tr("ลบแผ่นนี้ (Del)", "Delete this panel (Del)"), deleteSelected, true];

export function SlabPanel({ model, results, id }: { model: Model; results: Results | null; id: string }) {
  const u = useU();
  const { editModel, notify, set } = useStore();
  const s = model.slabs.find((x) => x.id === id)!;
  const t = results?.tributary[id];
  const [q, setQ] = useState(5);
  const [c, pickCase] = useCase(model);
  const own = model.loads.filter((l) => l.kind === "area" && (l.slabs ?? [l.slab]).includes(id)).length, unit = u.u("areaLoad");
  return (
    <div>
      {s.label && <div className="text-[12.5px] leading-snug text-ink-300">{shownName(s.label)}</div>}
      <Actions items={[
        ["nodeload", tr("ใส่น้ำหนัก", "Add load"), tr("ใส่น้ำหนักแผ่บนพื้นนี้", "Add an area load on this slab"), () => useStore.getState().focusOn("addload")],
        ["rc", tr("เหล็กเสริมพื้น", "Slab bars"), tr("ออกแบบเหล็กเสริมพื้น คสล.", "Design the bars of the RC slabs"), () => set({ dialog: "rebar", rebarTab: "slabs" })],
        trash(),
      ]} />
      <Group id="part.size" icon="slab" title={tr("ความหนาและวัสดุ", "Thickness and material")} sum={u.w("dim", s.thickness)}>
        <PanelEdit model={model} kind="slab" id={id} />
        <Edit k={tr("การถ่ายแรง", "Span type")}>
          <select aria-label={tr("การถ่ายแรง", "Span type")} className="input !w-44" value={s.span_type ?? "auto"} onChange={(e) => editModel((m) => { m.slabs.find((x) => x.id === id)!.span_type = e.target.value; })}>
            <option value="auto">{tr("อัตโนมัติ (ยาว/สั้น ≤ 2 สองทาง)", "auto (ratio ≤ 2: two-way)")}</option><option value="two-way">{tr("สองทาง", "two-way")}</option><option value="one-way">{tr("ทางเดียว", "one-way")}</option>
          </select>
        </Edit>
      </Group>
      <AddGroup sum={own ? tr(`${own} รายการ`, `${own} item${own > 1 ? "s" : ""}`) : undefined}>
        <LoadsOn model={model} slab={id} />
        <div className="mt-2.5 space-y-1.5 rounded-md bg-ink-800/60 p-2">
          {pickCase}
          <label className="block text-[12px] text-ink-300">{tr("น้ำหนักแผ่ ลงล่าง", "Area load, downward")} ({unit})<input className="input num mt-0.5" type="number" value={q} onChange={(e) => setQ(+e.target.value)} /></label>
          <button className="btn-primary w-full" disabled={!q} onClick={() => {
            editModel((m) => { m.loads.push({ case: c, kind: "area", slab: id, q: u.si("areaLoad", q), label: `Area load ${q} ${unit}` }); });
            notify("ok", tr(`ใส่ ${q} ${unit} ใน ${c} ให้พื้น ${id} แล้ว`, `Added ${q} ${unit} in ${c} to slab ${id}`));
          }}>{tr(`ใส่ ${q} ${unit}`, `Add ${q} ${unit}`)}</button>
        </div>
      </AddGroup>
      {results?.slab_model === "shell" && <PanelResults model={model} results={results} id={id} />}
      {t && results?.slab_model !== "shell" && <Group id="part.trib" icon="loadpath" title={tr("แบ่งแรงลงคาน", "Load to the beams")}>
        <div className="mb-1"><Assumed t={tr("พื้นที่รับแรง ไม่ใช่ FEM", "TRIBUTARY (NOT FEM)")} /></div>
        <Row k={tr("ขนาดแผ่น", "Panel")} v={`${u.f("length", t.lx, 2)} × ${u.f("length", t.ly, 2)} ${u.u("length")}, ${t.mode}`} />
        {t.edges.map((e) => (
          <Row key={e.edge} k={<>{tr("ขอบ", "Edge")} {e.edge + 1}: {e.segments.length ? e.segments.map((g, k) => <span key={k}>{k > 0 && ", "}<Go kind="element" id={g.element} /></span>) : <b className="text-amber-300">{tr("ไม่มีคานรับ", "no beam")}</b>}</>} v={`${(e.fraction * 100).toFixed(1)} %`} />
        ))}
        <Note>{tr("แบ่งตามแนวแตก 45° แรงดัดในพื้นไม่ได้วิเคราะห์ในแบบนี้ ส่วนผลของคานและเสาตรงตามแรงที่แบ่งลงไป ถ้าต้องการคำนวณพื้นให้เลือก Shell FEM ตอนสร้างอาคาร", "45° yield-line tributary areas. Slab bending is not analysed in this mode; beam and column results are exact for these transferred loads. Choose Shell FEM in the building template for a calculated slab.")}</Note>
      </Group>}
    </div>
  );
}

export function WallPanel({ model, results, id }: { model: Model; results: Results | null; id: string }) {
  const u = useU(), { set } = useStore();
  const w = model.walls?.find((x) => x.id === id);
  if (!w) return null;
  return (
    <div>
      {w.label && <div className="text-[12.5px] leading-snug text-ink-300">{shownName(w.label)}</div>}
      <Actions items={[
        ["wall", tr("เหล็กเสริมผนัง", "Wall bars"), tr("ออกแบบเหล็กเสริมผนัง คสล.", "Design the bars of the RC walls"), () => set({ dialog: "rebar", rebarTab: "walls" })],
        ["wallfooting", tr("ฐานรากผนัง", "Wall footing"), tr("ออกแบบฐานรากแถบใต้ผนัง", "Design the strip footing under the wall"), () => set({ dialog: "rebar", rebarTab: "wall_footings" })],
        trash(),
      ]} />
      <Group id="part.size" icon="wall" title={tr("ความหนาและวัสดุ", "Thickness and material")} sum={u.w("dim", w.thickness)}>
        <PanelEdit model={model} kind="wall" id={id} />
        <Row k={tr("มุม", "Corners")} v={w.corners.join(", ")} />
        <Row k={tr("ฐานรองรับ", "Base support")} v={w.base_support ?? tr("วางบนผนังหรือคานด้านล่าง", "on the wall or beam below")} />
      </Group>
      {results && <WallBase results={results} model={model} id={id} />}
      {results && <PanelResults model={model} results={results} id={id} />}
    </div>
  );
}

/** Force of a wall on the ground between the supports of the model: what a strip footing under it has to take. */
function WallBase({ model, results, id }: { model: Model; results: Results; id: string }) {
  const u = useU();
  const { loadSel } = useStore();
  const nodes = results.mesh?.wall_base?.[id], res = combinedResult(model, results, loadSel);
  if (!nodes?.length || !res) return null;
  const sum = (k: number) => nodes.reduce((s, n) => s + (res.reactions[n]?.[k] ?? 0), 0);
  return (
    <Group id="part.wallbase" icon="reaction" title={tr("แรงลงดิน", "Force on the ground")} tag={<Calc />} sum={u.w("force", sum(2))}>
      <Row k={tr("แนวดิ่ง ลงล่าง", "Vertical, down")} v={u.f("force", sum(2))} unit={u.u("force")} />
      <Row k={tr("แนวราบ x", "Horizontal x")} v={u.f("force", sum(0))} unit={u.u("force")} />
      <Row k={tr("แนวราบ y", "Horizontal y")} v={u.f("force", sum(1))} unit={u.u("force")} />
      <Note>{loadSel}. {tr("ปลายผนังที่ตั้งบนฐานรองรับของเสา คิดรวมในแรงปฏิกิริยาของฐานนั้น ไม่รวมในค่านี้", "The ends of the wall that stand on a column support are in the reaction of that support, not in this force.")}</Note>
    </Group>
  );
}

/** FEM results of one slab or wall panel (nodal-averaged shell resultants). */
function PanelResults({ model, results, id }: { model: Model; results: Results; id: string }) {
  const u = useU();
  const { loadSel } = useStore();
  const res = combinedResult(model, results, loadSel);
  const info = results.mesh?.groups[id];
  const rows = res?.panel_results?.[id];
  if (!res || !info || !rows) return null;
  const ext = (k: number) => { let lo = Infinity, hi = -Infinity; for (const r of rows) { lo = Math.min(lo, r[k]); hi = Math.max(hi, r[k]); } return [lo, hi]; };
  const umax = Math.max(...info.nodes.map((n) => { const d = res.displacements[n] ?? [0, 0, 0]; return Math.hypot(d[0], d[1], d[2]); }));
  const uz = Math.min(...info.nodes.map((n) => (res.displacements[n] ?? [0, 0, 0])[2]));
  const vm = Math.max(...rows.map((r) => { const s = surfaceStress(r, info.t); return Math.max(s.top.vm, s.bottom.vm); }));
  const transfers = Object.entries(res.panel_transfer ?? {}).map(([eid, per]) => [eid, per[id]] as const).filter(([, f]) => f).sort((a, b) => a[1]![2] - b[1]![2]);
  const tot = transfers.reduce((s, [, f]) => s + f![2], 0);
  const ax = (k: number) => info.axes[k].map((v) => (Math.abs(v) < 1e-9 ? 0 : v)).map((v) => v.toFixed(2)).join(", ");
  const R = ({ k, i, kind }: { k: string; i: number; kind: Parameters<typeof u.f>[0] }) => { const [lo, hi] = ext(i); return <Row k={k} v={`${u.f(kind, lo)} / ${u.f(kind, hi)}`} unit={u.u(kind)} />; };
  return (
    <>
      <Group id="part.shell" icon="stress" title={tr("ผลวิเคราะห์ FEM", "FEM results")} tag={<Calc />} sum={loadSel}>
        <div className="mb-0.5 flex justify-between text-[12px] text-ink-400"><span>{loadSel}</span><span>{tr("น้อยสุด / มากสุด", "min / max")}</span></div>
        <Row k={tr("เคลื่อนที่มากสุด |u|", "Largest movement |u|")} v={u.f("disp", umax)} unit={u.u("disp")} />
        {info.kind === "slab" && <Row k={tr("แอ่นลงมากสุด uz", "Largest sag uz")} v={u.f("disp", uz)} unit={u.u("disp")} />}
        <R k={tr("โมเมนต์ mx", "Moment mx")} i={3} kind="momentPerLen" />
        <R k={tr("โมเมนต์ my", "Moment my")} i={4} kind="momentPerLen" />
        <R k={tr("โมเมนต์บิด mxy", "Twist mxy")} i={5} kind="momentPerLen" />
        <R k={tr("แรงในระนาบ nx", "In-plane nx")} i={0} kind="forcePerLen" />
        <R k={tr("แรงในระนาบ ny", "In-plane ny")} i={1} kind="forcePerLen" />
        <R k={tr("แรงเฉือน vx", "Shear vx")} i={6} kind="forcePerLen" />
        <R k={tr("แรงเฉือน vy", "Shear vy")} i={7} kind="forcePerLen" />
        <Row k={tr("หน่วยแรง σv มากสุด", "σv max (top/bottom)")} v={u.f("stress", vm / 1000)} unit={u.u("stress")} />
        <Note>{tr(`ค่าต่อความกว้างหนึ่งหน่วย แกน x = [${ax(0)}], y = [${ax(1)}], z = [${ax(2)}] ค่า m บวก = ผิวด้าน −z รับแรงดึง (พื้นแอ่นลง) เฉลี่ยที่จุดต่อของตาข่าย ${info.quads.length} ชิ้น ค่าสูงสุดตรงมุมเว้าและจุดรองรับขึ้นกับความละเอียดของตาข่าย ค่านี้ยังไม่ใช่การตรวจออกแบบ`,
          `Per unit width, local axes x = [${ax(0)}], y = [${ax(1)}], z = [${ax(2)}]. m positive = tension at the −z face (sagging for a slab). Averaged at the nodes of a mesh of ${info.quads.length} elements; peaks at re-entrant corners and point supports are mesh-dependent. No design check is made.`)}</Note>
      </Group>
      {transfers.length > 0 && <Group id="part.shellout" icon="loadpath" title={tr("แรงที่ส่งลงคานและเสา", "Load to the members")} open={false} tag={<Calc />} sum={u.w("force", -tot)}>
        {transfers.slice(0, 12).map(([eid, f]) => <Row key={eid} k={<Go kind="element" id={eid} />} v={u.f("force", -f![2])} unit={u.u("force")} />)}
        <Row k={tr("รวมตามแนวชิ้นส่วน", "Total along members")} v={u.f("force", -tot)} unit={u.u("force")} />
        <Note>{tr("แรงแนวดิ่ง ลงล่างเป็นบวก ที่จุดต่อของตาข่ายตามแนวชิ้นส่วน ส่วนที่เหลือลงที่มุมแผ่นซึ่งเป็นจุดที่คานกับเสามาเจอกัน", "Vertical component (down is positive) of the shell forces at the mesh nodes along each member. The rest goes directly into the panel corners, where beams and columns meet.")}</Note>
      </Group>}
    </>
  );
}
