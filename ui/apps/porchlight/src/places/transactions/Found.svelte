<script lang="ts">
  /** What the typed search understood, and what the filtered rows add up to. */
  import Chip from '../../ui/Chip.svelte';
  import { app } from '../../lib/app.svelte';
  import { money, count } from '../../lib/fmt';
  import { tx } from './store.svelte';
  const t = $derived(tx.total);
</script>
{#if tx.filtered && app.status === 'ready'}
  <div class="found">
    {#if tx.chips.length}<div class="understood">{#each tx.chips as c, i (c.text + c.label + i)}{@const l = (c.negated ? 'not ' : '') + c.label}<span class:unknown={c.unknown}><Chip remove onclick={() => tx.dropChip(c)} label="{c.label}. Remove">{l[0]?.toUpperCase() + l.slice(1) + (c.unknown ? '?' : '')}</Chip></span>{/each}</div>{/if}
    <dl aria-live="polite"><div><dt>Found</dt><dd class="num">{count(t.count)}</dd></div>{#if t.out || !t.in}<div><dt>Spent</dt><dd class="num">{money(t.out, { cents: 'auto' })}</dd></div>{/if}{#if t.in}<div><dt>In</dt><dd class="num">{money(t.in, { cents: 'auto' })}</dd></div>{/if}{#if t.in && t.out}<div><dt>Net</dt><dd class="num">{money(t.net, { sign: 'always' })}</dd></div>{/if}</dl>
  </div>
{/if}
<style>
  .found { display: grid; gap: 8px; } .understood { display: flex; flex-wrap: wrap; gap: 8px; } .unknown { opacity: .6; }
  dl { display: flex; flex-wrap: wrap; gap: 4px 22px; padding: 2px 4px; } dl div { display: grid; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: 1.125rem; font-weight: 650; letter-spacing: -.015em; min-width: 3ch; }
</style>
