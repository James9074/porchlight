<script lang="ts">
  /** Cash flow: income against spending by month, and where the money of one period came from and went. */
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import StaleBar from '../../ui/StaleBar.svelte';
  import FlowHead from '../spending/FlowHead.svelte';
  import FlowCard from '../spending/FlowCard.svelte';
  import { layout } from '../../lib/layout.svelte';
  let { arg }: { arg: string | null } = $props();
  void (() => arg);
  const bar = $derived(layout.short ? 170 : layout.desk ? Math.max(104, Math.min(200, Math.round(layout.h * .13))) : layout.tall ? 150 : 210);
</script>
<Page id="cashflow" title="Cash flow"><Gate cols={1}><div class="cf">
  {#if !layout.wide && !layout.fold}<StaleBar inset={false} />{/if}
  <div class="card"><FlowHead height={bar} /></div>
  <div class="card"><FlowCard height={Math.max(layout.desk ? 560 : 440, layout.h - bar - (layout.desk ? 278 : 340))} /></div>
</div></Gate></Page>
<style>.cf { display: grid; gap: 14px; } .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; min-width: 0; }</style>
