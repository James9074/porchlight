/** What must always hold, whatever the data: every figure reconciles with its parts. Run over many households and many days. */
import { describe, expect, it } from 'vitest';
import { make, makeServer, type MakeOptions } from '../../../fixtures/make';
import * as F from './index';
import { FinanceServer, K } from './index';

const c = (n: number) => Math.round(n * 100) + 0;
const near = (a: number, b: number, by = 1) => expect(Math.abs(c(a) - c(b)), `${a} vs ${b}`).toBeLessThanOrEqual(by);
export const HOUSEHOLDS: [string, MakeOptions][] = [
  ['a normal day', {}], ['a busy one', { busy: true }], ['early spring', { today: '2026-03-10' }], ['autumn', { today: '2026-10-05' }], ['a weekend', { today: '2026-12-05' }], ['a holiday', { today: '2026-11-26' }],
  ['New Year', { today: '2027-01-01' }], ['Jan 2', { today: '2027-01-02' }], ['leap day', { today: '2028-02-29' }], ['month end', { today: '2027-01-31', busy: true }], ['clocks change', { today: '2027-03-14' }], ['summer', { today: '2027-07-01', busy: true }], ['two years on', { today: '2028-12-01' }],
  ['no banks', { simplefin: false }], ['no quotes', { live: false }], ['no quotes, busy', { live: false, busy: true }], ['one year of history', { years: 1 }], ['five years', { years: 5 }], ['another seed', { seed: 99 }], ['nothing', { empty: true }],
];

describe.each(HOUSEHOLDS)('%s', (_name, o) => {
  const s = makeServer(o), empty = !!o.empty;

  it('is the same every time', () => { expect(make(o)).toEqual(make(o)); });
  it('net worth: children add up to the cent under every lens, both ways of cutting agree', () => {
    for (const by of ['kind', 'account'] as const) for (const n of F.worthNodes(F.worthTree(s, by))) if (n.children.length && n.level !== 'holding') for (const f of ['value', 'spendable'] as const) expect(c(n[f]), `${n.key} ${f}`).toBe(n.children.reduce((a, x) => a + c(x[f]), 0));
    for (const f of ['value', 'spendable'] as const) near(F.worthTree(s)[f], F.worthTree(s, 'account')[f]);
    expect(F.worthTree(s).spendable).toBeCloseTo(F.liquidAssets(s).total, 1);
    const ids = F.worthNodes(F.worthTree(s)).map((n) => n.key); expect(new Set(ids).size).toBe(ids.length);
  });
  it('holdings add up to their accounts', () => {
    for (const a of (s.peek<any[]>(K.accounts) ?? []).filter((x) => !x.archived)) near(F.holdings(s).filter((h) => h.accountKey === `fid:${a.id}`).reduce((n, h) => n + h.value, 0), F.fidelityAccountValue(s, a.id), 2);
    near(F.accountList(s).reduce((n, a) => n + a.value, 0), F.worthTree(s).value);
  });
  it('every measure is a number or null, and equals its terms', () => {
    for (const m of F.measures(s).values()) {
      if (m.value !== null) expect(Number.isFinite(m.value), m.id).toBe(true);
      if (m.value === null || !m.terms.length || m.terms.some((t) => t.value === null)) continue;
      const v = F.evalTerms(m.terms), tol = Math.max(m.unit === 'usd' ? 0.06 : 0.06, Math.abs(m.value) * (/^burn|^runway/.test(m.id) ? 0.01 : 1e-5)); expect(Math.abs(v - m.value), `${m.id} ${v} ${m.value}`).toBeLessThanOrEqual(tol);
    }
  });
  it('history: rows add up, the last point is today at live prices', () => {
    const h = F.worthHistory(s); if (empty) { expect(h).toEqual([]); return; }
    for (const p of h) { if (p.bank !== null) near(p.financial, p.retirement + p.brokerage + p.c529 + (p.bank ?? 0) + (p.cards ?? 0), 2); expect([p.financial, p.retirement, p.brokerage, p.c529, p.cash].every(Number.isFinite)).toBe(true); }
    const last = h.at(-1)!, t = F.worthTree(s), prop = t.children.filter((k) => k.key === 'home' || k.key === 'cars').reduce((n, k) => n + k.value, 0);
    expect(last).toMatchObject({ date: s.today, live: true }); near(last.financial, t.value - prop); for (let i = 1; i < h.length; i++) expect(h[i]!.date > h[i - 1]!.date).toBe(true);
    for (const x of F.historySegments(s)) expect(x.from <= x.to || x.kind === 'no-data', JSON.stringify(x)).toBe(true);
    const rolled = h.filter((p) => p.oldPlan > 0); if (rolled.length) expect(rolled.at(-1)!.date < s.today).toBe(true);
    for (const a of F.attributionWindows(s)) near(a.total, a.parts.reduce((n, p) => n + (p.value ?? 0), 0), 6);
    for (const a of F.accountNames(s)) { const x = F.accountHistory(s, a.key); if (x) for (const p of x.points) expect(Number.isFinite(p.value)).toBe(true); }
    for (const k of ['everything', 'spendable'] as const) F.dayChange(s, k);
    for (const sym of ['VTI', 'VXUS', 'FXAIX', 'NOPE']) { F.tickerDay(s, sym); F.tickerSeries(s, sym); }
    for (const m of F.marketResults(s)) near(m.market, m.appreciation + m.dividends);
  });
  it('spending: the tree, the parts, merchants and months agree with the ledger', () => {
    const sp = F.spending(s), led = s.ledger.filter((r) => r.flow === 'spending');
    for (const range of ['12m', 'ytd', 'all', sp.lastMonth, s.today.slice(0, 4)]) {
      const { start, end } = sp.range(range), want = 0 - led.filter((r) => r.date >= start && r.date <= end).reduce((n, r) => n + c(r.net_amount), 0), t = sp.tree(range), p = sp.parts(range);
      expect(c(t.total), range).toBe(want); expect(t.nodes.reduce((n, x) => n + c(x.total), 0)).toBe(want); expect(c(p.totals.total)).toBe(want); expect(sp.merchants(range).reduce((n, x) => n + c(x.total), 0)).toBe(want); expect(c(sp.totals(range).spending)).toBe(want);
      for (const n of t.nodes) { expect(sp.rows({ range, node: n.key }).reduce((a, r) => a + r.cents, 0), n.key).toBe(c(n.total)); for (const k of n.children ?? []) expect(Number.isFinite(k.total)).toBe(true); }
      expect(c(sp.uncategorized(range).total)).toBe(c(t.nodes.find((n) => n.key === 'uncategorized')?.total ?? 0));
    }
    const ms = sp.months(); for (const m of ms) { near(m.net, m.income + m.investment - m.spending - m.fees); sp.compare(m.month); sp.pace(m.month); }
    if (ms.length) { expect(ms.at(-1)!.month).toBe(s.today.slice(0, 7)); expect(ms.filter((m) => m.status === 'current' || m.status === 'empty').length).toBe(1); }
    sp.coverage(); sp.rhythm(); sp.strip('12m'); sp.refunds(); sp.biggest(); sp.paychecks(); for (const i of sp.incomeMonths('12m')) near(i.income, i.pay + i.retirement + i.benefits + i.other); expect(sp.range('ytd').start.slice(0, 4)).toBe(s.today.slice(0, 4));
  });
  it('ahead: nothing before today but what is awaited, totals agree, dates are real', () => {
    const a = F.ahead(s); for (const e of a.events) { expect(e.date >= s.today, e.id).toBe(true); expect(e.date).toMatch(/^\d{4}-\d\d-\d\d$/); expect(e.amount === null || Number.isFinite(e.amount)).toBe(true); } expect(new Set(a.events.map((e) => e.id)).size).toBe(a.events.length);
    expect(a.weeks.reduce((n, w) => n + w.events.length, 0)).toBe(a.events.length); for (const b of a.bills) expect(F.isBankDay(b.next.date) || b.onCard).toBe(true);
    expect(Number.isFinite(a.runway.average)).toBe(true); near(a.subscriptions.monthly, a.subscriptions.active.reduce((n, x) => n + x.monthly, 0)); F.drawdown(s, { spend: 4000 }); const p = F.projectionView(s, { monthly: 500 }); if (!empty && p) for (const x of p.scenarios) expect(x.points.length).toBe(21);
    const tl = F.timeline(s); for (let i = 1; i < tl.events.length; i++) expect(tl.events[i]!.date >= tl.events[i - 1]!.date).toBe(true);
    for (const n of [1, 3, 6, 12] as const) { const r = F.runway(s, { lookback: n }); if (!empty) expect(r.average).toBeCloseTo(s.peek<any>(F.burnKey(n)).monthly_burn, 1); }
  });
  it('health: a state for every feed', () => { for (const f of F.freshness(s).feeds) { expect(['ok', 'late', 'broken']).toContain(f.state); expect(f.ageDays === null || f.ageDays >= 0, f.id).toBe(true); } });
  it('tidy: the queue is the uncategorized money', () => {
    const td = F.tidy(s), q = td.queue('12m'); expect(c(q.total)).toBe(c(F.spending(s).uncategorized('12m').total)); for (const g of q.groups.slice(0, 8)) { const r = g.rule; if (r?.safe) expect(td.previewRule(r.pattern).rows.every((x) => x.merchantKey === g.key)).toBe(true); void g.suggestion; }
    td.batches(); td.questions(); td.pad(); td.mislabeled();
  });
  it('shows no name of a person, number of an account, phone or note', () => {
    const bad = /rivera|nair|sample|whitlow|juniper court deck|conf#|\b\d{7,}\b|INDN|PHONE NUMBER|FOLIO/i;
    for (const r of F.spending(s).raw) { expect(r.merchant).not.toMatch(bad); expect(r.detail).not.toMatch(bad); expect(r.description, r.raw).not.toMatch(bad); expect(r.merchant.trim()).not.toBe(''); if (/zelle/i.test(r.raw)) expect(r.person).toBe(true); }
    for (const e of F.timeline(s).events) expect(`${e.title} ${e.detail}`).not.toMatch(bad);
  });
});

describe('time', () => {
  it('one household living through four years: no day throws', () => {
    const s = makeServer({ busy: true });
    for (let day = '2026-12-01'; day < '2030-01-01'; day = F.addDays(day, 13)) { s.setToday(day); F.worthTree(s); F.worthHistory(s); F.spending(s).months(); F.ahead(s); F.freshness(s); F.tidy(s).queue(); expect(F.measureValue(s, 'everything')).not.toBeNaN(); }
  });
  it('growth windows follow the day and are never refused by the API', () => {
    for (const today of ['2026-12-01', '2027-01-01', '2027-01-02', '2027-04-01', '2028-02-29', '2028-03-31']) { const ws = F.growthWindows(today, '2024-03-05'); for (const w of ws) { expect(w.end > w.start).toBe(true); expect(w.start >= '2024-03-05').toBe(true); expect(w.end <= today).toBe(true); } const ids = ws.map((w) => `${w.start}|${w.end}`); expect(new Set(ids).size).toBe(ids.length); if (today.slice(5) !== '01-01') expect(ws.some((w) => w.kind === 'ytd')).toBe(true); }
    expect(F.growthWindows('2027-01-01', undefined)).toEqual([]);
  });
  it('days in New York across clock changes', () => { expect(F.etDay(Date.parse('2027-03-14T04:30:00Z'))).toBe('2027-03-13'); expect(F.etDay(Date.parse('2027-03-15T03:30:00Z'))).toBe('2027-03-14'); expect(F.etDay(Date.parse('2027-11-07T03:59:00Z'))).toBe('2027-11-06'); expect(F.etDay('2027-11-08T04:59:00')).toBe('2027-11-07'); expect(F.daysBetween('2027-03-13', '2027-03-15')).toBe(2); expect(F.addMonths('2027-01-31', 1)).toBe('2027-02-28'); expect(F.addMonths('2028-02-29', 12)).toBe('2029-02-28'); });
  it('the day rolls over for every selector', () => { const s = makeServer(); const a = F.spending(s).months().at(-1)!.month; s.setToday('2027-01-03'); expect(F.spending(s).months().at(-1)!.month).toBe('2027-01'); expect(a).toBe('2026-12'); });
  it('bank days', () => { expect(F.isBankDay('2026-12-25')).toBe(false); expect(F.onOrAfterBankDay('2026-12-25')).toBe('2026-12-28'); expect(F.onOrBeforeBankDay('2027-01-31')).toBe('2027-01-29'); expect(F.bankHolidays(2034).has('2034-01-02')).toBe(true); });
});

describe('projection', () => {
  it('compounds by class, contributions at year end', () => {
    const r = F.projectScenario({ starting_value: 300, starting_allocation: { equity: 100, cash: 100, other: 100 } }, { equity_return: 0.1, bond_return: 0, cash_yield: 0.05 }, { years: 2, monthly_contribution: 1 });
    expect(r.points.map((p: any) => p.value)).toEqual([300, 327, 356.45]); expect(r.points[2]).toMatchObject({ contributions_cumulative: 24, growth_cumulative: 32.45 });
  });
  it('runs backwards', () => { const s = makeServer(); for (const interest of [false, true]) { const spend = F.spendForRunway(s, 30, { interest })!, r = F.runway(s, { spend }); expect(interest ? r.withInterest.months : r.months).toBeCloseTo(30, 0); } });
});

describe('a demo state', () => {
  it('empty, stale', () => { const s = makeServer(); s.setMode('empty'); expect(F.worthTree(s).value).toBe(0); expect(F.measureValue(s, 'everything')).toBe(null); F.ahead(s); F.tidy(s).questions(); s.setMode('stale'); expect(F.freshness(s).feeds.filter((f) => f.kind === 'bank').every((f) => f.state !== 'ok')).toBe(true); s.setMode('normal'); expect(F.worthTree(s).value).toBeGreaterThan(0); });
});
