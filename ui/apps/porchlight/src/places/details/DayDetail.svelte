<script lang="ts">
  /** One day: its total, its month as bars of days (drag, arrows, or the steppers move), everything that happened. */
  import { spending, totalOut, monthEnd } from '@fm/data';
  import { scaleLinear, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import State from '../../ui/State.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Money from '../../ui/Money.svelte';
  import Line from '../transactions/Line.svelte';
  import { byDay } from '../../lib/runs';
  import { isDay } from '../../lib/title';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, fmtDate, count, dom, addDays } from '../../lib/fmt';
  let { arg }: { arg: string } = $props();
  const ok = $derived(isDay(arg));
  const mo = $derived(ok ? arg.slice(0, 7) : app.today.slice(0, 7));
  const rows = $derived(ok ? spending(app.s).everything.filter((r) => r.date === arg).sort((a, b) => Number(b.spend) - Number(a.spend) || Math.abs(b.amount) - Math.abs(a.amount)) : []);
  const spent = $derived(rows.filter((r) => r.spend)), moved = $derived(rows.filter((r) => !r.spend));
  const lines = $derived(byDay(spent)[0]?.lines ?? []), rest = $derived(byDay(moved)[0]?.lines ?? []);
  let open = $state.raw<ReadonlySet<string>>(new Set());
  const n = $derived(ok ? dom(monthEnd(mo + '-01')) : 30);
  const days = $derived.by(() => { const a = new Array<number>(n).fill(0); if (ok) for (const r of spending(app.s).rows({ range: mo })) a[r.day - 1]! += r.cents / 100; return a; });
  let W = $state(340), hov = $state<number | null>(null); const H = 84;
  const top = $derived(Math.max(1, ...days)); const y = $derived(scaleLinear().domain([0, top]).range([H - 18, 18]));
  const step = $derived(W / n), at = $derived(hov ?? dom(arg) - 1);
  const go = (d: string) => { if (d <= app.today) nav.show('day', d); };
  const iso = (i: number) => `${mo}-${String(i + 1).padStart(2, '0')}`;
  const toggle = (k: string) => { const s = new Set(open); if (!s.delete(k)) s.add(k); open = s; };
</script>
{#snippet list(ls: typeof lines)}<div class="rows">{#each ls as l (l.key)}{#if l.kind === 'row'}<Line row={l.row} />{:else}<Line row={l.row} run={l.rows} expanded={open.has(l.key)} ontoggle={() => toggle(l.key)} />{#if open.has(l.key)}{#each l.rows as r (r.key)}<Line row={r} indent />{/each}{/if}{/if}{/each}</div>{/snippet}
{#if ok}
  <div class="hd"><h2 class="t-title">{fmtDate(arg, 'full')}</h2><span class="st"><Btn kind="icon" icon="chevL" label="Day before" onclick={() => go(addDays(arg, -1))} /><Btn kind="icon" icon="chevR" label="Day after" disabled={arg >= app.today} onclick={() => go(addDays(arg, 1))} /></span></div>
  <p class="amt num" class:in={totalOut(spent) < 0}><Money v={Math.abs(totalOut(spent))} cents sign={totalOut(spent) < 0 ? 'always' : 'auto'} /></p>
  <p class="t-meta num">{count(spent.length)} {spent.length === 1 ? 'transaction' : 'transactions'}</p>
  <div class="dc" style="height:{H}px" use:size={(w) => { W = w; }}>
    <svg width={W} height={H} aria-hidden="true">
      <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
      {#each days as d, i (i)}{@const h = d > 0 ? Math.max(2, y(0) - y(d)) : 0}<rect x={i * step + step * .18} width={step * .64} y={y(0) - h} height={h} rx={Math.min(3, step * .3, h / 2)} fill={i === at ? 'var(--lamp-mark)' : 'var(--band-2)'} opacity={i === at ? 1 : .62} />{/each}
      {#each [0, 7, 14, 21, 28] as i (i)}{#if i < n}<text class="t-axis" x={Math.max(4, (i + .5) * step)} y={H - 3} text-anchor={i ? 'middle' : 'start'}>{i ? i + 1 : fmtDate(iso(0))}</text>{/if}{/each}
      {#if hov !== null}<text class="rd" x={Math.max(2, Math.min(W - 2, (at + .5) * step))} y="12" text-anchor={at < 4 ? 'start' : at > n - 5 ? 'end' : 'middle'}>{at + 1}: {money(days[at] ?? 0)}</text>{/if}
    </svg>
    <div class="hit" role="slider" tabindex="0" aria-label="Days of {fmtDate(arg, 'mylong')}" aria-valuemin={1} aria-valuemax={n} aria-valuenow={at + 1} aria-valuetext="{fmtDate(iso(at))}, {money(days[at] ?? 0)}" data-no-sheet use:scrub={{ onmove: (x) => { hov = x === null ? null : Math.max(0, Math.min(n - 1, Math.floor(x / step))); }, onkey: (d, big) => { hov = Math.max(0, Math.min(n - 1, at + d * (big ? 7 : 1))); }, onend: () => { if (hov !== null && iso(hov) !== arg) go(iso(hov)); } }} onkeydown={(e) => { if (e.key === 'Enter' && hov !== null) { e.preventDefault(); go(iso(hov)); } }}></div>
  </div>
  {#if lines.length}{@render list(lines)}{:else}<State compact icon="check" title="Nothing spent" />{/if}
  {#if rest.length}<h3 class="t-sec oth">Also</h3>{@render list(rest)}{/if}
{:else}<State compact icon="search" title="Not found" action="Close" onclick={() => nav.closeDetail()} />{/if}
<style>
  .hd { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; } .hd .t-title { padding-top: 8px; } .st { display: flex; } .amt { font-size: 2.5rem; font-weight: 650; letter-spacing: -.03em; line-height: 1; margin: 12px 0 8px; }
  .in { color: var(--up); }
  .dc { position: relative; margin: 14px 0 8px; } svg { overflow: visible; } .hit { position: absolute; inset: 0; border-radius: 12px; cursor: pointer; } text { font-family: var(--font); font-feature-settings: 'tnum'; } .rd { font-size: .8125rem; font-weight: 660; fill: var(--ink); }
  .rows { margin: 4px -16px 0; container-type: inline-size; } .oth { padding: 18px 0 2px; }
</style>
