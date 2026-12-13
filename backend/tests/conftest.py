"""Pytest fixtures + fake SnapTrade API."""
import os
import tempfile
from datetime import date
import pytest

_tmpdir = tempfile.mkdtemp()
os.environ["FINANCE_DB_PATH"] = os.path.join(_tmpdir, "test_finance.db")
os.environ["FINANCE_ENABLE_CRON"] = "false"
os.environ["AUTH_ENABLED"] = "false"

from sqlmodel import Session
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.db import engine, init_db


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    init_db()
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def session():
    with Session(engine) as s:
        yield s


# -------------------------------------------------------------------
# Fake SnapTrade API for sync tests
# -------------------------------------------------------------------
class FakeSnapTradeAPI:
    def __init__(
        self,
        accounts: list[dict] | None = None,
        holdings: dict[str, dict] | None = None,
        activities: list[dict] | None = None,
    ):
        self._accounts = accounts or []
        self._holdings = holdings or {}
        self._activities = activities or []

    def list_accounts(self):
        return self._accounts

    def get_holdings(self, account_id: str):
        return self._holdings.get(account_id, {"positions": []})

    def get_activities(self, account_ids, start, end):
        return [
            a for a in self._activities
            if (a.get("account") or {}).get("id") in account_ids
        ]


# -------------------------------------------------------------------
# Fake SimpleFIN API for sync tests
# -------------------------------------------------------------------
class FakeSimpleFINAPI:
    """Hands back whatever payload was constructed in the test."""
    def __init__(self, payload: dict | None = None):
        self.payload = payload or {"errors": [], "accounts": []}
        self.calls: list[dict] = []

    def get_accounts(self, start_ts=None, end_ts=None, pending=False, balances_only=False):
        self.calls.append({
            "start_ts": start_ts, "end_ts": end_ts,
            "pending": pending, "balances_only": balances_only,
        })
        return self.payload


@pytest.fixture
def fake_api_basic():
    """One brokerage with SPAXX + VTI; one dividend activity."""
    accounts = [{
        "id": "acct-1",
        "name": "Brokerage",
        "number": "*****1234",
        "institution_name": "Fidelity",
        "balance": {"total": {"amount": 100000.0, "currency": "USD"}},
    }]
    holdings = {
        "acct-1": {
            "positions": [
                {
                    "symbol": {"symbol": {
                        "symbol": "SPAXX", "description": "Money Market",
                        "type": {"code": "mmf"},
                    }},
                    "units": 10000, "price": 1.0, "average_purchase_price": 1.0,
                    "cash_equivalent": True,
                },
                {
                    "symbol": {"symbol": {
                        "symbol": "VTI", "description": "Vanguard Total",
                        "type": {"code": "et"},
                    }},
                    "units": 100, "price": 300.0, "average_purchase_price": 250.0,
                    "cash_equivalent": False,
                },
            ],
        }
    }
    activities = [
        {
            "id": "act-1",
            "account": {"id": "acct-1"},
            "trade_date": "2026-03-15",
            "type": "DIVIDEND",
            "symbol": {"symbol": "VTI"},
            "amount": 125.0,
            "description": "Q1 dividend",
        },
        {
            "id": "act-2",
            "account": {"id": "acct-1"},
            "trade_date": "2026-02-01",
            "type": "CONTRIBUTION",
            "amount": 5000.0,
            "description": "Monthly deposit",
        },
    ]
    return FakeSnapTradeAPI(accounts, holdings, activities)
