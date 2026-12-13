<script lang="ts">
  /** The bar over a place on touch layouts: title (fades in once the large one scrolls away), health, privacy, preferences. */
  import type { Snippet } from 'svelte';
  import { freshness } from '@fm/data';
  import Icon from '../glyph/Icon.svelte';
  import Btn from '../ui/Btn.svelte';
  import { app } from '../lib/app.svelte';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  let { title, stuck = false, back = false, onback, actions, plain = false, rest = '', surface = false, center, sub }: { sub?: Snippet; title: string; stuck?: boolean; back?: boolean; onback?: () => void; actions?: Snippet; plain?: boolean; rest?: string; surface?: boolean; center?: Snippet } = $props();
  /** More than the bar holds on one line: two smaller ones. */
  const long = $derived(title.length > 26);
  const bad = $derived(app.status === 'ready' ? freshness(app.s).attention.length : 0);
</script>
<header class="head" class:stuck class:surface>
  {#if back}<Btn kind="icon" icon="chevL" label="Back" onclick={() => (onback ? onback() : nav.back())} />
  {:else if !plain}<button class="me" aria-label="Preferences" onclick={() => { ui.prefs = true; }}><span><Icon name="lamp" size={20} w={2} /></span></button>{/if}
  {#if center}<span class="center">{@render center()}</span>{:else}<span class="title" class:long>{#if rest}<span class="rest" class:hide={stuck && rest !== title} aria-hidden="true">{rest}{#if sub}<span class="sub">{@render sub()}</span>{/if}</span>{/if}{#if rest !== title}<span class="st num" class:show={stuck} aria-hidden="true">{title}</span>{/if}</span>{/if}
  <span class="acts">
    {@render actions?.()}
    {#if !plain && !back}
      {#if bad}<a class="warn" href={nav.href('health')} aria-label="{bad} feeds need attention"><Icon name="alert" size={21} /><span class="num">{bad}</span></a>{/if}
      <Btn kind="icon" icon={app.hidden ? 'eyeOff' : 'eye'} label={app.hidden ? 'Show amounts' : 'Hide amounts'} onclick={() => app.setHidden(!app.hidden)} />
    {/if}
  </span>
</header>
<style>
  :global([data-big]) .head { height: auto; min-height: 48px; }
  .head { display: flex; align-items: center; gap: 6px; height: 48px; padding: 0 max(6px, env(safe-area-inset-right, 0px)) 0 max(8px, env(safe-area-inset-left, 0px)); flex: none; position: relative; z-index: 4; background: var(--ground); }
  .head::after { content: ''; position: absolute; left: 0; right: 0; bottom: 0; height: 1px; background: var(--line); opacity: 0; transition: opacity var(--t2); } .stuck::after { opacity: 1; }
  .head :global(button:focus-visible), .head :global(a:focus-visible) { outline-offset: -2px; }
  .me { width: 44px; height: 44px; display: grid; place-items: center; flex: none; border-radius: 14px; } .me span { width: 32px; height: 32px; border-radius: 11px; display: grid; place-items: center; background: var(--lamp); color: var(--on-lamp); }
  .title { flex: 1; min-width: 0; display: grid; font-weight: 660; font-size: 1.0625rem; letter-spacing: -.012em; white-space: pre; } .title > span { grid-area: 1 / 1; transition: opacity var(--t2), translate var(--t2) var(--ease); } .st { opacity: 0; translate: 0 6px; } .st.show { opacity: 1; translate: none; } .rest { font-weight: 700; letter-spacing: -.025em; } .rest.hide { opacity: 0; translate: 0 -6px; }
  .long { font-size: .875rem; white-space: normal; line-height: 1.12; } .long > span { align-self: center; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; } .long .rest:has(.sub) { font-size: .8125rem; -webkit-line-clamp: 3; line-clamp: 3; }
  .sub { display: block; letter-spacing: -.004em; white-space: nowrap; line-height: 1; } .sub :global(p) { font-size: .75rem; } .rest:has(.sub) { line-height: 1.1; align-self: center; font-size: 1rem; }
  .acts :global(.btn.tonal) { position: relative; isolation: isolate; background: none; margin-right: 10px; } .acts :global(.btn.tonal)::before { content: ''; position: absolute; inset: 5px 0; z-index: -1; border-radius: 11px; background: var(--press); }
  .surface { background: var(--surface); }
  .center { flex: 1; min-width: 0; padding-left: 2px; container: head / inline-size; }
  .acts { display: flex; align-items: center; margin-left: auto; }
  .warn { display: inline-flex; align-items: center; gap: 4px; min-width: 44px; min-height: 44px; padding: 0 8px; justify-content: center; color: var(--warn); font-weight: 680; font-size: .875rem; border-radius: 14px; }
  @media (max-height: 619px) { .head { height: 44px; } }
</style>
