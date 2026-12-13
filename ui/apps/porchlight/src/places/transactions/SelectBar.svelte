<script lang="ts">
  /** What can be done with the selected rows. Only actions that apply are shown. */
  import { tidy, accountName, type SpendRow } from '@fm/data';
  import { toasts } from '@fm/kit';
  import Icon from '../../glyph/Icon.svelte';
  import Btn from '../../ui/Btn.svelte';
  import { app } from '../../lib/app.svelte';
  import { rowCat } from '../../lib/cats';
  import { openPad, pad } from '../../lib/edit.svelte';
  import { money, count } from '../../lib/fmt';
  import { layout } from '../../lib/layout.svelte';
  import { ui } from '../../lib/ui.svelte';
  import { tx } from './store.svelte';
  let { line = false, flat = false }: { /** One line: short screens. */ line?: boolean; /** In a pane, not over the list. */ flat?: boolean } = $props();
  const rows = $derived(tx.chosen);
  const filing = $derived(rows.filter((r) => tidy(app.s).actionsFor(r).categorize)), out = $derived(rows.filter((r) => tidy(app.s).actionsFor(r).exclude));
  const pairable = $derived(rows.length === 2 && rows.every((r) => tidy(app.s).actionsFor(r).pair) && rows[0]!.amount * rows[1]!.amount < 0);
  const sum = $derived(rows.reduce((a, r) => a + Math.round(r.amount * 100), 0) / 100);
  const text = $derived(sum < 0 ? money(-sum, { cents: true }) : money(sum, { cents: true, sign: sum > 0 ? 'always' : 'never' }));
  const avg = $derived(rows.length ? money(Math.abs(sum) / rows.length, { cents: true }) : '');
  /** Filed from the pad: the selection has done its job. */
  let sent = $state<number | null>(null);
  $effect(() => { if (pad.open || sent === null) return; const v = sent; sent = null; if (pad.chosen !== v) tx.stop(); });
  const done = (fn: () => void) => { fn(); tx.stop(); };
  async function copy() {
    const t = [['Date', 'Merchant', 'Category', 'Account', 'Amount'], ...rows.map((r) => [r.date, r.merchant, rowCat(r).label, accountName(app.s, r.account).full, r.amount.toFixed(2)])].map((l) => l.join('\t')).join('\n');
    let ok = false; try { await navigator.clipboard.writeText(t); ok = true; } catch { const a = document.createElement('textarea'); a.value = t; a.style.cssText = 'position:fixed;opacity:0'; document.body.append(a); a.select(); ok = document.execCommand('copy'); a.remove(); }
    toasts.show(ok ? `Copied ${count(rows.length)}` : 'Copy is blocked here', ok ? {} : { tone: 'error' });
  }
  let h = $state(0);
  $effect(() => { ui.dock = flat ? 0 : h + 16; return () => { ui.dock = 0; }; });
  const isRows = (x: readonly SpendRow[]) => x.length > 0;
</script>
<div class="bar" class:line class:flat bind:offsetHeight={h} role="toolbar" aria-label="Selected transactions">
  <div class="sum" aria-live="polite"><span class="n t-row num">{rows.length ? (line ? `${count(rows.length)} ·` : `${count(rows.length)} selected`) : line ? 'Select' : 'Select transactions'}</span>{#if rows.length}<span class="t-row num tot">{text}</span>{#if rows.length > 1 && !line}<span class="t-meta num">{avg} each</span>{/if}{/if}</div>
  <div class="acts">
    {#if !rows.length}<Btn kind="tonal" size="s" onclick={() => tx.all()}>All {count(tx.shown.length)}</Btn>{/if}
    {#if isRows(filing)}<Btn kind="primary" size="s" onclick={() => { sent = pad.chosen; openPad(filing); }}>{filing.length === rows.length ? 'Category' : `Category, ${count(filing.length)}`}</Btn>{/if}
    {#if isRows(out)}<Btn kind="tonal" size="s" onclick={() => done(() => app.done(tidy(app.s).exclude(out)))}>{out.length === rows.length ? 'Exclude' : `Exclude ${count(out.length)}`}</Btn>{/if}
    {#if pairable}<Btn kind="tonal" size="s" onclick={() => done(() => { const u = tidy(app.s).pair(rows[0]!, rows[1]!); if (u) app.done(u); })}>Pair</Btn>{/if}
    {#if rows.length && !app.hidden}<Btn kind="tonal" size="s" onclick={copy}>Copy</Btn>{/if}
  </div>
  <button class="x" aria-label="Done selecting" title={layout.coarse ? undefined : 'Done (Esc)'} onclick={() => tx.stop()}><Icon name="x" size={20} w={2.1} /></button>
</div>
<style>
  .bar { display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 2px 8px; padding: 6px 6px 8px 16px; border-radius: 20px; background: var(--raised); box-shadow: var(--e2); container-type: inline-size; animation: up var(--t3) var(--spring); } @keyframes up { from { translate: 0 24px; opacity: 0; } }
  .sum { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 12px; min-width: 0; } .x { grid-column: 2; grid-row: 1; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 14px; color: var(--ink-2); } .acts { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px; padding-right: 10px; } .acts:empty { display: none; } .tot { font-weight: 660; }
  .sum .t-row { font-size: 1rem; }
  .flat { background: var(--surface); box-shadow: var(--e1); animation: none; }
  .line { grid-template-columns: auto minmax(0, 1fr) auto; padding: 4px 2px 4px 14px; border-radius: 16px; } .line .sum { column-gap: 5px; } .line .acts { grid-column: 2; grid-row: 1; justify-content: flex-end; flex-wrap: nowrap; gap: 6px; padding: 0; overflow-x: auto; scrollbar-width: none; } .line .acts :global(.btn) { padding: 0 10px; } .line .x { grid-column: 3; width: 40px; }
  @container (min-width: 560px) { .sum { grid-column: 1; } .acts { grid-column: 1 / -1; } }
  @media (hover: hover) { .x:hover { background: var(--press); color: var(--ink); } }
</style>
