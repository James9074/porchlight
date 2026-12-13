/** Missing answers, new and vanished things, and every kind of edit taken back, on made-up data without a network. */
import { describe, expect, it } from 'vitest';
import { make, makeServer } from '../../../fixtures/make';
import * as F from './index';
import { FinanceServer, K, type Undo } from './index';

/** Every selector a screen uses. */
export function everything(s: FinanceServer): void {
  F.worthNodes(F.worthTree(s)); F.worthTree(s, 'account'); F.accountList(s); F.holdingsBySymbol(s); F.unrealizedGain(s); for (const l of ['everything', 'spendable'] as const) F.dayChange(s, l);
  for (const m of F.measures(s).values()) expect(m.value === null || Number.isFinite(m.value), m.id).toBe(true);
  F.worthHistory(s); F.historySegments(s); F.historySteps(s); F.attributionWindows(s); F.marketResults(s); for (const a of F.accountNames(s)) F.accountHistory(s, a.key); for (const x of ['VTI', 'FXAIX']) { F.tickerDay(s, x); F.tickerSeries(s, x); }
  F.freshness(s); const sp = F.spending(s); for (const m of sp.months()) { sp.compare(m.month); sp.pace(m.month); } sp.tree('12m'); sp.merchants('12m'); sp.parts('12m'); sp.burn(); sp.coreBurn(); sp.coverage(); sp.incomeMonths('12m');
  F.ahead(s); F.timeline(s); F.coverage(s); F.idleCash(s); F.projectionView(s); F.drawdown(s, { spend: 3000 }); F.monthlyDrift(s); const td = F.tidy(s); td.queue('12m').groups.forEach((g) => { void g.suggestion; void g.rule; }); td.questions(); td.batches(); td.backlog(); F.searchRows(s, 'coffee >5 since:jan is:refund category:dining');
}

describe('any answer can be missing', () => {
  const keys = Object.keys(make({ busy: true }).get).filter((k) => !k.startsWith('/growth'));
  it.each(keys)('%s', (k) => { const d = make({ busy: true }); delete d.get[k]; everything(new FinanceServer(d)); });
  it('all optional ones at once', () => { const d = make(); for (const k of Object.keys(d.get)) if (![K.accounts, K.sfAccounts, K.assets].includes(k as any)) delete d.get[k]; everything(new FinanceServer(d)); });
  it('no history, no rows', () => { const d = make(); d.networth = []; d.series = {}; everything(new FinanceServer(d)); const e = make(); e.ledger = []; e.tx = []; e.activities = []; everything(new FinanceServer(e)); });
  it('nulls where the API allows them', () => { const d = make(); for (const a of d.get[K.sfAccounts]) { a.balance_date = null; a.org_name = null; a.org_domain = null; } for (const t of d.tx) t.payee = null; for (const a of d.activities) { a.symbol = null; a.amount = null; a.description = null; } for (const a of d.get[K.accounts]) { a.institution = null; a.number = null; a.type = null; for (const p of a.positions) p.symbol = null; } everything(new FinanceServer(d)); });
});

describe('things come and go', () => {
  const total = (s: FinanceServer) => F.worthTree(s).value;
  it('a new retirement account: its past is its own, not an old plan', () => {
    const d = make(), from = '2026-11-02', add = 5000; d.get[K.accounts].push({ ...d.get[K.accounts][4], id: 31, name: 'TRADITIONAL IRA', type: 'traditional_ira', number: '31', total: add, positions: [{ ...d.get[K.accounts][4].positions[1], units: add }] });
    d.series.networth_31 = d.networth.filter((r) => r.date >= from).map((r) => ({ date: r.date, total: add })); d.networth = d.networth.map((r) => ({ ...r, total: r.total + add, brokerage_retirement: r.brokerage_retirement + add, cash: r.cash + add }));
    const s = new FinanceServer(d); everything(s); expect(F.worthHistory(s).filter((p) => p.oldPlan > 0).at(-1)!.date < '2025-07-01').toBe(true); expect(F.accountName(s, 'fid:31').kind).toBe('ira'); expect(total(s)).toBeCloseTo(total(makeServer()) + add, 1);
  });
  it('two accounts of one name are told apart', () => { const d = make(); d.get[K.accounts].push({ ...d.get[K.accounts][1], id: 32, number: 'Z00-999888', positions: [] }); const s = new FinanceServer(d); const n = F.accountNames(s).filter((a) => a.kind === 'brokerage').map((a) => a.full); expect(new Set(n).size).toBe(2); });
  it('an account of an unknown type counts and has a name', () => { const d = make(); d.get[K.accounts].push({ ...d.get[K.accounts][1], id: 33, name: 'CRYPTO SLEEVE', type: 'other', number: null, total: 10, positions: [{ ...d.get[K.accounts][1].positions[0], symbol: 'XYZ', units: 1, price: 10, value: 10 }] }); const s = new FinanceServer(d); everything(s); expect(total(s)).toBeCloseTo(total(makeServer()) + 10, 1); expect(F.accountName(s, 'fid:33').full).toBe('Crypto Sleeve'); });
  it('a savings account, a second bank', () => { const d = make(); d.get[K.sfAccounts] = d.get[K.sfAccounts].filter((a: any) => a.id !== 25); const was = total(new FinanceServer(structuredClone(d))); d.get[K.sfAccounts].push({ ...d.get[K.sfAccounts][0], id: 41, name: 'High Yield Savings (7788)', balance: 900 }); const s = new FinanceServer(d); everything(s); expect(F.accountName(s, 'sf:41').full).toBe('Savings'); expect(total(s)).toBeCloseTo(was + 900, 1); });
  it.each([11, 12, 13, 14])('account %i disappears', (id) => { const d = make(); d.get[K.accounts] = d.get[K.accounts].filter((a: any) => a.id !== id); delete d.series['networth_' + id]; everything(new FinanceServer(d)); });
  it.each([21, 22, 23, 24, 25])('feed %i disappears', (id) => { const d = make({ busy: true }); d.get[K.sfAccounts] = d.get[K.sfAccounts].filter((a: any) => a.id !== id); everything(new FinanceServer(d)); });
  it('a merchant, category and symbol never seen before', () => { const d = make(), t = d.tx.find((x) => x.amount < 0)!, r = d.ledger.find((x) => x.key === 'simplefin:' + t.id)!; t.category = r.type_or_category = 'llama_rentals'; t.description = r.description = 'ZQX*Ünïcode Ltd 日本 #0093'; const s = new FinanceServer(d); everything(s); expect(F.spending(s).tree('all').nodes.some((n) => n.label === 'Llama rentals')).toBe(true); expect(F.symbolName('QWER').full).toBe('QWER'); });
  it('archived money leaves the total and its past', () => { const s = makeServer(), a = F.worthHistory(s)[200]!, u = s.patchAccount(11, { archived: true }), b = F.worthHistory(s)[200]!; expect(a.financial - b.financial).toBeCloseTo(a.brokerage, 1); expect(b.brokerage).toBe(0); u.undo(); expect(F.worthHistory(s)[200]).toEqual(a); const v = [21, 25].map((id) => s.patchSfAccount(id, { archived: true })); expect(F.worthHistory(s).at(-1)!.bank).toBe(0); v.forEach((x) => x.undo()); });
  it('the account that replaced an old copy counts even when archived, as in the API', () => { const s = makeServer({ busy: true }); s.patchSfAccount(24, { archived: true }); expect(F.worthTree(s)).toEqual(F.worthTree(makeServer({ busy: true }))); });
});

describe('edits and undo', () => {
  const snap = (s: any) => structuredClone([s.tx, s.ledger, s.activities, s.g]);
  const E: [string, (s: FinanceServer) => Undo][] = [
    ['category', (s) => s.patchTransaction(s.tx[0]!.id, { category: 'kids' })], ['clear', (s) => s.patchTransaction(s.tx.find((t) => t.category)!.id, { category: null })], ['rule', (s) => F.tidy(s).createRule({ pattern: 'trailhead', category: 'shopping' })], ['strong rule', (s) => F.tidy(s).createRule({ pattern: 'amazon', category: 'kids', priority: 1 })], ['flow', (s) => F.tidy(s).createFlow({ pattern: 'zelle payment from', flow: 'income', applies_to: 'inflow' })],
    ['drop rule', (s) => s.deleteCategoryRule(3)], ['drop flow', (s) => s.deleteFlowRule(2)], ['edit flow', (s) => s.patchFlowRule(2, { flow: 'transfer' })], ['exclude', (s) => s.excludeActivity(s.activities[3]!.id)], ['archive', (s) => s.patchAccount(13, { archived: true })], ['archive card', (s) => s.patchSfAccount(22, { archived: true })],
    ['asset', (s) => s.patchAsset(1, { value: 1, mortgage_balance: null })], ['new asset', (s) => s.createAsset({ name: 'X', type: 'other', value: 3 })], ['no asset', (s) => s.deleteAsset(2)], ['note', (s) => s.setSubscriptionNote('netflix::15', 'x')], ['bill over', (s) => s.setBillEnded(F.billList(s)[0]!.api)],
  ];
  it.each(E)('%s: undo puts everything back', (_n, f) => { const s = makeServer({ busy: true }); const a = snap(s), v = s.version, u = f(s); expect(snap(s)).not.toEqual(a); everything(s); u.undo(); u.undo(); expect(snap(s)).toEqual(a); expect(s.version).toBeGreaterThan(v); });
  it('undone in any order', () => { const s = makeServer({ busy: true }), a = snap(s), us = E.filter(([n]) => !/drop rule/.test(n)).map(([, f]) => f(s)); for (const i of [4, 0, 2, 9, 14, 1, 3, 8, 5, 7, 6, 12, 11, 10, 13]) us[i]!.undo(); const norm = (v: any): any => JSON.parse(JSON.stringify(v, (_k, x) => (Array.isArray(x) && x[0]?.id !== undefined ? [...x].sort((p: any, q: any) => p.id - q.id) : x))); expect(norm(snap(s))).toEqual(norm(a)); });
  it('filing never changes a total; a rule changes what its preview listed', () => {
    const s = makeServer(), sp = F.spending(s), t = sp.totals('all'), p = F.tidy(s).previewRule('mossy oak|puddle jump|riverside|paper lantern', { category: 'travel' }); expect(p.count).toBeGreaterThan(3); const u = F.tidy(s).createRule({ pattern: 'mossy oak|puddle jump|riverside|paper lantern', category: 'travel' }); expect(u.count).toBe(p.count); expect(sp.totals('all')).toEqual(t); expect(p.rows.every((r) => sp.row(r.key)!.category === 'travel')).toBe(true);
  });
  it('a flow rule moves exactly the previewed rows and the net by the previewed amount', () => { const s = makeServer(), sp = F.spending(s), d = { pattern: 'zelle payment from', flow: 'income' as const, applies_to: 'inflow' as const }, p = F.tidy(s).previewFlow(d, 999), net = sp.totals('all').net; F.tidy(s).createFlow(d); expect(sp.totals('all').net - net).toBeCloseTo(p.netDelta, 2); expect(p.rows.every((r) => sp.row(r.key)!.flow === 'income')).toBe(true); });
  it('as the API: money out is never income, a stronger rule keeps its rows, paired rows stay', () => { const s = makeServer(), td = F.tidy(s); expect(td.previewFlow({ pattern: 'harbor', flow: 'income' }).count).toBe(0); expect(td.previewFlow({ pattern: 'northwind', flow: 'transfer', priority: 50 }).rows.every((r) => !r.reason.startsWith('user_rule'))).toBe(true); expect(td.previewFlow({ pattern: 'online payment', flow: 'spending' }).count).toBe(0); });
  it('a rule sees "payee description": a pattern tied to the start of the statement text does not match', () => { const s = makeServer(); expect(F.tidy(s).previewRule('^TST\\*').count).toBe(0); expect(F.tidy(s).previewRule('(?:^|\\s)TST\\*').count + F.tidy(s).previewRule('(?:^|\\s)TST\\*').blocked.count).toBeGreaterThan(0); });
  it('tells when undo is not exact', () => { const s = makeServer(); expect(s.deleteCategoryRule(1).note).toBe(F.inverseNote('deleteCategoryRule')); expect(s.patchAccount(13, { type: 'other' }).exact).toBe(false); expect(s.deleteAsset(1).exact).toBe(false); expect(s.patchAsset(2, { value: 2 }).exact).toBe(true); });
  it('the engine and the stored categories agree', () => { expect(makeServer().drift()).toBe(0); const s = makeServer(); s.deleteCategoryRule(2); expect(s.drift()).toBeGreaterThan(0); });
  it('sync guard', async () => { const s = new FinanceServer(make(), { now: () => Date.parse('2026-12-01T15:20:00Z') }); expect(s.syncGuard()).toEqual({ ok: false, minutesAgo: 10 }); await expect(s.sync('bank')).rejects.toThrow('10 min'); expect(s.syncGuard('brokerage').ok).toBe(true); });
});

describe('search', () => {
  const s = makeServer(), sp = F.spending(s), q = (x: string, o?: any) => F.searchRows(s, x, o);
  it('text, sizes, dates, filters', () => {
    expect(q('').count).toBe(0); expect(q('cedar').rows.every((r) => /cedar/i.test(r.merchant))).toBe(true); expect(q('>100').rows.every((r) => Math.abs(r.amount) > 100)).toBe(true); expect(q('20-40').rows.every((r) => Math.abs(r.amount) >= 20 && Math.abs(r.amount) <= 40)).toBe(true);
    expect(q('nov').rows.every((r) => r.month === '2026-11')).toBe(true); expect(q('dec').rows.every((r) => r.month === '2026-12')).toBe(true); expect(q('category:dining').out).toBeCloseTo(sp.tree('all').nodes.find((n) => n.key === 'dining')!.total, 2); expect(q('is:uncategorized').count).toBe(sp.uncategorized('all').count); expect(q('coffee -cedar').count).toBe(0);
    expect(q('account:checking flow:income').rows.every((r) => r.account === 'sf:21' && r.flow === 'income')).toBe(true); expect(F.parseQuery(s, 'category:nothing').map((c) => c.unknown)).toEqual([true]);
  });
});
