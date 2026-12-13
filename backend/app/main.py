"""FastAPI entry point: the API, the nightly jobs and the built UI."""
import ipaddress
import os
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from .db import init_db
from .api.routes import router as api_router
from . import auth as auth_mod
from .auth import router as auth_router
from .engine.simplefin_sync import SIMPLEFIN_MAX_WINDOW_DAYS
from .static_ui import mount_static

log = logging.getLogger("finance")
logging.basicConfig(level=logging.INFO)


# How much SimpleFIN history the one-time deep sync asks for. Institutions
# keep varying amounts; the bridge returns what it has.
SIMPLEFIN_DEEP_SYNC_DAYS = 730

# The daily job's fire time (UTC hour, ~02:00 US Eastern).
DAILY_SYNC_HOUR_UTC = 6

# Hours after a failed nightly SimpleFIN pull to try again, then give up
# until the next night. One bridge request each — well inside its ~24/day.
SIMPLEFIN_RETRY_DELAYS_HOURS = (1, 3)

# SyncStatusRow.source daily_job stamps when it finishes a run.
DAILY_JOB_STATUS_SOURCE = "daily_job"


def _last_daily_fire(now: datetime) -> datetime:
    """The most recent DAILY_SYNC_HOUR_UTC fire time at or before `now`."""
    due = now.astimezone(timezone.utc).replace(
        hour=DAILY_SYNC_HOUR_UTC, minute=0, second=0, microsecond=0
    )
    return due if due <= now else due - timedelta(days=1)


def _daily_run_missed() -> bool:
    """True when daily_job hasn't completed since the most recent daily fire
    — the container was down across it. The scheduler's job store is
    in-memory, so a fresh process never sees that fire as a misfire; the
    startup job uses this to catch it up. Reads daily_job's own completion
    row, not SnapTrade's last_synced: a night whose SnapTrade sync failed
    with the container up must not re-run the whole job on every boot.
    Before the first recorded run, falls back to the newest SnapTrade sync
    (False when there are no accounts)."""
    from sqlalchemy import func
    from sqlmodel import Session, select
    from .db.session import engine
    from .db.models import AccountRow, SyncStatusRow
    with Session(engine) as session:
        row = session.get(SyncStatusRow, DAILY_JOB_STATUS_SOURCE)
        last = row.attempted_at if row else session.exec(
            select(func.max(AccountRow.last_synced))).one()
    if last is None:
        return False
    if last.tzinfo is None:  # SQLite hands back naive UTC
        last = last.replace(tzinfo=timezone.utc)
    return last < _last_daily_fire(datetime.now(timezone.utc))


def _start_scheduler():
    """Background scheduler for the nightly syncs. FINANCE_ENABLE_CRON=false turns it off."""
    if os.environ.get("FINANCE_ENABLE_CRON", "true").lower() not in ("1", "true", "yes"):
        log.info("Scheduler disabled via FINANCE_ENABLE_CRON")
        return None
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        log.warning("APScheduler not available — cron disabled")
        return None

    scheduler = BackgroundScheduler(timezone="UTC")

    def _simplefin_backfill():
        """Fill missing bank/credit daily balances from synced transactions.
        Purely local (no SimpleFIN call) and only writes missing days, so it
        is cheap to run after every sync. Caller holds `sync_lock`."""
        from sqlmodel import Session
        from .db.session import engine
        from .engine.simplefin_sync import backfill_simplefin_balances
        try:
            with Session(engine) as session:
                br = backfill_simplefin_balances(session)
                log.info(
                    "SimpleFIN balance backfill: accounts=%d snapshots=%d warnings=%d",
                    br.accounts_processed, br.snapshots_written, len(br.warnings),
                )
        except Exception as e:
            log.error("SimpleFIN balance backfill failed: %s", e)

    def _simplefin_sync(lookback_days: int, label: str):
        """Pull SimpleFIN; log each error's text, not just a count, and record
        the outcome in the DB for Settings, since logs don't survive a new
        container.
        Returns the SimpleFINSyncResult, or None if it raised. Caller holds
        `sync_lock`."""
        from sqlmodel import Session
        from .db.session import engine
        from .engine.simplefin_sync import (
            SimpleFINClient, _scrub_url, record_sync_status, sync_simplefin,
        )
        client = SimpleFINClient()
        r, failure = None, None
        try:
            with Session(engine) as session:
                r = sync_simplefin(session, client, lookback_days=lookback_days)
            log.info(
                "%s SimpleFIN sync: accounts=%d transactions=%d transfers=%d errors=%d",
                label, r.accounts_upserted, r.transactions_inserted,
                r.transfers_paired, len(r.errors),
            )
            for err in r.errors:
                log.warning("%s SimpleFIN sync: %s", label, err)
        except Exception as e:
            r = None
            failure = _scrub_url(f"{type(e).__name__}: {e}", client.access_url)
            log.error("%s SimpleFIN sync failed: %s", label, failure)
        try:
            with Session(engine) as session:
                record_sync_status(session, label, r, failure)
        except Exception as e:
            log.error("Couldn't record SimpleFIN sync status: %s", e)
        return r

    def _schedule_simplefin_retry(attempt: int):
        """Queue SimpleFIN retry `attempt` (1-based) after a failed nightly
        pull, or give up once SIMPLEFIN_RETRY_DELAYS_HOURS is exhausted."""
        if attempt > len(SIMPLEFIN_RETRY_DELAYS_HOURS):
            log.error("SimpleFIN sync still failing after %d retries — "
                      "giving up until the next nightly run", attempt - 1)
            return
        hours = SIMPLEFIN_RETRY_DELAYS_HOURS[attempt - 1]
        log.warning("SimpleFIN sync failed — retry %d in %dh", attempt, hours)
        scheduler.add_job(
            simplefin_retry_job, "date",
            run_date=datetime.now(timezone.utc) + timedelta(hours=hours),
            args=[attempt], id="simplefin_retry", **common,
        )

    def simplefin_retry_job(attempt: int):
        """One SimpleFIN-only retry of a failed nightly pull."""
        from .engine.simplefin_sync import sync_succeeded
        from .util.locks import sync_lock, try_acquire
        r = None
        with try_acquire(sync_lock) as acquired:
            if acquired:
                r = _simplefin_sync(SIMPLEFIN_MAX_WINDOW_DAYS, f"Retry {attempt}")
                _simplefin_backfill()
                # The nightly pairing ran without these inflows; re-pair
                # now rather than lag cross-source pairs by a day.
                if sync_succeeded(r):
                    _pair_activities()
            else:
                log.warning("SimpleFIN retry %d skipped — another sync/backfill is running", attempt)
        if not sync_succeeded(r):
            _schedule_simplefin_retry(attempt + 1)

    def _pair_activities():
        """Pair brokerage activities (washes, internal transfers, cross-source
        CC payments). Caller holds `sync_lock`."""
        from sqlmodel import Session
        from .db.session import engine
        try:
            from .engine.pairing import pair_all
            with Session(engine) as session:
                pr = pair_all(session)
                log.info(
                    "Activity pairing: washes=%d internal=%d cross=%d errors=%d",
                    pr.washes_paired, pr.internal_transfers_paired,
                    pr.cross_source_paired, len(pr.errors),
                )
        except Exception as e:
            log.error("Activity pairing failed: %s", e)

    def _pair_history_once():
        """Transfer-pair the deep-synced history once. The first deep sync
        ran with request windows the bridge warns about, and any warning
        skips the sync's own pairing — leaving card payments in that history
        double-counted as spending. Pairs are reversible and the pass is
        idempotent; a marker keeps it to one run. Caller holds `sync_lock`."""
        from pathlib import Path
        from sqlmodel import Session
        from .db.session import DB_PATH, engine
        from .engine.simplefin_sync import pair_transfers
        marker = Path(DB_PATH).with_name(".simplefin_history_paired")
        if marker.exists():
            return
        try:
            with Session(engine) as session:
                n = pair_transfers(session, window_days=SIMPLEFIN_DEEP_SYNC_DAYS + 5)
            log.info("SimpleFIN history transfer pairing: %d new pairs", n)
            marker.touch()
        except Exception as e:
            log.error("SimpleFIN history transfer pairing failed: %s", e)

    def startup_simplefin_job():
        """One-shot after boot: sync SimpleFIN and backfill, so a deploy
        fills gaps instead of waiting for the nightly run. The first boot
        with this code also fetches as much history as the bridge keeps
        (SIMPLEFIN_DEEP_SYNC_DAYS, ~9 requests). A marker beside the DB
        records completion — or gives up after a few incomplete attempts —
        so later deploys don't keep spending the bridge's ~24 requests/day
        quota on it."""
        from pathlib import Path
        from .db.session import DB_PATH
        from .util.locks import sync_lock, try_acquire
        with try_acquire(sync_lock) as acquired:
            if not acquired:
                log.warning("Startup SimpleFIN sync skipped — another sync/backfill is running")
                return
            if os.environ.get("SIMPLEFIN_ACCESS_URL"):
                marker = Path(DB_PATH).with_name(".simplefin_deep_sync")
                try:
                    state = marker.read_text().strip()
                except OSError:
                    state = ""
                attempts = int(state) if state.isdigit() else 0
                deep = state != "done" and attempts < 3
                r = _simplefin_sync(SIMPLEFIN_DEEP_SYNC_DAYS if deep else SIMPLEFIN_MAX_WINDOW_DAYS,
                                    "Startup (deep)" if deep else "Startup")
                if deep:
                    complete = r is not None and r.accounts_upserted > 0 and r.history_complete
                    if not complete:
                        log.error(
                            "SimpleFIN deep history sync incomplete (attempt %d of 3) — "
                            "retrying on next start", attempts + 1,
                        )
                    try:
                        marker.write_text("done" if complete else str(attempts + 1))
                    except OSError as e:
                        log.warning("Couldn't write %s: %s", marker, e)
                    state = "done" if complete else state
                if state == "done":
                    _pair_history_once()
            _simplefin_backfill()
        # Outside the lock — daily_job takes it itself. Costs one more
        # SimpleFIN request, only on a boot that follows a night daily_job
        # didn't finish.
        try:
            missed = _daily_run_missed()
        except Exception as e:
            log.error("Missed-daily-run check failed: %s", e)
            missed = False
        if missed:
            log.warning("Daily sync missed its %02d:00 UTC run while down — catching up",
                        DAILY_SYNC_HOUR_UTC)
            daily_job()

    def daily_job():
        from sqlmodel import Session
        from .db.session import engine
        from .engine import SnapTradeClient
        from .engine.snaptrade_sync import full_sync
        from .util.locks import sync_lock, try_acquire
        with try_acquire(sync_lock) as acquired:
            if not acquired:
                log.warning("Daily sync skipped — another sync/backfill is running")
                return
            try:
                client = SnapTradeClient()
                with Session(engine) as session:
                    result = full_sync(session, client)
                    log.info(
                        "Daily sync: accounts=%d positions=%d activities=%d errors=%d",
                        result.accounts_upserted,
                        result.positions_upserted,
                        result.activities_inserted,
                        len(result.errors),
                    )
            except Exception as e:
                from .engine.snaptrade_sync import scrub_snaptrade
                log.error("Daily SnapTrade sync failed: %s", scrub_snaptrade(e))

            # SimpleFIN sync runs after SnapTrade in its own try/except so a
            # SimpleFIN outage can't block brokerage syncs (and vice versa).
            # Skipped silently when the access URL isn't configured. One
            # request at the bridge's recommended maximum range — plenty of
            # overlap for late-posting transactions. A failed pull retries
            # a few hours later instead of waiting a day.
            if os.environ.get("SIMPLEFIN_ACCESS_URL"):
                from .engine.simplefin_sync import sync_succeeded
                if not sync_succeeded(_simplefin_sync(SIMPLEFIN_MAX_WINDOW_DAYS, "Daily")):
                    _schedule_simplefin_retry(1)
                _simplefin_backfill()

            # Pair brokerage activities (washes, internal transfers,
            # cross-source CC payments). Must run AFTER both syncs so
            # the cross-source pairer can see today's SimpleFIN inflows
            # alongside today's brokerage card-payment debits — running
            # before SimpleFIN sync would lag pairings by a day.
            _pair_activities()

            # Reconcile recent snapshots against real market closes.
            # Sync-time snapshots carry SnapTrade's cached balance (1-2
            # days behind the brokerage); revaluing the last two weeks at
            # actual daily closes keeps recent history matching what the
            # brokerage shows. Runs last so it sees today's fresh
            # positions and any newly-landed activities.
            try:
                from .engine.backfill import reconcile_recent_snapshots
                with Session(engine) as session:
                    rr = reconcile_recent_snapshots(session, days=14)
                    log.info(
                        "Snapshot reconcile: accounts=%d snapshots=%d warnings=%d",
                        rr.accounts_processed, rr.snapshots_written,
                        len(rr.warnings),
                    )
            except Exception as e:
                log.error("Snapshot reconcile failed: %s", e)

            # Stamp completion for _daily_run_missed — after the work, so a
            # run killed partway (a restart) is caught up on the next boot.
            try:
                from .db.models import SyncStatusRow
                with Session(engine) as session:
                    row = (session.get(SyncStatusRow, DAILY_JOB_STATUS_SOURCE)
                           or SyncStatusRow(source=DAILY_JOB_STATUS_SOURCE))
                    row.attempted_at = datetime.now(timezone.utc)
                    row.label = "Daily"
                    row.ok = True
                    session.add(row)
                    session.commit()
            except Exception as e:
                log.error("Couldn't record daily job completion: %s", e)

    def weekly_asset_refresh_job():
        """Refresh any manual asset that has a scrape-backed source_url."""
        from sqlmodel import Session, select
        from .db.session import engine
        from .db.models import ManualAssetRow
        from .engine.zillow import scrape_zillow_value, is_zillow_url, ScrapeError
        from datetime import datetime as _dt
        from .util.time import today_local
        try:
            with Session(engine) as session:
                assets = session.exec(
                    select(ManualAssetRow).where(
                        ManualAssetRow.source_url.is_not(None)  # type: ignore[attr-defined]
                    )
                ).all()
                for a in assets:
                    if not a.source_url or not is_zillow_url(a.source_url):
                        continue
                    try:
                        r = scrape_zillow_value(a.source_url)
                    except ScrapeError as e:
                        log.warning("Refresh failed for asset %s: %s", a.id, e)
                        continue
                    prior = a.value
                    if prior > 0:
                        ratio = r.value / prior
                        if ratio < 0.5 or ratio > 2.0:
                            log.warning(
                                "Refusing %.0f%% swing on asset %s (prior %s → %s)",
                                abs(1 - ratio) * 100, a.id, prior, r.value,
                            )
                            continue
                    a.value = float(r.value)
                    a.as_of = today_local()
                    a.last_refreshed_at = _dt.utcnow()
                    session.add(a)
                    log.info("Refreshed asset %s: %s → %s", a.id, prior, r.value)
                session.commit()
        except Exception as e:
            log.error("Weekly asset refresh failed: %s", e)

    # Explicit options so a job missed during a deploy doesn't pile up.
    # coalesce=True collapses accumulated missed fires into one;
    # max_instances=1 never runs overlapping copies;
    # misfire_grace_time=1h runs a fire this process delayed (busy thread
    # pool) up to an hour late. It does NOT cover a restart: the job store
    # is in-memory, so a new process never sees a fire it was down for —
    # startup_simplefin_job catches up a missed daily run instead.
    common = dict(
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
        replace_existing=True,
    )
    # Run at 06:00 UTC daily (~02:00 US Eastern)
    scheduler.add_job(daily_job, "cron", hour=DAILY_SYNC_HOUR_UTC, minute=0,
                      id="daily_sync", **common)
    scheduler.add_job(
        startup_simplefin_job, "date",
        run_date=datetime.now(timezone.utc) + timedelta(seconds=60),
        id="startup_simplefin_sync", **common,
    )
    # Weekly Zillow + scrape-backed manual-asset refresh (Mondays 07:00 UTC)
    scheduler.add_job(
        weekly_asset_refresh_job, "cron",
        day_of_week="mon", hour=7, minute=0, id="weekly_asset_refresh", **common,
    )
    scheduler.start()
    log.info("Scheduler started (daily sync 06:00 UTC, weekly refresh Mon 07:00 UTC)")
    return scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    scheduler = _start_scheduler()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="Porchlight",
    description="Household spending, bills, accounts and net worth",
    version="0.1.0",
    lifespan=lifespan,
)

_SESSION_SECRET = os.environ.get("SESSION_SECRET")
if not _SESSION_SECRET:
    # When auth is enabled, a missing SESSION_SECRET means every container
    # restart invalidates every session cookie AND kills any in-flight
    # OAuth flow (state is in the cookie, signed by a key that vanished).
    # Fail fast, or it looks like an intermittent sign-in bug.
    if auth_mod.AUTH_ENABLED:
        raise RuntimeError(
            "SESSION_SECRET is required when AUTH_ENABLED=true. "
            "Set it to a fixed random 32+ byte string in the environment."
        )
    # Auth-disabled local dev: a per-process random secret is fine.
    _SESSION_SECRET = secrets.token_urlsafe(32)
    log.warning("AUTH_ENABLED=false and SESSION_SECRET unset — using a random per-process secret")

def _origin_of(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}".lower() if p.scheme and p.netloc else ""


def _is_same_origin(request: Request) -> bool:
    """CSRF guard for writes. SameSite=Lax does not stop them on its own:
    another host under the same registered domain is the same SITE as this
    one, so the browser sends the session cookie on a form POST or a no-cors
    multipart fetch from it. Browsers say where a request came from in
    Sec-Fetch-Site; older ones only in Origin. Neither header means it didn't
    come from a page: refused with sign-in on, where a script has the API key,
    and let through with sign-in off."""
    sfs = request.headers.get("sec-fetch-site")
    if sfs is not None:
        return sfs in ("same-origin", "none")
    origin = (request.headers.get("origin") or "").lower().rstrip("/")
    if not origin:
        return not auth_mod.AUTH_ENABLED
    # Behind a reverse proxy request.base_url may say http://, so also accept
    # the public origin (APP_ORIGIN, else the one OIDC_REDIRECT_URI points at).
    allowed = {_origin_of(str(request.base_url))}
    configured = os.environ.get("APP_ORIGIN") or auth_mod.REDIRECT_URI
    if configured:
        allowed.add(_origin_of(configured))
    return origin in allowed


def _is_known_host(host: str) -> bool:
    """With sign-in off, whoever reaches this address reads everything, and a
    web page can reach it too: its own domain name, pointed at 127.0.0.1 after
    the page has loaded, is same-origin to the browser (DNS rebinding). Such a
    request still says the page's domain in Host. So answer to what no public
    page can be served from: addresses, names without a dot, and the private
    suffixes; plus the names the owner gives in ALLOWED_HOSTS or APP_ORIGIN."""
    name = (urlsplit("//" + host).hostname or "").rstrip(".")
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    if "." not in name or name.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        return True
    named = {h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}
    for url in (os.environ.get("APP_ORIGIN"), auth_mod.REDIRECT_URI):
        if url and urlsplit(url).hostname:
            named.add(urlsplit(url).hostname)
    return name in named


async def _require_auth(request: Request, call_next):
    """Gate the whole app except auth endpoints, health, and static assets.
    Unauthenticated API calls get 401; browser navigation gets bounced to
    /auth/login with `next` preserved. Requests carrying a valid
    `X-API-Key` / `Authorization: Bearer <key>` header bypass the session
    check (for curl/scripts/tests). Unsafe methods must come from this origin
    (see _is_same_origin), with sign-in off too, where any page the browser
    has open could otherwise post to this address; the API key can't be sent
    cross-site, so it is exempt.
    """
    if not auth_mod.AUTH_ENABLED:
        try:
            known = _is_known_host(request.headers.get("host", ""))
        except ValueError:  # not a host at all
            known = False
        if not known:
            return PlainTextResponse(
                "Porchlight runs without sign-in here and does not know this host name. "
                "If it is yours, add it to ALLOWED_HOSTS.\n", status_code=421)
    if (request.method not in ("GET", "HEAD", "OPTIONS")
            and not _is_same_origin(request) and not auth_mod.check_api_key(request)):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "Cross-site request rejected"}, status_code=403)
    if not auth_mod.AUTH_ENABLED:
        return await call_next(request)
    path = request.url.path
    # Hashed scripts and icons carry no data.
    public_prefixes = ("/auth/", "/api/health", "/favicon", "/icon-", "/apple-touch-icon", "/manifest", "/assets/", "/robots.txt")
    if any(path == p or path.startswith(p) for p in public_prefixes):
        return await call_next(request)

    if request.session.get("user") or auth_mod.check_api_key(request):
        return await call_next(request)

    if path.startswith("/api/"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "Not authenticated"}, status_code=401)

    next_url = path + ("?" + request.url.query if request.url.query else "")
    # Encoded, or a deep link's second query param becomes a /auth/login param.
    return RedirectResponse(url="/auth/login?" + urlencode({"next": next_url}), status_code=302)


# Middleware order matters. Starlette's add_middleware inserts at
# position 0 of the user_middleware list, so the LAST one registered runs
# FIRST on request. We want SessionMiddleware to run before the auth check
# so request.session is populated — so add SessionMiddleware last.

# The UI is same-origin and needs no CORS. With sign-in off, a wildcard would let
# any page the browser has open read everything here, so origins are named.
_CORS_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if _CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Auth check — added before SessionMiddleware so SessionMiddleware wraps
# it (= runs first on request).
from starlette.middleware.base import BaseHTTPMiddleware
app.add_middleware(BaseHTTPMiddleware, dispatch=_require_auth)

app.add_middleware(
    SessionMiddleware,
    secret_key=_SESSION_SECRET,
    https_only=os.environ.get("SESSION_COOKIE_SECURE", "true").lower() in ("1", "true", "yes"),
    same_site="lax",
    max_age=60 * 60 * 24 * 30,  # 30 days
    session_cookie="porchlight_session",
)

app.include_router(auth_router)
app.include_router(api_router)


@app.exception_handler(OverflowError)
async def _overflow_to_422(request: Request, exc: OverflowError):
    """An id past SQLite's int64 (sqlite3 can't bind it) or a date at the
    edge of date.min/date.max (range math steps past it) passes FastAPI's
    type check and only blows up mid-query. That's a client-supplied
    out-of-range value, not a server fault — answer 422, not 500. Any other
    overflow (float math on stored data) is a server fault: logged as an
    error and answered 500."""
    from fastapi.responses import JSONResponse
    msg = str(exc)
    if msg.startswith("Python int too large to convert to SQLite") or msg == "date value out of range":
        log.warning("OverflowError on %s %s: %s", request.method, request.url.path, exc, exc_info=exc)
        return JSONResponse({"detail": "Value out of range"}, status_code=422)
    log.error("OverflowError on %s %s: %s", request.method, request.url.path, exc, exc_info=exc)
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


@app.exception_handler(RequestValidationError)
async def _validation_422(request: Request, exc: RequestValidationError):
    """FastAPI's stock 422 echoes each rejected `input`. A raw-JSON NaN /
    Infinity body (rejected by allow_inf_nan=False) can't be serialized
    back, which turned the 422 into a 500 — retry without the echo."""
    from fastapi.encoders import jsonable_encoder
    from fastapi.exception_handlers import request_validation_exception_handler
    from fastapi.responses import JSONResponse
    try:
        return await request_validation_exception_handler(request, exc)
    except ValueError:
        errors = [{k: v for k, v in e.items() if k != "input"} for e in exc.errors()]
        return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)


# ------------------------------------------------------------------
# The built UI
# ------------------------------------------------------------------
STATIC_DIR = Path(os.environ.get("STATIC_DIR", "/app/static"))


if STATIC_DIR.exists():
    mount_static(app, STATIC_DIR)
else:
    @app.get("/")
    def placeholder():
        return {
            "message": "Porchlight API; the UI is not built into this server",
            "static_dir_missing": str(STATIC_DIR),
        }
