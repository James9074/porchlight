/**
 * Which categories to offer for a merchant, best first. What the merchant itself says comes first (filed before, known name),
 * then what its name and the size of the purchase allow, then what is used most. Nothing implausible for the amount is offered.
 */
import { tidy, spending, subscriptionList, type MockServer, type SpendRow } from '@fm/data';
/** A single purchase above this is not offered in that category. Absent = no ceiling. */
const CEILING: Record<string, number> = { dining: 600, groceries: 700, fuel: 200, transport: 400, subscriptions: 400, entertainment: 1500, kids: 1200, pets: 1200, personal_care: 500, fitness: 800, utilities: 900, cash: 1000, health: 6000, gifts: 25000, home_services: 20000, insurance: 5000, auto: 8000 };
/** Below this it would be odd. */
const FLOOR: Record<string, number> = { travel: 15, home_services: 12, gifts: 4, insurance: 10, auto: 8, health: 8, utilities: 8 };
/** What a name says, for merchants nothing else is known about. The first hit leads, the rest of its list follows. */
const KIND: readonly [RegExp, readonly string[]][] = [
  [/laundr|laundromat|coinmach|dry ?clean/i, ['personal_care', 'home_services', 'travel']],
  [/choco|candy|fudge|confiserie|confection|sweets/i, ['dining', 'groceries', 'gifts']],
  [/cookies?|bak(ery|e)\b|donut|gelato|ice ?cream|cream\b|cakes?\b|berry\b|squeeze|caf[eé]|coffee|espresso|roast|brew|beer|\btea\b|bistro|kitchen|taco|pizz|burgers?\b|hot dogs?|biscuit|grill|\bbar\b|\bpub\b|tavern|diner|eatery|restaurant|winery|vineyard|ramen|sushi|snack|catering|concession|gastro|f&b|steak|chicken/i, ['dining', 'groceries', 'travel']],
  [/(?<!world )market|grocer|foods?\b|farms?\b|produce|orchard|butcher|creamery|cheese/i, ['groceries', 'dining', 'shopping']],
  [/transport for|park ?(whiz|mobile|ing)|valet|charging|toll|metro\b|transit|taxi/i, ['transport', 'travel', 'auto']],
  [/\bhotel|\binn\b|resort|airport|lodge|manor/i, ['travel', 'dining', 'entertainment']],
  [/\.aero|^clear$|global entry|e?visa\b|departures|, [A-Z]{3}$/, ['travel', 'subscriptions']],
  [/rail(road|way)?\b|\btours?\b|holiday|state (park|beach)|\bpier\b|parks?$|beach|mountain|museum|science center|theat(er|re)|cinema|game|arcade|convention|aquarium|\bzoo\b/i, ['entertainment', 'travel']],
  [/\b(baby|babies|kids?|child(ren)?s?|toys?|dance|preschool|plush|facepaint)\b/i, ['kids', 'shopping', 'gifts']],
  [/card game|board game/i, ['entertainment', 'shopping']],
  [/book|\blearn|\bread\b/i, ['shopping', 'kids', 'gifts']],
  [/park store|gift ?shop|gallery|souvenir/i, ['shopping', 'travel', 'gifts']],
  [/candle|florist|flower|mercantile|christmas|gift|dry goods|trading|pottery|clay|studio|handmade|photo|framing|soap|arts?\b/i, ['shopping', 'gifts', 'kids']],
  [/\b(tees?|hats?|shoes?|shirts?|apparel|clothing|boutique|couture|jewel\w*|outlets?|shop)\b/i, ['shopping', 'gifts', 'kids']],
  [/nursery|garden|lawn|landscap|hardware|plumb|electric\b|\bpest|\bpaint\b|\broof|hvac/i, ['home_services', 'shopping']],
  [/hair|salon|\bspa\b|nails?\b|barber|beauty/i, ['personal_care', 'health']],
  [/^run for|fitness|\bgym\b|yoga/i, ['fitness', 'shopping']],
  [/postal|^ups |^usps|fedex|shipping/i, ['shopping', 'gifts']],
  [/^ring$|\bplan\b|software|cloud|hosting|\bapp\b/i, ['subscriptions', 'utilities']],
];
/** Shops that sell for babies and children, whatever their name says. */
const FOR_KIDS = /\b(bab(y|ies)|kids?|child(ren)?('?s)?|toys?|preschool|daycare|montessori|\w*garten|plush|\w*bab(y|ies))\b/i;
/** Where a merchant of this category most often belongs when the first answer is wrong. */
const NEAR: Record<string, readonly string[]> = {
  shopping: ['gifts', 'kids'], gifts: ['shopping', 'kids'], kids: ['shopping', 'gifts', 'entertainment'], travel: ['transport'], dining: ['groceries', 'travel'], groceries: ['dining', 'shopping'],
  entertainment: ['subscriptions', 'kids'], subscriptions: ['entertainment', 'shopping'], fuel: ['groceries', 'auto'], auto: ['transport', 'fuel'], transport: ['travel', 'auto'], health: ['personal_care', 'fitness'], personal_care: ['health', 'shopping'], fitness: ['health', 'shopping'],
  home_services: ['shopping', 'utilities'], utilities: ['home_services', 'subscriptions'], insurance: ['home_services', 'auto'], pets: ['shopping', 'health'], cash: ['travel', 'dining'], taxes: ['government'], government: ['taxes'],
};
const NOT_KIDS = /electronic|automation|audio|tractor|hardware|tools?\b|jewel|wine|brew|burger/i;
const ok = (k: string, row: SpendRow): boolean => row.out <= (CEILING[k] ?? Infinity) && row.out >= (FLOOR[k] ?? 0) && !(k === 'kids' && NOT_KIDS.test(row.merchant));
const memo = new Map<string, { v: string; list: string[] }>();
/** The one category worth pressing without thinking, or null. */
export function sureFor(s: MockServer, rows: readonly SpendRow[]): string | null {
  const g = tidy(s).suggest(rows), r = rows[0], name = r?.merchant ?? '';
  if (g?.why === 'history') return g.category;
  if (r && FOR_KIDS.test(name) && !NOT_KIDS.test(name)) return 'kids';
  if (!g || g.confidence < .5) return null;
  // A shop by default whose name says food, a hotel or a trail: the name is the better guess, and only a guess.
  if (g.category === 'shopping' && !/^(shopping|gifts)$/.test(KIND.find(([rx]) => rx.test(name))?.[1][0] ?? 'shopping')) return null;
  // A streaming service that is on the subscription list is a subscription.
  if (g.category === 'entertainment' && subscriptionList(s).active.some((x) => !x.doubtful && x.id === r?.merchantKey)) return 'subscriptions';
  return g.category;
}
/** How good the first offer is: press without thinking · the name or an earlier purchase points there · nothing to go on. */
export function trustFor(s: MockServer, rows: readonly SpendRow[]): 'sure' | 'likely' | 'none' {
  if (sureFor(s, rows)) return 'sure'; const r = rows[0]; if (!r) return 'none';
  return KIND.some(([rx]) => rx.test(r.merchant)) || spending(s).rows({ merchant: r.merchantKey }).some((x) => x.category && x.cents > 0) ? 'likely' : 'none';
}
export function offerFor(s: MockServer, rows: readonly SpendRow[]): { key: string; sure: boolean } | null { const t = trustFor(s, rows); return t === 'none' ? null : { key: picksFor(s, rows)[0]!, sure: t === 'sure' }; }
/** Categories to offer, best first; at most five, never fewer than one. The first is `sureFor` when there is one. */
export function picksFor(s: MockServer, rows: readonly SpendRow[]): string[] {
  const big = rows.reduce<SpendRow | undefined>((a, r) => (!a || r.out > a.out ? r : a), undefined); if (!big) return [];
  const id = big.key + '|' + rows.length, v = tidy(s).version, hit = memo.get(id); if (hit && hit.v === v) return hit.list;
  const out: string[] = []; const add = (k: string | null | undefined, force = false) => { if (k && k !== 'transfer' && k !== 'income' && !out.includes(k) && (force || ok(k, big))) out.push(k); };
  const sure = sureFor(s, rows); add(sure, true);
  const filed = new Map<string, number>(); for (const r of spending(s).rows({ merchant: big.merchantKey })) if (r.category && r.cents > 0) filed.set(r.category, (filed.get(r.category) ?? 0) + (r.manual ? 3 : 1));
  [...filed].sort((a, b) => b[1] - a[1]).forEach(([k]) => add(k));
  const kind = KIND.find(([rx]) => rx.test(big.merchant)); kind?.[1].forEach((k) => add(k));
  if (sure) NEAR[sure]?.forEach((k) => add(k));
  // Nothing to go on: a shop is the likeliest stranger, a meal only when it costs like one.
  if (!sure && !kind && !out.length) (big.out > 120 ? ['shopping', 'entertainment', 'travel'] : big.out < 60 ? ['shopping', 'dining', 'gifts'] : ['shopping', 'gifts', 'entertainment']).forEach((k) => add(k));
  else if (out.length < 2) NEAR[out[0]!]?.forEach((k) => add(k));
  if (!out.length) out.push('shopping');
  const list = out.slice(0, 5); memo.set(id, { v, list }); return list;
}
