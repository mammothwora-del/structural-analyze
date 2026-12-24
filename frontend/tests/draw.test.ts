import assert from "node:assert/strict";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import test from "node:test";
import { addMembers, addSketch, dropSketch, fits, joinTouching, looseEnds, removeMembers, snap, snapIndex, startSection, touching, type AddOptions, type Plane } from "../src/lib/draw";
import type { Element, Model, Vec3 } from "../src/lib/types";

const FIXTURE = "../backend/tests/data/drawn_frame.json";

function blank(): Model {
  const sec = { shape: "rect" as const, b: 0.2, h: 0.4, material: "C" };
  return {
    name: "t", settings: { standard: "TH", allowable_bearing: 100, stress_limit_concrete: 1, stress_limit_steel: 1 },
    grid: { x: [0, 4, 8].map((pos, k) => ({ name: String(k + 1), pos })), y: [0, 5].map((pos, k) => ({ name: "AB"[k], pos })), levels: [0, 3, 6].map((z, k) => ({ name: `L${k}`, z })) },
    materials: { C: { name: "C", kind: "concrete", E: 25000, nu: 0.2, density: 24 } }, sections: { COL: { ...sec, h: 0.2 }, BM: sec, BR: sec },
    nodes: [], elements: [], slabs: [], walls: [], supports: [], load_cases: [{ id: "DL", name: "", type: "dead", self_weight: true }, { id: "LL", name: "", type: "live" }], loads: [], combinations: [],
  };
}
const BEAM: AddOptions = { kind: "beam", role: "main", section: "BM", connect: true };
const COLUMN: AddOptions = { kind: "column", role: "column", section: "COL", connect: true, base: "fixed" };
const el = (m: Model, id: string) => m.elements.find((e) => e.id === id)!;
const xyz = (m: Model, id: string) => { const n = m.nodes.find((x) => x.id === id)!; return [n.x, n.y, n.z]; };
const len = (m: Model, e: Element) => { const a = xyz(m, e.i), b = xyz(m, e.j); return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); };

test("a column is one member per storey, stands on one support and carries grid names and levels", () => {
  const m = blank();
  const r = addMembers(m, [[[4, 5, 6], [4, 5, 0]]], COLUMN);          // drawn downwards
  assert.deepEqual(r.added, ["C1", "C2"]);
  assert.deepEqual(m.elements.map((e) => [xyz(m, e.i)[2], xyz(m, e.j)[2], e.level]), [[0, 3, 1], [3, 6, 2]]);
  assert.equal(m.supports.length, 1);
  assert.equal(m.supports[0].footing!.label, "Footing B2");
  assert.ok(m.elements.every((e) => !e.design));                       // floors hold the column
  assert.equal(addMembers(m, [[[4, 5, 0], [4, 5, 3]]], COLUMN).duplicates, 1);
  assert.equal(m.elements.length, 2);
});

test("lines that end at the same place share the joint", () => {
  const m = blank();
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  addMembers(m, [[[4.0004, 0, 3], [4, 5, 3]]], BEAM);
  assert.equal(m.nodes.length, 3);
  assert.equal(el(m, "B1").j, el(m, "B2").i);
});

test("a beam that ends on another divides it, and its loads keep their size and place", () => {
  const m = blank();
  addMembers(m, [[[0, 0, 3], [8, 0, 3]]], BEAM);
  m.loads.push({ case: "LL", kind: "dist", element: "B1", direction: [0, 0, -1], points: [[0, 2], [1, 10]], relative: true });
  m.loads.push({ case: "LL", kind: "point", element: "B1", direction: [0, 0, -1], a: 0.75, P: 7, relative: true });
  m.loads.push({ case: "LL", kind: "dist", element: "B1", direction: [0, 0, -1], points: [[1, 4], [2, 4]] });
  const r = addMembers(m, [[[3, 0, 3], [3, 5, 3]]], BEAM);
  assert.deepEqual(r.divided, ["B1"]);
  assert.deepEqual([len(m, el(m, "B1")), len(m, el(m, "B1-2"))], [3, 5]);
  assert.equal(el(m, "B1").j, el(m, "B1-2").i);
  assert.deepEqual(m.loads.map((l) => [l.element, l.kind, l.points ?? [l.a, l.P], l.relative]), [
    ["B1", "dist", [[0, 2], [3, 5]], undefined], ["B1-2", "dist", [[0, 5], [5, 10]], undefined],
    ["B1-2", "point", [3, 7], undefined], ["B1", "dist", [[1, 4], [2, 4]], undefined]]);
  assert.ok(!el(m, "B1").design);                                      // beams: member length, as in the generated models
});

test("crossing beams are joined only when asked", () => {
  const line: [Vec3, Vec3] = [[2, -1, 3], [2, 4, 3]];
  const m = blank();
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  const r = addMembers(m, [line], BEAM);
  assert.equal(r.added.length, 2);
  assert.equal(m.elements.length, 4);
  assert.equal(touching(m).length, 0);
  const n = blank();
  addMembers(n, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  const q = addMembers(n, [line], { ...BEAM, connect: false });
  assert.equal(n.elements.length, 2);
  assert.equal(q.passed, 1);
});

test("a beam over several columns is divided at each of them; lying partly on a beam it is not made twice", () => {
  const m = blank();
  addMembers(m, [0, 4, 8].map((x) => [[x, 0, 0], [x, 0, 3]] as [Vec3, Vec3]), COLUMN);
  assert.equal(addMembers(m, [[[0, 0, 3], [8, 0, 3]]], BEAM).added.length, 2);
  for (const connect of [true, false]) {
    const k = blank();
    addMembers(k, [[[0, 0, 3], [4, 0, 3]]], BEAM);
    const r = addMembers(k, [[[2, 0, 3], [6, 0, 3]]], { ...BEAM, connect });
    assert.equal(r.duplicates, 1);
    assert.deepEqual(k.elements.map((e) => len(k, e)), [2, 2, 2]);
  }
});

test("lines drawn together join in any order, also without joining crossings", () => {
  for (const flip of [false, true]) {
    const m = blank();
    const lines: [Vec3, Vec3][] = [[[2, 0, 3], [2, 5, 3]], [[0, 0, 3], [4, 0, 3]]];
    addMembers(m, flip ? lines.reverse() : lines, { ...BEAM, connect: false });
    assert.equal(m.elements.length, 3);
    assert.equal(touching(m).length, 0);
  }
});

test("a column divided between floors keeps the buckling length of the storey", () => {
  const m = blank();
  addMembers(m, [[[0, 0, 0], [0, 0, 3]]], COLUMN);
  addMembers(m, [[[0, 0, 1], [4, 0, 1]]], BEAM);
  const a = el(m, "C1"), b = el(m, "C1-2");
  for (const e of [a, b]) for (const k of ["Ky", "Kz"] as const) assert.ok(Math.abs(e.design![k]! * len(m, e) - 3) < 1e-9);
  assert.equal(a.design!.Lb, 3);
  assert.equal(m.nodes.find((n) => n.id === a.j)!.level, 1);           // joint between floors: storey under L1
  const n = blank();                                                   // the same when the beam is there first
  addMembers(n, [[[0, 0, 1], [4, 0, 1]]], BEAM);
  addMembers(n, [[[0, 0, 0], [0, 0, 6]]], COLUMN);
  assert.deepEqual(n.elements.filter((e) => e.type === "column").map((e) => [len(n, e), Math.round((e.design?.Ky ?? 1) * len(n, e) * 1e6) / 1e6]), [[1, 3], [2, 3], [3, 3]]);
});

test("braces: hinges at the ends of the line only, X without a joint by default and stable with one", () => {
  const X: [Vec3, Vec3][] = [[[0, 0, 0], [4, 0, 3]], [[4, 0, 0], [0, 0, 3]]];
  const m = blank();
  addMembers(m, X, { kind: "brace", role: "brace", section: "BR", connect: false });
  assert.ok(m.elements.length === 2 && m.elements.every((e) => e.truss));
  const n = blank();
  addMembers(n, X, { kind: "brace", role: "brace", section: "BR", connect: true });
  assert.equal(n.elements.length, 4);
  const mid = n.nodes.find((q) => q.x === 2)!.id;
  for (const e of n.elements) {
    assert.ok(!e.truss);
    assert.deepEqual(e.i === mid ? e.releases!.i : e.releases!.j, [0, 0, 0, 0, 0, 0]);
    assert.deepEqual((e.i === mid ? e.releases!.j : e.releases!.i)!.slice(4), [1, 1]);
    assert.ok(Math.abs(e.design!.Kz! * len(n, e) - 5) < 1e-9);          // length of the whole diagonal
  }
});

test("a truss chord is held by the webs in the plane of the truss, not across it", () => {
  const o = { kind: "truss" as const, role: "chord", section: "BR", connect: true };
  const check = (m: Model) => {
    const ch = m.elements.filter((e) => e.role === "chord");
    assert.deepEqual(ch.map((e) => len(m, e)), [2, 2, 4]);
    for (const e of ch) { assert.equal(e.design!.Ky, undefined); assert.ok(Math.abs(e.design!.Kz! * len(m, e) - 8) < 1e-9); assert.equal(e.design!.Lb, 8); }
    assert.deepEqual(ch.map((e) => [e.releases!.i![4], e.releases!.j![4]]), [[1, 0], [0, 0], [0, 1]]);
  };
  const posts: [Vec3, Vec3][] = [[[2, 0, 2], [2, 0, 3]], [[4, 0, 2], [4, 0, 3]]];
  const m = blank();
  addMembers(m, [[[0, 0, 3], [8, 0, 3]]], o);
  for (const p of [...posts].reverse()) addMembers(m, [p], { ...o, role: "web" });
  check(m);
  const n = blank();
  addMembers(n, posts, { ...o, role: "web" });
  addMembers(n, [[[0, 0, 3], [8, 0, 3]]], o);
  check(n);
});

test("joints that touch a member without being joined are found and joined; loose ends are listed", () => {
  const m = blank();
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  m.nodes.push({ id: "Na", x: 1, y: 0, z: 3 }, { id: "Nb", x: 1, y: 2, z: 3 });
  m.elements.push({ id: "M9", type: "beam", i: "Na", j: "Nb", section: "BM" });
  assert.deepEqual(touching(m), [{ node: "Na", element: "B1" }]);
  assert.equal(joinTouching(m), 1);
  assert.equal(touching(m).length, 0);
  assert.equal(looseEnds(m).length, 3);
});

test("kind and slope of the line have to fit; ids and start sections", () => {
  assert.ok(!fits("beam", [0, 0, 0], [0, 0, 3]) && !fits("column", [0, 0, 0], [3, 0, 0]) && fits("beam", [0, 0, 0], [3, 0, 3]));
  const m = blank();
  assert.equal(startSection(m, "beam", "main").id, "SBM");
  m.generator = { type: "blank", sections: { main: "BM" } };
  assert.equal(startSection(m, "beam", "main").id, "BM");
  assert.equal(addMembers(m, [[[0, 0, 0], [0.01, 0, 0]]], BEAM).short, 1);
});

test("sketch lines are kept apart from the members until they are converted", () => {
  const m = blank();
  assert.equal(addSketch(m, [0, 0, 3], [4, 0, 3]), "SK1");
  assert.equal(addSketch(m, [4, 0, 3], [0, 0, 3]), null);
  assert.equal(addSketch(m, [4, 0, 3], [4, 5, 3]), "SK2");
  assert.equal(m.elements.length, 0);
  addMembers(m, m.sketch!.map((l) => [l.a, l.b]), BEAM);
  dropSketch(m, ["SK1", "SK2"]);
  assert.equal(m.elements.length, 2);
  assert.ok(!("sketch" in m));
});

test("deleting a member takes its loads and the joint and support that only it used", () => {
  const m = blank();
  addMembers(m, [[[0, 0, 0], [0, 0, 3]], [[4, 0, 0], [4, 0, 3]]], COLUMN);
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  m.loads.push({ case: "LL", kind: "point", element: "C1", a: 1, P: 1 }, { case: "LL", kind: "nodal", node: m.elements[0].i, values: [1, 0, 0, 0, 0, 0] }, { case: "LL", kind: "point", element: "B1", a: 1, P: 1 });
  removeMembers(m, ["C1"]);
  assert.deepEqual([m.elements.length, m.nodes.length, m.supports.length, m.loads.length], [2, 3, 1, 1]);   // the top joint holds the beam
  removeMembers(m, ["C2", "B1"]);
  assert.deepEqual([m.elements.length, m.nodes.length, m.supports.length, m.loads.length], [0, 0, 0, 0]);
});

/* plan at 100 px per metre, y up */
const look = (m: Model, plane: Plane, u: number, v: number, start: Vec3 | null = null, o = { step: 0.5, ortho: false }) =>
  snap(snapIndex(m, plane), [u, v, 3], [u * 100, -v * 100], (p) => [p[0] * 100, -p[1] * 100], { o: [u, v, 50], d: [0, 0, -1] }, start, o);

test("snapping: joint, grid crossing, middle, member, grid line, steps, straight lines", () => {
  const m = blank(), L3: Plane = { kind: "level", at: 3 };
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  addMembers(m, [[[1.3, 1, 0], [1.3, 1, 6]]], { ...COLUMN, section: "COL" });
  const s = (u: number, v: number, start: Vec3 | null = null, o = { step: 0.5, ortho: false }) => { const q = look(m, L3, u, v, start, o)!; return [q.kind, ...q.p]; };
  assert.deepEqual(s(3.93, 0.05), ["node", 4, 0, 3]);
  assert.deepEqual(s(1.33, 0.95), ["node", 1.3, 1, 3]);
  assert.deepEqual(s(7.95, 4.95), ["grid", 8, 5, 3]);
  assert.deepEqual(s(2.04, 0.03), ["mid", 2, 0, 3]);
  assert.deepEqual(s(1.1, 0.05), ["member", 1, 0, 3]);
  assert.deepEqual(s(4.05, 2.2), ["line", 4, 2, 3]);
  assert.deepEqual(s(5.2, 2.3), ["step", 5, 2.5, 3]);
  assert.deepEqual(s(1.35, 0.02, [1.3, 1, 3]), ["perp", 1.3, 0, 3]);
  const ortho = { step: 0.5, ortho: true };
  assert.deepEqual(s(3.1, 1.3, [1.3, 1, 3], ortho), ["step", 3.3, 1, 3]);     // length in steps
  assert.deepEqual(s(3.95, 1.3, [1.3, 1, 3], ortho), ["line", 4, 1, 3]);       // stops at the grid line
  assert.deepEqual(s(1.2, 0.2, [1.3, 1, 3], { step: 0, ortho: true }).slice(0, 1), ["free"]);
  assert.deepEqual(s(1.5, 0.08, [1.3, 1, 3], ortho), ["member", 1.3, 0, 3]);   // and at the beam
  // walls run straight along the plane: a joint beside the line does not attract, one on it does
  const wall = { step: 0.5, ortho: false, strict: true };
  assert.deepEqual(s(3.95, 0.05, [0, 3, 3]), ["node", 4, 0, 3]);
  assert.deepEqual(s(3.95, 0.05, [0, 3, 3], wall), ["line", 4, 3, 3]);
  assert.deepEqual(s(3.95, 0.05, [0, 0, 3], wall), ["node", 4, 0, 3]);
  assert.deepEqual(s(2.04, 0.03, [0, 3, 3], wall), ["member", 0, 0, 3]);
  assert.deepEqual(look(m, { kind: "level", at: 1.5 }, 1.32, 1.02)!.kind, "member");   // a column cut by the plane
});

test("a model without braces, trusses or purlins starts with the sizes of the blank model", () => {
  const ref = JSON.parse(readFileSync("../backend/tests/data/blank_model.json", "utf8")) as Model;
  const m = { ...blank(), materials: ref.materials };
  delete m.sections.BR;
  for (const [kind, role] of [["brace", "brace"], ["truss", "chord"], ["truss", "web"], ["beam", "purlin"], ["beam", "rafter"]] as const) {
    const s = startSection(m, kind, role), r = startSection(ref, kind, role);
    assert.ok(s.isNew && !r.isNew);
    assert.deepEqual([s.id, s.section], [r.id, ref.sections[r.id]]);
  }
  addMembers(m, [[[0, 0, 3], [4, 0, 3]]], BEAM);
  assert.equal(startSection(m, "beam", "secondary").id, "BM");              // the size that the model uses for beams
  assert.equal(startSection({ ...m, sections: { ...m.sections, PUR: m.sections.BM } }, "beam", "purlin").id, "PUR-2");
});

test("the drawn frame of the backend test is what these lines give", () => {
  const m = JSON.parse(readFileSync("../backend/tests/data/blank_model.json", "utf8")) as Model;
  const C = { kind: "column", role: "column", section: "COL", connect: true, base: "fixed" } as AddOptions, B = { ...BEAM, section: "BM" };
  for (const [x, y] of [[0, 0], [8, 0], [0, 4], [8, 4]]) addMembers(m, [[[x, y, 0], [x, y, 3]]], C);
  for (const y of [0, 4]) addMembers(m, [[[0, y, 3], [8, y, 3]]], B);
  for (const x of [0, 8]) addMembers(m, [[[x, 0, 3], [x, 4, 3]]], B);
  m.loads.push({ case: "LL", kind: "dist", element: "B1", direction: [0, 0, -1], points: [[0, 6], [1, 6]], relative: true });
  addMembers(m, [[[3, 0, 3], [3, 4, 3]]], { ...B, role: "secondary", section: "SB", pinned: true });
  addMembers(m, [[[0, 0, 0], [8, 0, 3]], [[8, 0, 0], [0, 0, 3]]], { kind: "brace", role: "brace", section: "BR", connect: true });
  const text = JSON.stringify(m, null, 1) + "\n";
  if (process.env.UPDATE || !existsSync(FIXTURE)) writeFileSync(FIXTURE, text);
  assert.equal(readFileSync(FIXTURE, "utf8"), text);
});
