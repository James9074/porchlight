"""PUT /api/ended-bills: a bill marked as over leaves the forecast."""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, EndedBillRow, SimpleFINAccountRow,
    SimpleFINSnapshotRow, SimpleFINTransactionRow,
)
from backend.app.engine.recurrence import detect_upcoming_bills
from backend.app.util.time import today_local

LOAN = "DIRECT DEBIT LAKESIDE HOMELOAN"


@pytest.fixture(autouse=True)
def _clean(session):
    def wipe():
        for model in (EndedBillRow, SimpleFINSnapshotRow, SimpleFINTransactionRow,
                      SimpleFINAccountRow, ActivityRow):
            for row in session.exec(select(model)).all():
                session.delete(row)
        session.commit()
    wipe()
    yield
    wipe()


@pytest.fixture
def brokerage(session):
    a = session.exec(select(AccountRow)).first()
    if a is None:
        a = AccountRow(snaptrade_id="acct-ended", name="Brokerage", total=0.0)
        session.add(a)
        session.commit()
        session.refresh(a)
    return a


@pytest.fixture
def card(session):
    a = SimpleFINAccountRow(simplefin_id="sf-ended", name="Card", kind="credit_card", balance=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _loan(session, account, day, amount=-1650.0):
    session.add(ActivityRow(
        snaptrade_id=f"loan-{day}", account_id=account.id, trade_date=day,
        type="WITHDRAWAL", description=LOAN, amount=amount,
    ))
    session.commit()


def _charge(session, account, day, amount, payee, line=""):
    session.add(SimpleFINTransactionRow(
        simplefin_id=f"{payee}-{day}-{amount}{line}", account_id=account.id, amount=amount,
        posted=datetime.combine(day, time(12), tzinfo=timezone.utc),
        payee=payee, description=payee,
    ))
    session.commit()


def _back(n, every=30, first=20):
    """`n` days, `every` days apart, the last `first` days ago."""
    return [today_local() - timedelta(days=first + every * i) for i in reversed(range(n))]


def _get(client, days=45):
    return client.get(f"/api/upcoming-bills?days={days}").json()


def _ended(client):
    return [e["merchant_label"] for e in _get(client)["ended"]]


def _age(session, days):
    """As if every mark was made that long ago."""
    for e in session.exec(select(EndedBillRow)).all():
        e.ended_on = today_local() - timedelta(days=days)
        session.add(e)
    session.commit()


def _end(client, bill, ended=True):
    keys = ("merchant_key", "source", "charge_min", "charge_max", "merchant_label",
            "predicted_amount", "cadence", "last_actual_date")
    r = client.put("/api/ended-bills", json={**{k: bill[k] for k in keys}, "ended": ended})
    assert r.status_code == 200, r.text


def test_ended_bill_leaves_the_forecast_and_can_be_put_back(client, session, brokerage, card):
    for d in _back(6):
        _loan(session, brokerage, d)
        _charge(session, card, d, -15.0, "Streamly")
    before = _get(client)
    loan = next(b for b in before["bills"] if b["source"] == "fidelity")

    _end(client, loan)
    _end(client, loan)  # sent again after a lost answer
    after = _get(client)
    assert {b["merchant_label"] for b in after["bills"]} == {"Streamly"}
    assert after["total_predicted"] == sum(b["predicted_amount"] for b in after["bills"])
    assert [(e["merchant_label"], e["ended_on"]) for e in after["ended"]] == [
        (loan["merchant_label"], today_local().isoformat())]

    _end(client, after["ended"][0], ended=False)
    assert _get(client) == before


def test_last_payment_does_not_bring_it_back_but_a_new_run_does(session, brokerage):
    def loan(today):
        return [(b.predicted_date, b.predicted_amount)
                for b in detect_upcoming_bills(session, today=today, days_ahead=30)]
    for m in range(1, 7):
        _loan(session, brokerage, date(2026, m, 11))
    assert loan(date(2026, 6, 18)) == [(date(2026, 7, 11), 1650.0)]
    session.add(EndedBillRow(
        id="loan", merchant_key="lakeside_homeloan", source="fidelity", ended_on=date(2026, 6, 18),
        merchant_label=LOAN, predicted_amount=1650.0, cadence="monthly",
        last_actual_date=date(2026, 6, 11),
    ))
    session.commit()
    assert loan(date(2026, 6, 18)) == []
    _loan(session, brokerage, date(2026, 6, 17))  # posted late
    _loan(session, brokerage, date(2026, 7, 11))  # already on its way
    assert loan(date(2026, 7, 13)) == []
    _loan(session, brokerage, date(2026, 8, 11), -900.0)
    _loan(session, brokerage, date(2026, 9, 11), -900.0)
    assert loan(date(2026, 9, 18)) == [(date(2026, 10, 11), 900.0)]


def test_ends_one_plan_of_a_merchant_and_keeps_the_other(client, session, card):
    for d in _back(6, first=20):
        _charge(session, card, d, -3.0, "Streamly")
    for d in _back(6, first=7):
        _charge(session, card, d, -12.0, "Streamly")
    plans = {b["predicted_amount"]: b for b in _get(client, 30)["bills"]}
    assert set(plans) == {3.0, 12.0}
    _end(client, plans[12.0])
    left = _get(client, 30)["bills"]
    assert [b["predicted_amount"] for b in left] == [3.0]
    _end(client, left[0])
    assert _get(client, 30)["bills"] == []


def test_one_offs_do_not_become_a_bill_when_the_plan_ends(client, session, card):
    """Purchases a month apart beside a membership: no bill before, none once
    the membership is over, and none when an old one leaves the lookback."""
    for d in _back(13, first=5):
        _charge(session, card, d, -84.0, "Gymtown")
    for ago, amount in ((395, -20.0), (50, -38.0), (20, -39.0)):
        _charge(session, card, today_local() - timedelta(days=ago), amount, "Gymtown")
    _end(client, dict(
        merchant_key="gymtown", source="simplefin_cc", charge_min=84, charge_max=84,
        merchant_label="Gymtown", predicted_amount=84, cadence="monthly",
        last_actual_date=(today_local() - timedelta(days=5)).isoformat()))
    for later in range(0, 30, 3):
        assert detect_upcoming_bills(
            session, today=today_local() + timedelta(days=later), lookback_days=400) == []


def test_its_subscription_reads_as_stopped(client, session, card):
    def status():
        subs = client.get("/api/simplefin/subscriptions?include_inactive=true").json()
        return {s["label"]: s["status"] for s in subs["subscriptions"]}
    for d in _back(6, first=5):
        _charge(session, card, d, -15.0, "Tunes")
        for line in ("a", "b"):  # two plans at one price
            _charge(session, card, d, -15.0, "Streamly", line)
    _end(client, next(b for b in _get(client)["bills"] if b["merchant_label"] == "Streamly"))
    assert status() == {"Streamly": "cancelled_or_paused", "Tunes": "active"}
    shown = client.get("/api/simplefin/subscriptions").json()
    assert [s["label"] for s in shown["subscriptions"]] == ["Tunes"]
    _age(session, 15)  # so the last charge of both plans came after
    assert status()["Streamly"] == "cancelled_or_paused"
    _age(session, 40)
    assert status()["Streamly"] == "active"


def test_subscription_that_moved_to_a_card_stays(client, session, card):
    """Its old bill on the bank account is over, the subscription is not."""
    bank = SimpleFINAccountRow(simplefin_id="sf-ended-bank", name="Bank", kind="bank", balance=0.0)
    session.add(bank)
    session.commit()
    session.refresh(bank)
    *before, last = _back(7, first=3)
    for d in before:
        _charge(session, bank, d, -15.0, "Streamly")
    _charge(session, card, last, -15.0, "Streamly")
    _end(client, _get(client)["bills"][0])
    assert _get(client)["bills"] == []
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    assert [s["label"] for s in subs] == ["Streamly"]


def test_can_be_put_back_for_as_long_as_it_is_left_out(client, session, card):
    """Marked by mistake, a quarterly bill goes on charging."""
    for d in _back(8, every=91, first=10):
        _charge(session, card, d, -80.0, "Waterco")
    _end(client, _get(client, 120)["bills"][0])
    for days, left_out in ((1, True), (50, True), (150, True), (240, False)):
        _age(session, days)
        back = bool(_get(client, 120)["bills"])
        assert (back, _ended(client)) == (not left_out, ["Waterco"] if left_out else [])


def test_ended_list_forgets_bills_that_would_be_gone_anyway(client, session, card):
    for d in _back(6, first=20):
        _charge(session, card, d, -15.0, "Streamly")
    _end(client, _get(client)["bills"][0])
    assert _ended(client) == ["Streamly"]
    for row in session.exec(select(SimpleFINTransactionRow)).all():
        row.posted -= timedelta(days=60)
        session.add(row)
    session.commit()
    assert _ended(client) == []
