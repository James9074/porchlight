/** Transactions: what is being looked for, the rows that match, and the selection. One instance, so a fold or a visit to another tab keeps it. */
import { searchRows, spending, accountName, totalOut, type SpendRow, type SearchChip, type SpendRange } from '@fm/data';
import { readPref, writePref } from '@fm/kit';
import { app } from '../../lib/app.svelte';
import { cat } from '../../lib/cats';
import { monthName } from '../../lib/fmt';

export type Kind = 'flow' | 'spending' | 'income' | 'moved' | 'trades' | 'everything' | 'uncategorized' | 'answer' | 'refund' | 'big' | 'unexplained' | 'duplicate' | 'manual';
export const KINDS: readonly { value: Kind; label: string }[] = [
  { value: 'flow', label: 'In and out' }, { value: 'spending', label: 'Spending' }, { value: 'income', label: 'Income' }, { value: 'uncategorized', label: 'Uncategorized' }, { value: 'answer', label: 'Needs an answer' }, { value: 'refund', label: 'Refunds' }, { value: 'big', label: 'Big items' },
  { value: 'unexplained', label: 'Unexplained' }, { value: 'moved', label: 'Moved' }, { value: 'trades', label: 'Trades' }, { value: 'duplicate', label: 'Copies' }, { value: 'manual', label: 'Set by hand' }, { value: 'everything', label: 'Everything' },
];
const TEST: Record<Kind, (r: SpendRow) => boolean> = {
  flow: (r) => r.flow !== 'portfolio' && r.flow !== 'transfer', spending: (r) => r.spend, income: (r) => r.flow === 'income' || r.flow === 'investment_income', moved: (r) => r.flow === 'transfer', trades: (r) => r.flow === 'portfolio', everything: () => true,
  uncategorized: (r) => r.uncategorized, answer: (r) => r.node === 'untagged_eft' || r.node.startsWith('answer'), refund: (r) => r.refund, big: (r) => r.oneOff, unexplained: (r) => r.flow === 'unclassified', duplicate: (r) => r.duplicate, manual: (r) => r.manual,
};
export const kindTest = (k: Kind): ((r: SpendRow) => boolean) => TEST[k];
export type Size = 'any' | 'u25' | '25-100' | '100-500' | 'o500';
export const SIZES: readonly { value: Size; label: string; lo: number; hi: number }[] = [{ value: 'any', label: 'Any amount', lo: 0, hi: Infinity }, { value: 'u25', label: 'Under $25', lo: 0, hi: 24.995 }, { value: '25-100', label: '$25 to $100', lo: 25, hi: 100 }, { value: '100-500', label: '$100 to $500', lo: 100, hi: 500 }, { value: 'o500', label: 'Over $500', lo: 500.005, hi: Infinity }];
export const PRESETS: readonly { value: string; label: string }[] = [{ value: '30d', label: '30 days' }, { value: '12m', label: '12 months' }, { value: 'ytd', label: 'This year' }];
export interface Totals { count: number; out: number; in: number; net: number }
const c2 = (n: number) => Math.round(n * 100);
export function totals(rows: readonly SpendRow[]): Totals {
  let i = 0, n = 0; for (const r of rows) { n += c2(r.net); if (r.flow === 'income' || r.flow === 'investment_income') i += c2(r.net); }
  return { count: rows.length, out: totalOut(rows.filter((r) => r.spend)), in: i / 100, net: n / 100 };
}
export interface Part { key: string; label: string; total: number; count: number }
interface Saved { text: string; range: string | null; category: string | null; account: string | null; kind: Kind; size: Size; sort: 'date' | 'size' }
const SS = 'porch:tx';
const load = (): Partial<Saved> => { try { return JSON.parse(sessionStorage.getItem(SS) ?? '{}') as Partial<Saved>; } catch { return {}; } };

class Tx {
  text = $state(''); range = $state<string | null>(null); category = $state<string | null>(null); account = $state<string | null>(null);
  kind = $state<Kind>('flow'); size = $state<Size>('any'); sort = $state<'date' | 'size'>('date');
  dense = $state(readPref('porch:dense', false));
  selecting = $state(false); sel = $state.raw<ReadonlySet<string>>(new Set()); anchor: string | null = null;
  /** First day on screen, for the summary beside the list. */
  seen = $state<string | null>(null);
  private held = new Set<string>(); private heldFor = ''; private lastQuery = '';
  constructor() { const v = load(); this.text = v.text ?? ''; this.range = v.range ?? null; this.category = v.category ?? null; this.account = v.account ?? null; this.kind = v.kind ?? 'flow'; this.size = v.size ?? 'any'; this.sort = v.sort ?? 'date'; }
  save(): void { try { sessionStorage.setItem(SS, JSON.stringify({ text: this.text, range: this.range, category: this.category, account: this.account, kind: this.kind, size: this.size, sort: this.sort } satisfies Saved)); } catch { /* not kept */ } }
  /** The palette hands a query over through app.query. */
  take(): void { if (app.query && app.query !== this.lastQuery) { this.clear(); this.text = app.query; } if (app.query) { app.query = ''; } }
  get sig(): string { return [this.text.trim(), this.range, this.category, this.account, this.kind, this.size].join('|'); }
  get filtered(): boolean { return !!(this.text.trim() || this.range || this.category || this.account || this.kind !== 'flow' || this.size !== 'any'); }
  /** Filters other than the dates. */
  get narrowed(): boolean { return !!(this.text.trim() || this.category || this.account || this.kind !== 'flow' || this.size !== 'any'); }
  clear(): void { this.text = ''; this.range = null; this.category = null; this.account = null; this.kind = 'flow'; this.size = 'any'; }
  setDense(v: boolean): void { this.dense = v; writePref('porch:dense', v); }
  /** Rows that match right now. */
  matches = $derived.by((): SpendRow[] => {
    if (app.status !== 'ready') return [];
    const sp = spending(app.s), q = this.text.trim();
    const base = this.kind === 'duplicate' ? (q ? searchRows(app.s, q + ' is:duplicate', { scope: 'all' }).rows : sp.raw) : q ? searchRows(app.s, q, { scope: 'all' }).rows : sp.everything;
    // A typed search looks everywhere unless a type is chosen.
    const kind = this.kind === 'flow' && q ? TEST.everything : TEST[this.kind];
    const span = this.range ? sp.range(this.range as SpendRange) : null, end = this.range === '12m' ? app.today : span?.end;
    const z = SIZES.find((x) => x.value === this.size)!, acct = this.account ? accountName(app.s, this.account as never).full : null, c = this.category;
    return base.filter((r) => kind(r) && (!span || (r.date >= span.start && r.date <= end!)) && (!acct || r.account === this.account || r.accountName === acct) && (!c || r.node === c || topKey(r) === c) && (this.size === 'any' || (Math.abs(r.amount) >= z.lo && Math.abs(r.amount) <= z.hi)));
  });
  /** Rows to show: rows filed while looking at them stay where they are until the filter changes. */
  shown = $derived.by((): SpendRow[] => {
    const m = this.matches, sig = this.sig;
    if (sig !== this.heldFor) { this.heldFor = sig; this.held = new Set(m.map((r) => r.key)); return this.order(m); }
    for (const r of m) this.held.add(r.key);
    if (this.held.size === m.length || app.status !== 'ready') return this.order(m);
    return this.order((this.kind === 'duplicate' ? spending(app.s).raw : spending(app.s).everything).filter((r) => this.held.has(r.key)));
  });
  private order(rows: SpendRow[]): SpendRow[] { return this.sort === 'size' ? [...rows].sort((a, b) => Math.abs(b.amount) - Math.abs(a.amount) || (a.date < b.date ? 1 : -1)) : rows; }
  /** Let go of rows that no longer match (called on leaving the tab). */
  settle(): void { this.heldFor = ''; }
  total = $derived(totals(this.matches));
  /** What the search box understood beyond plain words. */
  chips = $derived.by((): SearchChip[] => (app.status === 'ready' && this.text.trim() ? searchRows(app.s, this.text.trim(), { scope: 'all' }).chips.filter((c) => c.kind !== 'text') : []));
  dropChip(c: SearchChip): void {
    const i = this.text.toLowerCase().indexOf(c.text.toLowerCase()); if (i < 0) return;
    let rest = this.text.slice(i + c.text.length); if (c.kind === 'date' && /^[a-z]+$/i.test(c.text)) rest = rest.replace(/^\s+(?:['’]\d\d|\d{4})\b/, '');
    this.text = (this.text.slice(0, i) + rest).replace(/\s+/g, ' ').trim();
  }
  rangeLabel(r: string | null = this.range): string { if (!r) return 'All dates'; return PRESETS.find((p) => p.value === r)?.label ?? (r.length === 4 ? r : r.length === 7 ? monthName(r, app.today) : r); }
  // ---------- selection
  get chosen(): SpendRow[] { if (app.status !== 'ready' || !this.sel.size) return []; const sp = spending(app.s); return [...this.sel].map((k) => sp.row(k)).filter((r): r is SpendRow => !!r); }
  start(): void { this.selecting = true; }
  stop(): void { this.selecting = false; this.sel = new Set(); this.anchor = null; }
  toggle(keys: readonly string[], range = false): void {
    this.selecting = true; const n = new Set(this.sel);
    if (range && this.anchor) {
      const all = this.shown.map((r) => r.key), a = all.indexOf(this.anchor), b = all.indexOf(keys[0]!), c = all.indexOf(keys[keys.length - 1]!);
      if (a >= 0 && b >= 0) for (let i = Math.min(a, b, c); i <= Math.max(a, b, c); i++) n.add(all[i]!);
    } else { const on = keys.every((k) => n.has(k)); for (const k of keys) if (on) n.delete(k); else n.add(k); this.anchor = keys[0] ?? null; }
    this.sel = n;
  }
  all(): void { this.selecting = true; this.sel = new Set(this.shown.map((r) => r.key)); }
}
const topKey = (r: SpendRow): string => (r.node === 'untagged_eft' || r.node.startsWith('answer') ? 'answer' : r.node);
export const tx = new Tx();

/** Totals by month, newest twelve and the running one. */
export function byMonth(rows: readonly SpendRow[], months: readonly string[], value: (r: SpendRow) => number = (r) => (r.spend ? r.cents : 0)): { month: string; total: number; count: number }[] {
  const m = new Map(months.map((k) => [k, { c: 0, n: 0 }])); for (const r of rows) { const e = m.get(r.month); if (e) { e.c += value(r); e.n++; } }
  return months.map((k) => ({ month: k, total: m.get(k)!.c / 100, count: m.get(k)!.n }));
}
export function parts(rows: readonly SpendRow[], by: 'category' | 'merchant' | 'account'): Part[] {
  const m = new Map<string, { label: string; c: number; n: number }>();
  for (const r of rows) { if (!r.spend) continue; const k = by === 'category' ? topKey(r) || 'uncategorized' : by === 'merchant' ? r.merchantKey : r.account; const e = m.get(k) ?? { label: by === 'category' ? cat(k).label : by === 'merchant' ? r.merchant : accountName(app.s, r.account).short, c: 0, n: 0 }; e.c += r.cents; e.n++; m.set(k, e); }
  return [...m].map(([key, e]) => ({ key, label: e.label, total: e.c / 100, count: e.n })).filter((p) => p.total > 0).sort((a, b) => b.total - a.total);
}
/** "Spent … · In …", only the parts that exist. */
