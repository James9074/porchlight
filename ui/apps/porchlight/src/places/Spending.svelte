<script lang="ts">
  /** Spending: the month in hand against usual, where it went, and cash flow. One column on a phone, two panes on a fold, columns on a desk. */
  import { spending } from '@fm/data';
  import Place from '../shell/Place.svelte';
  import Gate from './Gate.svelte';
  import Section from '../ui/Section.svelte';
  import Seg from '../ui/Seg.svelte';
  import MonthTabs from '../home/MonthTabs.svelte';
  import SpendHero from './spending/SpendHero.svelte';
  import CatRows from './spending/CatRows.svelte';
  import Small from './spending/Small.svelte';
  import Top from './spending/Top.svelte';
  import Moved from './spending/Moved.svelte';
  import FlowPeek from './spending/FlowPeek.svelte';
  import SpendingWide from './spending/SpendingWide.svelte';
  import WideSkeleton from './spending/WideSkeleton.svelte';
  import StaleBar from '../ui/StaleBar.svelte';
  import SpendSkeleton from './spending/SpendSkeleton.svelte';
  import { app } from '../lib/app.svelte';
  import { layout, rect } from '../lib/layout.svelte';
  import { month } from '../lib/month.svelte';
  import { nav } from '../lib/nav.svelte';
  import { monthName } from '../lib/fmt';
  import { view } from './spending/view.svelte';
  import type { SortBy } from './spending/data';
  import Sheet from '../ui/Sheet.svelte';
  import Icon from '../glyph/Icon.svelte';
  const ready = $derived(app.ok);
  const m = $derived(ready ? month.value : '');
  const past = $derived(ready ? view.shown : '');
  const heroH = $derived(layout.desk ? Math.max(220, Math.min(320, layout.h - 600)) : layout.split ? (layout.short ? Math.max(170, layout.h - 250) : 230) : layout.tall ? Math.max(130, Math.round(layout.h / 2) - 12 - 48 - 150) : layout.short ? 128 : layout.h < 720 ? 150 : 220);
  const ORDER: Record<SortBy, string> = { size: 'Amount', group: 'Group', change: 'Change' };
  let menu = $state(false), anchor = $state.raw<DOMRect | null>(null);
  const refunds = $derived(ready ? spending(app.s).refunds(past).length : 0);
  const n = $derived(ready ? spending(app.s).tree(m).nodes.length : 0);
</script>
{#snippet tabs()}<MonthTabs compact />{/snippet}
{#snippet hero()}<div class="hero" data-anchor="hero"><StaleBar inset={!layout.desk} /><SpendHero height={heroH} bleed={layout.desk ? 24 : 18} card={layout.desk} flush={!layout.desk} tabs={layout.desk} /></div>{/snippet}
{#snippet cats(limit = 0)}<div class="s" data-anchor="cats"><Section title="Categories" meta={monthName(m, app.today)}><CatRows month={m} {limit} /></Section></div>{/snippet}
{#snippet peek()}<div class="s" data-anchor="flow"><Section title="Cash flow" href={nav.href('cashflow')} meta={monthName(past, app.today)}><FlowPeek id={past} /></Section></div>{/snippet}
{#snippet top(k: number)}<div class="s" data-anchor="mer"><Top range={past} limit={k} /></div>{/snippet}
{#snippet moved()}<div class="s" data-anchor="moved"><Section title="Against usual" meta={monthName(past, app.today)}><Moved month={past} /></Section></div>{/snippet}
{#snippet back()}{#if refunds}<div class="s"><Section title="Refunds" meta={monthName(past, app.today)}><Small kind="refunds" range={past} limit={4} /></Section></div>{/if}{/snippet}
{#if app.status === 'loading' && layout.wide}<WideSkeleton kind="spending" />
{:else if ready && layout.wide}
  <SpendingWide />
{:else}
  <Place name="spending" title="Spending" large={!ready && app.status !== 'loading'} center={ready ? tabs : undefined} h1={ready ? 'Spending' : ''} surface={ready || app.status === 'loading'} {main} side={ready || app.status === 'loading' ? side : undefined} bare />
{/if}
{#snippet main()}
  {#if app.status === 'loading'}<SpendSkeleton {heroH} />
  {:else if !ready}<Gate><span></span></Gate>
  {:else}
    {@render hero()}
    {#if layout.phone}<div class="s seg"><Seg fill label="Spending" value="cats" onchange={(v) => { if (v === 'flow') nav.open('cashflow'); }} options={[{ value: 'cats', label: 'Categories' }, { value: 'flow', label: 'Cash flow' }]} /><button class="srt" aria-haspopup="dialog" aria-label="Order: {ORDER[view.sort]}" onclick={(e) => { anchor = rect(e.currentTarget); menu = true; }}><span>{ORDER[view.sort]}</span><Icon name="chevD" size={15} w={2.4} /></button></div>{/if}
    {#if layout.desk}<div class="pair"><div>{@render cats()}</div><div>{@render moved()}{@render back()}</div></div>
    {:else if layout.phone}<section class="s cl" data-anchor="cats" aria-label="Categories"><div class="cd"><CatRows month={m} limit={12} bar={false} /></div></section>
    {:else if !layout.tall}{@render cats(0)}{/if}
  {/if}
{/snippet}
{#snippet side()}
  {#if app.status === 'loading'}<SpendSkeleton part="side" />
  {:else if layout.tall}<div class="duo"><div>{@render cats()}</div><div>{@render peek()}{@render top(6)}{@render moved()}{@render back()}</div></div>
  {:else if layout.desk}{@render peek()}{@render top(9)}
  {:else if layout.split}{@render peek()}{@render top(8)}{@render moved()}{@render back()}
  {:else}{@render top(6)}{@render moved()}{@render back()}{/if}
{/snippet}
{#if menu}<Sheet title="Order" onclose={() => { menu = false; }} {anchor} width={260} initial="[aria-checked='true']"><div class="menu" role="radiogroup" aria-label="Order">{#each Object.entries(ORDER) as [k, label] (k)}<button role="radio" class="t-row" aria-checked={view.sort === k} onclick={() => { view.sort = k as SortBy; menu = false; }}><span>{label}</span>{#if view.sort === k}<Icon name="check" size={18} w={2.4} />{/if}</button>{/each}</div></Sheet>{/if}
<style>
  :global(.phone) .hero, :global(.split) .hero, :global(.tall) .hero { background: var(--surface); border-radius: 0 0 24px 24px; flex: none; }
  .s { padding: 14px var(--gut-r) 0 var(--gut); flex: none; scroll-margin-top: 4px; } .seg { padding-bottom: 0; display: flex; gap: 8px; } .seg > :global(.seg) { flex: 1; } .srt { display: inline-flex; align-items: center; gap: 4px; min-height: 46px; padding: 0 11px 0 14px; border-radius: 13px; background: var(--press); font-weight: 600; font-size: .875rem; letter-spacing: -.008em; } .srt :global(svg) { color: var(--ink-2); } .cl { padding-top: 12px; } .cd { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; }
  :global([data-big]) .s.seg { flex-wrap: wrap; }
  .menu { display: grid; } .menu button { display: flex; align-items: center; justify-content: space-between; min-height: 50px; padding: 0 10px; margin: 0 -10px; border-radius: 12px; } .menu [aria-checked='true'] { background: var(--lamp-tint); } @media (hover: hover) { .menu button:hover:not([aria-checked='true']) { background: var(--sunk); } }
  :global(.phone .outer > .side > .end), :global(.phone .outer .end) { flex: none; }
  .pair { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 20px; padding-bottom: 24px; }
  .duo { display: grid; grid-template-columns: 1fr 1fr; align-items: start; } .duo > div:first-child .s { padding-right: 12px; } .duo > div:last-child .s { padding-left: 12px; }
  :global(.desk) .s { padding: 0; margin-bottom: 16px; } :global(.desk) .hero { margin-bottom: 14px; }
  :global(.split .side) .s { padding: 4px 16px 10px 4px; } :global(.split .main) .s { padding: 12px 0 0 14px; }
</style>
