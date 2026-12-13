<script lang="ts">
  /** What can be done to an account, as plain rows. */
  import type { IconName } from '../../glyph/icons';
  import Icon from '../../glyph/Icon.svelte';
  export interface Act { icon: IconName; label: string; meta?: string; run: () => void; busy?: boolean; danger?: boolean }
  let { acts }: { acts: readonly Act[] } = $props();
</script>
<div>{#each acts as a, i (i)}<button class:danger={a.danger} disabled={a.busy} onclick={a.run}><span class="ic" class:spin={a.busy}><Icon name={a.icon} size={20} /></span><span class="t-row">{a.label}</span>{#if a.meta}<span class="t-meta num m">{a.meta}</span>{/if}</button>{/each}</div>
<style>
  button { display: flex; align-items: center; gap: 13px; width: 100%; min-height: 54px; padding: 8px 16px; text-align: left; } button + button { border-top: 1px solid var(--line); } .ic { color: var(--ink-2); } .m { margin-left: auto; } .danger { color: var(--down); } .danger .ic { color: inherit; }
  .spin :global(svg) { animation: s 1s linear infinite; } @keyframes s { to { rotate: 360deg; } } button:focus-visible { outline-offset: -3px; border-radius: 16px; } @media (hover: hover) { button:hover:not(:disabled) { background: var(--sunk); } } button:disabled { cursor: default; }
</style>
