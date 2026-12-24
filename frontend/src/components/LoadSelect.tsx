import { tr } from "../lib/lang";
import { shownName } from "../lib/names";
import { baseLoad, pdeltaId, useStore } from "../store";

/** Case or combination that the 3D view shows. `base`: without the second-order result, for the runs that start from a load. */
export function LoadSelect({ className = "", base = false }: { className?: string; base?: boolean }) {
  const { model, loadSel, set, pdelta } = useStore();
  if (!model) return null;
  return (
    <select className={`input ${className}`} aria-label={tr("น้ำหนักที่แสดง", "Load shown")} title={tr("กรณีหรือชุดรวมน้ำหนักที่แสดง", "Load case or combination that is shown")} value={base ? baseLoad(loadSel) : loadSel} onChange={(e) => set({ loadSel: e.target.value })}>
      <optgroup label={tr("กรณีน้ำหนัก", "Load cases")}>{model.load_cases.map((c) => <option key={c.id} value={c.id}>{c.id}: {shownName(c.name)}</option>)}</optgroup>
      <optgroup label={tr("ชุดรวมน้ำหนัก", "Combinations")}>{model.combinations.map((c) => <option key={c.id} value={c.id}>{c.id === c.name ? c.id : `${c.id}: ${c.name}`}</option>)}</optgroup>
      {pdelta && !base && <optgroup label="P-Delta"><option value={pdeltaId(pdelta.load)}>P-Delta, {pdelta.load}</option></optgroup>}
    </select>
  );
}
