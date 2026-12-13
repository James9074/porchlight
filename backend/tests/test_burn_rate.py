"""Tests for /api/burn-rate."""
from datetime import date, datetime, time, timezone, timedelta
import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    """Wipe rows before each test (DB shared across tests)."""
    for row in session.exec(select(SimpleFINSnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINTransactionRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINAccountRow)).all():
        session.delete(row)
    for row in session.exec(select(ActivityRow)).all():
        session.delete(row)
    for row in session.exec(select(PositionRow)).all():
        session.delete(row)
    for row in session.exec(select(SnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(AccountRow)).all():
        session.delete(row)
    session.commit()
    yield


def _account(session, name="Brokerage", type_="taxable"):
    a = AccountRow(snaptrade_id=f"acct-{name}", name=name, type=type_, total=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _position(session, account, symbol, units, price, *, cash_equivalent=False, category="equity"):
    p = PositionRow(
        account_id=account.id, symbol=symbol, units=units, price=price,
        cash_equivalent=cash_equivalent, category=category,
    )
    session.add(p)
    session.commit()
    return p


def _simplefin_account(session, name="Checking", kind="bank", balance=0.0, archived=False):
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{name}", name=name, kind=kind, balance=balance,
        archived=archived,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _trailing_months(n: int) -> list[tuple[int, int]]:
    """Last N FULL calendar months ending in the previous month
    (matches the burn-rate endpoint's lookback semantics). Returns
    earliest first."""
    today = today_local()
    end = date(today.year, today.month, 1) - timedelta(days=1)
    y, m = end.year, end.month
    out: list[tuple[int, int]] = []
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(out))


def _spending(session, account, amount, posted_date):
    """Insert a synthetic SimpleFIN outflow for monthly burn calc."""
    # Noon UTC, matching what SimpleFIN actually emits (12:00:00 /
    # 11:59:59) — deliberately mid-day so converting to the app's
    # Eastern timezone can't shift the calendar date. A midnight-UTC
    # fixture is unrealistic and lands on the previous local day,
    # which silently moved month-boundary rows into the wrong month.
    posted = datetime.combine(posted_date, time(12, 0), tzinfo=timezone.utc)
    t = SimpleFINTransactionRow(
        simplefin_id=f"sf-tx-{posted_date.isoformat()}-{abs(amount)}",
        account_id=account.id,
        posted=posted,
        amount=-abs(amount),
        description=f"SPEND {posted_date}",
    )
    session.add(t)
    session.commit()
    return t


def _activity(session, account, amount, trade_date, type_):
    """Insert a Fidelity ActivityRow (drives the net-saved / cashflow calc)."""
    a = ActivityRow(
        snaptrade_id=f"act-{type_}-{trade_date.isoformat()}-{abs(amount)}",
        account_id=account.id,
        trade_date=trade_date,
        type=type_,
        amount=amount,
        description=f"{type_} {trade_date}",
    )
    session.add(a)
    session.commit()
    return a


def test_burn_rate_monthly_net_saved(client, session):
    """monthly_net_saved = avg monthly (contributions − withdrawals) over the
    trailing 12 full months, and inter-account transfers must net to zero."""
    broker = _account(session, "Brokerage", type_="taxable")
    other = _account(session, "Other", type_="other")
    # 12 trailing months: −$5k withdrawal + $1k contribution each → −4k/mo.
    today = today_local()
    for k in range(1, 13):
        y, m = today.year, today.month - k
        while m <= 0:
            m += 12
            y -= 1
        d = date(y, m, 15)
        _activity(session, broker, -5000.0, d, "WITHDRAWAL")
        _activity(session, broker, 1000.0, d, "CONTRIBUTION")
    # A $20k inter-account move (out of one, into another) — the "moving
    # money around" dupe the net basis is meant to cancel. Must not shift
    # the average.
    (ry, rm) = _trailing_months(1)[0]
    _activity(session, broker, -20000.0, date(ry, rm, 10), "TRANSFER_OUT")
    _activity(session, other, 20000.0, date(ry, rm, 10), "TRANSFER_IN")

    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert abs(body["monthly_net_saved"] - (-4000.0)) < 1.0


def test_burn_rate_basic(client, session):
    """$10k SPAXX (taxable) + $5k bank + $30k VTI (taxable) =
    $10k + $5k + $30k*0.75 = $37.5k liquid. $3k/mo × 3mo = $3k burn.
    Runway = 12.5 months."""
    broker = _account(session, "Brokerage", type_="taxable")
    _position(session, broker, "SPAXX", 10000, 1.0, cash_equivalent=True, category="cash")
    _position(session, broker, "VTI", 100, 300.0, category="equity")

    bank = _simplefin_account(session, "BoA", kind="bank", balance=5000.0)
    # 3 months × $3k spending each — pick fixed dates well within the window
    # Trailing 3 months ending yesterday — derive months from
    # `lookback_end` (yesterday) so it works regardless of run date.
    for (y, m) in _trailing_months(3):
        _spending(session, bank, 3000.0, date(y, m, 5))

    r = client.get("/api/burn-rate?lookback_months=3")
    assert r.status_code == 200
    body = r.json()
    assert abs(body["liquid_assets"] - 37500.0) < 0.01
    assert abs(body["breakdown"]["brokerage_cash"] - 10000.0) < 0.01
    assert abs(body["breakdown"]["simplefin_bank"] - 5000.0) < 0.01
    assert abs(body["breakdown"]["taxable_equity_gross"] - 30000.0) < 0.01
    assert abs(body["breakdown"]["taxable_after_haircut"] - 22500.0) < 0.01
    assert abs(body["monthly_burn"] - 3000.0) < 0.01
    # 37500 / 3000 = 12.5
    assert abs(body["runway_months"] - 12.5) < 0.1


def test_burn_rate_excludes_roth(client, session):
    """Same setup but in a Roth IRA — equity AND cash both excluded.
    SimpleFIN bank still counts."""
    roth = _account(session, "Roth IRA", type_="roth_ira")
    _position(session, roth, "SPAXX", 10000, 1.0, cash_equivalent=True, category="cash")
    _position(session, roth, "VTI", 100, 300.0, category="equity")

    _simplefin_account(session, "BoA", kind="bank", balance=5000.0)
    bank = session.exec(select(SimpleFINAccountRow)).first()

    today = today_local()
    # Trailing 3 months ending yesterday = (current, current-1, current-2);
    # placing spending on the 15th of each guarantees they fall inside.
    for delta_months in (2, 1, 0):
        y, m = today.year, today.month
        m -= delta_months
        while m <= 0:
            m += 12
            y -= 1
        _spending(session, bank, 1000.0, date(y, m, 15))

    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert abs(body["liquid_assets"] - 5000.0) < 0.01
    assert body["breakdown"]["brokerage_cash"] == 0.0
    assert body["breakdown"]["taxable_equity_gross"] == 0.0
    assert body["breakdown"]["simplefin_bank"] == 5000.0


def test_burn_rate_outlier_flag(client, session):
    """3 months: $2k, $2k, $50k → mean $18k; trimmed mean $2k; flag."""
    bank = _simplefin_account(session, "BoA", kind="bank", balance=10000.0)
    amounts = [2000.0, 2000.0, 50000.0]
    for (y, m), amt in zip(_trailing_months(3), amounts):
        _spending(session, bank, amt, date(y, m, 5))

    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert "skewed_by_outlier" in body["flags"]
    assert body["monthly_burn_trimmed"] is not None
    assert abs(body["monthly_burn_trimmed"] - 2000.0) < 0.01


def test_burn_rate_limited_history(client, session):
    """Only one month of spending → limited_history flag, runway null."""
    _simplefin_account(session, "BoA", kind="bank", balance=10000.0)
    bank = session.exec(select(SimpleFINAccountRow)).first()
    # One month inside the trailing-3-month window
    y, m = _trailing_months(3)[1]  # middle month
    _spending(session, bank, 1000.0, date(y, m, 5))

    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert "limited_history" in body["flags"]
    assert body["runway_months"] is None
    assert body["runway_label"] == "limited data"


def test_burn_rate_no_data_at_all(client, session):
    """No transactions of any kind → limited_history, runway null."""
    _simplefin_account(session, "BoA", kind="bank", balance=10000.0)
    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert body["runway_months"] is None
    assert "limited_history" in body["flags"]


def test_burn_rate_excludes_partial_current_month(client, session):
    """Spending in the current (partial) month must NOT enter the
    average — that would skew burn lower than reality."""
    bank = _simplefin_account(session, "BoA", kind="bank", balance=100_000.0)
    today = today_local()
    # Insert a $100k charge on the 1st of the current month — should
    # NOT be included since the lookback ends at last day of last
    # month.
    if today.day >= 1:
        _spending(session, bank, 100_000.0, date(today.year, today.month, 1))
    # Also insert $1k of consistent spending in each of the last 3
    # full months so we have a real burn baseline.
    for (y, m) in _trailing_months(3):
        _spending(session, bank, 1000.0, date(y, m, 5))

    body = client.get("/api/burn-rate?lookback_months=3").json()
    # Burn should reflect the $1k/month, NOT be inflated by the current-
    # month $100k charge.
    assert abs(body["monthly_burn"] - 1000.0) < 0.01


def test_burn_rate_fixtures_share_the_endpoints_clock_at_month_end(client, session, monkeypatch):
    """Evening ET on the last of a month is already the 1st in UTC. Pin
    the endpoint's clock there: fixtures built from `date.today()` (UTC)
    landed a month past the lookback window and four tests failed for
    ~4 hours every month. Both clocks must be `today_local()`."""
    import backend.app.api.routes as routes
    pinned = date(2024, 1, 31)
    monkeypatch.setattr(routes, "today_local", lambda: pinned)
    monkeypatch.setitem(globals(), "today_local", lambda: pinned)
    test_burn_rate_excludes_partial_current_month(client, session)


def test_burn_rate_excludes_archived_simplefin(client, session):
    """Archived SimpleFIN bank shouldn't count toward liquid assets."""
    _simplefin_account(session, "Old BoA", kind="bank", balance=999_999.0, archived=True)
    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert body["breakdown"]["simplefin_bank"] == 0.0


def test_burn_rate_excludes_credit_cards(client, session):
    """SimpleFIN credit-card balances (negative) shouldn't subtract from
    liquid assets — they already drag net worth via their own tile."""
    _simplefin_account(session, "Citi", kind="credit_card", balance=-5000.0)
    _simplefin_account(session, "BoA", kind="bank", balance=2000.0)
    body = client.get("/api/burn-rate?lookback_months=3").json()
    assert body["breakdown"]["simplefin_bank"] == 2000.0
    # Liquid does not include the -5000 CC.
    assert body["liquid_assets"] >= 2000.0


def test_burn_rate_validates_lookback_months(client):
    r = client.get("/api/burn-rate?lookback_months=0")
    assert r.status_code == 422
    r = client.get("/api/burn-rate?lookback_months=25")
    assert r.status_code == 422
