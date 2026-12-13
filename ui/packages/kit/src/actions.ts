import { tick } from 'svelte';
/** How many open dialogs keep a part of the page inert: the last one to close lets it go. */
const inertBy = new WeakMap<HTMLElement, number>();
/** Modal behaviour for dialogs and sheets: traps focus, makes the rest inert, Esc closes, restores focus. */
export function modal(node: HTMLElement, opts: { onclose: () => void; initial?: string; inertRoot?: string }) {
  let o = opts; const prev = document.activeElement as HTMLElement | null;
  const root = o.inertRoot ? document.querySelector<HTMLElement>(o.inertRoot) : null;
  const holds = !!root && !root.contains(node); if (holds) { inertBy.set(root, (inertBy.get(root) ?? 0) + 1); root.inert = true; }
  const focusables = () => [...node.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])')].filter((e) => e.offsetParent !== null);
  void tick().then(() => { const t = (o.initial ? node.querySelector<HTMLElement>(o.initial) : null) ?? focusables()[0] ?? node; t.focus({ preventScroll: true }); });
  const key = (e: KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); o.onclose(); return; }
    if (e.key !== 'Tab') return;
    const f = focusables(); if (!f.length) { e.preventDefault(); return; }
    const first = f[0]!, last = f[f.length - 1]!;
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  node.addEventListener('keydown', key);
  return { update(n: typeof opts) { o = n; }, destroy() { node.removeEventListener('keydown', key); if (holds) { const n = (inertBy.get(root) ?? 1) - 1; inertBy.set(root, n); if (n <= 0) root.inert = false; } if (prev?.isConnected) prev.focus({ preventScroll: true }); } };
}
export function clickOutside(node: HTMLElement, fn: () => void) {
  let f = fn; const on = (e: PointerEvent) => { if (!node.contains(e.target as Node)) f(); };
  const t = setTimeout(() => addEventListener('pointerdown', on, true), 0);
  return { update(n: () => void) { f = n; }, destroy() { clearTimeout(t); removeEventListener('pointerdown', on, true); } };
}
export interface DragInfo { x: number; y: number; dx: number; dy: number; vx: number; vy: number; first: boolean; last: boolean; /** The browser took the gesture: end where it was, without a fling. */ cancelled?: boolean; event: PointerEvent }
/** Pointer drag with axis lock and velocity. axis 'x' leaves vertical scrolling to the browser (set touch-action accordingly). */
export function drag(node: HTMLElement, opts: { axis?: 'x' | 'y' | 'both'; threshold?: number; onmove: (d: DragInfo) => void; filter?: (e: PointerEvent) => boolean }) {
  let o = opts, id = -1, sx = 0, sy = 0, active = false, hist: { t: number; x: number; y: number }[] = [], first = true;
  node.style.touchAction = o.axis === 'x' ? 'pan-y' : o.axis === 'y' ? 'pan-x' : 'none';
  const vel = () => { const now = performance.now(); const h = hist.filter((p) => now - p.t < 90); if (h.length < 2) return [0, 0]; const a = h[0]!, b = h[h.length - 1]!, dt = Math.max(1, b.t - a.t); return [(b.x - a.x) / dt, (b.y - a.y) / dt]; };
  const info = (e: PointerEvent, last: boolean): DragInfo => { const [vx, vy] = vel(); return { x: e.clientX, y: e.clientY, dx: e.clientX - sx, dy: e.clientY - sy, vx: vx!, vy: vy!, first, last, event: e }; };
  const down = (e: PointerEvent) => { if (e.button !== 0 || id !== -1 || (o.filter && !o.filter(e))) return; id = e.pointerId; sx = e.clientX; sy = e.clientY; active = false; first = true; hist = [{ t: performance.now(), x: sx, y: sy }]; };
  const move = (e: PointerEvent) => {
    if (e.pointerId !== id) return; hist.push({ t: performance.now(), x: e.clientX, y: e.clientY }); if (hist.length > 24) hist.shift();
    const dx = Math.abs(e.clientX - sx), dy = Math.abs(e.clientY - sy), th = o.threshold ?? 8;
    if (!active) { if (Math.max(dx, dy) < th) return; if ((o.axis === 'x' && dy > dx) || (o.axis === 'y' && dx > dy)) { id = -1; return; } active = true; try { node.setPointerCapture(id); } catch { /* released */ } }
    o.onmove(info(e, false)); first = false;
  };
  const up = (e: PointerEvent) => { if (e.pointerId !== id) return; id = -1; if (active) { o.onmove(info(e, true)); const stop = (c: Event) => { c.stopPropagation(); c.preventDefault(); }; node.addEventListener('click', stop, { capture: true, once: true }); setTimeout(() => node.removeEventListener('click', stop, true), 50); } active = false; };
  // a cancelled pointer reports no place of its own: the last one seen counts, at rest
  const cancel = (e: PointerEvent) => { if (e.pointerId !== id) return; id = -1; if (active) { const p = hist[hist.length - 1] ?? { x: sx, y: sy }; o.onmove({ x: p.x, y: p.y, dx: p.x - sx, dy: p.y - sy, vx: 0, vy: 0, first, last: true, cancelled: true, event: e }); } active = false; };
  node.addEventListener('pointerdown', down); node.addEventListener('pointermove', move); node.addEventListener('pointerup', up); node.addEventListener('pointercancel', cancel);
  return { update(n: typeof opts) { o = n; }, destroy() { node.removeEventListener('pointerdown', down); node.removeEventListener('pointermove', move); node.removeEventListener('pointerup', up); node.removeEventListener('pointercancel', cancel); } };
}
/** A short vibration, where the browser allows one. */
export const buzz = (ms = 8): void => { try { if ((navigator as { userActivation?: { hasBeenActive: boolean } }).userActivation?.hasBeenActive !== false) navigator.vibrate?.(ms); } catch { /* fine */ } };
/** Long-press (touch) or context-menu (mouse) reveal. */
export function longpress(node: HTMLElement, fn: (e: PointerEvent | MouseEvent) => void) {
  let f = fn, t = 0, x = 0, y = 0;
  const down = (e: PointerEvent) => { if (e.pointerType === 'mouse') return; x = e.clientX; y = e.clientY; t = window.setTimeout(() => { f(e); buzz(); }, 420); };
  const move = (e: PointerEvent) => { if (Math.hypot(e.clientX - x, e.clientY - y) > 10) clearTimeout(t); };
  const end = () => clearTimeout(t); const ctx = (e: MouseEvent) => { e.preventDefault(); f(e); };
  node.addEventListener('pointerdown', down); node.addEventListener('pointermove', move); node.addEventListener('pointerup', end); node.addEventListener('pointercancel', end); node.addEventListener('contextmenu', ctx);
  return { update(n: typeof fn) { f = n; }, destroy() { end(); node.removeEventListener('pointerdown', down); node.removeEventListener('pointermove', move); node.removeEventListener('pointerup', end); node.removeEventListener('pointercancel', end); node.removeEventListener('contextmenu', ctx); } };
}
/** Reports content-box size. */
export function size(node: HTMLElement, fn: (w: number, h: number) => void) {
  let f = fn; const ro = new ResizeObserver((es) => { const r = es[es.length - 1]!.contentRect; f(r.width, r.height); }); ro.observe(node);
  return { update(n: typeof fn) { f = n; }, destroy() { ro.disconnect(); } };
}
/** Chart scrubbing: mouse hover, touch-drag (vertical scroll still works) and arrow keys, all as an x in node coordinates. null = leave. */
export function scrub(node: HTMLElement | SVGElement, opts: { onmove: (x: number | null, y: number, kind: 'mouse' | 'touch' | 'key') => void; onkey?: (dir: -1 | 1, big: boolean, e: KeyboardEvent) => void; onend?: () => void }) {
  let o = opts, touching = false; const el = node as HTMLElement; el.style.touchAction = 'pan-y';
  const at = (e: PointerEvent): [number, number] => { const r = el.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const move = (e: PointerEvent) => { if (e.pointerType === 'mouse' || touching) o.onmove(...at(e), e.pointerType === 'mouse' ? 'mouse' : 'touch'); };
  const down = (e: PointerEvent) => { if (e.pointerType !== 'mouse') { touching = true; try { el.setPointerCapture(e.pointerId); } catch { /* */ } } o.onmove(...at(e), e.pointerType === 'mouse' ? 'mouse' : 'touch'); };
  const up = (e: PointerEvent) => { if (e.pointerType !== 'mouse') { touching = false; o.onmove(null, 0, 'touch'); } o.onend?.(); };
  const leave = (e: PointerEvent) => { if (e.pointerType === 'mouse') o.onmove(null, 0, 'mouse'); };
  const key = (e: KeyboardEvent) => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); o.onkey?.(e.key === 'ArrowLeft' ? -1 : 1, e.shiftKey, e); } else if (e.key === 'Escape') o.onmove(null, 0, 'key'); };
  const blur = () => o.onmove(null, 0, 'key');
  el.addEventListener('pointermove', move as EventListener); el.addEventListener('pointerdown', down as EventListener); el.addEventListener('pointerup', up as EventListener); el.addEventListener('pointercancel', up as EventListener); el.addEventListener('pointerleave', leave as EventListener); el.addEventListener('keydown', key as EventListener); el.addEventListener('blur', blur);
  return { update(n: typeof opts) { o = n; }, destroy() { el.removeEventListener('pointermove', move as EventListener); el.removeEventListener('pointerdown', down as EventListener); el.removeEventListener('pointerup', up as EventListener); el.removeEventListener('pointercancel', up as EventListener); el.removeEventListener('pointerleave', leave as EventListener); el.removeEventListener('keydown', key as EventListener); el.removeEventListener('blur', blur); } };
}
/** Arrow-key roving focus inside a list/grid/tablist. */
export function roving(node: HTMLElement, opts: { selector: string; orientation?: 'vertical' | 'horizontal' | 'both'; onactive?: (el: HTMLElement) => void }) {
  let o = opts; const items = () => [...node.querySelectorAll<HTMLElement>(o.selector)];
  const key = (e: KeyboardEvent) => {
    const it = items(), i = it.indexOf(document.activeElement as HTMLElement); if (i < 0) return; const v = o.orientation ?? 'vertical';
    let n = i; if ((e.key === 'ArrowDown' && v !== 'horizontal') || (e.key === 'ArrowRight' && v !== 'vertical')) n = Math.min(it.length - 1, i + 1); else if ((e.key === 'ArrowUp' && v !== 'horizontal') || (e.key === 'ArrowLeft' && v !== 'vertical')) n = Math.max(0, i - 1); else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = it.length - 1; else return;
    e.preventDefault(); it[n]?.focus(); if (it[n]) o.onactive?.(it[n]!);
  };
  node.addEventListener('keydown', key); return { update(n: typeof opts) { o = n; }, destroy() { node.removeEventListener('keydown', key); } };
}
