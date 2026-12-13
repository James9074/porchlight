<script lang="ts">
  /** Wide screens: filters and months · the list · where it went · merchants · what needs filing. The last column is where a detail opens. Every column ends on the same line. */
  import type { Snippet } from 'svelte';
  import Panel from '../../home/Panel.svelte';
  import Section from '../../ui/Section.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Search from './Search.svelte';
  import Filters from './Filters.svelte';
  import Found from './Found.svelte';
  import List from './List.svelte';
  import SelectBar from './SelectBar.svelte';
  import Summary from './Summary.svelte';
  import Bars from './Bars.svelte';
  import Kinds from './Kinds.svelte';
  import StaleBar from '../../ui/StaleBar.svelte';
  import TxDetail from '../details/TxDetail.svelte';
  import Seg from '../../ui/Seg.svelte';
  import ReviewStack from '../../ui/ReviewStack.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav, enc } from '../../lib/nav.svelte';
  import { review } from '../../lib/review.svelte';
  import { keepScroll } from '../../lib/scroll';
  import { count, money, monthName } from '../../lib/fmt';
  import { tx, parts } from './store.svelte';
  import { month } from '../../lib/month.svelte';
  let { actions, none, list = $bindable() }: { actions: Snippet; none: Snippet; list?: ReturnType<typeof List> } = $props();
  const m = $derived(tx.seen?.slice(0, 7) || month.auto);
  const rows = $derived(!tx.filtered ? tx.matches.filter((r) => r.month === m) : tx.matches);
  const who = $derived(parts(rows, 'merchant')), cats = $derived(parts(rows, 'category')), acc = $derived(parts(rows, 'account'));
  const ultra = $derived(layout.cls === 'ultra'), big = $derived(layout.w >= 3000);
  const left = $derived(review.left);
  /** Beside the list, whatever is in hand: the row last pointed at by key or press, else the first. A detail opens over it. */
  let hand = $state<string | null>(null);
  const at = $derived(tx.shown.find((r) => r.key === hand) ?? tx.shown[0]);
  const go = (d: 1 | -1) => { const i = tx.shown.findIndex((r) => r.key === at?.key) + d; if (tx.shown[i]) hand = tx.shown[i]!.key; };
  const label = $derived(tx.filtered ? tx.rangeLabel() : monthName(m, app.today));
</script>
{#snippet stepper()}<span class="st"><Btn kind="icon" icon="chevL" label="Previous transaction" disabled={!at || tx.shown[0] === at} onclick={() => go(-1)} /><Btn kind="icon" icon="chevR" label="Next transaction" disabled={!at || tx.shown[tx.shown.length - 1] === at} onclick={() => go(1)} /></span>{/snippet}
{#snippet reviewing()}<Section title="To review" href={nav.href('review')} meta={left.count ? `${count(left.count)} · ${money(left.total)}` : undefined} card={false}><ReviewStack queue={Math.floor((layout.h - 290) / 52.5)} /></Section>{/snippet}
<div class="wide" class:big class:ultra class:beside={!!nav.page}>
  <div class="col rail">
    <h1 class="t-title">Transactions</h1>
    <Search /><Filters stack notype={layout.h > 1000} />
    <Found />
    <Summary show="total" height={layout.h > 1200 ? 220 : 150} onmonth={(k) => list?.goMonth(k)} />
    {#if layout.h > 1000}<Panel id="tx|kinds" title="Type"><Kinds /></Panel>{/if}
  </div>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="col mid scroll" onfocusin={(e) => { const k = (e.target as HTMLElement).closest<HTMLElement>('[data-tx]')?.dataset.tx; if (k) hand = k; }} use:keepScroll={{ key: 'transactions|m' }}>
    <div class="bar"><Seg label="Order" size="s" value={tx.sort} onchange={(v) => { tx.sort = v; }} options={[{ value: 'date', label: 'Newest first' }, { value: 'size', label: 'Largest first' }]} /><span class="act">{@render actions()}</span></div>
    <StaleBar inset={false} />
    {#if tx.shown.length}<List bind:this={list} rows={tx.shown} sort={tx.sort} dense={tx.dense} months={!tx.narrowed && tx.sort === 'date'} stick={-18} />{:else}{@render none()}{/if}
    <div class="end"></div>
    {#if tx.selecting}<div class="dock"><SelectBar /></div>{/if}
  </div>
  <div class="col c3">
    <Panel id="tx|cats" title="Categories" meta={label} flex={2.6}><Bars items={cats} kind="category" limit={60} onpick={(k) => { tx.category = k; }} /></Panel>
    {#if acc.length > 1}<Panel id="tx|acc" title="Accounts" flex={1}><Bars items={acc} kind="account" limit={20} onpick={(k) => { tx.account = k; }} /></Panel>{/if}
  </div>
  <div class="col c4"><Panel id="tx|who" title="Merchants" meta={count(who.length)}><Bars items={who} kind="merchant" limit={60} onpick={(k) => nav.show('merchant', k)} /></Panel></div>
  {#if ultra}<div class="col c5 scroll hide-sb">{@render reviewing()}<div class="end"></div></div>{/if}
  <div class="col last">
    <Panel id="tx|one" title="Transaction" end={stepper}>{#if at}<div class="one">{#key at.key}<TxDetail arg={enc(at.key)} inspect />{/key}</div>{/if}</Panel>
  </div>
</div>
<style>
  .wide { position: absolute; inset: 0; display: grid; grid-template-columns: 300px minmax(560px, 1.5fr) minmax(330px, .8fr) calc(var(--insp) - 36px); grid-template-rows: minmax(0, 1fr); gap: 24px; padding: 0 24px 0 12px; }
  .col { min-height: 0; min-width: 0; padding: 18px 0 24px; display: flex; flex-direction: column; gap: 12px; } .scroll.col { display: block; padding-bottom: 0; container-type: inline-size; }
  .rail { gap: 14px; padding: 20px 2px 24px; } h1 { font-size: 1.75rem; min-height: 40px; flex: none; } .rail :global(.find) { flex: none; } .rail :global(.sum) { flex: none; }
  .c4 { display: none; } .bar { display: flex; align-items: center; justify-content: space-between; min-height: 40px; padding: 0 4px 6px; } .act { display: inline-flex; gap: 8px; align-items: center; } .end { height: 28px; }
  .one { padding: 18px 20px 24px; container-type: inline-size; } .st { display: inline-flex; }
  .big { grid-template-columns: 340px minmax(720px, 1.25fr) minmax(380px, .8fr) minmax(380px, .8fr) calc(var(--insp) - 36px); gap: 28px; } .big .c4 { display: flex; }
  .ultra { grid-template-columns: 400px minmax(900px, 1.3fr) minmax(480px, .8fr) minmax(480px, .8fr) minmax(480px, .74fr) calc(var(--insp) - 36px); gap: 32px; }
  .beside, .beside.big { grid-template-columns: 300px minmax(0, 1fr); } .beside.ultra { grid-template-columns: 380px minmax(0, 1fr) 420px; } .beside .c3, .beside .c4, .beside .c5, .beside .last { display: none; } .beside.ultra .c3 { display: flex; }
  .dock { position: sticky; bottom: 0; z-index: 6; padding-bottom: 16px; max-width: 760px; margin: 0 auto; }
</style>
