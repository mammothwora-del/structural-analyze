import type { Footing, Model } from "./types";

/**
 * Soil contact pressure under a rigid rectangular footing (linear distribution,
 * full contact assumed): q(x, y) = N/A + c*y + b*x, from the column base reaction.
 *
 * reaction R = [Rx, Ry, Rz, Mx, My, Mz] is the force of the support on the structure.
 * The column pushes the footing with -R at the top of the footing; the footing base
 * lies t below the support node, so horizontal reactions add a moment H*t.
 * footingWeight (kN) is added to N.
 * Footing B is along global X, L along global Y.
 */
export function footingPressure(R0: number[], f: Footing, footingWeight: number, pedestal = 0) {
  // on a pedestal (steel column) the support node is `pedestal` metres above the footing
  const R = [R0[0], R0[1], R0[2], R0[3] - pedestal * R0[1], R0[4] + pedestal * R0[0]];
  const A = f.B * f.L;
  const N = R[2] + footingWeight; // downward load on soil
  // moment applied to footing about its base centre (vector)
  const Mc = [-R[3] + f.t * R[1], -R[4] - f.t * R[0]];
  const Ix = (f.B * f.L ** 3) / 12; // about X axis (variation along y)
  const Iy = (f.L * f.B ** 3) / 12; // about Y axis (variation along x)
  const c = -Mc[0] / Ix; // dq/dy
  const b = Mc[1] / Iy;  // dq/dx
  const q0 = N / A;
  const corners = [
    [-f.B / 2, -f.L / 2], [f.B / 2, -f.L / 2], [f.B / 2, f.L / 2], [-f.B / 2, f.L / 2],
  ].map(([x, y]) => q0 + b * x + c * y);
  const qmax = Math.max(...corners), qmin = Math.min(...corners);
  const ex = N !== 0 ? Mc[1] / N : 0, ey = N !== 0 ? -Mc[0] / N : 0;
  return { N, q0, b, c, corners, qmax, qmin, ex, ey, uplift: qmin < 0, at: (x: number, y: number) => q0 + b * x + c * y };
}

/** Height (m) and weight (kN, 25 kN/m3) of the pedestal under a steel column's base plate (Connections input), as in the
 *  backend's pedestal_at(). */
export function pedestalAt(model: Model, node: string): { h: number; weight: number } {
  const p = model.connections?.base_plate?.pedestal;
  if (!p) return { h: 0, weight: 0 };
  const steel = model.elements.some((e) => (e.i === node || e.j === node) && (e.type === "column" || e.role === "column")
    && model.materials[model.sections[e.section]?.material ?? ""]?.kind === "steel");
  return steel ? { h: p.h || 0, weight: 25 * p.bx * p.by * (p.h || 0) } : { h: 0, weight: 0 };
}

/** Contact pressure under the footing of a support: own weight of footing and pedestal with the dead load factor ``dlf``. */
export function supportPressure(model: Model, node: string, R: number[], f: Footing, dlf: number) {
  const ped = pedestalAt(model, node);
  return footingPressure(R, f, (25 * f.B * f.L * f.t + ped.weight) * dlf, ped.h);
}
