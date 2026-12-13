<script lang="ts" module>
  /** Measured section heights outlive the component, so coming back does not jump. */
  const heights = new Map<string, number>();
</script>
<script lang="ts">
  /**
   * The long list: months, days with sticky headers and totals, repeats folded into one line. Only what is near the window is in the page.
   * It scrolls with whichever pane holds it, and keeps its day through a fold.
   */
  import { tick, untrack } from 'svelte';
  import { slide } from 'svelte/transition';
  import { spending, measure, type SpendRow } from '@fm/data';
  import Line from './Line.svelte';
  import Money from '../../ui/Money.svelte';
  import { monthMeasure } from '../../lib/measures';
  import Icon from '../../glyph/Icon.svelte';
  import { byDay, type Line as L } from '../../lib/runs';
  import { app } from '../../lib/app.svelte';
  import { layout, rect } from '../../lib/layout.svelte';
  import { dayLabel, money, netText, monthName } from '../../lib/fmt';
  import { tx, totals, type Totals } from './store.svelte';
  let { rows, top = 0, stick = 0, dense = false, sort = 'date', months = true }: { rows: readonly SpendRow[]; /** Where the first row may stop. */ top?: number; /** Pulls the sticky header over the pane's top padding. */ stick?: number; dense?: boolean; sort?: 'date' | 'size'; months?: boolean } = $props();
  interface Sec { key: string; date: string | null; month: { m: string; t: Totals; posting: boolean } | null; lines: L[]; out: number }
  let root = $state<HTMLElement>(), y = $state(0), vh = $state(900), bump = $state(0), wide = $state(false);
  let open = $state.raw<ReadonlySet<string>>(new Set());
  const toggle = (k: string) => { const n = new Set(open); if (!n.delete(k)) n.add(k); open = n; };
  const secs = $derived.by((): Sec[] => {
    if (sort === 'size') { const out: Sec[] = []; for (let i = 0; i < rows.length; i += 30) out.push({ key: 's' + i, date: null, month: null, lines: rows.slice(i, i + 30).map((row) => ({ kind: 'row', key: row.key, row })), out: 0 }); return out; }
    const by = new Map<string, SpendRow[]>(); for (const r of rows) { const a = by.get(r.month); if (a) a.push(r); else by.set(r.month, [r]); }
    let m = '';
    return byDay(rows).map((d): Sec => { const k = d.date.slice(0, 7), first = months && k !== m; m = k; return { key: d.date, date: d.date, month: first ? { m: k, t: totals(by.get(k)!), posting: spending(app.s).month(k)?.status === 'provisional' } : null, lines: d.lines, out: d.out }; });
  });
  const rowH = $derived(wide ? (dense ? 42 : 56) : 62);
  const est = (s: Sec): number => heights.get(id(s)) ?? (s.date ? 37 : 0) + (s.month ? 58 : 0) + s.lines.length * (rowH + .5) + (s.date ? 0 : 0);
  const id = (s: Sec) => `${s.key}|${s.lines.length}|${s.month ? 1 : 0}|${rowH}|${layout.scale}`;
  const offs = $derived.by(() => { void bump; void rowH; const o = new Float64Array(secs.length + 1); for (let i = 0; i < secs.length; i++) o[i + 1] = o[i]! + est(secs[i]!); return o; });
  const at = (v: number) => { let a = 0, b = secs.length; while (a < b) { const k = (a + b) >> 1; if (offs[k + 1]! <= v) a = k + 1; else b = k; } return a; };
  const from = $derived(Math.max(0, at(y - 700))), to = $derived(Math.min(secs.length, at(y + vh + 900) + 1));
  const win = $derived(secs.slice(from, to));
  let sc: HTMLElement | null = null;
  /** What is at the top of the window, and how far down the list it was: rows that arrive above it push it down, and the scroll follows. */
  let held2: { key: string; off: number; sig: string } | null = null;
  function hold() {
    const m = held2; if (!m || !sc || !root) return; held2 = null; if (m.sig !== tx.sig + tx.sort) return;
    const i = secs.findIndex((s) => s.key === m.key); if (i < 0) return;
    const d = offs[i]! - m.off; if (Math.abs(d) > .5) sc.scrollTop += d; held2 = { ...m, off: offs[i]! };
  }
  $effect(() => { void secs; untrack(hold); });
  function find(): HTMLElement | null { for (let e = root?.parentElement ?? null; e; e = e.parentElement) { const s = getComputedStyle(e); if (s.display !== 'contents' && /(auto|scroll)/.test(s.overflowY)) return e; } return null; }
  let raf = 0;
  function read() { raf = 0; if (!root || !sc) return; y = rect(sc).top - rect(root).top; vh = sc.clientHeight; wide = root.clientWidth >= 700; const k = at(Math.max(0, y + top)); held2 = y + top > 40 && secs[k] ? { key: secs[k].key, off: offs[k]!, sig: tx.sig + tx.sort } : null; const d = secs[Math.min(secs.length - 1, at(Math.max(0, y + top + 60)))]; tx.seen = d?.date ?? d?.lines[0]?.row.date ?? null; }
  const on = () => { if (!raf) raf = requestAnimationFrame(read); };
  function attach() { const n = find(); if (n === sc) { read(); return; } sc?.removeEventListener('scroll', on); sc?.style.removeProperty('overflow-anchor'); sc = n; sc?.addEventListener('scroll', on, { passive: true }); if (sc) sc.style.overflowAnchor = 'none'; read(); }
  $effect(() => { if (!root) return; untrack(attach); const ro = new ResizeObserver(() => attach()); ro.observe(root); return () => { ro.disconnect(); sc?.removeEventListener('scroll', on); sc?.style.removeProperty('overflow-anchor'); sc = null; cancelAnimationFrame(raf); raf = 0; }; });
  // Keep the day at the top when the layout class changes.
  let cls = layout.cls, held: string | null = null, ht = 0;
  // The window changes before the layout class does: remember the day from before either.
  const onResize = () => { held ??= tx.seen; clearTimeout(ht); ht = window.setTimeout(() => { held = null; }, 600); };
  $effect(() => { const c = layout.cls; if (c === cls) return; cls = c; const day = held ?? untrack(() => tx.seen); void tick().then(() => requestAnimationFrame(() => { attach(); if (!day || !sc || !root) return; const i = secs.findIndex((s) => (s.date ?? '') <= day); if (i > 0) sc.scrollTop += rect(root).top - rect(sc).top + offs[i]! - top; on(); })); });
  $effect(() => { addEventListener('resize', onResize); return () => { removeEventListener('resize', onResize); clearTimeout(ht); }; });
  // A new search starts at its first row.
  let was = tx.sig + tx.sort;
  $effect(() => { const s = tx.sig + tx.sort; if (s === was) return; was = s; untrack(() => { if (sc && root && y > 0) sc.scrollTop += rect(root).top - rect(sc).top - top - 8; on(); }); });
  // The rows changed under the scroll position.
  $effect(() => { void rows; on(); });
  function sized(node: HTMLElement, s: Sec) {
    let cur = s; const ro = new ResizeObserver(() => { if (node.querySelector('.opened')) return; const h = node.offsetHeight, k = id(cur), old = heights.get(k) ?? est(cur); heights.set(k, h); if (Math.abs(old - h) <= .5) return; bump++;
      // Grew or shrank above the window: hold what is being read still. (The browser's own anchoring is off: it would hold on to the spacers.)
      if (sc && rect(node).bottom <= rect(sc).top + 1) sc.scrollTop += h - old; });
    ro.observe(node); return { update(n: Sec) { cur = n; }, destroy() { ro.disconnect(); } };
  }
  /** Bring a month to the top. */
  export function goMonth(m: string): void { const i = secs.findIndex((s) => s.date?.startsWith(m)); if (i >= 0 && sc && root) { sc.scrollTop += rect(root).top - rect(sc).top + offs[i]! - top; on(); } }
  function key(e: KeyboardEvent) {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return; const hits = [...(root?.querySelectorAll<HTMLElement>('.hit') ?? [])], i = hits.indexOf(document.activeElement as HTMLElement); if (i < 0) return;
    e.preventDefault(); const n = hits[i + (e.key === 'ArrowDown' ? 1 : -1)]; if (!n) return;
    if (e.shiftKey) { const a = hits[i]!.parentElement!.dataset.tx!, b = n.parentElement!.dataset.tx!; extend(a, b); }
    n.focus(); n.scrollIntoView({ block: 'nearest' });
  }
  const keysOf = (k: string): string[] => { for (const s of win) for (const l of s.lines) { if (l.row.key === k) return l.kind === 'run' ? l.rows.map((r) => r.key) : [k]; } return [k]; };
  /** Shift + a step: the row left and the row reached are both selected. */
  export function extend(a: string, b: string): void { const n = new Set(tx.sel); for (const k of [...keysOf(a), ...keysOf(b)]) n.add(k); tx.selecting = true; tx.sel = n; tx.anchor = b; }
  export function toggleAt(k: string): void { tx.toggle(keysOf(k)); }
</script>
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="list" bind:this={root} style="--stick:{stick}px" onkeydown={key} role="presentation">
  <div style="height:{offs[from]}px"></div>
  {#each win as s (s.key)}
    <section use:sized={s} aria-label={s.date ? dayLabel(s.date, app.today) : undefined}>
      {#if s.month}<header class="mh"><h2 class="t-title">{monthName(s.month.m, app.today)}</h2>{#if s.month.posting}<span class="post t-meta"><Icon name="clock" size={15} w={2.1} /><span class="pw">Still posting</span></span>{/if}<dl>{#if s.month.t.out}<div><dt>Spent</dt><dd class="num"><Money v={s.month.t.out} m={measure(app.s, monthMeasure('spent', s.month.m, false)) && !tx.narrowed ? monthMeasure('spent', s.month.m, false) : undefined} label="Spent, {monthName(s.month.m, app.today)}" /></dd></div>{/if}{#if s.month.t.in}<div><dt>In</dt><dd class="num">{money(s.month.t.in)}</dd></div>{/if}</dl></header>{/if}
      {#if s.date}<h3 class="dh t-meta"><span>{dayLabel(s.date, app.today)}</span>{#if s.out}<span class="num" class:in={s.out < 0}>{netText(s.out)}</span>{/if}</h3>{/if}
      <div class="grp" class:first={!s.date && s.key === 's0'} class:last={!s.date && s === secs[secs.length - 1]} class:mids={!s.date}>
        {#each s.lines as l (l.key)}
          <div class="ln" class:dense>
            {#if l.kind === 'row'}<Line row={l.row} {dense} date={!s.date} />
            {:else}<Line row={l.row} run={l.rows} {dense} expanded={open.has(l.key)} ontoggle={() => toggle(l.key)} />
              {#if open.has(l.key)}<div class="opened" transition:slide={{ duration: layout.reduced ? 0 : 200 }}>{#each l.rows as r (r.key)}<Line row={r} indent {dense} />{/each}</div>{/if}{/if}
          </div>
        {/each}
      </div>
    </section>
  {/each}
  <div style="height:{Math.max(0, offs[secs.length]! - offs[to]!)}px"></div>
</div>
<style>
  .list { container-type: inline-size; overflow-anchor: none; } section { display: flow-root; }
  .mh { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; min-height: 58px; padding: 18px 16px 2px; } section:first-of-type .mh { padding-top: 6px; min-height: 46px; }
  .mh h2 { font-size: 1.3125rem; } .post { display: inline-flex; align-items: center; gap: 5px; color: var(--warn); font-weight: 600; } dl { display: flex; gap: 14px; margin-left: auto; } dl div { display: flex; gap: 6px; align-items: baseline; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: .9375rem; font-weight: 640; }
  .dh { position: sticky; top: var(--stick); z-index: 2; display: flex; justify-content: space-between; padding: 12px 16px 7px; min-height: 37px; font-weight: 620; background: var(--ground); }
  .in { color: var(--up); }
  .grp { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } .mids { border-radius: 0; } .mids.first { border-radius: var(--r-l) var(--r-l) 0 0; } .mids.last { border-radius: 0 0 var(--r-l) var(--r-l); } .mids.first.last { border-radius: var(--r-l); }
  .ln + .ln { position: relative; } .ln + .ln::before { content: ''; position: absolute; z-index: 1; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); pointer-events: none; }
  .opened { box-shadow: inset 0 1px 0 var(--line); }
  @container (min-width: 700px) { .ln + .ln::before { left: 72px; right: 18px; } .mh, .dh { padding-left: 18px; padding-right: 18px; } }
  @container (max-width: 520px) { .mh { padding-inline: 12px; column-gap: 8px; } dl { gap: 10px; } .pw { position: absolute; clip-path: inset(50%); } .post { padding: 4px 0; } }
</style>
