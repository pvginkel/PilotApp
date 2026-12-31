"""The session start's first layer: the `start` job, its probe and the nudges'
timer registered, a Session written `held` or its start loop begun, the held
ones moved on when the gate opens, and a start that goes back to `held` or
fails (`SessionStartService`)."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.agents.environment_pool import EnvironmentPool, awaits_reset, is_pooled
from app.agents.environment_service import ClaimedStart, EnvironmentService
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Environment, Hold, Turn
from app.models import Session as AgentSession
from app.models.reference import RecordKind, SessionState
from app.schemas.timeline_work import HeldReason
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerProblem, ControllerUnreachable
from app.services.controller_sessions import ControllerSessions
from app.services.current_line import while_starting
from app.services.environment_copies import EnvironmentCopies
from app.services.environment_store import EnvironmentStore
from app.services.handing import hand_over
from app.services.holds import KEEPS_NOTHING_UP, KINDS, turn_hold, turn_rest
from app.services.lease_sender import LeaseSender
from app.services.pilot_server import PilotServer
from app.services.relay_send import STARTING
from app.services.relay_service import RelayService
from app.services.session_record_service import SessionRecordService
from app.services.session_stream_service import SessionStreamService
from app.services.session_use import FollowUp, SessionUse, SessionUses
from app.services.start_gate import HALTS, Held, WorkSlots, carried, held_reason, queued
from app.services.store_update_service import unlifted
from app.services.supervisor import LoopHandle, Supervisor
from app.services.usage_halts import UsageHalts
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

START_JOB = "start"

RELEASE_KEY = "held"
"""The key of the start job's loop that moves the held Sessions on."""

START_FAILED_KEY = "start-failed"
"""The key, with the Session's id, of the start job's loop that runs what its
use has follow a failed start (`SessionUse.start_failed`)."""

PROBE_TIMER = "controller-probe"

NUDGE_TIMER = "nudges"

START_FAILED = "start-failed"
"""The `type` of the `server` record a start that failed writes."""

FOLDER_WAIT_SECONDS = 60.0
"""How long a boxed create refused `422` is made again from its first refusal:
`pilot-sync` writes a project's folder a moment after the record changes (TD
§4.2)."""

FOLDER_RETRY_SECONDS = 2.0
"""The wait between two of those creates."""


@dataclass(frozen=True)
class _LoopStart:
    # `after_commit()` runs a callback equal to one it holds once.
    starts: "HeldLayer"
    session_id: uuid.UUID

    def __call__(self) -> None:
        self.starts._start_loop(self.session_id)


@dataclass(frozen=True)
class _HeldWritten:
    # `after_commit()` runs a callback equal to one it holds once.
    starts: "HeldLayer"

    def __call__(self) -> None:
        # The gate may have opened between the write's read of it and this
        # commit, its release missing the Session; the release reads the
        # project's pause itself.
        if not self.starts._outage.holds:
            self.starts.release_held()


@dataclass(frozen=True)
class _StartFailed:
    # `after_commit()` runs a callback equal to one it holds once.
    starts: "HeldLayer"
    session_id: uuid.UUID
    follow_up: FollowUp

    def __call__(self) -> None:
        # On a loop of its own: the commit that runs this may be a request's,
        # whose teardown runs it before it resets the request's session, and
        # `scoped_session` is not for use inside a request.
        self.starts._supervisor.start_loop(
            START_JOB,
            partial(self.starts._follow, self.follow_up, self.session_id),
            key=f"{START_FAILED_KEY}:{self.session_id}",
        )


class HeldLayer:
    """Holds the state every layer of `SessionStartService` reads: writes a
    Session `held` or begins its start loop, moves the held ones on when the
    gate opens, and holds or fails a start."""

    _start_loop: Callable[[uuid.UUID], None]
    send_nudges: Callable[[], None]
    run_nudge_timer: Callable[[Session], None]

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        session_streams: SessionStreamService,
        environment_service: EnvironmentService,
        environment_pool: EnvironmentPool,
        environment_copies: EnvironmentCopies,
        lease_sender: LeaseSender,
        relay_service: RelayService,
        controller_outage: ControllerOutage,
        work_slots: WorkSlots,
        usage_halts: UsageHalts,
        pilot_server: PilotServer,
        controller_configured: bool,
        environment_store: EnvironmentStore,
        folder_wait_seconds: float = FOLDER_WAIT_SECONDS,
        folder_retry_seconds: float = FOLDER_RETRY_SECONDS,
    ) -> None:
        """Register the `start` job, whose loops are one per Session, one
        that moves the held Sessions on, one that stops the running work
        items under a hard stop and one that sends the nudges owed, and whose
        reconcile runs the start of every Session still `starting`, opens the
        gate and sends the nudges; the probe's timer and the nudges'; and the
        release, on every turn of the outage and every move of the slot's
        count.

        Args:
            container: Gives each start transaction its database session, and
                the client
            supervisor: Runs the start loops and the probe
            session_streams: Woken by the records the start writes
            environment_service: Resets, starts or settles the environment for
                the claim's use, and clears and arms its shutdown timer
            environment_pool: Takes or creates a work item's environment,
                renames it, takes it back or claims it again, and stops one no
                Session took
            environment_copies: Makes the copy of the environment a Session
                names, and brings it up to date by each answer
            lease_sender: Has Agents answer a list with a start's lease before
                the start does anything
            relay_service: Sends the brief, and relays its turn
            controller_outage: The gate's outage, which the probe turns off
            work_slots: The gate's slot, whose count a work item's start and
                its end move
            usage_halts: The gate's usage halts, which hold work items alone
            pilot_server: Hands each headless create Pilot's MCP server, with
                a token minted for it
            controller_configured: False refuses every start
            environment_store: The store, where every brain session runs,
                none refusing a brain session's start, and which no work item
                is placed in
            folder_wait_seconds: How long a boxed create refused `422` is made
                again from its first refusal
            folder_retry_seconds: The wait between two of those creates
        """
        self._container = container
        self._supervisor = supervisor
        self._streams = session_streams
        self._environments = environment_service
        self._claimed = ClaimedStart(environment_service)
        self._pool = environment_pool
        self._copies = environment_copies
        self._leases = lease_sender
        self._relays = relay_service
        self._outage = controller_outage
        self._slots = work_slots
        self._halts = usage_halts
        self._pilot_server = pilot_server
        self._controller_configured = controller_configured
        self._stores = environment_store
        self._folder_wait = folder_wait_seconds
        self._folder_retry = folder_retry_seconds
        supervisor.register_job(
            START_JOB, needs_controller=True, reconcile=self._reconcile
        )
        supervisor.register_timer(PROBE_TIMER, self.run_probe, needs_controller=True)
        supervisor.register_timer(
            NUDGE_TIMER, self.run_nudge_timer, needs_controller=False
        )
        controller_outage.subscribe(self.release_held)
        work_slots.subscribe(self.release_held)

    def held(self, db: Session, session: AgentSession) -> Held | None:
        """Why the gate holds the Session now, read as a screen reads it
        (decision 53); None for a Session that is not `held`, or one the gate
        holds no longer."""
        if session.state_code is not SessionState.HELD:
            return None
        return self._held(db, session)

    def release_held(self) -> None:
        """Move on the held Sessions the gate is open for, and tell the line of
        each it still holds, on a loop of their own: called once the gate may
        have moved. A call while that loop runs has it run once more."""
        self._supervisor.start_loop(
            START_JOB, self.release, key=RELEASE_KEY, again=True
        )

    def release(self, handle: LoopHandle) -> None:
        """The release loop's run: each held Session in `created_at` order,
        under what its use locks before it (`SessionUse.lock_release`), moved
        to `starting` under its lock while it is still `held` and the gate is
        open for it (`_held`), its use's brief written if it has no Turn yet
        (`SessionUse.brief`), its loop run once that commits, its Hold ended.
        One the gate still holds has its Hold turned to the reason read
        (`_turn_held`) and its line told again: a halt's turn, the pause's, a
        Store Update's, the outage's, the slot's count or a job's end, which
        asked for the run, may have moved its reason. So has each Session
        whose nudge is owed, of a use a usage halt can hold, the hard stop's
        or a turn's end's under a halt: a halt's turn may have moved the halt
        its line names (decision 66). Then each Session at rest
        that is owed its nudge, or that has a Hold open, has its Hold turned
        to what keeps it from the nudge now (`turn_rest`), under its lock."""
        with scoped_session(self._container) as db:
            held = db.scalars(
                select(AgentSession.id)
                .where(AgentSession.state_code == SessionState.HELD)
                .order_by(AgentSession.created_at, AgentSession.id)
            ).all()
            resting = db.scalars(
                select(AgentSession.id)
                .where(
                    AgentSession.state_code != SessionState.HELD,
                    or_(
                        AgentSession.nudge_owed_at.is_not(None),
                        exists().where(
                            Hold.session_id == AgentSession.id,
                            Hold.ended_at.is_(None),
                        ),
                    ),
                )
                .order_by(AgentSession.created_at, AgentSession.id)
            ).all()
            for owed in db.scalars(
                select(AgentSession).where(AgentSession.nudge_owed_at.is_not(None))
            ):
                if not HALTS.isdisjoint(self._uses().of(owed).gate(db, owed)):
                    self._moved(db, owed)
        for session_id in held:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._release_one(db, session_id)
        for session_id in resting:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._rest_one(db, session_id)

    def run_probe(self, db: Session) -> None:
        """The gate's probe, on the scheduler's tick (§8.2, §13.4): while the
        outage holds, the controller's readiness call, whose answer turns it
        off; one with no answer keeps it on."""
        if not self._outage.holds:
            return
        try:
            self._container.controller_transport().probe()
        except ExternalServiceException as error:
            logger.debug("The probe found the controller unreachable: %s", error)
            return
        self._outage.probe_answered()

    def _reconcile(self, db: Session) -> None:
        """At STARTUP: run the start of every Session still `starting`, open
        the gate for the held ones, the outage off in a fresh process, and
        send the nudges owed (§8.2)."""
        for session_id in db.scalars(
            select(AgentSession.id)
            .where(AgentSession.state_code == SessionState.STARTING)
            .order_by(AgentSession.id)
        ):
            logger.info("Resuming the start of session %s", session_id)
            self._start_loop(session_id)
        self.release_held()
        self.send_nudges()

    def _release_one(self, db: Session, session_id: uuid.UUID) -> None:
        unlocked = db.get_one(AgentSession, session_id)
        use = self._uses().of(unlocked)
        use.lock_release(db, unlocked)
        session = self._records(db).lock_session(session_id)
        if session.state_code != SessionState.HELD:
            return
        held = self._held(db, session)
        now = datetime.now(UTC)
        self._turn_held(db, session, held, now)
        if held is not None:
            self._moved(db, session)
            return
        session.state_code = SessionState.STARTING
        use.brief(db, session, now)
        self._begin(db, session)
        self._moved(db, session, state=True)
        logger.info("Session %s goes on from held", session_id)

    def _rest_one(self, db: Session, session_id: uuid.UUID) -> None:
        """The Session's Hold turned to what keeps it at rest now, under its
        lock, while the gate does not hold it: a held start's Hold is the
        gate's (`_release_one`). One with a Hold open that is owed no nudge
        has it ended: a process that writes no Hold moved it on."""
        session = self._records(db).lock_session(session_id)
        if session.state_code == SessionState.HELD:
            return
        turn_rest(db, session, self._halts, self._uses().of(session), datetime.now(UTC))

    def _begin(self, db: Session, session: AgentSession) -> None:
        """The start of a `starting` Session begun through the gate, its slot
        taken (`WorkSlots.took`), and its loop run once the transaction
        commits. In its Environment, the phase that brings it up, unless the
        Session has its controller session already, and its shutdown timer
        cleared. One with no Environment yet, or with one whose reset is
        still to make, enters its phase at the create, at the rename or as it
        takes the store."""
        use = self._uses().of(session)
        environment = _environment(db, session)
        if environment is not None:
            if session.controller_session is None and not _unreset(
                db, use, session, environment
            ):
                self._phase(db, session.id, _bringing_up(db, use, session, environment))
            self._environments.clear_shutdown_timer(db, environment.id)
        self._slots.took(use.gate(db, session))
        after_commit(_LoopStart(self, session.id))

    def _turn_held(
        self, db: Session, session: AgentSession, held: Held | None, at: datetime
    ) -> None:
        """Under the lock of a Session `held`, or going on from it: its Hold
        turned as the gate has it at `at` (`turn_hold`), and its environment
        with it (F171.1). Once a pause or a usage halt is what holds it, its
        environment waits for it no more (`KEEPS_NOTHING_UP`) and goes under
        the shutdown timer (`_hand_to_timer`). A claim there no longer says
        that its reset was made, so once the Session goes on, or waits for
        another reason, that reset is to make again (`_take_back`)."""
        before = turn_hold(db, session, held, at)
        if held is not None and KINDS[held.reason] in KEEPS_NOTHING_UP:
            if before not in KEEPS_NOTHING_UP:
                self._hand_to_timer(db, session)
        elif before in KEEPS_NOTHING_UP:
            self._take_back(db, session)

    def _take_back(self, db: Session, session: AgentSession) -> None:
        """The environment of the pool that a start on a new conversation,
        its headless session still to create, is to run in taken back, its
        reset to make (`_retake`). Any other start's is left as it is: one a
        conversation goes on in, one a work item was placed in by name (DB
        344), the store."""
        if (
            session.environment_id is not None
            and session.controller_session is None
            and session.conversation_id is None
            and self._uses().of(session).pool(db, session) is not None
        ):
            self._retake(db, session, session.environment_id)
            self._run_moved(db, session)

    def _retake(self, db: Session, session: AgentSession, env_id: str) -> None:
        """The Session's environment taken back, its claim cleared, so that
        its reset is still to make (`EnvironmentPool.retake`); one gone or
        deleting it lets go, and its start takes a free one or creates one."""
        if not self._pool.retake(db, env_id):
            logger.info(
                "Session %s lets environment %s go: it is leaving", session.id, env_id
            )
            session.environment_id = None

    def _hand_to_timer(self, db: Session, session: AgentSession) -> None:
        """The environment the Session stops, fails or is held by a pause or a
        usage halt in, if it has one, under the shutdown timer: armed when
        nothing else runs or starts there, a deadline it has standing
        (`EnvironmentService.arm_unarmed`). One whose reset was still to
        make, its claim cleared for it, is claimed first
        (`EnvironmentPool.reclaim`), so that a start cut before its reset
        leaves no environment of Pilot's running outside the timer
        (refinement D1); a work item placed there by name had no claim
        cleared for it, and claims none (DB 344)."""
        if session.environment_id is None:
            return
        if session.conversation_id is None and not _placed_by_name(
            db, self._uses().of(session), session
        ):
            self._pool.reclaim(db, session.environment_id)
        self._environments.arm_unarmed(db, session.environment_id)

    def _hold(
        self, db: Session, session_id: uuid.UUID, error: ControllerUnreachable
    ) -> None:
        """The Session back to `held` where its rows stand, the outage on,
        while it is still `starting` (DB 230), its Hold opened for the
        gate's reason as it reads now, which a halt, the pause or a Store
        Update comes before the outage in."""
        session = self._records(db).lock_session(session_id)
        if session.state_code != SessionState.STARTING:
            return
        # The queue counts a job behind the others while it is held.
        session.state_code = SessionState.HELD
        held = self._held(db, session)
        # The outage that sent it back may be off by this read, in this
        # process or the one whose gate reads it next: its Hold is the
        # outage's then.
        self._turn_held(
            db,
            session,
            held or Held(HeldReason.CONTROLLER_UNREACHABLE),
            datetime.now(UTC),
        )
        self._moved(db, session, state=True)
        after_commit(_HeldWritten(self))
        logger.warning("Session %s is held: %s", session_id, error)

    def _phase(self, db: Session, session_id: uuid.UUID, text: str) -> None:
        """The `server` record naming the phase the start enters, and the
        current line in its words."""
        records = self._records(db)
        record = records.append(
            session_id, RecordKind.SERVER, payload={"type": STARTING, "text": text}
        )
        session = records.lock_session(session_id)
        session.current_line = while_starting(text, record.at)
        self._moved(db, session)

    def _fail(
        self,
        db: Session,
        session_id: uuid.UUID,
        turn_id: int,
        reason: str,
        *,
        recorded: bool,
        refusal: ControllerProblem | None = None,
        words: str = "",
    ) -> None:
        """The Session `failed` with `reason`, the Turn `turn_id` its start
        sends ended, and a `server` record saying so unless that Turn's failed
        send `recorded` one, in its use's words, of `reason` and the
        controller's words alone, `words`, empty where it gave none
        (`SessionUse.start_reason`). Then its environment is handed to the
        shutdown timer (`_hand_to_timer`), and a work item's slot opens once
        this commits. A Block the failure leaves to a person is handed at it
        (`SessionUse.sides`). Its use writes what the failure owes, told of
        what its record says and of the controller's `refusal` that failed
        it, where one did, and what it has follow the failure runs on a loop
        of its own once this commits (`SessionUse.start_failed`). A
        Session no longer `starting` to send that Turn is left as it is. The
        rows its use takes before its Session's are held first, a project's
        row shared (the lock order, `SessionRecordService.lock_ahead`)."""
        records = self._records(db)
        records.lock_ahead(session_id)
        session = records.lock_session(session_id)
        if not _sends(db, session, turn_id):
            return
        use = self._uses().of(session)
        said = reason
        if not recorded:
            said = use.start_reason(reason, words)
            records.append(
                session_id,
                RecordKind.SERVER,
                payload={"type": START_FAILED, "reason": said},
            )
        session = records.lock_session(session_id)
        handing = use.sides(db, session)
        turn = _latest_turn(db, session_id)
        if turn.ended_at is None:
            turn.ended_at = datetime.now(UTC)
        session.turn_ended_at = turn.ended_at
        session.state_code = SessionState.FAILED
        session.error = reason
        session.current_line = None
        if handing is not None:
            hand_over(db, handing, turn.ended_at)
        self._moved(db, session, state=True)
        self._hand_to_timer(db, session)
        self._slots.left(session, SessionState.STARTING, use.gate(db, session))
        follow_up = use.start_failed(db, session, said, refusal)
        if follow_up is not None:
            after_commit(_StartFailed(self, session_id, follow_up))
        logger.warning("Session %s failed to start: %s", session_id, reason)

    def _follow(
        self, follow_up: FollowUp, session_id: uuid.UUID, handle: LoopHandle
    ) -> None:
        """What a use has follow an act on the Session `session_id`, run in a
        transaction of its own, on a loop of its own once the act has
        committed."""
        with scoped_session(self._container) as db:
            follow_up(db, session_id)

    def _held(self, db: Session, session: AgentSession) -> Held | None:
        """Why the gate holds the start of `session` now, its row written or
        about to be, of the reasons its use's gate takes (`SessionUse.gate`);
        None while it is open. Of those reasons, a usage halt's reads the
        halts (`UsageHalts.halted`); the pause's asks its use
        (`SessionUse.paused`), and whether the pause lets the start through
        (`SessionUse.let_through`);
        the slot's asks its use for the count (`SessionUse.filled`) under the
        slot's lock (`WorkSlots.lock`), held to the transaction's end, so the
        next start's count sees the Session this one moves to `starting`;
        the conversation's reads, under that lock, whether another Session
        carries the conversation it resumes (`carried`); the store's update's
        reads it (`unlifted`), which holds from its row's commit; the
        queue's, whether another job of its project is before it, `held`
        (`queued`)."""
        use = self._uses().of(session)
        gate = use.gate(db, session)
        halted = None
        paused = False
        filled = None
        conversing = False
        updating = False
        waiting = False
        if not HALTS.isdisjoint(gate):
            halted = self._halts.halted(db)
        if HeldReason.PAUSED in gate:
            paused = use.paused(db, session)
        if HeldReason.SLOT in gate:
            self._slots.lock(db)
            filled = use.filled(db, session, self._slots)
        if HeldReason.CONVERSATION in gate:
            conversing = carried(db, session)
        if HeldReason.STORE_UPDATE in gate:
            updating = unlifted(db) is not None
        if HeldReason.QUEUE in gate:
            waiting = session.id in queued(db, [session.id])
        return held_reason(
            gate=gate,
            halted=halted,
            paused=paused,
            let_through=use.let_through(db, session),
            updating=updating,
            unreachable=self._outage.holds,
            filled=filled,
            queued=waiting,
            conversing=conversing,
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

    def _run_moved(self, db: Session, session: AgentSession) -> None:
        self._uses().of(session).run_moved(db, session)

    def _records(self, db: Session) -> SessionRecordService:
        return SessionRecordService(db, self._streams, self._uses())

    def _client(self) -> ControllerSessions:
        client: ControllerSessions = self._container.controller_sessions()
        return client

    def _uses(self) -> SessionUses:
        uses: SessionUses = self._container.session_uses()
        return uses


def _sends(db: Session, session: AgentSession, turn_id: int) -> bool:
    """Whether the Session, its row locked, is `starting` to send the Turn:
    after a Stop and a Resume it starts the Resume's Turn instead."""
    return (
        session.state_code == SessionState.STARTING
        and _latest_turn(db, session.id).id == turn_id
    )


def _environment(db: Session, session: AgentSession) -> Environment | None:
    """The Session's Environment, read afresh; None while it has none."""
    if session.environment_id is None:
        return None
    return db.get_one(Environment, session.environment_id, populate_existing=True)


def _placed_by_name(db: Session, use: SessionUse, session: AgentSession) -> bool:
    """Whether the Session of the use `use` is placed in its Environment by
    name (DB 344): its start takes neither the store nor the pool's."""
    return not use.in_store(db, session) and use.pool(db, session) is None


def _unreset(
    db: Session, use: SessionUse, session: AgentSession, environment: Environment
) -> bool:
    """Whether the Session's environment is still to be named, stopped and
    reset: the pool's with no claim, the take's or the fresh Resume's
    cleared, for a start on a new conversation (review B3); never one the
    work item was placed in by name (DB 344)."""
    return (
        awaits_reset(db, environment.id)
        and session.conversation_id is None
        and not _placed_by_name(db, use, session)
    )


def _bringing_up(
    db: Session, use: SessionUse, session: AgentSession, environment: Environment
) -> str:
    """The phase that brings the Session's environment up (decision 38):
    "Preparing" one of the pool's for a start on a new conversation, which
    created or reset it, else "Starting" it, as one a work item was placed
    in by name is (DB 344)."""
    if (
        is_pooled(db, environment.id)
        and session.conversation_id is None
        and not _placed_by_name(db, use, session)
    ):
        return f"Preparing {environment.name}…"
    return f"Starting {environment.name}…"


def _latest_turn(db: Session, session_id: uuid.UUID) -> Turn:
    """The Session's latest Turn: the one its start or its Resume sends while
    it is `held` or `starting`, and the one a Resume follows."""
    return db.scalars(
        select(Turn)
        .where(Turn.session_id == session_id)
        .order_by(Turn.seq.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    ).one()
