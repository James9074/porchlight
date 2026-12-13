"""API endpoint tests."""
from datetime import date, timedelta
from unittest.mock import patch

import pytest


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_list_accounts_empty(client):
    r = client.get("/api/accounts")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_get_account_not_found(client):
    r = client.get("/api/accounts/99999")
    assert r.status_code == 404


def test_projection_empty_portfolio(client):
    r = client.post("/api/projection", json={
        "years": 10, "monthly_contribution": 100,
    })
    assert r.status_code == 200
    data = r.json()
    assert data["starting_value"] == 0
    assert len(data["scenarios"]) == 3
    # Each scenario starts at 0 + contributions
    for s in data["scenarios"]:
        assert s["points"][0]["value"] == 0


def test_projection_rejects_invalid_years(client):
    r = client.post("/api/projection", json={"years": 0})
    assert r.status_code == 422
    r = client.post("/api/projection", json={"years": 100})
    assert r.status_code == 422


def test_projection_rejects_negative_contribution(client):
    r = client.post("/api/projection", json={"monthly_contribution": -100})
    assert r.status_code == 422


def test_growth_requires_end_after_start(client):
    r = client.get("/api/growth?start=2026-12-31&end=2026-01-01")
    assert r.status_code == 400


def test_growth_returns_400_when_no_snapshots(client):
    """Without any snapshot data, growth can't compute a baseline honestly."""
    # This may run after other tests that created snapshots; request an early range
    r = client.get("/api/growth?start=1990-01-01&end=1991-01-01")
    # Either 400 (no snapshot before 1990) or 200 with zeros if the DB happens
    # to be empty mid-suite. Accept either as "didn't fabricate appreciation".
    if r.status_code == 200:
        data = r.json()
        assert data["net_contributions"] == 0
        assert data["dividend_income"] == 0
    else:
        assert r.status_code == 400
        assert "snapshot" in r.json()["detail"].lower()


def test_growth_rejects_huge_range(client):
    r = client.get("/api/growth?start=1900-01-01&end=2099-12-31")
    assert r.status_code == 400


def test_projection_rejects_bad_allocation(client):
    """Regression: contribution_allocation must sum to 1.0."""
    r = client.post("/api/projection", json={
        "contribution_allocation": {"equity": 0.5}  # sums to 0.5, not 1.0
    })
    assert r.status_code == 422

    r = client.post("/api/projection", json={
        "contribution_allocation": {"spaceship": 1.0}  # unknown bucket
    })
    assert r.status_code == 422

    r = client.post("/api/projection", json={
        "contribution_allocation": {"equity": 0.7, "bond": 0.3}  # valid
    })
    assert r.status_code == 200


def test_activities_limit_applied_after_category_filter(client, session, fake_api_basic):
    """Regression: previously limit was applied before filter — asking for 500
    dividends in a 1200-row log would only scan the most recent 500."""
    from backend.app.engine.snaptrade_sync import full_sync
    full_sync(session, fake_api_basic)
    # Only 1 dividend in the fixture; limit=1000 should still return that 1
    r = client.get("/api/activities?category=dividend&limit=1000")
    assert r.status_code == 200
    # All returned rows should actually be dividends
    for a in r.json():
        assert a["category"] == "dividend"


def test_manual_asset_crud(client):
    r = client.post("/api/manual-assets", json={
        "name": "House", "type": "home", "value": 500000, "as_of": "2026-01-01"
    })
    assert r.status_code == 201
    asset_id = r.json()["id"]

    r = client.get("/api/manual-assets")
    assert r.status_code == 200
    assert any(a["id"] == asset_id for a in r.json())

    r = client.delete(f"/api/manual-assets/{asset_id}")
    assert r.status_code == 204

    r = client.delete(f"/api/manual-assets/{asset_id}")
    assert r.status_code == 404


def test_manual_asset_rejects_negative_value(client):
    r = client.post("/api/manual-assets", json={
        "name": "Bad", "type": "home", "value": -100, "as_of": "2026-01-01"
    })
    assert r.status_code == 422


def test_manual_asset_rejects_invalid_type(client):
    r = client.post("/api/manual-assets", json={
        "name": "Bad", "type": "spaceship", "value": 100, "as_of": "2026-01-01"
    })
    assert r.status_code == 422


def test_sync_without_creds_returns_503(client):
    """If the SnapTrade client raises RuntimeError (missing creds), route returns 503."""
    def _raise(*args, **kwargs):
        raise RuntimeError("SnapTrade credentials not configured")

    with patch("backend.app.api.routes.full_sync", side_effect=_raise):
        r = client.post("/api/sync")
        assert r.status_code == 503
        assert "not configured" in r.json()["detail"].lower()


# --------------------------------------------------------------------
# Sync logic tests (using FakeSnapTradeAPI)
# --------------------------------------------------------------------
def test_sync_accounts_and_positions_fake(session, fake_api_basic):
    from backend.app.engine.snaptrade_sync import sync_accounts_and_positions
    result = sync_accounts_and_positions(session, fake_api_basic)
    assert result.accounts_upserted == 1
    assert result.positions_upserted == 2  # SPAXX + VTI
    assert result.snapshots_taken == 1
    assert result.errors == []

    from sqlmodel import select
    from backend.app.db.models import AccountRow, PositionRow
    accts = session.exec(select(AccountRow)).all()
    assert any(a.snaptrade_id == "acct-1" for a in accts)
    positions = session.exec(select(PositionRow)).all()
    symbols = {p.symbol for p in positions}
    assert symbols == {"SPAXX", "VTI"}


def test_sync_activities_fake(session, fake_api_basic):
    from backend.app.engine.snaptrade_sync import (
        sync_accounts_and_positions, sync_activities,
    )
    sync_accounts_and_positions(session, fake_api_basic)
    # Idempotency is the key property: activities with the same snaptrade_id
    # are only inserted once, regardless of how many times sync runs.
    sync_activities(session, fake_api_basic)
    r2 = sync_activities(session, fake_api_basic)
    assert r2.activities_inserted == 0
    # And the two fixture activities should be in the DB (regardless of order)
    from sqlmodel import select
    from backend.app.db.models import ActivityRow
    activities = session.exec(select(ActivityRow)).all()
    snaptrade_ids = {a.snaptrade_id for a in activities}
    assert "act-1" in snaptrade_ids
    assert "act-2" in snaptrade_ids


def test_growth_with_synced_data(client, session, fake_api_basic):
    from backend.app.engine.snaptrade_sync import full_sync
    from datetime import date
    full_sync(session, fake_api_basic)
    # The sync took a snapshot for today. Use today as the reference so
    # value_at(today) returns the real balance, and query back to activity dates.
    today = date.today().isoformat()
    r = client.get(f"/api/growth?start={today}&end={today[:4]}-12-31")
    # Activities fixture has 2026-02-01 and 2026-03-15 events. If today is
    # after those, the [today, year-end] range won't include them — so check
    # a broader range. We expect 400 when no snapshot exists for the early
    # range; otherwise we expect the activities to be summarized correctly.
    r2 = client.get(f"/api/growth?start={today}&end=2030-12-31")
    assert r2.status_code == 200
    # At minimum, totals are non-negative
    data = r2.json()
    assert data["net_contributions"] >= 0
    assert data["dividend_income"] >= 0


# -------------------------------------------------------------------
# /api/manual-assets — closing_cost_pct defaults & net_equity math
# -------------------------------------------------------------------
def test_manual_asset_net_equity_applies_closing_cost(client):
    """`net_equity = value * (1 − closing_cost_pct/100) − mortgage`. Default 10%.

    Selling costs come off the sale price, not the equity: a 10% haircut on
    a $1M home with a $650k loan is $100k, not 10% of the $350k equity."""
    # Create a home with a mortgage; expect default 10% haircut
    r = client.post("/api/manual-assets", json={
        "name": "Home", "type": "home",
        "value": 1_000_000, "as_of": "2026-04-21",
        "mortgage_balance": 650_000,
    })
    assert r.status_code == 201
    body = r.json()
    # Equity 350k, net_equity = 1M × 0.9 − 650k = 250k
    assert body["closing_cost_pct"] == pytest.approx(10.0)
    assert body["equity"] == pytest.approx(350_000.0)
    assert body["net_equity"] == pytest.approx(250_000.0)

    # PATCH to 6% (tighter closing cost)
    r = client.patch(f"/api/manual-assets/{body['id']}", json={"closing_cost_pct": 6})
    assert r.status_code == 200
    body2 = r.json()
    assert body2["closing_cost_pct"] == pytest.approx(6.0)
    assert body2["net_equity"] == pytest.approx(1_000_000.0 * 0.94 - 650_000.0)

    # PATCH to 0 (no haircut)
    r = client.patch(f"/api/manual-assets/{body['id']}", json={"closing_cost_pct": 0})
    assert r.json()["net_equity"] == pytest.approx(350_000.0)


def test_manual_asset_underwater_selling_cost_deepens_loss(client):
    """An underwater asset still pays its selling costs: the haircut must
    make net_equity more negative, not shrink the loss."""
    r = client.post("/api/manual-assets", json={
        "name": "Condo", "type": "home",
        "value": 300_000, "as_of": "2026-04-21",
        "mortgage_balance": 350_000,
    })
    assert r.status_code == 201
    body = r.json()
    assert body["equity"] == pytest.approx(-50_000.0)
    assert body["net_equity"] == pytest.approx(300_000.0 * 0.9 - 350_000.0)
    assert body["net_equity"] < body["equity"]


def test_manual_asset_rejects_out_of_range_closing_cost(client):
    r = client.post("/api/manual-assets", json={
        "name": "Home", "type": "home",
        "value": 500_000, "as_of": "2026-04-21",
        "closing_cost_pct": 120,
    })
    assert r.status_code == 422
    r = client.post("/api/manual-assets", json={
        "name": "Home", "type": "home",
        "value": 500_000, "as_of": "2026-04-21",
        "closing_cost_pct": -5,
    })
    assert r.status_code == 422


# -------------------------------------------------------------------
# /api/cashflow — saving vs spending with rollover exclusion
# -------------------------------------------------------------------
def test_cashflow_excludes_rollover_pair(client, session):
    """A matched withdrawal/contribution pair (a rollover) must be
    filtered out of contributions_in/withdrawals_out. Only real
    external cash flow is counted."""
    from datetime import date as _date
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
    )
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()

    src = AccountRow(snaptrade_id="cf-src", name="Old 401k", type="401k")
    dst = AccountRow(snaptrade_id="cf-dst", name="New 401k", type="401k")
    taxable = AccountRow(snaptrade_id="cf-tax", name="Brokerage", type="taxable")
    for a in (src, dst, taxable): session.add(a)
    session.commit()
    for a in (src, dst, taxable): session.refresh(a)

    # Rollover pair (should be filtered out)
    session.add(ActivityRow(
        snaptrade_id="cf-w", account_id=src.id, trade_date=_date(2026, 3, 1),
        type="WITHDRAWAL", amount=-100000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="cf-c", account_id=dst.id, trade_date=_date(2026, 3, 5),
        type="TRANSFER", amount=100000.0, raw_json="{}",
    ))
    # Real biweekly contributions to brokerage
    session.add(ActivityRow(
        snaptrade_id="cf-real1", account_id=taxable.id, trade_date=_date(2026, 3, 10),
        type="CONTRIBUTION", amount=2000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="cf-real2", account_id=taxable.id, trade_date=_date(2026, 3, 24),
        type="CONTRIBUTION", amount=2000.0, raw_json="{}",
    ))
    # Real withdrawal (e.g. cashed out some VTI to pay bills)
    session.add(ActivityRow(
        snaptrade_id="cf-pull", account_id=taxable.id, trade_date=_date(2026, 3, 15),
        type="WITHDRAWAL", amount=-500.0, raw_json="{}",
    ))
    # Dividend
    session.add(ActivityRow(
        snaptrade_id="cf-div", account_id=taxable.id, trade_date=_date(2026, 3, 20),
        type="DIVIDEND", amount=75.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/cashflow?start=2026-03-01&end=2026-03-31")
    assert r.status_code == 200
    data = r.json()

    # Rollover $100k pair was filtered, biweekly $2k + $2k = $4k real
    assert data["contributions_in"] == pytest.approx(4000.0)
    assert data["withdrawals_out"] == pytest.approx(500.0)
    assert data["dividends"] == pytest.approx(75.0)
    assert data["net_saved"] == pytest.approx(3500.0)
    assert data["rollover_pairs"] == 1

    # Per-account: only the taxable account should appear (src/dst are
    # pure rollover participants in this period)
    assert len(data["by_account"]) == 1
    assert data["by_account"][0]["account_id"] == taxable.id
    assert data["by_account"][0]["net_saved"] == pytest.approx(3500.0)


def test_cashflow_gross_in_out_drops_legs_that_net_to_zero(client, session):
    """A user-paired wash (wire out, deposit back) and an internal journal
    with both legs in scope are not external flows, in /growth, /cashflow or
    its monthly bars."""
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, a2 = _seed_basic_accounts(session)
    rows = [
        ("w-out", a1, _date(2026, 6, 14), "WITHDRAWAL", -40000.0, "MANUAL-abc123"),
        ("w-in", a1, _date(2026, 6, 19), "CONTRIBUTION", 40000.0, "MANUAL-abc123"),
        ("j-out", a1, _date(2026, 6, 8), "WITHDRAWAL", -7000.0, "INTXFR-abc"),
        ("j-in", a2, _date(2026, 6, 8), "CONTRIBUTION", 7000.0, "INTXFR-abc"),
        ("real", a1, _date(2026, 6, 21), "CONTRIBUTION", 2000.0, None),
    ]
    for sid, acct, d, t, amt, pid in rows:
        session.add(ActivityRow(
            snaptrade_id=sid, account_id=acct.id, trade_date=d, type=t,
            amount=amt, transfer_pair_id=pid, raw_json="{}",
        ))
    session.commit()

    cf = client.get("/api/cashflow?start=2026-06-01&end=2026-06-30").json()
    assert cf["contributions_in"] == pytest.approx(2000.0)
    assert cf["withdrawals_out"] == pytest.approx(0.0)
    ts = client.get("/api/cashflow/timeseries?start=2026-06-01&end=2026-06-30").json()
    assert ts["periods"][0]["contributions_in"] == pytest.approx(2000.0)
    assert ts["periods"][0]["withdrawals_out"] == pytest.approx(0.0)
    # One account queried alone: its INTXFR leg really left that account.
    one = client.get(
        f"/api/cashflow?start=2026-06-01&end=2026-06-30&account_id={a1.id}"
    ).json()
    assert one["withdrawals_out"] == pytest.approx(7000.0)
    top = client.get("/api/cashflow/top?start=2026-06-01&end=2026-06-30&direction=out").json()
    assert top == []


def test_cashflow_keeps_manual_leg_whose_partner_is_outside_the_window(client, session):
    """A MANUAL- wash straddling the window start: only the money coming
    back lands in the window, so it is a real inflow to that window.
    /growth (drop_wash_pairs) books it; /cashflow, its timeseries and its
    top list must agree instead of dropping the lone leg."""
    from backend.app.db.models import ActivityRow, SnapshotRow
    from backend.app.util.time import today_local
    a1, _ = _seed_basic_accounts(session)
    today = today_local()
    start = today - timedelta(days=30)
    for i in range(-40, 1):
        d = today + timedelta(days=i)
        v = 50_000.0 if start - timedelta(days=2) <= d < start + timedelta(days=3) else 90_000.0
        session.add(SnapshotRow(snapshot_date=d, account_id=a1.id, total=v, cash=v))
    for sid, d, t, amt in [
        ("ms-out", start - timedelta(days=2), "WITHDRAWAL", -40_000.0),
        ("ms-in", start + timedelta(days=3), "CONTRIBUTION", 40_000.0),
    ]:
        session.add(ActivityRow(
            snaptrade_id=sid, account_id=a1.id, trade_date=d, type=t,
            amount=amt, transfer_pair_id="MANUAL-straddle", raw_json="{}",
        ))
    session.commit()

    qs = f"start={start}&end={today}"
    g = client.get(f"/api/growth?{qs}").json()
    assert g["contributions_in"] == pytest.approx(40_000.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=1)
    cf = client.get(f"/api/cashflow?{qs}").json()
    assert cf["contributions_in"] == pytest.approx(g["contributions_in"])
    assert cf["withdrawals_out"] == pytest.approx(g["withdrawals_out"])
    ts = client.get(f"/api/cashflow/timeseries?{qs}").json()
    assert sum(p["contributions_in"] for p in ts["periods"]) == pytest.approx(40_000.0)
    top = client.get(f"/api/cashflow/top?{qs}&direction=in").json()
    assert [r["amount"] for r in top] == [pytest.approx(40_000.0)]

    # Window covering both legs: the wash nets to zero on both pages.
    wide = f"start={start - timedelta(days=5)}&end={today}"
    assert client.get(f"/api/growth?{wide}").json()["contributions_in"] == pytest.approx(0.0)
    assert client.get(f"/api/cashflow?{wide}").json()["contributions_in"] == pytest.approx(0.0)


def test_cashflow_keeps_cross_account_manual_leg_under_account_filter(client, session):
    """A MANUAL- pair across two accounts: queried for one account, its leg
    really moved money out of that account, as /growth?account_id= says;
    unfiltered, the pair nets to zero."""
    from backend.app.db.models import ActivityRow, SnapshotRow
    from backend.app.util.time import today_local
    a1, a2 = _seed_basic_accounts(session)
    today = today_local()
    start = today - timedelta(days=30)
    for acct in (a1, a2):
        session.add(SnapshotRow(snapshot_date=start - timedelta(days=5),
                                account_id=acct.id, total=50_000.0, cash=50_000.0))
    for sid, acct, t, amt in [
        ("mx-out", a1, "WITHDRAWAL", -8_000.0),
        ("mx-in", a2, "CONTRIBUTION", 8_000.0),
    ]:
        session.add(ActivityRow(
            snaptrade_id=sid, account_id=acct.id, trade_date=start + timedelta(days=10),
            type=t, amount=amt, transfer_pair_id="MANUAL-cross", raw_json="{}",
        ))
    session.commit()

    one = f"start={start}&end={today}&account_id={a1.id}"
    g = client.get(f"/api/growth?{one}").json()
    cf = client.get(f"/api/cashflow?{one}").json()
    assert g["withdrawals_out"] == pytest.approx(8_000.0)
    assert cf["withdrawals_out"] == pytest.approx(g["withdrawals_out"])
    top = client.get(f"/api/cashflow/top?{one}&direction=out").json()
    assert [r["amount"] for r in top] == [pytest.approx(-8_000.0)]

    both = client.get(f"/api/cashflow?start={start}&end={today}").json()
    assert both["withdrawals_out"] == pytest.approx(0.0)
    assert both["contributions_in"] == pytest.approx(0.0)


def test_growth_gross_excludes_rollover_pair_like_cashflow(client, session):
    """A 401(k) rollover (withdrawal, deposits in two other accounts) is
    excluded from /cashflow's gross in/out, and must be from /growth's, or
    the Portfolio and Spending cards disagree. Net
    contributions and appreciation must not move."""
    from backend.app.db.models import ActivityRow, AccountRow, SnapshotRow
    from backend.app.util.time import today_local
    a1, a2 = _seed_basic_accounts(session)
    src = AccountRow(snaptrade_id="ro-src", name="Old 401k", type="401k")
    session.add(src)
    session.commit()
    session.refresh(src)
    today = today_local()
    start = today - timedelta(days=30)
    roll = start + timedelta(days=5)
    for acct, before, after in [(src, 120_000.00, 0.0), (a1, 10_000.0, 12_000.0),
                                (a2, 0.0, 120_000.00)]:
        session.add(SnapshotRow(snapshot_date=start - timedelta(days=5),
                                account_id=acct.id, total=before, cash=before))
        session.add(SnapshotRow(snapshot_date=today, account_id=acct.id,
                                total=after, cash=after))
    for sid, acct, d, t, amt in [
        ("ro-w", src, roll, "WITHDRAWAL", -120_000.00),
        ("ro-d1", a2, roll, "TRANSFER", 75_000.00),
        ("ro-d2", a2, roll, "CONTRIBUTION", 45_000.00),
        ("ro-real", a1, roll, "CONTRIBUTION", 2_000.0),
    ]:
        session.add(ActivityRow(snaptrade_id=sid, account_id=acct.id, trade_date=d,
                                type=t, amount=amt, raw_json="{}"))
    session.commit()

    qs = f"start={start}&end={today}"
    g = client.get(f"/api/growth?{qs}&by_year=true").json()
    cf = client.get(f"/api/cashflow?{qs}").json()
    assert cf["rollover_pairs"] == 1
    assert g["contributions_in"] == pytest.approx(cf["contributions_in"])
    assert g["withdrawals_out"] == pytest.approx(cf["withdrawals_out"])
    assert g["contributions_in"] == pytest.approx(2_000.0)
    assert g["withdrawals_out"] == pytest.approx(0.0)
    assert g["net_contributions"] == pytest.approx(2_000.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    assert sum(y["contributions_in"] for y in g["by_year"]) == pytest.approx(2_000.0)
    assert sum(y["withdrawals_out"] for y in g["by_year"]) == pytest.approx(0.0)

    # Scoped to the source account the money really left it: its partner
    # legs are in other accounts, so the withdrawal stays a gross outflow.
    one = client.get(f"/api/growth?{qs}&account_id={src.id}").json()
    assert one["withdrawals_out"] == pytest.approx(120_000.00)
    assert one["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_growth_partial_rollover_keeps_net_contributions(client, session):
    """A rollover whose deposit is short of the withdrawal (tax withheld)
    takes only the matched amount off each gross leg: the shortfall really
    left, so it stays a withdrawal and never becomes appreciation."""
    from backend.app.db.models import ActivityRow, AccountRow, SnapshotRow
    from backend.app.util.time import today_local
    a1, _ = _seed_basic_accounts(session)
    src = AccountRow(snaptrade_id="rp-src", name="Old 401k", type="401k")
    session.add(src)
    session.commit()
    session.refresh(src)
    today = today_local()
    start = today - timedelta(days=30)
    roll = start + timedelta(days=5)
    for acct, before, after in [(src, 100_000.0, 0.0), (a1, 0.0, 80_000.0)]:
        session.add(SnapshotRow(snapshot_date=start - timedelta(days=5),
                                account_id=acct.id, total=before, cash=before))
        session.add(SnapshotRow(snapshot_date=today, account_id=acct.id,
                                total=after, cash=after))
    for sid, acct, t, amt in [("rp-w", src, "WITHDRAWAL", -100_000.0),
                              ("rp-d", a1, "CONTRIBUTION", 80_000.0)]:
        session.add(ActivityRow(snaptrade_id=sid, account_id=acct.id, trade_date=roll,
                                type=t, amount=amt, raw_json="{}"))
    session.commit()

    g = client.get(f"/api/growth?start={start}&end={today}").json()
    assert g["contributions_in"] == pytest.approx(0.0)
    assert g["withdrawals_out"] == pytest.approx(20_000.0)
    assert g["net_contributions"] == pytest.approx(-20_000.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_growth_rollover_split_across_years_stays_in_each_year(client, session):
    """A rollover straddling Dec 31 nets out of the top-level gross legs
    (both legs in the window) but stays a flow in each year's row, like a
    straddling wash pair: /growth's values carry no transit hold, so Dec 31
    really is $100k lower. Dropping the legs per year (as /cashflow drops
    them by id) would book -100k / +100k of fake appreciation."""
    from datetime import date as _date
    from backend.app.db.models import ActivityRow, SnapshotRow
    from backend.app.util.time import today_local
    src, dst = _seed_basic_accounts(session)
    y = today_local().year
    start, end = _date(y - 1, 12, 2), _date(y, 1, 31)
    for acct, snaps in [(src, [(_date(y - 1, 12, 1), 100_000.0), (_date(y - 1, 12, 30), 0.0)]),
                        (dst, [(_date(y - 1, 12, 1), 0.0), (_date(y, 1, 5), 100_000.0)])]:
        for d, v in snaps:
            session.add(SnapshotRow(snapshot_date=d, account_id=acct.id, total=v, cash=v))
    for sid, acct, d, t, amt in [("rs-w", src, _date(y - 1, 12, 29), "WITHDRAWAL", -100_000.0),
                                 ("rs-d", dst, _date(y, 1, 3), "CONTRIBUTION", 100_000.0)]:
        session.add(ActivityRow(snaptrade_id=sid, account_id=acct.id, trade_date=d,
                                type=t, amount=amt, raw_json="{}"))
    session.commit()

    g = client.get(f"/api/growth?start={start}&end={end}&by_year=true").json()
    assert (g["contributions_in"], g["withdrawals_out"]) == (0.0, 0.0)
    assert g["appreciation"] == pytest.approx(0.0, abs=0.01)
    prev, cur = g["by_year"]
    assert (prev["withdrawals_out"], prev["net_contributions"]) == (100_000.0, -100_000.0)
    assert (cur["contributions_in"], cur["net_contributions"]) == (100_000.0, 100_000.0)
    assert prev["appreciation"] == pytest.approx(0.0, abs=0.01)
    assert cur["appreciation"] == pytest.approx(0.0, abs=0.01)


def test_cashflow_fee_and_dividend_reversals_net_out(client, session):
    """A positive FEE (reversal) and a negative DIVIDEND (reversal) offset
    the originals in /cashflow and its timeseries, as classify_brokerage
    does; abs() summed a -20 fee and its +20 reversal to fees=40."""
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, _ = _seed_basic_accounts(session)
    for sid, d, t, amt in [
        ("fr-fee", _date(2026, 3, 2), "FEE", -20.0),
        ("fr-rev", _date(2026, 3, 9), "FEE", 20.0),
        ("fr-div", _date(2026, 3, 12), "DIVIDEND", 30.0),
        ("fr-dre", _date(2026, 3, 13), "DIVIDEND", -5.0),
    ]:
        session.add(ActivityRow(snaptrade_id=sid, account_id=a1.id, trade_date=d,
                                type=t, amount=amt, raw_json="{}"))
    session.commit()

    qs = "start=2026-03-01&end=2026-03-31"
    cf = client.get(f"/api/cashflow?{qs}").json()
    assert cf["fees"] == pytest.approx(0.0)
    assert cf["dividends"] == pytest.approx(25.0)
    assert cf["net_cashflow"] == pytest.approx(25.0)
    assert cf["by_account"][0]["fees"] == pytest.approx(0.0)
    ts = client.get(f"/api/cashflow/timeseries?{qs}").json()
    assert ts["periods"][0]["fees"] == pytest.approx(0.0)
    assert ts["periods"][0]["dividends"] == pytest.approx(25.0)


# -------------------------------------------------------------------
# /api/cashflow/timeseries — monthly buckets, rollover-excluded
# -------------------------------------------------------------------
def _seed_basic_accounts(session):
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
    )
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()
    a1 = AccountRow(snaptrade_id="ts-a1", name="Brokerage", type="taxable")
    a2 = AccountRow(snaptrade_id="ts-a2", name="Roth", type="roth")
    session.add(a1); session.add(a2); session.commit()
    session.refresh(a1); session.refresh(a2)
    return a1, a2


def test_cashflow_timeseries_buckets_by_month(client, session):
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, _ = _seed_basic_accounts(session)
    # Three months: Feb $1k, Mar nothing, Apr $2k
    session.add(ActivityRow(
        snaptrade_id="m-feb", account_id=a1.id, trade_date=_date(2026, 2, 14),
        type="CONTRIBUTION", amount=1000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="m-apr", account_id=a1.id, trade_date=_date(2026, 4, 1),
        type="CONTRIBUTION", amount=2000.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/cashflow/timeseries?start=2026-02-01&end=2026-04-30")
    assert r.status_code == 200
    data = r.json()
    assert data["granularity"] == "month"
    by_period = {p["period_start"]: p for p in data["periods"]}
    assert by_period["2026-02-01"]["contributions_in"] == pytest.approx(1000.0)
    assert by_period["2026-03-01"]["contributions_in"] == pytest.approx(0.0)  # zero-filled
    assert by_period["2026-04-01"]["contributions_in"] == pytest.approx(2000.0)
    # Three months should yield three buckets (Feb, Mar, Apr)
    assert len(data["periods"]) == 3


def test_cashflow_timeseries_excludes_rollover_spanning_boundary(client, session):
    """A rollover with one leg in-range and one leg outside the window
    must STILL be excluded — `_pair_rollovers` runs against all activities
    before the date filter."""
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, a2 = _seed_basic_accounts(session)
    # Withdrawal Feb 28 (just before window), contribution Mar 4 (in window)
    session.add(ActivityRow(
        snaptrade_id="b-w", account_id=a1.id, trade_date=_date(2026, 2, 28),
        type="WITHDRAWAL", amount=-100000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="b-c", account_id=a2.id, trade_date=_date(2026, 3, 4),
        type="TRANSFER", amount=100000.0, raw_json="{}",
    ))
    # Plus a real $5k contribution in March
    session.add(ActivityRow(
        snaptrade_id="b-real", account_id=a1.id, trade_date=_date(2026, 3, 15),
        type="CONTRIBUTION", amount=5000.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/cashflow/timeseries?start=2026-03-01&end=2026-03-31")
    assert r.status_code == 200
    data = r.json()
    march = data["periods"][0]
    # Only the real $5k counts, NOT the $100k rollover leg
    assert march["contributions_in"] == pytest.approx(5000.0)
    assert data["rollover_pairs"] == 1


def test_cashflow_timeseries_weekly_granularity(client, session):
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, _ = _seed_basic_accounts(session)
    # Saturday → should bucket into Monday's ISO week
    session.add(ActivityRow(
        snaptrade_id="w-sat", account_id=a1.id, trade_date=_date(2026, 4, 18),  # Saturday
        type="CONTRIBUTION", amount=500.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="w-mon", account_id=a1.id, trade_date=_date(2026, 4, 13),  # Monday
        type="CONTRIBUTION", amount=200.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/cashflow/timeseries?start=2026-04-13&end=2026-04-19&granularity=week")
    data = r.json()
    by_period = {p["period_start"]: p for p in data["periods"]}
    # April 13 (Mon) anchors the week. Both activities bucket here.
    assert by_period["2026-04-13"]["contributions_in"] == pytest.approx(700.0)


def test_cashflow_timeseries_rejects_huge_range(client):
    r = client.get("/api/cashflow/timeseries?start=1900-01-01&end=2026-01-01")
    assert r.status_code == 400


def test_cashflow_timeseries_empty_period(client, session):
    _seed_basic_accounts(session)
    r = client.get("/api/cashflow/timeseries?start=2024-06-01&end=2024-06-30")
    assert r.status_code == 200
    data = r.json()
    # Zero-filled June bucket
    assert len(data["periods"]) == 1
    assert data["periods"][0]["contributions_in"] == 0


def test_cashflow_timeseries_rejects_bad_granularity(client):
    r = client.get("/api/cashflow/timeseries?start=2026-01-01&end=2026-12-31&granularity=daily")
    assert r.status_code == 400


# -------------------------------------------------------------------
# /api/cashflow/top — biggest non-rollover activities
# -------------------------------------------------------------------
def test_cashflow_top_orders_and_excludes_rollovers(client, session):
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, a2 = _seed_basic_accounts(session)
    # $100k rollover pair + $5k real contribution + $7k real contribution
    session.add(ActivityRow(
        snaptrade_id="t-w", account_id=a1.id, trade_date=_date(2026, 3, 1),
        type="WITHDRAWAL", amount=-100000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-c", account_id=a2.id, trade_date=_date(2026, 3, 5),
        type="TRANSFER", amount=100000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-r1", account_id=a1.id, trade_date=_date(2026, 3, 10),
        type="CONTRIBUTION", amount=5000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="t-r2", account_id=a1.id, trade_date=_date(2026, 3, 20),
        type="CONTRIBUTION", amount=7000.0, raw_json="{}",
    ))
    session.commit()

    r = client.get("/api/cashflow/top?start=2026-03-01&end=2026-03-31&direction=in")
    assert r.status_code == 200
    data = r.json()
    # Should NOT include the $100k rollover; biggest real = $7k, then $5k
    amounts = [a["amount"] for a in data]
    assert 100000.0 not in amounts
    assert amounts == [7000.0, 5000.0]


def test_cashflow_top_respects_account_filter(client, session):
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, a2 = _seed_basic_accounts(session)
    session.add(ActivityRow(
        snaptrade_id="f-a1", account_id=a1.id, trade_date=_date(2026, 3, 10),
        type="CONTRIBUTION", amount=5000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="f-a2", account_id=a2.id, trade_date=_date(2026, 3, 11),
        type="CONTRIBUTION", amount=8000.0, raw_json="{}",
    ))
    session.commit()
    r = client.get(f"/api/cashflow/top?start=2026-03-01&end=2026-03-31&direction=in&account_id={a1.id}")
    data = r.json()
    assert len(data) == 1
    assert data[0]["account_id"] == a1.id


def test_cashflow_top_direction_out(client, session):
    from datetime import date as _date
    from backend.app.db.models import ActivityRow
    a1, _ = _seed_basic_accounts(session)
    session.add(ActivityRow(
        snaptrade_id="o-w", account_id=a1.id, trade_date=_date(2026, 3, 7),
        type="WITHDRAWAL", amount=-300.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="o-fee", account_id=a1.id, trade_date=_date(2026, 3, 8),
        type="FEE", amount=-9.95, raw_json="{}",
    ))
    session.commit()
    r = client.get("/api/cashflow/top?start=2026-03-01&end=2026-03-31&direction=out")
    data = r.json()
    assert [abs(a["amount"]) for a in data] == [300.0, 9.95]


# -------------------------------------------------------------------
# /api/accounts — archive toggle
# -------------------------------------------------------------------
def test_account_archive_excludes_from_default_list(client, session):
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
    )
    # Wipe dependents first (FKs).
    for model in (SnapshotRow, ActivityRow, PositionRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()
    a = AccountRow(snaptrade_id="archive-test", name="Zombie 401k", type="401k")
    session.add(a)
    session.commit()
    session.refresh(a)

    # Default list includes it
    r = client.get("/api/accounts")
    assert r.status_code == 200
    assert any(x["id"] == a.id for x in r.json())

    # Archive it
    r = client.patch(f"/api/accounts/{a.id}", json={"archived": True})
    assert r.status_code == 200
    assert r.json()["archived"] is True

    # Default list now excludes it
    r = client.get("/api/accounts")
    assert not any(x["id"] == a.id for x in r.json())

    # include_archived=true brings it back
    r = client.get("/api/accounts?include_archived=true")
    assert any(x["id"] == a.id for x in r.json())

    # Unarchive
    r = client.patch(f"/api/accounts/{a.id}", json={"archived": False})
    assert r.status_code == 200
    r = client.get("/api/accounts")
    assert any(x["id"] == a.id for x in r.json())


# -------------------------------------------------------------------
# /api/networth — rollover smoothing + flat back-fill
# -------------------------------------------------------------------
def test_networth_smooths_rollover_transit_and_backfills_account(session, client):
    """A WITHDRAWAL followed by a matching CONTRIBUTION in another account
    shouldn't produce a sharp dip in the aggregate. Also, an account whose
    first snapshot is mid-chart should be back-filled flat so it doesn't
    suddenly "appear" from $0."""
    from datetime import date as _date
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
    )
    # Clean slate — other test fixtures may have left accounts around.
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()

    src = AccountRow(snaptrade_id="src", name="Old 401k", type="401k")
    dst = AccountRow(snaptrade_id="dst", name="New 401k", type="401k")
    session.add(src); session.add(dst); session.commit()
    session.refresh(src); session.refresh(dst)

    # Source account: had $500k for years, withdrawn Jan 20 2026
    # Destination account: received $480k on Jan 26 2026
    # Rollover transit window: Jan 20 - Jan 26
    session.add(ActivityRow(
        snaptrade_id="w1", account_id=src.id, trade_date=_date(2026, 1, 20),
        type="WITHDRAWAL", amount=-500000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="c1", account_id=dst.id, trade_date=_date(2026, 1, 26),
        type="TRANSFER", amount=480000.0, raw_json="{}",
    ))
    # Snapshots: source had $500k on Jan 19 and $0 on Jan 20+; destination
    # $0 through Jan 25 and $480k on Jan 26+.
    for d, total in [(_date(2026, 1, 19), 500000.0), (_date(2026, 1, 20), 0.0),
                     (_date(2026, 1, 26), 0.0), (_date(2026, 2, 1), 0.0)]:
        session.add(SnapshotRow(
            snapshot_date=d, account_id=src.id,
            total=total, cash=total, equity=0.0, bond=0.0, other=0.0,
        ))
    for d, total in [(_date(2026, 1, 26), 480000.0), (_date(2026, 2, 1), 480000.0)]:
        session.add(SnapshotRow(
            snapshot_date=d, account_id=dst.id,
            total=total, cash=0.0, equity=total, bond=0.0, other=0.0,
        ))
    session.commit()

    r = client.get("/api/networth")
    assert r.status_code == 200
    data = {p["date"]: p["total"] for p in r.json()}

    assert "2026-01-19" in data and "2026-01-20" in data and "2026-01-26" in data

    # Pre-rollover: src $500k, dst doesn't exist yet (dst is a rollover
    # destination so we skip back-fill on it).
    assert data["2026-01-19"] == pytest.approx(500000.0, abs=1.0)
    # Transit day: dip is smoothed (src is held at $500k, dst still $0).
    assert data["2026-01-20"] == pytest.approx(500000.0, abs=1.0), (
        f"transit-day dip not smoothed: Jan 20 = {data['2026-01-20']}"
    )
    # Post-rollover: src $0, dst $480k. $20k real loss through the transit
    # (fees/taxes), no phantom spike.
    assert data["2026-01-26"] == pytest.approx(480000.0, abs=1.0)


def test_networth_smooths_split_rollover(session, client):
    """A withdrawal that splits into two deposits (e.g. 401(k) with both
    traditional and Roth money rolling into separate accounts) should also
    be detected and smoothed. One-to-many matching is greedy: accumulate
    nearby deposits until their sum is within ±50% of the withdrawal."""
    from datetime import date as _date
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
    )
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()

    src = AccountRow(snaptrade_id="src-split", name="Old 401k", type="401k")
    d1 = AccountRow(snaptrade_id="dst1", name="New 401k", type="401k")
    d2 = AccountRow(snaptrade_id="dst2", name="New Roth", type="roth")
    for a in (src, d1, d2): session.add(a)
    session.commit()
    for a in (src, d1, d2): session.refresh(a)

    # Source withdraws $80k on Mar 9; splits into $28k → d2 on Mar 12
    # and $52k → d1 on Mar 18. Neither deposit alone matches — they must
    # sum to cover the withdrawal.
    session.add(ActivityRow(
        snaptrade_id="w", account_id=src.id, trade_date=_date(2026, 3, 9),
        type="WITHDRAWAL", amount=-80000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="c1", account_id=d1.id, trade_date=_date(2026, 3, 18),
        type="TRANSFER", amount=52000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="c2", account_id=d2.id, trade_date=_date(2026, 3, 12),
        type="CONTRIBUTION", amount=28000.0, raw_json="{}",
    ))
    session.add(SnapshotRow(snapshot_date=_date(2026, 3, 8), account_id=src.id,
                            total=80000.0, cash=80000.0, equity=0, bond=0, other=0))
    session.add(SnapshotRow(snapshot_date=_date(2026, 3, 9), account_id=src.id,
                            total=0, cash=0, equity=0, bond=0, other=0))
    session.add(SnapshotRow(snapshot_date=_date(2026, 3, 18), account_id=d1.id,
                            total=52000.0, cash=0, equity=52000.0, bond=0, other=0))
    session.add(SnapshotRow(snapshot_date=_date(2026, 3, 12), account_id=d2.id,
                            total=28000.0, cash=0, equity=28000.0, bond=0, other=0))
    # Later snapshots to keep the chart range past transit
    session.add(SnapshotRow(snapshot_date=_date(2026, 4, 2), account_id=src.id,
                            total=0, cash=0, equity=0, bond=0, other=0))
    session.add(SnapshotRow(snapshot_date=_date(2026, 4, 2), account_id=d1.id,
                            total=52000.0, cash=0, equity=52000.0, bond=0, other=0))
    session.add(SnapshotRow(snapshot_date=_date(2026, 4, 2), account_id=d2.id,
                            total=28000.0, cash=0, equity=28000.0, bond=0, other=0))
    session.commit()

    data = {p["date"]: p["total"] for p in client.get("/api/networth").json()}

    # Pre-rollover: $80k (source only; both destinations are rollover-sinks
    # so they don't back-fill).
    assert data["2026-03-08"] == pytest.approx(80000.0, abs=1.0)
    # Transit days (from Mar 9 until the last leg lands on Mar 18): source
    # is held at $80k, destinations are still empty. Total stays ~$80k.
    for d in ("2026-03-09", "2026-03-12"):
        assert data[d] == pytest.approx(80000.0, abs=1.0), (
            f"{d} = {data[d]}, expected ~80000"
        )
    # After all legs settle (Apr 2): src 0 + d1 52k + d2 28k = $80k
    assert data["2026-04-02"] == pytest.approx(80000.0, abs=1.0)


# -------------------------------------------------------------------
# /api/intraday — live_value computation
# -------------------------------------------------------------------
def test_intraday_live_value_covered_and_cash(client, session, fake_api_basic):
    """live_value = units × live_price (covered) + stored (cash/uncovered).

    fake_api_basic seeds one account with 100 VTI @ stored price $300 and
    10000 SPAXX cash @ $1. If Yahoo says VTI is now $310, live_value
    should be 100×$310 + 10000×$1 = $41,000 (vs the stored $40,000).
    """
    from backend.app.engine.snaptrade_sync import full_sync
    from backend.app.engine.quotes import Quote
    full_sync(session, fake_api_basic)

    fake_vti = Quote(
        symbol="VTI", price=310.0, open=305.0, previous_close=305.0,
        change=5.0, change_pct=5.0 / 305.0 * 100, market_state="REGULAR",
    )

    with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": fake_vti}):
        r = client.get("/api/intraday")
    assert r.status_code == 200
    data = r.json()

    # 100 × $310 live + 10000 × $1 cash = $41,000
    assert data["live_value"] == 41000.0
    # Covered (stored VTI) = 100 × $300 = $30,000
    assert data["covered_value"] == 30000.0
    # Uncovered = 0 (SPAXX is cash_equivalent, not uncovered)
    assert data["uncovered_value"] == 0.0
    # Today's change = (310 - 305) × 100 = $500 (Fidelity convention)
    assert data["total_change"] == 500.0

    # Per-account breakdown should also expose live_value
    assert len(data["by_account"]) == 1
    acct = data["by_account"][0]
    assert acct["live_value"] == 41000.0
    assert acct["change"] == 500.0

    # change_pct is over the whole account's opening value (VTI at the
    # previous close + the cash), as /accounts-change measures it — not
    # over VTI alone (500 / 30,500 = 1.639%).
    opening = 100 * 305.0 + 10000.0
    assert acct["change_pct"] == pytest.approx(500.0 / opening * 100, abs=1e-3)
    assert data["total_change_pct"] == pytest.approx(500.0 / opening * 100, abs=1e-3)
    assert opening == pytest.approx(acct["live_value"] - acct["change"])


def test_intraday_change_pct_is_not_pre_rounded(client, session, fake_api_basic):
    """Regression: change_pct went out rounded to 3 places and the UI
    rounded again to 2, so an exact -0.43537% sent as -0.435 showed
    -0.43% beside a -0.44% position."""
    from backend.app.engine.snaptrade_sync import full_sync
    from backend.app.engine.quotes import Quote
    full_sync(session, fake_api_basic)

    # 100 VTI 305 -> 303.2368 on a $40,500 opening: -176.32 = -0.43537%.
    fake_vti = Quote(
        symbol="VTI", price=303.2368, open=305.0, previous_close=305.0,
        change=-1.7632, change_pct=-1.7632 / 305.0 * 100, market_state="REGULAR",
    )
    with patch("backend.app.api.routes.fetch_quotes", return_value={"VTI": fake_vti}):
        data = client.get("/api/intraday").json()

    exact = -176.32 / 40500.0 * 100
    acct = data["by_account"][0]
    assert acct["change_pct"] == pytest.approx(exact, abs=1e-9)
    assert round(acct["change_pct"], 2) == -0.44
    assert data["total_change_pct"] == pytest.approx(exact, abs=1e-9)
    vti = next(q for q in data["by_symbol"] if q["symbol"] == "VTI")
    assert vti["change_pct"] == pytest.approx(fake_vti.change_pct, abs=1e-12)


def test_intraday_live_value_no_quotes(client, session, fake_api_basic):
    """When Yahoo returns nothing, live_value falls back to stored values.

    Guards against the yfinance-broken scenario (where every symbol fails)
    silently turning live totals into $0.
    """
    from backend.app.engine.snaptrade_sync import full_sync
    full_sync(session, fake_api_basic)

    with patch("backend.app.api.routes.fetch_quotes", return_value={}):
        r = client.get("/api/intraday")
    assert r.status_code == 200
    data = r.json()

    # VTI ($30k stored) + SPAXX ($10k cash) = $40k
    assert data["live_value"] == 40000.0
    assert data["covered_value"] == 0.0
    assert data["uncovered_value"] == 30000.0  # VTI is now uncovered
    assert data["total_change"] == 0.0


def test_intraday_live_value_accounts_uniformly_listed(client, session, fake_api_basic):
    """Every account with positions gets a by_account entry, even fully
    uncovered ones — so the frontend can read live_value without
    special-casing missing accounts.
    """
    from backend.app.engine.snaptrade_sync import full_sync
    full_sync(session, fake_api_basic)

    # No quotes returned → brokerage is fully uncovered. Still expect it
    # in by_account with live_value = stored.
    with patch("backend.app.api.routes.fetch_quotes", return_value={}):
        r = client.get("/api/intraday")
    data = r.json()
    assert len(data["by_account"]) == 1
    assert data["by_account"][0]["live_value"] == 40000.0


def _wipe_accounts_and_positions(session):
    from sqlmodel import select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
    )
    for row in session.exec(select(SnapshotRow)).all():
        session.delete(row)
    for row in session.exec(select(ActivityRow)).all():
        session.delete(row)
    for row in session.exec(select(PositionRow)).all():
        session.delete(row)
    for row in session.exec(select(AccountRow)).all():
        session.delete(row)
    session.commit()


def test_intraday_mutual_fund_estimated_via_etf_proxy(client, session):
    """Mutual funds with an ETF proxy use the ETF's % change as estimated
    intraday move. Mutual fund NAVs only update at 4pm ET, so yfinance's
    fund quote always shows $0 change during the session — the proxy is
    the only way to get a meaningful intraday read.

    Verifies:
      - estimated_value > 0, covered_value == 0 for the proxy-only account
      - live_value reflects (1 + proxy_pct) × stored
      - total_change picks up the estimated contribution
      - by_symbol entry carries proxy_symbol
    """
    from backend.app.db.models import AccountRow, PositionRow
    from backend.app.engine.quotes import Quote

    _wipe_accounts_and_positions(session)
    acct = AccountRow(
        snaptrade_id="401k-1", name="401(k)", institution="Fidelity",
        number="*****0001", total=100_000.0,
    )
    session.add(acct)
    session.commit()
    session.refresh(acct)
    pos = PositionRow(
        account_id=acct.id, symbol="FSPGX",
        description="Fidelity Large Cap Growth Index",
        units=1000.0, price=100.0, cost_basis=80.0,
        cash_equivalent=False, category="equity",
    )
    session.add(pos)
    session.commit()

    # IWF up 1% → $1,000 estimated change on $100k stored.
    fake_iwf = Quote(
        symbol="IWF", price=303.0, open=300.0, previous_close=300.0,
        change=3.0, change_pct=1.0, market_state="REGULAR",
    )

    with patch(
        "backend.app.api.routes.fetch_quotes",
        return_value={"IWF": fake_iwf},
    ):
        r = client.get("/api/intraday")

    assert r.status_code == 200
    data = r.json()
    assert data["estimated_value"] == 100_000.0
    assert data["covered_value"] == 0.0
    assert data["uncovered_value"] == 0.0
    assert data["total_change"] == 1000.0  # 1% × $100k
    assert data["live_value"] == 101_000.0  # stored × (1 + 1%)

    assert len(data["by_account"]) == 1
    a = data["by_account"][0]
    assert a["estimated_value"] == 100_000.0
    assert a["live_value"] == 101_000.0
    assert a["change"] == 1000.0

    assert len(data["by_symbol"]) == 1
    s = data["by_symbol"][0]
    assert s["symbol"] == "FSPGX"
    assert s["proxy_symbol"] == "IWF"
    assert s["change_pct"] == 1.0
    assert s["value_change"] == 1000.0


def test_intraday_proxy_takes_precedence_over_stale_fund_quote(client, session):
    """If yfinance happens to return a quote for the mutual fund itself,
    the proxy still wins. Mutual-fund NAVs are stale during the session,
    so trusting yfinance for FSPGX would silently zero out the contribution.
    """
    from backend.app.db.models import AccountRow, PositionRow
    from backend.app.engine.quotes import Quote

    _wipe_accounts_and_positions(session)
    acct = AccountRow(
        snaptrade_id="401k-2", name="401(k)", institution="Fidelity",
        number="*****0002", total=50_000.0,
    )
    session.add(acct); session.commit(); session.refresh(acct)
    pos = PositionRow(
        account_id=acct.id, symbol="FSPGX", description="FSPGX",
        units=500.0, price=100.0, cost_basis=80.0,
        cash_equivalent=False, category="equity",
    )
    session.add(pos); session.commit()

    # Yahoo returns FSPGX with $0 change (stale NAV) AND IWF with -2%.
    stale_fspgx = Quote(
        symbol="FSPGX", price=100.0, open=100.0, previous_close=100.0,
        change=0.0, change_pct=0.0, market_state="REGULAR",
    )
    fake_iwf = Quote(
        symbol="IWF", price=294.0, open=300.0, previous_close=300.0,
        change=-6.0, change_pct=-2.0, market_state="REGULAR",
    )

    with patch(
        "backend.app.api.routes.fetch_quotes",
        return_value={"FSPGX": stale_fspgx, "IWF": fake_iwf},
    ):
        r = client.get("/api/intraday")

    data = r.json()
    # Proxy wins: -2% × $50k = -$1000, NOT $0.
    assert data["total_change"] == -1000.0
    assert data["estimated_value"] == 50_000.0
    assert data["covered_value"] == 0.0


def _seed_fspgx_401k(session, price=49.00):
    from backend.app.db.models import AccountRow, PositionRow

    _wipe_accounts_and_positions(session)
    acct = AccountRow(
        snaptrade_id="401k-nav", name="401(k)", institution="Fidelity",
        number="*****0003", total=1000.0 * price,
    )
    session.add(acct); session.commit(); session.refresh(acct)
    session.add(PositionRow(
        account_id=acct.id, symbol="FSPGX", description="FSPGX",
        units=1000.0, price=price, cost_basis=30.0,
        cash_equivalent=False, category="equity",
    ))
    session.commit()
    return acct


def test_intraday_proxy_applies_to_fund_nav_not_stale_stored_price(client, session):
    """SnapTrade's stored FSPGX price runs a session or two behind Yahoo's
    NAV. The proxy move must be applied to the fund's latest NAV, not the
    stored price — otherwise a whole session's NAV move goes missing."""
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _seed_fspgx_401k(session, price=49.00)  # two NAVs old
    today = today_local()
    # Fund's latest NAV is yesterday's; the proxy is pricing today.
    fspgx = Quote(
        symbol="FSPGX", price=50.00, open=50.00, previous_close=49.00,
        change=1.00, change_pct=2.041, market_state="REGULAR",
        as_of=today - timedelta(days=1),
    )
    iwf = Quote(
        symbol="IWF", price=99.60, open=99.8, previous_close=100.00,
        change=-0.40, change_pct=-0.400, market_state="REGULAR", as_of=today,
    )
    with patch("backend.app.api.routes.fetch_quotes",
               return_value={"FSPGX": fspgx, "IWF": iwf}), \
         patch("backend.app.api.routes.last_trading_date", return_value=today):
        data = client.get("/api/intraday").json()

    base = 1000.0 * 50.00
    a = data["by_account"][0]
    assert a["live_value"] == pytest.approx(base * (1 - 0.00400), abs=0.01)
    assert a["change"] == pytest.approx(base * -0.00400, abs=0.01)
    assert a["estimated_value"] == pytest.approx(base, abs=0.01)
    s = data["by_symbol"][0]
    assert s["proxy_symbol"] == "IWF"
    assert s["price"] == 50.00
    assert s["previous_close"] == 50.00


def test_intraday_posted_nav_is_used_directly_without_proxy(client, session):
    """After the fund's NAV for the proxy's session posts (~6pm ET), the
    fund quote already carries the day's move: value it directly rather
    than applying the proxy move a second time."""
    from backend.app.engine.quotes import Quote
    from backend.app.util.time import today_local

    _seed_fspgx_401k(session, price=49.00)
    today = today_local()
    fspgx = Quote(
        symbol="FSPGX", price=49.80, open=49.80, previous_close=50.00,
        change=-0.20, change_pct=-0.400, market_state="POST", as_of=today,
    )
    iwf = Quote(
        symbol="IWF", price=99.60, open=99.8, previous_close=100.00,
        change=-0.40, change_pct=-0.400, market_state="POST", as_of=today,
    )
    with patch("backend.app.api.routes.fetch_quotes",
               return_value={"FSPGX": fspgx, "IWF": iwf}), \
         patch("backend.app.api.routes.last_trading_date", return_value=today):
        data = client.get("/api/intraday").json()

    a = data["by_account"][0]
    assert a["live_value"] == pytest.approx(1000.0 * 49.80, abs=0.01)
    assert a["change"] == pytest.approx(1000.0 * -0.20, abs=0.01)
    assert a["estimated_value"] == 0.0
    assert data["by_symbol"][0]["proxy_symbol"] is None


def test_intraday_excludes_archived_accounts(client, session, fake_api_basic):
    """An archived account's positions (sync keeps refreshing them) must
    not leak into live totals that /accounts and /networth exclude."""
    from backend.app.db.models import AccountRow, PositionRow
    from backend.app.engine.snaptrade_sync import full_sync
    _wipe_accounts_and_positions(session)
    full_sync(session, fake_api_basic)

    old = AccountRow(snaptrade_id="archived-1", name="Old", archived=True, total=50_000.0)
    session.add(old); session.commit(); session.refresh(old)
    session.add(PositionRow(
        account_id=old.id, symbol="SPAXX", units=50_000.0, price=1.0,
        cash_equivalent=True, category="cash",
    ))
    session.commit()

    with patch("backend.app.api.routes.fetch_quotes", return_value={}):
        data = client.get("/api/intraday").json()

    # Only the live brokerage: VTI $30k stored + SPAXX $10k cash.
    assert data["live_value"] == 40000.0
    assert old.id not in {a["account_id"] for a in data["by_account"]}


# -------------------------------------------------------------------
# /api/networth — brokerage split powering the "by source" breakdown
# -------------------------------------------------------------------
def test_networth_splits_brokerage_by_tax_treatment(session, client):
    """The by-source chart stacks retirement / taxable / bank as
    separate bands, so the two brokerage fields must (a) route each account
    by its live `type` and (b) sum to the brokerage component of `total`.
    If they don't, the stacked view silently disagrees with the line it
    replaces."""
    from datetime import date as _date
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
        SimpleFINAccountRow, SimpleFINSnapshotRow,
    )
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, SimpleFINSnapshotRow,
                  SimpleFINAccountRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()

    ira = AccountRow(snaptrade_id="r1", name="Roth IRA", type="roth_ira")
    k401 = AccountRow(snaptrade_id="r2", name="401k", type="traditional_401k")
    brk = AccountRow(snaptrade_id="t1", name="Brokerage", type="taxable")
    # No type at all must not vanish from the stack — it counts as taxable.
    untyped = AccountRow(snaptrade_id="t2", name="Mystery", type=None)
    for a in (ira, k401, brk, untyped):
        session.add(a)
    session.commit()
    for a in (ira, k401, brk, untyped):
        session.refresh(a)

    d = _date(2026, 3, 2)
    for acct, total in [(ira, 100_000.0), (k401, 250_000.0),
                        (brk, 40_000.0), (untyped, 5_000.0)]:
        session.add(SnapshotRow(
            snapshot_date=d, account_id=acct.id,
            total=total, cash=total, equity=0.0, bond=0.0, other=0.0,
        ))

    # A bank account, so `total` carries non-brokerage
    # money the split must exclude rather than absorb.
    bank = SimpleFINAccountRow(
        simplefin_id="sf1", name="Checking", kind="depository",
    )
    session.add(bank)
    session.commit()
    session.refresh(bank)
    session.add(SimpleFINSnapshotRow(
        snapshot_date=d, simplefin_account_id=bank.id,
        balance=12_000.0, kind="depository",
    ))
    session.commit()

    point = next(
        p for p in client.get("/api/networth").json() if p["date"] == "2026-03-02"
    )

    assert point["brokerage_retirement"] == pytest.approx(350_000.0, abs=1.0)
    assert point["brokerage_taxable"] == pytest.approx(45_000.0, abs=1.0)

    # The invariant the stacked chart rests on: every source band summed
    # reproduces the net-worth line exactly.
    stacked = (
        point["brokerage_retirement"]
        + point["brokerage_taxable"]
        + point["simplefin_assets"]
        + point["simplefin_liabilities"]
    )
    assert stacked == pytest.approx(point["total"], abs=0.01)


def test_networth_split_holds_through_rollover_transit(session, client):
    """During a rollover the source account is held at its pre-withdrawal
    value so the line stays continuous. The split has to apply the same
    hold, or the bands stop adding up to `total` on exactly the days the
    smoothing kicks in."""
    from datetime import date as _date
    from sqlmodel import select as _select
    from backend.app.db.models import (
        AccountRow, PositionRow, ActivityRow, SnapshotRow,
        ManualAssetRow,
        SimpleFINAccountRow, SimpleFINSnapshotRow,
    )
    for model in (SnapshotRow, ActivityRow, PositionRow,
                  ManualAssetRow, SimpleFINSnapshotRow,
                  SimpleFINAccountRow, AccountRow):
        for row in session.exec(_select(model)).all():
            session.delete(row)
    session.commit()

    src = AccountRow(snaptrade_id="s1", name="Old 401k", type="traditional_401k")
    dst = AccountRow(snaptrade_id="s2", name="New IRA", type="traditional_ira")
    session.add(src); session.add(dst); session.commit()
    session.refresh(src); session.refresh(dst)

    session.add(ActivityRow(
        snaptrade_id="w9", account_id=src.id, trade_date=_date(2026, 1, 20),
        type="WITHDRAWAL", amount=-500_000.0, raw_json="{}",
    ))
    session.add(ActivityRow(
        snaptrade_id="c9", account_id=dst.id, trade_date=_date(2026, 1, 26),
        type="TRANSFER", amount=480_000.0, raw_json="{}",
    ))
    for dd, total in [(_date(2026, 1, 19), 500_000.0), (_date(2026, 1, 20), 0.0),
                      (_date(2026, 1, 26), 0.0)]:
        session.add(SnapshotRow(
            snapshot_date=dd, account_id=src.id,
            total=total, cash=total, equity=0.0, bond=0.0, other=0.0,
        ))
    for dd, total in [(_date(2026, 1, 26), 480_000.0)]:
        session.add(SnapshotRow(
            snapshot_date=dd, account_id=dst.id,
            total=total, cash=0.0, equity=total, bond=0.0, other=0.0,
        ))
    session.commit()

    by_date = {p["date"]: p for p in client.get("/api/networth").json()}

    for iso in ("2026-01-19", "2026-01-20", "2026-01-26"):
        p = by_date[iso]
        assert (
            p["brokerage_retirement"] + p["brokerage_taxable"]
            == pytest.approx(p["total"], abs=0.01)
        ), f"bands don't sum to total on {iso}"

    # Both accounts are retirement vehicles, so the held transit value
    # stays in the retirement band rather than leaking into taxable.
    assert by_date["2026-01-20"]["brokerage_retirement"] == pytest.approx(
        500_000.0, abs=1.0
    )
    assert by_date["2026-01-20"]["brokerage_taxable"] == pytest.approx(0.0, abs=1.0)


def test_connection_pool_covers_the_worker_threads():
    """With fewer connections than threads, a burst of parallel reads leaves every
    thread waiting for a connection whose owner needs a thread to return it."""
    from backend.app.db.session import engine
    assert engine.pool.size() + engine.pool._max_overflow >= 40
