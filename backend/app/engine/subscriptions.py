"""Subscription detection — find recurring monthly/weekly/quarterly/
annual charges in SimpleFIN transaction history.

Pipeline:
  1. Filter rows: outflows only, exclude paired transfers, exclude
     non-spending categories (transfer/cash/income/interest).
  2. Group by canonical merchant key (payee primary, description tokens
     fallback).
  3. Within each group, split by amount band so e.g. APPLE.COM/BILL's
     $2.99 iCloud and $9.99 Apple TV become two distinct subscriptions.
  4. Compute cadence from consecutive-day gaps; classify; assign
     confidence score; pick representative cadence + amount.
  5. Drop groups that don't meet a minimum cycle/cadence threshold.

Output: list of `Subscription` dataclass instances suitable for
serialization to the API.
"""
from __future__ import annotations
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional


# Merchant tokens shared with `engine.pairing` — keep in sync (or
# import — we import here to avoid drift).
from .pairing import _MERCHANT_STOP


CADENCE_RANGES: list[tuple[str, int, int, int]] = [
    # (label, min_days, max_days, cycles_per_year)
    ("weekly", 6, 8, 52),
    ("monthly", 25, 35, 12),
    ("quarterly", 85, 95, 4),
    ("annual", 340, 390, 1),
]


@dataclass
class Subscription:
    merchant_key: str
    label: str
    cadence: str          # weekly | monthly | quarterly | annual
    is_variable: bool
    mean_amount: float    # magnitude, positive
    amount_stddev: float
    count: int
    first_charge_date: date
    last_charge_date: date
    next_expected_date: Optional[date]
    confidence: float
    confidence_band: str  # high | medium | low
    status: str           # active | cancelled_or_paused
    monthly_equivalent: float
    total_per_year: float
    recent_charges: list[tuple[date, float]] = field(default_factory=list)
    sample_transaction_ids: list[int] = field(default_factory=list)
    # Same-day charges per cycle — 2 for two identical plans billed together.
    charges_per_cycle: int = 1
    # `merchant_key` without the `::<amount>` suffix; notes fall back on it.
    base_merchant_key: str = ""


# Tokens that suggest the row is plumbing rather than a merchant
# subscription. We don't pair these as subscriptions even if the
# cadence looks right.
_NON_SUBSCRIPTION_CATEGORIES = {"transfer", "cash", "income", "interest"}


def _strip_locations(s: str) -> str:
    """Remove store numbers / locations / phone numbers from a payee
    so 'NETFLIX.COM 800-555-0100 CA' becomes 'netflix.com'."""
    if not s:
        return ""
    # Strip trailing store-number / location patterns.
    s = re.sub(r"\s*#?\d{2,}.*$", "", s)
    return s.strip().lower()


# A bank's PayPal debit can name the real merchant: "PAYPAL DES:PURCHASE
# ID:ACME GAMES INDN:…".
_PAYPAL_MERCHANT = re.compile(
    r"\bdes:\s*(?:purchase|inst\s*xfer)\s+id:\s*(.+?)\s+indn:", re.IGNORECASE)


def _paypal_merchant(row) -> Optional[str]:
    """The merchant behind a PayPal debit ('acme games'), else None.

    The payee names only the processor, which would lump every PayPal plan
    into one irregular 'paypal' series. Punctuation is dropped: one plan can
    bill as ACME.GAMES and later ACME GAMES."""
    if _strip_locations(row.payee or "") != "paypal":
        return None
    m = _PAYPAL_MERCHANT.search(row.description or "")
    if not m:
        return None
    return re.sub(r"[^a-z0-9]+", " ", m.group(1).lower()).strip() or None


def _canonical_merchant_key(row) -> Optional[str]:
    """Build a stable grouping key per transaction. Returns None when
    the row carries no useful merchant signal."""
    merchant = _paypal_merchant(row)
    if merchant:
        return merchant
    payee = _strip_locations(row.payee or "")
    if payee:
        return payee
    # Fall back to non-stopword tokens from the description, joined.
    desc = (row.description or "").lower()
    tokens = [t for t in re.findall(r"[a-zA-Z]{4,}", desc) if t not in _MERCHANT_STOP]
    if not tokens:
        return None
    # First three tokens — long enough to be specific but tolerant of
    # trailing variation.
    return "_".join(tokens[:3])


def _amount_clusters(amounts: list[float], *,
                     band_cv: float = 0.10,
                     min_gap: float = 2.0) -> list[list[int]]:
    """Cluster row indices by amount within `band_cv`-tight bands.

    Apple bills both iCloud ($2.99) and Apple TV ($9.99) under the
    same merchant key. This split lets us treat them as separate
    subscriptions instead of a single high-variance series.
    """
    if not amounts:
        return []
    # Sort indices by amount, walk linearly, start a new band when the
    # current amount exceeds (current_band_median * (1 + band_cv)) AND
    # is at least `min_gap` away from the band's median.
    order = sorted(range(len(amounts)), key=lambda i: amounts[i])
    clusters: list[list[int]] = []
    current: list[int] = []
    current_median: Optional[float] = None
    for idx in order:
        amt = amounts[idx]
        if not current:
            current = [idx]
            current_median = amt
            continue
        # Tight-band test
        within = abs(amt - current_median) <= max(min_gap, band_cv * current_median)
        if within:
            current.append(idx)
            current_median = statistics.median([amounts[i] for i in current])
        else:
            clusters.append(current)
            current = [idx]
            current_median = amt
    if current:
        clusters.append(current)
    return clusters


def _classify_cadence(gaps: list[int]) -> Optional[tuple[str, int]]:
    """Return `(cadence_label, cycles_per_year)` if the gaps fit a
    cadence, else None.

    Two requirements: median must fall in the cadence range AND at
    least 2/3 of individual gaps must fit (or be a tolerated skip).
    The 2/3 floor catches series like `[10, 50, 5, 200]` whose median
    happens to be 30 but whose gaps are wildly irregular.
    """
    if not gaps:
        return None
    median_gap = statistics.median(gaps)

    for label, lo, hi, cycles in CADENCE_RANGES:
        if not (lo <= median_gap <= hi):
            continue
        in_band = sum(1 for g in gaps if lo <= g <= hi)
        # Tolerate a single skipped cycle for monthly only — that's
        # the most common case in real data.
        skipped = 0
        if label == "monthly":
            skipped = sum(1 for g in gaps if 50 <= g <= 70)
        if (in_band + skipped) >= len(gaps) * 2 / 3:
            return label, cycles

    return None


def _confidence(count: int, amount_cv: float, recent_active: bool,
                max_gap_ratio: float) -> tuple[float, str]:
    """Score 0–1; band high/medium/low. See docstring on Subscription."""
    score = 0.0
    if count >= 6:
        score += 0.6
    elif count >= 3:
        score += 0.4
    elif count == 2:
        # Only a same-amount annual pair gets here (see `_is_annual_pair`):
        # just enough to clear the default 0.45 cut when stable and recent.
        score += 0.1
    score += 0.3 * max(0.0, 1.0 - amount_cv)
    if recent_active:
        score += 0.1
    if max_gap_ratio > 2.0:
        score -= 0.2
    score = max(0.0, min(1.0, score))
    band = "high" if score >= 0.75 else "medium" if score >= 0.45 else "low"
    return round(score, 3), band


# Same-amount tolerance for a 2-charge annual series. Annual prices are
# fixed; two coincidental purchases a year apart rarely match this closely.
_ANNUAL_PAIR_AMOUNT_TOL = 0.02
# Spend that repeats by coincidence (a vending charge on the same trip
# a year later, a yearly copay, a registration fee) — never an
# annual subscription on 2 sightings.
_ANNUAL_PAIR_SKIP_CATEGORIES = {
    "dining", "groceries", "fuel", "transport", "health", "personal_care",
    "pets", "travel", "government", "taxes",
}


def _is_annual_pair(group: list, cluster_amounts: list[float],
                    dates: list[date]) -> bool:
    """A yearly charge can only appear twice in the default 400-day window,
    so 3 observations would make the 'annual' cadence unreachable. Accept 2
    — but only when the merchant has no other charges at all (Target, CVS,
    DoorDash each have a long tail of one-offs), the amounts match, and the
    gap is a year."""
    if len(group) != 2 or len(cluster_amounts) != 2 or len(dates) != 2:
        return False
    if any((r.category or "").lower() in _ANNUAL_PAIR_SKIP_CATEGORIES for r in group):
        return False
    _, lo, hi, _ = next(c for c in CADENCE_RANGES if c[0] == "annual")
    if not (lo <= (dates[1] - dates[0]).days <= hi):
        return False
    a, b = cluster_amounts
    return abs(a - b) <= _ANNUAL_PAIR_AMOUNT_TOL * max(a, b)


def detect_subscriptions(
    rows: list,
    *,
    today: date,
    min_confidence: float = 0.45,
    include_inactive: bool = False,
) -> list[Subscription]:
    """Run the full subscription-detection pipeline on a list of
    `SimpleFINTransactionRow` instances.
    """
    # Step 1 — filter.
    eligible = []
    for r in rows:
        if r.transfer_pair_id is not None:
            continue
        if (r.amount or 0) >= 0:
            continue
        # Pending transactions sometimes re-post under a fresh
        # simplefin_id when they finalize; including the pending row
        # would double-count the latest cycle and skew gaps + confidence.
        if r.pending:
            continue
        cat = (r.category or "").lower()
        if cat in _NON_SUBSCRIPTION_CATEGORIES:
            continue
        eligible.append(r)

    # Step 2 — group by canonical merchant key.
    groups: dict[str, list] = defaultdict(list)
    for r in eligible:
        key = _canonical_merchant_key(r)
        if key is None:
            continue
        groups[key].append(r)

    # Step 3 — cluster within groups by amount band, then test each
    # cluster for cadence.
    out: list[Subscription] = []
    for merchant_key, group in groups.items():
        if len(group) < 2:
            continue
        amounts = [abs(r.amount or 0) for r in group]
        clusters = _amount_clusters(amounts)
        # For the merchant_key suffix decision, only count clusters that
        # actually have enough charges to become a subscription. A
        # stray one-off charge is its own (size-1) cluster but
        # shouldn't change the surviving sub's display key.
        viable_cluster_count = sum(1 for c in clusters if len(c) >= 3)
        for cluster_indices in clusters:
            cluster_rows = [group[i] for i in cluster_indices]
            cluster_rows.sort(key=lambda r: r.posted)
            posted_dates = [r.posted.date() for r in cluster_rows]
            cluster_amounts = [abs(r.amount or 0) for r in cluster_rows]
            # Charges on the same day are parallel plans (two SiriusXM
            # lines), not a 0-day cycle: cadence comes from distinct dates.
            per_date = Counter(posted_dates)
            dates = sorted(per_date)
            if len(dates) < 3 and not _is_annual_pair(group, cluster_amounts, dates):
                continue
            gaps = [
                (dates[i + 1] - dates[i]).days
                for i in range(len(dates) - 1)
            ]
            classified = _classify_cadence(gaps)
            if classified is None:
                continue
            cadence, cycles_per_year = classified

            mean_amt = statistics.fmean(cluster_amounts)
            amt_stddev = statistics.stdev(cluster_amounts) if len(cluster_amounts) > 1 else 0.0
            amount_cv = amt_stddev / mean_amt if mean_amt > 0 else 1.0
            is_variable = amount_cv > 0.10
            if amount_cv > 0.30:
                # Too noisy — reject as a recurring subscription.
                continue

            median_gap = int(statistics.median(gaps)) if gaps else 0
            last_date = posted_dates[-1]
            next_expected = last_date + timedelta(days=median_gap) if median_gap else None
            cycle_window = median_gap * 1.5 if median_gap else 45
            recent_active = (today - last_date).days <= cycle_window
            status = "active" if recent_active else "cancelled_or_paused"
            if status == "cancelled_or_paused" and not include_inactive:
                continue

            max_gap_ratio = max(gaps) / median_gap if median_gap > 0 else 0
            confidence, band = _confidence(
                count=len(cluster_rows),
                amount_cv=amount_cv,
                recent_active=recent_active,
                max_gap_ratio=max_gap_ratio,
            )
            if confidence < min_confidence:
                continue

            # Charges per cycle from the two most recent dates, so a plan
            # added lately counts at today's rate — and a single doubled
            # date (a re-ingested row) doesn't double the subscription.
            charges_per_cycle = min(per_date[d] for d in dates[-2:])
            if charges_per_cycle > 1:
                recent = [a for d, a in zip(posted_dates, cluster_amounts)
                          if d in dates[-2:]]
                cycle_amt = statistics.fmean(recent) * charges_per_cycle
            else:
                cycle_amt = mean_amt

            # Display label: most-common payee in the cluster (the merchant
            # behind PayPal, not 'Paypal'), fallback to titlecased merchant key.
            payees = [
                _paypal_merchant(r) or _strip_locations(r.payee or "")
                for r in cluster_rows if r.payee
            ]
            label = payees[0].title() if payees else merchant_key.replace("_", " ").title()

            sub = Subscription(
                merchant_key=merchant_key if viable_cluster_count <= 1
                else f"{merchant_key}::{round(mean_amt, 2)}",
                label=label,
                cadence=cadence,
                is_variable=is_variable,
                mean_amount=round(mean_amt, 2),
                amount_stddev=round(amt_stddev, 2),
                count=len(cluster_rows),
                first_charge_date=posted_dates[0],
                last_charge_date=last_date,
                next_expected_date=next_expected,
                confidence=confidence,
                confidence_band=band,
                status=status,
                monthly_equivalent=round(cycle_amt * cycles_per_year / 12, 2),
                total_per_year=round(cycle_amt * cycles_per_year, 2),
                recent_charges=[
                    (d, round(a, 2))
                    for d, a in list(zip(posted_dates, cluster_amounts))[-6:]
                ],
                sample_transaction_ids=[
                    r.id for r in cluster_rows[-6:] if r.id is not None
                ],
                charges_per_cycle=charges_per_cycle,
                base_merchant_key=merchant_key,
            )
            out.append(sub)

    out.sort(key=lambda s: -s.total_per_year)
    return out


def match_notes(subs: list[Subscription], note_keys) -> dict[str, str]:
    """Map each subscription's `merchant_key` to the stored note key that
    belongs to it.

    A merchant with several amount clusters is keyed `<merchant>::<mean>`,
    and the mean drifts with every price change and as old charges roll out
    of the lookback — so an exact lookup orphans the note. An exact match
    still wins; otherwise a same-merchant note whose suffix amount is within
    the cluster band of this subscription's mean (nearest first, each note
    used once), else a bare `<merchant>` note goes to that merchant's
    largest unmatched subscription.
    """
    note_keys = set(note_keys)
    out: dict[str, str] = {}
    for s in subs:
        if s.merchant_key in note_keys:
            out[s.merchant_key] = s.merchant_key
    claimed = set(out.values())

    def _split(k: str) -> tuple[str, Optional[float]]:
        base, sep, suffix = k.rpartition("::")
        if not sep:
            return k, None
        try:
            return base, float(suffix)
        except ValueError:
            return k, None

    by_base: dict[str, list[tuple[str, Optional[float]]]] = defaultdict(list)
    for k in note_keys - claimed:
        base, amt = _split(k)
        by_base[base].append((k, amt))

    pending = [s for s in subs if s.merchant_key not in out
               and (s.base_merchant_key or _split(s.merchant_key)[0]) in by_base]
    candidates = []
    for i, s in enumerate(pending):
        base = s.base_merchant_key or _split(s.merchant_key)[0]
        band = max(2.0, 0.10 * s.mean_amount)  # `_amount_clusters` defaults
        for k, amt in by_base[base]:
            if amt is not None and abs(amt - s.mean_amount) <= band:
                candidates.append((abs(amt - s.mean_amount), i, k))
    for _, i, k in sorted(candidates):
        s = pending[i]
        if s.merchant_key in out or k in claimed:
            continue
        out[s.merchant_key] = k
        claimed.add(k)

    for s in sorted(pending, key=lambda s: (-s.count, s.first_charge_date)):
        if s.merchant_key in out:
            continue
        base = s.base_merchant_key or _split(s.merchant_key)[0]
        if base in note_keys and base not in claimed:
            out[s.merchant_key] = base
            claimed.add(base)
    return out
