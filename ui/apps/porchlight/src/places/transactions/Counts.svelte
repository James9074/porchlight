<script lang="ts">
  /** What a row counts as: spending, income, moved. Changing it writes a rule for the merchant, after showing what moves. Fidelity rows can also be excluded or paired. */
  import { spending, tidy, flowName, type SpendRow } from '@fm/data';
  import Seg from '../../ui/Seg.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { count, money, txMoney, fmtDate, maskName, daysBetween } from '../../lib/fmt';
  import { flowDrafts, flowLook } from '../../lib/always';
  let { row }: { row: SpendRow } = $props();
  const can = $derived(tidy(app.s).actionsFor(row));
  let mode = $state<'none' | 'flow' | 'pair'>('none');
  let to = $state<string | null>(null);
  const FLOWS = [{ value: 'spending', label: 'Spending' }, { value: 'income', label: 'Income' }, { value: 'transfer', label: 'Moved' }];
  const pick = $derived(to ?? FLOWS.find((f) => f.value !== row.flow)!.value);
  const drafts = $derived(mode === 'flow' && pick !== row.flow ? flowDrafts(app.s, row, pick) : []), l = $derived(drafts.length ? flowLook(app.s, drafts) : null);
  const mates = $derived(mode === 'pair' ? spending(app.s).everything.filter((r) => r.key !== row.key && r.source === 'brokerage' && !r.pair && r.amount * row.amount < 0 && tidy(app.s).actionsFor(r).pair && Math.abs(daysBetween(r.date, row.date)) <= 120).sort((a, b) => Math.abs(Math.abs(a.amount) - Math.abs(row.amount)) - Math.abs(Math.abs(b.amount) - Math.abs(row.amount)) || Math.abs(daysBetween(a.date, row.date)) - Math.abs(daysBetween(b.date, row.date))).slice(0, 5) : []);
  function apply() { const u = tidy(app.s).createFlows(drafts, `${maskName(row.merchant, row.person)} → ${flowName(pick)}`); app.done(u); mode = 'none'; to = null; }
  const toggle = (m: 'flow' | 'pair') => { mode = mode === m ? 'none' : m; to = null; };
</script>
<div class="counts">
  <div class="line"><span class="k">Counts as</span><span class="v">{row.duplicate ? 'A copy' : flowName(row.flow)}{#if tidy(app.s).reason(row) && tidy(app.s).reason(row) !== flowName(row.flow)}<span class="t-meta">{tidy(app.s).reason(row)}</span>{/if}</span>{#if can.flow}<Btn kind="tonal" size="s" label="Change what it counts as" expanded={mode === 'flow'} onclick={() => toggle('flow')}>Change</Btn>{/if}</div>
  {#if can.exclude || can.pair}
    <div class="acts">{#if can.exclude}<Btn kind="tonal" size="s" onclick={() => app.done(tidy(app.s).exclude([row]))}>Exclude</Btn>{/if}{#if can.pair}<Btn kind="tonal" size="s" expanded={mode === 'pair'} onclick={() => toggle('pair')}>Pair</Btn>{/if}</div>
  {/if}
  {#if mode === 'flow'}
    <div class="box">
      <Seg label="Counts as" fill value={pick} options={FLOWS.filter((f) => f.value !== row.flow)} onchange={(v) => { to = v; }} />
      {#if l}<dl aria-live="polite"><div><dt>Changes</dt><dd class="num">{count(l.rows.length)}</dd></div><div><dt>Spending</dt><dd class="num">{l.spending ? money(l.spending, { sign: 'always' }) : '$0'}</dd></div><div><dt>Net</dt><dd class="num">{l.net ? money(l.net, { sign: 'always' }) : '$0'}</dd></div></dl>
      <Btn kind="primary" full disabled={!l.ok || !l.rows.length} onclick={apply}>{l.rows.length > 1 ? `Always ${flowName(pick)}, ${count(l.rows.length)}` : `Always ${flowName(pick)}`}</Btn>{:else}<p class="t-meta">Nothing to change</p>{/if}
    </div>
  {:else if mode === 'pair'}
    <div class="box list">{#each mates as m (m.key)}<button class="mate" onclick={() => { const u = tidy(app.s).pair(row, m); if (u) { app.done(u); mode = 'none'; } }}><span class="t-row">{maskName(m.merchant, m.person)}</span><span class="t-meta num">{fmtDate(m.date, 'mdy')}</span><span class="t-row num">{txMoney(m.amount)}</span><Icon name="link" size={18} /></button>{:else}<p class="t-meta">No match</p>{/each}</div>
  {/if}
</div>
<style>
  .line { display: grid; grid-template-columns: 5.75rem 1fr auto; align-items: center; gap: 12px; padding: 5px 0; min-height: 56px; font-size: .9375rem; } .k { color: var(--ink-2); font-weight: 500; } .v { font-weight: 560; display: grid; }
  .acts { display: flex; flex-wrap: wrap; gap: 8px; padding: 0 0 12px; }
  .counts { border-bottom: 1px solid var(--line); } .box { display: grid; gap: 12px; padding: 12px; border-radius: var(--r-m); background: var(--sunk); margin-bottom: 12px; } dl { display: flex; gap: 22px; padding: 0 2px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: 1.0625rem; font-weight: 650; }
  .list { padding: 4px; gap: 0; } .mate { display: grid; grid-template-columns: minmax(0, 1fr) auto 20px; gap: 0 10px; align-items: center; min-height: 54px; padding: 6px 10px; border-radius: 10px; text-align: left; } .mate .t-meta { grid-column: 1; grid-row: 2; } .mate .num.t-row { grid-column: 2; grid-row: 1 / 3; } .mate :global(svg) { grid-column: 3; grid-row: 1 / 3; color: var(--ink-2); } .list p { padding: 10px; }
  @media (hover: hover) { .mate:hover { background: var(--press); } }
</style>
