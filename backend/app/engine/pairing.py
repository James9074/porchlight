"""Pair activity rows that shouldn't count as "real spending."

Three flavors of pairing, all writing to `ActivityRow.transfer_pair_id`:

1. **Wash** (`WASH-`) — same-merchant in+out within ~30 days, same
   magnitude. E.g. a car purchase that gets refunded.

2. **Internal Fidelity transfer** (`INTXFR-`) — "TRANSFERRED TO VS X"
   on one sub-account paired with the matching incoming activity on
   another sub-account the user owns (Brokerage → Roth IRA, etc.).
   Money moves but stays under the user's control; not spending.

3. **Cross-source CC payment** (`TXFR-`) — a Fidelity CC-payment
   debit (e.g. "DIRECT DEBIT CITI CARD PAYMENT") matched with
   the corresponding SimpleFIN credit-card account inflow. The
   actual spending lives on the SimpleFIN side; counting both
   would double the user's CC line.

All three exclude paired activities from real-spending aggregations
via `WHERE transfer_pair_id IS NULL`. They run AFTER each daily sync
so newly-arrived activities get paired before the user looks.

Idempotent: rows already paired are skipped. To undo a mis-pair, use
`DELETE /api/activities/pair/{id}` (or `/api/simplefin/pair/{id}` for a
TXFR- id): it clears every leg and records the combination in
`pair_rejections`, which every pairer here skips so the next sync doesn't
re-create the pair. Each leg stays free to pair with anything else.
"""
from __future__ import annotations
import re
import uuid
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class PairingResult:
    washes_paired: int = 0
    internal_transfers_paired: int = 0
    cross_source_paired: int = 0
    errors: list[str] = field(default_factory=list)


# Patterns picking out internal Fidelity sub-account transfers
# (Roth IRA contributions, 529 funding, margin↔cash sub-account moves).
# These always travel between the user's own Fidelity sub-accounts —
# never to an external counterparty. Single copy lives in `cashclass`, which
# also classifies them as transfers when no pair forms.
from .cashclass import (  # noqa: E402
    INTERNAL_INCOMING_RE as _INTERNAL_INCOMING,
    INTERNAL_OUTGOING_RE as _INTERNAL_OUTGOING,
)

# Fidelity descriptions for credit-card payments — matched to the
# SimpleFIN account by `org` substring (so "CITI CARD" → org "Citibank").
# Single copy lives in `cashclass` so this module and the spending
# aggregator can't drift apart.
from .cashclass import CC_PAYMENT_PATTERNS as _CC_PAYMENT_PATTERNS  # noqa: E402


_MERCHANT_STOP = {
    # Banking / wire vocabulary — present on many descriptions; weak
    # signal of a specific merchant.
    "direct", "deposit", "debit", "transfer", "cash", "payment",
    "withdrawal", "from", "with", "the", "and", "for", "current",
    "contribution", "transferred", "automatic", "online", "banking",
    "paid", "received", "auto", "pmt", "pymt", "payments", "processing",
    "electronic", "funds", "wire", "ach", "check", "checking",
    "savings", "account", "bank",
    # Generic transaction descriptors that don't identify a merchant.
    "refund", "purchase", "store", "receipt", "service", "charge",
    "thank", "you", "fee", "fees", "balance", "credit", "card",
}


def rejected_pairs(session) -> set[frozenset]:
    """Every leg combination the user rejected by undoing an auto pair, as
    frozensets of `("activity", snaptrade_id)` / `("simplefin",
    simplefin_id)`. The pairers skip exactly these combinations; see
    `PairRejectionRow`."""
    from sqlmodel import select
    from ..db.models import PairRejectionRow

    return {
        frozenset({(r.a_source, r.a_key), (r.b_source, r.b_key)})
        for r in session.exec(select(PairRejectionRow)).all()
    }


def pair_leg(row) -> tuple[str, str]:
    """A brokerage or SimpleFIN row's key in `rejected_pairs`."""
    if hasattr(row, "simplefin_id"):
        return ("simplefin", row.simplefin_id)
    return ("activity", row.snaptrade_id)


def is_rejected(rejected: set[frozenset], a, b) -> bool:
    """True if the user undid an auto pair of rows `a` and `b`."""
    return frozenset({pair_leg(a), pair_leg(b)}) in rejected


def reject_pair(session, legs: list[tuple[str, str]], pair_id: str) -> None:
    """Record every two-leg combination of `legs` as not-a-pair. Adds to the
    session without committing; combinations already recorded are skipped."""
    from ..db.models import PairRejectionRow

    known = rejected_pairs(session)
    legs = sorted(set(legs))
    for i, a in enumerate(legs):
        for b in legs[i + 1:]:
            if frozenset({a, b}) in known:
                continue
            session.add(PairRejectionRow(
                a_source=a[0], a_key=a[1], b_source=b[0], b_key=b[1],
                pair_id=pair_id,
            ))


def _merchant_tokens(description: str) -> set[str]:
    """Extract the set of meaningful merchant tokens from a description.

    Used for wash detection — two activities share a wash only if
    their token sets intersect. Returning a SET (not a single longest
    token) handles a banking description that concatenates words: in
    "BIGTOP TRAPEZEREFUND" the longest word isn't the merchant.
    """
    if not description:
        return set()
    return {
        t for t in re.findall(r"[a-zA-Z]{4,}", description.lower())
        if t not in _MERCHANT_STOP
    }


def pair_internal_transfers(session) -> int:
    """Match Fidelity internal-account-or-sub-account transfers.

    Two flavors land here:
    - **Inter-account**: Brokerage → Roth IRA (different account_ids)
      via "TRANSFERRED TO VS …" / "TRANSFERRED FROM VS …".
    - **Intra-account**: cash sub-account ↔ margin sub-account at the
      same brokerage (same account_id) via "JNL VS A/C TYPES" /
      "AUTO JOURNAL 1 TO 2 VS …". These don't represent any real
      money movement either — Fidelity just moves dollars between
      sub-account "buckets" of the same account.

    Both legs must match the internal-transfer patterns; magnitudes
    must agree within $0.01 and posted within ±5 days.
    """
    from sqlmodel import select
    from ..db.models import ActivityRow

    rows = session.exec(
        select(ActivityRow).where(
            ActivityRow.transfer_pair_id.is_(None),  # type: ignore[attr-defined]
            ActivityRow.amount.is_not(None),  # type: ignore[attr-defined]
        )
    ).all()
    # Outgoing rows are picked from the "TRANSFERRED TO" / journal
    # patterns; incoming rows from the matching "TRANSFERRED FROM" /
    # same-journal patterns. Both filters allowed because a pair will
    # have one of each.
    outgoing = [
        r for r in rows
        if r.description and (r.amount or 0) < 0
        and _INTERNAL_OUTGOING.search(r.description)
    ]
    incoming = [
        r for r in rows
        if r.description and (r.amount or 0) > 0
        and _INTERNAL_INCOMING.search(r.description)
    ]
    if not outgoing or not incoming:
        return 0
    rejected = rejected_pairs(session)

    used: set[int] = set()
    paired = 0
    # Sort largest-magnitude first; deterministic tiebreak by id.
    outgoing.sort(key=lambda r: (-abs(r.amount or 0), r.id or 0))

    for o in outgoing:
        if o.id is None or o.id in used:
            continue
        o_amt = abs(o.amount or 0)
        if o_amt < 0.01:
            continue
        best: Optional[ActivityRow] = None
        best_dist: Optional[int] = None
        for i in incoming:
            if i.id is None or i.id in used or i.id == o.id:
                continue
            # Same-account allowed — Fidelity intra-account journals
            # (Cash ↔ Margin) need pairing, and both legs share the
            # account_id by definition. The matching pattern + same
            # magnitude is enough signal.
            if abs(abs(i.amount or 0) - o_amt) > 0.01:
                continue
            if is_rejected(rejected, o, i):
                continue
            dist = abs((i.trade_date - o.trade_date).days)
            if dist > 5:
                continue
            if best_dist is None or dist < best_dist:
                best = i
                best_dist = dist
        if best is None or best.id is None:
            continue
        pair_id = f"INTXFR-{uuid.uuid4().hex[:16]}"
        o.transfer_pair_id = pair_id
        best.transfer_pair_id = pair_id
        session.add(o)
        session.add(best)
        used.add(o.id)
        used.add(best.id)
        paired += 1
    if paired:
        session.commit()
    return paired


def pair_cross_source_cc_payments(session) -> int:
    """Match Fidelity CC-payment debits to the corresponding SimpleFIN
    credit-card-account inflow. Both sides get the same `transfer_pair_id`
    so cashflow / real-spending queries can dedupe across sources.

    Mutual-best matching: a pair is committed only if the Fidelity
    debit's preferred SimpleFIN counterpart is the same SimpleFIN
    inflow whose preferred Fidelity counterpart is this debit. Stops
    a single $500 Fidelity Citi-payment from confidently pairing
    against the wrong card when the user has multiple Citi-issued
    cards (Visa + MasterCard, both `org_name` containing "citi").
    """
    from sqlmodel import select
    from ..db.models import ActivityRow, SimpleFINAccountRow, SimpleFINTransactionRow

    fid_rows = session.exec(
        select(ActivityRow).where(
            ActivityRow.transfer_pair_id.is_(None),  # type: ignore[attr-defined]
            ActivityRow.amount.is_not(None),  # type: ignore[attr-defined]
        )
    ).all()
    sf_accounts = {
        a.id: a for a in session.exec(select(SimpleFINAccountRow)).all()
    }

    # Filter Fidelity rows whose description hits a CC payment pattern.
    candidates: list[tuple[ActivityRow, str]] = []  # (activity, org_substring)
    for r in fid_rows:
        if not r.description or not r.amount:
            continue
        if r.amount >= 0:
            continue  # CC payments are debits (negative)
        for pat, org in _CC_PAYMENT_PATTERNS:
            if pat.search(r.description):
                candidates.append((r, org))
                break

    if not candidates:
        return 0

    # Pre-load SimpleFIN inflows that are unpaired and on credit_card kind.
    sf_inflows = session.exec(
        select(SimpleFINTransactionRow).where(
            SimpleFINTransactionRow.transfer_pair_id.is_(None),  # type: ignore[attr-defined]
            SimpleFINTransactionRow.amount > 0,
        )
    ).all()
    sf_used: set[int] = set()
    rejected = rejected_pairs(session)

    # For mutual-best, we need to be able to score from either side.
    # `best_sf_for(fid_act)` returns the SF inflow closest in date that
    # matches the org and magnitude.
    fid_used: set[int] = set()

    def best_sf_for(
        fid_act: ActivityRow, org_substr: str
    ) -> Optional[SimpleFINTransactionRow]:
        amt = abs(fid_act.amount or 0)
        best: Optional[SimpleFINTransactionRow] = None
        best_key: Optional[tuple] = None
        for sf_tx in sf_inflows:
            if sf_tx.id is None or sf_tx.id in sf_used:
                continue
            account = sf_accounts.get(sf_tx.account_id)
            if account is None or account.kind != "credit_card":
                continue
            org_name = (account.org_name or "").lower().replace(" ", "")
            if org_substr not in org_name:
                continue
            if abs(sf_tx.amount - amt) > 0.01:
                continue
            if is_rejected(rejected, fid_act, sf_tx):
                continue
            dist = abs((sf_tx.posted.date() - fid_act.trade_date).days)
            if dist > 5:
                continue
            key = (dist, sf_tx.id)
            if best_key is None or key < best_key:
                best = sf_tx
                best_key = key
        return best

    def best_fid_for(sf_tx: SimpleFINTransactionRow) -> Optional[ActivityRow]:
        sf_date = sf_tx.posted.date()
        sf_amt = abs(sf_tx.amount)
        # Identify ALL pattern-matching Fidelity rows; pick whichever
        # has the closest date among those whose org_substr matches.
        best: Optional[ActivityRow] = None
        best_key: Optional[tuple] = None
        sf_acct = sf_accounts.get(sf_tx.account_id)
        if sf_acct is None or sf_acct.kind != "credit_card":
            return None
        sf_org_name = (sf_acct.org_name or "").lower().replace(" ", "")
        for fid_act, fid_org in candidates:
            if fid_act.id is None or fid_act.id in fid_used:
                continue
            if fid_org not in sf_org_name:
                continue
            if abs(abs(fid_act.amount or 0) - sf_amt) > 0.01:
                continue
            if is_rejected(rejected, fid_act, sf_tx):
                continue
            dist = abs((sf_date - fid_act.trade_date).days)
            if dist > 5:
                continue
            key = (dist, fid_act.id)
            if best_key is None or key < best_key:
                best = fid_act
                best_key = key
        return best

    candidates.sort(key=lambda c: (-abs(c[0].amount or 0), c[0].id or 0))

    paired = 0
    for fid_act, org_substr in candidates:
        if fid_act.id is None or fid_act.id in fid_used:
            continue
        if abs(fid_act.amount or 0) < 0.01:
            continue
        sf_match = best_sf_for(fid_act, org_substr)
        if sf_match is None or sf_match.id is None:
            continue
        # Mutual-best: the SF inflow's preferred Fidelity row must be
        # this fid_act. Otherwise the SF inflow really belongs to a
        # different Fidelity payment and we shouldn't pair here.
        fid_back = best_fid_for(sf_match)
        if fid_back is None or fid_back.id != fid_act.id:
            continue
        pair_id = f"TXFR-{uuid.uuid4().hex[:16]}"
        fid_act.transfer_pair_id = pair_id
        sf_match.transfer_pair_id = pair_id
        session.add(fid_act)
        session.add(sf_match)
        fid_used.add(fid_act.id)
        sf_used.add(sf_match.id)
        paired += 1
    if paired:
        session.commit()
    return paired


def pair_washes(session, *, max_days: int = 30, tolerance: float = 0.01) -> int:
    """Match same-merchant in+out activities within `max_days`. The
    classic case is a large purchase that gets refunded — money
    leaves and comes back, with no net effect on the user's wealth.

    Two activities pair as a wash iff:
    - magnitudes match within `tolerance`,
    - signs are opposite,
    - same account (otherwise it's a transfer, not a wash),
    - their descriptions share a merchant token (≥4-char word that
      isn't a banking stopword like "DIRECT" / "DEPOSIT" / "CASH").

    Mutual-best matching: a pair is committed only if both rows
    prefer each other. Stops false-positive pairs from absorbing
    a real refund that happens to coincide with an unrelated charge.
    """
    from sqlmodel import select
    from ..db.models import ActivityRow

    rows = session.exec(
        select(ActivityRow).where(
            ActivityRow.transfer_pair_id.is_(None),  # type: ignore[attr-defined]
            ActivityRow.amount.is_not(None),  # type: ignore[attr-defined]
        )
    ).all()
    # Only true cash-flow activity types are candidates for wash
    # matching. DIVIDEND/REI/BUY/SELL/JOURNALED are either income, in-
    # place reinvestment, or internal accounting — they're excluded
    # from real-spending elsewhere already, and pairing them here
    # produces noise (every DIVIDEND auto-reinvests as a same-amount
    # REI, which would WASH-pair every dividend cycle).
    _WASH_TYPES = {"WITHDRAWAL", "CONTRIBUTION", "TRANSFER",
                   "DEPOSIT", "TRANSFER_IN", "TRANSFER_OUT"}
    rows = [
        r for r in rows
        if r.amount and abs(r.amount) >= 1.0 and r.description
        and (r.type or "").upper() in _WASH_TYPES
        and not _INTERNAL_OUTGOING.search(r.description)
        and not _INTERNAL_INCOMING.search(r.description)
    ]
    if not rows:
        return 0
    rejected = rejected_pairs(session)

    # Pre-compute merchant tokens (sets) for each row to avoid recomputing.
    token_sets: dict[int, set[str]] = {}
    for r in rows:
        if r.id is not None:
            token_sets[r.id] = _merchant_tokens(r.description or "")

    def best_pair(target: ActivityRow, used: set[int]) -> Optional[ActivityRow]:
        if target.id is None or not token_sets.get(target.id):
            return None
        t_tokens = token_sets[target.id]
        t_amt = abs(target.amount or 0)
        best: Optional[ActivityRow] = None
        best_dist: Optional[int] = None
        for c in rows:
            if c.id is None or c.id in used or c.id == target.id:
                continue
            if c.account_id != target.account_id:
                continue
            # Opposite signs only.
            if ((target.amount or 0) > 0) == ((c.amount or 0) > 0):
                continue
            if abs(abs(c.amount or 0) - t_amt) > tolerance:
                continue
            if is_rejected(rejected, target, c):
                continue
            c_tokens = token_sets.get(c.id, set())
            # Require shared meaningful tokens AND that the union has
            # at least 2 distinct meaningful tokens. Two unrelated
            # same-amount Target charges within 30 days each tokenize
            # to {"target"} only — without this guard they'd pair as a
            # wash and silently drop real spending.
            shared = t_tokens & c_tokens
            if not shared:
                continue
            if len(t_tokens | c_tokens) < 2:
                continue
            dist = abs((c.trade_date - target.trade_date).days)
            if dist > max_days:
                continue
            if best_dist is None or dist < best_dist:
                best = c
                best_dist = dist
        return best

    rows.sort(key=lambda r: (-abs(r.amount or 0), r.id or 0))
    used: set[int] = set()
    paired = 0
    for r in rows:
        if r.id is None or r.id in used:
            continue
        c = best_pair(r, used)
        if c is None or c.id is None:
            continue
        # Mutual-best — c's preferred counterpart must be r.
        other = best_pair(c, used)
        if other is None or other.id != r.id:
            continue
        pair_id = f"WASH-{uuid.uuid4().hex[:16]}"
        r.transfer_pair_id = pair_id
        c.transfer_pair_id = pair_id
        session.add(r)
        session.add(c)
        used.add(r.id)
        used.add(c.id)
        paired += 1
    if paired:
        session.commit()
    return paired


def pair_all(session) -> PairingResult:
    """Run all three pairing passes in order. Returns a per-kind count."""
    result = PairingResult()
    try:
        result.internal_transfers_paired = pair_internal_transfers(session)
    except Exception as e:
        result.errors.append(f"internal: {e}")
    try:
        result.cross_source_paired = pair_cross_source_cc_payments(session)
    except Exception as e:
        result.errors.append(f"cross_source: {e}")
    try:
        result.washes_paired = pair_washes(session)
    except Exception as e:
        result.errors.append(f"wash: {e}")
    return result
