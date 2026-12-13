<script lang="ts">
  /** The stack: the card in hand, two edges behind it, what is left. `queue` lists the next few under it on wider screens. */
  import ReviewCard from './ReviewCard.svelte';
  import Tile from './Tile.svelte';
  import State from './State.svelte';
  import Btn from './Btn.svelte';
  import Blocks from './Blocks.svelte';
  import { tick } from 'svelte';
  import { openPad } from '../lib/edit.svelte';
  import { review } from '../lib/review.svelte';
  import { nav } from '../lib/nav.svelte';
  import { cat } from '../lib/cats';
  import { app } from '../lib/app.svelte';
  import { money, count, fmtDate, maskName } from '../lib/fmt';
  let { queue = 0, grouped = false, fill = false }: { queue?: number; /** The queue in size steps, each with its dollars. */ grouped?: boolean; /** The queue takes the height left and scrolls inside; progress is always drawn. */ fill?: boolean } = $props();
  const groups = $derived(review.groups);
  const first = $derived(groups.find((g) => g.key === review.at) ?? groups[0]);
  const rest = $derived(groups.filter((g) => g !== first));
  let p = $state(0);
  const top = $derived(first?.key);
  $effect(() => { void top; p = 0; });
  const cleared = $derived(review.cleared);
  const STEPS: readonly [number, string][] = [[200, 'Over $200'], [50, '$50 to $200'], [0, 'Under $50']];
  const shownRows = $derived(rest.slice(0, queue));
  /** Order is the sitting's own; a step is only a heading over the part it covers. */
  const groupsOf = $derived.by((): { label: string; list: typeof rest; sum: number; n: number }[] => {
    if (!grouped) return [{ label: '', list: shownRows, sum: 0, n: 0 }];
    const make = (label: string, list: typeof rest) => ({ label, list, sum: list.reduce((a, g) => a + g.total, 0), n: list.reduce((a, g) => a + g.count, 0) });
    const live = shownRows.filter((g) => !review.isLater(g));
    return [...STEPS.map(([lo, label], i) => make(label, live.filter((g) => g.total >= lo && (i === 0 || g.total < STEPS[i - 1]![0])))), make('Later', shownRows.filter((g) => review.isLater(g)))].filter((s) => s.list.length);
  });
  // The keyboard was on the card that left: the next card takes it.
  let box = $state<HTMLElement>(), was: string | undefined;
  $effect(() => { const k = first?.key; if (was !== undefined && k !== was && review.refocus) { review.refocus = false; void tick().then(() => (box?.querySelector<HTMLElement>('.in .picks button') ?? box?.querySelector<HTMLElement>('button'))?.focus({ preventScroll: true })); } was = k; });
  /** A row filed by key: the row that takes its place takes the focus. */
  function fileRow(e: MouseEvent, f: () => void) { const all = [...(box?.querySelectorAll<HTMLElement>('.yes') ?? [])], i = all.indexOf(e.currentTarget as HTMLElement); f(); if (i >= 0) void tick().then(() => { const now = box?.querySelectorAll<HTMLElement>('.yes'); now?.[Math.min(i, now.length - 1)]?.focus({ preventScroll: true }); }); }
</script>
<div class="rs" class:fill bind:this={box}>
{#if first}
  {#if fill}<div class="pg"><Blocks blocks={review.blocks} total={review.total} {cleared} left={review.left} now={first.key} /></div>{:else}<Blocks slim blocks={[]} total={review.total} {cleared} left={review.left} />{/if}
  <div class="stack" data-n={Math.min(3, groups.length)}>
    {#if rest[1]}<div class="edge e2" aria-hidden="true"></div>{/if}
    {#if rest[0]}<div class="next" inert aria-hidden="true" style="--p:{p}"><div class="veil"></div>{#key rest[0].key}<ReviewCard g={rest[0]} top={false} />{/key}</div>{/if}
    {#key first.key + '|' + first.count}<div class="in"><ReviewCard g={first} onprogress={(v) => { p = v; }} /></div>{/key}
  </div>
  {#if queue > 0 && rest.length}
    <div class="q" class:fill class:scroll={fill}>{#each groupsOf as st (st.label)}{#if st.label}<h3 class="st t-meta num"><span>{st.label}</span><span>{money(st.sum)}</span></h3>{/if}<ul>
      {#each st.list as g (g.key)}
        {@const o = review.offer(g)}
        <li class="qr"><button class="qh" onclick={() => { review.at = g.key; }} aria-label="{maskName(g.name, g.person)}, {money(g.total)}, {count(g.count)}. Review"></button>
          <Tile node="uncategorized" name={g.person && app.hidden ? undefined : g.name} open size={36} />
          <span class="mid"><span class="t-row">{maskName(g.name, g.person)}</span><span class="t-meta num">{fmtDate(g.last)}{#if g.count > 1}<span class="x">×{count(g.count)}</span>{/if}</span></span>
          <span class="t-row num amt">{money(g.total, { cents: true })}</span>
          {#if o}<button class="yes" class:maybe={!o.sure} onclick={(e) => fileRow(e, () => review.file(g, o.key, false))} aria-label="File {maskName(g.name, g.person)} as {cat(o.key).label}" style="--i:var(--i-{cat(o.key).family});--c:var(--c-{cat(o.key).family})">{cat(o.key).label}</button>{:else}<button class="yes none" onclick={() => openPad(g.rows, (k) => review.file(g, k, false))} aria-label="Choose a category for {maskName(g.name, g.person)}">Choose</button>{/if}
        </li>
      {/each}
    </ul>{/each}</div>
    {#if fill}<a class="qf" href={nav.href('review')}><span class="t-meta num">{count(rest.length)} more {rest.length === 1 ? 'merchant' : 'merchants'}</span><span class="t-row num">{money(rest.reduce((a, g) => a + g.total, 0))}</span></a>{/if}
  {/if}
{:else}
  <div class="done"><State compact icon="check" title="All filed" />{#if cleared.count}<p class="t-meta num">{count(cleared.count)} filed · {money(cleared.total)}</p>{/if}{#if review.canUndo}<div class="un"><Btn kind="quiet" onclick={() => review.undo()}>Undo</Btn></div>{/if}</div>
{/if}
</div>
<style>
  .rs.fill { flex: 1; min-height: 0; display: flex; flex-direction: column; } .rs.fill > :global(*) { flex: none; } .pg { margin-bottom: 14px; }
  .stack { position: relative; padding-bottom: 16px; }
  .edge { position: absolute; bottom: 0; height: 44px; border-radius: var(--r-l); box-shadow: 0 1px 0 var(--line); }
  .next { position: absolute; inset: 0 0 8px; overflow: hidden; border-radius: var(--r-l); transform-origin: 50% 100%; scale: calc(.93 + .07 * var(--p)); background: var(--edge1); box-shadow: 0 1px 0 var(--line); display: flex; flex-direction: column; justify-content: flex-start; } .next :global(.card) { box-shadow: none; flex: none; min-height: 100%; } .veil { position: absolute; inset: 0; z-index: 1; background: var(--edge1); opacity: calc(1 - var(--p) * 1.6); pointer-events: none; }
  .e2 { left: 28px; right: 28px; bottom: 0; background: var(--edge2); }
  .stack[data-n='2'] { padding-bottom: 8px; } .stack[data-n='2'] .next { bottom: 0; } .stack[data-n='1'] { padding-bottom: 0; }
  .in { position: relative; animation: in var(--t3) var(--spring); } @keyframes in { from { translate: 0 8px; scale: .965; } }
  .q { margin-top: 10px; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .q.fill { overflow: clip auto; border-radius: var(--r-l) var(--r-l) 0 0; scrollbar-width: none; } .qf { display: flex; align-items: center; justify-content: space-between; min-height: 47px; padding: 0 16px; background: var(--surface); border-top: 1px solid var(--line); border-radius: 0 0 var(--r-l) var(--r-l); box-shadow: var(--e1); } @media (hover: hover) { .qf:hover { background: var(--sunk); } }
  .q.fill { flex: 1; min-height: 0; } .st { position: sticky; top: 0; z-index: 2; display: flex; justify-content: space-between; padding: 8px 16px 7px 14px; font-weight: 620; background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); }
  .qr { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 11px; padding: 7px 14px 7px 14px; min-height: 56px; } .qr + .qr { box-shadow: 0 -1px 0 var(--line); }
  .qh { position: absolute; inset: 0; } .qh:focus-visible { outline-offset: -3px; } .mid { flex: 1 1 6rem; min-width: 0; display: grid; pointer-events: none; } .mid .t-row { overflow-wrap: anywhere; } .amt { pointer-events: none; } .x { margin-left: 7px; }
  .yes { position: relative; min-height: 44px; width: 110px; padding: 0 4px; line-height: 1.15; border-radius: 12px; font-weight: 620; font-size: .8125rem; letter-spacing: -.008em; text-align: center; color: var(--i); background: color-mix(in srgb, var(--c) 10%, var(--surface)); } .yes.maybe { background: none; border: 1.25px dashed color-mix(in srgb, var(--c) 70%, var(--surface)); } .yes.none { color: var(--ink-2); background: none; box-shadow: inset 0 0 0 1px var(--line-2); }
  @media (hover: hover) { .qr:hover { background: var(--sunk); } .yes:hover { background: color-mix(in srgb, var(--c) 24%, var(--surface)); } .yes.none:hover { background: var(--line); } }
  @media (pointer: fine) { .yes { min-height: 34px; } .qr { min-height: 52px; } }
  .q { container-type: inline-size; } @container (max-width: 350px) { .qr { column-gap: 8px; padding-inline: 12px; } .mid { flex-basis: 4.25rem; } .yes { width: 92px; font-size: .75rem; } }
  .done { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .un { display: grid; justify-items: center; padding-bottom: 10px; margin-top: -8px; } .done p { text-align: center; padding-bottom: 18px; margin-top: -12px; }
</style>
