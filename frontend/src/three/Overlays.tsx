import { Html, Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useState } from "react";
import * as THREE from "three";
import { colorAt } from "../lib/colormap";
import { factorsFor } from "../lib/combine";
import { fmt } from "../lib/display";
import { supportPressure } from "../lib/footing";
import { modelBounds } from "../lib/geometry";
import type { CaseResult, Model, Results, Vec3 } from "../lib/types";
import { useScene, useStore, useU } from "../store";
import { Arrows, type ArrowSpec } from "./Arrows";
import { usePositions } from "./Members";

const V = (p: number[]) => new THREE.Vector3(p[0], p[1], p[2]);

export function Label({ p, children, color, bg, size = 10.5, side }: { p: THREE.Vector3 | Vec3; children: React.ReactNode; color?: string; bg?: string; size?: number; side?: "left" | "right" }) {
  const c = useScene();
  const pos = p instanceof THREE.Vector3 ? p : V(p);
  return (
    <Html position={pos} center zIndexRange={[10, 0]} style={{ pointerEvents: "none" }}>
      <div style={{ color: color ?? c.label, background: bg ?? c.labelBg, padding: `${size / 10}px ${size / 2}px`, borderRadius: 3, fontSize: size, fontFamily: "'IBM Plex Sans Thai', 'IBM Plex Sans', system-ui, sans-serif", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap", border: `1px solid ${c.labelBorder}`,
        transform: side ? `translateX(calc(${side === "right" ? "" : "-"}50% ${side === "right" ? "+" : "-"} 4px))` : undefined }}>{children}</div>
    </Html>
  );
}

export function Slabs({ model, opacity = 0.28 }: { model: Model; opacity?: number }) {
  const sc = useScene();
  const pos = usePositions(model);
  const { hiddenTypes, maxLevel, selection, set } = useStore();
  const geo = useMemo(() => {
    const P: number[] = [];
    const owners: string[] = [];
    for (const s of model.slabs) {
      if (maxLevel !== null && (s.level ?? 0) > maxLevel) continue;
      const c = s.corners.map((n) => pos.get(n)!);
      if (c.some((x) => !x)) continue;
      for (const [a, b, d] of [[0, 1, 2], [0, 2, 3]]) { P.push(...c[a], ...c[b], ...c[d]); owners.push(s.id); }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(P, 3));
    g.computeVertexNormals();
    return { g, owners };
  }, [model, pos, maxLevel]);
  if (hiddenTypes.slab) return null;
  const selSlab = selection?.kind === "slab" ? model.slabs.find((s) => s.id === selection.id) : null;
  return (
    <group>
      <mesh geometry={geo.g} renderOrder={1} onClick={(e) => { e.stopPropagation(); const id = geo.owners[e.faceIndex ?? -1]; if (id) set({ selection: { kind: "slab", id }, multi: [] }); }}>
        <meshStandardMaterial color={sc.slab} transparent opacity={opacity} side={THREE.DoubleSide} depthWrite={false} />
      </mesh>
      {selSlab && <Line points={[...selSlab.corners, selSlab.corners[0]].map((n) => pos.get(n)!)} color={sc.selected} lineWidth={3} />}
    </group>
  );
}

/** Supports that stand on a footing under walls: the pad typed in at such a column is not built. */
const useOnStrip = () => {
  const strips = useStore((s) => s.wallFootings);
  return useMemo(() => new Set((strips ?? []).filter((g) => g.rebar.T).flatMap((g) => g.places.flatMap((p) => p.nodes))), [strips]);
};
const PILE_SIDES: Record<string, number> = { hexagon: 6, round: 20 };

/** The footings under RC walls of the last design (dialog "Footings under walls"), with the heads of their piles. */
function WallStrips({ model }: { model: Model }) {
  const c = useScene();
  const pos = usePositions(model);
  const { wallFootings, showLabels } = useStore();
  return (
    <group>
      {(wallFootings ?? []).filter((g) => g.rebar.T).flatMap((g) => g.places.map((p, k) => {
        const n = p.nodes.find((q) => pos.has(q));
        if (!n) return null;                                                 // not on the plane that is shown
        const label = `${g.name}${g.status === "ok" ? "" : g.status === "fail" ? " FAIL" : " NOT COVERED"}`;
        return (
          <group key={`${g.name}-${k}`} position={[p.origin[0], p.origin[1], pos.get(n)![2]]} rotation={[0, 0, Math.atan2(p.ex[1], p.ex[0])]}>
            {g.rects.map(([x0, y0, x1, y1], i) => (
              <mesh key={i} position={[(x0 + x1) / 2, (y0 + y1) / 2, -g.t / 2]}>
                <boxGeometry args={[x1 - x0, y1 - y0, g.t]} />
                <meshStandardMaterial color={c.footing} roughness={0.8} />
              </mesh>
            ))}
            {(g.piles?.layout ?? []).map(([x, y], i) => {
              const sides = PILE_SIDES[g.piles!.shape], d = g.piles!.size;
              return (
                <mesh key={`p${i}`} position={[x, y, -g.t - 0.3]} rotation={[Math.PI / 2, 0, 0]}>
                  {sides ? <cylinderGeometry args={[d / 2, d / 2, 0.6, sides]} /> : <boxGeometry args={[d, 0.6, d]} />}
                  <meshStandardMaterial color={c.footing} roughness={0.8} />
                </mesh>
              );
            })}
            {(showLabels || g.status !== "ok") && <Label p={[g.rects[0][0], (g.rects[0][1] + g.rects[0][3]) / 2, -g.t]} color={g.status === "ok" ? undefined : c.labelUplift}>{label}</Label>}
          </group>
        );
      }))}
    </group>
  );
}

export function Footings({ model, results, res, colorBy }: { model: Model; results: Results | null; res: CaseResult | null; colorBy?: "pressure" }) {
  const c = useScene();
  const pos = usePositions(model);
  const hidden = useStore((s) => s.hiddenTypes.footing);
  const sel = useStore((s) => s.loadSel);
  const qa = model.settings.allowable_bearing || 250;
  const onStrip = useOnStrip();
  if (hidden) return null;
  const dlFactor = factorsFor(model, sel)["DL"] ?? 0;
  return (
    <group>
      <WallStrips model={model} />
      {model.supports.map((s) => {
        const p = pos.get(s.node);
        if (!p || s.lateral) return null;
        const f = onStrip.has(s.node) ? undefined : s.footing;
        const fixed = (s.type ?? "fixed") === "fixed";
        let color = c.footing;
        if (colorBy === "pressure" && res && f && res.reactions[s.node]) {
          const fp = supportPressure(model, s.node, res.reactions[s.node], f, dlFactor);
          color = "#" + colorAt(fp.qmax / qa).getHexString();
        }
        return (
          <group key={s.node} position={p}>
            {f && (
              <mesh position={[0, 0, -f.t / 2]}>
                <boxGeometry args={[f.B, f.L, f.t]} />
                <meshStandardMaterial color={color} roughness={0.8} transparent opacity={colorBy ? 0.95 : 0.85} />
              </mesh>
            )}
            <mesh position={[0, 0, -(f?.t ?? 0) - 0.12]} rotation={[Math.PI / 2, 0, 0]}>
              {fixed ? <boxGeometry args={[0.35, 0.12, 0.35]} /> : <coneGeometry args={[0.22, 0.3, 4]} />}
              <meshStandardMaterial color={c.support} emissive={c.supportGlow} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}

export function NodesLayer({ model }: { model: Model }) {
  const c = useScene();
  const pos = usePositions(model);
  const { selection, set, maxLevel, multi } = useStore();
  const pts = useMemo(() => model.nodes.filter((n) => maxLevel === null || (n.level ?? 0) <= maxLevel), [model, maxLevel]);
  const selNodes = new Set([...(selection?.kind === "node" ? [selection.id] : []), ...multi]);
  return (
    <group>
      {pts.map((n) => (
        <mesh key={n.id} position={pos.get(n.id)!} onClick={(e) => {
          e.stopPropagation();
          if (e.nativeEvent.shiftKey || e.nativeEvent.ctrlKey) {
            const m = useStore.getState().multi;
            set({ multi: m.includes(n.id) ? m.filter((x) => x !== n.id) : [...m, n.id] });
          } else set({ selection: { kind: "node", id: n.id }, multi: [] });
        }}>
          <sphereGeometry args={[selNodes.has(n.id) ? 0.16 : 0.09, 10, 8]} />
          <meshBasicMaterial color={selNodes.has(n.id) ? c.selected : c.node} />
        </mesh>
      ))}
    </group>
  );
}

/** Dimension chain along one direction: a line with ticks at every grid line, each distance written at its middle. */
function DimChain({ pos, at, dir, z, size, overall }: { pos: number[]; at: number; dir: "x" | "y"; z: number; size: number; overall?: boolean }) {
  const u = useU();
  const c = useScene();
  const P = (s: number, t: number): Vec3 => (dir === "x" ? [s, t, z] : [t, s, z]);
  const tick = 0.25 * Math.max(1, size);
  const txt = (d: number) => `${+u.c("length", d).toFixed(3)} ${u.u("length")}`;
  const color = overall ? c.dimOverall : c.dim;
  return (
    <group>
      <Line points={[P(pos[0], at), P(pos[pos.length - 1], at)]} color={color} lineWidth={1} />
      {pos.map((s, k) => <Line key={k} points={[P(s, at - tick), P(s, at + tick)]} color={color} lineWidth={1.5} />)}
      {pos.slice(1).map((s, k) => (
        <Label key={k} p={P((pos[k] + s) / 2, at)} color={overall ? c.dimOverallText : c.dimText} size={10 * size}
          side={dir === "y" && overall ? "left" : undefined}>{txt(s - pos[k])}</Label>
      ))}
    </group>
  );
}

/** True while the camera looks (nearly) along the x or the y axis, so a dimension chain in that direction is seen edge-on. */
function useEdgeOn() {
  const [edge, setEdge] = useState({ x: false, y: false });
  const d = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    camera.getWorldDirection(d);
    const next = { x: Math.abs(d.x) > 0.93, y: Math.abs(d.y) > 0.93 };
    if (next.x !== edge.x || next.y !== edge.y) setEdge(next);
  });
  return edge;
}

/** z = height at which the grid is drawn; under the model when not given. */
export function GridLines({ model, z: at }: { model: Model; z?: number }) {
  const { showDims: dims, labelSize } = useStore();
  const c = useScene();
  const edge = useEdgeOn();
  if (!model.grid) return null;
  const b = modelBounds(model);
  const k = Math.max(1, labelSize);
  const ext = 1.5 * k;
  const { x, y } = model.grid;
  const x0 = x[0].pos - ext, x1 = x[x.length - 1].pos + ext, y0 = y[0].pos - ext, y1 = y[y.length - 1].pos + ext;
  const z = (at ?? b.min[2]) - 0.02;
  const xs = x.map((g) => g.pos), ys = y.map((g) => g.pos);
  // outward from the building: grid line ends, grid names, the chain of spans, then the overall length (a little lower,
  // so that in an elevation it reads as a second row). A chain seen end-on in an elevation is hidden.
  return (
    <group>
      {x.map((g) => (
        <group key={"x" + g.name}>
          <Line points={[[g.pos, y0, z], [g.pos, y1, z]]} color={c.grid} lineWidth={1} dashed dashSize={0.4} gapSize={0.25} />
          {!edge.x && <Label p={[g.pos, y0 - 0.6 * k, z]} color={c.gridName} size={10.5 * labelSize}>{g.name}</Label>}
        </group>
      ))}
      {y.map((g) => (
        <group key={"y" + g.name}>
          <Line points={[[x0, g.pos, z], [x1, g.pos, z]]} color={c.grid} lineWidth={1} dashed dashSize={0.4} gapSize={0.25} />
          {!edge.y && <Label p={[x0 - 0.6 * k, g.pos, z]} color={c.gridName} size={10.5 * labelSize}>{g.name}</Label>}
        </group>
      ))}
      {dims && !edge.x && xs.length > 1 && <DimChain pos={xs} at={y0 - 1.5 * k} dir="x" z={z} size={labelSize} />}
      {dims && !edge.x && xs.length > 2 && <DimChain pos={[xs[0], xs[xs.length - 1]]} at={y0 - 2.6 * k} dir="x" z={z - 0.8 * k} size={labelSize} overall />}
      {dims && !edge.y && ys.length > 1 && <DimChain pos={ys} at={x0 - 2.1 * k} dir="y" z={z} size={labelSize} />}
      {dims && !edge.y && ys.length > 2 && <DimChain pos={[ys[0], ys[ys.length - 1]]} at={x0 - 3.9 * k} dir="y" z={z - 0.8 * k} size={labelSize} overall />}
    </group>
  );
}

/** Applied loads of the selected case/combination (factored). */
export function LoadsLayer({ model, results }: { model: Model; results: Results | null }) {
  const u = useU();
  const pos = usePositions(model);
  const { loadSel, animate, showLabels, maxLevel } = useStore();
  const sc = useScene();
  const factors = factorsFor(model, loadSel);
  const size = modelBounds(model).size;
  const data = useMemo(() => {
    const arrows: ArrowSpec[] = [];
    const labels: { p: THREE.Vector3; text: string; color: string }[] = [];
    const slabColor = new THREE.Color(sc.loadArea), nodalColor = new THREE.Color(sc.loadNodal), memberColor = new THREE.Color(sc.loadLine);
    // area loads: arrow grid on slabs
    const slabQ: Record<string, number> = {};
    for (const l of model.loads) {
      if (l.kind !== "area" || !(l.case in factors)) continue;
      for (const s of l.slabs ?? (l.slab ? [l.slab] : [])) slabQ[s] = (slabQ[s] ?? 0) + factors[l.case] * (l.q ?? 0);
    }
    const sw = model.load_cases.find((c) => c.self_weight && c.id in factors);
    if (sw) for (const s of model.slabs) slabQ[s.id] = (slabQ[s.id] ?? 0) + factors[sw.id] * s.thickness * (s.density ?? 25);
    const qmax = Math.max(1e-9, ...Object.values(slabQ).map(Math.abs));
    for (const s of model.slabs) {
      if (maxLevel !== null && (s.level ?? 0) > maxLevel) continue;
      const q = slabQ[s.id];
      if (!q) continue;
      const c = s.corners.map((n) => V(pos.get(n)!));
      const L = (0.06 + 0.06 * Math.abs(q) / qmax) * size * 0.35;
      for (const u of [0.25, 0.75]) for (const v of [0.25, 0.75]) {
        const p = c[0].clone().lerp(c[1], u).lerp(c[3].clone().lerp(c[2], u), v);
        arrows.push({ tip: p.clone().add(new THREE.Vector3(0, 0, 0.05)), dir: new THREE.Vector3(0, 0, Math.sign(-q) || -1), length: L, color: slabColor, radius: 0.035 });
      }
      if (showLabels) labels.push({ p: c[0].clone().lerp(c[2], 0.5).add(new THREE.Vector3(0, 0, L + 0.3)), text: u.w("areaLoad", q), color: sc.labelArea });
    }
    // nodal loads
    const nl = model.loads.filter((l) => l.kind === "nodal" && l.case in factors);
    const fmax = Math.max(1e-9, ...nl.map((l) => Math.hypot(...(l.values ?? [0, 0, 0]).slice(0, 3)) * Math.abs(factors[l.case])));
    for (const l of nl) {
      const F = V((l.values ?? [0, 0, 0]).slice(0, 3)).multiplyScalar(factors[l.case]);
      const m = F.length();
      if (m < 1e-9 || !pos.get(l.node!)) continue;
      const lev = model.nodes.find((n) => n.id === l.node)?.level ?? 0;
      if (maxLevel !== null && lev > maxLevel) continue;
      const len = (0.05 + 0.1 * m / fmax) * size;
      arrows.push({ tip: V(pos.get(l.node!)!), dir: F.clone().normalize(), length: len, color: nodalColor, radius: 0.06 });
      if (showLabels) labels.push({ p: V(pos.get(l.node!)!).addScaledVector(F.clone().normalize(), -len - 0.3), text: u.w("force", m), color: sc.labelNodal });
    }
    // user member loads (dist/point)
    for (const l of model.loads) {
      if ((l.kind !== "dist" && l.kind !== "point") || !(l.case in factors)) continue;
      const el = model.elements.find((e) => e.id === l.element);
      if (!el) continue;
      const a = V(pos.get(el.i)!), b = V(pos.get(el.j)!);
      const dir = V(l.direction ?? [0, 0, -1]).normalize();
      const f = factors[l.case];
      if (l.kind === "point") {
        const Lm = a.distanceTo(b);
        arrows.push({ tip: a.clone().lerp(b, (l.a ?? 0) / Lm), dir: dir.clone().multiplyScalar(Math.sign(f * (l.P ?? 0)) || 1), length: 0.12 * size, color: nodalColor, radius: 0.06 });
      } else {
        const w = (l.points ?? []).map((p) => p[1] * f);
        for (let k = 0; k <= 6; k++) {
          const t = k / 6;
          arrows.push({ tip: a.clone().lerp(b, t), dir: dir.clone().multiplyScalar(Math.sign(w[0] || 1)), length: 0.06 * size, color: memberColor, radius: 0.03 });
        }
        if (showLabels) labels.push({ p: a.clone().lerp(b, 0.5).addScaledVector(dir, -0.08 * size), text: u.w("lineLoad", w[0]), color: sc.labelLine });
      }
    }
    return { arrows, labels, sw: !!sw };
  }, [model, pos, factors, size, showLabels, maxLevel, u.sys, sc]);
  return (
    <group>
      <Arrows arrows={data.arrows} pulse={animate} />
      {data.labels.slice(0, 120).map((l, k) => <Label key={k} p={l.p} color={l.color}>{l.text}</Label>)}
    </group>
  );
}

/** Support reactions as arrows (force from support on structure). */
export function ReactionsLayer({ model, res, labels }: { model: Model; res: CaseResult; labels: boolean }) {
  const u = useU();
  const c = useScene();
  const pos = usePositions(model);
  const size = modelBounds(model).size;
  const arrows: ArrowSpec[] = [];
  const lab: { p: THREE.Vector3; text: string }[] = [];
  const rmax = Math.max(1e-9, ...Object.values(res.reactions).map((r) => Math.hypot(r[0], r[1], r[2])));
  for (const [n, r] of Object.entries(res.reactions)) {
    const F = V(r.slice(0, 3));
    const m = F.length();
    if (m < 1e-6) continue;
    const p = V(pos.get(n)!);
    const sup = model.supports.find((s) => s.node === n);
    const below = (sup?.footing?.t ?? 0) + 0.2;
    const len = (0.04 + 0.12 * m / rmax) * size;
    const dir = F.clone().normalize();
    arrows.push({ tip: p.clone().add(new THREE.Vector3(0, 0, -below)), dir, length: len, color: colorAt(m / rmax), radius: 0.08 });
    if (labels) lab.push({ p: p.clone().add(new THREE.Vector3(0, 0, -below)).addScaledVector(dir, -len - 0.35), text: u.w("force", r[2]) });
  }
  return (
    <group>
      <Arrows arrows={arrows} />
      {lab.map((l, k) => <Label key={k} p={l.p} color={c.labelReaction}>{l.text}</Label>)}
    </group>
  );
}

/** Soil pressure under footings drawn as a coloured surface (rigid footing, linear pressure). */
export function FootingPressure({ model, res }: { model: Model; res: CaseResult }) {
  const u = useU();
  const sc = useScene();
  const pos = usePositions(model);
  const sel = useStore((s) => s.loadSel);
  const showLabels = useStore((s) => s.showLabels);
  const qa = model.settings.allowable_bearing || 250;
  const dlFactor = factorsFor(model, sel)["DL"] ?? 0;
  const onStrip = useOnStrip();
  const items = model.supports.filter((s) => s.footing && !onStrip.has(s.node) && res.reactions[s.node]).map((s) => {
    const f = s.footing!;
    const fp = supportPressure(model, s.node, res.reactions[s.node], f, dlFactor);
    return { s, f, fp, p: pos.get(s.node)! };
  });
  const qmaxAll = Math.max(qa, ...items.map((i) => i.fp.qmax));
  const hScale = 1.2 / qmaxAll;
  return (
    <group>
      {items.map(({ s, f, fp, p }) => {
        const n = 8;
        const P: number[] = [], C: number[] = [], I: number[] = [];
        const c = new THREE.Color();
        for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) {
          const x = -f.B / 2 + (f.B * i) / n, y = -f.L / 2 + (f.L * j) / n;
          const q = fp.at(x, y);
          P.push(p[0] + x, p[1] + y, p[2] - f.t - 0.05 - Math.max(q, 0) * hScale);
          colorAt(q / qmaxAll, c);
          if (q < 0) c.set("#ff00ff");
          C.push(c.r, c.g, c.b);
        }
        for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
          const a = i * (n + 1) + j, b = a + n + 1;
          I.push(a, b, a + 1, a + 1, b, b + 1);
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute("position", new THREE.Float32BufferAttribute(P, 3));
        g.setAttribute("color", new THREE.Float32BufferAttribute(C, 3));
        g.setIndex(I);
        g.computeVertexNormals();
        return (
          <group key={s.node}>
            <mesh geometry={g}><meshStandardMaterial vertexColors side={THREE.DoubleSide} /></mesh>
            {showLabels && <Label p={[p[0], p[1], p[2] - f.t - 0.1 - fp.qmax * hScale - 0.4]} color={fp.uplift ? sc.labelUplift : sc.label}>
              {u.f("soil", fp.qmax)} / {u.w("soil", fp.qmin)}{fp.uplift ? " ⚠" : ""}
            </Label>}
          </group>
        );
      })}
    </group>
  );
}
