<script lang="ts">
  /** Income up, spending down, one scale, the net as a tick. Mouse, touch-drag and arrows read a month; a press or Enter picks it. */
  import { barMonths } from '../../lib/month.svelte';
  import { scaleLinear, niceTicks, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { axis, money, fmtDate } from '../../lib/fmt';
  let { height = 220, focus = null, at = $bindable(null), onpick, pad = 18, n = 12 }: { height?: number; focus?: string | null; at?: string | null; onpick: (m: string) => void; pad?: number; n?: number } = $props();
  let W = $state(360);
  const ms = $derived(barMonths(app.s, n));
  const inn = (m: (typeof ms)[number]) => Math.max(0, m.income + m.investment);
  const maxIn = $derived(Math.max(1000, ...ms.map(inn))), maxOut = $derived(Math.max(1000, ...ms.map((m) => m.spending)));
  const B = 26, T = 24;
  const y = $derived(scaleLinear().domain([-maxOut * 1.03, maxIn * 1.06]).range([height - B, T]));
  const ticks = $derived(niceTicks(-maxOut, maxIn, 4).filter((t) => t !== 0 && y(t) > T - 10 && y(t) < height - B + 2));
  /** The scale stands at the right, level with its lines, on both sides of zero. */
  const L = $derived(pad), R = $derived(pad + 44 * Math.min(1.7, layout.scale));
  const step = $derived((W - L - R) / Math.max(1, ms.length)), bw = $derived(Math.min(W > 900 ? 40 : 30, step * .62));
  const cx = (i: number) => L + step * (i + .5);
  const on = $derived(at ?? focus), oi = $derived(ms.findIndex((m) => m.month === on));
  const up = (x: number, w: number, a: number, b: number) => { const r = Math.min(5, Math.abs(a - b), w / 2); return `M${x} ${a}V${b + r}q0 ${-r} ${r} ${-r}H${x + w - r}q${r} 0 ${r} ${r}V${a}z`; };
  const dn = (x: number, w: number, a: number, b: number) => { const r = Math.min(5, Math.abs(a - b), w / 2); return `M${x} ${a}V${b - r}q0 ${r} ${r} ${r}H${x + w - r}q${r} 0 ${r} ${-r}V${a}z`; };
  const pick = (px: number) => ms[Math.max(0, Math.min(ms.length - 1, Math.floor((px - L) / step)))]?.month ?? null;
  let downAt = 0, downY = 0;
</script>
<div class="fb" style="height:{height}px" use:size={(w) => { W = Math.max(220, w); }}>
  <svg width={W} {height} aria-hidden="true">
    {#each ticks as t (t)}<line x1={pad} x2={W - R + 2} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x={W - pad} y={y(t) + 4} text-anchor="end">{axis(Math.abs(t))}</text>{/each}
    {#each ms as m, i (m.month)}
      {@const x = cx(i) - bw / 2}
      <g class="m">
        {#if inn(m) > 0}<path d={up(x, bw, y(0) - 1, Math.min(y(0) - 2, y(inn(m))))} fill={on !== null && on !== m.month ? 'color-mix(in srgb, var(--up) 34%, var(--surface))' : 'var(--up)'} />{/if}
        {#if m.spending > 0}<path d={dn(x, bw, y(0) + 1, Math.max(y(0) + 2, y(-m.spending)))} fill={on !== null && on !== m.month ? 'color-mix(in srgb, var(--lamp-mark) 32%, var(--surface))' : 'var(--lamp-mark)'} />{/if}
        <rect x={x - 4} y={y(m.net) - 3.5} width={bw + 8} height="7" rx="3.5" fill="var(--surface)" /><rect x={x - 2} y={y(m.net) - 1.5} width={bw + 4} height="3" rx="1.5" fill={on !== null && on !== m.month ? 'var(--ink-3)' : 'var(--ink)'} />
      </g>
      {#if step > 40 || i % 2 === ms.length % 2 || m.month === on}<text class="t-axis" class:on={m.month === on} x={cx(i)} y={height - 7} text-anchor="middle">{fmtDate(m.month + '-01', step > 30 ? 'm' : 'narrow')}</text>{/if}
    {/each}
    <line x1={pad} x2={W - R + 2} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#if at && oi >= 0}{@const tx = Math.max(pad + 33, Math.min(W - pad - 33, cx(oi)))}<g transform="translate({tx} 0)"><rect x="-33" width="66" height="21" rx="8" fill="var(--ink)" /><text class="tip" y="15" text-anchor="middle">{fmtDate(at + '-01', 'my')}</text></g>{/if}
  </svg>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="hit" role="slider" tabindex="0" aria-label="Income and spending by month" aria-valuemin={1} aria-valuemax={ms.length || 1} aria-valuenow={Math.max(1, oi + 1)} aria-valuetext={ms[oi] ? `${fmtDate(ms[oi]!.month + '-01', 'mylong')}: income ${money(inn(ms[oi]!))}, spent ${money(ms[oi]!.spending)}, net ${money(ms[oi]!.net)}` : '12 months'} data-no-pull data-no-sheet
    use:scrub={{ onmove: (px) => { if (px !== null) at = pick(px); else if (at !== null) queueMicrotask(() => { at = null; }); }, onkey: (d) => { at = ms[Math.max(0, Math.min(ms.length - 1, (oi < 0 ? ms.length : oi) + d))]?.month ?? null; } }}
    onpointerdown={(e) => { downAt = e.clientX; downY = e.clientY; }} onclick={(e) => { if (Math.abs(e.clientX - downAt) > 8 || Math.abs(e.clientY - downY) > 8) return; const m = pick((e.clientX - e.currentTarget.getBoundingClientRect().left) / layout.z); if (m) onpick(m); }} onkeydowncapture={(e) => { if (e.key === 'Escape' && at) { e.preventDefault(); at = null; } else if (e.key === 'Enter' && on) { e.preventDefault(); onpick(on); } }}></div>
</div>
<style>
  .fb { position: relative; min-width: 0; overflow: clip; } svg { position: absolute; inset: 0; overflow: visible; } .hit { position: absolute; inset: 0; cursor: pointer; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; } .on { fill: var(--ink); font-weight: 700; } .m path { transition: fill var(--t2); } .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); }
</style>
