<script lang="ts" module>
  /** The picked day outlives a fold. */
  const held = $state<{ pick: string | null }>({ pick: null });
</script>
<script lang="ts">
  /** What is coming: a strip of days, then the next things in date order. Press a day to see only that day. */
  import { K, accountName, type AheadEvent } from '@fm/data';
  import Sk from '../ui/Sk.svelte';
  import DayStrip from './DayStrip.svelte';
  import Row from '../ui/Row.svelte';
  import Est from '../ui/Est.svelte';
  import Tile from '../ui/Tile.svelte';
  import State from '../ui/State.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { billsAhead, comingEvents, plan, eventNode, legsLabel, monday, spends } from '../lib/upcoming';
  import { eventCat } from '../lib/cats';
  import { aliased } from '../lib/payee';
  import { money, dayLabel, maskName, fmtDate, addDays } from '../lib/fmt';
  let { limit = 5, days = 14, fill = false }: { limit?: number; days?: number; /** Takes the height it is given and scrolls inside. */ fill?: boolean } = $props();
  /** Bills and subscriptions follow the first paint; paydays alone would look like everything. */
  const wait = $derived(app.waiting(K.bills, K.subscriptions)), lost = $derived(!wait && !app.got(K.bills, K.subscriptions));
  const pick = $derived(held.pick);
  const strip = $derived(plan(app.s, layout.scale >= 1.4 ? Math.min(7, days) : days).map((d) => ({ date: d.date, out: d.out, in: d.in, est: d.est, n: d.events.length })));
  const all = $derived(comingEvents(app.s, 45));
  const monthLeft = $derived(billsAhead(app.s, app.today.slice(0, 7), 0).total);
  const end = $derived(addDays(app.today, 6));
  const week = $derived(all.filter((e) => e.date <= end));
  const weekOut = $derived(week.reduce((a, e) => a + (spends(e) ? -e.amount! : 0), 0));
  /** The biggest of the next seven days in date order, so the largest bill is never the one left out; then what follows. */
  const size = (e: AheadEvent) => Math.abs(e.amount ?? 0);
  const top = $derived.by(() => { if (week.length <= limit + 1) return all.slice(0, Math.max(limit, week.length)); const keep = new Set([...week].sort((a, b) => size(b) - size(a)).slice(0, limit)); return week.filter((e) => keep.has(e)); });
  const list = $derived(pick ? all.filter((e) => e.date === pick) : fill ? all : top);
  const rest = $derived(week.filter((e) => !top.includes(e) && spends(e)));
  /** Filling a column: by week, each with its total. */
  const groups = $derived.by(() => {
    if (!fill || pick) return [{ key: '', label: '', out: 0, in: 0, est: false, rows: list }];
    const g = new Map<string, { key: string; label: string; out: number; in: number; est: boolean; rows: AheadEvent[] }>(), now = monday(app.today);
    for (const e of list) { const w = monday(e.date); let x = g.get(w); if (!x) g.set(w, (x = { key: w, label: w === now ? 'This week' : w === addDays(now, 7) ? 'Next week' : `${fmtDate(w)} – ${fmtDate(addDays(w, 6))}`, out: 0, in: 0, est: false, rows: [] })); x.rows.push(e); if (spends(e) && e.certainty === 'estimated') x.est = true; if (spends(e)) x.out -= e.amount!; else if ((e.amount ?? 0) > 0 && e.cash) x.in += e.amount!; }
    return [...g.values()];
  });
  const amt = (e: AheadEvent) => (e.amount == null ? '–' : (e.certainty === 'estimated' ? '≈' : '') + money(e.amount, { cents: true, sign: e.amount > 0 && e.kind !== 'dividend' ? 'always' : 'never' }));
  const go = (e: AheadEvent) => { if (e.kind === 'card-payment' && e.ref.card) nav.open('account', e.ref.card); else if (e.ref.subscription) nav.show('sub', e.ref.subscription); else if (e.ref.bill) nav.show('bill', e.ref.bill); else nav.go('recurring'); };
</script>
<div class="cm" class:grow={fill}>
  <DayStrip days={wait ? strip.map((d) => ({ ...d, out: 0, in: 0, n: 0 })) : strip} bind:pick={held.pick} label="Next {days} days" />
  <div class="list" class:scroll={fill}>
    {#if wait}<div role="status" aria-label="Loading">{#each { length: Math.max(3, Math.min(6, limit)) } as _, i (i)}<div class="sk"><Sk w={40} h={40} r={14} /><span><Sk w={120} h={15} /><Sk w={84} h={12} /></span><Sk w={64} h={15} /></div>{/each}</div>
    {:else}{#each groups as g (g.key)}
    {#if g.label}<h3 class="wk t-meta"><span>{g.label}</span><span class="num">{#if g.in >= .5}<span class="inn"><span class="ap">≈</span>{money(g.in, { sign: 'always' })}</span>{/if}{#if g.out >= .5}<span>{#if g.est}<span class="ap">≈</span>{/if}{money(g.out)}</span>{/if}</span></h3>{/if}
    {#each g.rows as e (e.id)}
      {@const c = eventCat(e, eventNode(app.s, e))}
      <Row onclick={() => go(e)} label="{e.title}, {amt(e)}, {dayLabel(e.date, app.today)}">
        {#snippet lead()}<Tile glyph={c.glyph} family={c.family} mono={e.kind === 'subscription'} name={e.kind === 'subscription' ? e.title : undefined} />{/snippet}
        {#snippet title()}{maskName(e.title, e.person)}{/snippet}
        {#snippet sub()}<span class="num" class:soon={e.date <= app.today}>{dayLabel(e.date, app.today)}</span>{#if e.kind === 'bill' && e.detail && aliased(e.title)}<i></i><span>{e.detail}</span>{/if}{#if legsLabel(e)}<i></i><span class="num">{legsLabel(e)}</span>{:else if e.account}<i></i><span>{accountName(app.s, e.account.key).short}</span>{/if}{#if e.kind === 'dividend'}<i></i><span>Reinvested</span>{/if}{#if e.inferred}<i></i><span>Unsure</span>{/if}{/snippet}
        {#snippet figure()}<span class:inn={(e.amount ?? 0) > 0 && e.kind !== 'dividend'}><Est t={amt(e)} /></span>{/snippet}
      </Row>
    {/each}
    {/each}
    {#if lost}<State compact icon="alert" title="Could not load bills" action="Try again" busy={app.refreshing} onclick={app.refresh} />{:else if !list.length}<State compact icon="check" title="Nothing coming" />{/if}{/if}
  </div>
  {#if wait}{:else if fill && !pick}<a class="sum t-meta" href={nav.href('recurring')}><span>Left in {fmtDate(app.today, 'mlong')}</span><span class="num r"><span><span class="ap">≈</span>{money(monthLeft)}</span></span></a>
  {:else if !fill && !pick && week.length}<a class="sum t-meta" href={nav.href('recurring')}><span>Next 7 days</span><span class="num r">{#if rest.length}<span class="q2">{rest.length} more {money(rest.reduce((a, e) => a - e.amount!, 0))}</span>{/if}<span><span class="ap">≈</span>{money(weekOut)}</span></span></a>{/if}
</div>
<style>
  .sk { display: flex; align-items: center; gap: 12px; min-height: 62px; padding: 0 16px; } .sk > span { flex: 1; display: grid; gap: 7px; }
  .cm { container-type: inline-size; }
  .grow { flex: 1; min-height: 0; display: flex; flex-direction: column; } .grow .list { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: none; } .grow .sum { flex: none; }
  .wk { position: sticky; top: 0; z-index: 2; display: flex; justify-content: space-between; padding: 8px 16px 7px; font-weight: 620; background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); } .wk .num { display: inline-flex; gap: 12px; }
  .list { border-top: 1px solid var(--line); }
  .list i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); } .soon { color: var(--lamp-text); font-weight: 640; } .inn { color: var(--up); }
  .sum { display: flex; justify-content: space-between; padding: 12px 16px 13px; border-top: 1px solid var(--line); } .sum .num.r { display: flex; gap: 10px; align-items: baseline; } .sum .num { color: var(--ink); font-weight: 620; } .sum .num .q2 { color: var(--ink-2); font-weight: 500; }
  .list :global(.row) { min-height: 58px; }
  @media (hover: hover) { .sum:hover { background: var(--sunk); } }
</style>
