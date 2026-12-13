<script lang="ts">
  /** A section that takes the height it is given: heading, then a card whose `head` and `foot` stay put while the middle scrolls. */
  import type { Snippet } from 'svelte';
  import Icon from '../glyph/Icon.svelte';
  import { keepScroll } from '../lib/scroll';
  let { title, href, meta, end, head, foot, children, id, scroll = true, flex = 1, plain = false }: { title: string; href?: string; meta?: string; end?: Snippet; head?: Snippet; foot?: Snippet; children: Snippet; id: string; scroll?: boolean; flex?: number; /** The heading is for screen readers: something above already says it. */ plain?: boolean } = $props();
  const uid = $props.id();
</script>
<section class="panel" aria-labelledby="{uid}h" style="flex:{flex} 1 0">
  <header class:sr={plain}><h2 id="{uid}h" class="t-sec">{#if href}<a {href}>{title}<Icon name="chevR" size={17} w={2.3} /></a>{:else}{title}{/if}</h2>{#if meta}<span class="t-meta num">{meta}</span>{/if}{#if end}<span class="end">{@render end()}</span>{/if}</header>
  <div class="card">
    {@render head?.()}
    {#if scroll}<!-- svelte-ignore a11y_no_noninteractive_tabindex --><div class="mid scroll" role="region" aria-label={title} tabindex="0" use:keepScroll={{ key: id }}>{@render children()}</div>{:else}{@render children()}{/if}
    {#if foot}<div class="foot">{@render foot()}</div>{/if}
  </div>
</section>
<style>
  .panel { display: flex; flex-direction: column; min-height: 0; min-width: 0; }
  header { display: flex; align-items: center; gap: 10px; min-height: 40px; padding: 0 4px; flex: none; }
  a { display: inline-flex; align-items: center; gap: 2px; min-height: 36px; border-radius: 10px; } a :global(svg) { color: var(--ink-3); transition: translate var(--t2) var(--spring); margin-top: 1px; }
  header .t-meta, .end { margin-left: auto; } .t-meta + .end { margin-left: 0; }
  .card { flex: 1; min-height: 0; display: flex; flex-direction: column; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; }
  .mid { flex: 1; min-height: 0; } .mid:focus-visible { outline-offset: -3px; }
  .foot { flex: none; border-top: 1px solid var(--line); }
  @media (hover: hover) { a:hover :global(svg) { translate: 3px 0; color: var(--ink); } }
</style>
