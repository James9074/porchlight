/** What is on screen, in words: the window title and what a screen reader hears after a move. */
import { accountName, accountNames, spending, billList, subscriptionList, type SubItem } from '@fm/data';
import { app } from './app.svelte';
import { cat } from './cats';
import { dec, nav, txKey, type Page, type Place } from './nav.svelte';
import { dayLabel, maskName } from './fmt';
const PLACE: Record<Place, string> = { home: 'Home', transactions: 'Transactions', spending: 'Spending', recurring: 'Recurring', accounts: 'Accounts' };
const PAGE: Record<Page, string> = { category: 'Category', cashflow: 'Cash flow', account: 'Account', investments: 'Investments', plan: 'Plan', review: 'To review', rules: 'Rules', health: 'Data health' };
export const isDay = (d: string): boolean => /^\d{4}-\d{2}-\d{2}$/.test(d) && !Number.isNaN(Date.parse(d)) && new Date(d + 'T00:00:00Z').toISOString().slice(0, 10) === d;
function detail(): string | null {
  const d = nav.detail; if (!d || app.status !== 'ready') return null;
  const sp = spending(app.s);
  if (d.kind === 'tx') { const r = sp.row(txKey(d.arg)); return r ? maskName(r.merchant, r.person) : 'Transaction'; }
  if (d.kind === 'merchant') { const h = sp.everything.find((r) => r.merchantKey === d.arg || r.merchantKey.replace(/[:/._]/g, '-') === d.arg); return h ? maskName(h.merchant, h.person) : 'Merchant'; }
  if (d.kind === 'day') return isDay(d.arg) ? dayLabel(d.arg, app.today) : 'Day';
  if (d.kind === 'bill') return billList(app.s).find((b) => b.id.replace(/_/g, '--').replace(/[:/.]/g, '-') === d.arg)?.name ?? 'Bill';
  const subs = subscriptionList(app.s); return [...subs.active, ...subs.other].find((x: SubItem) => x.id.replace(/_/g, '--').replace(/[:/.]/g, '-') === d.arg)?.name ?? 'Subscription';
}
function page(): string | null {
  const p = nav.page; if (!p) return null;
  if (app.status !== 'ready') return PAGE[p.page];
  if (p.page === 'category' && p.arg) return cat(p.arg.replace(/--/g, '_')).label;
  if (p.page === 'account' && p.arg) { const k = dec(p.arg, accountNames(app.s).map((a) => a.key)); return k ? accountName(app.s, k).short : PAGE.account; }
  return PAGE[p.page];
}
export const screenTitle = (): string => detail() ?? page() ?? PLACE[nav.place];
