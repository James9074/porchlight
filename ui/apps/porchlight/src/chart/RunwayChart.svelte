<script lang="ts">
  /**
   * Liquid money running out. The solid line is the headline's own: today's money less the same spending each month, to the day it is gone.
   * The quiet band is the same spending with growth, from the same start. Every line ends where it reaches zero; the month stands under its dot.
   */
  import { addDays, addMonths } from '@fm/data';
  import { size, scaleLinear, niceTicks } from '@fm/kit';
  import { layout } from '../lib/layout.svelte';
  import { scrub } from '../lib/scrub';
  import { axis, money, fmtDate } from '../lib/fmt';
  export interface Run { start: number; months: number; spend: number; /** Curves with growth, yearly. */ low: readonly number[]; base: readonly number[]; high: readonly number[]; now?: { start: number; months: number } | null }
  let { run, today, height = 200, bleed = 16, mark = $bindable(null), label }: { run: Run; today: string; height?: number; bleed?: number; /** Months from today. */ mark?: number | null; label: string } = $props();
  let W = $state(360);
  const B = 26, T = 18, CAP = 480;
  /** Years to zero, read inside the last year from the slope that led to it. */
  const zeroAt = (p: readonly number[]): number | null => { for (let i = 1; i < p.length; i++) if (p[i]! <= 0) { const a = p[i - 1]!, d = Math.max(1, (p[i - 2] ?? a + run.spend * 12) - a); return i - 1 + Math.min(1, a / d); } return null; };
  /** The engine counts funds whole and the headline less 25%: that difference never belongs to the line, so it comes off the curves before they are drawn. */
  const lift = $derived((run.base[0] ?? run.start) - run.start);
  const curve = (q: readonly number[]): [number, number][] => { const p = q.map((v) => v - lift); const z = zeroAt(p), out: [number, number][] = []; p.forEach((v, i) => { if (z === null ? i * 12 <= CAP : i < z) out.push([i * 12, v]); }); if (z !== null) out.push([z * 12, 0]); return out; };
  const lo = $derived(curve(run.low)), ba = $derived(curve(run.base)), hi = $derived(curve(run.high));
  const endOf = (c: [number, number][]) => c[c.length - 1]?.[0] ?? 0;
  const own = $derived(Math.min(CAP, Number.isFinite(run.months) ? run.months : CAP));
  const M = $derived(Math.max(24, own, run.now ? Math.min(CAP, run.now.months) : 0, endOf(lo), endOf(ba), endOf(hi)) * 1.04);
  const x = $derived(scaleLinear().domain([0, M]).range([bleed, W - bleed]));
  const top = $derived(Math.max(run.start, run.now?.start ?? 0));
  /** Spend little and growth climbs far past today's money. It gets up to as much room again; what climbs on leaves by the top edge. */
  const peak = $derived(Math.min(top * 2, Math.max(top, ...hi.map((p) => p[1])))), lid = $derived(peak * 1.05);
  const y = $derived(scaleLinear().domain([0, lid]).range([height - B, T]));
  const under = (c: [number, number][]) => c.flatMap(([m, v], i): [number, number][] => { const [a, va] = c[i - 1] ?? [m, v]; return [...((va - lid) * (v - lid) < 0 ? [[a + ((m - a) * (lid - va)) / (v - va), lid] as [number, number]] : []), [m, Math.min(v, lid)]]; });
  /** Where the band leaves by the top edge, if it does. */
  const gone = $derived(under(hi).find((p) => p[1] >= lid));
  const ticks = $derived(niceTicks(0, peak, height > 260 ? 4 : 3).filter((t) => t > 0 && y(t) > T + (gone ? 18 : 6)));
  const pt = ([m, v]: [number, number]) => `${x(m).toFixed(1)} ${y(v).toFixed(1)}`;
  /** Along the top edge the pen is up. */
  const line = (c: [number, number][]) => under(c).map((p, i, a) => (i && Math.min(p[1], a[i - 1]![1]) < lid ? 'L' : 'M') + pt(p)).join('');
  const hero = $derived<[number, number][]>(own >= CAP ? [[0, run.start], [CAP, Math.max(0, run.start - run.spend * CAP)]] : [[0, run.start], [own, 0]]);
  const nowLine = $derived<[number, number][] | null>(run.now ? [[0, run.now.start], [Math.min(CAP, run.now.months), 0]] : null);
  const band = $derived(lo.length && hi.length ? `M${[...under(hi), ...(lo[lo.length - 1]![1] > 0 ? [] : [[endOf(hi), 0] as [number, number]]), ...under(lo).reverse()].map(pt).join('L')}z` : '');
  // the same day as the figure above it: whole months, then the part of the last one
  const name = (m: number) => fmtDate(addDays(addMonths(today, Math.floor(m)), Math.floor((m % 1) * 30.44)), 'my');
  const y0 = $derived(Number(today.slice(0, 4))), m0 = $derived(Number(today.slice(5, 7)));
  const years = $derived.by(() => { const n = M / 12, step = n <= 8 ? 1 : n <= 14 ? 2 : n <= 24 ? 4 : 10, out: { m: number; t: string }[] = []; for (let k = 1; k * 12 - m0 + 1 <= M; k++) if (k % step === 0 || step === 1) out.push({ m: k * 12 - m0 + 1, t: String(y0 + k) }); return out.filter((k) => x(k.m) > bleed + 14 && x(k.m) < W - bleed - 14 && !ends.some((e) => Math.abs(e.x - x(k.m)) < 56 * layout.scale)); });
  /** Where each line ends, on the axis. Two close ones step apart. */
  const ends = $derived.by(() => {
    const out: { x: number; t: string; cls: string }[] = [];
    if (zeroAt(run.base.map((v) => v - lift)) !== null) out.push({ x: x(endOf(ba)), t: name(endOf(ba)), cls: 'g' });
    if (run.now && run.now.months < CAP) out.push({ x: x(run.now.months), t: name(run.now.months), cls: 'n' });
    if (own < CAP) out.push({ x: x(own), t: name(own), cls: 'me' });
    out.sort((a, b) => a.x - b.x); const half = 27 * layout.scale, gap = half * 2 + 14;
    for (let k = 0; k < 4; k++) for (let i = 1; i < out.length; i++) { const d = gap - (out[i]!.x - out[i - 1]!.x); if (d > 0) { out[i]!.x += d / 2; out[i - 1]!.x -= d / 2; } }
    let edge = W - bleed - half + 8; for (let i = out.length - 1; i >= 0; i--) { out[i]!.x = Math.max(bleed + half, Math.min(edge, out[i]!.x)); edge = out[i]!.x - gap; }
    return out;
  });
  const val = (c: [number, number][], m: number) => { for (let i = 1; i < c.length; i++) if (m <= c[i]![0]) { const [a, va] = c[i - 1]!, [b, vb] = c[i]!; return va + ((vb - va) * (m - a)) / Math.max(1e-6, b - a); } return 0; };
  /** "With growth" stands clear of the band: above its shoulder, or over the place where it leaves. */
  const gAt = $derived(endOf(hi) * .52);
  const gl = $derived(gone ? { x: Math.min(x(gone[0]), W - bleed - 76 * layout.scale), y: T - 5 } : { x: x(gAt) + 10, y: y(val(hi, gAt)) - 6 });
  /** The axis runs on a little past the 40 years the lines cover. */
  const last = $derived(Math.min(CAP, Math.round(M)));
  const at = $derived(mark === null ? null : Math.min(mark, last));
  const pick = (p: number | null) => { mark = p === null ? null : Math.max(0, Math.min(last, Math.round(x.invert(p)))); };
  const hx = $derived(x(own)), gx = $derived(x(endOf(ba)));
  const spoken = $derived(at === null ? `${money(run.start)} today, gone ${own >= CAP ? 'after 40 years' : name(own)}; with growth ${endOf(ba) >= CAP ? 'not within 40 years' : name(endOf(ba))}` : `${name(at)}: ${money(val(hero, at))}, with growth ${money(val(ba, at))}`);
</script>
<div class="rc" style="height:{height}px" use:size={(w) => { W = Math.max(220, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}<line x1={bleed} x2={W - bleed} y1={y(t)} y2={y(t)} stroke="var(--grid)" />{/each}
    <path d={band} fill="var(--band)" /><path d={line(ba)} fill="none" stroke="var(--ink-3)" stroke-width="1.75" stroke-dasharray="1 5" stroke-linecap="round" />
    <line x1={bleed} x2={W - bleed} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#if nowLine}<path d={line(nowLine)} fill="none" stroke="var(--ink-2)" stroke-width="1.75" /><circle cx={x(nowLine[1]![0])} cy={y(0)} r="4" fill="var(--ink-2)" stroke="var(--cs, var(--surface))" stroke-width="2" />{/if}
    <path d={line(hero)} fill="none" stroke="var(--lamp-mark)" stroke-width="2.75" stroke-linecap="round" />
    {#if endOf(ba) < CAP}<circle cx={gx} cy={y(0)} r="4" fill="var(--ink-3)" stroke="var(--cs, var(--surface))" stroke-width="2" />{/if}
    <circle cx={hx} cy={y(hero[1]![1])} r="5.5" fill="var(--lamp-mark)" stroke="var(--cs, var(--surface))" stroke-width="2.5" />
    {#each ticks as t (t)}<text class="t-axis" x={W - bleed} y={y(t) - 5} text-anchor="end">{axis(t)}</text>{/each}
    {#each years as k (k.m)}<text class="t-axis" x={x(k.m)} y={height - 6} text-anchor="middle">{k.t}</text>{/each}
    {#each ends as e (e.cls)}<text class="lab {e.cls}" x={e.x} y={height - 6} text-anchor="middle">{e.t}</text>{/each}
    {#if at === null}
      {#if hi.length > 1}<text class="lab" x={gl.x} y={gl.y}>With growth</text>{/if}
    {:else}
      <line x1={x(at)} x2={x(at)} y1={T - 2} y2={y(0)} stroke="var(--ink)" stroke-width="1.25" />{#if val(ba, at) <= lid}<circle cx={x(at)} cy={y(val(ba, at))} r="4" fill="var(--ink-3)" stroke="var(--cs, var(--surface))" stroke-width="2" />{/if}<circle cx={x(at)} cy={y(val(hero, at))} r="5.5" fill="var(--lamp-mark)" stroke="var(--cs, var(--surface))" stroke-width="2.5" />
      <g transform="translate({Math.max(bleed + 62, Math.min(W - bleed - 62, x(at)))} -4)"><rect x="-62" width="124" height="21" rx="8" fill="var(--ink)" /><text class="tip" y="15" text-anchor="middle">{name(at)} · {money(val(hero, at), { compact: true })}</text></g>
    {/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={0} aria-valuemax={last} aria-valuenow={at ?? Math.round(own)} aria-valuetext={spoken} data-no-pull data-no-sheet use:scrub={{ onmove: (p) => pick(p), onkey: (d, far) => { mark = Math.max(0, Math.min(last, (mark ?? Math.round(own)) + d * (far ? 12 : 1))); } }}></div>
</div>
<style>
  .rc { position: relative; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; } .hit { position: absolute; inset: 0; cursor: crosshair; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; } .lab { font-size: min(.8125rem, 17px); font-weight: 560; fill: var(--ink-2); } .me { fill: var(--lamp-text); font-weight: 680; } .n { fill: var(--ink); font-weight: 600; } .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
