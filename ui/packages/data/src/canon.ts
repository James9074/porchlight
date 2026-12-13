/**
 * One registry of headline numbers. A figure on screen is either a Measure from here, a node of `worthTree()`, or a row of a
 * list this package returns; nothing else. Each measure carries its terms, so "explain this number" needs no other source,
 * and each term that is itself a measure can be opened in turn.
 *
 *   measure(server, 'everything')   -> { label, value, basis, asOf, estimate, terms, source }
 *   worthTree(server)               -> kinds → accounts → holdings, two lenses (canon-worth.ts)
 *   worthHistory / attribution / marketResults / tickerDay  (canon-history.ts)
 *   freshness(server)               -> every feed's age (canon-fresh.ts)
 *
 * Everything recomputes after a mutation or an undo; results are cached per server version and must not be changed by callers.
 * In the demo "empty" mode values are null.
 */
import { addDays, addMonths, fmtDate, monthEnd, monthStart } from './format';
import type { FinanceServer } from './server';
import type * as T from './types';
import { burnKey, K } from './keys';
import { HAIRCUT_PCT, LIQUID_TYPES } from './config';
import { api, fidAccounts, fidelityThrough, intradayOf, manualAssets, once, round, sfAccounts, sumOf } from './canon-base';
import { accountName } from './names';
import { feedOf } from './canon-fresh';
import { dayChange, holdings, unrealizedGain, worthTree, type WorthLens, type WorthNode } from './canon-worth';
import { marketResult } from './canon-history';
import { sessionBefore } from './market';

export { ask, fidelityThrough, etDay } from './canon-base';
export * from './canon-fresh';
export * from './canon-worth';
export * from './canon-history';

export type Unit = 'usd' | 'price' | 'pct' | 'shares' | 'months';
export interface Term {
  label: string;
  /** Null while unknown (a fund before its NAV): shown as a dash and skipped in the sum. */
  value: number | null;
  /** Applied left to right, starting from 0. */
  op: '+' | '−' | '×' | '÷';
  unit: Unit;
  /** Open this to explain the term. */
  measureId?: string;
}
export interface Measure {
  id: string;
  label: string;
  unit: Unit;
  /** Null when unknown. Never NaN. */
  value: number | null;
  /** What the figure counts, in a few words: "No home or cars", "Funds less 25%". */
  basis: string;
  /** Day the figure is from; null when nobody knows. */
  asOf: string | null;
  /** Carries "≈". */
  estimate?: boolean;
  /** Part of it is too old to trust. */
  stale?: boolean;
  /** Rows behind a sum. */
  count?: number;
  terms: Term[];
  /** API calls it comes from. */
  source: string[];
}
/** Left-to-right value of a measure's terms, unknown terms skipped. Equal to `value` within rounding. */
export const evalTerms = (terms: readonly Term[]): number => terms.reduce((a, t) => (t.value === null ? a : t.op === '+' ? a + t.value : t.op === '−' ? a - t.value : t.op === '×' ? a * t.value : a / t.value), 0);

type Provider = (s: FinanceServer) => Measure[];
const extra = new Set<Provider>();
/** Adds measures from another module. Ids must be new. */
export function registerMeasures(p: Provider): () => void { extra.add(p); generation++; return () => { extra.delete(p); generation++; }; }
let generation = 0;

/** Every measure by id. */
export function measures(s: FinanceServer): ReadonlyMap<string, Measure> {
  return once(s, 'measures ' + generation, () => {
    const m = new Map<string, Measure>();
    for (const x of [...wealth(s), ...flows(s), ...[...extra].flatMap((p) => p(s))]) if (!m.has(x.id)) m.set(x.id, x);
    return m;
  });
}
export const measure = (s: FinanceServer, id: string): Measure | undefined => measures(s).get(id);
/** Value of a measure, or null. */
export const measureValue = (s: FinanceServer, id: string): number | null => measure(s, id)?.value ?? null;

const t = (label: string, value: number | null, op: Term['op'] = '+', measureId?: string, unit: Unit = 'usd'): Term => ({ label, value, op, unit, ...(measureId ? { measureId } : {}) });
const INTRADAY = '/intraday', ACCOUNTS = '/accounts', SF = '/simplefin/accounts', ASSETS = '/manual-assets', BURN = burnKey(6);

function wealth(s: FinanceServer): Measure[] {
  const cutPct = api<T.Burn>(s, BURN)?.breakdown.haircut_pct ?? HAIRCUT_PCT;
  const out: Measure[] = [], root = worthTree(s), empty = root.children.length === 0, live = intradayOf(s)?.session_date ?? s.today;
  const add = (m: Measure) => { out.push(m); return m; };
  const kind = (k: string): WorthNode | undefined => root.children.find((c) => c.key === k);
  const val = (k: string) => kind(k)?.value ?? 0;
  const orNull = (v: number): number | null => (empty ? null : v);
  const property = round(val('home') + val('cars') + sumOf(manualAssets(s).filter((a) => a.type !== 'home' && a.type !== 'car'), (a) => a.equity));
  const nodeTerms = (n: WorthNode | undefined, f: (x: WorthNode) => number = (x) => x.value): Term[] => (n?.children ?? []).map((c) => t(c.label, f(c)));
  const owed = round(-val('cards'));

  // ---- net worth, two lenses and the chart line
  add({ id: 'everything', label: 'Net worth', unit: 'usd', value: orNull(root.value), basis: 'Everything, less what is owed', asOf: live, stale: root.staleShare > 0.05, terms: [...root.children.filter((c) => c.key !== 'cards').map((c) => t(c.label, c.value, '+', c.key)), t('Card balances', owed, '−', 'cards')], source: ['/networth', INTRADAY, ASSETS, SF] });
  const fundsLiquid = sumOf(kind('funds')?.children ?? [], (c) => c.spendable), cashLiquid = sumOf((kind('cash')?.children ?? []).filter((c) => c.accountKey!.startsWith('fid:')), (c) => c.spendable), bankLiquid = sumOf((kind('cash')?.children ?? []).filter((c) => c.accountKey!.startsWith('sf:')), (c) => c.spendable);
  add({ id: 'spendable', label: 'Spendable', unit: 'usd', value: orNull(root.spendable), basis: `Brokerage cash, checking, funds less ${cutPct}%`, asOf: fidelityThrough(s), terms: [t('Brokerage cash', cashLiquid, '+', 'cash.brokerage'), t('Checking', bankLiquid, '+', 'cash.checking'), t(`Index funds, less ${cutPct}%`, fundsLiquid, '+', 'funds.spendable')], source: [BURN, ACCOUNTS, SF] });
  add({ id: 'financial', label: 'Accounts', unit: 'usd', value: orNull(round(root.value - property)), basis: 'No home or cars', asOf: live, terms: [t('Net worth', root.value, '+', 'everything'), t('Home', val('home'), '−', 'home'), t('Cars', val('cars'), '−', 'cars'), ...(property - val('home') - val('cars') ? [t('Other', round(property - val('home') - val('cars')), '−')] : [])], source: ['/networth', INTRADAY] });
  const saleCost = sumOf(manualAssets(s), (a) => a.equity - a.net_equity);
  add({ id: 'everything.afterSaleCosts', label: 'Less sale costs', unit: 'usd', value: orNull(round(root.value - saleCost)), basis: 'Home and cars less the cost to sell', asOf: live, estimate: true, terms: [t('Net worth', root.value, '+', 'everything'), t('Cost to sell', saleCost, '−')], source: [ASSETS] });

  // ---- the other kinds
  const simple = (id: string, label: string, basis: string, source: string[]) => { const n = kind(id); add({ id, label, unit: 'usd', value: orNull(n?.value ?? 0), basis, asOf: n?.asOf ?? null, stale: n?.stale || undefined, terms: nodeTerms(n), source }); };
  simple('cash', 'Cash', 'Money market and checking, all accounts', [ACCOUNTS, SF]);
  simple('funds', 'Index funds', 'Live prices; 401(k) at its last NAV', [ACCOUNTS, INTRADAY]);
  simple('529', 'College 529', 'Last posted value', [ACCOUNTS]);
  simple('cars', 'Cars', 'Kept by hand', [ASSETS]);
  if (kind('other')) simple('other', 'Other', 'Kept by hand', [ASSETS]);
  const homes = manualAssets(s).filter((a) => a.type === 'home'), homeValue = sumOf(homes, (a) => a.value), mortgage = sumOf(homes, (a) => a.mortgage_balance ?? 0);
  add({ id: 'home', label: 'Home', unit: 'usd', value: orNull(val('home')), basis: 'Value less mortgage', asOf: kind('home')?.asOf ?? null, stale: kind('home')?.stale || undefined, terms: [t('Home value', homeValue, '+', 'home.value'), t('Mortgage', mortgage, '−', 'home.mortgage')], source: [ASSETS] });
  add({ id: 'home.value', label: 'Home value', unit: 'usd', value: orNull(homeValue), basis: 'Estimate', asOf: homes[0]?.as_of ?? null, estimate: true, terms: homes.map((a) => t(a.name, a.value)), source: [ASSETS] });
  add({ id: 'home.mortgage', label: 'Mortgage', unit: 'usd', value: orNull(mortgage), basis: 'Kept by hand', asOf: null, terms: homes.map((a) => t(a.name, a.mortgage_balance ?? 0)), source: [ASSETS] });
  add({ id: 'home.ltv', label: 'Loan to value', unit: 'pct', value: homeValue ? (mortgage / homeValue) * 100 : null, basis: 'Mortgage over home value', asOf: null, terms: homeValue ? [t('Mortgage', mortgage, '+', 'home.mortgage'), t('Home value', homeValue, '÷', 'home.value'), t('100', 100, '×', undefined, 'pct')] : [], source: [ASSETS] });
  const cards = kind('cards')?.children ?? [];
  add({ id: 'cards', label: 'Card balances', unit: 'usd', value: orNull(owed), basis: 'As counted in net worth', asOf: kind('cards')?.asOf ?? null, stale: cards.some((c) => c.stale && c.value !== 0) || undefined, terms: cards.map((c) => t(c.label, round(-c.value))), source: [SF] });
  const fresh = cards.filter((c) => !c.stale), dead = cards.filter((c) => c.stale && c.value !== 0);
  add({ id: 'cards.owedNow', label: 'Owed on cards', unit: 'usd', value: orNull(sumOf(fresh, (c) => -c.value)), basis: dead.length ? `Without ${dead.map((c) => c.label).join(', ')}` : 'All cards', asOf: fresh[0]?.asOf ?? null, terms: fresh.map((c) => t(c.label, round(-c.value))), source: [SF] });
  const retire = worthTree(s, 'account').children.find((c) => c.key === 'retirement');
  add({ id: 'retirement', label: 'Retirement', unit: 'usd', value: orNull(retire?.value ?? 0), basis: 'Retirement accounts', asOf: retire?.asOf ?? null, terms: nodeTerms(retire), source: [ACCOUNTS, INTRADAY] });

  // ---- cash, cut the other ways
  const hs = holdings(s), taxable = new Set(fidAccounts(s).filter((a) => LIQUID_TYPES.has(a.type ?? '')).map((a) => `fid:${a.id}`));
  const mm = hs.filter((h) => h.cash), brokerCash = sumOf(mm.filter((h) => taxable.has(h.accountKey)), (h) => h.value), bank = sfAccounts(s).filter((a) => a.kind !== 'credit_card'), bankTotal = sumOf(bank, (a) => a.balance), mmTotal = sumOf(mm, (h) => h.value);
  add({ id: 'cash.brokerage', label: 'Brokerage cash', unit: 'usd', value: orNull(brokerCash), basis: 'Money market', asOf: fidelityThrough(s), terms: mm.filter((h) => taxable.has(h.accountKey)).map((h) => t(h.account.full, h.value)), source: [ACCOUNTS] });
  add({ id: 'cash.checking', label: 'Checking', unit: 'usd', value: orNull(bankTotal), basis: 'Balance', asOf: bank[0] ? feedOf(s, `sf:${bank[0].id}`)?.lastData ?? null : null, terms: bank.map((a) => t(accountName(s, `sf:${a.id}`).full, round(a.balance))), source: [SF] });
  add({ id: 'cash.spendable', label: 'Spendable cash', unit: 'usd', value: orNull(round(brokerCash + bankTotal)), basis: 'Brokerage and checking', asOf: fidelityThrough(s), terms: [t('Brokerage cash', brokerCash, '+', 'cash.brokerage'), t('Checking', bankTotal, '+', 'cash.checking')], source: [ACCOUNTS, SF] });
  add({ id: 'cash.moneyMarket', label: 'In the money market', unit: 'usd', value: orNull(mmTotal), basis: 'All accounts', asOf: fidelityThrough(s), terms: mm.map((h) => t(h.account.full, h.value)), source: [ACCOUNTS, '/cash-drag'] });
  const drag = api<T.CashDrag>(s, K.cashDrag), hold = drag?.holdings[0], y = hold?.yield_pct ?? null;
  if (drag && hold && y !== null && !empty) {
    const year = round((mmTotal * y) / 100), yTerm = t('Yield', y / 100, '×', undefined, 'pct');
    add({ id: 'cash.yield', label: 'Cash yield', unit: 'pct', value: y, basis: hold.symbol, asOf: hold.yield_as_of ?? null, terms: [], source: ['/cash-drag'] });
    add({ id: 'cash.incomeYear', label: 'Interest a year', unit: 'usd', value: year, basis: `At ${y}%`, asOf: hold.yield_as_of ?? null, estimate: true, terms: [t('In the money market', mmTotal, '+', 'cash.moneyMarket'), yTerm], source: ['/cash-drag'] });
    add({ id: 'cash.incomeMonth', label: 'Interest a month', unit: 'usd', value: round(year / 12), basis: `At ${y}%`, asOf: hold.yield_as_of ?? null, estimate: true, terms: [t('Interest a year', year, '+', 'cash.incomeYear'), t('12', 12, '÷', undefined, 'months')], source: ['/cash-drag'] });
    add({ id: 'cash.incomeDay', label: 'Interest a day', unit: 'usd', value: round(year / 365), basis: `At ${y}%`, asOf: hold.yield_as_of ?? null, estimate: true, terms: [t('Interest a year', year, '+', 'cash.incomeYear'), t('365', 365, '÷', undefined, 'shares')], source: ['/cash-drag'] });
    const best = drag.alternatives.find((a) => a.symbol === drag.best_alternative_symbol);
    if (best && best.yield_pct != null) add({ id: 'cash.bestAtFidelity', label: 'Best at Fidelity', unit: 'usd', value: round((mmTotal * (best.yield_pct - y)) / 100), basis: `${best.symbol} at ${best.yield_pct}%, a year`, asOf: best.yield_as_of ?? null, estimate: true, terms: [t('In the money market', mmTotal, '+', 'cash.moneyMarket'), t('Yield difference', (best.yield_pct - y) / 100, '×', undefined, 'pct')], source: ['/cash-drag'] });
    const brokerage = sumOf(hs.filter((h) => taxable.has(h.accountKey)), (h) => h.value);
    add({ id: 'cash.idleShare', label: 'Cash in Brokerage', unit: 'pct', value: brokerage ? (brokerCash / brokerage) * 100 : null, basis: 'Share of Brokerage', asOf: fidelityThrough(s), terms: brokerage ? [t('Brokerage cash', brokerCash, '+', 'cash.brokerage'), t('Brokerage', brokerage, '÷'), t('100', 100, '×', undefined, 'pct')] : [], source: [ACCOUNTS, INTRADAY] });
  }
  const filed = fidAccounts(s).filter((a) => LIQUID_TYPES.has(a.type ?? '')).flatMap((a) => a.positions.filter((p) => p.category === 'equity' || p.category === 'bond')), filedValue = filed.reduce((n, p) => n + p.units * p.price, 0);
  const hair = cutPct;
  add({ id: 'funds.spendable', label: `Index funds, less ${cutPct}%`, unit: 'usd', value: orNull(fundsLiquid), basis: 'Brokerage only, at the last filed close', asOf: fidelityThrough(s), terms: filed.length ? [t('Filed value', filedValue), t(`Keep ${100 - hair}%`, 1 - hair / 100, '×', undefined, 'pct')] : [], source: [BURN, ACCOUNTS] });

  // ---- today
  const dd = dayChange(s, 'everything').asOf, onDay = dd && dd !== s.today ? fmtDate(dd) : null, sinceClose = onDay ? `Since the ${fmtDate(sessionBefore(dd!))} close` : 'Since the last close', ofDay = (what: string) => (onDay ? `${what}, ${onDay}` : `${what} today`);
  const dayMeasure = (id: string, label: string, lens: WorthLens, basis: string, estimate: boolean, source: string[]) => {
    const d = dayChange(s, lens);
    add({ id, label, unit: 'usd', value: d.value, basis, asOf: d.asOf, estimate: estimate || undefined, terms: d.parts.map((p) => t(p.label, p.value)), source });
  };
  dayMeasure('day.everything', onDay ?? 'Today', 'everything', sinceClose, false, [INTRADAY]);
  dayMeasure('day.spendable', `${onDay ?? 'Today'}, spendable`, 'spendable', `Index funds in Brokerage, before the ${cutPct}%`, false, [INTRADAY]);
  const fundsDay = kind('funds')?.dayChange ?? null;
  add({ id: 'day.funds', label: ofDay('Index funds'), unit: 'usd', value: fundsDay, basis: '401(k) after the close', asOf: intradayOf(s)?.session_date ?? null, terms: (kind('funds')?.children ?? []).map((c) => t(c.label, c.dayChange)), source: [INTRADAY] });
  const pending = hs.filter((h) => h.pending);
  add({ id: 'day.401k', label: ofDay('401(k)'), unit: 'usd', value: pending.length ? null : sumOf(hs.filter((h) => h.account.kind === '401k' && h.day !== null), (h) => h.day!), basis: 'Priced after the close', asOf: pending[0]?.priceAsOf ?? null, terms: [], source: [INTRADAY] });

  // ---- gains and market
  const ug = unrealizedGain(s);
  add({ id: 'gain.unrealized', label: 'Unrealized gain', unit: 'usd', value: orNull(ug.total), basis: ug.unknown.length ? 'Where cost is known' : 'Live prices', asOf: live, terms: ug.known.map((h) => t(`${h.label}, ${h.account.short}`, h.gain)), source: [ACCOUNTS, INTRADAY, '/activities'] });
  for (const [id, key, label] of [['market.ytd', 'ytd', 'Market, this year'], ['market.12mo', '12mo', 'Market, 12 months'], ['market.lastMonth', addMonths(monthStart(s.today), -1).slice(0, 7), `Market, ${fmtDate(addMonths(monthStart(s.today), -1), 'm')}`], ['market.all', 'all', 'Market, all']] as const) {
    const m = empty ? undefined : marketResult(s, key);
    if (m) add({ id, label, unit: 'usd', value: m.market, basis: m.understated ? 'Old 401(k) missing' : 'All investment accounts', asOf: m.end, estimate: m.understated || undefined, terms: [t('Price change', m.appreciation), t('Dividends', m.dividends)], source: [`/growth?start=${m.start}&end=${m.end}`] });
  }
  return out;
}

// ------------------------------------------------------------------ money movement headlines (from ledger rows, so edits show at once)

/** A set of whole months ending with the last full one. */
export function fullMonths(today: string, n: number): { start: string; end: string } { const end = addDays(monthStart(today), -1); return { start: addMonths(monthStart(today), -n), end }; }
const within = (s: FinanceServer, w: { start: string; end: string }): T.LedgerRow[] => (s.mode === 'empty' ? [] : s.ledger.filter((r) => r.date >= w.start && r.date <= w.end));
/** Outflow rows nobody has put in a category: card and bank spending only, copies and paired rows left out. */
export const uncategorizedRows = (s: FinanceServer, w: { start: string; end: string }): T.LedgerRow[] => within(s, w).filter((r) => r.source === 'simplefin' && r.flow === 'spending' && r.amount < 0 && !r.type_or_category && !r.key.endsWith(':prefeed'));

function flows(s: FinanceServer): Measure[] {
  const out: Measure[] = [], last = fullMonths(s.today, 1), year = fullMonths(s.today, 12), now = { start: monthStart(s.today), end: monthEnd(s.today) };
  const none = s.mode === 'empty', newest = none ? null : s.ledger[0]?.date ?? null, lastName = fmtDate(last.start, 'm');
  const flow = (w: { start: string; end: string }, f: string) => { const rs = within(s, w).filter((r) => r.flow === f); return { v: sumOf(rs, (r) => r.net_amount), n: rs.length }; };
  const LEDGER = '/cashflow/ledger';
  const put = (id: string, label: string, basis: string, x: { v: number; n: number }, sign: 1 | -1, terms: Term[] = []) => out.push({ id, label, unit: 'usd', value: none ? null : round(sign * x.v), basis, asOf: newest, count: x.n, terms, source: [LEDGER] });
  put('spending.thisMonth', `Spending, ${fmtDate(now.start, 'm')}`, 'Month to date', flow(now, 'spending'), -1);
  put('spending.lastMonth', `Spending, ${lastName}`, 'Last full month', flow(last, 'spending'), -1);
  put('spending.12mo', 'Spending, 12 months', 'Full months', flow(year, 'spending'), -1);
  put('income.12mo', 'Income, 12 months', 'Pay and benefits, 401(k) included', flow(year, 'income'), 1);
  put('investmentIncome.12mo', 'Dividends and interest, 12 months', 'Paid in investment accounts', flow(year, 'investment_income'), 1);
  for (const [id, label, w] of [['net.lastMonth', `Net, ${lastName}`, last], ['net.12mo', 'Net, 12 months', year]] as const) {
    const i = flow(w, 'income'), d = flow(w, 'investment_income'), sp = flow(w, 'spending'), f = flow(w, 'fees'), y = w === year;
    put(id, label, 'Income less spending', { v: round(i.v + d.v + sp.v + f.v), n: i.n + d.n + sp.n + f.n }, 1, [t('Income', i.v, '+', y ? 'income.12mo' : undefined), t('Dividends and interest', d.v, '+', y ? 'investmentIncome.12mo' : undefined), t('Spending', round(-sp.v), '−', y ? 'spending.12mo' : 'spending.lastMonth'), ...(f.v ? [t('Fees', round(-f.v), '−')] : [])]);
  }
  for (const [id, label, w] of [['uncategorized.lastMonth', `Uncategorized, ${lastName}`, last], ['uncategorized.12mo', 'Uncategorized, 12 months', year]] as const) { const rs = uncategorizedRows(s, w); put(id, label, 'Card and bank spending', { v: sumOf(rs, (r) => r.amount), n: rs.length }, -1); }
  const spendable = none ? null : worthTree(s).spendable;
  for (const n of [1, 3, 6, 12] as const) {
    const months = Array.from({ length: n }, (_, i) => addMonths(monthStart(s.today), i - n)), totals = months.map((m) => round(-flow({ start: m, end: monthEnd(m) }, 'spending').v)), burn = round(totals.reduce((a, b) => a + b, 0) / n);
    out.push({ id: `burn.${n}`, label: 'Spending a month', unit: 'usd', value: none ? null : burn, basis: n === 1 ? 'Last full month' : `Mean of ${n} full months`, asOf: newest, count: n, terms: [...months.map((m, i) => t(fmtDate(m, 'my'), totals[i]!)), t(String(n), n, '÷', undefined, 'months')], source: [LEDGER, `/burn-rate?lookback_months=${n}`] });
    out.push({ id: `runway.${n}`, label: 'Runway', unit: 'months', value: none || !burn || spendable === null ? null : Math.round((spendable / burn) * 10) / 10, basis: n === 1 ? 'At last month’s spending' : `At the ${n}-month mean`, asOf: newest, terms: burn && spendable !== null ? [t('Spendable', spendable, '+', 'spendable'), t('Spending a month', burn, '÷', `burn.${n}`)] : [], source: [`/burn-rate?lookback_months=${n}`] });
  }
  return out;
}
