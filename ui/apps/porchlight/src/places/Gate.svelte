<script lang="ts">
  /** Loading, error and empty for any place or page. Children render only with data. */
  import type { Snippet } from 'svelte';
  import State from '../ui/State.svelte';
  import PageSkeleton from '../ui/PageSkeleton.svelte';
  import { app } from '../lib/app.svelte';
  let { children, bare = false, cols }: { children: Snippet; /** A page of lists: no chart to wait for. */ bare?: boolean; cols?: number } = $props();
</script>
{#if app.status === 'loading'}<PageSkeleton kind="page" {bare} {cols} />
{:else if app.status === 'error'}<State icon="alert" title="Could not reach your accounts" meta={app.error} action="Try again" onclick={app.retry} />
{:else if app.blank}<State icon="accounts" title="Nothing here yet" action={app.syncWord('all', 'Sync')} busy={app.syncing} onclick={() => app.sync()} />
{:else}{@render children()}{/if}
