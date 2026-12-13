<script lang="ts">
  /** Spending on a wide screen: months and the flow of the month · categories · merchants and biggest · everything that posted. With a page open it keeps the first two. */
  import { spending } from '@fm/data';
  import Section from '../../ui/Section.svelte';
  import Panel from '../../home/Panel.svelte';
  import TxList from '../../ui/TxList.svelte';
  import StaleBar from '../../ui/StaleBar.svelte';
  import SpendHero from './SpendHero.svelte';
  import CatRows from './CatRows.svelte';
  import Small from './Small.svelte';
  import FlowCard from './FlowCard.svelte';
  import FlowPeek from './FlowPeek.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { month } from '../../lib/month.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { keepScroll } from '../../lib/scroll';
  import { count, money, monthName } from '../../lib/fmt';
  import { view } from './view.svelte';
  const paged = $derived(!!nav.page);
  const m = $derived(month.value), past = $derived(view.shown);
  const ultra = $derived(layout.cls === 'ultra'), big = $derived(layout.w >= 3000);
  const rows = $derived(spending(app.s).rows({ range: past }));
  let fh = $state(560);
  const heroH = $derived(Math.max(200, Math.min(380, layout.h * (layout.w >= 3000 ? .25 : .19))) + (layout.w >= 3000 ? 30 : 0));
</script>
<div class="wide" class:paged class:ultra class:big><h1 class="sr">Spending</h1>
  <div class="col over" class:scroll={paged} class:hide-sb={paged} use:keepScroll={{ key: 'spending|w1' }}>
    <StaleBar inset={false} /><SpendHero height={heroH} bleed={28} card tabs side={!paged && big} />
    <div class="gap"></div>
    {#if paged}{#if nav.page?.page !== 'cashflow'}<Section title="Cash flow" href={nav.href('cashflow')} meta={monthName(past, app.today)}><FlowPeek id={past} /></Section>{/if}<div class="gap"></div><Section title="Biggest" meta={monthName(past, app.today)}><Small kind="biggest" range={past} limit={Math.max(5, Math.floor((layout.h - heroH - (nav.page?.page === 'cashflow' ? 330 : 700)) / 63))} /></Section>
    {:else}<Panel id="spending|flow" title="Cash flow" href={nav.href('cashflow')} scroll={false}><div class="fl" bind:clientHeight={fh}><FlowCard height={Math.max(380, fh - 92)} /></div></Panel>{/if}
  </div>
  <div class="col"><Panel id="spending|cats" title="Categories" meta={monthName(m, app.today)}><CatRows month={m} /></Panel></div>
  {#if !paged}
    {#if big}<div class="col"><Panel id="spending|mer" title="Merchants" meta={monthName(past, app.today)}><Small kind="merchants" range={past} limit={40} /></Panel></div>{/if}
    {#if ultra}<div class="col scroll hide-sb" use:keepScroll={{ key: 'spending|w4' }}>
      <Section title="One-offs" meta="12 months"><Small kind="oneoffs" range="12m" limit={10} /></Section><div class="gap"></div><Section title="Refunds" meta="12 months"><Small kind="refunds" range="12m" limit={8} /></Section>
    </div>{/if}
    <div class="col last scroll hide-sb" inert={!!nav.detail} use:keepScroll={{ key: 'spending|w5' }}>
      {#if !ultra}<Section title="One-offs" meta="12 months"><Small kind="oneoffs" range="12m" limit={big ? 7 : 5} /></Section><div class="gap"></div>{#if !big}<Section title="Merchants" meta={monthName(past, app.today)}><Small kind="merchants" range={past} limit={8} /></Section><div class="gap"></div>{/if}<Section title="Refunds" meta="12 months"><Small kind="refunds" range="12m" limit={big ? Math.max(4, Math.floor((layout.h - 640) / 61)) : 4} /></Section>
      {:else}<Section title="Transactions" href={nav.href('transactions')} meta="{count(rows.length)} · {money(spending(app.s).totals(past).spending)}" card={false}><TxList rows={rows.slice(0, 60)} whole /></Section>{/if}
      
    </div>
  {/if}
</div>
<style>
  .wide { position: absolute; inset: 0; display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(420px, .9fr) calc(var(--insp) - 24px); gap: 24px; padding: 0 24px 0 12px; }
  .big { grid-template-columns: minmax(0, 2.1fr) minmax(460px, .78fr) minmax(420px, .66fr) calc(var(--insp) - 24px); gap: 28px; }
  .ultra { grid-template-columns: minmax(0, 2.5fr) minmax(500px, .74fr) minmax(460px, .6fr) minmax(460px, .6fr) calc(var(--insp) - 24px); gap: 32px; }
  .paged { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .fl { flex: 1; min-height: 0; overflow: clip; } .over > :global(.panel) { flex: 1 1 0 !important; }
  .col { min-height: 0; padding-top: 18px; container-type: inline-size; } .over { padding-left: 2px; } .gap { height: 14px; flex: none; }
  .col { display: flex; flex-direction: column; padding-bottom: 20px; } .col > :global(*) { flex: none; } .col > :global(.sec:last-child) { flex: 1 0 auto; display: flex; flex-direction: column; } .col > :global(.sec:last-child > .body) { flex: 1 0 auto; }
</style>
