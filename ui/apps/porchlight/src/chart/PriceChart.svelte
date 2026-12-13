<script lang="ts">
  /**
   * A price. Index axis: nights, weekends and holidays have no bars and take no room. One day (`line`) has the clock's: its whole session, however far it has come. Up or down against the stated baseline.
   * Reference lines (a sale, a what-if) sit at their own price; the scale makes room for them.
   */
  import { size, scaleLinear, niceTicks } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { clockET, etDay, price as px$, type SessionLine } from '@fm/data';
  import { app } from '../lib/app.svelte';
  import { fmtDate } from '../lib/fmt';
  import { layout } from '../lib/layout.svelte';
  export interface Ref { y: number; label: string; kind: 'sale' | 'what' }
  let { points, baseline, line = null, baseLabel = '', height = 200, bleed = 16, daily = false, mark = $bindable(null), refs = [], label }: { points: readonly { t: number; y: number }[]; baseline: number; line?: SessionLine | null; baseLabel?: string; height?: number; bleed?: number; daily?: boolean; mark?: number | null; refs?: readonly Ref[]; label: string } = $props();
  let W = $state(360);
  const B = 26, T = 22;
  /** Prices stand in their own gutter, level with their lines: nothing can cross them. */
  const n = $derived(points.length);
  const ext = $derived.by(() => { let lo = baseline, hi = baseline; for (const p of points) { if (p.y < lo) lo = p.y; if (p.y > hi) hi = p.y; } for (const r of refs) { if (r.y < lo) lo = r.y; if (r.y > hi) hi = r.y; } const s = hi - lo || hi * .02 || 1; return [lo - s * .1, hi + s * .12] as [number, number]; });
  const y = $derived(scaleLinear().domain(ext).range([height - B, T]));
  /** Never fewer than two. */
  const ticks = $derived.by(() => { for (let k = height < 180 ? 2 : height > 320 ? 5 : 3; ; k++) { const t = niceTicks(ext[0], ext[1], k).filter((v) => y(v) > T - 6 && y(v) < height - B - 4); if (t.length >= 2 || k > 8) return t; } });
  const cents = $derived(ticks.some((t) => Math.abs(t - Math.round(t)) > 1e-6));
  const R = $derived((cents ? 58 : 44) * Math.min(1.6, layout.scale));
  const clock = $derived(scaleLinear().domain(line ? [line.hours.open, line.hours.close] : [0, 1]).range([bleed, W - bleed - R]));
  const at = $derived(scaleLinear().domain([0, Math.max(1, n - 1)]).range([bleed, W - bleed - R]));
  const x = $derived((i: number) => (line ? clock(points[Math.max(0, Math.min(n - 1, i))]?.t ?? line.hours.open) : at(i)));
  const last = $derived(points[n - 1]);
  const col = $derived((last?.y ?? 0) >= baseline ? 'var(--up)' : 'var(--down)');
  const r1 = (v: number) => Math.round(v * 10) / 10;
  const path = $derived(points.map((p, i) => `${i ? 'L' : 'M'}${r1(x(i))} ${r1(y(p.y))}`).join(''));
  const dated = $derived(!!line && line.hours.day !== app.today);
  const intraday = $derived(!daily && n > 1 && etDay(points[0]!.t) === etDay(points[n - 1]!.t));
  const xt = $derived.by((): { i: number; px: number; label: string }[] => {
    if (line) { const H = 3600_000, out: { i: number; px: number; label: string }[] = []; for (let h = 10, t = line.hours.open + H / 2; t <= line.hours.close; t += H, h++) { const px = clock(t); if (t === line.hours.close || (h % (W < 420 && !line.hours.half ? 3 : 2) === 0 && clock(line.hours.close) - px >= 50 * layout.scale)) out.push({ i: h, px, label: `${((h + 11) % 12) + 1} ${h < 12 ? 'AM' : 'PM'}` }); } return out; }
    const out: { i: number; label: string }[] = []; if (n < 2) return [];
    if (intraday) { let pre = -1; points.forEach((p, i) => { const c = clockET(p.t), h = Number(c.match(/^\d+/)?.[0] ?? 0) + (/PM/i.test(c) && !/^12/.test(c) ? 12 : 0); if (h !== pre) { if (pre >= 0 && h % (W < 420 ? 3 : 2) === 0) out.push({ i, label: `${((h + 11) % 12) + 1} ${h < 12 ? 'AM' : 'PM'}` }); pre = h; } }); }
    else { let pre = ''; const days: typeof out = []; points.forEach((p, i) => { const d = etDay(p.t); if (d !== pre) { days.push({ i, label: fmtDate(d) }); pre = d; } });
      // Every session, or every second, third…: one spacing, counted back from the last.
      const gap = days.length > 1 ? Math.min(...days.slice(1).map((k, j) => x(k.i) - x(days[j]!.i))) : W, each = Math.max(1, Math.ceil((54 * layout.scale) / Math.max(1, gap)));
      const set = days.filter((_, j) => (days.length - 1 - j) % each === 0); return set.filter((k) => daily || x(k.i) < W - bleed - R - 14).map((k) => ({ ...k, px: x(k.i) })); }
    const keep: typeof out = []; for (const k of out) { const px = x(k.i); if (px < bleed + 18 || px > W - bleed - R - 14) continue; const q = keep[keep.length - 1]; if (q && px - x(q.i) < 58 * layout.scale) continue; keep.push(k); }
    return keep.map((k) => ({ ...k, px: x(k.i) }));
  });
  const cur = $derived(mark === null ? null : points[mark] ?? null);
  const when = (t: number) => (daily ? fmtDate(etDay(t)) : intraday && !dated ? clockET(t) : `${fmtDate(etDay(t))}, ${clockET(t)}`);
  const pick = (p: number | null) => { mark = p === null || !n ? null : line ? points.reduce((m, q, i) => (Math.abs(clock(q.t) - p) < Math.abs(clock(points[m]!.t) - p) ? i : m), 0) : Math.max(0, Math.min(n - 1, Math.round(at.invert(p)))); };
  const key = (d: -1 | 1, far: boolean) => { const i = mark ?? n - 1; mark = Math.max(0, Math.min(n - 1, i + (mark === null && d > 0 ? 0 : d) * (far ? 10 : 1))); };
  /** Its label stands on the side the line leaves free. */
  const low = $derived.by(() => { const k = Math.max(1, Math.round((n * 110) / Math.max(200, W))); let s = 0; for (let i = 0; i < Math.min(n, k); i++) s += Math.sign(points[i]!.y - baseline); return s <= 0; });
  /** Where the baseline's name is in nobody's way: left or right, on the free side first. */
  const base = $derived.by(() => {
    const w = (baseLabel.length + px$(baseline).length + 1) * 7 * Math.min(1.3, layout.scale), l = bleed, r = W - bleed - R, by = y(baseline), side = low ? [-6, 15] : [15, -6];
    const all = [...side.map((d) => ({ x: l, a: l, d, end: false })), ...side.map((d) => ({ x: r, a: r - w, d, end: true }))];
    const hits = (o: (typeof all)[number]) => points.reduce((k, p, i) => { const q = points[i + 1] ?? p, x0 = x(i), x1 = x(Math.min(n - 1, i + 1)), lo = Math.min(y(p.y), y(q.y)), hi = Math.max(y(p.y), y(q.y)); return k + (x1 > o.a - 4 && x0 < o.a + w + 4 && lo < by + o.d + 4 && hi > by + o.d - 11 ? 1 : 0); }, 0) + (by + o.d > height - B - 2 || by + o.d < T ? 50 : 0);
    return all.map((o) => ({ ...o, n: baseLabel ? hits(o) : 0 })).reduce((m, o) => (o.n < m.n ? o : m));
  });
  const spoken = $derived.by(() => { const p = cur ?? last; return p ? `${when(p.t)}, ${px$(p.y)}` : ''; });
</script>
<div class="pc" style="height:{height}px" use:size={(w) => { W = Math.max(200, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}<line x1={bleed} x2={W - bleed - R + 2} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={W - bleed} y={y(t) + 4} text-anchor="end">${cents ? t.toFixed(2) : t}</text>{/each}
    <line x1={bleed} x2={W - bleed - R + 2} y1={y(baseline)} y2={y(baseline)} stroke="var(--band-2)" stroke-width="1.5" stroke-dasharray="0.1 5" stroke-linecap="round" />
    {#if n > 1}
      <path d="{path}V{y(baseline)}H{x(0)}z" fill={col} opacity=".1" />
      <path d={path} fill="none" stroke={col} stroke-width="2.25" stroke-linejoin="round" stroke-linecap="round" />
      {#if daily}{#each points as p, i (p.t)}<circle cx={x(i)} cy={y(p.y)} r="3" fill={col} stroke="var(--cs, var(--surface))" stroke-width="1.5" />{/each}{/if}
    {/if}
    {#if last && mark === null}<circle cx={x(n - 1)} cy={y(last.y)} r="5" fill={col} stroke="var(--cs, var(--surface))" stroke-width="2.5" />{/if}
    {#if baseLabel}<text class="lab" x={base.x} y={y(baseline) + base.d} text-anchor={base.end ? 'end' : 'start'}>{baseLabel} <tspan class="v" dx="4">{px$(baseline)}</tspan></text>{/if}
    {#each refs as r, i (i)}<line x1={bleed} x2={W - bleed - R + 2} y1={y(r.y)} y2={y(r.y)} stroke={r.kind === 'what' ? 'var(--lamp-mark)' : 'var(--ink-3)'} stroke-width={r.kind === 'what' ? 2 : 1.25} stroke-dasharray={r.kind === 'what' ? '6 4' : '2 3'} /><text class="lab" class:what={r.kind === 'what'} x={W - bleed - R} y={y(r.y) - 6} text-anchor="end">{r.label} <tspan class="v" dx="4">{px$(r.y)}</tspan></text>{/each}
    {#each xt as k (k.i)}<text class="t-axis" x={k.px} y={height - 6} text-anchor={line ? 'middle' : k.i === 0 ? 'start' : k.i === n - 1 ? 'end' : 'middle'}>{k.label}</text>{/each}
    {#if cur && mark !== null}
      {@const cx = x(mark)}
      {@const half = (intraday && !dated) || daily ? 34 : 62}
      <line x1={cx} x2={cx} y1={T - 2} y2={height - B} stroke="var(--ink)" stroke-width="1.25" />
      <circle {cx} cy={y(cur.y)} r="5.5" fill={col} stroke="var(--cs, var(--surface))" stroke-width="2.5" />
      <g transform="translate({Math.max(bleed + half, Math.min(W - bleed - half, cx))} 0)"><rect x={-half} y="-1" width={half * 2} height="21" rx="8" fill="var(--ink)" /><text class="tip" x="0" y="14" text-anchor="middle">{when(cur.t)}</text></g>
    {/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={1} aria-valuemax={Math.max(1, n)} aria-valuenow={(mark ?? n - 1) + 1} aria-valuetext={spoken} data-no-pull data-no-sheet use:scrub={{ onmove: (p) => pick(p), onkey: key }}></div>
</div>
<style>
  .pc { position: relative; width: 100%; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; }
  .hit { position: absolute; inset: 0; cursor: crosshair; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; }
  .lab { font-size: min(.78125rem, 16px); font-weight: 560; fill: var(--ink-2); paint-order: stroke; stroke: var(--cs, var(--surface)); stroke-width: 4px; stroke-linejoin: round; } .lab .v { fill: var(--ink); font-weight: 620; } .what { fill: var(--lamp-text); font-weight: 640; }
  .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
