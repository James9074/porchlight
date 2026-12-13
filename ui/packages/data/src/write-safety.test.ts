/** No edit ever lands on the wrong record, is saved twice, or is lost without a word: ids that are given away again, lost answers, undo at any moment. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FakeApi } from '../../../fixtures/api';
import type { MakeOptions } from '../../../fixtures/make';
import { patternProblem, safeRegex } from './categorize';
import { K } from './keys';
import { LiveServer, type LiveOptions } from './live';
import { SyncGuardError, type SaveEvent, type Undo } from './server';
import { combineUndo, tidy } from './spending-tidy';

const DAY = '2026-12-01', NOON = Date.parse('2026-12-01T18:00:00Z');
let clock = NOON, page: EventTarget, visible = true;
const servers: LiveServer[] = [];
beforeEach(() => { vi.useFakeTimers({ now: NOON, toFake: ['setTimeout', 'clearTimeout', 'Date'] }); clock = NOON; visible = true; page = new EventTarget(); });
afterEach(() => { servers.splice(0).forEach((s) => s.stop()); vi.useRealTimers(); });
const tick = async (ms = 0) => { clock += ms; await vi.advanceTimersByTimeAsync(ms); };
const calm = async () => { for (let i = 0; i < 4; i++) await tick(1500); };
async function live(o: MakeOptions = {}, lo: LiveOptions = {}) {
  const api = new FakeApi({ today: DAY, busy: true, ...o }); api.reuseIds = true;
  const s = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => visible, events: [page], onSignedOut: () => {}, store: null, ...lo }), log: SaveEvent[] = [];
  servers.push(s); s.onSave((e) => log.push(e)); await s.boot(); await calm(); api.calls = [];
  return { api, s, log };
}
type Kind = 'asset' | 'catRule' | 'flowRule';
/** Each kind of thing that has an id of its own: how to make, change, remove and name one. */
const KINDS: Record<Kind, { make: (s: LiveServer, n: number) => Undo; patch: (s: LiveServer, id: number, n: number) => Undo; del: (s: LiveServer, id: number) => Undo; rows: (get: (k: string) => any) => any[]; tag: (r: any) => string; path: RegExp }> = {
  asset: { make: (s, n) => s.createAsset({ name: 'A' + n, type: 'car', value: n, as_of: DAY }), patch: (s, id, n) => s.patchAsset(id, { value: n }), del: (s, id) => s.deleteAsset(id), rows: (g) => g(K.assets), tag: (r) => `${r.name}=${r.value}`, path: /manual-assets/ },
  catRule: { make: (s, n) => s.createCategoryRules('r', [{ pattern: 'zz' + n, category: 'kids' }], new Map()), patch: (s, id, n) => s.patchCategoryRule(id, { pattern: 'zz' + n, category: 'gifts' }), del: (s, id) => s.deleteCategoryRule(id), rows: (g) => g(K.categoryRules), tag: (r) => `${r.pattern}>${r.category}`, path: /category-rules/ },
  flowRule: { make: (s, n) => s.createFlowRules('f', [{ body: { pattern: 'zz' + n, flow: 'transfer' }, keys: new Set() }]), patch: (s, id, n) => s.patchFlowRule(id, { pattern: 'zz' + n, flow: 'fees' }), del: (s, id) => s.deleteFlowRule(id), rows: (g) => g(K.flowRules), tag: (r) => `${r.pattern}>${r.flow}`, path: /flow-rules/ },
};
const kinds = Object.keys(KINDS) as Kind[];
const here = (k: Kind, s: LiveServer) => KINDS[k].rows((x) => s.peek<any>(x)), there = (k: Kind, api: FakeApi) => KINDS[k].rows((x) => api.data.get[x]);
const tags = (k: Kind, rows: any[]) => rows.map(KINDS[k].tag).sort();
const cats = (txs: readonly any[]) => txs.map((t) => [t.id, t.category ?? null, t.category_manual]).sort((a, b) => a[0] - b[0]);
/** The screen shows what the server has. */
const agree = (api: FakeApi, s: LiveServer) => { for (const k of kinds) { const strip = (xs: any[]) => xs.map((r) => `${r.id}:${KINDS[k].tag(r)}`).sort(); expect(strip(here(k, s)), k).toEqual(strip(there(k, api))); } expect(cats(s.tx)).toEqual(cats(api.data.tx)); };
const open = (s: LiveServer) => s.tx.filter((t) => t.amount < 0 && !t.category && !t.is_transfer);
/** A server rule of the person, without the app. */
const rule = async (api: FakeApi, path: string, body: any) => (await api.fetch('/api' + path, { method: 'POST', body: JSON.stringify(body) })).json();

describe.each(kinds)('ids that are given away again: %s', (k) => {
  const kind = KINDS[k];
  it('an undone delete never takes a newer thing with it', async () => {
    const { api, s } = await live();
    kind.make(s, 11); await calm(); const old = here(k, s).find((r) => kind.tag(r).includes('11'))!.id;
    const u = kind.del(s, old); await calm(); kind.make(s, 22); await calm();
    expect(here(k, s).find((r) => kind.tag(r).includes('22'))!.id).toBe(old); // given away again
    u.undo(); await calm(); agree(api, s);
    const id = here(k, s).find((r) => kind.tag(r).includes('22'))!.id; kind.patch(s, id, 33); await calm();
    expect(tags(k, there(k, api)).filter((t) => /11|22|33/.test(t)).length).toBe(2); agree(api, s);
    expect(tags(k, there(k, api)).some((t) => t.includes('11') && !t.includes('33'))).toBe(true);
    kind.del(s, here(k, s).find((r) => kind.tag(r).includes('33'))!.id); await calm();
    const left = tags(k, there(k, api)); expect(left.some((t) => t.includes('11'))).toBe(true); expect(left.some((t) => /22|33/.test(t))).toBe(false); agree(api, s);
  });
  it.each(['newest first', 'oldest first'])('two deletes undone, %s', async (order) => {
    const { api, s } = await live(); kind.make(s, 11); await calm(); kind.make(s, 22); await calm();
    const before = tags(k, there(k, api)), [a, b] = [11, 22].map((n) => here(k, s).find((r) => kind.tag(r).includes(String(n)))!.id);
    const ua = kind.del(s, a!); await calm(); const ub = kind.del(s, b!); await calm();
    for (const u of order === 'newest first' ? [ub, ua] : [ua, ub]) { u.undo(); await calm(); }
    expect(tags(k, there(k, api))).toEqual(before); agree(api, s);
    for (const id of [a!, b!]) expect(here(k, s).some((r) => r.id === s.resolveId(k, id))).toBe(true);
  });
  it('an edit made before a delete is undone on the restored thing', async () => {
    const { api, s } = await live(); kind.make(s, 11); await calm(); const id = here(k, s).find((r) => kind.tag(r).includes('11'))!.id, before = tags(k, there(k, api));
    const e = kind.patch(s, id, 44); await calm(); const d = kind.del(s, id); await calm(); kind.make(s, 77); await calm(); d.undo(); await calm(); e.undo(); await calm();
    expect(tags(k, there(k, api)).filter((t) => !t.includes('77'))).toEqual(before); expect(tags(k, there(k, api)).some((t) => t.includes('77'))).toBe(true); agree(api, s);
  });
  it('an edit of something that is gone is refused, not sent to whoever has the id now', async () => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const id = here(k, s).find((r) => kind.tag(r).includes('11'))!.id, u = kind.patch(s, id, 44); await calm();
    await api.fetch(`/api${k === 'asset' ? '/manual-assets' : k === 'catRule' ? '/simplefin/category-rules' : '/flow-rules'}/${id}`, { method: 'DELETE' }); await s.refresh(); await calm();
    kind.make(s, 22); await calm(); const before = tags(k, there(k, api)); api.calls = []; u.undo(); await calm();
    expect(api.writes).toEqual([]); expect(log.at(-1)).toMatchObject({ type: 'failed', error: 'It is no longer there' }); expect(tags(k, there(k, api))).toEqual(before);
  });
  it('a delete whose answer was lost is not repeated on the next owner of the id', async () => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const id = here(k, s).find((r) => kind.tag(r).includes('11'))!.id;
    api.fail(/^DELETE/, 0, { after: true }); api.fail(/^DELETE/, 0, { times: 2 }); kind.del(s, id); await calm(); const f = log.at(-1)!; expect(f).toMatchObject({ type: 'failed', unsure: true });
    kind.make(s, 22); await calm(); expect(here(k, s).find((r) => kind.tag(r).includes('22'))!.id).toBe(id);
    f.retry!(); await calm(); expect(tags(k, there(k, api)).some((t) => t.includes('22'))).toBe(true); expect(log.at(-1)!.type).toBe('saved'); agree(api, s);
  });
  it('a create whose answer was lost, then Retry: one of it', async () => {
    const { api, s, log } = await live(), n = there(k, api).length; api.fail(/^POST/, 0, { after: true, times: 3 });
    const u = kind.make(s, 11); await calm(); const f = log.at(-1)!; expect(f).toMatchObject({ type: 'failed', unsure: true }); expect(there(k, api).length).toBe(n + 1); agree(api, s);
    f.retry!(); agree(api, s); await calm(); expect(there(k, api).length).toBe(n + 1); expect(log.at(-1)!.type).toBe('saved'); agree(api, s);
    u.undo(); await calm(); expect(there(k, api).length).toBe(n); agree(api, s);
  });
  it('a create whose answer was lost, seen, removed by hand, and then tried again: whoever has its id now is left alone', async () => {
    const { api, s, log } = await live(); api.fail(/^POST/, 0, { after: true, times: 3 }); const u = kind.make(s, 11); await calm(); const f = log.at(-1)!, id = here(k, s).find((r) => kind.tag(r).includes('11'))!.id;
    kind.del(s, id); await calm(); kind.make(s, 22); await calm(); expect(here(k, s).find((r) => kind.tag(r).includes('22'))!.id).toBe(id);
    f.retry!(); await calm(); agree(api, s); kind.patch(s, id, 33); await calm(); u.undo(); await calm(); expect(tags(k, there(k, api)).some((t) => t.includes('33'))).toBe(true); agree(api, s);
  });
  it('a create whose answer was lost, then Undo: none of it', async () => {
    const { api, s } = await live(), n = there(k, api).length; api.fail(/^POST/, 0, { after: true, times: 3 });
    const u = kind.make(s, 11); await calm(); u.undo(); await calm(); expect(there(k, api).length).toBe(n); agree(api, s);
  });
  it('Undo while a create is on its way, and its answer is lost', async () => {
    const { api, s, log } = await live(), n = there(k, api).length; api.fail(/^POST/, 0, { after: true, times: 3 });
    const go = api.hold(/^POST/), u = kind.make(s, 11); await tick(10); u.undo(); go(); await calm(); await calm();
    expect(log.at(-1)!.type).toBe('undone'); expect(there(k, api).length).toBe(n); agree(api, s);
  });
  it('the undo of a delete whose answer was lost, then Retry: one of it', async () => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const before = tags(k, there(k, api)), u = kind.del(s, here(k, s).find((r) => kind.tag(r).includes('11'))!.id); await calm();
    api.fail(/^POST/, 0, { after: true, times: 3 }); u.undo(); await calm(); const f = log.at(-1)!; expect(f).toMatchObject({ type: 'failed', unsure: true }); agree(api, s);
    f.retry!(); await calm(); expect(tags(k, there(k, api))).toEqual(before); expect(log.at(-1)!.type).toBe('undone'); agree(api, s);
  });
  it('an edit whose answer was lost while Undo was pressed', async () => {
    const { api, s } = await live(); kind.make(s, 11); await calm(); const before = tags(k, there(k, api));
    api.fail(/^PATCH/, 0, { after: true, times: 3 }); const go = api.hold(/^PATCH/), u = kind.patch(s, here(k, s).find((r) => kind.tag(r).includes('11'))!.id, 44); await tick(10); u.undo(); go(); await calm(); await calm();
    expect(tags(k, there(k, api))).toEqual(before); agree(api, s);
  });
  it('a delete whose answer was lost while Undo was pressed', async () => {
    const { api, s } = await live(); kind.make(s, 11); await calm(); const before = tags(k, there(k, api));
    api.fail(/^DELETE/, 0, { after: true, times: 3 }); const go = api.hold(/^DELETE/), u = kind.del(s, here(k, s).find((r) => kind.tag(r).includes('11'))!.id); await tick(10); u.undo(); go(); await calm(); await calm();
    expect(tags(k, there(k, api))).toEqual(before); agree(api, s);
  });
  it('a delete that is refused while Undo was pressed: it is simply still there', async () => {
    const { api, s } = await live(); kind.make(s, 11); await calm(); const id = here(k, s).find((r) => kind.tag(r).includes('11'))!.id;
    api.fail(/^DELETE/, 409, { detail: 'busy' }); const go = api.hold(/^DELETE/), u = kind.del(s, id); await tick(10); u.undo(); go(); await calm();
    agree(api, s); expect(here(k, s).some((r) => r.id === id)).toBe(true); kind.patch(s, id, 44); await calm(); expect(tags(k, there(k, api)).some((t) => t.includes('44'))).toBe(true); agree(api, s);
  });
});

/** A row of the kind made elsewhere: another device. */
const ELSEWHERE: Record<Kind, (api: FakeApi, n: number) => Promise<any>> = {
  asset: (api, n) => rule(api, '/manual-assets', { name: 'A' + n, type: 'car', value: n, as_of: DAY }),
  catRule: (api, n) => rule(api, '/simplefin/category-rules', { pattern: 'zz' + n, category: 'kids', priority: 100 }), flowRule: (api, n) => rule(api, '/flow-rules', { pattern: 'zz' + n, flow: 'transfer', applies_to: 'any', priority: 50 }),
};
const PATH: Record<Kind, string> = { asset: '/manual-assets/', catRule: '/simplefin/category-rules/', flowRule: '/flow-rules/' };
describe.each(kinds)('a delete meets only its own row: %s', (k) => {
  const kind = KINDS[k], of = (rows: any[], n: number) => rows.find((r) => kind.tag(r).includes(String(n)));
  it.each(['visibilitychange', 'pagehide'])('sent as the page goes (%s), it is not repeated on a newer row when the page lives on', async (how) => {
    const { api, s, log } = await live(); s.start(); kind.make(s, 11); await calm(); const id = of(here(k, s), 11).id, go = api.hold(/categories/);
    s.patchTransaction(open(s)[0]!.id, { category: 'kids' }); kind.del(s, id); await tick(10); expect(api.count(/^DELETE/)).toBe(0);
    visible = false; page.dispatchEvent(new Event(how)); await tick(10); expect(of(there(k, api), 11)).toBeUndefined();
    const other = await ELSEWHERE[k](api, 22); expect(other.id).toBe(id); // given away again
    go(); await calm(); visible = true; await s.refresh(); await calm();
    expect(of(there(k, api), 22)).toBeTruthy(); expect(log.filter((e) => e.type === 'failed')).toEqual([]); agree(api, s);
    const sent = api.calls.filter((c) => c.method === 'DELETE'); expect(sent.length).toBe(2); expect(new Set(sent.map((c) => c.key)).size).toBe(1); for (const c of sent) { expect(c.key).toBeTruthy(); expect(c.born).toBeTruthy(); }
  });
  it('also when the one sent as the page went never arrived', async () => {
    const { api, s } = await live(); s.start(); kind.make(s, 11); await calm(); const id = of(here(k, s), 11).id, go = api.hold(/categories/);
    s.patchTransaction(open(s)[0]!.id, { category: 'kids' }); kind.del(s, id); await tick(10); api.fail(/^DELETE/, 0); visible = false; page.dispatchEvent(new Event('pagehide')); await tick(10); expect(of(there(k, api), 11)).toBeTruthy();
    go(); await calm(); expect(of(there(k, api), 11)).toBeUndefined(); visible = true; await s.refresh(); await calm(); agree(api, s);
  });
  it('a row that was replaced elsewhere under the same id is neither deleted nor edited', async () => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const id = of(here(k, s), 11).id;
    await api.fetch('/api' + PATH[k] + id, { method: 'DELETE' }); expect((await ELSEWHERE[k](api, 22)).id).toBe(id);
    kind.patch(s, id, 33); await calm(); expect(of(there(k, api), 22)).toBeTruthy(); expect(of(there(k, api), 33)).toBeUndefined(); expect(log.at(-1)).toMatchObject({ type: 'failed', status: 404 });
    const t = await (async () => { const x = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [page], onSignedOut: () => {}, store: null }); servers.push(x); await x.boot(); await calm(); return x; })();
    await api.fetch('/api' + PATH[k] + id, { method: 'DELETE' }); expect((await ELSEWHERE[k](api, 44)).id).toBe(id);
    kind.del(t, id); await calm(); expect(of(there(k, api), 44)).toBeTruthy(); await t.refresh(); await calm(); agree(api, t);
  });
  it.each(['afterwards', 'on its way'])('one that found nothing is undone by nothing (Undo %s)', async (when) => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const id = of(here(k, s), 11).id, n = there(k, api).length;
    await api.fetch('/api' + PATH[k] + id, { method: 'DELETE' }); api.calls = []; const go = when === 'on its way' ? api.hold(/^DELETE/) : null, u = kind.del(s, id); await (go ? tick(10) : calm());
    u.undo(); go?.(); await calm(); expect(api.writes).toEqual([`DELETE ${PATH[k]}${id}`]); expect(there(k, api).length).toBe(n - 1); agree(api, s);
    if (!go) expect(log.at(-1)).toMatchObject({ type: 'failed', label: 'Undo: ' + u.label, error: 'It is no longer there' });
    expect(s.pending).toBe(0);
  });
  it('edit, delete, Undo, Undo without waiting: as it was', async () => {
    for (const hold of [null, /^DELETE/, /^PATCH/]) {
      const { api, s, log } = await live(); kind.make(s, 11); await calm(); const before = tags(k, there(k, api)), id = of(here(k, s), 11).id; log.length = 0;
      const go = hold ? api.hold(hold) : null, e = kind.patch(s, id, 44); if (!hold || hold.source === '^DELETE') await calm(); const d = kind.del(s, id); await (go ? tick(10) : calm());
      d.undo(); e.undo(); go?.(); await calm(); await calm();
      expect(tags(k, there(k, api)), String(hold)).toEqual(before); expect(log.filter((x) => x.type === 'failed'), String(hold)).toEqual([]); agree(api, s); expect(s.pending).toBe(0);
    }
  });
  it('and several edits, all undone in one go', async () => {
    const { api, s, log } = await live(); kind.make(s, 11); await calm(); const before = tags(k, there(k, api)), id = of(here(k, s), 11).id, us = [44, 55, 66].map((n) => kind.patch(s, id, n)); us.push(kind.del(s, id)); await calm();
    for (const u of us.reverse()) u.undo(); await calm(); await calm(); expect(tags(k, there(k, api))).toEqual(before); expect(log.filter((x) => x.type === 'failed')).toEqual([]); agree(api, s);
  });
});

it('an edit that fails after an undo leaves what the undo put back', async () => {
  const { api, s, log } = await live(), v = s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value, a = s.patchAsset(1, { value: 101 }); await calm();
  a.undo(); const b = s.patchAsset(1, { value: 102 }); const real = api.fetch; let n = 0;
  (s as any).o.fetch = async (u: any, i: any) => { if (i?.method === 'PATCH' && ++n > 1 && n < 5) throw new TypeError('Failed to fetch'); return real(u, i); };
  await calm(); expect(log.at(-1)).toMatchObject({ type: 'failed', unsure: true }); expect(api.data.get[K.assets].find((x: any) => x.id === 1).value).toBe(v);
  log.at(-1)!.retry!(); await calm(); expect(api.data.get[K.assets].find((x: any) => x.id === 1).value).toBe(102); b.undo(); await calm(); expect(api.data.get[K.assets].find((x: any) => x.id === 1).value).toBe(v); agree(api, s);
});

describe('categories', () => {
  it('rows are filed all or none; Retry, Undo and Discard put every one back', async () => {
    const { api, s, log } = await live(), xs = s.tx.filter((t) => t.category === 'dining' && !t.category_manual).slice(0, 3).map((t) => t.id), before = cats(api.data.tx);
    api.fail(/categories/, 500, { detail: 'busy' }); const u = s.patchTransaction(xs, { category: 'gifts' }); await calm(); expect(cats(api.data.tx)).toEqual(before); agree(api, s);
    log.at(-1)!.retry!(); await calm(); expect(api.data.tx.filter((t) => t.category === 'gifts' && t.category_manual).length).toBeGreaterThanOrEqual(3); agree(api, s);
    u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(before); agree(api, s);
    // the answer lost, read again since, then thrown away
    api.fail(/categories/, 0, { after: true, times: 3 }); s.patchTransaction(xs, { category: 'gifts' }); await calm(); agree(api, s); expect(cats(api.data.tx)).not.toEqual(before);
    log.at(-1)!.discard!(); await calm(); expect(cats(api.data.tx)).toEqual(before); agree(api, s);
  });
  it('Undo on the way, answer lost: the server is put back too', async () => {
    const { api, s } = await live(), t = s.tx.find((x) => x.category === 'dining' && !x.category_manual)!, before = cats(api.data.tx);
    api.fail(/categories/, 0, { after: true, times: 3 }); const go = api.hold(/categories/), u = s.patchTransaction(t.id, { category: 'gifts' }); await tick(10); u.undo(); go(); await calm(); await calm();
    expect(cats(api.data.tx)).toEqual(before); agree(api, s);
  });
  it('a row a rule had filed is not pinned by Undo, whatever else has drifted', async () => {
    const { api, s } = await live(); const r = s.peek<any[]>(K.categoryRules)!.find((x) => x.category === 'groceries'); await api.fetch(`/api/simplefin/category-rules/${r.id}`, { method: 'DELETE' }); await s.refresh(); await calm(); expect(s.drift()).toBeGreaterThan(0);
    const before = cats(api.data.tx), t = s.tx.find((x) => x.category === 'dining' && !x.category_manual)!, u = s.patchTransaction(t.id, { category: 'gifts' }); expect(u.exact).toBe(true); await calm(); u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(before); agree(api, s);
  });
  it('Undo leaves a row alone that another device has filed since', async () => {
    const { api, s } = await live(), [a, b] = open(s).map((t) => t.id), u = s.patchTransaction([a!, b!], { category: 'gifts' }); await calm();
    await api.fetch(`/api/simplefin/transactions/${a}`, { method: 'PATCH', body: JSON.stringify({ category: 'pets' }) }); u.undo(); await calm();
    expect(api.data.tx.find((t) => t.id === a)!.category).toBe('pets'); expect(api.data.tx.find((t) => t.id === b)!.category).toBe(null); agree(api, s);
  });
  it('undone oldest first, each row ends where it began', async () => {
    const { api, s } = await live(), id = open(s)[0]!.id, before = cats(api.data.tx), u = ['gifts', 'pets', 'kids'].map((category) => s.patchTransaction(id, { category })); await calm();
    for (const x of u) { x.undo(); await calm(); } expect(cats(api.data.tx)).toEqual(before); agree(api, s);
  });
});

describe('category rules', () => {
  const drifting = async () => { const x = await live(); const r = x.s.peek<any[]>(K.categoryRules)!.find((y) => y.category === 'groceries'); await x.api.fetch(`/api/simplefin/category-rules/${r.id}`, { method: 'DELETE' }); await x.s.refresh(); await calm(); x.api.calls = []; expect(x.s.drift()).toBeGreaterThan(0); return x; };
  it('a new rule files the rows its preview listed and no other, also when rows have drifted; Undo is exact', async () => {
    const { api, s } = await drifting(), before = cats(api.data.tx), td = tidy(s), p = td.previewRule('trailhead', { category: 'shopping' }), want = td.server.claims([{ pattern: 'trailhead', category: 'shopping' }]);
    expect(p.count).toBeGreaterThan(0); const u = td.createRule({ pattern: 'trailhead', category: 'shopping' }); expect(u.exact).toBe(true); await calm();
    const was = new Map(before.map((x) => [x[0], x])), moved = api.data.tx.filter((t) => (t.category ?? null) !== was.get(t.id)![1]).map((t) => t.id).sort();
    expect(moved).toEqual([...want.keys()].sort()); for (const r of p.rows) expect(moved).toContain(r.id); agree(api, s);
    u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(before); agree(api, s);
  });
  it('undoing a deletion adds the rule back and files nothing', async () => {
    const { api, s } = await drifting(), before = cats(api.data.tx), r = s.peek<any[]>(K.categoryRules)!.find((x) => x.category === 'dining'), n = api.data.get[K.categoryRules].length;
    const u = s.deleteCategoryRule(r.id); await calm(); u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(before); expect(api.data.get[K.categoryRules].length).toBe(n); expect(api.writes.some((w) => /categorize/.test(w))).toBe(false); agree(api, s);
  });
  it('a restored rule keeps its place among equals: no row moves', async () => {
    const { api, s } = await live(); const a = await rule(api, '/simplefin/category-rules', { pattern: 'trailhead', category: 'kids', priority: 100 }); await rule(api, '/simplefin/category-rules', { pattern: 'trail', category: 'gifts', priority: 100 }); await rule(api, '/simplefin/categorize', undefined); await s.refresh(); await calm();
    const before = cats(api.data.tx); expect(before.some((x) => x[1] === 'kids')).toBe(true); const u = s.deleteCategoryRule(a.id); await calm(); u.undo(); await calm(); await rule(api, '/simplefin/categorize', undefined); expect(cats(api.data.tx)).toEqual(before); await s.refresh(); await calm(); expect(s.drift()).toBe(0);
  });
  it('an edited rule that the server refuses is still there, unchanged', async () => {
    const { api, s, log } = await live(), old = s.peek<any[]>(K.categoryRules)!.find((r) => r.category === 'groceries'), rows = cats(api.data.tx), rules = JSON.stringify(api.data.get[K.categoryRules]);
    s.patchCategoryRule(old.id, { pattern: 'python-refuses', category: 'groceries', priority: old.priority }); await calm();
    expect(log.at(-1)).toMatchObject({ type: 'failed', status: 400 }); expect(JSON.stringify(api.data.get[K.categoryRules])).toBe(rules); expect(cats(api.data.tx)).toEqual(rows); agree(api, s);
  });
  it('an edited rule files what follows from it, and only that; Undo is exact', async () => {
    const { api, s } = await drifting(), old = s.peek<any[]>(K.categoryRules)!.find((r) => r.category === 'dining'), rows = cats(api.data.tx), rules = JSON.stringify(api.data.get[K.categoryRules]);
    const claims = s.editClaims(old.id, { pattern: old.pattern, category: 'gifts', priority: old.priority }); expect(claims.size).toBeGreaterThan(0);
    const u = s.patchCategoryRule(old.id, { pattern: old.pattern, category: 'gifts', priority: old.priority }); await calm();
    const was = new Map(rows.map((x) => [x[0], x])); expect(api.data.tx.filter((t) => (t.category ?? null) !== was.get(t.id)![1]).map((t) => t.id).sort()).toEqual([...claims.keys()].sort()); agree(api, s); expect(s.resolveId('catRule', old.id)).toBe(old.id);
    u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(rows); expect(JSON.stringify(api.data.get[K.categoryRules])).toBe(rules); agree(api, s);
  });
  it('Undo while a rule is on its way and the filing fails: the rule does not stay', async () => {
    const { api, s } = await live(), rows = cats(api.data.tx), n = api.data.get[K.categoryRules].length; api.fail(/categorize/, 500, { detail: 'busy' });
    const go = api.hold(/category-rules/), u = tidy(s).createRule({ pattern: 'trailhead', category: 'shopping' }); await tick(10); u.undo(); go(); await calm();
    expect(api.data.get[K.categoryRules].length).toBe(n); expect(cats(api.data.tx)).toEqual(rows); agree(api, s);
  });
  it('the filing lost its answer: Undo still puts every row back', async () => {
    const { api, s, log } = await live(), rows = cats(api.data.tx); api.fail(/categorize/, 0, { after: true, times: 3 });
    const u = tidy(s).createRule({ pattern: 'trailhead', category: 'shopping' }); await calm(); expect(log.at(-1)!.type).toBe('failed'); agree(api, s); u.undo(); await calm(); expect(cats(api.data.tx)).toEqual(rows); expect(api.data.get[K.categoryRules].some((r: any) => r.pattern === 'trailhead')).toBe(false); agree(api, s);
  });
  it('a pattern Python would refuse, or that could hang the page, is not valid here', async () => {
    const { s } = await live();
    for (const p of ['(?<shop>green) grocer', '\\p{L}+', '(\\w+ ?)+:', '(a+)+$', '(a|aa)+b', '(?:.*x){9,}', '.*.*.*.*.*y']) { expect(patternProblem(p), p).toBeTruthy(); expect(safeRegex(p)).toBe(null); const v = tidy(s).previewRule(p, { category: 'kids' }); expect(v.valid).toBe(false); expect(v.error).toBeTruthy(); expect(tidy(s).previewFlow({ pattern: p, flow: 'fees' }).valid).toBe(false); }
    for (const r of [...s.peek<any[]>(K.categoryRules)!, ...s.peek<any[]>(K.flowRules)!]) expect(patternProblem(r.pattern), r.pattern).toBe(null);
    for (const p of ["\\bcoffee\\W+co\\b", '(?:^|\\s)tst\\*', 'whole\\s*foods', '\\bsq \\*', 'a.*b|c.*d|e.*f|g.*h|i.*j|k.*l', '[a-z]+\\d{3,}', '(?:foo|bar) ?\\d+', 'trader joe\\W?s']) expect(patternProblem(p), p).toBe(null);
  });
  it('a stored rule that could hang the page is passed over, not run', async () => {
    const { api, s } = await live(); api.data.get[K.categoryRules] = [...api.data.get[K.categoryRules], { id: 77, pattern: '(\\w+ ?)+:', category: 'kids', priority: 1, source: 'user', created_at: DAY + 'T00:00:00' }]; await s.refresh(); await calm();
    const t0 = performance.now(); s.drift(); tidy(s).queue('12m'); expect(performance.now() - t0).toBeLessThan(2000);
  });
});

describe('flow rules', () => {
  it('a restored rule keeps its place among equals: no row moves', async () => {
    const { api, s } = await live(); const led = async () => JSON.stringify(((await (await api.fetch('/api/cashflow/ledger?start=2026-01-01&end=2026-12-31&limit=10000')).json()) as any).rows.map((r: any) => [r.key, r.flow]));
    const a = await rule(api, '/flow-rules', { pattern: 'zelle payment', flow: 'transfer', applies_to: 'any', priority: 50 }); await rule(api, '/flow-rules', { pattern: 'zelle', flow: 'fees', applies_to: 'any', priority: 50 }); await s.refresh(); await calm();
    const before = await led(), u = s.deleteFlowRule(a.id); expect(u.exact).toBe(true); await calm(); expect(await led()).not.toBe(before); u.undo(); await calm(); expect(await led()).toBe(before); agree(api, s);
  });
  it('an undone edit of a built-in rule is built in again', async () => {
    const { api, s } = await live(), r = { ...s.peek<any[]>(K.flowRules)![0] }; api.data.get[K.flowRules][0].source = 'default'; await s.refresh(); await calm();
    const u = s.patchFlowRule(r.id, { priority: 7 }); await calm(); expect(api.data.get[K.flowRules][0].source).toBe('user'); u.undo(); await calm(); expect(api.data.get[K.flowRules][0]).toMatchObject({ ...r, source: 'default' });
  });
});

describe('pairs', () => {
  const pick = (s: LiveServer) => s.activities.find((a) => a.description!.startsWith('Electronic'))!;
  it('an exclude whose answer was lost: Undo takes it back, Retry knows its pair', async () => {
    for (const how of ['undo', 'retry'] as const) {
      const { api, s, log } = await live(), a = pick(s).id; api.fail(/exclude/, 0, { after: true, times: 3 }); const u = s.excludeActivity(a); await calm();
      const on = () => api.data.activities.find((x) => x.id === a)!.transfer_pair_id, mine = () => s.activities.find((x) => x.id === a)!.transfer_pair_id; expect(on()).toMatch(/^IGNORE-/); expect(mine()).toBe(on());
      if (how === 'retry') { log.at(-1)!.retry!(); await calm(); expect(log.at(-1)!.type).toBe('saved'); expect(mine()).toBe(on()); }
      u.undo(); await calm(); expect(on()).toBe(null); expect(mine()).toBe(null);
    }
  });
});

describe('the queue', () => {
  it('a listener that throws does not stop it', async () => {
    const { api, s, log } = await live(), noise = vi.spyOn(console, 'error').mockImplementation(() => {}); let n = 1; s.subscribe((w) => { if (w === 'saved' && n-- > 0) throw new Error('render'); }); s.onSave((e) => { if (e.type === 'saved') throw new Error('toast'); });
    s.createAsset({ name: 'I1', type: 'car', value: 1, as_of: DAY }); await calm(); s.createAsset({ name: 'I2', type: 'car', value: 2, as_of: DAY }); await calm();
    expect(api.data.get[K.assets].map((a: any) => a.name)).toEqual(expect.arrayContaining(['I1', 'I2'])); expect(s.pending).toBe(0); expect(log.filter((e) => e.type === 'saved').length).toBe(2); noise.mockRestore();
  });
  it('an answer nobody expected is a failed change, and the next one goes on', async () => {
    const { api, s, log } = await live(), boom = vi.spyOn(s as any, 'takeRows').mockImplementationOnce(() => { throw new Error('what is this'); });
    s.patchTransaction(open(s)[0]!.id, { category: 'kids' }); s.patchAsset(1, { value: 9 }); await calm(); expect(log.map((e) => e.type)).toEqual(['pending', 'pending', 'failed', 'saved']); expect(s.pending).toBe(0); agree(api, s); boom.mockRestore();
  });
  it('every change has an id of its own; labels may repeat', async () => {
    const { s, log } = await live(), [a, b] = open(s), u = [a!, b!].map((t) => s.patchTransaction(t.id, { category: 'gifts' })); await calm();
    expect(new Set(u.flatMap((x) => x.ids!)).size).toBe(2); expect(u[0]!.label).toBe(u[1]!.label); expect(log.filter((e) => e.type === 'saved').map((e) => e.id)).toEqual(u.flatMap((x) => x.ids!)); expect(combineUndo('both', u).ids).toEqual(u.flatMap((x) => x.ids!));
  });
  it('the undo a failure hands out undoes that change, not another with the same words', async () => {
    const { api, s, log } = await live(), [a, b] = open(s).map((t) => t.id); api.fail(/categories/, 500, { detail: 'busy' }); s.patchTransaction(a!, { category: 'gifts' }); s.patchTransaction(b!, { category: 'gifts' }); await calm();
    const f = log.find((e) => e.type === 'failed')!; f.retry!(); await calm(); f.undo!(); await calm(); expect(api.data.tx.find((t) => t.id === a)!.category).toBe(null); expect(api.data.tx.find((t) => t.id === b)!.category).toBe('gifts'); agree(api, s);
  });
  it('waits and is sent when the page is put aside or closed, once', async () => {
    const { api, s } = await live(); s.start(); const go = api.hold(/PATCH \/manual-assets/); s.patchAsset(1, { value: 5 }); s.createAsset({ name: 'Boat', type: 'other', value: 7, as_of: DAY }); s.patchTransaction(open(s)[0]!.id, { category: 'kids' }); await tick(10); expect(api.writes.length).toBe(1);
    visible = false; page.dispatchEvent(new Event('visibilitychange')); page.dispatchEvent(new Event('pagehide')); await tick(10); expect(api.writes.length).toBe(3); expect(api.data.get[K.assets].length).toBe(3);
    // and should the page live on, nothing happens twice
    go(); await calm(); expect(api.data.get[K.assets].length).toBe(3); visible = true; await s.refresh(); await calm(); agree(api, s);
  });
  it('an edit a sign-in came between is offered again afterwards, and saved once', async () => {
    const box = new Map<string, string>(), store = { getItem: (k: string) => box.get(k) ?? null, setItem: (k: string, v: string) => { box.set(k, v); }, removeItem: (k: string) => { box.delete(k); } };
    const { api, s } = await live({}, { store }); api.signedOut = true; s.createAsset({ name: 'Boat', type: 'other', value: 9, as_of: DAY }); s.patchAsset(1, { value: 3 }); await calm(); expect(api.data.get[K.assets].length).toBe(2); expect(s.pending).toBe(0);
    api.signedOut = false; const t = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [page], store }), log: SaveEvent[] = []; servers.push(t); t.onSave((e) => log.push(e)); await t.boot(); await calm();
    expect(log.map((e) => [e.type, e.label])).toEqual([['failed', 'Added'], ['failed', 'Saved']]); expect(log[0]!.error).toBe('You were signed out'); expect(api.data.get[K.assets].length).toBe(2);
    log[0]!.retry!(); log[1]!.retry!(); await calm(); expect(api.data.get[K.assets].length).toBe(3); expect(api.data.get[K.assets].find((a: any) => a.id === 1).value).toBe(3); agree(api, t);
    const again = new LiveServer({ fetch: api.fetch as any, now: () => clock, visible: () => true, events: [page], store }), l2: SaveEvent[] = []; servers.push(again); again.onSave((e) => l2.push(e)); await again.boot(); expect(l2).toEqual([]);
  });
  it('an edit of one field does not touch what changed elsewhere meanwhile', async () => {
    const { api, s } = await live(); await api.fetch('/api/manual-assets/1', { method: 'PATCH', body: JSON.stringify({ value: 455_000 }) }); const u = s.patchAsset(1, { notes: 'roof' }); await calm();
    expect(api.data.get[K.assets].find((a: any) => a.id === 1)).toMatchObject({ value: 455_000, notes: 'roof' }); u.undo(); await calm(); expect(api.data.get[K.assets].find((a: any) => a.id === 1).value).toBe(455_000); agree(api, s);
  });
  it('edits of one field undone in any order end where they began', async () => {
    for (const order of [[0, 1, 2], [2, 1, 0], [1, 2, 0]]) { const { api, s } = await live(), v = s.peek<any[]>(K.assets)!.find((a) => a.id === 1).value, u = [1, 2, 3].map((n) => s.patchAsset(1, { value: n })); await calm(); for (const i of order) { u[i]!.undo(); await calm(); } expect(api.data.get[K.assets].find((a: any) => a.id === 1).value).toBe(v); agree(api, s); }
  });
});

describe('a bank sync', () => {
  it('goes by what the server says now, not by what this tab remembers', async () => {
    const { api, s } = await live(); clock = Date.parse(DAY + 'T23:30:00Z'); expect(s.syncGuard('bank').ok).toBe(true);
    api.data.get[K.stats] = { ...api.data.get[K.stats], simplefin_last_attempt: DAY + 'T23:29:00' }; await expect(s.sync('all')).rejects.toMatchObject({ minutesAgo: 1 }); expect(api.writes).toEqual([]);
  });
  it('asks first when nobody knows when the last one was', async () => {
    const { api, s } = await live(); api.fail(/GET \/stats/, 500, { detail: 'x', times: 9 }); const p = s.sync('bank'); await expect(p).rejects.toBeInstanceOf(SyncGuardError); await expect(p).rejects.toMatchObject({ minutesAgo: null });
    api.faults = []; api.data.get[K.stats] = { ...api.data.get[K.stats], simplefin_last_attempt: null }; await expect(s.sync('bank')).rejects.toMatchObject({ minutesAgo: null }); expect(api.writes).toEqual([]);
    const b = s.sync('brokerage'); await calm(); await b; expect(api.writes).toEqual(['POST /sync']);
  });
});

describe('at random', () => {
  // a small generator, so a failing run can be repeated
  const rng = (n: number) => () => { n = (n * 1664525 + 1013904223) >>> 0; return n / 2 ** 32; };
  it.each(Array.from({ length: Number(process.env.SEEDS ?? 12) }, (_, i) => i + 1))('edits, lost answers, retries and undos: screen and server agree, and undoing all of it gives back what was (%i)', async (seed) => {
    const { api, s, log } = await live(), r = rng(seed), pickOf = <X>(xs: readonly X[]) => xs[Math.floor(r() * xs.length)]!, undos: Undo[] = [];
    const before = { rows: cats(api.data.tx), ...Object.fromEntries(kinds.map((k) => [k, tags(k, there(k, api))])) }; let n = 100;
    for (let i = 0; i < 40; i++) {
      const what = r(), k = pickOf(kinds);
      if (r() < 0.25) api.fail(/^(POST|PATCH|DELETE)/, 0, { after: r() < 0.6, times: r() < 0.5 ? 1 : 3 });
      if (what < 0.25) undos.push(KINDS[k].make(s, ++n));
      else if (what < 0.5) { const x = here(k, s); if (x.length) undos.push(KINDS[k].patch(s, pickOf(x).id, ++n)); }
      else if (what < 0.7) { const x = here(k, s); if (x.length > 1) undos.push(KINDS[k].del(s, pickOf(x).id)); }
      else if (what < 0.9) undos.push(s.patchTransaction([pickOf(s.tx).id, pickOf(s.tx).id], { category: pickOf(['gifts', 'kids', null]) }));
      else undos.push(tidy(s).createRule({ pattern: pickOf(['trailhead', 'mossy oak', 'blue heron']), category: pickOf(['pets', 'fees']) }));
      if (r() < 0.6) { await calm(); await calm(); for (const e of log.splice(0)) if (e.type === 'failed' && e.status === 0) e.retry?.(); await calm(); } else await tick(Math.floor(r() * 400));
      if (r() < 0.15 && undos.length) pickOf(undos).undo();
    }
    await calm(); await calm(); api.faults = [];
    // everything that failed is tried again until it is through or refused
    for (let round = 0; round < 6; round++) { for (const e of log.splice(0)) if (e.type === 'failed' && e.status === 0) e.retry?.(); await calm(); await calm(); }
    await s.refresh(); await calm(); agree(api, s); expect(s.pending).toBe(0);
    for (const u of [...undos].reverse()) { u.undo(); await calm(); for (const e of log.splice(0)) if (e.type === 'failed' && e.status === 0) { e.retry?.(); await calm(); } }
    await s.refresh(); await calm(); agree(api, s);
    expect({ rows: cats(api.data.tx), ...Object.fromEntries(kinds.map((k) => [k, tags(k, there(k, api))])) }).toEqual(before);
  });
});
