<script lang="ts">
  /** Rules: yours first, then the built-in ones in the order they are tried, then what counts as income or moved money. */
  import { onMount, untrack } from 'svelte';
  import { slide } from 'svelte/transition';
  import { flowName } from '@fm/data';
  import Page from '../../shell/Page.svelte';
  import Gate from '../Gate.svelte';
  import Section from '../../ui/Section.svelte';
  import Tile from '../../ui/Tile.svelte';
  import Btn from '../../ui/Btn.svelte';
  import State from '../../ui/State.svelte';
  import Icon from '../../glyph/Icon.svelte';
  import RuleInfo from '../review/RuleInfo.svelte';
  import RuleSheet from '../review/RuleSheet.svelte';
  import { categoryRules, ruleCat, ruleTitle, flowRules, type RuleRow, type FlowRow } from '../review/rules.svelte';
  import { app } from '../../lib/app.svelte';
  import { layout } from '../../lib/layout.svelte';
  import { nav } from '../../lib/nav.svelte';
  import { money, count } from '../../lib/fmt';
  let { arg }: { arg: string | null } = $props();
  let W = $state(400), sel = $state<string | null>(untrack(() => arg)), making = $state(untrack(() => arg === 'new'));
  onMount(() => { if (sel === 'new') { sel = null; nav.retarget(null); } });
  const ready = $derived(app.ok);
  const rules = $derived(ready ? categoryRules(app.s) : []), flows = $derived(ready ? flowRules(app.s) : []);
  let q = $state('');
  const hit = (text: string) => { const w = q.trim().toLowerCase(); return !w || text.toLowerCase().includes(w); };
  const mine = $derived(rules.filter((r) => r.mine && hit(ruleCat(r.category).label + ' ' + r.names.join(' ') + ' ' + r.words.join(' ')))), built = $derived(rules.filter((r) => !r.mine && hit(ruleCat(r.category).label + ' ' + r.names.join(' ') + ' ' + r.words.join(' '))));
  const money2 = $derived(flows.filter((f) => hit(flowName(f.flow) + ' ' + f.names.join(' ') + ' ' + f.words.join(' '))));
  /** One group per category: its rules in the order they are tried, and what they file together. */
  const groups = $derived.by(() => { const g = new Map<string, RuleRow[]>(); for (const r of built) { const a = g.get(r.category); if (a) a.push(r); else g.set(r.category, [r]); } return [...g].map(([key, list]) => ({ key, list, total: list.reduce((t, r) => t + r.total, 0), count: list.reduce((t, r) => t + r.count, 0) })).sort((a, b) => b.total - a.total); });
  const two = $derived(W >= 860 && layout.scale < 1.4);
  const fid = (f: FlowRow) => 'flow-' + f.id;
  const cur = $derived(rules.find((r) => String(r.id) === sel)), curF = $derived(flows.find((f) => fid(f) === sel));
  /** The biggest filer leads the panel until one is chosen. */
  const shown = $derived(two ? cur ?? (curF ? undefined : [...rules].sort((a, b) => b.total - a.total)[0]) : cur);
  const id = $derived(shown ? String(shown.id) : curF ? fid(curF) : null);
  function pick(k: string) { sel = sel === k && !two ? null : k; nav.retarget(sel); }
  const came = untrack(() => arg);
  $effect(() => { if (came) document.querySelector(`[data-rule="${came}"]`)?.scrollIntoView({ block: two ? 'center' : 'start' }); });
</script>
{#snippet actions()}{#if ready}<Btn kind={layout.desk ? 'primary' : 'tonal'} size="s" onclick={() => { making = true; }}>New rule</Btn>{/if}{/snippet}
{#snippet rrow(r: RuleRow, sub = false)}{@const k = String(r.id)}
  <div class="it" data-rule={k}><button class="row" class:on={two && id === k} aria-expanded={two ? undefined : sel === k} aria-current={two && id === k ? 'true' : undefined} onclick={() => pick(k)}><span class="lead" class:in={sub}>{#if sub && r.lead}<Tile node={r.category} size={32} open={false} mono name={r.lead} />{:else if sub}<Tile glyph="swap" family="money" size={32} />{:else}<Tile node={r.category} size={40} open={false} mono={!!r.lead && r.mine} name={r.lead || undefined} />{/if}</span><span class="mid"><span class="t-row wd">{r.names.slice(0, 3).join(', ')}</span>{#if r.more || !sub}<span class="t-meta">{[sub ? '' : ruleCat(r.category).label, r.more ? `${count(r.more)} more` : ''].filter(Boolean).join(' · ')}</span>{/if}</span><span class="fig"><span class="t-row num">{r.count ? money(r.total) : '–'}</span><span class="t-meta num">{r.count ? `×${count(r.count)}` : ''}</span></span></button>
    {#if !two && sel === k}<div class="open" transition:slide={{ duration: layout.reduced ? 0 : 220 }}><RuleInfo rule={r} /></div>{/if}</div>{/snippet}
{#snippet frow(f: FlowRow)}{@const k = fid(f)}
  <div class="it" data-rule={k}><button class="row" class:on={two && id === k} aria-expanded={two ? undefined : sel === k} aria-current={two && id === k ? 'true' : undefined} onclick={() => pick(k)}><Tile glyph={f.flow === 'income' ? 'income' : f.flow === 'spending' ? 'bag' : 'swap'} family="money" size={40} /><span class="mid"><span class="t-row wd">{ruleTitle(f)}</span><span class="t-meta">{flowName(f.flow)}</span></span><span class="fig"><span class="t-row num">{f.rows.length ? money(f.total) : '–'}</span><span class="t-meta num">{f.rows.length ? `×${count(f.rows.length)}` : ''}</span></span></button>
    {#if !two && sel === k}<div class="open" transition:slide={{ duration: layout.reduced ? 0 : 220 }}><RuleInfo flow={f} /></div>{/if}</div>{/snippet}
<Page id="rules" title="Rules" {actions}>
  <div bind:clientWidth={W}>{#if app.status === 'loading'}<Gate bare cols={2}>{''}</Gate>{:else}<Gate>
    <div class="rl" class:two>
      <div class="list">
        <label class="find"><Icon name="search" size={19} w={2.1} /><span class="sr">Search rules</span><input type="text" bind:value={q} placeholder="Search rules" autocomplete="off" spellcheck="false" />{#if q}<button aria-label="Clear" onclick={() => { q = ''; }}><Icon name="x" size={18} /></button>{/if}</label>
        {#if mine.length}<Section title="Yours" meta={count(mine.length)}>{#each mine as r (r.id)}{@render rrow(r)}{/each}</Section>{/if}
        {#if money2.length}<Section title="Money in and out" meta={count(money2.length)}>{#each money2 as f (f.id)}{@render frow(f)}{/each}</Section>{/if}
        {#if groups.length}<Section title="Built in" meta={count(built.length)}>{#each groups as g (g.key)}{#if g.list.length === 1}{@render rrow(g.list[0]!)}{:else}<div class="gp"><Tile node={g.key} size={40} open={false} /><span class="t-row">{ruleCat(g.key).label}</span><span class="fig"><span class="t-row num">{g.count ? money(g.total) : '–'}</span><span class="t-meta num">{g.count ? `×${count(g.count)}` : ''}</span></span></div>{#each g.list as r (r.id)}{@render rrow(r, true)}{/each}{/if}{/each}</Section>{/if}
        {#if !mine.length && !money2.length && !groups.length}<State compact icon="search" title="No rules match" action="Clear" onclick={() => { q = ''; }} />{/if}
      </div>
      {#if two && (shown || curF)}<aside class="panel" aria-label="Rule">{#key id}<RuleInfo rule={shown} flow={curF} head ondone={() => { sel = null; }} />{/key}</aside>{/if}
    </div>
  </Gate>{/if}</div>
</Page>
{#if making}<RuleSheet onclose={() => { making = false; }} onmade={(n) => { sel = String(n); }} />{/if}
<style>
  .rl, .list { display: grid; gap: 14px; grid-template-columns: minmax(0, 1fr); align-content: start; } .rl.two { grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 28px; align-items: start; }
  .find { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 0 4px 0 14px; border-radius: var(--r-m); background: var(--press); color: var(--ink-2); } .find:focus-within { outline: 2.5px solid var(--lamp-mark); outline-offset: 1px; } .find input { flex: 1; min-width: 0; height: 44px; border: 0; background: none; outline: none; color: var(--ink); font-weight: 550; } .find input::placeholder { color: var(--ink-2); opacity: 1; } .find button { width: 44px; height: 44px; display: grid; place-items: center; }
  .gp { display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 9px 16px 4px; } .it + .gp, .gp + .gp { border-top: 1px solid var(--line); } .lead { width: 40px; display: grid; place-items: center; flex: none; } .wd { overflow-wrap: anywhere; }
  .it + .it { position: relative; } .it + .it::before { content: ''; position: absolute; top: 0; left: 68px; right: 16px; height: 1px; background: var(--line); }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; width: 100%; min-height: 64px; padding: 9px 16px; text-align: left; } .row.on { background: var(--lamp-tint); } .row:focus-visible { outline-offset: -3px; border-radius: 16px; } .mid { flex: 1 1 8rem; min-width: 0; display: grid; } .mid .t-meta { overflow-wrap: anywhere; } .fig { display: grid; justify-items: end; margin-left: auto; }
  .open { padding: 6px 16px 18px; background: var(--sunk); } .panel { position: sticky; top: 44px; background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e1); padding: 20px 20px 8px; overflow: clip; }
  @media (hover: hover) { .row:hover:not(.on) { background: var(--sunk); } }
</style>
