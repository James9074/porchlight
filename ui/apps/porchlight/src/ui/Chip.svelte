<script lang="ts">
  import type { Snippet } from 'svelte';
  import Glyph from '../glyph/Glyph.svelte';
  import Icon from '../glyph/Icon.svelte';
  import type { GlyphName } from '../glyph/glyphs';
  import type { IconName } from '../glyph/icons';
  import { layout } from '../lib/layout.svelte';
  import type { Family } from '../lib/cats';
  /** kind: filter (toggles), pick (a category), remove (× on the right). */
  let { on = false, glyph, family = 'money', icon, remove = false, children, onclick, label, kbd, strong = false, pressed }: { on?: boolean; glyph?: GlyphName; family?: Family; icon?: IconName; remove?: boolean; children: Snippet; onclick?: (e: MouseEvent & { currentTarget: HTMLButtonElement }) => void; label?: string; kbd?: string; strong?: boolean; /** A category that is one of a choice. */ pressed?: boolean } = $props();
</script>
<button class="chip" class:on class:cat={!!glyph} class:strong aria-pressed={pressed ?? (remove || glyph ? undefined : on)} aria-label={label} style="--i:var(--i-{family});--c:var(--c-{family})" {onclick}>
  {#if glyph}<Glyph name={glyph} size={18} />{:else if icon}<Icon name={icon} size={20} />{/if}<span class="tx">{@render children()}</span>{#if kbd && !layout.coarse}<kbd>{kbd}</kbd>{/if}{#if remove}<Icon name="x" size={15} />{/if}
</button>
<style>
  .chip { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 44px; padding: 0 13px; border-radius: 12px; font-size: .875rem; font-weight: 600; letter-spacing: -.008em; white-space: nowrap; background: var(--press); color: var(--ink); transition: background var(--t1), scale var(--t2) var(--spring); flex: none; }
  .chip:active { scale: .96; }
  .chip.on { background: var(--ink); color: var(--ground); }
  .cat { background: color-mix(in srgb, var(--c) 9%, var(--surface)); color: var(--ink); padding-left: 10px; }
  .cat :global(svg) { color: var(--i); }
  .cat.strong { background: color-mix(in srgb, var(--c) 22%, var(--surface)); color: var(--ink); }
  .tx:empty { display: none; }
  kbd { font: 600 .75rem/1 var(--font); color: var(--ink-2); margin-left: 2px; }
  @media (hover: hover) { .chip:hover { background: color-mix(in srgb, var(--press) 86%, var(--ink)); } .chip.on:hover { background: var(--ink-2); } .cat:hover { background: color-mix(in srgb, var(--c) 20%, var(--surface)); } .cat.strong:hover { background: color-mix(in srgb, var(--c) 32%, var(--surface)); } }
  @media (pointer: fine) { .chip { min-height: 36px; padding: 0 11px; } .cat { padding-left: 8px; } }
</style>
