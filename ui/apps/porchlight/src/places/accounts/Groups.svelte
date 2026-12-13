<script lang="ts">
  /** Every account, grouped, adding up to the figure above under the same lens. */
  import { accountHistory } from '@fm/data';
  import Section from '../../ui/Section.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Money from '../../ui/Money.svelte';
  import Delta from '../../ui/Delta.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Spark from '../../chart/Spark.svelte';
  import { roving } from '@fm/kit';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, fmtDate, count } from '../../lib/fmt';
  import { acc, rangeStart } from './state.svelte';
  import { archived, groups, type Line } from './groups';
  import type { GroupId } from './measures';
  let { only, spark = true, past = true }: { only?: readonly GroupId[]; spark?: boolean; past?: boolean } = $props();
  const gs = $derived(groups(app.s, acc.lens).filter((g) => !only || only.includes(g.id)));
  const arch = $derived(past ? archived(app.s) : []);
  let zero = $state.raw<ReadonlySet<string>>(new Set()), showArch = $state(false);
  const flip = (id: string) => { const n = new Set(zero); if (!n.delete(id)) n.add(id); zero = n; };
  const here = (l: Line) => nav.page?.page === 'account' && nav.href('account', nav.page.arg) === l.href;
  let el = $state<HTMLElement>();
  /** Beside or above an open page, the line it belongs to stays in view. */
  $effect(() => { const k = nav.page ? nav.page.page + nav.page.arg : ''; if (!k || layout.phone || layout.cls === 'desk') return; const t = setTimeout(() => { el?.querySelector('.sel')?.scrollIntoView({ block: 'nearest' }); }, 90); return () => clearTimeout(t); });
  const hist = (l: Line): number[] => { if (!l.hist) return []; const from = rangeStart(app.s, acc.range); return accountHistory(app.s, l.key)?.points.filter((p) => p.date >= from).map((p) => p.value) ?? []; };
</script>
{#snippet row(l: Line, off = false)}
  {@const ys = spark && !off ? hist(l) : []}
  <a class="row" class:sel={here(l)} class:off href={l.href} aria-current={here(l) ? 'page' : undefined}>
    <Tile glyph={l.glyph} family={l.family} />
    <span class="mid"><span class="t-row">{l.label}</span><span class="t-meta sub">{#if l.stale}<span class="old"><Icon name="clock" size={14} w={2.2} />{l.asOf ? fmtDate(l.asOf, l.asOf.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'my') : 'Entered by hand'}</span>{:else if l.sub}<span>{l.sub}</span>{:else if l.asOf && l.asOf < app.today}<span class="num">{fmtDate(l.asOf)}</span>{/if}</span></span>
    {#if ys.length > 8}<span class="sp" aria-hidden="true"><Spark {ys} w={96} h={34} color="var(--ink-3)" fill={false} dot={false} /></span>{/if}
    <span class="fig"><span class="t-row"><Money v={l.value} cents={!l.est} estimate={l.est} flat /></span>{#if l.day}<Delta v={l.day} size="s" est={l.est} />{:else if l.pending}<span class="t-meta">–</span>{/if}</span>
  </a>
{/snippet}
<div class="gs" bind:this={el} use:roving={{ selector: '.row' }}>
  {#each gs as g (g.id)}
    <Section title={g.label} href={g.href} meta="{g.est ? '≈' : ''}{money(g.total)}">
      <div>{#each g.lines as l (l.id)}{@render row(l)}{/each}
        {#if g.zero.length === 1}{@render row(g.zero[0]!, true)}{:else if g.zero.length}{#if zero.has(g.id)}{#each g.zero as l (l.id)}{@render row(l, true)}{/each}{/if}<button class="more t-meta" aria-expanded={zero.has(g.id)} onclick={() => flip(g.id)}><span>{count(g.zero.length)} at zero</span><span class="num z">{zero.has(g.id) ? 'Hide' : money(0)}</span><Icon name={zero.has(g.id) ? 'chevU' : 'chevD'} size={16} w={2.2} /></button>{/if}
      </div>
    </Section>
  {/each}
  {#if arch.length}<div class="arch"><button class="more t-meta" aria-expanded={showArch} onclick={() => { showArch = !showArch; }}><Icon name="archive" size={17} /><span>Archived</span><span class="num z">{count(arch.length)}</span><Icon name={showArch ? 'chevU' : 'chevD'} size={16} w={2.2} /></button>
    {#if showArch}<div class="card">{#each arch as a (a.key)}<a class="row off" href={nav.href('account', a.key)}><span class="mid"><span class="t-row">{a.label}</span><span class="t-meta sub">{a.sub}{a.duplicate ? ' · copy' : ''}</span></span><Icon name="chevR" size={16} w={2.2} /></a>{/each}</div>{/if}</div>{/if}
</div>
<style>
  .gs { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; container-type: inline-size; }
  .row { position: relative; scroll-margin: 64px 0; display: flex; align-items: center; flex-wrap: wrap; gap: 2px 12px; min-height: 62px; padding: 9px 16px; } .row + .row::before { content: ''; position: absolute; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); }
  .mid { flex: 1 1 7rem; min-width: 0; display: grid; gap: 1px; } .sub { display: flex; align-items: center; gap: 5px; min-height: 1.1em; } .old { display: inline-flex; align-items: center; gap: 4px; color: var(--warn); font-weight: 600; }
  .fig { margin-left: auto; min-width: 108px; display: grid; justify-items: end; gap: 1px; flex: none; } .sp { display: none; }
  .off { color: var(--ink-2); } .off .t-row { font-weight: 540; }
  .sel { background: var(--lamp-tint); } .sel::before, .sel + .row::before { opacity: 0; }
  .more { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 46px; padding: 0 16px; border-top: 1px solid var(--line); } .more .z { margin-left: auto; } .more :global(svg) { color: var(--ink-3); } .arch .more { border: 0; border-radius: 14px; padding: 0 4px; } .arch .more .z { margin-left: auto; }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .card .row + .row::before { left: 16px; } .card :global(svg) { color: var(--ink-3); }
  @media (hover: hover) { .row:hover { background: var(--sunk); } .sel:hover { background: var(--lamp-tint); } .more:hover { background: var(--sunk); } .arch .more:hover { background: var(--press); } } .row:focus-visible, .more:focus-visible { outline-offset: -3px; border-radius: 16px; } .row:active { background: var(--press); }
  @container (min-width: 430px) { .sp { display: block; margin-right: 8px; } }
</style>
