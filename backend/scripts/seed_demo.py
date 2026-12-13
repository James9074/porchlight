"""Fill a database with a made-up household, to look around without connecting
anything.

    FINANCE_DB_PATH=./demo.db python -m backend.scripts.seed_demo

Two years of a brokerage, a Roth IRA, a 401(k), a 529, checking, savings, two
cards, a house and a car. Running it again starts over. It refuses a database
that holds accounts it didn't make, unless it is given --force.

Share prices are real closes from Yahoo when it answers, so the history lines
up with the app's live quotes. With --offline, or without a network, they are
invented too.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlmodel import Session, select  # noqa: E402

from backend.app.db import init_db  # noqa: E402
from backend.app.db.models import (  # noqa: E402
    AccountRow, ActivityRow, CategoryRuleRow, EndedBillRow, FlowRuleRow,
    ManualAssetRow, PairRejectionRow, PositionRow, SimpleFINAccountRow,
    SimpleFINSnapshotRow, SimpleFINTransactionRow, SnapshotRow,
    SubscriptionNoteRow, SyncStatusRow,
)
from backend.app.db.session import engine  # noqa: E402
from backend.app.engine.categorize import categorize_all  # noqa: E402
from backend.app.engine.pairing import pair_all  # noqa: E402
from backend.app.engine.quotes import fetch_daily_closes  # noqa: E402
from backend.app.engine.simplefin_sync import pair_transfers  # noqa: E402
from backend.app.util.time import today_local  # noqa: E402

DAYS = 730
# symbol: (name, category, price two years ago, price today)
FUNDS = {
    "VTI": ("Vanguard Total Stock Market ETF", "equity", 260.0, 320.0),
    "VXUS": ("Vanguard Total International Stock ETF", "equity", 60.0, 74.0),
    "BND": ("Vanguard Total Bond Market ETF", "bond", 72.0, 74.0),
    "FZROX": ("Fidelity ZERO Total Market Index", "equity", 18.0, 22.0),
    "VFFVX": ("Vanguard Target Retirement 2055", "equity", 52.0, 64.0),
    # A plan's own fund code: no public quote, like most 529 portfolios.
    "PLAN2040": ("College Portfolio 2040", "other", 16.0, 19.0),
}
CASH = "SPAXX"
EFT_IN = "Electronic Funds Transfer Received (Cash)"


def _wipe(session: Session, force: bool) -> None:
    theirs = [a.name for a in session.exec(select(AccountRow)).all()
              if not a.snaptrade_id.startswith("demo-")]
    theirs += [a.name for a in session.exec(select(SimpleFINAccountRow)).all()
               if not a.simplefin_id.startswith("demo-")]
    if theirs and not force:
        sys.exit(f"{engine.url.database} holds {len(theirs)} account(s) this script "
                 "didn't make. Point FINANCE_DB_PATH at another file, or pass --force "
                 "to erase them.")
    for model in (SnapshotRow, ActivityRow, PositionRow, AccountRow,
                  SimpleFINSnapshotRow, SimpleFINTransactionRow, SimpleFINAccountRow,
                  ManualAssetRow, PairRejectionRow, EndedBillRow,
                  SubscriptionNoteRow, SyncStatusRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    for model in (CategoryRuleRow, FlowRuleRow):
        for row in session.exec(select(model).where(model.source == "user")).all():
            session.delete(row)
    session.commit()


def _invented(rng: random.Random, days: list[date], first: float, last: float,
              wobble: float) -> dict[date, float]:
    """A random walk from `first` to `last`, flat over weekends."""
    walk, x = [], 0.0
    for d in days:
        if d.weekday() < 5:
            x += rng.gauss(0, wobble)
        walk.append(x)
    n, out = len(days) - 1, {}
    for i, d in enumerate(days):
        bridge = walk[i] - walk[-1] * i / n
        out[d] = round(math.exp(math.log(first) + (math.log(last / first)) * i / n + bridge), 2)
        if d.weekday() >= 5 and i:
            out[d] = out[days[i - 1]]
    return out


def _prices(rng: random.Random, days: list[date], offline: bool) -> dict[str, dict[date, float]]:
    real = {} if offline else fetch_daily_closes(
        [s for s in FUNDS if s != "PLAN2040"], days[0] - timedelta(days=7), days[-1])
    out = {}
    for symbol, (_, category, first, last) in FUNDS.items():
        closes = real.get(symbol)
        if not closes or closes[0][0] > days[0]:
            out[symbol] = _invented(rng, days, first, last,
                                    0.002 if category == "bond" else 0.008)
            continue
        table, filled, i, price = closes, {}, 0, closes[0][1]
        for d in days:
            while i < len(table) and table[i][0] <= d:
                price = table[i][1]
                i += 1
            filled[d] = round(price, 2)
        out[symbol] = filled
    return out


class Brokerage:
    """One investment account, played forward a day at a time."""

    def __init__(self, session: Session, prices, key, name, type_, mask):
        self.session, self.prices, self.key, self.n = session, prices, key, 0
        self.row = AccountRow(
            snaptrade_id=f"demo-{key}", name=name, number=f"****{mask}", type=type_,
            institution="Fidelity", last_synced=datetime.now(timezone.utc))
        session.add(self.row)
        session.commit()
        session.refresh(self.row)
        self.cash = 0.0
        self.units: dict[str, float] = {}
        self.cost: dict[str, float] = {}

    def open_with(self, d: date, cash: float, **dollars: float) -> None:
        """Holdings from before the history starts."""
        self.cash = cash
        for symbol, value in dollars.items():
            price = self.prices[symbol][d]
            self.units[symbol] = round(value / price, 3)
            self.cost[symbol] = self.units[symbol] * price * 0.8

    def _log(self, d, type_, amount, description, symbol=None, units=None, price=None):
        self.n += 1
        self.session.add(ActivityRow(
            snaptrade_id=f"demo-{self.key}-{self.n}", account_id=self.row.id, trade_date=d,
            type=type_, symbol=symbol, units=units, price=price, amount=round(amount, 2),
            description=description, raw_json="{}"))

    def deposit(self, d, amount, description, type_="CONTRIBUTION"):
        self.cash += amount
        self._log(d, type_, amount, description)

    def withdraw(self, d, amount, description):
        self.cash -= amount
        self._log(d, "WITHDRAWAL", -amount, description)

    def buy(self, d, symbol, dollars):
        price = self.prices[symbol][d]
        units = math.floor(dollars / price * 1000) / 1000  # never more than was put in
        spent = round(units * price, 2)
        self.cash -= spent
        self.units[symbol] = round(self.units.get(symbol, 0.0) + units, 3)
        self.cost[symbol] = self.cost.get(symbol, 0.0) + spent
        self._log(d, "BUY", -spent, f"YOU BOUGHT {FUNDS[symbol][0].upper()}", symbol, units, price)

    def pay_out(self, d, symbol, yearly_rate, times_a_year):
        if symbol == CASH:
            value = self.cash
        else:
            value = self.units.get(symbol, 0.0) * self.prices[symbol][d]
        amount = round(value * yearly_rate / times_a_year, 2)
        if amount > 0:
            self.cash += amount
            self._log(d, "DIVIDEND", amount, "DIVIDEND RECEIVED", symbol)

    def snapshot(self, d):
        split = {"cash": self.cash, "equity": 0.0, "bond": 0.0, "other": 0.0}
        for symbol, units in self.units.items():
            split[FUNDS[symbol][1]] += units * self.prices[symbol][d]
        self.row.total = round(sum(split.values()), 2)
        self.session.add(SnapshotRow(
            snapshot_date=d, account_id=self.row.id, total=self.row.total,
            **{k: round(v, 2) for k, v in split.items()}))

    def close_books(self, d):
        for symbol, units in self.units.items():
            name, category, *_ = FUNDS[symbol]
            self.session.add(PositionRow(
                account_id=self.row.id, symbol=symbol, description=name, category=category,
                units=units, price=self.prices[symbol][d],
                avg_cost=round(self.cost[symbol] / units, 4)))
        if self.cash > 0.005:
            self.session.add(PositionRow(
                account_id=self.row.id, symbol=CASH, description="Fidelity Government Money Market",
                category="cash", units=round(self.cash, 2), price=1.0, avg_cost=1.0,
                cash_equivalent=True))
        self.session.add(self.row)


class Bank:
    """One checking, savings or card account."""

    def __init__(self, session: Session, key, name, org, kind, balance):
        self.session, self.key, self.n, self.balance = session, key, 0, balance
        self.row = SimpleFINAccountRow(
            simplefin_id=f"demo-{key}", name=name, org_name=org, kind=kind,
            last_synced=datetime.now(timezone.utc))
        session.add(self.row)
        session.commit()
        session.refresh(self.row)

    def move(self, d, amount, description, payee=None, pending=False):
        """Money in is positive, money out negative."""
        amount = round(amount, 2)
        if not pending:
            self.balance = round(self.balance + amount, 2)
        self.n += 1
        posted = datetime.combine(d, time(12, 0), tzinfo=timezone.utc)
        self.session.add(SimpleFINTransactionRow(
            simplefin_id=f"demo-{self.key}-{self.n}", account_id=self.row.id, posted=posted,
            transacted_at=posted, amount=amount, description=description, payee=payee,
            pending=pending, raw_json="{}"))

    def snapshot(self, d):
        noon = datetime.combine(d, time(12, 0), tzinfo=timezone.utc)
        self.row.balance = self.balance
        self.row.balance_date = noon
        self.session.add(self.row)
        self.session.add(SimpleFINSnapshotRow(
            snapshot_date=d, simplefin_account_id=self.row.id, balance=self.balance,
            balance_as_of=noon, created_at=noon))


def _seed(session: Session, offline: bool) -> None:
    rng = random.Random(41)
    today = today_local()
    start = today - timedelta(days=DAYS)
    days = [start + timedelta(days=i) for i in range(DAYS + 1)]
    prices = _prices(random.Random(11), days, offline)

    brokerage = Brokerage(session, prices, "brokerage", "Brokerage", "taxable", "1001")
    roth = Brokerage(session, prices, "roth", "Roth IRA", "roth_ira", "1002")
    k401 = Brokerage(session, prices, "401k", "ACME CORP 401(K) PLAN", "traditional_401k", "1003")
    college = Brokerage(session, prices, "529", "College 529", "529", "1004")
    brokerage.open_with(start, 14_000.0, VTI=52_000.0, VXUS=14_000.0, BND=9_000.0)
    roth.open_with(start, 500.0, FZROX=31_000.0)
    k401.open_with(start, 0.0, VFFVX=84_000.0)
    college.open_with(start, 0.0, PLAN2040=7_000.0)
    investments = (brokerage, roth, k401, college)

    checking = Bank(session, "checking", "Everyday Checking (2001)", "Harbor Community Bank", "bank", 5_200.0)
    savings = Bank(session, "savings", "Savings (2002)", "Harbor Community Bank", "bank", 9_500.0)
    visa = Bank(session, "visa", "Rewards Visa (3001)", "Chase Bank", "credit_card", 0.0)
    cashback = Bank(session, "cashback", "Cash Back Card (3002)", "Citibank", "credit_card", 0.0)
    banks = (checking, savings, visa, cashback)
    due = {visa.key: 0.0, cashback.key: 0.0}

    def between(low, high):
        return -round(rng.uniform(low, high), 2)

    for i, d in enumerate(days):
        day, month, weekday = d.day, d.month, d.weekday()

        # Pay, every other Friday, with the 401(k) share taken first.
        if i % 14 == (4 - start.weekday()) % 7:
            checking.move(d, 3_000.0, "ACME CORP DES:PAYROLL INDN:SAM DOE", "Acme Corp")
            k401.deposit(d, 420.0, "CONTRIBUTIONS (Cash)", "TRANSFER")
            k401.buy(d, "VFFVX", 420.0)

        # Fixed bills, from checking.
        if day == 1:
            checking.move(d, -1_950.0, "LAKESIDE MORTGAGE DES:PAYMENT", "Lakeside Mortgage")
        if day == 4:
            checking.move(d, -340.0, "HONDA FINANCIAL DES:AUTO LOAN", "Honda Financial")
        if day == 8:
            season = 1.5 if month in (1, 2, 7, 8, 12) else 1.0
            checking.move(d, between(85, 120) * season, "VALLEY ELECTRIC CO DES:BILL", "Valley Electric Co")
        if day == 11:
            season = 2.2 if month in (12, 1, 2, 3) else 1.0
            checking.move(d, between(30, 50) * season, "VALLEY NATURAL GAS DES:BILL", "Valley Natural Gas")
        if day == 14:
            checking.move(d, -75.0, "COMCAST DES:INTERNET", "Comcast")
        if day == 17:
            checking.move(d, -128.0, "STATE FARM DES:INSURANCE", "State Farm")
        if day == 22:
            checking.move(d, -60.0, "T-MOBILE DES:AUTOPAY", "T-Mobile")

        # Saving and investing.
        if day == 3:
            checking.move(d, -400.0, "Online Banking transfer to SAV 2002")
            savings.move(d, 400.0, "Online Banking transfer from CHK 2001")
        if day == 6:
            checking.move(d, -1_200.0, "FID BKG SVC LLC DES:TRANSFER", "Fidelity")
            brokerage.deposit(d, 1_200.0, EFT_IN)
        if day == 7:
            brokerage.buy(d, "VTI", 800.0)
            brokerage.buy(d, "VXUS", 250.0)
            brokerage.buy(d, "BND", 150.0)
        if day == 9:
            checking.move(d, -150.0, "FID BKG SVC LLC DES:529 TRANSFER", "Fidelity")
            college.deposit(d, 150.0, EFT_IN)
            college.buy(d, "PLAN2040", 150.0)
        if month == 2 and day == 10:
            brokerage.withdraw(d, 5_000.0, "TRANSFERRED TO VS ROTH IRA (Cash)")
            roth.deposit(d, 5_000.0, "TRANSFERRED FROM VS BROKERAGE (Cash)")
            roth.buy(d, "FZROX", 5_000.0)

        # Interest and dividends.
        if day == 28:
            savings.move(d, savings.balance * 0.036 / 12, "Interest Earned")
            for a in investments:
                a.pay_out(d, CASH, 0.035, 12)
            brokerage.pay_out(d, "BND", 0.038, 12)
        if month in (3, 6, 9, 12) and day == 24:
            brokerage.pay_out(d, "VTI", 0.012, 4)
            brokerage.pay_out(d, "VXUS", 0.028, 4)

        # Everyday spending, on the Visa.
        if weekday == 5:
            visa.move(d, between(85, 165), rng.choice(["WHOLE FOODS MARKET", "TRADER JOE'S #114", "ALDI 70021"]))
        if weekday == 2 and rng.random() < 0.5:
            visa.move(d, between(18, 60), "KROGER #402")
        if rng.random() < 0.26:
            visa.move(d, between(11, 64), rng.choice([
                "TST*CORNER NOODLE BAR", "CHIPOTLE 1120", "STARBUCKS STORE 00412",
                "HARBOR LANE BAKERY", "DOORDASH*THAI GARDEN", "OLD MILL TAVERN"]))
        if i % 10 == 3:
            visa.move(d, between(28, 48), rng.choice(["SHELL OIL 5710", "EXXON 4420", "COSTCO GAS #221"]))
        if rng.random() < 0.02:
            visa.move(d, between(12, 40), rng.choice(["CVS/PHARMACY #0310", "WALGREENS #1188"]))
        if day == 12:
            visa.move(d, -15.50 if i < DAYS - 190 else -17.00, "NETFLIX.COM", "Netflix")
        if day == 19:
            visa.move(d, -12.0, "SPOTIFY USA", "Spotify")
        if day == 25:
            visa.move(d, -3.0, "APPLE.COM/BILL", "Apple")
        if day == 2:
            visa.move(d, -45.0, "RIVERSIDE FITNESS CLUB", "Riverside Fitness Club")

        # Shopping and the house, on the other card.
        if rng.random() < 0.12:
            cashback.move(d, between(14, 110), rng.choice([
                "AMAZON MKTPL", "TARGET 00018", "HOME DEPOT 3302", "ETSY.COM", "OLD NAVY 5521"]))
        if month in (4, 5, 6, 7, 8, 9, 10) and day in (10, 24):
            cashback.move(d, -55.0, "GREENFIELD LAWN CARE", "Greenfield Lawn Care")
        if month in (3, 9) and day == 16:
            cashback.move(d, between(90, 180), "LAKEVIEW ANIMAL HOSPITAL")
            cashback.move(d, between(120, 160), "BRIGHTWATER DENTAL")
        if month in (7, 12) and day == 5:
            cashback.move(d, between(520, 760), "DELTA AIR LINES")
            cashback.move(d, between(600, 900), "MARRIOTT HOTELS")
        if month in (6, 11) and day == 20:
            cashback.move(d, -64.0, "AMAZON MKTPL ORDER")
        if month in (6, 11) and day == 27:
            cashback.move(d, 64.0, "AMAZON MKTPL REFUND")

        # The cards pay themselves off: what was owed on the 20th, on the 5th.
        for card, when, bank_text, card_text in (
            (visa, 5, "CHASE CREDIT CRD DES:AUTOPAY", "AUTOMATIC PAYMENT - THANK"),
            (cashback, 7, "CITI CARD ONLINE DES:PAYMENT", "ONLINE PAYMENT, THANK YOU"),
        ):
            if day == 20:
                due[card.key] = -card.balance
            if day == when and due[card.key] > 0:
                checking.move(d, -due[card.key], bank_text)
                card.move(d, due[card.key], card_text)
                due[card.key] = 0.0

        # A few charges no default rule knows, to try the category picker on.
        for ago, amount, text in ((6, -38.00, "SQ *RIVERBEND STALL 12"), (15, -72.00, "KESTREL AND CO"),
                                  (23, -24.50, "HOLLIS ST 118"), (41, -90.00, "BLUE DOOR 0042")):
            if i == DAYS - ago:
                visa.move(d, amount, text)
        if i == DAYS - 34:
            checking.move(d, 180.0, "MOBILE DEPOSIT 0091")

        for account in (*investments, *banks):
            account.snapshot(d)

    visa.move(today, -21.75, "OLD MILL TAVERN", pending=True)
    for account in investments:
        account.close_books(today)

    session.add(ManualAssetRow(
        name="House", type="home", value=465_000.0, mortgage_balance=298_000.0,
        closing_cost_pct=7.0, as_of=today, last_refreshed_at=datetime.now(timezone.utc)))
    session.add(ManualAssetRow(
        name="Car", type="car", value=17_500.0, mortgage_balance=6_800.0,
        closing_cost_pct=0.0, as_of=today, notes="Trade-in estimate"))
    # How a household tells the app what a deposit is.
    session.add(FlowRuleRow(
        pattern="electronic funds transfer received", flow="transfer", applies_to="inflow",
        source="user", note="From our own checking"))
    session.add(SyncStatusRow(
        source="simplefin", attempted_at=datetime.now(timezone.utc), label="Demo", ok=True))
    session.commit()

    categorize_all(session)
    pair_transfers(session, window_days=None)
    pair_all(session)


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--offline", action="store_true", help="invent share prices instead of asking Yahoo")
    args.add_argument("--force", action="store_true", help="erase a database that holds other accounts")
    opts = args.parse_args()
    init_db()
    with Session(engine) as session:
        _wipe(session, opts.force)
        _seed(session, opts.offline)
        count = {m.__tablename__: len(session.exec(select(m.id)).all())
                 for m in (AccountRow, SimpleFINAccountRow, ActivityRow, SimpleFINTransactionRow)}
    print(f"{engine.url.database}: {count['accounts']} investment accounts, "
          f"{count['simplefin_accounts']} bank and card accounts, "
          f"{count['activities']} activities, {count['simplefin_transactions']} transactions")


if __name__ == "__main__":
    main()
