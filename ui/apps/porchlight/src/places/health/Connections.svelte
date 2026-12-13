<script lang="ts">
  /** The two pipes: the brokerage link and the bank feed. */
  import { freshness } from '@fm/data';
  import Row from '../../ui/Row.svelte';
  import Sk from '../../ui/Sk.svelte';
  import State from '../../ui/State.svelte';
  import { app } from '../../lib/app.svelte';
  import { count, fmtDate, stamp } from '../../lib/fmt';
  interface Conn { id: string; brokerage_name: string; disabled: boolean; created_at: string; account_count: number; delayed: boolean }
  interface Stats { simplefin_account_count: number; simplefin_last_success: string; simplefin_transaction_count: number; activity_count: number; snapshot_count: number; earliest_snapshot: string }
  const conns = $derived(app.s.stored<Conn[]>('/snaptrade/connections') ?? []), st = $derived(app.s.stored<Stats>('/stats'));
  const f = $derived(freshness(app.s)); const bank = $derived(f.feeds.find((x) => x.kind === 'bank' || x.kind === 'card')?.checkedAt ?? null), fid = $derived(f.feeds.find((x) => x.kind === 'brokerage')?.checkedAt ?? null);
  const bad = $derived(f.attention.filter((x) => x.code === 'error').length);
</script>
<div class="nolead">
  {#each conns as c (c.id)}<Row>{#snippet title()}{c.brokerage_name}{/snippet}{#snippet sub()}<span class="num">{count(c.account_count)} accounts, since {fmtDate(c.created_at.slice(0, 10), 'mdy')}</span>{/snippet}{#snippet figure()}{c.disabled ? 'Off' : 'On'}{/snippet}{#snippet figureSub()}{stamp(fid, app.today)}{/snippet}</Row>{/each}
  {#if st}<Row>{#snippet title()}Banks and cards{/snippet}{#snippet sub()}<span class="num">{count(st.simplefin_account_count)} accounts, {count(st.simplefin_transaction_count)} transactions</span>{/snippet}{#snippet figure()}{bad ? `${count(bad)} failing` : 'On'}{/snippet}{#snippet figureSub()}{stamp(bank, app.today)}{/snippet}</Row>
    <Row>{#snippet title()}Daily history{/snippet}{#snippet sub()}<span class="num">{count(st.snapshot_count)} days and balances, {count(st.activity_count)} activities</span>{/snippet}{#snippet figure()}{fmtDate(st.earliest_snapshot, 'my')}{/snippet}</Row>{/if}
  {#if !conns.length && !st}{#if app.waiting('/stats')}<div class="sk" role="status" aria-label="Loading"><Sk w="46%" h={16} /><Sk w={64} h={16} /></div>{:else}<State compact icon="link" title="No connections" />{/if}{/if}
</div>
<style>.sk { display: flex; justify-content: space-between; align-items: center; min-height: 58px; padding: 0 16px; } .nolead :global(.divider + .divider)::before { left: 16px; }</style>
