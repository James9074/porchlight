/**
 * How old each feed is. The API's own flags describe the sync job, not the accounts (`simplefin_last_attempt_ok: true` and a
 * two-line error coexist), and an account's `last_synced` only means "we asked". Truth comes from `balance_date`, the newest
 * transaction, and the dates on prices and hand-kept values.
 */
import { addDays, daysBetween, tradingDays } from './format';
import { historyKey, K } from './keys';
import { accountName, type AccountKey } from './names';
import type { FinanceServer } from './server';
import type * as T from './types';
import { distinct } from './unique';
import { accountRows, api, etDay, fidelityThrough, fidAccounts, intradayOf, manualAssets, once, quoteOf, replacedBy, round, sfAccounts } from './canon-base';

export type FeedState = 'ok' | 'late' | 'broken';
/** Why a feed is not simply fresh. `waiting`: publishes after the close. `behind`: a session or more late. */
export type FeedCode = 'fresh' | 'waiting' | 'behind' | 'old' | 'error';
export interface Feed {
  /** "sf:1", "fid", "price:VTI", "asset:2", "yield:HYSA_BENCHMARK" */
  id: string;
  kind: 'bank' | 'card' | 'brokerage' | 'price' | 'manual' | 'reference';
  label: string;
  /** Newest real data (New York calendar day), not the last time we asked. */
  lastData: string | null;
  /** Newest transaction, for bank, card and brokerage feeds. */
  lastTx: string | null;
  /** When the sync last asked (or the value was last refreshed): UTC timestamp with Z. Says nothing about freshness. */
  checkedAt: string | null;
  ageDays: number | null;
  state: FeedState;
  code: FeedCode;
  /** What is wrong on screen while this is not ok, as short labels; `value` is the dollars that carry the old figure. */
  affects: { label: string; measureId?: string; value?: number }[];
  /** The one thing a person can do about it. */
  action: 'reconnect' | 'sync' | 'refresh' | 'edit' | null;
  accountKey: AccountKey | null;
}
export interface Freshness { feeds: Feed[]; ok: number; late: number; broken: number; worst: FeedState; /** Feeds that are not ok, worst and largest first. */ attention: Feed[] }

/** Days before a hand-kept value is late: a home is re-estimated weekly, everything else by hand. */
const MANUAL_LATE_DAYS = 45;
const BANK_LATE_DAYS = 3, BANK_BROKEN_DAYS = 14, FID_LATE_DAYS = 1, FID_BROKEN_DAYS = 5;
/** Demo "stale" mode: how many days back everything stopped. */
const STALE_DAYS = 4;

const utc = (t: string | null | undefined): string | null => (t ? (t.endsWith('Z') ? t : t + 'Z') : null);
/** Last day a daily series changed value. */
const lastChange = (rows: { date: string; total: number }[]): string | null => {
  for (let i = rows.length - 1; i > 0; i--) if (rows[i]!.total !== rows[i - 1]!.total) return rows[i]!.date;
  return rows[0]?.date ?? null;
};
/** Day of the newest NAV in a fund's price history (funds that price once a day). */
export function navDate(s: FinanceServer, symbol: string): string | null {
  for (const r of ['30d', '7d', '6m']) { const p = api<T.TickerHistory>(s, historyKey(symbol, r))?.points.at(-1); if (p) return etDay(p.t); }
  return null;
}
/** Day of a held symbol's price: today for a live quote, the NAV day for a fund, the day its value last moved for the 529. */
export function priceDate(s: FinanceServer, symbol: string): string | null {
  return once(s, 'priceDate ' + symbol, () => {
    const sym = intradayOf(s)?.by_symbol.find((x) => x.symbol === symbol), session = intradayOf(s)?.session_date ?? null;
    if (sym) return sym.open == null ? navDate(s, symbol) : session;
    if (fidAccounts(s).some((a) => a.positions.some((p) => p.symbol === symbol && p.cash_equivalent))) return fidelityThrough(s);
    const holder = fidAccounts(s).find((a) => a.positions.some((p) => p.symbol === symbol));
    return holder ? lastChange(accountRows(s, holder.id)) : null;
  });
}
/** True when a fund has not published today's price yet: its move today is unknown, not zero. */
export const pricePending = (s: FinanceServer, symbol: string): boolean => {
  const i = intradayOf(s), sym = i?.by_symbol.find((x) => x.symbol === symbol);
  return !!sym && sym.open == null && !!i?.session_date && (navDate(s, symbol) ?? '') < i.session_date;
};

/** Newest transaction per bank/card account, a dead copy's rows counted for the account that replaced it. */
export function sfTxRange(s: FinanceServer): Map<number, { first: string; last: string }> {
  return once(s, 'sfTx', () => {
    const to = replacedBy(s), m = new Map<number, { first: string; last: string }>();
    for (const t of s.tx) {
      const id = to.get(t.account_id) ?? t.account_id, d = t.posted.slice(0, 10), e = m.get(id);
      if (!e) m.set(id, { first: d, last: d }); else { if (d < e.first) e.first = d; if (d > e.last) e.last = d; }
    }
    return m;
  });
}

const order: Record<FeedState, number> = { broken: 0, late: 1, ok: 2 };

/** Every feed with its newest data, age, state and what it touches. */
export function freshness(s: FinanceServer): Freshness {
  return once(s, 'freshness', () => {
    const today = s.today, stale = s.mode === 'stale', staleDay = addDays(today, -STALE_DAYS), list: Feed[] = [];
    const stats = api<T.Stats>(s, K.stats), err = stats?.simplefin_last_error ?? '';
    const age = (d: string | null) => (d === null ? null : daysBetween(d, today));
    const cap = (d: string | null) => (stale && d !== null && d > staleDay ? staleDay : d);
    const sfChecked = utc(stale ? staleDay + 'T17:47:31' : stats?.simplefin_last_success), fidChecked = utc(stale ? staleDay + 'T06:00:21' : stats?.last_synced);

    // banks and cards
    const tx = sfTxRange(s);
    for (const a of sfAccounts(s)) {
      const key = `sf:${a.id}`, n = accountName(s, key), d = cap(a.balance_date ? etDay(a.balance_date) : null), days = age(d);
      const failing = !!a.org_name && err.includes(`Connection to ${a.org_name} may`);
      const broken = failing || (days ?? 99) > BANK_BROKEN_DAYS;
      const state: FeedState = broken ? 'broken' : days! > BANK_LATE_DAYS ? 'late' : 'ok';
      const card = a.kind === 'credit_card', value = round(Math.abs(a.balance));
      list.push({ id: key, kind: card ? 'card' : 'bank', label: n.full, lastData: d, lastTx: tx.get(a.id)?.last ?? null, checkedAt: sfChecked, ageDays: days, state, code: failing ? 'error' : state === 'ok' ? 'fresh' : 'old', affects: state === 'ok' ? [] : card ? [{ label: 'Card balances', measureId: 'cards', value }, { label: 'Spending' }] : [{ label: 'Cash', measureId: 'cash', value }, { label: 'Spending' }], action: state === 'ok' ? null : failing ? 'reconnect' : 'sync', accountKey: key });
    }
    // Fidelity: the nightly sync says whether the feed works. Its newest activity only says how far the data reaches: a week without one is a quiet week
    const conn = api<T.Connection[]>(s, K.connections)?.[0], through = cap(fidelityThrough(s));
    if (fidAccounts(s).length) {
      const rowDay = fidAccounts(s).reduce<string | null>((m, a) => { const d = accountRows(s, a.id).at(-1)?.date ?? null; return d && (!m || d > m) ? d : m; }, null);
      const read = cap(stats?.last_synced ? etDay(stats.last_synced) : rowDay), lag = age(read) ?? 99;
      const state: FeedState = conn?.disabled || lag > FID_BROKEN_DAYS ? 'broken' : lag > FID_LATE_DAYS ? 'late' : 'ok';
      list.push({ id: 'fid', kind: 'brokerage', label: conn?.brokerage_name ?? 'Fidelity', lastData: through, lastTx: through, checkedAt: fidChecked, ageDays: age(through), state, code: conn?.disabled ? 'error' : state !== 'ok' ? 'behind' : 'fresh', affects: state === 'ok' ? [] : [{ label: 'Brokerage cash', measureId: 'cash.brokerage' }, { label: 'Income' }, { label: 'Net' }], action: state === 'ok' ? null : conn?.disabled ? 'reconnect' : 'sync', accountKey: null });
    }
    // prices of what is held
    const held = new Set<string>(); for (const a of fidAccounts(s)) for (const p of a.positions) if (!p.cash_equivalent) held.add(p.symbol ?? '');
    held.delete('');
    for (const sym of held) {
      const d = priceDate(s, sym), waiting = pricePending(s, sym), traded = !!quoteOf(s, sym);
      const lag = d ? tradingDays(d, today) : 99, state: FeedState = lag > (traded ? 1 : 4) ? 'late' : 'ok';
      list.push({ id: `price:${sym}`, kind: 'price', label: traded ? sym : accountName(s, `fid:${fidAccounts(s).find((a) => a.positions.some((p) => p.symbol === sym))?.id}`).short, lastData: d, lastTx: null, checkedAt: null, ageDays: age(d), state, code: waiting ? 'waiting' : lag > 0 ? 'behind' : 'fresh', affects: waiting || state !== 'ok' ? [{ label: "Today's move" }] : [], action: null, accountKey: null });
    }
    // kept by hand
    for (const a of manualAssets(s)) {
      const key = `asset:${a.id}`, days = age(a.as_of), late = (days ?? 9999) > MANUAL_LATE_DAYS;
      list.push({ id: key, kind: 'manual', label: a.name, lastData: a.as_of, lastTx: null, checkedAt: utc(a.last_refreshed_at), ageDays: days, state: late ? 'late' : 'ok', code: late ? 'old' : 'fresh', affects: late ? [{ label: a.name, measureId: a.type === 'home' ? 'home' : a.type === 'car' ? 'cars' : 'other', value: a.value }] : [], action: late ? (a.source_url ? 'refresh' : 'edit') : null, accountKey: key });
    }
    for (const x of api<T.CashDrag>(s, K.cashDrag)?.alternatives ?? []) if (x.yield_source === 'static') {
      const d = x.yield_as_of ?? null;
      list.push({ id: `yield:${x.symbol}`, kind: 'reference', label: 'Savings rate', lastData: d, lastTx: null, checkedAt: null, ageDays: age(d), state: 'ok', code: 'fresh', affects: [], action: null, accountKey: null }); // built in: its age is shown, nobody has to act on it
    }
    const feeds = distinct(list);
    const size = (f: Feed) => Math.max(0, ...f.affects.map((x) => x.value ?? 0));
    const attention = feeds.filter((f) => f.state !== 'ok').sort((a, b) => order[a.state] - order[b.state] || size(b) - size(a));
    const n = (st: FeedState) => feeds.filter((f) => f.state === st).length;
    return { feeds, ok: n('ok'), late: n('late'), broken: n('broken'), worst: attention[0]?.state ?? 'ok', attention };
  });
}
/** Feed behind an account key, if it has its own ("sf:5", "asset:2"); Fidelity accounts share "fid". */
export const feedOf = (s: FinanceServer, key: AccountKey): Feed | undefined => freshness(s).feeds.find((f) => f.id === (key.startsWith('fid:') ? 'fid' : key));
