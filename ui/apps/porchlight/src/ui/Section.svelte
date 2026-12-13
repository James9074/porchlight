<script lang="ts">
  /** A section: heading, optional figure or link, and a body on a card or straight on the ground. */
  import type { Snippet } from 'svelte';
  import Est from './Est.svelte';
  import Icon from '../glyph/Icon.svelte';
  let { title, meta, href, more, card = true, pad = false, children, end, id }: { title: string; meta?: string; href?: string; more?: string; card?: boolean; pad?: boolean; children: Snippet; end?: Snippet; id?: string } = $props();
  const uid = $props.id();
</script>
<section class="sec" {id} aria-labelledby="{uid}h">
  <header>
    {#if href}<h2 id="{uid}h" class="t-sec"><a {href}>{title}<Icon name="chevR" size={17} w={2.3} />{#if more}<span class="sr">{more}</span>{/if}</a></h2>
    {:else}<h2 id="{uid}h" class="t-sec">{title}</h2>{/if}
    {#if meta}<span class="t-meta num"><Est t={meta} /></span>{/if}
    {#if end}<span class="end">{@render end()}</span>{/if}
  </header>
  <div class="body" class:card class:pad>{@render children()}</div>
</section>
<style>
  .sec { min-width: 0; }
  header { display: flex; flex-wrap: wrap; align-items: center; gap: 0 10px; min-height: 44px; padding: 0 4px; }
  h2 { flex: 0 1 auto; min-width: 0; }
  a { display: inline-flex; align-items: center; gap: 2px; min-height: 44px; border-radius: 10px; }
  a :global(svg) { color: var(--ink-3); transition: translate var(--t2) var(--spring); margin-top: 1px; }
  .t-meta { margin-left: auto; }
  .end { margin-left: auto; display: inline-flex; align-items: center; gap: 8px; }
  .t-meta + .end { margin-left: 0; }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; }
  .pad { padding: 16px; }
  @media (hover: hover) { a:hover :global(svg) { translate: 3px 0; color: var(--ink); } }
  @media (pointer: fine) { header { min-height: 40px; } a { min-height: 36px; } }
</style>
