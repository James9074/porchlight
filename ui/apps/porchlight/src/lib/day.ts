/** Which day a move belongs to (market.ts in @fm/data). On a weekend, a holiday, at night or before the open it is the session before: then the day is named instead of "today". */
import { dayName, extendedText } from '@fm/data';
import { app } from './app.svelte';
/** "today", "Nov 20". By default the day on screen. */
export const moveDay = (day?: string): string => dayName(app.s, day);
/** The same as a heading. */
export const moveTitle = (): string => dayName(app.s).replace('today', 'Today');
/** A price outside the session, beside the one on screen: "Pre-market $61.20, −1.40%". */
export const extWord = extendedText;
