<script lang="ts">
  /** Recent on a wide screen: two weeks of days, then the days themselves. Press a day, or keep only money out or in. */
  import { totalOut } from '@fm/data';
  import Panel from './Panel.svelte';
  import DayStrip from './DayStrip.svelte';
  import Seg from '../ui/Seg.svelte';
  import TxList from '../ui/TxList.svelte';
  import State from '../ui/State.svelte';
  import { app } from '../lib/app.svelte';
  import { nav } from '../lib/nav.svelte';
  import { addDays, count, money } from '../lib/fmt';
  import { recentRows, type Flow } from './rows';
  let { days = 14 }: { days?: number } = $props();
  let flow = $state<Flow>('all'), pick = $state<string | null>(null);
  const from = $derived(addDays(app.today, 1 - days));
  const base = $derived(recentRows(app.s, from));
  const strip = $derived(Array.from({ length: days }, (_, i) => { const date = addDays(from, i), rs = base.filter((r) => r.date === date), sp = rs.filter((r) => r.spend); return { date, n: rs.length, out: Math.max(0, totalOut(sp)), in: rs.reduce((a, r) => a + (r.flow === 'spending' ? 0 : r.amount), 0) }; }));
  const rows = $derived(recentRows(app.s, from, flow, pick));
  const out = $derived(rows.reduce((a, r) => a + r.cents, 0) / 100);
  const inn = $derived(rows.reduce((a, r) => a + (r.flow === 'spending' ? 0 : Math.round(r.amount * 100)), 0) / 100);
</script>
<Panel id="home|recent" title="Recent" href={nav.href('transactions')}>
  {#snippet end()}<Seg size="s" label="Show" value={flow} onchange={(v) => { flow = v as Flow; }} options={[{ value: 'all', label: 'All' }, { value: 'out', label: 'Spent' }, { value: 'in', label: 'Income' }]} />{/snippet}
  {#snippet head()}<div class="hd"><DayStrip days={strip} bind:pick label="Last {days} days" end /></div>{/snippet}
  {#snippet foot()}<a class="ft" href={nav.href('transactions')}><span class="t-meta num">{count(rows.length)} {rows.length === 1 ? 'transaction' : 'transactions'}</span><span class="r">{#if flow !== 'in' && out}<span class="t-row num">{money(out)}</span>{/if}{#if flow !== 'out' && inn}<span class="t-row num in">{money(inn, { sign: 'always' })}</span>{/if}</span></a>{/snippet}
  {#if rows.length}<TxList {rows} card={false} flat />{:else}<State compact icon="check" title={flow === 'in' ? 'No income' : 'Nothing spent'} />{/if}
</Panel>
<style>
  .hd { border-bottom: 1px solid var(--line); flex: none; }
  .ft { display: flex; align-items: center; justify-content: space-between; min-height: 46px; padding: 0 16px; } .r { display: inline-flex; gap: 14px; } .in { color: var(--up); }
  @media (hover: hover) { .ft:hover { background: var(--sunk); } }
</style>
