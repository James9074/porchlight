<script lang="ts">
  /** Bills marked as ended, folded, with a way back. */
  import { endedBills, type EndedBillItem } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Tile from '../../ui/Tile.svelte';
  import { app } from '../../lib/app.svelte';
  import { money, fmtDate } from '../../lib/fmt';
  const list = $derived(endedBills(app.s));
  let open = $state(false);
  const back = (e: EndedBillItem) => app.done(app.s.setBillEnded(e.api, false), `${e.name} put back`);
</script>
{#if list.length}<button class="t-meta h" aria-expanded={open} onclick={() => { open = !open; }}><span>Ended</span><span class="num">{list.length}</span></button>
{#if open}<div class="card">{#each list as e (e.id)}<Row>{#snippet lead()}<Tile glyph="calendar" family="money" />{/snippet}{#snippet title()}{e.name}{/snippet}{#snippet sub()}<span class="num">{money(e.amount, { cents: true })}</span><i></i><span class="num">{fmtDate(e.endedOn)}</span>{/snippet}{#snippet figure()}<Btn kind="tonal" size="s" label="Put {e.name} back" onclick={() => back(e)}>Put back</Btn>{/snippet}</Row>{/each}</div>{/if}{/if}
<style>
  .h { display: flex; justify-content: space-between; align-items: center; width: 100%; min-height: 46px; padding: 8px 16px; border-radius: 14px; font-weight: 620; } .h:hover { color: var(--ink); }
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); }
</style>
