<script lang="ts">
  /** The month header and the calendar. On a phone a picked day opens under its week. */
  import Calendar from '../../chart/Calendar.svelte';
  import DayList from './DayList.svelte';
  import Btn from '../../ui/Btn.svelte';
  import { tick } from 'svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { fmtDate, addDays, dayLabel } from '../../lib/fmt';
  import { entries, byDate } from './data';
  import { rec } from './state.svelte';
  import { haptic } from '../../lib/motion';
  let { avail = 0, min = 60, max = 92, head = true, inline = false }: { avail?: number; min?: number; max?: number; head?: boolean; /** The picked day's list opens in place. */ inline?: boolean } = $props();
  const m = $derived(rec.month);
  const days = $derived(byDate(entries(app.s, m)));
  const name = $derived(fmtDate(m + '-01', m.slice(0, 4) === app.today.slice(0, 4) ? 'mlong' : 'mylong'));
  let box = $state<HTMLElement>(), day = $state<HTMLElement>();
  async function show() { await tick(); day?.scrollIntoView({ block: 'nearest', behavior: layout.reduced ? 'auto' : 'smooth' }); }
  function pick(d: string | null) { rec.day = d; haptic(5); if (d) { rec.tab = 'list'; if (inline) void show(); } }
  function hop(n: number) { const d = addDays(rec.day!, n); if (d.startsWith(m)) pick(d); }
</script>
<div class="cc" bind:this={box}>
  {#if head}<header><h2 class="t-title">{name}</h2><span class="st">{#if m !== rec.run}<Btn kind="quiet" size="s" onclick={() => { rec.month = rec.run; }}>Today</Btn>{/if}<Btn kind="icon" icon="chevL" label="Previous month" kbd="[" disabled={!rec.canPrev} onclick={() => rec.step(-1)} /><Btn kind="icon" icon="chevR" label="Next month" kbd="]" disabled={!rec.canNext} onclick={() => rec.step(1)} /></span></header>{/if}
  {#snippet under()}<section class="day" bind:this={day} aria-label={fmtDate(rec.day!, 'full')}><div class="dh"><Btn kind="icon" icon="chevL" label="Day before" disabled={rec.day!.endsWith('-01')} onclick={() => hop(-1)} /><h3 class="t-row">{dayLabel(rec.day!, app.today)}</h3><Btn kind="icon" icon="chevR" label="Day after" disabled={!addDays(rec.day!, 1).startsWith(m)} onclick={() => hop(1)} /><Btn kind="icon" icon="x" label="Close day" onclick={() => pick(null)} /></div><DayList day={rec.day} bare /></section>{/snippet}
  <Calendar month={m} {days} today={app.today} selected={rec.day} {avail} {min} {max} label="{name}, bills and income" onstep={(n) => rec.step(n)} onpick={pick} under={inline && rec.day ? under : undefined} />
</div>
<style>
  header { display: flex; align-items: center; justify-content: space-between; min-height: 44px; } h2 { font-size: 1.25rem; padding-left: 6px; } .st { display: inline-flex; align-items: center; }
  .day { margin: 2px 0 8px; border-radius: 16px; background: var(--sunk); overflow: clip; scroll-margin: 8px 0 24px; } .dh { display: flex; align-items: center; } .dh h3 { flex: 1; text-align: center; }
</style>
