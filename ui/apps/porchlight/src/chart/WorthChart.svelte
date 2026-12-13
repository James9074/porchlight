<script lang="ts">
  /**
   * A balance over time. Steps (a deposit, a rollover) are drawn as risers, never sloped; stretches that are
   * estimated are a dashed part of the line itself. The area is filled only from a true zero. Scrub by mouse, touch or arrow keys. The readout belongs to the caller.
   */
  import { size, scaleLinear, niceTicks, timeTicks, downsample } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { axis, money, fmtDate } from '../lib/fmt';
  import { haptic } from '../lib/motion';
  import { layout } from '../lib/layout.svelte';
  export interface Pt { date: string; value: number }
  export interface Step { date: string; label: string; amount: number }
  export interface Span { from: string; to: string; label: string }
  let { pts, height = 220, bleed = 16, mark = $bindable(null), steps = [], spans = [], label, color = 'var(--lamp-mark)', labels = 2, fill = true, live = true }: { pts: readonly Pt[]; height?: number; bleed?: number; mark?: number | null; steps?: readonly Step[]; spans?: readonly Span[]; label: string; color?: string; labels?: number; fill?: boolean; live?: boolean } = $props();
  let W = $state(360);
  const B = 26, T = 22;
  const ms = (d: string) => Date.parse(d + 'T00:00:00Z');
  const t0 = $derived(pts.length ? ms(pts[0]!.date) : 0), t1 = $derived(pts.length ? ms(pts[pts.length - 1]!.date) : 1);
  const x = $derived(scaleLinear().domain([t0, Math.max(t0 + 1, t1)]).range([bleed, W - bleed - 6]));
  const ext = $derived.by(() => {
    let lo = Infinity, hi = -Infinity; for (const p of pts) { if (p.value < lo) lo = p.value; if (p.value > hi) hi = p.value; }
    if (!(hi >= lo)) return [0, 1] as const;
    const span = hi - lo || Math.abs(hi) * .02 || 1;
    if (lo >= 0 && lo < hi * .45) return [0, hi + span * .1] as const;
    if (hi <= 0 && hi > lo * .45) return [lo - span * .1, 0] as const;
    const tk = [3, 5, 8].map((k) => niceTicks(lo, hi, k)).find((t) => t.length > 1) ?? [], step = tk.length > 1 ? tk[1]! - tk[0]! : span, floor = Math.floor((lo - span * .04) / step) * step; return [floor, hi + span * .14] as const;
  });
  const y = $derived(scaleLinear().domain(ext as [number, number]).range([height - B, T]));
  const ticks = $derived(niceTicks(ext[0], ext[1], height < 190 ? 2 : height > 340 ? 5 : 3).filter((t) => y(t) > T + 2 && y(t) < height - B - 10));
  const dec = $derived(Math.abs(ext[1] - ext[0]));
  /** Short where that still tells the lines apart. */
  const same = $derived.by(() => { const l = [...ticks, ext[0]].map((v) => axis(v)); return new Set(l).size < new Set([...ticks, ext[0]]).size; });
  const tickText = (v: number) => ((dec < 20_000 && Math.abs(v) < 1e6) || same ? money(v) : axis(v));
  /** Every tick, or every second, third…: one spacing that leaves the labels apart, counted back from the last. */
  const xt = $derived.by(() => {
    const all = timeTicks(t0, t1, W - bleed * 2, Math.max(66, W / 10)), gap = all.length > 1 ? Math.min(...all.slice(1).map((k, i) => x(k.t) - x(all[i]!.t))) : W;
    const each = Math.max(1, Math.ceil(Math.max(...all.map((k) => k.label.length), 0) * 6.4 * layout.scale + 10 > gap ? (Math.max(...all.map((k) => k.label.length)) * 6.4 * layout.scale + 14) / gap : 1));
    return all.filter((k, i) => ((all.length - 1 - i) % each === 0 || k.major) && x(k.t) > bleed + 16 && x(k.t) < W - bleed - 20);
  });
  const stepDates = $derived(new Set(steps.map((s) => s.date)));
  const kept = $derived.by(() => {
    const idx = pts.map((p, i) => ({ p, i })), small = downsample(idx, Math.max(60, Math.round(W * .9)), (k) => k.p.value), need = new Set(small.map((k) => k.i));
    pts.forEach((p, i) => { if (stepDates.has(p.date)) { need.add(i); if (i) need.add(i - 1); } });
    return [...need].sort((a, b) => a - b);
  });
  const r1 = (n: number) => Math.round(n * 10) / 10;
  const path = $derived.by(() => {
    let d = '', prev: Pt | null = null;
    for (const i of kept) { const p = pts[i]!, px = r1(x(ms(p.date))), py = r1(y(p.value)); if (!prev) d = `M${px} ${py}`; else if (stepDates.has(p.date)) d += `H${px}V${py}`; else d += `L${px} ${py}`; prev = p; }
    return d;
  });
  const based = $derived(ext[0] <= 0 && ext[1] >= 0);
  const zero = $derived(ext[0] <= 0 && ext[1] >= 0 ? y(0) : height - B);
  const notes = $derived.by(() => {
    const out: { x: number; y: number; side: 1 | -1; s: Step }[] = [];
    for (const s of [...steps].filter((k) => k.date > (pts[0]?.date ?? '') && k.date <= (pts[pts.length - 1]?.date ?? '')).sort((a, b) => Math.abs(b.amount) - Math.abs(a.amount))) {
      const i = pts.findIndex((p) => p.date === s.date); if (i < 1 || out.length >= labels) continue;
      const a = y(pts[i - 1]!.value), b = y(pts[i]!.value); if (Math.abs(a - b) < 40) continue;
      const px = x(ms(s.date)), w = Math.max(s.label.length, 8) * 7.4 + 18; let side: 1 | -1 = -1; if (px - w < bleed + 44) { side = 1; if (px + w > W - bleed) continue; }
      const yy = (a + b) / 2; if (out.some((o) => Math.abs(o.x - px) < 130 && Math.abs(o.y - yy) < 44)) continue;
      out.push({ x: px, y: yy, side, s });
    }
    return out;
  });
  const under = (t: number, a: number, b: number) => kept.some((i) => { const q = pts[i]!, px = x(ms(q.date)), yy = y(q.value); return px >= a && px <= b && yy < y(t) + 3 && yy > y(t) - 20; });
  /** A gridline has its label at the left, at the right when the line is there, or is not drawn. */
  const atRight = (t: number) => hideTick(t) && !under(t, W - bleed - 60, W);
  const hideTick = (t: number) => under(t, 0, bleed + 44) || notes.some((n) => n.side === -1 && Math.abs(n.y - y(t)) < 26 && n.x - Math.max(n.s.label.length, 8) * 7.4 < bleed + 60);
  const strips = $derived(spans.filter((s) => s.to >= (pts[0]?.date ?? '') && s.from <= (pts[pts.length - 1]?.date ?? '')).map((s) => ({ ...s, a: Math.max(bleed, x(ms(s.from))), b: Math.min(W - bleed - 6, x(ms(s.to))) })).filter((s) => s.b - s.a > 3));
  const cur = $derived(mark === null ? null : pts[mark] ?? null), end = $derived(pts[pts.length - 1]);
  function pick(px: number | null, kind: 'mouse' | 'touch' | 'key') {
    if (px === null || !pts.length) { mark = null; return; }
    const t = x.invert(Math.max(bleed, Math.min(W - bleed - 6, px))); let lo = 0, hi = pts.length - 1;
    while (lo < hi) { const m = (lo + hi) >> 1; if (ms(pts[m]!.date) < t) lo = m + 1; else hi = m; }
    if (lo && t - ms(pts[lo - 1]!.date) < ms(pts[lo]!.date) - t) lo--;
    if (lo === mark) return; if (kind === 'touch' && stepDates.has(pts[lo]!.date)) haptic(6); mark = lo;
  }
  function key(dir: -1 | 1, far: boolean) { const i = mark ?? pts.length - 1; mark = Math.max(0, Math.min(pts.length - 1, i + (mark === null && dir > 0 ? 0 : dir) * (far ? 7 : 1))); }
  const spoken = $derived.by(() => { const p = cur ?? end; if (!p) return ''; const sp = spans.find((s) => s.from <= p.date && s.to >= p.date), st = steps.find((s) => s.date === p.date); return `${fmtDate(p.date, 'full')}, ${money(p.value)}${st ? ', ' + st.label : ''}${sp ? ', ' + sp.label : ''}`; });
</script>
<div class="wc" style="height:{height}px" use:size={(w) => { W = Math.max(200, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}{#if !hideTick(t)}<line x1={bleed} x2={W - bleed} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={bleed} y={y(t) - 5}>{tickText(t)}</text>{:else if atRight(t)}<line x1={bleed} x2={W - bleed} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={W - bleed} y={y(t) - 5} text-anchor="end">{tickText(t)}</text>{/if}{/each}
    {#if based}<line x1={bleed} x2={W - bleed} y1={zero} y2={zero} stroke="var(--line-2)" />{:else}<line x1={bleed} x2={W - bleed} y1={height - B} y2={height - B} stroke="var(--grid)" /><text class="t-axis" x={bleed} y={height - B - 5}>{tickText(ext[0])}</text>{/if}
    {#if pts.length > 1}
      {#if fill && based}<path d="{path}V{zero}H{x(t0)}z" fill={color} opacity=".1" />{/if}
      <path d={path} fill="none" stroke={color} stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
      {#each strips as s, i (s.label + s.from + i)}<path d={path} fill="none" stroke="var(--cs, var(--surface))" stroke-width="2.9" stroke-dasharray="4 5" style="clip-path: inset(0 {W - s.b}px 0 {s.a}px)" />{/each}
      {#each notes as n, i (n.s.date + n.s.label + i)}<g class="note" class:off={mark !== null}><text x={n.x + n.side * 9} y={n.y - 3} text-anchor={n.side === 1 ? 'start' : 'end'}><tspan class="n">{n.s.label}</tspan><tspan class="a" x={n.x + n.side * 9} dy="16">{money(n.s.amount, { compact: true, sign: 'always' })}</tspan></text></g>{/each}
      {#if live && end && mark === null}<circle cx={x(t1)} cy={y(end.value)} r="5" fill={color} stroke="var(--cs, var(--surface))" stroke-width="2.5" />{/if}
    {/if}
    {#each xt as k (k.t)}<text class="t-axis" class:major={k.major} x={x(k.t)} y={height - 6} text-anchor="middle">{k.label}</text>{/each}
    {#if cur}
      {@const cx = x(ms(cur.date))}
      <line x1={cx} x2={cx} y1={T - 2} y2={height - B} stroke="var(--ink)" stroke-width="1.25" />
      <circle {cx} cy={y(cur.value)} r="6" fill={color} stroke="var(--cs, var(--surface))" stroke-width="2.5" />
      {@const half = 46}
      <g transform="translate({Math.max(bleed + half, Math.min(W - bleed - half, cx))} 0)"><rect x={-half} y="-1" width={half * 2} height="21" rx="8" fill="var(--ink)" /><text class="tip" x="0" y="14" text-anchor="middle">{fmtDate(cur.date, 'mdy')}</text></g>
    {/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={1} aria-valuemax={Math.max(1, pts.length)} aria-valuenow={(mark ?? pts.length - 1) + 1} aria-valuetext={spoken} data-no-pull data-no-sheet use:scrub={{ onmove: (px, _y, k) => pick(px, k), onkey: key }}></div>
</div>
<style>
  .wc { position: relative; width: 100%; min-width: 0; } svg { position: absolute; inset: 0; overflow: visible; }
  .hit { position: absolute; inset: 0; cursor: crosshair; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; } .major { font-weight: 680; fill: var(--ink-2); }
  .note { transition: opacity var(--t2); } .note.off { opacity: .2; } .note text { paint-order: stroke; stroke: var(--cs, var(--surface)); stroke-width: 4px; stroke-linejoin: round; } .n { font-size: min(.8125rem, 17px); font-weight: 640; fill: var(--ink); } .a { font-size: min(.8125rem, 17px); font-weight: 540; fill: var(--ink-2); }
  .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
