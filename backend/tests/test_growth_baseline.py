"""/api/growth baseline: start_value and year boundaries must line up with
the flows counted against them.

- Snapshots are end-of-day, so the baseline is the end of the day BEFORE
  start; a flow dated `start` is counted once (as a flow), never also
  inside start_value.
- An account first snapshotted after the baseline (a rollover
  source) is back-filled as first snapshot minus the flows between, so a
  rollover out of it is a wash, not appreciation.
- Wash pairs drop only with both legs in scope.
- by_year boundaries use the same per-account value, so years chain and
  sum to the total.
All markets here are flat: appreciation must come out ~0 everywhere.
"""
from datetime import date, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import AccountRow, ActivityRow, PositionRow, SnapshotRow
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _wipe(session):
    for model in (PositionRow, SnapshotRow, ActivityRow, AccountRow):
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
    session.add(SnapshotRow(snapshot_date=d, account_id=acct.id, total=total))
    session.commit()


def _act(session, acct, sid, d, type_, amount, pair_id=None):
    session.add(ActivityRow(
        snaptrade_id=sid, account_id=acct.id, trade_date=d, type=type_,
        amount=amount, description="", raw_json="{}", transfer_pair_id=pair_id,
    ))
    session.commit()


def _growth(client, start, end, acct=None, by_year=False):
    url = f"/api/growth?start={start.isoformat()}&end={end.isoformat()}"
    if acct is not None:
        url += f"&account_id={acct.id}"
    if by_year:
        url += "&by_year=true"
    r = client.get(url)
    assert r.status_code == 200, r.text
    return r.json()


def _assert_years_chain(g):
    years = g["by_year"]
    for prev, nxt in zip(years, years[1:]):
        assert nxt["start_value"] == pytest.approx(prev["end_value"])
    assert sum(y["appreciation"] for y in years) == pytest.approx(g["appreciation"], abs=0.01)


def test_rollover_source_first_snapshotted_after_start(client, session):
    """A rollover source: its first snapshot lands after start, then it is
    withdrawn and rolled into a brand-new 401(k)."""
    base = today_local() - timedelta(days=60)
    flat = _acct(session, "gb-flat", "Brokerage")
    old = _acct(session, "gb-old", "Old 401k")
    k401 = _acct(session, "gb-401k", "401k")
    _snap(session, flat, base - timedelta(days=5), 100_000.0)
    _snap(session, old, base + timedelta(days=12), 64_000.00)
    _act(session, old, "gb-w", base + timedelta(days=13), "WITHDRAWAL", -64_000.00)
    _snap(session, old, base + timedelta(days=13), 0.0)
    _snap(session, k401, base + timedelta(days=13), 0.08)
    _act(session, k401, "gb-t", base + timedelta(days=16), "TRANSFER", 64_000.00)
    _snap(session, k401, base + timedelta(days=16), 64_000.08)

    g = _growth(client, base, base + timedelta(days=40), by_year=True)
    assert g["start_value"] == pytest.approx(100_000.0 + 64_000.00 + 0.08)
    assert g["end_value"] == pytest.approx(164_000.08)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    for y in g["by_year"]:
        assert y["appreciation"] == pytest.approx(0.0, abs=0.01)
    _assert_years_chain(g)

    # Start ON the withdrawal day: the end-of-day snapshot already shows
    # the money gone, so the baseline is the day before.
    g = _growth(client, base + timedelta(days=13), base + timedelta(days=40))
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_flow_on_start_date_counted_once(client, session):
    base = today_local() - timedelta(days=60)
    a = _acct(session, "gb-a", "401k")
    _snap(session, a, base, 100_000.0)
    _act(session, a, "gb-dep", base + timedelta(days=5), "TRANSFER", 52_000.00)
    _snap(session, a, base + timedelta(days=5), 152_000.00)
    _snap(session, a, base + timedelta(days=20), 152_000.00)

    g = _growth(client, base + timedelta(days=5), base + timedelta(days=20), acct=a)
    assert g["start_value"] == pytest.approx(100_000.0)
    assert g["net_contributions"] == pytest.approx(52_000.00)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_start_on_first_snapshot_funding_day(client, session):
    """/portfolio clamps start to the account's earliest snapshot, which
    is usually its funding day: still 200, deposit counted, no fake gain."""
    base = today_local() - timedelta(days=60)
    a = _acct(session, "gb-new", "New")
    _act(session, a, "gb-open", base, "CONTRIBUTION", 20_000.0)
    _snap(session, a, base, 20_000.0)
    _snap(session, a, base + timedelta(days=10), 20_000.0)

    g = _growth(client, base, base + timedelta(days=10), acct=a)
    assert g["start_value"] == pytest.approx(0.0)
    assert g["net_contributions"] == pytest.approx(20_000.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_manual_pair_split_by_window_counts_lone_leg(client, session):
    base = today_local() - timedelta(days=60)
    a = _acct(session, "gb-m", "Brokerage")
    _snap(session, a, base, 90_000.0)
    _act(session, a, "gb-out", base + timedelta(days=2), "WITHDRAWAL", -40_000.0, "MANUAL-gbwash")
    _snap(session, a, base + timedelta(days=2), 50_000.0)
    _act(session, a, "gb-back", base + timedelta(days=7), "CONTRIBUTION", 40_000.0, "MANUAL-gbwash")
    _snap(session, a, base + timedelta(days=7), 90_000.0)

    # Both legs in scope: dropped (wash), still ~0 appreciation.
    g = _growth(client, base + timedelta(days=1), base + timedelta(days=10), acct=a)
    assert g["contributions_in"] == pytest.approx(0.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    # Window starts between the legs: the redeposit is a real flow.
    g = _growth(client, base + timedelta(days=4), base + timedelta(days=10), acct=a)
    assert g["contributions_in"] == pytest.approx(40_000.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_cross_account_manual_pair_per_account(client, session):
    base = today_local() - timedelta(days=60)
    src = _acct(session, "gb-src", "Brokerage")
    dst = _acct(session, "gb-dst", "Roth")
    _snap(session, src, base, 50_000.0)
    _snap(session, dst, base, 10_000.0)
    _act(session, src, "gb-x1", base + timedelta(days=3), "WITHDRAWAL", -20_000.0, "MANUAL-gbx")
    _act(session, dst, "gb-x2", base + timedelta(days=3), "CONTRIBUTION", 20_000.0, "MANUAL-gbx")
    _snap(session, src, base + timedelta(days=3), 30_000.0)
    _snap(session, dst, base + timedelta(days=3), 30_000.0)

    end = base + timedelta(days=10)
    for acct in (src, dst):
        g = _growth(client, base + timedelta(days=1), end, acct=acct)
        assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    g = _growth(client, base + timedelta(days=1), end)
    assert g["contributions_in"] == pytest.approx(0.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_by_year_forward_fills_and_chains(client, session):
    """One account misses its Dec 31 snapshot (a failed holdings sync);
    a Jan 1 deposit and a wash pair straddling the boundary must each be
    counted once, in the right year."""
    y = today_local().year - 1
    dec31 = date(y, 12, 31)
    a = _acct(session, "gb-y1", "401k")
    b = _acct(session, "gb-y2", "Brokerage")
    for i in range(-5, 15):
        _snap(session, a, dec31 + timedelta(days=i), 100_000.0 if i < 1 else 101_000.0)
    _act(session, a, "gb-jan1", dec31 + timedelta(days=1), "CONTRIBUTION", 1_000.0)
    _snap(session, b, dec31 - timedelta(days=5), 50_000.0)
    _act(session, b, "gb-wo", dec31 - timedelta(days=1), "WITHDRAWAL", -5_000.0, "MANUAL-gbyr")
    _snap(session, b, dec31 - timedelta(days=1), 45_000.0)
    # b has no row on Dec 31 — forward-fill it, don't drop it.
    _act(session, b, "gb-wb", dec31 + timedelta(days=3), "CONTRIBUTION", 5_000.0, "MANUAL-gbyr")
    _snap(session, b, dec31 + timedelta(days=3), 50_000.0)

    g = _growth(client, dec31 - timedelta(days=4), dec31 + timedelta(days=14), by_year=True)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    years = {r["year"]: r for r in g["by_year"]}
    assert years[y]["end_value"] == pytest.approx(145_000.0)
    assert years[y + 1]["end_value"] == pytest.approx(g["end_value"])
    for r in g["by_year"]:
        assert r["appreciation"] == pytest.approx(0.0, abs=0.01)
    _assert_years_chain(g)
