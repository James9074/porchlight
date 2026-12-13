/** The API on made-up data, as a `fetch`: the same answers, ids and side effects as backend/app/api/routes.py, plus ways to misbehave. */
import { categoryText, compileRules, ruleOf, ruleOrder } from '../packages/data/src/categorize';
import { K } from '../packages/data/src/keys';
import type { FinanceData } from '../packages/data/src/keys';
import { make, type MakeOptions } from './make';

export interface Call { method: string; path: string; body: any; key?: string; born?: string }
type Hold = { release: () => void; promise: Promise<void> };
const json = (status: number, body: unknown, headers: Record<string, string> = {}) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const COUNTS = new Set(['income', 'investment_income', 'spending', 'fees']);

export class FakeApi {
  data: FinanceData;
  calls: Call[] = [];
  /** Network down. */
  offline = false;
  signedOut = false;
  /** Fails matching requests: status 0 means no answer. `times` left counts down. */
  faults: { match: RegExp; status: number; detail?: string; times: number; /** Does the work, then loses the answer. */ after?: boolean }[] = [];
  private holds: { match: RegExp; hold: Hold; taken: boolean }[] = [];
  private nextId = 5000;
  /** Forecast rows of ended bills. */
  private over: any[] = [];
  /** Ids the way SQLite gives them without AUTOINCREMENT: one more than the highest there is, so the id of a deleted newest row is given away again. */
  reuseIds = false;
  /** Answers by Idempotency-Key. */
  private receipts = new Map<string, { path: string; status: number; body: any; gone?: boolean }>();
  private made = 0;
  /** Ledger as the classifier leaves it without flow rules made here. */
  private base: any[];
  ledgerLimit = Infinity; txLimit = Infinity;
  constructor(o: MakeOptions | FinanceData = {}) { this.data = 'get' in o ? o : make(o); this.base = structuredClone(this.data.ledger); }

  /** Writes only, as "METHOD path". */
  get writes(): string[] { return this.calls.filter((c) => c.method !== 'GET' && c.path !== '/projection').map((c) => `${c.method} ${c.path}`); }
  count(rx: RegExp): number { return this.calls.filter((c) => rx.test(`${c.method} ${c.path}`)).length; }
  fail(match: RegExp, status: number, o: { detail?: string; times?: number; after?: boolean } = {}): void { this.faults.push({ match, status, detail: o.detail, times: o.times ?? 1, after: o.after }); }
  /** The next matching request is answered (with the data of that moment) only when released. */
  hold(match: RegExp): () => void { let release!: () => void; const promise = new Promise<void>((r) => { release = r; }); this.holds.push({ match, hold: { release, promise }, taken: false }); return release; }

  fetch = async (url: any, init: any = {}): Promise<Response> => {
    const method = init.method ?? 'GET', path = String(url).replace(/^\/api/, ''), body = init.body ? JSON.parse(init.body) : undefined;
    const key = init.headers?.['Idempotency-Key'], born = init.headers?.['X-Created-At'];
    this.calls.push({ method, path, body, ...(key ? { key } : {}), ...(born ? { born } : {}) });
    await Promise.resolve();
    if (this.offline) throw new TypeError('Failed to fetch');
    if (this.signedOut) return json(401, { detail: 'Not authenticated' });
    const name = `${method} ${path}`, f = this.faults.find((x) => x.times > 0 && x.match.test(name));
    let out: Response | null = null;
    if (f) { f.times--; if (f.after) await this.once(method, path, body, key, born); if (f.status === 0) throw new TypeError('Failed to fetch'); out = json(f.status, f.detail === undefined ? undefined : { detail: f.detail }); if (f.detail === undefined) out = new Response('', { status: f.status }); }
    const res = out ?? (await this.once(method, path, body, key, born)), h = this.holds.find((x) => !x.taken && x.match.test(name));
    if (h) { h.taken = true; await h.hold.promise; if (this.offline) throw new TypeError('Failed to fetch'); }
    return res;
  };

  /** A request the server has answered before is answered the same, and not carried out again. */
  private async once(method: string, path: string, body: any, key: string | undefined, born: string | undefined): Promise<Response> {
    const had = key ? this.receipts.get(key) : undefined;
    if (had?.gone) return json(410, { detail: 'It was removed since' });
    if (method !== 'GET' && had && had.status === 204) return had.path === `${method} ${path}` ? json(204, null, { 'X-Replayed': '1' }) : json(422, { detail: 'Idempotency-Key was used for another request' });
    if (had) return had.path === path ? json(had.status, had.body, { 'X-Replayed': '1' }) : json(422, { detail: 'Idempotency-Key was used for another request' });
    const about = born ? this.rowAt(path) : undefined; if (about && about.created_at && about.created_at !== born) return json(404, { detail: 'Not found' });
    const r = this.answer(method, path, body);
    if (method === 'DELETE' && r.ok) { const kind = path.replace(/\/\d+$/, ''), n = Number(path.split('/').at(-1)); for (const x of this.receipts.values()) if (x.body?.id === n && (x.path === kind)) x.gone = true; }
    if (key && r.status === 204) this.receipts.set(key, { path: `${method} ${path}`, status: 204, body: null });
    if (key && r.ok && r.status !== 204) this.receipts.set(key, { path, status: r.status, body: await r.clone().json() });
    return r;
  }
  /** The row a path is about. */
  private rowAt(path: string): any {
    const m = /^\/(simplefin\/category-rules|flow-rules|manual-assets)\/(\d+)/.exec(path); if (!m) return undefined;
    const g = this.data.get, rows: any[] = g[m[1] === 'flow-rules' ? K.flowRules : m[1] === 'manual-assets' ? K.assets : K.categoryRules];
    return rows.find((x) => x.id === Number(m[2]));
  }
  private id(rows: readonly { id: number }[]): number { return this.reuseIds ? Math.max(0, ...rows.map((x) => x.id)) + 1 : this.nextId++; }
  /** Later than every age on file, and later each time. */
  private stamp(given?: string | null): string { return given ?? new Date(Date.parse(this.data.today + 'T12:00:00Z') + ++this.made * 1000).toISOString().slice(0, -1) + '000'; }
  private ledger(): any[] {
    const payee = new Map(this.data.tx.map((t) => [t.id, t.payee])), acts = new Map(this.data.activities.map((a) => [a.id, a])), cat = new Map(this.data.tx.map((t) => [t.id, t.category]));
    const mine = (this.data.get[K.flowRules] as any[]).filter((r) => r.made).sort(ruleOrder).map((r) => ({ ...r, rx: new RegExp(r.pattern, 'i') }));
    return this.base.map((r0) => {
      const r = { ...r0 }, prefeed = r.key.endsWith(':prefeed');
      if (r.source === 'simplefin' && !prefeed) r.type_or_category = cat.get(r.row_id) ?? '';
      const pair = r.source === 'brokerage' ? acts.get(r.row_id)?.transfer_pair_id ?? null : r.pair_id;
      if (pair !== r0.pair_id) return { ...r, pair_id: pair, flow: 'transfer', reason: 'paired', net_amount: 0, bucket: null, counts_toward_net: false };
      if (pair || prefeed || r.reason.startsWith('duplicate_of') || r.reason === 'rollover') return r;
      const text = r.source === 'simplefin' ? `${payee.get(r.row_id) ?? ''} ${r.description}` : r.description;
      const rule = mine.find((x) => x.rx.test(text) && (x.applies_to === 'any' || (x.applies_to === 'inflow') === r.amount > 0) && !(r.amount <= 0 && /income/.test(x.flow)));
      return rule ? { ...r, flow: rule.flow, net_amount: COUNTS.has(rule.flow) ? r.amount : 0, bucket: null, reason: 'user_rule:' + rule.flow, counts_toward_net: COUNTS.has(rule.flow) } : r;
    });
  }
  private categorizeRows(ids: number[]): any[] { const rules = compileRules(this.data.get[K.categoryRules]), want = new Set(ids), out: any[] = []; if (rules.length) for (const t of this.data.tx) if (want.has(t.id) && !t.category_manual) { const c = ruleOf(rules, categoryText(t), t.amount)?.category ?? null, was = t.category ?? null; if (c !== was) { t.category = c; out.push({ id: t.id, was, category: c }); } } return out; }
  private categorize(): number { const rules = compileRules(this.data.get[K.categoryRules]); let n = 0; if (rules.length) for (const t of this.data.tx) if (!t.category_manual) { const c = ruleOf(rules, categoryText(t), t.amount)?.category ?? null; if (c !== (t.category ?? null)) { t.category = c; n++; } } return n; }

  private answer(method: string, path: string, body: any): Response {
    const u = new URL('http://x' + path), p = u.pathname, q = u.searchParams, g = this.data.get, seg = p.split('/').slice(1), id = (n: number) => Number(seg[n]);
    const inside = (d: string) => (!q.get('start') || d >= q.get('start')!) && (!q.get('end') || d <= q.get('end')!);
    const row = (key: string, i: number) => (g[key] as any[]).find((x) => x.id === i);
    if (method === 'GET') {
      if (p === '/networth') { const a = q.get('account_id'); return json(200, (a ? this.data.series['networth_' + a] ?? [] : this.data.networth).filter((r: any) => inside(r.date))); }
      if (/^\/simplefin\/accounts\/\d+\/history$/.test(p)) return json(200, this.data.series['sfhist_' + seg[2]] ?? []);
      if (p === '/cashflow/ledger') { const lim = Math.min(Number(q.get('limit')), this.ledgerLimit), rows = this.ledger().filter((r) => inside(r.date)).sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0)); return json(200, { rows: rows.slice(0, lim), total_rows: rows.length, truncated: rows.length > lim }); }
      if (p === '/simplefin/transactions') { const lim = Math.min(Number(q.get('limit')), this.txLimit); return json(200, this.data.tx.filter((t) => inside(t.posted.slice(0, 10))).sort((a, b) => (a.posted < b.posted ? 1 : -1)).slice(0, lim)); }
      if (p === '/activities') return json(200, this.data.activities.filter((a) => inside(a.trade_date)).slice(0, Number(q.get('limit'))));
      if (p === K.hints) return json(200, g[p] ?? {});
      return g[path] === undefined ? json(404, { detail: 'Not found' }) : json(200, g[path]);
    }
    if (p === '/projection') return g[K.projection] ? json(200, g[K.projection]) : json(500, { detail: 'x' });
    if (p === '/sync' || p === '/simplefin/sync') { if (p !== '/sync') g[K.stats] = { ...g[K.stats], simplefin_last_attempt: this.data.today + 'T18:59:00' }; return json(200, p === '/sync' ? { accounts_upserted: 5, positions_upserted: 6, activities_inserted: 2, snapshots_taken: 5, errors: [] } : { accounts_upserted: 4, transactions_inserted: 3, transfers_paired: 0, snapshots_taken: 4, errors: ['Example Bank needs attention'] }); }
    if (p === '/simplefin/categorize' && body) { const rows = this.categorizeRows(body.tx_ids); return json(200, { updated: rows.length, rules_count: g[K.categoryRules].length, rows }); }
    if (p === '/simplefin/transactions/categories') {
      const clean = (c: any) => c?.trim().toLowerCase() || null, by = new Map(this.data.tx.map((t) => [t.id, t]));
      if (body.rows.some((r: any) => !r.expect && !by.has(r.id))) return json(404, { detail: 'Transaction not found' });
      return json(200, { rows: body.rows.flatMap((r: any) => { const t = by.get(r.id); if (!t) return []; const applied = !r.expect || (clean(r.expect.category) === (t.category ?? null) && r.expect.manual === t.category_manual); if (applied) { t.category = clean(r.category); t.category_manual = r.manual && t.category !== null; } return [{ id: t.id, category: t.category, category_manual: t.category_manual, applied }]; }) });
    }
    if (p === '/simplefin/categorize') return json(200, { updated: this.categorize(), rules_count: g[K.categoryRules].length });
    if (seg[0] === 'simplefin' && seg[1] === 'transactions') { const t = this.data.tx.find((x) => x.id === id(2)); if (!t) return json(404, { detail: 'Transaction not found' }); const c = body.category?.trim().toLowerCase() || null; t.category = c; t.category_manual = c !== null; return json(200, t); }
    if (p === '/simplefin/category-rules') { if (body.pattern === '(' || body.pattern.startsWith('(?<') || body.pattern === 'python-refuses') return json(400, { detail: 'Invalid regex pattern' }); if (body.pattern.length > 500) return json(422, { detail: [{ msg: 'String should have at most 500 characters' }] }); const r = { id: this.id(g[K.categoryRules]), ...body, source: body.source ?? 'user', created_at: this.stamp(body.created_at) }; g[K.categoryRules] = [...g[K.categoryRules], r]; return json(201, r); }
    if (seg[0] === 'simplefin' && seg[1] === 'category-rules') { const r = row(K.categoryRules, id(2)); if (!r) return json(404, { detail: 'Rule not found' }); if (method === 'PATCH') { if (body.pattern === '(' || body.pattern === 'python-refuses') return json(400, { detail: 'Invalid regex pattern' }); Object.assign(r, { pattern: body.pattern, category: body.category, priority: body.priority, source: body.source ?? 'user' }); return json(200, r); } g[K.categoryRules] = g[K.categoryRules].filter((x: any) => x.id !== id(2)); return json(204, null); }
    if (p === '/flow-rules') { if (body.pattern.length > 300) return json(422, { detail: [{ msg: 'String should have at most 300 characters' }] }); const r = { id: this.id(g[K.flowRules]), note: null, ...body, source: body.source ?? 'user', made: true, created_at: this.stamp(body.created_at) }; g[K.flowRules] = [...g[K.flowRules], r]; return json(201, r); }
    if (seg[0] === 'flow-rules') { const r = row(K.flowRules, id(1)); if (!r) return json(404, { detail: 'Flow rule not found' }); if (method === 'DELETE') { g[K.flowRules] = g[K.flowRules].filter((x: any) => x !== r); return json(204, null); } if (!body.pattern || !body.flow) return json(422, { detail: [{ msg: 'Field required' }] }); Object.assign(r, body, { source: body.source ?? 'user' }); return json(200, r); }
    if (p === '/activities/pair' || /^\/activities\/\d+\/exclude$/.test(p)) { const ids: number[] = p === '/activities/pair' ? body.activity_ids : [id(1)], rows = this.data.activities.filter((a) => ids.includes(a.id)); if (rows.some((a) => a.transfer_pair_id)) return json(409, { detail: 'Activity is already paired/excluded' }); const pair_id = `${p === '/activities/pair' ? 'MANUAL' : 'IGNORE'}-${this.nextId++}`; rows.forEach((a) => { a.transfer_pair_id = pair_id; }); return json(200, { pair_id, activity_ids: ids }); }
    if (seg[0] === 'activities' && seg[1] === 'pair') { const rows = this.data.activities.filter((a) => a.transfer_pair_id === decodeURIComponent(seg[2]!)); if (!rows.length) return json(404, { detail: 'No activities carry that pair id' }); rows.forEach((a) => { a.transfer_pair_id = null; }); return json(204, null); }
    if (seg[0] === 'accounts') { const a = row(K.accounts, id(1)); Object.assign(a, body); return json(200, a); }
    if (seg[0] === 'simplefin' && seg[1] === 'accounts') { const a = row(K.sfAccounts, id(2)); Object.assign(a, body); if (body.archived !== undefined) a.counted = !body.archived; return json(200, a); }
    if (p === '/manual-assets') { const a = { id: this.id(g[K.assets]), created_at: this.stamp(), last_refreshed_at: null, notes: null, source_url: null, mortgage_balance: null, closing_cost_pct: 10, ...body }; a.equity = a.value - (a.mortgage_balance ?? 0); a.net_equity = a.value * (1 - a.closing_cost_pct / 100) - (a.mortgage_balance ?? 0); g[K.assets] = [a, ...g[K.assets]]; return json(201, a); }
    if (seg[0] === 'manual-assets') { const a = row(K.assets, id(1)); if (!a) return json(404, { detail: 'Asset not found' }); if (seg[2] === 'refresh') { const prior = a.value; a.value = prior + 1000; a.equity += 1000; a.as_of = this.data.today; return json(200, { id: a.id, prior_value: prior, new_value: a.value, source: 'zillow', last_refreshed_at: this.data.today + 'T18:00:00' }); } if (method === 'DELETE') { g[K.assets] = g[K.assets].filter((x: any) => x !== a); return json(204, null); } Object.assign(a, body); a.equity = a.value - (a.mortgage_balance ?? 0); a.net_equity = a.value * (1 - a.closing_cost_pct / 100) - (a.mortgage_balance ?? 0); return json(200, a); }
    if (p === '/ended-bills') {
      const all = g[K.bills], { ended, ...bill } = body, is = (x: any) => x.merchant_key === bill.merchant_key && x.source === bill.source, rest = all.ended.filter((x: any) => !is(x));
      if (ended) { this.over.push(...all.bills.filter(is)); g[K.bills] = { ...all, bills: all.bills.filter((x: any) => !is(x)), ended: [{ ...bill, ended_on: this.data.today }, ...rest] }; }
      else { const back = this.over.filter(is); this.over = this.over.filter((x) => !is(x)); g[K.bills] = { ...all, bills: [...all.bills, ...back].sort((a: any, b: any) => a.predicted_date.localeCompare(b.predicted_date)), ended: rest }; }
      return json(200, body);
    }
    if (p.startsWith('/simplefin/subscription-notes/')) { const key = decodeURIComponent(p.slice('/simplefin/subscription-notes/'.length)), all = g[K.subscriptions]; g[K.subscriptions] = { ...all, subscriptions: all.subscriptions.map((s: any) => (s.merchant_key === key ? { ...s, note: body.note.trim(), note_key: body.note.trim() ? key : null } : s)) }; return json(200, { merchant_key: key, note: body.note }); }
    return json(404, { detail: `No route ${method} ${p}` });
  }
}
