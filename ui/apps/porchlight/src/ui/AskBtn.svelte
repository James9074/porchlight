<script lang="ts">
  /** A button for something Undo cannot put back exactly: the first press says what is lost, the second does it. Without a note it just does it. */
  import { onDestroy, type ComponentProps } from 'svelte';
  import Btn from './Btn.svelte';
  let { note, label, again, icon, size, onrun }: { note: string | null; label: string; again: string; icon?: ComponentProps<typeof Btn>['icon']; size?: 's'; onrun: () => void } = $props();
  let armed = $state(false), t = 0;
  function arm(v: boolean) { clearTimeout(t); armed = v; if (v) t = window.setTimeout(() => { armed = false; }, 8000); }
  onDestroy(() => clearTimeout(t));
  function press() { if (note && !armed) { arm(true); return; } arm(false); onrun(); }
</script>
{#if armed && note}<span class="why t-meta" role="status">{note}</span>{/if}<Btn kind="danger" {size} {icon} onclick={press}>{armed ? again : label}</Btn>
<style>
  .why { flex: 1 1 100%; order: 9; text-align: right; }
</style>
