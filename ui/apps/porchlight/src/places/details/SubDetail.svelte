<script lang="ts">
  import Tri from '../../ui/Tri.svelte';
  /** A subscription: cost, price over time, next charge, what pays it, its other lines, and a note. */
  import { K, billList, subscriptionList, accountList, coverage, spending, type SubItem } from '@fm/data';
  import State from '../../ui/State.svelte';
  import DetailSkeleton from '../../ui/DetailSkeleton.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Row from '../../ui/Row.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import MonthBars from '../../chart/MonthBars.svelte';
  import { onDestroy, untrack } from 'svelte';
  import { app } from '../../lib/app.svelte';
  import { nav, dec } from '../../lib/nav.svelte';
  import { cat } from '../../lib/cats';
  import { money, dayLabel, fmtDate } from '../../lib/fmt';
  let { arg }: { arg: string } = $props();
  const L = $derived(subscriptionList(app.s));
  const all = $derived([...L.active, ...L.other]);
  const s = $derived(all.find((x) => x.id === dec(arg, all.map((y) => y.id))));
  const bill = $derived(s ? billList(app.s).find((b) => b.subscriptionId === s.id) : undefined);
  function end() { if (!s || !bill) return; const name = s.name, u = app.s.setBillEnded(bill.api); nav.closeDetail(); app.done(u, `${name} ended`); }
  const look = (x: SubItem) => { const c = cat(x.category ?? 'subscriptions'); return c.open ? cat('subscriptions') : c; };
  const c = $derived(s ? look(s) : cat('subscriptions'));
  const off = $derived(!!s && s.status !== 'active' && s.status !== 'irregular');
  const hist = $derived.by(() => { if (!s) return []; const m = new Map<string, number>(); for (const x of s.charges) m.set(x.date.slice(0, 7), Math.round(((m.get(x.date.slice(0, 7)) ?? 0) + x.amount) * 100) / 100); const keys = [...m.keys()].sort(), first = keys[0], out: { month: string; total: number }[] = []; if (!first) return out; const last = keys[keys.length - 1]!; for (let d = first; d <= last && out.length < 14; d = new Date(Date.UTC(+d.slice(0, 4), +d.slice(5, 7), 1)).toISOString().slice(0, 7)) out.push({ month: d, total: m.get(d) ?? 0 }); return out.slice(-12); });
  const twins = $derived(s ? L.active.filter((x) => x.id !== s.id && x.label === s.label && x.account?.key === s.account?.key) : []);
  const shop = $derived(!!s && !!spending(app.s).merchant(s.merchantKey));
  const late = $derived(!!s?.nextDate && s.nextDate < app.today);
  const bal = $derived(s?.account ? accountList(app.s).find((a) => a.key === s.account!.key)?.value ?? coverage(app.s).accounts.find((a) => a.account.key === s.account!.key)?.balance ?? null : null);
  // ---- note
  let draft = $state(untrack(() => s?.note ?? '')), editing = $state(false), base = $state(untrack(() => s?.note ?? ''));
  $effect(() => { const n = s?.note ?? ''; untrack(() => { if (n !== base) { if (draft === base) draft = n; base = n; } }); });
  const dirty = $derived(draft.trim() !== (s?.note ?? ''));
  const cars = $derived([...new Set([...all.flatMap((x) => x.vehicle?.split(', ') ?? []), ...accountList(app.s).filter((a) => a.group === 'cars').map((a) => a.name.short)])]);
  const carish = $derived(!!s && (!!s.vehicle || cat(s.category).family === 'around' || /\b(car|cars|auto|drive|driving|toll|parking|radio|wash)\b|car$/i.test(s.name)));
  function save() { if (!s || !dirty) { editing = false; return; } const u = app.s.setSubscriptionNote(s.apiKey, draft.trim().slice(0, 500)); base = draft = draft.trim(); editing = false; app.done(u, draft ? `${s.name} note saved` : `${s.name} note removed`); }
  function cancel() { draft = s?.note ?? ''; editing = false; }
  // Leaving keeps what was typed, with Undo.
  onDestroy(() => { if (editing) save(); });
  function addCar(v: string) { const has = new RegExp(`\\b${v}\\b`, 'i').test(draft); draft = has ? draft.replace(new RegExp(`\\s*\\b${v}\\b`, 'i'), '').trim() : `${draft.trim()} ${v}`.trim(); editing = true; }
</script>
{#if s}
  <div class="hd"><Tile glyph={c.glyph} family={c.family} size={56} mono name={s.name} /><div><h2 class="t-title">{s.name}</h2><p class="t-meta">{[s.detail && !/^via /i.test(s.detail) ? s.detail : '', s.via && `via ${s.via}`, off ? 'Stopped' : ''].filter(Boolean).join(' · ') || c.label}</p></div></div>
  <dl class="two"><div><dt>{off ? 'Was a month' : 'A month'}</dt><dd class="num">{money(s.monthly, { cents: true })}</dd></div><div><dt>{off ? 'Was a year' : 'A year'}</dt><dd class="num">{money(s.annual)}</dd></div></dl>
  {#if s.priceChange && !s.priceChange.small}<p class="pc t-row" class:dn={s.priceChange.delta < 0}><Tri up={s.priceChange.delta > 0} w={10} /><span class="num">{money(s.priceChange.from, { cents: true })} → {money(s.priceChange.to, { cents: true })}</span><span class="t-meta num">{fmtDate(s.priceChange.date, 'md')} · {money(s.priceChange.delta * 12, { sign: 'always' })} a year</span></p>{/if}
  {#if hist.length > 1}<div class="ch"><MonthBars data={hist} height={124} color="var(--c-{c.family})" label="{s.name} charges" focus={hist[hist.length - 1]!.month} /></div>{/if}
  <dl class="facts">
    {#if s.nextDate}<div><dt>Next</dt><dd class="num" class:wt={late}>{late ? `Not in yet, ${fmtDate(s.nextDate)}` : dayLabel(s.nextDate, app.today)}</dd></div>{/if}
    {#if s.perCycle > 1}<div><dt>Charges</dt><dd class="num">{s.perCycle} × {money(s.charge, { cents: true })}</dd></div>{/if}
    <div><dt>Last</dt><dd class="num">{money(s.charge, { cents: true })} · {fmtDate(s.lastDate)}</dd></div>
    <div><dt>Since</dt><dd class="num">{fmtDate(s.firstDate, 'my')}</dd></div>
    {#if s.vehicle}<div><dt>Car</dt><dd>{s.vehicle}</dd></div>{/if}
  </dl>
  <section class="note" aria-label="Note">
    <h3 class="t-meta">Note</h3>
    <textarea aria-label="Note for {s.name}" rows={Math.min(5, Math.max(2, Math.ceil(draft.length / 38)))} maxlength="500" placeholder="Add a note" bind:value={draft} onfocus={() => { editing = true; }} onkeydown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel(); e.currentTarget.blur(); } else if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); e.currentTarget.blur(); } }}></textarea>
    {#if editing && carish && cars.length}<div class="cars">{#each cars as v (v)}<Chip on={new RegExp(`\\b${v}\\b`, 'i').test(draft)} onclick={() => addCar(v)}>{v}</Chip>{/each}</div>{/if}
    {#if dirty}<div class="acts"><Btn kind="quiet" size="s" onclick={cancel}>Cancel</Btn><Btn kind="primary" size="s" onclick={save}>Save</Btn></div>{/if}
  </section>
  <div class="links">
    {#each twins as t (t.id)}<Row onclick={() => nav.show('sub', t.id)}>{#snippet lead()}<Tile glyph={look(t).glyph} family={look(t).family} />{/snippet}{#snippet title()}{t.name}{/snippet}{#snippet sub()}Same merchant{/snippet}{#snippet figure()}{money(t.monthly, { cents: true })}{/snippet}</Row>{/each}
    {#if s.account}<Row href={nav.href('account', s.account.key)}>{#snippet lead()}<Tile glyph={s.account!.kind === 'card' ? 'card' : 'columns'} family="money" />{/snippet}{#snippet title()}{s.account!.label}{/snippet}{#snippet sub()}Paid from{/snippet}{#snippet figure()}{money(bal)}{/snippet}</Row>{/if}
    {#if shop}<Row href={nav.href('merchant', s.merchantKey)}>{#snippet lead()}<Tile glyph={c.glyph} family={c.family} />{/snippet}{#snippet title()}All charges{/snippet}{#snippet sub()}{c.label}{/snippet}{#snippet figure()}<Icon name="chevR" size={18} w={2.2} />{/snippet}</Row>{/if}
  </div>
  {#if bill}<div class="end"><Btn kind="tonal" full onclick={end}>Mark as ended</Btn></div>{/if}
{:else if app.waiting(K.subscriptions, K.bills)}<DetailSkeleton />
{:else}<State compact icon="search" title="Not found" action="Close" onclick={() => nav.closeDetail()} />{/if}
<style>
  .hd { display: flex; gap: 14px; align-items: center; } .two { display: grid; grid-template-columns: 1fr 1fr; margin: 18px 0 10px; } .two dt { font-size: .8125rem; font-weight: 520; color: var(--ink-2); } .two dd { margin: 0; font-size: 1.625rem; font-weight: 650; letter-spacing: -.02em; }
  .pc { display: flex; align-items: center; gap: 4px 8px; flex-wrap: wrap; color: var(--lamp-text); } .dn { color: var(--up); } .ch { margin: 10px 0 4px; }
  .facts { border-top: 1px solid var(--line); margin-top: 12px; } .facts div { display: flex; justify-content: space-between; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--line); font-size: .9375rem; } .facts dt { color: var(--ink-2); font-weight: 520; } dd { margin: 0; font-weight: 600; text-align: right; } .two dd { text-align: left; } .wt { color: var(--warn); }
  .note { margin-top: 16px; display: grid; gap: 7px; } .note h3 { font-weight: 620; } textarea { width: 100%; border: 0; border-radius: var(--r-m); background: var(--press); padding: 11px 13px; resize: none; font-size: 1rem; font-weight: 500; line-height: 1.4; outline: none; color: var(--ink); } textarea:focus { box-shadow: inset 0 0 0 2px var(--lamp-mark); } textarea::placeholder { color: var(--ink-3); opacity: 1; } .acts { display: flex; justify-content: flex-end; gap: 6px; } .cars { display: flex; flex-wrap: wrap; gap: 6px; }
  .end { margin-top: 14px; } .links { margin: 10px -16px 0; } .links :global(.fig svg) { color: var(--ink-3); }
</style>
