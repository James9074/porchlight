<script lang="ts">
  /** What the month still takes, what was paid, what comes in. */
  import Money from '../../ui/Money.svelte';
  import { app } from '../../lib/app.svelte';
  import { money } from '../../lib/fmt';
  import { monthSum } from './data';
  import { rec } from './state.svelte';
  let { column = false }: { column?: boolean } = $props();
  const m = $derived(rec.month), s = $derived(monthSum(app.s, m)), run = $derived(m === rec.run), ahead = $derived(m > rec.run);
  const total = $derived(s.paid + s.left);
</script>
<div class="sum" class:column>
  <div class="f1"><span class="t-meta">{run ? 'Left to pay' : ahead ? 'Known bills' : 'Paid'}</span><span class="t-hero">{#if run || ahead}<Money v={s.left} m="rec.left.{m}" label={run ? 'Left to pay' : 'Known bills'} />{:else}<Money v={s.paid} m="rec.paid.{m}" label="Paid" />{/if}</span></div>
  <div class="f2"><span class="t-meta">{run || ahead ? 'Coming in' : 'Came in'}</span><span class="t-fig in"><Money v={run || ahead ? s.incomeLeft : s.income} m="rec.in.{m}" sign="always" label="Coming in" /></span></div>
  {#if run && s.paid > 0}<div class="bar" aria-hidden="true"><span style="width:{(s.paid / Math.max(1, total)) * 100}%"></span></div><p class="t-meta num pd">{money(s.paid)} paid</p>{/if}
</div>
<style>
  .sum { display: flex; flex-wrap: wrap; align-items: last baseline; justify-content: space-between; gap: 4px 16px; } .f1, .f2 { display: grid; gap: 3px; } .f2 { text-align: right; justify-items: end; } .in { color: var(--up); }
  .bar { flex: 1 1 100%; height: 8px; border-radius: 4px; background: var(--press); overflow: clip; margin-top: 4px; } .bar span { display: block; height: 100%; background: var(--lamp-mark); border-radius: 4px; } .pd { flex: 1 1 100%; }
  .column { flex-direction: column; align-items: flex-start; gap: 14px; } .column .f2 { text-align: left; justify-items: start; } .column .bar, .column .pd { flex: none; width: 100%; }
</style>
