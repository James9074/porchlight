/** What the person chose on Spending and Cash flow. Lives outside the components so a fold, a page or a tab change keeps it. */
import { spending } from '@fm/data';
import { readPref, writePref } from '@fm/kit';
import { app } from '../../lib/app.svelte';
import { month } from '../../lib/month.svelte';
import type { SortBy } from './data';
class View {
  private s = $state<SortBy>(readPref('porch:catsort', 'size') as SortBy);
  get sort(): SortBy { return this.s; } set sort(v: SortBy) { this.s = v; writePref('porch:catsort', v); }
  /** Cash flow covers the month in hand or the last 12. */
  period = $state<'month' | 'year'>('month');
  /** The ranked list beside the categories. */
  top = $state<'merchants' | 'biggest'>('merchants');
  /** How far the flow splits. */
  depth = $state<'group' | 'cat'>('cat');
  get flowId(): string { return this.period === 'year' ? '12m' : month.value; }
  /** A month that can be drawn: the picked one, or the last that closed while nothing has posted. */
  get shown(): string { return spending(app.s).month(month.value)?.status === 'empty' ? month.last : month.value; }
}
export const view = new View();
