import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { tp, tr, type Pair } from "../lib/lang";
import type { Model } from "../lib/types";
import { useScene, useU } from "../store";
import { elementColorKey, typeLabel } from "../three/Members";

/** Generated models by request, so the picture buttons and repeated previews don't refetch. */
const cache = new Map<string, Model>();

/** The model of these parameters. One request at a time: while one is running only the newest parameters wait, so quick
 * edits don't queue up on the server. */
function useGenerated(params: Record<string, unknown>, delay: number) {
  const key = JSON.stringify(params);
  const newest = useRef(key), running = useRef(false), mounted = useRef(true);
  const [state, setState] = useState<{ key: string; model: Model | null; error: string | null }>(() => ({ key, model: cache.get(key) ?? null, error: null }));
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    newest.current = key;
    if (cache.has(key)) { setState({ key, model: cache.get(key)!, error: null }); return; }
    const load = async () => {
      if (running.current) return;                       // the running request looks for newer parameters when it is done
      running.current = true;
      for (let k = ""; mounted.current && k !== newest.current;) {
        k = newest.current;
        try {
          const m = cache.get(k) ?? await api.generate(JSON.parse(k));
          if (cache.size > 60) cache.clear();
          cache.set(k, m);
          if (mounted.current) setState({ key: k, model: m, error: null });
        } catch (e) {
          if (mounted.current) setState((s) => ({ key: k, model: s.model, error: String((e as Error).message) }));
        }
      }
      running.current = false;
    };
    const t = setTimeout(load, delay);
    return () => clearTimeout(t);
  }, [key, delay]);
  return state;
}

type View = "front" | "iso";
const COS30 = Math.cos(Math.PI / 6);
const project = (view: View, x: number, y: number, z: number): [number, number] =>
  view === "front" ? [x, -z] : [(x - y) * COS30, -(x + y) * 0.5 - z];

interface Props {
  params: Record<string, unknown>;
  view?: View;
  /** Small picture without caption, for the truss type buttons. */
  compact?: boolean;
  height?: number;
}

/** Line drawing of the structure the generator will create, from the backend generator itself (no analysis). */
export function GenPreview({ params, view = "iso", compact = false, height = 150 }: Props) {
  const u = useU();
  const c = useScene();
  const { model, error, key } = useGenerated(params, compact ? 0 : 120);
  const stale = key !== JSON.stringify(params);

  const drawing = useMemo(() => {
    if (!model) return null;
    const pos = new Map(model.nodes.map((n) => [n.id, n]));
    const P = new Map(model.nodes.map((n) => [n.id, project(view, n.x, n.y, n.z)]));
    const xs = [...P.values()].map((p) => p[0]), ys = [...P.values()].map((p) => p[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    const w = Math.max(maxX - minX, 1e-6), h = Math.max(maxY - minY, 1e-6);
    const pad = Math.max(w, h) * (compact ? 0.06 : 0.08);
    const depth = (id: string) => { const n = pos.get(id)!; return view === "front" ? -n.y : n.x + n.y - 0.01 * n.z; };
    const lines = model.elements
      .filter((e) => P.has(e.i) && P.has(e.j))
      .map((e) => ({ id: e.id, a: P.get(e.i)!, b: P.get(e.j)!, key: elementColorKey(e), d: (depth(e.i) + depth(e.j)) / 2 }))
      .sort((p, q) => q.d - p.d);
    const panels = [...model.slabs, ...(model.walls ?? [])]
      .map((s) => s.corners.map((c) => P.get(c)).filter(Boolean) as [number, number][])
      .filter((c) => c.length >= 3);
    const supports = model.supports.filter((s) => !s.lateral && P.has(s.node)).map((s) => P.get(s.node)!);
    const keys = [...new Set(lines.map((l) => l.key))];
    const ext = (k: "x" | "y" | "z") => { const v = model.nodes.map((n) => n[k]); return Math.max(...v) - Math.min(...v); };
    return { lines, panels, supports, keys, vb: [minX - pad, minY - pad, w + 2 * pad, h + 2 * pad], size: Math.max(w, h), dims: { x: ext("x"), y: ext("y"), z: ext("z") } };
  }, [model, view, compact]);

  const stroke = drawing ? drawing.size / (compact ? 70 : 160) : 0;
  return (
    <div className={compact ? "" : "mb-3"}>
      <div className={`relative rounded border border-ink-800 bg-ink-950/60 ${stale && !compact ? "opacity-70" : ""}`} style={{ height }}>
        {drawing ? (
          <svg viewBox={drawing.vb.join(" ")} className="w-full h-full" preserveAspectRatio="xMidYMid meet">
            {drawing.panels.map((q, k) => <polygon key={k} points={q.map((p) => p.join(",")).join(" ")} fill={c.slab} fillOpacity={0.12} stroke="none" />)}
            {drawing.lines.map((l) => (
              <line key={l.id} x1={l.a[0]} y1={l.a[1]} x2={l.b[0]} y2={l.b[1]} stroke={c.type[l.key] ?? c.neutral} strokeWidth={stroke} strokeLinecap="round" />
            ))}
            {!compact && drawing.supports.map((p, k) => (
              <polygon key={k} points={`${p[0]},${p[1]} ${p[0] - 2.2 * stroke},${p[1] + 3.5 * stroke} ${p[0] + 2.2 * stroke},${p[1] + 3.5 * stroke}`} fill={c.footing} />
            ))}
          </svg>
        ) : (
          <div className="h-full flex items-center justify-center text-[11px] text-ink-500">{error ? "" : "…"}</div>
        )}
        {!compact && error && <div className="absolute inset-x-0 bottom-0 p-1 text-[11px] text-amber-300 bg-ink-950/80">{tr("แสดงตัวอย่างไม่ได้", "No preview")}: {error}</div>}
      </div>
      {!compact && drawing && (
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-ink-400">
          {drawing.keys.map((k) => (
            <span key={k} className="flex items-center gap-1"><span className="w-2.5 h-[3px] rounded" style={{ background: c.type[k] }} />{typeLabel(k)}</span>
          ))}
          <span className="ml-auto num">
            {view === "front" ? `${u.f("length", drawing.dims.x, 1)} × ${u.f("length", drawing.dims.z, 1)}` : `${u.f("length", drawing.dims.x, 1)} × ${u.f("length", drawing.dims.y, 1)} × ${u.f("length", drawing.dims.z, 1)}`} {u.u("length")}
          </span>
          <span className="w-full text-ink-500">{tr("ตัวอย่างรูปทรงที่จะได้ ยังไม่ได้คำนวณ", "The shape that will be made, not analysed")}</span>
        </div>
      )}
    </div>
  );
}

export interface PictureOption { key: string; label: string; hint?: string; params: Record<string, unknown>; view?: View }

/** Picture buttons: each option shows a small drawing generated by the backend. */
export function PicturePicker({ options, value, onChange, cols = 3, height = 30 }: { options: PictureOption[]; value: string; onChange: (v: string) => void; cols?: number; height?: number }) {
  return (
    <div className="grid gap-1 mb-2" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
      {options.map((t) => (
        <button key={t.key} type="button" onClick={() => onChange(t.key)} title={t.hint ? `${t.label}: ${t.hint}` : t.label}
          className={`rounded border p-1 text-left transition-colors ${value === t.key ? "border-accent bg-accent/10" : "border-ink-800 hover:border-ink-600"}`}>
          <GenPreview compact view={t.view ?? "front"} height={height} params={t.params} />
          <div className={`text-[11px] mt-0.5 leading-tight truncate ${value === t.key ? "text-accent" : "text-ink-200"}`}>{t.label}</div>
        </button>
      ))}
    </div>
  );
}

const ROOF = new Set(["pitched", "howe_roof", "fink", "fan", "scissors", "mono", "bowstring"]);
export const TRUSS_TYPES: { key: string; label: string; hint: Pair }[] = [
  { key: "pratt", label: "Pratt", hint: ["คอร์ดขนาน ตัวทแยงรับแรงดึง", "parallel chords, diagonals in tension"] },
  { key: "howe", label: "Howe", hint: ["คอร์ดขนาน ตัวทแยงรับแรงอัด", "parallel chords, diagonals in compression"] },
  { key: "warren", label: "Warren", hint: ["คอร์ดขนาน ไม่มีตัวตั้ง", "parallel chords, no verticals"] },
  { key: "warren_v", label: "Warren V", hint: ["Warren มีตัวตั้ง", "Warren with verticals"] },
  { key: "k", label: "K-truss", hint: ["ตัวแทรกรูป K ชิ้นรับแรงอัดสั้น", "K-shaped web, short compression members"] },
  { key: "pitched", label: "Pitched Pratt", hint: ["หลังคาจั่ว ตัวแทรกแบบ Pratt", "gable roof truss, Pratt web"] },
  { key: "howe_roof", label: "Pitched Howe", hint: ["หลังคาจั่ว ตัวแทรกแบบ Howe", "gable roof truss, Howe web"] },
  { key: "fink", label: "Fink (W)", hint: ["หลังคารูป W คอร์ดบน 4 ช่อง", "classic W roof truss, 4 top-chord panels"] },
  { key: "fan", label: "Fan", hint: ["ตัวค้ำแผ่จากจุดแบ่งสามของคอร์ดล่าง", "struts fan out from the bottom-chord third points"] },
  { key: "scissors", label: "Scissors", hint: ["คอร์ดล่างยกขึ้น ได้ฝ้าเอียงโปร่ง", "raised (pitched) bottom chord for a vaulted ceiling"] },
  { key: "mono", label: "Mono-pitch", hint: ["ลาดข้างเดียว ด้านขวาสูง", "single slope, high end on the right"] },
  { key: "bowstring", label: "Bowstring", hint: ["คอร์ดบนโค้งพาราโบลา", "curved (parabolic) top chord"] },
];
export const isRoofTruss = (k: string) => ROOF.has(k);

/** Picture buttons for choosing the truss type. */
export function TrussTypePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const options = TRUSS_TYPES.map((t) => ({ ...t, hint: tp(t.hint), params: { type: "truss2d", truss_type: t.key, span: 12, height: ROOF.has(t.key) ? 3 : 2, panels: 6 } }));
  return <PicturePicker options={options} value={value} onChange={onChange} />;
}
