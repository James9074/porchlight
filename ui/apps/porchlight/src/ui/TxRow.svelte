<script lang="ts">
  /**
   * The transaction row. Tile (category) · name · account and place · amount.
   * Swipe right files, swipe left opens the category pad (touch); hover shows the same two actions (mouse); E / C do it by key.
   */
  import { accountName, type SpendRow } from '@fm/data';
  import Tile from './Tile.svelte';
  import Icon from '../glyph/Icon.svelte';
  import Swipe from './Swipe.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { cat, rowCat, CARDISH } from '../lib/cats';
  import { categorizeRows, openPad, suggestFor } from '../lib/edit.svelte';
  import { tradeText } from '../lib/trade';
  import { payee } from '../lib/payee';
  import { isPerson, maskName, txMoney, say, fmtDate } from '../lib/fmt';
  let { row, date = false, run, expanded = false, ontoggle, indent = false, selectable = false, selected = false, onselect, account = true, inside = false }: { row: SpendRow; date?: boolean; run?: { count: number; amount: number; rows: readonly SpendRow[] }; expanded?: boolean; ontoggle?: () => void; indent?: boolean; selectable?: boolean; selected?: boolean; onselect?: (e: MouseEvent) => void; account?: boolean; /** On its category's own page: initials in the tint, no category in the line. */ inside?: boolean } = $props();
  const c = $derived(rowCat(row));
  const name = $derived(maskName(payee(app.s, row.merchantKey, row.merchant), row.person));
  const amount = $derived(run ? run.amount : row.amount);
  const here = $derived(!run && nav.isDetail('tx', row.key));
  const acct = $derived(accountName(app.s, row.account).short);
  const rows = $derived(run ? run.rows : [row]);
  const open = $derived(row.uncategorized);
  const card = $derived(c.open && CARDISH.test(row.merchant));
  const sug = $derived(open ? suggestFor(row) : null);
  const label = $derived(`${name}${run ? `, ${run.count} purchases` : ''}, ${say(amount)}, ${c.label}, ${acct}${date ? ', ' + fmtDate(row.date) : ''}`);
  /** On its account's own page a trade says how much of it, not where. */
  const trade = $derived(!account && row.flow === 'portfolio' && !run ? tradeText(app.s, row) : '');
  function go() { if (selectable && onselect) return; if (run) ontoggle?.(); else nav.show('tx', row.key); }
</script>
<Swipe
  right={sug ? { label: cat(sug).label, family: cat(sug).family, glyph: cat(sug).glyph, run: () => categorizeRows(rows, sug!) } : undefined}
  left={row.spend ? { label: 'Category', run: () => openPad(rows) } : undefined}
  disabled={selectable}>
  <div class="tx" class:here class:indent class:selected data-tx={row.key}>
    <button class="hit" onclick={(e) => (selectable && onselect ? onselect(e) : go())} aria-label={label} aria-expanded={run ? expanded : undefined} aria-current={here || undefined} aria-pressed={selectable ? selected : undefined}></button>
    {#if selectable}<span class="check" class:on={selected} aria-hidden="true">{#if selected}<Icon name="check" size={16} w={2.6} />{/if}</span>{/if}
    {#if indent}<span class="bead" style="--c:var(--c-{c.family})"></span>{:else}<Tile node={row.spend ? row.node || 'uncategorized' : null} glyph={card ? 'card' : row.spend ? undefined : c.glyph} family={card ? 'money' : row.spend ? undefined : c.family} open={c.open} mono={inside} name={!card && (open || inside) && !(isPerson(row.merchant, row.person) && app.hidden) ? row.merchant : undefined} />{/if}
    <span class="mid">
      <span class="t-row name">{name}{#if run}<span class="times num">×{run.count}<span class="chev" class:up={expanded}><Icon name="chevD" size={14} w={2.5} /></span></span>{/if}</span>
      <span class="t-meta sub">
        {#if date}<span class="num">{fmtDate(row.date, row.date.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'mdy')}</span>{/if}{#if date && (account || !inside)}<i></i>{/if}{#if account}<span>{acct}</span>{/if}{#if account && !inside}<i></i>{/if}{#if !inside}<span class="where">{!account && trade ? trade : c.label}</span>{/if}{#if inside && row.detail && !row.person}<i></i><span class="where">{row.detail}</span>{/if}
      </span>
    </span>
    {#if !layout.coarse && !selectable && row.spend && !run}
      <span class="acts">
        {#if sug}<button class="act" tabindex="-1" onclick={() => categorizeRows(rows, sug!)} title="File as {cat(sug).label} (E)"><Tile node={sug} size={28} /><span>{cat(sug).short}</span></button>{/if}
        <button class="act sq" tabindex="-1" onclick={() => openPad(rows)} aria-label="Change category" title="Category (C)"><Icon name="more" size={18} /></button>
      </span>
    {/if}
    <span class="fig">
      <span class="t-row num" class:in={amount > 0}>{txMoney(amount)}</span>
      {#if row.refund}<span class="t-meta flag"><Icon name="undo" size={13} w={2.2} />Refund</span>{/if}
    </span>
  </div>
</Swipe>
<style>
  .tx { position: relative; display: flex; align-items: center; flex-wrap: wrap; gap: 2px 12px; min-height: 62px; padding: 9px 16px; background: var(--surface); }
  .indent { min-height: 48px; padding-left: 16px; }
  .bead { width: 40px; flex: none; display: grid; place-items: center; } .bead::before { content: ''; width: 7px; height: 7px; border-radius: 9px; background: var(--c); }
  .hit { position: absolute; inset: 0; }
  .hit:focus-visible { outline-offset: -3px; border-radius: 16px; }
  .mid { flex: 1 1 7rem; min-width: 0; display: grid; gap: 1px; pointer-events: none; }
  .name { overflow-wrap: anywhere; }
  .times { color: var(--ink-2); font-weight: 550; margin-left: 6px; }
  .sub { display: flex; align-items: center; min-width: 0; flex-wrap: wrap; row-gap: 0; } .sub:has(> :global(i)) { clip-path: inset(-8px -4px -8px 15px); margin-left: -15px; } /* A dot belongs to the part after it, so it never hangs at the end of a line and is clipped at the start of one. */
  .sub:has(> :global(i)) > :global(*) { position: relative; padding-left: 15px; } .sub > :global(i) { display: none; } .sub > :global(i + *)::before { content: ''; position: absolute; left: 6px; top: 50%; width: 3px; height: 3px; margin-top: -1.5px; border-radius: 3px; background: var(--ink-3); }
  .fig { flex: none; margin-left: auto; display: grid; justify-items: end; gap: 1px; pointer-events: none; }
  .in { color: var(--up); }
  .flag { display: inline-flex; align-items: center; gap: 4px; }
  .times { display: inline-flex; align-items: center; gap: 3px; vertical-align: -1px; } .chev { color: var(--ink-3); transition: rotate var(--t2) var(--ease); pointer-events: none; } .up { rotate: 180deg; }
  .here { background: var(--lamp-tint); }
  .selected { background: var(--lamp-tint); }
  .check { width: 24px; height: 24px; border-radius: 8px; border: 2px solid var(--line-2); display: grid; place-items: center; flex: none; pointer-events: none; } .check.on { background: var(--lamp); border-color: var(--lamp); color: var(--on-lamp); }
  .acts { position: relative; display: none; align-items: center; gap: 2px; flex: none; margin: -6px 0; }
  .act { display: inline-flex; align-items: center; gap: 7px; height: 34px; padding: 0 10px 0 4px; border-radius: 10px; font-size: .8125rem; font-weight: 600; } .sq { width: 34px; padding: 0; justify-content: center; color: var(--ink-2); }
  .act { background: var(--surface); box-shadow: var(--e1); } .act:hover { background: var(--press); }
  @media (hover: hover) { .tx:hover { background: var(--sunk); } .tx.here:hover { background: var(--lamp-tint); } .tx:hover .acts { display: flex; } }
</style>
