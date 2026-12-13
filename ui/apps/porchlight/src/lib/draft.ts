/** What was typed into a form that was closed without saving. Kept until it is saved or cancelled, so a stray press beside a sheet loses nothing. */
const kept = new Map<string, unknown>();
export const draftOf = <T,>(key: string): T | null => (kept.get(key) as T | undefined) ?? null;
export const keepDraft = (key: string, value: unknown): void => { kept.set(key, value); };
export const dropDraft = (key: string): void => { kept.delete(key); };
