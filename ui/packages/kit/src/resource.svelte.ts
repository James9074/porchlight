/** Async value that reloads when its deps change or when the server reports a change it cares about. Keeps the old value while reloading. */
export interface Subscribable { subscribe(fn: (what: string) => void): () => void }
export class Resource<T> {
  value = $state.raw<T | undefined>(undefined);
  error = $state<string | null>(null);
  loading = $state(true);
  private n = 0;
  constructor(private load: () => Promise<T>) {}
  async run(): Promise<void> {
    const id = ++this.n; this.loading = true;
    try { const v = await this.load(); if (id === this.n) { this.value = v; this.error = null; } }
    catch (e) { if (id === this.n) this.error = e instanceof Error ? e.message : String(e); }
    finally { if (id === this.n) this.loading = false; }
  }
}
/** Call during component init. `load` may read reactive state synchronously; it re-runs when that state or any of `topics` changes. */
export function resource<T>(server: Subscribable, topics: string[] | '*', load: () => Promise<T>): Resource<T> {
  const r = new Resource(load);
  let tick = $state(0);
  $effect(() => server.subscribe((what) => { if (topics === '*' || topics.includes(what) || what === 'mode') tick++; }));
  $effect(() => { void tick; void r.run(); });
  return r;
}
