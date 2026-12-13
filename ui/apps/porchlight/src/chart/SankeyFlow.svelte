<script lang="ts">
  /** Cash flow as a picture: downwards when narrow, across when wide, or the same as a table. */
  import { size } from '@fm/kit';
  import Down from './SankeyDown.svelte';
  import Across from './SankeyAcross.svelte';
  import { money, maskName } from '../lib/fmt';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import type { Flow, FlowNode } from '../places/spending/data';
  let { flow, depth, table = false, height = 520 }: { flow: Flow; depth: 'group' | 'cat'; table?: boolean; height?: number } = $props();
  let W = $state(0);
  const rows = $derived.by(() => { const out: { n: FlowNode; d: number }[] = []; for (const g of flow.hub.kids ?? []) { out.push({ n: g, d: 0 }); if (depth === 'cat') for (const c of g.kids ?? []) out.push({ n: c, d: 1 }); } return out; });
  const pct = (v: number) => { const p = (v / Math.max(1, flow.total)) * 100; return p < 1 ? '<1%' : Math.round(p) + '%'; };
</script>
<div use:size={(w) => { W = w; }}>
  {#if table}
    <table><thead><tr><th>From and to</th><th>Amount</th><th>Share</th></tr></thead><tbody>
      {#each flow.sources as n (n.id)}<tr><td>{n.label}</td><td class="num">{money(n.value, { cents: true })}</td><td class="num">{pct(n.value)}</td></tr>{/each}
      <tr class="sum"><td>Total</td><td class="num">{money(flow.total, { cents: true })}</td><td class="num">100%</td></tr>
      {#each rows as { n, d } (n.id)}<tr class:g={d === 0 && depth === 'cat'} class:c={d === 1}><td>{#if n.key}<a href={nav.href('category', n.key)}>{maskName(n.label, n.person ?? false)}</a>{:else}{n.label}{/if}</td><td class="num">{money(n.value, { cents: true })}</td><td class="num">{pct(n.value)}</td></tr>{/each}
    </tbody></table>
  {:else if W / layout.scale >= 680}<Across {flow} {depth} {height} />
  {:else if W > 0}<Down {flow} {depth} />
  {/if}
</div>
<style>
  table { width: 100%; border-collapse: collapse; font-size: .9375rem; max-width: 720px; } th { text-align: right; font-weight: 600; color: var(--ink-2); font-size: min(.8125rem, 17px); padding: 8px 0; } td { text-align: right; height: 44px; border-top: 1px solid var(--line); font-weight: 540; } th:first-child, td:first-child { text-align: left; } td a { display: inline-flex; align-items: center; min-height: 44px; } td a:hover { text-decoration: underline; text-underline-offset: 3px; } .g td, .sum td { font-weight: 680; } .c td:first-child { padding-left: 18px; } td:last-child { color: var(--ink-2); width: 68px; }
</style>
