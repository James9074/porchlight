"""Manual pair/exclude endpoints — user-declared washes.

Covers money moved out of the brokerage and right back in: two
real transactions that are neither spending nor saving. Pairing them
must drop both from real-spending analytics (and the monthly trend)
while surfacing the amount in the excluded-washes transparency figure.
"""
from datetime import date, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PairRejectionRow, PositionRow, SnapshotRow,
)
from backend.app.util.time import today_local


def _wipe(session):
    for model in (PositionRow, SnapshotRow, ActivityRow, AccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()


@pytest.fixture
def acct(session):
    _wipe(session)
    a = AccountRow(snaptrade_id="t-mp", name="Brokerage", type="taxable")
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _act(session, acct, sid, days_ago, type_, amount, description=""):
    row = ActivityRow(
        snaptrade_id=sid, account_id=acct.id,
        trade_date=today_local() - timedelta(days=days_ago),
        type=type_, amount=amount, description=description, raw_json="{}",
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def test_pair_and_unpair_roundtrip(client, session, acct):
    out = _act(session, acct, "t-out", 14, "WITHDRAWAL", -40_000.0, "WIRE OUT")
    back = _act(session, acct, "t-in", 9, "CONTRIBUTION", 40_000.0, "WIRE IN")

    r = client.post("/api/activities/pair", json={"activity_ids": [out.id, back.id]})
    assert r.status_code == 200
    pair_id = r.json()["pair_id"]
    assert pair_id.startswith("MANUAL-")

    session.expire_all()
    assert session.get(ActivityRow, out.id).transfer_pair_id == pair_id
    assert session.get(ActivityRow, back.id).transfer_pair_id == pair_id

    # Round-trips through the list endpoint for the UI badge.
    rows = client.get("/api/activities").json()
    by_id = {x["id"]: x for x in rows}
    assert by_id[out.id]["transfer_pair_id"] == pair_id

    # Unpair restores both rows.
    r = client.delete(f"/api/activities/pair/{pair_id}")
    assert r.status_code == 204
    session.expire_all()
    assert session.get(ActivityRow, out.id).transfer_pair_id is None
    assert session.get(ActivityRow, back.id).transfer_pair_id is None
    # A manual pair was the user's own call: undoing it doesn't stop the
    # auto-pairers from pairing these rows.
    assert session.exec(select(PairRejectionRow).where(
        PairRejectionRow.pair_id == pair_id)).all() == []


def test_pair_validation(client, session, acct):
    a = _act(session, acct, "t-a", 11, "WITHDRAWAL", -500.0)
    b = _act(session, acct, "t-b", 10, "WITHDRAWAL", -500.0)  # same sign
    r = client.post("/api/activities/pair", json={"activity_ids": [a.id, b.id]})
    assert r.status_code == 400

    r = client.post("/api/activities/pair", json={"activity_ids": [a.id, a.id]})
    assert r.status_code == 400

    r = client.post("/api/activities/pair", json={"activity_ids": [a.id, 999999]})
    assert r.status_code == 404

    c = _act(session, acct, "t-c", 4, "CONTRIBUTION", 500.0)
    client.post("/api/activities/pair", json={"activity_ids": [a.id, c.id]})
    d = _act(session, acct, "t-d", 4, "CONTRIBUTION", 500.0)
    r = client.post("/api/activities/pair", json={"activity_ids": [a.id, d.id]})
    assert r.status_code == 409  # a is already paired


def test_exclude_single_row(client, session, acct):
    a = _act(session, acct, "t-x", 5, "WITHDRAWAL", -1234.0, "ONE OFF")
    r = client.post(f"/api/activities/{a.id}/exclude")
    assert r.status_code == 200
    pair_id = r.json()["pair_id"]
    assert pair_id.startswith("IGNORE-")
    # Double-exclude is a conflict.
    assert client.post(f"/api/activities/{a.id}/exclude").status_code == 409
    # And removable.
    assert client.delete(f"/api/activities/pair/{pair_id}").status_code == 204


def test_undone_auto_pair_stays_undone(client, session, acct):
    """`pairing/backfill` documents this route as the way to undo a bad auto
    pair, so it must accept one — and the next `pair_all` must not simply
    re-create it."""
    from backend.app.engine.pairing import pair_all

    a = _act(session, acct, "t-w", 15, "WITHDRAWAL", -260.0, "BIGTOP TRAPEZE TICKETS")
    b = _act(session, acct, "t-d", 8, "DEPOSIT", 260.0, "BIGTOP TRAPEZEREFUND")
    assert pair_all(session).washes_paired == 1
    session.expire_all()
    pair_id = session.get(ActivityRow, a.id).transfer_pair_id
    assert pair_id.startswith("WASH-")

    assert client.delete(f"/api/activities/pair/{pair_id}").status_code == 204
    assert pair_all(session).washes_paired == 0
    session.expire_all()
    for row_id in (a.id, b.id):
        assert session.get(ActivityRow, row_id).transfer_pair_id is None
    rej = session.exec(select(PairRejectionRow).where(
        PairRejectionRow.pair_id == pair_id)).one()
    assert {(rej.a_source, rej.a_key), (rej.b_source, rej.b_key)} == {
        ("activity", a.snaptrade_id), ("activity", b.snaptrade_id),
    }
    r = client.delete("/api/activities/pair/MANUAL-nonexistent")
    assert r.status_code == 404


def test_manual_pair_drops_out_of_real_spending(client, session, acct):
    """A large out-and-back distorts the monthly real-spending trend until
    it's cancelled out."""
    today = today_local()
    out = _act(session, acct, "t-wash-out", 22, "WITHDRAWAL", -40_000.0, "WIRE OUT")
    back = _act(session, acct, "t-wash-in", 17, "CONTRIBUTION", 40_000.0, "WIRE BACK")
    # A real bill in the same window that must SURVIVE the exclusion.
    _act(session, acct, "t-bill", 15, "WITHDRAWAL", -2_000.0, "RENT PAYMENT")

    start = (today - timedelta(days=40)).isoformat()
    end = today.isoformat()

    # Same-account out-and-back: the rollover auto-pairer skips it by
    # design (it only matches across accounts), so the spike is real.
    before = client.get(f"/api/cashflow/real-spending?start={start}&end={end}").json()
    assert before["total_real_spending"] == pytest.approx(42_000.0)

    r = client.post("/api/activities/pair", json={"activity_ids": [out.id, back.id]})
    assert r.status_code == 200

    after = client.get(f"/api/cashflow/real-spending?start={start}&end={end}").json()
    assert after["total_real_spending"] == pytest.approx(2_000.0)
    # Transparency: both legs counted once (mag/2 per leg = 40k total).
    assert after["excluded_washes"] == pytest.approx(40_000.0)
    # Monthly trend series no longer carries the spike.
    trend_total = sum(m["total"] for m in after["monthly"])
    assert trend_total == pytest.approx(2_000.0)


def test_ignore_counts_full_magnitude_in_washes(client, session, acct):
    today = today_local()
    a = _act(session, acct, "t-one", 10, "WITHDRAWAL", -5_000.0, "ONE OFF")
    client.post(f"/api/activities/{a.id}/exclude")
    start = (today - timedelta(days=30)).isoformat()
    end = today.isoformat()
    rs = client.get(f"/api/cashflow/real-spending?start={start}&end={end}").json()
    assert rs["total_real_spending"] == pytest.approx(0.0)
    assert rs["excluded_washes"] == pytest.approx(5_000.0)


def test_excluded_inflow_reports_zero_washes(client, session, acct):
    """Excluding an inflow removes nothing from spending, so the
    transparency counter must not claim it did."""
    today = today_local()
    a = _act(session, acct, "t-inflow", 10, "CONTRIBUTION", 10_000.0)
    client.post(f"/api/activities/{a.id}/exclude")
    start = (today - timedelta(days=30)).isoformat()
    end = today.isoformat()
    rs = client.get(f"/api/cashflow/real-spending?start={start}&end={end}").json()
    assert rs["total_real_spending"] == pytest.approx(0.0)
    assert rs["excluded_washes"] == pytest.approx(0.0)


def test_unequal_manual_pair_reports_outflow_leg_only(client, session, acct):
    """MANUAL pairs aren't magnitude-constrained: the counter reports
    the spending actually removed (the outflow leg), not an average."""
    today = today_local()
    out = _act(session, acct, "t-uo", 10, "WITHDRAWAL", -1_000.0)
    back = _act(session, acct, "t-ui", 8, "CONTRIBUTION", 10.0)
    client.post("/api/activities/pair", json={"activity_ids": [out.id, back.id]})
    start = (today - timedelta(days=30)).isoformat()
    end = today.isoformat()
    rs = client.get(f"/api/cashflow/real-spending?start={start}&end={end}").json()
    assert rs["total_real_spending"] == pytest.approx(0.0)
    assert rs["excluded_washes"] == pytest.approx(1_000.0)


def test_real_spending_accepts_a_one_day_window(client, session, acct):
    """Both ends are inclusive, so start == end is the 1st of the month's
    month-to-date, so it must not be a 400."""
    today = today_local()
    _act(session, acct, "t-today", 0, "WITHDRAWAL", -2_000.0, "RENT PAYMENT")
    _act(session, acct, "t-yday", 1, "WITHDRAWAL", -500.0, "RENT PAYMENT")
    day = today.isoformat()
    r = client.get(f"/api/cashflow/real-spending?start={day}&end={day}")
    assert r.status_code == 200
    assert r.json()["total_real_spending"] == pytest.approx(2_000.0)
    prev = (today - timedelta(days=1)).isoformat()
    r = client.get(f"/api/cashflow/real-spending?start={day}&end={prev}")
    assert r.status_code == 400
