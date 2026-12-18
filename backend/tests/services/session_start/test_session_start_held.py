"""The held start and its release (§13.4, §8.2; F141.5; DB 229, 230; V16, V24),
and the one order every start, Resume and the release take their locks in, the
slot counted under its own (P-45; V14). `TestHeldLoop` runs the loops from the
write's commit on a database of their own, as the supervisor does."""

import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from dependency_injector import providers
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import Environment, Item, Project, User
from app.models.reference import (
    EnvironmentUse,
    ProjectState,
    SessionState,
    TransitionKind,
)
from app.schemas.timeline_work import HeldReason
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.relay_send import STARTING
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    FREE,
    PREPARING,
    REPO,
    SLUG,
    START_LOGGER,
    SUPERVISOR_LOGGER,
    _chat,
    _committed,
    _committed_env,
    _committed_project,
    _committed_work,
    _env,
    _free,
    _held,
    _moves,
    _read,
    _Recording,
    _release,
    _row,
    _run,
    _sends,
    _server,
    _services,
    _start,
    _turns,
)
from tests.services.session_start.support_runs import _held_for, _stopped_item
from tests.support.fake_controller import client_of
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    Supervise,
    listening,
    wait_until,
)

pytestmark = pytest.mark.usefixtures("store")


class TestRunHeld:
    @pytest.mark.parametrize("answer", ["none", "ingress"])
    @pytest.mark.parametrize(
        ("call", "phases", "created", "claim"),
        [
            ("create", [], False, "no-environment"),
            ("settle", [PREPARING], False, "no-pod"),
            ("session", [PREPARING, CREATING], False, "pod"),
            ("snapshot", [PREPARING, CREATING], True, "pod"),
            ("send", [PREPARING, CREATING], True, "pod"),
        ],
    )
    def test_a_start_whose_call_the_controller_does_not_answer_is_held_where_its_rows_stand(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        answer: str,
        call: str,
        phases: list[dict[str, str]],
        created: bool,
        claim: str,
    ) -> None:
        def down() -> None:
            fake.outage(answer=answer)

        run = _start(starts, session, project)
        if call == "create":
            down()
        else:
            hooks = {
                "settle": "during_provision",
                "session": "during_settle",
                "snapshot": "during_create",
                "send": "during_snapshot",
            }
            setattr(fake, hooks[call], down)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.error) == (SessionState.HELD, None)
        assert (run.controller_session is not None) is created
        (brief,) = _turns(session, run.id)
        assert (brief.ended_at, brief.error) == (None, None)
        assert [payload for _, payload in _server(session, run.id)] == phases
        if claim == "no-environment":
            assert run.environment_id is None
        else:
            row = _row(session, _env(session, run.id))
            assert row.server_started_at is not None
            assert row.started_pod_at == (
                None if claim == "no-pod" else fake.environment(row.id).pod_started_at
            )
        assert controller_outage.holds
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]


class TestRelease:
    def test_once_the_gate_opens_every_held_start_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        held = [_held(starts, session, project) for _ in range(2)]
        controller_outage.probe_answered()

        _release(starts)

        for work in held:
            run = _read(session, work.id)
            assert run.state_code == SessionState.STARTING
            # Its phase is the create's, which its loop makes.
            assert _server(session, run.id) == []
        assert fake.calls == []

    def test_a_held_resume_going_on_clears_its_environments_shutdown_timer(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        assert _row(session, env_id).stop_due_at is not None
        controller_outage.call_unanswered()
        starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, stopped.id).state_code == SessionState.STARTING
        assert _row(session, env_id).stop_due_at is None

    def test_nothing_goes_on_while_the_outage_holds(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD

    def test_a_paused_projects_start_stays_held_and_a_chats_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        chat = _chat(session, project, environment, SessionState.HELD)
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD
        assert _read(session, chat.id).state_code == SessionState.STARTING
        # The store is not Pilot's own: its start is no create's.
        assert _server(session, chat.id) == [
            (None, {"type": STARTING, "text": "Starting Example-1…"})
        ]

    @pytest.mark.parametrize("state", [SessionState.STARTING, SessionState.FAILED])
    def test_a_session_no_longer_held_is_left_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        state: SessionState,
    ) -> None:
        controller_outage.call_unanswered()
        run = _read(session, _held(starts, session, project).id)
        run.state_code = state
        session.flush()
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, run.id).state_code == state
        assert _server(session, run.id) == []

    def test_a_start_held_once_its_session_was_created_goes_on_to_its_brief_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.during_snapshot = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        name = _read(session, run.id).controller_session
        assert name is not None
        fake.outage(on=False)
        controller_outage.probe_answered()

        _release(starts)
        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.controller_session) == (SessionState.RUNNING, name)
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert fake.create_bodies == [{"cwd": CWD}]
        assert _sends(fake, _env(session, run.id), name) == 1

    def test_a_start_held_while_its_environment_came_up_awaits_that_bring_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        # Its create's row committed, and its settle cut (review B3).
        fake.during_provision = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        env_id = _env(session, run.id)
        claimed = _row(session, env_id).server_started_at
        assert claimed is not None and _row(session, env_id).started_pod_at is None
        fake.outage(on=False)
        controller_outage.probe_answered()

        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]
        # No second environment, and no start of this one.
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert f"POST /environments/{env_id}/start" not in fake.calls
        row = _row(session, env_id)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(env_id).pod_started_at


class TestProbe:
    def test_while_the_outage_does_not_hold_it_calls_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
    ) -> None:
        # A call would go unanswered, and turn the outage on.
        fake.outage()

        starts.run_probe(session)

        assert not controller_outage.holds

    def test_the_controllers_answer_turns_the_outage_off(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        starts.run_probe(session)

        assert not controller_outage.holds

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_a_controller_still_out_keeps_it_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
        answer: str,
    ) -> None:
        controller_outage.call_unanswered()
        since = controller_outage.since
        fake.outage(answer=answer)

        starts.run_probe(session)

        assert controller_outage.since == since


class TestHeldLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, START_LOGGER) as waiter:
            yield waiter

    def test_a_work_item_started_while_the_controller_is_unreachable_runs_once_it_answers(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        committed_fake.outage(answer="ingress")
        outage.call_unanswered()

        work_id = _committed_work(starts, container, project_id)

        assert _committed(container, work_id).state_code == SessionState.HELD
        committed_fake.outage(on=False)
        loop_log.wait_for(rf"Session {work_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        assert _committed(container, work_id).state_code == SessionState.RUNNING
        assert not outage.holds

    def test_a_start_that_meets_the_outage_after_its_create_resumes_from_its_rows_once_the_controller_answers(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        committed_fake.during_provision = committed_fake.outage

        run_id = _committed_work(starts, container, project_id)

        loop_log.wait_for(rf"Session {run_id} is held: .*")
        env_id = _committed_env(container, run_id)
        with scoped_session(container) as db:
            claimed = _row(db, env_id).server_started_at
        assert claimed is not None
        committed_fake.outage(on=False)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        with scoped_session(container) as db:
            row = _row(db, env_id)
            assert row.server_started_at == claimed
            assert (
                row.started_pod_at == committed_fake.environment(env_id).pod_started_at
            )
        assert committed_fake.create_bodies == [{"cwd": CWD}]
        assert _sends(committed_fake, env_id, run.controller_session) == 1

    def test_held_starts_go_on_in_the_order_they_were_asked(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        # No loop of theirs runs: the supervisor never starts.
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        outage.call_unanswered()
        ids = [_committed_work(starts, container, project_id) for _ in range(3)]
        # Asked in an order neither their writes' nor their ids'.
        asked = [ids[1], ids[2], ids[0]]
        first = datetime.now(UTC)
        with scoped_session(container) as db:
            for offset, run_id in enumerate(asked):
                run = db.get_one(models.Session, run_id)
                run.created_at = first + timedelta(seconds=offset)
        outage.probe_answered()

        starts.release(LoopHandle("start:held"))

        with scoped_session(container) as db:
            states = {_read(db, run_id).state_code for run_id in ids}
        assert states == {SessionState.STARTING}
        assert loop_log.matching(r"Session .* goes on from held") == [
            f"Session {run_id} goes on from held" for run_id in asked
        ]

    def test_startup_resumes_the_held_starts(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        # A process that met the outage and was gone before it ended.
        cut_outage = ControllerOutage()
        cut_outage.call_unanswered()
        cut, _, _, _ = _services(container, supervise, outage=cut_outage)
        run_id = _committed_work(cut, container, project_id)
        assert _committed(container, run_id).state_code == SessionState.HELD
        # A fresh process starts with the outage off.
        _, _, _, coordinator = _services(
            container, supervise, outage=ControllerOutage()
        )

        coordinator.fire_startup()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_a_held_write_asks_the_gate_again_once_it_commits(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        # The probe's tick finds the controller still out until the write is in.
        committed_fake.outage(answer="ingress")
        outage.call_unanswered()

        with scoped_session(container) as db:
            run_id = starts.start_work(
                db,
                project_id,
                REPO,
                title="Renaming",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            ).id
            # The controller answering again before this write's commit: the
            # release its off opened found nothing held. The pause cannot
            # lift so, as the write holds the project's row under its lock.
            committed_fake.outage(on=False)
            outage.probe_answered()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")

    def test_a_resume_lets_the_projects_held_starts_go_on_once_it_commits(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        """The pause lifted from the project's icon (F141.2, F141.5)."""
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        coordinator.fire_startup()
        run_id = _committed_work(starts, container, project_id)
        assert _committed(container, run_id).state_code == SessionState.HELD
        ada = AuthContext(
            subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
        )

        container.session_start_service.override(providers.Object(starts))
        try:
            with scoped_session(container):
                container.project_service().transition(
                    ada, project_id, TransitionKind.RESUMED
                )
        finally:
            container.session_start_service.reset_last_overriding()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING


def _another_project(
    container: ServiceContainer, project_id: uuid.UUID, slug: str
) -> uuid.UUID:
    """A project of the same person's, committed."""
    with scoped_session(container) as db:
        project = Project(
            created_by_user_id=db.get_one(Project, project_id).created_by_user_id,
            state_code=ProjectState.OPEN,
            slug=slug,
        )
        db.add(project)
        db.flush()
        return project.id


OWN = "example-example-own"


def _committed_stopped(
    starts: SessionStartService, container: ServiceContainer, project_id: uuid.UUID
) -> uuid.UUID:
    """A work item stopped under its turn in an environment of Pilot's own,
    with its conversation to continue there, its rows committed: its Resume
    clears that environment's shutdown timer."""
    work_id = _committed_work(starts, container, project_id)
    now = datetime.now(UTC)
    with scoped_session(container) as db:
        db.add(
            Environment(
                id=OWN,
                name=SLUG,
                exempt=False,
                last_state="stopped",
                use_code=EnvironmentUse.POOL,
                server_created_at=now,
                repo=REPO,
            )
        )
        db.flush()
        run = db.get_one(models.Session, work_id)
        run.environment_id = OWN
        run.state_code = SessionState.STOPPED
        run.conversation_id = "conv-1"
        run.turn_ended_at = now
        (brief,) = _turns(db, work_id)
        brief.ended_at = now
    return work_id


def _committed_resume(
    starts: SessionStartService, container: ServiceContainer, run_id: uuid.UUID
) -> None:
    with scoped_session(container) as db:
        starts.resume(db, run_id)


def _seqs(container: ServiceContainer, ids: list[uuid.UUID]) -> list[int]:
    with scoped_session(container) as db:
        return sorted(db.scalars(select(Item.seq).where(Item.id.in_(ids))))


class TestLockOrder:
    """Every start, Resume and the release take their locks in one order, the
    slot counted under its own (P-45; V14). No loop of theirs runs: the
    supervisor never starts."""

    def test_a_resume_and_a_start_in_one_project_both_go_through(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        stopped_id = _committed_stopped(starts, container, project_id)
        holder = container.session_maker()()
        try:
            # The Resume waits on its Session's row with its project's locked,
            # and the start then waits on the Resume.
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": stopped_id},
            )
            resuming = in_thread(
                lambda: _committed_resume(starts, container, stopped_id)
            )
            wait_until(lambda: lock_waits(container) == 1, "the Resume waiting")
            starting = in_thread(lambda: _committed_work(starts, container, project_id))
            wait_until(lambda: lock_waits(container) == 2, "the start waiting")
            holder.rollback()
        finally:
            holder.close()

        resuming.result()
        placed_id = starting.result()
        assert _committed(container, stopped_id).state_code == SessionState.STARTING
        assert _committed(container, placed_id).state_code == SessionState.STARTING
        assert _seqs(container, [stopped_id, placed_id]) == [1, 2]

    @pytest.mark.parametrize("paused", [False, True])
    def test_no_take_gets_an_environment_a_placement_by_name_has_yet_to_commit(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        paused: bool,
    ) -> None:
        # F86.9: the placed Session's row holds the Environment's against the
        # take, held at the gate or not, so no start by repository resets it.
        container = committed_app.container
        starts, _, pool, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
            db.get_one(Project, project_id).paused = paused
        placed, release = threading.Event(), threading.Event()

        def place() -> uuid.UUID:
            with scoped_session(container) as db:
                starts.named_environment(db, FREE)
                work_id = starts.start_work_in(
                    db,
                    project_id,
                    FREE,
                    title="Renaming",
                    brief=BRIEF,
                    message=BRIEF,
                    cwd=CWD,
                ).id
                clear_after_commit_callbacks()
                placed.set()
                assert release.wait(timeout=30)
                return work_id

        placing = in_thread(place)
        try:
            assert placed.wait(timeout=30)
            with scoped_session(container) as db:
                assert pool.take(db, REPO) is None
        finally:
            release.set()
        work_id = placing.result()

        with scoped_session(container) as db:
            assert pool.take(db, REPO) is None
        assert _committed(container, work_id).environment_id == FREE

    def test_two_starts_in_one_project_both_go_through(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        holder = container.session_maker()()
        try:
            # A Resume's lock on the project's row, which both starts wait on.
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            first, second = (
                in_thread(lambda: _committed_work(starts, container, project_id))
                for _ in range(2)
            )
            wait_until(lambda: lock_waits(container) == 2, "both starts waiting")
            holder.rollback()
        finally:
            holder.close()

        ids = [first.result(), second.result()]
        for run_id in ids:
            assert _committed(container, run_id).state_code == SessionState.STARTING
        assert _seqs(container, ids) == [1, 2]

    def test_two_starts_never_both_take_the_last_slot(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise, work_max=1, project_max=1)
        project_id = _committed_project(container)
        site_id = _another_project(container, project_id, "site")
        counted, proceed = threading.Event(), threading.Event()

        def first_start() -> uuid.UUID:
            with scoped_session(container) as db:
                run_id = starts.start_work(
                    db,
                    project_id,
                    REPO,
                    title="Renaming",
                    brief=BRIEF,
                    message=BRIEF,
                    cwd=CWD,
                ).id
                counted.set()
                assert proceed.wait(WAIT_SECONDS)
                return run_id

        first = in_thread(first_start)
        assert counted.wait(WAIT_SECONDS)
        # The first's Session is `starting`, uncommitted: the second, of
        # another project, waits on the slot until it commits.
        second = in_thread(lambda: _committed_work(starts, container, site_id))
        wait_until(lambda: lock_waits(container) == 1, "the second start waiting")
        proceed.set()

        first_id, second_id = first.result(), second.result()
        assert _committed(container, first_id).state_code == SessionState.STARTING
        assert _committed(container, second_id).state_code == SessionState.HELD
        with scoped_session(container) as db:
            assert _held_for(starts, db, second_id) == (HeldReason.SLOT, 1)

    @pytest.mark.parametrize("asked", ["start", "resume"])
    def test_a_start_and_a_resume_wait_for_a_finish_of_their_project(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        asked: str,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        stopped_id = _committed_stopped(starts, container, project_id)
        holder = container.session_maker()()
        try:
            # The lock a Finish or an Archive holds on the project's row.
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as db,
            ):
                db.execute(text("SET LOCAL lock_timeout = '200ms'"))
                if asked == "start":
                    starts.start_work(
                        db,
                        project_id,
                        REPO,
                        title="Renaming",
                        brief=BRIEF,
                        message=BRIEF,
                        cwd=CWD,
                    )
                else:
                    starts.resume(db, stopped_id)
            holder.rollback()
        finally:
            holder.close()

        assert isinstance(raised.value.orig, LockNotAvailable)
        assert _committed(container, stopped_id).state_code == SessionState.STOPPED


class _Probing(_Recording):
    """The fake, trying every Project's row as each call it answers comes in,
    as another transaction would lock it: `locked` lists the calls that came
    while one was locked."""

    def __init__(self, container: ServiceContainer) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._maker = container.session_maker()
        self.locked: list[str] = []

    def _respond(self, request: Request) -> Response:
        probe = self._maker()
        try:
            probe.execute(text("SELECT id FROM projects FOR UPDATE NOWAIT"))
        except OperationalError:
            self.locked.append(f"{request.method} {request.path}")
        finally:
            probe.rollback()
            probe.close()
        return super()._respond(request)


class TestNoCallUnderAProjectsLock:
    @pytest.mark.parametrize("free", [True, False])
    def test_a_start_makes_no_controller_call_while_a_projects_row_is_locked(
        self,
        committed_app: Flask,
        supervise: Supervise,
        free: bool,
    ) -> None:
        """P-45; V14: the take, the rename, the stop, the reset, the create and
        their waits, the headless session's create and the brief's send."""
        container = committed_app.container
        probing = _Probing(container)
        client_of(container, probing)
        try:
            starts, _, _, coordinator = _services(container, supervise)
            project_id = _committed_project(container)
            if free:
                with scoped_session(container) as db:
                    _free(db, probing)
            coordinator.fire_startup()

            with listening(SUPERVISOR_LOGGER) as loop_log:
                run_id = _committed_work(starts, container, project_id)
                loop_log.wait_for(rf"Loop relay:{run_id} started")
        finally:
            probing.close()

        assert (_committed_env(container, run_id) == FREE) is free
        assert any("/reset" in call for call in probing.calls) is free
        assert probing.locked == []
