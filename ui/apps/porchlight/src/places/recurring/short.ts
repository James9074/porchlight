/** A bill's name where there is no room for all of it. Never a cut word: the part a person would say. */
const SAID: Record<string, string> = { 'Amazon Store Card': 'Amazon card', 'Car payment': 'Car' };
export const brief = (name: string): string => SAID[name] ?? (/ dividend$/i.test(name) ? 'Dividend' : /, second line$/i.test(name) ? name.replace(/^\w+ (\w+), second line$/i, '$1, line 2') : name.replace(/^(The|Google|Amazon) (?=\S{4})/, '').replace(/ (plan|add-on)$/i, ''));
/** The longest form that fits `n` characters, else the first word. */
export function fitName(name: string, n: number): string { if (name.length <= n) return name; const b = brief(name); if (b.length <= n) return b; const w = b.replace(/^The /, '').split(' '); let out = w[0]!; for (const x of w.slice(1)) { if ((out + ' ' + x).length > n) break; out += ' ' + x; } return out; }
