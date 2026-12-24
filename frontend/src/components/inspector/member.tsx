/** Right panel for a member: size, design, forces, load path, loads, ends. */
import { useMemo, useState } from "react";
import { combinedResult, factorsFor } from "../../lib/combine";
import { COMP_KIND, compLabel, fmt, stressLimit } from "../../lib/display";
import { elementReleases, isHinged } from "../../lib/geometry";
import { tp, tr, type Pair } from "../../lib/lang";
import { computeFlows, elementTransfers, trace } from "../../lib/loadpath";
import { shownName } from "../../lib/names";
import type { ForceComp, Load, Model, Results, Stations, Support } from "../../lib/types";
import type { UnitsApi } from "../../lib/units";
import { useScene, useStore, useU } from "../../store";
import { elementColorKey } from "../../three/Members";
import { deleteSelected } from "../../lib/commands";
import { statusTag } from "../DesignPanel";
import type { IconName } from "../icons";
import { Group, Segments } from "../ui";
import { Actions, AddGroup, Assumed, Calc, CheckTable, Edit, Go, LoadsOn, Note, Notes, Row, Sub, useCase, UtilBar } from "./parts";

/** One member of a type (TYPE_LABELS in three/Members.tsx names the groups). */
const ONE: Record<string, [IconName, Pair]> = {
  column: ["column", ["เสา", "Column"]], main: ["beam", ["คาน", "Beam"]], secondary: ["beam", ["คานรอง", "Secondary beam"]], brace: ["brace", ["ค้ำยัน", "Brace"]],
  chord: ["truss", ["คอร์ดโครงถัก", "Truss chord"]], web: ["truss", ["ตัวแทรกโครงถัก", "Truss web"]], purlin: ["purlin", ["แป", "Purlin"]], rafter: ["warehouse", ["จันทัน", "Rafter"]],
  rib: ["dome", ["ซี่โค้ง", "Rib"]], ring: ["dome", ["วงแหวน", "Ring"]], lattice: ["space", ["เส้นทแยง", "Diagonal"]],
};
export function memberKind(model: Model, id: string): [IconName, string] {
  const el = model.elements.find((e) => e.id === id), k = el ? ONE[elementColorKey(el)] : undefined;
  return k ? [k[0], tp(k[1])] : ["member", tr("ชิ้นส่วน", "Member")];
}

export function maxAbs(a: number[]) { let m = 0, k = 0; a.forEach((v, i) => { if (Math.abs(v) > Math.abs(m)) { m = v; k = i; } }); return { v: m, k }; }
const COMPS: ForceComp[] = ["N", "Vy", "Vz", "T", "My", "Mz"];

function MiniDiagram({ st, comp, u, i, j }: { st: Stations; comp: ForceComp; u: UnitsApi; i: string; j: string }) {
  const W = 288, H = 104, pad = 10;
  const L = st.x[st.x.length - 1], vals = st[comp], m = Math.max(1e-9, ...vals.map(Math.abs));
  const X = (x: number) => pad + (x / L) * (W - 2 * pad), Y = (v: number) => H / 2 - (v / m) * (H / 2 - 18);
  const path = `M${X(0)},${H / 2} ` + st.x.map((x, k) => `L${X(x)},${Y(vals[k])}`).join(" ") + ` L${X(L)},${H / 2} Z`;
  const ext = maxAbs(vals), at = X(st.x[ext.k]);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${compLabel(comp)}: ${u.f(COMP_KIND[comp], ext.v)} ${u.u(COMP_KIND[comp])}`} className="w-full rounded-md border border-ink-800 bg-ink-950">
      <path d={path} className="fill-accent/25 stroke-accent" strokeWidth={1.5} strokeLinejoin="round" />
      <line x1={pad} x2={W - pad} y1={H / 2} y2={H / 2} className="stroke-ink-500" strokeWidth={2} />
      {Math.abs(ext.v) > 1e-9 && <>
        <line x1={at} x2={at} y1={H / 2} y2={Y(ext.v)} className="stroke-ink-200" strokeWidth={1} strokeDasharray="2 2" />
        <text x={Math.min(Math.max(at, 34), W - 34)} y={Y(ext.v) + (ext.v >= 0 ? -5 : 13)} className="num fill-ink-100" fontSize={11.5} fontWeight={600} textAnchor="middle">{u.w(COMP_KIND[comp], ext.v)}</text>
      </>}
      <text x={pad} y={H - 3} className="fill-ink-400" fontSize={9.5}>i {i}</text>
      <text x={W - pad} y={H - 3} className="fill-ink-400" fontSize={9.5} textAnchor="end">j {j}</text>
    </svg>
  );
}

/** Readable support kind; custom restraint sets list the fixed DOFs. */
export function supportLabel(s: Support) {
  if (!s.dofs) return { fixed: tr("ยึดแน่น", "fixed"), pinned: tr("หมุนได้", "pinned"), roller: tr("ล้อเลื่อน", "roller") }[s.type ?? "fixed"] ?? s.type!;
  const names = ["ux", "uy", "uz", "rx", "ry", "rz"].filter((_, k) => s.dofs![k]);
  return (s.lateral ? tr("กันโยกด้านข้าง ", "lateral restraint ") : tr("ยึด ", "restraint ")) + names.join(",");
}

const Z6 = [0, 0, 0, 0, 0, 0], PIN = [0, 0, 0, 0, 1, 1];
const RELEASE_PRESETS: { key: string; label: Pair; i: number[]; j: number[]; truss?: boolean }[] = [
  { key: "rigid", label: ["ยึดแน่น", "Rigid"], i: Z6, j: Z6 },
  { key: "pin_both", label: ["หมุนสองปลาย", "Pin both"], i: PIN, j: PIN },
  { key: "pin_i", label: ["หมุนที่ i", "Pin i"], i: PIN, j: Z6 },
  { key: "pin_j", label: ["หมุนที่ j", "Pin j"], i: Z6, j: PIN },
  { key: "truss", label: ["รับแรงแกนอย่างเดียว", "Axial only (truss)"], i: PIN, j: [0, 0, 0, 1, 1, 1], truss: true },
];
function releaseKey(model: Model, ids: string[]) {
  const keys = ids.map((id) => {
    const e = model.elements.find((x) => x.id === id);
    if (!e) return "";
    if (e.truss || e.type === "truss") return "truss";
    const [ri, rj] = elementReleases(e);
    const hi = isHinged(ri), hj = isHinged(rj);
    const other = [...ri, ...rj].some((v, k) => v && !(k % 6 === 4 || k % 6 === 5));
    if (other) return "custom";
    return hi && hj ? "pin_both" : hi ? "pin_i" : hj ? "pin_j" : "rigid";
  });
  return keys.every((k) => k === keys[0]) ? keys[0] : "mixed";
}
/** End-release editor: rigid, pinned ends (moment released) or truss (axial only). Applied to one or many members. */
export function EndReleases({ ids }: { ids: string[] }) {
  const { model, editModel } = useStore();
  if (!model) return null;
  const cur = releaseKey(model, ids), now = RELEASE_PRESETS.find((p) => p.key === cur);
  return (
    <Group id="part.ends" icon="joint" title={tr("การยึดปลาย", "End connections")} open={false} sum={now ? tp(now.label) : cur === "custom" ? tr("กำหนดเอง", "custom") : tr("ไม่เหมือนกัน", "mixed")}>
      <div className="flex flex-wrap gap-1">
        {RELEASE_PRESETS.map((p) => (
          <button key={p.key} type="button" aria-pressed={cur === p.key} className={`btn !px-2 ${cur === p.key ? "!border-accent !bg-accent/15 !text-accent" : ""}`}
            onClick={() => editModel((m) => {
              for (const e of m.elements) {
                if (!ids.includes(e.id)) continue;
                if (p.truss) { e.truss = true; delete e.releases; }
                else { delete e.truss; if (e.type === "truss") e.type = "brace"; if (p.key === "rigid") delete e.releases; else e.releases = { i: [...p.i], j: [...p.j] }; }
              }
            })}>{tp(p.label)}</button>
        ))}
      </div>
      <Note>
        {cur === "custom" && tr("ชิ้นนี้มีการปล่อยปลายที่กำหนดในไฟล์โมเดล ", "Custom releases set in the model file. ")}{cur === "mixed" && tr("ชิ้นที่เลือกยึดปลายไม่เหมือนกัน ", "Selected members have different releases. ")}
        {tr("ปลายหมุนไม่ถ่ายโมเมนต์ (My, Mz) ชิ้นที่รับแรงแกนอย่างเดียวยังโก่งระหว่างปลายได้ถ้ามีน้ำหนักลงบนชิ้น เปลี่ยนแล้วต้องวิเคราะห์ใหม่", "A pinned end passes no bending moment (My, Mz). An axial-only member still bends between its ends when a load sits on it. Analyze again after a change.")}
      </Note>
    </Group>
  );
}

const DIR: Record<string, [number[], Pair]> = { "-Z": [[0, 0, -1], ["ลงล่าง (-Z)", "Down (-Z)"]], "+X": [[1, 0, 0], ["+X", "+X"]], "-X": [[-1, 0, 0], ["-X", "-X"]], "+Y": [[0, 1, 0], ["+Y", "+Y"]], "-Y": [[0, -1, 0], ["-Y", "-Y"]] };
export function AddMemberLoad({ model, ids }: { model: Model; ids: string[] }) {
  const u = useU();
  const { editModel, notify } = useStore();
  const [c, pickCase] = useCase(model);
  const [w, setW] = useState(10);
  const [dir, setDir] = useState("-Z");
  const [kind, setKind] = useState<"dist" | "point">("dist");
  const unit = u.u(kind === "dist" ? "lineLoad" : "force");
  return (
    <div className="mt-2.5 space-y-1.5 rounded-md bg-ink-800/60 p-2">
      <Segments small label={tr("ชนิดของน้ำหนัก", "Kind of load")} value={kind} onChange={setKind} options={[["dist", tr("แผ่ตลอดความยาว", "Along the member")], ["point", tr("จุดกลางช่วง", "Point at midspan")]]} />
      {pickCase}
      <div className="grid grid-cols-2 gap-1.5">
        <label className="block text-[12px] text-ink-300">{tr("ขนาด", "Size")} ({unit})<input className="input num mt-0.5" type="number" value={w} onChange={(e) => setW(+e.target.value)} /></label>
        <label className="block text-[12px] text-ink-300">{tr("ทิศทาง", "Direction")}<select className="input mt-0.5" value={dir} onChange={(e) => setDir(e.target.value)}>{Object.keys(DIR).map((d) => <option key={d} value={d}>{tp(DIR[d][1])}</option>)}</select></label>
      </div>
      <button className="btn-primary w-full" disabled={!w} onClick={() => {
        const ws = u.si(kind === "dist" ? "lineLoad" : "force", w);
        editModel((m) => {
          for (const id of ids) {
            if (kind === "dist") m.loads.push({ case: c, kind: "dist", element: id, direction: DIR[dir][0], points: [[0, ws], [1, ws]], label: `UDL ${w} ${unit}`, relative: true });
            else m.loads.push({ case: c, kind: "point", element: id, direction: DIR[dir][0], a: 0.5, P: ws, label: `Point ${w} ${unit}`, relative: true });
          }
        });
        notify("ok", tr(`ใส่ ${w} ${unit} ใน ${c} ให้ ${ids.length > 1 ? `${ids.length} ชิ้น` : ids[0]} แล้ว`, `Added ${w} ${unit} in ${c} to ${ids.length > 1 ? `${ids.length} members` : ids[0]}`));
      }}>{tr(`ใส่ ${w} ${unit}`, `Add ${w} ${unit}`)}{ids.length > 1 ? tr(` ให้ ${ids.length} ชิ้น`, ` to ${ids.length} members`) : ""}</button>
    </div>
  );
}

export function MemberPanel({ model, results, id }: { model: Model; results: Results | null; id: string }) {
  const u = useU();
  const { loadSel, set, goMode, editModel, pathDir, steel, rc } = useStore();
  const [comp, setComp] = useState<ForceComp>("My");
  const el = model.elements.find((e) => e.id === id);
  const res = results ? combinedResult(model, results, loadSel) : null;
  const flows = useMemo(() => (results ? computeFlows(model, results, loadSel, pathDir) : null), [model, results, loadSel, pathDir]);
  if (!el) return null;
  const sec = model.sections[el.section], info = results?.elements[id], st = res?.elements[id];
  const connected = model.elements.filter((e) => e.id !== id && [e.i, e.j].some((n) => n === el.i || n === el.j));
  const move = flows ? elementTransfers(model, flows, id) : null;
  const factors = factorsFor(model, loadSel);
  const mloads = (results?.member_loads[id] ?? []).filter((l) => l.case in factors);
  const loadTotal = (l: Load) => {
    if (l.kind === "point") return (l.P ?? 0) * factors[l.case];
    const p = l.points ?? [];
    let s = 0; for (let k = 1; k < p.length; k++) s += 0.5 * (p[k][1] + p[k - 1][1]) * (p[k][0] - p[k - 1][0]);
    return s * factors[l.case] * (l.relative && info ? info.L : 1);
  };
  const bySource: Record<string, number> = {};
  for (const l of mloads) {
    const k = l.source ? `${l.source.type === "slab_self_weight" ? tr("น้ำหนักพื้น", "Slab self-weight") : tr("น้ำหนักบนพื้น", "Area load")} ${l.source.slab} (${l.case})` : `${l.kind === "point" ? tr("น้ำหนักจุด", "Point load") : tr("น้ำหนักแผ่", "Line load")} ${l.case}`;
    bySource[k] = (bySource[k] ?? 0) + loadTotal(l);
  }
  const sw = model.load_cases.find((c) => c.self_weight && c.id in factors);
  const supports = [el.i, el.j].map((n) => model.supports.find((s) => s.node === n)).filter(Boolean);
  const lim = results ? stressLimit(model, results, id) : 1;
  const own = model.loads.filter((l) => l.element === id).length;
  const util = steel?.members[id]?.util ?? rc?.members[id]?.util;
  const follow = (d: "down" | "up") => { if (!flows) return; set({ trace: trace(model, flows, id, d) }); goMode("loadpath"); };
  const node = (x: { from?: string; to?: string; kind: string }) => {
    const t = (x.from ?? x.to)!;
    if (x.kind === "element") return <Go kind="element" id={t} />;
    return t.replace("shells@", tr("พื้น/ผนังที่ ", "Slabs/walls at ")).replace("load@", tr("น้ำหนักที่ ", "Load at ")).replace("support@", tr("ฐานรองรับ ", "Support "));
  };
  const flowRows = (list: { from?: string; to?: string; kind: string; value: number; via: string }[]) => [...list].sort((a, b) => b.value - a.value).slice(0, 8).map((x, k) => (
    <Row key={k} k={node(x)} v={u.f("force", x.value)} unit={`${u.u("force")} ${tr("ที่", "at")} ${x.via}`} />
  ));

  return (
    <div>
      {el.label && el.label !== id && <div className="text-[12.5px] leading-snug text-ink-300">{shownName(el.label)}</div>}
      <Actions items={[
        ["isolate", tr("ดูเฉพาะชิ้นนี้", "Isolate"), tr("ซ่อนส่วนอื่น เหลือชิ้นนี้กับชิ้นที่ต่อกัน", "Show only this member and the ones joined to it"), () => set({ isolated: [id, ...connected.map((c) => c.id)] })],
        flows && ["loadpath", tr("ตามแรง", "Trace"), tr("แสดงทางที่แรงจากชิ้นนี้ลงไปถึงฐาน", "Show the way of the load from this member down to the supports"), () => follow("down")],
        ["nodeload", tr("ใส่น้ำหนัก", "Add load"), tr("ใส่น้ำหนักแผ่หรือน้ำหนักจุด", "Add a line load or a point load"), () => useStore.getState().focusOn("addload")],
        ["trash", tr("ลบ", "Delete"), tr("ลบชิ้นนี้ (Del)", "Delete this member (Del)"), deleteSelected, true],
      ]} />
      {util != null && <UtilBar util={util} label={tr("แรงต่อกำลัง ค่าที่มากสุด", "Demand / capacity, the largest")} tag={statusTag((steel?.members[id]?.util != null ? steel.members[id] : rc!.members[id]))} />}

      <Group id="part.size" icon="section" title={tr("ขนาดและวัสดุ", "Size and material")} sum={sec?.name ?? el.section}>
        <label className="block text-[12px] text-ink-300">{tr("หน้าตัด", "Section")}
          <select className="input mb-1 mt-0.5" value={el.section} onChange={(e) => editModel((m) => { m.elements.find((x) => x.id === id)!.section = e.target.value; })}>
            {Object.entries(model.sections).map(([k, s]) => <option key={k} value={k}>{k} – {s.name}</option>)}
          </select>
        </label>
        <Row k={tr("วัสดุ", "Material")} v={model.materials[sec?.material]?.name ?? sec?.material} />
        {info && <>
          <Row k={tr("ความยาว", "Length")} v={u.f("length", info.L, 3)} unit={u.u("length")} />
          <Row k={tr("กว้าง × สูง", "b × h")} v={`${u.f("dim", info.props.b, 1)} × ${u.f("dim", info.props.h, 1)}`} unit={u.u("dim")} />
          <Row k={tr("พื้นที่ A", "Area A")} v={u.f("area", info.props.A, 1)} unit={u.u("area")} />
          <Row k={tr("Iy (แกนหลัก)", "Iy (major)")} v={u.f("inertia", info.props.Iy, 0)} unit={u.u("inertia")} />
          <Row k={tr("Iz (แกนรอง)", "Iz (minor)")} v={u.f("inertia", info.props.Iz, 0)} unit={u.u("inertia")} />
          <Row k="E" v={u.f("modulus", info.E / 1000, 0)} unit={u.u("modulus")} />
        </>}
        <Row k={tr("จุดต่อ i, j", "Nodes i, j")} v={<><Go kind="node" id={el.i} />, <Go kind="node" id={el.j} /></>} />
        {supports.length > 0 && <Row k={tr("ฐานรองรับที่ปลาย", "Supports at the ends")} v={supports.map((s) => `${s!.node} ${supportLabel(s!)}`).join(", ")} />}
      </Group>
      <SteelDesignSection model={model} id={id} />
      <RcDesignSection model={model} id={id} />

      {!results && <Group id="part.forces" icon="moment" title={tr("แรงภายใน", "Internal forces")}><div className="text-[12.5px] text-ink-400">{tr("กดวิเคราะห์ (F5) เพื่อดูแรง หน่วยแรง การเคลื่อนที่ และทางเดินของแรง", "Run the analysis (F5) to see forces, stresses, movements and the load path")}</div></Group>}
      {results && st && info && (
        <>
          <Group id="part.forces" icon="moment" title={tr("แรงภายใน", "Internal forces")} tag={<Calc />} sum={loadSel}>
            <Segments small label={tr("แรงที่แสดง", "Force shown")} value={comp} onChange={setComp} options={COMPS.map((c) => [c, c, compLabel(c)] as const)} />
            <div className="my-1.5"><MiniDiagram st={st} comp={comp} u={u} i={el.i} j={el.j} /></div>
            <div className="mb-1 text-[11.5px] text-ink-400">{compLabel(comp)}, {loadSel}</div>
            {COMPS.map((c) => {
              const m = maxAbs(st[c]);
              return <Row key={c} title={compLabel(c)} k={<><b className="inline-block w-6 font-semibold text-ink-200">{c}</b> {tr("มากสุดที่", "largest at")} {u.f("length", st.x[m.k], 2)} {u.u("length")}</>} v={u.f(COMP_KIND[c], m.v)} unit={u.u(COMP_KIND[c])} />;
            })}
          </Group>
          <Group id="part.stress" icon="stress" title={tr("หน่วยแรงและการเคลื่อนที่", "Stress and movement")} open={false} sum={u.w("stress", Math.max(...st.sigma_max.map(Math.abs), ...st.sigma_min.map(Math.abs)) / 1000)}>
            <div className="mb-1"><Calc /></div>
            <Row k={tr("หน่วยแรงดึงมากสุด", "σ max (tension +)")} v={u.f("stress", Math.max(...st.sigma_max) / 1000)} unit={u.u("stress")} />
            <Row k={tr("หน่วยแรงอัดมากสุด", "σ min (compression −)")} v={u.f("stress", Math.min(...st.sigma_min) / 1000)} unit={u.u("stress")} />
            <Row k={tr("เทียบขีดที่ผู้ใช้ตั้ง", "|σ| / user limit")} v={fmt(Math.max(...st.sigma_max.map(Math.abs), ...st.sigma_min.map(Math.abs)) / lim, 3)} />
            <Row k={tr("เคลื่อนที่มากสุด", "Largest movement |u|")} v={u.f("disp", Math.max(...st.disp.map((d) => Math.hypot(d[0], d[1], d[2]))))} unit={u.u("disp")} />
          </Group>
          {flows && move && (
            <Group id="part.path" icon="loadpath" title={tr("เส้นทางแรง", "Load path")} open={false} sum={u.w("force", flows.through[id])}>
              <div className="mb-1"><Calc /></div>
              <Row k={tr("แรงที่ผ่านชิ้นนี้", "Load carried (max |flow|)")} v={u.f("force", flows.through[id])} unit={u.u("force")} />
              <Row k={tr("แรงที่ลงบนชิ้นนี้โดยตรง", "Applied directly on it")} v={u.f("force", move.memberLoad)} unit={u.u("force")} />
              {move.panels.length > 0 && <Note>{tr("จากพื้น/ผนังตามแนวชิ้น", "From slabs/walls along it")}: {move.panels.map((p) => `${p.panel} ${u.f("force", p.value)}`).join(", ")} {u.u("force")}</Note>}
              <Row k={`${tr("ปลาย", "End")} i (${el.i}) ${flows.ti[id] >= 0 ? tr("ส่งแรงออก", "delivers") : tr("รับแรงเข้า", "receives")}`} v={u.f("force", Math.abs(flows.ti[id]))} unit={u.u("force")} />
              <Row k={`${tr("ปลาย", "End")} j (${el.j}) ${flows.tj[id] >= 0 ? tr("ส่งแรงออก", "delivers") : tr("รับแรงเข้า", "receives")}`} v={u.f("force", Math.abs(flows.tj[id]))} unit={u.u("force")} />
              <Sub>{tr("แรงเข้ามาจาก", "Comes from")} <Assumed t={tr("แบ่งตามสัดส่วน", "PROPORTIONAL SHARE")} /></Sub>
              {move.incoming.length ? flowRows(move.incoming) : <div className="text-[12px] text-ink-400">{move.memberLoad > 0 ? tr("แรงลงบนชิ้นนี้โดยตรง", "The load is applied directly on this member") : "–"}</div>}
              <Sub>{tr("ส่งต่อไปที่", "Goes to")}</Sub>
              {move.outgoing.length ? flowRows(move.outgoing) : <div className="text-[12px] text-ink-400">–</div>}
              <div className="mt-2 grid grid-cols-3 gap-1">
                <button className="btn !px-1" onClick={() => follow("down")}>{tr("ตามลงฐาน", "Trace down")}</button>
                <button className="btn !px-1" onClick={() => follow("up")}>{tr("ตามขึ้นไป", "Trace up")}</button>
                <button className="btn !px-1" onClick={() => { const t = useStore.getState().trace ?? trace(model, flows, id, "down"); set({ isolated: Object.keys(t.elements) }); }}>{tr("ดูเฉพาะทางนี้", "Isolate path")}</button>
              </div>
            </Group>
          )}
        </>
      )}
      <AddGroup sum={own ? tr(`${own} รายการ`, `${own} item${own > 1 ? "s" : ""}`) : undefined}>
        <LoadsOn model={model} member={id} />
        {results && (
          <>
            <Sub>{tr(`รวมที่ลงบนชิ้นนี้ (${loadSel})`, `Total on this member (${loadSel})`)}</Sub>
            {sw && info && <Row k={tr(`น้ำหนักตัวเอง (${factors[sw.id]} × ${sw.id})`, `Self-weight (${factors[sw.id]} × ${sw.id})`)} v={u.f("force", info.props.A * model.materials[info.material].density * info.L * factors[sw.id])} unit={u.u("force")} />}
            {Object.entries(bySource).map(([k, v]) => <Row key={k} k={k} v={u.f("force", v)} unit={u.u("force")} />)}
            {Object.entries(res?.panel_transfer?.[id] ?? {}).map(([g, f]) => (
              <Row key={g} k={<>{g.startsWith("W") ? tr("จากผนัง", "From wall") : tr("จากพื้น", "From slab")} <Go kind={g.startsWith("W") ? "wall" : "slab"} id={g} /> (FEM)</>} v={u.f("force", -f[2])} unit={u.u("force")} />
            ))}
            {!sw && !Object.keys(bySource).length && !res?.panel_transfer?.[id] && <div className="text-[12px] text-ink-400">{tr("ไม่มีน้ำหนักบนชิ้นนี้ในกรณีที่เลือก", "No load on this member in this case")}</div>}
          </>
        )}
        <AddMemberLoad model={model} ids={[id]} />
      </AddGroup>
      <EndReleases ids={[id]} />
      <Group id="part.joined" icon="member" title={tr("ชิ้นที่ต่อกัน", "Joined members")} open={false} sum={connected.length}>
        <div className="flex flex-wrap gap-1">
          {connected.map((c) => <button key={c.id} className="rounded bg-ink-800 px-1.5 py-0.5 text-[12px] text-ink-200 hover:bg-ink-700" onClick={() => set({ selection: { kind: "element", id: c.id } })}>{c.id}</button>)}
        </div>
        {st && (
          <>
            <Sub>{tr("แรงที่ปลาย แกนของชิ้นส่วน", "End forces, local axes")} <Calc /></Sub>
            <table className="num w-full text-[11.5px]">
              <thead><tr className="text-ink-400"><td /><td className="text-right">i {el.i}</td><td className="text-right">j {el.j}</td><td className="pl-1.5" /></tr></thead>
              <tbody>{["Fx", "Fy", "Fz", "Mx", "My", "Mz"].map((h, k) => <tr key={h} className="border-t border-ink-800"><td className="py-0.5 text-ink-400">{h}</td><td className="text-right text-ink-100">{u.f(k < 3 ? "force" : "moment", st.end_i[k])}</td><td className="text-right text-ink-100">{u.f(k < 3 ? "force" : "moment", st.end_j[k])}</td><td className="pl-1.5 text-ink-400">{u.u(k < 3 ? "force" : "moment")}</td></tr>)}</tbody>
            </table>
          </>
        )}
      </Group>
    </div>
  );
}

type DKey = "Ky" | "Kz" | "Lb" | "Cb";
export const DESIGN_FIELDS: [DKey, Pair, Pair][] = [
  ["Ky", ["K แกนหลัก (y)", "K major axis (y)"], ["ตัวคูณความยาวประสิทธิผล โก่งเดาะรอบแกนหลัก", "Effective length factor for flexural buckling about the major axis"]],
  ["Kz", ["K แกนรอง (z)", "K minor axis (z)"], ["ตัวคูณความยาวประสิทธิผล โก่งเดาะรอบแกนรองและบิด", "Effective length factor for flexural buckling about the minor axis (also torsional)"]],
  ["Lb", ["ระยะค้ำยันปีกอัด Lb", "Unbraced length (LTB)"], ["ระยะระหว่างจุดยึดด้านข้างของปีกที่รับแรงอัด เว้นว่าง = ความยาวชิ้น", "Distance between lateral restraints of the compression flange; blank = member length"]],
  ["Cb", ["Cb / C1", "Cb / C1"], ["ตัวคูณรูปโมเมนต์ เว้นว่าง = คิดจากไดอะแกรมโมเมนต์", "Moment gradient factor; blank = from the moment diagram"]],
];
export const designBlank = (k: DKey) => (k === "Lb" ? tr("ทั้งชิ้น", "member") : k === "Cb" ? tr("อัตโนมัติ", "auto") : "1.0");

/** Steel design settings (effective lengths) and the check results of one member. */
function SteelDesignSection({ model, id }: { model: Model; id: string }) {
  const u = useU();
  const { steel, editModel, runSteel, goMode, steelBusy } = useStore();
  const el = model.elements.find((e) => e.id === id), sec = el ? model.sections[el.section] : undefined, r = steel?.members[id];
  const isSteel = (model.materials[sec?.material ?? ""]?.kind ?? (r && r.status !== "skipped" ? "steel" : "")) === "steel";
  if (!el || !isSteel) return null;
  const d = el.design ?? {};
  const setD = (k: DKey, v: string) => editModel((m) => {
    const e = m.elements.find((x) => x.id === id)!;
    const nd = { ...(e.design ?? {}) };
    if (v === "" || !isFinite(+v) || +v <= 0) delete nd[k]; else nd[k] = k === "Lb" ? u.si("length", +v) : +v;
    if (Object.keys(nd).length) e.design = nd; else delete e.design;
  });
  return (
    <Group id="part.steel" icon="checkall" title={tr("ออกแบบเหล็ก", "Steel design")} tag={r && r.status !== "skipped" ? statusTag(r) : undefined} sum={r?.util != null ? r.util.toFixed(2) : undefined}>
      {!r && <button className="btn-primary mb-2 w-full" disabled={steelBusy} onClick={() => { goMode("design"); runSteel(); }}>{tr("ตรวจชิ้นส่วนเหล็ก", "Check steel members")}</button>}
      {r?.status === "not_covered" && <div className="mb-1.5 text-[12px] text-amber-300">{tr("ไม่ครอบคลุม", "Not covered")}: {r.reason}</div>}
      {r?.checks && r.checks.length > 0 && (
        <>
          <div className="text-[12px] text-ink-400">{steel!.code_name}{r.governing?.combo && <>, {tr("ชุดที่ควบคุม", "governed by")} {r.governing.combo}</>}</div>
          <CheckTable checks={r.checks} u={u} place />
          {r.props?.class != null && <Note>{tr("ชั้นหน้าตัด", "Section class")} {String(r.props.class)}: {String(r.props.class_detail)}</Note>}
          <Notes notes={r.notes} />
          <Note>{tr("ชี้ที่แถวเพื่อดูข้อกำหนด ตำแหน่ง และค่าระหว่างทาง", "Point at a row for the clause, the location and the values in between")}</Note>
        </>
      )}
      <Sub>{tr("ค่าที่ใช้ตรวจ", "Values used in the checks")}</Sub>
      {DESIGN_FIELDS.map(([k, label, hint]) => (
        <Edit key={k} k={<span title={tp(hint)}>{tp(label)}</span>}>
          <span className="flex items-center gap-1">
            <input aria-label={tp(label)} title={tp(hint)} className="input num !w-20 text-right" placeholder={designBlank(k)} defaultValue={d[k] != null ? (k === "Lb" ? u.f("length", d[k]!, 3) : String(d[k])) : ""} key={`${id}-${k}-${d[k] ?? ""}`}
              onBlur={(e) => { const was = d[k] != null ? (k === "Lb" ? u.f("length", d[k]!, 3) : String(d[k])) : ""; if (e.target.value !== was) setD(k, e.target.value); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
            <span className="w-5 text-[11.5px] text-ink-400">{k === "Lb" && u.u("length")}</span>
          </span>
        </Edit>
      ))}
      <Note>{tr("K = 1.0 คือปลายทั้งสองไม่เซ เปลี่ยนค่าแล้วผลออกแบบเดิมจะถูกล้าง", "K = 1.0 means braced against sway at both ends. A change clears the design results.")}</Note>
    </Group>
  );
}

/** Reinforcement and checks of one RC beam or column (EIT 1008-38). */
function RcDesignSection({ model, id }: { model: Model; id: string }) {
  const u = useU();
  const { rc, set, goMode, runRc, rcBusy } = useStore();
  const el = model.elements.find((e) => e.id === id), sec = el ? model.sections[el.section] : undefined, r = rc?.members[id];
  const isRc = (model.materials[sec?.material ?? ""]?.kind ?? (r && r.status !== "skipped" ? "concrete" : "")) === "concrete";
  if (!el || !isRc || (el.type !== "beam" && el.type !== "column")) return null;
  const rb = r?.rebar;
  const rows: [string, string][] = rb ? (r!.kind === "beam"
    ? [[tr("เหล็กล่าง", "Bottom bars"), String(rb.bottom)], [tr("เหล็กบน", "Top bars"), String(rb.top)], ...(rb.side ? [[tr("เหล็กข้าง", "Side bars"), String(rb.side)] as [string, string]] : []), [tr("เหล็กปลอก", "Stirrups"), String(rb.stirrups)], [tr("ความลึกประสิทธิผล d", "Effective depth d"), `${u.f("dim", Number(rb.d), 0)} ${u.u("dim")}`]]
    : [[tr("เหล็กยืน", "Longitudinal bars"), `${rb.bars} (${Number(rb.rho_percent).toFixed(2)} %)`], [tr("การจัดเรียง", "Layout"), String(rb.layout)], [tr("เหล็กปลอก", "Ties"), String(rb.ties)]]) : [];
  return (
    <Group id="part.rc" icon="rc" title={tr("เหล็กเสริม คสล.", "RC design")} tag={r && r.status !== "skipped" ? statusTag(r) : undefined} sum={r?.util != null ? r.util.toFixed(2) : undefined}>
      {!r && <button className="btn-primary w-full" disabled={rcBusy} onClick={() => { set({ designTab: "rc" }); goMode("design"); runRc(); }}>{tr("ออกแบบคานและเสา คสล.", "Design RC beams and columns")}</button>}
      {r?.status === "not_covered" && <div className="text-[12px] text-amber-300">{tr("ไม่ครอบคลุม", "Not covered")}: {r.reason}</div>}
      {rb && sec?.b && sec?.h && (
        <div className="flex items-start gap-3">
          <RcSketch b={sec.b} h={sec.h} bars={rb.sketch ?? []} cover={rc!.options.cover} />
          <div className="min-w-0 flex-1 text-[12px]">{rows.map(([k, v]) => <div key={k} className="border-b border-ink-800/80 py-0.5"><div className="text-ink-400">{k}</div><div className="num font-semibold text-ink-100">{v}</div></div>)}</div>
        </div>
      )}
      {r?.checks && r.checks.length > 0 && (
        <>
          <div className="mt-1.5 text-[12px] text-ink-400">{tr("วสท. 1008-38", "EIT 1008-38")}, fc' {r.params?.fc_ksc.toFixed(0)} ksc, {rc!.options.main_grade}</div>
          <CheckTable checks={r.checks} u={u} />
          <Notes notes={r.notes} />
          <Note>{tr("ชี้ที่แถวเพื่อดูข้อกำหนดและค่าระหว่างทาง (kgf, cm, ksc ตามที่ระบุ)", "Point at a row for the clause and the values in between (kgf, cm, ksc where noted)")}</Note>
        </>
      )}
    </Group>
  );
}

/** Cross-section drawing (to scale): concrete outline, stirrup line and bars. */
function RcSketch({ b, h, bars, cover }: { b: number; h: number; bars: number[][]; cover: number }) {
  const c = useScene();
  const W = 100, s = W / Math.max(b, h), pad = 4;
  const w = b * s, hh = h * s;
  return (
    <svg width={w + 2 * pad} height={hh + 2 * pad} className="shrink-0" role="img" aria-label={tr("รูปตัดพร้อมเหล็กเสริม", "Section with its bars")}>
      <rect x={pad} y={pad} width={w} height={hh} fill={c.slab} fillOpacity={0.15} stroke={c.slab} strokeWidth={1.2} />
      <rect x={pad + cover * s} y={pad + cover * s} width={w - 2 * cover * s} height={hh - 2 * cover * s} fill="none" stroke={c.type.main} strokeWidth={1.2} rx={2} />
      {bars.map(([y, z, d], k) => <circle key={k} cx={pad + w / 2 + y * s} cy={pad + hh / 2 - z * s} r={Math.max(d * s / 2, 2)} fill={c.loadArea} />)}
    </svg>
  );
}
