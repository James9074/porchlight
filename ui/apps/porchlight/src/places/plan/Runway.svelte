<script lang="ts">
  /** How long liquid money lasts. The figure is the API's, with its lookback beside it; a what-if spend stands next to it, never in its place. */
  import { runway, spendForRunway } from '@fm/data';
  import { drawdown } from '@fm/data';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { size } from '@fm/kit';
  import RunwayChart, { type Run } from '../../chart/RunwayChart.svelte';
  import FillTable from '../../ui/FillTable.svelte';
  import { hypo } from '../../lib/hypo.svelte';
  import Slider from '../../ui/Slider.svelte';
  import TableSheet from '../accounts/TableSheet.svelte';
  import { app } from '../../lib/app.svelte';
  import { explain } from '../../lib/explain.svelte';
  import { axis, fmtDate, money, roundDown, roundUp } from '../../lib/fmt';
  let { height = 190, bleed = 16 }: { height?: number; bleed?: number } = $props();
  let look = $state<'1' | '3' | '6' | '12'>('6'), spend = $state<number | null>(null), mark = $state<number | null>(null), table = $state(false);
  const real = $derived(runway(app.s, { lookback: Number(look) }));
  const what = $derived(spend === null ? null : runway(app.s, { lookback: Number(look), spend }));
  const use = $derived(what ?? real);
  /** The spending it starts from stands well inside the track, whatever it is, and so does what lasts for decades. */
  const last = $derived([10, 20, 30].map((y) => ({ y, spend: spendForRunway(app.s, y * 12) })).filter((k) => k.spend !== null));
  const avg = $derived(real.average > 0 ? real.average : 4000), LO = $derived(roundDown(Math.max(avg / 20, Math.min(avg / 3, ...last.map((k) => k.spend!))))), HI = $derived(roundUp(avg * 5)), unit = $derived(HI > 50_000 ? 250 : 50);
  const short = (v: number) => axis(v);
  const toPos = (v: number) => Math.max(0, Math.min(1, Math.log(v / LO) / Math.log(HI / LO))), fromPos = (p: number) => Math.round((LO * Math.pow(HI / LO, p)) / unit) * unit;
  const y0 = $derived(Number(app.today.slice(0, 4)));
  const grow = $derived.by(() => { const d = drawdown(app.s, { spend: use.spend, years: 40 }), g = (k: string) => d.find((c) => c.key === k)?.points.map((p) => p.value) ?? []; return { low: g('low'), base: g('base'), high: g('high') }; });
  const run = $derived<Run>({ start: use.liquid.total, months: use.exact ?? Infinity, spend: use.spend, ...grow, now: what ? { start: real.liquid.total, months: real.exact ?? 480 } : null });
  $effect(() => { hypo.set('spend', spend === null ? null : `${money(spend)} a month`); return () => hypo.set('spend', null); });
  let W = $state(340);
  /** The engine's start counts funds whole; the headline does not. */
  const lift = $derived((grow.base[0] ?? use.liquid.total) - use.liquid.total);
  const years = $derived(Array.from({ length: 12 }, (_, i) => i).filter((y) => use.liquid.total - use.spend * 12 * y > 0 || (grow.high[y] ?? 0) > 0).map((y) => [String(y0 + y), money(Math.max(0, use.liquid.total - use.spend * 12 * y)), '≈' + money(Math.max(0, (grow.base[y] ?? 0) - lift))]).map((r, i) => (i ? r : [r[0]!, r[1]!, r[1]!])));
  /** Never a cliff: what the chart leaves of a tall column goes to the years. */
  const ch = $derived(height - Math.round(W / 1.5) >= 120 ? Math.max(Math.round(W / 1.5), height - 38 * (years.length + 1) - 4) : height);
  const yrs = (m: number | null) => (m === null ? '–' : m >= 1200 ? '100+ years' : `${m.toFixed(1)} months`);
</script>
<div class="rw" style="--px:{bleed}px;--cs:var(--surface)">
  <div class="figs">
    {#if what}<div class="f"><span class="t-meta k"><span class="wi">What if</span><span class="num">{money(spend)} a month</span></span><span class="fig num">{yrs(what.months)}</span><span class="t-meta num">{what.until ? `to ${fmtDate(what.until, 'my')}` : ''}</span></div>
      <div class="f r"><span class="t-meta num">Now, {money(real.average)}</span><button class="fig num x" data-explain="runway.{look}" onclick={(e) => explain.open(`runway.${look}`, e.currentTarget)}>{yrs(real.months)}</button><span class="t-meta num">{real.until ? `to ${fmtDate(real.until, 'my')}` : ''}</span></div>
    {:else}<div class="f"><span class="t-meta">Runway</span><button class="fig big num x" data-explain="runway.{look}" onclick={(e) => explain.open(`runway.${look}`, e.currentTarget)}>{yrs(real.months)}</button><span class="t-meta num">{real.until ? `to ${fmtDate(real.until, 'my')}, without pay` : ''}</span></div>
      <div class="f r"><span class="t-meta">Spending a month</span><span class="fig2"><Money v={real.average} m="burn.{look}" label="Spending a month" /></span><span class="t-meta num">{look} {look === '1' ? 'month' : 'months'}</span></div>{/if}
  </div>
  <div class="ctl"><Seg label="Spending over" fill value={look} options={[{ value: '1', label: '1 mo', sr: 'Last month' }, { value: '3', label: '3 mo', sr: '3 months' }, { value: '6', label: '6 mo', sr: '6 months' }, { value: '12', label: '12 mo', sr: '12 months' }]} onchange={(v) => { look = v; spend = null; }} /><Btn kind="icon" icon="table" label="Show table" onclick={() => { table = true; }} /></div>
  <p class="t-meta cp">Liquid money</p>
  <div use:size={(w) => { W = w; }}><RunwayChart {run} today={app.today} height={ch} {bleed} bind:mark label="Liquid money by month" /></div>
  {#if height - ch >= 120}<FillTable head={[fmtDate(app.today, 'mlong'), 'Left', 'With growth']} rows={years} height={height - ch} label="Liquid money by year" />{/if}
  <div class="wif"><div class="wr"><span class="wl"><span class="t-meta">{#if what}<span class="wi">What if</span>{:else}{look === '1' ? 'Last month' : `${look}-month average`}{/if}</span><span class="t-row num">Spend {money(use.spend)} a month</span></span><button class="back" class:off={!what} disabled={!what} onclick={() => { spend = null; }}><Icon name="undo" size={17} w={2.2} />Now</button></div>
    <Slider pos={toPos(use.spend)} home={toPos(real.average)} label="Spending a month" text={money(use.spend)} ends={[short(LO), short(HI)]} onhome={() => { spend = null; }} onpos={(p) => { const v = fromPos(p); spend = Math.abs(v - real.average) < avg * .02 ? null : v; }} />
    <div class="lst" role="group" aria-label="Make it last"><span class="t-meta">Make it last</span>{#each last as k (k.y)}<button class:on={spend !== null && Math.abs(spend - k.spend!) < 1} aria-pressed={spend !== null && Math.abs(spend - k.spend!) < 1} onclick={() => { spend = Math.round(k.spend!); }}>{k.y} yr</button>{/each}</div></div>
  <dl><div><dt>Liquid</dt><dd><Money v={real.liquid.total} m="spendable" label="Liquid" /></dd></div></dl>
</div>
{#if table}<TableSheet title="Liquid money" head={['Year', 'Left', 'Low', 'Base', 'High']} width={560} rows={Array.from({ length: Math.min(40, Math.ceil(Math.max(run.months === Infinity ? 480 : run.months, 24) / 12) + 3) }, (_, y) => [String(y0 + y), money(Math.max(0, use.liquid.total - use.spend * 12 * y)), ...[grow.low, grow.base, grow.high].map((c) => (y ? '≈' : '') + money(Math.max(0, (c[y] ?? 0) - lift)))])} onclose={() => { table = false; }} />{/if}
<style>
  .rw { padding: 16px 0 6px; container-type: inline-size; } .figs { display: grid; grid-template-columns: 1fr auto; grid-template-rows: 1.375rem minmax(2.25rem, auto) 1.25rem; gap: 4px 16px; padding: 0 var(--px) 10px; } .f { display: grid; grid-row: span 3; grid-template-rows: subgrid; align-items: baseline; justify-items: start; row-gap: 4px; } .r { justify-items: end; text-align: right; }
  .fig { font-size: clamp(1.5rem, 1.1rem + 1.8cqi, 2.125rem); font-weight: 660; letter-spacing: -.026em; line-height: 1.08; } .big { font-size: clamp(1.875rem, 1.3rem + 2.4cqi, 2.75rem); } .fig2 { font-size: 1.375rem; font-weight: 650; letter-spacing: -.02em; line-height: 1.1; } .x { position: relative; border-radius: 8px; } .x::after { content: ''; position: absolute; inset: 50% -6px; height: 44px; translate: 0 -50%; }
  :global([data-big]) .wr { flex-wrap: wrap; } :global([data-big]) .figs { grid-template-columns: minmax(0, 1fr); } :global([data-big]) .f { grid-row: auto; grid-template-rows: none; justify-items: start; text-align: left; }
  .k { display: inline-flex; gap: 7px; color: var(--ink); font-weight: 600; align-items: center; } .wi { padding: 1px 8px; border-radius: 8px; background: var(--lamp); color: var(--on-lamp); font-weight: 660; }
  .ctl { display: flex; gap: 8px; justify-content: space-between; padding: 0 calc(var(--px) - 8px) 8px var(--px); } .ctl :global(.seg) { flex: 0 1 320px; } .ctl :global(.seg button) { padding: 0 4px; }
  .cp { padding: 4px var(--px) 2px; }
  .wif { margin: 10px var(--px) 0; padding-top: 8px; border-top: 1px solid var(--line); } .wr { display: flex; align-items: center; gap: 12px; height: 3.25rem; } .wl { display: grid; gap: 2px; align-content: center; } .wl .t-meta { min-height: 1.35rem; display: flex; align-items: center; } .off { visibility: hidden; } .lst { display: flex; align-items: center; gap: 8px; padding: 6px 0 8px; } .lst .t-meta { margin-right: auto; } .lst button { min-height: 44px; min-width: 52px; padding: 0 13px; border-radius: 12px; background: var(--press); font-weight: 600; font-size: .875rem; text-align: center; } .lst .on { background: var(--ink); color: var(--ground); } @media (pointer: fine) { .lst button { min-height: 34px; } }
  .back { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 14px; border-radius: 12px; background: var(--lamp-tint); color: var(--lamp-text); font-weight: 660; font-size: .875rem; } @media (pointer: fine) { .back { min-height: 36px; } }
  dl { margin: 6px var(--px) 0; border-top: 1px solid var(--line); } dl div { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; min-height: 46px; gap: 2px 14px; } dt { color: var(--ink-2); font-weight: 520; font-size: .9375rem; } dd { margin: 0 0 0 auto; font-weight: 620; font-size: .9375rem; }
  @media (pointer: coarse) { .x { min-height: 44px; margin-block: -6px; } }
</style>
