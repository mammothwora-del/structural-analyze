/**
 * Names that the generators write into a new model (load cases, labels of members, name of the model) in the language of
 * the screen. Only what is shown changes: the model and the report keep the text of the generator, and a name that the
 * user typed is not touched.
 */
import { lang } from "./lang";

const WORDS: [RegExp, string][] = [
  // load cases
  [/^Dead load \(self weight\)$/, "น้ำหนักตัวเองของโครงสร้าง"],
  [/^Superimposed dead load \(finishes, walls, roof covering\)$/, "น้ำหนักคงที่เพิ่ม (วัสดุตกแต่ง ผนัง หลังคา)"],
  [/^Superimposed dead load \(roof\)$/, "น้ำหนักคงที่เพิ่ม (หลังคา)"],
  [/^Superimposed dead load$/, "น้ำหนักคงที่เพิ่ม (วัสดุตกแต่ง ผนัง)"],
  [/^Roof live load$/, "น้ำหนักจรบนหลังคา"], [/^Live load$/, "น้ำหนักจร"],
  [/^Wind ([+-][XY]) \(simplified net pressure.*\)$/, "ลมทิศ $1 (แบบย่อ)"],
  [/^Seismic ([+-][XY]) \(ELF, Cs=(.*)\)$/, "แผ่นดินไหวทิศ $1 (Cs = $2)"],
  [/^Seismic ([XY]) \(DPT 1301\/1302, /, "แผ่นดินไหวทิศ $1 (มยผ. 1301/1302, "],
  // members, slabs, walls
  [/^Ground beam /, "คานคอดิน "], [/^Main beam /, "คานหลัก "], [/^Secondary beam /, "คานรอง "], [/^Ridge beam /, "อกไก่ "], [/^Roof beam on posts /, "คานรับหลังคาบนดั้ง "], [/^Beam /, "คาน "],
  [/^Column /, "เสา "], [/^Stub column /, "ตอม่อ "], [/^Balcony /, "ระเบียง "], [/ cantilever beam$/, " คานยื่น"], [/ edge beam$/, " คานขอบ"], [/^Rib \(meridian\)$/, "ซี่โดม"], [/^Ring member$/, "วงแหวนโดม"], [/ span (\d+)$/, " ช่วงที่ $1"], [/^King post /, "ดั้ง "], [/^Hip rafter overhang /, "ตะเฆ่สันส่วนยื่น "], [/^Hip rafter /, "ตะเฆ่สัน "], [/^Rafter overhang /, "จันทันส่วนยื่น "], [/^Rafter /, "จันทัน "],
  [/^Fascia /, "เชิงชาย "], [/^Purlin /, "แป "], [/^Eave strut /, "อะเส "], [/^Floor slab /, "พื้น "], [/^Slab /, "พื้น "], [/^Stair /, "บันได "], [/^Footing /, "ฐานราก "], [/^Wall ([A-Z\d])/, "ผนัง $1"],
  [/^Roof brace /, "ค้ำยันหลังคา "], [/^Wall brace /, "ค้ำยันผนัง "], [/^Vertical brace /, "ค้ำยันแนวดิ่ง "], [/^Bottom-chord tie /, "ตัวยึดคอร์ดล่าง "],
  [/^Truss (F[\d.]+) chord /, "คอร์ดโครงถัก $1 "], [/^Truss (F[\d.]+) web /, "ตัวแทรกโครงถัก $1 "], [/^chord /, "คอร์ด "], [/^web /, "ตัวแทรก "],
  [/^purlin /, "แป "], [/^truss /, "โครงถัก "], [/^(main_beam|main|beam) /, "คาน "], [/^(secondary_beam|secondary) /, "คานรอง "], [/^ground_beam /, "คานคอดิน "], [/^column /, "เสา "], [/^joint /, "จุดต่อ "],
  [/^Bottom chord$/, "คอร์ดล่าง"], [/^Top chord$/, "คอร์ดบน"], [/^Diagonal$/, "เส้นทแยง"], [/^Arch member$/, "ซี่โค้ง"], [/^Edge member$/, "คานขอบ"], [/^Longitudinal member$/, "เส้นตามยาว"],
  // parts of a label
  [/ landing beam$/, " คานชานพัก"], [/ landing$/, " ชานพัก"], [/\bflight (\d)/, "ช่วงที่ $1"], [/\bstorey (\d)/g, "ชั้น $1"], [/\bfloor (\d)/g, "ชั้น $1"], [/\bbay /, "ช่วง "], [/\broof (\d)/g, "หลังคา $1"], [/ line ([A-Z]|\d+)\b/, " แนว $1"], [/ Roof$/, " ชั้นหลังคา"], [/^(ระเบียง .*) slab$/, "พื้น$1"], [/ and (\d+) more$/, " และอีก $1"],
  // models
  [/^Generated building$/, "อาคารจากแบบสำเร็จ"], [/^Generated house$/, "บ้านจากแบบสำเร็จ"], [/^Drawn model$/, "โมเดลที่วาดเอง"],
  [/^Warehouse ([\d.]+ × [\d.]+) m \(portal frame\)$/, "โกดัง $1 ม. (พอร์ทัลเฟรม)"], [/^Warehouse ([\d.]+ × [\d.]+) m \((.*) trusses\)$/, "โกดัง $1 ม. (โครงถักแบบ $2)"], [/แบบ pitched\)$/, "แบบ Pratt)"], [/แบบ howe roof\)$/, "แบบ Howe)"],
  [/^Space truss ([\d.]+ × [\d.]+) m$/, "หลังคาโครงถัก 3 มิติ $1 ม."], [/^Barrel vault ([\d.]+ × [\d.]+) m \((.*)\)$/, "หลังคาโค้ง $1 ม. ($2)"], [/^Dome (Ø[\d.]+) m \((.*)\)$/, "โดม $1 ม. ($2)"], [/^([A-Z]\w*) truss ([\d.]+) m$/, "โครงถัก $1 ช่วง $2 ม."],
];

export function shownName(name: string | undefined | null): string {
  if (!name) return "";
  return lang() === "en" ? name : WORDS.reduce((s, [a, b]) => s.replace(a, b), name);
}

/** Kinds of members in the quantities. */
const ROLES: Record<string, string> = {
  column: "เสา", beam: "คาน", main_beam: "คานหลัก", secondary_beam: "คานรอง", ground_beam: "คานคอดิน", stair_beam: "คานบันได", roof_beam: "คานหลังคา", rafter: "จันทัน", hip: "ตะเฆ่สัน", ridge: "อกไก่", chord: "คอร์ด", web: "ตัวแทรก", purlin: "แป",
  eave: "อะเส", tie: "ตัวยึดคอร์ดล่าง", brace: "ค้ำยัน", roof_brace: "ค้ำยันหลังคา", wall_brace: "ค้ำยันผนัง", vertical_brace: "ค้ำยันแนวดิ่ง", fascia: "เชิงชาย", king_post: "ดั้ง", post: "ดั้ง", diagonal: "เส้นทแยง",
};
export const roleName = (role: string) => (lang() === "en" ? role.replace(/_/g, " ") : ROLES[role.replace(/ /g, "_")] ?? role.replace(/_/g, " "));

/** Words in the bar and size descriptions of the typical details ("Bottom, short: DB10 @ 0.20"). */
const BARS: [RegExp, string][] = [
  [/^Along, top/, "ตามยาว บน"], [/^Along/, "ตามยาว"], [/^Across/, "ขวางฐาน"], [/^Vertical/, "เหล็กยืน"], [/^Horizontal/, "เหล็กนอน"], [/^Ends/, "ปลายผนัง"], [/^Bottom, short/, "ล่าง ด้านสั้น"], [/^Bottom, long/, "ล่าง ด้านยาว"], [/^Top, short/, "บน ด้านสั้น"], [/^Top, long/, "บน ด้านยาว"],
  [/^Bottom/, "ล่าง"], [/^Top/, "บน"], [/^Side/, "ข้าง"], [/^Distribution/, "กระจาย"], [/ each face/, " ต่อด้าน"], [/ \((\d) layers\)/, " ($1 ชั้น)"], [/ \(one layer\)/, " (ชั้นเดียว)"], [/ \(constructive\)/, " (เหล็กยึด)"], [/ piles/, " ต้น (เสาเข็ม)"], [/ m wide/, " m กว้าง"], [/\bwaist\b/, "ท้องบันได"], [/ legs/, " ขา"], [/ \(closed\)/, " (ปลอกปิด)"],
];
export const barText = (text: string) => (lang() === "en" ? text : BARS.reduce((s, [a, b]) => s.replace(a, b), text));

/** Cross-section of a pile. */
const PILES: Record<string, string> = { hexagon: "หกเหลี่ยม", square: "สี่เหลี่ยม", I: "รูปตัว I", round: "กลม" };
export const pileShape = (shape: string) => (lang() === "en" ? shape : PILES[shape] ?? shape);

/** Parts of CHECK ALL (label from the server) in the language of the screen, with their icon. */
const PARTS: Record<string, string> = {
  "Analysis: stability and equilibrium": "การวิเคราะห์: เสถียรภาพและสมดุล", "Steel members": "ชิ้นส่วนเหล็ก", "RC columns": "เสา คสล.", "RC beams": "คาน คสล.", "Footings": "ฐานราก", "Slabs": "พื้น", "Stairs": "บันได",
  "Base plates and anchors": "แผ่นฐานและสลักยึด", "Truss joints": "จุดต่อโครงถัก", "Piles": "เสาเข็ม", "RC walls": "ผนัง คสล.", "Footings under walls": "ฐานรากใต้ผนัง",
  "Deflection of beams": "การแอ่นของคาน", "Deflection of trusses": "การแอ่นของโครงถัก", "Drift of columns": "การเซของเสา", "Seismic rules, DPT 1301/1302-61": "ข้อกำหนดแผ่นดินไหว มยผ. 1301/1302-61",
  "Seismic hoops of beams": "เหล็กปลอกคานต้านแผ่นดินไหว", "Seismic hoops of columns": "เหล็กปลอกเสาต้านแผ่นดินไหว", "Beam-column joints": "ข้อต่อคาน-เสา", "Special walls": "ผนังเหนียวพิเศษ", "Seismic details": "รายละเอียดต้านแผ่นดินไหว",
};
export const partLabel = (label: string) => (lang() === "en" ? label : PARTS[label] ?? label);

/** What CHECK ALL found missing in the model. */
export function todoText(t: { key: "wind" | "seismic" | "connections"; text: string }): string {
  if (lang() === "en") return t.text;
  const out: string[] = [];
  if (t.key === "wind") {
    if (/only a simplified/.test(t.text)) out.push("มีแค่กรณีลมแบบย่อ ควรคิดแรงลมตาม มยผ. 1311-50");
    if (/no wind case/.test(t.text)) out.push("ยังไม่มีกรณีแรงลม คิดตาม มยผ. 1311-50 ได้");
    const low = /wind factor of combination (\S+)(?: and (\d+) more)? is under/.exec(t.text);
    if (low) out.push(`ตัวคูณแรงลมของชุดรวม ${low[1]}${low[2] ? ` และอีก ${low[2]} ชุด` : ""} ต่ำกว่า 1.6 ของกฎกระทรวง พ.ศ. 2566 ข้อ 7 ให้ปรับในขั้นน้ำหนัก`);
  }
  if (t.key === "seismic") {
    if (/only a user-coefficient/.test(t.text)) out.push("มีแค่แรงแผ่นดินไหวที่ใส่สัมประสิทธิ์เอง ถ้าพื้นที่อยู่ในกฎกระทรวงต้องคิดตาม มยผ. 1301/1302-61");
    if (/no seismic case/.test(t.text)) out.push("ยังไม่มีกรณีแผ่นดินไหว ต้องมีถ้าพื้นที่อยู่ในกฎกระทรวง");
    const old = /Combination (\S+)(?: and (\d+) more)? from an older version/.exec(t.text);
    if (old) out.push(`ชุดรวม ${old[1]}${old[2] ? ` และอีก ${old[2]} ชุด` : ""} มาจากรุ่นเก่า ใช้ 1.2D + 1.0L + 1.0E แต่ มยผ. 1301/1302-61 ข้อ 2.5.2 ให้ใช้ 0.75(1.4D + 1.7L) + 1.0E ให้คิดแรงแผ่นดินไหวใหม่ หรือสร้างโมเดลใหม่`);
  }
  if (t.key === "connections") {
    if (/Connections \(base plates/.test(t.text)) out.push("ยังไม่ได้ใส่จุดต่อ (แผ่นฐาน จุดต่อโครงถัก) จึงยังไม่ได้ตรวจ");
    if (/piles are not entered/.test(t.text)) out.push("ยังไม่ได้ใส่จำนวนและกำลังรับน้ำหนักปลอดภัยของเสาเข็ม จึงยังไม่ได้ตรวจแรงลงเข็ม");
  }
  return out.join(" ") || t.text;
}
