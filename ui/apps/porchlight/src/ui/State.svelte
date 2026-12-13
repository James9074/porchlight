<script lang="ts">
  /** Empty and error states: one drawn mark, one short line, the one action that fixes it. */
  import Icon from '../glyph/Icon.svelte';
  import Btn from './Btn.svelte';
  import type { IconName } from '../glyph/icons';
  let { icon, title, meta, action, onclick, compact = false, busy = false }: { icon: IconName; title: string; /** What exactly, in small. */ meta?: string; action?: string; onclick?: () => void; compact?: boolean; busy?: boolean } = $props();
</script>
<div class="state" class:compact><span class="mk"><Icon name={icon} size={compact ? 24 : 30} /></span><p class="t-row">{title}</p>{#if meta}<p class="t-meta">{meta}</p>{/if}{#if action}<Btn kind={compact ? 'tonal' : 'primary'} disabled={busy} {onclick}>{action}</Btn>{/if}</div>
<style>
  .state { display: grid; justify-items: center; align-content: center; gap: 14px; padding: 40px 20px; text-align: center; min-height: min(calc(60 * var(--vh)), 520px); flex: 1; }
  .compact { min-height: 0; padding: 24px 16px; gap: 10px; }
  .mk { width: 72px; height: 72px; border-radius: 24px; display: grid; place-items: center; background: var(--press); color: var(--ink-2); } .compact .mk { width: 52px; height: 52px; border-radius: 18px; }
  p { max-width: 32ch; overflow-wrap: anywhere; } p + .t-meta { margin-top: -8px; }
</style>
