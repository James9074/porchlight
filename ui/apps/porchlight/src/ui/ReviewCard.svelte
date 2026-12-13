<script lang="ts">
  /**
   * One merchant to file. Two stops to the right: file these, then "always". Left puts it at the end. Every move is also a button.
   */
  import { accountName, type QueueGroup } from '@fm/data';
  import { size } from '@fm/kit';
  import { drag, type DragMove } from '../lib/drag';
  import Tile from './Tile.svelte';
  import Chip from './Chip.svelte';
  import Icon from '../glyph/Icon.svelte';
  import Glyph from '../glyph/Glyph.svelte';
  import AlwaysLook from './AlwaysLook.svelte';
  import { app } from '../lib/app.svelte';
  import { review } from '../lib/review.svelte';
  import { cat } from '../lib/cats';
  import { openPad } from '../lib/edit.svelte';
  import { Spring1, rubber, haptic } from '../lib/motion';
  import { money, fmtDate, count, maskName } from '../lib/fmt';
  import { layout } from '../lib/layout.svelte';
  let { g, top = true, onprogress }: { g: QueueGroup; top?: boolean; /** 0 at rest, 1 when the card is clearly on its way out. */ onprogress?: (p: number) => void } = $props();
  const sug = $derived(review.sure(g));
  const picks = $derived(review.picks(g));
  /** As many as fit on one line beside More. */
  let cw = $state(340);
  const n = $derived(Math.max(1, Math.min(4, Math.floor((cw - 44) / (200 * layout.scale)) || (cw / layout.scale > 250 ? 2 : 1))) );
  const cols = $derived(cw / layout.scale >= 250 ? Math.max(2, n) : 1);
  const fits = $derived(picks.slice(0, cols));
  const always = $derived(review.always && review.canAlways(g));
  const prev = $derived(top && review.canAlways(g) ? review.preview(g, sug ?? picks[0] ?? 'shopping') : null);
  let peek = $state(false);
  const bare = $derived(cw / layout.scale < 330 && cols === 2 && fits.some((p) => cat(p).label.length > 11));
  const when = $derived(g.count === 1 ? fmtDate(g.last) : g.first === g.last ? fmtDate(g.last) : g.first.slice(0, 7) === g.last.slice(0, 7) ? `${fmtDate(g.first)}–${Number(g.last.slice(8))}` : `${fmtDate(g.first)} – ${fmtDate(g.last)}`);
  const acct = $derived(accountName(app.s, g.rows[0]!.account).short);
  let x = $state(0), el = $state<HTMLElement>(), gone = $state(false), stop = $state<0 | 1 | 2 | -1>(0);
  const sp = new Spring1(0, (v) => { x = v; onprogress?.(Math.min(1, Math.abs(v) / 180)); });
  const S1 = $derived((el?.offsetWidth ?? 340) * .24), S2 = $derived((el?.offsetWidth ?? 340) * .52);
  function leave(dir: 1 | -1, v: number, fn: () => void) { if (gone) return; gone = true; review.refocus = !!el?.contains(document.activeElement); sp.set(dir * ((el?.offsetWidth ?? 400) + 60), v, fn, { stiffness: 210, damping: 30, precision: 8 }); }
  function file(category: string, a = always) { leave(1, 900, () => review.file(g, category, a)); }
  function skip() { leave(-1, -900, () => { review.skip(g); gone = false; sp.jump(0); }); }
  function move(d: DragMove) {
    if (gone || !top) return; if (d.cancel) { stop = 0; sp.set(0, 0); return; } if (d.first) sp.stop();
    let nx = d.dx; if (nx > 0 && !sug) nx = rubber(nx, 120);
    sp.jump(nx);
    const s: typeof stop = nx > S2 && sug && review.canAlways(g) ? 2 : nx > S1 && sug ? 1 : nx < -S1 ? -1 : 0;
    if (s !== stop) { stop = s; haptic(s === 2 ? 14 : 8); }
    if (d.last) { const f = stop; stop = 0; if (f === 2) leave(1, d.vx * 1000, () => review.file(g, sug!, true)); else if (f === 1) leave(1, d.vx * 1000, () => review.file(g, sug!, always)); else if (f === -1 || d.vx < -.9) leave(-1, d.vx * 1000, () => { review.skip(g); gone = false; sp.jump(0); }); else sp.set(0, d.vx * 1000); }
  }
  const c = $derived(sug ? cat(sug) : null);
  // Keys and the stack reach the card in hand.
  $effect(() => { if (!top || !el) return; const me = { el, file: (k: string) => file(k), skip }; review.hand = me; return () => { if (review.hand === me) review.hand = null; }; });
</script>
<div class="card" class:top class:moving={Math.abs(x) > 24} bind:this={el} use:drag={{ onmove: move, filter: () => top && layout.coarse && !gone }} style="transform:translateX({x}px) rotate({x / 46}deg);--c:var(--c-{c?.family ?? 'money'});--i:var(--i-{c?.family ?? 'money'})" data-review={g.key}>
  <div class="top-row">
    <Tile node="uncategorized" name={g.person && app.hidden ? undefined : g.name} open size={48} />
    <div class="who"><span class="nm">{maskName(g.name, g.person)}</span><span class="t-meta"><span class="num">{when}</span><i></i>{acct}{#if g.count > 1}<i></i><span class="num"><span aria-hidden="true">×{count(g.count)}</span><span class="sr">{count(g.count)} purchases</span></span>{/if}</span></div>
    <span class="amt num">{money(g.total, { cents: true })}</span>
  </div>
  <div class="picks" class:bare style="--n:{cols}" use:size={(w) => { cw = w; }} role="group" aria-label="File {g.name} as">
    {#each fits as p, i (p)}<Chip glyph={cat(p).glyph} family={cat(p).family} strong={i === 0 && !!sug} onclick={() => file(p)}>{cat(p).label}</Chip>{/each}
    <span class="mo"><Chip icon="more" onclick={() => openPad(g.rows, (k) => file(k))} label="More categories">{''}</Chip></span>
  </div>
  <div class="foot">
    {#if review.canAlways(g)}<label class="always"><input type="checkbox" role="switch" bind:checked={review.always} aria-label="Always for {maskName(g.name, g.person)}" /><span class="sw" aria-hidden="true"></span><span>Always</span></label>{#if prev && always}<button class="reach num" aria-label="{count(prev.count)} purchases, {money(prev.total)}. Months" onclick={() => { peek = true; }}>{count(prev.count)}<span class="rm">&nbsp;· {money(prev.total)}</span></button>{/if}{/if}
    <span class="rt">{#if top && review.canUndo}<button class="later ic" aria-label="Undo" title="Undo (Z)" onclick={() => review.undo()}><Icon name="undo" size={20} w={2.1} /></button>{/if}<button class="later" onclick={skip}>Later</button></span>
  </div>
  {#if stop !== 0 || Math.abs(x) > 24}
    <div class="stamp" class:r={x > 0} class:arm={stop !== 0} aria-hidden="true">{#if x > 0 && c}<Glyph name={c.glyph} size={22} />{stop === 2 ? `Always ${c.label}` : c.label}{:else if x < 0}<Icon name="later" size={20} />Later{/if}</div>
  {/if}
</div>
{#if peek && prev}<AlwaysLook at={{ name: g.name, category: sug ?? picks[0] ?? 'shopping', preview: prev, rows: prev.count, total: prev.total }} onclose={() => { peek = false; }} />{/if}
<style>
  .card { position: relative; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px 16px 8px; container-type: inline-size; }
  .top-row { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 13px; transition: opacity var(--t1); } .moving .top-row { opacity: .12; }
  .who { flex: 1 1 5.5rem; min-width: 0; display: grid; gap: 2px; } .nm { font-size: 1.125rem; font-weight: 660; letter-spacing: -.012em; line-height: 1.2; overflow-wrap: anywhere; } .who .t-meta { display: flex; flex-wrap: wrap; align-items: center; column-gap: 6px; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
  .amt { font-size: 1.125rem; font-weight: 660; letter-spacing: -.015em; align-self: flex-start; margin-left: auto; line-height: 1.2; padding-top: 3px; }
  .picks { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)) auto; gap: 8px; margin-top: 14px; } .mo { grid-column: -2; } .picks > :global(.chip) { min-width: 0; padding-inline: 8px; } .bare > :global(.chip svg) { display: none; }
  .mo :global(.chip) { width: 46px; padding: 0; }
  .foot { display: flex; align-items: center; min-height: 48px; margin-top: 4px; }
  .reach { min-height: 44px; padding: 0 8px; margin-left: 4px; font-size: .8125rem; font-weight: 560; color: var(--ink-2); border-radius: 12px; text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; } .ic { display: grid; place-items: center; width: 44px; padding: 0 !important; }
  @container (max-width: 340px) { .rm { display: none; } }
  .always { position: relative; display: inline-flex; align-items: center; gap: 10px; min-height: 44px; font-weight: 600; font-size: .9375rem; cursor: pointer; } .always input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
  .sw { width: 42px; height: 26px; border-radius: 99px; background: var(--line-2); position: relative; flex: none; transition: background var(--t2); } .sw::after { content: ''; position: absolute; width: 20px; height: 20px; left: 3px; top: 3px; border-radius: 99px; background: #fff; transition: translate var(--t3) var(--spring); box-shadow: 0 1px 3px rgb(0 0 0 / .25); }
  input:checked + .sw { background: var(--lamp); } input:checked + .sw::after { translate: 16px 0; } input:focus-visible + .sw { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
  .rt { display: inline-flex; margin: 0 -8px 0 auto; }
  .later { min-height: 44px; padding: 0 12px; font-weight: 600; font-size: .9375rem; letter-spacing: -.008em; color: var(--ink-2); border-radius: 12px; }
  @media (hover: hover) { .later:hover { background: var(--press); color: var(--ink); } }
  .stamp { position: absolute; top: 18px; right: 16px; display: inline-flex; align-items: center; gap: 8px; padding: 9px 14px 9px 11px; border-radius: 13px; font-weight: 680; font-size: 1rem; background: var(--press); color: var(--ink-2); transition: background var(--t1), color var(--t1), scale var(--t2) var(--spring); }
  .stamp.r { right: auto; left: 16px; } .stamp.arm { scale: 1.06; } .stamp.r.arm { background: var(--c); color: #fff; } .stamp:not(.r).arm { background: var(--ink); color: var(--ground); }
</style>
