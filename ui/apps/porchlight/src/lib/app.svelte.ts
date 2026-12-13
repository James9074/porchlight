/**
 * The one store: server, readiness, connection, saving, privacy, theme. Read the server through `app.s` inside $derived and it
 * re-runs on every edit and every refresh.
 */
import { ApiError, K, LiveServer, SyncGuardError, inverseNote, privacy, worthTree, spending, tidy, type FinanceServer, type Mode, type SyncResult } from '@fm/data';
import { LiveState, changeIds, guardUnload, onVisible, whileVisible, readPref, writePref, savedTheme, applyTheme, toasts, type Theme } from '@fm/kit';

export type { Mode };
export type Status = 'loading' | 'ready' | 'error';
export type Scope = 'all' | 'bank' | 'brokerage';
interface UndoLike { label: string; undo: () => void; ids?: readonly number[] }
/** A change that was rolled back because it could not be saved. `unsure`: no answer came, so it may be; trying again never saves it twice. */
export interface Unsaved { id: number; label: string; text: string; why: string; unsure: boolean; retry: () => void; discard: () => void }
/** What the last sync said, in its own words. */
export interface Synced { scope: Scope; at: number; added: number; errors: string[]; failed: boolean }

/** A request on its way keeps quiet this long before the screen says so. */
const SAVING_MS = 450, ARMED_MS = 8000;

class App {
  private server: FinanceServer | null = null;
  private tick = $state(0);
  private day = $state('');
  status = $state<Status>('loading');
  error = $state('');
  /** Demo states of the in-memory server. Development only. */
  mode = $state<Mode>('normal');
  hidden = $state(readPref('porch:hidden', false));
  theme = $state<Theme>(savedTheme());
  /** Connection, edits under way, age of the prices. Null before the first try. */
  live = $state.raw<LiveState | null>(null);
  /** Now, to a quarter of a minute. */
  clock = $state(0);
  /** Reading everything again (no bank is asked). */
  refreshing = $state(false);
  /** A refresh the person asked for did not go through. */
  refreshFailed = $state(false);
  /** The banks are being asked. */
  syncing = $state(false);
  /** A bank sync was asked for too soon: the same press again goes through. `minutes` is null when nobody knows. */
  armed = $state.raw<{ scope: Scope; minutes: number | null } | null>(null);
  synced = $state.raw<Synced | null>(null);
  /** Changes that could not be saved, oldest first. */
  unsaved = $state.raw<readonly Unsaved[]>([]);
  /** An edit has been on its way long enough to say so. */
  saving = $state(false);
  /** The other answers that follow first paint have had their time. */
  settled = $state(false);
  /** Query handed to Transactions by the palette. */
  query = $state('');
  private run = 0;
  private armTimer = 0; private saveTimer = 0;
  /** What each change was called on screen, by its number. */
  private said = new Map<number, string>();
  /** Numbers of the changes just made. */
  private made: () => number[] = () => [];

  get has(): boolean { return this.server !== null; }
  /** The server. Touches the tick so any $derived that reads it follows every edit. */
  get s(): FinanceServer { void this.tick; return this.server!; }
  get version(): number { return this.tick; }
  /** Calendar day in New York. Moves at midnight, also while the app is open. */
  get today(): string { void this.day; return this.server!.today; }
  /** Nothing to show: no account, nothing owned, no row. */
  get blank(): boolean {
    if (this.status !== 'ready') return false;
    const s = this.s; if (s.mode === 'empty') return true;
    return !s.ledger.length && [K.accounts, K.sfAccounts, K.assets].every((k) => !s.peek<unknown[]>(k)?.length);
  }
  /** Ready, with something to show. */
  get ok(): boolean { return this.status === 'ready' && !this.blank; }
  /** Whether this answer has arrived. Optional ones follow first paint; see `waiting`. */
  got(...keys: string[]): boolean { const s = this.s; return keys.every((k) => s.peek(k) !== undefined); }
  /** Still on its way, rather than missing. */
  waiting(...keys: string[]): boolean { return !this.settled && !this.got(...keys); }

  private async make(): Promise<FinanceServer> {
    if (import.meta.env.DEV || import.meta.env.MODE === 'fixture') {
      const q = new URLSearchParams(location.search);
      if (import.meta.env.MODE === 'fixture' || q.has('fixture')) return (await import('../dev/fixture')).fixtureServer(q);
    }
    return new LiveServer();
  }
  async boot(): Promise<void> {
    const id = ++this.run;
    privacy.set(this.hidden); this.status = 'loading'; this.error = '';
    try {
      const s = (this.server ??= this.attach(await this.make()));
      if (s instanceof LiveServer) await s.boot();
      if (id !== this.run) return;
      // The first reads, so the first paint has them.
      worthTree(s); spending(s).months();
      this.tick++; this.status = 'ready';
      if (s instanceof LiveServer) { s.start(); const end = () => { this.settled = true; }; void s.settled.then(end); setTimeout(end, 20_000); } else this.settled = true;
    } catch (e) {
      if (id !== this.run || (this.server && this.server.connection === 'signed-out')) return; // on its way to the sign-in
      this.error = e instanceof Error ? e.message : 'Could not load'; this.status = 'error';
      if (!(e instanceof ApiError)) console.error(e);
    }
  }
  private attach(s: FinanceServer): FinanceServer {
    this.live = new LiveState(s);
    const clock = () => { this.clock = Date.parse(s.now() + 'Z'); }; clock(); whileVisible(15_000, clock);
    s.subscribe((what) => {
      if (what === 'connection') { if (s.connection === 'online') this.refreshFailed = false; return; }
      if (what === 'status') return;
      if (what === 'saves') { this.watchSaving(); return; }
      if (what === 'day') this.day = s.today;
      this.tick++;
    });
    tidy(s).subscribe(() => { this.tick++; });
    this.made = changeIds(s);
    guardUnload(s);
    s.onSave((e) => {
      if (e.type === 'pending') { this.watchSaving(); return; }
      const text = this.said.get(e.id) ?? e.label, undid = e.label.startsWith('Undo: ');
      if (e.type === 'saved' || e.type === 'undone') this.unsaved = this.unsaved.filter((x) => x.id !== e.id);
      if (e.type !== 'failed' || e.status === 401) return;
      toasts.forget(e.id);
      const part = e.done && e.total && e.total > 1 ? `${e.done} of ${e.total} saved. ` : '';
      const gone = () => { this.unsaved = this.unsaved.filter((x) => x.id !== e.id); };
      this.unsaved = [...this.unsaved.filter((x) => x.id !== e.id), { id: e.id, label: e.label, text: undid ? `Undo: ${text}` : text, unsure: !!e.unsure, why: part + (e.error ?? ''), retry: () => { gone(); e.retry?.(); if (e.undo) toasts.show(text, { undo: e.undo, ids: [e.id] }); }, discard: () => { gone(); e.discard?.(); } }];
    });
    // Back on the network or back on the screen with nothing loaded: try again.
    const again = () => { if (this.status === 'error') void this.boot(); };
    addEventListener('online', again); onVisible(again);
    return s;
  }
  private watchSaving(): void {
    const p = this.server?.pending ?? 0;
    if (!p) { clearTimeout(this.saveTimer); this.saveTimer = 0; this.saving = false; }
    else if (!this.saving && !this.saveTimer) this.saveTimer = window.setTimeout(() => { this.saveTimer = 0; this.saving = (this.server?.pending ?? 0) > 0; }, SAVING_MS);
  }
  retry = (): void => { void this.boot(); };
  retryUnsaved = (): void => { for (const u of this.unsaved) u.retry(); };
  dropUnsaved = (): void => { for (const u of this.unsaved) u.discard(); };
  /** Development only. */
  setMode(m: Mode): void { this.mode = m; this.server?.setMode(m); }
  setHidden(v: boolean): void { this.hidden = v; privacy.set(v); writePref('porch:hidden', v); this.tick++; }
  setTheme(t: Theme): void { this.theme = t; applyTheme(t); }
  /** Toast for a finished change, with Undo. `quiet`: there is an Undo in reach already, so it is only announced. */
  done(u: UndoLike, text = u.label, quiet = false): void {
    const ids = u.ids?.length ? u.ids : this.made();
    for (const id of ids) this.said.set(id, text);
    toasts.show(text, { undo: () => u.undo(), ids }); if (quiet) this.hush();
  }
  /** Toasts that are announced, not drawn. */
  quiet = $state.raw<ReadonlySet<number>>(new Set());
  hush(): void { const t = toasts.list[toasts.list.length - 1]; if (t) this.quiet = new Set([...this.quiet, t.id].slice(-20)); }
  /** Reads everything again. Never asks the banks. */
  refresh = async (): Promise<void> => {
    const s = this.server; if (this.refreshing || !s || this.status === 'loading') return;
    if (this.status === 'error') { await this.boot(); return; }
    this.refreshing = true;
    try {
      // A quick answer still shows that something was done.
      const least = new Promise((r) => setTimeout(r, 500)), go = s instanceof LiveServer ? s.refresh() : Promise.resolve(true);
      const [fine] = await Promise.all([go, least]);
      this.refreshFailed = !fine && (s.connection === 'offline' || s.connection === 'error');
      toasts.show(this.refreshFailed ? (s.connection === 'offline' ? 'Offline' : 'Could not reach the server') : 'Up to date', this.refreshFailed ? { tone: 'error' } : {}); if (!this.refreshFailed) this.hush();
    } finally { this.refreshing = false; }
  };
  private arm(a: { scope: Scope; minutes: number | null } | null): void { clearTimeout(this.armTimer); this.armed = a; if (a) this.armTimer = window.setTimeout(() => { this.armed = null; }, ARMED_MS); }
  /** The label of a control that syncs. */
  syncWord(scope: Scope = 'all', word = 'Sync now'): string { return this.syncing ? 'Syncing…' : this.armed?.scope === scope ? 'Sync anyway' : word; }
  /** Why it asks again. */
  armedText(scope: Scope = 'all'): string { const a = this.armed; return a?.scope !== scope ? '' : a.minutes === null ? 'Last sync unknown' : a.minutes < 1 ? 'Synced just now' : `Synced ${a.minutes} min ago`; }
  /** Asks the banks and the brokerage. Only from a control that says so. Banks allow few requests a day, so soon after the last one it takes a second press. */
  async sync(scope: Scope = 'all', o: { /** The control shows the question itself. */ inline?: boolean; force?: boolean } = {}): Promise<boolean> {
    const s = this.server; if (this.syncing || !s) return false;
    const sure = o.force || this.armed?.scope === scope;
    this.arm(null); this.syncing = true;
    try {
      const r: SyncResult = await s.sync(scope, { force: !!sure });
      this.synced = { scope, at: Date.parse(s.now() + 'Z'), added: r.transactions_inserted, errors: r.errors, failed: false };
      const n = r.errors.length, what = r.transactions_inserted ? `${r.transactions_inserted.toLocaleString('en-US')} new` : 'nothing new';
      if (n) toasts.show(`Synced, ${what}. ${n === 1 ? '1 problem' : `${n} problems`}`, { tone: 'error', action: { label: 'Show', run: () => { location.hash = 'health'; } } }); else toasts.show(`Synced, ${what}`);
      return true;
    } catch (e) {
      if (e instanceof SyncGuardError) { this.ask(scope, e.minutesAgo, o.inline); return false; }
      const why = e instanceof Error ? e.message : '';
      this.synced = { scope, at: Date.parse(s.now() + 'Z'), added: 0, errors: why ? [why] : [], failed: true };
      toasts.show(`Sync failed${why ? `: ${why}` : ''}`, { tone: 'error' }); return false;
    } finally { this.syncing = false; }
  }
  /** Asks for a thing's value again (its link, on the server). */
  async checkAsset(id: number, name: string, sure = false): Promise<void> {
    if (!sure) { toasts.show(inverseNote('refreshAsset'), { action: { label: 'Check anyway', run: () => void this.checkAsset(id, name, true) }, ms: ARMED_MS }); return; }
    try { this.done(await this.s.refreshAsset(id), `${name} checked`); }
    catch (e) { toasts.show(`Could not check ${name}${e instanceof Error && e.message ? `: ${e.message}` : ''}`, { tone: 'error', ms: 8000 }); }
  }
  private ask(scope: Scope, minutes: number | null, inline = false): void {
    this.arm({ scope, minutes });
    if (!inline) toasts.show(this.armedText(scope), { action: { label: 'Sync anyway', run: () => void this.sync(scope, { force: true }) }, ms: ARMED_MS });
  }
  signIn = (): void => { location.assign('/auth/login?next=' + encodeURIComponent(location.pathname + location.search + location.hash)); };
}
export const app = new App();
