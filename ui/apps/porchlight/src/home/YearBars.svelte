<script lang="ts">
  /** Twelve months of spending as bars against income ticks. Press a bar to look at that month. */
  import { spending } from '@fm/data';
  import { scaleLinear, niceTicks, size } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { app } from '../lib/app.svelte';
  import { barMonths, month } from '../lib/month.svelte';
  import { money, fmtDate } from '../lib/fmt';
  let { height: fixed = 300, n = 12, fill = false }: { height?: number; n?: number; /** Takes the height it is given. */ fill?: boolean } = $props();
  let W = $state(500), auto = $state(300), hov = $state<number | null>(null);
  const height = $derived(fill ? Math.max(180, auto) : fixed);
  const ms = $derived(barMonths(app.s, n));
  const top = $derived(Math.max(1000, ...ms.flatMap((m) => [m.spending, m.income + m.investment])) * 1.06);
  const L = 58, R = 20, B = 30, T = 14;
  const y = $derived(scaleLinear().domain([0, top]).range([height - B - 64, T]));
  const step = $derived((W - L - R) / Math.max(1, ms.length)); const bw = $derived(Math.min(28, step * .56));
  const x = (i: number) => L + step * (i + .5);
  const ticks = $derived(niceTicks(0, top, 3).filter((t) => t > 0));
  const at = $derived.by(() => { const i = ms.findIndex((m) => m.month === month.value); return hov ?? (i < 0 ? Math.max(0, ms.length - 1) : i); });
  const cur = $derived(ms[at < 0 ? ms.length - 1 : at]);
  const pick = (px: number | null) => { hov = px === null ? null : Math.max(0, Math.min(ms.length - 1, Math.floor((px - L) / step))); };
</script>
<div class="yb" style={fill ? 'flex:1;min-height:0' : `height:${height}px`} use:size={(w, h) => { W = w; if (fill) auto = Math.round(h); }}>
  <svg width={W} height={height - 64} aria-hidden="true">
    {#each ticks as t (t)}<line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--grid)" /><text class="t-axis" x="20" y={y(t) + 4}>{money(t, { compact: true })}</text>{/each}
    {#each ms as m, i (m.month)}
      {@const on = cur?.month === m.month}
      <path d="M{x(i) - bw / 2} {y(0)}V{y(m.spending) + 5}q0 -5 5 -5h{bw - 10}q5 0 5 5V{y(0)}z" fill={on ? 'var(--lamp-mark)' : 'var(--band-2)'} opacity={on ? 1 : .62} />
      <line x1={x(i) - bw / 2 - 4} x2={x(i) + bw / 2 + 4} y1={y(m.income + m.investment)} y2={y(m.income + m.investment)} stroke="var(--surface)" stroke-width="6" /><line x1={x(i) - bw / 2 - 4} x2={x(i) + bw / 2 + 4} y1={y(m.income + m.investment)} y2={y(m.income + m.investment)} stroke="var(--up)" stroke-width="2.5" stroke-linecap="round" />
      <text class="t-axis" class:on x={x(i)} y={height - 64 - 9} text-anchor="middle">{fmtDate(m.month + '-01', step > 34 ? 'm' : 'narrow')}</text>
    {/each}
    <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
  </svg>
  <div class="hit" style="height:{height - 64}px" role="slider" tabindex="0" aria-label="Spending by month" aria-valuemin={1} aria-valuemax={ms.length || 1} aria-valuenow={at + 1} aria-valuetext={cur ? `${fmtDate(cur.month + '-01', 'mylong')}: spent ${money(cur.spending)}, income ${money(cur.income + cur.investment)}` : ''} use:scrub={{ onmove: (px) => pick(px), onkey: (d) => { hov = Math.max(0, Math.min(ms.length - 1, at + d)); } }} onclick={() => { if (cur) month.value = cur.month; }} onkeydown={(e) => { if (e.key === 'Enter' && cur) month.value = cur.month; }}></div>
  {#if cur}<dl><div><dt><i class="b"></i>Spent</dt><dd class="num">{money(cur.spending)}</dd></div><div><dt><i class="l"></i>Income</dt><dd class="num">{money(cur.income + cur.investment)}</dd></div><div><dt>Net, {fmtDate(cur.month + '-01', 'my')}</dt><dd class="num">{money(cur.net, { sign: 'always' })}</dd></div></dl>{/if}
</div>
<style>
  .yb { position: relative; container-type: inline-size; } svg { overflow: visible; } .hit { position: absolute; inset: 0 0 auto 0; cursor: pointer; border-radius: 16px; } .hit:focus-visible { outline-offset: -4px; } .on { fill: var(--ink); font-weight: 680; } text { font-family: var(--font); font-feature-settings: 'tnum'; }
  dl { display: grid; grid-template-columns: repeat(3, 1fr); border-top: 1px solid var(--line); margin: 0 20px; height: 64px; align-items: center; } dl div { display: grid; gap: 1px; } dt { display: flex; align-items: center; gap: 7px; font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; font-weight: 640; font-size: 1.0625rem; letter-spacing: -.015em; } .b { width: 9px; height: 10px; border-radius: 3px 3px 0 0; background: var(--lamp-mark); } .l { width: 12px; height: 3px; border-radius: 3px; background: var(--up); }
</style>
