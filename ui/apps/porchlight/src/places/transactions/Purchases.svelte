<script lang="ts">
  /** One merchant's rows: the name is already known, so the date leads. Same-day repeats fold. */
  import { accountName, type SpendRow } from '@fm/data';
  import Icon from '../../glyph/Icon.svelte';
  import { byDay } from '../../lib/runs';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { rowCat } from '../../lib/cats';
  import { txMoney, say, fmtDate } from '../../lib/fmt';
  let { rows }: { rows: readonly SpendRow[] } = $props();
  const days = $derived(byDay(rows));
  let open = $state.raw<ReadonlySet<string>>(new Set());
  const toggle = (k: string) => { const n = new Set(open); if (!n.delete(k)) n.add(k); open = n; };
  const day = (d: string) => fmtDate(d, 'wd') + ', ' + fmtDate(d, d.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'mdy');
</script>
{#snippet line(r: SpendRow, sub = false)}{@const c = rowCat(r)}
  <div class="p" class:sub class:here={nav.isDetail('tx', r.key)} data-tx={r.key}><button class="hit" onclick={() => nav.show('tx', r.key)} aria-label="{fmtDate(r.date)}, {say(r.amount)}, {c.label}"></button><span class="dot" class:open={c.open} style="--c:var(--c-{c.family})"></span><span class="m"><span class="t-row num">{sub ? accountName(app.s, r.account).short : day(r.date)}</span>{#if !sub}<span class="t-meta">{accountName(app.s, r.account).short} · {c.label}</span>{/if}</span><span class="t-row num a" class:in={r.amount > 0}>{txMoney(r.amount)}</span></div>
{/snippet}
<div class="ps">{#each days as d (d.date)}{#each d.lines as l (l.key)}
  {#if l.kind === 'row'}{@render line(l.row)}
  {:else}{@const c = rowCat(l.row)}<div class="p"><button class="hit" onclick={() => toggle(l.key)} aria-expanded={open.has(l.key)} aria-label="{fmtDate(d.date)}, {l.rows.length} purchases, {say(l.amount)}"></button><span class="dot" class:open={c.open} style="--c:var(--c-{c.family})"></span><span class="m"><span class="t-row num">{day(d.date)}<span class="x">×{l.rows.length}<span class="chev" class:up={open.has(l.key)}><Icon name="chevD" size={14} w={2.5} /></span></span></span><span class="t-meta">{accountName(app.s, l.row.account).short} · {c.label}</span></span><span class="t-row num a">{txMoney(l.amount)}</span></div>
    {#if open.has(l.key)}{#each l.rows as r (r.key)}{@render line(r, true)}{/each}{/if}{/if}
{/each}{/each}</div>
<style>
  .p { position: relative; display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 6px 16px; } .sub { min-height: 46px; padding-left: 40px; } .p + .p::before { content: ''; position: absolute; top: 0; left: 16px; right: 16px; height: 1px; background: var(--line); }
  .hit { position: absolute; inset: 0; } .hit:focus-visible { outline-offset: -3px; border-radius: 14px; } .dot { width: 10px; height: 10px; border-radius: 4px; background: var(--c); flex: none; } .dot.open { background: none; border: 1.75px dashed var(--band-2); }
  .m { flex: 1; min-width: 0; display: grid; pointer-events: none; } .x { color: var(--ink-2); font-weight: 520; margin-left: 6px; } .a { pointer-events: none; } .in { color: var(--up); } .x { display: inline-flex; align-items: center; gap: 3px; vertical-align: -1px; } .chev { color: var(--ink-3); pointer-events: none; transition: rotate var(--t2) var(--ease); } .up { rotate: 180deg; } .here { background: var(--lamp-tint); }
  @media (hover: hover) { .p:hover:not(.here) { background: var(--sunk); } }
</style>
