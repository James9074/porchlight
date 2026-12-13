/** Subsequence scorer for command palettes. Returns null when it does not match. */
export function fuzzy(q: string, text: string): { score: number; at: number[] } | null {
  const a = q.trim().toLowerCase(), b = text.toLowerCase(); if (!a) return { score: 0, at: [] };
  const sub = b.indexOf(a);
  if (sub >= 0) return { score: 100 - sub + (sub === 0 || /[^a-z0-9]/.test(b[sub - 1] ?? ' ') ? 50 : 0) - b.length * 0.05, at: Array.from({ length: a.length }, (_, i) => sub + i) };
  const at: number[] = []; let j = 0, score = 0, streak = 0;
  for (let i = 0; i < b.length && j < a.length; i++) { if (b[i] === a[j]) { at.push(i); streak++; score += streak * 2 + (i === 0 || /[^a-z0-9]/.test(b[i - 1]!) ? 6 : 0); j++; } else streak = 0; }
  return j === a.length ? { score: score - b.length * 0.05, at } : null;
}
