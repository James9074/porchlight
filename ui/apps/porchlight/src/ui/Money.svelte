<script lang="ts">
  /** Money text. Splits cents down a step when `cents`. `m` = a measure id: the figure becomes a button that explains itself. */
  import { measure, type MoneyOpts } from '@fm/data';
  import { app } from '../lib/app.svelte';
  import { moneyParts } from '../lib/fmt';
  import { explain } from '../lib/explain.svelte';
  let { v, m, cents = false, sign = 'auto', compact = false, estimate = false, label, flat = false }: { v: number | null | undefined; m?: string; cents?: boolean; sign?: MoneyOpts['sign']; compact?: boolean; estimate?: boolean; label?: string; /** Cents at full size, as in a list. */ flat?: boolean } = $props();
  const p = $derived(moneyParts(v, { cents, sign, compact }));
  const est = $derived(estimate || (m ? !!measure(app.s, m)?.estimate : false));
</script>
{#snippet text()}{#if est}<span class="est" aria-hidden="true">≈</span>{/if}<span>{p.sign}{p.symbol}{p.whole}</span>{#if p.frac}<span class={flat || !cents ? '' : 'frac'}>{p.frac}</span>{/if}{p.unit}{#if est}<span class="sr">{', estimated'}</span>{/if}{/snippet}
{#if m}<button class="num x" data-explain={m} aria-label="{label ? label + ', ' : ''}{p.text}{est ? ', estimated' : ''}. Explain" onclick={(e) => explain.open(m!, e.currentTarget)} oncontextmenu={(e) => { e.preventDefault(); explain.open(m!, e.currentTarget); }}>{@render text()}</button>
{:else}<span class="num">{@render text()}</span>{/if}
<style>
  .frac { font-size: max(.58em, .75rem); letter-spacing: -.01em; opacity: .78; margin-left: .02em; }
  .est { font-weight: 480; margin-right: .08em; font-size: max(.8em, 12px); color: var(--ink-3); }
  span.num { position: relative; } .sr { right: 0; }
  .x { position: relative; letter-spacing: inherit; font-weight: inherit; line-height: inherit; border-radius: 8px; }
  .x::after { content: ''; position: absolute; inset: 50% -6px; height: 44px; translate: 0 -50%; }
  @media (pointer: coarse) { .x { display: inline-flex; align-items: center; min-height: 44px; min-width: 44px; margin-block: min(0px, calc((1.1em - 44px) / 2)); } .x > span:not(.sr) { align-self: center; } }
  @media (hover: hover) { .x { text-decoration: underline transparent; text-decoration-thickness: 2px; text-underline-offset: .16em; transition: text-decoration-color var(--t1); } .x:hover { text-decoration-color: var(--line-2); } }
</style>
