/** Same merchant, same day, three or more times: one line that opens. Totals are the rows', untouched. */
import { totalOut, type SpendRow } from '@fm/data';
export type Line = { kind: 'row'; key: string; row: SpendRow } | { kind: 'run'; key: string; rows: SpendRow[]; amount: number; row: SpendRow };
export interface Day { date: string; lines: Line[]; out: number; count: number }
export function byDay(rows: readonly SpendRow[], collapse = true): Day[] {
  const days: Day[] = []; let cur: SpendRow[] = [], date = '';
  const flush = () => { if (cur.length) days.push({ date, lines: collapse ? runs(cur) : cur.map((row) => ({ kind: 'row', key: row.key, row })), out: totalOut(cur.filter((r) => r.spend)), count: cur.length }); cur = []; };
  for (const r of rows) { if (r.date !== date) { flush(); date = r.date; } cur.push(r); }
  flush(); return days;
}
function runs(rows: readonly SpendRow[]): Line[] {
  const g = new Map<string, SpendRow[]>(); for (const r of rows) { const k = r.merchantKey + '|' + r.account + '|' + r.node + '|' + (r.amount < 0); const a = g.get(k); if (a) a.push(r); else g.set(k, [r]); }
  return [...g].flatMap(([k, rs]): Line[] => (rs.length >= 3 ? [{ kind: 'run', key: 'run|' + rs[0]!.date + '|' + k, rows: rs, amount: rs.reduce((a, r) => a + Math.round(r.amount * 100), 0) / 100, row: rs[0]! }] : rs.map((row) => ({ kind: 'row', key: row.key, row }))));
}
