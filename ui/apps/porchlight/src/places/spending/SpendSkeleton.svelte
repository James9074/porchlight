<script lang="ts">
  import Sk from '../../ui/Sk.svelte';
  let { part = 'main', heroH = 220 }: { part?: 'main' | 'side'; heroH?: number } = $props();
</script>
<div class="w" class:side={part === 'side'} role={part === 'main' ? 'status' : undefined} aria-label={part === 'main' ? 'Loading' : undefined}>
  {#if part === 'main'}<div class="top"><Sk w={60} h={14} /><Sk w={190} h={44} r={12} /><Sk w={130} h={14} /><div class="bars" style="height:{heroH - 20}px">{#each [.95, .3, .56, .92, .38, .55, .48, .62, .42, .58, .74, .9] as h, i (i)}<Sk h={Math.round((heroH - 50) * h)} r={6} />{/each}</div></div>{/if}
  {#each { length: part === 'main' ? 7 : 6 } as _, i (i)}<div class="r"><Sk w={40} h={40} r={14} /><div><Sk w="46%" h={14} /><Sk w="{88 - i * 8}%" h={8} /></div><Sk w={60} h={16} /></div>{/each}
</div>
<style>.w { display: grid; gap: 4px; padding-bottom: 20px; } .top { display: grid; gap: 8px; padding: 8px 18px 14px; background: var(--surface); border-radius: 0 0 24px 24px; margin-bottom: 12px; } .bars { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 8px; align-items: end; } .r { display: grid; grid-template-columns: 40px 1fr auto; gap: 14px; align-items: center; min-height: 60px; padding: 0 18px; } .r > div { display: grid; gap: 8px; } .side { padding-top: 52px; }</style>
