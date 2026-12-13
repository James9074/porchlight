<script lang="ts">
  /** Archiving says what it does to the totals before it does it. */
  import { accountList, measure } from '@fm/data';
  import Sheet from '../../ui/Sheet.svelte';
  import Btn from '../../ui/Btn.svelte';
  import { app } from '../../lib/app.svelte';
  import { money } from '../../lib/fmt';
  let { key, label, onclose }: { key: string; label: string; onclose: () => void } = $props();
  const a = $derived(accountList(app.s).find((x) => x.key === key));
  const now = $derived(measure(app.s, 'everything')?.value ?? 0), spend = $derived(measure(app.s, 'spendable')?.value ?? 0);
  function go() { const [src, id] = key.split(':'), name = label, close = onclose; const u = src === 'fid' ? app.s.patchAccount(Number(id), { archived: true }) : app.s.patchSfAccount(Number(id), { archived: true }); app.done(u, `${name} archived`); close(); }
</script>
<Sheet title="Archive {label}" {onclose} width={420}>
  <dl>
    <div><dt>Net worth</dt><dd class="num"><span>{money(now)}</span><span class="to">{money(now - (a?.value ?? 0))}</span></dd></div>
    <div><dt>Spendable</dt><dd class="num"><span>{money(spend)}</span><span class="to">{money(spend - (a?.spendable ?? 0))}</span></dd></div>
    <div><dt>Transactions</dt><dd>Kept</dd></div>
  </dl>
  {#snippet foot()}<div class="ft"><Btn kind="quiet" onclick={onclose}>Cancel</Btn><Btn kind="primary" icon="archive" onclick={go}>Archive</Btn></div>{/snippet}
</Sheet>
<style>dl div { display: flex; justify-content: space-between; align-items: center; min-height: 50px; gap: 12px; } dl div + div { border-top: 1px solid var(--line); } dt { color: var(--ink-2); font-weight: 520; } dd { margin: 0; font-weight: 620; display: inline-flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; } .to::before { content: '→'; margin-right: 10px; color: var(--ink-3); } .ft { display: flex; justify-content: flex-end; gap: 8px; }</style>
