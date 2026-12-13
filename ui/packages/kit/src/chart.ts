import { scaleLinear, scaleTime, scaleBand, type ScaleLinear, type ScaleTime } from 'd3-scale';
import { line, area, curveStepAfter, curveMonotoneX, curveLinear } from 'd3-shape';
import { bisector, extent } from 'd3-array';
export { scaleLinear, scaleTime, scaleBand, line, area, curveStepAfter, curveMonotoneX, curveLinear, bisector, extent };
export type { ScaleLinear, ScaleTime };
/** Round money ticks, 1/2/2.5/5 steps, at most `n`. */
export function niceTicks(min: number, max: number, n = 4): number[] {
  if (!(max > min)) return [min];
  const raw = (max - min) / n, p = 10 ** Math.floor(Math.log10(raw)); const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw)!;
  const out: number[] = []; for (let v = Math.ceil(min / step - 1e-9) * step; v <= max + step * 1e-6; v += step) out.push(Math.round(v * 1e6) / 1e6); return [...new Set(out)];
}
export interface TimeTick { t: number; label: string; major: boolean }
const D = (y: number, m: number, d = 1) => Date.UTC(y, m, d);
/** Calendar ticks in UTC that never crowd: picks hour/day/week/month/quarter/year by px density. Majors carry the year. */
export function timeTicks(t0: number, t1: number, px: number, minGap = 64): TimeTick[] {
  const span = t1 - t0, day = 86400000, per = span / Math.max(1, px / minGap); const out: TimeTick[] = [];
  const M = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const a = new Date(t0);
  if (per <= 25 * 60e3 * 60 * 0.5) return out;
  if (per < 28 * day) { const step = [1, 2, 7, 14].find((s) => s * day >= per) ?? 14; let d = Math.ceil(t0 / day) * day; if (step >= 7) { while (new Date(d).getUTCDay() !== 1) d += day; } for (; d <= t1; d += step * day) { const x = new Date(d); out.push({ t: d, label: M[x.getUTCMonth()] + ' ' + x.getUTCDate(), major: x.getUTCDate() <= step && x.getUTCMonth() === 0 }); } return out; }
  const months = [1, 2, 3, 6, 12, 24, 60].find((m) => m * 30.4 * day >= per) ?? 120; const y0 = a.getUTCFullYear();
  for (let k = 0; ; k += months) { const t = D(y0 + Math.floor(k / 12), k % 12); if (t > t1) break; if (t < t0) continue; const x = new Date(t); const jan = x.getUTCMonth() === 0; out.push({ t, label: months >= 12 || jan ? String(x.getUTCFullYear()) : M[x.getUTCMonth()]!, major: jan }); if (k > 2400) break; }
  return out;
}
/** Index of the nearest point by x value. */
export function nearest<T>(pts: T[], x: (p: T) => number, v: number): number { if (!pts.length) return -1; const i = bisector(x).left(pts, v); if (i <= 0) return 0; if (i >= pts.length) return pts.length - 1; return v - x(pts[i - 1]!) < x(pts[i]!) - v ? i - 1 : i; }
/** Keep labels from colliding: pushes 1-D labels apart within [lo, hi]. Returns adjusted positions in input order. */
export function spread(pos: number[], gap: number, lo: number, hi: number): number[] {
  const idx = pos.map((p, i) => ({ p, i })).sort((a, b) => a.p - b.p); for (let k = 1; k < idx.length; k++) idx[k]!.p = Math.max(idx[k]!.p, idx[k - 1]!.p + gap);
  const over = idx.length ? idx[idx.length - 1]!.p - hi : 0; if (over > 0) { idx[idx.length - 1]!.p = hi; for (let k = idx.length - 2; k >= 0; k--) idx[k]!.p = Math.min(idx[k]!.p, idx[k + 1]!.p - gap); }
  if (idx.length && idx[0]!.p < lo) { idx[0]!.p = lo; for (let k = 1; k < idx.length; k++) idx[k]!.p = Math.max(idx[k]!.p, idx[k - 1]!.p + gap); }
  const out: number[] = []; idx.forEach((e) => { out[e.i] = e.p; }); return out;
}
/** Downsample a daily series to about n points, keeping first, last, and each bucket's min and max so steps survive. */
export function downsample<T>(pts: T[], n: number, y: (p: T) => number): T[] {
  if (pts.length <= n || n < 8) return pts; const out: T[] = [pts[0]!]; const b = (pts.length - 2) / (n / 2);
  for (let i = 0; i < n / 2; i++) { const s = 1 + Math.floor(i * b), e = Math.min(pts.length - 1, 1 + Math.floor((i + 1) * b)); if (s >= e) continue; let lo = s, hi = s; for (let k = s; k < e; k++) { if (y(pts[k]!) < y(pts[lo]!)) lo = k; if (y(pts[k]!) > y(pts[hi]!)) hi = k; } out.push(pts[Math.min(lo, hi)]!); if (lo !== hi) out.push(pts[Math.max(lo, hi)]!); }
  out.push(pts[pts.length - 1]!); return out;
}
/** Tooltip placement that stays inside [0,w] and prefers the side away from the pointer. */
export const tipX = (x: number, w: number, tw: number, gap = 14): number => Math.max(0, Math.min(w - tw, x + gap + tw > w ? x - gap - tw : x + gap));
