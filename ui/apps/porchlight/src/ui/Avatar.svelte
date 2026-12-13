<script lang="ts">
  /** Who a row is from: the category's glyph once filed, the merchant's initials on a dashed tile until then. */
  import type { SpendRow } from '@fm/data';
  import Tile from './Tile.svelte';
  import { cat, rowCat, CARDISH } from '../lib/cats';
  import { app } from '../lib/app.svelte';
  let { row, node, name = '', person = false, size = 40 }: { row?: SpendRow; node?: string | null; name?: string; person?: boolean; size?: 28 | 32 | 36 | 40 | 44 | 48 | 56 } = $props();
  const c = $derived(row ? rowCat(row) : cat(node ?? 'uncategorized'));
  const label = $derived(row?.merchant ?? name), card = $derived(c.open && CARDISH.test(label));
  const who = $derived(c.open && !card && c.key !== 'transfer' && !(app.hidden && (row?.person ?? person)) ? row?.merchant ?? name : undefined);
</script>
<Tile node={row ? (row.spend ? row.node || 'uncategorized' : null) : node ?? 'uncategorized'} glyph={card ? 'card' : row && !row.spend ? c.glyph : undefined} family={card ? 'money' : row && !row.spend ? c.family : undefined} open={c.open} {size} name={who || undefined} />
