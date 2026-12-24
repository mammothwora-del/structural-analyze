import { Html, Line } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { dist, inPlane, looseEnds, MIN_LENGTH, planeAxes, planeLines, snap, snapIndex, TOL, touching } from "../lib/draw";
import type { Plane } from "../lib/draw";
import type { Model, Vec3 } from "../lib/types";
import { columnTo, finishLine, setTool, useDraw } from "../drawStore";
import { useScene, useStore, useU } from "../store";
import { U } from "../lib/units";
import { Label } from "./Overlays";

const DRAWN = "Drawn by hand";
export const isDrawn = (label?: string) => !!label?.startsWith(DRAWN);

const seen = new WeakMap<Model, { loose: string[]; touch: { node: string; element: string }[] }>();

/** Joints to look at: ends of drawn members that hold on to nothing, and joints that only touch a drawn member. */
export function openJoints(m: Model) {
  const known = seen.get(m);
  if (known) return known;
  const drawn = new Set(m.elements.filter((e) => isDrawn(e.label)).map((e) => e.id));
  const own = new Set(m.elements.filter((e) => drawn.has(e.id)).flatMap((e) => [e.i, e.j]));
  const out = !drawn.size ? { loose: [], touch: [] } : { loose: looseEnds(m).filter((n) => own.has(n)), touch: touching(m).filter((t) => drawn.has(t.element) || own.has(t.node)) };
  seen.set(m, out);
  return out;
}

/**
 * The model as seen while drawing on a plane. `on`: members in the plane, drawn in full. `near`: members that reach the plane
 * (columns under a floor plan). `off`: the others, drawn faintly. In a floor plan the members above the plan are left out, since they would cover it.
 */
export function splitByPlane(m: Model, plane: Plane): { on: Model; near: Model | null; off: Model | null } {
  if (plane.kind === "free") return { on: m, near: null, off: null };
  const P = new Map(m.nodes.map((n) => [n.id, [n.x, n.y, n.z] as Vec3])), k = planeAxes(plane)[2];
  const on: Model["elements"] = [], near: Model["elements"] = [], off: Model["elements"] = [];
  for (const e of m.elements) {
    const a = P.get(e.i), b = P.get(e.j);
    if (!a || !b) continue;
    if (inPlane(plane, a) && inPlane(plane, b)) on.push(e);
    else if (plane.kind === "level" && Math.min(a[k], b[k]) > plane.at - TOL) continue;
    else if (Math.min(a[k], b[k]) < plane.at + TOL && Math.max(a[k], b[k]) > plane.at - TOL) near.push(e);
    else off.push(e);
  }
  const nodes = m.nodes.filter((n) => inPlane(plane, P.get(n.id)!));
  const here = new Set(nodes.map((n) => n.id));
  return { on: { ...m, elements: on, nodes, supports: m.supports.filter((s) => here.has(s.node)) }, near: { ...m, elements: near }, off: { ...m, elements: off } };
}

/** Grid lines (upright) and floor levels of an elevation. */
function ElevationGrid({ model, plane }: { model: Model; plane: Plane & { kind: "x" | "y" } }) {
  const c = useScene(), u = useU();
  const size = useStore((s) => s.labelSize);
  const g = useMemo(() => planeLines(model), [model]);
  const lines = plane.kind === "x" ? g.y : g.x, z = g.z.map((l) => l.pos), h = lines.map((l) => l.pos);
  if (!z.length || !h.length) return null;
  const P = (s: number, t: number): Vec3 => (plane.kind === "x" ? [plane.at, s, t] : [s, plane.at, t]);
  const e = 1.2, h0 = h[0] - e, h1 = h[h.length - 1] + e, z0 = z[0] - e / 2, z1 = z[z.length - 1] + e / 2;
  return (
    <group>
      {lines.map((l) => (
        <group key={`v${l.pos}`}>
          <Line points={[P(l.pos, z0), P(l.pos, z1)]} color={c.grid} lineWidth={1} dashed dashSize={0.4} gapSize={0.25} />
          {l.name && <Label p={P(l.pos, z0 - 0.4)} color={c.gridName} size={10.5 * size}>{l.name}</Label>}
        </group>
      ))}
      {g.z.map((l) => (
        <group key={`h${l.pos}`}>
          <Line points={[P(h0, l.pos), P(h1, l.pos)]} color={c.grid} lineWidth={1} dashed dashSize={0.4} gapSize={0.25} />
          <Label p={P(h0 - 0.9, l.pos)} color={c.gridName} size={10 * size}>{l.name ? `${l.name}  ` : ""}{u.f("length", l.pos, 2)}</Label>
        </group>
      ))}
    </group>
  );
}

/** Lines that are not members yet. Outside the drawing tools a click picks them for conversion. */
function SketchLines({ model }: { model: Model }) {
  const c = useScene();
  const { tool, plane, picked, set } = useDraw();
  return (
    <group>
      {(model.sketch ?? []).map((l) => {
        const sel = picked.includes(l.id), far = !!tool && !(inPlane(plane, l.a) && inPlane(plane, l.b));
        return (
          <Line key={l.id} points={[l.a, l.b]} color={sel ? c.selected : c.sketch} lineWidth={sel ? 5 : 3} transparent opacity={far ? 0.3 : 1} depthTest={false} renderOrder={3}
            onClick={tool ? undefined : (e: { stopPropagation: () => void }) => {
              e.stopPropagation();
              set({ picked: sel ? picked.filter((x) => x !== l.id) : [...picked, l.id], msg: null });
              useStore.setState({ selection: null, multi: [] });
            }} />
        );
      })}
    </group>
  );
}

const SHAPE: Record<string, string> = { node: "rounded-sm", grid: "rounded-full", end: "rounded-sm", mid: "rotate-45", cross: "rotate-45", perp: "rounded-sm", member: "rounded-full", line: "rounded-full", step: "rounded-full", free: "rounded-full" };

/** Line being drawn, with its length, and a marker on the point that the cursor has caught. */
function Preview({ model }: { model: Model }) {
  const c = useScene(), u = useU();
  const { tool, plane, start, hover, typed, other, role } = useDraw();
  if (!tool || !hover) return null;
  const color = tool === "sketch" ? c.sketch : c.type[role[tool]];
  let a: Vec3 | null = start, b: Vec3 = hover.p;
  if (tool === "column" && plane.kind === "level") {
    const z = columnTo(model, plane.at, other);
    if (z !== null) { a = [b[0], b[1], z]; }
  } else if (start && typed) b = typedEnd(start, hover.p, u.si("length", parseFloat(typed))) ?? b;
  const strong = hover.kind !== "step" && hover.kind !== "free";
  return (
    <group>
      {a && dist(a, b) > MIN_LENGTH && (
        <>
          <Line points={[a, b]} color={color} lineWidth={4} depthTest={false} renderOrder={5} />
          {!(tool === "column" && plane.kind === "level") && (
            <Label p={[(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]} color={c.selected} size={12}>
              {typed ? `${typed}▏ ${u.u("length")}  ↵` : u.w("length", dist(a, b), 2)}
            </Label>
          )}
        </>
      )}
      <Html position={b} center zIndexRange={[12, 11]} style={{ pointerEvents: "none" }}>
        <div className={`border-2 ${strong ? "h-3.5 w-3.5" : "h-2 w-2"} ${SHAPE[hover.kind]}`} style={{ borderColor: strong ? c.selected : c.label }} />
      </Html>
    </group>
  );
}

/** End of a line of a given length towards the cursor. */
function typedEnd(a: Vec3, to: Vec3, L: number): Vec3 | null {
  const d = dist(a, to);
  if (d < TOL || !(L > 0)) return null;
  return [a[0] + (to[0] - a[0]) * L / d, a[1] + (to[1] - a[1]) * L / d, a[2] + (to[2] - a[2]) * L / d];
}

function Markers({ model }: { model: Model }) {
  const c = useScene();
  const { loose, touch } = openJoints(model);
  const P = useMemo(() => new Map(model.nodes.map((n) => [n.id, [n.x, n.y, n.z] as Vec3])), [model]);
  const dot = (id: string, color: string, key: string) => (
    <Html key={key} position={P.get(id)!} center zIndexRange={[10, 0]} style={{ pointerEvents: "none" }}>
      <div className="h-4 w-4 rounded-full border-2" style={{ borderColor: color }} />
    </Html>
  );
  return <group>{loose.map((n) => dot(n, c.loose, `l${n}`))}{[...new Set(touch.map((t) => t.node))].map((n) => dot(n, c.unjoined, `t${n}`))}</group>;
}

/** Turns the mouse and the keyboard into lines on the working plane. */
function Pointer({ model }: { model: Model }) {
  const { gl, camera, invalidate } = useThree();
  const tool = useDraw((s) => s.tool), plane = useDraw((s) => s.plane);
  const ix = useMemo(() => snapIndex(model, plane), [model, plane]);
  useEffect(() => {
    if (!tool) return;
    const el = gl.domElement;
    const ray = new THREE.Raycaster(), v = new THREE.Vector3();
    const get = useDraw.getState, set = useDraw.setState;
    const single = tool === "column" && plane.kind === "level";
    let down: { x: number; y: number; fresh: boolean } | null = null, right: { x: number; y: number } | null = null, last: PointerEvent | MouseEvent | null = null, shift = false;

    const find = (e: PointerEvent | MouseEvent) => {
      const r = el.getBoundingClientRect(), cur: [number, number] = [e.clientX - r.left, e.clientY - r.top];
      camera.updateMatrixWorld();
      ray.setFromCamera(new THREE.Vector2(cur[0] / r.width * 2 - 1, 1 - cur[1] / r.height * 2), camera);
      const o = ray.ray.origin.toArray() as Vec3, d = ray.ray.direction.toArray() as Vec3;
      let raw: Vec3 | null = null, edgeOn = false;
      if (plane.kind !== "free") {
        const n = planeAxes(plane)[2];
        edgeOn = Math.abs(d[n]) < 0.04;
        const t = (plane.at - o[n]) / d[n];
        if (!edgeOn && (t > 0 || (camera as THREE.OrthographicCamera).isOrthographicCamera)) { raw = [o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t]; raw[n] = plane.at; }
      }
      const screen = (p: Vec3): [number, number] | null => {
        v.set(p[0], p[1], p[2]).project(camera);
        return v.z > 1 ? null : [(v.x + 1) / 2 * r.width, (1 - v.y) / 2 * r.height];
      };
      const st = get(), straight = !!st.ortho[tool] !== shift;
      return { hit: snap(ix, raw, cur, screen, { o, d }, single ? null : st.start, { step: st.step, ortho: straight }), edgeOn };
    };
    const track = (e: PointerEvent | MouseEvent) => {
      last = e;
      const { hit, edgeOn } = find(e);
      set({ hover: hit, edgeOn });
      return hit;
    };
    const draw = (a: Vec3, b: Vec3, chain: boolean) => {
      const ok = finishLine(a, b);
      set({ start: !chain ? null : ok ? b : a, typed: "" });
    };

    const onDown = (e: PointerEvent) => {
      if (e.button === 2) { right = { x: e.clientX, y: e.clientY }; return; }
      if (e.button !== 0 || e.altKey) return;
      e.stopPropagation();                                  // neither the camera nor the selection gets this press
      (document.activeElement as HTMLElement | null)?.blur?.();
      el.setPointerCapture(e.pointerId);
      const p = track(e), fresh = !get().start;
      down = { x: e.clientX, y: e.clientY, fresh };
      if (p && fresh && !single) set({ start: p.p, typed: "", msg: null });
    };
    const onMove = (e: PointerEvent) => { shift = e.shiftKey; if (!(e.buttons & 6)) track(e); };
    const onUp = (e: PointerEvent) => {
      if (e.button === 2 && right) {
        if (Math.hypot(e.clientX - right.x, e.clientY - right.y) < 5) set({ start: null, typed: "" });
        right = null;
        return;
      }
      if (e.button !== 0 || !down) return;
      e.stopPropagation();
      const press = down, p = track(e), a = get().start;
      down = null;
      if (!p) return;
      if (single) {
        const z = columnTo(model, (plane as { at: number }).at, get().other);
        if (z === null) set({ msg: { text: "โมเดลมีระดับเดียว เลือกแนวตั้งแล้วลากเส้นเสาแทน", tone: "warn" } });
        else finishLine([p.p[0], p.p[1], z], p.p);
        return;
      }
      if (!a) return;
      const dragged = Math.hypot(e.clientX - press.x, e.clientY - press.y) > 8;
      if (press.fresh && !dragged) return;                  // first click: the start point is set
      if (dist(a, p.p) < MIN_LENGTH) { set({ start: null, typed: "" }); return; }   // second click on the same point ends the chain
      draw(a, p.p, !press.fresh);                           // click-click goes on from the last point, a drag is one line
    };
    const stop = (e: MouseEvent) => { if (e.button === 0 && !e.altKey) e.stopPropagation(); };
    const onMenu = (e: MouseEvent) => { e.preventDefault(); e.stopPropagation(); };
    const onLeave = () => { if (!down) set({ hover: null }); };

    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (useStore.getState().dialog || tag === "INPUT" || tag === "TEXTAREA" || (tag === "SELECT" && e.key !== "Escape")) return;
      const st = get();
      const take = () => { e.preventDefault(); e.stopPropagation(); };
      if (e.key === "Shift") { shift = true; if (last) track(last); return; }
      if (e.key === "Escape") { take(); if (st.start) set({ start: null, typed: "" }); else setTool(null); return; }
      if (e.ctrlKey || e.metaKey || !st.start) return;
      if (/^[0-9.]$/.test(e.key)) { take(); if (e.key !== "." || !st.typed.includes(".")) set({ typed: st.typed + e.key }); }
      else if (e.key === "Backspace") { take(); set({ typed: st.typed.slice(0, -1) }); }
      else if (e.key === "Enter") {
        take();
        const L = U(useStore.getState().units).si("length", parseFloat(st.typed));
        const b = st.typed && st.hover ? typedEnd(st.start, st.hover.p, L) : null;
        if (b) draw(st.start, b, true); else set({ start: null, typed: "" });
      }
    };
    const onKeyUp = (e: KeyboardEvent) => { if (e.key === "Shift") { shift = false; if (last) track(last); } };

    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointerleave", onLeave);
    el.addEventListener("click", stop);
    el.addEventListener("dblclick", stop);
    el.addEventListener("contextmenu", onMenu);
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("keyup", onKeyUp, true);
    const cursor = el.style.cursor;
    el.style.cursor = "crosshair";
    return () => {
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("pointerleave", onLeave);
      el.removeEventListener("click", stop);
      el.removeEventListener("dblclick", stop);
      el.removeEventListener("contextmenu", onMenu);
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("keyup", onKeyUp, true);
      el.style.cursor = cursor;
    };
  }, [tool, plane, ix, gl, camera, model]);
  // the preview changes without the viewport itself changing
  useEffect(() => useDraw.subscribe(() => invalidate()), [invalidate]);
  return null;
}

export function DrawLayer({ model }: { model: Model }) {
  const { tool, plane } = useDraw();
  return (
    <group>
      <SketchLines model={model} />
      {tool && plane.kind !== "level" && plane.kind !== "free" && <ElevationGrid model={model} plane={plane as Plane & { kind: "x" | "y" }} />}
      {tool && <Markers model={model} />}
      <Pointer model={model} />
      <Preview model={model} />
    </group>
  );
}
