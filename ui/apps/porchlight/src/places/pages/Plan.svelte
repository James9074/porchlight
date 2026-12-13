<script lang="ts">
  /** Runway, projection, idle cash, the usual month. */
  import type { Snippet } from 'svelte';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import Cols from '../accounts/Cols.svelte';
  import Runway from '../plan/Runway.svelte';
  import Projection from '../plan/Projection.svelte';
  import Cash from '../plan/Cash.svelte';
  import Drift from '../plan/Drift.svelte';
  import '../accounts/measures';
  import { burnKey } from '@fm/data';
  import Sk from '../../ui/Sk.svelte';
  import State from '../../ui/State.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { layout } from '../../lib/layout.svelte';
  let { arg }: { arg: string | null } = $props(); void (() => arg);
  let bodyW = $state(0), extra = $state<number[]>([]);
  const three = $derived(bodyW >= 1500);
  const px = $derived(bodyW > 860 ? 20 : 16);
  const plan = (w: number): { cols: Snippet[][]; widths?: string; flex?: number[] } => (w >= 1500 && !layout.wide ? { cols: [[run, drift], [proj], [cash]], widths: 'minmax(0,1fr) minmax(0,1.1fr) minmax(0,.95fr)', flex: [1] } : w >= 1500 ? { cols: [[run], [proj], [cash, drift]], widths: 'minmax(0,1fr) minmax(0,1.25fr) minmax(0,.95fr)', flex: [0, 1] } : w >= 860 ? { cols: [[run, proj], [cash, drift]], widths: 'minmax(0,1.3fr) minmax(0,1fr)' } : { cols: [[run, proj, cash, drift]] });
</script>
{#snippet run()}<section class="card" aria-label="Runway">{#if app.got(burnKey(6))}<Runway height={layout.short ? 150 : three ? 260 + (extra[0] ?? 0) : 200} bleed={px} />{:else if app.waiting(burnKey(6))}<div class="ws" role="status" aria-label="Loading"><Sk w="52%" h={40} r={10} /><Sk h={44} r={12} /><Sk h={layout.short ? 150 : 220} r={14} /><Sk h={44} r={12} /></div>{:else}<State compact icon="clock" title="Could not load" action="Try again" busy={app.refreshing} onclick={app.refresh} />{/if}</section>{/snippet}
{#snippet proj()}<Section title="Projection"><Projection height={layout.short ? 190 : three ? 260 + (extra[1] ?? 0) : 260} bleed={px} /></Section>{/snippet}
{#snippet cash()}<Section title="Cash"><Cash /></Section>{/snippet}
{#snippet drift()}<Section title="Monthly net" meta="12-month average"><Drift /></Section>{/snippet}
<Page id="plan" title="Plan"><Gate><div bind:clientWidth={bodyW}><Cols {plan} bind:extra /></div></Gate></Page>
<style>
  .ws { display: grid; gap: 18px; padding: 18px 16px; }.card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; }</style>
