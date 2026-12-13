"""Tests for /api/cash-drag and the cash_drag engine module."""
from datetime import date
from unittest.mock import patch

import pytest
from sqlmodel import select

from backend.app.db.models import AccountRow, PositionRow
from backend.app.engine.cash_drag import (
    CASH_FUND_YIELDS, compute_cash_drag, get_yield,
)
from backend.app.util.time import today_local


@pytest.fixture(autouse=True)
def _stub_yfinance(monkeypatch):
    """Mock yfinance so the engine reads from the static table only —
    `info["yield"]` is unreliable for money-markets and would also
    introduce real-network flakiness. Tests that exercise the
    yfinance override path opt-in by re-patching."""
    class NullTicker:
        def __init__(self, *_, **__): pass
        @property
        def info(self): return {}
    monkeypatch.setattr("yfinance.Ticker", NullTicker)


@pytest.fixture(autouse=True)
def _clean(session):
    """Wipe rows before each test."""
    for row in session.exec(select(PositionRow)).all():
        session.delete(row)
    for row in session.exec(select(AccountRow)).all():
        session.delete(row)
    session.commit()
    # Also reset the cash-drag cache so tests don't see each other's results.
    from backend.app.api.routes import _cash_drag_cache
    _cash_drag_cache["value"] = None
    _cash_drag_cache["expires"] = 0.0
    yield


def _account(session, name="Brokerage", type_="taxable", archived=False):
    a = AccountRow(snaptrade_id=f"acct-{name}", name=name, type=type_, archived=archived, total=0.0)
    session.add(a)
    session.commit()
    session.refresh(a)
    return a


def _cash_position(session, account, symbol, units, price=1.0, category="cash"):
    p = PositionRow(
        account_id=account.id, symbol=symbol,
        units=units, price=price, cash_equivalent=True, category=category,
    )
    session.add(p)
    session.commit()
    return p


# ---------------- get_yield ----------------
def test_get_yield_static_table():
    """When yfinance has no data, fall to static."""
    y, source = get_yield("SPAXX")
    assert source == "static"
    assert 0 < y < 0.10


def test_get_yield_unknown_symbol():
    y, source = get_yield("UNKNOWN_FUND_XYZ")
    assert y is None
    assert source == "unknown"


def test_get_yield_yfinance_override(monkeypatch):
    """When yfinance returns a sane value, prefer it over the static."""
    class FakeTicker:
        def __init__(self, *_): pass
        @property
        def info(self):
            # 5.5% as percent (yfinance sometimes does this) — get_yield
            # should normalize to fraction.
            return {"yield": 5.5}
    fake_yf = type("M", (), {"Ticker": FakeTicker})()
    monkeypatch.setattr("yfinance.Ticker", FakeTicker)
    y, source = get_yield("SPAXX")
    assert source == "yfinance"
    assert abs(y - 0.055) < 0.001


def test_get_yield_yfinance_garbage_falls_through(monkeypatch):
    """yfinance returning 0 / negative / >10% should fall back to static."""
    class FakeTicker:
        def __init__(self, *_): pass
        @property
        def info(self):
            return {"yield": 0}  # Out-of-range
    monkeypatch.setattr("yfinance.Ticker", FakeTicker)
    y, source = get_yield("SPAXX")
    assert source == "static"


# ---------------- compute_cash_drag ----------------
def test_compute_cash_drag_empty_session(session):
    result = compute_cash_drag(session)
    assert result.holdings == []
    assert result.total_cash_value == 0.0
    assert result.total_foregone_per_year == 0.0


def test_compute_cash_drag_single_spaxx(session):
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=10000.0)
    result = compute_cash_drag(session)
    assert len(result.holdings) == 1
    h = result.holdings[0]
    assert h.symbol == "SPAXX"
    assert h.total_value == 10000.0
    assert "Brokerage" in h.in_accounts
    assert h.yield_source in ("static", "yfinance")
    # SPAXX yields ~3.97% so income ≈ $397/yr
    assert 300 < h.annual_income < 500


def test_compute_cash_drag_aggregates_across_accounts(session):
    """Same SPAXX symbol in two accounts — aggregates into one entry."""
    a1 = _account(session, "Brokerage", type_="taxable")
    a2 = _account(session, "Other", type_="other")
    _cash_position(session, a1, "SPAXX", units=10000.0)
    _cash_position(session, a2, "SPAXX", units=5000.0)
    result = compute_cash_drag(session)
    assert len(result.holdings) == 1
    h = result.holdings[0]
    assert h.total_value == 15000.0
    assert sorted(h.in_accounts) == ["Brokerage", "Other"]


def test_compute_cash_drag_skips_archived_accounts(session):
    archived = _account(session, "Old", archived=True)
    _cash_position(session, archived, "SPAXX", units=999_999.0)
    result = compute_cash_drag(session)
    assert result.total_cash_value == 0.0


def test_compute_cash_drag_skips_non_dollar_nav(session, caplog):
    """Cash-equivalent flagged but price isn't ~$1 — must be a
    misclassification; skip with a warning."""
    broker = _account(session)
    _cash_position(session, broker, "BOGUS", units=100.0, price=50.0)
    with caplog.at_level("WARNING"):
        result = compute_cash_drag(session)
    assert result.holdings == []


def test_compute_cash_drag_picks_best_alternative(session):
    """User holds $50k SPAXX (3.97%); best non-held alternative whose
    min-investment is met should be picked."""
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=50_000.0)
    result = compute_cash_drag(session)
    assert result.best_alternative_symbol is not None
    # FZDXX has $100k minimum — user only has $50k, should be excluded.
    assert result.best_alternative_symbol != "FZDXX"
    # Foregone should be positive (best alternative yields more than SPAXX).
    assert result.total_foregone_per_year > 0


def test_compute_cash_drag_min_investment_applies(session):
    """User with $200k SPAXX clears FZDXX's $100k minimum."""
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=200_000.0)
    result = compute_cash_drag(session)
    assert result.best_alternative_symbol == "FZDXX"  # highest yield


def test_compute_cash_drag_already_in_best_yield(session):
    """User already in highest-yield fund → foregone == 0."""
    broker = _account(session)
    # Put $200k in FZDXX (highest yield, $100k min met).
    _cash_position(session, broker, "FZDXX", units=200_000.0)
    result = compute_cash_drag(session)
    # No alternative could beat their current placement.
    assert result.total_foregone_per_year == 0


# ---------------- live vs static: never mixed ----------------
def _live_yields(monkeypatch, table: dict[str, float]):
    """Make yfinance return `table[symbol]` (decimal) and nothing for
    symbols missing from it."""
    class LiveTicker:
        def __init__(self, sym, *_, **__): self.sym = sym
        @property
        def info(self):
            y = table.get(self.sym)
            return {"yield": y} if y is not None else {}
    monkeypatch.setattr("yfinance.Ticker", LiveTicker)


# Rates fell after the static table's snapshot: every fund is ~60-80bp
# lower live, and the live ranking differs from the static one
# (FDRXX edges SPRXX).
_LIVE = {"SPAXX": 0.0333, "FZFXX": 0.0334, "FDRXX": 0.0340,
         "SPRXX": 0.0338, "FZDXX": 0.0351, "VMFXX": 0.0345}


def test_cash_drag_all_live_compares_live_to_live(session, monkeypatch):
    """A live yield for the held fund beside static ones for the alternatives
    would measure rate drift, not the gap between the funds."""
    _live_yields(monkeypatch, _LIVE)
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=60_000.00)

    result = compute_cash_drag(session)

    h = result.holdings[0]
    assert h.yield_source == "yfinance"
    assert h.yield_pct == 3.33
    assert h.yield_as_of == today_local()
    # Best eligible pick is chosen on the live yields ($100k FZDXX min unmet).
    assert result.best_alternative_symbol == "FDRXX"
    assert result.total_foregone_per_year == pytest.approx(
        60_000.00 * (0.0340 - 0.0333), abs=0.01)
    alts = {a.symbol: a for a in result.alternatives}
    assert alts["SPRXX"].yield_7day == 0.0338
    assert alts["SPRXX"].yield_source == "yfinance"
    assert alts["SPRXX"].yield_as_of == today_local()
    # The savings benchmark has no ticker; it stays static and says so,
    # with the table date the card prints beside it.
    assert alts["HYSA_BENCHMARK"].yield_source == "static"
    assert alts["HYSA_BENCHMARK"].yield_as_of == CASH_FUND_YIELDS["HYSA_BENCHMARK"].yield_as_of


def test_cash_drag_partial_live_falls_back_to_static_everywhere(session, monkeypatch):
    """Only the held fund resolves live → the comparison must not pit it
    against static alternatives; everything uses the static table."""
    _live_yields(monkeypatch, {"SPAXX": 0.0333})
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=60_000.00)

    result = compute_cash_drag(session)

    h = result.holdings[0]
    assert h.yield_source == "static"
    assert h.yield_pct == round(CASH_FUND_YIELDS["SPAXX"].yield_7day * 100, 2)
    assert h.yield_as_of == CASH_FUND_YIELDS["SPAXX"].yield_as_of
    assert all(a.yield_source == "static" for a in result.alternatives)
    assert result.best_alternative_symbol == "SPRXX"
    assert result.total_foregone_per_year == pytest.approx(
        60_000.00 * (CASH_FUND_YIELDS["SPRXX"].yield_7day
                     - CASH_FUND_YIELDS["SPAXX"].yield_7day), abs=0.01)


def test_cash_drag_endpoint_alternatives_carry_source_and_as_of(client, session, monkeypatch):
    _live_yields(monkeypatch, _LIVE)
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=10_000.0)
    body = client.get("/api/cash-drag").json()
    sprxx = next(a for a in body["alternatives"] if a["symbol"] == "SPRXX")
    assert sprxx["yield_pct"] == 3.38
    assert sprxx["yield_source"] == "yfinance"
    assert sprxx["yield_as_of"] == today_local().isoformat()


# ---------------- /api/cash-drag endpoint ----------------
def test_cash_drag_endpoint_empty(client, session):
    r = client.get("/api/cash-drag")
    assert r.status_code == 200
    body = r.json()
    assert body["holdings"] == []
    assert body["total_foregone_per_year"] == 0


def test_cash_drag_endpoint_with_holdings(client, session):
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=50_000.0)
    body = client.get("/api/cash-drag").json()
    assert len(body["holdings"]) == 1
    h = body["holdings"][0]
    assert h["symbol"] == "SPAXX"
    assert h["total_value"] == 50_000.0
    assert body["total_cash_value"] == 50_000.0
    assert body["best_alternative_symbol"] is not None


def test_cash_drag_response_alternatives_include_yields(client, session):
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=10_000.0)
    body = client.get("/api/cash-drag").json()
    syms = {a["symbol"] for a in body["alternatives"]}
    # Comparison set excludes whatever the user holds.
    assert "SPAXX" not in syms
    assert any(a["yield_pct"] > 0 for a in body["alternatives"])


# ---------------- equity opportunity-cost ("investment drag") ----------------
def test_investment_drag_equity_baseline(session):
    """Equity opportunity-cost = total_cash × 10% − current cash income.

    Long-run total-market CAGR sets the baseline; cash earning ~4% in
    SPAXX foregoes the 6%-ish equity premium on every dollar.
    """
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=100_000.0)
    result = compute_cash_drag(session)

    # Baseline is 10% nominal — $10k/yr on $100k.
    assert result.equity_baseline_pct == 10.0
    assert result.equity_potential_annual_income == 10_000.0

    # Foregone = potential − current. SPAXX yield is ~3.97% in the static
    # table, so current ≈ $3,970 → foregone ≈ $6,030.
    spaxx_y = CASH_FUND_YIELDS["SPAXX"].yield_7day
    expected_current = round(100_000 * spaxx_y, 2)
    expected_foregone = round(100_000 * 0.10 - expected_current, 2)
    assert result.total_current_annual_income == pytest.approx(expected_current, abs=0.01)
    assert result.equity_foregone_per_year == pytest.approx(expected_foregone, abs=0.01)


def test_investment_drag_zero_when_no_cash(session):
    """No cash positions → no opportunity cost, no division-by-zero."""
    result = compute_cash_drag(session)
    assert result.total_cash_value == 0
    assert result.equity_potential_annual_income == 0
    assert result.equity_foregone_per_year == 0


def test_investment_drag_endpoint(client, session):
    """API surfaces the same fields the engine computes."""
    broker = _account(session)
    _cash_position(session, broker, "SPAXX", units=50_000.0)
    body = client.get("/api/cash-drag").json()
    assert body["equity_baseline_pct"] == 10.0
    assert body["equity_potential_annual_income"] == 5_000.0
    assert body["equity_foregone_per_year"] > 0
