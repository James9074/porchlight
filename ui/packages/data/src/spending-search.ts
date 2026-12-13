/**
 * Search over the spending index with a tiny grammar. Everything is optional and combined with AND:
 *
 *   bookshop                     text: merchant, statement text, memo, payee, account, category
 *   "blue springs"  -hotel     phrase; leading − excludes
 *   >100  <50  >=1k  100-200     size (money out or in, ignoring sign); 1,234.56 or =28 is an exact size
 *   nov   nov 2031   oct-nov     months (no year = the most recent one); YYYY, YYYY-MM, YYYY-MM-DD, YYYY-MM..YYYY-MM
 *   12m  30d  ytd  last month    after:YYYY-MM-DD  before:YYYY-MM  since:oct
 *   category:travel  category:none   account:visa   merchant:target   flow:income
 *   is:refund  is:uncategorized  is:big  is:manual  is:transfer  is:duplicate  is:unexplained
 */
import { spending, totalOut, topNode, nodeLabel, type SpendRow, type Spending } from './spending';
import type { FinanceServer } from './server';
import { CATEGORIES, FLOW_NAMES } from './names';
import { addDays, fmtDate, monthEnd } from './format';
import { monthKey, toCents, toMoney } from './spend-util';

export interface SearchChip { /** What was typed. */ text: string; kind: 'text' | 'size' | 'date' | 'category' | 'account' | 'merchant' | 'flow' | 'is'; /** Plain-words reading: "over $100", "Nov 2031". */ label: string; negated: boolean; /** Understood as a filter but matches no known value. */ unknown: boolean }
export interface SearchResult {
  query: string;
  chips: SearchChip[];
  /** Newest first, or biggest first with sort: 'size'. */
  rows: SpendRow[];
  count: number;
  /** Spending of the rows, net of refunds. */
  out: number;
  /** Income and dividends of the rows. */
  in: number;
  /** Signed sum of what counts (out negative). */
  net: number;
  /** Distinct merchants, biggest first. */
  merchants: { key: string; name: string; count: number; total: number }[];
  first: string | null;
  last: string | null;
}
export interface SearchOptions { /** spending (default) or every flow. Filters such as flow: and is: widen it by themselves. */ scope?: 'spending' | 'all'; sort?: 'date' | 'size'; limit?: number }

const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const monthNo = (t: string): number => { const i = MONTHS.findIndex((m) => m === t || m.slice(0, 3) === t || (t === 'sept' && m === 'september')); return i + 1; };
const pad = (n: number) => String(n).padStart(2, '0');
/** "1,250.50", "$40", "1.5k" to a number, or null. */
export function parseAmount(t: string): number | null {
  const m = /^\$?(\d[\d,]*(?:\.\d+)?|\.\d+)(k)?$/i.exec(t);
  if (!m) return null;
  const n = Number(m[1]!.replace(/,/g, ''));
  return Number.isFinite(n) ? n * (m[2] ? 1000 : 1) : null;
}
const usd = (n: number) => '$' + (Number.isInteger(n) ? n.toLocaleString('en-US') : n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

interface Test { chip: SearchChip; test: (r: SpendRow) => boolean; widen: boolean }
interface Span { start: string; end: string; label: string }

const size = (r: SpendRow) => Math.abs(toCents(r.amount));
const blobs = new WeakMap<SpendRow, string>();
const blob = (r: SpendRow): string => { let b = blobs.get(r); if (b === undefined) blobs.set(r, (b = `${r.merchant} ${r.description} ${r.payee ?? ''} ${r.memo ?? ''} ${r.detail} ${r.accountName} ${r.node ? nodeLabel(r.node) + ' ' + nodeLabel(topNode(r.node)) : r.flow.replace('_', ' ')}`.toLowerCase().replace(/’/g, "'"))); return b; };

const IS: Readonly<Record<string, { label: string; test: (r: SpendRow) => boolean; widen?: boolean }>> = {
  refund: { label: 'Refunds', test: (r) => r.refund }, uncategorized: { label: 'Uncategorized', test: (r) => r.uncategorized }, manual: { label: 'Set by hand', test: (r) => r.manual },
  big: { label: 'Big items', test: (r) => r.oneOff }, transfer: { label: 'Moved', test: (r) => r.flow === 'transfer', widen: true }, unexplained: { label: 'Unexplained', test: (r) => r.flow === 'unclassified', widen: true },
  income: { label: 'Income', test: (r) => r.flow === 'income' || r.flow === 'investment_income', widen: true }, spending: { label: 'Spending', test: (r) => r.spend }, duplicate: { label: 'Copies', test: (r) => r.duplicate, widen: true },
  paired: { label: 'Matched pairs', test: (r) => !!r.pair, widen: true }, answer: { label: 'Needs an answer', test: (r) => topNode(r.node) === 'answer' },
};
const IS_ALIAS: Readonly<Record<string, string>> = { refunds: 'refund', none: 'uncategorized', oneoff: 'big', 'one-off': 'big', large: 'big', moved: 'transfer', unclassified: 'unexplained', copy: 'duplicate', copies: 'duplicate', hand: 'manual' };

/** Splits a query into words, keeping key:"a b" and "a b" together. */
function words(q: string): { raw: string; neg: boolean; key: string; value: string; quoted: boolean }[] {
  const out: ReturnType<typeof words> = [];
  for (const m of q.replace(/[“”]/g, '"').matchAll(/([-−]?)(?:([a-z]+):)?(?:"([^"]*)"?|(\S+))/gi)) {
    const v = (m[3] ?? m[4] ?? '').trim();
    if (v) out.push({ raw: m[0], neg: !!m[1] && !/^\d/.test(v), key: (m[2] ?? '').toLowerCase(), value: v, quoted: m[3] !== undefined });
  }
  return out;
}

/** Parses and runs a query. An empty query returns no rows. */
export function searchRows(server: FinanceServer, query: string, opts: SearchOptions = {}): SearchResult {
  const sp = spending(server);
  return sp.memo(`search|${query}|${opts.scope ?? ''}|${opts.sort ?? ''}|${opts.limit ?? ''}`, () => run(sp, query, opts));
}

function run(sp: Spending, query: string, opts: SearchOptions): SearchResult {
  const { tests, spans } = parse(sp, query);
  const none = !tests.length && !spans.length;
  const wide = opts.scope === 'all' || tests.some((t) => t.widen && !t.chip.negated);
  const dup = tests.some((t) => t.chip.kind === 'is' && !t.chip.negated && t.chip.label === 'Copies');
  let rows: SpendRow[] = none ? [] : (dup ? sp.raw : sp.everything).filter((r) => (wide || r.spend) && (!spans.length || spans.some((s) => r.date >= s.start && r.date <= s.end)) && tests.every((t) => t.test(r) !== t.chip.negated));
  const by = new Map<string, { name: string; n: number; c: number }>();
  let inn = 0, net = 0;
  for (const r of rows) {
    const e = by.get(r.merchantKey) ?? { name: r.merchant, n: 0, c: 0 };
    e.n++; e.c += r.spend ? r.cents : toCents(Math.abs(r.amount)); by.set(r.merchantKey, e);
    if (r.flow === 'income' || r.flow === 'investment_income') inn += toCents(r.net);
    net += toCents(r.net);
  }
  const count = rows.length, first = rows[count - 1]?.date ?? null, last = rows[0]?.date ?? null, out = totalOut(rows);
  if (opts.sort === 'size') rows = [...rows].sort((a, b) => size(b) - size(a) || (a.date < b.date ? 1 : -1));
  if (opts.limit) rows = rows.slice(0, opts.limit);
  return { query, chips: [...spans.map((s) => s.chip), ...tests.map((t) => t.chip)], rows, count, out, in: toMoney(inn), net: toMoney(net), merchants: [...by].map(([key, e]) => ({ key, name: e.name, count: e.n, total: toMoney(e.c) })).sort((a, b) => b.total - a.total), first, last };
}

/** Chips of a query without running it. */
export function parseQuery(server: FinanceServer, query: string): SearchChip[] { const p = parse(spending(server), query); return [...p.spans.map((s) => s.chip), ...p.tests.map((t) => t.chip)]; }

function parse(sp: Spending, query: string): { tests: Test[]; spans: (Span & { chip: SearchChip })[] } {
  const tests: Test[] = [], spans: (Span & { chip: SearchChip })[] = [];
  const ws = words(query), today = sp.today, thisMonth = monthKey(today), thisYear = Number(today.slice(0, 4));
  const add = (kind: SearchChip['kind'], text: string, label: string, negated: boolean, test: (r: SpendRow) => boolean, o: { widen?: boolean; unknown?: boolean } = {}) => tests.push({ chip: { text, kind, label, negated, unknown: !!o.unknown }, test, widen: !!o.widen });
  const when = (s: Span, text: string, negated: boolean) => { if (negated) add('date', text, s.label, true, (r) => r.date >= s.start && r.date <= s.end); else spans.push({ ...s, chip: { text, kind: 'date', label: s.label, negated: false, unknown: false } }); };
  /** The most recent such month that is not in the future. */
  const ofMonth = (m: number, year?: number): string => { const y = year ?? (`${thisYear}-${pad(m)}` <= thisMonth ? thisYear : thisYear - 1); return `${y}-${pad(m)}`; };
  const span = (a: string, b: string): Span => { const s = a.length === 4 ? a + '-01-01' : a.length === 7 ? a + '-01' : a, e = b.length === 4 ? b + '-12-31' : b.length === 7 ? monthEnd(b + '-01') : b; const name = (x: string) => (x.length === 4 ? x : fmtDate(x.length === 7 ? x + '-01' : x, x.length === 7 ? 'my' : 'mdy')); return { start: s, end: e, label: a === b ? name(a) : `${name(a)} – ${name(b)}` }; };
  const ISO = /^\d{4}(?:-\d\d(?:-\d\d)?)?$/;
  const yearOf = (t: string | undefined): number | null => { const m = /^(?:'|’)?(\d{4}|\d{2})$/.exec(t ?? ''); if (!m) return null; const y = m[1]!.length === 2 ? (/^['’]/.test(t!) ? 2000 + Number(m[1]) : NaN) : Number(m[1]); return y >= 2000 && y <= thisYear + 1 ? y : null; };

  for (let i = 0; i < ws.length; i++) {
    const w = ws[i]!, v = w.value, low = v.toLowerCase();
    if (w.key && !w.quoted && !['category', 'cat', 'in', 'account', 'acct', 'card', 'merchant', 'at', 'flow', 'is', 'after', 'since', 'before', 'until', 'on', 'month'].includes(w.key)) { add('text', w.raw, `${w.key}:${v}`, w.neg, (r) => blob(r).includes(`${w.key}:${low}`)); continue; }
    if (w.key) {
      switch (w.key) {
        case 'category': case 'cat': case 'in': {
          const none = ['none', 'uncategorized', 'missing'].includes(low);
          const keys = none ? new Set(['uncategorized']) : categoryKeys(sp, low);
          add('category', w.raw, none ? 'Uncategorized' : keys.size ? [...keys].map(nodeLabel).slice(0, 2).join(', ') : v, w.neg, none ? (r) => r.uncategorized : (r) => keys.has(r.node) || keys.has(topNode(r.node)), { unknown: !none && !keys.size });
          continue;
        }
        case 'account': case 'acct': case 'card': {
          const names = new Set(sp.coverage().filter((f) => f.name.toLowerCase().includes(low) || f.accounts.includes(low)).map((f) => f.name));
          add('account', w.raw, [...names].join(', ') || v, w.neg, (r) => names.has(r.accountName) || r.account === low, { unknown: !names.size });
          continue;
        }
        case 'merchant': case 'at': add('merchant', w.raw, v, w.neg, (r) => r.merchant.toLowerCase().includes(low) || r.merchantKey === low); continue;
        case 'flow': {
          const k = Object.keys(FLOW_NAMES).find((f) => f === low.replace(/[ -]/g, '_') || FLOW_NAMES[f]!.toLowerCase() === low);
          add('flow', w.raw, k ? FLOW_NAMES[k]! : v, w.neg, (r) => r.flow === k, { widen: true, unknown: !k });
          continue;
        }
        case 'is': {
          const s = IS[IS_ALIAS[low] ?? low];
          add('is', w.raw, s?.label ?? v, w.neg, s ? s.test : () => false, { widen: s?.widen, unknown: !s });
          continue;
        }
        default: {
          const d = ISO.test(low) ? low : monthNo(low) ? ofMonth(monthNo(low)) : null;
          if (!d) { add('text', w.raw, v, w.neg, (r) => blob(r).includes(low)); continue; }
          const s = span(d, d);
          if (w.key === 'after' || w.key === 'since') when({ start: w.key === 'after' && d.length === 10 ? addDays(d, 1) : s.start, end: '9999-12-31', label: `${w.key} ${s.label}` }, w.raw, w.neg);
          else if (w.key === 'before' || w.key === 'until') when({ start: '0000-01-01', end: w.key === 'before' ? addDays(s.start, -1) : s.end, label: `${w.key} ${s.label}` }, w.raw, w.neg);
          else when(s, w.raw, w.neg);
          continue;
        }
      }
    }
    if (!w.quoted) {
      // Sizes
      let m = /^(>=|<=|>|<|=|≥|≤)(.+)$/.exec(v);
      if (m) {
        const n = parseAmount(m[2]!);
        if (n !== null) {
          const c = toCents(n), op = m[1]!.replace('≥', '>=').replace('≤', '<=');
          add('size', w.raw, `${op === '>' ? 'over' : op === '>=' ? 'at least' : op === '<' ? 'under' : op === '<=' ? 'at most' : 'exactly'} ${usd(n)}`, w.neg, (r) => (op === '>' ? size(r) > c : op === '>=' ? size(r) >= c : op === '<' ? size(r) < c : op === '<=' ? size(r) <= c : size(r) === c));
          continue;
        }
      }
      if (/^[<>]=?$/.test(v) && ws[i + 1] && parseAmount(ws[i + 1]!.value) !== null) { ws[i + 1] = { ...ws[i + 1]!, raw: `${v} ${ws[i + 1]!.value}`, value: v + ws[i + 1]!.value }; continue; }
      // Dates and ranges
      const sep = /^(.+?)(?:\.\.|–|—)(.+)$/.exec(low) ?? /^([a-z]{3,9})-([a-z]{3,9})$/.exec(low);
      if (sep) {
        const end = (t: string) => (ISO.test(t) && (t.length > 4 || yearOf(t)) ? t : monthNo(t) ? ofMonth(monthNo(t)) : null);
        let a = end(sep[1]!), b = end(sep[2]!);
        if (a && b) {
          const y = yearOf(ws[i + 1]?.value);
          if (y && /^[a-z]/.test(sep[2]!)) { b = `${y}${b.slice(4)}`; a = /^[a-z]/.test(sep[1]!) ? `${y}${a.slice(4)}` : a; i++; }
          if (a > b && /^[a-z]/.test(sep[1]!)) a = `${Number(b.slice(0, 4)) - 1}${a.slice(4)}`;
          when(a <= b ? span(a, b) : span(b, a), w.raw, w.neg);
          continue;
        }
      }
      m = /^\$?([\d,.]+k?)[-–]\$?([\d,.]+k?)$/i.exec(v);
      if (m && !ISO.test(low)) {
        const a = parseAmount(m[1]!), b = parseAmount(m[2]!);
        if (a !== null && b !== null) { const lo = toCents(Math.min(a, b)), hi = toCents(Math.max(a, b)); add('size', w.raw, `${usd(Math.min(a, b))} to ${usd(Math.max(a, b))}`, w.neg, (r) => size(r) >= lo && size(r) <= hi); continue; }
      }
      if (monthNo(low)) {
        const y = yearOf(ws[i + 1]?.quoted ? undefined : ws[i + 1]?.value), k = ofMonth(monthNo(low), y ?? undefined);
        if (y) i++;
        when(span(k, k), w.raw, w.neg);
        continue;
      }
      if (ISO.test(low) && (low.length > 4 || yearOf(low))) { when(span(low, low), w.raw, w.neg); continue; }
      if (/^\d+[mdw]$/.test(low) || low === 'ytd') { const n = Number(low.slice(0, -1)), u = low[low.length - 1]; const s = low === 'ytd' ? sp.range('ytd') : u === 'm' ? sp.range(low) : sp.range(`${u === 'w' ? n * 7 : n}d`); when({ start: s.start, end: today, label: low === 'ytd' ? 'This year' : `Last ${n} ${u === 'm' ? 'mo' : u === 'w' ? 'wk' : 'd'}` }, w.raw, w.neg); continue; }
      if (low === 'today' || low === 'yesterday') { const d = low === 'today' ? today : addDays(today, -1); when({ start: d, end: d, label: low === 'today' ? 'Today' : 'Yesterday' }, w.raw, w.neg); continue; }
      if (low === 'last' && ws[i + 1]) {
        const r = /^(\d+)(d|days?|w|weeks?|m|months?)$/.exec(ws[i + 1]!.value.toLowerCase()) ?? (/^\d+$/.test(ws[i + 1]!.value) && /^(days?|weeks?|months?)$/i.test(ws[i + 2]?.value ?? '') ? [null, ws[i + 1]!.value, ws[i + 2]!.value.toLowerCase()] : null);
        const unit = ws[i + 1]!.value.toLowerCase();
        if (r) { const n = Number(r[1]), u = r[2]![0]!; const two = ws[i + 2] && r[0] === null; const s = u === 'm' ? sp.range(`${n}m`) : sp.range(`${u === 'w' ? n * 7 : n}d`); when({ start: s.start, end: today, label: `Last ${n} ${u === 'm' ? 'mo' : u === 'w' ? 'wk' : 'd'}` }, `last ${unit}`, w.neg); i += two ? 2 : 1; continue; }
        if (unit === 'month') { const k = sp.lastFullMonth; when(span(k, k), 'last month', w.neg); i++; continue; }
        if (unit === 'year') { const y = String(thisYear - 1); when(span(y, y), 'last year', w.neg); i++; continue; }
      }
      // Exact size with cents, or "$40"
      if (/^\$?[\d,]+\.\d\d$|^\$[\d,]+$/.test(v)) { const n = parseAmount(v); if (n !== null) { const c = toCents(n); add('size', w.raw, usd(n), w.neg, (r) => size(r) === c); continue; } }
      if (/^\d+$/.test(v)) { const n = Number(v); add('text', w.raw, v, w.neg, (r) => Math.floor(size(r) / 100) === n || blob(r).includes(v)); continue; }
    }
    const t = low.replace(/’/g, "'"), bare = t.replace(/'/g, '');
    add('text', w.raw, v, w.neg, (r) => { const b = blob(r); return b.includes(t) || (t.length > 3 && b.includes("'") && b.replace(/'/g, '').includes(bare)); });
  }
  return { tests, spans };
}

/** Tree leaves and groups whose key or label starts with (or contains a word starting with) the text. */
function categoryKeys(sp: Spending, text: string): Set<string> {
  const t = text.replace(/[_-]/g, ' '), all = new Set<string>([...CATEGORIES.map((c) => c.key), ...sp.tree('all').nodes.flatMap((n) => [n.key, ...(n.children ?? []).map((c) => c.key)])]);
  const labels = [...all].map((k) => ({ k, l: nodeLabel(k).toLowerCase(), n: k.replace(/[_-]/g, ' ') }));
  const exact = labels.filter((x) => x.l === t || x.n === t);
  const hits = exact.length ? exact : labels.filter((x) => x.l.startsWith(t) || x.n.startsWith(t) || x.l.includes(' ' + t));
  return new Set(hits.map((x) => x.k));
}
