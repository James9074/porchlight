/**
 * Money movement: one indexed row set joining the ledger with the bank/card transactions, and every spending view computed from it.
 * Nothing here is fetched twice and nothing is hard-coded, so no two figures on a screen can disagree.
 *
 *   const sp = spending(server);          // one instance per server, cached
 *   sp.tree(sp.lastMonth).nodes              // categories that add up to the month's spending, to the cent
 *   sp.compare(sp.lastMonth).lines           // each against its usual (trailing 6 complete months)
 *   server.subscribe(() => render())      // views recompute by themselves after any mutation or undo
 *
 * Signs: `net` and `amount` keep the API's sign (out is negative). Anything called `total`, `out`, `gross` or `spending` is
 * money out as a positive number; `refunds` is money back as a positive number. Sums are done in whole cents.
 */
import type { FinanceServer } from './server';
import { liquidAssets } from './liquid';
import { burnKey, K } from './keys';
import { accountNames, categoryName, ledgerAccountKey, merchant as nameMerchant, rawDescription, type AccountKey, type AccountKind } from './names';
import { addDays, addMonths, daysBetween, etDayOf, fmtDate, monthEnd, monthStart, toDate } from './format';
import { daysIn, median, monthKey, quantile, round2, toCents, toMoney } from './spend-util';

// ---------- types

/** Where a spending row belongs in the year's decomposition. `big` and `lump` are the one-offs. */
export type SpendPart = 'home' | 'everyday' | 'cards' | 'big' | 'lump';
export type IncomeKind = 'pay' | 'retirement' | 'benefits' | 'other';

/** One movement of money: a ledger row joined with its bank/card transaction. Treat as read-only. */
export interface SpendRow {
  /** Ledger key, the only unique id ("simplefin:12", "brokerage:7", "simplefin:9:prefeed"). */
  key: string;
  source: 'simplefin' | 'brokerage';
  /** Transaction or activity id, for PATCH / pair / exclude. Not unique across sources. */
  id: number;
  date: string;
  /** "YYYY-MM" */
  month: string;
  /** Day of the month, 1-31. */
  day: number;
  /** Raw sign: money out is negative. */
  amount: number;
  /** What counts toward net (0 for moved money). */
  net: number;
  /** Spending as a positive number; a refund is negative; 0 when the row is not spending. */
  out: number;
  /** `out` in whole cents. */
  cents: number;
  flow: string;
  reason: string;
  bucket: string | null;
  /** The API's category on bank/card rows (null = none). Fidelity rows have no category. */
  category: string | null;
  /** Leaf of the category tree for spending rows, otherwise "". */
  node: string;
  merchantKey: string;
  merchant: string;
  /** Quiet second part of the merchant: a city or a Zelle memo. May be ''. */
  detail: string;
  /** Who carried it: Square, Toast, PayPal, Zelle… May be ''. */
  via: string;
  /** The payee is a person: privacy mode masks the name too. */
  person: boolean;
  /** Canonical account key: "sf:1", "fid:3". */
  account: AccountKey;
  /** Full account name. */
  accountName: string;
  /** The statement's own text, tidied for display. */
  description: string;
  /** Exact statement text: what rule patterns are matched against. Never print it. */
  raw: string;
  payee: string | null;
  /** Store-card rows carry the item here. */
  memo: string | null;
  /** Fidelity activity type (BUY, WITHDRAWAL, …) or null. */
  activityType: string | null;
  transactedAt: string | null;
  /** Pair id when the API cancelled this row against another. */
  pair: string | null;
  /** Repeats a row of another account ("duplicate_of"). Hidden unless asked for. */
  duplicate: boolean;
  /** Synthetic "charges before the feed began" row: never editable. */
  prefeed: boolean;
  /** Spending row with money coming back. */
  refund: boolean;
  /** Category was set by hand. */
  manual: boolean;
  /** flow === 'spending' */
  spend: boolean;
  /** Truly uncategorized outflow: the tidy queue. */
  uncategorized: boolean;
  part: SpendPart | null;
  /** Big single item or lump (spending), or an unusually large pay row (income). */
  oneOff: boolean;
}

/** A month ("YYYY-MM"), year ("YYYY"), day, preset ("12m", "6m", "3m", "ytd", "all", "t365", "7d", "30d") or explicit dates (inclusive). */
export type SpendRange = string | { start?: string | null; end?: string | null };

/**
 * history = only Fidelity was linked; start = the month the card feed began; partial = total is right, categories are not;
 * complete; provisional = over but still posting; current = month to date; empty = nothing posted.
 */
export type MonthStatus = 'history' | 'start' | 'partial' | 'complete' | 'provisional' | 'current' | 'empty';
export interface MonthMissing { label: string; amount: number | null; date: string | null }
export interface MonthTotals {
  /** Positive. */
  income: number;
  /** Positive: dividends and interest. */
  investment: number;
  /** Positive: money out net of refunds. */
  spending: number;
  fees: number;
  /** Signed: income + investment − spending − fees. Equals /cashflow/net. */
  net: number;
  /** Inflows the API could not name; not in net. */
  unclassified: number;
  /** net if every unclassified inflow turns out to be income. */
  netHigh: number;
  /** All rows including moved money. */
  rows: number;
  /** Spending rows. */
  count: number;
}
export interface SpendMonth extends MonthTotals {
  month: string;
  start: string;
  end: string;
  status: MonthStatus;
  /** Full month with every spending feed present: usable as a baseline. */
  complete: boolean;
  /** The total can be charted and compared (categories may still be partial). */
  usable: boolean;
  /** Two to four words, or null when complete. */
  reason: string | null;
  /** Known-absent items of a provisional month. */
  missing: MonthMissing[];
}

/** refunds: money back that belongs to no category yet (always below zero). It moves into a category once the merchant has one. */
export type NodeKind = 'category' | 'fixed' | 'answer' | 'uncategorized' | 'refunds';
export interface SpendNode {
  /** "dining", "mortgage", "uncategorized", "answer", "answer:cards" … Pass to rows(), merchants(), compare(). */
  key: string;
  label: string;
  /** For tight places. */
  short: string;
  kind: NodeKind;
  /** Net of refunds: all top-level totals add up to the tree total exactly. Below zero when refunds exceed charges (a returned deposit, and "refunds" always). "uncategorized" is the tidy total exactly. */
  total: number;
  /** Before refunds. */
  gross: number;
  refunds: number;
  /** Rows, refunds included. */
  count: number;
  /** Of the tree total, 0-1. */
  share: number;
  children?: SpendNode[];
}
export interface SpendTree { start: string; end: string; total: number; gross: number; refunds: number; count: number; nodes: SpendNode[] }

export interface Usual { median: number; low: number; high: number; q1: number; q3: number; n: number; months: string[]; values: number[] }
export type UsualState = 'over' | 'under' | 'usual' | 'new' | 'none';
export interface CompareLine {
  key: string;
  label: string;
  total: number;
  /** null when fewer than 3 complete months precede the month. */
  usual: Usual | null;
  /** total − median */
  delta: number | null;
  /** Outside the trailing range: over/under. new = never in the trailing months. none = no baseline. */
  state: UsualState;
  /** Part of `total` made of one-off items. */
  oneOff: number;
  children?: CompareLine[];
}
export interface SpendCompare { month: string; status: MonthStatus; /** Set when comparing month to date. */ throughDay: number | null; total: CompareLine; /** Everything except one-offs. */ core: CompareLine; lines: CompareLine[] }

export interface SpendPace {
  month: string;
  /** Days in the month; every array has this length, index 0 = day 1. */
  days: number;
  /** Cumulative spending, null after `asOfDay`. */
  actual: (number | null)[];
  /** Cumulative median and range of the trailing months, or null without a baseline. */
  median: number[] | null;
  low: number[] | null;
  high: number[] | null;
  baseline: string[];
  asOfDay: number;
  /** actual at asOfDay */
  value: number;
  /** median at asOfDay */
  usual: number | null;
}

export interface MerchantStat {
  key: string;
  name: string;
  /** Net of refunds. */
  total: number;
  gross: number;
  refunds: number;
  /** Rows, refunds included. */
  count: number;
  /** Largest single charge. */
  largest: number;
  median: number;
  first: string;
  last: string;
  /** Category leaves, biggest first. */
  nodes: { key: string; label: string; total: number; count: number }[];
  /** Distinct months with a charge. */
  months: number;
}

export interface SpendRefund { row: SpendRow; amount: number; /** The API matched it to a purchase. */ matched: boolean; /** The likely purchase (same merchant, earlier, same or larger amount). */ purchase: SpendRow | null; node: string }

export interface IncomeMonth {
  month: string;
  status: MonthStatus;
  income: number;
  investment: number;
  spending: number;
  net: number;
  /** Pay that can be spent (Fidelity + checking). */
  pay: number;
  /** 401(k) contributions: counted as income by the API, not spendable. */
  retirement: number;
  /** Benefit reimbursements. */
  benefits: number;
  other: number;
  /** net − retirement */
  cashNet: number;
  unclassified: number;
  netHigh: number;
  /** Spending without one-offs. */
  core: number;
  oneOffSpending: number;
  oneOffIncome: number;
  oneOffs: SpendRow[];
  /** Own wires from investments to the bank. Not in income or net. */
  fromInvestments: number;
  missing: MonthMissing[];
}
export interface Paycheck { date: string; total: number; cash: number; retirement: number; employer: string; parts: SpendRow[] }

export interface PartMonth { month: string; home: number; everyday: number; cards: number; big: number; lump: number; core: number; total: number }
export interface SpendParts { months: PartMonth[]; totals: Omit<PartMonth, 'month'>; counts: Record<SpendPart, number>; /** Median month of home + everyday + cards. */ coreMedian: number; oneOffs: SpendRow[] }

export interface SpendBurn { lookback: number; start: string; end: string; history: { month: string; total: number }[]; /** Mean of the months. */ monthly: number; liquid: number; months: number | null; /** Matches the stored API figure (no edits since). */ asApi: boolean }

export interface SpendRhythm {
  days: number;
  daysWithCharge: number;
  medianDay: number;
  meanDay: number;
  /** Monday first. `rows` per calendar day of that weekday; `typical` caps each row at $250 so one purchase does not draw the shape. */
  weekdays: { weekday: number; label: string; rows: number; perDay: number; mean: number; typical: number }[];
  /** Index 0 = day 1 of the month. */
  monthDays: { day: number; rows: number; total: number }[];
  byDate: { date: string; total: number; count: number }[];
}

export interface SpendTick { key: string; date: string; /** 0-1 across the range. */ x: number; /** 0-1 log height. */ h: number; out: number; node: string; part: SpendPart | null; oneOff: boolean; refund: boolean; uncategorized: boolean }

export interface SpendFeed {
  /** The live account's key. */
  key: AccountKey;
  name: string;
  kind: AccountKind;
  source: 'simplefin' | 'brokerage';
  /** Account keys merged into this feed (re-linked copies). */
  accounts: AccountKey[];
  first: string;
  last: string;
  rows: number;
  /** Balance date of the live copy, if the API gives one. */
  balanceDate: string | null;
  /** Balance older than 7 days. */
  stale: boolean;
  /** Rows per month, oldest first, from the very first month to today. */
  months: { month: string; rows: number }[];
}

export interface SpendQuery {
  range?: SpendRange;
  /** Tree node key; group keys include their children. */
  node?: string;
  merchant?: string;
  account?: string;
  part?: SpendPart;
  flow?: string | string[];
  uncategorized?: boolean;
  /** Include rows that repeat another account's row. */
  duplicates?: boolean;
  sort?: 'date' | 'size';
  limit?: number;
}

// ---------- constants and small helpers

/** Leaves names.ts does not know: the group of spending that needs a person's answer and its two halves. */
const OWN_LABEL: Readonly<Record<string, [label: string, short: string]>> = { answer: ['Needs an answer', 'Answer'], 'answer:cards': ['Card payments', 'Cards'], 'answer:transfer': ['Transfers out', 'Transfers'], other: ['Other bills', 'Other'], refunds: ['Refunds', 'Refunds'] };
const PARENT: Readonly<Record<string, string>> = { untagged_eft: 'answer', 'answer:cards': 'answer', 'answer:transfer': 'answer' };
/** Top-level node of a leaf. */
export const topNode = (leaf: string): string => PARENT[leaf] ?? leaf;
const FIXED = new Set(['mortgage', 'rent', 'taxes', 'card_bills']);
const NOT_SPEND_CATEGORY = new Set(['transfer', 'income', 'cash']);
/** Label of any node or category key. */
export const nodeLabel = (key: string): string => OWN_LABEL[key]?.[0] ?? categoryName(key).label;
/** Short label of any node or category key. */
export const nodeShort = (key: string): string => OWN_LABEL[key]?.[1] ?? categoryName(key).short;
const nodeKind = (key: string): NodeKind => (key === 'uncategorized' || key === 'refunds' ? key : topNode(key) === 'answer' ? 'answer' : FIXED.has(key) ? 'fixed' : 'category');

/** Single items at or above this are called out as one-offs. */
export const BIG_ITEM = 1000;
export const SPEND_PARTS: readonly SpendPart[] = ['home', 'everyday', 'cards', 'big', 'lump'];
export const SPEND_PART_LABEL: Readonly<Record<SpendPart, string>> = { home: 'Home', everyday: 'Everyday', cards: 'Card bills', big: 'Big items', lump: 'Lump sums' };
const CORE = new Set<SpendPart>(['home', 'everyday', 'cards']);

const sumCents = (rows: readonly SpendRow[]) => { let s = 0; for (const r of rows) s += r.cents; return s; };
/** Sum of spending over rows, exact to the cent. */
export const totalOut = (rows: readonly SpendRow[]): number => toMoney(sumCents(rows));
/** 0-1 height on a log scale, $1 to $35k by default: one scale for every strip. */
export const logHeight = (n: number, lo = 1, hi = 35000): number => Math.max(0, Math.min(1, Math.log(Math.max(Math.abs(n), lo) / lo) / Math.log(hi / lo)));

const tidied = new Map<string, string>();
const ORIGINATOR = / ?\bORIG: ?[A-Z .]+?(?= SND BK| ID:|$)/;
/** Text safe to print: spaces collapsed, and the sender's name of a wire dropped. */
const printable = (d: string): string => { let t = tidied.get(d); if (t === undefined) tidied.set(d, (t = rawDescription(d).replace(ORIGINATOR, ''))); return t; };

/** Fidelity debits whose merchant never appears on a card or bank feed. Tried after same-merchant history and the category rules. */
const FIDELITY_HINT: readonly [RegExp, string][] = [[/waste|water|electric|energy|gas co/i, 'utilities'], [/insur|\bins\b|assurance|aviatio/i, 'insurance'], [/\btax|taxrfd|\birs\b/i, 'taxes']];
const PAY_FLOW = new Set(['user_rule:income', 'bank_income']);
/** Pay: the word itself. */
const PAYROLL = /payroll|\bsalary\b/i;

type Static = Pick<SpendRow, 'key' | 'source' | 'id' | 'date' | 'month' | 'day' | 'merchantKey' | 'merchant' | 'detail' | 'via' | 'person' | 'account' | 'accountName' | 'description' | 'raw' | 'payee' | 'memo' | 'activityType' | 'transactedAt' | 'prefeed'>;
interface Index {
  /** Newest first, duplicates included. */
  all: SpendRow[];
  /** Newest first, without duplicates. */
  rows: SpendRow[];
  byKey: Map<string, SpendRow>;
  byMonth: Map<string, SpendRow[]>;
  /** merchantKey → leaf → gross cents over all time (bank/card outflows). */
  history: Map<string, Map<string, number>>;
}

/** The income kind of an income row, or null. */
export function incomeKind(r: SpendRow): IncomeKind | null {
  if (r.flow !== 'income') return null;
  if (r.reason === 'retirement_contribution') return 'retirement';
  if (/reimb/i.test(r.raw)) return 'benefits';
  return (r.reason === 'payroll_into_brokerage' || (PAY_FLOW.has(r.reason) && PAYROLL.test(r.raw))) && Math.abs(r.amount) >= 1 ? 'pay' : 'other';
}

// ---------- the index

export class Spending {
  private ix: Index | null = null;
  private stamp = '';
  private cache = new Map<string, unknown>();
  /** What a row says whatever it is filed as. Made again when the feed changes it: a pending charge gets its date and name as it posts. */
  private statics = new Map<string, { x: Static; payee: string | null | undefined; memo: string | null | undefined }>();
  private reuse = new Map<string, { sig: string; x: Static; row: SpendRow }>();

  constructor(readonly server: FinanceServer) {}

  /** Changes whenever any view may have changed; handy as a memo key. */
  get version(): string { return `${this.server.version}|${this.server.mode === 'empty' ? 'e' : ''}`; }
  get today(): string { return this.server.today; }

  /** Computes once per data version. */
  memo<X>(key: string, fn: () => X): X {
    this.index();
    if (this.cache.has(key)) return this.cache.get(key) as X;
    const v = fn();
    if (this.cache.size > 800) this.cache.clear();
    this.cache.set(key, v);
    return v;
  }

  private index(): Index {
    const v = this.version;
    if (this.ix && this.stamp === v) return this.ix;
    this.stamp = v;
    this.cache.clear();
    return (this.ix = this.build());
  }

  private build(): Index {
    const s = this.server;
    if (s.mode === 'empty') return { all: [], rows: [], byKey: new Map(), byMonth: new Map(), history: new Map() };
    const tx = new Map(s.tx.map((t) => [t.id, t]));
    const led = s.ledger, acct = new Map(accountNames(s).map((a) => [a.key, a]));
    const st: Static[] = [], cat: (string | null)[] = [];
    const history: Index['history'] = new Map();
    for (const r of led) {
      const t = r.source === 'simplefin' ? tx.get(r.row_id) : undefined;
      const had = this.statics.get(r.key);
      let x = had?.x;
      if (!x || x.raw !== r.description || x.date !== r.date || had!.payee !== t?.payee || had!.memo !== t?.memo || x.accountName !== (acct.get(x.account)?.full ?? r.account_name)) {
        const prefeed = r.key.endsWith(':prefeed');
        const m = nameMerchant(r.description, t?.payee), account = ledgerAccountKey(r);
        x = { key: r.key, source: r.source as Static['source'], id: r.row_id, date: r.date, month: monthKey(r.date), day: Number(r.date.slice(8, 10)), merchantKey: m.key, merchant: m.name, detail: m.detail, via: m.via, person: m.person, account, accountName: acct.get(account)?.full ?? r.account_name, description: printable(r.description), raw: r.description, payee: prefeed || / Orig: /i.test(t?.payee ?? '') ? null : t?.payee ?? null, memo: prefeed || !t?.memo ? null : rawDescription(t.memo) || null, activityType: r.source === 'brokerage' ? r.type_or_category || null : null, transactedAt: t?.transacted_at ?? null, prefeed };
        this.statics.set(r.key, { x, payee: t?.payee, memo: t?.memo });
      }
      const c = r.source === 'simplefin' && !x.prefeed ? (t ? t.category : r.type_or_category) || null : null;
      st.push(x); cat.push(c);
      if (c !== 'transfer' && r.source === 'simplefin' && r.flow === 'spending' && r.amount < 0 && !x.prefeed) {
        const h = history.get(x.merchantKey) ?? new Map<string, number>();
        const leaf = c ?? 'uncategorized';
        h.set(leaf, (h.get(leaf) ?? 0) - toCents(r.net_amount));
        history.set(x.merchantKey, h);
      }
    }
    const dominant = (key: string, named: boolean): string | null => {
      let best: string | null = null, top = 0;
      for (const [k, v] of history.get(key) ?? []) if (v > top && !(named && k === 'uncategorized')) { top = v; best = k; }
      return best;
    };
    const rules = (s.stored<{ pattern: string; category: string; priority: number }[]>(K.categoryRules) ?? []).filter((r) => r.category !== 'transfer' && r.category !== 'income').sort((a, b) => a.priority - b.priority).flatMap((r) => { try { return [{ rx: new RegExp(r.pattern, 'i'), category: r.category }]; } catch { return []; } });
    const fidelity = new Map<string, string>();
    const leafOf = (i: number): string => {
      const r = led[i]!, x = st[i]!, c = cat[i];
      if (x.prefeed) return 'card_bills';
      if (r.source === 'brokerage') {
        if (r.bucket === 'cc_payment_untracked') return 'card_bills';
        if (r.bucket && r.bucket !== 'other' && r.bucket !== 'cc_payment') return r.bucket;
        const known = fidelity.get(x.merchantKey);
        if (known) return known;
        const leaf = dominant(x.merchantKey, true) ?? rules.find((q) => q.rx.test(r.description))?.category ?? FIDELITY_HINT.find(([rx]) => rx.test(r.description))?.[1] ?? 'other';
        fidelity.set(x.merchantKey, leaf);
        return leaf;
      }
      if (r.amount > 0) {
        const leaf = c && !NOT_SPEND_CATEGORY.has(c) ? c : dominant(x.merchantKey, false);
        return leaf && leaf !== 'uncategorized' ? leaf : 'refunds'; // "Uncategorized" is outflows only
      }
      if (c === 'transfer') return r.bucket === 'cc_payment_untracked' || /payment to (crd|acct)|credit card/i.test(r.description) ? 'answer:cards' : 'answer:transfer';
      return c ?? 'uncategorized';
    };
    // A merchant with four or more months at $1,000+ is a bill, not a one-off (a car payment).
    const bigMonths = new Map<string, Set<string>>();
    led.forEach((r, i) => { if (r.flow === 'spending' && -r.net_amount >= BIG_ITEM) { const k = st[i]!.merchantKey; const m = bigMonths.get(k) ?? new Set<string>(); m.add(st[i]!.month); bigMonths.set(k, m); } });
    const pay = this.usualPay(led, st);
    const all: SpendRow[] = [], rows: SpendRow[] = [], byKey: Index['byKey'] = new Map(), byMonth: Index['byMonth'] = new Map();
    led.forEach((r, i) => {
      const x = st[i]!, c = cat[i] ?? null, spend = r.flow === 'spending';
      const node = spend ? leafOf(i) : '';
      const cents = spend ? -toCents(r.net_amount) : 0;
      let part: SpendPart | null = null;
      if (spend) {
        if (node === 'mortgage' || node === 'rent') part = 'home';
        else if (cents > 0 && (node === 'untagged_eft' || (node === 'taxes' && r.source === 'brokerage'))) part = 'lump';
        else if (node === 'card_bills' || node === 'answer:cards') part = 'cards';
        else part = cents >= BIG_ITEM * 100 && (bigMonths.get(x.merchantKey)?.size ?? 0) < 4 ? 'big' : 'everyday';
      }
      const oneOff = part === 'big' || part === 'lump' || (r.flow === 'income' && pay.has(r.key));
      const manual = r.source === 'simplefin' && !x.prefeed ? !!tx.get(r.row_id)?.category_manual : false;
      const sig = `${r.net_amount}|${r.flow}|${r.reason}|${r.bucket ?? ''}|${c ?? ''}|${manual}|${node}|${part ?? ''}|${oneOff}|${r.pair_id ?? ''}`;
      let row = this.reuse.get(r.key);
      if (!row || row.sig !== sig || row.x !== x || row.row.amount !== r.amount) {
        const dup = r.reason.startsWith('duplicate_of');
        row = { sig, x, row: { ...x, amount: r.amount, net: r.net_amount === 0 ? 0 : r.net_amount, out: toMoney(cents), cents, flow: r.flow, reason: r.reason, bucket: r.bucket ?? null, category: c, node, pair: r.pair_id ?? null, duplicate: dup, refund: spend && cents < 0, manual, spend, uncategorized: spend && r.source === 'simplefin' && r.amount < 0 && !c && !x.prefeed && !dup, part, oneOff } };
        this.reuse.set(r.key, row);
      }
      const o = row.row;
      all.push(o); byKey.set(o.key, o);
      if (!o.duplicate) { rows.push(o); const m = byMonth.get(o.month); if (m) m.push(o); else byMonth.set(o.month, [o]); }
    });
    return { all, rows, byKey, byMonth, history };
  }

  /** Income rows far above that payer's usual amount at the time (a bonus, a severance). */
  private usualPay(led: FinanceServer['ledger'], st: Static[]): Set<string> {
    const out = new Set<string>(), by = new Map<string, number[]>();
    led.forEach((r, i) => { if (r.flow === 'income' && r.amount >= 1) { const k = st[i]!.merchantKey + '|' + st[i]!.account; const a = by.get(k) ?? []; a.push(i); by.set(k, a); } });
    for (const ix of by.values()) for (const i of ix) {
      if (led[i]!.amount < 10000) continue;
      const d = led[i]!.date, from = addDays(d, -120), to = addDays(d, 120);
      const near = ix.filter((j) => led[j]!.date >= from && led[j]!.date <= to).map((j) => led[j]!.amount);
      if (near.length >= 3 && led[i]!.amount > 2.5 * median(near)) out.add(led[i]!.key);
    }
    return out;
  }

  // ---------- rows

  /** Every row (not only spending), newest first, duplicates left out. */
  get everything(): readonly SpendRow[] { return this.index().rows; }
  /** Every row including duplicates. */
  get raw(): readonly SpendRow[] { return this.index().all; }
  row(key: string): SpendRow | undefined { return this.index().byKey.get(key); }
  /** The spending row of a bank/card transaction id. */
  rowOfTx(id: number): SpendRow | undefined { return this.index().byKey.get('simplefin:' + id); }
  /** Category leaves this merchant's charges have carried, biggest first (all time). */
  merchantHistory(key: string): { node: string; total: number }[] { return [...(this.index().history.get(key) ?? [])].map(([node, c]) => ({ node, total: toMoney(c) })).sort((a, b) => b.total - a.total); }

  /** Resolves any range to inclusive dates. Full-month presets end with the last finished month. */
  range(r: SpendRange = '12m'): { start: string; end: string } {
    if (typeof r !== 'string') return { start: r.start ?? '0000-01-01', end: r.end ?? '9999-12-31' };
    let m: RegExpExecArray | null;
    if (/^\d{4}-\d\d$/.test(r)) return { start: r + '-01', end: monthEnd(r + '-01') };
    if (/^\d{4}-\d\d-\d\d$/.test(r)) return { start: r, end: r };
    if (/^\d{4}$/.test(r)) return { start: r + '-01-01', end: r + '-12-31' };
    if ((m = /^(\d+)m$/.exec(r))) { const end = addDays(monthStart(this.today), -1); return { start: addMonths(monthStart(this.today), -Number(m[1])), end }; }
    if ((m = /^(\d+)d$/.exec(r))) return { start: addDays(this.today, 1 - Number(m[1])), end: this.today };
    if (r === 'ytd') return { start: this.today.slice(0, 4) + '-01-01', end: this.today };
    if (r === 't365') return { start: addDays(this.today, -364), end: this.today };
    return { start: '0000-01-01', end: '9999-12-31' };
  }

  /** Rows of a range, newest first (binary search over the sorted ledger). */
  inRange(r?: SpendRange): readonly SpendRow[] {
    const { start, end } = this.range(r ?? 'all'), xs = this.index().rows;
    const cut = (f: (d: string) => boolean) => { let a = 0, b = xs.length; while (a < b) { const k = (a + b) >> 1; if (f(xs[k]!.date)) a = k + 1; else b = k; } return a; };
    return xs.slice(cut((d) => d > end), cut((d) => d >= start));
  }

  private ofMerchant(key: string, range?: SpendRange): readonly SpendRow[] {
    const by = this.memo('byMerchant', () => { const m = new Map<string, SpendRow[]>(); for (const r of this.index().rows) { const a = m.get(r.merchantKey); if (a) a.push(r); else m.set(r.merchantKey, [r]); } return m; });
    const { start, end } = this.range(range ?? 'all');
    return (by.get(key) ?? []).filter((r) => r.date >= start && r.date <= end);
  }

  /** Spending rows by default (set `flow` for others). */
  rows(q: SpendQuery = {}): SpendRow[] {
    const flows = q.flow === undefined ? ['spending'] : Array.isArray(q.flow) ? q.flow : [q.flow];
    const base = q.merchant && !q.duplicates ? this.ofMerchant(q.merchant, q.range) : q.duplicates ? ((x) => this.index().all.filter((r) => r.date >= x.start && r.date <= x.end))(this.range(q.range ?? 'all')) : this.inRange(q.range);
    const out = base.filter((r) => flows.includes(r.flow) && (!q.node || r.node === q.node || topNode(r.node) === q.node) && (!q.merchant || r.merchantKey === q.merchant) && (!q.account || r.account === q.account) && (!q.part || r.part === q.part) && (q.uncategorized === undefined || r.uncategorized === q.uncategorized));
    if (q.sort === 'size') out.sort((a, b) => b.cents - a.cents || (a.date < b.date ? 1 : -1));
    return q.limit ? out.slice(0, q.limit) : out;
  }

  // ---------- months

  /** The last month that has any spending. */
  get lastMonth(): string { return this.memo('lastMonth', () => this.index().rows.find((r) => r.spend)?.month ?? monthKey(this.today)); }
  /** The last finished calendar month. */
  get lastFullMonth(): string { return monthKey(addDays(monthStart(this.today), -1)); }

  /** Income, spending and net of any range. Equals /cashflow/net to the cent. */
  totals(range?: SpendRange): MonthTotals { return this.totalsOf(this.inRange(range)); }
  private totalsOf(xs: readonly SpendRow[]): MonthTotals {
    let inc = 0, inv = 0, sp = 0, fee = 0, unc = 0, n = 0;
    for (const r of xs) {
      if (r.flow === 'spending') { sp += r.cents; n++; } else if (r.flow === 'income') inc += toCents(r.net); else if (r.flow === 'investment_income') inv += toCents(r.net); else if (r.flow === 'fees') fee -= toCents(r.net); else if (r.flow === 'unclassified') unc += toCents(r.amount);
    }
    const net = inc + inv - sp - fee;
    return { income: toMoney(inc), investment: toMoney(inv), spending: toMoney(sp), fees: toMoney(fee), net: toMoney(net), unclassified: toMoney(unc), netHigh: toMoney(net + Math.max(0, unc)), rows: xs.length, count: n };
  }

  /** Every calendar month from the first row to today, oldest first. */
  months(): SpendMonth[] {
    return this.memo('months', () => {
      const ix = this.index();
      if (!ix.rows.length) return [];
      const first = ix.rows[ix.rows.length - 1]!.month, end = monthKey(this.today), out: SpendMonth[] = [];
      const feeds = this.coverage().filter((f) => f.source === 'simplefin');
      const began = feeds.map((f) => f.first).sort()[0] ?? '9999-12-31';
      const spendBy = new Map<string, number>();
      for (const r of ix.rows) if (r.spend && r.source === 'simplefin') spendBy.set(r.account, (spendBy.get(r.account) ?? 0) + r.cents);
      const weight = (f: SpendFeed) => f.accounts.reduce((s, a) => s + (spendBy.get(a) ?? 0), 0);
      const mainCard = feeds.filter((f) => f.kind === 'card').sort((a, b) => weight(b) - weight(a))[0];
      // Other cards' bills are counted as they are paid, so only the bank accounts and the main card decide completeness.
      const core = feeds.filter((f) => f.kind === 'checking' || f === mainCard), named = (f: SpendFeed) => (f.kind === 'checking' ? f.name.toLowerCase() : f.name);
      for (let m = first; m <= end; m = monthKey(addMonths(m + '-01', 1))) {
        const start = m + '-01', last = monthEnd(start), xs = ix.byMonth.get(m) ?? [];
        const late = core.filter((f) => f.first > start);
        let status: MonthStatus, reason: string | null = null, missing: MonthMissing[] = [];
        if (m === end) { status = xs.length ? 'current' : 'empty'; reason = xs.length ? 'So far' : 'Nothing posted yet'; }
        else if (last < began) { status = 'history'; reason = 'Fidelity only'; }
        else if (start < began) { status = 'start'; reason = `Cards from ${fmtDate(began)}`; }
        else if (late.length) { status = 'partial'; const f = late[0]!; reason = f.first > last ? `No ${named(f)} yet` : `${f.name} from ${fmtDate(f.first)}`; }
        else { missing = m === this.lastFullMonth ? this.missingOf(m) : []; status = missing.length ? 'provisional' : 'complete'; if (missing.length) reason = 'Still posting'; }
        out.push({ month: m, start, end: last, status, complete: status === 'complete', usable: status === 'complete' || status === 'partial' || status === 'provisional' || status === 'current', reason, missing, ...this.totalsOf(xs) });
      }
      return out;
    });
  }
  month(m: string): SpendMonth | undefined { return this.months().find((x) => x.month === m); }
  /** The last n finished months that can be charted (default 12). */
  chartMonths(n = 12): SpendMonth[] { const { start, end } = this.range(`${n}m`); return this.months().filter((m) => m.start >= start && m.end <= end); }

  /** What a just-finished month still lacks, judged by what every recent month had. */
  private missingOf(m: string): MonthMissing[] {
    const out: MonthMissing[] = [], xs = this.index().byMonth.get(m) ?? [];
    const checks = this.paychecks({ start: addMonths(m + '-01', -4), end: monthEnd(m + '-01') });
    const accounts = new Map<string, SpendRow>();
    for (const c of checks) for (const p of c.parts) if (!accounts.has(p.account)) accounts.set(p.account, p);
    for (const c of checks) if (monthKey(c.date) === m) for (const [a] of accounts) {
      const had = checks.filter((k) => k !== c && k.date < c.date).slice(0, 3);
      if (c.parts.some((p) => p.account === a) || had.length < 3 || !had.every((k) => k.parts.some((p) => p.account === a))) continue;
      const like = had.map((k) => k.parts.filter((p) => p.account === a).reduce((s, p) => s + p.amount, 0));
      out.push({ label: `Pay to ${accounts.get(a)!.accountName}`, amount: round2(median(like)), date: c.date });
    }
    const had = (k: string) => (this.index().byMonth.get(k) ?? []).some((r) => r.flow === 'investment_income');
    if (!had(m) && [1, 2, 3, 4, 5, 6].every((i) => had(monthKey(addMonths(m + '-01', -i))))) out.push({ label: 'Interest', amount: null, date: null });
    if (xs.length && daysBetween(monthEnd(m + '-01'), this.today) < 4) out.push({ label: 'Late card charges', amount: null, date: null });
    return out;
  }

  /** Which accounts have rows, since when, and whether their balance is stale. Re-linked copies are one feed. Most rows first. */
  coverage(): SpendFeed[] {
    return this.memo('coverage', () => {
      const ix = this.index();
      if (!ix.rows.length) return [];
      const names = new Map(accountNames(this.server).map((a) => [a.key, a]));
      const live = new Map<string, any>((this.server.stored<any[]>(K.sfAccounts) ?? []).map((a) => [`sf:${a.id}`, a]));
      const by = new Map<string, SpendFeed & { m: Map<string, number> }>();
      for (const r of ix.rows) {
        const n = names.get(r.account), a = live.get(r.account), k = `${r.source}|${n?.full ?? r.accountName}`;
        let f = by.get(k);
        if (!f) by.set(k, (f = { key: r.account, name: n?.full ?? r.accountName, kind: n?.kind ?? 'other', source: r.source, accounts: [], first: r.date, last: r.date, rows: 0, balanceDate: null, stale: false, months: [], m: new Map() }));
        f.rows++; if (r.date < f.first) f.first = r.date; if (r.date > f.last) f.last = r.date;
        f.m.set(r.month, (f.m.get(r.month) ?? 0) + 1);
        if (!f.accounts.includes(r.account)) f.accounts.push(r.account);
        if (!n?.replaced) f.key = r.account;
        if (a && !a.archived && a.balance_date) f.balanceDate = etDayOf(a.balance_date);
      }
      const from = monthKey([...by.values()].map((f) => f.first).sort()[0]!);
      return [...by.values()].map(({ m, ...f }) => {
        for (let k = from; k <= monthKey(this.today); k = monthKey(addMonths(k + '-01', 1))) f.months.push({ month: k, rows: m.get(k) ?? 0 });
        return { ...f, stale: f.balanceDate !== null && daysBetween(f.balanceDate, this.today) > 7 };
      }).sort((a, b) => b.rows - a.rows);
    });
  }

  // ---------- categories

  /** Category tree of any range; top-level totals add up to the spending total exactly. Biggest first. */
  tree(range: SpendRange = '12m'): SpendTree {
    const { start, end } = this.range(range);
    return this.memo(`tree|${start}|${end}`, () => {
      const acc = new Map<string, { net: number; gross: number; back: number; n: number }>();
      const add = (k: string, c: number) => { const e = acc.get(k) ?? { net: 0, gross: 0, back: 0, n: 0 }; e.net += c; if (c > 0) e.gross += c; else e.back -= c; e.n++; acc.set(k, e); };
      const xs = this.rows({ range: { start, end } });
      for (const r of xs) { add(r.node, r.cents); add('*', r.cents); const t = topNode(r.node); if (t !== r.node) add(t, r.cents); }
      const all = acc.get('*') ?? { net: 0, gross: 0, back: 0, n: 0 };
      const node = (key: string): SpendNode => { const e = acc.get(key)!; return { key, label: nodeLabel(key), short: nodeShort(key), kind: nodeKind(key), total: toMoney(e.net), gross: toMoney(e.gross), refunds: toMoney(e.back), count: e.n, share: all.net ? e.net / all.net : 0 }; };
      const keys = [...acc.keys()].filter((k) => k !== '*');
      const size = (a: SpendNode, b: SpendNode) => b.total - a.total || (a.key < b.key ? -1 : 1);
      const nodes = keys.filter((k) => topNode(k) === k).map((k) => { const n = node(k), kids = keys.filter((c) => c !== k && topNode(c) === k).map(node).sort(size); return kids.length ? { ...n, children: kids } : n; }).sort(size);
      return { start, end, total: toMoney(all.net), gross: toMoney(all.gross), refunds: toMoney(all.back), count: all.n, nodes };
    });
  }

  /** Uncategorized outflows of a range: the one meaning of "Uncategorized". */
  uncategorized(range: SpendRange = '12m'): { count: number; total: number; merchants: number; rows: SpendRow[] } {
    const { start, end } = this.range(range);
    return this.memo(`unc|${start}|${end}`, () => { const rows = this.rows({ range: { start, end }, uncategorized: true }); return { count: rows.length, total: totalOut(rows), merchants: new Set(rows.map((r) => r.merchantKey)).size, rows }; });
  }

  // ---------- usual

  /** The complete months used as "usual" for a month: up to n before it, newest first. */
  baseline(month: string, n = 6): string[] { return this.months().filter((m) => m.complete && m.month < month).slice(-n).reverse().map((m) => m.month); }

  private usualOf(values: number[], months: string[]): Usual | null {
    if (values.length < 3) return null;
    const s = [...values].sort((a, b) => a - b);
    return { median: round2(quantile(s, 0.5)), low: toMoney(Math.round(s[0]! * 100)), high: toMoney(Math.round(s[s.length - 1]! * 100)), q1: round2(quantile(s, 0.25)), q3: round2(quantile(s, 0.75)), n: s.length, months, values };
  }

  /** A month against its usual, per category and in total. A running month compares the same number of days. */
  compare(month: string, opts: { throughDay?: number; n?: number } = {}): SpendCompare {
    const info = this.month(month);
    const through = opts.throughDay ?? (month === monthKey(this.today) ? Number(this.today.slice(8)) : null);
    // the last day of a month stands for all that is left of a longer one, as in pace()
    const cut = through !== null && through >= Number(monthEnd(month + '-01').slice(8)) ? null : through;
    return this.memo(`cmp|${month}|${through}|${opts.n ?? 6}`, () => {
      const base = this.baseline(month, opts.n ?? 6);
      const sums = (m: string) => {
        const t = new Map<string, number>(), off = new Map<string, number>();
        for (const r of this.index().byMonth.get(m) ?? []) {
          if (!r.spend || (cut !== null && r.day > cut)) continue;
          const ks = new Set([r.node, topNode(r.node), '*', ...(r.part && CORE.has(r.part) ? ['*core'] : [])]);
          for (const k of ks) { t.set(k, (t.get(k) ?? 0) + r.cents); if (r.oneOff) off.set(k, (off.get(k) ?? 0) + r.cents); }
        }
        return { t, off };
      };
      const mine = sums(month), prior = base.map(sums);
      const line = (key: string, label: string): CompareLine => {
        const total = toMoney(mine.t.get(key) ?? 0);
        const usual = this.usualOf(prior.map((p) => toMoney(p.t.get(key) ?? 0)), base);
        const state: UsualState = !usual ? 'none' : usual.high === 0 && total > 0 ? 'new' : total > usual.high ? 'over' : total < usual.low ? 'under' : 'usual';
        return { key, label, total, usual, delta: usual ? round2(total - usual.median) : null, state, oneOff: toMoney(mine.off.get(key) ?? 0) };
      };
      const keys = new Set<string>();
      for (const m of [mine, ...prior]) for (const k of m.t.keys()) if (!k.startsWith('*')) keys.add(k);
      const order = (a: CompareLine, b: CompareLine) => b.total - a.total || (b.usual?.median ?? 0) - (a.usual?.median ?? 0) || (a.key < b.key ? -1 : 1);
      const lines = [...keys].filter((k) => topNode(k) === k).map((k) => { const l = line(k, nodeLabel(k)), kids = [...keys].filter((c) => c !== k && topNode(c) === k).map((c) => line(c, nodeLabel(c))).sort(order); return kids.length ? { ...l, children: kids } : l; }).sort(order);
      return { month, status: info?.status ?? 'empty', throughDay: through, total: line('*', 'Spending'), core: line('*core', 'Without one-offs'), lines };
    });
  }

  /** Cumulative spending by day against the trailing months' band. Never a forecast. */
  pace(month: string, opts: { node?: string; coreOnly?: boolean; n?: number } = {}): SpendPace {
    return this.memo(`pace|${month}|${opts.node ?? ''}|${opts.coreOnly ?? ''}|${opts.n ?? 6}`, () => {
      const days = daysIn(month), base = this.baseline(month, opts.n ?? 6);
      const cum = (m: string): number[] => {
        const d = new Array<number>(days).fill(0);
        for (const r of this.index().byMonth.get(m) ?? []) if (r.spend && (!opts.node || r.node === opts.node || topNode(r.node) === opts.node) && (!opts.coreOnly || (r.part !== null && CORE.has(r.part)))) { const i = Math.min(r.day, days) - 1; d[i] = d[i]! + r.cents; }
        for (let i = 1; i < days; i++) d[i] = d[i]! + d[i - 1]!;
        return d;
      };
      const cur = monthKey(this.today);
      const asOfDay = month < cur ? days : month === cur ? Number(this.today.slice(8)) : 0;
      const mine = cum(month), prior = base.map(cum), enough = prior.length >= 3;
      const band = (f: (s: number[]) => number) => (enough ? mine.map((_, i) => round2(f(prior.map((p) => p[i]! / 100).sort((a, b) => a - b)))) : null);
      const med = band((s) => quantile(s, 0.5));
      return { month, days, actual: mine.map((c, i) => (i < asOfDay ? toMoney(c) : null)), median: med, low: band((s) => s[0]!), high: band((s) => s[s.length - 1]!), baseline: base, asOfDay, value: asOfDay ? toMoney(mine[asOfDay - 1]!) : 0, usual: med && asOfDay ? med[asOfDay - 1]! : null };
    });
  }

  // ---------- merchants, sizes, refunds

  /** Merchants of a range (optionally within a category leaf or group), biggest first. Refunds net inside their merchant. */
  merchants(range: SpendRange = '12m', q: Omit<SpendQuery, 'range' | 'sort' | 'limit'> = {}): MerchantStat[] {
    const { start, end } = this.range(range);
    return this.memo(`mer|${start}|${end}|${JSON.stringify(q)}`, () => {
      const by = new Map<string, SpendRow[]>();
      for (const r of this.rows({ ...q, range: { start, end } })) { const a = by.get(r.merchantKey); if (a) a.push(r); else by.set(r.merchantKey, [r]); }
      return [...by.entries()].map(([key, xs]): MerchantStat => {
        const outs = xs.filter((r) => r.cents > 0).map((r) => r.cents).sort((a, b) => a - b);
        const nodes = new Map<string, { c: number; n: number }>();
        for (const r of xs) { const e = nodes.get(r.node) ?? { c: 0, n: 0 }; e.c += r.cents; e.n++; nodes.set(r.node, e); }
        const gross = outs.reduce((a, b) => a + b, 0), net = sumCents(xs);
        return { key, name: xs[0]!.merchant, total: toMoney(net), gross: toMoney(gross), refunds: toMoney(gross - net), count: xs.length, largest: toMoney(outs[outs.length - 1] ?? 0), median: round2(quantile(outs, 0.5) / 100), first: xs[xs.length - 1]!.date, last: xs[0]!.date, nodes: [...nodes].map(([k, e]) => ({ key: k, label: nodeLabel(k), total: toMoney(e.c), count: e.n })).sort((a, b) => b.total - a.total), months: new Set(xs.filter((r) => r.cents > 0).map((r) => r.month)).size };
      }).sort((a, b) => b.total - a.total || b.count - a.count || (a.key < b.key ? -1 : 1));
    });
  }
  /** One merchant over a range, or undefined. */
  merchant(key: string, range: SpendRange = 'all'): MerchantStat | undefined { return this.merchants(range).find((m) => m.key === key); }
  /** Monthly totals of any row query over the last n finished months plus the running one, oldest first. */
  monthly(q: Omit<SpendQuery, 'range'> = {}, n = 12): { month: string; total: number; count: number }[] {
    const { start } = this.range(`${n}m`), by = new Map<string, { c: number; n: number }>();
    for (const r of this.rows({ ...q, range: { start, end: this.today } })) { const e = by.get(r.month) ?? { c: 0, n: 0 }; e.c += r.cents; e.n++; by.set(r.month, e); }
    const out: { month: string; total: number; count: number }[] = [];
    for (let m = monthKey(start); m <= monthKey(this.today); m = monthKey(addMonths(m + '-01', 1))) out.push({ month: m, total: toMoney(by.get(m)?.c ?? 0), count: by.get(m)?.n ?? 0 });
    return out;
  }
  /** Largest charges of a range. `oneOffs` keeps only the big single items and lump sums. */
  biggest(range: SpendRange = '12m', n = 20, opts: { oneOffs?: boolean } = {}): SpendRow[] { return this.rows({ range, sort: 'size' }).filter((r) => r.cents > 0 && (!opts.oneOffs || r.oneOff)).slice(0, n); }
  /** Money back, with the purchase it most likely belongs to. Newest first. */
  refunds(range: SpendRange = '12m'): SpendRefund[] {
    return this.rows({ range }).filter((r) => r.refund).map((row) => {
      const before = this.rows({ merchant: row.merchantKey }).filter((r) => r.cents > 0 && r.date <= row.date && daysBetween(r.date, row.date) <= 180);
      const purchase = before.find((r) => r.cents === -row.cents) ?? before.filter((r) => r.cents > -row.cents).sort((a, b) => a.cents - b.cents)[0] ?? null;
      return { row, amount: -row.out, matched: row.reason === 'card_refund_matched', purchase, node: row.node };
    });
  }

  // ---------- decomposition, income, runway

  /** Home + everyday + card bills (core), big single items and lump sums, by month. Adds up to spending exactly. */
  parts(range: SpendRange = '12m'): SpendParts {
    const { start, end } = this.range(range);
    return this.memo(`parts|${start}|${end}`, () => {
      const xs = this.rows({ range: { start, end } });
      const blank = () => ({ home: 0, everyday: 0, cards: 0, big: 0, lump: 0 });
      const by = new Map<string, Record<SpendPart, number>>(), tot = blank(), counts = blank();
      for (const r of xs) { const p = r.part!; let m = by.get(r.month); if (!m) by.set(r.month, (m = blank())); m[p] += r.cents; tot[p] += r.cents; counts[p]++; }
      const fin = (m: Record<SpendPart, number>) => { const core = m.home + m.everyday + m.cards; return { home: toMoney(m.home), everyday: toMoney(m.everyday), cards: toMoney(m.cards), big: toMoney(m.big), lump: toMoney(m.lump), core: toMoney(core), total: toMoney(core + m.big + m.lump) }; };
      const months = [...by].sort((a, b) => (a[0] < b[0] ? -1 : 1)).map(([month, m]) => ({ month, ...fin(m) }));
      return { months, totals: fin(tot), counts, coreMedian: round2(median(months.map((m) => m.core))), oneOffs: xs.filter((r) => r.oneOff).sort((a, b) => b.cents - a.cents) };
    });
  }

  /** Income against spending, oldest first. Own wires are moved money, as in the API: shown beside, never inside. */
  incomeMonths(range: SpendRange = '12m'): IncomeMonth[] {
    const { start, end } = this.range(range);
    return this.memo(`inc|${start}|${end}`, () => this.months().filter((m) => m.end >= start && m.start <= end).map((m): IncomeMonth => {
      const xs = this.index().byMonth.get(m.month) ?? [];
      const kind: Record<IncomeKind, number> = { pay: 0, retirement: 0, benefits: 0, other: 0 };
      let offIn = 0, offOut = 0, own = 0;
      const oneOffs: SpendRow[] = [];
      for (const r of xs) {
        const k = incomeKind(r);
        if (k) kind[k] += toCents(r.net);
        if (r.oneOff) { oneOffs.push(r); if (r.spend) offOut += r.cents; else offIn += toCents(r.net); }
        if (r.reason === 'from_own_brokerage') own += toCents(r.amount);
      }
      oneOffs.sort((a, b) => Math.abs(b.amount) - Math.abs(a.amount));
      return { month: m.month, status: m.status, income: m.income, investment: m.investment, spending: m.spending, net: m.net, pay: toMoney(kind.pay), retirement: toMoney(kind.retirement), benefits: toMoney(kind.benefits), other: toMoney(kind.other), cashNet: toMoney(toCents(m.net) - kind.retirement), unclassified: m.unclassified, netHigh: m.netHigh, core: toMoney(toCents(m.spending) - offOut), oneOffSpending: toMoney(offOut), oneOffIncome: toMoney(offIn), oneOffs, fromInvestments: toMoney(own), missing: m.missing };
    }));
  }

  /** Paydays, newest first: the deposits to a brokerage and to a bank and the 401(k) contribution of one payday merged (within 5 days). */
  paychecks(range: SpendRange = '12m'): Paycheck[] {
    const { start, end } = this.range(range);
    return this.memo(`pay|${start}|${end}`, () => {
      const xs = this.inRange({ start, end: end < '9999' ? addDays(end, 5) : end }).filter((r) => { const k = incomeKind(r); return k === 'pay' || k === 'retirement'; });
      const anchors = xs.filter((r) => incomeKind(r) === 'pay' && r.date <= end && r.amount >= BIG_ITEM / 2 && !r.oneOff).sort((a, b) => a.date.localeCompare(b.date) || b.amount - a.amount);
      const merged: Paycheck[] = [];
      for (const a of anchors) { const twin = merged.find((p) => (p.employer === a.merchant || p.parts.every((q) => q.source !== a.source)) && Math.abs(daysBetween(p.date, a.date)) <= (p.parts.some((q) => q.account === a.account) ? 1 : 5)); if (twin) twin.parts.push(a); else merged.push({ date: a.date, total: 0, cash: 0, retirement: 0, employer: a.merchant, parts: [a] }); }
      for (const r of xs) {
        if (anchors.includes(r) || r.oneOff) continue;
        const best = merged.map((p) => ({ p, d: Math.abs(daysBetween(p.date, r.date)) })).filter((x) => x.d <= 5 && !x.p.parts.some((q) => q.account === r.account)).sort((x, y) => x.d - y.d)[0];
        best?.p.parts.push(r);
      }
      return merged.reverse().map((p) => { const c = (f: (r: SpendRow) => boolean) => p.parts.filter(f).reduce((s, r) => s + toCents(r.amount), 0); const ret = c((r) => incomeKind(r) === 'retirement'), all = c(() => true); return { ...p, total: toMoney(all), cash: toMoney(all - ret), retirement: toMoney(ret) }; });
    });
  }

  /** Burn and runway: mean of the last n full months against the API's liquid assets. Follows edits. */
  burn(lookback = 6): SpendBurn {
    return this.memo(`burn|${lookback}`, () => {
      const { start, end } = this.range(`${lookback}m`);
      const st: any = this.server.peek(burnKey(lookback)) ?? this.server.peek(burnKey(6));
      const history: SpendBurn['history'] = [];
      for (let m = monthKey(start); m <= monthKey(end); m = monthKey(addMonths(m + '-01', 1))) history.push({ month: m, total: this.totals(m).spending });
      const monthly = round2(history.reduce((s, h) => s + h.total, 0) / Math.max(1, history.length));
      const liquid = liquidAssets(this.server).total;
      return { lookback, start, end, history, monthly, liquid, months: monthly > 0 ? Math.round((liquid / monthly) * 10) / 10 : null, asApi: st?.lookback_months === lookback && Math.abs((st?.monthly_burn ?? NaN) - monthly) < 0.015 && Math.abs(st.liquid_assets - liquid) < 0.011 };
    });
  }
  /** Runway on the core median (no one-offs) of the last n full months. Derived here, not an API figure. */
  coreBurn(lookback = 12): SpendBurn {
    const b = this.burn(lookback), p = this.parts({ start: b.start, end: b.end });
    return { ...b, history: p.months.map((m) => ({ month: m.month, total: m.core })), monthly: p.coreMedian, months: p.coreMedian > 0 ? Math.round((b.liquid / p.coreMedian) * 10) / 10 : null, asApi: false };
  }

  // ---------- rhythm and strips

  /** Card and bank spending by weekday, day of month and date (Fidelity bills and before-feed rows left out). */
  rhythm(range: SpendRange = '12m'): SpendRhythm {
    const { start, end } = this.range(range);
    return this.memo(`rhythm|${start}|${end}`, () => {
      const xs = this.rows({ range: { start, end } }).filter((r) => r.source === 'simplefin' && !r.prefeed);
      const from = start > '1' ? start : xs[xs.length - 1]?.date ?? this.today, to = end < '9' ? (end < this.today ? end : this.today) : this.today;
      const by = new Map<string, { c: number; n: number; charges: number; capped: number }>();
      for (const r of xs) { const e = by.get(r.date) ?? { c: 0, n: 0, charges: 0, capped: 0 }; e.c += r.cents; e.n++; if (r.cents > 0) e.charges++; e.capped += Math.max(-25000, Math.min(25000, r.cents)); by.set(r.date, e); }
      const byDate: SpendRhythm['byDate'] = [], wd = Array.from({ length: 7 }, () => ({ days: 0, rows: 0, c: 0, capped: 0 })), md = Array.from({ length: 31 }, (_, i) => ({ day: i + 1, rows: 0, total: 0 }));
      for (let d = from; d <= to; d = addDays(d, 1)) {
        const e = by.get(d), w = wd[(toDate(d).getUTCDay() + 6) % 7]!, k = md[Number(d.slice(8)) - 1]!;
        w.days++; if (e) { w.rows += e.n; w.c += e.c; w.capped += e.capped; k.rows += e.n; k.total += e.c; }
        byDate.push({ date: d, total: toMoney(e?.c ?? 0), count: e?.n ?? 0 });
      }
      const totals = byDate.map((d) => d.total), LABEL = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
      return { days: byDate.length, daysWithCharge: [...by.values()].filter((e) => e.charges > 0).length, medianDay: round2(median(totals)), meanDay: byDate.length ? round2(sumCents(xs) / 100 / byDate.length) : 0, weekdays: wd.map((w, i) => ({ weekday: i, label: LABEL[i]!, rows: w.rows, perDay: w.days ? w.rows / w.days : 0, mean: w.days ? round2(w.c / 100 / w.days) : 0, typical: w.days ? round2(w.capped / 100 / w.days) : 0 })), monthDays: md.map((m) => ({ ...m, total: toMoney(m.total) })), byDate };
    });
  }

  /** One tick per spending row of a range, oldest first, log height on one shared scale. */
  strip(range: SpendRange, q: Omit<SpendQuery, 'range' | 'sort' | 'limit'> = {}): SpendTick[] {
    const { start, end } = this.range(range);
    return this.memo(`strip|${start}|${end}|${JSON.stringify(q)}`, () => {
      const xs = this.rows({ ...q, range: { start, end } }).reverse();
      if (!xs.length) return [];
      const from = start > '1' ? start : xs[0]!.date, span = daysBetween(from, end < '9' ? end : xs[xs.length - 1]!.date) + 1;
      const perDay = new Map<string, number>(), seen = new Map<string, number>();
      for (const r of xs) perDay.set(r.date, (perDay.get(r.date) ?? 0) + 1);
      return xs.map((r): SpendTick => {
        const i = seen.get(r.date) ?? 0; seen.set(r.date, i + 1);
        return { key: r.key, date: r.date, x: (daysBetween(from, r.date) + (i + 0.5) / perDay.get(r.date)!) / span, h: logHeight(r.out), out: r.out, node: r.node, part: r.part, oneOff: r.oneOff, refund: r.refund, uncategorized: r.uncategorized };
      });
    });
  }
}

const INSTANCES = new WeakMap<FinanceServer, Spending>();
/** The one Spending index of a server. */
export function spending(server: FinanceServer): Spending {
  let s = INSTANCES.get(server);
  if (!s) INSTANCES.set(server, (s = new Spending(server)));
  return s;
}
