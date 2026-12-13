<script lang="ts">
  /** What the market alone did, month by month: price change and dividends, without money put in or taken out. */
  import { marketResults, measure } from '@fm/data';
  import { scaleLinear, size } from '@fm/kit';
  import { scrub } from '../../lib/scrub';
  import Money from '../../ui/Money.svelte';
  import Sk from '../../ui/Sk.svelte';
  import Delta from '../../ui/Delta.svelte';
  import { app } from '../../lib/app.svelte';
  import { fmtDate, money } from '../../lib/fmt';
  const all = $derived(marketResults(app.s));
  const ms = $derived(all.filter((m) => /^\d{4}-\d\d$/.test(m.key) && !m.understated).slice(-12));
  let W = $state(340), at = $state<number | null>(null);
  let { height: H = 150 }: { height?: number } = $props();
  const hi = $derived(Math.max(1, ...ms.map((m) => Math.max(0, m.market)))), lo = $derived(Math.min(-1, ...ms.map((m) => Math.min(0, m.market))));
  const y = $derived(scaleLinear().domain([lo, hi]).range([H - 26, 8])); const step = $derived(W / Math.max(1, ms.length)), bw = $derived(Math.min(26, step * .6));
  const cur = $derived(ms[at ?? ms.length - 1]);
  const lines = $derived([['market.ytd', 'This year'], ['market.12mo', '12 months'], ['market.lastMonth', 'Last month']].map(([id, label]) => ({ id: id!, label: label!, m: measure(app.s, id!) })).filter((x) => x.m?.value != null));
</script>
{#if !ms.length && !app.settled}<div class="mk" role="status" aria-label="Loading"><Sk w={140} h={18} /><div style="height:10px"></div><Sk h={H} r={14} /></div>
{:else}<div class="mk">
  {#if cur}<div class="hd"><span class="t-meta">{fmtDate(cur.key + '-01', 'my')}</span><Delta v={cur.market} />{#if cur.dividends >= 1}<span class="t-meta num dv">{money(cur.dividends)} dividends</span>{/if}</div>{/if}
  <div class="ch" style="height:{H}px" use:size={(w) => { W = w; }}>
    <svg width={W} height={H} aria-hidden="true">
      {#each ms as m, i (m.key)}{@const a = y(Math.max(0, m.market))}{@const b = y(Math.min(0, m.market))}<rect x={(i + .5) * step - bw / 2} y={a} width={bw} height={Math.max(2, b - a)} rx="4" fill={m.market < 0 ? 'var(--down)' : 'var(--up)'} opacity={cur === m ? 1 : .5} /><text class="t-axis" class:on={cur === m} x={(i + .5) * step} y={H - 5} text-anchor="middle">{fmtDate(m.key + '-01', step > 34 ? 'm' : 'narrow')}</text>{/each}
      <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
    </svg>
    <div class="hit" role="slider" tabindex="0" aria-label="Market by month" aria-valuemin={1} aria-valuemax={Math.max(1, ms.length)} aria-valuenow={(at ?? ms.length - 1) + 1} aria-valuetext={cur ? `${fmtDate(cur.key + '-01', 'my')}, ${money(cur.market, { sign: 'always' })}` : ''} data-no-pull use:scrub={{ onmove: (x) => { at = x === null ? null : Math.max(0, Math.min(ms.length - 1, Math.floor(x / step))); }, onkey: (d) => { at = Math.max(0, Math.min(ms.length - 1, (at ?? ms.length - 1) + d)); } }}></div>
  </div>
  <dl>{#each lines as l (l.id)}<div><dt>{l.label}</dt><dd><Money v={l.m!.value} m={l.id} sign="always" label="Market, {l.label}" /></dd></div>{/each}</dl>
</div>{/if}
<style>
  .mk { padding: 14px 16px 6px; } .hd { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; min-height: 28px; } .dv { margin-left: auto; } .ch { position: relative; } .hit { position: absolute; inset: 0; border-radius: 12px; } text { font-family: var(--font); } .on { fill: var(--ink); font-weight: 680; }
  dl div { display: flex; justify-content: space-between; align-items: center; min-height: 46px; border-top: 1px solid var(--line); } dl { margin-top: 8px; } dt { color: var(--ink-2); font-weight: 520; font-size: .9375rem; } dd { margin: 0; font-weight: 620; font-size: .9375rem; }
</style>
