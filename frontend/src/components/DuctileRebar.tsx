import { useEffect, useState, type ReactNode } from "react";
import { ductileDesign, type DuctileCheck, type DuctileJoint, type DuctileOptions, type DuctileResult, type DuctileType, type DuctileWall, type Hoop } from "../lib/ductile";
import type { Model } from "../lib/types";
import { useStore } from "../store";
import { pct, tone, val } from "./rebarCommon";

const mm = (m: number) => (m * 1000).toFixed(0);
const m3 = (s: number) => s.toFixed(3).replace(/0$/, "");
const first = (t?: string) => (t ?? "").split(" ")[0];
const hoopText = (q: Hoop) => `${q.bar} @ ${m3(q.s)}${q.s_mid > q.s + 1e-9 ? ` / ${m3(q.s_mid)}` : ""}`;
const count = (n: number, one: string, thai: string, th: boolean) => (th ? `${n} ${thai}` : `${n} ${one}${n === 1 ? "" : "s"}`);
const LEVEL: Record<string, string> = { none: "none", ordinary: "ordinary (ธรรมดา)", intermediate: "intermediate (ความเหนียวจำกัด)", special: "special (ความเหนียวพิเศษ)", gravity: "not part of the seismic system", unknown: "not known yet" };

/** One table of types: a line per type, opened to its drawings and all its checks. */
function Part<T extends { name: string }>({ title, items, judged, cells, body, open, toggle, th }: {
  title: string; items: T[]; judged: (t: T) => { checks: DuctileCheck[]; governing: DuctileCheck | null; util: number | null; status: string };
  cells: (t: T) => [string, string, string]; body: (t: T) => ReactNode; open: string | null; toggle: (n: string) => void; th: boolean;
}) {
  if (!items.length) return null;
  return (
    <>
      <div className="font-semibold text-ink-200 mt-2 mb-0.5">{title}</div>
      <table className="w-full mb-1">
        <tbody>
          {items.map((t) => {
            const q = judged(t), [size, bars, n] = cells(t);
            return [
              <tr key={t.name} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => toggle(t.name)}>
                <td className="text-ink-200 whitespace-nowrap pr-2">{open === t.name ? "▾" : "▸"} {t.name} · {size}</td>
                <td className="text-ink-400">{bars}</td>
                <td className="text-ink-500 whitespace-nowrap">{n}</td>
                <td className={`num pl-2 text-right ${tone(q)}`} title={q.governing ? (th ? q.governing.name_th : q.governing.name) : ""}>{q.status === "not_covered" ? "not covered" : pct(q.util)}</td>
              </tr>,
              open === t.name && (
                <tr key={`${t.name}-d`}><td colSpan={4} className="pl-3 pb-2">
                  {body(t)}
                  <table className="w-full mb-1"><tbody>
                    {q.checks.map((c, k) => (
                      <tr key={k} className="border-t border-ink-800" title={Object.entries(c.detail).map(([a, v]) => `${a}: ${typeof v === "number" ? +v.toFixed(3) : String(v)}`).join("\n")}>
                        <td className="text-ink-300">{th ? c.name_th : c.name} <span className="text-ink-500">[{c.clause}]</span></td>
                        <td className="text-ink-500">{[c.combo, c.where].filter(Boolean).join(" · ")}</td>
                        <td className="num text-right text-ink-300">{val(c, c.demand)} / {val(c, c.capacity)}</td>
                        <td className={`num text-right ${c.ratio > 1 + 1e-9 ? "text-red-300" : "text-ink-200"}`}>{pct(c.ratio)}</td>
                      </tr>
                    ))}
                  </tbody></table>
                </td></tr>
              ),
            ];
          })}
        </tbody>
      </table>
    </>
  );
}

const Figures = ({ svg }: { svg: (string | undefined)[] }) => {
  const s = svg.filter((x): x is string => !!x);
  return <div className={`grid gap-1.5 my-1.5 items-start ${s.length > 1 ? "grid-cols-2" : "grid-cols-[minmax(0,26rem)]"}`}>{s.map((x, k) => <div key={k} className="rounded bg-white p-1" dangerouslySetInnerHTML={{ __html: x }} />)}</div>;
};

function boundaryText(w: DuctileWall, th: boolean): string {
  const b = w.boundary;
  if (!b) return "";
  const z = b.zones[0], cols = b.column_ends.some(Boolean);
  const need = th ? (b.need ? "ต้องมีชิ้นส่วนขอบเขต" : "ไม่ต้องมีชิ้นส่วนขอบเขต") : b.need ? "boundary elements needed" : "no boundary element needed";
  const hoop = !z ? "" : th ? `: ${z.n}-${z.bar} ยาว ${mm(z.len)} มม. ปลอก ${z.hoop.bar} @ ${m3(z.hoop.s)}` : `: ${z.n}-${z.bar} over ${mm(z.len)} mm, hoops ${z.hoop.bar} @ ${m3(z.hoop.s)}`;
  return ` · ${need}${hoop}${cols ? (th ? " · มีเสาที่ปลายกำแพง" : " · columns at the ends") : ""}`;
}

/** Ductile hoops, joints and special walls to DPT 1301/1302-61 chapter 5.2. The level follows the system of the seismic loads or the choice here. */
export function DuctileTab({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [opt, setOpt] = useState<Partial<DuctileOptions>>(model.ductile ?? {});
  const [res, setRes] = useState<DuctileResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [th, setTh] = useState(model.settings.standard === "TH");
  const run = async (o: Partial<DuctileOptions>) => {
    setBusy(true); setErr(null);
    try {
      const r = await ductileDesign(useStore.getState().model as Model, o, s.rcOptions);
      const bad = r.joints.find((j) => j.status === "fail") ?? r.beams.find((b) => b.ductile.status === "fail") ?? r.columns.find((c) => c.ductile.status === "fail");
      setRes(r); setOpen((p) => p ?? bad?.name ?? r.beams[0]?.name ?? r.walls[0]?.name ?? null);
    } catch (e) { setRes(null); setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(opt); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => { s.editModel((m) => { m.ductile = { frame: opt.frame ?? "auto", wall: opt.wall ?? "auto", hoops: opt.hoops ?? ["DB10", "DB12"] }; }); run(opt); };
  const toggle = (n: string) => setOpen((p) => (p === n ? null : n));
  const hoops = opt.hoops ?? ["DB10", "DB12"];
  const L = res?.levels;
  const some = !!res && res.beams.length + res.columns.length + res.joints.length + res.walls.length > 0;
  const advice = (j: DuctileJoint) => j.checks.find((c) => c.ratio > 1 + 1e-9 && c.advice)?.advice;
  const tie = th ? "ปลอก" : "hoops";
  const beam = (t: DuctileType): [string, string, string] => {
    const q = t.rebar.hoop;
    return [`${mm(t.b)}×${mm(t.h)}`, `${th ? "บน" : "Top"} ${first(t.rebar.top)} · ${th ? "ล่าง" : "bottom"} ${first(t.rebar.bottom)} · ${tie} ${q ? `${hoopText(q)}, ${q.legs as number} ${th ? "ขา" : "legs"}, 2h = ${mm(q.zone)}` : `${t.rebar.tie_bar} @ ${m3(t.rebar.tie_s)}`}`, count(t.members.length, "beam", "ตัว", th)];
  };
  const column = (t: DuctileType): [string, string, string] => {
    const q = t.rebar.hoop;
    return [`${mm(t.b)}×${mm(t.h)}`, `${t.rebar.bars} · ${tie} ${q ? `${hoopText(q)}, ${q.full ? (th ? "ตลอดความสูง" : "full height") : `l0 = ${mm(q.zone)}`}` : `${t.rebar.tie_bar} @ ${m3(t.rebar.tie_s)}`}`, count(t.members.length, "column", "ต้น", th)];
  };
  return (
    <>
      <div className="text-ink-500 mb-2">
        Hoops of beams and columns, beam-column joints, strong columns and special walls to DPT 1301/1302-61 (มยผ. 1301/1302-61) chapter 5.2. The bars found here replace those of the member design in the drawings, the bar schedules, the quantities and the reports.
        The clauses that are not checked are listed below.
      </div>
      <div className="font-semibold text-ink-200 mb-1">Ductility level <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
      <div className="grid grid-cols-2 gap-1.5 mb-1.5">
        <label className="text-ink-400">Moment frame (โครงต้านแรงดัด)
          <select className="input mt-0.5" value={opt.frame ?? "auto"} onChange={(e) => setOpt({ ...opt, frame: e.target.value as DuctileOptions["frame"] })}>
            <option value="auto">From the seismic system{L ? `: ${LEVEL[L.frame_auto] ?? L.frame_auto}` : ""}</option>
            <option value="none">No seismic details (ไม่ออกแบบ)</option>
            <option value="ordinary">Ordinary, 5.2.6 (ธรรมดา)</option>
            <option value="intermediate">Intermediate, 5.2.7 (ความเหนียวจำกัด)</option>
            <option value="special">Special, 5.2.8 to 5.2.10 (ความเหนียวพิเศษ)</option>
          </select>
        </label>
        <label className="text-ink-400">Shear walls (กำแพงรับแรงเฉือน)
          <select className="input mt-0.5" value={opt.wall ?? "auto"} onChange={(e) => setOpt({ ...opt, wall: e.target.value as DuctileOptions["wall"] })}>
            <option value="auto">From the seismic system{L ? `: ${LEVEL[L.wall_auto] ?? L.wall_auto}` : ""}</option>
            <option value="none">No seismic details (ไม่ออกแบบ)</option>
            <option value="special">Special walls, 5.2.11 (ความเหนียวพิเศษ)</option>
          </select>
        </label>
      </div>
      <div className="text-ink-400 mb-2">Hoop sizes to try after the stirrup size of the RC options:
        {["DB10", "DB12", "DB16"].map((b) => (
          <label key={b} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={hoops.includes(b)}
            onChange={(e) => setOpt({ ...opt, hoops: e.target.checked ? [...hoops, b] : hoops.filter((x) => x !== b) })} />{b}</label>
        ))}
      </div>
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
      {busy && !res && <div className="text-ink-400 mb-2">Analysing the model and designing the seismic details… (10 to 40 seconds for a building)</div>}
      {res && L && (
        <>
          <div className="flex items-center gap-2 mb-1 mt-1">
            <span className="font-semibold text-ink-200 flex-1">{some ? `${res.summary.n} beam, column, joint and wall types · ok ${res.summary.ok} · fail ${res.summary.fail}${res.summary.not_covered ? ` · not covered ${res.summary.not_covered}` : ""}` : "Nothing designed for this level"}</span>
            <button className="btn !py-0.5 !px-1.5" onClick={() => setTh(!th)}>{th ? "English" : "ไทย"}</button>
            {some && <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>}
          </div>
          <div className="text-ink-400 mb-1">Frame: {LEVEL[L.frame] ?? L.frame}{L.frame_by === "choice" ? ", your choice" : ""}. Walls: {LEVEL[L.wall] ?? L.wall}{L.wall_by === "choice" ? ", your choice" : ""}. {th ? L.why_th : L.why}</div>
          {res.not_covered.map((n, k) => <div key={k} className="text-amber-300">⚠ {n.label}: {th ? n.reason_th : n.reason}</div>)}
          {some && <div className="text-ink-500 mt-1">{th ? "ระยะสองค่า (0.10 / 0.20 ม.): ภายใน 2h หรือ l0 จากข้อต่อ / บริเวณอื่น คลิกแต่ละแถวเพื่อดูแบบและผลตรวจทุกข้อ วางเมาส์บนผลตรวจเพื่อดูตัวเลขที่ใช้"
            : "Two spacings (0.10 / 0.20 m): within 2h or l0 of the joints / elsewhere. Click a line for its drawings and every check; the numbers behind a check show when the pointer rests on it."}</div>}
          <Part title="Beam-column joints (ข้อต่อคาน-เสา)" items={res.joints} judged={(j) => j} th={th} open={open} toggle={toggle}
            cells={(j) => [`${mm(j.b)}×${mm(j.h)}`, `${th ? "เสา" : "column"} ${j.column}${j.above ? ` / ${j.above}` : th ? " ยอดเสา" : ", top"} · ${j.ties ? `${tie} ${j.ties.n}-${j.ties.bar} @ ${m3(j.ties.s)}` : th ? "ไม่มีเหล็กปลอก" : "no hoops"} · ${th ? j.case_th : j.case}`, count(j.n, "joint", "จุด", th)]}
            body={(j) => {
              const a = advice(j);
              return <>
                {a && <div className="text-amber-300">⚠ {th ? `ข้อต่อเล็กเกินไปสำหรับเหล็กของคาน ใช้เสา ${a.side} × ${a.side} มม. หรือคอนกรีต fc' ${a.fc.toFixed(0)} กก./ตร.ซม. จึงจะพอสำหรับข้อต่อนี้ โปรแกรมไม่ได้แก้โมเดลให้`
                  : `The joint is too small for the bars of the beams. A column of ${a.side} × ${a.side} mm or concrete of fc' ${a.fc.toFixed(0)} ksc would do for this joint; the model is not changed.`}</div>}
                <Figures svg={[j.figures.plan]} />
              </>;
            }} />
          <Part title="Beams (คาน)" items={res.beams} judged={(t) => t.ductile} th={th} open={open} toggle={toggle} cells={beam} body={(t) => <Figures svg={[t.figures.section, t.figures.hoops]} />} />
          <Part title="Columns (เสา)" items={res.columns} judged={(t) => t.ductile} th={th} open={open} toggle={toggle} cells={column}
            body={(t) => <>
              {t.rebar.bars0 && t.rebar.bars !== t.rebar.bars0 && <div className="text-ink-400">{th ? `เพิ่มเหล็กยืนจาก ${t.rebar.bars0} เป็น ${t.rebar.bars} ตามข้อกำหนดแผ่นดินไหว` : `Main bars raised from ${t.rebar.bars0} to ${t.rebar.bars} for the seismic rules.`}</div>}
              <Figures svg={[t.figures.section, t.figures.hoops]} />
            </>} />
          <Part title="Special walls (กำแพงเหนียวพิเศษ)" items={res.walls} judged={(w) => w.ductile} th={th} open={open} toggle={toggle}
            cells={(w) => [`${w.lw.toFixed(2)} × ${w.H.toFixed(2)} m, ${mm(w.t)} mm`, `V ${w.rebar.v.bar} @ ${m3(w.rebar.v.s / 100)} · H ${w.rebar.h.bar} @ ${m3(w.rebar.h.s / 100)}${boundaryText(w, th)}`, count(w.n, "wall", "แผง", th)]}
            body={(w) => <Figures svg={[w.figures.elevation, w.figures.section]} />} />
          {some && (
            <>
              <div className="font-semibold text-ink-200 mt-2 mb-0.5">{th ? "ข้อของมาตรฐานที่ยังไม่ได้ตรวจ" : "Clauses that are not checked"}</div>
              <ul className="list-disc pl-4 space-y-0.5 text-amber-300 mb-2">{res.clauses.map((c) => <li key={c.clause}>{c.clause}: {th ? c.text_th : c.text}</li>)}</ul>
              <ul className="list-disc pl-4 space-y-0.5 text-ink-500 mb-2">{(th ? res.notes_th : res.notes).map((n, k) => <li key={k}>{n}</li>)}</ul>
            </>
          )}
        </>
      )}
      <div className="flex gap-2">
        <button className="btn flex-1" onClick={onDone}>Close</button>
        <button className="btn-primary flex-1" disabled={busy} onClick={save}>{busy ? "Designing…" : "Save options to the model and design"}</button>
      </div>
    </>
  );
}
