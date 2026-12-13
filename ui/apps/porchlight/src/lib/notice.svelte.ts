/** What the figures on screen need said about them: no connection, a session that ended, late prices, feeds that stopped. One at a time, worst first. */
import { freshness } from '@fm/data';
import { app } from './app.svelte';
import { fmtDate, stamp } from './fmt';
export interface Notice { kind: 'signed-out' | 'offline' | 'error' | 'late' | 'feeds'; /** On a phone. */ text: string; /** In the sidebar. */ short: string; action: string; busy: boolean; run: () => void }

/** A minute on an open market, ten when it is closed: the pace prices are read at, with a little air. */
const LATE_OPEN = 100_000, LATE_CLOSED = 660_000;

class NoticeState {
  /** A dropped request or two is not news: the kind shown follows the kind found after a moment. */
  private shown = $state('');
  private found = $derived.by((): Notice | null => {
    if (app.status !== 'ready') return null;
    const l = app.live, c = l?.connection ?? 'online', at = l?.at ? stamp(l.at, app.today) : '', asOf = at ? `, as of ${at}` : '';
    const refresh = { action: app.refreshing ? 'Trying…' : 'Retry', busy: app.refreshing, run: () => void app.refresh() };
    if (c === 'signed-out') return { kind: 'signed-out', text: `Signed out${asOf}`, short: 'Signed out', action: 'Sign in', busy: false, run: app.signIn };
    if (c === 'offline') return { kind: 'offline', text: `Offline${asOf}`, short: at ? `Offline, ${at}` : 'Offline', ...refresh };
    const s = app.s as { marketOpen?: boolean }, old = !!l?.at && l.behind && app.clock - l.at > (s.marketOpen ? LATE_OPEN : LATE_CLOSED);
    if (c === 'error' && (old || app.refreshFailed)) return { kind: 'error', text: `Could not reach the server${asOf}`, short: at ? `As of ${at}` : 'No answer', ...refresh };
    if (old) return { kind: 'late', text: `As of ${at}`, short: `As of ${at}`, action: app.refreshing ? 'Refreshing…' : 'Refresh', busy: app.refreshing, run: () => void app.refresh() };
    // Everything that reports by itself has stopped: not one bad login, all of them.
    const f = freshness(app.s).feeds, own = f.filter((x) => x.kind === 'brokerage'), sf = f.filter((x) => x.kind === 'bank' || x.kind === 'card');
    if (!app.blank && own.length + sf.length > 1 && [...own, ...sf].every((x) => x.state !== 'ok')) {
      const days = [...own, ...sf].flatMap((x) => (x.lastData ? [x.lastData] : [])).sort(), last = own[0]?.lastData ?? days[days.length - 1]; if (!last) return null;
      const who = [...(sf.length ? [sf.some((x) => x.kind === 'card') ? (sf.some((x) => x.kind === 'bank') ? 'Banks, cards' : 'Cards') : 'Banks'] : []), ...(own.length ? [own[0]!.label] : [])].join(' and ');
      return { kind: 'feeds', text: `${who} as of ${fmtDate(last)}`, short: `As of ${fmtDate(last)}`, action: app.syncWord('all', 'Sync'), busy: app.syncing, run: () => void app.sync('all') };
    }
    return null;
  });
  get now(): Notice | null { const n = this.found; return n && (n.kind === 'feeds' || n.kind === this.shown) ? n : null; }
  /** Call inside an $effect. */
  watch(): () => void { const k = this.found?.kind ?? ''; const t = setTimeout(() => { this.shown = k; }, 1200); return () => clearTimeout(t); }
}
export const notice = new NoticeState();
