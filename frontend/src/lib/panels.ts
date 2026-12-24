/**
 * Drawing slabs and walls as rectangles: turning a rectangle into panels between the beams, and masonry walls into line loads.
 * Pure functions on the model (no screen code): tested in frontend/tests/panels.test.ts, rules in docs/conventions.md.
 */
import type { Pair } from "./lang";
import { baseLevel, clean, dist, freeId, gridName, levelAt, levelsOf, planeAxes, points, TOL, usedNodes } from "./draw";
import type { PanelKind, Plane } from "./draw";
import type { Element, Load, Model, Vec3 } from "./types";

/** Shortest side of a drawn panel: the smallest shell element of the analysis. */
export const MIN_SIDE = 0.1;
export const KG = 9.80665e-3;     // kN per kg

/** Rectangle across the global axis n at the position `at`; lo and hi in the other two axes, in ascending order (u, v). */
export interface Rect { n: 0 | 1 | 2; at: number; lo: [number, number]; hi: [number, number] }
interface Seg { along: 0 | 1; pos: number; lo: number; hi: number }

const uv = (n: number): [number, number] => (n === 0 ? [1, 2] : n === 1 ? [0, 2] : [0, 1]);
export const at3 = (r: Pick<Rect, "n" | "at">, u: number, v: number): Vec3 => { const p: Vec3 = [0, 0, 0], [a, b] = uv(r.n); p[a] = u; p[b] = v; p[r.n] = r.at; return clean(p); };
export const corners = (r: Rect): Vec3[] => [at3(r, r.lo[0], r.lo[1]), at3(r, r.hi[0], r.lo[1]), at3(r, r.hi[0], r.hi[1]), at3(r, r.lo[0], r.hi[1])];
export const sides = (r: Rect): [number, number] => [r.hi[0] - r.lo[0], r.hi[1] - r.lo[1]];
const area = (r: Rect) => sides(r)[0] * sides(r)[1];
const ok = (r: Rect) => sides(r)[0] >= MIN_SIDE - TOL && sides(r)[1] >= MIN_SIDE - TOL;

/** Rectangle between two opposite corners on a working plane; null when it is too small. */
export function rectOn(plane: Plane, a: Vec3, b: Vec3): Rect | null {
  if (plane.kind === "free") return null;
  const [u, v, n] = planeAxes(plane);
  const r: Rect = { n: n as 0 | 1 | 2, at: plane.at, lo: [Math.min(a[u], b[u]), Math.min(a[v], b[v])], hi: [Math.max(a[u], b[u]), Math.max(a[v], b[v])] };
  return ok(r) ? r : null;
}

/** Upright rectangle over a line of a floor plan, between two heights; null when the line does not run along x or y. */
export function wallOn(a: Vec3, b: Vec3, z0: number, z1: number): Rect | null {
  const n = Math.abs(a[1] - b[1]) <= TOL ? 1 : Math.abs(a[0] - b[0]) <= TOL ? 0 : null;
  if (n === null) return null;
  const u = n === 1 ? 0 : 1;
  const r: Rect = { n, at: a[n], lo: [Math.min(a[u], b[u]), Math.min(z0, z1)], hi: [Math.max(a[u], b[u]), Math.max(z0, z1)] };
  return ok(r) ? r : null;
}

/** The rectangle that four corners make, or null when they are not a rectangle along the global axes. */
export function rectOf(c: (Vec3 | undefined)[]): Rect | null {
  if (c.length !== 4 || c.some((p) => !p)) return null;
  const P = c as Vec3[], min = [0, 1, 2].map((k) => Math.min(...P.map((p) => p[k]))), max = [0, 1, 2].map((k) => Math.max(...P.map((p) => p[k])));
  const flat = [0, 1, 2].filter((k) => max[k] - min[k] <= TOL);
  if (flat.length !== 1) return null;
  const n = flat[0] as 0 | 1 | 2, [u, v] = uv(n);
  if (!P.every((p) => [u, v].every((k) => Math.min(Math.abs(p[k] - min[k]), Math.abs(p[k] - max[k])) <= TOL))) return null;
  return { n, at: min[n], lo: [min[u], min[v]], hi: [max[u], max[v]] };
}

const samePlane = (a: Rect, b: Rect) => a.n === b.n && Math.abs(a.at - b.at) <= TOL;

/** What is left of r outside b: up to four rectangles. */
export function subtract(r: Rect, b: Rect): Rect[] {
  if (!samePlane(r, b) || [0, 1].some((k) => b.hi[k] <= r.lo[k] + TOL || b.lo[k] >= r.hi[k] - TOL)) return [r];
  const out: Rect[] = [], put = (lo: [number, number], hi: [number, number]) => { const q = { ...r, lo, hi }; if (ok(q)) out.push(q); };
  const v0 = Math.max(r.lo[1], b.lo[1]), v1 = Math.min(r.hi[1], b.hi[1]);
  put([r.lo[0], r.lo[1]], [r.hi[0], v0]);
  put([r.lo[0], v1], [r.hi[0], r.hi[1]]);
  put([r.lo[0], v0], [b.lo[0], v1]);
  put([b.hi[0], v0], [r.hi[0], v1]);
  return out;
}

/** Length of [lo, hi] that the segments on the line cover. */
function covered(segs: { lo: number; hi: number }[], lo: number, hi: number) {
  let sum = 0, x = lo;
  for (const s of [...segs].sort((a, b) => a.lo - b.lo)) {
    const a = Math.max(s.lo, x), b = Math.min(s.hi, hi);
    if (b > a) { sum += b - a; x = b; }
  }
  return sum;
}

/** Divide a rectangle along every line that runs from one side of it to the other (then the parts, in the same way). */
export function divide(r: Rect, segs: Seg[]): Rect[] {
  for (const along of [0, 1] as const) {
    const k = 1 - along;                                       // a line along u has a constant v
    const at = [...new Set(segs.filter((s) => s.along === along && s.pos > r.lo[k] + MIN_SIDE - TOL && s.pos < r.hi[k] - MIN_SIDE + TOL).map((s) => s.pos))];
    for (const p of at) {
      const on = segs.filter((s) => s.along === along && Math.abs(s.pos - p) <= TOL);
      if (covered(on, r.lo[along], r.hi[along]) < r.hi[along] - r.lo[along] - 2 * TOL) continue;
      const a: Rect = { ...r, lo: [...r.lo], hi: [...r.hi] }, b: Rect = { ...r, lo: [...r.lo], hi: [...r.hi] };
      a.hi[k] = p; b.lo[k] = p;
      return [...divide(a, segs), ...divide(b, segs)];
    }
  }
  return [r];
}

/** Beams and columns in the plane of the rectangle that run along its sides. */
function frameLines(m: Model, r: Rect): Seg[] {
  const P = points(m), [u, v] = uv(r.n), out: Seg[] = [];
  for (const e of m.elements) {
    const a = P.get(e.i), b = P.get(e.j);
    if (!a || !b || e.truss || !(e.type === "beam" || e.type === "column") || Math.abs(a[r.n] - r.at) > TOL || Math.abs(b[r.n] - r.at) > TOL) continue;
    if (Math.abs(a[v] - b[v]) <= TOL) out.push({ along: 0, pos: a[v], lo: Math.min(a[u], b[u]), hi: Math.max(a[u], b[u]) });
    else if (Math.abs(a[u] - b[u]) <= TOL) out.push({ along: 1, pos: a[u], lo: Math.min(a[v], b[v]), hi: Math.max(a[v], b[v]) });
  }
  return out;
}

/** Top and bottom edges of the walls in the plane of a floor. */
function wallLines(m: Model, r: Rect): Seg[] {
  const P = points(m);
  return (m.walls ?? []).flatMap((w): Seg[] => {
    const q = rectOf(w.corners.map((c) => P.get(c)));
    if (!q || q.n === 2 || (Math.abs(q.lo[1] - r.at) > TOL && Math.abs(q.hi[1] - r.at) > TOL)) return [];
    return [{ along: q.n === 1 ? 0 : 1, pos: q.at, lo: q.lo[0], hi: q.hi[0] }];
  });
}

const cutter = (panels: { corners: string[] }[], m: Model) => { const P = points(m); return panels.flatMap((p) => rectOf(p.corners.map((c) => P.get(c))) ?? []); };

/** Area that a convex four-sided panel in the same plane has in common with the rectangle. */
function commonArea(r: Rect, c: Vec3[]) {
  if (c.some((p) => Math.abs(p[r.n] - r.at) > TOL)) return 0;
  const [u, v] = uv(r.n);
  let q = c.map((p) => [p[u], p[v]]);
  for (const [k, lim, s] of [[0, r.lo[0], 1], [0, r.hi[0], -1], [1, r.lo[1], 1], [1, r.hi[1], -1]] as const) {
    const out: number[][] = [];
    q.forEach((a, i) => {
      const b = q[(i + 1) % q.length], da = s * (a[k] - lim), db = s * (b[k] - lim);
      if (da >= 0) out.push(a);
      if (da * db < 0) { const t = da / (da - db); out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); }
    });
    q = out;
  }
  return Math.abs(q.reduce((s, a, i) => { const b = q[(i + 1) % q.length]; return s + a[0] * b[1] - b[0] * a[1]; }, 0)) / 2;
}

/** Panels of the same kind that the rectangle runs into and that it cannot be cut around (not rectangles along the axes). */
function blockers(m: Model, r: Rect, panels: { id: string; corners: string[] }[]) {
  const P = points(m);
  return panels.filter((p) => { const c = p.corners.map((x) => P.get(x)); return !c.some((x) => !x) && !rectOf(c) && commonArea(r, c as Vec3[]) > 1e-3; }).map((p) => p.id);
}

/** Id of the node at p. A new one does not divide the members there: the shell mesh joins a panel to all that touches it. */
function cornerAt(m: Model, p: Vec3): string {
  const has = m.nodes.find((n) => dist([n.x, n.y, n.z], p) <= TOL);
  if (has) return has.id;
  const id = freeId(new Set(m.nodes.map((n) => n.id)), "N"), [x, y, z] = clean(p), level = levelAt(m, z), grid = gridName(m, p);
  m.nodes.push({ id, x, y, z, ...(level !== undefined ? { level } : {}), ...(grid ? { grid } : {}) });
  return id;
}

/** Shell analysis with a mesh fit for beams, unless the model says otherwise. */
function shellSettings(m: Model) {
  if (m.settings.slab_model === undefined && !m.slabs.length) m.settings.slab_model = "shell";
  if (m.settings.mesh_size === undefined) { m.settings.mesh_size = 0.5; m.settings.mesh_grading = true; }
}

const g3 = (v: number) => String(+v.toFixed(3));

export interface PanelReport {
  added: string[];
  /** m² left out because there is a panel already */
  already: number;
  blocked: string[];
  /** sides of the new slabs that no beam and no wall runs along (counted once where two panels meet) */
  open: number;
}

/** Slab from a rectangle: one panel between the beams and walls that run through it. Where there is a slab already, nothing is added. */
export function addSlabs(m: Model, r: Rect, o: { t: number; material: string; loads?: { case: string; q: number; label: string }[] }): PanelReport {
  const rep: PanelReport = { added: [], already: 0, blocked: blockers(m, r, m.slabs), open: 0 };
  if (rep.blocked.length) return rep;
  const lines = [...frameLines(m, r), ...wallLines(m, r)], old = cutter(m.slabs, m);
  const parts = old.reduce((list, b) => list.flatMap((q) => subtract(q, b)), divide(r, lines));
  rep.already = area(r) - parts.reduce((s, q) => s + area(q), 0);
  if (!parts.length) return rep;
  shellSettings(m);
  const ids = new Set(m.slabs.map((s) => s.id)), open = new Set<string>();
  for (const q of parts) {
    const id = freeId(ids, "S"), level = levelAt(m, q.at);
    ids.add(id);
    m.slabs.push({ id, corners: corners(q).map((c) => cornerAt(m, c)), thickness: o.t, density: m.materials[o.material]?.density ?? 25, material: o.material, span_type: "auto",
      ...(level !== undefined ? { level } : {}), label: `Slab ${level === undefined ? `z=${g3(q.at)}` : `L${level}`} x[${g3(q.lo[0])},${g3(q.hi[0])}] y[${g3(q.lo[1])},${g3(q.hi[1])}]` });
    rep.added.push(id);
    for (const along of [0, 1] as const) for (const pos of [q.lo[1 - along], q.hi[1 - along]]) {
      const on = lines.filter((s) => s.along === along && Math.abs(s.pos - pos) <= TOL);
      if (covered(on, q.lo[along], q.hi[along]) < 0.95 * (q.hi[along] - q.lo[along])) open.add([along, pos, q.lo[along], q.hi[along]].map((x) => g3(x)).join());
    }
  }
  rep.open = open.size;
  for (const l of o.loads ?? []) if (l.q) m.loads.push({ case: l.case, kind: "area", slabs: [...rep.added], q: l.q, label: l.label });
  return rep;
}

/** Concrete wall from an upright rectangle: one panel per storey between the columns and beams in its plane. */
export function addWalls(m: Model, r: Rect, o: { t: number; material: string; base: "fixed" | "pinned" | "none" }): PanelReport & { ground: number } {
  const walls = (m.walls ??= []), rep = { added: [] as string[], already: 0, blocked: blockers(m, r, walls), open: 0, ground: 0 };
  if (rep.blocked.length) return rep;
  const low = baseLevel(m) + TOL;
  const floors: Seg[] = levelsOf(m).map((l) => ({ along: 0, pos: l.z, lo: r.lo[0], hi: r.hi[0] }));
  const parts = cutter(walls, m).reduce((list, b) => list.flatMap((q) => subtract(q, b)), divide(r, [...floors, ...frameLines(m, r)]));
  rep.already = area(r) - parts.reduce((s, q) => s + area(q), 0);
  if (!parts.length) return rep;
  shellSettings(m);
  const ids = new Set(walls.map((w) => w.id));
  for (const q of parts) {
    const id = freeId(ids, "W"), level = levelAt(m, q.hi[1]), ground = q.lo[1] <= low;
    ids.add(id);
    walls.push({ id, corners: corners(q).map((c) => cornerAt(m, c)), thickness: o.t, material: o.material, density: m.materials[o.material]?.density ?? 25,
      ...(level !== undefined ? { level } : {}), base_support: ground && o.base !== "none" ? o.base : null,
      label: `Wall ${q.n === 0 ? "x" : "y"}=${g3(q.at)} ${q.n === 0 ? "y" : "x"}[${g3(q.lo[0])},${g3(q.hi[0])}] z[${g3(q.lo[1])},${g3(q.hi[1])}]` });
    rep.added.push(id);
    if (ground && o.base !== "none") rep.ground++;
  }
  return rep;
}

/** Delete slabs and walls with their loads, and the joints that only they used. */
export function removePanels(m: Model, ids: Iterable<string>) {
  const gone = new Set(ids), dead = [...m.slabs, ...(m.walls ?? [])].filter((p) => gone.has(p.id)), at = new Set(dead.flatMap((p) => p.corners));
  m.slabs = m.slabs.filter((s) => !gone.has(s.id));
  if (m.walls) m.walls = m.walls.filter((w) => !gone.has(w.id));
  const used = usedNodes(m), free = (n?: string) => !!n && at.has(n) && !used.has(n);
  m.nodes = m.nodes.filter((n) => !free(n.id));
  m.loads = m.loads.filter((l) => !(l.kind === "nodal" && free(l.node)));
  dropAreaLoads(m, gone);
}

/** Take the area loads off some slabs (only the load number `only`, if given); the other slabs of the same load keep it. */
export function dropAreaLoads(m: Model, gone: Set<string>, only?: number) {
  m.loads = m.loads.flatMap((l, k) => {
    if (l.kind !== "area" || (only !== undefined && k !== only)) return [l];
    if (!l.slabs) return l.slab && gone.has(l.slab) ? [] : [l];
    const left = l.slabs.filter((s) => !gone.has(s));
    return left.length === l.slabs.length ? [l] : left.length ? [{ ...l, slabs: left }] : [];
  });
}

/** Thickness and material to start with: those that most panels of the model have, else a usual one (not designed). */
export function startPanel(m: Model, kind: PanelKind, concrete: string): { t: number; material: string; isNew: boolean } {
  const count = new Map<string, number>();
  for (const p of kind === "slab" ? m.slabs : m.walls ?? []) {
    if (kind === "slab" && /^(stair|landing)$/.test((p as { role?: string }).role ?? "")) continue;
    const k = JSON.stringify([p.thickness, p.material ?? concrete]);
    count.set(k, (count.get(k) ?? 0) + 1);
  }
  const most = [...count].sort((a, b) => b[1] - a[1])[0]?.[0];
  if (most) { const [t, material] = JSON.parse(most) as [number, string]; if (m.materials[material]) return { t, material, isNew: false }; }
  return { t: kind === "slab" ? 0.12 : 0.2, material: concrete, isNew: true };
}

/* ------------------------------------------------------------------ masonry walls: a load on the beam below */
export interface Masonry { key: string; name: string; label: Pair; t: number; /** kg per m² of wall; null = the user gives it */ kg: number | null }
/** Usual weights of Thai practice (starting values, can be changed; source in docs/conventions.md). */
export const MASONRY: Masonry[] = [
  { key: "brick10", name: "Half-brick wall 10 cm", label: ["อิฐมอญครึ่งแผ่น หนา 10 ซม.", "Half-brick wall, 10 cm"], t: 0.1, kg: 180 },
  { key: "brick20", name: "Full-brick wall 20 cm", label: ["อิฐมอญเต็มแผ่น หนา 20 ซม.", "Full-brick wall, 20 cm"], t: 0.2, kg: 360 },
  { key: "block10", name: "Concrete block wall 10 cm", label: ["คอนกรีตบล็อก หนา 10 ซม.", "Concrete block, 10 cm"], t: 0.1, kg: 150 },
  { key: "block15", name: "Concrete block wall 15 cm", label: ["คอนกรีตบล็อก หนา 15 ซม.", "Concrete block, 15 cm"], t: 0.15, kg: 180 },
  { key: "own", name: "Wall", label: ["อิฐมวลเบา / ผนังอื่น (ใส่น้ำหนักเอง)", "AAC block or other wall (give the weight)"], t: 0.1, kg: null },
];

export interface MasonryReport {
  /** kN put on beams, and the beams */
  total: number; beams: string[];
  /** length of wall that stands on the ground (no load on the structure), and that no beam carries */
  ground: number; missing: number;
  already: number;
}

/** Rectangles of the masonry walls on the members, from their loads: walls drawn, and (`drawn` false) wall loads of the house generator. */
export function masonryRects(m: Model): { element: string; rect: Rect; load: Load; drawn: boolean }[] {
  const P = points(m), E = new Map(m.elements.map((e) => [e.id, e]));
  return m.loads.flatMap((l) => {
    if (l.kind !== "dist" || !l.element || !l.points?.length) return [];
    const made = l.wall ? null : /^Wall \d+ kg\/m² × ([\d.]+) m high$/.exec(l.label ?? "");
    const wall = l.wall ?? (made ? { h: +made[1], z: 0 } : null), e = wall && E.get(l.element), a = e && P.get(e.i), b = e && P.get(e.j);
    if (!wall || !e || !a || !b) return [];
    const L = dist(a, b), f = l.relative ? L : 1, x0 = l.points[0][0] * f, x1 = l.points[l.points.length - 1][0] * f;
    const p = (s: number): Vec3 => [a[0] + (b[0] - a[0]) * s / L, a[1] + (b[1] - a[1]) * s / L, a[2]];
    const rect = Math.abs(a[2] - b[2]) > TOL ? null : wallOn(p(x0), p(x1), a[2] + wall.z, a[2] + wall.z + wall.h);
    return rect ? [{ element: e.id, rect, load: l, drawn: !!l.wall }] : [];
  });
}

/** Masonry wall from an upright rectangle: a line load on the first beam at or below its foot. It has no stiffness of its own. */
export function addMasonry(m: Model, r: Rect, o: { w: number; t: number; name: string; case: string }): MasonryReport {
  const rep: MasonryReport = { total: 0, beams: [], ground: 0, missing: 0, already: 0 };
  const P = points(m), u = uv(r.n)[0], low = baseLevel(m) + TOL;
  const floors: Seg[] = levelsOf(m).map((l) => ({ along: 0, pos: l.z, lo: r.lo[0], hi: r.hi[0] }));
  const old = [...masonryRects(m).map((x) => x.rect), ...cutter(m.walls ?? [], m)];
  const parts = old.reduce((list, b) => list.flatMap((q) => subtract(q, b)), divide(r, [...floors, ...frameLines(m, r)]));
  rep.already = area(r) - parts.reduce((s, q) => s + area(q), 0);
  // level beams in the plane of the wall, highest first
  const beams = m.elements.flatMap((e: Element) => {
    const a = P.get(e.i), b = P.get(e.j);
    if (!a || !b || e.type !== "beam" || e.truss || Math.abs(a[2] - b[2]) > TOL || Math.abs(a[r.n] - r.at) > TOL || Math.abs(b[r.n] - r.at) > TOL) return [];
    return [{ id: e.id, z: a[2], from: a[u], dir: Math.sign(b[u] - a[u]), lo: Math.min(a[u], b[u]), hi: Math.max(a[u], b[u]) }];
  }).sort((a, b) => b.z - a.z);
  for (const q of parts) {
    const h = q.hi[1] - q.lo[1], q0 = o.w * h;
    let left: [number, number][] = [[q.lo[0], q.hi[0]]];
    for (const b of beams) {
      if (b.z > q.lo[1] + TOL) continue;
      left = left.flatMap(([lo, hi]): [number, number][] => {
        const x0 = Math.max(lo, b.lo), x1 = Math.min(hi, b.hi);
        if (x1 - x0 <= TOL) return [[lo, hi]];
        const s = [Math.abs(x0 - b.from), Math.abs(x1 - b.from)].sort((p, v) => p - v).map((v) => +v.toFixed(6));
        m.loads.push({ case: o.case, kind: "dist", element: b.id, direction: [0, 0, -1], points: [[s[0], q0], [s[1], q0]],
          label: `${o.name} ${Math.round(o.w / KG)} kg/m² × ${g3(h)} m high`, wall: { h: +h.toFixed(6), t: o.t, z: +(q.lo[1] - b.z).toFixed(6), name: o.name } });
        rep.total += q0 * (x1 - x0);
        if (!rep.beams.includes(b.id)) rep.beams.push(b.id);
        return ([[lo, x0], [x1, hi]] as [number, number][]).filter(([p, v]) => v - p > TOL);
      });
    }
    const rest = left.reduce((s, [lo, hi]) => s + hi - lo, 0);
    if (q.lo[1] <= low) rep.ground += rest; else rep.missing += rest;
  }
  return rep;
}
