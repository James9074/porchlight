<script lang="ts">
  /** Small monthly bars with a readout: merchant and category history. Mouse, touch and arrows read a month. */
  import { scaleLinear, size } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { money, fmtDate } from '../lib/fmt';
  let { data, height = 120, color = 'var(--lamp-mark)', label, usual = null, focus = null }: { data: readonly { month: string; total: number; count?: number }[]; height?: number; color?: string; label: string; usual?: number | null; focus?: string | null } = $props();
  let W = $state(300), hov = $state<number | null>(null);
  const top = $derived(Math.max(1, usual ?? 0, ...data.map((d) => d.total)) * 1.02);
  const y = $derived(scaleLinear().domain([0, top]).range([height - 22, 24]));
  const step = $derived(W / Math.max(1, data.length)), bw = $derived(Math.min(24, step * .62));
  const at = $derived(hov ?? (focus ? data.findIndex((d) => d.month === focus) : data.reduce((m, d, i) => (d.total > (data[m]?.total ?? -1) ? i : m), 0)));
  const cur = $derived(data[at]);
  /** Clears the taller neighbours the label would sit on. */
  const ly = $derived(Math.min(...[-1, 0, 1].map((k) => y(Math.max(0, (Math.abs(k) * step < 34 ? data[at + k]?.total : 0) ?? 0)))) - 8);
  const cx = $derived((at + .5) * step);
</script>
<div class="mb" style="height:{height}px" use:size={(w) => { W = w; }}>
  <svg width={W} {height} aria-hidden="true">
    {#if usual != null}<line x1="0" x2={W} y1={y(usual)} y2={y(usual)} stroke="var(--band-2)" stroke-width="1.5" />{/if}
    {#each data as d, i (d.month)}
      {@const h = Math.max(d.total > 0 ? 3 : 1.5, y(0) - y(Math.max(0, d.total)))}
      <rect x={(i + .5) * step - bw / 2} y={y(0) - h} width={bw} height={h} rx={Math.min(4, h / 2)} fill={d.total > 0 ? color : 'var(--line-2)'} opacity={i === at || d.total <= 0 ? 1 : .5} />
      {#if data.length <= 8 || i % (W < 360 ? 2 : 1) === (data.length - 1) % (W < 360 ? 2 : 1)}<text class="t-axis" class:on={i === at} x={(i + .5) * step} y={height - 5} text-anchor="middle">{fmtDate(d.month + '-01', W / data.length > 34 ? 'm' : 'narrow')}</text>{/if}
    {/each}
    {#if cur}<text class="rd" x={Math.max(0, Math.min(W, cx))} y={ly} text-anchor={cx < 44 ? 'start' : cx > W - 44 ? 'end' : 'middle'}>{money(cur.total)}</text>{/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label={label} aria-valuemin={1} aria-valuemax={data.length || 1} aria-valuenow={at + 1} aria-valuetext={cur ? `${fmtDate(cur.month + '-01', 'mylong')}, ${money(cur.total)}` : ''} data-no-sheet use:scrub={{ onmove: (x) => { hov = x === null ? null : Math.max(0, Math.min(data.length - 1, Math.floor(x / step))); }, onkey: (d) => { hov = Math.max(0, Math.min(data.length - 1, at + d)); } }}></div>
</div>
<style>.mb { position: relative; } svg { overflow: visible; } .hit { position: absolute; inset: 0; border-radius: 12px; } text { font-family: var(--font); font-feature-settings: 'tnum'; } .on { fill: var(--ink); font-weight: 680; } .rd { font-size: min(.8125rem, 17px); font-weight: 640; fill: var(--ink); }</style>
