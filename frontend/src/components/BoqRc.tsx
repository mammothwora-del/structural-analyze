import type { RcBoqOptions, RcBoqResult, RcItem } from "../lib/boqTypes";
import { Field, Head, Notes, Num } from "./tools/kit";

const n = (v: number, d = 0) => v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const UNIT: Record<string, string> = { "ต้น": "no.", "ลบ.ม.": "m³", "ตร.ม.": "m²", "กก.": "kg" };
const STATUS: Record<string, string> = { fail: "fails", not_covered: "not covered", not_run: "not designed" };
const Th = ({ children, left }: { children?: string; left?: boolean }) => <th className={`${left ? "text-left" : "text-right"} font-normal`}>{children}</th>;

/** Reinforced concrete work: concrete, formwork, bars by category and by size, with the user's allowances and prices. */
export function BoqRc({ r, o, set, currency }: { r: RcBoqResult; o: RcBoqOptions; set: (p: Partial<RcBoqOptions>) => void; currency: string }) {
  const t = r.totals;
  const left = r.missing.filter((m) => !m.included);
  // one price per kind of work, whatever the category
  const kinds = new Map<string, RcItem>();
  for (const i of r.items) {
    const k = kinds.get(i.key);
    kinds.set(i.key, k ? { ...k, qty: k.qty + i.qty, cost: k.cost == null || i.cost == null ? null : k.cost + i.cost } : { ...i });
  }
  const size = (i: RcItem) => (i.bar ? r.bars.findIndex((b) => b.bar === i.bar) : -1);
  const list = [...kinds.values()].filter((i) => !i.bar);
  const last = list.findIndex((i) => i.cat === "misc");
  list.splice(last < 0 ? list.length : last, 0, ...[...kinds.values()].filter((i) => i.bar).sort((a, b) => size(a) - size(b)));
  const price = (key: string, f: "mat" | "lab", v: number | null) => {
    const p = { ...(o.prices?.[key] ?? {}) };
    if (v == null) delete p[f]; else p[f] = Math.max(0, v);
    const prices = { ...o.prices, [key]: p };
    if (p.mat == null && p.lab == null) delete prices[key];
    set({ prices });
  };
  const allow = (bar: string, v: number | null) => {
    const a = { ...o.allow };
    if (!v) delete a[bar]; else a[bar] = Math.min(100, Math.max(0, v));
    set({ allow: a });
  };
  const hasFail = r.missing.some((m) => m.bars);
  const priced = t.cost != null;
  return (
    <>
      <div className="grid grid-cols-4 gap-1 mb-2 text-center">
        {([["Concrete (คอนกรีต)", `${n(t.concrete, 1)} m³`], ["Bars (เหล็กเสริม)", `${n(t.rebar_total / 1000, 2)} t`], ["Formwork (ไม้แบบ)", `${n(t.formwork)} m²`],
          [left.length ? "Bars / concrete, incomplete" : "Bars / concrete", t.kg_per_m3 != null ? `${n(t.kg_per_m3)} kg/m³` : "–"]] as const).map(([k, v]) => (
          <div key={k} className="rounded bg-ink-800/80 py-1"><div className="num text-sm text-ink-100">{v}</div><div className="text-[10px] text-ink-400">{k}</div></div>
        ))}
      </div>
      {r.missing.length > 0 && (
        <div className="mb-2 rounded border border-amber-500/40 bg-amber-500/10 p-1.5 text-amber-300">
          {left.length > 0 ? `Bars missing from the totals${t.left_out > 0 ? ` (${n(t.left_out)} kg provisional)` : ""}: these parts fail their checks or have no bar design. Their concrete and formwork are counted.`
            : "These parts fail their checks. Their bars are in the totals as they stand, which is provisional: the size or the bars have to change."}
          <ul className="list-disc pl-4 mt-0.5">
            {r.missing.slice(0, 10).map((m, k) => (
              <li key={k} title={m.ids.join(", ")}>{m.type} × {new Set(m.ids).size}, {STATUS[m.status] ?? m.status}: {m.reason}{m.kg ? ` (${n(m.kg)} kg${left.length > 0 && m.included ? ", counted" : ""})` : ""}</li>
            ))}
            {r.missing.length > 10 && <li>and {r.missing.length - 10} more, listed in the Excel file</li>}
          </ul>
          {hasFail && (
            <label className="flex items-center gap-1.5 mt-1 text-ink-200">
              <input type="checkbox" checked={!!o.include_failing} onChange={(e) => set({ include_failing: e.target.checked })} />
              Count the bars of failing parts as they stand (provisional)
            </label>
          )}
        </div>
      )}
      <table className="w-full mb-2">
        <thead><tr className="text-ink-500 text-[10px]"><Th left>Work</Th><Th>Concrete m³</Th><Th>Formwork m²</Th><Th>Bars kg</Th><Th>kg/m³</Th><Th>{`Cost ${currency}`}</Th></tr></thead>
        <tbody>
          {r.categories.map((c) => (
            <tr key={c.key} className="border-t border-ink-800" title={r.items.filter((i) => i.cat === c.key).map((i) => `${i.name}: ${n(i.qty, 2)} ${UNIT[i.unit] ?? i.unit}`).join("\n")}>
              {c.concrete || c.formwork || c.rebar ? (
                <>
                  <td className="text-ink-200">{c.title} <span className="text-ink-400">{c.title_th}</span></td>
                  <td className="num text-right text-ink-200">{c.concrete ? n(c.concrete, 2) : "–"}</td>
                  <td className="num text-right text-ink-300">{c.formwork ? n(c.formwork, 1) : "–"}</td>
                  <td className="num text-right text-ink-200">{c.rebar ? n(c.rebar) : "–"}</td>
                  <td className="num text-right text-ink-400">{c.rebar && c.concrete ? n(c.rebar / c.concrete) : "–"}</td>
                </>
              ) : (
                <td colSpan={5} className="text-ink-200">{c.title} <span className="text-ink-400">{c.title_th}: {r.items.filter((i) => i.cat === c.key).map((i) => `${i.key === "pile" ? "piles" : i.name.split(" (")[0].toLowerCase()} ${n(i.qty, i.key === "pile" ? 0 : 1)}${i.key === "pile" ? "" : ` ${UNIT[i.unit] ?? i.unit}`}`).join(", ")}</span></td>
              )}
              <td className="num text-right text-ink-200 pl-3">{c.cost != null ? n(c.cost) : "–"}</td>
            </tr>
          ))}
          <tr className="border-t border-ink-600 font-semibold">
            <td className="text-ink-200">Total, net</td><td className="num text-right">{n(t.concrete, 2)}</td><td className="num text-right">{n(t.formwork, 1)}</td>
            <td className="num text-right">{n(t.rebar)}</td><td className="num text-right">{t.kg_per_m3 != null ? n(t.kg_per_m3) : "–"}</td><td className="num text-right pl-3">{priced ? n(t.cost!) : "–"}</td>
          </tr>
        </tbody>
      </table>

      {r.bars.length > 0 && (
        <>
          <Head tag="CALCULATED">Bars by size (เหล็กเสริมตามขนาด)</Head>
          <table className="w-full mb-1">
            <thead><tr className="text-ink-500 text-[10px]"><Th left>Bar</Th><Th>kg/m</Th><Th>Length m</Th><Th>Net kg</Th><Th>Laps, waste %</Th><Th>Total kg</Th><Th>10 m bars</Th></tr></thead>
            <tbody>
              {r.bars.map((b) => (
                <tr key={b.bar} className="border-t border-ink-800">
                  <td className="text-ink-200">{b.name}</td><td className="num text-right text-ink-400">{b.kg_per_m.toFixed(3)}</td>
                  <td className="num text-right text-ink-300">{n(b.length)}</td><td className="num text-right text-ink-300">{n(b.kg)}</td>
                  <td className="w-20 pl-3"><Num value={o.allow?.[b.bar] ?? null} step={1} min={0} max={100} allowNull placeholder="0" onChange={(v) => allow(b.bar, v)} /></td>
                  <td className="num text-right text-ink-200">{n(b.kg_total)}</td><td className="num text-right text-ink-300">{n(b.stock)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-ink-400 mb-2">Laps (ระยะทาบ), end anchorage and waste are not designed, so they are 0 until you enter your own percentage.</div>
        </>
      )}

      <Head tag="INPUT">Other quantities</Head>
      <div className="grid grid-cols-4 gap-2 mb-2">
        <Field label="Concrete waste (%)"><Num value={o.concrete_allow ?? null} step={1} min={0} max={100} allowNull placeholder="0" onChange={(v) => set({ concrete_allow: v ?? undefined })} /></Field>
        <Field label="Formwork extra (%)"><Num value={o.formwork_allow ?? null} step={1} min={0} max={100} allowNull placeholder="0" onChange={(v) => set({ formwork_allow: v ?? undefined })} /></Field>
        <Field label="Tie wire (kg/t)" hint="ลวดผูกเหล็ก, kg per ton of bars"><Num value={o.tie_wire ?? null} step={1} min={0} allowNull placeholder="none" onChange={(v) => set({ tie_wire: v })} /></Field>
        <Field label="Nails (kg/m²)" hint="ตะปู, kg per m² of formwork"><Num value={o.nails ?? null} step={0.05} min={0} allowNull placeholder="none" onChange={(v) => set({ nails: v })} /></Field>
        <Field label="Lean concrete (cm)" hint="คอนกรีตหยาบ under the footings, 5 cm wider on each side"><Num value={o.lean != null ? o.lean * 100 : null} step={1} min={0} max={100} allowNull placeholder={String(+(r.options.lean_used * 100).toFixed(1))} onChange={(v) => set({ lean: v == null ? null : v / 100 })} /></Field>
        <Field label="Sand bedding (cm)" hint="ทรายรองพื้น under the lean concrete"><Num value={o.sand != null ? o.sand * 100 : null} step={1} min={0} max={200} allowNull placeholder="none" onChange={(v) => set({ sand: v == null ? undefined : v / 100 })} /></Field>
        <Field label="Excavation depth (m)" hint="ground surface to the bottom of the pit"><Num value={o.exc_depth ?? null} step={0.1} min={0} max={20} allowNull placeholder="none" onChange={(v) => set({ exc_depth: v })} /></Field>
        <Field label="Working space (m)" hint="on each side of the footing"><Num value={o.exc_margin ?? null} step={0.1} min={0} max={5} allowNull placeholder="0" onChange={(v) => set({ exc_margin: v ?? undefined })} /></Field>
      </div>

      <Head tag="INPUT">Unit prices (ราคาต่อหน่วย)</Head>
      <table className="w-full mb-2">
        <thead><tr className="text-ink-500 text-[10px]"><Th left>Item</Th><Th>Quantity</Th><Th>{`Material ${currency}`}</Th><Th>{`Labour ${currency}`}</Th><Th>{`Cost ${currency}`}</Th></tr></thead>
        <tbody>
          {list.map((i) => (
            <tr key={i.key} className="border-t border-ink-800">
              <td className="text-ink-200" title={i.name_th}>{i.name}</td><td className="num text-right text-ink-300 whitespace-nowrap">{n(i.qty, i.key === "pile" ? 0 : i.qty < 100 ? 2 : 0)} {UNIT[i.unit] ?? i.unit}</td>
              <td className="w-20 pl-3"><Num value={o.prices?.[i.key]?.mat ?? null} step={1} min={0} allowNull placeholder="none" onChange={(v) => price(i.key, "mat", v)} /></td>
              <td className="w-20 pl-1"><Num value={o.prices?.[i.key]?.lab ?? null} step={1} min={0} allowNull placeholder="none" onChange={(v) => price(i.key, "lab", v)} /></td>
              <td className="num text-right text-ink-200 pl-3">{i.cost != null ? n(i.cost) : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {priced && !t.complete && <div className="text-amber-300 mb-2">Some items have no price: the total is not complete.</div>}
      {r.warnings.length > 0 && <div className="text-amber-300 mb-2">{r.warnings.join(" ")}</div>}
      <Notes items={r.notes} />
    </>
  );
}
