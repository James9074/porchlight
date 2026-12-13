/**
 * Cleaning up: the uncategorized queue (one line per merchant), rules with a live preview, batch rules, and the questions only a
 * person can answer. Everything here changes exactly the rows its preview listed, and every change is one undo.
 *
 *   const td = tidy(server);
 *   td.queue().groups[0].suggestion                    // { category: 'shopping', why: 'hint', … }
 *   td.categorize(group.rows, 'shopping')           // "just these" → Undo
 *   td.previewRule(group.rule.pattern).months       // which months "always" touches
 *   td.createRule({ pattern, category })            // "always" → Undo
 *
 * Rule engine (categorize.ts, the API's own): regex, case-insensitive, searched in "payee description", lowest priority wins, then
 * the older rule; rows set by hand are never touched. A rule files rows only when the rules run, so adding one runs them.
 * A new rule at the default priority 100 comes after the built-in rules: it claims what they leave uncategorized.
 */
import { categoryText, compileRules, PATTERN_MAX, patternProblem, ruleOf, safeRegex, splitPattern } from './categorize';
import { K } from './keys';
import type { FinanceServer, Undo } from './server';
import type * as T from './types';
import { spending, totalOut, type SpendRange, type SpendRow, type Spending } from './spending';
import { CATEGORIES, categoryName, merchantHints, reasonName } from './names';
import { addMonths } from './format';
import { monthKey, toCents, toMoney } from './spend-util';

// ---------- types

export interface Suggestion { category: string; /** history = same merchant already filed; hint = known pattern; rule = an existing rule matches the cleaned name. */ why: 'history' | 'hint' | 'rule'; /** 0-1 */ confidence: number; /** "28 of 31" for history, else ''. */ detail: string }
export interface SafeRule { pattern: string; /** Uncategorized spending rows the pattern claims, all time. */ claims: number; total: number; /** Claimed rows that belong to other merchants (empty when safe). */ foreign: SpendRow[]; safe: boolean }
export interface MonthCount { month: string; count: number; total: number }
export interface MerchantCount { key: string; name: string; count: number; total: number }
export interface RulePreview {
  pattern: string;
  valid: boolean;
  error: string | null;
  /** Matches every text: refuse it. */
  tooBroad: boolean;
  /** Spending rows that would change, newest first. */
  rows: SpendRow[];
  count: number;
  total: number;
  /** Every month of the last 12 finished months plus the running one (zeros included), oldest first. Rows before that are in `older`. */
  months: MonthCount[];
  older: { count: number; total: number };
  merchants: MerchantCount[];
  /** Matched rows that keep their category (set by hand, or owned by a rule of lower priority number). */
  blocked: { count: number; total: number; categories: { key: string; label: string; count: number }[] };
}
export interface CategoryRuleDraft { pattern: string; category: string; /** Default 100: claims only uncategorized rows. 19 or less overrules the built-in shopping and groceries rules. */ priority?: number }
export interface BatchRule { id: string; category: string; label: string; pattern: string; rows: SpendRow[]; count: number; total: number; merchants: MerchantCount[]; months: MonthCount[]; /** Worth a look before applying. */ confirm: boolean; /** Running share of the range's uncategorized rows / dollars, 0-1. */ cumRows: number; cumTotal: number }
export type AppliesTo = 'any' | 'inflow' | 'outflow';
export interface FlowDraft { pattern: string; flow: T.Flow; applies_to?: AppliesTo; priority?: number; note?: string | null }
export interface FlowRulePreview { pattern: string; flow: string; valid: boolean; error: string | null; /** Rows whose flow would change (not all matches). */ rows: SpendRow[]; count: number; /** Signed change in net over the window. */ netDelta: number; spendingDelta: number; months: MonthCount[] }
export interface PadCategory { key: string; label: string; short: string; order: number; count: number; total: number }

export interface Queue {
  start: string;
  end: string;
  /** Biggest dollars first. Merchants left as "small stuff" are not in it. */
  groups: QueueGroup[];
  count: number;
  total: number;
  merchants: number;
  /** Merchants with a single row. */
  once: number;
  /** Set aside on this device ("leave as small stuff"). */
  left: { count: number; total: number; merchants: number };
}
export type QuestionKind = 'eft' | 'inflow' | 'transfer';
export interface QuestionAction {
  id: string;
  label: string;
  /** Change to the range's spending and net, or null when unknown. */
  effect: { spending: number; net: number } | null;
  /** Applies the answer. Absent when the app has to open an editor (`open`). */
  run?: () => Undo;
  open?: { kind: 'category'; keys: string[] };
}
export interface Question { id: string; kind: QuestionKind; title: string; /** Absolute dollars at stake. */ total: number; count: number; rows: SpendRow[]; first: string | null; last: string | null; actions: QuestionAction[]; merchants: MerchantCount[]; /** A title that names a person: privacy mode masks it. */ person: boolean }
/** Rows a built-in rule files in the wrong place. */
export interface Mislabeled { id: string; title: string; from: string; to: string; pattern: string; rows: SpendRow[]; count: number; total: number; fix: () => Undo }

// ---------- patterns

/** Kinds of shops a queue is full of, in order, first match wins. Tested on "payee description", like every rule. Ordinary words and national brands only: a household's own come first, from its hints (names.ts). */
interface Batch { category: string; pattern: string; confirm?: boolean; sure?: number }
export const BATCH: readonly Batch[] = [
  { category: 'shopping', pattern: "barnes ?& ?noble|best ?buy|bloomingdale|dick'?s sporting|dillard|\\betsy\\b|homegoods|\\bikea\\b|kickstarter|kohl'?s|macy'?s|marshalls|michaels stores|newegg|nordstrom|old navy|pottery barn|\\brei\\b|\\btiffany|tj ?maxx|tractor supply|wayfair|williams-? ?sonoma|zappos" },
  { category: 'travel', pattern: 'airbnb|airlines?\\b|\\bairways\\b|\\bamtrak|car rental|clearme|expedia|greyhound|\\bhotel\\b|\\bmotel\\b|\\bresort\\b|\\bvrbo\\b' },
  { category: 'kids', pattern: 'preschool|day ?care|child ?care|\\btuition\\b|montessori' },
  { category: 'dining', pattern: '(?:^|\\s)tst\\*|applebee|bagel|bakery|\\bbistro\\b|brewery|coffee|cracker barrel|creamery|denny.?s|\\bgrill\\b|\\bihop\\b|olive garden|panda express|pizza|restaur|steakhouse|taqueria' },
  { category: 'health', pattern: 'pharmac|dentist|\\bdental|pediatric|eye care|orthoped|urgent care|\\bhealth\\b|dermatolog' },
  { category: 'entertainment', pattern: '\\baquarium|cinema|fandango|\\bmuseum|nintendo|peacock|playstation|prime video|roblox|ticketmaster|(?:^|\\s)tm \\*|\\bxbox|\\bzoo\\b' },
  { category: 'transport', pattern: 'chargepoint|e-?zpass|electrify america|evgo|fastrak|park ?mobile|paybyphone|spothero|sunpass|supercharger|txtag|waymo' },
  { category: 'cash', pattern: 'withdrwl|atm withdrawal' },
  { category: 'subscriptions', pattern: 'audible|disney ?plus|dropbox|hulu|netflix|spotify|squarespace' },
  { category: 'home_services', pattern: "ace hardware|home depot|\\blowe'?s\\b|menards|true value" },
  { category: 'shopping', pattern: '(?:^|\\s)sp [a-z]{3}', confirm: true, sure: 0.7 },
];
/** One-merchant hints: good enough to pre-select, not to apply in bulk. */
export const HINTS: readonly [RegExp, string][] = [
  [/flowers|florist|gift box/i, 'gifts'], [/girl ?scout|\bdolls?\b|\btoddler/i, 'kids'],
  [/^76 -|buc-ee|\bcasey'?s|\bchevron|\bexxon|marathon petro|^pilot \d|^qt \d|^shell\b|\bspeedway\b|\bsunoco|\bvalero|\bwawa\b/i, 'fuel'], [/autozone|\bcarfax|jiffy lube|o'?reilly auto|pep boys|valvoline/i, 'auto'], [/renters? ?(?:plan|insur)/i, 'insurance'], [/\bdrug store|pharmac|dental|pediatric/i, 'health'],
  [/\bhair\b|\bnails?\b|\bspa\b|\bbarber|\bsalon\b/i, 'personal_care'], [/\bmuseum|\bgardens\b/i, 'entertainment'],
  [/trustedtrav|\brailr|\bski\b|\bhotel\b|\bresort\b|inflight/i, 'travel'],
  [/\bburg(?:er)?\b|\beats\b|\btea\b|vineyards|\bdeli\b|donut|\bice cream|chicken|\btacos?\b|\bsushi\b/i, 'dining'],
  [/bookstore|\bbooks\b|\btoys\b|\bshoes\b|bath and b|\buniqlo|sephora|\bcrafts\b|\bfabrics\b/i, 'shopping'],
];
/** [id, title, from, to, pattern]: rule-order mistakes of the built-in rules. */
const WRONG: readonly [string, string, string, string, string][] = [
  ['uber-one', 'Uber One', 'transport', 'subscriptions', 'uber\\s*\\*?\\s*one\\b'],
  ['amazon-prime', 'Amazon Prime', 'shopping', 'subscriptions', 'amazon\\s*prime\\*'],
];
/** Rows no flow rule reaches. */
const FIXED_REASON = new Set(['rollover', 'archived_account', 'pending']);
const CUSTOM_LIMIT = 50;
const COUNTED = new Set(['income', 'investment_income', 'spending', 'fees']);
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
/** What the API searches, for categories and flows alike. */
const catText = (r: SpendRow) => categoryText({ payee: r.payee, description: r.raw }), flowText = catText;
const compile = (p: string, kind: keyof typeof PATTERN_MAX = 'category'): { rx: RegExp | null; error: string | null } => { if (splitPattern(p, PATTERN_MAX[kind]).some((x) => x.length > PATTERN_MAX[kind])) return { rx: null, error: 'Too long' }; const wrong = patternProblem(p); if (wrong) return { rx: null, error: wrong }; const ok = safeRegex(p); if (ok) return { rx: ok, error: null }; try { return { rx: new RegExp(p, 'i'), error: null }; } catch (e) { return { rx: null, error: String((e as Error).message).replace(/^Invalid regular expression: /, '') }; } };
const byMerchant = (rows: readonly SpendRow[]): MerchantCount[] => {
  const m = new Map<string, { name: string; n: number; c: number }>();
  for (const r of rows) { const e = m.get(r.merchantKey) ?? { name: r.merchant, n: 0, c: 0 }; e.n++; e.c += Math.abs(r.cents || toCents(r.amount)); m.set(r.merchantKey, e); }
  return [...m].map(([key, e]) => ({ key, name: e.name, count: e.n, total: toMoney(e.c) })).sort((a, b) => b.total - a.total || b.count - a.count);
};
/** Runs several undos as one, newest change first. */
export const combineUndo = (label: string, undos: readonly Undo[]): Undo => ({ ids: undos.flatMap((u) => u.ids ?? []), label, exact: undos.every((u) => u.exact !== false), ...(undos.find((u) => u.note) ? { note: undos.find((u) => u.note)!.note } : {}), undo: () => { for (let i = undos.length - 1; i >= 0; i--) undos[i]!.undo(); } });


/** Candidate regexes for a set of statement texts, most readable first. */
function candidates(name: string, texts: readonly string[], anchored: boolean): string[] {
  // the description starts after the payee, so a pattern can be tied to a word's start, not to the text's
  const out: string[] = [], at = anchored ? '(?:^|\\s)' : '\\b';
  const words = name.toLowerCase().match(/[a-z0-9]+(?:['’][a-z]+)?/g) ?? [];
  for (let k = words.length; k > 0; k--) {
    const w = words.slice(0, k);
    if (w.join('').length < (k === words.length ? 4 : 5)) break;
    out.push('\\b' + w.map((x) => esc(x).replace(/['’]/g, '\\W?')).join('\\W+') + '\\b');
  }
  // Words of the text that identify it: up to the first store number, mask or phone.
  const stem = (t: string) => { const w = t.trim().split(/\s+/), keep: string[] = []; for (const x of w) { if (keep.length && /\d{2,}|X{3,}/.test(x)) break; keep.push(x); } if (keep.length > 2 && /^[A-Z]{2,3}$/.test(keep[keep.length - 1]!)) keep.splice(-2); return keep; };
  const stems = texts.map(stem);
  const first = stems[0] ?? [];
  let n = 0;
  while (n < first.length && stems.every((s) => s[n]?.toLowerCase() === first[n]!.toLowerCase())) n++;
  for (let k = n; k > 0; k--) { const p = first.slice(0, k); if (p.join('').replace(/[^a-z]/gi, '').length < 4) break; out.push(at + p.map(esc).join('\\s+')); }
  if (texts.length <= 6) {
    const each = [...new Set(texts.map((t) => { const s = stem(t), long = s.join('').replace(/[^a-z]/gi, '').length >= 5; const rest = t.trim().split(/\s+/); return at + (long ? s : rest).map(esc).join('\\s+') + (long ? '' : '\\s*$'); }))];
    out.push(each.join('|'));
    // Keep identifying digits ("payment to CRD 1234") when the stem alone is too wide.
    out.push([...new Set(texts.map((t) => at + t.trim().split(/\s+/).map(esc).join('\\s+')))].join('|'));
  }
  return [...new Set(out)];
}

// ---------- queue group

/** One merchant of the queue. `suggestion` and `rule` are computed when read. */
export class QueueGroup {
  readonly key: string;
  readonly name: string;
  readonly count: number;
  readonly total: number;
  readonly min: number;
  readonly max: number;
  readonly first: string;
  readonly last: string;
  /** Share of the queue's dollars, and running share down the list, 0-1. */
  share = 0;
  cumulative = 0;
  private s?: Suggestion | null;
  private r?: SafeRule | null;
  /** rows: the merchant's uncategorized rows in the range, biggest first. */
  constructor(private td: Tidy, readonly rows: SpendRow[]) {
    const f = rows[0]!, d = rows.map((r) => r.date).sort();
    this.key = f.merchantKey; this.name = f.merchant; this.count = rows.length; this.total = totalOut(rows);
    this.max = f.out; this.min = rows[rows.length - 1]!.out; this.first = d[0]!; this.last = d[d.length - 1]!;
  }
  /** Up to three rows to show under the merchant, biggest first. */
  get sample(): SpendRow[] { return this.rows.slice(0, 3); }
  get person(): boolean { return this.rows[0]!.person; }
  get detail(): string { return this.rows[0]!.detail; }
  /** Uncategorized rows of this merchant in all history: what "always" clears. */
  get allTime(): { count: number; total: number } { const xs = this.td.sp.rows({ merchant: this.key, uncategorized: true }); return { count: xs.length, total: totalOut(xs) }; }
  /** Uncategorized dollars by month: 12 finished months plus the running one. */
  get months(): MonthCount[] { return this.td.sp.monthly({ merchant: this.key, uncategorized: true }); }
  get suggestion(): Suggestion | null { if (this.s === undefined) this.s = this.td.suggest(this.rows); return this.s; }
  /** A pattern that claims this merchant and nothing else, or the closest one (`safe: false`). null when no sensible pattern exists. */
  get rule(): SafeRule | null { if (this.r === undefined) this.r = this.td.safeRule(this.key); return this.r; }
}

/** A sitting at the queue: order frozen when it starts, progress only ever shrinks what is left. */
export class QueueSession {
  /** Merchant keys in frozen order. */
  readonly keys: string[];
  readonly startCount: number;
  readonly startTotal: number;
  constructor(private td: Tidy, readonly range: SpendRange) { const q = td.queue(range); this.keys = q.groups.map((g) => g.key); this.startCount = q.count; this.startTotal = q.total; }
  /** What is still open, in the frozen order (merchants that appear later go last). */
  get groups(): QueueGroup[] { const at = new Map(this.keys.map((k, i) => [k, i])); return [...this.td.queue(this.range).groups].sort((a, b) => (at.get(a.key) ?? 1e9) - (at.get(b.key) ?? 1e9)); }
  get left(): { count: number; total: number; merchants: number } { const q = this.td.queue(this.range); return { count: q.count, total: q.total, merchants: q.merchants }; }
  get cleared(): { count: number; total: number; /** 0-1 of dollars */ share: number } { const l = this.left, c = toMoney(toCents(this.startTotal) - toCents(l.total)); return { count: this.startCount - l.count, total: c, share: this.startTotal ? c / this.startTotal : 1 }; }
}

// ---------- tidy

export class Tidy {
  readonly sp: Spending;
  private leftKeys = new Set<string>();
  private answered = new Set<string>();
  private listeners = new Set<() => void>();
  private local = 0;

  constructor(readonly server: FinanceServer) { this.sp = spending(server); }

  /** Called after any server change, undo, or a local "leave"/"dismiss". */
  subscribe(fn: () => void): () => void { this.listeners.add(fn); const off = this.server.subscribe(fn); return () => { this.listeners.delete(fn); off(); }; }
  get version(): string { return this.sp.version + '|' + this.local; }
  private bump() { this.local++; this.listeners.forEach((f) => f()); }
  private toggle(set: Set<string>, keys: readonly string[], label: string): Undo { const fresh = keys.filter((k) => !set.has(k)); fresh.forEach((k) => set.add(k)); this.bump(); return { ids: [], label, undo: () => { fresh.forEach((k) => set.delete(k)); this.bump(); } }; }
  /** "Leave as small stuff": takes merchants out of the queue on this device only. */
  leave(keys: string | readonly string[]): Undo { return this.toggle(this.leftKeys, typeof keys === 'string' ? [keys] : keys, 'Left as is'); }
  /** Puts a left merchant back. */
  restore(key: string): void { if (this.leftKeys.delete(key)) this.bump(); }
  /** "Yes, that was spending" and the like: nothing to send, so the answer is kept on this device. */
  dismiss(questionId: string): Undo { return this.toggle(this.answered, [questionId], 'Answered'); }
  /** For localStorage; a missing or broken value is fine. */
  exportLocal(): { left: string[]; answered: string[] } { return { left: [...this.leftKeys], answered: [...this.answered] }; }
  importLocal(v: unknown): void { const o = (v ?? {}) as { left?: unknown; answered?: unknown }; const arr = (x: unknown) => (Array.isArray(x) ? x.filter((k): k is string => typeof k === 'string') : []); this.leftKeys = new Set(arr(o.left)); this.answered = new Set(arr(o.answered)); this.bump(); }

  // ---------- queue

  /** Uncategorized spending grouped by merchant, dollars first. Default range: the last month with spending. */
  queue(range: SpendRange = this.sp.lastMonth): Queue {
    const { start, end } = this.sp.range(range);
    return this.sp.memo(`queue|${start}|${end}|${this.local}`, () => {
      const by = new Map<string, SpendRow[]>();
      for (const r of this.sp.uncategorized({ start, end }).rows) { const a = by.get(r.merchantKey); if (a) a.push(r); else by.set(r.merchantKey, [r]); }
      const all = [...by.values()].map((rows) => new QueueGroup(this, rows.sort((a, b) => b.cents - a.cents))).sort((a, b) => b.total - a.total || b.count - a.count || (a.key < b.key ? -1 : 1));
      const groups = all.filter((g) => !this.leftKeys.has(g.key)), left = all.filter((g) => this.leftKeys.has(g.key));
      const sum = (xs: QueueGroup[]) => ({ count: xs.reduce((s, g) => s + g.count, 0), total: toMoney(xs.reduce((s, g) => s + toCents(g.total), 0)), merchants: xs.length });
      const t = sum(groups);
      let run = 0;
      for (const g of groups) { g.share = t.total ? g.total / t.total : 0; run += toCents(g.total); g.cumulative = t.total ? run / 100 / t.total : 0; }
      return { start, end, groups, ...t, once: groups.filter((g) => g.count === 1).length, left: sum(left) };
    });
  }
  session(range: SpendRange = this.sp.lastMonth): QueueSession { return new QueueSession(this, range); }
  /** How many merchants, biggest first, reach this share of the dollars. */
  tapsFor(share: number, range?: SpendRange): number { const g = this.queue(range).groups, i = g.findIndex((x) => x.cumulative >= share - 1e-9); return i < 0 ? g.length : i + 1; }
  /** Uncategorized rows and dollars per finished month, oldest first, plus the running month. */
  backlog(n = 12): MonthCount[] { return this.sp.monthly({ uncategorized: true }, n); }

  /** Best category for some rows of one merchant, or null when nothing says so. */
  suggest(rows: readonly SpendRow[]): Suggestion | null {
    const f = rows[0];
    if (!f) return null;
    return this.sp.memo(`sug|${f.merchantKey}|${f.key}`, () => {
      const filed = new Map<string, number>();
      let n = 0;
      for (const r of this.sp.rows({ merchant: f.merchantKey })) if (r.source === 'simplefin' && r.cents > 0 && r.category && r.category !== 'transfer') { const w = r.manual ? 3 : 1; filed.set(r.category, (filed.get(r.category) ?? 0) + w); n += w; }
      const top = [...filed].sort((a, b) => b[1] - a[1])[0];
      if (top && top[1] / n >= 0.6) return { category: top[0], why: 'history', confidence: top[1] / (n + 1), detail: `${top[1]} of ${n}` };
      const kin = this.kin(f); if (kin) return kin;
      const { batch, hints } = this.known(), sure = batch.find((b) => !b.confirm && b.rx.test(catText(f)));
      if (sure) return { category: sure.category, why: 'hint', confidence: sure.sure ?? 0.9, detail: '' };
      const h = hints.find(([rx]) => rx.test(f.raw));
      if (h) return { category: h[1], why: 'hint', confidence: 0.7, detail: '' };
      for (const q of this.rules()) if (q.category !== 'transfer' && q.category !== 'income' && q.rx.test(f.merchant)) return { category: q.category, why: 'rule', confidence: 0.6, detail: '' };
      // "some shop", no more than that: worth a look in bulk, not an answer to press. A household's own hint is one
      const loose = batch.find((b) => b.own && b.confirm && b.rx.test(catText(f)));
      return loose ? { category: loose.category, why: 'hint', confidence: loose.sure ?? 0.7, detail: '' } : null;
    });
  }
  /** The kinds of shops, the household's own first. */
  private known() {
    return this.sp.memo('kinds', () => {
      const own = merchantHints(), rx = (b: Batch, mine: boolean) => ({ ...b, rx: new RegExp(b.pattern, 'i'), own: mine });
      const mine = own.batch ?? [], cats = new Set(mine.map((b) => b.pattern));
      return { batch: mine.length ? mine.map((b) => rx(b, true)).concat(BATCH.filter((b) => !cats.has(b.pattern) && !b.confirm).map((b) => rx(b, false))) : BATCH.map((b) => rx(b, false)), hints: [...(own.hints ?? []).map(([p, c]): [RegExp, string] => [new RegExp(p, 'i'), c]), ...HINTS] };
    });
  }
  /** What the person filed the rest of a chain under: merchants whose names begin with the same two words, or with one long one. */
  private kin(f: SpendRow): Suggestion | null {
    const stem = (name: string): string | null => { const w = name.toLowerCase().split(/[^a-z0-9']+/).filter(Boolean); return w.length > 1 && w[0]!.length + w[1]!.length >= 7 ? `${w[0]} ${w[1]}` : null; };
    const by = this.sp.memo('kin', () => {
      const m = new Map<string, Map<string, number>>();
      for (const r of this.sp.rows({})) if (r.source === 'simplefin' && r.manual && r.cents > 0 && r.category && r.category !== 'transfer') { const k = stem(r.merchant); if (!k) continue; const e = m.get(k) ?? new Map<string, number>(); e.set(r.category, (e.get(r.category) ?? 0) + 1); m.set(k, e); }
      return m;
    });
    const k = stem(f.merchant), e = k ? by.get(k) : undefined; if (!e || f.person) return null;
    const n = [...e.values()].reduce((a, b) => a + b, 0), [cat, c] = [...e].sort((a, b) => b[1] - a[1])[0]!;
    return n >= 2 && c / n >= 0.8 ? { category: cat, why: 'history', confidence: 0.6, detail: `${c} of ${n}` } : null;
  }

  private rules() { return this.sp.memo('rules', () => compileRules(this.server.peek<T.CategoryRule[]>(K.categoryRules) ?? [])); }

  /** Every category the pad can offer, in its fixed order (free-text categories last), with 12-month use. */
  pad(): PadCategory[] {
    return this.sp.memo('pad', () => {
      const use = new Map(this.sp.tree('12m').nodes.map((n) => [n.key, n]));
      const known = CATEGORIES.filter((c) => c.assignable && !['transfer', 'income', 'interest'].includes(c.key));
      const have = new Set(CATEGORIES.map((c) => c.key));
      const extra = [...new Set(this.server.tx.map((t) => t.category).filter((c): c is string => !!c && !have.has(c)))].sort().map((k) => categoryName(k));
      return [...known, ...extra].map((c, i) => ({ key: c.key, label: c.label, short: c.short, order: i, count: use.get(c.key)?.count ?? 0, total: use.get(c.key)?.total ?? 0 }));
    });
  }
  /** Free text to a category key: "Work travel" → "work_travel" (50 characters at most), or an existing key by label. */
  toCategoryKey(text: string): string | null {
    const t = text.trim().toLowerCase();
    const known = CATEGORIES.find((c) => c.assignable && (c.key === t || c.label.toLowerCase() === t));
    const k = known?.key ?? t.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, CUSTOM_LIMIT);
    return k || null;
  }

  // ---------- just these

  /** Sets a category by hand on card/bank rows. Fidelity and before-feed rows are skipped. null clears it. */
  categorize(rows: readonly SpendRow[], category: string | null): Undo {
    const ids = [...new Set(rows.filter((r) => r.source === 'simplefin' && !r.prefeed).map((r) => r.id))];
    return this.server.patchTransaction(ids, { category }, category === null ? 'Category cleared' : `${ids.length} → ${categoryName(category).label}`);
  }

  // ---------- rules

  /** Whether a rule at this priority would change the row: no rule that comes earlier matches it. */
  private wouldClaim(r: SpendRow, category: string | null, priority: number): boolean {
    if (r.source !== 'simplefin' || r.prefeed || r.amount >= 0 || r.manual || (category !== null && r.category === category)) return false;
    const w = ruleOf(this.rules(), catText(r), r.amount);
    // a category no rule explains (a rule deleted since) is as good as none
    return w ? w.priority > priority : true;
  }
  private monthCounts(rows: readonly SpendRow[], value: (r: SpendRow) => number): { months: MonthCount[]; older: { count: number; total: number } } {
    const start = monthKey(this.sp.range('12m').start), by = new Map<string, { n: number; c: number }>();
    let n = 0, c = 0;
    for (const r of rows) if (r.month < start) { n++; c += value(r); } else { const e = by.get(r.month) ?? { n: 0, c: 0 }; e.n++; e.c += value(r); by.set(r.month, e); }
    const months: MonthCount[] = [];
    for (let m = start; m <= monthKey(this.sp.today); m = monthKey(addMonths(m + '-01', 1))) months.push({ month: m, count: by.get(m)?.n ?? 0, total: toMoney(by.get(m)?.c ?? 0) });
    return { months, older: { count: n, total: toMoney(c) } };
  }

  /**
   * What a category rule would change, across all history. Counts spending rows only (copies of other rows and moved money are
   * filed too but are not shown). `category` leaves out rows that already have it; `range` limits the rows listed.
   */
  previewRule(pattern: string, opts: { priority?: number; category?: string; range?: SpendRange; /** The rule being edited: what changes is what it would file, and what it filed and would no longer. */ edit?: number } = {}): RulePreview {
    const pri = opts.priority ?? 100;
    return this.sp.memo(`prv|${pattern}|${pri}|${opts.category ?? ''}|${JSON.stringify(opts.range ?? '')}|${opts.edit ?? ''}`, () => {
      const none: RulePreview = { pattern, valid: false, error: null, tooBroad: false, rows: [], count: 0, total: 0, ...this.monthCounts([], () => 0), merchants: [], blocked: { count: 0, total: 0, categories: [] } };
      if (!pattern.trim()) return none;
      const { rx, error } = compile(pattern);
      if (!rx) return { ...none, error };
      if (rx.test('')) return { ...none, error: 'Matches everything', tooBroad: true };
      const rows: SpendRow[] = [], blocked: SpendRow[] = [];
      const edits = opts.edit === undefined || !opts.category ? null : this.server.editClaims(opts.edit, { pattern, category: opts.category, priority: pri });
      for (const r of this.sp.inRange(opts.range)) {
        if (!r.spend || r.source !== 'simplefin' || r.cents <= 0 || r.prefeed) continue;
        if (edits?.has(r.id)) { rows.push(r); continue; }
        if (!rx.test(catText(r))) continue;
        if (edits) { if (r.category !== opts.category) blocked.push(r); continue; }
        if (this.wouldClaim(r, opts.category ?? null, pri)) rows.push(r); else if (r.category !== (opts.category ?? null)) blocked.push(r);
      }
      const cats = new Map<string, number>();
      for (const r of blocked) if (r.category) cats.set(r.category, (cats.get(r.category) ?? 0) + 1);
      return { pattern, valid: true, error: null, tooBroad: false, rows, count: rows.length, total: totalOut(rows), ...this.monthCounts(rows, (r) => r.cents), merchants: byMerchant(rows), blocked: { count: blocked.length, total: totalOut(blocked), categories: [...cats].map(([key, count]) => ({ key, label: categoryName(key).label, count })).sort((a, b) => b.count - a.count) } };
    });
  }

  /** Adds rules and files every row they claim (first rule wins), as one undo. */
  createRules(drafts: readonly CategoryRuleDraft[]): Undo & { count: number; total: number; ruleIds: number[] } {
    const ready = drafts.flatMap((d) => { const { rx } = compile(d.pattern); return rx && d.pattern.trim() && !rx.test('') && d.category.trim() ? [{ pattern: d.pattern, category: d.category, priority: d.priority ?? 100 }] : []; });
    const claims = this.server.claims(ready);
    let n = 0, c = 0;
    for (const r of this.sp.raw) if (r.source === 'simplefin' && !r.prefeed && r.spend && r.cents > 0 && claims.get(r.id)) { n++; c += r.cents; }
    const label = ready.length === 1 ? `${n} → ${categoryName(ready[0]!.category).label}` : `${ready.length} rules, ${n} rows`;
    const u = this.server.createCategoryRules(label, ready, claims);
    return { ...u, count: n, total: toMoney(c) };
  }
  /** "Always": adds one category rule. */
  createRule(draft: CategoryRuleDraft) { return this.createRules([draft]); }

  /** A pattern that claims this merchant's uncategorized rows and no other merchant's. */
  safeRule(merchantKey: string): SafeRule | null {
    return this.sp.memo(`safe|${merchantKey}`, () => {
      const mine = this.sp.rows({ merchant: merchantKey, uncategorized: true });
      if (!mine.length) return null;
      const open = this.sp.rows({ uncategorized: true });
      let best: SafeRule | null = null;
      for (const pattern of candidates(mine[0]!.merchant, [...new Set(mine.map((r) => r.raw))], true)) {
        const { rx } = compile(pattern);
        if (!rx || !mine.every((r) => rx.test(catText(r)))) continue;
        const hit = open.filter((r) => rx.test(catText(r))), foreign = hit.filter((r) => r.merchantKey !== merchantKey);
        const s: SafeRule = { pattern, claims: hit.length, total: totalOut(hit), foreign, safe: foreign.length === 0 };
        if (s.safe) return s;
        if (!best || foreign.length < best.foreign.length) best = s;
      }
      return best;
    });
  }

  // ---------- batch

  /** Rules worth adding at once over a range, in order, each row counted for the first rule that claims it. Empty rules are left out. */
  batches(range: SpendRange = '12m'): BatchRule[] {
    const { start, end } = this.sp.range(range);
    return this.sp.memo(`batch|${start}|${end}`, () => {
      const u = this.sp.uncategorized({ start, end }), open = new Set(u.rows), out: BatchRule[] = [];
      let n = 0, c = 0;
      for (const b of this.known().batch) {
        const rows = [...open].filter((r) => b.rx.test(catText(r)));
        if (!rows.length) continue;
        rows.forEach((r) => open.delete(r));
        n += rows.length; c += toCents(totalOut(rows));
        out.push({ id: b.pattern, category: b.category, label: categoryName(b.category).label, pattern: b.pattern, rows, count: rows.length, total: totalOut(rows), merchants: byMerchant(rows), months: this.monthCounts(rows, (r) => r.cents).months, confirm: !!b.confirm, cumRows: n / u.count, cumTotal: u.total ? c / 100 / u.total : 0 });
      }
      return out;
    });
  }
  /** Adds the chosen batch rules as one undo. */
  applyBatches(rules: readonly Pick<BatchRule, 'pattern' | 'category'>[]) { return this.createRules(rules.map((r, i) => ({ pattern: r.pattern, category: r.category, priority: 100 + i }))); }

  /** Rows the built-in rules file in the wrong category, with a one-tap fix (a rule at priority 19 overrules them). */
  mislabeled(range: SpendRange = '12m'): Mislabeled[] {
    return WRONG.flatMap(([id, title, from, to, pattern]) => {
      const rx = new RegExp(pattern, 'i'), rows = this.sp.rows({ range, node: from }).filter((r) => r.category === from && !r.manual && rx.test(catText(r)));
      return rows.length ? [{ id, title, from, to, pattern, rows, count: rows.length, total: totalOut(rows), fix: () => this.createRule({ pattern, category: to, priority: 19 }) }] : [];
    });
  }

  // ---------- flow rules

  /** Rows a flow rule would move. Text is `payee + " " + description`; copies and API-paired rows keep their flow. */
  private flowClaims(rx: RegExp, flow: string, at: AppliesTo, priority: number): SpendRow[] {
    const earlier = this.sp.memo('flowRules', () => (this.server.peek<T.FlowRule[]>(K.flowRules) ?? []).flatMap((r) => { const c = compile(r.pattern).rx; return c ? [{ rx: c, priority: r.priority, at: r.applies_to }] : []; })).filter((r) => r.priority <= priority);
    const fits = (a: string, r: SpendRow) => a === 'any' || (a === 'inflow' ? r.amount > 0 : r.amount <= 0);
    return this.sp.raw.filter((r) => r.flow !== flow && !r.duplicate && !r.prefeed && !r.pair && !FIXED_REASON.has(r.reason) && fits(at, r)
      && !(r.amount <= 0 && (flow === 'income' || flow === 'investment_income')) // as in the API, money out is never income
      && rx.test(flowText(r)) && !(r.reason.startsWith('user_rule') && earlier.some((e) => fits(e.at, r) && e.rx.test(flowText(r)))));
  }
  private flowDelta(rows: readonly SpendRow[], flow: string) {
    let net = 0, sp = 0;
    for (const r of rows) { const a = toCents(r.amount); net += (COUNTED.has(flow) ? a : 0) - toCents(r.net); sp += (flow === 'spending' ? -a : 0) - r.cents; }
    return { net: toMoney(net), spending: toMoney(sp) };
  }
  /** Same counting as /flow-rules/preview: rows whose flow would change over the last 12 months. */
  previewFlow(d: FlowDraft, monthsBack = 12): FlowRulePreview {
    const { rx, error } = compile(d.pattern, 'flow'), ok = !!rx && !!d.pattern.trim() && !rx.test('');
    const from = addMonths(this.sp.today, -monthsBack);
    const rows = ok ? this.flowClaims(rx, d.flow, d.applies_to ?? 'any', d.priority ?? 100).filter((r) => r.date >= from) : [];
    const delta = this.flowDelta(rows, d.flow);
    return { pattern: d.pattern, flow: d.flow, valid: ok, error: error ?? (rx && d.pattern.trim() && rx.test('') ? 'Matches everything' : null), rows, count: rows.length, netDelta: delta.net, spendingDelta: delta.spending, months: this.monthCounts(rows, (r) => Math.abs(toCents(r.amount))).months };
  }
  /** Adds flow rules and moves the rows they claim, all history, as one undo. */
  createFlows(drafts: readonly FlowDraft[], label?: string): Undo & { count: number } {
    const ready = drafts.flatMap((d) => { const { rx } = compile(d.pattern, 'flow'); return rx && d.pattern.trim() && !rx.test('') ? [{ body: { pattern: d.pattern, flow: d.flow, applies_to: d.applies_to ?? 'any', priority: d.priority ?? 100, note: d.note ?? null }, rows: this.flowClaims(rx, d.flow, d.applies_to ?? 'any', d.priority ?? 100) }] : []; });
    const n = new Set(ready.flatMap((x) => x.rows.map((r) => r.key))).size;
    const u = this.server.createFlowRules(label ?? `${n} ${n === 1 ? 'row' : 'rows'} moved`, ready.map((x) => ({ body: x.body, keys: new Set(x.rows.map((r) => r.key)) })));
    return { ...u, count: n };
  }
  createFlow(d: FlowDraft) { return this.createFlows([d]); }
  /** A flow pattern for exactly these rows' texts (one per merchant when they differ). */
  flowPatterns(rows: readonly SpendRow[]): string[] {
    const groups = new Map<string, SpendRow[]>();
    for (const r of rows) { const a = groups.get(r.merchantKey); if (a) a.push(r); else groups.set(r.merchantKey, [r]); }
    return [...groups.values()].flatMap((xs) => {
      const sign = xs[0]!.amount > 0, keys = new Set(rows.map((r) => r.key)), texts = [...new Set(xs.map((r) => r.raw))];
      let best: { p: string; n: number } | null = null;
      for (const p of candidates(xs[0]!.merchant, texts, false)) {
        const { rx } = compile(p);
        if (!rx || !xs.every((r) => rx.test(flowText(r)))) continue;
        const n = this.sp.everything.filter((r) => !r.pair && (r.amount > 0) === sign && !keys.has(r.key) && rx.test(flowText(r))).length;
        if (!best || n < best.n) best = { p, n };
        if (n === 0) break;
      }
      return best ? [best.p] : [];
    });
  }

  /** What the API lets you do with a row. Card/bank rows cannot be excluded by hand; Fidelity rows have no category. */
  actionsFor(r: SpendRow): { categorize: boolean; always: boolean; flow: boolean; exclude: boolean; pair: boolean } {
    const sf = r.source === 'simplefin' && !r.prefeed && !r.duplicate, fid = r.source === 'brokerage';
    return { categorize: sf && r.spend, always: sf && r.spend && r.amount < 0, flow: !r.prefeed && !r.duplicate && !r.pair, exclude: fid && !r.pair && (COUNTED.has(r.flow) || r.flow === 'unclassified'), pair: fid && !r.pair && (COUNTED.has(r.flow) || r.flow === 'unclassified') };
  }
  /** Takes Fidelity rows out of cash flow, as one undo. */
  exclude(rows: readonly SpendRow[]): Undo { const xs = rows.filter((r) => r.source === 'brokerage'); return combineUndo(`${xs.length} excluded`, xs.map((r) => this.server.excludeActivity(r.id))); }
  /** Cancels two Fidelity rows of opposite sign against each other. null when they cannot pair. */
  pair(a: SpendRow, b: SpendRow): Undo | null {
    if (a.key === b.key || a.source !== 'brokerage' || b.source !== 'brokerage' || a.pair || b.pair || a.amount * b.amount >= 0) return null;
    return this.server.pairActivities(a.id, b.id);
  }
  /** Plain words for why a row counts the way it does. */
  reason(r: SpendRow): string { return reasonName(r.reason); }

  // ---------- questions

  /** Things only a person can answer, biggest first: unlabeled EFTs, unexplained inflows, transfer-labelled spending. Default: 12 full months plus this one. */
  questions(range: SpendRange = { start: this.sp.range('12m').start, end: this.sp.today }): Question[] {
    const { start, end } = this.sp.range(range);
    return this.sp.memo(`ask|${start}|${end}|${this.local}`, () => {
      const out: Question[] = [], xs = this.sp.inRange({ start, end });
      const ask = (id: string, kind: QuestionKind, title: string, rows: SpendRow[], actions: QuestionAction[]) => {
        const dates = rows.map((r) => r.date).sort();
        out.push({ id, kind, title, total: toMoney(rows.reduce((s, r) => s + Math.abs(toCents(r.amount)), 0)), count: rows.length, rows, first: dates[0] ?? null, last: dates[dates.length - 1] ?? null, actions, merchants: byMerchant(rows), person: rows.length > 0 && rows.every((r) => r.person) && title === rows[0]!.merchant });
      };
      const effect = (rows: SpendRow[], flow: string) => { const d = this.flowDelta(rows, flow); return { spending: d.spending, net: d.net }; };
      const zero = { spending: 0, net: 0 };
      const keep = (id: string, label: string): QuestionAction => ({ id: 'keep', label, effect: zero, run: () => this.dismiss(id) });
      const flow = (id: string, label: string, rows: SpendRow[], to: T.Flow): QuestionAction => ({ id, label, effect: effect(rows, to), run: () => this.createFlows(this.flowPatterns(rows).map((pattern) => ({ pattern, flow: to, applies_to: rows[0]!.amount > 0 ? 'inflow' : 'outflow' })), label) });

      const eft = xs.filter((r) => r.spend && r.node === 'untagged_eft');
      if (eft.length) ask('eft', 'eft', 'Unlabeled EFT', eft, [keep('eft', 'Spending'), { id: 'moved', label: 'Moved', effect: effect(eft, 'transfer'), run: () => this.exclude(eft) }]);

      const inflows = new Map<string, SpendRow[]>();
      for (const r of xs) if (r.flow === 'unclassified' && r.amount !== 0) { const k = r.via === 'Zelle' ? 'zelle' : r.merchantKey; const a = inflows.get(k); if (a) a.push(r); else inflows.set(k, [r]); }
      const small: SpendRow[] = [];
      for (const [k, rows] of inflows) {
        if (k !== 'zelle' && rows.reduce((s, r) => s + Math.abs(r.amount), 0) < 30) { small.push(...rows); continue; }
        const id = 'in:' + k, fid = rows.every((r) => r.source === 'brokerage');
        ask(id, 'inflow', k === 'zelle' ? 'Zelle in' : rows[0]!.merchant, rows, [flow('income', 'Income', rows, 'income'), flow('refund', 'Refund', rows, 'spending'), flow('moved', 'Moved', rows, 'transfer'), ...(fid ? [{ id: 'ignore', label: 'Ignore', effect: zero, run: () => this.exclude(rows) }] : [])]);
      }
      if (small.length) ask('in:small', 'inflow', 'Small inflows', small, [keep('in:small', 'Leave')]);

      const pick = (rows: SpendRow[]): QuestionAction => ({ id: 'category', label: 'Category', effect: zero, open: { kind: 'category', keys: rows.map((r) => r.key) } });
      const cards = xs.filter((r) => r.spend && r.node === 'answer:cards');
      if (cards.length) ask('tr:cards', 'transfer', 'Card payments', cards, [{ id: 'bill', label: 'Card bill', effect: zero, run: () => this.categorize(cards, 'card_bills') }, flow('moved', 'Moved', cards, 'transfer'), pick(cards)]);
      const labelled = new Map<string, SpendRow[]>(), minor: SpendRow[] = [];
      for (const r of xs) if (r.spend && r.node === 'answer:transfer') { const a = labelled.get(r.merchantKey); if (a) a.push(r); else labelled.set(r.merchantKey, [r]); }
      for (const [k, rows] of labelled) {
        if (rows.reduce((s, r) => s + r.cents, 0) < 10000) { minor.push(...rows); continue; }
        const id = 'tr:' + k;
        ask(id, 'transfer', rows[0]!.merchant, rows, [pick(rows), flow('moved', 'Moved', rows, 'transfer'), keep(id, 'Leave')]);
      }
      if (minor.length) ask('tr:small', 'transfer', 'Small transfers', minor, [pick(minor), keep('tr:small', 'Leave')]);

      return out.filter((q) => !this.answered.has(q.id)).sort((a, b) => b.total - a.total);
    });
  }
}

const INSTANCES = new WeakMap<FinanceServer, Tidy>();
/** The one Tidy of a server. */
export function tidy(server: FinanceServer): Tidy {
  let t = INSTANCES.get(server);
  if (!t) INSTANCES.set(server, (t = new Tidy(server)));
  return t;
}
