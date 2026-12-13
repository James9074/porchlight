<script lang="ts">
  /** A usual month with markets left out. */
  import { monthlyDrift } from '@fm/data';
  import Money from '../../ui/Money.svelte';
  import { app } from '../../lib/app.svelte';
  import { money } from '../../lib/fmt';
  const d = $derived(monthlyDrift(app.s));
  const rows = $derived([{ l: 'Pay', v: d.income.pay }, { l: '401(k)', v: d.income.retirement }, { l: 'Interest, today’s balance', v: d.interestNow }, { l: 'Other income', v: d.income.other }, { l: 'Dividends', v: d.dividends }, { l: 'Spending', v: d.spending }]);
  const max = $derived(Math.max(1, ...rows.map((r) => Math.abs(r.v))));
</script>
<div class="dr">
  <div class="hd"><span class="t-meta">Markets aside</span><span class="t-fig"><Money v={d.net} m="pl.drift" sign="always" label="A month, markets aside" /></span></div>
  {#each rows as r (r.l)}<div class="r"><span class="t-row">{r.l}</span><span class="b" aria-hidden="true"><i class:neg={r.v < 0} style="width:{Math.max(1.5, (Math.abs(r.v) / max) * 100)}%"></i></span><span class="t-row num v">{#if r.l.startsWith('Interest')}<span class="ap">≈</span>{/if}{money(r.v, { sign: 'always' })}</span></div>{/each}
</div>
<style>.dr { padding: 16px 0 4px; } .hd { display: grid; gap: 4px; justify-items: start; padding: 0 16px 10px; } .r { display: grid; grid-template-columns: minmax(96px, 1.1fr) minmax(0, 1fr) 84px; gap: 12px; align-items: center; min-height: 48px; padding: 6px 16px; border-top: 1px solid var(--line); } .b i { display: block; height: 8px; border-radius: 4px; background: var(--up); opacity: .8; } .b .neg { background: var(--band-2); opacity: 1; } .v { text-align: right; }</style>
