/**
 * Rules that can be written in one go. Built from the same answers the cards and chips give (`sureFor`, `picksFor`), so nothing here says
 * something else about a merchant: one merchant in one group, nobody whose chip reads Choose, and only the sure ones start ticked.
 */
import { subscriptionList, tidy, type MockServer, type SpendRow, type BatchRule, type QueueGroup } from '@fm/data';
import { offerFor } from './suggest';
import { isPerson } from './fmt';
export interface Bulk { id: string; category: string; sure: boolean; patterns: string[]; rows: SpendRow[]; merchants: { key: string; name: string; count: number; total: number }[]; count: number; total: number; months: BatchRule['months'] }
/** A merchant's answer and pattern. Other merchants' filing never changes them, so they are kept while its own rows stay as they are. */
interface Own { offer: ReturnType<typeof offerFor>; pattern: string | null }
const own = new WeakMap<MockServer, Map<string, Own>>();
function ownOf(s: MockServer, g: QueueGroup): Own {
  let m = own.get(s); if (!m) own.set(s, (m = new Map()));
  // Being on the subscription list is part of the answer, and that list follows first paint.
  const id = g.key + '|' + g.count + '|' + g.rows[0]!.key + '|' + subscriptionList(s).count; let o = m.get(id); if (o) return o;
  const offer = isPerson(g.name, g.person) ? null : offerFor(s, g.rows), rule = offer ? g.rule : null;
  m.set(id, (o = { offer, pattern: rule?.safe ? rule.pattern : null })); return o;
}
/** Works the year out a few merchants at a time, so nothing stutters; then says so. */
export function warmBulk(s: MockServer, done: () => void): () => void {
  let t = 0, i = 0; const gs = tidy(s).queue('12m').groups;
  const go = () => { const end = performance.now() + 8; while (i < gs.length && performance.now() < end) ownOf(s, gs[i++]!); if (i < gs.length) t = window.setTimeout(go, 0); else done(); };
  t = window.setTimeout(go, 60); return () => clearTimeout(t);
}
const memo = new WeakMap<MockServer, { v: string; list: Bulk[] }>();
const r2 = (n: number) => Math.round(n * 100) / 100;
export function bulkFor(s: MockServer): Bulk[] {
  const td = tidy(s), hit = memo.get(s); if (hit && hit.v === td.version) return hit.list;
  const by = new Map<string, Bulk>();
  for (const g of td.queue('12m').groups) {
    const { offer: o, pattern } = ownOf(s, g); if (!o || !pattern) continue;
    const id = o.key + (o.sure ? '' : '?'); let b = by.get(id);
    if (!b) by.set(id, (b = { id, category: o.key, sure: o.sure, patterns: [], rows: [], merchants: [], count: 0, total: 0, months: [] }));
    b.patterns.push(pattern); b.rows.push(...g.rows); b.merchants.push({ key: g.key, name: g.name, count: g.count, total: g.total }); b.count += g.count; b.total = r2(b.total + g.total);
  }
  const months = [...new Set(td.queue('12m').groups.flatMap((g) => g.rows.map((r) => r.month)))].sort();
  for (const b of by.values()) { b.merchants.sort((x, y) => y.total - x.total); b.months = months.map((m) => { const rs = b.rows.filter((r) => r.month === m); return { month: m, count: rs.length, total: r2(rs.reduce((a, r) => a + r.out, 0)) }; }) as BatchRule['months']; }
  const list = [...by.values()].sort((a, b) => Number(b.sure) - Number(a.sure) || b.total - a.total);
  memo.set(s, { v: td.version, list }); return list;
}
/** One rule per group, all as one undo. */
export const applyBulk = (s: MockServer, list: readonly Bulk[]) => tidy(s).createRules(list.map((b) => ({ pattern: b.patterns.map((p) => (p.includes('|') ? `(?:${p})` : p)).join('|'), category: b.category, priority: 100 })));
