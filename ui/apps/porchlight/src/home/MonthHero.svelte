<script lang="ts">
  import Tri from '../ui/Tri.svelte';
  /** How is this month going: two months as title tabs, spent beside left/over, the chart, and one switch. */
  import { spending } from '@fm/data';
  import MonthChart, { type Mark } from '../chart/MonthChart.svelte';
  import MonthTabs from './MonthTabs.svelte';
  import Seg from '../ui/Seg.svelte';
  import Btn from '../ui/Btn.svelte';
  import Icon from '../glyph/Icon.svelte';
  import Money from '../ui/Money.svelte';
  import { monthMeasure } from '../lib/measures';
  import { size } from '@fm/kit';
  import { app } from '../lib/app.svelte';
  import { month } from '../lib/month.svelte';
  import { count, money, moneyParts, fmtDate, maskName } from '../lib/fmt';
  import State from '../ui/State.svelte';
  import { layout } from '../lib/layout.svelte';
  let { height = 248, bleed = 16, panels = 1, card = false, flush = false, tabs = false, lean = false, tight = false }: { height?: number; bleed?: number; panels?: number; card?: boolean; flush?: boolean; tabs?: boolean; lean?: boolean; /** Shortest screens: status beside the label, controls in the month sheet. */ tight?: boolean } = $props();
  let mark = $state<Mark | null>(null), W = $state(400);
  const table = $derived(month.table);
  const m = $derived(month.value);
  const shown = $derived.by(() => { const all = month.all, n = Math.max(1, panels), i = all.indexOf(m), end = Math.min(all.length, Math.max(i + 1, all.length >= n && i >= all.length - n ? all.length : i + 1)); return all.slice(Math.max(0, end - n), end); });
  const pace = $derived(spending(app.s).pace(mark?.month ?? m, { coreOnly: month.core }));
  const cur = $derived(spending(app.s).month(mark?.month ?? m));
  const running = $derived((mark?.month ?? m) === month.running);
  const empty = $derived(cur?.status === 'empty');
  const usualEnd = $derived(pace.median ? pace.median[pace.days - 1]! : null);
  const spent = $derived(mark ? pace.actual[mark.day - 1] ?? null : pace.value);
  /** Left (or over): against the whole month's usual; while scrubbing, against the usual by that day. */
  const against = $derived(mark ? pace.median?.[mark.day - 1] ?? null : usualEnd);
  const gap = $derived(spent === null || against === null ? null : Math.round((against - spent) * 100) / 100);
  const iso = $derived(mark ? `${mark.month}-${String(mark.day).padStart(2, '0')}` : null);
  const dayRows = $derived(iso ? spending(app.s).rows({ range: iso, sort: 'size' }).filter((r) => !month.core || !r.oneOff) : []);
  const dayOut = $derived(dayRows.reduce((a, r) => a + r.cents, 0) / 100);
  const parts = $derived(moneyParts(spent));
  const gapLabel = $derived(gap === null ? '' : mark ? (gap >= 0 ? 'Under usual' : 'Over usual') : running ? (gap >= 0 ? 'Left of usual' : 'Over usual') : gap >= 0 ? 'Under usual' : 'Over usual');
  const daysLeft = $derived(running ? pace.days - pace.asOfDay + 1 : 0);
  const core = $derived(spending(app.s).compare(m).core);
  const oneOff = $derived(spending(app.s).compare(m).total.oneOff);
</script>
{#snippet view()}<Btn kind="icon" icon={table ? 'line' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { month.table = !month.table; mark = null; }} />{/snippet}
<section class="hero" class:card class:flush aria-label="Spending this month" use:size={(w) => { W = w; }} style="--px:{bleed}px;--cs:{card || flush ? 'var(--surface)' : 'var(--ground)'}">
  {#if tabs}<div class="tabs"><MonthTabs />
    <span class="steps"><Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!month.canPrev} onclick={() => { month.step(-1); mark = null; }} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!month.canNext} onclick={() => { month.step(1); mark = null; }} /></span>
  </div>{/if}
  <div class="figs">
    <div class="f1"><span class="t-meta lb">{#if tight && mark && iso}<span class="num strong">{fmtDate(iso, 'wd')}, {fmtDate(iso)}</span>{#if dayOut}<i></i><span class="num">{money(dayOut)}</span>{/if}{:else}{mark ? 'Spent so far' : 'Spent'}{#if tight}{#if running && !mark}<i></i><span class="num">Day {pace.asOfDay} of {pace.days}</span>{:else if cur?.reason && !mark}<i></i><span class="post"><Icon name="clock" size={15} w={2.2} />{cur.reason}</span>{/if}{/if}{/if}</span><span class="t-hero num" class:none={spent === null}>{#if spent === null}–{:else if mark}{parts.text}{:else}<Money v={spent} m={monthMeasure('spent', m, month.core)} label="Spent" />{/if}</span></div>
    {#if gap !== null}<div class="f2"><span class="t-meta gl">{#if gap < 0}<Tri up w={10} />{/if}{gapLabel}</span><span class="t-fig num" class:over={gap < 0}>{#if mark}{money(Math.abs(gap))}{:else}<Money v={Math.abs(gap)} m={monthMeasure('gap', m, month.core)} label={gapLabel} />{/if}</span></div>{/if}
  </div>
  {#if !tight}<div class="line t-meta" class:lean><div class="txt">
    {#if mark && iso}<span class="num strong">{fmtDate(iso, 'wd')}, {fmtDate(iso)}</span>{#if dayRows.length}<i></i><span class="num">{money(dayOut)}</span><i></i><span class="clip1">{maskName(dayRows[0]!.merchant, dayRows[0]!.person)}{dayRows.length > 1 ? ` +${dayRows.length - 1}` : ''}</span>{:else if iso <= app.today}<i></i><span>Nothing</span>{/if}
    {:else if running}<span class="num">Day {pace.asOfDay} of {pace.days}</span>{#if empty}<i></i><span>Nothing posted yet</span>{:else if gap !== null && gap > 0}<i></i><span class="num">{money(gap / Math.max(1, daysLeft))} a day</span>{/if}
    {:else if cur?.reason}<span class="post"><Icon name="clock" size={15} w={2.2} />{cur.reason}</span>{#if oneOff > 0 && !month.core && !(lean && W < 560)}<i></i><span class="num">{money(oneOff)} in one-offs</span>{/if}
    {:else if oneOff > 0 && !month.core}<span class="num">{money(oneOff)} in one-offs</span>{:else}<span class="num">{cur ? `${count(cur.count)} ${cur.count === 1 ? 'transaction' : 'transactions'}` : ''}</span>{/if}
    </div>{#if lean}<button class="sw1" aria-pressed={month.core} onclick={() => { month.core = !month.core; mark = null; }}><span>Without one-offs</span></button>{@render view()}{/if}
  </div>{/if}
  {#if !shown.length}<div class="nil" style="min-height:{height}px"><State compact icon="transactions" title="No transactions yet" /></div>
  {:else if table}
    <div class="tbl scroll" style="height:{height}px"><table><thead><tr><th>Day</th><th>Spent</th><th>So far</th><th>Usual</th></tr></thead><tbody>
      {#each { length: pace.days } as _, i (i)}{@const a = pace.actual[i]}<tr class:off={a == null}><td class="num">{fmtDate(`${m}-${String(i + 1).padStart(2, '0')}`)}</td><td class="num">{a == null ? '–' : money(Math.round((a - (i ? pace.actual[i - 1] ?? 0 : 0)) * 100) / 100)}</td><td class="num">{a == null ? '–' : money(a)}</td><td class="num">{pace.median ? money(pace.median[i]!) : '–'}</td></tr>{/each}
    </tbody></table></div>
  {:else}<MonthChart months={shown} focus={m} core={month.core} {height} {bleed} bind:mark onfocus={(x) => { month.value = x; mark = null; }} labels={W > 1100 ? 3 : 2} />{/if}
  {#if !lean && !tight}<div class="ctl">
    <Seg label="What counts" value={month.core ? 'core' : 'all'} onchange={(v) => { month.core = v === 'core'; mark = null; }} options={[{ value: 'all', label: 'Everything' }, { value: 'core', label: 'Without one-offs' }]} />
    {@render view()}
  </div>{/if}
</section>
<style>
  .hero { container-type: inline-size; min-width: 0; }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 10px 0 12px; }
  .flush { background: var(--surface); border-radius: 0 0 24px 24px; padding-bottom: 12px; box-shadow: var(--e1); }
  .tabs { display: flex; align-items: center; gap: 16px; padding: 0 calc(var(--px) - 6px) 0 var(--px); min-height: 44px; }
  .steps { margin-left: auto; display: flex; }
  .figs { display: flex; align-items: last baseline; flex-wrap: wrap; justify-content: space-between; gap: 2px 16px; padding: 4px var(--px) 0; }
  .f1, .f2 { display: grid; gap: 3px; } .f2 { text-align: right; justify-items: end; }
  .none { color: var(--ink-3); } .nil { display: grid; }
  .lb { display: flex; align-items: center; gap: 6px; } .lb i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
  .gl { display: inline-flex; align-items: center; gap: 5px; } .gl :global(svg) { color: var(--lamp-mark); } .over { color: var(--lamp-text); }
  .line { display: flex; align-items: center; gap: 6px; min-height: 30px; padding: 5px var(--px) 0; white-space: nowrap; } .txt { display: flex; align-items: center; gap: 7px; flex: 1; min-width: 0; overflow: clip; } :global([data-big]) .line, :global([data-big]) .txt { flex-wrap: wrap; overflow: visible; white-space: normal; } .lean { padding: 0 calc(var(--px) - 8px) 0 var(--px); min-height: 46px; } .line i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); flex: none; } .strong { color: var(--ink); font-weight: 620; } .clip1 { min-width: 0; overflow: hidden; text-overflow: clip; }
  .sw1 { min-height: 44px; display: grid; align-items: center; flex: none; } .sw1 span { padding: 6px 11px; border-radius: 10px; background: var(--press); color: var(--ink); font-weight: 600; transition: background var(--t1), color var(--t1); } .sw1[aria-pressed='true'] span { background: var(--ink); color: var(--ground); } .sw1:active span { scale: .97; }
  .post { display: inline-flex; align-items: center; gap: 5px; color: var(--warn); font-weight: 600; }
  .ctl { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px calc(var(--px) - 6px) 0 var(--px); }
  .tbl { padding: 0 var(--px); } table { width: 100%; border-collapse: collapse; font-size: .875rem; } th { position: sticky; top: 0; background: var(--cs); font-weight: 600; color: var(--ink-2); text-align: right; padding: 8px 0; } th:first-child, td:first-child { text-align: left; } td { text-align: right; padding: 7px 0; border-top: 1px solid var(--line); font-weight: 540; } .off td { color: var(--ink-3); }
  @container (max-width: 340px) { .t-hero { font-size: 2.125rem; } }
  @container (min-width: 600px) { .figs { justify-content: flex-start; gap: 44px; } .f2 { text-align: left; justify-items: start; } }
</style>
