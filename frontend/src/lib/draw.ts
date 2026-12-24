/**
 * Drawing members as lines: working planes, snapping, and turning a line into members that are really connected.
 * Pure functions on the model (no screen code): tested in frontend/tests/draw.test.ts, rules in docs/conventions.md.
 */
import { localAxes } from "./geometry";
import type { Element, Load, Model, Section, Vec3 } from "./types";

export type MemberKind = "column" | "beam" | "brace" | "truss";
export type PanelKind = "slab" | "wall";
export type DrawTool = "sketch" | MemberKind | PanelKind;
/** level: a floor plan at z = at; x / y: the elevation on the grid line x = at or y = at; free: 3D, existing points only. */
export type Plane = { kind: "level" | "x" | "y"; at: number } | { kind: "free" };

export const TOL = 1e-3;          // m: points closer than this are the same point
export const MIN_LENGTH = 0.05;   // m: shorter lines are not drawn

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: Vec3) => Math.hypot(a[0], a[1], a[2]);
const lerp = (a: Vec3, b: Vec3, t: number): Vec3 => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
export const dist = (a: Vec3, b: Vec3) => norm(sub(a, b));
const r6 = (v: number) => Math.round(v * 1e6) / 1e6 + 0;
export const clean = (p: Vec3): Vec3 => [r6(p[0]), r6(p[1]), r6(p[2])];

export const points = (m: Model) => new Map<string, Vec3>(m.nodes.map((n) => [n.id, [n.x, n.y, n.z]]));

/** Distance along a-b of a point that lies on the line strictly between its ends, else null. */
function along(p: Vec3, a: Vec3, b: Vec3, tol = TOL): number | null {
  const d = sub(b, a), L = norm(d);
  if (L < tol) return null;
  const s = dot(sub(p, a), d) / L;
  if (s <= tol || s >= L - tol) return null;
  return dist(p, lerp(a, b, s / L)) <= tol ? s : null;
}

/** Closest points of the lines a-b and c-d as [s, t, gap] (s, t = 0..1 on each), or null when they are parallel. */
function closest(a: Vec3, b: Vec3, c: Vec3, d: Vec3): [number, number, number] | null {
  const u = sub(b, a), v = sub(d, c), w = sub(a, c);
  const A = dot(u, u), B = dot(u, v), C = dot(v, v), D = dot(u, w), E = dot(v, w);
  const den = A * C - B * B;
  if (den <= 1e-10 * A * C) return null;
  const s = (B * E - C * D) / den, t = (A * E - B * D) / den;
  return [s, t, dist(lerp(a, b, s), lerp(c, d, t))];
}

/** Point where two members cross inside both of them. */
function crossing(a: Vec3, b: Vec3, c: Vec3, d: Vec3): Vec3 | null {
  const q = closest(a, b, c, d);
  if (!q || q[2] > TOL) return null;
  const inside = (t: number, L: number) => t * L > TOL && (1 - t) * L > TOL;
  return inside(q[0], dist(a, b)) && inside(q[1], dist(c, d)) ? lerp(a, b, q[0]) : null;
}

/* ------------------------------------------------------------------ levels, names, ids */
export const levelsOf = (m: Model) => (m.grid?.levels ?? []).map((l, k) => ({ k, z: l.z, name: l.name })).sort((a, b) => a.z - b.z);

/** Index of the level at or above z: a point between two floors belongs to the storey under the upper one. */
export function levelAt(m: Model, z: number): number | undefined {
  const lv = levelsOf(m);
  return lv.length ? (lv.find((l) => l.z >= z - TOL) ?? lv[lv.length - 1]).k : undefined;
}

/** Lowest level of the model: where columns stand on supports. */
export function baseLevel(m: Model): number {
  const z = [...levelsOf(m).map((l) => l.z), ...m.supports.flatMap((s) => { const n = m.nodes.find((x) => x.id === s.node); return n && !s.lateral ? [n.z] : []; })];
  if (z.length) return Math.min(...z);
  return m.nodes.length ? Math.min(...m.nodes.map((n) => n.z)) : 0;
}

export function gridName(m: Model, p: Vec3) {
  const x = m.grid?.x.find((g) => Math.abs(g.pos - p[0]) < TOL), y = m.grid?.y.find((g) => Math.abs(g.pos - p[1]) < TOL);
  return x && y ? `${y.name}${x.name}` : "";
}

export function freeId(used: Set<string>, prefix: string) {
  let k = 0;
  for (const id of used) if (id.startsWith(prefix)) { const n = Number(id.slice(prefix.length)); if (Number.isInteger(n) && n > k) k = n; }
  return `${prefix}${k + 1}`;
}

/* ------------------------------------------------------------------ dividing a member */
const FIXED = () => [0, 0, 0, 0, 0, 0];
const PIN_I = [0, 0, 0, 0, 1, 1], PIN_J = [0, 0, 0, 1, 1, 1];

/** Does a member running in direction `dir` hold a joint of a member with these axes in its strong-axis bending plane (local z)? */
function holdsInPlane(R: Vec3[], dir: Vec3) {
  const y = Math.abs(dot(dir, R[1])), z = Math.abs(dot(dir, R[2]));
  return z > 1e-6 && z / Math.hypot(y, z) > 0.9;
}

/**
 * Which buckling lengths a new joint shortens. Beams: all, as in the generated models (unbraced length = member length).
 * Truss members: in the plane of the truss members that meet there. Columns and braces: none, the joint is not taken as
 * a lateral support, so the length of the whole member stays (K = whole length / part).
 */
function braced(type: Element["type"], R: Vec3[], meeting: { type: Element["type"]; dir: Vec3 }[]) {
  if (type === "beam") return { y: true, z: true };
  if (type === "truss") return { y: meeting.some((x) => x.type === "truss" && holdsInPlane(R, x.dir)), z: false };
  return { y: false, z: false };
}

/** Members at a node with the direction in which they leave it. */
function membersAt(m: Model, P: Map<string, Vec3>, node: string, except?: Set<string>) {
  return m.elements.filter((e) => (e.i === node || e.j === node) && !except?.has(e.id))
    .map((e) => ({ id: e.id, type: e.type, dir: sub(P.get(e.i === node ? e.j : e.i)!, P.get(node)!) }));
}

/**
 * Divide a straight member at a node on its axis (same rules as split_member in backend/structural/crane.py): the first part
 * keeps the id, the member loads are divided, the end releases stay at the old ends.
 */
export function splitMember(m: Model, id: string, node: string, meeting: { type: Element["type"]; dir: Vec3 }[] = []): string {
  const P = points(m);
  const at = m.elements.findIndex((e) => e.id === id), e = m.elements[at];
  const a = P.get(e.i)!, b = P.get(e.j)!, L = dist(a, b), s = dist(a, P.get(node)!);
  const ids = new Set(m.elements.map((x) => x.id));
  let k = 2;
  while (ids.has(`${id}-${k}`)) k++;
  const part: Element = JSON.parse(JSON.stringify(e));
  part.id = `${id}-${k}`; part.i = node; e.j = node;
  if (e.releases || e.truss || e.type === "truss") {
    const ri = e.releases ? e.releases.i ?? FIXED() : [...PIN_I], rj = e.releases ? e.releases.j ?? FIXED() : [0, 0, 0, 0, 1, 1];
    e.releases = { i: ri, j: FIXED() }; part.releases = { i: FIXED(), j: rj };
    delete e.truss; delete part.truss;
  }
  const hold = braced(e.type, localAxes(a, b, e.roll ?? 0).R, meeting);
  for (const [x, l] of [[e, s], [part, L - s]] as const) {
    const d = { ...(x.design ?? {}) };
    if (!hold.y) d.Ky = (d.Ky ?? 1) * L / l;
    if (!hold.z) { d.Kz = (d.Kz ?? 1) * L / l; d.Lb = d.Lb ?? L; }
    if (Object.keys(d).length) x.design = d;
  }
  m.elements.splice(at + 1, 0, part);
  m.loads = m.loads.flatMap((l) => (l.element === id && (l.kind === "dist" || l.kind === "point") ? splitLoad(l, part.id, s, L) : [l]));
  return part.id;
}

function splitLoad(ld: Load, second: string, s: number, L: number): Load[] {
  const f = ld.relative ? L : 1;
  const { relative: _r, ...base } = ld;
  if (ld.kind === "point") {
    const x = (ld.a ?? 0) * f;
    return [x <= s ? { ...base, a: x } : { ...base, element: second, a: x - s }];
  }
  const pts = (ld.points ?? []).map(([x, w]) => [x * f, w]);
  const out: Load[] = [];
  for (const [element, lo, hi] of [[ld.element!, 0, s], [second, s, L]] as const) {
    const q: number[][] = [];
    for (let k = 1; k < pts.length; k++) {
      const [x0, w0] = pts[k - 1], [x1, w1] = pts[k];
      const u0 = Math.max(x0, lo), u1 = Math.min(x1, hi);
      if (u1 - u0 <= 1e-9) continue;
      for (const u of [u0, u1]) {
        const v = [u - lo, w0 + (w1 - w0) * (u - x0) / (x1 - x0)], last = q[q.length - 1];
        if (!last || Math.abs(last[0] - v[0]) > 1e-12 || Math.abs(last[1] - v[1]) > 1e-12) q.push(v);
      }
    }
    if (q.length) out.push({ ...base, element, points: q });
  }
  return out;
}

/* ------------------------------------------------------------------ lines to members */
export interface AddOptions {
  kind: MemberKind; role: string; section: string;
  /** join the line to every member and joint that it passes; false = only its two ends are joined */
  connect: boolean;
  /** hinges at the two ends of a drawn beam */
  pinned?: boolean;
  /** support under columns that reach the lowest level */
  base?: "fixed" | "pinned" | "none";
}
export interface AddReport {
  added: string[];
  /** existing members that were divided to make a joint */
  divided: string[];
  /** parts left out because there is a member between the same joints already */
  duplicates: number;
  /** joints and members that the line passes without being joined */
  passed: number;
  supports: string[];
  short: number;
}

/** A column has to be steep and a beam must not be vertical: the design rules depend on it. */
export function fits(kind: MemberKind, a: Vec3, b: Vec3) {
  const steep = Math.abs(b[2] - a[2]) / (dist(a, b) || 1);
  return kind === "column" ? steep >= 0.7 : kind === "beam" ? steep <= 0.9 : true;
}

const PREFIX: Record<MemberKind, string> = { column: "C", beam: "B", brace: "BR", truss: "T" };

/** Id of the node at p (made if needed); members that pass through p are divided there. */
function jointAt(m: Model, p: Vec3, rep: AddReport, meeting: { type: Element["type"]; dir: Vec3 }[]): string {
  const P = points(m);
  let node = m.nodes.find((n) => dist(P.get(n.id)!, p) <= TOL)?.id;
  if (!node) {
    node = freeId(new Set(m.nodes.map((n) => n.id)), "N");
    const [x, y, z] = clean(p), level = levelAt(m, z), grid = gridName(m, p);
    m.nodes.push({ id: node, x, y, z, ...(level !== undefined ? { level } : {}), ...(grid ? { grid } : {}) });
    P.set(node, [x, y, z]);
  }
  const q = P.get(node)!;
  for (const e of [...m.elements]) {
    if (e.i === node || e.j === node || along(q, P.get(e.i)!, P.get(e.j)!) === null) continue;
    splitMember(m, e.id, node, [...membersAt(m, P, node), ...meeting]);
    if (!rep.added.includes(e.id)) { if (!rep.divided.includes(e.id)) rep.divided.push(e.id); }
    else rep.added.push(m.elements[m.elements.indexOf(e) + 1].id);
  }
  return node;
}

/**
 * Turn lines into members of the model (changes `m`). The ends are always joined to what is there. With `connect`, the line is
 * also joined to the members it crosses and to the joints it passes. Columns are divided at the floor levels.
 */
export function addMembers(m: Model, lines: [Vec3, Vec3][], o: AddOptions): AddReport {
  const rep: AddReport = { added: [], divided: [], duplicates: 0, passed: 0, supports: [], short: 0 };
  // lines drawn together: the end of one on another is a joint, whichever comes first
  const ends = lines.flat();
  for (const [p0, p1] of lines) {
    if (dist(p0, p1) < MIN_LENGTH) { rep.short++; continue; }
    // columns bottom to top, the others along +x, then +y (as the generators do)
    const d = sub(p1, p0);
    const swap = o.kind === "column" ? d[2] < 0 : Math.abs(d[0]) > TOL ? d[0] < 0 : Math.abs(d[1]) > TOL ? d[1] < 0 : d[2] < 0;
    const [a, b] = swap ? [p1, p0] : [p0, p1];
    const me = (dir: Vec3) => [{ type: o.kind as Element["type"], dir }];
    const i = jointAt(m, a, rep, me(sub(b, a))), j = jointAt(m, b, rep, me(sub(a, b)));
    if (i === j) { rep.short++; continue; }
    let P = points(m);
    const A = P.get(i)!, B = P.get(j)!, L = dist(A, B);
    // crossings with members, then the joints on the line
    const cross = m.elements.flatMap((e) => { const c = crossing(A, B, P.get(e.i)!, P.get(e.j)!); return c ? [c] : []; });
    if (o.connect) for (const c of cross) jointAt(m, c, rep, me(sub(b, a)));
    P = points(m);
    const forced = ends.filter((p) => along(p, A, B) !== null);
    // a member lying on the line: its ends are joints, so that the common part is not made twice
    const onLine = (p: Vec3) => { const s = dot(sub(p, A), sub(B, A)) / (L * L); return dist(p, lerp(A, B, s)) <= TOL; };
    for (const e of m.elements) {
      const c = P.get(e.i)!, q = P.get(e.j)!;
      if (onLine(c) && onLine(q)) forced.push(...[c, q].filter((p) => along(p, A, B) !== null));
    }
    if (o.kind === "column") for (const l of levelsOf(m)) {
      const t = (l.z - A[2]) / (B[2] - A[2]);
      if (t * L > TOL && (1 - t) * L > TOL) forced.push(lerp(A, B, t));
    }
    for (const p of forced) jointAt(m, p, rep, []);
    P = points(m);
    const used = usedNodes(m), must = new Set(forced.map((p) => m.nodes.find((n) => dist(P.get(n.id)!, p) <= TOL)!.id));
    const on = m.nodes.flatMap((n) => { const s = along(P.get(n.id)!, A, B); return s === null ? [] : [{ id: n.id, s }]; });
    const cuts = on.filter((c) => must.has(c.id) || (o.connect && used.has(c.id))).sort((x, y) => x.s - y.s);
    if (!o.connect) rep.passed += cross.length + on.filter((c) => used.has(c.id) && !must.has(c.id)).length;
    // parts between the joints, with the buckling lengths of the drawn line
    const R = localAxes(A, B).R, floors = new Set(levelsOf(m).map((l) => l.z));
    const chain = [{ id: i, s: 0, y: true, z: true }, ...cuts.map((c) => {
      const floor = o.kind === "column" && [...floors].some((z) => Math.abs(z - P.get(c.id)![2]) <= TOL);
      return { ...c, ...(floor ? { y: true, z: true } : braced(o.kind, R, membersAt(m, P, c.id))) };
    }), { id: j, s: L, y: true, z: true }];
    const span = (k: number, ax: "y" | "z") => {
      let lo = k, hi = k + 1;
      while (!chain[lo][ax]) lo--;
      while (!chain[hi][ax]) hi++;
      return chain[hi].s - chain[lo].s;
    };
    const ids = new Set(m.elements.map((e) => e.id));
    const pairs = new Set(m.elements.map((e) => [e.i, e.j].sort().join("|")));
    for (let k = 0; k + 1 < chain.length; k++) {
      const ni = chain[k].id, nj = chain[k + 1].id, l = chain[k + 1].s - chain[k].s;
      if (pairs.has([ni, nj].sort().join("|"))) { rep.duplicates++; continue; }
      const id = freeId(ids, PREFIX[o.kind]);
      ids.add(id);
      const level = levelAt(m, Math.max(P.get(ni)![2], P.get(nj)![2]));
      const e: Element = { id, type: o.kind, role: o.role, i: ni, j: nj, section: o.section, ...(level !== undefined ? { level } : {}), label: "Drawn by hand" };
      const first = k === 0, last = k + 2 === chain.length;
      if (o.kind === "truss" || o.kind === "brace") {
        // pin-ended line; parts of one line are continuous with each other, and one end keeps the torsion restrained
        if (first && last) e.truss = true;
        else e.releases = { i: first ? [...PIN_I] : FIXED(), j: last ? [0, 0, 0, 0, 1, 1] : FIXED() };
      } else if (o.pinned && o.kind === "beam" && (first || last)) {
        e.releases = { i: first ? [...PIN_I] : FIXED(), j: last ? (first ? [...PIN_J] : [0, 0, 0, 0, 1, 1]) : FIXED() };
      }
      const Ly = span(k, "y"), Lz = span(k, "z"), design: NonNullable<Element["design"]> = {};
      if (Ly > l + TOL) design.Ky = Ly / l;
      if (Lz > l + TOL) { design.Kz = Lz / l; design.Lb = Lz; }
      if (Object.keys(design).length) e.design = design;
      m.elements.push(e);
      rep.added.push(id);
    }
    if (o.kind === "column" && o.base && o.base !== "none" && A[2] <= baseLevel(m) + TOL && !m.supports.some((s) => s.node === i)) {
      m.supports.push(newSupport(m, i, o.base));
      rep.supports.push(i);
    }
  }
  return rep;
}

/** Support with the footing size that most columns of the model have. */
function newSupport(m: Model, node: string, type: "fixed" | "pinned") {
  const count = new Map<string, number>();
  for (const s of m.supports) if (s.footing) { const { B, L, t } = s.footing, k = JSON.stringify({ B, L, t }); count.set(k, (count.get(k) ?? 0) + 1); }
  const most = [...count].sort((a, b) => b[1] - a[1])[0]?.[0];
  const start = (m.generator?.footing ?? null) as { B: number; L: number; t: number } | null;
  const size = most ? JSON.parse(most) : start ? { B: start.B, L: start.L, t: start.t } : { B: 2, L: 2, t: 0.6 };
  const grid = m.nodes.find((n) => n.id === node)?.grid;
  return { node, type, footing: { ...size, type: "isolated", label: `Footing ${grid || node}` } };
}

/** Nodes that something is connected to. */
export function usedNodes(m: Model) {
  return new Set([...m.elements.flatMap((e) => [e.i, e.j]), ...m.supports.map((s) => s.node), ...m.slabs.flatMap((s) => s.corners), ...(m.walls ?? []).flatMap((w) => w.corners)]);
}

/** Delete members with their loads, and the joints and supports that only they used. */
export function removeMembers(m: Model, ids: Iterable<string>) {
  const gone = new Set(ids), at = new Set(m.elements.filter((e) => gone.has(e.id)).flatMap((e) => [e.i, e.j]));
  m.elements = m.elements.filter((e) => !gone.has(e.id));
  const supports = m.supports;
  m.supports = [];
  const used = usedNodes(m);
  const free = (n?: string) => !!n && at.has(n) && !used.has(n);
  m.supports = supports.filter((s) => !free(s.node));
  m.nodes = m.nodes.filter((n) => !free(n.id));
  m.loads = m.loads.filter((l) => !(l.element && gone.has(l.element)) && !free(l.node));
}

/* ------------------------------------------------------------------ joints that need a look */
/** Joints on the line of a member that they are not joined to: they look connected, but no force passes. */
export function touching(m: Model): { node: string; element: string }[] {
  const P = points(m), used = new Set([...m.elements.flatMap((e) => [e.i, e.j]), ...m.supports.map((s) => s.node)]);
  const N = m.nodes.filter((n) => used.has(n.id));
  const out: { node: string; element: string }[] = [];
  for (const e of m.elements) {
    const a = P.get(e.i), b = P.get(e.j);
    if (!a || !b) continue;
    const lo = a.map((v, k) => Math.min(v, b[k]) - TOL), hi = a.map((v, k) => Math.max(v, b[k]) + TOL);
    for (const n of N) {
      if (n.x < lo[0] || n.x > hi[0] || n.y < lo[1] || n.y > hi[1] || n.z < lo[2] || n.z > hi[2] || n.id === e.i || n.id === e.j) continue;
      if (along([n.x, n.y, n.z], a, b) !== null) out.push({ node: n.id, element: e.id });
    }
  }
  return out;
}

/** Join every joint of `touching` to the member it lies on. Returns how many were joined. */
export function joinTouching(m: Model): number {
  let n = 0;
  for (let list = touching(m); list.length && n < 10000; list = touching(m)) {
    const { node, element } = list[0];
    splitMember(m, element, node, membersAt(m, points(m), node));
    n++;
  }
  return n;
}

/** Member ends that nothing else is connected to: right for a cantilever, a gap otherwise. */
export function looseEnds(m: Model): string[] {
  const n = new Map<string, number>();
  for (const e of m.elements) for (const x of [e.i, e.j]) n.set(x, (n.get(x) ?? 0) + 1);
  const held = new Set([...m.supports.map((s) => s.node), ...m.slabs.flatMap((s) => s.corners), ...(m.walls ?? []).flatMap((w) => w.corners)]);
  return [...n].filter(([k, v]) => v === 1 && !held.has(k)).map(([k]) => k);
}

/* ------------------------------------------------------------------ sketch lines */
export function addSketch(m: Model, a: Vec3, b: Vec3): string | null {
  const same = (l: { a: Vec3; b: Vec3 }) => (dist(l.a, a) <= TOL && dist(l.b, b) <= TOL) || (dist(l.a, b) <= TOL && dist(l.b, a) <= TOL);
  if (dist(a, b) < MIN_LENGTH || m.sketch?.some(same)) return null;
  const id = freeId(new Set((m.sketch ?? []).map((l) => l.id)), "SK");
  (m.sketch ??= []).push({ id, a: clean(a), b: clean(b) });
  return id;
}

export function dropSketch(m: Model, ids: string[]) {
  const gone = new Set(ids), left = (m.sketch ?? []).filter((l) => !gone.has(l.id));
  if (left.length) m.sketch = left; else delete m.sketch;
}

/** Material that new sections of this kind start with: the one that the sections of the model use, else the usual one of the standard. */
export function startMaterial(m: Model, kind: "steel" | "concrete"): string {
  const of = (k: string) => m.materials[k]?.kind === kind;
  const used: Record<string, number> = {};
  for (const s of Object.values(m.sections)) if (of(s.material)) used[s.material] = (used[s.material] ?? 0) + 1;
  const usual = { TH: ["TH-fc240", "SS400"], ASCE7: ["C30/37", "A992"] }[m.settings.standard] ?? ["C30/37", "S355"];
  return Object.entries(used).sort((a, b) => b[1] - a[1])[0]?.[0] ?? [usual[kind === "concrete" ? 0 : 1], ...Object.keys(m.materials)].find(of) ?? Object.keys(m.materials)[0] ?? "";
}

/** Starting steel sizes (not designed) for members that a model has none of; the same as in backend/structural/blank.py. */
const H200 = { id: "SBM", shape: "I", fab: "rolled", h: 0.2, bf: 0.1, tw: 0.0055, tf: 0.008, catalog: "H 200x100x5.5x8" } as const;
const STARTERS: Record<string, { id: string } & Partial<Section>> = {
  column: { id: "SCOL", shape: "I", fab: "rolled", h: 0.15, bf: 0.15, tw: 0.007, tf: 0.01, catalog: "H 150x150x7x10" },
  main: H200, secondary: H200, rafter: H200,
  brace: { id: "BR", shape: "pipe", fab: "cold", d: 0.0605, t: 0.0032, catalog: "CHS 60.5x3.2" },
  chord: { id: "CH", shape: "box", fab: "cold", h: 0.075, b: 0.075, t: 0.0032, catalog: "SHS 75x75x3.2" },
  web: { id: "WEB", shape: "box", fab: "cold", h: 0.05, b: 0.05, t: 0.0023, catalog: "SHS 50x50x2.3" },
  purlin: { id: "PUR", shape: "lipchannel", fab: "cold", h: 0.1, b: 0.05, c: 0.02, t: 0.0023, catalog: "LC 100x50x20x2.3" },
};
export function starter(m: Model, role: string): Section {
  const { id: _id, ...dims } = STARTERS[role] ?? H200, material = startMaterial(m, "steel");
  return { ...dims, material, name: `${dims.catalog} ${material}` } as Section;
}

/**
 * The section to draw with until another one is chosen: the one most used for this kind and role, else the start section of a blank
 * model, else (main and secondary beams) the one of the other beams, else a starting steel size (`isNew`: it is added to the model
 * with the first member).
 */
export function startSection(m: Model, kind: MemberKind, role: string): { id: string; section?: Section; isNew?: boolean } {
  const most = (f: (e: Element) => boolean) => {
    const c: Record<string, number> = {};
    for (const e of m.elements) if (f(e) && m.sections[e.section]) c[e.section] = (c[e.section] ?? 0) + 1;
    return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0];
  };
  const preset = m.generator?.type === "blank" ? (m.generator.sections as Record<string, string> | undefined)?.[role] : undefined;
  const has = most((e) => e.type === kind && e.role === role) ?? (preset && m.sections[preset] ? preset : undefined)
    ?? (role === "main" || role === "secondary" ? most((e) => e.type === "beam" && (e.role === "main" || e.role === "secondary")) : undefined);
  if (has) return { id: has, section: m.sections[has] };
  const section = starter(m, role), root = (STARTERS[role] ?? H200).id;
  const same = Object.keys(m.sections).find((k) => m.sections[k].catalog === section.catalog && m.sections[k].material === section.material);
  if (same) return { id: same, section: m.sections[same] };
  let id = root;
  for (let k = 2; m.sections[id]; k++) id = `${root}-${k}`;
  return { id, isNew: true, section };
}

/* ------------------------------------------------------------------ working plane and snapping */
/** Indices of the two directions in the plane and of its normal. */
export const planeAxes = (p: Plane): [number, number, number] => (p.kind === "x" ? [1, 2, 0] : p.kind === "y" ? [0, 2, 1] : [0, 1, 2]);
export const inPlane = (p: Plane, q: Vec3) => p.kind === "free" || Math.abs(q[planeAxes(p)[2]] - p.at) <= TOL;

const unique = (v: number[]) => [...new Set(v.map(r6))].sort((a, b) => a - b);

/** Grid lines and levels to draw on; without a grid (DXF imports): the lines of the columns and the heights of the joints. */
export function planeLines(m: Model) {
  const P = points(m);
  const cols = m.elements.filter((e) => e.type === "column").map((e) => P.get(e.i)!).filter(Boolean);
  const g = m.grid;
  const name = (v: number) => ({ name: "", pos: v });
  return {
    x: g?.x.length ? g.x : unique(cols.map((p) => p[0])).slice(0, 60).map(name),
    y: g?.y.length ? g.y : unique(cols.map((p) => p[1])).slice(0, 60).map(name),
    z: g?.levels.length ? g.levels.map((l) => ({ name: l.name, pos: l.z })).sort((a, b) => a.pos - b.pos) : unique(m.nodes.map((n) => n.z)).slice(0, 60).map(name),
  };
}

export interface Snap {
  p: Vec3;
  /** node, grid crossing, end or middle of a line, crossing of two members, foot of the perpendicular, on a member, on a grid line,
   *  on the step grid, or none of these */
  kind: "node" | "grid" | "end" | "mid" | "cross" | "perp" | "member" | "line" | "step" | "free";
  ref?: string;
  /** distance from the nearer end of the member, for "member" */
  from?: number;
}

interface Seg { id: string; a: Vec3; b: Vec3 }
export interface SnapIndex { plane: Plane; nodes: { id: string; p: Vec3 }[]; ends: Vec3[]; segs: Seg[]; pierce: { id: string; p: Vec3 }[]; u: number[]; v: number[] }

/** Everything in the working plane that a line can be attached to. */
export function snapIndex(m: Model, plane: Plane): SnapIndex {
  const P = points(m), segs: Seg[] = [], pierce: { id: string; p: Vec3 }[] = [], ends: Vec3[] = [];
  const add = (id: string, a: Vec3, b: Vec3, member: boolean) => {
    if (inPlane(plane, a) && inPlane(plane, b)) segs.push({ id, a, b });
    else if (member && plane.kind !== "free") {
      const n = planeAxes(plane)[2], t = (plane.at - a[n]) / (b[n] - a[n]);
      if (t > 1e-9 && t < 1 - 1e-9) pierce.push({ id, p: clean(lerp(a, b, t)) });
    }
  };
  for (const e of m.elements) { const a = P.get(e.i), b = P.get(e.j); if (a && b) add(e.id, a, b, true); }
  for (const l of m.sketch ?? []) { add(l.id, l.a, l.b, false); for (const q of [l.a, l.b]) if (inPlane(plane, q)) ends.push(q); }
  const lines = planeLines(m), [iu, iv] = planeAxes(plane);
  const pos = (k: number) => (plane.kind === "free" ? [] : [lines.x, lines.y, lines.z][k].map((l) => l.pos));
  return { plane, nodes: m.nodes.map((n) => ({ id: n.id, p: P.get(n.id)! })).filter((n) => inPlane(plane, n.p)), ends, segs, pierce, u: pos(iu), v: pos(iv) };
}

export interface SnapOptions {
  /** steps of the length (m); 0 = no steps */
  step: number;
  /** keep the line along the two directions of the plane (joints and grid crossings still attract it) */
  ortho: boolean;
  /** only points straight along the plane from the start (walls): nothing beside that line attracts the cursor */
  strict?: boolean;
  /** catch distance on the screen */
  px?: number;
}

/** Steps counted from the grid line before the point, so that distances from a grid line are round. */
function stepFrom(v: number, lines: number[], step: number) {
  if (!step) return v;
  const base = [...lines].reverse().find((l) => l <= v + 1e-9) ?? lines[0] ?? 0;
  return base + Math.round((v - base) / step) * step;
}

/**
 * The point meant by the cursor. `raw` = cursor on the working plane (null: free 3D, or the plane is seen edge-on), `ray` = line of
 * sight, `screen` = position of a point on the screen in px. Order: joints and line ends, grid crossings, middles and crossings
 * of members, on a member, on a grid line, steps.
 */
export function snap(ix: SnapIndex, raw: Vec3 | null, cursor: [number, number], screen: (p: Vec3) => [number, number] | null,
  ray: { o: Vec3; d: Vec3 }, start: Vec3 | null, o: SnapOptions): Snap | null {
  const px = o.px ?? 12;
  const off = (p: Vec3) => { const s = screen(p); return s ? Math.hypot(s[0] - cursor[0], s[1] - cursor[1]) : Infinity; };
  const [iu, iv, n] = planeAxes(ix.plane), strict = !!o.strict && !!start && ix.plane.kind !== "free";
  const ok = (p: Vec3) => !strict || (Math.abs(p[iu] - start![iu]) <= TOL) !== (Math.abs(p[iv] - start![iv]) <= TOL);
  const nearest = <T,>(list: T[], at: (x: T) => Vec3): T | null => {
    let best: T | null = null, d = px;
    for (const x of list) { const q = off(at(x)); if (q < d && ok(at(x))) { d = q; best = x; } }
    return best;
  };
  const node = nearest(ix.nodes, (n) => n.p);
  if (node) return { p: node.p, kind: "node", ref: node.id };
  const end = nearest(ix.ends, (p) => p);
  if (end) return { p: end, kind: "end" };
  const free = ix.plane.kind === "free";
  if (!free && !raw) return null;
  const at = (u: number, v: number): Vec3 => { const p: Vec3 = [0, 0, 0]; p[iu] = u; p[iv] = v; p[n] = free ? 0 : (ix.plane as { at: number }).at; return clean(p); };
  if (raw) {
    const near = (list: number[], k: number) => list.reduce<number | null>((b, v) => (b === null || Math.abs(v - raw[k]) < Math.abs(b - raw[k]) ? v : b), null);
    const gu = near(ix.u, iu), gv = near(ix.v, iv);
    if (gu !== null && gv !== null && off(at(gu, gv)) < px && ok(at(gu, gv))) return { p: at(gu, gv), kind: "grid" };
  }
  // members under the cursor: nearest point to the line of sight
  const far: Vec3 = [ray.o[0] + ray.d[0], ray.o[1] + ray.d[1], ray.o[2] + ray.d[2]];
  const under = ix.segs.flatMap((s) => {
    const q = closest(s.a, s.b, ray.o, far);
    if (!q) return [];
    const t = Math.min(1, Math.max(0, q[0])), p = lerp(s.a, s.b, t), d = off(p);
    return d < px ? [{ s, t, p, d }] : [];
  }).sort((a, b) => a.d - b.d);
  const mid = nearest(under, (q) => lerp(q.s.a, q.s.b, 0.5));
  if (mid) return { p: clean(lerp(mid.s.a, mid.s.b, 0.5)), kind: "mid", ref: mid.s.id };
  for (const q of under.slice(1, 4)) {
    const c = closest(under[0].s.a, under[0].s.b, q.s.a, q.s.b);
    if (c && c[2] <= TOL && c[0] >= 0 && c[0] <= 1 && c[1] >= 0 && c[1] <= 1 && off(lerp(under[0].s.a, under[0].s.b, c[0])) < px && ok(lerp(under[0].s.a, under[0].s.b, c[0])))
      return { p: clean(lerp(under[0].s.a, under[0].s.b, c[0])), kind: "cross", ref: under[0].s.id };
  }
  const hole = nearest(ix.pierce, (q) => q.p);
  if (hole) return { p: hole.p, kind: "member", ref: hole.id };

  if (raw && start && (o.ortho || strict) && inPlane(ix.plane, start)) {
    // straight along the nearer direction from the start: stop at members and grid lines on the way, else at round lengths
    const alongU = Math.abs(raw[iu] - start[iu]) >= Math.abs(raw[iv] - start[iv]);
    const k = alongU ? iu : iv, w = alongU ? start[iv] : start[iu];
    const on = (v: number) => (alongU ? at(v, w) : at(w, v));
    const stops: { v: number; kind: Snap["kind"]; ref?: string }[] = (alongU ? ix.u : ix.v).map((v) => ({ v, kind: "line" as const }));
    const c0 = on(start[k] - 1e4), c1 = on(start[k] + 1e4);
    for (const s of ix.segs) {
      const q = closest(s.a, s.b, c0, c1);
      if (q && q[2] <= TOL && q[0] >= -1e-9 && q[0] <= 1 + 1e-9) stops.push({ v: lerp(s.a, s.b, q[0])[k], kind: "member", ref: s.id });
    }
    const here = on(raw[k]), hs = screen(here);
    const gap = (v: number) => { const s = screen(on(v)); return s && hs ? Math.hypot(s[0] - hs[0], s[1] - hs[1]) : Infinity; };
    const stop = stops.filter((s) => gap(s.v) < px).sort((a, b) => (a.kind === b.kind ? 0 : a.kind === "member" ? -1 : 1) || gap(a.v) - gap(b.v))[0];
    if (stop) return { p: on(stop.v), kind: stop.kind, ref: stop.ref };
    const l = raw[k] - start[k];
    return { p: on(start[k] + (o.step ? Math.round(l / o.step) * o.step : l)), kind: o.step ? "step" : "free" };
  }

  if (under.length) {
    const { s, t } = under[0], L = dist(s.a, s.b), d = sub(s.b, s.a);
    if (start) {
      const f = dot(sub(start, s.a), d) / (L * L), foot = lerp(s.a, s.b, f);
      if (f > 0 && f < 1 && dist(foot, start) > TOL && off(foot) < px) return { p: clean(foot), kind: "perp", ref: s.id };
    }
    const near = t <= 0.5 ? t * L : (1 - t) * L, len = o.step ? Math.min(Math.round(near / o.step) * o.step, L) : near;
    return { p: clean(lerp(s.a, s.b, t <= 0.5 ? len / L : 1 - len / L)), kind: "member", ref: s.id, from: len };
  }
  if (!raw) return null;
  const lineU = ix.u.find((v) => off(at(v, raw[iv])) < px), lineV = ix.v.find((v) => off(at(raw[iu], v)) < px);
  const p = at(lineU ?? stepFrom(raw[iu], ix.u, o.step), lineV ?? stepFrom(raw[iv], ix.v, o.step));
  return { p, kind: lineU !== undefined || lineV !== undefined ? "line" : o.step ? "step" : "free" };
}
