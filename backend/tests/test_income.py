"""Dividend / interest income forecast tests."""
from datetime import date, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, PositionRow, ActivityRow, SnapshotRow,
)
from backend.app.engine.income import forecast_income, _detect_cadence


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


def test_detect_cadence():
    assert _detect_cadence({(2026, 1), (2026, 4), (2026, 7), (2026, 10)}) == ("quarterly", 4)
    assert _detect_cadence(
        {(2026, i) for i in range(1, 13)}
    )[0] == "monthly"
    assert _detect_cadence({(2026, 6), (2026, 12)}) == ("semi-annual", 2)
    assert _detect_cadence({(2026, 6)}) == ("annual", 1)
    assert _detect_cadence(set()) == ("irregular", 0)


def test_forecast_projects_quarterly_dividend(session):
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-fc-1", name="Brokerage", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
        description="Vanguard Total",
    ))
    today = date.today()
    for months_ago in (1, 4, 7, 10):
        d = today - timedelta(days=months_ago * 30)
        session.add(ActivityRow(
            snaptrade_id=f"t-fc-div-{months_ago}", account_id=acct.id,
            trade_date=d, type="DIVIDEND", symbol="VTI",
            amount=125.0, raw_json="{}",
        ))
    session.commit()

    f = forecast_income(session)

    assert len(f.by_symbol) == 1
    vti = f.by_symbol[0]
    assert vti.symbol == "VTI"
    assert vti.ttm_income == pytest.approx(500.0)
    assert vti.annual_projection == pytest.approx(500.0)
    assert vti.cadence == "quarterly"
    assert vti.last_payment_amount == pytest.approx(125.0)
    # Yield = 500 / (100 * 300) = 1.67%
    assert vti.yield_pct == pytest.approx(1.67, abs=0.05)
    assert vti.next_expected_date is not None
    # Next pay should be ~3 months after the most recent payment
    expected_gap = timedelta(days=85)  # ~3 months with slop
    assert (vti.next_expected_date - (today - timedelta(days=30))).days > 60

    assert f.annual_total == pytest.approx(500.0)
    assert f.monthly_avg == pytest.approx(500.0 / 12, abs=0.1)

    # Twelve monthly buckets returned
    assert len(f.by_month) == 12
    # At least one bucket has income projected (quarterly, so ~4 of the 12)
    nonzero = [m for m in f.by_month if m.amount > 0]
    assert 1 <= len(nonzero) <= 5


def test_forecast_irregular_and_mixed_symbols(session):
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-fc-2", name="Roth", type="roth_ira")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="SGOV", units=500.0, price=100.0,
        avg_cost=100.0, cash_equivalent=False, category="bond",
    ))
    session.add(PositionRow(
        account_id=acct.id, symbol="BND", units=200.0, price=75.0,
        avg_cost=72.0, cash_equivalent=False, category="bond",
    ))
    today = date.today()
    # SGOV paid every month for 12 months → monthly cadence
    for m in range(1, 13):
        session.add(ActivityRow(
            snaptrade_id=f"sgov-{m}", account_id=acct.id,
            trade_date=today - timedelta(days=m * 30),
            type="INTEREST", symbol="SGOV",
            amount=50.0, raw_json="{}",
        ))
    # BND paid once (annual / irregular special)
    session.add(ActivityRow(
        snaptrade_id="bnd-1", account_id=acct.id,
        trade_date=today - timedelta(days=60),
        type="CAPITAL_GAIN", symbol="BND",
        amount=30.0, raw_json="{}",
    ))
    session.commit()

    f = forecast_income(session)
    symbols = {s.symbol: s for s in f.by_symbol}

    assert "SGOV" in symbols
    assert symbols["SGOV"].cadence == "monthly"
    assert symbols["SGOV"].annual_projection == pytest.approx(600.0)

    assert "BND" in symbols
    assert symbols["BND"].cadence == "annual"
    assert symbols["BND"].annual_projection == pytest.approx(30.0)

    # Sorted by annual_projection desc
    assert f.by_symbol[0].symbol == "SGOV"

    assert f.annual_total == pytest.approx(630.0)


def test_forecast_empty_when_no_payments(session):
    _wipe(session)
    f = forecast_income(session)
    assert f.annual_total == 0.0
    assert f.by_symbol == []
    assert len(f.by_month) == 12
    assert all(m.amount == 0.0 for m in f.by_month)


def test_forecast_excludes_old_payments(session):
    _wipe(session)
    acct = AccountRow(snaptrade_id="t-fc-3", name="Old", type="taxable")
    session.add(acct)
    session.commit()
    session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="XYZ", units=10.0, price=50.0,
        avg_cost=45.0, cash_equivalent=False, category="equity",
    ))
    # All payments are > 12 months old
    session.add(ActivityRow(
        snaptrade_id="old-1", account_id=acct.id,
        trade_date=date.today() - timedelta(days=400),
        type="DIVIDEND", symbol="XYZ", amount=10.0, raw_json="{}",
    ))
    session.commit()

    f = forecast_income(session)
    assert f.annual_total == 0.0
    assert f.by_symbol == []


# --- Regression tests below pin today_local(): the bugs live at specific
# calendar boundaries (pay-date anniversaries, month starts). ---

def _pin_today(monkeypatch, d):
    from backend.app.util import time as time_mod
    monkeypatch.setattr(time_mod, "today_local", lambda: d)


def _account(session, sid, name="Brokerage", type_="taxable"):
    acct = AccountRow(snaptrade_id=sid, name=name, type=type_)
    session.add(acct)
    session.commit()
    session.refresh(acct)
    return acct


def _pay(session, acct, sid, d, symbol, amount, type_="DIVIDEND"):
    session.add(ActivityRow(
        snaptrade_id=sid, account_id=acct.id, trade_date=d, type=type_,
        symbol=symbol, amount=amount, raw_json="{}",
    ))


@pytest.mark.parametrize("today", [
    date(2026, 9, 29), date(2026, 9, 30), date(2026, 10, 1), date(2026, 10, 2),
])
def test_forecast_quarterly_drifting_dates_project_one_year(session, monkeypatch, today):
    """Payments on 2025-10-01 and 2026-09-30 are 364 days apart. A fixed
    today-365 window would hold 5 of them on 09-30/10-01; the projection
    must stay one year of payments every day."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-drift-q")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    pays = [date(2025, 10, 1), date(2025, 12, 24), date(2026, 3, 31),
            date(2026, 6, 30), date(2026, 9, 30)]
    for i, d in enumerate(pays):
        if d > today:
            continue
        if d == date(2026, 9, 30):
            # One payment can be split into same-day rows
            _pay(session, acct, f"q-{i}a", d, "VTI", 250.0)
            _pay(session, acct, f"q-{i}b", d, "VTI", 170.0)
        else:
            _pay(session, acct, f"q-{i}", d, "VTI", 420.0)
    session.commit()

    f = forecast_income(session)
    vti = f.by_symbol[0]
    assert vti.cadence == "quarterly"
    assert vti.annual_projection == pytest.approx(1680.0)
    assert f.annual_total == pytest.approx(1680.0)
    assert sum(m.amount for m in f.by_month) == pytest.approx(1680.0, abs=0.05)
    if today >= date(2026, 9, 30):
        assert vti.last_payment_amount == pytest.approx(420.0)


@pytest.mark.parametrize("today", [date(2026, 10, 31), date(2026, 11, 29)])
def test_forecast_monthly_drifting_dates_project_twelve(session, monkeypatch, today):
    """A fund that pays the last business day: 2025-10-31 / 2026-10-30 put 13
    payments in the today-365 window, and on 2026-11-29 the 2025-11-28
    payment ages out before 2026-11-30 posts (11 payments)."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-drift-m")
    session.add(PositionRow(
        account_id=acct.id, symbol="SPAXX", units=60000.0, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    pays = [date(2025, 10, 31), date(2025, 11, 28), date(2025, 12, 31),
            date(2026, 1, 30), date(2026, 2, 27), date(2026, 3, 31),
            date(2026, 4, 30), date(2026, 5, 29), date(2026, 6, 30),
            date(2026, 7, 31), date(2026, 8, 31), date(2026, 9, 30),
            date(2026, 10, 30)]
    for i, d in enumerate(pays):
        _pay(session, acct, f"m-{i}", d, "SPAXX", 130.0)
    session.commit()

    f = forecast_income(session)
    s = f.by_symbol[0]
    assert s.cadence == "monthly"
    assert s.annual_projection == pytest.approx(1560.0)
    assert f.annual_total == pytest.approx(1560.0)


def test_forecast_sold_down_position_tracks_run_rate(session, monkeypatch):
    """$140/mo while a large balance was held, then sold down to $120: the
    last payment was $0.55. The projection must follow the latest run rate,
    not a year of payments on money that has left."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-sold", name="Roth", type_="roth_ira")
    session.add(PositionRow(
        account_id=acct.id, symbol="SPAXX", units=120.00, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    from backend.app.engine.income import _add_months
    for m in range(2, 12):  # 10 months of ~$140
        _pay(session, acct, f"sd-{m}", _add_months(today, -m), "SPAXX", 140.0)
    _pay(session, acct, "sd-1", _add_months(today, -1), "SPAXX", 0.55)
    session.commit()

    f = forecast_income(session)
    s = f.by_symbol[0]
    assert s.ttm_income == pytest.approx(1400.55)       # history kept honest
    assert s.annual_projection == pytest.approx(6.60)   # 0.55 × 12
    assert s.yield_pct < 10
    assert f.annual_total == pytest.approx(6.60)
    assert sum(m.amount for m in f.by_month) == pytest.approx(6.60, abs=0.05)


def test_forecast_drops_unheld_symbols_keeps_account_level(session, monkeypatch):
    """A symbol sold or moved out (SELL, or a TRANSFER out with no SELL)
    projects nothing and isn't re-attributed to the remaining fund;
    account-level income (symbol None) has no position by design and is kept."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-unheld")
    for sym in ("VTI", "BND"):
        session.add(PositionRow(
            account_id=acct.id, symbol=sym, units=10.0, price=100.0,
            avg_cost=100.0, cash_equivalent=False, category="equity",
        ))
    _pay(session, acct, "uh-gone", today - timedelta(days=60), "XYZ", 50.0)
    _pay(session, acct, "uh-gone-sell", today - timedelta(days=20), "XYZ", 900.0, "SELL")
    _pay(session, acct, "uh-cash", today - timedelta(days=30), None, 12.0, "INTEREST")
    # Moved out without a SELL (a JOURNALED move between accounts)
    _pay(session, acct, "uh-t-div", today - timedelta(days=50), "T", 400.0)
    _pay(session, acct, "uh-t-out", today - timedelta(days=40), "T", -20000.0, "TRANSFER")
    # Single-fund account: a sold symbol is not re-attributed to the fund
    solo = _account(session, "t-fc-unheld-solo", name="Solo")
    session.add(PositionRow(
        account_id=solo.id, symbol="VTI", units=10.0, price=100.0,
        avg_cost=100.0, cash_equivalent=False, category="equity",
    ))
    _pay(session, solo, "uh-solo-div", today - timedelta(days=90), "ABC", 40.0)
    _pay(session, solo, "uh-solo-sell", today - timedelta(days=45), "ABC", 1000.0, "SELL")
    session.commit()

    f = forecast_income(session)
    assert [(s.account_name, s.symbol) for s in f.by_symbol] == [("Brokerage", "(cash)")]
    assert f.annual_total == pytest.approx(12.0)


def test_forecast_plan_code_attaches_to_sole_fund(session, monkeypatch):
    """Fidelity 401(k) posts plan activity under '9001' while the holding is
    VFIAX — the income must attach to that position (value, yield, name)."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-401k", name="401(K)", type_="401k")
    session.add(PositionRow(
        account_id=acct.id, symbol="VFIAX", units=640.00, price=30.00,
        avg_cost=25.0, cash_equivalent=False, category="equity",
        description="VANGUARD 500 INDEX",
    ))
    _pay(session, acct, "pc-div", date(2026, 6, 24), "9001", 9.40)
    session.commit()

    f = forecast_income(session)
    assert len(f.by_symbol) == 1
    s = f.by_symbol[0]
    assert s.symbol == "VFIAX"
    assert s.description == "VANGUARD 500 INDEX"
    assert s.current_value == pytest.approx(640.00 * 30.00)
    assert s.yield_pct == pytest.approx(0.05, abs=0.01)
    assert s.annual_projection == pytest.approx(9.40)


@pytest.mark.parametrize("gap,today,last_posted", [
    (1, date(2026, 12, 1), date(2026, 10, 30)),  # Nov 30 not posted yet
    (3, date(2027, 1, 2), date(2026, 9, 30)),    # Dec 30 not posted yet
])
def test_forecast_late_posting_rolls_into_window(session, monkeypatch, gap, today, last_posted):
    """SnapTrade lags 1-3 days, so on the 1st the month-end payment hasn't
    posted. The first projection must not land before the window and be
    dropped: one empty bar, bars not summing to the total, a past 'Next'."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, f"t-fc-late-{gap}")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    from backend.app.engine.income import _add_months
    for i in range(12 // gap):
        _pay(session, acct, f"late-{i}", _add_months(last_posted, -i * gap), "VTI", 100.0 * gap)
    session.commit()

    f = forecast_income(session)
    s = f.by_symbol[0]
    assert f.annual_total == pytest.approx(1200.0)
    assert s.next_expected_date >= date(today.year, today.month, 1)
    assert sum(m.amount for m in f.by_month) == pytest.approx(f.annual_total, abs=0.05)
    assert len([m for m in f.by_month if m.amount > 0]) == 12 // gap


def test_forecast_unmatched_code_kept_and_flagged(session, monkeypatch):
    """Income under a code that matches no position is kept (and labelled)
    unless the account has one fund it can belong to — and only a numeric
    plan code is re-attributed: a sweep code like FCASH stays itself."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    k401 = _account(session, "t-fc-2fund", name="401(K)", type_="401k")
    for sym, price in (("FSPGX", 40.0), ("FXNAX", 10.0)):
        session.add(PositionRow(
            account_id=k401.id, symbol=sym, units=1000.0, price=price,
            avg_cost=price, cash_equivalent=False, category="equity",
        ))
    _pay(session, k401, "um-9001", today - timedelta(days=140), "9001", 25.00)
    brk = _account(session, "t-fc-fcash", name="Brk")
    session.add(PositionRow(
        account_id=brk.id, symbol="VTI", units=10.0, price=300.0,
        avg_cost=300.0, cash_equivalent=False, category="equity",
    ))
    from backend.app.engine.income import _add_months
    for m in range(1, 13):
        _pay(session, brk, f"um-fc-{m}", _add_months(today, -m), "FCASH", 30.0, "INTEREST")
    session.commit()

    f = forecast_income(session)
    rows = {(s.account_name, s.symbol): s for s in f.by_symbol}
    assert set(rows) == {("401(K)", "9001"), ("Brk", "FCASH")}
    assert rows[("401(K)", "9001")].annual_projection == pytest.approx(25.00)
    assert rows[("401(K)", "9001")].description == "No matching position"
    assert rows[("Brk", "FCASH")].annual_projection == pytest.approx(360.0)
    assert rows[("Brk", "FCASH")].yield_pct == 0.0
    assert f.annual_total == pytest.approx(385.00)


def test_forecast_stray_row_after_payment_keeps_run_rate(session, monkeypatch):
    """A small adjustment row (and its reversal) posted after a quarterly
    payment must not become 'the latest pay-month'."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-stray")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=1000.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    for i, d in enumerate((date(2025, 12, 24), date(2026, 3, 31),
                           date(2026, 6, 30), date(2026, 9, 30))):
        _pay(session, acct, f"st-{i}", d, "VTI", 420.0)
    _pay(session, acct, "st-adj", date(2026, 10, 6), "VTI", 2.40)
    session.commit()

    f = forecast_income(session)
    assert f.by_symbol[0].annual_projection == pytest.approx(1682.40)
    _pay(session, acct, "st-rev", date(2026, 10, 6), "VTI", -2.40)
    session.commit()
    f = forecast_income(session)
    assert f.by_symbol[0].annual_projection > 1680.0


@pytest.mark.parametrize("today,posted_nov15", [
    (date(2026, 11, 10), False), (date(2026, 11, 20), True),
])
def test_forecast_semi_monthly_payer_not_halved(session, monkeypatch, today, posted_nov15):
    """Two payments a month: once the 15th posted and before the 28th did,
    the latest pay-month held one payment and the projection halved."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-semi")
    session.add(PositionRow(
        account_id=acct.id, symbol="BOND", units=1000.0, price=100.0,
        avg_cost=100.0, cash_equivalent=False, category="bond",
    ))
    from backend.app.engine.income import _add_months
    for m in range(12):
        base = _add_months(date(2025, 11, 1), m)
        _pay(session, acct, f"sm-{m}a", base.replace(day=15), "BOND", 50.0)
        _pay(session, acct, f"sm-{m}b", base.replace(day=28), "BOND", 50.0)
    if posted_nov15:
        _pay(session, acct, "sm-nov15", date(2026, 11, 15), "BOND", 50.0)
    session.commit()

    f = forecast_income(session)
    assert f.by_symbol[0].annual_projection == pytest.approx(1200.0)
    assert f.by_symbol[0].yield_pct == pytest.approx(1.2)


def test_forecast_sold_down_after_last_payment_scales_to_holding(session, monkeypatch):
    """SPAXX sold to $120 after the last $140 payment posted: the run rate
    hasn't seen the sale yet. Scale by units held."""
    _wipe(session)
    today = date(2026, 11, 13)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-sold-after", name="Roth", type_="roth_ira")
    session.add(PositionRow(
        account_id=acct.id, symbol="SPAXX", units=120.00, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    from backend.app.engine.income import _add_months
    for m in range(12):  # last: 2026-10-28
        _pay(session, acct, f"sa-{m}", _add_months(date(2025, 11, 28), m), "SPAXX", 140.0)
    # Rows usually carry signed units; this one has none (falls back to amount)
    _pay(session, acct, "sa-sell", date(2026, 11, 9), "SPAXX", 52000.0, "SELL")
    # A buy after the payment never scales the projection up
    session.add(ActivityRow(
        snaptrade_id="sa-buy", account_id=acct.id, trade_date=date(2026, 11, 10),
        type="BUY", symbol="SPAXX", units=10.0, price=1.0, amount=-10.0, raw_json="{}",
    ))
    session.commit()

    f = forecast_income(session)
    s = f.by_symbol[0]
    held_then = 120.00 + 52000.0 - 10.0
    assert s.annual_projection == pytest.approx(1680.0 * 120.00 / held_then, abs=0.01)
    assert s.yield_pct < 5


@pytest.mark.parametrize("months_silent", [1, 2, 4, 9])
def test_forecast_stopped_payer_shows_missed_date(session, monkeypatch, months_silent):
    """A monthly payer that stopped (still held) projected more than its own
    TTM from pre-window rows, and a rolled-forward Next hid the misses."""
    _wipe(session)
    from backend.app.engine.income import _add_months
    last = date(2026, 6, 30)
    today = _add_months(last, months_silent) + timedelta(days=14)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-stopped")
    session.add(PositionRow(
        account_id=acct.id, symbol="MMF", units=60000.0, price=1.0,
        avg_cost=1.0, cash_equivalent=True, category="cash",
    ))
    for m in range(14):  # 2025-05-30 .. 2026-06-30
        _pay(session, acct, f"sp-{m}", _add_months(last, -m), "MMF", 130.0)
    session.commit()

    f = forecast_income(session)
    s = f.by_symbol[0]
    assert s.annual_projection <= s.ttm_income
    # The missed payment (under the cadence still visible in TTM), not rolled
    assert s.next_expected_date < date(today.year, today.month, 1)
    assert sum(m.amount for m in f.by_month) == pytest.approx(f.annual_total, abs=0.05)


@pytest.mark.parametrize("today", [
    date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 10), date(2027, 1, 21),
])
def test_forecast_drifted_payment_kept_until_missed(session, monkeypatch, today):
    """The Dec 2025 payment posted 12-24, Q1-Q3 2026 at quarter-end. A
    today-372 floor would drop 12-24 from 12-31 on, while the Dec 2026
    payment (due 12-30) isn't missed until 01-21."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-drift-late")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    for i, d in enumerate([date(2025, 12, 24), date(2026, 3, 31),
                           date(2026, 6, 30), date(2026, 9, 30)]):
        _pay(session, acct, f"dl-{i}", d, "VTI", 420.0)
    session.commit()

    f = forecast_income(session)
    vti = f.by_symbol[0]
    assert vti.annual_projection == pytest.approx(1680.0)
    assert f.annual_total == pytest.approx(1680.0)


def test_forecast_drifted_payment_falls_away_once_missed(session, monkeypatch):
    """Past due + slack the payment is missed: projection caps at TTM."""
    _wipe(session)
    _pin_today(monkeypatch, date(2027, 1, 22))
    acct = _account(session, "t-fc-drift-missed")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    for i, d in enumerate([date(2025, 12, 24), date(2026, 3, 31),
                           date(2026, 6, 30), date(2026, 9, 30)]):
        _pay(session, acct, f"dm-{i}", d, "VTI", 420.0)
    session.commit()

    vti = forecast_income(session).by_symbol[0]
    assert vti.next_expected_date == date(2026, 12, 30)
    assert vti.annual_projection == pytest.approx(1260.0)


@pytest.mark.parametrize("today", [
    date(2027, 4, 1), date(2027, 4, 7), date(2027, 5, 5),
    date(2027, 7, 1), date(2027, 7, 7), date(2027, 8, 4),
])
def test_forecast_stopped_payer_never_beats_ttm_as_cadence_decays(
        session, monkeypatch, today):
    """Same quarterly VTI, then nothing. As payments age out of TTM the
    cadence drops to semi-annual, then annual, pushing the missed date out —
    rows older than TTM must not refill the year meanwhile."""
    _wipe(session)
    _pin_today(monkeypatch, today)
    acct = _account(session, "t-fc-decay")
    session.add(PositionRow(
        account_id=acct.id, symbol="VTI", units=100.0, price=300.0,
        avg_cost=250.0, cash_equivalent=False, category="equity",
    ))
    for i, d in enumerate([date(2025, 12, 24), date(2026, 3, 31),
                           date(2026, 6, 30), date(2026, 9, 30)]):
        _pay(session, acct, f"dc-{i}", d, "VTI", 420.0)
    session.commit()

    vti = forecast_income(session).by_symbol[0]
    assert vti.cadence in ("semi-annual", "annual")
    assert vti.annual_projection == pytest.approx(vti.ttm_income)
