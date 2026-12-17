"""The use of a project's chat and of a draft's definition chat, Sessions of
Session Kind `chat` (design 7 decision 2; F130; DB 229).

Its start is held for the store's update and the controller, never for its
project's pause (F141.4), a usage halt, the slot or the queue, and takes the
store, its Turn written by its caller (`ChatService`). Its create is boxed
to its project's folder, with Pilot's store surface, which a finished
project's goes without (F5.5). Its turns hold no Block. A send, a resume and
a turn's end take its project's row before its Session's, shared, but an
unattended draft's definition chat's turn end, which Create may follow. A
move of its state tells its project's screens, and a record `chat.md` shows
moves that file's hash. A project's chat closes on the close timer, the
definition chat never (F130.2); either closes on its Chat's row.

Its turn's end lets go of the documents it was writing (the engine's turn
end) and gets the server's follow-up turn while a save of its own is still
held (F79; design 3 §5.1). A turn of an unattended draft's definition chat
that leaves its Session `idle` with no Turn after it, ended in error or not,
is followed in the turn end's transaction by the server's Create project, by
Pilot, the project not paused (F151.2; DB 342). A refusal changes nothing and
goes to the chat as the server's next Turn, `create_refusal`, in Create's
words; once `create_refusals_max` such Turns went to the draft, the end of the
turn the last one started tries Create once more, sends nothing, and none
after tries again.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.orm import Session

from app.models import Chat, Project, Turn
from app.models import Session as AgentSession
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    RecordKind,
    TurnCause,
)
from app.schemas.timeline_work import HeldReason
from app.services.brief_service import create_refused
from app.services.project_turn_ends import follow_up, let_go
from app.services.project_uses import (
    BRAIN_GATE,
    lock_project,
    project_changed,
    project_id_of,
    project_scope,
    talk_closed,
    transcript_recorded,
)
from app.services.session_use import Scope, ServerTurn, SessionUse, TurnEnd
from app.services.start_gate import CHAT_KIND

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)


class ProjectChatUse(SessionUse):
    """A project's chat, and a draft's definition chat."""

    kind = CHAT_KIND

    def __init__(self, container: "ServiceContainer", create_refusals_max: int) -> None:
        """The use of chats, telling the browsers through `container`'s bus
        and creating an unattended draft through its services, on the
        caller's database session.

        Args:
            container: Gives the bus and the services
            create_refusals_max: The refusals of Create project sent to an
                unattended draft's definition chats before the server tries
                once more and then no more (DB 342)
        """
        self._container = container
        self._create_refusals_max = create_refusals_max

    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        """The store's update and the controller (`BRAIN_GATE`)."""
        return BRAIN_GATE

    def in_store(self, db: Session, session: AgentSession) -> bool:
        """Always."""
        return True

    def takes_store(self) -> ColumnElement[bool]:
        """Every Session of its kind."""
        return AgentSession.kind_code == self.kind

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """Its project's box (`project_scope`)."""
        return project_scope(db, session)

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """Its project's row (`lock_project`)."""
        lock_project(db, session, exclusive=exclusive)

    def lock_turn_end(self, db: Session, session: AgentSession) -> None:
        """Its project's row, exclusively for an unattended draft's
        definition chat, whose turn's end may run Create, which takes the row
        for update (`creates`)."""
        lock_project(db, session, exclusive=creates(db, session.id))

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """With `state`, its project's change: the project's status reads
        every `running` Session (DB 228). It has no work item."""
        if state:
            project_changed(self._container, session)

    def recorded(
        self, db: Session, session: AgentSession, kind: RecordKind, payload: Any
    ) -> None:
        """`chat.md`'s hash, where the file shows the record
        (`transcript_recorded`)."""
        transcript_recorded(self._container, db, session, kind, payload)

    def switched(self, db: Session, moved: Sequence[AgentSession]) -> None:
        """Their projects' change, once each."""
        for session in moved:
            project_changed(self._container, session)

    def timed_close(self) -> ColumnElement[bool]:
        """A project's chat open: the definition chat never closes by
        timeout (F130.2)."""
        return exists().where(
            Chat.id == AgentSession.id,
            Chat.closed_at.is_(None),
            Chat.kind_code == ChatKind.PROJECT,
        )

    def closed(self, db: Session, session: AgentSession) -> CloseCause | None:
        """Its Chat's close cause."""
        return db.get_one(Chat, session.id, populate_existing=True).close_cause_code

    def close(
        self, db: Session, session: AgentSession, cause: CloseCause, at: datetime
    ) -> None:
        """Its Chat closed (`talk_closed`)."""
        talk_closed(self._container, db, db.get_one(Chat, session.id), cause, at)

    def let_go(self, db: Session, session: AgentSession) -> tuple[str, ...]:
        """The engine's turn end (`let_go`)."""
        return let_go(self._container, session)

    def next_turn(
        self, db: Session, session: AgentSession, end: TurnEnd
    ) -> ServerTurn | None:
        """The follow-up turn (`follow_up`); else, for an unattended draft's
        definition chat, Create's refusal where the server's Create gives one
        (`_create`)."""
        turn = follow_up(self._container, session, end)
        if turn is None and creates(db, session.id):
            return self._create(db, session)
        return turn

    def _create(self, db: Session, session: AgentSession) -> ServerTurn | None:
        """Under the project's row, held `FOR UPDATE`, and the Session's
        lock, the turn of an unattended draft's definition chat ended `idle`
        with no Turn after it: the server's Create project, Pilot's
        (`ProjectService.create_as_pilot`; F151.2; DB 342). A refusal goes to
        the chat as the server's next Turn, `create_refusal`, while fewer than
        `create_refusals_max` went to the draft's definition chats, counted
        from those Turns (DB decision 77). Once that many did, Create is tried
        once more at the end of the turn the last one started, and not after:
        refused then, nothing is sent and the draft's Create is a member's."""
        sent = _refusals_sent(db, project_id_of(session))
        spent = sent >= self._create_refusals_max
        if spent and not _answers_a_refusal(db, session.id):
            return None
        refusal = self._container.project_service().create_as_pilot(
            project_id_of(session)
        )
        if refusal is None:
            logger.info("Session %s's turn end created its draft", session.id)
            return None
        if spent:
            logger.info(
                "Session %s's turn end found Create refused after %d refusals"
                " sent: the server tries no more: %s",
                session.id,
                sent,
                refusal,
            )
            return None
        logger.info("Session %s gets Create's refusal: %s", session.id, refusal)
        return ServerTurn(create_refused(refusal), TurnCause.CREATE_REFUSAL)


def creates(db: Session, session_id: uuid.UUID) -> bool:
    """Whether the Session is the definition chat of an unattended draft,
    whose turn's end the server's Create may follow (DB 342). Read before
    the project's row is locked, it can only have stopped holding since:
    neither a draft nor the flag comes back."""
    return bool(
        db.scalar(
            select(
                exists().where(
                    Chat.id == session_id,
                    Chat.kind_code == ChatKind.DEFINITION,
                    Project.id == Chat.project_id,
                    Project.unattended.is_(True),
                    Project.state_code == ProjectState.DRAFT,
                )
            )
        )
    )


def _refusals_sent(db: Session, project_id: uuid.UUID) -> int:
    """The Turns carrying Create's refusal to the draft's definition chats."""
    return (
        db.scalar(
            select(func.count())
            .select_from(Turn)
            .join(Chat, Chat.id == Turn.session_id)
            .where(
                Chat.project_id == project_id,
                Turn.cause_code == TurnCause.CREATE_REFUSAL,
            )
        )
        or 0
    )


def _answers_a_refusal(db: Session, session_id: uuid.UUID) -> bool:
    """Whether the Session's latest Turn that carries no other on, neither
    the follow-up nor a re-create's, carried Create's refusal."""
    latest = db.scalar(
        select(Turn.cause_code)
        .where(
            Turn.session_id == session_id,
            Turn.cause_code.not_in((TurnCause.FOLLOW_UP, TurnCause.CARRY_ON)),
        )
        .order_by(Turn.seq.desc())
        .limit(1)
    )
    return latest is TurnCause.CREATE_REFUSAL
