<script lang="ts">
  /** Swipe actions behind a row. One stop: past 72 px it arms, release runs it. Buttons elsewhere do the same job. */
  import type { Snippet } from 'svelte';
  import { drag, type DragMove } from '../lib/drag';
  import { Spring1, rubber, haptic } from '../lib/motion';
  import { layout } from '../lib/layout.svelte';
  import Glyph from '../glyph/Glyph.svelte';
  import type { GlyphName } from '../glyph/glyphs';
  import type { Family } from '../lib/cats';
  interface Act { label: string; family?: Family; glyph?: GlyphName; run: () => void }
  let { children, left, right, disabled = false }: { children: Snippet; left?: Act; right?: Act; disabled?: boolean } = $props();
  const ARM = 76;
  let x = $state(0), armed = $state(false), el = $state<HTMLElement>();
  const sp = new Spring1(0, (v) => { x = v; });
  function move(d: DragMove) {
    if (disabled && !d.cancel) return;
    if (d.cancel) { armed = false; sp.set(0, 0); return; }
    if (d.first) { sp.stop(); armed = false; }
    let nx = d.dx; if (nx > 0 && !right) nx = rubber(nx, 60); if (nx < 0 && !left) nx = -rubber(-nx, 60);
    const over = Math.abs(nx) - ARM * 1.5; if (over > 0) nx = Math.sign(nx) * (ARM * 1.5 + rubber(over, 160));
    sp.jump(nx);
    const a = Math.abs(nx) > ARM && !!(nx > 0 ? right : left);
    if (a !== armed) { armed = a; haptic(a ? 8 : 3); }
    if (d.last) {
      const act = nx > 0 ? right : left;
      // What opens returns focus to where it came from: the row.
      if (armed && act) el?.querySelector<HTMLElement>('.hit')?.focus({ preventScroll: true });
      if (armed && act) { const w = el?.offsetWidth ?? 360, dir = Math.sign(nx); if (act === right) sp.set(dir * w, d.vx * 1000, () => { act.run(); sp.jump(0); }, { stiffness: 300, damping: 34 }); else { act.run(); sp.set(0, d.vx * 1000); } }
      else sp.set(0, d.vx * 1000);
      armed = false;
    }
  }
  const act = $derived(x > 0 ? right : x < 0 ? left : undefined);
</script>
{#if layout.coarse && (left || right)}
  <div class="wrap" bind:this={el}>
    {#if x !== 0 && act}<div class="under" class:armed class:r={x > 0} style="--c:var(--c-{act.family ?? 'money'});--i:var(--i-{act.family ?? 'money'})" aria-hidden="true"><span>{#if act.glyph}<Glyph name={act.glyph} size={22} />{/if}{act.label}</span></div>{/if}
    <div class="top" style="transform:translateX({x}px)" use:drag={{ onmove: move, filter: () => !disabled }}>{@render children()}</div>
  </div>
{:else}{@render children()}{/if}
<style>
  .wrap { position: relative; overflow: clip; }
  .under { position: absolute; inset: 0; display: flex; align-items: center; justify-content: flex-end; padding: 0 20px; background: var(--press); color: var(--ink-2); font-weight: 640; font-size: .875rem; transition: background var(--t2), color var(--t2); }
  .under.r { justify-content: flex-start; }
  .under span { display: inline-flex; align-items: center; gap: 8px; transition: scale var(--t3) var(--spring); }
  .under.armed { background: color-mix(in srgb, var(--c) 30%, var(--surface)); color: var(--i); } .armed span { scale: 1.06; }
  .top { position: relative; will-change: transform; }
</style>
