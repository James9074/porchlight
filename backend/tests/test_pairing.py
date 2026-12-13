"""Activity pairing (washes, internal transfers, cross-source CC payments)
+ /api/cashflow/real-spending endpoint."""
from datetime import date, datetime, timezone, timedelta
import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
)
from backend.app.engine.pairing import (
    pair_internal_transfers, pair_cross_source_cc_payments, pair_washes,
    pair_all, _merchant_tokens,
)
from backend.tests.conftest import FakeSimpleFINAPI
from backend.app.engine.simplefin_sync import sync_simplefin


@pytest.fixture(autouse=True)
def _clean(session):
    """Wipe SimpleFIN + activity rows before each test (DB is shared
    across tests). Order matters: children before parents because of
    the FK constraints."""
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


def _account(session, name="Brokerage", snaptrade_id="acct-1") -> AccountRow:
    a = AccountRow(snaptrade_id=snaptrade_id, name=name, total=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _activity(session, account, snaptrade_id, trade_date, amount, description, type_="WITHDRAWAL"):
    r = ActivityRow(
        snaptrade_id=snaptrade_id,
        account_id=account.id,
        trade_date=trade_date,
        type=type_,
        description=description,
        amount=amount,
    )
    session.add(r)
    session.commit()
    return r


# ---------------- merchant token extraction ----------------
def test_merchant_tokens_survive_glued_words():
    """Bank descriptions often concatenate tokens like
    'TRAPEZEREFUND' — the set-intersection approach handles this."""
    out_tokens = _merchant_tokens("BIGTOP TRAPEZE TICKETS (Cash)")
    in_tokens = _merchant_tokens("BIGTOP TRAPEZEREFUND (Cash)")
    assert "bigtop" in out_tokens
    assert "bigtop" in in_tokens
    assert out_tokens & in_tokens  # intersection non-empty


def test_merchant_tokens_strips_banking_stopwords():
    """Pure bank-vocabulary descriptions should yield empty sets so
    they don't accidentally pair with other generic rows."""
    assert _merchant_tokens("Electronic Funds Transfer Paid") == set()


def test_merchant_tokens_empty_description():
    assert _merchant_tokens("") == set()


# ---------------- internal Fidelity transfers ----------------
def test_internal_transfer_pairing(session):
    """Brokerage 'TRANSFERRED TO VS 100-...' should pair with the
    matching 'TRANSFERRED FROM' on a Roth/529 sub-account."""
    broker = _account(session, "Brokerage", "acct-broker")
    roth = _account(session, "ROTH IRA", "acct-roth")
    out = _activity(
        session, broker, "act-out-1",
        date(2026, 3, 10), -3200.0,
        "TRANSFERRED TO VS 100-000000-1 CURRENT CONTRIBUTION (Cash)",
        type_="WITHDRAWAL",
    )
    inn = _activity(
        session, roth, "act-in-1",
        date(2026, 3, 10), 3200.0,
        "TRANSFERRED FROM VS 100-000000-1 CURRENT CONTRIBUTION (Cash)",
        type_="CONTRIBUTION",
    )
    paired = pair_internal_transfers(session)
    assert paired == 1
    session.refresh(out)
    session.refresh(inn)
    assert out.transfer_pair_id is not None
    assert out.transfer_pair_id.startswith("INTXFR-")
    assert out.transfer_pair_id == inn.transfer_pair_id


def test_internal_transfer_pairs_backdoor_roth_conversion_leg(session):
    """The real receiving leg of a backdoor-Roth transfer reads 'ROTH
    CONVERSION VS', not 'TRANSFERRED FROM', four days after the outbound."""
    broker = _account(session, "Brokerage", "acct-broker")
    roth = _account(session, "ROTH IRA", "acct-roth")
    out = _activity(
        session, broker, "act-out-roth",
        date(2026, 2, 28), -3200.0,
        "TRANSFERRED TO VS 100-000000-1 CURRENT CONTRIBUTION (Cash)",
        type_="WITHDRAWAL",
    )
    inn = _activity(
        session, roth, "act-in-roth",
        date(2026, 3, 4), 3200.0,
        "ROTH CONVERSION VS 100-000000-1 CONV. TO ROTH IRA (Cash)",
        type_="CONTRIBUTION",
    )
    assert pair_internal_transfers(session) == 1
    session.refresh(out)
    session.refresh(inn)
    assert out.transfer_pair_id is not None
    assert out.transfer_pair_id == inn.transfer_pair_id


def test_internal_transfer_pairs_intra_account_journals(session):
    """Fidelity moves dollars between cash and margin sub-accounts
    (same `account_id` in our DB) via 'JNL VS A/C TYPES' or
    'AUTO JOURNAL 1 TO 2'. These should pair as internal transfers,
    not be treated as merchant washes."""
    broker = _account(session)
    _activity(session, broker, "out", date(2026, 2, 14), -3500.00,
              "JOURNALED JNL VS A/C TYPES (Cash)")
    _activity(session, broker, "in", date(2026, 2, 14), 3500.00,
              "JOURNALED JNL VS A/C TYPES (Margin)",
              type_="JOURNALED")
    assert pair_internal_transfers(session) == 1


def test_pair_all_classifies_journals_as_internal_not_wash(session):
    """Regression: journal pairs were getting WASH-tagged
    because pair_washes ran for any same-account opposite-sign
    same-amount pair. Now journal-shaped descriptions are excluded
    from the wash candidate set, leaving them to internal_transfers
    which knows how to handle them."""
    broker = _account(session)
    _activity(session, broker, "out", date(2026, 2, 14), -3500.00,
              "JOURNALED JNL VS A/C TYPES (Cash)")
    _activity(session, broker, "in", date(2026, 2, 14), 3500.00,
              "JOURNALED JNL VS A/C TYPES (Margin)",
              type_="JOURNALED")
    r = pair_all(session)
    assert r.washes_paired == 0
    assert r.internal_transfers_paired == 1


# ---------------- cross-source CC payment ----------------
def test_cross_source_cc_payment_pairing(session):
    """A Fidelity 'DIRECT DEBIT CITI CARD PAYMENT' must pair
    with the matching SimpleFIN Citi card inflow."""
    broker = _account(session, "Brokerage", "acct-broker")
    fid_payment = _activity(
        session, broker, "act-citi-pay",
        date(2026, 1, 10), -9000.00,
        "DIRECT DEBIT CITI CARD PAYMENT (Cash)",
        type_="WITHDRAWAL",
    )
    api = FakeSimpleFINAPI({"errors": [], "accounts": [{
        "id": "ACT-cc-1",
        "name": "Citi Visa",
        "currency": "USD",
        "balance": "-12000.00",
        "balance-date": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
        "org": {"name": "Citibank", "domain": "citi.com"},
        "transactions": [{
            "id": "T-citi-autopay",
            "posted": int(datetime(2026, 1, 11, tzinfo=timezone.utc).timestamp()),
            "amount": "9000.00",
            "description": "AUTOPAY THANK YOU",
            "payee": "AUTOPAY",
        }],
    }]})
    sync_simplefin(session, api)
    paired = pair_cross_source_cc_payments(session)
    assert paired == 1
    session.refresh(fid_payment)
    sf_tx = session.exec(
        select(SimpleFINTransactionRow).where(
            SimpleFINTransactionRow.simplefin_id == "T-citi-autopay"
        )
    ).first()
    assert fid_payment.transfer_pair_id is not None
    assert fid_payment.transfer_pair_id.startswith("TXFR-")
    assert fid_payment.transfer_pair_id == sf_tx.transfer_pair_id


def test_cross_source_skips_when_org_mismatch(session):
    """A Citi-payment debit shouldn't pair with a Chase SimpleFIN row."""
    broker = _account(session)
    _activity(session, broker, "act-1", date(2026, 1, 10), -500.0,
              "DIRECT DEBIT CITI CARD PAYMENT")
    api = FakeSimpleFINAPI({"errors": [], "accounts": [{
        "id": "ACT-chase",
        "name": "Chase Sapphire",
        "currency": "USD",
        "balance": "-500.00",
        "balance-date": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
        "org": {"name": "Chase", "domain": "chase.com"},
        "transactions": [{
            "id": "T-chase-pay",
            "posted": int(datetime(2026, 1, 11, tzinfo=timezone.utc).timestamp()),
            "amount": "500.00",
            "description": "AUTOPAY THANK YOU",
        }],
    }]})
    sync_simplefin(session, api)
    paired = pair_cross_source_cc_payments(session)
    assert paired == 0


def test_cross_source_skips_distant_dates(session):
    broker = _account(session)
    _activity(session, broker, "act-1", date(2026, 1, 4), -500.0,
              "DIRECT DEBIT CITI CARD PAYMENT")
    api = FakeSimpleFINAPI({"errors": [], "accounts": [{
        "id": "ACT-citi", "name": "Citi", "currency": "USD",
        "balance": "-500.00",
        "balance-date": int(datetime(2026, 1, 25, tzinfo=timezone.utc).timestamp()),
        "org": {"name": "Citibank", "domain": "citi.com"},
        "transactions": [{
            "id": "T-far", "posted": int(datetime(2026, 1, 25, tzinfo=timezone.utc).timestamp()),
            "amount": "500.00", "description": "AUTOPAY",
        }],
    }]})
    sync_simplefin(session, api)
    assert pair_cross_source_cc_payments(session) == 0


# ---------------- wash detection ----------------
def test_wash_same_merchant_out_and_in(session):
    """Same-merchant in+out within 30 days, same account = wash."""
    broker = _account(session)
    out = _activity(
        session, broker, "act-out", date(2026, 3, 4), -640.00,
        "BIGTOP TRAPEZE TICKETS (Cash)",
        type_="WITHDRAWAL",
    )
    inn = _activity(
        session, broker, "act-in", date(2026, 3, 12), 640.00,
        "BIGTOP TRAPEZEREFUND (Cash)",
        type_="CONTRIBUTION",
    )
    paired = pair_washes(session)
    assert paired == 1
    session.refresh(out)
    session.refresh(inn)
    assert out.transfer_pair_id is not None
    assert out.transfer_pair_id.startswith("WASH-")
    assert out.transfer_pair_id == inn.transfer_pair_id


def test_wash_skips_different_merchants(session):
    broker = _account(session)
    _activity(session, broker, "a1", date(2026, 1, 4), -100.0, "Amazon Refund")
    _activity(session, broker, "a2", date(2026, 1, 4), 100.0, "Walmart Refund")
    assert pair_washes(session) == 0


def test_wash_skips_different_accounts(session):
    """Same merchant on two different accounts is a transfer (or
    coincidence), not a wash."""
    a1 = _account(session, "Brokerage", "acct-1")
    a2 = _account(session, "ROTH IRA", "acct-2")
    _activity(session, a1, "x1", date(2026, 1, 4), -100.0, "Bigtop Direct Debit")
    _activity(session, a2, "x2", date(2026, 1, 4), 100.0, "Bigtop Direct Deposit")
    assert pair_washes(session) == 0


def test_wash_mutual_best_three_charges(session):
    """If there are three +/- pairs of same-token charges, mutual-best
    matching avoids confidently pairing the wrong ones."""
    broker = _account(session)
    # Two outgoing $100 Bigtop, one incoming $100 Bigtop → mutual-best
    # pairs the closest-dated outgoing to the incoming. The other
    # outgoing stays unpaired. Use realistic descriptions with at least
    # one extra distinguishing token beyond the merchant name (the
    # ≥2-distinct-tokens-in-union guard rejects merchant-name-only
    # matches as too risky).
    _activity(session, broker, "out1", date(2026, 1, 1), -100.0,
              "BIGTOP TRAPEZE TICKETS (Cash)")
    _activity(session, broker, "out2", date(2026, 1, 4), -100.0,
              "BIGTOP TRAPEZE TICKETS (Cash)")
    _activity(session, broker, "in1",  date(2026, 1, 6), 100.0,
              "BIGTOP TRAPEZEREFUND (Cash)")
    paired = pair_washes(session)
    assert paired == 1
    rows = session.exec(select(ActivityRow)).all()
    paired_count = sum(1 for r in rows if r.transfer_pair_id is not None)
    assert paired_count == 2
    # The closest pair (out2 ↔ in1) wins.
    out2 = next(r for r in rows if r.snaptrade_id == "out2")
    in1 = next(r for r in rows if r.snaptrade_id == "in1")
    assert out2.transfer_pair_id == in1.transfer_pair_id


def test_wash_skips_single_merchant_token_only(session):
    """Two unrelated same-amount Target charges (debit + refund) must
    NOT pair as a wash — the only shared token would be 'target', and
    we don't have enough disambiguation. Counts as real spending and
    a real refund, not a wash."""
    broker = _account(session)
    _activity(session, broker, "buy", date(2026, 1, 4), -50.0, "TARGET")
    _activity(session, broker, "ref", date(2026, 1, 10), 50.0, "TARGET")
    assert pair_washes(session) == 0


def test_pair_all_idempotent(session):
    broker = _account(session)
    _activity(session, broker, "out", date(2026, 3, 4), -100.0,
              "BIGTOP TRAPEZE TICKETS (Cash)")
    _activity(session, broker, "in", date(2026, 3, 8), 100.0,
              "BIGTOP TRAPEZEREFUND (Cash)")
    r1 = pair_all(session)
    r2 = pair_all(session)
    assert r1.washes_paired == 1
    assert r2.washes_paired == 0


def test_cross_source_mutual_best_two_citi_cards(session):
    """If two Citi cards both have a $500 inflow, the Fidelity Citi
    payment should pair with the closer-dated one — and only if that
    inflow's preferred Fidelity counterpart is also this debit."""
    broker = _account(session)
    fid = _activity(
        session, broker, "act-citi-pay",
        date(2026, 1, 10), -500.0,
        "DIRECT DEBIT CITI CARD PAYMENT (Cash)",
        type_="WITHDRAWAL",
    )
    api = FakeSimpleFINAPI({"errors": [], "accounts": [
        {
            "id": "ACT-citi-1", "name": "Citi Visa", "currency": "USD",
            "balance": "-500.00",
            "balance-date": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
            "org": {"name": "Citibank", "domain": "citi.com"},
            "transactions": [{
                "id": "T-citi-1-pay",
                "posted": int(datetime(2026, 1, 14, tzinfo=timezone.utc).timestamp()),
                "amount": "500.00", "description": "AUTOPAY THANK YOU",
            }],
        },
        {
            "id": "ACT-citi-2", "name": "Citi MasterCard", "currency": "USD",
            "balance": "-500.00",
            "balance-date": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
            "org": {"name": "Citibank", "domain": "citi.com"},
            "transactions": [{
                "id": "T-citi-2-pay",
                "posted": int(datetime(2026, 1, 11, tzinfo=timezone.utc).timestamp()),
                "amount": "500.00", "description": "AUTOPAY THANK YOU",
            }],
        },
    ]})
    sync_simplefin(session, api)
    paired = pair_cross_source_cc_payments(session)
    assert paired == 1
    # Whichever wins, the win should be mutual — the matched SF row's
    # transfer_pair_id matches the Fidelity row's.
    session.refresh(fid)
    assert fid.transfer_pair_id is not None
    matched = session.exec(select(SimpleFINTransactionRow).where(
        SimpleFINTransactionRow.transfer_pair_id == fid.transfer_pair_id
    )).first()
    assert matched is not None
    # The closer-dated card is the Citi MasterCard (Jan 11, dist=1)
    # vs Citi Visa (Jan 14, dist=4). Mutual-best should pick MC.
    assert matched.simplefin_id == "T-citi-2-pay"


# ---------------- /api/cashflow/real-spending ----------------
def test_real_spending_basic(client, session):
    broker = _account(session)
    # $4,000 mortgage (real), $9,000 Citi payment (will be cross-source paired),
    # $1,800 wash, $100 misc
    _activity(session, broker, "mort", date(2026, 1, 3), -4000.00,
              "DIRECT DEBIT LAKESIDE MORTGAGE PMT (Cash)")
    _activity(session, broker, "citi", date(2026, 1, 10), -9000.00,
              "DIRECT DEBIT CITI CARD PAYMENT (Cash)")
    _activity(session, broker, "wash-out", date(2026, 1, 17), -1800.0,
              "BIGTOP TRAPEZE TICKETS")
    _activity(session, broker, "wash-in", date(2026, 1, 24), 1800.0,
              "BIGTOP TRAPEZEREFUND")
    _activity(session, broker, "tax", date(2026, 1, 25), -25000.0,
              "DIRECT DEBIT IRS USATAXPYMT (Cash)")
    _activity(session, broker, "misc", date(2026, 1, 28), -100.0,
              "Some random vendor")

    # SimpleFIN: matching Citi inflow + a real card charge.
    api = FakeSimpleFINAPI({"errors": [], "accounts": [{
        "id": "ACT-citi", "name": "Citi", "currency": "USD",
        "balance": "-12000.00",
        "balance-date": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
        "org": {"name": "Citibank", "domain": "citi.com"},
        "transactions": [
            # The December charges the autopay settles are in the feed, so
            # none of it is pre-feed spending.
            {"id": "citi-dec", "posted": int(datetime(2025, 12, 12, tzinfo=timezone.utc).timestamp()),
             "amount": "-9000.00", "description": "FURNITURE BARN"},
            {"id": "citi-autopay", "posted": int(datetime(2026, 1, 11, tzinfo=timezone.utc).timestamp()),
             "amount": "9000.00", "description": "AUTOPAY THANK YOU"},
            {"id": "citi-charge", "posted": int(datetime(2026, 1, 12, tzinfo=timezone.utc).timestamp()),
             "amount": "-50.00", "description": "DOMINOS"},
        ],
    }]})
    sync_simplefin(session, api)
    pair_all(session)

    r = client.get("/api/cashflow/real-spending?start=2026-01-01&end=2026-01-31")
    assert r.status_code == 200
    body = r.json()
    # Real spending: mortgage 4000 + tax 25000 + misc 100 + card charge 50 = 29150
    # Excluded: wash 1800 (one leg), cross-source 9000.00
    assert abs(body["total_real_spending"] - 29150.00) < 0.01
    assert abs(body["excluded_washes"] - 1800.0) < 0.01
    assert abs(body["excluded_cross_source_cc_payments"] - 9000.00) < 0.01

    labels = {b["label"]: b for b in body["buckets"]}
    assert "Mortgage" in labels
    assert abs(labels["Mortgage"]["amount"] - 4000.00) < 0.01
    assert "Taxes" in labels
    assert abs(labels["Taxes"]["amount"] - 25000.0) < 0.01
    assert "Credit-card charges (tracked)" in labels
    assert abs(labels["Credit-card charges (tracked)"]["amount"] - 50.0) < 0.01


def test_real_spending_excludes_internal_transfers(client, session):
    a1 = _account(session, "Brokerage", "acct-1")
    a2 = _account(session, "ROTH IRA", "acct-2")
    _activity(session, a1, "out", date(2026, 1, 21), -3200.0,
              "TRANSFERRED TO VS 100-000000-1 CURRENT CONTRIBUTION")
    _activity(session, a2, "in", date(2026, 1, 21), 3200.0,
              "TRANSFERRED FROM VS 100-000000-1 CURRENT CONTRIBUTION",
              type_="CONTRIBUTION")
    pair_all(session)
    body = client.get("/api/cashflow/real-spending?start=2026-01-01&end=2026-01-31").json()
    # The $3200 was the user moving their own money — should NOT count
    # as real spending.
    assert body["total_real_spending"] == 0.0
    assert abs(body["excluded_internal_transfers"] - 3200.0) < 0.01


def test_real_spending_monthly_timeseries(client, session):
    broker = _account(session)
    _activity(session, broker, "m1", date(2026, 1, 15), -100.0, "January Charge")
    _activity(session, broker, "m2", date(2026, 2, 15), -250.0, "February Charge")
    _activity(session, broker, "m3", date(2026, 2, 20), -150.0, "Another Feb")
    body = client.get("/api/cashflow/real-spending?start=2026-01-01&end=2026-02-28").json()
    monthly = {m["period_start"]: m["total"] for m in body["monthly"]}
    assert monthly["2026-01-01"] == 100.0
    assert monthly["2026-02-01"] == 400.0


def test_real_spending_rejects_bad_range(client):
    r = client.get("/api/cashflow/real-spending?start=2026-02-01&end=2026-01-01")
    assert r.status_code == 400


def test_real_spending_excludes_inflows(client, session):
    """Income/dividends should NOT count as real spending."""
    broker = _account(session)
    _activity(session, broker, "salary", date(2026, 1, 22), 5000.0,
              "DIRECT DEPOSIT PAYROLL", type_="CONTRIBUTION")
    _activity(session, broker, "div", date(2026, 1, 16), 100.0,
              "Dividend received", type_="DIVIDEND")
    body = client.get("/api/cashflow/real-spending?start=2026-01-01&end=2026-01-31").json()
    assert body["total_real_spending"] == 0.0
