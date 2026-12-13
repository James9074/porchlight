<script lang="ts" module>
  import { nav } from '../../lib/nav.svelte';
  const open = (k: string) => nav.show('tx', k);
</script>
<script lang="ts">
  /**
   * One merchant to file, with what is needed to decide: the statement or the purchases, the likely categories, how far it reaches.
   * Right: file these, further: always. Left: later. Every move is also a button.
   */
  import { accountName, type QueueGroup } from '@fm/data';
  import { size } from '@fm/kit';
  import { drag, type DragMove } from '../../lib/drag';
  import Tile from '../../ui/Tile.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Glyph from '../../glyph/Glyph.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { openPad } from '../../lib/edit.svelte';
  import { Spring1, rubber, haptic } from '../../lib/motion';
  import { money, fmtDate, count, maskName } from '../../lib/fmt';
  import { layout } from '../../lib/layout.svelte';
  import { look } from '../../lib/always';
  import { memoText, statementText } from '../../lib/statement';
  import { fileGroup, type Sit } from './sitting.svelte';
  let { g, sit, top = true, pads = false, onprogress }: { g: QueueGroup; sit: Sit; top?: boolean; /** The full pad is on screen already. */ pads?: boolean; onprogress?: (p: number) => void } = $props();
  const sug = $derived(sit.sure(g)), picks = $derived(sit.picks(g));
  let cw = $state(340), more = $state(false);
  const cols = $derived(cw / layout.scale < 250 ? 1 : Math.max(2, Math.min(4, Math.floor((cw - (pads ? 0 : 54)) / (200 * layout.scale)))));
  const fits = $derived(picks.slice(0, cols));
  const bare = $derived(cw / layout.scale < 330 && cols === 2 && fits.some((p) => cat(p).label.length > 11));
  const can = $derived(sit.canAlways(g)), always = $derived(sit.always && can);
  const rule = $derived(top && can ? look(app.s, g.rule!.pattern, sug ?? picks[0], 100) : null);
  const when = $derived(g.first === g.last ? fmtDate(g.last) : `${fmtDate(g.first)} – ${fmtDate(g.last)}`);
  const acct = $derived(accountName(app.s, g.rows[0]!.account).short);
  const r0 = $derived(g.rows[0]!), hide = $derived(app.hidden && g.person);
  /** Purchases of the group by day, when there are enough to have a shape. */
  const days = $derived.by(() => { if (g.count < 4) return []; const m = new Map<string, { n: number; c: number }>(); for (const r of g.rows) { const e = m.get(r.date) ?? { n: 0, c: 0 }; e.n++; e.c += r.cents; m.set(r.date, e); } return [...m].sort((a, b) => (a[0] < b[0] ? -1 : 1)).map(([date, e]) => ({ date, n: e.n, t: e.c / 100 })); });
  const dmax = $derived(Math.max(1, ...days.map((d) => d.t)));
  let x = $state(0), el = $state<HTMLElement>(), gone = $state(false), stop = $state<0 | 1 | 2 | -1>(0);
  const sp = new Spring1(0, (v) => { x = v; onprogress?.(Math.min(1, Math.abs(v) / 180)); });
  const S1 = $derived((el?.offsetWidth ?? 340) * .24), S2 = $derived((el?.offsetWidth ?? 340) * .52);
  function leave(dir: 1 | -1, v: number, fn: () => void) { if (gone) return; gone = true; sp.set(dir * ((el?.offsetWidth ?? 400) + 60), v, fn, { stiffness: 210, damping: 30, precision: 8 }); }
  export function file(category: string, a = always) { leave(1, 900, () => fileGroup(sit, g, category, a)); }
  export function skip() { leave(-1, -900, () => { sit.skip(g); gone = false; sp.jump(0); }); }
  function move(d: DragMove) {
    if (gone || !top) return; if (d.cancel) { stop = 0; sp.set(0, 0); return; } if (d.first) sp.stop();
    let nx = d.dx; if (nx > 0 && !sug) nx = rubber(nx, 120); sp.jump(nx);
    const s: typeof stop = nx > S2 && sug && can ? 2 : nx > S1 && sug ? 1 : nx < -S1 ? -1 : 0;
    if (s !== stop) { stop = s; haptic(s === 2 ? 14 : 8); }
    if (d.last) { const f = stop; stop = 0; if (f === 2) leave(1, d.vx * 1000, () => fileGroup(sit, g, sug!, true)); else if (f === 1) leave(1, d.vx * 1000, () => fileGroup(sit, g, sug!, always)); else if (f === -1 || d.vx < -.9) leave(-1, d.vx * 1000, () => { sit.skip(g); gone = false; sp.jump(0); }); else sp.set(0, d.vx * 1000); }
  }
  const c = $derived(sug ? cat(sug) : null);
</script>
<div class="card" class:moving={Math.abs(x) > 24} bind:this={el} use:drag={{ onmove: move, filter: (e) => top && layout.coarse && !gone && !(e.target as HTMLElement).closest('[data-no-sheet]') }} style="transform:translateX({x}px) rotate({x / 46}deg);--c:var(--c-{c?.family ?? 'money'});--i:var(--i-{c?.family ?? 'money'})" data-review={g.key}>
  <div class="top-row">
    <Tile node="uncategorized" name={hide ? undefined : g.name} open size={56} />
    <div class="who"><h2 class="nm">{maskName(g.name, g.person)}</h2><span class="t-meta"><span class="num">{when}</span><i></i>{acct}{#if g.detail && !g.person}<i></i>{g.detail}{/if}</span></div>
    <span class="amt num">{money(g.total, { cents: true })}</span>
  </div>
  {#if days.length > 1}
    <button class="ev" onclick={() => { more = !more; }} aria-expanded={more}>
      <span class="sk" aria-hidden="true">{#each days as d (d.date)}<span style="height:{Math.max(8, (d.t / dmax) * 100)}%"></span>{/each}</span>
      <span class="t-meta num">{count(g.count)} purchases · {g.min === g.max ? money(g.min, { cents: true }) : `${money(g.min, { cents: true })} to ${money(g.max, { cents: true })}`}</span><span class="cv" class:up={more}><Icon name="chevD" size={16} w={2.3} /></span>
    </button>
  {:else if g.count > 1}<button class="ev" onclick={() => { more = !more; }} aria-expanded={more}><span class="t-meta num">{count(g.count)} purchases · {g.rows.slice(0, 3).map((r) => money(r.out, { cents: true })).join(', ')}</span><span class="cv" class:up={more}><Icon name="chevD" size={16} w={2.3} /></span></button>
  {:else}<a class="ev" href={nav.href('tx', r0.key)} onclick={(e) => { e.preventDefault(); open(r0.key); }} ><span class="t-meta st">{memoText(r0) && r0.memo ? memoText(r0) : statementText(r0)}</span><span class="sr">. Open transaction</span><span class="cv"><Icon name="chevR" size={16} w={2.3} /></span></a>{/if}
  {#if more && top}<div class="all scroll" data-no-sheet><Purchases rows={g.rows} /></div>{/if}
  <div class="picks" class:bare class:pads style="--n:{cols}" use:size={(w) => { cw = w; }} role="group" aria-label="File {hide ? 'this' : g.name} as">
    {#each fits as p, i (p)}<Chip glyph={cat(p).glyph} family={cat(p).family} strong={i === 0 && !!sug} onclick={() => file(p)} kbd={pads && i === 0 && sug ? 'E' : undefined}>{cat(p).label}</Chip>{/each}
    {#if !pads}<span class="mo"><Chip icon="more" onclick={() => openPad(g.rows, (k) => file(k))} label="More categories">{''}</Chip></span>{/if}
  </div>
  <div class="foot">
    {#if can}<label class="always"><input type="checkbox" role="switch" checked={sit.always} onchange={(e) => { sit.always = e.currentTarget.checked; }} aria-label="Always for {maskName(g.name, g.person)}" /><span class="sw" aria-hidden="true"></span><span>Always</span></label>{#if rule && (rule.changes > g.count || always)}<span class="t-meta num inall">{count(rule.changes)} · {money(rule.total, { cents: 'auto' })}</span>{/if}{/if}
    <span class="rt">{#if top && sit.canUndo}<button class="later ic" aria-label="Undo" title="Undo (Z)" onclick={() => sit.undo()}><Icon name="undo" size={20} w={2.1} /></button>{/if}<button class="later" onclick={skip}>Later</button></span>
  </div>
  {#if always && rule && rule.months.filter((m) => m.count).length > 1}<div class="mths"><MonthStrip data={rule.months} height={96} focus={g.rows[0]!.month} color="var(--c-{cat(sug ?? picks[0]).family})" label="Months the rule files" /></div>{/if}
  {#if stop !== 0 || Math.abs(x) > 24}<div class="stamp" class:r={x > 0} class:arm={stop !== 0} aria-hidden="true">{#if x > 0 && c}<Glyph name={c.glyph} size={22} />{stop === 2 ? `Always ${c.label}` : c.label}{:else if x < 0}<Icon name="later" size={20} />Later{/if}</div>{/if}
</div>
<style>
  .card { position: relative; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 18px 18px 8px; container-type: inline-size; }
  .top-row { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 14px; transition: opacity var(--t1); } .moving .top-row { opacity: .12; }
  .who { flex: 1 1 7rem; min-width: 0; display: grid; gap: 3px; } .nm { font-size: 1.25rem; font-weight: 670; letter-spacing: -.016em; line-height: 1.2; overflow-wrap: anywhere; } .who .t-meta { display: flex; flex-wrap: wrap; align-items: center; column-gap: 6px; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
  .amt { font-size: 1.375rem; font-weight: 660; letter-spacing: -.02em; line-height: 1.2; margin-left: auto; align-self: flex-start; padding-top: 4px; }
  @container (max-width: 336px) { .top-row { column-gap: 10px; } .who { flex-basis: 5.5rem; } .nm { font-size: 1.125rem; } .amt { font-size: 1.125rem; } }
  .ev { display: flex; align-items: center; gap: 10px; width: calc(100% + 16px); min-height: 44px; margin: 10px -8px 0; padding: 4px 8px; border-radius: 12px; text-align: left; } .ev .t-meta { flex: 1; min-width: 0; overflow-wrap: anywhere; } .cv { color: var(--ink-3); transition: rotate var(--t2) var(--ease); } .cv.up { rotate: 180deg; } .st { color: var(--ink-2); }
  .sk { display: flex; align-items: flex-end; gap: 2px; height: 30px; flex: 0 1 auto; } .sk span { width: 5px; border-radius: 2px; background: var(--band-2); }
  .all { max-height: 260px; margin: 4px -18px 8px; border-block: 1px solid var(--line); }
  .picks { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)) auto; gap: 8px; margin-top: 10px; } .picks.pads { grid-template-columns: repeat(var(--n), minmax(0, 1fr)); } .mo { grid-column: -2; } .mo :global(.chip) { width: 46px; padding: 0; } .picks > :global(.chip) { min-width: 0; padding-inline: 8px; } .bare > :global(.chip svg) { display: none; }
  .foot { display: flex; align-items: center; gap: 10px; min-height: 48px; margin-top: 4px; } .inall { white-space: nowrap; } .rt { display: inline-flex; margin: 0 -8px 0 auto; } .ic { display: grid; place-items: center; width: 44px; padding: 0 !important; }
  .always { position: relative; display: inline-flex; align-items: center; gap: 10px; min-height: 44px; font-weight: 600; font-size: .9375rem; cursor: pointer; } .always input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
  .sw { width: 42px; height: 26px; border-radius: 99px; background: var(--line-2); position: relative; flex: none; transition: background var(--t2); } .sw::after { content: ''; position: absolute; width: 20px; height: 20px; left: 3px; top: 3px; border-radius: 99px; background: #fff; transition: translate var(--t3) var(--spring); box-shadow: 0 1px 3px rgb(0 0 0 / .25); }
  input:checked + .sw { background: var(--lamp); } input:checked + .sw::after { translate: 16px 0; } input:focus-visible + .sw { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
  .later { min-height: 44px; padding: 0 12px; font-weight: 600; font-size: .9375rem; color: var(--ink-2); border-radius: 12px; }
  .mths { padding: 2px 0 10px; }
  @media (hover: hover) { .later:hover, .ev:hover { background: var(--press); color: var(--ink); } .ev:hover { background: var(--sunk); } }
  .stamp { position: absolute; top: 20px; right: 16px; display: inline-flex; align-items: center; gap: 8px; padding: 9px 14px 9px 11px; border-radius: 13px; font-weight: 680; font-size: 1rem; background: var(--press); color: var(--ink-2); transition: background var(--t1), color var(--t1), scale var(--t2) var(--spring); } .stamp.r { right: auto; left: 16px; } .stamp.arm { scale: 1.06; } .stamp.r.arm { background: var(--c); color: #fff; } .stamp:not(.r).arm { background: var(--ink); color: var(--ground); }
</style>
