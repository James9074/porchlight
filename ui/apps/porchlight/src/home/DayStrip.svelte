<script lang="ts">
  /** A row of days with the money of each under it. Press a day to see only that day, press again for all of them. */
  import { app } from '../lib/app.svelte';
  import { money, fmtDate, dom } from '../lib/fmt';
  export interface StripDay { date: string; out: number; in: number; n: number; /** Unposted and not exact. */ est?: boolean }
  let { days, pick = $bindable(null), label, end = false }: { days: readonly StripDay[]; pick?: string | null; label: string; /** Opens scrolled to the last day. */ end?: boolean } = $props();
  let el = $state<HTMLElement>();
  const max = $derived(Math.max(1, ...days.map((d) => Math.max(d.out, d.in))));
  $effect(() => { if (end && el) el.scrollLeft = el.scrollWidth; });
</script>
<div class="strip hide-sb" role="group" aria-label={label} data-no-pull bind:this={el}>
  {#each days as d (d.date)}
    {@const inn = d.in > d.out}
    <button class="day" class:today={d.date === app.today} class:on={pick === d.date} class:has={d.n > 0} aria-pressed={pick === d.date} disabled={!d.n && d.date !== app.today} onclick={() => { pick = pick === d.date || !d.n ? null : d.date; }}>
      <span class="wd">{fmtDate(d.date, 'wd').slice(0, 1)}</span><span class="n num">{dom(d.date)}</span>
      <span class="a num" class:in={inn}>{#if inn}{#if d.est}<span class="ap">≈</span>{/if}+{money(d.in, { compact: true, noSymbol: true })}{:else if d.out >= .5}{#if d.est}<span class="ap">≈</span>{/if}{money(d.out, { compact: d.out >= 1000, noSymbol: true })}{:else}&nbsp;{/if}</span>
      <span class="bar" class:in={inn} style="height:{d.out || d.in ? Math.max(2, (Math.max(d.out, d.in) / max) * 20) : 0}px"></span><span class="sr">, {fmtDate(d.date, 'full')}{d.out ? ', ' + money(d.out) + ' out' : ''}{d.in ? ', ' + money(d.in) + ' in' : ''}</span>
    </button>
  {/each}
</div>
<style>
  .strip { display: grid; grid-auto-flow: column; grid-auto-columns: max(calc((100cqi - 24px) / 7), 2.5rem); overflow-x: auto; scroll-snap-type: x proximity; padding: 12px 12px 8px; flex: none; }
  @container (min-width: 620px) { .strip { grid-auto-columns: max(calc((100cqi - 24px) / 14), 2.5rem); } }
  @media (pointer: fine) { @container (min-width: 490px) { .strip { grid-auto-columns: calc((100cqi - 24px) / 14); } .day { min-width: 0; } } }
  :global([data-big]) .strip { grid-auto-columns: max(calc((100cqi - 24px) / 7), 2.75rem); }
  .day { scroll-snap-align: start; scroll-margin-left: 12px; display: grid; grid-template-rows: auto auto auto 22px; justify-items: center; align-items: center; gap: 2px; min-width: 40px; padding: 4px 0 4px; border-radius: 14px; cursor: default; } .day.has { cursor: pointer; }
  .wd { font-size: .75rem; font-weight: 600; color: var(--ink-2); } .n { min-width: 34px; min-height: 32px; padding: 0 2px; display: grid; place-items: center; border-radius: 11px; font-weight: 640; font-size: 1rem; color: var(--ink-2); } .has .n { color: var(--ink); } .today .n { background: var(--lamp); color: var(--on-lamp); font-weight: 700; }
  .a { min-height: 17px; font-size: .75rem; font-weight: 600; color: var(--ink-2); letter-spacing: -.02em; } .a.in { color: var(--up); }
  .bar { align-self: start; width: 7px; border-radius: 3px; background: var(--band-2); } .bar.in { background: var(--up); }
  .on { background: var(--press); }
  @media (hover: hover) { .has:hover { background: var(--sunk); } .has.on:hover { background: var(--press); } }
</style>
