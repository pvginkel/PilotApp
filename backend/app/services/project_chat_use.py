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
moves that file's hash.
"""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import Chat, Project
from app.models import Session as AgentSession
from app.models.reference import ChatKind, ProjectState, RecordKind
from app.schemas.timeline import HeldReason
from app.services.project_uses import (
    lock_project,
    project_changed,
    project_scope,
    transcript_recorded,
)
from app.services.session_use import Scope, SessionUse
from app.services.start_gate import CHAT_KIND

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


class ProjectChatUse(SessionUse):
    """A project's chat, and a draft's definition chat."""

    kind = CHAT_KIND
    gate = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
    in_store = True

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of chats, telling the browsers through `container`'s bus."""
        self._container = container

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
