<script lang="ts">
  /** The categories furthest from their usual month, either way, from one shared zero. */
  import Tile from '../../ui/Tile.svelte';
  import SignBar from '../../ui/SignBar.svelte';
  import Delta from '../../ui/Delta.svelte';
  import State from '../../ui/State.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money } from '../../lib/fmt';
  import { lines } from './data';
  let { month, limit = 8 }: { month: string; limit?: number } = $props();
  const list = $derived(lines(app.s, month).filter((l) => l.usual && l.delta !== null && Math.abs(l.delta) >= 1).sort((a, b) => Math.abs(b.delta!) - Math.abs(a.delta!)).slice(0, limit));
  const max = $derived(Math.max(1, ...list.map((l) => Math.abs(l.delta!))));
</script>
{#if list.length}<ul>{#each list as l (l.key)}<li><a href={nav.href('category', l.key)}><Tile node={l.key} size={36} /><span class="nm"><span class="t-row">{l.label}</span><span class="t-meta num">Usual {money(l.usual!.median)}</span></span><span class="b"><SignBar v={l.delta!} {max} plain /></span><Delta v={l.delta} good="none" /></a></li>{/each}</ul>{:else}<State compact icon="check" title="Nothing yet" />{/if}
<style>
  ul { container-type: inline-size; padding: 4px 0; } a { display: grid; grid-template-columns: 36px minmax(0, 1fr) minmax(60px, 110px) 92px; align-items: center; gap: 12px; min-height: 58px; padding: 7px 16px; } a > :global(:last-child) { justify-self: end; } .nm { display: grid; min-width: 0; } @container (max-width: 400px) { a { grid-template-columns: 36px minmax(0, 1fr) auto; } .b { display: none; } }
  @media (hover: hover) { a:hover { background: var(--sunk); } } a:focus-visible { outline-offset: -3px; border-radius: 16px; }
</style>
