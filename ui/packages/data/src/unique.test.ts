/** No two things in a list go by the same id, however alike they are: keyed lists throw on it, and a link would open the wrong one. */
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { make, makeServer, type MakeOptions } from '../../../fixtures/make';
import { twins } from '../../../fixtures/twins';
import * as F from './index';
import { FinanceServer, K } from './index';

/** Lists whose things share an id, anywhere inside a value. A list of rows may hold a row once only. */
function clashes(v: unknown, path: string, out: string[] = [], seen = new Set<object>()): string[] {
  if (!v || typeof v !== 'object' || seen.has(v)) return out;
  seen.add(v);
  if (v instanceof Map) { for (const [k, x] of v) clashes(x, `${path}<${String(k)}>`, out, seen); return out; }
  if (Array.isArray(v)) {
    for (const f of v.some((x) => typeof x?.key === 'string') ? (['key'] as const) : (['id', 't'] as const)) {
      const ids = v.flatMap((x) => (x && typeof x === 'object' && (typeof x[f] === 'string' || typeof x[f] === 'number') ? [x[f]] : []));
      const twice = ids.filter((x, i) => ids.indexOf(x) !== i);
      if (ids.length === v.length && twice.length) out.push(`${path}[].${f}: ${[...new Set(twice)].slice(0, 3).join(', ')}`);
    }
    v.slice(0, 60).forEach((x, i) => clashes(x, `${path}[${i}]`, out, seen));
    return out;
  }
  if (v instanceof FinanceServer) return out;
  for (const [k, x] of Object.entries(v)) clashes(x, `${path}.${k}`, out, seen);
  return out;
}
function everything(s: FinanceServer): Record<string, unknown> {
  const sp = F.spending(s), td = F.tidy(s);
  return {
    bills: F.billList(s), subs: F.subscriptionList(s), allSubs: [...F.subscriptionList(s).active, ...F.subscriptionList(s).other], ahead: F.aheadEvents(s), weeks: F.aheadWeeks(F.aheadEvents(s), s.today), timeline: F.timeline(s, { moves: true }), cards: F.cardsOwed(s), coverage: F.coverage(s), paydays: F.paydays(s), cash: F.idleCash(s),
    worth: F.worthTree(s), worthBy: F.worthTree(s, 'account'), nodes: F.worthNodes(F.worthTree(s)), holdings: F.holdings(s), accounts: F.accountList(s), day: F.dayChange(s), fresh: F.freshness(s), measures: [...F.measures(s).values()], gain: F.unrealizedGain(s), market: F.marketResults(s), names: F.accountNames(s), symbols: F.holdingsBySymbol(s).map((h) => ({ key: h.symbol, h })),
    history: F.worthHistory(s).map((p) => ({ key: p.date })), segments: F.historySegments(s), steps: F.historySteps(s), attribution: F.attributionWindows(s), places: F.accountNames(s).map((a) => F.accountHistory(s, a.key)), prices: ['VTI', 'VXUS', 'FXAIX'].map((x) => ({ key: x, day: F.tickerDay(s, x), series: F.tickerSeries(s, x) })),
    rows: sp.everything, merchants: sp.merchants('all'), paychecks: sp.paychecks('all'), tree: sp.tree('all'), months: sp.months().map((m) => ({ key: m.month })), feeds: sp.coverage(), compare: sp.compare(sp.lastMonth), pace: sp.pace(sp.lastMonth), biggest: sp.biggest('all'), refunds: sp.refunds('all'), parts: sp.parts('all'), income: sp.incomeMonths('all'), rhythm: sp.rhythm('all'), strip: sp.strip('all'), found: F.searchRows(s, 'cedar').rows, hits: F.searchRows(s, 'cedar').merchants,
    queue: td.queue('all'), batches: td.batches('all'), questions: td.questions(), mislabeled: td.mislabeled(), pad: td.pad(),
    ...Object.fromEntries([K.accounts, K.sfAccounts, K.assets, K.categoryRules, K.flowRules, K.connections].map((k) => [k, s.peek(k)])),
  };
}
const HOMES: [string, MakeOptions][] = [['a normal day', {}], ['a busy one', { busy: true }], ['a summer', { busy: true, today: '2027-07-01' }], ['New Year', { today: '2027-01-01' }], ['an autumn', { today: '2026-10-05' }], ['no banks', { simplefin: false }], ['no quotes', { live: false }]];

describe.each(HOMES)('%s', (_n, o) => {
  it('every list is of different things', () => { expect(clashes(everything(makeServer(o)), '')).toEqual([]); });
  describe('with everything twice', () => {
    const d = twins(make(o)), s = new FinanceServer(d);
    beforeAll(() => F.useMerchantHints(d.get[K.hints])); afterAll(() => F.useMerchantHints({}));
    it('too', () => { expect(clashes(everything(s), '')).toEqual([]); });
    it('what things are worth still adds up', () => {
      for (const by of ['kind', 'account'] as const) for (const n of F.worthNodes(F.worthTree(s, by))) if (n.children.length) expect(Math.abs(n.value - n.children.reduce((a, x) => a + x.value, 0)), n.key).toBeLessThan(0.011);
      expect(F.worthNodes(F.worthTree(s)).length).toBe(new Set(F.worthNodes(F.worthTree(s)).map((n) => n.key)).size);
    });
  });
});

describe('subscriptions of one merchant', () => {
  const line = (key: string, amount: number, o: any = {}) => ({ merchant_key: key, label: 'Streamly', cadence: 'monthly', is_variable: false, mean_amount: amount, amount_stddev: 0, count: 9, first_charge_date: '2026-01-04', last_charge_date: '2026-11-04', next_expected_date: '2026-12-04', confidence: 1, confidence_band: 'high', status: 'active', monthly_equivalent: amount, total_per_year: amount * 12, recent_charges: [{ posted: '2026-11-04T12:00:00', amount }], sample_transaction_ids: [], note: '', note_key: null, charges_per_cycle: 1, ...o });
  const bill = (amount: number, o: any = {}) => ({ merchant_label: 'Streamly', predicted_date: '2026-12-04', predicted_amount: amount, amount_min: amount, amount_max: amount, amount_varies: false, source: 'simplefin_cc', confidence: 'high', cadence: 'monthly', last_actual_date: '2026-11-04', last_actual_amount: amount, count_of_observations: 9, overdue: false, ...o });
  const server = (subs: any[], bills: any[] = []) => { const d = make(); d.get[K.subscriptions] = { ...d.get[K.subscriptions], subscriptions: subs }; d.get[K.bills] = { ...d.get[K.bills], bills }; return new FinanceServer(d); };
  const ids = (s: FinanceServer) => [...F.subscriptionList(s).active, ...F.subscriptionList(s).other].map((x) => x.id);

  it('each has an id of its own, the oldest the plain one', () => {
    const a = line('streamly::9.35', 9.35, { first_charge_date: '2025-02-01' }), b = line('streamly::17.35', 17.35);
    const s = server([b, a]); expect(F.subscriptionList(s).active.map((x) => [x.charge, x.id])).toEqual([[17.35, 'streamly-streamly-17-35'], [9.35, 'streamly']]);
  });
  it('whatever order the API lists them in', () => {
    const xs = [line('streamly::9.35', 9.35), line('streamly::17.35', 17.35), line('streamly::17.35', 17.35), line('streamly::4.99', 4.99, { status: 'inactive' }), line('streamly::4-99', 4.99, { status: 'inactive' })];
    const by = (ys: any[]) => [...ids(server(ys))].sort(); expect(new Set(by(xs)).size).toBe(xs.length); expect(by([...xs].reverse())).toEqual(by(xs));
  });
  it('a twin never takes an id that is somebody else’s', () => {
    const xs = [line('b', 5), line('a', 4), line('c', 7, { label: 'Streamly b' }), line('d', 7, { label: 'Streamly a' })]; const got = ids(server(xs)); expect(new Set(got).size).toBe(4); expect(got).toContain('streamly-a'); expect(got).toContain('streamly-b');
  });
  it('each bill belongs to one of them, and each to one bill', () => {
    const s = server([line('streamly::17.35', 17.35), line('streamly::17.35 b', 17.35, { last_charge_date: '2026-11-20' })], [bill(17.35, { predicted_date: '2026-12-20', last_actual_date: '2026-11-20', count_of_observations: 4 }), bill(17.35)]);
    const bills = F.billList(s), subs = F.subscriptionList(s).active; expect(bills.length).toBe(1); expect(new Set(subs.map((x) => x.id)).size).toBe(2);
    const t = server([line('streamly::17.35', 17.35), line('streamly::9.35', 9.35)], [bill(9.35), bill(17.35)]), m = new Map(F.billList(t).map((b) => [b.amount, b.subscriptionId]));
    expect(new Set(m.values()).size).toBe(2); for (const x of F.subscriptionList(t).active) { expect(m.get(x.charge)).toBe(x.id); expect(F.billList(t).find((b) => b.id === x.billId)!.amount).toBe(x.charge); }
  });
  it('two lines alike in every way are two rows with a charge history each', () => {
    const s = server([line('streamly::17.35', 17.35), line('streamly::17.35', 17.35)], [bill(17.35), bill(17.35)]);
    expect(F.subscriptionList(s).active.map((x) => x.id)).toEqual(['streamly', 'streamly-streamly-17-35']); expect(F.billList(s).map((b) => b.id)).toEqual(['streamly', 'streamly-17']); expect(new Set(F.billList(s).map((b) => b.subscriptionId)).size).toBe(2);
    expect(F.aheadEvents(s).filter((e) => e.ref.bill).length).toBe(2);
  });
});

describe('lots of one symbol', () => {
  it('in one account are one position, at their value together', () => {
    const d = make(), a = d.get[K.accounts].find((x: any) => x.type === 'taxable'), p = a.positions[0], one = F.holdings(new FinanceServer(make())).find((h) => h.symbol === 'VTI')!;
    const half = p.units / 2; a.positions = [{ ...p, units: half, value: p.value / 2, avg_cost: 100 }, ...a.positions.slice(1), { ...p, id: 99, units: half, value: p.value / 2, avg_cost: 300 }];
    const s = new FinanceServer(d), hs = F.holdings(s).filter((h) => h.symbol === 'VTI'); expect(hs.length).toBe(1); expect(hs[0]!.value).toBeCloseTo(one.value, 1); expect(hs[0]!.units).toBeCloseTo(one.units, 6); expect(hs[0]!.cost).toBeCloseTo(200 * p.units, 1);
    expect(F.worthTree(s).spendable).toBeCloseTo(F.worthTree(new FinanceServer(make())).spendable, 1);
  });
});
