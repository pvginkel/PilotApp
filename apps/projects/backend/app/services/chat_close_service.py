"""The close of a session (F130, F5.5, F128.1, F48.2; DB decisions 57, 60,
assertions 244, 245; design 2 §13; design 7 decision 3): a project chat's at
Create project, the definition chat, `created`, at Finish, `finished`, at
Reopen, `reopened`, and at Archive, `archived`, in the transition's
transaction; and every use's the timer closes, `timeout`, its last turn ended
`chat_close_timeout` ago with no turn in flight, on the scheduler's tick.
Which of its Sessions the timer closes, how one closed and what its close
writes are its use's (`SessionUse.timed_close`, `closed` and `close`). A
closed chat is never sent to again: the next message starts a chat of its
own (`ChatService`).

The close's `server` record, `{"type": "closed", "cause": <cause>}`, is the
session's last (F130.1). The close writes it when no Turn of the Session is
in flight; else the end of that Turn writes it (`turn_ended`) — a turn the
transition stopped, whose relay records the interrupt's end after the
transition commits. A close a use makes of its own, a run of Chat's at the
store's update, writes its record so too (`record_close`), its cause one Close
Cause has no value for (`RunCloseCause`).

The tick ends the session's controller session, under its Session's lock,
before it closes it, its Session then `ended`, its `ended_at` the close's
instant; a controller that does not answer leaves the session open for the
next tick. A close made on demand as the timer would make it, for the dev
stage's checks, takes the same path (`close_timeout`). A name that holds another
conversation than the session's is another session's, which the tick never
ends (`ControllerSessions.get_session_holding`). Create project, Finish, Reopen
and Archive call no controller: a chat they close keeps its controller
session, idle or interrupted, and nothing sends to it again.

A Conversation closes as a project chat does (F150.12; DB 334): every open
one of the project at Finish, Reopen and Archive, each on the timer, and by
its caller's end, `ended` (`end`), which calls no controller either. Its
close's record and its turn's end are a chat's.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from app.models import Chat, Conversation, Project, Turn
from app.models import Session as AgentSession
from app.models.reference import CloseCause, RecordKind, SessionState
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_sessions import ControllerSessions
from app.services.session_record_service import SessionRecordService, read_records
from app.services.session_stream_service import SessionStreamService
from app.services.session_use import ClosedWith, SessionUses
from app.services.supervisor import Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

CLOSE_TIMER = "chat-close"

CLOSED = "closed"
"""The `type` of the `server` record of a chat's close, its last record."""

_RECORD_PAGE = 32
"""The `server` records one read of a Session's takes, newest first."""

_NOTHING_TO_END = (ControllerProblemType.NOT_FOUND, ControllerProblemType.CONFLICT)
"""The controller's refusals of a session's end, or of its read before it, that
leave no session to end: the session gone or another conversation's, its
environment gone, or not running, which no headless session outlives."""


class ChatCloseService:
    """Closes the project chats, at Create project, Finish, Reopen and
    Archive; the conversations, at Finish, Reopen and Archive, and at their
    caller's end; and every use's Sessions the timer closes."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        session_streams: SessionStreamService,
        close_after_seconds: float,
    ) -> None:
        """Register the close timer, its reconcile its tick.

        Args:
            container: Gives the tick its client and the bus
            supervisor: Runs the timer on its tick
            session_streams: Woken by the close's record
            close_after_seconds: How long after its last turn ended an open
                session the timer closes, with no turn in flight, is closed
        """
        self._container = container
        self._streams = session_streams
        self._close_after = timedelta(seconds=close_after_seconds)
        supervisor.register_timer(
            CLOSE_TIMER, self.run_close_timer, needs_controller=True
        )

    def open_chat(self, db: Session, project: Project) -> Chat | None:
        """The project's open chat, none while none is open, its Session
        locked until the caller's transaction ends, after the project's row,
        which the caller holds, and before any Item: a message's send holds
        that lock from before its Turn to its commit (`ChatService`)."""
        chat = db.scalars(
            select(Chat)
            .where(Chat.project_id == project.id, Chat.closed_at.is_(None))
            .execution_options(populate_existing=True)
        ).one_or_none()
        if chat is not None:
            self._records(db).lock_session(chat.id)
        return chat

    def close_open(
        self, db: Session, project: Project, cause: CloseCause, at: datetime
    ) -> None:
        """The project's open chat closed with `cause` at `at`, Create
        project's, Finish's, Reopen's or Archive's (F48.2, F5.5, F128.1), in
        the caller's transaction, which holds the project's row and has
        stopped the project's sessions, the chat's among them, or at Create
        found no Turn of it in flight (`open_chat`'s lock)."""
        chat = self.open_chat(db, project)
        if chat is None:
            return
        session = db.get_one(AgentSession, chat.id)
        self._close(db, session, cause, at)

    def close_conversations(
        self, db: Session, project: Project, cause: CloseCause, at: datetime
    ) -> None:
        """Every open Conversation of the project closed with `cause` at
        `at`, Finish's, Reopen's or Archive's (DB 334), in the caller's
        transaction, which holds the project's row, so that none opens
        meanwhile, and has stopped the project's sessions, theirs among them
        (`SessionStartService.stop_project`). Each is closed under its
        Session's lock, taken in the order that stop took them."""
        records = self._records(db)
        for conversation_id in db.scalars(
            select(Conversation.id)
            .where(
                Conversation.project_id == project.id,
                Conversation.closed_at.is_(None),
            )
            .order_by(Conversation.id)
        ).all():
            session = records.lock_session(conversation_id)
            conversation = db.get_one(
                Conversation, conversation_id, populate_existing=True
            )
            if conversation.closed_at is None:
                self._close(db, session, cause, at)

    def end(self, db: Session, conversation: Conversation, at: datetime) -> None:
        """The open Conversation closed by its caller at `at`, `ended` (DB
        334), in the caller's transaction, which holds its Session's lock
        and has stopped a Turn of it in flight. No controller is called: its
        controller session stays, idle or interrupted, and nothing sends to
        it again."""
        session = db.get_one(AgentSession, conversation.id)
        self._close(db, session, CloseCause.ENDED, at)

    def record_close(
        self, db: Session, session: AgentSession, cause: ClosedWith
    ) -> None:
        """The close's record of the Session, closing with `cause` under its
        lock, written now unless a Turn of it is in flight, whose end writes
        it (`turn_ended`): a close its use makes, whose cause its `closed`
        then reads."""
        if not _in_flight(db, session.id):
            self._records(db).append(
                session.id, RecordKind.SERVER, payload=_closed(cause)
            )

    def turn_ended(self, db: Session, session: AgentSession) -> None:
        """A Turn of the Session ended, under its lock: one closed while the
        Turn was in flight has the close's record written now that none is,
        so the close stands last; once."""
        cause = self._uses().of(session).closed(db, session)
        if (
            cause is None
            or _in_flight(db, session.id)
            or recorded_close(db, session.id) is not None
        ):
            return
        self._records(db).append(session.id, RecordKind.SERVER, payload=_closed(cause))

    def run_close_timer(self, db: Session) -> None:
        """The close timer's tick, and its reconcile (F130; design 2 §13):
        every Session its use has the timer close (`SessionUse.timed_close`)
        whose last Turn ended `chat_close_timeout` ago or more, with no Turn
        in flight, closed `timeout`, its controller session ended. Each one's
        close is a transaction of its own, under its Session's lock: one
        another transaction holds, a message's send among them, is
        skipped."""
        timed = [
            and_(AgentSession.kind_code == use.kind, closes)
            for use in self._uses()
            if (closes := use.timed_close()) is not None
        ]
        cutoff = datetime.now(UTC) - self._close_after
        due = db.scalars(
            select(AgentSession.id)
            .where(or_(*timed), AgentSession.turn_ended_at <= cutoff)
            .order_by(AgentSession.turn_ended_at, AgentSession.id)
        ).all()
        for session_id in due:
            self._close_if_due(db, session_id, cutoff)
            db.commit()

    def _close_if_due(
        self, db: Session, session_id: uuid.UUID, cutoff: datetime
    ) -> None:
        session = db.scalars(
            select(AgentSession)
            .where(AgentSession.id == session_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if session is None:
            return
        use = self._uses().of(session)
        if (
            use.closed(db, session) is not None
            or session.turn_ended_at is None
            or session.turn_ended_at > cutoff
            or _in_flight(db, session_id)
        ):
            return
        self.close_timeout(db, session)

    def close_timeout(self, db: Session, session: AgentSession) -> None:
        """The Session closed `timeout` now, as the timer closes one, under
        its lock, which the caller holds, with no Turn of it in flight: its
        controller session ended, its Session then `ended`, and its use's
        close written (`SessionUse.close`).

        Raises:
            ControllerUnreachable: The controller did not answer the end
            ExternalServiceException: The controller failed otherwise
        """
        if session.controller_session is not None:
            # A controller session is created in its Session's Environment.
            assert session.environment_id is not None
            self._end(
                session.environment_id,
                session.controller_session,
                session.conversation_id,
            )
        at = datetime.now(UTC)
        if session.controller_session is not None:
            session.state_code = SessionState.ENDED
            session.ended_at = at
            session.current_line = None
            self._uses().of(session).moved(db, session, state=True)
        self._close(db, session, CloseCause.TIMEOUT, at)

    def _end(self, env_id: str, name: str, conversation_id: str | None) -> None:
        """End the controller session; one its environment no longer runs
        is ended already, and a name that holds another conversation than
        `conversation_id` is another session's, left as it is.

        Raises:
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        client = self._client()
        try:
            client.get_session_holding(env_id, name, conversation_id)
            client.end_session(env_id, name)
        except ControllerProblem as problem:
            if problem.problem_type not in _NOTHING_TO_END:
                raise
            logger.info("Session %s has no session to end: %s", name, problem)

    def _close(
        self, db: Session, session: AgentSession, cause: CloseCause, at: datetime
    ) -> None:
        """Under the Session's lock: the close's record (`record_close`), then
        its use's close with `cause` at `at`, written and told to the
        browsers (`SessionUse.close`)."""
        self.record_close(db, session, cause)
        self._uses().of(session).close(db, session, cause, at)
        logger.info("Session %s closed: %s", session.id, cause)

    def _records(self, db: Session) -> SessionRecordService:
        return SessionRecordService(db, self._streams, self._uses())

    def _uses(self) -> SessionUses:
        uses: SessionUses = self._container.session_uses()
        return uses

    def _client(self) -> ControllerSessions:
        client: ControllerSessions = self._container.controller_sessions()
        return client


def _closed(cause: ClosedWith) -> dict[str, str]:
    return {"type": CLOSED, "cause": cause}


def _in_flight(db: Session, session_id: uuid.UUID) -> bool:
    """Whether a Turn of the Session has not ended."""
    return bool(
        db.scalar(
            select(
                exists().where(Turn.session_id == session_id, Turn.ended_at.is_(None))
            )
        )
    )


def recorded_close(db: Session, session_id: uuid.UUID) -> str | None:
    """The cause the Session's close's record names, its `server` records
    read newest first a page at a time; None where it has none."""
    before = None
    while True:
        page = read_records(
            db,
            session_id,
            before=before,
            kind=RecordKind.SERVER,
            limit=_RECORD_PAGE,
            newest_first=True,
        )
        for stored in page:
            if stored.record.payload.get("type") == CLOSED:
                cause: str = stored.record.payload["cause"]
                return cause
        if len(page) < _RECORD_PAGE:
            return None
        before = page[-1].record.seq
