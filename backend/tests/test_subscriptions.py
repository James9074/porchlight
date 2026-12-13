"""Subscription detection tests."""
from datetime import date, datetime, time, timezone, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.engine.subscriptions import (
    detect_subscriptions, _canonical_merchant_key, _classify_cadence,
    _amount_clusters,
)
from backend.app.util.time import today_local


def _recent_monthly_start(count: int) -> date:
    """First-of-month start so that `count` monthly charges (placed on the
    5th by `_monthly_charges`) end on the most recent 5th on-or-before today.

    Endpoint-driven tests run detection against the live `today_local()`, so
    absolute start dates rot: once the series ages past the detector's active
    window (~1.5 cycles) the subscription is classified cancelled and dropped.
    Anchoring to today keeps the series detectable whenever the suite runs."""
    t = today_local()
    idx = t.year * 12 + (t.month - 1)
    if t.day < 5:
        idx -= 1  # this month's 5th hasn't happened yet — use last month
    start_idx = idx - (count - 1)
    return date(start_idx // 12, start_idx % 12 + 1, 1)


@pytest.fixture(autouse=True)
def _clean(session):
    """Truncate before each test."""
    for row in session.exec(select(SimpleFINSnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINTransactionRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINAccountRow)).all():
        session.delete(row)
    session.commit()
    yield


def _account(session, name="Citi", kind="credit_card"):
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{name}", name=name, kind=kind, balance=0.0,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _tx(session, account, sf_id, posted_date, amount, *,
        description="", payee=None, category=None, transfer_pair_id=None):
    # Noon UTC, matching what SimpleFIN actually emits (12:00:00 /
    # 11:59:59) — deliberately mid-day so converting to the app's
    # Eastern timezone can't shift the calendar date. A midnight-UTC
    # fixture is unrealistic and lands on the previous local day,
    # which silently moved month-boundary rows into the wrong month.
    posted = datetime.combine(posted_date, time(12, 0), tzinfo=timezone.utc)
    t = SimpleFINTransactionRow(
        simplefin_id=sf_id,
        account_id=account.id,
        posted=posted,
        amount=amount,
        description=description,
        payee=payee,
        category=category,
        transfer_pair_id=transfer_pair_id,
    )
    session.add(t)
    session.commit()
    return t


def _monthly_charges(session, account, name_prefix, *,
                     payee, amount, count, description="", start_date=None):
    """Helper: insert N consecutive monthly charges on the 5th of each month."""
    if start_date is None:
        start_date = date(2025, 1, 5)
    for i in range(count):
        y = start_date.year + (start_date.month + i - 1) // 12
        m = (start_date.month + i - 1) % 12 + 1
        _tx(
            session, account, f"{name_prefix}-{i}",
            date(y, m, 5), -amount,
            description=description or payee, payee=payee,
        )


# ---------------- helpers ----------------
def test_canonical_merchant_key_payee():
    class Row:
        payee = "NETFLIX.COM 800-555-0100 CA"
        description = "DIRECT DEBIT NETFLIX.COM"
    assert _canonical_merchant_key(Row()) == "netflix.com"


def test_canonical_merchant_key_description_fallback():
    class Row:
        payee = None
        description = "DIRECT DEBIT Spotify Premium"
    # 'direct'/'debit' are stopwords; 'spotify' + 'premium' should win.
    key = _canonical_merchant_key(Row())
    assert key is not None
    assert "spotify" in key


def test_canonical_merchant_key_returns_none_when_only_stopwords():
    class Row:
        payee = None
        description = "DIRECT DEPOSIT TRANSFER PAYMENT"
    assert _canonical_merchant_key(Row()) is None


def test_classify_cadence_monthly():
    gaps = [30, 31, 29, 30, 31, 30]
    out = _classify_cadence(gaps)
    assert out is not None and out[0] == "monthly"


def test_classify_cadence_skipped_month():
    """Tolerant: one 60-day gap among monthly gaps still detects monthly."""
    gaps = [30, 31, 60, 30, 30]
    out = _classify_cadence(gaps)
    assert out is not None and out[0] == "monthly"


def test_classify_cadence_annual():
    gaps = [365, 366]
    out = _classify_cadence(gaps)
    assert out is not None and out[0] == "annual"


def test_classify_cadence_irregular_returns_none():
    gaps = [10, 50, 5, 200]
    assert _classify_cadence(gaps) is None


def test_amount_clusters_splits_apple_iCloud_vs_AppleTV():
    """Apple bills $2.99 iCloud and $9.99 Apple TV under the same
    merchant key — clustering must split them."""
    amounts = [2.99] * 6 + [9.99] * 6
    clusters = _amount_clusters(amounts)
    assert len(clusters) == 2


def test_amount_clusters_keeps_variable_subscription_together():
    """Utilities like Harbor vary widely month-to-month but stay
    one subscription. Within band_cv, no split."""
    amounts = [105.0, 110.0, 100.0, 115.0, 108.0]
    clusters = _amount_clusters(amounts)
    assert len(clusters) == 1


# ---------------- end-to-end detection ----------------
def test_clean_monthly_subscription_detected(session):
    acct = _account(session)
    _monthly_charges(session, acct, "T-netflix",
                     payee="NETFLIX", amount=15.50, count=12)
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 1, 10))
    assert len(detected) == 1
    sub = detected[0]
    assert sub.cadence == "monthly"
    assert abs(sub.mean_amount - 15.50) < 0.01
    assert sub.confidence_band in ("medium", "high")


def test_skipped_month_still_detected(session):
    """11 charges with one 60-day gap → still detected, possibly with
    lower confidence."""
    acct = _account(session)
    # Skip June (gap from May to July)
    months = [(2025, m) for m in range(1, 13) if m != 6]
    for i, (y, m) in enumerate(months):
        _tx(session, acct, f"T-skip-{i}",
            date(y, m, 5), -15.50,
            description="HBOMAX", payee="HBO MAX")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 1, 10))
    assert len(detected) >= 1
    assert detected[0].cadence == "monthly"


def test_quarterly_detected(session):
    acct = _account(session)
    for i, (y, m) in enumerate([(2025, 1), (2025, 4), (2025, 7), (2025, 10), (2026, 1)]):
        _tx(session, acct, f"T-q-{i}", date(y, m, 5), -50.00,
            payee="QUARTERLYSERVICE")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 1, 10))
    cadences = {s.cadence for s in detected}
    assert "quarterly" in cadences


def test_annual_detected(session):
    """3 cycles of an annual charge (long lookback)."""
    acct = _account(session)
    _tx(session, acct, "T-a-1", date(2024, 6, 1), -100.0, payee="AMAZONPRIME")
    _tx(session, acct, "T-a-2", date(2025, 6, 1), -100.0, payee="AMAZONPRIME")
    _tx(session, acct, "T-a-3", date(2026, 6, 1), -100.0, payee="AMAZONPRIME")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 6, 15))
    assert any(s.cadence == "annual" for s in detected)


def test_annual_detected_at_default_lookback(client, session):
    """The default 400-day window can only ever hold 2 yearly charges, so a
    3-charge minimum made 'annual' unreachable from the Spending page. Two
    same-amount charges a year apart, from a merchant with nothing else,
    must be detected — and clear the default confidence cut."""
    acct = _account(session)
    # Both inside the 400-day window: 20 + 365 days back.
    last = today_local() - timedelta(days=20)
    _tx(session, acct, "T-ann-1", last - timedelta(days=365), -139.0, payee="DOMAINREG")
    _tx(session, acct, "T-ann-2", last, -139.0, payee="DOMAINREG")
    body = client.get("/api/simplefin/subscriptions").json()
    sub = next(s for s in body["subscriptions"] if s["merchant_key"] == "domainreg")
    assert sub["cadence"] == "annual"
    assert sub["status"] == "active"
    assert sub["confidence_band"] == "medium"
    assert sub["total_per_year"] == 139.0


def test_annual_pair_rejects_coincidental_repeats(session):
    """Two purchases a year apart are not a subscription when the amounts
    differ ($40 → $42) or the merchant has other charges."""
    acct = _account(session)
    today = today_local()
    last = today - timedelta(days=30)
    _tx(session, acct, "T-cb-1", last - timedelta(days=359), -40.00, payee="DOGCAMP")
    _tx(session, acct, "T-cb-2", last, -42.00, payee="DOGCAMP")
    for i, (amt, off) in enumerate([(25.0, 365), (25.0, 0), (61.0, 120)]):
        _tx(session, acct, f"T-tgt-{i}", last - timedelta(days=off), -amt, payee="TARGET")
    # Same vending machine on the same trip a year later.
    for i, off in enumerate((365, 0)):
        _tx(session, acct, f"T-vend-{i}", last - timedelta(days=off), -3.0,
            payee="CORNER VENDING SPRINGFIELD IL", category="dining")
    # A yearly eye exam at the same copay is a visit, not a plan.
    for i, off in enumerate((355, 0)):
        _tx(session, acct, f"T-eye-{i}", last - timedelta(days=off), -150.0,
            payee="MAIN STREET EYE CLINIC", category="health")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    assert detect_subscriptions(rows, today=today, include_inactive=True,
                                min_confidence=0.0) == []


def test_random_targets_not_detected(session):
    """Random shopping at the same merchant at random intervals must
    NOT be flagged as a subscription."""
    acct = _account(session)
    irregular_dates = [
        date(2025, 1, 3), date(2025, 1, 28), date(2025, 3, 5),
        date(2025, 4, 16), date(2025, 7, 29),
    ]
    for i, d in enumerate(irregular_dates):
        _tx(session, acct, f"T-target-{i}", d, -50.0 - i,
            payee="TARGET", description="TARGET DEBIT")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 1, 10))
    assert detected == []


def test_two_cycles_only_not_detected(session):
    """Below the 3-cycle minimum — don't detect."""
    acct = _account(session)
    _tx(session, acct, "T-1", date(2025, 11, 5), -25.0, payee="HMM")
    _tx(session, acct, "T-2", date(2025, 12, 5), -25.0, payee="HMM")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2026, 1, 10))
    assert detected == []


def test_apple_multi_subscription_split(session):
    """Apple bills iCloud and Apple TV under the same payee — should
    detect two separate subscriptions."""
    acct = _account(session)
    for i in range(6):
        d = date(2025, i + 1, 5)
        _tx(session, acct, f"T-icloud-{i}", d, -2.99, payee="APPLE.COM/BILL")
        _tx(session, acct, f"T-tv-{i}", d, -9.99, payee="APPLE.COM/BILL")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2025, 7, 1))
    # Two distinct subscriptions detected for the same payee
    apple_subs = [s for s in detected if "apple" in s.label.lower()]
    assert len(apple_subs) == 2
    amounts = sorted(s.mean_amount for s in apple_subs)
    assert abs(amounts[0] - 2.99) < 0.01
    assert abs(amounts[1] - 9.99) < 0.01


def test_transfer_paired_rows_excluded(session):
    """Transfer-paired rows shouldn't appear as subscriptions."""
    acct = _account(session)
    for i in range(6):
        _tx(session, acct, f"T-pay-{i}", date(2025, i + 1, 5), -500.0,
            payee="CITI AUTOPAY", transfer_pair_id="TXFR-foo123")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2025, 7, 1))
    assert detected == []


def test_inflows_excluded(session):
    """Positive amounts (inflows) aren't subscriptions."""
    acct = _account(session, kind="bank")
    for i in range(6):
        _tx(session, acct, f"T-in-{i}", date(2025, i + 1, 1), +5000.0,
            payee="PAYROLL")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2025, 7, 1))
    assert detected == []


def test_excluded_categories_skip(session):
    """Rows already categorized as transfer/cash/income don't count."""
    acct = _account(session)
    for i in range(6):
        _tx(session, acct, f"T-zelle-{i}", date(2025, i + 1, 5), -500.0,
            payee="ZELLE TO PAT", category="transfer")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2025, 7, 1))
    assert detected == []


def test_cancelled_marked_inactive(session):
    """Subscription whose last charge is way in the past gets
    `status='cancelled_or_paused'` and is excluded by default."""
    acct = _account(session)
    # 6 monthly charges, but ending way before today.
    for i in range(6):
        _tx(session, acct, f"T-stale-{i}", date(2024, i + 1, 5), -10.0,
            payee="OLDSERVICE")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    # Default include_inactive=False → empty
    assert detect_subscriptions(rows, today=date(2026, 1, 10)) == []
    # With include_inactive=True → returned with status='cancelled_or_paused'
    incl = detect_subscriptions(rows, today=date(2026, 1, 10), include_inactive=True)
    assert any(s.status == "cancelled_or_paused" for s in incl)


def test_two_unrelated_merchants_same_amount_separate(session):
    """Two different merchants charging the same amount must remain
    separate subscriptions."""
    acct = _account(session)
    for i in range(6):
        _tx(session, acct, f"T-a-{i}", date(2025, i + 1, 5), -25.0,
            payee="MERCHANT-ALPHA")
        _tx(session, acct, f"T-b-{i}", date(2025, i + 1, 7), -25.0,
            payee="MERCHANT-BETA")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    detected = detect_subscriptions(rows, today=date(2025, 7, 1))
    assert len(detected) == 2
    keys = {s.merchant_key for s in detected}
    assert "merchant-alpha" in keys
    assert "merchant-beta" in keys


# ---------------- API endpoint ----------------
def test_subscriptions_endpoint_basic(client, session):
    acct = _account(session)
    _monthly_charges(session, acct, "T-spotify",
                     payee="SPOTIFY", amount=12.00, count=12,
                     start_date=_recent_monthly_start(12))
    body = client.get("/api/simplefin/subscriptions").json()
    assert body["count"] >= 1
    sub = body["subscriptions"][0]
    assert "spotify" in sub["label"].lower() or "spotify" in sub["merchant_key"].lower()


def test_subscriptions_endpoint_validates_lookback(client):
    r = client.get("/api/simplefin/subscriptions?lookback_days=10")
    assert r.status_code == 422
    r = client.get("/api/simplefin/subscriptions?lookback_days=2000")
    assert r.status_code == 422


# ---------------- subscription notes ----------------
def test_set_and_get_subscription_note(client, session):
    """PUT writes a note; GET returns it joined onto the subscription."""
    acct = _account(session)
    _monthly_charges(session, acct, "T-net",
                     payee="NETFLIX", amount=15.50, count=12,
                     start_date=_recent_monthly_start(12))
    # PUT a note
    r = client.put(
        "/api/simplefin/subscription-notes/netflix",
        json={"note": "Premium 4K plan, shared with family"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["note"] == "Premium 4K plan, shared with family"
    # Round-trip via GET subscriptions
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    netflix = next(s for s in subs if s["merchant_key"] == "netflix")
    assert netflix["note"] == "Premium 4K plan, shared with family"


def test_clear_subscription_note(client, session):
    """Empty-string PUT deletes the row (falls back to empty-string note)."""
    client.put(
        "/api/simplefin/subscription-notes/some_merchant",
        json={"note": "initial"},
    )
    r = client.put(
        "/api/simplefin/subscription-notes/some_merchant",
        json={"note": ""},
    )
    assert r.status_code == 200
    assert r.json()["note"] == ""
    # Confirm the row is gone (not just empty-string).
    from backend.app.db.models import SubscriptionNoteRow
    assert session.get(SubscriptionNoteRow, "some_merchant") is None


def test_note_persists_across_subscription_runs(client, session):
    """Notes are keyed by merchant_key so they survive across
    re-detections — even if the underlying transactions roll over."""
    acct = _account(session)
    _monthly_charges(session, acct, "T-spotify-1",
                     payee="SPOTIFY", amount=12.00, count=12,
                     start_date=_recent_monthly_start(12))
    client.put(
        "/api/simplefin/subscription-notes/spotify",
        json={"note": "Family plan"},
    )
    # Run subscription detection twice — note still attached.
    for _ in range(2):
        body = client.get("/api/simplefin/subscriptions").json()
        spotify = next(s for s in body["subscriptions"]
                       if s["merchant_key"] == "spotify")
        assert spotify["note"] == "Family plan"


def test_note_path_with_dot(client):
    """merchant_key like 'apple.com' must round-trip (FastAPI :path
    converter allows dots and slashes)."""
    r = client.put(
        "/api/simplefin/subscription-notes/apple.com/bill",
        json={"note": "iCloud"},
    )
    assert r.status_code == 200
    assert r.json()["merchant_key"] == "apple.com/bill"


def test_note_too_long_rejected(client):
    r = client.put(
        "/api/simplefin/subscription-notes/foo",
        json={"note": "x" * 600},
    )
    assert r.status_code == 422


# ---------------- parallel plans (same-day charges) ----------------
def _month_shift(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 + n
    return date(idx // 12, idx % 12 + 1, d.day)


def _recent_16th(back: int) -> date:
    """The 16th, `back` months before the most recent 16th <= today-1."""
    t = today_local() - timedelta(days=1)
    anchor = date(t.year, t.month, 16)
    if anchor > t:
        anchor = _month_shift(anchor, -1)
    return _month_shift(anchor, -back)


def test_same_day_parallel_plans_count_at_current_rate(session):
    """One $25 plan for months, then two billed on the same day.
    The zero-day gaps must not break cadence, and the monthly cost is the
    current 2 x $25, not the cluster mean."""
    acct = _account(session)
    n = 0
    for back in range(11, -1, -1):
        for _ in range(2 if back < 2 else 1):
            _tx(session, acct, f"T-sxm-{n}", _recent_16th(back), -25.00, payee="SIRIUSXM")
            n += 1
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    subs = detect_subscriptions(rows, today=today_local())
    assert len(subs) == 1
    s = subs[0]
    assert s.cadence == "monthly"
    assert s.charges_per_cycle == 2
    assert s.count == 14
    assert abs(s.monthly_equivalent - 50.00) < 0.01


def test_pairs_only_history_is_detected(session):
    """When every cycle is a same-day pair, the gaps were [0, 30, 0, 30 …]
    and the series was missed entirely."""
    acct = _account(session)
    for back in range(4):
        for k in range(2):
            _tx(session, acct, f"T-pair-{back}-{k}", _recent_16th(back), -9.99, payee="TWOLINES")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    subs = detect_subscriptions(rows, today=today_local())
    assert len(subs) == 1
    assert subs[0].cadence == "monthly"
    assert abs(subs[0].monthly_equivalent - 19.98) < 0.01


def test_single_doubled_date_does_not_double_the_subscription(session):
    """One re-ingested duplicate on the latest date is an artifact, not a
    new plan: charges-per-cycle needs the last two dates to agree."""
    acct = _account(session)
    for back in range(6):
        _tx(session, acct, f"T-hulu-{back}", _recent_16th(back), -18.99, payee="HULU")
    _tx(session, acct, "T-hulu-dup", _recent_16th(0), -18.99, payee="HULU")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    subs = detect_subscriptions(rows, today=today_local())
    assert len(subs) == 1
    assert subs[0].charges_per_cycle == 1
    assert abs(subs[0].monthly_equivalent - 18.99) < 0.01


# ---------------- notes survive a drifting amount suffix ----------------
@pytest.fixture
def _no_notes(session):
    from backend.app.db.models import SubscriptionNoteRow
    for n in session.exec(select(SubscriptionNoteRow)).all():
        session.delete(n)
    session.commit()
    yield


def _apple_two_plans(session, acct, months=11, tag="a"):
    for back in range(months - 1, -1, -1):
        d = _recent_16th(back)
        _tx(session, acct, f"T-ac-{tag}-{back}", d, -5.45, payee="APPLE.COM/BILL")
        _tx(session, acct, f"T-ic-{tag}-{back}", d - timedelta(days=5), -2.15,
            payee="APPLE.COM/BILL")


def test_note_survives_price_change_in_multi_cluster_merchant(client, session, _no_notes):
    acct = _account(session)
    _apple_two_plans(session, acct)
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    keys = sorted(s["merchant_key"] for s in subs)
    assert keys == ["apple.com/bill::2.15", "apple.com/bill::5.45"]
    client.put("/api/simplefin/subscription-notes/apple.com/bill::5.45",
               json={"note": "Plan A"})
    client.put("/api/simplefin/subscription-notes/apple.com/bill::2.15",
               json={"note": "Plan B"})

    # Plan A goes up to $5.85 — the cluster mean (and key) moves.
    _tx(session, acct, "T-ac-new", today_local(), -5.85, payee="APPLE.COM/BILL")
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    by_key = {s["merchant_key"]: s for s in subs}
    care = next(s for k, s in by_key.items() if k != "apple.com/bill::2.15")
    assert care["merchant_key"] != "apple.com/bill::5.45"
    assert care["note"] == "Plan A"
    assert care["note_key"] == "apple.com/bill::5.45"
    assert by_key["apple.com/bill::2.15"]["note"] == "Plan B"

    # Saving under the new key moves the note; the old row is gone.
    from backend.app.db.models import SubscriptionNoteRow
    r = client.put(f"/api/simplefin/subscription-notes/{care['merchant_key']}",
                   json={"note": "Plan A (new price)", "replaces": care["note_key"]})
    assert r.status_code == 200
    session.expire_all()
    assert session.get(SubscriptionNoteRow, "apple.com/bill::5.45") is None
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    care = next(s for s in subs if s["merchant_key"] == care["merchant_key"])
    assert care["note"] == "Plan A (new price)"
    assert care["note_key"] == care["merchant_key"]


def test_cleared_fallback_note_stays_cleared(client, session, _no_notes):
    acct = _account(session)
    _apple_two_plans(session, acct, tag="b")
    client.put("/api/simplefin/subscription-notes/apple.com/bill::5.4",
               json={"note": "old key"})
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    care = next(s for s in subs if s["merchant_key"] == "apple.com/bill::5.45")
    assert care["note"] == "old key"
    client.put("/api/simplefin/subscription-notes/apple.com/bill::5.45",
               json={"note": "", "replaces": care["note_key"]})
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    care = next(s for s in subs if s["merchant_key"] == "apple.com/bill::5.45")
    assert care["note"] == ""


def test_note_not_borrowed_across_clusters(client, session, _no_notes):
    """A note far outside a cluster's amount band never attaches to it."""
    acct = _account(session)
    _apple_two_plans(session, acct, tag="c")
    client.put("/api/simplefin/subscription-notes/apple.com/bill::29.99",
               json={"note": "Old bundle (cancelled)"})
    subs = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    assert all(s["note"] == "" for s in subs)


def test_cancelled_plans_note_does_not_move_with_the_view(client, session, _no_notes):
    """Hiding cancelled plans must not hand their notes to an active
    sibling — editing it there would `replaces`-delete the original."""
    acct = _account(session)
    for back in range(11, 5, -1):
        _tx(session, acct, f"T-acme-old-{back}", _recent_16th(back), -100.0, payee="ACME CLOUD")
    for back in range(4, -1, -1):
        _tx(session, acct, f"T-acme-new-{back}", _recent_16th(back), -110.5, payee="ACME CLOUD")
    client.put("/api/simplefin/subscription-notes/acme cloud::100.0",
               json={"note": "OLD plan"})
    shown = client.get("/api/simplefin/subscriptions").json()["subscriptions"]
    assert [(s["merchant_key"], s["note"], s["note_key"]) for s in shown] == [
        ("acme cloud::110.5", "", None)]
    every = client.get("/api/simplefin/subscriptions?include_inactive=true").json()
    notes = {s["merchant_key"]: s["note"] for s in every["subscriptions"]}
    assert notes == {"acme cloud::110.5": "", "acme cloud::100.0": "OLD plan"}


def test_paypal_debits_key_on_the_merchant_behind_paypal(session):
    """The payee of a bank's PayPal debit is just 'PayPal', which would put
    every PayPal merchant in one irregular series. And one merchant can come
    both as PUZZLE.BOX and as PUZZLE BOX."""
    acct = _account(session, name="BofA", kind="checking")
    for back in range(5, -1, -1):
        ident = "PUZZLE.BOX" if back > 2 else "PUZZLE BOX"
        _tx(session, acct, f"T-bn-{back}", _recent_16th(back), -8.00, payee="PayPal",
            description=f"PAYPAL DES:PURCHASE ID:{ident} INDN:PAT DOE",
            category="entertainment")
        _tx(session, acct, f"T-gp-{back}", _recent_16th(back) - timedelta(days=9 + back % 2 * 6),
            -11.0, payee="PayPal", category="subscriptions",
            description="PAYPAL DES:PURCHASE ID:NEWSREADER APP INDN:PAT DOE")
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    subs = {s.merchant_key: s for s in detect_subscriptions(rows, today=today_local())}
    assert subs["puzzle box"].count == 6
    assert subs["puzzle box"].status == "active"
    # Labelled by the merchant too, not 'Paypal' for every PayPal plan.
    assert subs["puzzle box"].label == "Puzzle Box"
    assert "paypal" not in subs
