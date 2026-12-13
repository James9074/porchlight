"""/api/networth: a day's value must not depend on the requested window.

`start` and `end` are plain filters. Accounts whose last row falls before it (sparse
SimpleFIN cards, a brokerage account with a gap) must carry that value into
the window, and an in-flight rollover hold must use the source's real
pre-withdrawal snapshot even when the window starts mid-transit. An
account first snapshotted after `end` still gets its flat back-fill.
"""
from datetime import timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SimpleFINAccountRow,
    SimpleFINSnapshotRow, SimpleFINTransactionRow, SnapshotRow,
)
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _wipe(session):
    for model in (
        PositionRow, SnapshotRow, ActivityRow, AccountRow,
        SimpleFINTransactionRow, SimpleFINSnapshotRow, SimpleFINAccountRow,
    ):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


def _acct(session, sid, name):
    a = AccountRow(snaptrade_id=sid, name=name, type="taxable")
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _snap(session, acct, d, total):
    session.add(SnapshotRow(snapshot_date=d, account_id=acct.id, total=total, cash=total))


def _points(client, **params):
    qs = "&".join(f"{k}={v.isoformat()}" for k, v in params.items())
    r = client.get(f"/api/networth?{qs}")
    assert r.status_code == 200
    return {p["date"]: p for p in r.json()}


def test_sparse_accounts_carry_pre_window_value(client, session):
    base = today_local() - timedelta(days=60)
    anchor = _acct(session, "nw-anchor", "Daily")
    gappy = _acct(session, "nw-gappy", "Gappy")
    for i in range(0, 21):
        _snap(session, anchor, base + timedelta(days=i), 10_000.0)
    # Brokerage gap: last row before the window, next one inside it later.
    _snap(session, gappy, base + timedelta(days=2), 5_000.0)
    _snap(session, gappy, base + timedelta(days=15), 6_000.0)
    card = SimpleFINAccountRow(simplefin_id="nw-card", name="Card", kind="credit_card")
    bank = SimpleFINAccountRow(simplefin_id="nw-bank", name="Bank", kind="bank")
    session.add(card)
    session.add(bank)
    session.commit()
    session.add(SimpleFINSnapshotRow(
        snapshot_date=base + timedelta(days=3), simplefin_account_id=card.id, balance=-1_300.00,
    ))
    session.add(SimpleFINSnapshotRow(
        snapshot_date=base + timedelta(days=4), simplefin_account_id=bank.id, balance=1_700.00,
    ))
    session.add(SimpleFINSnapshotRow(
        snapshot_date=base + timedelta(days=16), simplefin_account_id=bank.id, balance=1_900.0,
    ))
    session.commit()

    full = _points(client)
    start = base + timedelta(days=10)
    windowed = _points(client, start=start)
    # The seeds never emit points of their own.
    assert min(windowed) == start.isoformat()
    for d, p in windowed.items():
        assert p == full[d], d
    first = windowed[start.isoformat()]
    assert first["simplefin_assets"] == pytest.approx(1_700.00)
    assert first["simplefin_liabilities"] == pytest.approx(-1_300.00)
    assert first["brokerage_taxable"] == pytest.approx(15_000.0)


def test_rollover_hold_independent_of_window(client, session):
    """Rollover: the window starts on the withdrawal day."""
    w = today_local() - timedelta(days=30)
    other = _acct(session, "nw-other", "Other")
    src = _acct(session, "nw-src", "Old 401k")
    dst = _acct(session, "nw-dst", "401k")
    for i in range(-10, 10):
        _snap(session, other, w + timedelta(days=i), 100_000.0)
    _snap(session, src, w - timedelta(days=3), 70_000.0)
    _snap(session, src, w, 0.0)
    _snap(session, dst, w + timedelta(days=3), 70_000.0)
    session.add(ActivityRow(
        snaptrade_id="nw-w", account_id=src.id, trade_date=w,
        type="WITHDRAWAL", amount=-70_000.0, description="", raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="nw-c", account_id=dst.id, trade_date=w + timedelta(days=3),
        type="TRANSFER", amount=70_000.0, description="", raw_json="{}",
    ))
    session.commit()

    end = w + timedelta(days=5)
    wide = _points(client, start=w - timedelta(days=5), end=end)
    for start in (w, w + timedelta(days=1)):
        narrow = _points(client, start=start, end=end)
        for d in (w, w + timedelta(days=1)):
            if d.isoformat() in narrow:
                assert narrow[d.isoformat()]["total"] == wide[d.isoformat()]["total"]
    # Transit days hold the source's pre-withdrawal value.
    assert wide[w.isoformat()]["brokerage_taxable"] == pytest.approx(170_000.0)
    assert wide[(w + timedelta(days=1)).isoformat()]["brokerage_taxable"] == pytest.approx(170_000.0)
    one_day = _points(client, start=w + timedelta(days=1), end=w + timedelta(days=1))
    assert one_day[(w + timedelta(days=1)).isoformat()]["brokerage_taxable"] == pytest.approx(170_000.0)


def test_account_first_snapshotted_after_end_still_back_fills(client, session):
    base = today_local() - timedelta(days=40)
    early = _acct(session, "nw-early", "Early")
    late = _acct(session, "nw-late", "Synced late")
    for i in (0, 1, 3):
        _snap(session, early, base + timedelta(days=i), 100.0)
    _snap(session, late, base + timedelta(days=14), 300_000.0)
    session.commit()

    full = _points(client)
    end = base + timedelta(days=1)
    windowed = _points(client, end=end)
    # The seed after `end` never emits a point of its own.
    assert max(windowed) == end.isoformat()
    for d, p in windowed.items():
        assert p == full[d], d
    assert windowed[end.isoformat()]["brokerage_taxable"] == pytest.approx(300_100.0)
