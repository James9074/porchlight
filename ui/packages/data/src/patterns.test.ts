/** A pattern that could hang the page (or the nightly run) is never allowed, and an ordinary one always is. */
import { describe, expect, it } from 'vitest';
import cases from '../../../fixtures/patterns.json';
import { patternProblem, safeRegex } from './categorize';

describe('cases the API agrees on (backend/tests/test_patterns.py)', () => {
  it.each(cases.refuse)('refused: %s', (p) => { expect(patternProblem(p)).toBe('Too complex'); expect(safeRegex(p)).toBe(null); });
  it.each(cases.allow)('allowed: %s', (p) => { expect(patternProblem(p)).toBe(null); expect(safeRegex(p)).toBeInstanceOf(RegExp); });
});
describe('odd text', () => {
  it.each(['', '(', ')', 'a)', '[', '[^', '\\', '{', '{2', 'a{,}', '(?', '(?P<', '*', '+', '|', '(|)', '((((', '[a-', 'a{99999}', '('.repeat(400) + ')'.repeat(400)])('%s', (p) => { expect(() => { patternProblem(p); safeRegex(p); }).not.toThrow(); });
});
describe('made up at random', () => {
  const rng = (n: number) => () => { n = (n * 1664525 + 1013904223) >>> 0; return n / 2 ** 32; };
  const TEXTS = ['a'.repeat(26) + '!', 'ab'.repeat(13) + '!', ',a'.repeat(13) + '!', ',ab'.repeat(9) + '!', ' a'.repeat(13) + '!', 'a1'.repeat(13) + '!', 'aab'.repeat(9) + '!', ',,a'.repeat(9) + '!'];
  it('none that is allowed takes long on a text that almost matches', () => {
    const r = rng(Number(process.env.SEED ?? 11)), pick = <X>(xs: readonly X[]): X => xs[Math.floor(r() * xs.length)]!, Q = ['', '', '', '?', '*', '+', '{0,2}', '{1,3}', '{2}', '{9}', '{2,}', '??', '+?'];
    const atom = (d: number): string => { const x = r(); if (d > 0 && x < 0.42) return `${pick(['(', '(?:'])}${alt(d - 1)})`; return pick(['a', 'a', 'b', ',', ' ', '.', '\\w', '\\d', '\\s', '[ab]', '[^,]', '[a-c]']); };
    const seq = (d: number): string => Array.from({ length: 1 + Math.floor(r() * 3) }, () => atom(d) + pick(Q)).join('');
    const alt = (d: number): string => Array.from({ length: r() < 0.3 ? 2 : 1 }, () => seq(d)).join('|');
    let allowed = 0, worst: [number, string] = [0, ''];
    for (let i = 0; i < 12_000; i++) {
      const p = alt(3) + pick(['', '!?', 'b$', 'x', '$', ';']); const rx = safeRegex(p); if (!rx) continue;
      allowed++; for (const t of TEXTS) { const t0 = performance.now(); rx.test(t); const ms = performance.now() - t0; if (ms > worst[0]) worst = [ms, p]; }
      // stop at the first that hangs rather than running for hours
      expect(worst[0], worst[1]).toBeLessThan(250);
    }
    expect(allowed).toBeGreaterThan(800);
  });
});
