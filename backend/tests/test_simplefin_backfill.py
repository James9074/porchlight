"""Tests for backfill_simplefin_balances — reconstructing historical
bank/credit-card daily balances by walking transactions backward from the
current balance (e.g. to fill an outage gap)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from backend.app.db.models import (
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.engine.simplefin_sync import backfill_simplefin_balances
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    """Truncate SimpleFIN tables before each test — the engine + DB file
    are shared across the session, so prior data sticks around."""
    for row in session.exec(select(SimpleFINTransactionRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINSnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINAccountRow)).all():
        session.delete(row)
    session.commit()
    yield


def _dt_days_ago(n: int) -> datetime:
    """Noon-UTC datetime n days before today_local(). Noon UTC lands on the
    same calendar date once converted to US/Eastern, so the engine's local-date
    bucketing is deterministic regardless of when the suite runs."""
    d = today_local() - timedelta(days=n)
    return datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc)


def _account(session, name="Checking", balance=1000.0, kind="bank",
             archived=False, balance_days_ago=0, created_days_ago=400):
    """An account first tracked `created_days_ago` ago (default well before the
    backfill window, i.e. an established account) with a balance current as of
    `balance_days_ago`."""
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{name}", name=name, balance=balance, kind=kind,
        archived=archived, balance_date=_dt_days_ago(balance_days_ago),
        created_at=_dt_days_ago(created_days_ago),
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _tx(session, account, days_ago, amount, pending=False, tid=None):
    t = SimpleFINTransactionRow(
        simplefin_id=tid or f"tx-{account.id}-{days_ago}-{amount}-{pending}",
        account_id=account.id, posted=_dt_days_ago(days_ago),
        amount=amount, description="t", pending=pending,
    )
    session.add(t)
    session.commit()
    return t


_UNSET = object()


def _live_snap(session, account, days_ago, balance, as_of_days_ago=_UNSET):
    """A snapshot a sync took on its own date — authoritative. Its balance
    is as of `as_of_days_ago` (default: the same day; None = a legacy row
    from before `balance_as_of` was recorded)."""
    if as_of_days_ago is _UNSET:
        as_of_days_ago = days_ago
    session.add(SimpleFINSnapshotRow(
        snapshot_date=today_local() - timedelta(days=days_ago),
        simplefin_account_id=account.id, balance=balance,
        created_at=_dt_days_ago(days_ago),
        balance_as_of=None if as_of_days_ago is None else _dt_days_ago(as_of_days_ago),
    ))
    session.commit()


def _bal_on(session, account, days_ago):
    s = session.exec(
        select(SimpleFINSnapshotRow).where(
            SimpleFINSnapshotRow.simplefin_account_id == account.id,
            SimpleFINSnapshotRow.snapshot_date == today_local() - timedelta(days=days_ago),
        )
    ).first()
    return s.balance if s else None


def test_walks_balance_backward(session):
    """Current balance $1000. A +$200 deposit 3 days ago means the balance was
    $800 before it; a -$50 charge 6 days ago means it was $850 before that
    (flat further back, since no older transactions move it)."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0)   # deposit
    _tx(session, acct, days_ago=6, amount=-50.0)   # charge

    result = backfill_simplefin_balances(session)  # default 90-day window

    assert result.accounts_processed == 1
    assert _bal_on(session, acct, 1) == 1000.0   # yesterday
    assert _bal_on(session, acct, 3) == 1000.0   # deposit day (incl. deposit)
    assert _bal_on(session, acct, 4) == 800.0    # day before deposit
    assert _bal_on(session, acct, 6) == 800.0    # charge day (incl. charge)
    assert _bal_on(session, acct, 7) == 850.0    # before the charge → flat tail
    assert _bal_on(session, acct, 90) == 850.0   # window edge
    # Never writes today (live sync owns it) or before the window.
    assert _bal_on(session, acct, 0) is None
    assert _bal_on(session, acct, 91) is None
    assert result.snapshots_written == 90        # [today-90, yesterday]


def test_credit_card_negative_balance(session):
    """CC debt is negative. Current -$500; a -$100 charge 2 days ago means debt
    was -$400 before it; a +$300 payment 5 days ago means -$700 before that."""
    acct = _account(session, name="Visa", balance=-500.0, kind="credit_card")
    _tx(session, acct, days_ago=2, amount=-100.0)  # new charge
    _tx(session, acct, days_ago=5, amount=300.0)   # earlier payment

    backfill_simplefin_balances(session)

    assert _bal_on(session, acct, 1) == -500.0
    assert _bal_on(session, acct, 2) == -500.0   # charge day (incl. charge)
    assert _bal_on(session, acct, 3) == -400.0   # before the charge
    assert _bal_on(session, acct, 5) == -400.0   # payment day (incl. payment)
    assert _bal_on(session, acct, 6) == -700.0   # before the payment


def test_live_snapshots_preserved_and_reanchor_without_transactions(session):
    """With no transactions to say otherwise, live snapshots are
    authoritative: never overwritten, and days before one are carried from
    it rather than from the current balance."""
    acct = _account(session, balance=1000.0)
    _live_snap(session, acct, days_ago=5, balance=9999.0)

    result = backfill_simplefin_balances(session, days=10)

    assert _bal_on(session, acct, 5) == 9999.0    # preserved, not clobbered
    assert _bal_on(session, acct, 4) == 1000.0    # after it: from current balance
    assert _bal_on(session, acct, 6) == 9999.0    # before it: from the live row
    # 10-day window [today-10, yesterday] minus the 1 live day.
    assert result.snapshots_written == 9


def test_transactions_override_bad_live_rows(session):
    """The bridge's own balances can be the unreliable record:
    $0.00 and one-day spikes that reverted, while the transaction walk
    matched every day. Where transactions cover a day, they win."""
    card = _account(session, name="Visa", balance=-1000.0, kind="credit_card")
    _tx(session, card, days_ago=30, amount=-100.0)
    _tx(session, card, days_ago=12, amount=-200.0)
    _live_snap(session, card, days_ago=20, balance=0.0)          # glitch
    _live_snap(session, card, days_ago=15, balance=-6000.0, as_of_days_ago=None)

    backfill_simplefin_balances(session)

    assert _bal_on(session, card, 20) == -800.0
    assert _bal_on(session, card, 15) == -800.0
    assert _bal_on(session, card, 12) == -1000.0   # charge day (incl. charge)
    assert _bal_on(session, card, 31) == -700.0


def test_live_row_before_first_transaction_still_anchors(session):
    """Before an account's earliest transaction nothing contradicts a live
    balance, so it anchors there — at its as-of day."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=4, amount=-50.0)
    # Taken 6 days ago, but the balance was as of 8 days ago.
    _live_snap(session, acct, days_ago=6, balance=700.0, as_of_days_ago=8)

    backfill_simplefin_balances(session, days=12)

    assert _bal_on(session, acct, 4) == 1000.0    # covered: from transactions
    assert _bal_on(session, acct, 5) == 1050.0
    assert _bal_on(session, acct, 6) == 700.0     # live, uncovered: kept
    assert _bal_on(session, acct, 7) == 1050.0    # carried flat from above
    assert _bal_on(session, acct, 8) == 700.0     # re-anchored at the as-of day
    assert _bal_on(session, acct, 12) == 700.0


def test_reconstructed_rows_recomputed_after_new_data(session):
    """An earlier backfill's rows aren't authoritative: when a later sync
    brings a transaction it was missing, re-running corrects them."""
    acct = _account(session, balance=1000.0)
    backfill_simplefin_balances(session, days=10)
    assert _bal_on(session, acct, 8) == 1000.0

    _tx(session, acct, days_ago=5, amount=200.0)   # arrives in a later sync
    result = backfill_simplefin_balances(session, days=10)

    assert _bal_on(session, acct, 4) == 1000.0
    assert _bal_on(session, acct, 8) == 800.0
    assert result.snapshots_written == 5           # only the changed days


def test_idempotent_on_rerun(session):
    """Re-running fills nothing new and never duplicates (unique constraint)."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0)

    r1 = backfill_simplefin_balances(session)
    r2 = backfill_simplefin_balances(session)

    assert r1.snapshots_written == 90
    assert r2.snapshots_written == 0
    rows = session.exec(
        select(SimpleFINSnapshotRow).where(
            SimpleFINSnapshotRow.simplefin_account_id == acct.id
        )
    ).all()
    assert len(rows) == 90


def test_does_not_write_today(session):
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0)
    backfill_simplefin_balances(session)
    assert _bal_on(session, acct, 0) is None


def test_today_transaction_excluded_from_yesterday(session):
    """A transaction posted today is in `balance` but not in yesterday's EOD
    balance, so the walk-back must subtract it."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=0, amount=100.0)   # today's deposit
    _tx(session, acct, days_ago=3, amount=200.0)

    backfill_simplefin_balances(session)

    assert _bal_on(session, acct, 0) is None
    assert _bal_on(session, acct, 1) == 900.0   # 1000 minus today's +100


def test_pending_transactions_excluded(session):
    """Pending transactions aren't reflected in `balance`, so the walk-back
    must ignore them. A $500 pending inflow 2 days ago would drag the
    today-3 balance to $500 if (wrongly) counted."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0, pending=False)
    _tx(session, acct, days_ago=2, amount=500.0, pending=True)

    backfill_simplefin_balances(session)

    assert _bal_on(session, acct, 3) == 1000.0   # 500.0 if pending were counted
    assert _bal_on(session, acct, 1) == 1000.0


def test_stale_balance_date_skips_post_anchor_days(session):
    """When `balance_date` lags (a stale bridge), reconstruct only up to the
    anchor — we have no valid balance for days after it. Transactions after the
    anchor aren't in `balance` and must not be subtracted."""
    acct = _account(session, balance=1000.0, balance_days_ago=3)
    _tx(session, acct, days_ago=5, amount=200.0)   # before anchor (today-3)
    _tx(session, acct, days_ago=1, amount=500.0)   # after anchor → ignored

    result = backfill_simplefin_balances(session)

    assert _bal_on(session, acct, 1) is None    # after the stale anchor
    assert _bal_on(session, acct, 2) is None
    assert _bal_on(session, acct, 3) == 1000.0   # anchor day = current balance
    assert _bal_on(session, acct, 5) == 1000.0   # deposit day (incl. deposit)
    assert _bal_on(session, acct, 6) == 800.0    # before the deposit
    assert any("stale" in w for w in result.warnings)


def test_flat_when_no_transactions(session):
    """No transactions → balance assumed flat across the window, with a
    warning so an unexpectedly flat line is explainable."""
    acct = _account(session, name="Savings", balance=2500.0)

    result = backfill_simplefin_balances(session, days=10)

    assert _bal_on(session, acct, 1) == 2500.0
    assert _bal_on(session, acct, 10) == 2500.0
    assert result.snapshots_written == 10
    assert any("no transactions" in w for w in result.warnings)


def test_not_backfilled_before_account_tracked(session):
    """Don't fabricate balances for dates before we started tracking the
    account — those legitimately contributed zero to net worth."""
    acct = _account(session, balance=1000.0, created_days_ago=5)
    _tx(session, acct, days_ago=3, amount=200.0)

    result = backfill_simplefin_balances(session)  # 90-day window

    assert _bal_on(session, acct, 3) == 1000.0
    assert _bal_on(session, acct, 4) == 800.0
    assert _bal_on(session, acct, 5) == 800.0    # first tracked day
    assert _bal_on(session, acct, 6) is None     # before tracking → not written
    assert result.snapshots_written == 5         # [today-5, yesterday]


def test_multiple_accounts_independent(session):
    """Per-account state (the running `after` seed) must not leak between
    accounts processed in one pass."""
    a = _account(session, name="Checking", balance=1000.0)
    b = _account(session, name="Visa", balance=-200.0, kind="credit_card")
    _tx(session, a, days_ago=3, amount=200.0)
    _tx(session, b, days_ago=4, amount=-50.0)

    result = backfill_simplefin_balances(session)

    assert result.accounts_processed == 2
    assert _bal_on(session, a, 1) == 1000.0
    assert _bal_on(session, a, 4) == 800.0
    assert _bal_on(session, b, 1) == -200.0
    assert _bal_on(session, b, 5) == -150.0   # before the -50 charge


def test_skips_archived_accounts(session):
    acct = _account(session, name="Old", balance=1000.0, archived=True)
    _tx(session, acct, days_ago=3, amount=200.0)
    result = backfill_simplefin_balances(session)
    assert result.accounts_processed == 0
    assert result.snapshots_written == 0
    assert _bal_on(session, acct, 1) is None


def test_endpoint_returns_simplefin_counts(client, session):
    """/api/backfill surfaces the bank/credit reconstruction counts."""
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0)

    body = client.post("/api/backfill").json()

    assert body["simplefin_accounts_processed"] == 1
    # 90-day window [today-90, yesterday].
    assert body["simplefin_snapshots_written"] == 90


def test_extends_to_transactions_before_account_tracked(session):
    """The first sync pulls months of transactions from before the account was
    first tracked. Those days are exact, so the walk reaches back to the
    earliest transaction — but no flat-filling past it."""
    acct = _account(session, balance=1000.0, created_days_ago=5)
    _tx(session, acct, days_ago=3, amount=200.0)
    _tx(session, acct, days_ago=40, amount=-300.0)   # pre-tracking charge

    result = backfill_simplefin_balances(session)

    assert _bal_on(session, acct, 4) == 800.0
    assert _bal_on(session, acct, 39) == 800.0
    assert _bal_on(session, acct, 40) == 800.0    # charge day (incl. charge)
    assert _bal_on(session, acct, 41) is None     # before any evidence
    assert result.snapshots_written == 40         # [today-40, yesterday]


def test_extends_past_window_to_earliest_transaction(session):
    """Transaction history older than `days` is still exact, so it's used."""
    acct = _account(session, balance=1000.0)       # tracked 400 days
    _tx(session, acct, days_ago=3, amount=200.0)
    _tx(session, acct, days_ago=200, amount=50.0)

    result = backfill_simplefin_balances(session, days=90)

    assert _bal_on(session, acct, 199) == 800.0
    assert _bal_on(session, acct, 200) == 800.0   # deposit day (incl. deposit)
    assert _bal_on(session, acct, 201) is None
    assert result.snapshots_written == 200


def test_extended_walk_rewrites_covered_live_snapshots(session):
    acct = _account(session, balance=1000.0, created_days_ago=5)
    _tx(session, acct, days_ago=30, amount=-100.0)
    _live_snap(session, acct, days_ago=20, balance=4242.0)

    result = backfill_simplefin_balances(session)

    # Covered by transactions (from day 30): the walk overrides it.
    assert _bal_on(session, acct, 20) == 1000.0
    assert _bal_on(session, acct, 30) == 1000.0
    assert result.snapshots_written == 30


def test_accounts_share_one_history_floor(session):
    """Every account is walked down to the same floor — the earliest any of
    them can reach — carrying its balance flat past its own evidence. Without
    this, net worth adds accounts one by one before connection, showing a
    "gain" when a quiet savings account's history begins."""
    checking = _account(session, name="Checking", balance=5000.0, created_days_ago=0)
    savings = _account(session, name="Savings", balance=40000.0, created_days_ago=0)
    card = _account(session, name="Visa", balance=-800.0, kind="credit_card",
                    created_days_ago=0)
    _tx(session, checking, days_ago=80, amount=-300.0)
    _tx(session, checking, days_ago=10, amount=100.0)
    _tx(session, savings, days_ago=20, amount=10.0)

    backfill_simplefin_balances(session)

    for days_ago in (21, 50, 80):
        assert _bal_on(session, savings, days_ago) == 39990.0   # flat before its 1 txn
        assert _bal_on(session, card, days_ago) == -800.0       # flat, no txns
    assert _bal_on(session, checking, 80) == 4900.0
    assert _bal_on(session, checking, 81) is None
    assert _bal_on(session, savings, 81) is None
    assert _bal_on(session, card, 81) is None


def test_shared_floor_gives_continuous_networth(client, session):
    checking = _account(session, name="Checking", balance=5000.0, created_days_ago=0)
    _account(session, name="Savings", balance=40000.0, created_days_ago=0)
    _tx(session, checking, days_ago=80, amount=-300.0)

    backfill_simplefin_balances(session)
    pts = client.get("/api/networth").json()

    with_sf = [p for p in pts if p["simplefin_assets"]]
    assert with_sf[0]["date"] == (today_local() - timedelta(days=80)).isoformat()
    # No step when Savings "appears": both accounts count from the first day.
    assert {p["simplefin_assets"] for p in with_sf} == {45000.0}


def test_bogus_ancient_transaction_bounded(session):
    """One transaction with a nonsense posted date can't drag history back
    decades — the walk stops at SIMPLEFIN_HISTORY_MAX_DAYS."""
    from backend.app.engine.simplefin_sync import SIMPLEFIN_HISTORY_MAX_DAYS
    acct = _account(session, balance=1000.0)
    _tx(session, acct, days_ago=3, amount=200.0)
    _tx(session, acct, days_ago=20000, amount=-5.0)

    result = backfill_simplefin_balances(session)

    assert _bal_on(session, acct, SIMPLEFIN_HISTORY_MAX_DAYS) == 800.0
    assert _bal_on(session, acct, SIMPLEFIN_HISTORY_MAX_DAYS + 1) is None
    assert result.snapshots_written == SIMPLEFIN_HISTORY_MAX_DAYS
