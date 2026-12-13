<script lang="ts">
  /** Three fixed-rate curves on one scale, labelled at their ends. Not a likely range: three answers. */
  import { size, scaleLinear, niceTicks, spread } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { axis, money } from '../lib/fmt';
  export interface Curve { key: string; label: string; points: readonly { year: number; value: number }[] }
  let { curves, height = 260, bleed = 16, mark = $bindable(null), label, startYear, ends: showEnds = true }: { curves: readonly Curve[]; height?: number; bleed?: number; mark?: number | null; label: string; startYear: number; /** Print the last value beside each curve. Off when the label already says how it ends. */ ends?: boolean } = $props();
  let W = $state(360);
  const B = 26, T = 14, R = $derived(W > 420 ? 92 : 64);
  const yrs = $derived(Math.max(1, ...curves.map((c) => c.points[c.points.length - 1]?.year ?? 1)));
  const x = $derived(scaleLinear().domain([0, yrs]).range([bleed, W - bleed - R]));
  const all = $derived(curves.flatMap((c) => c.points.map((p) => p.value)));
  const hi = $derived(Math.max(1, ...all)), lo = $derived(Math.min(0, ...all));
  const y = $derived(scaleLinear().domain([lo, hi * 1.05]).range([height - B, T]));
  const ticks = $derived(niceTicks(lo, hi, height > 300 ? 4 : 3).filter((t) => t !== 0 && y(t) > T + 4));
  /** A curve that reaches nothing stops there. */
  const alive = (c: Curve) => { const i = c.points.findIndex((p, k) => k > 0 && p.value <= 0); return i < 0 ? c.points : c.points.slice(0, i + 1); };
  const path = (c: Curve) => alive(c).map((p, i) => `${i ? 'L' : 'M'}${x(p.year).toFixed(1)} ${y(p.value).toFixed(1)}`).join('');
  const band = $derived.by(() => { const a = curves.find((c) => c.key === 'low'), b = curves.find((c) => c.key === 'high'); return a && b ? path(b) + [...alive(a)].reverse().map((p) => `L${x(p.year).toFixed(1)} ${y(p.value).toFixed(1)}`).join('') + 'z' : ''; });
  const yearTicks = $derived.by(() => { const step = yrs <= 10 ? 2 : yrs <= 24 ? 5 : 10, out: number[] = []; for (let k = 0; k <= yrs; k += step) out.push(k); return out; });
  const at = $derived(mark ?? yrs);
  const val = (c: Curve, k: number) => c.points.find((p) => p.year === k)?.value ?? c.points[c.points.length - 1]?.value ?? 0;
  const ends = $derived(spread(curves.map((c) => y(val(c, yrs))), showEnds || mark !== null ? 34 : 20, T + 10, height - B - 6));
  const near = (t: number) => curves.some((c) => c.points.some((p) => x(p.year) < bleed + 44 && y(p.value) < y(t) + 4 && y(p.value) > y(t) - 20));
  const pick = (px: number | null) => { mark = px === null ? null : Math.max(0, Math.min(yrs, Math.round(x.invert(px)))); };
</script>
<div class="fn" style="height:{height}px" use:size={(w) => { W = Math.max(240, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}{#if !near(t)}<line x1={bleed} x2={W - bleed - R} y1={y(t)} y2={y(t)} stroke="var(--grid)" />{/if}{/each}
    <path d={band} fill="var(--band)" />
    <line x1={bleed} x2={W - bleed - R} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#each curves as c (c.key)}<path d={path(c)} fill="none" stroke={c.key === 'base' ? 'var(--lamp-mark)' : 'var(--ink-3)'} stroke-width={c.key === 'base' ? 2.75 : 1.75} stroke-linejoin="round" stroke-linecap="round" stroke-dasharray={c.key === 'base' ? undefined : '1 5'} />{/each}
    {#each curves as c, i (c.key)}<circle cx={x(alive(c)[alive(c).length - 1]?.year ?? yrs)} cy={y(alive(c)[alive(c).length - 1]?.value ?? 0)} r={c.key === 'base' ? 5 : 3.5} fill={c.key === 'base' ? 'var(--lamp-mark)' : 'var(--ink-3)'} stroke="var(--cs, var(--surface))" stroke-width="2" /><text class="lab" class:base={c.key === 'base'} x={x(yrs) + 12} y={ends[i]! - 2}>{c.label}</text>{#if showEnds || mark !== null}<text class="lab v" x={x(yrs) + 12} y={ends[i]! + 14}>{money(val(c, at), { compact: true })}</text>{/if}{/each}
    {#each ticks as t (t)}{#if !near(t)}<text class="t-axis halo" x={bleed} y={y(t) - 5}>{axis(t)}</text>{/if}{/each}
    {#each yearTicks as k (k)}<text class="t-axis" x={x(k)} y={height - 6} text-anchor={k === 0 ? 'start' : 'middle'}>{startYear + k}</text>{/each}
    {#if mark !== null}<line x1={x(mark)} x2={x(mark)} y1={T} y2={y(0)} stroke="var(--ink)" stroke-width="1.25" />{#each curves as c (c.key)}<circle cx={x(mark)} cy={y(val(c, mark))} r="4.5" fill={c.key === 'base' ? 'var(--lamp-mark)' : 'var(--ink-3)'} stroke="var(--cs, var(--surface))" stroke-width="2" />{/each}<g transform="translate({Math.max(bleed + 26, Math.min(W - bleed - R - 4, x(mark)))} -6)"><rect x="-26" y="0" width="52" height="21" rx="8" fill="var(--ink)" /><text class="tip" x="0" y="15" text-anchor="middle">{startYear + mark}</text></g>{/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={0} aria-valuemax={yrs} aria-valuenow={at} aria-valuetext="{startYear + at}: {curves.map((c) => `${c.label} ${money(val(c, at))}`).join(', ')}" data-no-pull data-no-sheet use:scrub={{ onmove: (p) => pick(p), onkey: (d, far) => { mark = Math.max(0, Math.min(yrs, (mark ?? yrs) + d * (far ? 5 : 1))); } }}></div>
</div>
<style>
  .fn { position: relative; width: 100%; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; } .hit { position: absolute; inset: 0; cursor: crosshair; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  .halo { paint-order: stroke; stroke: var(--cs, var(--surface)); stroke-width: 4px; stroke-linejoin: round; } text { font-family: var(--font); font-feature-settings: 'tnum'; } .lab { font-size: min(.78125rem, 16px); font-weight: 560; fill: var(--ink-2); } .lab.base { fill: var(--lamp-text); font-weight: 660; } .lab.v { fill: var(--ink); font-weight: 640; font-size: min(.8125rem, 17px); } .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
