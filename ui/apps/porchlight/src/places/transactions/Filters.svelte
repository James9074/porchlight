<script lang="ts">
  /** Filters as chips. Each opens its choices: a sheet on touch, a popover on a desktop. */
  import { spending, accountNames, fmtDate } from '@fm/data';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Glyph from '../../glyph/Glyph.svelte';
  import Tile from '../../ui/Tile.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { layout, rect } from '../../lib/layout.svelte';
  import { count, money, monthName } from '../../lib/fmt';
  import { tx, KINDS, SIZES, PRESETS, parts, byMonth } from './store.svelte';
  import { review } from '../../lib/review.svelte';
  import { nav } from '../../lib/nav.svelte';
  let { stack = false, todo = false, notype = false }: { notype?: boolean; /** One chip per line: the filter column on a wide screen. */ stack?: boolean; /** Lead with what needs filing. */ todo?: boolean } = $props();
  const open = $derived(todo && app.status === 'ready' && !tx.filtered ? review.left.count : 0);
  type Menu = 'date' | 'category' | 'account' | 'type' | 'amount';
  let menu = $state<Menu | null>(null), anchor = $state.raw<DOMRect | null>(null);
  const TITLE: Record<Menu, string> = { date: 'Dates', category: 'Category', account: 'Account', type: 'Type', amount: 'Amount' };
  function show(m: Menu, e: MouseEvent & { currentTarget: HTMLElement }) { anchor = rect(e.currentTarget); menu = m; }
  const close = () => { menu = null; };
  const set = (fn: () => void) => () => { fn(); close(); };
  const acct = $derived(tx.account && app.status === 'ready' ? accountNames(app.s).find((a) => a.key === tx.account)?.short ?? 'Account' : 'Account');
  const list = $derived<{ m: Menu; label: string; on: boolean }[]>([
    { m: 'date', label: tx.range ? tx.rangeLabel() : stack ? 'All' : 'Dates', on: !!tx.range }, { m: 'category', label: tx.category ? cat(tx.category).label : stack ? 'Any' : 'Category', on: !!tx.category }, { m: 'account', label: tx.account ? acct : stack ? 'Any' : 'Account', on: !!tx.account },
    { m: 'type', label: tx.kind !== 'flow' ? KINDS.find((k) => k.value === tx.kind)!.label : stack ? 'In and out' : 'Type', on: tx.kind !== 'flow' }, { m: 'amount', label: tx.size !== 'any' ? SIZES.find((z) => z.value === tx.size)!.label : stack ? 'Any' : 'Amount', on: tx.size !== 'any' },
  ]);
  const years = $derived.by(() => { if (menu !== 'date') return []; const sp = spending(app.s), ms = [...new Set(sp.everything.map((r) => r.month))].sort().reverse(); const t = new Map(byMonth(sp.everything, ms).map((x) => [x.month, x.total])); const y = new Map<string, { m: string; t: number }[]>(); for (const m of ms) { const a = y.get(m.slice(0, 4)) ?? []; a.push({ m, t: t.get(m) ?? 0 }); y.set(m.slice(0, 4), a); } return [...y]; });
  const cats = $derived(menu === 'category' ? parts(spending(app.s).rows({ range: tx.range && tx.range.length >= 4 ? tx.range : 'all' }), 'category') : []);
  const accts = $derived.by(() => { if (menu !== 'account') return []; const n = new Map<string, number>(); for (const r of spending(app.s).everything) n.set(r.account, (n.get(r.account) ?? 0) + 1); return accountNames(app.s).filter((a) => !a.replaced && n.has(a.key)).map((a) => ({ key: a.key, full: a.full, sub: a.sub, n: n.get(a.key)! })).sort((a, b) => b.n - a.n); });
</script>
{#if stack}<div class="card" role="group" aria-label="Filters">{#each list.filter((c) => !(notype && c.m === 'type')) as c (c.m)}<button class="ln" class:on={c.on} aria-haspopup="dialog" onclick={(e) => show(c.m, e)}><span class="t-meta">{TITLE[c.m]}</span><span class="t-row v">{c.label}</span><Icon name="chevD" size={15} w={2.4} /></button>{/each}{#if tx.filtered}<button class="ln cl" onclick={() => tx.clear()}><span class="t-row">Clear</span><Icon name="x" size={16} w={2.2} /></button>{/if}</div>
{:else}<div class="chips" role="group" aria-label="Filters">
  {#if open}<a class="chip rv" href={nav.href('review')}><span>Review</span><span class="num">{count(open)}</span><span class="sr">, uncategorized</span></a>{/if}
  {#each list.filter((c) => !(notype && c.m === 'type')) as c (c.m)}<button class="chip" class:on={c.on} aria-haspopup="dialog" onclick={(e) => show(c.m, e)}><span>{c.label}</span><Icon name="chevD" size={15} w={2.4} /></button>{/each}
  <button class="chip" class:on={tx.sort === 'size'} aria-pressed={tx.sort === 'size'} onclick={() => { tx.sort = tx.sort === 'size' ? 'date' : 'size'; }}><span>Largest first</span></button>
  {#if tx.filtered}<button class="chip clear" onclick={() => tx.clear()}><Icon name="x" size={16} w={2.2} /><span>Clear</span></button>{/if}
</div>{/if}
{#if menu}
  <Sheet title={TITLE[menu]} onclose={close} {anchor} width={380} initial="[aria-checked='true']">
    <div class="menu" role="radiogroup" aria-label={TITLE[menu]}>
      {#if menu === 'date'}
        <div class="pre">{#each [{ value: null as string | null, label: 'All dates' }, ...PRESETS] as p (p.label)}<button class="pill" role="radio" aria-checked={tx.range === p.value} onclick={set(() => { tx.range = p.value; })}>{p.label}</button>{/each}</div>
        {#each years as [y, ms] (y)}
          <div class="yr"><button class="yb t-row" role="radio" aria-checked={tx.range === y} onclick={set(() => { tx.range = y; })}>{y}</button>
            <div class="mo">{#each ms as m (m.m)}<button role="radio" aria-checked={tx.range === m.m} aria-label="{monthName(m.m, app.today)}, {money(m.t)}" onclick={set(() => { tx.range = m.m; })}><span class="t-row">{fmtDate(m.m + '-01', 'm')}</span><span class="t-axis num">{m.t ? money(m.t, { compact: m.t >= 1000 }) : '–'}</span></button>{/each}</div></div>
        {/each}
      {:else if menu === 'category'}
        <button class="it" role="radio" aria-checked={!tx.category} onclick={set(() => { tx.category = null; })}><span class="ic"><Icon name="filter" size={18} /></span><span class="t-row">Any category</span><span class="t-meta">{tx.range ? tx.rangeLabel() : 'All time'}</span></button>
        {#each cats as p (p.key)}<button class="it" role="radio" aria-checked={tx.category === p.key} onclick={set(() => { tx.category = p.key; })}><Tile node={p.key} size={36} /><span class="t-row">{p.label}</span><span class="t-meta num">{count(p.count)}</span></button>{/each}
      {:else if menu === 'account'}
        <button class="it" role="radio" aria-checked={!tx.account} onclick={set(() => { tx.account = null; })}><span class="t-row">Any account</span><span class="t-meta">All time</span></button>
        {#each accts as a (a.key)}<button class="it" role="radio" aria-checked={tx.account === a.key} onclick={set(() => { tx.account = a.key; })}><span class="two"><span class="t-row">{a.full}</span>{#if a.sub}<span class="t-meta num">{a.sub}</span>{/if}</span><span class="t-meta num">{count(a.n)}</span></button>{/each}
      {:else if menu === 'type'}
        {#each KINDS as k (k.value)}<button class="it" role="radio" aria-checked={tx.kind === k.value} onclick={set(() => { tx.kind = k.value; })}><span class="t-row">{k.label}</span></button>{/each}
      {:else}
        {#each SIZES as z (z.value)}<button class="it" role="radio" aria-checked={tx.size === z.value} onclick={set(() => { tx.size = z.value; })}><span class="t-row">{z.label}</span></button>{/each}
      {/if}
    </div>
  </Sheet>
{/if}
<style>
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; flex: none; } .ln { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 46px; padding: 0 12px 0 16px; text-align: left; } .ln + .ln { border-top: 1px solid var(--line); } .ln :global(svg) { color: var(--ink-3); } .ln .v { margin-left: auto; } .ln:not(.on) .v { color: var(--ink-2); font-weight: 540; } .cl { justify-content: space-between; color: var(--ink-2); } @media (hover: hover) { .ln:hover { background: var(--sunk); } } .ln:focus-visible { outline-offset: -3px; border-radius: 16px; }
  .chips { display: flex; gap: 8px; }
  .chip { display: inline-flex; align-items: center; gap: 5px; min-height: 44px; padding: 0 10px 0 13px; border-radius: 12px; font-size: .875rem; font-weight: 600; white-space: nowrap; background: var(--press); color: var(--ink); flex: none; transition: background var(--t1), scale var(--t2) var(--spring); } .chip:active { scale: .97; } .chip :global(svg) { color: var(--ink-2); } .chip:not(:has(svg)) { padding-right: 13px; }
  .rv { background: var(--lamp-tint); color: var(--lamp-text); padding-right: 13px; } .chip.on { background: var(--ink); color: var(--ground); } .chip.on :global(svg) { color: inherit; opacity: .75; } .clear { background: none; color: var(--ink-2); padding-left: 8px; }
  @media (hover: hover) { .chip:hover { background: color-mix(in srgb, var(--press) 88%, var(--ink)); } .chip.on:hover { background: var(--ink-2); } .clear:hover { background: var(--press); color: var(--ink); } }
  @media (pointer: fine) { .chip { min-height: 38px; } }
  .menu { display: grid; } .it { display: flex; align-items: center; gap: 12px; min-height: 50px; padding: 4px 10px; margin: 0 -10px; border-radius: 12px; text-align: left; } .it .t-row { flex: 1; } .ic { width: 36px; height: 36px; display: grid; place-items: center; color: var(--ink-2); } .two { flex: 1; display: grid; }
  .it[aria-checked='true'] { background: var(--lamp-tint); } @media (hover: hover) { .it:hover:not([aria-checked='true']) { background: var(--sunk); } }
  .pre { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .pill { min-height: 44px; border-radius: 12px; background: var(--press); font-weight: 600; font-size: .9375rem; text-align: center; } .pill[aria-checked='true'], .mo button[aria-checked='true'], .yb[aria-checked='true'] { background: var(--ink); color: var(--ground); } .mo button[aria-checked='true'] .t-axis { color: inherit; opacity: .8; }
  .yr { margin-top: 14px; } .yb { min-height: 44px; padding: 0 10px; margin-left: -10px; border-radius: 10px; } .mo { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; } .mo button { display: grid; justify-items: center; align-content: center; min-height: 52px; border-radius: 12px; background: var(--sunk); } @media (hover: hover) { .mo button:hover:not([aria-checked='true']), .pill:hover:not([aria-checked='true']) { background: color-mix(in srgb, var(--press) 88%, var(--ink)); } }
</style>
