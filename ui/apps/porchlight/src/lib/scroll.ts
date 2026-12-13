/**
 * Scroll memory: per place and pane, plus what the person was last reading (section and how far into it), so a fold, an unfold
 * or a turn brings the same thing back. Only the person's own scrolling moves that mark: the clamping a resize causes does not.
 */
import { rect } from './layout.svelte';
const tops = new Map<string, number>();
interface Anchor { id: string; /** Where the section's top was, from the scroller's top: pixels below it, or a share of the section above it. */ below: number; into: number }
const anchors = new Map<string, Anchor>();
let byHand = true;
const hand = () => { byHand = true; };
for (const e of ['wheel', 'touchmove', 'pointerdown', 'keydown']) addEventListener(e, hand, { passive: true, capture: true });
addEventListener('resize', () => { byHand = false; });
export function keepScroll(node: HTMLElement, o: { key: string; on?: (top: number) => void }) {
  let cur = o; node.scrollTop = tops.get(o.key) ?? 0;
  const on = () => {
    if (node.scrollHeight <= node.clientHeight + 1) return; // not the scroller in this layout
    tops.set(cur.key, node.scrollTop); cur.on?.(node.scrollTop);
    if (!byHand) return;
    const place = cur.key.split('|')[0]!, top = rect(node).top;
    if (node.scrollTop < 8) { anchors.delete(place); return; }
    // Visual order, not document order: a phone interleaves sections with CSS order.
    let best: HTMLElement | null = null, y0 = -Infinity;
    for (const a of node.querySelectorAll<HTMLElement>('[data-anchor]')) { const y = rect(a).top; if (y <= top + 24 && y > y0) { y0 = y; best = a; } }
    if (best) anchors.set(place, { id: best.dataset.anchor!, below: Math.max(0, y0 - top), into: Math.max(0, top - y0) / Math.max(1, best.offsetHeight) });
  };
  node.addEventListener('scroll', on, { passive: true });
  return { update(n: typeof o) { if (n.key !== cur.key) { cur = n; node.scrollTop = tops.get(n.key) ?? 0; } else cur = n; }, destroy() { node.removeEventListener('scroll', on); } };
}
/** After a layout switch: bring what was being read back to the top of whichever scroller now holds it. Other panes keep their place. */
export function restoreAnchor(root: HTMLElement, place: string): void {
  const a = anchors.get(place); if (!a) return;
  const el = root.querySelector<HTMLElement>(`[data-anchor="${a.id}"]`); if (!el) return;
  let sc: HTMLElement | null = el.parentElement;
  while (sc && sc !== root && !(/(auto|scroll)/.test(getComputedStyle(sc).overflowY) && sc.scrollHeight > sc.clientHeight + 1)) sc = sc.parentElement;
  if (!sc || sc === root) return;
  byHand = false;
  sc.scrollTop += rect(el).top - rect(sc).top - a.below + Math.round(a.into * el.offsetHeight);
}
