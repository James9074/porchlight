<script lang="ts">
  /**
   * Modal surface. Phone: bottom sheet with drag. Fold: bottom sheet inside one pane, never across the crease.
   * Desktop: a dialog, or a popover when `anchor` is given. Content is the same element in every case.
   */
  import { onMount, type Snippet } from 'svelte';
  import { modal } from '@fm/kit';
  import { layout } from '../lib/layout.svelte';
  import { SheetPhysics } from '../lib/sheet';
  import { nav } from '../lib/nav.svelte';
  import Btn from './Btn.svelte';
  let { title, onclose, children, foot, width = 460, initial, anchor = null, bare = false, tallest = false }: { title: string; onclose: () => void; children: Snippet; foot?: Snippet; width?: number; initial?: string; anchor?: DOMRect | null; bare?: boolean; tallest?: boolean } = $props();
  let el = $state<HTMLElement>(); let bodyEl = $state<HTMLElement>(), over = $state(false); let y = $state(9999); let closing = $state(false);
  const sheet = $derived(!layout.desk);
  const ph = new SheetPhysics({ detents: () => [0], height: () => (el?.offsetHeight ?? 600) + 40, onmove: (v) => { y = v; }, onclose: () => { closing = true; setTimeout(onclose, layout.reduced ? 0 : 190); }, enabled: () => sheet });
  function close() { if (closing) return; closing = true; if (sheet) { ph.shut(0); setTimeout(onclose, layout.reduced ? 0 : 190); } else onclose(); }
  onMount(() => {
    if (sheet) ph.open(0); else y = 0;
    // Single keys typed here are not for the page under it (they listen on window).
    const k = (e: KeyboardEvent) => e.stopPropagation(); document.addEventListener('keydown', k);
    const off = nav.layer(close); return () => { document.removeEventListener('keydown', k); off(); };
  });
  /** Up to the body: a masked, scrolled or animated ancestor would clip it. The slot stays where it was written. */
  function lift(node: HTMLElement) { const host = node.parentElement!; document.body.append(host); return { destroy: () => host.remove() }; }
  $effect(() => { if (!sheet) y = 0; else if (y > 9000) ph.open(0); });
  /** The field being typed in stays above the on-screen keyboard. */
  $effect(() => { if (!layout.kb) return; const a = document.activeElement as HTMLElement | null; if (a && bodyEl?.contains(a)) setTimeout(() => a.scrollIntoView({ block: 'nearest' }), 80); });
  /** A body that scrolls and holds nothing to focus can be focused itself. */
  $effect(() => { const b = bodyEl; if (!b) return; const look = () => { over = b.scrollHeight > b.clientHeight + 1 && !b.querySelector('a[href],button,input,select,textarea,[tabindex="0"]'); }; const ro = new ResizeObserver(look); ro.observe(b); if (b.firstElementChild) ro.observe(b.firstElementChild); look(); return () => ro.disconnect(); });
  const dim = $derived(sheet ? Math.max(0, Math.min(1, 1 - y / Math.max(1, el?.offsetHeight ?? 600))) : 1);
  const pos = $derived.by(() => {
    if (!anchor || sheet) return '';
    const h = 440, top = Math.max(12, Math.min(anchor.bottom + 8, layout.h - h - 12)), left = Math.max(12, Math.min(anchor.left - 12, layout.w - width - 12));
    return `position:absolute;top:${top}px;left:${left}px;max-height:${h}px`;
  });
</script>
<div class="slot"><div class="host {layout.cls}" class:sheet class:pop={!sheet && anchor} class:kb={layout.kb > 0} style="--kb:{layout.kb}px">
  <div class="scrim" class:clear={!sheet && !!anchor} style="opacity:{closing ? 0 : dim}" onclick={close} aria-hidden="true"></div>
  <div class="panel" class:tallest class:closing role="dialog" aria-modal="true" aria-label={title} tabindex="-1" bind:this={el} style="{sheet ? `transform:translateY(${Math.max(-60, y)}px);` : `width:${width}px;`}{pos}" use:lift use:ph.action use:modal={{ onclose: close, initial, inertRoot: '#shell' }}>
    {#if sheet}<div class="grab" data-sheet-handle aria-hidden="true"></div>{/if}
    {#if !bare}<header data-sheet-handle><h2 class="t-sec">{title}</h2><Btn kind="icon" icon="x" label="Close" onclick={close} /></header>{/if}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="body scroll" data-sheet-scroll bind:this={bodyEl} tabindex={over ? 0 : undefined} role={over ? 'region' : undefined} aria-label={over ? title : undefined}>{@render children()}</div>
    {#if foot}<footer>{@render foot()}</footer>{/if}
  </div>
</div></div>
<style>
  .slot { display: contents; }
  .host { position: fixed; inset: 0; z-index: 60; display: grid; place-items: center; }
  .scrim { position: absolute; inset: 0; background: var(--scrim); transition: opacity var(--t2) linear; }
  .scrim.clear { background: none; }
  .panel { position: relative; display: flex; flex-direction: column; min-height: 0; max-width: calc(calc(100 * var(--vw)) - 24px); max-height: min(760px, calc(100% - 48px)); background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e2); outline: none; overflow: clip; }
  .host:not(.sheet) .panel { animation: pop var(--t3) var(--spring); }
  @keyframes pop { from { scale: .97; opacity: 0; } }
  .sheet .panel { position: absolute; left: 0; right: 0; bottom: var(--kb); width: auto; max-width: none; margin: 0 auto; max-height: calc(100% - var(--kb) - max(12px, env(safe-area-inset-top, 0px))); border-radius: 24px 24px 0 0; padding-bottom: env(safe-area-inset-bottom, 0px); will-change: transform; }
  .sheet .panel::after { content: ''; position: absolute; left: 0; right: 0; top: 100%; height: 80px; background: var(--surface); }
  .sheet .panel.tallest { height: calc(100% - var(--kb) - 12px); }
  .split .panel { left: calc(50% + 12px); border-radius: 24px 24px 0 0; }
  .tall .panel { max-height: calc(50% - 12px); } .tall .panel.tallest { height: calc(50% - 12px); } .tall.kb .panel { max-height: calc(100% - var(--kb) - 12px); }
  .phone .panel { max-width: 560px; }
  .grab { height: 20px; flex: none; display: grid; place-items: center; touch-action: none; cursor: grab; } .grab::before { content: ''; width: 38px; height: 5px; border-radius: 9px; background: var(--line-2); }
  header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 10px 4px 20px; flex: none; }
  .sheet header { padding-top: 0; }
  .body:focus-visible { outline-offset: -3px; }
  .body { flex: 1 1 auto; min-height: 0; padding: 4px 20px 20px; }
  footer { flex: none; padding: 12px 20px 16px; border-top: 1px solid var(--line); }
</style>
