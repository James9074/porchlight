<script lang="ts">
  /**
   * Scaffold for a tab. `main` and `side` are one column on a phone (side after main, or interleaved with CSS order),
   * two panes about the crease on a fold (left/right, or above/below when rotated), and content + side column on a desktop.
   */
  import { tick, type Snippet } from 'svelte';
  import Head from './Head.svelte';
  import PullRefresh from '../ui/PullRefresh.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { keepScroll, restoreAnchor } from '../lib/scroll';
  let { name, title, main, side, actions, large = true, sideTitle = '', bare = false, stuckTitle = '', center, surface = false, h1 = '' }: { name: string; title: string; main: Snippet; side?: Snippet; actions?: Snippet; large?: boolean; sideTitle?: string; bare?: boolean; stuckTitle?: string; center?: Snippet; surface?: boolean; /** The page's heading for screen readers, when the bar shows something else. */ h1?: string } = $props();
  /** Nothing to focus yet: the scroller itself can be. */
  const wait = $derived(app.status !== 'ready');
  let root = $state<HTMLElement>(), outer = $state<HTMLElement>(), mainEl = $state<HTMLElement>();
  let top = $state(0);
  const two = $derived(!layout.phone && !!side);
  const scroller = $derived(layout.phone || !side ? outer : mainEl);
  let last = layout.cls;
  $effect(() => { const c = layout.cls; if (c !== last) { last = c; void tick().then(() => root && restoreAnchor(root, name)); } });
  let seen = nav.again;
  $effect(() => { const n = nav.again; if (n !== seen) { seen = n; scroller?.scrollTo({ top: 0, behavior: 'smooth' }); } });
</script>
<div class="place {layout.cls}" class:surf={surface} class:two bind:this={root}>
  {#if !layout.desk}<Head title={stuckTitle || title} stuck={top > 44} {actions} rest={large ? (layout.lean ? title : '') : name === 'home' ? 'Porchlight' : title} surface={surface && !layout.desk} {center} />{/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="outer scroll hide-sb" tabindex={wait && layout.phone ? 0 : undefined} role={wait && layout.phone ? 'region' : undefined} aria-label={wait && layout.phone ? title : undefined} bind:this={outer} use:keepScroll={{ key: name + '|o', on: (t) => { if (!two) top = t; } }}>
    <div class="main scroll" tabindex={wait && !layout.phone ? 0 : undefined} role={wait && !layout.phone ? 'region' : undefined} aria-label={wait && !layout.phone ? title : undefined} bind:this={mainEl} use:keepScroll={{ key: name + '|m', on: (t) => { if (two) top = t; } }}>
      <PullRefresh {scroller} surface={surface && !layout.desk} />
      {#if !(large && (layout.desk || !layout.lean)) && !center}<h1 class="sr">{title}</h1>{/if}{#if h1}<h1 class="sr">{h1}</h1>{/if}
      {#if large && (layout.desk || !layout.lean)}<div class="lt"><h1 class="t-title">{title}</h1>{#if layout.desk && actions}<span>{@render actions()}</span>{/if}</div>{/if}
      {@render main()}
      {#if !side || bare}<div class="end"></div>{/if}
    </div>
    {#if side}<div class="side scroll" role={sideTitle ? 'region' : undefined} aria-label={sideTitle || undefined} class:covered={layout.fold && (!!nav.detail || !!nav.page)} inert={!layout.phone && (!!nav.detail || (layout.fold && !!nav.page))} use:keepScroll={{ key: name + '|s' }}>{@render side()}<div class="end"></div></div>{/if}
  </div>
</div>
<style>
  .place { position: absolute; inset: 0; display: flex; flex-direction: column; min-height: 0; }
  .outer { flex: 1; min-height: 0; position: relative; }
  .main, .side { min-width: 0; container-type: inline-size; }
  .end { height: 28px; }
  /* Under a page or a detail on a fold: kept, never painted, so no edge of it shows at the crease. */
  .covered { visibility: hidden; }
  .tall.two:not(.surf) .main { mask-image: linear-gradient(to bottom, #000 calc(100% - 14px), transparent); }
  .lt { display: flex; align-items: center; justify-content: space-between; min-height: 44px; padding: 2px var(--gut-r) 6px var(--gut); } .lt h1 { font-size: 1.75rem; }
  /* phone: one scroller, sections may interleave with CSS order */
  .phone .outer { display: flex; flex-direction: column; }
  .phone .main, .phone .side { display: contents; }
  /* fold, landscape: two panes, 24 px on the crease */
  .split.two { display: grid; grid-template-columns: calc(50vw - var(--rail, 0px) - 12px) calc(50vw - 12px); grid-template-rows: auto minmax(0, 1fr); column-gap: 24px; }
  .split.two .outer { display: contents; }
  .split.two .main { grid-column: 1; grid-row: 2; } .split.two .side { grid-column: 2; grid-row: 1 / 3; padding-top: 4px; }
  .split .main, .split .side, .tall .main, .tall .side, .desk .main, .desk .side, .wide .main, .wide .side, .ultra .main, .ultra .side { overflow-y: auto; overflow-x: hidden; }
  .split:not(.two) { width: calc(50vw - var(--rail, 0px) - 12px); right: auto; background: var(--surface); border-radius: 0 0 24px 0; box-shadow: var(--e1); } .split:not(.two) :global(.head) { background: none; }
  /* fold, rotated: above and below the crease */
  .tall.two .outer { display: grid; grid-template-rows: calc(50vh - 48px - 12px) 1fr; row-gap: 24px; overflow: hidden; }
  .tall.two .main { container-type: size; }
  .tall.two .side { border-radius: 24px 24px 0 0; }
  /* desktop */
  .desk.two .outer, .wide.two .outer, .ultra.two .outer { display: grid; grid-template-columns: minmax(0, 1fr) var(--insp); overflow: hidden; }
  .desk .main, .wide .main, .ultra .main { padding: 18px 12px 0 24px; } .desk .side, .wide .side, .ultra .side { padding: 18px 24px 0 12px; }
  .desk:not(.two) .main { padding-right: 24px; }
  .desk .lt, .wide .lt, .ultra .lt { padding-top: 0; padding-bottom: 10px; }
</style>
