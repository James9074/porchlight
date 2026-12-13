<script lang="ts">
  import Icon from '../glyph/Icon.svelte';
  import { TABS } from './tabs';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { layout } from '../lib/layout.svelte';
  const labels = $derived(layout.w >= 900 && layout.scale < 1.4);
</script>
<nav class="rail" class:labels aria-label="Main">
  {#each TABS as t (t.place)}
    {@const on = nav.place === t.place}
    <a class:on href={nav.href(t.place)} aria-current={on ? 'page' : undefined} aria-label={t.label} title={labels ? undefined : t.label} onclick={(e) => { e.preventDefault(); nav.go(t.place); }}><span class="ic"><Icon name={t.icon} {on} size={24} /></span>{#if labels}<span class="l">{t.label}</span>{/if}</a>
  {/each}
  <button class="find" aria-label="Search" onclick={() => { ui.palette = true; }}><Icon name="search" size={23} w={2.1} /></button>
</nav>
<style>
  .rail { position: absolute; left: 0; top: 0; bottom: 0; width: 60px; display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 8px 0 8px env(safe-area-inset-left, 0px); background: var(--surface); box-shadow: 1px 0 0 var(--line); z-index: 3; }
  .labels { width: 84px; }
  a { width: 100%; min-height: 60px; display: grid; justify-items: center; align-content: center; gap: 3px; color: var(--ink-2); font-size: .75rem; font-weight: 600; letter-spacing: -.02em; border-radius: 14px; }
  .labels a { min-height: 66px; }
  a.on { color: var(--ink); } .ic { display: grid; place-items: center; width: 48px; height: 32px; border-radius: 11px; } a.on .ic { background: var(--lamp); color: var(--on-lamp); }
  .find { width: 48px; height: 48px; margin-top: auto; display: grid; place-items: center; border-radius: 16px; color: var(--ink); background: var(--press); }
</style>
