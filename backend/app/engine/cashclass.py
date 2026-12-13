"""Single source of truth for "is this money movement real cash flow?"

Every consumer (real-spending, the net endpoint, the Activity ledger)
classifies rows through here so the app can't hold two disagreeing
definitions of "spending" at once.

The model is a **household boundary**: bank + credit cards + brokerage
are all your pockets. Net counts only dollars crossing the boundary.
Anything moving between your own pockets is a `transfer` and nets zero —
but it's still returned and labelled, never silently dropped.

Two design rules earn their keep:

1. **Classification by rule, not by pairing.** A credit-card payment is
   excluded because the card's *charges* are in the dataset, not because
   a matcher happened to find the opposite leg within $0.01 and 5 days.
   A matcher can miss (tolerance, date window, two equal candidates), and
   every miss silently double-counts. A rule has no window to age out of.

2. **Unrecognized inflows are `unclassified`, never income.** A card-side
   "ONLINE PAYMENT, THANK YOU" credit is a payment, not a paycheck. The
   flattering mistake (booking a card payment as income) is the one that
   must be impossible by construction.

Regex hygiene: **leading `\\b` only, never trailing.** Real bank
descriptions run words into digits and punctuation — `DES:PAYROLL123`,
`AMZ_STORECRD_PMT`, `disney+`. A trailing `\\b` silently fails on all of
them.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional


# ---------------------------------------------------------------------
# Flows
# ---------------------------------------------------------------------
FLOW_INCOME = "income"
FLOW_INVESTMENT_INCOME = "investment_income"
FLOW_SPENDING = "spending"
FLOW_FEES = "fees"
FLOW_TRANSFER = "transfer"
FLOW_PORTFOLIO = "portfolio"
FLOW_UNCLASSIFIED = "unclassified"

# Sign each flow contributes to net. Flows absent from this map net zero.
NET_SIGN: dict[str, int] = {
    FLOW_INCOME: +1,
    FLOW_INVESTMENT_INCOME: +1,
    FLOW_SPENDING: -1,
    FLOW_FEES: -1,
}

# Rendering order for UI groupings.
FLOW_ORDER = [
    FLOW_INCOME,
    FLOW_INVESTMENT_INCOME,
    FLOW_SPENDING,
    FLOW_FEES,
    FLOW_TRANSFER,
    FLOW_PORTFOLIO,
    FLOW_UNCLASSIFIED,
]

FLOW_LABELS = {
    FLOW_INCOME: "Income",
    FLOW_INVESTMENT_INCOME: "Investment income",
    FLOW_SPENDING: "Spending",
    FLOW_FEES: "Fees",
    FLOW_TRANSFER: "Transfers",
    FLOW_PORTFOLIO: "Portfolio",
    FLOW_UNCLASSIFIED: "Unclassified",
}


# ---------------------------------------------------------------------
# Shared patterns — the ONLY copy. `pairing.py` and the spending
# aggregator both import from here, so the two can't disagree.
# ---------------------------------------------------------------------

# (pattern, issuer token). The token is matched as a substring against
# the normalized org_name/name of connected credit-card accounts, so
# "citi" covers "Citibank" and "chase" covers "Chase Bank".
CC_PAYMENT_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bciti\s*card", re.I), "citi"),
    (re.compile(r"\bciti\s*autopay", re.I), "citi"),
    (re.compile(r"\bciti\s*credit", re.I), "citi"),
    (re.compile(r"\bchase\s*credit", re.I), "chase"),
    (re.compile(r"\bdisney\s*rewards", re.I), "chase"),
    (re.compile(r"\bamex", re.I), "americanexpress"),
    (re.compile(r"\bamerican\s*express", re.I), "americanexpress"),
    # No trailing \b: the bank writes AMZ_STORECRD_PMT, where "_" is a word
    # char, so \b never fires after "STORECRD".
    (re.compile(r"\bamz_storecrd", re.I), "amazon"),
    (re.compile(r"\bprime\s*store", re.I), "amazon"),
    (re.compile(r"\bamazon\s*store", re.I), "amazon"),
    (re.compile(r"\bwells\s*fargo\s*ca", re.I), "wellsfargo"),
    (re.compile(r"\bdiscover\s*card", re.I), "discover"),
    (re.compile(r"\bcapital\s*one", re.I), "capitalone"),
    (re.compile(r"\bbank\s*of\s*america\s*credit", re.I), "bankofamerica"),
    (re.compile(r"\bmylowe", re.I), "lowes"),
    (re.compile(r"\blowes\s*payment", re.I), "lowes"),
]

# Inflow on a credit-card account that is a bill payment rather than a
# merchant refund. Matched against the card-side description.
# No bare "thank you": Citi's ThankYou rewards programme puts that string on
# statement credits that are not bill payments.
CARD_PAYMENT_CREDIT_RE = re.compile(
    r"\bonline\s*payment|\bpayment\s*thank|\bpayment\s*-\s*thank|"
    r"\bautopay|\bauto-?pmt|\bpayment\s*received|\bpymt\s*received|"
    r"\belectronic\s*payment|\bmobile\s*payment",
    re.I,
)

# A card credit that is positively identifiable as a merchant refund.
# `offer credit` carries no leading boundary: card offers are written run
# together with the merchant's name ("AcmeMastercardOffer Credit").
CARD_REFUND_RE = re.compile(
    r"\brefund|\breturn(ed)?\b|\breversal|\badjustment|\bcredit\s*voucher|"
    r"\bmerchandise\s*credit|\bchargeback|\bdispute\s*credit|"
    r"\bstatement\s*credit|offer\s*credit",
    re.I,
)

# Payment vocabulary. A card credit carrying it is never matched to an
# earlier charge as a refund, however the merchant prefix lines up.
_PAYMENT_WORD_RE = re.compile(r"\bpayment|\bpymt|\bpmt", re.I)

# Earned income arriving anywhere, in a bank account or a brokerage.
#
# Deliberately does NOT include `direct deposit`: that's the *mechanism*, not
# the source. A transfer of the user's own money from another brokerage is a
# "DIRECT DEPOSIT" too. A paycheck carries payroll/salary/wages somewhere in
# the string.
# `payroll` carries NO word boundary at all: processors write
# "DES:PAYROLL123" (boundary before) and "ACME_PAYROLL123" (embedded
# mid-token, no boundary either side). A bare substring catches both, and
# "payroll" inside another word is essentially always payroll anyway.
INCOME_RE = re.compile(
    r"payroll|\bsalary|\bpaycheck|\bwages|\bearnings\b|\breimburs",
    re.I,
)

# Money moving between the user's own bank and their brokerage. Used on
# INFLOWS (a deposit named after a brokerage is a transfer, not a paycheck).
BROKERAGE_TRANSFER_RE = re.compile(
    r"\bfidelity|\bfid\s*bkg|\bfid\s*brok|"
    r"\bvanguard|\bschwab|\betrade|\bmorgan\s*stanl|\bmerrill",
    re.I,
)

# Brokerage OUTFLOW to the user's own bank. Narrow on purpose: a bare "wire
# transfer" can just as easily be paying a contractor, which is real
# spending, so only an explicit "to bank"-style destination counts.
BANK_TRANSFER_OUT_RE = re.compile(
    r"\b(wire\s*)?transfer\s*to\s*bank|\bto\s*bank\s*account|"
    r"\beft\s*to\s*bank",
    re.I,
)

# Fidelity's wording for a move between the user's own Fidelity accounts
# ("VS <acct>" names the destination account). Also used by `pairing.py`.
# The incoming side includes "ROTH CONVERSION VS": the backdoor-Roth leg
# that receives a "TRANSFERRED TO VS" from the brokerage never says
# "transferred from".
INTERNAL_OUTGOING_RE = re.compile(
    r"\b(transferred\s+to\s+vs|jnl\s+vs|auto\s+journal\s+\d+\s+to\s+\d+)",
    re.I,
)
INTERNAL_INCOMING_RE = re.compile(
    r"\b(transferred\s+from|jnl\s+vs|auto\s+journal\s+\d+\s+to\s+\d+|"
    r"roth\s+conversion\s+vs)",
    re.I,
)

# A 401(k) payroll deferral as the plan's feed reports it: type TRANSFER,
# description "contribution", carrying the plan's asset code as a symbol and
# units. Leading anchor only (regex hygiene above).
RETIREMENT_CONTRIB_RE = re.compile(r"^\s*contribution", re.I)
# No single payroll deferral (or match) comes near this; a "contribution"
# row above it is a rollover leg the rollover matcher missed, and booking it
# as income would be the flattering mistake.
RETIREMENT_CONTRIB_MAX = 25_000.0

MORTGAGE_RE = re.compile(r"\bmortgage|\bhome\s*ln|\bhome\s*loan", re.I)
TAX_RE = re.compile(
    r"\birs\b|\busataxpymt|\bstate\s*tax|\bfederal\s*tax|\bprop(erty)?\s*tax",
    re.I,
)
RENT_RE = re.compile(r"\bbilt\s*payment|\brent\s*pmt", re.I)
GENERIC_EFT_RE = re.compile(r"\belectronic\s*funds\s*transfer", re.I)


# Brokerage activity type sets. Mirrors growth.classify_activity's sets so
# the two can't drift; imported rather than redefined where possible.
from .growth import (  # noqa: E402
    CONTRIBUTION_IN_TYPES,
    CONTRIBUTION_OUT_TYPES,
    DIVIDEND_TYPES,
    FEE_TYPES,
    JOURNALED_TYPES,
    REINVEST_TYPES,
    TRADE_TYPES,
)


def _norm(s: Optional[str]) -> str:
    """Lowercase and strip everything but a-z0-9 — so "Acme's - Store
    Card (0000)" and 'acmesstorecard0000' compare equal for substring
    purposes."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# Issuer token → regex identifying that issuer in an account's org/name.
# Matched against the RAW lowercased text with word boundaries, not the
# punctuation-stripped form: stripping turns "Citizens Bank" into
# "citizensbank", which contains the bare substring "citi" and would make a
# Citi card look connected when it isn't.
ORG_PATTERNS: dict[str, re.Pattern] = {
    "citi": re.compile(r"\bciti\b|\bcitibank\b|\bciticards?\b", re.I),
    "chase": re.compile(r"\bchase\b", re.I),
    "americanexpress": re.compile(r"\bamex\b|\bamerican\s*express\b", re.I),
    "amazon": re.compile(r"\bamazon\b|\bprime\s*store\b", re.I),
    "wellsfargo": re.compile(r"\bwells\s*fargo\b", re.I),
    "discover": re.compile(r"\bdiscover\b", re.I),
    "capitalone": re.compile(r"\bcapital\s*one\b", re.I),
    "bankofamerica": re.compile(r"\bbank\s*of\s*america\b|\bbofa\b", re.I),
    "lowes": re.compile(r"\blowe'?s\b|\bmylowe", re.I),
}


# How long a card's payments stay excluded after its last sign of life (its
# newest transaction or bridge balance date): one statement cycle plus the
# payment-due lag, so the payment settling the last synced statement is
# still a transfer, and anything later — paying charges we never received —
# goes back to being a spending proxy.
CARD_STATEMENT_LAG_DAYS = 35


class TrackedCards:
    """Which card issuers' charges we actually hold, and from when.

    A payment is only safely excluded as a transfer if that card's charges
    are in the dataset *for the date in question*. SimpleFIN caps history at
    90 days per request, so a card connected today has no charges for
    earlier months — excluding its old payments while holding none of the
    matching charges would silently understate those months' spending, which
    is the flattering direction and therefore the dangerous one. The same
    holds at the other end: a card whose feed went quiet has no charges for
    later months.

    `floors[token]` is the earliest date we hold any transaction for that
    issuer. `windows[token]` lists each matching account's
    `(floor, ceiling)`; a `None` ceiling is open-ended. `is_tracked(token,
    on)` is True only inside one of those windows. `accounts[id]` is one
    card account's own `(floor, ceiling)`, for a payment known to pay that
    card (`account_tracked`): an issuer's union would let a second card of
    the same issuer vouch for charges this one doesn't hold.
    """

    __slots__ = ("floors", "windows", "accounts")

    def __init__(self, floors: Optional[dict] = None,
                 windows: Optional[dict] = None,
                 accounts: Optional[dict] = None):
        self.floors: dict = floors or {}
        self.windows: dict = windows or {}
        self.accounts: dict = accounts or {}

    def __contains__(self, token: str) -> bool:
        """Back-compat: is this issuer connected at all (ignoring dates)?"""
        return token in self.floors

    def is_tracked(self, token: Optional[str], on) -> bool:
        if not token or token not in self.floors:
            return False
        floor = self.floors[token]
        if floor is None or on is None:
            return False
        spans = self.windows.get(token)
        if not spans:
            return on >= floor
        return any(f <= on and (c is None or on <= c) for f, c in spans)

    def account_tracked(self, account_id, on) -> bool:
        span = self.accounts.get(account_id)
        if span is None or on is None:
            return False
        f, c = span
        return f <= on and (c is None or on <= c)


def _issuer_tokens(org: str, name: str) -> list[str]:
    """Issuer tokens for one card account, from its org first.

    The org names the issuer; the account name can name a co-brand partner.
    A "Discover More Visa" under the org "Chase Bank" is a Chase card, and
    letting its name claim `discover` would make a Discover card look
    tracked before any of its charges exist. The name is only
    consulted when the org identifies no issuer (blank or generic).
    """
    hits = [t for t, p in ORG_PATTERNS.items() if p.search(org)]
    return hits or [t for t, p in ORG_PATTERNS.items() if p.search(name)]


def card_issuer_tokens(account) -> list[str]:
    """Issuer tokens for one card account (see `_issuer_tokens`)."""
    return _issuer_tokens(getattr(account, "org_name", None) or "",
                          getattr(account, "name", None) or "")


def tracked_card_tokens(accounts: Iterable, earliest_by_account=None,
                        latest_by_account=None,
                        counted_ids=frozenset()) -> TrackedCards:
    """Build a `TrackedCards` from SimpleFIN accounts.

    Only non-archived `credit_card` accounts count: if a card is archived its
    charges are excluded from spending, so its payment must go back to being
    a spending proxy or the money vanishes entirely. `counted_ids` are
    archived accounts whose charges count anyway (the kept copy of a merged
    duplicate group — see `merged_duplicate_groups`).

    `earliest_by_account` maps account id → earliest transaction date. When
    omitted every connected issuer gets `date.min`, i.e. "tracked for all
    time" — only appropriate for callers that don't classify by date.

    `latest_by_account` maps account id → last sign of life (newest
    transaction or balance date). The account's payments stay tracked until
    `CARD_STATEMENT_LAG_DAYS` after it; omitted, there is no ceiling.
    """
    floors: dict = {}
    windows: dict = {}
    spans: dict = {}
    for a in accounts:
        if getattr(a, "kind", None) != "credit_card":
            continue
        if getattr(a, "archived", False) and getattr(a, "id", None) not in counted_ids:
            continue
        org = getattr(a, "org_name", None) or ""
        name = getattr(a, "name", None) or ""
        if earliest_by_account is None:
            floor = _DATE_MIN
        else:
            floor = earliest_by_account.get(getattr(a, "id", None))
            if floor is None:
                # Connected but no transactions at all: we hold none of its
                # charges, so treat its payments as spending.
                continue
        ceiling = None
        if latest_by_account is not None:
            last = latest_by_account.get(getattr(a, "id", None))
            if last is not None:
                ceiling = last + timedelta(days=CARD_STATEMENT_LAG_DAYS)
        spans[getattr(a, "id", None)] = (floor, ceiling)
        for token in _issuer_tokens(org, name):
            prev = floors.get(token)
            floors[token] = floor if prev is None else min(prev, floor)
            windows.setdefault(token, []).append((floor, ceiling))
    return TrackedCards(floors, windows, spans)


from datetime import date as _date, datetime, timedelta, timezone  # noqa: E402

_DATE_MIN = _date.min


def cc_payment_issuer(description: str) -> Optional[str]:
    """Issuer token if this description looks like a credit-card payment."""
    if not description:
        return None
    for pat, token in CC_PAYMENT_PATTERNS:
        if pat.search(description):
            return token
    return None


def spending_bucket(description: str) -> str:
    """Sub-bucket for a spending row, for the breakdown UI. Order matters —
    most specific first.

    Card-payment rows never reach here: the callers set
    `cc_payment_untracked` explicitly, because only they know whether the
    issuer is tracked *as of that row's date*.
    """
    d = description or ""
    if MORTGAGE_RE.search(d):
        return "mortgage"
    if TAX_RE.search(d):
        return "taxes"
    if RENT_RE.search(d):
        return "rent"
    if GENERIC_EFT_RE.search(d):
        return "untagged_eft"
    return "other"


# ---------------------------------------------------------------------
# User-editable flow rules
# ---------------------------------------------------------------------
# Seeded on init as `source='default'` rows, so they work out of the box but
# are editable and deletable like any user rule. None ships: which employer
# pays a household, and how its payroll processor words it, is the
# household's own rule to add.
DEFAULT_FLOW_RULES: list[tuple[int, str, str, str, str]] = [
    # (priority, pattern, flow, applies_to, note)
]


def flow_rule_order(rule):
    """Lower priority number first, then the older rule. By age, not id:
    SQLite gives a freed id to the next row, and a rule that was deleted and
    put back keeps its age. A candidate that isn't saved yet comes last."""
    made = getattr(rule, "created_at", None)
    if made is not None and made.tzinfo is not None:
        made = made.astimezone(timezone.utc).replace(tzinfo=None)
    return (rule.priority, rule.id is None, made or datetime.min, rule.id or 0)


def compile_flow_rules(rows) -> list[tuple]:
    """Compile `FlowRuleRow`s into (pattern, flow, applies_to) tuples in
    priority order. Invalid regexes are dropped rather than breaking every
    classification — the POST endpoint validates on insert, so a bad pattern
    here means a hand-edited row.
    """
    out: list[tuple] = []
    for r in sorted(rows, key=flow_rule_order):
        try:
            out.append((re.compile(r.pattern, re.I), r.flow,
                        (r.applies_to or "any")))
        except re.error:
            continue
    return out


def match_flow_rule(description: str, amount: float,
                    compiled: Optional[list] = None) -> Optional[str]:
    """First matching rule's flow, or None.

    Sign sanity is enforced here rather than trusted from the rule: a rule
    naming a flow that contradicts the amount's direction is ignored, so a
    mistyped "income" rule can't turn a debit into earnings.
    """
    if not compiled or not description:
        return None
    inflow = amount > 0
    for pat, flow, applies_to in compiled:
        if applies_to == "inflow" and not inflow:
            continue
        if applies_to == "outflow" and inflow:
            continue
        if not pat.search(description):
            continue
        if flow in (FLOW_INCOME, FLOW_INVESTMENT_INCOME) and not inflow:
            continue
        if flow == FLOW_SPENDING and inflow:
            # A positive "spending" row is a refund, which is legitimate.
            return FLOW_SPENDING
        return flow
    return None


def _rule_flow(description: str, amount: float, compiled) -> Optional[Flow]:
    """Wrap a rule match into a `Flow` with the right net contribution."""
    flow = match_flow_rule(description, amount, compiled)
    if flow is None:
        return None
    net = amount if flow in NET_SIGN else 0.0
    # No bucket: the spending buckets carry source-specific labels ("Other
    # brokerage outflows"), and a rule can match a bank or card row just as
    # easily, so borrowing one mislabels the row.
    return Flow(flow, net, reason=f"user_rule:{flow}")


# ---------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------
class Flow:
    """Result of classifying one row."""

    __slots__ = ("flow", "net_amount", "bucket", "reason")

    def __init__(self, flow: str, net_amount: float,
                 bucket: Optional[str] = None, reason: str = ""):
        self.flow = flow
        self.net_amount = net_amount
        self.bucket = bucket
        self.reason = reason

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"Flow({self.flow!r}, net={self.net_amount:.2f}, "
                f"bucket={self.bucket!r}, reason={self.reason!r})")

    @property
    def counts(self) -> bool:
        return self.flow in NET_SIGN


def _untracked_payment(issuer: str, amt: float) -> Flow:
    """A payment to a card whose charges we don't hold for that date."""
    return Flow(FLOW_SPENDING, amt, bucket="cc_payment_untracked",
                reason=f"cc_payment_untracked:{issuer}")


# How long after a card's feed starts a payment can still be settling the
# first statement that holds charges from before it: the first statement
# closing after the feed starts closes within one billing cycle (31 days),
# and is due within the grace period after that (25 days; 21 is the legal
# floor). SimpleFIN carries no statement dates, so this is the cycle bound.
PREFEED_PAYMENT_DAYS = 56


def is_card_payment_credit(tx) -> bool:
    """A card-side credit that is a bill payment: paired with the paying
    leg (`TXFR-`), or unpaired with payment wording — the rows
    `classify_simplefin` calls `paired` / `card_payment_received`."""
    if (tx.amount or 0.0) <= 0:
        return False
    pid = getattr(tx, "transfer_pair_id", None)
    if pid:
        return pid.startswith("TXFR-")
    desc = " ".join([tx.payee or "", tx.description or ""]).strip()
    return bool(CARD_PAYMENT_CREDIT_RE.search(desc))


def prefeed_card_payments(entries, floor) -> dict:
    """Pre-feed spending carried by a newly connected card's first payments.

    A card's payments are transfers because its charges carry the spending,
    but a payment in its first cycle also settles charges from before the
    feed starts, which nothing counts. `entries` are one card's own rows (a
    merged duplicate group's counted rows, as one card) as `(row id, local
    date, amount, is_payment)`, from `floor`, the card's first row.

    Walks them in date order tracking the in-feed charges still unpaid; a
    payment books as pre-feed spending only the part that exceeds them. That
    part cannot be an in-feed charge, so it never double counts — every
    credit pays the balance down, so the total is at most what the card
    owed when the feed started (unless a payment overshoots the balance).
    Lower bound, not an estimate: a payment of a pre-feed statement is
    assumed to pay in-feed charges first, and on the same day charges are
    taken before credits. Only payments in the first cycle
    (`PREFEED_PAYMENT_DAYS` from the floor) are walked; later payments pay
    in-feed charges.

    Returns `{payment row id: pre-feed amount}` (positive dollars).
    """
    if floor is None:
        return {}
    last = floor + timedelta(days=PREFEED_PAYMENT_DAYS)
    outstanding = 0.0
    out: dict = {}
    for rid, on, amt, is_payment in sorted(
            (e for e in entries if e[1] is not None),
            key=lambda e: (e[1], (e[2] or 0.0) > 0, e[0] or 0)):
        if on < floor:
            continue
        if on > last:
            break
        amt = amt or 0.0
        if amt < 0:
            outstanding += -amt
            continue
        excess = round(amt - outstanding, 2)
        outstanding = max(0.0, outstanding - amt)
        if not is_payment:
            # A refund or credit pays the balance down too, but carries no
            # spending of its own.
            continue
        if excess > 0:
            out[rid] = excess
    return out


def _paired_card_leg(pid, amt, card_pairs) -> Optional[tuple]:
    """`(issuer, card account id)` of a paired bill payment's card leg."""
    if amt >= 0 or not card_pairs:
        return None
    return card_pairs.get(pid)


def classify_brokerage(act, tracked: TrackedCards, rules=None,
                       card_pairs: Optional[dict] = None) -> Flow:
    """Classify one `ActivityRow`.

    `card_pairs` maps a pair id whose other leg is a card credit to
    `(issuer, card account id)`; see `classify_simplefin`.

    Trades net zero *by construction*, not as a display preference: a BUY's
    `amount` is negative cash impact, so a SPAXX sale funding a VTI buy
    would otherwise make the month's total depend on trade mechanics rather
    than on money leaving the household. Excluding the whole class means no
    sweep-matcher is needed — the legs cancel independently, whatever their
    amounts or dates.
    """
    t = (act.type or "").upper()
    amt = act.amount or 0.0
    desc = act.description or ""

    # Already paired (wash, internal transfer, cross-source CC, manual).
    pid = getattr(act, "transfer_pair_id", None)
    if pid:
        # TXFR- is specifically a cross-source card payment; keep the bucket
        # so the transparency panel can report it as an excluded CC payment
        # rather than an anonymous transfer.
        bucket = "cc_payment" if pid.startswith("TXFR-") else None
        leg = _paired_card_leg(pid, amt, card_pairs) if bucket else None
        if leg is not None:
            if not tracked.account_tracked(leg[1], act.trade_date):
                # The pair proves where the money went, not that we hold
                # the charges it pays: outside that card's window it is the
                # same spending proxy as the unpaired payment below.
                return _untracked_payment(leg[0], amt)
        elif bucket and amt < 0:
            issuer = cc_payment_issuer(desc)
            if issuer is not None and not tracked.is_tracked(issuer, act.trade_date):
                return _untracked_payment(issuer, amt)
        return Flow(FLOW_TRANSFER, 0.0, bucket=bucket, reason="paired")

    # User rules win over every heuristic below. They sit after the pairing
    # guard because a pair is a structural fact, not an inference.
    ruled = _rule_flow(desc, amt, rules)
    if ruled is not None:
        return ruled

    if t in TRADE_TYPES or t in REINVEST_TYPES:
        return Flow(FLOW_PORTFOLIO, 0.0, reason="trade")

    # 401(k) payroll deferral. It carries a symbol and units, so the in-kind
    # rule below would zero it as a share move — but no shares left another
    # account: the employer remitted cash into the plan, across the
    # household boundary, and the paycheck booked as income is already net
    # of it. Rollover legs share the shape; the caller drops those first.
    if (amt > 0 and t in JOURNALED_TYPES
            and RETIREMENT_CONTRIB_RE.search(desc)
            and amt < RETIREMENT_CONTRIB_MAX):
        return Flow(FLOW_INCOME, amt, reason="retirement_contribution")

    # In-kind share movement (ACATS): a JOURNALED/TRANSFER carrying a symbol
    # and units moved *shares*, not cash, but `amount` is filled in at market
    # value. Treating that as cash would book phantom spending on the
    # outbound leg while the inbound leg nets zero.
    if t in JOURNALED_TYPES and act.symbol and (act.units or 0):
        return Flow(FLOW_PORTFOLIO, 0.0, reason="in_kind_share_transfer")

    if t in DIVIDEND_TYPES:
        if amt > 0:
            return Flow(FLOW_INVESTMENT_INCOME, amt, reason="dividend")
        # Negative dividend = a reversal; treat as an income offset.
        return Flow(FLOW_INVESTMENT_INCOME, amt, reason="dividend_reversal")

    if t in FEE_TYPES:
        # Propagate the sign rather than forcing it negative: a positive FEE
        # row is a fee reversal, and -abs() would charge it twice.
        return Flow(FLOW_FEES, amt, reason="fee")

    # ---- outflows ----
    if amt < 0:
        issuer = cc_payment_issuer(desc)
        if issuer is not None:
            if tracked.is_tracked(issuer, act.trade_date):
                # The card's charges are in the dataset for this date, so the
                # payment definitionally isn't spending. True regardless of
                # whether any pairer fired.
                return Flow(FLOW_TRANSFER, 0.0, bucket="cc_payment",
                            reason=f"cc_payment_tracked:{issuer}")
            # Either the card isn't connected, or it is but we hold no
            # charges this far back — count the payment as a proxy so the
            # month isn't silently understated.
            return Flow(FLOW_SPENDING, amt, bucket="cc_payment_untracked",
                        reason=f"cc_payment_untracked:{issuer}")
        if BANK_TRANSFER_OUT_RE.search(desc) or BROKERAGE_TRANSFER_RE.search(desc):
            # "WIRE TRANSFER TO BANK", or a named brokerage/bank destination —
            # money going to another of the user's own accounts. Counting it
            # as spending would double-count once it's actually spent from
            # there. Mirrors the SimpleFIN outflow branch, which already did
            # this; the asymmetry meant one leg netted zero and the other
            # counted as spending.
            return Flow(FLOW_TRANSFER, 0.0, reason="brokerage_to_own_bank")
        # Explicit outflow types are spending, checked BEFORE the journal
        # branch. Plain "TRANSFER" is in JOURNALED_TYPES *and* was in the
        # previous spending whitelist; letting the journal branch claim it
        # would silently stop counting real money leaving the brokerage.
        # Genuine internal moves are JOURNALED/JOURNAL, or are already
        # INTXFR-paired and returned above.
        if (t in CONTRIBUTION_OUT_TYPES
                or t in ("WITHDRAWAL", "TRANSFER_OUT", "TRANSFER")):
            if INTERNAL_OUTGOING_RE.search(desc):
                # "TRANSFERRED TO VS <acct>" — into another of the user's own
                # Fidelity accounts, often one that isn't synced (the
                # traditional IRA a backdoor Roth passes through), so no
                # pairer can rescue it. A transfer by rule, not by pairing.
                return Flow(FLOW_TRANSFER, 0.0, reason="fidelity_own_account")
            return Flow(FLOW_SPENDING, amt,
                        bucket=spending_bucket(desc),
                        reason="brokerage_outflow")
        if t in JOURNALED_TYPES:
            # Journal out of a brokerage sub-account — money staying inside
            # the household.
            return Flow(FLOW_TRANSFER, 0.0, reason="journal_out")
        # An outflow of a type we don't recognize. The previous code ignored
        # these entirely (they failed a type whitelist); calling them spending
        # would inflate the total on the strength of a type we've never seen.
        # Unclassified keeps them out of net but visible in the bracket.
        return Flow(FLOW_UNCLASSIFIED, 0.0, reason="brokerage_outflow_untyped")

    # ---- inflows ----
    if amt > 0:
        # Named counterparty brokerage/wire wins over any income signal:
        # money arriving from another of the user's investment accounts is a
        # transfer however it was delivered.
        if BROKERAGE_TRANSFER_RE.search(desc):
            return Flow(FLOW_TRANSFER, 0.0, reason="from_other_brokerage")
        if INCOME_RE.search(desc):
            return Flow(FLOW_INCOME, amt, reason="payroll_into_brokerage")
        if t in JOURNALED_TYPES:
            return Flow(FLOW_TRANSFER, 0.0, reason="journal_in")
        if INTERNAL_INCOMING_RE.search(desc):
            # The receiving leg of a move between the user's own Fidelity
            # accounts ("ROTH CONVERSION VS <acct>", "TRANSFERRED FROM").
            return Flow(FLOW_TRANSFER, 0.0, reason="fidelity_own_account")
        if t in CONTRIBUTION_IN_TYPES:
            # An external deposit with no payroll signal. Conservatively a
            # transfer-shaped unknown: counting it as income would inflate
            # savings on the strength of a description we don't recognize.
            return Flow(FLOW_UNCLASSIFIED, 0.0, reason="brokerage_inflow_unknown")
        return Flow(FLOW_UNCLASSIFIED, 0.0, reason="brokerage_inflow_untyped")

    return Flow(FLOW_UNCLASSIFIED, 0.0, reason="zero_amount")


def classify_simplefin(tx, account, tracked: TrackedCards, on_date=None,
                       rules=None, matched_refunds=None,
                       archived: Optional[bool] = None,
                       card_pairs: Optional[dict] = None,
                       own_deposits=None) -> Flow:
    """Classify one `SimpleFINTransactionRow`.

    `account` is its `SimpleFINAccountRow` (may be None if orphaned).
    `on_date` is the row's local calendar date; the caller already computes
    it, and it decides whether a card's charges exist yet.
    `matched_refunds` is the set of card-credit ids `matched_card_refunds`
    tied to an earlier charge; the classifier sees one row at a time.
    `archived` overrides `account.archived` — False for a copy in a merged
    duplicate group, whose rows count even if that copy is archived.
    `card_pairs` maps a pair id whose other leg is a card credit to
    `(issuer, card account id)`, so a paired bill payment gets a window
    check like an unpaired one, against that card's own window.
    `own_deposits` is the set of bank-inflow ids `matched_own_bank_deposits`
    tied to a brokerage withdrawal.
    """
    if on_date is None and getattr(tx, "posted", None) is not None:
        on_date = tx.posted.date()
    amt = tx.amount or 0.0
    desc = " ".join([tx.payee or "", tx.description or ""]).strip()
    kind = (getattr(account, "kind", None) or "other")
    category = (getattr(tx, "category", None) or "").strip().lower()

    if archived is None:
        archived = getattr(account, "archived", False)
    pid = getattr(tx, "transfer_pair_id", None)
    if pid:
        leg = None if archived else _paired_card_leg(pid, amt, card_pairs)
        if leg is not None and not tracked.account_tracked(leg[1], on_date):
            # A bill payment paired with its card's credit, made before we
            # hold that card's charges (or after its feed went quiet): a
            # spending proxy, exactly as if no pairer had fired.
            return _untracked_payment(leg[0], amt)
        return Flow(FLOW_TRANSFER, 0.0, reason="paired")

    # Archived accounts are excluded from the money math entirely. Their
    # charges leave spending, so their payments must leave transfers too.
    if archived:
        return Flow(FLOW_TRANSFER, 0.0, reason="archived_account")

    if getattr(tx, "pending", False):
        # Pending rows don't count. They can still vanish or be re-issued under a new id, and there is no delete
        # path for a transaction row, so a withdrawn hold would become a
        # permanent phantom. Net-zero-but-bracketed keeps them visible without
        # letting them move the total. Inert today — `sync_simplefin` never
        # requests pending rows — but it makes widening the sync safe.
        return Flow(FLOW_UNCLASSIFIED, 0.0, reason="pending")

    # User rules win over every heuristic below, but not over the structural
    # guards above (paired / archived / pending).
    ruled = _rule_flow(desc, amt, rules)
    if ruled is not None:
        return ruled

    if kind == "credit_card":
        if amt < 0:
            # This is where real spending lives.
            return Flow(FLOW_SPENDING, amt, bucket="card_spending",
                        reason="card_charge")
        # Positive on a card is a payment or a refund — never income.
        if CARD_PAYMENT_CREDIT_RE.search(desc):
            return Flow(FLOW_TRANSFER, 0.0, bucket="cc_payment",
                        reason="card_payment_received")
        if CARD_REFUND_RE.search(desc):
            # A genuine merchant refund offsets that month's spending.
            return Flow(FLOW_SPENDING, amt, bucket="card_spending",
                        reason="card_refund")
        if matched_refunds and getattr(tx, "id", None) in matched_refunds:
            # Banks post most refunds under the merchant's own name, so the
            # refund regex misses them; this one reverses an earlier charge
            # on the same card from the same merchant.
            return Flow(FLOW_SPENDING, amt, bucket="card_spending",
                        reason="card_refund_matched")
        # Unrecognized card credit. Deliberately net-zero rather than treated
        # as a refund: the two possibilities are wildly asymmetric in size.
        # A missed *payment* is thousands of dollars and, booked as a refund,
        # would SUBTRACT that from spending — worse than ignoring it. A missed
        # refund merely leaves spending overstated, and refunds that reverse
        # an earlier same-merchant charge are matched above. Both land in the
        # bracket, so neither hides.
        return Flow(FLOW_UNCLASSIFIED, 0.0, reason="card_credit_unknown")

    # ---- bank / other ----
    if amt < 0:
        issuer = cc_payment_issuer(desc)
        if issuer is not None:
            if tracked.is_tracked(issuer, on_date):
                return Flow(FLOW_TRANSFER, 0.0, bucket="cc_payment",
                            reason=f"cc_payment_tracked:{issuer}")
            return Flow(FLOW_SPENDING, amt, bucket="cc_payment_untracked",
                        reason=f"cc_payment_untracked:{issuer}")
        if BROKERAGE_TRANSFER_RE.search(desc) or BANK_TRANSFER_OUT_RE.search(desc):
            return Flow(FLOW_TRANSFER, 0.0, reason="bank_to_brokerage")
        bucket = "bank_debits" if kind == "bank" else "other_simplefin"
        return Flow(FLOW_SPENDING, amt, bucket=bucket, reason="bank_debit")

    if amt > 0:
        # Brokerage-named inflow first, for the same reason as above: a
        # transfer in from Fidelity is not a paycheck even if the bank
        # labelled it a direct deposit.
        if BROKERAGE_TRANSFER_RE.search(desc):
            return Flow(FLOW_TRANSFER, 0.0, reason="brokerage_to_bank")
        if INCOME_RE.search(desc) or category in ("income", "interest"):
            return Flow(FLOW_INCOME, amt, reason="bank_income")
        if own_deposits and getattr(tx, "id", None) in own_deposits:
            # The bank leg of a brokerage withdrawal to the user's own bank
            # (a wire whose text names only the sending bank). The brokerage
            # leg is already a transfer; this one must not read as income.
            return Flow(FLOW_TRANSFER, 0.0, reason="from_own_brokerage")
        return Flow(FLOW_UNCLASSIFIED, 0.0, reason="bank_inflow_unknown")

    return Flow(FLOW_UNCLASSIFIED, 0.0, reason="zero_amount")


# How far back a merchant-named card credit may reach for the charge it
# reverses.
REFUND_MATCH_DAYS = 120


def _merchant_key(desc: str) -> Optional[str]:
    """First six letters of a description, uppercased — enough to tie
    "ACME HOTEL 0123" to "ACME HOTEL 0456" while ignoring store
    numbers. Too few letters to say anything gives None."""
    letters = re.sub(r"[^A-Z]", "", (desc or "").upper())
    return letters[:6] if len(letters) >= 4 else None


def matched_card_refunds(transactions, accounts_by_id: dict,
                         rules=None, merged_into: Optional[dict] = None) -> set:
    """Ids of card credits that reverse an earlier charge on the same card.

    A credit qualifies when it isn't recognizably a payment, and an unpaired
    charge on the same (non-archived) card account, from the same merchant
    key, dated within `REFUND_MATCH_DAYS` before it, still has at least the
    credit's magnitude left unclaimed. Charges are consumed as they match,
    so two refunds can't both lean on one charge: an exact-amount charge is
    claimed first, else the smallest one that still fits, so a small refund
    can't eat the charge a later full reversal needs. An unmatched credit
    keeps the conservative net-zero treatment.

    `rules` are the compiled flow rules: a charge a rule takes out of
    spending was never counted, so a credit reversing it must not be
    subtracted from spending either; a credit a rule catches is classified
    by that rule and claims nothing.

    `transactions` must reach `REFUND_MATCH_DAYS` before the earliest credit
    of interest, or that credit's charge can't be seen.

    `merged_into` maps a superseded copy of a re-linked card to its kept
    copy (`superseded_copies`): copies of one card are one card here, so a
    refund on the live copy matches a charge only the older copy holds.
    Pass only the rows that count (minus `duplicate_copy_rows`), or a
    charge held by both copies would be matched twice.
    """
    from collections import defaultdict

    def _card(t) -> bool:
        a = accounts_by_id.get(t.account_id)
        return (a is not None and getattr(a, "kind", None) == "credit_card"
                and not getattr(a, "archived", False)
                and not getattr(t, "transfer_pair_id", None)
                and not getattr(t, "pending", False)
                and t.posted is not None)

    def _desc(t) -> str:
        return " ".join([t.payee or "", t.description or ""]).strip()

    merged_into = merged_into or {}

    def card_of(t) -> int:
        return merged_into.get(t.account_id, t.account_id)

    charges: dict[tuple, list] = defaultdict(list)
    credits = []
    for t in transactions:
        if not _card(t):
            continue
        amt = t.amount or 0.0
        desc = _desc(t)
        key = _merchant_key(desc)
        if key is None:
            continue
        ruled = _rule_flow(desc, amt, rules)
        if amt < 0:
            if ruled is None or ruled.flow == FLOW_SPENDING:
                charges[(card_of(t), key)].append([t.posted, -amt, -amt])
        elif (amt > 0 and ruled is None
              and not CARD_PAYMENT_CREDIT_RE.search(desc)
              and not _PAYMENT_WORD_RE.search(desc)):
            credits.append((t.posted, t.id or 0, t, key))

    out: set = set()
    for posted, _tid, t, key in sorted(credits, key=lambda c: (c[0], c[1])):
        amt = t.amount or 0.0
        fits = [ch for ch in charges.get((card_of(t), key), ())
                if ch[0] <= posted
                and posted - ch[0] <= timedelta(days=REFUND_MATCH_DAYS)
                and ch[1] + 0.005 >= amt]
        if not fits:
            continue
        # An untouched charge of exactly this amount is the one being
        # reversed; otherwise the tightest fit, most recent on a tie.
        ch = min(fits, key=lambda c: (abs(c[2] - amt) >= 0.005 or c[1] != c[2],
                                      c[1], -c[0].timestamp()))
        ch[1] -= amt
        out.add(t.id)
    return out


# How far apart a brokerage withdrawal and its bank deposit may post: the
# same window the cross-source card-payment pairer allows.
OWN_TRANSFER_MATCH_DAYS = 5


def matched_own_bank_deposits(withdrawals, deposits) -> set:
    """Ids of bank deposits that receive a brokerage withdrawal to the
    user's own bank.

    `withdrawals` are `(id, date, amount)` for brokerage outflows already
    classified `brokerage_to_own_bank`; `deposits` are `(id, date, amount)`
    for unpaired bank-account inflows nothing else places (they would be
    `bank_inflow_unknown`), so a payroll deposit of the same size is never
    claimed. The bank side of a wire names only the sending bank ("WIRE IN
    ... SND BK:ACME BANK"), so no regex can place it on its own — the
    brokerage leg is the evidence. A deposit matches a withdrawal of the
    same amount to the cent posted within `OWN_TRANSFER_MATCH_DAYS`, and
    only when each is the other's sole candidate: an ambiguous pair stays
    unclassified, and a deposit's answer depends only on rows within twice
    that span of it — never on how far the query happens to reach.
    """
    return set(_own_bank_matches(withdrawals, deposits))


def matched_own_bank_efts(withdrawals, deposits) -> set:
    """Ids of brokerage EFTs that went to the user's own bank: the mirror of
    `matched_own_bank_deposits`, by the same match.

    Fidelity's side of an EFT says only "Electronic Funds Transfer Paid", so
    it reads as spending; the bank's side names the brokerage. `withdrawals`
    are the EFTs nothing else places, `deposits` the bank inflows classified
    `brokerage_to_bank`.
    """
    return set(_own_bank_matches(withdrawals, deposits).values())


def _own_bank_matches(withdrawals, deposits) -> dict:
    """Deposit id → withdrawal id; see `matched_own_bank_deposits`."""
    by_w: dict = {}
    by_d: dict = {}
    for wid, wd, wamt in withdrawals:
        cents = round(abs(wamt or 0.0) * 100)
        if not cents:
            continue
        for did, dd, damt in deposits:
            if (round((damt or 0.0) * 100) == cents
                    and abs((dd - wd).days) <= OWN_TRANSFER_MATCH_DAYS):
                by_w.setdefault(wid, set()).add(did)
                by_d.setdefault(did, set()).add(wid)
    return {did: next(iter(ws)) for did, ws in by_d.items()
            if len(ws) == 1 and len(by_w[next(iter(ws))]) == 1}


# ---------------------------------------------------------------------
# Duplicate-account detection
# ---------------------------------------------------------------------
# A duplicate copy this far behind the freshest one has stopped syncing.
STALE_ACCOUNT_DAYS = 7


def _dup_key(a) -> tuple:
    return (_norm(getattr(a, "name", None)),
            (getattr(a, "currency", None) or "USD").upper(),
            getattr(a, "kind", None))


# An account-number mask in the name ("Store Card (0000)"): a run of
# at least three digits. Two connections at different institutions
# exposing an account of the same name AND the same mask are one card.
_ACCOUNT_MASK_RE = re.compile(r"\d{3,}")

# A long number in a description, which one copy of a feed may show in full
# and another partly masked: "5550001234" / "XXXXXX1234".
_LONG_NUMBER_RE = re.compile(r"[\dX]+(?=\d{4}\b)")

# Accounts whose names differ only in the card number are one replaced card
# if at least this many rows, and this share of the old number's rows from
# the dates both cover, are on both.
REPLACED_MIN_ROWS = 5
REPLACED_MIN_OVERLAP = 0.9


def _product_key(a) -> Optional[tuple]:
    """What a card keeps when its number is replaced: institution, currency,
    kind and the name without its account-number mask. None when the name
    has no mask, or is nothing else."""
    name = getattr(a, "name", None) or ""
    bare = _norm(_ACCOUNT_MASK_RE.sub("", name))
    if not bare or not _ACCOUNT_MASK_RE.search(name):
        return None
    return (_norm(getattr(a, "org_name", None)), *_dup_key(a)[1:], bare)


def duplicate_candidates(accounts) -> list:
    """The accounts that share a name, or a name but for the card number,
    with another: the only ones whose rows are worth comparing."""
    from collections import Counter

    names = Counter(_dup_key(a) for a in accounts)
    products = Counter(k for k in map(_product_key, accounts) if k)
    return [a for a in accounts
            if names[_dup_key(a)] > 1 or products[_product_key(a)] > 1]


def _dup_signature(t) -> tuple:
    return (
        (t.posted.date().isoformat() if getattr(t, "posted", None) else ""),
        round(t.amount or 0.0, 2),
        _LONG_NUMBER_RE.sub("", (t.description or "").strip()[:40]),
    )


def find_duplicate_accounts(accounts, transactions) -> list[dict]:
    """Group SimpleFIN accounts that look like the same real-world account.

    Re-authorizing an institution (or connecting a store card under two
    issuers) makes SimpleFIN expose one account under two ids. Both then
    sync, and every charge is counted twice — silently, because nothing
    compares accounts to each other.

    A replaced card does the same under a new number, so its two names
    differ: those are grouped only when their rows say so too
    (`_same_replaced_card`), because two cards of one kind are common.

    Grouping key is normalized (name, currency, kind); within a group we
    report how many transactions are identical on (stored UTC date,
    amount, description but for masked digits) so the caller can tell a true
    duplicate from two genuinely distinct same-named accounts. UTC is fine
    here because both copies of a duplicated row carry the same timestamp —
    the comparison is between accounts, never against a calendar month.
    """
    from collections import defaultdict

    by_key: dict[tuple, list] = defaultdict(list)
    for a in accounts:
        by_key[_dup_key(a)].append(a)

    rows_by_acct: dict[int, list] = defaultdict(list)
    # Most recent sign of life per account: its bridge balance date or its
    # newest transaction, whichever is later.
    last_seen: dict[int, datetime] = {}

    def _seen(aid, dt):
        if dt is None:
            return
        dt = dt.replace(tzinfo=None)
        if aid not in last_seen or dt > last_seen[aid]:
            last_seen[aid] = dt

    for a in accounts:
        _seen(a.id, getattr(a, "balance_date", None))
    for t in transactions:
        _seen(t.account_id, getattr(t, "posted", None))
        rows_by_acct[t.account_id].append(_dup_signature(t))
    tx_by_acct = {aid: set(sigs) for aid, sigs in rows_by_acct.items()}

    def _first_row(a) -> str:
        return min((s[0] for s in rows_by_acct.get(a.id, ())), default="")

    # A replaced card: fold the old number's group into the new one's.
    by_product: dict[tuple, list] = defaultdict(list)
    for key, group in by_key.items():
        product = _product_key(group[0])
        if product:
            by_product[product].append(key)
    for keys in by_product.values():
        keys.sort(key=lambda k: max(map(_first_row, by_key[k])))
        for i, old in enumerate(keys):
            new = next((n for n in keys[i + 1:] if any(
                _same_replaced_card(rows_by_acct.get(a.id, []), rows_by_acct.get(b.id, []))
                for a in by_key[old] for b in by_key[n]
                if _product_key(a) == _product_key(b))), None)
            if new is not None:
                by_key[new].extend(by_key.pop(old))

    out: list[dict] = []
    for key, group in by_key.items():
        if len(group) < 2:
            continue
        replaced = len({_dup_key(a) for a in group}) > 1
        # Prefer the copy that is still updating: after a re-link the old
        # connection goes quiet, and keeping it means every new transaction
        # and balance is lost — even if it holds more history, and even if
        # the live copy was (mistakenly) archived. Then a non-archived copy,
        # then the most history. Of a replaced card, the new number, which
        # starts later, even while the old one still updates.
        freshest = max((last_seen.get(a.id) for a in group if a.id in last_seen),
                       default=None)

        def _stale(a) -> bool:
            seen = last_seen.get(a.id)
            return freshest is not None and (
                seen is None or freshest - seen > timedelta(days=STALE_ACCOUNT_DAYS)
            )

        group = sorted(
            group,
            key=lambda a: (bool(getattr(a, "archived", False)),
                           -len(tx_by_acct.get(a.id, ())), a.id),
        )
        if replaced:
            group.sort(key=_first_row, reverse=True)
        group.sort(key=_stale)
        canonical = group[0]
        # Require some genuine overlap before calling them duplicates —
        # two distinct accounts can share a generic name ("Checking").
        canon_sigs = tx_by_acct.get(canonical.id, set())
        if not any(
            tx_by_acct.get(a.id, set()) & canon_sigs
            for a in group[1:]
        ):
            continue
        members = []
        for a in group:
            sigs = tx_by_acct.get(a.id, set())
            overlap = len(sigs & tx_by_acct.get(canonical.id, set())) if a.id != canonical.id else len(sigs)
            members.append({
                "account_id": a.id,
                "name": a.name,
                "org_name": getattr(a, "org_name", None),
                "archived": bool(getattr(a, "archived", False)),
                "transactions": len(sigs),
                "overlap_with_canonical": overlap,
                "unique_to_this": len(sigs - tx_by_acct.get(canonical.id, set())) if a.id != canonical.id else 0,
                "is_canonical": a.id == canonical.id,
            })
        out.append({
            "name": canonical.name,
            "kind": key[2],
            "suggested_keep": canonical.id,
            "suggested_archive": [a.id for a in group[1:]],
            "accounts": members,
        })
    return out


def seed_default_flow_rules(session) -> int:
    """Insert any `DEFAULT_FLOW_RULES` not already present, matched on
    (pattern, flow). Idempotent, and deliberately does NOT resurrect a
    default the user deleted on purpose — deletion is how you turn one off.

    Returns the number of rows inserted.
    """
    from sqlmodel import select

    from ..db.models import FlowRuleRow

    existing = {
        (r.pattern, r.flow)
        for r in session.exec(select(FlowRuleRow)).all()
    }
    # A wiped table is a fresh install; a populated one that's merely missing
    # a default means the user removed it. Only seed when empty.
    if existing:
        return 0
    inserted = 0
    for priority, pattern, flow, applies_to, note in DEFAULT_FLOW_RULES:
        session.add(FlowRuleRow(
            pattern=pattern, flow=flow, applies_to=applies_to,
            priority=priority, source="default", note=note,
        ))
        inserted += 1
    if inserted:
        session.commit()
    return inserted


# A copy merges into the kept copy only if at least this share of its rows
# dated while both copies were syncing are also on the kept copy.
MERGE_MIN_OVERLAP = 0.5

def _merges_into(copy_rows: list, kept_rows: list,
                 min_overlap: float = MERGE_MIN_OVERLAP) -> bool:
    """True when `copy_rows` look like the same account's feed as
    `kept_rows`: over the dates both copies cover, at least `min_overlap`
    of the copy's rows (as a multiset of `_dup_signature`s) are on the kept
    copy too."""
    from collections import Counter

    if not copy_rows or not kept_rows:
        return False
    lo = max(min(s[0] for s in copy_rows), min(s[0] for s in kept_rows))
    hi = min(max(s[0] for s in copy_rows), max(s[0] for s in kept_rows))
    shared = Counter(s for s in copy_rows if lo <= s[0] <= hi)
    if not shared:
        return False
    kept = Counter(s for s in kept_rows if lo <= s[0] <= hi)
    matched = sum((shared & kept).values())
    return matched >= min_overlap * sum(shared.values())


def _same_replaced_card(old_rows: list, new_rows: list) -> bool:
    """True when two numbers of one card product hold one card's rows: the
    issuer replaced the number and the feed carries recent rows on both."""
    from collections import Counter

    common = sum((Counter(old_rows) & Counter(new_rows)).values())
    return (common >= REPLACED_MIN_ROWS
            and _merges_into(old_rows, new_rows, REPLACED_MIN_OVERLAP))


def merged_duplicate_groups(accounts, transactions) -> list[dict]:
    """The `find_duplicate_accounts` groups the money math counts as ONE
    account: those with at least one non-archived copy.

    After a re-link the live copy may be the archived one, and the dead copy
    may hold history the live one lacks — so no archive flag is right on its
    own: archive the dead copy and its unique history vanishes; archive the
    live copy and every new transaction and balance does. Merged, the kept
    (freshest) copy counts in full, whatever its flag, and the other copies
    add only the rows it doesn't already hold. A group whose every copy is
    archived stays excluded, so archiving a closed account still works.

    Stricter than the advisory detector, because a merge drops a balance: a
    copy merges only if most of its rows from the dates both copies cover
    are on the kept copy too (`_merges_into`) and it is at the kept copy's
    institution. A copy under a different institution — one store card
    reachable through two issuer connections, e.g. 'Acme Store Card
    (0000)' under both 'Acme Bank' and 'Other Bank' — merges only when
    the name carries an account-number mask and EVERY one of its rows from
    the shared dates is on the kept copy. Two same-named accounts at
    different banks ('Savings', 'Rewards Card') that once shared an interest
    posting or a bill, or a third same-named account with no overlap, stay
    separate accounts.
    """
    from collections import defaultdict

    sigs: dict[int, list] = defaultdict(list)
    for t in transactions:
        sigs[t.account_id].append(_dup_signature(t))
    out: list[dict] = []
    for g in find_duplicate_accounts(accounts, transactions):
        keep = g["suggested_keep"]
        org = {m["account_id"]: _norm(m["org_name"]) for m in g["accounts"]}
        masked = bool(_ACCOUNT_MASK_RE.search(g["name"] or ""))

        def _same_account(aid) -> bool:
            if org[aid] == org[keep]:
                return _merges_into(sigs[aid], sigs[keep])
            return masked and _merges_into(sigs[aid], sigs[keep], 1.0)

        merged = [aid for aid in g["suggested_archive"] if _same_account(aid)]
        members = [m for m in g["accounts"]
                   if m["account_id"] == keep or m["account_id"] in merged]
        if not merged or all(m["archived"] for m in members):
            continue
        out.append({**g, "suggested_archive": merged, "accounts": members})
    return out


def superseded_copies(groups) -> dict[int, int]:
    """Non-kept copy id → kept copy id, across merged groups."""
    return {aid: g["suggested_keep"]
            for g in groups for aid in g["suggested_archive"]}


def balance_account_ids(accounts, groups) -> set[int]:
    """SimpleFIN accounts whose balance counts: the non-archived ones, with
    each merged group represented by its kept copy alone (a dead copy's
    frozen balance must not count, and the live one must even if archived).
    """
    superseded = superseded_copies(groups)
    kept = {g["suggested_keep"] for g in groups}
    return {a.id for a in accounts
            if (not getattr(a, "archived", False) or a.id in kept)
            and a.id not in superseded}


def duplicate_copy_rows(groups, transactions) -> dict[int, int]:
    """Transaction id → account id of the copy its counted twin is on, for
    rows of a merged group that another copy already counts.

    The one rule for "which copy of a re-linked account's row counts", used
    by the ledger (`duplicate_of:` rows) and by the views that read
    SimpleFIN rows directly (`sf_eligible`).

    Matched as a multiset on the `find_duplicate_accounts` signature: each
    signature counts as many times as the copy holding it most often holds
    it — two identical same-day coffees on one account are two coffees. The
    kept copy's rows count; each older copy (in order) adds only the rows
    beyond what the copies before it hold. Then a transfer-paired row always
    counts (pairing may have picked either copy's leg, and the pair is what
    makes it a transfer): if it landed among the duplicates it swaps places
    with an unpaired twin on another copy, the kept copy's first. Every row
    sharing a signature carries the same UTC date, so a caller passing a
    date-windowed set gets the same answer for any row whose whole UTC day
    is in that set.
    """
    from collections import defaultdict

    def _paired(r) -> bool:
        return bool(getattr(r, "transfer_pair_id", None))

    out: dict[int, int] = {}
    for g in groups:
        order = [g["suggested_keep"], *g["suggested_archive"]]
        rank = {aid: i for i, aid in enumerate(order)}
        rows_by_sig: dict[tuple, dict] = defaultdict(lambda: defaultdict(list))
        for t in transactions:
            if t.account_id in rank:
                rows_by_sig[_dup_signature(t)][t.account_id].append(t)
        for by_copy in rows_by_sig.values():
            counted: list = []
            dup: list = []
            before = 0     # most rows any earlier copy holds
            for aid in order:
                mine = sorted(by_copy.get(aid, ()), key=lambda r: r.id or 0)
                dup.extend(mine[:before])
                counted.extend(mine[before:])
                before = max(before, len(mine))
            for r in [d for d in dup if _paired(d)]:
                swap = next((c for c in counted if not _paired(c)
                             and c.account_id != r.account_id), None)
                if swap is None:
                    continue
                counted.remove(swap)
                dup.remove(r)
                counted.append(r)
                dup.append(swap)
            for r in dup:
                twins = [c for c in counted if c.account_id != r.account_id] or counted
                twin = min(twins, key=lambda c: (not _paired(c), rank[c.account_id],
                                                 c.id or 0))
                out[r.id] = twin.account_id
    return out
