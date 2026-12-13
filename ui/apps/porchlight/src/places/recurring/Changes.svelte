<script lang="ts">
  /** What changed price in the last year, what may be doubled, and the money tied up in each kind of subscription. */
  import { aheadEvents, subscriptionList, type SubItem } from '@fm/data';
  import Section from '../../ui/Section.svelte';
  import Row from '../../ui/Row.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Spark from '../../chart/Spark.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { money, fmtDate } from '../../lib/fmt';
  const L = $derived(subscriptionList(app.s));
  const up = $derived(L.priceChanges.filter((p) => !p.change.small));
  const look = (k: string | null) => { const c = cat(k ?? 'subscriptions'); return c.open ? cat('subscriptions') : c; };
  const year = $derived(up.reduce((a, p) => a + p.change.delta * 12, 0));
  /** By category, so the subscriptions category is one line of it. */
  const fam = $derived.by(() => { const m = new Map<string, number>(); for (const x of L.active) { const k = look(x.category).key; m.set(k, (m.get(k) ?? 0) + x.monthly); } return [...m].map(([k, v]) => ({ k, v })).sort((a, b) => b.v - a.v); });
  const yearly = $derived(aheadEvents(app.s).filter((e) => e.kind === 'yearly'));
  const max = $derived(Math.max(1, ...fam.map((f) => f.v)));
  /** Two equal charges a cycle are a likely copy; other lines from one company only sit together. */
  const dup = $derived(L.active.filter((x) => x.possibleDuplicate === 'equal charges'));
  const same = $derived.by(() => { const g = new Map<string, SubItem[]>(); for (const x of L.active) if (x.possibleDuplicate === 'same merchant') { const k = x.label + (x.account?.key ?? ''); const a = g.get(k); if (a) a.push(x); else g.set(k, [x]); } return [...g.values()].filter((xs) => xs.length > 1).sort((a, b) => b.reduce((n, x) => n + x.monthly, 0) - a.reduce((n, x) => n + x.monthly, 0)); });
</script>
<Section title="Price changes" meta={up.length ? `${money(year, { sign: 'always' })} a year` : undefined}><div>{#each up as p (p.item.id)}<Row onclick={() => nav.show('sub', p.item.id)} selected={nav.isDetail('sub', p.item.id)} label="{p.item.name}, {money(p.change.from, { cents: true })} to {money(p.change.to, { cents: true })}">{#snippet lead()}<Tile glyph={look(p.item.category).glyph} family={look(p.item.category).family} mono name={p.item.name} />{/snippet}{#snippet title()}{p.item.name}{/snippet}{#snippet sub()}<span class="num">{money(p.change.from, { cents: true })} → {money(p.change.to, { cents: true })}</span><i></i><span class="num">{fmtDate(p.change.date)}</span>{/snippet}{#snippet figure()}<span class="sp"><Spark ys={p.item.charges.map((c) => c.amount)} w={64} h={26} color="var(--c-{look(p.item.category).family})" fill={false} /></span><span class="ch">{money(p.change.delta, { cents: true, sign: 'always' })}</span>{/snippet}</Row>{/each}</div></Section>
<div class="gap"></div>
<Section title="By category" meta="A month"><ul>{#each fam as f (f.k)}<li><Tile node={f.k} size={32} /><span class="t-row">{cat(f.k).label}</span><span class="b"><span style="width:{(f.v / max) * 100}%;background:var(--c-{cat(f.k).family})"></span></span><span class="t-row num">{money(f.v, { cents: true })}</span></li>{/each}</ul></Section>
{#if dup.length}<div class="gap"></div><Section title="Possible duplicates"><div>{#each dup as d (d.id)}<Row onclick={() => nav.show('sub', d.id)} selected={nav.isDetail('sub', d.id)} label="{d.name}, possible duplicate">{#snippet lead()}<Tile glyph={look(d.category).glyph} family={look(d.category).family} mono name={d.name} />{/snippet}{#snippet title()}{d.name}{/snippet}{#snippet sub()}<span class="num">{d.perCycle} × {money(d.charge, { cents: true })}</span>{/snippet}{#snippet figure()}{money(d.monthly, { cents: true })}{/snippet}</Row>{/each}</div></Section>{/if}
{#if same.length}<div class="gap"></div><Section title="Same company"><div>{#each same as xs (xs[0]!.id)}<div class="sc">{#each xs as x (x.id)}<button class="t-row" onclick={() => nav.show('sub', x.id)} aria-current={nav.isDetail('sub', x.id) || undefined}><span>{x.name}</span><span class="num">{money(x.monthly, { cents: true })}</span></button>{/each}</div>{/each}</div></Section>{/if}
{#if yearly.length}<div class="gap"></div><Section title="Once a year" meta="Last year's amounts"><div>{#each yearly as e (e.id)}<Row onclick={e.ref.ledger ? () => nav.show('tx', e.ref.ledger!) : undefined} label="{e.title}, {money(e.amount)}, {fmtDate(e.date, 'mdy')}">{#snippet lead()}<Tile glyph={e.account?.kind === 'card' ? 'subs' : 'calendar'} family="money" />{/snippet}{#snippet title()}{e.title}{/snippet}{#snippet sub()}<span class="num">{fmtDate(e.date, 'mdy')}</span>{/snippet}{#snippet figure()}<span class="gh"><span class="ap">≈</span>{money(e.amount, { sign: 'never' })}</span>{/snippet}</Row>{/each}</div></Section>{/if}
<style>.sc { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 12px; } .sc + .sc { border-top: 1px solid var(--line); } .sc button { flex: 1 1 150px; display: flex; justify-content: space-between; gap: 10px; align-items: center; min-height: 44px; padding: 4px 12px; border-radius: 12px; background: var(--sunk); } .sc .num { color: var(--ink-2); } .sc button[aria-current] { background: var(--lamp-tint); } @media (hover: hover) { .sc button:hover { background: var(--press); } }
.gap { height: 14px; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }   .gh { color: var(--ink-2); } .ch { color: var(--lamp-text); min-width: 62px; display: inline-block; text-align: right; } .sp { display: inline-block; vertical-align: middle; margin-right: 12px; } ul { padding: 8px 0; } li { display: grid; grid-template-columns: 32px 116px minmax(0, 1fr) 76px; gap: 12px; align-items: center; min-height: 48px; padding: 4px 16px; } li .num { text-align: right; } .b { height: 8px; } .b span { display: block; height: 100%; min-width: 4px; border-radius: 4px; }</style>
