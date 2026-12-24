import type { FootingCheck } from "../lib/types";

export const KG = 101.97162;
export const pct = (u: number | null | undefined) => (u == null ? "–" : `${(u * 100).toFixed(0)}%`);
export const tone = (g: { status: string }) => (g.status === "not_covered" ? "text-amber-300" : g.status === "fail" ? "text-red-300" : "text-emerald-300");

/** Display value of a check in Thai practice units (kg, kg-m, ksc) next to SI. */
export function val(c: FootingCheck, v: number) {
  const a = Math.abs(v);
  switch (c.unit) {
    case "kN": return `${a.toFixed(1)} kN (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg)`;
    case "kN·m": return `${a.toFixed(1)} kN·m (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg-m)`;
    case "kN·m/m": return `${a.toFixed(2)} kN·m/m (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg-m/m)`;
    case "kN/m": return `${a.toFixed(1)} kN/m (${(a * KG).toLocaleString(undefined, { maximumFractionDigits: 0 })} kg/m)`;
    case "kN/m²": return `${a.toFixed(1)} kN/m² (${(a * KG / 1000).toFixed(2)} t/m²)`;
    case "ratio": return a.toFixed(4);
    case "": return a.toFixed(2);
    default: return `${a.toFixed(c.unit.startsWith("cm²") ? 2 : 1)} ${c.unit}`;
  }
}

export function Checks({ checks }: { checks: FootingCheck[] }) {
  return (
    <table className="w-full mb-1">
      <tbody>
        {checks.map((c) => (
          <tr key={c.id} className="border-t border-ink-800" title={Object.entries(c.detail).map(([k, v]) => `${k}: ${typeof v === "number" ? +v.toFixed(3) : String(v)}`).join("\n")}>
            <td className="text-ink-300">{c.name} <span className="text-ink-500">[{c.clause}]</span></td>
            <td className="text-ink-500">{[c.combo, c.where].filter(Boolean).join(" · ")}</td>
            <td className="num text-right text-ink-300">{val(c, c.demand)} / {val(c, c.capacity)}</td>
            <td className={`num text-right ${c.ratio > 1 ? "text-red-300" : "text-ink-200"}`}>{(c.ratio * 100).toFixed(0)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

