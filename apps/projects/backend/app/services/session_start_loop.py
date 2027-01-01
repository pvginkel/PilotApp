"""The session start's start loop: a `starting` Session's environment taken,
created or started, its headless session created and its Turn sent, the
brief or a Resume's (`SessionStartService`)."""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import FAILED, PersonStartFailed
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_service import EnvironmentStartFailed, coming_up
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Document, Environment, Item, LeaseRegistration, Turn
from app.models import Session as AgentSession
from app.models.reference import RecordKind, SessionState
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_session_shapes import (
    HeadlessCreateRequest,
    SessionSnapshot,
)
from app.services.environment_store import NO_STORE
from app.services.relay_send import SESSION_GONE
from app.services.session_record_service import read_records
from app.services.session_scope import ScopedCreate, scoped_create
from app.services.session_start_held import (
    START_JOB,
    HeldLayer,
    _bringing_up,
    _environment,
    _latest_turn,
    _sends,
    _unreset,
)
from app.services.session_use import MissingFolder, SessionUses
from app.services.supervisor import LoopHandle
from app.services.write_back_service import WRITE_BACK_REFUSED

logger = logging.getLogger(__name__)

CREATING = "Creating the session…"

_DONE_STATUSES = ("ended", "error")
"""A headless session's terminal statuses: it takes no turn."""

_RECORD_PAGE = 32
"""The `server` records one read of a Session's takes, newest first."""

_NO_FOLDER = (ControllerProblemType.NOT_FOUND, ControllerProblemType.NOT_A_DIRECTORY)
"""The refusals of a cwd's listing that say it is no folder."""


@dataclass(frozen=True)
class _Pending:
    """A `starting` Session, as its start loop's run reads it."""

    env_id: str | None
    """None until its start provides its environment."""
    bringing_up: bool
    """A bring-up of Pilot's there awaits its settle: its claim has no pod
    yet."""
    unreset: bool
    """The environment is the pool's with no claim, for a start on a new
    conversation: a take's or a fresh Resume's, its rename, its stop and its
    reset still to make (review B3). Never one the work item was placed in
    by name (DB 344)."""
    in_store: bool
    """Its use's start takes the store (`SessionUse.in_store`)."""
    for_person: bool
    """Its use's start brings the environment it was placed in by name up
    for a person (`SessionUse.for_person`)."""
    checked_folder: str | None
    """The cwd its start lists before its create (`SessionUse.checks_folder`);
    None for none."""
    controller_session: str | None
    token_hash: str
    """The hash of the token its controller session's create minted."""
    conversation_id: str | None
    create: ScopedCreate
    turn_id: int
    """The Turn the start sends: the brief, or a Resume's."""
    resuming: bool
    """The Turn is a Resume's: the Session's controller session may be gone,
    or its environment stopped, since it last ran."""

    @property
    def environment(self) -> str:
        # A start past its environment's bring-up has its Environment.
        assert self.env_id is not None
        return self.env_id


class StartLoopLayer(HeldLayer):
    """Runs the start loop of each `starting` Session."""

    def run(self, session_id: uuid.UUID, handle: LoopHandle) -> None:
        """The start loop's run, from where the Session's rows left its start,
        once Agents has its lease (`_leased`): the environment brought up and
        the headless session created while the Session has no controller
        session, then its Turn sent, the brief or a Resume's, unless the
        controller has it already. The create hands the session Pilot's MCP
        server with a token minted for it, whose hash the Session takes as it
        takes the controller session, in the commit before the Turn is sent; a
        Turn to a controller session that stands keeps the token its create
        carried. A controller session its rows name already, a Resume's or one
        it created before it was held at its first send, that is gone, or whose
        environment is not running, is given up first, a `server` record saying
        so, and the start goes on from the environment. Returns at once for a
        Session no longer `starting`, and between the phases when the loop is
        told to stop. A continuation's start writes back what the documents it
        carries owe before it brings
        its environment up (`_written_back`). A run a Stop and then
        a Resume overtook, its Session `starting` the Resume's Turn, goes no
        further than its bring-up: it creates and records no controller
        session, sends nothing and fails nothing, and the run the Resume asks
        for starts from the rows (review B1). A controller session another
        process recorded first stands, and the one this run created is left
        to the controller's reaper, as it is for a Session stopped while it
        was created. A call the controller does not answer
        returns the Session to `held`; any other failure fails it (F125), a
        refused create among them, a boxed one refused `422` once its
        folder's wait has passed (`_create_session`), and a cwd its use has
        listed before the create that is no folder (`_check_folder`).

        The bring-up: a Session with no Environment whose use's start takes
        the store takes it and starts it (`_in_store`); any other takes a
        free one of the pool (`_take`), or has one created (`_create`) and
        its bring-up awaited, as its use names it (`SessionUse.pool`); one
        whose environment's reset is still to make has it renamed so
        (`_named`) and reset; one whose environment
        has a bring-up of Pilot's still to settle, a create's, a reset's or a
        start's, has it awaited, never a second scheduled; any other has its
        environment started, one placed there by name among them, whose
        environment is never taken, named or reset (DB 344), and which its use
        may have started for a person (`SessionUse.for_person`) rather than
        under Pilot's claim.
        """
        pending = self._leased(session_id)
        if pending is None:
            return
        turn_id = pending.turn_id
        pending = self._given_up_if_lost(session_id, turn_id, pending)
        if pending is None:
            return
        pending = self._with_controller_session(session_id, turn_id, pending, handle)
        if pending is None:
            return
        with scoped_session(self._container) as db:
            try:
                turn = self._relays.send_turn(db, pending.turn_id)
            except ControllerUnreachable as error:
                self._hold(db, session_id, error)
                return
            if turn.error is not None:
                self._fail(db, session_id, turn_id, turn.error, recorded=True)
            elif pending.resuming:
                self._resumed(db, session_id, turn)

    def _leased(self, session_id: uuid.UUID) -> _Pending | None:
        """The start as its rows have it once Agents has answered a list with its
        lease, before which nothing of it is done at the controller. One in the
        store needs none, since the store's own lease stands. None where the run
        goes no further: the Session held, since Agents did not answer, failed, or
        no longer `starting` to send the Turn that it was before the answer. One
        that was stopped and resumed meanwhile can have another lease, which the
        Resume's own run asks for."""
        with scoped_session(self._container) as db:
            session = db.get_one(AgentSession, session_id)
            if session.state_code != SessionState.STARTING:
                return None
            turn_id = _latest_turn(db, session_id).id
            env_id = session.environment_id
            in_a_store = self._uses().of(session).in_store(db, session) or (
                env_id is not None and self._stores.is_a_store(db, env_id)
            )
        if not in_a_store:
            try:
                self._leases.have_lease_on(env_id)
            except ExternalServiceException as error:
                self._end_on(session_id, turn_id, error)
                return None
        with scoped_session(self._container) as db:
            pending = _pending(db, self._uses(), session_id)
        return pending if pending is not None and pending.turn_id == turn_id else None

    def _end_on(
        self, session_id: uuid.UUID, turn_id: int, error: ExternalServiceException
    ) -> None:
        """What a call that raised `error` makes of the start: `held` where it had no
        answer, and else failed."""
        with scoped_session(self._container) as db:
            if isinstance(error, ControllerUnreachable):
                self._hold(db, session_id, error)
                return
            self._fail(
                db,
                session_id,
                turn_id,
                str(error),
                recorded=False,
                refusal=_refusal(error),
                words=_words(error),
            )

    def _given_up_if_lost(
        self, session_id: uuid.UUID, turn_id: int, pending: _Pending
    ) -> _Pending | None:
        """The start as `run` goes on with it: the controller session its rows
        name given up where it takes no turn, and the start then from the
        environment (`_lost`). None where the run goes no further: the Session
        held or failed, or moved on."""
        if pending.controller_session is None:
            return pending
        try:
            lost = self._lost_reason(pending, pending.controller_session)
        except ExternalServiceException as error:
            self._end_on(session_id, turn_id, error)
            return None
        if lost is None:
            return pending
        with scoped_session(self._container) as db:
            return self._lost(db, session_id, pending, lost)

    def _with_controller_session(
        self,
        session_id: uuid.UUID,
        turn_id: int,
        pending: _Pending,
        handle: LoopHandle,
    ) -> _Pending | None:
        """The start as `run` sends its Turn: one with no controller session
        has its write-backs made, its environment brought up and its headless
        session created, and the Session takes the controller session and its
        token's hash where no other process recorded one first. None where
        the run goes no further: the Session held or failed, the loop told to
        stop, or the Session no longer `starting` to send the Turn
        `turn_id`."""
        if pending.controller_session is not None:
            return pending
        if not self._written_back(session_id, turn_id, handle):
            return None
        try:
            if not self._bring_up(session_id, pending) or handle.stopping:
                return None
            with scoped_session(self._container) as db:
                creating = self._creating(db, session_id, turn_id)
            if creating is None:
                return None
            with scoped_session(self._container) as db:
                # It runs now: a stop of before that is told of late says nothing
                # about the Session.
                self._copies.follow(db, creating.environment)
            injected = self._pilot_server.inject(creating.create)
            created = None
            if creating.controller_session is None:
                if creating.checked_folder is not None:
                    self._check_folder(creating.environment, creating.checked_folder)
                created = self._create_session(
                    session_id, creating.environment, injected.request, handle
                )
                if created is None:
                    return None
        except ExternalServiceException as error:
            self._end_on(session_id, turn_id, error)
            return None
        if created is not None:
            with scoped_session(self._container) as db:
                session = self._records(db).lock_session(session_id)
                if not _sends(db, session, turn_id):
                    return None
                if session.controller_session is None:
                    session.controller_session = created.name
                    session.token_hash = injected.token_hash
                    session.started_at = datetime.now(UTC)
                    self._moved(db, session)
                    self._run_moved(db, session)
        if handle.stopping:
            return None
        return creating

    def _lost_reason(self, pending: _Pending, name: str) -> str | None:
        """Why the start's controller session `name` takes no turn: gone, its
        name holding another conversation than the start's, ended, or its
        environment not running. None when it takes one, and for one that
        ended having had a first start's Turn, whose send was cut: the Turn's
        own send finds it there (`RelayService.send_turn`).

        Raises:
            ExternalServiceException: The controller failed otherwise
        """
        try:
            snapshot = self._client().get_session_holding(
                pending.environment, name, pending.conversation_id
            )
        except ControllerProblem as problem:
            if problem.problem_type not in (
                ControllerProblemType.NOT_FOUND,
                ControllerProblemType.CONFLICT,
            ):
                raise
            return str(problem)
        if snapshot.status in _DONE_STATUSES and (
            pending.resuming or not snapshot.turn
        ):
            return f"controller session {name} is {snapshot.status}"
        return None

    def _lost(
        self, db: Session, session_id: uuid.UUID, gone: _Pending, reason: str
    ) -> _Pending | None:
        """Under the Session's lock, while it is `starting` on the controller
        session `gone` read, by its name and the token its create minted: a
        `server` record saying it is gone, the Session left with none, its
        environment taken back where the start is on a new conversation
        (`_take_back`), and otherwise the phase that starts it; the start as
        its rows then have it. None when it has moved on."""
        records = self._records(db)
        session = records.lock_session(session_id)
        if session.state_code != SessionState.STARTING or (
            session.controller_session,
            session.token_hash,
        ) != (gone.controller_session, gone.token_hash):
            return None
        records.append(
            session_id,
            RecordKind.SERVER,
            payload={"type": SESSION_GONE, "reason": reason},
        )
        session.controller_session = None
        self._run_moved(db, session)
        self._take_back(db, session)
        use = self._uses().of(session)
        environment = _environment(db, session)
        if environment is not None and not _unreset(db, use, session, environment):
            self._phase(db, session_id, _bringing_up(db, use, session, environment))
        logger.info(
            "Session %s goes on in a new controller session: %s", session_id, reason
        )
        return _pending(db, self._uses(), session_id)

    def _resumed(self, db: Session, session_id: uuid.UUID, turn: Turn) -> None:
        """A Resume's Turn sent: the Session's run counts from it, as "running
        N min" reads it."""
        session = self._records(db).lock_session(session_id)
        if session.state_code == SessionState.RUNNING:
            session.started_at = turn.started_at
            self._moved(db, session)

    def _start_loop(self, session_id: uuid.UUID) -> None:
        # A run that held the Session still counts as live until its thread
        # ends: `again` has it run once more, which resumes the start.
        self._supervisor.start_loop(
            START_JOB, partial(self.run, session_id), key=str(session_id), again=True
        )

    def _written_back(
        self, session_id: uuid.UUID, turn_id: int, handle: LoopHandle
    ) -> bool:
        """Every write-back owed for the documents the Session carries, a
        continuation's, made before its environment is brought up, which the
        controller refuses a write during (F65.1): each landed, or refused,
        one refused for a reason of the controller's own once its wait has
        passed, the documents' waits side by side (`WriteBackService`). One
        refused, before this run or by it, fails the start with the
        controller's reason (F125); a call the controller does not answer
        returns the Session to `held`. Returns whether the start goes on:
        False once it is held or failed, when the loop is told to stop, and
        when the Session is no longer `starting` to send the Turn `turn_id`,
        which ends the writes' wait."""
        with scoped_session(self._container) as db:
            runs = _carried(db, session_id)
        if not runs:
            return True
        going_on = partial(self._still_sends, session_id, turn_id)
        try:
            self._container.write_back_service().write_back(runs, handle, going_on)
        except ControllerUnreachable as error:
            with scoped_session(self._container) as db:
                self._hold(db, session_id, error)
            return False
        if handle.stopping:
            return False
        with scoped_session(self._container) as db:
            refused = _refused_write_backs(db, session_id)
            if refused is not None:
                self._fail(db, session_id, turn_id, refused, recorded=False)
                return False
        return going_on()

    def _still_sends(self, session_id: uuid.UUID, turn_id: int) -> bool:
        """Whether the Session is still `starting` to send the Turn
        `turn_id`."""
        with scoped_session(self._container) as db:
            return _sends(db, db.get_one(AgentSession, session_id), turn_id)

    def _bring_up(self, session_id: uuid.UUID, pending: _Pending) -> bool:
        """The Session's environment brought up as its rows have it, and its
        settle awaited (`run`): one it was placed in by name started for a
        person where its use says so (`_start_for_person`); with none, the
        store where its use's start takes it (`_in_store`), else the pool's
        (`_take`, `_create`). Returns
        False when the Session moved on before it took an environment, one
        this run's create made for it stopped at once and left free, or before
        its reset.

        Raises:
            ControllerProblem: The controller refused the create, the rename
                or the stop
            EnvironmentStartFailed: It refused the start or the reset, or the
                environment settled other than `stopped` after its stop or
                other than `running` after its bring-up
            PersonStartFailed: A start for a person failed
            ControllerUnreachable: The controller did not answer a call
            ExternalServiceException: The controller failed otherwise
        """
        if pending.env_id is None:
            if pending.in_store:
                return self._in_store(session_id)
            taking = self._take(session_id, pending.turn_id)
            if taking is None:
                return False
            pending, lease_id = taking
            if pending.env_id is None:
                env_id, taken = self._create(session_id, lease_id)
                if not taken:
                    self._pool.stop_untaken(env_id, lease_id)
                    return False
                self._environments.settle(env_id, self._claimed)
                return True
        if pending.for_person:
            self._start_for_person(pending.env_id)
        elif pending.unreset:
            if not self._named(session_id, pending.env_id):
                return False
            self._environments.reset(pending.env_id, self._claimed)
        elif pending.bringing_up:
            self._environments.settle(pending.env_id, self._claimed)
        else:
            self._environments.start(pending.env_id, self._claimed)
        return True

    def _start_for_person(self, env_id: str) -> None:
        """The environment brought up by Pilot's start for a person
        (`Agents.bring_up_for_person`), joining one under way, its use stamped,
        with no claim (DB 683). A call the controller did not answer is
        the outage's, which holds the Session, never a failure of the
        start's own (F183.2).

        Raises:
            ControllerUnreachable: The controller did not answer a call
            PersonStartFailed: The start failed otherwise, in the
                controller's words (F183.4)
        """
        self._container.agents().bring_up_for_person(env_id)

    def _in_store(self, session_id: uuid.UUID) -> bool:
        """The environment of a Session whose use's start takes the store
        (`SessionUse.in_store`), the store as it stands now (design 3 §12;
        F81, F170.2): its copy made on Pilot's first touch
        (`EnvironmentCopies`), the Session's under its lock while it is
        still `starting` with none, with the phase that starts it; then
        started, and its settle awaited (`EnvironmentService.start`). No timer
        of Pilot's stops the store. Returns False when the Session moved on
        first.

        Raises:
            ControllerProblem: The controller has no such environment
            EnvironmentStartFailed: It refused the start, or the store settled
                other than `running`
            ControllerUnreachable: The controller did not answer a call
            ExternalServiceException: There is no store, or the controller
                failed otherwise
        """
        with scoped_session(self._container) as db:
            store = self._stores.store_id(db)
        if store is None:
            raise ExternalServiceException("start the store", NO_STORE)
        self._copies.touch(store)
        with scoped_session(self._container) as db:
            session = self._records(db).lock_session(session_id)
            if (
                session.state_code != SessionState.STARTING
                or session.environment_id is not None
            ):
                return False
            session.environment_id = store
            self._run_moved(db, session)
            self._phase(
                db,
                session_id,
                _bringing_up(
                    db,
                    self._uses().of(session),
                    session,
                    db.get_one(Environment, store),
                ),
            )
        self._environments.start(store, self._claimed)
        return True

    def _check_folder(self, env_id: str, cwd: str) -> None:
        """The cwd of a Session whose use checks it (`SessionUse.checks_folder`)
        listed off its environment's share before its create. A cwd off the
        share, outside `/work`, which the file routes do not reach, goes
        unchecked.

        Raises:
            MissingFolder: Nothing is at the cwd, or no folder
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        try:
            self._container.agents().check_folder(env_id, cwd)
        except ControllerProblem as problem:
            if problem.problem_type in _NO_FOLDER:
                raise MissingFolder(problem) from problem
            if problem.problem_type is not ControllerProblemType.PATH_OUTSIDE_WORK:
                raise

    def _create_session(
        self,
        session_id: uuid.UUID,
        env_id: str,
        request: HeadlessCreateRequest,
        handle: LoopHandle,
    ) -> SessionSnapshot | None:
        """The headless create. A boxed one with a folder to write, refused
        `422` — its folder not yet on disk, as `pilot-sync` writes it a
        moment after the record changes (TD §4.2) — is made again every
        `folder_retry_seconds` until `folder_wait_seconds` have passed since
        its first refusal (F50, F125). None when the loop is told to stop
        meanwhile.

        Raises:
            ControllerProblem: The controller refused it otherwise, or still
                `422` past the wait
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        client = self._client()
        refused_at: float | None = None
        while True:
            try:
                return client.create_headless_session(env_id, request)
            except ControllerProblem as problem:
                if (
                    problem.problem_type is not ControllerProblemType.VALIDATION_ERROR
                    or not request.sandbox_writable_dirs
                ):
                    raise
                now = time.perf_counter()
                if refused_at is None:
                    refused_at = now
                    logger.info(
                        "Session %s waits for its folder: %s", session_id, problem
                    )
                elif now - refused_at >= self._folder_wait:
                    raise
            if handle.wait(self._folder_retry):
                return None

    def _take(
        self, session_id: uuid.UUID, turn_id: int
    ) -> tuple[_Pending, uuid.UUID] | None:
        """Under the Session's lock, while it is `starting` to send the Turn
        `turn_id`, with no Environment: a free environment of the pool made from
        the repository its use names (`SessionUse.pool`) taken for it and given
        to its lease, and committed before any controller call
        (`EnvironmentPool.take`). Returns the Session's start as its rows then
        have it, with no Environment when none was free to take, and its lease,
        which Agents has for as long as it is that start (`_leased`); None when
        it has moved on: stopped, resumed since, which has a run of its own, or
        given its Environment by another process."""
        with scoped_session(self._container) as db:
            session = self._records(db).lock_session(session_id)
            if not _sends(db, session, turn_id) or session.environment_id is not None:
                return None
            pool = self._uses().of(session).pool(db, session)
            # `start_work` places every Session with no Environment by repository.
            assert pool is not None
            lease_id = _lease_of(db, session_id)
            assert lease_id is not None
            environment = self._pool.take(db, pool.repo, lease_id)
            if environment is not None:
                session.environment_id = environment.id
                self._run_moved(db, session)
                logger.info(
                    "Session %s took environment %s", session_id, environment.id
                )
            pending = _pending(db, self._uses(), session_id)
            assert pending is not None
            return pending, lease_id

    def _named(self, session_id: uuid.UUID, env_id: str) -> bool:
        """The environment its start took renamed as its use names it
        (`SessionUse.pool`; §13.5), and the phase that prepares it, while the
        Session is still `starting` there. Returns whether it is.

        Raises:
            ControllerProblem: The controller refused the rename
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            session = db.get_one(AgentSession, session_id)
            pool = self._uses().of(session).pool(db, session)
        # An environment whose reset is still to make is the pool's (`_unreset`).
        assert pool is not None
        renamed = self._pool.name(env_id, pool.slug)
        with scoped_session(self._container) as db:
            session = self._records(db).lock_session(session_id)
            self._copies.take(db, renamed)
            if (
                session.state_code != SessionState.STARTING
                or session.environment_id != env_id
            ):
                return False
            self._phase(db, session_id, f"Preparing {renamed.environment.name}…")
            return True

    def _create(self, session_id: uuid.UUID, lease_id: uuid.UUID) -> tuple[str, bool]:
        """An environment of the pool created from the repository its use
        names, named as it names it (`SessionUse.pool`; §13.5), and its row
        committed before its bring-up is waited on, with the Session's
        Environment and that of its lease while it is still `starting` with
        none (`_created`). Returns its id and whether the Session took it.

        Raises:
            ControllerProblem: The controller refused the create
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            session = db.get_one(AgentSession, session_id)
            pool = self._uses().of(session).pool(db, session)
        # `start_work` places every Session with no Environment by repository.
        assert pool is not None
        created = self._pool.create(pool.repo, pool.slug, lease_id)
        with scoped_session(self._container) as db:
            return created.env_id, self._created(db, session_id, created, pool.repo)

    def _created(
        self,
        db: Session,
        session_id: uuid.UUID,
        created: ControllerEnvironment,
        repo: str,
    ) -> bool:
        """Under the Session's lock, the row of the environment its start
        created, and its copy; while the Session is `starting` with no
        Environment, it is the Session's and its lease's, with the phase that
        prepares it, and True. One that moved on, stopped or given its
        Environment by another process, leaves the environment free, and False;
        so does one that was resumed just now, whose lease Agents has yet to
        hear of."""
        session = self._records(db).lock_session(session_id)
        made = self._pool.record_created(db, created, repo)
        self._copies.take(db, made)
        environment = made.environment
        lease_id = _lease_of(db, session_id)
        if (
            session.state_code != SessionState.STARTING
            or session.environment_id is not None
            or lease_id is None
            or not self._pool.give(db, environment.id, lease_id)
        ):
            logger.info(
                "Session %s moved on while environment %s was created for it",
                session_id,
                environment.id,
            )
            return False
        session.environment_id = environment.id
        self._run_moved(db, session)
        self._phase(db, session_id, f"Preparing {environment.name}…")
        return True

    def _creating(
        self, db: Session, session_id: uuid.UUID, turn_id: int
    ) -> _Pending | None:
        """The Session's start as its rows have it under its lock, with the
        phase that creates the headless session written while it has no
        controller session; None when it is no longer `starting` to send the
        Turn `turn_id`."""
        self._records(db).lock_session(session_id)
        pending = _pending(db, self._uses(), session_id)
        if pending is None or pending.turn_id != turn_id:
            return None
        if pending.controller_session is None:
            self._phase(db, session_id, CREATING)
        return pending


def _pending(db: Session, uses: SessionUses, session_id: uuid.UUID) -> _Pending | None:
    """The Session's start as its rows have it, its create scoped by its use
    among `uses`; None when it is not `starting`."""
    session = db.get_one(AgentSession, session_id)
    if session.state_code != SessionState.STARTING:
        return None
    use = uses.of(session)
    turn = _latest_turn(db, session_id)
    environment = _environment(db, session)
    return _Pending(
        env_id=session.environment_id,
        bringing_up=environment is not None and coming_up(db, environment.id),
        unreset=environment is not None and _unreset(db, use, session, environment),
        in_store=use.in_store(db, session),
        for_person=use.for_person(db, session),
        checked_folder=session.cwd if use.checks_folder(db, session) else None,
        controller_session=session.controller_session,
        token_hash=session.token_hash,
        conversation_id=session.conversation_id,
        create=scoped_create(db, session, use),
        turn_id=turn.id,
        resuming=turn.seq > 1,
    )


def _lease_of(db: Session, session_id: uuid.UUID) -> uuid.UUID | None:
    """The lease of a work item's start, as this app has it now; None for one that needs
    none any more."""
    return db.scalars(
        select(LeaseRegistration.id).where(LeaseRegistration.work_id == session_id)
    ).one_or_none()


def _refusal(error: ExternalServiceException) -> ControllerProblem | None:
    """The controller's refusal a start's failure is, where it is one."""
    return error if isinstance(error, ControllerProblem) else None


def _words(error: ExternalServiceException) -> str:
    """The controller's words alone for a start's failure (F183.4): the
    environment start's reason, a refusal's title; empty where it gave
    none."""
    if isinstance(error, PersonStartFailed):
        return "" if error.reason == FAILED else error.reason
    if isinstance(error, EnvironmentStartFailed):
        return error.words
    if isinstance(error, ControllerProblem):
        return error.title
    return ""


def _carried(db: Session, session_id: uuid.UUID) -> list[uuid.UUID]:
    """The Sessions whose registered documents the Session carries, a
    continuation: the run it continues."""
    runs = []
    for run_id in db.scalars(
        select(Item.created_by_session_id)
        .join(Document, Document.id == Item.id)
        .where(
            Item.consumed_session_id == session_id,
            Document.source_path.is_not(None),
        )
        .distinct()
        .order_by(Item.created_by_session_id)
    ):
        # A registered document is its Session's.
        assert run_id is not None
        runs.append(run_id)
    return runs


def _refused_write_backs(db: Session, session_id: uuid.UUID) -> str | None:
    """Why the controller refused the write-back of each document the Session
    carries that it refused, in the order registered, as the `server` record
    of the registering Session says; None when it refused none."""
    refused = db.execute(
        select(Item.id, Item.created_by_session_id, Document.source_path)
        .join(Document, Document.id == Item.id)
        .where(
            Item.consumed_session_id == session_id,
            Document.write_back_refused_at.is_not(None),
        )
        .order_by(Item.seq)
    ).all()
    reasons = []
    for item_id, run_id, path in refused:
        # A registered document is its Session's.
        assert run_id is not None
        reason = _refusal_recorded(db, run_id, item_id)
        reasons.append(f"Cannot write {path} back because {reason}")
    return "; ".join(reasons) if reasons else None


def _refusal_recorded(db: Session, run_id: uuid.UUID, item_id: uuid.UUID) -> str:
    """The reason of the Session's latest `write-back-refused` record of the
    Item, read newest first a page at a time."""
    before = None
    while True:
        page = read_records(
            db,
            run_id,
            before=before,
            kind=RecordKind.SERVER,
            limit=_RECORD_PAGE,
            newest_first=True,
        )
        for stored in page:
            payload = stored.record.payload
            if payload.get("type") == WRITE_BACK_REFUSED and payload.get("item") == str(
                item_id
            ):
                reason: str = payload["reason"]
                return reason
        # A refused write-back writes its record in the refusal's transaction
        # (`WriteBackService`).
        assert len(page) == _RECORD_PAGE
        before = page[-1].record.seq
