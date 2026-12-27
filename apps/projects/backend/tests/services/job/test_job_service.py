"""Pilot's own background jobs, the setup, the job after a worker's turn and
the job after an item of Pilot's own is closed, one at a time per project,
each briefed as it starts (design 3 §5.1 to §5.3, D2; F14.1, F49, F59, F59.1,
F59.2, F141.4; TD §4.2; DB Work, assertion 167, 243, decision 45; V01, V11,
V12, V23, V29)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException
from app.models import Item, Project, User, Work
from app.models.reference import (
    HoldKind,
    ProjectState,
    SessionState,
    Surface,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.job_service import NEXT_TITLE, SETUP_TITLE
from app.services.session_scope import STORE_REPO, scoped_create
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.timeline_status import work_status
from tests.services.job.support import (
    AT,
    FOLDER,
    LATER,
    OPERATION,
    PAUSED_AT,
    RESUMED_AT,
    _after,
    _brief,
    _closed,
    _holds,
    _in,
    _jobs,
    _pilots,
    _read,
    _release,
    _setup,
    _transition,
    _worker_run,
)
from tests.support.estimates import ESTIMATES
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestSetup:
    """The setup, placed at Create project (F49)."""

    def test_it_places_a_job_of_the_setup_its_work_item_next_on_the_timeline(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        job = _setup(container, starts, opened)

        item = session.get_one(Item, job.id)
        assert (
            item.seq,
            item.kind_code,
            item.title,
            item.created_by_session_id,
            item.plan_task_id,
        ) == (opening.seq + 1, "work", SETUP_TITLE, job.id, None)
        work = session.get_one(Work, job.id)
        assert (
            work.session_kind_code,
            work.trigger_code,
            work.trigger_item_id,
            work.repo,
            work.autopilot,
        ) == ("job", WorkTrigger.SETUP, None, None, False)
        assert (
            job.kind_code,
            job.cwd,
            job.model,
            job.reasoning_effort,
            job.environment_id,
            job.controller_session,
            job.state_code,
            job.turns,
            job.turn_started_at,
            job.created_at,
        ) == (
            "job",
            STORE_REPO,
            "opus",
            "xhigh",
            None,
            None,
            SessionState.STARTING,
            1,
            AT,
            AT,
        )

    def test_going_at_once_its_first_turn_is_the_setups_brief_at_creates_instant(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        job = _setup(container, starts, opened)

        turn = _brief(container, job)
        assert (turn.seq, turn.author_user_id, turn.words, turn.started_at) == (
            1,
            None,
            None,
            AT,
        )
        assert turn.message == container.brief_service().job(
            opened, session.get_one(Work, job.id), AT, AT
        )
        assert turn.cause_code is TurnCause.BRIEF
        assert f"the opening item {opening.id} holds" in turn.message

    def test_its_create_is_boxed_to_the_projects_folder_with_pilot_store(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        job = _setup(container, starts, opened)

        create = scoped_create(session, job, container.session_uses().of(job))
        assert create.surface is Surface.STORE
        assert (
            create.request.cwd,
            create.request.sandbox_read_only_cwd,
            create.request.sandbox_writable_dirs,
            create.request.env,
        ) == (
            STORE_REPO,
            True,
            [FOLDER],
            [
                f"PILOT_PROJECT={FOLDER}",
                f"PILOT_SESSION={job.id}",
                "CLAUDE_CODE_PROMPT_CACHE_TTL=5m",
            ],
        )

    @pytest.mark.parametrize("by_pilot", [True, False])
    def test_the_pause_holds_it_not_its_brief_composed_at_once(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
        by_pilot: bool,
    ) -> None:
        """Create's pause, Pilot's at its instant, and a person's alike: the
        setup goes on as a Chat does (D083), its brief saying Create's pause
        and never a person's."""
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        _transition(
            session, opened, pilot if by_pilot else person, TransitionKind.PAUSED, AT
        )

        job = _setup(container, starts, opened)

        assert job.state_code is SessionState.STARTING
        assert starts.held(session, job) is None
        turn = _brief(container, job)
        assert (job.turns, turn.started_at) == (1, AT)
        if by_pilot:
            assert (
                "Create project paused the project: every work item you add is"
                " held until a person resumes it."
            ) in turn.message
        else:
            assert "paused" not in turn.message
        status = work_status(
            session,
            [job.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )
        assert status[job.id].held_reason is None

    def test_under_the_pause_the_outage_and_the_queue_still_hold_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        first = _setup(container, starts, opened)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        controller_outage.call_unanswered()

        second = _setup(container, starts, opened, LATER)

        assert second.state_code is SessionState.HELD
        assert starts.held(session, second) == Held(HeldReason.CONTROLLER_UNREACHABLE)
        controller_outage.probe_answered()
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
        assert status.held_reason is HeldReason.QUEUE
        _in(session, first, SessionState.IDLE)
        assert starts.held(session, second) is None

    def test_it_takes_no_slot(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        session.add(
            models.Session(
                project_id=opened.id,
                kind_code="work",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
        )
        session.flush()

        job = _setup(container, starts, opened)

        assert job.state_code is SessionState.STARTING
        assert starts._slots.filled(session, [opened.id]) == {opened.id: 1}

    def test_with_no_controller_configured_it_is_refused(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        opened: Project,
        opening: Item,
    ) -> None:
        unconfigured = configured_starts(
            container, supervise, controller_configured=False
        )

        with pytest.raises(InvalidOperationException) as raised:
            _jobs(container, unconfigured).setup(opened, AT, OPERATION)

        assert raised.value.message == (
            "Cannot create Soup club because no controller is configured"
        )


def _place(db: DbSession, item: Item) -> str:
    """A registered document's place, as a title names it."""
    path = db.get_one(models.Document, item.id).path
    return f"{path.rsplit('/', 1)[0]}/{item.seq}"


class TestWorkerTurnEnded:
    """The job after a worker's turn, placed once the turn-end read settled
    every document the run registered (design 3 §5.3, D2; F59; DB Item
    sample; V01, V12)."""

    @pytest.mark.parametrize("files", [0, 1, 2, 3])
    def test_it_places_a_job_its_trigger_item_the_run_titled_by_what_it_registered(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        files: int,
    ) -> None:
        run, items = _worker_run(session, container, opened, files)
        before = datetime.now(UTC)

        job = _after(container, starts, opened, run)

        assert job is not None
        title = {
            0: NEXT_TITLE,
            1: "Pre-ruling {}",
            2: "Pre-ruling {} and {}",
            3: "Pre-ruling {}, {} and {}",
        }[files].format(*(_place(session, item) for item in items))
        item = session.get_one(Item, job.id)
        last = items[-1] if items else session.get_one(Item, run.id)
        assert (item.seq, item.kind_code, item.title, item.created_by_session_id) == (
            last.seq + 1,
            "work",
            title,
            job.id,
        )
        work = session.get_one(Work, job.id)
        assert (
            work.session_kind_code,
            work.trigger_code,
            work.trigger_item_id,
            work.repo,
        ) == ("job", WorkTrigger.WORKER_TURN_ENDED, run.id, None)
        assert (job.kind_code, job.cwd, job.state_code) == (
            "job",
            STORE_REPO,
            SessionState.STARTING,
        )
        assert before <= job.created_at <= datetime.now(UTC)
        skill = "/pre-rule" if files else "/plan"
        assert _brief(container, job).message.startswith(
            f"{skill}\n\nPilot's brief · a worker's turn ended · "
        )

    def test_a_run_gets_one_job(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
    ) -> None:
        run, _ = _worker_run(session, container, opened, 1)
        _after(container, starts, opened, run)

        assert _after(container, starts, opened, run) is None
        assert (
            session.scalar(
                select(func.count())
                .select_from(Work)
                .where(Work.trigger_item_id == run.id)
            )
            == 1
        )

    @pytest.mark.parametrize("closed", ["finished", "archived"])
    def test_a_project_finished_or_archived_gets_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        closed: str,
    ) -> None:
        run, _ = _worker_run(session, container, opened, 1)
        if closed == "finished":
            opened.state_code = ProjectState.FINISHED
        else:
            opened.archived = True
        session.flush()

        assert _after(container, starts, opened, run) is None
        assert (
            session.scalars(select(Work).where(Work.session_kind_code == "job")).all()
            == []
        )

    def test_placed_while_the_setup_runs_it_waits_its_turn_behind_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
    ) -> None:
        setup = _setup(container, starts, opened)
        _in(session, setup, SessionState.RUNNING)
        run, _ = _worker_run(session, container, opened, 1)

        job = _after(container, starts, opened, run)

        assert job is not None
        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert starts.held(session, job) == Held(HeldReason.QUEUE)


@pytest.mark.usefixtures("placing")
class TestItemDone:
    """The job after a person's close of an item of Pilot's own, placed in
    the close's transaction, its brief consuming the item (DB decision 45;
    F14.1, F59; V01, V23, V29)."""

    def test_it_places_a_job_its_trigger_item_the_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        opened: Project,
        person: User,
    ) -> None:
        document = _pilots(session, container, opened)
        item = session.get_one(Item, document.id)
        before = datetime.now(UTC)

        job = _closed(container, document, person)

        work = session.get_one(Work, job.id)
        line = session.get_one(Item, job.id)
        assert (work.trigger_code, work.trigger_item_id, work.repo) == (
            WorkTrigger.ITEM_DONE,
            item.id,
            None,
        )
        assert (line.title, line.seq) == (NEXT_TITLE, item.seq + 1)
        assert (job.kind_code, job.cwd) == ("job", STORE_REPO)
        assert before <= job.created_at <= datetime.now(UTC)

    def test_going_at_once_its_brief_consumes_the_item_in_the_close(
        self,
        container: ServiceContainer,
        session: DbSession,
        opened: Project,
        person: User,
    ) -> None:
        document = _pilots(session, container, opened)

        job = _closed(container, document, person)

        item = session.get_one(Item, document.id)
        turn = _brief(container, job)
        assert job.state_code is SessionState.STARTING
        assert turn.started_at == job.created_at
        assert turn.message.startswith(
            "/plan\n\nPilot's brief · an item of yours is done"
        )
        assert (item.consumed_at, item.consumed_session_id) == (job.created_at, job.id)

    def test_held_by_the_pause_its_brief_and_the_consumption_wait_for_the_release(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        document = _pilots(session, container, opened)
        _transition(session, opened, person, TransitionKind.PAUSED, datetime.now(UTC))
        job = _closed(container, document, person)
        item = session.get_one(Item, document.id)
        assert (job.state_code, job.turns, item.consumed_at) == (
            SessionState.HELD,
            0,
            None,
        )
        assert _jobs(container, starts).unbriefed(item) == job
        _transition(session, opened, person, TransitionKind.RESUMED, datetime.now(UTC))

        _release(starts)

        job = _read(session, job)
        item = session.get_one(Item, document.id, populate_existing=True)
        turn = _brief(container, job)
        assert job.state_code is SessionState.STARTING
        assert (item.consumed_at, item.consumed_session_id) == (
            turn.started_at,
            job.id,
        )
        assert "this job's trigger happened while the project was paused" in (
            turn.message
        )
        assert _jobs(container, starts).unbriefed(item) is None

    def test_placed_while_another_job_runs_it_waits_its_turn(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        opening: Item,
        person: User,
    ) -> None:
        _in(session, _setup(container, starts, opened), SessionState.RUNNING)
        document = _pilots(session, container, opened)

        job = _closed(container, document, person)

        assert (job.state_code, job.turns) == (SessionState.HELD, 0)
        assert starts.held(session, job) == Held(HeldReason.QUEUE)
        assert session.get_one(Item, document.id).consumed_at is None

    def test_a_withdrawn_job_never_starts_and_the_next_goes_on(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        """Withdrawn while the pause holds both, the job before holds up
        none: the release lets the next one go."""
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        first = _pilots(session, container, opened)
        second = _pilots(session, container, opened)
        withdrawn = _closed(container, first, person)
        following = _closed(container, second, person)

        container.record_service().undo(session.get_one(Item, first.id))
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        _release(starts)

        withdrawn, following = _read(session, withdrawn), _read(session, following)
        assert (withdrawn.state_code, withdrawn.turns) == (SessionState.STOPPED, 0)
        assert following.state_code is SessionState.STARTING
        status = work_status(
            session,
            [withdrawn.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[withdrawn.id]
        assert (status.state, status.stopped_by, status.held_reason) == (
            SessionState.STOPPED,
            None,
            None,
        )


@pytest.mark.usefixtures("placing")
class TestWithdraw:
    """`unbriefed` finds the job a close placed while it is held before its
    brief, and `withdraw` takes it off the gate, its line done `withdrawn`
    (F14.1; V29)."""

    def test_an_item_with_no_job_has_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
    ) -> None:
        document = _pilots(session, container, opened)

        assert (
            _jobs(container, starts).unbriefed(session.get_one(Item, document.id))
            is None
        )

    def test_withdrawn_its_session_is_stopped_by_no_one_and_its_line_done(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        opened: Project,
        person: User,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        document = _pilots(session, container, opened)
        job = _closed(container, document, person)
        jobs = _jobs(container, starts)
        held = jobs.unbriefed(session.get_one(Item, document.id))
        assert held == job

        (paused,) = _holds(session, job)
        assert (paused.kind_code, paused.ended_at) == (HoldKind.PAUSE, None)

        jobs.withdraw(job, LATER)

        # Its Hold ends with it, never before it started.
        assert paused.ended_at == max(LATER, paused.started_at)
        line = session.get_one(Item, job.id)
        assert (job.state_code, job.stopped_at, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            LATER,
            None,
        )
        assert (line.done_at, line.done_cause_code, line.done_by_user_id) == (
            LATER,
            "withdrawn",
            None,
        )
        assert jobs.unbriefed(session.get_one(Item, document.id)) is None
