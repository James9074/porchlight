"""SimpleFIN client wrapper + sync logic.

SimpleFIN aggregates bank + credit-card data via a single Access URL
(Basic-auth-baked) that the user obtained by claiming a setup token at
their SimpleFIN bridge provider. We pull `/accounts` periodically and
upsert into our own tables.

Mirrors the structure of `snaptrade_sync.py` so tests can substitute a
fake API and the daily scheduler hook is uniform.
"""
from __future__ import annotations
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone, timedelta
from typing import Any, Optional, Protocol


@dataclass
class SimpleFINSyncResult:
    accounts_upserted: int = 0
    transactions_inserted: int = 0
    transfers_paired: int = 0
    snapshots_taken: int = 0
    errors: list[str] = field(default_factory=list)
    # False when an older history window failed, i.e. the requested
    # lookback wasn't fully fetched.
    history_complete: bool = True


@dataclass
class SimpleFINBackfillResult:
    accounts_processed: int = 0
    snapshots_written: int = 0
    earliest_date: Optional[date] = None
    latest_date: Optional[date] = None
    warnings: list[str] = field(default_factory=list)


class SimpleFINAPI(Protocol):
    """Just one read endpoint — the protocol exists so tests can fake it."""
    def get_accounts(
        self,
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
        pending: bool = False,
        balances_only: bool = False,
    ) -> dict: ...


class SimpleFINClient(SimpleFINAPI):
    """Real SimpleFIN client. Reads access URL from env."""
    def __init__(self, access_url: Optional[str] = None,
                 timeout: float = 30.0):
        self.access_url = (access_url
                           or os.environ.get("SIMPLEFIN_ACCESS_URL", "")
                           ).rstrip("/")
        self.timeout = timeout

    def _ensure(self):
        if not self.access_url:
            raise RuntimeError(
                "SIMPLEFIN_ACCESS_URL not set. Claim a setup token at your "
                "SimpleFIN bridge provider and set the resulting Access URL."
            )

    def get_accounts(
        self,
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
        pending: bool = False,
        balances_only: bool = False,
    ) -> dict:
        self._ensure()
        # Lazy import — keeps test envs from needing requests.
        import requests
        params: dict[str, Any] = {}
        if start_ts is not None:
            params["start-date"] = start_ts
        if end_ts is not None:
            params["end-date"] = end_ts
        if pending:
            params["pending"] = 1
        if balances_only:
            params["balances-only"] = 1
        # Access URL has Basic Auth credentials embedded; requests handles
        # the user:pass@host extraction automatically.
        resp = requests.get(
            f"{self.access_url}/accounts",
            params=params,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()


# -----------------------------------------------------------------------
# Pure sync logic (DB ops). Takes an API protocol so it's testable.
# -----------------------------------------------------------------------
def _kind_from_balance(balance: float) -> str:
    """Heuristic: negative balance ⇒ credit card. Set once on insert.
    Subsequent syncs do NOT recompute kind — so an account that's
    momentarily over-paid (positive CC balance after refund) stays
    classified as credit_card. The user can change it with
    PATCH /api/simplefin/accounts/{id}."""
    return "credit_card" if balance < 0 else "bank"


def _scrub_url(msg: str, url: str) -> str:
    """Strip Basic-Auth creds from any access-URL substrings in `msg`.

    `requests` includes the full request URL in HTTPError messages, and
    SimpleFIN access URLs embed `user:password@host`. Without scrubbing,
    a 401/timeout would leak credentials into the API response that the
    settings page renders verbatim.
    """
    if not url:
        return msg
    try:
        from urllib.parse import urlparse, urlunparse
        p = urlparse(url)
        if p.username or p.password:
            sanitized = urlunparse(p._replace(netloc=p.hostname or ""))
            return msg.replace(url, sanitized)
    except Exception:
        pass
    return msg


def _ts_to_dt(ts: Any) -> Optional[datetime]:
    """SimpleFIN timestamps are unix seconds. Coerce to aware UTC datetime."""
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None


def _parse_amount(v: Any) -> float:
    """SimpleFIN amounts arrive as strings ("-12.34"). Keep a tight loop."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def _upsert_transactions(session, account_row, transactions, result) -> None:
    """Insert new transactions for `account_row`; promote pending → posted."""
    from sqlmodel import select
    from ..db.models import SimpleFINTransactionRow
    for t in transactions or []:
        tid = t.get("id")
        if not tid:
            continue
        existing_tx = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.simplefin_id == tid
            )
        ).first()
        posted = _ts_to_dt(t.get("posted"))
        if posted is None:
            continue
        transacted_at = _ts_to_dt(t.get("transacted_at"))
        amount = _parse_amount(t.get("amount"))
        description = (t.get("description") or "")[:500]
        payee = (t.get("payee") or None)
        if payee:
            payee = payee[:200]
        memo = (t.get("memo") or None)
        if memo:
            memo = memo[:500]
        pending = bool(t.get("pending"))
        # Cap raw payload at 8 KiB. If the original is longer we'd produce
        # invalid JSON by slicing — better to drop it than poison future
        # categorization passes.
        raw_full = json.dumps(t, default=str)
        raw = raw_full if len(raw_full) <= 8000 else ""

        if existing_tx is None:
            session.add(SimpleFINTransactionRow(
                simplefin_id=tid,
                account_id=account_row.id,
                posted=posted,
                transacted_at=transacted_at,
                amount=amount,
                description=description,
                payee=payee,
                memo=memo,
                pending=pending,
                raw_json=raw,
            ))
            result.transactions_inserted += 1
        else:
            # Pending → posted promotion: update mutable fields.
            if existing_tx.pending and not pending:
                existing_tx.pending = False
                existing_tx.posted = posted
                existing_tx.amount = amount
                existing_tx.description = description
                session.add(existing_tx)


# Longest date range per /accounts request. The developer guide says 90, but
# the live bridge answers anything over 45 with "Requested date range exceeds
# recommended range of 45 days. In the future, this may be capped." — and
# that warning lands in `errors` on every sync. Stay under it.
SIMPLEFIN_MAX_WINDOW_DAYS = 45


def _fetch_window(api: SimpleFINAPI, start_ts: int, end_ts: int,
                  errors: list[str],
                  soft: Optional[list[str]] = None) -> Optional[list]:
    """One /accounts request. Returns the account list, or None (with the
    reason appended to `errors`) when the response is unusable. The bridge's
    own messages about a usable response (one connection needing attention)
    go to `soft` when given, else to `errors` too."""
    if soft is None:
        soft = errors
    try:
        body = api.get_accounts(start_ts=start_ts, end_ts=end_ts)
    except Exception as e:
        # Scrub access-URL creds from the message — requests bakes the
        # full URL into HTTPError repr, and the API caller sees this.
        access_url = getattr(api, "access_url", "") or ""
        errors.append(f"get_accounts failed: {_scrub_url(str(e), access_url)}")
        return None

    if not isinstance(body, dict):
        errors.append(f"unexpected /accounts response type: {type(body).__name__}")
        return None

    # `errors` (strings) is deprecated in favor of structured `errlist`
    # ({code, msg, ...}) in protocol v2 — surface both.
    for err in body.get("errors") or []:
        soft.append(f"SimpleFIN error: {err}")
    for err in body.get("errlist") or []:
        if isinstance(err, dict):
            code = f" ({err['code']})" if err.get("code") else ""
            soft.append(f"SimpleFIN error: {err.get('msg') or err}{code}")
        else:
            soft.append(f"SimpleFIN error: {err}")

    accounts = body.get("accounts")
    if not isinstance(accounts, list):
        errors.append("'accounts' missing or not a list — preserving existing data")
        return None
    return accounts


def sync_simplefin(
    session,
    api: SimpleFINAPI,
    *,
    lookback_days: int = SIMPLEFIN_MAX_WINDOW_DAYS,
) -> SimpleFINSyncResult:
    """Pull accounts + transactions and upsert by SimpleFIN id.

    `lookback_days` is how much transaction history to request. The bridge
    caps one request at SIMPLEFIN_MAX_WINDOW_DAYS, so longer lookbacks are
    fetched as consecutive windows, newest first (one request each — mind
    the bridge's ~24 requests/day quota). Balances come from the newest
    window; older windows only add transactions, and stop at the first
    failure (institutions keep varying amounts of history).
    Idempotent: re-runs are no-ops if SimpleFIN reports the same data.
    """
    from sqlmodel import select
    from ..db.models import SimpleFINAccountRow
    result = SimpleFINSyncResult()

    end_ts = int(datetime.now(tz=timezone.utc).timestamp())
    windows: list[tuple[int, int]] = []
    remaining, w_end = max(1, lookback_days), end_ts
    while remaining > 0:
        span = min(remaining, SIMPLEFIN_MAX_WINDOW_DAYS)
        windows.append((w_end - span * 86400, w_end))
        w_end -= span * 86400
        remaining -= span

    # Soft bridge messages (e.g. "Connection to <card> may need attention")
    # are reported, but only after pairing: one connection's notice says
    # nothing about the others' data, and gating on it turned pairing off
    # for months while a store-card connection was being "upgraded".
    bridge_messages: list[str] = []
    accounts = _fetch_window(api, *windows[0], result.errors, bridge_messages)
    if accounts is None:
        result.errors.extend(dict.fromkeys(bridge_messages))
        return result

    now = datetime.now(tz=timezone.utc)
    seen_ids: set[int] = set()

    for a in accounts:
        sid = a.get("id")
        if not sid:
            continue
        existing = session.exec(
            select(SimpleFINAccountRow).where(SimpleFINAccountRow.simplefin_id == sid)
        ).first()
        balance = _parse_amount(a.get("balance"))
        # Some bridges return "" for unknown available-balance; treat as None
        # so the UI doesn't display "$0.00 available" for accounts where the
        # institution simply didn't report it.
        avail_raw = a.get("available-balance")
        avail = _parse_amount(avail_raw) if avail_raw not in (None, "") else None
        balance_date = _ts_to_dt(a.get("balance-date"))
        org = a.get("org") or {}
        currency = a.get("currency") or "USD"
        name = a.get("name") or "(unnamed)"

        if existing is None:
            account_row = SimpleFINAccountRow(
                simplefin_id=sid,
                name=name,
                org_name=org.get("name"),
                org_domain=org.get("domain"),
                currency=currency,
                balance=balance,
                available_balance=avail,
                balance_date=balance_date,
                kind=_kind_from_balance(balance),
                last_synced=now,
            )
            session.add(account_row)
            session.flush()
        else:
            # Preserve user-set kind / archived flags — refresh balance + name.
            existing.name = name
            existing.org_name = org.get("name") or existing.org_name
            existing.org_domain = org.get("domain") or existing.org_domain
            existing.currency = currency or existing.currency
            existing.balance = balance
            existing.available_balance = avail
            existing.balance_date = balance_date or existing.balance_date
            existing.last_synced = now
            session.add(existing)
            account_row = existing
        result.accounts_upserted += 1
        seen_ids.add(account_row.id)

        _upsert_transactions(session, account_row, a.get("transactions"), result)

    session.commit()

    # Older history windows: transactions only, for accounts we know. Soft
    # bridge messages on the newest window (e.g. one connection needing
    # re-auth) don't stop this — only a hard failure, which returned above.
    history_errors: list[str] = []
    for w_start, w_end in windows[1:]:
        older = _fetch_window(api, w_start, w_end, history_errors, bridge_messages)
        if older is None:
            result.history_complete = False
            break
        for a in older:
            row = session.exec(
                select(SimpleFINAccountRow).where(
                    SimpleFINAccountRow.simplefin_id == a.get("id")
                )
            ).first() if a.get("id") else None
            if row is not None:
                _upsert_transactions(session, row, a.get("transactions"), result)
        session.commit()

    # Daily snapshot per counted account the bridge returned. Always runs
    # (even when SimpleFIN reported a soft error for one account) — the
    # upserted `account.balance` is the freshest data we have. Upsert on
    # (date, account_id) so a manual mid-day re-sync doesn't create
    # duplicates.
    try:
        result.snapshots_taken = take_snapshots(session, account_ids=seen_ids)
    except Exception as e:
        result.errors.append(f"snapshot failed: {e}")

    # Pair transfers (CC payment from checking, bank-to-bank, etc.) so
    # cashflow aggregations don't double-count them as spending. Skip
    # pairing after a hard failure (snapshot) — incomplete data leads to
    # mis-pairs. Soft bridge messages don't gate it (mutual-best matching
    # fails closed, and DELETE /simplefin/pair/{id} undoes a pair).
    # Pairing's `if not result.errors` gate MUST come before categorize
    # (which has its own non-fatal errors) — otherwise a regex bug
    # suppresses transfer detection.
    if not result.errors:
        # A complete longer fetch pairs across everything it brought in;
        # otherwise stick to the default recent window.
        pair_days = 90
        if result.history_complete and lookback_days > pair_days:
            pair_days = lookback_days + 5
        try:
            result.transfers_paired = pair_transfers(session, window_days=pair_days)
        except Exception as e:
            result.errors.append(f"transfer pairing failed: {e}")

    # Bridge messages and deeper-history failures are reported but don't
    # gate pairing, which only looks at the recent (primary-window) data.
    result.errors.extend(dict.fromkeys(bridge_messages))
    result.errors.extend(f"older history: {e}" for e in history_errors)

    # Auto-categorize last. Failures here are purely cosmetic — they
    # must not block sync, snapshots, or pairing.
    try:
        from .categorize import categorize_all
        categorize_all(session)
    except Exception as e:
        result.errors.append(f"categorize failed: {e}")
    return result


def sync_succeeded(result: Optional[SimpleFINSyncResult]) -> bool:
    """Whether a sync got past its first request — i.e. balances, new
    transactions and today's snapshots landed. None means it raised; a hard
    request failure returns zero accounts with the reason in `errors`.
    Soft bridge warnings alongside upserted accounts still count."""
    return result is not None and (result.accounts_upserted > 0 or not result.errors)


def record_sync_status(session, label: str,
                       result: Optional[SimpleFINSyncResult],
                       failure: Optional[str] = None) -> bool:
    """Persist this attempt's outcome to the 'simplefin' SyncStatusRow so
    Settings can show a failing sync without container logs. `failure` is
    the (scrubbed) exception text when the sync raised. Returns
    `sync_succeeded(result)`."""
    from ..db.models import SyncStatusRow
    ok = sync_succeeded(result)
    messages = ([failure] if failure else []) + (list(result.errors) if result else [])
    row = session.get(SyncStatusRow, "simplefin") or SyncStatusRow(source="simplefin")
    row.attempted_at = datetime.now(tz=timezone.utc)
    row.label = label
    row.ok = ok
    row.error = "\n".join(messages)[:2000] or None
    session.add(row)
    session.commit()
    return ok


def load_merged_duplicate_groups(session, accounts=None) -> list[dict]:
    """`cashclass.merged_duplicate_groups` over the stored SimpleFIN data.

    Only accounts named like another are compared, so the usual
    no-duplicates case reads no transactions at all.
    """
    from types import SimpleNamespace
    from sqlmodel import select
    from ..db.models import SimpleFINAccountRow, SimpleFINTransactionRow
    from . import cashclass as cc

    if accounts is None:
        accounts = session.exec(select(SimpleFINAccountRow)).all()
    candidates = cc.duplicate_candidates(accounts)
    if not candidates:
        return []
    # Project only the columns the comparison needs.
    txs = [
        SimpleNamespace(
            account_id=aid, posted=posted, amount=amt, description=desc)
        for aid, posted, amt, desc in session.exec(
            select(SimpleFINTransactionRow.account_id,
                   SimpleFINTransactionRow.posted,
                   SimpleFINTransactionRow.amount,
                   SimpleFINTransactionRow.description)
            .where(SimpleFINTransactionRow.account_id.in_(  # type: ignore[union-attr]
                [a.id for a in candidates]))
        ).all()
    ]
    return cc.merged_duplicate_groups(candidates, txs)


def balance_accounts(session) -> list:
    """SimpleFIN accounts whose balance counts toward totals: the
    non-archived ones, with a merged duplicate group represented by its kept
    (freshest) copy alone — even if that copy is archived. See
    `cashclass.balance_account_ids`."""
    from sqlmodel import select
    from ..db.models import SimpleFINAccountRow
    from . import cashclass as cc

    accounts = session.exec(select(SimpleFINAccountRow)).all()
    ids = cc.balance_account_ids(
        accounts, load_merged_duplicate_groups(session, accounts))
    return [a for a in accounts if a.id in ids]


def take_snapshots(session, *, on_date=None, account_ids=None) -> int:
    """Upsert one SimpleFINSnapshotRow per counted SimpleFIN account (see
    `balance_accounts`) for `on_date` (defaults to today_local()). Returns
    the number of accounts snapshotted.

    `account_ids`, when given, limits it to those accounts — the sync passes
    the ones the bridge just returned, so an account it stopped returning
    isn't re-snapshotted daily at its frozen balance as if fresh.
    """
    from sqlmodel import select
    from ..db.models import SimpleFINSnapshotRow
    from ..util.time import today_local

    d = on_date or today_local()
    accounts = balance_accounts(session)
    if account_ids is not None:
        accounts = [a for a in accounts if a.id in account_ids]
    written = 0
    for a in accounts:
        existing = session.exec(
            select(SimpleFINSnapshotRow).where(
                SimpleFINSnapshotRow.snapshot_date == d,
                SimpleFINSnapshotRow.simplefin_account_id == a.id,
            )
        ).first()
        as_of = a.balance_date or datetime.now(tz=timezone.utc)
        if existing:
            existing.balance = a.balance
            existing.balance_as_of = as_of
            session.add(existing)
        else:
            session.add(SimpleFINSnapshotRow(
                snapshot_date=d,
                simplefin_account_id=a.id,
                balance=a.balance,
                balance_as_of=as_of,
            ))
        written += 1
    if written:
        session.commit()
    return written


def _local_date(dt: Optional[datetime]) -> Optional[date]:
    """Convert a (possibly naive) stored datetime to a local calendar date.

    `posted`/`balance_date` are persisted as aware-UTC, but SQLite hands
    them back naive on read — assume UTC in that case. Day boundaries use
    the app's local tz so they line up with the live `take_snapshots`,
    which keys off `today_local()`.
    """
    if dt is None:
        return None
    from ..util.time import APP_TZ
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(APP_TZ).date()


def _is_live_snapshot(row) -> bool:
    """Taken by a sync on its own date (`take_snapshots`), as opposed to
    reconstructed later by the backfill — which never writes today, so its
    rows always predate their `created_at`."""
    return _local_date(row.created_at) == row.snapshot_date


# Walk-back never reaches further than this, whatever the transactions say —
# one bogus `posted` timestamp mustn't write decades of rows.
SIMPLEFIN_HISTORY_MAX_DAYS = 5 * 365


def backfill_simplefin_balances(
    session, *, days: int = 90,
) -> SimpleFINBackfillResult:
    """Reconstruct missing historical SimpleFINSnapshotRows by walking each
    account's transactions backward from its current balance.

    For an account with current `balance` as of `balance_date`:

        balance_eod(D) = balance − Σ amount
                         for posted, non-pending transactions
                         whose local date is in (D, balance_date]

    Because SimpleFIN transaction amounts are exact signed cash flows, the
    reconstruction is exact within the synced transaction window — unlike
    the brokerage backfill, which has to interpolate prices.

    Behaviour:
      - Where an account's transactions cover a day (on or after its
        earliest transaction), the transaction walk wins — every past
        snapshot there is rewritten, including *live* ones (taken by a sync
        on their own date). Bridge balances are the less reliable record:
        one can read $0.00 or spike for a day, while the walk matches every
        day's transactions to the cent. Today's
        snapshot is never touched, and since the walk starts from today's
        balance, one bad balance self-heals on the next sync instead of
        being frozen into history.
      - Where nothing covers a day (an account without a transaction feed,
        or before its first transaction), live snapshots stay authoritative
        and re-anchor the walk at the day their balance was as of
        (`balance_as_of`, else their own date) — a nightly sync's balance
        is the previous day's close, and a stale bridge's can be older.
      - Reconstructed snapshots (written by an earlier backfill — their date
        precedes the day they were created) are recomputed, so a later sync
        that brings in more transactions or a fresher balance corrects them.
        Safe to re-run.
      - Reconstructs `today − days` through the balance anchor date, but never
        past *yesterday* (today's snapshot stays under the live sync's
        control, mirroring the brokerage backfill). Clamped on the far side to
        when we first started tracking the account, so we don't fabricate
        flat balances for dates nothing tells us about.
      - …except where synced transactions go back further: the walk then
        extends to the earliest one (beyond `days` too, up to
        SIMPLEFIN_HISTORY_MAX_DAYS), since those days are exact. This is what
        gives bank/credit history from before SimpleFIN was connected.
      - All accounts share ONE far-side floor: the earliest start any account
        can reach. Past an account's own earliest evidence its balance is
        carried flat. Otherwise /api/networth — which counts an account only
        from its first snapshot — would add accounts one at a time across the
        pre-connection window, showing jumps that never happened.
      - Credit-card balances are negative; the same arithmetic applies.
    """
    from sqlmodel import select
    from ..db.models import (
        SimpleFINSnapshotRow, SimpleFINTransactionRow,
    )
    from ..util.time import today_local

    result = SimpleFINBackfillResult()
    today = today_local()
    yesterday = today - timedelta(days=1)
    window_start_default = today - timedelta(days=days)
    hard_floor = today - timedelta(days=SIMPLEFIN_HISTORY_MAX_DAYS)

    accounts = balance_accounts(session)

    # Pass 1: per-account anchor, daily flows, and how far back its own
    # evidence reaches.
    plans = []
    for acct in accounts:
        anchor_date = _local_date(acct.balance_date) or today

        # Never reconstruct past the balance anchor: we have no valid balance
        # to walk back from for days after it (a stale `balance_date` leaves
        # those days to the live daily snapshot). Never touch today either.
        last_day = min(yesterday, anchor_date)
        # Don't fabricate history before we began tracking the account.
        start = window_start_default
        first_tracked = _local_date(acct.created_at)
        if first_tracked and first_tracked > start:
            start = first_tracked

        txns = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.account_id == acct.id,
                SimpleFINTransactionRow.pending == False,  # noqa: E712
            )
        ).all()
        # Sum amounts by local date, ignoring anything posted after the
        # balance anchor (those aren't reflected in `balance` yet).
        by_date: dict[date, float] = {}
        for t in txns:
            d = _local_date(t.posted)
            if d is None or d > anchor_date:
                continue
            by_date[d] = by_date.get(d, 0.0) + (t.amount or 0.0)

        # Synced transactions reach further back than the window (the first
        # sync pulls months of history from before `created_at`), and every
        # day from the earliest of them forward is exact — so extend to it.
        if by_date:
            start = min(start, min(by_date))
        plans.append((acct, anchor_date, last_day, max(start, hard_floor), by_date))

    if not plans:
        return result
    floor = min(start for _, _, _, start, _ in plans)

    # Pass 2: walk every account down to the shared floor.
    for acct, anchor_date, last_day, own_start, by_date in plans:
        if last_day < floor:
            continue

        if not by_date:
            # No transactions to anchor changes — balance is assumed flat
            # across the window. Best we can do; flag it so an unexpected
            # flat line is explainable.
            result.warnings.append(
                f"{acct.name}: no transactions to reconstruct from — "
                f"backfilled flat at the current balance."
            )
        elif anchor_date < yesterday:
            # Bridge reported a stale balance; recent days await the next sync.
            result.warnings.append(
                f"{acct.name}: balance is stale (as of {anchor_date}); "
                f"days after it were not reconstructed."
            )

        existing = {
            s.snapshot_date: s for s in session.exec(
                select(SimpleFINSnapshotRow).where(
                    SimpleFINSnapshotRow.simplefin_account_id == acct.id,
                    SimpleFINSnapshotRow.snapshot_date >= floor,
                )
            ).all()
        }

        first_tx = min(by_date) if by_date else None

        def covered(day: date) -> bool:
            return first_tx is not None and day >= first_tx

        # Real end-of-day balances to re-anchor at, keyed by the day they're
        # as of (latest-created wins) — only where transactions don't cover.
        # Beyond last_day the seed below already uses the current balance.
        anchors: dict[date, tuple[datetime, float]] = {}
        for row in existing.values():
            if not _is_live_snapshot(row):
                continue
            a_day = row.snapshot_date
            if row.balance_as_of is not None:
                a_day = min(_local_date(row.balance_as_of), a_day)
            if a_day > last_day or covered(a_day):
                continue
            created = row.created_at.replace(tzinfo=None)
            if a_day not in anchors or created > anchors[a_day][0]:
                anchors[a_day] = (created, row.balance)

        # `bal` is the end-of-day balance of day D. Seed for D = last_day:
        # the anchor balance less flows in (last_day, anchor_date] — those
        # are reflected in `balance` but not yet in last_day's EOD balance.
        bal = acct.balance - sum(amt for d, amt in by_date.items() if d > last_day)
        written_for_account = 0
        d = last_day
        while d >= floor:
            if d in anchors:
                bal = anchors[d][1]   # a real balance as of this day
            row = existing.get(d)
            if row is not None and _is_live_snapshot(row) and not covered(d):
                pass                  # authoritative: leave it
            else:
                value = round(bal, 2)
                if row is None:
                    session.add(SimpleFINSnapshotRow(
                        snapshot_date=d, simplefin_account_id=acct.id, balance=value,
                    ))
                elif abs(row.balance - value) >= 0.005:
                    row.balance = value
                    session.add(row)
                else:
                    value = None   # already right
                if value is not None:
                    written_for_account += 1
                    if result.earliest_date is None or d < result.earliest_date:
                        result.earliest_date = d
                    if result.latest_date is None or d > result.latest_date:
                        result.latest_date = d
            # Moving to D-1: undo D's flows. Below the account's own earliest
            # evidence nothing more is undone, so it carries flat to the floor.
            if d >= own_start:
                bal -= by_date.get(d, 0.0)
            d -= timedelta(days=1)

        if written_for_account:
            result.accounts_processed += 1
            result.snapshots_written += written_for_account
        session.commit()

    return result


# Bank-side markers of a merchant purchase or a payment to a person: such a
# debit is never a credit-card bill payment, however closely its amount
# matches a card's payment credit. Banks write card and PayPal purchases as
# "DES:PURCHASE", "PURCHASE 0101 …", "CHECKCARD 0101 …" and debit-card ACH
# as "DEBIT CRD". Without this a small subscription charge can pair with an
# unrelated card autopay a cent away and vanish from spending.
_BANK_PURCHASE_RE = re.compile(
    r"des:\s*purchase|\bpurchase\s+\d{4}\b|\bcheckcard\b|\bdebit\s*crd\b|"
    r"\bpos\b|\bzelle\b",
    re.I,
)


def pair_transfers(
    session,
    *,
    max_days: int = 5,
    tolerance: float = 0.01,
    window_days: Optional[int] = 90,
) -> int:
    """Detect transfer pairs across SimpleFIN accounts.

    A transfer is two transactions on **different accounts** with
    matching magnitude (within `tolerance`) and **opposite signs**,
    posted within `max_days` days of each other. The negative leg must
    be on a `bank` account — CC outflows are always spending, never
    transfers, so we never accidentally pair a CC purchase with a same-
    amount bank refund.

    When the positive leg is a credit-card credit (a bill payment), the
    match is stricter: amounts must agree to the cent (card payments settle
    exactly), the bank debit must not look like a merchant purchase, an
    issuer-named debit must name *this* card's issuer, and a credit that is
    plainly a merchant refund never pairs. A combination the user unpaired
    (`pair_rejections`) is skipped.

    To prevent mis-pairing among 3+ same-amount candidates, we require
    **mutual best**: a pair (r, c) is committed only if r's closest
    qualifying counterpart is c AND c's closest qualifying counterpart
    is r. Orphaned ambiguous rows stay unpaired (fail-closed) — better
    than confidently pairing the wrong legs.

    Only considers rows posted in the last `window_days` days to keep
    runtime bounded as the table grows; settled bank/CC transactions
    don't change classification after a few days.

    Pass `window_days=None` for an unbounded pass over all history — used
    by `POST /api/pairing/backfill`. The window is a runtime guard, but it
    also means a pair missed while it was in range becomes permanently
    unreachable, so there has to be a way to go back for it.

    Returns the number of newly-paired pairs.
    """
    from sqlmodel import select
    from ..db.models import SimpleFINTransactionRow, SimpleFINAccountRow
    from .cashclass import (
        CARD_PAYMENT_CREDIT_RE, CARD_REFUND_RE, ORG_PATTERNS, cc_payment_issuer,
    )
    from .pairing import is_rejected, rejected_pairs

    conds = [SimpleFINTransactionRow.transfer_pair_id.is_(None)]  # type: ignore[attr-defined]
    if window_days is not None:
        cutoff = datetime.now(tz=timezone.utc) - timedelta(days=window_days)
        conds.append(SimpleFINTransactionRow.posted >= cutoff)
    rows = session.exec(select(SimpleFINTransactionRow).where(*conds)).all()
    if not rows:
        return 0

    accounts = {a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()}
    rejected = rejected_pairs(session)

    def can_pair(neg: SimpleFINTransactionRow, pos: SimpleFINTransactionRow) -> bool:
        # Negative leg must be on a bank account. Positive leg can be a
        # bank deposit (bank-to-bank transfer) or a CC payment received.
        neg_kind = (accounts.get(neg.account_id) or SimpleFINAccountRow(
            simplefin_id="", name="")).kind
        if neg_kind != "bank":
            return False
        pos_acct = accounts.get(pos.account_id)
        if pos_acct is None or pos_acct.kind != "credit_card":
            return True
        # Bank → card: a bill payment. Payments settle to the cent, so the
        # 1¢ slack (there for bank-to-bank rounding) doesn't apply.
        if round(abs(neg.amount) * 100) != round(abs(pos.amount) * 100):
            return False
        pos_desc = " ".join([pos.payee or "", pos.description or ""])
        if CARD_REFUND_RE.search(pos_desc) and not CARD_PAYMENT_CREDIT_RE.search(pos_desc):
            return False
        neg_desc = " ".join([neg.payee or "", neg.description or ""])
        issuer = cc_payment_issuer(neg_desc)
        if issuer is None:
            # Generic payments ("Online Banking payment to CRD 0000") carry
            # no issuer, so they can't be required to name one — but a
            # purchase can be ruled out.
            return not _BANK_PURCHASE_RE.search(neg_desc)
        card = " ".join([pos_acct.org_name or "", pos_acct.name or ""])
        org_pat = ORG_PATTERNS.get(issuer)
        return org_pat is None or bool(org_pat.search(card))

    # Index candidates by absolute amount in whole cents. A pair must match
    # within `tolerance`, so only the target's own cent bucket and its
    # immediate neighbours can qualify. Without this the scan is O(n²), which
    # was tolerable while the window was capped at 90 days but is not for the
    # unbounded backfill pass over the whole table.
    _tol_cents = max(1, int(round(tolerance * 100)))
    by_cents: dict[int, list] = {}
    for r0 in rows:
        by_cents.setdefault(int(round(abs(r0.amount or 0.0) * 100)), []).append(r0)

    def _candidates(target):
        c0 = int(round(abs(target.amount or 0.0) * 100))
        for delta in range(-_tol_cents, _tol_cents + 1):
            for c in by_cents.get(c0 + delta, ()):
                yield c

    def best_counterpart(target: SimpleFINTransactionRow,
                         used: set[int]) -> Optional[SimpleFINTransactionRow]:
        best: Optional[SimpleFINTransactionRow] = None
        best_dist: Optional[timedelta] = None
        for c in _candidates(target):
            if c.id is None or c.id in used or c.id == target.id:
                continue
            if c.account_id == target.account_id:
                continue
            if (target.amount > 0) == (c.amount > 0):
                continue
            if abs(abs(target.amount) - abs(c.amount)) > tolerance:
                continue
            if is_rejected(rejected, target, c):
                continue
            neg, pos = (target, c) if target.amount < 0 else (c, target)
            if not can_pair(neg, pos):
                continue
            dist = abs(c.posted - target.posted)
            if dist > timedelta(days=max_days):
                continue
            # Tiebreak by id so the search is deterministic when two
            # candidates are equidistant — without this, mutual-best
            # checks could ping-pong between candidates.
            key = (dist, c.id)
            best_key = (best_dist, best.id) if best is not None and best_dist is not None else None
            if best_key is None or key < best_key:
                best = c
                best_dist = dist
        return best

    # Sort by magnitude desc so large transfers commit first. Ties broken
    # by id for determinism.
    rows.sort(key=lambda r: (-abs(r.amount), r.id or 0))

    used: set[int] = set()
    paired = 0
    for r in rows:
        if r.id is None or r.id in used or abs(r.amount) < tolerance:
            continue
        c = best_counterpart(r, used)
        if c is None or c.id is None:
            continue
        # Mutual-best: c's preferred counterpart must be r.
        other = best_counterpart(c, used)
        if other is None or other.id != r.id:
            continue
        pair_id = f"TXFR-{uuid.uuid4().hex[:16]}"
        r.transfer_pair_id = pair_id
        c.transfer_pair_id = pair_id
        session.add(r)
        session.add(c)
        used.add(r.id)
        used.add(c.id)
        paired += 1

    if paired:
        session.commit()
    return paired
