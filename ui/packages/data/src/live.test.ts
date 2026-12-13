import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FakeApi } from '../../../fixtures/api';
import { make, type MakeOptions } from '../../../fixtures/make';
import { billList, endedBills } from './ahead';
import { worthTree, measureValue } from './canon';
import { K } from './keys';
import { LiveServer, type LiveOptions } from './live';
import { ApiError, FinanceServer, SyncGuardError, type SaveEvent } from './server';
import { spending } from './spending';
import { tidy } from './spending-tidy';

const DAY = '2026-12-01', NOON = Date.parse('2026-12-01T18:00:00Z');
let clock = NOON, visible = true, page: EventTarget, urls: string[] = [];
const servers: LiveServer[] = [];
beforeEach(() => { vi.useFakeTimers({ now: NOON, toFake: ['setTimeout', 'clearTimeout', 'Date'] }); clock = NOON; visible = true; page = new EventTarget(); urls = []; });
afterEach(() => { servers.splice(0).forEach((s) => s.stop()); vi.useRealTimers(); });
const tick = async (ms = 0) => { for (let left = ms; left > 5000; left -= 5000) { clock += 5000; await vi.advanceTimersByTimeAsync(5000); } const rest = ms > 5000 ? ms % 5000 || 5000 : ms; clock += rest; await vi.advanceTimersByTimeAsync(rest); };
/** Lets everything settle: requests, the queue and the reads that follow. */
const calm = async () => { await tick(1500); await tick(1500); await tick(0); };
async function live(o: MakeOptions = {}, lo: LiveOptions = {}) {
  const api = new FakeApi({ today: DAY, busy: true, ...o }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => visible, events: [page], onSignedOut: (u) => urls.push(u), ...lo }), log: SaveEvent[] = [];
  servers.push(s); s.onSave((e) => log.push(e));
  await s.boot(); await calm(); api.calls = [];
  return { api, s, log };
}
const FILE = /POST \/simplefin\/transactions\/categories/;
const open = (s: FinanceServer) => s.tx.find((t) => t.amount < 0 && !t.category && !t.is_transfer)!;
const state = (s: any) => JSON.stringify([s.tx.map((t: any) => [t.id, t.category, t.category_manual]), s.ledger.map((r: any) => [r.key, r.flow, r.net_amount, r.type_or_category, r.pair_id ?? null]).sort(), s.activities.map((a: any) => [a.id, a.transfer_pair_id]), [K.accounts, K.sfAccounts, K.assets, K.bills].map((k) => s.peek(k)), s.peek(K.subscriptions)?.subscriptions.map((x: any) => x.note)]);
/** Rules and things made again after an undo have new ids: compare what they say. */
const rules = (s: FinanceServer) => JSON.stringify([s.peek<any[]>(K.categoryRules)!.map((r) => [r.pattern, r.category, r.priority]).sort(), s.peek<any[]>(K.flowRules)!.map((r) => [r.pattern, r.flow, r.applies_to, r.priority]).sort()]);

describe('boot', () => {
  it('holds what a direct load of the same data holds', async () => {
    const { s } = await live(), d = new FinanceServer(make({ today: DAY, busy: true }));
    for (const id of ['everything', 'financial', 'spendable', 'retirement', 'cards', 'cash.checking', 'day.funds', 'spending.12mo', 'income.12mo', 'runway.6', 'market.ytd', 'gain.unrealized']) expect(measureValue(s, id), id).toBe(measureValue(d, id));
    expect(s.ledger.length).toBe(d.ledger.length); expect(s.tx.length).toBe(d.tx.length); expect(s.activities.length).toBe(d.activities.length);
    expect(spending(s).tree('12m')).toEqual(spending(d).tree('12m'));
    expect(s.status).toBe('ready'); expect(s.connection).toBe('online');
  });
  it('is enough to show before slow optional answers', async () => {
    const api = new FakeApi({ today: DAY }); api.hold(/GET \/intraday/); api.hold(/GET \/ticker\//); api.hold(/cash-drag/); api.fail(/histMore|cash-drag|subscriptions/, 500, { times: 99 });
    const s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [] }); servers.push(s);
    let done = false; void s.boot().then(() => { done = true; });
    await tick(1000); expect(done).toBe(false); await tick(1600); expect(done).toBe(true);
    expect(worthTree(s).value).toBeGreaterThan(0);
  });
  it('fails on a missing core answer, and a second call reads only what is missing', async () => {
    const api = new FakeApi({ today: DAY }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [] }); servers.push(s);
    api.fail(/GET \/networth$/, 500);
    await expect(s.boot()).rejects.toThrow(); expect(s.status).toBe('error');
    api.calls = []; await s.boot(); expect(s.status).toBe('ready'); expect(api.count(/GET \/accounts\?/)).toBe(0); expect(api.count(/GET \/networth$/)).toBe(1);
  });
  it('pages until nothing is cut off', async () => {
    const api = new FakeApi({ today: DAY, years: 4 }); api.ledgerLimit = 90; (api as any).txLimit = 2000;
    const s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [], graceMs: 0 }); servers.push(s);
    await s.boot(); await calm(); expect(s.ledger.length).toBe(api.data.ledger.length);
    expect(new Set(s.ledger.map((r) => r.key)).size).toBe(s.ledger.length);
    for (let i = 1; i < s.ledger.length; i++) expect(s.ledger[i - 1]!.date >= s.ledger[i]!.date).toBe(true);
  });
  it('pages rows from the oldest day of a full page on, once each', async () => {
    const api = new FakeApi({ today: DAY, years: 2 }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [] }); servers.push(s);
    const want = api.data.tx.filter((t) => t.posted >= '2026-01-01').map((t) => t.id).sort(); expect(want.length).toBeGreaterThan(100);
    for (const limit of [37, 100, want.length, 2000]) {
      api.calls = []; const got: any[] = await (s as any).pageOf('/simplefin/transactions?exclude_transfers=false', limit, (t: any) => t.posted.slice(0, 10), '2026-01-01', '2026-12-31');
      expect([...new Set(got.map((t) => t.id))].sort()).toEqual(want); expect(api.calls.length).toBeLessThan(3 + (2 * want.length) / limit);
    }
  });
  it('asks for a few things at a time', async () => {
    const api = new FakeApi({ today: DAY }); let now = 0, most = 0;
    const s = new LiveServer({ fetch: (async (...a: any[]) => { most = Math.max(most, ++now); await new Promise((r) => setTimeout(r, 20)); try { return await (api.fetch as any)(...a); } finally { now--; } }) as any, now: () => clock, visible: () => visible, events: [page] }); servers.push(s);
    const b = s.boot(); await tick(5000); await b; let over = false; void s.settled.then(() => { over = true; }); await tick(5000); expect(over).toBe(true); expect(most).toBeLessThanOrEqual(7); expect(most).toBeGreaterThan(4);
  });
  it('an empty household, no banks', async () => {
    for (const o of [{ empty: true }, { simplefin: false }] as MakeOptions[]) { const { s } = await live(o); expect(s.status).toBe('ready'); expect(Number.isFinite(worthTree(s).value)).toBe(true); spending(s).months(); tidy(s).questions(); }
  });
  it('signed out', async () => {
    const api = new FakeApi({ today: DAY }); api.signedOut = true; const s = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [], onSignedOut: (u) => urls.push(u) }); servers.push(s);
    await expect(s.boot()).rejects.toThrow('Signed out'); expect(s.connection).toBe('signed-out'); expect(urls).toEqual(['/auth/login?next=%2F']);
  });
  it('never syncs or writes on its own', async () => {
    const api = new FakeApi({ today: DAY }), s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => visible, events: [page] }); servers.push(s);
    await s.boot(); s.start(); await tick(3 * 3600_000); page.dispatchEvent(new Event('focus')); await calm();
    expect(api.writes).toEqual([]); expect(api.count(/force/)).toBe(0);
  });
});

describe('an answer that never came', () => {
  it('is rolled back, then shown as it is on the server; Undo works again after Retry', async () => {
    const { api, s, log } = await live(), t = open(s), id = t.id; api.fail(FILE, 0, { after: true, times: 3 });
    s.patchTransaction(id, { category: 'gifts' }); await tick(2500);
    expect(log.at(-1)!.type).toBe('failed'); expect(s.tx.find((x) => x.id === id)!.category).toBe(null);
    await calm(); expect(s.tx.find((x) => x.id === id)!.category).toBe('gifts');
    const f = log.findLast((e) => e.type === 'failed')!; expect(f.unsure).toBe(true); f.retry!(); await calm(); expect(s.tx.find((x) => x.id === id)!.category).toBe('gifts'); expect(log.at(-1)!.type).toBe('saved');
    f.undo!(); await calm(); expect(s.tx.find((x) => x.id === id)!.category).toBe(null); expect(api.data.tx.find((x) => x.id === id)!.category).toBe(null);
  });
  it('a short gap is bridged: asked again, saved once, nobody is told', async () => {
    const { api, s, log } = await live(); api.fail(/POST \/manual-assets$/, 0, { after: true }); api.fail(/POST \/manual-assets$/, 502);
    s.createAsset({ name: 'Boat', type: 'other', value: 10, as_of: DAY }); await calm(); await calm(); expect(log.map((e) => e.type)).toEqual(['pending', 'saved']); expect(api.data.get[K.assets].length).toBe(3); expect(new Set(api.calls.filter((c) => c.method === 'POST' && /assets/.test(c.path)).map((c) => c.key)).size).toBe(1);
  });
  it('Retry can be taken back', async () => {
    const { api, s, log } = await live(), id = open(s).id, before = state(s); api.fail(FILE, 500, { detail: 'busy' });
    s.patchTransaction(id, { category: 'gifts' }); await calm(); expect(state(s)).toBe(before);
    const f = log.findLast((e) => e.type === 'failed')!; f.retry!(); await calm(); expect(s.tx.find((x) => x.id === id)!.category).toBe('gifts'); f.undo!(); await calm(); expect(state(s)).toBe(before); expect(api.writes.length).toBe(3);
  });
});

describe('every change: request, reconcile, undo', () => {
  type Case = [name: string, make: (s: LiveServer) => { undo: () => void }, writes: RegExp[], inverse: RegExp[]];
  const cases: Case[] = [
    ['file one row', (s) => s.patchTransaction(open(s).id, { category: ' Gifts ' }), [/^POST \/simplefin\/transactions\/categories$/], [/^POST \/simplefin\/transactions\/categories$/]],
    ['file rows of a rule', (s) => s.patchTransaction(s.tx.filter((t) => t.category === 'dining' && !t.category_manual).slice(0, 2).map((t) => t.id), { category: 'kids' }), [/^POST \/simplefin\/transactions\/categories$/], [/^POST \/simplefin\/transactions\/categories$/]],
    ['change a hand-filed row', (s) => s.patchTransaction(s.tx.find((t) => t.category_manual)!.id, { category: 'travel' }), [/^POST \/simplefin\/transactions\/categories$/], [/^POST \/simplefin\/transactions\/categories$/]],
    ['clear a row', (s) => s.patchTransaction(s.tx.find((t) => t.category_manual)!.id, { category: null }), [/^POST \/simplefin\/transactions\/categories$/], [/^POST \/simplefin\/transactions\/categories$/]],
    ['rule', (s) => tidy(s).createRule({ pattern: 'trailhead', category: 'shopping' }), [/^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/categorize$/], [/^DELETE \/simplefin\/category-rules\/5000$/, /^POST \/simplefin\/transactions\/categories$/]],
    ['a rule too long for one', (s) => tidy(s).createRule({ pattern: ['trailhead', ...Array.from({ length: 40 }, (_, i) => `(?:no such shop|number ${i})`)].join('|'), category: 'shopping' }), [/^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/categorize$/], [/^DELETE/, /^DELETE/, /^DELETE/, /^POST \/simplefin\/transactions\/categories$/]],
    ['rules', (s) => tidy(s).createRules([{ pattern: 'trailhead', category: 'shopping' }, { pattern: 'mossy oak', category: 'home_services', priority: 40 }]), [/^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/category-rules$/, /^POST \/simplefin\/categorize$/], [/^DELETE/, /^DELETE/, /^POST \/simplefin\/transactions\/categories$/]],
    ['delete rule', (s) => s.deleteCategoryRule(s.peek<any[]>(K.categoryRules)!.find((r) => r.category === 'dining').id), [/^DELETE \/simplefin\/category-rules\/\d+$/], [/^POST \/simplefin\/category-rules$/]],
    ['edit a rule', (s) => s.patchCategoryRule(s.peek<any[]>(K.categoryRules)!.find((r) => r.category === 'groceries').id, { pattern: 'costco whse', category: 'groceries', priority: 60 }), [/^PATCH \/simplefin\/category-rules\/\d+$/, /^POST \/simplefin\/categorize$/], [/^PATCH \/simplefin\/category-rules\/\d+$/, /^POST \/simplefin\/transactions\/categories$/]],
    ['flow rule', (s) => tidy(s).createFlow({ pattern: 'zelle payment from', flow: 'income', applies_to: 'inflow' }), [/^POST \/flow-rules$/], [/^DELETE \/flow-rules\/5000$/]],
    ['edit flow rule', (s) => s.patchFlowRule(2, { priority: 7 }), [/^PATCH \/flow-rules\/2$/], [/^PATCH \/flow-rules\/2$/]],
    ['delete flow rule', (s) => s.deleteFlowRule(2), [/^DELETE \/flow-rules\/2$/], [/^POST \/flow-rules$/]],
    ['exclude', (s) => s.excludeActivity(s.activities.find((a) => a.description!.startsWith('Electronic'))!.id), [/^POST \/activities\/\d+\/exclude$/], [/^DELETE \/activities\/pair\/IGNORE-5000$/]],
    ['pair', (s) => { const b = spending(s).raw.filter((r) => r.source === 'brokerage' && !r.pair), out = b.find((r) => r.amount < 0)!, inn = b.find((r) => r.amount > 0)!; return tidy(s).pair(out, inn)!; }, [/^POST \/activities\/pair$/], [/^DELETE \/activities\/pair\/MANUAL-5000$/]],
    ['archive account', (s) => s.patchAccount(13, { archived: true }), [/^PATCH \/accounts\/13$/], [/^PATCH \/accounts\/13$/]],
    ['archive card', (s) => s.patchSfAccount(22, { archived: true }), [/^PATCH \/simplefin\/accounts\/22$/], [/^PATCH \/simplefin\/accounts\/22$/]],
    ['edit asset', (s) => s.patchAsset(1, { value: 530_000, equity: 9 } as any), [/^PATCH \/manual-assets\/1$/], [/^PATCH \/manual-assets\/1$/]],
    ['add asset', (s) => s.createAsset({ name: 'Boat', type: 'other', value: 9000, as_of: DAY }), [/^POST \/manual-assets$/], [/^DELETE \/manual-assets\/5000$/]],
    ['note', (s) => s.setSubscriptionNote('spotify::17', ' Shared plan '), [/^PUT \/simplefin\/subscription-notes\/spotify%3A%3A17$/], [/^PUT/]],
    ['a bill that is over', (s) => s.setBillEnded(billList(s)[0]!.api), [/^PUT \/ended-bills$/], [/^PUT \/ended-bills$/]],
  ];
  it.each(cases)('%s', async (_n, change, writes, inverse) => {
    const { api, s, log } = await live(), before = state(s), ruled = rules(s);
    const u = change(s), during = state(s);
    expect(s.pending).toBe(1);
    await calm();
    expect(api.writes.length).toBe(writes.length); writes.forEach((rx, i) => expect(api.writes[i]).toMatch(rx));
    expect(s.pending).toBe(0); expect(log.map((e) => e.type)).toEqual(['pending', 'saved']);
    const after = new LiveServer({ fetch: api.fetch as any, now: () => clock, events: [] }); await after.boot(); await calm();
    expect(JSON.parse(state(s))[0], 'rows').toEqual(JSON.parse(state(after))[0]); expect(JSON.parse(state(s))[1], 'ledger').toEqual(JSON.parse(state(after))[1]); expect(rules(s)).toBe(rules(after));
    api.calls = []; u.undo(); u.undo(); await calm();
    expect(api.writes.length).toBe(inverse.length); inverse.forEach((rx, i) => expect(api.writes[i]).toMatch(rx));
    expect(state(s)).toBe(before); expect(rules(s)).toBe(ruled); expect(during === before && !/rule|note/.test(_n)).toBe(false);
    expect(log.at(-1)!.type).toBe('undone');
    after.stop();
  });
  it('a bill that is over can be put back from the list of ended ones', async () => {
    const { api, s } = await live(), before = billList(s), b = before[0]!;
    s.setBillEnded(b.api); expect(billList(s).map((x) => x.id)).toEqual(before.slice(1).map((x) => x.id)); await calm();
    expect(billList(s).map((x) => x.id)).not.toContain(b.id); expect(endedBills(s)).toMatchObject([{ name: b.name, endedOn: DAY }]);
    s.setBillEnded(endedBills(s)[0]!.api, false); await calm();
    expect(billList(s).map((x) => x.id).sort()).toEqual(before.map((x) => x.id).sort()); expect(endedBills(s)).toEqual([]); expect(api.writes).toEqual(['PUT /ended-bills', 'PUT /ended-bills']);
  });
  it('delete assets: undo makes them again, under their new id', async () => {
    const { api, s, log } = await live(), strip = (x: any) => { const { id: _i, last_refreshed_at: _l, created_at: _c, ...r } = x; return r; }, a0 = strip(s.peek<any[]>(K.assets)![1]), s0 = strip(s.peek<any[]>(K.assets)![0]);
    const a = s.deleteAsset(2); expect(a.exact).toBe(true); const b = s.deleteAsset(1); await calm(); expect(api.writes).toEqual(['DELETE /manual-assets/2', 'DELETE /manual-assets/1']);
    b.undo(); a.undo(); await calm();
    expect(s.peek<any[]>(K.assets)!.map(strip)).toContainEqual(a0); expect(s.peek<any[]>(K.assets)!.map(strip)).toContainEqual(s0);
    // an open page finds it under its new id; a request never goes by the old one, which may be somebody else's by now
    const id = s.resolveId('asset', 1); expect(id).not.toBe(1); s.patchAsset(id, { value: 1 }); await calm(); expect(api.writes.at(-1)).toBe(`PATCH /manual-assets/${id}`);
    const n = api.writes.length; s.patchAsset(1, { value: 2 }); await calm(); expect(api.writes.length).toBe(n); expect(log.at(-1)).toMatchObject({ type: 'failed', error: 'It is no longer there' });
  });
  it('a thing made here can be changed before and after the server has named it', async () => {
    const { api, s } = await live(); const u = s.createAsset({ name: 'Boat', type: 'other', value: 9000, as_of: DAY }), temp = s.peek<any[]>(K.assets)!.at(-1).id;
    s.patchAsset(temp, { value: 8000 }); s.deleteAsset(temp).undo(); await calm();
    expect(api.writes).toEqual(['POST /manual-assets', 'PATCH /manual-assets/5000']); expect(s.peek<any[]>(K.assets)!.find((a) => a.name === 'Boat')).toMatchObject({ id: 5000, value: 8000, equity: 8000 });
    u.undo(); await calm(); expect(api.writes.at(-1)).toBe('DELETE /manual-assets/5000'); expect(s.peek<any[]>(K.assets)!.some((a) => a.name === 'Boat')).toBe(false);
  });
  it('sends only fields the API takes, and the whole flow rule', async () => {
    const { api, s } = await live(); s.patchAsset(1, { value: 1, net_equity: 5, what_if: 3 }); s.patchFlowRule(2, { priority: -4 }); await calm();
    expect(api.calls.filter((c) => c.method !== 'GET' && c.path !== '/projection').map((c) => c.body)).toEqual([{ value: 1 }, { pattern: 'gift from', flow: 'income', applies_to: 'inflow', priority: 0, note: null }]);
  });
  it('a rule previews exactly what the server then does', async () => {
    const { s } = await live();
    for (const [pattern, category, priority] of [['boise', 'travel', 100], ['amazon|blue heron', 'kids', 19], ['\\bsq \\*', 'gifts', 1]] as const) {
      const p = tidy(s).previewRule(pattern, { category, priority }), was = new Map(s.tx.map((t) => [t.id, t.category])), u = tidy(s).createRule({ pattern, category, priority }), guess = s.tx.map((t) => [t.id, t.category]);
      await calm(); expect(s.tx.map((t) => [t.id, t.category])).toEqual(guess);
      const moved = new Set(s.tx.filter((t) => t.category !== was.get(t.id)).map((t) => t.id)); for (const r of p.rows) expect(moved.has(r.id), r.raw).toBe(true);
      u.undo(); await calm();
    }
  });
  it('refresh a home value', async () => {
    const { api, s } = await live(), v = s.peek<any[]>(K.assets)![0].value, p = s.refreshAsset(1); await calm(); const u = await p;
    expect(api.writes).toEqual(['POST /manual-assets/1/refresh']); expect(s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value).toBe(v + 1000); expect(u.exact).toBe(false); expect(u.note).toBeTruthy();
    u.undo(); await calm(); expect(api.writes.at(-1)).toBe('PATCH /manual-assets/1'); expect(s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value).toBe(v);
    api.fail(/refresh/, 502, { detail: 'Scrape failed: no price' }); const bad = s.refreshAsset(1); bad.catch(() => {}); await calm(); await expect(bad).rejects.toThrow('Scrape failed');
  });
});

describe('the queue', () => {
  it('sends one at a time, in order', async () => {
    const { api, s } = await live(), rows = s.tx.filter((t) => t.amount < 0 && !t.category).slice(0, 3), go = api.hold(FILE);
    rows.forEach((t, i) => s.patchTransaction(t.id, { category: ['kids', 'gifts', 'pets'][i]! })); s.setSubscriptionNote('netflix::15', 'hi');
    await tick(100); expect(api.writes.length).toBe(1); expect(s.pending).toBe(4); go(); await calm();
    expect(api.writes).toEqual([...rows.map(() => 'POST /simplefin/transactions/categories'), 'PUT /simplefin/subscription-notes/netflix%3A%3A15']); expect(s.pending).toBe(0);
  });
  it('undo while waiting sends nothing', async () => {
    const { api, s, log } = await live(), before = state(s), go = api.hold(/PATCH/); s.patchAsset(2, { value: 1 }); const u = s.patchTransaction(open(s).id, { category: 'kids' });
    await tick(10); u.undo(); go(); await calm(); expect(api.writes).toEqual(['PATCH /manual-assets/2']); expect(JSON.parse(state(s))[0]).toEqual(JSON.parse(before)[0]); expect(log.map((e) => e.type)).toContain('undone');
  });
  it('undo in the same breath sends nothing at all', async () => { const { api, s } = await live(), before = state(s); s.patchTransaction(open(s).id, { category: 'kids' }).undo(); await calm(); expect(api.writes).toEqual([]); expect(state(s)).toBe(before); });
  it('undo while on its way waits, then sends the inverse', async () => {
    const { api, s } = await live(), before = state(s), go = api.hold(/POST \/manual-assets$/), u = s.createAsset({ name: 'Boat', type: 'other', value: 5, as_of: DAY });
    await tick(10); u.undo(); expect(state(s)).toBe(before); await tick(10); expect(api.writes.length).toBe(1); go(); await calm();
    expect(api.writes).toEqual(['POST /manual-assets', 'DELETE /manual-assets/5000']); expect(state(s)).toBe(before); expect(api.data.get[K.assets].length).toBe(2);
  });
  it('undo while on its way, and it fails: nothing to take back', async () => {
    const { api, s, log } = await live(), before = state(s); api.fail(/PATCH/, 500, { detail: 'database is locked' }); const go = api.hold(/PATCH/), u = s.patchAsset(1, { value: 2 });
    await tick(10); u.undo(); go(); await calm(); expect(api.writes.length).toBe(1); expect(state(s)).toBe(before); expect(log.map((e) => e.type)).toEqual(['pending', 'undone']);
  });
  it('a failure rolls back, says why, and can be tried again', async () => {
    const { api, s, log } = await live(), before = state(s), t = open(s); api.fail(FILE, 500, { detail: 'database is locked' });
    const u = s.patchTransaction(t.id, { category: 'kids' }); await calm();
    expect(state(s)).toBe(before); const e = log.at(-1)!; expect(e).toMatchObject({ type: 'failed', error: 'database is locked', status: 500, done: 0, total: 1 }); u.undo(); expect(state(s)).toBe(before);
    e.retry!(); expect(s.tx.find((x) => x.id === t.id)!.category).toBe('kids'); await calm(); expect(log.at(-1)!.type).toBe('saved'); expect(api.data.tx.find((x) => x.id === t.id)!.category).toBe('kids');
    u.undo(); await calm(); expect(state(s)).toBe(before);
  });
  it('validation messages of the API come through', async () => { const { s, log } = await live(); s.createCategoryRules('x', [{ pattern: '(', category: 'a' }], new Map()); await calm(); expect(log.at(-1)).toMatchObject({ type: 'failed', status: 400, error: 'Invalid regex pattern' }); expect(s.peek<any[]>(K.categoryRules)!.some((r) => r.pattern === '(')).toBe(false); });
  it('half saved: the half is shown, retry sends only the rest, discard takes it back', async () => {
    const { api, s, log } = await live(), before = state(s); api.fail(/categorize/, 500, { detail: 'busy' });
    tidy(s).createRule({ pattern: 'trailhead', category: 'shopping' }); await calm();
    expect(log.at(-1)).toMatchObject({ type: 'failed', done: 1, total: 2 }); expect(s.peek<any[]>(K.categoryRules)!.filter((r) => r.pattern === 'trailhead').length).toBe(1); expect(JSON.parse(state(s))[0]).toEqual(JSON.parse(before)[0]);
    api.calls = []; log.at(-1)!.retry!(); await calm(); expect(api.writes).toEqual(['POST /simplefin/categorize']); expect(s.peek<any[]>(K.categoryRules)!.filter((r) => r.pattern === 'trailhead').length).toBe(1);
    api.fail(/categorize/, 500, { detail: 'busy' }); tidy(s).createRule({ pattern: 'mossy', category: 'kids' }); await calm(); api.calls = []; log.at(-1)!.discard!(); await calm();
    expect(api.writes).toEqual(['DELETE /simplefin/category-rules/5001']); expect(s.peek<any[]>(K.categoryRules)!.some((r) => r.pattern === 'mossy')).toBe(false);
  });
  it('a failing undo puts the change back on screen and offers to try again', async () => {
    const { api, s, log } = await live(), u = s.patchAsset(1, { value: 777 }); await calm(); api.fail(/PATCH/, 503, { detail: 'down' }); u.undo(); await calm();
    expect(s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value).toBe(777); expect(log.at(-1)).toMatchObject({ type: 'failed', label: 'Undo: Saved' });
    log.at(-1)!.retry!(); await calm(); expect(s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value).toBe(428_000); expect(api.data.get[K.assets].find((a: any) => a.id === 1).value).toBe(428_000);
  });
  it('a later edit survives an earlier one being undone', async () => {
    const { api, s } = await live(), a = open(s).id, u1 = s.patchTransaction(a, { category: 'kids' }); await calm(); s.patchTransaction(a, { category: 'pets' }); await calm(); api.calls = []; u1.undo(); await calm();
    expect(s.tx.find((t) => t.id === a)!.category).toBe('pets'); expect(api.data.tx.find((t) => t.id === a)!.category).toBe('pets');
    const n1 = s.setSubscriptionNote('netflix::15', 'one'); await calm(); s.setSubscriptionNote('netflix::15', 'two'); await calm(); n1.undo(); await calm(); void n1;
  });
  it('one failure does not stop the rest', async () => { const { api, s } = await live(); api.fail(/PATCH \/manual-assets\/1/, 422, { detail: 'no' }); s.patchAsset(1, { value: 5 }); s.patchAsset(2, { value: 6 }); await calm(); expect(s.peek<any[]>(K.assets)!.map((a) => a.value).sort()).toEqual([428_000, 6].sort()); expect(api.writes.length).toBe(2); });
});

describe('reads against edits', () => {
  it('an answer that began before an edit never replaces it', async () => {
    const { api, s } = await live(), t = open(s), year = t.posted.slice(0, 4), go = api.hold(new RegExp(`transactions\\?.*start=${year}`)); const r = s.refresh(); await tick(10);
    s.patchTransaction(t.id, { category: 'kids' }); await tick(10); go(); await r; expect(s.tx.find((x) => x.id === t.id)!.category).toBe('kids');
    await calm(); await calm(); expect(s.tx.find((x) => x.id === t.id)!.category).toBe('kids'); expect(api.data.tx.find((x) => x.id === t.id)!.category).toBe('kids');
  });
  it('nor one that began while it was being saved', async () => {
    const { api, s } = await live(), t = open(s), save = api.hold(FILE); s.patchTransaction(t.id, { category: 'kids' }); await tick(10);
    const read = api.hold(/GET \/simplefin\/transactions/), r = s.refresh(); await tick(10); save(); await tick(10); read(); await r; expect(s.tx.find((x) => x.id === t.id)!.category).toBe('kids'); await calm(); expect(s.tx.find((x) => x.id === t.id)!.category).toBe('kids');
  });
  it('prices still move while an edit is waiting', async () => {
    const { api, s } = await live(), go = api.hold(FILE); s.patchTransaction(open(s).id, { category: 'kids' }); await tick(10);
    api.data.get[K.intraday] = { ...api.data.get[K.intraday], live_value: 1 }; await s.refreshPrices(); expect(s.peek<any>(K.intraday).live_value).toBe(1); go(); await calm();
  });
  it('a thing being saved is not undone by a refresh that started earlier', async () => {
    const { api, s } = await live(), go = api.hold(/GET \/manual-assets$/), r = s.refresh(); await tick(10); s.createAsset({ name: 'Boat', type: 'other', value: 50, as_of: DAY }); await calm(); go(); await r;
    expect(s.peek<any[]>(K.assets)!.length).toBe(3); await calm(); expect(s.peek<any[]>(K.assets)!.length).toBe(3);
  });
  it('what a change touches is read again, once, after things are quiet', async () => {
    const { api, s } = await live(); for (const t of s.tx.filter((x) => x.amount < 0 && !x.category).slice(0, 5)) s.patchTransaction(t.id, { category: 'kids' }); await calm();
    expect(api.count(/GET \/simplefin\/subscriptions/)).toBe(1); expect(api.count(/GET \/cashflow\/ledger/)).toBe(0);
    api.calls = []; tidy(s).createFlow({ pattern: 'zelle payment from', flow: 'income', applies_to: 'inflow' }); await calm(); expect(api.count(/GET \/cashflow\/ledger/)).toBeGreaterThan(1); expect(api.count(/GET \/flow-rules/)).toBe(1);
  });
});

describe('refresh', () => {
  it('prices every minute while the market is open, every ten when it is not, never overlapping', async () => {
    const { api, s } = await live(); s.start(); await tick(5 * 60_000 + 500); const n = api.count(/GET \/intraday/); expect(n).toBeGreaterThanOrEqual(4); expect(n).toBeLessThanOrEqual(6); expect(api.count(/GET \/simplefin\/subscriptions/)).toBe(0);
    api.calls = []; const go = api.hold(/GET \/accounts-change$/); await tick(5 * 60_000); expect(api.count(/GET \/intraday/)).toBe(1); go(); await calm();
    clock = Date.parse('2026-12-05T18:00:00Z'); await s.refresh(); await calm(); api.calls = []; expect(s.marketOpen).toBe(false); await tick(30 * 60_000); expect(api.count(/GET \/intraday/)).toBeLessThanOrEqual(4);
  });
  it('a holiday is closed once the API says the session is an older one', async () => { const { s } = await live({ today: '2026-11-26' }); clock = Date.parse('2026-11-26T17:00:00Z'); s.setToday('2026-11-26'); expect(s.marketOpen).toBe(false); });
  it('stands still while hidden; on return: prices after a minute, everything after ten', async () => {
    const { api, s } = await live(); s.start(); visible = false; await tick(9 * 60_000); expect(api.calls.length).toBe(0); visible = true; page.dispatchEvent(new Event('visibilitychange')); await calm(); expect(api.count(/GET \/intraday/)).toBe(1); expect(api.count(/GET \/manual-assets/)).toBe(0);
    visible = false; await tick(11 * 60_000); api.calls = []; visible = true; page.dispatchEvent(new Event('focus')); page.dispatchEvent(new Event('visibilitychange')); await calm(); expect(api.count(/GET \/manual-assets/)).toBe(1); expect(api.count(/GET \/intraday/)).toBe(1);
  });
  it('a quick look away reads nothing', async () => { const { api, s } = await live(); s.start(); visible = false; await tick(20_000); visible = true; page.dispatchEvent(new Event('focus')); await tick(100); expect(api.calls.length).toBe(0); });
  it('backs off when the server is down, keeps what it has, says so, and recovers', async () => {
    const { api, s } = await live(), v = worthTree(s).value; s.start(); api.offline = true; await tick(20 * 60_000); const n = api.count(/GET \/intraday/); expect(n).toBeLessThan(8); expect(worthTree(s).value).toBe(v); expect(s.connection).toBe('error'); expect(s.behind).toBe(true);
    api.offline = false; page.dispatchEvent(new Event('online')); await calm(); expect(s.connection).toBe('online'); expect(s.behind).toBe(false);
  });
  it('one failing endpoint does not stop the others', async () => { const { api, s } = await live(); api.fail(/GET \/intraday/, 500, { times: 9, detail: 'x' }); api.data.get[K.stats] = { ...api.data.get[K.stats], account_count: 99 }; await s.refresh(); await calm(); expect(s.peek<any>(K.stats).account_count).toBe(99); expect(s.peek(K.intraday)).toBeTruthy(); });
  it('a 5xx page that is not the app means the server is gone; an app error does not', async () => { const { api, s } = await live(); api.fail(/GET \/intraday/, 500, { detail: 'boom' }); await s.refreshPrices(); expect(s.connection).toBe('online'); api.faults = []; api.fail(/./, 502, { times: 99 }); await s.refreshPrices(); expect(s.connection).toBe('error'); });
  it('rolls over at midnight in New York, not UTC', async () => {
    const { s, api } = await live(), days: string[] = []; s.subscribe((w) => { if (w === 'day') days.push(s.today); }); s.start();
    clock = Date.parse('2026-12-02T04:59:00Z'); await tick(0); page.dispatchEvent(new Event('focus')); await calm(); expect(s.today).toBe(DAY); api.calls = [];
    clock = Date.parse('2026-12-02T05:00:30Z'); page.dispatchEvent(new Event('focus')); await calm(); expect(days).toEqual(['2026-12-02']); expect(api.count(/GET \/manual-assets/)).toBe(1);
  });
  it('the year turns', async () => { const { s, api } = await live({ today: '2026-12-31' }); clock = Date.parse('2026-12-31T20:00:00Z'); s.setToday('2026-12-31'); s.start(); clock = Date.parse('2027-01-01T06:00:00Z'); page.dispatchEvent(new Event('focus')); await calm(); expect(s.today).toBe('2027-01-01'); expect(api.calls.some((c) => c.path.includes('ledger?start=2027-01-01&end=2027-12-31'))).toBe(true); expect(s.ledger.length).toBe(api.data.ledger.length); });
  it('signed out stops everything, once', async () => { const { api, s } = await live(); s.start(); api.signedOut = true; await s.refreshPrices(); await s.refreshPrices(); await tick(600_000); expect(urls.length).toBe(1); expect(s.connection).toBe('signed-out'); const n = api.calls.length; await tick(600_000); expect(api.calls.length).toBe(n); });
  it('signed out while saving: rolled back and kept for a retry', async () => { const { api, s, log } = await live(), before = state(s); api.signedOut = true; s.patchAsset(1, { value: 3 }); await calm(); expect(state(s)).toBe(before); expect(log.at(-1)).toMatchObject({ type: 'failed', status: 401 }); expect(urls.length).toBe(1); });
  it('offline while saving: rolled back; what may have been saved is read when the network is back', async () => {
    const { api, s, log } = await live(); s.start(); api.fail(/POST \/manual-assets$/, 0, { after: true, times: 3 }); s.createAsset({ name: 'Boat', type: 'other', value: 1, as_of: DAY }); await tick(2500);
    expect(log.at(-1)).toMatchObject({ type: 'failed', status: 0, unsure: true }); expect(s.peek<any[]>(K.assets)!.some((a) => a.name === 'Boat')).toBe(false); await calm(); expect(s.peek<any[]>(K.assets)!.filter((a) => a.name === 'Boat').length).toBe(1);
  });
  it('a new account, card and home appear, and a closed one goes', async () => {
    const { api, s } = await live(), d = api.data.get, n = worthTree(s).value;
    d[K.accounts] = [...d[K.accounts].filter((a: any) => a.id !== 13), { ...d[K.accounts][0], id: 77, name: 'ROLLOVER IRA', type: 'traditional_ira', number: '777777', total: 1000, positions: [{ ...d[K.accounts][0].positions[0], symbol: 'ZZZZ', units: 10, price: 100, value: 1000, avg_cost: 90 }] }]; api.data.series['networth_77'] = [{ date: DAY, total: 1000 }];
    d[K.sfAccounts] = [...d[K.sfAccounts], { ...d[K.sfAccounts][2], id: 78, name: 'New Rewards Card (1234)', balance: -50 }]; d[K.assets] = [...d[K.assets], { ...d[K.assets][1], id: 79, name: 'Trailer', type: 'other' }];
    await s.refresh(); await calm(); const t = worthTree(s); expect(t.value).not.toBe(n); expect(JSON.stringify(t)).toContain('fid:77'); expect(JSON.stringify(t)).toContain('sf:78'); expect(JSON.stringify(t)).toContain('asset:79'); expect(JSON.stringify(t)).not.toContain('fid:13');
  });
});

describe('sync', () => {
  it('warns under an hour, goes on a second press, reads everything again', async () => {
    const { api, s } = await live(); clock = Date.parse(DAY + 'T15:30:00Z'); expect(s.syncGuard('bank')).toEqual({ ok: false, minutesAgo: 20 }); await expect(s.sync('all')).rejects.toBeInstanceOf(SyncGuardError); expect(api.writes).toEqual([]); expect(api.count(/GET \/stats/)).toBe(1);
    const p = s.sync('all', { force: true }); await calm(); const r = await p; expect(api.writes).toEqual(['POST /sync', 'POST /simplefin/sync']); expect(r).toMatchObject({ accounts_upserted: 9, transactions_inserted: 5, errors: ['Example Bank needs attention'] }); await calm(); expect(api.count(/GET \/cashflow\/ledger/)).toBeGreaterThan(3);
    const b = s.sync('brokerage'); await calm(); await b; expect(api.writes.at(-1)).toBe('POST /sync');
  });
  it('half failing says which, all failing throws', async () => {
    const { api, s } = await live(); api.fail(/POST \/sync/, 503, { detail: 'SnapTrade not configured' }); const a = s.sync('all'); await calm(); expect((await a).errors).toContain('SnapTrade not configured');
    api.fail(/POST \/simplefin\/sync/, 409, { detail: 'Another sync is running' }); const b = s.sync('bank', { force: true }); b.catch(() => {}); await calm(); await expect(b).rejects.toThrow('Another sync');
  });
  it('has a lane of its own: edits go on meanwhile, only pairing waits for it', async () => {
    const { api, s, log } = await live(), go = api.hold(/POST \/simplefin\/sync/), p = s.sync('bank', { force: true }); await tick(10);
    const a = s.activities.find((x) => x.description!.startsWith('Electronic'))!; s.excludeActivity(a.id); s.patchAsset(1, { value: 4 }); await tick(100);
    expect(api.writes).toEqual(['POST /simplefin/sync', 'PATCH /manual-assets/1']); expect(s.pending).toBe(1);
    go(); await calm(); await p; expect(api.writes.at(-1)).toBe(`POST /activities/${a.id}/exclude`); expect(s.pending).toBe(0); expect(log.filter((e) => e.type === 'saved').length).toBe(2);
  });
});
