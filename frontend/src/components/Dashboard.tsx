import { useMemo } from "react";
import { combinedResult } from "../lib/combine";
import { cssColorAt } from "../lib/colormap";
import { fmt, stressLimit } from "../lib/display";
import { command, runCommand } from "../lib/commands";
import { tr } from "../lib/lang";
import { shownName } from "../lib/names";
import type { Kind } from "../lib/units";
import { useStore, useU } from "../store";
import { Icon, type IconName } from "./icons";
import { LoadSelect } from "./LoadSelect";
import { Empty } from "./ui";

const Num = ({ icon, title, value, unit, sub }: { icon: IconName; title: string; value: string; unit?: string; sub?: React.ReactNode }) => (
  <div className="flex gap-3 rounded-md bg-ink-900 px-3.5 py-3">
    <Icon name={icon} size={26} className="mt-0.5 text-ink-300" />
    <div className="min-w-0">
      <div className="text-[12.5px] text-ink-300">{title}</div>
      <div className="num text-[22px] font-semibold leading-tight text-ink-100">{value}<span className="text-[13px] font-normal text-ink-400"> {unit}</span></div>
      {sub && <div className="mt-0.5 text-[12px] leading-snug text-ink-400">{sub}</div>}
    </div>
  </div>
);
const Box = ({ title, children, note, className = "" }: { title: string; children: React.ReactNode; note?: string; className?: string }) => (
  <div className={`rounded-md bg-ink-900 p-3.5 ${className}`}>
    <div className="mb-2 text-[13px] font-semibold text-ink-100">{title}</div>
    {children}
    {note && <div className="mt-2.5 text-[11.5px] leading-snug text-ink-400">{note}</div>}
  </div>
);

const goTo = (id: string) => { const s = useStore.getState(); s.set({ selection: { kind: "element", id }, multi: [], view: "3d", rightOpen: true }); };

function HBar({ rows, kind, color }: { rows: { label: string; value: number; t?: number; go?: string }[]; kind?: Kind; color?: string }) {
  const u = useU();
  const max = Math.max(1e-9, ...rows.map((r) => Math.abs(r.value)));
  return (
    <div className="space-y-1">
      {rows.map((r) => (
        <div key={r.label} className="flex items-center gap-2 text-[12px]">
          {r.go ? <button className="w-20 shrink-0 truncate text-left text-accent hover:underline" onClick={() => goTo(r.go!)}>{r.label}</button> : <span className="w-20 shrink-0 truncate text-ink-300">{r.label}</span>}
          <div className="h-3.5 flex-1 overflow-hidden rounded-sm bg-ink-800">
            <div className="h-full rounded-sm" style={{ width: `${(Math.abs(r.value) / max) * 100}%`, background: color ?? cssColorAt(r.t ?? Math.abs(r.value) / max) }} />
          </div>
          <span className="w-24 text-right num text-ink-200">{kind ? u.w(kind, r.value) : r.value.toFixed(2)}</span>
        </div>
      ))}
    </div>
  );
}

export function Dashboard() {
  const { model, results, loadSel, resultsStale, lang } = useStore();
  const u = useU();
  const data = useMemo(() => {
    if (!model || !results) return null;
    const res = combinedResult(model, results, loadSel)!;
    const caseTotal = (id: string) => (results.cases[id] ? -results.cases[id].equilibrium.applied[2] : 0);
    let maxU = { v: 0, n: "" };
    for (const [n, d] of Object.entries(res.displacements)) { const u = Math.hypot(d[0], d[1], d[2]); if (u > maxU.v) maxU = { v: u, n }; }
    const ext = (k: "N" | "Vz" | "Vy" | "My" | "Mz") => {
      let best = { v: 0, id: "" };
      for (const [id, st] of Object.entries(res.elements)) for (const v of st[k]) if (Math.abs(v) > Math.abs(best.v)) best = { v, id };
      return best;
    };
    const M = [ext("My"), ext("Mz")].sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0];
    const V = [ext("Vz"), ext("Vy")].sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0];
    const N = ext("N");
    const crit = Object.entries(res.elements).map(([id, st]) => ({ id, r: Math.max(...st.sigma_max.map(Math.abs), ...st.sigma_min.map(Math.abs)) / stressLimit(model, results, id) }))
      .sort((a, b) => b.r - a.r).slice(0, 10);
    // storey load accumulation: sum of column axial force at the bottom of each storey
    const at = new Map(model.nodes.map((n) => [n.id, n]));
    const levels = Math.max(0, ...model.elements.map((e) => e.level ?? 0));
    const storey = Array.from({ length: levels }, (_, k) => k + 1).reverse().map((lv) => {
      // a column split inside the storey (stair landing) counts once, by its lowest segment
      const lowest = new Map<string, { z: number; N: number }>();
      for (const e of model.elements) {
        const n = res.elements[e.id]?.N, a = at.get(e.i), b = at.get(e.j);
        if (e.type !== "column" || e.level !== lv || !n || !a || !b) continue;
        const up = a.z <= b.z, low = up ? a : b, key = `${low.x.toFixed(3)},${low.y.toFixed(3)}`;
        const known = lowest.get(key);
        if (!known || low.z < known.z) lowest.set(key, { z: low.z, N: up ? n[0] : n[n.length - 1] });
      }
      const s = [...lowest.values()].reduce((acc, c) => acc - c.N, 0);
      return { label: tr(`ชั้น ${lv}`, `Storey ${lv}`), value: s };
    });
    const reactions = Object.entries(res.reactions).map(([n, r]) => ({ label: `${n} ${model.nodes.find((x) => x.id === n)?.grid ?? (results.mesh?.nodes[n] ? tr("ใต้ผนัง", "wall base") : "")}`, value: r[2] }));
    const sumR = Object.values(res.reactions).reduce((s, r) => s + r[2], 0);
    const quadArea = (ids: string[]) => {
      const p = ids.map((id) => model.nodes.find((n) => n.id === id)!).filter(Boolean);
      if (p.length !== 4) return 0;
      const a = [p[2].x - p[0].x, p[2].y - p[0].y, p[2].z - p[0].z], b = [p[3].x - p[1].x, p[3].y - p[1].y, p[3].z - p[1].z];
      return 0.5 * Math.hypot(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]);
    };
    const slabSW = model.slabs.reduce((s, sl) => s + quadArea(sl.corners) * sl.thickness * (sl.density ?? 25), 0)
      + (model.walls ?? []).reduce((s, w) => s + quadArea(w.corners) * w.thickness * (w.density ?? 25), 0);
    const frameSW = Object.entries(results.elements).reduce((s, [, i]) => s + i.props.A * (model.materials[i.material]?.density ?? 0) * i.L, 0);
    const eq = [...model.load_cases.map((c) => ({ id: c.id, eq: results.cases[c.id]?.equilibrium })),
      ...model.combinations.map((c) => ({ id: c.id, eq: combinedResult(model, results, c.id)?.equilibrium }))];
    return { res, caseTotal, maxU, M, V, N, crit, storey, reactions, sumR, slabSW, frameSW, eq };
  }, [model, results, loadSel, lang]);

  if (!model) return null;
  if (!data) return (
    <div className="grid flex-1 place-items-center bg-ink-950">
      <Empty icon="dashboard" title={tr("ยังไม่มีผลให้สรุป", "Nothing to sum up yet")} action={<button className="btn-primary" onClick={() => runCommand(command("analyze"))}>{tr("วิเคราะห์ (F5)", "Analyse (F5)")}</button>}>
        {tr("วิเคราะห์โครงสร้างก่อน แล้วหน้านี้จะรวมน้ำหนักทั้งหมด ค่าสูงสุด และแรงลงฐานไว้ให้", "Run the analysis first. This page then shows the total loads, the largest values and the reactions.")}
      </Empty>
    </div>
  );
  const eqOk = data.eq.every((e) => e.eq?.ok);
  const link = (id: string) => <button className="text-accent hover:underline" onClick={() => goTo(id)}>{id}</button>;
  return (
    <div className="flex-1 overflow-y-auto bg-ink-950 p-5">
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="mr-auto">
          <div className="text-[19px] font-semibold text-ink-100">{tr("สรุปผลวิเคราะห์", "Summary of the analysis")}</div>
          <div className="text-[12.5px] text-ink-400">{shownName(model.name)}. {tr(`คำนวณใน ${fmt(results!.solver.time_ms, 0)} มิลลิวินาที`, `Solved in ${fmt(results!.solver.time_ms, 0)} ms`)} ({results!.solver.ndof} DOF){resultsStale && <b className="font-semibold text-amber-300"> {tr("โมเดลเปลี่ยนหลังวิเคราะห์ ค่านี้เป็นของโมเดลเดิม", "The model changed since: these values belong to the old model")}</b>}</div>
        </div>
        <LoadSelect className="!w-[260px]" />
        <button className="btn flex items-center gap-1.5" onClick={() => useStore.getState().set({ view: "3d" })}><Icon name="iso" size={16} />{tr("กลับไปภาพ 3 มิติ", "Back to the 3D view")}</button>
      </div>
      <div className={`mb-3 flex items-center gap-2 rounded-md px-3.5 py-2.5 text-[13px] ${eqOk ? "bg-emerald-500/10 text-emerald-300" : "bg-red-500/10 text-red-300"}`}>
        <Icon name={eqOk ? "check" : "alert"} size={18} />
        <b className="font-semibold">{eqOk ? tr("แรงสมดุลทุกกรณี", "In equilibrium for every load") : tr("มีกรณีที่แรงไม่สมดุล ผลชุดนั้นใช้ไม่ได้", "Some loads are not in equilibrium: do not use those results")}</b>
        <span className="text-ink-300">{tr(`${data.eq.length} กรณีและชุดรวม ต่างกันมากสุด`, `${data.eq.length} cases and combinations, largest error`)} {Math.max(...data.eq.map((e) => e.eq?.force_error ?? 0)).toExponential(1)} kN</span>
      </div>
      <div className="grid grid-cols-2 gap-3 min-[1300px]:grid-cols-4">
        <Num icon="dead" title={tr("น้ำหนักตัวเอง DL", "Dead load DL")} value={u.f("force", data.caseTotal("DL"), 0)} unit={u.u("force")} sub={`${tr("โครง", "Frame")} ${u.w("force", data.frameSW, 0)}, ${model.walls?.length ? tr("พื้นและผนัง", "slabs and walls") : tr("พื้น", "slabs")} ${u.w("force", data.slabSW, 0)}, ${tr("ไม่รวมฐานราก", "without footings")}`} />
        <Num icon="dead" title={tr("น้ำหนักคงที่เพิ่ม SDL", "Superimposed dead SDL")} value={u.f("force", data.caseTotal("SDL"), 0)} unit={u.u("force")} />
        <Num icon="live" title={tr("น้ำหนักจร LL", "Live load LL")} value={u.f("force", data.caseTotal("LL"), 0)} unit={u.u("force")} />
        <Num icon="reaction" title={tr(`แรงลงฐานรวม (${loadSel})`, `Total reaction Rz (${loadSel})`)} value={u.f("force", data.sumR, 0)} unit={u.u("force")} sub={`${tr("แรงที่ใส่แนวดิ่ง", "Applied Fz")} ${u.w("force", data.res.equilibrium.applied[2], 1)}`} />
        <Num icon="deform" title={tr("เคลื่อนที่มากสุด", "Largest movement")} value={u.f("disp", data.maxU.v)} unit={u.u("disp")} sub={`${tr("ที่จุด", "at node")} ${data.maxU.n}`} />
        <Num icon="moment" title={tr("โมเมนต์ดัดมากสุด", "Largest bending moment")} value={u.f("moment", Math.abs(data.M.v))} unit={u.u("moment")} sub={link(data.M.id)} />
        <Num icon="shear" title={tr("แรงเฉือนมากสุด", "Largest shear force")} value={u.f("force", Math.abs(data.V.v))} unit={u.u("force")} sub={link(data.V.id)} />
        <Num icon="axial" title={tr("แรงตามแนวแกนมากสุด", "Largest axial force")} value={u.f("force", Math.abs(data.N.v))} unit={u.u("force")} sub={<>{data.N.v < 0 ? tr("แรงอัด", "compression") : tr("แรงดึง", "tension")} {link(data.N.id)}</>} />
      </div>
      <div className="mt-3 grid grid-cols-1 gap-3 min-[1100px]:grid-cols-3">
        {data.storey.length > 0 && <Box title={tr("น้ำหนักสะสมที่เสาแต่ละชั้น", "Load in the columns, storey by storey")}
          note={tr(`แรงอัดรวมที่โคนเสาของชั้นนั้น บวกจากหลังคาลงมาถึงฐาน${model.walls?.length ? " นับเฉพาะเสา ส่วนที่เหลือผนังรับ" : ""}`, `Compression at the foot of the columns of each storey, adding up from the roof to the foundation${model.walls?.length ? ". Columns only: the walls carry the rest" : ""}`)}>
          <HBar rows={data.storey} kind="force" />
        </Box>}
        <Box title={tr("ชิ้นที่หน่วยแรงสูงสุด 10 อันดับ", "Ten members with the highest stress")} note={tr("หน่วยแรงที่ผิวเทียบกับขีดที่ผู้ใช้ตั้งไว้ ไม่ใช่การตรวจออกแบบ ผลตรวจอยู่ที่ ตรวจทั้งหมด (F6)", "Elastic stress at the outer fibre against the limit set by the user. Not a design check: use Check all (F6) for those.")}>
          <HBar rows={data.crit.map((c) => ({ label: c.id, value: c.r, t: Math.min(1, c.r), go: c.id }))} />
        </Box>
        <Box title={tr("แรงลงฐานแต่ละจุด Rz", "Support reactions Rz")} className="max-h-[340px] overflow-y-auto"><HBar rows={data.reactions} kind="force" color="rgb(var(--accent))" /></Box>
      </div>
      <Box className="mt-3" title={tr("ตรวจสมดุลแต่ละกรณี: แรงที่ใส่ + แรงที่ฐาน = 0", "Equilibrium of each load: applied + reactions = 0")}>
        <div className="grid grid-cols-2 gap-x-8 text-[12px] min-[1100px]:grid-cols-4">
          {data.eq.map((e) => (
            <div key={e.id} className="flex items-center justify-between border-b border-ink-800 py-1" title={e.eq ? `${e.eq.force_error.toExponential(1)} kN, ${e.eq.moment_error.toExponential(1)} kN·m` : ""}>
              <span className="text-ink-200">{e.id}</span>
              <span className={`flex items-center gap-1 ${e.eq?.ok ? "text-emerald-300" : "text-red-300"}`}>{e.eq ? <><Icon name={e.eq.ok ? "check" : "alert"} size={14} />{e.eq.ok ? tr("สมดุล", "OK") : tr("ไม่สมดุล", "FAIL")}</> : "–"}</span>
            </div>
          ))}
        </div>
      </Box>
      <div className="mt-3 text-[12px] text-ink-400">{tr("ค่าบนหน้านี้มาจากการวิเคราะห์ ไม่ใช่การตรวจตามมาตรฐาน และไม่ใช่การรับรองความปลอดภัย", "The values on this page come from the analysis. They are not checks to a standard and not a statement that the structure is safe.")}</div>
    </div>
  );
}
