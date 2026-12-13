<script lang="ts">
  /** Months as bars with one readout. Hover, drag or arrows read a month; a press or Enter picks it. */
  import { scaleLinear, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import { money, fmtDate } from '../../lib/fmt';
  let { data, focus = null, height = 132, color = 'var(--lamp-mark)', label, onpick }: { data: readonly { month: string; total: number; count?: number }[]; focus?: string | null; height?: number; color?: string; label: string; onpick?: (month: string) => void } = $props();
  let W = $state(340), hov = $state<number | null>(null), kb = false;
  const top = $derived(Math.max(1, ...data.map((d) => d.total)) * 1.02);
  const y = $derived(scaleLinear().domain([0, top]).range([height - 24, 26]));
  const step = $derived(W / Math.max(1, data.length)), bw = $derived(Math.min(30, step * .6));
  const at = $derived(hov ?? Math.max(0, focus ? data.findIndex((d) => d.month === focus) : data.findLastIndex((d) => d.total > 0))), cur = $derived(data[at]);
  const cx = $derived((at + .5) * step), near = $derived([at - 1, at, at + 1].map((i) => (Math.abs(i - at) * step < 40 ? data[i]?.total ?? 0 : 0)));
  const ly = $derived(Math.max(13, y(Math.max(...near)) - 8));
  const bar = (i: number) => { const d = data[i]!, h = Math.max(d.total > 0 ? 3 : 1.5, y(0) - y(Math.max(0, d.total))), r = Math.min(5, h), x = (i + .5) * step - bw / 2; return `M${x} ${y(0)}v${-(h - r)}q0 ${-r} ${r} ${-r}h${bw - 2 * r}q${r} 0 ${r} ${r}v${h - r}z`; };
  const pick = () => { if (cur && onpick) onpick(cur.month); };
</script>
<div class="ms" style="height:{height}px" use:size={(w) => { W = w; }}>
  <svg width={W} {height} aria-hidden="true">
    <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    {#each data as d, i (d.month)}<path d={bar(i)} fill={d.total > 0 ? (i === at ? color : 'var(--band-2)') : 'var(--line-2)'} opacity={i === at || d.total <= 0 ? 1 : .6} />
      {#if step > 22 || i % 2 === (data.length - 1) % 2}<text class="t-axis" class:on={i === at} x={(i + .5) * step} y={height - 6} text-anchor="middle">{fmtDate(d.month + '-01', step > 32 ? 'm' : 'narrow')}</text>{/if}{/each}
    {#if cur}<text class="rd" x={Math.max(2, Math.min(W - 2, cx))} y={ly} text-anchor={cx < 40 ? 'start' : cx > W - 40 ? 'end' : 'middle'}>{money(cur.total)}</text>{/if}
  </svg>
  <div class="hit" class:press={!!onpick} role="slider" tabindex="0" aria-label={label} aria-valuemin={1} aria-valuemax={data.length || 1} aria-valuenow={at + 1} aria-valuetext={cur ? `${fmtDate(cur.month + '-01', 'mylong')}, ${money(cur.total)}` : ''} data-no-sheet
    use:scrub={{ onmove: (x, _y, k) => { if (x === null && k === 'key' && kb) kb = false; hov = x === null ? null : Math.max(0, Math.min(data.length - 1, Math.floor(x / step))); }, onkey: (d) => { kb = true; hov = Math.max(0, Math.min(data.length - 1, at + d)); } }}
    onclick={pick} onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); pick(); } }}></div>
</div>
<style>.ms { position: relative; } svg { overflow: visible; } .hit { position: absolute; inset: 0; border-radius: 12px; } .press { cursor: pointer; } text { font-family: var(--font); font-feature-settings: 'tnum'; } .on { fill: var(--ink); font-weight: 680; } .rd { font-size: .8125rem; font-weight: 660; fill: var(--ink); }</style>
