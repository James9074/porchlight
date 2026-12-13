/** What changed over the chart's range, on the chart's own basis: the parts add up to the change printed over the line. */
import { attribution, worthHistory, type MockServer } from '@fm/data';
import { rangeStart, type Range } from './state.svelte';
export interface Part { key: string; label: string; v: number }
export interface Move { rows: Part[]; total: number; from: string }
export function moveOf(s: MockServer, range: Range): Move | null {
  const f = rangeStart(s, range), hist = worthHistory(s), first = hist.find((p) => p.date >= f), end = hist[hist.length - 1]; if (!first || !end) return null;
  const a = attribution(s, first.date); if (!a) return null;
  const total = end.financial - first.financial;
  const rows: Part[] = a.parts.filter((p) => p.value !== null).map((p) => ({ key: p.key, label: p.label, v: p.value! }));
  // a move between accounts that did not land on one day is the brokerage's
  const rest = total - rows.reduce((t, r) => t + r.v, 0);
  if (Math.abs(rest) >= .5) { const b = rows.find((r) => r.key === 'brokerage'); if (b) b.v += rest; else rows.unshift({ key: 'brokerage', label: 'Brokerage', v: rest }); }
  return { rows: rows.filter((r) => Math.abs(r.v) >= .5), total, from: first.date };
}
