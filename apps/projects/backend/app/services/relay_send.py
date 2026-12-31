"""The relay's first layer: a turn sent to a Session's controller session, the
controller session made again when it is gone, and the interrupt of the turn
of a Session stopped under it (`RelayService`)."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.agents.environment_service import EnvironmentService
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Session as AgentSession
from app.models import Turn
from app.models.reference import RecordKind, SessionState, TurnCause
from app.services.chat_close_service import ChatCloseService
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_session_shapes import SessionSnapshot
from app.services.controller_sessions import ControllerSessions
from app.services.current_line import at_send
from app.services.pilot_server import PilotServer, hold_send
from app.services.session_record_service import SessionRecordService, read_records
from app.services.session_scope import scoped_create
from app.services.session_stream_service import SessionStreamService
from app.services.session_use import SessionUses
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle, Supervisor
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

RELAY_JOB = "relay"

INTERRUPT_JOB = "interrupt"

SEND_FAILED = "send-failed"
"""The `type` of the `server` record a send that failed before its `202` writes."""

SESSION_GONE = "session-gone"
"""The `type` of the `server` record a resume writes: the controller session was
gone."""

STARTING = "starting"
"""The `type` of the `server` record that names a phase of a Session's start;
one is written before each create of its controller session."""

STORE_REPLACED = "its store was replaced, and it moved to the new store"
"""The reason of the `session-gone` record of a Session the store's create
moved, which has no controller session there (DB 647)."""

_NEW_CONTROLLER_SESSION = (SESSION_GONE, STARTING)
"""The `type`s of the `server` records a new controller session's lines follow:
a resume's, and a start's phase. A Session's stream after one is read from its
start and its turns counted from 0, whatever name the create got (§9.6)."""

_TURN_IN_FLIGHT = ("busy", "interrupting")


@dataclass(frozen=True)
class Words:
    """A person's message: whose it is, their words verbatim with their quote
    tags (DB Turn `words`), and the Item or the Block its quote tag names."""

    author_user_id: uuid.UUID
    text: str
    quote_item_id: uuid.UUID | None = None
    quote_block_id: int | None = None


@dataclass(frozen=True)
class _RelayStart:
    # `after_commit()` runs a callback equal to one it holds once.
    relays: "SendLayer"
    session_id: uuid.UUID

    def __call__(self) -> None:
        self.relays._start_relay(self.session_id)


@dataclass(frozen=True)
class _InterruptStart:
    # `after_commit()` runs a callback equal to one it holds once.
    relays: "SendLayer"
    session_id: uuid.UUID

    def __call__(self) -> None:
        self.relays._start_interrupt(self.session_id)


class SendLayer:
    """Holds the state every layer of `RelayService` reads: sends a Session its
    turns, and interrupts the turn of a Session stopped under it."""

    _reconcile: Callable[[Session], None]
    relay: Callable[[uuid.UUID, LoopHandle], None]

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        session_streams: SessionStreamService,
        environment_service: EnvironmentService,
        work_slots: WorkSlots,
        pilot_server: PilotServer,
        chat_closes: ChatCloseService,
    ) -> None:
        """Register the `relay` job, whose loops are one per Session, and whose
        reconcile runs the relay of every Session with a Turn in flight; and the
        `interrupt` job, whose reconcile interrupts the turn of every Session
        stopped under it.

        Args:
            container: Gives each relay transaction its database session, and
                the client
            supervisor: Runs the relays, and restarts one whose stream drops
            session_streams: The hubs the partials go to, and the wakes
            environment_service: Clears and arms the environments' shutdown
                timer around a turn
            work_slots: Opened by a work item's run that ends under its turn
            pilot_server: Hands each re-create Pilot's MCP server, with a token
                minted for it
            chat_closes: Writes a closed chat's close after its last turn's
                end
        """
        self._container = container
        self._supervisor = supervisor
        self._streams = session_streams
        self._environments = environment_service
        self._slots = work_slots
        self._pilot_server = pilot_server
        self._closes = chat_closes
        supervisor.register_job(
            RELAY_JOB, needs_controller=True, reconcile=self._reconcile
        )
        supervisor.register_job(
            INTERRUPT_JOB, needs_controller=True, reconcile=self._reconcile_interrupts
        )

    def send(
        self,
        db: Session,
        session_id: uuid.UUID,
        message: str,
        cause: TurnCause,
        *,
        words: Words | None = None,
    ) -> Turn:
        """Send the Session a new Turn, `message`, sent for `cause`, and relay
        it once the caller's transaction commits (§9.6). A person's message,
        whose cause is `person`, carries their `words`, which `message` ends
        with (DB assertion 251).

        The controller's send goes first, under the rows the Session's use
        takes before its Session's, a project's row shared, held to the
        commit, which a caller holding the Session's lock took before it
        (`SessionRecordService.lock_ahead`): a tool call the turn makes once
        the controller answers waits on it (`turn_running`). On
        its `202`, under the Session's lock: the Turn, its `send` record when
        a person wrote it, the Session `running` with its current line set,
        and the environment's shutdown timer cleared. A send that
        fails before the `202` writes the Turn ended with its `error`, and a
        `server` record saying so (F125).

        A controller session that is gone (`404`) is re-created first (§9.6),
        and the Turn written in flight as on a `202`: the Session's relay sends
        it to the new session once the caller's transaction commits, which
        commits that session's token's hash with it, so its first tool call is
        admitted. A send refused because
        the controller has a turn in flight writes nothing; while the record
        has a Turn in flight, it starts the Session's relay when this process
        runs none (refinement D2).

        Returns:
            The Turn; one whose send failed has its `error`

        Raises:
            RecordNotFoundException: No Session has the id
            InvalidOperationException: The Session has no controller session,
                or the controller has a turn in flight (`409 session-busy`)
        """
        records = self._records(db)
        session = records.require_session(session_id)
        records.lock_ahead(session_id)
        try:
            self._deliver_resuming(db, session, message)
        except ExternalServiceException as error:
            return self.unsent(db, session_id, message, cause, error, words=words)
        turn = self._new_turn(db, session_id, message, cause, words)
        self._accepted(db, turn)
        return turn

    def unsent(
        self,
        db: Session,
        session_id: uuid.UUID,
        message: str,
        cause: TurnCause,
        error: ExternalServiceException,
        *,
        words: Words | None = None,
    ) -> Turn:
        """The Turn of a message that `error` kept from the controller, as `send`
        writes one that fails before its `202`: ended with it, a `server` record
        saying so (F125). The caller holds the rows the Session's use takes before
        its Session's.

        Returns:
            The Turn, with its `error`
        """
        turn = self._new_turn(db, session_id, message, cause, words)
        self._failed(db, turn, error)
        return turn

    def send_turn(self, db: Session, turn_id: int) -> Turn:
        """Send a `starting` Session's Turn written before its send, as the
        session start writes its brief and a Resume its own (§9.6), and relay it
        once the caller's transaction commits. As `send`, with the Turn's
        `started_at` moved to the send, the Session's send lock held from
        before the controller's call to the commit (`hold_send`), and the
        rows its use takes before its Session's, a project's row shared,
        taken once the call returns: a tool call the turn makes once the
        controller answers waits for the commit (`turn_running`).

        A Turn the controller has already, sent before a cut or by another
        process (§8.2, §8.1), is not sent again; one whose send another
        process's commit made `running` first is left as it is. One a Stop
        ended while its send went out is in flight again, as the controller has
        it: its relay records it to the end the interrupt gives it.

        Returns:
            The Turn; one whose send failed has its `error`

        Raises:
            RecordNotFoundException: No Turn or Session has the id
            InvalidOperationException: The Session has no controller session
            ControllerUnreachable: The controller did not answer; nothing is
                written, and the Turn is still unsent as far as the record
                knows
        """
        turn = db.get(Turn, turn_id)
        if turn is None:
            raise RecordNotFoundException("Turn", str(turn_id))
        records = self._records(db)
        session = records.require_session(turn.session_id)
        hold_send(db, session.id)
        name = _controller_session(session)
        recorded = _recorded_turn(db, session.id, name)
        failure: ExternalServiceException | None = None
        try:
            self._deliver_once(
                _environment_id(session),
                name,
                session.conversation_id,
                recorded,
                turn.message,
            )
        except ControllerUnreachable:
            raise
        except ExternalServiceException as error:
            failure = error
        records.lock_ahead(session.id)
        session = records.lock_session(session.id)
        if not _in_flight(db, turn.id):
            if (
                failure is None
                and session.state_code == SessionState.STOPPED
                and not _has_result(db, session.id, turn.id)
            ):
                self._stopped_under_send(db, session, turn)
            return turn
        if session.state_code == SessionState.RUNNING:
            return turn
        if failure is None:
            self._accepted(db, turn)
        else:
            self._failed(db, turn, failure)
        return turn

    def request_interrupt(self, session_id: uuid.UUID) -> None:
        """Interrupt the turn of the Session, stopped under it, once the
        caller's transaction commits, on a loop of its own (F67.1)."""
        after_commit(_InterruptStart(self, session_id))

    def interrupt(self, session_id: uuid.UUID, handle: LoopHandle) -> None:
        """The interrupt loop's run: the controller's interrupt of the turn in
        flight of the Session, while it is `stopped` with one. A controller
        that does not answer leaves the turn to run out, the pause's
        cooperative semantics (F141.3); a controller session or an environment
        that is gone has no turn to interrupt, nor has a name that holds
        another conversation.

        Raises:
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            session = db.get_one(AgentSession, session_id)
            if (
                session.state_code != SessionState.STOPPED
                or session.controller_session is None
                or _turn_in_flight(db, session_id) is None
            ):
                return
            env_id, name = _environment_id(session), session.controller_session
            conversation = session.conversation_id
        client = self._client()
        try:
            client.get_session_holding(env_id, name, conversation)
            client.interrupt(env_id, name)
        except ControllerUnreachable as error:
            logger.warning(
                "Session %s stopped; its turn runs out, the controller unreachable: %s",
                session_id,
                error,
            )
            return
        except ControllerProblem as problem:
            if problem.problem_type not in (
                ControllerProblemType.NOT_FOUND,
                ControllerProblemType.CONFLICT,
            ):
                raise
            logger.info(
                "Session %s stopped with no turn to interrupt: %s", session_id, problem
            )
            return
        logger.info("Session %s stopped: its turn interrupted", session_id)

    def _reconcile_interrupts(self, db: Session) -> None:
        """At STARTUP: interrupt the turn of every Session stopped under it,
        whose interrupt a restart may have cut."""
        for session_id in _with_turn_in_flight(db, (SessionState.STOPPED,)):
            self._start_interrupt(session_id)

    def _start_interrupt(self, session_id: uuid.UUID) -> None:
        self._supervisor.start_loop(
            INTERRUPT_JOB,
            partial(self.interrupt, session_id),
            key=str(session_id),
            again=True,
        )

    def _start_relay(self, session_id: uuid.UUID) -> None:
        # A relay past its turn's last action still counts as live: `again`
        # has it run once more, which relays this turn.
        self._supervisor.start_loop(
            RELAY_JOB, partial(self.relay, session_id), key=str(session_id), again=True
        )

    def _deliver(self, session: AgentSession, message: str) -> None:
        env_id, name = _environment_id(session), _controller_session(session)
        client = self._client()
        client.get_session_holding(env_id, name, session.conversation_id)
        client.send_message(env_id, name, message)

    def _deliver_resuming(
        self, db: Session, session: AgentSession, message: str
    ) -> None:
        """Send `message`; a controller session that is gone, its name holding
        another conversation among it, is re-created under the Session's lock,
        and the message left to the relay, unless another process re-created
        it first, whose session it goes to (§9.6). So is one a Session with a
        conversation has none of: the store's create moved it to the new
        store, clearing it (DB 647).
        A session busy with a turn has the send refused, and the Session's
        relay started if this process runs none."""
        if session.controller_session is None and session.conversation_id is not None:
            session = self._records(db).lock_session(session.id)
            if session.controller_session is None:
                self._recreate(db, session, STORE_REPLACED)
                return
        try:
            self._deliver(session, message)
        except ControllerProblem as problem:
            match problem.problem_type:
                case ControllerProblemType.SESSION_BUSY:
                    if _turn_in_flight(db, session.id) is not None:
                        self._supervisor.start_loop(
                            RELAY_JOB,
                            partial(self.relay, session.id),
                            key=str(session.id),
                        )
                    raise InvalidOperationException(
                        f"send a turn to session {session.id}", "a turn is in flight"
                    ) from problem
                case ControllerProblemType.NOT_FOUND:
                    gone = (session.controller_session, session.token_hash)
                    session = self._records(db).lock_session(session.id)
                    if (session.controller_session, session.token_hash) == gone:
                        self._recreate(db, session, str(problem))
                    else:
                        self._deliver(session, message)
                case _:
                    raise

    def _deliver_once(
        self,
        env_id: str,
        name: str,
        conversation_id: str | None,
        recorded_turn: int,
        message: str,
    ) -> None:
        """Send a Turn written before its send, unless the controller has it
        already (§8.2): its session busy, or past the turn the record last
        ended in it. A send refused as busy while the controller has the turn
        is one another process made first. On return the controller has the
        turn. A name holding another conversation is a session gone
        (`get_session_holding`)."""
        client = self._client()
        if _has_turn(
            client.get_session_holding(env_id, name, conversation_id), recorded_turn
        ):
            return
        try:
            client.send_message(env_id, name, message)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.SESSION_BUSY:
                raise
            if not _has_turn(
                client.get_session_holding(env_id, name, conversation_id),
                recorded_turn,
            ):
                raise

    def _recreate(self, db: Session, session: AgentSession, reason: str) -> None:
        """Under the Session's lock: a `server` record outside any Turn saying
        the controller session is gone, for `reason`, every Turn in flight
        ended with no `result`, the session re-created as every create of it
        is (`scoped_create`), resuming the Session's conversation in its
        environment, Pilot's MCP server handed to it with a token minted for
        it, and `controller_session` and `token_hash` overwritten (§9.6;
        decision 9). A `running` Session is left `idle`, for
        its caller's next Turn.

        Raises:
            ExternalServiceException: The create failed, and nothing is written
        """
        gone = session.controller_session
        injected = self._pilot_server.inject(
            scoped_create(db, session, self._uses().of(session))
        )
        created = self._client().create_headless_session(
            _environment_id(session), injected.request
        )
        self._records(db).append(
            session.id,
            RecordKind.SERVER,
            payload={"type": SESSION_GONE, "reason": reason},
        )
        now = datetime.now(UTC)
        for turn in db.scalars(
            select(Turn).where(Turn.session_id == session.id, Turn.ended_at.is_(None))
        ):
            turn.ended_at = now
        session.controller_session = created.name
        session.token_hash = injected.token_hash
        if session.state_code == SessionState.RUNNING:
            session.state_code = SessionState.IDLE
            session.current_line = None
            latest = db.scalars(
                select(Turn)
                .where(Turn.session_id == session.id)
                .order_by(Turn.seq.desc())
            ).first()
            if latest is not None:
                _refresh_turns(db, session, latest)
            self._moved(db, session, state=True)
        else:
            self._uses().of(session).run_moved(db, session)
        db.flush()
        logger.info(
            "Session %s lost controller session %s; resumed as %s in environment %s",
            session.id,
            gone,
            created.name,
            session.environment_id,
        )

    def _new_turn(
        self,
        db: Session,
        session_id: uuid.UUID,
        message: str,
        cause: TurnCause,
        words: Words | None,
    ) -> Turn:
        records = self._records(db)
        records.lock_session(session_id)
        last = db.scalar(
            select(func.max(Turn.seq)).where(Turn.session_id == session_id)
        )
        turn = Turn(
            session_id=session_id,
            seq=(last or 0) + 1,
            message=message,
            started_at=datetime.now(UTC),
            cause_code=cause,
        )
        if words is not None:
            turn.author_user_id = words.author_user_id
            turn.words = words.text
            turn.quote_item_id = words.quote_item_id
            turn.quote_block_id = words.quote_block_id
        db.add(turn)
        db.flush()
        if words is not None:
            records.append(session_id, RecordKind.SEND, turn_id=turn.id)
        return turn

    def _accepted(self, db: Session, turn: Turn) -> None:
        session = self._records(db).lock_session(turn.session_id)
        turn.started_at = datetime.now(UTC)
        moved_state = session.state_code != SessionState.RUNNING
        session.state_code = SessionState.RUNNING
        session.current_line = at_send(session.current_line, turn.started_at)
        _refresh_turns(db, session, turn)
        self._moved(db, session, state=moved_state)
        self._environments.clear_shutdown_timer(db, _environment_id(session))
        after_commit(_RelayStart(self, session.id))

    def _failed(self, db: Session, turn: Turn, error: ExternalServiceException) -> None:
        records = self._records(db)
        session = records.lock_session(turn.session_id)
        turn.ended_at = datetime.now(UTC)
        turn.error = str(error)
        records.append(
            session.id,
            RecordKind.SERVER,
            payload={"type": SEND_FAILED, "reason": str(error)},
            turn_id=turn.id,
            turn=turn.seq,
        )
        _refresh_turns(db, session, turn)
        self._uses().of(session).send_failed(db, session)

    def _stopped_under_send(
        self, db: Session, session: AgentSession, turn: Turn
    ) -> None:
        """Under the Session's lock: the Turn a Stop ended while its send went
        out in flight again, since the controller has it, its relay started
        and the turn interrupted once the transaction commits."""
        turn.ended_at = None
        _refresh_turns(db, session, turn)
        after_commit(_RelayStart(self, session.id))
        self.request_interrupt(session.id)
        logger.info(
            "Session %s was stopped while its turn's send went out: interrupting it",
            session.id,
        )

    def _moved(
        self, db: Session, session: AgentSession, *, state: bool = False
    ) -> None:
        """Tell the browsers what the Session's use tells them of a move of
        it, and with `state` of its run's row too."""
        use = self._uses().of(session)
        use.moved(db, session, state=state)
        if state:
            use.run_moved(db, session)

    def _records(self, db: Session) -> SessionRecordService:
        return SessionRecordService(db, self._streams, self._uses())

    def _client(self) -> ControllerSessions:
        client: ControllerSessions = self._container.controller_sessions()
        return client

    def _uses(self) -> SessionUses:
        uses: SessionUses = self._container.session_uses()
        return uses


def _with_turn_in_flight(
    db: Session, states: tuple[SessionState, ...]
) -> list[uuid.UUID]:
    """The Sessions in one of `states` with a Turn in flight, by id."""
    in_flight = exists().where(
        Turn.session_id == AgentSession.id, Turn.ended_at.is_(None)
    )
    return list(
        db.scalars(
            select(AgentSession.id)
            .where(AgentSession.state_code.in_(states), in_flight)
            .order_by(AgentSession.id)
        )
    )


def _environment_id(session: AgentSession) -> str:
    # The relay serves a Session its start placed in an Environment.
    assert session.environment_id is not None
    return session.environment_id


def _controller_session(session: AgentSession) -> str:
    if session.controller_session is None:
        raise InvalidOperationException(
            f"send a turn to session {session.id}", "it has no controller session"
        )
    return session.controller_session


def _recorded_turn(db: Session, session_id: uuid.UUID, controller_session: str) -> int:
    """The controller's number of the turn the Session's last `result` record
    ended, when that record is of `controller_session` and no controller
    session was created anew after it; else 0 (§8.2)."""
    last = next(
        iter(
            read_records(
                db, session_id, kind=RecordKind.RESULT, limit=1, newest_first=True
            )
        ),
        None,
    )
    if (
        last is None
        or last.record.controller_session != controller_session
        or any(
            read_records(
                db,
                session_id,
                after=last.record.seq,
                kind=RecordKind.SERVER,
                payload_type=marker,
                limit=1,
            )
            for marker in _NEW_CONTROLLER_SESSION
        )
    ):
        return 0
    turn = last.record.payload.get("turn")
    return turn if isinstance(turn, int) else 0


def _has_turn(snapshot: SessionSnapshot, recorded_turn: int) -> bool:
    """Whether the controller has had the turn in flight: its session is busy
    with it, or has ended a turn the record has not."""
    return snapshot.status in _TURN_IN_FLIGHT or (snapshot.turn or 0) > recorded_turn


def _turn_in_flight(db: Session, session_id: uuid.UUID) -> Turn | None:
    """The Session's latest Turn with no `ended_at`; a failed send's Turn,
    ended at once, may come after it."""
    return db.scalars(
        select(Turn)
        .where(Turn.session_id == session_id, Turn.ended_at.is_(None))
        .order_by(Turn.seq.desc())
    ).first()


def _in_flight(db: Session, turn_id: int) -> bool:
    """Whether the Turn has not ended, read afresh: under the Session's lock,
    which every end of a Turn takes."""
    turn = db.get_one(Turn, turn_id, populate_existing=True)
    return turn.ended_at is None


def _has_result(db: Session, session_id: uuid.UUID, turn_id: int) -> bool:
    """Whether a relay recorded the end of the Turn, the Session's latest:
    the Session's last `result` record is the Turn's."""
    last = next(
        iter(
            read_records(
                db, session_id, kind=RecordKind.RESULT, limit=1, newest_first=True
            )
        ),
        None,
    )
    return last is not None and last.record.turn_id == turn_id


def _refresh_turns(db: Session, session: AgentSession, turn: Turn) -> None:
    """The Session's caches of its Turns: their count, and the times of the
    latest, `turn` (DB assertion 168)."""
    session.turns = (
        db.scalar(
            select(func.count()).select_from(Turn).where(Turn.session_id == session.id)
        )
        or 0
    )
    session.turn_started_at = turn.started_at
    session.turn_ended_at = turn.ended_at
