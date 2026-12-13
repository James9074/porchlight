<script lang="ts">
  /** Things only a person can answer. Each answer shows what it does to spending and net before it is given. */
  import { tidy, type Question, type QuestionAction } from '@fm/data';
  import { slide } from 'svelte/transition';
  import Tile from '../../ui/Tile.svelte';
  import State from '../../ui/State.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { openPad, fresh } from '../../lib/edit.svelte';
  import { spending } from '@fm/data';
  import { statementText } from '../../lib/statement';
  import { money, count, fmtDate, maskName } from '../../lib/fmt';
  let { limit = 99 }: { limit?: number } = $props();
  const list = $derived(tidy(app.s).questions().slice(0, limit));
  let open = $state<string | null>(null);
  const glyph = (q: Question) => (q.kind === 'inflow' ? 'income' : q.kind === 'transfer' ? 'swap' : 'question') as 'income';
  function answer(q: Question, a: QuestionAction) {
    if (a.run) { app.done(a.run(), `${maskName(q.title, q.person)} → ${a.label}`); }
    else if (a.open?.kind === 'category') { const rows = a.open.keys.map((k) => spending(app.s).row(k)).filter((r) => !!r); openPad(fresh(rows)); }
  }
  const dates = (q: Question) => (!q.first ? '' : q.first === q.last ? fmtDate(q.first, 'mdy') : `${fmtDate(q.first, q.first.slice(0, 4) === q.last?.slice(0, 4) ? 'md' : 'mdy')} – ${fmtDate(q.last!, 'mdy')}`);
  const eff = (a: QuestionAction) => (!a.effect ? '' : a.effect.spending ? `${money(a.effect.spending, { sign: 'always', compact: Math.abs(a.effect.spending) >= 1e5 })} spending` : a.effect.net ? `${money(a.effect.net, { sign: 'always' })} net` : '');
</script>
{#if list.length}<ul class="qs">
  {#each list as q (q.id)}
    <li class="c"><div class="h"><Tile glyph={glyph(q)} family="money" open size={48} /><div class="who"><h2 class="nm">{maskName(q.title, q.person)}</h2><p class="t-meta num">{[dates(q), q.count > 1 ? '' : ''].filter(Boolean).join(' · ')}</p></div><span class="amt num">{money(q.total, { cents: q.total < 1e6 })}</span></div>
      {#if q.rows.length}<button class="see t-meta" aria-expanded={open === q.id} onclick={() => { open = open === q.id ? null : q.id; }}><span>{q.merchants.length > 1 ? q.merchants.slice(0, 3).map((m) => maskName(m.name, q.rows.find((r) => r.merchantKey === m.key)?.person ?? false)).join(', ') + (q.merchants.length > 3 ? ` + ${q.merchants.length - 3}` : '') : q.rows.length === 1 ? statementText(q.rows[0]!) : `${count(q.rows.length)} transactions`}</span><Icon name="chevD" size={16} w={2.3} /></button>{#if open === q.id}<div class="rows" transition:slide={{ duration: layout.reduced ? 0 : 200 }}><Purchases rows={q.rows} /></div>{/if}{/if}
      <div class="as" role="group" aria-label="Answer {maskName(q.title, q.person)}">{#each q.actions as a (a.id)}<button class="an" onclick={() => answer(q, a)}><span class="t-row">{a.label}</span>{#if eff(a)}<span class="t-axis num">{eff(a)}</span>{/if}</button>{/each}</div>
    </li>{/each}
</ul>{:else}<div class="c"><State compact icon="check" title="Nothing to answer" /></div>{/if}
<style>
  .qs { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 380px), 1fr)); gap: 14px; align-items: start; } .c { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px; }
  .h { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 13px; } .who { flex: 1 1 7rem; min-width: 0; } .nm { font-size: 1.0625rem; font-weight: 660; letter-spacing: -.012em; line-height: 1.25; overflow-wrap: anywhere; } .amt { font-size: 1.125rem; font-weight: 660; letter-spacing: -.015em; margin-left: auto; }
  .see { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: calc(100% + 16px); margin: 8px -8px 0; padding: 0 8px; min-height: 44px; border-radius: 12px; text-align: left; } .see :global(svg) { color: var(--ink-3); transition: rotate var(--t2); } .see[aria-expanded='true'] :global(svg) { rotate: 180deg; } .rows { margin: 0 -16px; }
  .as { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; } .an { flex: 1 1 auto; display: grid; justify-items: center; align-content: center; gap: 0; min-height: 52px; min-width: 92px; padding: 6px 12px; border-radius: var(--r-m); background: var(--press); transition: scale var(--t2) var(--spring); } .an:active { scale: .97; } @media (hover: hover) { .an:hover { background: color-mix(in srgb, var(--press) 88%, var(--ink)); } .see:hover { background: var(--sunk); } }
</style>
