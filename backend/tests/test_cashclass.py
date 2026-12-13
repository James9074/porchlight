"""Rule-based cash-flow classification + GET /api/cashflow/net.

Every fixture date is derived from `today_local()` — never a literal. The
code under test compares against rolling windows, so hardcoded dates pass
at first and break silently months later.
"""
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, FlowRuleRow, PairRejectionRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINSnapshotRow, SimpleFINTransactionRow,
)
from backend.app.engine import cashclass as cc
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    for model in (SimpleFINSnapshotRow, SimpleFINTransactionRow,
                  SimpleFINAccountRow, ActivityRow, PositionRow,
                  SnapshotRow, AccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


# ---------------------------------------------------------------- helpers
def _first_of_month(offset_months: int = 0) -> date:
    """First day of the month `offset_months` before the current one."""
    t = today_local()
    y, m = t.year, t.month - offset_months
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _month_end(d: date) -> date:
    y = d.year + (1 if d.month == 12 else 0)
    m = 1 if d.month == 12 else d.month + 1
    return date(y, m, 1) - timedelta(days=1)


_seq = {"n": 0}


def _uid() -> str:
    _seq["n"] += 1
    return f"u{_seq['n']}"


def _brokerage(session, name="Brokerage", type_="taxable") -> AccountRow:
    a = AccountRow(snaptrade_id=f"acct-{_uid()}", name=name, total=0.0, type=type_)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _sf_account(session, name, kind="bank", *, org=None, archived=False,
                balance=0.0) -> SimpleFINAccountRow:
    a = SimpleFINAccountRow(
        simplefin_id=f"sf-{_uid()}", name=name, org_name=org or name,
        kind=kind, archived=archived, balance=balance,
    )
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _act(session, account, *, amount, type_, when, description="",
         symbol=None, pair=None) -> ActivityRow:
    a = ActivityRow(
        snaptrade_id=f"act-{_uid()}", account_id=account.id, trade_date=when,
        type=type_, amount=amount, description=description, symbol=symbol,
        transfer_pair_id=pair,
    )
    session.add(a)
    session.commit()
    return a


def _sf_tx(session, account, *, amount, when, description="",
           category=None, pair=None) -> SimpleFINTransactionRow:
    # Noon UTC — what SimpleFIN actually emits, and timezone-safe.
    t = SimpleFINTransactionRow(
        simplefin_id=f"sf-tx-{_uid()}", account_id=account.id,
        posted=datetime.combine(when, time(12, 0), tzinfo=timezone.utc),
        amount=amount, description=description, category=category,
        transfer_pair_id=pair,
    )
    session.add(t)
    session.commit()
    return t


def _net(client, month_offset=1) -> dict:
    """Fetch /api/cashflow/net for a whole (finished) calendar month."""
    s = _first_of_month(month_offset)
    r = client.get(f"/api/cashflow/net?start={s}&end={_month_end(s)}")
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------- unit: patterns
def test_cc_pattern_matches_real_descriptions():
    """Strings as banks write them. Each one could break
    a different consumer."""
    assert cc.cc_payment_issuer("DIRECT DEBIT CITI CARD PAYMENT (Cash)") == "citi"
    assert cc.cc_payment_issuer("CITI CARD ONLINE DES:PAYMENT ID:XXXXX") == "citi"
    assert cc.cc_payment_issuer("DIRECT DEBIT CHASE CREDIT CRD AUTOPAY (Cash)") == "chase"
    # A trailing `\b` would fail here: "_" after STORECRD is a word char.
    assert cc.cc_payment_issuer("DIRECT DEBIT AMZ_STORECRD_PMT (Cash)") == "amazon"
    assert cc.cc_payment_issuer("DIRECT DEBIT AMERICAN EXPRESS PAYMENT") == "americanexpress"
    # "_" is a word character: no boundary follows "STORECRD".
    assert cc.cc_payment_issuer("AMZ_STORECRD_PMT") == "amazon"
    assert cc.cc_payment_issuer("WHOLE FOODS MARKET") is None


def test_income_pattern_matches_both_real_payroll_formats():
    """Two real formats, each of which defeats a different word boundary:
    `DES:PAYROLL123` (digit follows, so a trailing `\\b` fails) and
    `ACMECO_PAYROLL123` (embedded mid-token, so a leading `\\b` fails).
    """
    assert cc.INCOME_RE.search("ACME CORP DES:PAYROLL123 ID:0000001")
    assert cc.INCOME_RE.search("DIRECT DEPOSIT ACMECO_PAYROLL123 (Cash)")
    # "DIRECT DEPOSIT" alone must NOT read as income — it's the delivery
    # mechanism, and a brokerage-to-brokerage transfer uses it too.
    assert not cc.INCOME_RE.search("DIRECT DEPOSIT Schwab BrkP0000001A1 (Cash)")


def test_tracked_tokens_ignore_archived_and_non_cards(session):
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_account(session, "Old Chase", "credit_card", org="Chase Bank", archived=True)
    _sf_account(session, "Checking", "bank", org="Bank of America")
    tokens = cc.tracked_card_tokens(
        session.exec(select(SimpleFINAccountRow)).all()
    )
    assert "citi" in tokens
    # Archived card: its charges are excluded, so its payment must go back
    # to being a spending proxy or the money disappears entirely.
    assert "chase" not in tokens
    # A bank account named "Bank of America" must not make a BofA *card*
    # look tracked.
    assert "bankofamerica" not in tokens
    assert citi.id is not None


# ------------------------------------------------- card payments from checking
def test_bank_cc_payment_is_transfer_without_any_pairing(session, client):
    """A card payment made from checking must not count as spending when we
    hold that card's charges, even when `transfer_pair_id` is NULL because
    the windowed matcher doesn't reach old rows.
    """
    m = _first_of_month(1)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    # The payment out of checking, deliberately UNPAIRED.
    _sf_tx(session, checking, amount=-15000.00, when=m + timedelta(days=22),
           description="CITI CARD ONLINE DES:PAYMENT ID:XXXXX")
    # That month's actual card charges.
    _sf_tx(session, citi, amount=-3000.00, when=m + timedelta(days=21),
           description="LAKESIDE LODGE SPRINGFIELD IL")
    _sf_tx(session, citi, amount=-1200.00, when=m + timedelta(days=4),
           description="LAKESIDE LODGE SPRINGFIELD IL")

    body = _net(client)
    # Spending is the charges only — 3000.00 + 1200.00 — not the payment.
    assert abs(body["spending"] + 4200.00) < 0.01
    assert abs(body["net"] + 4200.00) < 0.01


def test_untracked_card_payment_still_counts_as_spending(session, client):
    """The mirror case: if the card is NOT connected, its payment is the
    only evidence of that spending, so it must still count."""
    m = _first_of_month(1)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    _sf_tx(session, checking, amount=-2700.00, when=m + timedelta(days=3),
           description="BANK OF AMERICA CREDIT CARD Bill Payment")
    body = _net(client)
    assert abs(body["spending"] + 2700.00) < 0.01
    buckets = {
        b["key"]: b["amount"]
        for g in body["groups"] if g["flow"] == "spending" for b in g["buckets"]
    }
    assert "cc_payment_untracked" in buckets


# --------------------------------------------------- trades net to zero
def test_sweep_sale_funding_a_buy_nets_zero(session, client):
    """A SPAXX redemption funding a VTI purchase must not move net — with
    no matcher involved, so mismatched amounts/dates can't break it."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=11000.00, type_="SELL", when=m + timedelta(days=5),
         description="REDEMPTION FROM CORE ACCOUNT FIDELITY GOVERNMENT",
         symbol="SPAXX")
    _act(session, acct, amount=-11000.00, type_="BUY", when=m + timedelta(days=6),
         description="PURCHASE INTO CORE ACCOUNT", symbol="VTI")
    body = _net(client)
    assert abs(body["net"]) < 0.01
    assert abs(body["spending"]) < 0.01
    assert abs(body["income"]) < 0.01


def test_payroll_into_brokerage_is_income(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=10000.00, type_="CONTRIBUTION",
         when=m + timedelta(days=14),
         description="DIRECT DEPOSIT ACMECO_PAYROLL124 (Cash)")
    body = _net(client)
    assert abs(body["income"] - 10000.00) < 0.01
    assert abs(body["net"] - 10000.00) < 0.01


def test_direct_deposit_from_another_brokerage_is_a_transfer(session, client):
    """"DIRECT DEPOSIT" is the mechanism, not the source. An arrival
    from another brokerage is the user's own money moving, and matching on
    `direct dep` booked the whole thing as earnings."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=100000.0, type_="CONTRIBUTION",
         when=m + timedelta(days=10),
         description="DIRECT DEPOSIT Schwab BrkP0000001A1 (Cash)")
    body = _net(client)
    assert abs(body["income"]) < 0.01
    assert abs(body["net"]) < 0.01
    # Recognized as a transfer, so it doesn't widen the bracket either.
    assert abs(body["net_if_unclassified_income"]) < 0.01


def test_opaque_brokerage_inflow_lands_in_the_bracket(session, client):
    """An inflow we genuinely can't place must widen the reported range
    rather than be guessed into income."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=8500.0, type_="CONTRIBUTION",
         when=m + timedelta(days=10), description="DEPOSIT 0AB00 REF 00001")
    body = _net(client)
    assert abs(body["income"]) < 0.01
    assert abs(body["net"]) < 0.01
    assert abs(body["net_if_unclassified_income"] - 8500.0) < 0.01
    assert body["warnings"]


# ------------------------------------- card credits are never income
def test_card_payment_received_is_never_income(session, client):
    """The flattering failure mode: a +$6,400 'ONLINE PAYMENT, THANK
    YOU' on the card side must not read as a paycheck."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    # The charges it pays are in the feed (the month before), so none of it
    # is pre-feed spending.
    _sf_tx(session, citi, amount=-6400.00, when=m - timedelta(days=20),
           description="FURNITURE BARN")
    _sf_tx(session, citi, amount=6400.00, when=m + timedelta(days=2),
           description="ONLINE PAYMENT, THANK YOU")
    body = _net(client)
    assert abs(body["income"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_bare_merchant_card_credit_is_not_income_and_nets_zero(session, client):
    """A card credit carrying only a merchant name is *probably* a refund, but
    it is not identifiable as one, so it nets zero and joins the bracket.

    The deliberate trade-off: this leaves spending overstated by the refund
    (tens of dollars) rather than risking a missed bill payment being
    subtracted from spending (thousands). Explicit refunds — tested
    separately — still offset properly.
    """
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-500.0, when=m + timedelta(days=3),
           description="LAMPWORKS 00042 PORTLAND OR")
    _sf_tx(session, citi, amount=60.00, when=m + timedelta(days=9),
           description="AIRLINE.EXAMPLE DENVER CO")
    body = _net(client)
    assert abs(body["income"]) < 0.01
    assert abs(body["spending"] + 500.0) < 0.01
    # Visible as an upper bound rather than silently applied.
    assert abs(body["net_if_unclassified_income"] - (body["net"] + 60.00)) < 0.01


# ------------------------------------------------ archived accounts
def test_archived_simplefin_account_excluded_from_spending(session, client):
    """Archiving a duplicate account must actually remove its charges.

    A spending aggregation that ignores `archived` lets a duplicate
    connection double-count every charge.
    """
    m = _first_of_month(1)
    live = _sf_account(session, "Acme Store Card", "credit_card",
                       org="Acme Bank")
    dup = _sf_account(session, "Acme Store Card", "credit_card",
                      org="Other Bank", archived=True)
    for acct in (live, dup):
        _sf_tx(session, acct, amount=-100.00, when=m + timedelta(days=17),
               description="AMAZON MARKETPLACE WA")
    body = _net(client)
    assert abs(body["spending"] + 100.00) < 0.01


# ------------------------------------------------------- invariants
def test_net_equals_sum_of_row_net_amounts(session, client):
    """`counted_total` is summed independently of the group roll-up, so a
    classification that lands in two buckets (or none) shows up here."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _act(session, acct, amount=9000.00, type_="CONTRIBUTION", when=m + timedelta(days=14),
         description="DIRECT DEPOSIT ACMECO_PAYROLL123 (Cash)")
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL", when=m + timedelta(days=5),
         description="DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    _act(session, acct, amount=4000.00, type_="SELL", when=m + timedelta(days=5),
         description="REDEMPTION FROM CORE ACCOUNT", symbol="SPAXX")
    _act(session, acct, amount=-6400.00, type_="WITHDRAWAL", when=m + timedelta(days=6),
         description="DIRECT DEBIT CITI CARD PAYMENT (Cash)")
    # Card charge on day 2, i.e. at/before the day-6 payment — so we really
    # do hold this card's charges and the payment is safely a transfer.
    _sf_tx(session, citi, amount=-1500.0, when=m + timedelta(days=2),
           description="WHOLE FOODS MARKET")
    _sf_tx(session, checking, amount=-90.0, when=m + timedelta(days=20),
           description="LAKE BROADBAND DES:INTERNET")

    body = _net(client)
    assert abs(body["counted_total"] - body["net"]) < 0.01
    # income 9000.00 − mortgage 4000.00 − groceries 1500 − internet 90
    assert abs(body["net"] - 3410.00) < 0.01
    # The Citi payment and the SPAXX redemption both net zero.
    assert abs(body["all_rows_total"] - body["counted_total"]
               - body["excluded_total"]) < 0.01


def test_monthly_series_sums_to_window_net(session, client):
    m = _first_of_month(2)
    acct = _brokerage(session)
    _act(session, acct, amount=5000.0, type_="CONTRIBUTION", when=m + timedelta(days=3),
         description="DIRECT DEPOSIT ACMECO_PAYROLL111 (Cash)")
    later = _first_of_month(1)
    _act(session, acct, amount=-800.0, type_="WITHDRAWAL", when=later + timedelta(days=3),
         description="DIRECT DEBIT ACMEINSURANCEBILL PAY")
    r = client.get(f"/api/cashflow/net?start={m}&end={_month_end(later)}")
    assert r.status_code == 200
    body = r.json()
    assert abs(sum(p["net"] for p in body["monthly"]) - body["net"]) < 0.01
    assert len(body["monthly"]) == 2


def test_unsynced_month_reports_zero_rows_not_a_zero_net(session, client):
    """A month we hold nothing for still comes back as a period, so `net: 0`
    alone can't distinguish "broke even" from "never synced". `row_count` is
    what carries that difference, and the strip dims a month on it — if this
    field ever stops being emitted per period, ten unsynced months render as
    ten break-even months sitting on the zero line."""
    empty = _first_of_month(3)
    real = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-1200.0, type_="WITHDRAWAL", when=real + timedelta(days=4),
         description="DIRECT DEBIT ACMEINSURANCEBILL PAY")
    r = client.get(f"/api/cashflow/net?start={empty}&end={_month_end(real)}")
    assert r.status_code == 200, r.text
    body = r.json()
    by_month = {p["period_start"][:7]: p for p in body["monthly"]}
    assert len(by_month) == 3, "every month in the window gets a period"

    blank = by_month[str(empty)[:7]]
    assert blank["net"] == 0.0
    assert blank["row_count"] == 0, "an unsynced month must be distinguishable"

    lived = by_month[str(real)[:7]]
    assert lived["row_count"] == 1
    assert abs(lived["net"] + 1200.0) < 0.01


def test_current_month_flagged_partial(session, client):
    """Mid-month the income side is systematically short a paycheck, so the
    month must be labelled rather than silently compared."""
    m = _first_of_month(0)
    acct = _brokerage(session)
    _act(session, acct, amount=-100.0, type_="WITHDRAWAL", when=m,
         description="DIRECT DEBIT SOMETHING")
    r = client.get(f"/api/cashflow/net?start={m}&end={_month_end(m)}")
    assert r.status_code == 200
    body = r.json()
    assert body["monthly"][-1]["partial"] is True
    assert any("unfinished month" in w for w in body["warnings"])


def test_net_rejects_inverted_range(client):
    m = _first_of_month(1)
    r = client.get(f"/api/cashflow/net?start={_month_end(m)}&end={m}")
    assert r.status_code == 400


# ------------------------------------------ windowed rollover reporting
def test_excluded_rollovers_only_counts_pairs_in_range(session, client):
    """A month with no large activity of its own must not report its
    neighbour's rollover as excluded.
    """
    target = _first_of_month(2)
    neighbour = _first_of_month(1)
    a1 = _brokerage(session, "Brokerage", "taxable")
    a2 = _brokerage(session, "Rollover IRA", "traditional_ira")
    # A big rollover pair entirely inside the NEIGHBOUR month.
    _act(session, a1, amount=-90000.0, type_="WITHDRAWAL",
         when=neighbour + timedelta(days=10), description="TRANSFER OUT")
    _act(session, a2, amount=90000.0, type_="CONTRIBUTION",
         when=neighbour + timedelta(days=15), description="ROLLOVER IN")
    # A small ordinary outflow in the target month.
    _act(session, a1, amount=-100.0, type_="WITHDRAWAL",
         when=target + timedelta(days=5), description="DIRECT DEBIT SOMETHING")

    r = client.get(
        f"/api/cashflow/real-spending?start={target}&end={_month_end(target)}"
    )
    assert r.status_code == 200
    assert abs(r.json()["excluded_rollovers"]) < 0.01

    # And it IS reported for the month it actually happened in.
    r2 = client.get(
        f"/api/cashflow/real-spending?start={neighbour}&end={_month_end(neighbour)}"
    )
    assert abs(r2.json()["excluded_rollovers"] - 90000.0) < 0.01


# ------------------------------------------------ duplicate detection
def test_duplicate_accounts_detected(session, client):
    m = _first_of_month(1)
    a = _sf_account(session, "Acme Store Card", "credit_card", org="Acme Bank")
    b = _sf_account(session, "Acme Store Card", "credit_card", org="Other Bank")
    for acct in (a, b):
        _sf_tx(session, acct, amount=-100.00, when=m + timedelta(days=17),
               description="AMAZON MARKETPLACE WA")
        _sf_tx(session, acct, amount=-12.00, when=m + timedelta(days=8),
               description="SPARE PARTS WA")
    # A genuinely distinct account must not be grouped in.
    _sf_account(session, "Everyday Checking", "bank", org="Bank of America")

    r = client.get("/api/simplefin/duplicates")
    assert r.status_code == 200
    groups = r.json()
    assert len(groups) == 1
    g = groups[0]
    assert g["name"] == "Acme Store Card"
    assert len(g["accounts"]) == 2
    assert g["suggested_keep"] in (a.id, b.id)
    assert len(g["suggested_archive"]) == 1
    dupe = [m_ for m_ in g["accounts"] if not m_["is_canonical"]][0]
    assert dupe["overlap_with_canonical"] == 2
    assert dupe["unique_to_this"] == 0


def test_no_duplicates_when_accounts_differ(session, client):
    _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    r = client.get("/api/simplefin/duplicates")
    assert r.json() == []


# --------------------------------------- pairing backfill reachability
def test_pairing_backfill_reaches_rows_outside_the_live_window(session, client):
    """`pair_transfers` is windowed to 90 days for runtime; the backfill
    endpoint must be able to go back further, or an old missed pair stays
    permanently unreachable."""
    from backend.app.engine.simplefin_sync import pair_transfers

    old = today_local() - timedelta(days=200)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, checking, amount=-500.0, when=old, description="CITI AUTOPAY")
    _sf_tx(session, citi, amount=500.0, when=old + timedelta(days=1),
           description="AUTOPAY THANK YOU")

    # The live, windowed call cannot see them.
    assert pair_transfers(session, window_days=90) == 0
    # The unbounded pass can.
    assert pair_transfers(session, window_days=None) == 1


def test_negative_plain_transfer_still_counts_as_spending(session, client):
    """`TRANSFER` sits in both JOURNALED_TYPES and the old spending
    whitelist. If the journal branch claims it, real money leaving the
    brokerage silently stops counting."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-3200.0, type_="TRANSFER", when=m + timedelta(days=8),
         description="DIRECT DEBIT ACMEINSURANCEBILL PAY")
    body = _net(client)
    assert abs(body["spending"] + 3200.0) < 0.01


def test_internal_journal_out_is_a_transfer(session, client):
    """JOURNALED is the genuine internal-move type and must net zero."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-5000.0, type_="JOURNALED", when=m + timedelta(days=8),
         description="JOURNALED AUTO JOURNAL 1 TO 2 VS Z00-000000-1")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_payment_before_a_cards_data_floor_counts_as_spending(session, client):
    """The dangerous case: a card is connected NOW, so its issuer looks
    tracked, but SimpleFIN caps history at 90 days so we hold none of its
    charges for older months. Excluding those old payments would understate
    spending with nothing to offset it — the flattering direction.
    """
    old = _first_of_month(3)
    recent = _first_of_month(1)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    chase = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    # The card's data only begins in the recent month.
    _sf_tx(session, chase, amount=-369.0, when=recent + timedelta(days=4),
           description="TOY STORE SPRINGFIELD IL")
    # A payment in the OLD month, before any charge data exists.
    _sf_tx(session, checking, amount=-8000.00, when=old + timedelta(days=17),
           description="CHASE CREDIT CRD AUTOPAY")

    old_body = client.get(
        f"/api/cashflow/net?start={old}&end={_month_end(old)}"
    ).json()
    # Counted as a proxy, because we hold no Chase charges that far back.
    assert abs(old_body["spending"] + 8000.00) < 0.01

    # In the recent month the charges DO exist, so a payment there would be
    # excluded — verified by the tracked-issuer test below.
    recent_body = client.get(
        f"/api/cashflow/net?start={recent}&end={_month_end(recent)}"
    ).json()
    assert abs(recent_body["spending"] + 369.0) < 0.01


def test_payment_on_or_after_data_floor_is_a_transfer(session, client):
    m = _first_of_month(1)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    chase = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    _sf_tx(session, chase, amount=-369.0, when=m + timedelta(days=2),
           description="TOY STORE SPRINGFIELD IL")
    _sf_tx(session, checking, amount=-8000.00, when=m + timedelta(days=17),
           description="CHASE CREDIT CRD AUTOPAY")
    body = _net(client)
    # Only the charge counts; the payment is a transfer.
    assert abs(body["spending"] + 369.0) < 0.01


def test_org_token_does_not_leak_across_similar_names(session):
    """'Citizens Bank' normalizes to 'citizensbank', which contains the bare
    substring 'citi'. Word-boundary matching on the raw name prevents a
    Citi card looking connected when it isn't."""
    _sf_account(session, "Citizens Everyday", "credit_card", org="Citizens Bank")
    tracked = cc.tracked_card_tokens(
        session.exec(select(SimpleFINAccountRow)).all(),
        {a.id: _first_of_month(6) for a in session.exec(select(SimpleFINAccountRow)).all()},
    )
    assert not tracked.is_tracked("citi", today_local())


def test_connected_card_with_no_transactions_is_not_tracked(session):
    """Connected but empty: we hold none of its charges, so its payments must
    still count as spending."""
    _sf_account(session, "Brand New Card", "credit_card", org="Citibank")
    tracked = cc.tracked_card_tokens(
        session.exec(select(SimpleFINAccountRow)).all(), {}
    )
    assert not tracked.is_tracked("citi", today_local())


def test_fee_reversal_does_not_charge_twice(session, client):
    """A positive FEE row is a reversal; forcing it negative charged it
    twice instead of cancelling."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-50.0, type_="FEE", when=m + timedelta(days=3),
         description="ADVISORY FEE")
    _act(session, acct, amount=50.0, type_="FEE", when=m + timedelta(days=9),
         description="ADVISORY FEE REVERSAL")
    body = _net(client)
    assert abs(body["fees"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_brokerage_wire_to_own_bank_is_a_transfer(session, client):
    """Money moved from the brokerage to the user's own checking is not
    spending — it gets counted when it's actually spent from checking."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-60000.0, type_="WITHDRAWAL",
         when=m + timedelta(days=8), description="WIRE TRANSFER TO BANK (Cash)")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_excluded_cross_counts_the_payment_once(session, client):
    """Both legs of a card payment are excluded, but the transparency figure
    must report the payment once, not twice."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-100.0, when=m + timedelta(days=1),
           description="WHOLE FOODS MARKET")
    _act(session, acct, amount=-6400.00, type_="WITHDRAWAL",
         when=m + timedelta(days=6),
         description="DIRECT DEBIT CITI CARD PAYMENT (Cash)")
    _sf_tx(session, citi, amount=6400.00, when=m + timedelta(days=8),
           description="ONLINE PAYMENT, THANK YOU")
    r = client.get(
        f"/api/cashflow/real-spending?start={m}&end={_month_end(m)}"
    ).json()
    assert abs(r["excluded_cross_source_cc_payments"] - 6400.00) < 0.01


def test_unknown_brokerage_outflow_type_is_not_counted_as_spending(session, client):
    """An outflow of a type we've never seen shouldn't inflate spending on
    the strength of an unrecognized type; it belongs in the bracket."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-777.0, type_="SOME_NEW_TYPE",
         when=m + timedelta(days=4), description="MYSTERY OUTFLOW")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net_if_unclassified_spending"] + 777.0) < 0.01


def test_unrecognized_card_credit_nets_zero_not_negative_spending(session, client):
    """An unidentifiable card credit must not be booked as a refund.

    Payments and refunds differ by orders of magnitude: a missed $6,400
    payment treated as a refund would SUBTRACT that from spending, which is
    far worse than ignoring it. A missed $60 refund merely leaves spending
    slightly overstated. Net zero + bracket is the safe middle.
    """
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-2000.0, when=m + timedelta(days=2),
           description="LAMPWORKS 00042 PORTLAND OR")
    _sf_tx(session, citi, amount=6400.00, when=m + timedelta(days=9),
           description="PYMT 0000001 XFER")
    body = _net(client)
    # Spending is the charge alone — the mystery credit did not reduce it.
    assert abs(body["spending"] + 2000.0) < 0.01
    assert abs(body["income"]) < 0.01
    assert body["warnings"]


def test_explicit_card_refund_still_offsets_spending(session, client):
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-500.0, when=m + timedelta(days=2),
           description="LAMPWORKS 00042 PORTLAND OR")
    _sf_tx(session, citi, amount=120.0, when=m + timedelta(days=9),
           description="LAMPWORKS 00042 REFUND")
    body = _net(client)
    assert abs(body["spending"] + 380.0) < 0.01


def test_drawdown_counters_ignore_paired_and_journal_legs(session, client):
    """moved_from/into_investments describe money crossing the household
    boundary. Both legs of an internal pair sit inside the brokerage, so
    counting them inflated both directions at once."""
    m = _first_of_month(1)
    a1 = _brokerage(session, "Brokerage")
    a2 = _brokerage(session, "Roth IRA", "roth_ira")
    _act(session, a1, amount=-9000.0, type_="JOURNALED", when=m + timedelta(days=4),
         description="JOURNALED AUTO JOURNAL 1 TO 2", pair="INTXFR-abc123")
    _act(session, a2, amount=9000.0, type_="JOURNALED", when=m + timedelta(days=4),
         description="JOURNALED AUTO JOURNAL 1 TO 2", pair="INTXFR-abc123")
    body = _net(client)
    assert abs(body["moved_from_investments"]) < 0.01
    assert abs(body["moved_into_investments"]) < 0.01


def test_in_kind_share_transfer_is_not_spending(session, client):
    """An ACATS in-kind transfer moves shares, not cash, but `amount` is
    filled in at market value. Counting it would book phantom spending
    on the outbound leg."""
    m = _first_of_month(1)
    a1 = _brokerage(session, "Brokerage")
    a2 = _brokerage(session, "Roth IRA", "roth_ira")
    _act(session, a1, amount=-200000.00, type_="TRANSFER", when=m + timedelta(days=6),
         description="TRANSFERRED TO VS Z00", symbol="VTI")
    _act(session, a2, amount=200000.00, type_="TRANSFER", when=m + timedelta(days=6),
         description="TRANSFERRED FROM VS Z00", symbol="VTI")
    # Units make it unambiguously an in-kind share movement.
    for row in session.exec(select(ActivityRow)).all():
        row.units = 1000.0
        session.add(row)
    session.commit()
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_cash_transfer_without_symbol_still_counts(session, client):
    """The mirror: a cash TRANSFER out (no symbol/units) is real spending."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-2800.00, type_="TRANSFER", when=m + timedelta(days=6),
         description="DIRECT DEBIT ACMEINSURANCEBILL PAY")
    body = _net(client)
    assert abs(body["spending"] + 2800.00) < 0.01


def test_merchant_autopay_is_not_relabelled_as_a_transfer():
    """Widening the CC-payment category rule with a bare `autopay` pulled
    ordinary bills out of their spending category and out of subscription
    detection."""
    import re as _re
    from backend.app.engine.categorize import DEFAULT_RULES, categorize_text
    compiled = [(_re.compile(p, _re.I), c)
                for _, p, c in sorted(DEFAULT_RULES, key=lambda r: r[0])]
    assert categorize_text("SPECTRUM AUTOPAY", compiled, direction="out") == "utilities"
    assert categorize_text("GEICO AUTOPAY PAYMENT", compiled,
                           direction="out") == "insurance"
    # Issuer-named payments are still transfers.
    assert categorize_text("CITI CARD ONLINE DES:PAYMENT", compiled,
                           direction="out") == "transfer"


def test_simplefin_pair_can_be_undone(session, client):
    """`pairing/backfill` can pair across all history, so a mis-pair on the
    bank/card side must be reversible without hand-editing the database."""
    m = _first_of_month(1)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, checking, amount=-500.0, when=m + timedelta(days=3),
           description="SOMETHING", pair="SFXFR-deadbeef")
    _sf_tx(session, citi, amount=500.0, when=m + timedelta(days=4),
           description="SOMETHING ELSE", pair="SFXFR-deadbeef")
    r = client.delete("/api/simplefin/pair/SFXFR-deadbeef")
    assert r.status_code == 204
    rows = session.exec(select(SimpleFINTransactionRow)).all()
    for row in rows:
        session.refresh(row)
    assert all(row.transfer_pair_id is None for row in rows)
    # Unknown pair id is a 404, not a silent no-op.
    assert client.delete("/api/simplefin/pair/SFXFR-nope").status_code == 404


def test_undone_simplefin_pair_is_not_re_paired(session, client):
    """The undo has to survive the next sync: the pairers select every
    unpaired row and would find the same two legs again."""
    from backend.app.engine.pairing import pair_all
    from backend.app.engine.simplefin_sync import pair_transfers

    d = today_local() - timedelta(days=10)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    out = _sf_tx(session, checking, amount=-500.0, when=d,
                 description="Online Banking payment to CRD 1111")
    back = _sf_tx(session, citi, amount=500.0, when=d + timedelta(days=1),
                  description="ONLINE PAYMENT, THANK YOU")
    assert pair_transfers(session, window_days=None) == 1
    pair_id = session.get(SimpleFINTransactionRow, out.id).transfer_pair_id

    assert client.delete(f"/api/simplefin/pair/{pair_id}").status_code == 204
    assert pair_transfers(session, window_days=90) == 0
    assert pair_transfers(session, window_days=None) == 0
    pair_all(session)
    session.expire_all()
    for row_id in (out.id, back.id):
        assert session.get(SimpleFINTransactionRow, row_id).transfer_pair_id is None
    assert len(session.exec(select(PairRejectionRow).where(
        PairRejectionRow.pair_id == pair_id)).all()) == 1


def test_undoing_a_wrong_pair_frees_each_leg_for_its_right_match(session, client):
    """The undo rejects the *combination*, not the rows. A generic bank
    payment mis-paired with the closer of two same-amount card credits must
    pair with the other card once the wrong pair is undone — blocking the
    rows instead left it counted as bank_debit spending for good."""
    from backend.app.engine.simplefin_sync import pair_transfers

    d = today_local() - timedelta(days=10)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    chase = _sf_account(session, "Chase Sapphire", "credit_card", org="Chase")
    pay = _sf_tx(session, checking, amount=-800.00, when=d,
                 description="Online Banking payment to CRD 1111")
    wrong = _sf_tx(session, citi, amount=800.00, when=d,
                   description="ONLINE PAYMENT, THANK YOU")
    right = _sf_tx(session, chase, amount=800.00, when=d + timedelta(days=2),
                   description="AUTOMATIC PAYMENT - THANK")
    assert pair_transfers(session, window_days=None) == 1
    pair_id = session.get(SimpleFINTransactionRow, pay.id).transfer_pair_id
    assert session.get(SimpleFINTransactionRow, wrong.id).transfer_pair_id == pair_id

    assert client.delete(f"/api/simplefin/pair/{pair_id}").status_code == 204
    assert pair_transfers(session, window_days=None) == 1
    session.expire_all()
    new_id = session.get(SimpleFINTransactionRow, pay.id).transfer_pair_id
    assert new_id is not None and new_id != pair_id
    assert session.get(SimpleFINTransactionRow, right.id).transfer_pair_id == new_id
    assert session.get(SimpleFINTransactionRow, wrong.id).transfer_pair_id is None


def test_undone_card_credit_can_still_pair_across_sources(session, client):
    """A card autopay credit was mis-paired with an unrelated
    bank debit while its real payer was a brokerage debit. Undoing the bad
    pair must leave the card credit free for the cross-source pass."""
    from backend.app.engine.pairing import pair_all
    from backend.app.engine.simplefin_sync import pair_transfers

    d = today_local() - timedelta(days=10)
    acct = _brokerage(session)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    chase = _sf_account(session, "Everyday Visa", "credit_card", org="Chase")
    bank = _sf_tx(session, checking, amount=-20.00, when=d,
                  description="Online Banking payment to CRD 1111")
    card = _sf_tx(session, chase, amount=20.00, when=d,
                  description="AUTOMATIC PAYMENT - THANK")
    fid = _act(session, acct, amount=-20.00, type_="WITHDRAWAL", when=d,
               description="DIRECT DEBIT CHASE CREDIT CRD AUTOPAY")
    assert pair_transfers(session, window_days=None) == 1
    pair_id = session.get(SimpleFINTransactionRow, card.id).transfer_pair_id

    assert client.delete(f"/api/simplefin/pair/{pair_id}").status_code == 204
    assert pair_transfers(session, window_days=None) == 0
    assert pair_all(session).cross_source_paired == 1
    session.expire_all()
    txfr = session.get(ActivityRow, fid.id).transfer_pair_id
    assert txfr is not None
    assert session.get(SimpleFINTransactionRow, card.id).transfer_pair_id == txfr
    assert session.get(SimpleFINTransactionRow, bank.id).transfer_pair_id is None


@pytest.mark.parametrize("route", ["simplefin", "activities"])
def test_undoing_cross_source_pair_clears_both_legs(session, client, route):
    """A TXFR- id from `pair_cross_source_cc_payments` sits on one brokerage
    and one SimpleFIN row. Undoing it from either side must clear both, or
    the other leg stays half-paired with no route that can clear it."""
    from backend.app.engine.pairing import pair_all

    d = today_local() - timedelta(days=10)
    acct = _brokerage(session)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    fid = _act(session, acct, amount=-800.00, type_="WITHDRAWAL", when=d,
               description="DIRECT DEBIT CITI CARD PAYMENT")
    card = _sf_tx(session, citi, amount=800.00, when=d + timedelta(days=1),
                  description="ONLINE PAYMENT, THANK YOU")
    assert pair_all(session).cross_source_paired == 1
    pair_id = session.get(ActivityRow, fid.id).transfer_pair_id
    assert pair_id.startswith("TXFR-")

    r = client.delete(f"/api/{route}/pair/{pair_id}")
    assert r.status_code == 204
    assert pair_all(session).cross_source_paired == 0
    session.expire_all()
    for row in (session.get(ActivityRow, fid.id),
                session.get(SimpleFINTransactionRow, card.id)):
        assert row.transfer_pair_id is None


def test_monthly_spending_never_negative(session, client):
    """`/api/burn-rate` averages the monthly series to size the runway, so a
    refund-heavy month must not report negative spending and inflate it."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-100.0, when=m + timedelta(days=3),
           description="LAMPWORKS 00042")
    _sf_tx(session, citi, amount=900.0, when=m + timedelta(days=9),
           description="LAMPWORKS 00042 REFUND")
    r = client.get(
        f"/api/cashflow/real-spending?start={m}&end={_month_end(m)}"
    ).json()
    assert all(p["total"] >= 0 for p in r["monthly"])


# ------------------------------------------------------- unified ledger
def _ledger(client, month_offset=1, **params):
    """GET /api/cashflow/ledger for one whole month; kwargs become query params."""
    s = _first_of_month(month_offset)
    q = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"/api/cashflow/ledger?start={s}&end={_month_end(s)}"
    if q:
        url += "&" + q
    r = client.get(url)
    assert r.status_code == 200, r.text
    return r.json()


def test_ledger_returns_rows_from_both_stores(session, client):
    """The first endpoint to unify the two stores — `/api/activities` is
    brokerage-only by construction, which is why a month of card spending was
    invisible next to one credit-card payment."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL", when=m + timedelta(days=5),
         description="DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    _sf_tx(session, citi, amount=-52.10, when=m + timedelta(days=8),
           description="WHOLE FOODS MARKET")
    body = _ledger(client)
    sources = {r["source"] for r in body["rows"]}
    assert sources == {"brokerage", "simplefin"}
    assert abs(body["spending"] + 4052.10) < 0.01


def test_ledger_flow_filter_never_changes_the_rollup(session, client):
    """Chips filter rows; they must not move the headline. Otherwise the
    number changes depending on what you're looking at."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=9000.00, type_="CONTRIBUTION", when=m + timedelta(days=14),
         description="DIRECT DEPOSIT ACMECO_PAYROLL123 (Cash)")
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL", when=m + timedelta(days=5),
         description="DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    _act(session, acct, amount=4000.00, type_="SELL", when=m + timedelta(days=5),
         description="REDEMPTION FROM CORE ACCOUNT", symbol="SPAXX")

    everything = _ledger(client)
    only_spending = _ledger(client, flows="spending")
    assert len(only_spending["rows"]) == 1
    assert abs(only_spending["net"] - everything["net"]) < 0.01
    assert abs(only_spending["income"] - 9000.00) < 0.01


def test_ledger_row_carries_both_raw_and_net_amount(session, client):
    """A trade shows its real amount on the row but contributes zero, so the
    ledger reads as a list of real events without the total lying."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=20000.00, type_="SELL", when=m + timedelta(days=6),
         description="REDEMPTION FROM CORE ACCOUNT", symbol="SPAXX")
    row = _ledger(client, flows="portfolio")["rows"][0]
    assert abs(row["amount"] - 20000.00) < 0.01
    assert abs(row["net_amount"]) < 0.01
    assert row["counts_toward_net"] is False
    assert row["flow_label"] == "Portfolio"


def test_ledger_rejects_unknown_flow_and_source(client):
    m = _first_of_month(1)
    base = f"/api/cashflow/ledger?start={m}&end={_month_end(m)}"
    assert client.get(base + "&flows=nonsense").status_code == 400
    assert client.get(base + "&source=nonsense").status_code == 400
    assert client.get(
        f"/api/cashflow/ledger?start={_month_end(m)}&end={m}"
    ).status_code == 400


def test_ledger_truncation_is_reported(session, client):
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    for i in range(5):
        _sf_tx(session, citi, amount=-10.0 - i, when=m + timedelta(days=3),
               description=f"MERCHANT {i}")
    body = _ledger(client, limit=2)
    assert body["truncated"] is True
    assert body["total_rows"] == 5
    assert len(body["rows"]) == 2


def test_ledger_account_filter_is_scoped_by_source(session, client):
    """The two stores number accounts independently, so a bare id is
    ambiguous — filtering to brokerage 1 must not drag in SimpleFIN 1."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL", when=m + timedelta(days=5),
         description="DIRECT DEBIT LAKESIDE MORTGAGE PMT")
    _sf_tx(session, citi, amount=-52.10, when=m + timedelta(days=8),
           description="WHOLE FOODS MARKET")

    brok = _ledger(client, account=f"brokerage:{acct.id}")
    assert {r["source"] for r in brok["rows"]} == {"brokerage"}
    sf = _ledger(client, account=f"simplefin:{citi.id}")
    assert {r["source"] for r in sf["rows"]} == {"simplefin"}

    base = f"/api/cashflow/ledger?start={m}&end={_month_end(m)}"
    # A bare id is no longer accepted, so the ambiguity can't be expressed.
    assert client.get(base + "&account=3").status_code == 400
    assert client.get(base + "&account=nope:1").status_code == 400
    assert client.get(base + "&account=brokerage:xyz").status_code == 400


def test_ledger_truncation_keeps_the_largest_rows_of_a_day(session, client):
    """Sorting with a `-abs(amount)` key under reverse=True flipped the
    tiebreak, so `limit` discarded the biggest transactions."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    for amt in (-10.0, -5000.0, -25.0, -900.0):
        _sf_tx(session, citi, amount=amt, when=m + timedelta(days=9),
               description=f"MERCHANT {abs(amt)}")
    body = _ledger(client, limit=2)
    kept = sorted(abs(r["amount"]) for r in body["rows"])
    assert kept == [900.0, 5000.0]


def test_net_reports_per_month_row_count_and_magnitudes(session, client):
    """`row_count` distinguishes "nothing synced" from "net was zero", and
    `gross_magnitude` keeps a balanced transfer month from reporting $0."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    a1 = _act(session, acct, amount=-9000.0, type_="JOURNALED",
              when=m + timedelta(days=4), description="JOURNAL OUT", pair="INTXFR-z1")
    a2 = _act(session, acct, amount=9000.0, type_="JOURNALED",
              when=m + timedelta(days=4), description="JOURNAL IN", pair="INTXFR-z1")
    assert a1.id and a2.id
    body = _net(client)
    assert body["monthly"][-1]["row_count"] == 2
    tg = next(g for g in body["groups"] if g["flow"] == "transfer")
    # Signed sum cancels to zero; the magnitude tells the real story.
    assert abs(tg["gross_amount"]) < 0.01
    assert abs(tg["gross_magnitude"] - 18000.0) < 0.01


def test_net_row_count_zero_for_an_empty_month(session, client):
    body = _net(client, month_offset=4)
    assert body["monthly"][-1]["row_count"] == 0
    assert abs(body["net"]) < 0.01


def test_duplicate_keeper_is_the_copy_still_updating(session, client):
    """After a re-link the old connection goes quiet. It may hold more
    history, and the live copy may even have been archived by mistake —
    the keeper must still be the one that's updating, or every new
    transaction is lost."""
    from datetime import datetime, timezone
    m = _first_of_month(3)
    dead = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    live = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    dead.balance_date = datetime(m.year, m.month, 20, tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    live.archived = True
    session.add(dead); session.add(live); session.commit()
    for d in range(1, 6):   # shared history
        for acct in (dead, live):
            _sf_tx(session, acct, amount=-10.0 * d, when=m + timedelta(days=d),
                   description=f"SHARED {d}")
    for d in range(6, 12):  # older history only the dead copy has
        _sf_tx(session, dead, amount=-1.0 * d, when=m - timedelta(days=d),
               description=f"OLD {d}")

    g = client.get("/api/simplefin/duplicates").json()[0]

    assert g["suggested_keep"] == live.id
    assert g["suggested_archive"] == [dead.id]


# ------------------------------------------ card tracking windows (issuer)
def _ledger_range(client, start, end) -> dict:
    r = client.get(f"/api/cashflow/ledger?start={start}&end={end}")
    assert r.status_code == 200, r.text
    return r.json()


def _row(body, description) -> dict:
    return next(r for r in body["rows"] if r["description"] == description)


def test_card_name_does_not_claim_another_issuer(session, client):
    """A Chase card named 'Discover More Visa' is a Chase card. Letting its
    name claim `discover` would make the Discover card look tracked from the
    Visa's first charge, and payments made before the Discover card's own
    charges exist would vanish as transfers."""
    visa_floor = _first_of_month(4) + timedelta(days=3)
    other_floor = _first_of_month(2) + timedelta(days=23)
    visa = _sf_account(session, "Discover More Visa (1111)",
                       "credit_card", org="Chase Bank")
    other = _sf_account(session, "Everyday Card", "credit_card",
                        org="Discover")
    _sf_tx(session, visa, amount=-40.0, when=visa_floor, description="WHOLE FOODS")
    _sf_tx(session, other, amount=-60.0, when=other_floor, description="CORNER SHOP")

    accts = session.exec(select(SimpleFINAccountRow)).all()
    tracked = cc.tracked_card_tokens(accts, {visa.id: visa_floor, other.id: other_floor})
    assert tracked.floors["discover"] == other_floor
    assert tracked.floors["chase"] == visa_floor

    acct = _brokerage(session)
    pay_on = visa_floor + timedelta(days=7)
    _act(session, acct, amount=-700.00, type_="WITHDRAWAL", when=pay_on,
         description="DIRECT DEBIT DISCOVER CARD PMT (Cash)")
    body = _ledger_range(client, pay_on, pay_on + timedelta(days=1))
    row = _row(body, "DIRECT DEBIT DISCOVER CARD PMT (Cash)")
    assert row["reason"] == "cc_payment_untracked:discover"
    assert abs(body["spending"] + 700.00) < 0.01


def test_issuer_falls_back_to_name_when_org_is_generic(session):
    """A blank or generic org must not lose issuer matching altogether."""
    _sf_account(session, "Discover Everyday Card", "credit_card",
                org="Online Banking")
    tracked = cc.tracked_card_tokens(session.exec(select(SimpleFINAccountRow)).all())
    assert "discover" in tracked


def test_card_feed_gone_quiet_stops_excluding_later_payments(session, client):
    """A card whose feed stopped still gets paid. The payment settling the
    last synced statement is a transfer; a later one pays charges we never
    received, so it is spending again — not excluded forever."""
    last_charge = today_local() - timedelta(days=120)
    card = _sf_account(session, "Everyday Card", "credit_card",
                        org="Discover", balance=-620.00)
    card.balance_date = datetime.combine(last_charge + timedelta(days=6),
                                          time(12, 0), tzinfo=timezone.utc)
    session.add(card)
    session.commit()
    _sf_tx(session, card, amount=-620.00, when=last_charge - timedelta(days=40),
           description="CORNER SHOP")
    _sf_tx(session, card, amount=-10.0, when=last_charge, description="CORNER SHOP")

    acct = _brokerage(session)
    settles = last_charge + timedelta(days=26)   # inside balance_date + 35d
    later = last_charge + timedelta(days=57)     # past it
    _act(session, acct, amount=-620.00, type_="WITHDRAWAL", when=settles,
         description="DIRECT DEBIT DISCOVER CARD PMT (Cash)")
    _act(session, acct, amount=-710.00, type_="WITHDRAWAL", when=later,
         description="DIRECT DEBIT DISCOVER CARD PMT (Cash) ")
    body = _ledger_range(client, settles, later)
    assert _row(body, "DIRECT DEBIT DISCOVER CARD PMT (Cash)")["flow"] == "transfer"
    late = _row(body, "DIRECT DEBIT DISCOVER CARD PMT (Cash) ")
    assert late["reason"] == "cc_payment_untracked:discover"
    assert abs(body["spending"] + 710.00) < 0.01


def test_paired_payment_before_the_cards_first_row_counts(session, client):
    """A TXFR pair does not skip the window check. A brokerage
    payment two days before the card's first row (the card's credit for it)
    pays a statement we hold none of: spending, like the unpaired payment.
    The card-side credit stays a transfer, and a later payment is paired."""
    first = today_local() - timedelta(days=60)
    citi = _sf_account(session, "Citi Double Cash", "credit_card", org="Citibank")
    acct = _brokerage(session)
    for when, amt, pid in ((first - timedelta(days=2), 3600.00, "TXFR-early"),
                           (first + timedelta(days=20), 3300.00, "TXFR-late")):
        _act(session, acct, amount=-amt, type_="WITHDRAWAL", when=when,
             description="DIRECT DEBIT CITI CARD PAYMENT (Cash)", pair=pid)
        _sf_tx(session, citi, amount=amt, when=when + timedelta(days=2),
               description="ONLINE PAYMENT, THANK YOU", pair=pid)
    # In-feed charges the later payment settles, so none of it is pre-feed.
    _sf_tx(session, citi, amount=-3300.00, when=first + timedelta(days=6),
           description="CORNER SHOP")

    lo, hi = first - timedelta(days=5), first + timedelta(days=25)
    body = _ledger_range(client, lo, hi)
    debits = {r["amount"]: r for r in body["rows"] if r["source"] == "brokerage"}
    assert debits[-3600.00]["reason"] == "cc_payment_untracked:citi"
    assert debits[-3300.00]["reason"] == "paired"
    credits = [r for r in body["rows"] if r["source"] == "simplefin" and r["amount"] > 0]
    assert credits and all(r["flow"] == "transfer" for r in credits)
    assert abs(body["spending"] + 3300.00 + 3600.00) < 0.01
    rs = client.get(f"/api/cashflow/real-spending?start={lo}&end={hi}").json()
    assert abs(rs["excluded_cross_source_cc_payments"] - 3300.00) < 0.01


def test_first_cycle_payment_of_in_feed_charges_is_not_double_counted(session, client):
    """A card's first payment equals, to the cent, the ten charges its feed
    starts with. A blanket statement-cycle lag on the window start would
    make it a spending proxy on top of those charges. A payment inside the card's
    window stays a transfer, whether paired or not."""
    first = today_local() - timedelta(days=60)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    travel = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    acct = _brokerage(session)
    for k, amt in enumerate((400.00, 25.00, 35.00, 60.00, 45.00, 20.00,
                             70.00, 30.00, 15.00, 40.00)):
        _sf_tx(session, travel, amount=-amt, when=first + timedelta(days=k % 6),
               description="STREAMLY PLUS")
    _sf_tx(session, travel, amount=740.00, when=first + timedelta(days=10),
           description="Payment Thank You - Web", pair="TXFR-travel")
    _act(session, acct, amount=-740.00, type_="WITHDRAWAL",
         when=first + timedelta(days=14),
         description="DIRECT DEBIT CHASE CREDIT CRD EPAY (Cash)", pair="TXFR-travel")
    _sf_tx(session, checking, amount=-25.00, when=first + timedelta(days=15),
           description="CHASE CREDIT CRD AUTOPAY")

    body = _ledger_range(client, first, first + timedelta(days=18))
    assert _row(body, "DIRECT DEBIT CHASE CREDIT CRD EPAY (Cash)")["reason"] == "paired"
    assert _row(body, "CHASE CREDIT CRD AUTOPAY")["reason"] == "cc_payment_tracked:chase"
    assert abs(body["spending"] + 740.00) < 0.01


def test_paired_payment_uses_its_own_cards_window(session, client):
    """Two cards of one issuer, with feeds that start weeks apart. The
    issuer's window is their union, so the older card's charges would vouch
    for a payment paired to the newer card's credit. The pair names the card:
    its own window decides, for a brokerage pair and a bank pair alike."""
    older_floor = today_local() - timedelta(days=80)
    travel_floor = today_local() - timedelta(days=40)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    older = _sf_account(session, "Everyday Visa", "credit_card", org="Chase Bank")
    travel = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    acct = _brokerage(session)
    _sf_tx(session, older, amount=-250.0, when=older_floor, description="WHOLE FOODS")
    pay_on = travel_floor - timedelta(days=4)
    _act(session, acct, amount=-900.0, type_="WITHDRAWAL", when=pay_on,
         description="DIRECT DEBIT CHASE CREDIT CRD EPAY (Cash)", pair="TXFR-d1")
    _sf_tx(session, travel, amount=900.0, when=travel_floor,
           description="Payment Thank You - Web", pair="TXFR-d1")
    _sf_tx(session, checking, amount=-430.0, when=pay_on,
           description="Online Banking payment to CRD 5555", pair="TXFR-d2")
    _sf_tx(session, travel, amount=430.0, when=travel_floor,
           description="Payment Thank You - Web", pair="TXFR-d2")
    # The same day, a payment paired to the older card's credit is covered.
    _act(session, acct, amount=-250.0, type_="WITHDRAWAL", when=pay_on,
         description="DIRECT DEBIT CHASE CREDIT CRD EPAY (Cash)", pair="TXFR-p1")
    _sf_tx(session, older, amount=250.0, when=pay_on + timedelta(days=1),
           description="Payment Thank You - Web", pair="TXFR-p1")

    body = _ledger_range(client, pay_on, travel_floor)
    reasons = {r["amount"]: r["reason"] for r in body["rows"] if r["amount"] < 0}
    assert reasons[-900.0] == "cc_payment_untracked:chase"
    assert reasons[-430.0] == "cc_payment_untracked:chase"
    assert reasons[-250.0] == "paired"
    assert abs(body["spending"] + 1330.0) < 0.01


def test_paired_payment_from_an_archived_bank_stays_excluded():
    """The archived guard comes before the card-window check on a paired leg:
    a bill payment from an excluded account must not leak into spending."""
    on = today_local() - timedelta(days=10)
    bank = SimpleNamespace(kind="bank", archived=True)
    tracked = cc.TrackedCards({"citi": on}, {"citi": [(on, None)]},
                              {7: (on, None)})
    tx = SimpleNamespace(amount=-2100.00, payee="", category=None,
                         description="Online Banking payment to CRD 1111",
                         transfer_pair_id="TXFR-x", pending=False, id=1)
    early = on - timedelta(days=3)
    flow = cc.classify_simplefin(tx, bank, tracked, on_date=early,
                                 card_pairs={"TXFR-x": ("citi", 7)})
    assert (flow.flow, flow.reason) == ("transfer", "paired")
    # Not archived, the same leg is the card's spending proxy.
    live = SimpleNamespace(kind="bank", archived=False)
    flow = cc.classify_simplefin(tx, live, tracked, on_date=early,
                                 card_pairs={"TXFR-x": ("citi", 7)})
    assert flow.reason == "cc_payment_untracked:citi"


def test_own_bank_wire_in_matches_the_brokerage_wire_out(session, client):
    """A brokerage 'WIRE TRANSFER TO BANK' is a transfer; its bank leg
    ('WIRE IN ... SND BK:ACME BANK') says nothing by itself and would widen
    the income side of the bracket by the same money. The bank leg is
    matched to the withdrawal; a same-size deposit nine days later is not."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    bofa = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    wire_in = ("WIRE TYPE:WIRE IN DATE:260105 TIME:1000 ET ORIG:PAT DOE "
               "SND BK:ACME BANK")
    _act(session, acct, amount=-18000.0, type_="WITHDRAWAL",
         when=m + timedelta(days=11), description="WIRE TRANSFER TO BANK (Cash)")
    _sf_tx(session, bofa, amount=18000.0, when=m + timedelta(days=11),
           description=wire_in)
    _sf_tx(session, bofa, amount=18000.0, when=m + timedelta(days=20),
           description=wire_in + " 2")

    body = _net(client)
    assert abs(body["moved_from_investments"] - 18000.0) < 0.01
    uncl = next(g for g in body["groups"] if g["flow"] == "unclassified")
    assert uncl["count"] == 1
    assert abs(body["net_if_unclassified_income"] - body["net"] - 18000.0) < 0.01

    ledger = _ledger_range(client, m, _month_end(m))
    assert _row(ledger, wire_in)["reason"] == "from_own_brokerage"
    assert _row(ledger, wire_in + " 2")["reason"] == "bank_inflow_unknown"


def test_own_bank_wire_match_never_claims_a_paycheck(session, client):
    """The wire matcher pooled every unpaired bank inflow and ran before the
    income check, so a same-size payroll deposit two days after the wire
    became its 'other leg' and dropped out of income. Only an inflow nothing
    else places can match — here the unknown one four days out."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    _act(session, acct, amount=-5000.0, type_="WITHDRAWAL",
         when=m + timedelta(days=10), description="WIRE TRANSFER TO BANK (Cash)")
    _sf_tx(session, checking, amount=5000.0, when=m + timedelta(days=12),
           description="ACME CORP DES:PAYROLL ID:XXXX")
    _sf_tx(session, checking, amount=5000.0, when=m + timedelta(days=14),
           description="WIRE TYPE:WIRE IN SND BK:ACME BANK")

    ledger = _ledger_range(client, m, _month_end(m))
    assert _row(ledger, "ACME CORP DES:PAYROLL ID:XXXX")["reason"] == "bank_income"
    assert (_row(ledger, "WIRE TYPE:WIRE IN SND BK:ACME BANK")["reason"]
            == "from_own_brokerage")
    assert abs(_net(client)["income"] - 5000.0) < 0.01


def test_own_bank_wire_match_does_not_depend_on_the_window(session, client):
    """A withdrawal five days into a month with same-size deposits on the
    last day of the prior month and nine days in: closest-first matching
    gave the first deposit in the earlier month's view and the second in
    the later one's, so the monthly views disagreed with the two-month
    view. Two candidates are ambiguous: neither matches, in any window."""
    nov = _first_of_month(1)
    oct_end = nov - timedelta(days=1)
    oct_start = _first_of_month(2)
    acct = _brokerage(session)
    bofa = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    _act(session, acct, amount=-18000.0, type_="WITHDRAWAL",
         when=oct_end + timedelta(days=5), description="WIRE TRANSFER TO BANK (Cash)")
    _sf_tx(session, bofa, amount=18000.0, when=oct_end, description="WIRE IN A")
    _sf_tx(session, bofa, amount=18000.0, when=oct_end + timedelta(days=9),
           description="WIRE IN B")

    for lo, hi, descs in ((oct_start, oct_end, ["WIRE IN A"]),
                          (nov, _month_end(nov), ["WIRE IN B"]),
                          (oct_start, _month_end(nov), ["WIRE IN A", "WIRE IN B"])):
        body = _ledger_range(client, lo, hi)
        for d in descs:
            assert _row(body, d)["reason"] == "bank_inflow_unknown", (lo, d)


def test_brokerage_eft_to_own_bank_is_not_spending(session, client):
    """A move to checking reads 'Electronic Funds Transfer Paid' and looks
    like spending, though the bank's leg names the brokerage. An EFT with no such deposit still counts."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    bofa = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    eft = "Electronic Funds Transfer Paid (Cash)"
    _act(session, acct, amount=-18000.0, type_="WITHDRAWAL",
         when=m + timedelta(days=5), description=eft)
    _act(session, acct, amount=-1450.0, type_="WITHDRAWAL",
         when=m + timedelta(days=12), description=eft + " 2")
    _sf_tx(session, bofa, amount=18000.0, when=m + timedelta(days=6),
           description="FID BKG SVC LLC DES:MONEYLINE ID:Z00")
    # Same size, but not from the brokerage.
    _sf_tx(session, bofa, amount=1450.0, when=m + timedelta(days=12),
           description="ACME CORP DES:PAYROLL ID:XXXX")

    ledger = _ledger_range(client, m, _month_end(m))
    assert _row(ledger, eft)["reason"] == "brokerage_to_own_bank"
    assert _row(ledger, eft + " 2")["reason"] == "brokerage_outflow"
    body = _net(client)
    assert abs(abs(body["spending"]) - 1450.0) < 0.01
    assert abs(body["moved_from_investments"] - 18000.0) < 0.01


def test_brokerage_eft_with_two_candidate_deposits_stays_spending(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    bofa = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    _act(session, acct, amount=-1900.0, type_="WITHDRAWAL",
         when=m + timedelta(days=10), description="Electronic Funds Transfer Paid")
    for d in (9, 11):
        _sf_tx(session, bofa, amount=1900.0, when=m + timedelta(days=d),
               description=f"FID BKG SVC LLC DES:MONEYLINE {d}")
    assert abs(abs(_net(client)["spending"]) - 1900.0) < 0.01


# ------------------------------------------------ brokerage classification
def test_401k_payroll_contribution_counts_as_income(session, client):
    """The plan feed reports each payroll deferral as a TRANSFER carrying its
    asset code and units. They are not share moves: the paycheck is net of
    them, so zeroing them would count the deferrals nowhere."""
    m = _first_of_month(1)
    plan = _brokerage(session, "ACME CORP 401(K)", "401k")
    for d in (5, 19):
        _act(session, plan, amount=1350.0, type_="TRANSFER",
             when=m + timedelta(days=d), description="contribution", symbol="9001")
    for row in session.exec(select(ActivityRow)).all():
        row.units = 29.0
        session.add(row)
    session.commit()
    body = _net(client)
    assert abs(body["income"] - 2700.0) < 0.01
    assert abs(body["net"] - 2700.0) < 0.01
    assert {r["reason"] for r in _ledger(client)["rows"]} == {"retirement_contribution"}


def test_oversized_contribution_row_is_not_booked_as_income(session, client):
    """A rollover leg the matcher missed has the same shape; booking it as
    income would be the flattering mistake."""
    m = _first_of_month(1)
    plan = _brokerage(session, "ACME CORP 401(K)", "401k")
    row = _act(session, plan, amount=60000.00, type_="TRANSFER",
               when=m + timedelta(days=5), description="contribution", symbol="9001")
    row.units = 1200.0
    session.add(row)
    session.commit()
    body = _net(client)
    assert abs(body["income"]) < 0.01


def test_transfer_to_own_fidelity_account_is_not_spending(session, client):
    """Backdoor-Roth funding: 'TRANSFERRED TO VS <acct>' moves money into the
    user's own (unsynced) traditional IRA, and the Roth leg reads 'ROTH
    CONVERSION VS', which doesn't pair. The outbound leg is still no
    spending: classification is by rule, not by pairing."""
    m = _first_of_month(1)
    broker = _brokerage(session)
    roth = _brokerage(session, "ROTH IRA", "roth_ira")
    _act(session, broker, amount=-3200.0, type_="WITHDRAWAL", when=m + timedelta(days=9),
         description="TRANSFERRED TO VS 100-000000-1 CURRENT CONTRIBUTION (Cash)")
    _act(session, roth, amount=3200.0, type_="CONTRIBUTION", when=m + timedelta(days=13),
         description="ROTH CONVERSION VS 100-000000-1 CONV. TO ROTH IRA (Cash)")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net"]) < 0.01
    assert abs(body["net_if_unclassified_income"] - body["net"]) < 0.01
    # Money staying inside the investments isn't a drawdown or funding.
    assert abs(body["moved_from_investments"]) < 0.01
    assert abs(body["moved_into_investments"]) < 0.01
    reasons = {r["reason"] for r in _ledger(client)["rows"]}
    assert reasons == {"fidelity_own_account"}


def test_drawdown_counter_ignores_unpaired_card_payment(session, client):
    """A card payment from the brokerage is household-internal whether or
    not the pairer matched it."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    card = _sf_account(session, "Everyday Card", "credit_card", org="Discover")
    _sf_tx(session, card, amount=-300.0, when=m + timedelta(days=1),
           description="CORNER SHOP")
    _act(session, acct, amount=-620.00, type_="WITHDRAWAL", when=m + timedelta(days=10),
         description="DIRECT DEBIT DISCOVER CARD PMT (Cash)")
    _act(session, acct, amount=-950.00, type_="WITHDRAWAL", when=m + timedelta(days=12),
         description="DIRECT DEBIT CITI CARD PAYMENT (Cash)", pair="TXFR-abc")
    _act(session, acct, amount=-18000.0, type_="WITHDRAWAL", when=m + timedelta(days=14),
         description="WIRE TRANSFER TO BANK (Cash)")
    body = _net(client)
    assert abs(body["moved_from_investments"] - 18000.0) < 0.01


# ------------------------------------------------------- card refunds
def test_merchant_named_refund_reversing_a_charge_offsets_spending(session, client):
    """Banks post refunds under the merchant's own name, so the refund regex
    misses them. A credit that reverses an earlier charge on the same card
    from the same merchant is a refund."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    # The charge sits in the previous month: the matcher must look back.
    _sf_tx(session, citi, amount=-640.00, when=m - timedelta(days=3),
           description="PINECREST LODGE 0123 SPRINGFIELD IL")
    _sf_tx(session, citi, amount=-100.0, when=m + timedelta(days=2),
           description="WHOLE FOODS MARKET")
    _sf_tx(session, citi, amount=640.00, when=m + timedelta(days=9),
           description="PINECREST LODGE 0456 SPRINGFIELD IL")
    body = _net(client)
    assert abs(body["spending"] - 540.00) < 0.01
    row = _row(_ledger(client), "PINECREST LODGE 0456 SPRINGFIELD IL")
    assert row["reason"] == "card_refund_matched"


def test_merchant_credit_without_a_matching_charge_stays_unclassified(session, client):
    """No earlier same-merchant charge big enough, or a second credit leaning
    on an already-refunded charge, keeps the conservative net-zero path."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-500.0, when=m + timedelta(days=1),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL")
    _sf_tx(session, citi, amount=400.0, when=m + timedelta(days=5),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL")
    _sf_tx(session, citi, amount=400.0, when=m + timedelta(days=8),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL ")
    _sf_tx(session, citi, amount=3000.0, when=m + timedelta(days=9),
           description="GOOGLE FI CREDIT")
    _sf_tx(session, citi, amount=-1800.0, when=m + timedelta(days=3),
           description="LOWES PAYMENT PROCESSING")
    _sf_tx(session, citi, amount=1800.0, when=m + timedelta(days=12),
           description="LOWES PAYMENT XFER")
    body = _net(client)
    # Only the first Harbor credit offsets: -500 - 1800 + 400.
    assert abs(body["spending"] + 1900.0) < 0.01
    rows = _ledger(client)["rows"]
    unknown = [r for r in rows if r["reason"] == "card_credit_unknown"]
    assert len(unknown) == 3


def test_offer_statement_credit_offsets_spending(session, client):
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-15.0, when=m + timedelta(days=1),
           description="ACMESTREAM")
    _sf_tx(session, citi, amount=5.0, when=m + timedelta(days=9),
           description="AcmeMastercardOffer Credit")
    body = _net(client)
    assert abs(body["spending"] + 10.0) < 0.01


def test_refund_cannot_reverse_a_charge_a_rule_took_out_of_spending(session, client):
    """An outflow-only rule moves the charge to transfers but not the credit;
    the credit must not then subtract a charge that never counted."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    session.add(FlowRuleRow(pattern="venmo", flow="transfer",
                            applies_to="outflow", priority=50, source="user"))
    session.commit()
    _sf_tx(session, citi, amount=-500.0, when=m + timedelta(days=2),
           description="VENMO *JOHN SMITH")
    _sf_tx(session, citi, amount=500.0, when=m + timedelta(days=9),
           description="VENMO *JANE DOE")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert _row(_ledger(client), "VENMO *JANE DOE")["reason"] == "card_credit_unknown"


def test_small_refund_does_not_eat_the_charge_a_full_reversal_needs(session, client):
    """Each credit claims the exact-amount charge, not the most recent one
    that fits, so a later full reversal still finds its charge."""
    m = _first_of_month(1)
    citi = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    _sf_tx(session, citi, amount=-100.0, when=m,
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL")
    _sf_tx(session, citi, amount=-1000.0, when=m + timedelta(days=9),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL ")
    _sf_tx(session, citi, amount=100.0, when=m + timedelta(days=19),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL  ")
    _sf_tx(session, citi, amount=1000.0, when=m + timedelta(days=24),
           description="HARBOR OUTFITTERS 0412 SPRINGFIELD IL   ")
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    rows = _ledger(client)["rows"]
    assert sum(r["reason"] == "card_refund_matched" for r in rows) == 2


def _relinked_bank(session):
    """A re-linked bank: the dead copy is NOT archived (balance frozen at the
    re-link), the live copy IS archived (the wrong copy was archived). Both
    hold the overlap; each holds rows the other lacks."""
    from datetime import datetime, timezone
    m3, m5 = _first_of_month(3), _first_of_month(5)
    dead = _sf_account(session, "Everyday Checking", "bank",
                       org="Bank of America", balance=1700.00)
    live = _sf_account(session, "Everyday Checking", "bank",
                       org="Bank of America", archived=True, balance=6900.00)
    dead.balance_date = datetime(m3.year, m3.month, 20, tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    session.add(dead); session.add(live); session.commit()
    for d in range(1, 6):   # the overlap
        for acct in (dead, live):
            _sf_tx(session, acct, amount=-10.0 * d, when=m3 + timedelta(days=d),
                   description=f"SHARED {d}")
    # Two identical same-day coffees are two coffees, on either copy.
    for acct in (dead, live, dead, live):
        _sf_tx(session, acct, amount=-4.0, when=m3 + timedelta(days=6),
               description="COFFEE")
    # The dead copy holds a same-day repeat the live copy only has once.
    for acct in (dead, dead, live):
        _sf_tx(session, acct, amount=-1000.0, when=m3 + timedelta(days=7),
               description="HARDWARE STORE")
    dead_only = _sf_tx(session, dead, amount=-55.0, when=m5 + timedelta(days=3),
                       description="OLD BILL")
    pay = _sf_tx(session, live, amount=1000.0, when=_first_of_month(1) + timedelta(days=3),
                 description="ACME DES:PAYROLL123")
    bill = _sf_tx(session, live, amount=-70.0, when=_first_of_month(1) + timedelta(days=5),
                  description="UTILITY CO")
    return dead, live, dead_only, pay, bill


def test_relinked_duplicate_counts_each_real_transaction_once(session, client):
    """The live copy counts though archived, the dead copy's unique history
    is kept, and the overlap counts once: no archive flag gets all three."""
    dead, live, dead_only, pay, bill = _relinked_bank(session)
    body = client.get(
        f"/api/cashflow/ledger?start={_first_of_month(5)}&end={today_local()}"
    ).json()
    by_id = {r["row_id"]: r for r in body["rows"] if r["source"] == "simplefin"}

    assert by_id[pay.id]["flow"] == "income"
    assert by_id[bill.id]["net_amount"] == -70.0
    assert by_id[dead_only.id]["net_amount"] == -55.0
    assert not any(r["reason"] == "archived_account" for r in by_id.values())
    dup = [r for r in by_id.values() if r["reason"] == f"duplicate_of:{live.id}"]
    # 5 shared + 2 coffees + 1 of the two hardware-store rows.
    assert len(dup) == 8 and all(r["account_id"] == dead.id for r in dup)
    assert all(r["net_amount"] == 0 for r in dup)
    assert abs(body["income"] - 1000.0) < 0.01
    # 150 shared + 8 coffee + 2000 hardware + 55 old + 70 utility.
    assert abs(abs(body["spending"]) - 2283.0) < 0.01


def test_relinked_duplicate_balance_is_the_live_copys(session, client):
    from backend.app.engine.simplefin_sync import take_snapshots
    dead, live, *_ = _relinked_bank(session)
    m5 = _first_of_month(5)
    # The dead copy's real history, and a frozen balance carried to today.
    session.add(SimpleFINSnapshotRow(snapshot_date=m5, simplefin_account_id=dead.id,
                                     balance=1500.0))
    session.add(SimpleFINSnapshotRow(snapshot_date=today_local() - timedelta(days=1),
                                     simplefin_account_id=dead.id, balance=1700.00))
    session.commit()

    assert take_snapshots(session) == 1   # the live copy, not the dead one
    snaps = session.exec(select(SimpleFINSnapshotRow).where(
        SimpleFINSnapshotRow.snapshot_date == today_local())).all()
    assert [s.simplefin_account_id for s in snaps] == [live.id]

    nw = {p["date"]: p for p in client.get("/api/networth").json()}
    assert nw[str(today_local())]["simplefin_assets"] == 6900.00
    # Before the live copy's own first transaction, the dead copy's history.
    assert nw[str(m5)]["simplefin_assets"] == 1500.0

    burn = client.get("/api/burn-rate").json()
    assert burn["breakdown"]["simplefin_bank"] == 6900.00


def test_fully_archived_duplicate_group_stays_excluded(session, client):
    dead, live, *_ = _relinked_bank(session)
    dead.archived = True
    session.add(dead); session.commit()
    body = client.get(
        f"/api/cashflow/ledger?start={_first_of_month(5)}&end={today_local()}"
    ).json()
    reasons = {r["reason"] for r in body["rows"] if r["source"] == "simplefin"}
    assert reasons == {"archived_account"}
    assert client.get("/api/burn-rate").json()["breakdown"]["simplefin_bank"] == 0.0


def test_relinked_card_payments_stay_tracked_when_live_copy_archived(session, client):
    """The kept card copy is archived: its charges count, so a payment to
    it from checking is a transfer, not spending a second time."""
    from datetime import datetime, timezone
    m3, m1 = _first_of_month(3), _first_of_month(1)
    dead = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    live = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank",
                       archived=True)
    dead.balance_date = datetime(m3.year, m3.month, 2, tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    session.add(dead); session.add(live); session.commit()
    for acct in (dead, live):
        _sf_tx(session, acct, amount=-30.0, when=m3 + timedelta(days=1),
               description="STREAMLY PLUS")
    bank = _sf_account(session, "Checking", "bank", org="Bank of America")
    p = _sf_tx(session, bank, amount=-300.0, when=m1 + timedelta(days=10),
               description="CHASE CREDIT CRD AUTOPAY")
    body = client.get(f"/api/cashflow/ledger?start={m3}&end={today_local()}").json()
    row = next(r for r in body["rows"] if r["source"] == "simplefin" and r["row_id"] == p.id)
    assert row["flow"] == "transfer", row["reason"]


def test_dashboard_account_list_is_the_counted_accounts(session, client):
    """The dashboard's Cash in bank tile sums /simplefin/accounts: the live
    copy's balance though archived, never the dead copy's frozen one."""
    dead, live, *_ = _relinked_bank(session)
    body = client.get("/api/simplefin/accounts").json()
    assert [(a["id"], a["balance"]) for a in body] == [(live.id, 6900.00)]
    every = client.get("/api/simplefin/accounts?include_archived=true").json()
    assert {a["id"] for a in every} == {dead.id, live.id}


def test_full_account_list_marks_the_counted_copy(session, client):
    """/portfolio and the /activity picker list every account and hide or
    mark the uncounted ones. The archived flag can't tell them which: the
    live copy counts though archived, the dead one doesn't though not."""
    dead, live, *_ = _relinked_bank(session)
    assert live.archived and not dead.archived
    every = client.get("/api/simplefin/accounts?include_archived=true").json()
    assert {a["id"]: a["counted"] for a in every} == {dead.id: False, live.id: True}
    assert all(a["counted"] for a in client.get("/api/simplefin/accounts").json())
    # The PATCH response carries it too (settings swaps the row in place).
    r = client.patch(f"/api/simplefin/accounts/{dead.id}", json={"archived": True})
    assert r.json()["counted"] is False
    r = client.patch(f"/api/simplefin/accounts/{live.id}", json={"archived": False})
    assert r.json()["counted"] is True


def test_archiving_the_older_copy_drops_an_archived_live_copy(session, client):
    """/portfolio warns before archiving a re-link's "older copy" when that
    leaves no copy unarchived (liveCopyDroppedBy): the merged group it reads
    names the live copy as kept, and the archive drops it from totals."""
    dead, live, *_ = _relinked_bank(session)
    groups = client.get("/api/simplefin/duplicates?merged=true").json()
    assert [(g["suggested_keep"], g["suggested_archive"]) for g in groups] == [
        (live.id, [dead.id])]
    client.patch(f"/api/simplefin/accounts/{dead.id}", json={"archived": True})
    every = client.get("/api/simplefin/accounts?include_archived=true").json()
    assert {a["id"]: a["counted"] for a in every} == {dead.id: False, live.id: False}


def test_transfer_paired_on_the_older_copy_drops_the_live_twin(session, client):
    """Pairing may pick the older copy's leg (lowest id). That leg is the
    transfer, so the live copy's identical row is the duplicate — not
    spending."""
    dead, live, *_ = _relinked_bank(session)
    sav = _sf_account(session, "Savings", "bank", org="Bank of America")
    when = _first_of_month(3) + timedelta(days=4)
    leg = _sf_tx(session, dead, amount=-500.0, when=when,
                 description="Online Banking transfer to SAV 6666", pair="P-1")
    twin = _sf_tx(session, live, amount=-500.0, when=when,
                  description="Online Banking transfer to SAV 6666")
    _sf_tx(session, sav, amount=500.0, when=when,
           description="Online Banking transfer from CHK 2222", pair="P-1")
    m5 = _first_of_month(5)
    body = client.get(f"/api/cashflow/ledger?start={m5}&end={today_local()}").json()
    by_id = {r["row_id"]: r for r in body["rows"] if r["source"] == "simplefin"}
    assert by_id[leg.id]["flow"] == "transfer"
    assert by_id[twin.id]["reason"] == f"duplicate_of:{dead.id}"
    assert by_id[twin.id]["net_amount"] == 0
    assert abs(abs(body["spending"]) - 2283.0) < 0.01
    cats = client.get(
        f"/api/simplefin/by-category?start={m5}&end={today_local()}").json()
    assert abs(sum(c["total"] for c in cats) - 2283.0) < 0.01


def test_direct_spending_views_count_overlap_rows_once(session, client):
    """By-category, top purchases and the yoy category totals read rows
    directly; a re-linked account's overlap rows must count once there too."""
    _relinked_bank(session)
    m5, today = _first_of_month(5), today_local()
    cats = client.get(f"/api/simplefin/by-category?start={m5}&end={today}").json()
    # 150 shared + 8 coffee + 2000 hardware + 55 old + 70 utility, as the ledger.
    assert abs(sum(c["total"] for c in cats) - 2283.0) < 0.01
    assert sum(c["count"] for c in cats) == 5 + 2 + 2 + 1 + 1

    top = client.get(
        f"/api/simplefin/top-purchases?start={m5}&end={today}"
        "&granularity=all&per_period_limit=20").json()
    descs = [t["description"] for t in top["periods"][0]["transactions"]]
    assert descs.count("HARDWARE STORE") == 2
    assert descs.count("SHARED 3") == 1

    yoy = client.get(
        f"/api/cashflow/yoy?start={m5}&end={today}&granularity=category").json()
    assert abs(sum(r["current_amount"] for r in yoy["rows"]) - 2283.0) < 0.01


def test_same_named_accounts_at_other_banks_are_not_merged(session, client):
    """One shared interest posting doesn't make Ally and Capital One
    'Savings' one account — both balances count."""
    m2 = _first_of_month(2)
    ally = _sf_account(session, "Savings", "bank", org="Ally Bank", balance=5000.0)
    cap1 = _sf_account(session, "Savings", "bank", org="Capital One", balance=20000.0)
    for acct in (ally, cap1):
        _sf_tx(session, acct, amount=5.0, when=m2 + timedelta(days=27),
               description="Interest Earned")
    _sf_tx(session, ally, amount=300.0, when=m2 + timedelta(days=3),
           description="DEPOSIT")
    dep = _sf_tx(session, cap1, amount=700.0, when=m2 + timedelta(days=9),
                 description="DEPOSIT")
    # The advisory detector still lists them; the money math doesn't merge.
    assert client.get("/api/simplefin/duplicates").json()
    assert client.get("/api/simplefin/duplicates?merged=true").json() == []
    assert client.get("/api/burn-rate").json()["breakdown"]["simplefin_bank"] == 25000.0
    body = client.get(f"/api/cashflow/ledger?start={m2}&end={today_local()}").json()
    assert not any(r["reason"].startswith("duplicate_of:") for r in body["rows"])
    assert any(r["row_id"] == dep.id for r in body["rows"] if r["source"] == "simplefin")


def test_unrelated_same_named_account_stays_out_of_a_merged_group(session, client):
    """A third same-named account sharing no rows isn't a 'superseded copy':
    the re-linked pair merges, and it keeps counting on its own."""
    dead, live, *_ = _relinked_bank(session)
    other = _sf_account(session, "Everyday Checking", "bank",
                        org="Bank of America", balance=9000.0)
    for d in range(1, 6):
        _sf_tx(session, other, amount=-3.0 * d,
               when=_first_of_month(3) + timedelta(days=d), description=f"OTHER {d}")
    groups = client.get("/api/simplefin/duplicates?merged=true").json()
    assert [(g["suggested_keep"], g["suggested_archive"]) for g in groups] == [
        (live.id, [dead.id])]
    assert client.get("/api/burn-rate").json()["breakdown"]["simplefin_bank"] == 15900.00


def test_direct_views_and_ledger_share_one_duplicate_notion(session, client):
    """Same-named accounts at different banks aren't one account anywhere:
    a fee both happened to charge on the same day is two fees in the ledger
    AND in by-category / top purchases (`sf_eligible` uses the ledger's
    merged groups, not the advisory detector's)."""
    m2 = _first_of_month(2)
    ally = _sf_account(session, "Savings", "bank", org="Ally Bank", balance=5000.0)
    cap1 = _sf_account(session, "Savings", "bank", org="Capital One", balance=20000.0)
    for acct in (ally, cap1):
        _sf_tx(session, acct, amount=-25.0, when=m2 + timedelta(days=27),
               description="MONTHLY FEE", category="fees")
    _sf_tx(session, ally, amount=-300.0, when=m2 + timedelta(days=3),
           description="WITHDRAWAL A", category="cash")
    _sf_tx(session, cap1, amount=-700.0, when=m2 + timedelta(days=9),
           description="WITHDRAWAL C", category="cash")
    assert client.get("/api/simplefin/duplicates").json()        # advisory only
    end = _month_end(m2)
    ledger = client.get(f"/api/cashflow/ledger?start={m2}&end={end}").json()
    assert abs(abs(ledger["spending"]) - 1050.0) < 0.01
    cats = {c["category"]: (c["total"], c["count"]) for c in client.get(
        f"/api/simplefin/by-category?start={m2}&end={end}").json()}
    assert cats["fees"] == (50.0, 2)
    top = client.get(
        f"/api/simplefin/top-purchases?start={m2}&end={end}"
        "&granularity=all&per_period_limit=20").json()
    descs = [t["description"] for t in top["periods"][0]["transactions"]]
    assert descs.count("MONTHLY FEE") == 2


# ------------------------------------------- a card with a new number

def _replaced_card(session, *, shared=6):
    """The issuer replaced card 1111 with 2222. The feed put the last
    `shared` charges of the old number on the new one as well, and both
    numbers still look fresh."""
    m2, m1 = _first_of_month(2), _first_of_month(1)
    name = "Citi Everyday Card-{0} ({0})"
    old = _sf_account(session, name.format(1111), "credit_card",
                      org="Citibank", balance=-1000.00)
    new = _sf_account(session, name.format(2222), "credit_card",
                      org="Citibank", balance=-900.00)
    old.balance_date = datetime.now(timezone.utc) - timedelta(days=2)
    new.balance_date = datetime.now(timezone.utc)
    session.add(old); session.add(new); session.commit()
    for d in range(10):
        _sf_tx(session, old, amount=-10.0, when=m2 + timedelta(days=d),
               description=f"BEFORE {d}", category="shopping")
    for d in range(shared):
        for acct in (old, new):
            _sf_tx(session, acct, amount=-100.0, when=m1 + timedelta(days=d),
                   description=f"SHARED {d}", category="shopping")
    return old, new


def test_replaced_card_counts_each_charge_once(session, client):
    old, new = _replaced_card(session)
    m1 = _first_of_month(1)
    # The same charge, its phone number masked on the old card only.
    _sf_tx(session, old, amount=-9.00, when=m1 + timedelta(days=2),
           description="Carshare Monthly Plan XXXXXX1234 MA", category="shopping")
    _sf_tx(session, new, amount=-9.00, when=m1 + timedelta(days=2),
           description="Carshare Monthly Plan 5550001234 MA", category="shopping")
    _sf_tx(session, new, amount=-7.0, when=m1 + timedelta(days=8),
           description="AFTER", category="shopping")
    for q in ("", "?merged=true"):
        groups = client.get(f"/api/simplefin/duplicates{q}").json()
        assert [(g["suggested_keep"], g["suggested_archive"]) for g in groups] == [
            (new.id, [old.id])]
    span = f"start={_first_of_month(2)}&end={today_local()}"
    # 100 before + 600 shared + 9.00 masked + 7 after.
    cats = client.get(f"/api/simplefin/by-category?{span}").json()
    assert abs(sum(c["total"] for c in cats) - 716.00) < 0.01
    ledger = client.get(f"/api/cashflow/ledger?{span}").json()
    assert abs(abs(ledger["spending"]) - 716.00) < 0.01
    counted = [a["id"] for a in client.get("/api/simplefin/accounts").json()]
    assert counted == [new.id]


def test_two_cards_of_one_kind_stay_two_cards(session, client):
    """A few equal charges on the same days don't make a couple's two cards
    of one kind a replaced card, in the advisory list either."""
    old, new = _replaced_card(session)
    m1 = _first_of_month(1)
    for d in range(6):
        _sf_tx(session, old, amount=-3.0, when=m1 + timedelta(days=d),
               description=f"ONLY ON THE FIRST {d}")
    assert client.get("/api/simplefin/duplicates").json() == []
    assert client.get("/api/simplefin/duplicates?merged=true").json() == []
    assert len(client.get("/api/simplefin/accounts").json()) == 2


def test_replaced_card_needs_more_than_a_few_shared_rows(session, client):
    _replaced_card(session, shared=4)
    assert client.get("/api/simplefin/duplicates").json() == []


# ------------------------------- one card under two issuer connections

def _store_card_pair(session, *, live_archived=False):
    """'Acme Store Card (2222)' under both 'Acme Bank' and 'Other Bank'. The
    first copy went quiet a while ago; the second keeps syncing, archived
    or not."""
    m3 = _first_of_month(3)
    dead = _sf_account(session, "Acme Store Card (2222)", "credit_card",
                       org="Acme Bank")
    live = _sf_account(session, "Acme Store Card (2222)", "credit_card",
                       org="Other Bank",
                       archived=live_archived)
    dead.balance_date = datetime(m3.year, m3.month, 20, tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    session.add(dead); session.add(live); session.commit()
    for d in range(1, 6):
        for acct in (dead, live):
            _sf_tx(session, acct, amount=-50.0, when=m3 + timedelta(days=d),
                   description=f"STORE ORDER {d}", category="shopping")
    for d in range(1, 6):
        _sf_tx(session, live, amount=-20.0,
               when=_first_of_month(1) + timedelta(days=d),
               description=f"STORE NEW {d}", category="shopping")
    return dead, live


@pytest.mark.parametrize("live_archived", [False, True])
def test_store_card_under_two_issuers_counts_once(session, client, live_archived):
    """Same name with the same account mask and every overlapping row
    identical: one card, whatever the org — merged, so by-category and
    the ledger count each charge once and the live copy's new charges
    count even when it's the archived one."""
    dead, live = _store_card_pair(session, live_archived=live_archived)
    groups = client.get("/api/simplefin/duplicates?merged=true").json()
    assert [(g["suggested_keep"], g["suggested_archive"]) for g in groups] == [
        (live.id, [dead.id])]
    m3, today = _first_of_month(3), today_local()
    cats = client.get(f"/api/simplefin/by-category?start={m3}&end={today}").json()
    assert [(c["total"], c["count"]) for c in cats] == [(350.0, 10)]
    ledger = client.get(f"/api/cashflow/ledger?start={m3}&end={today}").json()
    assert abs(abs(ledger["spending"]) - 350.0) < 0.01


def test_unmasked_same_named_cards_at_two_banks_stay_two_cards(session, client):
    """Two 'Rewards Card's whose only charges are the same Netflix bill are
    indistinguishable from one card twice — but the name has no account
    mask and the orgs differ, so they stay two cards. Every view agrees:
    two $15.00 charges a month in by-category, a $30.00 monthly bill."""
    a = _sf_account(session, "Rewards Card", "credit_card", org="Chase Bank")
    b = _sf_account(session, "Rewards Card", "credit_card", org="Citibank")
    today = today_local()
    for m in range(1, 7):
        for acct in (a, b):
            _sf_tx(session, acct, amount=-15.00, when=today - timedelta(days=30 * m),
                   description="NETFLIX.COM", category="entertainment")
    assert client.get("/api/simplefin/duplicates?merged=true").json() == []
    start = today - timedelta(days=200)
    cats = client.get(f"/api/simplefin/by-category?start={start}&end={today}").json()
    assert [(round(c["total"], 2), c["count"]) for c in cats] == [(180.00, 12)]
    bills = client.get("/api/upcoming-bills").json()
    assert [b["predicted_amount"] for b in bills["bills"]
            if "netflix" in b["merchant_label"].lower()] == [30.00]


def test_refund_on_live_copy_matches_charge_only_on_older_copy(session, client):
    """The charge predates the re-link and sits only on the dead copy; its
    refund is on both. Merged, the counted refund matches that charge —
    net -350, as if the card had been one account all along."""
    m3 = _first_of_month(3)
    dead = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank")
    live = _sf_account(session, "Citi Everyday", "credit_card", org="Citibank",
                       archived=True)
    dead.balance_date = datetime(m3.year, m3.month, 25, tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    session.add(dead); session.add(live); session.commit()
    _sf_tx(session, dead, amount=-200.0, when=m3 + timedelta(days=1),
           description="PINECREST LODGE 0123 SPRINGFIELD IL")
    for d in range(1, 6):
        for acct in (dead, live):
            _sf_tx(session, acct, amount=-70.0, when=m3 + timedelta(days=5 + d),
                   description=f"SHARED {d}")
    refunds = [_sf_tx(session, acct, amount=200.0, when=m3 + timedelta(days=15),
                      description="PINECREST LODGE 0456 SPRINGFIELD IL")
               for acct in (dead, live)]
    body = client.get(f"/api/cashflow/ledger?start={m3}&end={today_local()}").json()
    by_id = {r["row_id"]: r for r in body["rows"] if r["source"] == "simplefin"}
    reasons = sorted(by_id[r.id]["reason"] for r in refunds)
    assert reasons == ["card_refund_matched", f"duplicate_of:{live.id}"]
    assert abs(body["spending"] - -350.0) < 0.01


# ------------------------------------------- pre-feed card spending
def test_prefeed_walk_books_only_what_in_feed_charges_cannot_explain():
    floor = today_local() - timedelta(days=90)
    walk = cc.prefeed_card_payments
    # A payment fully covered by in-feed charges carries none.
    assert walk([(1, floor, -450.0, False), (2, floor + timedelta(days=1), -290.00, False),
                 (3, floor + timedelta(days=10), 740.00, True)], floor) == {}
    # Charges are taken before a same-day payment; a later payment the
    # charges since cover carries none.
    assert walk([(9, floor + timedelta(days=5), 3600.00, True),
                 (8, floor + timedelta(days=5), -500.00, False),
                 (7, floor + timedelta(days=9), -2100.00, False),
                 (10, floor + timedelta(days=11), 1500.00, True)], floor) == {9: 3100.00}
    # Partial payments carry nothing until one exceeds the in-feed charges,
    # and every payment in the cycle is walked, not just the first.
    assert walk([(1, floor, -800.0, False), (2, floor + timedelta(days=3), 300.0, True),
                 (3, floor + timedelta(days=9), 900.0, True),
                 (4, floor + timedelta(days=12), -100.0, False),
                 (5, floor + timedelta(days=20), 250.0, True)], floor) == {3: 400.0, 5: 150.0}
    # A refund pays the balance down but is not a payment.
    assert walk([(1, floor, -100.0, False), (2, floor + timedelta(days=1), 150.0, False),
                 (3, floor + timedelta(days=5), 80.0, True)], floor) == {3: 80.0}
    # Past the first cycle a payment pays in-feed charges, nothing earlier.
    late = floor + timedelta(days=cc.PREFEED_PAYMENT_DAYS + 1)
    assert walk([(1, late, 75.00, True)], floor) == {}
    assert walk([(1, late - timedelta(days=1), 75.00, True)], floor) == {1: 75.00}


def test_new_cards_first_payment_counts_its_prefeed_part(session, client):
    """A new card's payments exceed its in-feed charges. The first payment of
    $3,600 comes five days in, against $500 of in-feed charges: $3,100 of it
    settles charges from before the feed, which nothing else counts. That
    part is spending, dated at the payment; the payment row stays a
    transfer, and later payments are covered."""
    first = today_local() - timedelta(days=80)
    citi = _sf_account(session, "Citi Rewards", "credit_card", org="Citibank")
    acct = _brokerage(session)
    for k, amt in ((0, 500.00), (9, 2100.00), (13, 2700.00)):
        _sf_tx(session, citi, amount=-amt, when=first + timedelta(days=k),
               description=f"FURNITURE BARN {k}")
    _sf_tx(session, citi, amount=3600.00, when=first + timedelta(days=5),
           description="ONLINE PAYMENT, THANK YOU", pair="TXFR-c1")
    _act(session, acct, amount=-3600.00, type_="WITHDRAWAL",
         when=first + timedelta(days=10),
         description="DIRECT DEBIT CITI CARD PAYMENT (Cash)", pair="TXFR-c1")
    _sf_tx(session, citi, amount=1500.00, when=first + timedelta(days=11),
           description="ONLINE PAYMENT, THANK YOU ")
    _sf_tx(session, citi, amount=3300.00, when=first + timedelta(days=17),
           description="ONLINE PAYMENT, THANK YOU  ")

    lo, hi = first, first + timedelta(days=20)
    body = _ledger_range(client, lo, hi)
    pre = [r for r in body["rows"] if r["reason"] == "card_payment_prefeed"]
    assert len(pre) == 1
    assert pre[0]["amount"] == -3100.00 and pre[0]["net_amount"] == -3100.00
    assert pre[0]["flow"] == "spending" and pre[0]["bucket"] == "card_spending"
    assert pre[0]["date"] == str(first + timedelta(days=5))
    assert pre[0]["description"] == "Pre-feed card spending — ONLINE PAYMENT, THANK YOU"
    payment = next(r for r in body["rows"] if r["source"] == "simplefin"
                   and r["row_id"] == pre[0]["row_id"] and r is not pre[0])
    assert payment["flow"] == "transfer" and payment["amount"] == 3600.00
    assert len({r["key"] for r in body["rows"]}) == len(body["rows"])
    charges = 500.00 + 2100.00 + 2700.00
    # At least what was paid by day 17 beyond the in-feed charges (the
    # evidence's bound), and never more than the payment itself.
    assert 3600.00 + 1500.00 + 3300.00 - charges <= 3100.00 <= 3600.00
    assert abs(body["spending"] + charges + 3100.00) < 0.01

    net = client.get(f"/api/cashflow/net?start={lo}&end={hi}").json()
    assert abs(net["spending"] + charges + 3100.00) < 0.01
    assert abs(net["all_rows_total"] - net["counted_total"] - net["excluded_total"]) < 0.01
    rs = client.get(f"/api/cashflow/real-spending?start={lo}&end={hi}").json()
    assert abs(rs["total_real_spending"] - charges - 3100.00) < 0.01
    assert abs(sum(m["total"] for m in rs["monthly"]) - charges - 3100.00) < 0.01
    # The same answer from any window that holds the payment.
    one_day = _ledger_range(client, first + timedelta(days=5), first + timedelta(days=6))
    assert abs(one_day["spending"] + 3100.00) < 0.01


def test_prefeed_part_is_not_booked_when_the_paying_leg_already_counts(session, client):
    """A bank autopay posted two days before the card's first row is an
    untracked card payment, counted in full; its card-side credit on the
    first day must not book the same money again as pre-feed spending."""
    first = today_local() - timedelta(days=60)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Double Cash", "credit_card", org="Citibank")
    _sf_tx(session, checking, amount=-500.0, when=first - timedelta(days=2),
           description="CITI AUTOPAY PAYMENT")
    _sf_tx(session, citi, amount=500.0, when=first, description="AUTOPAY THANK YOU")
    _sf_tx(session, citi, amount=-40.0, when=first + timedelta(days=3),
           description="DOMINOS")
    body = _ledger_range(client, first - timedelta(days=5), first + timedelta(days=5))
    assert not any(r["reason"] == "card_payment_prefeed" for r in body["rows"])
    assert _row(body, "CITI AUTOPAY PAYMENT")["reason"] == "cc_payment_untracked:citi"
    assert abs(body["spending"] + 540.0) < 0.01


def test_relinked_cards_prefeed_walk_starts_at_the_groups_first_row(session, client):
    """A re-linked card's live copy starts weeks after the old copy. Walked
    from the live copy's own first row, a payment of charges the old copy
    holds looks pre-feed and counts twice; walked from the group's, only
    the part no charge in either copy explains counts — once."""
    from datetime import datetime, timezone
    first = today_local() - timedelta(days=70)
    dead = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank")
    live = _sf_account(session, "Travel Rewards", "credit_card", org="Chase Bank",
                       archived=True)
    dead.balance_date = datetime.combine(first + timedelta(days=26), time(12, 0),
                                         tzinfo=timezone.utc)
    live.balance_date = datetime.now(timezone.utc)
    session.add(dead); session.add(live); session.commit()
    _sf_tx(session, dead, amount=-800.0, when=first, description="LODGE")
    for acct in (dead, live):
        _sf_tx(session, acct, amount=-200.0, when=first + timedelta(days=20),
               description="STREAMLY PLUS")
        _sf_tx(session, acct, amount=1300.0, when=first + timedelta(days=25),
               description="Payment Thank You - Web")

    body = _ledger_range(client, first, first + timedelta(days=30))
    assert any(r["reason"] == f"duplicate_of:{live.id}" for r in body["rows"])
    pre = [r for r in body["rows"] if r["reason"] == "card_payment_prefeed"]
    assert [(r["account_id"], r["amount"]) for r in pre] == [(live.id, -300.0)]
    assert abs(body["spending"] + 1300.0) < 0.01


@pytest.mark.parametrize("paying", ["fidelity_eft", "bank_debit"])
def test_prefeed_part_is_not_booked_when_any_paying_leg_counts(session, client, paying):
    """A generic brokerage EFT (`brokerage_outflow`) or a bank debit the
    issuer matcher doesn't read (`bank_debit`) counts in full as spending,
    and the pairer leaves both unpaired, so the card credit's pre-feed part
    must not book the same $500 again."""
    first = today_local() - timedelta(days=60)
    citi = _sf_account(session, "Citi Double Cash", "credit_card", org="Citibank")
    if paying == "fidelity_eft":
        _act(session, _brokerage(session), amount=-500.0, type_="WITHDRAWAL",
             when=first - timedelta(days=2),
             description="Electronic Funds Transfer Paid (Cash)")
    else:
        checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
        _sf_tx(session, checking, amount=-500.0, when=first - timedelta(days=2),
               description="Online Banking payment to CRD 1234 Confirmation# 123")
    _sf_tx(session, citi, amount=500.0, when=first, description="PAYMENT THANK YOU")
    _sf_tx(session, citi, amount=-40.0, when=first + timedelta(days=3),
           description="DOMINOS")
    body = _ledger_range(client, first - timedelta(days=10), first + timedelta(days=10))
    assert not any(r["reason"] == "card_payment_prefeed" for r in body["rows"])
    assert abs(body["spending"] + 540.0) < 0.01


def _merged_bank_copies(session, first):
    """A re-linked bank: a live copy and a dead archived copy that merge on
    shared history before `first`."""
    live = _sf_account(session, "Checking (1234)", "bank", org="Chase")
    dead = _sf_account(session, "Checking (1234)", "bank", org="Chase", archived=True)
    for k in range(1, 8):
        for a in (live, dead):
            _sf_tx(session, a, amount=-10.0 - k, when=first - timedelta(days=30 - k),
                   description=f"COFFEE {k}")
    return live, dead


def test_prefeed_guard_reads_paying_legs_as_the_ledger_does(session, client):
    """A paired brokerage debit pays a new card's first payment (the ledger
    shows it `paired`, not counted) and the other payment
    credits come from an account the app doesn't hold.
    The guard must judge every paying leg with the ledger's own row
    classification: here an archived bank's same-amount debit (the ledger
    reads it `archived_account`) and a re-linked bank's dead-copy debit
    whose live twin is paired elsewhere (the ledger reads it
    `duplicate_of:`) leave nothing counted, so the card books $2,000 + $900
    = $2,900, from any window and in the roll-ups."""
    first = today_local() - timedelta(days=80)
    citi = _sf_account(session, "Citi Rewards", "credit_card", org="Citibank")
    acct = _brokerage(session)
    old_bank = _sf_account(session, "Old Checking", "bank", org="Wells Fargo",
                           archived=True)
    _sf_tx(session, citi, amount=-1600.00, when=first, description="PREFEED BUY")
    _sf_tx(session, citi, amount=3600.00, when=first + timedelta(days=5),
           description="ONLINE PAYMENT, THANK YOU", pair="TXFR-citi")
    _act(session, acct, amount=-3600.00, type_="WITHDRAWAL",
         when=first + timedelta(days=10),
         description="DIRECT DEBIT CITI CARD PAYMENT (Cash)", pair="TXFR-citi")
    for k, amt in ((9, 1700.00), (13, 2200.00), (21, 1200.00), (27, 1500.00)):
        _sf_tx(session, citi, amount=-amt, when=first + timedelta(days=k),
               description=f"FURNITURE BARN {k}")
    for k, amt in ((11, 1500.00), (17, 3300.00), (24, 1100.00), (30, 1400.00)):
        _sf_tx(session, citi, amount=amt, when=first + timedelta(days=k),
               description="ONLINE PAYMENT, THANK YOU")
    _sf_tx(session, old_bank, amount=-3300.00, when=first + timedelta(days=15),
           description="CITI CARD ONLINE PAYMENT")
    live, dead = _merged_bank_copies(session, first)
    _sf_tx(session, live, amount=-3300.00, when=first + timedelta(days=14),
           description="ZELLE TO LANDLORD", pair="TXFR-rent")
    _sf_tx(session, dead, amount=-3300.00, when=first + timedelta(days=14),
           description="ZELLE TO LANDLORD")

    body = _ledger_range(client, first - timedelta(days=10), first + timedelta(days=40))
    assert _row(body, "DIRECT DEBIT CITI CARD PAYMENT (Cash)")["reason"] == "paired"
    assert _row(body, "CITI CARD ONLINE PAYMENT")["reason"] == "archived_account"
    zelle = {r["account_id"]: r for r in body["rows"]
             if r["description"] == "ZELLE TO LANDLORD"}
    assert zelle[dead.id]["reason"] == f"duplicate_of:{live.id}"
    assert not any(r["counts_toward_net"] for r in zelle.values())
    pre = sorted((r["date"], r["amount"]) for r in body["rows"]
                 if r["reason"] == "card_payment_prefeed")
    assert pre == [(str(first + timedelta(days=5)), -2000.00),
                   (str(first + timedelta(days=17)), -900.00)]
    charges = 1600.00 + 1700.00 + 2200.00 + 1200.00 + 1500.00
    assert abs(body["spending"] + charges + 2900.00) < 0.01
    # Every window holding a payment books the same part of it.
    for k, part in ((5, 2000.00), (17, 900.00)):
        day = first + timedelta(days=k)
        assert abs(_ledger_range(client, day, day + timedelta(days=1))["spending"]
                   + part) < 0.01


def test_prefeed_guard_ignores_a_rollover_leg_the_ledger_nets_to_zero(session, client):
    """A $12,000 IRA rollover withdrawal two days before a new card's $12,000
    payment is no paying leg: the ledger shows it as a `rollover` transfer
    and counts nothing for it, so the payment's pre-feed part stays."""
    first = today_local() - timedelta(days=60)
    card = _sf_account(session, "Citi Double Cash", "credit_card", org="Citibank")
    ira = _brokerage(session, "Rollover IRA", type_="ira")
    roth = _brokerage(session, "Roth IRA", type_="roth_ira")
    _sf_tx(session, card, amount=-500.0, when=first, description="HOTEL")
    _act(session, ira, amount=-12000.0, type_="WITHDRAWAL",
         when=first + timedelta(days=2), description="TRANSFER OF ASSETS")
    _act(session, roth, amount=12000.0, type_="CONTRIBUTION",
         when=first + timedelta(days=6), description="TRANSFER OF ASSETS")
    _sf_tx(session, card, amount=12000.0, when=first + timedelta(days=4),
           description="PAYMENT THANK YOU")

    body = _ledger_range(client, first - timedelta(days=5), first + timedelta(days=10))
    leg = next(r for r in body["rows"] if r["source"] == "brokerage" and r["amount"] < 0)
    assert leg["reason"] == "rollover" and not leg["counts_toward_net"]
    pre = [r["amount"] for r in body["rows"] if r["reason"] == "card_payment_prefeed"]
    assert pre == [-11500.0]
    assert abs(body["spending"] + 12000.0) < 0.01


def test_prefeed_guard_sees_the_paired_twin_of_a_duplicate_leg(session, client):
    """A re-linked bank posts a same-amount debit on both copies; the live
    copy's is paired elsewhere, so the ledger counts the dead copy's as
    `duplicate_of:` the live one. The guard must see the paired twin too, or
    it reads the dead copy's row as a counted debit and drops the card
    payment's pre-feed part."""
    first = today_local() - timedelta(days=60)
    live, dead = _merged_bank_copies(session, first)
    card = _sf_account(session, "Freedom Card", "credit_card", org="Wells Fargo")
    _sf_tx(session, card, amount=-500.0, when=first, description="HOTEL")
    _sf_tx(session, live, amount=-3000.0, when=first + timedelta(days=3),
           description="ZELLE TO LANDLORD", pair="TXFR-other")
    _sf_tx(session, dead, amount=-3000.0, when=first + timedelta(days=3),
           description="ZELLE TO LANDLORD")
    _sf_tx(session, card, amount=3000.0, when=first + timedelta(days=4),
           description="PAYMENT THANK YOU")

    body = _ledger_range(client, first - timedelta(days=5), first + timedelta(days=10))
    legs = {r["account_id"]: r for r in body["rows"]
            if r["description"] == "ZELLE TO LANDLORD"}
    assert legs[dead.id]["reason"] == f"duplicate_of:{live.id}"
    assert not any(r["counts_toward_net"] for r in legs.values())
    pre = [r["amount"] for r in body["rows"] if r["reason"] == "card_payment_prefeed"]
    assert pre == [-2500.0]
    assert abs(body["spending"] + 3000.0) < 0.01


def test_flow_rule_preview_counts_prefeed_rows_a_rule_adds_or_removes(session, client):
    """A rule can make a pre-feed row appear (it turns the paying leg into a
    transfer, so the card credit's pre-feed part is now the spending) or
    vanish (it reclassifies the payment). The preview must count and list
    both."""
    first = today_local() - timedelta(days=60)
    checking = _sf_account(session, "Everyday Checking", "bank", org="Bank of America")
    citi = _sf_account(session, "Citi Double Cash", "credit_card", org="Citibank")
    _sf_tx(session, checking, amount=-500.0, when=first - timedelta(days=2),
           description="CITI AUTOPAY PAYMENT")
    _sf_tx(session, citi, amount=500.0, when=first, description="AUTOPAY THANK YOU")
    _sf_tx(session, citi, amount=-40.0, when=first + timedelta(days=3),
           description="DOMINOS")
    _sf_tx(session, citi, amount=300.0, when=first + timedelta(days=8),
           description="PAYMENT THANK YOU")
    lo, hi = first - timedelta(days=10), first + timedelta(days=10)

    def preview_then_save(pattern, applies_to):
        p = client.get(f"/api/flow-rules/preview?pattern={pattern}"
                       f"&flow=transfer&applies_to={applies_to}").json()
        net0 = _ledger_range(client, lo, hi)["net"]
        r = client.post("/api/flow-rules", json={
            "pattern": pattern, "flow": "transfer", "applies_to": applies_to})
        assert r.status_code == 201, r.text
        net1 = _ledger_range(client, lo, hi)["net"]
        assert client.delete(f"/api/flow-rules/{r.json()['id']}").status_code == 204
        assert abs(p["net_delta"] - (net1 - net0)) < 0.01
        return p

    # The bank leg moves spending -> transfer; the card credit's $500 moves
    # transfer -> spending as a pre-feed row. Net is unchanged.
    p = preview_then_save("CITI AUTOPAY PAYMENT", "outflow")
    assert p["match_count"] == 2 and abs(p["net_delta"]) < 0.01
    moved = sorted((s["description"], s["current_flow"], s["new_flow"]) for s in p["samples"])
    assert moved == [("CITI AUTOPAY PAYMENT", "spending", "transfer"),
                     ("Pre-feed card spending — AUTOPAY THANK YOU", "transfer", "spending")]

    # A rule on the later payment itself takes its $260 pre-feed part back
    # out of spending: one row, shown, not a bare net change.
    p = preview_then_save("PAYMENT THANK YOU", "inflow")
    assert p["match_count"] == 1 and abs(p["net_delta"] - 260.0) < 0.01
    assert [(s["description"], s["amount"], s["current_flow"], s["new_flow"])
            for s in p["samples"]] == [
        ("Pre-feed card spending — PAYMENT THANK YOU", -260.0, "spending", "transfer")]
