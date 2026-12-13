<script lang="ts">
  /** Add, edit or remove a home, car or other thing kept by hand. */
  import { onDestroy, untrack } from 'svelte';
  import { draftOf, dropDraft, keepDraft } from '../../lib/draft';
  import Sheet from '../../ui/Sheet.svelte';
  import Field from './Field.svelte';
  import Btn from '../../ui/Btn.svelte';
  import AskBtn from '../../ui/AskBtn.svelte';
  import { inverseNote } from '@fm/data';
  import Seg from '../../ui/Seg.svelte';
  import { follow, num$, plain, touched } from './parse';
  import { app } from '../../lib/app.svelte';
  import { money } from '../../lib/fmt';
  interface Asset { id: number; name: string; type: string; value: number; as_of: string; mortgage_balance: number | null; closing_cost_pct: number; notes: string | null; last_refreshed_at?: string | null }
  let { id = null, onclose, onremoved }: { id?: number | null; onclose: () => void; onremoved?: () => void } = $props();
  const old = untrack(() => (id === null ? null : app.s.stored<Asset[]>('/manual-assets')?.find((x) => x.id === id) ?? null));
  type Kind = 'home' | 'car' | 'collectible' | 'private';
  interface Draft { name: string; type: Kind; value: string; loan: string; asOf: string; notes: string }
  const DK = untrack(() => `asset:${id ?? 'new'}`), day0 = untrack(() => app.today);
  const asTyped = (x: Asset | null): Draft => ({ name: x?.name ?? '', type: (x?.type as Kind) ?? 'car', value: plain(x?.value), loan: plain(x?.mortgage_balance), asOf: x?.as_of ?? day0, notes: x?.notes ?? '' });
  /** The record as it is now: what nobody typed in follows it, and only the rest is saved. */
  const base = $derived(asTyped(id === null ? null : app.s.stored<Asset[]>('/manual-assets')?.find((x) => x.id === id) ?? old)), first = untrack(() => base);
  const back = draftOf<{ f: Draft; base: Draft }>(DK), d0 = back ? follow(back.f, back.base, first) : first;
  let name = $state(d0.name), type = $state<Kind>(d0.type), value = $state(d0.value), loan = $state(d0.loan), asOf = $state(d0.asOf), notes = $state(d0.notes);
  const now = (): Draft => ({ name, type, value, loan, asOf, notes });
  let last = first;
  $effect(() => { const b = base; untrack(() => { if (JSON.stringify(b) === JSON.stringify(last)) return; ({ name, type, value, loan, asOf, notes } = follow(now(), last, b)); last = b; }); });
  // a new value is as of today, unless a day was chosen; anything else leaves the day alone
  let auto = first.asOf;
  $effect(() => { const want = old && num$(value) !== num$(base.value) ? app.today : base.asOf; untrack(() => { if (asOf === auto) asOf = want; auto = want; }); });
  let settled = false;
  function leave() { settled = true; onclose(); }
  onDestroy(() => { if (settled || !touched(now(), last).length) dropDraft(DK); else keepDraft(DK, { f: now(), base: last }); });
  const V = $derived(num$(value)), L = $derived(num$(loan));
  const errN = $derived(name.trim() ? '' : 'Needed'), errV = $derived(V === null ? 'Needed' : Number.isNaN(V) || V < 0 ? 'Not a number' : ''), errL = $derived(L !== null && Number.isNaN(L) ? 'Not a number' : ''), errD = $derived(/^\d{4}-\d\d-\d\d$/.test(asOf) && asOf <= app.today ? '' : 'Not a past day');
  let showNotes = $state(!d0.notes); // a note being written stays a field
  const ok = $derived(!errN && !errV && !errL && !errD);
  function save() {
    if (!ok) return; const b = { name: name.trim(), type, value: V!, mortgage_balance: L || null, as_of: asOf, notes: notes.trim() || null };
    const own = { name: 'name', type: 'type', value: 'value', loan: 'mortgage_balance', asOf: 'as_of', notes: 'notes' } as const;
    if (old) { const part = Object.fromEntries(touched(now(), last).map((k) => [own[k], b[own[k]]])); if (Object.keys(part).length) app.done(app.s.patchAsset(old.id, part), `${b.name} saved`); } else app.done(app.s.createAsset(b), `${b.name} added`); leave();
  }
</script>
<Sheet title={(old ? `Edit ${old.name}` : 'Add property') + (back ? ', draft' : '')} {onclose} width={480}>
  {#if app.hidden && old}<div class="hid"><p class="t-row">{old.name}</p><dl><div><dt>Value</dt><dd>•••</dd></div><div><dt>{type === 'home' ? 'Mortgage' : 'Loan'}</dt><dd>•••</dd></div></dl><Btn kind="tonal" icon="eye" full onclick={() => app.setHidden(false)}>Show amounts</Btn></div>
  {:else}<div class="g">
    <div class="full"><Seg label="Kind" fill value={type} options={[{ value: 'home', label: 'Home' }, { value: 'car', label: 'Car' }, { value: 'collectible', label: 'Collectible' }, { value: 'private', label: 'Other' }]} onchange={(v) => { type = v as Kind; }} /></div>
    <div class="full"><Field label="Name" bind:value={name} error={errN} /></div>
    <Field label="Value" bind:value prefix="$" inputmode="decimal" error={errV} />
    <Field label={type === 'home' ? 'Mortgage' : 'Loan'} bind:value={loan} prefix="$" inputmode="decimal" error={errL} />
    <div class="full"><Field label="As of" type="date" bind:value={asOf} error={errD} /></div>
    <div class="full">{#if notes && !showNotes}<button class="nt t-meta" onclick={() => { showNotes = true; }}><span>Notes</span><span class="one">{notes}</span></button>{:else}<Field label="Notes" bind:value={notes} multi />{/if}</div>
    <dl class="full"><div><dt>Counts in net worth</dt><dd class="num">{money(V === null || Number.isNaN(V) || Number.isNaN(L ?? 0) ? null : V - (L ?? 0))}</dd></div></dl>
  </div>{/if}
  {#snippet foot()}<div class="ft">{#if old && !app.hidden}<AskBtn icon="trash" label="Remove" again="Remove anyway" note={old.last_refreshed_at ? inverseNote('deleteAsset') : null} onrun={() => { const u = app.s.deleteAsset(old.id); app.done(u, `${old.name} removed`); leave(); onremoved?.(); }} />{/if}<span class="sp"></span><Btn kind="quiet" onclick={leave}>Cancel</Btn><Btn kind="primary" disabled={!ok || (app.hidden && !!old)} onclick={save}>Save</Btn></div>{/snippet}
</Sheet>
<style>
  .nt { display: flex; gap: 10px; align-items: center; width: 100%; min-height: 48px; padding: 0 13px; border-radius: var(--r-m); background: var(--press); } .one { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; mask-image: linear-gradient(to right, #000 80%, transparent); color: var(--ink); }
  .hid { display: grid; gap: 10px; }
  .g { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 12px; } .g :global(.seg button) { padding: 0 6px; } .full { grid-column: 1 / -1; } dl { border-top: 1px solid var(--line); padding-top: 6px; } dl div { display: flex; justify-content: space-between; min-height: 36px; align-items: center; } dt { color: var(--ink-2); } dd { margin: 0; font-weight: 640; } .ft { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; } .sp { flex: 1; }
</style>
