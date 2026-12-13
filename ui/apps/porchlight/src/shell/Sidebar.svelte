<script lang="ts">
  import { accountList, freshness, measure } from '@fm/data';
  import Icon from '../glyph/Icon.svelte';
  import StaleBar from '../ui/StaleBar.svelte';
  import { notice } from '../lib/notice.svelte';
  import { TABS } from './tabs';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { money } from '../lib/fmt';
  import { keyLabel } from '@fm/kit';
  const slim = $derived(ui.collapsed && !layout.wide);
  const ready = $derived(app.status === 'ready');
  const accounts = $derived(ready ? accountList(app.s).filter((a) => Math.abs(a.value) >= 1) : []);
  const bad = $derived(ready ? freshness(app.s).attention : []);
  /** Where the accounts stand in their own columns, the list here is its first line. */
  const brief = $derived(layout.wide && (nav.place === 'accounts' || layout.cls === 'ultra' && nav.place === 'home'));
  const worth = $derived(ready ? measure(app.s, 'everything') : undefined);
</script>
<nav class="side" class:slim aria-label="Main">
  <div class="brand"><span class="mark"><Icon name="lamp" size={22} w={2} /></span>{#if !slim}<span class="name">Porchlight</span>{/if}</div>
  <button class="find" onclick={() => { ui.palette = true; }} aria-label={slim ? 'Search' : undefined} title={slim ? 'Search (/)' : undefined}><Icon name="search" size={19} w={2.1} />{#if !slim}<span>Search</span><kbd>{keyLabel('mod+k')}</kbd>{/if}</button>
  <ul>
    {#each TABS as t (t.place)}
      {@const on = nav.place === t.place}
      <li><a class="tab" class:on href={nav.href(t.place)} aria-current={on ? 'page' : undefined} aria-label={t.label} title={slim ? `${t.label} (G ${t.key})` : undefined} onclick={(e) => { e.preventDefault(); nav.go(t.place); }}><Icon name={t.icon} {on} size={22} />{#if !slim}<span>{t.label}</span>{/if}</a></li>
    {/each}
  </ul>
  {#if !slim && worth?.value != null}
    <div class="accts scroll">
      <a class="total" href={nav.href('accounts')}><span>Net worth</span><span class="num">{money(worth.value)}</span></a>
      {#if !brief}<ul>
        {#each accounts as a (a.key)}
          {@const cur = nav.page?.page === 'account' && nav.href('account', a.key) === nav.href('account', nav.page.arg)}
          <li><a class="acct" class:on={cur} href={nav.href('account', a.key)} aria-current={cur ? 'page' : undefined}><span class="nm">{a.group === 'home' ? 'Home equity' : a.name.short}</span>{#if a.stale && a.group !== 'home'}<span class="old" title="Balance is old"><Icon name="clock" size={14} w={2.2} /><span class="sr">old balance</span></span>{/if}<span class="num v">{#if a.group === 'home'}<span class="ap">≈</span>{/if}{money(a.value)}</span></a></li>
        {/each}
      </ul>{/if}
    </div>
  {/if}
  {#if !slim}<div class="old-bar"><StaleBar side inset={false} /></div>{/if}
  <div class="foot">
    {#if slim && notice.now}<button class="ft warn" aria-label="{notice.now.short}. {notice.now.action}" title={notice.now.short} onclick={notice.now.run}><Icon name="clock" size={20} /></button>{/if}
    {#if bad.length}<a class="ft warn" href={nav.href('health')} aria-label="{bad.length} feeds need attention" title="Data health"><Icon name="alert" size={20} />{#if !slim}<span class="num">{bad.length}</span>{/if}</a>{/if}
    <button class="ft" class:spin={app.refreshing || app.syncing} aria-label="Refresh" title="Refresh (⇧R)" onclick={app.refresh}><Icon name="sync" size={20} /></button>
    <button class="ft" aria-label={app.hidden ? 'Show amounts' : 'Hide amounts'} aria-pressed={app.hidden} title="Hide amounts (M)" onclick={() => app.setHidden(!app.hidden)}><Icon name={app.hidden ? 'eyeOff' : 'eye'} size={20} /></button>
    <button class="ft" aria-label="Preferences" title="Preferences (,)" onclick={() => { ui.prefs = true; }}><Icon name="sliders" size={20} /></button>
    {#if !layout.wide}<button class="ft col" aria-label={slim ? 'Expand sidebar' : 'Collapse sidebar'} title="Sidebar (\)" onclick={() => ui.setCollapsed(!ui.collapsed)}><Icon name="sidebar" size={20} /></button>{/if}
  </div>
</nav>
<style>
  .side { display: flex; flex-direction: column; min-height: 0; height: 100%; padding: 18px 14px 14px; gap: 12px; }
  .slim { align-items: center; padding: 18px 10px 14px; }
  .brand { display: flex; align-items: center; gap: 11px; padding: 0 6px; min-height: 40px; flex: none; }
  .mark { width: 36px; height: 36px; border-radius: 12px; display: grid; place-items: center; background: var(--lamp); color: var(--on-lamp); }
  .name { font-size: 1.1875rem; font-weight: 700; letter-spacing: -.025em; }
  .find { display: flex; align-items: center; gap: 10px; min-height: 42px; padding: 0 12px; border-radius: var(--r-m); background: var(--press); color: var(--ink-2); font-weight: 560; font-size: .9375rem; flex: none; } .find kbd { margin-left: auto; font: 600 .75rem/1 var(--font); color: var(--ink-3); }
  .slim .find { width: 44px; justify-content: center; padding: 0; }
  ul { display: grid; gap: 2px; flex: none; }
  .tab { display: flex; align-items: center; gap: 12px; min-height: 42px; padding: 0 12px; border-radius: var(--r-m); font-weight: 600; font-size: .9375rem; color: var(--ink-2); }
  .slim .tab { width: 44px; padding: 0; justify-content: center; }
  .tab.on { background: var(--surface); color: var(--ink); box-shadow: var(--e1); } .tab.on :global(svg) { color: var(--lamp-mark); }
  .accts { flex: 1 1 auto; min-height: 0; margin: 4px -8px 0; padding: 10px 8px 0; border-top: 1px solid var(--line); }
  .total, .acct { display: flex; align-items: center; gap: 8px; min-height: 34px; padding: 0 12px; border-radius: 10px; font-size: .875rem; }
  .total { font-weight: 680; justify-content: space-between; min-height: 38px; } .acct { color: var(--ink-2); font-weight: 530; } .acct .v { margin-left: auto; color: var(--ink); font-weight: 560; } .acct.on { background: var(--surface); } .old { color: var(--warn); }
  .old-bar { margin-top: auto; flex: none; } .old-bar:empty { display: none; } .old-bar:not(:empty) + .foot { margin-top: 0; }
  .foot { display: flex; align-items: center; gap: 2px; margin-top: auto; flex: none; padding-top: 4px; } .slim .foot { flex-direction: column; }
  .ft { display: inline-flex; align-items: center; justify-content: center; gap: 5px; min-width: 38px; height: 38px; border-radius: 12px; color: var(--ink-2); font-weight: 650; font-size: .875rem; } .warn { color: var(--warn); padding: 0 8px; } .col { margin-left: auto; } .slim .col { margin: 0; }
  .spin :global(svg) { animation: s 1s linear infinite; } @keyframes s { to { rotate: 360deg; } }
  @media (hover: hover) { .tab:hover:not(.on), .acct:hover, .total:hover, .ft:hover { background: var(--press); color: var(--ink); } .find:hover { color: var(--ink); } }
</style>
