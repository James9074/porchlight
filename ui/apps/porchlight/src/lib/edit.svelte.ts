/** Editing a row's category: the pad's state, and the one path every surface uses to file rows. */
import { tidy, spending, type SpendRow, type QueueGroup } from '@fm/data';
import { app } from './app.svelte';
import { cat } from './cats';
import { sureFor, offerFor } from './suggest';
import { haptic } from './motion';
import { maskName, count } from './fmt';

class Pad {
  rows = $state.raw<readonly SpendRow[]>([]);
  open = $state(false);
  /** How often something was chosen. */
  chosen = $state(0);
  /** When the pad is choosing for the review stack instead of rows. */
  pick: ((category: string) => void) | null = null;
}
export const pad = new Pad();
export function openPad(rows: readonly SpendRow[], pick: ((c: string) => void) | null = null): void { pad.rows = rows; pad.pick = pick; pad.open = true; }
export function categorizeRows(rows: readonly SpendRow[], category: string | null): void {
  if (!rows.length) return;
  const u = tidy(app.s).categorize(rows, category); haptic(8);
  const r = rows[0]!, who = rows.length === 1 || new Set(rows.map((x) => x.merchantKey)).size === 1 ? maskName(r.merchant, r.person) : `${count(rows.length)} transactions`;
  app.done(u, `${who} → ${category ? cat(category).label : 'Uncategorized'}`);
}
const sug = new Map<string, { v: number; c: string | null }>();
/** Suggested category for one row, cached per data version. */
export function suggestFor(row: SpendRow): string | null {
  const v = app.version, hit = sug.get(row.merchantKey);
  if (hit && hit.v === v) return hit.c;
  const c = sureFor(app.s, [row]); sug.set(row.merchantKey, { v, c }); return c;
}
const off = new Map<string, { v: number; o: { key: string; sure: boolean } | null }>();
/** What a list row offers: the sure answer, else a guess, else nothing. The review queue's own rule. */
export function offerRow(row: SpendRow): { key: string; sure: boolean } | null {
  const v = app.version, id = row.merchantKey + '|' + (row.out > 120 ? 'b' : 's'), hit = off.get(id);
  if (hit && hit.v === v) return hit.o;
  const o = offerFor(app.s, [row]); off.set(id, { v, o }); return o;
}
/** Rows as they are now (a detail may hold older objects). */
export const fresh = (rows: readonly SpendRow[]): SpendRow[] => { const sp = spending(app.s); return rows.map((r) => sp.row(r.key) ?? r); };
export type { QueueGroup };
