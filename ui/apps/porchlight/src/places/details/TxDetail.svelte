<script lang="ts">
  /** A transaction: what it was, where it is filed and how far that reaches, what it counts as, what the bank said, and the merchant's year. */
  import { spending, accountName } from '@fm/data';
  import Money from '../../ui/Money.svelte';
  import State from '../../ui/State.svelte';
  import DetailSkeleton from '../../ui/DetailSkeleton.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Filing from '../transactions/Filing.svelte';
  import Counts from '../transactions/Counts.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav, txKey } from '../../lib/nav.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { rowCat } from '../../lib/cats';
  import { fmtDate, maskName, money, count, daysBetween } from '../../lib/fmt';
  import { tidy } from '@fm/data';
  import { payee, behind } from '../../lib/payee';
  import { memoText, statementText } from '../../lib/statement';
  let { arg, inspect = false }: { arg: string; /** Beside its list, not opened: the list's keys act on the row itself. */ inspect?: boolean } = $props();
  const key = $derived(arg.endsWith('-prefeed') ? arg.replace(/-/g, ':') : txKey(arg));
  const row = $derived(spending(app.s).row(key) ?? spending(app.s).raw.find((r) => r.key === key));
  const c = $derived(row ? rowCat(row) : null);
  const can = $derived(row ? tidy(app.s).actionsFor(row) : null);
  const hist = $derived(row ? spending(app.s).monthly({ merchant: row.merchantKey }, 12) : []);
  const year = $derived(row ? spending(app.s).merchant(row.merchantKey, '12m') : undefined);
  const others = $derived(row ? spending(app.s).everything.filter((r) => r.merchantKey === row.merchantKey && r.key !== row.key).slice(0, 8) : []);
  const back = $derived(row ? spending(app.s).refunds('all').filter((r) => r.row.key === row.key || r.purchase?.key === row.key) : []);
  /** The same charge again within two days: worth a look, never a verdict. */
  const twin = $derived(row && row.spend && row.cents >= 1000 ? spending(app.s).rows({ merchant: row.merchantKey }).find((r) => r.key !== row.key && r.cents === row.cents && r.account === row.account && Math.abs(daysBetween(r.date, row.date)) <= 2) : undefined);
  const mate = $derived(row?.pair ? spending(app.s).raw.find((r) => r.pair === row.pair && r.key !== row.key) : undefined);
  const original = $derived(row?.duplicate ? spending(app.s).everything.find((r) => r.key !== row.key && r.amount === row.amount && r.merchantKey === row.merchantKey && Math.abs(daysBetween(r.date, row.date)) <= 2) : undefined);
  const day = $derived.by(() => { const rs = row ? spending(app.s).rows({ range: row.date }) : []; return { n: rs.length, out: rs.reduce((a, r) => a + r.cents, 0) / 100 }; });
  const linkable = $derived(!!row && /^(sf|fid):/.test(row.account));
</script>
{#snippet other(label: string, r: { key: string; merchant: string; person: boolean; date: string; amount: number })}<div><dt>{label}</dt><dd><a class="lk" href={nav.href('tx', r.key)} onclick={(e) => { e.preventDefault(); nav.show('tx', r.key); }}><span>{maskName(r.merchant, r.person)}</span><span class="t-meta num">{fmtDate(r.date)}</span><span class="num">{money(Math.abs(r.amount), { cents: true })}</span><Icon name="chevR" size={16} w={2.2} /></a></dd></div>{/snippet}
{#if row && c}
  <div class="hd"><Avatar {row} size={56} /><div><h2 class="t-title">{maskName(payee(app.s, row.merchantKey, row.merchant), row.person)}</h2><p class="t-meta">{behind(app.s, row.merchantKey, row.merchant) ? behind(app.s, row.merchantKey, row.merchant) + ' · ' : ''}{fmtDate(row.date, 'full')}{row.detail && !row.person ? ` · ${row.detail}` : ''}</p></div></div>
  <p class="amt" class:in={row.amount > 0 && c.key !== 'transfer'}><Money v={row.amount} cents sign={row.amount > 0 ? 'always' : 'never'} /></p>
  {#if can?.categorize && row.amount < 0}<Filing {row} keys={!inspect} />{:else if row.spend}<p class="fixed t-row"><Avatar {row} size={28} />{c.label}</p>{/if}
  <dl class="facts">
    {#each back as b (b.row.key)}{#if b.row.key === row.key}{#if b.purchase}{@render other('Refund of', b.purchase)}{/if}{:else}{@render other('Refunded', b.row)}{/if}{/each}
    {#if mate}{@render other('Other side', mate)}{/if}{#if original}{@render other('Copy of', original)}{/if}{#if twin}{@render other('Same charge', twin)}{/if}
    <div><dt>Account</dt><dd>{#if linkable}<a class="u" href={nav.href('account', row.account)}>{accountName(app.s, row.account).full}</a>{:else}{row.accountName}{/if}</dd></div>
    {#if day.n > 1}<div><dt>That day</dt><dd><a class="lk" href={nav.href('day', row.date)}><span class="num">{count(day.n)}</span><span class="num">{money(day.out, { cents: true })}</span><Icon name="chevR" size={16} w={2.2} /></a></dd></div>{/if}
    {#if row.via}<div><dt>Via</dt><dd>{row.via}</dd></div>{/if}
    {#if row.memo}<div><dt>Memo</dt><dd>{memoText(row)}</dd></div>{/if}
    <div><dt>Statement</dt><dd class="st">{statementText(row)}</dd></div>
  </dl>
  <Counts {row} />
  {#if hist.some((m) => m.total)}
    <div class="mh"><a class="t-sec" href={nav.href('merchant', row.merchantKey)} onclick={(e) => { e.preventDefault(); nav.show('merchant', row!.merchantKey); }}>{maskName(row.merchant, row.person)}<Icon name="chevR" size={17} w={2.3} /></a><span class="t-meta num">12 months · {money(year?.total ?? 0)}</span></div>
    <MonthStrip data={hist} height={layout.short ? 100 : 124} focus={hist.some((h) => h.month === row!.month) ? row.month : null} color="var(--c-{c.family})" label="{maskName(row.merchant, row.person)} by month" />
  {/if}
  {#if others.length}<div class="ot"><Purchases rows={others} /></div>{#if (year?.count ?? 0) > others.length + 1}<a class="all t-row" href={nav.href('merchant', row.merchantKey)} onclick={(e) => { e.preventDefault(); nav.show('merchant', row!.merchantKey); }}>All {count(spending(app.s).merchant(row.merchantKey, 'all')?.count ?? 0)}</a>{/if}{/if}
{:else if !app.settled}<DetailSkeleton />
{:else}<State compact icon="search" title="Not found" action="Close" onclick={() => nav.closeDetail()} />{/if}
<style>
  .hd { display: flex; gap: 14px; align-items: center; } .hd > div { min-width: 0; } .hd .t-title { overflow-wrap: anywhere; } .amt { font-size: 2.5rem; font-weight: 650; letter-spacing: -.03em; line-height: 1; margin: 18px 0 16px; } .in { color: var(--up); } .in :global(.frac) { opacity: 1; } .fixed { display: inline-flex; align-items: center; gap: 10px; }
  .facts { border-top: 1px solid var(--line); margin-top: 18px; } .facts div { display: grid; grid-template-columns: 5.75rem 1fr; gap: 12px; padding: 11px 0; border-bottom: 1px solid var(--line); font-size: .9375rem; } .facts :global(dt), dt { color: var(--ink-2); font-weight: 500; } dd { margin: 0; font-weight: 560; overflow-wrap: anywhere; min-width: 0; } .u { display: inline-flex; align-items: center; min-height: 44px; margin: -12px 0; text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; } .st { font-weight: 500; color: var(--ink-2); }
  .lk { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 8px; min-height: 44px; margin: -11px 0; padding: 11px 0; } .lk .num:last-of-type { margin-left: auto; } .lk :global(svg) { align-self: center; color: var(--ink-3); }
  .mh { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0 12px; margin: 16px 0 6px; } .mh a { min-height: 44px; display: inline-flex; align-items: center; gap: 2px; } .mh a :global(svg) { color: var(--ink-3); } .ot { margin: 8px -16px 0; }
  .all { display: grid; place-items: center; min-height: 48px; margin-top: 8px; border-radius: var(--r-m); background: var(--press); } @media (hover: hover) { .all:hover { background: var(--line); } }
</style>
