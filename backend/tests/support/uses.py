"""A use of the tests' own, whose answers name no project (design 7 decisions
1 and 7; F184.7): plugged into the lookup through the container, with no change
to a shared step, as a later use plugs in. The tests of a session on no
project take it (the `probe_use` fixture).

Its Session still names a Project, since `sessions.project_id` is not null;
nothing of its use's reads it."""

import uuid
from datetime import UTC, datetime

from dependency_injector import providers
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Project, SessionKind, Turn
from app.models import Session as AgentSession
from app.models.reference import SessionState, Surface, TurnCause
from app.schemas.timeline import HeldReason
from app.services.container import ServiceContainer
from app.services.session_use import Scope, SessionUse, SessionUses, TurnEnd

PROBE_KIND = "probe"
"""The tests' own Session Kind, written by `plug_in`."""


class ProbeUse(SessionUse):
    """A use on no project: its start held for the controller alone, in the
    store, its create its columns with no box and no surface; it admits every
    reader of its records, noting each."""

    kind = PROBE_KIND
    gate = frozenset({HeldReason.CONTROLLER_UNREACHABLE})
    in_store = True

    def __init__(self) -> None:
        self.admitted: list[tuple[uuid.UUID, str | None]] = []
        """Each Session and subject `admit_reader` admitted, in order."""

    def scope(self, db: Session, session: AgentSession) -> Scope:
        return Scope(None, None)

    def admit_reader(
        self, db: Session, session: AgentSession, subject: str | None
    ) -> None:
        self.admitted.append((session.id, subject))


def plug_in(container: ServiceContainer, db: Session, use: SessionUse) -> None:
    """`use` added to the container's lookup beside every use it has, its
    Session Kind written to the record; the caller resets the lookup's
    override (`reset_last_overriding`). The kind's surface, which a Session
    Kind cannot leave out, `ProbeUse` never reads."""
    db.add(
        SessionKind(
            code=use.kind,
            name=use.kind.title(),
            surface=Surface.WORK,
            on_timeline=False,
        )
    )
    db.flush()
    uses = SessionUses([*container.session_uses(), use])
    container.session_uses.override(providers.Object(uses))


def probe_session(db: Session, project: Project) -> AgentSession:
    """A `starting` Session of the tests' own use, with the columns a create
    reads."""
    run = AgentSession(
        project_id=project.id,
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
) -> TurnEnd:
    """The end of `session`'s next Turn, carrying `message` with no author,
    written ended now, as the relay reads it; `held` the saves still held."""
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
        result="Done.",
        error=error,
        interrupted=interrupted,
        held=held,
    )
