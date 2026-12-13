<script lang="ts">
  import Tri from '../ui/Tri.svelte';
  import UsualBar, { barTop } from '../ui/UsualBar.svelte';
  /** Where it went: categories with a bar and the usual as a notch. A difference is printed only when the month is outside its normal range. `fill`: rows share the height, the last line stays at the foot. */
  import { spending } from '@fm/data';
  import Tile from '../ui/Tile.svelte';
  import { app } from '../lib/app.svelte';
  import { nav } from '../lib/nav.svelte';
  import { cat } from '../lib/cats';
  import { money } from '../lib/fmt';
  let { month, limit = 6, fill = false }: { month: string; limit?: number; fill?: boolean } = $props();
  const cmp = $derived(spending(app.s).compare(month));
  const lines = $derived(cmp.lines.filter((l) => l.total > 0).slice(0, limit));
  const max = $derived(barTop(lines.map((l) => Math.max(l.total, (cat(l.key).open ? 0 : l.usual?.median) ?? 0))));
  const rest = $derived(cmp.lines.filter((l) => l.total > 0).slice(limit));
</script>
<ul class="cats" class:grow={fill} style={fill ? `grid-template-rows:repeat(${lines.length},minmax(0,1fr))` : ''}>
  {#each lines as l (l.key)}
    {@const c = cat(l.key)}
    {@const d = !c.open && l.usual && (l.state === 'over' || l.state === 'under') ? l.total - l.usual.median : null}
    <li><a href={nav.href('category', l.key)} title={!c.open && l.usual ? `Usual ${money(l.usual.median)}, ${money(l.usual.low)} to ${money(l.usual.high)}` : undefined}>
      <Tile node={l.key} size={36} />
      <span class="nm t-row">{c.label}</span>
      <span class="dl t-meta num" class:over={d !== null && l.state === 'over'}>{#if d !== null}<Tri up={d > 0} w={8} />{money(d, { sign: 'always' })}{:else if l.state === 'new' && !c.open}New{/if}</span>
      <span class="amt t-row num">{money(l.total)}</span>{#if l.usual && !c.open}<span class="sr">, usual {money(l.usual.median)}{d !== null ? (l.state === 'over' ? ', over' : ', under') : ''}</span>{/if}
      <span class="track"><UsualBar value={l.total} top={max} usual={c.open ? null : l.usual?.median} low={c.open ? null : l.usual?.low} high={c.open ? null : l.usual?.high} color="var(--c-{c.family})" open={c.open} /></span>
    </a></li>
  {/each}
</ul>
{#if rest.length}<a class="more t-meta" href={nav.href('spending')}><span>{rest.length} more</span><span class="num">{money(rest.reduce((a, l) => a + l.total, 0))}</span></a>{/if}
<style>
  .cats { padding: 6px 0; container-type: inline-size; }
  a { display: grid; grid-template-columns: 36px minmax(0, 1fr) auto auto; grid-template-rows: auto auto; column-gap: 12px; row-gap: 5px; align-items: center; padding: 9px 16px; min-height: 60px; } a :global(.tile) { grid-row: 1 / 3; }
  .nm { align-self: end; overflow-wrap: anywhere; } .amt { align-self: end; text-align: right; }
  .track { align-self: center; min-width: 40px; grid-column: 2 / 5; }
  .dl { display: inline-flex; align-items: center; gap: 4px; align-self: end; line-height: 1.5; } .grow { flex: 1; min-height: 0; display: grid; } .grow a { height: 100%; align-content: center; } .over { color: var(--lamp-text); font-weight: 620; }
  .more { display: flex; justify-content: space-between; min-height: 46px; padding: 12px 16px; border-top: 1px solid var(--line); } .more .num { color: var(--ink); font-weight: 600; }
  :global([data-big]) a { grid-template-columns: 36px minmax(0, 1fr) auto; grid-template-rows: none; } :global([data-big]) .nm { grid-column: 2 / -1; } :global([data-big]) .amt { grid-column: 3; grid-row: 2; } :global([data-big]) .dl { grid-column: 2; grid-row: 2; justify-self: start; } :global([data-big]) .track { grid-column: 2 / -1; grid-row: 3; }
  @container (max-width: 340px) { .track { grid-column: 2 / 4; } .amt { grid-column: 3 / 5; } .dl { grid-column: 4; grid-row: 2; align-self: center; line-height: 1; } }
  @media (hover: hover) { a:hover { background: var(--sunk); --row: var(--sunk); } }
</style>
