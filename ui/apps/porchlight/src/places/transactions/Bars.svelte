<script lang="ts">
  /** A ranked list with bars to one scale. A press filters by the line, or opens it. */
  import Tile from '../../ui/Tile.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import { cat } from '../../lib/cats';
  import { money, count, maskName } from '../../lib/fmt';
  import { spending } from '@fm/data';
  import { app } from '../../lib/app.svelte';
  import { payee } from '../../lib/payee';
  import type { Part } from './store.svelte';
  let { items, kind, limit = 6, onpick }: { items: readonly Part[]; kind: 'category' | 'merchant' | 'account'; limit?: number; onpick: (key: string) => void } = $props();
  let all = $state(false);
  const list = $derived(all ? items.slice(0, 60) : items.slice(0, limit)), max = $derived(Math.max(1, items[0]?.total ?? 1));
  const rest = $derived(items.slice(limit));
  const node = (p: Part) => (spending(app.s).rows({ merchant: p.key, limit: 6 }).find((r) => r.cents > 0) ?? spending(app.s).rows({ merchant: p.key, limit: 1 })[0])?.node ?? 'uncategorized';
  const color = (p: Part) => (kind === 'category' ? `var(--c-${cat(p.key).family})` : kind === 'merchant' ? `var(--c-${cat(node(p)).family})` : 'var(--band-2)');
  const name = (p: Part) => (kind === 'merchant' ? maskName(payee(app.s, p.key, p.label), spending(app.s).rows({ merchant: p.key, limit: 1 })[0]?.person ?? false) : p.label);
</script>
<ul class="bars">
  {#each list as p (p.key)}
    <li><button class:tile={kind !== 'account'} onclick={() => onpick(p.key)}>
      {#if kind === 'category'}<Tile node={p.key} size={36} />{:else if kind === 'merchant'}<Avatar node={node(p)} name={p.label} person={spending(app.s).rows({ merchant: p.key, limit: 1 })[0]?.person ?? false} size={36} />{/if}
      <span class="nm t-row">{name(p)}{#if p.count > 1}<span class="x num">×{count(p.count)}</span>{/if}</span><span class="am t-row num">{money(p.total, { cents: p.total < 100 ? 'auto' : undefined })}</span>
      <span class="track"><span class:hatch={kind === 'category' ? cat(p.key).open : kind === 'merchant' && cat(node(p)).open} style="width:{(p.total / max) * 100}%;background-color:{color(p)}"></span></span>
    </button></li>
  {/each}
</ul>
{#if rest.length}<button class="more t-meta" onclick={() => { all = !all; }}><span>{all ? 'Fewer' : `${count(rest.length)} more`}</span>{#if !all}<span class="num">{money(rest.reduce((a, p) => a + p.total, 0))}</span>{/if}</button>{/if}
<style>
  .bars { padding: 6px 0; container-type: inline-size; } @container (max-width: 300px) { .x { display: none; } } button { width: 100%; } li button { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 5px 12px; padding: 8px 18px; min-height: 52px; align-content: center; text-align: left; } .tile { grid-template-columns: 36px minmax(0, 1fr) auto !important; } .tile :global(.tile) { grid-row: 1 / 3; align-self: center; }
  .track .hatch { background: repeating-linear-gradient(135deg, var(--band-2) 0 2.5px, color-mix(in srgb, var(--band-2) 48%, var(--surface)) 2.5px 5.5px); }
  .nm { overflow-wrap: anywhere; } .x { color: var(--ink-2); font-weight: 520; margin-left: 6px; } .track { grid-column: -3 / -1; height: 6px; border-radius: 5px; } .track span { display: block; height: 100%; min-width: 4px; border-radius: 5px; } .tile .track { grid-column: 2 / -1; }
  .more { display: flex; justify-content: space-between; align-items: center; min-height: 46px; padding: 0 18px; border-top: 1px solid var(--line); } .more .num { color: var(--ink); font-weight: 600; }
  @media (hover: hover) { button:hover { background: var(--sunk); } }
</style>
