/** Money and date text. Real minus sign (U+2212), no negative zero, never NaN. */
const MINUS = '−';
const EMPTY = '–';
let hidden = false;
export const privacy = {
  get on() { return hidden; },
  set(v: boolean) { hidden = v; },
};
const nf = (d: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const N = [0, 1, 2, 3, 4].map(nf);
type Sign = 'auto' | 'always' | 'never';
const bad = (n: unknown): n is null | undefined => n === null || n === undefined || typeof n !== 'number' || !Number.isFinite(n);
const sgn = (n: number, d: number, sign: Sign): string => {
  if (Number(Math.abs(n).toFixed(d)) === 0) return '';
  if (n < 0) return sign === 'never' ? '' : MINUS;
  return sign === 'always' ? '+' : '';
};
export interface MoneyOpts { cents?: boolean | 'auto'; sign?: Sign; compact?: boolean; noSymbol?: boolean }

/** 1,234 with $ (cents off by default). compact: $1.23M, $123K, $1,234. Privacy mode keeps sign and symbol, masks digits. */
export function money(n: number | null | undefined, o: MoneyOpts = {}): string {
  if (bad(n)) return EMPTY;
  const s = o.sign ?? 'auto';
  const sym = o.noSymbol ? '' : '$';
  const a = Math.abs(n);
  if (hidden) return sgn(n, 2, s) + sym + '•••';
  if (o.compact && a >= 999.5) {
    if (a >= 999_950_000) return sgn(n, 0, s) + sym + N[2]!.format(a / 1e9) + 'B';
    if (a >= 999_950) return sgn(n, 0, s) + sym + N[a >= 99_995_000 ? 0 : a >= 9_995_000 ? 1 : 2]!.format(a / 1e6) + 'M';
    if (a >= 9_995) return sgn(n, 0, s) + sym + N[a >= 99_950 ? 0 : 1]!.format(a / 1e3).replace(/\.0$/, '') + 'K';
    return sgn(n, 0, s) + sym + N[0]!.format(a);
  }
  const d = o.cents === true || (o.cents === 'auto' && a < 100) ? 2 : 0;
  return sgn(n, d, s) + sym + N[d]!.format(Number(a.toFixed(d)));
}

/** Splits a money string for typographic treatment. */
export function moneyParts(n: number | null | undefined, o: MoneyOpts = {}) {
  const t = money(n, o);
  const m = /^([+−]?)(\$?)([\d,•]+)(\.\d+)?([KMB]?)$/.exec(t);
  if (!m) return { sign: '', symbol: '', whole: t, frac: '', unit: '', text: t };
  return { sign: m[1]!, symbol: m[2]!, whole: m[3]!, frac: m[4] ?? '', unit: m[5] ?? '', text: t };
}
export function pct(n: number | null | undefined, d = 1, sign: Sign = 'auto'): string {
  if (bad(n)) return EMPTY;
  return sgn(n, d, sign) + N[d]!.format(Number(Math.abs(n).toFixed(d))) + '%';
}
export function num(n: number | null | undefined, d = 0, sign: Sign = 'auto'): string {
  if (bad(n)) return EMPTY;
  return sgn(n, d, sign) + N[d]!.format(Number(Math.abs(n).toFixed(d)));
}
export const shares = (n: number) => num(n, Number.isInteger(n) ? 0 : 3);
export const price = (n: number | null | undefined) => (bad(n) ? EMPTY : '$' + N[2]!.format(n));

// Dates: API dates are calendar days, handled in UTC so they never shift.
export const toDate = (d: string): Date => {
  const [y, m, dd] = d.slice(0, 10).split('-').map(Number);
  return new Date(Date.UTC(y!, m! - 1, dd!));
};
const df = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', ...o });
const DF = {
  md: df({ month: 'short', day: 'numeric' }),
  mdy: df({ month: 'short', day: 'numeric', year: 'numeric' }),
  my: df({ month: 'short', year: 'numeric' }),
  m: df({ month: 'short' }),
  mlong: df({ month: 'long' }),
  mylong: df({ month: 'long', year: 'numeric' }),
  wd: df({ weekday: 'short' }),
  wdlong: df({ weekday: 'long' }),
  full: df({ weekday: 'long', month: 'long', day: 'numeric' }),
  narrow: df({ month: 'narrow' }),
};
export type DateStyle = keyof typeof DF;
export const fmtDate = (d: string | null | undefined, style: DateStyle = 'md'): string => (d ? DF[style].format(toDate(d)) : EMPTY);
export const daysBetween = (a: string, b: string): number => Math.round((toDate(b).getTime() - toDate(a).getTime()) / 86400000);
/** "Mar 1" when in the same year as today, "Mar 1, 2031" otherwise. */
export const smartDate = (d: string | null | undefined, today: string): string =>
  d ? (d.slice(0, 4) !== today.slice(0, 4) ? DF.mdy : DF.md).format(toDate(d)) : EMPTY;
export const isoDay = (t: number): string => new Date(t).toISOString().slice(0, 10);
export const addDays = (d: string, n: number): string => isoDay(toDate(d).getTime() + n * 86400000);
export const addMonths = (d: string, n: number): string => {
  const x = toDate(d);
  const day = x.getUTCDate();
  const y = x.getUTCFullYear();
  const m = x.getUTCMonth() + n;
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return isoDay(Date.UTC(y, m, Math.min(day, last)));
};
export const monthStart = (d: string): string => d.slice(0, 7) + '-01';
export const monthEnd = (d: string): string => addDays(addMonths(monthStart(d), 1), -1);
/** "today", "tomorrow", "in 15 d", "3 d ago", "in 11 wk", "in 2.5 yr" */
export function rel(d: string, today: string): string {
  const n = daysBetween(today, d);
  if (n === 0) return 'today';
  if (n === 1) return 'tomorrow';
  if (n === -1) return 'yesterday';
  const a = Math.abs(n);
  const t = a < 21 ? a + ' d' : a < 120 ? Math.round(a / 7) + ' wk' : a < 700 ? Math.round(a / 30.44) + ' mo' : (a / 365.25).toFixed(1).replace(/\.0$/, '') + ' yr';
  return n > 0 ? 'in ' + t : t + ' ago';
}
const ET = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit' });
export const clockET = (ms: number): string => ET.format(ms);
/** Server timestamps have no zone and are UTC. */
export const stampET = (iso: string | null | undefined): string => (iso ? ET.format(new Date(iso.endsWith('Z') ? iso : iso + 'Z')) : EMPTY);

const ETD = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' });
/** Calendar day in New York of a server timestamp (UTC without a zone) or epoch milliseconds. */
export const etDayOf = (t: string | number): string => ETD.format(typeof t === 'number' ? t : new Date(/[zZ]|[+-]\d\d:\d\d$/.test(t) ? t : t + 'Z'));

// ---------- days the stock exchange is open
/** Easter Sunday (Gregorian). */
function easter(y: number): string {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
  return `${y}-${String(Math.floor(n / 31)).padStart(2, '0')}-${String((n % 31) + 1).padStart(2, '0')}`;
}
const closedCache = new Map<number, ReadonlySet<string>>();
/** Full-day closings of the New York Stock Exchange in a year. A Saturday holiday is kept on Friday, but New Year's Day is not. Columbus and Veterans Day are trading days; Good Friday is not. */
export function marketHolidays(year: number): ReadonlySet<string> {
  let s = closedCache.get(year);
  if (!s) {
    const day = (m: number, d: number) => `${year}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`, wd = (d: string) => toDate(d).getUTCDay();
    const fixed = (m: number, d: number, friday = true) => { const x = day(m, d), w = wd(x); return w === 0 ? [addDays(x, 1)] : w === 6 ? (friday ? [addDays(x, -1)] : []) : [x]; };
    const nth = (m: number, w: number, n: number) => addDays(day(m, 1), ((w - wd(day(m, 1)) + 7) % 7) + (n - 1) * 7), last = (m: number, w: number) => { let x = day(m, 31); while (wd(x) !== w) x = addDays(x, -1); return x; };
    s = new Set([...fixed(1, 1, false), nth(1, 1, 3), nth(2, 1, 3), addDays(easter(year), -2), last(5, 1), ...fixed(6, 19), ...fixed(7, 4), nth(9, 1, 1), nth(11, 4, 4), ...fixed(12, 25)]);
    closedCache.set(year, s);
  }
  return s;
}
export const isTradingDay = (d: string): boolean => { const w = toDate(d).getUTCDay(); return w !== 0 && w !== 6 && !marketHolidays(+d.slice(0, 4)).has(d); };
/** Trading days after `a`, up to and including `b`. */
export function tradingDays(a: string, b: string): number { let n = 0; for (let d = addDays(a, 1); d <= b; d = addDays(d, 1)) if (isTradingDay(d)) n++; return n; }
