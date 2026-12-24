import { api } from "../lib/api";
import { tp, tr, type Pair } from "../lib/lang";
import { pileShape } from "../lib/names";
import type { FootingOptions, Model, WallFootingKey, WallFootingOptions, WallFootingResult, WallOptions, WallResult } from "../lib/types";
import { useStore } from "../store";
import { at, Bars, Checks, count, Facts, Failed, Figures, Flags, Foot, GRADES, Intro, KG, mm, names, NotCovered, Nothing, Num, Options, Pick, Result, START, Type, useDesign, Working } from "./rebarCommon";
import { Notes } from "./tools/kit";

const ENDS: Record<"free" | "column" | "wall", Pair> = { free: ["ปลายอิสระ", "free"], column: ["เสา", "column"], wall: ["ผนังขวาง", "cross wall"] };

/** RC walls: vertical and horizontal bars and the bars at the ends, from the forces of the analysis in and across the plane. */
export function WallTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, dirty, toggle, save } = useDesign<WallOptions, WallResult>(model.wall_design ?? {}, (o) => api.walls(useStore.getState().model as Model, o), (m, o) => { m.wall_design = { ...o }; });
  const num = { opt, setOpt };
  if (res && !res.groups.length && !res.not_covered.length) return <><Nothing icon="wall" title={tr("โมเดลนี้ไม่มีผนัง คสล.", "This model has no reinforced concrete walls")}>{tr("วาดได้จากปุ่ม ผนัง ในขั้นตอนโมเดล", "Draw one with Wall in the Model step.")}</Nothing><Foot busy={false} onDone={onDone} /></>;
  return (
    <>
      <Intro>{tr("ความหนาและคอนกรีตมาจากโมเดล โปรแกรมเลือกเหล็ก แล้วตรวจผนังทีละชั้นกับทุกชุดรวมน้ำหนักประลัย: แรงแกนร่วมกับโมเมนต์ในและนอกระนาบ ความชะลูด แรงเฉือน และรอยต่อที่โคน ตาม วสท. 1008-38 / ACI 318-95 วิธีกำลัง", "Thickness and concrete come from the model. The program chooses the bars and checks every storey of each wall for every ultimate combination: axial force with bending in and across the plane, slenderness, shear, and the joint at the base (EIT 1008-38 / ACI 318-95 strength design).")} {START()}</Intro>
      <Options title={tr("ตัวเลือกของผนัง", "Wall options")}>
        <Pick label={tr("ชั้นคุณภาพเหล็ก", "Bar grade")} value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as WallOptions["grade"] })} />
        <Pick label={tr("จำนวนชั้นเหล็ก", "Layers of bars")} value={String(opt.layers ?? "auto")} options={[["auto", tr("อัตโนมัติ (2 ชั้นเมื่อหนา 20 ซม.)", "Auto (two from 20 cm)")], ["1", tr("ชั้นเดียว ตรงกลาง", "One, in the middle")], ["2", tr("สองชั้น ชิดผิวสองด้าน", "Two, one per face")]]}
          onChange={(v) => setOpt({ ...opt, layers: v === "auto" ? v : (+v as 1 | 2) })} />
        <Num {...num} k="cover" label={tr("ระยะหุ้ม (มม.)", "Clear cover (mm)")} scale={1000} step={5} />
        <Pick label={tr("รอยต่อที่โคนผนัง", "Joint under the wall")} value={(opt.joint_mu ?? 0.6) < 0.99 ? "0.6" : "1"} options={[["0.6", tr("ไม่ได้ทำผิวหยาบ (μ = 0.6)", "Not roughened (μ = 0.6)")], ["1", tr("ทำผิวหยาบลึก 6 มม. (μ = 1.0)", "Roughened to 6 mm (μ = 1.0)")]]} onChange={(v) => setOpt({ ...opt, joint_mu: +v })} />
        <Num {...num} k="s_min" label={tr("ระยะเรียงน้อยสุด (มม.)", "Min. bar spacing (mm)")} scale={1000} step={25} />
        <Num {...num} k="s_max" label={tr("ระยะเรียงมากสุด (มม.)", "Max. bar spacing (mm)")} scale={1000} step={25} />
      </Options>
      <Bars sizes={["DB10", "DB12", "DB16", "DB20"]} bars={opt.bars ?? ["DB10", "DB12", "DB16"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังออกแบบผนัง", "Designing the walls")}</Working>}
      {res && (
        <Result title={tr(`ผนัง ${res.summary.n_walls} แผง ใน ${res.summary.n} แบบ`, `${count(res.summary.n_walls, "", "wall")} in ${count(res.summary.n, "", "type")}`)} sum={{ ...res.summary, nc: res.summary.n_not_covered }}>
          <NotCovered items={res.not_covered} />
          {res.groups.map((g) => {
            const r = g.rebar, tie = r.ends?.tie;
            return (
              <Type key={g.name} g={g} size={<>{tr("ยาว", "")} {g.lw.toFixed(2)} × {tr("สูง", "")} {g.H.toFixed(2)} m{tr("", " high")}, {tr("หนา", "t")} {mm(g.t)} mm</>} n={count(g.n, "แผง", "wall")} open={open === g.name} toggle={() => toggle(g.name)}
                bars={<>{tr("เหล็กตั้ง", "Vertical")} {at(r.v.bar, r.v.s)}, {tr("เหล็กนอน", "horizontal")} {at(r.h.bar, r.h.s)}<br />{r.layers === 2 ? tr("สองชั้น", "two layers") : tr("ชั้นเดียว", "one layer")}{r.ends ? `, ${tr("ปลายผนัง", "ends")} ${r.ends.n}-${r.ends.bar}` : ""}</>}>
                <Facts>{names(g.labels)}. {tr("ปลายผนัง", "Ends")}: {g.ends.map((e) => tp(ENDS[e])).join(" / ")}, k Lu = {(g.k * g.lu).toFixed(2)} m, fc' {g.fc.toFixed(0)} ksc, {g.grade}, {tr("ระยะหุ้ม", "cover")} {(r.cover * 10).toFixed(0)} mm</Facts>
                <Flags flags={g.flags} />
                {g.figures && <Figures svg={[g.figures.elevation, g.figures.section]} />}
                <Facts>{tr("เหล็กต่อเมตร: เหล็กตั้ง", "Steel per metre: vertical")} {r.v.As.toFixed(2)} cm², {tr("เหล็กนอน", "horizontal")} {r.h.As.toFixed(2)} cm²{tie ? `, ${tr("ปลอกที่ปลาย", "ends tied with")} ${at(tie.bar, tie.s)}` : ""}, {tr("ระยะทาบ", "laps")} {Object.entries(r.length).map(([b, l]) => `${b} ${(Math.ceil(l.lap / 5) * 5 / 100).toFixed(2)} m`).join(", ")}</Facts>
                <Checks checks={g.checks} />
                {g.hand?.applies && <Facts>{tr(`เทียบมือเฉพาะแรงแกนด้วยสูตรข้อ ${g.hand.clause}`, `Hand check of the axial force with the formula of ${g.hand.clause}`)}: Pu {g.hand.Pu.toFixed(0)} kN ({(g.hand.Pu * KG / 1000).toFixed(1)} t), φPnw {g.hand.phiPnw.toFixed(0)} kN ({(g.hand.phiPnw * KG / 1000).toFixed(1)} t). {tr("ไม่นับเป็นผลตรวจ", "Not part of the result.")}</Facts>}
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

const KEYS: WallFootingKey[] = ["B", "t", "rows", "pile_step", "gap"];

/** Footings under the RC walls that stand on the ground: a strip on soil, or a pile cap along the walls. */
export function WallFootingTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, dirty, toggle, save } = useDesign<WallFootingOptions, WallFootingResult>(
    { ...model.foundation_design, ...model.wall_footing },
    async (o) => {
      const m = useStore.getState().model as Model, r = await api.wallFootings(m, o);
      if (useStore.getState().model === m) useStore.setState({ wallFootings: r.groups });
      return r;
    },
    (m, o) => {
      const own = Object.fromEntries(KEYS.map((k) => [k, o[k]])), rest = Object.fromEntries(Object.entries(o).filter(([k]) => !KEYS.includes(k as WallFootingKey)));
      m.wall_footing = own; m.foundation_design = { ...m.foundation_design, ...rest };
    });
  const num = { opt, setOpt }, auto = tr("โปรแกรมเลือก", "chosen by the program");
  const piles = res?.type === "piles";
  if (res && !res.groups.length && !res.not_covered.length) return <><Nothing icon="wallfooting" title={tr("ไม่มีผนัง คสล. ที่ตั้งบนพื้นดิน", "No reinforced concrete wall of this model stands on the ground")} /><Foot busy={false} onDone={onDone} /></>;
  return (
    <>
      <Intro>{tr("ผนังที่มาบรรจบกันบนพื้นดินใช้ฐานเดียวกัน รวมเสาที่อยู่บนแนวผนังด้วย โปรแกรมเลือกความกว้าง ความหนา และเสาเข็มจากน้ำหนักใช้งาน แล้วเลือกเหล็กจากทุกชุดรวมน้ำหนักประลัย (วสท. 1008-38 / ACI 318-95) ถ้าต้องการกำหนดขนาดเองให้พิมพ์ลงในช่อง แรงแบกทานของดินอยู่ในแท็บหน้าตัด ขนาดเข็มและกำลังปลอดภัยอยู่ในหน้าจุดต่อ",
        "One footing under all walls that meet on the ground, together with the columns on their lines. The program chooses the width, the thickness and the piles from the service loads, then the bars for every ultimate combination (EIT 1008-38 / ACI 318-95). Type a size to use it instead. Allowable bearing pressure is in the Sections tab; pile size and safe load are in Connections.")} {START()}</Intro>
      <Options title={tr("ขนาดฐานใต้ผนัง", "Size of the footings under walls")}>
        <Num {...num} k="B" label={tr("ความกว้าง (ม.)", "Width (m)")} step={0.05} placeholder={auto} />
        <Num {...num} k="t" label={tr("ความหนา (ม.)", "Thickness (m)")} step={0.05} placeholder={auto} />
        <Num {...num} k="rows" label={tr("แถวเสาเข็ม (1 ถึง 4)", "Rows of piles (1 to 4)")} step={1} placeholder={auto} />
        <Num {...num} k="pile_step" label={tr("ระยะเข็มตามแนวผนัง (ม.)", "Pile spacing along the wall (m)")} step={0.05} placeholder={auto} />
        <Num {...num} k="gap" label={tr("ฐานต่อเนื่องผ่านช่องเปิดไม่เกิน (ม.)", "Strip runs through openings up to (m)")} step={0.1} />
      </Options>
      <Options title={tr("ใช้ร่วมกับฐานรากเสา", "Shared with the column footings")}>
        <Pick label={tr("ชนิดฐานราก", "Footing type")} value={opt.type ?? "auto"} options={[["auto", tr("อัตโนมัติ (มีเข็มเมื่อเปิดในหน้าจุดต่อ)", "Auto (piles if on in Connections)")], ["piles", tr("ฐานรากบนเสาเข็ม", "Pile cap")], ["spread", tr("ฐานแผ่บนดิน", "Strip on soil")]]} onChange={(v) => setOpt({ ...opt, type: v as FootingOptions["type"] })} />
        <Pick label={tr("ชั้นคุณภาพเหล็ก", "Bar grade")} value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as FootingOptions["grade"] })} />
        <Num {...num} k="cover" label={tr("ระยะหุ้ม (มม.)", "Clear cover (mm)")} scale={1000} step={5} />
        <Num {...num} k="fc" label={tr("คอนกรีต fc' (ksc)", "Concrete fc' (ksc)")} step={10} placeholder={tr("ตามผนัง", "that of the wall")} />
      </Options>
      <Bars sizes={["DB12", "DB16", "DB20", "DB25", "DB28"]} bars={opt.bars ?? ["DB12", "DB16", "DB20", "DB25"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังออกแบบฐานใต้ผนัง", "Designing the footings under walls")}</Working>}
      {res && (
        <Result title={tr(`${piles ? "ฐานบนเสาเข็มตามแนวผนัง" : "ฐานแผ่ตามแนวผนัง"} ${res.summary.n_footings} ฐาน ใน ${res.summary.n} แบบ`, `${piles ? "Pile caps along the walls" : "Strip footings on soil"}: ${count(res.summary.n_footings, "", "footing")} in ${count(res.summary.n, "", "type")}`)} sum={{ ...res.summary, nc: res.summary.not_covered + res.summary.n_not_covered }}>
          <NotCovered items={res.not_covered} />
          {res.groups.map((g) => {
            const { T, L, top, wall } = g.rebar;
            return (
              <Type key={g.name} g={g} n={count(g.n, "ฐาน", "footing")} open={open === g.name} toggle={() => toggle(g.name)}
                size={<>{tr("กว้าง", "width")} {g.B.toFixed(2)}, {tr("หนา", "thickness")} {g.t.toFixed(2)} m, {tr("ผนังยาว", "walls")} {g.length.toFixed(2)} m{g.piles ? tr(`, เข็ม ${g.piles.n} ต้น`, `, ${g.piles.n} piles`) : ""}</>}
                bars={T && L ? <>{tr("ขวางแนว", "Across")} {at(T.bar, T.s)}, {tr("ตามแนว", "along")} {L.n}-{L.bar}{top?.n ? `, ${tr("บน", "top")} ${top.n}-${top.bar}` : ""}</> : tr("ไม่มีเหล็ก ดูเหตุผลด้านใน", "no bars: see inside")}>
                <Facts>{names(g.members)}. fc' {g.fc.toFixed(0)} ksc, {g.grade}, {tr("ระยะหุ้ม", "cover")} {(g.cover * 10).toFixed(0)} mm{g.piles ? tr(`, เข็ม${pileShape(g.piles.shape)} ${mm(g.piles.size)} mm ${g.piles.rows} แถว`, `, ${g.piles.shape} piles ${mm(g.piles.size)} mm in ${g.piles.rows} ${g.piles.rows === 1 ? "row" : "rows"}`) : ""}</Facts>
                <Flags flags={g.flags} />
                {g.figures.plan && g.figures.section && <Figures svg={[g.figures.plan, g.figures.section]} />}
                {wall && <Facts>{tr("เหล็กผนังที่ฝังลงฐาน", "Wall bars into the footing")}: {at(wall.bar, wall.s)} {wall.layers === 2 ? tr("ทั้งสองชั้น", "in both layers") : tr("ชั้นเดียว", "in one layer")} {tr("เหมือนผนังด้านบน", "as in the wall above")}</Facts>}
                <Checks checks={g.checks} />
              </Type>
            );
          })}
          {res.groups.some((g) => g.rebar.T) && <Facts>{tr("ฐานชุดนี้เขียนไว้ในภาพ 3 มิติแล้ว จนกว่าจะแก้โมเดล", "These footings are now drawn in the 3D view, until the model changes.")}</Facts>}
          <Notes items={res.notes} th={res.notes_th} />
        </Result>
      )}
      <Foot busy={busy} dirty={dirty} onDone={onDone} save={save} />
    </>
  );
}
