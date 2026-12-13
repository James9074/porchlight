<script lang="ts">
  /** A category's purchases on one card. The category is known, so a row says who, when, and the account only when it is not the usual one. */
  import { slide } from 'svelte/transition';
  import type { SpendRow } from '@fm/data';
  import TxRow from '../../ui/TxRow.svelte';
  import { byDay } from '../../lib/runs';
  import { layout } from '../../lib/layout.svelte';
  let { rows }: { rows: readonly SpendRow[] } = $props();
  const lines = $derived(byDay(rows).flatMap((d) => d.lines));
  const usual = $derived.by(() => { const n = new Map<string, number>(); for (const r of rows) n.set(r.account, (n.get(r.account) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1])[0]?.[0]; });
  let open = $state.raw<ReadonlySet<string>>(new Set());
  const toggle = (k: string) => { const n = new Set(open); if (!n.delete(k)) n.add(k); open = n; };
</script>
<div class="ct">{#each lines as l (l.key)}<div class="ln">
  {#if l.kind === 'row'}<TxRow row={l.row} date inside account={l.row.account !== usual} />
  {:else}<TxRow row={l.row} date inside account={l.row.account !== usual} run={{ count: l.rows.length, amount: l.amount, rows: l.rows }} expanded={open.has(l.key)} ontoggle={() => toggle(l.key)} />{#if open.has(l.key)}<div transition:slide={{ duration: layout.reduced ? 0 : 200 }}>{#each l.rows as r (r.key)}<TxRow row={r} indent inside account={r.account !== usual} />{/each}</div>{/if}{/if}
</div>{/each}</div>
<style>
  .ct { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; }
  .ln + .ln { position: relative; } .ln + .ln::before { content: ''; position: absolute; z-index: 1; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); pointer-events: none; }
</style>
