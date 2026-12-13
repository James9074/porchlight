/** Recurring, month by month: what was paid, what is due, what comes in. Past days come from posted rows, the rest from the prediction stream. */
import { accountName, aheadEvents, billList, coverage, distinct, registerMeasures, spending, subscriptionList, addDays, type AheadAccount, type BillItem, type Measure, type MockServer, type SubItem, type Term } from '@fm/data';
import { cat, eventCat, type Family } from '../../lib/cats';
import { eventNode, billsAhead, legsLabel } from '../../lib/upcoming';
import type { GlyphName } from '../../glyph/glyphs';
import { fmtDate, money } from '../../lib/fmt';
import { isSweepFund } from '../../lib/symbol';
const r2 = (n: number) => Math.round(n * 100) / 100;
/** paid · paid, but not the usual amount · still to come · date passed, feed behind · date passed, feed caught up, nothing there. */
export type State = 'paid' | 'differs' | 'due' | 'waiting' | 'missing' | 'mark';
export type Kind = 'bill' | 'sub' | 'card' | 'pay' | 'interest' | 'dividend' | 'yearly';
export interface Entry {
  id: string; date: string; title: string; detail: string; kind: Kind; state: State;
  /** Signed; null = no money moves. */ amount: number | null; /** Money leaves or reaches cash that day; false = it lands on a card. */ cash: boolean; est: boolean; varies: boolean; was: number | null;
  account: AheadAccount | null; accountLabel: string; node: string | null; glyph: GlyphName; family: Family; person: boolean; inferred: boolean;
  /** Pays a card whose charges already count: never in a total. */ pays: boolean; /** Paychecks: where the parts land. */ split: string; ref: { bill?: string; sub?: string; tx?: string; card?: string };
}
/** First and last month the calendar can show. */
export function span(s: MockServer): { first: string; last: string } { const full = spending(s).months().filter((m) => m.complete || m.status === 'provisional'); return { first: full[0]?.month ?? s.today.slice(0, 7), last: addDays(s.today, 88).slice(0, 7) > s.today.slice(0, 7) ? shift(addDays(s.today, 90).slice(0, 7), -1) : s.today.slice(0, 7) }; }
export function shift(m: string, n: number): string { const d = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7) - 1 + n, 1)); return d.toISOString().slice(0, 7); }
const near = (a: number, b: number) => Math.abs(a - b) <= Math.max(.5, b * .3);
const acc = (s: MockServer, a: AheadAccount | null): string => (a ? accountName(s, a.key).short : '');
/** Posted charges of one bill: only the rows that look like the bill, not other buys from the same shop. */
export function billRows(s: MockServer, b: BillItem, range = '12m') {
  return spending(s).rows({ merchant: b.merchantKey, range: range === 'all' ? { start: '2000-01-01', end: s.today } : range }).filter((r) => r.out > 0 && (b.range ? r.out >= b.range.min * .85 && r.out <= b.range.max * 1.15 : near(r.out, b.amount) || near(r.out, b.lastAmount)));
}
export const subNode = (x: SubItem): string => x.category ?? 'subscriptions';
const cache = new WeakMap<MockServer, { v: number; m: Map<string, Entry[]> }>();
export function entries(s: MockServer, month: string): Entry[] {
  let c = cache.get(s); if (!c || c.v !== s.version) cache.set(s, (c = { v: s.version, m: new Map() }));
  const hit = c.m.get(month); if (hit) return hit;
  const out: Entry[] = [], today = s.today, mk = (e: Partial<Entry> & Pick<Entry, 'id' | 'date' | 'title' | 'kind' | 'state' | 'amount' | 'glyph' | 'family'>): Entry => ({ detail: '', cash: true, est: false, varies: false, was: null, account: null, accountLabel: '', node: null, person: false, inferred: false, pays: false, split: '', ref: {}, ...e });
  if (s.mode === 'empty') return out;
  const bills = billList(s), subs = subscriptionList(s), billOf = new Map(bills.map((b) => [b.id, b]));
  // ---- still to come, or late
  for (const e of aheadEvents(s)) {
    if (!e.date.startsWith(month)) continue;
    const kind: Kind = e.kind === 'subscription' ? 'sub' : e.kind === 'card-payment' ? 'card' : e.kind === 'payday' ? 'pay' : (e.kind as Kind);
    const node = eventNode(s, e), look = e.kind === 'yearly' ? { glyph: 'calendar' as GlyphName, family: 'money' as Family } : eventCat(e, node), b = e.ref.bill ? billOf.get(e.ref.bill) : undefined, occ = b?.occurrences.find((o) => o.date === e.date);
    out.push(mk({ id: e.id, date: e.date, title: e.title, detail: e.detail, kind, state: e.kind === 'yearly' || e.amount == null ? 'mark' : occ?.state === 'overdue' ? 'missing' : e.awaiting ? 'waiting' : 'due', amount: e.amount, cash: e.cash, est: e.certainty === 'estimated', varies: !!e.range || (b ? !b.steady : false), account: e.account, accountLabel: acc(s, e.account), node, ...look, person: e.person, inferred: e.inferred, pays: e.kind === 'card-payment' && !e.ref.bill, split: e.kind === 'payday' ? legsLabel(e) : '', ref: { bill: e.ref.bill, sub: e.ref.subscription, card: e.kind === 'card-payment' && !e.ref.bill ? e.ref.card : undefined, tx: e.kind === 'yearly' ? e.ref.ledger : undefined } }));
  }
  // ---- posted
  if (month <= today.slice(0, 7)) {
    const sp = spending(s), seen = new Set<string>();
    for (const x of [...subs.active, ...subs.other]) {
      if (x.status !== 'active' && bills.some((b) => b.merchantKey === x.merchantKey && !b.subscriptionId)) continue;
      x.charges.forEach((ch, i) => {
        if (!ch.date.startsWith(month) || ch.date > today) return; const k = x.name + ch.date + ch.amount; if (x.status !== 'active' && seen.has(k)) return; seen.add(k); // an ended line repeats what the one that followed it has
        const prev = x.charges[i - 1]?.amount ?? null, diff = prev !== null && Math.abs(ch.amount - prev) >= .5 && Math.abs(ch.amount - prev) / prev >= .02, n = subNode(x), look = cat(n);
        out.push(mk({ id: `paid:${x.id}:${ch.date}:${i}`, date: ch.date, title: x.name, detail: x.detail, kind: 'sub', state: diff ? 'differs' : 'paid', amount: -ch.amount, cash: x.account?.kind !== 'card', was: diff ? prev : null, account: x.account, accountLabel: acc(s, x.account), node: n, glyph: look.open ? 'subs' : look.glyph, family: look.open ? 'fun' : look.family, inferred: x.inferred, ref: { sub: x.id } }));
      });
    }
    const paid = new Set<string>(); // two bills of one merchant: a payment is one line
    for (const b of bills) {
      if (b.subscriptionId || b.minor) continue;
      const rows = billRows(s, b, 'all').filter((r) => r.month === month && !paid.has(r.key)), all = billRows(s, b, 'all');
      for (const r of rows) { paid.add(r.key); const i = all.indexOf(r), prev = all[i + 1]?.out ?? null, diff = b.steady && !b.cardPayment && !b.range && prev !== null && Math.abs(r.out - prev) >= .5 && Math.abs(r.out - prev) / prev >= .02, look = cat(r.node); out.push(mk({ id: `paid:${r.key}`, date: r.date, title: b.name, detail: b.detail, kind: b.cardPayment ? 'card' : 'bill', state: diff ? 'differs' : 'paid', amount: -r.out, cash: !b.onCard, was: diff ? prev : null, varies: !b.steady, account: b.account, accountLabel: acc(s, b.account), node: r.node, glyph: look.open ? 'calendar' : look.glyph, family: look.open ? 'money' : look.family, ref: { bill: b.id, tx: r.key } })); }
    }
    for (const r of sp.inRange(month)) {
      if (r.duplicate) continue;
      if (r.flow === 'investment_income' && r.amount >= 1) out.push(mk({ id: r.key, date: r.date, title: isSweepFund(s, r.merchant) ? 'Interest' : r.merchant, kind: isSweepFund(s, r.merchant) ? 'interest' : 'dividend', state: 'paid', amount: r.amount, accountLabel: accountName(s, r.account).short, glyph: 'sprout', family: 'money', ref: { tx: r.key } }));
      else if (r.flow === 'transfer' && r.amount < 0 && /-card-payment$/.test(r.merchantKey) && !(r.source === 'simplefin' && !/AUTOMATIC|AUTOPAY/i.test(r.raw))) out.push(mk({ id: r.key, date: r.date, title: r.merchant.replace(/ payment$/i, ''), kind: 'card', state: 'paid', pays: !bills.some((b) => b.cardPayment && b.merchantKey === r.merchantKey), amount: r.amount, accountLabel: accountName(s, r.account).short, glyph: 'card', family: 'money', ref: { tx: r.key } }));
    }
    for (const p of sp.paychecks(month)) out.push(mk({ id: 'pay:' + p.date, date: p.date, title: 'Paycheck', kind: 'pay', state: 'paid', amount: p.cash, accountLabel: accountName(s, p.parts[0]!.account).short, split: (() => { const c = p.parts.filter((x) => !/401/.test(accountName(s, x.account).short)); return c.length > 1 ? c.map((x) => `${accountName(s, x.account).short} ${money(x.amount)}`).join(' · ') : ''; })(), glyph: 'income', family: 'money', ref: { tx: p.parts[0]!.key } }));
  }
  out.sort((a, b) => a.date.localeCompare(b.date) || Math.abs(b.amount ?? 0) - Math.abs(a.amount ?? 0));
  const list = distinct(out); c.m.set(month, list); return list;
}
export interface DaySum { out: number; in: number; /** Payments of tracked cards, outside `out`. */ pays: number; /** Dividends that buy more of the fund. */ kept: number; est: boolean; entries: Entry[] }
/** Counts for a day's figure: money that moves or is charged; ghosts do not. */
export const counts = (e: Entry): boolean => e.amount != null && e.state !== 'mark';
export function byDate(es: readonly Entry[]): Map<string, DaySum> {
  const m = new Map<string, DaySum>();
  for (const e of es) { const d = m.get(e.date) ?? { out: 0, in: 0, pays: 0, kept: 0, est: false, entries: [] }; d.entries.push(e); if (counts(e)) { if (e.amount! < 0) { if (e.pays) d.pays = r2(d.pays - e.amount!); else d.out = r2(d.out - e.amount!); } else if (e.kind === 'dividend') d.kept = r2(d.kept + e.amount!); else d.in = r2(d.in + e.amount!); if (e.est && !e.pays) d.est = true; } m.set(e.date, d); }
  return m;
}
/** Counts as spending: a bill, a subscription, or the payment of a card that is not tracked. */
const bill = (e: Entry): boolean => e.kind === 'bill' || e.kind === 'sub' || (e.kind === 'card' && !e.pays);
export interface MonthSum { left: number; leftCount: number; paid: number; paidCount: number; cards: number; income: number; incomeLeft: number; waiting: number }
export function monthSum(s: MockServer, month: string): MonthSum {
  const es = entries(s, month), b = billsAhead(s, month, 0), run = month >= s.today.slice(0, 7), paid = es.filter((e) => bill(e) && (e.state === 'paid' || e.state === 'differs'));
  const inc = es.filter((e) => ((e.kind === 'pay' && e.cash) || e.kind === 'interest') && e.amount! > 0);
  return { left: run ? b.total : 0, leftCount: run ? b.count : 0, paid: r2(paid.reduce((a, e) => a - e.amount!, 0)), paidCount: paid.length, cards: r2(es.filter((e) => e.pays && e.state !== 'waiting').reduce((a, e) => a - (e.amount ?? 0), 0)), income: r2(inc.filter((e) => e.state === 'paid').reduce((a, e) => a + e.amount!, 0)), incomeLeft: r2(inc.filter((e) => e.state === 'due').reduce((a, e) => a + e.amount!, 0)), waiting: es.filter((e) => e.state === 'waiting').length };
}
/** A cash account's balance, event by event, over the next month: the same flows `coverage` adds up. */
export function balanceLine(s: MockServer, key: string, days = 30): { points: { date: string; balance: number; title: string; amount: number }[]; end: number } {
  const cov = coverage(s, { days }), a = cov.accounts.find((x) => x.account.key === key); if (!a) return { points: [], end: 0 };
  const ev: { date: string; amount: number; title: string }[] = [];
  for (const e of aheadEvents(s)) {
    if (e.kind === 'payday') { for (const l of e.legs) if (l.account.key === key && l.spendable && l.date <= cov.through) ev.push({ date: l.date < s.today ? s.today : l.date, amount: l.amount, title: 'Paycheck' }); }
    else if ((e.kind === 'bill' || e.kind === 'subscription' || e.kind === 'card-payment') && e.cash && !e.awaiting && e.account?.key === key && e.amount != null && e.date <= cov.through) ev.push({ date: e.date, amount: e.amount, title: e.title });
  }
  ev.sort((x, y) => x.date.localeCompare(y.date) || x.amount - y.amount);
  let b = a.balance; const points = [{ date: s.today, balance: b, title: 'Now', amount: 0 }];
  for (const e of ev) { b = r2(b + e.amount); points.push({ date: e.date, balance: b, title: e.title, amount: e.amount }); }
  return { points, end: b };
}

// ---- measures
const t = (label: string, value: number, op: Term['op'] = '+', measureId?: string): Term => ({ label, value: op === '−' ? Math.abs(value) : value, op, unit: 'usd', measureId });
const lazy = (o: Omit<Measure, 'value' | 'terms' | 'unit'>, value: () => number | null, terms: () => Term[]): Measure => ({ ...o, unit: 'usd' as const, get value() { return value(); }, get terms() { return terms(); } }) as Measure;
const top = (xs: { label: string; v: number }[], n = 6): Term[] => { const s = [...xs].sort((a, b) => b.v - a.v), rest = r2(s.slice(n).reduce((a, x) => a + x.v, 0)); return [...s.slice(0, n).map((x) => t(x.label, x.v)), ...(s.length > n ? [t(`${s.length - n} others`, rest)] : [])]; };
registerMeasures((s: MockServer): Measure[] => {
  if (s.mode === 'empty') return [];
  const out: Measure[] = [], run = s.today.slice(0, 7), { first, last } = span(s);
  for (let m = first; m <= last; m = shift(m, 1)) {
    const name = fmtDate(m + '-01', 'mylong'), src = ['/upcoming-bills', '/simplefin/subscriptions', '/cashflow/ledger'];
    if (m >= run) out.push(lazy({ id: `rec.left.${m}`, label: m === run ? 'Left to pay' : `Known bills, ${name}`, basis: 'Bills and subscriptions; payments of tracked cards left out', asOf: s.today, estimate: true, source: src }, () => monthSum(s, m).left, () => top(entries(s, m).filter((e) => bill(e) && e.state === 'due' && e.date >= s.today).map((e) => ({ label: e.title, v: -e.amount! })))));
    if (m <= run) out.push(lazy({ id: `rec.paid.${m}`, label: `Paid, ${name}`, basis: 'Bills and subscriptions that posted', asOf: s.today, source: src }, () => monthSum(s, m).paid, () => top(entries(s, m).filter((e) => bill(e) && (e.state === 'paid' || e.state === 'differs')).map((e) => ({ label: e.title, v: -e.amount! })))));
    out.push(lazy({ id: `rec.in.${m}`, label: `Coming in, ${name}`, basis: m >= run ? 'Paychecks and interest, estimated' : 'Paychecks and interest', asOf: s.today, estimate: m >= run, source: ['/cashflow/ledger', '/cash-drag'] }, () => { const x = monthSum(s, m); return m >= run ? x.incomeLeft : x.income; }, () => entries(s, m).filter((e) => (e.kind === 'pay' || e.kind === 'interest') && e.state === (m >= run ? 'due' : 'paid')).map((e) => t(`${e.title}, ${fmtDate(e.date)}`, e.amount!))));
  }
  const L = () => subscriptionList(s), src = ['/simplefin/subscriptions'];
  out.push(lazy({ id: 'subs.month', label: 'Subscriptions a month', basis: `Last charge of each, ${L().count} lines`, asOf: s.today, source: src }, () => L().monthly, () => top(L().active.map((x) => ({ label: x.name, v: x.monthly })))));
  out.push(lazy({ id: 'subs.year', label: 'Subscriptions a year', basis: 'Twelve months at the last charge', asOf: s.today, source: src }, () => L().annual, () => [{ label: 'A month', value: L().monthly, op: '+', unit: 'usd', measureId: 'subs.month' }, { label: 'Months', value: 12, op: '×', unit: 'shares' }]));
  const C = () => coverage(s);
  out.push(lazy({ id: 'cov.leaving', label: 'Leaving in 30 days', basis: 'Bills from cash and cards owed, each once', asOf: s.today, estimate: true, source: ['/upcoming-bills', '/simplefin/accounts'] }, () => C().leaving, () => [t('Bills from cash', C().bills.fromCash), ...(C().bills.awaiting ? [t('Not in yet', C().bills.awaiting)] : []), t('Cards owed', C().cardsOwed, '+', 'cards.owedNow')]));
  out.push(lazy({ id: 'cov.hand', label: 'Cards paid by hand', basis: 'No payment is dated; what is owed now', asOf: s.today, source: ['/simplefin/accounts'] }, () => C().checking?.owed ?? 0, () => (C().checking?.cards ?? []).map((x) => t(x.label, x.owed))));
  return out;
});
