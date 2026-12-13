"""Process-level locks that gate mutually-exclusive heavy operations.

SQLite is single-writer and we generally assume a single uvicorn worker,
so a threading lock is enough to serialize operations that shouldn't
interleave — notably the SnapTrade full-sync (which deletes then inserts
positions) and the historical backfill (which writes a snapshot per day
per account). Without serialization, cron-vs-manual-sync overlap can
orphan writes or create duplicate rows.

The `try_acquire` context manager returns False (and skips the body)
when the lock is already held — perfect for "don't run if already
running" semantics on cron jobs.
"""
from __future__ import annotations
from contextlib import contextmanager
from threading import Lock

# Serializes any DB-write-heavy sync/backfill job. Held by whichever of
# full_sync / backfill_historical / scheduler job is currently running.
sync_lock = Lock()


@contextmanager
def try_acquire(lock: Lock):
    """Non-blocking acquire. Yields True if we got the lock (and releases on
    exit), False if it was already held.
    """
    acquired = lock.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            lock.release()
