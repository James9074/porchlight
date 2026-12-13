/** Hotkey registry with sequences ("g s"), modifiers ("mod+k") and scopes; ignores typing in fields unless allowInInput. */
export interface Hotkey { keys: string; label: string; group?: string; run: (e: KeyboardEvent) => void; when?: () => boolean; allowInInput?: boolean }
const reg = new Set<Hotkey>();
let buf: string[] = []; let timer = 0;
export const allHotkeys = (): Hotkey[] => [...reg];
export function hotkeys(list: Hotkey[]): () => void { list.forEach((h) => reg.add(h)); return () => list.forEach((h) => reg.delete(h)); }
const isField = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !['range', 'checkbox', 'radio', 'button'].includes((t as HTMLInputElement).type));
const letter = (k: string) => k.length === 1 && k.toLowerCase() !== k.toUpperCase();
/** A key press as it is written: "mod+k", "shift+r" (letters and named keys), "?" (the sign itself, whatever it takes to type it). Caps lock is not Shift. */
export const pressed = (e: Pick<KeyboardEvent, 'key' | 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey'>): string => (e.metaKey || e.ctrlKey ? 'mod+' : '') + (e.altKey ? 'alt+' : '') + (e.shiftKey && (e.key.length > 1 || letter(e.key)) ? 'shift+' : '') + (e.key === ' ' ? 'space' : e.key.toLowerCase());
const parsed = new Map<string, string[]>();
/** The alternatives of "j, arrowdown". A comma that stands alone or after a modifier is the key itself: ",", "mod+,", ", , x". */
export function alternatives(keys: string): string[] {
  let out = parsed.get(keys);
  if (!out) {
    out = []; const parts = keys.split(',').map((p) => p.trim());
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i]!, next = parts[i + 1];
      if (next === '' && (p === '' || /(?:mod|alt|shift)\+$/.test(p))) { out.push(p + ','); i++; if (i < parts.length - 1 && parts[i + 1] !== '') continue; } else if (p) out.push(p);
    }
    parsed.set(keys, out);
  }
  return out;
}
export function startHotkeys(): () => void {
  const on = (e: KeyboardEvent) => {
    if (e.defaultPrevented || e.isComposing || /^(?:Shift|Control|Alt|Meta|CapsLock)$/.test(e.key)) return;
    const field = isField(e.target); const k = pressed(e);
    clearTimeout(timer); buf = [...buf.slice(-1), k]; timer = window.setTimeout(() => { buf = []; }, 900);
    const seq = buf.join(' ');
    const cands = [...reg].reverse().filter((h) => (!field || h.allowInInput) && (h.when?.() ?? true));
    const hit = cands.find((h) => h.keys === seq && h.keys.includes(' ')) ?? cands.find((h) => alternatives(h.keys).includes(k));
    if (hit) { e.preventDefault(); buf = []; hit.run(e); }
  };
  addEventListener('keydown', on); return () => removeEventListener('keydown', on);
}
export const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
/** How a shortcut is printed: the first alternative. */
export const keyLabel = (keys: string): string => (alternatives(keys)[0] ?? keys).split(' ').map((c) => c.split('+').map((p) => ({ mod: isMac ? '⌘' : 'Ctrl', shift: '⇧', alt: isMac ? '⌥' : 'Alt', arrowup: '↑', arrowdown: '↓', arrowleft: '←', arrowright: '→', enter: '↵', escape: 'Esc', space: 'Space' } as Record<string, string>)[p] ?? p.toUpperCase()).join(isMac ? '' : '+')).join(' ');
