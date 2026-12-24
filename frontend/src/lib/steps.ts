/** The five steps of the work, in the order in which they are done, and how far each one is. */
import type { CheckAllResult } from "./workflow";
import type { Mode, Model, Results } from "./types";
import { tr, type Pair } from "./lang";

export type Step = "model" | "loads" | "results" | "design" | "docs";

export const STEPS: { id: Step; label: Pair }[] = [
  { id: "model", label: ["โมเดล", "Model"] },
  { id: "loads", label: ["น้ำหนักและแรง", "Loads"] },
  { id: "results", label: ["วิเคราะห์", "Analysis"] },
  { id: "design", label: ["ออกแบบและตรวจ", "Design"] },
  { id: "docs", label: ["เอกสาร", "Documents"] },
];

export const STEP_OF: Record<Mode, Step> = {
  model: "model", loads: "loads", loadpath: "results", stress: "results", deformation: "results", forces: "results", reactions: "results", stability: "results", design: "design",
};

/** What the status of a step is worked out from. */
export interface Progress {
  model: Model | null; results: Results | null; resultsStale: boolean; busy: boolean;
  check: CheckAllResult | null; checkBusy: boolean; steel: unknown; rc: unknown; defl: unknown;
}
export interface StepStatus { tone: "todo" | "busy" | "ok" | "warn" | "bad"; text: string }

/** Is there anything to analyse? */
const built = (m: Model) => m.elements.length + m.slabs.length + (m.walls?.length ?? 0) > 0;

export function stepStatus(step: Step, s: Progress): StepStatus {
  const m = s.model, n = m?.elements.length ?? 0;
  if (!m) return { tone: "todo", text: step === "model" ? tr("ยังไม่มีโมเดล", "No model yet") : "–" };
  switch (step) {
    case "model":
      return built(m) ? { tone: "ok", text: n ? tr(`${n} ชิ้นส่วน`, `${n} members`) : tr(`${m.slabs.length + (m.walls?.length ?? 0)} แผ่น`, `${m.slabs.length + (m.walls?.length ?? 0)} panels`) } : { tone: "todo", text: tr("ยังว่างอยู่", "Empty") };
    case "loads":
      // self-weight alone is not a load case that a building is designed for
      return m.loads.length ? { tone: "ok", text: tr(`${m.load_cases.length} กรณี ${m.combinations.length} ชุดรวม`, `${m.load_cases.length} cases, ${m.combinations.length} comb.`) }
        : { tone: "warn", text: tr("มีแค่น้ำหนักตัวเอง", "Self-weight only") };
    case "results":
      if (s.busy) return { tone: "busy", text: tr("กำลังคำนวณ", "Solving") };
      if (!s.results) return { tone: "todo", text: tr("ยังไม่ได้คำนวณ", "Not run yet") };
      if (s.resultsStale) return { tone: "warn", text: tr("ต้องคำนวณใหม่", "Run it again") };
      return s.results.ok ? { tone: "ok", text: tr("คำนวณแล้ว", "Solved") } : { tone: "bad", text: tr("ไม่เสถียร", "Unstable") };
    case "design":
      if (s.checkBusy) return { tone: "busy", text: tr("กำลังตรวจ", "Checking") };
      if (s.check) return s.check.status === "ok" ? { tone: "ok", text: tr("ผ่านทุกข้อที่ตรวจ", "All checks pass") }
        : s.check.status === "fail" ? { tone: "bad", text: tr(`ไม่ผ่าน ${s.check.counts.fail} ส่วน`, `${s.check.counts.fail} part${s.check.counts.fail > 1 ? "s" : ""} fail`) }
          : { tone: "warn", text: tr("ตรวจไม่ครบ", "Not all covered") };
      return s.steel || s.rc || s.defl ? { tone: "warn", text: tr("ตรวจบางส่วน", "Partly checked") } : { tone: "todo", text: tr("ยังไม่ได้ตรวจ", "Not checked") };
    case "docs":
      return { tone: "todo", text: tr("รายงาน แบบ ราคา", "Report, drawings, cost") };
  }
}

/** The one button that the screen puts forward: analyse, then check. Nothing once both are done. */
export const nextAction = (s: Progress): "analyze" | "check" | null =>
  !s.model || !built(s.model) ? null : !s.results || s.resultsStale ? "analyze" : !s.results.ok ? null : !s.check ? "check" : null;
