<script lang="ts">
  /** One feed: shape says its state, the date says its age, and one button does the one thing. */
  import { rel, type Feed } from '@fm/data';
  import Icon from '../../glyph/Icon.svelte';
  import Btn from '../../ui/Btn.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { fmtDate } from '../../lib/fmt';
  let { feed: x, onedit }: { feed: Feed; onedit: (f: Feed) => void } = $props();
  let busy = $state(false);
  const CODE: Record<Feed['code'], string> = { fresh: '', waiting: 'Prior close', behind: 'Prior close', old: 'Old', error: 'Needs a new sign-in' };
  /** A new sign-in happens at the bank: nothing here can do it, so nothing pretends to. */
  const scope = $derived(x.kind === 'brokerage' ? 'brokerage' as const : 'bank' as const);
  const label = $derived(x.action === 'sync' ? app.syncWord(scope, 'Sync') : x.action === 'refresh' ? 'Check' : x.action === 'edit' ? 'Edit' : '');
  const touches = $derived(x.affects.map((a) => a.label).filter((l) => l !== x.label));
  async function act() {
    if (x.action === 'edit') { onedit(x); return; }
    if (x.action === 'refresh') { busy = true; await app.checkAsset(Number(x.accountKey?.split(':')[1]), x.label); busy = false; return; }
    await app.sync(scope, { inline: true });
  }
  const href = $derived(x.accountKey ? nav.href('account', x.accountKey) : x.id.startsWith('price:') ? nav.href('investments', x.id.slice(6)) : x.kind === 'brokerage' ? nav.href('investments') : x.kind === 'reference' ? nav.href('plan') : null);
</script>
<div class="r {x.state}">
  <span class="ic"><Icon name={x.state === 'broken' ? 'alert' : x.state === 'late' ? 'clock' : 'check'} size={20} w={x.state === 'ok' ? 2.4 : 2} /></span>
  {#if href}<a class="cover" {href} aria-label={x.label}></a>{/if}
  <span class="mid"><span class="t-row">{x.label}</span>
    <span class="t-meta num">{x.lastData ? `${fmtDate(x.lastData, x.lastData.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'mdy')}${x.state === 'ok' ? '' : ', ' + rel(x.lastData, app.today)}` : 'No date'}{CODE[x.code] && (x.state === 'ok' || x.code === 'error') && x.code !== 'old' ? ` · ${CODE[x.code]}` : ''}</span>
    {#if x.state !== 'ok' && touches.length}<span class="t-meta af">{touches.join(', ')}</span>{/if}</span>
  {#if x.action === 'sync' && app.armedText(scope)}<span class="t-meta num asks" role="status">{app.armedText(scope)}</span>{/if}
  {#if label}<Btn kind="tonal" size="s" disabled={busy || app.syncing} onclick={act}>{busy ? '…' : label}</Btn>{/if}
</div>
<style>
  .r { position: relative; } .cover { position: absolute; inset: 0; } .cover:focus-visible { outline-offset: -3px; border-radius: 16px; } .r :global(.btn) { position: relative; z-index: 1; }
  .r { display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 10px 14px 10px 16px; } .r + :global(.r) { border-top: 1px solid var(--line); } .ic { flex: none; color: var(--up); align-self: flex-start; margin-top: 8px; } .late .ic { color: var(--warn); } .broken .ic { color: var(--down); }
  .mid .t-meta { white-space: normal; } .mid { flex: 1; min-width: 0; display: grid; gap: 2px; } @media (hover: hover) { .r:has(.cover:hover) { background: var(--sunk); } }
  .af { color: var(--ink-3); } .asks { color: var(--warn); }
</style>
