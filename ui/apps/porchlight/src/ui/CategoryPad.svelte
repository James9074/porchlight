<script lang="ts">
  /** The category pad: every category in a fixed place, grouped as on the Spending screen. Type to find, Enter takes the top match, digits press the first ten. */
  import { tidy } from '@fm/data';
  import { fuzzy as _f } from '@fm/kit';
  import Sheet from './Sheet.svelte';
  import Glyph from '../glyph/Glyph.svelte';
  import Icon from '../glyph/Icon.svelte';
  import { pad, categorizeRows, suggestFor, fresh } from '../lib/edit.svelte';
  import { app } from '../lib/app.svelte';
  import { cat } from '../lib/cats';
  import { money, maskName, count } from '../lib/fmt';
  import { alwaysFor } from '../lib/always';
  import { layout } from '../lib/layout.svelte';
  const KEYS = '1234567890';
  let q = $state(''), always = $state(false);
  const rows = $derived(fresh(pad.rows));
  const list = $derived(tidy(app.s).pad());
  const sug = $derived(rows[0] && !pad.pick ? suggestFor(rows[0]) : null);
  const now = $derived(rows.length && rows.every((r) => r.node === rows[0]!.node) ? rows[0]!.node : null);
  const hits = $derived(q.trim() ? list.map((c) => ({ c, f: _f(q, c.label) })).filter((x) => x.f).sort((a, b) => b.f!.score - a.f!.score).map((x) => x.c) : list);
  const one = $derived(new Set(rows.map((r) => r.merchantKey)).size === 1 ? rows[0]! : null);
  const rule = $derived(one && !one.person && !pad.pick ? alwaysFor(app.s, one) : null);
  const preview = $derived(always && rule ? tidy(app.s).previewRule(rule.pattern, { category: hits[0]?.key ?? 'shopping', priority: rule.priority }) : null);
  const total = $derived(rows.reduce((a, r) => a + r.out, 0));
  function choose(key: string) {
    const r = rows, p = pad.pick, a = always && rule;
    pad.chosen++; shut();
    if (p) p(key);
    else if (a) { const u = tidy(app.s).createRule({ pattern: rule!.pattern, category: key, priority: rule!.priority }); const own = tidy(app.s).categorize(r, key); app.done({ label: '', undo: () => { own.undo(); u.undo(); } }, `Always ${cat(key).label} · ${count(u.count)} filed`); }
    else categorizeRows(r, key);
  }
  function shut() { pad.open = false; q = ''; always = false; }
  function key(e: KeyboardEvent) {
    const field = e.target instanceof HTMLInputElement;
    // Digits press a key while nothing is typed; everything else is a search.
    const i = KEYS.indexOf(e.key); if (i >= 0 && list[i] && !q && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); e.stopPropagation(); choose(list[i]!.key); return; }
    if (e.key === 'Enter' && field) { e.preventDefault(); if (q.trim() && hits[0]) choose(hits[0].key); return; }
    if (field || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === '/') { e.preventDefault(); (e.currentTarget as HTMLElement).querySelector('input')?.focus(); return; }
    if (/^[a-z]$/i.test(e.key)) (e.currentTarget as HTMLElement).querySelector('input')?.focus();
  }
</script>
{#if pad.open}
  <Sheet title="Category" onclose={shut} width={560} initial={layout.coarse ? '.keys button' : '.find input'}>
    <div class="pad" role="presentation" onkeydown={key}>
      <div class="who"><span class="t-row">{rows.length === 1 || one ? maskName(rows[0]?.merchant ?? '', rows[0]?.person ?? false) : `${count(rows.length)} transactions`}{#if one && rows.length > 1}<span class="t-meta"> ×{rows.length}</span>{/if}</span><span class="t-row num">{money(total, { cents: true })}</span></div>
      <label class="find"><Icon name="search" size={18} /><span class="sr">Find a category</span><input type="text" bind:value={q} placeholder="Find" autocomplete="off" spellcheck="false" enterkeyhint="done" /></label>
      <div class="keys" role="group" aria-label="Categories">
        {#each hits as c (c.key)}
          {@const k = cat(c.key)}
          <button class="key" aria-label={c.label} class:long={c.label.length > 12} class:now={now === c.key} class:sug={sug === c.key} style="--i:var(--i-{k.family});--c:var(--c-{k.family})" aria-pressed={now === c.key} onclick={() => choose(c.key)}>
            <Glyph name={k.glyph} size={22} /><span class="full">{c.label}</span><span class="brief" aria-hidden="true">{c.short}</span>{#if !layout.coarse && !q && KEYS[list.indexOf(c)]}<kbd>{KEYS[list.indexOf(c)]}</kbd>{/if}
          </button>
        {/each}
        {#if !hits.length}<p class="t-meta none">No category named “{q}”</p>{/if}
      </div>
      {#if rule}
        <label class="always" class:off={!rule.safe}><input type="checkbox" role="switch" bind:checked={always} disabled={!rule.safe} /><span class="sw" aria-hidden="true"></span><span class="al">Always for {one!.merchant}</span>{#if preview}<span class="t-meta num">{count(preview.count)} now · {money(preview.total)}</span>{/if}</label>
      {/if}
    </div>
  </Sheet>
{/if}
<style>
  .pad { display: grid; gap: 12px; }
  .who { display: flex; justify-content: space-between; gap: 12px; }
  .find { display: flex; align-items: center; gap: 9px; min-height: 46px; padding: 0 14px; border-radius: var(--r-m); background: var(--press); color: var(--ink-2); } .find:focus-within { outline: 2.5px solid var(--lamp-mark); outline-offset: 1px; }
  .find input { flex: 1; min-width: 0; height: 44px; background: none; border: 0; outline: none; color: var(--ink); font-weight: 550; } .find input::placeholder { color: var(--ink-2); opacity: 1; }
  .keys { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 8px; container-type: inline-size; }
  @media (min-width: 620px) { .keys { grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); } }
  .key { position: relative; display: grid; justify-items: start; gap: 6px; padding: 11px 10px 10px; min-height: 70px; border-radius: var(--r-m); background: color-mix(in srgb, var(--c) 8%, var(--surface)); font-size: .84375rem; font-weight: 600; letter-spacing: -.005em; line-height: 1.2; transition: scale var(--t2) var(--spring), background var(--t1); }
  .key :global(svg) { color: var(--i); }
  .key:active { scale: .96; } .key.now { background: color-mix(in srgb, var(--c) 26%, var(--surface)); } .key.sug:not(.now) { box-shadow: inset 0 0 0 2px var(--c); }
  .key kbd { position: absolute; top: 10px; right: 11px; font: 600 .75rem/1 var(--font); color: var(--ink-3); }
  @media (hover: hover) { .key:hover { background: color-mix(in srgb, var(--c) 18%, var(--surface)); } }
  .brief { display: none; } @container (max-width: 344px) { .key.long { font-size: .75rem; letter-spacing: -.02em; padding-inline: 8px; } } @container (max-width: 344px) { .full { display: none; } .brief { display: inline; } }
  .none { grid-column: 1 / -1; padding: 12px 0; }
  .always { display: flex; align-items: center; gap: 12px; min-height: 48px; cursor: pointer; position: relative; padding-top: 6px; border-top: 1px solid var(--line); } .al { font-weight: 600; font-size: .9375rem; } .always .t-meta { margin-left: auto; } .off { opacity: .5; }
  .always input { position: absolute; opacity: 0; width: 100%; height: 100%; left: 0; margin: 0; cursor: pointer; }
  .sw { width: 46px; height: 28px; border-radius: 99px; background: var(--line-2); position: relative; flex: none; transition: background var(--t2); } .sw::after { content: ''; position: absolute; width: 22px; height: 22px; left: 3px; top: 3px; border-radius: 99px; background: #fff; transition: translate var(--t3) var(--spring); box-shadow: 0 1px 3px rgb(0 0 0 / .25); }
  input:checked + .sw { background: var(--lamp); } input:checked + .sw::after { translate: 18px 0; } input:focus-visible + .sw { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
</style>
