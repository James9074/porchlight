<script lang="ts">
  /** Home on a wide screen before data, in its final geometry. */
  import Sk from '../ui/Sk.svelte';
  import { layout } from '../lib/layout.svelte';
  import { wideHero } from './HomeWide.svelte';
  const ultra = $derived(layout.cls === 'ultra');
  const h = $derived(wideHero(layout.h));
</script>
{#snippet col(w: number)}<div class="col"><div class="h"><Sk {w} h={17} /></div><div class="fill"></div></div>{/snippet}
<div class="wide" class:big={layout.w >= 3000} class:ultra role="status" aria-label="Loading">
  <div class="col over">
    <div class="hero"><Sk w={152} h={26} /><div class="f"><Sk w={186} h={42} r={10} /><Sk w={112} h={28} /></div><Sk w={196} h={14} />
      <svg width="100%" height={h} viewBox="0 0 900 240" preserveAspectRatio="none" aria-hidden="true">{#each layout.w >= 3000 ? [0, 310, 620] : [0, 460] as x (x)}<path transform="translate({x} 0) scale({layout.w >= 3000 ? .7 : 1.08} 1)" d="M0 214L46 186 90 170 150 152 210 138 270 110 330 84 384 72V140L330 164 280 172 220 180 160 190 100 196 46 206z" fill="var(--press)" />{/each}</svg>
      <div class="c"><Sk w={240} h={38} r={13} /><Sk w={30} h={30} r={10} /></div></div>
    <div class="two">{@render col(110)}{@render col(60)}</div>
  </div>
  <div class="col"><div class="h"><Sk w={96} h={17} /></div><Sk h={12} r={6} /><div class="card"></div><div class="fill"></div></div>
  {@render col(72)}{#if ultra}{@render col(98)}{/if}
  <div class="col"><div class="h"><Sk w={98} h={17} /></div><div class="worth"></div><div class="h"><Sk w={98} h={17} /></div><div class="fill"></div></div>
</div>
<style>
  .wide { position: absolute; inset: 0; display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(400px, .85fr) minmax(420px, .9fr) calc(var(--insp) - 12px); gap: 24px; padding: 18px 24px 24px 12px; }
  .big { grid-template-columns: minmax(0, 2fr) minmax(470px, .8fr) minmax(500px, .86fr) calc(var(--insp) - 12px); gap: 28px; }
  .ultra { grid-template-columns: minmax(0, 2.1fr) minmax(520px, .78fr) minmax(560px, .82fr) minmax(520px, .74fr) calc(var(--insp) - 12px); gap: 32px; }
  .col { min-height: 0; min-width: 0; display: flex; flex-direction: column; gap: 14px; } .over { padding-left: 2px; } .two .col { gap: 0; } .h { min-height: 40px; display: grid; align-items: center; padding: 0 4px; margin-bottom: -14px; } .two .h { margin: 0; }
  .hero, .fill, .card, .worth { background: var(--surface); border-radius: var(--r-l); } .fill { flex: 1; min-height: 0; } .card { height: 176px; } .worth { height: 335px; } .hero { flex: none; padding: 20px 28px 12px; display: grid; gap: 12px; } .f { display: flex; gap: 44px; align-items: flex-end; } .c { display: flex; justify-content: space-between; } .two { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); gap: 24px; } svg { display: block; }
</style>
