"""A project's jobs under its pause (F141.4, F59): the pause lets Pilot's read of a document that a
worker's run registered go on, a Retry of it included, past the jobs it holds, its brief saying the
pause; the job after a run that registered none waits for the resume; and across the resume the
project's jobs run one at a time still (F59.2)."""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.views import utc_time
from app.models import ClarificationRun, Item, Project, User
from app.models.reference import SessionState, TransitionKind
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.timeline_status import work_status
from tests.services.job.support import (
    LATER,
    PAUSED_AT,
    RESUMED_AT,
    _after,
    _brief,
    _committed_opened,
    _ended,
    _holds,
    _in,
    _item_done,
    _read,
    _release,
    _retry,
    _setup,
    _transition,
    _waiting_on_a_lock,
    _worker_run,
)
from tests.services.session_start.support import _usage
from tests.support.estimates import ESTIMATES
from tests.support.starts import configured_starts
from tests.support.store_updates import hold, lift
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")

STANDING = (
    "The project is paused since {since}: anything you start is held until it resumes"
    " — say so."
)
"""The brief's line on the pause that stands, as a chat's brief has it."""

QUEUED = Held(HeldReason.QUEUE)


def _after_run(
    container: ServiceContainer,
    starts: SessionStartService,
    project: Project,
    *,
    files: int = 1,
) -> models.Session:
    """The job after a worker's turn whose run registered `files` documents,
    placed as the project then is."""
    db = container.db_session()
    run, _ = _worker_run(db, container, project, files)
    job = _after(container, starts, project, run)
    assert job is not None
    return job


def _after_clarifying(
    container: ServiceContainer,
    starts: SessionStartService,
    project: Project,
    asking: models.Session,
    *,
    files: int,
) -> models.Session:
    """The job after the turn of the clarification run of the read `asking`,
    which registered `files` documents."""
    db = container.db_session()
    clarifying, _ = _worker_run(db, container, project, files)
    db.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
    db.flush()
    job = _after(container, starts, project, clarifying)
    assert job is not None
    return job


def _reason(
    container: ServiceContainer, starts: SessionStartService, job: models.Session
) -> HeldReason | None:
    """Why the job's line says the gate holds it."""
    return work_status(
        container.db_session(),
        [job.id],
        unreachable=False,
        halts=starts._halts,
        slots=starts._slots,
        estimates=ESTIMATES,
        uses=container.session_uses(),
    )[job.id].held_reason


@pytest.fixture
def paused(session: DbSession, opened: Project, opening: Item, person: User) -> Project:
    """`opened`, paused by a person at `PAUSED_AT`."""
    _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
    return opened


class TestTheReadGoesOn:
    """What a run that registered a document leaves to Pilot, its read, runs
    under the pause (F141.4)."""

    def test_at_its_placement_its_brief_saying_the_pause_that_stands(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
    ) -> None:
        job = _after_run(container, starts, paused)

        assert (job.state_code, job.turns) == (SessionState.STARTING, 1)
        assert starts.held(session, job) is None
        assert _reason(container, starts, job) is None
        assert _holds(session, job) == []
        assert _brief(container, job).message.split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{STANDING.format(since=utc_time(PAUSED_AT))}"
        )

    def test_a_persons_retry_of_it_goes_on_too(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
    ) -> None:
        failed = _ended(session, container, _after_run(container, starts, paused))

        retry = _retry(container, starts, failed)

        assert retry.state_code is SessionState.STARTING
        assert STANDING.format(since=utc_time(PAUSED_AT)) in (
            _brief(container, retry).message
        )

    def test_a_document_a_clarification_run_registered_is_read_as_any(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
    ) -> None:
        """Its first turn asks it to register nothing; one it registers all
        the same is no less the person's to have."""
        read = _after_run(container, starts, paused)
        _in(session, read, SessionState.IDLE)

        job = _after_clarifying(container, starts, paused, read, files=1)

        assert job.state_code is SessionState.STARTING
        brief = _brief(container, job).message
        assert "Pilot's brief · the writer answered · " in brief
        assert STANDING.format(since=utc_time(PAUSED_AT)) in brief

    def test_the_other_reasons_hold_it_still_its_line_saying_which(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        update = hold(session)
        controller_outage.call_unanswered()

        job = _after_run(container, starts, paused)

        assert job.state_code is SessionState.HELD
        assert _reason(container, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        assert starts.held(session, job) == Held(HeldReason.CONTROLLER_UNREACHABLE)
        controller_outage.probe_answered()
        _release(starts)
        assert _read(session, job).state_code is SessionState.STARTING

    def test_briefed_under_a_later_pause_it_names_the_one_its_trigger_came_in_too(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        """Held by the store's update across a resume and the next pause."""
        first_paused = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, first_paused)
        update = hold(session)
        job = _after_run(container, starts, opened)
        resumed = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed)
        paused_again = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, paused_again)
        lift(session, update)

        _release(starts)

        lines = _brief(container, _read(session, job)).message.split("\n\n")[2]
        assert lines.splitlines()[1:] == [
            STANDING.format(since=utc_time(paused_again)),
            f"Paused {utc_time(first_paused)} to {utc_time(resumed)}: this job's"
            " trigger happened while the project was paused; the record moved on"
            " meanwhile.",
        ]


class TestWhatWaitsForTheResume:
    def test_the_job_after_a_run_that_registered_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        paused_at = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, paused_at)

        job = _after_run(container, starts, opened, files=0)

        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert _reason(container, starts, job) is HeldReason.PAUSED
        _release(starts)
        assert _read(session, job).state_code is SessionState.HELD

        resumed_at = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed_at)
        _release(starts)

        job = _read(session, job)
        assert job.state_code is SessionState.STARTING
        lines = _brief(container, job).message.split("\n\n")[2].splitlines()[1:]
        assert lines == [
            f"Paused {utc_time(paused_at)} to {utc_time(resumed_at)}: this job's"
            " trigger happened while the project was paused; the record moved on"
            " meanwhile."
        ]

    def test_the_job_after_the_writers_answer(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
    ) -> None:
        """A clarification run registers nothing."""
        read = _after_run(container, starts, paused)
        _in(session, read, SessionState.IDLE)

        job = _after_clarifying(container, starts, paused, read, files=0)

        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert _reason(container, starts, job) is HeldReason.PAUSED


@pytest.mark.usefixtures("placing")
class TestTheQueue:
    """A job the pause holds is before none it lets through, and a project's
    jobs run one at a time still, in their order once nothing is paused
    (F59.2)."""

    @pytest.mark.parametrize("state", [SessionState.STARTING, SessionState.RUNNING])
    def test_a_read_goes_past_a_job_the_pause_holds_which_waits_for_its_end_after_the_resume(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
        person: User,
        state: SessionState,
    ) -> None:
        closed = _item_done(session, container, paused, person)
        after_none = _after_run(container, starts, paused, files=0)

        read = _after_run(container, starts, paused)

        assert read.state_code is SessionState.STARTING
        assert [_reason(container, starts, job) for job in (closed, after_none)] == [
            HeldReason.PAUSED,
            HeldReason.PAUSED,
        ]

        _in(session, read, state)
        _transition(session, paused, person, TransitionKind.RESUMED, RESUMED_AT)
        _release(starts)

        assert starts.held(session, _read(session, closed)) == QUEUED
        assert starts.held(session, _read(session, after_none)) == QUEUED

        _in(session, read, SessionState.IDLE)
        _release(starts)

        assert _read(session, closed).state_code is SessionState.STARTING
        assert starts.held(session, _read(session, after_none)) == QUEUED

    def test_a_read_held_at_the_resume_takes_its_place_in_the_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
        person: User,
    ) -> None:
        closed = _item_done(session, container, paused, person)
        update = hold(session)
        read = _after_run(container, starts, paused)
        _transition(session, paused, person, TransitionKind.RESUMED, RESUMED_AT)
        lift(session, update)

        _release(starts)

        assert _read(session, closed).state_code is SessionState.STARTING
        assert starts.held(session, _read(session, read)) == QUEUED

    def test_reads_go_on_one_at_a_time_in_their_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        paused: Project,
        person: User,
    ) -> None:
        first = _after_run(container, starts, paused)
        second = _after_run(container, starts, paused)
        _item_done(session, container, paused, person)
        third = _after_run(container, starts, paused)
        assert [_reason(container, starts, job) for job in (second, third)] == [
            HeldReason.QUEUE,
            HeldReason.QUEUE,
        ]

        _in(session, first, SessionState.IDLE)
        _release(starts)

        assert _read(session, second).state_code is SessionState.STARTING
        assert starts.held(session, _read(session, third)) == QUEUED

        _in(session, second, SessionState.IDLE)
        _release(starts)

        assert _read(session, third).state_code is SessionState.STARTING

    def test_a_job_that_ran_before_the_pause_ends_before_a_read_goes_on(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        running = _item_done(session, container, opened, person)
        _in(session, running, SessionState.RUNNING)
        behind = _item_done(session, container, opened, person)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)

        read = _after_run(container, starts, opened)

        assert starts.held(session, read) == QUEUED
        _in(session, running, SessionState.IDLE)
        _release(starts)
        assert _read(session, read).state_code is SessionState.STARTING
        assert starts.held(session, _read(session, behind)) == Held(HeldReason.PAUSED)


def _at_once(
    container: ServiceContainer,
    first: Callable[[DbSession], None],
    second: Callable[[DbSession], None],
) -> None:
    """`first` in a transaction whose commit waits until `second`, run in
    another beside it, waits for a lock of it; both committed."""
    written, waited = threading.Event(), threading.Event()

    def held_open() -> None:
        with scoped_session(container) as db:
            first(db)
            written.set()
            assert waited.wait(WAIT_SECONDS)

    def beside() -> None:
        with scoped_session(container) as db:
            second(db)

    with ThreadPoolExecutor(max_workers=2) as pool:
        holding = pool.submit(held_open)
        assert written.wait(WAIT_SECONDS)
        waiting = pool.submit(beside)
        try:
            wait_until(
                lambda: _waiting_on_a_lock(container), "the second waits for the first"
            )
        finally:
            waited.set()
        holding.result(WAIT_SECONDS)
        waiting.result(WAIT_SECONDS)


def _states(container: ServiceContainer, *job_ids: uuid.UUID) -> list[SessionState]:
    with scoped_session(container) as db:
        return [db.get_one(models.Session, job_id).state_code for job_id in job_ids]


class TestAcrossTransactions:
    """Two transactions that read one project's queue at once start one job
    (F59.2; the lock order)."""

    def test_a_resume_waits_for_a_read_going_on_and_the_job_before_it_for_its_end(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        starts = configured_starts(container, supervise, project_max=1)
        project_id = _committed_opened(container)

        def turned(db: DbSession, kind: TransitionKind, at: datetime) -> None:
            project = db.get_one(Project, project_id)
            person = db.get_one(User, project.created_by_user_id)
            _transition(db, project, person, kind, at)

        with scoped_session(container) as db:
            turned(db, TransitionKind.PAUSED, PAUSED_AT)
            project = db.get_one(Project, project_id)
            before = _after_run(container, starts, project, files=0).id
            update = hold(db)
            read = _after_run(container, starts, project).id
            lift(db, update)

        _at_once(
            container,
            lambda db: starts._release_one(db, read),
            lambda db: turned(db, TransitionKind.RESUMED, RESUMED_AT),
        )
        with scoped_session(container) as db:
            starts._release_one(db, before)

        assert _states(container, before, read) == [
            SessionState.HELD,
            SessionState.STARTING,
        ]

    @pytest.mark.parametrize("nudge_first", [True, False])
    def test_a_nudge_and_a_release_at_once_start_one_job(
        self, committed_app: Flask, supervise: Supervise, nudge_first: bool
    ) -> None:
        """A job dead at the quota wall is no held one until its nudge goes
        out, which a release beside it reads only once it commits."""
        container = committed_app.container
        starts = configured_starts(container, supervise, project_max=1)
        project_id = _committed_opened(container)
        with scoped_session(container) as db:
            project = db.get_one(Project, project_id)
            _usage(db, week=1.0, five_hour=0.1)
            walled = _ended(db, container, _setup(container, starts, project))
            walled.nudge_owed_at = walled.turn_ended_at
            later = _setup(container, starts, project, LATER)
            _in(db, later, SessionState.HELD)
            nudged, released = walled.id, later.id
        with scoped_session(container) as db:
            _usage(db, week=0.5, five_hour=0.1)

        acts = [
            lambda db: starts._nudge_one(db, nudged),
            lambda db: starts._release_one(db, released),
        ]
        _at_once(container, *(acts if nudge_first else reversed(acts)))

        assert _states(container, nudged, released) == (
            [SessionState.STARTING, SessionState.HELD]
            if nudge_first
            else [SessionState.HELD, SessionState.STARTING]
        )
