<script lang="ts">
  import Sk from '../../ui/Sk.svelte';
  import { layout } from '../../lib/layout.svelte';
  let { part = 'list', dock = false }: { part?: 'list' | 'side'; dock?: boolean } = $props();
</script>
{#if layout.wide}{#if part === 'list'}<div class="wd" class:big={layout.w >= 3000} class:ultra={layout.cls === 'ultra'} role="status" aria-label="Loading">
  <div class="c"><Sk w={190} h={36} r={10} /><Sk h={42} r={14} />{#each { length: 4 } as _, i (i)}<Sk h={42} r={12} />{/each}<div class="card" style="height:300px"><Sk w={110} h={18} /><Sk w={150} h={30} /><Sk h={150} r={12} /></div><div class="card" style="height:calc(60 * var(--vh))">{#each { length: 8 } as _, i (i)}<Sk w="{60 - i * 3}%" h={16} />{/each}</div></div>
  <div class="c"><Sk w={120} h={24} />{#each [2, 5, 9, 4] as n, j (j)}<div class="dh"><Sk w={86} h={14} /><Sk w={54} h={14} /></div><div class="grp">{#each { length: n } as _, i (i)}<div class="r" style="min-height:56px"><Sk w={40} h={40} r={14} /><span class="t"><Sk w={['24%', '18%', '28%'][i % 3]} h={15} /></span><Sk w={58} h={16} /></div>{/each}</div>{/each}</div>
  {#each { length: layout.cls === 'ultra' ? 4 : layout.w >= 3000 ? 3 : 2 } as _, j (j)}<div class="c"><Sk w={120} h={20} /><div class="card tallc">{#each { length: 22 } as _, i (i)}<div class="bar"><Sk w={36} h={36} r={12} /><Sk w="{Math.max(24, 70 - i * 4)}%" h={14} /></div>{/each}</div></div>{/each}
</div>{/if}{:else}<div class="sk" class:desk={layout.desk} class:split={layout.split} class:side={part === 'side'} role="status" aria-label="Loading">
  {#if part === 'side'}<div class="card" style="height:296px"><Sk w={110} h={18} /><Sk w={150} h={30} /><Sk h={130} r={12} /></div><div class="card">{#each { length: 5 } as _, i (i)}<Sk h={34} r={10} />{/each}</div>
  {:else}
    {#if !dock}<Sk h={layout.desk ? 42 : 48} r={14} />{/if}
    <div class="ch">{#each [82, 98, 92, 70, 92] as w, i (i)}<Sk {w} h={layout.desk ? 38 : 44} r={12} />{/each}</div>
    <div class="mo"><Sk w={132} h={24} /><Sk w={110} h={18} /></div>
    {#each [2, 5, 3] as n, j (j)}<div class="dh"><Sk w={86} h={14} /><Sk w={54} h={14} /></div><div class="grp">{#each { length: n } as _, i (i)}<div class="r" style="min-height:{layout.desk ? 56 : 62}px"><Sk w={40} h={40} r={14} /><span class="t"><Sk w={['58%', '44%', '66%'][i % 3]} h={15} /><Sk w="34%" h={12} /></span><Sk w={58} h={16} /></div>{/each}</div>{/each}
  {/if}
</div>{/if}
<style>
  .sk { padding: 2px var(--gut-r) 0 var(--gut); display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); overflow: hidden; } .desk { padding: 0; } .split { padding: 8px 0 0 14px; } .side { padding: 0; } .ch { display: flex; gap: 8px; overflow: hidden; } .ch :global(.sk) { flex: none; }
  .wd { position: absolute; inset: 0; display: grid; grid-template-columns: 300px minmax(560px, 1.5fr) minmax(330px, .8fr) calc(var(--insp) - 36px); gap: 24px; padding: 20px 24px 24px 12px; overflow: hidden; } .wd.big { grid-template-columns: 340px minmax(760px, 1.6fr) minmax(380px, .72fr) minmax(380px, .72fr) calc(var(--insp) - 36px); gap: 28px; } .wd.ultra { grid-template-columns: 400px minmax(1080px, 1.75fr) minmax(480px, .8fr) minmax(480px, .8fr) minmax(480px, .74fr) calc(var(--insp) - 36px); gap: 32px; } .c { display: grid; gap: 14px; align-content: start; min-width: 0; } .tallc { gap: 18px; height: calc(calc(100 * var(--vh)) - 82px); overflow: hidden; } .c { min-height: 0; overflow: hidden; } .bar { display: flex; align-items: center; gap: 12px; }
  .mo, .dh { display: flex; justify-content: space-between; padding: 8px 16px 0; } .grp, .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); } .card { padding: 18px; display: grid; gap: 12px; align-content: start; } .r { display: flex; align-items: center; gap: 12px; padding: 0 16px; } .t { flex: 1; display: grid; gap: 6px; }
</style>
