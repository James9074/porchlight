/**
 * A made-up household in the API's own shapes, for tests and demos. Deterministic: the same options always give the same data.
 * Nobody in it exists; no amount, name or merchant comes from real data. Every date follows `today`, so time travel is an option.
 *
 *   make()                               // a normal day with everything
 *   make({ today: '2027-05-19' })        // any other day
 *   make({ simplefin: false, live: false, years: 4 })
 */
import { addDays, addMonths, daysBetween, isTradingDay, monthEnd, monthStart, toDate } from '../packages/data/src/format';
import { etTime, MARKET_CODE, phaseAt, sessionBefore, sessionHours } from '../packages/data/src/market';
import { burnKey, emptyData, growthKey, growthWindows, historyKey, K, tickerKey, type FinanceData } from '../packages/data/src/keys';
import { FinanceServer } from '../packages/data/src/server';
import { onOrAfterBankDay, onOrBeforeBankDay, payDays, postedEarly } from '../packages/data/src/ahead';

export interface MakeOptions {
  today?: string; seed?: number; /** Years of history. */ years?: number;
  /** Bank and card feeds. */ simplefin?: boolean;
  /** Quotes answer. */ live?: boolean;
  /** Time in New York, "HH:MM": before the open the prices are of the session before, and so on through the day as the API has it. */ at?: string;
  /** The day trades (false: weekend or holiday, prices of the session before). Follows the calendar of the exchange. */ session?: boolean;
  /** More that can go wrong: pay split between the brokerage and checking, money sent out of the brokerage, a bank account linked twice, a flow rule of their own, shops nobody has filed. */ busy?: boolean;
  /** Nothing at all. */ empty?: boolean;
  /** Answers still of the session before, as the API's caches hold them around the open. `detail`: the open, range and bars under a new price. */ lag?: 'detail' | 'intraday';
}
const r2 = (n: number) => Math.round(n * 100) / 100;
function rng(seed: number) { let a = seed >>> 0; return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
/** Wave around a slow climb: smooth, and the same for a symbol and day whatever was asked before. */
const hash = (k: number): number => { let t = Math.imul(k ^ (k >>> 15), 0x2c1b3c6d); t = Math.imul(t ^ (t >>> 12), 0x297a2d39); return ((t ^ (t >>> 15)) >>> 0) / 2147483648 - 1; };
const rough = (n: number, k: number): number => ([[120, .034], [47, .02], [17, .011], [6, .006], [1, .0032]] as const).reduce((s, [per, amp], o) => { const i = Math.floor(n / per), f = n / per - i, u = f * f * (3 - 2 * f), h = (j: number) => hash(Math.imul(j + 1, 7919) + o * 104729 + Math.floor(k / 400) * 31); return s + amp * (h(i) + (h(i + 1) - h(i)) * u); }, 0);
const walk = (sym: string, d: string, base: number, perYear: number): number => { const n = daysBetween('2020-01-01', d), k = [...sym].reduce((a, c) => a + c.charCodeAt(0), 0); return r2(base * (1 + perYear) ** (n / 365) * (1 + rough(n, 0) + 0.25 * rough(n, k + 400))); };
const PRICE: Record<string, (d: string) => number> = { VTI: (d) => walk('VTI', d, 150, 0.09), VXUS: (d) => walk('VXUS', d, 45, 0.06), FXAIX: (d) => walk('FXAIX', d, 110, 0.1), NH2042123: (d) => walk('NH', d, 14, 0.06), SPAXX: () => 1 };
const price = (s: string, d: string) => PRICE[s]!(d);
/** Last trading day on or before a day. */
const trading = (d: string): string => { while (!isTradingDay(d)) d = addDays(d, -1); return d; };
const FLOW_COUNTS = new Set(['income', 'investment_income', 'spending', 'fees']);

const CATEGORY_RULES: [number, string, string][] = [
  [5, 'payment\\s*to\\s*crd|transfer to savings|transfer from checking', 'transfer'], [8, 'lakeside mortgage', 'mortgage'], [10, 'costco gas|shell oil', 'fuel'], [15, 'doordash|chipotle|starbucks|noodle barn|taqueria|cedar coffee', 'dining'],
  [20, 'costco whse|trader joe|albertsons', 'groceries'], [25, '^uber|uber \\*trip', 'transport'], [30, 'netflix|spotify|youtube ?tv|dropbox|claude\\.ai', 'subscriptions'], [35, 'idaho power|city water|spectrum|verizon', 'utilities'],
  [40, 'geico', 'insurance'], [45, 'planet fit', 'fitness'], [50, 'amazon|target|old navy', 'shopping'], [52, 'home depot', 'home_services'], [55, 'cvs|brightsmile', 'health'], [60, 'amc \\d|steamgames|ticketmaster', 'entertainment'],
  [65, 'chewy|paws & claws', 'pets'], [70, 'delta air|blue heron lodge', 'travel'], [75, 'swim school', 'kids'], [80, 'great clips', 'personal_care'], [85, 'tire & auto', 'auto'], [90, 'usataxpymt', 'taxes'],
];
/** [statement text, the bank's payee, low, high, times a month, card, months it happens in, what it was filed as by hand before this month] */
const SHOPS: [string, string, number, number, number, number, string?, string?][] = [
  ['COSTCO WHSE #1042 BOISE ID', 'Costco', 95, 238, 2, 23], ["TRADER JOE'S #188 BOISE ID", "Trader Joe's", 31, 92, 4, 23], ['ALBERTSONS #0161 BOISE ID', 'Albertsons', 12, 74, 3, 23],
  ['CHIPOTLE 2281 BOISE ID', 'Chipotle', 14, 38, 2, 22], ['STARBUCKS STORE 08812 BOISE ID', 'Starbucks', 5, 12, 4, 22], ['TST* NOODLE BARN BOISE ID', 'Noodle Barn', 28, 74, 1.6, 22], ['SQ *CEDAR COFFEE Boise ID', 'Cedar Coffee', 4, 13, 4, 22], ['TAQUERIA LUNA BOISE ID', 'Taqueria Luna', 17, 56, 1.5, 22], ['DD *DOORDASH PIZZERIA 855-973-1040 CA', 'DoorDash', 24, 61, 1.2, 22],
  ['SHELL OIL 5744 BOISE ID', 'Shell', 34, 59, 2, 22], ['COSTCO GAS #1042 BOISE ID', 'Costco Gas', 31, 52, 1.4, 23], ['UBER *TRIP HELP.UBER.COM CA', 'Uber', 9, 32, 1, 22],
  ['AMAZON MKTPL*2K4LM9 SEATTLE WA', 'Amazon', 8, 88, 5, 22], ['TARGET 00021873 BOISE ID', 'Target', 18, 112, 2, 22], ['OLD NAVY US 6612 BOISE ID', 'Old Navy', 24, 96, 0.5, 22], ['THE HOME DEPOT #1802 BOISE ID', 'Home Depot', 12, 158, 1, 22],
  ['CVS/PHARMACY #0482 BOISE ID', 'CVS', 7, 41, 1.4, 22], ['BRIGHTSMILE DENTAL BOISE ID', 'Brightsmile', 40, 165, 0.3, 22], ['GREAT CLIPS 3391 BOISE ID', 'Great Clips', 22, 46, 0.8, 22],
  ['AMC 4410 BOISE ID', 'AMC', 21, 54, 0.6, 22], ['STEAMGAMES.COM 425-952-2985 WA', 'Steam', 9, 59, 0.5, 22], ['CHEWY.COM 800-672-4399 FL', 'Chewy', 41, 79, 1, 22], ['SQ *OTTER SWIM SCHOOL Boise ID', 'Otter Swim School', 88, 88, 1, 22],
  ['DELTA AIR 0062341187 DELTA.COM CA', 'Delta', 212, 418, 2, 22, '03,07'], ['BLUE HERON LODGE BEND OR', 'Blue Heron Lodge', 265, 390, 2, 22, '04,07'], ['TREASURE VALLEY TIRE & AUTO BOISE ID', 'Treasure Valley Tire', 1186, 1186, 1, 22, '06'],
  ['MOSSY OAK NURSERY BOISE ID', 'Mossy Oak Nursery', 24, 138, 0.7, 22, '03,04,05,06,09,10', 'home_services'], ['RIVERSIDE FARMERS MARKET BOISE ID', 'Riverside Farmers Market', 14, 41, 1.3, 23, '05,06,07,08,09,10', 'groceries'], ['SP PAPER LANTERN BOOKS BOISE ID', 'Paper Lantern Books', 11, 46, 0.7, 22, '01,02,04,06,08,10,12', 'shopping'], ['TRAILHEAD GEAR 55 BEND OR', 'Trailhead Gear', 34, 164, 0.5, 22, '02,05,07,08', 'shopping'], ['PUDDLE JUMP KIDS BOISE ID', 'Puddle Jump Kids', 22, 84, 0.6, 22, '01,03,05,08,09,10', 'kids'],
];
/** Not filed yet: what the month on screen still asks about. [days before today, amount, text, payee] */
const OPEN: [number, number, string, string][] = [
  [2, 54, 'SQ *RIDGELINE CLIMBING GYM Boise ID', 'Ridgeline Climbing Gym'], [4, 86.18, 'MOSSY OAK NURSERY BOISE ID', 'Mossy Oak Nursery'], [5, 47.5, 'TST* EMBER & OAK PIZZA BOISE ID', 'Ember & Oak Pizza'], [8, 38.95, 'PUDDLE JUMP KIDS BOISE ID', 'Puddle Jump Kids'], [9, 26.3, 'RIVERSIDE FARMERS MARKET BOISE ID', 'Riverside Farmers Market'], [12, 18.99, 'SP PAPER LANTERN BOOKS BOISE ID', 'Paper Lantern Books'],
];
interface Recurring { label: string; text: string; amount: number; day: number; from: 'card' | 'bank'; cadence: 'monthly' | 'annual'; sub?: boolean; rise?: number }
const RECURRING: Recurring[] = [
  { label: 'Lakeside Mortgage', text: 'LAKESIDE MORTGAGE DES:MTG PYMT ID:5500118822 INDN:JANE Q SAMPLE CO ID:1122334455 PPD', amount: 1742.18, day: 2, from: 'bank', cadence: 'monthly' },
  { label: 'Idaho Power', text: 'IDAHO POWER DES:ELEC BILL ID:7788990011 INDN:JANE Q SAMPLE CO ID:1122334455 PPD', amount: 118.42, day: 17, from: 'bank', cadence: 'monthly' }, { label: 'City Water', text: 'CITY WATER DES:UTIL BILL ID:4400221100 INDN:JANE Q SAMPLE CO ID:1122334455 PPD', amount: 58.1, day: 24, from: 'bank', cadence: 'monthly' },
  { label: 'Spectrum', text: 'SPECTRUM 855-707-7328 MO', amount: 74.99, day: 9, from: 'card', cadence: 'monthly', sub: true }, { label: 'Verizon', text: 'VERIZON WRLS BILL PAY 800-922-0204 FL', amount: 131.26, day: 11, from: 'card', cadence: 'monthly', sub: true }, { label: 'Geico', text: 'GEICO AUTO 800-841-3000 MD', amount: 126.4, day: 26, from: 'card', cadence: 'monthly' },
  { label: 'YouTube TV', text: 'GOOGLE *YOUTUBE TV G.CO/HELPPAY CA', amount: 72.99, day: 6, from: 'card', cadence: 'monthly', sub: true, rise: 10 }, { label: 'Netflix', text: 'NETFLIX.COM LOS GATOS CA', amount: 15.49, day: 14, from: 'card', cadence: 'monthly', sub: true, rise: 2.5 }, { label: 'Spotify', text: 'SPOTIFY USA NEW YORK NY', amount: 16.99, day: 19, from: 'card', cadence: 'monthly', sub: true },
  { label: 'Claude Pro', text: 'CLAUDE.AI SUBSCRIPTION SAN FRANCISCO CA', amount: 20, day: 23, from: 'card', cadence: 'monthly', sub: true }, { label: 'Dropbox', text: 'DROPBOX DB.TT/CCHELP CA', amount: 11.99, day: 27, from: 'card', cadence: 'monthly', sub: true }, { label: 'Planet Fitness', text: 'PLANET FITNESS BOISE ID', amount: 24.99, day: 17, from: 'card', cadence: 'monthly', sub: true },
];

export function make(o: MakeOptions = {}): FinanceData {
  const today = o.today ?? '2026-12-01', years = o.years ?? 3, rand = rng(o.seed ?? 7), sf = o.simplefin ?? true, live = o.live ?? true, at0 = (o.at ?? '14:00').split(':').map(Number) as [number, number], nowMs = etTime(today, at0[0], at0[1]), early = isTradingDay(today) && nowMs < sessionHours(today).open, session = (o.session ?? isTradingDay(today)) && !early, phase = o.session === false ? 'closed' : phaseAt(nowMs);
  const data = emptyData(today), get = data.get; data.nowMs = nowMs;
  if (o.empty) { Object.assign(get, { [K.accounts]: [], [K.sfAccounts]: [], [K.duplicates]: [], [K.assets]: [], [K.categoryRules]: [], [K.flowRules]: [], [K.accountsChange]: [] }); return data; }
  const start = addMonths(today, -12 * years), feedStart = addMonths(today, -14), between = (a: number, b: number) => r2(a + (b - a) * rand()), px = session ? today : trading(early ? addDays(today, -1) : today), prevPx = trading(addDays(px, -1)), closeBefore = today > px ? px : prevPx;

  // ---------------- accounts
  const units = { vti: 148.2, vxus: 402.25, fxaix: 609.125, plan: 612.4 };
  const pos = (id: number, symbol: string, description: string, category: string, u: number, avg: number, cash = false) => { const p = price(symbol, closeBefore); return { id, symbol, description, category, units: u, price: p, avg_cost: avg, value: r2(u * p), unrealized_gain: r2(u * (p - avg)), cash_equivalent: cash }; };
  const account = (id: number, name: string, type: string, number: string, positions: any[], archived = false) => ({ id, snaptrade_id: 's' + id, name, number, institution: 'Fidelity', type, total: r2(positions.reduce((n, p) => n + p.value, 0)), allocation: {}, last_synced: today + 'T06:00:10', archived, positions });
  const accounts = [
    account(12, 'NORTHWIND CO 401(K) PLAN', 'traditional_401k', '10012', [pos(1, 'FXAIX', 'FIDELITY 500 INDEX', 'equity', units.fxaix, 0)]),
    account(11, 'Brokerage', 'taxable', 'Z00-111222', [pos(2, 'VTI', 'VANGUARD TOTAL STOCK', 'equity', units.vti, 190.11), pos(3, 'SPAXX', 'GOVERNMENT MONEY MARKET', 'cash', 6_420.18, 1, true)]),
    account(15, 'OLDCO RETIREMENT TRUST', 'employer_plan', '90015', [], true),
    account(14, 'Kid - 529', '529', '600-334455', [pos(4, 'NH2042123', 'NH PORTFOLIO 2042', 'other', units.plan, 15)]),
    account(13, 'ROTH IRA', 'roth_ira', 'Z00-333444', [pos(5, 'VXUS', 'VANGUARD TOTAL INTL', 'equity', units.vxus, 51.2), pos(6, 'SPAXX', 'GOVERNMENT MONEY MARKET', 'cash', 812.05, 1, true)]),
  ];
  get[K.accounts] = accounts;
  const rolledOn = addMonths(start, 18), OLD = 41_500.5, days: string[] = []; for (let d = start; d <= today; d = addDays(d, 1)) days.push(d);
  const cashAt = (d: string) => r2(6_420.18 - daysBetween(d, today) * 3.1), at = (d: string) => (d >= today ? closeBefore : trading(d));
  const value: Record<number, (d: string) => number | null> = {
    11: (d) => r2(units.vti * price('VTI', at(d)) + Math.max(500, cashAt(d))), 12: (d) => (d >= rolledOn ? r2(units.fxaix * price('FXAIX', at(d))) : null), 13: (d) => r2(units.vxus * price('VXUS', at(d)) + 812.05),
    14: (d) => r2(units.plan * price('NH2042123', at(d))), 15: (d) => (d < rolledOn ? OLD : 0),
  };
  for (const id of [11, 12, 13, 14, 15]) data.series['networth_' + id] = days.flatMap((d) => { const v = value[id]!(d); return v === null ? [] : [{ date: d, total: v }]; });

  // ---------------- money movement
  const bank = 21, card = 22, cash = 23, oldCopy = 24, saving = 25, busy = !!o.busy;
  let txId = 100, actId = 500;
  const tx: any[] = [], led: any[] = [], acts: any[] = [], name: Record<number, string> = { 21: 'Everyday Checking (4411)', 22: 'Summit Rewards Visa (4242)', 23: 'Harbor Cash Mastercard (9001)', 24: 'Everyday Checking (4411)', 25: 'High Yield Savings (7730)' };
  const rules = CATEGORY_RULES.map(([priority, pattern, category], i) => ({ id: i + 1, pattern, category, priority, source: 'default', created_at: start + 'T00:00:00' })), compiled = rules.map((r) => ({ rx: new RegExp(r.pattern, 'i'), c: r.category }));
  const OUT_ONLY = new Set(['dining', 'groceries', 'fuel', 'transport', 'subscriptions', 'utilities', 'shopping', 'insurance', 'health']);
  const categoryOf = (payee: string, text: string, amount: number) => compiled.find((r) => !(amount > 0 && OUT_ONLY.has(r.c)) && r.rx.test(`${payee} ${text}`))?.c ?? null;
  const row = (source: string, id: number, date: string, account_id: number, description: string, typ: string, amount: number, flow: string, reason: string, bucket: string | null, pair: string | null = null, suffix = '') => { const counts = FLOW_COUNTS.has(flow); led.push({ key: `${source}:${id}${suffix}`, source, row_id: id, date, account_id, account_name: source === 'simplefin' ? name[account_id] : accounts.find((a) => a.id === account_id)!.name, description, type_or_category: typ, amount, net_amount: counts ? amount : 0, flow, bucket, counts_toward_net: counts, reason, pair_id: pair }); };
  const bankRow = (account_id: number, date: string, amount: number, description: string, payee: string, flow: string, reason: string, bucket: string | null, x: { pair?: string; manual?: string } = {}) => {
    if (!sf || date < feedStart || date > today) return null;
    const id = txId++, category = x.manual ?? categoryOf(payee, description, amount);
    tx.push({ id, account_id, account_name: name[account_id], posted: date + 'T12:00:00', transacted_at: null, amount, description, payee, memo: null, pending: false, is_transfer: !!x.pair, category, category_manual: !!x.manual });
    row('simplefin', id, date, account_id, description, category ?? '', amount, flow, reason, bucket, x.pair ?? null); return id;
  };
  const act = (account_id: number, date: string, type: string, category: string, amount: number | null, description: string, flow: string, reason: string, bucket: string | null, x: { symbol?: string; units?: number; pair?: string } = {}) => {
    if (date > today || date < start) return null;
    const id = actId++;
    acts.push({ id, account_id, account_name: accounts.find((a) => a.id === account_id)!.name, trade_date: date, type, category, symbol: x.symbol ?? null, description, units: x.units ?? null, price: x.units ? r2(Math.abs((amount ?? 0) / x.units)) : null, amount, transfer_pair_id: x.pair ?? null });
    row('brokerage', id, date, account_id, description, type, amount ?? 0, flow, reason, bucket, x.pair ?? null); return id;
  };
  const charge = (d: string, amount: number, text: string, payee: string, manual?: string, on = card) => bankRow(on, d, -amount, text, payee, 'spending', 'card_charge', 'card_spending', { manual });
  const cardMonth: Record<number, number> = { 22: 0, 23: 0 }, thisMonth = monthStart(today);
  const add = (id: number, a: number) => { cardMonth[id] = cardMonth[id]! + a; };
  for (let m = monthStart(start); m <= today; m = addMonths(m, 1)) {
    const len = +monthEnd(m).slice(8), day = (n: number) => addDays(m, Math.min(len, n) - 1);
    cardMonth[22] = cardMonth[23] = 0;
    const mm = m.slice(5, 7);
    for (const [text, payee, lo, hi, times, on, months, filed] of SHOPS) {
      if (months && !months.split(',').includes(mm)) continue;
      const n = Math.floor(times) + (rand() < times % 1 ? 1 : 0);
      for (let i = 0; i < n; i++) { const a = between(lo, hi), d = day(1 + Math.floor((i + rand()) * (len / n))); if (charge(d, a, text, payee, busy ? undefined : filed, on) !== null) add(on, a); }
    }
    if (m === thisMonth) for (const [ago, a, text, payee] of OPEN) { charge(addDays(today, -ago), a, text, payee); add(card, a); }
    if (mm === '12') for (const [n, a, text, payee] of [[8, 164.2, 'AMAZON MKTPL*7H2QQ1 SEATTLE WA', 'Amazon'], [13, 138.75, 'TARGET 00021873 BOISE ID', 'Target'], [18, 92.4, 'AMAZON MKTPL*9M1XR4 SEATTLE WA', 'Amazon']] as [number, number, string, string][]) if (charge(day(n), a, text, payee, 'gifts') !== null) add(card, a);
    for (const q of RECURRING) {
      const wave = q.label === 'Idaho Power' ? [38, 30, 12, -8, -14, 10, 34, 36, 8, -10, 2, 26][+mm - 1]! : q.label === 'City Water' ? [0, 0, 1, 3, 9, 14, 18, 17, 9, 2, 0, 0][+mm - 1]! : 0;
      const a = r2(q.amount + wave + (wave ? rand() : 0) + (q.rise && m >= addMonths(thisMonth, -3) ? q.rise : 0)), d = q.from === 'card' ? day(q.day) : onOrAfterBankDay(day(q.day));
      if (q.from === 'card') { if (charge(d, a, q.text, q.label) !== null) add(card, a); } else bankRow(bank, d, -a, q.text, q.label, 'spending', 'bank_debit', 'bank_debits');
    }
    for (const paid of payDays({ days: [15, 31] }, m, monthEnd(m))) {
      if (busy) act(11, postedEarly(paid), 'CONTRIBUTION', 'contribution', 3014.27, 'DIRECT DEPOSIT NORTHWIND PAYROLL (Cash)', 'income', 'payroll_into_brokerage', null);
      bankRow(bank, paid, busy ? 900 : 3914.27, 'NORTHWIND CO DES:PAYROLL ID:0012345 INDN:JANE Q SAMPLE CO ID:9988776655 PPD', 'Northwind Payroll', 'income', 'user_rule:income', null);
      act(12, paid, 'TRANSFER', 'contribution', 410, 'contribution', 'income', 'retirement_contribution', null, { symbol: '2328', units: r2(410 / price('FXAIX', trading(paid))) });
    }
    act(11, onOrBeforeBankDay(monthEnd(m)), 'DIVIDEND', 'dividend', r2(Math.max(500, cashAt(monthEnd(m))) * 0.04 / 12), 'DIVIDEND RECEIVED GOVERNMENT MONEY MARKET (SPAXX) (Cash)', 'investment_income', 'dividend', null, { symbol: 'SPAXX' });
    if (['03', '06', '09', '12'].includes(mm)) { const a = r2(units.vti * 0.92); act(11, onOrBeforeBankDay(day(27)), 'DIVIDEND', 'dividend', a, 'DIVIDEND RECEIVED VANGUARD TOTAL STOCK (VTI) (Cash)', 'investment_income', 'dividend', null, { symbol: 'VTI' }); }
    act(11, onOrAfterBankDay(day(16)), 'BUY', 'trade', -300, 'YOU BOUGHT VANGUARD TOTAL STOCK (VTI) (Cash)', 'portfolio', 'trade', null, { symbol: 'VTI', units: r2(300 / price('VTI', trading(onOrAfterBankDay(day(16))))) });
    if (busy && mm === '08') act(11, onOrAfterBankDay(day(19)), 'WITHDRAWAL', 'withdrawal', -6500, 'Electronic Funds Transfer Paid (Cash)', 'spending', 'brokerage_outflow', 'untagged_eft');
    // each card is paid from checking, and some of each month goes to savings
    for (const [id, on, tail] of [[card, 20, '4242'], [cash, 22, '9001']] as const) {
      const due = r2(cardMonth[id]!), pay = onOrAfterBankDay(day(on)), pair = `MATCH-${tail}-${m.slice(0, 7)}`;
      if (sf && due > 0 && pay >= feedStart && pay <= today && m !== thisMonth) { bankRow(bank, pay, -due, `Online Banking payment to CRD ${tail} Confirmation# 55XX77`, 'Payment To Crd', 'transfer', 'paired', null, { pair }); bankRow(id, pay, due, 'ONLINE PAYMENT, THANK YOU', 'Payment', 'transfer', 'paired', null, { pair }); }
    }
    { const on = onOrAfterBankDay(day(3)), pair = `SAVE-${m.slice(0, 7)}`; bankRow(bank, on, -650, 'TRANSFER TO SAVINGS', 'Transfer To Savings', 'transfer', 'paired', null, { pair }); bankRow(saving, on, 650, 'TRANSFER FROM CHECKING', 'Transfer From Checking', 'transfer', 'paired', null, { pair }); }
    if (rand() < 0.6) bankRow(bank, day(6), -between(45, 90), 'Zelle payment to ALEX RIVERA for "babysitting"; Conf# a1b2c3d4e', 'Zelle Alex Rivera', 'spending', 'bank_debit', 'bank_debits', { manual: 'kids' });
    if (rand() < 0.4 && m !== thisMonth) { const back = between(12, 48); bankRow(card, day(23), back, 'AMAZON MKTPL*2K4LM9 SEATTLE WA', 'Amazon', 'spending', 'card_refund_matched', 'card_spending'); }
    if (mm === '04') bankRow(bank, onOrAfterBankDay(day(15)), -642, 'IRS DES:USATAXPYMT ID:2200114455 INDN:JANE Q SAMPLE CO ID:3387702000 CCD', 'Irs Usataxpymt', 'spending', 'bank_debit', 'bank_debits');
  }
  act(15, rolledOn, 'WITHDRAWAL', 'withdrawal', -OLD, 'withdrawal', 'transfer', 'rollover', null); act(12, rolledOn, 'CONTRIBUTION', 'contribution', OLD, 'ROLLOVER CASH', 'transfer', 'rollover', null);
  if (sf && busy) {
    // the same checking account linked again: its first rows are there twice, and the first card payment stands for what came before the feed
    for (const t of tx.filter((x) => x.account_id === bank && x.posted.slice(0, 10) < addMonths(feedStart, 3)).slice(0, 8)) { const id = txId++; tx.push({ ...t, id, account_id: oldCopy, account_name: name[oldCopy] }); row('simplefin', id, t.posted.slice(0, 10), oldCopy, t.description, t.category ?? '', t.amount, 'transfer', `duplicate_of:${bank}`, null); }
    const firstPay = led.find((r) => r.account_id === card && r.description.startsWith('ONLINE PAYMENT'));
    if (firstPay) led.push({ ...firstPay, key: firstPay.key + ':prefeed', description: 'Pre-feed card spending — ' + firstPay.description, amount: -412.2, net_amount: -412.2, flow: 'spending', bucket: 'card_spending', counts_toward_net: true, reason: 'card_payment_prefeed', pair_id: null });
  }
  const size = (a: any, b: any) => (a.date < b.date ? 1 : a.date > b.date ? -1 : Math.abs(b.amount) - Math.abs(a.amount) || (a.key < b.key ? -1 : 1));
  data.ledger = led.sort(size); data.tx = tx.sort((a, b) => (a.posted < b.posted ? 1 : a.posted > b.posted ? -1 : b.id - a.id)); data.activities = acts.sort((a, b) => (a.trade_date < b.trade_date ? 1 : a.trade_date > b.trade_date ? -1 : b.id - a.id));

  // ---------------- bank and card accounts
  const BAL = { 21: 4836.52, 22: -1486.31, 23: -512.64, 24: 0, 25: 21_340.6 } as Record<number, number>;
  const sfAcc = (id: number, kind: string, org: string, domain: string, o2: { counted?: boolean; date?: string } = {}) => ({ id, name: name[id], org_name: org, org_domain: domain, currency: 'USD', balance: BAL[id], available_balance: kind === 'bank' ? BAL[id] : null, balance_date: (o2.date ?? today) + 'T15:00:00', kind, archived: false, last_synced: today + 'T15:10:00', counted: o2.counted ?? true });
  get[K.sfAccounts] = sf ? [sfAcc(21, 'bank', 'Summit Bank', 'www.summit.example'), ...(busy ? [sfAcc(24, 'bank', 'Summit Bank', 'www.summit.example', { counted: false, date: addMonths(today, -2) })] : []), sfAcc(25, 'bank', 'Summit Bank', 'www.summit.example'), sfAcc(22, 'credit_card', 'Summit Bank', 'www.summit.example'), sfAcc(23, 'credit_card', 'Harbor Bank', 'www.harbor.example')] : [];
  get[K.duplicates] = sf && busy ? [{ name: name[21], kind: 'bank', suggested_keep: 21, suggested_archive: [24], accounts: [{ account_id: 21, archived: false, is_canonical: true }, { account_id: 24, archived: false, is_canonical: false }] }] : [];
  const byAcc = new Map<number, Map<string, number>>(); for (const t of tx) { const d = t.posted.slice(0, 10), e = byAcc.get(t.account_id) ?? new Map<string, number>(); e.set(d, (e.get(d) ?? 0) + t.amount); byAcc.set(t.account_id, e); }
  const walked = new Map<number, Map<string, number>>();
  for (const id of [21, 22, 23, 25]) { const e = byAcc.get(id) ?? new Map<string, number>(), back: [string, number][] = []; let v = BAL[id]!; for (let d = today; d >= feedStart; d = addDays(d, -1)) { back.push([d, v]); v -= e.get(d) ?? 0; } const drift = id === 25 ? 0 : (BAL[id]! - v) / back.length * 0.97; walked.set(id, new Map(back.map(([d, x], k) => [d, r2(id === 21 ? Math.max(640, x + drift * k) : id === 25 ? x : Math.min(-40, x + drift * k))]))); }
  const balAt = (id: number, d: string) => walked.get(id)!.get(d) ?? BAL[id]!;
  const feedDays = days.filter((d) => d >= feedStart);
  if (sf) for (const id of [21, 22, 23, 25]) data.series['sfhist_' + id] = feedDays.map((d) => ({ date: d, balance: d === today ? BAL[id]! : balAt(id, d) }));
  const change = (id: number, nm: string, v: number, p: number, d: string) => ({ account_id: id, account_name: nm, today: v, prior: p, change_abs: r2(v - p), change_pct: p ? ((v - p) / Math.abs(p)) * 100 : 0, prior_date: d });
  get[K.accountsChange] = accounts.filter((a) => !a.archived).map((a) => change(a.id, a.name, value[a.id]!(today)!, value[a.id]!(addDays(today, -1)) ?? 0, addDays(today, -1)));
  get[K.sfAccountsChange] = sf ? [21, 25, 22, 23].map((id) => change(id, name[id]!, BAL[id]!, balAt(id, addDays(today, -1)), addDays(today, -1))) : [];
  get[K.assets] = [{ id: 1, created_at: start + 'T08:00:01', name: 'Juniper Court House', type: 'home', value: 428_000, as_of: addDays(today, -6), notes: null, source_url: 'https://www.zillow.com/', mortgage_balance: 271_900, closing_cost_pct: 8, last_refreshed_at: addDays(today, -6) + 'T06:00:00', equity: 156_100, net_equity: r2(428_000 * 0.92 - 271_900) }, { id: 2, created_at: start + 'T08:00:02', name: 'Subaru Outback', type: 'car', value: 19_400, as_of: addDays(today, -12), notes: null, source_url: null, mortgage_balance: null, closing_cost_pct: 10, last_refreshed_at: null, equity: 19_400, net_equity: 17_460 }];

  // ---------------- prices
  const symbols = ['VTI', 'VXUS', 'FXAIX'], fund = (s: string) => s === 'FXAIX', MINS = 60_000, PRE = 0.97, POST = 1.012;
  // one stretch of a day: from a first price to a last one, with a wave that dies out at the end; nothing after now
  const leg = (from: number, to: number, step: number, y0: number, y1: number) => { const end = Math.min(to, nowMs), out: { t: number; y: number }[] = []; for (let t = from; t < end; t += step) { const k = (t - from) / (end - from || 1); out.push({ t, y: r2((y0 + (y1 - y0) * k) * (1 + 0.004 * Math.sin((t - from) / (25 * MINS)) * (1 - k))) }); } return out; };
  /** Before the bell, the session, after it: what a symbol did on a day, in bars of `step` minutes. */
  const dayBars = (s: string, d: string, step: number, ext: boolean): { t: number; y: number }[] => { const h = sessionHours(d), y = price(s, d), q = price(s, trading(addDays(d, -1))); return d > px && isTradingDay(d) ? (ext ? leg(etTime(d, 4), h.open, step * MINS, q * 0.99, q * PRE) : []) : [...(ext ? leg(etTime(d, 4), h.open, step * MINS, q * 1.001, q * 1.002) : []), ...leg(h.open, h.close, step * MINS, q * 1.001, y), ...(ext ? leg(h.close, h.close + 240 * MINS, step * MINS, y * 1.002, y * POST) : [])]; };
  const bars = (s: string, from: string) => dayBars(s, from, 5, false);
  const several = (s: string, n: number, step: number) => { const ds: string[] = []; for (let d = early && phase === 'pre' ? today : px; ds.length < n; d = trading(addDays(d, -1))) ds.unshift(d); return ds.flatMap((d) => dayBars(s, d, step, true)); };
  const closes = (s: string, n: number) => { const out: { t: number; y: number }[] = []; for (let d = px; out.length < n; d = trading(addDays(d, -1))) out.unshift({ t: etTime(d, fund(s) ? 9 : 0, fund(s) ? 30 : 0), y: price(s, d) }); return out; };
  if (live) for (const s of symbols) {
    const p = price(s, px), q = price(s, prevPx);
    get[tickerKey(s)] = { symbol: s, name: s, price: p, previous_close: q, open: fund(s) ? null : r2(q * 1.001), day_high: fund(s) ? null : r2(Math.max(p, q) * 1.004), day_low: fund(s) ? null : r2(Math.min(p, q) * 0.996), regular_change: p - q, regular_change_pct: ((p - q) / q) * 100, pre_market_price: phase === 'pre' && !fund(s) ? r2(p * PRE) : null, post_market_price: nowMs >= sessionHours(px).close && phase !== 'pre' && phase !== 'open' && !fund(s) ? r2(p * POST) : null, market_state: MARKET_CODE[phase], intraday: fund(s) ? [] : bars(s, px) };
    const hist = (range: string, points: any[], base: number | null) => { if (points.length) get[historyKey(s, range)] = { symbol: s, range, interval: '5m', extended_hours: false, baseline: base ?? points[0].y, baseline_label: '', change: 0, change_pct: 0, points }; };
    if (!fund(s)) hist('1d', dayBars(s, phase === 'pre' ? today : px, 5, true), q);
    hist('7d', fund(s) ? closes(s, 6) : several(s, 7, 30), null); hist('30d', fund(s) ? closes(s, 21) : several(s, 21, 60), null); hist('6m', closes(s, 126), null);
  }
  const bySymbol = live ? symbols.map((s) => { const p = fund(s) ? price(s, prevPx) : price(s, px), q = fund(s) ? p : price(s, prevPx), u = s === 'VTI' ? units.vti : s === 'VXUS' ? units.vxus : units.fxaix; return { symbol: s, price: p, open: fund(s) ? null : q, previous_close: q, change: r2(p - q), change_pct: q ? ((p - q) / q) * 100 : 0, market_state: MARKET_CODE[phase], value_change: r2(u * (p - q)), proxy_symbol: null }; }) : [];
  const liveOf = (id: number): number => (id === 11 ? r2(units.vti * price('VTI', px) + 6_420.18) : id === 13 ? r2(units.vxus * price('VXUS', px) + 812.05) : value[id]!(today)!);
  if (live) {
    const by = accounts.filter((a) => !a.archived).map((a) => { const v = liveOf(a.id), c = a.id === 11 ? bySymbol[0]!.value_change : a.id === 13 ? bySymbol[1]!.value_change : 0; return { account_id: a.id, account_name: a.name, change: c, change_pct: (c / (v - c)) * 100, covered_value: v, uncovered_value: 0, estimated_value: 0, live_value: v }; });
    get[K.intraday] = { total_change: r2(by.reduce((n, a) => n + a.change, 0)), total_change_pct: 0, market_state: px === today ? MARKET_CODE[phase] : 'CLOSED', session_date: px, priced_today: px === today, covered_value: 0, uncovered_value: 0, estimated_value: 0, live_value: r2(by.reduce((n, a) => n + a.live_value, 0)), by_symbol: bySymbol, by_account: by };
  }

  // ---------------- net worth, day by day
  data.networth = days.map((d) => {
    const v = (id: number) => value[id]!(d) ?? 0, ret = r2(v(12) + v(13) + v(15)), tax = r2(v(11) + v(14)), has = sf && d >= feedStart, b = has ? (d === today ? BAL[21]! + BAL[25]! : balAt(21, d) + balAt(25, d)) : 0, c = has ? r2([22, 23].reduce((n, id) => n + (d === today ? BAL[id]! : balAt(id, d)), 0)) : 0, cash = r2(Math.max(500, cashAt(d)) + 812.05 + v(15) + b);
    return { date: d, total: r2(ret + tax + b + c), cash, equity: r2(ret + tax - v(14) - v(15) - Math.max(500, cashAt(d)) - 812.05), bond: 0, other: r2(v(14)), simplefin_assets: b, simplefin_liabilities: c, brokerage_retirement: ret, brokerage_taxable: tax };
  });

  // ---------------- derived answers
  get[K.categoryRules] = rules;
  get[K.flowRules] = [{ id: 1, created_at: start + 'T09:00:01', pattern: 'northwind', flow: 'income', applies_to: 'inflow', priority: 10, source: 'default', note: 'Payroll' }, { id: 2, created_at: start + 'T09:00:02', pattern: 'gift from', flow: 'income', applies_to: 'inflow', priority: 20, source: 'user', note: null }].slice(0, busy ? 2 : 1);
  const spent = (a: string, b: string) => r2(-data.ledger.filter((r) => r.flow === 'spending' && r.date >= a && r.date <= b).reduce((n, r) => n + r.net_amount, 0));
  const gross = r2(units.vti * accounts[1]!.positions[0]!.price), liquid = r2(6_420.18 + (sf ? BAL[21]! + BAL[25]! : 0) + gross * 0.75);
  for (const n of [1, 3, 6, 12]) { const hist = Array.from({ length: n }, (_, i) => { const m = addMonths(monthStart(today), i - n); return { period_start: m, total: spent(m, monthEnd(m)) }; }), avg = r2(hist.reduce((a, h) => a + h.total, 0) / n); get[burnKey(n)] = { liquid_assets: liquid, breakdown: { brokerage_cash: 6_420.18, simplefin_bank: sf ? BAL[21]! + BAL[25]! : 0, taxable_equity_gross: gross, taxable_bond_gross: 0, haircut_pct: 25, taxable_after_haircut: r2(gross * 0.75) }, monthly_burn: avg, monthly_burn_trimmed: null, monthly_net_saved: 0, runway_months: avg ? Math.round((liquid / avg) * 10) / 10 : null, runway_label: '', lookback_months: n, lookback_start_date: hist[0]!.period_start, lookback_end_date: monthEnd(hist.at(-1)!.period_start), monthly_history: hist, flags: [] }; }
  const occurrences = (q: Recurring): string[] => { const out: string[] = []; for (let m = monthStart(addMonths(today, -2)); m <= addDays(today, 90); m = addMonths(m, q.cadence === 'annual' ? 12 : 1)) { const d = addDays(m, q.day - 1); if (d >= today && d <= addDays(today, 90)) out.push(d); } return out; };
  const source = (q: Recurring) => (q.from === 'card' ? 'simplefin_cc' : 'simplefin_bank'), shown = RECURRING.filter((q) => q.cadence === 'monthly' && sf);
  const bills = shown.flatMap((q) => { const last = data.ledger.find((r) => r.description === q.text && r.amount < 0); return occurrences(q).map((d) => ({ merchant_label: q.label, predicted_date: d, predicted_amount: r2(-(last?.amount ?? -q.amount)), amount_min: q.amount, amount_max: r2(q.amount + (q.rise ?? 0)), amount_varies: false, source: source(q), confidence: 'high', cadence: 'monthly', last_actual_date: last?.date ?? today, last_actual_amount: r2(-(last?.amount ?? -q.amount)), count_of_observations: 12, overdue: false, merchant_key: q.label.toLowerCase(), charge_min: null, charge_max: null })); }).sort((a, b) => a.predicted_date.localeCompare(b.predicted_date));
  get[K.bills] = { as_of: today, days: 90, total_predicted: r2(bills.reduce((n, b) => n + b.predicted_amount, 0)), bills, ended: [] };
  const subs = sf ? RECURRING.filter((q) => q.sub).map((q) => { const rows = data.tx.filter((t) => t.description === q.text && t.amount < 0).slice(0, 6).reverse(), lastRow = rows.at(-1), mean = r2(rows.reduce((n, t) => n - t.amount, 0) / Math.max(1, rows.length)); return { merchant_key: q.label.toLowerCase() + '::' + Math.round(q.amount), label: q.label, cadence: 'monthly', is_variable: false, mean_amount: mean, amount_stddev: 0, count: rows.length, first_charge_date: rows[0]?.posted.slice(0, 10) ?? today, last_charge_date: lastRow?.posted.slice(0, 10) ?? today, next_expected_date: occurrences(q)[0] ?? null, confidence: 0.9, confidence_band: 'high', status: 'active', monthly_equivalent: mean, total_per_year: r2(mean * 12), recent_charges: rows.map((t) => ({ posted: t.posted.slice(0, 10), amount: r2(-t.amount) })), sample_transaction_ids: rows.map((t) => t.id), note: q.label === 'Spotify' ? 'Family plan' : '', note_key: q.label === 'Spotify' ? 'spotify::17' : null, charges_per_cycle: 1 }; }) : [];
  get[K.subscriptions] = { generated_at: today + 'T12:00:00Z', lookback_days: 400, total_per_year_sum: r2(subs.reduce((n, x) => n + x.total_per_year, 0)), monthly_equivalent_sum: r2(subs.reduce((n, x) => n + x.monthly_equivalent, 0)), count: subs.length, subscriptions: subs };
  get[K.cashDrag] = { holdings: [{ symbol: 'SPAXX', description: 'Fidelity Government Money Market', total_units: 7_232.23, total_value: 7_232.23, yield_pct: 4, annual_income: 289.29, in_accounts: ['Brokerage', 'ROTH IRA'], yield_as_of: addDays(today, -1), yield_source: 'live' }], alternatives: [{ symbol: 'FDRXX', name: 'Fidelity Cash Reserves', yield_pct: 4.1, category: 'government', min_investment: null, yield_source: 'live', yield_as_of: addDays(today, -1) }, { symbol: 'HYSA_BENCHMARK', name: 'HYSA', yield_pct: 4.4, category: 'bank', min_investment: null, yield_source: 'static', yield_as_of: addDays(today, -1) }], best_alternative_symbol: 'FDRXX', total_cash_value: 7_232.23, total_current_annual_income: 289.29, total_potential_annual_income: 296.52, total_foregone_per_year: 7.23, equity_baseline_pct: 10, equity_potential_annual_income: 723.22, equity_foregone_per_year: 433.93 };
  get[K.connections] = [{ id: 'c1', brokerage_name: 'Fidelity', disabled: false, created_at: start + 'T00:00:00', updated_at: today + 'T06:00:00', account_count: 5, delayed: false }];
  get[K.stats] = { snapshot_count: days.length * 5, earliest_snapshot: start, latest_snapshot: today, activity_count: acts.length, simplefin_transaction_count: tx.length, account_count: 5, simplefin_account_count: sf ? 4 : 0, manual_asset_count: 2, last_synced: today + 'T06:00:10', simplefin_last_success: sf ? today + 'T15:10:00' : null, simplefin_last_attempt: sf ? today + 'T15:10:00' : null, simplefin_last_attempt_label: 'Nightly', simplefin_last_attempt_ok: sf ? true : null, simplefin_last_error: null, simplefin_stale: false };
  const by = { cash: 7_232.23, equity: 0, bond: 0, other: 0 } as Record<string, number>; for (const a of accounts) for (const p of a.positions) if (!p.cash_equivalent) by[p.category] = by[p.category]! + p.units * p.price;
  get[K.projection] = { starting_value: r2(Object.values(by).reduce((a, b) => a + b, 0)), starting_allocation: Object.fromEntries(Object.entries(by).map(([k, v]) => [k, r2(v)])), scenarios: ([['Conservative', 0.05, 0.03, 0.025], ['Base', 0.07, 0.04, 0.03], ['Optimistic', 0.1, 0.05, 0.035]] as const).map(([label, equity_return, bond_return, cash_yield]) => ({ label, equity_return, bond_return, cash_yield, points: [] })) };
  for (const w of growthWindows(today, start)) {
    const n = daysBetween(w.start, w.end), val = (d: string) => accounts.filter((a) => !a.archived).reduce((t, a) => t + (value[a.id]!(d) ?? 0), 0), a0 = val(w.start), a1 = val(w.end), px0 = trading(w.start), px1 = trading(w.end < today ? w.end : closeBefore);
    const app = r2(units.vti * (price('VTI', px1) - price('VTI', px0)) + units.vxus * (price('VXUS', px1) - price('VXUS', px0)) + units.fxaix * (price('FXAIX', px1) - price('FXAIX', px0)) + units.plan * (price('NH2042123', px1) - price('NH2042123', px0)));
    const g = { start_date: w.start, end_date: w.end, start_value: r2(a0), end_value: r2(a1), net_contributions: r2(n * 27), contributions_in: r2(n * 27), withdrawals_out: 0, dividend_income: r2(n * 2.3), fees: 0, appreciation: app, activity_counts: {}, by_year: [] }; get[growthKey(w.start, w.end)] = g;
    if (w.kind === 'ytd' || w.kind === '12mo') for (const a of accounts.filter((x) => !x.archived)) get[growthKey(w.start, w.end, a.id)] = { ...g, dividend_income: r2(g.dividend_income / 4), appreciation: r2(g.appreciation / 4), by_year: [] };
  }
  if (o.lag) {
    const old = make({ ...o, lag: undefined, today: sessionBefore(px), at: '21:00' }).get;
    if (o.lag !== 'detail') get[K[o.lag]] = old[K[o.lag]];
    else for (const s of ['VTI', 'VXUS']) { const q = old[tickerKey(s)]; if (!q || !get[tickerKey(s)]) continue; get[tickerKey(s)] = { ...get[tickerKey(s)], open: q.open, day_high: q.day_high, day_low: q.day_low, intraday: q.intraday }; for (const r of ['1d', '7d']) get[historyKey(s, r)] = old[historyKey(s, r)]; }
  }
  return data;
}
/** A server on made-up data. */
export const makeServer = (o: MakeOptions = {}): FinanceServer => new FinanceServer(make(o));
