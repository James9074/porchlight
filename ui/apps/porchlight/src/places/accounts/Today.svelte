<script lang="ts">
  /** What moved today, biggest first in fixed order. A pending fund is a dash, with its last close beside it. Press a line for the price. */
  import { dayChange, tickerDay, price, pct, type DayPart } from '@fm/data';
  import { symbolNote } from '../../lib/symbol';
  import Delta from '../../ui/Delta.svelte';
  import SignBar from '../../ui/SignBar.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Spark from '../../chart/Spark.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { moveDay } from '../../lib/day';
  import { nav } from '../../lib/nav.svelte';
  import { money, fmtDate, marketWord } from '../../lib/fmt';
  import { acc } from './state.svelte';
  const day = $derived(dayChange(app.s, acc.lens));
  const live = $derived(day.parts.filter((p) => p.value !== null)), wait = $derived(day.parts.filter((p) => p.value === null));
  const sizes = $derived(live.map((p) => Math.abs(p.value!)).sort((a, b) => b - a)), max = $derived(Math.max(1, sizes[0] ?? 1));
  /** A bar beside one twenty times its size says nothing: then the figures do it alone. */
  const bars = $derived(sizes.length > 1 && sizes[1]! > 0 && sizes[0]! / sizes[1]! < 20);
  let open = $state<DayPart | null>(null);
  const tick = $derived(open?.symbol ? tickerDay(app.s, open.symbol) : null);
</script>
<div class="td">
  {#each live as p (p.key)}
    <button class="r" class:bars onclick={() => { open = p; }} disabled={!p.symbol || !tickerDay(app.s, p.symbol)}>
      <span class="n"><span class="t-row">{p.label}</span><span class="t-meta">{p.symbol ? symbolNote(p.symbol) : ''}</span></span>
      {#if bars}<SignBar v={p.value!} {max} />{/if}
      <span class="f"><Delta v={p.value} />{#if p.pct !== null}<span class="t-meta num">{pct(p.pct, 2, 'always')}</span>{/if}</span>
    </button>
  {/each}
  {#if wait.length}{@const p = wait.find((x) => x.symbol && tickerDay(app.s, x.symbol)) ?? wait[0]!}
    <button class="r" onclick={() => { open = p; }} disabled={!p.symbol || !tickerDay(app.s, p.symbol)}><span class="n"><span class="t-row">Not in yet</span><span class="t-meta">{[...new Set(wait.map((x) => x.label))].join(', ')}</span></span><span class="f"><span class="t-row num dash">–</span>{#if p.lastClose}<span class="t-meta num">{fmtDate(p.lastClose.date)} {money(p.lastClose.value, { sign: 'always' })}</span>{/if}</span></button>{/if}
</div>
{#if open && tick}
  <Sheet title="{open.label} {moveDay()}" onclose={() => { open = null; }} width={400}>
    <div class="d">
      <div class="h"><span><span class="t-fig num">{price(tick.price)}</span><Delta v={null} pct={tick.changePct} /></span>{#if tick.session.length > 2}<Spark ys={tick.session.map((q) => q.y)} base={tick.previousClose} w={150} h={54} color={(tick.change ?? 0) >= 0 ? 'var(--up)' : 'var(--down)'} />{/if}</div>
      <dl>
        <div><dt>{open.symbol}</dt><dd>{marketWord(tick)}</dd></div>
        {#if tick.ext}<div><dt>{tick.ext.label}</dt><dd class="num">{price(tick.ext.price)}, {pct(tick.ext.changePct, 2, 'always')}</dd></div>{/if}
        <div><dt>Previous close</dt><dd class="num">{price(tick.previousClose)}</dd></div>
        {#if tick.low !== null}<div><dt>Range</dt><dd class="num">{price(tick.low)} – {price(tick.high)}</dd></div>{/if}
      </dl>
      <a class="go t-row" href={nav.href('investments', open.symbol)} onclick={() => { open = null; }}>Investments<Icon name="chevR" size={17} w={2.2} /></a>
    </div>
  </Sheet>
{/if}
<style>
  .r { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 14px; width: 100%; min-height: 58px; padding: 8px 16px; text-align: left; } .bars { grid-template-columns: minmax(0, 1fr) 120px auto; } .r + .r { border-top: 1px solid var(--line); } .r:disabled { cursor: default; }
  .n { display: grid; min-width: 84px; } .f { display: grid; justify-items: end; gap: 1px; } .dash { color: var(--ink-2); }
  @media (hover: hover) { .r:hover:not(:disabled) { background: var(--sunk); } } .r:focus-visible { outline-offset: -3px; border-radius: 16px; }
  .d { display: grid; gap: 14px; } .h { display: flex; align-items: center; justify-content: space-between; gap: 12px; } .h > span { display: grid; gap: 4px; }
  dl div { display: flex; justify-content: space-between; gap: 16px; min-height: 42px; align-items: center; font-size: .9375rem; } dl div + div { border-top: 1px solid var(--line); } dt { color: var(--ink-2); } dd { margin: 0; font-weight: 600; text-align: right; }
  .go { display: flex; align-items: center; justify-content: center; gap: 3px; min-height: 48px; border-radius: var(--r-m); background: var(--press); }
</style>
