"""Cash-drag computation: surface yield differential on Fidelity
money-market holdings (SPAXX, FZFXX, etc.) vs higher-yielding
alternatives the user could move to without leaving Fidelity.

Yield source policy: hardcoded 7-day yield table refreshed manually,
with a best-effort yfinance live override when `Ticker(symbol).info`
returns a sane `yield` value. Money-market funds are unreliable on
Yahoo (often `None` or stale 30-day SEC yield instead of 7-day), so
the static table is the source of truth.

To refresh the table: visit each fund's page on fidelity.com, copy
the 7-day yield, update `CASH_FUND_YIELDS[symbol].yield_7day` and
`yield_as_of`. Aim for quarterly refresh.

Live and static yields are never compared against each other: the table
goes stale between refreshes, so a live held yield against static
alternatives measures rate drift, not cash drag. Every table fund is
resolved once; the live values are used only when all of them came back
live, otherwise the whole comparison drops to the static table.
"""
from __future__ import annotations
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

log = logging.getLogger("finance.cash_drag")


@dataclass
class FundInfo:
    """One money-market / cash-equivalent fund's metadata + yield."""
    symbol: str
    name: str
    yield_7day: float          # decimal (0.0420 = 4.20%)
    yield_as_of: date          # when the static value was last refreshed
    category: str              # 'government' | 'prime' | 'treasury' | 'savings'
    available_at_fidelity: bool = True
    min_investment: Optional[float] = None  # USD; None = no minimum
    # Source URL — for the maintainer's reference, not exposed in API.
    source_url: str = ""


# Representative 7-day yields on this date; the funds' own pages update
# theirs nightly.
_AS_OF = date(2026, 4, 29)

CASH_FUND_YIELDS: dict[str, FundInfo] = {
    "SPAXX": FundInfo(
        symbol="SPAXX", name="Fidelity Government Money Market",
        yield_7day=0.0397, yield_as_of=_AS_OF, category="government",
        source_url="https://fundresearch.fidelity.com/mutual-funds/summary/31617H102",
    ),
    "FZFXX": FundInfo(
        symbol="FZFXX", name="Fidelity Treasury Money Market",
        yield_7day=0.0386, yield_as_of=_AS_OF, category="treasury",
        source_url="https://fundresearch.fidelity.com/mutual-funds/summary/31617H771",
    ),
    "FDRXX": FundInfo(
        symbol="FDRXX", name="Fidelity Government Cash Reserves",
        yield_7day=0.0395, yield_as_of=_AS_OF, category="government",
        source_url="https://fundresearch.fidelity.com/mutual-funds/summary/316175108",
    ),
    "SPRXX": FundInfo(
        symbol="SPRXX", name="Fidelity Money Market Fund (Prime)",
        yield_7day=0.0418, yield_as_of=_AS_OF, category="prime",
        source_url="https://fundresearch.fidelity.com/mutual-funds/summary/31617H300",
    ),
    "FZDXX": FundInfo(
        symbol="FZDXX", name="Fidelity Money Market Premium (Prime)",
        yield_7day=0.0432, yield_as_of=_AS_OF, category="prime",
        min_investment=100_000.0,
        source_url="https://fundresearch.fidelity.com/mutual-funds/summary/316341205",
    ),
    "VMFXX": FundInfo(
        symbol="VMFXX", name="Vanguard Federal Money Market",
        yield_7day=0.0410, yield_as_of=_AS_OF, category="government",
        available_at_fidelity=False,
        source_url="https://investor.vanguard.com/investment-products/mutual-funds/profile/vmfxx",
    ),
    # Pseudo-row representing a generic external high-yield savings option.
    # Useful as the "external floor" benchmark even though SPAXX is
    # usually competitive with HYSAs.
    "HYSA_BENCHMARK": FundInfo(
        symbol="HYSA_BENCHMARK", name="High-Yield Savings (typical)",
        yield_7day=0.0440, yield_as_of=_AS_OF, category="savings",
        available_at_fidelity=False,
        source_url="https://www.bankrate.com/banking/savings/rates/",
    ),
}


def get_yield(symbol: str) -> tuple[Optional[float], str]:
    """Return (yield_decimal, source) for `symbol`.

    Tries yfinance live first; falls through to the static table.
    `source` is 'yfinance' if live, 'static' if hardcoded, or
    'unknown' if symbol is not in the table and yfinance returned no
    usable value.
    """
    sym = (symbol or "").upper()
    # Live attempt — yfinance's Ticker.info is unreliable for money
    # market funds but worth a try. Cap at 10% to filter clearly-bogus
    # values; reject negative or zero yields.
    try:
        import yfinance as yf
        info = yf.Ticker(sym).info or {}
        # yfinance's `yield` is sometimes a fraction (0.04) and
        # sometimes a percent (4.32). Heuristic: values in (1, 10) are
        # percent-form (1%–10%); fall through if outside that and not
        # in the fraction-form (0, 0.10) range. Anything else is
        # almost certainly garbage and we'd rather show the static value.
        raw = info.get("yield")
        if raw is not None:
            val = float(raw)
            if 1 < val < 10:
                val = val / 100
            if 0 < val < 0.10:
                return val, "yfinance"
    except Exception as e:
        log.debug("yfinance yield lookup failed for %s: %s", sym, e)

    fund = CASH_FUND_YIELDS.get(sym)
    if fund is not None:
        return fund.yield_7day, "static"
    return None, "unknown"


def resolve_yields(
    held_symbols: set[str],
) -> dict[str, tuple[Optional[float], str, Optional[date]]]:
    """(yield_decimal, source, as_of) for every table fund plus `held_symbols`.

    One lookup per symbol (in parallel — yfinance `.info` is a slow
    round-trip each). If any table fund fell back to static, every table
    fund uses its static value so the comparison stays like for like.
    Live values are dated today; static ones carry the table's as-of date.
    The savings pseudo-row has no ticker and is always static.
    """
    from ..util.time import today_local

    held = {(s or "").upper() for s in held_symbols}
    lookup = sorted(held | {
        sym for sym, f in CASH_FUND_YIELDS.items() if f.category != "savings"
    })
    with ThreadPoolExecutor(max_workers=8) as pool:
        got = dict(zip(lookup, pool.map(get_yield, lookup)))
    all_live = all(
        got[sym][1] == "yfinance" for sym in lookup if sym in CASH_FUND_YIELDS
    )

    today = today_local()
    out: dict[str, tuple[Optional[float], str, Optional[date]]] = {}
    for sym, fund in CASH_FUND_YIELDS.items():
        if all_live and sym in got:
            out[sym] = (got[sym][0], "yfinance", today)
        else:
            out[sym] = (fund.yield_7day, "static", fund.yield_as_of)
    # Held funds outside the table have no static value to fall back to;
    # keep whatever get_yield found for them.
    for sym in held - set(CASH_FUND_YIELDS):
        y, source = got[sym]
        out[sym] = (y, source, today if source == "yfinance" else None)
    return out


@dataclass
class AlternativeFund:
    """A comparison fund with the yield actually used for it."""
    symbol: str
    name: str
    yield_7day: float          # decimal, resolved (live or static)
    category: str
    available_at_fidelity: bool
    min_investment: Optional[float]
    yield_source: str
    yield_as_of: Optional[date]


@dataclass
class CashHolding:
    symbol: str
    description: str
    total_units: float
    total_value: float
    yield_pct: float           # in % (e.g. 4.20)
    annual_income: float       # total_value * yield
    in_accounts: list[str] = field(default_factory=list)
    yield_as_of: Optional[date] = None
    yield_source: str = "unknown"


# Long-run nominal CAGR assumed for the equity opportunity-cost
# computation. ~10% is the canonical "VTSAX/VFIAX through history"
# number; the actual realized return varies wildly on short horizons,
# so the UI labels this as a long-run estimate, not a guarantee.
EQUITY_BASELINE_CAGR = 0.10


@dataclass
class CashDragResult:
    holdings: list[CashHolding]
    alternatives: list[AlternativeFund]
    best_alternative_symbol: Optional[str]
    total_cash_value: float
    total_current_annual_income: float
    total_potential_annual_income: float
    total_foregone_per_year: float
    # Equity opportunity-cost figures: what the same cash would
    # nominally earn at the long-run VTI/total-market CAGR. Always
    # positive when current yield < 10% (which it always is for cash).
    equity_baseline_pct: float = round(EQUITY_BASELINE_CAGR * 100, 2)
    equity_potential_annual_income: float = 0.0
    equity_foregone_per_year: float = 0.0


def compute_cash_drag(session) -> CashDragResult:
    """Aggregate the user's cash-equivalent positions, look up yields,
    and compute foregone income vs the best comparable alternative.

    Aggregation: positions are summed by symbol across non-archived
    accounts; the contributing accounts are listed in `in_accounts`.

    Best alternative: highest-yield fund in the comparison set whose
    `min_investment` (if any) is met by the user's total cash.
    """
    from sqlmodel import select
    from ..db.models import AccountRow, PositionRow

    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}
    positions = session.exec(
        select(PositionRow).where(PositionRow.cash_equivalent == True)  # noqa: E712
    ).all()

    # Group by symbol across non-archived accounts.
    agg: dict[str, dict] = {}
    for p in positions:
        acct = accounts.get(p.account_id)
        if acct is None or acct.archived:
            continue
        # Sanity guard: cash_equivalent positions should have ~$1 NAV.
        # A non-1.0 price suggests a misclassification (security marked
        # cash by mistake) — skip and log.
        price = p.price or 0.0
        if abs(price - 1.0) > 0.5:
            log.warning(
                "Skipping non-$1 NAV cash_equivalent position: %s @ %.4f in %s",
                p.symbol, price, acct.name,
            )
            continue
        units = p.units or 0.0
        value = units * price
        if value <= 0:
            continue
        sym = (p.symbol or "").upper()
        bucket = agg.setdefault(sym, {
            "description": p.description or "",
            "units": 0.0, "value": 0.0, "accounts": set(),
        })
        bucket["units"] += units
        bucket["value"] += value
        bucket["accounts"].add(acct.name)

    yields = resolve_yields(set(agg))
    holdings: list[CashHolding] = []
    total_value = 0.0
    total_current_income = 0.0
    for sym, b in agg.items():
        y, source, as_of = yields[sym]
        y_dec = y if y is not None else 0.0
        annual = b["value"] * y_dec
        fund = CASH_FUND_YIELDS.get(sym)
        holdings.append(CashHolding(
            symbol=sym,
            description=fund.name if fund else b["description"],
            total_units=round(b["units"], 4),
            total_value=round(b["value"], 2),
            yield_pct=round(y_dec * 100, 2),
            annual_income=round(annual, 2),
            in_accounts=sorted(b["accounts"]),
            yield_as_of=as_of,
            yield_source=source,
        ))
        total_value += b["value"]
        total_current_income += annual

    # Comparison set — every fund in the table except the user's own.
    held_symbols = {h.symbol for h in holdings}
    alternatives = [
        AlternativeFund(
            symbol=sym, name=f.name, yield_7day=yields[sym][0],
            category=f.category, available_at_fidelity=f.available_at_fidelity,
            min_investment=f.min_investment,
            yield_source=yields[sym][1], yield_as_of=yields[sym][2],
        )
        for sym, f in CASH_FUND_YIELDS.items() if sym not in held_symbols
    ]
    # Pick the best alternative the user could actually move to with
    # one click — Fidelity-available funds whose min-investment is met.
    # HYSA_BENCHMARK and external funds (VMFXX) appear in the
    # `alternatives` list for context but aren't picked as "best"
    # because moving there means leaving Fidelity.
    eligible = [
        f for f in alternatives
        if f.available_at_fidelity
        and (f.min_investment is None or f.min_investment <= total_value)
    ]
    eligible.sort(key=lambda f: f.yield_7day, reverse=True)
    best = eligible[0] if eligible else None

    if best is not None and total_value > 0:
        potential_income = total_value * best.yield_7day
        foregone = max(0.0, potential_income - total_current_income)
    else:
        potential_income = total_current_income
        foregone = 0.0

    # Holdings sorted by value descending so the biggest position
    # leads the table.
    holdings.sort(key=lambda h: -h.total_value)
    # Alternatives sorted by yield descending — UI shows the table
    # in this order.
    alternatives.sort(key=lambda f: -f.yield_7day)

    # Equity opportunity-cost: what the same cash would nominally earn
    # at the long-run total-market CAGR (~10%). Subtract current cash
    # income so the figure is *incremental* — what you give up by
    # leaving it in money-market funds instead of VTI.
    equity_potential = total_value * EQUITY_BASELINE_CAGR
    equity_foregone = max(0.0, equity_potential - total_current_income)

    return CashDragResult(
        holdings=holdings,
        alternatives=alternatives,
        best_alternative_symbol=best.symbol if best else None,
        total_cash_value=round(total_value, 2),
        total_current_annual_income=round(total_current_income, 2),
        total_potential_annual_income=round(potential_income, 2),
        total_foregone_per_year=round(foregone, 2),
        equity_potential_annual_income=round(equity_potential, 2),
        equity_foregone_per_year=round(equity_foregone, 2),
    )
