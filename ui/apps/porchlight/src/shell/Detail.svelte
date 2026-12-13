<script lang="ts">
  /**
   * The thing in hand. One element for every device: a two-detent sheet on a phone, the second pane on a fold,
   * the right column on a desktop. Folding or unfolding restyles it; content, scroll and typed text stay.
   */
  import { untrack } from 'svelte';
  import Btn from '../ui/Btn.svelte';
  import { layout, rect } from '../lib/layout.svelte';
  import { nav, txKey, type DetailAt } from '../lib/nav.svelte';
  import { SheetPhysics } from '../lib/sheet';
  import { DETAIL_VIEWS, DETAIL_TITLES } from '../places/registry';
  let el = $state<HTMLElement>(), y = $state(9999), shown = $state.raw<DetailAt | null>(null), open = $state(false), full = $state(false);
  const H = () => el?.offsetHeight ?? 600;
  /** Half detent: just over half the viewport, or everything on a short cover. */
  const half = () => Math.max(0, H() - Math.round(Math.max(430, layout.h * .62)));
  const ph = new SheetPhysics({ detents: () => (half() > 60 ? [0, half()] : [0]), height: () => H() + 24, onmove: (v) => { y = v; full = v < 2; }, onclose: () => nav.closeDetail(), enabled: () => layout.phone });
  let from: HTMLElement | null = null;
  $effect(() => {
    const d = nav.detail;
    untrack(() => {
      if (d) {
        const was = open, a = document.activeElement as HTMLElement | null, quiet = nav.quiet; nav.quiet = false;
        if (!was || (a && a !== document.body && !a.closest('.detail'))) from = a;
        shown = d; open = true;
        if (!was) { if (layout.phone) requestAnimationFrame(() => { ph.open(1); el?.focus({ preventScroll: true }); }); else { y = 0; } }
        // Asked for by hand: the pane takes the keyboard. A list being scanned keeps it.
        if (!layout.phone && !quiet) setTimeout(() => { if (nav.detail && el && !el.contains(document.activeElement) && !document.querySelector('[aria-modal=true]')) el.focus({ preventScroll: true }); }, 40);
      } else if (open) {
        open = false;
        const done = () => { if (!nav.detail) shown = null; };
        if (layout.phone) ph.shut(0, done); else done();
        const back = from?.isConnected && from.offsetParent !== null ? from : document.querySelector<HTMLElement>(`#shell [data-tx="${CSS.escape(shown ? txKey(shown.arg) : '')}"] .hit`);
        if (back && back !== document.body) setTimeout(() => { if (!nav.detail && (document.activeElement === document.body || !document.activeElement || el?.contains(document.activeElement))) back.focus({ preventScroll: true }); }, 0); from = null;
      }
    });
  });
  let was = layout.phone;
  $effect(() => { const p = layout.phone; if (p !== was) { was = p; untrack(() => { if (!open) return; if (p) ph.jump(0); else { ph.jump(0); y = 0; } }); } });
  /** The keyboard (either kind) never works on something out of sight: the sheet rises, then the control comes into view. */
  function inView(t: HTMLElement) { const b = el?.querySelector<HTMLElement>('.body'); if (!b || !b.contains(t) || t === b) return; const r = rect(t), bottom = layout.h - layout.kb - 12; if (r.bottom > bottom || r.top < rect(b).top) { if (layout.kb) b.scrollTop += r.bottom - bottom + 16; else t.scrollIntoView({ block: 'nearest' }); } }
  function onfocus(e: FocusEvent) { if (!layout.phone || !el) return; const t = e.target as HTMLElement, r = rect(t); const typing = t.matches('input:not([type=checkbox]):not([type=range]),textarea'); if (!t.matches(':focus-visible') && !typing) return; if (!full && (typing || r.bottom > layout.h)) { ph.to(0); setTimeout(() => inView(t), layout.reduced ? 30 : 380); } else inView(t); }
  $effect(() => { const k = layout.kb; if (!k || !layout.phone) return; untrack(() => { const a = document.activeElement as HTMLElement | null; if (a && el?.contains(a)) setTimeout(() => inView(a), 60); }); });
  const dim = $derived(layout.phone && shown ? Math.max(0, Math.min(1, 1 - (y - 0) / (H() || 600))) : 0);
  const View = $derived(shown ? DETAIL_VIEWS[shown.kind] : null);
</script>
{#if shown}
  {#if layout.phone}<div class="scrim" style="opacity:{dim};pointer-events:{open ? 'auto' : 'none'}" onclick={() => nav.closeDetail()} aria-hidden="true"></div>{/if}
  <aside class="detail {layout.cls}" class:full bind:this={el} role={layout.phone ? 'dialog' : undefined} aria-modal={layout.phone || undefined} aria-label={DETAIL_TITLES[shown.kind]} tabindex="-1" style={layout.phone ? `transform:translateY(${y}px);--kb:${layout.kb}px` : ''} use:ph.action
    onfocusin={onfocus} onkeydown={(e) => { const t = e.target as HTMLElement; if (e.key === 'Escape' && !e.defaultPrevented && t.matches('.hit[role=slider]')) { e.preventDefault(); e.stopPropagation(); t.blur(); el?.focus({ preventScroll: true }); } else if (e.key === 'Escape' && !e.defaultPrevented) { e.preventDefault(); e.stopPropagation(); nav.closeDetail(); } }}>
    {#if layout.phone}<div class="grab" data-sheet-handle aria-hidden="true"></div>{/if}
    <header data-sheet-handle class:deep={nav.through.length > 0}>{#if nav.through.length}<Btn kind="icon" icon="chevL" label="Back to {DETAIL_TITLES[nav.through.at(-1)!.kind].toLowerCase()}" onclick={() => nav.backDetail()} />{/if}<span class="t-meta">{DETAIL_TITLES[shown.kind]}</span><Btn kind="icon" icon="x" label="Close" onclick={() => nav.closeDetail()} /></header>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="body scroll" role="region" aria-label={DETAIL_TITLES[shown.kind]} tabindex="0" onwheel={(e) => { if (layout.phone && !full && e.deltaY > 0) ph.to(0); }} data-sheet-scroll class:lock={layout.phone && !full}>{#if View}{#key shown.kind + shown.arg}<View arg={shown.arg} />{/key}{/if}</div>
  </aside>
{/if}
<style>
  .body:focus-visible { outline-offset: -3px; }
  .scrim { position: fixed; inset: 0; z-index: 39; background: var(--scrim); }
  .detail { display: flex; flex-direction: column; min-height: 0; outline: none; background: var(--surface); overflow: clip; }
  .phone { position: fixed; z-index: 40; left: 0; right: 0; bottom: 0; height: calc(100% - max(20px, env(safe-area-inset-top, 0px))); border-radius: 24px 24px 0 0; will-change: transform; max-width: 620px; margin: 0 auto; }
  .split, .tall, .desk, .wide, .ultra { position: absolute; z-index: 12; animation: pane var(--t3) var(--ease); }
  @keyframes pane { from { opacity: 0; translate: 18px 0; } }
  .split { left: calc(50vw + 12px - var(--rail, 0px)); right: 0; top: 0; bottom: 0; }
  .tall { left: 0; right: 0; top: calc(50vh + 12px); bottom: 0; border-radius: 24px 24px 0 0; animation-name: rise; }
  @keyframes rise { from { opacity: 0; translate: 0 24px; } }
  .desk, .wide, .ultra { right: 0; top: 0; bottom: 0; width: var(--insp); box-shadow: -1px 0 0 var(--line); }
  .grab { height: 18px; flex: none; display: grid; place-items: center; cursor: grab; } .grab::before { content: ''; width: 38px; height: 5px; border-radius: 9px; background: var(--line-2); }
  header { flex: none; display: flex; align-items: center; justify-content: space-between; padding: 4px 8px 0 20px; min-height: 48px; } .phone header { min-height: 44px; padding-top: 0; } header .t-meta { font-weight: 620; margin-right: auto; } .deep { padding-left: 6px; }
  .body { flex: 1; min-height: 0; padding: 4px 20px calc(24px + env(safe-area-inset-bottom, 0px) + var(--kb, 0px)); container-type: inline-size; } .lock { overflow: hidden; }
</style>
