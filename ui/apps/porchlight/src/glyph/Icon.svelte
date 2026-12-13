<script lang="ts">
  import { icon, type IconName } from './icons';
  let { name, size = 22, on = false, w = 1.9 }: { name: IconName; size?: number; on?: boolean; w?: number } = $props();
  const g = $derived(icon(name));
  const solid = $derived(on && g.on ? g.on : null);
</script>
<svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
  {#if solid}<path d={solid.s} fill="currentColor" fill-rule="evenodd" />
  {:else}
    {#if g.s}<path d={g.s} fill="currentColor" />{/if}
    {#if g.d}<path d={g.d} fill="none" stroke="currentColor" stroke-width={w} stroke-linecap="round" stroke-linejoin="round" />{/if}
    {#if g.p}<path d={g.p} fill="none" stroke="currentColor" stroke-width={w + .5} stroke-linecap="round" />{/if}
  {/if}
</svg>
