<script lang="ts">
  /** One account: its balance, its own line, its own start date. */
  import type { AccountHistory } from '@fm/data';
  import WorthChart from '../../chart/WorthChart.svelte';
  import TableSheet from './TableSheet.svelte';
  import { size } from '@fm/kit';
  import FillTable from '../../ui/FillTable.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import Delta from '../../ui/Delta.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { moveDay } from '../../lib/day';
  import { fmtDate, money } from '../../lib/fmt';
  import { acc, RANGES, RANGE_NAME, rangeStart } from './state.svelte';
  let { label, value, m, day = null, pending = false, owed = false, asOf, stale, h, height = 190, bleed = 16, cents = true, est = false }: { label: string; value: number; m?: string; day?: number | null; pending?: boolean; owed?: boolean; asOf: string | null; stale: boolean; h: AccountHistory | null; height?: number; bleed?: number; cents?: boolean; est?: boolean } = $props();
  let mark = $state<number | null>(null), table = $state(false);
  const sign = $derived(owed ? -1 : 1);
  const from = $derived(rangeStart(app.s, acc.range));
  const pts = $derived((h?.points ?? []).filter((p) => p.date >= from).map((p) => ({ date: p.date, value: p.value * sign })));
  const cur = $derived(mark === null ? null : pts[mark] ?? null), first = $derived(pts[0]), end = $derived(pts[pts.length - 1]);
  const spans = $derived((h?.segments ?? []).map((s) => ({ from: s.from, to: s.to, label: s.label })));
  const span = $derived(cur ? spans.find((s) => s.from <= cur.date && s.to >= cur.date) : null);
  let W = $state(340);
  /** Wider than it is tall; a tall column gives the rest to the months. */
  const months = $derived.by(() => { const m = new Map<string, number>(); for (const p of pts) m.set(p.date.slice(0, 7), p.value); const a = [...m].reverse(); return a.map(([k, v], i) => [fmtDate(k + '-01', 'my'), money(v), a[i + 1] ? money(v - a[i + 1]![1], { sign: 'always' }) : '–']); });
  const ch = $derived(height - Math.round(W / 1.7) >= 120 ? Math.max(Math.round(W / 1.7), height - 38 * (months.length + 1) - 4) : height);
  const short = $derived(!!first && first.date > from && from !== '0000');
</script>
<section class="bl" style="--px:{bleed}px;--cs:var(--surface)" aria-label={label}>
  <div class="top"><div class="f"><span class="t-meta">{cur ? fmtDate(cur.date, 'mdy') : label}</span><span class="t-hero fig">{#if cur}<span class="num">{money(cur.value)}</span>{:else}<Money v={value * sign} {m} {cents} estimate={est} label={label} />{/if}</span>
      <span class="sub">{#if cur}<span class="t-meta">{span?.label ?? (h?.cadence === 'week' ? 'Weekly' : '')}</span>{:else if day !== null && day !== 0}<Delta v={day} suffix={moveDay()} size="s" />{:else if pending}<span class="t-meta">No price yet today</span>{:else if stale}<span class="t-meta old"><Icon name="clock" size={15} w={2.2} />{asOf ? `As of ${fmtDate(asOf, 'mdy')}` : 'No date'}</span>{:else if asOf}<span class="t-meta num">As of {fmtDate(asOf)}</span>{/if}</span></div>
    {#if pts.length > 1}<Btn kind="icon" icon="table" label="Show table" onclick={() => { table = true; }} />{/if}</div>
  {#if pts.length > 1}
    {#if first && end}{@const ch0 = (cur ?? end).value - first.value}<dl class="mv"><div><dt>{cur ? `Since ${fmtDate(first.date)}` : short ? `Since ${fmtDate(first.date, 'my')}` : RANGE_NAME[acc.range]}</dt><dd class="num">{money(ch0, { sign: 'always' })}</dd></div></dl>{/if}
    <div use:size={(w) => { W = w; }}><WorthChart {pts} height={ch} {bleed} bind:mark {spans} label="{label}, {RANGE_NAME[acc.range]}" labels={1} color="var(--lamp-mark)" /></div>
    {#if height - ch >= 120}<FillTable head={['Month', owed ? 'Owed' : 'Balance', 'Change']} rows={months} height={height - ch} label="{label} by month" />{/if}
    <div class="ctl"><span class="rg"><Seg label="Range" value={acc.range} options={RANGES} fill onchange={(v) => { acc.setRange(v); mark = null; }} /></span></div>
  {/if}
</section>
{#if table}<TableSheet title={label} head={['Day', owed ? 'Owed' : 'Balance', 'Change']} rows={[...pts].reverse().map((p, i, a) => [fmtDate(p.date, 'mdy'), money(p.value, { cents: true }), a[i + 1] ? money(p.value - a[i + 1]!.value, { sign: 'always', cents: true }) : '–'])} onclose={() => { table = false; }} />{/if}
<style>
  .bl { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 14px 0 12px; min-width: 0; container-type: inline-size; }
  .top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; padding: 0 calc(var(--px) - 8px) 0 var(--px); } .f { display: grid; gap: 4px; } .fig { font-size: clamp(1.875rem, 1.3rem + 2.6cqi, 2.875rem); } .sub { min-height: 22px; display: flex; align-items: center; } .old { display: inline-flex; gap: 5px; align-items: center; color: var(--warn); font-weight: 600; }
  .ctl { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: 6px 14px; padding: 8px var(--px) 0; } .rg { flex: 1 1 240px; max-width: 320px; } .rg :global(.seg button) { padding: 0 4px; } .mv { display: flex; flex-wrap: wrap; gap: 4px 22px; padding: 8px var(--px) 4px; } .mv div { display: grid; gap: 1px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: .9375rem; font-weight: 620; }
</style>
