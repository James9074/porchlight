"""/api/simplefin/accounts/{id}/history and /api/simplefin/accounts-change —
the bank/credit-card side of the portfolio page."""
from datetime import timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    for model in (SimpleFINTransactionRow, SimpleFINSnapshotRow, SimpleFINAccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


def _account(session, name="Checking", balance=1000.0, kind="bank", archived=False):
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{name}", name=name, balance=balance, kind=kind,
        archived=archived,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _snap(session, account, days_ago, balance):
    session.add(SimpleFINSnapshotRow(
        snapshot_date=today_local() - timedelta(days=days_ago),
        simplefin_account_id=account.id, balance=balance,
    ))
    session.commit()


def test_history_sorted_and_signed(client, session):
    card = _account(session, name="Visa", balance=-300.0, kind="credit_card")
    other = _account(session, name="Checking")
    _snap(session, card, 0, -300.0)
    _snap(session, card, 2, -150.0)
    _snap(session, card, 1, -200.0)
    _snap(session, other, 1, 999.0)   # must not leak into the card's series

    body = client.get(f"/api/simplefin/accounts/{card.id}/history").json()

    assert [p["balance"] for p in body] == [-150.0, -200.0, -300.0]
    assert body[-1]["date"] == today_local().isoformat()


def test_history_date_bounds(client, session):
    acct = _account(session)
    for d in range(5):
        _snap(session, acct, d, 100.0 + d)
    start = (today_local() - timedelta(days=3)).isoformat()
    end = (today_local() - timedelta(days=1)).isoformat()

    body = client.get(
        f"/api/simplefin/accounts/{acct.id}/history?start={start}&end={end}"
    ).json()

    assert [p["date"] for p in body] == [
        (today_local() - timedelta(days=d)).isoformat() for d in (3, 2, 1)
    ]


def test_history_archived_account_still_served(client, session):
    acct = _account(session, archived=True)
    _snap(session, acct, 1, 50.0)
    body = client.get(f"/api/simplefin/accounts/{acct.id}/history").json()
    assert len(body) == 1


def test_history_unknown_account_404(client):
    assert client.get("/api/simplefin/accounts/987654/history").status_code == 404


def test_accounts_change(client, session):
    bank = _account(session, name="Checking", balance=1200.0)
    card = _account(session, name="Visa", balance=-500.0, kind="credit_card")
    lone = _account(session, name="New", balance=10.0)
    gone = _account(session, name="Old", archived=True)
    _account(session, name="Never synced")
    _snap(session, bank, 0, 1200.0)
    _snap(session, bank, 3, 1000.0)    # prior = most recent earlier snapshot
    _snap(session, bank, 5, 1.0)
    _snap(session, card, 0, -500.0)
    _snap(session, card, 1, -400.0)
    _snap(session, lone, 0, 10.0)
    _snap(session, gone, 0, 5.0)

    by_id = {c["account_id"]: c for c in client.get("/api/simplefin/accounts-change").json()}

    assert set(by_id) == {bank.id, card.id, lone.id}
    assert by_id[bank.id]["change_abs"] == 200.0
    assert by_id[bank.id]["change_pct"] == 20.0
    assert by_id[bank.id]["prior_date"] == (today_local() - timedelta(days=3)).isoformat()
    # New charge on a card: more debt → negative change, % vs |prior|.
    assert by_id[card.id]["change_abs"] == -100.0
    assert by_id[card.id]["change_pct"] == -25.0
    # Single snapshot → no change, no prior date.
    assert by_id[lone.id]["change_abs"] == 0.0
    assert by_id[lone.id]["prior_date"] is None


def test_accounts_change_pct_is_not_pre_rounded(client, session):
    """Regression: change_pct went out rounded to 3 places and the UI's
    formatPct(n, 2) rounded again, so -0.72502% showed as -0.72%."""
    acct = _account(session, balance=20650.10)
    _snap(session, acct, 0, 20650.10)
    _snap(session, acct, 1, 20800.00)

    row = next(c for c in client.get("/api/simplefin/accounts-change").json()
               if c["account_id"] == acct.id)

    assert row["change_pct"] == pytest.approx(-149.90 / 20800.00 * 100, abs=1e-9)
