<script lang="ts" module>
  /** A turn or a fold moves the field: if it was being typed in, the new one takes over, so the keyboard stays up. */
  let held: { at: number; a: number; b: number } | null = null;
</script>
<script lang="ts">
  /** The search field. Understands the same words as the palette; what it understood shows as chips under it. */
  import { onMount } from 'svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { tx } from './store.svelte';
  let { dock = false }: { dock?: boolean } = $props();
  let el = $state<HTMLInputElement>(), live = false, sel: [number, number] = [0, 0];
  onMount(() => { if (held && performance.now() - held.at < 800 && el) { const h = held; held = null; el.focus({ preventScroll: true }); try { el.setSelectionRange(h.a, h.b); } catch { /* no selection */ } } return () => { if (live) held = { at: performance.now(), a: sel[0], b: sel[1] }; }; });
</script>
<label class="find" class:dock><Icon name="search" size={19} w={2.1} /><span class="sr">Search transactions</span>
  <input bind:this={el} type="text" inputmode="search" enterkeyhint="search" placeholder="Search transactions" autocomplete="off" autocapitalize="off" spellcheck="false" data-tx-search bind:value={tx.text} onfocus={() => { live = true; }} onblur={() => { const e = el; setTimeout(() => { if (e?.isConnected) live = false; }, 0); }} onselectionchange={() => { if (el) sel = [el.selectionStart ?? 0, el.selectionEnd ?? 0]; }}
    onkeydown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (tx.text) tx.text = ''; else el?.blur(); } else if (e.key === 'Enter') el?.blur(); else if (e.key === 'ArrowDown') { const h = document.querySelector<HTMLElement>('.list .hit'); if (h) { e.preventDefault(); h.focus(); } } }} />
  {#if tx.text}<button type="button" aria-label="Clear search" onclick={() => { tx.text = ''; el?.focus(); }}><Icon name="x" size={18} w={2.2} /></button>{:else if layout.desk}<kbd>F</kbd>{/if}
</label>
<style>
  .find { display: flex; align-items: center; gap: 10px; min-height: 48px; padding: 0 4px 0 14px; border-radius: var(--r-m); background: var(--press); color: var(--ink-2); flex: 1 1 auto; min-width: 0; cursor: text; } .find:focus-within { outline: 2.5px solid var(--lamp-mark); outline-offset: 1px; }
  .dock { background: var(--surface); box-shadow: var(--e2); border-radius: 16px; min-height: 52px; } :global([data-theme='dark']) .dock { background: var(--raised); }
  input { flex: 1; min-width: 0; height: 44px; background: none; border: 0; outline: none; color: var(--ink); font-weight: 550; font-size: 1rem; } input::placeholder { color: var(--ink-2); opacity: 1; }
  button { width: 44px; height: 44px; display: grid; place-items: center; border-radius: 12px; } kbd { font: 600 .75rem/1 var(--font); color: var(--ink-3); padding-right: 12px; }
  @media (pointer: fine) { .find { min-height: 42px; } input { height: 38px; font-size: .9375rem; } button { width: 36px; height: 36px; } }
</style>
