"""A project's head's work items: those that run, start or are held, and those stopped or failed that wait on a person, each with its state, whether it is Pilot's own job and its steps done and in total (F94.5, F145.1)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, ProgressStep, Project, User, Work
from app.models.reference import (
    ProgressState,
    SessionState,
    TransitionKind,
    WorkTrigger,
)
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from tests.services.project.support import ADA, NEWCOMER, _make, _run
from tests.support.estimates import listed, timed

pytestmark = pytest.mark.usefixtures("store")

FLEET = AuthContext(subject="subject-fleet", email=None, name=None, roles={"editor"})


"""The `service_user` fixture, calling with its client's token."""


def _job(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
) -> models.Session:
    """A job of Pilot's in `state`, with its work item."""
    run = _run(container, session, project, environment, state, kind="job")
    container.record_service().place_work(
        project, run, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
    )
    return run


def _steps(session: DbSession, work_id: uuid.UUID, *states: ProgressState) -> None:
    """The Work's list, a step in each of `states`, in order."""
    now = datetime.now(UTC)
    session.add_all(
        ProgressStep(
            work_id=work_id,
            code=f"step-{position}",
            label=f"Step {position}",
            position=position,
            state_code=state,
            started_at=None if state is ProgressState.PENDING else now,
            ended_at=now if state is ProgressState.DONE else None,
        )
        for position, state in enumerate(states, start=1)
    )
    session.flush()


def _close(session: DbSession, run: models.Session) -> None:
    item = session.get_one(Item, run.id)
    item.done_at, item.done_cause_code = datetime.now(UTC), "cancelled"
    session.flush()


@pytest.mark.usefixtures("person")
class TestRunningWork:
    def test_each_carries_its_state_whether_it_is_a_job_and_its_steps(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        job = _job(container, session, made, environment, SessionState.HELD)
        starting = _run(container, session, made, environment, SessionState.STARTING)
        _steps(
            session,
            run.id,
            ProgressState.DONE,
            ProgressState.DONE,
            ProgressState.ACTIVE,
            ProgressState.PENDING,
            ProgressState.PENDING,
        )

        head = container.project_service().head(ADA, made.id)

        assert [
            (
                work.id,
                work.state,
                work.pilots_own,
                work.in_progress,
                work.steps_done,
                work.steps_total,
            )
            for work in head.running_work
        ] == [
            (run.id, SessionState.RUNNING, False, ("Step 3",), 2, 5),
            (job.id, SessionState.HELD, True, (), 0, 0),
            (starting.id, SessionState.STARTING, False, (), 0, 0),
        ]
        assert head.stopped_work == ()

    def test_a_run_whose_every_step_is_done_reads_all_of_them_done(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        _steps(session, run.id, ProgressState.DONE, ProgressState.DONE)

        [work] = container.project_service().head(ADA, made.id).running_work

        assert (work.in_progress, work.steps_done, work.steps_total) == ((), 2, 2)


@pytest.mark.usefixtures("person")
class TestStoppedWork:
    def test_the_stopped_and_failed_work_items_in_timeline_order(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        running = _run(container, session, made, environment, SessionState.RUNNING)
        stopped = _run(container, session, made, environment, SessionState.STOPPED)
        _run(container, session, made, environment, SessionState.IDLE)
        failed_job = _job(container, session, made, environment, SessionState.FAILED)
        failed = _run(container, session, made, environment, SessionState.FAILED)
        _steps(session, stopped.id, ProgressState.DONE, ProgressState.ACTIVE)

        head = container.project_service().head(ADA, made.id)

        assert [work.id for work in head.running_work] == [running.id]
        assert [
            (
                work.id,
                work.seq,
                work.title,
                work.environment,
                work.state,
                work.pilots_own,
                work.in_progress,
                work.steps_done,
                work.steps_total,
                work.estimate,
            )
            for work in head.stopped_work
        ] == [
            (
                stopped.id,
                session.get_one(Item, stopped.id).seq,
                "Build the camp",
                environment.name,
                SessionState.STOPPED,
                False,
                ("Step 2",),
                1,
                2,
                None,
            ),
            (
                failed_job.id,
                session.get_one(Item, failed_job.id).seq,
                "Deciding what is next",
                environment.name,
                SessionState.FAILED,
                True,
                (),
                0,
                0,
                None,
            ),
            (
                failed.id,
                session.get_one(Item, failed.id).seq,
                "Build the camp",
                environment.name,
                SessionState.FAILED,
                False,
                (),
                0,
                0,
                None,
            ),
        ]
        # Each still closes unanswered at the Finish, the idle one with them.
        assert head.open_items == 4

    def test_one_whose_nudge_is_owed_waits_on_no_one_and_is_in_neither_list(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        """A usage halt's hard stop: its nudge carries it on (F135.6)."""
        made = _make(container, name="Camp")
        halted = _run(container, session, made, environment, SessionState.STOPPED)
        halted.nudge_owed_at = datetime.now(UTC)
        session.flush()

        head = container.project_service().head(ADA, made.id)

        assert (head.running_work, head.stopped_work) == ((), ())
        assert head.open_items == 1

    def test_a_retried_job_leaves_it(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        """Retry marks the job retried by the job it placed and closes it."""
        made = _make(container, name="Camp")
        failed = _job(container, session, made, environment, SessionState.FAILED)
        retry = _job(container, session, made, environment, SessionState.HELD)
        session.get_one(Work, failed.id).retried_by_id = retry.id
        _close(session, failed)

        head = container.project_service().head(ADA, made.id)

        assert head.stopped_work == ()
        assert [(work.id, work.pilots_own) for work in head.running_work] == [
            (retry.id, True)
        ]

    def test_one_resumed_moves_to_the_running_work(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.STOPPED)
        service = container.project_service()
        assert [work.id for work in service.head(ADA, made.id).stopped_work] == [run.id]

        run.state_code = SessionState.STARTING
        session.flush()

        head = service.head(ADA, made.id)
        assert head.stopped_work == ()
        assert [(work.id, work.state) for work in head.running_work] == [
            (run.id, SessionState.STARTING)
        ]

    def test_one_closed_leaves_it(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.FAILED)
        _close(session, run)

        head = container.project_service().head(ADA, made.id)

        assert (head.stopped_work, head.open_items) == ((), 0)

    def test_a_finished_projects_stopped_work_item_closed_with_it_leaves_it(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.STOPPED)
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        assert session.get_one(Item, run.id).done_at is not None
        assert service.head(ADA, made.id).stopped_work == ()

    def test_it_reads_the_same_to_every_caller(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        service_user: User,
    ) -> None:
        """A work item is for no one: a member, a newcomer with no handle and
        a service user read the one list."""
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.STOPPED)
        service = container.project_service()

        lists = [
            [work.id for work in service.head(caller, made.id).stopped_work]
            for caller in (ADA, NEWCOMER, FLEET)
        ]

        assert lists == [[run.id]] * 3

    def test_no_badge_reads_for_it_and_the_heads_is_the_running_ones(
        self, container: ServiceContainer, session: DbSession, environment: Environment
    ) -> None:
        """A stopped work item's list, its step once running, shows no badge
        and is no part of the head's (F156.8)."""
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        stopped = _run(container, session, made, environment, SessionState.STOPPED)
        timed(session, run.id, "code-writer", 20)
        listed(session, run.id, "code-writer", pending=1)
        listed(session, stopped.id, "code-writer", running=5, pending=4)

        head = container.project_service().head(ADA, made.id)

        [stopped_work] = head.stopped_work
        assert (stopped_work.estimate, stopped_work.in_progress) == (
            None,
            ("The step that runs",),
        )
        assert head.estimate is not None
        assert (head.estimate.work_id, head.estimate.minutes) == (run.id, 20)
