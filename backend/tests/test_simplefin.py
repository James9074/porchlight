"""SimpleFIN sync + endpoints."""
from datetime import date, datetime, timezone, timedelta

import pytest
from sqlmodel import select

from backend.app.db.models import (
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
    CategoryRuleRow,
)
from backend.app.engine.simplefin_sync import (
    sync_simplefin, pair_transfers, take_snapshots, _kind_from_balance,
    SIMPLEFIN_MAX_WINDOW_DAYS,
)
from backend.app.engine.categorize import (
    categorize_all, seed_default_rules, categorize_text, _compiled_rules,
)
from backend.app.util.time import today_local
from backend.tests.conftest import FakeSimpleFINAPI


@pytest.fixture(autouse=True)
def _clean_simplefin(session):
    """Truncate SimpleFIN tables before each test — the session fixture
    is per-function but the engine + DB file are shared across the test
    session, so prior test data sticks around without explicit cleanup."""
    for row in session.exec(select(SimpleFINTransactionRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINSnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(SimpleFINAccountRow)).all():
        session.delete(row)
    # Remove user-created rules; defaults stay (idempotent re-seed handles them).
    for row in session.exec(
        select(CategoryRuleRow).where(CategoryRuleRow.source == "user")
    ).all():
        session.delete(row)
    session.commit()
    yield


def _ts(year, month, day):
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())


def _payload(accounts):
    return {"errors": [], "accounts": accounts}


def _bank_account(acct_id="ACT-bank-1", name="Checking", balance="1234.56", txs=None):
    return {
        "id": acct_id, "name": name, "currency": "USD",
        "balance": balance, "available-balance": balance,
        "balance-date": _ts(2026, 4, 25),
        "org": {"name": "Bank of America", "domain": "bankofamerica.com"},
        "transactions": txs or [],
        "holdings": [],
    }


def _cc_account(acct_id="ACT-cc-1", name="Citi Visa", balance="-2500.00", txs=None):
    return {
        "id": acct_id, "name": name, "currency": "USD",
        "balance": balance,
        "balance-date": _ts(2026, 4, 25),
        "org": {"name": "Citibank", "domain": "citi.com"},
        "transactions": txs or [],
        "holdings": [],
    }


def _tx(tid, posted_y, posted_m, posted_d, amount, description, payee=None):
    return {
        "id": tid,
        "posted": _ts(posted_y, posted_m, posted_d),
        "transacted_at": _ts(posted_y, posted_m, posted_d),
        "amount": amount,
        "description": description,
        "payee": payee or description.split()[0],
        "memo": "",
    }


# `pair_transfers` only scans transactions posted in the trailing 90 days,
# so anything that must (or must not) pair has to be anchored to today.
# Literal dates silently drift out of that window as the clock advances —
# first turning a "asserts 0 pairs" test vacuously green, then breaking the
# ones that assert a pair. Keep every pairing fixture inside `_recent()`.
def _recent(days_ago: int) -> date:
    return today_local() - timedelta(days=days_ago)


def _tx_on(tid, d: date, amount, description, payee=None):
    """`_tx` taking a `date` — pairs with `_recent()`."""
    return _tx(tid, d.year, d.month, d.day, amount, description, payee)


# ---------------- helpers ----------------
def test_kind_heuristic():
    assert _kind_from_balance(-100.0) == "credit_card"
    assert _kind_from_balance(0.0) == "bank"
    assert _kind_from_balance(50.0) == "bank"


# ---------------- sync ----------------
def test_sync_inserts_accounts_and_transactions(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx("T-bank-1", 2026, 4, 1, "-20.00", "DOMINO'S 1234", "Domino's"),
            _tx("T-bank-2", 2026, 4, 2, "1000.00", "PAYROLL DEPOSIT", "Employer"),
        ]),
        _cc_account(txs=[
            _tx("T-cc-1", 2026, 4, 5, "-900.00", "LAKEVIEW ANIMAL HOSP"),
        ]),
    ]))
    result = sync_simplefin(session, api)
    assert result.accounts_upserted == 2
    assert result.transactions_inserted == 3
    assert result.errors == []

    accts = session.exec(select(SimpleFINAccountRow)).all()
    assert {a.kind for a in accts} == {"bank", "credit_card"}
    cc = next(a for a in accts if a.kind == "credit_card")
    assert cc.balance == -2500.00
    assert cc.org_name == "Citibank"

    txs = session.exec(select(SimpleFINTransactionRow)).all()
    assert len(txs) == 3
    domino = next(t for t in txs if "DOMINO" in t.description)
    assert domino.amount == -20.00
    assert domino.payee == "Domino's"


def test_sync_is_idempotent(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "LUNCH")]),
    ]))
    r1 = sync_simplefin(session, api)
    r2 = sync_simplefin(session, api)
    assert r1.transactions_inserted == 1
    assert r2.transactions_inserted == 0
    # Account upsert is counted both times (it touches the row), but
    # only one row exists.
    assert len(session.exec(select(SimpleFINAccountRow)).all()) == 1
    assert len(session.exec(select(SimpleFINTransactionRow)).all()) == 1


def test_sync_promotes_pending_to_posted(session):
    api1 = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[{**_tx("T-1", 2026, 4, 1, "-50.00", "LUNCH"), "pending": True}]),
    ]))
    sync_simplefin(session, api1)
    pending = session.exec(select(SimpleFINTransactionRow)).first()
    assert pending.pending is True

    api2 = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "LUNCH")]),
    ]))
    sync_simplefin(session, api2)
    refreshed = session.exec(select(SimpleFINTransactionRow)).first()
    assert refreshed.pending is False


def test_sync_preserves_user_archived_flag(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    acct = session.exec(select(SimpleFINAccountRow)).first()
    acct.archived = True
    session.add(acct)
    session.commit()
    sync_simplefin(session, api)
    refreshed = session.exec(select(SimpleFINAccountRow)).first()
    assert refreshed.archived is True


def test_sync_handles_garbage_response(session):
    api = FakeSimpleFINAPI({"errors": [], "accounts": "not a list"})
    result = sync_simplefin(session, api)
    assert result.accounts_upserted == 0
    assert any("missing or not a list" in e for e in result.errors)


def test_soft_bridge_message_does_not_stop_pairing(session):
    """One connection's "may need attention" notice says nothing about the
    others' data, so pairing goes on for every account."""
    notice = ("Connection to Store Card may need attention. "
              "We are upgrading this connection. Please wait...")
    api = FakeSimpleFINAPI({"errors": [notice], "accounts": [
        _bank_account(txs=[_tx_on("T-bank", _recent(20), "-800.00", "ONLINE PAYMENT TO CITI CARD")]),
        _cc_account(txs=[_tx_on("T-cc", _recent(19), "800.00", "PAYMENT THANK YOU")]),
    ]})
    result = sync_simplefin(session, api)
    assert result.transfers_paired == 1
    assert any(notice in e for e in result.errors)


def test_sync_snapshots_only_accounts_the_bridge_returned(session):
    """An account the bridge stopped returning (a dead re-link) keeps its
    frozen balance — it must not be re-snapshotted daily as if fresh."""
    sync_simplefin(session, FakeSimpleFINAPI(_payload([
        _bank_account(), _cc_account(),
    ])))
    for s in session.exec(select(SimpleFINSnapshotRow)).all():
        session.delete(s)
    session.commit()

    result = sync_simplefin(session, FakeSimpleFINAPI(_payload([_cc_account()])))

    assert result.snapshots_taken == 1
    snaps = session.exec(select(SimpleFINSnapshotRow)).all()
    accts = {a.id: a.simplefin_id for a in session.exec(select(SimpleFINAccountRow)).all()}
    assert [accts[s.simplefin_account_id] for s in snaps] == ["ACT-cc-1"]


# ---------------- transfer pairing ----------------
def test_pair_transfers_cc_payment_from_checking(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(20), "-500.00", "CITI AUTOPAY")]),
        _cc_account(txs=[_tx_on("T-cc", _recent(19), "500.00", "AUTOPAY THANK YOU")]),
    ]))
    result = sync_simplefin(session, api)
    assert result.transfers_paired == 1
    txs = session.exec(select(SimpleFINTransactionRow)).all()
    pair_ids = {t.transfer_pair_id for t in txs}
    assert len(pair_ids) == 1 and None not in pair_ids
    # Both legs share the same pair id.
    assert len({t.transfer_pair_id for t in txs}) == 1


def test_pair_transfers_only_pairs_across_accounts(session):
    """Two same-account opposite-sign transactions are NOT a transfer."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx_on("T-1", _recent(20), "-500.00", "TARGET"),
            _tx_on("T-2", _recent(19), "500.00", "TARGET REFUND"),
        ]),
    ]))
    result = sync_simplefin(session, api)
    assert result.transfers_paired == 0


def test_pair_transfers_skips_distant_dates(session):
    # 20 days apart but BOTH inside the 90-day window, so this exercises
    # the ±5-day proximity rule rather than the window filter.
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(30), "-500.00", "PAY")]),
        _cc_account(txs=[_tx_on("T-cc", _recent(10), "500.00", "PAYMENT RECEIVED")]),
    ]))
    result = sync_simplefin(session, api)
    assert result.transfers_paired == 0


def test_pair_transfers_picks_closest_date_among_candidates(session):
    """If two CC payments could match a bank withdrawal, pair the closer."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(20), "-200.00", "PAYMENT")]),
        _cc_account(acct_id="ACT-cc-A", name="Visa A", txs=[
            _tx_on("T-cc-A", _recent(16), "200.00", "AUTOPAY A"),  # 4 days
        ]),
        _cc_account(acct_id="ACT-cc-B", name="Visa B", txs=[
            _tx_on("T-cc-B", _recent(19), "200.00", "AUTOPAY B"),  # 1 day — winner
        ]),
    ]))
    sync_simplefin(session, api)
    txs = {t.simplefin_id: t for t in session.exec(select(SimpleFINTransactionRow)).all()}
    # bank ↔ B should share a pair id; A should be unpaired.
    assert txs["T-bank"].transfer_pair_id is not None
    assert txs["T-cc-B"].transfer_pair_id == txs["T-bank"].transfer_pair_id
    assert txs["T-cc-A"].transfer_pair_id is None


def test_pair_transfers_idempotent(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(20), "-500.00", "PAY")]),
        _cc_account(txs=[_tx_on("T-cc", _recent(19), "500.00", "AUTOPAY")]),
    ]))
    result = sync_simplefin(session, api)
    # The first pass must actually pair, or "re-pairing yields 0" is vacuous.
    assert result.transfers_paired == 1
    paired_again = pair_transfers(session)
    assert paired_again == 0


def test_pair_transfers_requires_bank_negative_leg(session):
    """A CC purchase + same-amount bank refund within the window must NOT
    pair (would silently hide both as a 'transfer')."""
    api = FakeSimpleFINAPI(_payload([
        # Bank refund, +25
        _bank_account(txs=[_tx_on("T-refund", _recent(20), "25.00", "TARGET REFUND")]),
        # CC purchase, -25, same week
        _cc_account(txs=[_tx_on("T-cc-buy", _recent(19), "-25.00", "TARGET STORE")]),
    ]))
    result = sync_simplefin(session, api)
    assert result.transfers_paired == 0


def test_pair_transfers_mutual_best_avoids_three_way_misclassification(session):
    """Three same-amount opposite-sign rows in the same window must not
    silently swap legs. The greedy-without-mutual-best version would.

    Setup: bank-A withdraws -500 on day 0. Bank-B deposits +500 on day 2
    (the real transfer). Bank-A withdraws another -500 on day 3 (a real
    purchase that happens to round to $500). Without mutual-best, the
    second bank-A withdrawal greedily steals the bank-B deposit because
    it's closer in date.
    """
    api = FakeSimpleFINAPI(_payload([
        _bank_account(acct_id="ACT-bank-A", name="Bank A", balance="100.00", txs=[
            _tx_on("T-A-out1", _recent(20), "-500.00", "TRANSFER OUT"),
            _tx_on("T-A-out2", _recent(17), "-500.00", "BIG PURCHASE"),
        ]),
        _bank_account(acct_id="ACT-bank-B", name="Bank B", balance="100.00", txs=[
            _tx_on("T-B-in", _recent(18), "500.00", "TRANSFER IN"),
        ]),
    ]))
    result = sync_simplefin(session, api)
    # Mutual-best: T-A-out1 prefers T-B-in (2 days), T-A-out2 prefers
    # T-B-in (1 day). T-B-in's closest is T-A-out2 (1 day). Mutual-best
    # pair = T-A-out2 ↔ T-B-in. T-A-out1 is left unpaired (no mutual
    # partner). That's the conservative outcome.
    assert result.transfers_paired == 1
    txs = {t.simplefin_id: t for t in session.exec(select(SimpleFINTransactionRow)).all()}
    assert txs["T-A-out2"].transfer_pair_id is not None
    assert txs["T-B-in"].transfer_pair_id == txs["T-A-out2"].transfer_pair_id
    assert txs["T-A-out1"].transfer_pair_id is None


def test_pair_transfers_skipped_when_sync_has_errors(session):
    """A partial sync should NOT commit pairings (mis-pairs would stick)."""
    api = FakeSimpleFINAPI({"errors": [], "accounts": "garbage"})
    result = sync_simplefin(session, api)
    assert result.errors  # garbage triggers an error
    assert result.transfers_paired == 0


@pytest.mark.parametrize("bank_desc,bank_amt,card_org,card_desc,card_amt,pairs", [
    # A PayPal subscription charge must not take an unrelated card autopay
    # credit 1¢ off, which would hide it from subscriptions.
    ("PAYPAL DES:PURCHASE ID:SPOTIFY*P00000E", "-20.01", "Chase",
     "AUTOMATIC PAYMENT - THANK", "20.00", 0),
    # Same purchase to the cent is still a purchase, not a card payment.
    ("PAYPAL DES:PURCHASE ID:SPOTIFY*P00000E", "-20.00", "Chase",
     "AUTOMATIC PAYMENT - THANK", "20.00", 0),
    ("CHECKCARD 0101 TOWN ZOO TICKETS", "-61.00", "Citibank",
     "ONLINE PAYMENT, THANK YOU", "61.00", 0),
    ("Zelle payment to PAT DOE", "-250.00", "Citibank",
     "ONLINE PAYMENT, THANK YOU", "250.00", 0),
    # An issuer-named payment must go to that issuer's card.
    ("CITI CARD ONLINE DES:PAYMENT", "-500.00", "Chase",
     "AUTOMATIC PAYMENT - THANK", "500.00", 0),
    # A merchant refund on the card is never the far side of a bank debit.
    ("Online Banking payment to CRD 1111", "-40.00", "Citibank",
     "AMAZON MKTPL REFUND", "40.00", 0),
    # Genuine payments still pair, with or without an issuer token.
    ("CITI CARD ONLINE DES:PAYMENT", "-6400.00", "Citibank",
     "ONLINE PAYMENT, THANK YOU", "6400.00", 1),
    ("Online Banking payment to CRD 1111", "-800.00", "Chase",
     "AUTOMATIC PAYMENT - THANK", "800.00", 1),
])
def test_pair_transfers_card_payment_needs_a_payment_shaped_bank_leg(
    session, bank_desc, bank_amt, card_org, card_desc, card_amt, pairs,
):
    card = _cc_account(name=f"{card_org} Card",
                       txs=[_tx_on("T-cc", _recent(19), card_amt, card_desc)])
    card["org"] = {"name": card_org}
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(20), bank_amt, bank_desc)]),
        card,
    ]))
    assert sync_simplefin(session, api).transfers_paired == pairs


def test_scrub_url_strips_basic_auth():
    from backend.app.engine.simplefin_sync import _scrub_url
    url = "https://abc:secret@bridge.example/simplefin"
    msg = f"401 Client Error: Unauthorized for url: {url}/accounts"
    out = _scrub_url(msg, url)
    assert "secret" not in out
    assert "abc" not in out
    assert "bridge.example" in out  # host preserved


def test_available_balance_empty_string_becomes_none(session):
    api = FakeSimpleFINAPI(_payload([
        {**_bank_account(), "available-balance": ""},
    ]))
    sync_simplefin(session, api)
    a = session.exec(select(SimpleFINAccountRow)).first()
    assert a.available_balance is None


def test_sync_writes_daily_snapshot_per_account(session):
    api = FakeSimpleFINAPI(_payload([_bank_account(), _cc_account()]))
    result = sync_simplefin(session, api)
    assert result.snapshots_taken == 2
    snaps = session.exec(select(SimpleFINSnapshotRow)).all()
    assert len(snaps) == 2
    assert sorted(s.balance for s in snaps) == [-2500.00, 1234.56]


def test_snapshot_upsert_on_resync_same_day(session):
    api1 = FakeSimpleFINAPI(_payload([_bank_account(balance="1000.00")]))
    sync_simplefin(session, api1)
    # Same account, new balance an hour later (manual mid-day re-sync).
    api2 = FakeSimpleFINAPI(_payload([_bank_account(balance="1500.00")]))
    sync_simplefin(session, api2)
    snaps = session.exec(select(SimpleFINSnapshotRow)).all()
    assert len(snaps) == 1
    assert snaps[0].balance == 1500.00


def test_snapshot_skips_archived_accounts(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    a = session.exec(select(SimpleFINAccountRow)).first()
    a.archived = True
    session.add(a)
    session.commit()
    # Re-sync should not write a new snapshot for the archived account
    written = take_snapshots(session)
    assert written == 0


def test_take_snapshots_explicit_date(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    take_snapshots(session, on_date=date(2026, 1, 1))
    snaps = session.exec(select(SimpleFINSnapshotRow)).all()
    dates = sorted(s.snapshot_date for s in snaps)
    assert date(2026, 1, 1) in dates


def test_networth_includes_simplefin_assets_and_liabilities(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(balance="2000.00"),
        _cc_account(balance="-500.00"),
    ]))
    sync_simplefin(session, api)
    r = client.get("/api/networth")
    assert r.status_code == 200
    body = r.json()
    assert len(body) >= 1
    today_pt = body[-1]
    assert today_pt["simplefin_assets"] == 2000.00
    assert today_pt["simplefin_liabilities"] == -500.00
    # 2000 + (-500) = 1500 net contribution from SimpleFIN
    assert abs(today_pt["total"] - 1500.00) < 0.01


def test_networth_skips_simplefin_for_dates_before_first_snapshot(session):
    """Net worth on a pre-SimpleFIN date should NOT include the bank
    balance — otherwise historical totals get retroactively inflated.
    """
    from backend.app.api.routes import networth as networth_route
    api = FakeSimpleFINAPI(_payload([_bank_account(balance="2000.00")]))
    sync_simplefin(session, api)
    a = session.exec(select(SimpleFINAccountRow)).first()
    # Move the snapshot to "today" deliberately, then ask for an older date.
    snap = session.exec(select(SimpleFINSnapshotRow)).first()
    snap.snapshot_date = date(2026, 4, 1)
    session.add(snap)
    session.commit()
    points = networth_route(session=session)
    pre = [p for p in points if p.date < date(2026, 4, 1)]
    on_or_after = [p for p in points if p.date >= date(2026, 4, 1)]
    for p in pre:
        assert p.simplefin_assets == 0.0
    for p in on_or_after:
        assert p.simplefin_assets == 2000.00


def test_networth_other_bucket_does_not_include_simplefin_liabilities(client, session):
    """The `other` bucket feeds the allocation pie. Adding negative CC
    debt would let a slice go negative, breaking stacked-area visuals."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(balance="500.00"),
        _cc_account(balance="-2000.00"),
    ]))
    sync_simplefin(session, api)
    pt = client.get("/api/networth").json()[-1]
    # Liabilities are tracked separately, NOT folded into other.
    assert pt["other"] == 0.0
    assert pt["simplefin_liabilities"] == -2000.00
    # Total still reflects the liability (debt reduces net worth).
    assert pt["total"] == -1500.00


def test_networth_excludes_archived_simplefin_account(client, session):
    api = FakeSimpleFINAPI(_payload([_bank_account(balance="2000.00")]))
    sync_simplefin(session, api)
    a = session.exec(select(SimpleFINAccountRow)).first()
    a.archived = True
    session.add(a)
    session.commit()
    body = client.get("/api/networth").json()
    if body:
        assert body[-1]["simplefin_assets"] == 0.0


def test_kind_reclassification_updates_history(client, session):
    """Toggling an account from bank → credit_card after the fact should
    flip its balance from assets to liabilities for ALL historical points
    — same day's $1000 doesn't exist in two places."""
    api = FakeSimpleFINAPI(_payload([_bank_account(balance="1000.00")]))
    sync_simplefin(session, api)
    body_before = client.get("/api/networth").json()
    assert body_before[-1]["simplefin_assets"] == 1000.00
    a = session.exec(select(SimpleFINAccountRow)).first()
    r = client.patch(
        f"/api/simplefin/accounts/{a.id}",
        json={"kind": "credit_card"},
    )
    assert r.status_code == 200
    body_after = client.get("/api/networth").json()
    assert body_after[-1]["simplefin_assets"] == 0.0
    assert body_after[-1]["simplefin_liabilities"] == 1000.00


def test_patch_account_404_for_unknown(client):
    r = client.patch("/api/simplefin/accounts/9999", json={"archived": True})
    assert r.status_code == 404


def test_patch_account_archived_toggle(client, session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    a = session.exec(select(SimpleFINAccountRow)).first()
    r = client.patch(f"/api/simplefin/accounts/{a.id}", json={"archived": True})
    assert r.status_code == 200
    assert r.json()["archived"] is True


# ---------------- categorization ----------------
def test_default_rules_seeded(session):
    """init_db seeds defaults — verify they exist."""
    rules = session.exec(
        select(CategoryRuleRow).where(CategoryRuleRow.source == "default")
    ).all()
    assert len(rules) >= 10
    cats = {r.category for r in rules}
    assert {"dining", "groceries", "fuel", "subscriptions"}.issubset(cats)


def test_seed_default_rules_idempotent(session):
    # Wipe defaults so the first call gives a real count.
    for r in session.exec(
        select(CategoryRuleRow).where(CategoryRuleRow.source == "default")
    ).all():
        session.delete(r)
    session.commit()
    inserted_first = seed_default_rules(session)
    inserted_again = seed_default_rules(session)
    assert inserted_first > 0
    assert inserted_again == 0


def test_seed_drops_stale_default_rules(session):
    """A pattern removed from DEFAULT_RULES must NOT linger in the DB —
    otherwise a typo fix in a release would leave the buggy old rule
    competing with the corrected one at the same priority."""
    # Add a fake default rule that isn't in DEFAULT_RULES.
    session.add(CategoryRuleRow(
        pattern=r"\bnonexistent_test_pattern\b", category="dining",
        priority=99, source="default",
    ))
    session.commit()
    seed_default_rules(session)
    rules = session.exec(
        select(CategoryRuleRow).where(
            CategoryRuleRow.pattern == r"\bnonexistent_test_pattern\b"
        )
    ).all()
    assert rules == []


def test_mcdonalds_without_apostrophe_categorized(session):
    """Bank statements often strip apostrophes — MCDONALDS should still
    classify as dining."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx("T-1", 2026, 4, 1, "-7.50", "MCDONALDS #1234"),
            _tx("T-2", 2026, 4, 2, "-15.00", "DOMINOS PIZZA"),
        ]),
    ]))
    sync_simplefin(session, api)
    rows = {t.simplefin_id: t for t in session.exec(select(SimpleFINTransactionRow)).all()}
    assert rows["T-1"].category == "dining"
    assert rows["T-2"].category == "dining"


def test_subway_classified_as_transport_not_dining(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-2.90", "MTA*NYCT SUBWAY")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category == "transport"


def test_pol_no_longer_matches_random_merchants(session):
    """The bare `pol` alternative was removed from insurance rule —
    'POL TICKET' must NOT classify as insurance."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "POL TICKET STORE")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category != "insurance"


def test_disney_plus_at_end_of_string_categorized(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-7.99", "DISNEY+")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category == "subscriptions"


def test_pair_transfers_runs_when_categorize_fails(session):
    """A categorization regex bug (somehow bypassing validation) must
    NOT suppress transfer pairing — only fetch errors should."""
    # Insert a rule with a pattern that compiles but would behave oddly;
    # we'll instead simulate by patching categorize_all to raise.
    import backend.app.engine.simplefin_sync as sf_mod
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx_on("T-bank", _recent(20), "-500.00", "PAY")]),
        _cc_account(txs=[_tx_on("T-cc", _recent(19), "500.00", "AUTOPAY")]),
    ]))
    # Monkey-patch categorize import path to raise.
    from backend.app.engine import categorize as cat_mod
    orig = cat_mod.categorize_all
    cat_mod.categorize_all = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        result = sync_simplefin(session, api)
    finally:
        cat_mod.categorize_all = orig
    # Pairing happened despite the categorize error.
    assert result.transfers_paired == 1
    assert any("categorize failed" in e for e in result.errors)


def test_force_recategorize_clears_manual_flag(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINOS")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    client.patch(f"/api/simplefin/transactions/{t.id}", json={"category": "team-lunch"})
    client.post("/api/simplefin/categorize?force=true")
    refreshed = session.exec(select(SimpleFINTransactionRow)).first()
    # Force re-categorize: rule-derived category, manual flag cleared so
    # future non-force runs pick it up naturally.
    assert refreshed.category == "dining"
    assert refreshed.category_manual is False


def test_patch_category_empty_string_clears_to_auto(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINOS")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    r = client.patch(f"/api/simplefin/transactions/{t.id}", json={"category": "  "})
    body = r.json()
    assert body["category"] is None
    assert body["category_manual"] is False


def test_user_rule_uncategorized_rejected(client):
    r = client.post(
        "/api/simplefin/category-rules",
        json={"pattern": "TESTRULE", "category": "uncategorized", "priority": 50},
    )
    assert r.status_code == 400


# Coverage of the default rules, in the shapes statements use.
@pytest.mark.parametrize("description,expected_category", [
    # Internal money movement (priority 5 catches CC payments first).
    ("Citi Credit Card Payment CITI CARD ONLINE DES:PAYMENT", "transfer"),
    ("Online Banking payment to CRD 1111", "transfer"),
    ("BANK OF AMERICA CREDIT CARD Bill Payment", "transfer"),
    # Apostrophe-stripped forms (banks often drop the `'`).
    ("MCDONALDS #1234", "dining"),
    ("DOMINOS PIZZA", "dining"),
    ("VICTORIA'S SECRET 1234 SPRINGFIELD IL", "shopping"),
    ("SAM'S FUEL #1234 SPRINGFIELD IL", "fuel"),
    # Generic POS prefixes — TST* and CTLP* indicate dining/vending.
    ("TST*HARBOR TACO BAR Springfield IL", "dining"),
    ("CTLP*COLD DRINKS VE SPRINGFIELD IL", "dining"),
    # Pets.
    ("PETSMART # 1234 SPRINGFIELD IL", "pets"),
    ("LAKEVIEW ANIMAL HOSP SPRINGFIELD IL", "pets"),
    ("SUDS PET GROOMER Springfield IL", "pets"),
    # End-of-string non-word chars that a `\b...\b` wrapper would miss.
    ("DISNEY+", "subscriptions"),
    ("APPLE.COM/BILL", "subscriptions"),
    ("GOOGLE *Workspace_example CA", "subscriptions"),
    # Word-internal stems that prefix matches catch (`lawn` in `lawnworks`).
    ("GREENFIELD LAWNWORKS SPRINGFIELD IL", "home_services"),
    ("CLEARVIEW POOLS AND SPAS SPRINGFIELD IL", "home_services"),
    # Auto.
    ("TOYOTA FINANCIAL DES:AUTO LOAN", "auto"),
    # Travel-statement keywords.
    ("INN ON THE GREEN Springfield IL", "travel"),
    # Subway is transport, not dining.
    ("MTA*NYCT SUBWAY", "transport"),
    # Utilities.
    ("STARLINK 5550100200 CA", "utilities"),
    ("VALLEY SOLID WAS SPRINGFIELD IL", "utilities"),
    # Government fees.
    ("GOV*STATE PERMIT SPRINGFIELD IL", "government"),
    # Insurance — bare `pol` no longer matches random merchants.
    ("POL TICKET STORE", None),
])
def test_statement_descriptions_are_categorized(session, description, expected_category):
    """Pinned, so a pattern tweak can't silently break another rule."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", description)]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category == expected_category, (
        f"{description!r} → got {t.category!r}, expected {expected_category!r}"
    )


def test_categorize_basic_dining(session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx("T-1", 2026, 4, 1, "-20.00", "DOMINO'S 1234 SPRINGFIELD IL", "Domino's"),
            _tx("T-2", 2026, 4, 2, "-50.00", "WHOLE FOODS MARKET"),
            _tx("T-3", 2026, 4, 3, "-12.99", "NETFLIX.COM"),
        ]),
    ]))
    sync_simplefin(session, api)
    rows = {t.simplefin_id: t for t in session.exec(select(SimpleFINTransactionRow)).all()}
    assert rows["T-1"].category == "dining"
    assert rows["T-2"].category == "groceries"
    assert rows["T-3"].category == "subscriptions"


def test_categorize_priority_order(session):
    """Lower priority number wins. UBER EATS should classify as
    'dining' (priority 15) not 'transport' (priority 45) even though
    'uber' alone matches 'transport'."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-25.00", "UBER EATS")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category == "dining"


def test_manual_override_preserved_on_resync(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINO'S")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    # User overrides to 'team-lunch'
    r = client.patch(
        f"/api/simplefin/transactions/{t.id}",
        json={"category": "team-lunch"},
    )
    assert r.status_code == 200
    assert r.json()["category"] == "team-lunch"
    assert r.json()["category_manual"] is True
    # Re-sync (new transaction would re-run rules; existing untouched)
    sync_simplefin(session, api)
    t_after = session.exec(select(SimpleFINTransactionRow)).first()
    assert t_after.category == "team-lunch"
    assert t_after.category_manual is True


def test_categorize_force_overwrites_manual(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINO'S")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    client.patch(f"/api/simplefin/transactions/{t.id}", json={"category": "team-lunch"})
    r = client.post("/api/simplefin/categorize?force=true")
    assert r.status_code == 200
    refreshed = session.exec(select(SimpleFINTransactionRow)).first()
    # Forced — rule-derived value AND manual flag cleared so the row
    # behaves like an auto row going forward.
    assert refreshed.category == "dining"
    assert refreshed.category_manual is False


def test_clear_category_returns_to_auto(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINO'S")]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    client.patch(f"/api/simplefin/transactions/{t.id}", json={"category": "team-lunch"})
    # Clear (null)
    r = client.patch(f"/api/simplefin/transactions/{t.id}", json={"category": None})
    assert r.json()["category"] is None
    assert r.json()["category_manual"] is False
    # Next categorize_all run reassigns
    client.post("/api/simplefin/categorize")
    refreshed = session.exec(select(SimpleFINTransactionRow)).first()
    assert refreshed.category == "dining"


def test_create_invalid_regex_rejected(client):
    r = client.post(
        "/api/simplefin/category-rules",
        json={"pattern": "(unbalanced", "category": "test", "priority": 50},
    )
    assert r.status_code == 400


def test_user_rule_higher_priority_wins(client, session):
    """User-created rule with lower priority than the default
    should override the default's category."""
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINO'S")]),
    ]))
    sync_simplefin(session, api)
    # Default 'dining' rule has priority 10. Insert a user rule at 5.
    r = client.post(
        "/api/simplefin/category-rules",
        json={"pattern": r"\bdomino\b", "category": "team-lunch", "priority": 5},
    )
    assert r.status_code == 201
    # Re-categorize (force=False; auto rows aren't manually-marked)
    client.post("/api/simplefin/categorize")
    t = session.exec(select(SimpleFINTransactionRow)).first()
    assert t.category == "team-lunch"


def test_by_category_aggregation(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx("T-1", 2026, 4, 1, "-25.00", "DOMINO'S"),
            _tx("T-2", 2026, 4, 2, "-30.00", "MCDONALD'S"),
            _tx("T-3", 2026, 4, 3, "-100.00", "WHOLE FOODS"),
            _tx("T-4", 2026, 4, 4, "-15.00", "WEIRD UNKNOWN MERCHANT"),
        ]),
    ]))
    sync_simplefin(session, api)
    r = client.get(
        "/api/simplefin/by-category?start=2026-04-01&end=2026-04-30&direction=out"
    )
    body = r.json()
    by_cat = {row["category"]: row for row in body}
    assert abs(by_cat["dining"]["total"] - 55.0) < 0.01
    assert by_cat["dining"]["count"] == 2
    assert abs(by_cat["groceries"]["total"] - 100.0) < 0.01
    assert "uncategorized" in by_cat
    assert by_cat["uncategorized"]["total"] == 15.0


def test_by_category_excludes_transfers(client, session):
    base = _recent(20)
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx_on("T-spend", base, "-25.00", "DOMINO'S"),
            _tx_on("T-pay", base + timedelta(days=1), "-500.00", "AUTOPAY"),
        ]),
        _cc_account(txs=[
            _tx_on("T-cc-pay", base + timedelta(days=2), "500.00", "AUTOPAY THANK YOU"),
        ]),
    ]))
    sync_simplefin(session, api)
    start = (base - timedelta(days=5)).isoformat()
    end = (base + timedelta(days=10)).isoformat()
    body = client.get(
        f"/api/simplefin/by-category?start={start}&end={end}&direction=out"
    ).json()
    cats = {row["category"]: row["total"] for row in body}
    assert cats.get("dining") == 25.0
    # AUTOPAY not present — was paired as transfer
    assert sum(cats.values()) == 25.0


def test_invalid_regex_rule_silently_skipped(session):
    """If a user rule has a bad pattern (somehow bypassed validation),
    the categorizer should drop it rather than crash."""
    session.add(CategoryRuleRow(
        pattern="(broken", category="test", priority=1, source="user",
    ))
    session.commit()
    compiled = _compiled_rules(session)
    # Other rules still compile
    assert any(cat == "dining" for _, cat in compiled)
    # Categorization still works
    cat = categorize_text("DOMINO'S 1234", compiled)
    assert cat == "dining"


def test_delete_rule_removes_it(client, session):
    r = client.post(
        "/api/simplefin/category-rules",
        json={"pattern": "TESTRULE", "category": "test", "priority": 100},
    )
    rid = r.json()["id"]
    r = client.delete(f"/api/simplefin/category-rules/{rid}")
    assert r.status_code == 204


def test_top_purchases_includes_category(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[_tx("T-1", 2026, 4, 1, "-50.00", "DOMINO'S")]),
    ]))
    sync_simplefin(session, api)
    body = client.get(
        "/api/simplefin/top-purchases?start=2026-04-01&end=2026-04-30&granularity=all"
    ).json()
    tx = body["periods"][0]["transactions"][0]
    assert tx["category"] == "dining"


def test_raw_json_dropped_on_overflow(session):
    huge = "X" * 9000
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            {**_tx("T-1", 2026, 4, 1, "-1.00", "X"), "memo": huge},
        ]),
    ]))
    sync_simplefin(session, api)
    t = session.exec(select(SimpleFINTransactionRow)).first()
    # Memo capped at 500 chars in the row itself
    assert t.memo is not None and len(t.memo) <= 500
    # raw_json dropped because the original record exceeded 8KB
    assert t.raw_json == ""


# ---------------- API endpoints ----------------
def test_sync_endpoint_503_when_no_url(client, monkeypatch):
    monkeypatch.delenv("SIMPLEFIN_ACCESS_URL", raising=False)
    r = client.post("/api/simplefin/sync")
    assert r.status_code == 503


def test_accounts_endpoint(client, session):
    api = FakeSimpleFINAPI(_payload([_bank_account(), _cc_account()]))
    sync_simplefin(session, api)
    r = client.get("/api/simplefin/accounts")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 2
    kinds = {a["kind"] for a in body}
    assert kinds == {"bank", "credit_card"}


def test_transactions_endpoint_excludes_transfers_by_default(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx_on("T-spend", _recent(20), "-25.00", "DOMINO'S"),
            _tx_on("T-pay", _recent(18), "-500.00", "AUTOPAY"),
        ]),
        _cc_account(txs=[
            _tx_on("T-cc-pay", _recent(17), "500.00", "AUTOPAY THANK YOU"),
        ]),
    ]))
    sync_simplefin(session, api)
    r = client.get("/api/simplefin/transactions")
    body = r.json()
    descriptions = [t["description"] for t in body]
    assert "DOMINO'S" in descriptions
    # Transfer pair excluded
    assert "AUTOPAY" not in descriptions
    assert "AUTOPAY THANK YOU" not in descriptions
    # Include them on request
    r2 = client.get("/api/simplefin/transactions?exclude_transfers=false")
    assert len(r2.json()) == 3


def test_top_purchases_monthly_buckets_and_excludes_transfers(client, session):
    # The two most recent COMPLETE months, so buckets never depend on the
    # current partial month. The transfer legs land in `m1` (~2-7 weeks
    # old), comfortably inside the 90-day pairing window.
    m_this = today_local().replace(day=1)
    m1 = (m_this - timedelta(days=1)).replace(day=1)   # last month
    m0 = (m1 - timedelta(days=1)).replace(day=1)       # two months ago
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx_on("T-m0-big", m0.replace(day=5), "-800.00", "VET BILL"),
            _tx_on("T-m0-small", m0.replace(day=6), "-12.00", "COFFEE"),
            _tx_on("T-m1-buy", m1.replace(day=10), "-50.00", "GROCERIES"),
            _tx_on("T-m1-pay", m1.replace(day=12), "-500.00", "AUTOPAY"),
        ]),
        _cc_account(txs=[
            _tx_on("T-cc-pay", m1.replace(day=13), "500.00", "AUTOPAY THANK YOU"),
        ]),
    ]))
    sync_simplefin(session, api)
    end = m_this - timedelta(days=1)  # last day of m1
    r = client.get(
        "/api/simplefin/top-purchases"
        f"?start={m0.isoformat()}&end={end.isoformat()}"
        "&granularity=month&per_period_limit=5"
    )
    assert r.status_code == 200
    body = r.json()
    assert body["granularity"] == "month"
    assert len(body["periods"]) == 2
    by_month = {p["period_start"]: p["transactions"] for p in body["periods"]}
    assert [t["description"] for t in by_month[m0.isoformat()]] == ["VET BILL", "COFFEE"]
    # AUTOPAY is excluded as a transfer.
    assert [t["description"] for t in by_month[m1.isoformat()]] == ["GROCERIES"]


def test_top_purchases_all_granularity(client, session):
    api = FakeSimpleFINAPI(_payload([
        _bank_account(txs=[
            _tx(f"T-{i}", 2026, 4, i, f"-{i*10}.00", f"PURCHASE {i}")
            for i in range(1, 8)
        ]),
    ]))
    sync_simplefin(session, api)
    r = client.get(
        "/api/simplefin/top-purchases"
        "?start=2026-04-01&end=2026-04-30&granularity=all&per_period_limit=3"
    )
    body = r.json()
    assert len(body["periods"]) == 1
    txs = body["periods"][0]["transactions"]
    assert len(txs) == 3
    # Sorted most-negative first
    assert txs[0]["description"] == "PURCHASE 7"
    assert txs[1]["description"] == "PURCHASE 6"
    assert txs[2]["description"] == "PURCHASE 5"


def test_top_purchases_rejects_inverted_range(client):
    r = client.get("/api/simplefin/top-purchases?start=2026-05-01&end=2026-04-01")
    assert r.status_code == 400


def test_top_purchases_rejects_huge_range(client):
    r = client.get("/api/simplefin/top-purchases?start=1900-01-01&end=2026-04-01")
    assert r.status_code == 400


def test_top_purchases_rejects_bad_granularity(client):
    r = client.get(
        "/api/simplefin/top-purchases"
        "?start=2026-04-01&end=2026-04-30&granularity=quarter"
    )
    assert r.status_code == 400


# ---------------- request windows (bridge caps a request at 90 days) ----------------


def test_sync_requests_never_exceed_bridge_window(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api, lookback_days=730)

    spans = [(c["end_ts"] - c["start_ts"]) / 86400 for c in api.calls]
    assert all(s <= SIMPLEFIN_MAX_WINDOW_DAYS for s in spans)
    assert sum(spans) == 730
    # Newest first and contiguous: each window ends where the next begins.
    for newer, older in zip(api.calls, api.calls[1:]):
        assert older["end_ts"] == newer["start_ts"]


def test_default_sync_is_one_request(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    assert len(api.calls) == 1


class _WindowedAPI:
    """Newest window: balance + recent tx. Older windows: per-call payloads."""
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get_accounts(self, start_ts=None, end_ts=None, pending=False, balances_only=False):
        self.calls.append((start_ts, end_ts))
        page = self.pages[len(self.calls) - 1]
        if isinstance(page, Exception):
            raise page
        return page


def test_older_windows_add_transactions_but_not_balances(session):
    recent = _payload([_bank_account(balance="500.00", txs=[
        _tx_on("T-new", _recent(5), "-10.00", "COFFEE")])])
    older = _payload([_bank_account(balance="99999.00", txs=[
        _tx_on("T-old", _recent(120), "-40.00", "BOOKS")])])
    api = _WindowedAPI([recent, older])

    result = sync_simplefin(session, api, lookback_days=2 * SIMPLEFIN_MAX_WINDOW_DAYS)

    assert result.errors == []
    acct = session.exec(select(SimpleFINAccountRow)).one()
    assert acct.balance == 500.00   # from the newest window only
    ids = {t.simplefin_id for t in session.exec(select(SimpleFINTransactionRow)).all()}
    assert ids == {"T-new", "T-old"}


def test_older_window_failure_keeps_recent_data(session):
    recent = _payload([_bank_account(txs=[_tx_on("T-new", _recent(5), "-10.00", "COFFEE")])])
    api = _WindowedAPI([recent, RuntimeError("boom"), _payload([])])

    result = sync_simplefin(session, api, lookback_days=3 * SIMPLEFIN_MAX_WINDOW_DAYS)

    assert len(api.calls) == 2      # stops at the first failing window
    assert any(e.startswith("older history:") for e in result.errors)
    assert session.exec(select(SimpleFINTransactionRow)).one().simplefin_id == "T-new"
    assert result.snapshots_taken == 1


def test_errlist_surfaced(session):
    payload = _payload([_bank_account()])
    payload["errlist"] = [{"code": "con.auth", "msg": "Citi needs re-authentication"}]
    result = sync_simplefin(session, FakeSimpleFINAPI(payload))
    assert "SimpleFIN error: Citi needs re-authentication (con.auth)" in result.errors


def test_same_bridge_notice_from_every_window_is_reported_once(session):
    """A deep sync asks the bridge once per window and it repeats the same
    connection notice each time; that's one thing to fix, not several."""
    pages = []
    for days, tx in ((5, "T-new"), (70, "T-mid"), (120, "T-old")):
        page = _payload([_bank_account(txs=[_tx_on(tx, _recent(days), "-10.00", "COFFEE")])])
        page["errlist"] = [{"code": "con.auth", "msg": "Connection to Store Card may need attention."}]
        pages.append(page)

    result = sync_simplefin(session, _WindowedAPI(pages), lookback_days=3 * SIMPLEFIN_MAX_WINDOW_DAYS)

    assert result.errors == ["SimpleFIN error: Connection to Store Card may need attention. (con.auth)"]
    assert result.history_complete


def test_soft_bridge_error_does_not_skip_older_windows(session):
    """One connection needing re-auth must not cost every account its
    history (and must not read as a complete deep sync)."""
    recent = _payload([_bank_account(txs=[_tx_on("T-new", _recent(5), "-10.00", "COFFEE")])])
    recent["errlist"] = [{"code": "con.auth", "msg": "Citi needs re-authentication"}]
    older = _payload([_bank_account(txs=[_tx_on("T-old", _recent(120), "-40.00", "BOOKS")])])
    api = _WindowedAPI([recent, older])

    result = sync_simplefin(session, api, lookback_days=2 * SIMPLEFIN_MAX_WINDOW_DAYS)

    assert len(api.calls) == 2
    assert result.history_complete
    ids = {t.simplefin_id for t in session.exec(select(SimpleFINTransactionRow)).all()}
    assert ids == {"T-new", "T-old"}


def test_failed_older_window_marks_history_incomplete(session):
    recent = _payload([_bank_account()])
    api = _WindowedAPI([recent, TimeoutError("slow bridge")])
    result = sync_simplefin(session, api, lookback_days=2 * SIMPLEFIN_MAX_WINDOW_DAYS)
    assert not result.history_complete
    assert result.accounts_upserted == 1


def test_snapshot_records_balance_as_of(session):
    api = FakeSimpleFINAPI(_payload([_bank_account()]))
    sync_simplefin(session, api)
    snap = session.exec(select(SimpleFINSnapshotRow)).one()
    assert snap.balance_as_of is not None
