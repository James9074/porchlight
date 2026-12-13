<script lang="ts">
  import Tri from '../../ui/Tri.svelte';
  import UsualBar, { barTop } from '../../ui/UsualBar.svelte';
  /** Category rows: the bar over its normal range, the usual as a notch, bills still expected as an outline. A difference is printed only outside the range. */
  import { flip } from 'svelte/animate';
  import Tile from '../../ui/Tile.svelte';
  import Seg from '../../ui/Seg.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { explain } from '../../lib/explain.svelte';
  import { money } from '../../lib/fmt';
  import { lines, sorted, grouped, usualText, type Line } from './data';
  import { view } from './view.svelte';
  let { month, limit = 0, sort = true, bar = true, max: cap = 0 }: { month: string; limit?: number; sort?: boolean; /** The order control sits elsewhere. */ bar?: boolean; max?: number } = $props();
  const all = $derived(lines(app.s, month));
  const pos = $derived(all.filter((l) => l.key !== 'refunds'));
  const refunds = $derived(all.find((l) => l.key === 'refunds'));
  const top = $derived(Math.max(cap, barTop(pos.map((l) => Math.max(l.total + l.expected, l.usual?.median ?? 0)))));
  const flat = $derived(sorted(pos, view.sort));
  const groups = $derived(view.sort === 'group' ? grouped(pos) : []);
  const here = (k: string) => nav.page?.page === 'category' && nav.page.arg === k.replace(/_/g, '--').replace(/[:/.]/g, '-');
  let more = $state(false);
  const list = $derived(limit && !more ? flat.slice(0, limit) : flat);
</script>
{#snippet row(l: Line)}
  <a class="row" class:sel={here(l.key)} href={nav.href('category', l.key)} data-explain="sp.{month}.{l.key}" aria-current={here(l.key) || undefined} title={layout.coarse ? undefined : usualText(app.s, month, l.key) || undefined} oncontextmenu={(e) => { e.preventDefault(); explain.open(`sp.${month}.${l.key}`, e.currentTarget); }}>
    <Tile node={l.key} size={36} />
    <span class="nm t-row">{l.label}</span>
    <span class="dl t-meta num" class:over={l.state === 'over'}>{#if l.delta !== null && (l.state === 'over' || l.state === 'under' || (view.sort === 'change' && Math.abs(l.delta) >= .5))}<Tri up={l.delta > 0} w={8} />{money(l.delta, { sign: 'always' })}{:else if l.state === 'new'}New{:else if l.expected > 0}<span class="ap">≈</span>{money(l.expected)}{/if}</span>
    <span class="amt t-row num">{money(l.total)}</span>{#if l.usual}<span class="sr">, usual {money(l.usual.median)}</span>{/if}
    <span class="track"><UsualBar value={l.total} {top} usual={l.usual?.median} low={l.usual?.low} high={l.usual?.high} expected={l.expected} color={l.group === 'open' ? 'var(--band-2)' : `var(--c-${l.group})`} open={l.group === 'open'} /></span>
  </a>
{/snippet}
{#if sort && bar}<div class="bar"><Seg label="Order" size="s" value={view.sort} onchange={(v) => { view.sort = v; }} options={[{ value: 'size', label: 'Amount' }, { value: 'group', label: 'Group' }, { value: 'change', label: 'Change', sr: 'Change from usual' }]} /></div>{/if}
{#if view.sort === 'group' && sort}
  {#each groups as g (g.g)}
    <div class="gh"><span class="dot" class:hatch={g.g === 'open'} style="--c:{g.g === 'open' ? 'var(--band-2)' : `var(--c-${g.g})`}"></span><h3 class="t-meta">{g.label}</h3><span class="t-meta num">{money(g.total)}{#if g.expected}<span class="ex">&nbsp;<span class="ap">≈</span>{money(g.expected)}</span>{/if}</span></div>
    <ul>{#each g.lines as l (l.key)}<li>{@render row(l)}</li>{/each}</ul>
  {/each}
{:else}
  <ul>{#each list as l (l.key)}<li animate:flip={{ duration: layout.reduced ? 0 : 220 }}>{@render row(l)}</li>{/each}</ul>
  {#if limit && flat.length > limit}<button class="more t-meta" aria-expanded={more} onclick={() => { more = !more; }}><span>{more ? 'Show fewer' : `${flat.length - limit} more`}</span>{#if !more}<span class="num">{money(flat.slice(limit).reduce((a, l) => a + l.total, 0))}</span>{/if}</button>{/if}
{/if}
{#if refunds && refunds.total !== 0 && !(limit && !more)}<a class="more t-meta" href={nav.href('category', 'refunds')}><span>Refunds</span><span class="num in">{money(-refunds.total, { sign: 'always' })}</span></a>{/if}
<style>
  ul { padding: 4px 0; container-type: inline-size; }
  .bar { padding: 12px 14px 4px; }
  .row { display: grid; grid-template-columns: 36px minmax(0, 1fr) auto auto; grid-template-rows: auto auto; column-gap: 12px; row-gap: 4px; align-items: center; padding: 8px 16px; min-height: 60px; } .row :global(.tile) { grid-row: 1 / 3; }
  .nm { align-self: end; overflow-wrap: anywhere; } .amt { align-self: end; text-align: right; }
  .track { align-self: center; min-width: 40px; grid-column: 2 / 5; }
  .dl { display: inline-flex; align-items: center; gap: 4px; align-self: end; line-height: 1.5; } .over { color: var(--lamp-text); font-weight: 640; }
  .sel { background: var(--lamp-tint); } .sel { --row: var(--lamp-tint); }
  .gh { display: flex; align-items: center; gap: 9px; padding: 14px 16px 2px; } .gh h3 { flex: 1; font-weight: 640; color: var(--ink); } .gh .num { font-weight: 640; color: var(--ink); } .gh .ex { color: var(--ink-2); font-weight: 520; } .gh:not(:first-of-type) { border-top: 1px solid var(--line); margin-top: 4px; }
  .dot.hatch { background: repeating-linear-gradient(135deg, var(--band-2) 0 2.5px, color-mix(in srgb, var(--band-2) 48%, var(--surface)) 2.5px 5.5px); }
  .dot { width: 10px; height: 10px; border-radius: 3.5px; background: var(--c); }
  .more { display: flex; justify-content: space-between; align-items: center; width: 100%; min-height: 46px; padding: 8px 16px; border-top: 1px solid var(--line); } .more .num { color: var(--ink); font-weight: 600; } .more .in { color: var(--up); }
  :global([data-big]) .row { grid-template-columns: 36px minmax(0, 1fr) auto; grid-template-rows: none; } :global([data-big]) .nm { grid-column: 2 / -1; } :global([data-big]) .amt { grid-column: 3; grid-row: 2; } :global([data-big]) .dl { grid-column: 2; grid-row: 2; justify-self: start; } :global([data-big]) .track { grid-column: 2 / -1; grid-row: 3; }
  @container (max-width: 340px) { .track { grid-column: 2 / 4; } .amt { grid-column: 3 / 5; } .dl { grid-column: 4; grid-row: 2; align-self: center; line-height: 1; } }
  @media (hover: hover) { .row:hover, .more:hover { background: var(--sunk); } .sel:hover { background: var(--lamp-tint); } .row:hover { --row: var(--sunk); } }
  .row:focus-visible, .more:focus-visible { outline-offset: -3px; border-radius: 16px; }
</style>
