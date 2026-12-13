"""FastAPI routes."""
import json
import math
import re
from bisect import bisect_right
from contextlib import contextmanager
from uuid import uuid4
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from dataclasses import replace as dataclass_replace
from typing import Optional
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy import delete, func, insert
from sqlmodel import Session, select

from ..db import get_session
from ..db.models import (
    AccountRow, PositionRow, SnapshotRow, ActivityRow,
    ManualAssetRow,
    SimpleFINAccountRow, SimpleFINTransactionRow, SimpleFINSnapshotRow,
    CategoryRuleRow, EndedBillRow, SubscriptionNoteRow, FlowRuleRow,
)
from ..engine import (
    SnapTradeClient, compute_growth, project_scenarios,
)
from ..engine.growth import (
    category_amount, classify_activity, compute_growth_by_year, drop_wash_pairs,
)
from ..engine.projection import ProjectionInputs
from ..engine.sf_eligible import eligible_simplefin_rows
from ..engine.snaptrade_sync import (
    RETIREMENT_ACCOUNT_TYPES, full_sync, scrub_snaptrade,
)
from ..engine.simplefin_sync import (
    SimpleFINClient, sync_simplefin,
    backfill_simplefin_balances, balance_accounts,
)
from .receipts import BornAt, WriteKey, erase_once, replayed, this_row, write_once
from .schemas import (
    AccountOut, AccountUpdate, PositionOut, NetWorthPoint, ActivityOut, GrowthResponse,
    ActivityPairRequest, ActivityPairResponse,
    ProjectionRequest, ProjectionResponse, ProjectionScenarioOut, ProjectionPointOut,
    SyncResponse, ManualAssetIn, ManualAssetOut, ManualAssetRefreshResponse,
    ManualAssetUpdate,
    BackfillResponse, AccountChangeOut, SimpleFINBalancePoint,
    IncomeForecastResponse, SymbolIncomeOut, MonthlyProjectionOut,
    IntradayResponse, IntradaySymbolOut, IntradayAccountOut, TickerQuoteOut,
    TickerHistoryOut, IntradayPointOut,
    ConnectionOut, ConnectUrlResponse,
    CashflowResponse, AccountCashflowOut,
    CashflowTimeseriesResponse, CashflowPeriodOut,
    SimpleFINSyncResponse, SimpleFINAccountOut, SimpleFINTransactionOut,
    SimpleFINAccountUpdate, SimpleFINTransactionUpdate,
    TopPurchasesResponse, TopPurchasesPeriodOut, TopPurchaseOut,
    CategoryRuleOut, CategoryRuleIn, CategorizeResponse, CategoryTotalOut,
    SubscriptionOut, SubscriptionsResponse, SubscriptionChargeOut,
    SubscriptionNoteUpdate,
    CategorizeRequest, CategorizedRowOut, CategorySetIn, CategorySetOut, CategorySetRowOut,
    EndedBillIn, EndedBillOut, UpcomingBillOut, UpcomingBillsResponse,
    YoYComparisonResponse, YoYRowOut,
    RealSpendingResponse, RealSpendingBucketOut, RealSpendingPeriodOut,
    NetResponse, NetFlowGroupOut, NetFlowBucketOut, NetPeriodOut,
    PairingBackfillResponse, DuplicateAccountGroupOut,
    FlowRuleOut, FlowRuleIn, FlowRulePreviewResponse, FlowRuleMatchOut,
    LedgerResponse, LedgerRowOut,
    BurnRateResponse, BurnRateBreakdownOut,
    CashDragResponse, CashHoldingOut, AlternativeFundOut,
    StatsResponse, SimpleFINWipeResponse,
)
import statistics as _stats
from ..engine.cash_drag import compute_cash_drag
from ..engine.cashclass import DEFAULT_FLOW_RULES, flow_rule_order
from ..engine.categorize import DEFAULT_RULES, categorize_all, categorize_rows
from ..engine.patterns import pattern_problem
from ..engine.backfill import backfill_historical, close_coverage
from ..engine.income import forecast_income
from ..engine.zillow import scrape_zillow_value, is_zillow_url, ScrapeError
from ..engine.quotes import (
    DetailedQuote,
    fetch_quotes,
    fetch_detailed_quote,
    fetch_daily_closes,
    fetch_price_history,
    includes_extended_hours,
    last_trading_date,
    PRICE_HISTORY_RANGES,
)
from ..engine.fund_proxies import proxy_for
from ..util.time import APP_TZ, today_local
from ..util.locks import sync_lock, try_acquire

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------
# Health + sync
# ------------------------------------------------------------------
@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/backfill", response_model=BackfillResponse)
def trigger_backfill(session: Session = Depends(get_session)):
    """Reconstruct historical end-of-day snapshots, covering both data sources.

    Brokerage: walks each account's activities in reverse to recover daily
    positions and cash balances, valuing each day at the REAL market close
    where Yahoo covers the symbol (forward-filled over weekends/holidays)
    and interpolating between known activity prices otherwise. Bank/credit
    (SimpleFIN): walks transactions backward from the current balance to
    recover exact end-of-day balances for missing days (e.g. an outage
    gap). Needs current positions/activities + SimpleFIN transactions
    synced first. Safe to re-run — upserts by (date, account), except
    accounts holding a symbol Yahoo can't price (a 529's plan code): their
    existing sync-time snapshots are kept and only missing days are
    filled, since an interpolated rewrite would flatten real history.
    """
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(
                409,
                "Another sync or backfill is running; try again in a minute.",
            )
        try:
            # Real daily closes across the full activity range, for every
            # non-cash symbol we know about. Yahoo misses (529 plan codes)
            # fall back to interpolation, but only for days with no snapshot.
            earliest_act = session.exec(
                select(ActivityRow).order_by(ActivityRow.trade_date.asc()).limit(1)
            ).first()
            closes = {}
            if earliest_act:
                symbols = sorted({
                    p.symbol
                    for p in session.exec(select(PositionRow)).all()
                    if p.symbol and not p.cash_equivalent
                } | {
                    a.symbol
                    for a in session.exec(select(ActivityRow)).all()
                    if a.symbol
                })
                closes = fetch_daily_closes(
                    symbols, earliest_act.trade_date, today_local()
                )
            _, uncovered = close_coverage(session, closes)
            result = backfill_historical(
                session, market_closes=closes,
                fill_missing_only_ids=set(uncovered),
                anchor_days=7,
            )
            result.warnings.extend(
                f"{name}: no market closes for {', '.join(missing)}; kept "
                f"existing snapshots, filled only missing days"
                for name, missing in uncovered.values()
            )
            sf_result = backfill_simplefin_balances(session)
        except Exception as e:
            raise HTTPException(500, f"Backfill failed: {e}")
    # Merge the two sources' date ranges for one summary line.
    dates = [d for d in (result.earliest_date, sf_result.earliest_date) if d]
    earliest = min(dates) if dates else None
    dates = [d for d in (result.latest_date, sf_result.latest_date) if d]
    latest = max(dates) if dates else None
    return BackfillResponse(
        accounts_processed=result.accounts_processed,
        snapshots_written=result.snapshots_written,
        simplefin_accounts_processed=sf_result.accounts_processed,
        simplefin_snapshots_written=sf_result.snapshots_written,
        earliest_date=earliest,
        latest_date=latest,
        warnings=result.warnings + sf_result.warnings,
    )


@router.get("/accounts-change", response_model=list[AccountChangeOut])
def accounts_change(session: Session = Depends(get_session)):
    """Newest snapshot per account vs. the last one with a different value.

    The nightly reconcile writes today's row at yesterday's close and
    weekend rows at Friday's, so the row before the newest is often the
    same close carried forward, and "newest vs the one before" would read
    $0 for every reconciled account. Skipping rows that repeat the newest
    value pairs the last close with the close before it. Accounts the
    reconcile can't price (529 plan codes) keep their sync-time rows, so
    the newest row stays their current value and is compared with the
    last balance that differed from it. No Yahoo call, since this is the
    fallback for when /intraday can't price.
    """
    from ..db.models import SnapshotRow as _SR
    accts = session.exec(
        select(AccountRow).where(AccountRow.archived == False)  # noqa: E712
    ).all()
    out: list[AccountChangeOut] = []
    for a in accts:
        rows = session.exec(
            select(_SR).where(_SR.account_id == a.id)
            .order_by(_SR.snapshot_date.desc()).limit(14)
        ).all()
        if not rows:
            continue
        latest = rows[0]
        prior = next(
            (r for r in rows[1:] if round(r.total, 2) != round(latest.total, 2)),
            rows[1] if len(rows) > 1 else None,
        )
        today_val = latest.total
        prior_val = prior.total if prior else latest.total
        change_abs = today_val - prior_val
        change_pct = (change_abs / prior_val * 100) if prior_val > 0 else 0.0
        out.append(AccountChangeOut(
            account_id=a.id,
            account_name=a.name,
            today=round(today_val, 2),
            prior=round(prior_val, 2),
            change_abs=round(change_abs, 2),
            change_pct=change_pct,
            prior_date=prior.snapshot_date if prior else None,
        ))
    return out


# ------------------------------------------------------------------
# SnapTrade connections (brokerage authorizations)
# ------------------------------------------------------------------
@router.get("/snaptrade/connect-url", response_model=ConnectUrlResponse)
def snaptrade_connect_url():
    """Generate a single-use URL to SnapTrade's Connection Portal.

    Open it in a browser. The user picks a broker (or edits
    an existing connection to authorize additional accounts) and is returned
    to SnapTrade. The next manual sync picks up the changes.
    """
    client = SnapTradeClient()
    try:
        url = client.get_login_url()
    except RuntimeError as e:
        raise HTTPException(503, f"SnapTrade not configured: {e}")
    except Exception as e:
        raise HTTPException(502, f"SnapTrade login URL failed: {scrub_snaptrade(e)}")
    if not url:
        raise HTTPException(502, "SnapTrade returned no redirect URL")
    return ConnectUrlResponse(redirect_url=url)


@router.get("/snaptrade/connections", response_model=list[ConnectionOut])
def snaptrade_list_connections(session: Session = Depends(get_session)):
    """List existing brokerage authorizations on the user's SnapTrade account."""
    client = SnapTradeClient()
    try:
        raw = client.list_connections()
    except RuntimeError:  # no SnapTrade keys: nothing is connected
        return []
    except Exception as e:
        raise HTTPException(502, f"SnapTrade list failed: {scrub_snaptrade(e)}")
    if not isinstance(raw, list):
        return []
    # Pair each authorization with the count of local accounts tied to it.
    # SnapTrade accounts carry a brokerage_authorization id; we stored the
    # SnapTrade account id but not the brokerage_authorization id, so count
    # by brokerage name as a best-effort shim.
    local_accts = session.exec(select(AccountRow)).all()
    by_inst: Counter = Counter((a.institution or "").lower() for a in local_accts)
    out: list[ConnectionOut] = []
    for item in raw:
        brokerage = item.get("brokerage") or {}
        name = brokerage.get("name") or brokerage.get("display_name") or "Unknown"
        # Not declared by the SDK, so its shape isn't checked for us.
        mode = item.get("data_freshness_mode")
        out.append(ConnectionOut(
            id=str(item.get("id", "")),
            brokerage_name=name,
            disabled=bool(item.get("disabled") or item.get("is_disabled")),
            created_at=str(item.get("created_date") or item.get("created_at") or "") or None,
            updated_at=str(item.get("updated_date") or item.get("updated_at") or "") or None,
            account_count=by_inst.get(name.lower(), 0),
            delayed=isinstance(mode, dict) and mode.get("institution") == "delayed",
        ))
    return out


@router.delete("/snaptrade/connections/{authorization_id}", status_code=204)
def snaptrade_remove_connection(authorization_id: str):
    """Remove a brokerage authorization. Local accounts linked to it stop syncing."""
    client = SnapTradeClient()
    try:
        client.remove_connection(authorization_id)
    except RuntimeError as e:
        raise HTTPException(503, f"SnapTrade not configured: {e}")
    except Exception as e:
        raise HTTPException(502, f"SnapTrade delete failed: {scrub_snaptrade(e)}")


@router.post("/sync", response_model=SyncResponse)
def trigger_sync(session: Session = Depends(get_session)):
    """Manually trigger a full SnapTrade sync. Normally runs daily via cron."""
    client = SnapTradeClient()
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(
                409,
                "Another sync or backfill is running; try again in a minute.",
            )
        try:
            result = full_sync(session, client)
        except RuntimeError as e:
            raise HTTPException(503, f"SnapTrade not configured: {e}")
        except Exception as e:
            raise HTTPException(500, f"Sync failed: {scrub_snaptrade(e)}")
        # Same tail as the nightly job: the sync just overwrote today's
        # snapshots with SnapTrade's stale prices, so re-price recent days
        # at real closes, or a manual Sync shows a fake drop until tonight.
        try:
            from ..engine.backfill import reconcile_recent_snapshots
            reconcile_recent_snapshots(session, days=14)
        except Exception as e:
            session.rollback()
            result.errors.append(f"snapshot reconcile failed: {e}")
    return SyncResponse(
        accounts_upserted=result.accounts_upserted,
        positions_upserted=result.positions_upserted,
        activities_inserted=result.activities_inserted,
        snapshots_taken=result.snapshots_taken,
        errors=result.errors,
    )


# ------------------------------------------------------------------
# Accounts
# ------------------------------------------------------------------
def _account_to_out(session: Session, a: AccountRow, include_positions: bool = True) -> AccountOut:
    positions = session.exec(
        select(PositionRow).where(PositionRow.account_id == a.id)
    ).all() if include_positions else []

    alloc = {"cash": 0.0, "equity": 0.0, "bond": 0.0, "other": 0.0}
    pos_out = []
    for p in positions:
        value = p.units * p.price
        unrealized = value - p.avg_cost * p.units
        cat = p.category or "other"
        if cat not in alloc:
            cat = "other"
        alloc[cat] += value
        pos_out.append(PositionOut(
            id=p.id,
            symbol=p.symbol,
            description=p.description,
            category=cat,
            units=p.units,
            price=p.price,
            avg_cost=p.avg_cost,
            value=round(value, 2),
            unrealized_gain=round(unrealized, 2),
            cash_equivalent=p.cash_equivalent,
        ))

    total = a.total or 0
    allocation = {
        k: {"value": round(v, 2), "pct": round((v / total * 100) if total else 0, 2)}
        for k, v in alloc.items()
    }
    return AccountOut(
        id=a.id,
        snaptrade_id=a.snaptrade_id,
        name=a.name,
        number=a.number,
        institution=a.institution,
        type=a.type,
        total=a.total,
        allocation=allocation,
        last_synced=a.last_synced,
        archived=a.archived,
        positions=pos_out,
    )


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(
    include_archived: bool = False,
    session: Session = Depends(get_session),
):
    q = select(AccountRow).order_by(AccountRow.name)
    if not include_archived:
        q = q.where(AccountRow.archived == False)  # noqa: E712
    accts = session.exec(q).all()
    return [_account_to_out(session, a, include_positions=True) for a in accts]


@router.get("/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: int, session: Session = Depends(get_session)):
    a = session.get(AccountRow, account_id)
    if not a:
        raise HTTPException(404, "Account not found")
    return _account_to_out(session, a, include_positions=True)


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(
    account_id: int,
    update: AccountUpdate,
    session: Session = Depends(get_session),
):
    a = session.get(AccountRow, account_id)
    if not a:
        raise HTTPException(404, "Account not found")
    if update.archived is not None:
        a.archived = update.archived
    if update.type is not None:
        a.type = update.type
        a.type_manual = True
    session.add(a)
    session.commit()
    session.refresh(a)
    return _account_to_out(session, a, include_positions=True)


# ------------------------------------------------------------------
# Net worth / snapshots
# ------------------------------------------------------------------
@router.get("/networth", response_model=list[NetWorthPoint])
def networth(
    start: Optional[date] = None,
    end: Optional[date] = None,
    account_id: Optional[int] = None,
    session: Session = Depends(get_session),
):
    """Net worth time series — aggregates per-account snapshots by date,
    with forward-fill per account so a day with partial coverage shows
    each account's last-known value instead of silently dropping it.

    When `account_id` is given, only that account's snapshots are returned
    (no cross-account forward-fill).
    """
    requested_account: Optional[AccountRow] = None
    if account_id is not None:
        # 404 for unknown ids rather than silently returning an empty list —
        # distinguishes "no snapshots yet" from "wrong account id".
        requested_account = session.get(AccountRow, account_id)
        if not requested_account:
            raise HTTPException(404, f"Account {account_id} not found")
    q = select(SnapshotRow)
    if start:
        q = q.where(SnapshotRow.snapshot_date >= start)
    if end:
        q = q.where(SnapshotRow.snapshot_date <= end)
    if account_id is not None:
        q = q.where(SnapshotRow.account_id == account_id)
    snaps = session.exec(q.order_by(SnapshotRow.snapshot_date)).all()
    # NB: don't early-return on empty `snaps` — SimpleFIN-only users have no
    # brokerage snapshots but still expect a populated /networth series.

    # Per-account history: no forward-fill across accounts
    if account_id is not None:
        is_retirement = (
            requested_account.type or ""
        ) in RETIREMENT_ACCOUNT_TYPES
        out = []
        for s in sorted(snaps, key=lambda s: s.snapshot_date):
            out.append(NetWorthPoint(
                date=s.snapshot_date,
                total=round(s.total, 2),
                cash=round(s.cash, 2),
                equity=round(s.equity, 2),
                bond=round(s.bond, 2),
                other=round(s.other, 2),
                brokerage_retirement=round(s.total, 2) if is_retirement else 0.0,
                brokerage_taxable=0.0 if is_retirement else round(s.total, 2),
            ))
        return out

    # Group snapshots per account, sorted ascending. Then for each observed
    # date, sum each account's latest snapshot on or before that date.
    # Seed each account with its last row before `start` so a window's
    # first days forward-fill the true earlier value, and with its first
    # row after `end` so an account first snapshotted later still gets
    # the flat back-fill below — a day's total must not depend on the
    # requested window.
    per_account: dict[int, list[SnapshotRow]] = defaultdict(list)
    for s in [
        *_latest_rows_before(session, SnapshotRow, SnapshotRow.account_id, start),
        *snaps,
        *_earliest_rows_after(session, SnapshotRow, SnapshotRow.account_id, end),
    ]:
        per_account[s.account_id].append(s)
    for lst in per_account.values():
        lst.sort(key=lambda s: s.snapshot_date)
    # The dates alone, for bisecting: scanning the rows for every day of every
    # account is quadratic in the history (and every chart asks for this).
    account_dates = {aid: [s.snapshot_date for s in lst] for aid, lst in per_account.items()}

    # Detect in-flight rollovers: a WITHDRAWAL in account A followed by
    # a CONTRIBUTION/TRANSFER in another account B within 14 days whose
    # magnitudes are within ±50% of each other. During the transit window
    # [withdrawal_date, contribution_date - 1], the money is temporarily
    # off-the-books — the chart otherwise shows a sharp dip that snaps
    # back when the destination account receives. Hold the source
    # account's pre-withdrawal value through the transit days so the
    # aggregate line stays continuous.
    rollover_holds, rollover_destinations = _detect_rollover_holds(session)

    # SimpleFIN per-account snapshots (signed). Aggregate by date to add
    # to net worth — bank balances boost cash, credit-card balances drag
    # net worth down (the row's `balance` is already negative).
    sf_snaps_q = select(SimpleFINSnapshotRow)
    if start:
        sf_snaps_q = sf_snaps_q.where(SimpleFINSnapshotRow.snapshot_date >= start)
    if end:
        sf_snaps_q = sf_snaps_q.where(SimpleFINSnapshotRow.snapshot_date <= end)
    sf_snaps = session.exec(sf_snaps_q.order_by(SimpleFINSnapshotRow.snapshot_date)).all()
    sf_per_account: dict[int, list[SimpleFINSnapshotRow]] = defaultdict(list)
    sf_seeds = _latest_rows_before(
        session, SimpleFINSnapshotRow, SimpleFINSnapshotRow.simplefin_account_id, start,
    )
    for s in [*sf_seeds, *sf_snaps]:
        sf_per_account[s.simplefin_account_id].append(s)
    # Account archived flags can change after a snapshot — read live.
    sf_accounts = {
        a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()
    }
    # A re-linked account's copies are one series: the kept (live) copy from
    # its own first transaction on — whatever its archived flag — and before
    # that the copy it superseded, which holds the older history.
    from ..engine import cashclass as cc
    from ..engine.simplefin_sync import _local_date, load_merged_duplicate_groups
    sf_groups = load_merged_duplicate_groups(session, list(sf_accounts.values()))
    sf_older = {g["suggested_keep"]: g["suggested_archive"] for g in sf_groups}
    sf_counted = cc.balance_account_ids(sf_accounts.values(), sf_groups)
    sf_cutover: dict[int, date] = {}
    if sf_older:
        for aid, first in session.exec(
            select(SimpleFINTransactionRow.account_id,
                   func.min(SimpleFINTransactionRow.posted))
            .where(SimpleFINTransactionRow.account_id.in_(list(sf_older)))  # type: ignore[union-attr]
            .group_by(SimpleFINTransactionRow.account_id)
        ).all():
            if first is not None:
                sf_cutover[aid] = _local_date(first)

    sf_dates = {aid: [s.snapshot_date for s in lst] for aid, lst in sf_per_account.items()}

    def _sf_latest(aid: int, d: date) -> Optional[SimpleFINSnapshotRow]:
        at = bisect_right(sf_dates.get(aid, ()), d)
        return sf_per_account[aid][at - 1] if at else None
    # Brokerage account tax treatment, read live (not off the snapshot) so a
    # later reclassification re-splits history instead of leaving old points
    # in the wrong band.
    retirement_account_ids = {
        a.id
        for a in session.exec(select(AccountRow)).all()
        if (a.type or "") in RETIREMENT_ACCOUNT_TYPES
    }

    # In-window rows only — the pre-`start` seeds never emit points.
    all_dates = sorted(
        {s.snapshot_date for s in snaps} | {s.snapshot_date for s in sf_snaps}
    )
    out: list[NetWorthPoint] = []
    for d in all_dates:
        total = cash = equity = bond = other = 0.0
        retirement = taxable = 0.0
        for aid, lst in per_account.items():
            # Source-account hold during a rollover transit. Offset the
            # source's displayed value by the sum of deposit legs that
            # have already landed by day d. Destinations contribute via
            # their own snapshots (which, assuming backfill is correct,
            # reflect the landed amount).
            hold = rollover_holds.get(aid)
            if hold and hold["start"] <= d < hold["end"]:
                landed = sum(
                    abs(a.amount or 0) for a in hold["picked"]
                    if a.trade_date <= d
                )
                held_total = max(0.0, hold["pre_total"] - landed)
                total += held_total
                cash += held_total
                if aid in retirement_account_ids:
                    retirement += held_total
                else:
                    taxable += held_total
                continue

            at = bisect_right(account_dates[aid], d)
            latest: Optional[SnapshotRow] = lst[at - 1] if at else None
            # Back-fill (flat) for accounts whose first snapshot is
            # after d. Skip rollover destinations — they didn't exist
            # before the rollover.
            if latest is None and lst and aid not in rollover_destinations:
                latest = lst[0]
            if latest is None:
                continue
            total += latest.total
            cash += latest.cash
            equity += latest.equity
            bond += latest.bond
            other += latest.other
            if aid in retirement_account_ids:
                retirement += latest.total
            else:
                taxable += latest.total
        # SimpleFIN component for this date. Walk per-account, take the
        # latest snapshot ON OR BEFORE d. No back-fill before each
        # account's first snapshot — pre-connection dates legitimately
        # had zero from this source.
        sf_assets = sf_liabs = 0.0
        for sf_aid in sorted(sf_counted):
            account = sf_accounts[sf_aid]
            latest_sf = _sf_latest(sf_aid, d)
            cut = sf_cutover.get(sf_aid)
            if sf_aid in sf_older and (latest_sf is None or (cut and d < cut)):
                for old in sf_older[sf_aid]:
                    older = _sf_latest(old, d)
                    if older is not None:
                        latest_sf = older
                        break
            if latest_sf is None:
                continue
            # Use the live `kind` on the account (not `latest_sf.kind`) so
            # an after-the-fact reclassification updates history too.
            if account.kind == "credit_card":
                sf_liabs += latest_sf.balance  # negative
            else:
                sf_assets += latest_sf.balance

        out.append(NetWorthPoint(
            date=d,
            total=round(total + sf_assets + sf_liabs, 2),
            cash=round(cash + sf_assets, 2),
            equity=round(equity, 2),
            bond=round(bond, 2),
            # `other` doesn't include sf_liabs — adding a negative would
            # let the allocation pie/stacked-area show a negative slice
            # on dates where card debt exceeds misc holdings. The
            # liability shows up via `simplefin_liabilities` instead.
            other=round(other, 2),
            simplefin_assets=round(sf_assets, 2),
            simplefin_liabilities=round(sf_liabs, 2),
            brokerage_retirement=round(retirement, 2),
            brokerage_taxable=round(taxable, 2),
        ))
    return out


def _latest_rows_before(session: Session, model, key_col, start: Optional[date]) -> list:
    """Each account's latest `model` snapshot dated strictly before
    `start` (none when `start` is unset) — the seed a windowed
    forward-fill carries into the window's first days."""
    if start is None:
        return []
    return _edge_rows(session, model, key_col, model.snapshot_date < start, func.max)


def _earliest_rows_after(session: Session, model, key_col, end: Optional[date]) -> list:
    """Each account's earliest `model` snapshot dated strictly after
    `end` (none when `end` is unset)."""
    if end is None:
        return []
    return _edge_rows(session, model, key_col, model.snapshot_date > end, func.min)


def _edge_rows(session: Session, model, key_col, cond, agg) -> list:
    edge = (
        select(key_col.label("k"), agg(model.snapshot_date).label("d"))
        .where(cond)
        .group_by(key_col)
        .subquery()
    )
    return list(session.exec(
        select(model).join(
            edge, (key_col == edge.c.k) & (model.snapshot_date == edge.c.d),
        )
    ).all())


def _pair_rollovers(acts: list[ActivityRow]) -> list[tuple[ActivityRow, list[ActivityRow]]]:
    """Match each sizable WITHDRAWAL to the CONTRIBUTION(s) in other
    accounts that sum to the same magnitude within ±14 days.

    Returns a list of (withdrawal, [deposit_legs]) pairs. Shared by the
    /api/networth transit smoother, the /api/cashflow aggregator and
    /api/growth's gross legs — all want to exclude rollover activity
    from user-facing totals.
    """
    withdrawals = [
        a for a in acts
        if (a.type or "").upper() in ("WITHDRAWAL", "TRANSFER_OUT", "TRANSFER")
        and (a.amount or 0) < -10000
    ]
    deposits = [
        a for a in acts
        if (a.type or "").upper() in ("CONTRIBUTION", "DEPOSIT", "TRANSFER_IN", "TRANSFER")
        and (a.amount or 0) > 10000
    ]
    # Sort withdrawals deterministically so greedy pairing is stable
    # across calls (test order, request retries, etc.).
    withdrawals.sort(key=lambda a: (a.trade_date, -abs(a.amount or 0), a.id))
    pairs: list[tuple[ActivityRow, list[ActivityRow]]] = []
    used_deposits: set[int] = set()
    for w in withdrawals:
        w_amt = abs(w.amount or 0)
        candidates = []
        for d_act in deposits:
            if id(d_act) in used_deposits:
                continue
            if d_act.account_id == w.account_id:
                continue
            days = (d_act.trade_date - w.trade_date).days
            if abs(days) > 14:
                continue
            candidates.append(d_act)
        candidates.sort(key=lambda a: (
            abs((a.trade_date - w.trade_date).days),
            -abs(a.amount or 0),
        ))
        picked: list[ActivityRow] = []
        total_picked = 0.0
        for c in candidates:
            c_amt = abs(c.amount or 0)
            if total_picked >= 0.9 * w_amt:
                break
            # Use `>=` (not `>`) so a single deposit ≥ 2× the withdrawal
            # is rejected outright instead of being claimed as a "rollover
            # leg" — that would falsely exclude a legitimate large
            # contribution that happens to be near a smaller withdrawal.
            if total_picked + c_amt >= 2.0 * w_amt:
                break
            picked.append(c)
            total_picked += c_amt
        if not picked or not (0.5 * w_amt <= total_picked <= 2.0 * w_amt):
            continue
        for p in picked:
            used_deposits.add(id(p))
        pairs.append((w, picked))
    return pairs


def _detect_rollover_holds(
    session: Session,
) -> tuple[dict[int, dict], set[int]]:
    """Find accounts with an in-flight rollover.

    Returns:
      - holds: {source_account_id: {"start": w_date, "end": c_date, "snapshot": pre-withdrawal snapshot}}
      - destinations: set of destination account ids (skip back-fill on these)
    """
    acts = session.exec(
        select(ActivityRow).where(
            ActivityRow.amount.is_not(None),  # type: ignore[attr-defined]
        )
    ).all()
    pairs = _pair_rollovers(acts)
    holds: dict[int, dict] = {}
    destinations: set[int] = set()
    for w, picked in pairs:
        for p in picked:
            destinations.add(p.account_id)
        # Find source account's latest snapshot strictly before the
        # withdrawal — that's the pre-rollover value to hold through the
        # transit window (which ends at the LAST matched deposit). Its own
        # query, not the caller's windowed rows: a window starting
        # mid-transit must still hold the real pre-withdrawal value.
        pre_snap = session.exec(
            select(SnapshotRow)
            .where(
                SnapshotRow.account_id == w.account_id,
                SnapshotRow.snapshot_date < w.trade_date,
            )
            .order_by(SnapshotRow.snapshot_date.desc())
            .limit(1)
        ).first()
        if pre_snap is None:
            continue
        # Transit window is [withdrawal_date, last_deposit_date). On the
        # last deposit day, the hold ends so the source uses its real
        # post-withdrawal snapshot (handles the "rollover didn't cover
        # the full withdrawal" case — e.g. fees or a genuine $X loss).
        transit_end = max(p.trade_date for p in picked)
        holds[w.account_id] = {
            "start": w.trade_date,
            "end": transit_end,
            "pre_total": pre_snap.total,
            "picked": list(picked),
        }
    return holds, destinations


# ------------------------------------------------------------------
# Activities
# ------------------------------------------------------------------
@router.get("/activities", response_model=list[ActivityOut])
def list_activities(
    start: Optional[date] = None,
    end: Optional[date] = None,
    account_id: Optional[int] = None,
    category: Optional[str] = None,
    limit: int = Query(default=500, le=5000),
    session: Session = Depends(get_session),
):
    # Category filter is applied Python-side (it's a derived value, not a
    # column), so we can't simply SQL-LIMIT to `limit` — we'd miss category
    # matches older than the newest `limit` rows. But unbounded SELECT pulls
    # the whole activities table into memory, which doesn't scale past ~10k
    # rows. Compromise: hard-cap at 10k rows scanned per request. For a
    # filtered category the user may see fewer than `limit` matches returned
    # from within that scan window, but that's still better than the OOM risk.
    SCAN_CAP = 10000
    q = select(ActivityRow)
    if start:
        q = q.where(ActivityRow.trade_date >= start)
    if end:
        q = q.where(ActivityRow.trade_date <= end)
    if account_id:
        q = q.where(ActivityRow.account_id == account_id)
    q = q.order_by(ActivityRow.trade_date.desc()).limit(SCAN_CAP)
    acts = session.exec(q).all()

    accts = {a.id: a.name for a in session.exec(select(AccountRow)).all()}
    out = []
    for a in acts:
        cat = classify_activity(a.type, a.amount)
        if category and cat != category:
            continue
        out.append(ActivityOut(
            id=a.id,
            account_id=a.account_id,
            account_name=accts.get(a.account_id, "?"),
            trade_date=a.trade_date,
            type=a.type,
            category=cat,
            symbol=a.symbol,
            description=a.description,
            units=a.units,
            price=a.price,
            amount=a.amount,
            transfer_pair_id=a.transfer_pair_id,
        ))
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------
# Manual pairing / exclusion — user-declared washes
# ------------------------------------------------------------------
@contextmanager
def _pairing_lock():
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(409, "A sync is running; try again in a minute.")
        yield


@router.post("/activities/pair", response_model=ActivityPairResponse)
def pair_activities_manual(
    req: ActivityPairRequest, request: Request, key: WriteKey = None,
    session: Session = Depends(get_session),
):
    """Cancel out two opposite-sign activities as a user-declared wash.

    Typical case: money moved OUT of the brokerage and back IN days
    later — two real transactions that aren't spending or saving. Both
    rows get a shared MANUAL- pair id, which every spending aggregation
    already excludes. The nightly auto-pairers only touch unpaired rows,
    so manual pairs persist.
    """
    ids = list(dict.fromkeys(req.activity_ids))
    if len(ids) != 2:
        raise HTTPException(400, "Exactly two distinct activity ids required")

    def write() -> ActivityPairResponse:
        rows = []
        for i in ids:
            row = session.get(ActivityRow, i)
            if row is None:
                raise HTTPException(404, f"Activity {i} not found")
            rows.append(row)
        already = [r.id for r in rows if r.transfer_pair_id]
        if already:
            raise HTTPException(
                409, f"Activity {already[0]} is already paired/excluded",
            )
        amts = [r.amount for r in rows]
        if any(a is None for a in amts) or (amts[0] or 0) * (amts[1] or 0) >= 0:
            raise HTTPException(
                400, "A wash pair needs one inflow and one outflow (opposite signs)",
            )
        pair_id = f"MANUAL-{uuid4().hex[:12]}"
        for r in rows:
            r.transfer_pair_id = pair_id
            session.add(r)
        session.flush()
        return ActivityPairResponse(pair_id=pair_id, activity_ids=ids)

    # The nightly pair_all SELECTs unpaired rows and commits unconditional
    # updates — hold the sync lock so a manual pair can't interleave with
    # it and leave dangling half-pairs.
    # Asked again after a lost answer: no need to wait for a sync to end.
    if (before := replayed(session, request, key)) is not None:
        return before
    with _pairing_lock():
        return write_once(session, request, key, write)


@router.post("/activities/{activity_id}/exclude", response_model=ActivityPairResponse)
def exclude_activity(
    activity_id: int, request: Request, key: WriteKey = None,
    session: Session = Depends(get_session),
):
    """Exclude a single activity from spending analytics (IGNORE- tag)."""
    def write() -> ActivityPairResponse:
        row = session.get(ActivityRow, activity_id)
        if row is None:
            raise HTTPException(404, f"Activity {activity_id} not found")
        if row.transfer_pair_id:
            raise HTTPException(409, "Activity is already paired/excluded")
        pair_id = f"IGNORE-{uuid4().hex[:12]}"
        row.transfer_pair_id = pair_id
        session.add(row)
        session.flush()
        return ActivityPairResponse(pair_id=pair_id, activity_ids=[activity_id])

    # Asked again after a lost answer: no need to wait for a sync to end.
    if (before := replayed(session, request, key)) is not None:
        return before
    with _pairing_lock():
        return write_once(session, request, key, write)


def _undo_pair(session: Session, act_rows: list, sf_rows: list, pair_id: str) -> None:
    """Clear `pair_id` from every leg, in both stores, and commit once.

    A cross-source TXFR- id sits on one brokerage and one SimpleFIN row;
    clearing only the side the caller asked about left the other leg
    half-paired with no way to clear it. Undoing an engine-made pair also
    records the combination in `pair_rejections`, or the next sync's
    pairers would find the same legs again and re-create the pair. Only
    the combination is rejected: each leg can still pair with its right
    counterpart. MANUAL-/IGNORE- were the user's own call, so undoing them
    just restores the rows.
    """
    from ..engine.pairing import pair_leg, reject_pair

    if not pair_id.startswith(("MANUAL-", "IGNORE-")):
        reject_pair(session, [pair_leg(r) for r in [*act_rows, *sf_rows]], pair_id)
    for r in [*act_rows, *sf_rows]:
        r.transfer_pair_id = None
        session.add(r)
    session.commit()


@router.delete("/activities/pair/{pair_id}", status_code=204)
def unpair_activities_manual(pair_id: str, session: Session = Depends(get_session)):
    """Undo any brokerage pair: MANUAL-/IGNORE- or an auto-detected WASH-,
    INTXFR- or TXFR- pair. An auto pair's legs won't be auto-paired with
    each other again (see `_undo_pair`); a TXFR- id's SimpleFIN leg is
    cleared too."""
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(409, "A sync is running; try again in a minute.")
        rows = session.exec(
            select(ActivityRow).where(ActivityRow.transfer_pair_id == pair_id)
        ).all()
        if not rows:
            raise HTTPException(404, "No activities carry that pair id")
        sf_rows = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.transfer_pair_id == pair_id
            )
        ).all()
        _undo_pair(session, list(rows), list(sf_rows), pair_id)


# ------------------------------------------------------------------
# Growth decomposition
# ------------------------------------------------------------------
MAX_GROWTH_YEARS = 50


def _netting_pair_leg_ids(acts, start: date, end: date,
                          account_id: Optional[int] = None) -> set[int]:
    """Ids of paired legs that net to zero inside the query scope, by the
    very rule `/growth` applies (`drop_wash_pairs`), so the gross in/out
    figures agree on both pages: MANUAL- and INTXFR- pairs drop only with
    both legs in scope. Scope is the window *and* the account filter: a
    leg whose partner is outside the window or in another account really
    moved money in or out of that scope, so it stays.
    """
    in_scope = [a for a in acts
                if start <= a.trade_date <= end
                and (account_id is None or a.account_id == account_id)]
    kept = {a.id for a in drop_wash_pairs(in_scope)}
    return {a.id for a in in_scope if a.id not in kept}


@router.get("/cashflow", response_model=CashflowResponse)
def cashflow(
    start: date,
    end: date,
    account_id: Optional[int] = None,
    session: Session = Depends(get_session),
):
    """Cash in vs cash out over the date range, rollover-excluded.

    "Are you saving more than you're spending?" Excludes capital gains
    (those never hit the activity table — they're pure mark-to-market)
    and auto-filters paired rollovers so a 401(k) → new-plan rollover
    doesn't show as contribution on one leg and withdrawal on another.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")

    # Pull ALL activities (not date-filtered) so the rollover matcher
    # can see W/T pairs that straddle the window boundary. Then filter
    # to the requested window when summing.
    all_acts = session.exec(select(ActivityRow)).all()
    pairs = _pair_rollovers(all_acts)
    rollover_ids: set[int] = set()
    for w, picked in pairs:
        rollover_ids.add(w.id)
        for p in picked:
            rollover_ids.add(p.id)
    netting_ids = _netting_pair_leg_ids(all_acts, start, end, account_id)

    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}

    # Aggregators
    totals = {"contributions_in": 0.0, "withdrawals_out": 0.0,
              "dividends": 0.0, "fees": 0.0}
    per_account: dict[int, dict[str, float]] = defaultdict(
        lambda: {"contributions_in": 0.0, "withdrawals_out": 0.0,
                 "dividends": 0.0, "fees": 0.0}
    )

    for a in all_acts:
        if a.trade_date < start or a.trade_date > end:
            continue
        if a.id in rollover_ids or a.id in netting_ids:
            continue
        if account_id is not None and a.account_id != account_id:
            continue
        amt = a.amount or 0.0
        cat = classify_activity(a.type, amt)
        key = None
        if cat == "contribution":
            key = "contributions_in"
        elif cat == "withdrawal":
            key = "withdrawals_out"
        elif cat == "dividend":
            key = "dividends"
        elif cat == "fee":
            key = "fees"
        if key is None:
            continue
        mag = category_amount(cat, amt)
        totals[key] += mag
        per_account[a.account_id][key] += mag

    by_account_out: list[AccountCashflowOut] = []
    for aid, agg in per_account.items():
        net_saved = agg["contributions_in"] - agg["withdrawals_out"]
        net_cashflow = net_saved + agg["dividends"] - agg["fees"]
        by_account_out.append(AccountCashflowOut(
            account_id=aid,
            account_name=accounts[aid].name if aid in accounts else f"Account {aid}",
            contributions_in=round(agg["contributions_in"], 2),
            withdrawals_out=round(agg["withdrawals_out"], 2),
            dividends=round(agg["dividends"], 2),
            fees=round(agg["fees"], 2),
            net_saved=round(net_saved, 2),
            net_cashflow=round(net_cashflow, 2),
        ))
    by_account_out.sort(key=lambda x: -x.net_saved)

    net_saved = totals["contributions_in"] - totals["withdrawals_out"]
    net_cashflow = net_saved + totals["dividends"] - totals["fees"]
    return CashflowResponse(
        start_date=start,
        end_date=end,
        contributions_in=round(totals["contributions_in"], 2),
        withdrawals_out=round(totals["withdrawals_out"], 2),
        dividends=round(totals["dividends"], 2),
        fees=round(totals["fees"], 2),
        net_saved=round(net_saved, 2),
        net_cashflow=round(net_cashflow, 2),
        rollover_pairs=len(pairs),
        by_account=by_account_out,
    )


@router.get("/cashflow/timeseries", response_model=CashflowTimeseriesResponse)
def cashflow_timeseries(
    start: date,
    end: date,
    granularity: str = "month",
    account_id: Optional[int] = None,
    session: Session = Depends(get_session),
):
    """Per-period (month or week) cashflow buckets, rollover-excluded.

    Powers the monthly bar chart on /cashflow. Empty buckets are
    zero-filled so the chart x-axis has every period in range.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")
    if granularity not in ("month", "week"):
        raise HTTPException(400, "granularity must be 'month' or 'week'")
    # The bucket walk steps one period past `end`; past date.max that's a 500.
    if end.year >= date.max.year:
        raise HTTPException(400, "end is out of range")

    # Pull ALL activities so the rollover matcher can pair across the
    # window boundary (a withdrawal on Feb 28 and a contribution on
    # Mar 5 must both be excluded if either is in-range).
    all_acts = session.exec(select(ActivityRow)).all()
    pairs = _pair_rollovers(all_acts)
    rollover_ids: set[int] = set()
    for w, picked in pairs:
        rollover_ids.add(w.id)
        for p in picked:
            rollover_ids.add(p.id)
    netting_ids = _netting_pair_leg_ids(all_acts, start, end, account_id)

    def bucket_start(d: date) -> date:
        if granularity == "month":
            return date(d.year, d.month, 1)
        # ISO week: Monday-anchored
        return d - timedelta(days=d.weekday())

    def next_bucket(d: date) -> date:
        if granularity == "month":
            year = d.year + (1 if d.month == 12 else 0)
            month = 1 if d.month == 12 else d.month + 1
            return date(year, month, 1)
        return d + timedelta(days=7)

    # Pre-seed every bucket in range so empty months are zero-filled.
    buckets: dict[date, dict[str, float]] = {}
    cursor = bucket_start(start)
    end_bucket = bucket_start(end)
    while cursor <= end_bucket:
        buckets[cursor] = {
            "contributions_in": 0.0, "withdrawals_out": 0.0,
            "dividends": 0.0, "fees": 0.0,
        }
        cursor = next_bucket(cursor)

    for a in all_acts:
        if a.trade_date < start or a.trade_date > end:
            continue
        if a.id in rollover_ids or a.id in netting_ids:
            continue
        if account_id is not None and a.account_id != account_id:
            continue
        amt = a.amount or 0.0
        cat = classify_activity(a.type, amt)
        b = bucket_start(a.trade_date)
        if b not in buckets:
            # Should be unreachable given pre-seed, but guard against
            # edge cases (DST shifts, etc.).
            continue
        mag = category_amount(cat, amt)
        if cat == "contribution":
            buckets[b]["contributions_in"] += mag
        elif cat == "withdrawal":
            buckets[b]["withdrawals_out"] += mag
        elif cat == "dividend":
            buckets[b]["dividends"] += mag
        elif cat == "fee":
            buckets[b]["fees"] += mag

    periods = []
    for b in sorted(buckets.keys()):
        agg = buckets[b]
        net = agg["contributions_in"] - agg["withdrawals_out"]
        periods.append(CashflowPeriodOut(
            period_start=b,
            contributions_in=round(agg["contributions_in"], 2),
            withdrawals_out=round(agg["withdrawals_out"], 2),
            dividends=round(agg["dividends"], 2),
            fees=round(agg["fees"], 2),
            net_saved=round(net, 2),
        ))
    return CashflowTimeseriesResponse(
        start_date=start,
        end_date=end,
        granularity=granularity,
        rollover_pairs=len(pairs),
        periods=periods,
    )


@router.get("/cashflow/top", response_model=list[ActivityOut])
def cashflow_top(
    start: date,
    end: date,
    direction: str = "in",
    limit: int = Query(default=10, ge=1, le=50),
    account_id: Optional[int] = None,
    session: Session = Depends(get_session),
):
    """Top N largest non-rollover activities for the period.

    `direction='in'` returns largest contributions/dividends; 'out'
    returns largest withdrawals/fees. Reuses the rollover pairing so a
    big rollover doesn't dominate the list.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")
    if direction not in ("in", "out"):
        raise HTTPException(400, "direction must be 'in' or 'out'")

    all_acts = session.exec(select(ActivityRow)).all()
    pairs = _pair_rollovers(all_acts)
    rollover_ids: set[int] = set()
    for w, picked in pairs:
        rollover_ids.add(w.id)
        for p in picked:
            rollover_ids.add(p.id)
    netting_ids = _netting_pair_leg_ids(all_acts, start, end, account_id)

    in_cats = {"contribution", "dividend"}
    out_cats = {"withdrawal", "fee"}
    target = in_cats if direction == "in" else out_cats

    candidates = []
    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}
    for a in all_acts:
        if a.trade_date < start or a.trade_date > end:
            continue
        if a.id in rollover_ids or a.id in netting_ids:
            continue
        if account_id is not None and a.account_id != account_id:
            continue
        if a.amount is None:
            continue
        cat = classify_activity(a.type, a.amount)
        if cat not in target:
            continue
        candidates.append(a)
    candidates.sort(key=lambda a: -abs(a.amount or 0))
    top = candidates[:limit]

    out: list[ActivityOut] = []
    for a in top:
        cat = classify_activity(a.type, a.amount or 0)
        out.append(ActivityOut(
            id=a.id,
            account_id=a.account_id,
            account_name=accounts[a.account_id].name if a.account_id in accounts else f"Account {a.account_id}",
            trade_date=a.trade_date,
            type=a.type,
            category=cat,
            symbol=a.symbol,
            description=a.description,
            units=a.units,
            price=a.price,
            amount=a.amount,
            transfer_pair_id=a.transfer_pair_id,
        ))
    return out


# ------------------------------------------------------------------
# Real spending — consolidated across SnapTrade + SimpleFIN, dedup'd
# ------------------------------------------------------------------
# Spending-description patterns live in `engine/cashclass.py` — the single
# copy.


class _ClassifiedRow:
    """One money movement, classified. Carries both the raw signed amount
    and the `net_amount` that actually counts toward net (0 for transfers,
    portfolio churn and unclassified rows)."""

    __slots__ = ("local_date", "source", "row_id", "account_id", "account_name",
                 "flow", "net_amount", "bucket", "amount", "description",
                 "type_or_category", "reason", "pair_id", "key_suffix")

    def __init__(self, *, local_date, source, row_id, account_id, account_name,
                 flow, net_amount, bucket, amount, description,
                 type_or_category, reason, pair_id, key_suffix=""):
        self.local_date = local_date
        self.source = source
        self.row_id = row_id
        self.account_id = account_id
        self.account_name = account_name
        self.flow = flow
        self.net_amount = net_amount
        self.bucket = bucket
        self.amount = amount
        self.description = description
        self.type_or_category = type_or_category
        self.reason = reason
        self.pair_id = pair_id
        # Set on a row derived from another (`:prefeed`), so the two keep
        # distinct keys.
        self.key_suffix = key_suffix


def _prefeed_card_excess(session: Session, sf_accounts: dict, floors: dict,
                         superseded: dict, merged_ids: set, dup_groups: list,
                         start: date, end: date, *, act_flow, sf_flow,
                         note_card_pairs) -> dict[int, float]:
    """`{card payment credit id: pre-feed spending}` for the card payment
    credits in `[start, end]` (`cashclass.prefeed_card_payments`).

    A merged duplicate group is one card from the group's first row, whichever
    copy holds it. A payment whose paying leg already counts toward net —
    an untracked card payment (paid before the card's window opens), a
    generic EFT or bank debit the pairer can't tie to the card, a user
    rule — books nothing more: that leg is the spending. An unpaired leg is
    any same-amount outflow in the pairer's span, so a coincidental one
    only books less.

    Whether a leg counts is the ledger's own answer: `act_flow(activity)` and
    `sf_flow(row, local date, duplicate copies)` are `_classify_window`'s
    row classifiers (rollover legs, duplicate copies, card pairs, tracking,
    rules and archived flags included), and `note_card_pairs(pair ids)`
    registers a paid leg's pair with them, as the ledger does for an
    in-window one. The guard never re-classifies on its own terms, so it
    cannot drop a payment whose leg the ledger shows as not counting.
    """
    from ..engine import cashclass as cc
    from ..engine.simplefin_sync import _local_date

    card_copies: dict[int, list[int]] = {}
    for aid, a in sf_accounts.items():
        if a.kind != "credit_card" or aid in superseded:
            continue
        if a.archived and aid not in merged_ids:
            continue
        card_copies[aid] = [aid] + [o for o, k in superseded.items() if k == aid]

    out: dict[int, float] = {}
    span = timedelta(days=cc.OWN_TRANSFER_MATCH_DAYS)
    for kept, copies in card_copies.items():
        floor = floors.get(kept)
        if floor is None:
            continue
        if floor > end or floor + timedelta(days=cc.PREFEED_PAYMENT_DAYS) < start:
            continue  # no first-cycle payment can fall in the window
        # Whole UTC days, so the duplicate rule sees every twin of a row.
        rows = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.account_id.in_(copies),  # type: ignore[attr-defined]
                SimpleFINTransactionRow.posted >= datetime.combine(
                    floor - timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc),
                SimpleFINTransactionRow.posted < datetime.combine(
                    floor + timedelta(days=cc.PREFEED_PAYMENT_DAYS + 2),
                    datetime.min.time(), tzinfo=timezone.utc),
            )
        ).all()
        dups = cc.duplicate_copy_rows(dup_groups, rows)
        by_id = {t.id: t for t in rows}
        found = cc.prefeed_card_payments(
            [(t.id, _local_date(t.posted), t.amount, cc.is_card_payment_credit(t))
             for t in rows
             if not t.pending and not (t.id in dups and not t.transfer_pair_id)],
            floor)
        for rid, excess in found.items():
            pay = by_id[rid]
            on = _local_date(pay.posted)
            if on is None or not (start <= on <= end):
                continue
            pid = pay.transfer_pair_id
            if pid:
                note_card_pairs({pid})
                acts = session.exec(select(ActivityRow).where(
                    ActivityRow.transfer_pair_id == pid, ActivityRow.amount < 0)).all()
                legs = session.exec(select(SimpleFINTransactionRow).where(
                    SimpleFINTransactionRow.transfer_pair_id == pid,
                    SimpleFINTransactionRow.amount < 0)).all()
                leg_dups: dict[int, int] = {}  # a paired row is never a duplicate
            else:
                # An unpaired leg is the same amount to the cent, within the
                # pairer's span.
                acts = session.exec(select(ActivityRow).where(
                    ActivityRow.transfer_pair_id.is_(None),  # type: ignore[union-attr]
                    ActivityRow.trade_date >= on - span,
                    ActivityRow.trade_date <= on + span,
                )).all()
                # Whole UTC days and paired rows too, so the duplicate rule
                # sees every twin — a paired twin is the counted one, which
                # makes its unpaired twins `duplicate_of:` — and only then
                # the unpaired rows are candidates.
                day_rows = session.exec(select(SimpleFINTransactionRow).where(
                    SimpleFINTransactionRow.amount < 0,
                    SimpleFINTransactionRow.posted >= datetime.combine(
                        on - span - timedelta(days=1), datetime.min.time(),
                        tzinfo=timezone.utc),
                    SimpleFINTransactionRow.posted < datetime.combine(
                        on + span + timedelta(days=2), datetime.min.time(),
                        tzinfo=timezone.utc),
                )).all()
                leg_dups = cc.duplicate_copy_rows(dup_groups, day_rows)
                legs = [t for t in day_rows if not t.transfer_pair_id]
            cents = round(pay.amount * 100)
            counted = False
            for a in acts:
                if not pid and round(-(a.amount or 0.0) * 100) != cents:
                    continue
                counted |= act_flow(a).net_amount < 0
            for t in legs:
                td = _local_date(t.posted)
                if t.account_id in copies or td is None:
                    continue
                if not pid and (round(-(t.amount or 0.0) * 100) != cents
                                or abs((td - on).days) > cc.OWN_TRANSFER_MATCH_DAYS):
                    continue
                counted |= sf_flow(t, td, leg_dups).net_amount < 0
            if not counted:
                out[rid] = excess
    return out


def _classify_window(
    session: Session, start: date, end: date, *, flow_rules: Optional[list] = None,
) -> tuple[list[_ClassifiedRow], dict[str, float]]:
    """Classify every brokerage + SimpleFIN row in `[start, end]` through
    `cashclass`, the single source of truth.

    This is the one place the two stores meet at row level. Everything
    downstream (real-spending buckets, the monthly series, `/cashflow/net`)
    consumes this, so there is one definition of "spending".

    SimpleFIN `posted` is bucketed by **local** (Eastern) date, matching
    `today_local()` elsewhere: by UTC date an evening transaction would
    land on the next day.

    `flow_rules` (compiled) replaces the saved rules — the flow-rule preview
    uses it to classify the window as if a candidate rule were saved.
    """

    from ..engine import cashclass as cc
    from ..engine.simplefin_sync import _local_date, load_merged_duplicate_groups

    pad = timedelta(days=20)
    fid_acts_all = session.exec(
        select(ActivityRow).where(
            ActivityRow.trade_date >= start - pad,
            ActivityRow.trade_date <= end + pad,
        )
    ).all()

    # The rollover pool needs the padded window so a W/T pair straddling
    # the boundary still matches. But only pairs whose *withdrawal* lands
    # inside the requested range may be reported as excluded — otherwise a
    # month would claim "excluded rollovers" borrowed from its neighbours.
    rollover_pairs = _pair_rollovers(fid_acts_all)
    rollover_ids: set[int] = set()
    excluded_rollover = 0.0
    for w, picked in rollover_pairs:
        if w.id is not None:
            rollover_ids.add(w.id)
        if start <= w.trade_date <= end:
            excluded_rollover += abs(w.amount or 0)
        for p in picked:
            if p.id is not None:
                rollover_ids.add(p.id)

    sf_accounts = {a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()}
    # Per-card data floor: the earliest date we hold any transaction for that
    # account. A card connected today has no charges for earlier months, so
    # its older payments must NOT be excluded as transfers — that would
    # understate those months' spending with nothing to offset it.
    # Symmetrically, its last sign of life (newest transaction or bridge
    # balance date) caps it: a feed that went quiet holds no later charges.
    floors: dict[int, date] = {}
    latest: dict[int, date] = {}
    for aid, first, last in session.exec(
        select(SimpleFINTransactionRow.account_id,
               func.min(SimpleFINTransactionRow.posted),
               func.max(SimpleFINTransactionRow.posted))
        .group_by(SimpleFINTransactionRow.account_id)
    ).all():
        d = _local_date(first) if first is not None else None
        if d is not None:
            floors[aid] = d
        seen = [x for x in (_local_date(last),
                            _local_date(getattr(sf_accounts.get(aid), "balance_date", None)))
                if x is not None]
        if seen:
            latest[aid] = max(seen)
    # Duplicate copies of one real account (a re-link) count as one: every
    # copy's rows count, whatever its archived flag, except rows the kept
    # copy already holds. Its card tracking is the kept copy's, from the
    # earliest row any copy holds to the last sign of life of any copy.
    dup_groups = load_merged_duplicate_groups(session, list(sf_accounts.values()))
    superseded = cc.superseded_copies(dup_groups)
    merged_ids = set(superseded) | {g["suggested_keep"] for g in dup_groups}
    for old, kept in superseded.items():
        if old in floors:
            floors[kept] = min(floors[old], floors.get(kept, floors[old]))
        if old in latest:
            latest[kept] = max(latest[old], latest.get(kept, latest[old]))
    tracked = cc.tracked_card_tokens(
        [a for a in sf_accounts.values() if a.id not in superseded], floors,
        latest, counted_ids=merged_ids,
    )
    # User flow rules are consulted before any heuristic, so a description the
    # engine can't place (a payroll descriptor that varies per pay run) can be
    # taught once instead of being guessed at every month.
    if flow_rules is None:
        flow_rules = cc.compile_flow_rules(session.exec(select(FlowRuleRow)).all())

    acct_names = {a.id: a.name for a in session.exec(select(AccountRow)).all()}

    rows: list[_ClassifiedRow] = []
    excluded_internal = 0.0
    excluded_cross = 0.0
    excluded_wash = 0.0

    # A bill payment paired with a card's credit is checked against that
    # card's own tracking window, like an unpaired one against its issuer's:
    # map each such pair id to the card leg's issuer and (kept) account.
    card_ids = [aid for aid, a in sf_accounts.items() if a.kind == "credit_card"]
    card_pairs: dict[str, tuple[str, int]] = {}

    def _add_card_legs(debit_pids: set) -> None:
        if not (debit_pids and card_ids):
            return
        for leg in session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.transfer_pair_id.in_(debit_pids),  # type: ignore[union-attr]
                SimpleFINTransactionRow.account_id.in_(card_ids),  # type: ignore[attr-defined]
                SimpleFINTransactionRow.amount > 0,
            )
        ).all():
            tokens = cc.card_issuer_tokens(sf_accounts[leg.account_id])
            card_pairs[leg.transfer_pair_id] = (
                tokens[0] if tokens else "card",
                superseded.get(leg.account_id, leg.account_id))

    _add_card_legs({a.transfer_pair_id for a in fid_acts_all
                    if start <= a.trade_date <= end and (a.amount or 0.0) < 0
                    and (a.transfer_pair_id or "").startswith("TXFR-")})

    # Pad the UTC query by a day on each side, then filter on local date.
    start_dt = datetime.combine(start - timedelta(days=1), datetime.min.time(),
                                tzinfo=timezone.utc)
    end_dt = datetime.combine(end + timedelta(days=2), datetime.min.time(),
                              tzinfo=timezone.utc)

    # The two legs of a move from the brokerage to the user's own bank, when
    # only one of them says so: a wire's bank leg names only the sending
    # bank, and an EFT's brokerage leg names nothing. Each is matched to the
    # other. A match depends on rows up to twice the match span away (the
    # other leg's other candidates), so both pools reach that far.
    own_pad = timedelta(days=2 * cc.OWN_TRANSFER_MATCH_DAYS + 1)
    wires_out, efts_out = [], []
    for a in fid_acts_all:
        if (a.amount or 0.0) >= 0 or a.id in rollover_ids:
            continue
        f = cc.classify_brokerage(a, tracked, rules=flow_rules)
        if f.reason == "brokerage_to_own_bank":
            wires_out.append((a.id, a.trade_date, a.amount))
        elif f.reason == "brokerage_outflow" and f.bucket == "untagged_eft":
            efts_out.append((a.id, a.trade_date, a.amount))
    unknown_in, brokerage_in = [], []
    if wires_out or efts_out:
        bank_ids = [aid for aid, a in sf_accounts.items() if a.kind == "bank"
                    and (aid in merged_ids or not a.archived)]
        dep_pool = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.account_id.in_(bank_ids),  # type: ignore[attr-defined]
                SimpleFINTransactionRow.transfer_pair_id.is_(None),  # type: ignore[union-attr]
                SimpleFINTransactionRow.amount > 0,
                SimpleFINTransactionRow.posted >= start_dt - own_pad,
                SimpleFINTransactionRow.posted < end_dt + own_pad,
            )
        ).all() if bank_ids else []
        dep_dups = cc.duplicate_copy_rows(dup_groups, dep_pool)
        for t in dep_pool:
            td = _local_date(t.posted)
            if td is None or t.id in dep_dups:
                continue
            reason = cc.classify_simplefin(
                t, sf_accounts.get(t.account_id), tracked, on_date=td,
                rules=flow_rules,
                archived=False if t.account_id in merged_ids else None,
            ).reason
            # Only an inflow nothing else places can be the wire's other
            # leg: a same-size paycheck stays income and claims no wire.
            if reason == "bank_inflow_unknown":
                unknown_in.append((t.id, td, t.amount))
            elif reason == "brokerage_to_bank":
                brokerage_in.append((t.id, td, t.amount))
    own_deposits = cc.matched_own_bank_deposits(wires_out, unknown_in)
    own_efts = cc.matched_own_bank_efts(efts_out, brokerage_in)

    def _act_flow(a) -> "cc.Flow":
        """The ledger's flow for one brokerage row (shared with the
        pre-feed guard, so the two can never disagree)."""
        if a.id in rollover_ids:
            return cc.Flow(cc.FLOW_TRANSFER, 0.0, reason="rollover")
        if a.id in own_efts:
            return cc.Flow(cc.FLOW_TRANSFER, 0.0, reason="brokerage_to_own_bank")
        return cc.classify_brokerage(a, tracked, rules=flow_rules,
                                     card_pairs=card_pairs)

    for a in fid_acts_all:
        if not (start <= a.trade_date <= end):
            continue
        amt = a.amount or 0.0
        pid = a.transfer_pair_id
        if a.id in rollover_ids:
            # Keep the row so `counted + excluded == all` still holds and the
            # ledger can show it; a rollover leg nets zero like any transfer.
            rows.append(_ClassifiedRow(
                local_date=a.trade_date, source="brokerage", row_id=a.id,
                account_id=a.account_id,
                account_name=acct_names.get(a.account_id, "?"),
                flow=cc.FLOW_TRANSFER, net_amount=0.0, bucket=None,
                amount=amt, description=a.description or "",
                type_or_category=(a.type or ""), reason="rollover", pair_id=pid,
            ))
            continue
        if pid:
            mag = abs(amt)
            if pid.startswith("WASH-"):
                excluded_wash += mag / 2
            elif pid.startswith(("MANUAL-", "IGNORE-")):
                # User exclusions carry no equal-magnitude or same-window
                # guarantee (unlike WASH-), so count only what would
                # otherwise have counted as spending: an outflow of a type
                # that the spending path would have picked up.
                if amt < 0 and (a.type or "").upper() in (
                    "WITHDRAWAL", "TRANSFER", "TRANSFER_OUT",
                ):
                    excluded_wash += mag
            elif pid.startswith("INTXFR-"):
                excluded_internal += mag / 2
        flow = _act_flow(a)
        # Count the debit side only — the card-side credit is excluded too,
        # and adding both would report twice the payment as "excluded".
        if (flow.flow == cc.FLOW_TRANSFER and flow.bucket == "cc_payment"
                and amt < 0):
            excluded_cross += abs(amt)
        rows.append(_ClassifiedRow(
            local_date=a.trade_date, source="brokerage", row_id=a.id,
            account_id=a.account_id,
            account_name=acct_names.get(a.account_id, "?"),
            flow=flow.flow, net_amount=flow.net_amount, bucket=flow.bucket,
            amount=amt, description=a.description or "",
            type_or_category=(a.type or ""), reason=flow.reason, pair_id=pid,
        ))

    sf_rows = session.exec(
        select(SimpleFINTransactionRow).where(
            SimpleFINTransactionRow.posted >= start_dt,
            SimpleFINTransactionRow.posted < end_dt,
        )
    ).all()
    # Merchant-named card refunds are matched to the charge they reverse,
    # which can predate the window — so the matcher looks further back.
    refund_pool = session.exec(
        select(SimpleFINTransactionRow).where(
            SimpleFINTransactionRow.account_id.in_(card_ids),  # type: ignore[attr-defined]
            SimpleFINTransactionRow.posted
            >= start_dt - timedelta(days=cc.REFUND_MATCH_DAYS),
            SimpleFINTransactionRow.posted < end_dt,
        )
    ).all() if card_ids else []
    # A merged duplicate group is one card to the matcher, as to the ledger:
    # its copies count whatever their archived flag, a charge and the refund
    # reversing it may sit on different copies (history from before the
    # re-link on the old one), and only the rows the ledger counts take
    # part. Both queries span whole UTC days, and every row sharing a
    # duplicate signature has the same UTC date, so both dedupe alike.
    refund_accounts = {
        aid: (SimpleNamespace(kind=a.kind, archived=False)
              if aid in merged_ids else a)
        for aid, a in sf_accounts.items()
    }
    pool_dups = cc.duplicate_copy_rows(dup_groups, refund_pool)
    matched_refunds = cc.matched_card_refunds(
        [t for t in refund_pool if t.id not in pool_dups], refund_accounts,
        rules=flow_rules, merged_into=superseded)
    # Every row sharing a duplicate signature has the same UTC date, and the
    # padded query holds every whole UTC day an in-window row falls on.
    dup_rows = cc.duplicate_copy_rows(dup_groups, sf_rows)
    _add_card_legs({r.transfer_pair_id for r in sf_rows
                    if r.transfer_pair_id and (r.amount or 0.0) < 0})

    def _sf_flow(r, d: date, dups: dict) -> "cc.Flow":
        """The ledger's flow for one SimpleFIN row on local date `d`;
        `dups` is `duplicate_copy_rows` over a query holding every twin of
        `r`. Shared with the pre-feed guard."""
        if r.id in dups and not r.transfer_pair_id:
            return cc.Flow(cc.FLOW_TRANSFER, 0.0,
                           reason=f"duplicate_of:{dups[r.id]}")
        return cc.classify_simplefin(
            r, sf_accounts.get(r.account_id), tracked, on_date=d,
            rules=flow_rules, matched_refunds=matched_refunds,
            archived=False if r.account_id in merged_ids else None,
            card_pairs=card_pairs, own_deposits=own_deposits,
        )

    # A newly connected card's first-cycle payment also settles charges from
    # before its feed; the part no in-feed charge explains is spending —
    # unless its paying leg already counts, judged by the classifiers above.
    prefeed = _prefeed_card_excess(
        session, sf_accounts, floors, superseded, merged_ids, dup_groups,
        start, end, act_flow=_act_flow, sf_flow=_sf_flow,
        note_card_pairs=_add_card_legs)
    for r in sf_rows:
        d = _local_date(r.posted)
        if d is None or not (start <= d <= end):
            continue
        acct = sf_accounts.get(r.account_id)
        flow = _sf_flow(r, d, dup_rows)
        if (flow.flow == cc.FLOW_TRANSFER and flow.bucket == "cc_payment"
                and (r.amount or 0.0) < 0):
            excluded_cross += abs(r.amount or 0.0)
        rows.append(_ClassifiedRow(
            local_date=d, source="simplefin", row_id=r.id,
            account_id=r.account_id,
            account_name=(acct.name if acct else "?"),
            flow=flow.flow, net_amount=flow.net_amount, bucket=flow.bucket,
            amount=r.amount or 0.0, description=r.description or "",
            type_or_category=(r.category or ""), reason=flow.reason,
            pair_id=r.transfer_pair_id,
        ))
        excess = prefeed.get(r.id)
        if (excess and flow.flow == cc.FLOW_TRANSFER
                and flow.reason in ("paired", "card_payment_received")):
            # The payment row stays a transfer at its real amount; this row
            # carries the pre-feed part as a charge on that card, so gross
            # and `counted + excluded == all` read as for any charge.
            rows.append(_ClassifiedRow(
                local_date=d, source="simplefin", row_id=r.id,
                account_id=r.account_id,
                account_name=(acct.name if acct else "?"),
                flow=cc.FLOW_SPENDING, net_amount=-excess, bucket="card_spending",
                amount=-excess,
                description=("Pre-feed card spending — " + r.description
                             if r.description else "Pre-feed card spending"),
                type_or_category=(r.category or ""), reason="card_payment_prefeed",
                pair_id=None, key_suffix=":prefeed",
            ))

    exclusions = {
        "wash": excluded_wash,
        "internal": excluded_internal,
        "cross": excluded_cross,
        "rollover": excluded_rollover,
    }
    return rows, exclusions


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _month_range(start: date, end: date) -> list[date]:
    out: list[date] = []
    cursor = _month_start(start)
    last = _month_start(end)
    while cursor <= last:
        out.append(cursor)
        y = cursor.year + (1 if cursor.month == 12 else 0)
        m = 1 if cursor.month == 12 else cursor.month + 1
        cursor = date(y, m, 1)
    return out


def _real_spending_monthly_totals(
    session: Session, start: date, end: date,
) -> list[tuple[date, float]]:
    """Return [(month_start, real_spending_total), …] across `[start, end]`.

    Shares `_classify_window` with `/api/cashflow/real-spending`, so the
    monthly series and the bucket breakdown can't disagree. Used by
    `/api/burn-rate` so the runway math inherits identical semantics.
    """
    from ..engine import cashclass as cc

    months: dict[date, float] = {m: 0.0 for m in _month_range(start, end)}
    rows, _ = _classify_window(session, start, end)
    for r in rows:
        if r.flow != cc.FLOW_SPENDING:
            continue
        b = _month_start(r.local_date)
        if b in months:
            # Spending net_amounts are negative; report magnitude. Refunds
            # are positive spending rows and correctly reduce the total.
            months[b] += -r.net_amount
    # Floor at zero: a month whose refunds exceeded its charges isn't
    # "negative spending", and `/api/burn-rate` averages this series to size
    # the runway — a negative entry would understate burn and inflate runway.
    return [(m, round(max(0.0, months[m]), 2)) for m in sorted(months.keys())]


def _aggregate_real_spending(
    session: Session, start: date, end: date,
) -> tuple[dict[str, dict], dict[str, float]]:
    """Returns (bucket_totals, exclusions) for the real-spending math.

    bucket_totals: `{key: {"amount": float, "count": int}}` keyed by
    one of the keys in `_BUCKET_ORDER` below.

    exclusions: `{"wash": float, "internal": float, "cross": float,
    "rollover": float}` for the transparency UI.

    Shared by `/api/cashflow/real-spending` and `/api/cashflow/yoy` so
    both inherit identical semantics.
    """
    from ..engine import cashclass as cc

    rows, exclusions = _classify_window(session, start, end)
    bucket_totals: dict[str, dict] = defaultdict(lambda: {"amount": 0.0, "count": 0})
    for r in rows:
        if r.flow != cc.FLOW_SPENDING:
            continue
        # Rule-classified rows carry no bucket; give them a source-appropriate
        # home rather than the brokerage's "other".
        key = r.bucket or ("other" if r.source == "brokerage" else "other_simplefin")
        bucket_totals[key]["amount"] += -r.net_amount
        bucket_totals[key]["count"] += 1
    return bucket_totals, exclusions


# Bucket key → display label, in the order the UI should render.
_BUCKET_ORDER = [
    ("mortgage", "Mortgage"),
    ("taxes", "Taxes"),
    ("rent", "Rent"),
    ("card_spending", "Credit-card charges (tracked)"),
    ("bank_debits", "Bank debits (utilities / direct bills)"),
    ("cc_payment_untracked", "CC payments to non-tracked cards"),
    ("untagged_eft", "Untagged EFTs"),
    ("other", "Other brokerage outflows"),
    ("other_simplefin", "Other SimpleFIN outflows"),
]

_BUCKET_LABELS = dict(_BUCKET_ORDER)
_BUCKET_LABELS.setdefault("cc_payment", "Credit-card payments (transfer)")


def _month_end(month_start: date) -> date:
    """Last calendar day of the month `month_start` begins."""
    y = month_start.year + (1 if month_start.month == 12 else 0)
    m = 1 if month_start.month == 12 else month_start.month + 1
    return date(y, m, 1) - timedelta(days=1)


@router.get("/cashflow/real-spending", response_model=RealSpendingResponse)
def real_spending(
    start: date,
    end: date,
    session: Session = Depends(get_session),
):
    """Consolidated "what did I actually spend" — combines Fidelity
    direct bills + SimpleFIN charges, with washes / internal transfers /
    cross-source CC payments deduped via `transfer_pair_id`.

    Excluded amounts are reported separately so the user can see what
    was filtered (transparency).
    """
    # Both ends are inclusive, so start == end is one day (the 1st's MTD).
    if end < start:
        raise HTTPException(400, "end must not be before start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")

    bucket_totals, exclusions = _aggregate_real_spending(session, start, end)

    # Pretty labels in declared order (UI renders as listed).
    PRETTY = [
        ("mortgage", "Mortgage"),
        ("taxes", "Taxes"),
        ("rent", "Rent"),
        ("card_spending", "Credit-card charges (tracked)"),
        ("bank_debits", "Bank debits (utilities / direct bills)"),
        ("cc_payment_untracked", "CC payments to non-tracked cards"),
        ("untagged_eft", "Untagged EFTs"),
        ("other", "Other brokerage outflows"),
        ("other_simplefin", "Other SimpleFIN outflows"),
    ]
    NOTES = {
        "cc_payment_untracked":
            "Brokerage payments to credit cards either not connected via "
            "SimpleFIN, or whose SimpleFIN inflow didn't match within "
            "$0.01 / 5 days of the debit. Connect the card or check "
            "for unusually-timed autopays.",
        "untagged_eft":
            "Generic 'Electronic Funds Transfer Paid' debits — could be "
            "savings transfers or large purchases. Tag manually for clarity.",
    }

    buckets = []
    total = 0.0
    for key, label in PRETTY:
        b = bucket_totals.get(key)
        # abs(): a bucket can legitimately net negative when refunds
        # exceed charges, and dropping it desynced the total from `monthly`.
        if not b or abs(b["amount"]) < 0.01:
            continue
        buckets.append(RealSpendingBucketOut(
            label=label,
            amount=round(b["amount"], 2),
            count=b["count"],
            note=NOTES.get(key),
        ))
        total += b["amount"]

    # Monthly timeseries — share the helper so /api/burn-rate inherits
    # exactly the same dedupe/whitelist semantics.
    monthly = [
        RealSpendingPeriodOut(period_start=m, total=t)
        for m, t in _real_spending_monthly_totals(session, start, end)
    ]

    return RealSpendingResponse(
        start_date=start,
        end_date=end,
        total_real_spending=round(total, 2),
        buckets=buckets,
        excluded_washes=round(exclusions["wash"], 2),
        excluded_internal_transfers=round(exclusions["internal"], 2),
        excluded_cross_source_cc_payments=round(exclusions["cross"], 2),
        excluded_rollovers=round(exclusions["rollover"], 2),
        monthly=monthly,
    )


@router.get("/cashflow/net", response_model=NetResponse)
def cashflow_net(
    start: date,
    end: date,
    session: Session = Depends(get_session),
):
    """"Did I save or lose money?" — one signed number for the window.

    Counts only dollars crossing the household boundary (bank + cards +
    brokerage together). Trades net zero by construction, so a SPAXX sale
    funding a VTI buy can't move the total. Credit-card payments net zero
    when we hold that card's charges, so the *charges* are the spending —
    one consistent accrual basis instead of charges for connected cards and
    lumpy bill payments for the rest.

    Unclassifiable rows are reported as a bracket rather than guessed at.
    """
    from ..engine import cashclass as cc

    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")

    rows, _exclusions = _classify_window(session, start, end)

    group_amt: dict[str, float] = defaultdict(float)
    group_gross: dict[str, float] = defaultdict(float)
    group_mag: dict[str, float] = defaultdict(float)
    group_count: dict[str, int] = defaultdict(int)
    bucket_amt: dict[tuple[str, str], float] = defaultdict(float)
    bucket_count: dict[tuple[str, str], int] = defaultdict(int)
    monthly: dict[date, dict[str, float]] = {
        m: defaultdict(float) for m in _month_range(start, end)
    }

    unclassified_in = 0.0
    unclassified_out = 0.0
    moved_from_investments = 0.0
    moved_into_investments = 0.0

    for r in rows:
        group_amt[r.flow] += r.net_amount
        group_gross[r.flow] += r.amount
        group_mag[r.flow] += abs(r.amount)
        group_count[r.flow] += 1
        if r.bucket:
            bucket_amt[(r.flow, r.bucket)] += r.net_amount
            bucket_count[(r.flow, r.bucket)] += 1
        b = _month_start(r.local_date)
        if b in monthly:
            monthly[b][r.flow] += r.net_amount
            monthly[b][f"gross_{r.flow}"] += abs(r.amount)
            monthly[b]["__rows"] += 1
        if r.flow == cc.FLOW_UNCLASSIFIED:
            if r.amount > 0:
                unclassified_in += r.amount
            else:
                unclassified_out += r.amount
        if (r.flow == cc.FLOW_TRANSFER and r.source == "brokerage"
                and r.reason not in ("journal_in", "journal_out", "rollover",
                                     "fidelity_own_account")
                # Any pair id means both legs are inside the household (an
                # internal journal, a wash, a user exclusion, or a card
                # payment) — counting them would inflate both directions.
                and not r.pair_id
                # A card payment is household-internal whether or not the
                # pairer happened to match it.
                and r.bucket != "cc_payment"):
            # Brokerage → household is a drawdown; the reverse is funding.
            # Internal sub-account journals are excluded: both their legs sit
            # in the brokerage, so counting them would inflate both directions.
            if r.amount < 0:
                moved_from_investments += -r.amount
            elif r.amount > 0:
                moved_into_investments += r.amount

    income = round(group_amt[cc.FLOW_INCOME], 2)
    inv_income = round(group_amt[cc.FLOW_INVESTMENT_INCOME], 2)
    spending = round(group_amt[cc.FLOW_SPENDING], 2)
    fees = round(group_amt[cc.FLOW_FEES], 2)
    net = round(income + inv_income + spending + fees, 2)

    groups: list[NetFlowGroupOut] = []
    for flow in cc.FLOW_ORDER:
        if group_count.get(flow, 0) == 0:
            continue
        buckets = [
            NetFlowBucketOut(
                key=bk, label=_BUCKET_LABELS.get(bk, bk.replace("_", " ").capitalize()),
                amount=round(amt, 2), count=bucket_count[(fl, bk)],
            )
            for (fl, bk), amt in sorted(bucket_amt.items(),
                                        key=lambda kv: -abs(kv[1]))
            if fl == flow
        ]
        groups.append(NetFlowGroupOut(
            flow=flow, label=cc.FLOW_LABELS.get(flow, flow),
            amount=round(group_amt[flow], 2),
            gross_amount=round(group_gross[flow], 2),
            gross_magnitude=round(group_mag[flow], 2),
            count=group_count[flow],
            counts_toward_net=flow in cc.NET_SIGN,
            buckets=buckets,
        ))

    today = today_local()
    monthly_out: list[NetPeriodOut] = []
    for m in sorted(monthly):
        g = monthly[m]
        m_net = round(g[cc.FLOW_INCOME] + g[cc.FLOW_INVESTMENT_INCOME]
                      + g[cc.FLOW_SPENDING] + g[cc.FLOW_FEES], 2)
        last_day = _month_end(m)
        monthly_out.append(NetPeriodOut(
            period_start=m,
            income=round(g[cc.FLOW_INCOME], 2),
            investment_income=round(g[cc.FLOW_INVESTMENT_INCOME], 2),
            spending=round(g[cc.FLOW_SPENDING], 2),
            fees=round(g[cc.FLOW_FEES], 2),
            net=m_net,
            transfers=round(g[f"gross_{cc.FLOW_TRANSFER}"], 2),
            unclassified=round(g[f"gross_{cc.FLOW_UNCLASSIFIED}"], 2),
            # Partial if the month hasn't finished, or the window clips
            # either end of it. Clipping the START matters too: a window
            # beginning mid-month shows a full month's spending against a
            # part-month of income.
            partial=(last_day > today or last_day > end or m < start),
            row_count=int(g["__rows"]),
        ))

    counted_total = round(sum(r.net_amount for r in rows), 2)
    excluded_total = round(sum(r.amount for r in rows if not r.net_amount), 2)
    all_rows_total = round(sum(r.amount for r in rows), 2)

    warnings: list[str] = []
    if unclassified_in or unclassified_out:
        n_unclassified = group_count.get(cc.FLOW_UNCLASSIFIED, 0)
        warnings.append(
            f"${abs(unclassified_in) + abs(unclassified_out):,.2f} across "
            f"{n_unclassified} row{'' if n_unclassified == 1 else 's'} could not be "
            "classified; net is reported as a range."
        )
    if any(p.partial for p in monthly_out):
        warnings.append(
            "Window includes an unfinished month — its income side may be "
            "incomplete (a semi-monthly paycheck may not have landed yet)."
        )

    return NetResponse(
        start_date=start,
        end_date=end,
        net=net,
        income=income,
        investment_income=inv_income,
        spending=spending,
        fees=fees,
        net_if_unclassified_income=round(net + unclassified_in, 2),
        net_if_unclassified_spending=round(net + unclassified_out, 2),
        moved_from_investments=round(moved_from_investments, 2),
        moved_into_investments=round(moved_into_investments, 2),
        groups=groups,
        monthly=monthly_out,
        counted_total=counted_total,
        excluded_total=excluded_total,
        all_rows_total=all_rows_total,
        row_count=len(rows),
        warnings=warnings,
    )


@router.get("/cashflow/ledger", response_model=LedgerResponse)
def cashflow_ledger(
    start: date,
    end: date,
    flows: Optional[str] = None,
    account: Optional[str] = None,
    source: Optional[str] = None,
    limit: int = Query(default=2000, ge=1, le=10000),
    session: Session = Depends(get_session),
):
    """Every money movement in the window, from BOTH stores, classified.

    This is the first endpoint that returns brokerage and bank/card rows as
    one list — `/api/activities` is brokerage-only by construction, which is
    why a month of card spending was invisible next to a single credit-card
    payment.

    `flows` is a comma-separated filter (e.g. `income,spending`). Filtering
    narrows the ROW LIST only: the roll-up fields always describe the whole
    window, so toggling a chip can never appear to change your net.

    `account` is scoped as `"{source}:{id}"` (e.g. `brokerage:3`), NOT a bare
    id. The two stores have independent id sequences, so a bare `account_id=3`
    would match brokerage account 3 *and* SimpleFIN account 3 — two unrelated
    accounts — and silently mix a card's transactions into a brokerage filter.
    """
    from ..engine import cashclass as cc

    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")
    if source is not None and source not in ("brokerage", "simplefin"):
        raise HTTPException(400, "source must be 'brokerage' or 'simplefin'")

    acct_source: Optional[str] = None
    acct_id: Optional[int] = None
    if account:
        parts = account.split(":", 1)
        if len(parts) != 2 or parts[0] not in ("brokerage", "simplefin"):
            raise HTTPException(
                400, "account must be '<brokerage|simplefin>:<id>'"
            )
        try:
            acct_id = int(parts[1])
        except ValueError:
            raise HTTPException(400, "account id must be an integer")
        acct_source = parts[0]

    wanted: Optional[set[str]] = None
    if flows:
        wanted = {f.strip() for f in flows.split(",") if f.strip()}
        unknown = wanted - set(cc.FLOW_ORDER)
        if unknown:
            raise HTTPException(400, f"Unknown flow(s): {', '.join(sorted(unknown))}")

    all_rows, _ = _classify_window(session, start, end)

    # Roll-ups over EVERYTHING, before any filtering.
    flow_totals: dict[str, float] = defaultdict(float)
    flow_counts: dict[str, int] = defaultdict(int)
    for r in all_rows:
        flow_totals[r.flow] += r.net_amount
        flow_counts[r.flow] += 1

    selected = [
        r for r in all_rows
        if (wanted is None or r.flow in wanted)
        and (acct_id is None
             or (r.account_id == acct_id and r.source == acct_source))
        and (source is None or r.source == source)
    ]
    # Newest first, then largest first within a day. Written as two explicit
    # keys rather than one `reverse=True` tuple: reversing a tuple containing
    # `-abs(amount)` flips the tiebreak to smallest-first, which made `limit`
    # truncation discard the LARGEST rows in a day.
    selected.sort(key=lambda r: abs(r.amount), reverse=True)
    selected.sort(key=lambda r: r.local_date, reverse=True)
    truncated = len(selected) > limit

    out = [
        LedgerRowOut(
            key=f"{r.source}:{r.row_id}{r.key_suffix}",
            source=r.source,
            row_id=r.row_id,
            date=r.local_date,
            account_id=r.account_id,
            account_name=r.account_name,
            description=r.description,
            type_or_category=r.type_or_category,
            amount=round(r.amount, 2),
            net_amount=round(r.net_amount, 2),
            flow=r.flow,
            flow_label=cc.FLOW_LABELS.get(r.flow, r.flow),
            bucket=r.bucket,
            bucket_label=(_BUCKET_LABELS.get(r.bucket) if r.bucket else None),
            counts_toward_net=r.flow in cc.NET_SIGN,
            reason=r.reason,
            pair_id=r.pair_id,
        )
        for r in selected[:limit]
    ]

    income = round(flow_totals[cc.FLOW_INCOME], 2)
    inv = round(flow_totals[cc.FLOW_INVESTMENT_INCOME], 2)
    spending = round(flow_totals[cc.FLOW_SPENDING], 2)
    fees = round(flow_totals[cc.FLOW_FEES], 2)
    return LedgerResponse(
        start_date=start,
        end_date=end,
        rows=out,
        total_rows=len(selected),
        truncated=truncated,
        net=round(income + inv + spending + fees, 2),
        income=income,
        investment_income=inv,
        spending=spending,
        fees=fees,
        flow_totals={k: round(v, 2) for k, v in flow_totals.items()},
        flow_counts=dict(flow_counts),
    )


@router.post("/pairing/backfill", response_model=PairingBackfillResponse)
def pairing_backfill(
    window_days: Optional[int] = None,
    session: Session = Depends(get_session),
):
    """Re-run every pairer across ALL history, not just a rolling window.

    The live pairers are windowed for runtime (`pair_transfers` looks at the
    last 90 days), which means a pair they missed at the time becomes
    permanently unreachable as the clock advances: a card payment that was
    never matched stays double-counted however often the app syncs.

    Over years of history there are more same-amount candidates than inside a
    90-day window, so a coincidental match is likelier here than in the live
    pass. Every pair it creates is reversible —
    `DELETE /api/simplefin/pair/{pair_id}` for the SimpleFIN side,
    `DELETE /api/activities/pair/{pair_id}` for the brokerage side — so
    inspect the result and undo anything that looks wrong. An undone pair
    stays undone: the combination is recorded in `pair_rejections`, and
    each leg is free to pair with its right counterpart on the next run.

    Idempotent: pairers only touch unpaired rows and skip rejected
    combinations, so re-running is safe and picks up newly-improved rules.
    """
    from ..engine.pairing import pair_all
    from ..engine.simplefin_sync import pair_transfers

    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(409, "A sync or backfill is already running")
        result = PairingBackfillResponse()
        try:
            result.simplefin_transfers_paired = pair_transfers(
                session, window_days=window_days,
            )
        except Exception as e:  # pragma: no cover - defensive
            # Roll back so the next leg starts from a clean session rather
            # than inheriting this one's half-written state.
            session.rollback()
            result.errors.append(f"simplefin pair_transfers failed: {e}")
        try:
            pr = pair_all(session)
            result.washes_paired = pr.washes_paired
            result.internal_transfers_paired = pr.internal_transfers_paired
            result.cross_source_paired = pr.cross_source_paired
            result.errors.extend(pr.errors)
        except Exception as e:  # pragma: no cover - defensive
            session.rollback()
            result.errors.append(f"pair_all failed: {e}")
        return result


@router.delete("/simplefin/pair/{pair_id}", status_code=204)
def unpair_simplefin(pair_id: str, session: Session = Depends(get_session)):
    """Undo a SimpleFIN transfer pair, restoring both legs to normal rows.

    The brokerage side has had this since manual pairing shipped; without the
    mirror, a mis-pair on the bank/card side could only be fixed by editing
    the database by hand — which matters now that `pairing/backfill` can pair
    across all history. The legs won't be auto-paired with each other again,
    and a cross-source TXFR- id's brokerage leg is cleared too (see
    `_undo_pair`).
    """
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(409, "A sync is running; try again in a minute.")
        rows = session.exec(
            select(SimpleFINTransactionRow).where(
                SimpleFINTransactionRow.transfer_pair_id == pair_id
            )
        ).all()
        if not rows:
            raise HTTPException(404, f"No SimpleFIN transactions with pair id {pair_id}")
        act_rows = session.exec(
            select(ActivityRow).where(ActivityRow.transfer_pair_id == pair_id)
        ).all()
        _undo_pair(session, list(act_rows), list(rows), pair_id)
    return None


class _DupTx:
    """Minimal projection of a transaction for duplicate detection."""
    __slots__ = ("account_id", "posted", "amount", "description")

    def __init__(self, account_id, posted, amount, description):
        self.account_id = account_id
        self.posted = posted
        self.amount = amount
        self.description = description


@router.get("/simplefin/duplicates", response_model=list[DuplicateAccountGroupOut])
def simplefin_duplicates(
    merged: bool = False,
    session: Session = Depends(get_session),
):
    """Accounts that look like the same real-world account under two ids.

    Happens when an institution is re-authorized, or a store card is
    reachable through two issuer connections. Both copies sync, and every
    charge is counted twice — invisibly, because nothing else compares
    accounts to each other.

    `merged=true` returns only the groups (and copies) the money math
    counts as one account — `cashclass.merged_duplicate_groups`.
    """
    from ..engine.cashclass import find_duplicate_accounts
    from ..engine.simplefin_sync import load_merged_duplicate_groups

    if merged:
        return [DuplicateAccountGroupOut(**g)
                for g in load_merged_duplicate_groups(session)]
    accounts = session.exec(select(SimpleFINAccountRow)).all()
    # Project only the columns the comparison needs — materializing whole ORM
    # rows for every transaction is pure overhead on a growing table.
    txs = [
        _DupTx(account_id=aid, posted=posted, amount=amt, description=desc)
        for aid, posted, amt, desc in session.exec(
            select(SimpleFINTransactionRow.account_id,
                   SimpleFINTransactionRow.posted,
                   SimpleFINTransactionRow.amount,
                   SimpleFINTransactionRow.description)
        ).all()
    ]
    return [
        DuplicateAccountGroupOut(**g) for g in find_duplicate_accounts(accounts, txs)
    ]


@router.get("/flow-rules", response_model=list[FlowRuleOut])
def list_flow_rules(session: Session = Depends(get_session)):
    """User-editable rules that override cash-flow classification.

    Seeded defaults ship as `source='default'` and are editable/deletable like
    any other row — deleting one is how you turn it off.
    """
    rows = session.exec(select(FlowRuleRow)).all()
    return [
        _flow_rule_out(r) for r in sorted(rows, key=flow_rule_order)
    ]


def _flow_rule_out(r: FlowRuleRow) -> FlowRuleOut:
    return FlowRuleOut(
        id=r.id, pattern=r.pattern, flow=r.flow,
        applies_to=r.applies_to, priority=r.priority,
        source=r.source, note=r.note, created_at=r.created_at,
    )


def _made_at(given: Optional[datetime]) -> datetime:
    """When a rule put back was first made (UTC, no zone, as stored): now for
    a new one, and never later than now."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if given is None:
        return now
    if given.tzinfo is not None:
        given = given.astimezone(timezone.utc).replace(tzinfo=None)
    return min(given, now)


def _flow_rule_preview(
    session: Session, pattern: str, flow: str, applies_to: str,
    *, priority: int = 50, months_back: int = 12, sample_limit: int = 12,
) -> FlowRulePreviewResponse:
    """Show which rows a candidate rule would reclassify, and by how much net
    would move — a regex over money deserves a dry run.

    Runs the real classifier twice — saved rules, then saved rules plus the
    candidate at its priority — and diffs the two. Matching the pattern alone
    overstated the effect: paired, archived-account, pending and rollover
    rows never reach a rule, SimpleFIN rules match payee + description, and a
    higher-priority saved rule shadows the candidate.
    """
    from ..engine import cashclass as cc

    try:
        _checked_pattern(pattern)
    except HTTPException as e:
        return FlowRulePreviewResponse(
            pattern=pattern, flow=flow, applies_to=applies_to,
            valid=False, error=e.detail,
        )

    end = today_local()
    y, m = end.year, end.month - months_back
    while m <= 0:
        m += 12
        y -= 1
    start = date(y, m, 1)

    saved = list(session.exec(select(FlowRuleRow)).all())
    # Sorts after every saved rule of equal priority, as a newly-saved row's
    # higher id would.
    candidate = SimpleNamespace(
        id=math.inf, pattern=pattern, flow=flow, applies_to=applies_to,
        priority=priority,
    )
    before, _ = _classify_window(session, start, end)
    after, _ = _classify_window(
        session, start, end,
        flow_rules=cc.compile_flow_rules([*saved, candidate]),
    )
    current = {(r.source, r.row_id, r.key_suffix): r for r in before}
    later = {(r.source, r.row_id, r.key_suffix): r for r in after}

    samples: list[FlowRuleMatchOut] = []
    count = 0
    net_delta = 0.0
    # A derived row (pre-feed card spending) appears or vanishes when the
    # rule reclassifies its payment or the leg that paid it: its amount
    # moves between spending and the payment's own flow.
    gone = [k for k in current if k[2] and k not in later]
    for key in [*later, *gone]:
        r, old = later.get(key), current.get(key)
        if r is None or old is None:
            if not key[2]:
                continue
            base = key[:2] + ("",)
            row = r or old
            cur_flow = old.flow if old else getattr(current.get(base), "flow", "")
            new_flow = r.flow if r else getattr(later.get(base), "flow", "")
            delta = r.net_amount if r else -old.net_amount
        else:
            if r.flow == old.flow and r.net_amount == old.net_amount:
                continue
            row, cur_flow, new_flow = r, old.flow, r.flow
            delta = r.net_amount - old.net_amount
        count += 1
        net_delta += delta
        if len(samples) < sample_limit:
            text = row.description
            if row.source == "simplefin" and not row.key_suffix:
                # Show what the pattern was matched against.
                tx = session.get(SimpleFINTransactionRow, row.row_id)
                if tx is not None:
                    text = " ".join([tx.payee or "", tx.description or ""]).strip()
            samples.append(FlowRuleMatchOut(
                source=row.source, date=row.local_date,
                account_name=row.account_name,
                description=text[:120], amount=round(row.amount, 2),
                current_flow=cur_flow, new_flow=new_flow,
            ))
    return FlowRulePreviewResponse(
        pattern=pattern, flow=flow, applies_to=applies_to, valid=True,
        match_count=count, net_delta=round(net_delta, 2), samples=samples,
    )


@router.get("/flow-rules/preview", response_model=FlowRulePreviewResponse)
def preview_flow_rule(
    # Same cap as FlowRuleIn.pattern, so a pattern that previews can save.
    pattern: str = Query(min_length=1, max_length=300),
    flow: str = "income",
    applies_to: str = "any",
    priority: int = Query(default=50, ge=0, le=1000),
    months_back: int = Query(default=12, ge=1, le=120),
    session: Session = Depends(get_session),
):
    """Dry-run a rule against the last `months_back` months without saving.
    `priority` defaults to a new rule's, so saved rules shadow it the same
    way they will once it's saved."""
    return _flow_rule_preview(
        session, pattern, flow, applies_to, priority=priority,
        months_back=months_back,
    )


@router.post("/flow-rules", response_model=FlowRuleOut, status_code=201)
def create_flow_rule(
    rule: FlowRuleIn, request: Request, key: WriteKey = None,
    session: Session = Depends(get_session),
):
    _checked_pattern(rule.pattern)

    def write() -> FlowRuleOut:
        row = FlowRuleRow(
            pattern=rule.pattern, flow=rule.flow, applies_to=rule.applies_to,
            priority=rule.priority, note=rule.note,
            source=_flow_rule_source(rule), created_at=_made_at(rule.created_at),
        )
        session.add(row)
        session.flush()
        session.refresh(row)
        return _flow_rule_out(row)

    return write_once(session, request, key, write, FlowRuleRow.__tablename__)


def _checked_pattern(pattern: str) -> None:
    """400 for a pattern that could not work: broken, or one whose matching
    time explodes. Rules run over every row, every night."""
    try:
        re.compile(pattern, re.I)
    except re.error as e:
        raise HTTPException(400, f"Invalid regex: {e}")
    if problem := pattern_problem(pattern):
        raise HTTPException(400, f"Invalid regex: {problem}")


def _flow_rule_source(rule: FlowRuleIn) -> str:
    """A rule may call itself shipped only when it is (one put back as it was)."""
    shipped = any((p, f) == (rule.pattern, rule.flow) for _, p, f, _a, _n in DEFAULT_FLOW_RULES)
    return "default" if rule.source == "default" and shipped else "user"


@router.patch("/flow-rules/{rule_id}", response_model=FlowRuleOut)
def update_flow_rule(
    rule_id: int, rule: FlowRuleIn, born: BornAt = None,
    session: Session = Depends(get_session),
):
    row = this_row(session.get(FlowRuleRow, rule_id), born, f"Flow rule {rule_id} not found")
    _checked_pattern(rule.pattern)
    row.pattern = rule.pattern
    row.flow = rule.flow
    row.applies_to = rule.applies_to
    row.priority = rule.priority
    row.note = rule.note
    # An edited default is now the user's rule; keeping `source='default'`
    # would imply it still matches what shipped. Undoing that edit says so.
    row.source = _flow_rule_source(rule)
    session.add(row)
    session.commit()
    session.refresh(row)
    return _flow_rule_out(row)


@router.delete("/flow-rules/{rule_id}", status_code=204)
def delete_flow_rule(
    rule_id: int, request: Request, key: WriteKey = None, born: BornAt = None,
    session: Session = Depends(get_session),
):
    return erase_once(session, request, key, lambda: this_row(
        session.get(FlowRuleRow, rule_id), born, f"Flow rule {rule_id} not found"))


@router.get("/cashflow/yoy", response_model=YoYComparisonResponse)
def cashflow_yoy(
    start: date,
    end: date,
    granularity: str = "bucket",
    sort: str = "delta_abs",
    session: Session = Depends(get_session),
):
    """Year-over-year comparison: current period vs same span 365 days
    earlier. Per-bucket (default) or per-SimpleFIN-category.

    Categories whose prior-year window contains zero rows are listed
    in `unavailable` rather than rendered with phantom +∞% deltas.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    # The prior window is the same span shifted back 365 days, so anything
    # longer than a year overlaps it and the "delta" just compares two
    # mostly-shared sums. 365 rather
    # than 364 so a trailing year that spans Feb 29 still compares.
    if (end - start).days > 365:
        raise HTTPException(400, "Year-over-year needs a window of at most one year")
    if granularity not in ("bucket", "category"):
        raise HTTPException(400, "granularity must be 'bucket' or 'category'")
    if sort not in ("delta_abs", "delta_pct"):
        raise HTTPException(400, "sort must be 'delta_abs' or 'delta_pct'")

    prior_start = start - timedelta(days=365)
    # Both ends are inclusive, so a 365-day span shifted back 365 days would
    # end on `start` and count that day in both years.
    prior_end = min(end - timedelta(days=365), start - timedelta(days=1))

    if granularity == "bucket":
        cur_buckets, _ = _aggregate_real_spending(session, start, end)
        prior_buckets, _ = _aggregate_real_spending(session, prior_start, prior_end)
        labels = {k: lbl for k, lbl in _BUCKET_ORDER}
        keys = set(cur_buckets.keys()) | set(prior_buckets.keys())
    else:
        # category: from SimpleFINTransactionRow.category, outflows only,
        # excluding paired rows. Mirrors the by-category endpoint.
        def _cat_totals(s: date, e: date) -> dict[str, dict]:
            start_dt = datetime.combine(s, datetime.min.time(), tzinfo=timezone.utc)
            end_dt = datetime.combine(e + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
            rows = eligible_simplefin_rows(
                session,
                SimpleFINTransactionRow.posted >= start_dt,
                SimpleFINTransactionRow.posted < end_dt,
                SimpleFINTransactionRow.amount < 0,
            )
            totals: dict[str, dict] = defaultdict(lambda: {"amount": 0.0, "count": 0})
            for r in rows:
                if r.transfer_pair_id is not None:
                    continue
                cat = (r.category or "uncategorized").strip() or "uncategorized"
                totals[cat]["amount"] += abs(r.amount)
                totals[cat]["count"] += 1
            return totals
        cur_buckets = _cat_totals(start, end)
        prior_buckets = _cat_totals(prior_start, prior_end)
        labels = {k: k.replace("_", " ").title() for k in set(cur_buckets) | set(prior_buckets)}
        keys = set(cur_buckets) | set(prior_buckets)

    # SimpleFIN earliest date (informs the "data not yet available" UI).
    # `.limit(1)` injects SQL LIMIT — without it, SQLAlchemy materializes
    # the entire table and `.first()` just picks the first row.
    sf_earliest_row = session.exec(
        select(SimpleFINTransactionRow)
        .order_by(SimpleFINTransactionRow.posted)
        .limit(1)
    ).first()
    sf_earliest = sf_earliest_row.posted.date() if sf_earliest_row else None

    rows: list[YoYRowOut] = []
    unavailable: list[str] = []
    for key in keys:
        cur = cur_buckets.get(key, {"amount": 0.0, "count": 0})
        prior = prior_buckets.get(key)
        cur_amt = round(cur["amount"], 2)
        cur_cnt = cur["count"]
        if prior is None:
            # Category present in current but not in prior — call out
            # explicitly so the UI doesn't render fake +∞%.
            label = labels.get(key, key.replace("_", " ").title())
            rows.append(YoYRowOut(
                key=key, label=label,
                current_amount=cur_amt, current_count=cur_cnt,
                prior_amount=None, prior_count=None,
                delta_abs=None, delta_pct=None,
                direction="outflow",
            ))
            unavailable.append(label)
            continue
        prior_amt = round(prior["amount"], 2)
        prior_cnt = prior["count"]
        delta_abs = round(cur_amt - prior_amt, 2)
        delta_pct = round((delta_abs / prior_amt) * 100, 2) if prior_amt > 0 else None
        rows.append(YoYRowOut(
            key=key, label=labels.get(key, key.replace("_", " ").title()),
            current_amount=cur_amt, current_count=cur_cnt,
            prior_amount=prior_amt, prior_count=prior_cnt,
            delta_abs=delta_abs, delta_pct=delta_pct,
            direction="outflow",
        ))

    # Sort by ABSOLUTE delta size — the user wants to see "biggest
    # change in either direction" first. Nulls (unavailable rows) sort
    # last via -1e18 placeholder.
    if sort == "delta_abs":
        rows.sort(key=lambda r: -abs(r.delta_abs) if r.delta_abs is not None else 1e18)
    else:
        rows.sort(key=lambda r: -abs(r.delta_pct) if r.delta_pct is not None else 1e18)

    # Headline totals compare LIKE-FOR-LIKE by *data coverage*, not by which
    # buckets happen to exist on both sides. Spend moves between buckets
    # year to year (card spend was untracked card payments before SimpleFIN
    # connected, card charges after), so dropping current-only buckets while
    # keeping prior-only ones can flip the sign. Full totals on both sides — or no headline at all
    # when the prior window predates SimpleFIN, whose bank and card buckets
    # can't exist there.
    total_cur = sum(r.current_amount for r in rows)
    total_prior_all = sum(r.prior_amount or 0.0 for r in rows)
    has_any_prior = any(r.prior_amount is not None for r in rows)
    prior_covered = sf_earliest is None or prior_start >= sf_earliest
    total_prior = (round(total_prior_all, 2)
                   if has_any_prior and prior_covered else None)
    total_delta_abs = (
        round(total_cur - total_prior, 2)
        if total_prior is not None else None
    )
    total_delta_pct = (
        round((total_delta_abs / total_prior) * 100, 2)
        if total_prior is not None and total_prior > 0 and total_delta_abs is not None
        else None
    )

    return YoYComparisonResponse(
        start_date=start,
        end_date=end,
        prior_start_date=prior_start,
        prior_end_date=prior_end,
        granularity=granularity,
        total_current=round(total_cur, 2),
        total_prior=total_prior,
        total_delta_abs=total_delta_abs,
        total_delta_pct=total_delta_pct,
        rows=rows,
        unavailable=unavailable,
        simplefin_earliest=sf_earliest,
    )


def _avg_monthly_net_saved(session: Session, start: date, end: date) -> float:
    """Average monthly net cash *saved* (contributions − withdrawals) over
    [start, end], rollover-excluded — the same basis as /api/cashflow's
    "Net saved", divided by the number of months in the window.

    Net of inter-account transfers (a TRANSFER_OUT of one account is the
    TRANSFER_IN of another, so they cancel), which is what makes this a
    cleaner runway-spend basis than gross real-spending — that double-counts
    money moved between accounts. Excludes dividends/fees, so it composes
    cleanly with the runway's return-on-capital income model. Negative =>
    drawing down (the runway "spend").
    """
    all_acts = session.exec(select(ActivityRow)).all()
    pairs = _pair_rollovers(all_acts)
    rollover_ids: set[int] = set()
    for w, picked in pairs:
        rollover_ids.add(w.id)
        for p in picked:
            rollover_ids.add(p.id)
    contrib = 0.0
    withdraw = 0.0
    for a in all_acts:
        if a.trade_date < start or a.trade_date > end:
            continue
        if a.id in rollover_ids:
            continue
        amt = a.amount or 0.0
        cat = classify_activity(a.type, amt)
        if cat == "contribution":
            contrib += abs(amt)
        elif cat == "withdrawal":
            withdraw += abs(amt)
    months = max(1, (end.year - start.year) * 12 + (end.month - start.month) + 1)
    return (contrib - withdraw) / months


@router.get("/burn-rate", response_model=BurnRateResponse)
def burn_rate(
    lookback_months: int = Query(default=3, ge=1, le=24),
    session: Session = Depends(get_session),
):
    """Liquid assets ÷ trailing-N-month real-spending = months of runway
    if income stopped today.

    Liquid policy (v1, conservative):
      - 100%: brokerage cash equivalents, SimpleFIN bank balances.
      - 75%: taxable brokerage equity + bonds (25% friction haircut).
      - 0%:  retirement accounts, manual assets, credit-card debt.

    Spending baseline is the trailing-N-month average from
    `_real_spending_monthly_totals`, ending yesterday (avoids partial-day
    bias). `monthly_burn_trimmed` drops the highest month if it's >2× the
    median; surfaces a `skewed_by_outlier` flag so the UI can offer the
    trimmed value as an alternative.
    """
    # Lookback window = last N FULL calendar months. Ending on the last
    # day of the previous month avoids the partial-current-month skew —
    # otherwise a 4-day-into-month query divides ~Apr's 4 days of
    # spending across a 1/N share of the average and inflates runway.
    today = today_local()
    lookback_end = date(today.year, today.month, 1) - timedelta(days=1)
    y, m = lookback_end.year, lookback_end.month
    for _ in range(lookback_months - 1):
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    lookback_start = date(y, m, 1)

    # ---- Liquid assets ----
    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}
    positions = session.exec(select(PositionRow)).all()
    brokerage_cash = 0.0
    taxable_equity_gross = 0.0
    taxable_bond_gross = 0.0
    for p in positions:
        acct = accounts.get(p.account_id)
        if acct is None or acct.archived:
            continue
        cat = (p.category or "").lower()
        value = (p.units or 0) * (p.price or 0)
        if p.cash_equivalent or cat == "cash":
            # Cash sits anywhere: count brokerage cash from non-retirement
            # accounts. Roth/401k/529 cash is excluded — penalties make
            # it not really liquid.
            if (acct.type or "").lower() in ("taxable", "other", ""):
                brokerage_cash += value
        elif (acct.type or "").lower() in ("taxable", "other", ""):
            if cat == "equity":
                taxable_equity_gross += value
            elif cat == "bond":
                taxable_bond_gross += value
            # 'other' positions skipped — illiquid by classification.

    HAIRCUT = 25.0  # %
    taxable_after_haircut = (taxable_equity_gross + taxable_bond_gross) * (1 - HAIRCUT / 100)

    # A re-linked bank counts once, at its live copy's balance.
    simplefin_bank = sum(
        (a.balance or 0) for a in balance_accounts(session) if a.kind == "bank"
    )

    liquid_assets = brokerage_cash + simplefin_bank + taxable_after_haircut
    breakdown = BurnRateBreakdownOut(
        brokerage_cash=round(brokerage_cash, 2),
        simplefin_bank=round(simplefin_bank, 2),
        taxable_equity_gross=round(taxable_equity_gross, 2),
        taxable_bond_gross=round(taxable_bond_gross, 2),
        haircut_pct=HAIRCUT,
        taxable_after_haircut=round(taxable_after_haircut, 2),
    )

    # ---- Monthly burn ----
    monthly_pairs = _real_spending_monthly_totals(session, lookback_start, lookback_end)
    # `_real_spending_monthly_totals` only sums |amount|, so all values
    # are >= 0 by construction.
    monthly_values = [t for _, t in monthly_pairs]
    nonzero_months = [v for v in monthly_values if v > 0]

    flags: list[str] = []
    monthly_burn: Optional[float] = None
    monthly_burn_trimmed: Optional[float] = None
    runway_months: Optional[float] = None
    runway_label = "—"

    if len(nonzero_months) < min(2, lookback_months):
        # Either nothing in the window or only one month with any data.
        # Single-month samples aren't trustworthy for averaging.
        flags.append("limited_history")
        runway_label = "limited data"
    else:
        monthly_burn = sum(monthly_values) / len(monthly_values)
        # Outlier flag: if the max month is > 2× the median of the rest.
        if len(monthly_values) >= 3:
            sorted_vals = sorted(monthly_values, reverse=True)
            top, rest = sorted_vals[0], sorted_vals[1:]
            med_rest = _stats.median(rest) if rest else 0.0
            if med_rest > 0 and top > 2 * med_rest:
                flags.append("skewed_by_outlier")
                monthly_burn_trimmed = sum(rest) / len(rest)
        if monthly_burn > 0:
            runway_months = round(liquid_assets / monthly_burn, 1)
            runway_label = f"{runway_months:.1f} months"

    # ---- Net cashflow basis (recommended runway spend) ----
    # Trailing 12 full months of net saved (in − out), averaged. Negative =>
    # net drawdown. The UI defaults the (adjustable) runway spend to the net
    # withdrawal implied here; it cancels the inter-account transfer dupes
    # that inflate gross real-spending.
    ns_month = lookback_end.month - 11
    ns_year = lookback_end.year
    while ns_month <= 0:
        ns_month += 12
        ns_year -= 1
    monthly_net_saved = round(
        _avg_monthly_net_saved(session, date(ns_year, ns_month, 1), lookback_end), 2
    )

    return BurnRateResponse(
        liquid_assets=round(liquid_assets, 2),
        breakdown=breakdown,
        monthly_burn=round(monthly_burn, 2) if monthly_burn is not None else None,
        monthly_burn_trimmed=round(monthly_burn_trimmed, 2) if monthly_burn_trimmed is not None else None,
        monthly_net_saved=monthly_net_saved,
        runway_months=runway_months,
        runway_label=runway_label,
        lookback_months=lookback_months,
        lookback_start_date=lookback_start,
        lookback_end_date=lookback_end,
        monthly_history=[
            RealSpendingPeriodOut(period_start=m, total=t)
            for m, t in monthly_pairs
        ],
        flags=flags,
    )


# In-process cache for cash-drag — yields are functionally static within
# a day; even an hour-fresh value is fine. Keeps SPAXX yfinance lookup
# off the hot path of page refreshes.
_cash_drag_cache: dict = {"value": None, "expires": 0.0}


@router.get("/cash-drag", response_model=CashDragResponse)
def cash_drag(session: Session = Depends(get_session)):
    """Yield drag on Fidelity money-market holdings — each cash-equivalent
    position aggregated, with the best comparable alternative and total
    foregone $/yr.

    Cached for 1 hour (yields don't change minute-to-minute and the
    yfinance lookup adds latency to page refreshes).
    """
    import time as _t
    now = _t.time()
    cached = _cash_drag_cache.get("value")
    if cached is not None and now < _cash_drag_cache["expires"]:
        return cached

    result = compute_cash_drag(session)
    response = CashDragResponse(
        holdings=[
            CashHoldingOut(
                symbol=h.symbol, description=h.description,
                total_units=h.total_units, total_value=h.total_value,
                yield_pct=h.yield_pct, annual_income=h.annual_income,
                in_accounts=h.in_accounts, yield_as_of=h.yield_as_of,
                yield_source=h.yield_source,
            )
            for h in result.holdings
        ],
        alternatives=[
            AlternativeFundOut(
                symbol=a.symbol, name=a.name,
                yield_pct=round(a.yield_7day * 100, 2),
                category=a.category, min_investment=a.min_investment,
                yield_source=a.yield_source, yield_as_of=a.yield_as_of,
            )
            for a in result.alternatives
        ],
        best_alternative_symbol=result.best_alternative_symbol,
        total_cash_value=result.total_cash_value,
        total_current_annual_income=result.total_current_annual_income,
        total_potential_annual_income=result.total_potential_annual_income,
        total_foregone_per_year=result.total_foregone_per_year,
        equity_baseline_pct=result.equity_baseline_pct,
        equity_potential_annual_income=result.equity_potential_annual_income,
        equity_foregone_per_year=result.equity_foregone_per_year,
    )
    _cash_drag_cache["value"] = response
    _cash_drag_cache["expires"] = now + 3600
    return response


# ------------------------------------------------------------------
# SimpleFIN — bank + credit-card aggregation
# ------------------------------------------------------------------
def _record_simplefin_status(session: Session, result, failure: Optional[str] = None) -> None:
    """Record a manual sync's outcome (see `record_sync_status`); a status
    write must never turn a good sync into a 500. Rolls back first — the
    route discards whatever the sync left uncommitted anyway."""
    from ..engine.simplefin_sync import record_sync_status
    session.rollback()
    try:
        record_sync_status(session, "Manual", result, failure)
    except Exception:
        session.rollback()


# Markers beside the DB recording the one-time deep history sync and its
# transfer-pairing pass (written by main.startup_simplefin_job).
SIMPLEFIN_DEEP_SYNC_MARKER = ".simplefin_deep_sync"
SIMPLEFIN_HISTORY_PAIRED_MARKER = ".simplefin_history_paired"


@router.post("/simplefin/sync", response_model=SimpleFINSyncResponse)
def trigger_simplefin_sync(
    lookback_days: Optional[int] = Query(default=None, ge=1, le=730),
    session: Session = Depends(get_session),
):
    """Pull accounts + recent transactions from SimpleFIN.

    `lookback_days` defaults to 90 — or, with no SimpleFIN data at all and
    the deep history sync not yet done (a fresh install, or after
    DELETE /simplefin/data), to the full history the bridge keeps, so the
    first Sync rebuilds from scratch instead of waiting for a restart.

    Idempotent: re-runs upsert on `simplefin_id`. Reuses the global
    `sync_lock` so it can't race with SnapTrade sync or backfill.
    """
    from pathlib import Path
    from ..db.session import DB_PATH
    from ..main import SIMPLEFIN_DEEP_SYNC_DAYS
    client = SimpleFINClient()
    if not client.access_url:
        raise HTTPException(
            503, "SimpleFIN not configured: set SIMPLEFIN_ACCESS_URL"
        )
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(
                409,
                "Another sync or backfill is running; try again in a minute.",
            )
        from ..engine.simplefin_sync import _scrub_url
        deep_marker = Path(DB_PATH).with_name(SIMPLEFIN_DEEP_SYNC_MARKER)
        deep_attempts: Optional[int] = None
        if lookback_days is None:
            lookback_days = 90
            if session.exec(select(SimpleFINAccountRow.id)).first() is None:
                try:
                    state = deep_marker.read_text().strip()
                except OSError:
                    state = ""
                attempts = int(state) if state.isdigit() else 0
                # Same 3-attempt cap as the startup job — each deep pull
                # spends most of the bridge's ~24 requests/day.
                if state != "done" and attempts < 3:
                    deep_attempts = attempts
                    lookback_days = SIMPLEFIN_DEEP_SYNC_DAYS

        def _mark_deep(complete: bool) -> None:
            if deep_attempts is None:
                return
            try:
                deep_marker.write_text("done" if complete else str(deep_attempts + 1))
            except OSError:
                pass
        try:
            result = sync_simplefin(session, client, lookback_days=lookback_days)
        except Exception as e:
            # A raised deep pull is an attempt too, as on startup.
            _mark_deep(False)
            _record_simplefin_status(
                session, None, _scrub_url(f"{type(e).__name__}: {e}", client.access_url))
            # Never include `e` verbatim — `requests` HTTPError messages
            # contain the request URL, which has Basic-Auth creds embedded
            # in the SimpleFIN access URL. The settings page renders this
            # detail string in the error banner.
            raise HTTPException(500, "SimpleFIN sync failed (see server logs)")
        _mark_deep(result.accounts_upserted > 0 and result.history_complete)
        _record_simplefin_status(session, result)
        # Fill/correct daily balances from what just arrived, so the
        # portfolio charts update without a separate Backfill press. A
        # failure here mustn't turn a good sync into a 500.
        try:
            session.rollback()
            backfill_simplefin_balances(session)
        except Exception as e:
            session.rollback()
            result.errors.append(f"balance backfill failed: {type(e).__name__}")
    return SimpleFINSyncResponse(
        accounts_upserted=result.accounts_upserted,
        transactions_inserted=result.transactions_inserted,
        transfers_paired=result.transfers_paired,
        snapshots_taken=result.snapshots_taken,
        errors=result.errors,
    )


@router.patch("/simplefin/accounts/{account_id}", response_model=SimpleFINAccountOut)
def update_simplefin_account(
    account_id: int,
    patch: SimpleFINAccountUpdate,
    session: Session = Depends(get_session),
):
    """Override the kind heuristic or archive an account. Snapshots are
    preserved either way, but an archived account leaves every total, past
    dates included — unless it is the live copy of a re-linked duplicate
    (see `cashclass.merged_duplicate_groups`), which counts either way."""
    row = session.get(SimpleFINAccountRow, account_id)
    if row is None:
        raise HTTPException(404, f"SimpleFIN account {account_id} not found")
    if patch.kind is not None:
        row.kind = patch.kind
    if patch.archived is not None:
        row.archived = patch.archived
    session.add(row)
    session.commit()
    session.refresh(row)
    return SimpleFINAccountOut(
        id=row.id, name=row.name, org_name=row.org_name, org_domain=row.org_domain,
        currency=row.currency, balance=row.balance,
        available_balance=row.available_balance, balance_date=row.balance_date,
        kind=row.kind, archived=row.archived, last_synced=row.last_synced,
        counted=any(a.id == row.id for a in balance_accounts(session)),
    )


@router.get("/simplefin/accounts", response_model=list[SimpleFINAccountOut])
def list_simplefin_accounts(
    include_archived: bool = False,
    session: Session = Depends(get_session),
):
    """Every account with `include_archived` (each flagged `counted`, so a
    page hiding the uncounted ones needn't re-derive the rule from
    `archived`); otherwise the ones whose balance counts toward totals — the non-archived, with a re-linked
    account represented by its kept (live) copy alone, even if archived
    (see `simplefin_sync.balance_accounts`)."""
    counted = balance_accounts(session)
    if include_archived:
        rows = session.exec(
            select(SimpleFINAccountRow).order_by(SimpleFINAccountRow.name)
        ).all()
    else:
        rows = sorted(counted, key=lambda r: r.name)
    counted_ids = {r.id for r in counted}
    return [
        SimpleFINAccountOut(
            id=r.id,
            name=r.name,
            org_name=r.org_name,
            org_domain=r.org_domain,
            currency=r.currency,
            balance=r.balance,
            available_balance=r.available_balance,
            balance_date=r.balance_date,
            kind=r.kind,
            archived=r.archived,
            last_synced=r.last_synced,
            counted=r.id in counted_ids,
        )
        for r in rows
    ]


@router.get(
    "/simplefin/accounts/{account_id}/history",
    response_model=list[SimpleFINBalancePoint],
)
def simplefin_account_history(
    account_id: int,
    start: Optional[date] = None,
    end: Optional[date] = None,
    session: Session = Depends(get_session),
):
    """Daily balance history for one bank/credit account — the SimpleFIN
    counterpart of `/networth?account_id=`. Archived accounts still answer
    (their snapshots are kept), so the portfolio page can chart them."""
    if session.get(SimpleFINAccountRow, account_id) is None:
        raise HTTPException(404, f"SimpleFIN account {account_id} not found")
    q = select(SimpleFINSnapshotRow).where(
        SimpleFINSnapshotRow.simplefin_account_id == account_id
    )
    if start:
        q = q.where(SimpleFINSnapshotRow.snapshot_date >= start)
    if end:
        q = q.where(SimpleFINSnapshotRow.snapshot_date <= end)
    return [
        SimpleFINBalancePoint(date=s.snapshot_date, balance=round(s.balance, 2))
        for s in session.exec(q.order_by(SimpleFINSnapshotRow.snapshot_date)).all()
    ]


@router.get("/simplefin/accounts-change", response_model=list[AccountChangeOut])
def simplefin_accounts_change(session: Session = Depends(get_session)):
    """Latest vs. most recent prior daily balance per counted bank/credit
    account (non-archived; one per re-linked duplicate). Signed like the
    balances, so a new credit-card charge is a negative change. `change_pct`
    is relative to the prior balance's magnitude (0 when it was zero)."""
    accts = balance_accounts(session)
    out: list[AccountChangeOut] = []
    for a in accts:
        recent = session.exec(
            select(SimpleFINSnapshotRow)
            .where(SimpleFINSnapshotRow.simplefin_account_id == a.id)
            .order_by(SimpleFINSnapshotRow.snapshot_date.desc())
            .limit(2)
        ).all()
        if not recent:
            continue
        latest = recent[0]
        prior = recent[1] if len(recent) > 1 else None
        prior_val = prior.balance if prior else latest.balance
        change_abs = latest.balance - prior_val
        change_pct = (change_abs / abs(prior_val) * 100) if prior_val else 0.0
        out.append(AccountChangeOut(
            account_id=a.id,
            account_name=a.name,
            today=round(latest.balance, 2),
            prior=round(prior_val, 2),
            change_abs=round(change_abs, 2),
            change_pct=change_pct,
            prior_date=prior.snapshot_date if prior else None,
        ))
    return out


@router.get("/simplefin/transactions", response_model=list[SimpleFINTransactionOut])
def list_simplefin_transactions(
    start: Optional[date] = None,
    end: Optional[date] = None,
    account_id: Optional[int] = None,
    exclude_transfers: bool = True,
    limit: int = Query(default=100, ge=1, le=2000),
    session: Session = Depends(get_session),
):
    q = select(SimpleFINTransactionRow)
    if start is not None:
        q = q.where(SimpleFINTransactionRow.posted >= datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc))
    if end is not None:
        # Inclusive end-of-day bound; `end + 1 day` would overflow at date.max.
        q = q.where(SimpleFINTransactionRow.posted <= datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc))
    if account_id is not None:
        q = q.where(SimpleFINTransactionRow.account_id == account_id)
    if exclude_transfers:
        q = q.where(SimpleFINTransactionRow.transfer_pair_id.is_(None))  # type: ignore[attr-defined]
    rows = session.exec(q.order_by(SimpleFINTransactionRow.posted.desc()).limit(limit)).all()
    accounts = {a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()}
    return [
        SimpleFINTransactionOut(
            id=r.id,
            account_id=r.account_id,
            account_name=accounts[r.account_id].name if r.account_id in accounts else f"Account {r.account_id}",
            posted=r.posted,
            transacted_at=r.transacted_at,
            amount=r.amount,
            description=r.description,
            payee=r.payee,
            memo=r.memo,
            pending=r.pending,
            is_transfer=r.transfer_pair_id is not None,
            category=r.category,
            category_manual=r.category_manual,
        )
        for r in rows
    ]


@router.get("/simplefin/top-purchases", response_model=TopPurchasesResponse)
def simplefin_top_purchases(
    start: date,
    end: date,
    granularity: str = "month",
    per_period_limit: int = Query(default=5, ge=1, le=20),
    session: Session = Depends(get_session),
):
    """Largest outflows per period (transfers excluded).

    granularity='month' returns one period per month spanning [start, end];
    granularity='all' returns a single period containing the top
    `per_period_limit` across the whole range.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")
    if granularity not in ("month", "all"):
        raise HTTPException(400, "granularity must be 'month' or 'all'")

    start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    rows = [
        r for r in eligible_simplefin_rows(
            session,
            SimpleFINTransactionRow.posted >= start_dt,
            SimpleFINTransactionRow.posted < end_dt,
            SimpleFINTransactionRow.amount < 0,
        )
        if r.transfer_pair_id is None
    ]
    accounts = {a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()}

    def to_out(r: SimpleFINTransactionRow) -> TopPurchaseOut:
        return TopPurchaseOut(
            id=r.id,
            account_id=r.account_id,
            account_name=accounts[r.account_id].name if r.account_id in accounts else f"Account {r.account_id}",
            posted=r.posted.date(),
            amount=r.amount,
            description=r.description,
            payee=r.payee,
            category=r.category,
        )

    periods: list[TopPurchasesPeriodOut] = []
    if granularity == "all":
        rows.sort(key=lambda r: r.amount)  # most negative first
        periods.append(TopPurchasesPeriodOut(
            period_start=start,
            transactions=[to_out(r) for r in rows[:per_period_limit]],
        ))
    else:
        # Monthly buckets — pre-seed every month in range so empty months
        # are explicit (better UX than gaps).
        buckets: dict[date, list[SimpleFINTransactionRow]] = {}
        cursor = date(start.year, start.month, 1)
        end_bucket = date(end.year, end.month, 1)
        while cursor <= end_bucket:
            buckets[cursor] = []
            year = cursor.year + (1 if cursor.month == 12 else 0)
            month = 1 if cursor.month == 12 else cursor.month + 1
            cursor = date(year, month, 1)
        for r in rows:
            d = r.posted.date()
            b = date(d.year, d.month, 1)
            if b in buckets:
                buckets[b].append(r)
        for b in sorted(buckets.keys(), reverse=True):
            txs = sorted(buckets[b], key=lambda r: r.amount)[:per_period_limit]
            periods.append(TopPurchasesPeriodOut(
                period_start=b,
                transactions=[to_out(r) for r in txs],
            ))

    return TopPurchasesResponse(
        start_date=start,
        end_date=end,
        granularity=granularity,
        per_period_limit=per_period_limit,
        periods=periods,
    )


# ------------------------------------------------------------------
# SimpleFIN — categorization
# ------------------------------------------------------------------
@router.patch("/simplefin/transactions/{tx_id}", response_model=SimpleFINTransactionOut)
def update_simplefin_transaction(
    tx_id: int,
    patch: SimpleFINTransactionUpdate,
    session: Session = Depends(get_session),
):
    """Set or clear a transaction's category. Setting marks the row
    as user-managed; future auto-categorize passes leave it alone
    unless explicitly forced."""
    row = session.get(SimpleFINTransactionRow, tx_id)
    if row is None:
        raise HTTPException(404, f"Transaction {tx_id} not found")
    if patch.category is None:
        # Clear the manual override AND the category — the next
        # auto-categorize will reassign based on rules.
        row.category = None
        row.category_manual = False
    else:
        cleaned = patch.category.strip().lower()
        if not cleaned:
            # Empty string after stripping: treat same as null. Users
            # who type "" in a category dropdown clearly want auto
            # behavior back, not a manual-but-empty state.
            row.category = None
            row.category_manual = False
        else:
            row.category = cleaned
            row.category_manual = True
    session.add(row)
    session.commit()
    accounts = {a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()}
    return SimpleFINTransactionOut(
        id=row.id,
        account_id=row.account_id,
        account_name=accounts[row.account_id].name if row.account_id in accounts else f"Account {row.account_id}",
        posted=row.posted, transacted_at=row.transacted_at,
        amount=row.amount, description=row.description, payee=row.payee,
        memo=row.memo, pending=row.pending,
        is_transfer=row.transfer_pair_id is not None,
        category=row.category, category_manual=row.category_manual,
    )


@router.post("/simplefin/transactions/categories", response_model=CategorySetOut)
def set_simplefin_categories(
    body: CategorySetIn, session: Session = Depends(get_session),
):
    """Set the categories of many transactions, all or none. Unlike PATCH it
    can also put a row back the way a rule left it (`manual: false`), so a
    change is undone exactly. A row given with `expect` is skipped when it
    says something else by now, or is gone."""
    def clean(c: Optional[str]) -> Optional[str]:
        return (c or "").strip().lower() or None

    known = {
        r.id: r for r in session.exec(select(SimpleFINTransactionRow)).all()
    } if len(body.rows) > 200 else {
        r.id: r for r in session.exec(select(SimpleFINTransactionRow).where(
            SimpleFINTransactionRow.id.in_([x.id for x in body.rows])  # type: ignore[union-attr]
        )).all()
    }
    out: list[CategorySetRowOut] = []
    for want in body.rows:
        row = known.get(want.id)
        if row is None:
            if want.expect is None:
                session.rollback()
                raise HTTPException(404, f"Transaction {want.id} not found")
            continue
        if want.expect is None or (clean(want.expect.category), want.expect.manual) == (
            row.category, row.category_manual
        ):
            row.category = clean(want.category)
            row.category_manual = want.manual and row.category is not None
            session.add(row)
            applied = True
        else:
            applied = False
        out.append(CategorySetRowOut(
            id=row.id, category=row.category,
            category_manual=row.category_manual, applied=applied,
        ))
    session.commit()
    return CategorySetOut(rows=out)


@router.post("/simplefin/categorize", response_model=CategorizeResponse)
def trigger_categorize(
    request: Request,
    body: Optional[CategorizeRequest] = None,
    force: bool = False,
    key: WriteKey = None,
    session: Session = Depends(get_session),
):
    """Re-apply category rules to existing transactions. By default
    leaves manual overrides alone; pass force=true to overwrite them. With
    `tx_ids` only those are looked at, hand-set ones never, and the answer
    lists what changed."""
    rules_count = len(session.exec(select(CategoryRuleRow)).all())
    if body is not None:
        def write() -> CategorizeResponse:
            rows = [
                CategorizedRowOut(id=i, was=was, category=now)
                for i, was, now in categorize_rows(session, body.tx_ids)
            ]
            return CategorizeResponse(updated=len(rows), rules_count=rules_count, rows=rows)

        return write_once(session, request, key, write)
    updated = categorize_all(session, force=force)
    return CategorizeResponse(updated=updated, rules_count=rules_count)


MERCHANT_HINTS_MAX = 512 * 1024


@router.get("/merchant-hints")
def merchant_hints() -> dict:
    """The household's own names and kinds of shops for the UI
    (MerchantHints in ui/packages/data/src/names.ts). Private, so it is a file
    beside the database that the owner puts there, never part of the source
    or of the public assets. No file, or a broken one: nothing."""
    import os
    from pathlib import Path
    from ..db.session import DB_PATH
    path = Path(os.environ.get("FINANCE_MERCHANT_HINTS")
                or Path(DB_PATH).with_name("merchant_hints.json"))
    try:
        if path.stat().st_size > MERCHANT_HINTS_MAX:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@router.get("/simplefin/category-rules", response_model=list[CategoryRuleOut])
def list_category_rules(session: Session = Depends(get_session)):
    rows = session.exec(
        select(CategoryRuleRow).order_by(
            CategoryRuleRow.priority, CategoryRuleRow.created_at, CategoryRuleRow.id,
        )
    ).all()
    return [_category_rule_out(r) for r in rows]


def _category_rule_out(r: CategoryRuleRow) -> CategoryRuleOut:
    return CategoryRuleOut(
        id=r.id, pattern=r.pattern, category=r.category,
        priority=r.priority, source=r.source, created_at=r.created_at,
    )


def _checked_category(rule: CategoryRuleIn) -> str:
    """The category as stored, or 400 for a rule that could not work."""
    # Validate the regex up-front so a malformed pattern doesn't silently
    # vanish from the in-memory rule list later.
    _checked_pattern(rule.pattern)
    cleaned = rule.category.strip().lower()
    if not cleaned:
        raise HTTPException(400, "A rule needs a category")
    if cleaned == "uncategorized":
        # Reserved: the by-category endpoint buckets null-category rows
        # under "uncategorized", so allowing a user rule to assign that
        # name would silently merge auto-null with rule-tagged rows.
        raise HTTPException(400, "'uncategorized' is reserved")
    return cleaned


def _category_rule_source(rule: CategoryRuleIn, category: str) -> str:
    """A rule may call itself shipped only when it is (one put back as it was)."""
    shipped = any((p, c) == (rule.pattern, category) for _, p, c in DEFAULT_RULES)
    return "default" if rule.source == "default" and shipped else "user"


@router.post("/simplefin/category-rules", response_model=CategoryRuleOut, status_code=201)
def create_category_rule(
    rule: CategoryRuleIn, request: Request, key: WriteKey = None,
    session: Session = Depends(get_session),
):
    cleaned = _checked_category(rule)

    def write() -> CategoryRuleOut:
        source = _category_rule_source(rule, cleaned)
        # A shipped rule deleted before a restart was seeded again: that is it.
        row = session.exec(select(CategoryRuleRow).where(
            CategoryRuleRow.source == "default",
            CategoryRuleRow.pattern == rule.pattern,
            CategoryRuleRow.category == cleaned,
        )).first() if source == "default" else None
        row = row or CategoryRuleRow(pattern=rule.pattern, category=cleaned, source=source)
        row.priority = rule.priority
        row.created_at = _made_at(rule.created_at)
        session.add(row)
        session.flush()
        session.refresh(row)
        return _category_rule_out(row)

    return write_once(session, request, key, write, CategoryRuleRow.__tablename__)


@router.patch("/simplefin/category-rules/{rule_id}", response_model=CategoryRuleOut)
def update_category_rule(
    rule_id: int, rule: CategoryRuleIn, born: BornAt = None,
    session: Session = Depends(get_session),
):
    """Replace a rule in place: it keeps its id and its age, so ties of
    priority are decided as before. Files nothing by itself. An edited
    shipped rule becomes the user's (the original is seeded again on the
    next start, as when one is deleted)."""
    row = this_row(session.get(CategoryRuleRow, rule_id), born, f"Rule {rule_id} not found")
    row.category = _checked_category(rule)
    row.pattern = rule.pattern
    row.priority = rule.priority
    row.source = _category_rule_source(rule, row.category)
    session.add(row)
    session.commit()
    session.refresh(row)
    return _category_rule_out(row)


@router.delete("/simplefin/category-rules/{rule_id}", status_code=204)
def delete_category_rule(
    rule_id: int, request: Request, key: WriteKey = None, born: BornAt = None,
    session: Session = Depends(get_session),
):
    return erase_once(session, request, key, lambda: this_row(
        session.get(CategoryRuleRow, rule_id), born, f"Rule {rule_id} not found"))


@router.get("/simplefin/by-category", response_model=list[CategoryTotalOut])
def simplefin_by_category(
    start: date,
    end: date,
    direction: str = "out",
    session: Session = Depends(get_session),
):
    """Aggregate spending (or inflows) by category for the date range.

    Excludes transfers. `direction='out'` returns spending (negative
    amounts); 'in' returns inflows. Categories null/empty are bucketed
    as 'uncategorized'.
    """
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")
    if direction not in ("in", "out"):
        raise HTTPException(400, "direction must be 'in' or 'out'")

    start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    sign = (SimpleFINTransactionRow.amount < 0 if direction == "out"
            else SimpleFINTransactionRow.amount > 0)
    rows = [
        r for r in eligible_simplefin_rows(
            session,
            SimpleFINTransactionRow.posted >= start_dt,
            SimpleFINTransactionRow.posted < end_dt,
            sign,
        )
        if r.transfer_pair_id is None
    ]

    totals: dict[str, dict] = {}
    for r in rows:
        cat = (r.category or "uncategorized").strip() or "uncategorized"
        bucket = totals.setdefault(cat, {"total": 0.0, "count": 0})
        bucket["total"] += abs(r.amount)
        bucket["count"] += 1
    return [
        CategoryTotalOut(category=cat, total=round(b["total"], 2), count=b["count"])
        for cat, b in sorted(totals.items(), key=lambda kv: -kv[1]["total"])
    ]


@router.get("/simplefin/subscriptions", response_model=SubscriptionsResponse)
def simplefin_subscriptions(
    lookback_days: int = Query(default=400, ge=30, le=1500),
    min_confidence: float = Query(default=0.45, ge=0.0, le=1.0),
    include_inactive: bool = False,
    session: Session = Depends(get_session),
):
    """Detect recurring subscriptions in SimpleFIN transaction history.

    Default `lookback_days=400` covers two annual cycles so yearly
    subscriptions can be detected with at least 2 observations.
    """
    from ..engine.recurrence import subscription_ended
    from ..engine.subscriptions import detect_subscriptions, match_notes

    today = today_local()
    start_dt = datetime.combine(
        today - timedelta(days=lookback_days),
        datetime.min.time(), tzinfo=timezone.utc,
    )
    rows = eligible_simplefin_rows(
        session, SimpleFINTransactionRow.posted >= start_dt,
    )
    # Detect everything, then filter: notes are matched against every
    # cluster, shown or not, so a cancelled plan's note never drifts onto
    # its active sibling just because the view hides cancelled plans.
    every = detect_subscriptions(
        rows, today=today, min_confidence=0.0, include_inactive=True,
    )
    for s in subscription_ended(session, every, rows):
        s.status = "cancelled_or_paused"
    detected = [
        s for s in every
        if s.confidence >= min_confidence
        and (include_inactive or s.status != "cancelled_or_paused")
    ]
    # Bulk-fetch notes once and join in memory.
    notes_map = {
        n.merchant_key: n.note
        for n in session.exec(select(SubscriptionNoteRow)).all()
    }
    note_key_for = match_notes(every, notes_map)
    out = [
        SubscriptionOut(
            merchant_key=s.merchant_key,
            label=s.label,
            cadence=s.cadence,
            is_variable=s.is_variable,
            mean_amount=s.mean_amount,
            amount_stddev=s.amount_stddev,
            count=s.count,
            first_charge_date=s.first_charge_date,
            last_charge_date=s.last_charge_date,
            next_expected_date=s.next_expected_date,
            confidence=s.confidence,
            confidence_band=s.confidence_band,
            status=s.status,
            monthly_equivalent=s.monthly_equivalent,
            total_per_year=s.total_per_year,
            note=notes_map.get(note_key_for.get(s.merchant_key, ""), ""),
            note_key=note_key_for.get(s.merchant_key),
            charges_per_cycle=s.charges_per_cycle,
            recent_charges=[
                SubscriptionChargeOut(posted=d, amount=a)
                for d, a in s.recent_charges
            ],
            sample_transaction_ids=s.sample_transaction_ids,
        )
        for s in detected
    ]
    return SubscriptionsResponse(
        generated_at=datetime.now(tz=timezone.utc),
        lookback_days=lookback_days,
        total_per_year_sum=round(sum(s.total_per_year for s in out), 2),
        monthly_equivalent_sum=round(sum(s.monthly_equivalent for s in out), 2),
        count=len(out),
        subscriptions=out,
    )


@router.put("/simplefin/subscription-notes/{merchant_key:path}")
def set_subscription_note(
    merchant_key: str,
    patch: SubscriptionNoteUpdate,
    session: Session = Depends(get_session),
):
    """Upsert a user-authored note keyed by `merchant_key` (the same
    string the subscriptions detector emits). Empty string deletes
    the row so the subscription falls back to no-note rendering.

    `:path` converter on the URL allows merchant_keys with slashes
    (e.g. "apple.com/bill") to round-trip cleanly.

    `replaces` is the subscription's `note_key` when its note was found
    under an older key (the amount suffix drifted). That row is dropped so
    the note moves to the current key — and a cleared note stays cleared
    instead of resurfacing from the old key.
    """
    key = (merchant_key or "").strip()
    if not key:
        raise HTTPException(400, "merchant_key required")
    if len(key) > 200:
        raise HTTPException(400, "merchant_key too long")
    note = (patch.note or "").strip()
    old_key = (patch.replaces or "").strip()
    if old_key and old_key != key and (
        old_key.rpartition("::")[0] or old_key
    ) == (key.rpartition("::")[0] or key):
        stale = session.get(SubscriptionNoteRow, old_key)
        if stale is not None:
            session.delete(stale)
            session.flush()
    existing = session.get(SubscriptionNoteRow, key)
    if not note:
        if existing is not None:
            session.delete(existing)
        session.commit()
        return {"merchant_key": key, "note": ""}
    if existing is None:
        existing = SubscriptionNoteRow(merchant_key=key, note=note)
    else:
        existing.note = note
        existing.updated_at = datetime.now(tz=timezone.utc)
    session.add(existing)
    session.commit()
    return {"merchant_key": key, "note": note}


@router.get("/upcoming-bills", response_model=UpcomingBillsResponse)
def upcoming_bills(
    days: int = Query(default=30, ge=1, le=120),
    lookback_days: int = Query(default=400, ge=60, le=1500),
    session: Session = Depends(get_session),
):
    """Predicted recurring outflows landing in the next `days` days."""
    from ..engine.recurrence import forecast_bills

    today = today_local()
    bills, ended = forecast_bills(
        session, today=today, days_ahead=days, lookback_days=lookback_days,
    )
    out = [
        UpcomingBillOut(
            merchant_label=b.merchant_label,
            predicted_date=b.predicted_date,
            predicted_amount=b.predicted_amount,
            amount_min=b.amount_min,
            amount_max=b.amount_max,
            amount_varies=b.amount_varies,
            source=b.source,
            confidence=b.confidence,
            cadence=b.cadence,
            last_actual_date=b.last_actual_date,
            last_actual_amount=b.last_actual_amount,
            count_of_observations=b.count_of_observations,
            overdue=b.overdue,
            merchant_key=b.merchant_key,
            charge_min=b.charge_min,
            charge_max=b.charge_max,
        )
        for b in bills
    ]
    return UpcomingBillsResponse(
        as_of=today,
        days=days,
        total_predicted=round(sum(b.predicted_amount for b in bills), 2),
        bills=out,
        ended=[
            EndedBillOut(**e.model_dump(include=set(EndedBillOut.model_fields)))
            for e in ended
        ],
    )


@router.put("/ended-bills", response_model=EndedBillIn)
def set_bill_ended(bill: EndedBillIn, session: Session = Depends(get_session)):
    """Mark a bill of /upcoming-bills as over, or put it back (`ended: false`).

    Its charges up to today stop counting toward the forecast, and its
    subscription reads as stopped. One last payment does not bring it back;
    charging regularly again does. Saying the same thing twice changes nothing.
    """
    mark = "|".join(map(str, (
        bill.merchant_key, bill.source, bill.charge_min, bill.charge_max)))
    if bill.ended:
        session.exec(insert(EndedBillRow).prefix_with("OR REPLACE").values(
            id=mark, ended_on=today_local(), **bill.model_dump(exclude={"ended"})))
    else:
        session.exec(delete(EndedBillRow).where(EndedBillRow.id == mark))
    session.commit()
    return bill


@router.get("/growth", response_model=GrowthResponse)
def growth(
    start: date,
    end: date,
    account_id: Optional[int] = None,
    by_year: bool = False,
    session: Session = Depends(get_session),
):
    if end <= start:
        raise HTTPException(400, "end must be after start")
    if (end - start).days > MAX_GROWTH_YEARS * 366:
        raise HTTPException(400, f"Date range too large (max {MAX_GROWTH_YEARS} years)")

    # Activities in range
    act_q = select(ActivityRow).where(
        ActivityRow.trade_date >= start, ActivityRow.trade_date <= end
    )
    if account_id:
        act_q = act_q.where(ActivityRow.account_id == account_id)
    acts = session.exec(act_q).all()

    # Every in-scope snapshot, per account ascending, for value_at below.
    snap_q = select(SnapshotRow)
    if account_id:
        snap_q = snap_q.where(SnapshotRow.account_id == account_id)
    per_account: dict[int, list[SnapshotRow]] = defaultdict(list)
    for s in session.exec(snap_q.order_by(SnapshotRow.snapshot_date)).all():
        per_account[s.account_id].append(s)

    # Value at the END of day d (snapshots are end-of-day): each account's
    # latest snapshot on or before d. An account first snapshotted after d
    # (a rollover source synced mid-window, a newly opened account) is
    # back-filled as its first snapshot minus the flows between — so what
    # it held at the start isn't booked as appreciation when it moves,
    # while a new account whose first snapshot is its opening deposit
    # back-fills to ~0. Returns None only when nothing is in scope at all.
    def value_at(d: date) -> Optional[float]:
        if not per_account:
            return None
        total = 0.0
        for aid, lst in per_account.items():
            latest = None
            for s in lst:
                if s.snapshot_date > d:
                    break
                latest = s
            if latest is not None:
                total += latest.total
                continue
            first = lst[0]
            between = session.exec(select(ActivityRow).where(
                ActivityRow.account_id == aid,
                ActivityRow.trade_date > d,
                ActivityRow.trade_date <= first.snapshot_date,
            )).all()
            flows = compute_growth(
                between, 0.0, 0.0, d + timedelta(days=1), first.snapshot_date,
            )
            # Raw legs (no wash filter): a pair inside this one account
            # cancels arithmetically; a lone leg really moved its money.
            total += max(0.0, first.total - (
                flows.net_contributions + flows.dividend_income - flows.fees
            ))
        return total

    # Floor: some in-scope account must have a snapshot on or before start.
    # Before that every value would be back-filled guesswork; tell the user
    # what's needed instead of decomposing it.
    if not any(lst[0].snapshot_date <= start for lst in per_account.values()):
        raise HTTPException(
            400,
            f"No snapshot on or before {start.isoformat()}. "
            f"Growth decomposition needs a starting-value baseline — "
            f"use a later start date (the earliest snapshot is the floor).",
        )
    # Baseline = end of the day BEFORE start: flows dated `start` are
    # counted below, so they must not already be inside start_value.
    start_value = value_at(start - timedelta(days=1))
    end_value = value_at(end)

    # Wash pairs (MANUAL-/INTXFR-) drop only with both legs in scope —
    # see drop_wash_pairs. by_year re-applies it per year slice.
    # Rollovers are paired over every activity, exactly as /cashflow pairs
    # them, and come off the gross legs only when the whole pair is in
    # scope (window and account) — see compute_growth.
    rollover_pairs = _pair_rollovers(session.exec(select(ActivityRow)).all())
    decomp = compute_growth(drop_wash_pairs(acts), start_value, end_value, start, end,
                            rollover_pairs)

    by_year_out: list[dict] = []
    if by_year:
        # Same per-account value_at for every year boundary, so years
        # chain end→start and agree with the top-level figures.
        yearly = compute_growth_by_year(acts, value_at, start, end, rollover_pairs)
        by_year_out = [
            {
                "year": y.year,
                "start_value": round(y.start_value, 2),
                "end_value": round(y.end_value, 2),
                "net_contributions": round(y.net_contributions, 2),
                "contributions_in": round(y.contributions_in, 2),
                "withdrawals_out": round(y.withdrawals_out, 2),
                "dividend_income": round(y.dividend_income, 2),
                "fees": round(y.fees, 2),
                "appreciation": round(y.appreciation, 2),
            }
            for y in yearly
        ]

    return GrowthResponse(
        start_date=start,
        end_date=end,
        start_value=round(start_value, 2),
        end_value=round(end_value, 2),
        net_contributions=round(decomp.net_contributions, 2),
        contributions_in=round(decomp.contributions_in, 2),
        withdrawals_out=round(decomp.withdrawals_out, 2),
        dividend_income=round(decomp.dividend_income, 2),
        fees=round(decomp.fees, 2),
        appreciation=round(decomp.appreciation, 2),
        activity_counts=decomp.activity_counts,
        by_year=by_year_out,
    )


# ------------------------------------------------------------------
# Projection
# ------------------------------------------------------------------
@router.post("/projection", response_model=ProjectionResponse)
def projection(req: ProjectionRequest, session: Session = Depends(get_session)):
    # Aggregate current allocation across all accounts
    accts = session.exec(select(AccountRow)).all()
    alloc = {"cash": 0.0, "equity": 0.0, "bond": 0.0, "other": 0.0}
    for a in accts:
        positions = session.exec(
            select(PositionRow).where(PositionRow.account_id == a.id)
        ).all()
        for p in positions:
            cat = p.category if p.category in alloc else "other"
            alloc[cat] += p.units * p.price

    inputs = ProjectionInputs(
        cash=alloc["cash"],
        equity=alloc["equity"],
        bond=alloc["bond"],
        other=alloc["other"],
        monthly_contribution=req.monthly_contribution,
        years=req.years,
        contribution_allocation=req.contribution_allocation,
    )
    scenarios = project_scenarios(inputs)
    starting = inputs.cash + inputs.equity + inputs.bond + inputs.other

    return ProjectionResponse(
        starting_value=round(starting, 2),
        starting_allocation={
            k: round(v, 2) for k, v in alloc.items()
        },
        scenarios=[
            ProjectionScenarioOut(
                label=s.label,
                equity_return=s.equity_return,
                bond_return=s.bond_return,
                cash_yield=s.cash_yield,
                points=[
                    ProjectionPointOut(
                        year_offset=p.year_offset,
                        value=round(p.value, 2),
                        contributions_cumulative=round(p.contributions_cumulative, 2),
                        growth_cumulative=round(p.growth_cumulative, 2),
                    ) for p in s.points
                ],
            )
            for s in scenarios
        ],
    )


# ------------------------------------------------------------------
# Ticker (detailed single-symbol quote with pre/post market)
# ------------------------------------------------------------------
def _usable_price(v: Optional[float]) -> Optional[float]:
    return v if v is not None and math.isfinite(v) and v > 0 else None


def _ticker_quote(sym: str) -> Optional[DetailedQuote]:
    """The detailed quote (5-min cache) at the 60 s quote's price, so the
    card can't disagree with the values computed from that quote: the
    intraday rows."""
    dq = fetch_detailed_quote(sym)
    if dq is None:
        return None
    try:
        q = fetch_quotes([sym]).get(sym)
    except Exception:
        q = None
    price = _usable_price(q.price) if q is not None else None
    prev = _usable_price(q.previous_close) if q is not None else None
    if q is None or price is None or prev is None:
        return dq
    fresh = dataclass_replace(
        dq, price=price, previous_close=prev, regular_change=price - prev,
        regular_change_pct=(price - prev) / prev * 100,
    )
    if q.market_state == "REGULAR" and q.as_of == today_local():
        # The session opened since the detail was cached.
        fresh = dataclass_replace(
            fresh, pre_market_price=None, pre_market_change=None,
            pre_market_change_pct=None, post_market_price=None,
            post_market_change=None, post_market_change_pct=None,
        )
    if q.as_of is not None and dq.intraday:
        bars_of = datetime.fromtimestamp(dq.intraday[-1].t / 1000, APP_TZ).date()
        if bars_of != q.as_of:
            # Around the open the cached detail is of another session than
            # the price: its open, range and bars aren't this day's.
            fresh = dataclass_replace(
                fresh, open=None, day_high=None, day_low=None, intraday=[],
            )
    return fresh


@router.get("/ticker/{symbol}", response_model=TickerQuoteOut)
def ticker(symbol: str):
    """Rich quote for a single symbol, with pre/post market data.

    Used by the ticker cards. Rate-limit-friendly: the slow
    part (`.info`, ~1-2s per call) is cached 5 min, the price 60 s.
    """
    # Uppercase by convention; yfinance is case-sensitive for some symbols.
    dq = _ticker_quote(symbol.upper())
    if dq is None:
        raise HTTPException(404, f"Quote not available for {symbol!r}")
    payload = {**dq.__dict__}
    payload["intraday"] = [{"t": p.t, "y": p.y} for p in dq.intraday]
    return TickerQuoteOut(**payload)


@router.get("/ticker/{symbol}/history", response_model=TickerHistoryOut)
def ticker_history(
    symbol: str,
    range_: str = Query("1d", alias="range"),
):
    """Price bars behind the ticker card's expanded chart.

    `range` is one of PRICE_HISTORY_RANGES (1d/7d/30d/6m); each has its own
    bar size and cache lifetime.
    """
    key = range_.lower()
    if key not in PRICE_HISTORY_RANGES:
        raise HTTPException(
            400,
            f"Unknown range {range_!r}; expected one of "
            f"{', '.join(PRICE_HISTORY_RANGES)}",
        )
    sym = symbol.upper()
    points = fetch_price_history(sym, key)
    if not points:
        raise HTTPException(404, f"No {key} price history for {symbol!r}")

    # 1d quotes the move off yesterday's close, not off the opening bar —
    # anything else would disagree with the card's own day change. The
    # detailed quote is already cached by the card that opened this chart.
    baseline: Optional[float] = None
    baseline_label = "period open"
    last = points[-1].y
    if key == "1d":
        dq = _ticker_quote(sym)
        if dq and dq.previous_close:
            baseline = dq.previous_close
            baseline_label = "previous close"
            # The last bar can be an after-hours print; the day change is
            # the regular session's, as the card quotes it (the after-hours
            # move has its own line there).
            if dq.price:
                last = dq.price
    if baseline is None:
        baseline = points[0].y

    change = last - baseline
    return TickerHistoryOut(
        symbol=sym,
        range=key,
        interval=PRICE_HISTORY_RANGES[key][1],
        extended_hours=includes_extended_hours(key),
        baseline=round(baseline, 4),
        baseline_label=baseline_label,
        change=change,
        change_pct=change / baseline * 100 if baseline else 0.0,
        points=[IntradayPointOut(t=p.t, y=round(p.y, 4)) for p in points],
    )


# ------------------------------------------------------------------
# Intraday quotes
# ------------------------------------------------------------------
@router.get("/intraday", response_model=IntradayResponse)
def intraday(session: Session = Depends(get_session)):
    """Real-time intraday change per symbol / per account.

    Pulls current prices from Yahoo, compares to previous close (matches
    brokerage "Today's Gain/Loss" — includes overnight gap), and aggregates
    across positions. Symbols Yahoo can't quote (Fidelity's internal 529
    fund codes, proprietary mutual-fund codes) are excluded from the
    covered value, so the user sees both the intraday change and the
    dollar value that's NOT being tracked live.
    """
    # Archived accounts are out of every other total (/accounts, /networth),
    # but sync keeps refreshing their positions — skip them here too.
    positions = session.exec(
        select(PositionRow)
        .join(AccountRow, AccountRow.id == PositionRow.account_id)
        .where(AccountRow.archived == False)  # noqa: E712
    ).all()
    # Collect direct symbols to price (skip cash sweeps — SPAXX etc.
    # never move). For known mutual funds with an ETF proxy mapping
    # (see engine/fund_proxies.py), also fetch the proxy ETF in the
    # same batch — it'll stand in for the fund's intraday move because
    # 40 Act funds only NAV at 4pm ET.
    direct_symbols = {
        p.symbol for p in positions
        if p.symbol and not p.cash_equivalent
    }
    proxy_symbols = {proxy_for(s) for s in direct_symbols}
    proxy_symbols.discard(None)
    all_symbols = sorted(direct_symbols | proxy_symbols)
    quotes = fetch_quotes(all_symbols) if all_symbols else {}

    # Three independent aggregates:
    #   - `change`: intraday gain per Fidelity's "Today's Gain/Loss" —
    #      units × (live_price - previous_close), or units × fund NAV ×
    #      proxy_pct for mutual funds. Used for display.
    #   - `live_value`: current value per account — units × live_price
    #      for covered, units × fund NAV × (1+proxy_pct) for proxy-estimated
    #      mutual funds, units × stored price for uncovered and cash.
    #      Used for "what is this worth right now" totals. Avoids the
    #      `stored + change` double-count.
    #   - `estimated_value`: subset of live_value priced via proxy. Used
    #      so the UI can badge proxy-estimated tiles as "est.".
    # change_pct divides by the whole opening value (live_value − change),
    # cash and uncovered positions included, like the brokerage's Today's
    # Gain/Loss and /accounts-change — not by the priced positions alone.
    sym_out: dict[str, IntradaySymbolOut] = {}
    total_value_change = 0.0
    total_opening_value = 0.0
    total_covered = 0.0
    total_uncovered = 0.0
    total_estimated = 0.0
    total_live_value = 0.0
    per_account_covered: dict[int, float] = defaultdict(float)
    per_account_uncovered: dict[int, float] = defaultdict(float)
    per_account_estimated: dict[int, float] = defaultdict(float)
    per_account_change: dict[int, float] = defaultdict(float)
    per_account_opening: dict[int, float] = defaultdict(float)
    per_account_live: dict[int, float] = defaultdict(float)
    # Accounts with at least one position a quote or proxy priced — by id,
    # not by covered value: sync stores price 0 when SnapTrade sends none.
    live_priced: set[int] = set()

    for p in positions:
        stored_value = p.units * p.price
        # Cash sweeps are valued at stored ($1 × units); not covered by Yahoo.
        if p.cash_equivalent:
            per_account_live[p.account_id] += stored_value
            per_account_opening[p.account_id] += stored_value
            total_live_value += stored_value
            total_opening_value += stored_value
            continue

        # Mutual-fund → ETF proxy: 40 Act funds only NAV once a day, so
        # until today's NAV posts the proxy's percent change stands in for
        # the fund's move. It's applied to the fund's own latest Yahoo NAV
        # — SnapTrade's stored price runs a session or two behind it — and
        # only to a NAV older than the proxy's session. Once the NAV for
        # that session posts (~6pm ET) the fund quote already carries the
        # move, so the position is valued as covered below instead.
        proxy_sym = proxy_for(p.symbol)
        proxy_q = quotes.get(proxy_sym) if proxy_sym else None
        fund_q = quotes.get(p.symbol) if proxy_q is not None else None
        nav_current = (
            fund_q is not None and fund_q.as_of is not None
            and proxy_q.as_of is not None and fund_q.as_of >= proxy_q.as_of
        )
        if proxy_q is not None and not nav_current:
            pct = proxy_q.change_pct / 100.0
            base_price = fund_q.price if fund_q is not None else p.price
            opening_val = p.units * base_price
            contribution = opening_val * pct
            live_val = opening_val + contribution

            live_priced.add(p.account_id)
            per_account_live[p.account_id] += live_val
            per_account_estimated[p.account_id] += opening_val
            per_account_opening[p.account_id] += opening_val
            per_account_change[p.account_id] += contribution
            total_live_value += live_val
            total_estimated += opening_val
            total_opening_value += opening_val
            total_value_change += contribution

            prev = sym_out.get(p.symbol)
            if prev is None:
                sym_out[p.symbol] = IntradaySymbolOut(
                    symbol=p.symbol,
                    price=base_price,
                    open=base_price,
                    previous_close=base_price,
                    change=round(base_price * pct, 4),
                    change_pct=proxy_q.change_pct,
                    market_state=proxy_q.market_state,
                    value_change=round(contribution, 2),
                    proxy_symbol=proxy_sym,
                )
            else:
                prev.value_change = round(prev.value_change + contribution, 2)
            continue

        q = quotes.get(p.symbol) if p.symbol else None
        if q is None:
            # Uncovered — best guess is the stored value.
            per_account_live[p.account_id] += stored_value
            per_account_uncovered[p.account_id] += stored_value
            per_account_opening[p.account_id] += stored_value
            total_live_value += stored_value
            total_uncovered += stored_value
            total_opening_value += stored_value
            continue

        # Covered: live value from Yahoo's price, change from prev_close.
        live_val = p.units * q.price
        live_priced.add(p.account_id)
        per_account_live[p.account_id] += live_val
        total_live_value += live_val

        ref = q.previous_close if q.previous_close is not None else q.open
        opening_val = p.units * (ref if ref is not None else q.price)
        contribution = p.units * q.change

        total_covered += stored_value
        total_opening_value += opening_val
        total_value_change += contribution
        per_account_covered[p.account_id] += stored_value
        per_account_opening[p.account_id] += opening_val
        per_account_change[p.account_id] += contribution

        prev = sym_out.get(p.symbol)
        if prev is None:
            sym_out[p.symbol] = IntradaySymbolOut(
                symbol=q.symbol,
                price=q.price,
                open=q.open,
                previous_close=q.previous_close,
                change=round(q.change, 4),
                change_pct=q.change_pct,
                market_state=q.market_state,
                value_change=round(contribution, 2),
            )
        else:
            prev.value_change = round(prev.value_change + contribution, 2)

    # An account with nothing priced live (a 529's plan code, or every quote
    # missing) is worth its newest snapshot — the value /accounts-change,
    # the account rows and /growth show — not units × SnapTrade's stored
    # price, which can disagree with the synced balance and would leave the
    # live total off the rows' sum.
    unpriced_ids = [aid for aid in per_account_live if aid not in live_priced]
    for aid in unpriced_ids:
        snap = session.exec(
            select(SnapshotRow).where(SnapshotRow.account_id == aid)
            .order_by(SnapshotRow.snapshot_date.desc()).limit(1)
        ).first()
        if snap is None:
            continue
        delta = snap.total - per_account_live[aid]
        per_account_live[aid] += delta
        per_account_opening[aid] += delta
        total_live_value += delta
        total_opening_value += delta
        # The gap is the part nothing could price; cash stays as stored.
        if per_account_uncovered.get(aid, 0.0) > 0:
            per_account_uncovered[aid] += delta
            total_uncovered += delta

    accounts = {a.id: a for a in session.exec(select(AccountRow)).all()}
    # Build by_account for every account that has ANY positions (even
    # fully uncovered), so the frontend can read `live_value` uniformly.
    by_account = []
    account_ids = set(per_account_live.keys())
    for aid in account_ids:
        change = per_account_change.get(aid, 0.0)
        opening = per_account_opening.get(aid, 0.0)
        # Percentages go out unrounded: the UI rounds to 2 places, and a
        # 3-place pre-round turns -0.43537 into -0.435, shown as -0.43%.
        pct = (change / opening * 100) if opening > 0 else 0.0
        by_account.append(IntradayAccountOut(
            account_id=aid,
            account_name=accounts[aid].name if aid in accounts else f"Account {aid}",
            change=round(change, 2),
            change_pct=pct,
            covered_value=round(per_account_covered.get(aid, 0.0), 2),
            uncovered_value=round(per_account_uncovered.get(aid, 0.0), 2),
            estimated_value=round(per_account_estimated.get(aid, 0.0), 2),
            live_value=round(per_account_live[aid], 2),
        ))
    by_account.sort(key=lambda r: r.account_name)

    # Pick the most common market_state across covered symbols
    states: dict[str, int] = defaultdict(int)
    for s in sym_out.values():
        states[s.market_state or ""] += 1
    dominant = max(states, key=states.get) if states else ""

    total_pct = (total_value_change / total_opening_value * 100) if total_opening_value > 0 else 0.0

    # Which session do these "today" changes actually belong to? Yahoo
    # keeps serving (last close − previous close) on holidays and before
    # the open, silently replaying the prior session's move as "today".
    # last_trading_date() disambiguates: when it's behind the local date
    # there has been no pricing today, so the wall-clock market-state
    # inference is overridden to CLOSED and the frontend can label the
    # change with the session it belongs to instead of "today".
    # The quotes say it themselves (regularMarketTime): the lookup is
    # cached for ten minutes, so around the open it named yesterday for
    # prices of today, or today for prices of yesterday.
    session_d = None
    if sym_out:
        session_d = max(
            (q.as_of for q in quotes.values() if q.as_of is not None),
            default=None,
        ) or last_trading_date()
    priced_today = session_d is not None and session_d == today_local()
    if session_d is not None and not priced_today:
        dominant = "CLOSED"

    return IntradayResponse(
        total_change=round(total_value_change, 2),
        total_change_pct=total_pct,
        market_state=dominant,
        session_date=session_d,
        priced_today=priced_today,
        covered_value=round(total_covered, 2),
        uncovered_value=round(total_uncovered, 2),
        estimated_value=round(total_estimated, 2),
        live_value=round(total_live_value, 2),
        by_symbol=sorted(sym_out.values(), key=lambda s: abs(s.value_change), reverse=True),
        by_account=by_account,
    )


# ------------------------------------------------------------------
# Income forecast
# ------------------------------------------------------------------
@router.get("/income-forecast", response_model=IncomeForecastResponse)
def income_forecast(session: Session = Depends(get_session)):
    """Project next 12 months of dividend / interest income from history."""
    f = forecast_income(session)
    return IncomeForecastResponse(
        annual_total=f.annual_total,
        monthly_avg=f.monthly_avg,
        by_symbol=[SymbolIncomeOut(**s.__dict__) for s in f.by_symbol],
        by_month=[MonthlyProjectionOut(**m.__dict__) for m in f.by_month],
    )


# ------------------------------------------------------------------
# Manual assets
# ------------------------------------------------------------------
def _manual_asset_to_out(row: ManualAssetRow) -> ManualAssetOut:
    equity = row.value - (row.mortgage_balance or 0.0)
    pct = row.closing_cost_pct if row.closing_cost_pct is not None else 10.0
    # Selling costs scale with the sale price, not the equity: the haircut
    # comes off `value` and the loan is repaid in full out of what's left.
    net_equity = row.value * (1 - pct / 100.0) - (row.mortgage_balance or 0.0)
    return ManualAssetOut(
        id=row.id,
        created_at=row.created_at,
        name=row.name,
        type=row.type,
        value=row.value,
        as_of=row.as_of,
        notes=row.notes,
        source_url=row.source_url,
        mortgage_balance=row.mortgage_balance,
        closing_cost_pct=pct,
        last_refreshed_at=row.last_refreshed_at,
        equity=round(equity, 2),
        net_equity=round(net_equity, 2),
    )


@router.get("/manual-assets", response_model=list[ManualAssetOut])
def list_manual_assets(session: Session = Depends(get_session)):
    assets = session.exec(select(ManualAssetRow).order_by(ManualAssetRow.created_at.desc())).all()
    return [_manual_asset_to_out(a) for a in assets]


@router.post("/manual-assets", response_model=ManualAssetOut, status_code=201)
def create_manual_asset(
    data: ManualAssetIn, request: Request, key: WriteKey = None,
    session: Session = Depends(get_session),
):
    def write() -> ManualAssetOut:
        row = ManualAssetRow(**data.model_dump())
        session.add(row)
        session.flush()
        session.refresh(row)
        return _manual_asset_to_out(row)

    return write_once(session, request, key, write, ManualAssetRow.__tablename__)


@router.patch("/manual-assets/{asset_id}", response_model=ManualAssetOut)
def update_manual_asset(
    asset_id: int,
    data: ManualAssetUpdate,
    born: BornAt = None,
    session: Session = Depends(get_session),
):
    """Edit any subset of a manual asset's fields. Unset fields are left alone."""
    row = this_row(session.get(ManualAssetRow, asset_id), born, "Asset not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    session.add(row)
    session.commit()
    session.refresh(row)
    return _manual_asset_to_out(row)


@router.post("/manual-assets/{asset_id}/refresh", response_model=ManualAssetRefreshResponse)
def refresh_manual_asset(
    asset_id: int, born: BornAt = None, session: Session = Depends(get_session),
):
    row = this_row(session.get(ManualAssetRow, asset_id), born, "Asset not found")
    if not row.source_url:
        raise HTTPException(400, "Asset has no source_url to refresh from")
    if not is_zillow_url(row.source_url):
        raise HTTPException(400, "Only Zillow URLs are supported for auto-refresh")
    try:
        result = scrape_zillow_value(row.source_url)
    except ScrapeError as e:
        raise HTTPException(502, f"Scrape failed: {e}")

    prior = row.value
    # Sanity check: reject >50% single-refresh swings — those are almost
    # always parse errors, not real market moves.
    if prior > 0:
        ratio = result.value / prior
        if ratio < 0.5 or ratio > 2.0:
            raise HTTPException(
                502,
                f"Scraped value ${result.value:,.0f} differs from prior "
                f"${prior:,.0f} by {abs(1 - ratio) * 100:.0f}% — refusing to "
                "update. Re-check the URL or update the value manually.",
            )
    row.value = float(result.value)
    row.as_of = today_local()
    row.last_refreshed_at = datetime.utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)

    return ManualAssetRefreshResponse(
        id=row.id,
        prior_value=round(prior, 2),
        new_value=round(row.value, 2),
        source=result.source,
        last_refreshed_at=row.last_refreshed_at,
    )


@router.delete("/manual-assets/{asset_id}", status_code=204)
def delete_manual_asset(
    asset_id: int, request: Request, key: WriteKey = None, born: BornAt = None,
    session: Session = Depends(get_session),
):
    return erase_once(session, request, key, lambda: this_row(
        session.get(ManualAssetRow, asset_id), born, "Asset not found"))


# ------------------------------------------------------------------
# Data inventory + danger zone
# ------------------------------------------------------------------
# A nightly sync plus its retries; past this, bank/card data is stale.
SIMPLEFIN_STALE_HOURS = 36


@router.get("/stats", response_model=StatsResponse)
def stats(session: Session = Depends(get_session)):
    """Row counts + date range powering Settings → Data & history."""

    snap_count = session.exec(select(func.count(SnapshotRow.id))).one()
    earliest = session.exec(select(func.min(SnapshotRow.snapshot_date))).one()
    latest = session.exec(select(func.max(SnapshotRow.snapshot_date))).one()
    act_count = session.exec(select(func.count(ActivityRow.id))).one()
    sf_tx_count = session.exec(
        select(func.count(SimpleFINTransactionRow.id))
    ).one()
    acct_count = session.exec(select(func.count(AccountRow.id))).one()
    sf_acct_count = session.exec(
        select(func.count(SimpleFINAccountRow.id))
    ).one()
    asset_count = session.exec(select(func.count(ManualAssetRow.id))).one()
    last_synced = session.exec(select(func.max(AccountRow.last_synced))).one()
    # An account's last_synced moves only when a pull upserts it, so the
    # newest one is the last successful SimpleFIN sync.
    from ..db.models import SyncStatusRow
    sf_success = session.exec(select(func.max(SimpleFINAccountRow.last_synced))).one()
    sf_status = session.get(SyncStatusRow, "simplefin")
    sf_stale = False
    if sf_acct_count:
        if sf_success is None:
            sf_stale = True
        else:
            aware = sf_success if sf_success.tzinfo else sf_success.replace(tzinfo=timezone.utc)
            sf_stale = datetime.now(timezone.utc) - aware > timedelta(hours=SIMPLEFIN_STALE_HOURS)
    return StatsResponse(
        snapshot_count=snap_count or 0,
        earliest_snapshot=earliest,
        latest_snapshot=latest,
        activity_count=act_count or 0,
        simplefin_transaction_count=sf_tx_count or 0,
        account_count=acct_count or 0,
        simplefin_account_count=sf_acct_count or 0,
        manual_asset_count=asset_count or 0,
        last_synced=last_synced,
        simplefin_last_success=sf_success,
        simplefin_last_attempt=sf_status.attempted_at if sf_status else None,
        simplefin_last_attempt_label=sf_status.label if sf_status else None,
        simplefin_last_attempt_ok=sf_status.ok if sf_status else None,
        simplefin_last_error=sf_status.error if sf_status else None,
        simplefin_stale=sf_stale,
    )


@router.delete("/simplefin/data", response_model=SimpleFINWipeResponse)
def wipe_simplefin_data(session: Session = Depends(get_session)):
    """Delete ALL SimpleFIN accounts, transactions, and snapshots.

    Danger-zone action behind an explicit confirm in the UI. Brokerage
    data and subscription notes (user-authored) are untouched. The next
    SimpleFIN sync rebuilds from scratch.

    Cross-source pair ids (TXFR-…) on Fidelity activity rows are cleared
    too: their SimpleFIN counterparts are gone, and a stale pair id
    would block the re-pairing pass after the next sync.
    """
    with try_acquire(sync_lock) as acquired:
        if not acquired:
            raise HTTPException(
                409, "A sync or backfill is running; try again in a minute.",
            )
        tx = session.exec(select(SimpleFINTransactionRow)).all()
        snaps = session.exec(select(SimpleFINSnapshotRow)).all()
        accts = session.exec(select(SimpleFINAccountRow)).all()
        # Children first, with explicit flushes: these tables have no ORM
        # relationships, so SQLAlchemy won't order the deletes itself and
        # SQLite enforces the FKs immediately.
        for row in tx:
            session.delete(row)
        session.flush()
        for row in snaps:
            session.delete(row)
        session.flush()
        for row in accts:
            session.delete(row)
        # Orphaned cross-source pairs on the Fidelity side
        pairs_cleared = 0
        for row in session.exec(
            select(ActivityRow).where(
                ActivityRow.transfer_pair_id.is_not(None),  # type: ignore[union-attr]
                ActivityRow.transfer_pair_id.startswith("TXFR-"),  # type: ignore[union-attr]
            )
        ).all():
            row.transfer_pair_id = None
            session.add(row)
            pairs_cleared += 1
        session.commit()
        # Re-arm the one-time deep history sync and its pairing pass, or
        # every later sync pulls only 45–90 days and the history is gone.
        from pathlib import Path
        from ..db.session import DB_PATH
        for name in (SIMPLEFIN_DEEP_SYNC_MARKER, SIMPLEFIN_HISTORY_PAIRED_MARKER):
            try:
                Path(DB_PATH).with_name(name).unlink(missing_ok=True)
            except OSError:
                pass
    return SimpleFINWipeResponse(
        accounts_deleted=len(accts),
        transactions_deleted=len(tx),
        snapshots_deleted=len(snaps),
        cross_source_pairs_cleared=pairs_cleared,
    )
