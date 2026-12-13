/**
 * Sideways drag that can be taken away. The browser cancels a drag when it starts to scroll, and a cancelled pointer reports
 * position 0,0: that is never a release. A drag also ends without acting when the window or the element changes size under it.
 */
import { layout } from './layout.svelte';
export interface DragMove { dx: number; /** px per ms. */ vx: number; first: boolean; last: boolean; /** Taken away: spring back, run nothing. */ cancel: boolean }
export interface DragOpts { onmove: (d: DragMove) => void; filter?: (e: PointerEvent) => boolean }
/** Clearly sideways, and far enough, before it is ours. */
const FAR = 14, LEAN = 1.5;
export function drag(node: HTMLElement, opts: DragOpts) {
  let o = opts, id = -1, sx = 0, sy = 0, active = false, first = true, w = 0, hist: { t: number; x: number }[] = [];
  node.style.touchAction = 'pan-y';
  const vel = () => { const now = performance.now(), h = hist.filter((p) => now - p.t < 90); if (h.length < 2) return 0; const a = h[0]!, b = h[h.length - 1]!; return (b.x - a.x) / Math.max(1, b.t - a.t); };
  const drop = () => { if (id === -1) return; const was = active; id = -1; active = false; if (was) o.onmove({ dx: 0, vx: 0, first: false, last: true, cancel: true }); };
  const down = (e: PointerEvent) => { if (e.button !== 0 || id !== -1 || (o.filter && !o.filter(e))) return; id = e.pointerId; sx = e.clientX; sy = e.clientY; w = node.offsetWidth; active = false; first = true; hist = [{ t: performance.now(), x: sx / layout.z }]; };
  const move = (e: PointerEvent) => {
    if (e.pointerId !== id) return;
    const dx = (e.clientX - sx) / layout.z, ax = Math.abs(dx), ay = Math.abs(e.clientY - sy) / layout.z;
    hist.push({ t: performance.now(), x: e.clientX / layout.z }); if (hist.length > 24) hist.shift();
    if (!active) {
      if (ay > 10 && ax < LEAN * ay) { id = -1; return; }
      if (ax < FAR || ax < LEAN * ay) return;
      active = true; try { node.setPointerCapture(id); } catch { /* released */ }
    }
    o.onmove({ dx, vx: vel(), first, last: false, cancel: false }); first = false;
  };
  const up = (e: PointerEvent) => {
    if (e.pointerId !== id) return; const was = active; id = -1; active = false; if (!was) return;
    o.onmove({ dx: (e.clientX - sx) / layout.z, vx: vel(), first: false, last: true, cancel: false });
    const stop = (c: Event) => { c.stopPropagation(); c.preventDefault(); };
    node.addEventListener('click', stop, { capture: true, once: true }); setTimeout(() => node.removeEventListener('click', stop, true), 50);
  };
  const cancel = (e: PointerEvent) => { if (e.pointerId === id) drop(); };
  const ro = new ResizeObserver(() => { if (id !== -1 && node.offsetWidth !== w) drop(); }); ro.observe(node);
  node.addEventListener('pointerdown', down); node.addEventListener('pointermove', move); node.addEventListener('pointerup', up); node.addEventListener('pointercancel', cancel); addEventListener('resize', drop);
  return { update(n: DragOpts) { o = n; }, destroy() { ro.disconnect(); node.removeEventListener('pointerdown', down); node.removeEventListener('pointermove', move); node.removeEventListener('pointerup', up); node.removeEventListener('pointercancel', cancel); removeEventListener('resize', drop); } };
}
