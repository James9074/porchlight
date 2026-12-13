<script lang="ts">
  import Blocks from '../../ui/Blocks.svelte';
  import type { Sit } from './sitting.svelte';
  let { sit, now = null }: { sit: Sit; now?: string | null } = $props();
</script>
<Blocks blocks={sit.blocks} total={sit.total} cleared={sit.cleared} left={sit.left} {now} />
