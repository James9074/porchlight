import type { IconName } from '../glyph/icons';
import type { Place } from '../lib/nav.svelte';
export const TABS: readonly { place: Place; label: string; icon: IconName; key: string }[] = [
  { place: 'home', label: 'Home', icon: 'home', key: 'H' }, { place: 'transactions', label: 'Transactions', icon: 'transactions', key: 'T' }, { place: 'spending', label: 'Spending', icon: 'spending', key: 'S' },
  { place: 'recurring', label: 'Recurring', icon: 'recurring', key: 'R' }, { place: 'accounts', label: 'Accounts', icon: 'accounts', key: 'A' },
];
