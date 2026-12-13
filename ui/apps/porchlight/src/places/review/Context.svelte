<script lang="ts">
  /** What is already known about the merchant in hand: its year, and how its other rows are filed. */
  import { spending, type QueueGroup } from '@fm/data';
  import Section from '../../ui/Section.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import Purchases from '../transactions/Purchases.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { count, maskName, money } from '../../lib/fmt';
  let { g }: { g: QueueGroup } = $props();
  const rows = $derived(spending(app.s).rows({ merchant: g.key, range: 'all' }));
  let box = $state(0);
  /** In a tall column the chart takes the height the list leaves. */
  const ch = $derived(Math.max(150, Math.min(380, box - Math.min(6, rows.length) * 56 - 34)));
  const hist = $derived(spending(app.s).monthly({ merchant: g.key }, 12));
</script>
<Section title={maskName(g.name, g.person)} href={nav.href('merchant', g.key)} meta="{count(rows.length)} · {money(rows.reduce((a, r) => a + r.cents, 0) / 100)}"><div class="bx" bind:clientHeight={box}><div class="p"><MonthStrip data={hist} height={ch} label="{maskName(g.name, g.person)} by month" /></div><div class="r"><Purchases rows={rows.slice(0, 60)} /></div></div></Section>
<style>.bx { height: 100%; } .p { padding: 14px 18px 8px; } .r { border-top: 1px solid var(--line); max-height: 300px; overflow: auto; scrollbar-width: thin; }</style>
