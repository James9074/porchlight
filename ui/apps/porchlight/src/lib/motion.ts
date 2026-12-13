/** Springs and haptics. One integrator for every sheet, swipe and card so they feel like the same material. */
import { layout } from './layout.svelte';
export interface SpringOpts { stiffness?: number; damping?: number; precision?: number }
/** 1-D spring. Interruptible: set() from any position keeps the current velocity. */
export class Spring1 {
  x: number; v = 0; private to: number; private raf = 0; private last = 0; private done: (() => void) | null = null;
  constructor(x: number, private on: (x: number) => void, private o: SpringOpts = {}) { this.x = this.to = x; }
  get moving() { return this.raf !== 0; }
  jump(x: number) { this.stop(); this.x = this.to = x; this.v = 0; this.on(x); }
  set(to: number, v?: number, done?: () => void, o?: SpringOpts) {
    this.to = to; if (v !== undefined) this.v = v; this.done = done ?? null; if (o) this.o = o;
    if (layout.reduced) { this.jump(to); this.done?.(); return; }
    if (!this.raf) { this.last = performance.now(); this.raf = requestAnimationFrame(this.step); }
  }
  stop() { cancelAnimationFrame(this.raf); this.raf = 0; }
  private step = (now: number) => {
    const k = this.o.stiffness ?? 420, c = this.o.damping ?? 36, eps = this.o.precision ?? .4;
    let dt = Math.min(.04, (now - this.last) / 1000); this.last = now;
    while (dt > 0) { const h = Math.min(dt, 1 / 240); const a = -k * (this.x - this.to) - c * this.v; this.v += a * h; this.x += this.v * h; dt -= h; }
    if (Math.abs(this.x - this.to) < eps && Math.abs(this.v) < eps * 20) { this.x = this.to; this.v = 0; this.raf = 0; this.on(this.x); const d = this.done; this.done = null; d?.(); return; }
    this.on(this.x); this.raf = requestAnimationFrame(this.step);
  };
}
/** Resistance past an edge. */
export const rubber = (over: number, dim: number): number => (over * dim * .55) / (dim + .55 * Math.abs(over));
/** Where a fling would come to rest (px, px/ms). */
export const project = (x: number, v: number): number => x + v * 160;
/** Before the first tap the browser blocks vibration and logs an error. */
export const haptic = (ms = 6): void => { if (!navigator.userActivation?.hasBeenActive) return; try { navigator.vibrate?.(ms); } catch { /* not here */ } };
