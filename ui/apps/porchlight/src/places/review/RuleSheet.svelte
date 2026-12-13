<script lang="ts">
  /** A new rule: what to match, where it goes, what that would change. Live. Too broad is refused; other merchants caught by it are listed first. */
  import { tidy, flowName } from '@fm/data';
  import { onDestroy } from 'svelte';
  import { draftOf, dropDraft, keepDraft } from '../../lib/draft';
  import Sheet from '../../ui/Sheet.svelte';
  import Seg from '../../ui/Seg.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Btn from '../../ui/Btn.svelte';
  import MonthStrip from '../transactions/MonthStrip.svelte';
  import { app } from '../../lib/app.svelte';
  import { cat } from '../../lib/cats';
  import { money, count } from '../../lib/fmt';
  import { look, toPattern } from '../../lib/always';
  let { onclose, onmade }: { onclose: () => void; onmade?: (id: number) => void } = $props();
  interface Draft { kind: 'category' | 'flow'; text: string; regex: boolean; category: string | null; reach: 'open' | 'all'; flow: string; dir: 'inflow' | 'outflow' }
  const back = draftOf<Draft>('rule:new'), d0: Draft = back ?? { kind: 'category', text: '', regex: false, category: null, reach: 'open', flow: 'income', dir: 'inflow' };
  let kind = $state(d0.kind), text = $state(d0.text), regex = $state(d0.regex), category = $state(d0.category), reach = $state(d0.reach), flow = $state(d0.flow), dir = $state(d0.dir), show = $state(d0.text);
  let settled = false;
  onDestroy(() => { if (settled || (!text.trim() && !category)) dropDraft('rule:new'); else keepDraft('rule:new', { kind, text, regex, category, reach, flow, dir } satisfies Draft); });
  function leave() { settled = true; onclose(); }
  // The preview follows typing a beat behind.
  $effect(() => { const t = text; const h = setTimeout(() => { show = t; }, 140); return () => clearTimeout(h); });
  const pattern = $derived(regex ? show.trim() : toPattern(show));
  const pads = $derived(tidy(app.s).pad());
  const l = $derived(kind === 'category' && pattern ? look(app.s, pattern, category ?? undefined, reach === 'all' ? 19 : 100) : null);
  const f = $derived(kind === 'flow' && pattern ? tidy(app.s).previewFlow({ pattern, flow: flow as 'income', applies_to: dir }, 120) : null);
  const bad = $derived(l ? (!l.preview.valid ? (l.preview.tooBroad ? 'Too broad' : l.preview.error ? (/^Too complex/.test(l.preview.error) ? 'Too complex' : 'Not a pattern') : '') : '') : f && !f.valid ? (f.error === 'Matches everything' ? 'Too broad' : f.error && /^Too complex/.test(f.error) ? 'Too complex' : 'Not a pattern') : '');
  const n = $derived(l ? l.changes : f?.count ?? 0);
  const ok = $derived(!!pattern && !bad && (kind === 'flow' || !!category));
  function make() {
    if (kind === 'category') { const u = tidy(app.s).createRule({ pattern, category: category!, priority: reach === 'all' ? 19 : 100 }); app.done(u, `Always ${cat(category).label} · ${count(u.count)} filed`); onmade?.(u.ruleIds[0]!); }
    else { const u = tidy(app.s).createFlow({ pattern, flow: flow as 'income', applies_to: dir }); app.done(u, `Always ${flowName(flow)} · ${count(u.count)} moved`); }
    leave();
  }
</script>
<Sheet title={'New rule' + (back ? ', draft' : '')} {onclose} width={560} initial="input[type=text]" tallest>
  <div class="f">
    <Seg label="Kind" fill value={kind} onchange={(v) => { kind = v; }} options={[{ value: 'category', label: 'Category' }, { value: 'flow', label: 'Counts as' }]} />
    <label class="field"><span class="t-meta">Statement has</span><input type="text" bind:value={text} placeholder="tiffany" autocomplete="off" autocapitalize="off" spellcheck="false" class:mono={regex} /></label>
    <label class="sw"><span class="t-row">Pattern</span><input type="checkbox" role="switch" bind:checked={regex} /><span class="s" aria-hidden="true"></span></label>
    {#if kind === 'category'}
      <div class="chips" role="group" aria-label="Category">{#each pads as c (c.key)}<Chip glyph={cat(c.key).glyph} family={cat(c.key).family} strong={category === c.key} onclick={() => { category = c.key; }} label="{cat(c.key).label}{category === c.key ? ', chosen' : ''}">{cat(c.key).short}</Chip>{/each}</div>
      <Seg label="Reach" fill value={reach} onchange={(v) => { reach = v; }} options={[{ value: 'open', label: 'Uncategorized' }, { value: 'all', label: 'Refile too' }]} />
    {:else}
      <Seg label="Counts as" fill value={flow} onchange={(v) => { flow = v; }} options={[{ value: 'income', label: 'Income' }, { value: 'spending', label: 'Spending' }, { value: 'transfer', label: 'Moved' }]} />
      <Seg label="Direction" fill value={dir} onchange={(v) => { dir = v; }} options={[{ value: 'inflow', label: 'Money in' }, { value: 'outflow', label: 'Money out' }]} />
    {/if}
    <div class="look" aria-live="polite">
      {#if bad}<p class="t-row">{bad}</p>
      {:else if l}<dl><div><dt>Matches</dt><dd class="num">{count(l.matches)}</dd></div><div><dt>Changes</dt><dd class="num">{count(l.changes)}</dd></div><div><dt>Total</dt><dd class="num">{money(l.total, { cents: 'auto' })}</dd></div></dl>
        {#if l.changes}<MonthStrip data={l.months} height={96} color="var(--c-{category ? cat(category).family : 'money'})" label="Months it changes" /><ul>{#each l.preview.merchants.slice(0, 6) as m (m.key)}<li><span class="t-row">{m.name}</span><span class="t-meta num">×{count(m.count)}</span><span class="num">{money(m.total, { cents: 'auto' })}</span></li>{/each}{#if l.preview.merchants.length > 6}<li class="t-meta">{count(l.preview.merchants.length - 6)} more merchants</li>{/if}</ul>{/if}
        {#if l.preview.blocked.count}<p class="t-meta num">{l.preview.blocked.categories.map((b) => `${count(b.count)} ${b.count === 1 ? "stays" : "stay"} ${b.label}`).join(' · ')}</p>{/if}
      {:else if f}<dl><div><dt>Changes</dt><dd class="num">{count(f.count)}</dd></div><div><dt>Spending</dt><dd class="num">{f.spendingDelta ? money(f.spendingDelta, { sign: 'always' }) : '$0'}</dd></div><div><dt>Net</dt><dd class="num">{f.netDelta ? money(f.netDelta, { sign: 'always' }) : '$0'}</dd></div></dl>{#if f.count}<ul>{#each f.rows.slice(0, 6) as r (r.key)}<li><span class="t-row">{app.hidden && r.person ? '•••' : r.merchant}</span><span class="t-meta num">{r.date}</span><span class="num">{money(r.amount, { cents: true })}</span></li>{/each}</ul>{/if}
      {:else}<dl><div><dt>Matches</dt><dd class="num">–</dd></div><div><dt>Changes</dt><dd class="num">–</dd></div></dl>{/if}
    </div>
  </div>
  {#snippet foot()}<div class="ftr"><Btn kind="quiet" onclick={leave}>Cancel</Btn><Btn kind="primary" full disabled={!ok} onclick={make}>{ok && n ? `Add rule · ${count(n)}` : 'Add rule'}</Btn></div>{/snippet}
</Sheet>
<style>
  .ftr { display: flex; gap: 8px; }
  .f { display: grid; gap: 14px; grid-template-columns: minmax(0, 1fr); } .field { display: grid; gap: 5px; } .field input { min-height: 48px; padding: 0 14px; border: 0; border-radius: var(--r-m); background: var(--press); outline: none; font-size: 1.0625rem; font-weight: 580; } .field input:focus { outline: 2.5px solid var(--lamp-mark); outline-offset: 1px; } .field input::placeholder { color: var(--ink-2); opacity: 1; font-weight: 500; } .mono { font-family: ui-monospace, 'SF Mono', Menlo, monospace; font-size: .9375rem !important; }
  .sw { position: relative; display: flex; align-items: center; justify-content: space-between; min-height: 44px; margin: -6px 0; cursor: pointer; } .sw input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; margin: 0; cursor: pointer; } .s { width: 46px; height: 28px; border-radius: 99px; background: var(--line-2); position: relative; transition: background var(--t2); } .s::after { content: ''; position: absolute; width: 22px; height: 22px; left: 3px; top: 3px; border-radius: 99px; background: #fff; transition: translate var(--t3) var(--spring); box-shadow: 0 1px 3px rgb(0 0 0 / .25); } input:checked + .s { background: var(--lamp); } input:checked + .s::after { translate: 18px 0; } input:focus-visible + .s { outline: 2.5px solid var(--lamp-mark); outline-offset: 2px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; } .look { border-radius: var(--r-m); background: var(--sunk); padding: 12px 14px; display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); min-height: 72px; align-content: start; }
  dl { display: flex; gap: 22px; } dt { font-size: .8125rem; font-weight: 500; color: var(--ink-2); } dd { margin: 0; font-size: 1.125rem; font-weight: 650; } li { display: flex; align-items: baseline; gap: 8px; padding: 7px 0; font-weight: 600; font-size: .9375rem; } li + li { border-top: 1px solid var(--line); } li .num:last-child { margin-left: auto; }
</style>
