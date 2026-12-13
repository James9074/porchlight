/**
 * Everything the API knows, in memory, with the changes a person can make. `FinanceServer` is the whole model without a
 * network: tests and demos use it as it is, `LiveServer` (live.ts) fills it from /api and sends each change.
 *
 * A change is applied at once and returns an Undo. The same object says which requests make it and which take it back,
 * so the base and the live server cannot disagree about what a change does.
 */
import { compileRules, drifted, normCategory, PATTERN_MAX, PLACEHOLDER, ruleOf, categoryText, splitPattern } from './categorize';
import { SYNC_GUARD_MINUTES } from './config';
import { addDays, etDayOf, toDate } from './format';
import { K, type FinanceData } from './keys';
import { useHoldings } from './names';
import type * as T from './types';

export type Mode = 'normal' | 'slow' | 'error' | 'empty' | 'stale';
export class ApiError extends Error { constructor(public status: number, msg: string, /** Nobody can tell whether the request was carried out: it has no answer. */ public unsure = false) { super(msg); } }
/** Refused here: the thing it is about is not on the server, so there is nothing to send. */
export class GoneError extends ApiError { constructor(msg: string) { super(404, msg); } }
/** A bank sync too soon after the last one, or after one nobody knows the time of (null): ask, then call again with `force`. */
export class SyncGuardError extends Error { constructor(public minutesAgo: number | null) { super(minutesAgo === null ? 'Last sync unknown' : `Synced ${minutesAgo} min ago`); } }

export interface Undo {
  /** The changes it takes back, as a SaveEvent names them. */
  ids?: readonly number[];
  label: string;
  undo: () => void;
  /** False when taking it back leaves something different; `note` says what. Ask before making such a change (see inverseNote). */
  exact?: boolean;
  note?: string;
}
/** Things a change cannot put back exactly. Ask inline before: `inverseNote('deleteAsset')`. */
const INEXACT = {
  deleteAsset: 'Undo adds it again; when it was last checked is lost',
  refreshAsset: 'Undo puts the old value back, not when it was checked',
  deleteCategoryRule: 'A built-in rule comes back when the server restarts',
  accountType: 'After Undo the type stays set by hand',
  sync: 'Cannot be undone',
} as const;
export type InexactKind = keyof typeof INEXACT;
export const inverseNote = (k: InexactKind): string => INEXACT[k];

export interface Req { method: 'POST' | 'PATCH' | 'PUT' | 'DELETE'; path: string; body?: unknown; /** When the row it is about was made: the server does nothing to another row that has its id by now. */ born?: string }
/** Answer of a DELETE that removed something. One that found nothing has none. */
export const DELETED = Object.freeze({ deleted: true });
/** How a change travels. Requests are built when their turn comes, so ids made by earlier changes are known by then; null: nothing to send. Every one may be sent again when its answer is lost: a POST or a DELETE carries a key the server knows it by, the others say what should be. */
export interface Send {
  steps: (() => Req | null)[];
  /** Answers of the steps so far, in order: take server ids and stored values from them. `on`: the change is on screen. */
  done?: (answers: any[], on: boolean) => void;
  /** Takes back the first `answers.length` steps. */
  inverse: (answers: any[]) => (() => Req | null)[];
  undone?: (answers: any[]) => void;
  /** Throws when it can no longer be taken back. */
  can?: () => void;
  /** Taken back while on its way, and then the server refused it. */
  unsent?: () => void;
  /** Data the local change rewrites: an answer to a read that started earlier must not replace it. */
  touches: string[];
  /** Data to read again once it is saved (or taken back). */
  refetch: string[];
  /** Not while the server syncs: it would refuse. */
  afterSync?: boolean;
}
/** Takes a local change back. `sent`: the server has made the change, or may have. What it returns puts the change on again, as it was among the others. */
export type Back = (sent?: boolean) => Redo | void;
export type Redo = () => Back;
type Apply = () => Back;
export interface Change { topic: string; label: string; apply: Apply; send?: Send; exact?: boolean; note?: string }
export type SaveState = 'queued' | 'sending' | 'failed';
/** pending: waiting or on its way. failed: rolled back; `retry` puts it back and tries again, `discard` forgets it (and takes back what was saved of it). */
export interface SaveEvent {
  /** Which change: Undo.ids has it too. Labels repeat, this does not. */
  id: number;
  type: 'pending' | 'saved' | 'failed' | 'undone'; label: string; error?: string; status?: number;
  /** It may have been saved: no answer came. Trying again never saves it twice. */
  unsure?: boolean;
  /** Requests done before it failed. */ done?: number; total?: number;
  retry?: () => void; discard?: () => void;
  /** Takes the change back once `retry` has put it on its way again. */
  undo?: () => void;
}
/** online; offline (no network); signed-out (401); error (the server does not answer). */
export type Connectivity = 'online' | 'offline' | 'signed-out' | 'error';
export interface SyncResult { accounts_upserted: number; transactions_inserted: number; errors: string[] }
export interface SyncGuard { ok: boolean; minutesAgo: number | null }

const r2 = (n: number) => Math.round((n + Number.EPSILON * Math.sign(n)) * 100) / 100;
const inRange = (d: string, s?: string | null, e?: string | null) => (!s || d >= s) && (!e || d <= e);
const clone = <X>(x: X): X => structuredClone(x);
const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);
const hasId = (x: any): x is { id: number } => !!x && typeof x === 'object' && 'id' in x;
const pick = (o: any, ks: readonly string[]): any => Object.fromEntries(ks.filter((k) => o[k] !== undefined).map((k) => [k, o[k]]));
/** Takes one change (prev → next) back out of `cur`, leaving every later change to other rows or fields in place. */
function revert(cur: any, prev: any, next: any): any {
  if (same(prev, next)) return cur;
  if (Array.isArray(prev) && Array.isArray(next) && Array.isArray(cur) && [...prev, ...next].every(hasId)) {
    const p = new Map(prev.map((x) => [x.id, x])), n = new Map(next.map((x) => [x.id, x]));
    const out = cur.filter((x) => p.has(x.id) || !n.has(x.id)).map((x) => (p.has(x.id) && n.has(x.id) ? revert(x, p.get(x.id), n.get(x.id)) : x));
    prev.forEach((x, i) => { if (!n.has(x.id) && !out.some((o) => o.id === x.id)) out.splice(Math.min(i, out.length), 0, clone(x)); });
    return out;
  }
  if (prev && next && cur && [prev, next, cur].every((x) => typeof x === 'object' && !Array.isArray(x))) {
    const out = { ...cur };
    for (const k of new Set([...Object.keys(prev), ...Object.keys(next)])) {
      if (same(prev[k], next[k])) continue;
      if (!(k in prev)) delete out[k]; else out[k] = revert(cur[k], prev[k], next[k]);
    }
    return out;
  }
  return clone(prev);
}

export const FLOW_LABEL: Readonly<Record<string, string>> = { income: 'Income', investment_income: 'Investment income', spending: 'Spending', fees: 'Fees', transfer: 'Transfers', portfolio: 'Portfolio', unclassified: 'Unclassified' };
export const BUCKET_LABEL: Readonly<Record<string, string>> = { mortgage: 'Mortgage', taxes: 'Taxes', rent: 'Rent', card_spending: 'Credit-card charges (tracked)', bank_debits: 'Bank debits (utilities / direct bills)', cc_payment_untracked: 'CC payments to non-tracked cards', untagged_eft: 'Untagged EFTs', other: 'Other brokerage outflows', other_simplefin: 'Other SimpleFIN outflows', cc_payment: 'Credit-card payments (transfer)' };
const NET_FLOWS = new Set(['income', 'investment_income', 'spending', 'fees']);
export const labelled = (r: T.LedgerRow): T.LedgerRow => (r.flow_label !== undefined ? r : { ...r, flow_label: FLOW_LABEL[r.flow] ?? r.flow, bucket_label: r.bucket ? BUCKET_LABEL[r.bucket] ?? r.bucket : null });

const CAT = (id: number) => `/simplefin/category-rules/${id}`, FLOW = (id: number) => `/flow-rules/${id}`, ASSET = (id: number) => `/manual-assets/${id}`;
type IdKind = 'catRule' | 'flowRule' | 'asset';
const KEY_OF = { catRule: K.categoryRules, flowRule: K.flowRules, asset: K.assets } as const;
const ASSET_IN = ['name', 'type', 'value', 'as_of', 'notes', 'source_url', 'mortgage_balance', 'closing_cost_pct'] as const;
/** What names a forecast bill, which has no id; and what the API keeps to list it by. */
const BILL_ID = ['merchant_key', 'source', 'charge_min', 'charge_max'] as const, BILL_IN = [...BILL_ID, 'merchant_label', 'predicted_amount', 'cadence', 'last_actual_date'] as const;
/** Fields only the server sets. */
const FROM_ANSWER = ['created_at', 'source', 'last_refreshed_at'] as const;
/** A rule or asset, whatever its id is by now. Ids are not identities: SQLite gives a freed one to the next row. Changes hold on to this and ask for the id when a request is built. */
interface Ent {
  /** Its id in the lists here: the server's, or a placeholder until there is one. */
  id: number;
  /** When the server made it: another row may get its id later, never with the same age. */
  born?: string;
  /** The server has it no more. */
  gone: boolean;
  /** The same thing under another handle. */
  same?: Ent;
  /** Its row as it was when it was taken off the screen. */
  row?: any;
}
interface CatState { c: string | null; m: boolean }
interface CatEdit extends CatState { set: string | null; sm: boolean }
/** What an undo put back (c, m), and what the row said until then. */
type CatUndo = CatEdit;
const clampInt = (n: unknown, lo: number, hi: number, d: number) => (typeof n === 'number' && Number.isFinite(n) ? Math.min(hi, Math.max(lo, Math.round(n))) : d);
export interface CategoryRuleBody { pattern: string; category: string; priority?: number }
export interface FlowRuleBody { pattern: string; flow: string; applies_to?: 'any' | 'inflow' | 'outflow'; priority?: number; note?: string | null }
const catBody = (b: CategoryRuleBody) => ({ pattern: b.pattern, category: normCategory(b.category) ?? '', priority: clampInt(b.priority, 0, 10000, 100) });
const flowBody = (b: FlowRuleBody) => ({ pattern: b.pattern, flow: b.flow, applies_to: b.applies_to ?? 'any', priority: clampInt(b.priority, 0, 1000, 50), note: b.note ? b.note.slice(0, 200) : null });
const yearOf = (d: string) => d.slice(0, 4);

export class FinanceServer {
  mode: Mode = 'normal';
  networth: T.NetWorthPoint[]; ledger: T.LedgerRow[]; tx: T.SfTx[]; activities: T.Activity[];
  protected g: Record<string, any>;
  /** Responses as they came, before any change made here. */
  protected fetched: Record<string, any>;
  protected series: Record<string, any[]>;
  private listeners = new Set<(what: string) => void>();
  private day: string;
  private clock: () => number;
  /** Ids of things made here until the server has named them. Never an id of the server. */
  private seq = PLACEHOLDER;
  /** Things by the id they have now; by the placeholders they had; by the id they had when they were removed (for open pages only, never for a request). */
  private ents = new Map<string, Ent>();
  private placed = new Map<string, Ent>();
  private left = new Map<string, Ent>();
  /** Answers given to a request that had been carried out before. */
  protected replayed = new WeakSet<object>();
  /** Numbers the changes made here. */
  protected changes = 0;

  constructor(d: FinanceData, o: { today?: string; now?: () => number } = {}) {
    const t0 = Date.now(), base = d.nowMs;
    this.day = o.today ?? d.today;
    this.clock = o.now ?? (base === undefined ? Date.now : () => base + Date.now() - t0);
    this.g = d.get; this.fetched = { ...d.get }; this.series = d.series; useHoldings(d.get[K.accounts]);
    this.networth = d.networth; this.ledger = d.ledger.map(labelled); this.tx = d.tx; this.activities = d.activities;
  }
  /** Calendar day in New York. */
  get today(): string { return this.day; }
  /** Moves to another day; every selector follows. */
  setToday(d: string): void { if (d !== this.day) { this.day = d; this.emit('day'); } }
  /** Server time: UTC, no zone, like the API. */
  now(): string { return new Date(this.clock()).toISOString().slice(0, -1); }
  protected nowMs(): number { return this.clock(); }
  /** The clock, epoch ms, always on `today` (a demo that travels keeps its own day). */
  clockMs(): number { const t = this.clock(); return etDayOf(t) === this.today ? t : toDate(this.today).getTime() + 19 * 3600_000; }
  /** When the prices here were read, epoch ms; null when nobody says. */
  pricedMs(): number | null { return null; }

  subscribe(fn: (what: string) => void): () => void { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }
  /** Counts every change (data, mutation or undo). Cached selectors compare it, so they never depend on listener order. */
  version = 0;
  /** Demo states. Subscribers (topic "mode") and caches follow. */
  setMode(mode: Mode): void { if (mode !== this.mode) { this.mode = mode; this.emit('mode'); } }
  protected emit(what: string): void { this.version++; this.notify(what); }
  /** Tells subscribers without throwing selector caches away: no data moved. */
  protected notify(what: string): void { for (const f of [...this.listeners]) try { f(what); } catch (e) { console.error(e); } }

  protected async gate(): Promise<void> {
    if (this.mode === 'slow') await new Promise((r) => setTimeout(r, 2500));
    if (this.mode === 'error') { await new Promise((r) => setTimeout(r, 300)); throw new ApiError(502, 'The server did not answer.'); }
  }
  /** A response by key, copied. */
  stored<X = any>(key: string): X | undefined { return this.g[key] === undefined ? undefined : clone(this.g[key]); }
  /** A response by key, not copied: read only. */
  peek<X = any>(key: string): X | undefined { return this.g[key] as X | undefined; }
  /** A response as the server sent it, without changes made here since. Read only. */
  original<X = any>(key: string): X | undefined { return this.fetched[key] as X | undefined; }
  /** "networth_3" (daily values of a Fidelity account) or "sfhist_5" (daily balances of a bank or card). */
  rowsOf<X = any>(key: string): X[] { return (this.series[key] ?? []) as X[]; }
  private async s<X>(key: string): Promise<X> { await this.gate(); const v = this.stored<X>(key); if (v === undefined) throw new ApiError(404, `No data for ${key}`); return v; }

  async stats(): Promise<T.Stats> { const s = await this.s<T.Stats>(K.stats); if (this.mode === 'stale') { const d = addDays(this.today, -4); s.simplefin_stale = true; s.last_synced = d + 'T06:00:21'; s.simplefin_last_success = d + 'T17:47:31'; s.simplefin_last_attempt_ok = false; } return s; }
  duplicates(): Promise<T.DuplicateGroup[]> { return this.s<T.DuplicateGroup[]>(K.duplicates); }
  connections(): Promise<T.Connection[]> { return this.s<T.Connection[]>(K.connections); }
  async activitiesList(p: { start?: string; end?: string; account_id?: number; limit?: number } = {}): Promise<T.Activity[]> {
    await this.gate(); if (this.mode === 'empty') return [];
    return this.activities.filter((a) => inRange(a.trade_date, p.start, p.end) && (!p.account_id || a.account_id === p.account_id)).slice(0, p.limit ?? Infinity);
  }

  /** Archived bank/card accounts hold duplicate rows; the API's summaries leave them out. */
  isArchivedSf(id: number): boolean { return !!(this.g[K.sfAccounts] ?? []).find((a: any) => a.id === id)?.archived; }
  private dups: { v: number; ids: Set<number> } | null = null;
  /** Rows that repeat another account's row (ledger reason "duplicate_of:…"). */
  isDuplicateTx(id: number): boolean {
    if (!this.dups || this.dups.v !== this.version) this.dups = { v: this.version, ids: new Set(this.ledger.filter((r) => r.source === 'simplefin' && r.reason.startsWith('duplicate_of')).map((r) => r.row_id)) };
    return this.dups.ids.has(id);
  }

  // ---------- saving: nothing to save here; LiveServer overrides these
  /** Changes not saved yet. */
  get pending(): number { return 0; }
  get connection(): Connectivity { return 'online'; }
  onSave(_fn: (e: SaveEvent) => void): () => void { return () => {}; }
  /** Applies a change and returns its undo. LiveServer also sends it. */
  protected commit(c: Change): Undo {
    const back = c.apply(); let over = false;
    this.emit(c.topic);
    return { ids: [++this.changes], label: c.label, exact: c.exact ?? true, ...(c.note ? { note: c.note } : {}), undo: () => { if (over) return; over = true; back(); this.emit(c.topic); } };
  }

  // ---------- ids
  /** The thing now shown under this id. An id that was made here leads to its thing; an id of the server only to what has it today. */
  private ent(kind: IdKind, id: number): Ent {
    const key = `${kind}:${id}`, had = id >= PLACEHOLDER ? this.placed.get(key) : this.ents.get(key);
    if (had) return this.same(had);
    const row = this.rowOf(kind, id), h: Ent = { id, gone: !row, ...(id < PLACEHOLDER && row?.created_at ? { born: row.created_at } : {}) };
    if (!h.gone) this.ents.set(key, h);
    return h;
  }
  private same(h: Ent): Ent { let x = h; for (let n = 0; x.same && n < 50; n++) x = x.same; return x; }
  /** A thing the server does not know yet. */
  private fresh(kind: IdKind, h: Ent = { id: 0, gone: false }): Ent {
    h.id = ++this.seq; h.gone = false; delete h.born;
    this.ents.set(`${kind}:${h.id}`, h); this.placed.set(`${kind}:${h.id}`, h);
    return h;
  }
  /** Its id for a request. Refuses when the server has no such thing: a made-up or freed id could be somebody else's. */
  private at(h: Ent): number {
    const x = this.same(h);
    if (x.gone) throw new GoneError('It is no longer there');
    if (x.id >= PLACEHOLDER) throw new GoneError('It was not saved');
    return x.id;
  }
  /** It can be taken back: the server has it, or will by the time the request is built (it is being put back). */
  private there(h: Ent): void { if (this.same(h).gone) throw new GoneError('It is no longer there'); }
  /** A request about it: its id, and its age so that it can be about nothing else. */
  private about(h: Ent, method: 'PATCH' | 'DELETE', path: (id: number) => string, body?: unknown): Req {
    const id = this.at(h), born = this.same(h).born;
    return { method, path: path(id), ...(body === undefined ? {} : { body }), ...(born ? { born } : {}) };
  }
  /** Current id of a rule or asset, for a page that was opened with the id it had before it was saved, or before it was removed and put back. Never used for a request. */
  resolveId(kind: IdKind, id: number): number {
    if (id < PLACEHOLDER && this.rowOf(kind, id)) return id;
    const h = id >= PLACEHOLDER ? this.placed.get(`${kind}:${id}`) : this.left.get(`${kind}:${id}`);
    return h ? this.same(h).id : id;
  }
  /** The server has named it. `row` is its answer. */
  private name(kind: IdKind, h: Ent, row: any): void {
    const to = row?.id, from = h.id;
    if (typeof to !== 'number' || (from === to && !h.gone)) return;
    const other = this.ents.get(`${kind}:${to}`), mine = this.rowOf(kind, from);
    // a row with this id and age is it, read before the answer came. Otherwise whatever had this id is gone: it has been given away.
    if (other && other !== h) { if (other.born && row.created_at ? other.born === row.created_at : this.replayed.has(row)) other.same = h; else other.gone = true; }
    if (row.created_at) h.born = row.created_at;
    this.ents.delete(`${kind}:${from}`); this.ents.set(`${kind}:${to}`, h);
    h.id = to; h.gone = false;
    if (mine) this.rows(kind, (xs) => xs.flatMap((x) => (x.id === to ? [] : x.id === from ? [{ ...x, ...pick(row, FROM_ANSWER), id: to }] : [x])));
    this.emit('reconcile');
  }
  /** What was read again no longer lists it, or lists another thing under its id: somebody else removed it. */
  private prune(kind: IdKind): void { for (const [key, h] of this.ents) if (key.startsWith(kind + ':') && h.id < PLACEHOLDER) { const row = this.rowOf(kind, h.id); if (!row || (h.born && row.created_at && row.created_at !== h.born)) { h.gone = true; this.ents.delete(key); } else if (row.created_at) h.born ??= row.created_at; } }
  /** After new answers were put in. */
  protected reconcileIds(): void { for (const k of ['catRule', 'flowRule', 'asset'] as const) this.prune(k); }

  // ---------- rows with ids of their own
  private rowOf(kind: IdKind, id: number): any { return (this.g[KEY_OF[kind]] ?? []).find((x: any) => x.id === id); }
  /** The row of this very thing: a row that has its old id now is not it. */
  private mine(kind: IdKind, h: Ent): any { const x = this.same(h); return x.gone ? undefined : this.rowOf(kind, x.id); }
  /** The same, or what it last was when it is off the screen (its delete may yet fail). */
  private last(kind: IdKind, h: Ent): any { return this.mine(kind, h) ?? this.same(h).row; }
  /** Rewrites a list of rows. */
  private rows(kind: IdKind, fn: (xs: any[]) => any[]): void { this.g[KEY_OF[kind]] = fn(this.g[KEY_OF[kind]] ?? []); }
  private put1(xs: any[], row: any, at = xs.length): any[] { return xs.some((x) => x.id === row.id) ? xs.map((x) => (x.id === row.id ? row : x)) : [...xs.slice(0, at), row, ...xs.slice(at)]; }
  private norm(kind: IdKind, row: any): any { return kind === 'asset' ? this.asset(row) : row; }
  /** Adds a row. */
  private addRow(kind: IdKind, h: Ent, make: () => any): Apply {
    return () => {
      if (h.gone) return () => {}; // made, and removed since
      this.ents.set(`${kind}:${h.id}`, h);
      this.rows(kind, (xs) => this.put1(xs, this.norm(kind, { ...make(), id: h.id })));
      return () => { this.ents.delete(`${kind}:${h.id}`); this.rows(kind, (xs) => (xs.some((x) => x.id === h.id) ? xs.filter((x) => x.id !== h.id) : xs)); };
    };
  }
  /** Takes a row out. Put back after the server has deleted it, it is a new thing there: it gets a placeholder until the server names it. */
  private removeRow(kind: IdKind, h: Ent): Apply {
    return () => {
      const id = h.id, row = this.rowOf(kind, id); let at = 0;
      this.rows(kind, (xs) => { const i = xs.findIndex((x) => x.id === id); if (i < 0) return xs; at = i; return xs.filter((x) => x.id !== id); });
      this.ents.delete(`${kind}:${id}`); this.left.set(`${kind}:${id}`, h); h.row = row;
      return (sent) => {
        if (!row) return;
        if (sent) this.fresh(kind, h); else this.ents.set(`${kind}:${id}`, h);
        this.rows(kind, (xs) => this.put1(xs, { ...row, id: h.id }, at));
      };
    };
  }
  /** Changes of each field that can still be undone, oldest first. */
  private fieldLog = new WeakMap<Ent, Map<string, { from: any; to: any }[]>>();
  /** Changes some fields of a row. Undo puts each one back, unless it was changed again since: then that later change remembers the old value instead. `put()` is what the undo has to put back on the server. */
  private patchRow1(kind: IdKind, h0: Ent, body: any, extra: any = {}): { apply: Apply; put: () => any } {
    const first = new Map<string, any>(), backTo = new Map<string, { from: any; to: any }>();
    return {
      put: () => {
        const now = this.mine(kind, h0) ?? {}, log = this.fieldLog.get(this.same(h0));
        // changed elsewhere since: left alone. Changed here since the undo: that edit has its turn after this, and may yet fail
        return Object.fromEntries([...backTo].filter(([k, e]) => [e.to, e.from].some((v) => same(now[k] ?? null, v ?? null)) || log?.get(k)?.some((x) => same(x.from ?? null, e.from ?? null))).map(([k, e]) => [k, e.from]));
      },
      apply: () => {
        const h = this.same(h0), cur = this.mine(kind, h), mine = new Map<string, { from: any; to: any }>(); backTo.clear();
        const log = this.fieldLog.get(h) ?? new Map<string, { from: any; to: any }[]>(); this.fieldLog.set(h, log);
        for (const k of Object.keys(body)) {
          // tried again after an answer was lost, and read since (or taken out since): what it changed from is known from the first time
          const now = cur ? cur[k] ?? null : undefined, from = first.has(k) && (!cur || same(now, body[k] ?? null)) ? first.get(k) : now ?? null, e = { from, to: body[k] };
          first.set(k, from); mine.set(k, e); const xs = log.get(k); if (xs) xs.push(e); else log.set(k, [e]);
        }
        const was = pick(cur ?? {}, Object.keys(extra));
        if (cur) this.rows(kind, (xs) => (xs.some((x) => x.id === h.id) ? xs.map((x) => (x.id === h.id ? this.norm(kind, { ...x, ...body, ...extra }) : x)) : xs));
        const back: Back = () => {
          const now = this.mine(kind, h), put: any = {}, at = new Map<string, number>();
          for (const [k, e] of mine) { const xs = log.get(k)!, i = xs.indexOf(e), later = xs[i + 1]; if (i >= 0) { xs.splice(i, 1); at.set(k, i); } if (later) { later.from = e.from; continue; } backTo.set(k, e); if (now && same(now[k] ?? null, e.to ?? null)) put[k] = e.from; }
          if (now && Object.keys(put).length) this.rows(kind, (xs) => (xs.some((x) => x.id === now.id) ? xs.map((x) => (x.id === now.id ? this.norm(kind, { ...x, ...put, ...was }) : x)) : xs));
          return () => {
            const cur = this.mine(kind, h), again: any = {};
            for (const [k, i] of at) { const xs = log.get(k)!, e = mine.get(k)!, later = xs[i]; xs.splice(i, 0, e); if (later) later.from = e.to; else again[k] = e.to; }
            if (cur && Object.keys(again).length) this.rows(kind, (xs) => (xs.some((x) => x.id === cur.id) ? xs.map((x) => (x.id === cur.id ? this.norm(kind, { ...x, ...again, ...extra }) : x)) : xs));
            return back;
          };
        };
        return back;
      },
    };
  }

  // ---------- local edits
  /** A change of one stored list whose ids never change. Undo takes back this change only: a later edit to another row survives. */
  private list(key: string, fn: (xs: any[]) => any[]): Apply {
    return () => {
      const prev = clone(this.g[key] ?? []), next = fn(clone(prev)); this.g[key] = clone(next);
      return () => { this.g[key] = revert(this.g[key] ?? [], prev, next); };
    };
  }
  /** Changes of each row's category that can still be undone, oldest first. */
  private catLog = new Map<number, CatEdit[]>();
  /** Sets categories of bank/card rows. Undo puts back what was there, unless the row was filed again since: then that later change remembers it instead. `back` collects what an undo put back. */
  private setCategories(cats: ReadonlyMap<number, string | null>, manual: (id: number) => boolean | null, first: Map<number, CatState>, back?: Map<number, CatUndo>): Apply {
    return () => {
      const mine = new Map<number, CatEdit>(); back?.clear();
      const led = (f: (id: number) => string | null | undefined) => { for (const r of this.ledger) if (r.source === 'simplefin') { const v = f(r.row_id); if (v !== undefined) r.type_or_category = v ?? ''; } };
      for (const t of this.tx) if (cats.has(t.id)) {
        const set = cats.get(t.id) ?? null, sm = manual(t.id) ?? t.category_manual;
        // tried again after an answer was lost, and read since: it stands at the new value already, and what it was is known from the first time
        const was = first.has(t.id) && (t.category ?? null) === set && t.category_manual === sm ? first.get(t.id)! : { c: t.category ?? null, m: t.category_manual };
        first.set(t.id, was);
        const e: CatEdit = { ...was, set, sm }; mine.set(t.id, e); const log = this.catLog.get(t.id); if (log) log.push(e); else this.catLog.set(t.id, [e]); t.category = set; t.category_manual = sm;
      }
      led((id) => mine.get(id)?.set);
      const undo: Back = () => {
        const gone = new Map<number, string | null>(), rows = new Map(this.tx.map((t) => [t.id, t])), was = new Map<number, number>();
        for (const [id, e] of mine) {
          const log = this.catLog.get(id)!, at = log.indexOf(e), later = log[at + 1], t = rows.get(id); log.splice(at, 1); was.set(id, at);
          if (later) { later.c = e.c; later.m = e.m; } else if (t && (t.category ?? null) === e.set && t.category_manual === e.sm) { t.category = e.c; t.category_manual = e.m; gone.set(id, e.c); back?.set(id, e); }
        }
        led((id) => gone.get(id));
        return () => {
          const again = new Map<number, string | null>(), now = new Map(this.tx.map((t) => [t.id, t]));
          for (const [id, i] of was) { const log = this.catLog.get(id)!, e = mine.get(id)!, later = log[i], t = now.get(id); log.splice(i, 0, e); if (later) { later.c = e.set; later.m = e.sm; } else if (t) { t.category = e.set; t.category_manual = e.sm; again.set(id, e.set); } }
          led((id) => again.get(id));
          return undo;
        };
      };
      return undo;
    };
  }
  /** Moves ledger rows to another flow; undo leaves rows alone that were moved again since. */
  private setFlows(keys: ReadonlySet<string>, flow: string, reason: string, pair?: string): () => void {
    const counts = NET_FLOWS.has(flow), was = new Map<string, any>();
    for (const r of this.ledger) if (keys.has(r.key)) {
      was.set(r.key, pick(r, ['flow', 'flow_label', 'counts_toward_net', 'net_amount', 'reason', 'bucket', 'bucket_label', 'pair_id']));
      Object.assign(r, { flow, flow_label: FLOW_LABEL[flow] ?? flow, counts_toward_net: counts, net_amount: counts ? r.amount : 0, reason }, pair ? { pair_id: pair, bucket: null, bucket_label: null } : {});
    }
    return () => { for (const r of this.ledger) { const w = was.get(r.key); if (w && r.reason === reason && r.flow === flow) Object.assign(r, w); } };
  }
  /** Several local edits as one. */
  private all(...fs: Apply[]): Apply {
    const on = (how: Apply[]): Back => { const back = how.map((f) => f()); return (sent) => { const redo: (Redo | void)[] = new Array(fs.length); for (let i = back.length - 1; i >= 0; i--) redo[i] = back[i]!(sent); return () => on(redo.map((r, i) => r ?? fs[i]!)); }; };
    return () => on(fs);
  }

  // ---------- categories
  private rulesNow() { return compileRules(this.g[K.categoryRules] ?? []); }
  /** Rows these new rules would file, and where: the rows they win, other rules included. Nothing else moves. */
  claims(drafts: readonly CategoryRuleBody[]): Map<number, string | null> {
    const first = Number.MAX_SAFE_INTEGER - drafts.length, will = compileRules([...(this.g[K.categoryRules] ?? []), ...drafts.map((d, i) => ({ id: first + i, ...catBody(d) }))]), out = new Map<number, string | null>();
    for (const t of this.tx) { if (t.category_manual) continue; const w = ruleOf(will, categoryText(t), t.amount); if (w && w.id >= first && (t.category ?? null) !== w.category) out.set(t.id, w.category); }
    return out;
  }
  /** Rows an edited rule would file, and rows it filed and would leave to the other rules. */
  editClaims(id: number, draft: CategoryRuleBody): Map<number, string | null> {
    const have = this.g[K.categoryRules] ?? [], old = have.find((x: any) => x.id === id), out = new Map<number, string | null>();
    if (!old) return out;
    const was = compileRules(have), will = compileRules(have.map((x: any) => (x === old ? { ...x, ...catBody(draft) } : x)));
    for (const t of this.tx) {
      if (t.category_manual) continue;
      const text = categoryText(t), a = ruleOf(was, text, t.amount), b = ruleOf(will, text, t.amount), c = t.category ?? null, to = b?.category ?? null;
      if (c !== to && (b?.id === id || (a?.id === id && c === a.category))) out.set(t.id, to);
    }
    return out;
  }
  /** Rows whose category is not what the rules would give, say because their rule was deleted: the nightly run changes them. */
  drift(): number { return drifted(this.tx, this.rulesNow()).length; }
  private static setRows = (rows: { id: number; category: string | null; manual: boolean; expect?: { category: string | null; manual: boolean } }[]): Req | null => (rows.length ? { method: 'POST', path: '/simplefin/transactions/categories', body: { rows } } : null);
  private static putBack = (back: ReadonlyMap<number, CatUndo>): Req | null => FinanceServer.setRows([...back].map(([id, e]) => ({ id, category: e.c, manual: e.m, expect: { category: e.set, manual: e.sm } })));
  /** Rows as the server left them. */
  private takeRows(rows: readonly { id: number; category: string | null; category_manual?: boolean }[] | undefined): void {
    if (!Array.isArray(rows) || !rows.length) return;
    const by = new Map(rows.map((r) => [r.id, r]));
    for (const t of this.tx) { const r = by.get(t.id); if (r) { t.category = r.category; if (r.category_manual !== undefined) t.category_manual = r.category_manual; } }
    for (const r of this.ledger) if (r.source === 'simplefin') { const x = by.get(r.row_id); if (x) r.type_or_category = x.category ?? ''; }
  }

  /** Sets a category by hand, all rows or none. Undo puts each row back as it was, filed by hand or by a rule. */
  patchTransaction(ids: number | number[], body: { category: string | null }, label = 'Category changed'): Undo {
    const category = normCategory(body.category), want = new Set(Array.isArray(ids) ? ids : [ids]), manual = category !== null;
    const rows = this.tx.filter((t) => want.has(t.id)), cats = new Map(rows.map((t) => [t.id, category])), back = new Map<number, CatUndo>();
    const years = [...new Set(rows.filter((t) => t.amount > 0).flatMap((t) => [yearOf(t.posted), yearOf(addDays(t.posted.slice(0, 10), -1))]))];
    return this.commit({
      topic: 'transactions', label, apply: this.setCategories(cats, () => manual, new Map(), back),
      send: {
        steps: [() => FinanceServer.setRows(rows.map((t) => ({ id: t.id, category, manual })))],
        done: (as, on) => { if (on) this.takeRows(as[0]?.rows?.filter((r: any) => this.tx.some((t) => t.id === r.id && (t.category ?? null) === category))); },
        inverse: () => [() => FinanceServer.putBack(back)],
        undone: (as) => this.takeRows(as[0]?.rows?.filter((r: any) => !r.applied)),
        touches: ['tx', 'ledger'], refetch: ['subs', 'bills', ...years.flatMap((y) => ['ledger:' + y, 'tx:' + y]), ...(years.length ? ['burn'] : [])],
      },
    });
  }

  /** Runs the rules on these rows only; the answer says what each one was. */
  private static categorize = (ids: Iterable<number>): Req | null => { const tx_ids = [...ids]; return tx_ids.length ? { method: 'POST', path: '/simplefin/categorize', body: { tx_ids } } : null; };
  /** What a run of the rules changed that is not known here: undone with the rest. */
  private static also = (answer: any, back: Map<number, CatUndo>, known: ReadonlyMap<number, unknown>): void => { for (const r of answer?.rows ?? []) if (!known.has(r.id)) back.set(r.id, { c: r.was, m: false, set: r.category, sm: false }); };

  /** Adds category rules (a pattern too long for one becomes several) and files the rows they claim: POST each rule, then POST /simplefin/categorize for those rows (a new rule alone files nothing). */
  createCategoryRules(label: string, drafts: readonly CategoryRuleBody[], claims: ReadonlyMap<number, string | null>): Undo & { ruleIds: number[] } {
    const bodies = drafts.flatMap((d) => splitPattern(d.pattern, PATTERN_MAX.category).map((pattern) => catBody({ ...d, pattern }))), hs = bodies.map(() => this.fresh('catRule')), ids = hs.map((h) => h.id), back = new Map<number, CatUndo>();
    const u = this.commit({
      topic: 'transactions', label,
      apply: this.all(...bodies.map((b, i) => this.addRow('catRule', hs[i]!, () => ({ source: 'user', created_at: this.now(), ...b }))), this.setCategories(claims, () => null, new Map(), back)),
      send: {
        steps: [...bodies.map((b) => (): Req => ({ method: 'POST', path: '/simplefin/category-rules', body: b })), () => FinanceServer.categorize(claims.keys())],
        done: (as, on) => { hs.forEach((h, i) => { if (as[i]) this.name('catRule', h, as[i]); }); if (on) this.takeRows(as[bodies.length]?.rows); },
        inverse: (as) => [
          ...hs.slice(0, as.length).map((h) => (): Req => this.about(h, 'DELETE', CAT)),
          ...(as.length > bodies.length ? [() => { FinanceServer.also(as[bodies.length], back, claims); return FinanceServer.putBack(back); }] : []),
        ],
        undone: () => hs.forEach((h) => { h.gone = true; }),
        touches: ['tx', 'ledger', 'catRules'], refetch: ['tx', 'ledger', 'catRules', 'subs', 'bills', 'burn'],
      },
    });
    return { ...u, ruleIds: ids };
  }
  private static categoryRuleBack = (r: any) => ({ ...catBody(r), source: r.source === 'default' ? 'default' : 'user', ...(r.created_at ? { created_at: r.created_at } : {}) });
  /** Changes a category rule in place (it keeps its age, which decides ties) and files the rows that follow from it: one change, one undo. */
  patchCategoryRule(id: number, draft: CategoryRuleBody, label = 'Rule saved'): Undo {
    const h = this.ent('catRule', id), old = this.rowOf('catRule', h.id) ?? {}, claims = this.editClaims(h.id, draft), back = new Map<number, CatUndo>();
    const [pattern, ...more] = splitPattern(draft.pattern, PATTERN_MAX.category), first = catBody({ ...draft, pattern: pattern! }), rest = more.map((p) => catBody({ ...draft, pattern: p })), hs = rest.map(() => this.fresh('catRule'));
    const edit = this.patchRow1('catRule', h, first, { source: 'user' }), n = 1 + rest.length;
    return this.commit({
      topic: 'rules', label, exact: old.source !== 'default', note: old.source === 'default' ? INEXACT.deleteCategoryRule : undefined,
      apply: this.all(edit.apply, ...rest.map((b, i) => this.addRow('catRule', hs[i]!, () => ({ source: 'user', created_at: this.now(), ...b }))), this.setCategories(claims, () => null, new Map(), back)),
      send: {
        can: () => this.there(h),
        steps: [() => this.about(h, 'PATCH', CAT, first), ...rest.map((b) => (): Req => ({ method: 'POST', path: '/simplefin/category-rules', body: b })), () => FinanceServer.categorize(claims.keys())],
        done: (as, on) => { hs.forEach((x, i) => { if (as[i + 1]) this.name('catRule', x, as[i + 1]); }); if (on) this.takeRows(as[n]?.rows); },
        inverse: (as) => [
          ...(as.length ? [() => { const now = this.last('catRule', h); return this.about(h, 'PATCH', CAT, { ...catBody({ ...old, ...now, ...edit.put() }), source: old.source === 'default' ? 'default' : 'user' }); }] : []),
          ...hs.slice(0, Math.max(0, as.length - 1)).map((x) => (): Req => this.about(x, 'DELETE', CAT)),
          ...(as.length > n ? [() => { FinanceServer.also(as[n], back, claims); return FinanceServer.putBack(back); }] : []),
        ],
        touches: ['tx', 'ledger', 'catRules'], refetch: ['tx', 'ledger', 'catRules', 'subs', 'bills', 'burn'],
      },
    });
  }
  /** Rows keep their category until the rules run over everything (the nightly sync). Undo adds the rule back, in its place; nothing is filed again. */
  deleteCategoryRule(id: number): Undo {
    const h = this.ent('catRule', id), real = h.id, old = this.rowOf('catRule', real);
    return this.commit({
      topic: 'rules', label: 'Rule deleted', exact: old?.source !== 'default', note: old?.source === 'default' ? INEXACT.deleteCategoryRule : undefined, apply: this.removeRow('catRule', h),
      send: this.deletion('catRule', h, CAT, () => (old ? { method: 'POST', path: '/simplefin/category-rules', body: FinanceServer.categoryRuleBack(old) } : null), { touches: ['catRules'], refetch: ['catRules'] }),
    });
  }
  /** Removing a thing, and making it again. */
  private deletion(kind: IdKind, h: Ent, path: (id: number) => string, again: () => Req | null, o: { touches: string[]; refetch: string[] }): Send {
    let was = h.id, born = h.born, tried = false, removed: boolean | null = null;
    return {
      // it was gone before: there is nothing to put back
      can: () => { if (removed === false) throw new GoneError('It is no longer there'); },
      steps: [() => {
        // gone already: deleted elsewhere, or by a request of ours whose answer was lost. Asked again, by its key and age, the server knows which
        if (h.gone && !(tried && born)) return null;
        if (!h.gone && !(h.id >= PLACEHOLDER && was < PLACEHOLDER)) { was = this.at(h); born = this.same(h).born; }
        tried = true;
        return { method: 'DELETE', path: path(was), ...(born ? { born } : {}) };
      }],
      done: (as) => { if (h.id === was) h.gone = true; if (as.length) removed = as[0] === DELETED; },
      unsent: () => { if (h.id !== was) this.name(kind, h, { id: was }); },
      inverse: (as) => (as[0] === DELETED ? [again] : []),
      undone: (as) => {
        if (as.length) { this.name(kind, h, as[0]); return; }
        // the delete found nothing, so nothing was made again: what Undo put on the screen goes
        const id = h.id; h.gone = true; this.ents.delete(`${kind}:${id}`);
        this.rows(kind, (xs) => (xs.some((x) => x.id === id) ? xs.filter((x) => x.id !== id) : xs));
      },
      ...o,
    };
  }

  // ---------- flows
  /** Adds flow rules; the ledger is classified when it is read, so rows move with the rule and move back without it. */
  createFlowRules(label: string, drafts: readonly { body: FlowRuleBody; keys: ReadonlySet<string> }[]): Undo & { ruleIds: number[] } {
    const bodies = drafts.flatMap((d) => splitPattern(d.body.pattern, PATTERN_MAX.flow).map((pattern) => flowBody({ ...d.body, pattern }))), hs = bodies.map(() => this.fresh('flowRule')), ids = hs.map((h) => h.id);
    const u = this.commit({
      topic: 'ledger', label,
      apply: this.all(...bodies.map((b, i) => this.addRow('flowRule', hs[i]!, () => ({ source: 'user', created_at: this.now(), ...b }))), ...drafts.map((d) => () => this.setFlows(d.keys, d.body.flow, 'user_rule:' + d.body.flow))),
      send: {
        steps: bodies.map((b) => (): Req => ({ method: 'POST', path: '/flow-rules', body: b })),
        done: (as) => hs.forEach((h, i) => { if (as[i]) this.name('flowRule', h, as[i]); }),
        inverse: (as) => hs.slice(0, as.length).map((h) => (): Req => this.about(h, 'DELETE', FLOW)),
        undone: () => hs.forEach((h) => { h.gone = true; }),
        touches: ['ledger', 'flowRules'], refetch: ['ledger', 'flowRules', 'burn', 'bills'],
      },
    });
    return { ...u, ruleIds: ids };
  }
  private static flowRuleBack = (r: any) => ({ ...flowBody(r), source: r.source === 'default' ? 'default' : 'user' });
  /** The API replaces the whole rule, so the rest of it is sent along. */
  patchFlowRule(id: number, b: Partial<FlowRuleBody>): Undo {
    const h = this.ent('flowRule', id), old = this.rowOf('flowRule', h.id) ?? {}, next = flowBody({ ...old, ...b }), edit = this.patchRow1('flowRule', h, next, { source: 'user' });
    const put = (body: () => unknown) => (): Req => this.about(h, 'PATCH', FLOW, body());
    return this.commit({
      topic: 'rules', label: 'Rule saved', apply: edit.apply,
      send: { can: () => this.there(h), steps: [put(() => next)], inverse: () => [put(() => FinanceServer.flowRuleBack({ ...old, ...this.last('flowRule', h), ...edit.put(), source: old.source }))], touches: ['flowRules', 'ledger'], refetch: ['ledger', 'flowRules', 'burn', 'bills'] },
    });
  }
  deleteFlowRule(id: number): Undo {
    const h = this.ent('flowRule', id), old = this.rowOf('flowRule', h.id);
    return this.commit({
      topic: 'rules', label: 'Rule deleted', apply: this.removeRow('flowRule', h),
      send: this.deletion('flowRule', h, FLOW, () => (old ? { method: 'POST', path: '/flow-rules', body: { ...FinanceServer.flowRuleBack(old), ...(old.created_at ? { created_at: old.created_at } : {}) } } : null), { touches: ['flowRules', 'ledger'], refetch: ['ledger', 'flowRules', 'burn', 'bills'] }),
    });
  }
  private activityPair(label: string, ids: number[], step: Req, placeholder: string): Undo {
    let pair = placeholder; const keys = new Set(ids.map((id) => 'brokerage:' + id)), set = new Set(ids);
    const years = [...new Set(this.activities.filter((a) => set.has(a.id)).map((a) => yearOf(a.trade_date)))];
    const tag = () => { const was = new Map<number, string | null>(); for (const a of this.activities) if (set.has(a.id)) { was.set(a.id, a.transfer_pair_id ?? null); a.transfer_pair_id = pair; } return () => { for (const a of this.activities) if (was.has(a.id) && a.transfer_pair_id === pair) a.transfer_pair_id = was.get(a.id)!; }; };
    return this.commit({
      topic: 'activities', label, apply: this.all(tag, () => this.setFlows(keys, 'transfer', 'paired', pair)),
      send: {
        steps: [() => step],
        done: (as) => { const p = as[0]?.pair_id; if (typeof p !== 'string') return; for (const a of this.activities) if (set.has(a.id) && a.transfer_pair_id === pair) a.transfer_pair_id = p; for (const r of this.ledger) if (keys.has(r.key) && r.pair_id === pair) r.pair_id = p; pair = p; },
        inverse: (as) => (as.length ? [() => ({ method: 'DELETE', path: `/activities/pair/${encodeURIComponent(pair)}` })] : []),
        // the server refuses to pair while it syncs
        afterSync: true,
        touches: ['activities', 'ledger'], refetch: [...years.flatMap((y) => ['activities:' + y, 'ledger:' + y]), 'burn', 'bills'],
      },
    });
  }
  /** Takes a Fidelity row out of cash flow. Undo deletes the IGNORE- pair the API made for it. */
  excludeActivity(id: number): Undo { return this.activityPair('Excluded from cash flow', [id], { method: 'POST', path: `/activities/${id}/exclude` }, 'excluded:' + id); }
  /** Cancels two Fidelity rows of opposite sign against each other. */
  pairActivities(a: number, b: number): Undo { return this.activityPair('Paired', [a, b], { method: 'POST', path: '/activities/pair', body: { activity_ids: [a, b] } }, `paired:${a}:${b}`); }

  // ---------- accounts and things owned
  private patchRow(key: string, topic: string, label: string, id: number, b: any, path: string, o: { touches: string[]; refetch: string[]; note?: string }): Undo {
    const old = (this.g[key] ?? []).find((x: any) => x.id === id) ?? {}, prev = Object.fromEntries(Object.keys(b).map((k) => [k, old[k] ?? null]));
    return this.commit({ topic, label, exact: !o.note, note: o.note, apply: this.list(key, (xs) => xs.map((x) => (x.id === id ? { ...x, ...b } : x))), send: { steps: [() => ({ method: 'PATCH', path, body: b })], inverse: () => [() => ({ method: 'PATCH', path, body: prev })], touches: o.touches, refetch: o.refetch } });
  }
  private static archiveLabel = (b: { archived?: boolean }) => (b.archived === undefined ? 'Account updated' : b.archived ? 'Account archived' : 'Account restored');
  patchAccount(id: number, b: { archived?: boolean; type?: string }): Undo {
    const body = pick(b, ['archived', 'type']);
    return this.patchRow(K.accounts, 'accounts', FinanceServer.archiveLabel(b), id, body, `/accounts/${id}`, { touches: ['accounts'], refetch: ['accounts', 'changes', 'intraday', 'networth', 'burn', 'cashDrag', 'projection'], note: 'type' in body ? INEXACT.accountType : undefined });
  }
  patchSfAccount(id: number, b: { archived?: boolean; kind?: string }): Undo {
    const body = pick(b, ['archived', 'kind']), dup = () => (this.g[K.duplicates] ?? []).some((g: any) => g.suggested_archive.includes(id));
    const old = (this.g[K.sfAccounts] ?? []).find((x: any) => x.id === id) ?? {}, prev = Object.fromEntries(Object.keys(body).map((k) => [k, old[k]])), path = `/simplefin/accounts/${id}`;
    return this.commit({
      topic: 'accounts', label: FinanceServer.archiveLabel(b), apply: this.list(K.sfAccounts, (xs) => xs.map((x) => (x.id === id ? { ...x, ...body, counted: b.archived === undefined ? x.counted : !b.archived && !dup() } : x))),
      send: { steps: [() => ({ method: 'PATCH', path, body })], inverse: () => [() => ({ method: 'PATCH', path, body: prev })], touches: ['sf', 'ledger'], refetch: ['sf', 'sfChanges', 'dups', 'networth', 'ledger', 'burn', 'subs', 'bills'] },
    });
  }
  private asset(x: any) { return { ...x, equity: r2(x.value - (x.mortgage_balance ?? 0)), net_equity: r2(x.value * (1 - x.closing_cost_pct / 100) - (x.mortgage_balance ?? 0)) }; }
  /** Only the fields given are sent, so a value that changed elsewhere meanwhile stays. */
  patchAsset(id: number, b: any): Undo { return this.patchOwned('asset', id, pick(b, ASSET_IN), 'assets', 'Saved', ASSET, ['assets'], ['assets']); }
  private patchOwned(kind: 'asset', id: number, body: any, topic: string, label: string, path: (n: number) => string, touches: string[], refetch: string[]): Undo {
    const h = this.ent(kind, id), edit = this.patchRow1(kind, h, body);
    const put = (o: () => any) => (): Req | null => { const b = o(), r = this.about(h, 'PATCH', path, b); return Object.keys(b).length ? r : null; };
    return this.commit({ topic, label, apply: edit.apply, send: { can: () => this.there(h), steps: [put(() => body)], inverse: () => [put(edit.put)], touches, refetch } });
  }
  createAsset(b: any): Undo {
    const h = this.fresh('asset'), body = pick({ closing_cost_pct: 10, as_of: this.today, ...b }, ASSET_IN);
    return this.commit({
      topic: 'assets', label: 'Added', apply: this.addRow('asset', h, () => ({ notes: null, source_url: null, mortgage_balance: null, last_refreshed_at: null, ...body })),
      send: this.creation('asset', h, { method: 'POST', path: '/manual-assets', body }, ASSET, { touches: ['assets'], refetch: ['assets'] }),
    });
  }
  private creation(kind: IdKind, h: Ent, make: Req, path: (id: number) => string, o: { touches: string[]; refetch: string[] }): Send {
    return { steps: [() => make], done: (as) => this.name(kind, h, as[0]), inverse: (as) => (as.length ? [() => this.about(h, 'DELETE', path)] : []), undone: () => { h.gone = true; }, ...o };
  }
  deleteAsset(id: number): Undo {
    const h = this.ent('asset', id), old = this.rowOf('asset', h.id);
    return this.commit({
      topic: 'assets', label: 'Removed', exact: !old?.last_refreshed_at, note: old?.last_refreshed_at ? INEXACT.deleteAsset : undefined, apply: this.removeRow('asset', h),
      send: this.deletion('asset', h, ASSET, () => (old ? { method: 'POST', path: '/manual-assets', body: pick(old, ASSET_IN) } : null), { touches: ['assets'], refetch: ['assets'] }),
    });
  }
  /** Reads the value again from its link. LiveServer asks the API; here nothing new is found. */
  async refreshAsset(id: number): Promise<Undo> { await this.gate(); return this.assetValue(id, null); }
  /** Id and age of a thing, for a request of its own. */
  protected rowFor(kind: IdKind, id: number): { id: number; born?: string } { const h = this.ent(kind, id); return { id: this.at(h), born: this.same(h).born }; }
  /** Files a value read by the server (null: the same value, checked now). */
  protected assetValue(id: number, value: number | null): Undo {
    const h = this.ent('asset', id), old = this.rowOf('asset', h.id) ?? {}, edit = this.patchRow1('asset', h, { value: value ?? old.value, as_of: this.today, last_refreshed_at: this.now() });
    return this.commit({
      topic: 'assets', label: 'Value checked', exact: false, note: INEXACT.refreshAsset, apply: edit.apply,
      send: { can: () => this.there(h), steps: [], inverse: () => [() => { const body = pick(edit.put(), ['value', 'as_of']); return Object.keys(body).length ? this.about(h, 'PATCH', ASSET, body) : null; }], touches: ['assets'], refetch: ['assets'] },
    });
  }

  // ---------- bills
  /** A bill that is over leaves the forecast (its subscription stops), or comes back. */
  setBillEnded(bill: T.Bill | T.EndedBill, ended = true): Undo {
    const body = pick(bill, BILL_IN), id = pick(bill, BILL_ID), other = (x: any) => !same(pick(x, BILL_ID), id);
    const put = (on: boolean): Req => ({ method: 'PUT', path: '/ended-bills', body: { ...body, ended: on } });
    return this.commit({
      topic: 'bills', label: ended ? 'Marked as ended' : 'Put back',
      apply: () => {
        const was = this.g[K.bills]; if (!was) return () => {};
        const set = (x: any, bills: any[], over: any[]) => (this.g[K.bills] = { ...x, bills: [...x.bills.filter(other), ...bills].sort((a, b) => a.predicted_date.localeCompare(b.predicted_date)), ended: [...over, ...(x.ended ?? []).filter(other)] });
        // put back: its dates come with the next answer
        const now = set(was, [], ended ? [{ ...body, ended_on: this.today }] : []);
        return () => { const x = this.g[K.bills]; if (x === now) this.g[K.bills] = was; else if (x) set(x, ended ? was.bills.filter((b: any) => !other(b)) : [], (was.ended ?? []).filter((b: any) => !other(b))); };
      },
      send: { steps: [() => put(ended)], inverse: () => [() => put(!ended)], touches: ['bills'], refetch: ['bills', 'subs'] },
    });
  }

  // ---------- notes and sync
  setSubscriptionNote(merchant_key: string, note: string): Undo {
    const text = note.trim().slice(0, 500), row = () => (this.g[K.subscriptions]?.subscriptions ?? []).find((s: any) => s.merchant_key === merchant_key), old = row(), prev = old?.note ?? '', key = old?.note_key ?? null;
    const set = (v: string, nk: string | null) => { const all = this.g[K.subscriptions]; if (all) this.g[K.subscriptions] = { ...all, subscriptions: all.subscriptions.map((s: any) => (s.merchant_key === merchant_key ? { ...s, note: v, note_key: nk } : s)) }; };
    const put = (v: string, replaces: string | null): Req => ({ method: 'PUT', path: `/simplefin/subscription-notes/${encodeURIComponent(merchant_key).replace(/%2F/g, '/')}`, body: { note: v, replaces } });
    let mine = true;
    return this.commit({
      // written again since: that later note stays
      topic: 'subscriptions', label: 'Note saved', apply: () => { set(text, text ? merchant_key : null); return () => { mine = (row()?.note ?? '') === text; if (mine) set(prev, key); }; },
      send: { steps: [() => put(text, key)], inverse: () => [() => (mine ? put(prev, null) : null)], touches: ['subs'], refetch: ['subs'] },
    });
  }
  /** Whether a bank sync now is a good idea, as far as is known here. Not when nobody knows when the last one was. Brokerage syncs are not limited. */
  syncGuard(which: 'brokerage' | 'bank' | 'all' = 'all'): SyncGuard {
    if (which === 'brokerage') return { ok: true, minutesAgo: null };
    const at = this.g[K.stats]?.simplefin_last_attempt as string | null | undefined;
    if (!at) return { ok: false, minutesAgo: null };
    const m = Math.floor((this.nowMs() - Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(at) ? at : at + 'Z')) / 60000);
    return { ok: !(m >= 0 && m < SYNC_GUARD_MINUTES), minutesAgo: m };
  }
  /** Asks the bank and brokerage feeds for news. Only from a control the person pressed. Throws SyncGuardError when too soon, unless forced. */
  async sync(which: 'brokerage' | 'bank' | 'all' = 'all', o: { force?: boolean } = {}): Promise<SyncResult> {
    const guard = this.syncGuard(which); if (!guard.ok && !o.force) throw new SyncGuardError(guard.minutesAgo);
    return this.runSync(which);
  }
  protected async runSync(which: 'brokerage' | 'bank' | 'all'): Promise<SyncResult> {
    await new Promise((r) => setTimeout(r, 1200)); if (this.mode === 'error') throw new ApiError(502, 'The server did not answer.');
    const now = this.now(), st = { ...this.g[K.stats] };
    if (which !== 'bank') st.last_synced = now;
    if (which !== 'brokerage') Object.assign(st, { simplefin_last_success: now, simplefin_last_attempt: now, simplefin_last_attempt_label: 'Manual' });
    this.g[K.stats] = st; this.emit('stats');
    return { accounts_upserted: (this.g[K.sfAccounts] ?? []).length, transactions_inserted: 0, errors: [] };
  }
}
/** Earlier name, kept for tests and demos. */
export const MockServer = FinanceServer;
export type MockServer = FinanceServer;

/** POST /projection: annual compounding per asset class; a year of contributions lands at year end; "other" (the 529 and what has no class) does not grow. */
export function projectScenario(src: any, sc: any, req: { years: number; monthly_contribution: number; contribution_allocation?: Record<string, number> | null }): any {
  const alloc = req.contribution_allocation ?? { equity: 1 };
  const tot = Object.values(alloc).reduce((a, b) => a + b, 0) || 1;
  const rate: Record<string, number> = { equity: sc.equity_return, bond: sc.bond_return, cash: sc.cash_yield, other: 0 };
  const bal: Record<string, number> = { cash: 0, equity: 0, bond: 0, other: 0, ...src.starting_allocation };
  const pts = [{ year_offset: 0, value: src.starting_value, contributions_cumulative: 0, growth_cumulative: 0 }];
  const perYear = req.monthly_contribution * 12; let contrib = 0;
  for (let y = 1; y <= req.years; y++) {
    for (const k of Object.keys(bal)) bal[k] = bal[k]! * (1 + (rate[k] ?? 0)) + perYear * ((alloc[k] ?? 0) / tot);
    contrib += perYear;
    const v = Object.values(bal).reduce((a, b) => a + b, 0);
    pts.push({ year_offset: y, value: r2(v), contributions_cumulative: r2(contrib), growth_cumulative: r2(v - src.starting_value - contrib) });
  }
  return { ...sc, points: pts };
}
