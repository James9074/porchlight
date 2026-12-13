"""Recurring bills forecast — predict the next 30 days of regularly-
scheduled outflows.

Detects recurring charges across BOTH Fidelity withdrawals (mortgage,
taxes, autopay-to-credit-cards-not-tracked, etc.) AND SimpleFIN
transactions (utilities, subscriptions). For each recurring pattern,
predicts the next charge date by mode of day-of-month and the next
amount by the latest charge of a fixed-price plan, else the median.

Shares merchant-token + amount-cluster machinery with
`engine.subscriptions` so the two features stay in sync.
"""
from __future__ import annotations
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from .subscriptions import (
    _MERCHANT_STOP, _strip_locations, _amount_clusters, _classify_cadence,
    _canonical_merchant_key, _paypal_merchant,
)

# Reuse the cadence classifier and amount clustering — both features
# need "find recurring charges" with the same definition of "recurring."


# Lowest and highest charge of one of a merchant's plans; None = any amount.
_Band = tuple[Optional[float], Optional[float]]


@dataclass
class UpcomingBill:
    merchant_label: str
    predicted_date: date
    predicted_amount: float
    amount_min: float
    amount_max: float
    amount_varies: bool
    source: str           # 'fidelity' | 'simplefin_bank' | 'simplefin_cc'
    confidence: str       # 'high' | 'medium' | 'low'
    cadence: str          # 'monthly' | 'quarterly' | 'annual' | 'weekly'
    last_actual_date: date
    last_actual_amount: float
    count_of_observations: int
    # What tells this bill's charges from others (see `EndedBillRow`).
    merchant_key: str
    charge_min: Optional[float]
    charge_max: Optional[float]
    # True when predicted_date has passed (within the grace window)
    # without a matching charge posting yet.
    overdue: bool = False


_FIDELITY_OUTFLOW_TYPES = {"WITHDRAWAL", "TRANSFER", "TRANSFER_OUT"}


def _merchant_key_for_activity(act) -> Optional[str]:
    """Group Fidelity activities by description tokens. The Fidelity
    side has no payee field so we work entirely from `description`.
    """
    desc = (act.description or "").lower()
    if not desc:
        return None
    # Strip Fidelity boilerplate — "DIRECT DEBIT", "DIRECT DEPOSIT" prefix.
    desc = re.sub(r"^direct\s+(debit|deposit)\s+", "", desc)
    tokens = [t for t in re.findall(r"[a-zA-Z]{4,}", desc) if t not in _MERCHANT_STOP]
    if not tokens:
        return None
    return "_".join(tokens[:3])


def _merchant_key_for_simplefin(row) -> Optional[str]:
    """Mirror `subscriptions._canonical_merchant_key` so the two
    features group SimpleFIN rows the same way."""
    payee = _strip_locations(row.payee or "")
    if payee == "paypal":
        return _canonical_merchant_key(row)
    if payee:
        return payee
    desc = (row.description or "").lower()
    tokens = [t for t in re.findall(r"[a-zA-Z]{4,}", desc) if t not in _MERCHANT_STOP]
    if not tokens:
        return None
    return "_".join(tokens[:3])


def _simplefin_source(kind: Optional[str]) -> str:
    """A bill's `source` by the kind of account it is charged to."""
    return "simplefin_cc" if kind == "credit_card" else f"simplefin_{kind or 'bank'}"


def _same_plan(a: _Band, b: _Band) -> bool:
    return None in a or None in b or (a[0] <= b[1] and b[0] <= a[1])


def _is_bill(e, key: str, source: str, band: _Band) -> bool:
    """`e` (an `EndedBillRow`) is the bill with such charges."""
    return (e.merchant_key, e.source) == (key, source) and _same_plan(
        (e.charge_min, e.charge_max), band)


def subscription_ended(session, subs: list, rows: list) -> list:
    """Those of `subs` (from `detect_subscriptions(rows)`) whose bill was
    marked as ended and has not charged twice since."""
    from sqlmodel import select
    from ..db.models import EndedBillRow, SimpleFINAccountRow
    marks = session.exec(select(EndedBillRow)).all()
    if not marks:
        return []
    by_id = {r.id: r for r in rows}
    kinds = dict(session.exec(
        select(SimpleFINAccountRow.id, SimpleFINAccountRow.kind)).all())
    out = []
    for s in subs:
        charges = [by_id[i] for i in s.sample_transaction_ids]
        last = charges[-1]
        amount = round(abs(last.amount or 0), 2)
        ended_on = max((e.ended_on for e in marks if _is_bill(
            e, _merchant_key_for_simplefin(last) or "",
            _simplefin_source(kinds.get(last.account_id)), (amount, amount),
        )), default=None)
        if ended_on and len({c.posted.date() for c in charges
                             if c.posted.date() > ended_on}) < 2:
            out.append(s)
    return out


def _modal_day_of_month(observations: list[date]) -> int:
    """Return the most-common day-of-month, weighting the recent half
    of observations 2× so cadence drift (Citi 5th → 8th) catches up."""
    if not observations:
        return 1
    sorted_obs = sorted(observations)
    half = max(1, len(sorted_obs) // 2)
    older = sorted_obs[:-half]
    recent = sorted_obs[-half:]
    counter: Counter[int] = Counter()
    for d in older:
        counter[d.day] += 1
    for d in recent:
        counter[d.day] += 2
    return counter.most_common(1)[0][0]


# Nominal cycle length per cadence, in days.
_CYCLE_DAYS = {"weekly": 7, "monthly": 30, "quarterly": 91, "annual": 365}

# A predicted charge that hasn't posted yet stays listed (as overdue)
# this many days past its date — SimpleFIN/Fidelity posting lag, or a
# payment made a few days late — before the forecast rolls on to the
# next cycle. Capped at half a cycle so weekly bills don't overlap.
_LATE_GRACE_DAYS = 5


# A monthly payment up to this many days after its usual day counts as
# that month's (late) payment; later than that, it's read as next
# month's paid early.
_MAX_LATE_DAYS = 20

# A monthly charge more than this many days off the modal day-of-month
# is a one-off under the same merchant (an Uber trip beside Uber One),
# not the plan's price.
_ON_DAY_DAYS = 3


def _predicted_amount(obs: list[tuple[date, float]], cadence: str, dom: int) -> float:
    """Next bill's amount from date-sorted `(date, amount)` charges.

    A fixed-price plan (half its consecutive charges repeat to the cent,
    or the last two do) bills its latest price (an internet plan that went
    from $60 to $70). Anything else (utilities) gets the median, which
    a single month's bill can't swing. Off-day monthly charges are
    one-offs and never set the price.
    """
    amounts = [a for _, a in obs]
    if cadence == "monthly":
        def off_day(d: date) -> int:
            return min(abs((d - _dom_date(y, m, dom)).days) for y, m in (
                (d.year, d.month),
                (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1),
                (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1),
            ))
        on_day = [a for d, a in obs if off_day(d) <= _ON_DAY_DAYS] or amounts
    else:
        on_day = amounts
    repeats = sum(1 for a, b in zip(on_day, on_day[1:]) if a == b)
    if len(on_day) >= 2 and (on_day[-1] == on_day[-2]
                             or 2 * repeats >= len(on_day) - 1):
        return on_day[-1]
    return statistics.median(amounts)


def _gone_quiet(last: date, cadence: str, today: date) -> bool:
    """No charge for ~1.5 cycles means it's been cancelled (mirrors
    subscriptions' recent_active window). The +7 days keeps weekly bills
    alive through posting lag."""
    cycle = _CYCLE_DAYS.get(cadence, 0)
    return (today - last).days > max(1.5 * cycle, cycle + 7)


def _grace_days(cadence: str) -> int:
    return min(_LATE_GRACE_DAYS, _CYCLE_DAYS.get(cadence, 0) // 2)


def _dom_date(y: int, m: int, dom: int) -> date:
    """`date(y, m, dom)`, clamped to the month's last day (31st in a
    30-day month)."""
    try:
        return date(y, m, dom)
    except ValueError:
        next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)
        return date(next_y, next_m, 1) - timedelta(days=1)


def _next_cycle(d: date, cadence: str, dom: int) -> date:
    """The occurrence one cycle after `d` (monthly keeps the modal
    day-of-month)."""
    if cadence == "monthly":
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        return _dom_date(y, m, dom)
    return d + timedelta(days=_CYCLE_DAYS[cadence])


def _predict_next_date(
    observations: list[date], cadence: str, today: date,
) -> Optional[date]:
    """Predict the next charge date: the first cycle after the last
    observation that isn't more than the grace window in the past.

    For monthly cadence: use modal day-of-month. A candidate less than
    half a cycle after the last observation is skipped — that cycle was
    already paid (autopay landing a few days early, also across a month
    boundary), so predicting it again would show the bill as due twice.
    Unless the last observation is instead a late payment of the previous
    cycle (more than half a month after the usual day): then the cycle
    right after it is still due.
    """
    if not observations:
        return None
    last_obs = max(observations)
    if cadence not in _CYCLE_DAYS:
        return None
    floor = today - timedelta(days=_grace_days(cadence))
    if cadence == "monthly":
        dom = _modal_day_of_month(observations)
        # `due` = the modal-day occurrence on or before last_obs; cand =
        # the one after it.
        due = _dom_date(last_obs.year, last_obs.month, dom)
        if due > last_obs:
            y, m = (due.year - 1, 12) if due.month == 1 else (due.year, due.month - 1)
            due = _dom_date(y, m, dom)
        cand = _next_cycle(due, cadence, dom)
        if (cand - last_obs).days < 15:
            # last_obs sits in cand's early window. It paid cand early
            # unless `due` had no other payment and last_obs is within
            # _MAX_LATE_DAYS of it — then it was `due`, paid late.
            prior = [d for d in observations if d < last_obs]
            due_paid = bool(prior) and (due - max(prior)).days < 15
            if due_paid or (last_obs - due).days > _MAX_LATE_DAYS:
                cand = _next_cycle(cand, cadence, dom)
        # cand strictly increases, so this terminates; a stale sync
        # (last_obs months behind today) just walks further.
        while cand < floor:
            cand = _next_cycle(cand, cadence, dom)
        return cand
    # Quarterly / annual / weekly: simple delta from the last
    # observation. Less accurate than DOM-mode but acceptable.
    cand = _next_cycle(last_obs, cadence, 0)
    while cand < floor:
        cand = _next_cycle(cand, cadence, 0)
    return cand


def _confidence_band(count: int) -> str:
    if count >= 6:
        return "high"
    if count >= 3:
        return "medium"
    return "low"


def detect_upcoming_bills(session, **window) -> list[UpcomingBill]:
    return forecast_bills(session, **window)[0]


def forecast_bills(
    session,
    *,
    today: date,
    days_ahead: int = 30,
    lookback_days: int = 365,
) -> tuple[list[UpcomingBill], list]:
    """Return predicted recurring outflows landing in
    `[today, today + days_ahead]` — one row per occurrence — plus any
    charge a few days late that hasn't posted yet (`overdue=True`).
    Sorted by predicted_date asc.

    Bills marked as ended are left out until they charge often enough again
    to be recognized. Second value: the marks (`EndedBillRow`) that leave one
    out now, not those of bills that are back or would be gone anyway.
    """
    from sqlmodel import select
    from datetime import datetime, timezone
    from ..db.models import ActivityRow, EndedBillRow, SimpleFINTransactionRow

    horizon = today + timedelta(days=days_ahead)
    cutoff = today - timedelta(days=lookback_days)

    # ---- Fidelity activities ----
    fid_rows = session.exec(
        select(ActivityRow).where(
            ActivityRow.trade_date >= cutoff,
            ActivityRow.amount.is_not(None),  # type: ignore[attr-defined]
            ActivityRow.amount < 0,
            ActivityRow.transfer_pair_id.is_(None),  # type: ignore[attr-defined]
        )
    ).all()
    fid_rows = [r for r in fid_rows if (r.type or "").upper() in _FIDELITY_OUTFLOW_TYPES]

    # ---- SimpleFIN transactions ----
    cutoff_dt = datetime.combine(cutoff, datetime.min.time(), tzinfo=timezone.utc)
    # Same population as the subscriptions view: no archived accounts and
    # no second copy of a duplicated account's charges.
    from .sf_eligible import eligible_simplefin_rows
    sf_rows = eligible_simplefin_rows(
        session,
        SimpleFINTransactionRow.posted >= cutoff_dt,
        SimpleFINTransactionRow.amount < 0,
    )
    sf_rows = [r for r in sf_rows if not r.pending and r.transfer_pair_id is None]

    # Per-row record: (key, source, date, amount, label_hint)
    records: list[tuple[str, str, date, float, str]] = []
    for r in fid_rows:
        k = _merchant_key_for_activity(r)
        if k is None:
            continue
        label = (r.description or "").strip()[:50]
        records.append((k, "fidelity", r.trade_date, abs(r.amount or 0), label))
    # Look up SimpleFIN account kinds for the source label.
    from ..db.models import SimpleFINAccountRow
    sf_accounts = {
        a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()
    }
    # A re-linked account's second copy is already gone (`sf_eligible`
    # counts each real charge once, by the same rule as the ledger), so
    # same-day identical charges left here are real: on one card, two plans
    # (summed below); on two distinct cards, two bills.
    for r in sf_rows:
        k = _merchant_key_for_simplefin(r)
        if k is None:
            continue
        acct = sf_accounts.get(r.account_id)
        source = _simplefin_source(acct.kind if acct else None)
        paypal = _paypal_merchant(r)
        label = (paypal.title() if paypal
                 else r.payee or (r.description or "").strip()[:50])
        records.append((k, source, r.posted.date(), round(abs(r.amount or 0), 2), label))

    # Group by (key, source) — Fidelity mortgage and a hypothetical
    # SimpleFIN mortgage stay separate.
    groups: dict[tuple[str, str], list[tuple[date, float, str]]] = defaultdict(list)
    for k, source, d, amt, label in records:
        groups[(k, source)].append((d, amt, label))

    marks = session.exec(select(EndedBillRow)).all()
    hiding: list[EndedBillRow] = []
    out: list[UpcomingBill] = []
    for (key, source), obs in groups.items():
        if len(obs) < 2:
            continue  # Need at least 2 observations to predict
        # Ended charges still help tell the merchant's plans apart, so that
        # its one-off purchases don't pass for a bill once the plan is gone.
        own = [e for e in marks if (e.merchant_key, e.source) == (key, source)]
        over = [[e for e in own if d <= e.ended_on and _is_bill(e, key, source, (a, a))]
                for d, a, _ in obs]
        one_plan_ended = any(e.charge_min is not None for es in over for e in es)
        # Bills don't cluster by amount — utilities vary 50%+ month-to-
        # month and we want them as one prediction. But when the whole
        # series fits no cadence, the merchant usually carries two
        # concurrent plans (one price early in the month + another late)
        # or a plan plus one-off purchases, whose interleaved dates give
        # tiny gaps. Fall back to splitting by amount band like the
        # subscriptions feature does, keeping bands of 3+ charge days. A
        # merchant that had one such plan ended stays split.
        order = sorted(range(len(obs)), key=lambda i: obs[i][0])
        whole = [obs[i] for i in order]
        whole_gaps = [
            (whole[i + 1][0] - whole[i][0]).days for i in range(len(whole) - 1)
        ]
        # Each series carries {day: charges that day}; None = one each.
        series: list[tuple[
            list[tuple[date, float, str]], Optional[dict[date, int]], _Band]]
        if _classify_cadence(whole_gaps) is not None and not one_plan_ended:
            series = [([obs[i] for i in order if not over[i]], None, (None, None))]
        else:
            series = []
            for idx in _amount_clusters([a for _, a, _ in obs]):
                # Same-day charges in one band (two identical SiriusXM
                # plans) are one bill of their summed amount, not a
                # 0-day gap.
                by_day: dict[date, list[tuple[date, float, str]]] = defaultdict(list)
                for i in idx:
                    if not over[i]:
                        by_day[obs[i][0]].append(obs[i])
                collapsed = [
                    (d, sum(a for _, a, _ in rows), rows[0][2])
                    for d, rows in sorted(by_day.items())
                ]
                if len(collapsed) >= 3:
                    charges = [obs[i][1] for i in idx]
                    series.append((
                        collapsed, {d: len(rows) for d, rows in by_day.items()},
                        (min(charges), max(charges)),
                    ))
        going: list[_Band] = []
        for cluster_obs, per_day, (charge_min, charge_max) in series:
            if len(cluster_obs) < 2:
                continue
            cluster_obs.sort(key=lambda t: t[0])
            dates = [d for d, _, _ in cluster_obs]
            cluster_amounts = [a for _, a, _ in cluster_obs]
            gaps = [
                (dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)
            ]
            if not gaps:
                continue
            classified = _classify_cadence(gaps)
            if classified is None:
                continue
            cadence, _cycles = classified
            # A single 6-8 or 85-95 day gap between two purchases (two
            # gas fills, two tourist-shop visits) isn't a bill. Annual
            # stays at 2: the lookback rarely holds a third charge.
            if cadence in ("weekly", "quarterly") and len(dates) < 3:
                continue
            if _gone_quiet(dates[-1], cadence, today):
                continue
            going.append((charge_min, charge_max))
            predicted_date = _predict_next_date(dates, cadence, today)
            if predicted_date is None or predicted_date > horizon:
                continue
            # Price the next bill at the plan count billed last time: a
            # second plan of the same kind doubles it from then on,
            # instead of leaving it at the year's median.
            n_last = per_day[dates[-1]] if per_day else 1
            dom = _modal_day_of_month(dates)
            median_amt = _predicted_amount([
                (d, a) for d, a, _ in cluster_obs
                if (per_day[d] if per_day else 1) == n_last
            ], cadence, dom)
            min_amt = min(cluster_amounts)
            max_amt = max(cluster_amounts)
            varies = (max_amt - min_amt) / median_amt > 0.20 if median_amt > 0 else False
            # Best label = the most-common label_hint in the cluster.
            label_counter: Counter[str] = Counter(label for _, _, label in cluster_obs)
            label = label_counter.most_common(1)[0][0]
            # One row per occurrence in the window — a weekly bill lands
            # 4-5 times in 30 days, a monthly one several times in 120.
            occurrence = predicted_date
            while occurrence <= horizon:
                out.append(UpcomingBill(
                    merchant_label=label,
                    predicted_date=occurrence,
                    predicted_amount=round(median_amt, 2),
                    amount_min=round(min_amt, 2),
                    amount_max=round(max_amt, 2),
                    amount_varies=varies,
                    source=source,
                    confidence=_confidence_band(len(cluster_obs)),
                    cadence=cadence,
                    last_actual_date=dates[-1],
                    last_actual_amount=round(cluster_amounts[-1], 2),
                    count_of_observations=len(cluster_obs),
                    merchant_key=key,
                    charge_min=charge_min,
                    charge_max=charge_max,
                    overdue=occurrence < today,
                ))
                occurrence = _next_cycle(occurrence, cadence, dom)
        for e in own:
            charged = [d for d, a, _ in obs if _is_bill(e, key, source, (a, a))]
            if charged and not _gone_quiet(max(charged), e.cadence, today) and not any(
                    _is_bill(e, key, source, band) for band in going):
                hiding.append(e)

    out.sort(key=lambda b: b.predicted_date)
    hiding.sort(key=lambda e: e.ended_on, reverse=True)
    return out, hiding
