/** What the Accounts tab is looking at. The range is remembered; the lens always starts on net worth. */
import { addMonths, type MockServer, type WorthLens } from '@fm/data';
import { readPref, writePref } from '@fm/kit';
export type Range = '1m' | '3m' | 'ytd' | '1y' | 'all';
export const RANGES: readonly { value: Range; label: string; sr: string }[] = [{ value: '1m', label: '1M', sr: '1 month' }, { value: '3m', label: '3M', sr: '3 months' }, { value: 'ytd', label: 'YTD', sr: 'This year' }, { value: '1y', label: '1Y', sr: '1 year' }, { value: 'all', label: 'All', sr: 'All' }];
export const RANGE_NAME: Record<Range, string> = { '1m': '1 month', '3m': '3 months', ytd: 'This year', '1y': '1 year', all: 'All' };
export function rangeStart(s: MockServer, r: Range): string { const t = s.today; return r === '1m' ? addMonths(t, -1) : r === '3m' ? addMonths(t, -3) : r === 'ytd' ? `${Number(t.slice(0, 4)) - 1}-12-31` : r === '1y' ? addMonths(t, -12) : '0000'; }
class AccountsState {
  lens = $state<WorthLens>('everything');
  range = $state<Range>(readPref<Range>('porch:worth-range', 'ytd'));
  setRange(r: Range) { this.range = r; writePref('porch:worth-range', r); }
}
export const acc = new AccountsState();
export const LENSES: readonly { value: WorthLens; label: string }[] = [{ value: 'everything', label: 'Net worth' }, { value: 'spendable', label: 'Spendable' }];
