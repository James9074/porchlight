"""/api/cashflow/yoy window guard + /api/cashflow/net unclassified warning.

Fixture dates derive from `today_local()`, so they don't rot.
"""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINSnapshotRow, SimpleFINTransactionRow,
)
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    for model in (SimpleFINSnapshotRow, SimpleFINTransactionRow,
                  SimpleFINAccountRow, ActivityRow, PositionRow,
                  SnapshotRow, AccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


def _last_month() -> tuple[date, date]:
    first_this = today_local().replace(day=1)
    end = first_this - timedelta(days=1)
    return end.replace(day=1), end


def _card(session, name="Citi") -> SimpleFINAccountRow:
    a = SimpleFINAccountRow(simplefin_id=f"sf-{name}", name=name, org_name=name,
                            kind="credit_card", balance=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _tx(session, account, sf_id, when: date, amount: float, description: str):
    session.add(SimpleFINTransactionRow(
        simplefin_id=sf_id, account_id=account.id,
        posted=datetime.combine(when, time(12, 0), tzinfo=timezone.utc),
        amount=amount, description=description,
    ))
    session.commit()


# ------------------------------------------------------------ yoy window
def test_yoy_rejects_windows_longer_than_a_year(client):
    """The prior window is the same span shifted 365 days. Over a longer
    window the two overlap: cumulative spend against cumulative spend minus
    a year."""
    end = today_local()
    r = client.get(f"/api/cashflow/yoy?start={end - timedelta(days=366)}&end={end}")
    assert r.status_code == 400, r.text
    r = client.get(f"/api/cashflow/yoy?start=2020-01-01&end={end}")
    assert r.status_code == 400, r.text


def test_yoy_accepts_a_trailing_year_including_leap_span(client):
    """The spending page's 1Y window (same day last year + 1 → today) is 364
    days apart, or 365 when it spans Feb 29 — both must still compare."""
    end = today_local()
    for span in (364, 365):
        r = client.get(f"/api/cashflow/yoy?start={end - timedelta(days=span)}&end={end}")
        assert r.status_code == 200, r.text


def test_yoy_365_day_span_does_not_count_start_day_twice(session, client):
    """Both windows are inclusive. Shifting a 365-day span back 365 days
    made the prior window end on `start`, so spend on that day was counted
    as both this year and last year."""
    end = today_local() - timedelta(days=1)
    start = end - timedelta(days=365)
    _tx(session, _card(session), "a", start, -500.0, "LAMPWORKS 00042 PORTLAND OR")
    body = client.get(f"/api/cashflow/yoy?start={start}&end={end}").json()
    assert body["total_current"] == 500.0
    assert not body["total_prior"]  # None: no prior-year spend at all

    # The prior window still reaches back to the day before `start`.
    _tx(session, _card(session, "Amex"), "b", start - timedelta(days=1), -70.0,
        "LAMPWORKS 00042 PORTLAND OR")
    body = client.get(f"/api/cashflow/yoy?start={start}&end={end}").json()
    # Checked per row: the headline total_prior stays None until data covers
    # the whole prior window (like-for-like coverage, cashflow-classification).
    assert [r["prior_amount"] for r in body["rows"]] == [70.0]


# ------------------------------------------------- net warning wording
def test_unclassified_warning_is_currency_and_pluralised(session, client):
    start, end = _last_month()
    citi = _card(session)
    _tx(session, citi, "a", start + timedelta(days=2), -500.0, "LAMPWORKS 00042 PORTLAND OR")
    # A bare-merchant card credit is unclassified (see test_cashclass).
    _tx(session, citi, "b", start + timedelta(days=5), 3.15, "AIRLINE.EXAMPLE DENVER CO")
    body = client.get(f"/api/cashflow/net?start={start}&end={end}").json()
    assert "$3.15 across 1 row could not be classified; net is reported as a range." in body["warnings"]

    _tx(session, citi, "c", start + timedelta(days=6), 1234.0, "KIOSK 42 PORTLAND OR")
    body = client.get(f"/api/cashflow/net?start={start}&end={end}").json()
    assert "$1,237.15 across 2 rows could not be classified; net is reported as a range." in body["warnings"]
