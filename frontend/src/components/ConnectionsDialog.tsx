import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { BasePlateInput, BasePlateResult, DetailSwitches, JointResult, PileInput, SlabInput, ConnCheck, ConnItem, ConnectionResult, Model, TrussColumnInput } from "../lib/types";
import { useStore } from "../store";

const KSC = 0.0980665; // MPa per ksc

type Num = { k: string; label: string; scale: number; step: number; digits?: number };
// scale: displayed value = stored value * scale (m -> mm, MPa -> ksc)
const PLATE: Num[] = [
  { k: "Bx", label: "Plate along X (mm)", scale: 1000, step: 10 }, { k: "By", label: "Plate along Y (mm)", scale: 1000, step: 10 },
  { k: "t", label: "Plate thickness (mm)", scale: 1000, step: 1 }, { k: "fy", label: "Plate Fy (MPa)", scale: 1, step: 5 },
  { k: "weld", label: "Weld column–plate (mm)", scale: 1000, step: 1 }, { k: "FEXX", label: "Electrode FEXX (MPa)", scale: 1, step: 10 },
];
const BOLT: Num[] = [
  { k: "bolt_d", label: "J-bolt diameter (mm)", scale: 1000, step: 2 }, { k: "nx", label: "Bolts per side along X", scale: 1, step: 1 },
  { k: "ny", label: "Bolts per side along Y", scale: 1, step: 1 }, { k: "gx", label: "Bolt spacing X (mm)", scale: 1000, step: 10 },
  { k: "gy", label: "Bolt spacing Y (mm)", scale: 1000, step: 10 }, { k: "hef", label: "Embedment hef (mm)", scale: 1000, step: 25 },
  { k: "eh", label: "Hook length eh (mm)", scale: 1000, step: 5 }, { k: "bolt_fy", label: "Rod fy (MPa)", scale: 1, step: 5 },
  { k: "bolt_fu", label: "Rod fu (MPa)", scale: 1, step: 5 }, { k: "grout", label: "Grout pad (mm, 0 = none)", scale: 1000, step: 5 },
  { k: "fc", label: "Concrete fc' (ksc)", scale: 1 / KSC, step: 10, digits: 0 },
];
const JOINT: Num[] = [
  { k: "weld", label: "Weld chord / column (mm)", scale: 1000, step: 1 }, { k: "FEXX", label: "Electrode FEXX (MPa)", scale: 1, step: 10 },
  { k: "cap_t", label: "Cap plate thickness (mm)", scale: 1000, step: 1 },
];

const PILE: Num[] = [
  { k: "size", label: "Pile size (mm)", scale: 1000, step: 50 }, { k: "length", label: "Pile length (m)", scale: 1, step: 1 },
  { k: "n", label: "Piles per footing (1–6)", scale: 1, step: 1 }, { k: "spacing", label: "Pile spacing (mm)", scale: 1000, step: 50 },
  { k: "wind_increase", label: "Safe load factor with wind", scale: 1, step: 0.05, digits: 2 },
];
const SLAB: Num[] = [
  { k: "t", label: "Slab thickness (mm)", scale: 1000, step: 10 }, { k: "mesh_d", label: "Wire mesh dia. (mm)", scale: 1000, step: 1 },
  { k: "mesh_s", label: "Mesh spacing (mm)", scale: 1000, step: 25 }, { k: "subbase", label: "Compacted sand (mm)", scale: 1000, step: 25 },
  { k: "bar_n", label: "Anti-crack bars per corner", scale: 1, step: 1 }, { k: "bar_L", label: "Anti-crack bar length (m)", scale: 1, step: 0.1, digits: 2 },
];
const DETAILS: [keyof DetailSwitches, string][] = [["base_plate", "Base plate + J-bolt"], ["truss_joints", "Truss-to-column"], ["piles", "Pile footing"], ["slab", "Slab on grade"]];
const pct = (u: number | null) => (u == null ? "–" : `${(u * 100).toFixed(0)}%`);
const tone = (it: ConnItem) => (it.status === "not_covered" ? "text-amber-300" : it.status === "fail" ? "text-red-300" : "text-emerald-300");
const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2));

function Checks({ checks }: { checks: ConnCheck[] }) {
  return (
    <table className="w-full mb-1">
      <tbody>
        {checks.map((c) => (
          <tr key={c.name} className="border-t border-ink-800" title={`${c.clause}${c.note ? ` — ${c.note}` : ""}`}>
            <td className="text-ink-300">{c.name}</td><td className="text-ink-500">{c.combo}</td>
            <td className="num text-right text-ink-300">{fmt(c.demand)} / {fmt(c.capacity)} {c.unit === "ratio" ? "" : c.unit}</td>
            <td className={`num text-right ${c.ratio > 1 ? "text-red-300" : "text-ink-200"}`}>{(c.ratio * 100).toFixed(0)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Base plate (J-bolts + steel plate) and truss-to-column joint checks for sizes the user enters. */
export function ConnectionsDialog({ onDone }: { onDone: () => void }) {
  const s = useStore();
  const model = s.model as Model;
  const [bp, setBp] = useState<BasePlateInput | null>(null);
  const [tc, setTc] = useState<TrussColumnInput | null>(null);
  const [pl, setPl] = useState<PileInput | null>(null);
  const [sl, setSl] = useState<SlabInput | null>(null);
  const [dt, setDt] = useState<DetailSwitches | null>(null);
  const [res, setRes] = useState<ConnectionResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const run = async (m: Model) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.connections(m);
      setRes(r); setBp(r.inputs.base_plate); setTc(r.inputs.truss_column); setPl(r.inputs.piles); setSl(r.inputs.slab); setDt(r.inputs.details);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { run(model); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const apply = () => {
    if (!bp || !tc || !pl || !sl || !dt) return;
    const c = { base_plate: { ...bp }, truss_column: { ...tc }, piles: { ...pl }, slab: { ...sl }, details: { ...dt } };
    s.editModel((m) => { m.connections = c; });
    run({ ...model, connections: c });
  };
  const input = (obj: Record<string, unknown>, setObj: (o: never) => void, f: Num) => (
    <label key={f.k} className="text-ink-400">{f.label}
      <input className="input mt-0.5" type="number" step={f.step} value={+((obj[f.k] as number) * f.scale).toFixed(f.digits ?? 1)}
        onChange={(e) => setObj({ ...obj, [f.k]: (+e.target.value || 0) / f.scale } as never)} />
    </label>
  );
  const ped = bp?.pedestal ?? null;
  return (
    <>
      <div className="text-ink-500 mb-2">Enter the sizes you intend to use. The program <b>checks</b> them against every ultimate combination of the analysis; it does not choose sizes. Defaults are starting values only, not a design.</div>
      {bp && tc && (
        <>
          <div className="font-semibold text-ink-200 mb-1">Base plate with J-bolts (all supports with a steel column) <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
          <div className="grid grid-cols-4 gap-1.5 mb-1.5">{PLATE.map((f) => input(bp as never, setBp as never, f))}</div>
          <div className="grid grid-cols-4 gap-1.5 mb-1.5">{BOLT.map((f) => input(bp as never, setBp as never, f))}</div>
          <label className="flex items-center gap-1.5 text-ink-400 mb-1">
            <input type="checkbox" checked={!!ped} onChange={(e) => setBp({ ...bp, pedestal: e.target.checked ? { bx: 0.4, by: 0.4, h: 0.6 } : null })} />
            Pedestal (ตอม่อ) under the plate; otherwise the footing size from the model is used for edge distances
          </label>
          {ped && (
            <div className="grid grid-cols-4 gap-1.5 mb-1.5">
              {(["bx", "by", "h"] as const).map((k) => (
                <label key={k} className="text-ink-400">Pedestal {k === "h" ? "height" : k === "bx" ? "along X" : "along Y"} (mm)
                  <input className="input mt-0.5" type="number" step={50} value={+(ped[k] * 1000).toFixed(0)} onChange={(e) => setBp({ ...bp, pedestal: { ...ped, [k]: (+e.target.value || 0) / 1000 } })} />
                </label>
              ))}
            </div>
          )}
          <div className="font-semibold text-ink-200 mt-2 mb-1">Truss-to-column joints <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
          <div className="grid grid-cols-4 gap-1.5 mb-2">{JOINT.map((f) => input(tc as never, setTc as never, f))}</div>
        </>
      )}
      {pl && sl && dt && (
        <>
          <div className="font-semibold text-ink-200 mt-2 mb-1">Piles under every footing <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
          <div className="grid grid-cols-4 gap-1.5 mb-1.5">
            <label className="text-ink-400">Pile type
              <select className="input mt-0.5" value={pl.shape} onChange={(e) => setPl({ ...pl, shape: e.target.value as PileInput["shape"] })}>
                <option value="hexagon">Hexagon (หกเหลี่ยม)</option><option value="square">Square</option><option value="I">I-shaped</option><option value="round">Round / bored</option>
              </select>
            </label>
            {PILE.map((f) => input(pl as never, setPl as never, f))}
            <label className="text-ink-400">Safe load per pile (kN)
              <input className="input mt-0.5" type="number" min={0} step={10} placeholder="not given" value={pl.safe_load ?? ""}
                onChange={(e) => setPl({ ...pl, safe_load: e.target.value === "" ? null : Math.max(0, +e.target.value) })} />
            </label>
          </div>
          <div className="text-ink-500 mb-2">Safe load from the pile maker or the soil investigation. Without it the pile loads are shown but not checked. 1 t ≈ 9.81 kN.</div>
          <div className="font-semibold text-ink-200 mt-2 mb-1">Slab on grade (drawing only, not analysed) <span className="tag bg-sky-500/15 text-sky-300">INPUT</span></div>
          <div className="grid grid-cols-4 gap-1.5 mb-1.5">
            {SLAB.map((f) => input(sl as never, setSl as never, f))}
            <label className="text-ink-400">Anti-crack bar<input className="input mt-0.5" value={sl.bar} maxLength={8} onChange={(e) => setSl({ ...sl, bar: e.target.value })} /></label>
            <label className="flex items-center gap-1.5 text-ink-400 mt-4"><input type="checkbox" checked={sl.isolation_joint} onChange={(e) => setSl({ ...sl, isolation_joint: e.target.checked })} />Isolation joint at columns</label>
          </div>
          <div className="text-ink-400 mt-2 mb-1">Details in the drawing set:
            {DETAILS.map(([k, label]) => (
              <label key={k} className="inline-flex items-center gap-1 ml-3"><input type="checkbox" checked={dt[k]} onChange={(e) => setDt({ ...dt, [k]: e.target.checked })} />{label}</label>
            ))}
          </div>
        </>
      )}
      {err && <div className="mb-2 rounded border border-red-500/40 bg-red-500/10 p-1.5 text-red-200">{err}</div>}
      {res && (
        <>
          <div className="flex items-center justify-between mb-1 mt-1">
            <span className="font-semibold text-ink-200">Results ({res.combinations.join(", ")})</span>
            <span className="tag bg-emerald-500/15 text-emerald-300">CALCULATED</span>
          </div>
          {([["Base plates", res.base_plates, res.summary.base_plates], ["Truss-to-column joints", res.joints, res.summary.joints]] as const).map(([title, items, sm]) => (
            <div key={title} className="mb-2">
              <div className="text-ink-300 mb-0.5">{title}: {sm.n} · ok {sm.ok} · fail {sm.fail} · not covered {sm.not_covered} · max {pct(sm.max_util)}</div>
              <table className="w-full">
                <tbody>
                  {(items as ConnItem[]).map((it) => {
                    const key = `${title}-${it.node}`;
                    const j = it as Partial<JointResult> & Partial<BasePlateResult>;
                    const name = j.label ?? `${j.kind === "cap" ? "Cap" : "Side"} ${it.node} (${(j.chords ?? []).join(", ")})`;
                    const gov = it.checks[0];
                    return [
                      <tr key={key} className="border-t border-ink-800 cursor-pointer hover:bg-ink-800" onClick={() => setOpen(open === key ? null : key)}>
                        <td className="text-ink-200">{open === key ? "▾" : "▸"} {name}</td>
                        <td className="text-ink-400">{gov ? gov.name : it.flags[0]?.text.slice(0, 60)}</td>
                        <td className={`num text-right ${tone(it)}`}>{it.status === "not_covered" ? "not covered" : pct(it.util)}</td>
                      </tr>,
                      open === key && (
                        <tr key={`${key}-d`}><td colSpan={3} className="pl-3 pb-1">
                          {it.flags.map((f, k) => <div key={k} className={f.level === "error" ? "text-amber-300" : f.level === "warn" ? "text-amber-200/80" : "text-ink-500"}>{f.level === "info" ? "ℹ" : "⚠"} {f.text}</div>)}
                          <Checks checks={it.checks} />
                        </td></tr>
                      ),
                    ];
                  })}
                </tbody>
              </table>
            </div>
          ))}
          <div className="mb-2">
            <div className="text-ink-300 mb-0.5">Piles: {res.piles.summary.n} footings · max pile load {res.piles.summary.max_load == null ? "–" : `${res.piles.summary.max_load.toFixed(1)} kN`}
              {res.piles.inputs.safe_load ? ` · ok ${res.piles.summary.ok} · fail ${res.piles.summary.fail} · max ${pct(res.piles.summary.max_util)}` : " · not checked (no safe load)"}</div>
            <table className="w-full">
              <tbody>
                {res.piles.footings.map((f) => (
                  <tr key={f.node} className="border-t border-ink-800" title={f.flags.map((x) => x.text).join("\n")}>
                    <td className="text-ink-200">{f.label}</td>
                    <td className="text-ink-400">{f.governing ? `${f.governing.combo}: max ${f.governing.max.toFixed(1)} kN, min ${Math.min(...f.rows.map((r) => r.min)).toFixed(1)} kN` : ""}{f.flags.length ? " ⚠" : ""}</td>
                    <td className={`num text-right ${f.status === "fail" ? "text-red-300" : f.status === "ok" ? "text-emerald-300" : "text-ink-500"}`}>{f.status === "not_checked" ? "not checked" : pct(f.util)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="list-disc pl-4 space-y-0.5 text-ink-500 mb-2">{[...res.notes, ...res.piles.notes].map((n, k) => <li key={k}>{n}</li>)}</ul>
        </>
      )}
      <div className="flex gap-2">
        <button className="btn flex-1" onClick={onDone}>Close</button>
        <button className="btn-primary flex-1" disabled={!bp || !pl || busy} onClick={apply}>{busy ? "Checking…" : "Save sizes to the model and check"}</button>
      </div>
    </>
  );
}
