<script lang="ts">
  /** The list row every list is built from: lead · title/sub · figure/sub. A button when `onclick`, a link when `href`. */
  import type { Snippet } from 'svelte';
  let { lead, title, sub, figure, figureSub, onclick, href, selected = false, divider = true, tall = false }: { lead?: Snippet; title: Snippet; sub?: Snippet; figure?: Snippet; figureSub?: Snippet; onclick?: () => void; href?: string; selected?: boolean; /** Not used: a row is named by what it shows. */ label?: string; divider?: boolean; tall?: boolean } = $props();
</script>
{#snippet inner()}
  {#if lead}<span class="lead">{@render lead()}</span>{/if}
  <span class="mid"><span class="t-row title">{@render title()}</span>{#if sub}<span class="t-meta sub">{@render sub()}</span>{/if}</span>
  {#if figure}<span class="fig"><span class="t-row num">{@render figure()}</span>{#if figureSub}<span class="t-meta num">{@render figureSub()}</span>{/if}</span>{/if}
{/snippet}
{#if href}<a class="row" class:sel={selected} class:divider class:tall {href} aria-current={selected || undefined}>{@render inner()}</a>
{:else if onclick}<button class="row" class:sel={selected} class:divider class:tall {onclick} aria-current={selected || undefined}>{@render inner()}</button>
{:else}<div class="row" class:divider class:tall>{@render inner()}</div>{/if}
<style>
  .row { position: relative; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; row-gap: 2px; width: 100%; min-height: 60px; padding: 9px 16px; text-align: left; }
  .tall { min-height: 66px; }
  .lead { flex: none; }
  .mid { flex: 1 1 7rem; min-width: 0; display: grid; gap: 1px; }
  .title { overflow-wrap: anywhere; }
  .sub { display: flex; align-items: center; flex-wrap: wrap; } .sub:has(> :global(i)) { clip-path: inset(-8px -4px -8px 15px); margin-left: -15px; } /* A dot belongs to the part after it, so it never hangs at the end of a line and is clipped at the start of one. */
  .sub:has(> :global(i)) > :global(*) { position: relative; padding-left: 15px; } .sub > :global(i) { display: none; } .sub > :global(i + *)::before { content: ''; position: absolute; left: 6px; top: 50%; width: 3px; height: 3px; margin-top: -1.5px; border-radius: 3px; background: var(--ink-3); }
  .fig { flex: none; margin-left: auto; display: grid; gap: 1px; text-align: right; justify-items: end; }
  .divider + :global(.divider)::before { content: ''; position: absolute; top: 0; right: 16px; left: 68px; height: 1px; background: var(--line); }
  .sel { background: var(--lamp-tint); }
  .sel::before, .sel + :global(.divider)::before { opacity: 0; }
  @media (hover: hover) { a.row:hover, button.row:hover { background: var(--sunk); } .row.sel:hover { background: var(--lamp-tint); } }
  a.row:active, button.row:active { background: var(--press); }
  .row:focus-visible { outline-offset: -3px; border-radius: 16px; }
</style>
