import { whileVisible } from './visibility';
/** What the kit needs to know of a live server (LiveServer in @fm/data). */
interface Live {
  subscribe(fn: (what: string) => void): () => void;
  onSave(fn: (e: { id: number; type: 'pending' | 'saved' | 'failed' | 'undone'; label: string; error?: string; status?: number; unsure?: boolean; done?: number; total?: number; retry?: () => void; undo?: () => void }) => void): () => void;
  readonly connection: 'online' | 'offline' | 'signed-out' | 'error'; readonly pending: number; readonly behind?: boolean; readonly readAt?: { prices: number };
}
/** Connection, edits under way and age of the prices, as reactive state. */
export class LiveState {
  connection = $state<Live['connection']>('online');
  /** Edits not saved yet. */
  pending = $state(0);
  /** Prices are late or nothing can be reached: show the age. */
  behind = $state(false);
  /** When prices were last read, epoch ms; 0 before the first. */
  at = $state(0);
  private off: (() => void)[] = [];
  constructor(private s: Live) {
    this.off = [s.subscribe(() => this.read()), whileVisible(15_000, () => this.read())]; this.read();
  }
  private read() { this.connection = this.s.connection; this.pending = this.s.pending; this.behind = this.s.behind ?? false; this.at = this.s.readAt?.prices ?? 0; }
  destroy() { this.off.forEach((f) => f()); }
}
/** The changes made since the last pause for breath: the toast that is shown for them carries their numbers. Returns a reader. */
export function changeIds(s: Live): () => number[] {
  let fresh: number[] = [];
  s.onSave((e) => { if (e.type !== 'pending') return; if (!fresh.length) queueMicrotask(() => { fresh = []; }); fresh.push(e.id); });
  return () => [...fresh];
}
/** Edits still on their way: the browser asks before the page is closed. Not on the way to the sign-in: they are kept for after it. Returns stop. */
export function guardUnload(s: Live): () => void { const on = (e: BeforeUnloadEvent) => { if (s.pending && s.connection !== 'signed-out') { e.preventDefault(); e.returnValue = ''; } }; addEventListener('beforeunload', on); return () => removeEventListener('beforeunload', on); }
