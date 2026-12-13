"""Out-of-range / null / non-finite client input must answer 4xx, never 500,
and must never be persisted (a stored inf 500s every later GET)."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from backend.app.api.schemas import ProjectionRequest
from backend.app.db.models import ManualAssetRow
from backend.app.main import app
from backend.app.util.time import today_local

JSON = {"content-type": "application/json"}
BIG = 2**63  # one past SQLite's int64


@pytest.fixture
def client():
    # Surface 500s as status codes instead of re-raising in the test.
    return TestClient(app, raise_server_exceptions=False)


def _wipe(session):
    for model in (ManualAssetRow,):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()


@pytest.fixture(autouse=True)
def clean_slate(session):
    _wipe(session)
    yield
    _wipe(session)


def _seed_asset(client) -> int:
    r = client.post("/api/manual-assets", json={
        "name": "House", "type": "home", "value": 500_000,
        "as_of": today_local().isoformat(),
    })
    assert r.status_code == 201
    return r.json()["id"]


@pytest.mark.parametrize("url", [
    f"/api/accounts/{BIG}",
    f"/api/networth?account_id={BIG}",
    f"/api/activities?account_id={BIG}",
    f"/api/growth?account_id={BIG}&start=2026-01-01&end=2026-06-01",
    f"/api/simplefin/accounts/{BIG}/history",
    "/api/simplefin/top-purchases?start=9999-12-01&end=9999-12-31",
    "/api/cashflow/net?start=0001-01-01&end=0001-01-31",
    "/api/cashflow/timeseries?start=9999-12-01&end=9999-12-31",
])
def test_out_of_range_ids_and_dates_are_4xx(client, url):
    r = client.get(url)
    assert 400 <= r.status_code < 500, (url, r.status_code)


def test_transactions_end_at_date_max_is_a_valid_bound(client):
    # `end + 1 day` overflowed at date.max; it's an "everything" upper bound.
    r = client.get("/api/simplefin/transactions?end=9999-12-31")
    assert r.status_code == 200


def test_transactions_end_bound_is_inclusive_of_the_whole_day(client, session):
    from datetime import datetime, timezone
    from backend.app.db.models import SimpleFINAccountRow, SimpleFINTransactionRow
    day = today_local() - timedelta(days=3)
    acct = SimpleFINAccountRow(simplefin_id="iv-acct", name="IV Checking", balance=0.0)
    session.add(acct)
    session.commit()
    session.refresh(acct)
    late = datetime.combine(day, datetime.max.time().replace(microsecond=0), tzinfo=timezone.utc)
    nxt = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    rows = [
        SimpleFINTransactionRow(simplefin_id="iv-late", account_id=acct.id, posted=late,
                                amount=-1.0, description="late"),
        SimpleFINTransactionRow(simplefin_id="iv-next", account_id=acct.id, posted=nxt,
                                amount=-2.0, description="next"),
    ]
    session.add_all(rows)
    session.commit()
    try:
        r = client.get(f"/api/simplefin/transactions?end={day.isoformat()}&account_id={acct.id}")
        assert r.status_code == 200
        assert [t["description"] for t in r.json()] == ["late"]
    finally:
        for row in rows:
            session.delete(row)
        session.commit()
        session.delete(acct)
        session.commit()


@pytest.mark.parametrize("field", ["name", "type", "value", "as_of", "closing_cost_pct"])
def test_manual_asset_patch_null_required_field_is_422(client, field):
    aid = _seed_asset(client)
    r = client.patch(f"/api/manual-assets/{aid}", json={field: None})
    assert r.status_code == 422
    assert client.get("/api/manual-assets").status_code == 200


@pytest.mark.parametrize("field", ["notes", "source_url", "mortgage_balance"])
def test_manual_asset_patch_null_clearable_field_still_ok(client, field):
    aid = _seed_asset(client)
    r = client.patch(f"/api/manual-assets/{aid}", json={field: None})
    assert r.status_code == 200
    assert r.json()[field] is None


@pytest.mark.parametrize("body", ['{"value": 1e400}', '{"value": NaN}',
                                  '{"mortgage_balance": Infinity}'])
def test_manual_asset_non_finite_is_422_and_not_persisted(client, body):
    aid = _seed_asset(client)
    r = client.patch(f"/api/manual-assets/{aid}", content=body, headers=JSON)
    assert r.status_code == 422
    r = client.get("/api/manual-assets")
    assert r.status_code == 200
    assert [a["value"] for a in r.json()] == [500_000]
    r = client.post("/api/manual-assets", headers=JSON, content=(
        '{"name": "X", "type": "other", "value": Infinity, '
        f'"as_of": "{today_local().isoformat()}"}}'))
    assert r.status_code == 422


def test_an_overflow_that_is_not_the_clients_is_500_not_422():
    # Only client-supplied out-of-range values (int64 ids, date.min/max math)
    # are a 422; a float overflow on stored data is a server fault.
    import asyncio
    from starlette.requests import Request
    from backend.app.main import _overflow_to_422
    req = Request({"type": "http", "method": "GET", "path": "/api/networth", "headers": [],
                   "query_string": b"", "server": ("testserver", 80), "scheme": "http"})
    for message, status in [
        ("cannot convert float infinity to integer", 500),
        ("Python int too large to convert to SQLite INTEGER", 422),
        ("date value out of range", 422),
    ]:
        assert asyncio.run(_overflow_to_422(req, OverflowError(message))).status_code == status


@pytest.mark.parametrize("body", [
    '{"contribution_allocation": {"equity": NaN}}',
    '{"contribution_allocation": {"equity": NaN, "bond": 0.5}}',
    '{"monthly_contribution": Infinity}',
    '{"monthly_contribution": 1e308}',
])
def test_projection_non_finite_or_overflowing_body_is_422(client, body):
    r = client.post("/api/projection", content=body, headers=JSON)
    assert r.status_code == 422


def test_projection_large_but_sane_contribution_still_ok(client):
    r = client.post("/api/projection", json={
        "years": 60, "monthly_contribution": 10_000_000,
    })
    assert r.status_code == 200


def test_allocation_validator_rejects_nan_on_its_own():
    # allow_inf_nan=False rejects NaN first; the sum check must still not be
    # NaN-blind if that ever changes (every comparison with NaN is False).
    for alloc in ({"equity": float("nan")}, {"equity": float("nan"), "bond": 0.5}):
        req = ProjectionRequest.model_construct(contribution_allocation=alloc)
        with pytest.raises(ValueError):
            req._validate_allocation()
