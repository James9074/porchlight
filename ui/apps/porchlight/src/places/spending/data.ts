/** Spending shaped for this tab: months as family stacks, category lines with usual and expected, cash flow as a tree. Every figure is a selector's; nothing is added twice. */
import { aheadEvents, registerMeasures, spending, topNode, type CompareLine, type Measure, type MockServer, type SpendMonth, type SpendNode, type Term } from '@fm/data';
import { fmtDate, money } from '../../lib/fmt';
import { cat, FAMILIES, FAMILY_LABEL, familyOf, type Family } from '../../lib/cats';
import { eventNode, spends } from '../../lib/upcoming';
import type { GlyphName } from '../../glyph/glyphs';

const r2 = (n: number) => Math.round(n * 100) / 100;
/** Families, then what is not filed yet. The order is the color-safety order. */
export type Group = Family | 'open';
export const GROUPS: readonly Group[] = [...FAMILIES, 'open'];
export const groupOf = (key: string): Group => (cat(key).open ? 'open' : familyOf(key));
export const groupLabel = (g: Group): string => (g === 'open' ? 'Unsorted' : g === 'money' ? 'Cards and taxes' : FAMILY_LABEL[g]);
export const groupGlyph: Record<Group, GlyphName> = { home: 'housing', food: 'basket', fun: 'ticket', people: 'teddy', around: 'car', travel: 'suitcase', shopping: 'bag', health: 'heart', money: 'card', open: 'tag' };

export interface Stack { month: SpendMonth; total: number; segs: { g: Group; value: number }[] }
/** Twelve finished months and the running one, each split by family. Refunds with no category yet are their own line, so a family says the same here as in the list. */
export function stacks(s: MockServer, n = 12): Stack[] {
  const sp = spending(s), run = s.today.slice(0, 7), ms = [...sp.chartMonths(n), ...sp.months().filter((m) => m.month === run)];
  return ms.map((month) => {
    const by = new Map<Group, number>();
    if (month.status !== 'empty') for (const x of sp.tree(month.month).nodes) { if (x.kind === 'refunds') continue; const g = groupOf(x.key); by.set(g, (by.get(g) ?? 0) + x.total); }
    return { month, total: month.spending, segs: GROUPS.map((g) => ({ g, value: Math.max(0, r2(by.get(g) ?? 0)) })).filter((x) => x.value > 0) };
  });
}

export interface Line { key: string; label: string; group: Group; total: number; expected: number; usual: CompareLine['usual']; delta: number | null; state: CompareLine['state']; count: number }
/** Whole months, whatever their length. */
const WHOLE = { throughDay: 31 };
/** Known bills still to come in a month, by category. Adds up to Home's "Known bills". */
export function expectedBy(s: MockServer, m: string): Map<string, number> {
  const out = new Map<string, number>(); if (m < s.today.slice(0, 7)) return out;
  for (const e of aheadEvents(s)) if (spends(e) && !e.awaiting && e.date.startsWith(m) && e.date >= s.today) { const k = e.kind === 'card-payment' ? 'card_bills' : topNode(eventNode(s, e) ?? 'uncategorized'); out.set(k, r2((out.get(k) ?? 0) - e.amount!)); }
  return out;
}
/** Every category of a month. The running month is held against whole months: a first day says nothing against other first days. */
export function lines(s: MockServer, m: string): Line[] {
  const sp = spending(s), run = m === s.today.slice(0, 7), cmp = sp.compare(m, run ? WHOLE : {}), exp = expectedBy(s, m);
  const counts = new Map(sp.tree(m).nodes.map((n) => [n.key, n.count])), seen = new Set<string>();
  const out = cmp.lines.map((l): Line => { seen.add(l.key); const open = groupOf(l.key) === 'open'; if (open) return { key: l.key, label: cat(l.key).label, group: 'open', total: l.total, expected: exp.get(l.key) ?? 0, usual: null, delta: null, state: 'none', count: counts.get(l.key) ?? 0 }; return { key: l.key, label: cat(l.key).label, group: groupOf(l.key), total: l.total, expected: exp.get(l.key) ?? 0, usual: l.usual, delta: l.delta, state: run && l.state === 'under' ? 'usual' : l.state, count: counts.get(l.key) ?? 0 }; });
  for (const [k, v] of exp) if (!seen.has(k)) out.push({ key: k, label: cat(k).label, group: groupOf(k), total: 0, expected: v, usual: null, delta: null, state: 'none', count: 0 });
  return out.filter((l) => l.total !== 0 || l.expected > 0 || (run && (l.usual?.median ?? 0) > 0));
}
export type SortBy = 'size' | 'group' | 'change';
export function sorted(ls: Line[], by: SortBy): Line[] {
  const size = (a: Line, b: Line) => b.total - a.total || b.expected - a.expected || (b.usual?.median ?? 0) - (a.usual?.median ?? 0);
  if (by === 'change') return [...ls].sort((a, b) => Math.abs(b.delta ?? 0) - Math.abs(a.delta ?? 0) || size(a, b));
  return [...ls].sort(size);
}
export interface LineGroup { g: Group; label: string; total: number; expected: number; lines: Line[] }
export function grouped(ls: Line[]): LineGroup[] {
  return GROUPS.map((g) => { const own = sorted(ls.filter((l) => l.group === g && l.key !== 'refunds'), 'size'); return { g, label: groupLabel(g), total: r2(own.reduce((a, l) => a + l.total, 0)), expected: r2(own.reduce((a, l) => a + l.expected, 0)), lines: own }; }).filter((x) => x.lines.length).sort((a, b) => b.total - a.total || b.expected - a.expected);
}

// ---- cash flow ----
export interface FlowNode { id: string; label: string; value: number; group: Group | 'in' | 'draw' | 'save' | 'hub' | 'other'; glyph: GlyphName; key?: string; person?: boolean; kids?: FlowNode[]; merchant?: string; /** Several small ones drawn as one. */ folded?: number }
export interface Flow { id: string; months: number; income: number; investment: number; spending: number; net: number; fees: number; total: number; sources: FlowNode[]; hub: FlowNode; unclassified: number; pay: number; retirement: number; benefits: number; refunds: number; draw: number; saved: number; empty: boolean; provisional: boolean; reason: string | null }
const cache = new WeakMap<MockServer, { v: number; m: Map<string, Flow> }>();
/** Where money came from and where it went, balanced to the cent: sources = categories + 401(k) + what was left over. */
export function flow(s: MockServer, id: string): Flow {
  let c = cache.get(s); if (!c || c.v !== s.version) cache.set(s, (c = { v: s.version, m: new Map() }));
  const hit = c.m.get(id); if (hit) return hit;
  const sp = spending(s), t = sp.totals(id), inc = sp.incomeMonths(id), sum = (f: (m: (typeof inc)[number]) => number) => r2(inc.reduce((a, m) => a + f(m), 0));
  const pay = sum((m) => m.pay), retirement = sum((m) => m.retirement), benefits = sum((m) => m.benefits), other = r2(t.income - pay - retirement - benefits);
  const nodes = sp.tree(id).nodes, refunds = r2(-nodes.filter((n) => n.total < 0).reduce((a, n) => a + n.total, 0));
  const leaf = (n: SpendNode): FlowNode => ({ id: 'c:' + n.key, key: n.key, label: cat(n.key).label, value: n.total, group: groupOf(n.key), glyph: cat(n.key).glyph, kids: n.kind === 'answer' ? undefined : sp.merchants(id, { node: n.key }).filter((m) => m.total > 0).map((m) => ({ id: `m:${n.key}:${m.key}`, label: m.name, value: m.total, group: groupOf(n.key), glyph: cat(n.key).glyph, merchant: m.key, person: sp.rows({ range: id, merchant: m.key, limit: 1 })[0]?.person })) });
  const groups: FlowNode[] = GROUPS.map((g): FlowNode => { const kids = nodes.filter((n) => n.total > 0 && n.kind !== 'refunds' && groupOf(n.key) === g).sort((a, b) => b.total - a.total).map(leaf); return { id: 'g:' + g, label: groupLabel(g), value: r2(kids.reduce((a, k) => a + k.value, 0)), group: g, glyph: groupGlyph[g], kids }; }).filter((g) => g.value > 0);
  // What is not filed is two different jobs: each is its own branch.
  const oi = groups.findIndex((g) => g.group === 'open'); if (oi >= 0) groups.splice(oi, 1, ...(groups[oi]!.kids ?? []).map((k): FlowNode => ({ ...k, id: 'g:' + k.id, kids: [k] })));
  const out = r2(groups.reduce((a, g) => a + g.value, 0) + t.fees), into = r2(t.income + t.investment + refunds), left = r2(into - out - retirement);
  if (t.fees > 0) groups.push({ id: 'g:fees', label: 'Fees', value: t.fees, group: 'money', glyph: 'note' });
  if (retirement > 0) groups.push({ id: 'g:401k', label: '401(k)', value: retirement, group: 'save', glyph: 'sunrise' });
  if (left > 0) groups.push({ id: 'g:left', label: 'Left over', value: left, group: 'save', glyph: 'sprout' });
  const sources: FlowNode[] = ([['pay', 'Pay', pay, 'income'], ['ret', '401(k) pay', retirement, 'sunrise'], ['ben', 'Benefits', benefits, 'heart'], ['inv', 'Interest and dividends', t.investment, 'sprout'], ['oth', 'Other income', other, 'income'], ['ref', 'Refunds', refunds, 'refund']] as const).filter(([, , v]) => v >= 1).map(([k, label, value, glyph]) => ({ id: 's:' + k, label, value, group: 'in' as const, glyph }));
  const draw = r2(Math.max(0, -left)); if (draw > 0) sources.push({ id: 's:draw', label: 'From savings', value: draw, group: 'draw', glyph: 'swap' });
  const total = r2(sources.reduce((a, x) => a + x.value, 0)), month = sp.month(id);
  const f: Flow = { id, months: inc.length, income: t.income, investment: t.investment, spending: t.spending, fees: t.fees, net: t.net, total, sources, hub: { id: 'hub', label: draw > 0 ? 'Money out' : 'Money in', value: r2(groups.reduce((a, g) => a + g.value, 0)), group: 'hub', glyph: 'swap', kids: groups }, unclassified: t.unclassified, pay, retirement, benefits, refunds, draw, saved: r2(Math.max(0, left)), empty: t.rows === 0, provisional: month?.status === 'provisional', reason: month?.reason ?? null };
  c.m.set(id, f); return f;
}

/** What is normal for a category: the middle of the months before, and the range they cover. */
export function usualText(s: MockServer, m: string, k: string): string {
  if (m.length !== 7 || groupOf(k) === 'open') return ''; const u = spending(s).compare(m, m === s.today.slice(0, 7) ? WHOLE : {}).lines.find((l) => l.key === k)?.usual;
  return u ? `Usual ${money(u.median)}, ${money(u.low)} to ${money(u.high)}` : '';
}
// ---- measures: registered once, read when opened ----
const SRC = ['/cashflow/ledger', '/cashflow/net'];
const term = (label: string, value: number, op: Term['op'] = '+', measureId?: string): Term => ({ label, value: op === '−' ? Math.abs(value) : value, op, unit: 'usd', measureId });
const signed = (label: string, v: number, id?: string): Term => term(label, v, v < 0 ? '−' : '+', id);
/** Without `basis`, which may be worked out when it is asked for. */
const bare = <T extends object>(o: T): T => { const c = {} as Record<string, unknown>; for (const k of Object.keys(o)) if (k !== 'basis') c[k] = (o as Record<string, unknown>)[k]; return c as T; };
const lazy = (o: Omit<Measure, 'value' | 'terms' | 'unit'>, value: () => number | null, terms: () => Term[]): Measure => ({ ...bare(o), get basis() { return o.basis; }, unit: 'usd' as const, get value() { return value(); }, get terms() { return terms(); } }) as Measure;
registerMeasures((s: MockServer): Measure[] => {
  const out: Measure[] = []; if (s.mode === 'empty') return out;
  const sp = spending(s), run = s.today.slice(0, 7), nodes = [...new Set([...sp.tree('12m').nodes.map((n) => n.key), 'uncategorized', 'refunds'])];
  for (const id of [...sp.months().filter((m) => m.status !== 'history').map((m) => m.month), '12m']) {
    const m = id.length === 7 ? sp.month(id) : null, end = sp.range(id).end, asOf = end < s.today ? end : s.today, name = m ? fmtDate(id + '-01', 'mylong') : '12 months';
    const base = { asOf, source: SRC, basis: m ? (m.status === 'provisional' ? 'Still posting' : m.complete ? 'Whole month' : m.reason ?? 'So far') : 'Full months' };
    const node = (k: string) => sp.tree(id).nodes.find((n) => n.key === k);
    out.push(lazy({ ...base, id: `sp.${id}`, label: `Spent, ${name}` }, () => flow(s, id).spending, () => sp.tree(id).nodes.map((n) => signed(cat(n.key).label, n.total, `sp.${id}.${n.key}`))));
    for (const k of nodes) out.push(lazy({ ...base, get basis() { return usualText(s, id, k) || base.basis; }, id: `sp.${id}.${k}`, label: `${cat(k).label}, ${name}` }, () => node(k)?.total ?? 0, () => {
      const n = node(k); if (!n) return []; if (n.children) return n.children.map((c) => signed(cat(c.key).label, c.total));
      const ms = sp.merchants(id, { node: k }), top = ms.slice(0, 6), rest = r2(n.total - top.reduce((a, x) => a + x.total, 0));
      return [...top.map((x) => signed(sp.rows({ range: id, merchant: x.key, limit: 1 })[0]?.person ? 'Person' : x.name, x.total)), ...(Math.abs(rest) >= .005 ? [signed(`${ms.length - top.length} others`, rest)] : [])];
    }));
    if (m) {
      const cmp = () => sp.compare(id, id === run ? WHOLE : {}), line = (k: string) => (k === '*' ? cmp().total : cmp().lines.find((l) => l.key === k));
      for (const k of ['*', ...nodes]) out.push(lazy({ ...base, basis: 'Middle of the 6 complete months before it', id: `usual.${id}.${k}`, label: `Usual, ${k === '*' ? 'a month' : cat(k).label}` }, () => line(k)?.usual?.median ?? null, () => []));
      out.push(lazy({ ...base, id: `gap.${id}`, label: `Against usual, ${name}` }, () => { const c = cmp().total; return c.usual ? r2(Math.abs(c.total - c.usual.median)) : null; }, () => { const c = cmp().total; if (!c.usual) return []; const a = { label: 'Spent', value: c.total, unit: 'usd' as const, measureId: `sp.${id}` }, b = { label: 'Usual', value: c.usual.median, unit: 'usd' as const, measureId: `usual.${id}.*` }; return c.total >= c.usual.median ? [{ ...a, op: '+' }, { ...b, op: '−' }] : [{ ...b, op: '+' }, { ...a, op: '−' }]; }));
    }
    out.push(lazy({ ...base, id: `in.${id}`, label: `Income, ${name}` }, () => { const f = flow(s, id); return r2(f.income + f.investment); }, () => { const f = flow(s, id); return [term('Pay', f.pay), term('401(k) contributions', f.retirement), term('Benefits', f.benefits), term('Interest and dividends', f.investment), term('Other', r2(f.income - f.pay - f.retirement - f.benefits))].filter((x) => Math.abs(x.value ?? 0) >= .005); }));
    out.push(lazy({ ...base, id: `draw.${id}`, label: `From savings, ${name}` }, () => flow(s, id).draw, () => { const f = flow(s, id); return f.draw ? [term('Spent', f.spending, '+', `sp.${id}`), ...(f.fees ? [term('Fees', f.fees)] : []), ...(f.retirement ? [term('401(k) contributions', f.retirement)] : []), term('Income', r2(f.income + f.investment), '−', `in.${id}`)] : []; }));
    out.push(lazy({ ...base, id: `net.${id}`, label: `Net, ${name}` }, () => flow(s, id).net, () => { const f = flow(s, id); return [term('Income', r2(f.income + f.investment), '+', `in.${id}`), term('Spent', f.spending, '−', `sp.${id}`), ...(f.fees ? [term('Fees', f.fees, '−')] : [])]; }));
  }
  return out;
});
