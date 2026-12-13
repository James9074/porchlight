<script lang="ts">
  import type { Snippet } from 'svelte';
  import { roving } from '@fm/kit';
  import { slide } from 'svelte/transition';
  import { layout } from '../../lib/layout.svelte';
  /** What is owned, added up by symbol. One figure and one change, each with a switch; gain only where the cost is known. */
  import { holdingsBySymbol, price as px, pct, shares, type SymbolHolding } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Delta from '../../ui/Delta.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { fmtDate, money } from '../../lib/fmt';
  import { hold } from './holdstate.svelte';
  import { symbolTag } from '../../lib/symbol';
  let { onpick, sel = null, inline, colors }: { /** Dot by symbol, as in a bar above. */ colors?: Record<string, string>; /** Drawn under the chosen row. */ inline?: Snippet<[string]>; onpick?: (symbol: string) => void; sel?: string | null } = $props();
  const list = $derived(holdingsBySymbol(app.s));
  const total = $derived(list.reduce((t, h) => t + h.value, 0));
  const fig = (h: SymbolHolding) => (hold.fig === 'value' ? money(h.value) : hold.fig === 'price' ? (h.unitWord === 'dollars' ? '–' : px(h.price)) : hold.fig === 'units' ? (app.hidden ? '•••' : h.unitWord === 'dollars' ? shares(Math.round(h.units)) : shares(h.units)) : pct((h.value / total) * 100, 1));
  const name = (h: SymbolHolding) => h.label;
  const tag = (h: SymbolHolding) => symbolTag(h.symbol);
</script>
<div class="hs" use:roving={{ selector: '.row' }}>
  {#each list as h (h.symbol)}
    <Row onclick={onpick ? () => onpick(h.symbol) : () => nav.open('investments', h.symbol)} selected={sel === h.symbol} label="{name(h)}, {fig(h)}">
      {#snippet lead()}<span class="sy">{tag(h).slice(0, 5)}</span>{/snippet}
      {#snippet title()}{name(h)}{/snippet}
      {#snippet sub()}{#if colors}<i class="dt" style="background:{colors[h.symbol] ?? 'var(--c-money)'}"></i>{/if}<span class="num">{pct((h.value / total) * 100, 1)}</span>{/snippet}
      {#snippet figure()}{fig(h)}{/snippet}
      {#snippet figureSub()}{#if hold.chg === 'day'}{#if h.day === null || h.unitWord === 'dollars'}<span>{h.pending && h.asOf ? `– ${fmtDate(h.asOf)}` : '–'}</span>{:else}<Delta v={hold.pct ? null : h.day} pct={hold.pct ? h.dayPct : null} size="s" />{/if}{:else if h.gain === null || h.unitWord === 'dollars'}<span>–</span>{:else}<Delta v={hold.pct ? null : h.gain} pct={hold.pct ? h.gainPct : null} size="s" />{/if}{/snippet}
    </Row>
    {#if inline && sel === h.symbol}<div class="in" transition:slide={{ duration: layout.reduced ? 0 : 220 }}>{@render inline(h.symbol)}</div>{/if}
  {/each}
</div>
<style>
  .dt { width: 10px; height: 10px; border-radius: 3.5px; flex: none; }
  .sy { display: grid; place-items: center; width: 48px; height: 40px; border-radius: 13px; background: var(--press); color: var(--ink-2); padding: 0 5px; font-size: .6875rem; font-weight: 680; letter-spacing: -.035em; } .hs :global(.row) { gap: 12px 10px; } .hs :global(.divider + .divider)::before { left: 74px; }
  .in { background: var(--sunk); box-shadow: inset 0 1px 0 var(--line), inset 0 -1px 0 var(--line); }
  .hs :global(.sy) { overflow: visible; }
</style>
