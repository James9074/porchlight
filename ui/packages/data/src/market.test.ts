/** The market clock: every hour of a day, and answers that do not agree, on made-up prices. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FakeApi } from '../../../fixtures/api';
import { make, type MakeOptions } from '../../../fixtures/make';
import { CLOCK_DAYS } from '../../../fixtures/market';
import * as F from './index';
import { historyKey, K, tickerKey, type FinanceData } from './keys';
import { LiveServer } from './live';
import { FinanceServer } from './server';

const at = (o: MakeOptions, change?: (d: FinanceData) => void) => { const d = make(o); change?.(d); return new FinanceServer(d, { now: () => d.nowMs! }); };
const SYMBOLS = ['VTI', 'VXUS'];

describe('the calendar', () => {
  it('knows half days', () => {
    for (const d of ['2026-11-27', '2026-12-24', '2025-07-03', '2024-07-03', '2027-11-26', '2028-07-03']) expect(F.isHalfDay(d), d).toBe(true);
    for (const d of ['2026-11-26', '2026-11-25', '2027-12-24', '2026-07-03', '2027-07-02', '2026-12-23', '2026-11-20', '2022-12-24']) expect(F.isHalfDay(d), d).toBe(false);
  });
  it('knows the hours, summer and winter', () => {
    const h = (d: string) => { const x = F.sessionHours(d); return [new Date(x.open).toISOString().slice(11, 16), new Date(x.close).toISOString().slice(11, 16)]; };
    expect(h('2026-12-09')).toEqual(['14:30', '21:00']); expect(h('2027-07-01')).toEqual(['13:30', '20:00']); expect(h('2026-12-24')).toEqual(['14:30', '18:00']); expect(h('2027-03-15')).toEqual(['13:30', '20:00']); expect(h('2026-11-02')).toEqual(['14:30', '21:00']);
    expect(F.sessionBefore('2026-12-14')).toBe('2026-12-11'); expect(F.sessionBefore('2026-11-27')).toBe('2026-11-25'); expect(F.sessionBefore('2027-03-29')).toBe('2027-03-25');
  });
  it('knows the phase of any minute', () => {
    const p = (d: string, h: number, m = 0) => F.phaseAt(F.etTime(d, h, m));
    expect([p('2026-12-09', 3, 59), p('2026-12-09', 4), p('2026-12-09', 9, 29), p('2026-12-09', 9, 30), p('2026-12-09', 15, 59), p('2026-12-09', 16), p('2026-12-09', 19, 59), p('2026-12-09', 20)]).toEqual(['closed', 'pre', 'pre', 'open', 'open', 'after', 'after', 'closed']);
    expect([p('2026-12-24', 12, 59), p('2026-12-24', 13), p('2026-12-24', 17)]).toEqual(['open', 'after', 'closed']); expect([p('2026-12-25', 11), p('2026-12-12', 11), p('2027-03-26', 11)]).toEqual(['closed', 'closed', 'closed']);
  });
  it('every state of the API has a word', () => { for (const k of ['PRE', 'REGULAR', 'POST', 'POSTPOST', 'PREPRE', 'CLOSED']) expect(F.MARKET_STATE_NAMES[k]).toMatch(/^(Pre-market|Open|After hours|Closed)$/); expect(Object.values(F.MARKET_WORD)).toEqual(['Pre-market', 'Market open', 'After hours', 'Market closed']); });
});

describe('the figures of a day', () => {
  const day = '2026-12-09', t = F.etTime(day, 9, 35), q = (o: object) => ({ symbol: 'VTI', price: 50, open: 50.2, day_low: 49.5, day_high: 50.6, intraday: [{ t, y: 50.1 }], ...o }) as never;
  it('are the day\u2019s own', () => expect(F.dayFigures(q({}), day, 50)).toEqual({ open: 50.2, low: 49.5, high: 50.6 }));
  it('leave out an open that is still the session before\u2019s', () => { expect(F.dayFigures(q({ open: 48.9 }), day, 50).open).toBeNull(); expect(F.dayFigures(q({ open: 51.4 }), day, 50).open).toBeNull(); });
  it('hold the price beside them, which is newer', () => { expect(F.dayFigures(q({}), day, 49.2)).toEqual({ open: 50.2, low: 49.2, high: 50.6 }); expect(F.dayFigures(q({}), day, 51)).toEqual({ open: 50.2, low: 49.5, high: 51 }); });
  it('do not let the widened range excuse a wrong open', () => expect(F.dayFigures(q({ open: 49.3 }), day, 49.2).open).toBeNull());
  it('are nothing when the detail is of another session, or missing', () => { const none = { open: null, low: null, high: null }; expect(F.dayFigures(q({ intraday: [{ t: t - 86400000, y: 50 }] }), day, 50)).toEqual(none); expect(F.dayFigures(null, day, 50)).toEqual(none); expect(F.dayFigures(q({ intraday: [] }), day, 50)).toEqual(none); });
});

describe.each(CLOCK_DAYS)('$name', (c) => {
  const s = at({ today: c.today, at: c.at }), m = F.market(s);
  it('says what is so', () => {
    expect(m).toMatchObject({ phase: c.phase, day: c.day, today: c.day === c.today, live: c.phase === 'open' && c.day === c.today, word: F.MARKET_WORD[c.phase] });
    expect(F.dayName(s)).toBe(c.day === c.today ? 'today' : F.fmtDate(c.day)); const d = F.dayChange(s); expect(d.asOf).toBe(c.day); expect(d.live).toBe(c.day === c.today);
    for (const x of F.measures(s).values()) if (c.day !== c.today && x.id.startsWith('day.')) expect(x.label, x.id).not.toMatch(/today/i);
  });
  it.each(SYMBOLS)('%s: one session, on its hours, ending on the price', (sym) => {
    const d = F.tickerDay(s, sym)!, line = d.line!, hours = F.sessionHours(c.day), now = F.etTime(c.today, +c.at.slice(0, 2), +c.at.slice(3)), done = c.day < c.today || now >= hours.close, last = line.points.at(-1)!;
    expect(d.asOf).toBe(c.day); expect(d.state).toBe(F.MARKET_CODE[c.phase]); expect(line.hours).toEqual(hours); expect(line.done).toBe(done);
    expect(last.y).toBe(d.price); if (done) expect(last.t).toBe(hours.close); else expect(Math.abs(last.t - now)).toBeLessThan(60_000);
    line.points.forEach((p, i) => { expect(p.t).toBeGreaterThanOrEqual(hours.open); expect(p.t).toBeLessThanOrEqual(hours.close); expect(F.etDay(p.t)).toBe(c.day); if (i) { const q = line.points[i - 1]!; expect(p.t).toBeGreaterThan(q.t); expect(Math.abs(p.y / q.y - 1), 'no spike').toBeLessThan(0.012); } });
    for (const p of line.lead) { expect(F.etDay(p.t)).toBe(c.day); expect(p.t).toBeLessThan(hours.open); }
    if (done) { expect(line.points.length).toBeGreaterThan(5); expect(line.points[0]!.t).toBeLessThan(hours.open + 31 * 60_000); }
    expect(d.change).toBeCloseTo(d.price - d.previousClose!, 1);
  });
  it.each(SYMBOLS)('%s: every range ends on the price, in regular hours, through that session', (sym) => {
    const price = F.tickerDay(s, sym)!.price, all = F.tickerSeries(s, sym); expect(all[0]!.range).toBe('1d');
    for (const x of all) {
      expect(x.points.at(-1)!.y, x.range).toBe(price);
      for (const p of x.points) { const day = F.etDay(p.t), h = F.sessionHours(day); expect(day <= c.day, `${x.range} ${day}`).toBe(true); if (!x.daily) { expect(p.t).toBeGreaterThanOrEqual(h.open); expect(p.t).toBeLessThanOrEqual(h.close); } }
    }
    const one = all[0]!; expect(one.baseline).toBe(F.tickerDay(s, sym)!.previousClose); expect(one.baselineLabel).toBe(c.day === c.today ? 'since previous close' : `since ${F.fmtDate(F.sessionBefore(c.day))} close`);
  });
  it('a price outside the session is a figure of its own, named for what it is', () => {
    const d = F.tickerDay(s, 'VTI')!, e = d.ext;
    if (!c.ext) { expect(e).toBeNull(); return; }
    expect(e).toMatchObject({ kind: c.ext, label: c.ext === 'pre' ? 'Pre-market' : 'After hours' }); expect(e!.change).toBeCloseTo(e!.price - d.price, 6); expect(e!.price).not.toBe(d.price);
    if (e!.at) { expect(F.etDay(e!.at)).toBe(c.ext === 'pre' ? c.today : c.day); expect(F.phaseAt(e!.at)).toBe(c.ext === 'pre' ? 'pre' : 'after'); }
    // and never in the headline or in the line
    const bare = at({ today: c.today, at: c.at }, (x) => { for (const k of Object.keys(x.get)) if (/^\/ticker\/\w+$/.test(k)) x.get[k] = { ...x.get[k], pre_market_price: null, post_market_price: null }; });
    for (const id of ['everything', 'spendable', 'day.funds']) expect(F.measureValue(bare, id)).toBe(F.measureValue(s, id)); expect(F.tickerDay(bare, 'VTI')!.line).toEqual(d.line);
    expect(F.extendedText(e, true)).toMatch(c.ext === 'pre' ? /^Pre-market \$/ : /^After hours \$/);
  });
  it('a price is live or has a closing day, never both', () => { for (const sym of SYMBOLS) expect(F.priceWord(F.tickerDay(s, sym))).toBe(c.phase === 'open' && c.day === c.today ? 'Live' : `Close ${F.fmtDate(c.day)}`); });
});

describe('answers that do not agree', () => {
  const DAY = '2026-12-09', BEFORE = '2026-12-08', O: MakeOptions = { today: DAY, at: '14:00' };
  const drop = (d: FinanceData, rx: RegExp) => { for (const k of Object.keys(d.get)) if (rx.test(k)) delete d.get[k]; };
  it('no bars at all: only the end of the line is known, and other ranges go on', () => {
    const s = at(O, (d) => { drop(d, /history\?range=(1d|7d)/); for (const k of Object.keys(d.get)) if (/^\/ticker\/\w+$/.test(k)) d.get[k] = { ...d.get[k], intraday: [] }; });
    for (const sym of SYMBOLS) { const d = F.tickerDay(s, sym)!; expect(d.session).toEqual([]); expect(d.line!.points).toEqual([{ t: F.etTime(DAY, 14), y: d.price }]); expect(F.tickerSeries(s, sym).map((x) => x.range)).toContain('6m'); }
  });
  it('the first minutes: from the first bar to now; without bars of the day just now', () => {
    const none = (d: FinanceData) => { for (const sym of SYMBOLS) { d.get[tickerKey(sym)] = { ...d.get[tickerKey(sym)], intraday: [] }; drop(d, new RegExp(`${sym}/history\\?range=(1d|7d)`)); } };
    const s = at({ ...O, at: '09:33' }, none), d = F.tickerDay(s, 'VTI')!; expect(d.line!.points).toEqual([{ t: F.etTime(DAY, 9, 33), y: d.price }]); expect([d.open, d.low, d.high]).toEqual([null, null, null]);
    const f = at({ ...O, at: '09:33' }), e = F.tickerDay(f, 'VTI')!; expect(e.line!.points.map((p) => p.t)).toEqual([F.etTime(DAY, 9, 30), F.etTime(DAY, 9, 33)]); expect(e.open).toBe(f.peek<F.Quote>(tickerKey('VTI'))!.open); expect(e.low).not.toBeNull();
  });
  it.each(['09:30', '09:31', '09:33', '09:36'])('%s, a new price over the detail of the day before: no line from its open, and none of its figures', (hm) => {
    const s = at({ ...O, at: hm, lag: 'detail' });
    for (const sym of SYMBOLS) {
      const d = F.tickerDay(s, sym)!, q = s.peek<F.Quote>(tickerKey(sym))!; expect(F.etDay(q.intraday!.at(-1)!.t)).toBe(BEFORE); expect(q.open).not.toBeNull(); expect(d.asOf).toBe(DAY);
      expect(d.line!.points).toEqual([{ t: F.etTime(DAY, +hm.slice(0, 2), +hm.slice(3)), y: d.price }]); expect(d.session).toEqual([]); expect([d.open, d.low, d.high]).toEqual([null, null, null]);
      const one = F.tickerSeries(s, sym)[0]!; expect(one.range).toBe('1d'); expect(one.points.length).toBe(1);
    }
  });
  it('a quote of the day before keeps that day\'s own figures', () => { const s = at({ ...O, at: '08:25' }); for (const sym of SYMBOLS) { const d = F.tickerDay(s, sym)!, q = s.peek<F.Quote>(tickerKey(sym))!; expect([d.asOf, d.open, d.low, d.high]).toEqual([BEFORE, q.open, q.day_low, q.day_high]); } });
  it('a quote newer than its bars: bars of the day before are not drawn to it', () => {
    const old = make({ ...O, today: BEFORE, at: '21:00' }).get, s = at({ ...O, at: '09:40' }, (d) => { for (const sym of SYMBOLS) { d.get[tickerKey(sym)] = { ...d.get[tickerKey(sym)], intraday: old[tickerKey(sym)].intraday }; for (const r of ['1d', '7d']) d.get[historyKey(sym, r)] = old[historyKey(sym, r)]; } });
    for (const sym of SYMBOLS) for (const p of F.tickerDay(s, sym)!.line!.points) expect(F.etDay(p.t)).toBe(DAY);
    const w = F.tickerSeries(s, 'VTI').find((x) => x.range === '7d')!; expect(F.etDay(w.points.at(-1)!.t)).toBe(DAY); expect(w.points.at(-1)!.y).toBe(F.tickerDay(s, 'VTI')!.price);
  });
  it('bars newer than the quote: the quote\'s own session, from the half-hour bars, at its close', () => {
    const now = make({ ...O, at: '09:40' }).get, s = at({ ...O, at: '09:00' }, (d) => { for (const sym of SYMBOLS) { d.get[tickerKey(sym)] = { ...d.get[tickerKey(sym)], intraday: now[tickerKey(sym)].intraday }; d.get[historyKey(sym, '1d')] = now[historyKey(sym, '1d')]; } });
    for (const sym of SYMBOLS) { const d = F.tickerDay(s, sym)!; expect(d.asOf).toBe(BEFORE); expect(d.line!.points.length).toBeGreaterThan(10); for (const p of d.line!.points) expect(F.etDay(p.t)).toBe(BEFORE); expect(d.line!.points.at(-1)).toEqual({ t: F.sessionHours(BEFORE).close, y: d.price }); }
  });
  it('a day without prices by ten is a closed day, also when the calendar does not know it', () => {
    const before = make({ ...O, today: BEFORE, at: '21:00' }).get, shut = (hm: string) => F.market(at({ ...O, at: hm }, (d) => { d.get[K.intraday] = before[K.intraday]; }));
    expect(shut('09:45')).toMatchObject({ phase: 'open', day: BEFORE, live: false }); expect(shut('10:00')).toMatchObject({ phase: 'closed', word: 'Market closed', live: false }); expect(shut('16:30').phase).toBe('closed');
  });
  it('bars of another price are not drawn to this one', () => {
    const s = at({ ...O, at: '21:00' }, (d) => { for (const k of [tickerKey('VTI')]) d.get[k] = { ...d.get[k], intraday: d.get[k].intraday.map((p: any) => ({ ...p, y: p.y * 0.9 })) }; for (const r of ['1d', '7d']) d.get[historyKey('VTI', r)].points = d.get[historyKey('VTI', r)].points.map((p: any) => ({ ...p, y: p.y * 0.9 })); });
    const d = F.tickerDay(s, 'VTI')!; expect(d.session).toEqual([]); expect(d.line!.points).toEqual([{ t: F.sessionHours(DAY).close, y: d.price }]);
  });
  it('a price from before the open is never named after the session has started, nor last night\'s once the new one is there', () => {
    const pre = make({ ...O, at: '09:20' }).get[tickerKey('VTI')], s = at({ ...O, at: '09:35' }, (d) => { d.get[tickerKey('VTI')] = { ...d.get[tickerKey('VTI')], pre_market_price: pre.pre_market_price }; }); expect(F.tickerDay(s, 'VTI')!.ext).toBeNull();
    const t = at({ ...O, at: '08:00' }, (d) => { d.get[tickerKey('VTI')] = { ...d.get[tickerKey('VTI')], pre_market_price: null, post_market_price: 99, market_state: 'PRE' }; }); expect(F.tickerDay(t, 'VTI')!.ext).toBeNull();
  });
  it('no quote at all', () => { const s = at({ ...O, live: false }); expect(F.tickerDay(s, 'VTI')?.line ?? null).toBeNull(); expect(F.market(s).live).toBe(false); expect(F.tickerSeries(s, 'VTI').some((x) => x.range === '1d')).toBe(false); });
});

describe('live', () => {
  const START = F.etTime('2026-12-09', 8, 25); let clock = START; const servers: LiveServer[] = [];
  beforeEach(() => { clock = START; vi.useFakeTimers({ now: START, toFake: ['setTimeout', 'clearTimeout', 'Date'] }); });
  afterEach(() => { servers.splice(0).forEach((s) => s.close()); vi.useRealTimers(); });
  const tick = async (ms: number) => { for (let left = ms; left > 0; left -= 5000) { clock += Math.min(5000, left); await vi.advanceTimersByTimeAsync(Math.min(5000, left)); } };
  it('the bell rings also when no new price comes', async () => {
    const api = new FakeApi({ today: '2026-12-09', at: '08:25' }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [] }); servers.push(s);
    const boot = s.boot(); await tick(3000); await boot; s.start(); await tick(3000); expect(F.market(s).word).toBe('Pre-market'); expect(s.marketOpen).toBe(true);
    const price = F.tickerDay(s, 'VTI')!.price; api.offline = true; const rung: string[] = []; s.subscribe((w) => rung.push(w));
    await tick(70 * 60_000); expect(F.market(s)).toMatchObject({ phase: 'open', live: false, day: '2026-12-08' }); expect(rung).toContain('day'); expect(F.tickerDay(s, 'VTI')).toMatchObject({ state: 'CLOSED', asOf: '2026-12-08', price, ext: null });
    await tick(60 * 60_000); expect(F.market(s).word).toBe('Market closed'); expect(F.tickerDay(s, 'VTI')!.state).toBe('CLOSED');
  });
  it('while the session runs, the line ends when its price was read', async () => {
    clock = F.etTime('2026-12-09', 11, 0); vi.setSystemTime(clock);
    const api = new FakeApi({ today: '2026-12-09', at: '11:00' }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [] }); servers.push(s);
    const boot = s.boot(); await tick(3000); await boot; s.start(); await tick(3000); const t0 = F.tickerDay(s, 'VTI')!.line!.points.at(-1)!.t; expect(Math.abs(t0 - F.etTime('2026-12-09', 11))).toBeLessThan(10_000);
    await tick(5 * 60_000); const t1 = F.tickerDay(s, 'VTI')!.line!.points.at(-1)!.t; expect(t1 - t0).toBeGreaterThan(3 * 60_000);
    api.offline = true; await tick(20 * 60_000); expect(F.tickerDay(s, 'VTI')!.line!.points.at(-1)!.t - t1).toBeLessThan(2 * 60_000);
  });
});
