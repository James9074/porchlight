<script lang="ts">
  /** Day-grouped transactions: sticky day headers with the day's total, repeats folded into one line. */
  import { slide } from 'svelte/transition';
  import { spending, totalOut, type SpendRow } from '@fm/data';
  import TxRow from './TxRow.svelte';
  import { byDay } from '../lib/runs';
  import { app } from '../lib/app.svelte';
  import { nav } from '../lib/nav.svelte';
  import { layout } from '../lib/layout.svelte';
  import { dayLabel, netText, count } from '../lib/fmt';
  let { rows, collapse = true, sticky = true, card = true, top = 0, whole = false, more = false, flat = false, account = true }: { /** Off on an account's own page. */ account?: boolean; rows: readonly SpendRow[]; collapse?: boolean; sticky?: boolean; card?: boolean; top?: number; /** Day totals are the day's own, even when the list stops part way. */ whole?: boolean; /** A last line to the full list. */ more?: boolean; /** Inside a card that already is the surface: day headers sit on it as quiet bands. */ flat?: boolean } = $props();
  const days = $derived(byDay(rows, collapse));
  const total = (d: { date: string; out: number }) => (whole ? totalOut(spending(app.s).rows({ range: d.date })) : d.out);
  /** The last day shown may stop part way: what is left of it. */
  const cut = $derived.by(() => { const d = whole ? days.at(-1) : undefined; if (!d) return null; const all = spending(app.s).rows({ range: d.date }), have = new Set(rows.filter((r) => r.date === d.date).map((r) => r.key)), rest = all.filter((r) => !have.has(r.key)); return rest.length ? { date: d.date, n: rest.length, out: totalOut(rest) } : null; });
  let open = $state.raw<ReadonlySet<string>>(new Set());
  const toggle = (k: string) => { const n = new Set(open); if (!n.delete(k)) n.add(k); open = n; };
</script>
<div class="txl" class:flat>
  {#each days as d (d.date)}
    <section aria-label={dayLabel(d.date, app.today)}>
      <h3 class="dh t-meta" class:sticky style="top:{top}px"><span>{dayLabel(d.date, app.today)}</span>{#if total(d)}<span class="num" class:in={total(d) < 0}>{netText(total(d))}</span>{/if}</h3>
      <div class="grp" class:card>
        {#each d.lines as l (l.key)}
          <div class="ln">
          {#if l.kind === 'row'}<TxRow row={l.row} {account} />
          {:else}
            <TxRow row={l.row} {account} run={{ count: l.rows.length, amount: l.amount, rows: l.rows }} expanded={open.has(l.key)} ontoggle={() => toggle(l.key)} />
            {#if open.has(l.key)}<div transition:slide={{ duration: layout.reduced ? 0 : 200 }}>{#each l.rows as r (r.key)}<TxRow row={r} {account} indent />{/each}</div>{/if}
          {/if}
          </div>
        {/each}
      </div>
    </section>
  {/each}
  {#if cut}<a class="cut t-row" href={nav.href('day', cut.date)}><span>{count(cut.n)} more</span><span class="num">{netText(cut.out)}</span></a>{/if}
  {#if more}<a class="all t-row" href={nav.href('transactions')}>All transactions</a>{/if}
</div>
<style>
  .cut { display: flex; justify-content: space-between; align-items: center; min-height: 48px; padding: 0 16px 0 68px; margin-top: -20px; padding-top: 20px; background: var(--surface); border-radius: 0 0 var(--r-l) var(--r-l); box-shadow: var(--e1); color: var(--ink-2); } .cut .num { color: var(--ink); } .in { color: var(--up); } @media (hover: hover) { .cut:hover { background: var(--sunk); } }
  .dh { display: flex; justify-content: space-between; padding: 14px 16px 7px; font-weight: 620; color: var(--ink-2); background: var(--ground); } section:first-child .dh { padding-top: 4px; }
  .flat .dh { padding: 8px 16px 7px; background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); } .flat section:first-child .dh { padding-top: 8px; box-shadow: 0 1px 0 var(--line); }
  .all { display: grid; place-items: center; min-height: 50px; margin-top: 10px; border-radius: var(--r-m); background: var(--press); } @media (hover: hover) { .all:hover { background: var(--line); } }
  .sticky { position: sticky; z-index: 2; }
  .grp.card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; }
  .ln + .ln { position: relative; } .ln + .ln::before { content: ''; position: absolute; z-index: 1; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); pointer-events: none; }
</style>
