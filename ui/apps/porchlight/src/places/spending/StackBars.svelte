<script lang="ts">
  /**
   * Months side by side. Each bar is a month split by family in the fixed order; the month in hand is in full color.
   * Reads by mouse, touch-drag and arrows (the figure is the parent's); a press or Enter makes that month the one in hand.
   */
  import { scaleLinear, niceTicks, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import { layout } from '../../lib/layout.svelte';
  import { axis, money, fmtDate } from '../../lib/fmt';
  import type { Group } from './data';
  export interface Bar { month: string; total: number; segs: { g: Group; value: number }[]; expected?: number; partial?: boolean }
  let { bars, focus, height = 220, pad = 16, usual = null, low = null, high = null, label, at = $bindable(null), onpick, tone }: { bars: readonly Bar[]; focus: string; height?: number; pad?: number; usual?: number | null; low?: number | null; high?: number | null; label: string; at?: string | null; onpick: (m: string) => void; /** One color for every segment (a single category). */ tone?: string } = $props();
  let W = $state(360);
  const uid = $props.id();
  const B = 26, T = 24;
  /** Air over the tallest thing drawn, the band included. */
  const top = $derived(Math.max(1, usual ?? 0, high ?? 0, ...bars.map((b) => b.total + (b.expected ?? 0))) * 1.08);
  const y = $derived(scaleLinear().domain([0, top]).range([height - B, T]));
  const ticks = $derived(niceTicks(0, top, height < 170 ? 2 : 3).filter((t) => t > 0));
  /** Bars start at the card's padding; the scale has its own gutter at the right. */
  const L = $derived(pad), R = $derived(pad + 44 * Math.min(1.7, layout.scale));
  const hasU = $derived(usual != null && usual > 0);
  /** The usual's name gives way to a tick it would touch. */
  const uy = $derived.by(() => { if (!hasU) return 0; let v = y(usual!) + 4; for (const t of ticks) { const d = v - (y(t) + 4); if (Math.abs(d) < 14) v = y(t) + 4 + (d >= 0 ? 14 : -14); } return v; });
  const step = $derived((W - L - R) / Math.max(1, bars.length)), bw = $derived(Math.min(W > 900 ? 46 : 34, step * (W < 420 ? .7 : .62)));
  const cx = (i: number) => L + step * (i + .5);
  const on = $derived(at ?? focus);
  const oi = $derived(bars.findIndex((b) => b.month === on));
  const color = (g: Group | 'bits') => tone ?? (g === 'open' || g === 'bits' ? 'var(--band-2)' : `var(--c-${g})`);
  /** Bottom to top: the fixed family order, what is not filed on top. */
  function pile(b: Bar): { g: Group | 'bits'; y0: number; y1: number; last: boolean; first: boolean }[] {
    const out: ReturnType<typeof pile> = []; let c = 0; const live = b.segs.filter((s) => s.value > 0), k = live.reduce((a, s) => a + s.value, 0); const f = k > 0 && b.total > 0 ? b.total / k : 1;
    // Out of focus, what would be a hairline joins one neutral piece under the top.
    if (b.month !== on && !tone) { const fat: { g: Group | 'bits'; value: number }[] = live.filter((s) => s.g === 'open' || y(0) - y(s.value * f) >= 4), bits = live.filter((s) => s.g !== 'open' && y(0) - y(s.value * f) < 4).reduce((a, s) => a + s.value, 0); if (bits > 0) { const oi = fat.findIndex((s) => s.g === 'open'); fat.splice(oi < 0 ? fat.length : oi, 0, { g: 'bits', value: bits }); } fat.forEach((s, i) => { const v = s.value * f, a = y(c), z = y(c + v); c += v; out.push({ g: s.g, y0: a, y1: z, first: i === 0, last: i === fat.length - 1 }); }); return out; }
    live.forEach((s, i) => { const v = s.value * f, a = y(c), z = y(c + v); c += v; out.push({ g: s.g, y0: a, y1: z, first: i === 0, last: i === live.length - 1 }); });
    return out;
  }
  const bar = (x: number, w: number, y0: number, y1: number, round: boolean) => { const h = y0 - y1, r = round ? Math.min(6, h, w / 2) : 0; return `M${x} ${y0}V${y1 + r}${r ? `q0 ${-r} ${r} ${-r}` : ''}H${x + w - r}${r ? `q${r} 0 ${r} ${r}` : ''}V${y0}z`; };
  const pick = (px: number) => bars[Math.max(0, Math.min(bars.length - 1, Math.floor((px - L) / step)))]?.month ?? null;
  let downAt = 0, downY = 0;
</script>
<div class="sb" style="height:{height}px" use:size={(w) => { W = Math.max(220, w); }}>
  <svg width={W} {height} aria-hidden="true">
    <defs><pattern id="{uid}h" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--band)" /><rect width="2.4" height="6" fill="var(--band-2)" /></pattern><pattern id="{uid}d" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--sunk)" /><rect width="2.4" height="6" fill="var(--line-2)" opacity=".7" /></pattern></defs>
    {#if low != null && high != null && high > low}<rect x={pad} width={W - R - pad + 2} y={y(Math.min(high, top))} height={Math.max(0, y(low) - y(Math.min(high, top)))} fill="var(--band)" opacity=".75" rx="4" />{/if}
    {#each ticks as t (t)}<line x1={pad} x2={W - R + 2} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={W - pad} y={y(t) + 4} text-anchor="end">{axis(t)}</text>{/each}
    {#if hasU}<line x1={pad} x2={W - R + 2} y1={y(usual!)} y2={y(usual!)} stroke="var(--band-2)" stroke-width="1.5" />{/if}
    {#each bars as b, i (b.month)}
      {@const x = cx(i) - bw / 2}
      <g class="bar">
        {#if b.total > 0}
          {#each pile(b) as p (p.g)}{@const gap = p.first ? 0 : Math.min(1, (p.y0 - p.y1) / 3)}{#if p.y0 - p.y1 > .4}<path d={bar(x, bw, p.y0 - gap, p.y1 + (p.last ? 0 : gap), p.last)} fill={p.g === 'open' && !tone ? `url(#${uid}${b.month === on ? 'h' : 'd'})` : b.month === on ? color(p.g) : `color-mix(in srgb, ${color(p.g)} 34%, var(--surface))`} />{/if}{/each}
        {:else if b.total < 0}<rect {x} width={bw} y={y(0) - 2} height="2" fill="var(--up)" />
        {:else}<rect {x} width={bw} y={y(0) - 2} height="2" rx="1" fill="var(--line-2)" />{/if}
        {#if b.expected}{@const e0 = y(Math.max(0, b.total))}{@const e1 = y(Math.max(0, b.total) + b.expected)}{#if e0 - e1 >= 7}<rect x={x + 1} width={Math.max(0, bw - 2)} y={e1} height={Math.max(2, e0 - e1 - 2)} rx="5" fill="none" stroke="var(--lamp-mark)" stroke-width="2" stroke-dasharray="0.1 4.6" stroke-linecap="round" />{/if}{/if}
      </g>
      {#if step > 40 || i % 2 === bars.length % 2 || b.month === on}<text class="t-axis" class:on={b.month === on} x={cx(i)} y={height - 7} text-anchor="middle">{fmtDate(b.month + '-01', step > 30 ? 'm' : 'narrow')}</text>{/if}
    {/each}
    <line x1={pad} x2={W - R + 2} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#if hasU}<text class="ul" x={W - pad} y={uy} text-anchor="end">Usual</text>{/if}
    {#if oi >= 0 && at}{@const tx = Math.max(pad + 30, Math.min(W - R - 30, cx(oi)))}<g transform="translate({tx} 0)"><rect x="-33" width="66" height="21" rx="8" fill="var(--ink)" /><text class="tip" y="15" text-anchor="middle">{fmtDate(bars[oi]!.month + '-01', 'my')}</text></g>{/if}
  </svg>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={1} aria-valuemax={bars.length || 1} aria-valuenow={oi + 1} aria-valuetext={bars[oi] ? `${fmtDate(bars[oi]!.month + '-01', 'mylong')}, ${money(bars[oi]!.total)}` : ''} data-no-pull data-no-sheet
    use:scrub={{ onmove: (px) => { if (px !== null) at = pick(px); else if (at !== null) queueMicrotask(() => { at = null; }); }, onkey: (d) => { at = bars[Math.max(0, Math.min(bars.length - 1, (oi < 0 ? bars.length - 1 : oi) + d))]?.month ?? null; } }}
    onpointerdown={(e) => { downAt = e.clientX; downY = e.clientY; }} onclick={(e) => { if (Math.abs(e.clientX - downAt) > 8 || Math.abs(e.clientY - downY) > 8) return; const m = pick((e.clientX - e.currentTarget.getBoundingClientRect().left) / layout.z); if (m) onpick(m); }} onkeydowncapture={(e) => { if (e.key === 'Escape' && at) { e.preventDefault(); at = null; } else if (e.key === 'Enter' && on) { e.preventDefault(); onpick(on); } }}></div>
</div>
<style>
  .sb { position: relative; min-width: 0; overflow: clip; } svg { position: absolute; inset: 0; overflow: visible; } .hit { position: absolute; inset: 0; cursor: pointer; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; } .on { fill: var(--ink); font-weight: 700; }
  .bar path { transition: fill var(--t2); }
  .ul { font-size: min(.75rem, 20px); font-weight: 680; fill: var(--ink-2); }
  .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
