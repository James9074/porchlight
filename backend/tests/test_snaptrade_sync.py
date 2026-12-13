"""SnapTrade sync: account typing, credential scrubbing, snapshot totals,
lock scope and malformed balances."""
import json
import sqlite3
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, PositionRow, SnapshotRow,
)
from backend.app.db.session import DB_PATH
from backend.app.engine.snaptrade_sync import (
    RETIREMENT_ACCOUNT_TYPES, SnapTradeClient, _guess_account_type, reclassify_account_types,
    sync_accounts_and_positions,
)
from backend.app.util.time import today_local
from backend.tests.conftest import FakeSnapTradeAPI


def _wipe(session):
    for model in (SnapshotRow, ActivityRow, PositionRow, AccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()


def _acct(sid, name, amount=100000.0):
    return {
        "id": sid, "name": name, "number": "*****1234",
        "institution_name": "Fidelity",
        "balance": {"total": {"amount": amount, "currency": "USD"}},
    }


def _pos(sym, units, price, code="et", cash=False):
    return {
        "symbol": {"symbol": {
            "symbol": sym, "description": sym, "type": {"code": code},
        }},
        "units": units, "price": price, "average_purchase_price": price,
        "cash_equivalent": cash,
    }


def _today_snap(session, account_id):
    return session.exec(select(SnapshotRow).where(
        SnapshotRow.account_id == account_id,
        SnapshotRow.snapshot_date == today_local(),
    )).first()


# ---------------------------------------------------------------
# The connection link
# ---------------------------------------------------------------
@pytest.mark.parametrize("broker", [None, "FIDELITY"])
def test_link_asks_for_a_read_only_connection(broker):
    """Checked on the request the SDK would send, so a renamed field fails."""
    from snaptrade_client import rest
    sent = []

    def request(self, method, url, **kw):
        sent.append(json.loads(kw["body"]))
        raise ConnectionError("not sent")

    client = SnapTradeClient("id", "key", "me", "s3")
    with patch.object(rest.RESTClientObject, "request", request):
        with pytest.raises(ConnectionError):
            client.get_login_url(broker=broker)
    want = {"connectionType": "read"}
    assert sent == [want | {"broker": broker} if broker else want]


# ---------------------------------------------------------------
# Account typing: employer plans count as retirement
# ---------------------------------------------------------------
@pytest.mark.parametrize("name", [
    "RSP OF SAMPLE CO",
    "WIDGET, LLC RETIREMENT TRUST",
    "Acme 403(b) Plan",
    "City 457(b)",
    "Federal Thrift Savings",
])
def test_employer_plan_names_classify_as_retirement(name):
    t = _guess_account_type(name)
    assert t == "employer_plan"
    assert t in RETIREMENT_ACCOUNT_TYPES


def test_account_numbers_dont_trigger_employer_plan():
    assert _guess_account_type("Individual *****1111") == "taxable"
    assert _guess_account_type("Joint 40300") == "other"
    assert _guess_account_type("ACME CORP 401(K) PLAN") == "traditional_401k"


@pytest.mark.parametrize("name", [
    "State College Savings Plan",
    "Health Savings Plan",
    "Plan 457-001",
])
def test_non_retirement_savings_plans_stay_out_of_retirement(name):
    assert _guess_account_type(name) not in RETIREMENT_ACCOUNT_TYPES


def test_reclassify_fixes_archived_other_rows_and_networth_splits(client, session):
    """Closed plans SnapTrade no longer lists still get re-typed (startup
    reclassify), and /networth then counts them as retirement."""
    _wipe(session)
    rsp = AccountRow(snaptrade_id="plan", name="RSP OF SAMPLE CO",
                     type="other", archived=True)
    session.add(rsp)
    session.commit()
    session.refresh(rsp)
    d = today_local() - timedelta(days=30)
    session.add(SnapshotRow(snapshot_date=d, account_id=rsp.id, total=450000.0,
                            cash=0, equity=450000.0, bond=0, other=0))
    session.commit()

    assert reclassify_account_types(session) == 1
    session.refresh(rsp)
    assert rsp.type == "employer_plan"

    r = client.get(f"/api/networth?account_id={rsp.id}")
    assert r.status_code == 200
    pt = next(p for p in r.json() if p["date"] == d.isoformat())
    assert pt["brokerage_retirement"] == pytest.approx(450000.0)
    assert pt["brokerage_taxable"] == pytest.approx(0.0)


def test_sync_reguesses_other_but_respects_user_type(client, session):
    _wipe(session)
    api = FakeSnapTradeAPI([_acct("plan", "RSP OF SAMPLE CO")])
    row = AccountRow(snaptrade_id="plan", name="RSP OF SAMPLE CO", type="other")
    session.add(row)
    session.commit()
    sync_accounts_and_positions(session, api)
    session.refresh(row)
    assert row.type == "employer_plan"

    # User overrides the guess: neither sync nor reclassify reverts it.
    r = client.patch(f"/api/accounts/{row.id}", json={"type": "other"})
    assert r.status_code == 200
    assert r.json()["type"] == "other"
    session.expire_all()
    sync_accounts_and_positions(session, api)
    assert reclassify_account_types(session) == 0
    session.refresh(row)
    assert row.type == "other"

    assert client.patch(f"/api/accounts/{row.id}",
                        json={"type": "spaceship"}).status_code == 422


# ---------------------------------------------------------------
# userSecret never reaches errors / HTTP details
# ---------------------------------------------------------------
SECRET = "s3cr3t-user-secret-value"
LEAKY_URL = (
    "/api/v1/accounts/acct-1/holdings?userId=someone&userSecret="
    f"{SECRET}&clientId=CLIENT&timestamp=1"
)


def _max_retry_error():
    from urllib3.exceptions import MaxRetryError, NameResolutionError
    return MaxRetryError(None, LEAKY_URL, reason=NameResolutionError(
        "api.snaptrade.invalid", None, "Name or service not known"))


class _LeakyAPI(FakeSnapTradeAPI):
    def get_holdings(self, account_id):
        raise _max_retry_error()

    def get_activities(self, account_ids, start, end):
        raise _max_retry_error()


def test_sync_errors_scrub_user_secret(session):
    _wipe(session)
    from backend.app.engine.snaptrade_sync import full_sync
    assert SECRET in str(_max_retry_error())  # the leak being guarded
    result = full_sync(session, _LeakyAPI([_acct("acct-1", "Brokerage")]))
    assert len(result.errors) == 2
    assert all(SECRET not in e for e in result.errors)
    assert any("userSecret=REDACTED" in e for e in result.errors)


def test_urllib3_retry_warnings_scrub_user_secret(caplog):
    """urllib3 logs every retry with the full request URL at WARNING."""
    import logging
    import urllib3
    from urllib3.exceptions import MaxRetryError
    import backend.app.engine.snaptrade_sync  # noqa: F401 (installs filter)
    pool = urllib3.HTTPConnectionPool("127.0.0.1", port=1)
    with caplog.at_level(logging.DEBUG, logger="urllib3"):
        with pytest.raises(MaxRetryError):
            pool.urlopen("GET", LEAKY_URL, retries=urllib3.Retry(2))
    retries = [r for r in caplog.records if "Retrying" in r.getMessage()]
    assert len(retries) == 2
    assert "userSecret=REDACTED" in retries[0].getMessage()
    assert SECRET not in caplog.text


def test_snaptrade_routes_scrub_user_secret(client):
    with patch("backend.app.api.routes.SnapTradeClient") as cls:
        cls.return_value.list_connections.side_effect = _max_retry_error()
        cls.return_value.get_login_url.side_effect = _max_retry_error()
        cls.return_value.remove_connection.side_effect = _max_retry_error()
        for r in (client.get("/api/snaptrade/connections"),
                  client.get("/api/snaptrade/connect-url"),
                  client.delete("/api/snaptrade/connections/abc")):
            assert r.status_code == 502
            assert SECRET not in r.json()["detail"]
    with patch("backend.app.api.routes.full_sync",
               side_effect=_max_retry_error()):
        r = client.post("/api/sync")
        assert r.status_code == 500
        assert SECRET not in r.json()["detail"]


def test_connections_are_empty_without_snaptrade_keys(client):
    with patch("backend.app.api.routes.SnapTradeClient") as cls:
        cls.return_value.list_connections.side_effect = RuntimeError("no keys")
        r = client.get("/api/snaptrade/connections")
    assert (r.status_code, r.json()) == (200, [])


@pytest.mark.parametrize("mode, delayed", [
    ({"institution": "delayed", "snaptrade": "realtime"}, True),
    ({"institution": "realtime", "snaptrade": "realtime"}, False),
    ("delayed", False),
    (None, False),
])
def test_connections_flag_delayed_institutions(client, mode, delayed):
    """Fidelity hands out end-of-day numbers however often it's asked."""
    item = {"id": "c1", "brokerage": {"name": "Fidelity"}, "disabled": False}
    if mode is not None:
        item["data_freshness_mode"] = mode
    with patch("backend.app.api.routes.SnapTradeClient") as cls:
        cls.return_value.list_connections.return_value = [item]
        r = client.get("/api/snaptrade/connections")
    assert r.status_code == 200
    assert r.json()[0]["delayed"] is delayed


# ---------------------------------------------------------------
# Snapshot total = its own buckets; manual Sync keeps reconcile's work
# ---------------------------------------------------------------
def test_snapshot_total_is_sum_of_buckets(client, session):
    """SnapTrade's balance (100k) is priced at a different time than the
    holdings (40k). The stored total must agree with the buckets."""
    _wipe(session)
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage", amount=100000.0)],
        {"acct-1": {"positions": [
            _pos("SPAXX", 10000, 1.0, code="mmf", cash=True),
            _pos("VTI", 100, 300.0),
        ]}},
    )
    sync_accounts_and_positions(session, api)
    acct = session.exec(select(AccountRow)).one()
    snap = _today_snap(session, acct.id)
    assert snap.total == pytest.approx(40000.0)
    assert snap.total == pytest.approx(
        snap.cash + snap.equity + snap.bond + snap.other)
    assert acct.total == pytest.approx(40000.0)
    alloc = client.get(f"/api/accounts/{acct.id}").json()["allocation"]
    assert sum(v["pct"] for v in alloc.values()) == pytest.approx(100.0)


def test_snapshot_falls_back_to_balance_without_positions(session):
    _wipe(session)
    api = FakeSnapTradeAPI([_acct("acct-1", "Brokerage", amount=1234.0)],
                           {"acct-1": {"positions": []}})
    sync_accounts_and_positions(session, api)
    acct = session.exec(select(AccountRow)).one()
    assert _today_snap(session, acct.id).total == pytest.approx(1234.0)
    assert acct.total == pytest.approx(1234.0)


def test_unpriced_position_falls_back_to_balance(session):
    """A holding SnapTrade sent without a price can't be valued; the
    account must keep its reported balance, not drop to $0."""
    _wipe(session)
    unpriced = _pos("NH0000001", 1000, None, code="oef")
    api = FakeSnapTradeAPI([_acct("acct-1", "Child - 529", amount=20800.00)],
                           {"acct-1": {"positions": [unpriced]}})
    result = sync_accounts_and_positions(session, api)
    acct = session.exec(select(AccountRow)).one()
    snap = _today_snap(session, acct.id)
    assert acct.total == pytest.approx(20800.00)
    assert snap.total == pytest.approx(20800.00)
    assert snap.total == pytest.approx(
        snap.cash + snap.equity + snap.bond + snap.other)
    assert any("NH0000001" in e for e in result.errors)


def test_cash_outside_positions_counts_once(session):
    """Cash SnapTrade reports only under 'balances' is added; Fidelity's
    balances cash that is already the SPAXX position is not added twice."""
    _wipe(session)
    usd = {"code": "USD"}
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Individual", amount=50000.0),
         _acct("acct-2", "Brokerage", amount=40100.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0)],
                    "balances": [{"cash": 20000.0, "currency": usd}]},
         "acct-2": {"positions": [_pos("SPAXX", 10000, 1.0, code="mmf", cash=True),
                                  _pos("VTI", 100, 300.0)],
                    "balances": [{"cash": 10000.0, "currency": usd}]}},
    )
    sync_accounts_and_positions(session, api)
    by_name = {a.name: a for a in session.exec(select(AccountRow)).all()}
    ind, brk = by_name["Individual"], by_name["Brokerage"]
    assert ind.total == pytest.approx(50000.0)
    assert _today_snap(session, ind.id).cash == pytest.approx(20000.0)
    assert brk.total == pytest.approx(40000.0)
    assert _today_snap(session, brk.id).cash == pytest.approx(10000.0)


USD = {"code": "USD"}


class _CachedListAPI(FakeSnapTradeAPI):
    """Like SnapTrade: the account list shows the previous pull's balances
    until the holdings are read."""
    def __init__(self, accounts, holdings, activities=None, before=1.0):
        super().__init__(accounts, holdings, activities)
        self.before, self.pulled, self.lists = before, False, 0

    def list_accounts(self):
        self.lists += 1
        if self.pulled:
            return self._accounts
        return [{**a, "balance": {"total": {"amount": self.before}}} for a in self._accounts]

    def get_holdings(self, account_id):
        self.pulled = True
        return super().get_holdings(account_id)


def _spaxx(units):
    return _pos("SPAXX", units, 1.0, code="mmf", cash=True)


def _positions(session):
    return {p.symbol: p for p in session.exec(select(PositionRow)).all()}


def test_unsettled_buy_counts_once(client, session):
    """Friday's buys already show their shares while SPAXX isn't debited yet:
    the account must not read that much too high."""
    _wipe(session)
    api = _CachedListAPI(
        [_acct("acct-1", "Brokerage", amount=299999.95)],
        {"acct-1": {
            "positions": [_pos("VTI", 780.00, 300.00), _pos("VTI", 20.00, 300.00),
                          _spaxx(66000.00)],
            "balances": [{"cash": 60000.00, "currency": USD}],
        }},
    )
    sync_accounts_and_positions(session, api)
    acct = session.exec(select(AccountRow)).one()
    assert acct.total == pytest.approx(300000.00, abs=0.01)
    held = _positions(session)
    assert held["SPAXX"].units == pytest.approx(60000.00)
    assert held["SPAXX"].avg_cost == pytest.approx(1.0)
    assert held["VTI"].units == pytest.approx(800.00)
    snap = _today_snap(session, acct.id)
    assert snap.cash == pytest.approx(60000.00)
    assert snap.total == pytest.approx(acct.total)
    # The positions the live totals add up agree with the account.
    out = client.get(f"/api/accounts/{acct.id}").json()
    assert sum(p["value"] for p in out["positions"]) == pytest.approx(acct.total, abs=0.02)


@pytest.mark.parametrize("balance, balances", [
    # A money-market fund held beside cash: less cash than the fund is normal.
    (80000.0, [{"cash": 0.0, "currency": USD}]),
    (81000.0, [{"cash": 1000.0, "currency": USD}]),
    # ...even when the balance was priced before a 2% rise.
    (79400.0, [{"cash": 0.0, "currency": USD}]),
    # Nothing to compare with.
    (80000.0, []),
    (80000.0, None),
    (None, [{"cash": 0.0, "currency": USD}]),
    (80000.0, [{"cash": 0.0, "currency": {"code": "CAD"}}]),
    (80000.0, [{"cash": None, "currency": USD}]),
    # A balance that matches neither reading.
    (70000.0, [{"cash": 45000.0, "currency": USD}]),
])
def test_cash_fund_kept_unless_the_balance_confirms_a_debit(session, balance, balances):
    _wipe(session)
    holdings = {"positions": [_pos("VTI", 100, 300.0), _spaxx(50000.0)]}
    if balances is not None:
        holdings["balances"] = balances
    api = FakeSnapTradeAPI([_acct("acct-1", "Brokerage", amount=balance)],
                           {"acct-1": holdings})
    sync_accounts_and_positions(session, api)
    assert _positions(session)["SPAXX"].units == pytest.approx(50000.0)


def test_fund_not_flagged_as_cash_is_never_debited(session):
    """Reported cash only includes funds SnapTrade flags cash_equivalent."""
    _wipe(session)
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage", amount=30000.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0), _pos("VMFXX", 50000.0, 1.0, code="mmf")],
                    "balances": [{"cash": 0.0, "currency": USD}]}},
    )
    sync_accounts_and_positions(session, api)
    held = _positions(session)
    assert held["VMFXX"].units == pytest.approx(50000.0)
    assert held["VMFXX"].category == "cash"


def test_balances_are_reread_only_for_a_gap(session):
    _wipe(session)
    api = _CachedListAPI(
        [_acct("acct-1", "Brokerage", amount=80000.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0), _spaxx(50000.0)],
                    "balances": [{"cash": 50000.0, "currency": USD}]}},
    )
    sync_accounts_and_positions(session, api)
    assert api.lists == 1


def test_failed_reread_keeps_the_positions_as_sent(session):
    _wipe(session)

    class Flaky(_CachedListAPI):
        def list_accounts(self):
            if self.pulled:
                raise RuntimeError("boom userSecret=abc")
            return super().list_accounts()

    api = Flaky(
        [_acct("acct-1", "Brokerage", amount=75000.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0), _spaxx(50000.0)],
                    "balances": [{"cash": 45000.0, "currency": USD}]}},
        before=75000.0,
    )
    result = sync_accounts_and_positions(session, api)
    assert _positions(session)["SPAXX"].units == pytest.approx(50000.0)
    assert result.errors and "abc" not in result.errors[0]


def test_unpriced_holding_leaves_the_cash_fund_alone(session):
    """The other positions can't be summed, so nothing confirms a debit."""
    _wipe(session)
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage", amount=45000.0)],
        {"acct-1": {"positions": [_pos("NH0000001", 10, None, code="oef"), _spaxx(50000.0)],
                    "balances": [{"cash": 45000.0, "currency": USD}]}},
    )
    sync_accounts_and_positions(session, api)
    assert _positions(session)["SPAXX"].units == pytest.approx(50000.0)


def test_spending_the_whole_fund_keeps_it_as_a_cash_fund(session):
    """Margin or a sale can leave less than nothing; the row stays, a cent
    each, so the history rewind still treats its trades as cash."""
    _wipe(session)
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage", amount=29000.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0), _spaxx(5000.0),
                                  _pos("FDRXX", 1000.0, 1.0, code="mmf", cash=True)],
                    "balances": [{"cash": -1000.0, "currency": USD}]}},
    )
    sync_accounts_and_positions(session, api)
    held = _positions(session)
    assert held["SPAXX"].units == pytest.approx(0.01)
    assert held["FDRXX"].units == pytest.approx(0.01)


def test_debit_larger_than_one_fund_spills_into_the_next(session):
    _wipe(session)
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage", amount=30500.0)],
        {"acct-1": {"positions": [_pos("VTI", 100, 300.0), _spaxx(5000.0),
                                  _pos("FDRXX", 1000.0, 1.0, code="mmf", cash=True)],
                    "balances": [{"cash": 500.0, "currency": USD}]}},
    )
    sync_accounts_and_positions(session, api)
    held = _positions(session)
    assert held["SPAXX"].units + held["FDRXX"].units == pytest.approx(500.0)
    assert session.exec(select(AccountRow)).one().total == pytest.approx(30500.0)


def test_unsettled_buy_doesnt_inflate_the_rewound_history(client, session):
    """The reconcile adds an unsettled BUY back to cash. With the fund still
    undebited that counted it twice on every day of the window."""
    _wipe(session)
    today = today_local()
    api = _CachedListAPI(
        [_acct("acct-1", "Brokerage", amount=110 * 310.0 + 5000.0)],
        {"acct-1": {"positions": [_spaxx(8000.0), _pos("VTI", 110, 310.0)],
                    "balances": [{"cash": 5000.0, "currency": USD}]}},
        [{"id": "old", "account": {"id": "acct-1"}, "type": "BUY",
          "trade_date": (today - timedelta(days=60)).isoformat(),
          "symbol": {"symbol": "VTI"}, "units": 100, "price": 250.0, "amount": -25000.0},
         {"id": "new", "account": {"id": "acct-1"}, "type": "BUY",
          "trade_date": (today - timedelta(days=1)).isoformat(),
          "symbol": {"symbol": "VTI"}, "units": 10, "price": 300.0, "amount": -3000.0}],
        before=100 * 300.0 + 8000.0,
    )
    closes = {"VTI": [(today - timedelta(days=n), 310.0) for n in range(30, -1, -1)]}
    with patch("backend.app.api.routes.SnapTradeClient", return_value=api), \
         patch("backend.app.engine.quotes.fetch_daily_closes", return_value=closes):
        assert client.post("/api/sync").status_code == 200
    session.expire_all()
    acct = session.exec(select(AccountRow)).one()
    assert _today_snap(session, acct.id).total == pytest.approx(110 * 310.0 + 5000.0)
    before = session.exec(select(SnapshotRow).where(
        SnapshotRow.account_id == acct.id,
        SnapshotRow.snapshot_date == today - timedelta(days=3),
    )).one()
    assert before.cash == pytest.approx(8000.0)
    assert before.total == pytest.approx(100 * 310.0 + 8000.0)


def test_manual_sync_keeps_reconciled_today_snapshot(client, session):
    """POST /sync re-runs the reconcile, so today's snapshot stays at real
    closes instead of SnapTrade's stale position price."""
    _wipe(session)
    today = today_local()
    api = FakeSnapTradeAPI(
        [_acct("acct-1", "Brokerage")],
        {"acct-1": {"positions": [
            _pos("SPAXX", 5000, 1.0, code="mmf", cash=True),
            _pos("VTI", 100, 300.0),  # SnapTrade's stale price
        ]}},
        [{"id": "buy-1", "account": {"id": "acct-1"}, "type": "BUY",
          "trade_date": (today - timedelta(days=60)).isoformat(),
          "symbol": {"symbol": "VTI"}, "units": 100, "price": 250.0,
          "amount": -25000.0}],
    )
    closes = {"VTI": [(today - timedelta(days=1), 310.0), (today, 310.0)]}
    with patch("backend.app.api.routes.SnapTradeClient", return_value=api), \
         patch("backend.app.engine.quotes.fetch_daily_closes",
               return_value=closes):
        assert client.post("/api/sync").status_code == 200
        acct = session.exec(select(AccountRow)).one()
        session.expire_all()
        assert _today_snap(session, acct.id).total == pytest.approx(
            5000.0 + 100 * 310.0)
        # Pressing Sync again doesn't regress it to the stale 300 price.
        assert client.post("/api/sync").status_code == 200
        session.expire_all()
        assert _today_snap(session, acct.id).total == pytest.approx(
            5000.0 + 100 * 310.0)


# ---------------------------------------------------------------
# No network I/O while the SQLite write lock is held
# ---------------------------------------------------------------
class _LockProbeAPI(FakeSnapTradeAPI):
    """Tries to take the write lock from another connection during each
    holdings call — which only succeeds when the sync isn't holding it."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.lock_free: list[bool] = []

    def get_holdings(self, account_id):
        conn = sqlite3.connect(DB_PATH, timeout=0.1)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.rollback()
            self.lock_free.append(True)
        except sqlite3.OperationalError:
            self.lock_free.append(False)
        finally:
            conn.close()
        return super().get_holdings(account_id)


def test_holdings_fetched_outside_write_transaction(session):
    _wipe(session)
    # Existing rows, so the steady-state (update) path is exercised.
    session.add(AccountRow(snaptrade_id="a1", name="Brokerage", type="taxable"))
    session.add(AccountRow(snaptrade_id="a2", name="ROTH IRA", type="roth_ira"))
    session.commit()
    holdings = {sid: {"positions": [_pos("VTI", 1, 300.0)]} for sid in ("a1", "a2")}
    api = _LockProbeAPI([_acct("a1", "Brokerage"), _acct("a2", "ROTH IRA")], holdings)
    result = sync_accounts_and_positions(session, api)
    assert result.errors == []
    assert api.lock_free == [True, True]


# ---------------------------------------------------------------
# A null balance doesn't abort the sync or zero the account
# ---------------------------------------------------------------
def test_null_balance_total_skips_only_that_account(session):
    _wipe(session)
    bad = AccountRow(snaptrade_id="bad", name="Brokerage", type="taxable",
                     total=500.0)
    session.add(bad)
    session.commit()
    session.refresh(bad)
    accounts = [
        {"id": "bad", "name": "Brokerage", "balance": {"total": None}},
        _acct("good", "ROTH IRA", amount=777.0),
    ]
    result = sync_accounts_and_positions(session, FakeSnapTradeAPI(accounts))
    assert result.accounts_upserted == 2
    assert any("no balance" in e for e in result.errors)
    session.refresh(bad)
    assert bad.total == pytest.approx(500.0)  # not zeroed
    assert _today_snap(session, bad.id) is None
    good = session.exec(select(AccountRow).where(
        AccountRow.snaptrade_id == "good")).one()
    assert _today_snap(session, good.id).total == pytest.approx(777.0)
