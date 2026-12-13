<script lang="ts">
  /** The kinds of row as a list, each with how many there are under the other filters' dates. */
  import { spending, type SpendRange } from '@fm/data';
  import { app } from '../../lib/app.svelte';
  import { count } from '../../lib/fmt';
  import { tx, KINDS, kindTest } from './store.svelte';
  const base = $derived.by(() => { const sp = spending(app.s), s = tx.range ? sp.range(tx.range as SpendRange) : null; return s ? sp.raw.filter((r) => r.date >= s.start && r.date <= s.end) : sp.raw; });
  const n = $derived(new Map(KINDS.map((k) => [k.value, base.filter((r) => (k.value === 'duplicate' || !r.duplicate) && kindTest(k.value)(r)).length])));
</script>
<div class="ks" role="radiogroup" aria-label="Type">{#each KINDS as k (k.value)}{#if n.get(k.value)}<button role="radio" aria-checked={tx.kind === k.value} onclick={() => { tx.kind = k.value; }}><span class="t-row">{k.label}</span><span class="t-meta num">{count(n.get(k.value) ?? 0)}</span></button>{/if}{/each}</div>
<style>.ks { padding: 8px; display: grid; } button { display: flex; justify-content: space-between; align-items: center; min-height: 42px; padding: 0 12px; border-radius: 11px; text-align: left; } button[aria-checked='true'] { background: var(--lamp-tint); } @media (hover: hover) { button:hover:not([aria-checked='true']) { background: var(--sunk); } }</style>
