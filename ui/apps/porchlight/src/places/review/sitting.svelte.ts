/** The two queues of the review page behind one shape: this month's is the app's own sitting (shared with Home); the year's is kept here. */
import { tidy, type QueueGroup, type QueueSession, type RulePreview } from '@fm/data';
import { toasts } from '@fm/kit';
import { app } from '../../lib/app.svelte';
import { review } from '../../lib/review.svelte';
import { cat } from '../../lib/cats';
import { count, isPerson, maskName } from '../../lib/fmt';
import { haptic } from '../../lib/motion';
import { offerFor, picksFor, sureFor } from '../../lib/suggest';
export interface Block { key: string; name: string; total: number; done: boolean }
export interface Sit {
  readonly groups: QueueGroup[]; readonly blocks: Block[]; readonly total: number; always: boolean; at: string | null;
  readonly left: { count: number; total: number; merchants: number }; readonly cleared: { count: number; total: number; share: number };
  isLater(g: QueueGroup): boolean; sure(g: QueueGroup): string | null; picks(g: QueueGroup): string[]; offer(g: QueueGroup): { key: string; sure: boolean } | null; canAlways(g: QueueGroup): boolean;
  preview(g: QueueGroup, category: string): RulePreview | null; file(g: QueueGroup, category: string, always?: boolean): void; skip(g: QueueGroup): void; readonly canUndo: boolean; undo(): void;
}
class Year implements Sit {
  always = $state(false); at = $state<string | null>(null);
  private later = $state.raw<readonly string[]>([]);
  private trail = $state.raw<readonly (() => void)[]>([]);
  get canUndo(): boolean { return this.trail.length > 0; }
  undo(): void { this.trail[this.trail.length - 1]?.(); }
  private keep(): void { const t = toasts.list[toasts.list.length - 1]; if (t?.undo) this.trail = [...this.trail, t.undo]; }
  private drop(): void { this.trail = this.trail.slice(0, -1); }
  private session: QueueSession | null = null; private forServer: unknown = null; private plan: readonly { key: string; name: string; total: number }[] = [];
  private open(): QueueSession { const s = app.s; if (!this.session || this.forServer !== s) { this.session = tidy(s).session('12m'); this.forServer = s; this.plan = this.session.groups.map((g) => ({ key: g.key, name: g.name, total: g.total })); } return this.session; }
  get groups(): QueueGroup[] { void app.version; const g = this.open().groups, l = this.later; return l.length ? [...g.filter((x) => !l.includes(x.key)), ...l.flatMap((k) => g.filter((x) => x.key === k))] : g; }
  get blocks(): Block[] { const o = new Set(this.groups.map((g) => g.key)); return this.plan.map((b) => ({ ...b, done: !o.has(b.key) })); }
  get left() { void app.version; return this.open().left; }
  get cleared() { void app.version; return this.open().cleared; }
  get total(): number { return this.left.total + this.cleared.total; }
  isLater(g: QueueGroup): boolean { return this.later.includes(g.key); }
  sure(g: QueueGroup): string | null { return sureFor(app.s, g.rows); }
  picks(g: QueueGroup): string[] { return picksFor(app.s, g.rows); }
  offer(g: QueueGroup): { key: string; sure: boolean } | null { return offerFor(app.s, g.rows); }
  canAlways(g: QueueGroup): boolean { const r = g.rule; return !!r && r.safe && !isPerson(g.name, g.person); }
  preview(g: QueueGroup, category: string): RulePreview | null { void app.version; const p = g.rule?.pattern; return p ? tidy(app.s).previewRule(p, { category }) : null; }
  file(g: QueueGroup, category: string, always = this.always): void {
    const t = tidy(app.s), c = cat(category); haptic(8);
    if (always && this.canAlways(g)) { const r = t.createRule({ pattern: g.rule!.pattern, category }); app.done({ label: '', undo: () => { r.undo(); this.drop(); } }, `Always ${c.label} · ${count(r.count)} filed`, true); } else { const one = t.categorize(g.rows, category); app.done({ label: '', undo: () => { one.undo(); this.drop(); } }, `${maskName(g.name, g.person)} → ${c.label}`, true); }
    this.keep();
    this.always = false; this.at = null;
  }
  skip(g: QueueGroup): void { const before = this.later; this.later = [...before.filter((k) => k !== g.key), g.key]; this.at = null; haptic(); toasts.show('Moved to the end', { undo: () => { this.later = before; this.drop(); } }); app.hush(); this.keep(); }
}
const year = new Year();
export type Pile = 'month' | 'year' | 'questions' | 'misfiled' | 'bulk';
export const PILES: readonly Pile[] = ['month', 'year', 'questions', 'misfiled', 'bulk'];
export const sitOf = (p: Pile): Sit => (p === 'year' ? year : review);
/** What was filed this visit, newest first. An entry leaves when its change is taken back, whichever way. */
export interface Entry { id: number; name: string; person: boolean; category: string; count: number; total: number; always: boolean; keys: string[]; undo: () => void }
class Log {
  list = $state.raw<readonly Entry[]>([]); private n = 0;
  add(e: Omit<Entry, 'id' | 'undo'>): void { const undo = toasts.list[toasts.list.length - 1]?.undo ?? (() => {}); this.list = [{ ...e, id: ++this.n, undo }, ...this.list].slice(0, 60); }
}
export const log = new Log();
export function fileGroup(sit: Sit, g: QueueGroup, category: string, always?: boolean): void {
  const a = (always ?? sit.always) && sit.canAlways(g), e = { name: g.name, person: g.person, category, count: g.count, total: g.total, always: a, keys: g.rows.map((r) => r.key) };
  sit.file(g, category, always); log.add(e);
}
class View { pile = $state<Pile>('month'); list = $state(false) }
export const view = new View();
