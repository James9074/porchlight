<script lang="ts">
  /** Every transaction: search, filters, totals, selection. A list and its summary; columns on a wide screen. */
  import { onMount } from 'svelte';
  import { hotkeys } from '@fm/kit';
  import { tidy } from '@fm/data';
  import Place from '../shell/Place.svelte';
  import State from '../ui/State.svelte';
  import Btn from '../ui/Btn.svelte';
  import StaleBar from '../ui/StaleBar.svelte';
  import Skeleton from './transactions/Skeleton.svelte';
  import Search from './transactions/Search.svelte';
  import Filters from './transactions/Filters.svelte';
  import Found from './transactions/Found.svelte';
  import List from './transactions/List.svelte';
  import SelectBar from './transactions/SelectBar.svelte';
  import Summary from './transactions/Summary.svelte';
  import Wide from './transactions/Wide.svelte';
  import { tx } from './transactions/store.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { pad, openPad } from '../lib/edit.svelte';
  import { explain } from '../lib/explain.svelte';
  import { month } from '../lib/month.svelte';
  let list = $state<ReturnType<typeof List>>();
  const ready = $derived(app.ok);
  /** Back ends a selection before it leaves. */
  const picking = $derived(tx.selecting && (layout.wide || !nav.page));
  $effect(() => { if (picking) return nav.layer(() => tx.stop()); });
  /** On a fold the choosing stands in the other pane: what is open there makes way. */
  $effect(() => { if (tx.selecting && layout.fold && nav.detail) nav.closeDetail(); });
  $effect(() => { if (app.query) tx.take(); });
  $effect(() => { void tx.sig; void tx.sort; tx.save(); });
  const dock = $derived(layout.phone && layout.h >= 720);
  const free = () => ui.singleKeys && !ui.palette && !ui.prefs && !ui.keys && !pad.open && explain.id === null && !month.picking;
  const mine = () => free() && app.status === 'ready' && nav.place === 'transactions' && (!nav.page || layout.wide || layout.fold);
  const rowAt = () => (document.activeElement?.closest?.('.list [data-tx]') as HTMLElement | null)?.dataset.tx ?? null;
  function step(d: 1 | -1) { const hits = [...document.querySelectorAll<HTMLElement>('.list .hit')], i = hits.indexOf(document.activeElement as HTMLElement), n = hits[i < 0 ? 0 : i + d]; if (!n) return; if (i >= 0) list?.extend(hits[i]!.parentElement!.dataset.tx!, n.parentElement!.dataset.tx!); n.focus(); n.scrollIntoView({ block: 'nearest' }); }
  onMount(() => {
    const un = hotkeys([
      { keys: 'f', label: 'Search this list', group: 'Transactions', when: mine, run: () => document.querySelector<HTMLInputElement>('[data-tx-search]')?.focus() },
      { keys: 'x', label: 'Select', group: 'Transactions', when: mine, run: () => { const k = rowAt(); if (k) list?.toggleAt(k); else if (tx.selecting) tx.stop(); else tx.start(); } },
      { keys: 'mod+a', label: 'Select all shown', group: 'Transactions', when: mine, run: () => tx.all() },
      { keys: 'shift+arrowdown', label: 'Extend selection', group: 'Transactions', when: mine, run: () => step(1) }, { keys: 'shift+arrowup', label: 'Extend selection up', group: 'Transactions', when: mine, run: () => step(-1) },
      { keys: 'c', label: 'Category of the selected', group: 'Transactions', when: () => mine() && tx.sel.size > 0, run: () => { const rows = tx.chosen.filter((r) => tidy(app.s).actionsFor(r).categorize); if (rows.length) openPad(rows); } },
      { keys: 'escape', label: 'Clear selection', group: 'Transactions', when: () => mine() && tx.selecting, run: () => tx.stop() },
    ]);
    const caps = (e: KeyboardEvent) => { if (!e.shiftKey || !mine() || e.metaKey || e.ctrlKey || (e.target as HTMLElement).matches?.('input,textarea')) return; if (e.key === 'J' || e.key === 'K') { e.preventDefault(); e.stopPropagation(); step(e.key === 'J' ? 1 : -1); } };
    addEventListener('keydown', caps, true);
    return () => { un(); removeEventListener('keydown', caps, true); tx.settle(); };
  });
</script>
{#snippet actions()}{#if ready}<span class="ha">
  {#if layout.desk}<Btn kind="icon" icon={tx.dense ? 'minus' : 'table'} label={tx.dense ? 'Comfortable rows' : 'Compact rows'} onclick={() => tx.setDense(!tx.dense)} />{/if}
  <Btn kind={layout.desk ? 'tonal' : 'quiet'} size="s" onclick={() => (tx.selecting ? tx.stop() : tx.start())}>{tx.selecting ? 'Done' : 'Select'}</Btn>
</span>{/if}{/snippet}
{#snippet name()}<span class="pt">Transactions</span>{/snippet}
{#snippet none()}<State icon="search" title="Nothing matches" action="Clear" onclick={() => tx.clear()} />{/snippet}
{#if layout.wide && app.status === 'loading'}<Skeleton />
{:else if ready && layout.wide}
  <Wide {actions} {none} bind:list />
{:else}
  <Place name="transactions" title="Transactions" {actions} main={main} side={layout.phone || app.status === 'error' || app.blank ? undefined : side} sideTitle="Summary" bare large={!layout.tall} center={layout.tall ? name : undefined} />
{/if}
{#snippet main()}
  {#if app.status === 'loading'}<Skeleton {dock} />
  {:else if app.status === 'error'}<State icon="alert" title="Could not reach your accounts" meta={app.error} action="Try again" onclick={app.retry} />
  {:else if app.blank}<State icon="transactions" title="No transactions yet" action={app.syncWord('all', 'Sync')} busy={app.syncing} onclick={() => app.sync()} />
  {:else}
    <div class="body" class:tall={layout.tall}>
      <StaleBar inset={false} />
      {#if !dock && !layout.tall}<div class="tools" class:desk={layout.desk}><Search /></div>{/if}
      <div class="fl hide-sb" class:away={tx.selecting && layout.tall}><Filters todo={!layout.desk} />{#if layout.tall}<span class="grow"><Search /></span>{/if}</div>
      <Found />
      {#if tx.shown.length}<List bind:this={list} rows={tx.shown} sort={tx.sort} dense={tx.dense && layout.desk} months={!tx.narrowed && tx.sort === 'date'} stick={layout.desk ? -18 : layout.split ? 0 : 0} />{:else}{@render none()}{/if}
      <div class="pad"></div>
    </div>
    <div class="dock" class:hasdock={dock} style={layout.kb > 0 ? `transform:translateY(${-Math.max(0, layout.kb - 58)}px)` : ''}>{#if tx.selecting && !layout.fold}<SelectBar line={layout.h < 700} />{:else if dock && !tx.selecting}<Search dock />{/if}</div>
  {/if}
{/snippet}
{#snippet side()}<div class="sd">{#if tx.selecting && layout.fold}<div class="sb"><SelectBar flat /></div>{/if}{#if app.status === 'loading'}<Skeleton part="side" />{:else}<Summary limit={layout.desk ? 7 : 5} onmonth={(m) => list?.goMonth(m)} />{/if}</div>{/snippet}
<style>
  .body { padding: 0 var(--gut-r) 0 var(--gut); display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; flex: none; overflow-anchor: none; } .pad { height: 12px; }
  .fl { display: flex; overflow-x: auto; overscroll-behavior-x: contain; mask-image: linear-gradient(to right, #000 calc(100% - 28px), transparent); margin: 0 calc(-1 * var(--gut-r)) 0 calc(-1 * var(--gut)); padding: 2px var(--gut-r) 2px var(--gut); }
  .away { display: none; } .pt { font-weight: 680; font-size: 1.0625rem; letter-spacing: -.02em; padding-left: 4px; }
  .ha { display: inline-flex; align-items: center; gap: 8px; } .grow { flex: 1 0 200px; order: -1; margin-right: 8px; }
  .dock { overflow-anchor: none; position: sticky; bottom: 0; z-index: 6; padding: 0 12px 10px; flex: none; pointer-events: none; } .dock > :global(*) { pointer-events: auto; } .dock:empty { display: none; }
  :global(.phone) .dock { margin-top: auto; } .hasdock::before { content: ''; position: absolute; inset: 50% 0 0; z-index: -1; background: var(--ground); }
  .sb { grid-column: 1 / -1; padding: 4px 0 6px; } .sd { padding: 4px var(--gut-r) 0 4px; display: grid; gap: 6px; grid-template-columns: minmax(0, 1fr); }
  :global(.desk) .body { padding: 0; } :global(.desk) .fl { mask-image: none; margin: 0; padding: 2px; flex-wrap: wrap; overflow: visible; } :global(.desk) .fl > :global(.chips) { flex-wrap: wrap; } :global(.desk) .sd { padding: 0 0 8px; } :global(.desk .place) .dock { padding: 0 0 16px; }
  :global(.split .main) .body { padding: 8px 0 0 14px; } :global(.split) .fl { margin-left: -14px; padding-left: 14px; margin-right: 0; } :global(.tall) .sd { grid-template-columns: 1fr 1fr; padding: 16px; gap: 16px; align-items: start; }
  :global(.split) .dock, :global(.tall) .dock { padding: 0 0 10px 14px; } :global(.tall) .dock { padding: 0 16px 10px; }
</style>
