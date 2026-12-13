"""/api/ticker/{symbol}/history — bars behind the expandable ticker card.

Yahoo is never called here: the tests patch the engine's fetch so the
route's own contract (range validation, baseline choice, change math) is
what's under test.
"""
from datetime import datetime, timedelta

import pytest

from backend.app.api import routes
from backend.app.engine import quotes
from backend.app.engine.quotes import IntradayPoint


def _pts(*prices, start_ms=1_700_000_000_000, step_ms=300_000):
    return [IntradayPoint(t=start_ms + i * step_ms, y=p) for i, p in enumerate(prices)]


@pytest.fixture
def fake_history(monkeypatch):
    """Stub the engine fetch; returns the recorded (symbol, range) calls."""
    calls: list[tuple[str, str]] = []
    bars: dict[str, list] = {}

    def _fetch(symbol, range_key):
        calls.append((symbol, range_key))
        return bars.get(range_key, [])

    monkeypatch.setattr(routes, "fetch_price_history", _fetch)
    return type("F", (), {"calls": calls, "bars": bars})()


def _quote(monkeypatch, previous_close, price=None):
    """Stub the detailed quote the 1d baseline reads from."""
    dq = type("DQ", (), {"previous_close": previous_close, "price": price})()
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: dq)
    monkeypatch.setattr(routes, "fetch_quotes", lambda syms: {})


def test_intraday_baseline_is_yesterdays_close(client, monkeypatch, fake_history):
    """1d has to agree with the card's own day change, which quotes off
    the previous close — not off the first bar of the session."""
    fake_history.bars["1d"] = _pts(100.0, 101.0, 103.0)
    _quote(monkeypatch, previous_close=99.0)

    d = client.get("/api/ticker/vti/history", params={"range": "1d"}).json()
    assert d["symbol"] == "VTI"  # upcased for Yahoo
    assert d["range"] == "1d"
    assert d["interval"] == "5m"
    assert d["baseline"] == pytest.approx(99.0)
    assert d["baseline_label"] == "previous close"
    assert d["extended_hours"] is True  # 04:00-20:00 ET, like every quote screen
    assert d["change"] == pytest.approx(4.0)
    assert d["change_pct"] == pytest.approx(4.0 / 99.0 * 100, abs=0.001)
    assert [p["y"] for p in d["points"]] == [100.0, 101.0, 103.0]


def test_change_pct_is_not_pre_rounded(client, monkeypatch, fake_history):
    """Regression: change_pct went out rounded to 4 places and the card's
    formatPct(n, 2) rounded again, so an exact +0.43504% showed +0.43%."""
    fake_history.bars["1d"] = _pts(100.2, 100.43504)
    _quote(monkeypatch, previous_close=100.0)

    d = client.get("/api/ticker/VTI/history", params={"range": "1d"}).json()
    assert d["change"] == pytest.approx(0.43504, abs=1e-9)
    assert d["change_pct"] == pytest.approx(0.43504, abs=1e-9)


def test_intraday_change_is_the_regular_session_day_change(client, monkeypatch, fake_history):
    """After the close the last 1d bar is an after-hours print. The chip
    must still read the card's day change: -1.50, not the -0.75 to the
    after-hours bar."""
    fake_history.bars["1d"] = _pts(299.5, 298.50, 299.25)
    _quote(monkeypatch, previous_close=300.00, price=298.50)

    d = client.get("/api/ticker/VTI/history", params={"range": "1d"}).json()
    assert d["change"] == pytest.approx(-1.50)
    assert d["change_pct"] == pytest.approx(-1.50 / 300.00 * 100, abs=0.001)
    assert d["points"][-1]["y"] == pytest.approx(299.25)  # the chart keeps the tail


def test_intraday_falls_back_to_first_bar_without_a_quote(client, monkeypatch, fake_history):
    """A missing previous close must not blank the chart."""
    fake_history.bars["1d"] = _pts(100.0, 106.0)
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: None)

    d = client.get("/api/ticker/VTI/history", params={"range": "1d"}).json()
    assert d["baseline"] == pytest.approx(100.0)
    assert d["baseline_label"] == "period open"
    assert d["change"] == pytest.approx(6.0)


@pytest.mark.parametrize("range_key,interval,extended", [
    ("7d", "30m", True), ("30d", "1h", True), ("6m", "1d", False),
])
def test_multi_day_ranges_measure_from_the_window_open(
    client, monkeypatch, fake_history, range_key, interval, extended
):
    fake_history.bars[range_key] = _pts(50.0, 40.0, 45.0)
    # Previous close is irrelevant outside 1d — must not leak into these.
    _quote(monkeypatch, previous_close=999.0)

    d = client.get("/api/ticker/VTI/history", params={"range": range_key}).json()
    assert d["interval"] == interval
    # Daily bars have no pre/post concept; intraday windows carry it.
    assert d["extended_hours"] is extended
    assert d["baseline"] == pytest.approx(50.0)
    assert d["baseline_label"] == "period open"
    assert d["change"] == pytest.approx(-5.0)
    assert d["change_pct"] == pytest.approx(-10.0)


def test_range_is_case_insensitive(client, monkeypatch, fake_history):
    fake_history.bars["6m"] = _pts(10.0, 11.0)
    _quote(monkeypatch, previous_close=None)

    d = client.get("/api/ticker/VTI/history", params={"range": "6M"}).json()
    assert d["range"] == "6m"
    assert fake_history.calls == [("VTI", "6m")]


def test_unknown_range_is_rejected(client, fake_history):
    r = client.get("/api/ticker/VTI/history", params={"range": "5y"})
    assert r.status_code == 400
    assert "5y" in r.json()["detail"]
    assert fake_history.calls == []  # rejected before hitting Yahoo


def test_no_bars_is_a_404(client, fake_history):
    r = client.get("/api/ticker/NOPE/history", params={"range": "1d"})
    assert r.status_code == 404


def test_default_range_is_one_day(client, monkeypatch, fake_history):
    fake_history.bars["1d"] = _pts(1.0, 2.0)
    _quote(monkeypatch, previous_close=1.0)

    d = client.get("/api/ticker/VTI/history").json()
    assert d["range"] == "1d"


# ─── engine ────────────────────────────────────────────────────────────

def test_engine_returns_empty_for_an_unknown_range(monkeypatch):
    """Guard before the network call — an unknown range must never reach
    yfinance with a bogus period string."""
    def _boom(*a, **kw):
        raise AssertionError("yfinance must not be called")

    monkeypatch.setattr(quotes, "_history_cache", {})
    assert quotes.fetch_price_history("VTI", "5y") == []
    assert quotes.fetch_price_history("", "1d") == []


def test_engine_caches_bars_per_symbol_and_range(monkeypatch):
    """Reopening the card (or a second range flip back) must not re-hit
    Yahoo inside the window's TTL."""
    monkeypatch.setattr(quotes, "_history_cache", {})
    calls: list[tuple] = []
    adjusted: list[bool] = []

    class _FakeHist:
        empty = False

        def iterrows(self):
            import datetime as _dt
            ts = _dt.datetime(2026, 8, 12, 14, 30, tzinfo=_dt.timezone.utc)
            yield ts, {"Close": 12.5}

    class _FakeTicker:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, period, interval, prepost, auto_adjust=True):
            calls.append((self.symbol, period, interval, prepost))
            adjusted.append(auto_adjust)
            return _FakeHist()

    import sys
    fake_yf = type("YF", (), {"Ticker": _FakeTicker})
    monkeypatch.setitem(sys.modules, "yfinance", fake_yf)

    first = quotes.fetch_price_history("VTI", "7d")
    second = quotes.fetch_price_history("VTI", "7d")
    assert [p.y for p in first] == [12.5]
    assert second == first
    assert calls == [("VTI", "7d", "30m", True)]  # one fetch, not two

    # A different range is a different cache key — and daily bars ask
    # Yahoo without prepost, which is meaningless at that resolution.
    quotes.fetch_price_history("VTI", "6m")
    assert calls[-1] == ("VTI", "6mo", "1d", False)
    # Every window plots raw traded prices, never yfinance's default
    # dividend-adjusted closes (which put pre-ex-date bars below any price
    # the fund actually traded at).
    assert adjusted == [False, False]


def test_extended_hours_flag_matches_the_bar_size():
    """One rule, one place: intraday windows carry pre/post, daily don't."""
    assert quotes.includes_extended_hours("1d") is True
    assert quotes.includes_extended_hours("7d") is True
    assert quotes.includes_extended_hours("30d") is True
    assert quotes.includes_extended_hours("6m") is False
    assert quotes.includes_extended_hours("5y") is False  # unknown range


def test_market_date_is_the_eastern_date_of_regular_market_time():
    """Quote.as_of tells a fund's NAV session apart from its ETF proxy's.
    A NAV posted 20:08 ET belongs to that ET day even though it's already
    the next day in UTC; missing metadata reads as unknown, not today."""
    from datetime import date, datetime, timezone

    class _T:
        def __init__(self, md):
            self.md = md

        def get_history_metadata(self):
            return self.md

    posted = datetime(2026, 11, 13, 1, 8, tzinfo=timezone.utc)  # 20:08 ET 11-12
    assert quotes._market_date(_T({"regularMarketTime": int(posted.timestamp())})) == date(2026, 11, 12)
    assert quotes._market_date(_T({"regularMarketTime": posted})) == date(2026, 11, 12)
    assert quotes._market_date(_T({})) is None


# ── the card's price follows the 60 s quote ─────────────────────────────

def _detail(**kw):
    base = dict(
        symbol="VOO", name="S&P 500 ETF", price=298.0, previous_close=300.00, open=299.0,
        day_high=None, day_low=None, regular_change=-2.00, regular_change_pct=-0.67,
        pre_market_price=297.0, pre_market_change=-3.00, pre_market_change_pct=-1.0,
        post_market_price=None, post_market_change=None, post_market_change_pct=None,
        market_state="PRE", intraday=[],
    )
    return quotes.DetailedQuote(**{**base, **kw})


def _bar(day):
    # The session's last bar. 15:55 in New York is never another UTC day.
    at = datetime(day.year, day.month, day.day, 15, 55, tzinfo=routes.APP_TZ)
    return IntradayPoint(t=int(at.timestamp() * 1000), y=298.0)


def _fast(monkeypatch, **kw):
    base = dict(symbol="VOO", price=301.5, open=None, previous_close=300.00, change=1.50,
                change_pct=0.50, market_state="REGULAR", as_of=routes.today_local())
    q = quotes.Quote(**{**base, **kw})
    monkeypatch.setattr(routes, "fetch_quotes", lambda syms: {"VOO": q})


def test_card_and_1d_change_share_the_fresh_quote(client, monkeypatch, fake_history):
    """The detail is cached 5 minutes, the quote 60 s. Header, sparkline
    reference and 1D change have to come from one of them."""
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: _detail())
    _fast(monkeypatch)
    card = client.get("/api/ticker/voo").json()
    assert card["price"] == 301.5 and card["previous_close"] == 300.00
    assert card["regular_change"] == pytest.approx(1.50)
    assert card["regular_change_pct"] == pytest.approx(1.50 / 300.00 * 100)
    # The session is open: the cached pre-market line is over.
    assert card["pre_market_price"] is None
    fake_history.bars["1d"] = _pts(299.0, 298.0)
    d = client.get("/api/ticker/VOO/history").json()
    assert d["change"] == pytest.approx(card["regular_change"])
    assert d["baseline"] == card["previous_close"]


@pytest.mark.parametrize("bars_of,price_of", [(-1, 0), (0, -1)])
def test_detail_of_another_session_lends_the_price_nothing(client, monkeypatch, bars_of, price_of):
    """Right after the bell the 60 s price is today's over a detail cached
    before it (or the other way round): the open, range and bars of one
    session must not go out under the price of another."""
    today = routes.today_local()
    dq = _detail(day_high=303.0, day_low=296.0, intraday=[_bar(today + timedelta(days=bars_of))])
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: dq)
    _fast(monkeypatch, as_of=today + timedelta(days=price_of))
    card = client.get("/api/ticker/VOO").json()
    assert card["price"] == 301.5
    assert [card[k] for k in ("open", "day_high", "day_low")] == [None] * 3
    assert card["intraday"] == []
    # The cached detail itself is untouched.
    assert dq.open == 299.0 and len(dq.intraday) == 1


@pytest.mark.parametrize("dated", [True, False])
def test_detail_of_the_prices_session_keeps_its_figures(client, monkeypatch, dated):
    today = routes.today_local()
    dq = _detail(day_high=303.0, day_low=296.0, intraday=[_bar(today)])
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: dq)
    _fast(monkeypatch, as_of=today if dated else None)
    card = client.get("/api/ticker/VOO").json()
    assert [card[k] for k in ("open", "day_high", "day_low")] == [299.0, 303.0, 296.0]
    assert len(card["intraday"]) == 1


def test_closed_session_keeps_the_extended_hours_line(client, monkeypatch):
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: _detail())
    _fast(monkeypatch, market_state="PRE", price=300.00, previous_close=91.0)
    card = client.get("/api/ticker/VOO").json()
    assert card["price"] == 300.00 and card["pre_market_price"] == 297.0


@pytest.mark.parametrize("kw", [{"price": float("nan")}, {"previous_close": None}])
def test_unusable_quote_leaves_the_detail_alone(client, monkeypatch, kw):
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: _detail())
    _fast(monkeypatch, **kw)
    card = client.get("/api/ticker/VOO").json()
    assert card["price"] == 298.0 and card["regular_change"] == -2.00


def test_quote_error_leaves_the_detail_alone(client, monkeypatch):
    def boom(syms):
        raise RuntimeError("yahoo down")
    monkeypatch.setattr(routes, "fetch_detailed_quote", lambda s: _detail())
    monkeypatch.setattr(routes, "fetch_quotes", boom)
    assert client.get("/api/ticker/VOO").json()["price"] == 298.0
