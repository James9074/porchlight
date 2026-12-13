/** Windowed rows of uniform height inside a scroll container. */
export class Virtual {
  rowH = $state(44); over = 8; top = $state(0); height = $state(600); rows = $state(0);
  constructor(rowH: number, over = 8) { this.rowH = rowH; this.over = over; }
  start = $derived(Math.max(0, Math.floor(this.top / this.rowH) - this.over));
  end = $derived(Math.min(this.rows, Math.ceil((this.top + this.height) / this.rowH) + this.over));
  padTop = $derived(this.start * this.rowH); padBottom = $derived(Math.max(0, (this.rows - this.end) * this.rowH));
  action = (node: HTMLElement) => { const on = () => { this.top = node.scrollTop; }; const ro = new ResizeObserver(() => { this.height = node.clientHeight; }); ro.observe(node); node.addEventListener('scroll', on, { passive: true }); on(); return { destroy() { ro.disconnect(); node.removeEventListener('scroll', on); } }; };
}
