"""A use of the tests' own, whose answers name no project (design 7 decisions
1 and 7; F184.7): plugged into the lookup through the container, with no change
to a shared step, as a later use plugs in. The tests of a session on no
project take it (the `probe_use` fixture), its Session working no Project."""

import uuid
from datetime import UTC, datetime

from dependency_injector import providers
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import Turn
from app.models.reference import SessionState, TurnCause
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.session_use import Scope, SessionUse, SessionUses, TurnEnd

PROBE_KIND = "standalone"
"""The Session Kind of the tests' own use: `standalone`, the one whose
Sessions work no Project (DB 593), its use the probe's for the test
(`plug_in`)."""


class ProbeUse(SessionUse):
    """A use on no project: its start held for the controller alone, in the
    store, its create its columns with no box and no surface; it admits every
    reader of its records, noting each."""

    kind = PROBE_KIND

    def __init__(self) -> None:
        self.admitted: list[tuple[uuid.UUID, str | None]] = []
        """Each Session and subject `admit_reader` admitted, in order."""

    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        return frozenset({HeldReason.CONTROLLER_UNREACHABLE})

    def in_store(self, db: Session, session: AgentSession) -> bool:
        return True

    def takes_store(self) -> ColumnElement[bool]:
        return AgentSession.kind_code == self.kind

    def scope(self, db: Session, session: AgentSession) -> Scope:
        return Scope(None, None)

    def admit_reader(
        self, db: Session, session: AgentSession, subject: str | None
    ) -> None:
        self.admitted.append((session.id, subject))


def plug_in(container: ServiceContainer, use: SessionUse) -> None:
    """`use` added to the container's lookup, in place of any use of its
    Session Kind; the caller resets the lookup's override
    (`reset_last_overriding`)."""
    uses = SessionUses([*container.session_uses(), use])
    container.session_uses.override(providers.Object(uses))


def probe_session(db: Session) -> AgentSession:
    """A `starting` Session of the tests' own use, on no project, with the
    columns a create reads."""
    run = AgentSession(
        kind_code=PROBE_KIND,
        cwd="/work/Example",
        conversation_id="conversation-1",
        agent="worker",
        model="model-1",
        reasoning_effort="high",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


def turn_end(
    db: Session,
    session: AgentSession,
    message: str = "Book the hall",
    *,
    held: tuple[str, ...] = (),
    error: bool = False,
    interrupted: bool = False,
    result: str = "Done.",
) -> TurnEnd:
    """The end of `session`'s next Turn, carrying `message` with no author,
    written ended now on `result`, as the relay reads it; `held` the saves
    still held."""
    at = datetime.now(UTC)
    last = db.scalar(select(func.max(Turn.seq)).where(Turn.session_id == session.id))
    turn = Turn(
        session_id=session.id,
        seq=(last or 0) + 1,
        message=message,
        started_at=at,
        ended_at=at,
        cause_code=TurnCause.BRIEF,
    )
    db.add(turn)
    db.flush()
    return TurnEnd(
        turn=turn,
        at=at,
        result=result,
        error=error,
        interrupted=interrupted,
        held=held,
    )
