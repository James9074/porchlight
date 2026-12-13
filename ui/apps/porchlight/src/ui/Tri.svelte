<script lang="ts">
  /** The one triangle: up or down, with a sign beside it. */
  let { up = true, w = 8 }: { up?: boolean; w?: number } = $props();
</script>
<svg class="tri" width={w} height={w * .9} viewBox="0 0 10 9" aria-hidden="true"><path d={up ? 'M5 .8l4 6.6a.8.8 0 0 1-.7 1.2H1.7A.8.8 0 0 1 1 7.4z' : 'M5 8.2L1 1.6A.8.8 0 0 1 1.7.4h6.6a.8.8 0 0 1 .7 1.2z'} fill="currentColor" /></svg>
