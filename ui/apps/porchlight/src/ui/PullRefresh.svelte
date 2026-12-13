<script lang="ts">
  /** Pull to refresh: a pull past 64 px reads everything again (it never asks the banks). The lamp lights as it is pulled. Touch only; Refresh does the same. */
  import { app } from '../lib/app.svelte';
  import { haptic, rubber, Spring1 } from '../lib/motion';
  import Icon from '../glyph/Icon.svelte';
  let { scroller, surface = false }: { scroller: HTMLElement | undefined; surface?: boolean } = $props();
  let p = $state(0); const sp = new Spring1(0, (v) => { p = Math.max(0, v); }); const ARM = 64;
  $effect(() => {
    const el = scroller; if (!el) return; let y0 = 0, x0 = 0, on: boolean | null = null, armed = false;
    const s = (e: TouchEvent) => { on = el.scrollTop <= 0 && !app.refreshing && !(e.target as HTMLElement).closest('[data-no-pull]') ? null : false; y0 = e.touches[0]!.clientY; x0 = e.touches[0]!.clientX; };
    const m = (e: TouchEvent) => { if (on === false) return; const dy = e.touches[0]!.clientY - y0, dx = e.touches[0]!.clientX - x0; if (on === null) { if (Math.hypot(dx, dy) < 8) return; on = dy > Math.abs(dx) && el.scrollTop <= 0; if (!on) return; } if (e.cancelable) e.preventDefault(); sp.jump(dy > 0 ? rubber(dy, 220) : 0); const a = p > ARM; if (a !== armed) { armed = a; if (a) haptic(8); } };
    const u = (e: TouchEvent) => { if (on) { if (armed && e.type !== 'touchcancel') { sp.set(52, 0); void app.refresh().then(() => sp.set(0, 0)); } else sp.set(0, 0); } on = false; armed = false; };
    el.addEventListener('touchstart', s, { passive: true }); el.addEventListener('touchmove', m, { passive: false }); el.addEventListener('touchend', u); el.addEventListener('touchcancel', u);
    return () => { el.removeEventListener('touchstart', s); el.removeEventListener('touchmove', m); el.removeEventListener('touchend', u); el.removeEventListener('touchcancel', u); };
  });
  const k = $derived(Math.min(1, p / ARM));
</script>
{#if p > 0.5}<div class="pr" class:surface style="height:{p}px" aria-hidden="true"><span class:spin={app.refreshing} style="opacity:{k};scale:{.6 + .4 * k};rotate:{app.refreshing ? 0 : (k - 1) * 220}deg;background:{k >= 1 || app.refreshing ? 'var(--lamp)' : 'var(--press)'};color:{k >= 1 || app.refreshing ? 'var(--on-lamp)' : 'var(--ink-2)'}"><Icon name="sync" size={20} w={2.2} /></span></div>{/if}
<style>
  .pr.surface { background: var(--surface); }
  .pr { flex: none; display: grid; place-items: center; overflow: hidden; } span { width: 38px; height: 38px; border-radius: 14px; display: grid; place-items: center; } .spin { animation: s .9s linear infinite; } @keyframes s { to { transform: rotate(360deg); } }
</style>
