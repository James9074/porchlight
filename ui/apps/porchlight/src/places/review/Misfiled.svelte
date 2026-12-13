<script lang="ts">
  /** Rows a built-in rule files in the wrong place, each with its one fix. */
  import { tidy, combineUndo } from '@fm/data';
  import { slide } from 'svelte/transition';
  import Tile from '../../ui/Tile.svelte';
  import State from '../../ui/State.svelte';
  import Btn from '../../ui/Btn.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import { byMonth } from '../transactions/store.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { layout } from '../../lib/layout.svelte';
  import { money, count } from '../../lib/fmt';
  let { two = false }: { two?: boolean } = $props();
  const list = $derived(tidy(app.s).mislabeled());
  const cur = $derived(list.find((m) => m.id === open) ?? list[0]);
  const months = $derived(tidy(app.s).sp.monthly({}, 12).map((m) => m.month));
  let open = $state<string | null>(null);
  const one = (m: (typeof list)[number]) => { const u = m.fix(); app.done(u, `Always ${cat(m.to).label} · ${count(m.count)} filed`); };
  function all() { const ms = list, n = ms.reduce((a, m) => a + m.count, 0), us = ms.map((m) => m.fix()); app.done(combineUndo('', us), `${count(n)} refiled`); }
</script>
{#if list.length}
  <div class="mk" class:two><div><div class="card">{#each list as m (m.id)}
    <div class="m" class:on={two && cur?.id === m.id}><button class="hit" aria-expanded={two ? undefined : open === m.id} aria-current={two && cur?.id === m.id ? 'true' : undefined} aria-label="{m.title}, {count(m.count)}, {money(m.total)}, {cat(m.from).label} to {cat(m.to).label}" onclick={() => { open = open === m.id && !two ? null : m.id; }}></button>
      <span class="mv"><Tile node={m.from} size={36} open={false} /><Icon name="arrowR" size={16} w={2.2} /><Tile node={m.to} size={36} open={false} /></span>
      <span class="mid"><span class="t-row">{m.title}</span><span class="t-meta">{cat(m.from).label} → {cat(m.to).label}</span></span><span class="fig"><span class="t-row num">{money(m.total)}</span><span class="t-meta num">×{count(m.count)}</span></span><span class="fx"><Btn kind="tonal" size="s" label="Fix {m.title}" onclick={() => one(m)}>Fix</Btn></span></div>
    {#if !two && open === m.id}<div class="rows" transition:slide={{ duration: layout.reduced ? 0 : 200 }}><Purchases rows={m.rows} /></div>{/if}
  {/each}</div>
  <div class="all"><Btn kind="primary" onclick={all}>Fix all {count(list.reduce((a, m) => a + m.count, 0))}</Btn></div></div>{#if two && cur}<aside class="card" aria-label={cur.title}><header><h2 class="t-sec">{cur.title}</h2><span class="t-meta num">{count(cur.count)} · {money(cur.total)}</span></header><div class="st"><MonthStrip data={byMonth(cur.rows, months)} height={128} color="var(--c-{cat(cur.to).family})" label="{cur.title} by month" /></div><Purchases rows={cur.rows} /></aside>{/if}</div>
{:else}<div class="card"><State compact icon="check" title="Nothing misfiled" /></div>{/if}
<style>
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; } .mk { max-width: 860px; } .mk.two { max-width: none; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 24px; align-items: start; } header { display: flex; align-items: baseline; justify-content: space-between; padding: 18px 18px 4px; } .st { padding: 4px 18px 10px; } .on { background: var(--lamp-tint); } @container (max-width: 460px) { .mv > :global(:first-child), .mv > :global(svg) { display: none; } } .m { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; min-height: 68px; padding: 10px 12px 10px 16px; } .m:not(:first-child) { border-top: 1px solid var(--line); } .hit { position: absolute; inset: 0; } .hit:focus-visible { outline-offset: -3px; }
  .mv { display: inline-flex; align-items: center; gap: 6px; color: var(--ink-3); pointer-events: none; } .mid { flex: 1 1 8rem; min-width: 0; display: grid; pointer-events: none; } .fig { display: grid; justify-items: end; pointer-events: none; margin-left: auto; } .fx { position: relative; } .rows { border-top: 1px solid var(--line); background: var(--sunk); } .all { display: flex; padding: 14px 0; }
  @media (hover: hover) { .m:hover:not(.on) { background: var(--sunk); } }
</style>
