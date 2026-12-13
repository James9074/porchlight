<script lang="ts">
  /** Ready-made rules for the year's open rows, from the same answers the cards give. Tick what is right; one press writes them all, as one undo. */
  import { tidy } from '@fm/data';
  import { untrack } from 'svelte';
  import { slide } from 'svelte/transition';
  import Tile from '../../ui/Tile.svelte';
  import State from '../../ui/State.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Blocks from '../../ui/Blocks.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { nav } from '../../lib/nav.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { money, count } from '../../lib/fmt';
  import { bulkFor, applyBulk, type Bulk } from '../../lib/bulk';
  let { two = false }: { two?: boolean } = $props();
  const list = $derived(bulkFor(app.s));
  const u = $derived(tidy(app.s).sp.uncategorized('12m'));
  /** The pile when this was opened: progress counts from there. */
  const base = untrack(() => ({ total: u.total, count: u.count, blocks: list.map((b) => ({ key: b.id, name: cat(b.category).label, total: b.total })) }));
  const total = $derived(Math.max(base.total, u.total));
  const blocks = $derived([...base.blocks.map((b) => ({ ...b, done: !list.some((x) => x.id === b.key) })), { key: 'rest', name: 'Others', total: Math.max(1, base.total - base.blocks.reduce((a, b) => a + b.total, 0)), done: false }]);
  let flip = $state.raw<ReadonlySet<string>>(new Set()), open = $state<string | null>(null);
  /** Guesses start off. */
  const on = (b: Bulk) => b.sure !== flip.has(b.id);
  const toggle = (id: string) => { const n = new Set(flip); if (!n.delete(id)) n.add(id); flip = n; };
  const chosen = $derived(list.filter(on)), n = $derived(chosen.reduce((a, b) => a + b.count, 0)), sum = $derived(chosen.reduce((a, b) => a + b.total, 0));
  function apply() { const k = chosen.length, r = applyBulk(app.s, chosen); app.done(r, `${count(k)} ${k === 1 ? 'rule' : 'rules'} · ${count(r.count)} filed`); flip = new Set(); }
  const cur = $derived(list.find((b) => b.id === open) ?? list[0]);
  const parts = $derived([{ label: 'Known merchants', list: list.filter((b) => b.sure) }, { label: 'Guesses', list: list.filter((b) => !b.sure) }].filter((p) => p.list.length));
  const who = (b: Bulk) => b.merchants.slice(0, 3).map((m) => m.name).join(', ') + (b.merchants.length > 3 ? ` and ${b.merchants.length - 3} more` : '');
</script>
{#snippet mrow(m: { key: string; name: string; count: number; total: number })}<li><a href={nav.href('merchant', m.key)} onclick={(e) => { e.preventDefault(); nav.show('merchant', m.key); }}><span class="t-row">{m.name}</span>{#if m.count > 1}<span class="t-meta num">×{count(m.count)}</span>{/if}<span class="t-row num">{money(m.total, { cents: true })}</span></a></li>{/snippet}
{#if list.length}
  <div class="bk" class:two><div>
  <div class="pg"><Blocks {blocks} {total} cleared={{ count: base.count - u.count, total: Math.max(0, base.total - u.total) }} left={u} now={cur?.id} /></div>
  {#each parts as p (p.label)}<h3 class="ph t-meta num"><span>{p.label}</span><span>{money(p.list.reduce((a, b) => a + b.total, 0))}</span></h3>
  <div class="card">{#each p.list as b (b.id)}{@const c = cat(b.category)}
    <div class="b" class:off={!on(b)} class:on={two && cur?.id === b.id}>
      <label class="tick"><input type="checkbox" checked={on(b)} onchange={() => toggle(b.id)} aria-label="{c.label}: {who(b)}" /><span class="ck" aria-hidden="true">{#if on(b)}<Icon name="check" size={16} w={2.6} />{/if}</span></label>
      <button class="row" aria-expanded={two ? undefined : open === b.id} aria-current={two && cur?.id === b.id ? 'true' : undefined} onclick={() => { open = open === b.id && !two ? null : b.id; }}><Tile node={b.category} size={40} open={false} /><span class="mid"><span class="t-row">{c.label}</span><span class="t-meta">{who(b)}</span></span><span class="fig"><span class="t-row num">{money(b.total, { cents: b.total < 100 })}</span><span class="t-meta num">×{count(b.count)}</span></span></button>
    </div>
    {#if !two && open === b.id}<ul class="ms" transition:slide={{ duration: layout.reduced ? 0 : 200 }}>{#each b.merchants as m (m.key)}{@render mrow(m)}{/each}</ul>{/if}
  {/each}</div>{/each}
  <div class="go"><Btn kind="primary" full disabled={!chosen.length} onclick={apply}><span class="num">File {count(n)} · {money(sum)}</span></Btn></div>
  </div>{#if two && cur}<aside class="card side" aria-label="{cat(cur.category).label} rule"><header><Tile node={cur.category} size={48} open={false} /><div><h2 class="t-sec">{cat(cur.category).label}</h2><p class="t-meta num">{count(cur.count)} · {money(cur.total)}</p></div></header><div class="st"><MonthStrip data={cur.months} height={128} color="var(--c-{cat(cur.category).family})" label="Months it files" /></div><ul class="ms2 scroll">{#each cur.merchants as m (m.key)}{@render mrow(m)}{/each}</ul></aside>{/if}</div>
{:else}<div class="card"><State compact icon="check" title="Nothing in bulk" /></div>{/if}
<style>
  .pg { padding: 2px 2px 4px; } .ph { display: flex; justify-content: space-between; padding: 12px 16px 7px; font-weight: 620; color: var(--ink-2); }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .bk { max-width: 860px; } .bk.two { max-width: none; display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 24px; align-items: start; } .side { position: sticky; top: 0; display: flex; flex-direction: column; max-height: calc(calc(100 * var(--vh)) - 150px); } .side header { display: flex; align-items: center; gap: 14px; padding: 18px 18px 6px; } .st { padding: 6px 18px 12px; } .ms2 { flex: 1; min-height: 0; border-top: 1px solid var(--line); padding: 4px 0; } .ms2 a { padding-left: 18px !important; } .b.on { background: var(--lamp-tint); } .b { display: flex; align-items: stretch; } .b + .b, .ms + .b, .ms { border-top: 1px solid var(--line); }
  .tick { position: relative; display: grid; place-items: center; width: 56px; flex: none; cursor: pointer; } .tick input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; margin: 0; cursor: pointer; } .ck { width: 26px; height: 26px; border-radius: 9px; border: 2px solid var(--line-2); display: grid; place-items: center; } input:checked + .ck { background: var(--lamp); border-color: var(--lamp); color: var(--on-lamp); } input:focus-visible + .ck { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
  .row { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; min-height: 66px; padding: 9px 16px 9px 0; text-align: left; } .mid { flex: 1 1 8rem; min-width: 0; display: grid; } .mid .t-meta { overflow-wrap: anywhere; } .fig { display: grid; justify-items: end; margin-left: auto; padding-right: 2px; } .off .mid .t-row, .off .fig .t-row { color: var(--ink-2); }
  .ms { background: var(--sunk); padding: 4px 0; } .ms a, .ms2 a { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 4px 16px 4px 56px; } .ms .num:last-child, .ms2 .num:last-child { margin-left: auto; } .go { position: sticky; bottom: 12px; margin-top: 14px; padding: 8px; border-radius: 20px; background: var(--raised); box-shadow: var(--e2); }
  @media (hover: hover) { .b:not(.on) .row:hover, .ms a:hover, .ms2 a:hover { background: var(--press); } }
</style>
