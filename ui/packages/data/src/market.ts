/**
 * The market clock, and what one day of prices is. Every day chart, "today" and market word comes from here.
 *
 * One rule for every hour:
 * - A price belongs to a session (the day the API names for it). The day shown is the latest session any price on screen has.
 *   Before the open, at night, on a weekend or a holiday that is the last complete one, and its moves carry its date.
 * - The line of a day holds that day's bars from the opening bell to the close, and nothing else: no bar of another day, of before
 *   the open or of after hours. It starts where the bars start and ends on the price in the headline, at the moment that price is
 *   from: the close once the day is over, else when it was read. The axis is the whole session (to 1 PM on a half day).
 * - Prices outside the session never enter the line or the headline. The day's own hours before the bell are kept apart (`lead`,
 *   drawn faded), and the latest price before the open or after the close is a figure of its own (`extended`).
 * - Without bars there is no line: its end alone is known. Bars far from the price they should lead to are not drawn to it.
 * - The phase is the clock's and the exchange calendar's. A day on which no price appears by 10:00 turns out to be closed.
 */
import { addDays, clockET, etDayOf, fmtDate, isTradingDay, pct, price as dollars, toDate } from './format';
import { historyKey, K, tickerKey } from './keys';
import type { FinanceServer } from './server';
import type * as T from './types';
import { byTime } from './unique';

export type MarketPhase = 'pre' | 'open' | 'after' | 'closed';
/** What the market is doing, as a sentence of its own. */
export const MARKET_WORD: Readonly<Record<MarketPhase, string>> = { pre: 'Pre-market', open: 'Market open', after: 'After hours', closed: 'Market closed' };
/** The phase as the API's codes have it. */
export const MARKET_CODE: Readonly<Record<MarketPhase, string>> = { pre: 'PRE', open: 'REGULAR', after: 'POST', closed: 'CLOSED' };

export interface Bar { t: number; y: number }
const MIN = 60_000, HOUR = 60 * MIN;

// ------------------------------------------------------------------ calendar and clock

const CLOCK = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
/** Minutes after midnight in New York. */
const minuteOf = (ms: number): number => { const p = CLOCK.formatToParts(ms), n = (t: string) => +(p.find((x) => x.type === t)?.value ?? 0); return n('hour') * 60 + n('minute'); };
/** Epoch milliseconds of a wall-clock time in New York. Trading hours are never near the hour the clocks change. */
export function etTime(day: string, hour: number, minute = 0): number {
  const utc = toDate(day).getTime() + (hour * 60 + minute) * MIN;
  return utc + (etDayOf(utc + 5 * HOUR) === day && minuteOf(utc + 5 * HOUR) === hour * 60 + minute ? 5 : 4) * HOUR;
}
/** Days the exchange closes at 1 PM: the day after Thanksgiving, December 24, and July 3 before a weekday Fourth. */
export function isHalfDay(day: string): boolean {
  if (!isTradingDay(day)) return false;
  const m = day.slice(5);
  if (m === '12-24') return true;
  if (m === '07-03') return isWeekday(addDays(day, 1));
  return m >= '11-23' && m <= '11-29' && toDate(day).getUTCDay() === 5;
}
const isWeekday = (d: string): boolean => { const w = toDate(d).getUTCDay(); return w > 0 && w < 6; };
export interface SessionHours { day: string; open: number; close: number; half: boolean }
/** Opening bell and close of a session. A day the calendar does not know but the API prices has the usual hours. */
export const sessionHours = (day: string): SessionHours => { const half = isHalfDay(day); return { day, open: etTime(day, 9, 30), close: etTime(day, half ? 13 : 16), half }; };
/** The phase by the clock and the calendar alone. */
export function phaseAt(ms: number): MarketPhase {
  const day = etDayOf(ms); if (!isTradingDay(day)) return 'closed';
  const m = minuteOf(ms), close = isHalfDay(day) ? 13 * 60 : 16 * 60;
  return m < 4 * 60 ? 'closed' : m < 9 * 60 + 30 ? 'pre' : m < close ? 'open' : m < close + 4 * 60 ? 'after' : 'closed';
}
/** Last session before a day. */
export const sessionBefore = (day: string): string => { let d = addDays(day, -1); for (let i = 0; i < 10 && !isTradingDay(d); i++) d = addDays(d, -1); return d; };

// ------------------------------------------------------------------ now

export interface Market {
  phase: MarketPhase;
  /** "Pre-market", "Market open", "After hours", "Market closed". */
  word: string;
  /** The session the prices on screen are of. Null without prices. */
  day: string | null;
  /** That session is today's. */
  today: boolean;
  /** Prices move now. */
  live: boolean;
  hours: SessionHours | null;
  now: number;
}
/** Latest session any price on screen has. */
export function marketDay(s: FinanceServer): string | null {
  if (s.mode === 'empty') return null;
  return s.peek<T.Intraday>(K.intraday)?.session_date ?? null;
}
export function market(s: FinanceServer): Market {
  const now = s.clockMs(), day = marketDay(s), today = day === s.today;
  let phase = phaseAt(now);
  if (phase !== 'closed' && phase !== 'pre' && day && !today && minuteOf(now) >= 10 * 60) phase = 'closed';
  return { phase, word: MARKET_WORD[phase], day, today, live: phase === 'open' && today, hours: day ? sessionHours(day) : null, now };
}

/** The day a move is of, in a word: "today", "Dec 1". By default the one on screen. */
export const dayName = (s: FinanceServer, day: string | null = marketDay(s)): string => (!day || day === s.today ? 'today' : fmtDate(day));
/** Whether a price is moving ("Live"), or the day it closed. Before the open that is the day before. */
export const priceWord = (t: { state: string; asOf: string | null } | null | undefined): string => (!t?.state ? '' : t.state === 'REGULAR' ? 'Live' : t.asOf ? `Close ${fmtDate(t.asOf.slice(0, 10))}` : 'Closed');

// ------------------------------------------------------------------ bars

/** Funds that price once a day, after the close. */
export const isFund = (symbol: string): boolean => /^[A-Z]{4}X$/.test(symbol);
const inSession = (p: Bar): boolean => { const h = sessionHours(etDayOf(p.t)); return p.t >= h.open && p.t < h.close; };
/** A chart of several days: bars of regular hours, through `day`, ending on `price`. Daily points stay as they are. */
export function regularBars(points: readonly Bar[] | null | undefined, day: string | null, price: number, daily = false): Bar[] {
  const all = byTime(points), out = all.filter((p) => (daily || inSession(p)) && (!day || etDayOf(p.t) <= day)), last = out.at(-1);
  if (!last) return out;
  if (!day || etDayOf(last.t) === day) last.y = price;
  else out.push({ t: daily ? etTime(day, 0) : sessionHours(day).open, y: price });
  return out;
}
export interface Extended { kind: 'pre' | 'after'; label: string; price: number; /** Against the price on screen. */ change: number; changePct: number; /** When it was seen. */ at: number | null }
/** "Pre-market $61.20, −1.40%", with the time where there is room. */
export const extendedText = (e: Extended | null | undefined, time = false): string => (e ? `${e.label} ${dollars(e.price)}, ${pct(e.changePct, 2, 'always')}${time && e.at ? `, ${clockET(e.at)}` : ''}` : '');
export interface SessionLine {
  hours: SessionHours;
  /** The session is over. */
  done: boolean;
  /** Regular hours, ending on the price. One point when nothing else is known. */
  points: Bar[];
  /** The same day before the bell. */
  lead: Bar[];
}
/** A bar may be further from the price than this only where single bars move more. */
const NEAR = 0.01;
/** The detailed quote, while its bars are of `day`. Around the open its price is newer than the rest of it: open, range and bars are of one session, the bars' own. */
export const detailOf = (q: T.Quote | null | undefined, day: string | null): T.Quote | null => { const t = byTime(q?.intraday).at(-1)?.t; return q && day && t && etDayOf(t) === day ? q : null; };
/**
 * Open, low and high of `day`. The feed rolls them one by one after the bell: an open outside its own day's range is still
 * the session before's, so it is left out. The range is minutes older than the price beside it, so it widens to hold it.
 */
export function dayFigures(q: T.Quote | null | undefined, day: string | null, price: number): { open: number | null; low: number | null; high: number | null } {
  const d = detailOf(q, day), lo = d?.day_low ?? null, hi = d?.day_high ?? null, open = d?.open ?? null;
  const inside = open !== null && (lo === null || open >= lo - 0.005) && (hi === null || open <= hi + 0.005);
  return { open: inside ? open : null, low: lo === null ? null : Math.min(lo, price), high: hi === null ? null : Math.max(hi, price) };
}
/** One symbol's day. `day` is the session `price` is of. */
export function sessionLine(s: FinanceServer, symbol: string, price: number, day: string): SessionLine {
  const hours = sessionHours(day), now = s.clockMs(), done = day < s.today || now >= hours.close;
  const end = done ? hours.close : Math.max(hours.open, Math.min(now, s.pricedMs() ?? now, hours.close));
  const q = s.peek<T.Quote>(tickerKey(symbol)), feeds = [q?.intraday, s.peek<T.TickerHistory>(historyKey(symbol, '1d'))?.points, s.peek<T.TickerHistory>(historyKey(symbol, '7d'))?.points].map((x) => byTime(x).filter((p) => etDayOf(p.t) === day && p.y > 0));
  const fund = isFund(symbol), reg = feeds.map((x) => (fund ? [] : x.filter((p) => p.t >= hours.open && p.t < end)));
  // the feed that reaches furthest; half-hour bars only when the five-minute ones have nothing
  const five = reg[0]!.length || reg[1]!.length ? [reg[0]!, reg[1]!] : [reg[2]!], bars = five.reduce((a, b) => ((b.at(-1)?.t ?? 0) > (a.at(-1)?.t ?? 0) || ((b.at(-1)?.t ?? 0) === (a.at(-1)?.t ?? 0) && b.length > a.length) ? b : a));
  let step = 0; for (let i = 1; i < bars.length; i++) step = Math.max(step, Math.abs(bars[i]!.y / bars[i - 1]!.y - 1));
  const last = bars.at(-1), near = !!last && Math.abs(last.y / price - 1) <= Math.max(NEAR, 1.5 * step);
  const tip = { t: end, y: price };
  const points = near ? [...bars, tip] : [tip];
  return { hours, done, points, lead: near ? feeds[1]!.filter((p) => p.t < hours.open) : [] };
}
/** The price outside the session: before today's open, or after the last close. `price` is the one on screen, of session `day`. */
export function extended(s: FinanceServer, symbol: string, price: number, day: string): Extended | null {
  const m = market(s), q = s.peek<T.Quote>(tickerKey(symbol)); if (!q || isFund(symbol) || q.price == null || Math.abs(q.price / price - 1) > NEAR) return null;
  const state = String(q.market_state ?? ''), bars = byTime(s.peek<T.TickerHistory>(historyKey(symbol, '1d'))?.points).filter((p) => p.t <= m.now), hours = sessionHours(day);
  const make = (kind: Extended['kind'], p: number | null | undefined, at: Bar | undefined): Extended | null => (p ? { kind, label: MARKET_WORD[kind], price: p, change: p - price, changePct: (p / price - 1) * 100, at: at?.t ?? null } : null);
  if (m.phase === 'pre' && day < s.today && state.startsWith('PRE')) { const open = sessionHours(s.today).open; return make('pre', q.pre_market_price, bars.findLast((p) => etDayOf(p.t) === s.today && p.t < open)); }
  if ((m.phase === 'after' && day === s.today) || m.phase === 'closed') return /^(POST|CLOSED|PREPRE)/.test(state) && m.now >= hours.close ? make('after', q.post_market_price, bars.findLast((p) => etDayOf(p.t) === day && p.t >= hours.close)) : null;
  return null;
}
