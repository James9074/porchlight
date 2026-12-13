/** Which overlays are open, and small shell state. */
import { readPref, writePref } from '@fm/kit';
class Ui {
  palette = $state(false);
  prefs = $state(false);
  keys = $state(false);
  collapsed = $state(readPref('porch:rail', false));
  /** The sheet that adds a home or a car. */
  addAsset = $state(false);
  /** Height a bar along the bottom edge takes: toasts sit above it. */
  dock = $state(0);
  /** Single-letter shortcuts can be switched off. */
  singleKeys = $state(readPref('porch:keys', true));
  setCollapsed(v: boolean) { this.collapsed = v; writePref('porch:rail', v); }
  setSingleKeys(v: boolean) { this.singleKeys = v; writePref('porch:keys', v); }
}
export const ui = new Ui();
