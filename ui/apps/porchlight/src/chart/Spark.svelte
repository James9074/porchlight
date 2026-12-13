<script lang="ts">
  /** Sparkline: no axes, no interaction. `base` draws the reference line. `marks` are x indexes of steps. */
  import { line, area, scaleLinear, downsample } from '@fm/kit';
  let { ys, w = 120, h = 40, base = null, color = 'var(--lamp-mark)', fill = true, dot = true }: { ys: readonly number[]; w?: number; h?: number; base?: number | null; color?: string; fill?: boolean; dot?: boolean } = $props();
  const P = 4;
  const pts = $derived(downsample(ys.map((y, i) => ({ x: i, y })), Math.max(24, Math.round(w / 1.5)), (p) => p.y));
  const lo = $derived(Math.min(...pts.map((p) => p.y), base ?? Infinity)), hi = $derived(Math.max(...pts.map((p) => p.y), base ?? -Infinity));
  const x = $derived(scaleLinear().domain([0, Math.max(1, ys.length - 1)]).range([1, w - P - 1]));
  const y = $derived(scaleLinear().domain(hi > lo ? [lo, hi] : [lo - 1, hi + 1]).range([h - P, P]));
  const d = $derived(line<{ x: number; y: number }>().x((p) => x(p.x)).y((p) => y(p.y))(pts) ?? '');
  const a = $derived(fill ? area<{ x: number; y: number }>().x((p) => x(p.x)).y0(base != null ? y(base) : h).y1((p) => y(p.y))(pts) ?? '' : '');
  const end = $derived(pts[pts.length - 1]);
</script>
<svg width={w} height={h} viewBox="0 0 {w} {h}" aria-hidden="true">
  {#if pts.length > 1}
    {#if base != null}<line x1="0" x2={w} y1={y(base)} y2={y(base)} stroke="var(--line-2)" stroke-width="1.25" stroke-dasharray="2 4" stroke-linecap="round" />{/if}
    {#if fill}<path d={a} fill={color} opacity=".12" />{/if}
    <path {d} fill="none" stroke={color} stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
    {#if dot && end}<circle cx={x(end.x)} cy={y(end.y)} r="3.5" fill={color} stroke="var(--surface)" stroke-width="2" />{/if}
  {/if}
</svg>
