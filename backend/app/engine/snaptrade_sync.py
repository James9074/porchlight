"""SnapTrade client wrapper + sync logic.

All network I/O goes through this module so the rest of the app is testable
without hitting the real API.
"""
from __future__ import annotations
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Optional, Protocol

from ..util.time import today_local


@dataclass
class SyncResult:
    accounts_upserted: int = 0
    positions_upserted: int = 0
    activities_inserted: int = 0
    snapshots_taken: int = 0
    errors: list[str] = field(default_factory=list)


# Protocol so tests can substitute a fake with the same surface.
class SnapTradeAPI(Protocol):
    def list_accounts(self) -> list[dict]: ...
    def get_holdings(self, account_id: str) -> dict: ...
    def get_activities(self, account_ids: list[str], start: date, end: date) -> list[dict]: ...


class SnapTradeClient(SnapTradeAPI):
    """Real SnapTrade client. Reads credentials from env."""
    def __init__(self, client_id: Optional[str] = None,
                 consumer_key: Optional[str] = None,
                 user_id: Optional[str] = None,
                 user_secret: Optional[str] = None):
        self.client_id = client_id or os.environ.get("SNAPTRADE_CLIENT_ID", "")
        self.consumer_key = consumer_key or os.environ.get("SNAPTRADE_CONSUMER_KEY", "")
        self.user_id = user_id or os.environ.get("SNAPTRADE_USER_ID", "")
        self.user_secret = user_secret or os.environ.get("SNAPTRADE_USER_SECRET", "")
        self._snap = None

    def _client(self):
        if self._snap is None:
            from snaptrade_client import SnapTrade
            if not (self.client_id and self.consumer_key):
                raise RuntimeError("SnapTrade credentials not configured")
            self._snap = SnapTrade(
                client_id=self.client_id, consumer_key=self.consumer_key
            )
        return self._snap

    def _ensure_user(self) -> None:
        if not (self.user_id and self.user_secret):
            raise RuntimeError("SnapTrade user not configured (SNAPTRADE_USER_ID/SECRET)")

    def list_accounts(self) -> list[dict]:
        self._ensure_user()
        return self._client().account_information.list_user_accounts(
            user_id=self.user_id, user_secret=self.user_secret
        ).body

    def get_holdings(self, account_id: str) -> dict:
        self._ensure_user()
        return self._client().account_information.get_user_holdings(
            account_id=account_id, user_id=self.user_id, user_secret=self.user_secret
        ).body

    def get_activities(self, account_ids: list[str], start: date, end: date) -> list[dict]:
        self._ensure_user()
        ids_str = ",".join(account_ids) if account_ids else None
        kwargs = dict(
            user_id=self.user_id, user_secret=self.user_secret,
            start_date=start.isoformat(), end_date=end.isoformat(),
        )
        if ids_str:
            kwargs["accounts"] = ids_str
        return self._client().transactions_and_reporting.get_activities(**kwargs).body

    def get_login_url(self, broker: Optional[str] = None,
                      immediate_redirect: bool = True) -> str:
        """Return a single-use URL to SnapTrade's Connection Portal.

        Visit this URL in a browser to add a brokerage connection or edit
        an existing one (e.g. authorize additional Fidelity accounts).
        The URL is single-use; generate a fresh one for each session. It asks
        for a read-only connection: the app never trades.
        """
        self._ensure_user()
        body: dict = {"connectionType": "read"}
        if broker:
            body["broker"] = broker
        # Ask the portal to return here when done; the app can just reload.
        resp = self._client().authentication.login_snap_trade_user(
            user_id=self.user_id,
            user_secret=self.user_secret,
            body=body,
        )
        data = resp.body if hasattr(resp, "body") else resp
        if isinstance(data, dict):
            return data.get("redirectURI") or data.get("redirect_uri") or ""
        return str(data)

    def list_connections(self) -> list[dict]:
        """List brokerage authorizations (one per connected institution)."""
        self._ensure_user()
        return self._client().connections.list_brokerage_authorizations(
            user_id=self.user_id, user_secret=self.user_secret,
        ).body

    def remove_connection(self, authorization_id: str) -> None:
        """Disconnect a brokerage. Accounts tied to it will stop syncing."""
        self._ensure_user()
        self._client().connections.remove_brokerage_authorization(
            authorization_id=authorization_id,
            user_id=self.user_id, user_secret=self.user_secret,
        )


# The SDK sends userId/userSecret/clientId as query parameters, and a
# connection-level failure (DNS blip, reset, retries exhausted) raises
# urllib3's MaxRetryError whose str() embeds the full request URL. Same risk
# as simplefin_sync._scrub_url: anything formatted from a SnapTrade exception
# into sync errors, HTTP details or logs goes through this first.
_SNAPTRADE_CRED_RE = re.compile(
    r"(userSecret|userId|clientId|consumerKey|signature)=[^&\s'\"()]+"
)


def scrub_snaptrade(e: object) -> str:
    msg = _SNAPTRADE_CRED_RE.sub(r"\1=REDACTED", str(e))
    for secret in (os.environ.get("SNAPTRADE_USER_SECRET"),
                   os.environ.get("SNAPTRADE_CONSUMER_KEY")):
        if secret:
            msg = msg.replace(secret, "REDACTED")
    return msg


class _ScrubSnapTradeLog(logging.Filter):
    """urllib3 logs each retry ('Retrying ... after connection broken by
    ...: /api/v1/accounts?userId=...&userSecret=...') at WARNING, so the
    same network failure would put the secret in the container logs."""
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = scrub_snaptrade(record.getMessage())
        record.args = None
        return True


for _name in ("urllib3.connectionpool", "urllib3.util.retry"):
    logging.getLogger(_name).addFilter(_ScrubSnapTradeLog())


# -----------------------------------------------------------------------
# Pure sync logic (DB ops). Takes an API protocol so it's testable.
# -----------------------------------------------------------------------
def _classify_position(p: dict) -> str:
    if p.get("cash_equivalent"):
        return "cash"
    sym = (p.get("symbol") or {}).get("symbol") or {}
    type_code = ((sym.get("type") or {}).get("code") or "").lower()
    desc = (sym.get("description") or "").lower()
    if "money market" in desc or type_code == "mmf":
        return "cash"
    if "bond" in desc or "treasury" in desc or type_code in ("bond", "bd", "trs"):
        return "bond"
    if type_code in ("et", "etf", "cs", "common", "oef", "cef", "adr"):
        return "equity"
    return "other"


# Tax-advantaged retirement vehicles, as classified by _guess_account_type.
# Kept next to the classifier so the two can't drift: /networth splits
# brokerage into retirement vs taxable for the by-source breakdown using
# this set, and anything not listed here counts as taxable.
RETIREMENT_ACCOUNT_TYPES = {
    "roth_ira", "traditional_401k", "traditional_ira", "employer_plan",
}

# Employer retirement plans whose names say neither 401 nor IRA: a
# "Retirement Savings Plan (RSP)", a "Retirement Trust", 403(b)/457(b), thrift/pension plans. Not a
# bare "savings plan" (529s and HSAs use it), and 403/457 need their "(b)"
# so an account number containing them can't match.
_EMPLOYER_PLAN_RE = re.compile(
    r"\b(?:rsp|retirement|pension|thrift"
    r"|403\s*\(?b\)?|457\s*\(?b\)?)(?!\w)"
)


def _guess_account_type(name: str) -> str:
    n = (name or "").lower()
    if "roth" in n:
        return "roth_ira"
    if "401" in n:
        return "traditional_401k"
    if "529" in n:
        return "529"
    if "ira" in n:
        return "traditional_ira"
    if _EMPLOYER_PLAN_RE.search(n):
        return "employer_plan"
    if "brokerage" in n or "individual" in n:
        return "taxable"
    return "other"


def _needs_type_guess(row) -> bool:
    """An unclassified ('other'/empty) row the user hasn't typed by hand."""
    return (row.type or "other") == "other" and not row.type_manual


def reclassify_account_types(session) -> int:
    """Re-run the classifier over unclassified rows. Idempotent; runs at
    startup so closed accounts SnapTrade no longer lists (rolled-over
    employer plans) pick up classifier improvements too. /networth reads
    the type live, so history re-splits on its own."""
    from sqlmodel import select
    from ..db.models import AccountRow
    changed = 0
    for row in session.exec(select(AccountRow)).all():
        if _needs_type_guess(row):
            guess = _guess_account_type(row.name)
            if guess != (row.type or ""):
                row.type = guess
                session.add(row)
                changed += 1
    if changed:
        session.commit()
    return changed


def _balance_amount(a: dict) -> Optional[float]:
    """SnapTrade's reported account balance, or None when it sent none.
    `total` can be null (the SDK models it as nullable) for connections
    that haven't refreshed."""
    try:
        total = (a.get("balance") or {}).get("total") or {}
        raw = total.get("amount")
        return float(raw) if raw is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _reported_cash(holdings: dict) -> Optional[float]:
    """USD cash SnapTrade lists under holdings['balances'] (outside
    positions), or None when it lists none."""
    total: Optional[float] = None
    for b in holdings.get("balances") or []:
        try:
            code = ((b.get("currency") or {}).get("code") or "USD").upper()
            if code == "USD" and b.get("cash") is not None:
                total = (total or 0.0) + float(b["cash"])
        except (AttributeError, TypeError, ValueError):
            continue
    return total


def _cash_gap(holdings: dict) -> tuple[float, float, float]:
    """(gap, reported cash, value of everything else). The gap is how much
    more the cash funds hold than the reported cash, which counts every fund
    SnapTrade flags `cash_equivalent`. All zero when it can't be worked out.
    """
    reported = _reported_cash(holdings)
    positions = holdings.get("positions")
    if reported is None or not isinstance(positions, list):
        return 0.0, 0.0, 0.0
    funds = other = 0.0
    for p in positions:
        units = float(p.get("units") or p.get("fractional_units") or 0)
        price = float(p.get("price") or 0)
        if units and price <= 0:
            return 0.0, 0.0, 0.0
        if p.get("cash_equivalent"):
            funds += units * price
        else:
            other += units * price
    gap = funds - reported
    return (gap, reported, other) if gap >= 0.01 else (0.0, 0.0, 0.0)


def _unsettled_debit(holdings: dict, balance: Optional[float]) -> float:
    """Cash already spent that the sweep fund still shows.

    A buy's shares appear on the trade date, but Fidelity debits SPAXX only
    when the trade settles a business day later, so for that day positions
    count both the shares and the cash that paid for them. SnapTrade's
    reported cash is already net of it.

    The gap alone could be a bad cash figure, so it counts only when the
    account's balance equals the other positions plus the reported cash.
    """
    gap, reported, other = _cash_gap(holdings)
    if not gap or balance is None:
        return 0.0
    tolerance = min(max(1.0, gap * 0.01), gap / 2)
    return gap if abs(balance - (other + reported)) <= tolerance else 0.0


def sync_accounts_and_positions(session, api: SnapTradeAPI) -> SyncResult:
    """Upsert accounts + replace current positions from SnapTrade.

    Takes a session + an API implementation. Returns a SyncResult.
    """
    from sqlmodel import select
    from ..db.models import AccountRow, PositionRow, SnapshotRow
    result = SyncResult()

    try:
        accounts = api.list_accounts()
    except Exception as e:
        result.errors.append(f"list_accounts failed: {scrub_snaptrade(e)}")
        return result

    # All network I/O happens before the first DB write. Once the loop
    # below flushes, SQLite's write lock is held until the commit, so a
    # holdings call inside it would block every other writer for the
    # whole sync (500 'database is locked').
    holdings_by_sid: dict[str, Any] = {}
    for a in accounts:
        sid = a.get("id")
        if not sid:
            continue
        try:
            holdings_by_sid[sid] = api.get_holdings(sid)
        except Exception as e:
            holdings_by_sid[sid] = e

    # The balances above were cached by the previous pull; get_holdings had
    # SnapTrade pull again. Only an unsettled buy needs the matching ones.
    fresh: dict[str, Optional[float]] = {}
    if any(isinstance(h, dict) and _cash_gap(h)[0] for h in holdings_by_sid.values()):
        try:
            fresh = {a["id"]: _balance_amount(a) for a in api.list_accounts() if a.get("id")}
        except Exception as e:
            result.errors.append(f"list_accounts failed: {scrub_snaptrade(e)}")

    for a in accounts:
        sid = a.get("id")
        if not sid:
            continue
        existing = session.exec(
            select(AccountRow).where(AccountRow.snaptrade_id == sid)
        ).first()
        balance_amount = _balance_amount(a)
        if balance_amount is None:
            result.errors.append(
                f"account {sid}: no balance reported; keeping the previous total"
            )
        name = a.get("name") or ""
        if existing is None:
            row = AccountRow(
                snaptrade_id=sid,
                name=name,
                number=a.get("number") or "",
                institution=a.get("institution_name") or "",
                type=_guess_account_type(name),
                total=balance_amount or 0.0,
                last_synced=datetime.now(timezone.utc),
            )
            session.add(row)
            session.flush()
            account_row = row
        else:
            existing.name = name
            existing.number = a.get("number") or existing.number
            existing.institution = a.get("institution_name") or existing.institution
            if balance_amount is not None:
                existing.total = balance_amount
            existing.last_synced = datetime.now(timezone.utc)
            if _needs_type_guess(existing):
                existing.type = _guess_account_type(name)
            session.add(existing)
            account_row = existing
        result.accounts_upserted += 1

        holdings = holdings_by_sid[sid]
        if isinstance(holdings, Exception):
            result.errors.append(f"get_holdings {sid} failed: {scrub_snaptrade(holdings)}")
            continue

        # Only replace positions when SnapTrade affirmatively returned a list.
        # If the response shape is unexpected (missing key, None) we LEAVE
        # existing positions intact — treating a missing payload as "no change"
        # rather than "positions are now empty" prevents wiping data on
        # transient API issues.
        positions_raw = holdings.get("positions") if isinstance(holdings, dict) else None
        if not isinstance(positions_raw, list):
            result.errors.append(
                f"get_holdings {sid}: 'positions' key missing or not a list; "
                f"skipping position replace (existing data preserved)"
            )
            # Still take a snapshot using the reported balance so the time series
            # doesn't have a hole — but skip the position rebuild.
            if balance_amount is None:
                continue
            today = today_local()
            existing_snap = session.exec(
                select(SnapshotRow).where(
                    SnapshotRow.snapshot_date == today,
                    SnapshotRow.account_id == account_row.id,
                )
            ).first()
            if existing_snap:
                existing_snap.total = balance_amount
                session.add(existing_snap)
            else:
                session.add(SnapshotRow(
                    snapshot_date=today, account_id=account_row.id,
                    total=balance_amount, cash=0, equity=0, bond=0, other=0,
                ))
            result.snapshots_taken += 1
            continue

        # Delete existing positions for this account, replace with fresh set
        for old in session.exec(
            select(PositionRow).where(PositionRow.account_id == account_row.id)
        ).all():
            session.delete(old)
        session.flush()

        # Aggregate by symbol (SnapTrade can return split entries)
        from collections import defaultdict
        agg = defaultdict(lambda: {
            "units": 0.0, "price": 0.0, "basis_cost": 0.0,
            "cash_eq": False, "desc": "", "cat": "other",
        })
        for p in positions_raw:
            sym_obj = (p.get("symbol") or {}).get("symbol") or {}
            sym = sym_obj.get("symbol") or ""
            if not sym:
                continue
            units = float(p.get("units") or p.get("fractional_units") or 0)
            price = float(p.get("price") or 0)
            basis = float(p.get("average_purchase_price") or 0)
            a = agg[sym]
            a["units"] += units
            a["price"] = price
            a["basis_cost"] += units * basis
            a["cash_eq"] = a["cash_eq"] or bool(p.get("cash_equivalent"))
            a["desc"] = sym_obj.get("description") or a["desc"]
            a["cat"] = _classify_position(p)

        # Take unsettled buys out of the sweep fund itself rather than out of
        # this total: the live quotes, idle cash, runway and the history
        # rewind all add positions up. Each fund keeps a cent, so the rewind
        # still knows it as a cash fund.
        debit = _unsettled_debit(holdings, fresh.get(sid))
        for d in agg.values():
            value = d["units"] * d["price"]
            take = min(debit, value - 0.01)
            if not d["cash_eq"] or take <= 0:
                continue
            kept = 1 - take / value
            d["units"] *= kept
            d["basis_cost"] *= kept
            debit -= take

        cash_total = equity_total = bond_total = other_total = 0.0
        priced = False
        unpriced: list[str] = []
        for sym, d in agg.items():
            value = d["units"] * d["price"]
            if d["units"] == 0:
                continue
            if d["price"] <= 0:
                unpriced.append(sym)
            avg_cost = (d["basis_cost"] / d["units"]) if d["units"] else 0
            pos = PositionRow(
                account_id=account_row.id,
                symbol=sym,
                description=d["desc"],
                category=d["cat"],
                units=d["units"],
                price=d["price"],
                avg_cost=avg_cost,
                cash_equivalent=d["cash_eq"],
            )
            session.add(pos)
            result.positions_upserted += 1
            priced = True
            if d["cat"] == "cash":
                cash_total += value
            elif d["cat"] == "equity":
                equity_total += value
            elif d["cat"] == "bond":
                bond_total += value
            else:
                other_total += value

        # With positions in hand the total is their sum, so it always equals
        # the snapshot's own buckets. SnapTrade's 'balance' is priced at a
        # different (usually older) time than the holdings, and an account
        # reconcile can't price (the 529) would otherwise keep that lag
        # forever. Fidelity's cash is already a position (SPAXX), so only
        # reported cash beyond the cash positions is added, capped at the
        # part of 'balance' the positions don't explain.
        if priced and not unpriced:
            positions_total = cash_total + equity_total + bond_total + other_total
            extra_cash = (_reported_cash(holdings) or 0.0) - cash_total
            if balance_amount is not None:
                extra_cash = min(extra_cash, balance_amount - positions_total)
            cash_total += max(extra_cash, 0.0)
            snap_total = cash_total + equity_total + bond_total + other_total
            account_row.total = snap_total
            session.add(account_row)
        elif balance_amount is not None:
            # A position without a price can't be valued, so its share of
            # the balance is booked as 'other' rather than as $0.
            if unpriced:
                result.errors.append(
                    f"get_holdings {sid}: no price for {', '.join(sorted(unpriced))}; "
                    f"using the reported balance"
                )
            snap_total = balance_amount
            other_total += max(
                snap_total - (cash_total + equity_total + bond_total + other_total), 0.0)
        else:
            continue

        # Take a snapshot for today (upsert on (date, account_id))
        today = today_local()
        existing_snap = session.exec(
            select(SnapshotRow).where(
                SnapshotRow.snapshot_date == today,
                SnapshotRow.account_id == account_row.id,
            )
        ).first()
        if existing_snap:
            existing_snap.total = snap_total
            existing_snap.cash = cash_total
            existing_snap.equity = equity_total
            existing_snap.bond = bond_total
            existing_snap.other = other_total
            session.add(existing_snap)
        else:
            session.add(SnapshotRow(
                snapshot_date=today, account_id=account_row.id,
                total=snap_total, cash=cash_total,
                equity=equity_total, bond=bond_total, other=other_total,
            ))
        result.snapshots_taken += 1

    session.commit()
    return result


def sync_activities(session, api: SnapTradeAPI,
                    start: Optional[date] = None,
                    end: Optional[date] = None) -> SyncResult:
    """Pull activities from SnapTrade and upsert by SnapTrade's id."""
    from sqlmodel import select
    from ..db.models import AccountRow, ActivityRow
    result = SyncResult()

    accounts = session.exec(select(AccountRow)).all()
    if not accounts:
        return result

    account_sids = [a.snaptrade_id for a in accounts]
    by_sid = {a.snaptrade_id: a for a in accounts}

    if end is None:
        end = today_local()
    if start is None:
        start = date(2020, 1, 1)

    try:
        acts = api.get_activities(account_sids, start, end)
    except Exception as e:
        result.errors.append(f"get_activities failed: {scrub_snaptrade(e)}")
        return result

    for a in acts:
        aid = a.get("id")
        if not aid:
            continue
        # Skip if already in DB
        existing = session.exec(
            select(ActivityRow).where(ActivityRow.snaptrade_id == aid)
        ).first()
        if existing:
            continue
        acct_obj = a.get("account") or {}
        acct_sid = acct_obj.get("id")
        acct_row = by_sid.get(acct_sid)
        if not acct_row:
            continue
        td = a.get("trade_date") or a.get("settlement_date") or ""
        sd = a.get("settlement_date") or None
        if not td:
            continue
        try:
            trade_date = date.fromisoformat(td[:10])
            settle_date = date.fromisoformat(sd[:10]) if sd else None
        except Exception:
            continue
        sym_obj = a.get("symbol") or {}
        symbol = sym_obj.get("symbol") if isinstance(sym_obj, dict) else None
        # Amount is "net cash impact" in the account's currency
        try:
            amount = float(a.get("amount")) if a.get("amount") is not None else None
        except Exception:
            amount = None
        try:
            units = float(a.get("units")) if a.get("units") is not None else None
        except Exception:
            units = None
        try:
            price = float(a.get("price")) if a.get("price") is not None else None
        except Exception:
            price = None

        session.add(ActivityRow(
            snaptrade_id=aid,
            account_id=acct_row.id,
            trade_date=trade_date,
            settlement_date=settle_date,
            type=(a.get("type") or "").upper(),
            symbol=symbol,
            description=a.get("description"),
            units=units,
            price=price,
            amount=amount,
            raw_json=json.dumps(a, default=str)[:20000],
        ))
        result.activities_inserted += 1
    session.commit()
    return result


def full_sync(session, api: SnapTradeAPI) -> SyncResult:
    """Convenience wrapper: accounts + positions + activities in one call."""
    r1 = sync_accounts_and_positions(session, api)
    r2 = sync_activities(session, api)
    return SyncResult(
        accounts_upserted=r1.accounts_upserted,
        positions_upserted=r1.positions_upserted,
        activities_inserted=r2.activities_inserted,
        snapshots_taken=r1.snapshots_taken,
        errors=r1.errors + r2.errors,
    )
