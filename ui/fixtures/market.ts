/** Every hour of the market clock: what each must say and draw. One list for the data's tests and the app's. */
import type { MarketPhase } from '../packages/data/src/market';

export interface ClockDay { name: string; today: string; /** New York. */ at: string; phase: MarketPhase; /** Session on screen. */ day: string; /** A price outside it. */ ext: 'pre' | 'after' | null }
const at = (name: string, today: string, time: string, phase: MarketPhase, day: string, ext: ClockDay['ext'] = null): ClockDay => ({ name, today, at: time, phase, day, ext });
export const CLOCK_DAYS: ClockDay[] = [
  at('before the open', '2026-12-09', '08:25', 'pre', '2026-12-08', 'pre'), at('the first minutes before the open', '2026-12-09', '04:02', 'pre', '2026-12-08', 'pre'), at('the last minute before the open', '2026-12-09', '09:29', 'pre', '2026-12-08', 'pre'),
  at('before the open on a Monday', '2026-12-14', '08:00', 'pre', '2026-12-11', 'pre'), at('before the open, the first day of a month', '2026-12-01', '08:00', 'pre', '2026-11-30', 'pre'), at('before the open after a half day', '2026-11-30', '08:00', 'pre', '2026-11-27', 'pre'),
  at('the opening bell', '2026-12-09', '09:30', 'open', '2026-12-09'), at('one minute in', '2026-12-09', '09:31', 'open', '2026-12-09'), at('two bars in', '2026-12-09', '09:41', 'open', '2026-12-09'), at('mid-day', '2026-12-09', '14:00', 'open', '2026-12-09'), at('the last minute', '2026-12-09', '15:59', 'open', '2026-12-09'),
  at('the closing bell', '2026-12-09', '16:00', 'after', '2026-12-09', 'after'), at('after hours', '2026-12-09', '17:40', 'after', '2026-12-09', 'after'), at('the evening', '2026-12-09', '21:00', 'closed', '2026-12-09', 'after'), at('the night', '2026-12-09', '02:00', 'closed', '2026-12-08', 'after'),
  at('a Saturday', '2026-12-12', '11:00', 'closed', '2026-12-11', 'after'), at('a Sunday evening', '2026-12-13', '22:00', 'closed', '2026-12-11', 'after'), at('a holiday', '2026-12-25', '11:00', 'closed', '2026-12-24', 'after'), at('a holiday on a Monday', '2027-01-18', '08:30', 'closed', '2027-01-15', 'after'), at('Good Friday', '2027-03-26', '10:30', 'closed', '2027-03-25', 'after'),
  at('a bank holiday that trades', '2027-10-11', '11:00', 'open', '2027-10-11'),
  at('a half day', '2026-12-24', '12:30', 'open', '2026-12-24'), at('a half day, closed', '2026-12-24', '13:30', 'after', '2026-12-24', 'after'), at('a half day, in the evening', '2026-11-27', '18:00', 'closed', '2026-11-27', 'after'),
  at('summer time, open', '2027-07-01', '10:15', 'open', '2027-07-01'), at('summer time, before the open', '2027-07-01', '07:00', 'pre', '2027-06-30', 'pre'),
];
