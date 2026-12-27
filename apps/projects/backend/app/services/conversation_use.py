"""The use of a Conversation, a session outside Pilot's with Pilot, Sessions
of Session Kind `conversation` (design 7 decision 2; DB decision 77; DB 335).

Its start is held as a project's chat's is: for the store's update and the
controller, never for its project's pause, a usage halt, the slot or the
queue, and takes the store, its Turn written by its caller
(`ConversationService`). Its create is boxed to its project's folder, with
Pilot's store surface, which a finished project's goes without (F5.5). Its
turns hold no Block. A send, a resume and a turn's end take its project's
row before its Session's, shared. A move of its state and a failed send tell
its project's screens, and a record `chat.md` shows moves that file's hash.
Its turn's end lets go of the documents it was writing (the engine's turn
end) and gets the server's follow-up turn while a save of its own is still
held (F79; design 3 §5.1). It closes on the close timer as a project's chat
does, on its Conversation's row (F150.12; DB 334).
"""

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, exists
from sqlalchemy.orm import Session

from app.models import Conversation
from app.models import Session as AgentSession
from app.models.reference import CloseCause, RecordKind
from app.schemas.timeline_work import HeldReason
from app.services.project_turn_ends import follow_up, let_go
from app.services.project_uses import (
    BRAIN_GATE,
    lock_project,
    project_changed,
    project_scope,
    talk_closed,
    transcript_recorded,
)
from app.services.session_use import Scope, ServerTurn, SessionUse, TurnEnd
from app.services.start_gate import CONVERSATION_KIND

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


class ConversationUse(SessionUse):
    """A Conversation with Pilot."""

    kind = CONVERSATION_KIND

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of conversations, telling the browsers through
        `container`'s bus."""
        self._container = container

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

    def send_failed(self, db: Session, session: AgentSession) -> None:
        """Its project's change: a conversation's title on the timeline reads
        every Turn's words, the failed one's among them (DB 641)."""
        project_changed(self._container, session)

    def timed_close(self) -> ColumnElement[bool]:
        """Its Conversation open."""
        return exists().where(
            Conversation.id == AgentSession.id, Conversation.closed_at.is_(None)
        )

    def closed(self, db: Session, session: AgentSession) -> CloseCause | None:
        """Its Conversation's close cause."""
        return db.get_one(
            Conversation, session.id, populate_existing=True
        ).close_cause_code

    def close(
        self, db: Session, session: AgentSession, cause: CloseCause, at: datetime
    ) -> None:
        """Its Conversation closed (`talk_closed`)."""
        talk_closed(
            self._container, db, db.get_one(Conversation, session.id), cause, at
        )

    def let_go(self, db: Session, session: AgentSession) -> tuple[str, ...]:
        """The engine's turn end (`let_go`)."""
        return let_go(self._container, session)

    def next_turn(
        self, db: Session, session: AgentSession, end: TurnEnd
    ) -> ServerTurn | None:
        """The follow-up turn (`follow_up`)."""
        return follow_up(self._container, session, end)
