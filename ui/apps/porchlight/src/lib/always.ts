/** "Always": the pattern that means this merchant and no other, and what a rule with it would change. */
import { categoryText, safeRegex, tidy, spending, type MockServer, type SpendRow, type RulePreview, type Undo, type FlowDraft, type FlowRulePreview } from '@fm/data';
import { isPerson } from './fmt';
export interface Always { pattern: string; /** Other merchants it would also claim. */ foreign: number; safe: boolean; priority: number }
const memo = new Map<string, { v: string; a: Always | null }>();
export function alwaysFor(s: MockServer, row: SpendRow): Always | null {
  const td = tidy(s), id = row.key, hit = memo.get(id); if (hit && hit.v === td.version) return hit.a;
  const a = find(s, row); memo.set(id, { v: td.version, a }); return a;
}
function find(s: MockServer, row: SpendRow): Always | null {
  const td = tidy(s); if (isPerson(row.merchant, row.person) || !td.actionsFor(row).always) return null;
  const open = row.uncategorized ? td.safeRule(row.merchantKey) : null;
  if (open?.safe) return { pattern: open.pattern, foreign: 0, safe: true, priority: 100 };
  const mine = spending(s).rows({ merchant: row.merchantKey }).filter((r) => r.source === 'simplefin' && r.cents > 0);
  const pattern = open?.pattern ?? td.flowPatterns(mine.length ? mine : [row])[0]; if (!pattern) return null;
  const pv = td.previewRule(pattern, { priority: 19 }), foreign = pv.merchants.filter((m) => m.key !== row.merchantKey).reduce((n, m) => n + m.count, 0);
  return { pattern, foreign, safe: pv.valid && !pv.tooBroad && foreign === 0, priority: row.category ? 19 : 100 };
}
export interface RuleLook { matches: number; changes: number; total: number; months: RulePreview['months']; older: RulePreview['older']; preview: RulePreview }
export function look(s: MockServer, pattern: string, category: string | undefined, priority: number): RuleLook {
  const p = tidy(s).previewRule(pattern, { category, priority });
  const same = p.valid ? spending(s).everything.filter((r) => r.spend && r.source === 'simplefin' && r.cents > 0 && !r.prefeed && r.category === (category ?? '') && test(pattern, r)).length : 0;
  return { matches: p.count + p.blocked.count + same, changes: p.count, total: p.total, months: p.months, older: p.older, preview: p };
}
export function test(pattern: string, r: SpendRow): boolean { return !!safeRegex(pattern)?.test(categoryText({ payee: r.payee, description: r.raw })); }
/** Files the row (and whatever the rule claims) as one undo. */
export function fileAlways(s: MockServer, row: SpendRow, a: Always, category: string): Undo & { count: number } {
  const td = tidy(s), u = td.createRule({ pattern: a.pattern, category, priority: a.priority }), now = spending(s).row(row.key);
  // Rows set by hand are never touched by a rule: the one in hand is.
  const own = now && now.category !== category ? td.categorize([now], category) : null;
  return { ids: [...(u.ids ?? []), ...(own?.ids ?? [])], label: u.label, count: u.count + (own ? 1 : 0), undo: () => { own?.undo(); u.undo(); } };
}
/** What "counts as" a flow would change for this merchant's rows in the same direction. */
export function flowDrafts(s: MockServer, row: SpendRow, flow: string): FlowDraft[] {
  const mine = spending(s).everything.filter((r) => r.merchantKey === row.merchantKey && r.amount > 0 === row.amount > 0);
  const make = (priority: number) => tidy(s).flowPatterns(mine.length ? mine : [row]).map((pattern): FlowDraft => ({ pattern, flow: flow as FlowDraft['flow'], applies_to: row.amount > 0 ? 'inflow' : 'outflow', priority }));
  // An earlier rule keeps its rows: go before it, only as far as it takes to reach the row in hand.
  for (const p of [100, 45, 25, 10, 1, 0]) { const ds = make(p); if (ds.some((d) => tidy(s).previewFlow(d, 600).rows.some((r) => r.key === row.key))) return ds; }
  return make(100);
}
export function flowLook(s: MockServer, drafts: readonly FlowDraft[]): { rows: SpendRow[]; net: number; spending: number; ok: boolean } {
  const ps: FlowRulePreview[] = drafts.map((d) => tidy(s).previewFlow(d, 120)); const seen = new Set<string>(), rows = ps.flatMap((p) => p.rows).filter((r) => !seen.has(r.key) && !!seen.add(r.key));
  return { rows, net: ps.reduce((a, p) => a + p.netDelta, 0), spending: ps.reduce((a, p) => a + p.spendingDelta, 0), ok: ps.length > 0 && ps.every((p) => p.valid) };
}
/** A rule's words, for people: the plain names inside a pattern. */
export function words(pattern: string): string[] {
  let p = pattern.replace(/\(\?[:!=<][^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' ');
  p = p.replace(/\\W\+|\\s\*\??|\\s\+|\\s|\.\{[^}]*\}|\\W\??/g, ' ').replace(/\\b|\\w\*?|\\d(\{[^}]*\}|\+|\*)?|\^|\$/g, '').replace(/\\x[0-9a-f]{2}/gi, 'e').replace(/(\w)\?/g, '$1').replace(/\\([.*+'&/-])/g, '$1').replace(/[()]/g, '|').replace(/[+?*]/g, '');
  const out: string[] = []; for (const w of p.split('|')) { const t = w.replace(/\s+/g, ' ').trim().replace(/^[^\w]+|[^\w']+$/g, ''); if (t.length > 1 && !out.includes(t)) out.push(t); }
  return out;
}
/** Plain words typed by a person, as a pattern. */
export const toPattern = (text: string): string => { const w = text.trim().toLowerCase().match(/[a-z0-9']+/g); return w ? '\\b' + w.map((x) => x.replace(/'/g, '\\W?')).join('\\W+') + '\\b' : ''; };
