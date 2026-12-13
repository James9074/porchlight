/** What has come in leaves no row behind that still waits for it. */
import { describe, expect, it } from 'vitest';
import { make, type MakeOptions } from '../../../fixtures/make';
import * as F from './index';
import { K, type FinanceData } from './keys';
import { FinanceServer } from './server';

// the payday of Nov 30: the brokerage had it on the 27th, the rest came on the 30th
const DAY = '2026-12-01', O: MakeOptions = { today: DAY, busy: true };
const at = (o: MakeOptions, change?: (d: FinanceData) => void) => { const d = make(o); change?.(d); return new FinanceServer(d); };
const isPlan = (r: any) => r.reason === 'retirement_contribution' && r.date === '2026-11-30', isBank = (r: any) => /NORTHWIND CO DES:PAYROLL/.test(r.description) && r.date === '2026-11-30';
const without = (d: FinanceData, f: (r: any) => boolean) => { const gone = d.ledger.filter(f); expect(gone.length).toBe(1); d.ledger = d.ledger.filter((r) => !f(r)); const id = gone[0]!.row_id; if (gone[0]!.source === 'simplefin') d.tx = d.tx.filter((t) => t.id !== id); else d.activities = d.activities.filter((a) => a.id !== id); return gone[0]! as any; };
const waits = (s: FinanceServer) => F.ahead(s).awaiting.filter((e) => e.kind === 'payday' || e.kind === 'interest');

describe('a paycheck', () => {
  it('that is all in leaves nothing', () => { const s = at(O); expect(waits(s)).toEqual([]); expect(F.paydays(s).some((p) => p.awaiting)).toBe(false); });
  it('whose plan part is out is a 401(k) contribution, not a paycheck of $0, and no cash', () => {
    const s = at(O, (d) => { without(d, isPlan); }), [e, ...more] = waits(s); expect(more).toEqual([]); expect(e).toMatchObject({ title: '401(k) contribution', amount: 410, cash: false, detail: '', awaiting: true, date: '2026-11-30' });
    for (const x of F.aheadEvents(s)) if (x.title === 'Paycheck') expect(x.amount!).toBeGreaterThan(1);
    const c = F.coverage(s), full = F.coverage(at(O)); for (const a of c.accounts) expect(a.expectedIn).toBe(full.accounts.find((x) => x.account.key === a.account.key)!.expectedIn);
  });
  it('whose checking part is out waits for that', () => { const s = at(O, (d) => { without(d, isBank); }), [e] = waits(s); expect(e).toMatchObject({ title: 'Paycheck', detail: 'rest', amount: 900, cash: true }); });
  it('is in when that part came under another name, and a little off', () => {
    for (const off of [0, 0.37, -22]) { const s = at(O, (d) => { const r = without(d, isBank); const id = 99_001; d.ledger.push({ ...r, key: 'simplefin:' + id, row_id: id, date: '2026-12-01', description: 'NW SERVICES DES:DIR DEP ID:0012345 CCD', amount: r.amount + off, net_amount: r.amount + off, flow: 'unclassified', reason: 'bank_inflow_unknown' }); d.ledger.sort((a, b) => b.date.localeCompare(a.date)); }); expect(waits(s), String(off)).toEqual([]); }
    // another sum is something else
    const s = at(O, (d) => { const r = without(d, isBank); d.ledger.unshift({ ...r, key: 'simplefin:99002', row_id: 99_002, date: '2026-12-01', description: 'REFUND DES:X ID:1 CCD', amount: 300, net_amount: 300, flow: 'unclassified', reason: 'bank_inflow_unknown' }); }); expect(waits(s).length).toBe(1);
  });
  it('a few cents are no remainder', () => { const s = at(O, (d) => { without(d, isBank); for (const r of d.ledger) if (/NORTHWIND CO DES:PAYROLL/.test(r.description)) { r.amount = 0.02; r.net_amount = 0.02; } for (const t of d.tx) if (/NORTHWIND CO DES:PAYROLL/.test(t.description)) t.amount = 0.02; }); expect(waits(s)).toEqual([]); });
  it('that came a day early is not expected again', () => {
    const s = at({ today: '2026-12-15', busy: true }, (d) => { for (const r of d.ledger) if (r.reason === 'payroll_into_brokerage' && r.date === '2026-12-15') r.date = '2026-12-14'; for (const a of d.activities) if (/NORTHWIND PAYROLL/.test(a.description ?? '') && a.trade_date === '2026-12-15') a.trade_date = '2026-12-14'; d.ledger.sort((a, b) => b.date.localeCompare(a.date)); });
    expect(F.paydays(s).filter((p) => !p.awaiting && p.payDate <= '2026-12-16')).toEqual([]); expect(F.paydays(s).some((p) => p.payDate === '2026-12-31')).toBe(true);
  });
});

describe('the rhythm of pay', () => {
  const back = (n: number, f: (i: number) => string) => Array.from({ length: n }, (_, i) => f(i));
  it('every week or two, moved by a holiday', () => { const w = back(8, (i) => F.addDays('2026-12-18', -14 * i)); expect(F.payRhythm(w)).toEqual({ every: 14, from: '2026-12-18' }); expect(F.payDays(F.payRhythm(w)!, '2026-12-19', '2027-01-10')).toEqual(['2026-12-31', '2027-01-15']); expect(F.payRhythm(back(8, (i) => F.addDays('2026-12-18', -7 * i)))).toMatchObject({ every: 7 }); });
  it.each([[[15, 31]], [[1, 15]], [[5, 20]], [[25]], [[31]], [[1]]])('on days %j of the month', (days) => { const ds = F.payDays({ days }, '2025-10-10', '2026-12-10').filter((d) => d <= '2026-12-10').sort().reverse(); expect(F.payRhythm(ds)).toEqual({ days }); });
  it('none, when there is none', () => { expect(F.payRhythm(['2026-12-01', '2026-11-30', '2026-06-02', '2026-01-09', '2025-03-01'])).toBe(null); expect(F.payRhythm(['2026-12-01', '2026-11-15'])).toBe(null); });
  it('pay into checking alone is one leg and the plan', () => { const [p] = F.paydays(at({ today: DAY })); expect(p).toMatchObject({ date: '2026-12-15', cash: 3914.27, retirement: 410, awaiting: false }); expect(p!.legs.map((l) => l.account.key)).toEqual(['sf:21', 'fid:12']); expect(F.paydays(at(O))[0]).toMatchObject({ cash: 3914.27, retirement: 410 }); });
});

describe('a bill', () => {
  const late = (d: FinanceData, label: string, day: string) => { const bills = d.get[K.bills].bills, b = bills.find((x: any) => x.merchant_label === label)!; bills.unshift({ ...b, predicted_date: day, overdue: true, last_actual_date: F.addMonths(day, -1) }); d.ledger = d.ledger.filter((r) => !(r.date > F.addDays(day, -6) && r.description.includes(label.toUpperCase()))); d.tx = d.tx.filter((t) => !(t.posted.slice(0, 10) > F.addDays(day, -6) && t.description.includes(label.toUpperCase()))); };
  const post = (d: FinanceData, like: string, x: { date: string; amount: number; description: string }) => { const r = d.ledger.find((q) => q.description.includes(like))!; d.ledger.unshift({ ...r, key: 'simplefin:99100', row_id: 99_100, net_amount: x.amount, ...x }); d.tx.unshift({ ...d.tx.find((t) => t.id === r.row_id)!, id: 99_100, posted: x.date + 'T12:00:00', payee: x.description, amount: x.amount, description: x.description }); };
  const T0 = '2026-12-20', names = (s: FinanceServer) => F.aheadEvents(s).filter((e) => e.date < T0 && (e.kind === 'bill' || e.kind === 'subscription')).map((e) => e.title);
  it('whose day has come waits for its feed', () => { expect(names(at({ today: T0 }, (d) => late(d, 'City Water', '2026-12-18')))).toEqual(['City Water']); });
  it('that came under another name at its amount, or under its name at a little other amount, is in', () => {
    expect(names(at({ today: T0 }, (d) => { late(d, 'City Water', '2026-12-18'); post(d, 'CITY WATER', { date: '2026-12-18', amount: -58.1, description: 'PAYPAL CITY WATER DEPT' }); }))).toEqual([]);
    expect(names(at({ today: T0 }, (d) => { late(d, 'City Water', '2026-12-18'); post(d, 'CITY WATER', { date: '2026-12-19', amount: -60.2, description: 'CITY WATER DES:UTIL BILL ID:4400221177 INDN:JANE Q SAMPLE CO ID:1122334455 WEB' }); }))).toEqual([]);
  });
  it('is not paid by something else', () => {
    expect(names(at({ today: T0 }, (d) => { late(d, 'City Water', '2026-12-18'); post(d, 'CITY WATER', { date: '2026-12-18', amount: -58.1, description: 'RIVER GAS DES:BILL ID:1 INDN:JANE Q SAMPLE CO ID:2 PPD' }); }))).toEqual(['City Water']);
    expect(names(at({ today: T0 }, (d) => { late(d, 'City Water', '2026-12-18'); post(d, 'CITY WATER', { date: '2026-12-18', amount: -12, description: 'CITY WATER DES:UTIL BILL ID:4400221177 INDN:JANE Q SAMPLE CO ID:1122334455 WEB' }); }))).toEqual(['City Water']);
  });
  it('one row pays one bill', () => { const s = at({ today: T0 }, (d) => { late(d, 'City Water', '2026-12-18'); d.get[K.bills].bills.unshift({ ...d.get[K.bills].bills[0], merchant_label: 'City Water North' }); post(d, 'CITY WATER', { date: '2026-12-18', amount: -58.1, description: 'PAYPAL CITY WATER DEPT' }); }); expect(names(s).length).toBe(1); });
});

describe('interest and dividends', () => {
  it('paid on the first days of a month are the month before\'s, and the new month is still to come', () => {
    const s = at({ today: '2026-12-02' }, (d) => { for (const r of d.ledger) if (r.flow === 'investment_income' && r.date === '2026-11-30') r.date = '2026-12-01'; d.ledger.sort((a, b) => b.date.localeCompare(a.date)); }), xs = F.aheadEvents(s).filter((e) => e.kind === 'interest' && e.account?.kind === 'cash'); expect(xs.some((e) => e.awaiting)).toBe(false); expect(xs[0]!.date).toBe('2026-12-31');
  });
  it('a month that is not in yet waits once', () => { const s = at({ today: '2026-12-02' }, (d) => { d.ledger = d.ledger.filter((r) => !(r.flow === 'investment_income' && r.date === '2026-11-30')); }), xs = F.aheadEvents(s).filter((e) => e.kind === 'interest' && e.account?.kind === 'cash' && e.awaiting); expect(xs.length).toBe(1); });
});
