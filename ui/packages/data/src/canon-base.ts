/** Shared plumbing for canon*.ts: cached reads of the mock server, dates, and the two facts everything hangs on (last row, live session). */
import { etDayOf } from './format';
import { K, tickerKey } from './keys';
import type { FinanceServer } from './server';
import type * as T from './types';

/** Round to cents, never −0. */
export const round = (n: number): number => { const v = Math.round((n + Number.EPSILON * Math.sign(n)) * 100) / 100; return v === 0 ? 0 : v; };
export const sumOf = <X>(xs: readonly X[], f: (x: X) => number): number => round(xs.reduce((a, x) => a + f(x), 0));

type Box = { version: number; mode: string; m: Map<string, unknown> };
const boxes = new WeakMap<FinanceServer, Box>();
/** Computes once per server state: any mutation, undo or mode change starts over. */
export function once<X>(s: FinanceServer, key: string, fn: () => X): X {
  let b = boxes.get(s);
  if (!b || b.version !== s.version || b.mode !== s.mode) boxes.set(s, (b = { version: s.version, mode: s.mode, m: new Map() }));
  if (!b.m.has(key)) b.m.set(key, fn());
  return b.m.get(key) as X;
}

/** A stored response by key, without copying. Read only. */
export const api = <X>(s: FinanceServer, key: string): X | undefined => s.peek<X>(key);
const list = <X>(s: FinanceServer, key: string): X[] => (s.mode === 'empty' ? [] : api<X[]>(s, key) ?? []);

export const fidAccounts = (s: FinanceServer): T.Account[] => list<T.Account>(s, K.accounts).filter((a) => !a.archived);
export const manualAssets = (s: FinanceServer): T.ManualAsset[] => list<T.ManualAsset>(s, K.assets);
export const intradayOf = (s: FinanceServer): T.Intraday | undefined => (s.mode === 'empty' ? undefined : api<T.Intraday>(s, K.intraday));
export const quoteOf = (s: FinanceServer, symbol: string): T.Quote | undefined => api<T.Quote>(s, tickerKey(symbol));

/** Dead re-link copies: copy id -> id that replaced it. */
export const replacedBy = (s: FinanceServer): Map<number, number> => {
  const m = new Map<number, number>();
  for (const g of api<T.DuplicateGroup[]>(s, K.duplicates) ?? []) for (const id of g.suggested_archive) m.set(id, g.suggested_keep);
  return m;
};
/** Bank and card accounts that count, as the API says: a re-linked account once, by its live copy. */
export const sfAccounts = (s: FinanceServer): T.SfAccount[] => list<T.SfAccount>(s, K.sfAccounts).filter((a) => a.counted);

/** The last /networth row (today). */
export const lastRow = (s: FinanceServer): T.NetWorthPoint | undefined => (s.mode === 'empty' ? undefined : s.networth.at(-1));

export const rowsOf = <X = any>(s: FinanceServer, key: string): X[] => s.rowsOf<X>(key);
/** One Fidelity account's daily history. */
export const accountRows = (s: FinanceServer, id: number): { date: string; total: number }[] => rowsOf(s, 'networth_' + id);
export const sfRows = (s: FinanceServer, id: number): T.SfBalance[] => rowsOf(s, 'sfhist_' + id);

/** Calendar day in New York of a server timestamp (UTC without a zone) or epoch milliseconds. */
export const etDay = etDayOf;

/** Newest activity Fidelity has sent. Cash that arrives after this day is not in the balances yet. */
export const fidelityThrough = (s: FinanceServer): string | null => once(s, 'fidThrough', () => s.activities.reduce<string | null>((m, a) => (m === null || a.trade_date > m ? a.trade_date : m), null));

/** Runs a synchronous selector behind the server's loading/error states. */
export async function ask<X>(s: FinanceServer, fn: (s: FinanceServer) => X): Promise<X> { await s.activitiesList({ limit: 0 }); return fn(s); }
