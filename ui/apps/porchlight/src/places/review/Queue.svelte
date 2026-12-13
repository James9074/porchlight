<script lang="ts">
  /** The rest of the pile in size steps. The button files a merchant where it clearly belongs; the row brings it to the card. */
  import { tick } from 'svelte';
  import Tile from '../../ui/Tile.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { openPad } from '../../lib/edit.svelte';
  import { money, count, fmtDate, maskName } from '../../lib/fmt';
  import { fileGroup, type Sit } from './sitting.svelte';
  let { sit, first = null, cards = true }: { sit: Sit; /** The one in the card. */ first?: string | null; /** A press brings a merchant to the card; otherwise it opens the pad. */ cards?: boolean } = $props();
  const STEPS: readonly [number, string][] = [[200, 'Over $200'], [50, '$50 to $200'], [0, 'Under $50']];
  let cap = $state(60), box = $state<HTMLElement>();
  /** A row filed by key: the row that takes its place takes the focus. */
  function fileRow(e: MouseEvent, f: () => void) { const all = [...(box?.querySelectorAll<HTMLElement>('.yes') ?? [])], i = all.indexOf(e.currentTarget as HTMLElement); f(); if (i >= 0) void tick().then(() => { const now = box?.querySelectorAll<HTMLElement>('.yes'); now?.[Math.min(i, now.length - 1)]?.focus({ preventScroll: true }); }); }
  const rest = $derived(sit.groups.filter((g) => g.key !== first)), shown = $derived(rest.slice(0, cap));
  const parts = $derived.by(() => { const live = rest.filter((g) => !sit.isLater(g)), vis = new Set(shown.map((g) => g.key)); const make = (label: string, all: typeof rest) => ({ label, list: all.filter((g) => vis.has(g.key)), sum: all.reduce((a, g) => a + g.total, 0) }); return [...STEPS.map(([lo, label], i) => make(label, live.filter((g) => g.total >= lo && (i === 0 || g.total < STEPS[i - 1]![0])))), make('Later', rest.filter((g) => sit.isLater(g)))].filter((p) => p.list.length); });
</script>
<div class="q" bind:this={box}>
  {#each parts as p (p.label)}<h3 class="st t-meta num"><span>{p.label}</span><span>{money(p.sum)}</span></h3><ul>
    {#each p.list as g (g.key)}{@const o = sit.offer(g)}
      <li class="qr"><button class="qh" onclick={() => { if (cards) sit.at = g.key; else openPad(g.rows, (k) => fileGroup(sit, g, k)); }} aria-label="{maskName(g.name, g.person)}, {money(g.total)}, {count(g.count)}. {cards ? 'Review' : 'Choose a category'}"></button>
        <Tile node="uncategorized" name={g.person && app.hidden ? undefined : g.name} open size={40} />
        <span class="mid"><span class="t-row">{maskName(g.name, g.person)}</span><span class="t-meta num">{fmtDate(g.last)}{#if g.count > 1}<span class="x">×{count(g.count)}</span>{/if}</span></span>
        <span class="t-row num amt">{money(g.total, { cents: true })}</span>
        {#if o}<button class="yes" class:maybe={!o.sure} onclick={(e) => fileRow(e, () => fileGroup(sit, g, o.key, false))} aria-label="File {maskName(g.name, g.person)} as {cat(o.key).label}" style="--i:var(--i-{cat(o.key).family});--c:var(--c-{cat(o.key).family})">{cat(o.key).label}</button>{:else}<button class="yes none" onclick={() => openPad(g.rows, (k) => fileGroup(sit, g, k))} aria-label="Choose a category for {maskName(g.name, g.person)}">Choose</button>{/if}
      </li>{/each}
  </ul>{/each}
  {#if rest.length > cap}<button class="more t-meta num" onclick={() => { cap += 100; }}><span>{count(rest.length - cap)} more</span><span>{money(rest.slice(cap).reduce((a, g) => a + g.total, 0))}</span></button>{/if}
</div>
<style>
  .q { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; } .st { display: flex; justify-content: space-between; padding: 12px 16px 6px; font-weight: 620; } ul + .st { border-top: 1px solid var(--line); }
  .qr { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; padding: 7px 16px; min-height: 60px; } .qr + .qr::before { content: ''; position: absolute; top: 0; left: 68px; right: 16px; height: 1px; background: var(--line); }
  .qh { position: absolute; inset: 0; } .qh:focus-visible { outline-offset: -3px; } .mid { flex: 1 1 6rem; min-width: 0; display: grid; pointer-events: none; } .mid .t-row { overflow-wrap: anywhere; } .amt { pointer-events: none; } .x { color: var(--ink-2); margin-left: 6px; }
  .yes { position: relative; min-height: 44px; width: 110px; padding: 0 4px; line-height: 1.15; border-radius: 12px; font-weight: 620; font-size: .8125rem; letter-spacing: -.008em; text-align: center; color: var(--i); background: color-mix(in srgb, var(--c) 10%, var(--surface)); } .yes.maybe { background: none; border: 1.25px dashed color-mix(in srgb, var(--c) 70%, var(--surface)); } .yes.none { color: var(--ink-2); background: none; box-shadow: inset 0 0 0 1px var(--line-2); }
  .more { display: flex; justify-content: space-between; width: 100%; min-height: 48px; padding: 0 16px; align-items: center; border-top: 1px solid var(--line); }
  @media (hover: hover) { .qr:hover { background: var(--sunk); } .yes:hover { background: color-mix(in srgb, var(--c) 24%, var(--surface)); } .yes.none:hover { background: var(--line); } .more:hover { background: var(--sunk); } }
  @container (max-width: 340px) { .qr { column-gap: 9px; padding-left: 12px; } .qr + .qr::before { left: 61px; } .mid { flex-basis: 4.25rem; } .yes { width: 92px; font-size: .75rem; } }
  @media (pointer: fine) { .yes { min-height: 34px; } .qr { min-height: 54px; } }
</style>
