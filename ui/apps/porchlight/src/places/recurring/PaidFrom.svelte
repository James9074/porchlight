<script lang="ts">
  /** Whether the accounts that pay can cover it, what each card owes and how it is paid, and the next paydays. */
  import { accountName, coverage, paydays } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Money from '../../ui/Money.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import Steps from './Steps.svelte';
  import { app } from '../../lib/app.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, fmtDate, dayLabel } from '../../lib/fmt';
  import { balanceLine } from './data';
  let { part = 'all' }: { part?: 'all' | 'accounts' | 'cards' | 'pay' } = $props();
  const C = $derived(coverage(app.s)), chk = $derived(C.checking), pays = $derived(paydays(app.s).filter((p) => !p.awaiting).slice(0, part === 'pay' ? 6 : 4)), rest = $derived(paydays(app.s).find((p) => p.awaiting && p.cash >= 1));
  const short = (k: string) => accountName(app.s, k as never).short;
  const old = $derived(C.cards.filter((c) => !c.counted && c.owed > 0));
</script>
{#snippet kept(legs: readonly { label: string; amount: number; spendable: boolean }[])}{#each legs.filter((l) => !l.spendable) as l (l.label)}<span>{money(l.amount)} to {l.label}</span>{/each}{/snippet}
{#snippet card(c: (typeof C.cards)[number])}<Row href={nav.href('account', c.key)} label="{c.label}, {money(c.owed)} owed">{#snippet lead()}<Tile glyph="card" family="money" />{/snippet}{#snippet title()}{short(c.key)}{/snippet}{#snippet sub()}{#if c.stale}<span class="wt"><Icon name="clock" size={13} w={2.4} />{fmtDate(c.asOf)}</span>{:else}<span>{c.how === 'autopay' ? 'Autopay' : c.how === 'by hand' ? 'By hand' : 'Unknown'}</span>{#if c.usualNext}<i></i><span class="num"><span class="ap">≈</span>{fmtDate(c.usualNext)}</span>{/if}{/if}{/snippet}{#snippet figure()}{money(c.owed, { cents: true })}{/snippet}{#snippet figureSub()}{#if c.lastPaid}paid {fmtDate(c.lastPaid.date)}{/if}{/snippet}</Row>{/snippet}
{#if part === 'all' || part === 'accounts'}
  <div class="card" class:flat={part !== 'all'}><dl><div><dt>Leaving in 30 days</dt><dd class="t-fig"><Money v={C.leaving} m="cov.leaving" label="Leaving in 30 days" /></dd></div>{#if chk && chk.owed > 0}<div class="rt"><dt>{chk.cards.length === 1 ? `${short(chk.cards[0]!.key)}, by hand` : 'Cards, by hand'}</dt><dd class="t-fig"><Money v={chk.owed} m="cov.hand" label="Cards paid by hand" /></dd></div>{/if}</dl>
    {#each C.accounts as a (a.account.key)}
      {@const line = balanceLine(app.s, a.account.key)}
      {@const flat = a.balance > 50 * (a.bills + a.autopays)}
      <a class="ac" href={nav.href('account', a.account.key)}><span class="nm t-row">{short(a.account.key)}<Icon name="chevR" size={16} w={2.2} /></span><span class="t-row num">{money(a.balance)}</span><span class="t-meta">As of {fmtDate(a.asOf)}</span><span class="t-meta num">{money(a.bills + a.autopays, { sign: 'never' })} out{#if a.expectedIn > 0}, <span class="ap">≈</span>{money(a.expectedIn)} pay in{/if}</span></a>
      {#if !flat && line.points.length > 1}<Steps points={line.points} from={app.today} label="{short(a.account.key)} balance, next 30 days" height={156} /><dl class="sm"><div><dt>Lowest</dt><dd class="num">{money(a.lowest.balance)}</dd></div><div><dt>{fmtDate(C.through)}</dt><dd class="num"><span class="ap">≈</span>{money(a.end)}</dd></div>{#if chk?.lastTopUps[0] && chk.account.key === a.account.key}<div><dt>Last top-up</dt><dd class="num">{money(chk.lastTopUps[0].amount)} {fmtDate(chk.lastTopUps[0].date)}</dd></div>{/if}</dl>{/if}
    {/each}
  </div>
{/if}
{#if part === 'all' || part === 'cards'}
  {#if part === 'all'}<h3 class="t-meta h"><span>Cards</span><span class="num">{money(C.cardsOwed)} owed now</span></h3>{/if}
  <div class="card" class:flat={part !== 'all'}>{#each C.cards.filter((c) => c.counted) as c (c.key)}{@render card(c)}{/each}{#if old.length}<h4 class="t-meta od"><span>Old, not counted</span><span class="num">{money(old.reduce((a, c) => a + c.owed, 0))}</span></h4>{#each old as c (c.key)}{@render card(c)}{/each}{/if}</div>
{/if}
{#if part === 'all' || part === 'pay'}
  {#if part === 'all'}<h3 class="t-meta h">Paydays</h3>{/if}
  <div class="card" class:flat={part !== 'all'}>{#if rest}<Row>{#snippet lead()}<Tile glyph="income" family="money" />{/snippet}{#snippet title()}Rest of last paycheck{/snippet}{#snippet sub()}<span class="wt"><Icon name="clock" size={13} w={2.4} />Not in yet</span>{#each rest.legs.filter((l) => l.spendable) as l (l.label)}<i></i><span class="num">{l.label} {money(l.amount)}</span>{/each}{/snippet}{#snippet figure()}<span class="in"><span class="ap">≈</span>{money(rest.cash, { sign: 'always' })}</span>{/snippet}{#snippet figureSub()}{@render kept(rest!.legs)}{/snippet}</Row>{/if}
    {#each pays as p (p.payDate)}<Row>{#snippet lead()}<Tile glyph="income" family="money" />{/snippet}{#snippet title()}{dayLabel(p.date, app.today)}{/snippet}{#snippet sub()}{#each p.legs.filter((l) => l.spendable) as l, i (l.label)}{#if i}<i></i>{/if}<span class="num">{l.label} {money(l.amount)}</span>{/each}{/snippet}{#snippet figure()}<span class="in"><span class="ap">≈</span>{money(p.cash, { sign: 'always' })}</span>{/snippet}{#snippet figureSub()}{@render kept(p.legs)}{/snippet}</Row>{/each}</div>
{/if}
<style>
  .card { background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); overflow: clip; container-type: inline-size; }
  .flat { background: none; box-shadow: none; border-radius: 0; }
  dl { display: flex; flex-wrap: wrap; gap: 8px 24px; justify-content: space-between; padding: 14px 16px 12px; } dl div { display: grid; gap: 2px; } dt { display: flex; align-items: center; gap: 5px; font-size: .8125rem; font-weight: 520; color: var(--ink-2); } dd { margin: 0; } .rt { justify-items: end; text-align: right; } .sm { padding: 6px 16px 14px; } .sm dd { font-weight: 620; font-size: .9375rem; }
  .ac { display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; padding: 11px 16px; border-top: 1px solid var(--line); min-height: 60px; align-content: center; } .nm { display: inline-flex; align-items: center; gap: 2px; } .nm :global(svg) { color: var(--ink-3); } .ac > :nth-child(even) { text-align: right; }
  .od { display: flex; justify-content: space-between; padding: 9px 16px 7px; font-weight: 600; background: var(--sunk); box-shadow: 0 1px 0 var(--line), 0 -1px 0 var(--line); }
  .h { display: flex; justify-content: space-between; padding: 16px 16px 7px; font-weight: 620; } i { width: 3px; height: 3px; border-radius: 3px; background: var(--ink-3); } .wt { display: inline-flex; align-items: center; gap: 4px; color: var(--warn); font-weight: 600; } .in { color: var(--up); }
  @media (hover: hover) { .ac:hover { background: var(--sunk); } } .ac:focus-visible { outline-offset: -3px; border-radius: 16px; }
</style>
