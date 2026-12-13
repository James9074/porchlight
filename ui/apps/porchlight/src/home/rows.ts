import { spending, type MockServer, type SpendRow } from '@fm/data';
export type Flow = 'all' | 'out' | 'in';
const counts = (r: SpendRow) => r.flow === 'spending' || r.flow === 'income' || r.flow === 'investment_income';
/** Everything spent or earned since a day, newest first. */
export const recentRows = (s: MockServer, from: string, flow: Flow = 'all', day: string | null = null): SpendRow[] => spending(s).everything.filter((r) => counts(r) && r.date >= from && (!day || r.date === day) && (flow === 'all' || (flow === 'out') === (r.flow === 'spending')));
/** Newest rows that are money spent or earned. Trades, transfers and repeats stay in Transactions. */
export function homeRows(s: MockServer, lines: number): SpendRow[] {
  const out: SpendRow[] = []; const seen = new Set<string>();
  for (const r of spending(s).everything) {
    if (!counts(r)) continue;
    // Repeats of one merchant in a day fold into one line, so they count once here.
    const k = r.date + '|' + r.merchantKey; const fresh = !seen.has(k); if (fresh && seen.size >= lines) { if (r.date !== out[out.length - 1]?.date) break; continue; }
    seen.add(k); out.push(r);
  }
  return out;
}
