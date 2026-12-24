/**
 * Names of the design checks, in the language of the screen. The server sends them in English; the words here are those
 * of the Thai calculation report (backend/structural/report_i18n.py). A word that is not in the list stays in English.
 * Clause numbers, symbols and combination names are not touched.
 */
import { lang } from "./lang";
import { shownName } from "./names";

const PHRASES: [string, string][] = Object.entries({
  // reinforced concrete: beams and columns
  "Axial + biaxial bending (P-M, load contour)": "แรงแกนร่วมกับโมเมนต์ดัดสองแกน (P-M)",
  "Axial compression": "แรงอัดตามแนวแกน",
  "Flexure, negative (top bars)": "โมเมนต์ลบ (เหล็กบน)", "Flexure, positive (bottom bars)": "โมเมนต์บวก (เหล็กล่าง)",
  "Steel ratio negative (top bars)": "อัตราส่วนเหล็ก โมเมนต์ลบ (เหล็กบน)", "Steel ratio positive (bottom bars)": "อัตราส่วนเหล็ก โมเมนต์บวก (เหล็กล่าง)",
  "Shear (vertical stirrups)": "แรงเฉือน (เหล็กปลอก)", "Torsion (closed stirrups)": "แรงบิด (เหล็กปลอกปิด)", "Shear + torsion: section size": "แรงเฉือน + แรงบิด: ขนาดหน้าตัด", "Torsion longitudinal steel Al": "เหล็กยืนรับแรงบิด Al",
  // slabs, stairs, footings
  "Minimum thickness (deflection not calculated)": "ความหนาน้อยสุด (ไม่ได้คำนวณการแอ่น)", "Minimum waist thickness (deflection not calculated)": "ความหนาท้องบันไดน้อยสุด (ไม่ได้คำนวณการแอ่น)",
  "Min. steel (shrinkage/temp.)": "เหล็กน้อยสุด (กันร้าว)", "Min. steel, distribution bars": "เหล็กน้อยสุด เหล็กกระจาย", "Min. vertical steel": "เหล็กตั้งน้อยสุด", "Min. horizontal steel": "เหล็กนอนน้อยสุด",
  "Min. steel across the strip": "เหล็กน้อยสุด ขวางแนวฐาน", "Min. steel along the strip": "เหล็กน้อยสุด ตามแนวฐาน", "Max. steel ratio": "อัตราส่วนเหล็กมากสุด",
  "Bar spacing across the strip": "ระยะเรียงเหล็กขวางแนวฐาน", "Bar spacing along the strip": "ระยะเรียงเหล็กตามแนวฐาน", "Bar spacing": "ระยะเรียงเหล็ก",
  "One-way shear at the support faces": "แรงเฉือนทางเดียวที่ผิวจุดรองรับ", "One-way shear across the strip, at d from the wall": "แรงเฉือนทางเดียวขวางแนวฐาน ห่างผนัง d", "One-way shear along the strip": "แรงเฉือนทางเดียวตามแนวฐาน", "One-way shear": "แรงเฉือนทางเดียว",
  "Two-way shear at d/2 around the column": "แรงเฉือนเจาะทะลุรอบเสา ที่ d/2", "Two-way shear around the most loaded pile": "แรงเฉือนเจาะทะลุรอบเข็มที่รับแรงมากสุด", "Two-way shear at a column on the strip": "แรงเฉือนเจาะทะลุที่เสาบนฐาน", "Two-way shear around a pile": "แรงเฉือนเจาะทะลุรอบเข็ม",
  "Development beyond the column face": "ระยะฝังเลยผิวเสา", "Bearing at the column base": "แรงแบกทานที่โคนเสา", "Central band": "แถบกลางฐาน", "Dowels (column bars into the footing)": "เหล็กเดือย (เหล็กเสาฝังในฐาน)", "Dowel embedment (compression development)": "ระยะฝังเหล็กเดือย (รับแรงอัด)",
  "Depth above the bottom bars": "ความลึกเหนือเหล็กล่าง", "Overturning (service), FS = (B/2) / e": "พลิกคว่ำ (น้ำหนักใช้งาน) FS = (B/2) / e", "Overturning (service), FS = edge distance / e": "พลิกคว่ำ (น้ำหนักใช้งาน) FS = ระยะถึงขอบ / e", "Overturning (service)": "พลิกคว่ำ (น้ำหนักใช้งาน)",
  "Resultant inside the footing (factored loads)": "แรงลัพธ์อยู่ในฐาน (น้ำหนักประลัย)", "Soil bearing (service)": "แรงแบกทานของดิน (น้ำหนักใช้งาน)", "Load on the most loaded pile (service)": "แรงลงเข็มต้นที่มากสุด (น้ำหนักใช้งาน)",
  "Anchorage of the bars beyond the wall face": "ระยะฝังเหล็กเลยผิวผนัง", "Wall bars into the footing, 90° hook on the mat": "เหล็กผนังฝังในฐาน งอฉาก 90°", "section normal to": "หน้าตัดตั้งฉากกับแนว", "bars along": "เหล็กแนว",
  "short span": "ช่วงสั้น", "long span": "ช่วงยาว", "main bars": "เหล็กหลัก", "distribution bars": "เหล็กกระจาย", "Flexure": "โมเมนต์ดัด",
  // walls
  "In-plane bending with axial force": "โมเมนต์ในระนาบร่วมกับแรงแกน", "In-plane + out-of-plane bending (linear load contour)": "โมเมนต์ในระนาบ + นอกระนาบ", "Out-of-plane bending with axial force, 1 m strip": "โมเมนต์นอกระนาบร่วมกับแรงแกน แถบ 1 ม.",
  "Slenderness kLu/r": "ความชะลูด kLu/r", "In-plane shear": "แรงเฉือนในระนาบ", "Out-of-plane shear, 1 m strip": "แรงเฉือนนอกระนาบ แถบ 1 ม.", "Spacing of the vertical bars": "ระยะเรียงเหล็กตั้ง", "Spacing of the horizontal bars": "ระยะเรียงเหล็กนอน",
  "Horizontal bars: shear + net tension + bending": "เหล็กนอน: แรงเฉือน + แรงดึงสุทธิ + โมเมนต์", "Shear friction at the joint under the wall": "แรงเสียดทานเฉือนที่รอยต่อใต้ผนัง", "Two layers of bars in walls thicker than 25 cm": "ผนังหนาเกิน 25 ซม. ต้องมีเหล็กสองชั้น",
  // steel
  "Cross-section: bending + axial + shear": "หน้าตัด: โมเมนต์ + แรงแกน + แรงเฉือน", "Biaxial bending with LTB (axial tension neglected)": "โมเมนต์สองแกนร่วมกับการโก่งเดาะทางข้าง (ไม่คิดแรงดึง)", "Axial + bending interaction": "ผลร่วมแรงแกนและโมเมนต์ดัด", "Biaxial bending": "โมเมนต์ดัดสองแกน",
  "Major-axis bending": "โมเมนต์ดัดรอบแกนหลัก", "Minor-axis bending": "โมเมนต์ดัดรอบแกนรอง", "Compression resistance": "กำลังรับแรงอัดของหน้าตัด", "Buckling interaction (Annex B)": "ผลร่วมการโก่งเดาะ (ภาคผนวก B)", "Flexural buckling": "การโก่งเดาะดัด",
  "Lateral-torsional buckling": "การโก่งเดาะทางข้าง", "lateral-torsional buckling": "การโก่งเดาะทางข้าง", "flexural-torsional": "การโก่งเดาะดัดร่วมบิด", "flange local buckling": "การโก่งเดาะเฉพาะที่ของปีก", "local buckling": "การโก่งเดาะเฉพาะที่",
  "Tension (gross yielding)": "แรงดึง (หน้าตัดคราก)", "Tension (gross section)": "แรงดึง (หน้าตัดทั้งหมด)", "Torsion (HSS)": "แรงบิด (ท่อ)", "Torsion (hollow section)": "แรงบิด (ท่อ)", "major axis": "แกนหลัก", "minor axis": "แกนรอง", "torsional": "การโก่งเดาะบิด", "flexural": "การโก่งเดาะดัด", "yielding": "การคราก", "Compression": "แรงอัด",
  // purlins
  "Bending normal to the roof, top flange compressed": "โมเมนต์ตั้งฉากหลังคา ปีกบนรับอัด", "Bending normal to the roof, bottom flange compressed": "โมเมนต์ตั้งฉากหลังคา ปีกล่างรับอัด", "Bending parallel to the roof": "โมเมนต์ขนานหลังคา", "Bending + shear of the web": "โมเมนต์ร่วมแรงเฉือนที่เอว",
  "Shear of the web": "แรงเฉือนที่เอว", "Shear parallel to the roof (flanges)": "แรงเฉือนขนานหลังคา (ที่ปีก)", "Deflection, dead + live load": "การแอ่นตัว น้ำหนักคงที่ + จร", "Deflection, live load": "การแอ่นตัว น้ำหนักจร", "Deflection, wind": "การแอ่นตัว ลม", "(flanges)": "(ที่ปีก)",
  // crane runway
  "Vertical + lateral bending (lateral on the top flange)": "โมเมนต์แนวดิ่ง + ด้านข้าง (ด้านข้างลงปีกบน)", "Vertical bending + longitudinal force": "โมเมนต์แนวดิ่ง + แรงตามราง", "Vertical bending": "โมเมนต์แนวดิ่ง", "Shear, a wheel at the support": "แรงเฉือน ล้ออยู่ที่จุดรองรับ",
  "Web local yielding under a wheel": "เอวครากใต้ล้อ", "Web crippling under a wheel": "เอวยู่ใต้ล้อ", "Lateral deflection of the top flange": "การแอ่นด้านข้างของปีกบน", "Vertical deflection": "การแอ่นแนวดิ่ง",
  // connections
  "Plate bending (thickness)": "โมเมนต์ในแผ่นฐาน (ความหนา)", "Weld column to plate": "รอยเชื่อมเสากับแผ่นฐาน", "Column wall at the weld": "ผนังเสาที่รอยเชื่อม", "Concrete bearing": "แรงแบกทานของคอนกรีต", "J-bolt steel tension": "เจโบลท์รับแรงดึง", "J-bolt hook pullout": "ขอเจโบลท์หลุด", "J-bolt steel shear": "เจโบลท์รับแรงเฉือน",
  "Concrete breakout, tension": "คอนกรีตแตกหลุด แรงดึง", "Concrete breakout, shear": "คอนกรีตแตกหลุด แรงเฉือน", "Concrete pryout": "คอนกรีตงัดหลุด", "Tension-shear interaction": "แรงดึงร่วมแรงเฉือน", "Weld chord to column": "รอยเชื่อมคอร์ดกับเสา", "Weld column to cap plate": "รอยเชื่อมเสากับแผ่นหัวเสา",
  // retaining wall
  "Overturning about the toe, FS required / available": "พลิกคว่ำรอบปลายฐาน FS ต้องการ / ที่มี", "Sliding, FS required / available": "ลื่นไถล FS ต้องการ / ที่มี", "Eccentricity": "ระยะเยื้องศูนย์", "Bearing pressure at the toe": "แรงแบกทานที่ปลายฐาน", "Bearing pressure": "แรงแบกทาน",
  ": minimum steel": ": เหล็กน้อยสุด", ": maximum steel 0.75 ρb": ": เหล็กมากสุด 0.75 ρb", ": bending": ": โมเมนต์ดัด", "Stem: shear at the top of the base": "ผนัง: แรงเฉือนที่หลังฐาน", "Stem bars: hook in the base, ldh": "เหล็กผนัง: ของอในฐาน ldh", "Toe: shear at d from the stem": "ปลายฐาน: แรงเฉือนห่างผนัง d", "Heel: shear (largest, stem face included)": "ส้นฐาน: แรงเฉือนมากสุด",
  "anchorage past the stem to the toe": "ระยะฝังเลยผนังไปทางปลายฐาน", "anchorage beyond the stem face": "ระยะฝังเลยผิวผนัง", "Punching at a pile": "เจาะทะลุที่เสาเข็ม", "Key: shear at the base": "เดือย: แรงเฉือนที่ท้องฐาน", "90° hook": "งอฉาก 90°", "(straight)": "(เหล็กตรง)", "Heel bars": "เหล็กส้นฐาน", "Stem": "ผนัง", "Toe": "ปลายฐาน", "Heel": "ส้นฐาน",
  // seismic
  "Lateral system": "ระบบรับแรงด้านข้าง", "Torsion in plan": "การบิดในแปลน", "Static method": "วิธีแรงสถิต", "Storey drift": "การเคลื่อนตัวระหว่างชั้น", "Soft storey": "ชั้นอ่อน",
  // reasons a part was not checked
  "the safe load of a pile is not entered": "ยังไม่ได้ใส่กำลังรับน้ำหนักปลอดภัยของเข็ม", " kN on a pile, safe load ": " kN ต่อเข็ม กำลังปลอดภัย ",
  "bottom": "ล่าง", "top": "บน", "Torsion": "แรงบิด", "Shear": "แรงเฉือน", "Tension": "แรงดึง", "case ": "กรณี ", ", limit ": ", เกณฑ์ ",
} satisfies Record<string, string>).sort((a, b) => b[0].length - a[0].length);

const PILE = /pile in tension ([\d.]+) kN under factored loads \(([^)]*)\): the pile's tension capacity and its connection to the cap are not checked/;
const CAP = /; the cap then bends upwards \(([\d.]+) kN·m\) and its top bars are not designed/;
const LEGS = /\(ties, (\d+) legs\)/;
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Longest phrase first; a phrase that starts or ends with a letter only matches whole words. */
const ALL = new RegExp(PHRASES.map(([en]) => `${/^\w/.test(en) ? "\\b" : ""}${esc(en)}${/\w$/.test(en) ? "\\b" : ""}`).join("|"), "g");
const TH = new Map(PHRASES);

export function checkName(name: string | null | undefined): string {
  if (!name) return "";
  return lang() === "en" ? name : name.replace(PILE, "เสาเข็มรับแรงถอน $1 kN จากน้ำหนักประลัย ($2) ยังไม่ได้ตรวจกำลังรับแรงถอนและรอยต่อหัวเข็ม").replace(CAP, " ฐานดัดขึ้น ($1 kN·m) และยังไม่ได้ออกแบบเหล็กบน").replace(LEGS, "(เหล็กปลอกเสา $1 ขา)").replace(ALL, (m) => TH.get(m)!);
}

/** "Column B2 storey 1: Axial compression": a member and its check. */
export const partCheck = (text: string) => (lang() === "en" ? text : checkName(shownName(text)));
