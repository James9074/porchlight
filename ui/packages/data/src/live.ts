/**
 * The model fed by /api. Reads: boot, prices every minute, everything on focus, what a change touched. Writes: one serial queue,
 * applied at once, rolled back when they fail, taken back by their real inverse. Any request may be sent again when its answer is
 * lost, and is never carried out twice.
 *
 *   const server = new LiveServer();
 *   await server.boot();               // throws when the core answers are missing; call again to retry
 *   server.start();                    // refresh while the page is visible
 *   server.onSave((e) => …);           // pending / saved / failed (with retry) / undone
 *   server.subscribe((topic) => …);    // "data", "day", "connection" and the topics of changes
 *
 * An answer to a read that began before a change was made or saved never replaces it: it is dropped and read again.
 */
import { PACE } from './config';
import { etDay } from './canon-base';
import { addDays, toDate } from './format';
import { market, type MarketPhase } from './market';
import { burnKey, emptyData, growthKey, growthWindows, historyKey, K, tickerKey } from './keys';
import { canonicalSymbol, merchant, useHoldings, useMerchantHints } from './names';
import { ApiError, DELETED, FinanceServer, GoneError, labelled, SyncGuardError, type Back, type Change, type Redo, type Connectivity, type Req, type SaveEvent, type Send, type SyncResult, type Undo } from './server';
import type * as T from './types';

export interface LiveOptions {
  base?: string;
  fetch?: typeof fetch;
  now?: () => number;
  /** Whether the page can be seen. */
  visible?: () => boolean;
  /** Where the page listens for focus, visibility and network changes. */
  events?: Pick<EventTarget, 'addEventListener' | 'removeEventListener'>[];
  /** Called once when the session has ended. Default: go to the sign-in page and come back here. */
  onSignedOut?: (loginUrl: string) => void;
  /** How long first paint waits for prices once everything else is in. */
  graceMs?: number;
  /** Where edits wait for a sign-in that came between (sessionStorage). */
  store?: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null;
}
export type LiveStatus = 'loading' | 'ready' | 'error';
type Commit = () => void;
interface Entry {
  c: Change; id: number;
  /** Takes it off the screen; null while it is not on it. */
  back: Back | null;
  /** Puts it on again where it stood, after an undo that was refused. */
  redo?: Redo | void;
  state: 'queued' | 'sending' | 'saved' | 'failed' | 'undone'; answers: any[];
  /** One per step, the same at every try. */
  keys: string[];
  undoWanted: boolean;
  /** Keeps the inverse's turn while the change itself is still on its way: what is done after the Undo comes after it. */
  turn?: Job;
  /** The step after the last answer may have been carried out. */
  unsure: boolean;
}
/** Everything a change rewrites here or on the server: an answer that began earlier is out of date. */
const guard = (s: Send): string[] => [...new Set([...s.touches, ...s.refetch])];
interface Job { touches: string[]; run: () => Promise<void>; entry?: Entry; label?: string; afterSync?: boolean; /** What it still has to send. */ rest?: () => { list: (() => Req | null)[] | null; done: number; keys: string[] }; /** Sent as the page went. */ flushed?: boolean }
/** An edit that could not be sent before a sign-in. Null: its requests were not known yet. */
interface Unsent { label: string; reqs: (Req & { key: string })[] | null }
const UNSENT = 'fm:unsent';
/** A request that must not be carried out twice: an add would add again, and a delete could meet a newer row that was given the id. */
const keyed = (r: Req): boolean => r.method === 'POST' || r.method === 'DELETE';
/** Waits before a request without an answer is sent again, ms. */
const AGAIN = [600, 1800] as const;
/** Longest body a browser sends while a page goes away. */
const KEEPALIVE_MAX = 60_000;
const newKey = (): string => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`;
/** How long first paint waits for the household's own shop names, ms. */
const HINTS_MS = 2000;
/** Oldest quote to keep when the service stops answering, ms. */
const QUOTE_MAX_MS = 15 * 60_000;
/** Past windows of /growth that the nightly job may still rewrite. */
const SETTLED_DAYS = 15;

const RANGES = ['7d', '30d', '6m'] as const, LEDGER_LIMIT = 10000, TX_LIMIT = 2000, ACT_LIMIT = 5000;
/** Answers that may wait for a quote service; the rest is worked out from the database. Each kind has a few requests at a time: the server has one core for all of them, and many at once take longer than one after another. */
const MARKET = /^\/(intraday|accounts-change|ticker\/|cash-drag|projection|snaptrade\/)/, AT_ONCE = { data: 3, market: 4 } as const;
const midOf = (a: string, b: string): string => { const x = toDate(a).getTime(); return new Date(x + Math.floor((toDate(b).getTime() - x) / 2 / 86400000) * 86400000).toISOString().slice(0, 10); };
const detail = (j: any): string | null => { const d = j?.detail; return typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => x?.msg ?? '').filter(Boolean).join('; ') || null : null; };
const byDesc = <X>(f: (x: X) => string) => (a: X, b: X) => (f(a) < f(b) ? 1 : f(a) > f(b) ? -1 : 0);

export class LiveServer extends FinanceServer {
  status: LiveStatus = 'loading';
  /** What went wrong at boot. */
  error: string | null = null;
  /** When each group was last read, epoch ms. */
  readonly readAt: { prices: number; all: number } = { prices: 0, all: 0 };
  private o: Required<Pick<LiveOptions, 'base' | 'fetch' | 'now' | 'visible' | 'events' | 'graceMs'>> & Pick<LiveOptions, 'onSignedOut' | 'store'>;
  private link: Connectivity = 'online';
  private saveListeners = new Set<(e: SaveEvent) => void>();
  private queue: Job[] = [];
  private current: Job | null = null;
  private pumping = false;
  /** Clock of local changes; a read compares the moment it began with the last touch of its data. */
  private tickNo = 0;
  private touched = new Map<string, number>();
  private inflight = new Map<string, Promise<void>>();
  private dirty = new Set<string>();
  private settleTimer: ReturnType<typeof setTimeout> | undefined;
  private ledgerPages = new Map<string, T.LedgerRow[]>();
  private txPages = new Map<string, T.SfTx[]>();
  private actPages = new Map<string, T.Activity[]>();
  /** Symbols without a quote, and until when not to ask again (a plan's own fund, or the quote service is down). */
  private noQuote = new Map<string, number>();
  private loaded = new Set<string>();
  private restDone!: () => void;
  /** Once every answer that follows first paint has come or failed: what is missing then is missing. */
  readonly settled = new Promise<void>((done) => { this.restDone = done; });
  private closed = false;
  private running = false;
  private loopTimer: ReturnType<typeof setTimeout> | undefined;
  private fails = { prices: 0, all: 0 };
  private busy = { prices: false, all: false };
  private tried = { prices: 0, all: 0 };

  constructor(o: LiveOptions = {}) {
    const now = o.now ?? Date.now;
    super(emptyData(etDay(now())), { now });
    const g = globalThis as any;
    this.o = { base: o.base ?? '/api', fetch: o.fetch ?? ((...a: Parameters<typeof fetch>) => g.fetch(...a)), now, visible: o.visible ?? (() => g.document?.visibilityState !== 'hidden'), events: o.events ?? [g.document, g.window].filter(Boolean), graceMs: o.graceMs ?? 2500, onSignedOut: o.onSignedOut, store: o.store };
    if (o.store === undefined) try { this.o.store = g.sessionStorage; } catch { this.o.store = null; }
  }

  // ------------------------------------------------------------------ requests

  override get connection(): Connectivity { return this.link; }
  private setLink(l: Connectivity): void { if (this.link !== l) { this.link = l; this.notify('connection'); } }
  private init(method: string, body: unknown, key?: string, born?: string, signal?: AbortSignal): RequestInit {
    const text = body === undefined ? undefined : JSON.stringify(body), write = method !== 'GET' && (text?.length ?? 0) < KEEPALIVE_MAX;
    return { method, cache: 'no-store', credentials: 'same-origin', headers: { Accept: 'application/json', ...(text === undefined ? {} : { 'Content-Type': 'application/json' }), ...(key ? { 'Idempotency-Key': key } : {}), ...(born ? { 'X-Created-At': born } : {}) }, ...(text === undefined ? {} : { body: text }), ...(signal ? { signal } : {}), ...(write ? { keepalive: true } : {}) };
  }
  private async request(method: string, path: string, body: unknown, ms: number, key?: string, born?: string): Promise<any> {
    const ac = new AbortController(), timer = setTimeout(() => ac.abort(), ms), away = (globalThis as any).navigator?.onLine === false;
    let r: Response;
    try {
      r = await this.o.fetch(this.o.base + path, this.init(method, body, key, born, ac.signal));
    } catch {
      const off = (globalThis as any).navigator?.onLine === false;
      this.setLink(off ? 'offline' : 'error');
      throw new ApiError(0, off ? 'Offline' : ac.signal.aborted ? 'The server took too long' : 'Could not reach the server', !away); // without a network it never left
    } finally { clearTimeout(timer); }
    if (r.status === 401) { this.signedOut(); throw new ApiError(401, 'Signed out'); }
    if (!r.ok) {
      let d: string | null = null;
      try { d = detail(await r.json()); } catch { /* not JSON */ }
      // a 5xx with an explanation comes from the app itself; without one the server is not there
      if (r.status >= 500 && d === null) this.setLink('error'); else this.setLink('online');
      throw new ApiError(r.status, d ?? (r.status >= 500 ? 'The server did not answer' : `Request failed (${r.status})`), r.status >= 500 && d === null);
    }
    let v: any = null;
    if (r.status !== 204) try { v = await r.json(); } catch { this.setLink('error'); throw new ApiError(502, 'The server sent something else', true); }
    this.setLink('online');
    if (key && v && typeof v === 'object' && r.headers.get('X-Replayed')) this.replayed.add(v);
    return v;
  }
  private lanes = { data: { busy: 0, waiting: [] as (() => void)[] }, market: { busy: 0, waiting: [] as (() => void)[] } };
  private async get<X = any>(path: string, body?: unknown): Promise<X> {
    const kind = MARKET.test(path) ? 'market' : 'data', lane = this.lanes[kind];
    if (lane.busy < AT_ONCE[kind]) lane.busy++; else await new Promise<void>((go) => lane.waiting.push(go));
    try {
      if (this.closed) throw new ApiError(0, 'Closed');
      if (this.link === 'signed-out') throw new ApiError(401, 'Signed out');
      return await this.request(body === undefined ? 'GET' : 'POST', path, body, PACE.get);
    } finally { const next = lane.waiting.shift(); if (next) next(); else lane.busy--; }
  }
  private signedOut(): void {
    if (this.link === 'signed-out') return;
    this.stop(); this.setLink('signed-out'); this.keepUnsent();
    const l = (globalThis as any).location, url = '/auth/login?next=' + encodeURIComponent(l ? l.pathname + l.search + l.hash : '/');
    if (this.o.onSignedOut) this.o.onSignedOut(url); else l?.assign?.(url);
  }

  // ------------------------------------------------------------------ loaders

  private put(key: string, v: any): Commit { return () => { if (v === undefined) { delete this.g[key]; delete this.fetched[key]; } else { this.g[key] = v; this.fetched[key] = v; } }; }
  private one = async (key: string, path = key): Promise<Commit> => this.put(key, await this.get(path));
  /** Several answers as one commit; the ones that fail are left as they were. All failing is a failure. */
  private async some(jobs: (() => Promise<Commit>)[]): Promise<Commit> {
    if (!jobs.length) return () => {};
    const rs = await this.pool(jobs), ok = rs.filter((r): r is PromiseFulfilledResult<Commit> => r.status === 'fulfilled');
    if (!ok.length) throw (rs[0] as PromiseRejectedResult).reason;
    return () => ok.forEach((r) => r.value());
  }
  private async pool<X>(jobs: (() => Promise<X>)[], n = 6): Promise<PromiseSettledResult<X>[]> {
    const out: PromiseSettledResult<X>[] = new Array(jobs.length); let next = 0;
    await Promise.all(Array.from({ length: Math.min(n, jobs.length) }, async () => { while (next < jobs.length) { const i = next++; try { out[i] = { status: 'fulfilled', value: await jobs[i]!() }; } catch (reason) { out[i] = { status: 'rejected', reason }; } } }));
    return out;
  }
  private async pageLedger(start: string, end: string): Promise<T.LedgerRow[]> {
    const r = await this.get<T.Ledger>(`/cashflow/ledger?start=${start}&end=${end}&limit=${LEDGER_LIMIT}`);
    if (!r.truncated) return r.rows.map(labelled);
    const mid = midOf(start, end); if (mid <= start || addDays(mid, 1) >= end) return r.rows.map(labelled);
    const [b, a] = await Promise.all([this.pageLedger(addDays(mid, 1), end), this.pageLedger(start, mid)]);
    return [...b, ...a];
  }
  /** Newest first. A full page goes on from its oldest day, which is read again whole: the page may have cut it. */
  private async pageOf<X>(path: string, limit: number, day: (x: X) => string, start: string, end: string): Promise<X[]> {
    const rows = await this.get<X[]>(`${path}${path.includes('?') ? '&' : '?'}start=${start}&end=${end}&limit=${limit}`);
    if (rows.length < limit || start >= end) return rows;
    const oldest = rows.map(day).reduce((a, b) => (b < a ? b : a));
    if (oldest >= end) { const mid = midOf(start, end), [b, a] = await Promise.all([this.pageOf<X>(path, limit, day, addDays(mid, 1), end), this.pageOf<X>(path, limit, day, start, mid)]); return [...b, ...a]; }
    return [...rows.filter((x) => day(x) > oldest), ...await this.pageOf<X>(path, limit, day, start, oldest)];
  }
  private rebuild = {
    ledger: () => { this.ledger = [...this.ledgerPages.keys()].sort().reverse().flatMap((y) => this.ledgerPages.get(y)!); },
    tx: () => { this.tx = [...new Map([...this.txPages.keys()].sort().reverse().flatMap((y) => this.txPages.get(y)!).map((t) => [t.id, t])).values()].sort(byDesc((t) => t.posted)); },
    activities: () => { this.activities = [...new Map([...this.actPages.keys()].sort().reverse().flatMap((y) => this.actPages.get(y)!).map((a) => [a.id, a])).values()].sort(byDesc((a) => a.trade_date)); },
  };
  /** Listed symbols held. */
  private symbols(): string[] {
    const out = new Set<string>();
    for (const a of (this.g[K.accounts] ?? []) as T.Account[]) if (!a.archived) for (const p of a.positions) if (p.symbol && !p.cash_equivalent) out.add(canonicalSymbol(p.symbol));
    // a plan's own fund has a code with digits and is not quoted anywhere
    return [...out].filter((s) => /^[A-Z][A-Z.-]*$/.test(s)).filter((s) => (this.noQuote.get(s) ?? 0) <= this.o.now());
  }
  /** When each quote was last answered. An old one is dropped rather than shown beside live prices. */
  private quoteAt = new Map<string, number>();
  private quoted = (symbol: string, key: string): (() => Promise<Commit>) => async () => { try { const c = await this.one(key); this.quoteAt.set(key, this.o.now()); return c; } catch (e) { if (this.g[key] && this.o.now() - (this.quoteAt.get(key) ?? 0) > QUOTE_MAX_MS) return this.put(key, undefined); if (e instanceof ApiError && e.status === 404 && key === tickerKey(symbol)) this.noQuote.set(symbol, this.o.now() + 1.5 * PACE.all); throw e; } };
  private growth(now: boolean): Promise<Commit> {
    const ws = growthWindows(this.today, this.networth[0]?.date), moving = new Set(ws.filter((w) => w.end >= addDays(this.today, -SETTLED_DAYS)).flatMap((w) => [growthKey(w.start, w.end)])), mine = ws.filter((w) => (w.end === this.today) === now), open = ((this.g[K.accounts] ?? []) as T.Account[]).filter((a) => !a.archived);
    // an account opened since has no value to start from: the API would refuse
    const had = (id: number, start: string) => { const first = this.series['networth_' + id]?.[0]?.date; return !first || first <= start; };
    const keys = [...mine.map((w) => growthKey(w.start, w.end)), ...mine.filter((w) => w.kind === 'ytd' || w.kind === '12mo').flatMap((w) => open.filter((a) => had(a.id, w.start)).map((a) => growthKey(w.start, w.end, a.id)))];
    const keep = new Set(ws.flatMap((w) => [growthKey(w.start, w.end), ...open.map((a) => growthKey(w.start, w.end, a.id))]));
    return this.some(keys.filter((k) => now || !this.g[k] || moving.has(k)).map((k) => () => this.one(k))).then((c) => () => { for (const k of Object.keys(this.g)) if (k.startsWith('/growth?') && !keep.has(k)) { delete this.g[k]; delete this.fetched[k]; } c(); });
  }
  private hinted = '';
  private named: Promise<void> = Promise.resolve();
  /** Names of merchants are worked out as rows arrive while loading: the rest of the answers are still on their way, so first paint is not held up by it. */
  private load(id: string): Promise<Commit> {
    const [name, year] = id.split(':') as [string, string | undefined];
    switch (name) {
      // put to use at once: names are worked out as rows arrive
      case 'hints': return this.get(K.hints).then((v) => { if (JSON.stringify(v) !== this.hinted) { this.hinted = JSON.stringify(v); useMerchantHints(v); } return () => {}; });
      case 'accounts': return this.one(K.accounts).then((go) => () => { go(); useHoldings(this.g[K.accounts]); });
      case 'changes': return this.one(K.accountsChange);
      case 'sf': return this.one(K.sfAccounts);
      case 'sfChanges': return this.one(K.sfAccountsChange);
      case 'dups': return this.one(K.duplicates);
      case 'assets': return this.one(K.assets);
      case 'intraday': return this.one(K.intraday);
      case 'stats': return this.one(K.stats);
      case 'connections': return this.one(K.connections);
      case 'subs': return this.one(K.subscriptions);
      case 'bills': return this.one(K.bills);
      case 'cashDrag': return this.one(K.cashDrag);
      case 'catRules': return this.one(K.categoryRules);
      case 'flowRules': return this.one(K.flowRules);
      case 'burn': return this.some([6, 1, 3, 12].map((n) => () => this.one(burnKey(n))));
      case 'projection': return this.get('/projection', { years: 1, monthly_contribution: 0 }).then((v) => this.put(K.projection, v));
      case 'networth': return this.get<T.NetWorthPoint[]>('/networth').then((v) => () => { this.networth = v; });
      // the night job rewrites the day before as it adds the new one; the accounts' own rows belong to the same days
      case 'networthLast': return this.get<T.NetWorthPoint[]>(`/networth?start=${addDays(this.today, -3)}`).then(async (v) => {
        const last = this.networth.at(-1)?.date, own = v.length && last && v.at(-1)!.date > last ? await this.load('series') : null;
        return () => { if (v.length) this.networth = [...this.networth.filter((r) => r.date < v[0]!.date), ...v]; own?.(); };
      });
      case 'series': return this.some([
        ...((this.g[K.accounts] ?? []) as T.Account[]).map((a) => async () => { const v = await this.get<T.NetWorthPoint[]>(`/networth?account_id=${a.id}`); return () => { this.series['networth_' + a.id] = v.map((p) => ({ date: p.date, total: p.total })); }; }),
        ...((this.g[K.sfAccounts] ?? []) as T.SfAccount[]).map((a) => async () => { const v = await this.get<T.SfBalance[]>(`/simplefin/accounts/${a.id}/history`); return () => { this.series['sfhist_' + a.id] = v; }; }),
      ]);
      case 'tickers': return this.some(this.symbols().map((s) => this.quoted(s, tickerKey(s))));
      case 'hist1d': return this.some(this.symbols().filter((s) => !/^[A-Z]{4}X$/.test(s)).map((s) => () => this.one(historyKey(s, '1d'))));
      case 'histMore': return this.some(this.symbols().flatMap((s) => RANGES.map((r) => () => this.one(historyKey(s, r)))));
      case 'growthNow': return this.growth(true);
      case 'growthPast': return this.growth(false);
      case 'ledger': return this.pageLedger(`${year}-01-01`, `${year}-12-31`).then(async (v) => { if (this.status === 'loading') { await this.named; for (const r of v) if (r.source !== 'simplefin') merchant(r.description); } return () => { this.ledgerPages.set(year!, v); this.rebuild.ledger(); }; });
      case 'tx': return this.pageOf<T.SfTx>('/simplefin/transactions?exclude_transfers=false', TX_LIMIT, (t) => t.posted.slice(0, 10), `${year}-01-01`, `${year}-12-31`).then(async (v) => { if (this.status === 'loading') { await this.named; for (const t of v) merchant(t.description, t.payee); } return () => { this.txPages.set(year!, v); this.rebuild.tx(); }; });
      case 'activities': return this.pageOf<T.Activity>('/activities', ACT_LIMIT, (a) => a.trade_date, `${year}-01-01`, `${year}-12-31`).then((v) => () => { this.actPages.set(year!, v); this.rebuild.activities(); });
      default: return Promise.reject(new Error('No loader ' + id));
    }
  }
  private lastTouch(id: string): number { const name = id.split(':')[0]!; return Math.max(this.touched.get(id) ?? 0, this.touched.get(name) ?? 0); }
  private pendingOn(id: string): boolean { const name = id.split(':')[0]!, hit = (j: Job | null) => !!j && j.touches.some((t) => t === id || t === name); return hit(this.current) || this.queue.some(hit); }
  private expand(ids: Iterable<string>): string[] {
    const out = new Set<string>();
    for (const id of ids) if (id === 'ledger' || id === 'tx' || id === 'activities') { const pages = id === 'ledger' ? this.ledgerPages : id === 'tx' ? this.txPages : this.actPages; for (const y of pages.keys()) out.add(`${id}:${y}`); } else if (id.includes(':')) { const [n, y] = id.split(':') as [string, string]; if ((n === 'ledger' ? this.ledgerPages : n === 'tx' ? this.txPages : this.actPages).has(y)) out.add(id); } else out.add(id);
    return [...out];
  }
  /** Reads these and puts every answer in at once. Returns the ids that failed, with why. */
  private async read(ids: readonly string[]): Promise<Map<string, unknown>> {
    const failed = new Map<string, unknown>(), got: { id: string; began: number; c: Commit }[] = [];
    await Promise.all(ids.map((id) => {
      const going = this.inflight.get(id); if (going) return going;
      const began = this.tickNo, p = this.load(id).then((c) => { got.push({ id, began, c }); }, (e) => { failed.set(id, e); }).finally(() => { this.inflight.delete(id); });
      this.inflight.set(id, p); return p;
    }));
    const ok = got.filter(({ id, began }) => { const fresh = !this.pendingOn(id) && this.lastTouch(id) <= began; if (!fresh) this.dirty.add(id); return fresh; });
    if (ok.length) { for (const { id, c } of ok) { c(); this.loaded.add(id); } if (ok.some(({ id }) => id === 'intraday')) this.priced = this.o.now(); this.reconcileIds(); this.emit('data'); }
    if (this.dirty.size) this.settle();
    return failed;
  }

  // ------------------------------------------------------------------ boot

  private years(): { now: string; prev: string } { const y = +this.today.slice(0, 4); return { now: String(y), prev: String(y - 1) }; }
  private corePages(): string[] { const { now, prev } = this.years(); return [now, prev].flatMap((y) => ['ledger:' + y, 'tx:' + y, 'activities:' + y]); }
  /** First reads. Resolves when there is enough to show; the rest follows by itself. */
  async boot(): Promise<void> {
    this.status = 'loading'; this.error = null; this.notify('status');
    const day = etDay(this.o.now()); if (day !== this.today) this.setToday(day);
    const core = ['accounts', 'sf', 'dups', 'assets', 'networth', 'catRules', 'flowRules', ...this.corePages()].filter((id) => !this.loaded.has(id));
    // the household's own names for its shops: nothing waits long for them
    if (!this.loaded.has('hints')) this.named = Promise.race([this.read(['hints']), new Promise((r) => setTimeout(r, HINTS_MS))]).then(() => {});
    const prices = this.read(['intraday', 'changes']), listed = core.filter((id) => id === 'accounts' || id === 'sf');
    // the accounts' own histories need the two lists and nothing else
    const series = this.read(listed).then(async (f) => { if (f.size || this.loaded.has('series')) return f; const s = await this.read(['series']); return ((this.g[K.accounts] ?? []) as any[]).length ? s : f; });
    const failed = new Map((await Promise.all([series, this.read(core.filter((id) => id !== 'accounts' && id !== 'sf'))])).flatMap((m) => [...m]));
    const wrong = [...failed.values()][0] as Error | undefined;
    if (wrong) { this.status = 'error'; this.error = wrong.message; this.notify('status'); throw wrong; }
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([prices, new Promise((r) => { timer = setTimeout(r, this.o.graceMs); })]); clearTimeout(timer);
    this.status = 'ready'; this.readAt.prices = this.readAt.all = this.o.now(); this.tried.prices = this.tried.all = this.o.now();
    this.notify('status');
    this.offerUnsent();
    void this.rest();
  }
  private async rest(): Promise<void> {
    if (!this.loaded.has('hints')) void this.read(['hints']);
    await this.read(['stats', 'burn', 'bills', 'subs', 'tickers', 'hist1d']);
    await this.read(['connections', 'cashDrag', 'projection', 'sfChanges', 'histMore']);
    this.restDone();
    await this.older();
    await this.read(['growthNow']); await this.read(['growthPast']);
  }
  /** Every earlier year has been read once. Until then each refresh goes on with what is missing. */
  private olderDone = false;
  private olderBusy = false;
  /** Earlier years, newest first, until two in a row are empty before the first day on file. A page that fails is tried once more, then left for the next refresh. */
  private async older(): Promise<void> {
    if (this.olderBusy || this.olderDone) return;
    this.olderBusy = true;
    try {
      const first = [this.networth[0]?.date, this.g[K.stats]?.earliest_snapshot].filter(Boolean).sort()[0] as string | undefined;
      let empty = 0, down = 0, holes = false;
      for (let y = +this.years().now - 2; empty < 2 && y > 1990; y--) {
        const all = ['ledger:' + y, 'tx:' + y, 'activities:' + y], miss = () => all.filter((id) => !this.loaded.has(id));
        for (let n = 0; n < 2 && miss().length; n++) await this.read(miss());
        if (miss().length) { holes = true; empty = 0; if (++down >= 2) break; continue; }
        down = 0;
        const n = (this.ledgerPages.get(String(y))?.length ?? 0) + (this.txPages.get(String(y))?.length ?? 0) + (this.actPages.get(String(y))?.length ?? 0);
        empty = n ? 0 : first && y < +first.slice(0, 4) ? empty + 1 : first ? 0 : empty + 1;
      }
      this.olderDone = !holes;
    } finally { this.olderBusy = false; }
  }

  // ------------------------------------------------------------------ refresh

  private static PRICES = ['intraday', 'changes', 'networthLast', 'tickers', 'hist1d'];
  private everything(): string[] { return ['accounts', 'sf', 'dups', 'assets', 'stats', 'connections', 'sfChanges', 'subs', 'bills', 'burn', 'cashDrag', 'catRules', 'flowRules', 'projection', 'networth', 'series', ...this.corePages()]; }
  /** True while prices can move: a weekday from pre-market to the end of after hours, unless it turns out to be a holiday. */
  get marketOpen(): boolean { return market(this).phase !== 'closed'; }
  override clockMs(): number { return this.o.now(); }
  override pricedMs(): number | null { return this.priced; }
  private priced: number | null = null;
  /** Prices only. Never overlaps itself. */
  async refreshPrices(): Promise<boolean> { return this.group('prices', LiveServer.PRICES, ['intraday']); }
  /** Reads everything again. It never asks the banks: see sync(). */
  async refresh(): Promise<boolean> {
    const listed = () => [K.accounts, K.sfAccounts].flatMap((k) => ((this.g[k] ?? []) as { id: number }[]).map((a) => k + a.id)).join(), was = listed();
    const [a, b] = await Promise.all([this.refreshPrices(), this.group('all', this.everything(), ['accounts', 'networth'])]);
    if (b) { if (listed() !== was) await this.read(['series']); void this.read(['histMore', 'growthNow']).then(() => this.read(['growthPast'])); void this.older(); }
    return a && b;
  }
  private async group(kind: 'prices' | 'all', ids: string[], must: string[]): Promise<boolean> {
    if (this.busy[kind] || this.link === 'signed-out') return false;
    this.busy[kind] = true; this.tried[kind] = this.o.now();
    try {
      const failed = await this.read(ids), ok = !must.some((m) => failed.has(m));
      if (ok) { this.readAt[kind] = this.o.now(); this.fails[kind] = 0; } else this.fails[kind]++;
      return ok;
    } finally { this.busy[kind] = false; }
  }
  /** Old enough to say so: prices three paces late, or nothing can be reached. */
  get behind(): boolean { return this.link !== 'online' || this.o.now() - this.readAt.prices > 3 * (this.marketOpen ? PACE.open : PACE.closed); }
  private due(kind: 'prices' | 'all'): number {
    const pace = kind === 'all' ? PACE.all : this.marketOpen ? PACE.open : PACE.closed, n = this.fails[kind];
    return this.tried[kind] + (n ? Math.min(PACE.backoffMax, pace * 2 ** Math.min(n, 6)) : pace);
  }
  private onWake = (e?: Event): void => {
    if (!this.running || !this.o.visible()) return;
    const back = e?.type === 'online', t = this.o.now();
    if (back) { this.fails.prices = this.fails.all = 0; if (this.link === 'offline') this.setLink('online'); }
    const day = this.roll();
    if (this.status !== 'ready') return;
    if (back || day || (t - this.readAt.all > PACE.all && (!this.fails.all || t >= this.due('all')))) void this.refresh();
    else if (t - this.readAt.prices > PACE.open && (!this.fails.prices || t >= this.due('prices'))) void this.refreshPrices();
    if (this.dirty.size) this.settle();
    this.loop();
  };
  private onOffline = (): void => { this.setLink('offline'); };
  /** Midnight in New York: everything dated from today moves. */
  private roll(): boolean { const day = etDay(this.o.now()), next = day !== this.today; if (next) this.setToday(day); this.ring(); return next; }
  /** The bell: what the market is doing changes by the clock, also when no new price comes. */
  private ring(): void { const p = market(this).phase; if (p !== this.phase) { const first = this.phase === null; this.phase = p; if (!first) this.emit('day'); } }
  private phase: MarketPhase | null = null;
  private loop(): void {
    clearTimeout(this.loopTimer); if (!this.running) return;
    const wait = Math.max(1000, Math.min(PACE.open, this.due('prices') - this.o.now()));
    this.loopTimer = setTimeout(() => {
      if (this.o.visible() && this.status === 'ready') { const day = this.roll(); if (day) void this.refresh(); else if (this.o.now() >= this.due('prices')) void this.refreshPrices(); if (this.dirty.size) this.settle(); }
      this.loop();
    }, wait);
    (this.loopTimer as any)?.unref?.();
  }
  /** Keeps itself current while the page is visible. */
  start(): void {
    if (this.running) return; this.running = true;
    for (const t of this.o.events) for (const n of ['visibilitychange', 'focus', 'online', 'pageshow']) t.addEventListener(n, this.onWake as EventListener);
    for (const t of this.o.events) { t.addEventListener('offline', this.onOffline); t.addEventListener('visibilitychange', this.onHide); t.addEventListener('pagehide', this.onPageHide); }
    this.loop();
  }
  stop(): void {
    this.running = false; clearTimeout(this.loopTimer); clearTimeout(this.settleTimer);
    for (const t of this.o.events) { for (const n of ['visibilitychange', 'focus', 'online', 'pageshow']) t.removeEventListener(n, this.onWake as EventListener); t.removeEventListener('offline', this.onOffline); t.removeEventListener('visibilitychange', this.onHide); t.removeEventListener('pagehide', this.onPageHide); }
  }

  /** Stops for good: nothing is read any more. Edits already made are still sent. */
  close(): void { this.closed = true; this.stop(); }

  // ------------------------------------------------------------------ writes

  override get pending(): number { return this.queue.length + (this.current ? 1 : 0); }
  override onSave(fn: (e: SaveEvent) => void): () => void { this.saveListeners.add(fn); return () => { this.saveListeners.delete(fn); }; }
  /** A listener that throws is its own problem: the queue goes on. */
  private tell(e: SaveEvent): void { for (const f of [...this.saveListeners]) try { f(e); } catch (err) { console.error(err); } this.notify('saves'); }
  private touch(ids: readonly string[]): void { const n = ++this.tickNo; for (const id of ids) this.touched.set(id, n); }
  private mark(ids: readonly string[]): void { for (const id of this.expand(ids)) this.dirty.add(id); this.settle(); }
  /** Reads again what changes touched, once nothing is waiting and it has been quiet for a moment. */
  private settle(): void {
    clearTimeout(this.settleTimer);
    this.settleTimer = setTimeout(() => {
      if (this.pumping || this.queue.length || this.link === 'signed-out') return;
      const ids = [...this.dirty]; this.dirty.clear();
      void this.read(ids).then((failed) => { for (const [id, e] of failed) if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) this.dirty.add(id); });
    }, PACE.settle);
    (this.settleTimer as any)?.unref?.();
  }
  private enqueue(j: Job): void { this.queue.push(j); void this.pump(); }
  /** The next job that may go: one the server would refuse while it syncs lets the others pass. */
  private next(): Job | undefined { const i = this.queue.findIndex((j) => !(j.afterSync && this.syncing)); return i < 0 ? undefined : this.queue.splice(i, 1)[0]; }
  private async pump(): Promise<void> {
    if (this.pumping) return; this.pumping = true;
    try {
      await Promise.resolve(); // an undo in the same breath still finds it waiting
      for (let j = this.next(); j; j = this.next()) { this.current = j; try { await j.run(); } catch (e) { console.error(e); } finally { this.current = null; } }
    } finally { this.pumping = false; }
    this.notify('saves');
    if (this.dirty.size) this.settle();
  }
  /** Sends one request of a change. No answer from a server that may be restarting: asks again at once, which never does it twice. */
  private async send(r: Req, key: string): Promise<any> {
    for (let n = 0; ; n++) {
      if (this.link === 'signed-out') throw new ApiError(401, 'Signed out');
      try { const v = await this.request(r.method, r.path, r.body, PACE.write, keyed(r) ? key : undefined, r.born); return r.method === 'DELETE' ? DELETED : v; }
      catch (e) {
        // deleted already: by somebody else, or by a try whose answer was lost
        if (r.method === 'DELETE' && e instanceof ApiError && e.status === 404) return null;
        const wait = AGAIN[n];
        if (!(e instanceof ApiError) || !e.unsure || wait === undefined || this.link === 'offline' || /too long/.test(e.message)) throw e;
        await new Promise((go) => setTimeout(go, wait));
      }
    }
  }
  private async steps(list: (() => Req | null)[], answers: any[], keys: string[]): Promise<void> { for (let i = answers.length; i < list.length; i++) { const r = list[i]!(); answers.push(r ? await this.send(r, (keys[i] ??= newKey())) : null); } }

  protected override commit(c: Change): Undo {
    const send = c.send;
    if (!send) return super.commit(c);
    const e: Entry = { c, id: ++this.changes, back: c.apply(), state: send.steps.length ? 'queued' : 'saved', answers: [], keys: [], undoWanted: false, unsure: false };
    this.touch(guard(send)); this.emit(c.topic);
    if (send.steps.length) this.submit(e);
    return { ids: [e.id], label: c.label, exact: c.exact ?? true, ...(c.note ? { note: c.note } : {}), undo: () => this.takeBack(e) };
  }
  private submit(e: Entry): void {
    const send = e.c.send!; e.state = 'queued';
    this.enqueue({ touches: guard(send), entry: e, afterSync: send.afterSync, label: e.c.label, rest: () => ({ list: send.steps, done: e.answers.length, keys: e.keys }), run: () => this.save(e) });
    this.tell({ id: e.id, type: 'pending', label: e.c.label });
  }
  private async save(e: Entry): Promise<void> {
    const send = e.c.send!; e.state = 'sending';
    try {
      await this.steps(send.steps, e.answers, e.keys);
      e.unsure = false;
      // tried again after a lost answer: it was left off the screen until now
      if (!e.back && !e.undoWanted) e.back = e.c.apply();
      send.done?.(e.answers, !e.undoWanted);
    } catch (err) { this.failed(e, err); return; }
    e.state = 'saved'; this.touch(guard(send)); this.mark(send.refetch);
    if (e.undoWanted) { this.invert(e); return; }
    this.emit('saved'); this.tell({ id: e.id, type: 'saved', label: e.c.label });
  }
  private safely(fn: () => void): void { try { fn(); } catch (err) { console.error(err); } }
  private failed(e: Entry, err: unknown): void {
    const send = e.c.send!, status = err instanceof ApiError ? err.status : 0;
    // refused here without asking: what was not known before is still not known
    e.unsure = err instanceof ApiError && (err.unsure || (e.unsure && err instanceof GoneError));
    this.touch(guard(send));
    const part = e.answers.length > 0;
    if (part) this.safely(() => send.done?.(e.answers, !!e.back));
    if (e.undoWanted) {
      if (part || e.unsure) { this.mark(guard(send)); this.invert(e); }
      else { this.giveUpTurn(e); this.safely(() => send.unsent?.()); e.state = 'undone'; this.emit(e.c.topic); this.tell({ id: e.id, type: 'undone', label: e.c.label }); }
      return;
    }
    e.state = 'failed'; this.safely(() => e.back?.(false)); e.back = null; this.emit(e.c.topic);
    // part of it may be saved, and a request without an answer may have been
    if (part || e.unsure) this.mark(guard(send));
    this.tell({
      id: e.id, type: 'failed', label: e.c.label, error: err instanceof Error ? err.message : String(err), status, unsure: e.unsure, done: e.answers.length, total: send.steps.length,
      retry: () => this.retry(e), discard: () => this.discard(e), undo: () => this.takeBack(e),
    });
  }
  /** The same requests again, with the same keys. What may be saved already is not put on screen before the answer: it may stand there by now. */
  private retry(e: Entry): void {
    if (e.state !== 'failed') return;
    if (!e.unsure) e.back = e.c.apply();
    this.touch(guard(e.c.send!)); this.emit(e.c.topic); this.submit(e);
  }
  private discard(e: Entry): void {
    if (e.state !== 'failed') return;
    if (e.answers.length || e.unsure) this.invert(e); else e.state = 'undone';
  }
  private takeBack(e: Entry): void {
    if (e.state === 'undone' || e.undoWanted) return;
    // rolled back here; only what the server has, or may have, is left to take back
    if (e.state === 'failed') { if (e.answers.length || e.unsure) this.discard(e); return; }
    const send = e.c.send!;
    // the thing is gone: nothing here moves, and should it come back the undo is still to be had
    if (e.state === 'saved') try { send.can?.(); } catch (err) { this.tell({ id: e.id, type: 'failed', label: `Undo: ${e.c.label}`, error: err instanceof Error ? err.message : String(err), status: err instanceof ApiError ? err.status : 0, done: 0, total: 1, discard: () => {} }); return; }
    e.redo = e.back?.(e.state !== 'queued'); e.back = null; this.touch(guard(send)); this.emit(e.c.topic);
    if (e.state === 'sending') { e.undoWanted = true; e.turn = { touches: guard(send), afterSync: send.afterSync, run: async () => {} }; this.queue.push(e.turn); return; }
    if (e.state === 'queued') {
      this.queue = this.queue.filter((j) => j.entry !== e);
      if (e.answers.length || e.unsure) this.invert(e); else { e.state = 'undone'; this.tell({ id: e.id, type: 'undone', label: e.c.label }); }
      return;
    }
    this.invert(e);
  }
  private giveUpTurn(e: Entry): void { if (e.turn) this.queue = this.queue.filter((j) => j !== e.turn); e.turn = undefined; }
  /** Sends the inverse of what was saved. Should it fail, the change comes back on screen. */
  private invert(e: Entry): void {
    const send = e.c.send!, label = `Undo: ${e.c.label}`, answers: any[] = [], keys: string[] = []; let list: (() => Req | null)[] | null = null, open = true;
    // rolled back here before, and read again since: what it touched is read once more at the end
    const off = e.state === 'failed' || e.unsure;
    e.state = 'undone'; e.undoWanted = false;
    const run = async (): Promise<void> => {
      try {
        if (e.unsure) {
          // whether its last request was carried out is not known. Asked again (it is never done twice), it is, with whatever it made
          const i = e.answers.length;
          try { const r = send.steps[i]?.() ?? null; e.answers.push(r ? await this.send(r, (e.keys[i] ??= newKey())) : null); }
          catch (err) { if (!(err instanceof ApiError) || err.unsure || err.status === 401 || err instanceof GoneError) throw err; this.safely(() => send.unsent?.()); }
          e.unsure = false; send.done?.(e.answers, false);
        }
        list ??= send.inverse(e.answers);
        await this.steps(list, answers, keys);
        send.undone?.(answers);
      } catch (err) {
        const unsure = err instanceof ApiError && err.unsure;
        e.state = 'saved'; this.touch(guard(send));
        // known not to have been taken back: show it again. Not known: what the server has is read and shown
        if (!unsure && !e.unsure && !e.back) this.safely(() => { e.back = e.redo ? e.redo() : e.c.apply(); });
        this.emit(e.c.topic); this.mark(guard(send));
        this.tell({
          id: e.id, type: 'failed', label, error: err instanceof Error ? err.message : String(err), status: err instanceof ApiError ? err.status : 0, unsure, done: answers.length, total: list?.length ?? 1,
          retry: () => { if (e.state !== 'saved' || !open) return; if (e.back) { e.redo = e.back(true); e.back = null; } /* else it is off the screen still, and how it goes on again is known */ e.state = 'undone'; this.touch(guard(send)); this.emit(e.c.topic); this.enqueue(job); },
          discard: () => {},
        });
        return;
      }
      open = false; this.touch(guard(send)); this.mark(off ? guard(send) : send.refetch); this.emit('saved'); this.tell({ id: e.id, type: 'undone', label: e.c.label });
    };
    const job: Job = { touches: guard(send), afterSync: send.afterSync, label, rest: () => ({ list: list ?? (e.unsure ? null : send.inverse(e.answers)), done: answers.length, keys }), run };
    const at = e.turn ? this.queue.indexOf(e.turn) : -1; e.turn = undefined;
    if (at >= 0) { this.queue[at] = job; void this.pump(); } else this.enqueue(job);
    this.notify('saves');
  }
  /** Runs something in the write queue and hands back its answer. */
  private inTurn<X>(touches: string[], fn: () => Promise<X>): Promise<X> {
    return new Promise<X>((resolve, reject) => { this.enqueue({ touches, run: () => fn().then(resolve, reject) }); this.notify('saves'); });
  }

  // ------------------------------------------------------------------ edits that are still here when the page goes

  /** The requests a job still has to send, as far as they can be built now. Null: they need an answer that has not come. */
  private left1(j: Job): Unsent['reqs'] {
    const r = j.rest?.(); if (!r?.list) return null;
    const out: NonNullable<Unsent['reqs']> = [];
    try { for (let i = r.done; i < r.list.length; i++) { const q = r.list[i]!(); if (q) out.push({ ...q, key: (r.keys[i] ??= newKey()) }); } } catch { return null; }
    return out;
  }
  /** The page is going away (a closed tab, an app put aside): what waits is sent now, without waiting for answers. Sent again later, should the page come back, it does nothing twice. */
  private onHide = (): void => {
    if (this.o.visible() && !this.hiding) return;
    if (this.link === 'signed-out') return;
    for (const j of this.queue) if (!j.flushed && j.rest && !(j.afterSync && this.syncing)) {
      const reqs = this.left1(j); if (!reqs) continue;
      j.flushed = true;
      for (const q of reqs) void this.o.fetch(this.o.base + q.path, this.init(q.method, q.body, keyed(q) ? q.key : undefined, q.born)).catch(() => {});
    }
  };
  private hiding = false;
  private onPageHide = (): void => { this.hiding = true; this.onHide(); this.hiding = false; };
  /** Signed out: what could not be sent is kept for after the sign-in, in this tab. */
  private keepUnsent(): void {
    const jobs = [...(this.current ? [this.current] : []), ...this.queue].filter((j) => j.rest && j.label !== undefined);
    if (!jobs.length) return;
    const list: Unsent[] = jobs.map((j) => ({ label: j.label!, reqs: this.left1(j) }));
    try { this.o.store?.setItem(UNSENT, JSON.stringify(list)); } catch { /* said on the way out instead */ }
  }
  /** Edits a sign-in came between: offered again, once. */
  private offerUnsent(): void {
    let list: Unsent[] = [];
    try { const v = this.o.store?.getItem(UNSENT); if (!v) return; this.o.store!.removeItem(UNSENT); list = JSON.parse(v); } catch { return; }
    if (!Array.isArray(list)) return;
    for (const u of list) if (typeof u?.label === 'string') this.offerAgain(u);
  }
  private offerAgain(u: Unsent, id = ++this.changes, error = 'You were signed out', status = 0, unsure = false): void {
    const reqs = Array.isArray(u.reqs) ? u.reqs.filter((q) => q && /^(POST|PATCH|PUT|DELETE)$/.test(q.method) && typeof q.path === 'string' && q.path.startsWith('/')) : [];
    const answers: any[] = [];
    const run = async (): Promise<void> => {
      try { await this.steps(reqs.map((q) => () => q), answers, reqs.map((q) => q.key)); }
      catch (e) { this.offerAgain({ label: u.label, reqs: reqs.slice(answers.length) }, id, e instanceof Error ? e.message : String(e), e instanceof ApiError ? e.status : 0, e instanceof ApiError && e.unsure); return; }
      this.tell({ id, type: 'saved', label: u.label });
      void this.refresh().then(() => this.read(this.expand(['ledger', 'tx', 'activities'])));
    };
    this.tell({ id, type: 'failed', label: u.label, error, status, unsure, done: 0, total: reqs.length, ...(reqs.length ? { retry: () => { this.enqueue({ touches: [], label: u.label, rest: () => ({ list: reqs.map((q) => () => q), done: answers.length, keys: reqs.map((q) => q.key) }), run }); this.tell({ id, type: 'pending', label: u.label }); } } : {}), discard: () => {} });
  }

  override async refreshAsset(id: number): Promise<Undo> {
    const r = await this.inTurn(['assets'], () => { const a = this.rowFor('asset', id); return this.request('POST', `/manual-assets/${a.id}/refresh`, undefined, PACE.write, undefined, a.born); });
    const u = this.assetValue(id, r?.new_value ?? null);
    this.mark(['assets']);
    return u;
  }
  /** The server is syncing for this page. Edits go on meanwhile; pairing waits for it. */
  private syncing = false;
  /** The guard looks at what the server says now: another tab, another device or the nightly job may have asked the banks a minute ago. */
  override async sync(which: 'brokerage' | 'bank' | 'all' = 'all', o: { force?: boolean } = {}): Promise<SyncResult> {
    if (which !== 'brokerage' && !o.force) {
      let known = true;
      try { (await this.one(K.stats))(); this.emit('data'); } catch (e) { if (e instanceof ApiError && e.status === 401) throw e; known = false; }
      const g = known ? this.syncGuard(which) : { ok: false, minutesAgo: null };
      if (!g.ok) throw new SyncGuardError(g.minutesAgo);
    }
    return this.runSync(which);
  }
  protected override async runSync(which: 'brokerage' | 'bank' | 'all'): Promise<SyncResult> {
    const out: SyncResult = { accounts_upserted: 0, transactions_inserted: 0, errors: [] };
    let first: unknown = null, ok = 0;
    this.syncing = true;
    try {
      for (const path of [...(which === 'bank' ? [] : ['/sync']), ...(which === 'brokerage' ? [] : ['/simplefin/sync'])]) {
        try { const r = await this.request('POST', path, undefined, PACE.sync); ok++; out.accounts_upserted += r.accounts_upserted ?? 0; out.transactions_inserted += r.transactions_inserted ?? r.activities_inserted ?? 0; out.errors.push(...(r.errors ?? [])); }
        catch (e) { first ??= e; out.errors.push(e instanceof Error ? e.message : String(e)); if (e instanceof ApiError && e.status === 401) break; }
      }
    } finally { this.syncing = false; void this.pump(); }
    // pairing and refunds can reach back, so every year is read again
    void this.read(['stats']).then(() => this.refresh()).then(() => this.read(this.expand(['ledger', 'tx', 'activities'])));
    // both failed: what each one said
    if (!ok) throw out.errors.length > 1 && first instanceof ApiError ? new ApiError(first.status, [...new Set(out.errors)].join('; ')) : first;
    return out;
  }
}
