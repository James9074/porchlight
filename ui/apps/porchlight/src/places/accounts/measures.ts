/** This place's own measures: every account, holding and group figure on these screens opens like the rest. Ids are prefixed pl. */
import { registerMeasures, accountList, holdings, monthlyDrift, type Measure, type Term, type MockServer } from '@fm/data';
export type GroupId = 'cards' | 'bank' | 'invest' | 'property' | 'loans';
const r2 = (n: number): number => Math.round((n + Number.EPSILON * Math.sign(n)) * 100) / 100;
const sum = (xs: readonly number[]): number => r2(xs.reduce((a, b) => a + b, 0));
const M = (m: Omit<Measure, 'unit'> & { unit?: Measure['unit'] }): Measure => ({ unit: 'usd', ...m });
const plus = (label: string, v: number | null, measureId?: string): Term => (v !== null && v < 0 ? { label, value: -v, op: '−', unit: 'usd', measureId } : { label, value: v, op: '+', unit: 'usd', measureId });

function provide(s: MockServer): Measure[] {
  const out: Measure[] = [], list = accountList(s), hs = holdings(s), hk = new Map(hs.map((h) => [h.key, h]));
  for (const h of hs) {
    out.push(M({ id: `pl.hold.${h.key}`, label: h.label, value: h.value, basis: h.account.full, asOf: h.priceAsOf, terms: [{ label: h.cash ? 'Balance' : 'Units', value: h.units, op: '+', unit: 'shares' }, { label: 'Price', value: h.price, op: '×', unit: 'price' }], source: ['/accounts', '/intraday'] }));
    if (h.gain !== null && h.cost !== null && !h.cash) out.push(M({ id: `pl.gain.${h.key}`, label: 'Gain', value: h.gain, basis: h.costDerived ? 'Cost rebuilt from activity' : 'Over cost', asOf: h.priceAsOf, terms: [{ label: 'Value', value: h.value, op: '+', unit: 'usd', measureId: `pl.hold.${h.key}` }, { label: 'Cost', value: h.cost, op: '−', unit: 'usd' }], source: ['/accounts', '/activities'] }));
  }
  for (const a of list) {
    const terms = a.parts.map((p): Term => { const id = `${a.key}/${p.symbol ?? ''}`; return plus(p.label, p.value, hk.has(id) ? `pl.hold.${id}` : a.group === 'home' ? (p.key.endsWith('mortgage') ? 'home.mortgage' : 'home.value') : undefined); });
    out.push(M({ id: `pl.acct.${a.key}`, label: a.name.full, value: a.value, basis: a.group === 'cards' ? 'Owed' : a.group === 'home' ? 'Value less mortgage' : a.group === 'cars' || a.group === 'other' ? 'Kept by hand' : 'Balance', asOf: a.asOf, stale: a.stale, terms: terms.length > 1 || terms[0]?.measureId ? terms : [], source: a.key.startsWith('sf') ? ['/simplefin/accounts'] : a.key.startsWith('asset') ? ['/manual-assets'] : ['/accounts', '/intraday'] }));
  }
  const group = (id: GroupId, label: string, terms: Term[], asOf: string | null = s.today) => { if (terms.length) out.push(M({ id: `pl.grp.${id}`, label, value: sum(terms.map((t) => (t.op === '−' ? -(t.value ?? 0) : t.value ?? 0))), basis: 'Added up', asOf, terms, source: ['/accounts', '/simplefin/accounts', '/manual-assets'] })); };
  const of = (...g: string[]) => list.filter((a) => g.includes(a.group));
  const t = (a: (typeof list)[number]) => plus(a.name.full, a.value, `pl.acct.${a.key}`);
  group('bank', 'Cash', of('bank').map(t)); group('cards', 'Credit cards', of('cards').map(t)); group('invest', 'Investments', of('brokerage', 'retirement', '529').map(t));
  const parts = of('home', 'cars', 'other').flatMap((a) => a.parts.map((p) => ({ a, p })));
  group('property', 'Property', parts.filter((x) => x.p.value >= 0).map(({ a, p }) => plus(a.name.full, p.value, a.group === 'home' ? 'home.value' : `pl.acct.${a.key}`)));
  group('loans', 'Loans', parts.filter((x) => x.p.value < 0).map(({ a, p }) => plus(a.group === 'home' ? 'Mortgage' : `${a.name.full}, ${p.label}`, p.value, a.group === 'home' ? 'home.mortgage' : undefined)));
  const d = monthlyDrift(s);
  out.push(M({ id: 'pl.drift', label: 'Net without markets, a month', value: d.net, basis: `${d.lookback} months, interest at today’s balance`, asOf: s.today, estimate: true, terms: [plus('Pay', d.income.pay), plus('401(k)', d.income.retirement), plus('Other income', d.income.other), plus('Dividends', d.dividends), plus('Interest now', d.interestNow), plus('Spending', d.spending)], source: ['/cashflow/net', '/cash-drag'] }));
  return out;
}
registerMeasures(provide);
