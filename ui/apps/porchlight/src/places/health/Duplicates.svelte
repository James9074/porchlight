<script lang="ts">
  /** Accounts that came in twice. One is kept; the copy is archived, or can be. */
  import { accountName, type DuplicateGroup } from '@fm/data';
  import Btn from '../../ui/Btn.svelte';
  import State from '../../ui/State.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { count } from '../../lib/fmt';
  const groups = $derived((app.s.mode === 'empty' ? [] : app.s.stored<DuplicateGroup[]>('/simplefin/duplicates')) ?? []);
  const all = $derived(app.s.stored<{ id: number; archived: boolean }[]>('/simplefin/accounts?include_archived=true') ?? []);
  const off = (id: number) => !!all.find((a) => a.id === id)?.archived;
  const set = (id: number, v: boolean) => { const n = accountName(app.s, `sf:${id}`); app.done(app.s.patchSfAccount(id, { archived: v }), `${n.full} ${v ? 'archived' : 'restored'}`); };
</script>
<div>
  {#each groups as g (g.suggested_keep)}<div class="g">
    {#each g.accounts as a (a.account_id)}<div class="r"><span class="ic" class:keep={a.is_canonical}><Icon name={a.is_canonical ? 'check' : 'archive'} size={19} w={a.is_canonical ? 2.4 : 1.9} /></span><span class="mid"><a class="t-row" href={nav.href('account', `sf:${a.account_id}`)}>{accountName(app.s, `sf:${a.account_id}`).full}</a><span class="t-meta num">{count(a.transactions)} transactions{a.is_canonical ? '' : `, ${count(a.overlap_with_canonical)} twice`}</span></span>{#if a.is_canonical}<span class="t-meta">Kept</span>{:else}<Btn kind="tonal" size="s" onclick={() => set(a.account_id, !off(a.account_id))}>{off(a.account_id) ? 'Restore' : 'Archive'}</Btn>{/if}</div>{/each}
  </div>{/each}
  {#if !groups.length}<State compact icon="check" title="No copies" />{/if}
</div>
<style>.g + .g { border-top: 8px solid var(--ground); } .r { display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 8px 14px 8px 16px; } .r + .r { border-top: 1px solid var(--line); } .ic { color: var(--ink-3); } .keep { color: var(--up); } .mid { flex: 1; min-width: 0; display: grid; } a { justify-self: start; } @media (pointer: coarse) { a { min-height: 44px; display: inline-flex; align-items: center; margin: -8px 0; } } @media (hover: hover) { a:hover { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; } }</style>
