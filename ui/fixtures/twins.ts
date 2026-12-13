/**
 * The awkward household: everything twice. Ids are the API's own, so they differ; names, days, amounts and symbols do not. Whatever
 * the model or a screen goes by must still tell the two apart, or a list breaks and a link opens the wrong one.
 */
import { addDays } from '../packages/data/src/format';
import { K, type FinanceData } from '../packages/data/src/keys';

type Row = any;
const again = <X>(xs: X[] | undefined, f: (x: X, i: number) => Partial<X> | null): X[] => [...(xs ?? []), ...(xs ?? []).flatMap((x, i) => { const d = f(x, i); return d ? [{ ...structuredClone(x), ...d }] : []; })];
const A = 100, S = 100;

/** Doubles a household in place. */
export function twins(d: FinanceData): FinanceData {
  const g = d.get, series = d.series, day = d.today;
  // accounts, and the same symbol twice in one of them
  for (const a of g[K.accounts] as Row[]) if (a.positions[0] && !a.archived) a.positions = [...a.positions, { ...a.positions[0], id: a.positions[0].id + 900, units: 3, value: 3 * a.positions[0].price }];
  const accounts = (g[K.accounts] as Row[]).map((a) => a.id);
  g[K.accounts] = again(g[K.accounts] as Row[], (a) => ({ id: a.id + A, snaptrade_id: 'twin' + a.id, positions: a.positions.map((p: Row) => ({ ...p, id: p.id + 500 })) }));
  for (const id of accounts) if (series['networth_' + id]) series['networth_' + (id + A)] = structuredClone(series['networth_' + id]!);
  g[K.accountsChange] = again(g[K.accountsChange] as Row[], (x) => ({ account_id: x.account_id + A }));
  if (g[K.intraday]) { const x = g[K.intraday]; g[K.intraday] = { ...x, by_account: again(x.by_account as Row[], (a) => ({ account_id: a.account_id + A })) }; }
  // banks and cards
  const banks = (g[K.sfAccounts] as Row[]).map((a) => a.id);
  g[K.sfAccounts] = again(g[K.sfAccounts] as Row[], (a) => ({ id: a.id + S }));
  for (const id of banks) if (series['sfhist_' + id]) series['sfhist_' + (id + S)] = structuredClone(series['sfhist_' + id]!);
  g[K.sfAccountsChange] = again(g[K.sfAccountsChange] as Row[], (x) => ({ account_id: x.account_id + S }));
  g[K.duplicates] = again(g[K.duplicates] as Row[], (x) => ({ suggested_keep: x.suggested_keep + S, suggested_archive: x.suggested_archive.map((i: number) => i + S), accounts: x.accounts.map((a: Row) => ({ ...a, account_id: a.account_id + S })) }));
  g[K.connections] = again(g[K.connections] as Row[], (x) => ({ id: x.id + '-twin' }));
  // rows: the same charge on the same day, on the same account and on its twin
  const T = 1_000_000, led = new Map(d.ledger.map((r: Row) => [r.key, r])), tx: Row[] = [], rows: Row[] = [], acts: Row[] = [];
  d.tx.forEach((t: Row, i) => { if (i % 9) return; const id = t.id + T, account_id = i % 18 ? t.account_id : t.account_id + S, r = led.get('simplefin:' + t.id); tx.push({ ...t, id, account_id }); if (r) rows.push({ ...r, key: 'simplefin:' + id, row_id: id, account_id, pair_id: r.pair_id ? r.pair_id + '-twin' : null }); });
  d.activities.forEach((a: Row, i) => { if (i % 5) return; const id = a.id + T, account_id = i % 10 ? a.account_id : a.account_id + A, r = led.get('brokerage:' + a.id); acts.push({ ...a, id, account_id }); if (r) rows.push({ ...r, key: 'brokerage:' + id, row_id: id, account_id }); });
  d.tx = [...d.tx, ...tx].sort((a, b) => (a.posted < b.posted ? 1 : a.posted > b.posted ? -1 : b.id - a.id));
  d.activities = [...d.activities, ...acts].sort((a, b) => (a.trade_date < b.trade_date ? 1 : a.trade_date > b.trade_date ? -1 : b.id - a.id));
  d.ledger = [...d.ledger, ...rows].sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : Math.abs(b.amount) - Math.abs(a.amount) || (a.key < b.key ? -1 : 1)));
  // what recurs: the same line twice, a third one at another price, and two that ended
  if (g[K.bills]) g[K.bills] = { ...g[K.bills], bills: [...g[K.bills].bills, ...structuredClone(g[K.bills].bills), ...g[K.bills].bills.map((b: Row) => ({ ...b, last_actual_amount: b.last_actual_amount + 0.2, predicted_amount: b.predicted_amount + 0.2 }))] };
  if (g[K.subscriptions]) {
    const was: Row[] = g[K.subscriptions].subscriptions;
    g[K.subscriptions] = {
      ...g[K.subscriptions],
      subscriptions: [...was, ...was.map((s) => ({ ...s, merchant_key: s.merchant_key + '::twin', note: 'Wagon and Wagon', note_key: s.merchant_key + '::twin' })), ...was.map((s) => ({ ...s, merchant_key: s.merchant_key + '::TWIN' })), ...was.flatMap((s) => [1, 2].map((n) => ({ ...s, merchant_key: `${s.merchant_key}::old ${n % 2 ? '' : '-'}`, status: 'inactive', last_charge_date: addDays(day, -200) })))],
    };
  }
  // things kept by hand, and rules that say the same
  g[K.assets] = again(g[K.assets] as Row[], (a) => ({ id: a.id + 10, created_at: '2025-01-01T00:00:00' }));
  g[K.categoryRules] = again(g[K.categoryRules] as Row[], (r) => ({ id: r.id + 500 }));
  g[K.flowRules] = again(g[K.flowRules] as Row[], (r) => ({ id: r.id + 500 }));
  if (g[K.cashDrag]) g[K.cashDrag] = { ...g[K.cashDrag], alternatives: again(g[K.cashDrag].alternatives as Row[], () => ({})) };
  // a feed that gives the last point of a chart twice
  for (const k of Object.keys(g)) if (/^\/ticker\/[^/]+\/history/.test(k) && Array.isArray(g[k]?.points) && g[k].points.length) g[k] = { ...g[k], points: [...g[k].points, { ...g[k].points.at(-1) }] };
  g[K.hints] = { batch: [{ category: 'kids', pattern: 'puddle' }, { category: 'pets', pattern: 'puddle' }], recurring: [{ rx: '^Netflix', name: 'Netflix' }, { rx: '^Spotify', name: 'Netflix' }] };
  return d;
}
