"""Backfill state-reconstruction tests."""
from datetime import date, timedelta
import json

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, PositionRow, ActivityRow, SnapshotRow,
)
from backend.app.engine.backfill import backfill_historical


def _wipe(session):
    for row in session.exec(select(SnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(ActivityRow)).all():
        session.delete(row)
    for row in session.exec(select(PositionRow)).all():
        session.delete(row)
    for row in session.exec(select(AccountRow)).all():
        session.delete(row)
    session.commit()


def _snap(session, account_id, d):
    return session.exec(
        select(SnapshotRow).where(
            SnapshotRow.account_id == account_id,
            SnapshotRow.snapshot_date == d,
        )
    ).first()


def test_backfill_bridges_days_between_activities(session, monkeypatch):
    """The gap between two activities must use end-of-activity-day state.

    Scenario: a 529-style account with a single fund. One BUY in the past and
    no activity since. The backfill must not show "ghost" days where units are
    lower than today's state simply because the nearest checkpoint is from
    before the BUY.
    """
    import backend.app.util.time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: date(2026, 4, 16))
    _wipe(session)

    acct = AccountRow(snaptrade_id="t-acct-529", name="Test 529", type="529")
    session.add(acct)
    session.commit()
    session.refresh(acct)

    # Current state: 200 units of FUND at $20
    session.add(PositionRow(
        account_id=acct.id, symbol="FUND", units=200.0, price=20.0,
        avg_cost=15.0, cash_equivalent=False, category="other",
    ))
    # One BUY on 2026-03-01 for 100 units at $18 ($1,800)
    session.add(ActivityRow(
        snaptrade_id="t-act-1", account_id=acct.id,
        trade_date=date(2026, 3, 1), type="BUY", symbol="FUND",
        units=100.0, price=18.0, amount=-1800.0, raw_json="{}",
    ))
    # One BUY on 2024-06-01 for 100 units at $14 ($1,400) — pre-backfill baseline
    session.add(ActivityRow(
        snaptrade_id="t-act-2", account_id=acct.id,
        trade_date=date(2024, 6, 1), type="BUY", symbol="FUND",
        units=100.0, price=14.0, amount=-1400.0, raw_json="{}",
    ))
    session.commit()

    result = backfill_historical(session)
    assert result.accounts_processed == 1
    assert result.warnings == []

    # Day AFTER the 2026-03-01 BUY and BEFORE today: state should reflect
    # 200 units. Interpolation between $18 (2026-03-01) and $20 (2026-04-16, pinned)
    # on 2026-04-15 gives ~$19.96 → value ~ $3,992.
    day_after = _snap(session, acct.id, date(2026, 3, 15))
    assert day_after is not None
    assert day_after.other == pytest.approx(200.0 * _interp(18.0, 20.0, date(2026, 3, 1), date(2026, 4, 16), date(2026, 3, 15)), rel=1e-3)

    # Day AFTER earlier BUY, BEFORE latest BUY: state should reflect 100 units.
    mid = _snap(session, acct.id, date(2025, 1, 1))
    assert mid is not None
    assert mid.other == pytest.approx(100.0 * _interp(14.0, 18.0, date(2024, 6, 1), date(2026, 3, 1), date(2025, 1, 1)), rel=1e-3)

    # Day BEFORE earliest BUY: no units covered.
    pre = _snap(session, acct.id, date(2024, 5, 31))
    assert pre is not None
    assert pre.other == pytest.approx(0.0, abs=0.01)


def test_snapshot_date_account_is_unique(session):
    """DB enforces one snapshot per (date, account_id) — prevents the
    cron-vs-manual-sync race from double-counting."""
    from sqlalchemy.exc import IntegrityError
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-uniq", name="Test", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)

    session.add(SnapshotRow(
        snapshot_date=date(2026, 4, 1), account_id=acct.id,
        total=100.0, cash=100.0, equity=0.0, bond=0.0, other=0.0,
    ))
    session.commit()

    # Second snapshot for the same day + account must fail.
    session.add(SnapshotRow(
        snapshot_date=date(2026, 4, 1), account_id=acct.id,
        total=200.0, cash=200.0, equity=0.0, bond=0.0, other=0.0,
    ))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_backfill_does_not_overwrite_today(session, monkeypatch):
    """Today's snapshot stays under the live-sync's control; backfill stops at yesterday."""
    import backend.app.util.time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: date(2026, 4, 16))
    _wipe(session)

    acct = AccountRow(snaptrade_id="t-acct-live", name="Test Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=10.0, price=300.0,
        avg_cost=200.0, cash_equivalent=False, category="equity",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-act-live", account_id=acct.id,
        trade_date=date(2025, 6, 1), type="BUY", symbol="VTI",
        units=10.0, price=200.0, amount=-2000.0, raw_json="{}",
    ))
    # Pre-existing snapshot for today written by a live sync at a different value
    session.add(SnapshotRow(
        snapshot_date=date(2026, 4, 16), account_id=acct.id,
        total=12345.67, cash=0.0, equity=12345.67, bond=0.0, other=0.0,
    ))
    session.commit()

    backfill_historical(session)

    today_snap = _snap(session, acct.id, date(2026, 4, 16))
    assert today_snap is not None
    assert today_snap.total == 12345.67  # live-sync value untouched


def test_backfill_reroutes_phantom_contribution_into_equity(session, monkeypatch):
    """401(k) CONTRIBUTION without a matching BUY should rewind as equity reduction.

    Scenario: a 401(k) holds 1200 VFIAX units @ $20 ($24k) today, all of it
    from one TRANSFER-contribution on Mar 10, but the plan's
    internal BUY activity wasn't in the SnapTrade feed. The naive rewind
    subtracts amount from cash (driving it deeply negative) and leaves
    the 1200 equity units frozen at today's level, producing impossibly
    negative pre-contribution snapshots.

    With the fix: the contribution rewind converts cash-deficit into a
    reduction of the primary equity position at that date's price, so
    pre-contribution snapshots correctly show ~0.
    """
    import backend.app.util.time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: date(2026, 4, 16))
    _wipe(session)

    acct = AccountRow(snaptrade_id="t-401k", name="Test 401k", type="401k")
    session.add(acct)
    session.commit()
    session.refresh(acct)

    # Current: 1200 VFIAX @ $20 = $24,000 (single non-cash position, no cash)
    session.add(PositionRow(
        account_id=acct.id, symbol="VFIAX", units=1200.0, price=20.0,
        avg_cost=18.0, cash_equivalent=False, category="equity",
    ))
    # One TRANSFER contribution of $24,000 on Mar 10 — no matching BUY.
    # The activity's `symbol` is a plan-internal asset code
    # ("9001"), NOT the retail fund symbol (VFIAX) that the positions
    # table carries. The backfill must treat this as a cash contribution
    # (not as an in-kind share transfer of "9001") and route the deficit
    # into the primary held equity. Units are also populated on the
    # activity — a prior version of the fix was defeated by that.
    # Chosen amount = 1200 × $20 so the pre-contribution state zeroes out.
    session.add(ActivityRow(
        snaptrade_id="t-roll", account_id=acct.id,
        trade_date=date(2026, 3, 10), type="TRANSFER",
        symbol="9001",  # plan internal asset id, not the fund symbol
        units=1200.0, price=20.0, amount=24000.0, raw_json="{}",
    ))
    session.commit()

    result = backfill_historical(session)
    assert result.accounts_processed == 1

    # Day of contribution: account should roughly equal the contribution amount
    # (1200 units × $20).
    contrib_day = _snap(session, acct.id, date(2026, 3, 10))
    assert contrib_day is not None
    # Cash MUST NOT be driven deeply negative
    assert contrib_day.cash >= -1e-6, f"cash = {contrib_day.cash}"
    # Total should be non-negative
    assert contrib_day.total >= -1e-6

    # Day before: pre-rollover state, should be near zero
    pre = _snap(session, acct.id, date(2026, 3, 9))
    assert pre is not None
    assert pre.cash >= -1e-6
    assert abs(pre.total) < 100.0  # essentially zero pre-rollover


def test_backfill_ignores_cash_equivalent_in_units_map(session, monkeypatch):
    """SPAXX (cash_equivalent) must not leak into `other` via the unit loop.

    If an activity reports a cash sweep with explicit units, it can
    accidentally land in `units_by_symbol`. The snapshot loop must skip
    cash-equivalent symbols there — otherwise SPAXX value gets subtracted
    from `other` (negative phantom value) and also counted in `cash`.
    """
    import backend.app.util.time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: date(2026, 4, 16))
    _wipe(session)

    acct = AccountRow(snaptrade_id="t-roth", name="Test Roth", type="roth")
    session.add(acct)
    session.commit()
    session.refresh(acct)

    # Current: 100 VTI @ $300 + 42000 SPAXX @ $1 (cash_equivalent)
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    session.add(PositionRow(
        account_id=acct.id, symbol="SPAXX", units=42000.0, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    # An in-kind TRANSFER of SPAXX units (some brokers report this; our
    # prior code would have subtracted 42000 units from units_by_symbol
    # and then valued it under `other` at snapshot time).
    session.add(ActivityRow(
        snaptrade_id="t-spaxx-transfer", account_id=acct.id,
        trade_date=date(2026, 1, 21), type="TRANSFER",
        symbol="SPAXX", units=42000.0, price=1.0,
        amount=42000.0, raw_json="{}",
    ))
    session.commit()

    backfill_historical(session)

    snap = _snap(session, acct.id, date(2026, 2, 1))
    assert snap is not None
    # `other` should never be negative from a cash-sweep leak.
    assert snap.other >= -1e-6, f"other leaked: {snap.other}"


# ----- helpers -----
class _FrozenDate:
    def __init__(self, today: date):
        self._today = today

    def today(self):
        return self._today


def _interp(p_before: float, p_after: float, d_before: date, d_after: date, d: date) -> float:
    span = (d_after - d_before).days
    frac = (d - d_before).days / span if span else 0
    return p_before + (p_after - p_before) * frac
