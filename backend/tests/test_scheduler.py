"""Scheduler jobs: SimpleFIN failure status + retry, missed-daily catch-up."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlmodel import select

from backend.app import main as main_mod
from backend.app.db.models import AccountRow, SimpleFINAccountRow, SyncStatusRow
from backend.app.engine import simplefin_sync as sf
from backend.app.engine.simplefin_sync import (
    SimpleFINBackfillResult, SimpleFINSyncResult, record_sync_status,
    sync_simplefin, sync_succeeded,
)

ACCESS_URL = "https://user:hunter2@bridge.example/simplefin"


class FakeScheduler:
    """Records add_job calls by id instead of running anything."""
    def __init__(self, **kw):
        self.jobs: dict[str, SimpleNamespace] = {}

    def add_job(self, func, trigger, id=None, args=None, **kw):
        self.jobs[id] = SimpleNamespace(func=func, trigger=trigger, args=args or [], kw=kw)

    def start(self):
        pass

    def run(self, job_id):
        job = self.jobs[job_id]
        job.func(*job.args)


class RaisingAPI:
    access_url = ACCESS_URL

    def get_accounts(self, **kw):
        raise RuntimeError(f"Read timed out for url: {ACCESS_URL}/accounts")


def _boom(*a, **kw):
    raise RuntimeError("stubbed out")


@pytest.fixture(autouse=True)
def _clean_status(session):
    for row in session.exec(select(SyncStatusRow)).all():
        session.delete(row)
    session.commit()
    yield
    for row in session.exec(select(SyncStatusRow)).all():
        session.delete(row)
    session.commit()


@pytest.fixture
def scheduler(monkeypatch):
    """A `_start_scheduler()` on a fake scheduler, with every network- or
    DB-heavy step of the jobs stubbed. `calls` counts SnapTrade syncs."""
    import apscheduler.schedulers.background as bg
    import backend.app.engine as engine_pkg
    import backend.app.engine.backfill as backfill_mod
    import backend.app.engine.pairing as pairing_mod
    import backend.app.engine.snaptrade_sync as snaptrade_mod

    monkeypatch.setenv("FINANCE_ENABLE_CRON", "true")
    monkeypatch.setattr(bg, "BackgroundScheduler", FakeScheduler)
    calls = {"full_sync": 0}

    def fake_full_sync(session, client):
        calls["full_sync"] += 1
        raise RuntimeError("stubbed out")

    monkeypatch.setattr(engine_pkg, "SnapTradeClient", lambda: object())
    monkeypatch.setattr(snaptrade_mod, "full_sync", fake_full_sync)
    monkeypatch.setattr(pairing_mod, "pair_all", _boom)
    monkeypatch.setattr(backfill_mod, "reconcile_recent_snapshots", _boom)
    monkeypatch.setattr(sf, "backfill_simplefin_balances",
                        lambda session: SimpleFINBackfillResult())
    monkeypatch.setattr(main_mod, "_daily_run_missed", lambda: False)
    s = main_mod._start_scheduler()
    s.calls = calls
    return s


def _status(session):
    session.expire_all()
    return session.get(SyncStatusRow, "simplefin")


# ---------------------------------------------------------------------------
# Outcome classification + persistence
# ---------------------------------------------------------------------------
def test_hard_request_failure_is_not_success(session):
    """A failed first request returns before balances/snapshots land."""
    r = sync_simplefin(session, RaisingAPI())
    assert r.accounts_upserted == 0 and r.errors
    assert not sync_succeeded(r)
    assert not sync_succeeded(None)
    # Soft bridge warnings next to real data still count as a sync.
    assert sync_succeeded(SimpleFINSyncResult(accounts_upserted=3, errors=["re-auth Citi"]))
    assert sync_succeeded(SimpleFINSyncResult())


def test_record_sync_status_scrubs_and_overwrites(session):
    r = sync_simplefin(session, RaisingAPI())
    assert record_sync_status(session, "Daily", r) is False
    row = _status(session)
    assert row.label == "Daily" and row.ok is False
    assert "get_accounts failed" in row.error and "hunter2" not in row.error

    assert record_sync_status(session, "Manual", SimpleFINSyncResult(accounts_upserted=2)) is True
    row = _status(session)
    assert row.label == "Manual" and row.ok is True and row.error is None
    assert len(session.exec(select(SyncStatusRow)).all()) == 1


# ---------------------------------------------------------------------------
# Nightly failure → recorded + retried
# ---------------------------------------------------------------------------
def test_failed_nightly_simplefin_records_and_retries(scheduler, session, monkeypatch):
    monkeypatch.setenv("SIMPLEFIN_ACCESS_URL", ACCESS_URL)
    outcomes: list = []

    def fake_sync(session, client, lookback_days):
        nxt = outcomes.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    monkeypatch.setattr(sf, "sync_simplefin", fake_sync)

    # Nightly: hard request failure → status recorded, retry 1 queued at +1h.
    outcomes.append(SimpleFINSyncResult(errors=["get_accounts failed: Read timed out"]))
    before = datetime.now(timezone.utc)
    scheduler.run("daily_sync")
    row = _status(session)
    assert row.label == "Daily" and row.ok is False and "Read timed out" in row.error
    retry = scheduler.jobs["simplefin_retry"]
    assert retry.trigger == "date" and retry.args == [1]
    delay = retry.kw["run_date"] - before
    assert timedelta(minutes=59) < delay < timedelta(minutes=61)

    # Retry 1 raises (creds in the message) → scrubbed, retry 2 queued at +3h.
    outcomes.append(RuntimeError(f"403 Client Error for url: {ACCESS_URL}/accounts"))
    scheduler.run("simplefin_retry")
    row = _status(session)
    assert row.label == "Retry 1" and row.ok is False
    assert "403" in row.error and "hunter2" not in row.error
    assert scheduler.jobs["simplefin_retry"].args == [2]

    # Retry 2 fails too → give up; nothing new queued.
    outcomes.append(SimpleFINSyncResult(errors=["get_accounts failed: again"]))
    scheduler.run("simplefin_retry")
    assert scheduler.jobs["simplefin_retry"].args == [2]
    assert _status(session).label == "Retry 2"


def test_successful_nightly_simplefin_queues_no_retry(scheduler, session, monkeypatch):
    monkeypatch.setenv("SIMPLEFIN_ACCESS_URL", ACCESS_URL)
    monkeypatch.setattr(sf, "sync_simplefin",
                        lambda session, client, lookback_days: SimpleFINSyncResult(accounts_upserted=4))
    scheduler.run("daily_sync")
    assert "simplefin_retry" not in scheduler.jobs
    assert _status(session).ok is True


def test_retry_succeeding_stops_the_chain(scheduler, session, monkeypatch):
    monkeypatch.setenv("SIMPLEFIN_ACCESS_URL", ACCESS_URL)
    monkeypatch.setattr(sf, "sync_simplefin",
                        lambda session, client, lookback_days: SimpleFINSyncResult(errors=["x"]))
    scheduler.run("daily_sync")
    first = scheduler.jobs["simplefin_retry"]
    monkeypatch.setattr(sf, "sync_simplefin",
                        lambda session, client, lookback_days: SimpleFINSyncResult(accounts_upserted=4))
    import backend.app.engine.pairing as pairing_mod
    paired = []
    monkeypatch.setattr(pairing_mod, "pair_all", lambda session: paired.append(1) or _boom())
    scheduler.run("simplefin_retry")
    assert scheduler.jobs["simplefin_retry"] is first  # nothing re-queued
    row = _status(session)
    assert row.ok is True and row.label == "Retry 1"
    # The nightly pairing missed these inflows → re-paired now.
    assert paired == [1]


def test_failed_retry_does_not_repair(scheduler, session, monkeypatch):
    import backend.app.engine.pairing as pairing_mod
    monkeypatch.setenv("SIMPLEFIN_ACCESS_URL", ACCESS_URL)
    monkeypatch.setattr(sf, "sync_simplefin",
                        lambda session, client, lookback_days: SimpleFINSyncResult(errors=["x"]))
    scheduler.run("daily_sync")
    paired = []
    monkeypatch.setattr(pairing_mod, "pair_all", lambda session: paired.append(1) or _boom())
    scheduler.run("simplefin_retry")
    assert paired == []


# ---------------------------------------------------------------------------
# Missed 06:00 UTC run (container down) → startup catches it up
# ---------------------------------------------------------------------------
def test_last_daily_fire():
    now = datetime.now(timezone.utc)
    fire = main_mod._last_daily_fire(now)
    assert fire <= now < fire + timedelta(days=1)
    assert fire.hour == main_mod.DAILY_SYNC_HOUR_UTC and fire.minute == 0
    before = now.replace(hour=main_mod.DAILY_SYNC_HOUR_UTC, minute=0, second=0,
                         microsecond=0) - timedelta(seconds=1)
    assert main_mod._last_daily_fire(before) == before.replace(
        minute=0, second=0) - timedelta(hours=23)


@pytest.fixture
def account_sync_times(session):
    """Set every AccountRow's last_synced, restoring the originals after."""
    rows = session.exec(select(AccountRow)).all()
    original = {r.id: r.last_synced for r in rows}

    if not rows:
        rows.append(AccountRow(snaptrade_id="sched-test", name="Sched test"))

    def set_all(ts):
        for r in rows:
            r.last_synced = ts
            session.add(r)
        session.commit()

    yield set_all
    session.expire_all()
    for r in session.exec(select(AccountRow)).all():
        if r.id in original:
            r.last_synced = original[r.id]
            session.add(r)
        elif r.snaptrade_id == "sched-test":
            session.delete(r)
    session.commit()


def _stamp_daily_job(session, ts):
    session.add(SyncStatusRow(source=main_mod.DAILY_JOB_STATUS_SOURCE,
                              attempted_at=ts, label="Daily", ok=True))
    session.commit()


def test_daily_run_missed(account_sync_times, session):
    fire = main_mod._last_daily_fire(datetime.now(timezone.utc))
    # No daily_job stamp yet (first boot with it) → newest SnapTrade sync.
    account_sync_times(fire - timedelta(minutes=1))
    assert main_mod._daily_run_missed() is True
    account_sync_times(fire + timedelta(seconds=5))
    assert main_mod._daily_run_missed() is False


def test_daily_run_missed_reads_daily_job_stamp(account_sync_times, session):
    """The container was up at 06:00 and daily_job ran, but SnapTrade's
    sync failed so no account's last_synced moved — not a missed run, so
    boots must not re-run the whole job (and spend bridge requests)."""
    fire = main_mod._last_daily_fire(datetime.now(timezone.utc))
    account_sync_times(fire - timedelta(days=1) + timedelta(seconds=3))
    _stamp_daily_job(session, fire + timedelta(seconds=40))
    assert main_mod._daily_run_missed() is False
    # Yesterday's stamp, though, means today's fire was missed — even
    # with a fresh SnapTrade sync from a manual press.
    account_sync_times(fire + timedelta(hours=1))
    session.get(SyncStatusRow, main_mod.DAILY_JOB_STATUS_SOURCE).attempted_at = \
        fire - timedelta(days=1) + timedelta(seconds=40)
    session.commit()
    assert main_mod._daily_run_missed() is True


def test_daily_job_stamps_completion(scheduler, session, monkeypatch):
    monkeypatch.delenv("SIMPLEFIN_ACCESS_URL", raising=False)
    before = datetime.now(timezone.utc)
    scheduler.run("daily_sync")  # SnapTrade sync raises; the run still completes
    session.expire_all()
    row = session.get(SyncStatusRow, main_mod.DAILY_JOB_STATUS_SOURCE)
    stamped = row.attempted_at.replace(tzinfo=row.attempted_at.tzinfo or timezone.utc)
    assert stamped >= before
    assert _status(session) is None  # SimpleFIN's own row untouched


@pytest.mark.parametrize("missed", [True, False])
def test_startup_catches_up_missed_daily_run(scheduler, monkeypatch, missed):
    monkeypatch.delenv("SIMPLEFIN_ACCESS_URL", raising=False)
    monkeypatch.setattr(main_mod, "_daily_run_missed", lambda: missed)
    scheduler.run("startup_simplefin_sync")
    assert scheduler.calls["full_sync"] == (1 if missed else 0)


# ---------------------------------------------------------------------------
# /api/stats surfaces SimpleFIN health separately from SnapTrade's last_synced
# ---------------------------------------------------------------------------
def test_stats_reports_simplefin_health(client, session):
    from backend.app.db.models import SimpleFINSnapshotRow, SimpleFINTransactionRow
    for model in (SimpleFINTransactionRow, SimpleFINSnapshotRow, SimpleFINAccountRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
    session.commit()

    assert client.get("/api/stats").json()["simplefin_stale"] is False  # not connected

    now = datetime.now(timezone.utc)
    acct = SimpleFINAccountRow(simplefin_id="sched-stats", name="Checking",
                               last_synced=now - timedelta(hours=40))
    session.add(acct)
    session.commit()
    record_sync_status(session, "Daily", SimpleFINSyncResult(errors=["get_accounts failed: 403"]))

    body = client.get("/api/stats").json()
    assert body["simplefin_stale"] is True
    assert body["simplefin_last_attempt_label"] == "Daily"
    assert body["simplefin_last_attempt_ok"] is False
    assert "403" in body["simplefin_last_error"]
    assert body["simplefin_last_success"].startswith(acct.last_synced.isoformat()[:16])

    acct.last_synced = now - timedelta(hours=1)
    session.add(acct)
    session.commit()
    assert client.get("/api/stats").json()["simplefin_stale"] is False

    session.delete(acct)
    session.commit()


def test_manual_sync_records_status(client, session, monkeypatch):
    from backend.app.api import routes
    monkeypatch.setattr(routes, "SimpleFINClient", RaisingAPI)
    r = client.post("/api/simplefin/sync")
    assert r.status_code == 200
    row = _status(session)
    assert row.label == "Manual" and row.ok is False
    assert "get_accounts failed" in row.error and "hunter2" not in row.error

    monkeypatch.setattr(routes, "sync_simplefin", lambda *a, **kw: RaisingAPI().get_accounts())
    assert client.post("/api/simplefin/sync").status_code == 500
    row = _status(session)
    assert row.ok is False and "Read timed out" in row.error and "hunter2" not in row.error
