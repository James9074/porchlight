<script lang="ts" module>
  /** The scale a list of bars shares. One outlier is cut at the edge so the rest stay readable; its figure is printed beside it anyway. */
  export function barTop(vals: readonly number[]): number {
    const v = [...vals].sort((a, b) => b - a), a = v[0] ?? 1, b = v[1] ?? a;
    return Math.max(1, a > b * 1.6 ? b * 1.3 : a);
  }
</script>
<script lang="ts">
  /** One grammar for every category bar: the bar is what was spent, the tick the usual. The normal range shows while the row is pointed at or has focus. No track: nothing here is a share of a whole. */
  let { value, top, usual = null, low = null, high = null, expected = 0, color, open = false }: { value: number; top: number; usual?: number | null; low?: number | null; high?: number | null; /** Still to come. */ expected?: number; color: string; /** Not filed: hatched. */ open?: boolean } = $props();
  const pc = (v: number) => Math.max(0, Math.min(100, (v / top) * 100));
  const cut = $derived(value > top * 1.001);
</script>
<span class="ub" style="--c:{color}">
  {#if high && low != null && (high - low) / top > .025}<span class="rg" style="left:{pc(low)}%;width:max(6px,{pc(high) - pc(low)}%)"></span>{/if}
  {#if value > 0}<span class="fill" class:open class:cut style="width:{cut ? 100 : pc(value)}%">{#if cut}<i></i>{/if}</span>{/if}
  {#if expected > 0}<span class="exp" style="left:{pc(Math.max(0, value))}%;width:max(8px,{pc(expected)}%)"></span>{/if}
  {#if usual}<span class="us" style="left:min({pc(usual)}%, 100% - 1px)"></span>{/if}
</span>
<style>
  .ub { position: relative; display: block; height: 16px; min-width: 40px; }
  .fill { position: absolute; left: 0; top: 1px; height: 8px; min-width: 6px; border-radius: 4px; background: var(--c); transition: width var(--t3) var(--ease); }
  .open { background: repeating-linear-gradient(135deg, var(--band-2) 0 2.5px, color-mix(in srgb, var(--band-2) 48%, var(--surface)) 2.5px 5.5px); }
  .cut { border-radius: 4px 0 0 4px; } .cut i { position: absolute; right: 12px; top: -2px; bottom: -2px; width: 4px; background: var(--surface); transform: skewX(-18deg); box-shadow: 7px 0 0 var(--surface); }
  .rg { position: absolute; top: 12px; height: 3px; border-radius: 2px; background: var(--band-2); opacity: 0; transition: opacity var(--t1); } :global(a:focus-visible) .rg, :global(a:active) .rg { opacity: .8; } @media (hover: hover) { :global(a:hover) .rg { opacity: .8; } } .rg::before, .rg::after { content: ''; position: absolute; top: -1.5px; width: 2px; height: 6px; border-radius: 1px; background: var(--band-2); } .rg::before { left: 0; } .rg::after { right: 0; }
  .exp { position: absolute; top: 1px; height: 8px; border-radius: 5px; border: 1.75px dotted var(--lamp-mark); }
  .us { position: absolute; top: -2px; bottom: 0; width: 2.5px; margin-left: -1px; border-radius: 2px; background: var(--ink); box-shadow: 0 0 0 1px var(--row, var(--surface)); }
</style>
