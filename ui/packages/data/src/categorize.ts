/**
 * The API's category engine, so a preview lists what POST /simplefin/categorize will do (backend engine/categorize.py):
 * every row not set by hand gets the first rule, by priority then age, whose pattern is found in "payee description"; no match
 * clears it. On money coming in, categories that only make sense for spending are passed over. Adding or editing a rule here runs
 * the engine on that rule's rows only.
 */
import type * as T from './types';

const OUTFLOW_ONLY = new Set(['auto', 'dining', 'entertainment', 'fitness', 'fuel', 'government', 'groceries', 'health', 'home_services', 'housing', 'insurance', 'personal_care', 'pets', 'shopping', 'subscriptions', 'taxes', 'transport', 'travel', 'utilities']);
export interface CompiledRule { id: number; rx: RegExp; category: string; priority: number }
/** Ids from here on are made on this device, until the server has named the thing. */
export const PLACEHOLDER = 9_000_000_000;
interface Ordered { id: number; priority: number; created_at?: string | null }
/** The API's order: lower priority first, then the older rule. By age, not id: a freed id is given to the next rule, and a rule that is put back keeps its age. One the server has not named yet is the newest. */
export function ruleOrder(a: Ordered, b: Ordered): number {
  if (a.priority !== b.priority) return a.priority - b.priority;
  const na = a.id >= PLACEHOLDER, nb = b.id >= PLACEHOLDER;
  if (na !== nb) return na ? 1 : -1;
  const ta = a.created_at ?? '', tb = b.created_at ?? '';
  return !na && ta && tb && ta !== tb ? (ta < tb ? -1 : 1) : a.id - b.id;
}
/** Broken patterns are dropped, as by the API; so is one that could hang the page (see patternProblem). */
export function compileRules(rules: readonly { id: number; pattern: string; category: string; priority: number; created_at?: string | null }[]): CompiledRule[] {
  return [...rules].sort(ruleOrder).flatMap((r) => { const rx = safeRegex(r.pattern); return rx ? [{ id: r.id, rx, category: r.category, priority: r.priority }] : []; });
}

// ---------- patterns typed by a person

const COMPLEX = 'Too complex';
/** A count above this is as good as no limit. */
const LARGE = 8;
/** Unlimited repeats of broad atoms one after another: the work grows with the length of the text to this power. */
const MAX_WIDE = 4;
/** Ways to read a text by its optional parts, choices and repeats; an unlimited repeat counts as SPREAD. */
const MAX_WAYS = 20_000, SPREAD = 6;
/** What an atom can match, by character. */
type Atom = (c: string) => boolean;
/** A group while it is read. */
class Group {
  /** Holds an unlimited or large repeat. */ inner = false; /** Holds a choice. */ choice = false;
  /** Parts of it whose length varies. */ optional = 0; /** Of reading the branch at hand. */ ways = 1;
  /** Ways of the branches before it, and the characters they begin with ('': not one character, or not for sure). */
  done: number[] = []; heads: string[] = []; private head: string | null = null; /** The character the group begins with, exactly once. */ mark: string | null = null;
  /** Unlimited repeats of broad atoms on this branch, and on the one that has most. */ n = 0; most = 0;
  atoms: Atom[] = [];
  begin(c: string, once: boolean): void { this.head ??= c; this.mark ??= once ? c : ''; }
  branch(): void { this.done.push(this.ways); this.heads.push(this.head ?? ''); this.most = Math.max(this.most, this.n); this.ways = 1; this.head = null; this.n = 0; }
  close(): void {
    this.branch();
    if (this.done.length === 1) { this.ways = this.done[0]!; return; }
    this.choice = true;
    const hs = this.heads.map((h) => h.toLowerCase()), apart = hs.every((h) => /^[a-z0-9 ]$/.test(h)) && new Set(hs).size === hs.length;
    this.ways = apart ? Math.max(...this.done) : this.done.reduce((x, y) => x + y, 0);
  }
  /** Every repetition starts with a character that is nowhere else in it, and has one optional part. */
  get delimited(): boolean { const h = this.mark; return !this.choice && this.optional === 1 && !!h && !this.atoms.slice(1).some((a) => a(h.toLowerCase()) || a(h.toUpperCase())); }
}
/** The repeat at `i`: least and most, and how long it is written. */
function repeatAt(p: string, i: number): { least: number; most: number; len: number } {
  const c = p[i]; let least = 1, most = 1, len = 0;
  if (c === '*') { least = 0; most = Infinity; len = 1; } else if (c === '+') { most = Infinity; len = 1; } else if (c === '?') { least = 0; len = 1; } else if (c === '{') {
    const m = /^\{(\d*)(,?)(\d*)\}/.exec(p.slice(i));
    if (m && (m[1] || m[3])) { least = +(m[1] || 0); most = m[2] ? (m[3] ? +m[3] : Infinity) : least; len = m[0].length; }
  }
  if (len && (p[i + len] === '?' || p[i + len] === '+')) len++; // lazy or possessive: the same set of ways
  return { least, most, len };
}
const isDigit: Atom = (c) => /[0-9]/.test(c), isSpace: Atom = (c) => /\s/.test(c), isWord: Atom = (c) => /\w/.test(c), any: Atom = () => true;
const isChar = (x: string): Atom => (c) => c.toLowerCase() === x.toLowerCase();
/** What "\e" can match; null for what matches no character. */
function escaped(e: string): Atom | null {
  if ('bBAZ'.includes(e)) return null;
  const kind: Record<string, Atom> = { d: isDigit, s: isSpace, w: isWord, D: (c) => !isDigit(c), S: (c) => !isSpace(c), W: (c) => !isWord(c) };
  return kind[e] ?? (/[a-z0-9]/i.test(e) ? any : isChar(e));
}
/** A character class, by its plain members and ranges; anything else counts as everything. */
function setOf(body: string): Atom {
  if (body.startsWith('^') || body.includes('\\')) return any;
  const has: [string, string][] = [];
  for (let i = 0; i < body.length;) if (body[i + 1] === '-' && i + 2 < body.length) { has.push([body[i]!, body[i + 2]!]); i += 3; } else { has.push([body[i]!, body[i]!]); i++; }
  return (c) => has.some(([a, b]) => [c.toLowerCase(), c.toUpperCase()].some((y) => a <= y && y <= b));
}
/**
 * Why a pattern cannot be used, or null. Two kinds: what JavaScript takes and the API's Python does not (it would preview here and
 * be refused there), and shapes whose matching time explodes: something repeated without limit that can read one text in two ways.
 * A group may repeat when nothing in it repeats without limit, its choices start with different letters or digits, and nothing in
 * it is optional, unless it is one sequence that starts with a character found nowhere else in it and has one optional part.
 * The second kind is refused by the API as well (backend engine/patterns.py, the same steps); ui/fixtures/patterns.json has the cases
 * both must agree on.
 */
export function patternProblem(p: string): string | null {
  const stack = [new Group()];
  for (let i = 0; i < p.length;) {
    const c = p[i]!, top = stack[stack.length - 1]!;
    let atom: Atom, wideAtom = false, begins = '';
    if (c === '\\') {
      const e = p[i + 1] ?? ''; i += 2;
      if ((/[a-zA-Z]/.test(e) && !'bBdDsSwWafnrtvxu'.includes(e)) || (e === 'u' && p[i] === '{')) return `\\${e} is not supported`;
      const x = e ? escaped(e) : null; if (!x) continue;
      atom = x; wideAtom = 'wSD'.includes(e); begins = /[a-z0-9]/i.test(e) ? '' : e;
    } else if (c === '[') {
      let j = i + 1; if (p[j] === '^') j++;
      if (p[j] === ']') return 'Empty [ ]';
      for (; j < p.length && p[j] !== ']'; j++) if (p[j] === '\\') { const e = p[++j] ?? ''; if ((/[a-zA-Z]/.test(e) && !'bBdDsSwWafnrtvxu'.includes(e)) || (e === 'u' && p[j + 1] === '{')) return `\\${e} is not supported`; }
      atom = setOf(p.slice(i + 1, j)); wideAtom = true; i = j + 1;
    } else if (c === '(') {
      const head = /^\(\?(?:[:=!]|<[=!])/.exec(p.slice(i));
      if (p[i + 1] === '?' && !head) return /^\(\?P?</.test(p.slice(i)) ? 'Named groups are not supported' : 'That kind of group is not supported';
      stack.push(new Group()); i += head ? head[0].length : 1; continue;
    } else if (c === '|') { top.branch(); i++; continue; }
    else if (c === ')') {
      if (stack.length === 1) return null; // the engine says what is wrong with it
      const g = stack.pop()!, up = stack[stack.length - 1]!; g.close();
      const { least, most, len } = repeatAt(p, i + 1); i += 1 + len;
      if (most > LARGE) {
        if (g.inner || (g.ways > 1 && !g.delimited)) return COMPLEX;
        up.inner = true; up.n += g.most + 1; up.ways *= SPREAD;
      } else {
        up.inner ||= g.inner; up.n += g.most * Math.max(1, most);
        let ways = 0; for (let k = least; k <= most; k++) ways += g.ways ** k;
        up.ways *= ways; if (least !== most) up.optional++;
      }
      up.optional += g.optional; up.choice ||= g.choice; up.begin(g.heads.length === 1 && least ? g.heads[0]! : '', least === 1 && most === 1 && !g.choice && g.heads[0] === g.mark); up.atoms.push(...g.atoms);
      if (up.n > MAX_WIDE || up.ways > MAX_WAYS) return COMPLEX;
      continue;
    } else if ('^$?*+'.includes(c)) { i++; continue; }
    else { atom = c === '.' ? any : isChar(c); wideAtom = c === '.'; begins = c === '.' ? '' : c; i++; }
    const { least, most, len } = repeatAt(p, i); i += len;
    top.begin(least ? begins : '', least === 1 && most === 1); top.atoms.push(atom);
    if (most > LARGE) { top.inner = true; top.ways *= SPREAD; if (wideAtom) top.n++; }
    else if (least !== most) { top.optional++; top.ways *= most - least + 1; }
    if (top.n > MAX_WIDE || top.ways > MAX_WAYS) return COMPLEX;
  }
  return null;
}
/** A pattern as a regex that is safe to run, or null. */
export function safeRegex(p: string): RegExp | null {
  const had = SAFE.get(p); if (had !== undefined) return had;
  let rx: RegExp | null = null;
  if (!patternProblem(p)) { try { rx = new RegExp(p, 'i'); } catch { rx = null; } }
  if (SAFE.size > 500) SAFE.clear();
  SAFE.set(p, rx); return rx;
}
const SAFE = new Map<string, RegExp | null>();
/** Longest text a pattern typed by a person is tried on. Statements are far shorter. */
const TEXT_MAX = 600;
export const categoryText = (t: { payee?: string | null; description: string }): string => `${t.payee ?? ''} ${t.description}`.trim().slice(0, TEXT_MAX);
/** The rule that files a row, or null. */
export function ruleOf(rules: readonly CompiledRule[], text: string, amount: number): CompiledRule | null {
  if (!text) return null;
  for (const r of rules) { if (amount > 0 && OUTFLOW_ONLY.has(r.category)) continue; if (r.rx.test(text)) return r; }
  return null;
}
/** Rows whose category is not what the rules say: a run of the engine would change them too. */
export function drifted(tx: readonly T.SfTx[], rules: readonly CompiledRule[]): T.SfTx[] {
  return rules.length ? tx.filter((t) => !t.category_manual && (t.category ?? null) !== (ruleOf(rules, categoryText(t), t.amount)?.category ?? null)) : [];
}
/** What a category is stored as. Blank means none. */
export const normCategory = (c: string | null): string | null => c?.trim().toLowerCase().slice(0, 50) || null;

/** Longest pattern the API takes. */
export const PATTERN_MAX = { category: 500, flow: 300 } as const;
/** Alternatives of a pattern, at the top level: "a|(b|c)|[|]" has three. */
function alternatives(p: string): string[] {
  const out: string[] = []; let depth = 0, set = false, from = 0;
  for (let i = 0; i < p.length; i++) {
    const c = p[i];
    if (c === '\\') i++;
    else if (set) { if (c === ']') set = false; }
    else if (c === '[') set = true;
    else if (c === '(') depth++;
    else if (c === ')') depth--;
    else if (c === '|' && depth === 0) { out.push(p.slice(from, i)); from = i + 1; }
  }
  return [...out, p.slice(from)];
}
/** A pattern as patterns short enough to store, which together match the same. One alternative too long by itself stays too long. */
export function splitPattern(pattern: string, max: number): string[] {
  if (pattern.length <= max) return [pattern];
  const out: string[] = [];
  for (const a of alternatives(pattern)) { const last = out.at(-1); if (last !== undefined && last.length + 1 + a.length <= max) out[out.length - 1] = `${last}|${a}`; else out.push(a); }
  return out;
}
