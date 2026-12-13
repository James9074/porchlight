/** The review sitting: frozen order, "later", "always". One instance so the stack survives fold, navigation and filters. */
import { addMonths, tidy, type QueueGroup, type QueueSession, type RulePreview, type SpendRange } from '@fm/data';
import { toasts } from '@fm/kit';
import { app } from './app.svelte';
import { haptic } from './motion';
import { cat } from './cats';
import { count, isPerson, maskName } from './fmt';
import { offerFor, picksFor, sureFor } from './suggest';

class Review {
  range = $state<string>('');
  private sat = $state(0);
  private session: QueueSession | null = null;
  private forServer: unknown = null;
  /** Every merchant of the sitting and its dollars when it began, in the frozen order. */
  private plan: readonly { key: string; name: string; total: number }[] = [];
  /** Moves that can still be taken back, newest last. */
  private trail = $state.raw<readonly (() => void)[]>([]);
  private later = $state.raw<readonly string[]>([]);
  /** The card on Home, for the keys: it leaves the way it would by hand. Null while no stack is on screen. */
  hand: { el: HTMLElement; file: (category: string) => void; skip: () => void } | null = null;
  /** The keyboard was on the card that just left: the next one takes it. */
  refocus = false;
  /** Write a rule too. Remembered for the sitting, not across visits. */
  always = $state(false);
  /** The merchant the person is on; null = first. */
  at = $state<string | null>(null);

  private open(): QueueSession {
    const s = app.s; void this.sat; const range = this.range || (this.session && this.forServer === s ? String(this.session.range) : openMonth());
    if (!this.session || this.forServer !== s || this.session.range !== range) { this.session = tidy(s).session(range); this.forServer = s; this.plan = this.session.groups.map((g) => ({ key: g.key, name: g.name, total: g.total })); }
    return this.session;
  }
  /** Open groups: frozen order, set-aside ones at the end. */
  get groups(): QueueGroup[] {
    void app.version;
    const g = this.open().groups, l = this.later;
    return l.length ? [...g.filter((x) => !l.includes(x.key)), ...l.flatMap((k) => g.filter((x) => x.key === k))] : g;
  }
  /** The sitting as blocks: what it held at the start, and which are done. */
  get blocks(): { key: string; name: string; total: number; done: boolean }[] { const open = new Set(this.groups.map((g) => g.key)); return this.plan.map((b) => ({ ...b, done: !open.has(b.key) })); }
  get total(): number { return this.left.total + this.cleared.total; }
  isLater(g: QueueGroup): boolean { return this.later.includes(g.key); }
  /** The category to press without thinking, and the ones worth offering. */
  sure(g: QueueGroup): string | null { return sureFor(app.s, g.rows); }
  picks(g: QueueGroup): string[] { return picksFor(app.s, g.rows); }
  /** What a list row offers: the sure one, else the likeliest, else nothing. */
  offer(g: QueueGroup): { key: string; sure: boolean } | null { return offerFor(app.s, g.rows); }
  get canUndo(): boolean { return this.trail.length > 0; }
  undo(): void { this.trail[this.trail.length - 1]?.(); }
  /** Remember the toast's own undo, so the button, the toast and Ctrl+Z are one thing. */
  private keep(): void { const t = toasts.list[toasts.list.length - 1]; if (t?.undo) this.trail = [...this.trail, t.undo]; }
  private drop(): void { if (document.activeElement?.closest('.rs')) this.refocus = true; this.trail = this.trail.slice(0, -1); }
  get left() { void app.version; return this.open().left; }
  get cleared() { void app.version; return this.open().cleared; }
  get month(): string { void app.version; return String(this.open().range); }
  /** A new sitting when the last one is through and there is another month to look at. Called on a move, so nothing changes under the hand. */
  renew(): void { const s = this.session; if (s && this.forServer === app.s && !s.left.count && openMonth() !== String(s.range)) { this.session = null; this.trail = []; this.later = []; this.sat++; } }
  preview(g: QueueGroup, category: string): RulePreview | null { void app.version; const p = g.rule?.pattern; return p ? tidy(app.s).previewRule(p, { category }) : null; }
  /** Can "Always" be offered for this merchant? */
  canAlways(g: QueueGroup): boolean { const r = g.rule; return !!r && r.safe && !isPerson(g.name, g.person); }
  /** File a whole merchant group. */
  file(g: QueueGroup, category: string, always = this.always): void {
    const t = tidy(app.s), c = cat(category); haptic(8);
    if (always && this.canAlways(g)) { const r = t.createRule({ pattern: g.rule!.pattern, category }); app.done({ label: '', undo: () => { r.undo(); this.drop(); } }, `Always ${c.label} · ${count(r.count)} filed`, true); }
    else { const one = t.categorize(g.rows, category); app.done({ label: '', undo: () => { one.undo(); this.drop(); } }, `${maskName(g.name, g.person)} → ${c.label}`, true); }
    this.keep();
    this.always = false; this.at = null;
  }
  skip(g: QueueGroup): void {
    const before = this.later; this.later = [...before.filter((k) => k !== g.key), g.key]; this.at = null; haptic();
    toasts.show('Moved to the end', { undo: () => { this.later = before; this.drop(); } }); app.hush(); this.keep();
  }
}
/** The month that closed while it still has open purchases, then the running one. */
const openMonth = (): string => { const run = app.today.slice(0, 7), last = addMonths(run + '-01', -1).slice(0, 7), td = tidy(app.s); return !td.queue(last as SpendRange).count && td.queue(run as SpendRange).count ? run : last; };
export const review = new Review();
