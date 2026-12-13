/** What is coming, shaped for lists: days with their events, and the known bills of a month as a running total. */
import { aheadEvents, spending, type AheadEvent, type MockServer } from '@fm/data';
import { addDays, money, weekday } from './fmt';
/** What counts as spending: bills, subscriptions, and payments of cards whose charges are not tracked. Paying a tracked card moves money already counted. */
export const spends = (e: AheadEvent): boolean => e.amount != null && e.amount < 0 && (e.kind === 'bill' || e.kind === 'subscription' || (e.kind === 'card-payment' && !!e.ref.bill));
/** Monday of a day's week. */
export const monday = (d: string): string => addDays(d, -((weekday(d) + 6) % 7));
/** The accounts a payday reaches, when there is more than one. */
export const legsLabel = (e: AheadEvent): string => { const l = e.legs.filter((x) => x.spendable); return l.length > 1 ? l.map((x) => `${x.label} ${money(x.amount)}`).join(' · ') : ''; };
export interface DayPlan { date: string; events: AheadEvent[]; /** Positive. */ out: number; in: number; est: boolean }
const shown = (e: AheadEvent) => e.kind !== 'yearly' && !e.awaiting;
/** Bills, subscriptions, card payments, paydays from today on. */
export function comingEvents(s: MockServer, days: number): AheadEvent[] { const end = addDays(s.today, days - 1); return aheadEvents(s).filter((e) => shown(e) && e.date >= s.today && e.date <= end); }
export function plan(s: MockServer, days: number): DayPlan[] {
  const by = new Map<string, DayPlan>(); for (let i = 0; i < days; i++) { const d = addDays(s.today, i); by.set(d, { date: d, events: [], out: 0, in: 0, est: false }); }
  for (const e of comingEvents(s, days)) { const p = by.get(e.date); if (!p) continue; p.events.push(e); if (e.amount != null) { if (spends(e)) p.out -= e.amount; else if (e.amount > 0 && e.cash) p.in += e.amount; if (e.certainty === 'estimated') p.est = true; } }
  return [...by.values()];
}
/** Known bills and subscriptions still to come in a month, cumulative by day (index 0 = day 1), starting from what is already spent. Payments of tracked cards are left out: their charges count when made. */
export function billsAhead(s: MockServer, month: string, from: number): { line: (number | null)[]; total: number; count: number } {
  const days = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate(), add = new Array<number>(days).fill(0); let n = 0;
  for (const e of aheadEvents(s)) if (spends(e) && !e.awaiting && e.date.startsWith(month) && e.date >= s.today) { add[Number(e.date.slice(8)) - 1]! += -e.amount!; n++; }
  const today = s.today.startsWith(month) ? Number(s.today.slice(8)) : 1; let c = from; const line: (number | null)[] = [];
  for (let d = 1; d <= days; d++) { if (d < today) line.push(null); else { c += add[d - 1]!; line.push(Math.round(c * 100) / 100); } }
  return { line, total: Math.round((c - from) * 100) / 100, count: n };
}
/** Category a coming event's merchant is usually filed under. */
export function eventNode(s: MockServer, e: AheadEvent): string | null {
  if (/mortgage/i.test(e.title)) return 'mortgage'; if (/^rent$/i.test(e.title)) return 'rent'; if (/car payment/i.test(e.title)) return 'auto';
  const m = e.ref.merchant; if (!m) return null;
  return spending(s).merchantHistory(m).find((h) => h.node !== 'uncategorized')?.node ?? null;
}
