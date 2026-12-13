<script lang="ts">
  /**
   * One transaction in the long list. Narrow: avatar, name over account and category, amount. Wide: the same as table columns, with the category as a button.
   * Swipe right files as suggested, swipe left opens the pad; hover shows the same; E and C do it by key; a click on the avatar (mouse) selects.
   */
  import { accountName, type SpendRow } from '@fm/data';
  import Avatar from '../../ui/Avatar.svelte';
  import Glyph from '../../glyph/Glyph.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Swipe from '../../ui/Swipe.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { cat, rowCat } from '../../lib/cats';
  import { categorizeRows, openPad, suggestFor, offerRow } from '../../lib/edit.svelte';
  import { maskName, txMoney, say, fmtDate } from '../../lib/fmt';
  import { payee } from '../../lib/payee';
  import { tx } from './store.svelte';
  let { row, run, expanded = false, ontoggle, indent = false, date = false, dense = false }: { row: SpendRow; run?: readonly SpendRow[]; expanded?: boolean; ontoggle?: () => void; indent?: boolean; date?: boolean; dense?: boolean } = $props();
  const c = $derived(rowCat(row)), name = $derived(maskName(payee(app.s, row.merchantKey, row.merchant), row.person));
  const rows = $derived(run ?? [row]);
  const amount = $derived(run ? run.reduce((a, r) => a + Math.round(r.amount * 100), 0) / 100 : row.amount);
  const here = $derived(!run && nav.isDetail('tx', row.key));
  const acct = $derived(accountName(app.s, row.account).short);
  const sug = $derived(row.uncategorized ? suggestFor(row) : null);
  /** The same answer the review queue gives: the sure one, else a guess, else nothing. */
  const offer = $derived(row.uncategorized ? offerRow(row) : null);
  const can = $derived(row.spend && row.source === 'simplefin' && !row.prefeed && !row.duplicate);
  const picked = $derived(tx.sel.size > 0 && rows.every((r) => tx.sel.has(r.key)));
  const quiet = $derived(!row.spend && (row.flow === 'transfer' || row.flow === 'portfolio'));
  const keys = $derived(rows.map((r) => r.key));
  const label = $derived(`${name}${run ? `, ${run.length} purchases` : ''}, ${say(amount)}, ${c.label}, ${acct}, ${fmtDate(row.date)}`);
  const year = $derived(row.date.slice(0, 4) !== app.today.slice(0, 4));
  function go(e: MouseEvent) { if (tx.selecting || e.metaKey || e.ctrlKey || e.shiftKey) tx.toggle(keys, e.shiftKey); else if (run) ontoggle?.(); else nav.show('tx', row.key); }
</script>
<Swipe right={sug ? { label: cat(sug).label, family: cat(sug).family, glyph: cat(sug).glyph, run: () => categorizeRows(rows, sug!) } : undefined} left={can ? { label: 'Category', run: () => openPad(rows) } : undefined} disabled={tx.selecting}>
  <div class="tx" class:dense class:here class:indent class:picked class:sel={tx.selecting} class:quiet data-tx={row.key}>
    <button class="hit" onclick={go} aria-label={label} aria-expanded={run && !tx.selecting ? expanded : undefined} aria-current={here || undefined} aria-pressed={tx.selecting ? picked : undefined} tabindex="0"></button>
    <span class="lead">
      {#if indent}<span class="bead" style="--c:var(--c-{c.family})"></span>{:else}<span class="av"><Avatar {row} size={dense ? 28 : 40} /></span>{/if}
      {#if tx.selecting || !layout.coarse}<button class="check" class:on={picked} tabindex="-1" aria-hidden="true" onclick={(e) => tx.toggle(keys, e.shiftKey)}>{#if picked}<Icon name="check" size={16} w={2.6} />{/if}</button>{/if}
    </span>
    <span class="mid">
      <span class="t-row name">{name}{#if run}<span class="times num">×{run.length}<span class="chev" class:up={expanded}><Icon name="chevD" size={14} w={2.5} /></span></span>{/if}</span>
      <span class="t-meta sub">{#if date}<span class="num">{fmtDate(row.date, year ? 'mdy' : 'md')}</span><i></i>{/if}<span class="ac">{acct}</span><i class="ac"></i><span class="ct">{c.label}</span>{#if row.detail && !row.person}<span class="pl">{row.detail}</span>{/if}</span>
    </span>
    <span class="cat">{#if can && row.uncategorized}<button class="cb sg" class:maybe={offer && !offer.sure} class:pick={!offer} style="--i:var(--i-{offer ? cat(offer.key).family : 'money'});--c:var(--c-{offer ? cat(offer.key).family : 'money'})" onclick={() => (offer ? categorizeRows(rows, offer.key) : openPad(rows))} aria-label={offer ? `File ${name} as ${cat(offer.key).label}` : `Choose a category for ${name}`} title={offer ? `File as ${cat(offer.key).label}${offer.sure ? ' (E)' : ''}` : 'Category (C)'}>{#if offer}<Glyph name={cat(offer.key).glyph} size={17} />{/if}<span>{offer ? cat(offer.key).label : 'Choose'}</span></button>{#if offer}<button class="mr" onclick={() => openPad(rows)} aria-label="Other category for {name}" title="Category (C)"><Icon name="more" size={17} /></button>{/if}{:else if can}<button class="cb" class:open={c.open} style="--i:var(--i-{c.family});--c:var(--c-{c.family})" onclick={() => openPad(rows)} aria-label="Category of {name}: {c.label}. Change"><Glyph name={c.glyph} size={17} /><span>{c.label}</span></button>{:else}<span class="cp t-meta"><Glyph name={c.glyph} size={17} /><span>{c.label}</span></span>{/if}</span>
    <span class="acct t-meta">{acct}</span>
    <span class="fig">
      <span class="t-row num" class:in={amount > 0 && !quiet}>{txMoney(amount)}</span>
      {#if row.refund}<span class="t-meta flag"><Icon name="undo" size={13} w={2.2} />Refund</span>{/if}
    </span>
  </div>
</Swipe>
<style>
  .tx { position: relative; display: flex; align-items: center; flex-wrap: wrap; gap: 2px 12px; min-height: 62px; padding: 9px 16px; background: var(--surface); }
  .hit { position: absolute; inset: 0; } .hit:focus-visible { outline-offset: -3px; border-radius: 16px; }
  .lead { position: relative; flex: none; width: 40px; display: grid; place-items: center; } .lead > * { grid-area: 1 / 1; } .av { pointer-events: none; }
  .bead { width: 8px; height: 8px; border-radius: 9px; background: var(--c); pointer-events: none; }
  .check { width: 26px; height: 26px; border-radius: 9px; border: 2px solid var(--line-2); background: var(--surface); color: var(--on-lamp); display: grid; place-items: center; opacity: 0; transition: scale var(--t2) var(--spring); } .check::after { content: ''; position: absolute; inset: -2px; }
  .sel .av, .sel .bead, .picked .av { visibility: hidden; } .sel .check, .picked .check { opacity: 1; } .check.on { background: var(--lamp); border-color: var(--lamp); }
  .sel .check, .sel .cat { pointer-events: none; }
  .mid { flex: 1 1 7rem; min-width: 0; display: grid; gap: 1px; pointer-events: none; }
  .name { overflow-wrap: anywhere; } .times { color: var(--ink-2); font-weight: 550; margin-left: 6px; }
  .sub { display: flex; align-items: center; min-width: 0; flex-wrap: wrap; } .sub:has(> :global(i)) { clip-path: inset(-8px -4px -8px 15px); margin-left: -15px; } /* A dot belongs to the part after it, so it never hangs at the end of a line and is clipped at the start of one. */
  .sub:has(> :global(i)) > :global(*) { position: relative; padding-left: 15px; } .sub > :global(i) { display: none; } .sub > :global(i + *)::before { content: ''; position: absolute; left: 6px; top: 50%; width: 3px; height: 3px; margin-top: -1.5px; border-radius: 3px; background: var(--ink-3); } .pl { display: none; }
  .fig { flex: none; margin-left: auto; display: grid; justify-items: end; gap: 1px; pointer-events: none; } .in { color: var(--up); } .quiet .fig .t-row { color: var(--ink-2); }
  .flag { display: inline-flex; align-items: center; gap: 4px; }
  .times { display: inline-flex; align-items: center; gap: 3px; vertical-align: -1px; } .chev { color: var(--ink-3); transition: rotate var(--t2) var(--ease); pointer-events: none; } .up { rotate: 180deg; }
  .cat, .acct { display: none; }
  .here, .picked { background: var(--lamp-tint); }
  .indent { min-height: 50px; }
  @media (hover: hover) { .tx:hover { background: var(--sunk); } .tx.here:hover, .tx.picked:hover { background: var(--lamp-tint); } .tx:hover .mr, .tx:has(.hit:focus-visible) .mr, .mr:focus-visible { opacity: 1; } .lead:hover .av { visibility: hidden; } .lead:hover .check { opacity: 1; } .lead:hover .check:not(.on):hover { border-color: var(--ink-3); } }
  @container (min-width: 700px) {
    .tx { min-height: 56px; padding: 6px 18px; flex-wrap: nowrap; column-gap: 14px; } .mid { flex: 1.5 1 0; max-width: 340px; } .cat { display: flex; align-items: center; gap: 2px; flex: 1 1 0; min-width: 0; max-width: 230px; } .acct { display: block; flex: .6 1 0; max-width: 180px; pointer-events: none; }
    .sub .ac, .sub .ct { display: none; } .sub .pl::before { display: none; } .sub:not(:has(.num)):not(:has(.pl)) { display: none; } .pl { display: inline; } .sub i { display: none; }
    .fig { min-width: 104px; }
    .dense { min-height: 42px; padding-block: 3px; } .dense .mid { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 10px; } .dense .fig { display: flex; flex-direction: row-reverse; gap: 10px; align-items: center; } .dense .cb { height: 32px; }
  }
  .cb, .cp { position: relative; display: inline-flex; align-items: center; gap: 8px; height: 36px; padding: 0 12px 0 10px; border-radius: 11px; font-size: .875rem; font-weight: 560; max-width: 100%; } .cb :global(svg) { color: var(--i); } .cp { pointer-events: none; } .cb.open { color: var(--ink-2); } .sg { color: var(--i); font-weight: 620; background: color-mix(in srgb, var(--c) 10%, var(--surface)); } .sg.maybe { background: none; border: 1.25px dashed color-mix(in srgb, var(--c) 70%, var(--surface)); } .sg.pick { color: var(--ink-2); background: none; box-shadow: inset 0 0 0 1px var(--line-2); padding-inline: 14px; } .mr { position: relative; width: 36px; height: 36px; display: grid; place-items: center; border-radius: 11px; color: var(--ink-2); opacity: 0; } @media (pointer: coarse) { .mr { opacity: 1; width: 44px; height: 44px; } } @media (hover: hover) { .mr:hover { background: var(--press); } }
  @media (hover: hover) { .cb:hover { background: color-mix(in srgb, var(--c) 18%, var(--surface)); color: var(--ink); } }
  @media (pointer: coarse) { .cb { height: 44px; } }
</style>
