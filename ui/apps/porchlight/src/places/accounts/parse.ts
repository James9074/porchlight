/** Dollars as typed, with sign, commas and cents → a number; empty → null; anything else → NaN. */
export const num$ = (s: string): number | null => { const t = s.replace(/[$,\s]/g, ''); return t === '' ? null : /^\d*\.?\d*$/.test(t) && t !== '.' ? Number(t) : NaN; };
/** A stored number as it is, all its digits: what is not touched must come back the same. */
export const plain = (n: number | null | undefined): string => (n == null ? '' : String(n));
/** A form that follows its record: fields nobody typed in take its new values. */
export const follow = <T extends object>(typed: T, from: T, to: T): T => Object.fromEntries((Object.keys(to) as (keyof T)[]).map((k) => [k, typed[k] === from[k] ? to[k] : typed[k]])) as T;
/** The fields that were typed in. */
export const touched = <T extends object>(typed: T, base: T): (keyof T)[] => (Object.keys(base) as (keyof T)[]).filter((k) => typed[k] !== base[k]);
