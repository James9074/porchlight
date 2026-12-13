/** The usual month as a band, day by day. A month far outside the others (a house move, a tax bill) does not get to set its edge. */
import { spending, type MockServer } from '@fm/data';
export interface Band { low: number[]; high: number[] }
const memo = new WeakMap<MockServer, { v: string; m: Map<string, Band | null> }>();
export function usualBand(s: MockServer, month: string, core = false): Band | null {
  const sp = spending(s), v = String(sp.version); let c = memo.get(s); if (!c || c.v !== v) memo.set(s, (c = { v, m: new Map() }));
  const id = month + (core ? 'c' : ''), hit = c.m.get(id); if (hit !== undefined) return hit;
  const p = sp.pace(month, { coreOnly: core }); let out: Band | null = null;
  if (p.low && p.high) {
    const lines = p.baseline.map((m) => { const q = sp.pace(m, { coreOnly: core }); return Array.from({ length: p.days }, (_, i) => q.actual[Math.min(i, q.days - 1)] ?? 0); });
    const ends = lines.map((l) => l[p.days - 1]!).sort((a, b) => a - b), mid = (ends[Math.floor((ends.length - 1) / 2)]! + ends[Math.ceil((ends.length - 1) / 2)]!) / 2;
    const keep = lines.filter((l) => l[p.days - 1]! <= mid * 1.5);
    out = keep.length >= 2 && keep.length < lines.length ? { low: p.low.map((_, i) => Math.min(...keep.map((l) => l[i]!))), high: p.high.map((_, i) => Math.max(...keep.map((l) => l[i]!))) } : { low: p.low, high: p.high };
    // The middle line always lies inside its band.
    if (p.median) out = { low: out.low.map((x, i) => Math.min(x, p.median![i]!)), high: out.high.map((x, i) => Math.max(x, p.median![i]!)) };
  }
  c.m.set(id, out); return out;
}
