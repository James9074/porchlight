<script lang="ts" module>
  /** The month keeps the larger share; what is left holds whole category rows. */
  export const wideHero = (h: number): number => Math.max(250, Math.min(660, Math.round((h - 300) * .56)));
</script>
<script lang="ts">
  /** Home on a wide screen: the month over where it went · review with its progress · the last two weeks · worth and the next two. Every column ends on one line. */
  import { spending } from '@fm/data';
  import Section from '../ui/Section.svelte';
  import ReviewStack from '../ui/ReviewStack.svelte';
  import Delta from '../ui/Delta.svelte';
  import Row from '../ui/Row.svelte';
  import Tile from '../ui/Tile.svelte';
  import { groups } from '../places/accounts/groups';
  import StaleBar from '../ui/StaleBar.svelte';
  import Panel from './Panel.svelte';
  import RecentPanel from './RecentPanel.svelte';
  import MonthHero from './MonthHero.svelte';
  import YearBars from './YearBars.svelte';
  import Coming from './Coming.svelte';
  import Worth from './Worth.svelte';
  import TopCats from './TopCats.svelte';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { month } from '../lib/month.svelte';
  import { review } from '../lib/review.svelte';
  import { nav } from '../lib/nav.svelte';
  import { count, money, monthName } from '../lib/fmt';
  const catMonth = $derived(spending(app.s).month(month.value)?.status !== 'empty' ? month.value : month.last);
  const left = $derived(review.left);
  const ultra = $derived(layout.cls === 'ultra');
  /** Under the net worth, and adding up to it. */
  const lines = $derived(ultra ? groups(app.s, 'everything').flatMap((g) => g.lines) : []);
  const big = $derived(layout.w >= 3000);
  const heroH = $derived(wideHero(layout.h));
  const catN = $derived(Math.max(4, Math.min(10, Math.floor((layout.h - heroH - 18 - 24 - 234 - 14 - 40 - 12 - 47) / 58))));
</script>
<div class="wide" class:big class:ultra><h1 class="sr">{monthName(month.value, app.today)} spending</h1>
  <div class="col over">
    <div class="hero" data-anchor="month"><StaleBar inset={false} /><MonthHero height={heroH} bleed={28} tabs panels={big ? 3 : 2} card /></div>
    <div class="two">
      <Panel id="home|cats" title="Categories" href={nav.href('spending')} meta={monthName(catMonth, app.today)} scroll={false}><TopCats month={catMonth} limit={catN} fill /></Panel>
      <Panel id="home|year" title="Year" href={nav.href('cashflow')} meta="Spending, 12 months" scroll={false}><YearBars fill /></Panel>
    </div>
  </div>
  <div class="col rev">
    <Section title="To review" href={nav.href('review')} meta={left.count ? `${count(left.count)} purchases` : undefined} card={false}><div class="stk"><ReviewStack queue={200} grouped fill /></div></Section>
  </div>
  <div class="col"><RecentPanel /></div>
  {#if ultra}<div class="col"><Panel id="home|coming" title="Coming up" href={nav.href('recurring')} scroll={false}><Coming limit={60} days={14} fill /></Panel></div>{/if}
  <div class="col last" inert={!!nav.detail}>
    <Section title="Net worth" href={nav.href('accounts')}><Worth big /></Section>
    {#if ultra}<Panel id="home|accounts" title="Accounts" href={nav.href('accounts')}>{#each lines as l (l.id)}<Row href={l.href}>{#snippet lead()}<Tile glyph={l.glyph} family={l.family} />{/snippet}{#snippet title()}{l.label}{/snippet}{#snippet sub()}{#if l.sub}{l.sub}{/if}{/snippet}{#snippet figure()}{#if l.est}<span class="ap">≈</span>{/if}{money(l.value, { cents: !l.est })}{/snippet}{#snippet figureSub()}{#if l.day}<Delta v={l.day} size="s" est={l.est} />{/if}{/snippet}</Row>{/each}</Panel>
    {:else}<Panel id="home|coming" title="Coming up" href={nav.href('recurring')} scroll={false}><Coming limit={60} fill /></Panel>{/if}
  </div>
</div>
<style>
  .wide { position: absolute; inset: 0; display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(400px, .85fr) minmax(420px, .9fr) calc(var(--insp) - 24px); gap: 24px; padding: 18px 24px 24px 12px; }
  .big { grid-template-columns: minmax(0, 2fr) minmax(470px, .8fr) minmax(500px, .86fr) calc(var(--insp) - 24px); gap: 28px; }
  .ultra { grid-template-columns: minmax(0, 2.1fr) minmax(520px, .78fr) minmax(560px, .82fr) minmax(520px, .74fr) calc(var(--insp) - 24px); gap: 32px; }
  .col { min-height: 0; min-width: 0; display: flex; flex-direction: column; gap: 14px; container-type: inline-size; } .over { padding-left: 2px; }
  .hero { flex: none; } .two { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); gap: 24px; } .two > :global(.panel) { height: 100%; }
  .last > :global(.sec) { flex: none; }
  .rev > :global(.sec) { flex: 1; min-height: 0; display: flex; flex-direction: column; } .rev > :global(.sec > .body), .stk { flex: 1; min-height: 0; display: flex; flex-direction: column; }
</style>
