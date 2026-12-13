class Hold { fig = $state<'value' | 'price' | 'units' | 'share'>('value'); chg = $state<'day' | 'gain'>('day'); pct = $state(false); }
/** What the holdings list shows; one choice for every place it stands. */
export const hold = new Hold();
