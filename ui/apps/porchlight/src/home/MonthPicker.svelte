<script lang="ts">
  import { spending } from '@fm/data';
  import Sheet from '../ui/Sheet.svelte';
  import Seg from '../ui/Seg.svelte';
  import Btn from '../ui/Btn.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { app } from '../lib/app.svelte';
  import { month } from '../lib/month.svelte';
  import { money, fmtDate } from '../lib/fmt';
  const list = $derived(spending(app.s).months().filter((m) => month.all.includes(m.month)).slice().reverse());
  const max = $derived(Math.max(1, ...list.map((m) => m.spending)));
</script>
<Sheet title="Month" onclose={() => { month.picking = false; }} width={420} initial="[aria-pressed='true']">
  {#if layout.phone && layout.short && nav.place === 'home'}<div class="ctl"><Seg label="What counts" fill value={month.core ? 'core' : 'all'} onchange={(v) => { month.core = v === 'core'; month.picking = false; }} options={[{ value: 'all', label: 'Everything' }, { value: 'core', label: 'Without one-offs' }]} /><Btn kind="icon" icon={month.table ? 'line' : 'table'} label={month.table ? 'Show chart' : 'Show table'} onclick={() => { month.table = !month.table; month.picking = false; }} /></div>{/if}
  <ul>{#each list as m (m.month)}<li><button aria-pressed={m.month === month.value} onclick={() => { month.value = m.month; month.picking = false; }}><span class="t-row n">{fmtDate(m.month + '-01', m.month.slice(0, 4) === app.today.slice(0, 4) ? 'mlong' : 'mylong')}</span><span class="b"><i style="scale:{Math.max(.004, m.spending / max)} 1"></i></span><span class="t-row num v">{money(m.spending)}</span><span class="c">{#if m.month === month.value}<Icon name="check" size={18} w={2.5} />{/if}</span></button></li>{/each}</ul>
</Sheet>
<style>
  .ctl { display: grid; grid-template-columns: 1fr auto; gap: 8px; margin: 0 0 10px; }
  ul { margin: 0 -8px; } button { display: grid; grid-template-columns: 118px 1fr 78px 20px; gap: 12px; align-items: center; width: 100%; min-height: 48px; padding: 0 8px; border-radius: 12px; } .v { text-align: right; } .b { height: 8px; } .b i { display: block; height: 8px; border-radius: 4px; background: var(--band-2); transform-origin: left; } [aria-pressed='true'] .b i { background: var(--lamp-mark); } .c { color: var(--lamp-text); } .n { white-space: nowrap; }
  @media (hover: hover) { button:hover { background: var(--press); } }
</style>
