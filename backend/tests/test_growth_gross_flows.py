"""Gross in/out flows on /api/growth.

An account used like a checking account (pay in, bills out) can have a
near-zero or negative *net* contribution figure however much was paid in;
the gross split is what makes that legible.
User-declared washes (MANUAL-) and internal transfer pairs fully inside
the query scope (INTXFR-, both legs present) net to zero and must not
inflate either gross side.
"""
from datetime import timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import AccountRow, ActivityRow, PositionRow, SnapshotRow
from backend.app.util.time import today_local


def _wipe(session):
    for model in (PositionRow, SnapshotRow, ActivityRow, AccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()


def _acct(session, sid, name):
    a = AccountRow(snaptrade_id=sid, name=name, type="taxable")
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


@pytest.fixture
def acct(session):
    _wipe(session)
    a = _acct(session, "t-gf", "Brokerage")
    # Baseline snapshot so growth has a start value.
    session.add(SnapshotRow(
        snapshot_date=today_local() - timedelta(days=60), account_id=a.id, total=100_000.0,
    ))
    session.commit()
    return a


def _act(session, acct, sid, days_ago, type_, amount, pair_id=None):
    row = ActivityRow(
        snaptrade_id=sid, account_id=acct.id,
        trade_date=today_local() - timedelta(days=days_ago),
        type=type_, amount=amount, description="", raw_json="{}",
        transfer_pair_id=pair_id,
    )
    session.add(row)
    session.commit()
    return row


def _growth(client, acct, days=50):
    start = (today_local() - timedelta(days=days)).isoformat()
    end = today_local().isoformat()
    r = client.get(f"/api/growth?start={start}&end={end}&account_id={acct.id}")
    assert r.status_code == 200
    return r.json()


def test_gross_split_exposed(client, session, acct):
    _act(session, acct, "g-in1", 30, "CONTRIBUTION", 10_000.0)
    _act(session, acct, "g-in2", 20, "CONTRIBUTION", 5_000.0)
    _act(session, acct, "g-out1", 10, "WITHDRAWAL", -18_000.0)

    g = _growth(client, acct)
    assert g["contributions_in"] == pytest.approx(15_000.0)
    assert g["withdrawals_out"] == pytest.approx(18_000.0)
    assert g["net_contributions"] == pytest.approx(-3_000.0)


def test_manual_wash_excluded_from_gross(client, session, acct):
    """A $40k out-and-back must not read as $40k contributed."""
    _act(session, acct, "g-real", 25, "CONTRIBUTION", 9_000.0)
    _act(session, acct, "g-wo", 22, "WITHDRAWAL", -40_000.0, "MANUAL-testpair")
    _act(session, acct, "g-wb", 17, "CONTRIBUTION", 40_000.0, "MANUAL-testpair")

    g = _growth(client, acct)
    assert g["contributions_in"] == pytest.approx(9_000.0)
    assert g["withdrawals_out"] == pytest.approx(0.0)
    assert g["net_contributions"] == pytest.approx(9_000.0)


def test_intxfr_pair_in_scope_excluded(client, session, acct):
    """Sub-account journal shuffles (both legs in scope) are symmetric
    noise, not flows."""
    _act(session, acct, "g-j1", 15, "JOURNALED", -6_000.0, "INTXFR-testj")
    _act(session, acct, "g-j2", 15, "JOURNALED", 6_000.0, "INTXFR-testj")
    _act(session, acct, "g-in", 10, "CONTRIBUTION", 1_000.0)

    g = _growth(client, acct)
    assert g["contributions_in"] == pytest.approx(1_000.0)
    assert g["withdrawals_out"] == pytest.approx(0.0)


def test_intxfr_single_leg_kept(client, session, acct):
    """A cross-account transfer leg queried alone really did move money
    out of this account — it stays."""
    other = _acct(session, "t-gf2", "Other")
    _act(session, acct, "g-x1", 15, "TRANSFER", -3_200.0, "INTXFR-cross")
    row = ActivityRow(
        snaptrade_id="g-x2", account_id=other.id,
        trade_date=today_local() - timedelta(days=11),
        type="TRANSFER", amount=3_200.0, description="", raw_json="{}",
        transfer_pair_id="INTXFR-cross",
    )
    session.add(row)
    session.commit()

    g = _growth(client, acct)
    assert g["withdrawals_out"] == pytest.approx(3_200.0)
    assert g["net_contributions"] == pytest.approx(-3_200.0)
