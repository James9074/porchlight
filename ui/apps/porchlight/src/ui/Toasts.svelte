<script lang="ts">
  import { toasts } from '@fm/kit';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { app } from '../lib/app.svelte';
  import Icon from '../glyph/Icon.svelte';
  const lost = $derived(app.unsaved), one = $derived(lost.length === 1 ? lost[0]! : null);
  const lostText = $derived(one ? (one.text.startsWith('Undo: ') ? `${one.unsure ? 'May not be undone:' : 'Could not undo'} ${one.text.slice(6)}` : `${one.unsure ? 'May not be saved' : 'Not saved'}: ${one.text}`) : `${lost.length} changes ${lost.some((x) => x.unsure) ? 'may not be' : 'not'} saved`);
  const why = $derived([...new Set(lost.map((x) => x.why).filter(Boolean))]);
  const last = $derived(toasts.list[toasts.list.length - 1]);
</script>
<div class="host {layout.cls}" class:over={layout.phone && !!nav.detail} style="--kb:{layout.kb}px;--dock:{nav.detail && layout.phone ? 0 : ui.dock}px" role="status" aria-live="polite">
  {#if lost.length}<div class="toast error lost"><span class="ic"><Icon name="alert" size={18} w={2.4} /></span><span class="tx">{lostText}{#if why.length === 1}<small>{why[0]}</small>{/if}</span><button onclick={app.retryUnsaved}>Retry</button><button class="x" aria-label="Leave it unsaved" onclick={app.dropUnsaved}><Icon name="x" size={18} /></button></div>{/if}
  {#if last}{#key last.id}
    {#if app.quiet.has(last.id)}<span class="sr said">{last.text}</span>{:else}<div class="toast {last.tone}"><span class="ic" class:spin={app.saving && !!last.undo}><Icon name={last.tone === 'error' ? 'alert' : app.saving && last.undo ? 'sync' : 'check'} size={18} w={2.4} /></span><span class="tx">{last.text}</span>{#if last.undo}<button onclick={last.undo}>Undo</button>{:else if last.action}<button onclick={last.action.run}>{last.action.label}</button>{:else}<button class="x" aria-label="Dismiss" onclick={() => toasts.dismiss(last.id)}><Icon name="x" size={18} /></button>{/if}</div>{/if}
  {/key}{/if}
</div>
<style>
  .host { position: fixed; z-index: 80; left: 0; right: 0; bottom: calc(76px + var(--dock, 0px) + env(safe-area-inset-bottom, 0px)); display: grid; gap: 8px; justify-items: center; pointer-events: none; padding: 0 12px; }
  .phone { bottom: calc(64px + var(--dock, 0px) + var(--kb, 0px) + env(safe-area-inset-bottom, 0px)); } .phone.over { bottom: calc(12px + env(safe-area-inset-bottom, 0px)); } .phone .toast { width: 100%; } .phone .tx { flex: 1; }
  .split, .desk, .wide, .ultra { bottom: calc(20px + var(--dock, 0px)); } .split { right: calc(50% + 12px); left: 72px; }
  .toast { pointer-events: auto; display: flex; align-items: center; gap: 10px; min-height: 50px; max-width: min(460px, 100%); padding: 3px 5px 3px 16px; border-radius: 16px; background: var(--ink); color: var(--ground); box-shadow: var(--e2); font-size: .9375rem; font-weight: 550; animation: in var(--t3) var(--spring); }
  .ic { color: var(--lamp); } :global(:root[data-theme='dark']) .ic { color: var(--lamp-text); }
  .spin { animation: s .9s linear infinite; } @keyframes s { to { rotate: 360deg; } }
  .tx { min-width: 0; overflow-wrap: anywhere; padding: 8px 0; } small { display: block; font-size: .8125rem; font-weight: 500; opacity: .82; }
  .lost button + .x { margin-left: -10px; }
  button { min-height: 44px; padding: 0 14px; font-weight: 680; color: inherit; border-radius: 12px; text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 2px; text-decoration-color: var(--lamp); } .x { min-width: 44px; padding: 0; display: grid; place-items: center; opacity: .7; }
  @media (hover: hover) { button:hover { background: color-mix(in srgb, var(--ground) 14%, transparent); } }
  @keyframes in { from { translate: 0 16px; opacity: 0; } }
</style>
