<script lang="ts">
  /** Home: the month, what needs me, what is coming, then worth, categories, recent. One order on a phone; two panes on a fold; columns on a desk. */
  import { spending } from '@fm/data';
  import Place from '../shell/Place.svelte';
  import Section from '../ui/Section.svelte';
  import State from '../ui/State.svelte';
  import ReviewStack from '../ui/ReviewStack.svelte';
  import TxList from '../ui/TxList.svelte';
  import MonthTabs from './MonthTabs.svelte';
  import MonthHero from './MonthHero.svelte';
  import Coming from './Coming.svelte';
  import Worth from './Worth.svelte';
  import TopCats from './TopCats.svelte';
  import StaleBar from '../ui/StaleBar.svelte';
  import HomeSkeleton from './HomeSkeleton.svelte';
  import WideSkeleton from './WideSkeleton.svelte';
  import HomeWide from './HomeWide.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { month } from '../lib/month.svelte';
  import { review } from '../lib/review.svelte';
  import { notice } from '../lib/notice.svelte';
  import { nav } from '../lib/nav.svelte';
  import { count, money, monthName } from '../lib/fmt';
  import { homeRows } from './rows';
  const ready = $derived(app.status === 'ready');
  const blank = $derived(app.blank);
  const catMonth = $derived(ready && spending(app.s).month(month.value)?.status !== 'empty' ? month.value : month.last);
  const left = $derived(ready && !blank ? review.left : null);
  const title = $derived(ready && !blank ? monthName(month.value, app.today) : 'Home');
  const stale = $derived(!!notice.now);
  /** Short screens fold the switch into the status line so the review card starts above the fold. */
  const lean = $derived(!layout.desk && (layout.h < 720 || layout.tall));
  /** Shortest phones: no line of controls, so the whole review card shows under the chart. */
  const tight = $derived(layout.phone && layout.short && layout.scale < 1.2);
  const bar = $derived(stale ? 56 : 0);
  const heroH = $derived(layout.desk ? Math.max(230, Math.min(400, layout.h - 560)) : layout.split ? (lean ? Math.max(170, layout.h - 250) : 300) : layout.tall ? Math.max(150, Math.round(layout.h / 2) - 12 - 48 - 142) : layout.phone ? (tight ? Math.max(112, Math.min(200, layout.h - 440 - bar)) : lean ? Math.max(bar ? 92 : 120, Math.min(216, layout.h - 500 - bar)) : Math.max(bar ? 160 : 200, Math.min(300, layout.h - 555 - bar))) : 244);
</script>
{#snippet hero()}<div class="s hero o1" data-anchor="month"><StaleBar inset={!layout.desk} /><MonthHero height={heroH} bleed={layout.desk ? 24 : 18} panels={(layout.desk && layout.w > 1500) || layout.tall ? 2 : 1} card={layout.desk} flush={!layout.desk} tabs={layout.desk} {lean} {tight} /></div>{/snippet}
{#snippet reviewSec(queue: number)}<div class="s o2" data-anchor="review"><Section title="To review" href={nav.href('review')} more=", all" meta={left && left.count ? `${count(left.count)} · ${money(left.total)}` : undefined} card={false}><ReviewStack {queue} /></Section></div>{/snippet}
{#snippet coming(n: number)}<div class="s o3" data-anchor="coming"><Section title="Coming up" href={nav.href('recurring')}><Coming limit={n} /></Section></div>{/snippet}
{#snippet worth()}<div class="s o4" data-anchor="worth"><Section title="Net worth" href={nav.href('accounts')}><Worth /></Section></div>{/snippet}
{#snippet cats(n: number)}<div class="s o5" data-anchor="cats"><Section title="Categories" href={nav.href('spending')} meta={monthName(catMonth, app.today)}><TopCats month={catMonth} limit={n} /></Section></div>{/snippet}
{#snippet recent(n: number)}<div class="s o6" data-anchor="recent"><Section title="Recent" href={nav.href('transactions')} card={false}><TxList rows={homeRows(app.s, n)} sticky={false} whole more /></Section></div>{/snippet}

{#if layout.wide && (app.status === 'loading' || (ready && !blank))}
  {#if ready}<HomeWide />{:else}<WideSkeleton />{/if}
{:else}
  <Place name="home" {title} center={ready && !blank ? tabs : undefined} large={false} h1={ready && !blank ? `${title} spending` : ''} main={main} side={(ready && !blank && !layout.phone) || app.status === 'loading' ? side : undefined} surface={app.status === 'loading' || (ready && !blank)} sideTitle="Review and upcoming" bare />
{/if}
{#snippet tabs()}<MonthTabs compact />{/snippet}
{#snippet main()}
  {#if app.status === 'loading'}<HomeSkeleton {heroH} {lean} />
  {:else if app.status === 'error'}<State icon="alert" title="Could not reach your accounts" meta={app.error} action="Try again" onclick={app.retry} />
  {:else if blank}<State icon="accounts" title="No accounts yet" action={app.syncWord('all', 'Sync')} busy={app.syncing} onclick={() => app.sync()} />
  {:else}
    {@render hero()}
    {#if layout.phone}{@render reviewSec(0)}{@render coming(4)}{@render worth()}{@render cats(6)}{@render recent(10)}
    {:else if layout.desk}<div class="pair"><div>{@render cats(7)}</div><div>{@render recent(9)}</div></div>
    {:else if !layout.tall}{@render cats(6)}{@render recent(10)}{/if}
  {/if}
{/snippet}
{#snippet side()}
  {#if !ready}<HomeSkeleton part="side" />
  {:else if layout.tall}
    <div class="duo"><div>{@render reviewSec(2)}{@render worth()}{@render cats(5)}</div><div>{@render coming(5)}{@render recent(10)}</div></div>
  {:else}{@render reviewSec(layout.desk ? 4 : 0)}{@render coming(layout.desk ? 5 : 4)}{@render worth()}{/if}
{/snippet}
<style>
  :global(.phone) .hero, :global(.split) .hero, :global(.tall) .hero { background: var(--surface); border-radius: 0 0 24px 24px; }
  :global(.phone) .o2 { padding-top: 6px; }
  .s { padding: 14px var(--gut-r) 0 var(--gut); flex: none; scroll-margin-top: 4px; } .hero { padding: 0; }
  :global(.phone .outer .end) { flex: none; }
  .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; padding-bottom: 24px; }
  .duo { display: grid; grid-template-columns: 1fr 1fr; gap: 0; align-items: start; } .duo > div:first-child .s { padding-right: 12px; } .duo > div:last-child .s { padding-left: 12px; }
  :global(.desk) .s { padding: 0; margin-bottom: 16px; } :global(.desk) .hero { margin-bottom: 14px; }
  :global(.split .side) .s { padding: 4px 16px 10px 4px; } :global(.split .main) .s:not(.hero) { padding: 12px 0 0 14px; }
</style>
