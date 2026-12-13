/** Per-viewer conveniences only. Storage can be missing or throw. */
export function readPref<T>(key: string, fallback: T): T {
  try { const v = localStorage.getItem('fm:' + key); return v === null ? fallback : (JSON.parse(v) as T); } catch { return fallback; }
}
export function writePref(key: string, v: unknown): void { try { localStorage.setItem('fm:' + key, JSON.stringify(v)); } catch { /* fine */ } }
