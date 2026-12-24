import { useState } from "react";
import { api } from "../lib/api";
import { noteText } from "../lib/checks";
import { tr } from "../lib/lang";
import type { FootingBars, FootingOptions, FootingResult, Model } from "../lib/types";
import { useStore } from "../store";
import { DuctileTab } from "./DuctileRebar";
import { Icon, type IconName } from "./icons";
import { Bars, Checks, count, Facts, Failed, Figures, Flags, Foot, GRADES, Intro, names, Num, Options, Pick, Result, START, Type, useDesign, Working } from "./rebarCommon";
import { SlabTab } from "./SlabRebar";
import { StairTab } from "./StairRebar";
import { Notes } from "./tools/kit";
import { WallFootingTab, WallTab } from "./WallRebar";

type Tab = ReturnType<typeof useStore.getState>["rebarTab"];
const bar = (b: FootingBars) => `${b.n}-${b.bar} @ ${(b.s / 100).toFixed(3).replace(/0$/, "")}`;

/** Reinforcement design of the RC footings (spread footings or pile caps) with plan and section details. */
function FootingTab({ onDone }: { onDone: () => void }) {
  const model = useStore((s) => s.model) as Model;
  const { opt, setOpt, res, err, busy, open, dirty, toggle, save } = useDesign<FootingOptions, FootingResult>(model.foundation_design ?? {},
    (o) => api.foundations(useStore.getState().model as Model, o, useStore.getState().rcOptions), (m, o) => { m.foundation_design = { ...o } as Model["foundation_design"]; });
  const num = { opt, setOpt };
  return (
    <>
      <Intro>{tr("ขนาดฐานรากมาจากโมเดล โปรแกรมเลือกเหล็กล่างให้ แล้วตรวจฐานแต่ละแบบกับทุกชุดรวมน้ำหนักประลัย ตาม วสท. 1008-38 / ACI 318-95 วิธีกำลัง", "Footing sizes come from the model. The program chooses the bottom bars and checks each footing type for every ultimate combination (EIT 1008-38 / ACI 318-95 strength design).")} {START()}</Intro>
      <Options title={tr("ตัวเลือกของฐานราก", "Footing options")}>
        <Pick label={tr("ชนิดฐานราก", "Footing type")} value={opt.type ?? "auto"} onChange={(v) => setOpt({ ...opt, type: v })}
          options={[["auto", tr("อัตโนมัติ (มีเข็มเมื่อเปิดในหน้าจุดต่อ)", "Auto (piles if on in Connections)")], ["piles", tr("ฐานรากบนเสาเข็ม", "Pile cap")], ["spread", tr("ฐานแผ่บนดิน", "Spread footing on soil")]]} />
        <Pick label={tr("ชั้นคุณภาพเหล็ก", "Bar grade")} value={opt.grade ?? "SD40"} options={GRADES} onChange={(v) => setOpt({ ...opt, grade: v as FootingOptions["grade"] })} />
        <Num {...num} k="cover" label={tr("ระยะหุ้ม (มม.)", "Clear cover (mm)")} scale={1000} step={5} />
        <Num {...num} k="fc" label={tr("คอนกรีต fc' (ksc)", "Concrete fc' (ksc)")} step={10} placeholder={tr("ตามเสา", "that of the column")} />
        <Num {...num} k="s_min" label={tr("ระยะเรียงน้อยสุด (มม.)", "Min. bar spacing (mm)")} scale={1000} step={25} />
        <Num {...num} k="s_max" label={tr("ระยะเรียงมากสุด (มม.)", "Max. bar spacing (mm)")} scale={1000} step={25} />
        <Pick label={tr("ปลายเหล็ก", "Bar ends")} value={opt.hooks ?? "always"} options={[["always", tr("งอฉาก 90° ทุกปลาย", "90° hooks at all ends")], ["auto", tr("งอเฉพาะที่จำเป็น", "Hooks only where needed")]]} onChange={(v) => setOpt({ ...opt, hooks: v })} />
        <Num {...num} k="fs_overturning" label={tr("FS กันพลิกคว่ำ (ฐานแผ่)", "FS overturning (soil)")} step={0.1} />
      </Options>
      <Bars sizes={["DB12", "DB16", "DB20", "DB25", "DB28"]} bars={opt.bars ?? ["DB12", "DB16", "DB20", "DB25"]} onChange={(bars) => setOpt({ ...opt, bars })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังออกแบบฐานราก", "Designing the footings")}</Working>}
      {res && (
        <Result title={tr(`${res.type === "piles" ? "ฐานรากบนเสาเข็ม" : "ฐานแผ่"} ${res.summary.n_footings} ฐาน ใน ${res.summary.n} แบบ`, `${res.type === "piles" ? "Pile caps" : "Spread footings"}: ${res.summary.n_footings} in ${res.summary.n} types`)} sum={{ ...res.summary, nc: res.summary.not_covered }}>
          {res.groups.map((g) => {
            const { x, y, dowels } = g.rebar;
            return (
              <Type key={g.name} g={g} size={`${g.B.toFixed(2)} × ${g.L.toFixed(2)} × ${g.t.toFixed(2)} m`} n={count(g.members.length, "ฐาน", "footing")} open={open === g.name} toggle={() => toggle(g.name)}
                bars={x && y ? <>X {bar(x)}, Y {bar(y)}</> : noteText(g.reason)}>
                <Facts>{names(g.members)}. {tr("เสา", "Column")} {g.column?.section}, fc' {g.fc.toFixed(0)} ksc, {g.grade}, {tr("ระยะหุ้ม", "cover")} {(g.cover * 10).toFixed(0)} mm</Facts>
                <Flags flags={g.flags} />
                {g.figures && <Figures svg={[g.figures.plan, g.figures.section]} />}
                {dowels && <Facts>{tr("เหล็กเดือยเสา อย่างน้อย", "Dowels: at least")} 0.005 Ag = {dowels.As_min.toFixed(2)} cm²{dowels.bar ? tr(` เหล็กเสา ${dowels.n}-${dowels.bar}`, `, column bars ${dowels.n}-${dowels.bar}`) : `, ${dowels.source}`}</Facts>}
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

/** Reinforcement design and details of RC footings, slabs, stairs, walls and the footings under walls, and the seismic details of the frame. */
export function RebarDialog({ onDone }: { onDone: () => void }) {
  const [tab, setTab] = useState<Tab>(useStore.getState().rebarTab);
  const tabs: [Tab, IconName, string][] = [["footings", "footing", tr("ฐานราก", "Footings")], ["slabs", "slab", tr("พื้น", "Slabs")], ["stairs", "stair", tr("บันได", "Stairs")], ["walls", "wall", tr("ผนัง", "Walls")],
    ["wall_footings", "wallfooting", tr("ฐานใต้ผนัง", "Wall footings")], ["ductile", "hoops", tr("เหล็กแผ่นดินไหว", "Seismic bars")]];
  const Body = { footings: FootingTab, slabs: SlabTab, stairs: StairTab, walls: WallTab, wall_footings: WallFootingTab, ductile: DuctileTab }[tab];
  return (
    <>
      <div role="tablist" className="mb-3 flex gap-1 rounded-lg bg-ink-800 p-1">
        {tabs.map(([k, icon, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => { setTab(k); useStore.setState({ rebarTab: k }); }}
            className={`flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-md px-2 py-1.5 text-[13px] ${tab === k ? "bg-accent font-semibold text-ink-950" : "text-ink-300 hover:text-ink-100"}`}><Icon name={icon} size={19} mono={tab === k} />{l}</button>
        ))}
      </div>
      <Body onDone={onDone} />
    </>
  );
}
