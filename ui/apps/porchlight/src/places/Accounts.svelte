<script lang="ts">
  /** Accounts: net worth and its line, what moved, every account, how long it lasts. */
  import { freshness } from '@fm/data';
  import Place from '../shell/Place.svelte';
  import Section from '../ui/Section.svelte';
  import State from '../ui/State.svelte';
  import Btn from '../ui/Btn.svelte';
  import Skeleton from '../ui/PageSkeleton.svelte';
  import Hero from './accounts/Hero.svelte';
  import Today from './accounts/Today.svelte';
  import Change from './accounts/Change.svelte';
  import Groups from './accounts/Groups.svelte';
  import Attention from './accounts/Attention.svelte';
  import PlanCard from './accounts/PlanCard.svelte';
  import AssetSheet from './accounts/AssetSheet.svelte';
  import Wide from './accounts/Wide.svelte';
  import { acc, RANGE_NAME } from './accounts/state.svelte';
  import { app } from '../lib/app.svelte';
  import { moveTitle } from '../lib/day';
  import { ui } from '../lib/ui.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  const ready = $derived(app.status === 'ready'), blank = $derived(app.blank), ok = $derived(ready && !blank);
  const lean = $derived(!layout.desk && (layout.h < 720 || layout.tall));
  const chartH = $derived(layout.desk ? Math.max(220, Math.min(420, layout.h - 520)) : layout.tall ? Math.max(96, Math.round(layout.h / 2) - 12 - 48 - 222) : layout.split ? Math.max(120, layout.h - 456) : layout.short ? 132 : layout.h < 720 ? 168 : 216);
  const spendable = $derived(acc.lens === 'spendable');
  /** Rotated fold with a page below the crease: the list takes the upper half. */
  const listUp = $derived(layout.tall && !!nav.page);
  const bad = $derived(ok ? freshness(app.s).attention.length > 0 : false);
</script>
{#snippet center()}<h1 class="ttl">Accounts</h1>{/snippet}
{#snippet acts()}{#if ok}<Btn kind="icon" icon="plus" label="Add property" onclick={() => { ui.addAsset = true; }} />{/if}{/snippet}
{#snippet hero()}<div class="s hero" data-anchor="worth"><Hero height={chartH} bleed={layout.desk ? 24 : 16} card={layout.desk} {lean} /></div>{/snippet}
{#snippet today()}<div class="s" data-anchor="today"><Section title={moveTitle()}><Today /></Section></div>{/snippet}
{#snippet change()}{#if !spendable}<div class="s" data-anchor="change"><Section title="Change" meta={RANGE_NAME[acc.range]}><Change /></Section></div>{/if}{/snippet}
{#snippet list()}<div class="s" data-anchor="list"><Groups /></div>{/snippet}
{#snippet plan()}<div class="s" data-anchor="plan"><Section title="Plan" href={nav.href('plan')}><PlanCard /></Section></div>{/snippet}
{#snippet attention()}{#if bad}<div class="s at"><Attention /></div>{/if}{/snippet}

{#if ok && layout.wide}<Wide onadd={() => { ui.addAsset = true; }} />
{:else if app.status === 'loading' && layout.wide}<Skeleton kind="place" />
{:else}<Place name="accounts" title="Accounts" large={layout.desk} center={layout.desk ? undefined : center} actions={acts} {main} side={(ok || app.status === 'loading') && !layout.phone ? side : undefined} surface={!blank && app.status !== 'error'} sideTitle="Today and plan" />{/if}
{#snippet main()}
  {#if app.status === 'loading'}<Skeleton kind="place" {chartH} />
  {:else if app.status === 'error'}<State icon="alert" title="Could not reach your accounts" meta={app.error} action="Try again" onclick={app.retry} />
  {:else if blank}<State icon="accounts" title="No accounts yet" action={app.syncWord('all', 'Sync')} busy={app.syncing} onclick={() => app.sync()} />
  {:else if layout.desk}{@render hero()}{#if spendable}<div class="pair one"><Groups spark={layout.w > 1500} /></div>{:else}<div class="pair"><Groups only={['bank', 'invest']} past={false} spark={layout.w > 1500} /><Groups only={['cards', 'property', 'loans']} spark={layout.w > 1500} /></div>{/if}
  {:else if listUp}{@render list()}
  {:else}{@render hero()}{#if !layout.tall}{@render attention()}{/if}{#if layout.phone}{@render list()}{@render today()}{@render change()}{@render plan()}{:else if layout.split}{@render list()}{/if}{/if}
{/snippet}
{#snippet side()}
  {#if !ok}<div class="sk"><Skeleton kind="page" bare /></div>
  {:else if layout.tall}<div class="duo"><div>{@render list()}</div><div>{@render attention()}{@render today()}{@render plan()}{@render change()}</div></div>
  {:else}{#if layout.desk}{@render attention()}{/if}{@render today()}{@render change()}{@render plan()}{/if}
{/snippet}
{#if ui.addAsset && ok}<AssetSheet onclose={() => { ui.addAsset = false; }} />{/if}
<style>
  .ttl { font-size: 1.25rem; font-weight: 680; letter-spacing: -.022em; line-height: 44px; white-space: nowrap; }
  :global(.phone) .hero, :global(.split) .hero, :global(.tall) .hero { background: var(--surface); border-radius: 0 0 24px 24px; box-shadow: var(--e1); overflow: clip; }
  .s { padding: 12px var(--gut-r) 0 var(--gut); flex: none; scroll-margin-top: 4px; } .hero { padding: 0; }
  .sk { padding: 4px 16px 0 4px; } :global(.tall) .sk { padding: 0 16px; } :global(.desk) .sk { padding: 0; }
  .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; padding-bottom: 24px; align-items: start; }
  .one { grid-template-columns: minmax(0, 1fr); } .duo { display: grid; grid-template-columns: 1fr 1fr; align-items: start; } .duo > div:first-child .s { padding-right: 10px; } .duo > div:last-child .s { padding-left: 10px; }
  :global(.desk) .s { padding: 0; margin-bottom: 14px; }
  :global(.split .side) .s { padding: 4px 16px 10px 4px; } :global(.split .main) .s:not(.hero) { padding: 12px 0 0 14px; }
</style>
