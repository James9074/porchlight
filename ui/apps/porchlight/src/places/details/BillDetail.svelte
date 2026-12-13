<script lang="ts">
  /** A bill: what is next, whether it moves, a year of payments, what pays it. */
  import { K, billList, coverage } from '@fm/data';
  import State from '../../ui/State.svelte';
  import DetailSkeleton from '../../ui/DetailSkeleton.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Money from '../../ui/Money.svelte';
  import Row from '../../ui/Row.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import MonthBars from '../../chart/MonthBars.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav, dec } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { money, dayLabel, fmtDate } from '../../lib/fmt';
  import { billRows } from '../recurring/data';
  let { arg }: { arg: string } = $props();
  const list = $derived(billList(app.s));
  const b = $derived(list.find((x) => x.id === dec(arg, list.map((y) => y.id))));
  const rows = $derived(b ? billRows(app.s, b) : []);
  const node = $derived(b ? (/mortgage/i.test(b.name) ? 'mortgage' : /^rent$/i.test(b.name) ? 'rent' : b.cardPayment ? 'card_bills' : rows[0]?.node ?? null) : null);
  const look = $derived.by(() => { const c = cat(node); return c.open ? { glyph: 'calendar' as const, family: 'money' as const } : { glyph: c.glyph, family: c.family }; });
  const hist = $derived.by(() => { const m = new Map<string, number>(); for (const r of rows) m.set(r.month, Math.round(((m.get(r.month) ?? 0) + r.out) * 100) / 100); const out: { month: string; total: number }[] = []; const end = app.today.slice(0, 7); for (let i = 11; i >= 0; i--) { const d = new Date(Date.UTC(+end.slice(0, 4), +end.slice(5, 7) - 1 - i, 1)).toISOString().slice(0, 7); out.push({ month: d, total: m.get(d) ?? 0 }); } return out; });
  const year = $derived(rows.reduce((a, r) => a + r.cents, 0) / 100);
  const next = $derived(b?.next);
  function end() { if (!b) return; const name = b.name, u = app.s.setBillEnded(b.api); nav.closeDetail(); app.done(u, `${name} ended`); }
  const acct = $derived(b?.account ? coverage(app.s).accounts.find((a) => a.account.key === b.account!.key) : undefined);
</script>
{#if b && next}
  <div class="hd"><Tile glyph={look.glyph} family={look.family} size={56} /><div><h2 class="t-title">{b.name}</h2>{#if b.detail}<p class="t-meta">{b.detail}</p>{/if}</div></div>
  <p class="amt"><Money v={b.amount} cents estimate={!b.steady} /></p>
  <p class="st t-row" class:wt={next.state !== 'due'}>{#if next.state !== 'due'}<Icon name={next.state === 'overdue' ? 'alert' : 'clock'} size={17} w={2.2} />{/if}<span class="num">{next.state === 'overdue' ? `Missing since ${fmtDate(next.date)}` : next.state === 'awaiting' ? `Not in yet, ${fmtDate(next.date)}` : dayLabel(next.date, app.today)}</span>{#if !b.steady && next.state === 'due'}<span class="tag t-meta">Varies</span>{/if}</p>
  {#if rows.length > 1}<div class="ch"><MonthBars data={hist} height={128} color="var(--c-{look.family})" label="{b.name} by month" focus={rows[0]!.month} /></div>{/if}
  <dl class="facts">
    {#each b.occurrences.slice(next.state === 'due' ? 1 : 0, 4) as o (o.predictedDate)}<div><dt class="num">{dayLabel(o.date, app.today)}</dt><dd class="num">{b.steady ? '' : '≈'}{money(o.amount, { cents: true })}</dd></div>{/each}
    {#if b.range}<div><dt>Usually</dt><dd class="num">{money(b.range.min)} – {money(b.range.max)}</dd></div>{/if}
    <div><dt>Last paid</dt><dd class="num">{money(b.lastAmount, { cents: true })} · {fmtDate(b.lastDate)}</dd></div>
    {#if rows.length > 1}<div><dt>12 months</dt><dd class="num">{money(year)}</dd></div>{/if}
    {#if b.cadence !== 'monthly'}<div><dt>Every</dt><dd>{b.cadence === 'quarterly' ? '3 months' : b.cadence === 'weekly' ? 'Week' : 'Year'}</dd></div>{/if}
  </dl>
  <div class="links">
    {#if b.account}<Row href={nav.href('account', b.account.key)}>{#snippet lead()}<Tile glyph={b.onCard ? 'card' : 'columns'} family="money" />{/snippet}{#snippet title()}{b.account!.label}{/snippet}{#snippet sub()}Paid from{/snippet}{#snippet figure()}{#if acct}{money(acct.balance)}{/if}{/snippet}</Row>{/if}
    {#if rows.length}<Row href={nav.href('merchant', b.merchantKey)}>{#snippet lead()}<Tile glyph={look.glyph} family={look.family} />{/snippet}{#snippet title()}All charges{/snippet}{#snippet sub()}{rows[0]!.merchant}{/snippet}{#snippet figure()}<Icon name="chevR" size={18} w={2.2} />{/snippet}</Row>{/if}
    {#if node && !cat(node).open}<Row href={nav.href('category', node)}>{#snippet lead()}<Tile {node} />{/snippet}{#snippet title()}{cat(node).label}{/snippet}{#snippet sub()}Category{/snippet}{#snippet figure()}<Icon name="chevR" size={18} w={2.2} />{/snippet}</Row>{/if}
  </div>
  <div class="end"><Btn kind="tonal" full onclick={end}>Mark as ended</Btn></div>
{:else if app.waiting(K.subscriptions, K.bills)}<DetailSkeleton />
{:else}<State compact icon="search" title="Not found" action="Close" onclick={() => nav.closeDetail()} />{/if}
<style>
  .hd { display: flex; gap: 14px; align-items: center; } .amt { font-size: 2.5rem; font-weight: 650; letter-spacing: -.03em; line-height: 1; margin: 18px 0 8px; } .st { display: flex; align-items: center; gap: 7px; color: var(--ink-2); flex-wrap: wrap; } .wt { color: var(--warn); } .tag { padding: 2px 8px; border-radius: 8px; background: var(--press); color: var(--ink); font-weight: 600; } .ch { margin: 14px 0 10px; }
  .facts { border-top: 1px solid var(--line); margin-top: 14px; } .facts div { display: flex; justify-content: space-between; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--line); font-size: .9375rem; } dt { color: var(--ink-2); font-weight: 520; } dd { margin: 0; font-weight: 600; text-align: right; }
  .end { margin-top: 14px; } .links { margin: 4px -16px 0; } .links :global(.fig svg) { color: var(--ink-3); }
</style>
