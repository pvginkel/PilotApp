"""The records that a transaction writes for a Session, from the write until their frames go
out (`session_stream_service.py`).

The writer hands them over as it writes them, so that nobody has to read them back. Just before
the transaction commits they take their place in what goes out of their Session, and what comes
behind them there waits until the commit is over: no other thread can send a text between a
commit and the frames of its records. They go out once the commit went through. Where it did not,
they give their place up.
"""

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import SessionRecord
from app.models.reference import RecordKind
from app.schemas.session_schema import SessionRecordSchema
from app.services.session_record_service import (
    STREAM_ENDED_STATES,
    StoredRecord,
    to_record_schema,
)
from app.utils.after_commit import after_commit

_WRITES = "session_writes"
"""Where a database session keeps the writes of its transaction, by Session."""

_COMMITTING = "session_writes_committing"
"""And where those whose commit is under way."""


class Outlet(Protocol):
    """Where the frames go out."""

    def announce(self, writes: "SessionWrites") -> None:
        """The transaction is about to commit, and holds the lock of the Session's row."""

    def deliver(self, writes: "SessionWrites") -> None:
        """It is time for the frames of what was committed."""

    def withdraw(self, writes: "SessionWrites") -> None:
        """Nothing of it was committed, as far as anybody can tell."""


@dataclass(frozen=True)
class WrittenRecord:
    """A record as its writer has it. What goes out is taken from the row as it is written:
    once a later transaction of the same block was rolled back, the row can't be read any
    more."""

    row: SessionRecord
    """For its transaction alone."""
    seq: int
    line: SessionRecordSchema | None
    """In its wire shape; None where not all of it is here. A `send`'s words and author
    stand elsewhere, and so does its Turn's number where the writer didn't give it."""

    @classmethod
    def of(cls, row: SessionRecord, turn: int | None) -> "WrittenRecord":
        is_whole = row.kind_code != RecordKind.SEND and (
            row.turn_id is None or turn is not None
        )
        stored = StoredRecord(row, turn, author=None, words=None)
        return cls(row, row.seq, to_record_schema(stored) if is_whole else None)


def frame_of(line: SessionRecordSchema) -> dict[str, Any]:
    """The data of a written record's frame, the same as one that is read back has."""
    data = line.model_dump(mode="json")
    return data | {"payload": _as_kept(data["payload"])}


class SessionWrites:
    """The records that one transaction writes for one Session, in their order. It is the
    `after_commit()` callback by which their frames go out."""

    def __init__(self, outlet: Outlet, session: AgentSession) -> None:
        self._outlet = outlet
        self._session = session
        self.session_id: uuid.UUID = session.id
        self.records: list[WrittenRecord] = []
        self.ends = False
        """Whether the transaction leaves the Session's stream at its end."""
        self.committed = False
        self.is_dropped = False
        self.queue_of: object | None = None
        """In whose queue it took its place, the outlet's own."""

    def __call__(self) -> None:
        self._outlet.deliver(self)

    def dropped(self) -> None:
        """A commit that went through is told of even where what came after it failed."""
        self.is_dropped = True
        if self.committed:
            self._outlet.deliver(self)
        else:
            self._outlet.withdraw(self)

    def about_to_commit(self) -> None:
        # One whose savepoint was rolled back is none of the transaction's any more.
        self.records = [
            written for written in self.records if inspect(written.row).persistent
        ]
        if self.records:
            self.ends = self._session.state_code in STREAM_ENDED_STATES
            self._outlet.announce(self)

    def __repr__(self) -> str:
        return f"SessionWrites({self.session_id}, {len(self.records)} records)"


def hand_over(
    db: Session,
    outlet: Outlet,
    session: AgentSession,
    record: SessionRecord,
    turn: int | None,
) -> None:
    """Have the frame of a record that the transaction of `db` has just written go out at
    `outlet` once it has committed. The caller holds the lock of the row of `session`.

    Args:
        turn: The number of the record's Turn, where the caller has it
    """
    of_session: dict[uuid.UUID, SessionWrites] = db.info.setdefault(_WRITES, {})
    writes = of_session.get(session.id)
    if writes is None or writes.is_dropped:
        writes = of_session[session.id] = SessionWrites(outlet, session)
    writes.records.append(WrittenRecord.of(record, turn))
    after_commit(writes)


@event.listens_for(Session, "before_commit")
def _announce(db: Session) -> None:
    if db.in_nested_transaction():
        return
    committing = [
        writes for writes in db.info.pop(_WRITES, {}).values() if not writes.is_dropped
    ]
    for writes in committing:
        writes.about_to_commit()
    db.info[_COMMITTING] = committing


@event.listens_for(Session, "after_commit")
def _went_through(db: Session) -> None:
    if not db.in_nested_transaction():
        for writes in db.info.pop(_COMMITTING, ()):
            writes.committed = True


def _as_kept(value: Any) -> Any:
    """A payload in the order of its column, so that a page has the same whether a record
    came live or was read: `jsonb` puts an object's keys by their length in bytes, and those
    of one length by their bytes."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: (len(key.encode()), key.encode()))
        return {key: _as_kept(value[key]) for key in keys}
    if isinstance(value, list):
        return [_as_kept(item) for item in value]
    return value
