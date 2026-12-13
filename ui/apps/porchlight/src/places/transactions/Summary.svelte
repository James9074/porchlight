<script lang="ts">
  /**
   * Beside the list: what it adds up to. With no filter it follows the month on screen; with one it describes the result.
   * Every line is a filter: a month, a category, a merchant, an account.
   */
  import { spending, measure } from '@fm/data';
  import { monthMeasure } from '../../lib/measures';
  import Section from '../../ui/Section.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import MonthStrip from './MonthStrip.svelte';
  import Bars from './Bars.svelte';
  import { app } from '../../lib/app.svelte';
  import { month } from '../../lib/month.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, count, monthName, fmtDate } from '../../lib/fmt';
  import { tx, totals, parts, byMonth } from './store.svelte';
  let { show = 'all', limit = 6, height = 140, onmonth }: { show?: 'all' | 'total' | 'parts'; limit?: number; height?: number; onmonth?: (m: string) => void } = $props();
  let table = $state(false);
  const follow = $derived(!tx.narrowed);
  /** The month described while browsing. */
  const m = $derived(tx.range ?? (tx.seen?.slice(0, 7) || month.auto));
  const rows = $derived(follow && !tx.range ? tx.matches.filter((r) => r.month === m) : tx.matches);
  const t = $derived(totals(rows));
  const title = $derived(follow && !tx.range ? monthName(m, app.today) : tx.rangeLabel());
  const months = $derived.by(() => { const end = !follow || (m.length === 7 && m > app.today.slice(0, 7)) ? app.today.slice(0, 7) : app.today.slice(0, 7); const last = m.length === 7 && m < monthsBack(end, 12) ? shift(m, 6) : end, out: string[] = []; for (let i = 12; i >= 0; i--) out.push(monthsBack(last, i)); return out; });
  function monthsBack(k: string, n: number): string { let y = Number(k.slice(0, 4)), mo = Number(k.slice(5)) - n; while (mo < 1) { mo += 12; y--; } return `${y}-${String(mo).padStart(2, '0')}`; }
  function shift(k: string, n: number): string { let y = Number(k.slice(0, 4)), mo = Number(k.slice(5)) + n; while (mo > 12) { mo -= 12; y++; } const r = `${y}-${String(mo).padStart(2, '0')}`; return r > app.today.slice(0, 7) ? app.today.slice(0, 7) : r; }
  const base = $derived(tx.range ? (follow ? spending(app.s).everything : tx.matches) : tx.matches);
  const data = $derived(byMonth(base, months));
  const focus = $derived(m.length === 7 ? m : null);
  const posting = $derived((follow || tx.range === m) && m.length === 7 && spending(app.s).month(m)?.status === 'provisional');
  const cats = $derived(parts(rows, 'category')), who = $derived(parts(rows, 'merchant')), acc = $derived(parts(rows, 'account'));
  const open = $derived(rows.filter((r) => r.uncategorized).length);
  const spentId = $derived(follow && m.length === 7 && measure(app.s, monthMeasure('spent', m, false)) ? monthMeasure('spent', m, false) : undefined);
</script>
{#if show !== 'parts'}
  <section class="sum" aria-label={title}>
    <header><h2 class="t-sec">{title}</h2>{#if posting}<span class="post t-meta">Still posting</span>{/if}<span class="t-meta num n">{count(t.count)}</span></header>
    <dl><div class="big"><dt>Spent</dt><dd class="t-fig"><Money v={t.out} m={spentId} label="Spent" /></dd></div>{#if t.in}<div><dt>In</dt><dd class="t-fig"><Money v={t.in} label="In" /></dd></div>{/if}</dl>
    {#if table}<table><tbody>{#each [...data].reverse() as d (d.month)}<tr><th scope="row">{fmtDate(d.month + '-01', 'my')}</th><td class="num">{count(d.count)}</td><td class="num">{money(d.total)}</td></tr>{/each}</tbody></table>
    {:else}<MonthStrip {data} {focus} {height} label="Spent by month" onpick={(k) => { if (tx.range === k) tx.range = null; else if (onmonth && !tx.filtered) onmonth(k); else tx.range = k; }} />{/if}
    <footer>{#if open && tx.kind !== 'uncategorized'}<a class="go t-row" href={nav.href('review')}>Review <span class="num">{count(open)}</span></a>{/if}<span class="tb"><Btn kind="icon" icon={table ? 'line' : 'table'} label={table ? 'Show chart' : 'Show table'} onclick={() => { table = !table; }} /></span></footer>
  </section>
{/if}
{#if show !== 'total'}
  {#if cats.length > 1}<Section title="Categories"><Bars items={cats} kind="category" {limit} onpick={(k) => { tx.category = k; }} /></Section>{/if}
  {#if who.length > 1}<Section title="Merchants"><Bars items={who} kind="merchant" {limit} onpick={(k) => nav.show('merchant', k)} /></Section>{/if}
  {#if acc.length > 1}<Section title="Accounts"><Bars items={acc} kind="account" limit={5} onpick={(k) => { tx.account = k; }} /></Section>{/if}
{/if}
<style>
  .sum { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px 18px 8px; } header { display: flex; align-items: center; gap: 10px; min-height: 26px; } .n { margin-left: auto; } .post { color: var(--warn); font-weight: 600; }
  dl { display: grid; grid-template-columns: 1fr 1fr; margin: 8px 0 4px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; }
  footer { display: flex; align-items: center; justify-content: space-between; min-height: 46px; margin: 4px -8px 0; } .go { display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 10px; border-radius: 12px; color: var(--lamp-text); } .go .num { font-weight: 560; } .tb { margin-left: auto; } @media (hover: hover) { .go:hover { background: var(--press); } }
  table { width: 100%; border-collapse: collapse; font-size: .9375rem; margin: 6px 0; } th { text-align: left; font-weight: 550; color: var(--ink-2); } td { text-align: right; font-weight: 600; } td:first-of-type { color: var(--ink-2); font-weight: 500; } tr + tr { border-top: 1px solid var(--line); } th, td { padding: 8px 2px; }
</style>
