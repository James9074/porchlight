<script lang="ts">
  /** How long the money lasts and what the cash earns. */
  import Sk from '../../ui/Sk.svelte';
  import { accountList, burnKey, runway, idleCash, measure } from '@fm/data';
  import Money from '../../ui/Money.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { fmtDate } from '../../lib/fmt';
  import { explain } from '../../lib/explain.svelte';
  const r = $derived(runway(app.s)), c = $derived(idleCash(app.s));
</script>
<div class="pl">
  <div class="r"><a class="cover" href={nav.href('plan')} aria-label="Plan, runway"></a><span class="n"><span class="t-row">Runway</span><span class="t-meta num">6 months’ spending{#if r.until}<i></i>{fmtDate(r.until, 'my')}{/if}</span></span>{#if app.waiting(burnKey(6))}<Sk w={92} h={16} />{:else}<button class="t-row num x" data-explain="runway.6" onclick={(e) => explain.open('runway.6', e.currentTarget)}>{r.months === null ? '–' : r.months >= 1200 ? '100+ years' : `${r.months.toFixed(1)} months`}</button>{/if}<Icon name="chevR" size={17} w={2.2} /></div>
  {#if c}<div class="r"><a class="cover" href={nav.href('plan')} aria-label="Plan, cash"></a><span class="n"><span class="t-row">Cash interest</span><span class="t-meta num">{c.yieldPct.toFixed(2)}%<i></i>{c.symbol}</span></span><span class="t-row am"><Money v={c.perMonth} m="cash.incomeMonth" label="Interest a month" /><span class="t-meta">a month</span></span><Icon name="chevR" size={17} w={2.2} /></div>{/if}
  {#if measure(app.s, 'gain.unrealized')}<div class="r"><a class="cover" href={nav.href('investments')} aria-label="Investments"></a><span class="n"><span class="t-row">Fund gains</span><span class="t-meta">{accountList(app.s).some((a) => a.group === '529') ? 'Index funds and 529' : 'Index funds'}</span></span><span class="t-row"><Money v={measure(app.s, 'gain.unrealized')!.value} m="gain.unrealized" sign="always" label="Fund gains" /></span><Icon name="chevR" size={17} w={2.2} /></div>{/if}
</div>
<style>
  .r { position: relative; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; min-height: 62px; padding: 9px 12px 9px 16px; } .r + .r { border-top: 1px solid var(--line); } .cover { position: absolute; inset: 0; border-radius: 16px; } .cover:focus-visible { outline-offset: -4px; }
  .am { display: inline-flex; align-items: baseline; gap: 6px; }
  .n { flex: 1 1 7rem; display: grid; min-width: 0; } .n i { display: inline-block; width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); margin: 0 6px; vertical-align: middle; } .r :global(svg) { color: var(--ink-3); pointer-events: none; } .r :global(.x), .x { position: relative; z-index: 1; min-height: 44px; border-radius: 8px; }
  @media (hover: hover) { .r:has(.cover:hover) { background: var(--sunk); } }
</style>
