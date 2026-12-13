/** Rules as people see them: plain words, what each one files, who wrote it. */
import { cat } from '../../lib/cats';
import { ruleOrder, spending, type MockServer, type SpendRow, type CategoryRule, type FlowRule } from '@fm/data';
import { test, words } from '../../lib/always';
import { isPerson } from '../../lib/fmt';
export interface RuleRow { /** What it matches, in clean names, most used first. */ names: string[]; /** How many more. */ more: number; /** The merchant most of it is. */ lead: string; id: number; pattern: string; category: string; priority: number; mine: boolean; words: string[]; rows: SpendRow[]; total: number; count: number }
export interface FlowRow { names: string[]; more: number; lead: string; id: number; pattern: string; flow: string; appliesTo: string; priority: number; mine: boolean; note: string | null; words: string[]; rows: SpendRow[]; total: number }
const list = (s: MockServer): CategoryRule[] => (s.mode === 'empty' ? [] : (s.stored<CategoryRule[]>('/simplefin/category-rules') ?? [])).slice().sort(ruleOrder);
const upper = new Set(['cvs', 'bp', 'kfc', 'amc', 'hbo', 'espn', 'ups', 'usps', 'irs', 'dmv', 'att', 'bj', 'rei']);
const pretty = (w: string): string => w.replace(/[_*#]+/g, ' ').replace(/\s+\d+$/, '').split(' ').map((x) => (upper.has(x) ? x.toUpperCase() : x.length > 1 || /\d/.test(x) ? x.charAt(0).toUpperCase() + x.slice(1) : x)).join(' ').trim();
/** A rule named by what it matches: the shops themselves when it has filed any, its own words when it has not. */
function naming(rows: readonly SpendRow[], ws: readonly string[], key: string): { names: string[]; more: number; lead: string } {
  if (key === 'transfer') { const t = ws.join(' '); const n = /credit card payment|cc payment|autopay/.test(t) ? 'Card payments' : /zelle|venmo|xfer/.test(t) ? 'Transfers and Zelle' : ''; if (n) return { names: [n], more: 0, lead: '' }; }
  const by = new Map<string, { name: string; n: number }>(); for (const r of rows) { if (isPerson(r.merchant, r.person)) continue; const e = by.get(r.merchantKey); if (e) e.n++; else by.set(r.merchantKey, { name: r.merchant, n: 1 }); }
  const most = Math.max(0, ...[...by.values()].map((x) => x.n));
  // What counts as income or moved is one payer: a stray row or two does not share its name.
  const top = [...by.values()].filter((x) => key !== 'flow' || x.n >= most * .2).sort((a, b) => b.n - a.n).map((x) => x.name.replace(/ payroll$/i, ' pay'));
  if (top.length) return { names: top.slice(0, 12), more: Math.max(0, top.length - 3), lead: top[0]! };
  const own = [...new Set(ws.map(pretty).filter((w) => w.length > 2))]; return { names: own.slice(0, 12), more: Math.max(0, own.length - 3), lead: own[0] ?? '' };
}
const memo = new WeakMap<MockServer, { v: number; rules: RuleRow[]; flows: FlowRow[] }>();
function all(s: MockServer): { rules: RuleRow[]; flows: FlowRow[] } {
  const hit = memo.get(s); if (hit && hit.v === s.version) return hit;
  const sp = spending(s), rs = list(s), start = sp.range('12m').start;
  const by = new Map<number, SpendRow[]>(), recent = sp.everything.filter((r) => r.source === 'simplefin' && r.date >= start && r.category && !r.manual && r.amount < 0);
  for (const r of recent) { const o = rs.find((q) => q.category === r.category && test(q.pattern, r)); if (o) { const a = by.get(o.id); if (a) a.push(r); else by.set(o.id, [r]); } }
  const rules = rs.map((r): RuleRow => { const rows = by.get(r.id) ?? []; return { ...naming(rows, words(r.pattern), r.category), id: r.id, pattern: r.pattern, category: r.category, priority: r.priority, mine: r.source !== 'default', words: words(r.pattern), rows, count: rows.length, total: rows.reduce((a, x) => a + Math.round(-x.amount * 100), 0) / 100 }; });
  const fl = (s.mode === 'empty' ? [] : s.stored<FlowRule[]>('/flow-rules') ?? []).slice().sort(ruleOrder);
  const flows = fl.map((f): FlowRow => { const rows = sp.everything.filter((r) => r.date >= start && r.flow === f.flow && (f.applies_to === 'any' || (f.applies_to === 'inflow' ? r.amount > 0 : r.amount < 0)) && test(f.pattern, r)); return { ...naming(rows, words(f.pattern), f.flow === 'transfer' ? 'transfer' : 'flow'), id: f.id, pattern: f.pattern, flow: f.flow, appliesTo: f.applies_to, priority: f.priority, mine: f.source !== 'default', note: f.note ?? null, words: words(f.pattern), rows, total: rows.reduce((a, r) => a + Math.round(Math.abs(r.amount) * 100), 0) / 100 }; });
  const out = { v: s.version, rules, flows }; memo.set(s, out); return out;
}
export const categoryRules = (s: MockServer): RuleRow[] => all(s).rules;
export const flowRules = (s: MockServer): FlowRow[] => all(s).flows;
/** "Amazon, Target, Walmart and 14 more". */
export const ruleTitle = (r: { names: string[]; more: number }): string => r.names.slice(0, 3).join(', ') + (r.more ? ` and ${r.more} more` : '');
/** The rule that files a row, when one does. */
export function ruleFor(s: MockServer, row: SpendRow): RuleRow | null { if (!row.category || row.manual) return null; return categoryRules(s).find((q) => q.category === row.category && test(q.pattern, row)) ?? null; }
/** A rule's category in words: what it calls a transfer is money moved. */
export const ruleCat = (key: string): { label: string; key: string } => (key === 'transfer' ? { label: 'Moved', key } : { label: cat(key).label, key });
