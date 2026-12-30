import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { allowFromPlan, readLengths } from "../src/lib/barTypes";
import { searchCommands } from "../src/lib/commands";
import { checkName, noteText, partCheck } from "../src/lib/checks";
import { applyLang, type Lang } from "../src/lib/lang";
import { shownName, todoText } from "../src/lib/names";
import { lowWind, raiseWind } from "../src/lib/regulation";
import { nextAction, STEPS, stepStatus, type Progress } from "../src/lib/steps";
import type { Model, Results } from "../src/lib/types";

const setLang = (l: Lang) => { (globalThis as { document?: unknown }).document ??= { documentElement: {} }; applyLang(l); };
const blank = () => JSON.parse(readFileSync("../backend/tests/data/blank_model.json", "utf8")) as Model;
const P = (d: Partial<Progress>): Progress => ({ model: null, results: null, resultsStale: false, busy: false, check: null, checkBusy: false, steel: null, rc: null, defl: null, ...d });
const drawn = () => { const m = blank(); m.elements = [{ id: "B1" } as Model["elements"][0]]; return m; };
const solved = (ok = true) => ({ ok } as Results);
const checked = (status: "ok" | "fail" | "not_covered", fail = 0) => ({ status, counts: { ok: 1, fail, not_covered: status === "not_covered" ? 1 : 0 } } as unknown as Progress["check"]);

test("the button that the screen puts forward: analyse, then check, then none", () => {
  assert.equal(nextAction(P({})), null);
  assert.equal(nextAction(P({ model: blank() })), null);                                   // nothing drawn yet
  assert.equal(nextAction(P({ model: drawn() })), "analyze");
  const wall = blank(); wall.walls = [{ id: "W1" } as NonNullable<Model["walls"]>[0]];
  assert.equal(nextAction(P({ model: wall })), "analyze");                                 // a model of walls alone
  assert.equal(stepStatus("model", P({ model: wall })).tone, "ok");
  assert.equal(nextAction(P({ model: drawn(), results: solved() })), "check");
  assert.equal(nextAction(P({ model: drawn(), results: solved(), resultsStale: true })), "analyze");
  assert.equal(nextAction(P({ model: drawn(), results: solved(false) })), null);           // unstable: neither button helps
  assert.equal(nextAction(P({ model: drawn(), results: solved(), check: checked("ok") })), null);
});

test("a Thai model from before the wind factor 1.6: found, and raised only where it is a strength combination", () => {
  const m = blank();
  m.settings.standard = "TH";
  m.load_cases = [{ id: "DL", type: "dead" }, { id: "W1", type: "wind" }] as Model["load_cases"];
  m.combinations = [
    { id: "TH2-W1", name: "0.75(1.4D + 1.7L + 1.7W) [W = W1]", factors: { DL: 1.05, W1: 1.275 } }, { id: "TH3-W1", name: "0.9D + 1.3W [W = W1]", factors: { DL: 0.9, W1: 1.3 } },
    { id: "X", name: "mine", factors: { DL: 1.4, W1: -1.3 } }, { id: "S", name: "D + W", factors: { DL: 1, W1: 1 } }, { id: "TH1", name: "1.4D + 1.7L", factors: { DL: 1.4 } }];
  assert.deepEqual(lowWind(m), ["TH2-W1", "TH3-W1", "X"]);
  raiseWind(m);
  assert.deepEqual(lowWind(m), []);
  assert.deepEqual(m.combinations.map((c) => c.factors.W1), [1.6, 1.6, -1.6, 1, undefined]);
  assert.deepEqual(m.combinations.slice(0, 3).map((c) => c.name), ["0.75(1.4D + 1.7L) + 1.6W [W = W1]", "0.9D + 1.6W [W = W1]", "mine"]);
  assert.equal(m.combinations[0].factors.DL, 1.05);
  m.settings.standard = "EN1990"; m.combinations[0].factors.W1 = 1.5;
  assert.deepEqual(lowWind(m), []);
  setLang("th");
  const text = "The wind factor of combination TH2 and 3 more is under the 1.6 of the Ministerial Regulation B.E. 2566 (clause 7): raise it in the Loads step.";
  assert.equal(todoText({ key: "wind", text }), "ตัวคูณแรงลมของชุดรวม TH2 และอีก 3 ชุด ต่ำกว่า 1.6 ของกฎกระทรวง พ.ศ. 2566 ข้อ 7 ให้ปรับในขั้นน้ำหนัก");
});

test("a part that is not covered is never shown as a pass", () => {
  const s = (d: Partial<Progress>) => stepStatus("design", P({ model: drawn(), results: solved(), ...d })).tone;
  assert.equal(s({}), "todo");
  assert.equal(s({ steel: {} }), "warn");                                                  // one part only
  assert.equal(s({ check: checked("ok") }), "ok");
  assert.equal(s({ check: checked("not_covered") }), "warn");
  assert.equal(s({ check: checked("fail", 2) }), "bad");
  assert.equal(stepStatus("results", P({ model: drawn(), results: solved(false) })).tone, "bad");
  assert.equal(stepStatus("results", P({ model: drawn(), results: solved(), resultsStale: true })).tone, "warn");
  for (const st of STEPS) assert.ok(stepStatus(st.id, P({})).text);
});

test("names of the generators and of the checks follow the language, numbers and clauses stay", () => {
  setLang("th");
  assert.equal(shownName("Dead load (self weight)"), "น้ำหนักตัวเองของโครงสร้าง");
  assert.equal(shownName("Warehouse 20 × 30 m (pitched trusses)"), "โกดัง 20 × 30 ม. (โครงถักแบบ Pratt)");
  assert.equal(shownName("บ้านคุณแดง"), "บ้านคุณแดง");
  assert.equal(shownName("House of Daeng"), "House of Daeng");                             // typed by the user
  assert.equal(checkName("Compression, flexural (minor axis)"), "แรงอัด, การโก่งเดาะดัด (แกนรอง)");
  assert.equal(checkName("Shear (ties, 2 legs)"), "แรงเฉือน (เหล็กปลอกเสา 2 ขา)");
  assert.equal(checkName("Flexure, negative (top bars)"), "โมเมนต์ลบ (เหล็กบน)");
  assert.equal(partCheck("Column B2 storey 1: Axial + biaxial bending (P-M, load contour)"), "เสา B2 ชั้น 1: แรงแกนร่วมกับโมเมนต์ดัดสองแกน (P-M)");
  const pile = partCheck("pile in tension 14.2 kN under factored loads (TH5): the pile's tension capacity and its connection to the cap are not checked; the cap then bends upwards (3.1 kN·m) and its top bars are not designed");
  assert.match(pile, /14\.2 kN.*TH5.*ยังไม่ได้ตรวจ.*3\.1 kN·m.*ยังไม่ได้ออกแบบ/);
  assert.ok(!/[a-z]{4}/.test(pile));
  // a sentence is translated whole or not at all
  assert.equal(noteText("some new sentence about top bars of the wall"), "some new sentence about top bars of the wall");
  assert.equal(noteText("the top of the wall is not held", "หัวผนังไม่มีอะไรยึด"), "หัวผนังไม่มีอะไรยึด");
  assert.equal(noteText("length 0.60 m is less than 4 x its thickness: this is a column, draw it as one"), "ยาว 0.60 ม. น้อยกว่า 4 เท่าของความหนา ถือเป็นเสา ให้วาดเป็นเสา");
  assert.equal(partCheck("Slab A1 floor 1: not a rectangular panel"), "พื้น A1 ชั้น 1: แผ่นพื้นไม่ใช่สี่เหลี่ยมผืนผ้า");
  assert.equal(checkName("Shear along the h side, within l0 (4.x)"), "แรงเฉือนตามด้าน h ภายใน l0 (4.x)");
  assert.equal(shownName("Footing A1"), "ฐานราก A1");
  setLang("en");
  assert.equal(shownName("Dead load (self weight)"), "Dead load (self weight)");
  assert.equal(checkName("Shear (ties, 2 legs)"), "Shear (ties, 2 legs)");
  assert.equal(todoText({ key: "wind", text: "x" }), "x");
});

test("search finds a command by Thai words that are written together, in any order", () => {
  const first = (q: string) => searchCommands(q).map((c) => c.id);
  assert.equal(first("เหล็กเสริมพื้น")[0], "rebar-slabs");
  assert.equal(first("เหล็กเสริมบันได")[0], "rebar-stairs");
  assert.ok(first("คำนวณแรงแผ่นดินไหว").slice(0, 3).includes("seismic"));
  assert.ok(first("slab").includes("rebar-slabs"));
  assert.ok(first("ตัดเหล็ก").slice(0, 2).includes("barlist"));
  assert.equal(first("bar cut list")[0], "barlist");
  assert.deepEqual(first("zzzz"), []);
});

test("stock lengths typed by the user, and the allowances that go into the BOQ", () => {
  assert.deepEqual(readLengths("12, 10 10"), [10, 12]);
  assert.deepEqual(readLengths("11.5"), [11.5]);
  for (const t of ["", "  ", "2", "20", "ten", "10, x"]) assert.equal(readLengths(t), null, t);
  const c = (bar: string, boq_kg: number, allow: number) => ({ bar, boq_kg, allow, list_kg: 0, bought_kg: 0, lap_kg: 0 });
  assert.deepEqual(allowFromPlan({ DB12: 5, DB28: 3 }, [c("DB12", 100, 11.5), c("DB16", 50, 250), c("DB20", 0, 0)]), { DB12: 11.5, DB28: 3, DB16: 100 });
});
