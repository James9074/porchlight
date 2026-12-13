"""Tests for /api/upcoming-bills + recurrence detection."""
from datetime import date, datetime, time, timezone, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.engine.recurrence import (
    detect_upcoming_bills, _modal_day_of_month, _predict_next_date,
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
           payee=None, description="", pending=False):
    # Noon UTC, matching what SimpleFIN actually emits (12:00:00 /
    # 11:59:59) — deliberately mid-day so converting to the app's
    # Eastern timezone can't shift the calendar date. A midnight-UTC
    # fixture is unrealistic and lands on the previous local day,
    # which silently moved month-boundary rows into the wrong month.
    posted = datetime.combine(posted_date, time(12, 0), tzinfo=timezone.utc)
    t = SimpleFINTransactionRow(
        simplefin_id=sf_id, account_id=account.id, posted=posted,
        amount=amount, description=description, payee=payee,
        pending=pending,
    )
    session.add(t)
    session.commit()
    return t


# ---------------- helpers ----------------
def test_modal_day_of_month_picks_dominant_day():
    obs = [date(2025, 1, 5), date(2025, 2, 5), date(2025, 3, 5),
           date(2025, 4, 5), date(2025, 5, 5)]
    assert _modal_day_of_month(obs) == 5


def test_modal_day_of_month_recency_weight():
    """Recent half weighted 2× — recent shift to the 8th wins."""
    obs = [
        date(2025, 1, 5), date(2025, 2, 5),  # older
        date(2025, 3, 8), date(2025, 4, 8),  # recent
    ]
    assert _modal_day_of_month(obs) == 8


def test_predict_next_date_advances_after_already_paid():
    """Mortgage paid on the 9th of current month → predict 9th of next."""
    today = date(2026, 4, 12)
    obs = [
        date(2026, 1, 9), date(2026, 2, 9), date(2026, 3, 9), date(2026, 4, 9),
    ]
    pred = _predict_next_date(obs, "monthly", today)
    assert pred == date(2026, 5, 9)


def test_predict_next_date_handles_stale_sync():
    """When last_obs is months behind today (stale sync), prediction
    must walk forward past today, not silently return None."""
    today = date(2026, 4, 28)
    obs = [date(2025, 11, 12), date(2025, 12, 12), date(2026, 1, 12),
           date(2026, 2, 12)]  # last_obs = Feb 12 — over 2 months ago
    pred = _predict_next_date(obs, "monthly", today)
    # Mar 12 and Apr 12 are long past (beyond the late-posting grace) —
    # the caller would drop them, so walk on to the next live cycle.
    assert pred == date(2026, 5, 12)


def test_predict_next_date_early_payment_not_due_again():
    """Autopay landed on the 18th against a usual 21st — this month is
    paid, so the next bill is the 21st of NEXT month, not 3 days out."""
    today = date(2026, 11, 20)
    obs = [date(2026, 7, 21), date(2026, 8, 21), date(2026, 9, 21),
           date(2026, 10, 21), date(2026, 11, 18)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 12, 21)


def test_predict_next_date_early_payment_across_month_boundary():
    """Usual 2nd, paid early on Oct 31 — Nov 2 is already covered."""
    today = date(2026, 11, 3)
    obs = [date(2026, 7, 2), date(2026, 8, 2), date(2026, 9, 2),
           date(2026, 10, 31)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 12, 2)


def test_predict_next_date_late_payment_keeps_this_month():
    """Usual 28th, last month's slipped to Nov 2 — Nov 28 is still due."""
    today = date(2026, 11, 5)
    obs = [date(2026, 7, 28), date(2026, 8, 28), date(2026, 9, 28),
           date(2026, 11, 2)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 11, 28)


def test_predict_next_date_late_payment_past_half_month_keeps_next_month():
    """Usual 8th, October's paid 18 days late on Oct 26 — that's
    October's payment, so Nov 8 is still due (not skipped to Dec 8)."""
    today = date(2026, 10, 28)
    obs = [date(2026, 6, 8), date(2026, 7, 8), date(2026, 8, 8),
           date(2026, 9, 8), date(2026, 10, 26)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 11, 8)


def test_predict_next_date_early_payment_after_skipped_month():
    """Usual 21st, October skipped, paid Nov 18 — 3 days early for
    November, not 28 days late for October: next is Dec 21."""
    today = date(2026, 11, 20)
    obs = [date(2026, 7, 21), date(2026, 8, 21), date(2026, 9, 21),
           date(2026, 11, 18)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 12, 21)


def test_predict_next_date_unposted_within_grace_stays():
    """Due on the 17th, not posted by the 19th (posting lag) — the 17th
    is still the prediction, not silently skipped."""
    today = date(2026, 11, 19)
    obs = [date(2026, 7, 17), date(2026, 8, 17), date(2026, 9, 17),
           date(2026, 10, 19)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 11, 17)


def test_predict_next_date_unposted_past_grace_rolls_forward():
    """Due on the 17th, still nothing on the 26th — roll to next month."""
    today = date(2026, 11, 26)
    obs = [date(2026, 7, 17), date(2026, 8, 17), date(2026, 9, 17),
           date(2026, 10, 19)]
    assert _predict_next_date(obs, "monthly", today) == date(2026, 12, 17)


def test_predict_next_date_quarterly():
    today = date(2026, 4, 1)
    obs = [date(2025, 1, 15), date(2025, 4, 15), date(2025, 7, 15), date(2025, 10, 15)]
    pred = _predict_next_date(obs, "quarterly", today)
    # Should advance from last (2025-10-15) by ~91 days.
    assert pred is not None
    assert pred >= today


# ---------------- end-to-end detection ----------------
def test_mortgage_predicted_one_month_out(session):
    broker = _account(session)
    today = date(2026, 4, 28)  # close to month end
    # Mortgage paid 9th of each month for the past 6 months
    for m in range(11, 17):  # Nov 2025 - Apr 2026
        y, mm = (2025, m) if m <= 12 else (2026, m - 12)
        _activity(
            session, broker, f"act-mort-{y}-{mm}",
            date(y, mm, 9), -2450.00,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT (Cash)",
        )
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    # Should predict the May 9th mortgage
    assert any(
        b.predicted_date == date(2026, 5, 9)
        and abs(b.predicted_amount - 2450.00) < 0.01
        for b in bills
    )


def test_already_paid_this_month_predicts_next_month(session):
    """Mortgage paid on the 9th of current month — predict NEXT month,
    not the 39th of this month."""
    today = date(2026, 4, 10)
    broker = _account(session)
    # 5 months including this one already paid
    for m in [12, 13, 14, 15, 16]:  # Dec 2025 - April 2026
        y, mm = (2025, 12) if m == 12 else (2026, m - 12)
        _activity(
            session, broker, f"act-mort-{y}-{mm}",
            date(y, mm, 9), -1150.0,
            "DIRECT DEBIT LAKESIDE MORTGAGE PMT (Cash)",
        )
    bills = detect_upcoming_bills(session, today=today, days_ahead=60)
    mortgage_bills = [b for b in bills if "mortgage" in b.merchant_label.lower()]
    assert len(mortgage_bills) >= 1
    assert mortgage_bills[0].predicted_date == date(2026, 5, 9)


def test_simplefin_utility_bill_detected(session):
    """SimpleFIN bank-side utility (Harbor Natural Gas) on the 19th."""
    today = date(2026, 4, 28)
    bank = _sf_account(session, "BoA", kind="bank")
    for m in [11, 12, 13, 14, 15, 16]:
        y, mm = (2025, m) if m <= 12 else (2026, m - 12)
        _sf_tx(
            session, bank, f"sf-gas-{y}-{mm}",
            date(y, mm, 19), -85.00,
            payee="HARBOR NATURAL", description="Harbor Natural Gas Bill Pay",
        )
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    sf_bills = [b for b in bills if b.source == "simplefin_bank"]
    assert any(b.predicted_date == date(2026, 5, 19) for b in sf_bills)


def test_variable_amount_marked(session):
    """Utility with varying monthly amounts — marked amount_varies=True."""
    today = date(2026, 4, 28)
    bank = _sf_account(session, "BoA", kind="bank")
    amounts = [200.0, 250.0, 180.0, 400.0, 300.0, 220.0]
    for i, amt in enumerate(amounts):
        m = 11 + i
        y, mm = (2025, m) if m <= 12 else (2026, m - 12)
        _sf_tx(session, bank, f"sf-elec-{i}", date(y, mm, 5), -amt,
               payee="HARBOR ELECTRIC")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    power = [b for b in bills if "harbor electric" in b.merchant_label.lower()]
    assert len(power) == 1
    assert power[0].amount_varies is True
    assert power[0].amount_min == 180.0
    assert power[0].amount_max == 400.0


def test_irregular_charges_not_predicted(session):
    """One-off shopping charges shouldn't generate a forecast."""
    today = date(2026, 4, 28)
    bank = _sf_account(session, "BoA", kind="bank")
    _sf_tx(session, bank, "sf-1", date(2025, 11, 12), -48.0, payee="TARGET")
    _sf_tx(session, bank, "sf-2", date(2026, 1, 20), -96.0, payee="TARGET")
    _sf_tx(session, bank, "sf-3", date(2026, 3, 10), -71.0, payee="TARGET")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    targets = [b for b in bills if "target" in b.merchant_label.lower()]
    assert len(targets) == 0


def test_transfer_paired_excluded(session):
    """Wash-paired or transfer-paired Fidelity rows shouldn't appear."""
    today = date(2026, 4, 28)
    broker = _account(session)
    for m in [11, 12, 13, 14, 15, 16]:
        y, mm = (2025, m) if m <= 12 else (2026, m - 12)
        _activity(
            session, broker, f"act-{y}-{mm}",
            date(y, mm, 14), -640.0,
            "DIRECT DEBIT CITI CARD PAYMENT",
        )
    # Mark them all as paired.
    for r in session.exec(select(ActivityRow)).all():
        r.transfer_pair_id = "TXFR-fake"
        session.add(r)
    session.commit()
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    citi = [b for b in bills if "citi" in b.merchant_label.lower()]
    assert citi == []


def test_pending_simplefin_excluded(session):
    """Pending SimpleFIN rows shouldn't be used for prediction —
    AND a valid prediction should still be produced from the posted rows."""
    today = date(2026, 4, 28)
    bank = _sf_account(session, "BoA", kind="bank")
    # 4 posted monthly cycles ending April 5 — so a May 5 prediction
    # falls inside the 30-day horizon.
    for m in [1, 2, 3, 4]:
        _sf_tx(session, bank, f"sf-2026-{m}", date(2026, m, 5), -100.0,
               payee="GYM", pending=False)
    # A pending row that mirrors the April post — must NOT be used.
    _sf_tx(session, bank, "sf-pending", date(2026, 4, 5), -100.0,
           payee="GYM", pending=True)
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    gym = [b for b in bills if "gym" in b.merchant_label.lower()]
    # Exactly one prediction (no double-count) AND it's a valid May date.
    assert len(gym) == 1
    assert gym[0].predicted_date == date(2026, 5, 5)
    assert gym[0].count_of_observations == 4  # not 5 (pending excluded)


def test_only_within_horizon(session):
    """Only bills predicted within `days_ahead` are returned."""
    today = date(2026, 4, 28)
    broker = _account(session)
    # Quarterly tax payment paid 6 months ago, predict 3 months from
    # last — should land OUTSIDE 30-day horizon.
    for m in [9, 12, 15]:  # Sep, Dec, Mar
        y, mm = (2025, m) if m <= 12 else (2026, m - 12)
        _activity(
            session, broker, f"act-tax-{y}-{mm}",
            date(y, mm, 15), -3000.0,
            "DIRECT DEBIT IRS USATAXPYMT",
        )
    bills_30 = detect_upcoming_bills(session, today=today, days_ahead=30)
    bills_120 = detect_upcoming_bills(session, today=today, days_ahead=120)
    tax_30 = [b for b in bills_30 if "irs" in b.merchant_label.lower()]
    tax_120 = [b for b in bills_120 if "irs" in b.merchant_label.lower()]
    assert tax_30 == []   # outside 30-day window
    assert len(tax_120) == 1  # inside 120-day window


def test_monthly_bill_late_to_post_stays_listed_and_next_month_shown(session):
    """Due on the 17th, November's charge not
    posted by the 19th. It stays listed as overdue AND December's
    charge, inside the window, is forecast too — the bill doesn't
    vanish from the list exactly when it's due."""
    today = date(2026, 11, 19)
    broker = _account(session)
    for m in [6, 7, 8, 9, 10]:
        _activity(session, broker, f"act-card-{m}", date(2026, m, 17), -480.0,
                  "DIRECT DEBIT DISCOVER CARD PMT (Cash)")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    card = [b for b in bills if "discover" in b.merchant_label.lower()]
    assert [(b.predicted_date, b.overdue) for b in card] == [
        (date(2026, 11, 17), True), (date(2026, 12, 17), False),
    ]


def test_early_payment_no_phantom_bill(session):
    """Gas paid on the 18th against a usual 21st — no second bill
    3 days later; the next one is Dec 21."""
    today = date(2026, 11, 20)
    bank = _sf_account(session, "BoA", kind="bank")
    for m in [7, 8, 9, 10]:
        _sf_tx(session, bank, f"sf-gas-{m}", date(2026, m, 21), -64.00,
               payee="HARBOR NATURAL")
    _sf_tx(session, bank, "sf-gas-11", date(2026, 11, 18), -58.00,
           payee="HARBOR NATURAL")
    bills = detect_upcoming_bills(session, today=today, days_ahead=45)
    gas = [b for b in bills if "harbor" in b.merchant_label.lower()]
    assert [b.predicted_date for b in gas] == [date(2026, 12, 21)]


def test_stale_weekly_pair_not_predicted(session):
    """Two gas fills a week apart, 11 months ago, aren't a weekly bill."""
    today = date(2026, 11, 12)
    card = _sf_account(session, "Citi")
    _sf_tx(session, card, "sf-fuel-1", date(2025, 12, 9), -38.00, payee="FUEL DEPOT")
    _sf_tx(session, card, "sf-fuel-2", date(2025, 12, 16), -38.00, payee="FUEL DEPOT")
    bills = detect_upcoming_bills(session, today=today, days_ahead=45, lookback_days=400)
    assert [b for b in bills if "fuel depot" in b.merchant_label.lower()] == []


def test_two_observation_quarterly_not_predicted(session):
    """Two recent purchases ~91 days apart are a coincidence, not a
    quarterly bill — weekly/quarterly need 3+ observations."""
    today = date(2026, 11, 12)
    card = _sf_account(session, "Citi")
    _sf_tx(session, card, "sf-shop-1", date(2026, 7, 8), -140.00, payee="LANTERN SHOP")
    _sf_tx(session, card, "sf-shop-2", date(2026, 10, 7), -140.00, payee="LANTERN SHOP")
    bills = detect_upcoming_bills(session, today=today, days_ahead=45)
    assert [b for b in bills if "lantern" in b.merchant_label.lower()] == []


def test_quarterly_that_missed_two_quarters_not_predicted(session):
    today = date(2026, 11, 12)
    card = _sf_account(session, "Citi")
    for i, d in enumerate([date(2025, 9, 10), date(2025, 12, 10), date(2026, 3, 11)]):
        _sf_tx(session, card, f"sf-tea-{i}", d, -64.00, payee="TEAPOT STORE")
    bills = detect_upcoming_bills(session, today=today, days_ahead=45, lookback_days=400)
    assert [b for b in bills if "teapot" in b.merchant_label.lower()] == []


def test_weekly_bill_counted_every_occurrence(session):
    """A live weekly $30 window cleaner lands 4-5 times in 30 days; each
    occurrence is a row (and counts toward the total). A last charge 11
    days ago (a missed/lagging week) still keeps the pattern alive."""
    today = date(2026, 11, 15)
    card = _sf_account(session, "Citi")
    last = date(2026, 11, 4)
    for i in range(8):
        _sf_tx(session, card, f"sf-win-{i}", last - timedelta(days=7 * i), -30.0,
               payee="WINDOW WASHERS CO")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    win = [b.predicted_date for b in bills if "window washers" in b.merchant_label.lower()]
    # Nov 11 hasn't posted and is past the 3-day weekly grace → from Nov 18.
    assert win == [date(2026, 11, 18), date(2026, 11, 25),
                    date(2026, 12, 2), date(2026, 12, 9)]


def test_monthly_bill_repeats_across_long_window(session):
    today = date(2026, 4, 12)
    broker = _account(session)
    for m in [12, 1, 2, 3, 4]:
        y = 2025 if m == 12 else 2026
        _activity(session, broker, f"act-mort-{y}-{m}", date(y, m, 9), -1150.0,
                  "DIRECT DEBIT LAKESIDE MORTGAGE PMT (Cash)")
    bills = detect_upcoming_bills(session, today=today, days_ahead=90)
    mort = [b.predicted_date for b in bills if "mortgage" in b.merchant_label.lower()]
    assert mort == [date(2026, 5, 9), date(2026, 6, 9), date(2026, 7, 9)]


def test_concurrent_plans_same_merchant_each_predicted(session):
    """One merchant's $3 on the 6th + $12 on the 22nd interleave into gaps
    no cadence fits as one series; each plan is still a bill. A
    variable utility on its own stays ONE bill."""
    today = date(2026, 11, 1)
    card = _sf_account(session, "Citi")
    bank = _sf_account(session, "BoA", kind="bank")
    for m in range(5, 11):
        _sf_tx(session, card, f"sf-box-a-{m}", date(2026, m, 6), -3.00, payee="STREAMBOX")
        _sf_tx(session, card, f"sf-box-b-{m}", date(2026, m, 22), -12.00, payee="STREAMBOX")
    for i, amt in enumerate([95.0, 190.0, 110.0, 170.0, 130.0, 185.0]):
        _sf_tx(session, bank, f"sf-util-{i}", date(2026, 5 + i, 11), -amt, payee="LAKE ELECTRIC")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    box = sorted((b.predicted_date, b.predicted_amount) for b in bills
                   if "streambox" in b.merchant_label.lower())
    assert box == [(date(2026, 11, 6), 3.00), (date(2026, 11, 22), 12.00)]
    util = [b for b in bills if "lake electric" in b.merchant_label.lower()]
    assert len(util) == 1 and util[0].amount_varies is True


def test_same_day_duplicate_plans_summed(session):
    """Two identical $18 plans billed the same day each month are one
    $36 bill, not a 0-day-gap series that never classifies."""
    today = date(2026, 11, 1)
    card = _sf_account(session, "Citi")
    for m in range(5, 11):
        for j in range(2):
            _sf_tx(session, card, f"sf-radio-{m}-{j}", date(2026, m, 24), -18.00, payee="RADIOCO")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    radio = [b for b in bills if "radioco" in b.merchant_label.lower()]
    assert [(b.predicted_date, b.predicted_amount) for b in radio] == [
        (date(2026, 11, 24), 36.00),
    ]


def test_added_second_plan_priced_at_current_plan_count(session):
    """One $18 plan for most of the year (plus a $4 plan), a second
    identical plan since September. The next bill is the two-plan $36 billed
    lately, not the year's $18 median."""
    today = date(2026, 11, 1)
    card = _sf_account(session, "Citi")
    for m in range(1, 11):
        _sf_tx(session, card, f"sf-radio-a-{m}", date(2026, m, 24), -18.00, payee="RADIOCO")
        _sf_tx(session, card, f"sf-radio-c-{m}", date(2026, m, 7), -4.00, payee="RADIOCO")
    for m in (9, 10):
        _sf_tx(session, card, f"sf-radio-b-{m}", date(2026, m, 24), -18.00, payee="RADIOCO")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    radio = sorted((b.predicted_date, b.predicted_amount, b.last_actual_amount)
                 for b in bills if "radioco" in b.merchant_label.lower())
    assert radio == [(date(2026, 11, 7), 4.00, 4.00),
                   (date(2026, 11, 24), 36.00, 36.00)]


def test_mirrored_account_not_double_counted(session):
    """The same checking account linked twice: both copies carry May-Jul,
    then only the (archived) copy that's still syncing carries Aug-Oct.
    Each charge counts once — a $65 bill, not a same-day-summed $130 —
    and the live archived copy's recent charges still count."""
    today = date(2026, 11, 1)
    stale = _sf_account(session, "BofA", kind="bank")
    live = SimpleFINAccountRow(simplefin_id="sf-BofA-relinked", name="BofA",
                               kind="bank", balance=0.0, archived=True)
    session.add(live)
    session.commit()
    session.refresh(live)
    for m in range(5, 11):
        for acct in ((stale, live) if m <= 7 else (live,)):
            _sf_tx(session, acct, f"sf-net-{acct.id}-{m}", date(2026, m, 19), -65.0,
                   payee="LAKE BROADBAND")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    net = [b for b in bills if "lake broadband" in b.merchant_label.lower()]
    assert [(b.predicted_date, b.predicted_amount, b.amount_max, b.amount_varies)
            for b in net] == [(date(2026, 11, 19), 65.0, 65.0, False)]


def test_recurring_plan_amid_one_off_purchases_predicted(session):
    """An $84 monthly membership plus irregular one-off purchases from
    the same merchant: the membership is still forecast."""
    today = date(2026, 11, 1)
    card = _sf_account(session, "Citi")
    for m in range(5, 11):
        _sf_tx(session, card, f"sf-swim-{m}", date(2026, m, 20), -84.0, payee="SWIM SCHOOL")
    for i, (d, amt) in enumerate([(date(2026, 6, 11), -31.0), (date(2026, 7, 2), -210.0),
                                  (date(2026, 8, 27), -16.0), (date(2026, 10, 5), -58.0)]):
        _sf_tx(session, card, f"sf-swim-x{i}", d, amt, payee="SWIM SCHOOL")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    swim = [b for b in bills if "swim" in b.merchant_label.lower()]
    assert [(b.predicted_date, b.predicted_amount) for b in swim] == [
        (date(2026, 11, 20), 84.0),
    ]


# ---------------- API endpoint ----------------
def test_upcoming_bills_endpoint(client, session):
    bank = _sf_account(session, "BoA", kind="bank")
    # Place charges that would predict ~3 days into the future.
    today = date.today()
    for m in range(6):
        # 6 months back from current month, on the 1st
        y = today.year
        mo = today.month - m
        while mo <= 0:
            mo += 12
            y -= 1
        _sf_tx(session, bank, f"sf-test-{m}", date(y, mo, 1), -50.0,
               payee="STREAMSERVICE")
    body = client.get("/api/upcoming-bills?days=45").json()
    # Should predict next charge for the 1st of next month
    assert any("stream" in b["merchant_label"].lower() for b in body["bills"])


def test_upcoming_bills_validates_days(client):
    r = client.get("/api/upcoming-bills?days=0")
    assert r.status_code == 422
    r = client.get("/api/upcoming-bills?days=200")
    assert r.status_code == 422


def test_paypal_debit_keyed_like_subscriptions():
    """Bills and subscriptions must group a PayPal debit under the merchant
    behind it, not under 'paypal'."""
    from types import SimpleNamespace
    from backend.app.engine.recurrence import _merchant_key_for_simplefin
    row = SimpleNamespace(payee="PayPal",
                          description="PAYPAL DES:PURCHASE ID:PUZZLE BOX INDN:PAT DOE")
    assert _merchant_key_for_simplefin(row) == "puzzle box"


def test_price_change_predicts_the_new_price(session):
    """$65 Feb-Jun, then $72 Jul-Oct. The median of all nine charges
    would still predict the old price four months on."""
    today = date(2026, 11, 1)
    bank = _sf_account(session, "BofA", kind="bank")
    for m in range(2, 11):
        _sf_tx(session, bank, f"sf-net-{m}", date(2026, m, 26),
               -65.00 if m <= 6 else -72.0, payee="Lake Broadband")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    net = [b for b in bills if "lake broadband" in b.merchant_label.lower()]
    assert [(b.predicted_date, b.predicted_amount, b.last_actual_amount)
            for b in net] == [(date(2026, 11, 26), 72.0, 72.0)]



def test_new_plan_price_predicted_from_its_first_charge(session):
    """$3 Jan-Jun, $8 Jul-Aug, a $1 proration, then a $30 plan on 10-21. A
    fixed-price plan bills its latest price; any median of recent charges
    would still say $3 or $8."""
    today = date(2026, 11, 1)
    card = _sf_account(session, "Citi")
    for m in range(1, 9):
        _sf_tx(session, card, f"sf-cb-{m}", date(2026, m, 21),
               -3.0 if m <= 6 else -8.0, payee="Cloudbox")
    _sf_tx(session, card, "sf-cb-pr", date(2026, 10, 20), -1.0, payee="Cloudbox")
    _sf_tx(session, card, "sf-cb-10", date(2026, 10, 21), -30.0, payee="Cloudbox")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    assert [(b.predicted_date, b.predicted_amount) for b in bills] == [
        (date(2026, 11, 21), 30.0),
    ]


def test_one_off_purchases_dont_price_the_plan(session):
    """A $6.50 monthly membership, plus two orders on 10-29 that still fit the
    whole series' cadence. Off the plan's day, they're one-offs: the bill
    stays $6.50."""
    today = date(2026, 11, 16)
    card = _sf_account(session, "Citi")
    for m in range(1, 12):
        if m != 8:
            _sf_tx(session, card, f"sf-rd-{m}", date(2026, m, 14), -6.50, payee="Ridely")
    _sf_tx(session, card, "sf-rd-t1", date(2026, 10, 29), -22.0, payee="Ridely")
    _sf_tx(session, card, "sf-rd-t2", date(2026, 10, 29), -47.0, payee="Ridely")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    assert [(b.predicted_date, b.predicted_amount) for b in bills] == [
        (date(2026, 12, 14), 6.50),
    ]


def test_variable_utility_priced_at_the_median(session):
    """No two bills alike, so no price to follow: the median of the series,
    not the last few summer bills."""
    today = date(2026, 11, 26)
    bank = _sf_account(session, "BofA", kind="bank")
    for m, amt in zip(range(2, 12), (210.0, 190.0, 160.0, 140.0, 110.0,
                                     90.0, 60.0, 50.0, 55.0, 70.0)):
        _sf_tx(session, bank, f"sf-gas-{m}", date(2026, m, 23), -amt,
               payee="Harbor Natural Gas")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    assert [(b.predicted_date, b.predicted_amount) for b in bills] == [
        (date(2026, 12, 23), 100.0),
    ]


def test_paypal_bill_labelled_with_the_merchant(session):
    """BofA PayPal debits carry payee 'PayPal'; the bill names the
    merchant behind it, like its key."""
    today = date(2026, 11, 1)
    bank = _sf_account(session, "BofA", kind="bank")
    for m in range(5, 11):
        _sf_tx(session, bank, f"sf-pb-{m}", date(2026, m, 23), -8.00, payee="PayPal",
               description="PAYPAL DES:PURCHASE ID:PUZZLE BOX INDN:PAT DOE")
    bills = detect_upcoming_bills(session, today=today, days_ahead=30)
    assert [(b.merchant_label, b.predicted_date) for b in bills] == [
        ("Puzzle Box", date(2026, 11, 23)),
    ]
