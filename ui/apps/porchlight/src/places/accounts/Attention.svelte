<script lang="ts">
  /** Feeds that need a look, with the one thing that helps. The rest is one press away. */
  import { freshness } from '@fm/data';
  import Icon from '../../glyph/Icon.svelte';
  import StaleBar from '../../ui/StaleBar.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { fmtDate, count } from '../../lib/fmt';
  const f = $derived(freshness(app.s));
  const top = $derived(f.attention[0]);
</script>
<StaleBar inset={false} />
{#if top}<a class="at" href={nav.href('health')}><Icon name="alert" size={20} /><span class="tx"><span class="t-row">{top.label}</span><span class="t-meta">{top.lastData ? fmtDate(top.lastData) : 'No date'}</span></span>{#if f.attention.length > 1}<span class="t-meta num n">{count(f.attention.length - 1)} more</span>{/if}<Icon name="chevR" size={17} w={2.2} /></a>{/if}
<style>
  .at { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 8px 12px 8px 16px; border-radius: var(--r-l); background: var(--warn-tint); color: var(--warn); } .tx { display: grid; flex: 1; min-width: 0; } .tx .t-row { color: var(--ink); } .t-meta { color: var(--warn); } .n { font-weight: 620; }
</style>
