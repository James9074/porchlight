<script lang="ts">
  /** A detail that is on its way, in its final geometry. */
  import Sk from './Sk.svelte';
</script>
<div class="d" role="status" aria-label="Loading">
  <div class="h"><Sk w={56} h={56} r={19} /><div><Sk w={150} h={22} /><Sk w={110} h={13} /></div></div>
  <Sk w={170} h={38} r={10} /><Sk h={124} r={14} />
  {#each { length: 4 } as _, i (i)}<div class="r"><Sk w="34%" h={15} /><Sk w="26%" h={15} /></div>{/each}
</div>
<style>
  .d { display: grid; gap: 16px; } .h { display: flex; gap: 14px; align-items: center; } .h > div { display: grid; gap: 8px; } .r { display: flex; justify-content: space-between; min-height: 32px; align-items: center; }
</style>
