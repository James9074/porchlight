import { viewport } from './viewport.svelte';
/** Number that eases to its target; snaps under reduced motion. */
export class Tween {
  v = $state(0); private to = 0; private from = 0; private t0 = 0; private raf = 0;
  constructor(init: number, private ms = 420) { this.v = this.to = init; }
  set(n: number, o: { snap?: boolean; ms?: number } = {}): void {
    if (n === this.to && this.raf === 0) { this.v = n; return; }
    cancelAnimationFrame(this.raf); this.raf = 0; this.to = n;
    if (o.snap || viewport().reduced || !Number.isFinite(n)) { this.v = n; return; }
    this.from = this.v; this.t0 = performance.now(); const ms = o.ms ?? this.ms;
    const step = (now: number) => { const p = Math.min(1, (now - this.t0) / ms); const e = 1 - (1 - p) ** 4; this.v = this.from + (this.to - this.from) * e; this.raf = p < 1 ? requestAnimationFrame(step) : 0; };
    this.raf = requestAnimationFrame(step);
  }
}
