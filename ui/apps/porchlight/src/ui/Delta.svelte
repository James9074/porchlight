<script lang="ts">
  /** Signed change: triangle + sign + figure. Colour is third, never alone. `good`: which direction is good ('up', 'down' or 'none'). */
  import { pct as fmtPct } from '@fm/data';
  import { money } from '../lib/fmt';
  let { v, pct = null, good = 'up', suffix = '', cents = false, size = 'm', est = false }: { v: number | null; pct?: number | null; good?: 'up' | 'down' | 'none'; suffix?: string; cents?: boolean; size?: 'm' | 's'; /** Printed with ≈. */ est?: boolean } = $props();
  const dir = $derived(v == null && pct == null ? 0 : Math.sign(v ?? pct ?? 0));
  const tone = $derived(good === 'none' || !dir ? 'flat' : (dir > 0) === (good === 'up') ? 'up' : 'down');
</script>
<span class="delta num {tone} {size}">
  {#if dir}<svg viewBox="0 0 10 10" aria-hidden="true"><path d={dir > 0 ? 'M5 1.6l3.9 6.2a.5.5 0 0 1-.43.76H1.53a.5.5 0 0 1-.43-.76z' : 'M5 8.4L1.1 2.2a.5.5 0 0 1 .43-.76h6.94a.5.5 0 0 1 .43.76z'} /></svg>{/if}
  {#if v != null}<span>{#if est}<span class="ap" aria-hidden="true">≈</span><span class="sr">about </span>{/if}{money(v, { sign: 'always', cents })}</span>{/if}
  {#if pct != null}<span class:paren={v != null}>{v != null ? '(' : ''}{fmtPct(pct, 2, v != null ? 'never' : 'always')}{v != null ? ')' : ''}</span>{/if}
  {#if v == null && pct == null}<span>–</span>{/if}
  {#if suffix}<span class="sfx">{suffix}</span>{/if}
</span>
<style>
  .delta { display: inline-flex; align-items: baseline; gap: .3em; font-weight: 620; font-size: .9375rem; }
  :global([data-big]) .delta { flex-wrap: wrap; }
  .s { font-size: .8125rem; }
  svg { width: .62em; height: .62em; fill: currentColor; align-self: center; margin-right: .02em; }
  .up { color: var(--up); } .down { color: var(--down); } .flat { color: var(--ink-2); }
  .sfx { color: var(--ink-2); font-weight: 500; }
</style>
