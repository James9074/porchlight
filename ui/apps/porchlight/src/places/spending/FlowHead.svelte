<script lang="ts">
  /** In, out and net of the period in hand, over twelve months of both. */
  import { spending } from '@fm/data';
  import FlowBars from './FlowBars.svelte';
  import Money from '../../ui/Money.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { barMonths, month } from '../../lib/month.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, monthName, fmtDate } from '../../lib/fmt';
  import { flow } from './data';
  import { view } from './view.svelte';
  let { height = 210, bleed = 18 }: { height?: number; bleed?: number } = $props();
  let at = $state<string | null>(null), table = $state(false), W = $state(400);
  const id = $derived(at ?? (view.period === 'year' ? '12m' : view.shown));
  const f = $derived(flow(app.s, id));
  const ms = $derived(barMonths(app.s)), full = $derived(spending(app.s).chartMonths(12));
  const span = $derived(full.length ? `${fmtDate(full[0]!.month + '-01', 'my')} – ${fmtDate(full[full.length - 1]!.month + '-01', 'my')}` : '');
</script>
{#snippet figs()}<dl>
    <div><dt><i class="u"></i>Income</dt><dd class="t-fig"><Money v={f.income + f.investment} m="in.{id}" label="Income" /></dd></div>
    <div><dt><i class="d"></i>Spent</dt><dd class="t-fig"><Money v={f.spending} m="sp.{id}" label="Spent" /></dd></div>
    <div><dt><i class="n"></i>Net</dt><dd class="t-fig"><Money v={f.net} m="net.{id}" sign="always" label="Net" /></dd></div>
  </dl>{/snippet}
{#snippet note()}<p class="t-meta st">{#if f.reason}<span class="post"><Icon name="clock" size={15} w={2.2} />{f.reason}</span>{:else}<span class="num">{id === '12m' ? span : monthName(id, app.today)}</span>{/if}{#if f.unclassified >= 500}<a class="un" href={nav.href('review')}><span class="num">{money(f.unclassified)} in, unclassified</span></a>{/if}</p>{/snippet}
<section class="fh" aria-label="Income and spending" style="--px:{bleed}px" bind:clientWidth={W}>
  <div class="top"><Seg label="Period" value={view.period} onchange={(v) => { view.period = v; at = null; }} options={[{ value: 'month', label: fmtDate(view.shown + '-01', view.shown.slice(0, 4) !== app.today.slice(0, 4) ? 'my' : W < 372 ? 'm' : 'mlong'), sr: fmtDate(view.shown + '-01', 'mylong') }, { value: 'year', label: '12 months' }]} />
    <div class="inl">{@render figs()}{@render note()}</div>
    <span class="acts">{#if view.period === 'month'}<Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!month.canPrev} onclick={() => month.step(-1)} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!month.canNext || view.shown === ms[ms.length - 1]?.month} onclick={() => month.step(1)} />{/if}<Btn kind="icon" icon={table ? 'spending' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { table = !table; at = null; }} /></span></div>
  <div class="g"><div class="figs">{@render figs()}{@render note()}</div>
  <div class="ch">  {#if table}<div class="tbl scroll" style="height:{height}px"><table><thead><tr><th>Month</th><th>Income</th><th>Spent</th><th>Net</th></tr></thead><tbody>{#each [...ms].reverse() as m (m.month)}<tr><td><button onclick={() => { month.value = m.month; view.period = 'month'; }}>{fmtDate(m.month + '-01', 'my')}</button></td><td class="num">{money(m.income + m.investment)}</td><td class="num">{money(m.spending)}</td><td class="num">{money(m.net, { sign: 'always' })}</td></tr>{/each}</tbody></table></div>
  {:else}<FlowBars {height} pad={bleed} focus={view.period === 'month' ? view.shown : null} bind:at onpick={(m) => { month.value = m; view.period = 'month'; at = null; }} />{/if}</div></div>
</section>
<style>
  .fh { min-width: 0; container-type: inline-size; padding: 12px 0 10px; }
  .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 2px 8px; padding: 0 calc(var(--px) - 8px) 0 var(--px); } .acts { display: flex; margin-left: auto; }
  dl { display: flex; flex-wrap: wrap; gap: 6px 18px; justify-content: space-between; padding: 12px var(--px) 0; } dl div { display: grid; gap: 2px; min-width: 0; } dt { display: flex; align-items: center; gap: 6px; font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; }
  dt i { width: 10px; height: 10px; border-radius: 3.5px; } .u { background: var(--up); } .d { background: var(--lamp-mark); } .n { background: var(--ink); height: 3px !important; width: 13px !important; }
  .st { display: flex; flex-wrap: wrap; gap: 2px 12px; align-items: center; padding: 6px var(--px) 6px; min-height: 30px; } .post { display: inline-flex; align-items: center; gap: 5px; color: var(--warn); font-weight: 600; } .un { color: var(--lamp-text); font-weight: 600; display: inline-flex; align-items: center; min-height: 30px; } .un:hover { text-decoration: underline; text-underline-offset: 3px; }
  @media (pointer: coarse) { .un { min-height: 44px; margin-block: -6px; } }
  .tbl { padding: 0 var(--px); } table { width: 100%; border-collapse: collapse; font-size: .875rem; } th { position: sticky; top: 0; background: var(--surface); text-align: right; font-weight: 600; color: var(--ink-2); padding: 8px 0; } td { text-align: right; height: 42px; border-top: 1px solid var(--line); font-weight: 540; } th:first-child, td:first-child { text-align: left; } td button { min-height: 44px; min-width: 60px; font-weight: 600; }
  @container (min-width: 620px) { dl { justify-content: flex-start; gap: 44px; } }
  .inl { display: none; } :global([data-big]) .inl { display: none !important; } :global([data-big]) .g .figs { display: block !important; }
  /* Wide: one row of figures beside the switch, the months under it. */
  @container (min-width: 860px) { .fh { padding-bottom: 4px; } .inl { display: flex; align-items: center; gap: 12px 36px; flex: 1; padding-left: 28px; } .inl dl { padding: 0; flex-wrap: nowrap; gap: 32px; } .inl dl div { display: flex; align-items: center; gap: 10px; } .inl .st { padding: 0; } .g .figs { display: none; } .top { flex-wrap: nowrap; } .acts { margin-left: 8px; } }
  @container (min-width: 860px) and (max-width: 1180px) { .inl dl { gap: 22px; } .inl { padding-left: 18px; gap: 12px 20px; } }
  @container (max-width: 350px) { dl :global(.t-fig), .t-fig { font-size: 1.25rem; } }
  @container (max-width: 430px) { .t-fig { font-size: 1.375rem; } }
</style>
