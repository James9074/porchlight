<script lang="ts">
  /** One account: balance and its history, what is in it, what moved through it, and the few things that can be done to it. */
  import type { Snippet } from 'svelte';
  import { accountHistory, accountList, accountName, cardsOwed, coverage, feedOf, holdings, spending, price as px, shares, pct } from '@fm/data';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import State from '../../ui/State.svelte';
  import TxList from '../../ui/TxList.svelte';
  import Row from '../../ui/Row.svelte';
  import Btn from '../../ui/Btn.svelte';
  import Delta from '../../ui/Delta.svelte';
  import MonthBars from '../../chart/MonthBars.svelte';
  import Cols from '../accounts/Cols.svelte';
  import Balance from '../accounts/Balance.svelte';
  import Facts, { type Fact } from '../accounts/Facts.svelte';
  import Actions, { type Act } from '../accounts/Actions.svelte';
  import ArchiveSheet from '../accounts/ArchiveSheet.svelte';
  import AssetSheet from '../accounts/AssetSheet.svelte';
  import { archived, copies } from '../accounts/groups';
  import '../accounts/measures';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { dec, nav } from '../../lib/nav.svelte';
  import { count, fmtDate, money, stamp } from '../../lib/fmt';
  let { arg }: { arg: string | null } = $props();
  interface Asset { id: number; name: string; type: string; value: number; as_of: string; mortgage_balance: number | null; net_equity: number; equity: number; closing_cost_pct: number; source_url: string | null; last_refreshed_at: string | null; notes: string | null }
  const ok = $derived(app.ok);
  const list = $derived(ok ? accountList(app.s) : []), old = $derived(ok ? [...archived(app.s), ...copies(app.s)] : []);
  const key = $derived(dec(arg, [...list.map((x) => x.key), ...old.map((x) => x.key)]));
  const a = $derived(list.find((x) => x.key === key)), gone = $derived(old.find((x) => x.key === key));
  const name = $derived(key ? accountName(app.s, key) : null);
  const src = $derived(key?.split(':')[0] ?? ''), id = $derived(Number(key?.split(':')[1] ?? 0));
  const card = $derived(a?.group === 'cards'), bank = $derived(a?.group === 'bank'), fid = $derived(src === 'fid'), asset = $derived(src === 'asset');
  const thing = $derived(asset ? app.s.stored<Asset[]>('/manual-assets')?.find((x) => x.id === id) ?? null : null);
  const hist = $derived(key && !asset ? accountHistory(app.s, key) : null);
  const every = $derived(key ? spending(app.s).everything.filter((r) => r.account === key) : []);
  let sweeps = $state(false);
  /** Money moving in and out of the sweep fund is not news. */
  const isSweep = (r: { flow: string; merchant: string }) => r.flow === 'portfolio' && /sweep/i.test(r.merchant);
  const swept = $derived(every.some(isSweep));
  const rows = $derived(sweeps ? every : every.filter((r) => !isSweep(r)));
  let n = $state(40);
  const held = $derived(fid ? holdings(app.s).filter((h) => h.accountKey === key) : []);
  const owed = $derived(card ? cardsOwed(app.s).find((c) => c.key === key) ?? null : null);
  const cov = $derived(bank || a?.group === 'brokerage' ? coverage(app.s) : null), mine = $derived(cov?.accounts.find((c) => c.account.key === key) ?? null);
  const months = $derived(card || bank ? spending(app.s).monthly({ account: key! }, 11) : []);
  const feed = $derived(key ? feedOf(app.s, key) : undefined);
  const old0 = $derived(!!feed && feed.state !== 'ok');
  let arch = $state(false), edit = $state(false), busy = $state('');
  const facts = $derived.by((): Fact[] => {
    const f: Fact[] = [];
    if (thing) {
      f.push({ label: 'Value', v: thing.value, m: thing.type === 'home' ? 'home.value' : undefined });
      if (thing.mortgage_balance) f.push({ label: thing.type === 'home' ? 'Mortgage' : 'Loan', v: -thing.mortgage_balance, m: thing.type === 'home' ? 'home.mortgage' : undefined }, { label: 'Loan to value', text: pct((thing.mortgage_balance / thing.value) * 100, 1) });
      f.push({ label: `After ${pct(thing.closing_cost_pct, 0)} selling costs`, v: thing.net_equity, est: thing.type === 'home' }, { label: 'As of', text: fmtDate(thing.as_of, 'mdy'), warn: old0 });
      if (thing.last_refreshed_at) f.push({ label: 'Checked', text: fmtDate(thing.last_refreshed_at.slice(0, 10), 'mdy') });
      if (thing.notes) f.push({ label: 'Notes', text: thing.notes });
      return f;
    }
    if (owed) { if (owed.lastPaid) f.push({ label: 'Last paid', text: `${money(owed.lastPaid.amount, { cents: true })}, ${fmtDate(owed.lastPaid.date)}` }); if (owed.lastPaid?.from) f.push({ label: 'Paid from', text: owed.lastPaid.from.label, href: nav.href('account', owed.lastPaid.from.key) }); f.push({ label: 'How', text: owed.how === 'autopay' ? 'Autopay' : owed.how === 'by hand' ? 'By hand' : '–' }); if (owed.usualNext) f.push({ label: 'Usually next', text: fmtDate(owed.usualNext) }); }
    if (mine) { f.push({ label: 'Bills, 30 days', text: money(mine.bills), note: `${count(mine.billCount)} ${mine.billCount === 1 ? 'bill' : 'bills'}` }); if (mine.autopays) f.push({ label: 'Autopays, 30 days', text: money(mine.autopays) }); f.push({ label: 'Pay in, 30 days', text: `≈${money(mine.expectedIn)}` }, { label: 'Lowest', text: `≈${money(mine.lowest.balance)}, ${fmtDate(mine.lowest.date)}`, warn: !mine.covered }); if (mine.available !== null) f.push({ label: 'Available', text: money(mine.available, { cents: true }) }); }
    if (bank && cov?.checking) { const c = cov.checking; if (c.shortfall > 0) f.push({ label: 'Cards paid by hand', text: money(c.owed) }); }
    if (feed) { if (feed.lastData) f.push({ label: 'Newest data', text: fmtDate(feed.lastData, 'mdy'), warn: feed.state !== 'ok' }); if (feed.checkedAt) f.push({ label: 'Checked', text: stamp(feed.checkedAt, app.today) }); }
    return f;
  });
  const acts = $derived.by((): Act[] => {
    if (gone?.copy) { const was = gone.label; return [{ icon: 'archive', label: 'Archive', run: () => app.done(app.s.patchSfAccount(id, { archived: true }), `${was} archived`) }]; }
    if (gone) { const was = gone.label; return [{ icon: 'archive', label: 'Restore', run: () => { const u = src === 'fid' ? app.s.patchAccount(id, { archived: false }) : app.s.patchSfAccount(id, { archived: false }); app.done(u, `${was} restored`); } }]; }
    if (asset && thing) return [...(thing.source_url ? [{ icon: 'sync', label: busy === 'refresh' ? 'Checking…' : 'Check value', busy: busy === 'refresh', meta: thing.last_refreshed_at ? fmtDate(thing.last_refreshed_at.slice(0, 10)) : undefined, run: async () => { busy = 'refresh'; await app.checkAsset(thing.id, thing.name); busy = ''; } } as Act] : []), { icon: 'pencil', label: 'Edit value', run: () => { edit = true; } }];
    const scope = fid ? 'brokerage' : 'bank';
    return [{ icon: 'sync', label: app.syncWord(scope), busy: app.syncing, meta: app.armedText(scope) || undefined, run: () => void app.sync(scope, { inline: true }) }, { icon: 'archive', label: 'Archive', run: () => { arch = true; } }];
  });
  let bodyW = $state(0), extra = $state<number[]>([]);
  const H = $derived(layout.wide && bodyW >= 860 ? 240 + (extra[0] ?? 0) : bodyW > 860 ? Math.max(200, Math.min(320, layout.h - 600)) : layout.short ? 130 : 180);
  const plan = (w: number): { cols: Snippet[][]; widths?: string; flex?: number[]; tail?: number[] } => {
    const side = [...(held.length ? [holds] : []), ...(facts.length ? [details] : []), ...(months.some((m) => m.total) ? [bars] : []), ...(acts.length ? [todo] : [])];
    if (!rows.length) return w >= 860 ? { cols: [[head], side], widths: 'minmax(0,1.3fr) minmax(0,1fr)', flex: layout.wide ? [0] : [] } : { cols: [[head, ...side]] };
    if (w >= 1500) return { cols: [[head, pair], [txs]], widths: 'minmax(0,1.5fr) minmax(0,1fr)', flex: [0], tail: [1] };
    if (w >= 860) return { cols: [[head, txs], side], widths: 'minmax(0,1.4fr) minmax(0,1fr)' };
    return { cols: [[head, ...side, txs]] };
  };
</script>
{#snippet head()}{#if a}<Balance label={card ? 'Owed' : asset ? (thing?.mortgage_balance ? (thing.type === 'home' ? 'Value less mortgage' : 'Value less loan') : 'Value') : 'Balance'} value={a.value} m="pl.acct.{a.key}" day={a.day} pending={a.dayPending} owed={card} est={thing?.type === 'home'} asOf={a.asOf} stale={asset ? old0 : a.stale} cents={!asset} h={hist} height={H} bleed={bodyW > 860 ? 20 : 16} />{:else if gone}<section class="gone"><span class="t-meta">{gone.copy ? 'A copy, not counted' : 'Archived'}</span><span class="t-row">{name?.sub}</span></section>{/if}{/snippet}
{#snippet holds()}<Section title="Holdings" href={nav.href('investments')}><div class="nolead">{#each held as h (h.key)}<Row href={nav.href('investments', h.symbol)}>{#snippet title()}{h.label}{/snippet}{#snippet sub()}{#if h.cash}<span class="num">{h.symbol}</span>{:else}<span class="num">{app.hidden ? '•••' : shares(h.units)} × {px(h.price)}</span>{/if}{/snippet}{#snippet figure()}{money(h.value, { cents: true })}{/snippet}{#snippet figureSub()}{#if h.gain !== null && !h.cash}<Delta v={h.gain} pct={h.gainPct} size="s" />{:else if h.cash}<span>{pct((h.value / (a?.value || 1)) * 100, 1)}</span>{/if}{/snippet}</Row>{/each}</div></Section>{/snippet}
{#snippet details()}<Section title="Details"><Facts {facts} /></Section>{/snippet}
{#snippet bars()}<Section title="Spent by month" pad><MonthBars data={months} label="Spent by month" height={136} /></Section>{/snippet}
{#snippet todo()}<Section title="Account"><Actions {acts} /></Section>{/snippet}
{#snippet pair()}{@const l = [...(held.length ? [holds] : []), ...(months.some((m) => m.total) ? [bars] : []), todo]}<div class="pair"><div>{#each l as x, i (i)}{@render x()}{/each}</div><div>{#if facts.length}{@render details()}{/if}</div></div>{/snippet}
{#snippet txs()}<Section title="Transactions" card={false} meta={count(rows.length)}>{#snippet end()}{#if swept}<button class="sw" aria-pressed={sweeps} onclick={() => { sweeps = !sweeps; }}><span>With sweeps</span></button>{/if}{/snippet}<TxList rows={rows.slice(0, n)} sticky={false} account={false} />{#if rows.length > n}<button class="more t-row" onclick={() => { n += 80; }}>More</button>{/if}</Section>{/snippet}
<Page id="account-{arg}" title={name ? (gone ? gone.label : name.full) : 'Account'}>
  {#snippet sub()}{#if name && a?.name.sub}<p class="t-meta">{name.sub}</p>{/if}{/snippet}
  {#snippet actions()}{#if asset && thing}<Btn kind="icon" icon="pencil" label="Edit" onclick={() => { edit = true; }} />{/if}{/snippet}
  <Gate>{#if a || gone}<div bind:clientWidth={bodyW}><Cols {plan} bind:extra /></div>{:else}<State compact icon="search" title="No such account" action="Accounts" onclick={() => nav.go('accounts')} />{/if}</Gate>
</Page>
{#if arch && a}<ArchiveSheet key={a.key} label={a.name.full} onclose={() => { arch = false; }} />{/if}
{#if edit && thing}<AssetSheet id={thing.id} onclose={() => { edit = false; }} onremoved={() => nav.go('accounts')} />{/if}
<style>
  .nolead :global(.divider + .divider)::before { left: 16px; }
  .sw { min-height: 44px; display: grid; align-items: center; } .sw span { padding: 6px 11px; border-radius: 10px; background: var(--press); font-weight: 600; font-size: .8125rem; } .sw[aria-pressed='true'] span { background: var(--ink); color: var(--ground); }
  .more { display: grid; place-items: center; width: 100%; min-height: 50px; margin-top: 10px; border-radius: var(--r-m); background: var(--press); } @media (hover: hover) { .more:hover { background: var(--line); } }
  .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 22px; align-items: start; } .pair > div { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); container-type: inline-size; }
  .gone { display: grid; gap: 4px; padding: 18px 16px; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); }
</style>
