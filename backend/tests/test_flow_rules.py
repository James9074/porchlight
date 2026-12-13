"""User-editable cash-flow rules (`FlowRuleRow`) + seeded defaults.

Fixture dates derive from `today_local()` — the endpoints under test use
rolling windows, so literals rot.
"""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, FlowRuleRow, PositionRow, SnapshotRow,
    SimpleFINAccountRow, SimpleFINSnapshotRow, SimpleFINTransactionRow,
)
from backend.app.engine import cashclass as cc
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _clean(session):
    for model in (SimpleFINSnapshotRow, SimpleFINTransactionRow,
                  SimpleFINAccountRow, ActivityRow, PositionRow,
                  SnapshotRow, AccountRow, FlowRuleRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()
    yield


_seq = {"n": 0}


def _uid() -> str:
    _seq["n"] += 1
    return f"fr{_seq['n']}"


def _first_of_month(offset_months: int = 0) -> date:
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


def _brokerage(session, name="Brokerage") -> AccountRow:
    a = AccountRow(snaptrade_id=f"acct-{_uid()}", name=name, total=0.0,
                   type="taxable")
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _act(session, account, *, amount, type_, when, description=""):
    a = ActivityRow(
        snaptrade_id=f"act-{_uid()}", account_id=account.id, trade_date=when,
        type=type_, amount=amount, description=description,
    )
    session.add(a)
    session.commit()
    return a


def _rule(session, pattern, flow, applies_to="any", priority=50,
          source="user") -> FlowRuleRow:
    r = FlowRuleRow(pattern=pattern, flow=flow, applies_to=applies_to,
                    priority=priority, source=source)
    session.add(r)
    session.commit()
    session.refresh(r)
    return r


def _net(client, month_offset=1) -> dict:
    s = _first_of_month(month_offset)
    r = client.get(f"/api/cashflow/net?start={s}&end={_month_end(s)}")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------- pay that does not say "payroll"
def test_rule_teaches_a_varying_payroll_descriptor(session, client):
    """Some pay descriptors carry no "payroll" token, so the engine rightly
    refuses to guess they're income. One rule on the part they share fixes
    every variant."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=9000.00, type_="CONTRIBUTION",
         when=m + timedelta(days=13),
         description="ACMECO PAYRUN 0001")
    _act(session, acct, amount=8000.00, type_="CONTRIBUTION",
         when=m + timedelta(days=27),
         description="ACMECO PAYRUN EXTRA 0002")

    before = _net(client)
    assert abs(before["income"]) < 0.01
    # Bracketed, not silently counted.
    assert abs(before["net_if_unclassified_income"] - 17000.00) < 0.01

    _rule(session, r"acmeco payrun", cc.FLOW_INCOME, applies_to="inflow")
    after = _net(client)
    assert abs(after["income"] - 17000.00) < 0.01
    assert abs(after["net"] - 17000.00) < 0.01
    # Nothing ambiguous left, so the bracket collapses onto the estimate.
    assert abs(after["net_if_unclassified_income"] - after["net"]) < 0.01


@pytest.fixture
def shipped(monkeypatch):
    """Rules that ship with the app (none does at present)."""
    from backend.app.api import routes
    rules = [(10, r"acmeco payrun", cc.FLOW_INCOME, "inflow", "Pay"),
             (20, r"\bperks\s*co", cc.FLOW_INCOME, "inflow", "Reimbursement")]
    monkeypatch.setattr(cc, "DEFAULT_FLOW_RULES", rules)
    monkeypatch.setattr(routes, "DEFAULT_FLOW_RULES", rules)
    return rules


def test_a_fresh_install_has_no_rule_about_anybodys_employer(session):
    assert cc.seed_default_flow_rules(session) == 0
    assert session.exec(select(FlowRuleRow)).all() == []


def test_pay_into_a_bank_account_is_income(session, client):
    """Pay may go to checking instead of a brokerage: same flow, no rule needed."""
    m = _first_of_month(1)
    bank = SimpleFINAccountRow(simplefin_id=f"sf-{_uid()}", name="Checking",
                               org_name="Acme Bank", kind="bank")
    session.add(bank)
    session.commit()
    session.refresh(bank)
    for day, amount, text in [
        (3, 2400.0, "ACME CORP DES:PAYROLL ID:0001"),
        (17, 2400.0, "ACMECO_PAYROLL123"),
        (20, 60.0, "ACME CORP DES:REIMBURSEMENT"),
    ]:
        session.add(SimpleFINTransactionRow(
            simplefin_id=f"sf-tx-{_uid()}", account_id=bank.id, amount=amount, description=text,
            posted=datetime.combine(m + timedelta(days=day), time(12, 0), tzinfo=timezone.utc)))
    session.commit()
    body = _net(client)
    assert abs(body["income"] - 4860.0) < 0.01
    assert abs(body["net"] - 4860.0) < 0.01


def test_seeding_does_not_resurrect_a_deleted_default(session, shipped):
    """Deleting a default is how you turn it off; re-seeding must respect
    that rather than reinstating it on every boot."""
    from backend.app.engine.cashclass import seed_default_flow_rules
    assert seed_default_flow_rules(session) > 0
    rows = session.exec(select(FlowRuleRow)).all()
    session.delete(rows[0])
    session.commit()
    remaining = len(session.exec(select(FlowRuleRow)).all())
    assert seed_default_flow_rules(session) == 0
    assert len(session.exec(select(FlowRuleRow)).all()) == remaining


# --------------------------------------------------------------- sign sanity
def test_income_rule_cannot_turn_a_debit_into_earnings(session, client):
    """Sign sanity is enforced by the engine, not trusted from the rule — a
    mistyped rule must not be able to book an outflow as income."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL",
         when=m + timedelta(days=5), description="LAKESIDE MORTGAGE PMT")
    _rule(session, r"mortgage", cc.FLOW_INCOME, applies_to="any")
    body = _net(client)
    assert abs(body["income"]) < 0.01
    # Falls through to the heuristics, which still call it spending.
    assert abs(body["spending"] + 4000.00) < 0.01


def test_applies_to_scopes_a_rule_to_one_direction(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=5000.0, type_="CONTRIBUTION",
         when=m + timedelta(days=3), description="ACME CORP SETTLEMENT")
    _act(session, acct, amount=-800.0, type_="WITHDRAWAL",
         when=m + timedelta(days=9), description="ACME CORP SETTLEMENT")
    _rule(session, r"acme\s*corp", cc.FLOW_INCOME, applies_to="inflow")
    body = _net(client)
    assert abs(body["income"] - 5000.0) < 0.01
    # The outflow is untouched by an inflow-only rule.
    assert abs(body["spending"] + 800.0) < 0.01


def test_rule_can_mark_a_row_as_a_transfer(session, client):
    """The other direction: silence something the engine wrongly counts."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    # No brokerage name in the description, so the engine has nothing to go on
    # and counts it as spending until told otherwise.
    _act(session, acct, amount=-25000.0, type_="WITHDRAWAL",
         when=m + timedelta(days=4),
         description="DIRECT DEBIT RETIREMENT PLAN 401K ROLLOVER")
    assert abs(_net(client)["net"] + 25000.0) < 0.01
    _rule(session, r"401k\s*rollover", cc.FLOW_TRANSFER)
    body = _net(client)
    assert abs(body["spending"]) < 0.01
    assert abs(body["net"]) < 0.01


def test_lower_priority_rule_wins(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=3000.0, type_="CONTRIBUTION",
         when=m + timedelta(days=3), description="WIDGET CO SETTLEMENT")
    _rule(session, r"widget", cc.FLOW_UNCLASSIFIED, priority=90)
    _rule(session, r"widget\s*co", cc.FLOW_INCOME, priority=10)
    assert abs(_net(client)["income"] - 3000.0) < 0.01


def test_rules_do_not_override_an_existing_pair(session, client):
    """A pair is a structural fact (often a user's own manual exclusion), so
    it outranks a pattern match."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    a = _act(session, acct, amount=-40000.0, type_="WITHDRAWAL",
             when=m + timedelta(days=4), description="WIRE TRANSFER TO BANK")
    a.transfer_pair_id = "MANUAL-abc123"
    session.add(a)
    session.commit()
    _rule(session, r"wire\s*transfer", cc.FLOW_SPENDING)
    body = _net(client)
    assert abs(body["spending"]) < 0.01


# ------------------------------------------------------------------ endpoints
def test_flow_rule_crud(client):
    r = client.post("/api/flow-rules", json={
        "pattern": r"acme\s*payroll", "flow": "income",
        "applies_to": "inflow", "priority": 20, "note": "second job",
    })
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["source"] == "user"

    assert any(x["id"] == rid for x in client.get("/api/flow-rules").json())

    r2 = client.patch(f"/api/flow-rules/{rid}", json={
        "pattern": r"acme\s*payroll|acme\s*bonus", "flow": "income",
        "applies_to": "inflow", "priority": 15,
    })
    assert r2.status_code == 200
    assert r2.json()["priority"] == 15

    assert client.delete(f"/api/flow-rules/{rid}").status_code == 204
    assert not any(x["id"] == rid for x in client.get("/api/flow-rules").json())
    assert client.delete(f"/api/flow-rules/{rid}").status_code == 404


def test_invalid_regex_rejected(client):
    r = client.post("/api/flow-rules", json={
        "pattern": "unclosed(", "flow": "income",
    })
    assert r.status_code == 400
    assert "Invalid regex" in r.json()["detail"]


def test_unknown_flow_rejected(client):
    r = client.post("/api/flow-rules", json={
        "pattern": "whatever", "flow": "not_a_flow",
    })
    assert r.status_code == 422


def test_editing_a_default_marks_it_as_the_users(session, client, shipped):
    from backend.app.engine.cashclass import seed_default_flow_rules
    seed_default_flow_rules(session)
    row = session.exec(
        select(FlowRuleRow).where(FlowRuleRow.source == "default")
    ).first()
    r = client.patch(f"/api/flow-rules/{row.id}", json={
        "pattern": r"acmeco payrun|acmeco\s*inc", "flow": "income",
        "applies_to": "inflow", "priority": 10,
    })
    assert r.status_code == 200
    assert r.json()["source"] == "user"


# ------------------------------------------------------------------- preview
def test_preview_shows_matches_and_net_delta_without_saving(session, client):
    """A regex over money deserves a dry run."""
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=9000.00, type_="CONTRIBUTION",
         when=m + timedelta(days=13),
         description="ACMECO PAYRUN 0001")

    r = client.get("/api/flow-rules/preview"
                   "?pattern=acmeco%20payrun&flow=income&applies_to=inflow")
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True
    assert body["match_count"] == 1
    assert abs(body["net_delta"] - 9000.00) < 0.01
    assert body["samples"][0]["current_flow"] == "unclassified"
    assert body["samples"][0]["new_flow"] == "income"
    # Nothing was persisted.
    assert client.get("/api/flow-rules").json() == []


def test_preview_reports_a_bad_regex_instead_of_500(client):
    r = client.get("/api/flow-rules/preview?pattern=unclosed(&flow=income")
    assert r.status_code == 200
    assert r.json()["valid"] is False
    assert "Invalid regex" in r.json()["error"]


def test_preview_caps_pattern_length_like_save(client):
    """A pattern the save endpoint rejects (max 300) must not preview as
    valid, or Save is enabled for something that can only fail."""
    long = "|".join(f"merchant{i:03d}" for i in range(30))
    assert len(long) > 300
    assert client.get(f"/api/flow-rules/preview?pattern={long}").status_code == 422
    assert client.post("/api/flow-rules", json={
        "pattern": long, "flow": "income", "applies_to": "any"
    }).status_code == 422
    assert client.get(f"/api/flow-rules/preview?pattern={'a' * 300}").status_code == 200


def test_preview_ignores_rows_the_rule_would_not_change(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=-4000.00, type_="WITHDRAWAL",
         when=m + timedelta(days=5), description="LAKESIDE MORTGAGE PMT")
    r = client.get("/api/flow-rules/preview"
                   "?pattern=mortgage&flow=spending&applies_to=outflow").json()
    # Already spending — no change, so not reported as a match.
    assert r["match_count"] == 0
    assert abs(r["net_delta"]) < 0.01


def test_preview_matches_what_saving_the_rule_does(session, client):
    """Paired and archived-account rows never reach a rule, and SimpleFIN
    rules match payee + description, so a preview must run the classifier
    rather than match descriptions."""
    m = _first_of_month(1)

    def sf_account(name, archived=False):
        a = SimpleFINAccountRow(simplefin_id=f"sf-{_uid()}", name=name,
                                org_name="Bank of America", kind="bank",
                                archived=archived)
        session.add(a)
        session.commit()
        session.refresh(a)
        return a

    def sf_tx(account, amount, day, description, payee=None, pair=None):
        session.add(SimpleFINTransactionRow(
            simplefin_id=f"sf-tx-{_uid()}", account_id=account.id,
            posted=datetime.combine(m + timedelta(days=day), time(12, 0),
                                    tzinfo=timezone.utc),
            amount=amount, description=description, payee=payee,
            transfer_pair_id=pair,
        ))
        session.commit()

    live = sf_account("Everyday Checking")
    dead = sf_account("Everyday Checking (old)", archived=True)
    sf_tx(live, 2000.0, 3, "ACME DES:XFER", pair="TXFR-0123456789abcdef")
    sf_tx(dead, 3000.0, 4, "ACME DES:PAY")
    sf_tx(live, 500.0, 5, "DES:PPD", payee="ACME Corp")

    url = "/api/flow-rules/preview?pattern=acme&flow=income&applies_to=inflow"
    body = client.get(url).json()
    assert body["match_count"] == 1
    assert abs(body["net_delta"] - 500.0) < 0.01
    assert body["samples"][0]["description"] == "ACME Corp DES:PPD"

    before = _net(client)["net"]
    assert client.post("/api/flow-rules", json={
        "pattern": "acme", "flow": "income", "applies_to": "inflow",
    }).status_code == 201
    assert abs(_net(client)["net"] - before - body["net_delta"]) < 0.01


def test_preview_respects_higher_priority_saved_rules(session, client):
    m = _first_of_month(1)
    acct = _brokerage(session)
    _act(session, acct, amount=1200.0, type_="CONTRIBUTION",
         when=m + timedelta(days=6), description="ACH CREDIT ACME HOLDINGS")
    _rule(session, "acme", "transfer", applies_to="inflow", priority=10)

    url = "/api/flow-rules/preview?pattern=acme&flow=income&applies_to=inflow"
    # Saved at the default priority, the existing rule still wins.
    assert client.get(url).json()["match_count"] == 0
    # Ahead of it, the candidate takes over.
    r = client.get(url + "&priority=5").json()
    assert r["match_count"] == 1
    assert r["samples"][0]["current_flow"] == "transfer"
    assert abs(r["net_delta"] - 1200.0) < 0.01
