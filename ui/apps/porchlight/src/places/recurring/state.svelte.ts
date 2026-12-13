/** The month, day and tab on Recurring. Survives folds, pages and details. */
import { app } from '../../lib/app.svelte';
import { shift, span } from './data';
export type Tab = 'list' | 'subs' | 'from';
class Rec {
  private m = $state<string | null>(null);
  day = $state<string | null>(null);
  tab = $state<Tab>('list');
  sort = $state<'cost' | 'next' | 'name'>('cost');
  get run(): string { return app.today.slice(0, 7); }
  get month(): string { return this.m ?? this.run; }
  set month(v: string) { this.m = v; if (this.day && !this.day.startsWith(v)) this.day = null; }
  get canPrev(): boolean { return this.month > span(app.s).first; }
  get canNext(): boolean { return this.month < span(app.s).last; }
  step(n: -1 | 1): void { if (n < 0 ? this.canPrev : this.canNext) this.month = shift(this.month, n); }
}
export const rec = new Rec();
