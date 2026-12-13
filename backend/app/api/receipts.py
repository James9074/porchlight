"""Receipts of writes that add something, so a lost answer can be asked for again.

A client that got no answer (a timeout, a dropped network, a container that was
replaced) cannot know whether its POST was saved. It sends the request again
with the same `Idempotency-Key`: the answer kept with the first one comes back
and nothing is added twice. The receipt is committed together with the write,
so one never exists without the other.

A DELETE has nothing to add twice, but SQLite gives the id of a deleted newest
row to the next one: sent again, it could take a newer row with it. So a DELETE
keeps a receipt too (`erase_once`), and a request about one row may say when
that row was made (`X-Created-At`): an id that is another row's by now is not
found (`this_row`).

Without the headers nothing changes: every request is its own.
"""
from datetime import datetime, timedelta, timezone
from typing import Annotated, Callable, Optional

from fastapi import Header, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, update
from sqlmodel import Session

from ..db.models import WriteReceiptRow

WriteKey = Annotated[
    Optional[str],
    Header(alias="Idempotency-Key", min_length=8, max_length=100),
]
BornAt = Annotated[Optional[datetime], Header(alias="X-Created-At")]
# Long enough for a tab left open over a holiday; a key is never used again.
KEEP_DAYS = 30


def _seen(session: Session, key: str, path: str) -> Optional[str]:
    row = session.get(WriteReceiptRow, key)
    if row is None:
        return None
    if row.path != path:
        raise HTTPException(422, "Idempotency-Key was used for another request")
    if row.gone:
        raise HTTPException(410, "It was removed since")
    return row.answer


def _again(request: Request, answer: str) -> Response:
    return Response(
        answer, media_type="application/json",
        status_code=getattr(request.scope.get("route"), "status_code", None) or 200,
        # Tells the client that the row it names is the one it made earlier.
        headers={"X-Replayed": "1"},
    )


def _naive(t: datetime) -> datetime:
    """UTC without a zone, as stored."""
    return t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def this_row(row, born: Optional[datetime], missing: str):
    """The row, or 404: gone, or another one that was given its id."""
    if row is None or (born is not None and row.created_at is not None
                       and _naive(row.created_at) != _naive(born)):
        raise HTTPException(404, missing)
    return row


def _drop_old(session: Session) -> None:
    """Old receipts go. A DELETE takes the write lock, so of two equal requests
    at once the second waits here and then finds the receipt."""
    session.exec(delete(WriteReceiptRow).where(
        WriteReceiptRow.created_at
        < datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=KEEP_DAYS)
    ))


def erase_once(
    session: Session,
    request: Request,
    key: Optional[str],
    find: Callable[[], object],
) -> Response:
    """Deletes the row `find` returns (it raises when there is none), once: the
    same request again, by its key, deletes nothing."""
    done = Response(status_code=204)
    path = f"{request.method} {request.url.path}"
    if key is not None:
        _drop_old(session)
    try:
        if key is not None and _seen(session, key, path) is not None:
            session.rollback()
            done.headers["X-Replayed"] = "1"
            return done
        row = find()
        forget_made(session, row)
        session.delete(row)
        if key is not None:
            session.add(WriteReceiptRow(key=key, path=path, answer=""))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return done


def replayed(session: Session, request: Request, key: Optional[str]):
    """The answer already given to this request, or None."""
    before = None if key is None else _seen(session, key, request.url.path)
    return None if before is None else _again(request, before)


def forget_made(session: Session, row) -> None:
    """Call when deleting a row that write_once may have made: its receipt
    must never hand out an id that could be another row's by then."""
    session.exec(
        update(WriteReceiptRow)
        .where(WriteReceiptRow.made_table == row.__tablename__,
               WriteReceiptRow.made_id == row.id)
        .values(gone=True)
    )


def write_once(
    session: Session,
    request: Request,
    key: Optional[str],
    write: Callable[[], BaseModel],
    table: Optional[str] = None,
):
    """`write` makes the change and flushes it (it must not commit) and returns
    the answer. Committed here together with its receipt; the answer of the
    first such request is returned when the key has been seen before.
    `table`: where the row lives that the answer's `id` names."""
    if key is None:
        out = write()
        session.commit()
        return out
    _drop_old(session)
    try:
        before = replayed(session, request, key)
        if before is None:
            out = write()
            session.add(WriteReceiptRow(
                key=key, path=request.url.path, answer=out.model_dump_json(),
                made_table=table, made_id=getattr(out, "id", None) if table else None,
            ))
            session.commit()
            return out
    except Exception:
        # Nothing half made, and the write lock is not kept while answering.
        session.rollback()
        raise
    session.rollback()
    return before
