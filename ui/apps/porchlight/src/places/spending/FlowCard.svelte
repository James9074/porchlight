<script lang="ts">
  /** The Sankey with its two switches: how far it splits, picture or table. */
  import SankeyFlow from '../../chart/SankeyFlow.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import State from '../../ui/State.svelte';
  import { app } from '../../lib/app.svelte';
  import { monthName } from '../../lib/fmt';
  import { flow } from './data';
  import { view } from './view.svelte';
  let { height = 520, title = true }: { height?: number; title?: boolean } = $props();
  let table = $state(false);
  const id = $derived(view.period === 'year' ? '12m' : view.shown);
  const f = $derived(flow(app.s, id));
</script>
<section class="fc" aria-label="Where it went">
  <header>{#if title}<h2 class="t-sec">{id === '12m' ? '12 months' : monthName(id, app.today)}</h2>{/if}<span class="r"><Seg label="Detail" size="s" value={view.depth} onchange={(v) => { view.depth = v; }} options={[{ value: 'group', label: 'Groups' }, { value: 'cat', label: 'Categories' }]} /><Btn kind="icon" icon={table ? 'spending' : 'table'} label={table ? 'Show picture' : 'Show table'} onclick={() => { table = !table; }} /></span></header>
  {#if f.empty}<State compact icon="clock" title="Nothing posted yet" />{:else}<div class="bd"><SankeyFlow flow={f} depth={view.depth} {table} {height} /></div>{/if}
</section>
<style>
  .fc { container-type: inline-size; } header { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 8px 4px 18px; flex-wrap: wrap; } .r { display: inline-flex; align-items: center; gap: 4px; margin-left: auto; }
  .bd { padding: 8px 6px 14px 16px; } @container (min-width: 700px) { .bd { padding: 14px 8px 20px 22px; } header { padding: 14px 14px 4px 22px; } }
  @container (max-width: 344px) { h2 { display: none; } .r { flex: 1; justify-content: space-between; } header { padding: 12px 8px 4px 12px; } .bd { padding-left: 12px; } }
</style>
