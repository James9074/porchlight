<script lang="ts">
  /** Review: five piles, one way of working. The card for one merchant at a time, the list for many, the pad always in reach. */
  import { onMount, untrack } from 'svelte';
  import { hotkeys, type Hotkey } from '@fm/kit';
  import { tidy, spending } from '@fm/data';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Stack from '../review/Stack.svelte';
  import Queue from '../review/Queue.svelte';
  import Progress from '../review/Progress.svelte';
  import PadGrid from '../review/PadGrid.svelte';
  import Context from '../review/Context.svelte';
  import Section from '../../ui/Section.svelte';
  import Questions from '../review/Questions.svelte';
  import Misfiled from '../review/Misfiled.svelte';
  import Bulk from '../review/Bulk.svelte';
  import type FileCard from '../review/FileCard.svelte';
  import { PILES, sitOf, view, log, fileGroup, type Pile } from '../review/sitting.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { month } from '../../lib/month.svelte';
  import { review } from '../../lib/review.svelte';
  import { ui } from '../../lib/ui.svelte';
  import { explain } from '../../lib/explain.svelte';
  import { pad, openPad } from '../../lib/edit.svelte';
  import { bulkFor, warmBulk } from '../../lib/bulk';
  import { PAD_KEYS } from '../review/padkeys';
  import { count, money, maskName, monthName } from '../../lib/fmt';
  let { arg }: { arg: string | null } = $props();
  untrack(() => { if (arg && (PILES as readonly string[]).includes(arg)) view.pile = arg as Pile; });
  let tabsEl = $state<HTMLElement>();
  $effect(() => { void pile; void shape; const t = tabsEl?.querySelector<HTMLElement>('[aria-selected="true"]'); if (t && tabsEl) tabsEl.scrollLeft = t.offsetLeft - tabsEl.clientWidth / 2 + t.offsetWidth / 2; });
  let W = $state(400), card = $state<ReturnType<typeof FileCard>>();
  const pile = $derived(view.pile), sit = $derived(sitOf(pile)), isQueue = $derived(pile === 'month' || pile === 'year');
  const ready = $derived(app.ok);
  const two = $derived(W >= 690 && layout.scale < 1.4), four = $derived(W >= 1560 && layout.scale < 1.4), rail = $derived(W >= 1040 && layout.scale < 1.4 && !four);
  const pads = $derived(two && !layout.coarse && layout.h >= 700);
  const groups = $derived(ready ? sit.groups : []), first = $derived(groups.find((g) => g.key === sit.at) ?? groups[0]);
  const piles = $derived.by(() => { if (!ready) return []; const td = tidy(app.s), m = review.left, y = td.queue('12m'), q = td.questions(), w = td.mislabeled(), b = bulkN; return [
    { id: 'month' as Pile, label: monthName(review.month, app.today), n: m.count, t: m.total }, { id: 'year' as Pile, label: '12 months', n: y.count, t: y.total }, { id: 'bulk' as Pile, label: 'In bulk', n: b.n, t: b.t },
    { id: 'questions' as Pile, label: 'Questions', n: q.length, t: q.reduce((a, x) => a + x.total, 0) }, { id: 'misfiled' as Pile, label: 'Misfiled', n: w.reduce((a, x) => a + x.count, 0), t: w.reduce((a, x) => a + x.total, 0) },
  ]; });
  const shape = $derived(piles.map((p) => p.n).join());
  /** Worked out quietly after the page is up; the last figure stands until then. */
  let bulkN = $state.raw<{ n: number | null; t: number }>({ n: null, t: 0 });
  $effect(() => { if (!ready) return; const s = app.s; return warmBulk(s, () => { const l = bulkFor(s); bulkN = { n: l.reduce((a, b) => a + b.count, 0), t: l.reduce((a, b) => a + b.total, 0) }; }); });
  const cur = $derived(piles.find((p) => p.id === pile));
  function go(p: Pile) { view.pile = p; nav.retarget(p === 'month' ? null : p); }
  /** Still filed the way the entry says. */
  const entries = $derived(ready ? log.list.filter((e) => { const r = spending(app.s).row(e.keys[0]!); return r?.category === e.category; }) : []);
  const free = () => ui.singleKeys && !ui.palette && !ui.prefs && !ui.keys && !pad.open && explain.id === null && !month.picking && nav.page?.page === 'review' && !nav.detail && ready && isQueue && !!first;
  const file = (k: string) => { if (card) card.file(k); else if (first) fileGroup(sit, first, k); };
  const jump = (d: 1 | -1) => { const i = groups.indexOf(first!); const g = groups[Math.max(0, Math.min(groups.length - 1, i + d))]; if (g) sit.at = g.key; };
  onMount(() => hotkeys(keys));
 const keys: (Hotkey & { show?: string })[] = [
    { keys: 'e', label: 'File as suggested', group: 'Review', when: free, run: () => { const s = first && sit.sure(first); if (s) file(s); } },
    { keys: 'l', label: 'Later', group: 'Review', when: free, run: () => { if (card) card.skip(); else if (first) sit.skip(first); } },
    { keys: 'a', label: 'Always', group: 'Review', when: free, run: () => { if (first && sit.canAlways(first)) sit.always = !sit.always; } },
    { keys: 'c', label: 'All categories', group: 'Review', when: free, run: () => openPad(first!.rows, file) },
    { keys: 'j,arrowdown', label: 'Next merchant', group: 'Review', when: free, run: () => jump(1) }, { keys: 'k,arrowup', label: 'Previous merchant', group: 'Review', when: free, run: () => jump(-1) },
    ...PAD_KEYS.map((k, i) => ({ keys: k, label: i ? '' : 'Pad category', show: '1 – 0, Q – F', group: 'Review', when: () => free() && pads, run: () => { const c = tidy(app.s).pad()[i]; if (c) file(c.key); } })),
  ];
</script>
{#snippet actions()}{#if ready && isQueue && !two}<Btn kind="tonal" size="s" onclick={() => { view.list = !view.list; }}>{view.list ? 'Cards' : 'List'}</Btn>{/if}{/snippet}
{#snippet sub()}{#if cur && !rail}<p class="t-meta num">{cur.n === null ? '' : cur.n ? `${count(cur.n)} · ${money(cur.t)}` : 'All done'}</p>{/if}{/snippet}
{#snippet tabs()}<div class="tabs hide-sb" role="tablist" aria-label="Piles" bind:this={tabsEl}>{#each piles as p (p.id)}<button role="tab" aria-selected={p.id === pile} class="tab" onclick={() => go(p.id)}><span>{p.label}</span><span class="num n">{p.n === null ? '' : count(p.n)}</span></button>{/each}</div>{/snippet}
{#snippet side()}<div class="piles" role="tablist" aria-label="Piles" aria-orientation="vertical">{#each piles as p (p.id)}<button role="tab" aria-selected={p.id === pile} class="pile" onclick={() => go(p.id)}><span class="t-row">{p.label}</span><span class="t-row num">{p.n === null ? '' : count(p.n)}</span><span class="t-meta num">{p.n === null ? '\u00a0' : p.n ? money(p.t) : 'Done'}</span></button>{/each}</div>{/snippet}
{#snippet filed()}<section class="log" aria-label="Filed"><header><h2 class="t-sec">Filed</h2><span class="t-meta num">{entries.length ? money(entries.reduce((a, e) => a + e.total, 0)) : ''}</span></header>{#if entries.length}<ul>{#each entries as e (e.id)}<li><Tile node={e.category} size={36} open={false} /><span class="mid"><span class="t-row">{maskName(e.name, e.person)}</span><span class="t-meta">{e.always ? 'Always ' : ''}{cat(e.category).label}</span></span><span class="t-row num">{money(e.total, { cents: true })}</span><Btn kind="icon" icon="undo" label="Undo {maskName(e.name, e.person)}" onclick={() => e.undo()} /></li>{/each}</ul>{:else}<p class="t-meta none">Nothing yet</p>{/if}</section>{/snippet}
<Page id="review" title="To review" {sub} {actions}>
  <div class="w" bind:clientWidth={W}>
    {#if app.status === 'loading'}<Gate bare cols={2}>{''}</Gate>{:else}<Gate>
      <div class="rv" class:two class:rail class:four>
        {#if rail}<div class="left">{@render side()}{#if two && entries.length}{@render filed()}{/if}</div>{:else}{@render tabs()}{/if}
        {#if isQueue}
          <div class="work">
            <div class="pgc" class:carded={two}>{#if rail || four}<h2 class="t-sec">{cur?.label}</h2>{/if}<Progress {sit} now={first?.key} /></div>
            {#if two || !view.list}<Stack {sit} {pads} bind:card />{/if}
            {#if pads && first}<PadGrid sug={sit.sure(first)} onpick={file} onfind={() => openPad(first!.rows, file)} />{/if}
            {#if four && first && layout.h > 1000}<Context g={first} />{/if}
            {#if !two && groups.length > (view.list ? 0 : 1)}<Queue {sit} first={view.list ? null : first?.key} cards={!view.list} />{/if}
          </div>
          {#if two}<div class="rest">{#if groups.length > 1}<Queue {sit} first={first?.key} />{:else if !rail && !four}{@render filed()}{/if}</div>{/if}
          {#if four}<div class="rest last">{#if entries.length}{@render filed()}{/if}{#if piles.find((p) => p.id === 'questions')?.n}<div class="qq"><Section title="Questions" card={false}><Questions /></Section></div>{/if}{#if tidy(app.s).mislabeled().length}<Section title="Misfiled" card={false}><Misfiled /></Section>{/if}</div>{/if}
        {:else}<div class="other">{#if pile === 'questions'}<Questions />{:else if pile === 'misfiled'}<Misfiled two={W >= 1100} />{:else}<Bulk two={W >= 1100} />{/if}</div>{/if}
      </div>
    </Gate>{/if}
  </div>
</Page>
<style>
  .rv { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; } .work, .rest, .other { display: grid; gap: 14px; grid-template-columns: minmax(0, 1fr); align-content: start; min-width: 0; } .other { display: block; }
  .two { grid-template-columns: minmax(0, 1.02fr) minmax(0, 1fr); gap: 16px 20px; } .two > .tabs, .two:not(.rail) > .other { grid-column: 1 / -1; }
  .rail { grid-template-columns: 204px minmax(0, 1.28fr) minmax(320px, 1fr); gap: 24px; } .rail > .other { grid-column: 2 / -1; } .four { grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr) minmax(360px, .9fr); gap: 16px 24px; } .four > .other { grid-column: 1 / -1; overflow-y: auto; scrollbar-width: none; margin: 0 -6px; padding: 0 6px 12px; }
  .tabs { display: flex; gap: 8px; overflow-x: auto; position: relative; mask-image: linear-gradient(to right, #000 calc(100% - 28px), transparent); margin: 0 calc(-1 * var(--gut-r)) 0 calc(-1 * var(--gut)); padding: 2px 34px 2px var(--gut); overscroll-behavior-x: contain; }
  .tab { display: inline-flex; align-items: center; gap: 7px; min-height: 44px; padding: 0 13px; border-radius: 12px; font-size: .875rem; font-weight: 600; white-space: nowrap; background: var(--press); flex: none; } .tab .n { color: var(--ink-2); font-weight: 550; } .tab[aria-selected='true'] { background: var(--ink); color: var(--ground); } .tab[aria-selected='true'] .n { color: inherit; opacity: .75; }
  .piles { display: grid; gap: 4px; align-content: start; position: sticky; top: 0; } .pile { display: grid; grid-template-columns: 1fr auto; gap: 0 8px; padding: 10px 14px; border-radius: var(--r-m); text-align: left; } .pile .t-meta { grid-column: 1 / -1; } .pile[aria-selected='true'] { background: var(--surface); box-shadow: var(--e1); } @media (hover: hover) { .pile:hover:not([aria-selected='true']) { background: var(--press); } }
  .log { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .log header { display: flex; align-items: baseline; justify-content: space-between; padding: 14px 16px 6px; } .log li { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 5px 6px 5px 16px; } .log li + li { border-top: 1px solid var(--line); } .mid { flex: 1; min-width: 0; display: grid; } .mid .t-row { overflow-wrap: anywhere; } .none { padding: 6px 16px 18px; }
  .qq { margin-top: -8px; } .left { display: grid; gap: 18px; align-content: start; min-width: 0; } .rail .log { border-radius: var(--r-m); }
  .carded { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px 18px 12px; } .carded h2 { padding-bottom: 10px; }
  /* Four columns end on one line; the lists scroll inside it. */
  .four { height: calc(calc(100 * var(--vh)) - 104px); min-height: 760px; grid-template-rows: auto minmax(0, 1fr); } .four > * { min-height: 0; } .four .log { flex: none; max-height: 40%; overflow-y: auto; } .four > .work { display: flex; flex-direction: column; } .four > .work > :global(*) { flex: none; } .four > .work > :global(.sec) { flex: 1 1 0; min-height: 0; display: flex; flex-direction: column; } .four > .work > :global(.sec > .body) { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: none; } .four > .work > :global(.sec .r) { max-height: none; }
  .four > .rest { overflow-y: auto; overflow-x: clip; scrollbar-width: none; border-radius: var(--r-l); } .four > .last { margin: 0 -6px; padding: 0 6px 6px; border-radius: 0; } .four > .rest:not(.last) { background: var(--surface); box-shadow: var(--e1); }
  @media (pointer: fine) { .four .qq :global(header), .four .last :global(header) { min-height: 34px; } }
  @media (max-height: 640px) { .rv { gap: 10px; } .work { gap: 10px; } }
</style>
