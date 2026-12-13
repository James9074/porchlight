<script lang="ts">
  /** Text that may start with ≈: the mark is drawn the one way it is drawn everywhere. */
  let { t }: { t: string } = $props();
</script>
{#if t.startsWith('≈')}<span class="ap" aria-hidden="true">≈</span><span class="sr">about </span>{t.slice(1)}{:else}{t}{/if}
