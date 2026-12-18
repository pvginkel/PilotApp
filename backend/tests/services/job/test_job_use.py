"""A job's start: the setup's in the store (TD §4.2; F50, F59), a project's jobs one at a time in
the order their triggers came, the release that lets the earliest held one go on (F59, F59.2,
F141.4; V11, V23), and the hold while a Store Update is unlifted (design 5 D3; F144.2; DB 282)."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.views import utc_time
from app.models import Item, Project, User, Work
from app.models.reference import HoldKind, ProjectState, SessionState, TransitionKind
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.supervisor import LoopHandle
from app.services.timeline_status import work_status
from tests.services.job.support import (
    AT,
    FOLDER,
    LATER,
    OPERATION,
    PAUSED_AT,
    RESUMED_AT,
    _brief,
    _committed_opened,
    _ended,
    _holds,
    _in,
    _item_done,
    _jobs,
    _read,
    _release,
    _retry,
    _Sent,
    _setup,
    _transition,
    _waiting_on_a_lock,
)
from tests.support.estimates import ESTIMATES
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.starts import configured_starts
from tests.support.store_updates import hold, lift
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


class TestSetupStart:
    """The setup's start in the store (TD §4.2; F50, F59)."""

    def test_its_session_is_created_once_the_projects_folder_is_on_disk(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        fake: _Sent,
        opened: Project,
        opening: Item,
    ) -> None:
        """`pilot-sync` writes `<slug>/` a moment after Create commits: the
        create refused `422` meanwhile is made again."""
        starts._folder_wait, starts._folder_retry = 2.0, 0.05
        job = _setup(container, starts, opened)
        brief = _brief(container, job).message

        def folder_written() -> None:
            fake.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")

        def refused_once() -> None:
            fake.during_create = folder_written

        fake.during_create = refused_once

        starts.run(job.id, LoopHandle(f"start:{job.id}"))

        job = session.get_one(models.Session, job.id, populate_existing=True)
        assert (job.environment_id, job.state_code) == (
            STORE_ENVIRONMENT_ID,
            SessionState.RUNNING,
        )
        assert job.controller_session is not None
        assert (
            fake.calls.count(
                f"POST /environments/{STORE_ENVIRONMENT_ID}/sessions/headless"
            )
            == 2
        )
        assert fake.sent == [brief]

    def test_its_create_runs_on_the_five_minute_prompt_cache(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Sent,
        opened: Project,
        opening: Item,
    ) -> None:
        """A job of a trigger but a wait's starts on the 5-minute prompt
        cache (P-191)."""
        fake.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")
        job = _setup(container, starts, opened)

        starts.run(job.id, LoopHandle(f"start:{job.id}"))

        (body,) = fake.create_bodies
        assert body["env"][:3] == [
            f"PILOT_PROJECT={FOLDER}",
            f"PILOT_SESSION={job.id}",
            "CLAUDE_CODE_PROMPT_CACHE_TTL=5m",
        ]


class TestQueue:
    """A project's jobs one at a time, the chat beside them, in the order
    their triggers came (F59.2; design 3 §5.1; V23)."""

    @pytest.mark.parametrize("state", [SessionState.STARTING, SessionState.RUNNING])
    def test_a_job_waits_its_turn_while_another_of_its_project_starts_or_runs(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        state: SessionState,
    ) -> None:
        first = _setup(container, starts, opened)
        _in(session, first, state)

        second = _setup(container, starts, opened, LATER)

        assert second.state_code is SessionState.HELD
        assert (second.turns, second.turn_started_at) == (0, None)
        assert starts.held(session, second) == Held(HeldReason.QUEUE)
        status = work_status(
            session,
            [second.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[second.id]
        assert (status.held_reason, status.held_running) == (HeldReason.QUEUE, None)

    @pytest.mark.usefixtures("placing")
    def test_a_job_held_before_it_holds_it_up_and_one_after_it_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        first = _item_done(session, container, opened, person)
        second = _item_done(session, container, opened, person)

        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert starts.held(session, first) is None
        assert starts.held(session, second) == Held(HeldReason.QUEUE)

    @pytest.mark.parametrize(
        "state", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_a_job_done_stopped_or_failed_holds_up_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        state: SessionState,
    ) -> None:
        first = _setup(container, starts, opened)
        _in(session, first, state)

        second = _setup(container, starts, opened, LATER)

        assert second.state_code is SessionState.STARTING
        assert _brief(container, second).started_at == LATER

    def test_its_chat_and_another_projects_job_hold_up_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        session.add(
            models.Session(
                project_id=opened.id,
                kind_code="chat",
                cwd=STORE_REPO,
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
        )
        site = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="site",
            name="Site",
        )
        session.add(site)
        session.flush()
        container.document_service().bear_opening(
            site, "Ada Example started this project", person, "A site?"
        )
        _in(session, _setup(container, starts, site), SessionState.RUNNING)

        job = _setup(container, starts, opened, LATER)

        assert job.state_code is SessionState.STARTING

    @pytest.mark.usefixtures("placing")
    def test_the_pause_and_the_outage_come_before_the_queue(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        _setup(container, starts, opened)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        controller_outage.call_unanswered()
        second = _item_done(session, container, opened, person)

        assert starts.held(session, second) == Held(HeldReason.PAUSED)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        assert starts.held(session, second) == Held(HeldReason.CONTROLLER_UNREACHABLE)
        controller_outage.probe_answered()
        assert starts.held(session, second) == Held(HeldReason.QUEUE)


class TestQueueRelease:
    """The release lets a project's earliest held job go on, its brief
    composed then from the record as it stands (F59, F59.2, F141.4; V11,
    V23)."""

    def test_a_job_behind_another_is_held_by_the_queue_until_it_is_briefed(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        """DB 360, 362: its wait behind the first job is one Hold, ended the
        moment the release lets it go and briefs it."""
        first = _setup(container, starts, opened)
        _in(session, first, SessionState.RUNNING)

        second = _setup(container, starts, opened, LATER)

        assert _holds(session, first) == []
        (queued,) = _holds(session, second)
        assert (queued.kind_code, queued.ended_at) == (HoldKind.QUEUE, None)

        _release(starts)

        assert _read(session, second).state_code is SessionState.HELD
        assert _holds(session, second) == [queued]
        assert queued.ended_at is None

        _in(session, first, SessionState.IDLE)
        _release(starts)

        second = _read(session, second)
        assert second.state_code is SessionState.STARTING
        assert _holds(session, second) == [queued]
        assert queued.ended_at == _brief(container, second).started_at

    @pytest.mark.usefixtures("placing")
    def test_released_only_the_earliest_job_goes_on_whatever_the_loops_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        """The release visits held Sessions in `created_at` order; the queue's
        is the timeline's, the order the jobs were placed in."""
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        first = _item_done(session, container, opened, person)
        second = _item_done(session, container, opened, person)
        second.created_at = first.created_at - timedelta(minutes=1)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        _release(starts)

        first, second = _read(session, first), _read(session, second)
        assert (first.state_code, second.state_code) == (
            SessionState.STARTING,
            SessionState.HELD,
        )
        assert starts.held(session, second) == Held(HeldReason.QUEUE)
        assert second.turns == 0
        assert first.turns == 1

    @pytest.mark.usefixtures("placing")
    def test_a_job_triggered_while_paused_is_briefed_at_the_resume_with_the_pause(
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
        job = _item_done(session, container, opened, person)
        resumed_at = datetime.now(UTC)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed_at)

        _release(starts)

        job = _read(session, job)
        assert job.state_code is SessionState.STARTING
        turn = _brief(container, job)
        assert (job.turns, job.turn_started_at) == (1, turn.started_at)
        assert turn.message == container.brief_service().job(
            opened, session.get_one(Work, job.id), job.created_at, turn.started_at
        )
        assert turn.message.split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\nPaused {utc_time(paused_at)} to"
            f" {utc_time(resumed_at)}: this job's trigger happened while the"
            " project was paused; the record moved on meanwhile."
        )

    def test_when_a_job_ends_the_next_goes_on_briefed_and_switched_as_it_then_is(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        first = _setup(container, starts, opened)
        second = _setup(container, starts, opened, LATER)
        assert session.get_one(Work, second.id).autopilot is False
        opened.autopilot = True
        _in(session, first, SessionState.IDLE)

        _release(starts)

        second = _read(session, second)
        assert second.state_code is SessionState.STARTING
        work = session.get_one(Work, second.id)
        turn = _brief(container, second)
        assert work.autopilot is True
        assert turn.started_at > LATER
        assert turn.message == container.brief_service().job(
            opened, work, LATER, turn.started_at
        )
        assert "Auto pilot: on — the granted column holds" in turn.message

    def test_across_a_restart_the_queue_holds(
        self,
        container: ServiceContainer,
        session: DbSession,
        supervise: Supervise,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        """A fresh process reconciles the cut start and asks the release:
        the job behind it still waits, and goes on once that one ends."""
        first = _setup(container, starts, opened)
        second = _setup(container, starts, opened, LATER)
        restarted = configured_starts(container, supervise, project_max=1)

        restarted._reconcile(session)
        _release(restarted)

        assert (
            _read(session, first).state_code,
            _read(session, second).state_code,
        ) == (
            SessionState.STARTING,
            SessionState.HELD,
        )
        _in(session, first, SessionState.FAILED)
        _release(restarted)
        assert _read(session, second).state_code is SessionState.STARTING

    def test_a_held_jobs_stop_ends_no_turn_it_never_had(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        """Finish and Archive stop a project's jobs, a held one with no brief
        among them (`stop_project`)."""
        _setup(container, starts, opened)
        second = _setup(container, starts, opened, LATER)

        starts.stop_project(session, opened, person, LATER)

        second = _read(session, second)
        assert (second.state_code, second.turns, second.turn_ended_at) == (
            SessionState.STOPPED,
            0,
            None,
        )


class TestQueueAcrossTransactions:
    """A placement and a release reading one project's queue at once start
    one job (F59.2; the lock order; V23)."""

    def test_a_release_waits_for_a_placement_in_flight_and_one_job_starts(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        starts = configured_starts(container, supervise, project_max=1)
        project_id = _committed_opened(container)
        # A job held by the pause, the pause lifted with no release run: the
        # gate is open for it.
        with scoped_session(container) as db:
            project = db.get_one(Project, project_id)
            project.paused = True
            db.flush()
            first = _jobs(container, starts).setup(project, AT, OPERATION).id
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = False
        placed, waited = threading.Event(), threading.Event()

        def place() -> uuid.UUID:
            """A second job's placement, its commit held until the release
            waits for it."""
            with scoped_session(container) as db:
                work = _jobs(container, starts).setup(
                    db.get_one(Project, project_id), LATER, OPERATION
                )
                placed.set()
                assert waited.wait(WAIT_SECONDS)
                return work.id

        def release() -> None:
            with scoped_session(container) as db:
                starts._release_one(db, first)

        with ThreadPoolExecutor(max_workers=2) as pool:
            placing = pool.submit(place)
            assert placed.wait(WAIT_SECONDS)
            releasing = pool.submit(release)
            wait_until(
                lambda: _waiting_on_a_lock(container),
                "the release waits for the placement's project row",
            )
            waited.set()
            second = placing.result(WAIT_SECONDS)
            releasing.result(WAIT_SECONDS)

        with scoped_session(container) as db:
            states = {
                job: db.get_one(models.Session, job).state_code
                for job in (first, second)
            }
        assert states == {first: SessionState.STARTING, second: SessionState.HELD}


class TestUnderTheStoresUpdate:
    """While a Store Update is unlifted a job's placement and a person's
    Retry are held at the gate, briefed once the lift lets them go (design 5
    D3; F144.2; DB 282)."""

    def test_a_job_placed_under_it_is_held_unbriefed_until_the_lift(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        update = hold(session)

        job = _setup(container, starts, opened)

        assert job.state_code is SessionState.HELD
        assert (job.turns, job.turn_started_at) == (0, None)
        assert starts.held(session, job) == Held(HeldReason.STORE_UPDATE)
        status = work_status(
            session,
            [job.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[job.id]
        assert status.held_reason is HeldReason.STORE_UPDATE
        _release(starts)
        assert _read(session, job).state_code is SessionState.HELD

        lift(session, update)
        _release(starts)

        job = _read(session, job)
        assert (job.state_code, job.turns) == (SessionState.STARTING, 1)

    def test_a_persons_retry_under_it_is_held_until_the_lift(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        failed = _ended(session, container, _setup(container, starts, opened))
        update = hold(session)

        retry = _retry(container, starts, failed)

        assert retry.state_code is SessionState.HELD
        assert starts.held(session, retry) == Held(HeldReason.STORE_UPDATE)
        assert session.get_one(Work, failed.id).retried_by_id == retry.id
        lift(session, update)
        _release(starts)
        assert _read(session, retry).state_code is SessionState.STARTING
