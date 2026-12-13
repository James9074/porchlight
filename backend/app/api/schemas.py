"""Pydantic schemas for API request/response."""
import math
from datetime import date, datetime
from typing import Optional, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class PositionOut(BaseModel):
    id: int
    symbol: str
    description: Optional[str]
    category: Optional[str]
    units: float
    price: float
    avg_cost: float
    value: float
    unrealized_gain: float
    cash_equivalent: bool


class AccountOut(BaseModel):
    id: int
    snaptrade_id: str
    name: str
    number: Optional[str]
    institution: Optional[str]
    type: Optional[str]
    total: float
    allocation: dict  # {cash, equity, bond, other} -> {value, pct}
    last_synced: Optional[datetime]
    archived: bool = False
    positions: list[PositionOut] = []


class AccountUpdate(BaseModel):
    archived: Optional[bool] = None
    # Overrides the name-based guess; see snaptrade_sync._guess_account_type.
    type: Optional[Literal[
        "taxable", "roth_ira", "traditional_401k", "traditional_ira",
        "employer_plan", "529", "other",
    ]] = None


class SnapshotOut(BaseModel):
    date: date
    account_id: int
    total: float
    cash: float
    equity: float
    bond: float
    other: float


class NetWorthPoint(BaseModel):
    date: date
    total: float
    cash: float
    equity: float
    bond: float
    other: float
    # SimpleFIN components, 0.0 on dates before bank/CC was first synced.
    # `simplefin_assets` is the sum of bank balances (positive);
    # `simplefin_liabilities` is the sum of credit-card balances (negative).
    # Both are already folded into `total` — exposed separately so the UI
    # can show "cash" and "cards" tiles without re-aggregating.
    simplefin_assets: float = 0.0
    simplefin_liabilities: float = 0.0
    # Brokerage split by account tax treatment, for the net-worth
    # "by source" breakdown. Together these sum to the brokerage
    # component of `total` (i.e. `total` less SimpleFIN),
    # so stacking every source reproduces the net-worth line exactly.
    brokerage_retirement: float = 0.0
    brokerage_taxable: float = 0.0


class ActivityOut(BaseModel):
    id: int
    account_id: int
    account_name: str
    trade_date: date
    type: str
    category: str  # classified bucket
    symbol: Optional[str]
    description: Optional[str]
    units: Optional[float]
    price: Optional[float]
    amount: Optional[float]
    # Non-null when this row is one leg of a detected or user-declared
    # pair (WASH-/INTXFR-/TXFR-/MANUAL-) or a single-row exclusion
    # (IGNORE-). Paired rows are omitted from real-spending analytics.
    transfer_pair_id: Optional[str] = None


class ActivityPairRequest(BaseModel):
    """Two opposite-sign activities to cancel out as a manual wash."""
    activity_ids: list[int] = Field(min_length=2, max_length=2)


class ActivityPairResponse(BaseModel):
    pair_id: str
    activity_ids: list[int]


class AccountCashflowOut(BaseModel):
    account_id: int
    account_name: str
    contributions_in: float   # real deposits, rollover-excluded
    withdrawals_out: float    # real withdrawals, rollover-excluded (magnitude, positive)
    dividends: float          # dividend + interest income
    fees: float               # magnitude, positive
    net_saved: float          # contributions_in - withdrawals_out
    net_cashflow: float       # contributions_in - withdrawals_out + dividends - fees


class CashflowPeriodOut(BaseModel):
    """One bucket (month or week) in the cashflow timeseries."""
    period_start: date
    contributions_in: float
    withdrawals_out: float
    dividends: float
    fees: float
    net_saved: float


class CashflowTimeseriesResponse(BaseModel):
    start_date: date
    end_date: date
    granularity: str  # 'month' | 'week'
    rollover_pairs: int
    periods: list[CashflowPeriodOut] = []


class RealSpendingBucketOut(BaseModel):
    """One row in the real-spending breakdown."""
    label: str
    amount: float
    count: int = 0
    note: Optional[str] = None


class RealSpendingPeriodOut(BaseModel):
    period_start: date
    total: float


class CashHoldingOut(BaseModel):
    symbol: str
    description: str
    total_units: float
    total_value: float
    yield_pct: float
    annual_income: float
    in_accounts: list[str]
    yield_as_of: Optional[date] = None
    yield_source: str  # 'static' | 'yfinance' | 'unknown'


class AlternativeFundOut(BaseModel):
    symbol: str
    name: str
    yield_pct: float
    category: str
    min_investment: Optional[float] = None
    yield_source: str = "static"  # 'static' | 'yfinance'
    yield_as_of: Optional[date] = None


class CashDragResponse(BaseModel):
    """Cash-drag tile data: per-position cash holdings + comparison
    funds + foregone-yield total. Holdings empty when the user has no
    cash-equivalent positions; tile hides client-side in that case.

    `equity_*` fields surface a sister "investment drag" reading: what
    the same cash would earn at the long-run total-market CAGR. Always
    a much larger figure than the cash-vs-cash drag because we're
    pricing equity risk premium, not yield differential.
    """
    holdings: list[CashHoldingOut]
    alternatives: list[AlternativeFundOut]
    best_alternative_symbol: Optional[str] = None
    total_cash_value: float
    total_current_annual_income: float
    total_potential_annual_income: float
    total_foregone_per_year: float
    equity_baseline_pct: float = 10.0
    equity_potential_annual_income: float = 0.0
    equity_foregone_per_year: float = 0.0


class BurnRateBreakdownOut(BaseModel):
    brokerage_cash: float
    simplefin_bank: float
    taxable_equity_gross: float
    taxable_bond_gross: float
    haircut_pct: float
    taxable_after_haircut: float


class BurnRateResponse(BaseModel):
    """Liquid-assets ÷ trailing-spending = months of runway if income
    stopped today.

    Conservative liquidity definition: counts brokerage cash + bank
    balances at 100%, taxable equity/bond at a 25% haircut, excludes
    retirement accounts and manual assets entirely. Spending baseline
    is the trailing-N-month real-spending average (washes/transfers/
    rollovers all already excluded by `_real_spending_monthly_totals`).
    """
    liquid_assets: float
    breakdown: BurnRateBreakdownOut
    monthly_burn: Optional[float] = None
    monthly_burn_trimmed: Optional[float] = None
    # Avg monthly net saved (contributions − withdrawals), rollover-excluded,
    # trailing 12 full months. Negative => net drawdown. Cleaner runway-spend
    # basis than gross `monthly_burn` (cancels inter-account transfers).
    monthly_net_saved: Optional[float] = None
    runway_months: Optional[float] = None
    runway_label: str
    lookback_months: int
    lookback_start_date: date
    lookback_end_date: date
    monthly_history: list[RealSpendingPeriodOut] = []
    flags: list[str] = []


class RealSpendingResponse(BaseModel):
    """Consolidated "what did I actually spend" — Fidelity direct bills
    (excl. paired) + SimpleFIN charges (excl. paired). Rolls up across
    sources, with double-counted CC payments dedup'd by `transfer_pair_id`.

    Excluded amounts are reported separately so the user can see what
    was filtered (transparency).
    """
    start_date: date
    end_date: date
    total_real_spending: float
    buckets: list[RealSpendingBucketOut] = []
    excluded_washes: float = 0.0
    excluded_internal_transfers: float = 0.0
    excluded_cross_source_cc_payments: float = 0.0
    excluded_rollovers: float = 0.0
    monthly: list[RealSpendingPeriodOut] = []


class CashflowResponse(BaseModel):
    """Cashflow summary for the given date range: are you saving more
    than you're spending? Rollover pairs are auto-detected and excluded
    so a 401(k) rollover doesn't count as a contribution on one side
    and a withdrawal on the other."""
    start_date: date
    end_date: date
    contributions_in: float
    withdrawals_out: float
    dividends: float
    fees: float
    net_saved: float          # contributions - withdrawals
    net_cashflow: float       # contributions - withdrawals + dividends - fees
    rollover_pairs: int       # how many pairs were filtered out
    by_account: list[AccountCashflowOut] = []


class GrowthResponse(BaseModel):
    start_date: date
    end_date: date
    start_value: float
    end_value: float
    net_contributions: float
    # Gross legs of net_contributions (user-declared washes and fully
    # in-scope internal transfer pairs excluded — they net to zero and
    # would only inflate both sides).
    contributions_in: float
    withdrawals_out: float
    dividend_income: float
    fees: float
    appreciation: float
    activity_counts: dict
    by_year: list[dict] = []


_VALID_ALLOCATION_BUCKETS = {"cash", "equity", "bond", "other"}


class ProjectionRequest(BaseModel):
    # Raw JSON may carry NaN/Infinity; they'd 500 at render, not 422.
    model_config = ConfigDict(allow_inf_nan=False)

    years: int = Field(default=30, ge=1, le=60)
    # Capped so a finite-but-huge value can't compound to inf.
    monthly_contribution: float = Field(default=0.0, ge=0, le=10_000_000)
    contribution_allocation: dict[str, float] = Field(
        default_factory=lambda: {"equity": 1.0}
    )

    @model_validator(mode="after")
    def _validate_allocation(self):
        alloc = self.contribution_allocation or {}
        for k in alloc:
            if k not in _VALID_ALLOCATION_BUCKETS:
                raise ValueError(
                    f"Unknown allocation bucket {k!r}. "
                    f"Valid: {sorted(_VALID_ALLOCATION_BUCKETS)}"
                )
        for k, v in alloc.items():
            if not math.isfinite(v) or v < 0:
                raise ValueError(f"Allocation fraction for {k!r} must be finite and >= 0")
        total = sum(alloc.values())
        # Written so NaN fails it (every comparison with NaN is False).
        if alloc and not abs(total - 1.0) <= 1e-6:
            raise ValueError(
                f"contribution_allocation fractions must sum to 1.0 (got {total:.4f})"
            )
        return self


class ProjectionPointOut(BaseModel):
    year_offset: int
    value: float
    contributions_cumulative: float
    growth_cumulative: float


class ProjectionScenarioOut(BaseModel):
    label: str
    equity_return: float
    bond_return: float
    cash_yield: float
    points: list[ProjectionPointOut]


class ProjectionResponse(BaseModel):
    starting_value: float
    starting_allocation: dict
    scenarios: list[ProjectionScenarioOut]


class SyncResponse(BaseModel):
    accounts_upserted: int
    positions_upserted: int
    activities_inserted: int
    snapshots_taken: int
    errors: list[str]


class BackfillResponse(BaseModel):
    accounts_processed: int
    snapshots_written: int
    # Bank/credit (SimpleFIN) balances reconstructed from transaction history.
    simplefin_accounts_processed: int = 0
    simplefin_snapshots_written: int = 0
    earliest_date: Optional[date]
    latest_date: Optional[date]
    warnings: list[str]


class AccountChangeOut(BaseModel):
    """Today-vs-previous-day change for a single account."""
    account_id: int
    account_name: str
    today: float
    prior: float
    change_abs: float
    change_pct: float
    prior_date: Optional[date]


def _reject_explicit_nulls(model: BaseModel, fields: tuple[str, ...]) -> None:
    """PATCH schemas are all-Optional so any subset can be sent, but an
    explicit null on a NOT NULL column would reach the DB and 500."""
    bad = [f for f in fields if f in model.model_fields_set and getattr(model, f) is None]
    if bad:
        raise ValueError(f"{', '.join(bad)} cannot be null")


class ManualAssetIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    name: str = Field(min_length=1, max_length=200)
    type: Literal["home", "car", "collectible", "private", "other"]
    value: float = Field(ge=0)
    as_of: date
    notes: Optional[str] = None
    source_url: Optional[str] = None
    mortgage_balance: Optional[float] = Field(default=None, ge=0)
    closing_cost_pct: float = Field(default=10.0, ge=0, le=100)


class ManualAssetUpdate(BaseModel):
    """Any subset of these may be supplied; unset fields are left untouched.
    notes / source_url / mortgage_balance may be cleared with null."""
    model_config = ConfigDict(allow_inf_nan=False)

    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    type: Optional[Literal["home", "car", "collectible", "private", "other"]] = None
    value: Optional[float] = Field(default=None, ge=0)
    as_of: Optional[date] = None
    notes: Optional[str] = None
    source_url: Optional[str] = None
    mortgage_balance: Optional[float] = Field(default=None, ge=0)
    closing_cost_pct: Optional[float] = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def _no_null_required(self):
        _reject_explicit_nulls(self, ("name", "type", "value", "as_of", "closing_cost_pct"))
        return self


class ManualAssetOut(ManualAssetIn):
    id: int
    # With the id, which row this is: SQLite gives a freed id away again.
    created_at: Optional[datetime] = None
    last_refreshed_at: Optional[datetime] = None
    equity: float = 0.0  # value - (mortgage_balance or 0)
    # value × (1 - closing_cost_pct/100) - mortgage; what the asset actually
    # contributes to net worth after the selling-cost haircut.
    net_equity: float = 0.0


class ManualAssetRefreshResponse(BaseModel):
    id: int
    prior_value: float
    new_value: float
    source: str  # 'next_data' | 'regex'
    last_refreshed_at: datetime


class SymbolIncomeOut(BaseModel):
    symbol: str
    description: str
    account_id: int
    account_name: str
    units: float
    current_value: float
    ttm_income: float
    annual_projection: float
    cadence: str
    last_payment_date: Optional[date]
    last_payment_amount: Optional[float]
    next_expected_date: Optional[date]
    yield_pct: float


class MonthlyProjectionOut(BaseModel):
    month: str  # YYYY-MM
    amount: float


class IncomeForecastResponse(BaseModel):
    annual_total: float
    monthly_avg: float
    by_symbol: list[SymbolIncomeOut] = []
    by_month: list[MonthlyProjectionOut] = []


class IntradayPointOut(BaseModel):
    t: int  # epoch ms
    y: float


class TickerQuoteOut(BaseModel):
    """Rich quote for a single symbol — powers the ticker card.

    Separate from /api/intraday (which focuses on account aggregation)
    because this pulls pre/post market fields that aren't on fast_info,
    plus 5-minute intraday bars for the sparkline.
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
    intraday: list[IntradayPointOut] = []


class TickerHistoryOut(BaseModel):
    """One chart window for the expanded ticker card.

    Split from TickerQuoteOut because bars are only needed once the card
    is opened, and each window caches on its own clock — folding six
    months of daily bars into the polled quote payload would re-ship them
    every refresh.
    """
    symbol: str
    range: str     # 1d | 7d | 30d | 6m
    interval: str  # bar size, e.g. '5m'
    # Intraday windows carry pre/post-market bars (04:00-20:00 ET); daily
    # bars don't. Surfaced so the card can caption what it's showing.
    extended_hours: bool = False
    # Dashed reference line on the chart: yesterday's close for 1d (the
    # move every quote screen shows), the window's first bar otherwise.
    baseline: Optional[float]
    baseline_label: str
    change: float      # last bar vs baseline
    change_pct: float
    points: list[IntradayPointOut] = []


class IntradaySymbolOut(BaseModel):
    symbol: str
    price: float
    open: Optional[float]
    previous_close: Optional[float]
    change: float
    change_pct: float
    market_state: str
    value_change: float = 0.0  # this symbol's intraday $ contribution
    # ETF used to estimate this symbol's intraday move. Set only for
    # mutual funds whose NAV updates once a day — frontend should badge
    # the row as "est." when this is non-null.
    proxy_symbol: Optional[str] = None


class IntradayAccountOut(BaseModel):
    account_id: int
    account_name: str
    change: float
    change_pct: float
    covered_value: float   # $ of positions we priced live on Yahoo
    uncovered_value: float # $ of positions Yahoo couldn't price (at stored price)
    # $ of positions priced via an ETF proxy (mutual funds whose NAV is
    # only updated once a day). Folded into `change` and `live_value`,
    # but surfaced separately so the UI can badge the row as estimated.
    estimated_value: float = 0.0
    # Current value of the account using live prices where available,
    # proxy-estimated prices for stale mutual funds, and stored prices
    # for uncovered / cash positions. Always correct to use as "what is
    # this account worth right now" — unlike `stored_total + change`
    # which double-counts when the stored price diverges from yfinance's
    # previous_close (mid-day manual sync, weekend after AM sync,
    # mutual-fund ex-dividend adjustments, etc.).
    live_value: float


class IntradayResponse(BaseModel):
    total_change: float
    total_change_pct: float
    market_state: str       # dominant state, e.g. 'REGULAR' | 'CLOSED' | 'PRE' | 'POST'
    # The trading session the change/change_pct figures belong to. Yahoo
    # replays (last close − previous close) on holidays and pre-open, so
    # without this the UI would present yesterday's move as "today's".
    # None when the session date couldn't be determined (Yahoo down).
    session_date: Optional[date] = None
    # True only when session_date is the current local date — i.e. the
    # market has actually priced today. When False the frontend should
    # label changes with session_date ("Jul 2 session"), not "today".
    priced_today: bool = False
    covered_value: float
    uncovered_value: float
    estimated_value: float = 0.0  # sum of per-account estimated_value
    live_value: float       # sum of per-account live_value — use this for live totals
    by_symbol: list[IntradaySymbolOut] = []
    by_account: list[IntradayAccountOut] = []


class ConnectionOut(BaseModel):
    """A SnapTrade brokerage authorization (one per connected institution)."""
    id: str
    brokerage_name: str
    disabled: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    account_count: int = 0
    # The institution only shares end-of-day numbers (Fidelity), so a sync
    # that just succeeded still shows the prior close.
    delayed: bool = False


class ConnectUrlResponse(BaseModel):
    redirect_url: str


# -------- SimpleFIN --------
class SimpleFINSyncResponse(BaseModel):
    accounts_upserted: int
    transactions_inserted: int
    transfers_paired: int
    snapshots_taken: int = 0
    errors: list[str] = []


class SimpleFINAccountOut(BaseModel):
    id: int
    name: str
    org_name: Optional[str]
    org_domain: Optional[str]
    currency: str
    balance: float
    available_balance: Optional[float]
    balance_date: Optional[datetime]
    kind: str
    archived: bool
    last_synced: Optional[datetime]
    # Whether the balance counts toward totals (`balance_accounts`). Not
    # `not archived`: a re-linked account's live copy counts even if
    # archived, and its superseded copies don't even if they aren't.
    counted: bool = False


class SimpleFINBalancePoint(BaseModel):
    """One end-of-day balance for a SimpleFIN account. Signed like the
    account's `balance`: credit-card debt is negative."""
    date: date
    balance: float


class SimpleFINTransactionOut(BaseModel):
    id: int
    account_id: int
    account_name: str
    posted: datetime
    transacted_at: Optional[datetime]
    amount: float  # signed
    description: str
    payee: Optional[str]
    memo: Optional[str]
    pending: bool
    is_transfer: bool
    category: Optional[str] = None
    category_manual: bool = False


class SimpleFINTransactionUpdate(BaseModel):
    """PATCH a transaction: set or clear the category. Setting marks
    the row as user-managed so future auto-runs leave it alone."""
    # Pass null to clear (returns row to auto-categorization).
    category: Optional[str] = Field(default=None, max_length=50)


class CategoryState(BaseModel):
    category: Optional[str] = Field(default=None, max_length=50)
    manual: bool = False


class CategorySetRow(BaseModel):
    """One row of a batch: what it should say and whether that was set by
    hand. With `expect`, the row is left alone unless it still says that:
    how an undo avoids taking back somebody else's later change."""
    id: int
    category: Optional[str] = Field(default=None, max_length=50)
    manual: bool = True
    expect: Optional[CategoryState] = None


class CategorySetIn(BaseModel):
    rows: list[CategorySetRow] = Field(min_length=1, max_length=50_000)


class CategorySetRowOut(BaseModel):
    id: int
    category: Optional[str]
    category_manual: bool
    applied: bool


class CategorySetOut(BaseModel):
    rows: list[CategorySetRowOut]


class CategoryRuleOut(BaseModel):
    id: int
    pattern: str
    category: str
    priority: int
    source: str
    created_at: datetime


class CategoryRuleIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=500)
    category: str = Field(min_length=1, max_length=50)
    priority: int = Field(default=100, ge=0, le=10000)
    # Putting a deleted or edited rule back as it was. A rule's age decides
    # ties of priority, and only a shipped rule may call itself one.
    created_at: Optional[datetime] = None
    source: Literal["user", "default"] = "user"


class CategorizeRequest(BaseModel):
    """Limits a run to these transactions: one rule's rows are filed without
    refiling (or clearing) rows whose rule was deleted earlier."""
    tx_ids: list[int] = Field(max_length=50_000)


class CategorizedRowOut(BaseModel):
    id: int
    was: Optional[str]
    category: Optional[str]


class CategorizeResponse(BaseModel):
    updated: int
    rules_count: int
    # What changed, for a run limited to some transactions.
    rows: list[CategorizedRowOut] = []


class SubscriptionChargeOut(BaseModel):
    posted: date
    amount: float


class SubscriptionOut(BaseModel):
    merchant_key: str
    label: str
    cadence: str  # weekly | monthly | quarterly | annual
    is_variable: bool
    mean_amount: float
    amount_stddev: float
    count: int
    first_charge_date: date
    last_charge_date: date
    next_expected_date: Optional[date] = None
    confidence: float
    confidence_band: str  # high | medium | low
    status: str  # active | cancelled_or_paused
    monthly_equivalent: float
    total_per_year: float
    recent_charges: list[SubscriptionChargeOut] = []
    sample_transaction_ids: list[int] = []
    note: str = ""  # user-authored, persists across syncs
    # Stored key the note was found under; differs from merchant_key when
    # the amount suffix drifted. Send it back as `replaces` when saving.
    note_key: Optional[str] = None
    charges_per_cycle: int = 1  # same-day charges per cycle (parallel plans)


class SubscriptionNoteUpdate(BaseModel):
    note: str = Field(default="", max_length=500)
    replaces: Optional[str] = Field(default=None, max_length=200)


class YoYRowOut(BaseModel):
    key: str
    label: str
    current_amount: float
    current_count: int
    prior_amount: Optional[float] = None
    prior_count: Optional[int] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None
    direction: str  # 'outflow' | 'inflow'


class YoYComparisonResponse(BaseModel):
    """Year-over-year (or prior-period) bucket/category comparison."""
    start_date: date
    end_date: date
    prior_start_date: date
    prior_end_date: date
    granularity: str  # 'bucket' | 'category'
    total_current: float
    total_prior: Optional[float] = None
    total_delta_abs: Optional[float] = None
    total_delta_pct: Optional[float] = None
    rows: list[YoYRowOut] = []
    unavailable: list[str] = []
    simplefin_earliest: Optional[date] = None


class EndedBill(BaseModel):
    """A forecast bill, named by the fields it has in /upcoming-bills."""
    merchant_key: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=40)
    charge_min: Optional[float] = None
    charge_max: Optional[float] = None
    merchant_label: str = Field(max_length=200)
    predicted_amount: float
    cadence: str = Field(max_length=20)
    last_actual_date: date


class EndedBillIn(EndedBill):
    ended: bool = True  # false puts it back


class EndedBillOut(EndedBill):
    ended_on: date


class UpcomingBillOut(BaseModel):
    merchant_label: str
    predicted_date: date
    predicted_amount: float
    amount_min: float
    amount_max: float
    amount_varies: bool
    source: str  # 'fidelity' | 'simplefin_bank' | 'simplefin_cc'
    confidence: str  # 'high' | 'medium' | 'low'
    cadence: str
    last_actual_date: date
    last_actual_amount: float
    count_of_observations: int
    overdue: bool = False  # predicted_date passed, charge not posted yet
    # Names the bill to PUT /ended-bills. The amounts are null unless the
    # merchant bills several plans.
    merchant_key: str
    charge_min: Optional[float] = None
    charge_max: Optional[float] = None


class UpcomingBillsResponse(BaseModel):
    as_of: date
    days: int
    total_predicted: float
    bills: list[UpcomingBillOut] = []
    # Marked as ended, and would be in `bills` if put back.
    ended: list[EndedBillOut] = []


class SubscriptionsResponse(BaseModel):
    generated_at: datetime
    lookback_days: int
    total_per_year_sum: float
    monthly_equivalent_sum: float
    count: int
    subscriptions: list[SubscriptionOut] = []


class CategoryTotalOut(BaseModel):
    """One row in the cashflow per-category breakdown."""
    category: str  # 'uncategorized' for null
    total: float  # magnitude (positive)
    count: int


class SimpleFINAccountUpdate(BaseModel):
    """Patch a SimpleFIN account: override the heuristic kind, or
    archive it. Archive removes the account from current totals AND
    from historical net-worth points — old snapshots stay in the table
    but the rendering filter excludes archived accounts at every date.
    Use it for accounts you no longer care about; use kind override for
    typos in the bank/credit_card heuristic."""
    kind: Optional[Literal["bank", "credit_card", "other"]] = None
    archived: Optional[bool] = None


class TopPurchaseOut(BaseModel):
    """One large outflow surfaced in the Top Purchases section.

    Differs from SimpleFINTransactionOut only in framing (always negative
    amount, transfers excluded by construction)."""
    id: int
    account_id: int
    account_name: str
    posted: date
    amount: float  # negative; magnitude is |amount|
    description: str
    payee: Optional[str]
    category: Optional[str] = None


class TopPurchasesPeriodOut(BaseModel):
    """One month / week of top purchases."""
    period_start: date
    transactions: list[TopPurchaseOut] = []


class TopPurchasesResponse(BaseModel):
    start_date: date
    end_date: date
    granularity: str  # 'month' | 'all'
    per_period_limit: int
    periods: list[TopPurchasesPeriodOut] = []


class StatsResponse(BaseModel):
    """Data-inventory counters for the Settings → Data & history panel."""
    snapshot_count: int
    earliest_snapshot: Optional[date] = None
    latest_snapshot: Optional[date] = None
    activity_count: int
    simplefin_transaction_count: int
    account_count: int
    simplefin_account_count: int
    manual_asset_count: int
    last_synced: Optional[datetime] = None
    # SimpleFIN health: `last_synced` above is SnapTrade-only, so it read
    # healthy while the nightly bank/card sync failed for weeks.
    simplefin_last_success: Optional[datetime] = None
    simplefin_last_attempt: Optional[datetime] = None
    simplefin_last_attempt_label: Optional[str] = None
    simplefin_last_attempt_ok: Optional[bool] = None
    simplefin_last_error: Optional[str] = None
    # No successful SimpleFIN sync in SIMPLEFIN_STALE_HOURS.
    simplefin_stale: bool = False


class SimpleFINWipeResponse(BaseModel):
    """Result of deleting all SimpleFIN data (danger-zone action)."""
    accounts_deleted: int
    transactions_deleted: int
    snapshots_deleted: int
    # Fidelity activity rows whose cross-source (TXFR-…) pair id was
    # cleared because its SimpleFIN counterpart no longer exists.
    cross_source_pairs_cleared: int = 0


# -------- Unified net cash flow (cashclass-backed) --------
class NetFlowBucketOut(BaseModel):
    """One sub-bucket inside a flow (e.g. `card_spending` under spending)."""
    key: str
    label: str
    amount: float           # signed: negative for spending/fees
    count: int


class NetFlowGroupOut(BaseModel):
    """All rows sharing one flow, with the amount that counts toward net."""
    flow: str
    label: str
    amount: float           # signed total that counts toward net (0 for transfers)
    gross_amount: float     # signed total of raw amounts, whether counted or not
    count: int
    counts_toward_net: bool
    # Sum of |amount| over the group. `gross_amount` is a SIGNED sum, so for a
    # balanced flow like transfers it nets to ~0 and tells the reader nothing —
    # a month that moved money in both directions would read "$0 transfers".
    gross_magnitude: float = 0.0
    buckets: list[NetFlowBucketOut] = []


class NetPeriodOut(BaseModel):
    """Signed monthly net. `partial` marks a month that hasn't finished yet
    — mid-month the income side is systematically understated (a
    semi-monthly paycheck may not have landed), so a bare comparison
    against a full month of spending reads pessimistically."""
    period_start: date
    income: float
    investment_income: float
    spending: float         # negative
    fees: float             # negative
    net: float
    transfers: float        # gross magnitude moved between own pockets
    unclassified: float     # gross magnitude we couldn't classify
    partial: bool = False
    # Rows contributing to this month. Zero means "nothing synced", which is a
    # different claim from "net was zero" and must not render as break-even.
    row_count: int = 0


class NetResponse(BaseModel):
    """"Did I save or lose money?" — one signed number, plus the bracket.

    `net` counts only dollars crossing the household boundary. Trades,
    internal transfers and credit-card payments net zero by construction.

    Because some rows can't be classified confidently, the honest answer is
    a point estimate plus a range: `net_if_unclassified_income` and
    `net_if_unclassified_spending` bound it. When they're equal there was
    nothing ambiguous in the window.
    """
    start_date: date
    end_date: date
    net: float
    income: float
    investment_income: float
    spending: float
    fees: float
    net_if_unclassified_income: float
    net_if_unclassified_spending: float
    # Non-net context: money moved between the user's own accounts.
    moved_from_investments: float = 0.0
    moved_into_investments: float = 0.0
    groups: list[NetFlowGroupOut] = []
    monthly: list[NetPeriodOut] = []
    # Sum checks — every row is either counted or excluded, never both.
    counted_total: float = 0.0
    excluded_total: float = 0.0
    all_rows_total: float = 0.0
    row_count: int = 0
    warnings: list[str] = []


class PairingBackfillResponse(BaseModel):
    """Result of re-running the pairers across all history (not just the
    rolling window a live sync covers)."""
    washes_paired: int = 0
    internal_transfers_paired: int = 0
    cross_source_paired: int = 0
    simplefin_transfers_paired: int = 0
    errors: list[str] = []


class DuplicateAccountMemberOut(BaseModel):
    account_id: int
    name: str
    org_name: Optional[str] = None
    archived: bool
    transactions: int
    overlap_with_canonical: int
    unique_to_this: int
    is_canonical: bool


class DuplicateAccountGroupOut(BaseModel):
    """A set of SimpleFIN accounts that look like the same real account.

    Re-authorizing an institution makes SimpleFIN expose one account under
    two ids; both then sync and every charge counts twice.
    """
    name: str
    kind: Optional[str] = None
    suggested_keep: int
    suggested_archive: list[int] = []
    accounts: list[DuplicateAccountMemberOut] = []


# -------- User-editable cash-flow rules --------
class FlowRuleOut(BaseModel):
    id: int
    pattern: str
    flow: str
    applies_to: str
    priority: int
    source: str
    note: Optional[str] = None
    created_at: Optional[datetime] = None


class FlowRuleIn(BaseModel):
    """Create/replace a flow rule.

    `flow` decides whether matching rows count toward net at all, so this is
    the escape hatch for anything the built-in heuristics can't infer — most
    usefully a payroll descriptor that changes per pay run.
    """
    pattern: str = Field(min_length=1, max_length=300)
    flow: Literal["income", "investment_income", "spending", "fees",
                  "transfer", "portfolio", "unclassified"]
    applies_to: Literal["any", "inflow", "outflow"] = "any"
    priority: int = Field(default=50, ge=0, le=1000)
    note: Optional[str] = Field(default=None, max_length=200)
    # As for CategoryRuleIn: only to put a rule back as it was.
    created_at: Optional[datetime] = None
    source: Literal["user", "default"] = "user"


class FlowRuleMatchOut(BaseModel):
    """One row a candidate rule would reclassify — so the effect is visible
    before saving."""
    source: str
    date: date
    account_name: str
    description: str
    amount: float
    current_flow: str
    new_flow: str


class FlowRulePreviewResponse(BaseModel):
    pattern: str
    flow: str
    applies_to: str
    valid: bool
    error: Optional[str] = None
    match_count: int = 0
    net_delta: float = 0.0
    samples: list[FlowRuleMatchOut] = []


# -------- Unified ledger (both stores, one classified row list) --------
class LedgerRowOut(BaseModel):
    """One money movement from either store, already classified.

    `amount` is the raw signed value; `net_amount` is what actually counts
    toward net (0 for transfers, portfolio churn and unclassified rows). Both
    are returned so the UI can show the real number on the row while the
    headline only ever sums `net_amount`.
    """
    key: str                    # stable "{source}:{id}" identifier
    source: str                 # 'brokerage' | 'simplefin'
    row_id: int
    date: date
    account_id: int
    account_name: str
    description: str
    type_or_category: str
    amount: float
    net_amount: float
    flow: str
    flow_label: str
    bucket: Optional[str] = None
    bucket_label: Optional[str] = None
    counts_toward_net: bool
    reason: str
    pair_id: Optional[str] = None


class LedgerResponse(BaseModel):
    start_date: date
    end_date: date
    rows: list[LedgerRowOut] = []
    total_rows: int = 0
    truncated: bool = False
    # Same roll-up as /cashflow/net so a caller can render a headline without
    # a second request.
    net: float = 0.0
    income: float = 0.0
    investment_income: float = 0.0
    spending: float = 0.0
    fees: float = 0.0
    flow_totals: dict[str, float] = {}
    flow_counts: dict[str, int] = {}
