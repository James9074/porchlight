/** Accounts as a person lists them. Home is split into its value and its loan, so every group adds up and so does the page. */
import { K, accountList, accountName, lensValue, type AccountRow, type MockServer, type WorthLens } from '@fm/data';
import type { GlyphName } from '../../glyph/glyphs';
import type { Family } from '../../lib/cats';
import { nav } from '../../lib/nav.svelte';
import { money } from '../../lib/fmt';
import type { GroupId } from './measures';
export interface Line { id: string; key: string; label: string; sub: string; glyph: GlyphName; family: Family; value: number; day: number | null; pending: boolean; asOf: string | null; stale: boolean; href: string; hist: boolean; measure: string; est: boolean }
export interface Group { id: GroupId; label: string; lines: Line[]; zero: Line[]; total: number; est: boolean; href?: string }
const LOOK: Record<string, { glyph: GlyphName; family: Family }> = { brokerage: { glyph: 'chart', family: 'money' }, retirement: { glyph: 'sunrise', family: 'money' }, '529': { glyph: 'cap', family: 'people' }, bank: { glyph: 'columns', family: 'money' }, home: { glyph: 'housing', family: 'home' }, cars: { glyph: 'car', family: 'around' }, cards: { glyph: 'card', family: 'money' }, other: { glyph: 'note', family: 'money' } };
export const lookOf = (group: string) => LOOK[group] ?? LOOK.other!;
const LABEL: Record<GroupId, string> = { bank: 'Cash', cards: 'Credit cards', invest: 'Investments', property: 'Property', loans: 'Loans' };
const ORDER: GroupId[] = ['bank', 'cards', 'invest', 'property', 'loans'];
const GROUP: Record<string, GroupId> = { brokerage: 'invest', retirement: 'invest', '529': 'invest', bank: 'bank', home: 'property', cars: 'property', other: 'property', cards: 'cards' };
export function groups(s: MockServer, lens: WorthLens): Group[] {
  const by = new Map<GroupId, Line[]>(); const add = (g: GroupId, l: Line) => { const a = by.get(g); if (a) a.push(l); else by.set(g, [l]); };
  const line = (a: AccountRow, o: Partial<Line>): Line => ({ id: a.key, key: a.key, label: a.name.full, sub: a.name.sub, ...lookOf(a.group), value: 0, day: null, pending: false, asOf: a.asOf, stale: a.stale, href: nav.href('account', a.key), hist: a.group !== 'home' && a.group !== 'cars' && a.group !== 'other', est: false, measure: `pl.acct.${a.key}`, ...o });
  for (const a of accountList(s)) {
    const g = GROUP[a.group] ?? 'property';
    if (g === 'property') {
      for (const p of a.parts) if (p.value < 0) add('loans', line(a, { id: p.key, label: a.group === 'home' ? 'Mortgage' : p.label, sub: a.group === 'home' ? '' : a.name.full, glyph: a.group === 'home' ? 'mortgage' : lookOf(a.group).glyph, value: lensValue(p, lens), asOf: p.asOf, stale: p.stale, measure: a.group === 'home' ? 'home.mortgage' : `pl.acct.${a.key}` })); else add('property', line(a, { id: p.key, value: lensValue(p, lens), asOf: p.asOf, stale: p.stale, est: a.group === 'home', measure: a.group === 'home' ? 'home.value' : `pl.acct.${a.key}` }));
      continue;
    }
    add(g, line(a, { value: lens === 'everything' ? a.value : a.spendable, day: lens === 'spendable' && !a.spendable ? null : a.day, pending: a.dayPending, label: a.name.full, sub: lens === 'spendable' && a.spendable && Math.abs(a.spendable - a.value) >= 1 ? `of ${money(a.value)}` : a.name.sub }));
  }
  return ORDER.flatMap((id): Group[] => {
    const all = by.get(id); if (!all) return [];
    const lines = all.filter((l) => Math.abs(l.value) >= .005), zero = lens === 'spendable' ? [] : all.filter((l) => Math.abs(l.value) < .005);
    if (!lines.length && !zero.length) return [];
    return [{ id, label: LABEL[id], lines, zero, total: Math.round(lines.reduce((t, l) => t + l.value, 0) * 100) / 100, est: lines.some((l) => l.est), href: id === 'invest' ? nav.href('investments') : undefined }];
  });
}
export interface Archived { key: string; label: string; sub: string; duplicate: boolean; /** Came in twice and is not archived yet. */ copy?: boolean }
/** Copies that do not count and are still there. */
export function copies(s: MockServer): Archived[] {
  if (s.mode === 'empty') return [];
  return (s.peek<{ id: number; archived: boolean; counted?: boolean }[]>(K.sfAccounts) ?? []).filter((a) => !a.archived && a.counted === false).map((a) => { const n = accountName(s, `sf:${a.id}`); return { key: `sf:${a.id}`, label: n.full, sub: n.sub, duplicate: true, copy: true }; });
}
/** Archived accounts and dead copies, from both stores. */
export function archived(s: MockServer): Archived[] {
  const row = (key: string): Archived => { const n = accountName(s, key); return { key, label: n.full, sub: n.sub, duplicate: n.replaced }; };
  const fid = s.stored<{ id: number; archived: boolean }[]>('/accounts?include_archived=true') ?? [], sf = s.stored<{ id: number; archived: boolean }[]>('/simplefin/accounts?include_archived=true') ?? [];
  if (s.mode === 'empty') return [];
  return [...fid.filter((a) => a.archived).map((a) => row(`fid:${a.id}`)), ...sf.filter((a) => a.archived).map((a) => row(`sf:${a.id}`))];
}
