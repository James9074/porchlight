<script lang="ts">
  /**
   * A month of days. One rule for figures: bare = a bill, green with + = money in. What never touches cash (a reinvested dividend) is its glyph, no figure.
   * Narrow cells: a mark for each thing, then the bills, then what comes in. Wide cells name everything on its day. A week that holds more is taller.
   * Weeks start on Monday, as everywhere in the app. Arrows move a day or a week, Page Up and Down a month, Enter picks, Esc lets go.
   */
  import type { Snippet } from 'svelte';
  import { size } from '@fm/kit';
  import Glyph from '../glyph/Glyph.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { money, fmtDate, addDays, weekday, maskName } from '../lib/fmt';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { fitName } from '../places/recurring/short';
  import type { DaySum, Entry } from '../places/recurring/data';
  let { month, days, today, selected = null, onpick, onstep, avail = 0, min = 60, max = 92, label, under }: { month: string; days: ReadonlyMap<string, DaySum>; today: string; selected?: string | null; onpick: (d: string | null) => void; onstep: (n: -1 | 1) => void; /** Height for the weeks; 0 = their own. */ avail?: number; min?: number; max?: number; label: string; /** Opens under the picked day's week. */ under?: Snippet } = $props();
  let W = $state(360), root = $state<HTMLElement>(), at = $state<string | null>(null);
  const first = $derived(month + '-01');
  const startOf = $derived(addDays(first, -((weekday(first) + 6) % 7)));
  const weeks = $derived.by(() => { const out: string[][] = []; for (let d = startOf; d.slice(0, 7) <= month; d = addDays(d, 7)) out.push(Array.from({ length: 7 }, (_, i) => addDays(d, i))); return out; });
  const sc = $derived(Math.max(1, layout.scale));
  const tot = $derived(W / sc > 1060);
  const cw = $derived((W - (tot ? 104 * sc : 0)) / 7);
  const full = $derived(layout.desk && cw / sc >= 92);
  /** A cell too narrow for the bills and the pay beside its number. */
  const slimHead = $derived(full && cw / sc < 168);
  const amts = $derived(full && cw / sc >= 146);
  const big2 = $derived(sc >= 1.4);
  const PILL = 24, CAP = 6;
  /** What a wide cell lists: dividends that buy more of the fund are one line. */
  const shown = (s: DaySum | undefined): readonly Entry[] => { const es = s?.entries ?? [], d = es.findIndex((e) => e.kind === 'dividend'); return d < 0 ? es : es.filter((e, i) => e.kind !== 'dividend' || i === d); };
  const two = (s: DaySum | undefined) => !!s && s.out >= .5 && s.in > 0;
  /** Each week as tall as its fullest day; spare height is shared out. */
  const heights = $derived.by(() => {
    const own = weeks.map((w) => {
      const ds = w.filter((d) => d.startsWith(month)).map((d) => days.get(d));
      if (full) { const most = Math.max(0, ...ds.map((s) => Math.min(CAP, shown(s).length) + (slimHead && two(s) ? .7 : 0))); return Math.round(Math.max(min, 42 + most * PILL) * sc); }
      return Math.round((min + (ds.some(two) ? 15 : 0)) * sc);
    });
    const spare = avail - own.reduce((a, b) => a + b, 0); if (!avail || Math.abs(spare) < weeks.length) return own;
    if (spare > 0) { const add = Math.floor(spare / weeks.length); return own.map((h) => Math.round(Math.min(h + add, Math.max(h, max * sc)))); }
    if (full && !layout.wide) return own;
    // Narrow and over: every week gives the same, marks first, so no figure is ever cut.
    if (!full) { for (let b = min; b >= 40; b--) { const hs = weeks.map((w) => Math.round((b + (w.some((d) => d.startsWith(month) && two(days.get(d))) ? 15 : 0)) * sc)); if (b === 40 || hs.reduce((a, h) => a + h, 0) <= avail) return hs; } }
    // Over: the fullest weeks give first, and their cells end with a count.
    let cap = Math.max(...own); while (own.reduce((a, h) => a + Math.min(h, cap), 0) > avail && cap > min * sc) cap -= 4; return own.map((h) => Math.min(h, cap));
  });
  const stop = $derived(at && at.startsWith(month) ? at : selected?.startsWith(month) ? selected : today.startsWith(month) ? today : first);
  const short = (n: number) => (big2 ? (app.hidden ? money(n, { noSymbol: true }) : n >= 9950 ? Math.round(n / 1000) + 'K' : n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, '') + 'K' : money(Math.max(1, n), { noSymbol: true })) : n >= 9999.5 ? money(n, { compact: true, noSymbol: true }) : money(Math.max(1, n), { noSymbol: true }));
  const approx = (s: DaySum, d: string) => (s.est && d >= today ? '≈' : '');
  const compact = (n: number, sym = true) => money(n, { ...(n >= 10000 ? { compact: true } : {}), noSymbol: !sym });
  const inn = (e: Entry) => (e.amount ?? 0) > 0 && e.kind !== 'dividend';
  const color = (e: Entry) => (inn(e) ? 'var(--up)' : e.state === 'mark' || e.kind === 'dividend' ? 'var(--ink-3)' : `var(--c-${e.family})`);
  const ink = (e: Entry) => (inn(e) ? 'var(--up)' : e.state === 'mark' ? 'var(--ink-2)' : `var(--i-${e.family})`);
  /** Worth its glyph in a narrow cell: a large bill, a dividend. Everything else is a dot. */
  const marked = (e: Entry) => e.kind === 'dividend' || ((e.amount ?? 0) <= -500 && !e.pays);
  function marks(s: DaySum): { e: Entry; big: boolean }[] {
    const seen = new Set<string>(), out: { e: Entry; big: boolean; w: number }[] = [];
    for (const e of s.entries) { if (e.state === 'mark' && e.kind === 'yearly') continue; const big = marked(e); if (big) { if (seen.has(e.glyph)) continue; seen.add(e.glyph); } out.push({ e, big, w: big ? 17 : 9 }); }
    out.sort((a, b) => Number(b.big) - Number(a.big)); let room = cw / sc - 8; const fit: typeof out = []; for (const m of out) { if (fit.length >= 5 || m.w > room) break; fit.push(m); room -= m.w; } return fit;
  }
  const letters = (px: number) => Math.max(4, Math.floor(px / 7));
  const figure = (e: Entry): string => (e.kind === 'dividend' || e.amount == null ? '' : `${inn(e) ? '+' : ''}${compact(Math.abs(e.amount))}`);
  const named = (e: Entry): string => { const n = e.kind === 'dividend' ? 'Reinvested' : maskName(e.title, e.person), f = amts ? figure(e) + (e.est ? '≈ ' : '') : ''; return fitName(n, letters(cw / sc - 26 - (f ? f.length * 7.2 + 8 : 0))); };
  /** What the cell does not print: the rest of the day, in words. */
  const more = (d: string, s: DaySum | undefined) => `${s ? `. ${s.entries.slice(0, 6).map((e) => maskName(e.title, e.person)).join(', ')}` : ''}${s?.kept ? `, about ${money(s.kept)} of dividends, reinvested` : ''}${s?.pays ? `, ${money(s.pays)} of card payments` : ''}. ${fmtDate(d, 'full')}`;
  function key(e: KeyboardEvent) {
    if ((e.target as HTMLElement).closest('.under')) return;
    const step: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }; let to: string | null = null;
    if (e.key in step) to = addDays(stop, step[e.key]!); else if (e.key === 'Home') to = addDays(stop, -((weekday(stop) + 6) % 7)); else if (e.key === 'End') to = addDays(stop, 6 - ((weekday(stop) + 6) % 7));
    else if (e.key === 'PageUp' || e.key === 'PageDown') { e.preventDefault(); const n = e.key === 'PageUp' ? -1 : 1; onstep(n); at = null; requestAnimationFrame(() => root?.querySelector<HTMLElement>('[tabindex="0"]')?.focus()); return; }
    else if (e.key === 'Escape' && selected) { e.preventDefault(); e.stopPropagation(); onpick(null); return; } else return;
    e.preventDefault(); if (to! < first) to = first; if (to!.slice(0, 7) > month) to = addDays(first, new Date(Date.UTC(+month.slice(0, 4), +month.slice(5, 7), 0)).getUTCDate() - 1);
    at = to; requestAnimationFrame(() => root?.querySelector<HTMLElement>(`[data-d="${to}"]`)?.focus());
  }
</script>
<div class="cal" class:full class:tot class:slim={slimHead} class:big2 role="grid" tabindex="-1" aria-label={label} bind:this={root} use:size={(w) => { W = w; }} onkeydown={key}>
  <div class="wr hd" role="row">{#each ['M', 'T', 'W', 'T', 'F', 'S', 'S'] as d, i (i)}<span role="columnheader" aria-label={['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][i]} class="t-axis">{full ? ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][i] : d}</span>{/each}{#if tot}<span role="columnheader" class="t-axis wk">Week</span>{/if}</div>
  {#each weeks as w, wi (w[0])}
    {@const inw = w.filter((d) => d.startsWith(month)).map((d) => ({ d, s: days.get(d) }))}
    {@const wo = inw.reduce((a, x) => a + (x.s?.out ?? 0), 0)}
    {@const wn = inw.reduce((a, x) => a + (x.s?.in ?? 0), 0)}
    {@const we = inw.some((x) => x.s?.est && x.d >= today)}
    {@const h = heights[wi] ?? min}
    {@const one = h / sc - (!full && inw.some((x) => two(x.s)) ? 15 : 0)}
    <div class="wr" class:tight={one < 62} class:bare={one < 54} role="row" style="--rh:{h}px">
      {#each w as d (d)}
        {@const s = days.get(d)}
        {#if !d.startsWith(month)}<span class="cell out" role="gridcell" aria-hidden="true"></span>
        {:else}
        <button class="cell" role="gridcell" data-d={d} class:today={d === today} class:past={d < today} class:sel={d === selected} class:has={!!s} aria-selected={d === selected} tabindex={d === stop ? 0 : -1} onclick={() => { at = d; onpick(d === selected ? null : d); }} onfocus={() => { at = d; }}>
          <span class="top"><span class="n num">{Number(d.slice(8))}</span>{#if full && s}<span class="sum num">{#if s.out >= .5}<span><span class="ap">{approx(s, d)}</span>{compact(s.out)}</span>{/if}{#if s.in}<span class="in"><span class="ap">{approx(s, d)}</span>+{compact(s.in, !slimHead)}</span>{/if}</span>{/if}</span>
          {#if s}
            {#if full}
              {@const es = shown(s)}
              {@const room = Math.max(1, Math.floor((h / sc - 40 - (slimHead && two(s) ? 16 : 0)) / PILL))}
              {@const k = es.length <= room ? es.length : Math.max(1, room - 1)}
              <span class="names">{#each es.slice(0, k) as e (e.id)}<span class="nm" class:ghost={e.state === 'mark' || e.kind === 'dividend'} style="--c:{color(e)};--i:{ink(e)}" title="{maskName(e.title, e.person)}{figure(e) ? ' ' + figure(e) : ''}"><span class="ttl">{named(e)}</span>{#if amts && figure(e)}<span class="am num">{#if e.est}<span class="ap">≈</span>{/if}{figure(e)}</span>{/if}</span>{/each}{#if es.length > k}<span class="rest t-axis">+{es.length - k}</span>{/if}</span>
            {:else}
              <span class="gs" aria-hidden="true">{#each marks(s) as m (m.e.id)}{#if m.big}<span class="g" style="color:{ink(m.e)}"><Glyph name={m.e.glyph} size={15} /></span>{:else}<i style="background:{color(m.e)}"></i>{/if}{/each}</span>
              {#if s.out >= .5}<span class="a num">{#if !big2}{approx(s, d)}{/if}{short(s.out)}</span>{/if}
              {#if s.in}<span class="a num in">{#if !big2}{approx(s, d)}{/if}+{short(s.in)}</span>{/if}
            {/if}
          {/if}
          <span class="sr">{more(d, s)}</span>
        </button>{/if}
      {/each}
      {#if tot}<span class="wkt" role="gridcell">{#if wo >= .5}<b class="num">{#if we}<span class="ap">≈</span>{/if}{money(wo)}</b>{/if}{#if wn}<span class="num in">{#if we}<span class="ap">≈</span>{/if}+{money(wn, { compact: wn >= 1e4 })}</span>{/if}</span>{/if}
    </div>
    {#if under && selected && w.includes(selected) && selected.startsWith(month)}<div class="under" role="row"><div role="gridcell" style="--px:{((w.indexOf(selected) + .5) / 7) * 100}%">{@render under()}</div></div>{/if}
  {/each}
</div>
<style>
  .cal { min-width: 0; outline: none; } .wr { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); } .tot .wr { grid-template-columns: repeat(7, minmax(0, 1fr)) 6.5rem; }
  .hd { padding-bottom: 4px; } .hd span { text-align: center; font-weight: 600; color: var(--ink-2); } .full .hd span { text-align: left; padding-left: 12px; } .full .hd .wk { text-align: right; padding: 0 12px 0 0; }
  .cell { position: relative; display: flex; flex-direction: column; align-items: center; height: var(--rh); min-width: 0; padding: 3px 0; border-radius: 14px; text-align: center; overflow: clip; overflow-clip-margin: 4px; }
  .out { visibility: hidden; }
  .n { min-width: 1.75rem; height: 1.625rem; padding: 0 3px; display: grid; place-items: center; border-radius: 9px; font-weight: 620; font-size: .9375rem; color: var(--ink-2); flex: none; } .has .n { color: var(--ink); } .past .n { color: var(--ink-3); font-weight: 540; } .today .n { background: var(--lamp); color: var(--on-lamp); font-weight: 700; }
  .tight .n { height: 1.375rem; min-width: 1.5rem; font-size: .875rem; border-radius: 8px; } .tight .cell { padding-top: 2px; }
  .gs { display: flex; align-items: center; justify-content: center; gap: 3px; height: 1rem; margin-top: 1px; flex: none; } .g { display: grid; place-items: center; } .gs i { width: 6px; height: 6px; border-radius: 6px; } .past .gs { opacity: .6; } .bare .gs { display: none; }
  .a { font-size: .75rem; font-weight: 600; color: var(--ink-2); letter-spacing: -.014em; line-height: 1.25; white-space: nowrap; flex: none; } .in { color: var(--up); }
  .big2 .a { font-size: .6875rem; letter-spacing: -.03em; }
  .sel { background: var(--lamp-tint); box-shadow: inset 0 0 0 1.75px var(--lamp-mark); }
  .full .wr { border-top: 1px solid var(--line); } .full .hd { border-top: 0; } .full .cell { border-radius: 0; align-items: stretch; padding: 5px 6px 4px; text-align: left; } .full .cell + .cell { border-left: 1px solid var(--line); } .full .cell.out { visibility: visible; } .full .sel { border-radius: 14px; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 4px; } .sum { display: inline-flex; gap: 8px; font-size: .8125rem; font-weight: 560; color: var(--ink-2); letter-spacing: -.01em; } .full .n { font-weight: 650; }
  .slim .top { align-items: flex-start; } .slim .sum { flex-direction: column; align-items: flex-end; gap: 0; padding-top: 4px; line-height: 1.25; }
  .names { display: grid; gap: 2px; margin-top: 3px; } .nm { display: flex; align-items: center; justify-content: space-between; gap: 6px; height: 1.375rem; font-size: .8125rem; font-weight: 560; letter-spacing: -.008em; padding: 0 7px; border-radius: 7px; background: color-mix(in srgb, var(--c) calc(var(--tint) * .8), var(--surface)); color: var(--ink); white-space: nowrap; min-width: 0; } .ttl { min-width: 0; } .full:not(:has(.am)) .nm { padding-inline: 5px; font-size: .78125rem; letter-spacing: -.02em; } .am { color: var(--ink-2); flex: none; } .ghost { background: none; box-shadow: inset 0 0 0 1.25px var(--line-2); } .past .nm { background: var(--sunk); }
  .rest { padding: 1px 7px; color: var(--ink-2); font-weight: 620; } .wkt { display: grid; align-content: start; justify-items: end; gap: 1px; padding: 9px 12px 0 0; font-size: .875rem; background: var(--sunk); border-left: 1px solid var(--line); } .wkt b { font-weight: 620; } .wkt .in { font-size: .8125rem; font-weight: 600; }
  .cell .sr { left: 0; top: 0; width: 1px; } .under { animation: open var(--t3) var(--ease); } @keyframes open { from { opacity: 0; translate: 0 -8px; } }
  @media (hover: hover) { .cell.has:hover, .cell:not(.out):hover { background: var(--sunk); } .sel.has:hover { background: var(--lamp-tint); } }
  .cell:focus-visible { outline-offset: -2px; border-radius: 14px; z-index: 1; }
</style>
