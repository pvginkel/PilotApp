"""The use of Chat's chats, Sessions of Session Kind `standalone`, each the
run of a Standalone Chat, on no project (design 7 decisions 1, 2 and 5, §8;
DB decision 93; F179.4, F182.13, F183.2).

One use serves both kinds of chat, reading its chat's kind where the two
differ. A chat in an environment's run is placed in the Environment its chat
is bound to, in the chat's folder, from its create on (DB 674), and its start
brings that environment up by Pilot's start for a person, which takes no
claim (`Agents.bring_up_for_person`; DB 683). Its create has no box and no
surface, so its token is minted for no one and its turns record no Effect and
add no Item (F179.4; DB 679). A Pilot chat's run takes the store as the record names it at
its start, the store started where it is stopped, as a project chat's does,
in the store repo's root (DB 673, 674; F181.4). It reads only: its create is
boxed with nothing under `/work` it writes and no surface, its `env` naming
its Session and no project (`reading_scope`; F181.2).

A run's start is held for the controller, and for the store's update where
its run is in the store, a Pilot chat's or one whose chat is bound to the
store's environment (DB 229): never for a project's pause, a usage halt, the
slot or the queue, so it takes no slot. The store's acts take such a run as
they take a project chat (`EnvironmentStore.in_store`): the update's stop
stops it running or starting, and at its `stopped_at` every open run in the
store not held closes (DB 280, 675); the restart on drift waits while one runs
or starts (DB 648). The switch to a new store binds the chats bound to the one
it replaces to it, in their own folders (DB 647).

A send and a turn's end take its chat's row before its Session's (design 7
§8, point 3), as the project's uses take their project's. Its turn's end,
however it ended, makes the conversation its run started its chat's, where
the chat has none: the first of its runs to come up gives the chat its
conversation, once (DB 673); and asks for the title KubeCoder reports for its
session, read once that end commits (`StandaloneChatTitles`; DB 681). No
follow-up and no nudge follow a turn: one that met the quota wall ends with
Claude's reason.

A run closes once, `closed_at` set (DB 675). The close timer closes an open
one `chat_close_timeout` after its last turn's end, as it closes a project's
chat, and the store's update at its `stopped_at`, the close's `server` record
keeping its cause (DB decision 93.9): the update's, written at the end of a
turn still ending then, is read from that instant. Its environment stopped or
gone closes it then, its record naming that (F183.9): stopped by a person, by
KubeCoder or by the room made at the node's cap, or deleted, at the end of
its turn in flight, which the relay ends where it is, or, with none in
flight, at the fleet stream's report of the stop (`EnvironmentStops`). A turn
in flight its environment's deletion ended fails, "It was deleted" (F183.4),
and the chat stays bound to the gone environment (DB 670) until a pick binds
it to another of its repository (`StandaloneChatService.bind`). A restart
under a turn closes nothing: the relay carries the turn on in a new
controller session once the environment is back, as it carries a project
chat's (DB 675). A failed start closes it in the failure's transaction, at
its failed Turn's end, that Turn and the failure's record saying the
controller's words alone, none where it gave none (F180.4, F183.4); and
a person's Stop before its Session came up closes it at the stopped Turn's
end (`StandaloneChatService.stop`; F180.1). Those two end in their Turn and
write no close's record: the chat shows no divider for them. A chat in an
environment's start lists the chat's folder there before each create of its
session, since KubeCoder leaves an unboxed create's folder unchecked and fails
its first turn's spawn instead; a start that finds it missing from an
environment a pick bound the chat to binds the chat back, in that
transaction, to the environment it ran in before (DB 676).

What the browsers are told is Chat's own (`standalone_chat_changed`), sent to
every person's connections once the transaction commits: a chat made, a turn
begun, a turn ended, which a move of its run's state out of the turn tells,
a failed send among them, a run closed, a title changed, and a chat bound to
another environment, by a pick, the bind back or the store's switch. Each
names the run it is about, where it is about one, so that a page can listen to
a new run before its first word. No project's event names a chat. Each of them
has the dot of Chat sent to Core again (`core_badges.py`).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, exists, select, update
from sqlalchemy.orm import Session

from app.agents.calls import DELETED, FAILED
from app.models import Session as AgentSession
from app.models import StandaloneChat, StandaloneChatRun, StoreUpdate, Turn
from app.models.reference import CloseCause, SessionState, StandaloneChatKind
from app.schemas.standalone_chats import (
    StandaloneChatChange,
    StandaloneChatChangedSchema,
)
from app.schemas.timeline_work import HeldReason, StopCause
from app.services.chat_close_service import recorded_close
from app.services.controller_problems import ControllerProblem
from app.services.every_person import tell_every_person
from app.services.session_scope import reading_scope
from app.services.session_use import (
    ClosedWith,
    MissingFolder,
    RunCloseCause,
    Scope,
    SessionUse,
    TurnEnd,
)
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

STANDALONE_KIND = "standalone"
"""The Session Kind of a Standalone Chat's run, on no project (DB 593)."""

EVENT_NAME = "standalone_chat_changed"
"""The SSE event a chat's move travels as, `StandaloneChatChangedSchema`'s
shape."""

CHANNEL = "projects/chats"
"""The channel of Core's that it goes on, but for a move of a read mark."""

GATE = frozenset({HeldReason.CONTROLLER_UNREACHABLE})
"""The gate's reasons that can hold a run's start outside the store."""

IN_STORE_GATE = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
"""The gate's reasons that can hold a run's start in the store (DB 229)."""

ANSWERING = (SessionState.HELD, SessionState.STARTING, SessionState.RUNNING)
"""The states of a run's Session in which Claude is answering in its chat
(DB 672)."""

DELETED_CAUSES = (StopCause.ENVIRONMENT_DELETING, StopCause.ENVIRONMENT_GONE)
"""The causes of a stop made elsewhere that are its environment's deletion."""


class StandaloneChatUse(SessionUse):
    """A run of one of Chat's chats."""

    kind = STANDALONE_KIND

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of Chat's runs, reading the store and telling the browsers
        through `container`."""
        self._container = container

    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        """The controller; and the store's update where its run is in the
        store: a Pilot chat's (`in_store`), or one in an Environment that is
        or was the store (`EnvironmentStore.was_a_store`)."""
        if self.in_store(db, session) or (
            session.environment_id is not None
            and self._container.environment_store().was_a_store(
                db, session.environment_id
            )
        ):
            return IN_STORE_GATE
        return GATE

    def in_store(self, db: Session, session: AgentSession) -> bool:
        """A Pilot chat's run: always (DB 674)."""
        return run_chat(db, session.id).kind_code is StandaloneChatKind.PILOT

    def takes_store(self) -> ColumnElement[bool]:
        """A Pilot chat's run."""
        return exists().where(
            StandaloneChatRun.id == AgentSession.id,
            StandaloneChat.id == StandaloneChatRun.standalone_chat_id,
            StandaloneChat.kind_code == StandaloneChatKind.PILOT,
        )

    def for_person(self, db: Session, session: AgentSession) -> bool:
        """A chat in an environment's run: always."""
        return run_chat(db, session.id).kind_code is StandaloneChatKind.ENVIRONMENT

    def checks_folder(self, db: Session, session: AgentSession) -> bool:
        """A chat in an environment's run, whose create is unboxed: always
        (DB 676; F180.5)."""
        return run_chat(db, session.id).kind_code is StandaloneChatKind.ENVIRONMENT

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """A Pilot chat's: it reads only (`reading_scope`; F181.2). A chat in
        an environment's: no box and no surface, the session the operator
        starts there (F179.4)."""
        if self.in_store(db, session):
            return reading_scope(session)
        return Scope(None, None)

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """Its chat's row (`lock_chat`)."""
        lock_chat(db, run_chat_id(db, session.id))

    def start_reason(self, reason: str, words: str) -> str:
        """The controller's words alone, empty where it gave none, so that
        the turn reads failed with no reason (F180.4, F183.4)."""
        return words

    def start_failed(
        self,
        db: Session,
        session: AgentSession,
        reason: str,
        refusal: ControllerProblem | None,
    ) -> None:
        """Its run closed at its failed Turn's end, that Turn failed with the
        start's reason, `start_reason`'s, or "Failed" where the controller
        gave no words, where its send wrote none (DB 675; F180.4, F183.4). A
        start that found its chat's folder missing from its environment
        (`MissingFolder`) binds its chat back (`_bind_back`; DB 676)."""
        turn = _latest_turn(db, session.id)
        if turn.error is None:
            # Its error is what marks it failed, and an empty one is written
            # as none.
            turn.error = reason or FAILED
        # The failure ended the Turn.
        assert turn.ended_at is not None
        close_run(self._container, db, session.id, turn.ended_at)
        if isinstance(refusal, MissingFolder):
            _bind_back(self._container, db, session)

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """With `state`, its chat's turn ended where its run's Session is
        `ANSWERING` no more, but for `ended`: only the close writes that
        state, and the close tells the chat closed (`close`)."""
        if (
            state
            and session.state_code not in ANSWERING
            and session.state_code is not SessionState.ENDED
        ):
            _turn_ended(self._container, db, session)

    def send_failed(self, db: Session, session: AgentSession) -> None:
        """Its chat's turn ended: the send's Turn ended with its error."""
        _turn_ended(self._container, db, session)

    def timed_close(self) -> ColumnElement[bool]:
        """Its run open (DB 675; F180.2)."""
        return _open()

    def closed(self, db: Session, session: AgentSession) -> ClosedWith | None:
        """The cause its close's record names, once its run has closed
        (`recorded_close`; DB decision 93.9); with none yet, the store's
        update for a run it closed at its `stopped_at`, a Turn then still in
        flight (`store_stopped`). None too for a run closed at its failed
        start or by a Stop before it came up, which writes no close's record
        and leaves no Turn in flight for one to follow."""
        run = db.get_one(StandaloneChatRun, session.id, populate_existing=True)
        if run.closed_at is None:
            return None
        cause = recorded_close(db, session.id)
        if cause is not None:
            return RunCloseCause(cause) if cause in RunCloseCause else CloseCause(cause)
        if db.scalar(select(exists().where(StoreUpdate.stopped_at == run.closed_at))):
            return RunCloseCause.STORE_UPDATE
        return None

    def close(
        self, db: Session, session: AgentSession, cause: CloseCause, at: datetime
    ) -> None:
        """Its run closed at `at` (`close_run`): the chat keeps everything it
        holds, its conversation among it (F180.2)."""
        close_run(self._container, db, session.id, at)

    def store_stopped(
        self, db: Session, in_store: ColumnElement[bool], at: datetime
    ) -> None:
        """Every open run in the store, `in_store`, not `held`, closed at `at`,
        running or idle, each under its Session's lock (DB 280, 675; F181.6,
        F183.10): its close's record naming the store's update, written now
        where no Turn of it is in flight, at that Turn's end otherwise
        (`ChatCloseService.record_close`). A held one's start goes on at the
        lift, and the next message after the lift to a closed one's chat
        resumes it in a run of its own."""
        runs = db.scalars(
            select(AgentSession.id)
            .join(StandaloneChatRun, StandaloneChatRun.id == AgentSession.id)
            .where(
                StandaloneChatRun.closed_at.is_(None),
                in_store,
                AgentSession.state_code != SessionState.HELD,
            )
            .order_by(AgentSession.created_at, AgentSession.id)
        ).all()
        closes = self._container.chat_close_service()
        for run_id in runs:
            session = db.get_one(
                AgentSession, run_id, with_for_update=True, populate_existing=True
            )
            run = db.get_one(StandaloneChatRun, run_id, populate_existing=True)
            if run.closed_at is not None or session.state_code is SessionState.HELD:
                continue
            closes.record_close(db, session, RunCloseCause.STORE_UPDATE)
            close_run(self._container, db, run_id, at)

    def stop_reaches(self) -> ColumnElement[bool]:
        """Its run open (DB 675; F183.9)."""
        return _open()

    def environment_stopped(
        self,
        db: Session,
        session: AgentSession,
        cause: StopCause,
        at: datetime,
        turn: Turn | None,
    ) -> None:
        """Its run, where it is open, closed at `at`, its close's record
        naming its environment stopped (DB 675; F183.9); the chat keeps its
        binding, a gone environment's among them (DB 670). The Turn in flight
        its environment's deletion ended, `turn`, fails, "It was deleted"
        (F183.4)."""
        run = db.get_one(StandaloneChatRun, session.id, populate_existing=True)
        if run.closed_at is not None:
            return
        if turn is not None and cause in DELETED_CAUSES:
            turn.error = DELETED
        self._container.chat_close_service().record_close(
            db, session, RunCloseCause.ENVIRONMENT_STOPPED
        )
        close_run(self._container, db, session.id, at)

    def follow_store(self, db: Session, replaced: str, created: str) -> None:
        """Every chat bound to the store `replaced` bound to the store
        `created`, in its own folder, its next message resuming its
        conversation there (DB 647; F183.11), and told so."""
        rebound = db.scalars(
            update(StandaloneChat)
            .where(StandaloneChat.environment_id == replaced)
            .values(environment_id=created)
            .returning(StandaloneChat.id)
            .execution_options(synchronize_session=False)
        ).all()
        for chat_id in rebound:
            chat_changed(self._container, chat_id, "bound", run_id=None)

    def ended(self, db: Session, session: AgentSession, end: TurnEnd) -> None:
        """Its run came up (`_came_up`), and its title is read (`_title`)."""
        _came_up(db, session)
        _title(self._container, db, session)

    def stopped_turn_ended(self, db: Session, session: AgentSession) -> None:
        """Its run came up (`_came_up`), and its title is read (`_title`)."""
        _came_up(db, session)
        _title(self._container, db, session)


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
    container: "ServiceContainer",
    chat_id: uuid.UUID,
    change: StandaloneChatChange,
    *,
    run_id: uuid.UUID | None,
) -> None:
    """Tell every person's connections, once the transaction commits, that
    the chat moved by `change`, in its run `run_id`, or in none where it is
    about the chat itself."""
    after_commit(_Told(container, chat_id, change, run_id))


def _turn_ended(
    container: "ServiceContainer", db: Session, session: AgentSession
) -> None:
    """Tell that a turn of the chat of the run `session` ended in it."""
    chat_changed(
        container, run_chat_id(db, session.id), "turn_ended", run_id=session.id
    )


def close_run(
    container: "ServiceContainer", db: Session, run_id: uuid.UUID, at: datetime
) -> None:
    """The run `run_id` closed at `at`, once, under its Session's lock, and
    its chat told so: the chat's next message starts its next run (DB 675)."""
    run = db.get_one(StandaloneChatRun, run_id)
    run.closed_at = at
    db.flush()
    chat_changed(container, run.standalone_chat_id, "closed", run_id=run_id)


def _open() -> ColumnElement[bool]:
    """Whether the run of a Session is open."""
    return exists().where(
        StandaloneChatRun.id == AgentSession.id,
        StandaloneChatRun.closed_at.is_(None),
    )


def _bind_back(
    container: "ServiceContainer", db: Session, session: AgentSession
) -> None:
    """The chat of the run `session`, whose start found its folder missing
    from the run's environment, bound again to the environment it ran in
    before, where that is another: the one a pick rebound it from (DB 676;
    F180.5). It ran in the environment of its latest earlier run that came
    up, its controller session created there; a run whose start failed or was
    stopped first ran nowhere, so that a chat whose picks failed one after
    another is bound back to its gone environment each time. With no run of
    it ever come up, the environment of its first run. Told as Chat's event
    `bound`, under the chat's row, which the failure holds."""
    chat = run_chat(db, session.id)
    if chat.kind_code is not StandaloneChatKind.ENVIRONMENT:
        return
    earlier = (
        select(AgentSession.environment_id)
        .join(StandaloneChatRun, StandaloneChatRun.id == AgentSession.id)
        .where(
            StandaloneChatRun.standalone_chat_id == chat.id,
            AgentSession.id != session.id,
        )
        .limit(1)
    )
    ran_in = db.scalar(
        earlier.where(AgentSession.controller_session.is_not(None)).order_by(
            AgentSession.created_at.desc(), AgentSession.id.desc()
        )
    ) or db.scalar(earlier.order_by(AgentSession.created_at, AgentSession.id))
    if ran_in is None or ran_in == chat.environment_id:
        return
    chat.environment_id = ran_in
    chat_changed(container, chat.id, "bound", run_id=None)


def _latest_turn(db: Session, run_id: uuid.UUID) -> Turn:
    """The run's latest Turn."""
    return db.scalars(
        select(Turn).where(Turn.session_id == run_id).order_by(Turn.seq.desc()).limit(1)
    ).one()


def _title(container: "ServiceContainer", db: Session, session: AgentSession) -> None:
    """Have the title KubeCoder reports for its chat's session read once the
    transaction commits, on a loop of its own, so that no read holds a turn's
    end on the controller (`StandaloneChatTitles`)."""
    after_commit(_TitleAsked(container, run_chat_id(db, session.id)))


def _came_up(db: Session, session: AgentSession) -> None:
    """At a turn's end of the run `session`, under its chat's row and its
    own: the conversation its run started is its chat's, where the chat has
    none yet (DB 673)."""
    chat = run_chat(db, session.id)
    if chat.conversation_id is None and session.conversation_id is not None:
        chat.conversation_id = session.conversation_id


@dataclass(frozen=True)
class _TitleAsked:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    chat_id: uuid.UUID

    def __call__(self) -> None:
        self.container.standalone_chat_titles().ask(self.chat_id)


@dataclass(frozen=True)
class _Told:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    chat_id: uuid.UUID
    change: StandaloneChatChange
    run_id: uuid.UUID | None

    def __call__(self) -> None:
        self.container.core_badges().changed()
        payload = StandaloneChatChangedSchema(
            chat_id=self.chat_id, change=self.change, run_id=self.run_id
        )
        tell_every_person(
            self.container,
            payload.model_dump(mode="json"),
            EVENT_NAME,
            "chat",
            channel=CHANNEL,
        )
