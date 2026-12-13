"""Projected dividend / interest income over the next 12 months.

Approach:
  - For each symbol that has paid income in the trailing 12 months, compute
    the TTM income sum.
  - Detect cadence from the count of distinct payment months: 1 annual,
    2 semi-annual, 3-5 quarterly, 6+ monthly, else irregular.
  - Project a year of payments = the payments in the year counted back from
    the last payment (a quarter gap of slack, so a pay date that drifts a few
    days year over year doesn't catch one payment too many or too few),
    capped at the latest pay period × cadence, then scaled down by any units
    sold since that payment, so a sold-down position tracks what's held now.
    Symbols sold or moved out project nothing; income under a symbol that
    matches no position is kept and labelled as such.
  - Project the next pay date = last pay date + (12 / cadence_count) months,
    rolled forward into the current month if a payment is late to post. A
    payment overdue by more than the slack is shown as the next date, and the
    projection falls back to TTM so it shrinks as missed payments age out.
  - Account-level income (INTEREST/DIVIDEND with no symbol — bank/MM sweeps)
    is bucketed under the account itself.

Caveats:
  - Past income is the best proxy we have without an external dividend-schedule
    feed. Rate changes and reinvested-then-paid-down positions will drift.
  - Cadence is heuristic: a one-off special dividend looks like "annual".
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional


# Income-generating activity types we project forward. REI is excluded because
# it's the share-purchase leg paired with an already-counted DIVIDEND entry.
INCOME_TYPES = {
    "DIVIDEND", "INTEREST", "CAPITAL_GAIN", "QUALIFIED_DIVIDEND",
    "DISTRIBUTION",  # Fidelity mutual-fund cap-gain distributions
}


def _units_moved(a, price: float) -> float:
    """Signed change in units held from a trade/transfer row (0 otherwise).
    Rows without units fall back to amount / price."""
    t = (a.type or "").upper()
    if t in ("BUY", "REI", "REINVEST", "DIVIDEND_REINVEST"):
        sign = 1
    elif t == "SELL":
        sign = -1
    elif t in ("JOURNALED", "JOURNAL", "TRANSFER"):
        sign = 1 if (a.units or a.amount or 0.0) > 0 else -1
    else:
        return 0.0
    u = abs(a.units) if a.units else (abs(a.amount or 0.0) / price if price > 0 else 0.0)
    return sign * u


@dataclass
class SymbolIncome:
    symbol: str
    description: str
    account_id: int
    account_name: str
    units: float
    current_value: float
    ttm_income: float          # trailing 12-month income from this symbol
    annual_projection: float   # projected next 12 months (see module docstring)
    cadence: str               # "monthly" | "quarterly" | "semi-annual" | "annual" | "irregular"
    last_payment_date: Optional[date]
    last_payment_amount: Optional[float]
    next_expected_date: Optional[date]
    yield_pct: float           # annual_projection / current_value


@dataclass
class MonthlyProjection:
    month: str  # YYYY-MM
    amount: float


@dataclass
class IncomeForecast:
    annual_total: float
    monthly_avg: float
    by_symbol: list[SymbolIncome] = field(default_factory=list)
    by_month: list[MonthlyProjection] = field(default_factory=list)


def _add_months(d: date, months: int) -> date:
    total = d.month - 1 + months
    y = d.year + total // 12
    m = total % 12 + 1
    # Clamp day to end-of-month
    last_day = _last_day_of_month(y, m)
    return date(y, m, min(d.day, last_day))


def _last_day_of_month(year: int, month: int) -> int:
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - timedelta(days=1)).day


def _detect_cadence(payment_months: set[tuple[int, int]]) -> tuple[str, int]:
    """Classify cadence from the set of (year, month) pairs with payments."""
    n = len(payment_months)
    if n >= 6:
        return "monthly", 12
    if 3 <= n <= 5:
        return "quarterly", 4
    if n == 2:
        return "semi-annual", 2
    if n == 1:
        return "annual", 1
    return "irregular", 0


def forecast_income(session) -> IncomeForecast:
    from sqlmodel import select
    from ..db.models import AccountRow, PositionRow, ActivityRow
    from ..util.time import today_local

    today = today_local()
    cutoff = today - timedelta(days=400)  # buffer past 365 so last year fits
    window_start = date(today.year, today.month, 1)

    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}
    positions = session.exec(select(PositionRow)).all()
    pos_by_key: dict[tuple[int, str], PositionRow] = {
        (p.account_id, p.symbol): p for p in positions
    }
    # Accounts with a single non-cash holding (typical 401(k) with one
    # target-date fund). Its income can arrive under a plan-internal code
    # (four digits) that matches no position — same rule as
    # primary_equity_sym in backfill.py.
    non_cash_by_acct: dict[int, list[PositionRow]] = defaultdict(list)
    for p in positions:
        if not p.cash_equivalent:
            non_cash_by_acct[p.account_id].append(p)
    sole_non_cash = {aid: ps[0] for aid, ps in non_cash_by_acct.items() if len(ps) == 1}

    # Pull income activities in the lookback window
    acts = session.exec(
        select(ActivityRow).where(
            ActivityRow.trade_date >= cutoff,
        )
    ).all()
    income_acts = [a for a in acts if (a.type or "").upper() in INCOME_TYPES]
    # A symbol sold or moved out in the window is a real holding that's gone,
    # not a plan code — don't re-attribute its income, and don't project it.
    left = {(a.account_id, a.symbol) for a in acts
            if a.symbol and _units_moved(a, 1.0) < 0}

    def _resolve_symbol(account_id: int, symbol: Optional[str]) -> Optional[str]:
        # Plan codes are numeric; a ticker (T, FCASH) is never re-attributed.
        if (symbol and symbol.isdigit() and (account_id, symbol) not in pos_by_key
                and (account_id, symbol) not in left and account_id in sole_non_cash):
            return sole_non_cash[account_id].symbol
        return symbol

    # Group by (account_id, symbol or None). Keeps the 13-month buffer: the
    # projection counts back a year from the last payment, not from today.
    grouped: dict[tuple[int, Optional[str]], list[ActivityRow]] = defaultdict(list)
    for a in income_acts:
        grouped[(a.account_id, _resolve_symbol(a.account_id, a.symbol))].append(a)
    moves: dict[tuple[int, Optional[str]], list[ActivityRow]] = defaultdict(list)
    for a in acts:
        if a.symbol and (a.type or "").upper() not in INCOME_TYPES:
            moves[(a.account_id, _resolve_symbol(a.account_id, a.symbol))].append(a)

    by_symbol: list[SymbolIncome] = []
    by_month_accumulator: dict[str, float] = defaultdict(float)

    for (account_id, symbol), payments in grouped.items():
        if not payments:
            continue
        account = accounts.get(account_id)
        if not account:
            continue

        # Only count payments in the last 12 months (not the 13-month buffer)
        ttm_payments = [p for p in payments if p.trade_date >= today - timedelta(days=365)]
        ttm = sum(abs(p.amount or 0.0) for p in ttm_payments)
        if ttm <= 0:
            continue

        months = {(p.trade_date.year, p.trade_date.month) for p in ttm_payments}
        cadence, count_per_year = _detect_cadence(months)
        last_date = max(p.trade_date for p in payments)
        # Same-day rows are one payment (a fund may pay in two parts).
        last_amount = sum(abs(p.amount or 0.0) for p in payments if p.trade_date == last_date)

        projection = ttm
        if count_per_year > 0:
            gap_months = max(1, 12 // count_per_year)
            gap_days = 365 // count_per_year
            # A quarter gap: more than a pay date drifts year over year, less
            # than the ~2 weeks between a semi-monthly payer's payments.
            slack = gap_days // 4
            # One year of payments counted back from the last one: a fixed
            # today-365 window catches N±1 payments whenever pay dates drift
            # a few days year over year. Rows older than TTM only fill the pay
            # months TTM is short of its cadence (a payment that drifted past
            # the year mark while this year's is still on time) — never more:
            # a stopped payer's cadence drops as its payments age out, which
            # pushes the missed date out but leaves nothing to fill.
            since = last_date - timedelta(days=365 - slack)
            ttm_start = today - timedelta(days=365)
            short = count_per_year - len(months)
            older = sorted({(p.trade_date.year, p.trade_date.month)
                            for p in payments if since < p.trade_date < ttm_start})
            fill = set(older[-short:]) if short > 0 else set()
            year_back = sum(
                abs(p.amount or 0.0) for p in payments if p.trade_date > since
                and (p.trade_date >= ttm_start
                     or (p.trade_date.year, p.trade_date.month) in fill)
            )
            # Cap at the latest pay period's run rate so a position sold down
            # mid-year stops projecting income from cash that's gone. The
            # period is most of a gap, so it takes every row of the latest
            # payment (split rows, both semi-monthly payments, a small
            # adjustment after it) but not the previous period's payment.
            period = sum(
                abs(p.amount or 0.0) for p in payments
                if p.trade_date > last_date - timedelta(days=gap_days - slack)
            )
            projection = min(year_back, period * count_per_year)
            # First projected payment = last + gap, rolled forward into the
            # window when the latest payment hasn't posted yet. Each step is
            # taken from the fixed anchor so the day doesn't drift.
            k = 1
            while _add_months(last_date, k * gap_months) < window_start:
                k += 1
            next_dt = _add_months(last_date, k * gap_months)
            due = _add_months(last_date, gap_months)
            if today > due + timedelta(days=slack):
                # Missed a payment (suspended, or the balance is gone): show
                # the missed date, and project no more than TTM so the
                # projection falls away as each missed payment ages out.
                next_dt = due
                projection = min(projection, ttm)
        else:
            next_dt = None

        # Per-symbol position info (None for account-level income)
        pos = pos_by_key.get((account_id, symbol)) if symbol else None
        if symbol and ((pos is None and (account_id, symbol) in left)
                       or (pos is not None and pos.units <= 0)):
            continue  # sold or moved out — nothing to project
        if pos is not None:
            # A sell-down after the last payment posted isn't in its run
            # rate yet: scale to the units held now (never up — growing
            # positions keep the conservative trailing figure).
            held_then = pos.units - sum(
                _units_moved(a, pos.price) for a in moves[(account_id, symbol)]
                if a.trade_date > last_date
            )
            if held_then > pos.units:
                projection *= pos.units / held_then
        current_value = pos.units * pos.price if pos else 0.0
        units = pos.units if pos else 0.0
        description = (pos.description if pos else None) or ""
        if symbol and pos is None:
            # A code that matches no position (plan code in a multi-fund
            # 401(k), sweep code, CUSIP): keep the income, flag the row.
            description = "No matching position"

        display_symbol = symbol or "(cash)"

        by_symbol.append(SymbolIncome(
            symbol=display_symbol,
            description=description,
            account_id=account_id,
            account_name=account.name,
            units=units,
            current_value=current_value,
            ttm_income=round(ttm, 2),
            annual_projection=round(projection, 2),
            cadence=cadence,
            last_payment_date=last_date,
            last_payment_amount=round(last_amount, 2),
            next_expected_date=next_dt,
            yield_pct=round((projection / current_value) * 100, 2) if current_value > 0 else 0.0,
        ))

        # Distribute projected annual income across the next 12 months using
        # the historical payment-month pattern (projected forward a year).
        if count_per_year == 0:
            # Irregular — lump sum on next_expected_date if known
            if next_dt:
                by_month_accumulator[next_dt.strftime("%Y-%m")] += projection
            continue

        per_payment = projection / count_per_year
        # Project `count_per_year` payments forward from the next expected one
        # — or from the last one when it already landed this month, so the
        # window's 12 months always hold a full year of payments.
        k0 = 0 if last_date >= window_start else k
        for i in range(count_per_year):
            pay_dt = _add_months(last_date, (k0 + i) * gap_months)
            key = pay_dt.strftime("%Y-%m")
            by_month_accumulator[key] += per_payment

    by_symbol.sort(key=lambda s: s.annual_projection, reverse=True)

    annual_total = sum(s.annual_projection for s in by_symbol)

    # Next 12 months in order starting from current month
    by_month: list[MonthlyProjection] = []
    for i in range(12):
        d = _add_months(date(today.year, today.month, 1), i)
        key = d.strftime("%Y-%m")
        by_month.append(MonthlyProjection(
            month=key,
            amount=round(by_month_accumulator.get(key, 0.0), 2),
        ))

    return IncomeForecast(
        annual_total=round(annual_total, 2),
        monthly_avg=round(annual_total / 12, 2) if annual_total > 0 else 0.0,
        by_symbol=by_symbol,
        by_month=by_month,
    )
