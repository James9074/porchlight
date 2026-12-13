"""Tests for /api/cashflow/yoy."""
from datetime import date, datetime, time, timezone, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)


@pytest.fixture(autouse=True)
def _clean(session):
    """Wipe rows before each test."""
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


def _account(session, name="Brokerage"):
    a = AccountRow(snaptrade_id=f"acct-{name}", name=name, total=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _activity(session, account, sf_id, trade_date, amount, description, type_="WITHDRAWAL"):
    r = ActivityRow(
        snaptrade_id=sf_id, account_id=account.id,
        trade_date=trade_date, type=type_,
        description=description, amount=amount,
    )
    session.add(r)
    session.commit()
    return r


def _sf_account(session, name="Citi", kind="credit_card"):
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{name}", name=name, kind=kind, balance=0.0,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _sf_tx(session, account, sf_id, posted_date, amount, *,
           payee=None, description="", category=None, transfer_pair_id=None):
    # Noon UTC, matching what SimpleFIN actually emits (12:00:00 /
    # 11:59:59) — deliberately mid-day so converting to the app's
    # Eastern timezone can't shift the calendar date. A midnight-UTC
    # fixture is unrealistic and lands on the previous local day,
    # which silently moved month-boundary rows into the wrong month.
    posted = datetime.combine(posted_date, time(12, 0), tzinfo=timezone.utc)
    t = SimpleFINTransactionRow(
        simplefin_id=sf_id, account_id=account.id, posted=posted,
        amount=amount, description=description, payee=payee,
        category=category, transfer_pair_id=transfer_pair_id,
    )
    session.add(t)
    session.commit()
    return t


def test_yoy_basic_bucket(client, session):
    """$2k mortgage in current period vs $1.5k mortgage same period
    last year → +33% delta."""
    broker = _account(session)
    # Current period: 2026-01 → 2026-04
    for m in [1, 2, 3, 4]:
        _activity(
            session, broker, f"act-cur-{m}",
            date(2026, m, 9), -500.0,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT",
        )
    # Prior period: 2025-01 → 2025-04
    for m in [1, 2, 3, 4]:
        _activity(
            session, broker, f"act-prior-{m}",
            date(2025, m, 9), -375.0,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT",
        )
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30&granularity=bucket"
    ).json()
    mortgage_row = next((r for r in body["rows"] if r["key"] == "mortgage"), None)
    assert mortgage_row is not None
    assert mortgage_row["current_amount"] == 2000.0
    assert mortgage_row["prior_amount"] == 1500.0
    assert mortgage_row["delta_abs"] == 500.0
    assert abs(mortgage_row["delta_pct"] - 33.33) < 0.1


def test_yoy_unavailable_when_no_prior(client, session):
    """Bucket present in current period but not prior → unavailable list."""
    broker = _account(session)
    for m in [1, 2, 3]:
        _activity(
            session, broker, f"act-{m}",
            date(2026, m, 9), -500.0,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT",
        )
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30"
    ).json()
    mortgage_row = next((r for r in body["rows"] if r["key"] == "mortgage"), None)
    assert mortgage_row is not None
    assert mortgage_row["prior_amount"] is None
    assert mortgage_row["delta_abs"] is None
    assert "Mortgage" in body["unavailable"]


def test_yoy_excludes_paired_rows(client, session):
    """A wash-paired row in either window must NOT contribute to deltas."""
    broker = _account(session)
    for m in [1, 2, 3]:
        a = _activity(
            session, broker, f"act-cur-{m}",
            date(2026, m, 9), -500.0,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT",
        )
        if m == 2:
            a.transfer_pair_id = "WASH-foo"
            session.add(a)
            session.commit()
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30"
    ).json()
    mortgage_row = next((r for r in body["rows"] if r["key"] == "mortgage"), None)
    # Only 2 unpaired rows × $500 = $1000
    assert mortgage_row["current_amount"] == 1000.0


def test_yoy_category_granularity(client, session):
    """Same logic but bucketing by SimpleFIN category."""
    cc = _sf_account(session, "Citi", kind="credit_card")
    for m in [1, 2, 3]:
        _sf_tx(session, cc, f"sf-cur-{m}", date(2026, m, 5), -50.0,
               category="dining")
    for m in [1, 2, 3]:
        _sf_tx(session, cc, f"sf-prior-{m}", date(2025, m, 5), -40.0,
               category="dining")
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30&granularity=category"
    ).json()
    dining = next((r for r in body["rows"] if r["key"] == "dining"), None)
    assert dining is not None
    assert dining["current_amount"] == 150.0
    assert dining["prior_amount"] == 120.0
    assert dining["delta_abs"] == 30.0


def test_yoy_rejects_inverted_range(client):
    r = client.get("/api/cashflow/yoy?start=2026-04-30&end=2026-01-01")
    assert r.status_code == 400


def test_yoy_rejects_bad_granularity(client):
    r = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30&granularity=quarterly"
    )
    assert r.status_code == 400


def test_yoy_response_shape(client, session):
    """Response includes prior window dates + simplefin_earliest."""
    broker = _account(session)
    _activity(session, broker, "a", date(2026, 1, 9), -100.0,
              "DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30"
    ).json()
    assert body["start_date"] == "2026-01-01"
    assert body["end_date"] == "2026-04-30"
    assert body["prior_start_date"] == "2025-01-01"
    assert body["prior_end_date"] == "2025-04-30"
    assert "simplefin_earliest" in body


def test_yoy_total_summary(client, session):
    """`total_current`, `total_prior`, `total_delta_abs/pct` summed correctly."""
    broker = _account(session)
    _activity(session, broker, "cur", date(2026, 2, 9), -1000.0,
              "DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    _activity(session, broker, "prior", date(2025, 2, 9), -800.0,
              "DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    body = client.get(
        "/api/cashflow/yoy?start=2026-01-01&end=2026-04-30"
    ).json()
    assert body["total_current"] == 1000.0
    assert body["total_prior"] == 800.0
    assert body["total_delta_abs"] == 200.0
    assert body["total_delta_pct"] == 25.0


def test_yoy_headline_counts_spend_that_changed_bucket(client, session):
    """Spend that moved bucket year to year (untracked card payments last
    year, card charges this year) must land on both sides of the headline.
    Dropping current-only buckets while keeping prior-only ones could flip
    the sign."""
    broker = _account(session)
    card = _sf_account(session, "Citi", kind="credit_card")
    # SimpleFIN coverage starts before the prior window, so it's comparable.
    _sf_tx(session, card, "sf-old", date(2024, 12, 1), -1.0)
    # Prior: card spend seen only as Fidelity card payments to an untracked card.
    _activity(session, broker, "prior-cc", date(2025, 3, 10), -900.0,
              "DIRECT DEBIT DISCOVER CARD PAYMENT")
    # Current: the same kind of spend as card charges, plus a smaller proxy.
    _sf_tx(session, card, "sf-cur", date(2026, 3, 12), -1500.0,
           description="WHOLE FOODS")
    _activity(session, broker, "cur-cc", date(2026, 3, 10), -300.0,
              "DIRECT DEBIT DISCOVER CARD PAYMENT")
    body = client.get(
        "/api/cashflow/yoy?start=2026-03-01&end=2026-03-31"
    ).json()
    assert body["total_current"] == 1800.0
    assert body["total_prior"] == 900.0
    assert body["total_delta_abs"] == 900.0
    assert body["total_delta_pct"] == 100.0


def test_yoy_headline_withheld_when_prior_predates_simplefin(client, session):
    """Bank and card buckets can't exist before SimpleFIN connected, so a
    prior window starting earlier has no honest baseline."""
    broker = _account(session)
    card = _sf_account(session, "Citi", kind="credit_card")
    _activity(session, broker, "prior-cc", date(2025, 3, 10), -900.0,
              "DIRECT DEBIT DISCOVER CARD PAYMENT")
    _sf_tx(session, card, "sf-cur", date(2026, 3, 12), -1500.0,
           description="WHOLE FOODS")
    body = client.get(
        "/api/cashflow/yoy?start=2026-03-01&end=2026-03-31"
    ).json()
    assert body["total_current"] == 1500.0
    assert body["total_prior"] is None
    assert body["total_delta_abs"] is None
    assert body["total_delta_pct"] is None
