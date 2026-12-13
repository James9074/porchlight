<script lang="ts">
  /** Loading with the final geometry: the same columns, the same cards. */
  import Sk from './Sk.svelte';
  import { layout } from '../lib/layout.svelte';
  let { kind, chartH = 200, bare = false, cols }: { /** How many columns the page will have, when it is not the usual. */ cols?: number; kind: 'place' | 'page'; chartH?: number; /** Lists only, no chart. */ bare?: boolean } = $props();
  let W = $state(0);
  function width(n: HTMLElement) { W = n.clientWidth; const ro = new ResizeObserver(() => { W = n.clientWidth; }); ro.observe(n); return { destroy: () => ro.disconnect() }; }
  const wide = $derived(kind === 'place' && layout.wide);
  const n = $derived(kind === 'place' ? (wide ? (W >= 4000 ? 5 : W >= 2700 ? 4 : W >= 1900 ? 3 : 2) : 1) : Math.min(cols ?? 3, W >= 1500 ? 3 : W >= 860 ? 2 : 1));
  const tpl = $derived(kind === 'place' ? ['1fr', '1.35fr 1fr', '1.35fr .85fr 1fr', '1.5fr .86fr 1fr .78fr', '1.7fr .8fr .8fr 1.15fr .8fr'][n - 1]! : ['1fr', '1.3fr 1fr', '1.35fr 1fr 1fr'][n - 1]!);
  const tall = $derived(wide || layout.h > 1200 ? 420 : chartH);
</script>
<div class="k {kind}" class:flush={kind === 'place' && !layout.desk} class:wide use:width style="grid-template-columns:{tpl}" role="status" aria-label="Loading">
  {#each { length: n } as _, c (c)}
    <div class="c">
      {#if c === 0 && !bare}<div class="h"><Sk w="min(100%, 340px)" h={46} r={13} /><Sk w={236} h={40} r={12} /><Sk w={170} h={16} /><Sk w="100%" h={tall} r={14} /><Sk w="min(76%, 320px)" h={46} r={13} /></div>{/if}
      {#each { length: c === 0 && !bare ? 1 : layout.h > 1200 ? 3 : 2 } as _, g (g)}<div class="t"><Sk w={96} h={18} /></div><div class="card">{#each { length: 4 } as _, i (i)}<div class="r"><Sk w={40} h={40} r={14} /><Sk w="42%" h={16} /><span class="e"><Sk w={88} h={16} /></span></div>{/each}</div>{/each}
    </div>
  {/each}
</div>
<style>
  .k { display: grid; gap: 24px; align-items: start; min-width: 0; } .wide { position: absolute; inset: 0; padding: 18px 24px 0 12px; align-content: start; } .c { display: grid; gap: 8px; grid-template-columns: minmax(0, 1fr); min-width: 0; }
  .h { display: grid; gap: 14px; padding: 14px 18px 16px; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .flush .h { border-radius: 0 0 24px 24px; padding: 4px 16px 14px; } .flush .t, .flush .card { margin-left: 16px; margin-right: 16px; }
  .t { min-height: 40px; display: flex; align-items: center; padding: 0 4px; } .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .r { display: flex; gap: 12px; align-items: center; min-height: 62px; padding: 11px 16px; } .e { margin-left: auto; }
</style>
