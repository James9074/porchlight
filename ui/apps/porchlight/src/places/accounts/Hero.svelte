<script lang="ts">
  /** Net worth: one lens, one figure, today's move, and the line of the accounts (its own, named figure, because home and cars have no history). */
  import { drawdown, runway, dayChange, historySegments, historySteps, liquidAssets, measure, worthHistory } from '@fm/data';
  import WorthChart, { type Pt, type Step, type Span } from '../../chart/WorthChart.svelte';
  import RunwayChart from '../../chart/RunwayChart.svelte';
  import TableSheet from './TableSheet.svelte';
  import { nav } from '../../lib/nav.svelte';
  import Today from './Today.svelte';
  import Change from './Change.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { reveal } from '../../lib/reveal';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import Delta from '../../ui/Delta.svelte';
  import { app } from '../../lib/app.svelte';
  import { moveDay, moveTitle } from '../../lib/day';
  import { money, fmtDate } from '../../lib/fmt';
  import { acc, LENSES, RANGES, RANGE_NAME, rangeStart } from './state.svelte';
  import './measures';
  let { height = 220, bleed = 16, card = false, lean = false }: { height?: number; bleed?: number; card?: boolean; lean?: boolean } = $props();
  let mark = $state<number | null>(null), table = $state(false), moved = $state(false), what = $state(false);
  const day = $derived(dayChange(app.s, acc.lens));
  const spendable = $derived(acc.lens === 'spendable');
  const all = $derived(worthHistory(app.s));
  const from = $derived(rangeStart(app.s, acc.range));
  const pts = $derived.by((): Pt[] => all.filter((p) => p.date >= from).map((p) => ({ date: p.date, value: p.financial })));
  const steps = $derived.by((): Step[] => { const seen = new Set<string>(); return historySteps(app.s).flatMap((k) => (seen.has(k.date) ? [] : (seen.add(k.date), [{ date: k.date, label: k.label, amount: k.delta }]))); });
  const spans = $derived.by((): Span[] => historySegments(app.s).filter((k) => k.part === 'cash' && k.kind !== 'no-data').map((k) => ({ from: k.from, to: k.to, label: k.label })));
  const cur = $derived(mark === null ? null : pts[mark] ?? null);
  const end = $derived(pts[pts.length - 1]), first = $derived(pts[0]);
  const note = $derived.by(() => { if (!cur) return ''; const st = steps.find((k) => k.date === cur.date); return st?.label ?? spans.find((k) => k.from <= cur.date && k.to >= cur.date)?.label ?? ''; });
  const change = $derived(first && end ? (cur ?? end).value - first.value : 0);
  const per = $derived(cur && first ? `since ${fmtDate(first.date, acc.range === 'all' || acc.range === '1y' ? 'my' : 'md')}` : acc.range === 'all' && first ? `since ${fmtDate(first.date, 'my')}` : RANGE_NAME[acc.range].toLowerCase());
  // Spendable has no history: it is drawn as what it is made of.
  const liq = $derived(liquidAssets(app.s));
  const run = $derived(runway(app.s));
  const grow = $derived.by(() => { if (!spendable) return { low: [], base: [], high: [] }; const d = drawdown(app.s, { spend: run.spend, years: 40 }), g = (k: string) => d.find((c) => c.key === k)?.points.map((p) => p.value) ?? []; return { low: g('low'), base: g('base'), high: g('high') }; });
  const made = $derived([{ key: 'cash', label: 'Brokerage cash', v: liq.brokerageCash, m: 'cash.brokerage' }, { key: 'funds', label: `Funds less ${Math.round(liq.haircutPct)}%`, v: liq.fundsAfterHaircut, m: 'funds.spendable' }, { key: 'chk', label: 'Checking', v: liq.checking, m: 'cash.checking' }]);
</script>
<section class="hero" class:card class:lean aria-label="Net worth" style="--px:{bleed}px;--cs:var(--surface)">
  <div class="top"><Seg label="Net worth" value={acc.lens} options={LENSES} fill onchange={(v) => { acc.lens = v; mark = null; }} /></div>
  <div class="figs">
    <span class="t-hero fig"><Money v={measure(app.s, acc.lens)?.value} m={acc.lens} label="Net worth, {LENSES.find((l) => l.value === acc.lens)!.label}" /></span>
    <button class="d" onclick={() => { if (layout.desk) reveal(moveTitle()); else moved = true; }}><Delta v={day.value} pct={day.pct} suffix={moveDay()} size={lean ? 's' : 'm'} /><span class="sr">. What moved</span></button>
    {#if !spendable}<span class="tb"><Btn kind="icon" icon="table" label="Show table" onclick={() => { table = true; }} /></span>{/if}
  </div>
  {#if spendable}
    <div class="made">
      <div class="bar" role="img" aria-label={made.map((p) => `${p.label} ${money(p.v)}`).join(', ')}>{#each made as p (p.key)}<span class={p.key} style="flex:{Math.max(p.v, liq.total * .006)}"></span>{/each}</div>
      <ul>{#each made as p (p.key)}<li><i class={p.key}></i><span class="t-row">{p.label}</span><span class="t-row v"><Money v={p.v} m={p.m} label={p.label} /></span></li>{/each}</ul>
    </div>
    <a class="cap t-meta" href={nav.href('plan')}><span class="l"><span class="nm">Runway</span><span class="num val">{run.months === null ? '–' : run.months >= 1200 ? '100+ years' : `${run.months.toFixed(1)} months`}</span></span><span class="r"><span class="per num">{run.until ? `to ${fmtDate(run.until, 'my')}, without pay` : ''}</span></span></a>
    <RunwayChart run={{ start: liq.total, months: run.exact ?? Infinity, spend: run.spend, ...grow }} today={app.today} height={Math.max(130, Math.min(height, layout.desk ? 900 : 180) - (layout.desk ? 150 : 0))} {bleed} bind:mark label="Spendable by month" />
  {:else}
    <button class="cap t-meta" onclick={() => { if (layout.desk) reveal('Change'); else what = true; }}>
      <span class="l"><span class="nm">{cur && note ? note : 'Accounts'}</span><span class="num val">{money((cur ?? end)?.value)}</span></span>
      <span class="r"><Delta v={change} size="s" good="none" /><span class="per">{per}</span><span class="sr">. What changed</span></span>
    </button>
    <WorthChart {pts} {height} {bleed} bind:mark {steps} {spans} label="Accounts, {RANGE_NAME[acc.range]}" labels={height > 180 ? 3 : 1} />
    <div class="ctl"><span class="rg"><Seg label="Range" value={acc.range} options={RANGES} fill onchange={(v) => { acc.setRange(v); mark = null; }} /></span></div>
  {/if}
</section>
{#if moved}<Sheet title={moveTitle()} onclose={() => { moved = false; }} width={460}><div class="mv"><Today /></div></Sheet>{/if}
{#if what}<Sheet title="Change, {RANGE_NAME[acc.range].toLowerCase()}" onclose={() => { what = false; }} width={460}><div class="mv"><Change /></div></Sheet>{/if}
{#if table}<TableSheet title="Accounts" head={['Day', 'Accounts', 'Change']} rows={[...pts].reverse().map((p, i, a) => [fmtDate(p.date, 'mdy'), money(p.value), a[i + 1] ? money(p.value - a[i + 1]!.value, { sign: 'always' }) : '–'])} onclose={() => { table = false; }} />{/if}
<style>
  @media (pointer: coarse) { .d { min-height: 44px; margin-block: -10px; } }
  .mv { margin: 0 -16px; } .d { justify-self: start; border-radius: 8px; position: relative; } .d::after { content: ''; position: absolute; inset: 50% -8px; height: 44px; translate: 0 -50%; } @media (hover: hover) { .d:hover { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 4px; } }
  .hero { container-type: inline-size; min-width: 0; padding-bottom: 10px; background: var(--surface); }
  .card { border-radius: var(--r-l); box-shadow: var(--e1); padding: 14px 0 12px; }
  .top { padding: 4px var(--px) 8px; }
  .figs { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px 8px; padding: 4px calc(var(--px) - 8px) 8px var(--px); } .fig, .d { grid-column: 1; } .fig { white-space: nowrap; } .tb { grid-column: 2; grid-row: 1; }
  .cap { display: flex; width: 100%; align-items: baseline; justify-content: space-between; gap: 0 14px; flex-wrap: wrap; padding: 4px var(--px) 4px; min-height: 44px; align-content: center; border-radius: 12px; } .cap:focus-visible { outline-offset: -3px; } @media (pointer: fine) { .cap { min-height: 30px; } } @media (hover: hover) { .cap:hover .per { color: var(--ink); } .cap:hover { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 4px; } } .cap .l, .cap .r { display: inline-flex; align-items: baseline; gap: 7px; flex-wrap: wrap; } .val { color: var(--ink); font-weight: 640; }
  .ctl { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px; padding: 8px var(--px) 0; } .rg { flex: 1 1 226px; min-width: 0; } .rg :global(.seg button) { padding: 0 4px; }
  .made { padding: 14px var(--px) 4px; display: grid; gap: 14px; align-content: start; } .bar { display: flex; gap: 2px; height: 44px; border-radius: 14px; overflow: clip; } .bar span { min-width: 6px; } .cash { background: var(--lamp-mark); } .funds { background: color-mix(in srgb, var(--lamp-mark) 52%, var(--surface)); } .chk { background: var(--band-2); }
  li { display: flex; align-items: center; gap: 10px; min-height: 48px; } li + li { border-top: 1px solid var(--line); } li i { width: 12px; height: 12px; border-radius: 4px; } .v { margin-left: auto; }
  :global([data-big]) .hero .fig { font-size: 1.625rem; } .lean .fig { font-size: 2.25rem; } .lean .top { padding-top: 0; padding-bottom: 4px; } .lean .figs { padding-bottom: 2px; }
  @container (min-width: 620px) { .figs { display: flex; align-items: baseline; gap: 4px 18px; } .tb { margin-left: auto; align-self: center; } .top { max-width: 380px; } .rg { flex: 0 1 320px; } .figs { padding-top: 8px; } .cap { justify-content: flex-end; gap: 0 20px; } }
  @container (max-width: 380px) { .lean .fig { font-size: 2rem; } }
</style>
