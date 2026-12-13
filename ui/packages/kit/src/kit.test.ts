import { describe, expect, it, vi } from 'vitest';
import { alternatives, keyLabel, pressed } from './hotkeys';
import { ago } from './visibility';
import { toasts } from './toast.svelte';
import { guardUnload } from './live.svelte';
const key = (k: string, o: Partial<KeyboardEvent> = {}) => pressed({ key: k, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...o });

describe('hotkeys', () => {
  it('commas separate alternatives, and can be the key', () => {
    expect(alternatives('j, arrowdown')).toEqual(['j', 'arrowdown']); expect(alternatives('j,arrowdown')).toEqual(['j', 'arrowdown']); expect(alternatives('+, =')).toEqual(['+', '=']); expect(alternatives('mod+k, /')).toEqual(['mod+k', '/']); expect(alternatives('g s')).toEqual(['g s']);
    expect(alternatives(',')).toEqual([',']); expect(alternatives('mod+,')).toEqual(['mod+,']); expect(alternatives(',,x')).toEqual([',', 'x']); expect(alternatives('x,,')).toEqual(['x', ',']); expect(alternatives('mod+,, p')).toEqual(['mod+,', 'p']);
  });
  it('Shift with a letter is its own key; signs are themselves; caps lock is not Shift', () => {
    expect(key('R', { shiftKey: true })).toBe('shift+r'); expect(key('r')).toBe('r'); expect(key('R')).toBe('r'); expect(key('?', { shiftKey: true })).toBe('?'); expect(key('+', { shiftKey: true })).toBe('+'); expect(key(',')).toBe(','); expect(key('ArrowDown', { shiftKey: true })).toBe('shift+arrowdown'); expect(key(' ')).toBe('space'); expect(key('k', { ctrlKey: true })).toBe('mod+k'); expect(key('É', { shiftKey: true })).toBe('shift+é');
  });
  it('labels', () => { expect(keyLabel(',')).toBe(','); expect(keyLabel('shift+r')).toContain('R'); expect(keyLabel('j, arrowdown')).toBe('J'); });
});
describe('age', () => {
  it('ago', () => { const n = 1e12; expect(ago(n, n)).toBe('just now'); expect(ago(n - 4 * 60e3, n)).toBe('4 min'); expect(ago(n - 2 * 3600e3, n)).toBe('2 h'); expect(ago(n - 3 * 86400e3, n)).toBe('3 d'); });
});
describe('toasts', () => {
  it('an undo is forgotten by the number of its change, not by its words', () => {
    vi.useFakeTimers(); const done: string[] = [];
    toasts.show('1 → Gifts', { undo: () => done.push('a'), ids: [1] }); toasts.show('1 → Gifts', { undo: () => done.push('b'), ids: [2] }); toasts.show('two', { undo: () => done.push('c'), ids: [3, 4] });
    toasts.forget(1); toasts.forget(3); toasts.undoLast(); toasts.undoLast(); expect(toasts.undoLast()).toBe(false); expect(done).toEqual(['c', 'b']); vi.useRealTimers();
  });
  it('leaving for the sign-in is not questioned', () => {
    const on: Record<string, (e: any) => void> = {}; vi.stubGlobal('addEventListener', (n: string, f: any) => { on[n] = f; }); vi.stubGlobal('removeEventListener', () => {});
    const s = { pending: 1, connection: 'online', subscribe: () => () => {}, onSave: () => () => {} } as any; guardUnload(s); const ask = () => { let asked = false; on.beforeunload!({ preventDefault: () => { asked = true; } }); return asked; };
    expect(ask()).toBe(true); s.connection = 'signed-out'; expect(ask()).toBe(false); vi.unstubAllGlobals();
  });
});
