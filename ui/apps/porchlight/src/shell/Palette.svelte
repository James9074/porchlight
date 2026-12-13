<script lang="ts">
  /** Search everything: places, accounts, categories, merchants, transactions, actions. On touch the field sits at the bottom, results grow up from it. */
  import { searchRows, accountList, billList, holdingsBySymbol, subscriptionList, CATEGORIES, spending } from '@fm/data';
  import { fuzzy, modal, toasts } from '@fm/kit';
  import { onMount } from 'svelte';
  import Icon from '../glyph/Icon.svelte';
  import Tile from '../ui/Tile.svelte';
  import type { IconName } from '../glyph/icons';
  import type { GlyphName } from '../glyph/glyphs';
  import { TABS } from './tabs';
  import { app } from '../lib/app.svelte';
  import { layout } from '../lib/layout.svelte';
  import { nav } from '../lib/nav.svelte';
  import { ui } from '../lib/ui.svelte';
  import { reveal } from '../lib/reveal';
  import { rec } from '../places/recurring/state.svelte';
  import { month } from '../lib/month.svelte';
  import { moveTitle } from '../lib/day';
  import { payee } from '../lib/payee';
  import { cat, rowCat, CARDISH, type Family } from '../lib/cats';
  import { money, txMoney, fmtDate, maskName, count } from '../lib/fmt';
  interface Hit { id: string; group: string; title: string; /** Other words that mean it. */ also?: string; sub?: string; right?: string; icon?: IconName; glyph?: GlyphName; family?: Family; open?: boolean; name?: string; mono?: boolean; key?: string; run: () => void; score: number }
  let q = $state(''), sel = $state(0), listEl = $state<HTMLElement>();
  const bottom = $derived(!layout.desk);
  const go = (fn: () => void) => () => { ui.palette = false; fn(); };
  /** Parts of the app by the words people use for them. [name, open, also, heading to bring into view] */
  const PARTS: [string, IconName, () => void, string, string?, string?][] = [
    ['Runway', 'clock', () => nav.open('plan'), 'how long money lasts run out burn', 'Runway', 'Plan'], ['Projection', 'line', () => nav.open('plan'), 'forecast future growth', 'Projection', 'Plan'],
    ['Idle cash', 'accounts', () => nav.open('plan'), 'cash yield interest spaxx money market savings rate', 'Cash', 'Plan'],
    ['Gains', 'spending', () => nav.open('investments'), 'gain loss unrealized cost basis', 'Gains', 'Investments'], ['Today', 'spending', () => { nav.go('accounts'); reveal(moveTitle()); }, 'what moved change today', undefined, 'Accounts'], ['Net worth', 'accounts', () => nav.go('accounts'), 'worth total', undefined, 'Accounts'],
    ['Subscriptions', 'recurring', () => { rec.tab = 'subs'; nav.go('recurring'); }, 'memberships plans', 'Subscriptions', 'Recurring'],  ['Archived accounts', 'archive', () => nav.go('accounts'), 'archive archived closed restore', 'Archived', 'Accounts'], ['Price changes', 'recurring', () => { rec.tab = 'subs'; nav.go('recurring'); }, 'price increase raised', 'Price changes', 'Recurring'], ['Paid from', 'recurring', () => { rec.tab = 'from'; nav.go('recurring'); }, 'coverage checking short', 'Paid from', 'Recurring'], ['Paydays', 'recurring', () => { rec.tab = 'from'; nav.go('recurring'); }, 'paycheck salary', 'Paydays', 'Recurring'], ['Card balances', 'recurring', () => { rec.tab = 'from'; nav.go('recurring'); }, 'credit cards owed', 'Cards', 'Recurring'],
    ['Copies', 'archive', () => nav.open('health'), 'duplicates duplicate accounts', 'Copies', 'Data health'], ['Biggest purchases', 'spending', () => nav.go('spending'), 'largest top', 'Biggest', 'Spending'],
  ];
  const parts = PARTS.map(([title, icon, run, also, head, sub]): Hit => ({ id: 'p' + title, group: 'Go to', title, icon, also, sub, score: 0, run: () => { ui.palette = false; run(); if (head) reveal(head); } }));
  const ALSO: Record<string, string> = { 'Hide amounts': 'privacy private mask blur', 'Show amounts': 'privacy private mask unhide', 'Light theme': 'appearance day', 'Dark theme': 'appearance night', 'System theme': 'appearance auto', Preferences: 'settings options privacy theme', 'Add property': 'home car asset', 'Sync now': 'banks update', Refresh: 'reload update', 'New rule': 'always category' };
  const fixed = $derived.by((): Hit[] => {
    const P = (title: string, icon: IconName, run: () => void, key?: string, extra = ''): Hit => ({ id: 'g' + title, group: 'Go to', title, icon, run: go(run), key, score: 0, sub: extra || undefined });
    return [
      ...TABS.map((t) => ({ ...P(t.label, t.icon, () => nav.go(t.place), 'G ' + t.key), also: t.place === 'recurring' ? 'bills upcoming due calendar paydays' : t.place === 'spending' ? 'budget categories' : t.place === 'accounts' ? 'balances net worth' : '' })),
      { ...P('Review', 'check', () => nav.open('review'), 'G V'), also: 'to review tidy uncategorized categorize' }, P('Cash flow', 'repeat', () => nav.open('cashflow')), P('Investments', 'spending', () => nav.open('investments')), P('Plan', 'clock', () => nav.open('plan')), P('Rules', 'filter', () => nav.open('rules')), { ...P('Data health', 'alert', () => nav.open('health')), also: 'feeds connections sync broken stale' },
      P('Questions', 'info', () => nav.open('review', 'questions')), P('Misfiled', 'undo', () => nav.open('review', 'misfiled')), P('File in bulk', 'archive', () => nav.open('review', 'bulk')),
      ...([['Add property', 'plus', () => { nav.go('accounts'); ui.addAsset = true; }], ['New rule', 'plus', () => nav.open('rules', 'new')], ['Refresh', 'sync', () => void app.refresh(), '⇧R'], ['Sync now', 'sync', () => void app.sync()], [app.hidden ? 'Show amounts' : 'Hide amounts', app.hidden ? 'eye' : 'eyeOff', () => app.setHidden(!app.hidden), 'M'], ['Light theme', 'sun', () => app.setTheme('light')], ['Dark theme', 'moon', () => app.setTheme('dark')], ['System theme', 'auto', () => app.setTheme('system')], ['Undo', 'undo', () => { if (!toasts.undoLast()) toasts.show('Nothing to undo'); }, 'Z'], ['Preferences', 'sliders', () => { ui.prefs = true; }, ','], ['Keyboard shortcuts', 'keyboard', () => { ui.keys = true; }, '?']] as [string, IconName, () => void, string?][]).map(([title, icon, run, key]): Hit => ({ id: 'a' + title, group: 'Do', title, icon, key, also: ALSO[title], run: go(run), score: 0 })),
    ];
  });
  const places = $derived.by((): Hit[] => {
    if (app.status !== 'ready') return [];
    const house = accountList(app.s).find((a) => a.group === 'home');
    return [
      ...(house ? [{ id: 'phome', group: 'Go to', title: 'Home value', icon: 'pencil' as const, also: 'home house property value zestimate mortgage edit value', sub: 'Accounts', run: go(() => nav.open('account', house.key)), score: 0 }] : []),
      ...accountList(app.s).map((a): Hit => ({ id: 'acc' + a.key, group: 'Accounts', title: a.name.full, sub: a.name.sub, right: (a.group === 'home' ? '≈' : '') + money(a.value), icon: 'accounts', run: go(() => nav.open('account', a.key)), score: 0 })),
      ...holdingsBySymbol(app.s).map((h): Hit => ({ id: 'hold' + h.symbol, group: 'Holdings', title: h.label, sub: h.symbol === h.label ? undefined : h.symbol, right: money(h.value), icon: 'line', run: go(() => nav.open('investments', h.symbol)), score: 0 })),
      ...CATEGORIES.filter((c) => c.key !== 'transfer').map((c): Hit => { const k = cat(c.key); return { id: 'cat' + c.key, group: 'Categories', title: k.label, glyph: k.glyph, family: k.family, open: k.open, run: go(() => nav.open('category', c.key)), score: 0 }; }),
    ];
  });
  /** Bills and subscriptions by the names they carry on screen, and by who is paid. */
  const dues = $derived.by((): Hit[] => {
    if (!app.ok) return [];
    const subs = subscriptionList(app.s), seen = new Set<string>(), out: Hit[] = [];
    for (const x of subs.active) { seen.add(x.id); const c = cat(x.category ?? 'subscriptions'); out.push({ id: 'sub' + x.id, group: 'Bills', title: x.name, also: `subscription membership ${x.label}`, sub: `Subscription${x.nextDate && x.nextDate >= app.today ? ', ' + fmtDate(x.nextDate) : ''}`, right: money(x.monthly, { cents: true }), glyph: c.open ? 'subs' : c.glyph, family: c.open ? 'fun' : c.family, mono: true, name: x.name, run: go(() => nav.show('sub', x.id)), score: 0 }); }
    for (const b of billList(app.s)) { if (b.minor || b.subscriptionId || seen.has(b.id)) continue; const n = spending(app.s).rows({ merchant: b.merchantKey, limit: 1 })[0]?.node ?? null, c = cat(b.id === 'rent' ? 'rent' : n); out.push({ id: 'bill' + b.id, group: 'Bills', title: b.name, also: `bill payment loan ${b.detail} ${spending(app.s).merchant(b.merchantKey, '12m')?.name ?? ''}`, sub: [b.detail && b.detail !== b.name ? b.detail : '', b.next ? fmtDate(b.next.date) : ''].filter(Boolean).join(' · ') || 'Bill', right: (b.steady ? '' : '≈') + money(b.amount, { cents: true }), glyph: c.open ? 'calendar' : c.glyph, family: c.open ? 'money' : c.family, run: go(() => nav.show('bill', b.id)), score: 0 }); }
    return out;
  });
  const monthHits = $derived(!app.ok ? [] : [...month.all].reverse().map((m): Hit => ({ id: 'mon' + m, group: 'Months', title: fmtDate(m + '-01', 'mylong'), sub: 'Spending', right: money(spending(app.s).month(m)?.spending ?? 0), icon: 'spending', run: go(() => { month.value = m; nav.go('spending'); }), score: 0 })));
  const merchants = $derived(app.status === 'ready' ? spending(app.s).merchants('12m') : []);
  const hits = $derived.by((): Hit[] => {
    const t = q.trim();
    if (!t) return fixed.filter((h) => h.group === 'Go to').slice(0, 12).concat(fixed.filter((h) => h.id === 'aRefresh' || h.id === 'aHide amounts' || h.id === 'aShow amounts'));
    /** The words typed start words of it (in any order), or it is one slip away from the title. */
    const wq = t.toLowerCase().split(/\s+/), pre = (text: string) => { const ws = text.toLowerCase().split(/[^\p{L}\p{N}+]+/u); return wq.every((x) => ws.some((y) => y.startsWith(x))); };
    const f = (h: Hit): Hit | null => { const lead = h.title.toLowerCase().startsWith(t.toLowerCase()); if (lead) return { ...h, score: 100 - h.title.length * .1 + (h.group === 'Go to' ? 10 : 0) }; if (pre(h.title)) return { ...h, score: 70 + (h.group === 'Go to' ? 10 : 0) }; if (h.also && pre(h.also)) return { ...h, score: h.also.toLowerCase().split(/\s+/).includes(t.toLowerCase()) ? 85 : 62 }; if (h.also && pre(h.title + ' ' + h.also)) { const ws = (h.title + ' ' + h.also).toLowerCase().split(/[^\p{L}\p{N}+]+/u); return { ...h, score: 60 + (wq.every((x) => ws.includes(x)) ? 8 : 0) }; } if (h.sub && h.group !== 'Merchants' && pre(h.sub) && t.length > 2) return { ...h, score: 40 }; if (t.length < 4) return null; const m = fuzzy(t, h.title); return m && m.score > 18 && h.title[0]!.toLowerCase() === t[0]!.toLowerCase() ? { ...h, score: Math.min(30, m.score) } : null; };
    const pick = (xs: Hit[], n: number) => xs.map(f).filter((x): x is Hit => !!x).sort((a, b) => b.score - a.score).slice(0, n);
    const ms = merchants.map((m): Hit => { const k = cat(m.nodes[0]?.key ?? 'uncategorized'); return { id: 'm' + m.key, group: 'Merchants', title: payee(app.s, m.key, m.name), also: m.name, sub: `${count(m.count)} in 12 months`, right: money(m.total), glyph: CARDISH.test(m.name) ? 'card' : k.glyph, family: k.family, open: k.open, name: CARDISH.test(m.name) ? undefined : m.name, run: go(() => nav.show('merchant', m.key)), score: 0 }; });
    const rs = searchRows(app.s, t, { scope: 'all', limit: 40 });
    const tx = rs.rows.slice(0, 8).map((r): Hit => { const c = rowCat(r); return { id: 't' + r.key, group: 'Transactions', title: maskName(r.merchant, r.person), sub: `${fmtDate(r.date, r.date.slice(0, 4) === app.today.slice(0, 4) ? 'md' : 'mdy')} · ${c.label}`, right: txMoney(r.amount), glyph: c.glyph, family: c.family, open: c.open, name: c.key === 'uncategorized' ? r.merchant : undefined, run: go(() => nav.show('tx', r.key)), score: 0 }; });
    const all = [...pick([...fixed, ...parts, ...places], 7), ...pick(dues, 4), ...pick(monthHits, 2), ...pick(ms, 4)].sort((a, b) => b.score - a.score);
    if (tx.length) all.push(...tx); if (rs.count > 1) all.push({ id: 'allrows', group: 'Transactions', title: `All ${count(rs.count)} matching`, right: rs.out ? money(rs.out) : undefined, icon: 'search', run: go(() => { app.query = t; nav.go('transactions'); }), score: 0 });
    return all;
  });
  $effect(() => { void q; sel = 0; });
  const grouped = $derived.by(() => { const g: { name: string; items: { h: Hit; i: number }[] }[] = []; hits.forEach((h, i) => { let b = g.find((x) => x.name === h.group); if (!b) g.push((b = { name: h.group, items: [] })); b.items.push({ h, i }); }); return g; });
  const order = $derived(grouped.flatMap((g) => g.items.map((x) => x.i)));
  function key(e: KeyboardEvent) {
    const d = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
    if (d) { e.preventDefault(); const k = (order.indexOf(sel) + d + order.length) % order.length; sel = order[k] ?? 0; requestAnimationFrame(() => listEl?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' })); }
    else if (e.key === 'Enter') { e.preventDefault(); hits[sel]?.run(); }
  }
  onMount(() => { if (bottom) requestAnimationFrame(() => listEl?.scrollTo({ top: 0 })); return nav.layer(() => { ui.palette = false; }); });
</script>
<div class="host {layout.cls}" class:bottom style="--kb:{layout.kb}px">
  <div class="scrim" onclick={() => { ui.palette = false; }} aria-hidden="true"></div>
  <div class="pal" role="dialog" aria-modal="true" aria-label="Search" tabindex="-1" use:modal={{ onclose: () => { ui.palette = false; }, initial: 'input', inertRoot: '#shell' }}>
    <div class="field"><Icon name="search" size={20} w={2.1} /><input type="text" inputmode="search" enterkeyhint="go" placeholder="Search" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="pal-list" aria-activedescendant={hits[sel] ? 'pal-' + sel : undefined} autocomplete="off" spellcheck="false" bind:value={q} onkeydown={key} />
      {#if q}<button aria-label="Clear" onclick={() => { q = ''; }}><Icon name="x" size={19} /></button>{:else if layout.desk}<kbd>Esc</kbd>{:else}<button aria-label="Close search" onclick={() => { ui.palette = false; }}><Icon name="chevD" size={21} /></button>{/if}</div>
    <div class="list scroll" id="pal-list" role="listbox" aria-label="Results" tabindex="-1" bind:this={listEl}>
      {#each grouped as g (g.name)}
        <div role="group" aria-label={g.name}>
        <div class="gh t-meta" aria-hidden="true">{g.name}</div>
        {#each g.items as { h, i } (h.id)}
          <div class="hit" class:sel={i === sel} id="pal-{i}" role="option" aria-selected={i === sel} tabindex="-1" onclick={h.run} onkeydown={() => {}} onpointermove={(e) => { if (e.pointerType === 'mouse' && sel !== i) sel = i; }}>
            {#if h.glyph}<Tile glyph={h.glyph} family={h.family} open={h.open} mono={h.mono} name={(h.open || h.mono) && !app.hidden ? h.name : undefined} size={36} />{:else if h.icon}<span class="ic"><Icon name={h.icon} size={20} /></span>{/if}
            <span class="tx"><span class="t-row">{h.title}</span>{#if h.sub}<span class="t-meta">{h.sub}</span>{/if}</span>
            {#if h.right}<span class="num r">{h.right}</span>{/if}{#if h.key && layout.desk}<kbd>{h.key}</kbd>{/if}
          </div>
        {/each}
        </div>
      {/each}
      {#if !hits.length}<p class="none t-row">Nothing for “{q}”</p>{/if}
    </div>
  </div>
</div>
<style>
  .host { position: fixed; inset: 0; z-index: 70; } .scrim { position: absolute; inset: 0; background: var(--scrim); animation: f var(--t2) linear; } @keyframes f { from { opacity: 0; } }
  .pal { position: absolute; display: flex; flex-direction: column; left: 50%; top: min(calc(14 * var(--vh)), 150px); width: min(640px, calc(calc(100 * var(--vw)) - 32px)); margin-left: max(-320px, calc(calc(-50 * var(--vw)) + 16px)); max-height: min(620px, calc(72 * var(--vh))); background: var(--surface); border-radius: var(--r-l); box-shadow: var(--e2); overflow: clip; outline: none; animation: p var(--t3) var(--spring); } @keyframes p { from { translate: 0 -8px; scale: .985; opacity: 0; } }
  .bottom .pal { left: 0; right: 0; top: auto; bottom: var(--kb); width: auto; margin: 0; max-height: none; height: calc(100% - var(--kb) - max(14px, env(safe-area-inset-top, 0px))); border-radius: 24px 24px 0 0; flex-direction: column-reverse; animation-name: up; padding-bottom: env(safe-area-inset-bottom, 0px); } @keyframes up { from { translate: 0 40px; opacity: 0; } }
  .split.bottom .pal { right: calc(50% + 12px); border-radius: 0 24px 0 0; }
  .field { display: flex; align-items: center; gap: 12px; padding: 0 18px; min-height: 58px; flex: none; color: var(--ink-2); box-shadow: 0 1px 0 var(--line); } .bottom .field { margin: 8px 12px 12px; min-height: 52px; border-radius: 16px; background: var(--press); box-shadow: none; padding: 0 4px 0 16px; }
  .field input { flex: 1; min-width: 0; height: 52px; border: 0; background: none; outline: none; color: var(--ink); font-size: 1.0625rem; font-weight: 560; } .field input::placeholder { color: var(--ink-2); opacity: 1; } .field button { width: 44px; height: 44px; display: grid; place-items: center; border-radius: 14px; }
  .list { flex: 1; min-height: 0; padding: 4px 8px 10px; } .bottom .list { padding-top: 12px; display: flex; flex-direction: column; } .bottom .list > :global(:first-child) { margin-top: auto; }
  .gh { padding: 12px 12px 4px; font-weight: 620; }
  .hit { display: flex; align-items: center; gap: 12px; min-height: 48px; padding: 5px 12px; border-radius: 14px; cursor: pointer; } .hit.sel { background: var(--press); }
  @media (pointer: coarse) { .hit.sel { background: none; } .hit:active { background: var(--press); } }
  .ic { width: 36px; height: 36px; border-radius: 12px; display: grid; place-items: center; background: var(--press); color: var(--ink-2); flex: none; } @media (pointer: fine) { .hit.sel .ic { background: var(--surface); } }
  .tx { flex: 1; min-width: 0; display: grid; } .r { font-weight: 600; font-size: .9375rem; } kbd { font: 600 .75rem/1 var(--font); color: var(--ink-3); }
  .none { padding: 40px 12px; text-align: center; }
</style>
