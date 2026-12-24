import { api } from "../lib/api";
import { tp, tr, type Pair } from "../lib/lang";
import type { Model, SlabBars, SlabComparison, SlabGroup, SlabOptions, SlabResult } from "../lib/types";
import { useStore } from "../store";
import { at, Bars, Checks, count, Facts, Failed, Figures, Flags, Foot, GRADES, Intro, KG, mm, names, NotCovered, Nothing, Num, Options, Pick, Result, START, Type, useDesign, Working } from "./rebarCommon";
import { Notes } from "./tools/kit";

const bar = (b: SlabBars) => at(b.bar, b.s);
export const km = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(2)} (${(v * KG).toFixed(0)})`);
const KIND: Record<string, Pair> = { "two-way": ["สองทาง", "two-way"], "one-way": ["ทางเดียว", "one-way"], cantilever: ["พื้นยื่น", "cantilever"] };
const EDGES: Pair[] = [["ช่วงใน ต่อเนื่องทุกด้าน", "interior panel"], ["ไม่ต่อเนื่อง 1 ด้าน", "one edge discontinuous"], ["ไม่ต่อเนื่อง 2 ด้าน", "two edges discontinuous"], ["ไม่ต่อเนื่อง 3 ด้าน", "three edges discontinuous"], ["ไม่ต่อเนื่อง 4 ด้าน", "four edges discontinuous"]];
const DIR: Record<string, Pair> = { short: ["ช่วงสั้น", "Short span"], long: ["ช่วงยาว", "Long span"], cantilever: ["พื้นยื่น เหล็กบน", "Cantilever, top"] };

function Comparison({ g }: { g: SlabGroup }) {
  if (!g.comparison.length) return <Facts>{tr("ลักษณะที่รองรับแบบนี้ไม่มีวิธีสัมประสิทธิ์ให้เทียบ", "No coefficient-method hand check for this support layout.")}</Facts>;
  const cf = g.coef;
  const cells = (c: SlabComparison) => c.dir === "cantilever" ? [<>w L²/2 = {km(c.neg_coef)}</>, km(c.neg_fem)] : [
    <>+ {c.pos_C?.toFixed(3)}: {km(c.pos_coef)}<br />− {[c.neg_cont && `${tr("ต่อเนื่อง", "cont.")} ${c.neg_cont.C.toFixed(3)}: ${km(c.neg_cont.M)}`, c.neg_disc && `${tr("ไม่ต่อเนื่อง", "disc.")} ${c.neg_disc.C.toFixed(3)}: ${km(c.neg_disc.M)}`].filter(Boolean).join(", ")}</>,
    <>+ {km(c.pos_fem)}<br />− {km(c.neg_fem)}</>];
  return (
    <div>
      <Facts>{tr("โมเมนต์ kN·m/m (kg-m/m)", "Moments in kN·m/m (kg-m/m)")}, w = {g.w.value.toFixed(2)} kN/m² ({(g.w.value * KG).toFixed(0)} kg/m², {g.w.combo}){cf?.case ? tr(`, วิธีสัมประสิทธิ์กรณีที่ ${cf.case} (${EDGES[cf.case - 1]?.[0] ?? cf.case_text}), m = S/L = ${cf.m?.toFixed(2)}`, `, coefficient method case ${cf.case} (${cf.case_text}), m = S/L = ${cf.m?.toFixed(2)}`) : ""}</Facts>
      <table className="mt-1 w-full">
        <thead className="text-ink-400"><tr><th /><th className="text-right font-medium">{tr("สัมประสิทธิ์ (เทียบมือ)", "Coefficients (hand check)")}</th><th className="text-right font-medium">{tr("เฉลี่ยจาก FEM", "FEM strip average")}{g.source === "fem" ? tr(" (ใช้ค่านี้)", " (used)") : ""}</th></tr></thead>
        <tbody>{g.comparison.map((c) => { const [a, b] = cells(c); return <tr key={c.dir} className="border-t border-ink-800 text-ink-200"><td className="py-1">{DIR[c.dir] ? tp(DIR[c.dir]) : c.dir}</td><td className="num py-1 text-right">{a}</td><td className="num py-1 text-right">{b}</td></tr>; })}</tbody>
      </table>
    </div>
  );
}

/** Slab reinforcement per panel type: FEM strip moments with the coefficient method shown alongside. */
export function SlabTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model, none = !model.slabs?.length;
  const { opt, setOpt, res, err, busy, open, dirty, toggle, save } = useDesign<SlabOptions, SlabResult>(model.slab_design ?? {}, (o) => api.slabs(useStore.getState().model as Model, o), (m, o) => { m.slab_design = { ...o }; }, none);
  const num = { opt, setOpt };
  if (none) return <><Nothing icon="slab" title={tr("โมเดลนี้ไม่มีแผ่นพื้น", "This model has no slabs")}>{tr("วาดพื้นได้จากปุ่ม พื้น ในขั้นตอนโมเดล", "Draw one with Slab in the Model step.")}</Nothing><Foot busy={false} onDone={onDone} /></>;
  return (
    <>
      <Intro>{tr("ความหนาพื้นมาจากโมเดล โมเมนต์ออกแบบคือค่าเฉลี่ยจาก FEM ในแถบกลางของแต่ละแผ่น และแสดงวิธีสัมประสิทธิ์ (วสท. / ACI 318-63 Method 2) ไว้เทียบมือ ออกแบบตาม วสท. 1008-38 / ACI 318-95 วิธีกำลัง", "Slab thicknesses come from the model. Design moments are the shell FEM moments averaged over the middle strip of each panel; the coefficient method (EIT / ACI 318-63 Method 2) is shown alongside as a hand check. EIT 1008-38 / ACI 318-95 strength design.")} {START()}</Intro>
      <Options title={tr("ตัวเลือกของพื้น", "Slab options")}>
        <Pick label={tr("ชั้นคุณภาพเหล็ก", "Bar grade")} value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as SlabOptions["grade"] })} />
        <Pick label={tr("โมเมนต์ที่ใช้ออกแบบ", "Design moments")} value={opt.moments ?? "fem"} options={[["fem", tr("ค่าเฉลี่ยจาก FEM", "FEM strip moments")], ["max", tr("ค่ามากระหว่าง FEM กับสัมประสิทธิ์", "Larger of FEM and coefficients")]]} onChange={(v) => setOpt({ ...opt, moments: v })} />
        <Num {...num} k="cover" label={tr("ระยะหุ้ม (มม.)", "Clear cover (mm)")} scale={1000} step={5} />
        <Num {...num} k="s_min" label={tr("ระยะเรียงน้อยสุด (มม.)", "Min. bar spacing (mm)")} scale={1000} step={25} />
        <Num {...num} k="s_max" label={tr("ระยะเรียงมากสุด (มม.)", "Max. bar spacing (mm)")} scale={1000} step={25} />
        <Num {...num} k="top_ext" label={tr("เหล็กบนเลยขอบคาน (× ช่วงว่าง)", "Top bars past support (× clear span)")} step={0.05} />
        <Num {...num} k="strip" label={tr("ความกว้างแถบกลาง (× แผ่น)", "Middle strip (× panel width)")} step={0.05} />
      </Options>
      <Bars sizes={["DB10", "DB12", "DB16", "DB20"]} bars={opt.bars ?? ["DB10", "DB12", "DB16"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังออกแบบพื้น", "Designing the slabs")}</Working>}
      {res && (
        <Result title={tr(`พื้น ${res.summary.n_panels} แผ่น ใน ${res.summary.n} แบบ`, `${res.summary.n_panels} panels in ${res.summary.n} types`)} sum={{ ...res.summary, nc: res.summary.n_not_covered }}>
          {!res.fem && <div className="mb-2 text-amber-300">{tr("ไม่มีผล FEM จึงใช้โมเมนต์จากสัมประสิทธิ์ (สมมติ)", "No FEM result: coefficient moments are used (ASSUMED)")}</div>}
          <NotCovered items={res.not_covered} />
          {res.groups.map((g) => (
            <Type key={g.name} g={g} size={<>{g.S.toFixed(2)} × {g.L.toFixed(2)} m, {tr("หนา", "t")} {mm(g.t)} mm, {tp(KIND[g.kind] ?? [g.kind, g.kind])}</>} n={count(g.members.length, "แผ่น", "panel")} open={open === g.name} toggle={() => toggle(g.name)}
              bars={<>{tr("ช่วงสั้น ล่าง", "Short: bottom")} {bar(g.rebar.S_bot)}, {tr("บน", "top")} {bar(g.rebar.S_top)}<br />{tr("ช่วงยาว ล่าง", "Long: bottom")} {bar(g.rebar.L_bot)}, {tr("บน", "top")} {bar(g.rebar.L_top)}</>}>
              <Facts>{names(g.labels)}. fc' {g.fc.toFixed(0)} ksc, {g.grade}, {tr("ระยะหุ้ม", "cover")} {(g.cover * 10).toFixed(0)} mm, {tr("โมเมนต์จาก", "moments from")} {g.source === "fem" ? "FEM" : g.source === "max" ? tr("ค่ามากระหว่าง FEM กับสัมประสิทธิ์", "the larger of FEM and coefficients") : tr("สัมประสิทธิ์ (สมมติ)", "coefficients (ASSUMED)")}</Facts>
              <Flags flags={g.flags} />
              {g.figures && <Figures svg={[g.figures.plan, g.figures.section]} />}
              <Comparison g={g} />
              <Checks checks={g.checks} />
            </Type>
          ))}
          <Notes items={res.notes} th={res.notes_th} />
        </Result>
      )}
      <Foot busy={busy} dirty={dirty} onDone={onDone} save={save} />
    </>
  );
}
