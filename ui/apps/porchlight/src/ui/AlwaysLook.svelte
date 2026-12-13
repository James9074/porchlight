<script lang="ts" module>
  import type { RulePreview } from '@fm/data';
  export interface LookAt { name: string; category: string; preview: RulePreview; rows: number; total: number }
</script>
<script lang="ts">
  /** What "Always" would file, month by month. */
  import Sheet from './Sheet.svelte';
  import Tile from './Tile.svelte';
  import { cat } from '../lib/cats';
  import { count, fmtDate, money } from '../lib/fmt';
  let { at, onclose }: { at: LookAt; onclose: () => void } = $props();
  const ms = $derived(at.preview.months.filter((m) => m.count));
  const max = $derived(Math.max(1, ...ms.map((m) => m.total)));
</script>
<Sheet title="Always {cat(at.category).label}" {onclose} width={420}>
  <div class="hd"><Tile node={at.category} size={44} /><div><p class="t-row">{at.name}</p><p class="t-meta num">{count(at.rows)} {at.rows === 1 ? 'purchase' : 'purchases'} · {money(at.total, { cents: 'auto' })}</p></div></div>
  <ul style="--c:var(--c-{cat(at.category).family})">{#each [...ms].reverse() as m (m.month)}<li><span class="t-row">{fmtDate(m.month + '-01', 'my')}</span><span class="tr"><span style="width:{Math.max(2, (m.total / max) * 100)}%"></span></span><span class="t-meta num">×{count(m.count)}</span><span class="t-row num">{money(m.total, { cents: 'auto' })}</span></li>{/each}</ul>
</Sheet>
<style>
  .hd { display: flex; align-items: center; gap: 12px; padding: 4px 0 12px; } .hd > div { min-width: 0; }
  li { display: grid; grid-template-columns: 5rem 1fr auto 5.5rem; align-items: center; gap: 10px; min-height: 46px; border-top: 1px solid var(--line); } li > :last-child { text-align: right; }
  .tr { height: 8px; } .tr span { display: block; height: 100%; border-radius: 4px; background: var(--c); }
</style>
