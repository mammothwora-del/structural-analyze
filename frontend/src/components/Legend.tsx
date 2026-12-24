import { BANDS, cssColorAt, normalize, valueAt, type Scale } from "../lib/colormap";
import { fmt, type Display } from "../lib/display";
import { tr } from "../lib/lang";
import { useStore, useU } from "../store";
import { Group, Segments } from "./ui";

/** What the colours of the 3D view mean: value bands with the share of the members in each. */
export function Legend({ display, shellScale }: { display: Display; shellScale?: Scale | null }) {
  const { mode, set, colorTransform } = useStore();
  const shellSlabs = useStore((s) => s.results?.slab_model === "shell");
  const hasMesh = useStore((s) => !!s.results?.mesh);
  const { scale, values } = display;
  const u = useU();
  const show = (v: number) => (scale.kind ? u.f(scale.kind, v) : fmt(v, scale.max < 10 ? 2 : 0));
  // share of members (by their max value) in each band
  const counts = new Array(BANDS).fill(0);
  const ids = Object.keys(values);
  for (const id of ids) {
    const v = Math.max(...values[id]);
    const t = normalize(v, scale);
    counts[Math.min(BANDS - 1, Math.max(0, Math.floor(t * BANDS)))]++;
  }
  const bands = Array.from({ length: BANDS }, (_, k) => BANDS - 1 - k);
  const unit = scale.kind ? u.u(scale.kind) : scale.unit;
  return (
    <div className="absolute right-2 top-2 z-20 max-h-[calc(100%-16px)] w-[200px] overflow-y-auto rounded-lg border border-ink-700 bg-ink-900/95 px-3 pt-2.5 text-[12px] shadow-lg backdrop-blur">
      <div className="text-[13px] font-semibold leading-snug text-ink-100">{scale.label}</div>
      {unit !== "–" && <div className="text-ink-400">{tr("หน่วย", "Unit")} {unit}</div>}
      {mode === "reactions" ? <ReactionLegend /> : (
        <div className="mt-2 space-y-px pb-2.5">
          {bands.map((k) => {
            const hi = valueAt((k + 1) / BANDS, scale);
            const pct = ids.length ? (counts[k] / ids.length) * 100 : 0;
            return (
              <div key={k} className="flex items-center gap-2" title={tr(`${counts[k]} ชิ้นส่วนอยู่ในช่วงนี้`, `${counts[k]} members in this band`)}>
                <span className="num w-12 text-right text-ink-200">{scale.limit != null && k === BANDS - 1 ? `> ${show(scale.limit)}` : show(hi)}</span>
                <span className="h-4 w-7 rounded-sm" style={{ background: cssColorAt((k + 0.5) / BANDS) }} />
                <span className="num w-9 text-right text-ink-400">{pct < 0.05 ? "–" : `${pct.toFixed(pct < 10 ? 1 : 0)}%`}</span>
              </div>
            );
          })}
          <div className="num w-12 text-right text-ink-200">{show(scale.min)}</div>
        </div>
      )}
      {mode === "stress" && shellScale && <ShellSection scale={shellScale} />}
      <Group id="legend.notes" icon="info" title={tr("อ่านค่าอย่างไร", "How to read it")} open={false}>
        {mode !== "reactions" && (
          <div className="mb-2"><Segments small label={tr("การไล่สี", "Colour scale")} value={colorTransform} onChange={(t) => set({ colorTransform: t })} options={[["linear", tr("ไล่เท่ากัน", "Linear")], ["sqrt", tr("เน้นค่าน้อย", "√ scale")]]} /></div>
        )}
        <div className="space-y-1.5 text-[11.5px] leading-snug text-ink-400">
          {mode !== "reactions" && <p>{tr("ตัวเลข % คือสัดส่วนชิ้นส่วนที่ค่ามากสุดอยู่ในช่วงสีนั้น", "The % is the share of members whose largest value lies in that band.")}</p>}
          {scale.note && <p>{scale.note}</p>}
          {mode === "deformation" && hasMesh && <p>{tr("พื้นและผนังใช้สเกลสีเดียวกัน (จุดต่อของ shell FEM)", "Slabs and walls use the same |u| scale (shell FEM nodal displacements).")}</p>}
          {mode === "loadpath" && <p>{tr("จุดวิ่งไปตามทิศที่แรงไหล ยิ่งถี่แรงยิ่งมาก", "Particles move in the direction the load travels; density ∝ magnitude.")} {shellSlabs
            ? tr("ลูกศรในพื้นและผนังคือการไหลของแรงจาก shell FEM: φ = −(แรงบนหน้าตัด)·d สีตาม |φ| (kN/m)", "Arrows in slabs and walls show the load flux along d from the shell forces (FEM): φ = −(traction on a cut)·d, colour ∝ |φ| (kN/m).")
            : tr("ลูกศรบนพื้นคือการแบ่งพื้นที่รับน้ำหนักที่สมมติไว้", "Arrows on slabs show the assumed tributary transfer.")}{hasMesh && !shellSlabs ? tr(" ลูกศรในผนังมาจาก shell FEM", " Arrows in walls: shell FEM load flux.") : ""}</p>}
          {mode === "reactions" && <p>{tr("สีฐานราก = q_max / q_allow (ค่าที่ใส่เอง) ผิวใต้ฐานคือแรงดันดินแบบเส้นตรงของฐานแข็ง สมมติว่าฐานสัมผัสดินเต็มพื้นที่ สีชมพูคือฐานถูกยก สมมติฐานใช้ไม่ได้ ไม่ใช่การตรวจฐานรากทางธรณีเทคนิค", "Footing colour = q_max / q_allow (user input). Surfaces below footings show the linear contact pressure of a rigid footing, full contact assumed. Magenta = uplift (assumption invalid). Not a geotechnical design check.")}</p>}
          {mode === "stress" && shellScale && <p>{shellScale.signed ? tr("มีเครื่องหมาย: น้ำเงิน = ลบ แดง = บวก ", "Signed: blue = negative, red = positive. ") : ""}{tr("โมเมนต์ + คือดึงที่ผิวล่างของพื้น หน่วยแรงแบบยืดหยุ่น ไม่คิดรอยร้าว ไม่ใช่การออกแบบ", "Moments: + = tension at the panel's −z face (slab bottom). Elastic surface stresses, no cracking, no design check.")}</p>}
        </div>
      </Group>
    </div>
  );
}

const Bar = () => <div className="h-3.5 rounded-sm" style={{ background: `linear-gradient(90deg, ${[0, 0.25, 0.5, 0.75, 1].map((t) => cssColorAt(t)).join(",")})` }} />;

function ReactionLegend() {
  const u = useU();
  const qa = useStore((s) => s.model)!.settings.allowable_bearing;
  return (
    <div className="mb-3 mt-2 space-y-1">
      <Bar />
      <div className="num flex justify-between text-ink-300"><span>0</span><span>{u.f("soil", qa, 0)}</span></div>
      <div className="text-ink-400">{tr("ขวาสุดคือดินรับน้ำหนักได้", "Right end: allowable soil pressure")}</div>
    </div>
  );
}

function ShellSection({ scale }: { scale: Scale }) {
  const u = useU(), at = (t: number) => u.f(scale.kind!, scale.min + t * (scale.max - scale.min));
  return (
    <div className="mb-3 border-t border-ink-700 pt-2">
      <div className="text-[13px] font-semibold leading-snug text-ink-100">{tr("พื้นและผนัง", "Slabs and walls")}</div>
      <div className="mb-1 leading-snug text-ink-400">{scale.label}, {u.u(scale.kind!)}</div>
      <Bar />
      <div className="num flex justify-between text-ink-300"><span>{at(0)}</span><span>{at(0.5)}</span><span>{at(1)}</span></div>
    </div>
  );
}
