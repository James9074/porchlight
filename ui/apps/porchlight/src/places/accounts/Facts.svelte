<script lang="ts">
  /** Label and figure pairs. A pair with a measure opens. */
  import Est from '../../ui/Est.svelte';
  import Money from '../../ui/Money.svelte';
  export interface Fact { label: string; text?: string; v?: number | null; m?: string; cents?: boolean; warn?: boolean; href?: string; /** A quiet second line. */ note?: string; est?: boolean }
  let { facts }: { facts: readonly Fact[] } = $props();
</script>
<dl>{#each facts as f, i (i)}<div><dt>{f.label}</dt><dd class:warn={f.warn}>{#if f.href}<a href={f.href}>{f.text}</a>{:else if f.text !== undefined}<span class="num"><Est t={f.text} /></span>{:else}<Money v={f.v} m={f.m} estimate={f.est} label={f.label} />{/if}{#if f.note}<span class="t-meta nt">{f.note}</span>{/if}</dd></div>{/each}</dl>
<style>dl { padding: 4px 16px; } dl div { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 2px 14px; min-height: 48px; } dl div + div { border-top: 1px solid var(--line); } dd .nt { display: block; } dt { color: var(--ink-2); font-weight: 520; font-size: .9375rem; } dd { margin: 0 0 0 auto; font-weight: 620; font-size: .9375rem; text-align: right; } .warn { color: var(--warn); } a { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; min-height: 44px; display: inline-flex; align-items: center; } dd :global(.num) { white-space: normal; }</style>
