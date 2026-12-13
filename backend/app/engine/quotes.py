"""Intraday quote fetcher.

Pulls current-session data (price, open, previous close, change, pct change)
for a list of tickers via yfinance. Cached in-process for ~60 seconds so
rapid page reloads don't hammer Yahoo.

Caveats:
  - Fidelity-internal fund codes (the NH… codes of a 529 plan) aren't on
    Yahoo; they're quietly skipped. Callers fall back to the snapshot-based
    overnight delta for those positions.
  - Mutual funds that ARE on Yahoo (e.g. FSKAX) only update their price at
    market close, so intraday_change ≈ 0 during the session.
  - Money-market sweeps (SPAXX etc.) are never on Yahoo and shouldn't
    contribute to intraday P/L anyway — callers should exclude
    `cash_equivalent` positions before calling.
"""
from __future__ import annotations
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

log = logging.getLogger("finance.quotes")


@dataclass
class Quote:
    symbol: str
    price: float
    open: Optional[float]
    previous_close: Optional[float]
    change: float            # price - previous_close (matches brokerage "Today")
    change_pct: float        # (change / previous_close) * 100
    market_state: str        # 'REGULAR' | 'CLOSED' | 'PRE' | 'POST' | '' etc.
    # US/Eastern date of Yahoo's regularMarketTime — the session `price`
    # belongs to. For a mutual fund that's its latest NAV date, which lags
    # the ETF session until the NAV posts (~6pm ET). None when unknown.
    as_of: Optional[date] = None


@dataclass
class IntradayPoint:
    """Single bar of intraday history (epoch ms, close price)."""
    t: int
    y: float


@dataclass
class DetailedQuote:
    """Richer view of a single symbol, including pre/post market data
    and a list of 5-minute intraday bars (for a sparkline).

    Used for the ticker cards. `.info` is slower than
    `fast_info` so we cache these aggressively (5min TTL vs 60s for Quote).
    """
    symbol: str
    name: Optional[str]
    price: float
    previous_close: Optional[float]
    open: Optional[float]
    day_high: Optional[float]
    day_low: Optional[float]
    regular_change: float
    regular_change_pct: float
    pre_market_price: Optional[float]
    pre_market_change: Optional[float]
    pre_market_change_pct: Optional[float]
    post_market_price: Optional[float]
    post_market_change: Optional[float]
    post_market_change_pct: Optional[float]
    market_state: str
    intraday: list[IntradayPoint]


_CACHE_TTL_SEC = 60
_cache: dict[str, tuple[float, Quote]] = {}

_DETAILED_CACHE_TTL_SEC = 300  # .info is slow; cache longer
_detailed_cache: dict[str, tuple[float, DetailedQuote]] = {}

_CLOSES_CACHE_TTL_SEC = 1800  # historical daily closes barely change intraday
_closes_cache: dict[tuple, tuple[float, list]] = {}

_SESSION_CACHE_TTL_SEC = 600
_session_cache: dict[str, tuple[float, object]] = {}

# Chart windows of a ticker card:
#   range -> (yfinance period, bar interval, cache TTL seconds)
# Intervals respect Yahoo's limits (5m ≤ 60d, 30m/1h ≤ 730d) and keep every
# window to ~80-200 bars — enough to read the shape without paying for
# months of 5-minute data. Longer windows move less per minute, so they
# cache longer.
PRICE_HISTORY_RANGES: dict[str, tuple[str, str, int]] = {
    "1d": ("1d", "5m", 120),
    "7d": ("7d", "30m", 300),
    "30d": ("1mo", "1h", 900),
    "6m": ("6mo", "1d", 3600),
}

_history_cache: dict[tuple[str, str], tuple[float, list]] = {}


def includes_extended_hours(range_key: str) -> bool:
    """Whether a window's bars cover pre/post market (intraday only)."""
    cfg = PRICE_HISTORY_RANGES.get(range_key)
    return bool(cfg) and cfg[1] != "1d"


def _safe_float(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _market_date(ticker) -> Optional[date]:
    """US/Eastern date of a ticker's regularMarketTime, or None.

    fast_info's price lookups already loaded the history metadata, so
    this is a cache read, not another Yahoo round-trip.
    """
    try:
        ts = (ticker.get_history_metadata() or {}).get("regularMarketTime")
        if ts is None:
            return None
        if isinstance(ts, (int, float)):
            ts = datetime.fromtimestamp(ts, ZoneInfo("America/New_York"))
        return ts.astimezone(ZoneInfo("America/New_York")).date()
    except Exception as e:
        log.debug("market time miss: %s", e)
        return None


def fetch_quotes(symbols: list[str]) -> dict[str, Quote]:
    """Return {symbol: Quote} for symbols Yahoo can price.

    Symbols not available on Yahoo are omitted rather than raising.
    """
    if not symbols:
        return {}
    # De-dupe while preserving order
    uniq = list(dict.fromkeys(symbols))
    now = time.time()

    # Pull cached entries that are still fresh, gather the rest
    fresh: dict[str, Quote] = {}
    stale: list[str] = []
    for s in uniq:
        c = _cache.get(s)
        if c and (now - c[0]) < _CACHE_TTL_SEC:
            fresh[s] = c[1]
        else:
            stale.append(s)

    if not stale:
        return fresh

    # Lazy import so test / offline environments that don't need quotes
    # don't pay the yfinance import cost.
    try:
        import yfinance as yf
    except ImportError:
        log.warning("yfinance not installed — intraday quotes disabled")
        return fresh

    # Yahoo's market-state field isn't on fast_info; compute it once from
    # wall-clock time so we don't pay an .info round-trip per ticker.
    inferred_state = _infer_us_market_state()

    try:
        tickers = yf.Tickers(" ".join(stale))
        for s in stale:
            try:
                t = tickers.tickers.get(s) or yf.Ticker(s)
                info = t.fast_info  # fast_info is much faster than .info
                price = _safe_float(getattr(info, "last_price", None))
                open_ = _safe_float(getattr(info, "open", None))
                # `previous_close` is DIVIDEND-ADJUSTED (useful for
                # aligning historical bars); `regular_market_previous_close`
                # is the raw unadjusted close of the prior trading day —
                # what Fidelity and Yahoo's own UI use as the reference
                # for today's change. The two can disagree around ex-div
                # dates, which would show a phantom move on a mutual
                # fund that doesn't price intraday.
                reg_prev = _safe_float(getattr(info, "regular_market_previous_close", None))
                prev = _safe_float(getattr(info, "previous_close", None))
                if price is None:
                    continue
                # Prefer the raw previous close; fall back to the
                # adjusted variant, then today's open.
                ref = reg_prev if reg_prev is not None else prev
                if ref is None:
                    ref = open_
                if ref is None or ref == 0:
                    change = 0.0
                    change_pct = 0.0
                else:
                    change = price - ref
                    change_pct = (change / ref) * 100
                q = Quote(
                    symbol=s,
                    price=price,
                    open=open_,
                    previous_close=ref,
                    change=change,
                    change_pct=change_pct,
                    market_state=inferred_state,
                    as_of=_market_date(t),
                )
                fresh[s] = q
                _cache[s] = (now, q)
            except Exception as e:
                log.debug("quote miss for %s: %s", s, e)
    except Exception as e:
        log.warning("yfinance batch failed: %s", e)

    return fresh


def fetch_detailed_quote(symbol: str) -> Optional[DetailedQuote]:
    """Pull a single symbol with pre/post market data.

    Uses yfinance's `.info` (slower than `fast_info`) which carries
    `preMarketPrice`, `postMarketPrice`, and derived change fields.
    Cached for 5 minutes because `.info` can take 1-2 seconds.

    Returns None when the symbol can't be fetched.
    """
    if not symbol:
        return None
    now = time.time()
    cached = _detailed_cache.get(symbol)
    if cached and (now - cached[0]) < _DETAILED_CACHE_TTL_SEC:
        return cached[1]

    try:
        import yfinance as yf
    except ImportError:
        log.warning("yfinance not installed — detailed quote disabled")
        return None

    try:
        t = yf.Ticker(symbol)
        info = t.info
    except Exception as e:
        log.warning("yfinance .info failed for %s: %s", symbol, e)
        return None
    if not info:
        return None

    price = _safe_float(info.get("regularMarketPrice"))
    if price is None:
        price = _safe_float(info.get("currentPrice"))
    if price is None:
        return None

    prev = _safe_float(info.get("regularMarketPreviousClose")) or _safe_float(info.get("previousClose"))
    reg_change = _safe_float(info.get("regularMarketChange")) or (
        (price - prev) if prev is not None else 0.0
    )
    reg_pct = _safe_float(info.get("regularMarketChangePercent"))
    if reg_pct is None and prev:
        reg_pct = (reg_change / prev) * 100

    # Intraday 5-minute bars for the sparkline. Swallow failures — the
    # quote card still renders without the chart.
    intraday: list[IntradayPoint] = []
    try:
        hist = t.history(period="1d", interval="5m", prepost=False)
        if not hist.empty:
            for idx, row in hist.iterrows():
                close = _safe_float(row.get("Close"))
                if close is None:
                    continue
                # pandas Timestamp → unix ms
                ts_ms = int(idx.timestamp() * 1000)
                intraday.append(IntradayPoint(t=ts_ms, y=close))
    except Exception as e:
        log.debug("intraday history fetch failed for %s: %s", symbol, e)

    dq = DetailedQuote(
        symbol=symbol,
        name=info.get("shortName") or info.get("longName"),
        price=price,
        previous_close=prev,
        open=_safe_float(info.get("regularMarketOpen") or info.get("open")),
        day_high=_safe_float(info.get("regularMarketDayHigh") or info.get("dayHigh")),
        day_low=_safe_float(info.get("regularMarketDayLow") or info.get("dayLow")),
        regular_change=reg_change or 0.0,
        regular_change_pct=reg_pct or 0.0,
        pre_market_price=_safe_float(info.get("preMarketPrice")),
        pre_market_change=_safe_float(info.get("preMarketChange")),
        pre_market_change_pct=_safe_float(info.get("preMarketChangePercent")),
        post_market_price=_safe_float(info.get("postMarketPrice")),
        post_market_change=_safe_float(info.get("postMarketChange")),
        post_market_change_pct=_safe_float(info.get("postMarketChangePercent")),
        market_state=info.get("marketState") or _infer_us_market_state(),
        intraday=intraday,
    )
    _detailed_cache[symbol] = (now, dq)
    return dq


def fetch_daily_closes(
    symbols: list[str], start, end=None
) -> dict[str, list[tuple]]:
    """Actual daily closing prices per symbol from Yahoo.

    Returns {symbol: [(date, close), ...]} ascending, UNADJUSTED closes
    (auto_adjust=False) so values match what the brokerage showed on that
    day — dividend adjustments would retroactively shrink old balances.
    Symbols Yahoo can't price are omitted rather than raising, so callers
    can fall back to interpolation for plan-internal fund codes.
    """
    from datetime import date as _date, timedelta as _td
    if not symbols:
        return {}
    if end is None:
        end = _date.today() + _td(days=1)
    now = time.time()
    out: dict[str, list[tuple]] = {}
    stale: list[str] = []
    for s in dict.fromkeys(symbols):
        key = (s, start.isoformat(), end.isoformat())
        c = _closes_cache.get(key)
        # Empty results get a short TTL: a transient Yahoo failure must
        # not suppress retries (e.g. a manual backfill re-run) for the
        # full cache window. Genuinely unpriceable symbols just re-miss.
        ttl = _CLOSES_CACHE_TTL_SEC if (c and c[1]) else 120
        if c and (now - c[0]) < ttl:
            if c[1]:
                out[s] = c[1]
        else:
            stale.append(s)
    if not stale:
        return out

    try:
        import yfinance as yf
    except ImportError:
        log.warning("yfinance not installed — daily closes disabled")
        return out

    for s in stale:
        key = (s, start.isoformat(), end.isoformat())
        pts: list[tuple] = []
        try:
            hist = yf.Ticker(s).history(
                start=start.isoformat(),
                end=(end + _td(days=1)).isoformat(),
                interval="1d",
                auto_adjust=False,
            )
            if hist is not None and not hist.empty:
                for idx, row in hist.iterrows():
                    close = _safe_float(row.get("Close"))
                    if close is None:
                        continue
                    pts.append((idx.date(), close))
        except Exception as e:
            log.debug("daily closes miss for %s: %s", s, e)
        _closes_cache[key] = (now, pts)
        if pts:
            out[s] = pts
    return out


def fetch_price_history(symbol: str, range_key: str) -> list[IntradayPoint]:
    """Price bars for one window of the ticker card's chart.

    Intraday windows include extended hours (`prepost=True`), so the line
    runs 04:00-20:00 ET like every public quote screen instead of stopping
    dead at the 16:00 close while the card above it still prints an
    after-hours price. Daily bars ignore the flag.

    Returns [] for an unknown range or a symbol Yahoo can't price, rather
    than raising: the card renders its own "no data" state. Empty results
    cache for only 2 minutes so a transient Yahoo failure doesn't blank
    the chart for the whole window.
    """
    cfg = PRICE_HISTORY_RANGES.get(range_key)
    if not symbol or cfg is None:
        return []
    period, interval, ok_ttl = cfg
    key = (symbol, range_key)
    now = time.time()
    c = _history_cache.get(key)
    ttl = ok_ttl if (c and c[1]) else 120
    if c and (now - c[0]) < ttl:
        return c[1]

    try:
        import yfinance as yf
    except ImportError:
        log.warning("yfinance not installed — price history disabled")
        return []

    pts: list[IntradayPoint] = []
    try:
        hist = yf.Ticker(symbol).history(
            period=period, interval=interval,
            prepost=includes_extended_hours(range_key),
            # Raw traded prices, like fetch_daily_closes: yfinance's default
            # dividend-adjusts every bar before an ex-date, so the 6m line
            # would sit below prices the fund never traded at and its change
            # would be a total return labelled as a price move.
            auto_adjust=False,
        )
        if hist is not None and not hist.empty:
            for idx, row in hist.iterrows():
                close = _safe_float(row.get("Close"))
                if close is None:
                    continue
                pts.append(IntradayPoint(t=int(idx.timestamp() * 1000), y=close))
    except Exception as e:
        log.debug("price history miss for %s %s: %s", symbol, range_key, e)
    _history_cache[key] = (now, pts)
    return pts


def last_trading_date(reference_symbol: str = "SPY"):
    """Date of the most recent US session Yahoo has a daily bar for.

    On a trading day this is today from the moment the session opens
    (Yahoo emits a partial daily bar intraday). Before the open, on
    weekends, and on NYSE holidays it's the previous session's date —
    which is exactly the "was there pricing today?" signal callers need.
    Returns None when Yahoo is unreachable.
    """
    now = time.time()
    c = _session_cache.get(reference_symbol)
    if c and (now - c[0]) < _SESSION_CACHE_TTL_SEC:
        return c[1]
    try:
        import yfinance as yf
    except ImportError:
        return None
    try:
        hist = yf.Ticker(reference_symbol).history(period="5d", interval="1d")
        if hist is None or hist.empty:
            return None
        d = hist.index[-1].date()
    except Exception as e:
        log.debug("last_trading_date failed: %s", e)
        return None
    _session_cache[reference_symbol] = (now, d)
    return d


def _infer_us_market_state() -> str:
    """Best-effort US market state without an extra API round-trip.

    Yahoo's `marketState` lives on `Ticker.info` (slow) but not on
    `fast_info`. NYSE regular hours are 09:30–16:00 ET Mon-Fri; we
    approximate holidays with a shrug (user sees a REGULAR state on
    market holidays for a few minutes before prices diverge — acceptable
    noise).

    Returns one of: REGULAR, PRE, POST, CLOSED.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/New_York"))
    if now.weekday() >= 5:  # Sat/Sun
        return "CLOSED"
    t = now.time()
    from datetime import time as _t
    if _t(9, 30) <= t < _t(16, 0):
        return "REGULAR"
    if _t(4, 0) <= t < _t(9, 30):
        return "PRE"
    if _t(16, 0) <= t < _t(20, 0):
        return "POST"
    return "CLOSED"
