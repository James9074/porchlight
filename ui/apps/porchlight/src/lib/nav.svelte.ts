/**
 * Where we are, in three layers on one hash router.
 *   place  a tab:            #home #transactions #spending #recurring #accounts
 *   page   pushed on a tab:  #category-dining #account-fid-3 #plan #review …
 *   detail the thing in hand: #tx-simplefin-12 #merchant-harbor-grocer #day-YYYY-MM-DD …
 * A detail keeps the place and page under it; Back closes it.
 */
export const PLACES = ['home', 'transactions', 'spending', 'recurring', 'accounts'] as const;
export type Place = (typeof PLACES)[number];
export const PAGES = ['category', 'cashflow', 'account', 'investments', 'plan', 'review', 'rules', 'health'] as const;
export type Page = (typeof PAGES)[number];
export const DETAILS = ['tx', 'merchant', 'bill', 'sub', 'day'] as const;
export type DetailKind = (typeof DETAILS)[number];
export interface PageAt { page: Page; arg: string | null; /** Stays the same while the page only changes what it shows. */ id: string }
export interface DetailAt { kind: DetailKind; arg: string }
/** The tab a page or detail belongs to when it is opened cold. */
const OWNER: Record<Page | DetailKind, Place> = { category: 'spending', cashflow: 'spending', account: 'accounts', investments: 'accounts', plan: 'accounts', review: 'transactions', rules: 'transactions', health: 'accounts', tx: 'transactions', merchant: 'transactions', bill: 'recurring', sub: 'recurring', day: 'transactions' };
/** Pages that belong to a tab even when opened from another (list–detail needs its list). */
const STICK = new Set<Page>(['category', 'cashflow', 'account', 'investments', 'plan', 'review', 'rules', 'health']);

/** Keys to hash-safe text and back. Letters, digits and hyphens only. */
export const enc = (key: string): string => key.replace(/_/g, '--').replace(/[:/.]/g, '-');
export const dec = <T extends string>(arg: string | null, keys: Iterable<T>): T | null => { if (!arg) return null; for (const k of keys) if (enc(k) === arg) return k; return null; };
/** tx hash arg → ledger key: "simplefin-12" → "simplefin:12". */
export const txKey = (arg: string): string => arg.replace(/-/g, ':');

/** Everything on screen: what Back returns to. */
export interface At { place: Place; page: PageAt | null; detail: DetailAt | null }
/** One browser history entry: what it showed, and how it got there. */
interface Entry { at: At; trail: At[]; through: DetailAt[] }
const ROUTES: readonly string[] = [...PLACES, ...PAGES, ...DETAILS];
/** Meaningless without an argument. */
const NEEDS = new Set<string>(['category', 'account', ...DETAILS]);
function parse(): { name: string; arg: string | null } {
  let h = ''; try { h = decodeURIComponent(location.hash.replace(/^#/, '')); } catch { h = ''; }
  const base = ROUTES.includes(h) ? h : ROUTES.filter((r) => h.startsWith(r + '-')).sort((a, b) => b.length - a.length)[0];
  return { name: base ?? 'home', arg: base && base !== h ? h.slice(base.length + 1) : null };
}
const href = (name: string, arg?: string | null): string => '#' + name + (arg ? '-' + arg : '');
const hashOf = (a: At): string => (a.detail ? href(a.detail.kind, a.detail.arg) : a.page ? href(a.page.page, a.page.arg) : href(a.place));
const sameAt = (a: At, b: At): boolean => a.place === b.place && hashOf(a) === hashOf(b) && (a.page?.page ?? '') === (b.page?.page ?? '') && (a.page?.arg ?? '') === (b.page?.arg ?? '');
/** Where the last move started: the tabs, the list, the page, or the thing in hand. Anything else (search, keys) starts where we are. */
let picked: { at: number; el: Element | null } = { at: -1e9, el: null };
addEventListener('click', (e) => {
  picked = { at: performance.now(), el: e.target as Element | null };
  // A link pressed inside a sheet takes the sheet's place in the history, so Back never lands on an empty step.
  if (!depthNow() || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = (e.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href^="#"]'); if (a) { e.preventDefault(); location.replace(a.getAttribute('href')!); }
}, true);
/** How many layers (sheets, search, selection) the current history entry stands for. */
const depthNow = (): number => Number((history.state as { o?: number } | null)?.o ?? 0) || 0;
interface Layer { close: () => void }
const origin = (): 'tabs' | 'list' | 'detail' | 'here' => { const e = performance.now() - picked.at < 120 ? picked.el : null; return !e ? 'here' : e.closest('nav') ? 'tabs' : e.closest('.detail') ? 'detail' : e.closest('.A') ? 'list' : 'here'; };

class Nav {
  place = $state<Place>('home');
  page = $state.raw<PageAt | null>(null);
  detail = $state.raw<DetailAt | null>(null);
  /** Details this one was reached through, oldest first. */
  through = $state.raw<DetailAt[]>([]);
  /** Which way the last move went, for the push transition. */
  dir = $state<1 | -1>(1);
  /** Bumped when the active tab is pressed again: scroll to top. */
  again = $state(0);
  /** The last move went back to something seen before. */
  returning = false;
  /** Set while a list is being scanned by key: the opened detail leaves focus in the list. */
  quiet = false;
  private depth = 0;
  private trail: At[] = [];
  /** Our view of the browser's history. Going back to something that is already below goes back, so the stack never grows on close. */
  private stack: Entry[] = [];
  private idx = 0;
  /** Waiting for the browser to finish a history move we started. */
  private moving = 0;
  private queue: string | null = null;
  /** What Back closes before it goes anywhere, newest last. Each stands on its own history entry with the same address. */
  private layers: Layer[] = [];
  private own = 0; private due = 0; private skip = false;
  constructor() {
    this.idx = Number((history.state as { i?: number } | null)?.i ?? 0) || 0;
    const o = depthNow();
    this.read(); this.mark();
    addEventListener('popstate', () => this.popped());
    addEventListener('hashchange', () => this.heard());
    // Reloaded with a sheet up: its entry is spent.
    if (o) { history.replaceState({ i: this.idx, o }, '', location.hash); this.settle(); }
  }
  /** Something opened over the screen. Returns what to call when it is gone. */
  layer(close: () => void): () => void {
    const l: Layer = { close }; this.layers.push(l); this.settle();
    return () => { const i = this.layers.indexOf(l); if (i >= 0) { this.layers.splice(i, 1); this.settle(); } };
  }
  /** Bring the history to as many entries as there are layers. Batched: one layer replacing another is no move. */
  private settle() { clearTimeout(this.due); this.due = window.setTimeout(() => {
    if (this.own || this.moving) { this.settle(); return; }
    let n = depthNow(); const want = this.layers.length;
    if (n < want) while (n < want) history.pushState({ i: this.idx, o: ++n }, '', location.hash);
    else if (n > want) { this.own = window.setTimeout(() => { this.own = 0; this.flush(); }, 600); history.go(want - n); }
  }, 0); }
  private flush() { const q = this.queue; this.queue = null; if (q !== null && q !== location.hash) location.hash = q; }
  private popped() {
    if (this.moving) return;
    const st = history.state as { i?: number; o?: number } | null, here = st?.i === this.idx;
    if (this.own) {
      clearTimeout(this.own); this.own = 0;
      // The address moved on while the sheet was up.
      if (here && location.hash !== hashOf(this.at)) { history.replaceState(st, '', hashOf(this.at)); this.skip = true; setTimeout(() => { this.skip = false; }, 60); }
      this.flush(); this.settle(); return;
    }
    if (!here) return;
    const n = depthNow();
    if (n < this.layers.length) for (const l of this.layers.splice(n).reverse()) l.close(); else if (n > this.layers.length) this.settle();
  }
  private get at(): At { return { place: this.place, page: this.page, detail: this.detail }; }
  private mark(hash = location.hash || href(this.place)) { history.replaceState(depthNow() && (history.state as { i?: number }).i === this.idx ? { i: this.idx, o: depthNow() } : { i: this.idx }, '', hash); this.stack[this.idx] = { at: this.at, trail: this.trail, through: this.through }; this.stack.length = this.idx + 1; }
  private heard() {
    if (this.skip) { this.skip = false; return; }
    const open = this.layers.length && !this.moving ? this.layers.splice(0) : [];
    for (const l of open.reverse()) l.close();
    const i = (history.state as { i?: number } | null)?.i;
    if (this.moving) { clearTimeout(this.moving); this.moving = 0; if (typeof i === 'number') this.idx = i; this.flush(); return; }
    if (typeof i === 'number') {
      // Browser Back or Forward: exactly what was there.
      const e = this.stack[i], back = i < this.idx; this.idx = i; this.returning = back;
      if (e && hashOf(e.at) === (location.hash || href('home'))) { this.dir = back ? -1 : 1; this.trail = e.trail; this.through = e.through; this.place = e.at.place; this.page = e.at.page; this.detail = e.at.detail; return; }
      this.read(); history.replaceState({ i }, '', location.hash); this.stack[i] = { at: this.at, trail: this.trail, through: this.through }; return;
    }
    this.returning = false; this.idx++; this.read(); this.mark();
  }
  private read() {
    let { name, arg } = parse();
    if (NEEDS.has(name) && !arg) { name = OWNER[name as Page | DetailKind]; arg = null; history.replaceState(history.state, '', href(name)); }
    const was = this.at, cold = this.depth === 0, from = origin();
    // Where Back would go: however we got there, it is going back.
    const top = this.trail.at(-1), end = top?.detail ?? (top?.page ? { kind: top.page.page as string, arg: top.page.arg ?? '' } : null);
    if (top && end && this.page && !this.detail && end.kind === name && end.arg === (arg ?? '')) { this.trail = this.trail.slice(0, -1); this.dir = -1; this.place = top.place; this.page = top.page; this.detail = top.detail; return; }
    if ((PLACES as readonly string[]).includes(name)) { this.dir = this.page ? -1 : 1; this.place = name as Place; this.page = null; this.detail = null; this.trail = []; this.through = []; }
    else if ((PAGES as readonly string[]).includes(name)) {
      const p = name as Page; this.dir = this.detail ? -1 : 1;
      if (cold || STICK.has(p)) this.place = OWNER[p];
      // Going back to the page under a detail is not a move. A pick from the list, the tabs or a sibling page starts over or replaces.
      const same = was.page?.page === p;
      if (same && was.detail && was.page?.arg === arg) { /* the detail closed */ }
      else if (cold || from === 'tabs') this.trail = [];
      else if (from === 'list' && was.page && !same) this.trail = [];
      else if (!same || was.detail) { if (was.page || was.detail || was.place !== this.place) this.trail = [...this.trail, was].slice(-12); }
      this.page = { page: p, arg, id: p + (arg ?? '') }; this.detail = null; this.through = [];
    } else {
      const k = name as DetailKind, now: DetailAt = { kind: k, arg: arg ?? '' };
      if (cold) { this.place = OWNER[k]; this.page = null; }
      const prev = this.through.at(-1);
      if (from !== 'detail' || !was.detail) { if (!was.detail || from === 'list') this.through = []; }
      else if (prev && prev.kind === now.kind && prev.arg === now.arg) this.through = this.through.slice(0, -1);
      else if (was.detail.kind !== k) this.through = [...this.through, was.detail].slice(-8);
      this.detail = now;
    }
    this.depth++;
  }
  private to(name: string, arg?: string | null) { const h = href(name, arg); if (this.moving || this.own) { this.queue = h; return; } if (h !== location.hash) { if (depthNow()) location.replace(h); else location.hash = h; } }
  go(place: Place) { if (this.place === place && !this.page && !this.detail) { this.again++; return; } this.to(place); }
  open(page: Page, arg?: string | null) { this.to(page, arg ? enc(arg) : null); }
  show(kind: DetailKind, arg: string) {
    // A list scanned with J/K replaces the open detail instead of stacking history.
    const h = href(kind, enc(arg));
    if (this.detail?.kind === kind) { if (this.moving || h === location.hash) return; history.replaceState(history.state, '', h); this.read(); this.mark(h); } else this.to(kind, enc(arg));
  }
  /** The open page now shows something else (a pile, a holding, a rule): the address follows, the page stays. */
  retarget(arg: string | null) { if (!this.page) return; this.page = { ...this.page, arg: arg ? enc(arg) : null }; if (!this.detail) this.mark(hashOf(this.at)); }
  /** Return to something seen before: through the browser's history when it is there, in place when it is not. */
  private put(at: At) {
    let j = this.idx - 1; while (j >= 0 && this.stack[j] && !sameAt(this.stack[j]!.at, at)) j--;
    const e = j >= 0 ? this.stack[j] : undefined, n = this.idx - j + depthNow();
    this.dir = -1; this.returning = true; this.place = at.place; this.page = at.page; this.detail = at.detail;
    if (e && !this.moving && !this.own) { this.trail = e.trail; this.through = e.through; this.idx = j; this.moving = window.setTimeout(() => { this.moving = 0; }, 600); history.go(-n); }
    else this.mark(hashOf(at));
  }
  closeDetail() { if (!this.detail) return; this.through = []; this.put({ place: this.place, page: this.page, detail: null }); }
  /** One step back inside the thing in hand. */
  backDetail() { const d = this.through.at(-1); if (!d) { this.closeDetail(); return; } this.through = this.through.slice(0, -1); this.put({ place: this.place, page: this.page, detail: d }); }
  back() {
    if (this.detail) { this.closeDetail(); return; }
    if (!this.page) return;
    const t = this.trail.at(-1); this.trail = this.trail.slice(0, -1);
    this.put(t ?? { place: this.place, page: null, detail: null });
  }
  isDetail(kind: DetailKind, key: string) { return this.detail?.kind === kind && this.detail.arg === enc(key); }
  href(name: string, arg?: string | null) { return href(name, arg ? enc(arg) : null); }
}
export const nav = new Nav();
