import { api } from "../lib/api";
import { tr } from "../lib/lang";
import type { Model, SlabBars, StairOptions, StairResult } from "../lib/types";
import { useStore } from "../store";
import { at, Bars, Checks, count, Facts, Failed, Figures, Flags, Foot, GRADES, Intro, mm, names, NotCovered, Nothing, Num, Options, Pick, Result, START, Type, useDesign, Working } from "./rebarCommon";
import { km } from "./SlabRebar";
import { Notes } from "./tools/kit";

const bs = (b: { bar: string; s: number }) => at(b.bar, b.s);

/** Stair reinforcement: each flight with its half landing spans from the floor beam to the landing beam. */
export function StairTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, dirty, toggle, save } = useDesign<StairOptions, StairResult>(model.stair_design ?? {}, (o) => api.stairs(useStore.getState().model as Model, o), (m, o) => { m.stair_design = { ...o }; });
  const num = { opt, setOpt };
  const none = !!res && res.summary.n === 0 && !res.not_covered.length;
  if (none) return <><Nothing icon="stair" title={tr("โมเดลนี้ไม่มีบันได คสล.", "This model has no RC stair")}>{tr("บันไดมาจากแบบสำเร็จของบ้าน และต้องคิดพื้นแบบ shell", "Stairs come with the house form, in shell slab mode.")}</Nothing><Foot busy={false} onDone={onDone} /></>;
  return (
    <>
      <Intro>{tr("บันไดแต่ละช่วงรวมชานพักครึ่งหนึ่ง พาดตามแนวเดินจากคานพื้นถึงคานชานพัก ความหนาท้องบันไดมาจากโมเดล โมเมนต์คิดจาก FEM (Wood-Armer เฉลี่ยตามความกว้าง) เทียบกับคานช่วงเดียวบนระยะราบ ปกติใช้ค่ามาก เพราะใน FEM ตัวบันไดยังทำหน้าที่เหมือนค้ำยันเอียง ออกแบบตาม วสท. 1008-38 / ACI 318-95 วิธีกำลัง",
        "Each flight with its half of the landing spans along the run from the floor beam to the landing beam. Waist thickness comes from the model. Moments: shell FEM (Wood-Armer, averaged across the flight) and a simply supported hand check on the horizontal span; by default the larger is used, because in the FEM the flight also acts as an inclined strut. EIT 1008-38 / ACI 318-95 strength design.")} {START()}</Intro>
      <Options title={tr("ตัวเลือกของบันได", "Stair options")}>
        <Pick label={tr("ชั้นคุณภาพเหล็ก", "Bar grade")} value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as StairOptions["grade"] })} />
        <Pick label={tr("โมเมนต์ที่ใช้ออกแบบ", "Design moments")} value={opt.moments ?? "max"} options={[["max", tr("ค่ามากระหว่าง FEM กับคานช่วงเดียว", "Larger of FEM and simply supported")], ["fem", tr("FEM อย่างเดียว", "FEM only")]]} onChange={(v) => setOpt({ ...opt, moments: v })} />
        <Num {...num} k="cover" label={tr("ระยะหุ้ม (มม.)", "Clear cover (mm)")} scale={1000} step={5} />
        <Num {...num} k="top_ext" label={tr("เหล็กบนเลยขอบคาน (× ช่วงว่าง)", "Top bars past beam (× clear span)")} step={0.05} />
        <Num {...num} k="s_min" label={tr("ระยะเรียงน้อยสุด (มม.)", "Min. bar spacing (mm)")} scale={1000} step={25} />
        <Num {...num} k="s_max" label={tr("ระยะเรียงมากสุด (มม.)", "Max. bar spacing (mm)")} scale={1000} step={25} />
        <Pick label={tr("เหล็กกระจาย", "Distribution bar")} value={opt.dist_bar ?? "DB10"} options={[["DB10", "DB10"], ["DB12", "DB12"]]} onChange={(v) => setOpt({ ...opt, dist_bar: v })} />
      </Options>
      <Bars label={tr("ขนาดเหล็กแกนที่ให้เลือกใช้", "Main bar sizes to choose from")} sizes={["DB10", "DB12", "DB16", "DB20"]} bars={opt.bars ?? ["DB10", "DB12", "DB16"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังออกแบบบันได", "Designing the stairs")}</Working>}
      {res && (
        <Result title={tr(`บันได ${res.summary.n_strips} ช่วง ใน ${res.summary.n} แบบ`, `${res.summary.n_strips} flights in ${res.summary.n} types`)} sum={{ ...res.summary, nc: res.summary.n_not_covered }}>
          <NotCovered items={res.not_covered} />
          {res.groups.map((g) => {
            const G = g.geometry, c = g.comparison, cell = "num py-1 text-right";
            return (
              <Type key={g.name} g={g} size={<>{tr("ช่วงบันได", "Flight")} {G.Lf.toFixed(2)} + {tr("ชาน", "landing")} {G.Ld.toFixed(2)} m, {tr("หนา", "waist")} {mm(g.t)} mm</>} n={count(g.members.length, "ช่วง", "flight")} open={open === g.name} toggle={() => toggle(g.name)}
                bars={<>{tr("ล่าง", "Bottom")} {bs(g.rebar.bot)}, {tr("บน", "top")} {bs(g.rebar.top0)} / {bs(g.rebar.top1)}<br />{tr("เหล็กกระจาย", "Distribution")} {bs(g.rebar.dist)}</>}>
                <Facts>{names(g.labels)}. {tr("กว้าง", "Width")} {G.width.toFixed(2)} m, {tr("สูง", "rise")} {G.rise.toFixed(2)} m, {G.angle.toFixed(1)}°{G.n_risers ? tr(`, ${G.n_risers} ขั้น ลูกตั้ง ${mm(G.riser ?? 0)} ลูกนอน ${mm(G.going ?? 0)} mm`, `, ${G.n_risers} risers ${mm(G.riser ?? 0)} / going ${mm(G.going ?? 0)} mm`) : ""}, fc' {g.fc.toFixed(0)} ksc, {g.grade}</Facts>
                <Flags flags={g.flags} />
                {g.figures && <Figures wide svg={Object.values(g.figures)} />}
                <table className="w-full">
                  <thead className="text-ink-400"><tr><th className="text-left font-medium">kN·m/m (kg-m/m), kN/m</th><th className="text-right font-medium">{tr("คานช่วงเดียว (คิดมือ)", "Simply supported (hand)")}</th><th className="text-right font-medium">FEM</th><th className="text-right font-medium">{tr("ค่าที่ใช้", "Used")}</th></tr></thead>
                  <tbody className="text-ink-200">
                    <tr className="border-t border-ink-800"><td>{tr("โมเมนต์บวก", "Positive moment")}</td><td className={cell}>{km(c.M_hand)}</td><td className={cell}>{km(c.M_fem)}</td><td className={cell}>{km((g.rebar.bot as SlabBars).Mu)}</td></tr>
                    <tr className="border-t border-ink-800"><td>{tr("โมเมนต์ลบที่คานพื้น / คานชานพัก", "Negative at floor beam / landing beam")}</td><td className={cell}>{tr("0 (หมุนได้)", "0 (pinned)")}</td><td className={cell}>{km(c.neg0_fem)} / {km(c.neg1_fem)}</td><td className={cell}>{km(g.rebar.top0.Mu)} / {km(g.rebar.top1.Mu)}</td></tr>
                    <tr className="border-t border-ink-800"><td>{tr("แรงเฉือนที่ขอบคาน", "Shear at the beam faces")}</td><td className={cell}>{c.V_hand.toFixed(1)}</td><td className={cell}>{c.V_fem == null ? "–" : c.V_fem.toFixed(1)}</td><td /></tr>
                    {c.N_fem != null && <tr className="border-t border-ink-800"><td>{tr("แรงอัดตามแนวบันไดจาก FEM (ทำหน้าที่ค้ำยัน)", "FEM axial compression along the flight (strut action)")}</td><td /><td className={cell}>{c.N_fem.toFixed(1)}</td><td /></tr>}
                  </tbody>
                </table>
                {c.wf != null && <Facts>{tr(`น้ำหนักที่ใช้คิดมือ ต่อพื้นที่ราบ (${c.combo}): ช่วงบันได ${c.wf.toFixed(2)} kN/m² ชาน ${(c.wl ?? 0).toFixed(2)} kN/m² แรงปฏิกิริยา ${(c.R0 ?? 0).toFixed(1)} / ${(c.R1 ?? 0).toFixed(1)} kN/m โมเมนต์มากสุดห่างคานพื้น ${(c.x ?? 0).toFixed(2)} m`,
                  `Hand check loads per plan area (${c.combo}): flight ${c.wf.toFixed(2)} kN/m², landing ${(c.wl ?? 0).toFixed(2)} kN/m²; reactions ${(c.R0 ?? 0).toFixed(1)} / ${(c.R1 ?? 0).toFixed(1)} kN/m; largest moment at ${(c.x ?? 0).toFixed(2)} m from the floor beam.`)}</Facts>}
                <Checks checks={g.checks} />
              </Type>
            );
          })}
          <Notes items={res.notes} th={res.notes_th} />
        </Result>
      )}
      <Foot busy={busy} dirty={dirty} onDone={onDone} save={save} />
    </>
  );
}
