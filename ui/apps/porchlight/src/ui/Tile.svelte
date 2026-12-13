<script lang="ts">
  /** Category tile: glyph on its family tint. Not filed yet = a dashed outline with no hue; pass `name` there to show the merchant's initials instead of one more tag. */
  import Glyph from '../glyph/Glyph.svelte';
  import type { GlyphName } from '../glyph/glyphs';
  import { cat, type Family } from '../lib/cats';
  import { initials } from '../lib/fmt';
  let { node = null, glyph, family, size = 40, open, name, mono = false }: { node?: string | null; glyph?: GlyphName; family?: Family; size?: 28 | 32 | 36 | 40 | 44 | 48 | 56; open?: boolean; name?: string; /** Filed, but told apart by its name: initials on the family tint. */ mono?: boolean } = $props();
  const c = $derived(cat(node));
  const g = $derived(glyph ?? c.glyph);
  const f = $derived(family ?? c.family);
  const o = $derived(open ?? (glyph ? false : c.open));
  const ini = $derived((o || mono) && name ? initials(name) : '');
</script>
<span class="tile" class:open={o} class:plain={o && (!glyph || !!ini)} style="--i:var(--i-{f});--c:var(--c-{f});width:{size}px;height:{size}px;border-radius:{Math.round(size * .34)}px">{#if o}<svg class="dash" viewBox="0 0 {size} {size}" aria-hidden="true"><rect x="1" y="1" width={size - 2} height={size - 2} rx={Math.round(size * .34) - 1} pathLength="96" /></svg>{/if}{#if ini}<span class="ini" class:mono={!o} style="font-size:{Math.max(.6875, (size * (ini.length > 1 ? .34 : .4)) / 16)}rem" aria-hidden="true">{ini}</span>{:else}<Glyph name={g} size={Math.round(size * .56)} />{/if}</span>
<style>
  .tile { display: grid; place-items: center; flex: none; color: var(--i); background: color-mix(in srgb, var(--c) var(--tint), var(--surface)); }
  .open { position: relative; background: none; } .open.plain { color: var(--ink-2); }
  .ini { font-weight: 650; letter-spacing: -.01em; line-height: 1; color: var(--ink-2); }
  .ini.mono { color: var(--i); }
  .dash { position: absolute; inset: 0; width: 100%; height: 100%; } .dash rect { fill: none; stroke: var(--band-2); stroke-width: 1.75; stroke-linecap: round; stroke-dasharray: 3.2 2.8; }
</style>
