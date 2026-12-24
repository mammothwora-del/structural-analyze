import { useEffect, useState, type ReactNode } from "react";
import { ductileDesign, type DuctileCheck, type DuctileJoint, type DuctileOptions, type DuctileResult, type DuctileType, type DuctileWall, type Hoop } from "../lib/ductile";
import { lang, tp, tr, type Pair } from "../lib/lang";
import type { Model } from "../lib/types";
import { useStore } from "../store";
import { Bars, Checks, count, Facts, Failed, Figures, Foot, Intro, mm, NotCovered, Pick, Result, Type, Working } from "./rebarCommon";
import { Icon } from "./icons";
import { Head, Notes } from "./tools/kit";

const m3 = (s: number) => s.toFixed(3).replace(/0$/, "");
const first = (t?: string) => (t ?? "").split(" ")[0];
const hoopText = (q: Hoop) => `${q.bar} @ ${m3(q.s)}${q.s_mid > q.s + 1e-9 ? ` / ${m3(q.s_mid)}` : ""}`;
const LEVEL: Record<string, Pair> = {
  none: ["ไม่ออกแบบ", "none"], ordinary: ["ธรรมดา", "ordinary"], intermediate: ["ความเหนียวจำกัด", "intermediate"], special: ["ความเหนียวพิเศษ", "special"],
  gravity: ["ไม่ใช่ส่วนของระบบรับแผ่นดินไหว", "not part of the seismic system"], unknown: ["ยังไม่รู้ระดับ", "not known yet"],
};
const level = (k: string) => (LEVEL[k] ? tp(LEVEL[k]) : k);

type Judged = { checks: DuctileCheck[]; governing: DuctileCheck | null; util: number | null; status: string };
/** One part of the frame: a line per type, opened to its drawings and all its checks. */
function Part<T extends { name: string }>({ title, items, judged, cells, body, open, toggle }: {
  title: string; items: T[]; judged: (t: T) => Judged; cells: (t: T) => [ReactNode, ReactNode, string]; body: (t: T) => ReactNode; open: string | null; toggle: (n: string) => void;
}) {
  if (!items.length) return null;
  return (
    <div className="mb-3">
      <div className="mb-1 mt-2 text-[13px] font-semibold text-ink-100">{title}</div>
      {items.map((t) => {
        const q = judged(t), [size, bars, n] = cells(t);
        return <Type key={t.name} g={{ name: t.name, status: q.status, util: q.util }} size={size} bars={bars} n={n} open={open === t.name} toggle={() => toggle(t.name)}>{body(t)}<Checks checks={q.checks} /></Type>;
      })}
    </div>
  );
}

function boundaryText(w: DuctileWall): string {
  const b = w.boundary;
  if (!b) return "";
  const z = b.zones[0];
  return [b.need ? tr("ต้องมีชิ้นส่วนขอบเขต", "boundary elements needed") : tr("ไม่ต้องมีชิ้นส่วนขอบเขต", "no boundary element needed"),
    z && tr(`${z.n}-${z.bar} ยาว ${mm(z.len)} มม. ปลอก ${z.hoop.bar} @ ${m3(z.hoop.s)}`, `${z.n}-${z.bar} over ${mm(z.len)} mm, hoops ${z.hoop.bar} @ ${m3(z.hoop.s)}`),
    b.column_ends.some(Boolean) && tr("มีเสาที่ปลายผนัง", "columns at the ends")].filter(Boolean).join(", ");
}

/** Ductile hoops, joints and special walls to DPT 1301/1302-61 chapter 5.2. The level follows the system of the seismic loads or the choice here. */
export function DuctileTab({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [opt, put] = useState<Partial<DuctileOptions>>(model.ductile ?? {});
  const [res, setRes] = useState<DuctileResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const setOpt = (o: Partial<DuctileOptions>) => { put(o); setDirty(true); };
  const run = async (o: Partial<DuctileOptions>) => {
    setBusy(true); setErr(null);
    try {
      const r = await ductileDesign(useStore.getState().model as Model, o, s.rcOptions);
      const bad = r.joints.find((j) => j.status === "fail") ?? r.beams.find((b) => b.ductile.status === "fail") ?? r.columns.find((c) => c.ductile.status === "fail") ?? r.walls.find((w) => w.ductile.status === "fail");
      setRes(r); setDirty(false); setOpen((p) => p ?? bad?.name ?? r.beams[0]?.name ?? r.walls[0]?.name ?? null);
    } catch (e) { setRes(null); setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { s.editModel((m) => { m.ductile = { frame: opt.frame ?? "auto", wall: opt.wall ?? "auto", hoops: opt.hoops ?? ["DB10", "DB12"] }; }); run(opt); };
  const toggle = (n: string) => setOpen((p) => (p === n ? null : n));
  const th = lang() === "th", L = res?.levels;
  const some = !!res && res.beams.length + res.columns.length + res.joints.length + res.walls.length > 0;
  const advice = (j: DuctileJoint) => j.checks.find((c) => c.ratio > 1 + 1e-9 && c.advice)?.advice;
  const tie = tr("ปลอก", "hoops");
  const beam = (t: DuctileType): [ReactNode, ReactNode, string] => {
    const q = t.rebar.hoop;
    return [`${mm(t.b)} × ${mm(t.h)} mm`, <>{tr("บน", "Top")} {first(t.rebar.top)}, {tr("ล่าง", "bottom")} {first(t.rebar.bottom)}<br />{tie} {q ? `${hoopText(q)}, ${q.legs as number} ${tr("ขา", "legs")}, 2h = ${mm(q.zone)} mm` : `${t.rebar.tie_bar} @ ${m3(t.rebar.tie_s)}`}</>, count(t.members.length, "ตัว", "beam")];
  };
  const column = (t: DuctileType): [ReactNode, ReactNode, string] => {
    const q = t.rebar.hoop;
    return [`${mm(t.b)} × ${mm(t.h)} mm`, <>{t.rebar.bars}<br />{tie} {q ? `${hoopText(q)}, ${q.full ? tr("ตลอดความสูง", "full height") : `l0 = ${mm(q.zone)} mm`}` : `${t.rebar.tie_bar} @ ${m3(t.rebar.tie_s)}`}</>, count(t.members.length, "ต้น", "column")];
  };
  const bySystem = (k?: string) => `${tr("ตามระบบรับแผ่นดินไหว", "From the seismic system")}${k ? `: ${level(k)}` : ""}`;
  return (
    <>
      <Intro>{tr("เหล็กปลอกของคานและเสา ข้อต่อคาน-เสา เสาแข็งแรงกว่าคาน และผนังเหนียวพิเศษ ตาม มยผ. 1301/1302-61 ข้อ 5.2 เหล็กที่ได้จากหน้านี้ใช้แทนเหล็กจากการออกแบบกำลัง ทั้งในแบบก่อสร้าง ตารางเหล็ก ปริมาณงาน และรายการคำนวณ ข้อของมาตรฐานที่ยังไม่ได้ตรวจแสดงไว้ด้านล่าง",
        "Hoops of beams and columns, beam-column joints, strong columns and special walls to DPT 1301/1302-61 chapter 5.2. The bars found here replace those of the member design in the drawings, the bar schedules, the quantities and the reports. The clauses that are not checked are listed below.")}</Intro>
      <Head tag="INPUT">{tr("ระดับความเหนียว", "Ductility level")}</Head>
      <div className="mb-2 grid grid-cols-2 gap-x-2.5 gap-y-2">
        <Pick label={tr("โครงต้านแรงดัด (คานและเสา)", "Moment frame (beams and columns)")} value={opt.frame ?? "auto"} onChange={(v) => setOpt({ ...opt, frame: v })}
          options={[["auto", bySystem(L?.frame_auto)], ["none", tr("ไม่ออกแบบ", "No seismic details")], ["ordinary", tr("ธรรมดา ข้อ 5.2.6", "Ordinary, 5.2.6")], ["intermediate", tr("ความเหนียวจำกัด ข้อ 5.2.7", "Intermediate, 5.2.7")], ["special", tr("ความเหนียวพิเศษ ข้อ 5.2.8 ถึง 5.2.10", "Special, 5.2.8 to 5.2.10")]]} />
        <Pick label={tr("ผนังรับแรงเฉือน", "Shear walls")} value={opt.wall ?? "auto"} onChange={(v) => setOpt({ ...opt, wall: v })}
          options={[["auto", bySystem(L?.wall_auto)], ["none", tr("ไม่ออกแบบ", "No seismic details")], ["special", tr("ผนังความเหนียวพิเศษ ข้อ 5.2.11", "Special walls, 5.2.11")]]} />
      </div>
      <Bars label={tr("ขนาดเหล็กปลอกที่ลองต่อจากขนาดในหน้าคานและเสา", "Hoop sizes to try after the stirrup size of the RC options")} sizes={["DB10", "DB12", "DB16"]} bars={opt.hoops ?? ["DB10", "DB12"]} onChange={(hoops) => setOpt({ ...opt, hoops })} />
      <Failed err={err} />
      {busy && !res && <Working>{tr("กำลังวิเคราะห์โมเดลและออกแบบเหล็กต้านแผ่นดินไหว อาคารหนึ่งหลังใช้ 10 ถึง 40 วินาที", "Analyzing the model and designing the seismic details, 10 to 40 seconds for a building")}</Working>}
      {res && L && (
        <>
          {some ? <Result title={tr(`คาน เสา ข้อต่อ และผนัง ${res.summary.n} แบบ`, `${res.summary.n} beam, column, joint and wall types`)} sum={{ ...res.summary, nc: res.summary.not_covered }} />
            : <Head>{tr("ระดับนี้ไม่มีส่วนที่ต้องออกแบบ", "Nothing designed for this level")}</Head>}
          <Facts>{tr("โครง", "Frame")}: {level(L.frame)}{L.frame_by === "choice" ? tr(" (เลือกเอง)", " (your choice)") : ""}, {tr("ผนัง", "walls")}: {level(L.wall)}{L.wall_by === "choice" ? tr(" (เลือกเอง)", " (your choice)") : ""}. {th ? L.why_th : L.why}</Facts>
          <div className="mt-2"><NotCovered items={res.not_covered.map((n) => ({ label: n.label, reason: th ? n.reason_th : n.reason }))} /></div>
          {some && <Facts>{tr("ระยะสองค่า (0.10 / 0.20) คือในช่วง 2h หรือ l0 จากข้อต่อ / บริเวณอื่น คลิกแต่ละแถวเพื่อดูแบบและผลตรวจทุกข้อ วางเมาส์บนผลตรวจเพื่อดูตัวเลขที่ใช้",
            "Two spacings (0.10 / 0.20) are those within 2h or l0 of the joints / elsewhere. Click a line for its drawings and every check. The numbers behind a check show when the pointer rests on it.")}</Facts>}
          <Part title={tr("ข้อต่อคาน-เสา", "Beam-column joints")} items={res.joints} judged={(j) => j} open={open} toggle={toggle}
            cells={(j) => [<>{mm(j.b)} × {mm(j.h)} mm, {th ? j.case_th : j.case}</>, <>{tr("เสา", "Column")} {j.column}{j.above ? ` / ${j.above}` : tr(" ยอดเสา", ", top")}<br />{j.ties ? `${tie} ${j.ties.n}-${j.ties.bar} @ ${m3(j.ties.s)}` : tr("ไม่มีเหล็กปลอก", "no hoops")}</>, count(j.n, "จุด", "joint")]}
            body={(j) => {
              const a = advice(j);
              return <>
                {a && <div className="flex items-start gap-1.5 leading-snug text-amber-300"><Icon name="alert" size={15} className="mt-px" /><span>{tr(`ข้อต่อเล็กเกินไปสำหรับเหล็กของคาน ใช้เสา ${a.side} × ${a.side} มม. หรือคอนกรีต fc' ${a.fc.toFixed(0)} ksc จึงจะพอสำหรับข้อต่อนี้ โปรแกรมไม่ได้แก้โมเดลให้`,
                  `The joint is too small for the bars of the beams. A column of ${a.side} × ${a.side} mm or concrete of fc' ${a.fc.toFixed(0)} ksc would do for this joint; the model is not changed.`)}</span></div>}
                <Figures svg={[j.figures.plan]} />
              </>;
            }} />
          <Part title={tr("คาน", "Beams")} items={res.beams} judged={(t) => t.ductile} open={open} toggle={toggle} cells={beam} body={(t) => <Figures svg={[t.figures.section, t.figures.hoops]} />} />
          <Part title={tr("เสา", "Columns")} items={res.columns} judged={(t) => t.ductile} open={open} toggle={toggle} cells={column}
            body={(t) => <>
              {t.rebar.bars0 && t.rebar.bars !== t.rebar.bars0 && <Facts>{tr(`เพิ่มเหล็กยืนจาก ${t.rebar.bars0} เป็น ${t.rebar.bars} ตามข้อกำหนดแผ่นดินไหว`, `Main bars raised from ${t.rebar.bars0} to ${t.rebar.bars} for the seismic rules.`)}</Facts>}
              <Figures svg={[t.figures.section, t.figures.hoops]} />
            </>} />
          <Part title={tr("ผนังเหนียวพิเศษ", "Special walls")} items={res.walls} judged={(w) => w.ductile} open={open} toggle={toggle}
            cells={(w) => [`${w.lw.toFixed(2)} × ${w.H.toFixed(2)} m, ${mm(w.t)} mm`, <>{tr("เหล็กตั้ง", "Vertical")} {w.rebar.v.bar} @ {m3(w.rebar.v.s / 100)}, {tr("เหล็กนอน", "horizontal")} {w.rebar.h.bar} @ {m3(w.rebar.h.s / 100)}<br />{boundaryText(w)}</>, count(w.n, "แผง", "wall")]}
            body={(w) => <Figures svg={[w.figures.elevation, w.figures.section]} />} />
          {some && (
            <>
              <div className="mb-2 mt-3 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-amber-200">
                <div className="flex items-center gap-1.5 font-semibold"><Icon name="alert" size={16} />{tr("ข้อของมาตรฐานที่ยังไม่ได้ตรวจ", "Clauses that are not checked")}</div>
                <ul className="mt-0.5 list-disc space-y-0.5 pl-6 leading-snug">{res.clauses.map((c) => <li key={c.clause}>{c.clause}: {th ? c.text_th : c.text}</li>)}</ul>
              </div>
              <Notes items={res.notes} th={res.notes_th} />
            </>
          )}
        </>
      )}
      <Foot busy={busy} dirty={dirty} onDone={onDone} save={save} />
    </>
  );
}
