/**
 * Every display name in one place: merchants, accounts, symbols, categories, flows, and bills.
 * Raw API strings never reach the screen without going through here.
 */
import type { FinanceServer } from './server';
import type { LedgerRow } from './types';
import { K } from './keys';
import { ACRONYMS, CITIES, CITY_ENDS, CITY_JOINS, CITY_STARTS, COUNTRIES, GIVEN_NAMES, OVERRIDES, PROCESSORS, SHOP_WORDS, SMALL_WORDS, STATES, TRADE_WORDS, VIA } from './merchant-rules';

// ------------------------------------------------------------------ merchants

export interface MerchantName {
  /** Stable id to group and link by (slug of the name; a person's has a tag). */
  key: string;
  /** What to print. */
  name: string;
  /** Quiet second part: a city ("Tulsa, OK"). May be ''. */
  detail: string;
  /** Who carried the payment: Square, Toast, PayPal, DoorDash, Zelle, ACH… May be ''. */
  via: string;
  /** Which step produced the name. "override" is a hand-checked name; "generic" and "fallback" are cleaned text. */
  rule: 'prefeed' | 'zelle' | 'check' | 'trade' | 'override' | 'paypal' | 'ach' | 'fid-ach' | 'generic' | 'payee' | 'fallback';
  /** True when the payee is a person: printed as initials, and masked whole in privacy mode. */
  person: boolean;
}

/** Lower-case, accent-free id: "Läderach" -> "laderach". */
export const slug = (s: string): string =>
  s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/['’]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'unknown';

const isUp = (s: string) => s === s.toUpperCase() && s !== s.toLowerCase();
const isLow = (s: string) => s === s.toLowerCase() && s !== s.toUpperCase();
const smallWords = new Set(SMALL_WORDS);
/** Short words without a vowel that are not initials. */
const ABBR = new Set(['mr', 'mrs', 'ms', 'dr', 'st', 'ltd', 'jr', 'sr', 'mt', 'ft', 'rd', 'ln', 'blvd', 'hwy', 'pkwy', 'ctr', 'mgmt', 'svc', 'svcs', 'dept', 'str', 'nth', 'pt', 'tk', 'mfg', 'crk', 'bldg', 'pmt', 'h&m']);
const states = new Set([...STATES, ...Object.keys(COUNTRIES)]);

/**
 * What one household adds to the neutral tables of merchant-rules.ts: its own shops, places and categories. It lives in a file on
 * the server (GET /merchant-hints) and is read at boot; nothing of it is in the source.
 */
export interface MerchantHints {
  /** [pattern, name]: before the built-in ones. */
  overrides?: [string, string][];
  /** Towns a statement names, also as it cuts them off; and how a cut-off or misspelled one should read. */
  cities?: string[]; places?: Record<string, string>;
  /** Cut-off last words and what they stand for; cleaned names and the name to print. */
  cutWords?: Record<string, string>; finish?: Record<string, string>;
  processors?: string[]; acronyms?: string[];
  /** Kinds of shops for "In bulk", in order, before the built-in ones; and hints for one merchant: [pattern, category]. */
  batch?: { category: string; pattern: string; confirm?: boolean; sure?: number }[]; hints?: [string, string][];
  /** Plans a statement does not tell apart, before the built-in ones: `rx` is a pattern, `min` and `max` prices. And names of symbols held. */
  recurring?: { rx: string; min?: number; max?: number; name: string; detail?: string; inferred?: true; notSub?: true; minor?: true; m?: string }[]; symbols?: Record<string, { short: string; full: string }>;
}
const isRx = (p: unknown): p is string => { try { return typeof p === 'string' && !!p && !!new RegExp(p, 'i'); } catch { return false; } };
/** What of an answer is usable: anything else is left out, so a broken file costs its broken lines only. */
function readHints(v: any): MerchantHints {
  const strings = (x: unknown) => (Array.isArray(x) ? x.filter((y): y is string => typeof y === 'string' && !!y) : []), pairs = (x: unknown) => (Array.isArray(x) ? x.filter((y): y is [string, string] => Array.isArray(y) && isRx(y[0]) && typeof y[1] === 'string' && !!y[1]) : []);
  const dict = (x: any) => Object.fromEntries(Object.entries(x && typeof x === 'object' && !Array.isArray(x) ? x : {}).filter((e): e is [string, string] => typeof e[1] === 'string'));
  const o = v && typeof v === 'object' ? v : {};
  return { overrides: pairs(o.overrides), cities: strings(o.cities), places: dict(o.places), cutWords: dict(o.cutWords), finish: dict(o.finish), processors: strings(o.processors).filter(isRx), acronyms: strings(o.acronyms), batch: (Array.isArray(o.batch) ? o.batch : []).filter((b: any) => b && typeof b.category === 'string' && isRx(b.pattern)), hints: pairs(o.hints), recurring: (Array.isArray(o.recurring) ? o.recurring : []).filter((x: any) => x && isRx(x.rx) && typeof x.name === 'string'), symbols: Object.fromEntries(Object.entries(o.symbols && typeof o.symbols === 'object' ? o.symbols : {}).filter((e: any) => typeof e[1]?.short === 'string' && typeof e[1]?.full === 'string')) as any };
}
function tables(h: MerchantHints) {
  const all = [...(h.overrides ?? []), ...OVERRIDES], overrides = all.map(([p, n]) => [new RegExp(p, 'i'), n] as const), processors = [...PROCESSORS.slice(0, 7), ...(h.processors ?? []), ...PROCESSORS.slice(7)];
  const cities = [...new Set([...CITIES, ...(h.cities ?? [])])].sort((a, b) => b.length - a.length || (a < b ? -1 : 1));
  return {
    acronyms: new Map([...ACRONYMS, ...(h.acronyms ?? [])].map((x) => [x.toUpperCase(), x])),
    cities: cities.map((c) => c.toLowerCase()), cityName: new Map(cities.map((c) => [c.toLowerCase(), c])),
    places: new Map(Object.entries(h.places ?? {}).map(([k, v]) => [k.toLowerCase(), v])), cutWords: h.cutWords ?? {}, finish: h.finish ?? {}, symbols: h.symbols ?? {},
    recurring: (h.recurring ?? []).map((x) => ({ ...x, rx: new RegExp(x.rx, 'i') })),
    processors: processors.map((p) => [new RegExp('^(?:' + p + ')', p.endsWith('*') ? 'i' : ''), VIA[p] ?? ''] as const),
    // in blocks of 16 behind one combined regex: the first match still wins, with far fewer tests (cold naming of a whole ledger takes half the time)
    overrideBlocks: Array.from({ length: Math.ceil(overrides.length / 16) }, (_, i) => ({ any: new RegExp(all.slice(i * 16, i * 16 + 16).map(([p]) => `(?:${p})`).join('|'), 'i'), list: overrides.slice(i * 16, i * 16 + 16) })),
  };
}
let hints: MerchantHints = {}, T = tables(hints);
/** The household's own hints, as last read. */
export const merchantHints = (): MerchantHints => hints;
/** Puts the household's hints to use. Every name is worked out anew. */
export function useMerchantHints(v: unknown): void { hints = readHints(v); T = tables(hints); memo.clear(); }

/** Title case that keeps acronyms, small words and brand casing ("eBay", "L'Atelier"). */
export function titleCase(s: string): string {
  return s.trim().split(/\s+/).filter(Boolean).map((x, i) => {
    const u = x.toUpperCase();
    if (T.acronyms.has(u) && u !== 'IT') return T.acronyms.get(u)!;
    const l = x.toLowerCase();
    if (i && smallWords.has(l)) return l;
    const cap = isUp(x[0] ?? '') && isLow(x.slice(1));
    if (!isUp(x) && !isLow(x) && !cap) return x;
    if (isUp(x) && /^[BCDFGHJKLMNPQRSTVWXZ&]{2,4}$/.test(x) && !ABBR.has(l)) return x; // no vowel: initials
    if (!i && l.length > 3 && l.endsWith('s') && GIVEN_NAMES.has(l.slice(0, -1)) && !GIVEN_NAMES.has(l)) return l.charAt(0).toUpperCase() + l.slice(1, -1) + "'s"; // "OSCARS BAKERY"
    return l.replace(/(^|[-&/.'(’])([a-zà-ü])/g, (_m, a: string, b: string, off: number) => a + (a && "'’".includes(a) && l.length - off <= 2 ? b : b.toUpperCase()));
  }).join(' ');
}
/** A ticker, or a readable name where the ticker is an internal code. */
const tickerText = (t: string): string => { const n = symbolName(t); return n.showTicker || n.short === n.symbol ? n.symbol : n.short; };
/** People are never printed by name: "Jane Q Doe" → "J D". */
const initials = (s: string) => { const w = s.replace(/[^\p{L}\s'-]/gu, ' ').trim().split(/\s+/).filter(Boolean); return (w.length > 1 ? [w[0]!, w.at(-1)!] : w).map((x) => x[0]!.toUpperCase()).join(' ') || 'Person'; };
/** Short id of a text, to tell two people with the same initials apart. */
const tag = (s: string): string => { let h = 2166136261; for (const c of s.toLowerCase().replace(/\s+/g, ' ').trim()) h = Math.imul(h ^ c.codePointAt(0)!, 16777619); return (h >>> 0).toString(36).slice(0, 5); };
/** A seller's own name on a card reader ("JANE DOE PHOTO"), as initials and what they do; null for a business. */
function sellerName(core: string): string | null {
  const w = core.replace(/[,.]+/g, ' ').trim().split(/\s+/);
  if (w.length < 2 || w.length > 4 || !GIVEN_NAMES.has(w[0]!.toLowerCase()) || !/^[\p{L}'-]{2,}$/u.test(w[1]!) || TRADE_WORDS.test(w[1]!) || /^(and|of|the|&|n)$/i.test(w[1]!) || (w.length > 2 && TRADE_WORDS.test(w.slice(2).join(' ')))) return null;
  return [initials(w[0] + ' ' + w[1]), ...w.slice(2).map((x) => titleCase(x))].join(' ');
}
/** A city as it should read: one that a statement cut off at its 13 characters is completed when only one is meant. */
function cityText(city: string): string {
  const k = city.toLowerCase(), known = T.places.get(k) ?? T.cityName.get(k);
  if (known) return known;
  if (k.length >= CITY_WIDTH - 1) {
    const full = [...T.cityName].filter(([c]) => c.startsWith(k)); if (full.length === 1) return full[0]![1];
    const w = k.split(' '), last = w.at(-1)!, ends = w.length > 1 && last.length > 2 && !CITY_ENDS.includes(last) ? CITY_ENDS.filter((x) => x.startsWith(last)) : [];
    if (ends.length === 1) return titleCase([...w.slice(0, -1), ends[0]!].join(' '));
  }
  return titleCase(city);
}
/** "Tulsa, OK", "Bern, Switzerland"; nothing when the "city" is a phone number, a mask or a lone letter. */
const place = (city: string, st: string): string => {
  if (!city || city.length < 2 || /\d{3}|X{3}|@|\./i.test(city.replace(/^st\./i, ''))) return '';
  return st ? `${cityText(city)}, ${COUNTRIES[st] ?? st}` : cityText(city);
};
/** Words a shop's name may end with, by how they begin. */
const shopWord = (cut: string): string | null => { const k = cut.toLowerCase(); if (k.length < 4 || SHOP_WORDS.some((x) => x.toLowerCase() === k)) return null; const hit = SHOP_WORDS.filter((x) => x.toLowerCase().startsWith(k)); return hit.length === 1 ? hit[0]! : null; };
/** Last touch on a cleaned name: complete a cut-off last word, drop a Toast location, fix the ones that still read badly. `long`: the statement may have cut it. */
const finish = (name: string, via: string, long: boolean): string => {
  let n = name.replace(/^www\./i, '');
  if (via === 'Toast') n = n.replace(/^(.{4,}?)(?: ?- | -)[^-]*$/, '$1').replace(/^(.{8,}?)-[A-Z][a-z]{2,3}$/, '$1');
  n = n.replace(/[\p{L}']+$/u, (w) => T.cutWords[w] ?? (long ? shopWord(w) : null) ?? w);
  return T.finish[n] ?? T.finish[name] ?? n;
};

/** Characters a card statement gives a city. */
const CITY_WIDTH = 13;
/** How many of the last words name the city. */
function cityWords(w: readonly string[]): number {
  const n = w.length, low = w.map((x) => x.toLowerCase()), tail = (k: number) => low.slice(n - k).join(' ');
  for (const k of [4, 3, 2]) if (n > k && T.cityName.has(tail(k))) return k;
  // cut off at its width: the beginning of a known city, or of a word cities end with
  for (const k of [3, 2]) if (n > k && tail(k).length === CITY_WIDTH) { const t = tail(k); if (T.cities.some((c) => c.length > CITY_WIDTH && c.startsWith(t)) || (low[n - 1]!.length > (k === 3 ? 0 : 1) && CITY_ENDS.some((e) => e.startsWith(low[n - 1]!)) && (k === 2 || CITY_ENDS.includes(low[n - 2]!) || !CITY_ENDS.includes(low[n - 1]!)))) return k; if (k === 3 && low[n - 2] === 'of') return 3; }
  if (n > 3 && low[n - 2] !== 'of' && CITY_JOINS.has(low[n - 2]!)) return 3;
  if (n > 2 && (CITY_ENDS.includes(low[n - 1]!) || CITY_STARTS.has(low[n - 2]!)) && /^\p{L}/u.test(w[n - 2]!)) return 2;
  return 1;
}
function splitPlace(input: string): [string, string, string] {
  const d = input.replace(/\s+(PHONE NUMBER|TXNAME|AZNAME|NAME):.*/i, '');
  const w = d.split(' ');
  const st = w.at(-1) ?? '';
  if (w.length < 2 || !isUp(st) || !states.has(st)) return [d, '', ''];
  const rest = w.slice(0, -1); if (rest.length < 2) return [rest.join(' '), '', st];
  const k = cityWords(rest), city = rest.slice(rest.length - k).join(' ');
  let core = rest.slice(0, rest.length - k);
  // "CEDAR BLU BLUE SPRINGS": the shop's own town, cut off before it
  if (core.length > 1 && /^[A-Za-z]{2,}$/.test(core.at(-1)!) && city.toLowerCase().startsWith(core.at(-1)!.toLowerCase()) && city.length > core.at(-1)!.length) core = core.slice(0, -1);
  return [core.join(' '), city, st];
}

type Raw = Omit<MerchantName, 'key' | 'person'> & { person?: boolean; /** Full name of a person, for the id only. */ who?: string };

/** What a PayPal debit says of the merchant: an id cut to a few letters. */
const PAYPAL_STUB: readonly (readonly [RegExp, string])[] = [
  [/^\.?com bill$/i, 'Apple'], [/^(google_y|youtube)$/i, 'YouTube'], [/^\*p[0-9a-f]{6}$/i, 'Spotify'],
];

function normalize(desc: string, payee: string): Raw {
  let b = desc.replace(/\s+/g, ' ').trim();
  const out = (name: string, rule: Raw['rule'], detail = '', via = ''): Raw => ({ name, detail, via, rule });
  if (!b) return payee ? out(titleCase(payee), 'payee') : out('Unknown', 'fallback');
  if (b.startsWith('Pre-feed card spending')) return out('Charges before feed', 'prefeed');
  b = b.replace(/ ?\((Cash|Margin|Shares)\)$/, '').replace(/^(?:CHECKCARD|PURCHASE) \d{4} /, '')
    .replace(/(?: RECURRING)?(?: CKCD \d+)? X{3,}\d*X*\d*(?: RECURRING)?$/, '');
  b = b.includes('FRANCISCOCA') ? b.replace('FRANCISCOCA', 'FRANCISCO CA') : b.replace(/(?<=[a-z])CA$/, ' CA');
  b = b.replace(/ as of \d{4}-\d\d-\d\d$/, '');
  let m: RegExpExecArray | null;
  if ((m = /^Zelle (?:recurring )?(?:payment|transfer) (?:to|from) (.+?)(?: for "(.*))?;? ?(?:Conf#.*)?$/i.exec(b.replace(/ for "[^"]*"?.*$/i, '').replace(/;? ?Conf#.*$/i, '')))) {
    const who = m[1]!.replace(/;.*$/, '').trim(), firm = TRADE_WORDS.test(who);
    // the memo is left out: it names people and places
    return firm ? out(titleCase(who), 'zelle', '', 'Zelle') : { ...out(initials(who), 'zelle', '', 'Zelle'), person: true, who };
  }
  if ((m = /^Check #? ?(\d+)/.exec(b))) return out('Check ' + m[1], 'check');
  if ((m = /^YOU (BOUGHT|SOLD)(?: (?:OPENING|CLOSING) TRANSACTION (PUT|CALL))?.*?\((\w+)\)/.exec(b)))
    return out((m[1] === 'BOUGHT' ? 'Bought ' : 'Sold ') + tickerText(m[3]!) + (m[2] ? ' ' + m[2].toLowerCase() : ''), 'trade');
  for (const block of T.overrideBlocks) if (block.any.test(b)) for (const [rx, n] of block.list) {
    if (!(m = rx.exec(b))) continue;
    const g = m;
    return out(n.replace(/\$(\d)/g, (_x, k: string) => g[+k] ?? ''), 'override', '', b.startsWith('PAYPAL DES') ? 'PayPal' : b.startsWith('DD *') ? 'DoorDash' : '');
  }
  if ((m = /^PAYPAL DES:(?:PURCHASE|INST XFER|TRANSFER) ID:(.*?) ?INDN:/.exec(b))) {
    const p = m[1]!.trim(), known = PAYPAL_STUB.find(([rx]) => rx.test(p));
    if (known) return out(known[1], 'paypal', '', 'PayPal');
    return out(!p || /^X*\d*$/.test(p) ? 'PayPal' : sellerName(p) ?? titleCase(p), 'paypal', '', 'PayPal');
  }
  if ((m = /^PAYPAL DES:(PURCHASE|INST XFER|TRANSFER)(?: (.*?))??(?: (?:WEB|PPD|CCD|TEL))?$/.exec(b))) {
    const stub = (m[2] ?? '').trim();
    const known = PAYPAL_STUB.find(([rx]) => rx.test(stub));
    if (known) return out(known[1], 'paypal', '', 'PayPal');
    if (stub) return out(titleCase(stub), 'paypal', '', 'PayPal');
    return out(m[1] !== 'TRANSFER' && payee ? titleCase(payee) : 'PayPal', 'paypal', '', 'PayPal');
  }
  if ((m = /^(.+?) DES:(.*?) ?ID:/.exec(b))) return out(titleCase(m[1]!) + (/payroll/i.test(m[2]!) && !/payroll/i.test(m[1]!) ? ' payroll' : ''), 'ach', '', 'ACH');
  if ((m = /^(.+?) DES:(.*?)(?: (?:WEB|PPD|CCD|TEL))?(?: PMT INFO:.*)?$/.exec(b))) return out(titleCase(m[1]!), 'ach', '', 'ACH');
  if ((m = /^DIRECT (?:DEBIT|DEPOSIT) (.+)/.exec(b)))
    { const pay = /payroll|DIR(?:ECT)? ?DEP/i.test(m[1]!), who = m[1]!.replace(/ ?\((?:Cash|Margin)\)$/, '').replace(/^(\w{5,}) \w*\1$/i, '$1').replace(/,? (?:CORP|INC|LLC|LLP|LTD)\b\.?/i, '').replace(/ ?(?:BILL PAY|PAYMENT|ACCTVERIFY|AUTOPAY|PAYROLL|DIR(?:ECT)? ?DEP|PREMIUMS?\b).*/i, '').replace(/ ?[X\d]{5,}.*$/, '').trim() || m[1]!; return out(titleCase(who) + (pay ? ' payroll' : ''), 'fid-ach', '', 'ACH'); }

  let core = b, via = '';
  for (let n = 0, hit = true; hit && n < 3; n++) {
    hit = false;
    for (const [rx, v] of T.processors) {
      m = rx.exec(core);
      if (m && core.length > m[0].length + 1) { via ||= v; core = core.slice(m[0].length).trim(); hit = true; break; }
    }
  }
  let city: string, st: string;
  [core, city, st] = splitPlace(core);
  core = core.replace(/\s*\b(?:(?:AZ|TX|CHE|CH|US)?NAME|PASSENGER|TICKET|PHONE NUMBER|FOLIO NUMBER|ARRIVE|DEPART)\b:?.*$/i, '').replace(/\b(XX+\w*|\d{7,}|\d{3}-\d{3}-?\d{4}|\w*\d{6,}\w*)\b/g, '').replace(/[#]\s*\d+.*$/, '').replace(/\s+(ST|STORE|TI)?\s*\d{3,}\w*(?=\s|$)/g, '');
  const raw = core;
  core = core.replace(/^\d{2,4} (?=[A-Za-z]{3})/, '').replace(/\.{2,}/g, '').replace(/\*+/g, ' ').replace(/,? (INC|LLC|CO|CORP|CORPORATION)\.?$/i, '')
    .replace(/\b([A-Z]{3,}) S\b/g, "$1'S").replace(/\s+/g, ' ').replace(/^[ \-|/,.:&#]+|[ \-|/,.:&#]+$/g, '');
  if (/\.(com|org|net|io|ai|shop|store)$/i.test(core)) core = core.toLowerCase();
  if (raw.length >= 14) for (;;) {
    const c2 = (core.length > 10 ? core.replace(/[\s\-(&]+(?!(?:FX|TV|US|UK|39|VU)$)[A-Za-z]{1,2}$/, '') : core).replace(/[ \-&(,/]+$/, '');
    if (c2 === core || c2.length < 4) break;
    core = c2;
  }
  core = core.replace(/(?:\s+(?:and|at|the|of|to|for|&))+$/i, '');
  if (via === 'Square' || via === 'PayPal' || /^(?:JIM\.COM|VENMO|CASH APP)\b/i.test(b)) { const seller = sellerName(core); if (seller) return { ...out(seller, 'generic', place(city, st), via), person: true, who: core }; }
  if (!core || /^[A-Za-z]{0,3}\d{3,}$/.test(core)) return out(city ? cityText(city) + ' seller' : core ? 'Seller' : b.replace(/\w*X{3,}\w*|\d{5,}|[#*]/g, '').replace(/\s+/g, ' ').trim() || 'Unknown', 'fallback', '', via);
  return out(finish(isLow(core) && core.includes('.') ? core : titleCase(core), via, raw.trim().length >= 18), 'generic', place(city, st), via);
}

const memo = new Map<string, MerchantName>();
/**
 * Raw bank, card or Fidelity description to a merchant. Names come from the description; the feed's `payee` guess is wrong too
 * often and is used only where the description says nothing (scrubbed PayPal rows, empty text). Memoized.
 */
export function merchant(description: string | null | undefined, payee?: string | null): MerchantName {
  const d = description ?? '', p = payee ?? '';
  const k = d + '\u0000' + p;
  const hit = memo.get(k);
  if (hit) return hit;
  const r = normalize(d, p.trim());
  const { who, ...shown } = r;
  const v: MerchantName = { person: false, ...shown, key: who ? `${slug(r.name)}-${tag(who)}` : slug(r.name) };
  memo.set(k, v);
  return v;
}

const payees = new WeakMap<FinanceServer, { of: unknown; m: Map<number, string | null> }>();
/** Merchant of a ledger row. Joins the bank/card transaction for its payee, which the ledger does not carry. */
export function merchantOf(s: FinanceServer, row: Pick<LedgerRow, 'source' | 'row_id' | 'description'>): MerchantName {
  if (row.source !== 'simplefin') return merchant(row.description);
  let p = payees.get(s);
  if (p?.of !== s.tx) payees.set(s, (p = { of: s.tx, m: new Map(s.tx.map((t) => [t.id, t.payee])) }));
  return merchant(row.description, p.m.get(row.row_id));
}

/**
 * The bank's own text, for "show original", without what does not belong on a screen: names of account holders and people,
 * memos, confirmation, card, phone, folio and account numbers, street addresses.
 */
export function rawDescription(d: string): string {
  let t = d.replace(/\s+/g, ' ').trim();
  const z = /^Zelle (?:recurring )?(payment|transfer) (to|from) (.+?)(?: for ".*|;.*| Conf#.*)?$/i.exec(t);
  if (z) return `Zelle ${z[1]!.toLowerCase()} ${z[2]!.toLowerCase()} ${TRADE_WORDS.test(z[3]!) ? z[3] : initials(z[3]!)}`;
  t = t.replace(/\s*\b(?:CO ID|ID|INDN|ORIG|SND BK|PMT INFO|PMT DET|TRN|SEQ|TIME|BNF|RFB|OBI):.*$/i, '').replace(/\s+(?:PPD|WEB|CCD|TEL)$/, '').replace(/ ,[A-Z]+( [A-Z])?(?= (?:WEB|PPD|CCD|TEL)\b)/, '');
  t = t.replace(/\s*\b(?:PHONE NUMBER|FOLIO NUMBER|ARRIVE|DEPART|PASSENGER|TICKET):?.*$/i, '').replace(/\s*\b(?:AZ|TX|CHE|CH|US)?NAME:.*$/i, '');
  t = t.replace(/^((?:Mobile|Online)(?: Banking)? (?:scheduled )?(?:transfer|payment) (?:to|from) (?:CHK|SAV|CRD|ACCT#) \d{4});? .*$/i, '$1').replace(/;?\s*(?:Conf(?:irmation)?)#?:? ?[\w-]*\d[\w-]*.*$/i, '');
  t = t.replace(/\b\d{1,6} (?:[A-Za-z.'-]+ ){1,4}(?:rd|road|st|street|ave|avenue|ln|lane|dr|drive|blvd|ct|court|cir|circle|pl|place|trl|trail)\b\.?/gi, '').replace(/ for "[^"]*"?/gi, '');
  t = t.replace(/\b[A-Z]?\d{2,3}-?\d{2}(\d{4})(?:-\d)?\b(?=\D|$)/g, (m, last: string) => (/^[A-Z]?\d{2,3}-\d/.test(m) ? '··' + last : m)).replace(/\b[A-Z]{0,8}\d{7,}\w*\b/g, '').replace(/\(?\b\d{3}[-. )]+\d{3}[-. ]?\d{4}\b/g, '').replace(/\b\w*X{3,}\w*\b/g, '');
  if (/^JIM\.COM\*/i.test(t)) t = t.replace(/^(JIM\.COM\*).*?( [A-Z]+ [A-Z]{2})?$/i, '$1$2');
  const sq = /^((?:SQ|PP|PAYPAL) \*)(.+?)( [A-Za-z. ]+ [A-Z]{2})?$/i.exec(t), seller = sq && sellerName(sq[2]!.split(' ').slice(0, 4).join(' ').replace(/ (?:[A-Z][a-z]+)$/, ''));
  if (sq && seller) t = sq[1]! + seller + (sq[3] ?? '');
  else { const m = merchant(d); if (m.person) t = m.name; }
  return t.replace(/\s+([;,])/g, '$1').replace(/\s+/g, ' ').replace(/[\s;,:-]+$/, '').trim();
}

// ------------------------------------------------------------------ accounts

/** "fid:3" Fidelity account, "sf:1" bank or card, "asset:1" home, car…. Ids overlap between stores: always use the key. */
export type AccountKey = string;
export type AccountKind = 'brokerage' | 'roth' | '401k' | 'ira' | 'old-plan' | '529' | 'checking' | 'card' | 'bank-other' | 'home' | 'car' | 'collectible' | 'private' | 'other';
export interface AccountName {
  key: AccountKey;
  /** For tight places. */
  short: string;
  /** For lists. */
  full: string;
  /** "Fidelity", "BofA", "Chase"… '' when there is none. */
  institution: string;
  /** Last four digits, or null. Print as "··1234". */
  mask: string | null;
  kind: AccountKind;
  /** Quiet second line: "Fidelity ··1234", "··1234", "closed ··1234". */
  sub: string;
  /** A dead copy left by a re-link. Hide everywhere but Settings. */
  replaced: boolean;
}

const FID_TYPE: Record<string, AccountKind> = { taxable: 'brokerage', roth_ira: 'roth', traditional_401k: '401k', traditional_ira: 'ira', employer_plan: 'old-plan', '529': '529' };
/** [raw name, short, full]: card products and the usual account types. */
const ACCOUNT_NAMES: readonly (readonly [RegExp, string, string])[] = [
  [/401\s*\(?k\)? plan/i, '401(k)', '401(k)'], [/^brokerage$/i, 'Brokerage', 'Brokerage'], [/^individual( -? ?tod)?$/i, 'Brokerage', 'Brokerage'], [/^roth ira$/i, 'Roth', 'Roth IRA'], [/^(?:traditional|rollover) ira$/i, 'IRA', 'IRA'], [/\b529\b/, '529', 'College 529'], [/health savings|\bhsa\b/i, 'HSA', 'HSA'],
  [/^adv (?:plus|relationship|safebalance) banking|\bchecking\b/i, 'Checking', 'Checking'], [/savings|money market/i, 'Savings', 'Savings'], 
  [/aadvantage/i, 'AAdvantage', 'AAdvantage card'], [/^amazon prime rewards visa/i, 'Amazon Visa', 'Amazon Visa'], [/blue cash/i, 'Blue Cash', 'Blue Cash'], [/costco anywhere/i, 'Costco Visa', 'Costco Visa'], [/skymiles/i, 'SkyMiles', 'SkyMiles card'],
  [/^disney rewards/i, 'Disney', 'Disney Visa'], [/home depot/i, 'Home Depot', 'Home Depot card'], [/bonvoy/i, 'Bonvoy', 'Bonvoy card'], [/lowe'?s/i, "Lowe's", "Lowe's card"], [/^prime store card/i, 'Amazon Store', 'Amazon Store Card'],
  [/rapid rewards/i, 'Rapid Rewards', 'Rapid Rewards card'], [/sapphire/i, 'Sapphire', 'Sapphire'], [/target (?:red|circle) ?card/i, 'Target', 'Target card'], [/mileageplus/i, 'MileagePlus', 'MileagePlus card'], [/venture/i, 'Venture', 'Venture'],
];
/** "ACME, LLC RETIREMENT TRUST" → "Acme", "Acme plan". */
const employerPlan = (raw: string): [short: string, full: string] => { const w = /\b(401\s*\(?k\)?|403\s*\(?b\)?|RSP|ESOP|pension)\b/i.exec(raw)?.[1]; const short = titleCase(raw.replace(/,? (?:CO|CORP|INC|LLC|LLP|LP|LTD)\b\.?/gi, '').replace(/\b(?:401\s*\(?k\)?|403\s*\(?b\)?|RSP|ESOP|retirement|savings|pension|thrift|trust|plan)\b.*$/i, '').trim()) || 'Old plan'; return [short, `${short} ${w ? (/^\d/.test(w) ? w.toLowerCase().replace(/\s/g, '') : w.toUpperCase()) : 'plan'}`]; };
/** A store card's bank is inferred from its web domain. */
const INSTITUTIONS: readonly (readonly [RegExp, string])[] = [[/americanexpress/i, 'Amex'], [/bankofamerica/i, 'BofA'], [/barclay/i, 'Barclays'], [/capitalone/i, 'Capital One'], [/chase/i, 'Chase'], [/citi/i, 'Citi'], [/discover/i, 'Discover'], [/fidelity/i, 'Fidelity'], [/lowes/i, ''], [/pnc\./i, 'PNC'], [/syf\.com/i, 'Synchrony'], [/usaa/i, 'USAA'], [/usbank/i, 'US Bank'], [/wellsfargo/i, 'Wells Fargo']];
const tail = (s: string | null | undefined) => /(\d{4})\)?\s*$/.exec(s ?? '')?.[1] ?? null;
const plain = (s: string) => titleCase(s.replace(/[®™]/g, '').replace(/[-\s]*\(?\d{4}\)?/g, '').trim());

function named(key: AccountKey, raw: string, kind: AccountKind, institution: string, mask: string | null, o: { closed?: boolean; replaced?: boolean } = {}): AccountName {
  const hit = kind === 'old-plan' ? employerPlan(raw) : ACCOUNT_NAMES.find(([rx]) => rx.test(raw))?.slice(1) as [string, string] | undefined;
  const full = hit ? hit[1] : plain(raw) || raw, short = hit ? hit[0] : full;
  const inst = institution && !full.toLowerCase().startsWith(institution.toLowerCase()) ? institution : '';
  const lead = o.closed ? 'closed' : o.replaced ? 'replaced' : inst;
  return { key, short, full, institution, mask, kind, sub: [lead, mask ? '··' + mask : ''].filter(Boolean).join(' '), replaced: !!o.replaced };
}

/** Ids of bank/card accounts that are dead copies of another one (GET /simplefin/duplicates). */
export function replacedSfIds(s: FinanceServer): Set<number> {
  const out = new Set<number>();
  for (const g of s.peek<any[]>(K.duplicates) ?? []) for (const id of g.suggested_archive) out.add(id);
  return out;
}

/** Display names of every account, archived and replaced ones included. Fidelity, then banks and cards, then things owned. */
export function accountNames(s: FinanceServer): AccountName[] { return accountBook(s).list; }
const books = new WeakMap<FinanceServer, { version: number; list: AccountName[]; byKey: Map<AccountKey, AccountName> }>();
function accountBook(s: FinanceServer) {
  let b = books.get(s);
  if (!b || b.version !== s.version) { const list = readAccountNames(s); books.set(s, (b = { version: s.version, list, byKey: new Map(list.map((a) => [a.key, a])) })); }
  return b;
}
function readAccountNames(s: FinanceServer): AccountName[] {
  const out: AccountName[] = [], list = (key: string) => s.peek<any[]>(key) ?? [];
  for (const a of list(K.accounts))
    out.push(named(`fid:${a.id}`, a.name, FID_TYPE[a.type ?? ''] ?? 'other', a.institution ?? 'Fidelity', tail(a.number), { closed: a.archived && FID_TYPE[a.type ?? ''] === 'old-plan' }));
  const dead = replacedSfIds(s);
  for (const a of list(K.sfAccounts)) {
    const inst = INSTITUTIONS.find(([rx]) => rx.test(a.org_domain ?? ''))?.[1] ?? a.org_name ?? '';
    out.push(named(`sf:${a.id}`, a.name, a.kind === 'bank' ? 'checking' : a.kind === 'credit_card' ? 'card' : 'bank-other', inst, tail(a.name), { replaced: dead.has(a.id) }));
  }
  for (const a of list(K.assets)) out.push({ key: `asset:${a.id}`, short: a.name, full: a.name, institution: '', mask: null, kind: a.type, sub: '', replaced: false });
  // two accounts that would print alike are told apart by their last digits
  const same = new Map<string, number>(); for (const a of out) if (!a.replaced) same.set(a.full, (same.get(a.full) ?? 0) + 1);
  return out.map((a) => (!a.replaced && same.get(a.full)! > 1 && a.mask ? { ...a, full: `${a.full} ··${a.mask}`, short: `${a.short} ··${a.mask}` } : a));
}
/** Display name of one account. An unknown key gives a neutral name, never a throw. */
export function accountName(s: FinanceServer, key: AccountKey): AccountName {
  return accountBook(s).byKey.get(key) ?? { key, short: 'Account', full: 'Account', institution: '', mask: null, kind: 'other', sub: '', replaced: false };
}
/** Account key of a ledger row ("simplefin" -> sf, "brokerage" -> fid). */
export const ledgerAccountKey = (r: { source: string; account_id: number }): AccountKey => `${r.source === 'simplefin' ? 'sf' : 'fid'}:${r.account_id}`;

// ------------------------------------------------------------------ symbols

export interface SymbolName { symbol: string; short: string; full: string; /** Units word for a quantity. */ unit: 'shares' | 'dollars' | 'units'; /** Show the ticker beside the name. */ showTicker: boolean }
const SYMBOLS: Record<string, Omit<SymbolName, 'symbol'>> = {
  AAPL: { short: 'Apple', full: 'Apple', unit: 'shares', showTicker: true },
  AGG: { short: 'Total Bond', full: 'iShares Core US Aggregate Bond ETF', unit: 'shares', showTicker: true },
  AMZN: { short: 'Amazon', full: 'Amazon', unit: 'shares', showTicker: true },
  BIL: { short: 'Treasury bills', full: 'SPDR 1-3 Month T-Bill ETF', unit: 'shares', showTicker: true },
  BND: { short: 'Total Bond', full: 'Vanguard Total Bond Market ETF', unit: 'shares', showTicker: true },
  COST: { short: 'Costco', full: 'Costco', unit: 'shares', showTicker: true },
  DIS: { short: 'Disney', full: 'Disney', unit: 'shares', showTicker: true },
  FSKAX: { short: 'Total US Market', full: 'Fidelity Total Market Index', unit: 'shares', showTicker: true },
  FSPGX: { short: 'Large Cap Growth', full: 'Fidelity Large Cap Growth Index', unit: 'shares', showTicker: true },
  FXAIX: { short: 'S&P 500', full: 'Fidelity 500 Index', unit: 'shares', showTicker: true },
  FXNAX: { short: 'Total Bond', full: 'Fidelity US Bond Index', unit: 'shares', showTicker: true },
  GLD: { short: 'Gold', full: 'SPDR Gold Shares', unit: 'shares', showTicker: true },
  GOOGL: { short: 'Alphabet', full: 'Alphabet', unit: 'shares', showTicker: true },
  ITOT: { short: 'Total US Market', full: 'iShares Core S&P Total US Stock Market ETF', unit: 'shares', showTicker: true },
  IVV: { short: 'S&P 500', full: 'iShares Core S&P 500 ETF', unit: 'shares', showTicker: true },
  JPM: { short: 'JPMorgan Chase', full: 'JPMorgan Chase', unit: 'shares', showTicker: true },
  META: { short: 'Meta', full: 'Meta', unit: 'shares', showTicker: true },
  MSFT: { short: 'Microsoft', full: 'Microsoft', unit: 'shares', showTicker: true },
  NFLX: { short: 'Netflix', full: 'Netflix', unit: 'shares', showTicker: true },
  NVDA: { short: 'NVIDIA', full: 'NVIDIA', unit: 'shares', showTicker: true },
  QQQ: { short: 'Nasdaq 100', full: 'Invesco QQQ', unit: 'shares', showTicker: true },
  SCHD: { short: 'US Dividend', full: 'Schwab US Dividend Equity ETF', unit: 'shares', showTicker: true },
  SGOV: { short: 'Treasury bills', full: 'iShares 0-3 Month Treasury', unit: 'shares', showTicker: true },
  SPAXX: { short: 'Cash', full: 'Fidelity Government Money Market', unit: 'dollars', showTicker: true },
  SPY: { short: 'S&P 500', full: 'SPDR S&P 500 ETF', unit: 'shares', showTicker: true },
  TSLA: { short: 'Tesla', full: 'Tesla', unit: 'shares', showTicker: true },
  V: { short: 'Visa', full: 'Visa', unit: 'shares', showTicker: true },
  VEA: { short: 'Developed Markets', full: 'Vanguard Developed Markets ETF', unit: 'shares', showTicker: true },
  VNQ: { short: 'Real Estate', full: 'Vanguard Real Estate ETF', unit: 'shares', showTicker: true },
  VOO: { short: 'S&P 500', full: 'Vanguard S&P 500 ETF', unit: 'shares', showTicker: true },
  VT: { short: 'Total World', full: 'Vanguard Total World Stock ETF', unit: 'shares', showTicker: true },
  VTI: { short: 'Total US Market', full: 'Vanguard Total Stock Market ETF', unit: 'shares', showTicker: true },
  VTSAX: { short: 'Total US Market', full: 'Vanguard Total Stock Market Index', unit: 'shares', showTicker: true },
  VTV: { short: 'US Value', full: 'Vanguard Value ETF', unit: 'shares', showTicker: true },
  VUG: { short: 'US Growth', full: 'Vanguard Growth ETF', unit: 'shares', showTicker: true },
  VWO: { short: 'Emerging Markets', full: 'Vanguard Emerging Markets ETF', unit: 'shares', showTicker: true },
  VXUS: { short: 'International', full: 'Vanguard Total International Stock ETF', unit: 'shares', showTicker: true },
  WMT: { short: 'Walmart', full: 'Walmart', unit: 'shares', showTicker: true },
};
/** A 401(k)'s activities name a Fidelity fund by its number. */
export const canonicalSymbol = (symbol: string): string => (symbol === '2328' ? 'FXAIX' : symbol);
/** What the brokerage calls each holding, as last read: the name of a symbol that is not in the table. */
let described = new Map<string, Omit<SymbolName, 'symbol'>>();
export function useHoldings(accounts: unknown): void {
  const m = new Map<string, Omit<SymbolName, 'symbol'>>();
  for (const a of Array.isArray(accounts) ? accounts as { positions?: { symbol?: string | null; description?: string | null; cash_equivalent?: boolean }[] }[] : []) for (const p of a.positions ?? []) {
    const full = titleCase((p.description ?? '').replace(/[®™]/g, '')), c = canonicalSymbol(p.symbol ?? ''); if (!c || !full || full.toUpperCase() === c) continue;
    const short = full.replace(/(?:[\s,]+(?:fund|etf|(?:investor|admiral|institutional|premium) (?:shares|class)|shares|(?:class|cl) [a-z]|common|com|stock|inc|corp|plc|ltd)\.?)+$/i, '') || full;
    m.set(c, { short: p.cash_equivalent ? 'Cash' : short, full, unit: p.cash_equivalent ? 'dollars' : 'shares', showTicker: /^[A-Z]{1,5}(?:[./-][A-Z])?$/.test(c) });
  }
  described = m;
}
export function symbolName(symbol: string | null | undefined): SymbolName {
  const c = canonicalSymbol(symbol ?? '');
  const plan = /^([A-Z]{2})(20\d\d)\d{3}$/.exec(c); // a 529's age-based portfolio: state, year, number
  if (plan) return { symbol: c, short: `${plan[1]} Portfolio ${plan[2]}`, full: `${plan[1]} Portfolio ${plan[2]}`, unit: 'units', showTicker: false };
  const said = !SYMBOLS[c] && !T.symbols[c] && described.get(c); if (said) return { symbol: c, ...said };
  if (!SYMBOLS[c] && !T.symbols[c] && /^(?=.*\d)(?=.*[A-Z])[A-Z\d]{4,5}$/.test(c)) return { symbol: c, short: 'Plan fund', full: 'Plan fund', unit: 'units', showTicker: false };
  return { symbol: c, ...(T.symbols[c] ? { ...T.symbols[c], unit: 'shares' as const, showTicker: true } : SYMBOLS[c] ?? { short: c || 'Other', full: c || 'Other', unit: 'shares' as const, showTicker: false }) };
}

// ------------------------------------------------------------------ categories

export interface CategoryName { key: string; label: string; /** ≤ 11 characters, for pads and chips. */ short: string; /** Fixed position: never sort a pad by amount. */ order: number; /** Can be written to a transaction or a rule. False for groups derived from Fidelity rows. */ assignable: boolean; group: 'everyday' | 'home' | 'getting around' | 'people' | 'money' | 'open' }
type C = [key: string, label: string, short: string, group: CategoryName['group'], assignable?: boolean];
const CATS: C[] = [
  ['groceries', 'Groceries', 'Groceries', 'everyday'], ['dining', 'Dining', 'Dining', 'everyday'], ['shopping', 'Shopping', 'Shopping', 'everyday'],
  ['entertainment', 'Entertainment', 'Fun', 'everyday'], ['subscriptions', 'Subscriptions', 'Subs', 'everyday'],
  ['home_services', 'Home services', 'Home', 'home'], ['utilities', 'Utilities', 'Utilities', 'home'], ['housing', 'Housing', 'Housing', 'home'], ['insurance', 'Insurance', 'Insurance', 'home'],
  ['auto', 'Car', 'Car', 'getting around'], ['fuel', 'Fuel', 'Fuel', 'getting around'], ['transport', 'Transport', 'Transport', 'getting around'], ['travel', 'Travel', 'Travel', 'getting around'],
  ['kids', 'Kids', 'Kids', 'people'], ['health', 'Health', 'Health', 'people'], ['fitness', 'Fitness', 'Fitness', 'people'], ['personal_care', 'Personal care', 'Care', 'people'], ['pets', 'Pets', 'Pets', 'people'], ['gifts', 'Gifts', 'Gifts', 'people'],
  ['taxes', 'Taxes', 'Taxes', 'money'], ['government', 'Government', 'Government', 'money'], ['cash', 'Cash', 'Cash', 'money'], ['interest', 'Interest', 'Interest', 'money'], ['income', 'Income', 'Income', 'money'],
  ['mortgage', 'Mortgage', 'Mortgage', 'home', false], ['rent', 'Rent', 'Rent', 'home', false],
  ['card_bills', 'Card bills, contents unknown', 'Card bills', 'open', false], ['untagged_eft', 'Unlabeled EFT', 'EFT', 'open', false],
  ['transfer', 'Needs an answer', 'Answer', 'open'], ['uncategorized', 'Uncategorized', 'None', 'open', false],
];
/** Every known category in its fixed display order. */
export const CATEGORIES: readonly CategoryName[] = CATS.map(([key, label, short, group, assignable], order) => ({ key, label, short, order, assignable: assignable ?? true, group }));
const catByKey = new Map(CATEGORIES.map((c) => [c.key, c]));
/** Label of a category key. null and '' are "Uncategorized"; unknown free text is tidied and sorts after the known ones. */
export function categoryName(key: string | null | undefined): CategoryName {
  const k = key ? key : 'uncategorized';
  const hit = catByKey.get(k);
  if (hit) return hit;
  const t = k.replace(/[_-]+/g, ' ').trim();
  const label = t.charAt(0).toUpperCase() + t.slice(1);
  return { key: k, label, short: label.length > 11 ? label.split(' ')[0]!.slice(0, 11) : label, order: CATEGORIES.length, assignable: true, group: 'everyday' };
}
/** Sort comparator: fixed order, then alphabetical for free-text categories. */
export const byCategoryOrder = (a: string | null | undefined, b: string | null | undefined): number => {
  const x = categoryName(a), y = categoryName(b);
  return x.order - y.order || x.label.localeCompare(y.label);
};

// ------------------------------------------------------------------ flows, buckets, reasons

export const FLOW_NAMES: Readonly<Record<string, string>> = { income: 'Income', investment_income: 'Dividends and interest', spending: 'Spending', fees: 'Fees', transfer: 'Moved', portfolio: 'Trades', unclassified: 'Unexplained' };
export const flowName = (k: string): string => FLOW_NAMES[k] ?? categoryName(k).label;
export const BUCKET_NAMES: Readonly<Record<string, string>> = { card_spending: 'Card spending', bank_debits: 'From checking', mortgage: 'Mortgage', rent: 'Rent', taxes: 'Taxes', untagged_eft: 'Unlabeled EFT', cc_payment_untracked: 'Untracked cards', other: 'Other bills', cc_payment: 'Card payments' };
export const bucketName = (k: string | null | undefined): string => (k ? BUCKET_NAMES[k] ?? categoryName(k).label : 'Other');
const ISSUERS: Record<string, string> = { chase: 'Chase', amazon: 'Amazon Store Card', citi: 'Citi', lowes: "Lowe's", wellsfargo: 'Wells Fargo', bankofamerica: 'BofA' };
const REASONS: Record<string, string> = {
  card_charge: 'Card charge', card_refund: 'Refund', card_refund_matched: 'Refund', card_payment_prefeed: 'Charged before the feed began', card_payment_received: 'Card payment received',
  card_credit_unknown: 'Card credit, unexplained', bank_debit: 'From checking', bank_inflow_unknown: 'Into checking, unexplained', brokerage_outflow: 'From Brokerage', brokerage_inflow_unknown: 'Into Fidelity, unexplained',
  payroll_into_brokerage: 'Payroll', retirement_contribution: 'Into 401(k)', dividend: 'Dividend or interest', trade: 'Trade', paired: 'Both sides matched', from_own_brokerage: 'From Brokerage', brokerage_to_own_bank: 'To checking',
  from_other_brokerage: 'From another brokerage', fidelity_own_account: 'Between Fidelity accounts', rollover: 'Rollover', journal_in: 'Between Fidelity accounts', journal_out: 'Between Fidelity accounts', zero_amount: 'No amount', flow_rule: 'Your rule',
};
/** Plain words for a ledger row's `reason`. */
export function reasonName(reason: string): string {
  const [head, arg] = reason.split(':');
  if (head === 'duplicate_of') return 'Copy of another row';
  if (head === 'user_rule') return 'Your rule';
  if (head === 'cc_payment_untracked') return `Bill of a card with no feed${arg && ISSUERS[arg] ? ' · ' + ISSUERS[arg] : ''}`;
  if (head === 'cc_payment_tracked') return `Card payment${arg && ISSUERS[arg] ? ' · ' + ISSUERS[arg] : ''}`;
  return REASONS[reason] ?? categoryName(reason).label;
}

// ------------------------------------------------------------------ bills and subscriptions

export interface RecurringName {
  /** Same for a bill and its subscription. */
  key: string;
  name: string;
  /** Quiet second line; may be ''. */
  detail: string;
  /** Name is a guess from amounts or ids: carry the "≈" treatment. */
  inferred: boolean;
  /** Merchant key to open the history. */
  merchantKey: string;
  /** False for repeat visits that are not subscriptions (coffee, groceries). */
  subscription: boolean;
  /** True for rows not worth a line (a wire fee seen twice). */
  minor: boolean;
}
type R = { rx: RegExp; min?: number; max?: number; name: string; detail?: string; inferred?: true; notSub?: true; minor?: true; m?: string };
/** Bills whose statement text does not say what they are for, and plans that only the price tells apart. A household's own are in its hints. */
const RECURRING: readonly R[] = [
  { rx: /MORTGAGE SERV/i, name: 'Mortgage', notSub: true },
  { rx: /Ally Auto|Ford (?:Motor )?Cr|GM Financial|Honda Fin|Hyundai Motor Fin|Nissan Motor Acc|Subaru Motors Fin|Tesla Fin|Toyota Fin|VW Credit/i, name: 'Car payment', notSub: true },
  { rx: /^Wire Transfer Fee$/i, name: 'Wire fee', notSub: true, minor: true },
  { rx: /^YouTube$/i, min: 50, name: 'YouTube TV', inferred: true, m: 'YouTube' }, { rx: /^YouTube$/i, name: 'YouTube Premium', inferred: true, m: 'YouTube' },
];
/** Shops people go back to: regular, but not a subscription. */
const VISITS = /albertsons|aldi|bagel|bakery|caf[eé]|chick-fil|chipotle|circle k|coffee|costco|dunkin|exxon|grill|grocer|h-e-b|kroger|lidl|market\b|mcdonald|meijer|panera|pizza|publix|restaurant|safeway|shell\b|starbucks|sushi|taco|target|trader joe|walmart|wegmans|whole ?foods/i;
/**
 * Name of a predicted bill or a detected subscription. `amount` tells twins apart (two plans of one service).
 */
export function recurringName(label: string, amount = 0): RecurringName {
  const a = Math.abs(amount);
  const r = [...T.recurring, ...RECURRING].find((x: R) => x.rx.test(label) && (x.min === undefined || a >= x.min) && (x.max === undefined || a < x.max));
  if (!r) {
    const m = merchant(label.replace(/ as of \d{4}-\d\d-\d\d/, '').replace(/ \(Cash\)$/, ''));
    return { key: m.key, name: m.name, detail: '', inferred: false, merchantKey: m.key, subscription: !VISITS.test(m.name), minor: false };
  }
  return { key: slug(r.name), name: r.name, detail: r.detail ?? '', inferred: !!r.inferred, merchantKey: slug(r.m ?? r.name), subscription: !r.notSub, minor: !!r.minor };
}
/** Name of a row of GET /upcoming-bills. */
export const billName = (b: { merchant_label: string; predicted_amount: number }): RecurringName => recurringName(b.merchant_label, b.predicted_amount);
/** Name of a row of GET /simplefin/subscriptions. */
export const subscriptionName = (x: { label: string; mean_amount: number }): RecurringName => recurringName(x.label, x.mean_amount);

// ------------------------------------------------------------------ market

export const MARKET_STATE_NAMES: Readonly<Record<string, string>> = { REGULAR: 'Open', PRE: 'Pre-market', POST: 'After hours', POSTPOST: 'Closed', PREPRE: 'Closed', CLOSED: 'Closed' };
