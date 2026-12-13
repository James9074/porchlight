/**
 * What is coming: bills, subscriptions, paydays, interest, dividends; whether the paying accounts cover it;
 * what idle cash earns; how long it lasts; and one event stream for a timeline.
 *
 * Every event says how sure it is:
 * - posted     in the ledger
 * - scheduled  date and size are fixed by a contract or a steady charge
 * - estimated  worked out here from history; print "≈"
 * An estimate never turns into a fact here, and nothing is invented past what the API knows: bills reach 90 days, paydays,
 * interest and dividends stop at the same horizon.
 *
 * Counted once: a bill that is also a subscription is one row (the bill's date wins); a store card paid as a bill has its
 * balance left out; a charge on a card is not cash leaving that day (the card payment is).
 */
import type { FinanceServer } from './server';
import type * as T from './types';
import { projectScenario } from './server';
import { LIQUID_TYPES } from './config';
import { burnKey, K } from './keys';
import { addDays, addMonths, daysBetween, etDayOf, fmtDate, isoDay, monthEnd, monthStart, toDate } from './format';
import { accountNames, billName, canonicalSymbol, ledgerAccountKey, merchantOf, slug, subscriptionName, symbolName, type AccountKey, type AccountName } from './names';
import { liquidAssets, type LiquidAssets } from './liquid';
import { spending as movement, incomeKind } from './spending';
import { distinct, uniqueIds } from './unique';

const cents = (n: number): number => { const v = Math.round((n + Number.EPSILON * Math.sign(n)) * 100) / 100; return v === 0 ? 0 : v; };
const sum = <X>(xs: readonly X[], f: (x: X) => number): number => xs.reduce((s, x) => s + f(x), 0);
const med = (xs: readonly number[]): number => { const a = [...xs].sort((p, q) => p - q), n = a.length; return n ? (n % 2 ? a[(n - 1) / 2]! : (a[n / 2 - 1]! + a[n / 2]!) / 2) : 0; };
const dayOf = (iso: string): string => iso.slice(0, 10);
/** Day of a balance: the API's timestamps are UTC. */
const balanceDay = (server: FinanceServer, at: string | null | undefined): string => (at ? etDayOf(at) : server.today);
const usd = (n: number): string => Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// ------------------------------------------------------------------ bank days

const nthWeekday = (y: number, m: number, wd: number, n: number): string => { const first = new Date(Date.UTC(y, m, 1)).getUTCDay(); return isoDay(Date.UTC(y, m, 1 + ((wd - first + 7) % 7) + (n - 1) * 7)); };
const lastWeekday = (y: number, m: number, wd: number): string => { const l = new Date(Date.UTC(y, m + 1, 0)); return isoDay(l.getTime() - ((l.getUTCDay() - wd + 7) % 7) * 86400000); };
const holidayCache = new Map<number, Set<string>>();
/** Federal Reserve holidays of a year (a Sunday holiday is kept on Monday; a Saturday one is not moved). */
export function bankHolidays(year: number): ReadonlySet<string> {
  let s = holidayCache.get(year);
  if (!s) {
    const fixed = (m: number, d: number) => { const t = Date.UTC(year, m, d); return isoDay(new Date(t).getUTCDay() === 0 ? t + 86400000 : t); };
    s = new Set([fixed(0, 1), nthWeekday(year, 0, 1, 3), nthWeekday(year, 1, 1, 3), lastWeekday(year, 4, 1), fixed(5, 19), fixed(6, 4), nthWeekday(year, 8, 1, 1), nthWeekday(year, 9, 1, 2), fixed(10, 11), nthWeekday(year, 10, 4, 4), fixed(11, 25)]);
    holidayCache.set(year, s);
  }
  return s;
}
export const isBankDay = (d: string): boolean => { const wd = toDate(d).getUTCDay(); return wd !== 0 && wd !== 6 && !bankHolidays(+d.slice(0, 4)).has(d); };
/** The day itself when banks are open, else the next open day. */
export const onOrAfterBankDay = (d: string): string => { while (!isBankDay(d)) d = addDays(d, 1); return d; };
/** The day itself when banks are open, else the last open day before it. */
export const onOrBeforeBankDay = (d: string): string => { while (!isBankDay(d)) d = addDays(d, -1); return d; };

// ------------------------------------------------------------------ events

export type AheadCertainty = 'posted' | 'scheduled' | 'estimated';
export type AheadKind =
  | 'bill' | 'subscription' | 'card-payment' | 'payday' | 'interest' | 'dividend' | 'yearly'
  | 'charge' | 'refund' | 'income' | 'unexplained' | 'move';
export interface AheadAccount { key: AccountKey; label: string; /** cash: money leaves or lands here. card: it joins a card balance. */ kind: 'cash' | 'card' | 'retirement' | 'other' }
export interface AheadLeg { label: string; amount: number; date: string; account: AheadAccount; spendable: boolean; /** Not seen in the feed yet. */ awaiting: boolean }
export interface AheadEvent {
  id: string; date: string; title: string; detail: string;
  /** Signed: out is negative. Null when no amount is known, or when no money moves that day. */
  amount: number | null;
  certainty: AheadCertainty; kind: AheadKind; account: AheadAccount | null;
  /** API response(s) it comes from. */
  source: string;
  /** Why it is here, in a few words (for "explain this number"). */
  why: string;
  /** Money leaves or reaches a cash account that day. False for charges that land on a card and reinvested dividends. */
  cash: boolean;
  /** The date has passed but its feed has not caught up: not late, just not in yet. */
  awaiting: boolean;
  /** Name is a guess. */
  inferred: boolean;
  /** Title is a person's name: privacy mode masks it. */
  person: boolean;
  /** Usual range where the amount varies. */
  range: { min: number; max: number } | null;
  legs: AheadLeg[];
  ref: { bill?: string; subscription?: string; card?: AccountKey; ledger?: string; merchant?: string };
}
const ev = (e: Partial<AheadEvent> & Pick<AheadEvent, 'id' | 'date' | 'title' | 'amount' | 'certainty' | 'kind' | 'source' | 'why'>): AheadEvent => ({ detail: '', account: null, cash: false, awaiting: false, inferred: false, person: false, range: null, legs: [], ref: {}, ...e });

// ------------------------------------------------------------------ context (cached per server version)

interface Ctx { version: number; mode: string; memo: Map<string, unknown> }
const ctxs = new WeakMap<FinanceServer, Ctx>();
function memo<X>(server: FinanceServer, key: string, make: () => X): X {
  let c = ctxs.get(server);
  if (!c || c.version !== server.version || c.mode !== server.mode) ctxs.set(server, (c = { version: server.version, mode: server.mode, memo: new Map() }));
  if (!c.memo.has(key)) c.memo.set(key, make());
  return c.memo.get(key) as X;
}
const raw = <X>(server: FinanceServer, key: string): X | undefined => memo(server, 'raw:' + key, () => server.stored<X>(key));
const names = (server: FinanceServer) => memo(server, 'names', () => new Map(accountNames(server).map((a) => [a.key, a])));
const KIND: Partial<Record<AccountName['kind'], AheadAccount['kind']>> = { brokerage: 'cash', checking: 'cash', 'bank-other': 'cash', card: 'card', roth: 'retirement', '401k': 'retirement', ira: 'retirement', 'old-plan': 'retirement' };
function account(server: FinanceServer, key: AccountKey | null): AheadAccount | null {
  if (!key) return null;
  const n = names(server).get(key);
  return { key, label: n?.full ?? 'Account', kind: KIND[n?.kind ?? 'other'] ?? 'other' };
}
/** Newest row seen from an account's feed. Fidelity accounts share one feed. */
export function feedThrough(server: FinanceServer, key: AccountKey): string | null {
  return memo(server, 'feed:' + key, () => { const fid = key.startsWith('fid:'); return server.ledger.find((r) => (fid ? r.source !== 'simplefin' : ledgerAccountKey(r) === key))?.date ?? null; });
}
const accountsOf = (server: FinanceServer): T.Account[] => (raw<T.Account[]>(server, K.accounts) ?? []).filter((a) => !a.archived);
const sfOf = (server: FinanceServer): T.SfAccount[] => (raw<T.SfAccount[]>(server, K.sfAccounts) ?? []).filter((a) => a.counted);
const isEmpty = (server: FinanceServer) => server.mode === 'empty';
const mainBrokerage = (server: FinanceServer): T.Account | undefined => accountsOf(server).find((a) => a.type === 'taxable');
const unarchivedBank = (server: FinanceServer): T.SfAccount | undefined => sfOf(server).find((a) => a.kind === 'bank');

// ------------------------------------------------------------------ bills

export interface BillOccurrence { /** Day the money moves: ACH dates shifted off weekends and bank holidays. */ date: string; predictedDate: string; amount: number; state: 'due' | 'awaiting' | 'overdue' }
export interface BillItem {
  id: string; name: string; detail: string; inferred: boolean; label: string; merchantKey: string;
  amount: number; lastAmount: number; lastDate: string; observations: number; confidence: string; cadence: string;
  /** Amount does not move. */
  steady: boolean;
  /** Usual low and high, only where it means something (not for one-offs under the same merchant). */
  range: { min: number; max: number } | null;
  account: AheadAccount | null;
  /** Charged to a card, so no cash leaves that day. */
  onCard: boolean;
  /** Pays a card: the card's own balance must not be counted as well. */
  cardPayment: boolean;
  subscriptionId: string | null;
  /** Not worth a line (a wire fee seen twice). Kept out of totals. */
  minor: boolean;
  next: BillOccurrence; occurrences: BillOccurrence[];
  /** As the API gave it, for setBillEnded. */
  api: T.Bill;
}
const BILLS_KEY = K.bills;
/** Days of bills the API predicts. */
export const BILL_HORIZON_DAYS = 90;

interface BillLine { id: string; rows: T.Bill[] }
/**
 * Each predicted bill once, with its rows soonest first. The only place a bill gets its id: the display name's key, stable while
 * amounts move; a twin (a second line under the same name) carries its amount too.
 */
function billLines(server: FinanceServer): BillLine[] {
  return memo(server, 'billlines', () => {
    const groups = new Map<string, T.Bill[]>();
    for (const b of raw<T.Bills>(server, BILLS_KEY)?.bills ?? []) { const k = [billName(b).key, b.merchant_label, b.source, b.last_actual_amount].join('|'), g = groups.get(k); if (g) g.push(b); else groups.set(k, [b]); }
    const lines = [...groups.values()].flatMap((g): T.Bill[][] => {
      // two rows for one day are two lines, however alike
      const lanes: T.Bill[][] = [];
      for (const b of [...g].sort((x, y) => x.predicted_date.localeCompare(y.predicted_date))) { const lane = lanes.find((l) => l.at(-1)!.predicted_date !== b.predicted_date); if (lane) lane.push(b); else lanes.push([b]); }
      return lanes;
    });
    // the one seen most often first: the usual line keeps the plain id when a new one joins
    const ids = uniqueIds(lines, (g) => billName(g[0]!).key, { tell: (g) => Math.round(g[0]!.last_actual_amount), order: (a, b) => b[0]!.count_of_observations - a[0]!.count_of_observations || a[0]!.merchant_label.localeCompare(b[0]!.merchant_label) || a[0]!.source.localeCompare(b[0]!.source) || b[0]!.last_actual_amount - a[0]!.last_actual_amount });
    return lines.map((rows) => ({ id: ids.get(rows)!, rows }));
  });
}

/** Every predicted bill once, with its dates in the next 90 days, soonest first. */
export function billList(server: FinanceServer): BillItem[] {
  if (isEmpty(server)) return [];
  return memo(server, 'bills', () => {
    const subs = subMatches(server), out: BillItem[] = [], taken = new Set<string>();
    for (const { id, rows: g } of billLines(server)) {
      const b = g[0]!, n = billName(b);
      const onCard = b.source === 'simplefin_cc';
      const key = payerOf(server, b);
      const through = key ? feedThrough(server, key) : null;
      const open = g.filter((x) => x.predicted_date > server.today || !paidAlready(server, b, n.merchantKey, key, x, taken));
      if (!open.length) continue; // its one charge is in
      const occurrences = open.map((x): BillOccurrence => {
        const date = onCard ? x.predicted_date : onOrAfterBankDay(x.predicted_date);
        // late only when the feed has news from two days after the due date and still shows nothing
        const state = date >= server.today && !x.overdue ? 'due' : through && through >= addDays(date, 2) ? 'overdue' : date >= server.today ? 'due' : 'awaiting';
        return { date, predictedDate: x.predicted_date, amount: x.predicted_amount, state };
      });
      const sub = subs.get(id) ?? null;
      out.push({
        id, name: n.name, detail: n.detail, inferred: n.inferred, label: b.merchant_label, merchantKey: n.merchantKey, amount: b.predicted_amount, lastAmount: b.last_actual_amount, lastDate: b.last_actual_date, observations: b.count_of_observations, confidence: b.confidence, cadence: b.cadence,
        steady: b.confidence !== 'low' && Math.abs(b.predicted_amount / b.last_actual_amount - 1) <= 0.01 && (!b.amount_varies || !!sub),
        range: b.amount_varies && !sub && !onCard && b.count_of_observations >= 6 ? { min: b.amount_min, max: b.amount_max } : null,
        account: account(server, key), onCard, cardPayment: /STORECRD|CREDIT C|CARD ?PAYMENT/i.test(b.merchant_label), subscriptionId: sub, minor: n.minor || b.confidence === 'low',
        next: occurrences[0]!, occurrences, api: b,
      });
    }
    return out.sort((a, b) => a.next.date.localeCompare(b.next.date) || b.amount - a.amount);
  });
}
export interface EndedBillItem { id: string; name: string; amount: number; endedOn: string; /** For setBillEnded(api, false). */ api: T.EndedBill }
/** Bills marked as ended that would be due again if put back, newest first. */
export function endedBills(server: FinanceServer): EndedBillItem[] {
  if (isEmpty(server)) return [];
  return memo(server, 'endedbills', () => (raw<T.Bills>(server, BILLS_KEY)?.ended ?? []).map((b) => ({ id: [b.merchant_key, b.source, b.charge_min, b.charge_max].join('|'), name: billName(b).name, amount: b.predicted_amount, endedOn: b.ended_on, api: b })));
}
/** Days a charge may come before its predicted day, and after it. */
const EARLY = 5, LATE = 10;
const words = (t: string): string[] => t.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 3 && !/^\d+$/.test(w));
/**
 * A charge whose day has come and that is in the feed under another name or a slightly other amount, so the API still waits for it.
 * The same merchant at about the amount (a merchant seen now and then: within its usual range), or the same amount to the cent with a
 * word of the name. Each row pays one bill.
 */
function paidAlready(server: FinanceServer, b: T.Bill, merchantKey: string, key: AccountKey | null, x: T.Bill, taken: Set<string>): boolean {
  if (!key) return false;
  const from = addDays(x.predicted_date, -EARLY), to = addDays(x.predicted_date, LATE), label = words(b.merchant_label), seen = new Map<string, string>();
  const same = (r: T.LedgerRow) => { let k = seen.get(r.key); if (k === undefined) seen.set(r.key, (k = merchantOf(server, r).key)); return k === merchantKey; };
  const mine = server.ledger.filter((r) => r.amount < 0 && r.date <= to && r.date >= addDays(from, -60) && r.reason !== 'duplicate' && !r.reason.startsWith('duplicate_of') && liveKey(server, ledgerAccountKey(r)) === key);
  const rare = mine.filter((r) => r.date < from && same(r)).length <= 3, near = (a: number, part: number) => Math.abs(a - x.predicted_amount) <= Math.max(1, x.predicted_amount * part);
  const hit = mine.find((r) => r.date >= from && r.date > b.last_actual_date && !taken.has(r.key) && ((same(r) && (near(-r.amount, 0.15) || (rare && x.amount_varies && -r.amount >= x.amount_min * 0.85 && -r.amount <= x.amount_max * 1.15))) || (Math.abs(-r.amount - x.predicted_amount) < 0.005 && words(r.description).some((w) => label.includes(w)))));
  if (hit) taken.add(hit.key);
  return !!hit;
}
/** The account a bill was last paid from: the row behind its last charge, else the main account of its source. */
function payerOf(server: FinanceServer, b: T.Bill): AccountKey | null {
  if (b.source === 'fidelity') {
    const hit = server.ledger.find((r) => r.source !== 'simplefin' && r.date === b.last_actual_date && Math.abs(r.amount + b.last_actual_amount) < 0.005), main = mainBrokerage(server);
    return hit ? ledgerAccountKey(hit) : main ? `fid:${main.id}` : null;
  }
  const label = b.merchant_label.toLowerCase(), card = b.source === 'simplefin_cc', kinds = new Map((raw<T.SfAccount[]>(server, K.sfAccounts) ?? []).map((a) => [a.id, a.kind]));
  const same = server.tx.filter((t) => t.amount < 0 && (kinds.get(t.account_id) === 'credit_card') === card && dayOf(t.posted) === b.last_actual_date);
  const hit = same.find((t) => (t.payee ?? '').toLowerCase() === label) ?? same.find((t) => Math.abs(t.amount + b.last_actual_amount) < 0.005), bank = unarchivedBank(server);
  return hit ? `sf:${liveSf(server, hit.account_id)}` : !card && bank ? `sf:${bank.id}` : null;
}

// ------------------------------------------------------------------ subscriptions

export interface PriceChange { from: number; to: number; delta: number; pct: number; /** First charge at (about) the new price. */ date: string; /** Under 2%: usually tax. */ small: boolean }
export interface SubItem {
  /** Stable across syncs (the API's merchant_key is not). */
  id: string; name: string; detail: string; inferred: boolean; label: string; /** The shop its charges are listed under. */ merchantKey: string;
  /** Pass to setSubscriptionNote. */
  apiKey: string; noteKey: string | null; note: string;
  /** Car named in the note, as written there. Notes can be old. */
  vehicle: string | null;
  account: AheadAccount | null; /** PayPal, Google Play or ''. */ via: string;
  category: string | null; txIds: number[];
  /** Last charge, and how many per month. */
  charge: number; perCycle: number; monthly: number; annual: number; /** The API's lifetime mean per month; trails price rises. */ apiMonthly: number;
  cadence: string; confidence: string; firstDate: string; lastDate: string; nextDate: string | null; billId: string | null;
  /** One point per cycle, oldest first, followed back through the bank and card rows. */
  charges: { date: string; amount: number }[];
  priceChange: PriceChange | null;
  /** Repeat visits rather than a subscription. */
  doubtful: boolean;
  /** Quiet hint, never an alert: two equal charges in one cycle, or another line from the same merchant on the same account. */
  possibleDuplicate: 'equal charges' | 'same merchant' | null;
  /** merged: an old price or payment route of something still running. irregular: the API says stopped, but it was charged lately. */
  status: 'active' | 'stopped' | 'irregular' | 'merged';
}
export interface SubList {
  active: SubItem[]; /** Stopped, merged into a live one, or charging irregularly (not in the totals). */ other: SubItem[];
  count: number; monthly: number; annual: number; /** Without the doubtful ones. */ monthlySure: number; apiMonthly: number;
  /** Changes of price in the last year, newest first. */
  priceChanges: { item: SubItem; change: PriceChange }[];
}
const SUBS_KEY = K.subscriptions;
const lastCharge = (s: T.Subscription): number => s.recent_charges.at(-1)?.amount ?? s.mean_amount;
const cycleNow = (s: T.Subscription): number => cents(lastCharge(s) * s.charges_per_cycle);
const subsOf = (server: FinanceServer): T.Subscription[] => raw<T.Subscriptions>(server, SUBS_KEY)?.subscriptions ?? [];
/**
 * The only place a subscription gets its id. The name's key for the first line of a merchant (the oldest running one), the API's key
 * behind it for its twins and for lines that ended.
 */
function subIds(server: FinanceServer): Map<T.Subscription, string> {
  return memo(server, 'subids', () => uniqueIds(subsOf(server), (s) => (s.status === 'active' ? subscriptionName(s).key : `${subscriptionName(s).key}-was-${slug(s.merchant_key)}`), {
    tell: (s) => s.merchant_key, order: (a, b) => a.first_charge_date.localeCompare(b.first_charge_date) || a.merchant_key.localeCompare(b.merchant_key) || b.mean_amount - a.mean_amount,
  }));
}
/** bill id -> subscription id. One charge, one row: of two lines alike in name and price, each bill gets its own. */
function subMatches(server: FinanceServer): Map<string, string> {
  return memo(server, 'submatch', () => {
    const m = new Map<string, string>(), ids = subIds(server), free = new Set(subsOf(server).filter((s) => s.status === 'active'));
    for (const { id, rows: [b] } of billLines(server)) {
      const fits = [...free].filter((x) => x.label.toLowerCase() === b!.merchant_label.toLowerCase() && Math.abs(cycleNow(x) - b!.last_actual_amount) < 0.005), s = fits.find((x) => x.last_charge_date === b!.last_actual_date) ?? fits[0];
      if (s) { free.delete(s); m.set(id, ids.get(s)!); }
    }
    return m;
  });
}
const txById = (server: FinanceServer) => memo(server, 'txById', () => new Map(server.tx.map((t) => [t.id, t])));
const replaced = (server: FinanceServer): Map<number, number> => memo(server, 'replaced', () => { const m = new Map<number, number>(); for (const g of raw<T.DuplicateGroup[]>(server, K.duplicates) ?? []) for (const id of g.suggested_archive) m.set(id, g.suggested_keep); return m; });
const liveSf = (server: FinanceServer, id: number): number => replaced(server).get(id) ?? id;
/** The account that replaced a dead copy, by key. */
const liveKey = (server: FinanceServer, key: AccountKey): AccountKey => (key.startsWith('sf:') ? `sf:${liveSf(server, +key.slice(3))}` : key);

/** Follows each subscription's charges back through the rows, one per cycle and line, without taking another line's charges. */
function chargeHistory(server: FinanceServer, subs: T.Subscription[]): Map<T.Subscription, { date: string; amount: number }[]> {
  const tx = txById(server), used = new Set<number>(), out = new Map<T.Subscription, { date: string; amount: number }[]>();
  const order = [...subs].sort((a, b) => Number(a.is_variable) - Number(b.is_variable) || a.amount_stddev / (a.mean_amount || 1) - b.amount_stddev / (b.mean_amount || 1));
  const chains = new Map<T.Subscription, T.SfTx[][]>();
  const pool = (s: T.Subscription) => { const seed = s.sample_transaction_ids.map((i) => tx.get(i)).filter((t): t is T.SfTx => !!t); const payees = new Set(seed.map((t) => t.payee)), accts = new Set(seed.map((t) => liveSf(server, t.account_id))); return server.tx.filter((t) => t.amount < 0 && payees.has(t.payee) && accts.has(liveSf(server, t.account_id)) && !server.isDuplicateTx(t.id)); };
  const pools = new Map(order.map((s) => [s, pool(s)]));
  // heads first, so no line can claim another's latest charge
  for (const s of order) {
    const heads = pools.get(s)!.filter((t) => !used.has(t.id) && dayOf(t.posted) === s.last_charge_date && Math.abs(-t.amount - lastCharge(s)) < 0.005).slice(0, s.charges_per_cycle);
    heads.forEach((t) => used.add(t.id)); chains.set(s, heads.map((t) => [t]));
  }
  for (const s of order) {
    for (const chain of chains.get(s)!) {
      for (let missed = 0; missed < 2;) {
        const cur = chain.at(-1)!, want = addMonths(dayOf(cur.posted), -1 - missed);
        const multi = s.charges_per_cycle > 1;
        const best = pools.get(s)!.filter((t) => !used.has(t.id) && Math.abs(daysBetween(dayOf(t.posted), want)) <= 6)
          .map((t) => ({ t, r: Math.abs(Math.log(t.amount / cur.amount)) })).filter((x) => x.r <= Math.log(multi ? 5 : 1.9))
          .sort((a, b) => Math.round(a.r * 200) - Math.round(b.r * 200) || Math.abs(daysBetween(dayOf(a.t.posted), want)) - Math.abs(daysBetween(dayOf(b.t.posted), want)))[0];
        if (!best) { missed++; continue; }
        used.add(best.t.id); chain.push(best.t); missed = 0;
      }
    }
    const byMonth = new Map<string, { date: string; amount: number; n: number }>();
    for (const t of chains.get(s)!.flat()) { const k = t.posted.slice(0, 7), e = byMonth.get(k); if (e) { e.amount = cents(e.amount - t.amount); e.n++; } else byMonth.set(k, { date: dayOf(t.posted), amount: -t.amount, n: 1 }); }
    const all = [...byMonth.values()].sort((a, b) => a.date.localeCompare(b.date));
    out.set(s, all.filter((x) => x.n === s.charges_per_cycle).map(({ date, amount }) => ({ date, amount })));
  }
  return out;
}
/** Newest change of price in a list of charges: a step of at least 10 cents and 0.5%. Bills that move every month compare the usual price before with the latest. */
export function findPriceChange(charges: readonly { date: string; amount: number }[]): PriceChange | null {
  const stepped = (a: number, b: number) => Math.abs(b - a) >= 0.1 && Math.abs(b - a) / a >= 0.005;
  const make = (from: number, to: number, date: string): PriceChange => ({ from, to, delta: cents(to - from), pct: (to / from - 1) * 100, date, small: Math.abs(to / from - 1) < 0.02 });
  const steps: number[] = [];
  for (let i = 1; i < charges.length; i++) if (stepped(charges[i - 1]!.amount, charges[i]!.amount)) steps.push(i);
  if (!steps.length) return null;
  const last = charges.at(-1)!;
  const recent = steps.filter((i) => i >= charges.length - 4);
  if (recent.length >= 3) { // moves every month
    const before = charges.slice(0, -4); if (before.length < 3) return null;
    const count = new Map<number, number>(); for (const c of before) count.set(c.amount, (count.get(c.amount) ?? 0) + 1);
    const usual = [...count.entries()].sort((a, b) => b[1] - a[1])[0]!; if (usual[1] < 2 || !stepped(usual[0], last.amount)) return null;
    const i = charges.findIndex((c, j) => charges.slice(j).filter((x) => Math.abs(x.amount / usual[0] - 1) > 0.05).length >= charges.length - j - 1 && Math.abs(c.amount / usual[0] - 1) > 0.05);
    return make(usual[0], last.amount, charges[Math.max(0, i)]!.date);
  }
  const i = steps.at(-1)!;
  return make(charges[i - 1]!.amount, charges[i]!.amount, charges[i]!.date);
}
const MODELS = new RegExp(`\\b(?:${'Accord|Altima|Atlas|Blazer EV|Blazer|Bolt|Bronco|Camry|Cayenne|Civic|Colorado|Corolla|Corvette|CR-V|Crosstrek|CX-\\d+|Cybertruck|Equinox EV|Equinox|Escalade|Escape|EV[69]|Explorer|F-150|Forester|Golf|Grand Cherokee|Highlander|ID\\.4|Ioniq \\d|Kona|Leaf|Lyriq|Macan|Maverick|Miata|Model [3SXY]|Mustang|Odyssey|Optiq|Outback|Palisade|Pilot|Prius|R1[TS]|Ram 1500|Ranger|RAV4|Rogue|Santa Fe|Sienna|Sierra|Silverado|Sorento|Suburban|Tacoma|Tahoe|Taycan|Telluride|Tiguan|Traverse|Truck|Tucson|Tundra|Vistiq|Wrangler'})\\b`, 'gi');
/** Cars a note names: well-known models, and any word of the name of a car owned now. */
function carsIn(server: FinanceServer, note: string): string[] {
  if (!note) return [];
  const own = (raw<T.ManualAsset[]>(server, K.assets) ?? []).filter((a) => a.type === 'car').flatMap((a) => a.name.match(/[A-Za-z][\w-]{3,}/g) ?? []).filter((w) => new RegExp(`\\b${w}\\b`, 'i').test(note));
  return [...new Set([...(note.match(MODELS) ?? []), ...own])];
}

/** Subscriptions, cleaned: current price, yearly cost, who pays, notes, price changes. Totals use the last charge, not the API's lifetime mean. */
export function subscriptionList(server: FinanceServer): SubList {
  if (isEmpty(server)) return { active: [], other: [], count: 0, monthly: 0, annual: 0, monthlySure: 0, apiMonthly: 0, priceChanges: [] };
  return memo(server, 'subs', () => {
    const all = subsOf(server), ids = subIds(server), tx = txById(server), bills = billList(server);
    const act = all.filter((s) => s.status === 'active'), hist = memo(server, 'subhist', () => chargeHistory(server, act));
    const yearAgo = addMonths(server.today, -12), shops = memo(server, 'shops', () => new Set(movement(server).everything.map((r) => r.merchantKey)));
    const item = (s: T.Subscription): SubItem => {
      const sample = s.sample_transaction_ids.map((i) => tx.get(i)).filter((t): t is T.SfTx => !!t), newest = sample.at(-1);
      const acctId = newest ? liveSf(server, newest.account_id) : undefined, id = ids.get(s)!, bill = bills.find((b) => b.subscriptionId === id);
      const n = subscriptionName({ label: bill?.label ?? s.label, mean_amount: s.mean_amount });
      const charge = lastCharge(s), charges = hist.get(s) ?? s.recent_charges.map((c) => ({ date: dayOf(c.posted), amount: c.amount }));
      const factor = s.cadence === 'weekly' ? 52 / 12 : s.cadence === 'annual' ? 1 / 12 : s.cadence === 'quarterly' ? 1 / 3 : 1;
      const monthly = cents(charge * s.charges_per_cycle * factor), desc = newest?.description ?? '';
      const pc = s.status === 'active' && n.subscription ? findPriceChange(charges) : null;
      // still charging although the API says it stopped: any charge from this merchant in the last 45 days, with no active line or bill of its own
      const late = s.status === 'active' ? null : server.tx.find((t) => t.amount < 0 && t.payee === newest?.payee && daysBetween(dayOf(t.posted), server.today) < 45 && !server.isDuplicateTx(t.id));
      const irregular = !!late && !act.some((a) => a.label.toLowerCase() === s.label.toLowerCase()) && bills.some((b) => b.label.toLowerCase() === s.label.toLowerCase());
      const cars = carsIn(server, s.note);
      return {
        id, name: n.name, detail: n.detail, inferred: n.inferred, label: s.label, merchantKey: shops.has(n.merchantKey) || !newest ? n.merchantKey : movement(server).rowOfTx(newest.id)?.merchantKey ?? n.merchantKey, apiKey: s.merchant_key, noteKey: s.note_key || null, note: s.note, vehicle: cars.length ? cars.join(', ') : null,
        account: acctId == null ? bill?.account ?? null : account(server, `sf:${acctId}`), via: /^PAYPAL|^PP\*/i.test(desc) ? 'PayPal' : /^GOOGLE \*(?!FI\b|Google|GSUITE|WORKSPACE|YouTube)/i.test(desc) ? 'Google Play' : '', category: newest?.category ?? null, txIds: s.sample_transaction_ids,
        charge: irregular && late ? -late.amount : charge, perCycle: s.charges_per_cycle, monthly: irregular && late ? -late.amount : monthly, annual: cents((irregular && late ? -late.amount : monthly) * 12), apiMonthly: s.monthly_equivalent, cadence: s.cadence, confidence: s.confidence_band, firstDate: charges[0]?.date ?? s.first_charge_date, lastDate: irregular && late ? dayOf(late.posted) : s.last_charge_date,
        nextDate: s.status === 'active' || irregular ? bill?.next.date ?? bills.find((b) => b.label.toLowerCase() === s.label.toLowerCase())?.next.date ?? s.next_expected_date ?? null : null, billId: bill?.id ?? null, charges,
        priceChange: pc && pc.date >= yearAgo ? pc : null, doubtful: !n.subscription, possibleDuplicate: s.charges_per_cycle > 1 && s.recent_charges.length > 1 && s.recent_charges.at(-1)!.amount === s.recent_charges.at(-2)!.amount ? 'equal charges' : null,
        status: s.status === 'active' ? 'active' : irregular ? 'irregular' : act.some((a) => a.label.toLowerCase() === s.label.toLowerCase()) || bills.some((b) => b.name === n.name) ? 'merged' : 'stopped',
      };
    };
    const active = act.map(item);
    for (const a of active) if (!a.possibleDuplicate && active.some((b) => b !== a && b.label === a.label && b.account?.key === a.account?.key)) a.possibleDuplicate = 'same merchant';
    active.sort((a, b) => b.monthly - a.monthly || a.name.localeCompare(b.name));
    const other = all.filter((s) => s.status !== 'active').map(item).sort((a, b) => b.lastDate.localeCompare(a.lastDate));
    const monthly = cents(sum(active, (a) => a.monthly));
    return { active, other, count: active.length, monthly, annual: cents(monthly * 12), monthlySure: cents(sum(active.filter((a) => !a.doubtful), (a) => a.monthly)), apiMonthly: cents(sum(active, (a) => a.apiMonthly)), priceChanges: active.filter((a) => a.priceChange).map((a) => ({ item: a, change: a.priceChange! })).sort((a, b) => b.change.date.localeCompare(a.change.date) || Math.abs(b.change.delta) - Math.abs(a.change.delta)) };
  });
}

// ------------------------------------------------------------------ cards

export interface CardOwed {
  key: AccountKey; label: string; owed: number; asOf: string; ageDays: number; stale: boolean;
  /** Counted in "owed now". A stale balance, or one whose payment is already a bill, is not. */
  counted: boolean;
  lastPaid: { date: string; amount: number; from: AheadAccount | null } | null;
  how: 'autopay' | 'by hand' | 'unknown';
  /** Autopays only: the next usual day. The API has no due date, statement balance or minimum for any card. */
  usualNext: string | null;
  /** Bill that pays this card, when there is one. */
  billId: string | null;
}
const CARD_STALE_DAYS = 3;
/** Card balances with how each was last paid. Never a due date: the API has none. */
export function cardsOwed(server: FinanceServer): CardOwed[] {
  if (isEmpty(server)) return [];
  return memo(server, 'cards', () => {
    const bills = billList(server);
    return sfOf(server).filter((a) => a.kind === 'credit_card').map((a): CardOwed => {
      const key = `sf:${a.id}`, asOf = balanceDay(server, a.balance_date), ageDays = daysBetween(asOf, server.today), stale = ageDays > CARD_STALE_DAYS;
      const pays: { date: string; cardDate: string; amount: number; from: AheadAccount | null; auto: boolean; hand: boolean }[] = [];
      for (const r of server.ledger) {
        if (r.source === 'simplefin' && liveSf(server, r.account_id) === a.id && r.amount > 0 && r.flow === 'transfer' && !r.reason.startsWith('duplicate_of')) {
          const other = r.pair_id ? server.ledger.find((x) => x.pair_id === r.pair_id && x.key !== r.key) : undefined;
          pays.push({ date: other?.date ?? r.date, cardDate: r.date, amount: r.amount, from: other ? account(server, ledgerAccountKey(other)) : null, auto: /AUTOMATIC|AUTOPAY/i.test(r.description), hand: /ONLINE PAYMENT|- Web/i.test(r.description) });
        }
      }
      const issuer = /store card/i.test(a.name) ? 'amazon' : /lowe/i.test(a.name) ? 'lowes' : null;
      if (issuer) for (const r of server.ledger) if (r.source !== 'simplefin' && r.amount < 0 && r.reason === `cc_payment_untracked:${issuer}` && r.date > asOf) pays.push({ date: r.date, cardDate: r.date, amount: -r.amount, from: account(server, ledgerAccountKey(r)), auto: true, hand: false });
      pays.sort((x, y) => y.date.localeCompare(x.date));
      const last = pays[0], how = !last ? 'unknown' : last.auto ? 'autopay' : last.hand ? 'by hand' : 'unknown';
      const bill = issuer === 'amazon' ? bills.find((b) => b.cardPayment && /AMZ/i.test(b.label)) : undefined;
      let usualNext: string | null = null;
      const autos = pays.filter((p) => p.auto).slice(0, 4);
      if (how === 'autopay' && !bill && !stale && a.balance < 0 && autos.length >= 2) {
        const day = Math.round(med(autos.map((p) => +p.cardDate.slice(8))));
        let m = monthStart(server.today); const at = (ms: string) => onOrAfterBankDay(addDays(addDays(ms, Math.min(day, +monthEnd(ms).slice(8)) - 1), 1));
        if (at(m) <= server.today || last!.date >= m) m = addMonths(m, 1);
        usualNext = at(m);
      }
      return { key, label: account(server, key)!.label, owed: cents(Math.max(0, -a.balance)), asOf, ageDays, stale, counted: !stale && !bill, lastPaid: last ? { date: last.date, amount: last.amount, from: last.from } : null, how, usualNext, billId: bill?.id ?? null };
    }).sort((x, y) => y.owed - x.owed);
  });
}

// ------------------------------------------------------------------ paydays, interest, dividends

type PayRow = { key: string; date: string; amount: number; account: AccountKey };
interface PastPay { date: string; main: number; mainKey: AccountKey; /** Into a brokerage, which posts early. */ early: boolean; employer: string; rows: PayRow[]; bank: PayRow | null; retirement: PayRow | null }
/** Paychecks already posted, newest first: the ones spending(server).paychecks() merged, so both screens count the same paydays. */
function pastPays(server: FinanceServer): PastPay[] {
  return memo(server, 'pays', () => movement(server).paychecks('all').map((p) => {
    const main = p.parts[0]!, retirement = p.parts.find((r) => incomeKind(r) === 'retirement') ?? null;
    return { date: p.date, main: main.amount, mainKey: main.account, early: main.source === 'brokerage', employer: p.employer, rows: [main, ...p.parts.slice(1).sort((a, b) => a.date.localeCompare(b.date))], bank: p.parts.slice(1).find((r) => r.source === 'simplefin') ?? null, retirement };
  }).sort((a, b) => b.date.localeCompare(a.date)));
}
/** A brokerage posts pay early: a Monday payday shows the Friday before. */
export const postedEarly = (payDate: string): string => (toDate(payDate).getUTCDay() === 1 ? onOrBeforeBankDay(addDays(payDate, -1)) : payDate);
/** When pay comes: every so many days from a day, or on certain days of a month (31: its last day). */
export type PayRhythm = { every: 7 | 14; from: string } | { days: number[] };
/** Read off the latest paychecks, newest first. They move back off weekends and holidays, so the latest day seen is the closest to the one meant. Null when there is no rhythm. */
export function payRhythm(dates: readonly string[]): PayRhythm | null {
  const ds = dates.slice(0, 12), gap = med(ds.slice(1).map((d, i) => daysBetween(d, ds[i]!)));
  if (ds.length < 4 || gap < 6) return null;
  if (gap <= 14) { const dow = (d: string) => toDate(d).getUTCDay(), usual = med(ds.map(dow)); return { every: gap <= 8 ? 7 : 14, from: ds.find((d) => dow(d) === usual) ?? ds[0]! }; }
  if (gap > 35) return null;
  const meant = (xs: string[]): number => { const n = xs.map((d) => +d.slice(8)), hi = Math.max(...n), lo = Math.min(...n); return hi >= 28 ? (lo <= 2 ? 1 : 31) : hi; };
  const mid = (d: string) => +d.slice(8) >= 8 && +d.slice(8) <= 22;
  return { days: (gap <= 17 ? [ds.filter(mid), ds.filter((d) => !mid(d))] : [ds]).filter((xs) => xs.length).map(meant).sort((a, b) => a - b) };
}
/** Paydays from a day through another, moved back off weekends and holidays. */
export function payDays(r: PayRhythm, from: string, through: string): string[] {
  const out: string[] = [];
  if ('every' in r) { let d = r.from; while (d < from) d = addDays(d, r.every); for (; d <= addDays(through, 5); d = addDays(d, r.every)) out.push(onOrBeforeBankDay(d)); }
  else for (let m = monthStart(from); m <= addDays(through, 5); m = addMonths(m, 1)) for (const n of r.days) out.push(onOrBeforeBankDay(addDays(m, Math.min(n, +monthEnd(m).slice(8)) - 1)));
  return out.filter((d) => d >= from && d <= addDays(through, 5));
}

/** Less than this is no remainder: a paycheck that is all in but for rounding is in. */
const NOISE = 1;
/** Days pay may be early: a payday this soon after the last paycheck is that paycheck. */
const EARLY_PAY = 4;
/** Paychecks of a year that make the year's own rhythm. */
const OWN_YEAR = 4;
export interface Payday { /** Day most of it lands. */ date: string; payDate: string; legs: AheadLeg[]; /** Cash, 401(k) aside. */ cash: number; retirement: number; total: number; basis: string; awaiting: boolean }
/** Paydays from today to `through`, estimated from the rhythm of past ones. The first may be the unposted rest of the last one. */
export function paydays(server: FinanceServer, through: string = addDays(server.today, BILL_HORIZON_DAYS)): Payday[] {
  if (isEmpty(server)) return [];
  const all = pastPays(server), past = all.filter((p) => p.employer === all[0]?.employer); if (past.length < 4) return [];
  const last6 = past.slice(0, 6), bankRow = past.find((p) => p.bank)?.bank, retRow = past.find((p) => p.retirement)?.retirement;
  const bankKey = bankRow ? liveKey(server, bankRow.account) : null, retKey = retRow?.account ?? null;
  const usual = cents(med(last6.map((p) => p.main)));
  const out: Payday[] = [];
  // a part that came under another name or a little other amount is in, too: it was only not read as pay
  const landed = (key: AccountKey, amount: number, payDate: string): boolean => amount < NOISE || server.ledger.some((r) => r.amount > 0 && Math.abs(daysBetween(payDate, r.date)) <= 6 && Math.abs(r.amount - amount) <= Math.max(NOISE, amount * 0.05) && liveKey(server, ledgerAccountKey(r)) === key);
  const make = (payDate: string, date: string, rest: boolean): Payday => {
    // Pay is smaller early in a year (Social Security stops mid-year), so until four paychecks of the payday's own year are in, it looks at the same month last year.
    const lastYear = past.filter((p) => p.date.slice(0, 7) === `${+payDate.slice(0, 4) - 1}${payDate.slice(4, 7)}`);
    const useLY = last6.filter((p) => p.date.slice(0, 4) === payDate.slice(0, 4)).length < OWN_YEAR && lastYear.length > 0;
    const main = useLY ? cents(med(lastYear.map((p) => p.main))) : usual;
    const legs: AheadLeg[] = [];
    if (!rest) legs.push({ label: account(server, last6[0]!.mainKey)!.label, amount: main, date, account: account(server, last6[0]!.mainKey)!, spendable: true, awaiting: false });
    if (bankKey && bankRow && !(rest && (past[0]!.bank || landed(bankKey, bankRow.amount, payDate)))) legs.push({ label: 'Checking', amount: bankRow.amount, date: payDate, account: account(server, bankKey)!, spendable: true, awaiting: rest });
    if (retKey && retRow && !(rest && (past[0]!.retirement || landed(retKey, retRow.amount, payDate)))) legs.push({ label: '401(k)', amount: retRow.amount, date: payDate, account: account(server, retKey)!, spendable: false, awaiting: rest });
    const cash = cents(sum(legs.filter((l) => l.spendable), (l) => l.amount)), retirement = cents(sum(legs.filter((l) => !l.spendable), (l) => l.amount));
    return { date: rest ? payDate : date, payDate, legs, cash, retirement, total: cents(cash + retirement), basis: rest ? 'Rest of the last payday, not in the feeds yet' : useLY ? `Same month last year, ${lastYear.length} paychecks` : 'Median of the last 6 paychecks', awaiting: rest };
  };
  // the latest payday's slower legs
  const lastPay = past[0]!, rhythm = payRhythm(past.map((p) => p.date));
  if ((!lastPay.bank || !lastPay.retirement) && daysBetween(lastPay.date, server.today) <= 10) {
    const payDate = rhythm && lastPay.early ? payDays(rhythm, lastPay.date, addDays(lastPay.date, 5)).find((d) => postedEarly(d) === lastPay.date) ?? lastPay.date : lastPay.date;
    const p = make(payDate, lastPay.date, true); if (p.total >= NOISE) out.push(p);
  }
  if (rhythm) for (const payDate of payDays(rhythm, server.today, through)) { const date = lastPay.early ? postedEarly(payDate) : payDate; if (daysBetween(lastPay.date, date) > EARLY_PAY && date <= through) out.push(make(payDate, date, false)); }
  return out;
}

/** Day-by-day balance of a money market position, rolled back from today's units through its trades. */
function dailyUnits(server: FinanceServer, accountId: number, symbol: string, start: string, end: string): number[] {
  const now = accountsOf(server).find((a) => a.id === accountId)?.positions.find((p) => p.symbol === symbol)?.units ?? 0;
  const moves = new Map<string, number>(); let after = 0;
  for (const a of server.activities) if (a.account_id === accountId && a.symbol === symbol) { if (a.trade_date > end) after += a.units ?? 0; else moves.set(a.trade_date, (moves.get(a.trade_date) ?? 0) + (a.units ?? 0)); }
  const out: number[] = []; let b = now - after;
  for (let d = end; d >= start; d = addDays(d, -1)) { out.unshift(b); b -= moves.get(d) ?? 0; }
  return out;
}

export interface IdleCashAlternative { symbol: string; name: string; yieldPct: number; category: string; minInvestment: number | null; /** Against today's fund, per year; can be negative. */ deltaPerYear: number; perYear: number; atFidelity: boolean; /** The API's pick (it only looks at Fidelity government funds). */ bestAtFidelity: boolean; asOf: string; /** A fixed benchmark, not a product; show its date. */ dated: boolean }
export interface IdleCash {
  total: number; byAccount: { account: AheadAccount; amount: number; perYear: number }[]; symbol: string; name: string; yieldPct: number; yieldAsOf: string;
  perDay: number; perMonth: number; perYear: number;
  /** Highest yield first. */
  alternatives: IdleCashAlternative[];
  /** What the API calls the gap to the best Fidelity fund. */
  bestAtFidelity: IdleCashAlternative | null;
  /** Checking money, which earns nothing here. */
  checking: number;
  /** The API's 10% equity comparison: an assumption. Keep behind a tap. */
  equityAt: { pct: number; perYear: number; delta: number };
  /** Interest for a month that has not posted yet, and the month now running. */
  thisMonth: number;
}
/** Cash in the money market fund and what it earns. Yields from /cash-drag; never /income-forecast (it extrapolates old balances). */
export function idleCash(server: FinanceServer): IdleCash | null {
  if (isEmpty(server)) return null;
  return memo(server, 'cash', () => {
    const d = raw<T.CashDrag>(server, K.cashDrag), h = d?.holdings[0];
    if (!d || !h) return null;
    const y = h.yield_pct ?? 0;
    const byAccount = accountsOf(server).map((a) => ({ a, v: sum(a.positions.filter((p) => p.symbol === h.symbol), (p) => p.units * p.price) })).filter((x) => x.v > 0).map(({ a, v }) => ({ account: account(server, `fid:${a.id}`)!, amount: cents(v), perYear: cents((v * y) / 100) })).sort((p, q) => q.amount - p.amount);
    const total = cents(sum(byAccount, (b) => b.amount)), perYear = cents((total * y) / 100);
    const alternatives = d.alternatives.map((a): IdleCashAlternative => ({ symbol: a.symbol, name: a.symbol === 'HYSA_BENCHMARK' ? 'High-yield savings, typical' : a.name, yieldPct: a.yield_pct ?? 0, category: a.category, minInvestment: a.min_investment ?? null, deltaPerYear: cents((total * ((a.yield_pct ?? 0) - y)) / 100), perYear: cents(perYear + cents((total * ((a.yield_pct ?? 0) - y)) / 100)), atFidelity: /^F(DR|ZF|ZD)XX$|^SPRXX$/.test(a.symbol), bestAtFidelity: a.symbol === d.best_alternative_symbol, asOf: a.yield_as_of ?? '', dated: a.yield_source === 'static' })).sort((p, q) => q.yieldPct - p.yieldPct);
    const eq = (total * d.equity_baseline_pct) / 100, dim = +monthEnd(server.today).slice(8);
    return { total, byAccount, symbol: h.symbol, name: h.description ?? h.symbol, yieldPct: y, yieldAsOf: h.yield_as_of ?? '', perDay: cents(perYear / 365), perMonth: cents(perYear / 12), perYear, alternatives, bestAtFidelity: alternatives.find((a) => a.bestAtFidelity) ?? null, checking: cents(sum(sfOf(server).filter((a) => a.kind === 'bank'), (a) => a.balance)), equityAt: { pct: d.equity_baseline_pct, perYear: cents(eq), delta: cents(eq - (total * y) / 100) }, thisMonth: cents((total * y * dim) / 36500) };
  });
}

/** Interest a money market position earned in a month, from its daily balance and today's yield (≈). */
export function moneyMarketInterest(server: FinanceServer, accountId: number, month: string): number {
  const c = idleCash(server); if (!c) return 0;
  const start = month + '-01', end = monthEnd(start);
  const until = end < server.today ? end : server.today > start ? server.today : start;
  const units = dailyUnits(server, accountId, c.symbol, start, until);
  const lastUnits = units.at(-1) ?? 0;
  return cents(((sum(units, (u) => u) + lastUnits * Math.max(0, daysBetween(until, end))) * c.yieldPct) / 36500);
}

/** Cash paid per share on each of the last four pay dates, from the ledger's own dividends (the better-covered account wins: late purchases dilute the other). */
export function dividendPerShare(server: FinanceServer, symbol: string): { date: string; perShare: number }[] {
  return memo(server, 'dps:' + symbol, () => {
    const dates = new Map<string, number>();
    for (const a of accountsOf(server)) {
      if (!a.positions.some((p) => canonicalSymbol(p.symbol) === symbol)) continue;
      const acts = server.activities.filter((x) => x.account_id === a.id && canonicalSymbol(x.symbol ?? '') === symbol);
      const units = sum(a.positions.filter((p) => canonicalSymbol(p.symbol) === symbol), (p) => p.units);
      const pay = new Map<string, number>(); for (const x of acts) if (x.type === 'DIVIDEND') pay.set(x.trade_date, (pay.get(x.trade_date) ?? 0) + (x.amount ?? 0));
      for (const [date, amt] of pay) { const before = units - sum(acts.filter((x) => x.trade_date >= date), (x) => x.units ?? 0); if (before > 0) dates.set(date, Math.max(dates.get(date) ?? 0, amt / before)); }
    }
    return [...dates].map(([date, perShare]) => ({ date, perShare })).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 4).reverse();
  });
}

// ------------------------------------------------------------------ the stream

export interface AheadOptions {
  /** Last day for bills, paydays, interest and dividends. Default, and at most: 90 days out, as far as the API predicts bills. */
  through?: string;
  /** Last year's once-a-year payments, as ghosts. Default true. Never in totals. */
  yearly?: boolean;
}

const moneyHorizon = (server: FinanceServer, through?: string): string => { const max = addDays(server.today, BILL_HORIZON_DAYS); return through && through < max ? through : max; };
/** Everything coming, soonest first: one event per thing, up to `through`. */
export function aheadEvents(server: FinanceServer, o: AheadOptions = {}): AheadEvent[] {
  if (isEmpty(server)) return [];
  const through = moneyHorizon(server, o.through);
  return [...moneyEvents(server, through, o.yearly ?? true)];
}
/** The stream itself. Cached: copy before changing. */
function moneyEvents(server: FinanceServer, through: string, yearly: boolean): AheadEvent[] {
  return memo(server, `money:${through}:${yearly}`, () => {
    const out: AheadEvent[] = [];
    for (const b of billList(server)) {
      if (b.minor) continue;
      for (const x of b.occurrences) {
        if (x.date > through) continue;
        out.push(ev({
          id: `bill:${b.id}:${x.predictedDate}`, date: x.date, title: b.name, detail: b.detail, amount: -x.amount, certainty: b.steady ? 'scheduled' : 'estimated', kind: b.cardPayment ? 'card-payment' : b.subscriptionId ? 'subscription' : 'bill', account: b.account, source: b.subscriptionId ? '/upcoming-bills, /simplefin/subscriptions' : '/upcoming-bills',
          why: `${b.observations} charges seen, last ${usd(b.lastAmount)} on ${fmtDate(b.lastDate)}${x.date !== x.predictedDate ? `; ${fmtDate(x.predictedDate)} is not a bank day` : ''}${x.state === 'awaiting' ? '; not in the feed yet' : ''}`,
          cash: !b.onCard, awaiting: x.state === 'awaiting', inferred: b.inferred, range: b.range, ref: { bill: b.id, subscription: b.subscriptionId ?? undefined, merchant: b.merchantKey },
        }));
      }
    }
    for (const c of cardsOwed(server)) if (c.counted && c.usualNext && c.owed > 0 && c.usualNext <= through)
      out.push(ev({ id: `card:${c.key}:${c.usualNext}`, date: c.usualNext, title: c.label, detail: 'card payment', amount: -c.owed, certainty: 'estimated', kind: 'card-payment', account: c.lastPaid?.from ?? null, source: '/simplefin/accounts, /cashflow/ledger', why: `Owed now ${usd(c.owed)}; autopay last took ${usd(c.lastPaid!.amount)} on ${fmtDate(c.lastPaid!.date)}. No due date in the data`, cash: true, ref: { card: c.key } }));
    for (const p of paydays(server, through)) {
      // the pay itself is in and only the plan's part is out: that is no paycheck, and no cash
      const plan = p.awaiting && p.cash < NOISE;
      out.push(ev({ id: `pay:${p.payDate}${p.awaiting ? ':rest' : ''}`, date: p.date, title: plan ? '401(k) contribution' : 'Paycheck', detail: p.awaiting && !plan ? 'rest' : '', amount: plan ? p.retirement : p.cash, certainty: 'estimated', kind: 'payday', account: p.legs.find((l) => l.spendable)?.account ?? p.legs[0]?.account ?? null, source: '/cashflow/ledger', why: p.basis, cash: !plan, awaiting: p.awaiting, legs: p.legs }));
    }
    out.push(...interestEvents(server, through), ...dividendEvents(server, through));
    if (yearly) out.push(...yearlyEvents(server));
    return sortEvents(distinct(out));
  });
}
const sortEvents = (xs: AheadEvent[]): AheadEvent[] => xs.sort((a, b) => a.date.localeCompare(b.date) || Math.abs(b.amount ?? 0) - Math.abs(a.amount ?? 0) || a.id.localeCompare(b.id));

function interestEvents(server: FinanceServer, through: string): AheadEvent[] {
  const c = idleCash(server); if (!c) return [];
  const out: AheadEvent[] = [];
  for (const { account: acct } of c.byAccount) {
    const id = +acct.key.slice(4);
    const last = server.ledger.find((r) => r.source !== 'simplefin' && r.account_id === id && r.flow === 'investment_income' && (r.description.includes(c.symbol) || /INTEREST EARNED|MONEY MARKET/i.test(r.description)))?.date ?? '';
    // paid on the first days of a month, it is the month before's
    const posted = last && +last.slice(8) <= 3 ? addDays(last.slice(0, 8) + '01', -1) : last;
    for (let m = addMonths(monthStart(server.today), -1); ; m = addMonths(m, 1)) {
      const date = onOrBeforeBankDay(monthEnd(m)); if (date > through) break;
      if (posted.slice(0, 7) >= m.slice(0, 7)) continue;
      const amount = moneyMarketInterest(server, id, m.slice(0, 7)); if (amount < 1) continue;
      const past = date < server.today; if (past && !posted) continue; // one that has never paid is not waited for
      out.push(ev({ id: `interest:${acct.key}:${m.slice(0, 7)}`, date, title: 'Interest', detail: c.symbol, amount, certainty: 'estimated', kind: 'interest', account: acct, source: '/cash-drag, /activities', why: past ? `Daily balance at ${c.yieldPct}%; not in the feed yet` : `Today's balance at ${c.yieldPct}% for ${monthEnd(m).slice(8)} days`, cash: acct.kind === 'cash', awaiting: past }));
    }
  }
  return out;
}
function dividendEvents(server: FinanceServer, through: string): AheadEvent[] {
  const out: AheadEvent[] = [];
  const c = idleCash(server);
  for (const a of accountsOf(server)) for (const p of a.positions) {
    const sym = canonicalSymbol(p.symbol); if (sym === c?.symbol || p.cash_equivalent) continue;
    const dps = dividendPerShare(server, sym).filter((d) => daysBetween(d.date, server.today) <= 370);
    if (dps.length < 4) continue; // quarterly payers only: an annual one says nothing inside the horizon
    const perShare = sum(dps, (d) => d.perShare) / dps.length, amount = cents(p.units * perShare);
    const reinvested = server.activities.some((x) => x.account_id === a.id && x.symbol === p.symbol && x.type === 'REI');
    for (const d of dps) {
      const date = onOrBeforeBankDay(addMonths(d.date, 12)); if (date <= server.today || date > through || dps.some((x) => x !== d && Math.abs(daysBetween(x.date, date)) <= 20)) continue;
      const acct = account(server, `fid:${a.id}`)!;
      out.push(ev({ id: `div:${sym}:${a.id}:${date}`, date, title: `${symbolName(sym).short} dividend`, detail: reinvested ? 'reinvested' : '', amount, certainty: 'estimated', kind: 'dividend', account: acct, source: '/activities, /accounts', why: `${p.units.toFixed(1)} shares × ${perShare.toFixed(4)}, the last four payments' average; last year's date`, cash: !reinvested && acct.kind === 'cash' }));
    }
  }
  return out;
}
/** Charges that come about once a year: a tax, an insurance or a membership, seen once or twice in twelve months. */
const YEARLY = /\bIRS\b|USATAXPYMT|insurance|\bINS\b|annual|yearly|membership|prime\*/i, YEARLY_LEAF = new Set(['insurance', 'taxes', 'subscriptions']), YEARLY_MIN = 100, YEARLY_MAX_ROWS = 6;
/** Once-a-year payments no one predicts: last year's date and amount. Ghosts, never counted. */
function yearlyEvents(server: FinanceServer): AheadEvent[] {
  const from = addMonths(server.today, -12), sp = movement(server), bills = new Set(billList(server).map((b) => b.merchantKey)), by = new Map<string, T.LedgerRow[]>(), out: { r: T.LedgerRow; title: string }[] = [];
  for (const r of server.ledger) {
    if (r.date <= from || r.amount > -YEARLY_MIN || r.flow !== 'spending' || r.reason.startsWith('cc_payment')) continue;
    const x = sp.row(r.key); if (!x || x.prefeed || x.duplicate || bills.has(x.merchantKey) || !(YEARLY_LEAF.has(x.node) || YEARLY.test(r.description))) continue;
    by.set(x.merchantKey, [...(by.get(x.merchantKey) ?? []), r]);
  }
  for (const rows of by.values()) {
    const seen = server.ledger.filter((r) => r.date > from && r.amount < 0 && r.flow === 'spending' && sp.row(r.key)?.merchantKey === sp.row(rows[0]!.key)!.merchantKey).length;
    if (seen > 3) continue;
    const r = [...rows].sort((a, b) => a.amount - b.amount)[0]!; out.push({ r, title: sp.row(r.key)!.merchant });
  }
  return out.sort((a, b) => a.r.amount - b.r.amount).slice(0, YEARLY_MAX_ROWS).map(({ r, title }) => {
    const acct = account(server, liveKey(server, ledgerAccountKey(r))), next = addMonths(r.date, 12), date = acct?.kind === 'card' ? next : onOrAfterBankDay(next);
    return ev({ id: `yearly:${r.key}`, date, title, detail: 'last year', amount: r.amount, certainty: 'estimated', kind: 'yearly', account: acct, source: '/cashflow/ledger', why: `Paid ${usd(r.amount)} on ${fmtDate(r.date, 'mdy')}. Nothing schedules it`, cash: acct?.kind === 'cash', ref: { ledger: r.key } });
  });
}

export interface AheadWeek { /** Monday. */ start: string; end: string; label: string; events: AheadEvent[]; /** Cash out and in (positive), ghosts left out. */ out: number; in: number; /** Lands on cards. */ onCards: number; net: number }
/** Events grouped by Monday-to-Sunday week, inside a week largest first when `bySize`. Weeks with nothing are left out. */
export function aheadWeeks(events: readonly AheadEvent[], today: string, bySize = false): AheadWeek[] {
  const monday = (d: string) => addDays(d, -((toDate(d).getUTCDay() + 6) % 7));
  const m = new Map<string, AheadEvent[]>();
  for (const e of events) { const k = monday(e.date), g = m.get(k); if (g) g.push(e); else m.set(k, [e]); }
  const now = monday(today);
  return [...m].sort((a, b) => a[0].localeCompare(b[0])).map(([start, es]) => {
    const real = es.filter((e) => e.kind !== 'yearly'), cash = real.filter((e) => e.cash && e.amount != null);
    const out = cents(-sum(cash.filter((e) => e.amount! < 0), (e) => e.amount!)), inn = cents(sum(cash.filter((e) => e.amount! > 0), (e) => e.amount!));
    return { start, end: addDays(start, 6), label: start === now ? 'This week' : start === addDays(now, 7) ? 'Next week' : start === addDays(now, -7) ? 'Last week' : fmtDate(start), events: bySize ? [...es].sort((a, b) => Math.abs(b.amount ?? 0) - Math.abs(a.amount ?? 0)) : es, out, in: inn, onCards: cents(-sum(real.filter((e) => !e.cash && e.account?.kind === 'card' && (e.amount ?? 0) < 0), (e) => e.amount!)), net: cents(inn - out) };
  });
}

// ------------------------------------------------------------------ coverage

export interface CoverageAccount {
  account: AheadAccount; balance: number; /** Balance less holds, when the bank says. */ available: number | null; asOf: string;
  bills: number; billCount: number; autopays: number; expectedIn: number; end: number; lowest: { date: string; balance: number }; covered: boolean;
}
export interface Coverage {
  days: number; through: string; accounts: CoverageAccount[]; cards: CardOwed[];
  /** Fresh card balances not already in bills. */
  cardsOwed: number; /** Balances left out because the feed is old or a bill already pays them. */ cardsLeftOut: number;
  bills: { fromCash: number; onCards: number; /** Shown by the API's total_predicted. */ api: number; minor: number; /** Due days ago from cash, its feed not caught up: it still leaves. */ awaiting: number };
  /** Bills from cash, those not in yet, and cards owed, each once. */
  leaving: number;
  /** Cards paid by hand from checking against what checking holds. */
  checking: { account: AheadAccount; balance: number; cards: CardOwed[]; owed: number; /** owed − balance, when positive. */ shortfall: number; /** Also paying its own bills in the window. */ shortfallAfterBills: number; lastTopUps: { date: string; amount: number }[] } | null;
}
/** Whether each paying account covers what is coming in the next `days` (inclusive). */
export function coverage(server: FinanceServer, o: { days?: number } = {}): Coverage {
  const days = o.days ?? 30, through = addDays(server.today, days);
  const cards = cardsOwed(server), list = billList(server);
  const occ = list.flatMap((b) => b.occurrences.filter((x) => x.predictedDate <= through).map((x) => ({ b, x })));
  const live = occ.filter(({ b, x }) => !b.minor && x.state !== 'awaiting');
  const fromCash = cents(sum(live.filter(({ b }) => !b.onCard), ({ x }) => x.amount)), onCards = cents(sum(live.filter(({ b }) => b.onCard), ({ x }) => x.amount));
  const awaiting = cents(sum(occ.filter(({ b, x }) => !b.minor && !b.onCard && x.state === 'awaiting'), ({ x }) => x.amount));
  const owed = cents(sum(cards.filter((c) => c.counted), (c) => c.owed));
  const events = isEmpty(server) ? [] : moneyEvents(server, moneyHorizon(server, through), false);
  const accts: CoverageAccount[] = [];
  const add = (key: AccountKey, balance: number, available: number | null, asOf: string) => {
    const acct = account(server, key)!;
    const mine = live.filter(({ b }) => !b.onCard && b.account?.key === key);
    const flows: { date: string; amount: number }[] = mine.map(({ x }) => ({ date: x.date, amount: -x.amount }));
    const autop = events.filter((e) => e.kind === 'card-payment' && !e.ref.bill && e.account?.key === key);
    for (const e of autop) flows.push({ date: e.date, amount: e.amount! });
    let inn = 0;
    for (const p of paydays(server, through)) for (const l of p.legs) if (l.account.key === key && l.spendable && l.date <= through) { flows.push({ date: l.date < server.today ? server.today : l.date, amount: l.amount }); inn += l.amount; }
    // Bills before money on the same day.
    flows.sort((a, b) => a.date.localeCompare(b.date) || a.amount - b.amount);
    let bal = balance, lowest = { date: server.today, balance };
    for (const f of flows) { bal = cents(bal + f.amount); if (bal < lowest.balance) lowest = { date: f.date, balance: bal }; }
    accts.push({ account: acct, balance, available, asOf, bills: cents(sum(mine, ({ x }) => x.amount)), billCount: mine.length, autopays: cents(-sum(autop, (e) => e.amount!)), expectedIn: cents(inn), end: bal, lowest, covered: lowest.balance >= 0 });
  };
  if (!isEmpty(server)) {
    const b = mainBrokerage(server);
    if (b) add(`fid:${b.id}`, cents(sum(b.positions.filter((p) => p.cash_equivalent), (p) => p.units * p.price)), null, feedThrough(server, `fid:${b.id}`) ?? server.today);
    for (const a of sfOf(server)) if (a.kind === 'bank') add(`sf:${a.id}`, a.balance, a.available_balance ?? null, balanceDay(server, a.balance_date));
  }
  const bank = unarchivedBank(server), hand = cards.filter((c) => c.counted && c.how === 'by hand' && bank && c.lastPaid?.from?.key === `sf:${bank.id}`);
  const handOwed = cents(sum(hand, (c) => c.owed)), bankCov = bank ? accts.find((a) => a.account.key === `sf:${bank.id}`) : undefined;
  return {
    days, through, accounts: accts, cards, cardsOwed: owed, cardsLeftOut: cents(sum(cards.filter((c) => !c.counted), (c) => c.owed)),
    bills: { fromCash, onCards, api: cents(sum(occ, ({ x }) => x.amount)), minor: cents(sum(occ.filter(({ b }) => b.minor), ({ x }) => x.amount)), awaiting },
    leaving: cents(fromCash + awaiting + owed),
    checking: bank && bankCov && !isEmpty(server) ? { account: bankCov.account, balance: bank.balance, cards: hand, owed: handOwed, shortfall: cents(Math.max(0, handOwed - bank.balance)), shortfallAfterBills: cents(Math.max(0, handOwed + bankCov.bills - bank.balance)), lastTopUps: server.ledger.filter((r) => r.reason === 'from_own_brokerage' && r.amount > 0 && ledgerAccountKey(r) === `sf:${bank.id}`).slice(0, 3).map((r) => ({ date: r.date, amount: r.amount })) } : null,
  };
}

// ------------------------------------------------------------------ runway

export { liquidAssets, type LiquidAssets } from './liquid';

/** Spending per whole calendar month, oldest first, ending last month. From the ledger, so rules and edits count. */
export function monthlySpending(server: FinanceServer, months: number): { month: string; total: number }[] {
  const all = memo(server, 'mspend', () => { const m = new Map<string, number>(); if (!isEmpty(server)) for (const r of server.ledger) if (r.flow === 'spending') { const k = r.date.slice(0, 7); m.set(k, (m.get(k) ?? 0) - r.net_amount); } return m; });
  return Array.from({ length: months }, (_, i) => { const month = addMonths(monthStart(server.today), i - months).slice(0, 7); return { month, total: cents(all.get(month) ?? 0) }; });
}

export interface RunwayOptions {
  /** Whole months averaged for spending; 6 is the house basis. Always print it beside the answer. */
  lookback?: number;
  /** Dollars a month instead of the average. */
  spend?: number | null;
  /** Share of interest lost to tax, 0..1. 0 by default. */
  interestTax?: number;
  /** Money market yield, percent. Defaults to today's. */
  yieldPct?: number;
}
export interface Runway {
  lookback: number; /** Average for the lookback, and the spending actually used. */ average: number; spend: number; overridden: boolean;
  liquid: LiquidAssets;
  /** The headline: liquid ÷ spending, one decimal, exactly the API's runway_months. Null when nothing is spent. */
  months: number | null; exact: number | null; until: string | null;
  history: { month: string; total: number }[];
  /** Counting interest on the money market balance as it is drawn down. Worked out here, not an API figure: mark it. */
  withInterest: { months: number | null; until: string | null; /** Interest covers spending: it does not run out. */ never: boolean; yieldPct: number; interestTax: number; firstMonth: number };
  /** The API's own answer for this lookback, when it has one and nothing was changed. */
  api: { months: number | null; burn: number | null } | null;
}

/**
 * Months until the money is gone, with interest. Each month's spending comes out of the money market first, then everything
 * else (`other`, which earns nothing). Interest is credited monthly on what is left in the money market after that month's
 * spending, less tax. The last month is counted in part. Infinity when interest covers spending. At 0% this is exactly
 * (cash + other) ÷ spend, and it always falls as spending rises, so it can be run backwards.
 */
export function runwayMonths(p: { cash: number; other: number; spend: number; yieldPct?: number; interestTax?: number }): number {
  if (!(p.spend > 0)) return Infinity;
  const r = ((p.yieldPct ?? 0) / 1200) * (1 - (p.interestTax ?? 0));
  let cash = p.cash, months = 0;
  if (r > 0 && (cash - p.spend) * r >= p.spend) return Infinity;
  while (cash >= p.spend && months < 12000) { cash = (cash - p.spend) * (1 + r); months++; }
  if (months >= 12000) return Infinity;
  return months + (cash + p.other) / p.spend;
}
const untilDate = (today: string, months: number): string | null => (Number.isFinite(months) && months < 1200 ? addDays(addMonths(today, Math.floor(months)), Math.floor((months % 1) * 30.44)) : null);

/** How long liquid money lasts at recent (or given) spending. */
export function runway(server: FinanceServer, o: RunwayOptions = {}): Runway {
  const lookback = Math.min(24, Math.max(1, Math.round(o.lookback ?? 6))), history = monthlySpending(server, lookback), liquid = liquidAssets(server);
  const average = cents(sum(history, (h) => h.total) / lookback), overridden = o.spend != null && o.spend >= 0, spend = overridden ? o.spend! : average;
  const exact = spend > 0 ? liquid.total / spend : null, c = idleCash(server);
  const yieldPct = o.yieldPct ?? c?.yieldPct ?? 0, interestTax = Math.min(1, Math.max(0, o.interestTax ?? 0));
  const wi = runwayMonths({ cash: liquid.brokerageCash, other: liquid.total - liquid.brokerageCash, spend, yieldPct, interestTax });
  const api = overridden ? undefined : raw<T.Burn>(server, burnKey(lookback));
  const same = api && Math.abs((api.monthly_burn ?? 0) - average) < 0.011 && Math.abs(api.liquid_assets - liquid.total) < 0.011;
  return {
    lookback, average, spend, overridden, liquid, months: exact == null ? null : same && api.runway_months != null ? api.runway_months : Math.round(exact * 10) / 10, exact, until: exact == null ? null : untilDate(server.today, exact), history,
    withInterest: { months: Number.isFinite(wi) ? Math.round(wi * 10) / 10 : null, until: untilDate(server.today, wi), never: spend > 0 && wi === Infinity, yieldPct, interestTax, firstMonth: cents((Math.max(0, liquid.brokerageCash - spend) * yieldPct * (1 - interestTax)) / 1200) },
    api: same ? { months: api.runway_months ?? null, burn: api.monthly_burn ?? null } : null,
  };
}

/** Spending per month that makes liquid money last `months`. With `interest`, inverts runwayMonths(). Null when there is no single answer. */
export function spendForRunway(server: FinanceServer, months: number, o: Omit<RunwayOptions, 'spend' | 'lookback'> & { interest?: boolean } = {}): number | null {
  const liquid = liquidAssets(server);
  if (!Number.isFinite(months) || months <= 0 || liquid.total <= 0) return null;
  if (!o.interest) return liquid.total / months;
  const yieldPct = o.yieldPct ?? idleCash(server)?.yieldPct ?? 0, cash = liquid.brokerageCash, other = liquid.total - cash;
  const f = (spend: number) => runwayMonths({ cash, other, spend, yieldPct, interestTax: o.interestTax });
  let lo = liquid.total / months, hi = lo * 2 + (cash * yieldPct) / 1200 + 1;
  if (f(hi) > months) return null;
  if (f(lo) < months) return null;
  for (let i = 0; i < 80; i++) { const mid = (lo + hi) / 2; if (f(mid) > months) lo = mid; else hi = mid; }
  const s = (lo + hi) / 2;
  return Math.abs(f(s) - months) < 0.01 ? s : null;
}

// ------------------------------------------------------------------ drift

export interface MonthlyDrift {
  lookback: number; /** Averages per month over whole months ending last month. */
  income: { pay: number; retirement: number; other: number }; spending: number; dividends: number; /** Recorded money market interest (on old balances). */ interestRecorded: number;
  /** Money market interest at today's balance and yield. */
  interestNow: number;
  /** As the ledger has it: income + dividends + interest − spending. */
  asRecorded: number;
  /** Net of everything, markets aside, with interest at today's balance in place of the recorded. */
  net: number;
  /** Same, only money that can be spent: without the 401(k) and what stays in retirement accounts. */
  netSpendable: number;
  /** Income known to be missing from the last month (feeds behind). */
  missing: number;
}
/** How much everything moves in a month with markets left out. */
export function monthlyDrift(server: FinanceServer, o: { lookback?: number } = {}): MonthlyDrift {
  const lookback = o.lookback ?? 12, start = addMonths(monthStart(server.today), -lookback), end = addDays(monthStart(server.today), -1);
  const rows = isEmpty(server) ? [] : server.ledger.filter((r) => r.date >= start && r.date <= end && r.counts_toward_net), per = (f: (r: T.LedgerRow) => boolean) => sum(rows.filter(f), (r) => r.net_amount) / lookback;
  const kinds = movement(server), kindOf = (r: T.LedgerRow) => { const x = kinds.row(r.key); return x ? incomeKind(x) : null; };
  const c = idleCash(server), mm = (r: T.LedgerRow) => r.flow === 'investment_income' && !!c && r.description.includes(c.symbol);
  const taxable = new Set(accountsOf(server).filter((a) => LIQUID_TYPES.has(a.type ?? '')).map((a) => a.id)), inTaxable = (r: T.LedgerRow) => r.source === 'simplefin' || taxable.has(r.account_id);
  const retirement = per((r) => r.reason === 'retirement_contribution'), pay = per((r) => kindOf(r) === 'pay'), income = per((r) => r.flow === 'income');
  const spending = per((r) => r.flow === 'spending' || r.flow === 'fees'), interestRecorded = per(mm), dividends = per((r) => r.flow === 'investment_income' && !mm(r));
  const interestNow = c?.perMonth ?? 0, mmTaxable = c ? sum(c.byAccount.filter((b) => b.account.kind === 'cash'), (b) => b.perYear) / 12 : 0;
  const last = monthStart(addDays(monthStart(server.today), -1));
  return {
    lookback, income: { pay: cents(pay), retirement: cents(retirement), other: cents(income - pay - retirement) }, spending: cents(spending), dividends: cents(dividends), interestRecorded: cents(interestRecorded), interestNow,
    asRecorded: cents(income + spending + dividends + interestRecorded), net: cents(income + spending + dividends + interestNow),
    netSpendable: cents(income - retirement + spending + per((r) => r.flow === 'investment_income' && !mm(r) && inTaxable(r)) + mmTaxable),
    missing: cents(sum((isEmpty(server) ? [] : moneyEvents(server, moneyHorizon(server), false)).filter((e) => e.awaiting && (e.amount ?? 0) >= 0 && e.date >= last && (e.kind === 'payday' || e.kind === 'interest')), (e) => (e.kind === 'payday' ? sum(e.legs, (l) => l.amount) : e.amount!))),
  };
}

// ------------------------------------------------------------------ projection

export interface ProjectionInputs {
  years?: number; /** Per month; negative draws down. */ monthly?: number; /** Weights by class; all to equity when left out. */ allocation?: Partial<Record<'equity' | 'bond' | 'cash', number>>;
}
export interface ProjectionView {
  inputs: Required<Omit<ProjectionInputs, 'allocation'>> & { allocation: Record<string, number> };
  start: number; startAllocation: Record<'cash' | 'equity' | 'bond' | 'other', number>;
  /** What the start value is and is not. */
  caveats: {
    label: string;
    /** Share of the start that does not grow (the 529 and what has no class), 0..1. */ flatShare: number;
    /** start − net worth now, and why: funds at an older close, checking and cards left out. */
    vsNetWorth: number; pricesAsOf: string | null; excludes: { checking: number; cards: number; property: number };
    /** The formula ignores spending. */
    ignoresSpending: true;
    /** Equal to what POST /projection returns (no drawdown). */
    matchesApi: boolean;
  };
  scenarios: { key: 'low' | 'base' | 'high'; label: string; equityReturn: number; bondReturn: number; cashYield: number; points: { year: number; value: number; contributed: number; growth: number }[]; end: number }[];
}
/** POST /projection worked out locally from current accounts (verified to the cent), so a slider needs no request. Three fixed-rate curves, not a likely range. */
export function projectionView(server: FinanceServer, i: ProjectionInputs = {}): ProjectionView | null {
  if (isEmpty(server)) return null;
  const years = Math.min(60, Math.max(1, Math.round(i.years ?? 20))), monthly = i.monthly ?? 0;
  const allocation: Record<string, number> = { ...(i.allocation ?? { equity: 1 }) } as Record<string, number>;
  const stored = raw<T.Projection>(server, K.projection); if (!stored) return null;
  const by = { cash: 0, equity: 0, bond: 0, other: 0 };
  for (const a of accountsOf(server)) for (const p of a.positions) by[(p.category as keyof typeof by) in by ? (p.category as keyof typeof by) : 'other'] += p.units * p.price;
  const startAllocation = by, start = sum(Object.values(startAllocation), (x) => x);
  const src = { starting_value: start, starting_allocation: startAllocation };
  const networth = server.networth.at(-1)?.total ?? 0;
  const scenarios = stored.scenarios.map((sc, n) => {
    const r = projectScenario(src, sc, { years, monthly_contribution: monthly, contribution_allocation: allocation });
    const points = (r.points as { year_offset: number; value: number; contributions_cumulative: number; growth_cumulative: number }[]).map((p) => ({ year: p.year_offset, value: cents(p.value), contributed: p.contributions_cumulative, growth: p.growth_cumulative }));
    return { key: (['low', 'base', 'high'] as const)[n]!, label: sc.label, equityReturn: sc.equity_return, bondReturn: sc.bond_return, cashYield: sc.cash_yield, points, end: points.at(-1)!.value };
  });
  const priced = raw<T.AccountChange[]>(server, K.accountsChange)?.[0] ? lastFundClose(server) : null;
  return {
    inputs: { years, monthly, allocation }, start: cents(start), startAllocation: { cash: cents(startAllocation.cash), equity: cents(startAllocation.equity), bond: cents(startAllocation.bond), other: cents(startAllocation.other) },
    caveats: { label: 'Investments', flatShare: start ? startAllocation.other / start : 0, vsNetWorth: cents(start - networth), pricesAsOf: priced, excludes: { checking: liquidAssets(server).checking, cards: cents(sum(sfOf(server).filter((a) => a.kind === 'credit_card'), (a) => -a.balance)), property: cents(sum(raw<T.ManualAsset[]>(server, K.assets) ?? [], (a) => a.equity)) }, ignoresSpending: true, matchesApi: monthly >= 0 && Math.abs(start - stored.starting_value) < 0.02 },
    scenarios,
  };
}
/** Close the account positions are priced at: the newest trade day before the nightly sync. */
function lastFundClose(server: FinanceServer): string | null {
  const t = accountsOf(server)[0]?.last_synced; if (!t) return null;
  const prior = raw<T.AccountChange[]>(server, K.accountsChange)?.map((c) => c.prior_date).filter((d): d is string => !!d).sort().at(-1);
  return prior ? onOrBeforeBankDay(prior) : null;
}

/** Living off liquid money at fixed rates: yearly growth, a year of spending out at year end, cash first. Worked out here. */
export function drawdown(server: FinanceServer, o: { spend: number; years?: number }): { key: 'low' | 'base' | 'high'; emptyInYear: number | null; points: { year: number; value: number }[] }[] {
  const stored = raw<T.Projection>(server, K.projection); if (!stored || isEmpty(server)) return [];
  const l = liquidAssets(server), years = o.years ?? 40;
  return stored.scenarios.map((sc, n) => {
    let cash = l.brokerageCash + l.checking, eq = l.funds, emptyInYear: number | null = null;
    const points = [{ year: 0, value: cents(cash + eq) }];
    for (let y = 1; y <= years && emptyInYear == null; y++) {
      cash *= 1 + sc.cash_yield; eq *= 1 + sc.equity_return;
      let need = o.spend * 12; const c = Math.min(cash, need); cash -= c; need -= c; eq -= need;
      if (cash + eq <= 0) { emptyInYear = y; eq = 0; cash = 0; }
      points.push({ year: y, value: cents(Math.max(0, cash + eq)) });
    }
    return { key: (['low', 'base', 'high'] as const)[n]!, emptyInYear, points };
  });
}

// ------------------------------------------------------------------ timeline

export interface TimelineOptions extends AheadOptions { /** Ledger rows as posted events. Default true. */ past?: boolean; /** Earliest posted event. */ pastStart?: string; /** Money moved between own accounts, too. Default false. */ moves?: boolean }
export interface Timeline {
  pastStart: string; now: string; futureEnd: string; /** How far bills, paydays and interest are known. */ moneyThrough: string;
  /** Oldest first. */
  events: AheadEvent[];
  /** Newest row per feed: between it and now nothing has arrived yet. */
  feeds: { account: AheadAccount; through: string | null }[];
}
/** One stream across now: what posted and what is coming. Each paycheck is one event; trades are left out. */
export function timeline(server: FinanceServer, o: TimelineOptions = {}): Timeline {
  const now = server.today, first = server.networth[0]?.date ?? now, pastStart = o.pastStart ?? first;
  const future = aheadEvents(server, o), past = isEmpty(server) || o.past === false ? [] : postedEvents(server, !!o.moves).filter((e) => e.date >= pastStart);
  const events = sortEvents(distinct([...past, ...future]));
  const feeds: Timeline['feeds'] = [];
  const b = mainBrokerage(server); if (b) feeds.push({ account: account(server, `fid:${b.id}`)!, through: feedThrough(server, `fid:${b.id}`) });
  for (const a of sfOf(server)) feeds.push({ account: account(server, `sf:${a.id}`)!, through: feedThrough(server, `sf:${a.id}`) });
  return { pastStart, now, futureEnd: future.at(-1)?.date ?? now, moneyThrough: moneyHorizon(server, o.through), events, feeds };
}
function postedEvents(server: FinanceServer, moves: boolean): AheadEvent[] {
  return memo(server, 'posted:' + moves, () => {
    const out: AheadEvent[] = [], inPay = new Set<string>(), c = idleCash(server);
    for (const p of pastPays(server)) {
      p.rows.forEach((r) => inPay.add(r.key));
      const legs = p.rows.map((r): AheadLeg => { const a = account(server, liveKey(server, r.account))!; return { label: a.label, amount: r.amount, date: r.date, account: a, spendable: r !== p.retirement, awaiting: false }; });
      out.push(ev({ id: `posted:${p.rows[0]!.key}`, date: p.date, title: 'Paycheck', amount: cents(sum(legs.filter((l) => l.spendable), (l) => l.amount)), certainty: 'posted', kind: 'payday', account: legs[0]!.account, source: '/cashflow/ledger', why: `${legs.length} deposits`, cash: true, legs, ref: { ledger: p.rows[0]!.key } }));
    }
    for (const r of server.ledger) {
      if (inPay.has(r.key)) continue;
      const key = r.source === 'simplefin' ? `sf:${liveSf(server, r.account_id)}` : ledgerAccountKey(r), acct = account(server, key)!;
      if (r.flow === 'portfolio' || (r.flow === 'transfer' && !(moves && !r.reason.startsWith('duplicate_of') && r.amount < 0))) continue;
      if (Math.abs(r.amount) < 0.005) continue;
      const interest = r.flow === 'investment_income' && !!c && r.description.includes(c.symbol), m = merchantOf(server, r);
      const sym = /\((\w+)\)/.exec(r.description)?.[1];
      const kind: AheadKind = r.flow === 'transfer' ? 'move' : r.flow === 'unclassified' ? 'unexplained' : r.flow === 'income' ? 'income' : r.flow === 'investment_income' ? (interest ? 'interest' : 'dividend') : r.amount > 0 ? 'refund' : 'charge';
      out.push(ev({
        id: `posted:${r.key}`, date: r.date, title: kind === 'interest' ? 'Interest' : kind === 'dividend' ? (sym ? `${symbolName(sym).short} dividend` : 'Dividend') : r.reason === 'retirement_contribution' ? '401(k) contribution' : m.name, detail: kind === 'charge' || kind === 'refund' ? m.detail || m.via : '',
        amount: r.amount, certainty: 'posted', kind, account: acct, source: '/cashflow/ledger', why: r.flow_label, cash: acct.kind === 'cash', person: m.person && (kind === 'charge' || kind === 'refund' || kind === 'income' || kind === 'unexplained' || kind === 'move'), ref: { ledger: r.key, merchant: m.key },
      }));
    }
    return out;
  });
}

// ------------------------------------------------------------------ all of it

export interface Ahead { events: AheadEvent[]; weeks: AheadWeek[]; /** Dated before today, not in the feeds yet. */ awaiting: AheadEvent[]; bills: BillItem[]; subscriptions: SubList; cards: CardOwed[]; coverage: Coverage; cash: IdleCash | null; runway: Runway; drift: MonthlyDrift }
/** Everything an "Ahead" screen needs. Each part is also its own function. */
export function ahead(server: FinanceServer, o: AheadOptions & { days?: number; lookback?: number } = {}): Ahead {
  const events = aheadEvents(server, o);
  return { events: events.filter((e) => e.date >= server.today), weeks: aheadWeeks(events.filter((e) => e.date >= server.today), server.today), awaiting: events.filter((e) => e.date < server.today), bills: billList(server), subscriptions: subscriptionList(server), cards: cardsOwed(server), coverage: coverage(server, { days: o.days }), cash: idleCash(server), runway: runway(server, { lookback: o.lookback }), drift: monthlyDrift(server) };
}
