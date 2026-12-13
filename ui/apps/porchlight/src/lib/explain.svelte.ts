import { rect } from './layout.svelte';
/** "Explain this number": one popover for the whole app. */
class Explain {
  id = $state<string | null>(null);
  trail = $state.raw<string[]>([]);
  anchor = $state.raw<DOMRect | null>(null);
  private from: HTMLElement | null = null;
  open(id: string, el: HTMLElement) { this.from = el; this.anchor = rect(el); this.trail = []; this.id = id; }
  into(id: string) { if (this.id) this.trail = [...this.trail, this.id]; this.id = id; }
  up() { const t = this.trail; this.id = t[t.length - 1] ?? null; this.trail = t.slice(0, -1); }
  close() { this.id = null; this.trail = []; if (this.from?.isConnected) this.from.focus({ preventScroll: true }); this.from = null; }
}
export const explain = new Explain();
