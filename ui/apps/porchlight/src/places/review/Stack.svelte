<script lang="ts">
  /** The card in hand and the edges behind it. */
  import { tick } from 'svelte';
  import FileCard from './FileCard.svelte';
  import State from '../../ui/State.svelte';
  import { count, money } from '../../lib/fmt';
  import type { Sit } from './sitting.svelte';
  let { sit, pads = false, card = $bindable() }: { sit: Sit; pads?: boolean; card?: ReturnType<typeof FileCard> } = $props();
  const groups = $derived(sit.groups), first = $derived(groups.find((g) => g.key === sit.at) ?? groups[0]), next = $derived(groups.filter((g) => g !== first)[0]), more = $derived(groups.length > 2);
  let p = $state(0), box = $state<HTMLElement>(), was: string | undefined;
  // The keyboard was on the card that left, or nowhere: the next card takes it.
  $effect(() => { const k = first?.key; if (was !== undefined && k !== was && box) { const b = box; void tick().then(() => setTimeout(() => { const a = document.activeElement; if (!a || a === document.body) (b.querySelector<HTMLElement>('.in .picks button') ?? b.querySelector<HTMLElement>('button'))?.focus({ preventScroll: true }); }, 0)); } was = k; });
  const on = $derived(first?.key);
  $effect(() => { void on; p = 0; });
</script>
{#if first}
  <div class="stack" bind:this={box} data-n={Math.min(3, groups.length)}>
    {#if more}<div class="edge" aria-hidden="true"></div>{/if}
    {#if next}<div class="next" inert aria-hidden="true" style="--p:{p}"><div class="veil"></div>{#key next.key}<FileCard g={next} {sit} top={false} {pads} />{/key}</div>{/if}
    {#key first.key + '|' + first.count}<div class="in"><FileCard bind:this={card} g={first} {sit} {pads} onprogress={(v) => { p = v; }} /></div>{/key}
  </div>
{:else}<div class="done"><State compact icon="check" title="All filed" />{#if sit.cleared.count}<p class="t-meta num">{count(sit.cleared.count)} filed · {money(sit.cleared.total)}</p>{/if}</div>{/if}
<style>
  .stack { position: relative; padding-bottom: 16px; } .edge { position: absolute; left: 28px; right: 28px; bottom: 0; height: 44px; border-radius: var(--r-l); background: var(--edge2); box-shadow: 0 1px 0 var(--line); }
  .next { position: absolute; inset: 0 0 8px; overflow: hidden; border-radius: var(--r-l); transform-origin: 50% 100%; scale: calc(.93 + .07 * var(--p)); background: var(--edge1); box-shadow: 0 1px 0 var(--line); } .next :global(.card) { box-shadow: none; min-height: 100%; } .veil { position: absolute; inset: 0; z-index: 1; background: var(--edge1); opacity: calc(1 - var(--p) * 1.6); pointer-events: none; }
  .stack[data-n='2'] { padding-bottom: 8px; } .stack[data-n='2'] .next { bottom: 0; } .stack[data-n='1'] { padding-bottom: 0; }
  .in { position: relative; animation: in var(--t3) var(--spring); } @keyframes in { from { translate: 0 8px; scale: .965; } }
  .done { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .done p { text-align: center; padding-bottom: 18px; margin-top: -12px; }
</style>
