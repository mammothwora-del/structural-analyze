/** Right panel for a node: place, support, movement, reaction, load. */
import { useState } from "react";
import { KIND, makeMembers } from "../../drawStore";
import { combinedResult, factorsFor } from "../../lib/combine";
import { fmt } from "../../lib/display";
import { fits } from "../../lib/draw";
import { supportPressure } from "../../lib/footing";
import { tp, tr } from "../../lib/lang";
import type { Model, Results, Vec3 } from "../../lib/types";
import { useStore, useU } from "../../store";
import { Group } from "../ui";
import { supportLabel } from "./member";
import { AddGroup, Assumed, Calc, Edit, Go, Note, Row, useCase } from "./parts";

export function NodePanel({ model, results, id }: { model: Model; results: Results | null; id: string }) {
  const u = useU();
  const { loadSel, editModel, multi, selectMembers, notify } = useStore();
  const [F, setF] = useState([0, 0, -50]);
  const [c, pickCase] = useCase(model);
  const n = model.nodes.find((x) => x.id === id);
  if (!n) return null;
  const sup = model.supports.find((s) => s.node === id);
  const res = results ? combinedResult(model, results, loadSel) : null;
  const d = res?.displacements[id], r = res?.reactions[id];
  const dlf = factorsFor(model, loadSel)["DL"] ?? 0;
  const fp = r && sup?.footing ? supportPressure(model, id, r, sup.footing, dlf) : null;
  const joined = model.elements.filter((e) => e.i === id || e.j === id);
  const here = model.loads.map((l, k) => ({ l, k })).filter(({ l }) => l.kind === "nodal" && l.node === id);
  return (
    <div>
      <div className="mb-2.5 text-[12.5px] text-ink-300">{[n.grid && `${tr("แนว", "Grid")} ${n.grid}`, n.level !== undefined && `${tr("ชั้น", "Level")} ${n.level}`].filter(Boolean).join(", ")}</div>
      {multi.length === 2 && <Group id="node.join" icon="beam" title={tr("ต่อสองจุดด้วยชิ้นส่วน", "Join the two nodes")}>
        <div className="flex flex-wrap gap-1">
          {(["column", "beam", "brace", "truss"] as const).map((k) => {
            const [a, b] = multi.map((x) => { const q = model.nodes.find((v) => v.id === x); return q ? ([q.x, q.y, q.z] as Vec3) : null; });
            return a && b && fits(k, a, b) ? <button key={k} className="btn" onClick={() => { const made = makeMembers([{ a, b }], k); if (made.length) selectMembers(made); }}>{tp(KIND[k])}</button> : null;
          })}
        </div>
        <Note>{multi[0]} – {multi[1]}, {tr("ใช้ขนาดที่เลือกไว้ในแถบวาด", "with the size chosen in the drawing toolbar")}</Note>
      </Group>}
      <Group id="node.place" icon="dims" title={tr("ตำแหน่งและฐานรองรับ", "Place and support")}>
        <Row k="X, Y, Z" v={`${u.f("length", n.x, 3)}, ${u.f("length", n.y, 3)}, ${u.f("length", n.z, 3)}`} unit={u.u("length")} />
        <Edit k={tr("ฐานรองรับ", "Support")}>
          <select aria-label={tr("ฐานรองรับ", "Support")} className="input !w-40" value={sup ? (sup.dofs ? "custom" : sup.type ?? "fixed") : "none"} onChange={(e) => editModel((m) => {
            const v = e.target.value;
            m.supports = m.supports.filter((s) => s.node !== id || v !== "none");
            const s = m.supports.find((s) => s.node === id);
            if (s && v !== "none") { if (v === "custom") return; s.type = v as "fixed"; delete s.dofs; delete s.lateral; }
            else if (!s && v !== "none") m.supports.push({ node: id, type: v as "fixed", footing: { B: 2, L: 2, t: 0.6 } });
          })}>
            <option value="none">{tr("ไม่มี", "none")}</option><option value="fixed">{tr("ยึดแน่น", "fixed")}</option><option value="pinned">{tr("หมุนได้", "pinned")}</option><option value="roller">{tr("ล้อเลื่อน", "roller")}</option>
            {sup?.dofs && <option value="custom">{supportLabel(sup)}</option>}
          </select>
        </Edit>
        {joined.length > 0 && <Row k={tr("ชิ้นที่ต่อ", "Members")} v={joined.slice(0, 8).map((e, k) => <span key={e.id}>{k > 0 && ", "}<Go kind="element" id={e.id} /></span>)} />}
      </Group>
      {r && <Group id="node.reaction" icon="reaction" title={tr("แรงลงฐาน", "Support reaction")} tag={<Calc />} sum={u.w("force", r[2])}>
        {["Rx", "Ry", "Rz"].map((k, i) => <Row key={k} k={k} v={u.f("force", r[i])} unit={u.u("force")} />)}
        {["Mx", "My", "Mz"].map((k, i) => <Row key={k} k={k} v={u.f("moment", r[i + 3])} unit={u.u("moment")} />)}
        <Note>{loadSel}</Note>
      </Group>}
      {fp && sup?.footing && <Group id="node.footing" icon="footing" title={tr(`ฐานราก ${sup.footing.B}×${sup.footing.L}×${sup.footing.t} ม.`, `Footing ${sup.footing.B}×${sup.footing.L}×${sup.footing.t} m`)} sum={u.w("soil", fp.qmax)}>
        <div className="mb-1"><Assumed t={tr("สมมติฐานแข็งเกร็ง", "RIGID FOOTING")} /></div>
        <Row k={tr("แรงลงดิน รวมน้ำหนักฐาน", "N on soil (with the footing)")} v={u.f("force", fp.N)} unit={u.u("force")} />
        <Row k={tr("แรงดันดิน มากสุด / น้อยสุด", "Soil pressure, max / min")} v={`${u.f("soil", fp.qmax)} / ${u.f("soil", fp.qmin)}`} unit={u.u("soil")} />
        <Row k={tr("ระยะเยื้อง ex / ey", "Eccentricity ex / ey")} v={`${u.f("dim", fp.ex, 0)} / ${u.f("dim", fp.ey, 0)}`} unit={u.u("dim")} />
        <Row k={tr("แรงดัน / ที่ยอมให้ (ผู้ใช้ตั้ง)", "q max / allowable (user)")} v={fmt(fp.qmax / model.settings.allowable_bearing, 3)} />
        {fp.uplift && <div className="mt-1 text-[12px] text-fuchsia-300">{tr("ฐานยกตัวบางส่วน สูตรที่ถือว่าฐานสัมผัสดินเต็มแผ่นใช้ไม่ได้", "Uplift: part of the footing loses contact, so the full-contact formula is not valid")}</div>}
      </Group>}
      {d && <Group id="node.move" icon="deform" title={tr("การเคลื่อนที่", "Movement")} tag={<Calc />} open={!r} sum={u.w("disp", Math.hypot(d[0], d[1], d[2]))}>
        {["ux", "uy", "uz"].map((k, i) => <Row key={k} k={k} v={u.f("disp", d[i], 3)} unit={u.u("disp")} />)}
        {["rx", "ry", "rz"].map((k, i) => <Row key={k} k={k} v={fmt(d[i + 3] * 1000, 4)} unit="mrad" />)}
      </Group>}
      <AddGroup sum={here.length || undefined}>
        {here.map(({ l, k }) => <Row key={k} k={<><b className="font-semibold text-ink-200">{l.case}</b> {l.label}</>} v={<button type="button" className="text-red-300 hover:underline" onClick={() => editModel((m) => { m.loads.splice(k, 1); })}>{tr("เอาออก", "Remove")}</button>} />)}
        <div className="mt-1.5 space-y-1.5 rounded-md bg-ink-800/60 p-2">
          {pickCase}
          <div className="grid grid-cols-3 gap-1.5">
            {["Fx", "Fy", "Fz"].map((k, i) => <label key={k} className="block text-[12px] text-ink-300">{k} ({u.u("force")})<input className="input num mt-0.5" type="number" value={F[i]} onChange={(e) => { const v = [...F]; v[i] = +e.target.value; setF(v); }} /></label>)}
          </div>
          <button className="btn-primary w-full" disabled={!F.some(Boolean)} onClick={() => {
            editModel((m) => { m.loads.push({ case: c, kind: "nodal", node: id, values: [...F.map((v) => u.si("force", v)), 0, 0, 0], label: "User nodal load" }); });
            notify("ok", tr(`ใส่แรงใน ${c} ที่จุด ${id} แล้ว`, `Added a load in ${c} at node ${id}`));
          }}>{tr("ใส่แรงที่จุดนี้", "Add the load here")}</button>
          <Note>{tr("Fz ติดลบ = ลงล่าง", "Negative Fz = down")}</Note>
        </div>
      </AddGroup>
    </div>
  );
}
