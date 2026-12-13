<script lang="ts">
  /** Loading on a wide screen: the columns that are coming, at their size. */
  import Sk from '../../ui/Sk.svelte';
  import { layout } from '../../lib/layout.svelte';
  let { kind }: { kind: 'spending' | 'recurring' } = $props();
  const big = $derived(layout.w >= 3000), ultra = $derived(layout.cls === 'ultra'), cols = $derived(ultra ? (kind === 'spending' ? 4 : 3) : big ? 3 : 2);
  const n = $derived(Math.max(6, Math.floor((layout.h - 140) / 61)));
</script>
<div class="w {kind}" class:big class:ultra role="status" aria-label="Loading">
  <div class="c"><div class="card top" style="height:{kind === 'recurring' ? Math.round(layout.h * .62) : 340}px"><Sk w={80} h={14} /><Sk w={220} h={48} r={12} />{#if kind === 'spending'}<div class="bars">{#each [.95, .3, .56, .92, .38, .55, .48, .62, .42, .58, .74, .9] as h, i (i)}<Sk h={Math.round(200 * h)} r={6} />{/each}</div>{:else}<div class="grid">{#each { length: 35 } as _, i (i)}<Sk h={Math.max(40, Math.round((layout.h * .62 - 190) / 5))} r={10} />{/each}</div>{/if}</div><div class="card rest"></div></div>
  {#each { length: cols } as _, c (c)}<div class="c"><Sk w={120} h={18} /><div class="card rest">{#each { length: n } as _, i (i)}<div class="r"><Sk w={40} h={40} r={14} /><Sk w="{62 - ((i * 7 + c * 11) % 30)}%" h={15} /><Sk w={64} h={15} /></div>{/each}</div></div>{/each}
</div>
<style>
  .w { position: absolute; inset: 0; display: grid; grid-template-columns: minmax(0, 1.9fr) minmax(410px, .9fr) calc(var(--insp) - 24px); gap: 24px; padding: 18px 24px 20px 14px; overflow: hidden; }
  .big { grid-template-columns: minmax(0, 2.1fr) minmax(440px, .76fr) minmax(430px, .7fr) calc(var(--insp) - 24px); gap: 28px; } .recurring.ultra { grid-template-columns: minmax(0, 2.6fr) minmax(500px, .72fr) minmax(520px, .74fr) calc(var(--insp) - 24px); gap: 32px; } .spending.ultra { grid-template-columns: minmax(0, 2.5fr) minmax(500px, .74fr) minmax(460px, .6fr) minmax(460px, .6fr) calc(var(--insp) - 24px); gap: 32px; }
  .c { display: flex; flex-direction: column; gap: 14px; min-height: 0; min-width: 0; } .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .rest { flex: 1; min-height: 0; } .top { padding: 20px 24px; display: grid; gap: 10px; align-content: start; flex: none; }
  .bars { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 24px; align-items: end; height: 220px; padding: 0 20px; } .bars :global(.sk) { max-width: 46px; } .grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 8px; }
  .r { display: grid; grid-template-columns: 40px 1fr auto; gap: 14px; align-items: center; min-height: 61px; padding: 0 16px; }
</style>
