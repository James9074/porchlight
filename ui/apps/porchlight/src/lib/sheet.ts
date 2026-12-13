/** Sheet physics. y = 0 is fully open; larger is lower; `closed` is off screen. Touch anywhere, mouse on the handle. */
import { layout } from './layout.svelte';
import { Spring1, rubber, project, haptic } from './motion';
export interface SheetOpts {
  /** Offsets from fully open, ascending, without the closed one. Called at each release so rotation and keyboard are respected. */
  detents: () => number[];
  height: () => number;
  onmove: (y: number) => void;
  onclose: () => void;
  /** Settled on detent i. */
  onrest?: (i: number) => void;
  enabled: () => boolean;
}
const SP = { stiffness: 380, damping: 34 };
export class SheetPhysics {
  y: number; private sp: Spring1; private node: HTMLElement | null = null;
  constructor(private o: SheetOpts) { this.y = 9999; this.sp = new Spring1(9999, (y) => { this.y = y; o.onmove(y); }, SP); }
  open(i = 0) { const d = this.o.detents(); this.sp.jump(this.o.height()); this.sp.set(d[Math.min(i, d.length - 1)] ?? 0, 0, () => this.o.onrest?.(i), SP); }
  to(i: number, v = 0) { const d = this.o.detents(); const t = d[Math.min(i, d.length - 1)] ?? 0; this.sp.set(t, v, () => this.o.onrest?.(i), SP); }
  shut(v = 0, done?: () => void) { this.sp.set(this.o.height(), v, done, { stiffness: 320, damping: 38 }); }
  jump(y: number) { this.sp.jump(y); }
  /** Svelte action for the sheet element. Children marked [data-sheet-scroll] scroll once the sheet is fully open. */
  action = (node: HTMLElement) => {
    this.node = node; let sy = 0, sx = 0, y0 = 0, own: boolean | null = null, hist: { t: number; y: number }[] = [], scroller: HTMLElement | null = null, id = -1, last = 0;
    const begin = (x: number, y: number, t: EventTarget | null) => { sx = x; sy = y; y0 = this.y; own = null; hist = [{ t: performance.now(), y }]; scroller = (t as HTMLElement | null)?.closest?.<HTMLElement>('[data-sheet-scroll]') ?? null; };
    const move = (x: number, y: number): boolean => {
      const dy = y - sy, dx = x - sx; hist.push({ t: performance.now(), y }); if (hist.length > 20) hist.shift();
      if (own === null) {
        if (Math.hypot(dx, dy) < 6) return false;
        if (Math.abs(dx) > Math.abs(dy)) own = false;
        else if (!scroller) own = true;
        else own = this.y > 1 ? true : dy > 0 && scroller.scrollTop <= 0;
        if (own) { this.sp.stop(); y0 = this.y; sy = y; }
      }
      if (!own) return false;
      let ny = y0 + (y - sy); if (ny < 0) ny = -rubber(-ny, 300);
      this.sp.jump(ny); last = ny; return true;
    };
    const end = () => {
      if (!own) return; own = null;
      const now = performance.now(), h = hist.filter((p) => now - p.t < 100), a = h[0], b = h[h.length - 1];
      const v = a && b && b.t > a.t ? (b.y - a.y) / (b.t - a.t) : 0, H = this.o.height(), d = this.o.detents(), rest = project(this.y, v);
      let best = H, bd = Math.abs(rest - H * (d.length > 1 ? 1 : .86)), bi = -1; d.forEach((q, i) => { const k = Math.abs(rest - q); if (k < bd) { bd = k; best = q; bi = i; } });
      if (bi < 0) { haptic(4); this.o.onclose(); this.shut(v * 1000); } else { if (Math.abs(last - best) > 40) haptic(4); this.sp.set(best, v * 1000, () => this.o.onrest?.(bi), SP); }
    };
    const ts = (e: TouchEvent) => { if (!this.o.enabled() || e.touches.length > 1 || (e.target as HTMLElement).closest('[data-no-sheet]')) return; const t = e.touches[0]!; id = t.identifier; begin(t.clientX, t.clientY, e.target); };
    const tm = (e: TouchEvent) => { if (id < 0) return; const t = [...e.touches].find((k) => k.identifier === id); if (t && move(t.clientX, t.clientY) && e.cancelable) e.preventDefault(); };
    /** Taken away by the browser: back to the nearest detent, never closed. */
    const tc = () => { id = -1; if (!own) return; own = null; const d = this.o.detents(); let best = d[0] ?? 0; for (const q of d) if (Math.abs(q - this.y) < Math.abs(best - this.y)) best = q; this.sp.set(best, 0, undefined, SP); };
    const te = (e: TouchEvent) => { if (![...e.touches].some((k) => k.identifier === id)) { id = -1; end(); } };
    const pd = (e: PointerEvent) => { if (e.pointerType !== 'mouse' || !this.o.enabled() || !(e.target as HTMLElement).closest('[data-sheet-handle]') || (e.target as HTMLElement).closest('button,a,input')) return; begin(e.clientX / layout.z, e.clientY / layout.z, null); node.setPointerCapture(e.pointerId);
      const pm = (m: PointerEvent) => { move(m.clientX / layout.z, m.clientY / layout.z); }, pu = () => { node.removeEventListener('pointermove', pm); node.removeEventListener('pointerup', pu); end(); }; node.addEventListener('pointermove', pm); node.addEventListener('pointerup', pu); };
    node.addEventListener('touchstart', ts, { passive: true }); node.addEventListener('touchmove', tm, { passive: false }); node.addEventListener('touchend', te); node.addEventListener('touchcancel', tc); node.addEventListener('pointerdown', pd);
    return { destroy: () => { this.sp.stop(); this.node = null; node.removeEventListener('touchstart', ts); node.removeEventListener('touchmove', tm); node.removeEventListener('touchend', te); node.removeEventListener('touchcancel', tc); node.removeEventListener('pointerdown', pd); } };
  };
}
