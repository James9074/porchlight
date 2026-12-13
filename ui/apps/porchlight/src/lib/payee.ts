/**
 * One name per payee. A bill may be known by what it is (Rent, Car payment) while the bank names who is paid:
 * everywhere the bill's name leads, and who is paid stands beside it.
 */
import { billList, type MockServer } from '@fm/data';
const memo = new WeakMap<MockServer, { v: number; m: Map<string, string> }>();
function names(s: MockServer): Map<string, string> {
  const hit = memo.get(s); if (hit && hit.v === s.version) return hit.m;
  const m = new Map<string, string>(); if (s.mode !== 'empty') for (const b of billList(s)) if (!b.subscriptionId && !b.minor && KNOWN.has(b.name)) m.set(b.merchantKey, b.name);
  memo.set(s, { v: s.version, m }); return m;
}
const KNOWN = new Set(['Rent', 'Car payment', 'Amazon Store Card']);
/** A bill whose name is not the payee's. */
export const aliased = (title: string): boolean => title === 'Rent' || title === 'Car payment';
export const payee = (s: MockServer, key: string, name: string): string => names(s).get(key) ?? name;
/** Who is paid, when the bill's name is something else. */
export const behind = (s: MockServer, key: string, name: string): string => { const n = names(s).get(key); return n && aliased(n) ? name : ''; };
