<script lang="ts">
  /** A signed bar from a shared zero in the middle: more to the right, less to the left, length to scale. */
  let { v, max, plain = false }: { v: number; max: number; /** More is not better: spending. */ plain?: boolean } = $props();
  const w = $derived(Math.max(1.5, (Math.abs(v) / max) * 50));
</script>
<span class="sb" aria-hidden="true"><i class:neg={v < 0} class:plain style="width:{w}%"></i></span>
<style>.sb { position: relative; display: block; height: 10px; } .sb::before { content: ''; position: absolute; left: 50%; top: -4px; bottom: -4px; width: 1px; background: var(--line-2); } i { position: absolute; left: 50%; top: 1px; height: 8px; border-radius: 0 4px 4px 0; background: var(--up); } .plain { background: var(--lamp-mark); } .plain.neg { background: var(--band-2) !important; } .neg { left: auto; right: 50%; border-radius: 4px 0 0 4px; background: var(--down); }</style>
