"""SQLite session + init."""
import os
from sqlalchemy import event
from sqlmodel import SQLModel, create_engine, Session

DB_PATH = os.environ.get("FINANCE_DB_PATH", "/data/finance.db")
DB_URL = f"sqlite:///{DB_PATH}"

# timeout: how long a writer waits on another connection's write lock
# before 'database is locked' (pysqlite's default is 5 s). Short writes
# made while a sync or reconcile commits should queue, not 500.
# pool: one connection per worker thread (Starlette has 40) and some over.
# With the default 15, a burst of parallel reads (a page opening, two devices)
# leaves every thread waiting for a connection whose owner needs a thread to
# give it back: nothing moves for 30 s, then 500s.
engine = create_engine(
    DB_URL, echo=False, pool_size=20, max_overflow=40,
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def init_db() -> None:
    parent = os.path.dirname(DB_PATH)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    from . import models  # noqa: F401
    SQLModel.metadata.create_all(engine)
    _apply_light_migrations()
    with engine.connect() as conn:
        from sqlalchemy import text
        conn.execute(text("PRAGMA journal_mode=WAL"))
    # Seed default categorization rules. Idempotent — only inserts
    # rules that don't already exist (matched on pattern+category).
    from sqlmodel import Session
    from ..engine.categorize import seed_default_rules
    from ..engine.cashclass import seed_default_flow_rules
    from ..engine.snaptrade_sync import reclassify_account_types
    with Session(engine) as s:
        seed_default_rules(s)
        seed_default_flow_rules(s)
        reclassify_account_types(s)


def _apply_light_migrations() -> None:
    """Additive-only migrations for SQLite databases created before a column
    was added. Each entry is idempotent via a PRAGMA check. Keep them small
    and only use this for ADD COLUMN / CREATE INDEX — anything destructive
    needs Alembic.
    """
    from sqlalchemy import text
    additions: dict[str, list[tuple[str, str]]] = {
        "manual_assets": [
            ("source_url", "TEXT"),
            ("mortgage_balance", "REAL"),
            ("last_refreshed_at", "DATETIME"),
            ("closing_cost_pct", "REAL NOT NULL DEFAULT 10.0"),
        ],
        "accounts": [
            ("archived", "BOOLEAN NOT NULL DEFAULT 0"),
            ("type_manual", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "simplefin_transactions": [
            ("category", "TEXT"),
            ("category_manual", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "activities": [
            ("transfer_pair_id", "TEXT"),
        ],
        "simplefin_snapshots": [
            ("balance_as_of", "DATETIME"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in additions.items():
            existing = {row[1] for row in conn.execute(
                text(f"PRAGMA table_info({table})")
            ).fetchall()}
            for col, coltype in cols:
                if col not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}"))

        # snapshots: enforce one row per (snapshot_date, account_id). If the
        # DB pre-dates this constraint it may hold duplicates (sync-vs-cron
        # races), so dedupe first, keeping the row with the most recent
        # created_at.
        existing_indexes = {
            row[1] for row in conn.execute(
                text("PRAGMA index_list(snapshots)")
            ).fetchall()
        }
        if "uq_snapshot_date_account" not in existing_indexes:
            conn.execute(text("""
                DELETE FROM snapshots
                WHERE id NOT IN (
                    SELECT MAX(id)
                    FROM snapshots
                    GROUP BY snapshot_date, account_id
                )
            """))
            conn.execute(text(
                "CREATE UNIQUE INDEX uq_snapshot_date_account "
                "ON snapshots(snapshot_date, account_id)"
            ))


def get_session():
    with Session(engine) as session:
        yield session
