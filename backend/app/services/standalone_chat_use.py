"""The use of Chat's chats, Sessions of Session Kind `standalone`, each the
run of a Standalone Chat, on no project (design 7 decisions 1, 2 and 5, §8;
DB decision 93; F179.4, F182.13, F183.2).

One use serves both kinds of chat, reading its chat's kind where the two
differ. A chat in an environment's run is placed in the Environment its chat
is bound to, in the chat's folder, from its create on (DB 674), and its start
brings that environment up by Pilot's start for a person, which takes no
claim (`PersonStart`; DB 683). Its start is held for the controller, and for
the store's update only where its run is in the store, its chat bound to the
store's environment (DB 229): never for a project's pause, a usage halt, the
slot or the queue, so it takes no slot. Its create has no box and no
surface, so its token is minted for no one and its turns record no Effect and
add no Item (F179.4; DB 679).

A send and a turn's end take its chat's row before its Session's (design 7
§8, point 3), as the project's uses take their project's. Its turn's end,
however it ended, makes the conversation its run started its chat's, where
the chat has none: the first of its runs to come up gives the chat its
conversation, once (DB 673). Nothing more follows a turn: no follow-up, and
no nudge for one that met the quota wall, which ends with Claude's reason.

What the browsers are told is Chat's own (`standalone_chat_changed`), sent to
every person's connections once the transaction commits: a chat made, a turn
begun, and a turn ended, which a move of its run's state out of the turn
tells, a failed send among them. No project's event names a chat.
"""

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import StandaloneChat, StandaloneChatRun
from app.models.reference import SessionState, StandaloneChatKind
from app.schemas.standalone_chats import (
    StandaloneChatChange,
    StandaloneChatChangedSchema,
)
from app.schemas.timeline import HeldReason
from app.services.every_person import tell_every_person
from app.services.session_use import Scope, SessionUse, TurnEnd
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

STANDALONE_KIND = "standalone"
"""The Session Kind of a Standalone Chat's run, on no project (DB 593)."""

EVENT_NAME = "standalone_chat_changed"
"""The SSE event a chat's move travels as, `StandaloneChatChangedSchema`'s
shape."""

GATE = frozenset({HeldReason.CONTROLLER_UNREACHABLE})
"""The gate's reasons that can hold a run's start outside the store."""

IN_STORE_GATE = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
"""The gate's reasons that can hold a run's start in the store (DB 229)."""

ANSWERING = (SessionState.HELD, SessionState.STARTING, SessionState.RUNNING)
"""The states of a run's Session in which Claude is answering in its chat
(DB 672)."""


class StandaloneChatUse(SessionUse):
    """A run of one of Chat's chats."""

    kind = STANDALONE_KIND

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of Chat's runs, reading the store and telling the browsers
        through `container`."""
        self._container = container

    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        """The controller; and the store's update where its run is in the
        store (`EnvironmentStore.was_a_store`)."""
        if session.environment_id is not None and (
            self._container.environment_store().was_a_store(db, session.environment_id)
        ):
            return IN_STORE_GATE
        return GATE

    def for_person(self, db: Session, session: AgentSession) -> bool:
        """A chat in an environment's run: always."""
        return run_chat(db, session.id).kind_code is StandaloneChatKind.ENVIRONMENT

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """A chat in an environment's: no box and no surface, the session
        the operator starts there (F179.4)."""
        return Scope(None, None)

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """Its chat's row (`lock_chat`)."""
        lock_chat(db, run_chat_id(db, session.id))

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """With `state`, its chat's turn ended where its run's Session is
        `ANSWERING` no more."""
        if state and session.state_code not in ANSWERING:
            chat_changed(self._container, run_chat_id(db, session.id), "turn_ended")

    def send_failed(self, db: Session, session: AgentSession) -> None:
        """Its chat's turn ended: the send's Turn ended with its error."""
        chat_changed(self._container, run_chat_id(db, session.id), "turn_ended")

    def ended(self, db: Session, session: AgentSession, end: TurnEnd) -> None:
        """Its run came up (`_came_up`)."""
        _came_up(db, session)

    def stopped_turn_ended(self, db: Session, session: AgentSession) -> None:
        """Its run came up (`_came_up`)."""
        _came_up(db, session)


def run_chat_id(db: Session, run_id: uuid.UUID) -> uuid.UUID:
    """The id of the chat the run `run_id` runs."""
    return db.scalars(
        select(StandaloneChatRun.standalone_chat_id).where(
            StandaloneChatRun.id == run_id
        )
    ).one()


def run_chat(db: Session, run_id: uuid.UUID) -> StandaloneChat:
    """The chat the run `run_id` runs."""
    return db.get_one(StandaloneChat, run_chat_id(db, run_id))


def lock_chat(db: Session, chat_id: uuid.UUID) -> StandaloneChat | None:
    """The chat's row, held `FOR NO KEY UPDATE` until the transaction ends and
    read as the lock found it: taken before its runs' Sessions', the lock
    order of a send, a turn's end, a stop and a failed start. A run's insert
    naming the chat in its foreign key takes no lock it conflicts with. None
    where no chat has the id."""
    return db.scalars(
        select(StandaloneChat)
        .where(StandaloneChat.id == chat_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).one_or_none()


def chat_changed(
    container: "ServiceContainer", chat_id: uuid.UUID, change: StandaloneChatChange
) -> None:
    """Tell every person's connections, once the transaction commits, that
    the chat moved by `change`."""
    after_commit(_Told(container, chat_id, change))


def _came_up(db: Session, session: AgentSession) -> None:
    """At a turn's end of the run `session`, under its chat's row and its
    own: the conversation its run started is its chat's, where the chat has
    none yet (DB 673)."""
    chat = run_chat(db, session.id)
    if chat.conversation_id is None and session.conversation_id is not None:
        chat.conversation_id = session.conversation_id


@dataclass(frozen=True)
class _Told:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    chat_id: uuid.UUID
    change: StandaloneChatChange

    def __call__(self) -> None:
        payload = StandaloneChatChangedSchema(chat_id=self.chat_id, change=self.change)
        tell_every_person(
            self.container,
            self.container.sse_connection_manager(),
            payload.model_dump(mode="json"),
            EVENT_NAME,
            "chat",
        )
