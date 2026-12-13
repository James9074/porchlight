<script lang="ts">
  /** The sitting as blocks, one per merchant, as wide as its dollars. Empty until something is filed; then it fills from the left. */
  import { money, count } from '../lib/fmt';
  import type { Snippet } from 'svelte';
  interface B { key: string; name: string; total: number; done: boolean }
  let { blocks, total, cleared, left, now = null, slim = false, end }: { blocks: readonly B[]; total: number; cleared: { count: number; total: number }; left: { count: number; total: number }; now?: string | null; /** One line, no labels. */ slim?: boolean; end?: Snippet } = $props();
  const t = $derived(total || 1);
  /** What is done first, so the filled part is one run from the left. */
  const bs = $derived([...blocks.filter((b) => b.done), ...blocks.filter((b) => !b.done)]);
  const head = $derived(bs.filter((b) => b.total / t >= .012)), tail = $derived(bs.filter((b) => b.total / t < .012));
  const ts = $derived(tail.reduce((a, b) => a + b.total, 0)), td = $derived(tail.reduce((a, b) => a + (b.done ? b.total : 0), 0));
</script>
{#if slim}<div class="slim" role="img" aria-label="{money(cleared.total)} of {money(total)} filed"><span style="scale:{Math.min(1, cleared.total / t)} 1"></span></div>
{:else}<div class="prog">
  <div class="blocks" role="img" aria-label="{money(cleared.total)} of {money(total)} filed">{#each head as b (b.key)}<span class="b" class:done={b.done} class:now={b.key === now && !b.done} style="flex-grow:{Math.max(1, b.total)}"></span>{/each}{#if tail.length}<span class="b tail" style="flex-grow:{Math.max(1, ts)}"><span class="part" style="scale:{ts ? td / ts : 0} 1"></span></span>{/if}</div>
  <div class="pl t-meta num"><span><b>{money(cleared.total)}</b> of {money(total)}</span><span>{@render end?.()}{count(left.count)} left</span></div>
</div>{/if}
<style>
  .slim { height: 4px; border-radius: 4px; background: var(--press); overflow: hidden; margin: 0 4px 10px; } .slim span { display: block; height: 100%; background: var(--lamp-mark); transform-origin: left; border-radius: 4px; transition: scale 480ms var(--ease); }
  .blocks { display: flex; gap: 2px; height: 12px; }
  .b { flex: 1 1 0; min-width: 3px; border-radius: 2px; box-shadow: inset 0 0 0 1.5px var(--band-2); transition: background var(--t3); } .b:first-child { border-radius: 6px 2px 2px 6px; } .b:last-child { border-radius: 2px 6px 6px 2px; } .b:only-child { border-radius: 6px; }
  .b.now { box-shadow: inset 0 0 0 2px var(--lamp-mark); } .b.done { background: var(--lamp-mark); box-shadow: none; }
  .tail { position: relative; overflow: clip; } .part { position: absolute; inset: 0; background: var(--lamp-mark); transform-origin: left; transition: scale 480ms var(--ease); }
  .pl { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; padding: 7px 2px 0; } b { font-weight: 640; color: var(--ink); }
</style>
