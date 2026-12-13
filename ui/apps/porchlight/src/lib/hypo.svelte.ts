/** Every hypothetical on screen, for the window title and for Esc. Page state only: each page clears its own when it goes. */
import { untrack } from 'svelte';
class Hypo {
  private map = $state.raw<Readonly<Record<string, string>>>({});
  get text(): string { return Object.values(this.map).join(', '); }
  set(key: string, text: string | null) { untrack(() => this.put(key, text)); }
  private put(key: string, text: string | null) { if ((this.map[key] ?? null) === text) return; const m = { ...this.map }; if (text === null) delete m[key]; else m[key] = text; this.map = m; }
}
export const hypo = new Hypo();
