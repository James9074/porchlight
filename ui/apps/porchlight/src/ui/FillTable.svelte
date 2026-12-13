<script lang="ts">
  /** What a chart is made of, under it, when a tall column has room the chart should not take. */
  let { head, rows, height, label }: { head: readonly string[]; rows: readonly (readonly string[])[]; height: number; label: string } = $props();
</script>
<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div class="ft scroll" style="height:{height}px" role="region" aria-label={label} tabindex="0"><table><thead><tr>{#each head as h, n (n)}<th scope="col">{h}</th>{/each}</tr></thead><tbody>{#each rows as r, n (n)}<tr>{#each r as c, i (i)}<td class="num">{c}</td>{/each}</tr>{/each}</tbody></table></div>
<style>
  .ft { padding: 0 var(--px, 16px); border-top: 1px solid var(--line); scrollbar-width: none; } .ft:focus-visible { outline-offset: -3px; } table { width: 100%; border-collapse: collapse; font-size: .875rem; } th { position: sticky; top: 0; background: var(--cs, var(--surface)); z-index: 1; } th, td { text-align: right; height: 38px; font-weight: 540; } th { color: var(--ink-2); font-weight: 600; font-size: .8125rem; } th:first-child, td:first-child { text-align: left; } tbody tr + tr td { border-top: 1px solid var(--line); } td:first-child { color: var(--ink-2); }
</style>
