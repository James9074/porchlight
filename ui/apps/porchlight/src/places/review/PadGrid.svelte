<script lang="ts">
  /** Every category in its fixed place, always on screen beside the card. Each has a key. */
  import { tidy } from '@fm/data';
  import Glyph from '../../glyph/Glyph.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { ui } from '../../lib/ui.svelte';
  import { cat } from '../../lib/cats';
  import { PAD_KEYS } from './padkeys';
  let { sug = null, onpick, onfind }: { sug?: string | null; onpick: (key: string) => void; onfind: () => void } = $props();
  const list = $derived(tidy(app.s).pad());
</script>
<div class="pad"><div class="keys" role="group" aria-label="All categories">{#each list as c, i (c.key)}{@const k = cat(c.key)}<button class="key" class:sug={sug === c.key} style="--i:var(--i-{k.family});--c:var(--c-{k.family})" onclick={() => onpick(c.key)}><span class="g"><Glyph name={k.glyph} size={20} /></span><span class="l">{c.label}</span>{#if ui.singleKeys && PAD_KEYS[i]}<kbd>{PAD_KEYS[i]!.toUpperCase()}</kbd>{/if}</button>{/each}<button class="key find" onclick={onfind}><span class="g"><Icon name="search" size={19} /></span><span class="l">Find</span>{#if ui.singleKeys}<kbd>C</kbd>{/if}</button></div></div>
<style>
  .pad { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 8px; container-type: inline-size; }
  .keys { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2px; } @container (min-width: 460px) { .keys { grid-template-columns: repeat(3, minmax(0, 1fr)); } } @container (min-width: 720px) { .keys { grid-template-columns: repeat(4, minmax(0, 1fr)); } } .find { grid-column: span 2; color: var(--ink-2); }
  .key { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 4px 10px 4px 6px; border-radius: 12px; font-size: .875rem; font-weight: 600; letter-spacing: -.008em; line-height: 1.15; text-align: left; transition: scale var(--t2) var(--spring), background var(--t1); } .g { width: 34px; height: 34px; border-radius: 11px; display: grid; place-items: center; flex: none; color: var(--i, var(--ink-2)); background: color-mix(in srgb, var(--c, var(--ink-3)) var(--tint), var(--surface)); } .l { flex: 1; min-width: 0; overflow-wrap: anywhere; } .key:active { scale: .97; } .key.sug { background: color-mix(in srgb, var(--c) 14%, var(--surface)); box-shadow: inset 0 0 0 1.75px var(--c); } kbd { font: 600 .75rem/1 var(--font); color: var(--ink-3); }
  @container (max-width: 559px) { .key { gap: 8px; padding-left: 10px; font-size: .84375rem; } .g { width: 22px; height: 22px; background: none; } .key.sug .g { background: none; } }
  @media (hover: hover) { .key:hover { background: color-mix(in srgb, var(--c, var(--ink-3)) 12%, var(--surface)); } }
</style>
