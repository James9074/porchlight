/** Figures that were once wrong with live data: a day that is not like the others, a feed that is quiet, an answer that is missing. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FakeApi } from '../../../fixtures/api';
import { make, type MakeOptions } from '../../../fixtures/make';
import * as F from './index';
import { growthKey, K, tickerKey } from './keys';
import { LiveServer } from './live';
import { FinanceServer } from './server';
import type { FinanceData } from './keys';

const DAY = '2026-12-08';
const household = (o: MakeOptions, change?: (d: FinanceData) => void) => { const d = make(o); change?.(d); return new FinanceServer(d); };
const loose = (s: FinanceServer) => F.holdings(s).filter((h) => h.label === 'Not itemized').map((h) => h.value);
const total = (s: FinanceServer) => F.measureValue(s, 'everything')!;
const liveSum = (s: FinanceServer) => s.peek<any>(K.intraday).by_account.reduce((n: number, a: any) => n + a.live_value, 0);

describe('what the accounts are worth', () => {
  const ok = household({ today: DAY });
  it('is the live value also when no session is named, or the night wrote no row', () => {
    const a = household({ today: DAY }, (d) => { d.get[K.intraday].session_date = null; d.get[K.intraday].priced_today = false; });
    const b = household({ today: DAY }, (d) => { d.networth.pop(); for (const k of Object.keys(d.series)) if (k.startsWith('networth_')) d.series[k] = d.series[k]!.filter((r: any) => r.date < DAY); });
    for (const s of [a, b]) { expect(F.accountList(s).filter((x) => x.key.startsWith('fid:')).reduce((n, x) => n + x.value, 0)).toBeCloseTo(liveSum(s), 1); expect(loose(s)).toEqual(loose(ok)); expect(F.dayChange(s, 'everything').base).toBeCloseTo(total(s) - F.dayChange(s, 'everything').value!, 2); }
    expect(total(a)).toBeCloseTo(total(ok), 2);
  });
  it('a fund estimated by an ETF: its move is in the account, in the day and in the holding, and says estimated', () => {
    const pct = 1.2, s = household({ today: DAY }, (d) => {
      const i = d.get[K.intraday], f = i.by_symbol.find((x: any) => x.symbol === 'FXAIX'), a = i.by_account.find((x: any) => x.account_id === 12), units = d.get[K.accounts].find((x: any) => x.id === 12).positions[0].units, c = Math.round(units * f.price * pct) / 100;
      Object.assign(f, { open: f.price, previous_close: f.price, change: f.price * (pct / 100), change_pct: pct, value_change: c, proxy_symbol: 'IWF' }); Object.assign(a, { live_value: Math.round((units * f.price + c) * 100) / 100, change: c, estimated_value: units * f.price }); i.total_change += c;
    });
    const h = F.holdings(s).find((x) => x.symbol === 'FXAIX')!; expect(h.estimated).toBe(true); expect(h.pending).toBe(false); expect(h.dayPct).toBeCloseTo(pct, 2); expect(h.day).toBeGreaterThan(0); expect(loose(s)).toEqual(loose(ok));
    expect(F.measureValue(s, 'day.401k')).toBeCloseTo(h.day!, 1); expect(F.dayChange(s, 'everything').value!).toBeCloseTo(s.peek<any>(K.intraday).total_change, 0); expect(F.tickerDay(s, 'FXAIX')).toMatchObject({ changePct: pct });
  });
  it('one price and one move per ticker, also when /ticker is from another moment', () => {
    const s = household({ today: DAY }, (d) => {
      const i = d.get[K.intraday], v = i.by_symbol.find((x: any) => x.symbol === 'VTI'); v.price *= 1.02; v.change = v.price - v.previous_close;
    });
    const h = F.holdingsBySymbol(s).find((x) => x.symbol === 'VTI')!, t = F.tickerDay(s, 'VTI')!;
    expect(t.price).toBeCloseTo(h.price, 6); expect(t.changePct).toBeCloseTo(h.dayPct!, 2);
    for (const x of F.tickerSeries(s, 'VTI')) expect(x.points.at(-1)!.y).toBe(t.price);
    expect(t.session).toEqual([]); expect(t.high).toBe(null); // bars of another moment are not drawn to this price
  });
});

describe('history', () => {
  const at = (s: FinanceServer, day: string) => F.worthHistory(s, { live: false }).find((p) => p.date === day)!;
  it('a day with a bank row and no brokerage row is like the day before it', () => {
    const gone = ['2026-12-06', DAY], s = household({ today: DAY }, (d) => {
      for (const id of [11, 12, 13, 14, 15]) d.series['networth_' + id] = (d.series['networth_' + id] ?? []).filter((r: any) => !gone.includes(r.date));
      // as the API carries them
      for (const day of gone) { const n = d.networth.findIndex((r) => r.date === day), p = d.networth[n - 1]!, r = d.networth[n]!; d.networth[n] = { ...p, date: day, simplefin_assets: r.simplefin_assets, simplefin_liabilities: r.simplefin_liabilities, total: p.total - p.simplefin_assets - p.simplefin_liabilities + r.simplefin_assets + r.simplefin_liabilities, cash: p.cash - p.simplefin_assets + r.simplefin_assets }; }
    });
    for (const day of gone) { const a = at(s, day), b = at(s, F.addDays(day, -1)); expect(a.oldPlan).toBe(b.oldPlan); expect(a.brokerage).toBe(b.brokerage); expect(a.c529).toBe(b.c529); expect(a.cash).toBeGreaterThan(0); }
    expect(F.historySegments(s).filter((x) => x.part === 'cash' && x.from >= '2026-12-01')).toEqual([]);
  });
  it('an archived account whose rows stopped is out of every day, not only until they stopped', () => {
    const s = household({ today: DAY }, (d) => { d.get[K.accounts].find((x: any) => x.id === 13).archived = true; const rows = d.series['networth_13']!, last = rows.find((r: any) => r.date === '2026-11-20')!.total; for (const r of d.networth) { const was = rows.find((x: any) => x.date === r.date)?.total; if (r.date > '2026-11-20' && was !== undefined) { r.total += last - was; r.brokerage_retirement += last - was; } } d.series['networth_13'] = rows.filter((r: any) => r.date <= '2026-11-20'); });
    const a = at(s, '2026-11-20'), b = at(s, '2026-11-21'); expect(Math.abs(b.retirement - a.retirement)).toBeLessThan(3000); expect(Math.abs(b.financial - a.financial)).toBeLessThan(30_000);
  });
});

describe('how old a feed is', () => {
  it('trading days know the holidays of the exchange', () => {
    for (const d of ['2026-11-26', '2026-12-25', '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31', '2027-06-18', '2027-07-05', '2028-04-14', '2026-07-03']) expect(F.isTradingDay(d), d).toBe(false);
    for (const d of ['2026-10-12', '2026-11-11', '2027-03-25', '2028-01-03', '2021-12-31', '2026-11-27']) expect(F.isTradingDay(d), d).toBe(true);
    expect(F.tradingDays('2026-11-25', '2026-11-27')).toBe(1);
  });
  it('nothing is late on the morning after a holiday, nor when Fidelity simply had no activity', () => {
    for (const today of ['2026-11-27', '2026-12-28', '2027-01-19', '2027-02-16']) {
      const s = household({ today }, (d) => { d.activities = d.activities.filter((a) => a.trade_date <= F.addDays(today, -8)); d.get[K.stats].last_synced = today + 'T06:00:10'; const prev = [1, 2, 3, 4].map((n) => F.addDays(today, -n)).find(F.isTradingDay)!; d.get[K.intraday].session_date = prev; });
      expect(F.feedOf(s, 'fid:11')!.state, today).toBe('ok'); for (const f of F.freshness(s).feeds.filter((x) => x.kind === 'price' && x.id !== 'price:FXAIX')) expect(f.state, `${today} ${f.id}`).not.toBe('late');
    }
  });
  it('a sync that stopped, or a connection that was turned off, is', () => {
    const at = (back: number, off = false) => F.feedOf(household({ today: DAY }, (d) => { d.get[K.stats].last_synced = F.addDays(DAY, -back) + 'T06:00:00'; d.get[K.connections][0].disabled = off; }), 'fid:11')!.state;
    expect([at(0), at(1), at(3), at(9), at(0, true)]).toEqual(['ok', 'ok', 'late', 'broken', 'broken']);
  });
  it('an evening balance is of that evening', () => {
    const s = household({ today: DAY }, (d) => { for (const a of d.get[K.sfAccounts]) a.balance_date = '2026-12-09T01:30:00'; }), c = F.cardsOwed(s)[0]!;
    expect(c.asOf).toBe(DAY); expect(c.ageDays).toBe(0); expect(F.coverage(s).accounts.filter((a) => a.account.key.startsWith('sf:')).every((a) => a.asOf === DAY)).toBe(true); expect(F.feedOf(s, c.key)!.lastData).toBe(DAY);
  });
});

describe('the year turns', () => {
  const pays = (today: string) => F.paydays(household({ today, busy: true }, (d) => { for (const r of d.ledger) if (r.reason === 'payroll_into_brokerage' && +r.date.slice(5, 7) >= 7) { r.amount += 600; r.net_amount += 600; } })).filter((p) => !p.awaiting);
  it('paydays of a new year look at the same month last year until the year has its own', () => {
    const jan = (t: string) => pays(t).find((p) => p.payDate.startsWith('2027-01-15'))!.legs[0]!.amount; expect(jan('2027-01-02')).toBe(jan('2026-12-29'));
    expect(pays('2027-02-10').find((p) => p.payDate >= '2027-02-12')!.basis).toContain('Same month last year'); expect(pays('2027-03-20')[0]!.basis).toContain('last 6');
  });
  it('the last day of a short month is compared with whole months, as its pace is', () => {
    const sp = F.spending(household({ today: '2027-02-28' })), c = sp.compare('2027-02'); expect(c.total.usual!.median).toBeCloseTo(sp.compare('2027-02', { throughDay: 31 }).total.usual!.median, 2);
    const early = F.spending(household({ today: '2027-02-27' })).compare('2027-02'); expect(early.throughDay).toBe(27);
  });
});

describe('a page left open', () => {
  let clock = 0;
  const ET = (d: string, h: number) => Date.parse(`${d}T${String(h).padStart(2, '0')}:00:00-05:00`);
  beforeEach(() => { vi.useFakeTimers({ now: 0, toFake: ['setTimeout', 'clearTimeout', 'Date'] }); });
  afterEach(() => vi.useRealTimers());
  const tick = async (ms: number) => { for (let left = ms; left > 0; left -= 20_000) { const x = Math.min(left, 20_000); clock += x; await vi.advanceTimersByTimeAsync(x); } };
  const boot = async (day: string, h: number, o: MakeOptions = {}) => { clock = ET(day, h); vi.setSystemTime(clock); const api = new FakeApi({ today: day, ...o }), page = new EventTarget(), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [page], store: null }); await s.boot(); s.start(); await tick(90_000); return { api, s, page }; };
  it('overnight the headline does not go back a day', async () => {
    const { api, s } = await boot(DAY, 21), next = '2026-12-09', before = total(s), loose0 = loose(s); await tick(3 * 3600_000 + 600_000); expect(total(s)).toBeCloseTo(before, 1);
    // the night job: the day's rows at the day's close, the next day's rows the same
    const live: any = api.data.get[K.intraday]; for (const a of live.by_account) { const x = api.data.series['networth_' + a.account_id]!; x.at(-1)!.total = a.live_value; x.push({ date: next, total: a.live_value }); }
    const n = api.data.networth, last = n.at(-1)!, sum = live.by_account.reduce((x: number, a: any) => x + a.live_value, 0), old = last.brokerage_retirement + last.brokerage_taxable, acc = Object.fromEntries(live.by_account.map((a: any) => [a.account_id, a.live_value])), fix = { ...last, total: last.total - old + sum, brokerage_retirement: acc[12] + acc[13], brokerage_taxable: acc[11] + acc[14], equity: last.equity + sum - old }; n[n.length - 1] = fix; n.push({ ...fix, date: next });
    for (const wait of [1.4, 6]) { await tick(wait * 3600_000); expect(total(s)).toBeCloseTo(before, 1); expect(loose(s)).toEqual(loose0); expect(F.historySegments(s).filter((x) => x.part === 'cash' && x.to >= DAY)).toEqual([]); expect(F.worthHistory(s, { live: false }).at(-1)!.date).toBe(next); }
    s.stop();
  }, 60_000);
  it('a quote service that stops answering leaves no old price beside the live ones', async () => {
    const { api, s } = await boot(DAY, 10); api.fail(/GET \/ticker\/VTI$/, 404, { times: 9999, detail: 'Quote not available' }); const v = api.data.get[K.intraday].by_symbol.find((x: any) => x.symbol === 'VTI'), a = api.data.get[K.intraday].by_account.find((x: any) => x.account_id === 11); const was = v.price; v.price *= 1.02; v.change = v.price - v.previous_close; a.live_value += 148.2 * (v.price - was);
    await tick(45 * 60_000); expect(s.peek(tickerKey('VTI'))).toBe(undefined); expect(F.tickerDay(s, 'VTI')!.price).toBeCloseTo(v.price, 6); expect(F.tickerDay(s, 'VTI')!.changePct).toBeCloseTo((v.change / v.previous_close) * 100, 2); s.stop();
  }, 60_000);
  it('a month that has just ended is read again while the night job may still rewrite it', async () => {
    const { api, s } = await boot('2026-11-30', 21), key = growthKey('2026-11-01', '2026-11-30'), g = { ...(api.data.get[growthKey('2026-10-01', '2026-10-31')] as any), start_date: '2026-11-01', end_date: '2026-11-30', appreciation: 1000, dividend_income: 0 };
    api.data.get[key] = g; await tick(3 * 3600_000 + 600_000); expect(F.marketResult(s, '2026-11')!.market).toBe(1000); api.data.get[key] = { ...g, appreciation: -4000 }; await tick(3600_000); await s.refresh(); await tick(60_000); expect(F.marketResult(s, '2026-11')!.market).toBe(-4000); s.stop();
  }, 60_000);
  it.each(['2024', '2023'])('a page of earlier rows that failed is read later (%s)', async (year) => {
    const { api, s } = await (async () => { clock = ET(DAY, 14); vi.setSystemTime(clock); const api = new FakeApi({ today: DAY, years: 4 }); api.fail(new RegExp(`GET /activities\\?start=${year}`), 503, { times: 3 }); const s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [], store: null }); await s.boot(); await tick(120_000); return { api, s }; })();
    expect(s.activities.length).toBeLessThan(api.data.activities.length); await s.refresh(); await tick(60_000); await s.refresh(); await tick(60_000); expect(s.activities.length).toBe(api.data.activities.length); expect(s.ledger.length).toBe(api.data.ledger.length);
    api.calls = []; await s.refresh(); await tick(60_000); expect(api.count(new RegExp(`start=${year}`))).toBe(0); s.stop();
  }, 60_000);
});
