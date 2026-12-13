<script lang="ts">
  /** Cash flow in three lines: money in, money out by family on the same scale, and what that leaves. Opens the full page. */
  import { app } from '../../lib/app.svelte';
  import { money } from '../../lib/fmt';
  import Money from '../../ui/Money.svelte';
  import { flow, groupLabel, type Group } from './data';
  import FlowBars from './FlowBars.svelte';
  import { month } from '../../lib/month.svelte';
  let at = $state<string | null>(null);
  let { id: base, bars = true }: { id: string; bars?: boolean } = $props();
  const id = $derived(at ?? base);
  const f = $derived(flow(app.s, id));
  const max = $derived(Math.max(1, f.income + f.investment, f.spending));
  const segs = $derived((f.hub.kids ?? []).filter((g) => g.group !== 'save'));
  const gross = $derived(segs.reduce((a, g) => a + g.value, 0) || 1);
  const col = (g: string) => (g === 'open' ? 'var(--band-2)' : `var(--c-${g})`);
</script>
<div class="fp">
  <div class="l"><span class="t-meta">Income</span><b><Money v={f.income + f.investment} m="in.{id}" label="Income" /></b></div>
  <div class="t"><span class="in" style="width:{((f.income + f.investment) / max) * 100}%"></span></div>
  <div class="l"><span class="t-meta">Spent</span><b><Money v={f.spending} m="sp.{id}" label="Spent" /></b></div>
  <div class="t out" style="width:{(f.spending / max) * 100}%">{#each segs as g (g.id)}<span style="flex:{g.value / gross};background:{col(g.group)}" title="{g.group === 'hub' ? '' : groupLabel(g.group as Group)} {money(g.value)}"></span>{/each}</div>
  <div class="l net"><span class="t-meta">Net</span><b><Money v={f.net} m="net.{id}" sign="always" label="Net" /></b></div>
</div>
{#if bars}<div class="y"><FlowBars height={200} pad={16} focus={id} onpick={(m) => { month.value = m; }} bind:at /></div>{/if}
<style>
  .fp { padding: 12px 16px 12px; display: grid; gap: 6px; } .l { display: flex; justify-content: space-between; align-items: center; min-height: 26px; } b { font-weight: 640; font-size: 1.0625rem; letter-spacing: -.012em; }
  .t { display: flex; gap: 2px; height: 14px; border-radius: 5px; overflow: clip; margin-bottom: 4px; } .t span { min-width: 2px; } .in { background: var(--up); border-radius: 5px; } .net { border-top: 1px solid var(--line); padding-top: 8px; margin-top: 2px; } .y { border-top: 1px solid var(--line); padding-top: 6px; }
</style>
