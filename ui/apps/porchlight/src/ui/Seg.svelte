<script lang="ts" generics="T extends string">
  /** Segmented control with a sliding thumb. Arrow keys move; a tablist when it switches panels, radios otherwise. */
  let { value, options, onchange, label, size = 'm', fill = false }: { value: T; options: readonly { value: T; label: string; sr?: string }[]; onchange: (v: T) => void; label: string; size?: 'm' | 's'; fill?: boolean } = $props();
  let el = $state<HTMLElement>(); let box = $state({ x: 0, w: 0 }); let ready = $state(false);
  function place() { const b = el?.querySelector<HTMLElement>('[aria-checked="true"]'); if (b) box = { x: b.offsetLeft, w: b.offsetWidth }; }
  $effect(() => { void value; void options; place(); });
  $effect(() => { if (!el) return; const ro = new ResizeObserver(place); ro.observe(el); requestAnimationFrame(() => { ready = true; }); return () => ro.disconnect(); });
  function key(e: KeyboardEvent) {
    const d = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0; if (!d) return;
    e.preventDefault(); const i = options.findIndex((o) => o.value === value), n = options[(i + d + options.length) % options.length]!; onchange(n.value);
    requestAnimationFrame(() => el?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus());
  }
</script>
<div class="seg {size}" class:fill role="radiogroup" aria-label={label} bind:this={el} onkeydown={key} tabindex="-1">
  <span class="thumb" class:ready style="width:{box.w}px;translate:{box.x}px 0" aria-hidden="true"></span>
  {#each options as o (o.value)}<button role="radio" aria-checked={o.value === value} aria-label={o.sr} tabindex={o.value === value ? 0 : -1} onclick={() => onchange(o.value)}>{o.label}</button>{/each}
</div>
<style>
  :global([data-big]) .seg button { white-space: normal; padding: 6px 2px; line-height: 1.15; min-width: 0; font-size: .75rem; letter-spacing: -.035em; }
  .seg { position: relative; display: inline-flex; background: var(--press); border-radius: 14px; padding: 2px; isolation: isolate; }
  .fill { display: flex; } .fill button { flex: 1; }
  .thumb { position: absolute; z-index: -1; top: 2px; bottom: 2px; left: 0; background: var(--thumb); border-radius: var(--r-s); box-shadow: 0 1px 2px rgb(31 23 38 / .12); }
  .thumb.ready { transition: translate var(--t3) var(--spring), width var(--t3) var(--spring); }
  button { min-height: 44px; padding: 0 14px; border-radius: var(--r-s); font-weight: 600; font-size: .875rem; letter-spacing: -.008em; color: var(--ink-2); text-align: center; white-space: nowrap; transition: color var(--t1); min-width: 44px; }
  button[aria-checked="true"] { color: var(--ink); }
  @media (pointer: fine) { .seg { padding: 3px; border-radius: 13px; } .thumb { top: 3px; bottom: 3px; } button { min-height: 32px; padding: 0 12px; } .s button { min-height: 28px; padding: 0 10px; font-size: .8125rem; } }
</style>
