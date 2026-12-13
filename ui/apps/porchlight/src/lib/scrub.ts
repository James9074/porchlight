/** kit scrub, safe when a focused chart goes away: the blur it fires then must not write state in the middle of the teardown. */
import { scrub as base } from '@fm/kit';
import { layout } from './layout.svelte';
type Opts = Parameters<typeof base>[1];
export function scrub(node: HTMLElement | SVGElement, opts: Opts) {
  let o = opts, dead = false;
  const wrap = (): Opts => ({ ...o, onmove: (x, y, k) => { if (x === null && k === 'key') queueMicrotask(() => { if (!dead) o.onmove(x, y, k); }); else o.onmove(x === null ? null : x / layout.z, y / layout.z, k); }, onkey: (d, b, e) => o.onkey?.(d, b, e), onend: () => o.onend?.() });
  const a = base(node, wrap());
  // A slider answers Home, End and the page keys: ends by stepping until it stops, pages as Shift + arrow.
  const keys = (e: Event) => { const k = (e as KeyboardEvent).key, d = k === 'Home' || k === 'PageUp' ? -1 : k === 'End' || k === 'PageDown' ? 1 : 0; if (!d || !o.onkey) return; e.preventDefault(); const n = k === 'Home' || k === 'End' ? 260 : 1; for (let i = 0; i < n; i++) o.onkey(d as -1 | 1, true, e as KeyboardEvent); };
  node.addEventListener('keydown', keys);
  return { update(n: Opts) { o = n; }, destroy() { dead = true; node.removeEventListener('keydown', keys); a.destroy(); } };
}
