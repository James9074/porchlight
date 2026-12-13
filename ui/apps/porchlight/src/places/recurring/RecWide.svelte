<script lang="ts">
  /** Recurring on a wide screen: the named calendar over what pays for it · the month as a list · subscriptions · changes, cards and paydays. */
  import Panel from '../../home/Panel.svelte';
  import Money from '../../ui/Money.svelte';
  import Seg from '../../ui/Seg.svelte';
  import StaleBar from '../../ui/StaleBar.svelte';
  import CalCard from './CalCard.svelte';
  import Summary from './Summary.svelte';
  import DayList from './DayList.svelte';
  import Subs from './Subs.svelte';
  import Changes from './Changes.svelte';
  import PaidFrom from './PaidFrom.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { keepScroll } from '../../lib/scroll';
  import { money, fmtDate, count } from '../../lib/fmt';
  import { entries, monthSum } from './data';
  import { rec } from './state.svelte';
  import { coverage, subscriptionList } from '@fm/data';
  const L = $derived(subscriptionList(app.s)), es = $derived(entries(app.s, rec.month)), sum = $derived(monthSum(app.s, rec.month));
  const ultra = $derived(layout.cls === 'ultra'), big = $derived(layout.w >= 3000), paged = $derived(!!nav.page);
  const avail = $derived(layout.h - (big && !paged ? 690 : 236));
</script>
{#snippet subHead()}<div class="sh"><dl><div><dt>A month</dt><dd class="t-fig"><Money v={L.monthly} m="subs.month" cents label="Subscriptions a month" /></dd></div><div><dt>A year</dt><dd class="t-fig"><Money v={L.annual} m="subs.year" label="Subscriptions a year" /></dd></div><div><dt>Active</dt><dd class="t-fig num">{L.count}</dd></div></dl></div>{/snippet}
<div class="wide" class:big class:ultra class:paged><h1 class="sr">Recurring</h1>
  <div class="col one">
    <StaleBar inset={false} /><section class="card cal" aria-label="Calendar"><div class="sm"><Summary /></div><CalCard {avail} min={72} max={paged || !big ? 260 : 190} /></section>
    {#if big && !paged}<div class="three"><Panel id="rec|from" title="Paid from"><PaidFrom part="accounts" /></Panel><Panel id="rec|cards" title="Cards and paydays" meta="{money(coverage(app.s).cardsOwed)} owed now"><div class="cp"><div><PaidFrom part="cards" /></div><div><PaidFrom part="pay" /></div></div></Panel></div>{/if}
  </div>
  <div class="col"><Panel id="rec|list" title={rec.day ? fmtDate(rec.day, 'full') : rec.month === rec.run ? 'Coming up' : 'By week'}><DayList flat />{#snippet foot()}<p class="ft t-meta num"><span>{count(es.length)} in {fmtDate(rec.month + '-01', 'mlong')}</span><span class="r">{#if sum.cards >= .5}<span>{money(sum.cards)} to cards</span>{/if}<b>{#if rec.month >= rec.run}<span class="ap">≈</span>{/if}{money(rec.month >= rec.run ? sum.left : sum.paid)}</b></span></p>{/snippet}</Panel></div>
  {#if !paged}
    <div class="col" inert={!big && !!nav.detail}>{#if big}<Panel id="rec|subs" title="Subscriptions" head={subHead}><Subs changes={false} flat /></Panel>{:else}<div class="sg"><Seg fill label="Show" value={rec.tab === 'from' ? 'from' : 'subs'} onchange={(v) => { rec.tab = v; }} options={[{ value: 'subs', label: 'Subscriptions' }, { value: 'from', label: 'Paid from' }]} /></div>{#if rec.tab === 'from'}<div class="scr scroll hide-sb" use:keepScroll={{ key: 'recurring|w3' }}><PaidFrom /></div>{:else}<Panel id="rec|subs" title="Subscriptions" plain head={subHead}><Subs flat /></Panel>{/if}{/if}</div>
    {#if big}<div class="col" inert={!!nav.detail}><div class="scr last scroll hide-sb" use:keepScroll={{ key: 'recurring|w4' }}><Changes /></div></div>{/if}
  {/if}
</div>
<style>
  .wide { position: absolute; inset: 0; display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(400px, .85fr) calc(var(--insp) - 24px); gap: 24px; padding: 18px 24px 24px 12px; }
  .big { grid-template-columns: minmax(0, 2.2fr) minmax(430px, .72fr) minmax(440px, .74fr) calc(var(--insp) - 24px); gap: 28px; } .ultra { grid-template-columns: minmax(0, 2.6fr) minmax(500px, .72fr) minmax(520px, .74fr) calc(var(--insp) - 24px); gap: 32px; }
  .paged { grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); }
  .col { min-height: 0; min-width: 0; display: flex; flex-direction: column; container-type: inline-size; } .one { gap: 12px; } .one .cal { flex: 1 0 auto; } .big .one .cal { flex: none; } .scr { flex: 1; min-height: 0; border-radius: var(--r-l); } .sh { border-bottom: 1px solid var(--line); flex: none; } dl { display: flex; flex-wrap: wrap; gap: 8px 28px; justify-content: space-between; padding: 14px 16px 10px; } dl div { display: grid; gap: 2px; } dt { font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; } .ft { display: flex; justify-content: space-between; align-items: center; min-height: 46px; padding: 0 16px; } .ft .r { display: inline-flex; gap: 12px; } .ft b { color: var(--ink); font-weight: 640; } .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .cal { padding: 16px 18px 12px; } .sm { padding: 0 6px 6px; } .sm :global(.sum) { justify-content: flex-start; gap: 4px 48px; } .sm :global(.f2) { text-align: left; justify-items: start; }
  .three { flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 1.5fr; grid-template-rows: minmax(0, 1fr); gap: 24px; } .cp { display: grid; grid-template-columns: 1fr 1.15fr; min-height: 100%; } .cp > div + div { border-left: 1px solid var(--line); } .sg { padding-bottom: 10px; }
</style>
