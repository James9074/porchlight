"""Historical backfill: reconstruct end-of-day snapshots from activity history.

Algorithm:
  1. For each account, take current positions + cash as "today's state".
  2. Walk activities in reverse chronological order, applying each in reverse
     to reconstruct the prior-day state (units per symbol + cash balance).
  3. Build a per-symbol price timeline from activity prices + current price.
  4. For each day between the first activity and today, compute value using
     the prevailing state and linearly interpolating the price of each symbol
     between its known price points.

Caveats:
  - A brokerage shares only part of its activity history with SnapTrade. We
    can only cover that range forward.
  - Prices between activity dates are linearly interpolated (rough but
    defensible; actual daily closes aren't available via SnapTrade).
  - If an activity's amount/units is None, we skip the rewind for that field
    (and log it). Missing activity data produces state drift that surfaces as
    small discrepancies in early days.
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

# Days before a reconcile window whose stored snapshots vet the anchor
# (see `max_boundary_jump`). Reconcile's closes are padded by a week, so
# these always forward-fill from a real close.
BOUNDARY_CHECK_DAYS = 3

# How far a full rebuild's rewound value may sit from a recently stored day
# and still count as agreeing (also at least $500). A day's market move is
# well inside it; money the activity feed hasn't delivered usually isn't.
ANCHOR_TOLERANCE = 0.05


@dataclass
class BackfillResult:
    accounts_processed: int = 0
    snapshots_written: int = 0
    earliest_date: Optional[date] = None
    latest_date: Optional[date] = None
    warnings: list[str] = field(default_factory=list)


def _close_on(symbol: str, d: date, closes: dict[str, list[tuple[date, float]]]) -> Optional[float]:
    """Real market close for `symbol` on `d`, forward-filled.

    Weekends and holidays get the most recent prior session's close —
    matching how a brokerage displays balances on non-trading days.
    Returns None when the symbol has no close data at or before `d`
    (caller falls back to activity-price interpolation).
    """
    pts = closes.get(symbol)
    if not pts:
        return None
    best: Optional[float] = None
    for pd, pv in pts:
        if pd <= d:
            best = pv
        else:
            break
    return best


def _price_on(symbol: str, d: date, prices: dict[str, list[tuple[date, float]]]) -> float:
    """Linearly interpolate the price of `symbol` on date `d`.

    Falls back to the nearest known price if `d` is outside the range.
    """
    pts = prices.get(symbol, [])
    if not pts:
        return 0.0
    # Binary search would be cleaner; linear is fine for our size.
    before: Optional[tuple[date, float]] = None
    after: Optional[tuple[date, float]] = None
    for p in pts:
        if p[0] <= d:
            before = p
        if p[0] > d and after is None:
            after = p
    if before is None:
        return pts[0][1]
    if after is None:
        return before[1]
    if after[0] == before[0]:
        return before[1]
    span = (after[0] - before[0]).days
    frac = (d - before[0]).days / span if span else 0
    return before[1] + (after[1] - before[1]) * frac


def backfill_historical(
    session,
    start_date: Optional[date] = None,
    market_closes: Optional[dict[str, list[tuple[date, float]]]] = None,
    include_today: bool = False,
    only_account_ids: Optional[set[int]] = None,
    fill_missing_only_ids: Optional[set[int]] = None,
    max_boundary_jump: Optional[float] = None,
    anchor_days: Optional[int] = None,
) -> BackfillResult:
    """Reconstruct SnapshotRows from the first known activity date through today.

    `market_closes` ({symbol: [(date, close), ...]}) overlays REAL daily
    closes on top of the activity-price interpolation — symbols present
    there get valued at the actual market close of each day (forward-
    filled over weekends/holidays), which makes the reconstructed series
    match the brokerage's day-by-day history instead of drifting between
    sparse activity price points.

    `start_date` limits which snapshot rows are (re)written — the
    activity rewind still walks the full history so state is exact.

    `include_today` also rewrites today's row from the rewound state +
    closes. Off by default: the plain backfill path keeps today's
    live-synced snapshot untouched.

    `only_account_ids` restricts processing to specific accounts — the
    reconcile path uses it to leave accounts whose symbols Yahoo can't
    price untouched (their sync-time snapshots are the best data
    available; rewriting them with interpolation would be a downgrade).

    `fill_missing_only_ids` processes those accounts insert-only: days
    that already have a snapshot are kept, only gap days get the
    reconstructed (possibly interpolated) value. The manual full backfill
    passes the accounts `close_coverage` can't price, for the same reason.

    `max_boundary_jump` (a fraction, with `start_date`) guards a windowed
    rewrite against a bad anchor. The same rewind is valued on the
    `BOUNDARY_CHECK_DAYS` days before the window, which this run would not
    otherwise touch, and compared like-for-like with their stored
    snapshots (so activity on those days needs no special case). If no
    stored day agrees within that fraction (and $500), the account is
    skipped this run. Example: a positions read where a BUY's shares
    already show but the sweep's cash debit hasn't landed — the rewind
    adds the BUY back to cash that never left, inflating every day of the
    window, and the window's first day is never rewritten again. When an
    older day agrees, the anchor is sound and the disagreeing days after
    it (the edge a bad earlier run left behind) are rewritten too.

    `anchor_days` vets a full rebuild (no `start_date`) the same way
    against the stored days in the last `anchor_days`: if none agrees, the
    account is skipped with a warning and nothing of it is written.
    """
    from sqlmodel import select
    from ..db.models import AccountRow, PositionRow, ActivityRow, SnapshotRow
    from ..util.time import today_local

    result = BackfillResult()
    accounts = session.exec(select(AccountRow)).all()
    if only_account_ids is not None:
        accounts = [a for a in accounts if a.id in only_account_ids]
    today = today_local()
    closes = market_closes or {}

    for account in accounts:
        positions = session.exec(
            select(PositionRow).where(PositionRow.account_id == account.id)
        ).all()
        activities = session.exec(
            select(ActivityRow).where(ActivityRow.account_id == account.id)
            .order_by(ActivityRow.trade_date.desc())
        ).all()
        if not activities:
            result.warnings.append(f"{account.name}: no activities, skipped")
            continue

        # Build a per-symbol price timeline.
        # (date, price) in ascending order. Current price pinned at today.
        prices: dict[str, list[tuple[date, float]]] = defaultdict(list)
        for a in reversed(activities):
            if a.symbol and a.price is not None and a.price > 0:
                prices[a.symbol].append((a.trade_date, a.price))
        for p in positions:
            if p.price > 0:
                prices[p.symbol].append((today, p.price))
        # Sort each per-symbol price list
        for k in list(prices.keys()):
            prices[k].sort(key=lambda pt: pt[0])
            # Dedupe same-day multiple prices (keep last)
            seen: dict[date, float] = {}
            for d, v in prices[k]:
                seen[d] = v
            prices[k] = sorted(seen.items(), key=lambda pt: pt[0])

        # Categories (for bucketing historical value into cash/equity/bond/other).
        # Start from current positions, then extend with any symbol that appears
        # in activity history — so a stock sold off years ago still gets its
        # real category when we reconstruct old allocations. We can't recover
        # the original category from the activity row (SnapTrade doesn't include
        # one), so we fall back to a conservative "equity" default for anything
        # with a symbol and a BUY/SELL trail; that beats dumping everything
        # into "other".
        categories: dict[str, str] = {p.symbol: p.category or "other" for p in positions}
        for a in activities:
            if a.symbol and a.symbol not in categories:
                t = (a.type or "").upper()
                # BUY/SELL/REI imply a tradeable position — assume equity unless
                # the current position cluster tells us otherwise. Heuristic:
                # equity accounts rarely hold bonds, so default to equity.
                if t in ("BUY", "SELL", "REI", "REINVEST", "DIVIDEND_REINVEST", "TRANSFER"):
                    categories[a.symbol] = "equity"

        # Starting state = today's state (live units + cash)
        units_by_symbol: dict[str, float] = {}
        cash_balance = 0.0
        cash_eq_symbols: set[str] = set()
        for p in positions:
            if p.cash_equivalent or (categories.get(p.symbol) == "cash"):
                cash_balance += p.units * p.price
                cash_eq_symbols.add(p.symbol)
            else:
                units_by_symbol[p.symbol] = units_by_symbol.get(p.symbol, 0.0) + p.units
        has_cash_position = cash_balance > 0.0
        # Position symbols — used to decide whether a TRANSFER's symbol
        # refers to an actual held position (genuine in-kind transfer) or
        # a plan-internal asset code (a 401(k) feed's four digits) that
        # doesn't map to anything we track. Alien symbols get routed to
        # the cash path so the deficit-reroute below can synthesize the
        # missing BUY.
        position_syms = {p.symbol for p in positions}
        # For accounts with a single non-cash holding (typical 401(k) with
        # one target-date fund), we can route cash deficits into equity
        # when a contribution's matching BUY is missing from the activity
        # feed — see the reroute below.
        primary_equity_sym: Optional[str] = None
        non_cash_positions = [p for p in positions if not p.cash_equivalent]
        if len(non_cash_positions) == 1:
            primary_equity_sym = non_cash_positions[0].symbol

        # State checkpoints. A checkpoint (D, state) is valid from D forward
        # until the next later checkpoint. We record two per activity-date D:
        #   - (D, end-of-day D state) — covers days [D, next_later_D - 1]
        #   - (D-1, end-of-day (D-1) state) — covers days up to D-1
        # This avoids the gap that otherwise swallows days between activities.
        checkpoints: list[tuple[date, dict[str, float], float]] = [
            (today, dict(units_by_symbol), cash_balance)
        ]
        prev_date_processed: Optional[date] = None

        # Rewind each activity; the state snapshot at (activity.date - 1) is
        # the "before this activity" state.
        for a in activities:  # descending
            t = (a.type or "").upper()
            amt = a.amount if a.amount is not None else 0.0
            units = a.units if a.units is not None else 0.0
            sym = a.symbol

            # Crossing into a new (earlier) activity date in the reverse walk —
            # record a checkpoint at a.trade_date using the current (pre-rewind)
            # state, which reflects all activities on that date applied.
            if prev_date_processed != a.trade_date:
                checkpoints.append((a.trade_date, dict(units_by_symbol), cash_balance))
                prev_date_processed = a.trade_date

            # BUY/SELL/REI of a cash-equivalent symbol (SPAXX, money
            # market) is just a transfer between cash buckets — the
            # user's total cash is unchanged. Our cash_balance already
            # rolls cash + cash-equivalent-positions into one number, so
            # skip the cash_balance change for cash-eq BUYs/SELLs. The
            # units_by_symbol[sym] tracking is a no-op either way
            # because cash-equivalent symbols are filtered out of the
            # snapshot loop.
            #
            # Without this guard, a CONTRIBUTION + BUY SPAXX pair
            # (Fidelity's typical rollover-into-sweep pattern) would
            # cancel out, and the cash sitting in SPAXX would vanish from
            # every day after the rollover.
            is_cash_eq_sym = sym in cash_eq_symbols if sym else False
            if t == "BUY" and sym:
                units_by_symbol[sym] = units_by_symbol.get(sym, 0.0) - abs(units)
                if not is_cash_eq_sym:
                    cash_balance -= amt  # BUY amt is negative → add cash back
            elif t == "SELL" and sym:
                units_by_symbol[sym] = units_by_symbol.get(sym, 0.0) + abs(units)
                if not is_cash_eq_sym:
                    cash_balance -= amt  # SELL amt is positive → subtract cash
            elif t in ("REI", "REINVEST", "DIVIDEND_REINVEST") and sym:
                # Shares were added via reinvested dividend; rewind by removing them.
                # Cash change is typically 0 (matched by a DIVIDEND entry).
                units_by_symbol[sym] = units_by_symbol.get(sym, 0.0) - abs(units)
                if not is_cash_eq_sym:
                    cash_balance -= amt
            elif t in ("DIVIDEND", "INTEREST", "CAPITAL_GAIN",
                       "QUALIFIED_DIVIDEND", "DISTRIBUTION"):
                cash_balance -= amt  # amt positive (income)
            elif t in ("CONTRIBUTION", "DEPOSIT", "TRANSFER_IN"):
                cash_balance -= amt
            elif t in ("WITHDRAWAL", "TRANSFER_OUT", "IRA_DISTRIBUTION", "MRD"):
                cash_balance -= amt  # amt negative
            elif (
                t == "TRANSFER" and sym and abs(units) > 0
                and sym not in cash_eq_symbols
                and sym in position_syms
            ):
                # Genuine in-kind share transfer of a held position —
                # remove units on rewind; the amount field is market value
                # at transfer, not a separate cash leg.
                units_by_symbol[sym] = units_by_symbol.get(sym, 0.0) - abs(units) * (1 if amt > 0 else -1)
            elif t in ("JOURNALED", "JOURNAL", "TRANSFER"):
                cash_balance -= amt  # signed
            elif t in ("FEE", "EXPENSE", "MARGIN_INTEREST_CHARGED"):
                cash_balance -= amt  # negative
            elif t == "OPTIONEXPIRATION":
                pass  # no unit/cash delta; option expired
            else:
                # Unknown activity type — default: rewind any cash amount
                cash_balance -= amt

            # Retirement-account contributions often don't have a
            # corresponding BUY activity in the feed — the plan sweeps the
            # cash straight into the participant's chosen fund. Walking
            # backwards, the CONTRIBUTION rewind subtracts cash but we never
            # see the matching equity-reduction, so cash drifts deeply
            # negative and equity units are frozen at today's level. For
            # single-holding accounts (typical target-date 401(k)), route
            # the cash deficit into equity-units at that day's price — this
            # is effectively "synthesizing the missing BUY".
            if (
                not has_cash_position
                and cash_balance < -1e-6
                and primary_equity_sym is not None
            ):
                # Real close first so synthesized units use the same price
                # basis the day-walk values them at.
                price = _close_on(primary_equity_sym, a.trade_date, closes)
                if price is None:
                    price = _price_on(primary_equity_sym, a.trade_date, prices)
                if price > 0:
                    units_to_remove = -cash_balance / price
                    units_by_symbol[primary_equity_sym] = (
                        units_by_symbol.get(primary_equity_sym, 0.0) - units_to_remove
                    )
                    cash_balance = 0.0

            # State AFTER rewinding this activity = state as of prior day
            checkpoint_date = a.trade_date - timedelta(days=1)
            checkpoints.append((checkpoint_date, dict(units_by_symbol), cash_balance))

        # Normalize: sort ascending, collapse duplicates (keep latest)
        checkpoints.sort(key=lambda c: c[0])
        by_start: dict[date, tuple[dict[str, float], float]] = {}
        for d, u, c in checkpoints:
            by_start[d] = (u, c)
        sorted_ckpts = sorted(by_start.items(), key=lambda kv: kv[0])

        earliest = sorted_ckpts[0][0]
        if result.earliest_date is None or earliest < result.earliest_date:
            result.earliest_date = earliest
        if result.latest_date is None or today > result.latest_date:
            result.latest_date = today

        def state_on(d: date) -> tuple[dict[str, float], float]:
            """Latest checkpoint with start_date <= d."""
            # Binary search: checkpoints are sorted ascending by date
            lo, hi = 0, len(sorted_ckpts) - 1
            best = sorted_ckpts[0]
            while lo <= hi:
                mid = (lo + hi) // 2
                if sorted_ckpts[mid][0] <= d:
                    best = sorted_ckpts[mid]
                    lo = mid + 1
                else:
                    hi = mid - 1
            return best[1]

        # Walk each day through YESTERDAY (not today) unless include_today.
        # Today's snapshot normally comes from the live sync with real
        # current prices; overwriting it with linearly-interpolated backfill
        # prices would produce apparent "daily jumps" on accounts whose
        # prices were last sampled long ago. (With real market closes the
        # reconcile path CAN safely rewrite today — see include_today.)
        warned_negative = False

        def value_on(d: date) -> tuple[float, float, float, float, float]:
            """(total, cash, equity, bond, other) of the rewound state on `d`."""
            nonlocal warned_negative
            units_map, cash = state_on(d)
            equity_val = 0.0
            bond_val = 0.0
            other_val = 0.0
            for sym, u in units_map.items():
                # Cash sweeps (SPAXX etc.) are tracked via `cash_balance`.
                # Some activity feeds also report them as in-kind transfers
                # with explicit units — if those leaked into `units_map`,
                # they'd double-count (here + in cash_balance) or drive
                # `other` deeply negative. Skip them outright.
                if sym in cash_eq_symbols:
                    continue
                # SnapTrade's activity history only reaches back so far;
                # rewinding a BUY whose matching SELL is off-window
                # can drive units negative. Clamp to zero so historical value
                # never goes negative; warn once per account so the drift
                # surfaces to the user.
                if u < -1e-6 and not warned_negative:
                    result.warnings.append(
                        f"{account.name}: truncated activity history produced "
                        f"negative units for {sym}; clamping to 0. Earlier "
                        "daily values may be slightly understated."
                    )
                    warned_negative = True
                u = max(u, 0.0)
                if u < 1e-9:
                    continue
                cat = categories.get(sym, "other")
                # Real market close first; interpolated activity prices are
                # the fallback for symbols Yahoo can't price (529 plan codes,
                # proprietary fund tickers).
                px = _close_on(sym, d, closes)
                if px is None:
                    px = _price_on(sym, d, prices)
                value = u * px
                if cat == "equity":
                    equity_val += value
                elif cat == "bond":
                    bond_val += value
                else:
                    other_val += value
            total = cash + equity_val + bond_val + other_val
            return total, cash, equity_val, bond_val, other_val

        written_for_account = 0
        skipped_jump = False
        # A full rebuild has no untouched day before it to vet the anchor, so
        # the last week's stored days do it: today's positions minus the
        # activity since should land on them. A deposit the activity feed
        # hasn't delivered yet doesn't, and rewinding past it would add it to
        # every earlier day. Any one day
        # agreeing is enough, so a rebuild can still repair bad history.
        if anchor_days and start_date is None:
            recent = session.exec(
                select(SnapshotRow).where(
                    SnapshotRow.account_id == account.id,
                    SnapshotRow.snapshot_date >= today - timedelta(days=anchor_days),
                    SnapshotRow.snapshot_date < today,
                    SnapshotRow.snapshot_date >= earliest,
                )
            ).all()
            if recent and not any(
                abs(value_on(r.snapshot_date)[0] - r.total)
                <= max(500.0, ANCHOR_TOLERANCE * abs(r.total))
                for r in recent
            ):
                newest = max(recent, key=lambda r: r.snapshot_date)
                result.warnings.append(
                    f"{account.name}: skipped — its balance now, less the activity since, "
                    f"gives {value_on(newest.snapshot_date)[0]:,.0f} on "
                    f"{newest.snapshot_date.isoformat()} but {newest.total:,.0f} was recorded; "
                    "the activity feed is probably a day behind, so try after the next sync"
                )
                continue

        d = earliest if start_date is None else max(earliest, start_date)
        first_day = d
        guard = max_boundary_jump is not None and start_date is not None
        if guard:
            d = max(earliest, first_day - timedelta(days=BOUNDARY_CHECK_DAYS))
        # (stored row, total, cash, equity, bond, other) per checked day.
        pre_window: list[tuple] = []
        last_write = today if include_today else today - timedelta(days=1)
        while d <= last_write:
            total, cash, equity_val, bond_val, other_val = value_on(d)

            if d < first_day:
                stored = session.exec(
                    select(SnapshotRow).where(
                        SnapshotRow.snapshot_date == d,
                        SnapshotRow.account_id == account.id,
                    )
                ).first()
                if stored is not None:
                    pre_window.append((stored, total, cash, equity_val, bond_val, other_val))
                d += timedelta(days=1)
                continue
            if guard and d == first_day and pre_window:
                agrees = [
                    i for i, (row, t, *_) in enumerate(pre_window)
                    if abs(t - row.total) <= max(500.0, max_boundary_jump * abs(row.total))
                ]
                if not agrees:
                    row, t = pre_window[-1][:2]
                    result.warnings.append(
                        f"{account.name}: skipped — rewound {row.snapshot_date.isoformat()} "
                        f"total {t:,.2f} disagrees with its stored {row.total:,.2f} "
                        "(and so do the days before it); positions/cash likely "
                        "mid-settlement — keeping existing snapshots"
                    )
                    skipped_jump = True
                    break
                for row, t, c, e, b, o in pre_window[agrees[-1] + 1:]:
                    row.total, row.cash, row.equity, row.bond, row.other = t, c, e, b, o
                    session.add(row)
                    written_for_account += 1

            existing = session.exec(
                select(SnapshotRow).where(
                    SnapshotRow.snapshot_date == d,
                    SnapshotRow.account_id == account.id,
                )
            ).first()
            if existing and fill_missing_only_ids and account.id in fill_missing_only_ids:
                d += timedelta(days=1)
                continue
            if existing:
                existing.total = total
                existing.cash = cash
                existing.equity = equity_val
                existing.bond = bond_val
                existing.other = other_val
                session.add(existing)
            else:
                session.add(SnapshotRow(
                    snapshot_date=d, account_id=account.id,
                    total=total, cash=cash,
                    equity=equity_val, bond=bond_val, other=other_val,
                ))
            written_for_account += 1
            d += timedelta(days=1)

        if skipped_jump:
            continue
        result.accounts_processed += 1
        result.snapshots_written += written_for_account

        # Commit per-account to avoid holding a giant transaction
        session.commit()

    return result


def close_coverage(session, closes: dict) -> tuple[set[int], dict]:
    """Split accounts that hold positions by whether EVERY non-cash
    position symbol has a non-empty series in `closes`.

    Mirrors the backfill's own cash test: cash_equivalent OR category
    'cash' (unflagged money-market funds) are valued from the cash rewind
    and never need closes. Accounts with no positions are in neither set.
    Returns (covered_ids, {uncovered id: (name, [missing symbols])}).
    """
    from sqlmodel import select
    from ..db.models import AccountRow, PositionRow

    by_account: dict[int, list] = defaultdict(list)
    for p in session.exec(select(PositionRow)).all():
        by_account[p.account_id].append(p)
    covered: set[int] = set()
    uncovered: dict[int, tuple[str, list[str]]] = {}
    for a in session.exec(select(AccountRow)).all():
        held = by_account.get(a.id, [])
        if not held:
            continue
        noncash = [
            p for p in held
            if p.symbol and not p.cash_equivalent and (p.category or "") != "cash"
        ]
        missing = sorted({p.symbol for p in noncash if not closes.get(p.symbol)})
        if missing:
            uncovered[a.id] = (a.name, missing)
        else:
            covered.add(a.id)
    return covered, uncovered


def reconcile_recent_snapshots(session, days: int = 14, closes_fetcher=None) -> BackfillResult:
    """Rewrite the last `days` of snapshots using real market closes.

    Sync-time snapshots carry SnapTrade's cached balance, which lags the
    brokerage by 1-2 days (the 06:00 UTC cron reads a balance SnapTrade
    last refreshed the previous morning, which itself reflects an even
    earlier close). Rewinding activities and revaluing each recent day
    at the actual market close (forward-filled over weekends/holidays)
    makes the app's recent history line up with what Fidelity shows
    day-by-day. Runs after every daily sync; converges as late-arriving
    activities land because each run rewrites the whole window.

    Safety gates — this must never make history WORSE than the sync
    snapshots it replaces:
      - When the closes fetch returns nothing (Yahoo outage, no
        priceable symbols) the reconcile is skipped outright.
      - Per account: only rewritten when EVERY non-cash position symbol
        has real closes. An account holding a plan-internal fund code
        (a 529's NH… symbol) keeps its sync-time balances instead of
        getting interpolated guesses.
      - Accounts with no positions at all are skipped (a rewind from an
        empty state would zero their recent history).

    `closes_fetcher` is injectable for tests — same signature as
    quotes.fetch_daily_closes.
    """
    from sqlmodel import select
    from ..db.models import ActivityRow, PositionRow
    from ..util.time import today_local
    from .quotes import fetch_daily_closes

    fetcher = closes_fetcher or fetch_daily_closes
    today = today_local()
    start = today - timedelta(days=days)

    positions = session.exec(select(PositionRow)).all()
    # Fetch closes for current holdings AND anything traded inside the
    # window — a position fully sold last week still needs pricing for
    # the days it was held. (Sold symbols missing from Yahoo degrade to
    # interpolation from their own trade prices, which is fine.)
    pos_syms = {p.symbol for p in positions if p.symbol and not p.cash_equivalent}
    cash_syms = {p.symbol for p in positions if p.symbol and p.cash_equivalent}
    recent_acts = session.exec(
        select(ActivityRow).where(ActivityRow.trade_date >= start - timedelta(days=7))
    ).all()
    act_syms = {a.symbol for a in recent_acts if a.symbol} - cash_syms
    symbols = sorted(pos_syms | act_syms)

    # A week of padding so day one of the window still has a prior
    # session's close to forward-fill from.
    raw_closes = fetcher(symbols, start - timedelta(days=7), today) if symbols else {}
    # Freshness gate: a series whose data ends mid-window (delisting,
    # Yahoo pipeline lag, partial rate-limited response) would forward-
    # fill one stale close over days of real sync balances. Only series
    # with a close within the last week (longest normal market gap is a
    # long weekend + holiday) count as coverage.
    closes = {
        s: pts for s, pts in raw_closes.items()
        if pts and (today - pts[-1][0]).days <= 7
    }
    if not closes:
        result = BackfillResult()
        result.warnings.append(
            "reconcile skipped: no fresh market closes available (Yahoo "
            "outage or no priceable symbols); sync snapshots left untouched"
        )
        return result

    covered_ids, uncovered = close_coverage(session, closes)
    result_warn: list[str] = [
        f"{name}: skipped reconcile — no fresh market closes for "
        f"{', '.join(missing)}; keeping sync snapshots"
        for name, missing in uncovered.values()
    ]

    if not covered_ids:
        result = BackfillResult()
        result.warnings.extend(result_warn)
        return result

    result = backfill_historical(
        session, start_date=start, market_closes=closes,
        include_today=True, only_account_ids=covered_ids,
        max_boundary_jump=0.05,
    )
    result.warnings.extend(result_warn)
    return result
