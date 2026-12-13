/** Money text that follows privacy mode. Import from here, not from @fm/data, inside components. */
import { money as rawMoney, moneyParts as rawParts, fmtDate, addDays, clockET, daysBetween, etDay, priceWord, toDate, type MoneyOpts } from '@fm/data';
import { app } from './app.svelte';
export const money = (n: number | null | undefined, o?: MoneyOpts): string => { void app.hidden; return rawMoney(n, o); };
export const moneyParts = (n: number | null | undefined, o?: MoneyOpts) => { void app.hidden; return rawParts(n, o); };
/** Axis labels: no digit that says nothing. $10M, $7.5M, $5M, $500K. */
export function axis(n: number): string {
  if (app.hidden) return money(n, { compact: true });
  const a = Math.abs(n), t = (v: number) => String(Math.round(v * 100) / 100), s = n < 0 ? '−' : '';
  return s + '$' + (a >= 1e6 ? t(a / 1e6) + 'M' : a >= 1e4 || (a >= 1e3 && a % 500 === 0) ? t(a / 1e3) + 'K' : count(Math.round(a)));
}
/** Round ends for a slider: the figure of 1, 2, 2.5 or 5 and zeros that is at least, or at most, v. */
const STEPS = [1, 2, 2.5, 5, 10], ten = (v: number) => Math.pow(10, Math.floor(Math.log10(v)));
export const roundUp = (v: number): number => STEPS.find((k) => k * ten(v) >= v * .9999)! * ten(v);
export const roundDown = (v: number): number => [...STEPS].reverse().find((k) => k * ten(v) <= v * 1.0001)! * ten(v);
/** Transaction amounts: cents always; money in carries a plus. */
export const txMoney = (amount: number): string => money(amount, { cents: true, sign: amount > 0 ? 'always' : 'never' });
/** A list's or a day's net: money out bare, money in with a plus, whichever way the rows read. `out` is positive when money left. */
export const netText = (out: number, o: { cents?: boolean | 'auto' } = { cents: true }): string => (out < 0 ? money(-out, { ...o, sign: 'always' }) : money(out, o));
/** For screen readers: a transaction amount with its direction in words. */
export const say = (amount: number): string => (amount > 0 ? money(amount, { cents: true, sign: 'never' }) + ' in' : money(amount, { cents: true, sign: 'never' }));
/** Bare initials are always a person, whoever says otherwise. */
export const isPerson = (name: string, person: boolean): boolean => person || /^\p{Lu} \p{Lu}$/u.test(name);
export const maskName = (name: string, person: boolean): string => (app.hidden && isPerson(name, person) ? '•••' : name);
/** One or two letters for a merchant without a category: "Cedar + Oak" → CO, "Harbor & Co." → H. */
export function initials(name: string): string {
  const w = name.replace(/[’']/g, '').split(/[^\p{L}\p{N}]+/u).filter((x) => x && !/^(the|a|an|and|of|at|by|for|in|on|co|inc|llc|com)$/i.test(x));
  const f = w[0] ?? name.trim(), s = w.slice(1).find((x) => /^\p{L}/u.test(x));
  return ((f[0] ?? '') + (s ? s[0] : '')).toUpperCase();
}
/** Whether a price is moving: “Live”, or the day it closed. Before the open that is the day before. */
export const marketWord = priceWord;
export const count = (n: number | null | undefined): string => (n ?? 0).toLocaleString('en-US');
/** A moment (epoch ms, or a server timestamp in UTC): the clock today, the day before that. */
export function stamp(t: string | number | null | undefined, today: string): string {
  if (t === null || t === undefined || t === '') return '–';
  const ms = typeof t === 'number' ? t : Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(t) ? t : t + 'Z'), d = etDay(ms);
  return d === today ? clockET(ms) : fmtDate(d, d.slice(0, 4) === today.slice(0, 4) ? 'md' : 'mdy');
}
/** Day headers: Today, Yesterday, Friday, then "Mon, Nov 16". */
export function dayLabel(d: string, today: string): string {
  const n = daysBetween(d, today);
  if (n === 0) return 'Today'; if (n === 1) return 'Yesterday'; if (n === -1) return 'Tomorrow';
  const md = fmtDate(d) + (d.slice(0, 4) !== today.slice(0, 4) ? ', ' + d.slice(0, 4) : '');
  return fmtDate(d, 'wd') + ', ' + md;
}
export const monthName = (m: string, today: string): string => (m.slice(0, 4) === today.slice(0, 4) ? fmtDate(m + '-01', 'mlong') : fmtDate(m + '-01', 'mylong'));
export const dom = (d: string): number => Number(d.slice(8, 10));
export const weekday = (d: string): number => toDate(d).getUTCDay();
export { fmtDate, addDays, daysBetween };
