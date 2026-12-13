<script lang="ts">
  import { allHotkeys, keyLabel, type Hotkey } from '@fm/kit';
  import Sheet from '../ui/Sheet.svelte';
  import { ui } from '../lib/ui.svelte';
  const groups = $derived.by(() => { const g = new Map<string, { label: string; keys: string }[]>(); for (const h of allHotkeys() as (Hotkey & { show?: string })[]) { if (!h.label) continue; const k = h.group ?? 'Other', a = g.get(k) ?? []; if (!a.some((x) => x.label === h.label)) a.push({ label: h.label, keys: h.show ?? (h.keys === ',' ? ',' : h.keys.split(',').slice(0, 2).map((x) => keyLabel(x)).join('  ')) }); g.set(k, a); } return [...g]; });
</script>
<Sheet title="Keyboard shortcuts" onclose={() => { ui.keys = false; }} width={720}>
  <div class="k">{#each groups as [name, list] (name)}<section><h3 class="t-meta">{name}</h3><dl>{#each list as i (i.label)}<div><dt>{i.label}</dt><dd><kbd>{i.keys}</kbd></dd></div>{/each}</dl></section>{/each}</div>
</Sheet>
<style>
  .k { columns: 2 260px; column-gap: 36px; } section { break-inside: avoid; margin-bottom: 18px; } h3 { font-weight: 650; padding-bottom: 4px; } dl div { display: flex; justify-content: space-between; gap: 12px; min-height: 34px; align-items: center; border-top: 1px solid var(--line); font-size: .9375rem; } dd { margin: 0; } kbd { font: 620 .8125rem/1 var(--font); padding: 5px 8px; border-radius: 8px; background: var(--press); white-space: pre; min-width: 28px; text-align: center; }
</style>
