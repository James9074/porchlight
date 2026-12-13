<script lang="ts">
  /** Scaffold for a page pushed over a tab. On a fold it is the second pane; on wide screens it is the middle column. */
  import type { Snippet } from 'svelte';
  import Head from './Head.svelte';
  import Btn from '../ui/Btn.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { keepScroll } from '../lib/scroll';
  let { id, title, children, actions, sub }: { id: string; title: string; children: Snippet; actions?: Snippet; sub?: Snippet } = $props();
  const bar = $derived(!layout.desk && layout.lean);
  let top = $state(0);
</script>
<div class="page {layout.cls}">
  {#if !layout.desk}<Head {title} back stuck={top > (bar ? 4 : 40)} rest={bar ? title : ''} sub={bar ? sub : undefined} {actions} />{/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="body scroll" role="region" aria-label={title} tabindex="0" use:keepScroll={{ key: id + '|p', on: (t) => { top = t; } }}>
    {#if !bar}<div class="lt">{#if layout.desk}<Btn kind="icon" icon="chevL" label="Back" onclick={() => nav.back()} />{/if}<div><h1 class="t-title">{title}</h1>{@render sub?.()}</div>{#if layout.desk && actions}<span class="acts">{@render actions()}</span>{/if}</div>{:else}<h1 class="sr">{title}</h1>{/if}
    {@render children()}
    <div class="end"></div>
  </div>
</div>
<style>
  .body:focus-visible { outline-offset: -3px; }
  .page { position: absolute; inset: 0; display: flex; flex-direction: column; min-height: 0; background: var(--ground); }
  .body { flex: 1; min-height: 0; container-type: inline-size; padding: 0 var(--gut-r) 0 var(--gut); }
  .lt { display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 2px 0 10px; } .lt h1 { font-size: 1.75rem; overflow-wrap: anywhere; } .desk .lt, .wide .lt, .ultra .lt { margin-left: -10px; } .acts { margin-left: auto; }
  .end { height: 28px; } .sr { right: 0; }
  .desk .body, .wide .body, .ultra .body { padding: 18px 24px 0; }
</style>
