/** Category families: one hue per family, one glyph per category. The order is the color-safety order: never re-sort it. */
import { nodeLabel, nodeShort, topNode, type SpendRow, type AheadEvent } from '@fm/data';
import type { GlyphName } from '../glyph/glyphs';
export const FAMILIES = ['home', 'food', 'fun', 'people', 'around', 'travel', 'shopping', 'health', 'money'] as const;
export type Family = (typeof FAMILIES)[number];
export const FAMILY_LABEL: Record<Family, string> = { home: 'Home', food: 'Food', fun: 'Leisure', people: 'Family', around: 'Getting around', travel: 'Travel', shopping: 'Shopping', health: 'Wellbeing', money: 'Money' };
const FAMILY_OF: Record<string, Family> = {
  mortgage: 'home', rent: 'home', housing: 'home', home_services: 'home', utilities: 'home', insurance: 'home',
  groceries: 'food', dining: 'food', entertainment: 'fun', subscriptions: 'fun', kids: 'people', pets: 'people',
  auto: 'around', fuel: 'around', transport: 'around', travel: 'travel', shopping: 'shopping', gifts: 'shopping', personal_care: 'health', health: 'health', fitness: 'health',
};
const GLYPH_OF: Record<string, GlyphName> = {
  mortgage: 'mortgage', rent: 'rent', housing: 'housing', home_services: 'wrench', utilities: 'bolt', insurance: 'umbrella', groceries: 'basket', dining: 'fork', entertainment: 'ticket', subscriptions: 'subs',
  kids: 'teddy', pets: 'paw', auto: 'car', fuel: 'pump', transport: 'bus', travel: 'suitcase', shopping: 'bag', gifts: 'gift', personal_care: 'bottle', health: 'heart', fitness: 'dumbbell',
  taxes: 'percent', government: 'columns', cash: 'note', interest: 'sprout', income: 'income', card_bills: 'card', untagged_eft: 'question', answer: 'question', 'answer:cards': 'question', 'answer:transfer': 'swap', transfer: 'swap',
  uncategorized: 'tag', refunds: 'refund', other: 'note',
};
/** Nodes that are not filed yet: dashed tile, no hue. */
const OPEN = new Set(['uncategorized', 'answer', 'untagged_eft', 'answer:cards', 'answer:transfer', 'transfer']);
export interface Cat { key: string; label: string; short: string; family: Family; glyph: GlyphName; open: boolean }
/** One name per category: a short form is never another word. */
const SHORT: Record<string, string> = { entertainment: 'Entertainment', subscriptions: 'Subscriptions' };
const memo = new Map<string, Cat>();
export function cat(key: string | null | undefined): Cat {
  const k = key || 'uncategorized';
  let c = memo.get(k);
  if (!c) memo.set(k, (c = { key: k, label: k === 'card_bills' ? 'Card bills' : nodeLabel(k), short: SHORT[k] ?? nodeShort(k), family: FAMILY_OF[k] ?? 'money', glyph: GLYPH_OF[k] ?? 'note', open: OPEN.has(k) }));
  return c;
}
/** The category of a ledger row, whatever kind of row it is. */
export function rowCat(r: SpendRow): Cat {
  if (r.spend) return cat(r.node || 'uncategorized');
  if (r.flow === 'income') return cat('income');
  if (r.flow === 'investment_income') return cat('interest');
  if (r.flow === 'transfer' || r.flow === 'portfolio') return { ...cat('transfer'), label: r.flow === 'portfolio' ? 'Trade' : 'Moved', open: false };
  return cat(r.category);
}
export const familyOf = (key: string): Family => cat(key).family;
export { topNode };
/** Tile for a coming event. `node` is the category its merchant is filed under, when known. */
export function eventCat(e: AheadEvent, node: string | null): { glyph: GlyphName; family: Family } {
  if (e.kind === 'payday' || e.kind === 'income') return { glyph: 'income', family: 'money' };
  if (e.kind === 'interest' || e.kind === 'dividend') return { glyph: 'sprout', family: 'money' };
  if (e.kind === 'card-payment') return { glyph: 'card', family: 'money' };
  if (node && node !== 'uncategorized') { const c = cat(node); return { glyph: c.glyph, family: c.family }; }
  if (e.kind === 'subscription') return { glyph: 'subs', family: 'fun' };
  return { glyph: 'calendar', family: 'money' };
}

/** Paying a card is not a shop: it is never drawn as initials. */
export const CARDISH = /\bcard\b.*\bpayment\b/i;
