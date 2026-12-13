<script lang="ts">
  /**
   * Where a transaction is filed, and how far the answer reaches: just this, the merchant's others, or always.
   * Just this: one press on a category files it. Further: the chips choose, what it would change follows the choice, and one button does it.
   */
  import { spending, tidy, type SpendRow } from '@fm/data';
  import { size } from '@fm/kit';
  import Chip from '../../ui/Chip.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Seg from '../../ui/Seg.svelte';
  import MonthStrip from './MonthStrip.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat, rowCat } from '../../lib/cats';
  import { categorizeRows, openPad } from '../../lib/edit.svelte';
  import { picksFor, sureFor } from '../../lib/suggest';
  import { haptic } from '../../lib/motion';
  import { count, maskName, money } from '../../lib/fmt';
  import { layout } from '../../lib/layout.svelte';
  import { alwaysFor, fileAlways, look } from '../../lib/always';
  type Reach = 'one' | 'these' | 'always';
  let { row, start = 'one', keys = false }: { row: SpendRow; start?: Reach; /** E files it. */ keys?: boolean } = $props();
  let reach = $state<Reach | null>(null), cw = $state(320), chosen = $state<string | null>(null);
  const c = $derived(rowCat(row)), name = $derived(maskName(row.merchant, row.person));
  /** The merchant's other rows filed the same way (or not filed). */
  const group = $derived(spending(app.s).rows({ merchant: row.merchantKey }).filter((r) => r.source === 'simplefin' && !r.prefeed && r.cents > 0 && (row.uncategorized ? r.uncategorized : r.node === row.node)));
  const always = $derived(alwaysFor(app.s, row));
  const sure = $derived(row.uncategorized ? sureFor(app.s, [row]) : null);
  const picks = $derived(picksFor(app.s, [row]).filter((k) => k !== row.node));
  const fits = $derived.by(() => { const chip = (l: string) => l.length * 7.5 * layout.scale + (layout.coarse ? 57 : 53); let w = cw - 60 - (row.uncategorized ? 0 : chip(c.label)), n = 0; for (const p of picks) { w -= chip(cat(p).label); if (w < 0) break; n++; } return picks.slice(0, Math.max(row.uncategorized ? 1 : 0, Math.min(4, n))); });
  const opts = $derived<{ value: Reach; label: string }[]>([{ value: 'one', label: 'Just this' }, ...(group.length > 1 ? [{ value: 'these' as const, label: `These ${count(group.length)}` }] : []), ...(always?.safe ? [{ value: 'always' as const, label: 'Always' }] : [])]);
  const now = $derived<Reach>(opts.some((o) => o.value === (reach ?? start)) ? reach ?? start : 'one');
  /** What the preview is about: the chip pressed, else where it is filed now, else the likeliest. */
  const target = $derived(chosen ?? (row.uncategorized ? sure ?? picks[0] ?? 'shopping' : row.node));
  const far = $derived(now !== 'one');
  const extra = $derived(far && target !== row.node && !fits.includes(target) ? target : null);
  const moot = $derived(now === 'these' && target === row.node);
  const rule = $derived(now === 'always' && always ? look(app.s, always.pattern, target, always.priority) : null);
  const stay = $derived((rule?.preview.blocked.categories ?? []).filter((b) => b.label !== cat(target).label));
  const span = $derived.by(() => { const ms = rule ? rule.months : now === 'these' ? tidy(app.s).sp.monthly({ merchant: row.merchantKey }, 12).map((m) => ({ month: m.month, total: group.filter((r) => r.month === m.month).reduce((a, r) => a + r.out, 0), count: 0 })) : []; return ms; });
  const n = $derived(rule ? rule.changes : group.length), sum = $derived(rule ? rule.total : group.reduce((a, r) => a + r.out, 0));
  function file(k: string) {
    haptic(8);
    if (now === 'always' && always) { const u = fileAlways(app.s, row, always, k); app.done(u, `Always ${cat(k).label} · ${count(u.count)} filed`); }
    else categorizeRows(now === 'these' ? group : [row], k);
    reach = null; chosen = null;
  }
  const press = (k: string) => { if (far) chosen = k; else file(k); };
  const more = () => openPad(now === 'these' ? group : [row], far ? (k) => { chosen = k; } : file);
</script>
<section class="filing" aria-label="Category">
  <div class="chips" use:size={(w) => { cw = w; }}>
    {#if !row.uncategorized}<Chip glyph={c.glyph} family={c.family} strong={!c.open && (!far || target === row.node)} pressed={far ? target === row.node : undefined} onclick={() => (far ? (chosen = row.node) : more())} label={far ? c.label : `Category: ${c.label}. Change`}>{c.label}</Chip>{/if}
    {#each extra ? [extra, ...fits.slice(0, -1)] : fits as k, i (k)}<Chip glyph={cat(k).glyph} family={cat(k).family} strong={far ? target === k : row.uncategorized && i === 0 && !!sure} pressed={far ? target === k : undefined} kbd={row.uncategorized && i === 0 && sure && now === 'one' && keys ? 'E' : undefined} onclick={() => press(k)} label={far ? cat(k).label : `File ${name} as ${cat(k).label}`}>{cat(k).label}</Chip>{/each}
    <Chip icon="more" onclick={more} label="All categories">{''}</Chip>
  </div>
  {#if opts.length > 1}<Seg label="How far" fill value={now} options={opts} onchange={(v) => { reach = v; chosen = null; }} />{/if}
  {#if now !== 'one'}
    <div class="look" aria-live="polite">
      <dl><div class="to"><Tile node={target} open={false} size={32} /><span class="t-row">{cat(target).label}</span></div>{#if rule}<div><dt>Matches</dt><dd class="num">{count(rule.matches)}</dd></div><div><dt>Changes</dt><dd class="num">{count(rule.changes)}</dd></div>{:else}<div><dt>Purchases</dt><dd class="num">{count(n)}</dd></div>{/if}<div><dt>Total</dt><dd class="num">{money(sum, { cents: 'auto' })}</dd></div></dl>
      {#if n > 0}<MonthStrip data={span} height={layout.short ? 84 : 104} focus={row.month} color="var(--c-{cat(target).family})" label="Months it changes" />{/if}
      {#if rule?.older.count}<p class="t-meta num">{count(rule.older.count)} older · {money(rule.older.total)}</p>{/if}
      {#if stay.length}<p class="t-meta num">{stay.map((b) => `${count(b.count)} ${b.count === 1 ? "stays" : "stay"} ${b.label}`).join(' · ')}</p>{/if}
      {#if !moot}<Btn kind="primary" full onclick={() => file(target)}>{now === 'always' ? `Always ${cat(target).label}` : `File ${count(n)} as ${cat(target).label}`}</Btn>{/if}
    </div>
  {/if}
</section>
<style>
  .filing { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); } .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .look { border-radius: var(--r-m); background: var(--sunk); padding: 12px 14px 8px; display: grid; gap: 6px; grid-template-columns: minmax(0, 1fr); }
  dl { display: flex; flex-wrap: wrap; gap: 8px 22px; align-items: end; } .to { display: flex; align-items: center; gap: 9px; flex: 1 1 100%; } .look :global(.btn) { margin: 4px 0 6px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: 1.125rem; font-weight: 650; letter-spacing: -.015em; } p { padding-bottom: 4px; }
</style>
