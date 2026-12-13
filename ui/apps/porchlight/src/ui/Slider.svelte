<script lang="ts">
  import { size } from '@fm/kit';
  /** A native range with a drawn track. `home` is the real value: the fill runs from it and a notch marks it. Named values are marked on the track and can be pressed. Esc takes a moved slider home before it goes anywhere else. */
  interface Tick { at: number; label: string; name?: string; run?: () => void }
  let { pos, onpos, home = null, ticks = [], ends, label, text, step = .0025, big = .05, onhome }: { /** 0..1 */ pos: number; onpos: (p: number) => void; home?: number | null; ticks?: readonly Tick[]; /** What the two ends are. */ ends?: readonly [string, string]; label: string; text: string; step?: number; big?: number; onhome?: () => void } = $props();
  const a = $derived(Math.min(pos, home ?? 0)), b = $derived(Math.max(pos, home ?? 0));
  const moved = $derived(home !== null && Math.abs(pos - home) > .002);
  let W = $state(340);
  /** Labels that would touch the one before, or an end, are left off. */
  const shown = $derived.by(() => { const o: Tick[] = [], px = (v: number) => v * (W - 30); for (const t of ticks) { const q = o[o.length - 1]; if (q && px(t.at) - px(q.at) < 32) continue; if (ends && (px(t.at) < 30 || px(1) - px(t.at) < 34)) continue; o.push(t); } return o; });
  /**
   * A finger that lands here is usually scrolling the page. Nothing moves until it goes sideways, unless it took the handle;
   * a tap on the track counts when it lifts; a scroll the browser takes over puts the value back.
   */
  let el = $state<HTMLInputElement>(), touch: { x: number; y: number; pos: number; go: boolean; tap: number | null } | null = null;
  function down(e: PointerEvent) { if (e.pointerType === 'mouse' || !el) { touch = null; return; } const r = el.getBoundingClientRect(), hx = r.left + 15 + pos * (r.width - 30); touch = { x: e.clientX, y: e.clientY, pos, go: Math.abs(e.clientX - hx) < 24, tap: null }; }
  function shift(e: PointerEvent) { if (!touch || touch.go) return; const dx = Math.abs(e.clientX - touch.x), dy = Math.abs(e.clientY - touch.y); if (dx > 8 && dx > dy) { touch.go = true; if (touch.tap !== null) onpos(touch.tap); } }
  function input(v: number) { if (touch && !touch.go) { touch.tap = v; if (el) el.value = String(touch.pos); return; } onpos(v); }
  function up(e: PointerEvent) { const t = touch; touch = null; if (t && !t.go && t.tap !== null && Math.hypot(e.clientX - t.x, e.clientY - t.y) < 6) onpos(t.tap); }
  function taken() { const t = touch; touch = null; if (t) { onpos(t.pos); if (el) el.value = String(t.pos); } }
  function key(e: KeyboardEvent) {
    if (e.key === 'Escape' && moved && onhome) { e.preventDefault(); e.stopPropagation(); onhome(); return; }
    if (e.key !== 'PageUp' && e.key !== 'PageDown') return; e.preventDefault(); onpos(Math.max(0, Math.min(1, pos + (e.key === 'PageUp' ? big : -big))));
  }
</script>
<div class="sl" class:moved data-no-pull data-no-sheet use:size={(w) => { W = w; }}>
  <span class="tr" aria-hidden="true"><span class="fl" style="left:{a * 100}%;width:{(b - a) * 100}%"></span>{#each ticks as t, i (i)}<span class="nt" style="left:{t.at * 100}%"></span>{/each}{#if home !== null}<span class="hm" style="left:{home * 100}%"></span>{/if}</span>
  <input type="range" min="0" max="1" {step} value={pos} aria-label={label} aria-valuetext={text} bind:this={el} oninput={(e) => input(Number(e.currentTarget.value))} onpointerdown={down} onpointermove={shift} onpointerup={up} onpointercancel={taken} onkeydown={key} />
  {#if shown.length || ends}<span class="tk">{#if ends}<span class="e0" aria-hidden="true">{ends[0]}</span><span class="e1" aria-hidden="true">{ends[1]}</span>{/if}{#each shown as t, i (i)}{#if t.run}<button style="left:{t.at * 100}%" aria-label={t.name ? `${t.name}, ${t.label}` : t.label} title={t.name} onclick={t.run}>{t.label}</button>{:else}<span class="tl" aria-hidden="true" style="left:{t.at * 100}%">{t.label}</span>{/if}{/each}</span>{/if}
</div>
<style>
  .sl { position: relative; --th: 30px; } .tr { position: absolute; left: calc(var(--th) / 2); right: calc(var(--th) / 2); top: 22px; height: 8px; translate: 0 -50%; border-radius: 8px; background: var(--press); pointer-events: none; }
  .fl { position: absolute; top: 0; bottom: 0; border-radius: 8px; background: var(--lamp); } .nt { position: absolute; top: 14px; height: 7px; width: 1.5px; margin-left: -.75px; background: var(--band-2); } .hm { position: absolute; top: -5px; bottom: -5px; width: 3px; margin-left: -1.5px; border-radius: 3px; background: var(--ink); box-shadow: 0 0 0 2px var(--cs, var(--surface)); }
  input { appearance: none; -webkit-appearance: none; display: block; position: relative; width: 100%; height: 44px; margin: 0; background: none; cursor: pointer; touch-action: pan-y; z-index: 1; }
  input::-webkit-slider-runnable-track { height: 44px; background: none; } input::-moz-range-track { height: 44px; background: none; }
  input::-webkit-slider-thumb { -webkit-appearance: none; width: var(--th); height: var(--th); margin-top: 7px; border-radius: 11px; background: var(--lamp); border: 4px solid var(--thumb-s, #fff); box-shadow: 0 1px 5px rgb(31 23 38 / .34); }
  input::-moz-range-thumb { width: 22px; height: 22px; border-radius: 11px; background: var(--lamp); border: 4px solid #fff; box-shadow: 0 1px 5px rgb(31 23 38 / .34); }
  input:focus-visible { outline: none; } input:focus-visible::-webkit-slider-thumb { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
  .tk { position: absolute; left: calc(var(--th) / 2); right: calc(var(--th) / 2); top: 34px; height: 40px; } .sl:has(.tk) { padding-bottom: 26px; }
  .tk > * { position: absolute; top: 0; min-height: 40px; padding: 14px 0 0; font-size: .75rem; font-weight: 600; line-height: 1.2; color: var(--ink-3); font-feature-settings: 'tnum'; white-space: nowrap; } .tl { translate: -50% 0; } .e0 { left: -15px; } .e1 { right: -15px; }
  @media (pointer: coarse) { button { min-width: 44px !important; min-height: 44px !important; } }
  button { display: grid; align-content: start; justify-content: center; translate: -50% 0; min-width: 40px; text-align: center; border-radius: 8px; color: var(--ink-2); z-index: 2; } @media (hover: hover) { button:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; } }
</style>
