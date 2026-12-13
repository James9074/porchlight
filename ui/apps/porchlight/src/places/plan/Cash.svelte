<script lang="ts">
  /** Cash and what it earns, against the other places it could sit. */
  import { K, idleCash, pct } from '@fm/data';
  import Sk from '../../ui/Sk.svelte';
  import State from '../../ui/State.svelte';
  import Money from '../../ui/Money.svelte';
  import Delta from '../../ui/Delta.svelte';
  import { app } from '../../lib/app.svelte';
  import { fmtDate } from '../../lib/fmt';
  const c = $derived(idleCash(app.s));
  const rows = $derived(c ? [...c.alternatives.map((a) => ({ key: a.symbol, name: a.name, sym: a.symbol === 'HYSA_BENCHMARK' ? '' : a.symbol, y: a.yieldPct, d: a.deltaPerYear as number | null, note: a.dated ? fmtDate(a.asOf, 'mdy') : a.atFidelity ? 'Fidelity' : '', me: false })), { key: c.symbol, name: c.name, sym: c.symbol, y: c.yieldPct, d: null, note: 'Now', me: true }].sort((p, q) => q.y - p.y) : []);
  const top = $derived(Math.max(1, ...rows.map((r) => r.y)));
</script>
{#if c}<div class="ca">
  <div class="figs"><div class="f"><span class="t-meta">{c.symbol}, {pct(c.yieldPct, 2)}</span><span class="t-fig"><Money v={c.total} m="cash.moneyMarket" label="Money market" /></span></div><div class="f r"><span class="t-meta">A year</span><span class="t-fig"><Money v={c.perYear} m="cash.incomeYear" label="Interest a year" /></span></div></div>
  <dl><div><dt>A month</dt><dd><Money v={c.perMonth} m="cash.incomeMonth" label="Interest a month" /></dd></div><div><dt>A day</dt><dd><Money v={c.perDay} m="cash.incomeDay" label="Interest a day" /></dd></div></dl>
  <ul>{#each rows as r, i (r.key + i)}<li class:me={r.me}><span class="n"><span class="t-row">{r.name}</span><span class="t-meta num">{r.sym}{r.sym && r.note ? ' · ' : ''}{r.note}</span></span><span class="y"><span class="t-row num">{pct(r.y, 2)}</span><i style="width:{(r.y / top) * 100}%"></i></span><span class="d">{#if r.d !== null}<Delta v={r.d} size="s" />{:else}<span class="t-meta">–</span>{/if}</span></li>{/each}</ul>
</div>
{:else if app.waiting(K.cashDrag)}<div class="ws" role="status" aria-label="Loading"><Sk w="46%" h={30} />{#each { length: 4 } as _, i (i)}<Sk h={18} />{/each}</div>
{:else}<State compact icon="accounts" title={app.got(K.cashDrag) ? 'No cash to compare' : 'Could not load'} action={app.got(K.cashDrag) ? undefined : 'Try again'} busy={app.refreshing} onclick={app.refresh} />{/if}
<style>
  .ws { display: grid; gap: 18px; padding: 18px 16px; }
  .ca { padding: 16px 0 4px; container-type: inline-size; } .figs { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; padding: 0 16px 12px; } .f { display: grid; gap: 4px; justify-items: start; } .r { justify-items: end; }
  dl { display: grid; grid-template-columns: 1fr 1fr; margin: 0 16px; border-top: 1px solid var(--line); } dl div { padding: 10px 0 12px; display: grid; gap: 1px; justify-items: start; } dl div + div { padding-left: 16px; box-shadow: -1px 0 0 var(--line); } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-weight: 620; }
  li { display: grid; grid-template-columns: minmax(0, 1fr) 84px 92px; align-items: center; gap: 12px; min-height: 60px; padding: 8px 16px; border-top: 1px solid var(--line); } .n { display: grid; } .y { display: grid; gap: 4px; justify-items: end; } .y i { height: 4px; border-radius: 4px; background: var(--band-2); justify-self: end; } .d { text-align: right; } .me { background: var(--lamp-tint); } .me i { background: var(--lamp-mark); }
  :global([data-big]) .ca li { grid-template-columns: minmax(0, 1fr) auto; } :global([data-big]) .ca .n { grid-column: 1 / -1; }
  @container (max-width: 340px) { li { grid-template-columns: minmax(0, 1fr) 60px 84px; gap: 8px; } }
</style>
