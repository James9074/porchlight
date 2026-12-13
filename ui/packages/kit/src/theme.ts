import { readPref, writePref } from './prefs';
export type Theme = 'system' | 'light' | 'dark';
/** A saved choice wins; without one the page follows the device. */
export function applyTheme(t: Theme): void {
  const de = document.documentElement;
  if (t === 'system') de.removeAttribute('data-theme'); else de.setAttribute('data-theme', t);
  writePref('theme', t);
}
/** Chosen here, else the device's. */
export const savedTheme = (): Theme => readPref<Theme>('theme', 'system');
export function initTheme(): Theme { const t = savedTheme(); if (t !== 'system') document.documentElement.setAttribute('data-theme', t); return t; }
