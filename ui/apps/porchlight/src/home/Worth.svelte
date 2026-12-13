<script lang="ts">
  /** Net worth, what it is made of, and how it moved. */
  import { measure, dayChange, worthHistory } from '@fm/data';
  import { size } from '@fm/kit';
  import Money from '../ui/Money.svelte';
  import Delta from '../ui/Delta.svelte';
  import Spark from '../chart/Spark.svelte';
  import Sheet from '../ui/Sheet.svelte';
  import Today from '../places/accounts/Today.svelte';
  import { layout } from '../lib/layout.svelte';
  import { reveal } from '../lib/reveal';
  import { app } from '../lib/app.svelte';
  import { moveDay, moveTitle } from '../lib/day';
  import { nav } from '../lib/nav.svelte';
  let { big = false }: { big?: boolean } = $props();
  let w = $state(340), moved = $state(false);
  const worth = $derived(measure(app.s, 'everything'));
  const day = $derived(dayChange(app.s, 'everything'));
  const hist = $derived(worthHistory(app.s).slice(-180).map((p) => p.financial));
  const sw = $derived(Math.max(84, Math.min(200, w * .34)));
</script>
<div class="worth" class:big use:size={(x) => { w = x; }}>
  {#if worth?.value != null}
    <div class="r1">
      <a class="cover" href={nav.href('accounts')} aria-label="Accounts"></a>
      <div><span class="t-meta">Net worth</span><span class="fig"><Money v={worth.value} m="everything" label="Net worth" /></span><button class="mvb" onclick={() => { if (layout.phone) moved = true; else { nav.go('accounts'); reveal(moveTitle()); } }}><Delta v={day.value} pct={day.pct} suffix={moveDay()} size="s" /><span class="sr">. What moved</span></button></div>
      <span class="sp"><Spark ys={hist} w={sw} h={54} /></span>
    </div>
    <dl>
      <div><dt>Accounts</dt><dd><Money v={measure(app.s, 'financial')?.value} m="financial" label="Accounts" /></dd></div>
      <div><dt>Spendable</dt><dd><Money v={measure(app.s, 'spendable')?.value} m="spendable" label="Spendable" /></dd></div>
    </dl>
  {/if}
</div>
{#if moved}<Sheet title={moveTitle()} onclose={() => { moved = false; }} width={460}><div class="mv"><Today /></div></Sheet>{/if}
<style>
  .mv { margin: 0 -16px; } .mvb { position: relative; z-index: 1; min-height: 26px; border-radius: 8px; } .mvb::after { content: ''; position: absolute; inset: 50% -8px; height: 44px; translate: 0 -50%; } @media (pointer: coarse) { .mvb { min-height: 44px; margin-block: -9px; } } @media (hover: hover) { .mvb:hover { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 4px; } }
  .worth { container-type: inline-size; }
  .r1 { position: relative; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; padding: 16px; } .r1 > div { display: grid; gap: 4px; justify-items: start; min-width: 0; }
  .cover { position: absolute; inset: 0; border-radius: 16px; } .cover:focus-visible { outline-offset: -4px; } .sp { pointer-events: none; } .r1 :global(.x) { z-index: 1; }
  .fig { font-size: 1.625rem; font-weight: 660; letter-spacing: -.025em; line-height: 1.1; }
  dl { display: grid; grid-template-columns: 1fr 1fr; margin: 0 16px; border-top: 1px solid var(--line); } dl div { padding: 10px 0 12px; display: grid; gap: 1px; } dl div + div { padding-left: 16px; box-shadow: -1px 0 0 var(--line); } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-weight: 620; font-size: 1rem; letter-spacing: -.01em; }
  @media (hover: hover) { .r1:has(.cover:hover) { background: var(--sunk); } }
  .big .fig { font-size: 2rem; }
</style>
