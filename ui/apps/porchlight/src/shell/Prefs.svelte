<script lang="ts">
  import { freshness } from '@fm/data';
  import { authOn } from '@fm/kit';
  import Sheet from '../ui/Sheet.svelte';
  import Seg from '../ui/Seg.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { app, type Mode } from '../lib/app.svelte';
  import { stamp } from '../lib/fmt';
  import { ui } from '../lib/ui.svelte';
  import { nav } from '../lib/nav.svelte';
  import { layout } from '../lib/layout.svelte';
  const f = $derived(app.status === 'ready' ? freshness(app.s) : null);
  const last = $derived(f?.feeds.reduce<string | null>((m, x) => (x.checkedAt && (!m || x.checkedAt > m) ? x.checkedAt : m), null));
  const close = () => { ui.prefs = false; };
  const demo = import.meta.env.DEV;
  const MODES: { value: Mode; label: string }[] = [{ value: 'normal', label: 'Normal' }, { value: 'empty', label: 'Empty' }, { value: 'stale', label: 'Stale' }];
  const asks = $derived(app.armedText('all'));
  let auth = $state(false); void authOn().then((v) => { auth = v; });
</script>
<Sheet title="Preferences" onclose={close} width={480}>
  <div class="p">
    <div class="item col"><span class="t-row">Theme</span><Seg label="Theme" fill value={app.theme} onchange={(v) => app.setTheme(v)} options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} /></div>
    <label class="item"><Icon name={app.hidden ? 'eyeOff' : 'eye'} /><span class="t-row">Hide amounts</span><input type="checkbox" role="switch" checked={app.hidden} onchange={(e) => app.setHidden(e.currentTarget.checked)} /><span class="sw" aria-hidden="true"></span></label>
    {#if layout.desk}<label class="item"><Icon name="keyboard" /><span class="t-row">Single-key shortcuts</span><input type="checkbox" role="switch" checked={ui.singleKeys} onchange={(e) => ui.setSingleKeys(e.currentTarget.checked)} /><span class="sw" aria-hidden="true"></span></label>{/if}
    <a class="item" href={nav.href('health')} onclick={close}><Icon name="alert" /><span class="t-row">Data health</span>{#if f}<span class="t-meta num">{f.attention.length ? `${f.attention.length} to check` : 'All good'}</span>{/if}<Icon name="chevR" size={18} w={2.2} /></a>
    <a class="item" href={nav.href('rules')} onclick={close}><Icon name="filter" /><span class="t-row">Rules</span><Icon name="chevR" size={18} w={2.2} /></a>
    <button class="item" onclick={() => app.sync('all', { inline: true })} disabled={app.syncing}><Icon name="sync" /><span class="t-row">{app.syncWord()}</span>{#if asks}<span class="t-meta num asks" role="status">{asks}</span>{:else if last}<span class="t-meta num">{stamp(last, app.today)}</span>{/if}</button>
    {#if layout.desk}<button class="item" onclick={() => { close(); ui.keys = true; }}><Icon name="keyboard" /><span class="t-row">Keyboard shortcuts</span><Icon name="chevR" size={18} w={2.2} /></button>{/if}
    {#if auth}<form method="POST" action="/auth/logout"><button class="item out"><span class="t-row">Sign out</span></button></form>{/if}
    {#if demo}<div class="item col"><span class="t-row">Demo data</span><Seg label="Demo data" fill size="s" value={app.mode} onchange={(v) => app.setMode(v)} options={MODES} /></div>{/if}
  </div>
</Sheet>
<style>
  .p { display: grid; } .item { position: relative; display: flex; align-items: center; gap: 12px; min-height: 54px; width: 100%; text-align: left; border-radius: 12px; } .item :global(svg) { color: var(--ink-2); } .item + .item { border-top: 1px solid var(--line); border-radius: 0; }
  .col { flex-direction: column; align-items: stretch; gap: 10px; padding: 12px 0 16px; } .col :global(.seg button) { padding: 0 4px; }
  form { border-top: 1px solid var(--line); } .out { color: var(--ink-2); }
  .asks { color: var(--warn); font-weight: 600; }
  .item .t-row { flex: 1; } input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; margin: 0; cursor: pointer; }
  .sw { width: 46px; height: 28px; border-radius: 99px; background: var(--line-2); position: relative; flex: none; transition: background var(--t2); } .sw::after { content: ''; position: absolute; width: 22px; height: 22px; left: 3px; top: 3px; border-radius: 99px; background: #fff; transition: translate var(--t3) var(--spring); box-shadow: 0 1px 3px rgb(0 0 0 / .25); }
  input:checked + .sw { background: var(--lamp); } input:checked + .sw::after { translate: 18px 0; } input:focus-visible + .sw { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
</style>
