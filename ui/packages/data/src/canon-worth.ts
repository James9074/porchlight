/**
 * What everything is worth, built from the bottom: each holding once, at one price, then added up. Nothing here reads
 * /accounts totals, position prices as values or any other figure that is not at one live price.
 *
 * Two lenses on the same parts:
 *   everything  net worth: accounts at live prices + home, cars − mortgage − card balances
 *   spendable   what the API calls liquid: Brokerage cash + bank + index funds in Brokerage less a 25% haircut.
 *               Card balances and the mortgage are not subtracted from it.
 *
 * Guarantees (canon.test.ts): for every node and lens, the children add up to the parent to the cent. Card balances and the
 * mortgage are negative children with `subtract: true`. A day change is null only where no price exists yet; a parent's day
 * change is the API's own total, so it can differ from its known children by the pending fund's placeholder (a cent).
 */
import { accountName, symbolName, type AccountKey, type AccountKind, type AccountName } from './names';
import type { FinanceServer } from './server';
import type * as T from './types';
import { burnKey, K } from './keys';
import { HAIRCUT_PCT, LIQUID_TYPES } from './config';
import { accountRows, api, etDay, fidAccounts, fidelityThrough, intradayOf, manualAssets, once, quoteOf, round, sfAccounts, sumOf } from './canon-base';
import { feedOf, priceDate, pricePending } from './canon-fresh';
import { marketDay } from './market';
import { distinctKeys } from './unique';

export type WorthLens = 'everything' | 'spendable';
export type WorthKind = 'cash' | 'funds' | 'home' | 'cars' | '529' | 'other' | 'cards';
export type WorthGroup = 'brokerage' | 'retirement' | '529' | 'bank' | 'home' | 'cars' | 'other' | 'cards';
export interface WorthNode {
  /** Unique path: "funds/fid:3/VTI". */
  key: string;
  label: string; short: string; sub: string;
  level: 'root' | 'kind' | 'account' | 'holding';
  /** Composition bucket, for color. Null on the root. */
  kind: WorthKind | null;
  accountKey: AccountKey | null; symbol: string | null;
  value: number; spendable: number;
  /** Today's move per lens. Null: no price today (a fund before its NAV, the 529, anything not priced daily). */
  dayChange: number | null; dayChangeSpendable: number | null;
  /** Some part has yet to publish a price today. */
  dayPending: boolean;
  /** Day the figure is from. For a parent, the day of its largest part. Null when nobody knows (a mortgage balance typed in by hand). */
  asOf: string | null;
  /** This part, or one inside it, is too old to trust. */
  stale: boolean;
  /** Fraction (0–1) of the absolute dollars inside that are stale. */
  staleShare: number;
  /** The figure is an estimate. */
  estimate: boolean;
  /** Counts against the total: card balances, mortgage. */
  subtract: boolean;
  units: number | null; price: number | null;
  children: WorthNode[];
}
/** Value of a node under a lens. */
export const lensValue = (n: WorthNode, l: WorthLens): number => (l === 'everything' ? n.value : n.spendable);
/** Today's move of a node under a lens, or null. */
export const lensDay = (n: WorthNode, l: WorthLens): number | null => (l === 'everything' ? n.dayChange : n.dayChangeSpendable);

type Day = { day: number | null; daySpendable: number | null; /** Counted in parents even when the part itself shows nothing. */ hiddenDay: number };
interface Leaf extends Day {
  kind: WorthKind; group: WorthGroup; accountKey: AccountKey; leafKey: string; label: string; short: string; symbol: string | null;
  value: number; spendable: number; pending: boolean; asOf: string | null; stale: boolean; estimate: boolean; subtract: boolean; units: number | null; price: number | null;
}
const hidden = new WeakMap<WorthNode, number>();

// ------------------------------------------------------------------ holdings

export interface Holding {
  /** "fid:3/VTI" */
  key: string; accountKey: AccountKey; account: AccountName; symbol: string; label: string;
  units: number; price: number; value: number;
  /** What was paid. Null when it cannot be known. */
  cost: number | null;
  /** Cost was rebuilt from activities because the feed reports 0. */
  costDerived: boolean;
  /** value − cost; null when cost is unknown. Cash has none. */
  gain: number | null; gainPct: number | null;
  day: number | null; dayPct: number | null; pending: boolean;
  /** Price and move are estimated (priceEstimated). */
  estimated: boolean;
  priceAsOf: string | null; cash: boolean;
  /** Units × today's price change including a pending fund's placeholder. Only for adding up. */
  rawDay: number;
}

/** One price per symbol: the live session price, else the last one on file. */
export function livePrice(s: FinanceServer, symbol: string, fallback: number): number {
  const i = intradayOf(s)?.by_symbol.find((x) => x.symbol === symbol);
  // a fund estimated by its ETF: the API gives its last NAV as the price and the ETF's percent as the move
  if (i?.proxy_symbol) return i.price * (1 + i.change_pct / 100);
  return i?.price ?? quoteOf(s, symbol)?.price ?? fallback;
}
/** Today's price of a fund is worked out from an ETF's move until its own is published. */
export const priceEstimated = (s: FinanceServer, symbol: string): boolean => !!intradayOf(s)?.by_symbol.find((x) => x.symbol === symbol)?.proxy_symbol;
/** Today's value of a Fidelity account: the API's live value, which is all of it, else its last daily row. */
export function fidelityAccountValue(s: FinanceServer, id: number): number {
  const a = intradayOf(s)?.by_account.find((x) => x.account_id === id);
  return a ? a.live_value : accountRows(s, id).at(-1)?.total ?? fidAccounts(s).find((x) => x.id === id)?.total ?? 0;
}
/** Cost of a position the feed reports as 0: every contribution that bought it, if their units (plus reinvested dividends) are all of it. */
function derivedCost(s: FinanceServer, accountId: number, symbol: string, units: number): number | null {
  const rows = s.activities.filter((a) => a.account_id === accountId && symbolName(a.symbol).symbol === symbol);
  const got = rows.reduce((n, a) => n + (a.units ?? 0), 0);
  if (!rows.length || Math.abs(got - units) > 0.01) return null;
  return sumOf(rows.filter((a) => a.category === 'contribution'), (a) => a.amount ?? 0);
}

/** A price of an earlier session than the latest one on screen. */
const behindDay = (s: FinanceServer, session: string | null | undefined): boolean => { const d = marketDay(s); return !!session && !!d && session < d; };

/** Lots of one symbol in one account (cash and margin) are one position. */
function positionsOf(a: T.Account): T.Account['positions'] {
  const by = new Map<string, T.Account['positions']>();
  for (const p of a.positions) { const k = (p.symbol ?? '') + (p.cash_equivalent ? '|cash' : ''), g = by.get(k); if (g) g.push(p); else by.set(k, [p]); }
  return [...by.values()].map((g) => {
    if (g.length === 1) return g[0]!;
    const units = g.reduce((n, p) => n + p.units, 0);
    return { ...g[0]!, units, value: sumOf(g, (p) => p.value), avg_cost: units && g.every((p) => p.avg_cost) ? g.reduce((n, p) => n + p.units * p.avg_cost, 0) / units : 0 };
  });
}
/** Every Fidelity position, once, at the live price. Values add up to each account's value. */
export function holdings(s: FinanceServer): Holding[] {
  return once(s, 'holdings', () => fidAccounts(s).flatMap((a) => {
    const accountKey = `fid:${a.id}`, account = accountName(s, accountKey), total = fidelityAccountValue(s, a.id);
    const out = positionsOf(a).map((p): Holding => {
      const symbol = p.symbol ?? '', cash = p.cash_equivalent, price = cash ? p.price : livePrice(s, symbol, p.price), value = round(p.units * price), estimated = !cash && priceEstimated(s, symbol);
      // a price of an earlier session than the others: its move is not of this day
      const i = intradayOf(s)?.by_symbol.find((x) => x.symbol === symbol), behind = !!i && behindDay(s, intradayOf(s)?.session_date), pending = behind || pricePending(s, symbol);
      const rawDay = behind ? 0 : i && estimated ? round(p.units * (price - i.price)) : i && i.previous_close !== null ? round(p.units * (i.price - i.previous_close)) : 0;
      const day = cash ? 0 : !i || pending ? null : rawDay;
      const costDerived = !cash && !p.avg_cost, cost = cash ? value : p.avg_cost ? round(p.units * p.avg_cost) : derivedCost(s, a.id, symbol, p.units);
      const gain = cash ? 0 : cost === null ? null : round(value - cost);
      return { key: `${accountKey}/${symbol || 'other'}`, accountKey, account, symbol, label: symbolName(symbol).short, units: p.units, price, value, cost, costDerived, gain, gainPct: gain === null || !cost ? null : (gain / cost) * 100, day, dayPct: day === null || cash ? null : (day / (value - day)) * 100, pending, estimated, priceAsOf: priceDate(s, symbol), cash, rawDay };
    });
    // float dust between units × price and the account's own total goes to the largest position; anything bigger is shown as its own line
    const rest = round(total - sumOf(out, (h) => h.value));
    if (rest && out.length && Math.abs(rest) <= 0.05) { const big = out.reduce((x, y) => (Math.abs(y.value) > Math.abs(x.value) ? y : x)); big.value = round(big.value + rest); }
    else if (rest) out.push({ key: `${accountKey}/other`, accountKey, account, symbol: '', label: 'Not itemized', units: rest, price: 1, value: rest, cost: null, costDerived: false, gain: null, gainPct: null, day: null, dayPct: null, pending: false, estimated: false, priceAsOf: fidelityThrough(s), cash: false, rawDay: 0 });
    return distinctKeys(out);
  }));
}
export interface SymbolHolding { symbol: string; label: string; full: string; units: number; unitWord: string; price: number; value: number; gain: number | null; gainPct: number | null; day: number | null; dayPct: number | null; pending: boolean; asOf: string | null; /** Price and move are estimated. */ estimated: boolean; places: Holding[] }
/** Holdings added up by symbol, largest first. */
export function holdingsBySymbol(s: FinanceServer): SymbolHolding[] {
  return once(s, 'holdingsBySymbol', () => {
    const m = new Map<string, Holding[]>();
    for (const h of holdings(s)) m.set(h.symbol, [...(m.get(h.symbol) ?? []), h]);
    return [...m].map(([symbol, places]): SymbolHolding => {
      const n = symbolName(symbol), value = sumOf(places, (h) => h.value), known = places.every((h) => h.gain !== null), gain = known ? sumOf(places, (h) => h.gain!) : null, cost = known ? sumOf(places, (h) => h.cost!) : 0;
      const dayKnown = places.every((h) => h.day !== null), day = dayKnown ? sumOf(places, (h) => h.day!) : null;
      return { symbol, label: n.short, full: n.full, units: places.reduce((a, h) => a + h.units, 0), unitWord: n.unit, price: places[0]!.price, value, gain, gainPct: gain !== null && cost ? (gain / cost) * 100 : null, day, dayPct: day !== null && !places[0]!.cash ? (day / (value - day)) * 100 : null, pending: places.some((h) => h.pending), asOf: places[0]!.priceAsOf, estimated: places.some((h) => h.estimated), places };
    }).sort((a, b) => b.value - a.value);
  });
}

export interface UnrealizedGain { total: number; /** Positions with a known gain, cash left out. */ known: Holding[]; /** Positions whose cost nobody knows: not in the total. */ unknown: Holding[] }
/** Honest unrealized gain at live prices. The API's own total counts the 401(k) as if it cost nothing. */
export function unrealizedGain(s: FinanceServer): UnrealizedGain {
  const xs = holdings(s).filter((h) => !h.cash);
  const known = xs.filter((h) => h.gain !== null);
  return { total: sumOf(known, (h) => h.gain!), known, unknown: xs.filter((h) => h.gain === null) };
}

// ------------------------------------------------------------------ leaves

const FUND_GROUP: Partial<Record<AccountKind, WorthGroup>> = { brokerage: 'brokerage', roth: 'retirement', '401k': 'retirement', ira: 'retirement', 'old-plan': 'retirement', '529': '529' };
const noDay: Day = { day: null, daySpendable: null, hiddenDay: 0 };

function leaves(s: FinanceServer): Leaf[] {
  const out: Leaf[] = [], haircut = 1 - (api<T.Burn>(s, burnKey(6))?.breakdown.haircut_pct ?? HAIRCUT_PCT) / 100;
  const raw = new Map(fidAccounts(s).map((a) => [`fid:${a.id}`, a]));
  for (const h of holdings(s)) {
    const group = FUND_GROUP[h.account.kind] ?? 'other', taxable = LIQUID_TYPES.has(raw.get(h.accountKey)!.type ?? '');
    const kind: WorthKind = group === '529' ? '529' : h.cash ? 'cash' : group === 'other' ? 'other' : 'funds';
    // the API's liquid figure prices funds at the last close it has on file
    const filed = positionsOf(raw.get(h.accountKey)!).find((p) => p.symbol === h.symbol && p.cash_equivalent === h.cash);
    const spendable = !taxable ? 0 : h.cash ? h.value : filed && (filed.category === 'equity' || filed.category === 'bond') ? round(filed.units * filed.price * haircut) : 0;
    out.push({ kind, group, accountKey: h.accountKey, leafKey: h.key.slice(h.accountKey.length + 1), label: h.label, short: symbolName(h.symbol).showTicker ? h.symbol : h.label, symbol: h.symbol || null, value: h.value, spendable, day: h.day, daySpendable: taxable ? h.day : null, hiddenDay: h.pending ? h.rawDay : 0, pending: h.pending, asOf: h.priceAsOf, stale: feedOf(s, h.accountKey)?.state === 'broken', estimate: h.estimated, subtract: false, units: h.units, price: h.price });
  }
  for (const a of sfAccounts(s)) {
    const key = `sf:${a.id}`, card = a.kind === 'credit_card', n = accountName(s, key), f = feedOf(s, key), v = round(a.balance);
    out.push({ kind: card ? 'cards' : 'cash', group: card ? 'cards' : 'bank', accountKey: key, leafKey: 'balance', label: card ? 'Balance' : n.full, short: 'Balance', symbol: null, value: v, spendable: card ? 0 : v, ...noDay, pending: false, asOf: f?.lastData ?? (a.balance_date ? etDay(a.balance_date) : null), stale: f?.state === 'broken', estimate: false, subtract: card, units: null, price: null });
  }
  for (const a of manualAssets(s)) {
    const key = `asset:${a.id}`, kind: WorthKind = a.type === 'home' ? 'home' : a.type === 'car' ? 'cars' : 'other', f = feedOf(s, key);
    const base = { kind, group: kind as WorthGroup, accountKey: key, symbol: null, spendable: 0, ...noDay, pending: false, estimate: false, units: null, price: null };
    out.push({ ...base, leafKey: 'value', label: 'Value', short: 'Value', value: round(a.value), asOf: a.as_of, stale: f?.state !== 'ok' && f !== undefined, subtract: false });
    if (a.mortgage_balance) out.push({ ...base, leafKey: 'mortgage', label: a.type === 'home' ? 'Mortgage' : 'Loan', short: a.type === 'home' ? 'Mortgage' : 'Loan', value: round(-a.mortgage_balance), asOf: null, stale: false, subtract: true });
  }
  return out;
}

// ------------------------------------------------------------------ tree

const KINDS: readonly (readonly [WorthKind, string, string])[] = [['cash', 'Cash', 'Cash'], ['funds', 'Index funds', 'Funds'], ['home', 'Home', 'Home'], ['cars', 'Cars', 'Cars'], ['529', 'College 529', '529'], ['other', 'Other', 'Other'], ['cards', 'Card balances', 'Cards']];
const GROUPS: readonly (readonly [WorthGroup, string, string])[] = [['brokerage', 'Brokerage', 'Brokerage'], ['retirement', 'Retirement', 'Retirement'], ['529', 'College 529', '529'], ['bank', 'Cash', 'Cash'], ['home', 'Home', 'Home'], ['cars', 'Cars', 'Cars'], ['other', 'Other', 'Other'], ['cards', 'Card balances', 'Cards']];
const KIND_LABEL = new Map<string, readonly [string, string]>([...GROUPS, ...KINDS].map(([k, l, sh]) => [k, [l, sh]]));
/** Label of a composition bucket. */
export const worthKindName = (k: WorthKind | WorthGroup): string => KIND_LABEL.get(k)?.[0] ?? k;
const ACCOUNT_ORDER: AccountKind[] = ['brokerage', '401k', 'roth', 'ira', 'old-plan', '529', 'checking', 'bank-other', 'home', 'car', 'collectible', 'private', 'other', 'card'];

const sumKnown = (xs: readonly WorthNode[], f: (n: WorthNode) => number | null): number | null => { const k = xs.filter((n) => f(n) !== null); return k.length ? sumOf(k, (n) => f(n)!) : null; };
function parent(base: Pick<WorthNode, 'key' | 'label' | 'short' | 'sub' | 'level' | 'kind' | 'accountKey' | 'symbol'>, children: WorthNode[]): WorthNode {
  const big = children.reduce<WorthNode | null>((x, n) => (!x || Math.abs(n.value) > Math.abs(x.value) ? n : x), null);
  const abs = children.reduce((a, n) => a + Math.abs(n.value), 0);
  const extra = sumOf(children, (n) => hidden.get(n) ?? 0);
  const plus = (v: number | null) => (v === null ? null : round(v + extra));
  const day = sumKnown(children, (n) => n.dayChange);
  const n: WorthNode = {
    ...base, value: sumOf(children, (c) => c.value), spendable: sumOf(children, (c) => c.spendable),
    // a pending fund's placeholder is inside the API's total: it surfaces at the first parent that shows a move
    dayChange: plus(day), dayChangeSpendable: sumKnown(children, (c) => c.dayChangeSpendable),
    dayPending: children.some((c) => c.dayPending), asOf: big?.asOf ?? null, stale: children.some((c) => c.stale), staleShare: abs ? children.reduce((a, c) => a + Math.abs(c.value) * c.staleShare, 0) / abs : 0,
    estimate: children.some((c) => c.estimate), subtract: children.length > 0 && children.every((c) => c.subtract), units: null, price: null, children,
  };
  if (day === null && extra) hidden.set(n, extra);
  return n;
}
const leafNode = (path: string, l: Leaf): WorthNode => {
  const n: WorthNode = { key: `${path}/${l.leafKey}`, label: l.label, short: l.short, sub: '', level: 'holding', kind: l.kind, accountKey: l.accountKey, symbol: l.symbol, value: l.value, spendable: l.spendable, dayChange: l.day, dayChangeSpendable: l.daySpendable, dayPending: l.pending, asOf: l.asOf, stale: l.stale, staleShare: l.stale ? 1 : 0, estimate: l.estimate, subtract: l.subtract, units: l.units, price: l.price, children: [] };
  if (l.hiddenDay) hidden.set(n, l.hiddenDay);
  return n;
};

/**
 * The composition tree: kinds → accounts → holdings (home: value and mortgage).
 * `by: 'account'` groups by where it sits instead: Brokerage, Retirement, 529, Cash, Home, Cars, Card balances.
 * Order is fixed: nothing moves when a price ticks or the lens changes. Empty kinds are left out.
 */
export function worthTree(s: FinanceServer, by: 'kind' | 'account' = 'kind'): WorthNode {
  return once(s, 'worth ' + by, () => {
    const ls = leaves(s), top: WorthNode[] = [];
    for (const [key, label, short] of by === 'kind' ? KINDS : GROUPS) {
      const mine = ls.filter((l) => (by === 'kind' ? l.kind : l.group) === key);
      if (!mine.length) continue;
      const byAcct = new Map<AccountKey, Leaf[]>();
      for (const l of mine) byAcct.set(l.accountKey, [...(byAcct.get(l.accountKey) ?? []), l]);
      const accts = [...byAcct].map(([accountKey, xs]) => {
        const n = accountName(s, accountKey), path = `${key}/${accountKey}`;
        return { n, node: parent({ key: path, label: n.full, short: n.short, sub: n.sub, level: 'account', kind: xs[0]!.kind, accountKey, symbol: null }, xs.map((l) => leafNode(path, l))) };
      }).sort((a, b) => ACCOUNT_ORDER.indexOf(a.n.kind) - ACCOUNT_ORDER.indexOf(b.n.kind) || (key === 'cards' || key === 'cars' || key === 'other' ? Math.abs(b.node.value) - Math.abs(a.node.value) : 0)).map((x) => x.node);
      top.push(parent({ key, label, short, sub: '', level: 'kind', kind: mine[0]!.kind, accountKey: null, symbol: null }, accts));
    }
    const root = parent({ key: 'worth', label: 'Net worth', short: 'Net worth', sub: '', level: 'root', kind: null, accountKey: null, symbol: null }, top);
    root.asOf = s.today;
    return root;
  });
}
/** A node anywhere in the tree, by key. */
export function worthNode(root: WorthNode, key: string): WorthNode | undefined {
  if (root.key === key) return root;
  for (const c of root.children) { const n = worthNode(c, key); if (n) return n; }
  return undefined;
}
/** Every node, parents before children. */
export const worthNodes = (root: WorthNode): WorthNode[] => [root, ...root.children.flatMap(worthNodes)];

// ------------------------------------------------------------------ accounts

export interface AccountRow { key: AccountKey; name: AccountName; group: WorthGroup; value: number; spendable: number; day: number | null; dayPending: boolean; asOf: string | null; stale: boolean; parts: WorthNode[] }
/** Everything owned and owed, one row each, at today's value, in a fixed order. Balances of cards are negative. */
export function accountList(s: FinanceServer): AccountRow[] {
  return once(s, 'accountList', () => worthTree(s, 'account').children.flatMap((g) => g.children.map((a): AccountRow => ({ key: a.accountKey!, name: accountName(s, a.accountKey!), group: g.key as WorthGroup, value: a.value, spendable: a.spendable, day: a.dayChange, dayPending: a.dayPending, asOf: a.asOf, stale: a.stale, parts: a.children }))));
}
/** Today's value of one account by key ("fid:3", "sf:1", "asset:1"); null when it does not count (archived, unknown). */
export const accountValue = (s: FinanceServer, key: AccountKey): number | null => accountList(s).find((a) => a.key === key)?.value ?? null;

// ------------------------------------------------------------------ today

export interface DayPart { key: string; label: string; /** Null while there is no price for today. */ value: number | null; /** Move of the price, percent. */ pct: number | null; pending: boolean; asOf: string | null; accountKey: AccountKey | null; symbol: string | null; /** For a pending fund: its move at the last close, which is already inside the totals. */ lastClose: { value: number; pct: number | null; date: string | null } | null }
export interface DayChange { lens: WorthLens; value: number | null; /** Percent of the same lens before today's move. Null for spendable: the move is before its haircut. */ pct: number | null; base: number | null; parts: DayPart[]; /** The session the move is of (marketDay). */ asOf: string | null; /** It is today's. */ live: boolean }
/** Today's move under a lens, and what made it. 401(k) and 529 are null: their price is not out, which is not the same as zero. */
export function dayChange(s: FinanceServer, lens: WorthLens = 'everything'): DayChange {
  return once(s, 'day ' + lens, () => {
    const root = worthTree(s), value = lensDay(root, lens), total = lensValue(root, lens), base = value === null ? null : round(total - value);
    const closes = api<T.AccountChange[]>(s, K.accountsChange) ?? [];
    const parts: DayPart[] = [], idle = new Set(holdings(s).filter((h) => h.cash).map((h) => `${h.accountKey}/${h.symbol}`));
    for (const n of worthNodes(root)) {
      const show = n.level === 'holding' && (n.kind === 'funds' || n.kind === '529') && !idle.has(`${n.accountKey}/${n.symbol}`);
      if (!show || (lens === 'spendable' && n.spendable === 0)) continue;
      const v = lensDay(n, lens);
      const c = n.dayPending && n.accountKey ? closes.find((x) => `fid:${x.account_id}` === n.accountKey) : undefined;
      parts.push({ key: n.key, label: accountName(s, n.accountKey!).short, value: v, pct: v === null ? null : n.value - v ? (v / (n.value - v)) * 100 : null, pending: n.dayPending, asOf: n.asOf, accountKey: n.accountKey, symbol: n.symbol, lastClose: c ? { value: c.change_abs, pct: c.change_pct, date: n.asOf } : null });
    }
    return { lens, value, pct: value === null || !base || lens === 'spendable' ? null : (value / base) * 100, base, parts, asOf: marketDay(s), live: marketDay(s) === s.today };
  });
}
