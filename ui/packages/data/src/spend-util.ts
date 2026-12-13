/** Small shared helpers of the spending modules. Not exported from the package. */
import { monthEnd } from './format';

export const toCents = (n: number): number => Math.round(n * 100);
/** Whole cents to dollars, never −0. */
export const toMoney = (c: number): number => (c === 0 ? 0 : c / 100);
export const round2 = (n: number): number => toMoney(Math.round(n * 100));
export function quantile(sorted: readonly number[], q: number): number {
  if (!sorted.length) return 0;
  const p = (sorted.length - 1) * q, i = Math.floor(p), a = sorted[i]!, b = sorted[Math.min(i + 1, sorted.length - 1)]!;
  return a + (b - a) * (p - i);
}
export const median = (xs: readonly number[]): number => quantile([...xs].sort((a, b) => a - b), 0.5);
export const monthKey = (d: string): string => d.slice(0, 7);
export const daysIn = (month: string): number => Number(monthEnd(month + '-01').slice(8));
