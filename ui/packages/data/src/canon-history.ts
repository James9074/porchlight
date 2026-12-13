/**
 * How the number got here: daily series, the named steps in it, the stretches that are not real data, attribution between
 * two dates, market-only results, and one set of day stats per ticker.
 *
 * The chart line is "Financial": accounts + bank − cards. Home and cars have no history, so they are never spliced on.
 * Percent return is never computed across a rollover.
 */
import { addDays, addMonths, fmtDate } from './format';
import { accountName, type AccountKey } from './names';
import type { FinanceServer } from './server';
import type * as T from './types';
import { growthKey, growthWindows, historyKey, K, type GrowthWindow } from './keys';
import { accountRows, api, etDay, intradayOf, lastRow, once, quoteOf, replacedBy, round, sfAccounts, sfRows, sumOf } from './canon-base';
import { feedOf, priceDate, pricePending, sfTxRange } from './canon-fresh';
import { fidelityAccountValue, livePrice, worthTree } from './canon-worth';
import { dayFigures, extended, isFund, market, MARKET_CODE, marketDay, regularBars, sessionBefore, sessionLine, type Extended, type SessionLine } from './market';
import { byTime } from './unique';

// ------------------------------------------------------------------ daily series

export interface WorthPoint {
  date: string;
  /** Accounts, bank and cards; no home or cars. */
  financial: number;
  retirement: number; brokerage: number; c529: number;
  /** Null before the first bank or card feed. */
  bank: number | null; cards: number | null;
  /** Retirement money of accounts that are gone (an old plan, carried at one value until it was rolled over): no return inside it. */
  oldPlan: number;
  /** Cash in Fidelity and the bank, without the old plan the API files there. */
  cash: number;
  funds: number;
  /** Last point only: today, with live prices and any edit made here. */
  live: boolean;
}

/** An account on each of the days, carried on from its last row as the API does, from its first on. */
const daily = (rows: { date: string; total: number }[], dates: readonly string[]) => ffill(rows.map((r) => ({ date: r.date, balance: r.total })), dates);
const RETIREMENT = new Set(['roth_ira', 'traditional_401k', 'traditional_ira', 'employer_plan']);
/** Archived Fidelity accounts that still hold money: the API's rows count them, today's total does not. */
const archivedHeld = (s: FinanceServer): T.Account[] => (api<T.Account[]>(s, K.accounts) ?? []).filter((a) => a.archived && (accountRows(s, a.id).at(-1)?.total ?? 0) >= 1);
/** Banks and cards the server's rows count that do not count now (archived here, not saved yet). */
const sfArchivedSince = (s: FinanceServer): T.SfAccount[] => {
  const now = new Map((api<T.SfAccount[]>(s, K.sfAccounts) ?? []).map((a) => [a.id, a.counted]));
  return (s.original<T.SfAccount[]>(K.sfAccounts) ?? []).filter((a) => a.counted && now.get(a.id) === false);
};
const ffill = (rows: { date: string; balance: number }[], dates: readonly string[]): Map<string, number> => {
  const out = new Map<string, number>(), xs = [...rows].sort((a, b) => a.date.localeCompare(b.date));
  let i = 0, last: number | null = null;
  for (const d of dates) { while (i < xs.length && xs[i]!.date <= d) last = xs[i++]!.balance; if (last !== null) out.set(d, last); }
  return out;
};
/** First day any bank or card feed has data: rows before it hold nothing for them. */
export const bankFeedStart = (s: FinanceServer): string => once(s, 'bankStart', () => [...sfTxRange(s).values()].reduce((m, x) => (x.first < m ? x.first : m), '9999-12-31'));

/**
 * One point per day. The last one is today at live prices unless `live: false`.
 * Archiving an account takes its past out too.
 */
export function worthHistory(s: FinanceServer, o: { live?: boolean } = {}): WorthPoint[] {
  const live = o.live ?? true;
  return once(s, 'history ' + live, () => {
    if (s.mode === 'empty') return [];
    const dates = s.networth.map((r) => r.date), all = api<T.Account[]>(s, K.accounts) ?? [], open = all.filter((a) => !a.archived), gone = archivedHeld(s);
    const series = (xs: readonly T.Account[]) => xs.map((a) => ({ rows: daily(accountRows(s, a.id), dates), first: accountRows(s, a.id)[0], id: a.id }));
    const is = (f: (type: string) => boolean) => (a: T.Account) => f(a.type ?? '');
    const retirement = is((t) => RETIREMENT.has(t)), c529 = is((t) => t === '529'), retOpen = series([...open, ...gone].filter(retirement)), plain = series([...open, ...gone].filter((a) => !retirement(a) && !c529(a))), gone529 = gone.some(c529) || ![...open, ...gone].some(c529);
    const goneRet = series(gone.filter(retirement)), goneAll = series(gone), gonePlain = series(gone.filter((a) => !retirement(a) && !c529(a)));
    const add = (xs: ReturnType<typeof series>, d: string) => xs.reduce((n, x) => n + (x.rows.get(d) ?? 0), 0);
    // the API carries an account's first value back to the start, unless a rollover opened it
    const rolled = new Set(s.ledger.filter((r) => r.reason === 'rollover' && r.amount > 0).map((r) => r.account_id));
    const backfill = (xs: ReturnType<typeof series>, d: string) => xs.reduce((n, x) => n + (x.first && d < x.first.date && !rolled.has(x.id) ? x.first.total : 0), 0);
    const start = bankFeedStart(s);
    const goneSf = sfArchivedSince(s), goneCards = goneSf.filter((a) => a.kind === 'credit_card').map((a) => ffill(sfRows(s, a.id), dates)), goneBanks = goneSf.filter((a) => a.kind !== 'credit_card'), bankGone = goneBanks.length > 0 && !sfAccounts(s).some((a) => a.kind !== 'credit_card'), bankRows = goneBanks.map((a) => ffill(sfRows(s, a.id), dates));
    const out = s.networth.map((r): WorthPoint => {
      const known = r.brokerage_retirement - add(retOpen, r.date) - backfill(retOpen, r.date), oldPlan = known > 1 ? round(known) : 0;
      const before = r.date < start, bankOut = bankGone ? r.simplefin_assets : bankRows.reduce((n, m) => n + (m.get(r.date) ?? 0), 0), cardsOut = goneCards.reduce((n, m) => n + (m.get(r.date) ?? 0), 0);
      const bank = before ? null : bankGone ? 0 : round(r.simplefin_assets - bankOut);
      const cards = before ? null : round(r.simplefin_liabilities - cardsOut);
      const taxable = add(plain, r.date) - add(gonePlain, r.date), held529 = gone529 ? 0 : round(r.brokerage_taxable - add(plain, r.date) - backfill(plain, r.date));
      const financial = round(r.total - add(goneAll, r.date) - backfill(goneAll, r.date) - bankOut - cardsOut);
      return { date: r.date, financial, retirement: round(r.brokerage_retirement - add(goneRet, r.date)), brokerage: round(taxable), c529: held529, bank, cards, oldPlan, cash: round(r.cash - oldPlan), funds: round(r.equity), live: false };
    });
    const last = out.at(-1);
    if (live && last) {
      const t = worthTree(s), v = (key: string) => t.children.find((c) => c.key === key)?.value ?? 0, value = (f: (a: T.Account) => boolean) => sumOf(open.filter(f), (a) => fidelityAccountValue(s, a.id));
      const property = round(v('home') + v('cars') + manualOther(s)), sf = sfAccounts(s);
      const now = { financial: round(t.value - property), cash: round(v('cash')), funds: round(v('funds')), bank: sf.length || last.bank !== null ? sumOf(sf.filter((a) => a.kind !== 'credit_card'), (a) => a.balance) : null, cards: sf.length || last.cards !== null ? v('cards') : null, retirement: value(retirement), brokerage: value((a) => !retirement(a) && !c529(a)), c529: value(c529), live: true };
      // before the day's first row is written, today is one more point
      if (last.date < s.today) out.push({ ...last, date: s.today, oldPlan: 0, ...now }); else Object.assign(last, now);
    }
    return out;
  });
}
const manualOther = (s: FinanceServer): number => sumOf(worthTree(s).children.find((c) => c.key === 'other')?.children.filter((c) => c.accountKey?.startsWith('asset:')) ?? [], (c) => c.value);

export type SegmentKind = 'no-data' | 'carried-flat' | 'in-transit' | 'interpolated';
export interface HistorySegment { /** Which line it is about. */ part: 'financial' | 'cash' | 'bank' | 'cards' | '529'; kind: SegmentKind; from: string; to: string; label: string; /** Dollars affected, signed as they distort the line. */ amount: number | null }

/** Stretches of the daily line that are not plain data: draw them hatched or dashed, never smoothed. */
export function historySegments(s: FinanceServer): HistorySegment[] {
  return once(s, 'segments', () => {
    const pts = worthHistory(s, { live: false }), out: HistorySegment[] = [];
    if (!pts.length) return out;
    // the old plan: one value for as long as it lasted
    const old = pts.filter((p) => p.oldPlan > 0);
    for (let i = 0; i < old.length;) { let j = i; while (j + 1 < old.length && old[j + 1]!.oldPlan === old[i]!.oldPlan) j++; const flat = j - i > 5; out.push({ part: 'cash', kind: flat ? 'carried-flat' : 'in-transit', from: old[i]!.date, to: old[j]!.date, label: flat ? 'Old 401(k), carried flat' : 'Rollover on its way', amount: old[i]!.oldPlan }); i = j + 1; }
    const none = bankFeedStart(s) > s.today, start = none ? addDays(s.today, 1) : bankFeedStart(s);
    out.push({ part: 'bank', kind: 'no-data', from: pts[0]!.date, to: addDays(start, -1), label: 'No bank feed', amount: null }, { part: 'cards', kind: 'no-data', from: pts[0]!.date, to: addDays(start, -1), label: 'No card feed', amount: null });
    const feeds = sfAccounts(s).map((a) => ({ a, first: sfTxRange(s).get(a.id)?.first })).filter((x) => x.first);
    for (const { a, first } of feeds) if (first! > start) out.push({ part: a.kind === 'credit_card' ? 'cards' : 'bank', kind: 'carried-flat', from: start, to: addDays(first!, -1), label: `${accountName(s, `sf:${a.id}`).short}, carried back`, amount: null });
    // money between two accounts: the line is low (or high) for a few days
    const pairs = new Map<string, T.LedgerRow[]>();
    for (const r of s.ledger) if (r.pair_id && r.type_or_category !== 'BUY' && r.type_or_category !== 'SELL') pairs.set(r.pair_id, [...(pairs.get(r.pair_id) ?? []), r]);
    for (const rs of pairs.values()) {
      if (rs.length !== 2 || Math.abs(rs[0]!.amount) < 10_000 || rs[0]!.date === rs[1]!.date) continue;
      const [a, b] = rs[0]!.date < rs[1]!.date ? [rs[0]!, rs[1]!] : [rs[1]!, rs[0]!];
      out.push({ part: 'financial', kind: 'in-transit', from: a.date, to: addDays(b.date, -1), label: a.amount < 0 ? 'Out and back' : 'Card paid, bank not debited yet', amount: a.amount });
    }
    // the 529: straight-line runs written backwards from statements
    const plan529 = (api<T.Account[]>(s, K.accounts) ?? []).find((a) => a.type === '529'), a1 = plan529 ? accountRows(s, plan529.id) : []; let runEnd: string | null = null;
    for (let i = 2, run = 0; i < a1.length; i++) { const d1 = a1[i]!.total - a1[i - 1]!.total, d0 = a1[i - 1]!.total - a1[i - 2]!.total; run = Math.abs(d1 - d0) < 0.02 ? run + 1 : 0; if (run >= 20) runEnd = a1[i]!.date; }
    if (runEnd) out.push({ part: '529', kind: 'interpolated', from: a1[0]!.date, to: runEnd, label: 'Drawn between statements', amount: null });
    return out.sort((x, y) => x.from.localeCompare(y.from));
  });
}

export interface HistoryStep {
  date: string;
  kind: 'rollover';
  label: string;
  /** Change of the Financial line that day (the whole day, not only this event). */
  delta: number;
  /** The event's own size. */
  amount: number | null;
}
/** The named jumps. They are events, not performance. */
export function historySteps(s: FinanceServer): HistoryStep[] {
  return once(s, 'steps', () => {
    const roll = s.ledger.filter((r) => r.reason === 'rollover' && r.amount < 0)[0]; if (!roll) return [];
    const pts = worthHistory(s, { live: false }), date = addDays(roll.date, 1), i = pts.findIndex((p) => p.date === date);
    return i < 1 ? [] : [{ date, kind: 'rollover' as const, label: 'Old 401(k) rolled over', delta: round(pts[i]!.financial - pts[i - 1]!.financial), amount: round(-roll.amount) }];
  });
}

// ------------------------------------------------------------------ one account

export interface AccountHistory {
  key: AccountKey;
  points: { date: string; value: number }[];
  /** First day with real data; nothing is drawn before it. */
  start: string | null;
  /** Last day with real data. Later points repeat it. */
  lastReal: string | null;
  /** The 529 has noise on weekends: one point a week, and no daily change. */
  cadence: 'day' | 'week';
  segments: HistorySegment[];
}
/** A single account's own line, from its first real day. Null for home and cars: the API keeps no history of them. */
export function accountHistory(s: FinanceServer, key: AccountKey): AccountHistory | null {
  return once(s, 'acctHistory ' + key, () => {
    const [src, n] = key.split(':'), id = Number(n);
    if (src === 'fid') {
      const rows = accountRows(s, id).filter((r) => r.total >= 1);
      if (!rows.length) return null;
      const weekly = accountName(s, key).kind === '529';
      const pts = rows.map((r) => ({ date: r.date, value: r.total }));
      const value = fidelityAccountValue(s, id), last = pts.at(-1)!;
      if (last.date === s.today) last.value = value;
      return { key, points: weekly ? pts.filter((p, i) => i === pts.length - 1 || new Date(p.date + 'T00:00:00Z').getUTCDay() === 5) : pts, start: rows[0]!.date, lastReal: last.date, cadence: weekly ? 'week' : 'day', segments: weekly ? historySegments(s).filter((x) => x.part === '529') : [] };
    }
    if (src === 'sf') {
      const a = (api<T.SfAccount[]>(s, K.sfAccounts) ?? []).find((x) => x.id === id), start = sfTxRange(s).get(id)?.first ?? null;
      if (!a || !start || replacedBy(s).has(id)) return null;
      const dates = s.networth.map((r) => r.date).filter((d) => d >= start);
      // checking: before the re-link its own history is one flat number; the net-worth row has the real balance
      const only = sfAccounts(s).filter((x) => x.kind !== 'credit_card').length === 1;
      const filled = ffill(sfRows(s, id), s.networth.map((r) => r.date));
      const pts = a.kind === 'bank' && only ? s.networth.filter((r) => r.date >= start).map((r) => ({ date: r.date, value: r.simplefin_assets })) : dates.filter((d) => filled.has(d)).map((d) => ({ date: d, value: round(filled.get(d)!) }));
      const real = feedOf(s, key)?.lastData ?? (a.balance_date ? etDay(a.balance_date) : null), segments: HistorySegment[] = [];
      if (real && real < addDays(s.today, -3)) segments.push({ part: a.kind === 'credit_card' ? 'cards' : 'bank', kind: 'carried-flat', from: addDays(real, 1), to: s.today, label: `As of ${fmtDate(real)}`, amount: a.balance });
      return { key, points: pts, start, lastReal: real, cadence: 'day', segments };
    }
    return null;
  });
}

// ------------------------------------------------------------------ attribution

export type AttributionKey = '1d' | '7d' | '30d' | '3mo' | 'ytd' | 'all';
export interface AttributionPart { key: 'retirement' | 'brokerage' | 'bank' | 'cards' | 'joined'; label: string; /** Null: no data at the start. The `joined` part then carries today's balances, so parts still add up. */ value: number | null; /** The start balance is carried back from before the feed. */ carried: boolean }
export interface Attribution {
  from: string; to: string;
  /** Change of the Financial line by daily rows (not live). */
  total: number;
  parts: AttributionPart[];
}
export interface AttributionWindow extends Attribution { key: AttributionKey; label: string }
/** What changed between the closes of two days. Parts add up to `total` (within a few cents of row rounding). */
export function attribution(s: FinanceServer, from: string, to?: string): Attribution | null {
  const pts = worthHistory(s, { live: false }), a = pts.find((p) => p.date === from), b = to ? pts.find((p) => p.date === to) : pts.at(-1);
  if (!a || !b) return null;
  const d = (x: number | null, y: number | null) => (x === null || y === null ? null : round(y - x));
  const firsts = sfAccounts(s).map((x) => ({ card: x.kind === 'credit_card', first: sfTxRange(s).get(x.id)?.first ?? '9999' }));
  const carried = (card: boolean) => firsts.some((f) => f.card === card && a.date < f.first);
  const total = round(b.financial - a.financial), joined = a.bank === null && b.bank !== null;
  return {
    from: a.date, to: b.date, total,
    parts: [
      { key: 'retirement', label: 'Retirement', value: round(b.retirement - a.retirement), carried: false },
      { key: 'brokerage', label: 'Brokerage and 529', value: round(b.brokerage + b.c529 - a.brokerage - a.c529), carried: false },
      { key: 'bank', label: 'Cash', value: d(a.bank, b.bank), carried: carried(false) },
      { key: 'cards', label: 'Cards', value: d(a.cards, b.cards), carried: carried(true) },
      ...(joined ? [{ key: 'joined' as const, label: 'Cash and cards joined', value: round(b.bank! + (b.cards ?? 0)), carried: true }] : []),
    ],
  };
}
/** The standard windows, ending at the last daily row. */
export function attributionWindows(s: FinanceServer): AttributionWindow[] {
  return once(s, 'attrWindows', () => {
    const last = lastRow(s)?.date;
    if (!last) return [];
    const ws: [AttributionKey, string, string][] = [['1d', 'Day', addDays(last, -1)], ['7d', '7 days', addDays(last, -7)], ['30d', '30 days', addDays(last, -30)], ['3mo', '3 months', addMonths(last, -3)], ['ytd', 'This year', `${Number(last.slice(0, 4)) - 1}-12-31`], ['all', 'All', s.networth[0]!.date]];
    return ws.flatMap(([key, label, from]) => { const a = attribution(s, from); return a ? [{ key, label, ...a }] : []; });
  });
}

// ------------------------------------------------------------------ market only

export interface MarketResult {
  key: string; label: string; start: string; end: string;
  /** Price change plus dividends. Money put in or taken out is not in it. */
  market: number; appreciation: number; dividends: number;
  /** Net money across Fidelity's edge (pay, transfers, autopays). Not saving. */
  contributions: number;
  startValue: number; endValue: number;
  /** Starts in or before the years the old 401(k) was carried flat, so its return is missing. Print no percent. */
  understated: boolean;
  byAccount: { accountKey: AccountKey; label: string; market: number }[] | null;
}
/** What markets did to the investment accounts, for every window the API answered (this year, 12 months, each month…). */
export function marketResults(s: FinanceServer): MarketResult[] {
  return once(s, 'market', () => {
    if (s.mode === 'empty') return [];
    const out: MarketResult[] = [], today = s.today, accounts = (api<T.Account[]>(s, K.accounts) ?? []).filter((a) => !a.archived);
    // before the year the old plan was rolled over, its part of the start value had no return recorded
    const flat = historySegments(s).find((x) => x.kind === 'carried-flat' && x.part === 'cash'), flatUntil = flat ? `${flat.to.slice(0, 4)}-01-01` : '';
    const label = (w: GrowthWindow) => (w.kind === 'ytd' ? 'This year' : w.kind === '12mo' ? '12 months' : w.kind === 'all' ? 'All' : w.kind === 'since' ? `Since ${fmtDate(w.start)}` : w.kind === 'month' ? fmtDate(w.start, 'my') : w.id);
    for (const w of growthWindows(today, s.networth[0]?.date)) {
      const g = api<T.Growth>(s, growthKey(w.start, w.end));
      if (!g) continue;
      const market = round(g.appreciation + g.dividend_income), parts: { accountKey: AccountKey; label: string; market: number }[] = [], name = (id: number) => accountName(s, `fid:${id}`).short;
      for (const a of accounts) { const x = api<T.Growth>(s, growthKey(w.start, w.end, a.id)); if (x) parts.push({ accountKey: `fid:${a.id}`, label: name(a.id), market: round(x.appreciation + x.dividend_income) }); }
      // an account without an answer of its own is what is left of the total
      if (parts.length) { const left = accounts.filter((a) => !parts.some((p) => p.accountKey === `fid:${a.id}`)); if (left.length === 1) parts.push({ accountKey: `fid:${left[0]!.id}`, label: name(left[0]!.id), market: round(market - sumOf(parts, (p) => p.market)) }); }
      out.push({ key: w.id, label: label(w), start: w.start, end: w.end, market, appreciation: g.appreciation, dividends: g.dividend_income, contributions: g.net_contributions, startValue: g.start_value, endValue: g.end_value, understated: w.start < flatUntil, byAccount: parts.length ? parts : null });
    }
    return out;
  });
}
export const marketResult = (s: FinanceServer, key: string): MarketResult | undefined => marketResults(s).find((m) => m.key === key);

// ------------------------------------------------------------------ tickers

/** How far /ticker may be from the price on screen and still be of the same moment. */
const QUOTE_NEAR = 0.01;

export type TickerRange = '1d' | '7d' | '30d' | '6m';
export interface TickerDay {
  symbol: string; price: number; previousClose: number | null; open: number | null; low: number | null; high: number | null;
  change: number | null; changePct: number | null;
  /** Not priced today yet (a fund before its NAV). */
  pending: boolean;
  /** "REGULAR", "PRE", "POST" or "CLOSED", by the clock: name it with MARKET_STATE_NAMES. REGULAR only while this price is of today's session. */
  state: string;
  /** The session `price` is of. Null while a fund has none for the day. */
  asOf: string | null;
  /** Bars of that session ending at `price` (market.ts). Draw against previousClose, not the first bar. Empty when only its end is known. */
  session: { t: number; y: number }[];
  /** The same with its hours, what came before the bell, and the one point that is left without bars. */
  line: SessionLine | null;
  /** The price before the open or after the close. Never in `price`. */
  ext: Extended | null;
}
/** One price per ticker and everything the day says about it. */
export function tickerDay(s: FinanceServer, symbol: string): TickerDay | null {
  return once(s, 'ticker ' + symbol, () => {
    const q = quoteOf(s, symbol) ?? null, pending = pricePending(s, symbol);
    // one source for price and move: the prices the accounts are worth. /ticker adds the day's range and bars while it agrees with them
    const own = intradayOf(s)?.by_symbol.find((x) => x.symbol === symbol);
    if (!own && (!q || q.price == null)) return null;
    const price = own ? livePrice(s, symbol, own.price) : q!.price!;
    const same = !!q && q.price != null && Math.abs(q.price - price) <= Math.max(0.011, Math.abs(price) * QUOTE_NEAR);
    const prev = own?.previous_close ?? (same ? q!.previous_close : null) ?? null;
    const change = pending ? null : own ? (own.proxy_symbol ? price - own.price : prev === null ? null : price - prev) : same ? q!.regular_change ?? (prev === null ? null : price - prev) : null;
    const m = market(s), asOf = priceDate(s, symbol) ?? m.day, line = asOf && !isFund(symbol) ? sessionLine(s, symbol, price, asOf) : null, dq = dayFigures(same ? q : null, asOf, price);
    return { symbol, price, previousClose: prev === null ? null : round(prev), open: dq.open, low: dq.low, high: dq.high, change, changePct: change === null ? null : own?.proxy_symbol ? own.change_pct : prev ? (change / prev) * 100 : null, pending, state: MARKET_CODE[m.phase === 'open' && asOf !== s.today ? 'closed' : m.phase], asOf: pending ? null : asOf, session: line && line.points.length > 1 ? line.points : [], line, ext: line ? extended(s, symbol, price, line.hours.day) : null };
  });
}
export interface TickerSeries { range: TickerRange; label: string; baseline: number; baselineLabel: string; change: number; changePct: number; low: number; high: number; points: { t: number; y: number }[]; /** Daily closes rather than bars. */ daily: boolean; /** A day's session: the axis is all of it. */ line: SessionLine | null }
const RANGE_LABEL: Record<TickerRange, string> = { '1d': 'Day', '7d': '7 days', '30d': '30 days', '6m': '6 months' };
/**
 * Chart ranges worth showing, each ending at the one price.
 * A fund that prices once a day has no Day range. Day is one session (market.ts): until there are bars it is a single point.
 */
export function tickerSeries(s: FinanceServer, symbol: string): TickerSeries[] {
  return once(s, 'series ' + symbol, () => {
    const day = tickerDay(s, symbol);
    if (!day) return [];
    const ranges: TickerRange[] = ['1d', '7d', '30d', '6m'];
    const through = isFund(symbol) ? day.asOf ?? null : day.asOf ?? marketDay(s);
    const make = (range: TickerRange, points: { t: number; y: number }[], baseline: number, baselineLabel: string, line: SessionLine | null): TickerSeries => { const ys = points.map((p) => p.y); return { range, label: RANGE_LABEL[range], baseline, baselineLabel, change: round(day.price - baseline), changePct: baseline ? (day.price / baseline - 1) * 100 : 0, low: Math.min(...ys), high: Math.max(...ys), points, daily: range === '6m', line }; };
    return ranges.flatMap((range): TickerSeries[] => {
      if (range === '1d') return day.line && day.previousClose !== null ? [make(range, day.line.points, day.previousClose, day.line.hours.day === s.today ? 'since previous close' : `since ${fmtDate(sessionBefore(day.line.hours.day))} close`, day.line)] : [];
      const h = api<T.TickerHistory>(s, historyKey(symbol, range)), points = regularBars(h?.points, through, day.price, range === '6m');
      return points.length < 2 ? [] : [make(range, points, points[0]!.y, `since ${fmtDate(etDay(points[0]!.t))}`, null)];
    });
  });
}
