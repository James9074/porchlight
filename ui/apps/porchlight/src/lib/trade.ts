/** How many, at what price: a trade in its own words, from the activity behind the row. */
import { price, shares, type MockServer, type SpendRow } from '@fm/data';
import { app } from './app.svelte';
interface Act { id: number; units?: number | null; price?: number | null }
const memo = new WeakMap<MockServer, Map<number, Act>>();
export function tradeText(s: MockServer, r: SpendRow): string {
  if (r.source !== 'brokerage' || app.hidden) return '';
  let m = memo.get(s); if (!m) memo.set(s, (m = new Map((s.activities as unknown as Act[]).map((a) => [a.id, a]))));
  const a = m.get(r.id); if (!a?.units || !a.price || Math.abs(a.price - 1) < 1e-9) return '';
  return `${shares(Math.abs(a.units))} at ${price(a.price)}`;
}
