"""SQLModel tables."""
from datetime import date, datetime, timezone
from typing import Optional
from sqlalchemy import UniqueConstraint
from sqlmodel import SQLModel, Field


def _utcnow():
    return datetime.now(timezone.utc)


class AccountRow(SQLModel, table=True):
    __tablename__ = "accounts"
    id: Optional[int] = Field(default=None, primary_key=True)
    snaptrade_id: str = Field(unique=True, index=True)
    name: str
    number: Optional[str] = None
    institution: Optional[str] = None
    type: Optional[str] = None  # taxable | roth_ira | traditional_401k | traditional_ira | employer_plan | 529 | other
    # Set when the user picked the type (PATCH /accounts); sync and the
    # startup reclassify then never re-guess it.
    type_manual: bool = Field(default=False)
    total: float = 0.0
    last_synced: Optional[datetime] = None
    # Archived accounts still contribute to historical net-worth charts
    # (via snapshots + activities) but are excluded from the accounts list,
    # totals, and intraday aggregates. Useful for rolled-over
    # 401(k)s that ended at $0 and would otherwise clutter the UI.
    archived: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=_utcnow)


class PositionRow(SQLModel, table=True):
    __tablename__ = "positions"
    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="accounts.id", index=True)
    symbol: str = Field(index=True)
    description: Optional[str] = None
    category: Optional[str] = None  # cash | equity | bond | other
    units: float
    price: float
    avg_cost: float = 0.0
    cash_equivalent: bool = False
    as_of: datetime = Field(default_factory=_utcnow)


class SnapshotRow(SQLModel, table=True):
    __tablename__ = "snapshots"
    __table_args__ = (
        # One snapshot per account per day. Without this a cron + manual
        # sync overlapping could create duplicate rows silently inflating
        # /api/networth totals.
        UniqueConstraint("snapshot_date", "account_id", name="uq_snapshot_date_account"),
    )
    id: Optional[int] = Field(default=None, primary_key=True)
    snapshot_date: date = Field(index=True)
    account_id: int = Field(foreign_key="accounts.id", index=True)
    total: float
    cash: float = 0.0
    equity: float = 0.0
    bond: float = 0.0
    other: float = 0.0
    created_at: datetime = Field(default_factory=_utcnow)


class ActivityRow(SQLModel, table=True):
    __tablename__ = "activities"
    id: Optional[int] = Field(default=None, primary_key=True)
    snaptrade_id: str = Field(unique=True, index=True)
    account_id: int = Field(foreign_key="accounts.id", index=True)
    trade_date: date = Field(index=True)
    settlement_date: Optional[date] = None
    type: str = Field(index=True)  # BUY, SELL, DIVIDEND, REI, CONTRIBUTION, etc.
    symbol: Optional[str] = None
    description: Optional[str] = None
    units: Optional[float] = None
    price: Optional[float] = None
    amount: Optional[float] = None  # net cash impact
    raw_json: str = ""  # full original record as JSON
    # When non-null, this activity is paired with another row and
    # should be excluded from real-spending aggregations:
    #   - "WASH-..." — same merchant in+out (e.g. cancelled car purchase)
    #   - "INTXFR-..." — internal transfer between user's Fidelity
    #     sub-accounts (Brokerage → Roth IRA, etc.)
    #   - "TXFR-..." — cross-source: Fidelity CC payment matched to a
    #     SimpleFIN credit-card account inflow (the actual spending
    #     lives on the SimpleFIN side, so this row is dedup'd out).
    # The prefix encodes the kind for diagnostic clarity; consumers
    # only need `IS NULL` / `IS NOT NULL` to filter.
    transfer_pair_id: Optional[str] = Field(default=None, index=True)


class AssumptionsRow(SQLModel, table=True):
    __tablename__ = "assumptions"
    id: Optional[int] = Field(default=None, primary_key=True)
    scenario: str = Field(unique=True)  # 'low' | 'base' | 'high'
    equity_return: float
    bond_return: float
    cash_yield: float
    inflation: float


class ManualAssetRow(SQLModel, table=True):
    __tablename__ = "manual_assets"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    type: str  # home | car | collectible | private | other
    value: float
    as_of: date
    notes: Optional[str] = None
    # URL we scrape weekly to auto-refresh `value` (currently supports Zillow
    # home-detail pages). Null for manual-only assets.
    source_url: Optional[str] = None
    # Remaining loan against this asset (e.g. mortgage). Net contribution to
    # net worth is value - mortgage_balance. Null/0 means no debt attached.
    mortgage_balance: Optional[float] = None
    # Percentage of the sale price lost to selling frictions (closing
    # costs, realtor fees, staging/repairs). Applied to get
    # `net_equity = value * (1 - closing_cost_pct/100) - mortgage_balance`. Default 10%
    # is a typical round number for residential real estate; set to 0
    # for assets with no selling cost (cash-like, collectibles sold FSBO).
    closing_cost_pct: float = Field(default=10.0)
    last_refreshed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=_utcnow)


# -------- SimpleFIN: bank + credit card aggregation --------
# Separate from AccountRow/ActivityRow because the data shape is
# fundamentally different (no securities, no rollovers, no settlement
# date) and conflating them would force every brokerage code path to
# think about money-only accounts.
class SimpleFINAccountRow(SQLModel, table=True):
    __tablename__ = "simplefin_accounts"
    id: Optional[int] = Field(default=None, primary_key=True)
    simplefin_id: str = Field(unique=True, index=True)
    name: str
    org_name: Optional[str] = None
    org_domain: Optional[str] = None
    currency: str = "USD"
    # Signed: positive for bank deposits, negative for credit-card debt
    # (SimpleFIN reports CC balances as negative).
    balance: float = 0.0
    available_balance: Optional[float] = None
    balance_date: Optional[datetime] = None
    # 'bank' | 'credit_card' | 'other'. Heuristic on first sync: negative
    # balance → credit_card, otherwise bank. The user can override it.
    kind: str = Field(default="bank", index=True)
    archived: bool = Field(default=False, index=True)
    last_synced: Optional[datetime] = None
    created_at: datetime = Field(default_factory=_utcnow)


class SimpleFINSnapshotRow(SQLModel, table=True):
    """One balance snapshot per SimpleFIN account per day. Kept separate
    from SnapshotRow because the data is signed (CC liabilities are
    negative) and there's no allocation breakdown — folding them into
    SnapshotRow would force every brokerage code path to handle the
    new shape.

    Account `kind` is read live from `SimpleFINAccountRow` at query
    time, not snapshotted here — so reclassifying an account
    retroactively flips its historical contribution between assets and
    liabilities. Stick to per-day balance only.
    """
    __tablename__ = "simplefin_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date", "simplefin_account_id",
            name="uq_sf_snapshot_date_account",
        ),
    )
    id: Optional[int] = Field(default=None, primary_key=True)
    snapshot_date: date = Field(index=True)
    simplefin_account_id: int = Field(
        foreign_key="simplefin_accounts.id", index=True,
    )
    balance: float  # signed: bank+, credit_card-
    # When the bridge says `balance` was as of (its balance-date) — for live
    # snapshots, which can lag their snapshot_date (pre-dawn nightly, stale
    # bridge). Null on backfilled rows and on rows from before this column.
    balance_as_of: Optional[datetime] = None
    created_at: datetime = Field(default_factory=_utcnow)


class SimpleFINTransactionRow(SQLModel, table=True):
    __tablename__ = "simplefin_transactions"
    id: Optional[int] = Field(default=None, primary_key=True)
    # SimpleFIN-assigned stable id; lets re-syncs be idempotent.
    simplefin_id: str = Field(unique=True, index=True)
    account_id: int = Field(foreign_key="simplefin_accounts.id", index=True)
    posted: datetime = Field(index=True)
    transacted_at: Optional[datetime] = None
    # Signed: negative=outflow (purchase / withdrawal),
    # positive=inflow (deposit / refund / CC payment received).
    amount: float = 0.0
    description: str = ""
    payee: Optional[str] = None
    memo: Optional[str] = None
    pending: bool = False
    # When non-null, this row is one leg of a detected transfer (e.g. CC
    # payment from checking). Both legs share the same id. "Top purchases"
    # and cashflow aggregations exclude rows with a pair set.
    transfer_pair_id: Optional[str] = Field(default=None, index=True)
    # Auto-applied at sync time via CategoryRuleRow regex; can be
    # overridden per-row via PATCH. Null = uncategorized.
    category: Optional[str] = Field(default=None, index=True)
    # True when the user explicitly set the category (via PATCH); the
    # auto-categorize pass leaves these alone unless force=true.
    category_manual: bool = Field(default=False)
    raw_json: str = ""


class SyncStatusRow(SQLModel, table=True):
    """Outcome of the latest sync attempt per source ('simplefin'; and
    'daily_job', stamped when the nightly job finishes), updated in place, so
    the app can show a sync that keeps failing."""
    __tablename__ = "sync_status"
    source: str = Field(primary_key=True)
    attempted_at: Optional[datetime] = None
    label: str = ""  # 'Daily' | 'Startup' | 'Retry 1' | 'Manual' …
    ok: bool = False
    # Scrubbed of access-URL credentials; on success, any soft warnings.
    error: Optional[str] = None


class PairRejectionRow(SQLModel, table=True):
    """Two rows the user said are NOT a pair, by undoing an auto pair of them.

    The auto-pairers skip exactly this combination, or the next sync would
    just re-create the pair they removed. It is per *pair*, not per row: a
    leg of a wrong pair must still be free to pair with its right
    counterpart. Kept out of `transfer_pair_id` on purpose: every
    aggregation reads a non-null pair id as "excluded", so a tombstone there
    would hide the rows instead of restoring them.

    Legs are `(source, key)`: source 'activity' | 'simplefin', key the
    source's own stable id (`snaptrade_id` / `simplefin_id`), not the rowid,
    which SQLite can reuse after a delete. Stored in sorted order so a pair
    has one spelling.
    """
    __tablename__ = "pair_rejections"
    __table_args__ = (
        UniqueConstraint("a_source", "a_key", "b_source", "b_key",
                         name="uq_pair_rejection"),
    )
    id: Optional[int] = Field(default=None, primary_key=True)
    a_source: str
    a_key: str
    b_source: str
    b_key: str
    # The undone pair id, for diagnostics.
    pair_id: str
    created_at: datetime = Field(default_factory=_utcnow)


class SubscriptionNoteRow(SQLModel, table=True):
    """User-authored note attached to a detected subscription, keyed
    by `merchant_key` (the same string the subscriptions detector
    emits). A multi-cluster merchant's key carries its mean amount
    (`apple.com/bill::9.99`), which drifts, so the read side falls back
    to the nearest same-merchant note (`subscriptions.match_notes`).

    Stored separately from `simplefin_transactions` so notes persist
    even when the underlying charges roll out of the lookback window.
    """
    __tablename__ = "subscription_notes"
    merchant_key: str = Field(primary_key=True, max_length=200)
    note: str = Field(default="", max_length=500)
    updated_at: datetime = Field(default_factory=_utcnow)


class EndedBillRow(SQLModel, table=True):
    """A recurring bill the user says is over: a loan paid off, a plan
    cancelled. Its charges up to `ended_on` stop predicting new ones
    (`recurrence.forecast_bills`), so a bill that starts up again is forecast
    from its new charges alone.

    The bill is named by what its charges have in common: the forecast is
    worked out anew on every read and has no ids. `id` is those four joined,
    so that one bill is marked once.
    """
    __tablename__ = "ended_bills"
    id: str = Field(primary_key=True)
    merchant_key: str = Field(max_length=200)
    source: str
    # Charge amounts of this plan when the merchant bills several (Apple
    # $0.99 and $9.99); null = all of the merchant's charges.
    charge_min: Optional[float] = None
    charge_max: Optional[float] = None
    ended_on: date
    # What the forecast last said, to list it by.
    merchant_label: str = Field(max_length=200)
    predicted_amount: float
    cadence: str
    last_actual_date: date


class CategoryRuleRow(SQLModel, table=True):
    """Regex → category mapping. Applied in `priority` order (lower
    first); first match wins. `source='default'` rows are seeded once
    on init; `source='user'` rows are user-created."""
    __tablename__ = "category_rules"
    id: Optional[int] = Field(default=None, primary_key=True)
    pattern: str  # case-insensitive Python regex matched against payee+description
    category: str  # 'dining' | 'groceries' | ... (free-form, lowercase)
    priority: int = Field(default=100, index=True)
    source: str = Field(default="user")  # 'default' | 'user'
    created_at: datetime = Field(default_factory=_utcnow)


class FlowRuleRow(SQLModel, table=True):
    """Regex → cash **flow** override, for both brokerage and bank rows.

    Distinct from `CategoryRuleRow`, which only labels *spending* categories
    on SimpleFIN rows. A flow rule decides whether a row counts toward net at
    all, so it's the escape hatch for anything the built-in heuristics in
    `engine/cashclass.py` can't infer from a description.

    For example, a pay descriptor can vary per pay run, or not say "payroll"
    at all. The engine deliberately refuses to guess that
    an unrecognized deposit is income — booking a transfer as earnings is the
    flattering error — so the user needs a way to say "this source is my
    paycheck" once.

    Rules are consulted BEFORE the heuristics and win outright. `source`
    distinguishes seeded defaults from user rows so a shipped default can be
    edited or deleted like any other.
    """
    __tablename__ = "flow_rules"
    id: Optional[int] = Field(default=None, primary_key=True)
    # Case-insensitive Python regex, matched against payee + description.
    pattern: str
    # One of engine.cashclass's FLOW_* values.
    flow: str
    # 'any' | 'inflow' | 'outflow' — guards against a rule meant for
    # paychecks also firing on a same-named outflow.
    applies_to: str = Field(default="any")
    priority: int = Field(default=50, index=True)
    source: str = Field(default="user")  # 'default' | 'user'
    note: Optional[str] = Field(default=None, max_length=200)
    created_at: datetime = Field(default_factory=_utcnow)


class WriteReceiptRow(SQLModel, table=True):
    """Answer of a write that carried an Idempotency-Key (api/receipts.py)."""
    __tablename__ = "write_receipts"
    key: str = Field(primary_key=True)
    path: str
    answer: str  # JSON
    # The row it made, and whether that was deleted since: its id may be
    # another row's by now.
    made_table: Optional[str] = Field(default=None, index=True)
    made_id: Optional[int] = None
    gone: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow, index=True)
