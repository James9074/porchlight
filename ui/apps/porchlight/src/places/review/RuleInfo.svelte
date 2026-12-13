<script lang="ts">
  /** One rule in full: its words, what it filed, its order, and the way to remove it. */
  import { flowName, inverseNote } from '@fm/data';
  import AskBtn from '../../ui/AskBtn.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Tile from '../../ui/Tile.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import TxRow from '../../ui/TxRow.svelte';
  import { spending } from '@fm/data';
  import { byMonth } from '../transactions/store.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { money, count } from '../../lib/fmt';
  import { flowRules, ruleCat, ruleTitle, type RuleRow, type FlowRow } from './rules.svelte';
  let { rule, flow, head = false, ondone }: { rule?: RuleRow; flow?: FlowRow; head?: boolean; ondone?: () => void } = $props();
  let raw = $state(false);
  const x = $derived((rule ?? flow)!);
  const c = $derived(rule ? cat(rule.category) : cat(flow!.flow === 'income' ? 'income' : 'transfer'));
  const label = $derived(rule ? ruleCat(rule.category).label : flowName(flow!.flow));
  const months = $derived(spending(app.s).monthly({}, 12).map((m) => m.month));
  const data = $derived(byMonth(x.rows, months, (r) => Math.abs(Math.round(r.amount * 100))));
  const order = $derived(flow ? flowRules(app.s) : []);
  const at = $derived(flow ? order.findIndex((f) => f.id === flow.id) : -1);
  function remove() { app.done(rule ? app.s.deleteCategoryRule(rule.id) : app.s.deleteFlowRule(flow!.id), 'Rule deleted'); ondone?.(); }
  function move(d: -1 | 1) { const o = order[at + d]; if (!o || !flow) return; app.done(app.s.patchFlowRule(flow.id, { priority: d < 0 ? o.priority - 1 : o.priority + 1 }), 'Order changed'); }
  const one = $derived(new Set(x.rows.map((r) => r.merchantKey)).size === 1);
</script>
<div class="ri">
  {#if head}<div class="hd"><Tile node={rule?.category} glyph={flow ? c.glyph : undefined} family={flow ? c.family : undefined} size={56} open={false} /><div><h2 class="t-title">{ruleTitle(x)}</h2><p class="t-meta">{label} · {x.mine ? 'Yours' : 'Built in'}{flow ? ` · ${flow.appliesTo === 'inflow' ? 'Money in' : flow.appliesTo === 'outflow' ? 'Money out' : 'Any'}` : ''}</p></div></div>{/if}
  <dl><div><dt>12 months</dt><dd class="t-fig num">{count(x.rows.length)}</dd></div><div><dt>Total</dt><dd class="t-fig num">{money(x.total, { cents: x.total < 100 ? 'auto' : undefined })}</dd></div><div><dt>Order</dt><dd class="t-fig num">{x.priority}</dd></div></dl>
  {#if x.rows.length}<MonthStrip {data} height={116} color="var(--c-{c.family})" label="{label} rule by month" />{/if}
  {#if flow?.note}<p class="t-meta">{flow.note}</p>{/if}
  {#if raw}<div class="ws" aria-label="Pattern"><code>{x.pattern}</code></div>{:else if x.names.length > 3}<div class="ws" aria-label="Matches">{#each x.names as w, i (i)}<span>{w}</span>{/each}{#if x.more > 9}<em class="t-meta num">{count(x.more - 9)} more</em>{/if}</div>{/if}
  <div class="bt"><Btn kind="tonal" size="s" onclick={() => { raw = !raw; }}>{raw ? 'Hide pattern' : 'Pattern'}</Btn>{#if flow && order.length > 1}<Btn kind="tonal" size="s" disabled={at <= 0} onclick={() => move(-1)}>Earlier</Btn><Btn kind="tonal" size="s" disabled={at >= order.length - 1} onclick={() => move(1)}>Later</Btn>{/if}<span class="sp"></span><AskBtn size="s" icon="trash" label="Delete" again="Delete anyway" note={x.mine || !rule ? null : inverseNote('deleteCategoryRule')} onrun={remove} /></div>
  {#if x.rows.length}<div class="rows">{#if one}<Purchases rows={x.rows.slice(0, 12)} />{:else}{#each x.rows.slice(0, 12) as r (r.key)}<TxRow row={r} date account={false} />{/each}{/if}</div>{/if}
</div>
<style>
  .ri { display: grid; gap: 14px; grid-template-columns: minmax(0, 1fr); } .hd { display: flex; gap: 14px; align-items: center; } dl { display: flex; flex-wrap: wrap; gap: 8px 28px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; }
  .ws { display: flex; flex-wrap: wrap; gap: 6px; } .ws span { padding: 5px 10px; border-radius: 9px; background: var(--press); font-size: .8125rem; font-weight: 560; } .ws em { font-style: normal; align-self: center; padding: 0 4px; } code { font: 500 .8125rem/1.5 ui-monospace, 'SF Mono', Menlo, monospace; overflow-wrap: anywhere; color: var(--ink-2); }
  .bt { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; } .sp { flex: 1; } .rows { margin: 0 -16px -8px; border-top: 1px solid var(--line); }
</style>
