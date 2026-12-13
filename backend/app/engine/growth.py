"""Growth decomposition.

Breaks a change in account value over a time range into three components:
  - Net contributions: cash the user put in minus cash they took out
  - Dividends + interest: income from holdings (incl. reinvested)
  - Capital appreciation: everything else (price changes on positions)

Formula:
  appreciation = (end_value - start_value) - net_contributions - dividend_income
"""
from __future__ import annotations
from dataclasses import dataclass, field
from collections import Counter
from datetime import date, timedelta
from typing import Callable, Optional


# SnapTrade activity type classifications.
# These are what Fidelity exposes through SnapTrade — other brokers may differ.
CONTRIBUTION_IN_TYPES = {"CONTRIBUTION", "DEPOSIT", "TRANSFER_IN"}
# Explicit outflows only; DISTRIBUTION is NOT here — Fidelity uses DISTRIBUTION
# for cap-gain / mutual-fund distributions (income, not a withdrawal).
# Retirement distributions come through as IRA_DISTRIBUTION / MRD.
CONTRIBUTION_OUT_TYPES = {"WITHDRAWAL", "TRANSFER_OUT", "IRA_DISTRIBUTION", "MRD"}
# JOURNALED is ambiguous — amount sign tells us the direction.
# Plain TRANSFER (without IN/OUT suffix) is emitted by SnapTrade for both
# directions including 401(k) rollovers; classify by sign too.
JOURNALED_TYPES = {"JOURNALED", "JOURNAL", "TRANSFER"}
# Dividend / interest / cap-gain-distribution income
DIVIDEND_TYPES = {
    "DIVIDEND", "INTEREST", "CAPITAL_GAIN", "QUALIFIED_DIVIDEND",
    "DISTRIBUTION",  # Fidelity mutual-fund cap-gain distributions
}
# REI (reinvestment) — the dividend is already counted in DIVIDEND; the REI
# entry is the corresponding buy using that cash. Ignore for income accounting.
REINVEST_TYPES = {"REI", "REINVEST", "DIVIDEND_REINVEST"}
# Fees that reduce cash but aren't contributions
FEE_TYPES = {"FEE", "EXPENSE", "MARGIN_INTEREST_CHARGED"}
# Buy/Sell don't change net worth in isolation (just swap cash for shares)
TRADE_TYPES = {"BUY", "SELL", "EXERCISE", "OPTIONEXPIRATION"}


@dataclass
class GrowthDecomposition:
    start_date: date
    end_date: date
    start_value: float
    end_value: float
    net_contributions: float
    # Gross legs of net_contributions. An account used like a checking
    # account (payroll in, mortgage/CC out) can have large gross flows
    # that net near zero — the split is what makes the net legible.
    contributions_in: float
    withdrawals_out: float
    dividend_income: float
    fees: float
    appreciation: float
    # Detail counts for debuggability
    activity_counts: dict = field(default_factory=dict)
    # Sub-period breakdown (optional — populated only for the year-by-year view)
    by_year: Optional[list] = None


@dataclass
class YearlyGrowth:
    year: int
    start_value: float
    end_value: float
    net_contributions: float
    contributions_in: float
    withdrawals_out: float
    dividend_income: float
    fees: float
    appreciation: float


def classify_activity(activity_type: str, amount: Optional[float]) -> str:
    """Return one of: 'contribution', 'withdrawal', 'dividend', 'fee', 'trade',
    'reinvest', 'other'."""
    t = (activity_type or "").upper()
    if t in CONTRIBUTION_IN_TYPES:
        return "contribution"
    if t in CONTRIBUTION_OUT_TYPES:
        return "withdrawal"
    if t in DIVIDEND_TYPES:
        return "dividend"
    if t in FEE_TYPES:
        return "fee"
    if t in REINVEST_TYPES:
        return "reinvest"
    if t in TRADE_TYPES:
        return "trade"
    if t in JOURNALED_TYPES:
        # Sign of amount tells direction: positive = money in, negative = out
        if amount is None:
            return "other"
        return "contribution" if amount > 0 else "withdrawal"
    return "other"


def category_amount(cat: str, amount: Optional[float]) -> float:
    """What one activity adds to its category's (positive) total.

    Contributions and withdrawals are directional by type, so their
    magnitude counts. Dividends and fees keep their sign, as
    cashclass.classify_brokerage does: a negative DIVIDEND or a positive
    FEE is a reversal and must offset the original, not add to it.
    """
    amt = amount or 0.0
    if cat == "dividend":
        return amt
    if cat == "fee":
        return -amt
    return abs(amt)


def drop_wash_pairs(activities: list) -> list:
    """Drop flows that net to zero by declaration or construction, so the
    gross in/out figures read as real external flows:
      - MANUAL- pairs are user-declared washes (money out and right back).
      - INTXFR- pairs are internal shuffles between (sub)accounts.
    Only when BOTH legs are in `activities`: a leg whose partner falls
    outside the window, the year slice or the queried account really
    moved money in or out of that scope — dropping it alone would book
    the transfer as appreciation.
    """
    pair_counts = Counter(
        getattr(a, "transfer_pair_id", None) for a in activities
    )

    def _nets_to_zero(a) -> bool:
        p = getattr(a, "transfer_pair_id", None) or ""
        return p.startswith(("MANUAL-", "INTXFR-")) and pair_counts[p] >= 2

    return [a for a in activities if not _nets_to_zero(a)]


def compute_growth(
    activities: list,
    start_value: float,
    end_value: float,
    start_date: date,
    end_date: date,
    rollover_pairs: Optional[list] = None,
) -> GrowthDecomposition:
    """Given a list of ActivityRow-like objects in [start_date, end_date],
    the value at start and end, compute the decomposition.

    Activity rows must have .trade_date, .type, .amount attributes.

    `rollover_pairs` are (withdrawal, [deposit legs]) from the routes'
    _pair_rollovers — the pairing /cashflow excludes. A pair with every
    leg in `activities` moved money between accounts, not in or out, so
    its matched amount comes off both gross legs; net_contributions (and
    so appreciation) is unchanged.
    """
    contributions_in = 0.0
    contributions_out = 0.0
    dividend_income = 0.0
    fees = 0.0
    counts: dict[str, int] = {}

    for a in activities:
        # Inclusive start, inclusive end
        if a.trade_date < start_date or a.trade_date > end_date:
            continue
        cat = classify_activity(a.type, a.amount)
        counts[cat] = counts.get(cat, 0) + 1
        amt = a.amount or 0.0
        if cat == "contribution":
            contributions_in += category_amount(cat, amt)
        elif cat == "withdrawal":
            contributions_out += category_amount(cat, amt)
        elif cat == "dividend":
            dividend_income += category_amount(cat, amt)
        elif cat == "fee":
            fees += category_amount(cat, amt)
        # 'trade' and 'reinvest' don't affect this decomposition directly
        # (trades are internal swaps; reinvests are paired with DIVIDEND)

    if rollover_pairs:
        in_range = {a.id for a in activities
                    if start_date <= a.trade_date <= end_date}
        for w, picked in rollover_pairs:
            if all(x.id in in_range for x in (w, *picked)):
                matched = min(abs(w.amount or 0.0),
                              sum(abs(p.amount or 0.0) for p in picked))
                contributions_in -= matched
                contributions_out -= matched

    net_contributions = contributions_in - contributions_out
    total_change = end_value - start_value
    # appreciation = everything unaccounted for
    # Note: fees reduce value but aren't contributions, so they show as a
    # component of "cost" — we surface them separately and keep appreciation
    # the residual after contributions and dividend income.
    appreciation = total_change - net_contributions - dividend_income + fees

    return GrowthDecomposition(
        start_date=start_date,
        end_date=end_date,
        start_value=start_value,
        end_value=end_value,
        net_contributions=net_contributions,
        contributions_in=contributions_in,
        withdrawals_out=contributions_out,
        dividend_income=dividend_income,
        fees=fees,
        appreciation=appreciation,
        activity_counts=counts,
    )


def compute_growth_by_year(
    activities: list,
    value_on: Callable[[date], Optional[float]],  # end-of-day total on d
    start_date: date,
    end_date: date,
    rollover_pairs: Optional[list] = None,
) -> list[YearlyGrowth]:
    """Year-by-year growth decomposition.

    Each year's baseline is the end of the day before its first day, so
    year N's start_value is year N-1's end_value and flows on Jan 1 are
    counted once. Wash pairs are dropped per slice (drop_wash_pairs), so a
    pair straddling Dec 31 counts as a flow in each year; rollover_pairs
    are netted out of the gross legs per slice the same way.

    If `value_on` has no value for a boundary, the year is returned
    with zeros for start_value/end_value/appreciation, and contributions +
    dividends are still tallied from activities. Callers should treat zero
    start/end values as a "missing data" signal (the frontend flags these).
    """
    if start_date > end_date:
        return []

    years = list(range(start_date.year, end_date.year + 1))

    results: list[YearlyGrowth] = []
    for y in years:
        year_start = max(date(y, 1, 1), start_date)
        year_end = min(date(y, 12, 31), end_date)
        sv = value_on(year_start - timedelta(days=1))
        ev = value_on(year_end)
        sliced = drop_wash_pairs([
            a for a in activities if year_start <= a.trade_date <= year_end
        ])
        # If either bracket value is missing, we can't compute appreciation
        # honestly — report activity totals but zero out appreciation so the
        # UI doesn't lie about growth in uncovered periods.
        if sv is None or ev is None:
            period = compute_growth(sliced, 0.0, 0.0, year_start, year_end,
                                    rollover_pairs)
            results.append(YearlyGrowth(
                year=y,
                start_value=0.0, end_value=0.0,
                net_contributions=period.net_contributions,
                contributions_in=period.contributions_in,
                withdrawals_out=period.withdrawals_out,
                dividend_income=period.dividend_income,
                fees=period.fees,
                appreciation=0.0,  # honestly unknown
            ))
            continue
        period = compute_growth(sliced, sv, ev, year_start, year_end,
                                rollover_pairs)
        results.append(YearlyGrowth(
            year=y,
            start_value=sv,
            end_value=ev,
            net_contributions=period.net_contributions,
            contributions_in=period.contributions_in,
            withdrawals_out=period.withdrawals_out,
            dividend_income=period.dividend_income,
            fees=period.fees,
            appreciation=period.appreciation,
        ))
    return results


_TOLERANCE = timedelta(days=30)
