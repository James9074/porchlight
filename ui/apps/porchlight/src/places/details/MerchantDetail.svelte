<script lang="ts">
  /** A merchant: the year, the months, what is still open, the rule that files it, and every purchase. */
  import { billList, spending, subscriptionList } from '@fm/data';
  import State from '../../ui/State.svelte';
  import DetailSkeleton from '../../ui/DetailSkeleton.svelte';
  import Money from '../../ui/Money.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Filing from '../transactions/Filing.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import { tx, byMonth } from '../transactions/store.svelte';
  import { ruleFor, ruleCat } from '../review/rules.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav, dec } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { payee, behind } from '../../lib/payee';
  import { money, count, maskName, fmtDate } from '../../lib/fmt';
  let { arg }: { arg: string } = $props();
  let table = $state(false), all = $state(false), pick = $state<string | null>(null);
  const keys = $derived([...new Set(spending(app.s).everything.map((r) => r.merchantKey))]);
  const key = $derived(dec(arg, keys));
  const every = $derived(key ? spending(app.s).everything.filter((r) => r.merchantKey === key) : []);
  const spend = $derived(every.filter((r) => r.spend));
  const m = $derived(key ? spending(app.s).merchant(key, 'all') : undefined), year = $derived(key ? spending(app.s).merchant(key, '12m') : undefined);
  const months = $derived(spending(app.s).monthly({}, 12).map((x) => x.month));
  const hist = $derived(spend.length ? byMonth(spend, months) : byMonth(every, months, (r) => Math.abs(Math.round(r.amount * 100))));
  const first = $derived(every[0]), open = $derived(spend.filter((r) => r.uncategorized));
  const c = $derived(cat(m?.nodes[0]?.key ?? (first?.spend ? 'uncategorized' : first?.flow === 'income' ? 'income' : 'transfer')));
  const rule = $derived(first && spend[0] ? ruleFor(app.s, spend.find((r) => r.category && !r.manual) ?? spend[0]) : null);
  const list = $derived(pick ? every.filter((r) => r.month === pick) : every);
  const name = $derived(first ? maskName(payee(app.s, first.merchantKey, first.merchant), first.person) : '');
  /** What is paid here every month, by its own name. */
  const dues = $derived(first ? [...subscriptionList(app.s).active.filter((x) => x.merchantKey === first.merchantKey).map((x) => ({ id: x.id, kind: 'sub' as const, name: x.name, v: x.monthly })), ...billList(app.s).filter((b) => b.merchantKey === first.merchantKey && !b.subscriptionId && !b.minor).map((b) => ({ id: b.id, kind: 'bill' as const, name: b.name, v: b.amount }))] : []);
  const inTotal = $derived(every.filter((r) => !r.spend && r.date >= spending(app.s).range('12m').start).reduce((a, r) => a + r.amount, 0));
</script>
{#if first}
  <div class="hd"><Avatar node={open.length && open[0] === spend[0] ? 'uncategorized' : c.key} name={first.merchant} person={first.person} size={56} /><div><h2 class="t-title">{name}</h2><p class="t-meta num">{[behind(app.s, first.merchantKey, first.merchant), c.label, first.detail && !first.person ? first.detail : '', `since ${fmtDate(every[every.length - 1]!.date, 'my')}`].filter(Boolean).join(' · ')}</p></div></div>
  <dl class="three"><div><dt>12 months</dt><dd class="t-fig"><Money v={m ? year?.total ?? 0 : Math.abs(inTotal)} /></dd></div>{#if m && m.count >= 4}<div><dt>Typical</dt><dd class="t-fig"><Money v={m.median} cents={m.median < 100} /></dd></div>{:else if spend[0]}<div><dt>Last</dt><dd class="t-fig"><Money v={Math.abs(spend[0].amount)} cents={Math.abs(spend[0].amount) < 100} /></dd></div>{/if}<div><dt>Count</dt><dd class="t-fig num">{count(every.length)}</dd></div></dl>
  {#if table}<table><tbody>{#each [...hist].reverse() as d (d.month)}<tr><th scope="row">{fmtDate(d.month + '-01', 'my')}</th><td class="num">{count(d.count)}</td><td class="num">{money(d.total, { cents: 'auto' })}</td></tr>{/each}</tbody></table>
  {:else}<MonthStrip data={hist} focus={pick} height={layout.short ? 108 : 140} color="var(--c-{c.family})" label="{name} by month" onpick={(k) => { pick = pick === k ? null : k; }} />{/if}
  <div class="bt"><Btn kind="tonal" size="s" onclick={() => { tx.clear(); tx.text = `merchant:"${first!.merchant}"`; nav.go('transactions'); }}>In Transactions</Btn><Btn kind="icon" icon={table ? 'line' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { table = !table; }} /></div>
  {#if open.length}<div class="open"><p class="t-row">Uncategorized <span class="t-meta num">{count(open.length)} · {money(open.reduce((a, r) => a + r.out, 0), { cents: 'auto' })}</span></p><Filing row={open[0]!} start="these" /></div>{/if}
  {#each dues as d (d.kind + d.id)}<a class="rule" href={nav.href(d.kind, d.id)} onclick={(e) => { e.preventDefault(); nav.show(d.kind, d.id); }}><Icon name="repeat" size={19} /><span class="t-row">{d.name}</span><span class="t-meta num">{money(d.v, { cents: true })} a month</span><Icon name="chevR" size={17} w={2.2} /></a>{/each}
  {#if rule}<a class="rule" href={nav.href('rules', String(rule.id))}><Icon name="filter" size={19} /><span class="t-row">Rule</span><span class="t-meta">{ruleCat(rule.category).label}</span><Icon name="chevR" size={17} w={2.2} /></a>{/if}
  <div class="lh"><h3 class="t-sec">{pick ? fmtDate(pick + '-01', 'mylong') : 'Purchases'}</h3>{#if pick}<Btn kind="quiet" size="s" onclick={() => { pick = null; }}>Show all</Btn>{/if}</div>
  <div class="rows"><Purchases rows={list.slice(0, all ? 400 : 40)} /></div>
  {#if list.length > 40 && !all}<button class="all t-row" onclick={() => { all = true; }}>All {count(list.length)}</button>{/if}
  {#if !list.length}<p class="t-meta none">Nothing that month</p>{/if}
{:else if !app.settled}<DetailSkeleton />
{:else}<State compact icon="search" title="Not found" action="Close" onclick={() => nav.closeDetail()} />{/if}
<style>
  .hd { display: flex; gap: 14px; align-items: center; } .hd > div { min-width: 0; } .hd .t-title { overflow-wrap: anywhere; } .three { display: flex; flex-wrap: wrap; gap: 10px 28px; margin: 18px 0 10px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; }
  .bt { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; } .open { display: grid; gap: 10px; margin: 14px -4px 4px; padding: 14px; border-radius: 18px; box-shadow: inset 0 0 0 1px var(--line); }
  .rule { display: flex; align-items: center; gap: 10px; min-height: 50px; margin-top: 10px; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); color: var(--ink); } .rule .t-meta { margin-left: auto; } .rule :global(svg) { color: var(--ink-2); }
  .lh { display: flex; align-items: center; justify-content: space-between; min-height: 44px; margin-top: 12px; } .rows { margin: 0 -16px; } .none { padding: 12px 0; } .all { width: 100%; text-align: center; min-height: 48px; margin-top: 8px; border-radius: var(--r-m); background: var(--press); } @media (hover: hover) { .all:hover { background: var(--line); } }
  table { width: 100%; border-collapse: collapse; font-size: .9375rem; } th { text-align: left; font-weight: 550; color: var(--ink-2); } td { text-align: right; font-weight: 600; } td:first-of-type { color: var(--ink-2); font-weight: 500; } tr + tr { border-top: 1px solid var(--line); } th, td { padding: 8px 2px; }
</style>
