<script lang="ts">
  import Tri from '../../ui/Tri.svelte';
  /** Subscriptions: what they cost a month and a year, what went up, which may be doubled. */
  import { billList, subscriptionList, type SubItem } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Money from '../../ui/Money.svelte';
  import State from '../../ui/State.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { money, dayLabel, fmtDate } from '../../lib/fmt';
  import { accountName } from '@fm/data';
  import { rec } from './state.svelte';
  let { changes = true, two = false, flat = false }: { changes?: boolean; two?: boolean; /** On a card that has the totals already. */ flat?: boolean } = $props();
  const L = $derived(subscriptionList(app.s));
  const order = (xs: readonly SubItem[]) => [...xs].sort((a, b) => (rec.sort === 'name' ? a.name.localeCompare(b.name) : rec.sort === 'next' ? (a.nextDate ?? '9').localeCompare(b.nextDate ?? '9') : b.monthly - a.monthly));
  const sure = $derived(order(L.active.filter((x) => !x.doubtful))), maybe = $derived(order(L.active.filter((x) => x.doubtful))), odd = $derived(L.other.filter((x) => x.status === 'irregular')), stopped = $derived(L.other.filter((x) => x.status === 'stopped'));
  const up = $derived(L.priceChanges.filter((p) => !p.change.small));
  /** Billed by use: what the next one is expected to be, when that is not the last charge. */
  const next = $derived(new Map(billList(app.s).filter((b) => b.subscriptionId).map((b) => [b.subscriptionId!, b])));
  const expected = (x: SubItem): number | null => { const b = next.get(x.id); return b && Math.abs(b.amount - x.charge * Math.max(1, x.perCycle)) >= 1 ? b.amount : null; };
  let gone = $state(false);
  const acct = (x: SubItem) => (x.account ? accountName(app.s, x.account.key).short : '');
  const look = (x: SubItem) => { const c = cat(x.category ?? 'subscriptions'); return c.open ? cat('subscriptions') : c; };
</script>
{#snippet row(x: SubItem, off = false)}
  <Row onclick={() => nav.show('sub', x.id)} selected={nav.isDetail('sub', x.id)} label="{x.name}, {off ? `last ${money(x.charge, { cents: true })}` : `${money(x.monthly, { cents: true })} a month`}">
    {#snippet lead()}<Tile glyph={look(x).glyph} family={look(x).family} mono name={x.name} />{/snippet}
    {#snippet title()}{x.name}{/snippet}
    {#snippet sub()}{#if off}<span class="num">Last {fmtDate(x.lastDate)}</span>{:else if x.nextDate}<span class="num" class:wt={x.nextDate < app.today}>{x.nextDate < app.today ? 'Not in yet' : dayLabel(x.nextDate, app.today)}</span>{#if expected(x)}<i></i><span class="num"><span class="ap">≈</span>{money(expected(x), { cents: true })}</span>{/if}{#if x.perCycle > 1}<i></i><span class="num">{x.perCycle} × {money(x.charge, { cents: true })}</span>{/if}{#if acct(x)}<i></i><span>{acct(x)}</span>{/if}{:else if acct(x)}<span>{acct(x)}</span>{/if}{#if x.inferred && !off}<i></i><span>Unsure</span>{/if}{/snippet}
    {#snippet figure()}{money(off ? x.charge : x.monthly, { cents: true })}{/snippet}
    {#snippet figureSub()}{#if !off}{#if x.priceChange && !x.priceChange.small}<span class="ch" class:dn={x.priceChange.delta < 0}><Tri up={x.priceChange.delta > 0} w={8} />{money(x.priceChange.delta, { cents: true, sign: 'always' })}</span>{:else}{money(x.annual)} a year{/if}{/if}{/snippet}
  </Row>
{/snippet}
<div class="subs" class:flat>
<div class="card">
  {#if !flat}<dl><div><dt>A month</dt><dd class="t-fig"><Money v={L.monthly} m="subs.month" cents label="Subscriptions a month" /></dd></div><div><dt>A year</dt><dd class="t-fig"><Money v={L.annual} m="subs.year" label="Subscriptions a year" /></dd></div><div><dt>Active</dt><dd class="t-fig num">{L.count}</dd></div></dl>{/if}
  <div class="bar"><Seg label="Order" size="s" value={rec.sort} onchange={(v) => { rec.sort = v; }} options={[{ value: 'cost', label: 'Cost' }, { value: 'next', label: 'Next' }, { value: 'name', label: 'Name' }]} /></div>
  <div class="rows" class:two>{#each sure as x (x.id)}{@render row(x)}{/each}</div>
  {#if !L.count}<State compact icon="repeat" title="None found" />{/if}
</div>
{#if changes && up.length}<h3 class="t-meta h">Price changes</h3><div class="card">{#each up as p (p.item.id)}<Row onclick={() => nav.show('sub', p.item.id)} selected={false} label="{p.item.name}, {money(p.change.from, { cents: true })} to {money(p.change.to, { cents: true })}">{#snippet lead()}<Tile glyph={look(p.item).glyph} family={look(p.item).family} mono name={p.item.name} />{/snippet}{#snippet title()}{p.item.name}{/snippet}{#snippet sub()}<span class="num">{fmtDate(p.change.date, 'md')}</span><i></i><span class="num">{money(p.change.from, { cents: true })} → {money(p.change.to, { cents: true })}</span>{/snippet}{#snippet figure()}<span class:ch={p.change.delta > 0}>{money(p.change.delta * 12 * 1, { sign: 'always' })}</span>{/snippet}{#snippet figureSub()}a year{/snippet}</Row>{/each}</div>{/if}
{#if maybe.length}<h3 class="t-meta h">Not sure</h3><div class="card">{#each maybe as x (x.id)}{@render row(x)}{/each}</div>{/if}
{#if odd.length}<h3 class="t-meta h">Irregular</h3><div class="card">{#each odd as x (x.id)}{@render row(x, true)}{/each}</div>{/if}
{#if stopped.length}<button class="t-meta h btn" aria-expanded={gone} onclick={() => { gone = !gone; }}><span>Stopped</span><span class="num">{stopped.length}</span></button>{#if gone}<div class="card">{#each stopped as x (x.id)}{@render row(x, true)}{/each}</div>{/if}{/if}
</div>
<style>
  .flat .card { background: none; box-shadow: none; border-radius: 0; } .flat .h { background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); padding: 8px 16px 7px; }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; }
  dl { display: flex; gap: 8px 28px; flex-wrap: wrap; justify-content: space-between; padding: 14px 16px 4px; } dl div { display: grid; gap: 2px; } dt { font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; }
  .bar { padding: 8px 14px 4px; } .h { padding: 16px 16px 7px; font-weight: 620; } .btn { display: flex; justify-content: space-between; width: 100%; min-height: 46px; align-items: center; border-radius: 14px; padding: 8px 16px; } .btn:hover { color: var(--ink); }
  i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); } .ch { display: inline-flex; align-items: center; gap: 4px; color: var(--lamp-text); font-weight: 620; } .dn { color: var(--up); } .wt { color: var(--warn); font-weight: 600; }
  @container (max-width: 340px) { .t-fig { font-size: 1.375rem; } }
  @container (min-width: 900px) { .two { display: grid; grid-template-columns: 1fr 1fr; } }
</style>
