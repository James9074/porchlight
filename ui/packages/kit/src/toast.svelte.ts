/** Undo toasts. One visible at a time plus a short history; Ctrl/Cmd+Z undoes the latest. */
export interface Toast { id: number; text: string; undo?: () => void; /** The changes its undo takes back, by their numbers: words repeat, these do not. */ ids: readonly number[]; /** Something else to press, such as Retry. */ action?: { label: string; run: () => void }; tone: 'ok' | 'error' }
class Toasts {
  list = $state<Toast[]>([]);
  private undoStack: { text: string; undo: () => void; ids: readonly number[] }[] = [];
  private n = 0;
  show(text: string, o: { undo?: () => void; ids?: readonly number[]; action?: { label: string; run: () => void }; tone?: 'ok' | 'error'; ms?: number } = {}): number {
    const t: Toast = { id: ++this.n, text, tone: o.tone ?? 'ok', ids: o.ids ?? [] };
    if (o.action) { const a = o.action; t.action = { label: a.label, run: () => { this.dismiss(t.id); a.run(); } }; }
    if (o.undo) { const entry = { text, undo: o.undo, ids: t.ids }; this.undoStack.push(entry); t.undo = () => { this.undoStack = this.undoStack.filter((x) => x !== entry); o.undo!(); this.dismiss(t.id); }; }
    this.list = [...this.list.slice(-2), t];
    setTimeout(() => this.dismiss(t.id), o.ms ?? (o.action ? 12000 : o.undo ? 7000 : 3500));
    return t.id;
  }
  dismiss(id: number) { this.list = this.list.filter((t) => t.id !== id); }
  /** Forgets the undo of a change that was never saved, by its number. An undo of several goes with the last of them. */
  forget(id: number): void {
    const rest = (x: { ids: readonly number[] }) => x.ids.filter((n) => n !== id), hit = (x: { ids: readonly number[] }) => x.ids.includes(id);
    this.undoStack = this.undoStack.flatMap((x) => (!hit(x) ? [x] : rest(x).length ? [Object.assign(x, { ids: rest(x) })] : []));
    this.list = this.list.flatMap((t) => (!t.undo || !hit(t) ? [t] : rest(t).length ? [{ ...t, ids: rest(t) }] : []));
  }
  undoLast(): boolean { const e = this.undoStack.pop(); if (!e) return false; e.undo(); this.list = []; this.show('Undone'); return true; }
}
export const toasts = new Toasts();
