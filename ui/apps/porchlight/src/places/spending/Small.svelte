<script lang="ts">
  /** Short lists beside the categories: biggest purchases, merchants, refunds. */
  import { spending } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import TxRow from '../../ui/TxRow.svelte';
  import State from '../../ui/State.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Tile from '../../ui/Tile.svelte';
  import { cat } from '../../lib/cats';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { payee, behind } from '../../lib/payee';
  import { money, fmtDate, count, maskName } from '../../lib/fmt';
  let { kind, range, node, limit = 6, bars = false }: { kind: 'biggest' | 'oneoffs' | 'merchants' | 'refunds'; range: string; node?: string; limit?: number; /** Inside one category: a share bar instead of the glyph. */ bars?: boolean } = $props();
  const rows = $derived(kind === 'oneoffs' ? spending(app.s).biggest(range, limit, { oneOffs: true }) : kind === 'biggest' ? spending(app.s).rows({ range, node, sort: 'size', limit }).filter((r) => r.out > 0) : []);
  const mer = $derived(kind === 'merchants' ? spending(app.s).merchants(range, node ? { node } : {}).filter((m) => m.total > 0) : []);
  const refs = $derived(kind === 'refunds' ? spending(app.s).refunds(range).filter((r) => !node || r.node === node) : []);
  let all = $state(false);
  const person = (key: string) => spending(app.s).rows({ range, merchant: key, limit: 1 })[0]?.person ?? false;
</script>
{#if kind === 'biggest' || kind === 'oneoffs'}{#each rows as r (r.key)}<div class="ln"><TxRow row={r} date account={false} /></div>{/each}{#if !rows.length}<State compact icon="check" title="Nothing yet" />{/if}
{:else if kind === 'merchants'}
  <ul>{#each all ? mer : mer.slice(0, limit) as m (m.key)}
    {@const p = person(m.key)}
    <li><a href={nav.href('merchant', m.key)} class:sel={nav.isDetail('merchant', m.key)}>
      {#if bars && node}<Tile {node} mono name={p && app.hidden ? undefined : m.name} />{:else}<Avatar row={spending(app.s).rows({ range, merchant: m.key, limit: 1 })[0]} node={m.nodes[0]?.key} name={m.name} person={p} />{/if}<span class="mid"><span class="t-row">{maskName(payee(app.s, m.key, m.name), p)}</span><span class="t-meta num">{behind(app.s, m.key, m.name) ? behind(app.s, m.key, m.name) + ' · ' : ''}{m.count > 1 ? `${count(m.count)} purchases` : fmtDate(m.last)}</span>{#if bars}<span class="sb"><span style="width:{Math.max(1.5, (m.total / (mer[0]?.total || 1)) * 100)}%;background:{cat(node ?? null).open ? 'var(--band-2)' : `var(--c-${cat(node ?? null).family})`}"></span></span>{/if}</span><span class="t-row num">{money(m.total, { cents: true })}</span>
    </a></li>
  {/each}</ul>
  {#if mer.length > limit}<button class="more t-meta" aria-expanded={all} onclick={() => { all = !all; }}><span>{all ? 'Show fewer' : `${count(mer.length - limit)} more`}</span>{#if !all}<span class="num">{money(mer.slice(limit).reduce((a, m) => a + m.total, 0))}</span>{/if}</button>{/if}
  {#if !mer.length}<State compact icon="check" title="Nothing yet" />{/if}
{:else}
  {#each refs.slice(0, all ? 99 : limit) as r (r.row.key)}<Row onclick={() => nav.show('tx', r.row.key)} selected={nav.isDetail('tx', r.row.key)} label="{r.row.merchant}, {money(r.amount)} back">
    {#snippet lead()}<Avatar node={r.purchase?.node ?? r.node} name={r.row.merchant} person={r.row.person} />{/snippet}{#snippet title()}{maskName(r.row.merchant, r.row.person)}{/snippet}{#snippet sub()}<span class="num">{fmtDate(r.row.date)}</span>{#if r.purchase && r.matched}<i></i><span class="num">of {money(r.purchase.out, { cents: true })}</span>{/if}{/snippet}{#snippet figure()}<span class="in">{money(r.amount, { cents: true, sign: 'always' })}</span>{/snippet}
  </Row>{/each}
  {#if refs.length > limit}<button class="more t-meta" aria-expanded={all} onclick={() => { all = !all; }}><span>{all ? 'Show fewer' : `${refs.length - limit} more`}</span></button>{/if}
  {#if !refs.length}<State compact icon="check" title="None" />{/if}
{/if}
<style>
  .ln + .ln { position: relative; } .ln + .ln::before { content: ''; position: absolute; z-index: 1; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); pointer-events: none; }
  a { position: relative; display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 9px 16px; } li + li a::before { content: ''; position: absolute; top: 0; left: 68px; right: 16px; height: 1px; background: var(--line); }
  .mid { flex: 1; min-width: 0; display: grid; gap: 1px; } .mid .t-row { overflow-wrap: anywhere; }
  .sb { height: 4px; margin-top: 4px; } .sb span { display: block; height: 100%; border-radius: 2px; }
  .sel { background: var(--lamp-tint); } .in { color: var(--up); } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
  .more { display: flex; justify-content: space-between; align-items: center; width: 100%; min-height: 46px; padding: 8px 16px; border-top: 1px solid var(--line); } .more .num { color: var(--ink); font-weight: 600; }
  @media (hover: hover) { a:hover, .more:hover { background: var(--sunk); } a.sel:hover { background: var(--lamp-tint); } } a:focus-visible, .more:focus-visible { outline-offset: -3px; border-radius: 16px; }
</style>
