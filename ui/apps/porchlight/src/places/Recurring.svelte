<script lang="ts">
  /** Recurring: a month of bills and income, what is left to pay, subscriptions, and the accounts that pay. */
  import { onMount } from 'svelte';
  import { hotkeys } from '@fm/kit';
  import Place from '../shell/Place.svelte';
  import Gate from './Gate.svelte';
  import Section from '../ui/Section.svelte';
  import Seg from '../ui/Seg.svelte';
  import Sk from '../ui/Sk.svelte';
  import CalCard from './recurring/CalCard.svelte';
  import Summary from './recurring/Summary.svelte';
  import DayList from './recurring/DayList.svelte';
  import Subs from './recurring/Subs.svelte';
  import PaidFrom from './recurring/PaidFrom.svelte';
  import WideSkeleton from './spending/WideSkeleton.svelte';
  import StaleBar from '../ui/StaleBar.svelte';
  import RecWide from './recurring/RecWide.svelte';
  import { K } from '@fm/data';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { pad } from '../lib/edit.svelte';
  import { explain } from '../lib/explain.svelte';
  import { month } from '../lib/month.svelte';
  import { weekday, fmtDate } from '../lib/fmt';
  import Btn from '../ui/Btn.svelte';
  import { rec, type Tab } from './recurring/state.svelte';
  /** Nothing is right until bills and subscriptions are in. */
  const loading = $derived(app.status === 'loading' || (app.ok && app.waiting(K.bills, K.subscriptions)));
  const ready = $derived(app.ok && !loading);
  const weeks = $derived.by(() => { if (!ready) return 5; const f = rec.month + '-01', lead = (weekday(f) + 6) % 7, n = new Date(Date.UTC(+rec.month.slice(0, 4), +rec.month.slice(5, 7), 0)).getUTCDate(); return Math.ceil((lead + n) / 7); });
  /** Height for the weeks: what is left beside the summary. A phone's calendar is as tall as its days. */
  const avail = $derived(layout.phone ? 0 : layout.split ? layout.h - (layout.h < 660 ? 190 : 252) : layout.tall ? Math.floor(layout.h / 2 - 100) : Math.max(440, layout.h - 350));
  const min = $derived(layout.phone ? (layout.h < 700 ? 58 : 64) : layout.fold ? 48 : 64), max = $derived(layout.desk ? 132 : 92);
  const rowH = 66;
  const name = $derived(ready ? fmtDate(rec.month + '-01', rec.month.slice(0, 4) === app.today.slice(0, 4) ? (layout.scale > 1.3 || layout.w / layout.scale < 350 ? 'm' : 'mlong') : 'my') : '');
  onMount(() => {
    if (nav.detail?.kind === 'sub') rec.tab = 'subs';
    const free = () => nav.place === 'recurring' && !nav.page && app.status === 'ready' && ui.singleKeys && !ui.palette && !ui.prefs && !ui.keys && !pad.open && explain.id === null && !month.picking;
    return hotkeys([{ keys: '[', label: 'Previous month', group: 'Recurring', when: free, run: () => rec.step(-1) }, { keys: ']', label: 'Next month', group: 'Recurring', when: free, run: () => rec.step(1) }]);
  });
</script>
{#snippet pane()}
  <div class="s seg" data-anchor="tabs"><Seg fill label="Show" value={rec.tab} onchange={(v: Tab) => { rec.tab = v; }} options={[{ value: 'list', label: 'By week' }, { value: 'subs', label: 'Subscriptions' }, { value: 'from', label: 'Paid from' }]} /></div>
  <div class="s body">{#if rec.tab === 'list'}<DayList day={layout.phone ? null : rec.day} />{:else if rec.tab === 'subs'}<Subs />{:else}<PaidFrom />{/if}</div>
{/snippet}
{#if loading && layout.wide}<WideSkeleton kind="recurring" />
{:else if ready && layout.wide}<RecWide />
{:else}<Place name="recurring" title="Recurring" large={layout.desk || (!ready && !loading)} center={ready && !layout.desk ? mon : undefined} actions={ready && !layout.desk ? steps : undefined} surface={(ready || loading) && !layout.desk} {main} side={ready || loading ? side : undefined} bare />{/if}
{#snippet mon()}<h1 class="mh">{#if rec.month !== rec.run}<button onclick={() => { rec.month = rec.run; }} aria-label="{name}, back to this month">{name}</button>{:else}{name}{/if}</h1>{/snippet}
{#snippet steps()}<Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!rec.canPrev} onclick={() => rec.step(-1)} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!rec.canNext} onclick={() => rec.step(1)} />{/snippet}
{#snippet main()}
  {#if loading}<div class="hero sk" role="status" aria-label="Loading"><Sk w={80} h={14} /><Sk w={170} h={44} r={12} /><Sk h={rowH * 5 + 60} r={16} /></div>
  {:else if !ready}<Gate><span></span></Gate>
  {:else if layout.tall}<div class="hero duo"><div><StaleBar inset={false} /><Summary column /></div><CalCard {avail} {min} {max} head={false} /></div>
  {:else if layout.desk}<StaleBar inset={false} /><section class="hero card" aria-label="Calendar"><div class="sm"><Summary /></div><CalCard {avail} {min} {max} /></section><div class="two"><Section title="Paid from" card={false}><PaidFrom /></Section><Section title="Subscriptions" card={false}><Subs /></Section></div>
  {:else}<div class="hero" data-anchor="cal"><StaleBar inset={false} /><div class="sm"><Summary /></div><CalCard {avail} {min} {max} head={false} inline={layout.phone} /></div>{/if}
{/snippet}
{#snippet side()}
  {#if loading}<div class="sks">{#each { length: 7 } as _, i (i)}<div><Sk w={40} h={40} r={14} /><Sk w="50%" h={16} /><Sk w={60} h={16} /></div>{/each}</div>
  {:else if layout.desk}<Section title={rec.month === rec.run ? 'Coming up' : 'By week'} card={false}><DayList /></Section>
  {:else}{@render pane()}{/if}
{/snippet}
<style>
  .mh { font-size: 1.25rem; font-weight: 680; letter-spacing: -.02em; white-space: nowrap; } .mh button { min-height: 44px; font-weight: inherit; letter-spacing: inherit; border-radius: 10px; }
  .hero { background: var(--surface); border-radius: 0 0 24px 24px; box-shadow: var(--e1); padding: 4px 12px 10px; flex: none; } .sm { padding: 0 6px 8px; }
  .card .sm :global(.sum) { justify-content: flex-start; gap: 4px 48px; } .card .sm :global(.f2) { text-align: left; justify-items: start; }
  .duo { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 18px; padding: 8px 16px 12px 18px; align-items: start; }
  .card { border-radius: var(--r-l); padding: 14px 18px 12px; } .two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; margin-top: 14px; padding-bottom: 24px; align-items: start; }
  .s { padding: 14px var(--gut-r) 0 var(--gut); flex: none; scroll-margin-top: 0; } .body { padding-top: 8px; }
  :global(.split .side) .s { padding: 8px 16px 0 4px; } :global(.split .side) .body { padding-top: 8px; }
  .sk { display: grid; gap: 10px; } .sks { display: grid; gap: 6px; padding: 16px 18px; } .sks > div { display: grid; grid-template-columns: 40px 1fr auto; gap: 14px; align-items: center; min-height: 56px; }
</style>
