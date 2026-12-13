/**
 * Ids of things the API does not number: worked out from a name, a day or a symbol, so two things can come out the same (two lines
 * from one merchant, two positions in one account). A list keyed by such an id breaks, and a link to it opens the wrong thing.
 *
 * The first of equals keeps the plain id; the others get a suffix: what tells them apart (`tell`), and a number when that is
 * the same too. `order` says who is first, so the answer does not depend on the order the API happened to list them in.
 * No id made here is ever one that somebody else has.
 */
import { slug } from './names';

export function uniqueIds<X>(xs: readonly X[], plain: (x: X) => string, o: { tell?: (x: X) => string | number; order?: (a: X, b: X) => number } = {}): Map<X, string> {
  const out = new Map<X, string>(), groups = new Map<string, X[]>();
  for (const x of xs) { const k = plain(x), g = groups.get(k); if (g) g.push(x); else groups.set(k, [x]); }
  const taken = new Set(groups.keys());
  for (const [k, g] of groups) {
    const sorted = g.length > 1 && o.order ? [...g].sort(o.order) : g;
    out.set(sorted[0]!, k);
    for (const x of sorted.slice(1)) {
      const what = o.tell ? `${k}-${slug(String(o.tell(x)))}` : k;
      let id = what;
      for (let n = 2; taken.has(id); n++) id = `${what}-${n}`;
      taken.add(id); out.set(x, id);
    }
  }
  return out;
}
/** The same things with ids that differ: those that are alike are numbered in the order they come. The list itself when all differ. */
export function distinct<X extends { id: string }>(xs: X[]): X[] {
  if (new Set(xs.map((x) => x.id)).size === xs.length) return xs;
  const ids = uniqueIds(xs, (x) => x.id);
  return xs.map((x) => (ids.get(x) === x.id ? x : { ...x, id: ids.get(x)! }));
}
/** The same for things that go by `key`. */
export function distinctKeys<X extends { key: string }>(xs: X[]): X[] {
  if (new Set(xs.map((x) => x.key)).size === xs.length) return xs;
  const ids = uniqueIds(xs, (x) => x.key);
  return xs.map((x) => (ids.get(x) === x.key ? x : { ...x, key: ids.get(x)! }));
}
/** Points of a chart in order, one per moment: a quote feed can repeat its last bar. The later one counts. */
export function byTime(xs: readonly { t: number; y: number }[] | null | undefined): { t: number; y: number }[] {
  const at = new Map<number, number>();
  for (const p of xs ?? []) at.set(p.t, p.y);
  return [...at].map(([t, y]) => ({ t, y })).sort((a, b) => a.t - b.t);
}
