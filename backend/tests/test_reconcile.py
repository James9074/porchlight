"""Snapshot reconciliation against real market closes.

The last 2-3 days of history must match the brokerage's own:
sync-time snapshots carry SnapTrade's cached balance (1-2 days stale),
so reconcile_recent_snapshots revalues recent days at actual market
closes derived from activity-rewound units/cash.
"""
from datetime import date, datetime, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, PositionRow, ActivityRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.engine.backfill import (
    _close_on, backfill_historical, reconcile_recent_snapshots,
)


def _wipe(session):
    for model in (
        SnapshotRow, ActivityRow, PositionRow, AccountRow,
        SimpleFINTransactionRow, SimpleFINSnapshotRow, SimpleFINAccountRow,
    ):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()


def _snap(session, account_id, d):
    return session.exec(
        select(SnapshotRow).where(
            SnapshotRow.account_id == account_id,
            SnapshotRow.snapshot_date == d,
        )
    ).first()


# ---------------------------------------------------------------
# _close_on: forward-fill semantics
# ---------------------------------------------------------------
def test_close_on_forward_fills_non_trading_days():
    closes = {"VTI": [
        (date(2026, 6, 11), 300.0),  # Thu
        (date(2026, 6, 12), 302.0),  # Fri
        (date(2026, 6, 15), 305.0),  # Mon
    ]}
    # Weekend gets Friday's close — matches how a brokerage displays
    # balances on non-trading days.
    assert _close_on("VTI", date(2026, 6, 13), closes) == 302.0
    assert _close_on("VTI", date(2026, 6, 14), closes) == 302.0
    assert _close_on("VTI", date(2026, 6, 15), closes) == 305.0
    # Before the first close there's nothing to fill from.
    assert _close_on("VTI", date(2026, 6, 10), closes) is None
    # Unknown symbol → None (caller falls back to interpolation).
    assert _close_on("FSPGX", date(2026, 6, 12), closes) is None


# ---------------------------------------------------------------
# backfill_historical: market_closes overlay + start_date window
# ---------------------------------------------------------------
def _seed_vti_account(session, monkeypatch, today):
    import backend.app.util.time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: today)
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-recon", name="Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=310.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    session.add(PositionRow(
        account_id=acct.id, symbol="SPAXX", units=5000.0, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    # Old BUY anchors the price timeline for interpolation fallback
    session.add(ActivityRow(
        snaptrade_id="t-buy-old", account_id=acct.id,
        trade_date=today - timedelta(days=30), type="BUY", symbol="VTI",
        units=100.0, price=280.0, amount=-28000.0, raw_json="{}",
    ))
    session.commit()
    return acct


def test_market_closes_override_interpolation(session, monkeypatch):
    today = date(2026, 6, 17)  # Wednesday
    acct = _seed_vti_account(session, monkeypatch, today)
    closes = {"VTI": [
        (today - timedelta(days=3), 300.0),
        (today - timedelta(days=2), 304.0),
        (today - timedelta(days=1), 308.0),
    ]}
    backfill_historical(session, market_closes=closes)

    # Days inside the closes range are valued at the REAL close, not the
    # interpolated activity price.
    two_ago = _snap(session, acct.id, today - timedelta(days=2))
    assert two_ago is not None
    assert two_ago.equity == pytest.approx(100.0 * 304.0, rel=1e-6)
    assert two_ago.cash == pytest.approx(5000.0, rel=1e-6)
    assert two_ago.total == pytest.approx(5000.0 + 30400.0, rel=1e-6)

    # A day before the closes range falls back to interpolation between
    # the BUY price ($280 @ today-30) and the pinned position price
    # ($310 @ today) — i.e. NOT zero and NOT a real close.
    d = today - timedelta(days=10)
    older = _snap(session, acct.id, d)
    assert older is not None
    frac = 20 / 30  # (d - buy_date) / (today - buy_date)
    expected = 280.0 + (310.0 - 280.0) * frac
    assert older.equity == pytest.approx(100.0 * expected, rel=1e-3)


def test_start_date_limits_writes(session, monkeypatch):
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    # Sentinel snapshot far in the past — must NOT be touched when
    # start_date narrows the write window.
    sentinel_day = today - timedelta(days=20)
    session.add(SnapshotRow(
        snapshot_date=sentinel_day, account_id=acct.id,
        total=123456.0, cash=0, equity=123456.0, bond=0, other=0,
    ))
    session.commit()

    backfill_historical(
        session,
        start_date=today - timedelta(days=5),
        market_closes={"VTI": [(today - timedelta(days=6), 300.0)]},
    )

    sentinel = _snap(session, acct.id, sentinel_day)
    assert sentinel.total == pytest.approx(123456.0)
    # Inside the window rows exist and use the ffilled close.
    recent = _snap(session, acct.id, today - timedelta(days=4))
    assert recent is not None
    assert recent.equity == pytest.approx(100.0 * 300.0, rel=1e-6)


def test_include_today_rewrites_todays_snapshot(session, monkeypatch):
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    # Stale sync-time snapshot for today (SnapTrade's cached balance)
    session.add(SnapshotRow(
        snapshot_date=today, account_id=acct.id,
        total=999999.0, cash=0, equity=999999.0, bond=0, other=0,
    ))
    session.commit()

    closes = {"VTI": [(today - timedelta(days=1), 308.0)]}
    backfill_historical(
        session, start_date=today - timedelta(days=5),
        market_closes=closes, include_today=True,
    )
    snap = _snap(session, acct.id, today)
    # Rewritten from rewound state + ffilled close, not the stale total.
    assert snap.total == pytest.approx(5000.0 + 100.0 * 308.0, rel=1e-6)


# ---------------------------------------------------------------
# reconcile_recent_snapshots: end-to-end with an injected fetcher
# ---------------------------------------------------------------
def test_reconcile_recent_snapshots_end_to_end(session, monkeypatch):
    today = date(2026, 6, 17)  # Wednesday
    acct = _seed_vti_account(session, monkeypatch, today)
    # A contribution landed yesterday: cash was $1,000 lower before it.
    session.add(ActivityRow(
        snaptrade_id="t-contrib", account_id=acct.id,
        trade_date=today - timedelta(days=1), type="CONTRIBUTION",
        amount=1000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-buy-spaxx", account_id=acct.id,
        trade_date=today - timedelta(days=1), type="BUY", symbol="SPAXX",
        units=1000.0, price=1.0, amount=-1000.0, raw_json="{}",
    ))
    # Stale snapshots the reconcile must overwrite
    for offset, stale in ((0, 111111.0), (1, 222222.0), (2, 333333.0)):
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=offset), account_id=acct.id,
            total=stale, cash=0, equity=stale, bond=0, other=0,
        ))
    session.commit()

    fetch_calls = {}

    def fake_fetcher(symbols, start, end=None):
        fetch_calls["symbols"] = list(symbols)
        return {"VTI": [
            (today - timedelta(days=4), 300.0),  # Sat (ffill source irrelevant)
            (today - timedelta(days=2), 304.0),  # Mon
            (today - timedelta(days=1), 308.0),  # Tue
        ]}

    result = reconcile_recent_snapshots(session, days=7, closes_fetcher=fake_fetcher)
    assert result.accounts_processed == 1

    # Cash-equivalent sweeps are never sent to Yahoo.
    assert "SPAXX" not in fetch_calls["symbols"]
    assert "VTI" in fetch_calls["symbols"]

    # Yesterday: contribution landed, valued at yesterday's real close.
    y = _snap(session, acct.id, today - timedelta(days=1))
    assert y.cash == pytest.approx(5000.0, rel=1e-6)
    assert y.total == pytest.approx(5000.0 + 100.0 * 308.0, rel=1e-6)

    # Two days ago: BEFORE the contribution — cash reflects the rewind.
    d2 = _snap(session, acct.id, today - timedelta(days=2))
    assert d2.cash == pytest.approx(4000.0, rel=1e-6)
    assert d2.total == pytest.approx(4000.0 + 100.0 * 304.0, rel=1e-6)

    # Today: rewritten too (include_today), forward-filled from the most
    # recent close since there's no bar for today.
    t = _snap(session, acct.id, today)
    assert t.total == pytest.approx(5000.0 + 100.0 * 308.0, rel=1e-6)


@pytest.mark.parametrize("weekday", [2, 0])  # Wednesday, Monday
def test_accounts_change_reports_last_session_after_reconcile(
    client, session, monkeypatch, weekday,
):
    """The nightly reconcile writes today's row at yesterday's close (and
    weekend rows at Friday's), so newest-vs-previous row would compare a
    close with itself. /accounts-change must report the last completed session's move instead."""
    from backend.app.util.time import today_local

    real_today = today_local()
    today = real_today - timedelta(days=(real_today.weekday() - weekday) % 7)
    monkeypatch.setattr("backend.app.api.routes.today_local", lambda: today)
    acct = _seed_vti_account(session, monkeypatch, today)

    # Last two sessions before `today` (skip the weekend).
    sessions = []
    d = today - timedelta(days=1)
    while len(sessions) < 2:
        if d.weekday() < 5:
            sessions.append(d)
        d -= timedelta(days=1)
    last, before = sessions
    closes = {"VTI": [(before, 304.0), (last, 308.0)]}
    reconcile_recent_snapshots(session, days=7, closes_fetcher=lambda *a, **k: closes)

    row = next(c for c in client.get("/api/accounts-change").json()
               if c["account_id"] == acct.id)
    assert row["change_abs"] == pytest.approx(100.0 * (308.0 - 304.0), abs=0.01)
    assert row["today"] == pytest.approx(5000.0 + 100.0 * 308.0, abs=0.01)
    assert row["prior_date"] == before.isoformat()


# A 529's rows, oldest first, ending on the given weekday.
@pytest.mark.parametrize("weekday,totals,prior_ago", [
    (0, (21000.00, 20400.00, 20500.00, 20500.00), 2),  # Fri..Mon
    (4, (20500.00, 20800.00, 20650.00), 1),            # Wed..Fri
])
def test_accounts_change_keeps_sync_rows_of_unreconciled_accounts(
    client, session, monkeypatch, weekday, totals, prior_ago,
):
    """A 529 the reconcile can't price keeps sync-time rows, weekend and
    today's included. /accounts-change must report its newest row (the
    value /intraday shows) against the last balance that differed — not
    an older weekday row with an older delta."""
    from unittest.mock import patch
    from backend.app.util.time import today_local

    real_today = today_local()
    today = real_today - timedelta(days=(real_today.weekday() - weekday) % 7)
    monkeypatch.setattr("backend.app.api.routes.today_local", lambda: today)
    _wipe(session)
    newest = totals[-1]
    acct = AccountRow(snaptrade_id="t-529", name="529", type="529", total=newest)
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="NH0000001", units=1.0, price=newest,
        avg_cost=13000.0, cash_equivalent=False, category="other",
    ))
    for days_ago, total in enumerate(reversed(totals)):
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=days_ago), account_id=acct.id,
            total=total, cash=0.0, equity=0.0, bond=0.0, other=total,
        ))
    session.commit()

    row = next(c for c in client.get("/api/accounts-change").json()
               if c["account_id"] == acct.id)
    prior = totals[-1 - prior_ago]
    assert row["today"] == pytest.approx(newest, abs=0.01)
    assert row["change_abs"] == pytest.approx(newest - prior, abs=0.01)
    # Unrounded, so the UI's 2-place rounding is the only one.
    assert row["change_pct"] == pytest.approx((newest - prior) / prior * 100, abs=1e-9)
    assert row["prior_date"] == (today - timedelta(days=prior_ago)).isoformat()
    with patch("backend.app.api.routes.fetch_quotes", return_value={}):
        ia = next(a for a in client.get("/api/intraday").json()["by_account"]
                  if a["account_id"] == acct.id)
    assert ia["change"] == 0
    assert row["today"] == pytest.approx(ia["live_value"], abs=0.01)


def test_intraday_values_unpriced_account_at_its_newest_snapshot(client, session):
    """A 529's stored position (1,100 units × a stale $19 = $20,900) disagrees
    with its synced balance ($20,650). The rows and /growth show the
    snapshot, so /intraday must too, or the total is off the rows' sum."""
    from unittest.mock import patch
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _wipe(session)
    today = today_local()
    plan = AccountRow(snaptrade_id="t-529", name="529", type="529", total=20650.00)
    brk = AccountRow(snaptrade_id="t-brk", name="Brokerage", type="taxable", total=40000.0)
    session.add_all([plan, brk])
    session.commit()
    session.refresh(plan)
    session.refresh(brk)
    session.add_all([
        PositionRow(account_id=plan.id, symbol="NH0000001", units=1100.0,
                    price=19.00, avg_cost=15.0, cash_equivalent=False, category="other"),
        PositionRow(account_id=brk.id, symbol="VTI", units=100.0, price=300.0,
                    avg_cost=250.0, cash_equivalent=False, category="equity"),
        PositionRow(account_id=brk.id, symbol="SPAXX", units=10000.0, price=1.0,
                    avg_cost=1.0, cash_equivalent=True, category="cash"),
        SnapshotRow(snapshot_date=today - timedelta(days=1), account_id=plan.id,
                    total=20800.00, cash=0, equity=0, bond=0, other=20800.00),
        SnapshotRow(snapshot_date=today, account_id=plan.id,
                    total=20650.00, cash=0, equity=0, bond=0, other=20900.00),
        SnapshotRow(snapshot_date=today, account_id=brk.id,
                    total=40000.0, cash=10000.0, equity=30000.0, bond=0, other=0),
    ])
    session.commit()

    vti = Quote(symbol="VTI", price=310.0, open=305.0, previous_close=305.0,
                change=5.0, change_pct=5.0 / 305.0 * 100, market_state="REGULAR")
    with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": vti}):
        data = client.get("/api/intraday").json()
    by_id = {a["account_id"]: a for a in data["by_account"]}
    rows = {c["account_id"]: c for c in client.get("/api/accounts-change").json()}

    ia = by_id[plan.id]
    assert ia["change"] == 0
    assert ia["live_value"] == pytest.approx(20650.00, abs=0.01)
    assert ia["live_value"] == pytest.approx(rows[plan.id]["today"], abs=0.01)
    assert ia["uncovered_value"] == pytest.approx(20650.00, abs=0.01)
    # The priced account stays on its live quote, not its snapshot.
    assert by_id[brk.id]["live_value"] == pytest.approx(41000.0, abs=0.01)
    # The headline total is the sum of what the rows show.
    assert data["live_value"] == pytest.approx(20650.00 + 41000.0, abs=0.01)
    assert data["uncovered_value"] == pytest.approx(20650.00, abs=0.01)
    assert data["total_change"] == pytest.approx(500.0, abs=0.01)


def test_intraday_keeps_quoted_account_live_when_stored_price_is_zero(client, session):
    """Sync stores price 0 when SnapTrade sends none. A position Yahoo
    quotes is still priced live: its value must follow the quote like its
    change does, not freeze at the snapshot as an unpriced account."""
    from unittest.mock import patch
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _wipe(session)
    brk = AccountRow(snaptrade_id="t-brk", name="Brokerage", type="taxable", total=40000.0)
    session.add(brk)
    session.commit()
    session.refresh(brk)
    session.add_all([
        PositionRow(account_id=brk.id, symbol="VTI", units=100.0, price=0.0,
                    avg_cost=250.0, cash_equivalent=False, category="equity"),
        SnapshotRow(snapshot_date=today_local(), account_id=brk.id,
                    total=40000.0, cash=0, equity=0, bond=0, other=40000.0),
    ])
    session.commit()

    for px in (310.0, 320.0):
        vti = Quote(symbol="VTI", price=px, open=305.0, previous_close=305.0,
                    change=px - 305.0, change_pct=(px - 305.0) / 305.0 * 100,
                    market_state="REGULAR")
        with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": vti}):
            data = client.get("/api/intraday").json()
        a = data["by_account"][0]
        assert a["live_value"] == pytest.approx(100 * px, abs=0.01)
        assert a["change"] == pytest.approx(100 * (px - 305.0), abs=0.01)
        assert data["live_value"] == pytest.approx(100 * px, abs=0.01)


def test_reconcile_skips_accounts_without_close_coverage(session, monkeypatch):
    """An account holding a symbol Yahoo can't price (529 plan codes)
    must keep its sync-time snapshots — interpolated rewrites would be
    a downgrade from real captured balances."""
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    plan = AccountRow(snaptrade_id="t-529", name="529", type="529")
    session.add(plan)
    session.commit()
    session.refresh(plan)
    session.add(PositionRow(
        account_id=plan.id, symbol="NH0000001", units=1000.0, price=20.00,
        avg_cost=15.0, cash_equivalent=False, category="other",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-529-buy", account_id=plan.id,
        trade_date=today - timedelta(days=10), type="BUY", symbol="NH0000001",
        units=100.0, price=19.0, amount=-1900.0, raw_json="{}",
    ))
    # Real sync-captured snapshot for the 529 — must survive untouched.
    session.add(SnapshotRow(
        snapshot_date=today - timedelta(days=1), account_id=plan.id,
        total=19580.0, cash=0, equity=0, bond=0, other=19580.0,
    ))
    session.commit()

    def fake_fetcher(symbols, start, end=None):
        # Yahoo knows VTI but not the plan-internal code.
        return {"VTI": [(today - timedelta(days=1), 308.0)]}

    result = reconcile_recent_snapshots(session, days=7, closes_fetcher=fake_fetcher)

    survived = _snap(session, plan.id, today - timedelta(days=1))
    assert survived.total == pytest.approx(19580.0)
    assert any("529" in w and "skipped" in w for w in result.warnings)
    # The covered account WAS rewritten.
    v = _snap(session, acct.id, today - timedelta(days=1))
    assert v.total == pytest.approx(5000.0 + 100.0 * 308.0, rel=1e-6)


def test_reconcile_treats_unflagged_mmf_as_cash_coverage(session, monkeypatch):
    """Money-market funds classified category='cash' but without the
    cash_equivalent flag are valued from the cash rewind — they must not
    block the coverage gate."""
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    session.add(PositionRow(
        account_id=acct.id, symbol="FDRXX", units=2000.0, price=1.0,
        avg_cost=1.0, cash_equivalent=False, category="cash",
    ))
    session.commit()

    result = reconcile_recent_snapshots(
        session, days=7,
        closes_fetcher=lambda *a, **k: {"VTI": [(today - timedelta(days=1), 308.0)]},
    )
    # No skip warning; account rewritten with FDRXX folded into cash.
    assert not any("skipped" in w for w in result.warnings)
    y = _snap(session, acct.id, today - timedelta(days=1))
    assert y.total == pytest.approx(5000.0 + 2000.0 + 100.0 * 308.0, rel=1e-6)


def test_reconcile_rejects_stale_close_series(session, monkeypatch):
    """A closes series that ends mid-window (delisting, Yahoo pipeline
    lag) must not forward-fill a stale price over real sync balances."""
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    session.add(SnapshotRow(
        snapshot_date=today - timedelta(days=1), account_id=acct.id,
        total=31500.0, cash=0, equity=31500.0, bond=0, other=0,
    ))
    session.commit()

    result = reconcile_recent_snapshots(
        session, days=7,
        # Last close 10 days ago — stale, must not count as coverage.
        closes_fetcher=lambda *a, **k: {"VTI": [(today - timedelta(days=10), 300.0)]},
    )
    snap = _snap(session, acct.id, today - timedelta(days=1))
    assert snap.total == pytest.approx(31500.0)
    assert result.snapshots_written == 0
    assert any("skipped" in w for w in result.warnings)


def test_reconcile_skipped_entirely_on_closes_outage(session, monkeypatch):
    """Yahoo outage (empty closes) must leave every snapshot untouched."""
    today = date(2026, 6, 17)
    acct = _seed_vti_account(session, monkeypatch, today)
    session.add(SnapshotRow(
        snapshot_date=today - timedelta(days=1), account_id=acct.id,
        total=424242.0, cash=0, equity=424242.0, bond=0, other=0,
    ))
    session.commit()

    result = reconcile_recent_snapshots(session, days=7, closes_fetcher=lambda *a, **k: {})

    snap = _snap(session, acct.id, today - timedelta(days=1))
    assert snap.total == pytest.approx(424242.0)
    assert result.snapshots_written == 0
    assert any("skipped" in w for w in result.warnings)


@pytest.mark.parametrize("spaxx_units, rewritten", [(5000.0, False), (200.0, True)])
def test_reconcile_skips_mid_settlement_anchor(session, monkeypatch, spaxx_units, rewritten):
    """A positions read where a BUY's shares show but the sweep's cash
    debit hasn't landed: rewinding the BUY adds $4,800 back to cash that
    never left, inflating the whole window — and the window's first day
    is never rewritten again.
    The rewind disagreeing with the untouched days before the window must
    skip the account; a settled anchor (SPAXX already debited) still
    reconciles."""
    from backend.app.util.time import today_local

    today = today_local()
    acct = _seed_vti_account(session, monkeypatch, today)
    spaxx = session.exec(
        select(PositionRow).where(PositionRow.symbol == "SPAXX")
    ).first()
    spaxx.units = spaxx_units
    session.add(spaxx)
    session.add(ActivityRow(
        snaptrade_id="t-buy-new", account_id=acct.id,
        trade_date=today - timedelta(days=2), type="BUY", symbol="VTI",
        units=16.0, price=300.0, amount=-4800.0, raw_json="{}",
    ))
    # Clean history: 84 VTI @ 300 + $5,000 cash before the BUY.
    for offset in (8, 5):
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=offset), account_id=acct.id,
            total=30_200.0, cash=5_000.0, equity=25_200.0, bond=0, other=0,
        ))
    session.commit()

    result = reconcile_recent_snapshots(
        session, days=7,
        closes_fetcher=lambda *a, **k: {"VTI": [
            (today - timedelta(days=9), 300.0), (today - timedelta(days=1), 300.0),
        ]},
    )
    first = _snap(session, acct.id, today - timedelta(days=7))
    if rewritten:
        assert first.total == pytest.approx(30_200.0)
        assert not any("skipped" in w for w in result.warnings)
    else:
        assert first is None
        assert _snap(session, acct.id, today - timedelta(days=5)).total == pytest.approx(30_200.0)
        assert result.snapshots_written == 0
        assert any("skipped" in w for w in result.warnings)


def _seed_lagged_buy(session, monkeypatch, today):
    """116 VTI @ $300 after a 16-share BUY yesterday that drew the cash
    sweep from $5,000 to $200: $35,000 every day. Returns the account and
    its SPAXX row (units 200 = settled anchor, 5000 = cash not yet
    debited) and a fetcher with flat $300 closes."""
    acct = _seed_vti_account(session, monkeypatch, today)
    rows = {p.symbol: p for p in session.exec(select(PositionRow)).all()}
    rows["VTI"].units = 116.0
    rows["SPAXX"].units = 200.0
    session.add(rows["VTI"])
    session.add(rows["SPAXX"])
    session.add(ActivityRow(
        snaptrade_id="t-buy-lag", account_id=acct.id,
        trade_date=today - timedelta(days=1), type="BUY", symbol="VTI",
        units=16.0, price=300.0, amount=-4800.0, raw_json="{}",
    ))
    session.commit()
    closes = {"VTI": [(today - timedelta(days=40), 300.0), (today, 300.0)]}
    return acct, rows["SPAXX"], (lambda *a, **k: closes)


def test_reconcile_lagged_anchor_not_waved_through_by_boundary_activity(session, monkeypatch):
    """Activity on the window's first day (or the day before) must not
    disable the anchor check: the stored days before the window are
    compared like-for-like with the same rewind, so a $1 dividend there
    explains nothing. A later settled run then rewrites cleanly."""
    from backend.app.util.time import today_local

    today = today_local()
    acct, spaxx, fetch = _seed_lagged_buy(session, monkeypatch, today)
    first = today - timedelta(days=7)
    for k, d in enumerate((first - timedelta(days=1), first)):
        session.add(ActivityRow(
            snaptrade_id=f"t-div-edge-{k}", account_id=acct.id, trade_date=d,
            type="DIVIDEND", symbol="VTI", amount=1.0, raw_json="{}",
        ))

    def truth(d):
        return 35_000.0 - sum(1.0 for e in (first - timedelta(days=1), first) if d < e)

    for k in range(1, 13):
        d = today - timedelta(days=k)
        session.add(SnapshotRow(
            snapshot_date=d, account_id=acct.id, total=truth(d),
            cash=truth(d) - 30_000.0, equity=30_000.0, bond=0, other=0,
        ))
    spaxx.units = 5000.0  # BUY's shares show, cash debit hasn't landed
    session.add(spaxx)
    session.commit()

    lagged = reconcile_recent_snapshots(session, days=7, closes_fetcher=fetch)
    assert lagged.snapshots_written == 0
    assert any("skipped" in w for w in lagged.warnings)
    for k in range(1, 13):
        d = today - timedelta(days=k)
        assert _snap(session, acct.id, d).total == pytest.approx(truth(d)), d

    spaxx.units = 200.0
    session.add(spaxx)
    session.commit()
    settled = reconcile_recent_snapshots(session, days=7, closes_fetcher=fetch)
    assert not any("skipped" in w for w in settled.warnings)
    for k in range(0, 13):
        d = today - timedelta(days=k)
        assert _snap(session, acct.id, d).total == pytest.approx(truth(d)), d


def test_reconcile_repairs_edge_left_by_earlier_bad_run(session, monkeypatch):
    """An earlier run from a lagged anchor inflated days that now sit just
    before the window. A settled run must not be blocked by them (they
    are not the reference: an older stored day agrees with the rewind)
    and must rewrite them, so no day stays inflated."""
    from backend.app.util.time import today_local

    today = today_local()
    acct, _spaxx, fetch = _seed_lagged_buy(session, monkeypatch, today)
    first = today - timedelta(days=7)
    for k in range(1, 15):
        d = today - timedelta(days=k)
        bad = first - timedelta(days=2) <= d  # earlier run's window
        total = 39_800.0 if bad else 35_000.0
        session.add(SnapshotRow(
            snapshot_date=d, account_id=acct.id, total=total,
            cash=total - 30_000.0, equity=30_000.0, bond=0, other=0,
        ))
    session.commit()

    result = reconcile_recent_snapshots(session, days=7, closes_fetcher=fetch)
    assert not any("skipped" in w for w in result.warnings)
    for k in range(0, 15):
        d = today - timedelta(days=k)
        assert _snap(session, acct.id, d).total == pytest.approx(35_000.0), d


# ---------------------------------------------------------------
# /api/intraday session-date fields
# ---------------------------------------------------------------
def _seed_intraday_account(session):
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-intra", name="Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=10.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    session.commit()
    return acct


def test_intraday_flags_stale_session_as_closed(client, session):
    """On a holiday Yahoo replays the last session's move; the response
    must say so instead of presenting it as today's."""
    from unittest.mock import patch
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _seed_intraday_account(session)
    yesterday = today_local() - timedelta(days=1)
    q = Quote(symbol="VTI", price=308.0, open=309.0, previous_close=310.0,
              change=-2.0, change_pct=-0.645, market_state="REGULAR")
    with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": q}), \
         patch("backend.app.api.routes.last_trading_date", return_value=yesterday):
        r = client.get("/api/intraday")
    assert r.status_code == 200
    body = r.json()
    assert body["priced_today"] is False
    assert body["session_date"] == yesterday.isoformat()
    assert body["market_state"] == "CLOSED"


def test_intraday_trading_day_keeps_quote_state(client, session):
    from unittest.mock import patch
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _seed_intraday_account(session)
    q = Quote(symbol="VTI", price=308.0, open=309.0, previous_close=310.0,
              change=-2.0, change_pct=-0.645, market_state="REGULAR")
    with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": q}), \
         patch("backend.app.api.routes.last_trading_date", return_value=today_local()):
        r = client.get("/api/intraday")
    assert r.status_code == 200
    body = r.json()
    assert body["priced_today"] is True
    assert body["session_date"] == today_local().isoformat()
    assert body["market_state"] == "REGULAR"


def test_intraday_session_is_the_quotes_own_around_the_open(client, session):
    """The session lookup is cached for ten minutes and the quotes for one:
    around the open they disagree, and the prices' own day is the truth."""
    from unittest.mock import patch
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _seed_intraday_account(session)
    today, yesterday = today_local(), today_local() - timedelta(days=1)
    for priced, looked_up in ((today, yesterday), (yesterday, today)):
        q = Quote(symbol="VTI", price=308.0, open=309.0, previous_close=310.0,
                  change=-2.0, change_pct=-0.645, market_state="REGULAR",
                  as_of=priced)
        with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": q}), \
             patch("backend.app.api.routes.last_trading_date", return_value=looked_up):
            body = client.get("/api/intraday").json()
        assert body["session_date"] == priced.isoformat()
        assert body["priced_today"] is (priced == today)
        assert body["market_state"] == ("REGULAR" if priced == today else "CLOSED")


def test_intraday_no_covered_symbols_skips_session_lookup(client, session):
    """With nothing Yahoo-priced there's no session to report."""
    from unittest.mock import patch

    _seed_intraday_account(session)
    with patch("backend.app.api.routes.fetch_quotes", return_value={}):
        r = client.get("/api/intraday")
    assert r.status_code == 200
    body = r.json()
    assert body["priced_today"] is False
    assert body["session_date"] is None


# ---------------------------------------------------------------
# /api/stats
# ---------------------------------------------------------------
def test_stats_counts(client, session):
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-stats", name="Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(SnapshotRow(
        snapshot_date=date(2026, 1, 5), account_id=acct.id,
        total=100.0, cash=100.0, equity=0, bond=0, other=0,
    ))
    session.add(SnapshotRow(
        snapshot_date=date(2026, 2, 5), account_id=acct.id,
        total=110.0, cash=110.0, equity=0, bond=0, other=0,
    ))
    session.add(ActivityRow(
        snaptrade_id="t-stats-act", account_id=acct.id,
        trade_date=date(2026, 1, 6), type="CONTRIBUTION",
        amount=50.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["snapshot_count"] == 2
    assert body["earliest_snapshot"] == "2026-01-05"
    assert body["latest_snapshot"] == "2026-02-05"
    assert body["activity_count"] == 1
    assert body["account_count"] == 1
    assert body["simplefin_transaction_count"] == 0


# ---------------------------------------------------------------
# DELETE /api/simplefin/data
# ---------------------------------------------------------------
def test_wipe_simplefin_data(client, session):
    _wipe(session)
    sfa = SimpleFINAccountRow(simplefin_id="sf-1", name="Checking", balance=500.0)
    session.add(sfa)
    session.commit()
    session.refresh(sfa)
    session.add(SimpleFINTransactionRow(
        simplefin_id="sf-tx-1", account_id=sfa.id,
        posted=datetime(2026, 6, 1, 12, 0), amount=-42.0, description="Coffee",
    ))
    session.add(SimpleFINSnapshotRow(
        snapshot_date=date(2026, 6, 1), simplefin_account_id=sfa.id, balance=500.0,
    ))
    # Fidelity rows: a cross-source pair (counterpart is SimpleFIN — must be
    # cleared) and an internal-transfer pair (both legs are Fidelity — kept).
    acct = AccountRow(snaptrade_id="t-wipe-fid", name="Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(ActivityRow(
        snaptrade_id="t-wipe-cc", account_id=acct.id,
        trade_date=date(2026, 6, 2), type="WITHDRAWAL", amount=-1200.0,
        raw_json="{}", transfer_pair_id="TXFR-abc123",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-wipe-int", account_id=acct.id,
        trade_date=date(2026, 6, 3), type="WITHDRAWAL", amount=-500.0,
        raw_json="{}", transfer_pair_id="INTXFR-def456",
    ))
    session.commit()

    r = client.request("DELETE", "/api/simplefin/data")
    assert r.status_code == 200
    body = r.json()
    assert body["accounts_deleted"] == 1
    assert body["transactions_deleted"] == 1
    assert body["snapshots_deleted"] == 1
    assert body["cross_source_pairs_cleared"] == 1

    assert session.exec(select(SimpleFINAccountRow)).all() == []
    assert session.exec(select(SimpleFINTransactionRow)).all() == []
    assert session.exec(select(SimpleFINSnapshotRow)).all() == []

    session.expire_all()
    rows = {a.snaptrade_id: a for a in session.exec(select(ActivityRow)).all()}
    assert rows["t-wipe-cc"].transfer_pair_id is None
    assert rows["t-wipe-int"].transfer_pair_id == "INTXFR-def456"


def test_wipe_rearms_the_deep_history_sync(client, session, monkeypatch):
    """'The next SimpleFIN sync rebuilds from scratch': the wipe must clear
    the deep-sync and history-pairing markers, and the next plain Sync must
    then pull the full history instead of 90 days."""
    from pathlib import Path
    from backend.app.api import routes
    from backend.app.db.session import DB_PATH
    from backend.app.engine.simplefin_sync import SimpleFINSyncResult
    from backend.app.main import SIMPLEFIN_DEEP_SYNC_DAYS

    _wipe(session)
    deep = Path(DB_PATH).with_name(".simplefin_deep_sync")
    paired = Path(DB_PATH).with_name(".simplefin_history_paired")
    deep.write_text("done")
    paired.touch()
    try:
        assert client.request("DELETE", "/api/simplefin/data").status_code == 200
        assert not deep.exists() and not paired.exists()

        calls: list[int] = []

        def fake_sync(sess, api, *, lookback_days):
            calls.append(lookback_days)
            if not sess.exec(select(SimpleFINAccountRow)).first():
                sess.add(SimpleFINAccountRow(simplefin_id="sf-deep", name="Checking"))
                sess.commit()
            return SimpleFINSyncResult(accounts_upserted=1)

        class _Client:
            access_url = "https://bridge.invalid/simplefin"

        monkeypatch.setattr(routes, "sync_simplefin", fake_sync)
        monkeypatch.setattr(routes, "SimpleFINClient", _Client)
        assert client.post("/api/simplefin/sync").status_code == 200
        assert client.post("/api/simplefin/sync").status_code == 200
        # Deep once (and recorded), then the usual window.
        assert calls == [SIMPLEFIN_DEEP_SYNC_DAYS, 90]
        assert deep.read_text() == "done"
    finally:
        deep.unlink(missing_ok=True)
        paired.unlink(missing_ok=True)
        _wipe(session)


def test_manual_backfill_keeps_unpriceable_account_history(client, session, monkeypatch):
    """POST /api/backfill must not flatten a 529's real sync-time
    snapshots into an interpolated ramp — it only fills missing days for
    accounts whose symbols Yahoo can't price. Covered accounts are still
    rewritten at real closes."""
    from backend.app.api import routes as routes_mod
    from backend.app.util.time import today_local

    today = today_local()
    acct = _seed_vti_account(session, monkeypatch, today)
    plan = AccountRow(snaptrade_id="t-529-bf", name="529", type="529")
    session.add(plan)
    session.commit()
    session.refresh(plan)
    session.add(PositionRow(
        account_id=plan.id, symbol="NH0000001", units=1000.0, price=20.00,
        avg_cost=15.0, cash_equivalent=False, category="other",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-529-bf-buy", account_id=plan.id,
        trade_date=today - timedelta(days=10), type="BUY", symbol="NH0000001",
        units=1000.0, price=19.0, amount=-19000.0, raw_json="{}",
    ))
    real = {3: 20_400.0, 4: 20_900.0, 5: 20_200.0}  # varied sync NAVs
    for offset, total in real.items():
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=offset), account_id=plan.id,
            total=total, cash=0, equity=0, bond=0, other=total,
        ))
    session.add(SnapshotRow(
        snapshot_date=today - timedelta(days=1), account_id=acct.id,
        total=35_000.0, cash=5000.0, equity=30_000.0, bond=0, other=0,
    ))
    session.commit()
    monkeypatch.setattr(
        routes_mod, "fetch_daily_closes",
        lambda *a, **k: {"VTI": [(today - timedelta(days=2), 308.0)]},
    )

    r = client.post("/api/backfill")
    assert r.status_code == 200, r.text
    session.expire_all()
    for offset, total in real.items():
        assert _snap(session, plan.id, today - timedelta(days=offset)).total == pytest.approx(total)
    # Gap days still get filled.
    assert _snap(session, plan.id, today - timedelta(days=7)) is not None
    assert any("529" in w and "NH0000001" in w for w in r.json()["warnings"])
    # The covered account was rewritten at the real close.
    v = _snap(session, acct.id, today - timedelta(days=1))
    assert v.total == pytest.approx(5000.0 + 100.0 * 308.0, rel=1e-6)
    # Rows dated near today would leak into later /networth tests.
    _wipe(session)


# ---------------------------------------------------------------
# Full backfill: positions ahead of the activity feed
# ---------------------------------------------------------------
DEPOSIT = 1_000_000.00


def _deposit_landed(session, monkeypatch, routes_mod, today):
    """Brokerage holds a deposit the activity feed hasn't delivered: SPAXX
    already shows it, nothing in the activity says where it came from."""
    acct = _seed_vti_account(session, monkeypatch, today)
    spaxx = session.exec(select(PositionRow).where(
        PositionRow.account_id == acct.id, PositionRow.symbol == "SPAXX")).one()
    spaxx.units = 5000.0 + DEPOSIT
    session.add(spaxx)
    session.commit()
    monkeypatch.setattr(
        routes_mod, "fetch_daily_closes",
        lambda *a, **k: {"VTI": [(today - timedelta(days=n), 310.0) for n in range(40, -1, -1)]},
    )
    return acct


def test_backfill_skips_an_account_the_activity_feed_hasnt_caught_up_with(client, session, monkeypatch):
    """Backfill run after a deposit shows in the balance but before its
    activity arrives must not add it to every earlier day."""
    from backend.app.api import routes as routes_mod
    from backend.app.util.time import today_local

    today = today_local()
    acct = _deposit_landed(session, monkeypatch, routes_mod, today)
    for n in range(1, 8):
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=n), account_id=acct.id,
            total=36_000.0, cash=5000.0, equity=31_000.0, bond=0, other=0,
        ))
    session.commit()

    r = client.post("/api/backfill")
    assert r.status_code == 200, r.text
    assert any("Brokerage" in w and "skipped" in w for w in r.json()["warnings"])
    session.expire_all()
    assert _snap(session, acct.id, today - timedelta(days=3)).total == pytest.approx(36_000.0)
    assert _snap(session, acct.id, today - timedelta(days=20)) is None
    _wipe(session)


def test_backfill_repairs_history_once_the_deposit_arrives(client, session, monkeypatch):
    """The botched run left every day inflated, but the day the money
    landed is right. When the deposit's activity arrives, Backfill agrees
    with that day and rewrites the rest."""
    from backend.app.api import routes as routes_mod
    from backend.app.util.time import today_local

    today = today_local()
    acct = _deposit_landed(session, monkeypatch, routes_mod, today)
    session.add(ActivityRow(
        snaptrade_id="t-deposit", account_id=acct.id,
        trade_date=today - timedelta(days=1), type="CONTRIBUTION",
        amount=DEPOSIT, raw_json="{}",
    ))
    for n in range(1, 8):
        session.add(SnapshotRow(
            snapshot_date=today - timedelta(days=n), account_id=acct.id,
            total=36_000.0 + DEPOSIT, cash=5000.0 + DEPOSIT, equity=31_000.0, bond=0, other=0,
        ))
    session.commit()

    r = client.post("/api/backfill")
    assert r.status_code == 200, r.text
    assert not any("skipped" in w for w in r.json()["warnings"])
    session.expire_all()
    assert _snap(session, acct.id, today - timedelta(days=1)).total == pytest.approx(36_000.0 + DEPOSIT)
    assert _snap(session, acct.id, today - timedelta(days=2)).total == pytest.approx(36_000.0)
    assert _snap(session, acct.id, today - timedelta(days=20)).total == pytest.approx(36_000.0)
    _wipe(session)


def test_first_backfill_has_nothing_to_check_against(client, session, monkeypatch):
    from backend.app.api import routes as routes_mod
    from backend.app.util.time import today_local

    today = today_local()
    acct = _deposit_landed(session, monkeypatch, routes_mod, today)
    r = client.post("/api/backfill")
    assert r.status_code == 200, r.text
    session.expire_all()
    assert _snap(session, acct.id, today - timedelta(days=5)) is not None
    _wipe(session)
