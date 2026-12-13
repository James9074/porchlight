<script lang="ts">
  import { glyph, type GlyphName } from './glyphs';
  let { name, size = 24 }: { name: GlyphName; size?: number } = $props();
  const g = $derived(glyph(name));
</script>
<svg class="gl" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
  {#if g.f}<path class="f" d={g.f} />{/if}
  <path class="d" d={g.d} />
  {#if g.p}<path class="p" d={g.p} />{/if}
</svg>
<style>
  .gl { color: inherit; }
  .f { fill: currentColor; opacity: .24; }
  .d { fill: none; stroke: currentColor; stroke-width: 1.75; stroke-linecap: round; stroke-linejoin: round; }
  .p { fill: none; stroke: currentColor; stroke-width: 2.1; stroke-linecap: round; }
</style>
