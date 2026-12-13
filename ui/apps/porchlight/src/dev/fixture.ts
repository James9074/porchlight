/**
 * The app on made-up data, without a server: for a demo (`npm run demo`), development and tests. Never in a production build.
 * In mode "fixture" it is always on; in development, with `?fixture`.
 *
 *   /?fixture&today=2031-03-02&hour=11&years=4&simplefin=0&live=0&empty
 *   &slow=1500   every answer waits        &hold=bills   answers that match wait until __fake.go()
 *   &fail=regex  matching requests get 502 &offline      nothing answers
 *   &lag=detail | intraday   answers still of the session before, as around the open
 *   &busy        pay split between two accounts, a bank linked twice, shops not filed yet
 *   &names=long  account and merchant names far longer than usual    &twins  everything twice: same names, days and amounts
 *
 * window.__fake: the API (offline, signedOut, fail(), calls, writes). window.__clock: set(ms) moves time. window.__server: the server.
 */
import { K, LiveServer, accountList, addDays, billList, spending, subscriptionList } from '@fm/data';
import { FakeApi } from '../../../../fixtures/api';
import { make, type MakeOptions } from '../../../../fixtures/make';
import { twins } from '../../../../fixtures/twins';
import { PAGES, PLACES, enc } from '../lib/nav.svelte';

/** The demo's today: a Friday with a week of the month left. */
const DAY = '2026-11-20';
const LONG = ' and the Very Long Name of Something Incorporated of Western Nowhere';

/** Every screen of this household, as addresses: each place and page, and one of each thing that can be opened. */
function routes(s: LiveServer): string[] {
  const sp = spending(s), rows = sp.everything, out = rows.filter((r) => r.spend && r.out > 0), at = (n: string, k?: string | null) => (k ? [`${n}-${enc(k)}`] : []);
  const groups = new Map(accountList(s).map((a) => [a.group, a.key]));
  const subs = subscriptionList(s), open = out.find((r) => r.uncategorized);
  return [...PLACES, ...PAGES.filter((p) => p !== 'category' && p !== 'account'), ...at('category', out[0]?.node), 'category-uncategorized', ...[...groups.values()].flatMap((k) => at('account', k)), ...at('tx', out[0]?.key), ...at('tx', open?.key), ...at('tx', rows.find((r) => r.source === 'brokerage')?.key), ...at('merchant', out[0]?.merchantKey), ...at('bill', billList(s).find((b) => !b.subscriptionId)?.id), ...at('sub', subs.active[0]?.id), ...at('day', out[0]?.date)];
}

export async function fixtureServer(q: URLSearchParams): Promise<LiveServer> {
  const num = (k: string, d: number) => (q.has(k) ? Number(q.get(k)) : d), off = (k: string) => q.get(k) === '0';
  const hm = q.get('at'), data = make({ today: q.get('today') || DAY, at: hm ?? `${String(Math.min(23, num('hour', 14))).padStart(2, '0')}:00`, years: num('years', 3), ...(off('simplefin') ? { simplefin: false } : {}), ...(off('live') ? { live: false } : {}), ...(off('session') ? { session: false } : {}), ...(q.has('lag') ? { lag: q.get('lag') as MakeOptions['lag'] } : {}), ...(q.has('seed') ? { seed: num('seed', 7) } : {}), ...(q.has('busy') ? { busy: true } : {}), ...(q.has('empty') ? { empty: true } : {}) });
  const api = new FakeApi(q.has('twins') ? twins(data) : data);
  // New York clock, close enough for tests: UTC−5.
  const h = num('hour', 14) + 5, base = hm ? data.nowMs! : Date.parse(`${h > 23 ? addDays(api.data.today, 1) : api.data.today}T${String(h % 24).padStart(2, '0')}:00:00Z`);
  if (q.get('names') === 'long') {
    for (const k of [K.accounts, K.sfAccounts, K.assets]) for (const a of (api.data.get[k] ?? []) as { name: string }[]) a.name += LONG;
    for (const t of api.data.tx) if (t.id % 3 === 0) { t.description = t.description.replace(/ [A-Z]{2}$/, '') + LONG.toUpperCase(); if (t.payee) t.payee += LONG; }
  }
  if (q.has('offline')) api.offline = true;
  if (q.has('signedout')) api.signedOut = true;
  if (q.has('fail')) api.fail(new RegExp(q.get('fail')!), 502, { times: Infinity });
  let go!: () => void; const gate = new Promise<void>((r) => { go = r; }), hold = q.has('hold') ? new RegExp(q.get('hold')!) : null, slow = num('slow', 0);
  const w = window as unknown as Record<string, unknown>, t0 = performance.now(); let skew = 0;
  const now = () => base + skew + performance.now() - t0;
  const server = new LiveServer({
    now, onSignedOut: (url) => { w.__signedOut = url; },
    fetch: (async (u: RequestInfo | URL, init?: RequestInit) => {
      const s = Number((w.__slow as number | undefined) ?? slow);
      if (s) await new Promise((r) => setTimeout(r, s));
      if (hold?.test(String(u))) await gate;
      if (init?.signal?.aborted) throw new DOMException('aborted', 'AbortError');
      return api.fetch(u, init);
    }) as typeof fetch,
  });
  w.__fake = Object.assign(api, { go }); w.__clock = { now, set: (ms: number) => { skew += ms - now(); } }; w.__server = server; w.__routes = () => routes(server);
  return server;
}
