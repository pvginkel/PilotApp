"""The store's update, each phase written once and in order, through two processes at once, a cut and an outage. `TestSequence` runs the job from the row's commit on a database of its own, as the supervisor does, on the fake controller and the fake sidecar."""

import uuid
from datetime import UTC, datetime

import pytest
from flask import Flask

from app import models
from app.database import scoped_session
from app.models import Chat, Project, StoreUpdate, Work
from app.models.reference import SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.session_start_service import SessionStartService
from app.services.store_updater import STORE_UPDATE_JOB
from app.services.supervisor import JOB_RESTARTS_TOTAL, TIMER_RUNS_TOTAL
from tests.services.store_updater.support import (
    OTHER_ENV,
    _brain,
    _built,
    _committed,
    _committed_people,
    _folders,
    _pilot_id,
    _pod,
    _restarts,
    _state,
    _tells,
    _work_item,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, FakeSidecar
from tests.support.locks import lock_waits
from tests.support.supervisor import LogWaiter, Supervise, metric_value, wait_until

pytestmark = pytest.mark.usefixtures("store")


def _in_flight(
    container: ServiceContainer,
    starts: SessionStartService,
    project_id: uuid.UUID,
    kind: str,
) -> uuid.UUID:
    """A Chat's or a job's Session in the store with a turn in flight, its
    relay running."""
    name = (
        container.controller_sessions()
        .create_headless_session(STORE_ENVIRONMENT_ID, HeadlessCreateRequest())
        .name
    )
    with scoped_session(container) as db:
        project = db.get_one(Project, project_id)
        run = _brain(
            container,
            db,
            project,
            kind,
            SessionState.IDLE,
            controller_session=name,
            briefed=False,
        )
        run_id = run.id
        starts._relays.send(db, run_id, "Hi", TurnCause.BRIEF)
    return run_id


def _committed_update(container: ServiceContainer) -> int:
    """The update the command makes."""
    with scoped_session(container):
        return container.store_update_service().make().id


def _reconciled(app: Flask, *, shadow: dict[str, str] | None = None) -> None:
    """The store's sidecar posts its manifest: a fresh one's, with an empty
    tree and shadow, unless `shadow` gives the one it kept."""
    sidecar = FakeSidecar(app.test_client())
    answer = sidecar.post_manifest(dict(shadow or {}), dict(shadow or {}))
    assert answer.status_code == 200


def _phases(update: StoreUpdate) -> list[datetime | None]:
    return [
        update.made_at,
        update.stopped_at,
        update.acted_at,
        update.reconciled_at,
        update.lifted_at,
    ]


class TestSequence:
    def test_an_update_runs_from_its_row_to_its_lift(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, starts, coordinator = _built(container, supervise)
        camp_id, soup_id = _committed_people(container)
        with scoped_session(container) as db:
            work_id = _work_item(db, db.get_one(Project, camp_id)).id
        told = _tells(container)
        coordinator.fire_startup()
        chat_id = _in_flight(container, starts, camp_id, "chat")
        job_id = _in_flight(container, starts, camp_id, "job")

        update_id = _committed_update(container)
        with scoped_session(container) as db:
            # A chat started under the hold, held at the gate (DB 282).
            soup = db.get_one(Project, soup_id)
            held = _brain(container, db, soup, "chat", SessionState.STARTING)
            starts.start_brain(db, held, "start the chat")
            held_id = held.id
        assert _state(container, held_id).state_code == SessionState.HELD
        wait_until(lambda: told == [None], "the conditions told of the hold")

        wait_until(
            lambda: _committed(container, update_id).stopped_at is not None,
            "the store's sessions stopped",
        )
        made = _committed(container, update_id)
        for run_id in (chat_id, job_id):
            stopped = _state(container, run_id)
            assert stopped.state_code == SessionState.STOPPED
            assert stopped.stopped_by_user_id == _pilot_of(container)
            assert stopped.stopped_at is not None
            assert made.made_at <= stopped.stopped_at
            # Its relay recorded the interrupt's result before the stop of
            # the store.
            assert stopped.turn_ended_at is not None
            assert made.stopped_at is not None
            assert stopped.turn_ended_at <= made.stopped_at
        assert _state(container, held_id).state_code == SessionState.HELD
        assert _state(container, work_id).state_code == SessionState.RUNNING

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert committed_fake.environment(OTHER_ENV).resets == 0
        _folders(committed_fake)
        # A sidecar that kept its shadow is the store's before its reset.
        _reconciled(committed_app, shadow={"camp/plan.json": "a" * 64})
        assert _committed(container, update_id).reconciled_at is None
        assert told == [None]

        _reconciled(committed_app)

        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        phases = _phases(_committed(container, update_id))
        assert None not in phases
        assert phases == sorted(phases)
        wait_until(
            lambda: _state(container, held_id).state_code == SessionState.RUNNING,
            "the held chat started",
        )
        # The lift tells at its commit, and so does a tick that read the
        # update on either side of that commit: once more where it read none
        # before the lift's own tell, twice where it read the update and told
        # after it.
        wait_until(lambda: len(told) > 1, "the conditions told of the lift")
        with scoped_session(container) as db:
            assert db.get_one(Chat, chat_id).closed_at is None
            retry_id = db.get_one(Work, job_id).retried_by_id
            assert retry_id is not None
            lifted_at = db.get_one(StoreUpdate, update_id).lifted_at
            assert lifted_at is not None
            assert db.get_one(models.Session, retry_id).created_at < lifted_at
        wait_until(
            lambda: _state(container, retry_id).state_code == SessionState.RUNNING,
            "the stopped job's retry started",
        )
        coordinator.shutdown()

    def test_two_processes_at_once_write_each_phase_once_and_in_order(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
        updater_log: LogWaiter,
    ) -> None:
        """Two backends at once (`docs/jobs.md`), each running the job."""
        container = committed_app.container
        _, starts, first = _built(container, supervise)
        _, _, second = _built(container, supervise)
        camp_id, _ = _committed_people(container)
        first.fire_startup()
        second.fire_startup()
        chat_id = _in_flight(container, starts, camp_id, "chat")
        job_id = _in_flight(container, starts, camp_id, "job")

        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _folders(committed_fake)
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )

        phases = _phases(_committed(container, update_id))
        assert phases == sorted(phases)
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        for written in (
            rf"The store's update {update_id}: stopped \d+ sessions",
            rf"The store's update {update_id}: reset the store {STORE_ENVIRONMENT_ID}",
            rf"The store's update {update_id}: its tree reconciled",
            rf"The store's update {update_id}: lifted",
            rf"The store's update {update_id}: retried {job_id}",
            rf"Session {chat_id} stopped by .*",
        ):
            assert len(updater_log.matching(written)) == 1, written
        assert not updater_log.matching(rf"The store's update {update_id}: left .*")
        first.shutdown()
        second.shutdown()

    def test_a_second_process_waits_for_the_firsts_reset_and_resets_nothing(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """The reset's turn: a second reset would stop the store the first
        one is bringing up."""
        container = committed_app.container
        _, _, first = _built(container, supervise)
        _, _, second = _built(container, supervise)
        _committed_people(container)
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, None)
        first.fire_startup()
        second.fire_startup()

        update_id = _committed_update(container)
        wait_until(
            lambda: (
                committed_fake.environment(STORE_ENVIRONMENT_ID).status == "starting"
            ),
            "one process's reset bringing the store up",
        )
        wait_until(lambda: lock_waits(container) == 1, "the other waiting its turn")
        committed_fake.set_status(STORE_ENVIRONMENT_ID, "running")

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        wait_until(lambda: lock_waits(container) == 0, "the turn taken and left")
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert _committed(container, update_id).error is None
        first.shutdown()
        second.shutdown()

    def test_a_sequence_cut_after_its_stop_resumes_at_startup_and_goes_on_at_the_syncs_commit(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """A crash: the next process takes the row up at STARTUP; its tick is
        30 s, so only the manifest's commit runs the lift within the wait."""
        container = committed_app.container
        _, _, coordinator = _built(container, supervise, tick=30.0)
        _committed_people(container)
        update_id = _committed_update(container)
        stopped_at = datetime.now(UTC)
        with scoped_session(container) as db:
            db.get_one(StoreUpdate, update_id).stopped_at = stopped_at

        coordinator.fire_startup()

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        assert _committed(container, update_id).stopped_at == stopped_at
        coordinator.shutdown()

    def test_an_outage_mid_way_writes_no_error_and_the_sequence_goes_on_once_it_answers(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        restarts = metric_value(JOB_RESTARTS_TOTAL, job=STORE_UPDATE_JOB)
        coordinator.fire_startup()
        committed_fake.outage()

        update_id = _committed_update(container)
        wait_until(
            lambda: (
                metric_value(JOB_RESTARTS_TOTAL, job=STORE_UPDATE_JOB) >= restarts + 2
            ),
            "the reset tried twice",
        )
        waiting = _committed(container, update_id)
        assert waiting.stopped_at is not None
        assert (waiting.acted_at, waiting.error) == (None, None)
        committed_fake.outage(on=False)

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        coordinator.shutdown()

    def test_a_reset_settled_error_stands_as_the_rows_error_until_one_settles_running(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        coordinator.fire_startup()

        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).error is not None,
            "the reset's failure on the row",
        )
        failed = _committed(container, update_id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, "running")

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        assert _committed(container, update_id).error is None
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets >= 2
        coordinator.shutdown()

    def test_a_lift_asked_at_the_reconcile_lifts_with_no_reconcile(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """No sidecar posts its manifest: the command's `--lift`."""
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        ticks = metric_value(TIMER_RUNS_TOTAL, timer=STORE_UPDATE_JOB, outcome="ok")
        coordinator.fire_startup()
        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        wait_until(
            lambda: (
                metric_value(TIMER_RUNS_TOTAL, timer=STORE_UPDATE_JOB, outcome="ok")
                >= ticks + 5
            ),
            "five ticks",
        )
        assert _committed(container, update_id).lifted_at is None

        with scoped_session(container):
            container.store_update_service().request_lift()

        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        assert _committed(container, update_id).reconciled_at is None
        coordinator.shutdown()


class TestRestartSequence:
    def test_a_restart_holds_from_its_row_to_the_sidecars_first_manifest_after_its_act(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """F172.2 and F172.3: the hold "Pilot is updating" while the store
        restarts, its sidecar's manifest before the new pod is up no
        reconcile of the restart's, and the one the restart asks for after
        it, with the shadow the sidecar kept, the lift."""
        container = committed_app.container
        updater, starts, coordinator = _built(container, supervise)
        _, soup_id = _committed_people(container)
        sidecar = FakeSidecar(committed_app.test_client())
        sidecar.connect()
        assert sidecar.shadow
        old = _pod(committed_fake)
        # The new pod stays `starting`, the restart's wait with it.
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, None)
        coordinator.fire_startup()

        with scoped_session(container):
            made = container.store_update_service().make_restart()
            assert made is not None
            update_id = made.id
            updater.made(made)
        wait_until(
            lambda: (
                committed_fake.environment(STORE_ENVIRONMENT_ID).status == "starting"
            ),
            "the store restarting",
        )
        with scoped_session(container) as db:
            codes = [
                c.code for c in container.condition_service().conditions().conditions
            ]
            assert codes == ["store_update"]
            soup = db.get_one(Project, soup_id)
            held = _brain(container, db, soup, "chat", SessionState.STARTING)
            starts.start_brain(db, held, "start the chat")
            held_id = held.id
        assert _state(container, held_id).state_code == SessionState.HELD
        sidecar.reconcile()
        assert _committed(container, update_id).reconciled_at is None

        committed_fake.set_status(STORE_ENVIRONMENT_ID, "running")
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store restarted",
        )
        assert _pod(committed_fake) > old
        _folders(committed_fake)

        def lifted() -> bool:
            sidecar.drain()
            return _committed(container, update_id).lifted_at is not None

        wait_until(lifted, "the sidecar's manifest asked for, and the hold lifted")
        sidecar.close()

        lifted = _committed(container, update_id)
        assert lifted.stopped_at is None
        assert lifted.acted_at is not None and lifted.reconciled_at is not None
        phases = [
            lifted.made_at,
            lifted.acted_at,
            lifted.reconciled_at,
            lifted.lifted_at,
        ]
        assert phases == sorted(phases)
        assert _restarts(committed_fake) != []
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 0
        wait_until(
            lambda: _state(container, held_id).state_code == SessionState.RUNNING,
            "the held chat started",
        )
        coordinator.shutdown()


def _pilot_of(container: ServiceContainer) -> uuid.UUID:
    with scoped_session(container) as db:
        return _pilot_id(db)
