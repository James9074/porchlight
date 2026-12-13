<script lang="ts">
  /** One category: the month in hand against usual, a year of months, who it went to, every transaction. */
  import { CATEGORIES, spending, topNode } from '@fm/data';
  import type { Snippet } from 'svelte';
  import Page from '../../shell/Page.svelte';
  import Cols from '../accounts/Cols.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import State from '../../ui/State.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Row from '../../ui/Row.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import CatTx from '../spending/CatTx.svelte';
  import StackBars, { type Bar } from '../spending/StackBars.svelte';
  import Small from '../spending/Small.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav, dec } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { month } from '../../lib/month.svelte';
  import { money, monthName, netText, fmtDate, count } from '../../lib/fmt';
  import { expectedBy, groupOf } from '../spending/data';
  let { arg }: { arg: string | null } = $props();
  const ready = $derived(app.ok);
  const keys = $derived(ready ? [...new Set([...spending(app.s).tree('all').nodes.flatMap((n) => [n.key, ...(n.children?.map((c) => c.key) ?? [])]), 'uncategorized', 'refunds', ...CATEGORIES.map((k) => k.key)])] : []);
  const key = $derived(dec(arg, keys));
  const c = $derived(cat(key ?? arg ?? 'uncategorized'));
  let at = $state<string | null>(null), table = $state(false), whole = $state(false), more = $state(1);
  const hist = $derived(ready && key ? spending(app.s).monthly({ node: key }, 12) : []);
  const m = $derived(ready ? at ?? month.value : '');
  const cur = $derived(hist.find((h) => h.month === m));
  const run = $derived(ready && m === month.running);
  const status = $derived(ready ? spending(app.s).month(m) : undefined);

  const line = $derived.by(() => { if (!ready || !key || !m || c.open) return null; const cmp = spending(app.s).compare(m, run ? { throughDay: 31 } : {}), top = cmp.lines.find((l) => l.key === topNode(key)); return key === topNode(key) ? top ?? null : top?.children?.find((l) => l.key === key) ?? null; });
  const exp = $derived(ready && key ? expectedBy(app.s, month.running).get(key) ?? 0 : 0);
  const bars = $derived(hist.map((h): Bar => ({ month: h.month, total: h.total, segs: [{ g: groupOf(key!), value: Math.max(0, h.total) }], expected: h.month === month.running ? exp : 0 })));
  const base = $derived(ready && key ? spending(app.s).range('12m') : null);
  const year = $derived(hist.filter((h) => h.month !== month.running));
  const total = $derived(year.reduce((a, h) => a + Math.round(h.total * 100), 0) / 100);
  const average = $derived(year.length ? Math.round((total / year.length) * 100) / 100 : 0);
  const rows = $derived(ready && key ? spending(app.s).rows({ range: whole ? '12m' : month.value, node: key }) : []);
  const gap = $derived(line?.usual ? Math.round(((cur?.total ?? 0) - line.usual.median) * 100) / 100 : null);
  const kids = $derived(ready && key ? spending(app.s).tree(whole ? '12m' : month.value).nodes.find((n) => n.key === key)?.children ?? [] : []);
  const tone = $derived(c.open ? 'var(--ink-3)' : `var(--c-${c.family})`);
  const refunds = $derived(key === 'refunds');
  const range = $derived(whole ? '12m' : month.value);
  let bodyW = $state(0), extra = $state<number[]>([]);
  const plan = (w: number): { cols: Snippet[][]; widths?: string; flex?: number[]; tail?: number[] } => (w >= 800 ? { cols: [[top, ...(kids.length ? [parts] : []), mer], [seg, txs]], widths: w >= 1300 ? 'minmax(0,1.25fr) minmax(0,1fr)' : 'minmax(0,1fr) minmax(0,1fr)', flex: [0], tail: [1] } : { cols: [[top, seg, ...(kids.length ? [parts] : []), mer, txs]] });
  const inHand = $derived(ready ? month.value : '');
  $effect(() => { void key; void whole; void inHand; more = 1; });
</script>
{#snippet acts()}{#if key && c.open && key !== 'refunds'}<Btn kind="tonal" size="s" icon="check" onclick={() => nav.open('review')}>Review</Btn>{/if}{/snippet}
{#snippet top()}
      <section class="card top" aria-label="By month">
        <div class="hd"><Tile node={key!} size={48} /><div class="f1"><span class="t-meta">{monthName(m, app.today)}</span><span class="t-hero">{#if refunds}<span class="bk"><Money v={-(cur?.total ?? 0)} sign="always" /></span>{:else}<Money v={cur?.total ?? 0} m={key === topNode(key!) ? `sp.${m}.${key}` : undefined} label={c.label} />{/if}</span></div>
          {#if gap !== null && line?.usual && line.usual.high > 0}<div class="f2"><span class="t-meta">{line.state === 'over' ? 'Over usual' : line.state === 'under' && !run ? 'Under usual' : 'Usual'}</span><span class="t-fig" class:over={line.state === 'over'}>{#if line.state === 'over' || (line.state === 'under' && !run)}<Money v={gap} sign="always" />{:else}<Money v={line.usual.median} m="usual.{m}.{topNode(key!)}" label="Usual" />{/if}</span></div>{/if}
        </div>
        <div class="line t-meta"><span class="txt">{#if status?.reason}<span class="post"><Icon name="clock" size={15} w={2.2} />{status.reason}</span>{/if}{#if cur?.count}<span class="num">{count(cur.count)} {refunds ? 'refunds' : cur.count === 1 ? 'transaction' : 'transactions'}</span>{/if}{#if run && exp > 0}<span class="num"><span class="ap">≈</span>{money(exp)} expected</span>{/if}{#if line?.usual && line.usual.high > 0}<span class="num">Range {money(line.usual.low)} to {money(line.usual.high)}</span>{/if}</span>
          <span class="steps"><Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!month.canPrev} onclick={() => month.step(-1)} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!month.canNext} onclick={() => month.step(1)} /><Btn kind="icon" icon={table ? 'spending' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { table = !table; }} /></span></div>
        {#if table}<div class="tbl scroll"><table><thead><tr><th>Month</th><th>{refunds ? 'Back' : 'Spent'}</th><th>Count</th></tr></thead><tbody>{#each [...hist].reverse() as h (h.month)}<tr class:cur={h.month === month.value}><td><button onclick={() => { month.value = h.month; }}>{fmtDate(h.month + '-01', 'my')}</button></td><td class="num">{money(refunds ? -h.total : h.total, { cents: true })}</td><td class="num">{count(h.count)}</td></tr>{/each}</tbody></table></div>
        {:else}<StackBars bars={refunds ? bars.map((b) => ({ ...b, total: Math.max(0, -b.total), segs: [{ g: 'money', value: Math.max(0, -b.total) }] })) : bars} focus={month.value} height={layout.short ? 150 : 190 + (extra[0] ?? 0)} pad={18} usual={line?.usual?.median ?? null} low={line?.usual?.low ?? null} high={line?.usual?.high ?? null} tone={refunds ? 'var(--up)' : tone} label="{c.label} by month" bind:at onpick={(x) => { month.value = x; at = null; }} />{/if}
        <dl><div><dt>12 months</dt><dd class:bk={refunds}><Money v={refunds ? -total : total} sign={refunds ? 'always' : 'auto'} m={key === topNode(key!) && !refunds ? `sp.12m.${key}` : undefined} label="12 months" /></dd></div><div><dt>Average</dt><dd class="num" class:bk={refunds}>{refunds ? money(-average, { sign: 'always' }) : money(average)}</dd></div><div><dt>Highest</dt><dd class="num" class:bk={refunds}>{refunds ? money(Math.max(0, ...year.map((h) => -h.total)), { sign: 'always' }) : money(Math.max(0, ...year.map((h) => h.total)))}</dd></div></dl>
      </section>
{/snippet}
{#snippet seg()}<div class="rg" class:wide={bodyW >= 600}><Seg fill={bodyW < 600} label="Range" value={whole ? 'year' : 'month'} onchange={(v) => { whole = v === 'year'; }} options={[{ value: 'month', label: monthName(month.value, app.today) }, { value: 'year', label: '12 months' }]} /></div>{/snippet}
{#snippet parts()}
      {#if kids.length}<Section title="Parts"><div>{#each kids as k (k.key)}<Row href={nav.href('category', k.key)}>{#snippet lead()}<Tile node={k.key} />{/snippet}{#snippet title()}{cat(k.key).label}{/snippet}{#snippet sub()}<span class="num">{count(k.count)}</span>{/snippet}{#snippet figure()}{money(k.total)}{/snippet}</Row>{/each}</div></Section>{/if}
{/snippet}
{#snippet mer()}
      {#if refunds}<Section title="Money back"><Small kind="refunds" range={range} node="refunds" limit={12} /></Section>
      {:else}<Section title="Merchants"><Small kind="merchants" {range} node={key!} limit={layout.wide ? 12 : 6} bars /></Section>{/if}
{/snippet}
{#snippet txs()}
      <Section title="Transactions" meta={rows.length ? `${count(rows.length)} · ${netText(rows.reduce((a, r) => a + r.cents, 0) / 100, { cents: false })}` : undefined} card={false}>
        {#if rows.length}<CatTx rows={rows.slice(0, more * 80)} />{#if rows.length > more * 80}<button class="all t-row" onclick={() => { more += 1; }}>Show more</button>{/if}
        {:else}<div class="card"><State compact icon="check" title="Nothing in {monthName(month.value, app.today)}" action={whole ? undefined : '12 months'} onclick={() => { whole = true; }} /></div>{/if}
      </Section>
{/snippet}
<Page id="category-{key}" title={c.label} actions={ready && key && c.open ? acts : undefined}><Gate cols={2}>
  {#if !key}<State icon="search" title="Not found" action="Spending" onclick={() => nav.go('spending')} />
  {:else}
  <div class="cq" bind:clientWidth={bodyW}><Cols {plan} bind:extra /></div>
  {/if}
</Gate></Page>
<style>
  .cq { container-type: inline-size; }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; min-width: 0; } .top { padding: 14px 0 0; }
  .hd { display: flex; align-items: flex-end; gap: 14px; padding: 0 18px; flex-wrap: wrap; row-gap: 6px; } .hd :global(.tile) { align-self: center; } .f1, .f2 { display: grid; gap: 3px; } .f2 { margin-left: auto; text-align: right; justify-items: end; } .over { color: var(--lamp-text); }
  .line { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 2px 8px 0 18px; min-height: 44px; } .txt { display: flex; gap: 2px 12px; flex-wrap: wrap; } .post { display: inline-flex; align-items: center; gap: 5px; color: var(--warn); font-weight: 600; } .steps { display: flex; flex: none; }
  dl { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 12px; padding: 12px 18px 14px; border-top: 1px solid var(--line); margin-top: 4px; } dl div { display: grid; gap: 1px; } dt { font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; font-weight: 640; font-size: 1.0625rem; letter-spacing: -.012em; }
  .bk { color: var(--up); } .rg { display: grid; } .rg.wide { display: flex; }
  .tbl { max-height: 260px; padding: 0 18px; } table { width: 100%; border-collapse: collapse; font-size: .875rem; } th { position: sticky; top: 0; background: var(--surface); font-weight: 600; color: var(--ink-2); text-align: right; padding: 8px 0; } td { text-align: right; height: 44px; border-top: 1px solid var(--line); font-weight: 540; } th:first-child, td:first-child { text-align: left; } td button { min-height: 44px; min-width: 64px; font-weight: 600; } .cur td { font-weight: 680; }
  .all { display: grid; place-items: center; width: 100%; min-height: 50px; margin-top: 10px; border-radius: var(--r-m); background: var(--press); }
  @container (max-width: 330px) { .t-hero { font-size: 2rem; } .hd { gap: 10px; } .hd :global(.tile) { display: none; } }
</style>
