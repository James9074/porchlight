<script lang="ts">
  /**
   * Cash flow on a narrow screen: money comes in from the right at the top, gathers into one trunk, and each part leaves to the right
   * at its own row. One scale throughout; every band ends at a full-width row that opens it. Small parts fold into Other until asked for.
   */
  import { size } from '@fm/kit';
  import { elbowIn, elbowOut } from './sankey';
  import Tile from '../ui/Tile.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { money, maskName } from '../lib/fmt';
  import { nav } from '../lib/nav.svelte';
  import { explain } from '../lib/explain.svelte';
  import { layout } from '../lib/layout.svelte';
  import type { Flow, FlowNode } from '../places/spending/data';
  let { flow, depth, most = 7 }: { flow: Flow; depth: 'group' | 'cat'; most?: number } = $props();
  let W = $state(340), hot = $state<string | null>(null), all = $state(false);
  const X0 = 2;
  const trunk = $derived(Math.max(76, Math.min(W > 560 ? 220 : 150, W * (W > 440 ? .33 : .26))));
  const k = $derived(trunk / Math.max(1, flow.total));
  const order = $derived.by(() => {
    const gs = flow.hub.kids ?? [], flat = depth === 'group' ? gs : gs.flatMap((g) => (g.group === 'save' || g.id === 'g:fees' ? [g] : g.kids ?? []));
    const spend = flat.filter((n) => n.group !== 'save'), save = flat.filter((n) => n.group === 'save');
    if (all || spend.length <= most + 1) return { rows: [...spend, ...save], rest: null as FlowNode | null, folded: spend.length > most + 1 };
    const keep = new Set([...spend].sort((a, b) => b.value - a.value).slice(0, most)), other = spend.filter((n) => !keep.has(n));
    const rest: FlowNode = { id: 'other', label: `${other.length} others`, value: Math.round(other.reduce((a, n) => a + n.value, 0) * 100) / 100, group: 'other', glyph: 'more' as never };
    return { rows: [...spend.filter((n) => keep.has(n)), rest, ...save], rest, folded: true };
  });
  const color = (n: FlowNode) => (n.group === 'in' ? 'var(--ink-3)' : n.group === 'draw' ? 'var(--lamp-mark)' : n.group === 'save' ? 'var(--up)' : n.group === 'open' || n.group === 'other' ? 'var(--band-2)' : `var(--c-${n.group})`);
  const rowH = (n: FlowNode) => Math.max((layout.coarse ? 54 : 50) * (layout.scale >= 1.4 ? layout.scale * .86 : 1), Math.ceil(n.value * k) + 14);
  const HUB = $derived(46 * Math.max(1, layout.scale * .9));
  interface R { n: FlowNode; y: number; h: number; a: number; b: number; d: string; kind: 'in' | 'out' }
  const geo = $derived.by(() => {
    const ins: R[] = [], outs: R[] = []; let y = 0, x = X0; const end = X0 + trunk + (W > 440 ? 34 : 26);
    const src = [...flow.sources].sort((a, b) => b.value - a.value);
    let h0 = 0; for (const n of src) h0 += rowH(n);
    const join = h0 + 18;
    for (const n of src) { const h = rowH(n), t = n.value * k, g = Math.min(1.25, t / 4); ins.push({ n, y, h, a: x + g, b: x + t - g, d: elbowIn(x + g, x + Math.max(t - g, g + .8), y + h / 2, join, end), kind: 'in' }); y += h; x += t; }
    const start = join + 12; let oy = join + HUB, bx = X0 + trunk;
    for (const n of order.rows) { const h = rowH(n), t = n.value * k, g = Math.min(1.25, t / 4); outs.push({ n, y: oy, h, a: bx - t + g, b: bx - g, d: elbowOut(bx - t + g, Math.max(bx - g, bx - t + g + .8), start, oy + h / 2, end), kind: 'out' }); oy += h; bx -= t; }
    return { ins, outs, join, start, end, H: oy + 4 };
  });
  const pct = (n: FlowNode) => { const p = (n.value / Math.max(1, flow.total)) * 100; return p < 1 ? '<1%' : Math.round(p) + '%'; };
  const href = (n: FlowNode): string | null => (n.key ? nav.href('category', n.key) : n.merchant ? nav.href('merchant', n.merchant) : n.group === 'save' || n.group === 'in' || n.group === 'draw' ? null : null);
  function key(e: KeyboardEvent) {
    const d = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0; if (!d) return; e.preventDefault();
    const els = [...(e.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[data-n]')], i = els.indexOf(document.activeElement as HTMLElement); els[Math.max(0, Math.min(els.length - 1, i + d))]?.focus();
  }
  let open = $state<string | null>(null);
</script>
{#snippet body(r: R)}
  {#if r.n.group === 'other'}<span class="dots" aria-hidden="true"><Icon name="more" size={20} /></span>{:else}<Tile glyph={r.n.group === 'open' ? undefined : r.n.glyph} node={r.n.group === 'open' ? r.n.key ?? 'uncategorized' : null} family={r.n.group === 'in' || r.n.group === 'draw' || r.n.group === 'save' ? 'money' : r.n.group === 'open' ? undefined : (r.n.group as never)} size={36} />{/if}
  <span class="mid"><span class="t-row">{maskName(r.n.label, r.n.person ?? false)}</span><span class="t-meta num">{pct(r.n)}</span></span>
  <span class="amt t-row num">{money(r.n.value)}</span>
{/snippet}
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<div class="sd" class:hot={hot !== null} style="height:{geo.H}px;--x:{geo.end + 4}px" use:size={(w) => { W = Math.max(260, w); }} onkeydown={key} role="group" aria-label="Where money came from and went">
  <svg width={W} height={geo.H} aria-hidden="true">
    {#each [...geo.ins, ...geo.outs] as r (r.n.id)}<g class="b" class:on={hot === r.n.id} style="--c:{color(r.n)}"><path class="rb" d={r.d} /><rect x={geo.end - 1} y={r.y + r.h / 2 - Math.max(1.5, (r.b - r.a) / 2)} width="4.5" height={Math.max(3, r.b - r.a)} rx="2" class="cap" /></g>{/each}
    <rect x={X0} y={geo.join} width={trunk} height="12" rx="4" fill="var(--ink)" />
  </svg>
  <div class="hub t-meta" style="top:{geo.join - 6}px"><span class="num">{flow.hub.label}</span><b class="num">{money(flow.total)}</b></div>
  {#each [...geo.ins, ...geo.outs] as r (r.n.id)}
    {@const u = href(r.n)}
    {#if u}<a data-n class="row" class:on={hot === r.n.id} href={u} style="top:{r.y}px;height:{r.h}px" onpointerenter={() => { hot = r.n.id; }} onpointerleave={() => { hot = null; }} onfocus={() => { hot = r.n.id; }} onblur={() => { hot = null; }}>{@render body(r)}</a>
    {:else}<button data-n class="row" class:on={hot === r.n.id} style="top:{r.y}px;height:{r.h}px" aria-pressed={r.n.group === 'other' ? undefined : open === r.n.id} aria-expanded={r.n.group === 'other' ? all : undefined} onpointerenter={() => { hot = r.n.id; }} onpointerleave={() => { hot = open; }} onfocus={() => { hot = r.n.id; }} onblur={() => { hot = open; }} onclick={(e) => { if (r.n.group === 'draw') { explain.open(`draw.${flow.id}`, e.currentTarget); return; } if (r.n.group === 'other') { all = true; hot = null; } else { open = open === r.n.id ? null : r.n.id; hot = open; } }}>{@render body(r)}</button>{/if}
  {/each}
</div>
{#if all && order.folded}<button class="less t-meta" onclick={() => { all = false; }}>Show fewer</button>{/if}
<style>
  .sd { position: relative; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; }
  .b { transition: opacity var(--t2); } .rb { fill: color-mix(in srgb, var(--c) 34%, var(--surface)); transition: fill var(--t2); } .cap { fill: var(--c); } .b.on .rb { fill: color-mix(in srgb, var(--c) 62%, var(--surface)); } .hot .b:not(.on) { opacity: .38; }
  .row { position: absolute; left: 0; right: 0; display: flex; align-items: center; gap: 10px; padding: 0 12px 0 calc(var(--x) + 5px); text-align: left; border-radius: 16px; }
  .mid { flex: 1 1 4rem; min-width: 0; display: grid; } .mid .t-row { overflow-wrap: anywhere; line-height: 1.18; } .amt { flex: none; }
  .row:focus-visible { outline-offset: -3px; }
  .dots { width: 36px; height: 36px; border-radius: 12px; display: grid; place-items: center; background: var(--press); color: var(--ink-2); flex: none; }
  .hub { position: absolute; left: calc(var(--x) + 6px); right: 12px; height: 24px; display: flex; align-items: center; justify-content: space-between; } .hub b { color: var(--ink); font-weight: 660; font-size: .9375rem; }
  .less { width: 100%; min-height: 46px; text-align: center; border-top: 1px solid var(--line); margin-top: 6px; }
  @container (max-width: 366px) { .row :global(.tile), .dots { display: none; } }
</style>
