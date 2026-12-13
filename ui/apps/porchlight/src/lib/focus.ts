/** Where the keyboard is after a move: into what opened, back to what opened it. Pointer users see no ring; nobody is sent to the top of the page. */
import { tick } from 'svelte';
import { nav } from './nav.svelte';
interface Mark { el: HTMLElement; sel: string | null; key: string }
/** One mark per level that was left, newest last. */
const marks: Mark[] = [];
const keyNow = () => nav.place + '|' + (nav.page?.id ?? '');
function selector(e: HTMLElement): string | null {
  const href = e.getAttribute('href'); if (href) return `a[href="${CSS.escape(href)}"]`;
  const tx = e.closest<HTMLElement>('[data-tx]')?.dataset.tx; if (tx) return `[data-tx="${CSS.escape(tx)}"] .hit`;
  const l = e.getAttribute('aria-label'); return l ? `${e.tagName.toLowerCase()}[aria-label="${CSS.escape(l)}"]` : null;
}
const lost = () => { const a = document.activeElement; return !a || a === document.body || !!a.closest('[inert]') || (a as HTMLElement).offsetParent === null; };
let last: { el: HTMLElement; key: string } | null = null;
/** Remember where focus was before a move takes it away. Call early: on focusin and on pointer or key press. */
export function watchFocus(): () => void {
  const on = (e: FocusEvent) => { const t = e.target as HTMLElement; if (t.closest('#shell') && !t.closest('.detail') && t.id !== 'shell') last = { el: t, key: keyNow() }; };
  // Let go of on purpose: nothing to come back to.
  const off = (e: FocusEvent) => { const t = e.target, k = keyNow(); if (!e.relatedTarget && last?.el === t && document.hasFocus()) setTimeout(() => { if (last?.el === t && keyNow() === k && (t as HTMLElement).isConnected && document.activeElement !== t) last = null; }, 0); };
  document.addEventListener('focusin', on); document.addEventListener('focusout', off); return () => { document.removeEventListener('focusin', on); document.removeEventListener('focusout', off); };
}
let was = keyNow();
/** After the place or page changed. */
export async function moved(): Promise<void> {
  const key = keyNow(); if (key === was) return; const from = was, back = nav.returning; was = key;
  if (!back && last && last.key === from) { marks.push({ el: last.el, sel: selector(last.el), key: from }); if (marks.length > 16) marks.shift(); }
  await tick(); await new Promise((r) => setTimeout(r, 30));
  if (keyNow() !== key || nav.detail || document.querySelector('[aria-modal=true]')) return;
  if (back) {
    let m: Mark | undefined; while (marks.length) { const k = marks.pop()!; if (k.key === key) { m = k; break; } }
    const el = m ? (m.el.isConnected && m.el.offsetParent !== null ? m.el : m.sel ? document.querySelector<HTMLElement>('#shell ' + m.sel) : null) : null;
    if (el && (lost() || nav.page)) { el.focus({ preventScroll: true }); return; }
  }
  if (nav.page ? document.activeElement?.closest('.B') && !lost() : !lost()) return;
  const h = document.querySelector<HTMLElement>(nav.page ? '.B h1' : '.A h1');
  if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
}
