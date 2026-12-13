<script lang="ts">
  /** Home before data, in its final geometry. part: the month, or the side (review, coming). */
  import Sk from '../ui/Sk.svelte';
  import { layout } from '../lib/layout.svelte';
  let { heroH = 248, part = 'main', lean = false }: { heroH?: number; part?: 'main' | 'side'; lean?: boolean } = $props();
  const px = $derived(layout.desk ? 24 : 18);
</script>
{#if part === 'main'}
  <div class="sk hero {layout.cls}" role="status" aria-label="Loading" style="--px:{px}px">
    {#if layout.desk}<div class="t"><Sk w={152} h={26} /></div>{/if}
    <div class="f"><div><Sk w={42} h={13} /><Sk w={172} h={40} r={10} /></div><div class="r"><Sk w={74} h={13} /><Sk w={108} h={26} /></div></div>
    <div class="l"><Sk w={196} h={14} /></div>
    <svg width="100%" height={heroH} viewBox="0 0 400 240" preserveAspectRatio="none" aria-hidden="true"><path d="M16 214L60 186 100 170 160 152 220 138 280 110 330 84 384 72V140L330 164 280 172 220 180 160 190 100 196 60 206 16 214z" fill="var(--press)" /></svg>
    {#if !lean}<div class="c"><Sk h={46} w={266} r={13} /><Sk h={30} w={30} r={10} /></div>{/if}
  </div>
  {#if !layout.phone && !layout.tall}<div class="two" class:desk={layout.desk}><div><Sk w={110} h={17} /><Sk h={380} r={20} /></div>{#if layout.desk}<div><Sk w={84} h={17} /><Sk h={380} r={20} /></div>{/if}</div>{/if}
{:else}
  <div class="side {layout.cls}" aria-hidden="true"><div class="h"><Sk w={96} h={17} /><Sk w={92} h={14} /></div><Sk h={176} r={20} /><div class="h"><Sk w={104} h={17} /></div><Sk h={360} r={20} /></div>
{/if}
<style>
  .hero { order: 1; flex: none; padding-bottom: 12px; } .hero.phone, .hero.split, .hero.tall { background: var(--surface); border-radius: 0 0 24px 24px; } .hero.desk, .hero.wide, .hero.ultra { background: var(--surface); border-radius: var(--r-l); padding-top: 10px; margin-bottom: 14px; }
  .t { min-height: 44px; display: grid; align-items: center; padding: 0 var(--px); } .f { display: flex; justify-content: space-between; align-items: flex-end; padding: 8px var(--px) 4px; } .f > div { display: grid; gap: 7px; } .r { justify-items: end; } .l { padding: 8px var(--px); } .c { display: flex; justify-content: space-between; align-items: center; padding: 8px var(--px) 0; } svg { display: block; }
  .two { padding: 14px 0 0 14px; display: grid; gap: 20px; } .two.desk { grid-template-columns: 1fr 1fr; padding: 8px 0 0; } .two > div { display: grid; gap: 14px; }
  .side.tall { grid-template-columns: 1fr 1fr; grid-auto-flow: column; grid-template-rows: auto auto; gap: 12px 24px; }
  .side { order: 2; display: grid; gap: 12px; padding: 14px 16px 0; align-content: start; } .side.split { padding: 12px 16px 0 4px; } .side.desk, .side.wide, .side.ultra { padding: 10px 0 0; } .h { display: flex; justify-content: space-between; padding: 8px 4px; }
</style>
