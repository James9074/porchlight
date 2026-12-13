<script lang="ts">
  /** Where every figure comes from, how old it is, and the one thing that helps. Worst first. */
  import type { Snippet } from 'svelte';
  import { freshness, type Feed } from '@fm/data';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Cols from '../accounts/Cols.svelte';
  import AssetSheet from '../accounts/AssetSheet.svelte';
  import FeedRow from '../health/FeedRow.svelte';
  import Duplicates from '../health/Duplicates.svelte';
  import Connections from '../health/Connections.svelte';
  import '../accounts/measures';
  import { app } from '../../lib/app.svelte';
  import { count, stamp } from '../../lib/fmt';
  let { arg }: { arg: string | null } = $props(); void (() => arg);
  const ok = $derived(app.ok);
  const f = $derived(ok ? freshness(app.s) : null);
  const good = $derived(f ? f.feeds.filter((x) => x.state === 'ok') : []);
  const broken = $derived(f ? f.attention.filter((x) => x.state === 'broken') : []), late = $derived(f ? f.attention.filter((x) => x.state === 'late') : []);
  let edit = $state<number | null>(null), all = $state(false), bodyW = $state(0);
  const onedit = (x: Feed) => { const id = Number(x.accountKey?.split(':')[1]); if (id) edit = id; };
  const plan = (w: number): { cols: Snippet[][]; widths?: string } => (w >= 1300 ? { cols: [[sum, fix, tardy], [fine, pair]], widths: 'minmax(0,1fr) minmax(0,1.5fr)' } : w >= 780 ? { cols: [[sum, fix, tardy], [fine, conn, dup]], widths: 'minmax(0,1.1fr) minmax(0,1fr)' } : { cols: [[sum, fix, tardy, fine, conn, dup]] });
  const asks = $derived(app.armedText('all'));
  const checked = $derived(f?.feeds.reduce<string | null>((m, x) => (x.checkedAt && (!m || x.checkedAt > m) ? x.checkedAt : m), null) ?? null);
</script>
{#snippet sum()}{#if f}<section class="sum" aria-label="Summary">
  <div class="bar" role="img" aria-label="{f.broken} broken, {f.late} late, {f.ok} good"><span class="b" style="flex:{f.broken}"></span><span class="l" style="flex:{f.late}"></span><span class="g" style="flex:{f.ok}"></span></div>
  <div class="k"><span><i class="b"></i><b class="num">{count(f.broken)}</b> Broken</span><span><i class="l"></i><b class="num">{count(f.late)}</b> Late</span><span><i class="g"></i><b class="num">{count(f.ok)}</b> Good</span></div>
  <div class="s"><span class="t-meta num" class:asks={!!asks}>{asks || (checked ? `Checked ${stamp(checked, app.today)}` : '')}</span><Btn kind="primary" icon="sync" disabled={app.syncing} onclick={() => app.sync('all', { inline: true })}>{app.syncWord()}</Btn></div>
  {#if app.synced}<div class="res" role="status"><span class="t-row">{app.synced.failed ? 'Sync failed' : `Synced ${stamp(app.synced.at, app.today)}, ${app.synced.added ? `${count(app.synced.added)} new` : 'nothing new'}`}</span>{#if app.synced.errors.length}<ul>{#each app.synced.errors as e, i (i)}<li class="t-meta">{e}</li>{/each}</ul>{/if}</div>{/if}
</section>{/if}{/snippet}
{#snippet fix()}{#if broken.length}<Section title="Broken"><div>{#each broken as x (x.id)}<FeedRow feed={x} {onedit} />{/each}</div></Section>{/if}{/snippet}
{#snippet tardy()}{#if late.length}<Section title="Late"><div>{#each late as x (x.id)}<FeedRow feed={x} {onedit} />{/each}</div></Section>{/if}{/snippet}
{#snippet fine()}{#if bodyW >= 780}<Section title="Good"><div class:g2={bodyW >= 1300}>{#each good as x (x.id)}<FeedRow feed={x} {onedit} />{/each}</div></Section>{:else}<div class="gd"><button class="more t-row" aria-expanded={all} onclick={() => { all = !all; }}><span class="ok"><Icon name="check" size={20} w={2.4} /></span><span>{count(good.length)} up to date</span><Icon name={all ? 'chevU' : 'chevD'} size={18} w={2.2} /></button>{#if all}<div>{#each good as x (x.id)}<FeedRow feed={x} {onedit} />{/each}</div>{/if}</div>{/if}{/snippet}
{#snippet conn()}<Section title="Connections"><Connections /></Section>{/snippet}
{#snippet pair()}<div class="pr">{@render conn()}{@render dup()}</div>{/snippet}
{#snippet dup()}<Section title="Copies"><Duplicates /></Section>{/snippet}
<Page id="health" title="Data health"><Gate>{#if f}<div bind:clientWidth={bodyW}><Cols {plan} /></div>{/if}</Gate></Page>
{#if edit !== null}<AssetSheet id={edit} onclose={() => { edit = null; }} />{/if}
<style>
  .pr { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; align-items: start; } .g2 { display: grid; grid-template-columns: 1fr 1fr; } .g2 > :global(.r:nth-child(2)) { border-top: 0; } .g2 > :global(.r:nth-child(even)) { border-left: 1px solid var(--line); }
  .gd { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .more { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 60px; padding: 8px 16px; } .more > :global(svg) { margin-left: auto; color: var(--ink-3); } .ok { color: var(--up); } .gd > div { border-top: 1px solid var(--line); }
  .sum { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px; display: grid; gap: 12px; } .bar { display: flex; gap: 2px; height: 14px; border-radius: 7px; overflow: clip; } .bar span { min-width: 4px; } .b { background: var(--down); } .l { background: var(--warn); } .g { background: var(--up); }
  .k { display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center; } .k span { display: inline-flex; align-items: center; gap: 7px; font-size: .9375rem; color: var(--ink-2); font-weight: 520; } .k b { color: var(--ink); font-weight: 660; } i { width: 11px; height: 11px; border-radius: 4px; } .s { display: flex; justify-content: space-between; align-items: center; gap: 12px; } .asks { color: var(--warn); font-weight: 600; }
  .res { border-top: 1px solid var(--line); padding-top: 12px; display: grid; gap: 6px; } .res ul { display: grid; gap: 4px; } .res li { color: var(--warn); overflow-wrap: anywhere; } 
</style>
