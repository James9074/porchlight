<script lang="ts">
  /** Accounts on a wide screen: net worth | accounts | holdings and the market | plan, cash and the usual month. Beside an open page it keeps the first two. Charts take the height that is left, so the columns end together. */
  import Section from '../../ui/Section.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Hero from './Hero.svelte';
  import Today from './Today.svelte';
  import Change from './Change.svelte';
  import Groups from './Groups.svelte';
  import Attention from './Attention.svelte';
  import PlanCard from './PlanCard.svelte';
  import Holdings from './Holdings.svelte';
  import Cash from '../plan/Cash.svelte';
  import Drift from '../plan/Drift.svelte';
  import Market from './Market.svelte';
  import { acc, RANGE_NAME } from './state.svelte';
  import { app } from '../../lib/app.svelte';
  import { moveTitle } from '../../lib/day';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { keepScroll } from '../../lib/scroll';
  let { onadd }: { onadd: () => void } = $props();
  let W = $state(layout.w);
  const n = $derived(W >= 2700 ? 4 : W >= 1900 ? 3 : W >= 880 ? 2 : 1);
  const H = $derived(layout.h);
  /** A chart that fills what its column has left, measured against everything else in it. */
  let col1 = $state<HTMLElement>(), col3 = $state<HTMLElement>();
  let h1 = $state(420), h3 = $state(220);
  const grow = (el: HTMLElement | undefined, now: number, lo: number, hi: number): number => { if (!el) return now; const inner = el.firstElementChild as HTMLElement | null; if (!inner) return now; const rest = inner.offsetHeight - now; return Math.round(Math.max(lo, Math.min(hi, el.clientHeight - rest - 2))); };
  function fit() { h1 = grow(col1, h1, 260, 980); h3 = grow(col3, h3, 150, 900); }
  $effect(() => { void n; void H; void nav.page; void acc.lens; void acc.range; void app.version; const r = requestAnimationFrame(fit); return () => cancelAnimationFrame(r); });
</script>
<div class="w n{n}" bind:clientWidth={W}>
  <div class="col scroll hide-sb" bind:this={col1} use:keepScroll={{ key: 'accounts|w1' }}><div class="in">
    <div class="lt"><h1 class="t-title">Accounts</h1><Btn kind="icon" icon="plus" label="Add property" onclick={onadd} /></div>
    <Hero height={n === 1 ? 300 : h1} bleed={24} card />
    {#if n === 1}<Attention /><Groups />{/if}
    <div class="pr" class:one={n === 1}><Section title={moveTitle()}><Today /></Section>{#if acc.lens !== 'spendable'}<Section title="Change" meta={RANGE_NAME[acc.range]}><Change /></Section>{/if}</div>
    {#if n <= 2}<Section title="Plan" href={nav.href('plan')}><PlanCard /></Section>{/if}
  </div></div>
  {#if n >= 2}<div class="col scroll hide-sb" use:keepScroll={{ key: 'accounts|w2' }}><div class="in"><Attention /><Groups /></div></div>{/if}
  {#if n >= 3}<div class="col scroll hide-sb" bind:this={col3} use:keepScroll={{ key: 'accounts|w3' }}><div class="in"><Section title="Holdings" href={nav.href('investments')}><Holdings /></Section>{#if n >= 4}<Section title="Market" href={nav.href('investments')}><Market height={h3} /></Section>{:else}<Section title="Plan" href={nav.href('plan')}><PlanCard /></Section><Section title="Cash" href={nav.href('plan')}><Cash /></Section>{/if}</div></div>{/if}
  {#if n >= 4}<div class="col scroll hide-sb" use:keepScroll={{ key: 'accounts|w4' }}><div class="in"><Section title="Plan" href={nav.href('plan')}><PlanCard /></Section><Section title="Cash" href={nav.href('plan')}><Cash /></Section><Section title="Monthly net" meta="12-month average"><Drift /></Section></div></div>{/if}
</div>
<style>
  .w { position: absolute; inset: 0; display: grid; gap: 24px; padding: 18px 24px 22px 12px; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); } .w :global(.sr) { right: 0; }
  .n2 { grid-template-columns: minmax(0, 1.3fr) minmax(380px, 1fr); gap: 20px; } .n3 { grid-template-columns: minmax(0, 1.35fr) minmax(420px, .85fr) minmax(480px, 1fr); } .n4 { grid-template-columns: minmax(0, 1.5fr) minmax(440px, .86fr) minmax(520px, 1fr) minmax(400px, .78fr); gap: 28px; }
  .col { min-height: 0; border-radius: 20px; position: relative; } .in { display: grid; align-content: start; gap: 14px; grid-template-columns: minmax(0, 1fr); padding-bottom: 2px; }
  .lt { display: flex; align-items: center; justify-content: space-between; min-height: 40px; } .lt h1 { font-size: 1.75rem; } .pr { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; } .pr > :global(.sec) { display: flex; flex-direction: column; } .pr > :global(.sec > .body) { flex: 1; display: flex; } .pr > :global(.sec > .body > *) { flex: 1; display: flex; flex-direction: column; min-width: 0; } .pr > :global(.sec > .body > * > *) { flex: 1 0 auto; } .one { grid-template-columns: minmax(0, 1fr); } .in { container-type: inline-size; } @container (max-width: 640px) { .pr { grid-template-columns: minmax(0, 1fr); } }
</style>
