<script lang="ts">
  /** The month: last and running as title tabs; the active one opens the list of months. */
  import Icon from '../glyph/Icon.svelte';
  import { app } from '../lib/app.svelte';
  import { month } from '../lib/month.svelte';
  import { monthName, fmtDate } from '../lib/fmt';
  let { compact = false }: { compact?: boolean } = $props();
  const tabs = $derived.by(() => { const all = month.all, m = month.value; if (m === month.running || m === month.last) return [month.last, month.running].filter((x) => all.includes(x)); return [m]; });
</script>
<div class="tabs" class:compact role="group" aria-label="Month">
  {#each tabs as t (t)}
    {@const on = t === month.value}
    <button class="tab" class:on aria-pressed={on} aria-haspopup={on ? 'dialog' : undefined} aria-label={on ? `${monthName(t, app.today)}, choose month` : monthName(t, app.today)} onclick={() => { if (on) month.picking = true; else month.value = t; }}><span class="full">{monthName(t, app.today)}</span><span class="brief" aria-hidden="true">{fmtDate(t + '-01', t.slice(0, 4) === app.today.slice(0, 4) ? 'm' : 'my')}</span>{#if on}<Icon name="chevD" size={18} w={2.4} />{/if}</button>
  {/each}
</div>
<style>
  :global([data-big]) .compact .full { display: none; } :global([data-big]) .compact .brief { display: inline; }
  .tabs { display: flex; align-items: center; gap: 14px; min-width: 0; } .compact { gap: 14px; }
  .tab { display: inline-flex; align-items: center; gap: 2px; min-height: 44px; min-width: 44px; font-size: 1.5rem; font-weight: 680; letter-spacing: -.022em; color: var(--ink-3); transition: color var(--t2); border-radius: 10px; white-space: nowrap; } .tab.on { color: var(--ink); } .tab :global(svg) { color: var(--ink-3); margin-top: 2px; }
  .brief { display: none; } .compact .tab { font-size: 1.25rem; }
  @container head (max-width: 252px) { .compact .tab { font-size: 1.125rem; } .compact { gap: 6px; } }
  @container head (max-width: 226px) { .full { display: none; } .brief { display: inline; } .compact .tab { font-size: 1.25rem; } .compact { gap: 12px; } }
  @media (hover: hover) { .tab:hover { color: var(--ink); } }
</style>
