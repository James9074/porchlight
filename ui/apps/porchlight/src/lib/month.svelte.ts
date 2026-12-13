/** The month the app is looking at. Opens on the running month unless nothing has posted yet: then on the one that just closed. */
import { spending, addMonths, type FinanceServer, type SpendMonth } from '@fm/data';
import { app } from './app.svelte';
class MonthState {
  /** null = automatic. */
  private chosen = $state<string | null>(null);
  core = $state(false);
  /** The month list is open. */
  picking = $state(false);
  /** The month chart as a table. */
  table = $state(false);
  get running(): string { return app.today.slice(0, 7); }
  get last(): string { return addMonths(this.running + '-01', -1).slice(0, 7); }
  get auto(): string { const m = spending(app.s).month(this.running); return !m || m.status === 'empty' ? this.last : this.running; }
  get value(): string { return this.chosen ?? this.auto; }
  set value(m: string) { this.chosen = m; }
  /** Months that can be drawn, oldest first. */
  get all(): string[] { const ms = spending(app.s).months(), own = ms.filter((m) => m.status !== 'history'); return (own.some((m) => m.month !== this.running) ? own : ms.slice(-14)).map((m) => m.month); }
  step(n: -1 | 1): void { const a = this.all, i = a.indexOf(this.value) + n; if (a[i]) this.value = a[i]!; }
  get canPrev(): boolean { return this.all.indexOf(this.value) > 0; }
  get canNext(): boolean { const a = this.all; return a.indexOf(this.value) < a.length - 1; }
}
export const month = new MonthState();
/** Months for bars: the last full ones, and the running one once something has posted in it. */
export function barMonths(s: FinanceServer, n = 12): SpendMonth[] { const sp = spending(s), run = sp.month(s.today.slice(0, 7)); return [...sp.chartMonths(n), ...(run && run.status !== 'empty' && run.status !== 'history' ? [run] : [])]; }
