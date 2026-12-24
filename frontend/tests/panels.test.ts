import assert from "node:assert/strict";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import test from "node:test";
import { addMembers, removeMembers, type AddOptions } from "../src/lib/draw";
import { addMasonry, addSlabs, addWalls, divide, dropAreaLoads, KG, masonryRects, rectOf, rectOn, removePanels, startPanel, subtract, wallOn, type Rect } from "../src/lib/panels";
import type { Model, Vec3 } from "../src/lib/types";

const FIXTURE = "../backend/tests/data/drawn_panels.json";
const start = () => JSON.parse(readFileSync("../backend/tests/data/blank_model.json", "utf8")) as Model;   // x 0 4 8, y 0 4, z 0 3
const C: AddOptions = { kind: "column", role: "column", section: "COL", connect: true, base: "fixed" }, B: AddOptions = { kind: "beam", role: "main", section: "BM", connect: true };

/** Columns on every grid point and beams along every grid line at z = 3. */
function frame() {
  const m = start();
  for (const x of [0, 4, 8]) for (const y of [0, 4]) addMembers(m, [[[x, y, 0], [x, y, 3]]], C);
  for (const y of [0, 4]) addMembers(m, [[[0, y, 3], [8, y, 3]]], B);
  for (const x of [0, 4, 8]) addMembers(m, [[[x, 0, 3], [x, 4, 3]]], B);
  return m;
}
const floor = (x0: number, y0: number, x1: number, y1: number, z = 3) => rectOn({ kind: "level", at: z }, [x0, y0, z], [x1, y1, z])!;
const at = (m: Model, id: string) => { const n = m.nodes.find((q) => q.id === id)!; return [n.x, n.y, n.z] as Vec3; };
const box = (m: Model, p: { corners: string[] }) => { const r = rectOf(p.corners.map((c) => at(m, c)))!; return [r.lo[0], r.lo[1], r.hi[0], r.hi[1]]; };
const S = { t: 0.12, material: "TH-fc240" };
const sorted = (l: number[][]) => l.map((v) => v.map((x) => +x.toFixed(6) + 0)).sort((a, b) => a[1] - b[1] || a[0] - b[0]);

test("corners in any order make the same rectangle, and small or slanting ones make none", () => {
  for (const [a, b] of [[[1, 2, 3], [5, 4, 3]], [[5, 4, 3], [1, 2, 3]], [[1, 4, 3], [5, 2, 3]]] as [Vec3, Vec3][])
    assert.deepEqual(rectOn({ kind: "level", at: 3 }, a, b), { n: 2, at: 3, lo: [1, 2], hi: [5, 4] });
  assert.equal(rectOn({ kind: "level", at: 3 }, [0, 0, 3], [4, 0.05, 3]), null);
  assert.deepEqual(wallOn([4, 1, 3], [4, 0, 3], 3, 0), { n: 0, at: 4, lo: [0, 0], hi: [1, 3] });
  assert.equal(wallOn([0, 0, 3], [4, 1, 3], 0, 3), null);
  assert.equal(rectOf([[0, 0, 0], [4, 0, 0], [5, 3, 0], [0, 3, 0]]), null);
});

test("a slab over several bays becomes one panel per bay, on the joints that are there", () => {
  const m = frame(), n = m.nodes.length, e = m.elements.length;
  const r = addSlabs(m, floor(8, 4, 0, 0), { ...S, loads: [{ case: "LL", q: 2, label: "live" }, { case: "SDL", q: 0, label: "none" }] });
  assert.deepEqual([r.added, r.open, r.already], [["S1", "S2"], 0, 0]);
  assert.deepEqual(sorted(m.slabs.map((s) => box(m, s))), [[0, 0, 4, 4], [4, 0, 8, 4]]);
  assert.deepEqual([m.nodes.length, m.elements.length], [n, e]);
  assert.deepEqual(m.loads, [{ case: "LL", kind: "area", slabs: ["S1", "S2"], q: 2, label: "live" }]);
  assert.deepEqual([m.slabs[0].density, m.slabs[0].level, m.slabs[0].thickness], [m.materials["TH-fc240"].density, 1, 0.12]);
  // counter-clockwise from above: the normal of the panel points up
  const [a, b, , d] = m.slabs[0].corners.map((c) => at(m, c));
  assert.ok((b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0]) > 0);
});

test("a secondary beam divides its own bay only", () => {
  const m = frame();
  addMembers(m, [[[2, 0, 3], [2, 4, 3]]], { ...B, role: "secondary" });
  addSlabs(m, floor(0, 0, 8, 4), S);
  assert.deepEqual(sorted(m.slabs.map((s) => box(m, s))), [[0, 0, 2, 4], [2, 0, 4, 4], [4, 0, 8, 4]]);
  // a beam that ends inside the bay does not
  const k = frame();
  addMembers(k, [[[6, 0, 3], [6, 2, 3]]], B);
  addSlabs(k, floor(4, 0, 8, 4), S);
  assert.deepEqual(k.slabs.map((s) => box(k, s)), [[4, 0, 8, 4]]);
});

test("where there is a slab already, nothing is added twice", () => {
  const m = frame();
  addSlabs(m, floor(0, 0, 4, 4), S);
  const r = addSlabs(m, floor(0, 0, 8, 4), S);
  assert.deepEqual([r.added, r.already], [["S2"], 16]);
  assert.deepEqual(box(m, m.slabs[1]), [4, 0, 8, 4]);
  assert.equal(addSlabs(m, floor(1, 1, 7, 3), S).added.length, 0);
  // round an opening of 2 x 2 m: four panels, no overlap
  const k = frame();
  addSlabs(k, floor(1, 1, 3, 3), S);
  addSlabs(k, floor(0, 0, 4, 4), S);
  assert.equal(k.slabs.reduce((s, p) => { const [a, b, c, d] = box(k, p); return s + (c - a) * (d - b); }, 0), 16);
  assert.equal(k.slabs.length, 5);
});

test("sides without a beam are counted once, and a panel that is not a rectangle stops the drawing", () => {
  const m = frame();
  assert.equal(addSlabs(m, floor(0, 4, 8, 5.5), S).open, 3);                // a balcony: held on the beam line only
  const k = frame();
  k.nodes.push({ id: "Q", x: 3, y: 5, z: 3 }, { id: "R", x: 1, y: 7, z: 3 });
  const id = (x: number, y: number) => k.nodes.find((n) => n.x === x && n.y === y && n.z === 3)!.id;
  k.slabs.push({ id: "S9", corners: [id(0, 4), id(4, 4), "Q", "R"], thickness: 0.1 });
  const before = JSON.stringify(k);
  assert.deepEqual(addSlabs(k, floor(0, 4, 4, 6), S).blocked, ["S9"]);
  assert.equal(JSON.stringify(k), before);
  assert.equal(addSlabs(k, floor(4, 4, 8, 6), S).blocked.length, 0);        // only touches it
});

test("a concrete wall is divided at floors and columns, and stands on the ground at the lowest level", () => {
  const m = frame();
  m.grid!.levels.push({ name: "L2", z: 6 });
  const r = addWalls(m, wallOn([0, 0, 0], [8, 0, 0], 0, 6)!, { t: 0.2, material: "TH-fc240", base: "fixed" });
  assert.deepEqual(sorted(m.walls!.map((w) => box(m, w))), [[0, 0, 4, 3], [4, 0, 8, 3], [0, 3, 8, 6]]);
  assert.deepEqual(m.walls!.map((w) => [w.base_support, w.level]).sort(), [["fixed", 1], ["fixed", 1], [null, 2]].sort());
  assert.equal(r.ground, 2);
  const none = frame();
  addWalls(none, wallOn([0, 0, 0], [4, 0, 0], 0, 3)!, { t: 0.2, material: "TH-fc240", base: "none" });
  assert.equal(none.walls![0].base_support, null);
  assert.equal(addWalls(none, wallOn([0, 0, 0], [4, 0, 0], 0, 3)!, { t: 0.2, material: "TH-fc240", base: "none" }).added.length, 0);
});

test("a slab is divided along a wall as along a beam", () => {
  const m = start();
  addWalls(m, wallOn([4, 0, 0], [4, 4, 0], 0, 3)!, { t: 0.2, material: "TH-fc240", base: "fixed" });
  const r = addSlabs(m, floor(0, 0, 8, 4), S);
  assert.deepEqual(sorted(m.slabs.map((s) => box(m, s))), [[0, 0, 4, 4], [4, 0, 8, 4]]);
  assert.equal(r.open, 6);
  assert.equal(m.settings.slab_model, "shell");
});

test("deleting a panel takes its loads and its own joints", () => {
  const m = frame(), n = m.nodes.length;
  addSlabs(m, floor(0, 0, 8, 5), { ...S, loads: [{ case: "LL", q: 2, label: "" }] });
  const all = m.slabs.map((s) => s.id);
  assert.equal(all.length, 3);                                              // two bays and the strip outside
  dropAreaLoads(m, new Set([all[0]]), 0);
  assert.deepEqual(m.loads[0].slabs, all.slice(1));
  removePanels(m, [all[1]]);
  assert.deepEqual(m.loads[0].slabs, all.slice(2));
  removePanels(m, all);
  assert.deepEqual([m.slabs.length, m.loads.length, m.nodes.length], [0, 0, n]);
  // a joint of a deleted beam stays while a slab needs it
  addSlabs(m, floor(0, 0, 4, 4), S);
  removeMembers(m, m.elements.map((e) => e.id));
  assert.equal(m.nodes.length, 4);
});

const MAS = { w: 180 * KG, t: 0.1, name: "Half-brick wall 10 cm", case: "SDL" };
const total = (m: Model) => m.loads.reduce((s, l) => s + (l.points ? (l.points[1][0] - l.points[0][0]) * l.points[0][1] : 0), 0);

test("masonry is a load on the beams under it, over the length and height that were drawn", () => {
  const m = frame();
  m.grid!.levels.push({ name: "L2", z: 6 });
  const r = addMasonry(m, wallOn([1, 0, 3], [8, 0, 3], 3, 5.6)!, MAS);
  assert.deepEqual([r.missing, r.ground, r.beams.length], [0, 0, 2]);
  assert.ok(Math.abs(r.total - 7 * 2.6 * 180 * KG) < 1e-9 && Math.abs(total(m) - r.total) < 1e-9);
  assert.deepEqual(m.loads.map((l) => l.points!.map((p) => p[0])), [[1, 4], [0, 4]]);
  assert.deepEqual([m.walls!.length, m.slabs.length], [0, 0]);
  // drawn again: nothing is counted twice; the part above it is added on the same beams
  assert.equal(addMasonry(m, wallOn([1, 0, 3], [8, 0, 3], 3, 5.6)!, MAS).beams.length, 0);
  addMasonry(m, wallOn([0, 0, 3], [8, 0, 3], 3, 6)!, MAS);
  assert.ok(Math.abs(total(m) - 8 * 3 * 180 * KG) < 1e-9);
  assert.equal(masonryRects(m).reduce((s, w) => s + (w.rect.hi[0] - w.rect.lo[0]) * (w.rect.hi[1] - w.rect.lo[1]), 0).toFixed(6), "24.000000");
});

test("masonry follows a beam that is divided later, whatever way the beam runs", () => {
  const m = frame();
  const b = m.elements.find((e) => e.type === "beam" && at(m, e.i)[0] === 0 && at(m, e.j)[0] === 4)!;
  [b.i, b.j] = [b.j, b.i];                                                   // from x = 4 back to 0
  addMasonry(m, wallOn([1, 0, 3], [2, 0, 3], 3, 5)!, MAS);
  assert.deepEqual(m.loads[0].points!.map((p) => p[0]), [2, 3]);
  addMembers(m, [[[1.5, 0, 3], [1.5, 4, 3]]], B);
  assert.deepEqual(sorted(masonryRects(m).map((w) => [...w.rect.lo, ...w.rect.hi])), [[1, 3, 1.5, 5], [1.5, 3, 2, 5]]);
});

test("masonry without a beam under it is reported and not lost in silence", () => {
  const m = frame();
  assert.deepEqual([addMasonry(m, wallOn([0, 2, 3], [4, 2, 3], 3, 5)!, MAS).missing, m.loads.length], [4, 0]);
  const g = addMasonry(m, wallOn([0, 0, 0], [4, 0, 0], 0, 3)!, MAS);         // stands on the ground, under the beam
  assert.deepEqual([g.ground, g.missing, g.beams.length], [4, 0, 0]);
  const w = addMasonry(m, wallOn([1, 0, 3], [2, 0, 3], 4.2, 5)!, MAS);       // over a window: on the beam below
  assert.deepEqual([w.beams.length, m.loads[0].wall!.z], [1, 1.2]);
});

test("walls that the house generator put on the beams are not added again", () => {
  const m = frame(), b = m.elements.find((e) => e.type === "beam")!;
  m.loads.push({ case: "SDL", kind: "dist", element: b.id, direction: [0, 0, -1], points: [[0, 5.3], [1, 5.3]], relative: true, label: "Wall 180 kg/m² × 3.00 m high" });
  const r = addMasonry(m, wallOn([0, 0, 3], [8, 0, 3], 3, 6)!, MAS);
  assert.deepEqual([r.beams.length, r.already, masonryRects(m).filter((w) => w.drawn).length], [1, 12, 1]);
});

test("the starting thickness is that of the model", () => {
  const m = frame();
  assert.deepEqual(startPanel(m, "slab", "TH-fc240"), { t: 0.12, material: "TH-fc240", isNew: true });
  addSlabs(m, floor(0, 0, 8, 4), { t: 0.15, material: "C30/37" });
  assert.deepEqual(startPanel(m, "slab", "TH-fc240"), { t: 0.15, material: "C30/37", isNew: false });
});

test("cutting and dividing keep the area", () => {
  const r: Rect = { n: 2, at: 0, lo: [0, 0], hi: [10, 6] }, area = (l: Rect[]) => l.reduce((s, q) => s + (q.hi[0] - q.lo[0]) * (q.hi[1] - q.lo[1]), 0);
  assert.equal(area(subtract(r, { ...r, lo: [2, 1], hi: [12, 3] })), 60 - 16);
  assert.deepEqual(subtract(r, { ...r, at: 3 }), [r]);
  assert.deepEqual(subtract(r, { ...r, lo: [10, 0], hi: [12, 6] }), [r]);
  const parts = divide(r, [{ along: 1, pos: 4, lo: 0, hi: 6 }, { along: 0, pos: 3, lo: 4, hi: 7 }, { along: 0, pos: 3, lo: 6.5, hi: 10 }, { along: 0, pos: 2, lo: 0, hi: 3 }]);
  assert.deepEqual([parts.length, area(parts)], [3, 60]);
});

test("the drawn floor and walls of the backend test are what these rectangles give", () => {
  const m = frame();
  addSlabs(m, floor(0, 0, 8, 4), { ...S, loads: [{ case: "SDL", q: 1.2, label: "Floor finishes" }, { case: "LL", q: 2, label: "Floor live load" }] });
  for (const y of [0, 4]) addWalls(m, wallOn([0, y, 3], [4, y, 3], 0, 3)!, { t: 0.2, material: "TH-fc240", base: "fixed" });
  const text = JSON.stringify(m, null, 1) + "\n";
  if (process.env.UPDATE || !existsSync(FIXTURE)) writeFileSync(FIXTURE, text);
  assert.equal(readFileSync(FIXTURE, "utf8"), text);
});
