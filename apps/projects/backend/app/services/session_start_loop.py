"""The session start's start loop: a `starting` Session's environment taken,
created or started, its headless session created and its Turn sent, the
brief or a Resume's (`SessionStartService`)."""

import logging
import time
import uuid
from datetime import UTC, datetime
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import (
    FAILED,
    EnvironmentClosed,
    EnvironmentStartFailed,
    PersonStartFailed,
)
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Document, Item, Turn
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
from app.services.relay_send import SESSION_GONE
from app.services.session_record_service import read_records
from app.services.session_start_environment import (
    EnvironmentLayer,
    _Pending,
    _pending,
)
from app.services.session_start_held import (
    START_JOB,
    _afresh,
    _environment,
    _latest_turn,
    _sends,
    _starting,
)
from app.services.session_use import MissingFolder
from app.services.store_update_service import unlifted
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


class StartLoopLayer(EnvironmentLayer):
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

        How its environment is brought up is `_bring_up`'s: the one that it has,
        the store, or one of the pool in a tree made afresh.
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
        answer, and where the store is closed for it by an update that was made since it
        passed the gate, which holds it now; and else failed."""
        with scoped_session(self._container) as db:
            if isinstance(error, ControllerUnreachable) or (
                isinstance(error, EnvironmentClosed) and unlifted(db) is not None
            ):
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
            up = self._bring_up(session_id, pending)
            if up is None or handle.stopping:
                return None
            with scoped_session(self._container) as db:
                creating = self._creating(db, session_id, turn_id)
            if creating is None:
                return None
            with scoped_session(self._container) as db:
                # It runs now: a stop of before that is told of late says nothing
                # about the Session.
                self._copies.take(db, up)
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
        `server` record saying it is gone, the Session left with none, and the
        phase that starts its environment, or, where the start runs in a tree
        made afresh, another try, and the environment let go if it is leaving;
        the start as its rows then have it. None when it has moved on."""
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
        self._let_go_if_afresh(db, session)
        environment = _environment(db, session)
        if environment is not None and not _afresh(
            db, self._uses().of(session), session
        ):
            self._phase(db, session_id, _starting(environment))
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
