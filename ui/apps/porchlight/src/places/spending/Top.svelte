<script lang="ts">
  /** One ranked list, two ways to cut it: who it went to, or each purchase. */
  import Section from '../../ui/Section.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Small from './Small.svelte';
  import { view } from './view.svelte';
  let { range, limit = 7 }: { range: string; limit?: number } = $props();
</script>
<Section title="Biggest">{#snippet end()}<Seg label="Biggest" size="s" value={view.top} onchange={(v) => { view.top = v; }} options={[{ value: 'merchants', label: 'Merchants' }, { value: 'biggest', label: 'Purchases' }]} />{/snippet}<Small kind={view.top} {range} {limit} /></Section>
