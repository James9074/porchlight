<script lang="ts">
  /** A checking balance over the next month, step by step. */
  import { scaleLinear, niceTicks, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import { money, fmtDate, daysBetween, addDays } from '../../lib/fmt';
  let { points, from, days = 30, height = 150, label }: { points: { date: string; balance: number; title: string; amount: number }[]; from: string; days?: number; height?: number; label: string } = $props();
  let W = $state(320), at = $state<number | null>(null);
  const P = 16, B = 22, T = 30;
  const top = $derived(Math.max(100, ...points.map((p) => p.balance)) * 1.08), low = $derived(Math.min(0, ...points.map((p) => p.balance)));
  const x = $derived(scaleLinear().domain([0, days]).range([P, W - P])), y = $derived(scaleLinear().domain([low, top]).range([height - B, T]));
  const ix = (d: string) => Math.max(0, daysBetween(from, d));
  const path = $derived.by(() => { let d = '', py = 0; points.forEach((p, i) => { const px = x(ix(p.date)), yy = y(p.balance); if (!i) d = `M${px} ${yy}`; else { d += `L${px} ${py}L${px} ${yy}`; } py = yy; }); return d + `L${x(days)} ${py}`; });
  const ticks = $derived(niceTicks(0, top, 2).filter((t) => t > 0 && y(t) > T - 2));
  const cur = $derived(at === null ? null : points[at]!);
  const shown = $derived(cur ?? points[points.length - 1]!);
  function pick(px: number) { const d = x.invert(px); let best = 0; points.forEach((p, i) => { if (ix(p.date) <= d + .5) best = i; }); at = best; }
</script>
<div class="st" style="height:{height}px" use:size={(w) => { W = Math.max(200, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}<line x1={P} x2={W - P} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={P} y={y(t) - 5}>{money(t, { compact: true })}</text>{/each}
    <path d="{path}V{y(0)}H{x(0)}z" fill="var(--lamp-mark)" opacity=".12" /><path d={path} fill="none" stroke="var(--lamp-mark)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
    <line x1={P} x2={W - P} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#each [0, 10, 20, 30] as d (d)}<text class="t-axis" x={x(d)} y={height - 5} text-anchor={d === 0 ? 'start' : d === 30 ? 'end' : 'middle'}>{fmtDate(addDays(from, d))}</text>{/each}
    {#if cur}{@const cx = x(ix(cur.date))}<line x1={cx} x2={cx} y1={T - 6} y2={y(0)} stroke="var(--ink)" stroke-width="1.25" /><circle {cx} cy={y(cur.balance)} r="5.5" fill="var(--lamp-mark)" stroke="var(--surface)" stroke-width="2.5" />{:else}<circle cx={x(days)} cy={y(shown.balance)} r="4.5" fill="var(--lamp-mark)" stroke="var(--surface)" stroke-width="2.5" />{/if}
  </svg>
  {#if cur}<p class="rd t-meta num"><b>{fmtDate(cur.date)}</b><span>{cur.title}{cur.amount ? ` ${money(cur.amount, { sign: 'always' })}` : ''}</span><b>{money(cur.balance)}</b></p>{/if}
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={0} aria-valuemax={points.length - 1} aria-valuenow={at ?? points.length - 1} aria-valuetext="{fmtDate(shown.date, 'md')}, {shown.title}, balance {money(shown.balance)}" data-no-pull data-no-sheet onkeydowncapture={(e) => { if (e.key === 'Escape' && at !== null) { e.preventDefault(); e.stopPropagation(); at = null; } }} use:scrub={{ onmove: (px) => { if (px !== null) pick(px); else if (at !== null) queueMicrotask(() => { at = null; }); }, onkey: (d) => { at = Math.max(0, Math.min(points.length - 1, (at ?? points.length - 1) + d)); } }}></div>
</div>
<style>.st { position: relative; } svg { position: absolute; inset: 0; overflow: visible; } .hit { position: absolute; inset: 0; border-radius: 14px; cursor: crosshair; } .hit:focus-visible { outline-offset: -2px; } text { font-family: var(--font); font-feature-settings: 'tnum'; } .rd { position: absolute; left: 16px; right: 16px; top: 2px; display: flex; gap: 10px; justify-content: space-between; background: var(--surface); } .rd b { color: var(--ink); font-weight: 640; }</style>
