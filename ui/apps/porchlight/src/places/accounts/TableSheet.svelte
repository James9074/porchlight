<script lang="ts">
  /** The table twin of a chart. */
  import Sheet from '../../ui/Sheet.svelte';
  let { title, head, rows, onclose, width = 520 }: { title: string; head: readonly string[]; rows: readonly (readonly string[])[]; onclose: () => void; width?: number } = $props();
  let n = $state(60);
</script>
<Sheet {title} {onclose} {width}>
  <table><thead><tr>{#each head as h, k (k)}<th scope="col">{h}</th>{/each}</tr></thead><tbody>{#each rows.slice(0, n) as r, i (i)}<tr>{#each r as c, j (j)}<td class="num">{c}</td>{/each}</tr>{/each}</tbody></table>
  {#if rows.length > n}<button class="more t-row" onclick={() => { n += 200; }}>More</button>{/if}
</Sheet>
<style>
  table { width: 100%; border-collapse: collapse; font-size: .875rem; }
  th { position: sticky; top: -4px; background: var(--surface); font-weight: 600; color: var(--ink-2); text-align: right; padding: 8px 0 8px 10px; } th:first-child, td:first-child { text-align: left; padding-left: 0; }
  td { text-align: right; padding: 8px 0 8px 10px; border-top: 1px solid var(--line); font-weight: 540; }
  .more { display: grid; place-items: center; width: 100%; min-height: 48px; margin-top: 10px; border-radius: var(--r-m); background: var(--press); }
</style>
