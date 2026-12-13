<script lang="ts">
  /** What is owned and what the market did to it. A holding opens in place on a narrow screen and beside the list on a wide one. */
  import type { Snippet } from 'svelte';
  import { holdings, holdingsBySymbol, measure, pct, spending } from '@fm/data';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Money from '../../ui/Money.svelte';
  import Row from '../../ui/Row.svelte';
  import Delta from '../../ui/Delta.svelte';
  import Cash from '../plan/Cash.svelte';
  import TxList from '../../ui/TxList.svelte';
  import Cols from '../accounts/Cols.svelte';
  import Holdings from '../accounts/Holdings.svelte';
  import Asset from '../accounts/Asset.svelte';
  import Market from '../accounts/Market.svelte';
  import { hold } from '../accounts/holdstate.svelte';
  import '../accounts/measures';
  import { app } from '../../lib/app.svelte';
  import { moveDay } from '../../lib/day';
  import { layout } from '../../lib/layout.svelte';
  import { dec, nav } from '../../lib/nav.svelte';
  import { count, money } from '../../lib/fmt';
  import { firstHolding, symbolColors, symbolTag } from '../../lib/symbol';
  let { arg }: { arg: string | null } = $props();
  const ok = $derived(app.ok);
  const list = $derived(ok ? holdingsBySymbol(app.s) : []);
  const lots = $derived(ok ? holdings(app.s).filter((h) => !h.cash).sort((a, b) => b.value - a.value) : []);
  const sel = $derived(dec(arg, list.map((h) => h.symbol)));
  let bodyW = $state(0), extra = $state<number[]>([]);
  const trades = $derived(ok ? spending(app.s).everything.filter((r) => r.flow === 'portfolio' && !/sweep/i.test(r.merchant)) : []);
  const two = $derived(bodyW >= 780);
  const shown = $derived(sel ?? (two && ok ? firstHolding(list) : null));
  function pick(s: string) { nav.retarget(!two && sel === s ? null : s); }
  const total = $derived(list.reduce((t, h) => t + h.value, 0));
  const day = $derived(list.reduce((t, h) => t + (h.unitWord === 'dollars' ? 0 : h.day ?? 0), 0));
  const COL = $derived(ok ? symbolColors(app.s) : {});
  const plan = (w: number): { cols: Snippet[][]; widths?: string; flex?: number[]; tail?: number[] } => (w >= 1500 ? { cols: [[top, holds, gains, market], [asset], [cash, recent]], widths: 'minmax(0,1fr) minmax(0,1.15fr) minmax(0,.95fr)', flex: [0, 1], tail: [2] } : w >= 780 ? { cols: [[top, holds, gains], [asset, market]], widths: 'minmax(0,1fr) minmax(0,1fr)' } : { cols: [[top, holds, market, gains]] });
</script>
{#snippet top()}<section class="top">
  <div class="g"><div><span class="t-meta">Market value</span><span class="t-fig"><span class="num">{money(total)}</span></span>{#if day}<Delta v={day} suffix={moveDay()} size="s" />{/if}</div>{#if list[0]}<div class="r"><span class="t-meta">{symbolTag(list[0].symbol)}</span><span class="t-fig num">{pct((list[0].value / total) * 100, 1)}</span><span class="t-meta num">{money(list[0].value)}</span></div>{/if}</div>
  <div class="bar" role="img" aria-label={list.map((h) => `${h.label} ${pct((h.value / total) * 100, 1)}`).join(', ')}>{#each list as h (h.symbol)}<span style="flex:{Math.max(h.value / total, .006)};background:{COL[h.symbol] ?? 'var(--c-money)'}"></span>{/each}</div>
</section>{/snippet}
{#snippet holds()}<Section title="Holdings">
  <div class="ctl"><Seg label="Figure" size="s" value={hold.fig} options={[{ value: 'value', label: 'Value' }, { value: 'price', label: 'Price' }, { value: 'units', label: 'Units' }]} onchange={(v) => { hold.fig = v; }} /><Seg label="Change" size="s" value={hold.chg} options={[{ value: 'day', label: moveDay() === 'today' ? 'Today' : moveDay() }, { value: 'gain', label: 'Gain' }]} onchange={(v) => { hold.chg = v; }} /><Seg label="Change in" size="s" value={hold.pct ? 'pct' : 'usd'} options={[{ value: 'usd', label: '$', sr: 'Dollars' }, { value: 'pct', label: '%', sr: 'Percent' }]} onchange={(v) => { hold.pct = v === 'pct'; }} /></div>
  {#if two}<Holdings onpick={pick} sel={shown} colors={COL} />{:else}<Holdings onpick={pick} sel={shown} colors={COL}>{#snippet inline(sym)}<Asset symbol={sym} height={150} flush />{/snippet}</Holdings>{/if}
</Section>{/snippet}
{#snippet asset()}{#if shown}{#key shown}<Asset symbol={shown} height={bodyW >= 1500 ? 260 + (extra[1] ?? 0) : Math.max(220, Math.min(560, layout.h * .4))} bleed={20} />{/key}{/if}{/snippet}
{#snippet gains()}<Section title="Gains"><div class="gh"><div><span class="t-meta">Over cost</span><span class="t-fig"><Money v={measure(app.s, 'gain.unrealized')?.value} m="gain.unrealized" sign="always" label="Gain over cost" /></span></div><div class="r"><span class="t-meta">Index funds</span><span class="t-fig2"><Money v={measure(app.s, 'funds')?.value} m="funds" label="Index funds" /></span></div></div><div class="nolead">{#each lots as h (h.key)}<Row href={nav.href('account', h.accountKey)}>{#snippet title()}{h.label}{/snippet}{#snippet sub()}<span>{h.account.short}</span>{#if h.cost !== null}<i class="dot"></i><span class="num">{#if h.costDerived}<span class="ap">≈</span>{/if}{money(h.cost)} cost</span>{/if}{/snippet}{#snippet figure()}{#if h.gain === null}–{:else}<Delta v={h.gain} />{/if}{/snippet}{#snippet figureSub()}{h.gainPct === null ? '' : pct(h.gainPct, 1, 'always')}{/snippet}</Row>{/each}</div></Section>{/snippet}
{#snippet cash()}<Section title="Cash" href={nav.href('plan')}><Cash /></Section>{/snippet}
{#snippet market()}<Section title="Market"><Market height={150 + (bodyW >= 1500 ? Math.min(220, extra[0] ?? 0) : 0)} /></Section>{/snippet}
{#snippet recent()}<Section title="Trades" card={false} meta={count(trades.length)}><TxList rows={trades.slice(0, 30)} sticky={false} /></Section>{/snippet}
<Page id="investments" title="Investments"><Gate><div bind:clientWidth={bodyW}><Cols {plan} bind:extra /></div></Gate></Page>
<style>
  .top { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 16px; display: grid; gap: 14px; } .g { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; } .g div { display: grid; gap: 4px; justify-items: start; } .g .r { justify-items: end; }
  .bar { display: flex; gap: 2px; height: 30px; border-radius: 11px; overflow: clip; } .bar span { min-width: 4px; }
  .ctl { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 16px 6px; } .ctl :global(.seg button) { padding: 0 10px; } .ctl > :global(:nth-child(2)) { margin-left: auto; } @container (max-width: 400px) { .ctl > :global(:first-child) { width: 100%; } .ctl > :global(:first-child button) { flex: 1; } .ctl > :global(:nth-child(2)) { margin-left: 0; } .ctl > :global(:nth-child(3)) { margin-left: auto; } }
  .gh { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; padding: 14px 16px 12px; border-bottom: 1px solid var(--line); } .gh div { display: grid; gap: 4px; justify-items: start; } .gh .r { justify-items: end; align-content: end; } .t-fig2 { font-size: 1.0625rem; font-weight: 640; letter-spacing: -.012em; }
  .nolead :global(.divider + .divider)::before { left: 16px; }
  .dot { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
</style>
