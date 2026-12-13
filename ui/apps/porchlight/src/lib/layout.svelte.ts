/** Layout class. One value, debounced 120 ms with hysteresis, so a fold or unfold is one clean switch. Everything finer is container queries. */
export type Layout = 'phone' | 'split' | 'tall' | 'desk' | 'wide' | 'ultra';
const pick = (w: number, h: number, now: Layout | null): Layout => {
  const k = (edge: number, above: Layout[]) => edge + (now === null ? 0 : above.includes(now) ? -12 : 12);
  if (w >= k(4200, ['ultra'])) return 'ultra';
  if (w >= k(2200, ['wide', 'ultra'])) return 'wide';
  if (w >= k(1120, ['desk', 'wide', 'ultra'])) return 'desk';
  // Side by side needs two panes worth having; one above the other only needs the width.
  if (w > h ? w >= k(740, ['split', 'desk', 'wide', 'ultra']) : w >= k(620, ['split', 'tall', 'desk', 'wide', 'ultra'])) return w > h ? 'split' : 'tall';
  return 'phone';
};
/** The page's own zoom (base.css). Browsers give rectangles and pointers in window pixels, everything else in the page's. */
const zoom = () => parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
const Z = zoom();
class LayoutState {
  z = $state(Z);
  /** The window in the page's pixels. */
  w = $state(innerWidth / Z); h = $state(innerHeight / Z);
  /** Text size against 16 px: 200% text zoom is 2, and the layout behaves as if the window were half as wide. */
  scale = $state(1);
  cls = $state<Layout>(pick(innerWidth / Z, innerHeight / Z, null));
  coarse = $state(matchMedia('(pointer: coarse)').matches);
  reduced = $state(matchMedia('(prefers-reduced-motion: reduce)').matches);
  /** Height taken by the on-screen keyboard. */
  kb = $state(0);
  private t = 0;
  phone = $derived(this.cls === 'phone');
  split = $derived(this.cls === 'split');
  tall = $derived(this.cls === 'tall');
  /** Two panes about a crease. */
  fold = $derived(this.cls === 'split' || this.cls === 'tall');
  desk = $derived(this.cls === 'desk' || this.cls === 'wide' || this.cls === 'ultra');
  wide = $derived(this.cls === 'wide' || this.cls === 'ultra');
  /** Fixed chrome must be lean. */
  short = $derived(this.h < 620);
  /** Half a screen or a short one: a pushed page carries its title in the bar. */
  lean = $derived(this.fold || this.h < 720);
  constructor() {
    this.units();
    addEventListener('resize', () => { clearTimeout(this.t); this.t = window.setTimeout(() => this.read(), 120); });
    matchMedia('(pointer: coarse)').addEventListener?.('change', (e) => { this.coarse = e.matches; });
    // A mouse plugged in or taken away changes the page's zoom without a resize.
    matchMedia('(hover: hover) and (pointer: fine)').addEventListener?.('change', () => this.read());
    matchMedia('(prefers-reduced-motion: reduce)').addEventListener?.('change', (e) => { this.reduced = e.matches; });
    const probe = document.createElement('div'); probe.style.cssText = 'position:absolute;width:1rem;height:0;visibility:hidden;pointer-events:none;top:0;left:0'; document.body.append(probe);
    new ResizeObserver(() => { const s = probe.offsetWidth / 16 || 1; if (Math.abs(s - this.scale) < .02) return; this.scale = s; document.documentElement.toggleAttribute('data-big', s >= 1.4); this.read(); }).observe(probe);
    // The page shrinks with the keyboard where the host allows it, so sheets stay above it by themselves.
    const meta = document.querySelector<HTMLMetaElement>('meta[name=viewport]'); if (meta && !/interactive-widget/.test(meta.content)) meta.content += ', interactive-widget=resizes-content';
    const vv = window.visualViewport;
    vv?.addEventListener('resize', () => { this.kb = Math.max(0, Math.round((innerHeight - vv.height - vv.offsetTop) / this.z)); });
  }
  private read() { this.z = zoom(); this.w = innerWidth / this.z; this.h = innerHeight / this.z; this.units(); this.cls = pick(this.w / this.scale, this.h / this.scale, this.cls); }
  /** 1vw and 1vh in the page's pixels: browsers differ on whether their own follow the zoom. */
  private units() { const s = document.documentElement.style; s.setProperty('--vw', `${this.w / 100}px`); s.setProperty('--vh', `${this.h / 100}px`); }
}
export const layout = new LayoutState();
/** An element's rectangle in the page's pixels, for use with scrollTop, offsetHeight, chart coordinates and styles. */
export function rect(el: Element): DOMRect { const r = el.getBoundingClientRect(), z = layout.z; return z === 1 ? r : new DOMRect(r.x / z, r.y / z, r.width / z, r.height / z); }
