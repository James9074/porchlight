/** Names of the stored responses, the windows asked of /growth, and what a server holds. */
import { addDays, addMonths, monthEnd, monthStart } from './format';
import type * as T from './types';

export const K = {
  accounts: '/accounts?include_archived=true',
  accountsChange: '/accounts-change',
  sfAccounts: '/simplefin/accounts?include_archived=true',
  sfAccountsChange: '/simplefin/accounts-change',
  duplicates: '/simplefin/duplicates',
  assets: '/manual-assets',
  intraday: '/intraday',
  stats: '/stats',
  connections: '/snaptrade/connections',
  subscriptions: '/simplefin/subscriptions?include_inactive=true',
  bills: '/upcoming-bills?days=90',
  cashDrag: '/cash-drag',
  categoryRules: '/simplefin/category-rules',
  flowRules: '/flow-rules',
  projection: 'POST /projection',
  hints: '/merchant-hints',
} as const;
export const burnKey = (months: number): string => `/burn-rate?lookback_months=${months}`;
export const tickerKey = (symbol: string): string => `/ticker/${symbol}`;
export const historyKey = (symbol: string, range: string): string => `/ticker/${symbol}/history?range=${range}`;
export const growthKey = (start: string, end: string, accountId?: number): string => (accountId === undefined ? `/growth?start=${start}&end=${end}&by_year=true` : `/growth?start=${start}&end=${end}&account_id=${accountId}`);

export interface GrowthWindow { id: string; kind: 'ytd' | '12mo' | 'all' | 'since' | 'month' | 'year'; start: string; end: string }
/** Windows of /growth, all worked out from today: this year, 12 months, all, 3 and 6 months, each of the last 14 months, each earlier year. */
export function growthWindows(today: string, first: string | undefined): GrowthWindow[] {
  const out: GrowthWindow[] = [], year = +today.slice(0, 4), ms = monthStart(today);
  // the API refuses a window that does not end after it starts, or starts before the first day on file
  const add = (w: GrowthWindow) => { if (first && w.end > w.start && w.start >= first && !out.some((x) => x.start === w.start && x.end === w.end)) out.push(w); };
  for (let i = 14; i >= 1; i--) { const start = addMonths(ms, -i); add({ id: start.slice(0, 7), kind: 'month', start, end: monthEnd(start) }); }
  add({ id: 'ytd', kind: 'ytd', start: `${year}-01-01`, end: today });
  add({ id: '12mo', kind: '12mo', start: addDays(addMonths(today, -12), 1), end: today });
  if (first) add({ id: 'all', kind: 'all', start: first, end: today });
  for (const n of [3, 6]) { const start = addMonths(ms, -n); add({ id: start, kind: 'since', start, end: today }); }
  if (first) {
    for (let y = year - 1; y >= +first.slice(0, 4); y--) add({ id: String(y), kind: 'year', start: first > `${y}-01-01` ? first : `${y}-01-01`, end: `${y}-12-31` });
  }
  return out;
}

/** Everything a server holds, decoded. `series`: "networth_3" (one brokerage account), "sfhist_5" (one bank or card). */
export interface FinanceData {
  today: string;
  /** Epoch milliseconds of "now" when the data was read. */
  nowMs?: number;
  get: Record<string, any>;
  networth: T.NetWorthPoint[]; ledger: T.LedgerRow[]; tx: T.SfTx[]; activities: T.Activity[];
  series: Record<string, any[]>;
}
export const emptyData = (today: string): FinanceData => ({ today, get: {}, networth: [], ledger: [], tx: [], activities: [], series: {} });

