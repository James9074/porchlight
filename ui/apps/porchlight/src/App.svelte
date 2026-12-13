<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { hotkeys, startHotkeys, toasts } from '@fm/kit';
  import TabBar from './shell/TabBar.svelte';
  import Rail from './shell/Rail.svelte';
  import Sidebar from './shell/Sidebar.svelte';
  import Detail from './shell/Detail.svelte';
  import Palette from './shell/Palette.svelte';
  import Prefs from './shell/Prefs.svelte';
  import Keys from './shell/Keys.svelte';
  import Toasts from './ui/Toasts.svelte';
  import Explain from './ui/Explain.svelte';
  import CategoryPad from './ui/CategoryPad.svelte';
  import MonthPicker from './home/MonthPicker.svelte';
  import { PLACE_VIEWS, PAGE_VIEWS } from './places/registry';
  import { app } from './lib/app.svelte';
  import { layout } from './lib/layout.svelte';
  import { nav, txKey } from './lib/nav.svelte';
  import { ui } from './lib/ui.svelte';
  import { month } from './lib/month.svelte';
  import { review } from './lib/review.svelte';
  import { pad, openPad, categorizeRows, suggestFor } from './lib/edit.svelte';
  import { explain } from './lib/explain.svelte';
  import { watchFocus, moved } from './lib/focus';
  import { screenTitle } from './lib/title';
  import { hypo } from './lib/hypo.svelte';
  import { notice } from './lib/notice.svelte';
  import State from './ui/State.svelte';
  import { spending } from '@fm/data';
  import { fmtDate, money } from './lib/fmt';
  const PlaceView = $derived(PLACE_VIEWS[nav.place]);
  const PageView = $derived(nav.page ? PAGE_VIEWS[nav.page.page] : null);
  /** Rail on a short landscape fold; a bar inside the left pane when there is height for one. */
  const rail = $derived(layout.split && layout.h < 660);
  const railW = $derived(rail ? (layout.w >= 900 && layout.scale < 1.4 ? 84 : 60) : 0);
  const barLeft = $derived(layout.split && !rail);
  /** A detail sheet is up on a phone: what is under it is out of reach. */
  const sheet = $derived(layout.phone && !!nav.detail);
  const overlay = () => ui.palette || ui.prefs || ui.keys || pad.open || explain.id !== null || month.picking;
  const free = () => !overlay() && ui.singleKeys;
  const row = () => (nav.detail?.kind === 'tx' && app.status === 'ready' ? spending(app.s).row(txKey(nav.detail.arg)) : undefined);
  /** Move through the rows on screen: focus follows, and an open detail follows focus. */
  function move(d: 1 | -1) {
    const els = [...document.querySelectorAll<HTMLElement>('#shell [data-tx] .hit')].filter((e) => e.offsetParent !== null);
    if (!els.length) return; const a = document.activeElement as HTMLElement | null; let i = a ? els.indexOf(a) : -1;
    if (i < 0 && nav.detail?.kind === 'tx') i = els.findIndex((e) => nav.isDetail('tx', (e.parentElement as HTMLElement).dataset.tx ?? ''));
    const n = els[Math.max(0, Math.min(els.length - 1, i < 0 ? (d > 0 ? 0 : els.length - 1) : i + d))]!; n.focus(); n.scrollIntoView({ block: 'nearest' });
    if (nav.detail?.kind === 'tx') { const k = (n.parentElement as HTMLElement).dataset.tx!; if (!n.hasAttribute('aria-expanded')) { nav.quiet = true; nav.show('tx', k); } }
  }
  const focusedRow = () => { const k = (document.activeElement?.closest?.('[data-tx]') as HTMLElement | null)?.dataset.tx; return k && app.status === 'ready' ? spending(app.s).row(k) : undefined; };
  function explainFocused() { const b = document.activeElement as HTMLElement | null; const id = b?.dataset.explain; if (id) explain.open(id, b!); else ui.keys = true; }
  /** The review card, when the keys may act on it: it has focus, or nothing has and it is in view. */
  function hand() {
    const h = review.hand; if (!h || nav.page || nav.detail || app.status !== 'ready') return null;
    const f = document.activeElement, a = f?.matches('h1') ? document.body : f; if (a && a !== document.body && !h.el.closest('.o2, .rev')?.contains(a)) return null;
    if (a === document.body || !a) { const r = h.el.getBoundingClientRect(); if (r.top > innerHeight - 60 || r.bottom < 60) return null; }
    return review.groups.find((g) => g.key === review.at) ?? review.groups[0] ?? null;
  }
  const inPane = () => !!document.activeElement?.closest('.detail');
  /** Between the list and the thing in hand. */
  function hop() { const d = document.querySelector<HTMLElement>('.detail'); if (!d) return; if (inPane()) document.querySelector<HTMLElement>('#shell [data-tx] .hit[aria-current]')?.focus(); else d.focus({ preventScroll: true }); }
  function tabOver(e: KeyboardEvent) {
    if (e.key !== 'Tab' || e.altKey || e.ctrlKey || e.metaKey || layout.phone || !nav.detail) return;
    const t = e.target as HTMLElement;
    if (!e.shiftKey && t.matches('.hit[aria-current]')) { const d = document.querySelector<HTMLElement>('.detail button, .detail .body'); if (d) { e.preventDefault(); d.focus({ preventScroll: true }); } }
    else if (e.shiftKey && t.closest('.detail') && t === document.querySelector('.detail button')) { const r = document.querySelector<HTMLElement>('#shell [data-tx] .hit[aria-current]'); if (r) { e.preventDefault(); r.focus(); } }
  }
  // Registered before anything below mounts, so a page's own keys come later and win.
  const un = hotkeys([
      { keys: 'mod+k', label: 'Search', group: 'Anywhere', allowInInput: true, run: () => { ui.palette = !ui.palette; } },
      { keys: '/', label: 'Search', group: 'Anywhere', when: free, run: () => { ui.palette = true; } },
      { keys: 'mod+z', label: 'Undo', group: 'Anywhere', run: () => { if (!toasts.undoLast()) toasts.show('Nothing to undo'); } },
      { keys: 'z', label: 'Undo', group: 'Anywhere', when: free, run: () => { if (!toasts.undoLast()) toasts.show('Nothing to undo'); } },
      { keys: 'm', label: 'Hide amounts', group: 'Anywhere', when: free, run: () => app.setHidden(!app.hidden) },
      { keys: ',', label: 'Preferences', group: 'Anywhere', when: free, run: () => { ui.prefs = true; } },
      { keys: 'shift+r', label: 'Refresh', group: 'Anywhere', when: free, run: () => void app.refresh() },
      { keys: '?', label: 'Explain, or shortcuts', group: 'Anywhere', when: () => !overlay(), run: explainFocused },
      { keys: '\\', label: 'Sidebar', group: 'Anywhere', when: () => free() && layout.cls === 'desk', run: () => ui.setCollapsed(!ui.collapsed) },
      { keys: 'escape', label: 'Close', group: 'Anywhere', run: () => { if (overlay()) return; const a = document.activeElement as HTMLElement | null; if (!nav.detail && a?.matches('.hit[role=slider]')) a.blur(); else nav.back(); } },
      { keys: 'f6', label: 'List or detail', group: 'Anywhere', when: () => !overlay() && !!nav.detail && !layout.phone, run: hop },
      { keys: 'g h', label: 'Home', group: 'Go to', when: free, run: () => nav.go('home') }, { keys: 'g t', label: 'Transactions', group: 'Go to', when: free, run: () => nav.go('transactions') }, { keys: 'g s', label: 'Spending', group: 'Go to', when: free, run: () => nav.go('spending') },
      { keys: 'g r', label: 'Recurring', group: 'Go to', when: free, run: () => nav.go('recurring') }, { keys: 'g a', label: 'Accounts', group: 'Go to', when: free, run: () => nav.go('accounts') }, { keys: 'g v', label: 'Review', group: 'Go to', when: free, run: () => nav.open('review') },
      { keys: '[', label: 'Previous month', group: 'Month', when: () => free() && app.status === 'ready', run: () => month.step(-1) }, { keys: ']', label: 'Next month', group: 'Month', when: () => free() && app.status === 'ready', run: () => month.step(1) },
      { keys: 'j', label: 'Next transaction', group: 'Transactions', when: free, run: () => move(1) }, { keys: 'k', label: 'Previous transaction', group: 'Transactions', when: free, run: () => move(-1) },
      { keys: 'c', label: 'Category', group: 'Transactions', when: free, run: () => { const r = focusedRow() ?? row(); if (r) openPad([r]); else { const g = hand(); if (g) openPad(g.rows, (k) => (review.hand ? review.hand.file(k) : review.file(g, k))); } } },
      { keys: 'e', label: 'File as suggested', group: 'Transactions', when: free, run: () => { const r = focusedRow() ?? row(); if (r) { if (!r.uncategorized) return; const s = suggestFor(r); if (s) categorizeRows([r], s); else openPad([r]); } else { const g = hand(), s = g && review.sure(g); if (g && s) review.hand!.file(s); else if (g) openPad(g.rows, (k) => review.hand?.file(k)); } } },
      { keys: 'l', label: 'Later', group: 'Review', when: () => free() && !!hand(), run: () => review.hand?.skip() },
      { keys: 'a', label: 'Always', group: 'Review', when: () => free() && !!hand(), run: () => { const g = hand(); if (g && review.canAlways(g)) review.always = !review.always; } },
  ]);
  onMount(() => { const stop = startHotkeys(), off = watchFocus(); return () => { stop(); off(); un(); }; });
  $effect(() => notice.watch());
  const title = $derived(screenTitle());
  $effect(() => { document.title = `${hypo.text ? `What if ${hypo.text} · ` : ''}${title} · Porchlight`; });
  $effect(() => { void nav.place; void nav.page?.id; void nav.detail; untrack(() => { void moved(); if (app.ok && !toasts.list.length) review.renew(); }); });
  /** Changes that repaint every figure are said once. */
  const broke = (e: unknown) => console.error(e);
  let news = $state(''); let first = true;
  $effect(() => { const h = app.hidden; if (first) { first = false; return; } news = h ? 'Amounts hidden' : 'Amounts shown'; });
  let heldMonth = '';
  $effect(() => { if (!app.ok) return; const m = month.value; untrack(() => { if (heldMonth && heldMonth !== m) { const t = spending(app.s).month(m); news = `${fmtDate(m + '-01', 'mlong')}${t ? `, spent ${money(t.spending)}` : ''}`; } heldMonth = m; }); });
  function skip() { const h = document.querySelector<HTMLElement>(nav.page ? '.B h1' : '.A h1'); if (h) { h.tabIndex = -1; h.focus(); } }
</script>
{#snippet fallen(reset: () => void)}<div class="fell"><State icon="alert" title="Something went wrong here" action="Try again" onclick={reset} /></div>{/snippet}
<p class="sr" aria-live="polite">{title}</p><p class="sr" aria-live="polite">{news}</p>
{#if layout.desk}<button class="skip" onclick={skip}>Skip to content</button>{/if}
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div id="shell" onkeydown={tabOver} class="shell {layout.cls}" class:rail class:slim={ui.collapsed && layout.cls === 'desk'} class:detail={!!nav.detail} class:slimpage={nav.page?.page === 'health' || nav.page?.page === 'rules'} style="--rail:{railW}px;--barh:{layout.phone || layout.tall || barLeft ? (layout.h < 620 ? 52 : 58) : 0}px">
  {#if layout.desk}<Sidebar />{:else if rail}<Rail />{/if}
  <div class="area">
    <main class="A" class:under={!!nav.page && (layout.phone || layout.cls === 'desk')} inert={(!!nav.page && (layout.phone || layout.cls === 'desk')) || sheet}>
      {#key nav.place}<svelte:boundary onerror={broke}><PlaceView />{#snippet failed(_e, reset)}{@render fallen(reset)}{/snippet}</svelte:boundary>{/key}
    </main>
    {#if PageView && nav.page}<div class="B" role={layout.phone || layout.cls === 'desk' ? 'main' : undefined} inert={sheet || (layout.fold && !!nav.detail)}>{#key nav.page.id}<div class="push" class:rev={nav.dir < 0}><svelte:boundary onerror={broke}><PageView arg={nav.page.arg} />{#snippet failed(_e, reset)}{@render fallen(reset)}{/snippet}</svelte:boundary></div>{/key}</div>{/if}
    {#if app.status === 'ready'}<svelte:boundary onerror={broke}><Detail />{#snippet failed()}{/snippet}</svelte:boundary>{/if}
  </div>
  {#if layout.phone || layout.tall || barLeft}<div class="tabs" class:left={barLeft} inert={sheet}><TabBar /></div>{/if}
</div>
<Toasts />
{#if ui.palette}<Palette />{/if}
{#if ui.prefs}<Prefs />{/if}
{#if ui.keys}<Keys />{/if}
{#if app.status === 'ready'}<Explain /><CategoryPad />{#if month.picking}<MonthPicker />{/if}{/if}
<style>
  .shell { position: relative; height: 100%; display: grid; grid-template-rows: minmax(0, 1fr) auto; grid-template-columns: minmax(0, 1fr); background: var(--ground); --insp: 408px; }
  .skip { position: fixed; z-index: 90; left: 12px; top: 12px; min-height: 44px; padding: 0 18px; border-radius: 14px; background: var(--ink); color: var(--ground); font-weight: 640; } .skip:not(:focus-visible) { clip-path: inset(50%); pointer-events: none; }
  .area { position: relative; min-width: 0; min-height: 0; overflow: clip; }
  .A, .B { position: absolute; inset: 0; min-width: 0; } .B { z-index: 8; }
  .under { visibility: hidden; }
  .fell { position: absolute; inset: 0; display: flex; background: var(--ground); }
  .push { position: absolute; inset: 0; } .phone .push, .desk .push { animation: push var(--t3) var(--ease); } .phone .push.rev, .desk .push.rev { animation: none; } @keyframes push { from { translate: 28px 0; opacity: 0; } }
  .tabs { padding-bottom: env(safe-area-inset-bottom, 0px); background: var(--surface); z-index: 5; } .tabs.left { width: calc(50vw - 12px); border-radius: 0 20px 0 0; overflow: clip; }
  .rail .area { margin-left: var(--rail); }
  .split .area { grid-row: 1 / 3; grid-column: 1; } .split .tabs { grid-row: 2; grid-column: 1; align-self: end; }
  .split:not(.rail) .area { --foot: var(--barh); } .split:not(.rail) .A :global(.main), .split:not(.rail) .A :global(.place:not(.two) .outer) { padding-bottom: calc(var(--barh) + 8px); }
  .split .B { left: calc(50vw + 12px - var(--rail)); }
  .tall .B { top: calc(50vh + 12px); border-radius: 24px 24px 0 0; overflow: clip; }
  .desk, .wide, .ultra { grid-template-rows: minmax(0, 1fr); grid-template-columns: max(244px, 15.25rem) minmax(0, 1fr); } .desk.slim { grid-template-columns: 72px minmax(0, 1fr); }
  .wide { --insp: 460px; grid-template-columns: max(256px, 16rem) minmax(0, 1fr); } .ultra { --insp: 560px; grid-template-columns: max(272px, 17rem) minmax(0, 1fr); }
  .desk .area, .wide .area, .ultra .area { border-radius: 0; }
  .desk.detail .B { right: var(--insp); }
  .desk.detail .A:has(> :global(.place:not(.two))) { right: var(--insp); }
  .wide .A:has(+ .B), .ultra .A:has(+ .B) { right: calc(100% - var(--split)); } .wide .B, .ultra .B { left: var(--split); } .wide, .ultra { --split: 42%; } .wide.slimpage, .ultra.slimpage { --split: 64%; } .wide.detail .B, .ultra.detail .B { right: var(--insp); }
</style>
