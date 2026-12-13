<script lang="ts">
  /** The month as a list, by week, or one picked day. Every line says where it stands. */
  import Row from '../../ui/Row.svelte';
  import Est from '../../ui/Est.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Chip from '../../ui/Chip.svelte';
  import State from '../../ui/State.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { K } from '@fm/data';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, fmtDate, addDays, weekday, dayLabel, maskName } from '../../lib/fmt';
  import { entries, counts, shift, type Entry } from './data';
  import { aliased } from '../../lib/payee';
  import Ended from './Ended.svelte';
  import { rec } from './state.svelte';
  let { flat = false, day = rec.day, bare = false }: { /** On a card already: week headers are bands. */ flat?: boolean; /** One day only; null = the month. */ day?: string | null; /** Rows alone: something above names the day. */ bare?: boolean } = $props();
  const es = $derived(entries(app.s, rec.month));
  const list = $derived(day ? es.filter((e) => e.date === day) : es);
  const monday = (d: string) => addDays(d, -((weekday(d) + 6) % 7));
  function spanOf(w: string, end: string): string { const first = rec.month + '-01', last = addDays(addDays(first, 31).slice(0, 7) + '-01', -1), a = w < first ? first : w, z = end > last ? last : end; return a === z ? fmtDate(a) : `${fmtDate(a)} – ${fmtDate(z)}`; }
  interface G { key: string; label: string; rows: Entry[]; out: number; in: number; pays: number; est: boolean }
  const groups = $derived.by((): G[] => {
    const g = new Map<string, G>(), now = monday(app.today), put = (key: string, label: string, e: Entry) => { let x = g.get(key); if (!x) g.set(key, (x = { key, label, rows: [], out: 0, in: 0, pays: 0, est: false })); x.rows.push(e); if (counts(e) && e.state !== 'waiting') { if (e.est && !e.pays && e.state === 'due') x.est = true; if (e.amount! > 0) x.in += e.kind === 'dividend' ? 0 : e.amount!; else if (e.pays) x.pays -= e.amount!; else x.out -= e.amount!; } };
    if (day) { for (const e of list) put('day', dayLabel(day, app.today), e); return [...g.values()]; }
    const before = rec.month === rec.run ? entries(app.s, shift(rec.month, -1)).filter((e) => e.state === 'missing' || e.state === 'waiting') : [];
    const late = [...before, ...list.filter((e) => e.state === 'missing' || (e.state === 'waiting' && rec.month === rec.run))]; for (const e of late) put('late', e.state === 'missing' ? 'Missing' : 'Not in yet', e);
    const run = rec.month === rec.run, rest = list.filter((e) => !late.includes(e));
    for (const e of run ? rest.filter((x) => x.date >= app.today) : rest) { const w = monday(e.date), end = addDays(w, 6); put(w, w === now ? 'This week' : w === addDays(now, 7) ? 'Next week' : spanOf(w, end), e); }
    if (run) for (const e of [...rest.filter((x) => x.date < app.today)].reverse()) put('paid', 'Earlier', e);
    return [...g.values()];
  });
  const amt = (e: Entry) => (e.amount == null ? '' : (e.est ? '≈' : '') + money(e.amount, { cents: true, sign: e.amount > 0 && e.kind !== 'dividend' ? 'always' : 'never' }));
  const go = (e: Entry): (() => void) | undefined => (e.ref.sub ? () => nav.show('sub', e.ref.sub!) : e.ref.bill ? () => nav.show('bill', e.ref.bill!) : e.ref.card ? () => nav.open('account', e.ref.card!) : e.ref.tx ? () => nav.show('tx', e.ref.tx!) : undefined);
  const here = (e: Entry) => (e.ref.sub ? nav.isDetail('sub', e.ref.sub) : e.ref.bill ? nav.isDetail('bill', e.ref.bill) : false);
  const lost = $derived(app.settled && !app.got(K.bills, K.subscriptions) && rec.month >= rec.run);
</script>
{#if lost}<div class="lost"><State compact icon="alert" title="Could not load bills" action="Try again" busy={app.refreshing} onclick={app.refresh} /></div>{/if}
{#if day && !bare}<div class="pick" class:in2={flat}><Chip remove onclick={() => { rec.day = null; }} label="Clear {fmtDate(day, 'full')}">{fmtDate(day, 'wd')}, {fmtDate(day)}</Chip></div>{/if}
{#each groups as g (g.key)}
  <section aria-label={g.label} class:flat={flat || bare}>
    {#if !bare}<h3 class="dh t-meta" class:late={g.key === 'late'}><span class="gl">{#if g.key === 'late'}<Icon name="clock" size={14} w={2.4} />{/if}{g.label}</span><span class="num">{#if g.in > 0}<span class="in">{#if g.est}<span class="ap">≈</span>{/if}+{money(g.in)}</span>{/if}{#if g.pays >= .5}<span class="cd">{money(g.pays)} to cards</span>{/if}{#if g.out >= .5}<span>{#if g.est}<span class="ap">≈</span>{/if}{money(g.out)}</span>{/if}</span></h3>{/if}
    <div class="grp">{#each g.rows as e (e.id)}
      <Row onclick={go(e)} selected={here(e)} label="{e.title}, {amt(e)}, {dayLabel(e.date, app.today)}{e.state === 'paid' ? ', paid' : e.state === 'waiting' ? ', not in yet' : e.state === 'missing' ? ', missing' : ''}">
        {#snippet lead()}<Tile glyph={e.glyph} family={e.family} mono={e.kind === 'sub'} name={e.kind === 'sub' ? e.title : undefined} />{/snippet}
        {#snippet title()}{maskName(e.title, e.person)}{/snippet}
        {#snippet sub()}{#if !bare}<span class="num" class:soon={e.state === 'due' && e.date === app.today}>{dayLabel(e.date, app.today)}</span>{/if}{#if e.kind === 'bill' && e.detail && aliased(e.title)}<i></i><span>{e.detail}</span>{/if}{#if e.kind === 'yearly'}<i></i><span>Last year</span>{:else if e.split}<i></i><span class="num">{e.split}</span>{:else if e.accountLabel}<i></i><span>{e.accountLabel}</span>{/if}{#if e.kind === 'dividend' && e.state !== 'paid'}<i></i><span>Reinvested</span>{/if}{#if e.inferred}<i></i><span>Unsure</span>{/if}{#if e.varies && e.state === 'due'}<i></i><span>Varies</span>{/if}{/snippet}
        {#snippet figure()}<span class:inn={(e.amount ?? 0) > 0 && e.kind !== 'dividend'} class:gh={e.state === 'mark'}><Est t={amt(e)} /></span>{/snippet}
        {#snippet figureSub()}{#if e.state === 'paid'}<span class="st"><Icon name="check" size={13} w={2.6} />{(e.amount ?? 0) > 0 ? 'In' : 'Paid'}</span>{:else if e.state === 'differs'}<span class="st df"><Icon name="check" size={13} w={2.6} />was {money(e.was, { cents: true })}</span>{:else if e.state === 'waiting' && g.key !== 'late'}<span class="st wt"><Icon name="clock" size={13} w={2.4} />Not in yet</span>{:else if e.state === 'missing'}<span class="st wt"><Icon name="alert" size={13} w={2.4} />Missing</span>{/if}{/snippet}
      </Row>
    {/each}</div>
  </section>
{/each}
{#if !groups.length}<div class="grp" class:none={bare}><State compact icon="check" title={day ? 'Nothing that day' : 'Nothing this month'} /></div>{/if}
{#if !day && rec.month === rec.run}<Ended />{/if}
<style>
  .dh { display: flex; justify-content: space-between; gap: 12px; padding: 14px 16px 7px; font-weight: 620; color: var(--ink-2); } section:first-child .dh { padding-top: 6px; } .dh .num { display: inline-flex; gap: 12px; flex-wrap: wrap; justify-content: flex-end; } .cd { font-weight: 500; } .in, .inn { color: var(--up); } .late { color: var(--warn); } .gl { display: inline-flex; align-items: center; gap: 5px; }
  .grp { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; }
  .flat .grp { background: none; box-shadow: none; border-radius: 0; } .flat .dh { position: sticky; top: 0; z-index: 2; padding: 8px 16px 7px; background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); } section.flat:first-child .dh { padding-top: 8px; }
  .none { background: none; box-shadow: none; } .pick { padding: 4px 0 6px; } .in2 { padding: 8px 12px; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); } .soon { color: var(--lamp-text); font-weight: 640; } .gh { color: var(--ink-2); }
  .st { display: inline-flex; align-items: center; gap: 4px; } .wt { color: var(--warn); font-weight: 600; } .df { color: var(--lamp-text); font-weight: 600; }
</style>
