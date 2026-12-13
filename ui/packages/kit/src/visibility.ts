/** Work that only makes sense while the page can be seen. */
export const isVisible = (): boolean => typeof document === 'undefined' || document.visibilityState !== 'hidden';
/** Calls back each time the page comes to the front (return to the tab, unlock, back from the app switcher). Returns stop. */
export function onVisible(fn: () => void): () => void {
  let last = 0;
  const on = () => { const t = Date.now(); if (isVisible() && t - last > 250) { last = t; fn(); } };
  document.addEventListener('visibilitychange', on); addEventListener('focus', on); addEventListener('pageshow', on);
  return () => { document.removeEventListener('visibilitychange', on); removeEventListener('focus', on); removeEventListener('pageshow', on); };
}
/** Runs every `ms` while visible and on return; never overlaps itself. Returns stop. */
export function whileVisible(ms: number, fn: () => unknown): () => void {
  let busy = false;
  const run = async () => { if (busy || !isVisible()) return; busy = true; try { await fn(); } finally { busy = false; } };
  const timer = setInterval(() => void run(), ms), off = onVisible(() => void run());
  return () => { clearInterval(timer); off(); };
}
/** "just now", "4 min", "2 h", "3 d" since a moment in epoch milliseconds. */
export function ago(t: number, now = Date.now()): string { const s = Math.max(0, (now - t) / 1000); return s < 50 ? 'just now' : s < 3570 ? `${Math.max(1, Math.round(s / 60))} min` : s < 84600 ? `${Math.max(1, Math.round(s / 3600))} h` : `${Math.round(s / 86400)} d`; }
