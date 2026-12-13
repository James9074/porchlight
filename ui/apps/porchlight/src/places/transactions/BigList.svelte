<script lang="ts">
  /** The largest purchases of some rows. */
  import type { SpendRow } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import { rowCat } from '../../lib/cats';
  import { nav } from '../../lib/nav.svelte';
  import { maskName, money, fmtDate } from '../../lib/fmt';
  let { rows, limit = 8 }: { rows: readonly SpendRow[]; limit?: number } = $props();
  const list = $derived(rows.filter((r) => r.spend && r.cents > 0).sort((a, b) => b.cents - a.cents).slice(0, limit));
</script>
<div>{#each list as r (r.key)}<Row onclick={() => nav.show('tx', r.key)} selected={nav.isDetail('tx', r.key)} label="{maskName(r.merchant, r.person)}, {money(r.out, { cents: true })}">{#snippet lead()}<Avatar row={r} />{/snippet}{#snippet title()}{maskName(r.merchant, r.person)}{/snippet}{#snippet sub()}<span class="num">{fmtDate(r.date)}</span><span>·</span><span>{rowCat(r).label}</span>{/snippet}{#snippet figure()}{money(r.out, { cents: true })}{/snippet}</Row>{/each}</div>
