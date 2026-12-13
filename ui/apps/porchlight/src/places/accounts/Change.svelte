<script lang="ts">
  /** What changed over the chart's range, on the chart's own basis. Parts add up to the total, and the total is the one over the line. */
  import SignBar from '../../ui/SignBar.svelte';
  import Delta from '../../ui/Delta.svelte';
  import { app } from '../../lib/app.svelte';
  import { acc } from './state.svelte';
  import { moveOf } from './change';
  const m = $derived(moveOf(app.s, acc.range)), rows = $derived(m?.rows ?? []);
  const sizes = $derived(rows.map((r) => Math.abs(r.v)).sort((a, b) => b - a)), max = $derived(Math.max(1, sizes[0] ?? 1)), bars = $derived(sizes.length > 1 && sizes[0]! / Math.max(1, sizes[1]!) < 20);
</script>
{#if m}
  <div class="ch">
    {#each rows as r (r.key)}<div class="r" class:bars><span class="t-row">{r.label}</span>{#if bars}<SignBar v={r.v} {max} />{/if}<Delta v={r.v} good="none" /></div>{/each}
    <div class="r sum"><span class="t-row">All</span><Delta v={m.total} good="none" /></div>
  </div>
{/if}
<style>
  .r { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 14px; min-height: 54px; padding: 8px 16px; } .r + .r { border-top: 1px solid var(--line); } .bars { grid-template-columns: minmax(0, 1fr) 120px 112px; } .bars > :global(:last-child) { justify-self: end; } .sum .t-row { font-weight: 680; }
  :global([data-big]) .bars { grid-template-columns: minmax(0, 1fr) auto; } :global([data-big]) .bars > :global(:nth-child(2)) { display: none; }
</style>
