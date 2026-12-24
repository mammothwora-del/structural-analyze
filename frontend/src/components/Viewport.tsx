import { GizmoHelper, GizmoViewport, OrbitControls, OrthographicCamera, PerspectiveCamera } from "@react-three/drei";
import { BoxSelectOverlay, SelectProbe } from "../three/BoxSelect";
import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { combinedResult } from "../lib/combine";
import { displayValues } from "../lib/display";
import { modelBounds } from "../lib/geometry";
import { computeFlows } from "../lib/loadpath";
import type { Mode, Model } from "../lib/types";
import { useScene, useStore } from "../store";
import { ForceDiagrams } from "../three/Diagrams";
import { FlowParticles, PathLabels, TributaryPanels } from "../three/LoadPath";
import { Members } from "../three/Members";
import { Footings, FootingPressure, GridLines, LoadsLayer, NodesLayer, ReactionsLayer, Slabs } from "../three/Overlays";
import { ShellFlowArrows, ShellSurfaces, WallPanels } from "../three/Shells";
import { Hinges } from "../three/Hinges";
import { shellScale } from "../lib/shells";
import { Legend } from "./Legend";
import { BucklingBadge, BusyPill, EmptyGrid, LoadPathBadge, MODES, NoModel, NoResults, ViewHead, ViewTools } from "./ViewOverlays";
import { deflDisplay, designDisplay } from "./DesignPanel";
import { BucklingShape } from "../three/BucklingShape";
import { DrawLayer, MasonryWalls, splitByPlane } from "../three/DrawLayer";
import { useDraw, setTool, type ViewName } from "../drawStore";
import { DrawBar } from "./DrawBar";

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

/** Modes with something that moves while Animate is on. In the others the 3D view is drawn only when it changes. */
const MOVING = new Set<Mode>(["loads", "loadpath", "deformation", "stability"]);

/** Draws one frame after every change of the viewport: some layers write to their meshes without React Three Fiber knowing. */
function Redraw() {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => { invalidate(); });
  return null;
}

/** Height of the options of the drawing tool, and width of the view buttons (px): kept free in the straight views. */
const BAR = { top: 118, left: 58 };

/** Moves the point that is looked at (c) and gives the distance (or zoom) at which the model with its dimensions fills the free part of the view. */
function frame(model: Model, c: THREE.Vector3, dir: THREE.Vector3, size: { width: number; height: number }, fov: number, free: { right: number; top: number }) {
  const b = modelBounds(model), { showDims, labelSize } = useStore.getState(), k = Math.max(1, labelSize), pts: THREE.Vector3[] = [];
  for (const x of [b.min[0], b.max[0]]) for (const y of [b.min[1], b.max[1]]) for (const z of [b.min[2] - 0.6, b.max[2]]) pts.push(new THREE.Vector3(x, y, z));
  if (model.grid && showDims) {                               // the dimension lines of GridLines (three/Overlays.tsx)
    for (const x of [b.min[0], b.max[0]]) pts.push(new THREE.Vector3(x, b.min[1] - 4.4 * k, b.min[2] - 0.8 * k));
    for (const y of [b.min[1], b.max[1]]) pts.push(new THREE.Vector3(b.min[0] - 5.7 * k, y, b.min[2] - 0.8 * k));
  }
  const fwd = dir.clone().negate(), right = fwd.clone().cross(new THREE.Vector3(0, 0, 1)).normalize(), up = right.clone().cross(fwd);
  const W = Math.max(size.width, 200), H = Math.max(size.height, 200), [l, r, t, m] = [58, Math.min(free.right, W * 0.3), free.top, 24];   // kept free at the edges, px
  const wide = 1 - (l + r) / W, high = 1 - (t + m) / H, tx = (l - r) / W, ty = (m - t) / H;
  const tv = Math.tan(fov * Math.PI / 360), th = tv * W / H;
  let dist = b.size * 2.3, zoom = 1;
  for (let n = 0; n < 8; n++) {
    const X = [Infinity, -Infinity], Y = [Infinity, -Infinity];
    for (const p of pts) {
      const v = p.clone().sub(c), z = Math.max(v.dot(fwd) + dist, 0.05 * dist), x = v.dot(right) / (z * th), y = v.dot(up) / (z * tv);
      X[0] = Math.min(X[0], x); X[1] = Math.max(X[1], x); Y[0] = Math.min(Y[0], y); Y[1] = Math.max(Y[1], y);
    }
    c.addScaledVector(right, ((X[0] + X[1]) / 2 - tx) * dist * th).addScaledVector(up, ((Y[0] + Y[1]) / 2 - ty) * dist * tv);
    dist = Math.max(dist * Math.max((X[1] - X[0]) / 2 / wide, (Y[1] - Y[0]) / 2 / high), 2);
  }
  zoom = H / (2 * dist * tv);
  return { dist, zoom };
}

/** `right` and `top`: width of the colour scale and height of the heading that lie over the picture, px. */
function CameraRig({ view, nonce, right, top }: { view: ViewName; nonce: number; right: number; top: number }) {
  const { camera, controls, size } = useThree() as unknown as { size: { width: number; height: number }; camera: THREE.Camera & { zoom: number; fov?: number; isOrthographicCamera?: boolean; updateProjectionMatrix: () => void }; controls: { target: THREE.Vector3; update: () => void } | null };
  const fit = useStore((s) => s.fit);
  const put = useRef<THREE.Vector3 | null>(null);             // where this component left the camera
  const place = () => {
    const model = useStore.getState().model;
    if (!model) return;
    const b = modelBounds(model);
    const c = new THREE.Vector3(...b.center);
    const d = b.size * 2.3;
    const dirs: Record<ViewName, THREE.Vector3> = {
      iso: new THREE.Vector3(-0.9, -1.25, 0.8), top: new THREE.Vector3(0, -0.001, 1), front: new THREE.Vector3(0, -1, 0.0001), right: new THREE.Vector3(1, 0, 0.0001),
    };
    let dist = d, zoom = 900 / (b.size * 1.5);
    const straight = !!useDraw.getState().tool && view !== "iso";
    if (!straight) ({ dist, zoom } = frame(model, c, dirs[view].clone().normalize(), size, camera.fov ?? 40, { right, top }));
    else {
      // drawing: grid, names and dimensions in the part of the view that the toolbar leaves free
      const [i, j] = view === "top" ? [0, 1] : view === "front" ? [0, 2] : [1, 2], k = 3 - i - j;
      const lo = [b.min[i] - (view === "top" ? 6.4 : 2.6), b.min[j] - (view === "top" ? 5 : 1.6)], hi = [b.max[i] + 1.6, b.max[j] + 1.6];
      const W = size.width - BAR.left - 12, H = Math.max(size.height - BAR.top - 12, 120);
      zoom = Math.min(W / (hi[0] - lo[0]), H / (hi[1] - lo[1]));
      dist = size.height / (2 * zoom * Math.tan((camera.fov ?? 40) * Math.PI / 360));
      const at = [0, 0, 0], pl = useDraw.getState().plane;
      at[i] = (lo[0] + hi[0]) / 2 - (BAR.left - 12) / 2 / zoom;
      at[j] = (lo[1] + hi[1]) / 2 + (BAR.top - 12) / 2 / zoom;
      at[k] = pl.kind === "free" ? b.center[k] : pl.at;
      c.set(at[0], at[1], at[2]);
    }
    camera.position.copy(c.clone().addScaledVector(dirs[view].normalize(), dist));
    camera.up.set(0, 0, 1);
    if (camera.isOrthographicCamera) { camera.zoom = zoom; camera.updateProjectionMatrix(); }
    if (controls) { controls.target.copy(c); controls.update(); }
    else camera.lookAt(c);
    put.current = camera.position.clone();
  };
  // not on every change of the model: the camera must stay where it is while members are drawn
  useEffect(place, [view, nonce, fit, controls]);
  // a panel or the colour scale opened: fit again, unless the user has turned or moved the picture
  useEffect(() => {
    const at = put.current;
    if (at && !useDraw.getState().tool && camera.position.distanceTo(at) < 1e-3 * at.length()) place();
  }, [size.width, size.height, right, top]);
  return null;
}

export function Viewport() {
  const s = useStore();
  const c = useScene();
  const { model, results, mode, loadSel, forceComp, deformScale, pathDir, trace, ortho, showLabels, selection, colorTransform, shellComp } = s;
  const [cam, setCam] = useState<{ view: ViewName; nonce: number }>({ view: "iso", nonce: 0 });
  const wrap = useRef<HTMLDivElement>(null);

  const stale = s.resultsStale;
  const usable = results && !stale ? results : null;
  const flows = useMemo(() => (model && usable && (mode === "loadpath") ? computeFlows(model, usable, loadSel, pathDir) : null), [model, usable, loadSel, pathDir, mode]);
  const display = useMemo(() => (model ? displayValues(mode, model, usable, loadSel, forceComp, flows, colorTransform) : null), [mode, model, usable, loadSel, forceComp, flows, colorTransform, s.lang]);
  const res = useMemo(() => (model && usable ? combinedResult(model, usable, loadSel) : null), [model, usable, loadSel]);
  const hasMesh = !!usable?.mesh;
  const shellSlabs = usable?.slab_model === "shell";
  const sScale = useMemo(() => (usable && res && hasMesh && mode === "stress" ? shellScale(res, usable, shellComp) : null), [usable, res, hasMesh, mode, shellComp, s.lang]);
  // slabs/walls drawn as plain panels when there is no shell mesh to show
  const panels = (op?: number) => (<>{s.showSlabs && <Slabs model={model!} opacity={op} />}<WallPanels model={model!} /></>);

  const setView = (v: ViewName) => setCam((c) => ({ view: v, nonce: c.nonce + 1 }));
  // drawing: the working plane in full, the rest faint
  const drawing = useDraw((d) => d.tool !== null) && mode === "model", plane = useDraw((d) => d.plane), ask = useDraw((d) => d.view);
  useEffect(() => { if (ask.nonce) setView(ask.name); }, [ask]);
  // the plan or elevation of one level is close to the members of that level: with the whole model back, show all of it
  const drew = useRef(false);
  useEffect(() => { if (drew.current && !drawing && cam.view !== "iso") setView(s.boxSelect ? cam.view : "iso"); drew.current = drawing; }, [drawing]);
  useEffect(() => { if (s.boxSelect && useDraw.getState().tool) setTool(null); }, [s.boxSelect]);
  const cut = useMemo(() => (drawing && model ? splitByPlane(model, plane) : null), [drawing, model, plane]);

  if (!model) return <div className="viewport-bg grid flex-1 place-items-center"><NoModel /></div>;

  const needsResults = MODES.find((m) => m.id === mode)?.needs;
  const showResults = needsResults && usable && res;
  const trMax = trace ? Math.max(...Object.values(trace.elements)) : 1;
  const bMode = mode === "stability" ? s.buckling?.modes[s.bucklingMode] ?? null : null;
  const dDisplay = mode === "design" ? (s.designTab === "defl" ? deflDisplay(s.defl) : designDisplay(s.designTab === "rc" ? s.rc : s.steel)) : null;

  return (
    <div ref={wrap} className="relative flex-1 min-h-0 viewport-bg">
      <Canvas frameloop={s.animate && MOVING.has(mode) ? "always" : "demand"} dpr={[1, 2]} gl={{ antialias: true, preserveDrawingBuffer: true }} onPointerMissed={() => useStore.setState({ selection: null, multi: [] })}>
        {ortho ? <OrthographicCamera makeDefault near={-1000} far={5000} /> : <PerspectiveCamera makeDefault fov={40} near={0.1} far={5000} />}
        <OrbitControls makeDefault enableDamping dampingFactor={0.12}
          mouseButtons={{ LEFT: THREE.MOUSE.ROTATE, MIDDLE: drawing ? THREE.MOUSE.ROTATE : THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }} />
        <Redraw />
        <CameraRig view={cam.view} nonce={cam.nonce + (ortho ? 1000 : 0)} right={showResults && display ? 212 : 24} top={mode === "model" ? 30 : 62} />
        <ambientLight intensity={c.ambient} />
        <directionalLight position={[-30, -40, 60]} intensity={c.key} />
        <directionalLight position={[40, 30, 20]} intensity={c.fill} />
        <hemisphereLight args={[c.sky, c.ground, 0.35]} />

        {/* the key redraws every layer when the theme changes, since result colours are written into the meshes; the camera stays */}
        <group key={s.theme}>
        {(!drawing || plane.kind === "free" || plane.kind === "level") && <GridLines model={model} z={drawing && plane.kind === "level" ? plane.at : undefined} />}
        <SelectProbe model={model} />

        {/* MODEL & LOADS */}
        {mode === "stability" && (
          <>
            <Members model={model} results={null} display={null} deform={0} colorMode="neutral" opacity={bMode ? 0.4 : 1} />
            {panels(0.06)}
            {bMode && <BucklingShape mode={bMode} scale={modelBounds(model).size * 0.1 * deformScale / 50} />}
          </>
        )}

        {mode === "design" && (
          <>
            <Members model={model} results={null} display={dDisplay} deform={0} colorMode={dDisplay ? "values" : "type"} />
            {panels(0.06)}
            <Hinges model={model} />
          </>
        )}

        {cut && (
          <>
            <Members model={cut.on} results={null} display={null} deform={0} colorMode="type" />
            {cut.off && <Members model={cut.off} results={null} display={null} deform={0} colorMode="type" opacity={plane.kind === "level" ? 0.14 : 0.05} />}
            {cut.near && <Members model={cut.near} results={null} display={null} deform={0} colorMode="type" opacity={plane.kind === "level" ? 0.55 : 0.12} />}
            {panels(0.05)}
            <Footings model={cut.on} results={null} res={null} />
            <NodesLayer model={cut.on} />
            <Hinges model={cut.on} />
          </>
        )}
        {(mode === "model" || mode === "loads") && <MasonryWalls model={model} faint={drawing || mode === "loads"} />}
        {mode === "model" && <DrawLayer model={model} />}

        {!cut && mode !== "stability" && mode !== "design" && (mode === "model" || mode === "loads" || !showResults) && (
          <>
            <Members model={model} results={usable} display={null} deform={0} colorMode={mode === "loads" ? "neutral" : "type"} />
            {panels()}
            <Footings model={model} results={usable} res={null} />
            {mode === "model" && <NodesLayer model={model} />}
            {(mode === "model" || mode === "loads") && <Hinges model={model} />}
            {mode === "loads" && <LoadsLayer model={model} results={usable} />}
          </>
        )}

        {/* LOAD PATH */}
        {showResults && mode === "loadpath" && flows && display && (
          <>
            <Members model={model} results={usable} display={display} deform={0} colorMode="values" highlight={trace?.elements ?? null} highlightMax={trMax} opacity={0.55} />
            {!shellSlabs && s.showSlabs && <TributaryPanels model={model} results={usable!} highlightSlab={selection?.kind === "slab" ? selection.id : null} />}
            {hasMesh && <ShellSurfaces model={model} results={usable!} res={res} colorMode="type" opacity={0.3} edges={false} />}
            {hasMesh && <ShellFlowArrows model={model} results={usable!} res={res!} d={flows.d} />}
            {!hasMesh && <WallPanels model={model} />}
            <FlowParticles model={model} results={usable!} flows={flows} trace={trace} />
            <Footings model={model} results={usable} res={res} />
            <ReactionsLayer model={model} res={res!} labels={false} />
            {showLabels && <PathLabels model={model} results={usable!} flows={flows} trace={trace} res={res!} />}
          </>
        )}

        {showResults && mode === "stress" && (
          <>
            <Members model={model} results={usable} display={display} deform={0} colorMode="values" />
            {hasMesh ? <ShellSurfaces model={model} results={usable!} res={res} colorMode="values" comp={shellComp} scale={sScale} /> : panels(0.12)}
            <Footings model={model} results={usable} res={res} />
          </>
        )}

        {showResults && mode === "deformation" && (
          <>
            <Members model={model} results={usable} display={null} deform={0} colorMode="neutral" opacity={0.18} />
            <Members model={model} results={usable} display={display} deform={deformScale} colorMode="values" />
            {hasMesh ? <ShellSurfaces model={model} results={usable!} res={res} colorMode="disp" scale={display?.scale} deform={deformScale} /> : panels(0.08)}
            <Footings model={model} results={usable} res={res} />
          </>
        )}

        {showResults && mode === "forces" && (
          <>
            <Members model={model} results={usable} display={null} deform={0} colorMode="neutral" />
            <ForceDiagrams model={model} results={usable!} res={res!} comp={forceComp} />
            <Hinges model={model} />
            {hasMesh ? <ShellSurfaces model={model} results={usable!} res={res} colorMode="type" opacity={0.18} edges={false} /> : panels(0.1)}
            <Footings model={model} results={usable} res={res} />
          </>
        )}

        {showResults && mode === "reactions" && (
          <>
            <Members model={model} results={usable} display={null} deform={0} colorMode="neutral" opacity={0.35} />
            {hasMesh ? <ShellSurfaces model={model} results={usable!} res={res} colorMode="neutral" opacity={0.2} edges={false} /> : panels(0.1)}
            <Footings model={model} results={usable} res={res} colorBy="pressure" />
            <ReactionsLayer model={model} res={res!} labels={showLabels} />
            <FootingPressure model={model} res={res!} />
          </>
        )}
        </group>

        <GizmoHelper alignment="bottom-left" margin={[64, 64]}>
          <GizmoViewport axisColors={["#ff5a5f", "#3ddc84", "#4ea8ff"]} labelColor="#0b0f14" />
        </GizmoHelper>
      </Canvas>

      <BoxSelectOverlay />
      {mode === "model" && <DrawBar model={model} />}
      <ViewTools onView={(v) => { setView(v); if (!drawing) useDraw.setState({ aligned: "" }); }} wrap={wrap} />
      <ViewHead flows={flows} hasMesh={hasMesh} />
      {showResults && display && <Legend display={display} shellScale={sScale} />}
      {needsResults && !usable && <NoResults stale={stale} />}
      {mode === "model" && !drawing && !model.elements.length && !model.slabs.length && !model.walls?.length && !model.sketch?.length && <EmptyGrid />}
      <BusyPill />
      {showResults && mode === "loadpath" && <LoadPathBadge />}
      {bMode && <BucklingBadge mode={bMode} n={s.bucklingMode + 1} />}
    </div>
  );
}
