/** Reactive viewport facts. Layout itself should be CSS (container queries); use this only where behaviour differs. */
const mq = (q: string) => matchMedia(q);
export class Viewport {
  w = $state(innerWidth); h = $state(innerHeight);
  coarse = $state(mq('(pointer: coarse)').matches);
  reduced = $state(mq('(prefers-reduced-motion: reduce)').matches);
  /** Half-folded (tabletop/book) on devices that report it. */
  folded = $state(mq('(device-posture: folded)').matches);
  landscape = $derived(this.w > this.h);
  short = $derived(this.h < 680);
  constructor() {
    addEventListener('resize', () => { this.w = innerWidth; this.h = innerHeight; });
    const bind = (q: string, set: (v: boolean) => void) => mq(q).addEventListener?.('change', (e) => set(e.matches));
    bind('(pointer: coarse)', (v) => { this.coarse = v; });
    bind('(prefers-reduced-motion: reduce)', (v) => { this.reduced = v; });
    bind('(device-posture: folded)', (v) => { this.folded = v; });
  }
}
let vp: Viewport | null = null;
export const viewport = (): Viewport => (vp ??= new Viewport());
