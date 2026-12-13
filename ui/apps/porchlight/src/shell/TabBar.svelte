<script lang="ts">
  import Icon from '../glyph/Icon.svelte';
  import { TABS } from './tabs';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
</script>
<nav class="bar" aria-label="Main">
  {#each TABS as t (t.place)}
    {@const on = nav.place === t.place}
    <a class:on aria-label={t.label} href={nav.href(t.place)} aria-current={on ? 'page' : undefined} onclick={(e) => { e.preventDefault(); nav.go(t.place); }}><span class="ic"><Icon name={t.icon} {on} size={24} /></span><span class="l">{t.label}</span></a>
  {/each}
  <button class="find" aria-label="Search" onclick={() => { ui.palette = true; }}><Icon name="search" size={22} w={2.1} /></button>
</nav>
<style>
  :global([data-big]) .l { position: absolute; clip-path: inset(50%); }
  .bar { display: flex; align-items: stretch; height: 58px; padding: 0 max(4px, env(safe-area-inset-left, 0px)) 0 max(4px, env(safe-area-inset-right, 0px)); background: var(--surface); box-shadow: 0 -1px 0 var(--line); }
  a { flex: 1 1 auto; min-width: 44px; display: grid; justify-items: center; align-content: center; gap: 2px; color: var(--ink-2); font-size: .75rem; font-weight: 600; letter-spacing: -.012em; padding: 0 1px; border-radius: 14px; }
  a.on { color: var(--ink); }
  .ic { display: grid; place-items: center; width: 52px; height: 28px; border-radius: 10px; transition: background var(--t2), color var(--t2); }
  a.on .ic { background: var(--lamp); color: var(--on-lamp); }
  a:active .ic { scale: .92; } .ic { transition: scale var(--t2) var(--spring), background var(--t2); }
  .find { flex: 0 0 48px; display: grid; place-items: center; color: var(--ink); align-self: center; height: 48px; border-radius: 16px; }
  .find:active { background: var(--press); }
  .bar { container-type: inline-size; } @container (max-width: 385px) { a { letter-spacing: -.035em; } .find { flex-basis: 40px; } .ic { width: 44px; } }
  @media (max-height: 619px) { .bar { height: 52px; } a { gap: 0; } .ic { height: 26px; } }
  @media (max-width: 349px) { .l { position: absolute; clip-path: inset(50%); } a { min-width: 0; } }
  @media (max-width: 385px) { a { letter-spacing: -.03em; } .find { flex-basis: 42px; } .ic { width: 46px; } }
</style>
