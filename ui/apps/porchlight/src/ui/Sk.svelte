<script lang="ts">
  /** Skeleton block. Give it the final size. */
  let { w = '100%', h = 16, r = 8 }: { w?: string | number; h?: number; r?: number } = $props();
</script>
<span class="sk" style="width:{typeof w === 'number' ? w + 'px' : w};height:{h}px;border-radius:{r}px" aria-hidden="true"></span>
<style>
  .sk { display: block; background: var(--press); animation: b 1.4s ease-in-out infinite alternate; max-width: 100%; }
  @keyframes b { to { opacity: .45; } }
</style>
