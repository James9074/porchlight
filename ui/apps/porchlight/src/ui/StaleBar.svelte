<script lang="ts">
  /** Old figures or no connection: as of when, and the one fix. On a desktop it stands in the sidebar, where it moves nothing. */
  import Btn from './Btn.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { layout } from '../lib/layout.svelte';
  import { notice } from '../lib/notice.svelte';
  let { inset = true, side = false }: { inset?: boolean; /** The sidebar's own. */ side?: boolean } = $props();
  const n = $derived(notice.now);
</script>
{#if n && side === layout.desk}<div class="stale" class:inset class:side role="status"><Icon name={n.kind === 'late' || n.kind === 'feeds' ? 'clock' : 'alert'} size={18} /><span class="t-row">{side ? n.short : n.text}</span><Btn kind="quiet" size="s" disabled={n.busy} onclick={n.run}>{n.action}</Btn></div>{/if}
<style>.stale { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; padding: 4px 6px 4px 14px; min-height: 48px; border-radius: var(--r-m); background: var(--warn-tint); color: var(--warn); } .side { margin: 0; padding: 3px 4px 3px 12px; min-height: 44px; } .inset { margin-left: 16px; margin-right: 16px; } .t-row { flex: 1; min-width: 0; line-height: 1.2; }</style>
