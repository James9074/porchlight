<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from '../glyph/Icon.svelte';
  import type { IconName } from '../glyph/icons';
  let { kind = 'quiet', icon, label, children, onclick, disabled = false, size = 'm', expanded, full = false, kbd }: { kind?: 'primary' | 'tonal' | 'quiet' | 'icon' | 'danger'; icon?: IconName; label?: string; children?: Snippet; onclick?: (e: MouseEvent & { currentTarget: HTMLButtonElement }) => void; disabled?: boolean; size?: 'm' | 's'; expanded?: boolean; full?: boolean; kbd?: string } = $props();
</script>
<button class="btn {kind} {size}" class:full aria-label={label} title={kind === 'icon' ? label + (kbd ? ` (${kbd})` : '') : undefined} aria-expanded={expanded} {disabled} {onclick}>
  {#if icon}<Icon name={icon} size={kind === 'icon' ? 22 : 18} />{/if}{#if children}<span class="t">{@render children()}</span>{/if}
</button>
<style>
  .btn { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: 44px; padding: 0 16px; border-radius: var(--r-m); font-weight: 620; font-size: .9375rem; letter-spacing: -.008em; white-space: nowrap; transition: background var(--t1), color var(--t1), scale var(--t2) var(--spring); flex: none; }
  .btn:active:not(:disabled) { scale: .97; }
  .btn:disabled { opacity: .45; cursor: default; }
  .full { width: 100%; }
  .s { min-height: 44px; padding: 0 12px; font-size: .875rem; }
  .primary { background: var(--lamp); color: var(--on-lamp); } .primary:hover:not(:disabled) { background: var(--lamp-press); }
  .tonal { background: var(--press); color: var(--ink); }
  .quiet { color: var(--ink-2); } .danger { color: var(--down); }
  .icon { width: 44px; padding: 0; color: var(--ink-2); border-radius: var(--r-m); }
  @media (hover: hover) { .quiet:hover, .icon:hover, .danger:hover { background: var(--press); color: var(--ink); } .tonal:hover { background: color-mix(in srgb, var(--press) 88%, var(--ink)); } }
  @media (pointer: fine) { .btn { min-height: 38px; } .s { min-height: 34px; padding: 0 11px; } .icon { width: 38px; min-height: 38px; } }
</style>
