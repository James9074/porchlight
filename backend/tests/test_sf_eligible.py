"""The read-side SimpleFIN views (by-category, top-purchases, YoY by
category, subscriptions, upcoming bills) count one population: no archived
accounts, and no second copy of a duplicated account's charges — while the
copy that is still syncing counts even when it was archived by mistake.

Fixture dates derive from `today_local()`, so they do not rot.
"""
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import select

from backend.app.db.models import (
    SimpleFINAccountRow, SimpleFINSnapshotRow, SimpleFINTransactionRow,
)
from backend.app.engine.sf_eligible import dedupe_simplefin_rows
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    for model in (SimpleFINSnapshotRow, SimpleFINTransactionRow, SimpleFINAccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


_seq = {"n": 0}


def _uid() -> str:
    _seq["n"] += 1
    return f"elig{_seq['n']}"


def _acct(session, name, kind="bank", *, archived=False, seen=None):
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{_uid()}", name=name, org_name=name, kind=kind,
        archived=archived, balance=0.0,
        balance_date=datetime.combine(seen, time(12), tzinfo=timezone.utc) if seen else None,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _tx(session, acct, when, amount, desc, *, category=None, payee=None):
    t = SimpleFINTransactionRow(
        simplefin_id=f"sf-tx-{_uid()}", account_id=acct.id,
        posted=datetime.combine(when, time(12), tzinfo=timezone.utc),
        amount=amount, description=desc, payee=payee, category=category,
    )
    session.add(t)
    session.commit()
    return t


def _months_back(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 - n
    return date(idx // 12, idx % 12 + 1, d.day)


@pytest.fixture
def relinked_bank(session):
    """A re-linked bank: the old copy (not archived) stopped syncing four months
    ago; the live copy was archived by mistake. Both hold the overlapping
    months; each also has rows the other lacks. Plus one plain archived
    account that must stay excluded."""
    today = today_local()
    last = today - timedelta(days=3)
    last = last.replace(day=min(last.day, 28))
    bill_dates = [_months_back(last, n) for n in range(5, -1, -1)]  # 6 months
    dead = _acct(session, "Everyday Checking", seen=bill_dates[2])
    live = _acct(session, "Everyday Checking", archived=True, seen=today)
    closed = _acct(session, "Closed Card", "credit_card", archived=True, seen=today)

    for i, d in enumerate(bill_dates):
        copies = (dead, live) if i < 3 else (live,)
        for a in copies:
            _tx(session, a, d, -210.0, "ACME AUTO FINANCE DES:LOAN", payee="Acme Auto Finance",
                category="auto")
    big = bill_dates[2] + timedelta(days=1)
    for a in (dead, live):
        _tx(session, a, big, -930.0, "Zelle payment to PAT DOE",
            category="home_services")
    _tx(session, dead, bill_dates[0] - timedelta(days=2), -40.0, "DEAD COPY ONLY",
        category="shopping")
    _tx(session, closed, today - timedelta(days=4), -999.0, "CLOSED CARD CHARGE",
        category="shopping")
    return SimpleNamespace(today=today, bill_dates=bill_dates, start=bill_dates[0] - timedelta(days=10))


def test_top_purchases_lists_a_duplicated_charge_once(client, relinked_bank):
    b = relinked_bank
    r = client.get(f"/api/simplefin/top-purchases?start={b.start}&end={b.today}"
                   f"&granularity=all&per_period_limit=20")
    assert r.status_code == 200, r.text
    amounts = [t["amount"] for t in r.json()["periods"][0]["transactions"]]
    assert amounts.count(-930.0) == 1
    assert amounts.count(-210.0) == 6
    assert -999.0 not in amounts          # plain archived account
    assert -40.0 in amounts               # unique to the stale copy: kept


def test_by_category_counts_each_real_charge_once(client, relinked_bank):
    b = relinked_bank
    r = client.get(f"/api/simplefin/by-category?start={b.start}&end={b.today}")
    assert r.status_code == 200, r.text
    totals = {c["category"]: (c["total"], c["count"]) for c in r.json()}
    assert totals["auto"] == (210.0 * 6, 6)
    assert totals["home_services"] == (930.0, 1)
    assert totals["shopping"] == (40.0, 1)


def test_yoy_by_category_uses_the_same_population(client, relinked_bank):
    b = relinked_bank
    r = client.get(f"/api/cashflow/yoy?start={b.start}&end={b.today}&granularity=category")
    assert r.status_code == 200, r.text
    rows = {row["key"]: row for row in r.json()["rows"]}
    assert rows["auto"]["current_amount"] == 210.0 * 6
    assert rows["shopping"]["current_amount"] == 40.0


def test_subscription_cadence_not_broken_by_duplicate_copy(client, relinked_bank):
    r = client.get("/api/simplefin/subscriptions?include_inactive=true")
    assert r.status_code == 200, r.text
    loan = [s for s in r.json()["subscriptions"] if s["label"] == "Acme Auto Finance"]
    assert len(loan) == 1
    assert loan[0]["count"] == 6
    assert loan[0]["status"] == "active"
    posted = [c["posted"] for c in loan[0]["recent_charges"]]
    assert len(posted) == len(set(posted))


def test_upcoming_bills_counts_each_observation_once(client, relinked_bank):
    r = client.get("/api/upcoming-bills?days=60")
    assert r.status_code == 200, r.text
    loan = [b for b in r.json()["bills"] if "ACME AUTO" in b["merchant_label"].upper()]
    assert loan and loan[0]["count_of_observations"] == 6


# ------------------------------------------------------ unit: dedupe rules
def _row(id_, account_id, day, amount, desc, pair=None):
    return SimpleNamespace(
        id=id_, account_id=account_id, amount=amount, description=desc,
        posted=datetime(2026, 1, day, 12, tzinfo=timezone.utc),
        transfer_pair_id=pair,
    )


def _group(keep, *others):
    return {"suggested_keep": keep, "suggested_archive": list(others)}


def test_dedupe_matches_by_count_not_by_set():
    """Two identical coffees on the canonical copy, one on the other copy:
    both real coffees count; the copy's single duplicate is dropped. A third
    identical one only the other copy saw still counts."""
    accounts = [SimpleNamespace(id=1, archived=False), SimpleNamespace(id=2, archived=True)]
    rows = [
        _row(1, 1, 5, -4.5, "COFFEE"), _row(2, 1, 5, -4.5, "COFFEE"),
        _row(3, 2, 5, -4.5, "COFFEE"),
        _row(4, 2, 6, -4.5, "COFFEE"), _row(5, 2, 6, -4.5, "COFFEE"),
        _row(6, 1, 6, -4.5, "COFFEE"),
    ]
    kept = {r.id for r in dedupe_simplefin_rows(rows, accounts, [_group(1, 2)])}
    assert kept == {1, 2, 6, 5}


def test_dedupe_drops_group_whose_every_copy_is_archived():
    accounts = [SimpleNamespace(id=1, archived=True), SimpleNamespace(id=2, archived=True),
                SimpleNamespace(id=3, archived=False)]
    rows = [_row(1, 1, 5, -10, "X"), _row(2, 2, 5, -10, "X"), _row(3, 3, 5, -10, "X")]
    kept = {r.id for r in dedupe_simplefin_rows(rows, accounts, [_group(1, 2)])}
    assert kept == {3}


def test_dedupe_keeps_the_paired_leg_and_drops_its_unpaired_twin():
    """Pairing picked the older copy's leg. That leg is the transfer, so the
    kept copy's identical row is the duplicate — otherwise, once callers
    drop paired rows, the transfer would show up as a purchase. Same rule as
    the ledger (`cashclass.duplicate_copy_rows`)."""
    accounts = [SimpleNamespace(id=1, archived=True), SimpleNamespace(id=2, archived=False)]
    rows = [_row(1, 1, 5, -500.0, "XFER TO SAV"),
            _row(2, 2, 5, -500.0, "XFER TO SAV", pair="P-1")]
    kept = dedupe_simplefin_rows(rows, accounts, [_group(1, 2)])
    assert [r.id for r in kept] == [2]
    assert [r for r in kept if r.transfer_pair_id is None] == []
