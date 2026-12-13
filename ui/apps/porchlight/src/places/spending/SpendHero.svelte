<script lang="ts">
  import Tri from '../../ui/Tri.svelte';
  /** The month in hand: spent, over or under usual, and a year of months split by family. Pressing a bar moves the whole tab to that month. */
  import { spending } from '@fm/data';
  import { size } from '@fm/kit';
  import StackBars, { type Bar } from './StackBars.svelte';
  import MonthTabs from '../../home/MonthTabs.svelte';
  import Money from '../../ui/Money.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { month } from '../../lib/month.svelte';
  import { money, fmtDate, count } from '../../lib/fmt';
  import { usualBand } from '../../lib/band';
  import { billsAhead } from '../../lib/upcoming';
  import { stacks, groupLabel, GROUPS, type Group } from './data';
  let { height = 200, bleed = 18, card = false, flush = false, tabs = false, side = false }: { height?: number; bleed?: number; card?: boolean; flush?: boolean; tabs?: boolean; side?: boolean } = $props();
  let at = $state<string | null>(null), table = $state(false), IH = $state(0);
  const all = $derived(stacks(app.s));
  const m = $derived(at ?? month.value);
  const cur = $derived(spending(app.s).month(m));
  const run = $derived(m === month.running);
  const cmp = $derived(spending(app.s).compare(m, run ? { throughDay: 31 } : {}));
  const bills = $derived(billsAhead(app.s, month.running, 0).total);
  const bars = $derived(all.map((x): Bar => ({ month: x.month.month, total: x.total, segs: x.segs, expected: x.month.month === month.running ? bills : 0 })));
  const usual = $derived(cmp.total.usual);
  const band = $derived(usualBand(app.s, m));
  const gap = $derived(usual ? Math.round((usual.median - cmp.total.total) * 100) / 100 : null);
  const focus = $derived(all.find((x) => x.month.month === m));
  const share = $derived(focus && focus.total > 0 ? focus.segs.map((s) => ({ ...s, pct: s.value / focus.segs.reduce((a, b) => a + b.value, 0) })).sort((a, b) => b.value - a.value) : []);
  const col = (g: Group) => (g === 'open' ? 'var(--band-2)' : `var(--c-${g})`);
</script>
<section class="sh" class:card class:flush class:side aria-label="Spending by month" style="--px:{bleed}px">
  {#if tabs}<div class="tabs"><MonthTabs /><span class="steps"><Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!month.canPrev} onclick={() => month.step(-1)} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!month.canNext} onclick={() => month.step(1)} /></span></div>{/if}
  <div class="info" use:size={(_w, h) => { IH = h; }}>
    <div class="figs">
      <div class="f1"><span class="t-meta">{at && at !== month.value ? `Spent, ${fmtDate(m + '-01', 'mylong')}` : 'Spent'}</span><span class="t-hero"><Money v={cur?.spending ?? 0} m="sp.{m}" label="Spent" /></span></div>
      {#if gap !== null}<div class="f2"><span class="t-meta gl">{#if gap < 0}<Tri up w={10} />{/if}{gap < 0 ? 'Over usual' : run ? 'Left of usual' : 'Under usual'}</span><span class="t-fig" class:over={gap < 0}><Money v={Math.abs(gap)} m="gap.{m}" label={gap < 0 ? 'Over usual' : 'Under usual'} /></span></div>{/if}
    </div>
    <div class="line t-meta">
      <span class="txt">{#if run && cur?.status === 'empty'}<span>Nothing posted yet</span>{#if bills}<i></i><span class="num">Known bills <span class="ap">≈</span>{money(bills)}</span>{/if}{:else if cur?.reason}<span class="post"><Icon name="clock" size={15} w={2.2} />{cur.reason}</span>{#if cur.count}<i></i><span class="num">{count(cur.count)} {cur.count === 1 ? 'transaction' : 'transactions'}</span>{/if}{:else}<span class="num">{count(cur?.count ?? 0)} {cur?.count === 1 ? 'transaction' : 'transactions'}</span>{/if}{#if usual}<i></i><span class="num">Usual {money(usual.median)}</span>{/if}</span>
      <Btn kind="icon" icon={table ? 'spending' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { table = !table; at = null; }} />
    </div>
    {#if side && share.length}<ul class="key">{#each share.slice(0, 8) as s (s.g)}<li><i style="background:{col(s.g)}"></i><span>{groupLabel(s.g)}</span><span class="num">{money(s.value)}</span></li>{/each}</ul>{/if}
  </div>
  <div class="ch">
  {#if table}<div class="tbl scroll" style="height:{height}px"><table><thead><tr><th>Month</th><th>Spent</th>{#each GROUPS as g (g)}<th class="w">{groupLabel(g)}</th>{/each}</tr></thead><tbody>
    {#each [...all].reverse() as x (x.month.month)}<tr class:cur={x.month.month === month.value}><td><button onclick={() => { month.value = x.month.month; }}>{fmtDate(x.month.month + '-01', 'my')}</button></td><td class="num">{money(x.total)}</td>{#each GROUPS as g (g)}<td class="num w">{money(x.segs.find((s) => s.g === g)?.value ?? 0)}</td>{/each}</tr>{/each}
  </tbody></table></div>
  {:else}<StackBars {bars} focus={month.value} height={side ? Math.max(height, IH) : height} pad={bleed} usual={usual?.median ?? null} low={usual ? band?.low.at(-1) ?? null : null} high={usual ? band?.high.at(-1) ?? null : null} label="Spending by month" bind:at onpick={(x) => { month.value = x; at = null; }} />{/if}
  </div>
</section>
<style>
  .sh { container-type: inline-size; min-width: 0; } .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 10px 0 14px; } .flush { background: var(--surface); border-radius: 0 0 24px 24px; padding-bottom: 12px; box-shadow: var(--e1); }
  .tabs { display: flex; align-items: center; gap: 16px; padding: 0 calc(var(--px) - 6px) 0 var(--px); min-height: 44px; } .steps { margin-left: auto; display: flex; }
  .figs { display: flex; align-items: last baseline; flex-wrap: wrap; justify-content: space-between; gap: 2px 16px; padding: 4px var(--px) 0; } .f1, .f2 { display: grid; gap: 3px; } .f2 { text-align: right; justify-items: end; }
  .gl { display: inline-flex; align-items: center; gap: 5px; } .gl :global(svg) { color: var(--lamp-mark); } .over { color: var(--lamp-text); }
  .line { display: flex; align-items: center; gap: 6px; padding: 0 calc(var(--px) - 10px) 0 var(--px); min-height: 44px; } .txt { display: flex; flex-wrap: wrap; align-items: center; row-gap: 2px; flex: 1; min-width: 0; clip-path: inset(-8px -4px -8px 15px); margin-left: -15px; } .txt > :global(*) { position: relative; padding-left: 15px; } .txt i { display: none; } .txt i + :global(*)::before { content: ''; position: absolute; left: 6px; top: 50%; width: 3px; height: 3px; margin-top: -1.5px; border-radius: 3px; background: var(--ink-3); } .post { display: inline-flex; align-items: center; gap: 5px; color: var(--warn); font-weight: 600; }
  .key { display: grid; gap: 2px; padding: 6px var(--px) 0; } .key li { display: flex; align-items: center; gap: 9px; min-height: 30px; font-size: .875rem; font-weight: 520; } .key i { width: 10px; height: 10px; border-radius: 3.5px; } .key span:nth-child(2) { flex: 1; } .key .num { font-weight: 620; }
  .tbl { padding: 0 var(--px); overflow-x: auto; } table { width: 100%; border-collapse: collapse; font-size: .875rem; } th { position: sticky; top: 0; background: var(--surface); font-weight: 600; color: var(--ink-2); text-align: right; padding: 8px 0 8px 14px; white-space: nowrap; z-index: 1; } th:first-child, td:first-child { text-align: left; padding-left: 0; } td { text-align: right; padding: 0 0 0 14px; height: 40px; border-top: 1px solid var(--line); font-weight: 540; } td button { min-height: 40px; font-weight: 600; } .cur td { font-weight: 680; }
  @media (pointer: coarse) { td { height: 46px; } td button { min-height: 46px; min-width: 60px; } }
  @container (max-width: 620px) { .w { display: none; } }
  @container (max-width: 340px) { .t-hero { font-size: 2.125rem; } }
  @container (min-width: 600px) { .figs { justify-content: flex-start; gap: 44px; } .f2 { text-align: left; justify-items: start; } }
  .side { display: grid; grid-template-columns: minmax(250px, .34fr) minmax(0, 1fr); grid-template-rows: auto 1fr; align-items: start; } .side .tabs { grid-column: 1 / 3; } .side .figs { flex-direction: column; align-items: flex-start; gap: 12px; } .side .f2 { text-align: left; justify-items: start; }
</style>
