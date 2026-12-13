<script lang="ts">
  /**
   * Columns whose number follows the width they get, not the device. `plan(w)` says which sections stand in which column.
   * On a wide screen they end on one line: a column named in `flex` gets the height it lacks (`extra`, for its chart), a nearly full one lets its last card reach the line, a `tail` column scrolls by itself.
   */
  import type { Snippet } from 'svelte';
  import { layout, rect } from '../../lib/layout.svelte';
  let { plan, gap = 16, extra = $bindable([]) }: { plan: (w: number) => { cols: Snippet[][]; widths?: string; flex?: readonly number[]; tail?: readonly number[] }; gap?: number; extra?: number[] } = $props();
  let W = $state(0), root = $state<HTMLElement>(), line = $state(0), full = $state.raw<readonly boolean[]>([]);
  /** Measured before the first paint, then followed. */
  function width(node: HTMLElement) { W = node.clientWidth; const ro = new ResizeObserver(() => { W = node.clientWidth; }); ro.observe(node); return { destroy: () => ro.disconnect() }; }
  const p = $derived(W ? plan(W) : { cols: [] as Snippet[][], widths: '', flex: undefined, tail: undefined });
  const REACH = 170, MOST = 780;
  function fit() {
    const body = root?.closest<HTMLElement>('.body'); if (!root || !body) return;
    const cols = [...root.children] as HTMLElement[], flex = p.flex ?? [];
    if (!(layout.wide || (layout.desk && cols.length > 2)) || cols.length < 2) { if (line) line = 0; if (full.length) full = []; if (extra.some(Boolean)) extra = []; return; }
    // The height each column would have by itself: its last section's end, less what was added.
    const own = cols.map((c, i) => { const kids = [...c.children] as HTMLElement[], g = gap * Math.max(0, kids.length - 1); return Math.round(kids.reduce((t, k, j) => t + (full[i] && j === kids.length - 1 ? natural(k) : k.offsetHeight), 0) + g - (extra[i] ?? 0)); });
    const avail = Math.round(body.clientHeight - (rect(root).top - rect(body).top + body.scrollTop) - 24);
    const tail = p.tail ?? [], to = Math.max(avail, ...own.filter((_, i) => !tail.includes(i))), ex = own.map((h, i) => (flex.includes(i) ? Math.min(MOST, Math.max(0, to - h)) : 0)), fu = own.map((h, i) => !flex.includes(i) && !tail.includes(i) && to - h > 1 && to - h <= REACH);
    if (ex.some((v, i) => Math.abs(v - (extra[i] ?? 0)) > 1) || ex.length !== extra.length) extra = ex;
    if (fu.some((v, i) => v !== full[i])) full = fu; if (line !== to) line = to;
  }
  const natural = (k: HTMLElement) => { const b = k.lastElementChild as HTMLElement | null; return !b ? k.offsetHeight : k.offsetHeight - b.offsetHeight + [...b.children].reduce((t, x) => t + (x as HTMLElement).offsetHeight, 0); };
  $effect(() => {
    void p; void layout.h; if (!root) return; let raf = 0; const go = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(fit); };
    const ro = new ResizeObserver(go); for (const c of root.children) { ro.observe(c); for (const k of c.children) ro.observe(k); } go();
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  });
</script>
<div class="cols" use:width bind:this={root} style="grid-template-columns:{p.widths ?? `repeat(${Math.max(1, p.cols.length)}, minmax(0, 1fr))`};--cg:{gap}px;--lh:{line}px">
  {#each p.cols as c, i (i)}<div class="col" class:full={full[i]} class:tail={!!line && p.tail?.includes(i)} class:scroll={!!line && p.tail?.includes(i)} class:hide-sb={!!line && p.tail?.includes(i)}>{#each c as sec, j (j)}{@render sec()}{/each}</div>{/each}
</div>
<style>
  .cols { display: grid; gap: calc(var(--cg) + 6px); align-items: start; min-width: 0; }
  .cols :global(.sr) { right: 0; }
  .col { display: flex; flex-direction: column; gap: var(--cg); min-width: 0; container-type: inline-size; }
  .col > :global(*) { flex: none; min-width: 0; }
  .tail { height: var(--lh); margin: 0 -6px; padding: 0 6px; border-radius: 0 0 20px 20px; }
  .full { min-height: var(--lh); } .full > :global(:last-child) { flex: 1; display: flex; flex-direction: column; } .full > :global(:last-child > :last-child) { flex: 1; }
  /* A card that reaches the line shares its spare height among its rows instead of ending in blank. */
  .full > :global(:last-child .body) { display: flex; flex-direction: column; } .full > :global(:last-child .fillrows) { flex: 1; display: flex; flex-direction: column; } .full > :global(:last-child .fillrows > *) { flex: 1 1 0; }
</style>
