"""A Session's records: the one read function and the writer (design 2 §10,
§11.4); and its Turns as its session log reads them, what each was sent.

`read_records` is the only query of `session_records` in the server; a test
pins it. The writer numbers a record under the Session row's lock, so a
Session's records run from 1 without a gap in the order written (DB assertion
217), and hands it to the Session's hub, which sends it once it is committed.
"""

import uuid
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from prometheus_client import Counter
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.exceptions import RecordNotFoundException
from app.models import Session as AgentSession
from app.models import SessionRecord, Turn, User
from app.models.reference import RecordKind, SessionState
from app.schemas.session_schema import (
    ClaudeRecordSchema,
    ResultRecordSchema,
    SendRecordSchema,
    ServerRecordSchema,
    SessionRecordSchema,
)
from app.services.session_use import SessionUses

if TYPE_CHECKING:
    from app.services.session_stream_service import SessionStreamService

STREAM_ENDED_STATES = (SessionState.ENDED, SessionState.FAILED)
"""The states in which a Session's stream has ended after its last record
(§11.2)."""

RECORDS_WRITTEN_TOTAL = Counter(
    "pilot_records_written_total",
    "Session Records written, by kind",
    ["kind"],
)

# A backwards search reads the last record alone first, then pages of this.
_SEARCH_PAGE = 32

_EACH_PAGE = 500
"""The records one read of `each_record` takes, in order."""


@dataclass(frozen=True)
class StoredRecord:
    """A Session Record as the one read function reads it."""

    record: SessionRecord
    turn: int | None
    """The number of the record's Turn."""
    author: str | None
    """A `send`'s author, by handle."""
    words: str | None
    """A `send`'s words, its Turn's (DB assertion 219)."""


@dataclass(frozen=True)
class SentTurn:
    """A Turn as the session log reads it: what was sent, and by whom."""

    turn: int
    at: datetime
    author: str | None
    """The author's handle; none for the server's own Turn."""
    message: str


@dataclass(frozen=True)
class RecordPage:
    records: list[StoredRecord]
    ended: bool


@dataclass(frozen=True)
class StreamPosition:
    """Where a Session's records stand in a controller session's raw file."""

    controller_session: str
    raw_offset: int


def read_records(
    db: Session,
    session_id: uuid.UUID,
    *,
    after: int = 0,
    before: int | None = None,
    turn_id: int | None = None,
    ids: Collection[int] | None = None,
    kind: RecordKind | None = None,
    payload_type: str | None = None,
    limit: int,
    newest_first: bool = False,
) -> list[StoredRecord]:
    """The Session's records after the `seq` `after`, and before `before` when
    given, of the Turn `turn_id` when given, among the records `ids` when
    given, of `kind` when given, whose payload's `type` is `payload_type`
    when given, at most `limit`, in order, or newest first."""
    is_send = SessionRecord.kind_code == RecordKind.SEND
    bounds = [SessionRecord.session_id == session_id, SessionRecord.seq > after]
    if before is not None:
        bounds.append(SessionRecord.seq < before)
    if turn_id is not None:
        bounds.append(SessionRecord.turn_id == turn_id)
    if ids is not None:
        bounds.append(SessionRecord.id.in_(ids))
    if kind is not None:
        bounds.append(SessionRecord.kind_code == kind)
    if payload_type is not None:
        bounds.append(SessionRecord.payload["type"].astext == payload_type)
    statement = (
        select(
            SessionRecord,
            Turn.seq,
            case((is_send, User.handle)),
            case((is_send, Turn.words)),
        )
        .outerjoin(Turn, Turn.id == SessionRecord.turn_id)
        .outerjoin(User, User.id == Turn.author_user_id)
        .where(*bounds)
        .order_by(SessionRecord.seq.desc() if newest_first else SessionRecord.seq)
        .limit(limit)
    )
    # Indexed, not unpacked: mypy types this select's rows as `Row[*tuple[Any, ...]]`,
    # whose unpacking it reads as `object`.
    return [
        StoredRecord(row[0], row[1], row[2], row[3]) for row in db.execute(statement)
    ]


def each_record(
    db: Session,
    session_id: uuid.UUID,
    kind: RecordKind,
    payload_type: str | None = None,
    *,
    after: int = 0,
) -> Iterator[StoredRecord]:
    """Every record of the Session of `kind` after the `seq` `after`, whose
    payload's `type` is `payload_type` when given, in order, a page at a
    time."""
    while True:
        page = read_records(
            db,
            session_id,
            after=after,
            kind=kind,
            payload_type=payload_type,
            limit=_EACH_PAGE,
        )
        yield from page
        if len(page) < _EACH_PAGE:
            return
        after = page[-1].record.seq


def last_record(db: Session, session_id: uuid.UUID) -> StoredRecord | None:
    """The Session's last record; None before its first."""
    return next(iter(read_records(db, session_id, limit=1, newest_first=True)), None)


def stream_position(
    db: Session, session_id: uuid.UUID, *, replaced_by: Collection[str] = ()
) -> StreamPosition | None:
    """The controller session and raw offset of the Session's last `claude` or
    `result` record; None before its first, and None when a `server` record
    whose `type` is one of `replaced_by` follows it."""
    before, limit = None, 1
    while True:
        page = read_records(
            db, session_id, before=before, limit=limit, newest_first=True
        )
        for stored in page:
            record = stored.record
            if record.raw_offset is not None and record.controller_session is not None:
                return StreamPosition(record.controller_session, record.raw_offset)
            if (
                record.kind_code == RecordKind.SERVER
                and record.payload.get("type") in replaced_by
            ):
                return None
        if len(page) < limit:
            return None
        before, limit = page[-1].record.seq, _SEARCH_PAGE


def to_record_schema(stored: StoredRecord) -> SessionRecordSchema:
    """The record in its wire shape (§11.2)."""
    record = stored.record
    base: dict[str, Any] = {
        "seq": record.seq,
        "at": record.at,
        "turn": stored.turn,
        "kind": record.kind_code.value,
    }
    match record.kind_code:
        case RecordKind.CLAUDE:
            return ClaudeRecordSchema.model_validate(
                base | {"payload": record.payload, "raw_offset": record.raw_offset}
            )
        case RecordKind.RESULT:
            return ResultRecordSchema.model_validate(base | {"payload": record.payload})
        case RecordKind.SERVER:
            return ServerRecordSchema.model_validate(base | {"payload": record.payload})
        case RecordKind.SEND:
            return SendRecordSchema.model_validate(
                base | {"author": stored.author, "message": stored.words}
            )


class SessionRecordService:
    """Writes a Session's records and reads its pages and its Turns, in the
    caller's transaction. What a record moves on the browsers, and the rows
    taken before a Session's, are its use's (`SessionUse.recorded`,
    `SessionUse.lock`)."""

    def __init__(
        self,
        db: Session,
        session_streams: "SessionStreamService",
        session_uses: SessionUses,
    ) -> None:
        self.db = db
        self._streams = session_streams
        self._uses = session_uses

    def require_session(self, session_id: uuid.UUID) -> AgentSession:
        """The Session.

        Raises:
            RecordNotFoundException: No Session has the id
        """
        session = self.db.get(AgentSession, session_id)
        if session is None:
            raise RecordNotFoundException("Session", str(session_id))
        return session

    def lock_session(self, session_id: uuid.UUID) -> AgentSession:
        """The Session row, `SELECT … FOR UPDATE`: locked, and read afresh, until
        the transaction ends.

        Raises:
            RecordNotFoundException: No Session has the id
        """
        session = self.db.get(
            AgentSession, session_id, with_for_update=True, populate_existing=True
        )
        if session is None:
            raise RecordNotFoundException("Session", str(session_id))
        return session

    def lock_ahead(self, session_id: uuid.UUID) -> None:
        """The rows the Session's use takes before its Session's row, held
        until the transaction ends (`SessionUse.lock`): taken before the
        Session's, the lock order of a send, a resume, a stop and a failed
        start.

        Raises:
            RecordNotFoundException: No Session has the id
        """
        session = self.require_session(session_id)
        self._uses.of(session).lock(self.db, session)

    def require_reader(
        self, session_id: uuid.UUID, subject: str | None
    ) -> AgentSession:
        """The Session, its records, Turns and stream read by the caller
        signed in as `subject`, None with no sign-in, once its use admits
        them (`SessionUse.admit_reader`).

        Raises:
            RecordNotFoundException: No Session has the id
        """
        session = self.require_session(session_id)
        self._uses.of(session).admit_reader(self.db, session, subject)
        return session

    def append(
        self,
        session_id: uuid.UUID,
        kind: RecordKind,
        *,
        payload: Any = None,
        turn_id: int | None = None,
        turn: int | None = None,
        raw_offset: int | None = None,
        controller_session: str | None = None,
    ) -> SessionRecord:
        """Write the Session's next record, numbered under its row's lock.

        The lock is held until the transaction ends, so the caller commits one
        record per transaction. The Session's hub sends it once the
        transaction has committed; a rollback sends nothing.

        Args:
            turn: The number of the Turn `turn_id`, where the caller has it:
                without it the hub reads the record back

        Raises:
            RecordNotFoundException: No Session has the id
        """
        session = self.lock_session(session_id)
        last = last_record(self.db, session_id)
        record = SessionRecord(
            session_id=session_id,
            seq=(0 if last is None else last.record.seq) + 1,
            kind_code=kind,
            payload=payload,
            turn_id=turn_id,
            raw_offset=raw_offset,
            controller_session=controller_session,
        )
        self.db.add(record)
        self.db.flush()
        RECORDS_WRITTEN_TOTAL.labels(kind=kind.value).inc()
        self._streams.written(self.db, session, record, turn)
        self._uses.of(session).recorded(self.db, session, kind, payload)
        return record

    def read_page(self, session_id: uuid.UUID, *, after: int, limit: int) -> RecordPage:
        """The Session's records after `after`, at most `limit`, and whether the
        page ends its stream.

        Raises:
            RecordNotFoundException: No Session has the id
        """
        # The state is read before the records: a stream that has ended has
        # every record committed before that.
        state = self.db.scalar(
            select(AgentSession.state_code).where(AgentSession.id == session_id)
        )
        if state is None:
            raise RecordNotFoundException("Session", str(session_id))
        records = read_records(self.db, session_id, after=after, limit=limit + 1)
        return RecordPage(
            records=records[:limit],
            ended=state in STREAM_ENDED_STATES and len(records) <= limit,
        )

    def read_turns(self, session_id: uuid.UUID) -> list[SentTurn]:
        """The Session's Turns in order, each with what was sent and its
        author, the server's own included, which no record carries.

        Raises:
            RecordNotFoundException: No Session has the id
        """
        self.require_session(session_id)
        statement = (
            select(Turn.seq, Turn.started_at, User.handle, Turn.message)
            .outerjoin(User, User.id == Turn.author_user_id)
            .where(Turn.session_id == session_id)
            .order_by(Turn.seq)
        )
        return [
            SentTurn(turn, at, author, message)
            for turn, at, author, message in self.db.execute(statement)
        ]
