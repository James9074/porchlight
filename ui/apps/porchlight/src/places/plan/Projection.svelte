<script lang="ts">
  /** Investments over years at three fixed rates. The part of the start that does not grow is printed. */
  import { K, monthlyDrift, projectionView, pct } from '@fm/data';
  import Sk from '../../ui/Sk.svelte';
  import State from '../../ui/State.svelte';
  import Fan from '../../chart/Fan.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Slider from '../../ui/Slider.svelte';
  import TableSheet from '../accounts/TableSheet.svelte';
  import { app } from '../../lib/app.svelte';
  import Money from '../../ui/Money.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import FillTable from '../../ui/FillTable.svelte';
  import { size } from '@fm/kit';
  import { hypo } from '../../lib/hypo.svelte';
  import { fmtDate, money, roundUp } from '../../lib/fmt';
  let { height = 250, bleed = 16 }: { height?: number; bleed?: number } = $props();
  let years = $state<'10' | '20' | '30'>('20');
  /** What goes in now: 401(k) contributions, the 12-month average. */
  const drift = $derived(monthlyDrift(app.s)), now = $derived(Math.round(drift.income.retirement / 50) * 50);
  let pick = $state<number | null>(null), into = $state<'equity' | 'bond' | 'cash'>('equity'), mark = $state<number | null>(null), table = $state(false), out = $state(false), W = $state(340);
  const monthly = $derived(pick ?? now);
  $effect(() => { hypo.set('add', pick === null ? null : `${pick < 0 ? 'drawing' : 'adding'} ${money(Math.abs(pick))} a month`); return () => hypo.set('add', null); });
  const v = $derived(projectionView(app.s, { years: Number(years), monthly, allocation: { [into]: 1 } }));
  const curves = $derived((v?.scenarios ?? []).map((s) => ({ key: s.key, label: `${s.key === 'low' ? 'Low' : s.key === 'high' ? 'High' : 'Base'} ${pct(s.equityReturn * 100, 0)}`, points: s.points })));
  const base = $derived(v?.scenarios.find((s) => s.key === 'base'));
  const y0 = $derived(Number(app.today.slice(0, 4))); const at = $derived(mark ?? Number(years));
  const here = $derived(base?.points.find((p) => p.year === at));
  const ch = $derived(height - Math.round(W / 1.5) >= 120 ? Math.max(Math.round(W / 1.5), height - 38 * (Number(years) + 2)) : height);
  /** What goes in now stands inside the track, which runs from drawing a month's spending to several times as much. */
  const LO = $derived(-roundUp(Math.max(1000, Math.abs(drift.spending)))), HI = $derived(roundUp(Math.max(1000, now * 4))), unit = $derived(HI - LO > 50_000 ? 250 : 50);
  const edge = (v: number) => money(v, { compact: true, sign: 'always' });
</script>
{#if v && base}
  <div class="pj" style="--px:{bleed}px;--cs:var(--surface)">
    <div class="figs"><div class="f"><span class="t-meta num">{y0 + at}, base</span><span class="fig"><Money v={here?.value} estimate /></span></div><div class="f r"><span class="t-meta num">Start, {fmtDate(v.caveats.pricesAsOf)}</span><span class="st num">{money(v.start)}</span></div></div>
    <div use:size={(w) => { W = w; }}><Fan {curves} height={ch} {bleed} bind:mark startYear={y0} label="Projection by year" /></div>
    {#if height - ch >= 120}<FillTable head={['Year', ...curves.map((c) => c.label)]} rows={base.points.map((p, i) => [String(y0 + p.year), ...v.scenarios.map((s) => '≈' + money(s.points[i]!.value))])} height={height - ch} label="Projection by year" />{/if}
    <div class="ctl"><Seg label="Years" value={years} options={[{ value: '10', label: '10 yr' }, { value: '20', label: '20 yr' }, { value: '30', label: '30 yr' }]} onchange={(x) => { years = x; mark = null; }} /><Btn kind="icon" icon="table" label="Show table" onclick={() => { table = true; }} /></div>
    <div class="in"><div class="wr"><span class="wl"><span class="t-meta">{#if pick !== null}<span class="wi">What if</span>{:else}401(k), 12-month average{/if}</span><span class="t-row num">{monthly < 0 ? 'Draw' : 'Add'} {money(Math.abs(monthly))} a month</span></span><button class="back" class:off={pick === null} disabled={pick === null} onclick={() => { pick = null; }}><Icon name="undo" size={17} w={2.2} />Now</button></div>
      <Slider pos={(monthly - LO) / (HI - LO)} home={(now - LO) / (HI - LO)} ends={[edge(LO), edge(HI)]} ticks={[{ at: -LO / (HI - LO), label: '$0', run: () => { pick = 0; } }]} onhome={() => { pick = null; }} label="Added each month" text="{monthly < 0 ? 'Draw' : 'Add'} {money(Math.abs(monthly))}" step={.005} onpos={(p) => { const k = Math.round((LO + p * (HI - LO)) / unit) * unit; pick = Math.abs(k - now) < (HI - LO) / 100 ? null : k; }} />
      <div class="it"><span class="t-meta">Invested in</span><Seg label="Invested in" size="s" fill value={into} options={[{ value: 'equity', label: 'Stocks' }, { value: 'bond', label: 'Bonds' }, { value: 'cash', label: 'Cash' }]} onchange={(x) => { into = x; }} /></div></div>
    <dl>{#if v.caveats.flatShare >= .005}<div><dt>No growth</dt><dd class="num">{pct(v.caveats.flatShare * 100, 0)}</dd></div>{/if}<div><dt>Added</dt><dd class="num">{money(here?.contributed)}</dd></div><div><dt>Growth</dt><dd><Money v={here?.growth} estimate /></dd></div><div><dt>Not included</dt><dd><button class="ni num" onclick={() => { out = true; }}>Property {money(v.caveats.excludes.property)}<Icon name="chevR" size={16} w={2.2} /></button></dd></div></dl>
  </div>
  {#if out}<Sheet title="Not included" onclose={() => { out = false; }} width={380}><dl class="nl"><div><dt>Property</dt><dd><Money v={v.caveats.excludes.property} /></dd></div><div><dt>Checking</dt><dd><Money v={v.caveats.excludes.checking} /></dd></div><div><dt>Cards</dt><dd><Money v={-v.caveats.excludes.cards} /></dd></div></dl></Sheet>{/if}
  {#if table}<TableSheet title="Projection" head={['Year', ...curves.map((c) => c.label)]} rows={base.points.map((p, i) => [String(y0 + p.year), ...v.scenarios.map((s) => '≈' + money(s.points[i]!.value))])} onclose={() => { table = false; }} />{/if}
{:else if app.waiting(K.projection)}<div class="ws" role="status" aria-label="Loading"><Sk w="52%" h={30} /><Sk h={height} r={14} /><Sk h={44} r={12} /></div>
{:else}<State compact icon="line" title="Could not load" action="Try again" busy={app.refreshing} onclick={app.refresh} />{/if}
<style>
  .ws { display: grid; gap: 18px; padding: 18px 16px; }
  .pj { padding: 16px 0 6px; container-type: inline-size; } .figs { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 14px; padding: 0 var(--px) 10px; align-items: last baseline; } .f { display: grid; gap: 4px; } .r { justify-items: end; } .fig { font-size: clamp(1.5rem, .85rem + 3cqi, 2.75rem); font-weight: 660; letter-spacing: -.026em; line-height: 1.08; }
  .st { font-size: clamp(1.125rem, .8rem + 1.5cqi, 1.625rem); font-weight: 650; letter-spacing: -.02em; line-height: 1.1; }
  .ctl { display: flex; justify-content: space-between; padding: 8px calc(var(--px) - 8px) 0 var(--px); } .in { margin: 10px var(--px) 0; padding: 4px 0 12px; border-top: 1px solid var(--line); } .wr { display: flex; align-items: center; gap: 10px; height: 3.25rem; } .wl { display: grid; gap: 2px; align-content: center; } .wl .t-meta { min-height: 1.35rem; display: flex; align-items: center; } .off { visibility: hidden; } .wi { padding: 1px 8px; border-radius: 8px; background: var(--lamp); color: var(--on-lamp); font-weight: 660; font-size: .8125rem; } .back { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px; border-radius: 12px; background: var(--lamp-tint); color: var(--lamp-text); font-weight: 660; font-size: .875rem; } @media (pointer: fine) { .back { min-height: 36px; } } .ni { display: inline-flex; align-items: center; gap: 2px; min-height: 44px; } .ni :global(svg) { color: var(--ink-3); } .nl { margin: 0; border: 0; } .it { display: grid; gap: 6px; padding-top: 8px; } .it :global(.seg button) { padding: 0 4px; }
  dl { margin: 0 var(--px); border-top: 1px solid var(--line); } dl div { display: flex; justify-content: space-between; align-items: center; min-height: 46px; gap: 2px 14px; flex-wrap: wrap; } dl div + div { border-top: 1px solid var(--line); } dt { color: var(--ink-2); font-weight: 520; font-size: .9375rem; } dd { margin: 0 0 0 auto; font-weight: 620; font-size: .9375rem; }
</style>
