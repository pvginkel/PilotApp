"""The store's update, which the server runs from its row (F144.3, F170.3 to
F170.5, F172.2; design 5 D2, D4, D6, D7; DB Store Update, decision 89,
assertions 279 to 281, 647 and 648).

The job `store-update` runs the unlifted Store Update's sequence on one loop,
from the row's columns. Each phase is a transaction of its own that locks the
row and writes its column once, in order, while it is unwritten and no lift
is asked (`lift_requested_at`):

1. `stopped_at`, for a `reset` or a `create`: every Session in the store
   (`EnvironmentStore.in_store`) `running` or `starting` stopped by Pilot
   (`SessionStartService.stop_for_update`), one by one, a held one left held
   and a Chat and a Conversation left open; then a wait, bounded by
   `turn_wait_seconds`, for the turns those stops interrupted to end. Past
   it, the store's stop ends what is left as a stop made elsewhere. One gone
   `running` or `starting` since is stopped before the column is written. The
   transaction that writes it gives each use what it owes its Sessions in the
   store then (`SessionUse.store_stopped`): a run of Chat's not held closes
   (DB 280).
2. `acted_at`, once the update's act has returned the store running, the
   act its row's, each by the calls that Agents has for whoever runs an
   environment itself (`Agents.create_for_holder`):
   - `reset`: the store stopped, reset and started, the store as it stands
     then (`EnvironmentStore`), its copy made first when it has none and named
     on the update (`environment_id`).
   - `create`: the store it replaces, the one the setting names, stopped,
     and the turns its stop ends waited for; then `pilot-store` created from
     the store's repository, in two transactions. **Agents' comes first:** it
     creates the store under a lease that this app has saved before
     (`LeaseSender.have_lease_for_a_store`), the store's own from then on. So
     a `create` cut behind that goes on with the store the lease has, and
     creates no second one. **Then this app's** (`_switch`) names it on the
     update, by which it is the store, moves every Session of the store it
     replaces to it, clearing the `controller_session` of each not `ended`,
     binds what of each use's own named that store to the new one, Chat's
     chats, and deletes the Save Errors that store holds. Then the new store's
     bring-up is awaited. The store it replaced is never started, reset or
     stopped again. A `create` resumed behind the switch waits on the store it
     recorded and creates and stops nothing more. With no store to replace, it
     replaces none.
   - `restart`, which the server makes when the store's images drift
     (`StoreRefresh`) and which stops nothing: first, under the row's lock,
     the store's work read again (`under_way`), a Session in the store
     `running` or `starting` lifting the update there with no act, since a
     start begun just before the update is `starting`, not `held`; else the
     store named on the update and restarted onto a new pod, whose settle is
     awaited, then `acted_at`, and a `manifest` event at its commit asking the
     store's sidecar for a reconcile.
   As it acts, it closes the store for starts at Agents (`_close`), which the
   lift opens. The gate holds every start there from the update's commit on, so
   what meets the closed store is a start that read the gate before that.
   The step takes a turn across processes (`advisory_turn`): a second
   process's waits for the first's and then finds `acted_at` written, rather
   than stopping the store the first is bringing up or creating a second. A
   refusal, a name the fleet holds, a settle other than running or any other
   failure the controller answers is the row's `error`, cleared at the next
   attempt, which the supervisor's backoff makes; a call the controller did
   not answer writes none.
3. `reconciled_at`, the sync's (`reconciled`), at the store's sidecar's first
   manifest with an empty shadow after `stopped_at`, a fresh sidecar's, or,
   for a `restart`, its first manifest after `acted_at`: nothing in a manifest
   marks a restart, whose sidecar keeps its shadow. The loop ends here, and
   runs again at that commit or when the timer finds it written.
4. `lifted_at`, after each job the update stopped whose item is open and
   which no Work retries is retried once, through a person's Retry, by Pilot,
   which closes the job it retries (DB 278), in the order the jobs were made,
   each in a transaction of its own under the row's lock (DB 281): its retry
   placed held behind its project's held jobs, or a refusal's transaction
   rolled back, what the Retry wrote and the events it queued with it, then
   the refusal logged and the job's Retry left to a person. A stopped turn
   still ending, which that Retry refuses too, holds the lift to a later run.
   Then the store is opened for starts, and `lifted_at` written behind Agents'
   answer to that: so without one, or cut in between, the lift is made again.
   Once `lifted_at` commits, the held starts are released, the nudges sent,
   the conditions told, and each project of a job left to a person's Retry
   changed, its pass's documents the person's, the debrief's notice of the
   run a pass so left followed placed in that transaction (DB 609). The
   server retries no other job (D078).

A lift asked goes to 4 from wherever the sequence stands. The job's reconcile
at STARTUP and the timer `store-update`, on every tick, run the loop while an
update is unlifted and not waiting for the sync, so a roll, a crash or an
outage costs a restart of the sequence and never a phase: the next process
meets the columns the last one wrote, and a reset cut before `acted_at` is made
again. The command that makes an update and asks its lift tells no one: the
timer asks the gate again and tells the conditions when the unlifted update
is not the one this process last told of, made or lifted elsewhere, at the
tick's commit, and the lift does both at its commit.
"""

import logging
import threading
import time
import uuid
from datetime import UTC, datetime
from enum import Enum, auto
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import (
    ColumnElement,
    Exists,
    Select,
    case,
    delete,
    exists,
    select,
    update,
)
from sqlalchemy.orm import Session

from app.agents.calls import Agents, EnvironmentAnswer
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.bus import ManifestChanged, ProjectChanged
from app.exceptions import InvalidOperationException
from app.models import Item, Project, SaveError, StoreUpdate, User, Work
from app.models import Session as AgentSession
from app.models.reference import SessionState, StoreUpdateAct, UserKind
from app.services.advisory_turn import advisory_turn
from app.services.controller_problems import ControllerUnreachable
from app.services.environment_copies import EnvironmentCopies
from app.services.environment_store import (
    NO_STORE,
    STORE_NAME,
    STORE_REPOSITORY,
    EnvironmentStore,
    recorded_store,
    store_turn,
)
from app.services.handing import hand_over, sides
from app.services.job_service import TURN_ENDING
from app.services.lease_sender import LeaseSender
from app.services.session_start_service import SessionStartService
from app.services.session_use import SessionUse
from app.services.store_update_service import stopped_by, under_way, unlifted
from app.services.supervisor import LoopHandle, Supervisor
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

STORE_UPDATE_JOB = "store-update"

STORE_UPDATE_TIMER = "store-update"

TURN_WAIT_SECONDS = 60.0
"""How long the update waits, past its stops, for the turns they interrupted
to end before the store's stop (design 5 D4)."""

TURN_POLL_SECONDS = 0.5
"""The wait between two reads of those turns."""

ACT_LOCK = 279
"""The first key of the act's turn (`advisory_turn`), its second 0."""

CLOSED_FOR = "Pilot is updating its store"
"""What a start meets in the store while its update works on it."""


class _Phase(Enum):
    STOP = auto()
    ACT = auto()
    RECONCILE = auto()
    LIFT = auto()


class StoreUpdater:
    """Runs the unlifted Store Update's sequence, and tells the conditions
    when the update turns."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        session_start_service: SessionStartService,
        environment_store: EnvironmentStore,
        environment_copies: EnvironmentCopies,
        lease_sender: LeaseSender,
        turn_wait_seconds: float = TURN_WAIT_SECONDS,
        turn_poll_seconds: float = TURN_POLL_SECONDS,
    ) -> None:
        """Register the job `store-update`, whose one loop runs the sequence
        and whose reconcile runs it at STARTUP, and its timer.

        Args:
            container: Gives each phase its database session, Agents, which
                has the store's environment, and the conditions
            supervisor: Runs the loop and the timer
            session_start_service: Stops the store's sessions, and releases
                the held starts and sends the nudges at the lift
            environment_store: The store, the one environment the update
                resets, and the one a create replaces
            environment_copies: Makes the copy of the store
            lease_sender: Has the lease that a store is created under
            turn_wait_seconds: The bound of the wait for the stopped turns
            turn_poll_seconds: The wait between two reads of them
        """
        self._container = container
        self._supervisor = supervisor
        self._starts = session_start_service
        self._stores = environment_store
        self._copies = environment_copies
        self._leases = lease_sender
        self._turn_wait = turn_wait_seconds
        self._turn_poll = turn_poll_seconds
        self._lock = threading.Lock()
        self._told: int | None = None
        supervisor.register_job(
            STORE_UPDATE_JOB, needs_controller=True, reconcile=self._reconcile
        )
        supervisor.register_timer(
            STORE_UPDATE_TIMER, self.run_timer, needs_controller=False
        )

    def reconciled(self, db: Session, *, fresh: bool) -> None:
        """The store's sidecar posted a manifest, `fresh` with an empty shadow,
        a fresh sidecar's, in the caller's transaction: the unlifted update's
        `reconciled_at` written under its lock when it has neither
        `reconciled_at` nor a lift asked, and, for a `restart`, has
        `acted_at`, for any other act `stopped_at` and the manifest fresh (DB
        279); the sequence run once that commits."""
        update = db.scalars(
            select(StoreUpdate)
            .where(StoreUpdate.lifted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one_or_none()
        if (
            update is None
            or update.reconciled_at is not None
            or update.lift_requested_at is not None
        ):
            return
        if update.act_code is StoreUpdateAct.RESTART:
            if update.acted_at is None:
                return
        elif update.stopped_at is None or not fresh:
            return
        update.reconciled_at = datetime.now(UTC)
        after_commit(self._wake)
        logger.info("The store's update %s: its tree reconciled", update.id)

    def run_timer(self, db: Session) -> None:
        """The tick: the conditions told at its commit when the unlifted
        update turned, and the sequence run while one stands not waiting for
        the sync."""
        update = unlifted(db)
        after_commit(partial(self._turned, None if update is None else update.id))
        self._take_up(update)

    def run(self, handle: LoopHandle) -> None:
        """The loop's run: the unlifted update's next phase, as its row has
        it, until it waits for the sync or is lifted. Where none is unlifted, the
        store is opened for starts once more: another process can have lifted
        the update as this one closed it."""
        while not handle.stopping:
            with scoped_session(self._container) as db:
                update = unlifted(db)
                standing = None if update is None else (update.id, _phase(update))
            if standing is None:
                self._open()
                return
            update_id, phase = standing
            match phase:
                case _Phase.STOP:
                    self._stop(handle, update_id)
                case _Phase.ACT:
                    self._act(handle, update_id)
                case _Phase.RECONCILE:
                    return
                case _Phase.LIFT:
                    self._lift(update_id)
                    return

    def made(self, update: StoreUpdate) -> None:
        """The server made `update` in the caller's transaction
        (`StoreUpdateService.make_restart`): once that commits, the
        conditions told and its sequence run."""
        after_commit(partial(self._turned, update.id))
        after_commit(self._wake)

    def _reconcile(self, db: Session) -> None:
        """At STARTUP: the sequence of an update left unlifted run again."""
        self._take_up(unlifted(db))

    def _take_up(self, update: StoreUpdate | None) -> None:
        if update is not None and _phase(update) is not _Phase.RECONCILE:
            self._supervisor.start_loop(STORE_UPDATE_JOB, self.run)

    def _wake(self) -> None:
        self._supervisor.start_loop(STORE_UPDATE_JOB, self.run, again=True)

    def _stop(self, handle: LoopHandle, update_id: int) -> None:
        """Phase 1: the store's sessions stopped, the wait for their turns,
        then `stopped_at`, unless a lift is asked meanwhile."""
        with scoped_session(self._container) as db:
            stopping = self._starts.stoppable_for_update(db)
        for session_id in stopping:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                if not _stopping(_locked(db, update_id)):
                    return
                self._starts.stop_for_update(db, session_id)
        deadline = time.perf_counter() + self._turn_wait
        while True:
            with scoped_session(self._container) as db:
                update = db.get_one(StoreUpdate, update_id, populate_existing=True)
                if not _stopping(update):
                    return
                ending = db.scalar(
                    select(_turns_ending(update.made_at, self._in_store()))
                )
            if not ending or time.perf_counter() >= deadline:
                break
            if handle.wait(self._turn_poll):
                return
        with scoped_session(self._container) as db:
            update = _locked(db, update_id)
            if not _stopping(update) or self._starts.stoppable_for_update(db):
                return
            update.stopped_at = datetime.now(UTC)
            for use in self._container.session_uses():
                use.store_stopped(db, self._in_store(), update.stopped_at)
            logger.info(
                "The store's update %s: stopped %d sessions", update_id, len(stopping)
            )

    def _act(self, handle: LoopHandle, update_id: int) -> None:
        """Phase 2, in the act's turn: the update's act, then `acted_at`; no
        store to act on, or a failure the controller answers, the row's
        `error`, and raised for the backoff; nothing written when the loop
        is told to stop or a lift is asked before the act returns. A
        `restart` that finds the store's work under way at its read under
        the row's lock is lifted there, with no act (DB 279, 648)."""
        with advisory_turn(self._container.session_maker(), ACT_LOCK, 0):
            with scoped_session(self._container) as db:
                update = _locked(db, update_id)
                if not _acting(update):
                    return
                update.error = None
                act = update.act_code
                at_work = act is StoreUpdateAct.RESTART and db.scalar(
                    select(under_way(self._in_store()))
                )
            if at_work:
                self._lift_with_no_act(update_id)
                return
            try:
                match act:
                    case StoreUpdateAct.RESET:
                        self._reset(update_id)
                    case StoreUpdateAct.CREATE:
                        if not self._create(handle, update_id):
                            return
                    case StoreUpdateAct.RESTART:
                        self._restart(update_id)
            except ControllerUnreachable:
                raise
            except ExternalServiceException as error:
                with scoped_session(self._container) as db:
                    update = _locked(db, update_id)
                    if _acting(update):
                        update.error = str(error)
                raise
            with scoped_session(self._container) as db:
                update = _locked(db, update_id)
                if _acting(update):
                    update.acted_at = datetime.now(UTC)
                    if act is StoreUpdateAct.RESTART:
                        # The new pod's sidecar may have posted its first
                        # manifest before this commit, and a later one comes
                        # only when asked: the reconcile waits for one after
                        # `acted_at`.
                        self._container.engine_bus().emit(ManifestChanged())

    def _lift_with_no_act(self, update_id: int) -> None:
        """A `restart` that found the store's work under way lifted, the store
        opened first, which an attempt before this one may have closed."""
        self._open()
        with scoped_session(self._container) as db:
            update = _locked(db, update_id)
            if not _acting(update):
                return
            update.lifted_at = datetime.now(UTC)
            after_commit(self._lifted)
            logger.info(
                "The store's update %s: lifted with no restart, the store's work "
                "under way",
                update_id,
            )

    def _reset(self, update_id: int) -> None:
        """The act `reset`: the store as it stands now reset."""
        store = self._acting_on(update_id, "reset the store")
        self._heard(self._agents().reset_for_holder(store))
        logger.info("The store's update %s: reset the store %s", update_id, store)

    def _restart(self, update_id: int) -> None:
        """The act `restart` (F172.2): the store as it stands now restarted
        onto a new pod. It stops no Session: the restart ends the store's
        controller sessions, and an open chat's or conversation's next message
        re-creates its own (`RelayService.send`)."""
        store = self._acting_on(update_id, "restart the store")
        self._heard(self._agents().restart_for_holder(store))
        logger.info("The store's update %s: restarted the store %s", update_id, store)

    def _acting_on(self, update_id: int, operation: str) -> str:
        """The store as it stands now, its copy made first when it has none,
        named on the update that is about to act on it, and closed for starts.

        Raises:
            ExternalServiceException: `operation` has no store to act on
        """
        with scoped_session(self._container) as db:
            store = self._stores.store_id(db)
        if store is None:
            raise ExternalServiceException(operation, NO_STORE)
        self._copies.touch(store)
        with scoped_session(self._container) as db:
            _locked(db, update_id).environment_id = store
        self._close(store)
        return store

    def _create(self, handle: LoopHandle, update_id: int) -> bool:
        """The act `create` (F170.3; DB 647): the store it replaces stopped
        (`_retire`) and the turns its stop ends waited for, so that no Session
        moves with a turn in flight, which its relay could end no more; then
        `pilot-store` created under the lease that this app has for it, and
        recorded as the store (`_switch`), and its bring-up awaited. Resumed
        between the two, it has the store of the lease; resumed behind the
        switch, it awaits the one recorded, and creates and stops nothing.
        Returns False when the loop is told to stop, or a lift is asked, during
        the wait, or where nothing is to be created any more."""
        with scoped_session(self._container) as db:
            store = recorded_store(db)
            replacing = None if store is not None else self._stores.store_id(db)
        if store is None:
            if replacing is not None:
                self._retire(replacing)
                if not self._turns_ended(handle, update_id):
                    return False
            lease_id = self._leases.have_lease_for_a_store()
            if lease_id is None:
                return False
            created = self._agents().create_for_holder(
                lease_id, STORE_REPOSITORY, STORE_NAME
            )
            self._switch(update_id, created)
            store = created.environment.id
        self._close(store)
        self._heard(self._agents().wait_until_up(store))
        logger.info(
            "The store's update %s: created the store %s, in place of %s",
            update_id,
            store,
            replacing or "none",
        )
        return True

    def _turns_ended(self, handle: LoopHandle, update_id: int) -> bool:
        """Wait until no turn the update's stops interrupted is still in
        flight, as their relays end them at the store's stop; False when the
        loop is told to stop, or a lift is asked, first."""
        while True:
            with scoped_session(self._container) as db:
                update = db.get_one(StoreUpdate, update_id, populate_existing=True)
                if not _acting(update):
                    return False
                if not db.scalar(
                    select(_turns_ending(update.made_at, self._in_store()))
                ):
                    return True
            if handle.wait(self._turn_poll):
                return False

    def _switch(self, update_id: int, created: EnvironmentAnswer) -> None:
        """The store that was `created` takes the place of the one it replaces:
        what Agents has bound to that one moves first, the leases, and then, in
        one transaction, what this app has (`_take_place`)."""
        replaced = self._stores.replaced(created.environment.id)
        if replaced is not None:
            self._agents().move_everything(replaced, created.environment.id)
        with scoped_session(self._container) as db:
            self._take_place(db, update_id, created, replaced)

    def _take_place(
        self,
        db: Session,
        update_id: int,
        created: EnvironmentAnswer,
        replaced: str | None,
    ) -> None:
        """The transaction that makes `created` the store, holding the store's
        turn alone, so that no sync call of the store it replaces is under
        way (`store_turn`): its copy made and it named on the update, by which
        it is the store; what of each use's own
        names the store it replaces bound to the new one, before the Sessions
        move, Chat's chats (`SessionUse.follow_store`); every Session of the
        store it replaces moved to it, the `controller_session` of each not
        `ended` cleared, and each use told of its own together
        (`SessionUse.switched`); and the Save Errors that store holds deleted
        (DB 647; decision 89, point 8). A moved chat's or conversation's next
        message resumes its conversation in the new store."""
        store = created.environment.id
        store_turn(db, switch=True)
        self._copies.take(db, created)
        _locked(db, update_id).environment_id = store
        logger.info("Created environment %s from %s, store", store, STORE_REPOSITORY)
        if replaced is None:
            return
        uses = self._container.session_uses()
        for use in uses:
            use.follow_store(db, replaced, store)
        moved = db.scalars(
            update(AgentSession)
            .where(AgentSession.environment_id == replaced)
            .values(
                environment_id=store,
                controller_session=case(
                    (
                        AgentSession.state_code == SessionState.ENDED,
                        AgentSession.controller_session,
                    ),
                    else_=None,
                ),
            )
            .returning(AgentSession.id)
            .execution_options(synchronize_session=False)
        ).all()
        db.execute(delete(SaveError).where(SaveError.environment_id == replaced))
        by_use: dict[SessionUse, list[AgentSession]] = {}
        for session in db.scalars(
            select(AgentSession)
            .where(AgentSession.id.in_(moved))
            .order_by(AgentSession.created_at, AgentSession.id)
            .execution_options(populate_existing=True)
        ):
            by_use.setdefault(uses.of(session), []).append(session)
        for use, sessions in by_use.items():
            use.switched(db, sessions)
        logger.info(
            "The store's update: recorded the store %s, moved %d sessions from %s",
            store,
            len(moved),
            replaced,
        )

    def _retire(self, env_id: str) -> None:
        """The store a `create` replaces closed for starts and stopped before the
        create, and Pilot's claim there ended, so that nothing of Pilot's stops
        it again once the switch has replaced it (DB 233, 647); one the
        controller no longer has is stopped already."""
        self._close(env_id)
        stopped = self._agents().stop_for_holder(env_id)
        if stopped is None:
            logger.info("The store %s a create replaces is gone already", env_id)
            return
        self._heard(stopped)
        logger.info("Stopped %s, the store a create replaces", env_id)

    def _close(self, env_id: str) -> None:
        """Agents has every start in the store refused from here on."""
        self._agents().close_for_starts(env_id, CLOSED_FOR)

    def _open(self) -> None:
        """Agents lets starts in again, in every environment that was ever the
        store to an update: it can have had another one at an earlier attempt."""
        with scoped_session(self._container) as db:
            stores = self._stores.every_one(db)
        for env_id in stores:
            self._agents().open_for_starts(env_id)

    def _heard(self, answer: EnvironmentAnswer) -> None:
        """The copy of the store as Agents answered."""
        with scoped_session(self._container) as db:
            self._copies.heard(db, answer)

    def _in_store(self) -> ColumnElement[bool]:
        """Whether a Session is in the store (`EnvironmentStore.in_store`)."""
        return self._stores.in_store(self._container.session_uses())

    def _agents(self) -> Agents:
        agents: Agents = self._container.agents()
        return agents

    def _lift(self, update_id: int) -> None:
        """Phase 4: the jobs the update stopped retried, the store opened for
        starts, then `lifted_at`, and once it commits the gate opened; nothing
        more while a stopped turn is still ending."""
        with scoped_session(self._container) as db:
            update = db.get_one(StoreUpdate, update_id, populate_existing=True)
            if update.lifted_at is not None:
                return
            retrying = db.scalars(_retriable(update)).all()
        for job_id in retrying:
            try:
                with scoped_session(self._container) as db:
                    update = _locked(db, update_id)
                    if update.lifted_at is not None:
                        return
                    self._retry(db, update, job_id)
            except InvalidOperationException as refused:
                if refused.cause == TURN_ENDING:
                    logger.info(
                        "The store's update %s: lifts once %s's stopped turn ends",
                        update_id,
                        job_id,
                    )
                    return
                logger.info(
                    "The store's update %s: left %s to a person's Retry: %s",
                    update_id,
                    job_id,
                    refused.message,
                )
        # Before the lift's commit, which releases the starts that it held.
        self._open()
        with scoped_session(self._container) as db:
            update = _locked(db, update_id)
            if update.lifted_at is not None:
                return
            left = [
                db.get_one(Work, job_id)
                for job_id in db.scalars(_retriable(update)).all()
            ]
            # Before any Session's row (the lock order), and as an Item's
            # birth holds them: a notice is placed under each.
            projects = {
                project.id: project
                for project in db.scalars(
                    select(Project)
                    .where(Project.id.in_({job.project_id for job in left}))
                    .order_by(Project.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            }
            handing = [sides(db, project_id) for project_id in projects]
            update.lifted_at = datetime.now(UTC)
            # A job left to a person's Retry is in flight no more from this
            # commit on, and its pass's documents are the person's (DB 296),
            # handed at the lift; a pass so left is at its end, which places
            # the debrief's notice of the run it followed (DB 609).
            for before in handing:
                hand_over(db, before, update.lifted_at)
            records = self._container.record_service()
            for job in left:
                records.debrief_notice_after_pass(projects[job.project_id], job)
            bus = self._container.engine_bus()
            for project_id in projects:
                bus.emit(ProjectChanged(project_id))
            after_commit(self._lifted)
            logger.info("The store's update %s: lifted", update_id)

    def _retry(self, db: Session, update: StoreUpdate, job_id: uuid.UUID) -> None:
        """Under the update's lock, while the job is one to retry still: a
        person's Retry of it, by Pilot (DB 278).

        Raises:
            InvalidOperationException: The Retry refused, its stopped turn
                still ending among the refusals; what it wrote before its
                refusal, and the events it queued, are the caller's to roll
                back
        """
        if (
            db.scalars(_retriable(update).where(AgentSession.id == job_id)).first()
            is None
        ):
            return
        pilot = db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()
        self._container.job_service().retry(job_id, pilot)
        logger.info("The store's update %s: retried %s", update.id, job_id)

    def _lifted(self) -> None:
        self._starts.release_held()
        self._starts.send_nudges()
        with self._lock:
            self._told = None
        self._container.condition_service().tell()

    def _turned(self, update_id: int | None) -> None:
        """The gate asked again and the conditions told when the unlifted
        update is not the one this process last told of: a held job's or
        Chat's reason may have moved, and its Hold turns with it (DB 362).
        The tick calls it once it commits: the conditions read on a session
        of their own, which the tick's connection, held until then, would
        wait for beside it."""
        with self._lock:
            if update_id == self._told:
                return
            self._told = update_id
        self._starts.release_held()
        self._container.condition_service().tell()


def _phase(update: StoreUpdate) -> _Phase:
    """The update's next phase, from its row; a `restart` stops nothing."""
    if update.lift_requested_at is not None:
        return _Phase.LIFT
    if update.stopped_at is None and update.act_code is not StoreUpdateAct.RESTART:
        return _Phase.STOP
    if update.acted_at is None:
        return _Phase.ACT
    if update.reconciled_at is None:
        return _Phase.RECONCILE
    return _Phase.LIFT


def _stopping(update: StoreUpdate) -> bool:
    return (
        update.lifted_at is None
        and update.lift_requested_at is None
        and update.stopped_at is None
    )


def _acting(update: StoreUpdate) -> bool:
    return (
        update.lifted_at is None
        and update.lift_requested_at is None
        and (update.stopped_at is not None or update.act_code is StoreUpdateAct.RESTART)
        and update.acted_at is None
    )


def _locked(db: Session, update_id: int) -> StoreUpdate:
    """The update's row, locked and read afresh."""
    return db.scalars(
        select(StoreUpdate)
        .where(StoreUpdate.id == update_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def _retriable(update: StoreUpdate) -> Select[uuid.UUID]:
    """The jobs the update stopped whose item is open and which no Work
    retries, in the order they were made (DB 281)."""
    return (
        select(AgentSession.id)
        .join(Item, Item.id == AgentSession.id)
        .join(Work, Work.id == AgentSession.id)
        .where(stopped_by(update), Item.done_at.is_(None), Work.retried_by_id.is_(None))
        .order_by(AgentSession.created_at, AgentSession.id)
    )


def _turns_ending(since: datetime, in_store: ColumnElement[bool]) -> Exists:
    """Whether a Session in the store, `in_store` (`EnvironmentStore.in_store`),
    stopped since `since` has its turn still in flight, which its relay ends
    at the interrupt's result."""
    return exists().where(
        in_store,
        AgentSession.state_code == SessionState.STOPPED,
        AgentSession.stopped_at >= since,
        AgentSession.turns > 0,
        AgentSession.turn_ended_at.is_(None),
    )
