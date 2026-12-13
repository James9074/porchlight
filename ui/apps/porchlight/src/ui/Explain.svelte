<script lang="ts">
  /** Explain this number: what it is made of, as of when, from where. Each part that is itself a measure opens. */
  import { measure, money as m0, pct, num, price, type Measure, type Term } from '@fm/data';
  import { tick } from 'svelte';
  import Sheet from './Sheet.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { explain } from '../lib/explain.svelte';
  import { app } from '../lib/app.svelte';
  import { fmtDate, money } from '../lib/fmt';
  let box = $state<HTMLElement>();
  /** The pressed part is gone: the panel keeps focus, so Esc still closes it. */
  const step = (f: () => void) => { f(); void tick().then(() => (box?.querySelector<HTMLElement>('button') ?? box?.closest<HTMLElement>('[role=dialog]'))?.focus({ preventScroll: true })); };
  const m = $derived(explain.id ? measure(app.s, explain.id) : undefined);
  const text = (v: number | null, unit: Measure['unit']): string => { void app.hidden; void m0; return v === null ? '–' : unit === 'usd' ? money(v, { cents: true, sign: 'auto' }) : unit === 'price' ? price(v) : unit === 'pct' ? pct(v, 2) : unit === 'months' ? num(v, 1) + ' mo' : app.hidden ? '•••' : num(v); };
  /** A negative part flips its operator and prints its size, so the lines add up as they read. */
  const flips = (t: Term) => (t.op === '+' || t.op === '−') && (t.value ?? 0) < 0;
  const opOf = (t: Term) => (flips(t) ? (t.op === '+' ? '−' : '+') : t.op);
  const magOf = (t: Term) => (t.value === null ? null : flips(t) ? -t.value : t.value);
  const est = (t: Term) => (t.measureId ? !!measure(app.s, t.measureId)?.estimate : false);
</script>
{#if m}
  <Sheet title={m.label} onclose={() => explain.close()} anchor={explain.anchor} width={380} bare>
    <div class="ex" bind:this={box}>
      <header>
        {#if explain.trail.length}<button class="up" onclick={() => step(() => explain.up())} aria-label="Back"><Icon name="chevL" size={20} /></button>{/if}
        <div><h2 class="t-meta">{m.label}</h2><p class="t-fig num">{#if m.estimate}<span class="ap">≈</span>{/if}{text(m.value, m.unit)}</p></div>
      </header>
      {#if m.terms.length}
        <ul>{#each m.terms as t, i (i)}<li>
          {#snippet line()}<span class="op" aria-hidden="true">{i === 0 && opOf(t) === '+' ? '' : opOf(t)}</span><span class="l">{t.label}</span><span class="num v">{#if est(t)}<span class="ap">≈</span>{/if}{text(magOf(t), t.unit)}</span>{/snippet}
          {#if t.measureId && measure(app.s, t.measureId)}<button class="term" onclick={() => step(() => explain.into(t.measureId!))}>{@render line()}<Icon name="chevR" size={16} w={2.2} /></button>{:else}<span class="term">{@render line()}</span>{/if}
        </li>{/each}</ul>
      {/if}
      <dl><div><dt>Basis</dt><dd>{m.basis}</dd></div>{#if m.asOf}<div><dt>As of</dt><dd class="num">{fmtDate(m.asOf, 'mdy')}{m.stale ? ' · old' : ''}</dd></div>{/if}<div><dt>From</dt><dd class="src">{m.source.join('  ')}</dd></div></dl>
    </div>
  </Sheet>
{/if}
<style>
  .ex { padding-top: 14px; display: grid; gap: 12px; }
  header { display: flex; gap: 6px; align-items: center; } .up { width: 44px; height: 44px; margin-left: -12px; display: grid; place-items: center; border-radius: 12px; color: var(--ink-2); }
  h2 { font-weight: 600; }
  li + li { border-top: 1px solid var(--line); }
  .term { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 46px; font-size: .9375rem; font-weight: 550; border-radius: 10px; }
  .op { width: 14px; color: var(--ink-3); flex: none; } .l { flex: 1; } .v { font-weight: 620; } button.term :global(svg) { color: var(--ink-3); } span.term { padding-right: 24px; }
  dl { display: grid; gap: 4px; padding-top: 12px; border-top: 1px solid var(--line); } dl div { display: grid; grid-template-columns: 60px 1fr; gap: 10px; font-size: .8125rem; } dt { color: var(--ink-3); } dd { margin: 0; color: var(--ink-2); font-weight: 520; } .src { overflow-wrap: anywhere; }
</style>
