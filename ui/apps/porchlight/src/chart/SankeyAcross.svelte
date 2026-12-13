<script lang="ts">
  /**
   * Cash flow on a wide screen: sources → money → families → categories. Flat tints in the category colors, one true scale,
   * every label printed level with its node: a node never takes less room than its label. A family of one goes straight across.
   * The picture fits the height it is given: the smallest categories of a family fold into one when there is no room for them. Pointing at anything lights its path;
   * arrows walk the nodes; Enter or a press opens.
   */
  import { size } from '@fm/kit';
  import { fit, place, ribbon, type Placed, type Link } from './sankey';
  import Glyph from '../glyph/Glyph.svelte';
  import { money, maskName } from '../lib/fmt';
  import { nav } from '../lib/nav.svelte';
  import { explain } from '../lib/explain.svelte';
  import { layout } from '../lib/layout.svelte';
  import type { Flow, FlowNode } from '../places/spending/data';
  let { flow, depth, height = 520 }: { flow: Flow; depth: 'group' | 'cat'; height?: number } = $props();
  let W = $state(900), hot = $state<string | null>(null);
  const NW = $derived(W > 1100 ? 14 : 11);
  const pitch = $derived(layout.coarse ? 44 : (height < 640 ? 23 : height < 900 ? 24 : 25) * layout.scale);
  const cut = (g: FlowNode): FlowNode => { if (depth === 'group' || !g.kids?.length) return { ...g, kids: undefined }; if (g.kids.length === 1) return { ...g.kids[0]!, id: g.id, kids: undefined }; return { ...g, kids: g.kids.map((c) => ({ ...c, kids: undefined })) }; };
  const full = $derived((flow.hub.kids ?? []).map(cut));
  const need = (gs: readonly FlowNode[]) => gs.reduce((a, g) => a + (g.kids?.length ? Math.max(pitch, g.kids.length * (pitch + 1)) + 4 + head(g, 1) : pitch), 0) + gap(1) * (gs.length - 1);
  /** A family's name and sum stand above its node, clear of the family before it. */
  const head = (n: { kids?: readonly unknown[] }, d: number) => (d === 1 && (n.kids?.length ?? 0) > 1 ? 22 * Math.max(1, layout.scale) : 0);
  /** Room for the bands to have body. */
  const air = $derived(height < 640 ? 26 : height * .1);
  const tree = $derived.by((): FlowNode => {
    let gs: FlowNode[] = full.map((g) => ({ ...g, kids: g.kids ? [...g.kids] : undefined }));
    let hard = false;
    for (let guard = 0; guard < 40 && need(gs) > height - air; guard++) {
      let best = -1, bv = Infinity; gs.forEach((g, i) => { if (!g.kids || g.kids.length < (hard ? 2 : 3)) return; const t = [...g.kids].sort((a, b) => a.value - b.value), v = t[0]!.value + t[1]!.value; if (v < bv) { bv = v; best = i; } });
      if (best >= 0) {
        const g = gs[best]!, t = [...g.kids!].sort((a, b) => b.value - a.value), tail = t.splice(-2), n = tail.reduce((a, x) => a + (x.folded ?? 1), 0);
        const one: FlowNode = { id: g.id + ':rest', label: `${n} others`, value: tail.reduce((a, x) => a + x.value, 0), group: g.group, glyph: g.glyph, folded: n };
        gs[best] = t.length ? { ...g, kids: [...t, one] } : { ...g, kids: undefined };
      } else if (!hard) hard = true;
      else {
        // Families of one: the two smallest become one line.
        const small = gs.map((g, i) => ({ g, i })).filter((x) => x.g.group !== 'save').sort((a, b) => a.g.value - b.g.value).slice(0, 2); if (small.length < 2 || gs.length < 5) break;
        const n = small.reduce((a, x) => a + (x.g.folded ?? 1), 0), one: FlowNode = { id: 'g:rest', label: `${n} others`, value: small.reduce((a, x) => a + x.g.value, 0), group: 'other', glyph: 'tag', folded: n };
        gs = [...gs.filter((g) => !small.some((x) => x.g === g)), one];
      }
    }
    return { ...flow.hub, kids: gs };
  });
  const min = (d: number, leaf: boolean) => (leaf ? pitch : d === 1 ? (layout.coarse ? 28 : pitch) : 0);
  const gap = (d: number) => (d === 1 ? (depth === 'group' ? 8 : height < 700 ? 4 : 7) : 1);
  const H = $derived(Math.max(height, Math.round(need(tree.kids ?? []) + 40)));
  const cols = $derived(depth === 'group' ? 2 : 3);
  const em = $derived(7.9 * layout.scale);
  /** The sides are as wide as their longest label, so the picture starts and ends at the card's edge. */
  const gut = $derived(Math.ceil(Math.max(...[...(tree.kids ?? []), ...(tree.kids ?? []).flatMap((g) => g.kids ?? [])].filter((n) => !n.kids?.length).map((n) => (n.label.length + money(n.value).length + 5) * em + 52), 150)));
  const src = $derived(Math.ceil(Math.max(...flow.sources.map((n) => Math.max(n.label.length, money(n.value).length) * em + 14), 80)));
  const xs = $derived.by(() => { const span = W - gut - src - NW, step = span / cols; return Array.from({ length: cols }, (_, i) => src + step * (i + 1) * (cols === 3 ? [.9, .99, 1][i]! : 1)); });
  const scale = $derived(fit(tree, H, min, gap, head));
  const right = $derived(place<FlowNode>(tree, scale.k, min, gap, xs, Math.max(0, (H - scale.need) / 2), NW, xs[cols - 1], head));
  const hub = $derived(right.nodes[0]!);
  const left = $derived.by(() => {
    const ss = flow.sources, mn = layout.coarse ? 44 : 42, g = 14, slots = ss.map((s) => Math.max(mn, s.value * scale.k)), need = slots.reduce((a, b) => a + b, 0) + g * (ss.length - 1);
    let y = Math.max(0, Math.min(H - need, hub.y + hub.h / 2 - need / 2)), a = hub.y; const nodes: Placed<FlowNode>[] = [], links: Link[] = [];
    ss.forEach((s, i) => { const h = Math.max(1.5, s.value * scale.k), slot = slots[i]!; nodes.push({ node: s, depth: -1, x: src, y: y + (slot - h) / 2, h, slot, slotY: y, parent: null }); links.push({ id: s.id + '>hub', from: s.id, to: 'hub', x0: src + NW, x1: hub.x, a0: y + (slot - h) / 2, a1: y + (slot + h) / 2, b0: a, b1: a + s.value * scale.k }); a += s.value * scale.k; y += slot + g; });
    return { nodes, links };
  });
  const nodes = $derived([...left.nodes, ...right.nodes]), links = $derived([...left.links, ...right.links]);
  const byId = $derived(new Map(nodes.map((n) => [n.node.id, n])));
  /** How high a family's first band climbs under the family's label, which starts at the node and runs to the right. */
  const crest = (n: Placed<FlowNode>): number => {
    const l = right.links.find((k) => k.from === n.node.id); if (!l || l.b0 >= l.a0) return n.y;
    const end = n.x + (n.node.label.length + money(n.node.value).length + 1) * em + 8, m = (l.x0 + l.x1) / 2; let y = n.y;
    for (let t = 0; t <= 1; t += .04) { const u = 1 - t, x = u * u * u * l.x0 + 3 * u * t * m + t * t * t * l.x1; if (x > end) break; y = Math.min(y, (u * u * u + 3 * u * u * t) * l.a0 + (3 * u * t * t + t * t * t) * l.b0); }
    return y;
  };
  const isLeaf = (n: Placed<FlowNode>) => n.depth > 0 && !n.node.kids?.length;
  const shown = (n: Placed<FlowNode>) => n.depth !== 0 && (n.depth !== 1 || isLeaf(n) || (n.node.kids?.length ?? 0) > 1);
  const color = (n: FlowNode) => (n.group === 'hub' ? 'var(--ink)' : n.group === 'in' ? 'var(--ink-3)' : n.group === 'draw' ? 'var(--lamp-mark)' : n.group === 'save' ? 'var(--up)' : n.group === 'open' || n.group === 'other' ? 'var(--band-2)' : `var(--c-${n.group})`);
  const lit = $derived.by(() => {
    if (!hot) return null; const me = byId.get(hot); if (!me) return null; const s = new Set<string>([hot]);
    if (hot === 'hub') return new Set(nodes.filter((n) => n.depth <= 1).map((n) => n.node.id));
    s.add('hub'); let p = me.parent; while (p && p !== 'hub') { s.add(p); p = byId.get(p)?.parent ?? null; }
    for (const n of right.nodes) if (n.parent && s.has(n.parent) && n.parent !== 'hub' && (n.parent === hot || s.has(n.node.id))) s.add(n.node.id);
    return s;
  });
  const litLink = (l: Link) => !lit || (hot === 'hub' ? byId.get(l.to)!.depth <= 1 : l.from === hot || l.to === hot || (lit.has(l.from) && lit.has(l.to) && byId.get(l.from)!.depth >= 0 && byId.get(hot!)!.depth > 0));
  const href = (n: FlowNode): string | null => (n.folded ? null : n.merchant ? nav.href('merchant', n.merchant) : n.key ? nav.href('category', n.key) : null);
  const pct = (n: FlowNode) => { const p = (n.value / Math.max(1, flow.total)) * 100; return p < 1 ? '<1%' : Math.round(p) + '%'; };
  function key(e: KeyboardEvent) {
    const el = (document.activeElement as HTMLElement | null)?.dataset.n; if (!el || !/^Arrow/.test(e.key)) return; const me = byId.get(el); if (!me) return; e.preventDefault();
    const vis = nodes.filter(shown), same = vis.filter((n) => (isLeaf(me) ? isLeaf(n) : n.depth === me.depth && !isLeaf(n))).sort((a, b) => a.y - b.y), i = same.indexOf(me); let to: Placed<FlowNode> | undefined;
    const big = (xs: Placed<FlowNode>[]) => [...xs].sort((a, b) => b.h - a.h)[0];
    if (e.key === 'ArrowDown') to = same[i + 1]; else if (e.key === 'ArrowUp') to = same[i - 1];
    else if (e.key === 'ArrowRight') to = me.depth === -1 ? big(vis.filter((n) => n.depth >= 1)) : big(vis.filter((n) => n.parent === el));
    else { const p = me.parent ? byId.get(me.parent) : undefined; to = me.depth === -1 ? undefined : p && shown(p) ? p : big(left.nodes); }
    if (to) (e.currentTarget as HTMLElement).querySelector<HTMLElement>(`[data-n="${CSS.escape(to.node.id)}"]`)?.focus();
  }
  function over(e: PointerEvent) { const id = document.elementFromPoint(e.clientX, e.clientY)?.closest<SVGElement>('[data-h]')?.dataset.h; hot = id ?? null; }
</script>
<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<div class="sk" class:hot={!!lit} style="height:{H}px" use:size={(w) => { W = Math.max(480, w); }} onkeydown={key} role="group" aria-label="Where money came from and went">
  <svg width={W} height={H} aria-hidden="true" onpointermove={over} onpointerdown={over} onpointerleave={() => { hot = null; }}>
    {#each links as l (l.id)}{@const t = byId.get(l.from)!.depth === -1 ? byId.get(l.from)!.node : byId.get(l.to)!.node}<path class="rb" class:off={!litLink(l)} class:on={lit && litLink(l)} data-h={t.id} d={ribbon(l)} style="--c:{color(t)}" />{/each}
    {#each nodes as n (n.node.id)}<rect class="nd" class:off={lit && !lit.has(n.node.id)} data-h={n.node.id} x={n.x} y={n.y} width={NW} height={n.h} rx={Math.min(4, n.h / 2)} style="fill:{color(n.node)}" />{/each}
  </svg>
  <div class="hl" class:off={lit && !lit.has('hub')} style="left:{hub.x + NW / 2}px;top:{hub.y - 8}px"><span class="nm">{flow.hub.label}</span><span class="am num">{money(flow.total)}</span></div>
  {#each nodes.filter(shown) as n (n.node.id)}
    {@const u = href(n.node)}
    {@const leaf = isLeaf(n)}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <svelte:element this={u ? 'a' : 'button'} href={u ?? undefined} data-n={n.node.id} class="lb" class:src={n.depth === -1} class:fam={n.depth === 1 && !leaf} class:leaf class:off={lit && !lit.has(n.node.id)} style="{n.depth === -1 ? `right:${W - n.x + 2}px;max-width:${src - 4}px` : leaf ? `left:${n.x + NW + 4}px` : `left:${n.x}px`};top:{leaf || n.depth === -1 ? n.y + n.h / 2 : crest(n) - 4}px;height:{leaf ? Math.min(Math.max(24, pitch), 44) : n.depth === -1 ? Math.max(layout.coarse ? 44 : 26, Math.min(n.slot, 46)) : 24}px" onpointerenter={() => { hot = n.node.id; }} onpointerleave={() => { hot = null; }} onfocus={() => { hot = n.node.id; }} onblur={() => { hot = null; }} onclick={(e: MouseEvent & { currentTarget: HTMLElement }) => { if (n.node.group === 'draw') explain.open(`draw.${flow.id}`, e.currentTarget); }}>
      {#if leaf}<span class="gl" style="color:{n.node.group === 'open' ? 'var(--ink-2)' : n.node.group === 'save' ? 'var(--up)' : `var(--i-${n.node.group})`}"><Glyph name={n.node.glyph} size={18} /></span>{/if}
      <span class="tx"><span class="nm">{maskName(n.node.label, n.node.person ?? false)}</span><span class="am num">{money(n.node.value)}</span>{#if leaf}<span class="pc num">{pct(n.node)}</span>{/if}</span>
    </svelte:element>
  {/each}
</div>
<style>
  .sk { position: relative; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; touch-action: pan-y; }
  .rb { fill: color-mix(in srgb, var(--c) 30%, var(--surface)); transition: opacity var(--t2), fill var(--t2); } .rb.on { fill: color-mix(in srgb, var(--c) 56%, var(--surface)); } .rb.off { opacity: .3; } .nd { transition: opacity var(--t2); } .nd.off { opacity: .3; }
  .lb { position: absolute; translate: 0 -50%; display: flex; align-items: center; gap: 8px; padding: 0 8px 0 8px; border-radius: 10px; white-space: nowrap; text-align: left; transition: opacity var(--t2); }
  .lb.off { opacity: .4; } .tx { display: grid; line-height: 1.24; min-width: 0; } .leaf .tx, .fam .tx { display: flex; gap: 8px; align-items: baseline; }
  .nm { font-size: .9375rem; font-weight: 600; } .am { font-size: .9375rem; font-weight: 540; color: var(--ink-2); } .leaf .am { color: var(--ink); }
  .fam { padding: 0; translate: 0 -100%; border-radius: 6px; text-shadow: 0 0 3px var(--surface), 0 0 3px var(--surface), 0 0 6px var(--surface); } .fam .nm { font-weight: 680; } .fam .am { color: var(--ink); }
  .hl { position: absolute; translate: -50% -100%; display: grid; justify-items: center; line-height: 1.24; white-space: nowrap; pointer-events: none; text-shadow: 0 0 4px var(--surface), 0 0 4px var(--surface); transition: opacity var(--t2); } .hl.off { opacity: .4; } .hl .nm { font-weight: 640; } .hl .am { font-weight: 600; color: var(--ink); }
  .src { justify-content: flex-end; text-align: right; padding: 0 8px 0 0; } .src .tx { white-space: normal; } .src .am { white-space: nowrap; } .src .nm { font-weight: 640; }
  .pc { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } .gl { display: grid; flex: none; }
  .lb:focus-visible { outline-offset: -2px; }
  @media (hover: hover) { a.lb:hover .nm { text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 1.5px; } }
</style>
