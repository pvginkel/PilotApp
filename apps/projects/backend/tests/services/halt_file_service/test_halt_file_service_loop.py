"""The halt file owed from the rows through an outage and a restart; written again where it is
wanted at every tick, a write lost after its mark among them, and a call the controller keeps
refusing made again until it lands (slice 046 V01, V03). The loops' tests run them on a database
of their own, as the supervisor does."""

import logging
import re
import uuid
from collections.abc import Iterator
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Project, User
from app.models.reference import SessionState, UserKind
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import ControllerProblem, ControllerProblemType
from app.services.halt_file_service import (
    HALT_FILE,
    HALT_FILE_JOB,
    TIMER,
    HaltFileService,
    halt_file_in,
)
from app.services.start_gate import WorkSlots
from app.services.supervisor import TIMER_RUNS_TOTAL
from app.utils import after_commit as after_commit_module
from app.utils.pool_guard import PoolGuard
from tests.services.halt_file_service.support import (
    ENV,
    HALT_LOGGER,
    _environment,
    _file,
    _project,
    _requested,
    _run,
    _service,
    _settle,
    _usage,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import (
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

SUPERVISOR_LOGGER = "app.services.supervisor"


class TestHaltFileServiceOwed:
    def test_owed_are_the_environments_whose_column_is_not_what_is_wanted(
        self,
        session: DbSession,
        halt_files: HaltFileService,
        fake_controller: ServedFakeController,
        person: User,
    ) -> None:
        paused = _project(session, person, paused=True)
        # Wanted and unset: a write owed.
        _environment(session, fake_controller, "env-a")
        _run(session, paused, "env-a")
        # Wanted and set: nothing.
        _environment(session, fake_controller, "env-b", requested=True)
        _run(session, paused, "env-b")
        # Set and no longer wanted: a delete owed.
        _environment(session, fake_controller, "env-c", requested=True)
        _run(session, paused, "env-c", state=SessionState.IDLE)
        # Neither: nothing.
        _environment(session, fake_controller, "env-d")
        _run(session, _project(session, person), "env-d")

        assert halt_files.owed(session) == ["env-a", "env-c"]

    def test_a_cooperative_halt_owes_a_write_wherever_a_work_item_runs(
        self,
        session: DbSession,
        halt_files: HaltFileService,
        fake_controller: ServedFakeController,
        person: User,
    ) -> None:
        project = _project(session, person)
        _environment(session, fake_controller, "env-a")
        _run(session, project, "env-a")
        _environment(session, fake_controller, "env-b")
        _run(session, project, "env-b")
        _usage(session, week=0.1, five_hour=0.8)

        assert halt_files.owed(session) == ["env-a", "env-b"]


class TestHaltFileServiceRequest:
    def test_a_work_items_runs_end_sweeps_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        supervise: Supervise,
        fake_controller: ServedFakeController,
        person: User,
    ) -> None:
        slots = WorkSlots(work_max=3, project_max=3)
        halt_files, _ = _service(container, supervise, slots=slots)
        _environment(session, fake_controller)
        run = _run(session, _project(session, person))
        run.state_code = SessionState.IDLE

        slots.left(
            run,
            SessionState.RUNNING,
            container.session_uses().of(run).gate(session, run),
        )

        assert halt_files.request in after_commit_module._callbacks.get()


class TestHaltFileServiceNudges:
    """A run halted at its turn's end is nudged once the halt file is gone
    from its environment (D379), so its delete asks for the nudges."""

    @pytest.mark.parametrize(
        ("state", "asks"), [(SessionState.IDLE, 1), (SessionState.RUNNING, 0)]
    )
    def test_the_files_delete_asks_for_the_nudges_and_its_write_does_not(
        self,
        session: DbSession,
        container: ServiceContainer,
        halt_files: HaltFileService,
        fake_controller: ServedFakeController,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
        state: SessionState,
        asks: int,
    ) -> None:
        _environment(session, fake_controller, requested=True)
        _run(session, _project(session, person, paused=True), state=state)
        asked: list[bytes | None] = []
        monkeypatch.setattr(
            container.session_start_service(),
            "send_nudges",
            lambda: asked.append(_file(fake_controller)),
        )

        _settle(halt_files)

        assert asked == [None] * asks
        assert (_requested(session) is None) is bool(asks)

    def test_the_file_may_be_there_while_the_column_is_set(
        self, session: DbSession, fake_controller: ServedFakeController
    ) -> None:
        _environment(session, fake_controller, "env-a", requested=True)
        _environment(session, fake_controller, "env-b")

        assert [
            session.scalar(select(halt_file_in(env_id)))
            for env_id in ("env-a", "env-b", "env-gone", None)
        ] == [True, False, False, False]


# -- The loops, on a database of their own -----------------------------------


def _committed_rows(
    committed_app: Flask, fake: ServedFakeController, *, requested: bool = False
) -> tuple[uuid.UUID, uuid.UUID]:
    """A project and its work item running in the environment: the
    project's id and the run's."""
    with scoped_session(committed_app.container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        _environment(db, fake, requested=requested)
        project = _project(db, person)
        return project.id, _run(db, project).id


def _committed_requested(container: ServiceContainer) -> datetime | None:
    with scoped_session(container) as db:
        return _requested(db)


class TestHaltFileServiceLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, HALT_LOGGER) as waiter:
            yield waiter

    def test_a_request_writes_the_file_and_the_next_deletes_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id, _ = _committed_rows(committed_app, fake_controller)
        # The timer's first tick at startup finds nothing owed, and no other
        # comes: the requests alone write and delete.
        halt_files, coordinator = _service(container, supervise, tick=60)
        coordinator.fire_startup()

        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        halt_files.request()
        loop_log.wait_for(f"Wrote the halt file into environment {ENV}")
        written = _file(fake_controller)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = False
        halt_files.request()
        loop_log.wait_for(f"Deleted the halt file from environment {ENV}")
        wait_until(lambda: _committed_requested(container) is None, "the delete taken")

        assert written == b""
        assert _file(fake_controller) is None

    def test_a_delete_owed_waits_the_outage_out(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        _, run_id = _committed_rows(committed_app, fake_controller, requested=True)
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).state_code = SessionState.IDLE
        halt_files, coordinator = _service(container, supervise, tick=60)
        fake_controller.outage()
        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop {HALT_FILE_JOB}:{ENV} raised; restarting in .*", 2)
        assert _committed_requested(container) is not None
        fake_controller.outage(on=False)
        loop_log.wait_for(f"Deleted the halt file from environment {ENV}")
        wait_until(lambda: _committed_requested(container) is None, "the delete taken")

        assert _file(fake_controller) is None

    def test_a_write_that_first_meets_an_unanswered_controller_holds_one_connection(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        pool_guard: PoolGuard,
    ) -> None:
        container = committed_app.container
        project_id, _ = _committed_rows(committed_app, fake_controller)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        # The gold bar's conditions hear the outage, as at a running app's
        # start.
        container.condition_service()
        halt_files, _ = _service(container, supervise)
        fake_controller.outage()

        with pytest.raises(ExternalServiceException):
            # The mark commits; the write, under the Environment's row, turns
            # the outage on.
            _settle(halt_files)

        assert container.controller_outage().holds
        assert pool_guard.drain() == []

    def test_startup_deletes_a_file_owed_from_the_rows(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        # The file written, and the process gone before the work item's
        # turn ended.
        _, run_id = _committed_rows(committed_app, fake_controller, requested=True)
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).state_code = SessionState.IDLE
        _, coordinator = _service(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(f"Deleted the halt file from environment {ENV}")
        wait_until(lambda: _committed_requested(container) is None, "the delete taken")
        assert _file(fake_controller) is None

    def test_startup_writes_a_file_wanted_where_the_column_is_set(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        # The column set, and the process gone before its write went out.
        project_id, _ = _committed_rows(committed_app, fake_controller, requested=True)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        fake_controller.remove_file(ENV, HALT_FILE)
        _, coordinator = _service(container, supervise, tick=60)

        coordinator.fire_startup()

        loop_log.wait_for(f"Wrote the halt file into environment {ENV}")
        assert _file(fake_controller) == b""
        assert _committed_requested(container) is not None

    def test_a_write_the_old_pod_marked_after_the_new_pods_startup_lands_at_its_next_tick(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        # A pod deleted outside a roll, the new one beside it while it still
        # serves (`docs/jobs.md`; slice 028 P6's review r2, F3).
        container = committed_app.container
        project_id, _ = _committed_rows(committed_app, fake_controller)
        ticks = metric_value(TIMER_RUNS_TOTAL, timer=TIMER, outcome="ok")
        new, new_coordinator = _service(container, supervise, tick=60)
        new_coordinator.fire_startup()
        # The sweep runs once the new pod's reconcile has, and its first tick
        # comes at once: both before the old pod's mark.
        new.request()
        loop_log.wait_for(f"Loop {HALT_FILE_JOB} ended")
        wait_until(
            lambda: metric_value(TIMER_RUNS_TOTAL, timer=TIMER, outcome="ok") > ticks,
            "the new pod's first tick",
        )
        old, _ = _service(container, supervise, tick=60)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        fake_controller.outage()
        with pytest.raises(ExternalServiceException):
            # The old pod marks, its write fails, and its drain ends the loop.
            _settle(old)
        marked = _committed_requested(container)
        fake_controller.outage(on=False)

        with scoped_session(container) as db:
            # The new pod's next tick.
            new.run_timer(db)

        loop_log.wait_for(f"Wrote the halt file into environment {ENV}")
        assert marked is not None
        assert _file(fake_controller) == b""
        assert _committed_requested(container) == marked

    def test_a_rewrite_at_a_tick_logs_below_info_and_the_first_write_at_info(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """P-354: the first write to land after a mark logs at INFO, and the
        loop that makes it; the timer's writes after it, the loop's start and
        end and the write, at DEBUG."""
        container = committed_app.container
        project_id, _ = _committed_rows(committed_app, fake_controller)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        service, coordinator = _service(container, supervise, tick=60)
        ended = f"Loop {HALT_FILE_JOB}:{ENV} ended"
        wrote = f"Wrote the halt file into environment {ENV}"
        with listening(SUPERVISOR_LOGGER, HALT_LOGGER) as everything:
            everything.setLevel(logging.DEBUG)
            for name in (SUPERVISOR_LOGGER, HALT_LOGGER):
                logging.getLogger(name).setLevel(logging.DEBUG)
            coordinator.fire_startup()
            everything.wait_for(ended)
            with scoped_session(container) as db:
                service.run_timer(db)
            everything.wait_for(ended, 2)

        levels = {
            message: [
                record.levelno
                for record in everything.records
                if record.getMessage() == message
            ]
            for message in (f"Loop {HALT_FILE_JOB}:{ENV} started", ended, wrote)
        }
        for message, seen in levels.items():
            assert len(seen) >= 2, message
            assert seen[0] == logging.INFO, message
            assert set(seen[1:]) == {logging.DEBUG}, message

    @pytest.mark.parametrize("wanted", [True, False], ids=["write", "delete"])
    def test_a_call_the_controller_keeps_refusing_is_made_again_until_it_lands(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        loop_log: LogWaiter,
        wanted: bool,
    ) -> None:
        container = committed_app.container
        project_id, run_id = _committed_rows(
            committed_app, fake_controller, requested=not wanted
        )
        with scoped_session(container) as db:
            if wanted:
                db.get_one(Project, project_id).paused = True
            else:
                db.get_one(models.Session, run_id).state_code = SessionState.IDLE
        # The controller's own work on the tree refuses every file call.
        fake_controller.set_status(ENV, "starting")
        _, coordinator = _service(container, supervise, tick=60)

        coordinator.fire_startup()

        refused = rf"Loop {HALT_FILE_JOB}:{ENV} raised; restarting in .*"
        loop_log.wait_for(refused, 3)
        fake_controller.set_status(ENV, "running")
        done = "Wrote the halt file into" if wanted else "Deleted the halt file from"
        loop_log.wait_for(f"{done} environment {ENV}")

        # Each refusal is in the server's log, with the controller's answer.
        failures = [
            record.exc_info[1]
            for record in loop_log.records
            if re.fullmatch(refused, record.getMessage()) and record.exc_info
        ]
        assert len(failures) >= 3
        assert all(
            isinstance(failure, ControllerProblem)
            and failure.problem_type is ControllerProblemType.CONFLICT
            for failure in failures
        )
        assert _file(fake_controller) == (b"" if wanted else None)
        if not wanted:
            wait_until(
                lambda: _committed_requested(container) is None, "the delete taken"
            )
