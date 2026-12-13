<script lang="ts">
  /** One holding: its price with the ranges it has, what is held where, and the gain where the cost is known. */
  import { historyKey, tickerKey, holdingsBySymbol, tickerSeries, tickerDay, price as px, pct, shares, idleCash, clockET, etDay } from '@fm/data';
  import PriceChart from '../../chart/PriceChart.svelte';
  import TableSheet from './TableSheet.svelte';
  import { size } from '@fm/kit';
  import FillTable from '../../ui/FillTable.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Delta from '../../ui/Delta.svelte';
  import Money from '../../ui/Money.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { extWord, moveTitle } from '../../lib/day';
  import Sk from '../../ui/Sk.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { fmtDate, money, marketWord } from '../../lib/fmt';
  import { symbolTag } from '../../lib/symbol';
  let { symbol, height = 200, bleed = 16, flush = false }: { symbol: string; height?: number; bleed?: number; flush?: boolean } = $props();
  const h = $derived(holdingsBySymbol(app.s).find((x) => x.symbol === symbol));
  const series = $derived(tickerSeries(app.s, symbol)), day = $derived(tickerDay(app.s, symbol));
  let range = $state<string>('7d'), mark = $state<number | null>(null), table = $state(false);
  const ser = $derived(series.find((s) => s.range === range) ?? series[0]);
  let W = $state(340);
  const closes = $derived.by(() => { const from = series.find((s) => s.range === '30d')?.points[0], a = (series.find((s) => s.daily) ?? series.at(-1))?.points.map((p) => [etDay(p.t), p.y] as const).reverse() ?? []; return a.filter(([d]) => !from || d >= etDay(from.t)).map(([d, v], i) => [fmtDate(d, d.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'mdy'), px(v), a[i + 1] ? pct((v / a[i + 1]![1] - 1) * 100, 2, 'always') : '–']); });
  /** Never taller than it is wide: the rest is the closes. */
  const ch = $derived(height - Math.round(W / 1.5) >= 120 ? Math.max(Math.round(W / 1.5), height - 38 * (closes.length + 1) - 4) : height);
  const cur = $derived(mark === null ? null : ser?.points[mark] ?? null);
  const ready = $derived(h?.unitWord === 'dollars' || !app.waiting(historyKey(symbol, '7d')) || !app.got(tickerKey(symbol)));
  const tag = $derived(symbolTag(symbol));
  const cash = $derived.by(() => { const c = h?.unitWord === 'dollars' ? idleCash(app.s) : null; return c?.symbol === symbol ? c : null; });
</script>
{#if h}
  <section class="as" class:flush style="--px:{bleed}px;--cs:var(--surface)" aria-label={h.label}>
    {#if !flush}<header><span class="t-sec">{h.full}</span><span class="t-meta">{tag}{#if day?.state && !day.pending}<i></i>{marketWord(day)}{/if}{#if day?.ext}<i></i><span class="num">{extWord(day.ext)}</span>{/if}</span></header>{/if}
    {#if !ready}<div style="padding:8px {bleed}px"><Sk w={120} h={28} /><div style="height:12px"></div><Sk h={height} r={14} /></div>
    {:else if ser}
      <div class="pr"><span class="t-fig num">{px(cur?.y ?? day?.price ?? h.price)}</span><Delta v={null} pct={cur ? (cur.y / ser.baseline - 1) * 100 : ser.changePct} suffix={ser.baselineLabel} size="s" /><span class="tb"><Btn kind="icon" icon="table" label="Show table" onclick={() => { table = true; }} /></span></div>
      <div use:size={(w) => { W = w; }}><PriceChart points={ser.points} line={ser.line} baseline={ser.baseline} height={ch} {bleed} daily={ser.daily && ser.points.length < 40} bind:mark label="{h.label} price, {ser.label}" /></div>
      <div class="ctl"><Seg label="Range" fill value={ser.range} options={series.map((s) => ({ value: s.range, label: s.range === '1d' ? 'Day' : s.range === '7d' ? '7D' : s.range === '30d' ? '30D' : '6M', sr: s.label }))} onchange={(v) => { range = v; mark = null; }} /></div>
    {:else if cash}
      <div class="pr"><span class="t-fig num">{pct(cash.yieldPct, 2)}</span><span class="t-meta">{cash.name}</span></div>
    {/if}
    <dl>
      <div><dt>Value</dt><dd class="num">{money(h.value, { cents: true })}</dd></div>
      {#if h.unitWord !== 'dollars'}<div><dt>Shares</dt><dd class="num">{app.hidden ? '•••' : shares(h.units)}</dd></div>{/if}
      <div><dt>{moveTitle()}</dt><dd>{#if h.day === null}<span class="num">–</span>{#if h.asOf}<span class="t-meta"> {h.pending ? 'Last close' : 'As of'} {fmtDate(h.asOf)}</span>{/if}{:else if h.unitWord === 'dollars'}<span>–</span>{:else}<Delta v={h.day} pct={h.dayPct} />{/if}</dd></div>
      {#if cash}<div><dt>A month</dt><dd><Money v={cash.perMonth} m="cash.incomeMonth" label="Interest a month" /></dd></div>{/if}
      {#if h.unitWord !== 'dollars'}<div><dt>Gain</dt><dd>{#if h.gain === null}–{:else}<Delta v={h.gain} pct={h.gainPct} />{/if}</dd></div>{/if}
    </dl>
    {#if h.places.length}<ul>{#each h.places as p (p.key)}<li><a href={nav.href('account', p.accountKey)}><span class="t-row">{p.account.full}</span>{#if !p.cash}<span class="t-meta num">{app.hidden ? '•••' : shares(p.units)}{#if p.gain !== null}<i></i>{#if p.costDerived}<span class="ap">≈</span>{/if}{money(p.gain, { sign: 'always' })}{/if}</span>{/if}<span class="t-row num v">{money(p.value, { cents: true })}</span><Icon name="chevR" size={16} w={2.2} /></a></li>{/each}</ul>{/if}
    {#if ser && height - ch >= 120}<FillTable head={['Close', 'Price', 'Change']} rows={closes} height={height - ch} label="{h.label} closes" />{/if}
  </section>
  {#if table && ser}<TableSheet title="{h.label}, {ser.label}" head={['Time', 'Price', 'Change']} rows={[...ser.points].reverse().map((p) => [ser.daily ? fmtDate(etDay(p.t), 'mdy') : `${fmtDate(etDay(p.t))}, ${clockET(p.t)}`, px(p.y), pct((p.y / ser.baseline - 1) * 100, 2, 'always')])} onclose={() => { table = false; }} />{/if}
{/if}
<style>
  i { display: inline-block; width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); margin: 0 7px; vertical-align: middle; }
  .as { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px 0 6px; min-width: 0; overflow: clip; } .flush { border-radius: 0; box-shadow: none; padding-top: 10px; background: none; --cs: var(--surface); }
  header { display: grid; gap: 2px; padding: 0 var(--px) 10px; } .pr { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; padding: 0 calc(var(--px) - 8px) 2px var(--px); } .tb { margin-left: auto; align-self: center; } .ctl { padding: 8px var(--px) 8px; max-width: calc(330px + 2 * var(--px)); } .ctl :global(.seg button) { padding: 0 4px; }
  dl { padding: 4px var(--px); } dl div { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 2px 14px; min-height: 46px; } dl div + div { border-top: 1px solid var(--line); } dt { color: var(--ink-2); font-weight: 520; font-size: .9375rem; } dd { margin: 0 0 0 auto; font-weight: 620; font-size: .9375rem; text-align: right; }
  ul { border-top: 1px solid var(--line); } li a { display: flex; align-items: center; flex-wrap: wrap; gap: 2px 10px; min-height: 54px; padding: 8px var(--px); } li + li { border-top: 1px solid var(--line); } .v { margin-left: auto; } li :global(svg) { color: var(--ink-3); } @media (hover: hover) { li a:hover { background: var(--sunk); } }
</style>
