"""`TestStartLoop` runs the loops from the write's commit on a database of their
own, as the supervisor does. A start's run that a Stop and then a Resume with
no conversation overtake changes nothing of the Resume's start, a fresh one
(review B1, B3; V19, V23)."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select

from app import models
from app.agents.environment_pool import EnvironmentPool
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import Item, User
from app.models.reference import RecordKind, SessionState
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.pilot_server import token_hash
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    FREE,
    MCP_URL,
    PREPARING,
    REPO,
    SLUG,
    START_LOGGER,
    SUPERVISOR_LOGGER,
    _committed,
    _committed_env,
    _committed_project,
    _committed_work,
    _free,
    _Recording,
    _records,
    _row,
    _sends,
    _sends_its_leases,
    _server,
    _services,
    _token,
    _turns,
    _verbs,
)
from tests.services.session_start.support_runs import _turn_ends
from tests.support.environments import claim_stop
from tests.support.fake_controller import raw_turn
from tests.support.leases import KEPT_RUNNING, leased_as, send_leases
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until

pytestmark = pytest.mark.usefixtures("store")


ADA = select(User).where(User.handle == "ada")


def _created_elsewhere(
    container: ServiceContainer, pool: EnvironmentPool, run_id: uuid.UUID
) -> str:
    """The environment a process now gone created for the Session's start,
    its row and the Session's Environment committed, its bring-up's settle
    never read."""
    created = container.controller_environments().create_environment(REPO, SLUG)
    with scoped_session(container) as db:
        container.environment_copies().take(db, pool.record_created(db, created, REPO))
        db.get_one(models.Session, run_id).environment_id = created.env_id
    return created.env_id


class TestStartLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER) as waiter:
            yield waiter

    def test_a_work_items_start_runs_from_its_commit_to_its_done_and_the_timers_stop(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, stop_after=timedelta(seconds=0.2)
        )
        _sends_its_leases(starts)
        project_id = _committed_project(container)
        coordinator.fire_startup()

        work_id = _committed_work(starts, container, project_id)

        loop_log.wait_for(rf"Loop start:{work_id} started")
        loop_log.wait_for(rf"Loop start:{work_id} ended")
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        run = _committed(container, work_id)
        env_id = _committed_env(container, work_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        committed_fake.play(env_id, run.controller_session, raw_turn("turn_text"))
        committed_fake.finish(env_id, run.controller_session, "success", "Done.")
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.IDLE,
            "the brief's turn ended",
        )
        wait_until(
            lambda: committed_fake.environment(env_id).status == "stopped",
            "the claim's stop stopped the environment",
        )
        with scoped_session(container) as db:
            kinds = [stored.record.kind_code for stored in _records(db, work_id)]
            item = db.get_one(Item, work_id)
            (brief,) = _turns(db, work_id)
            assert (item.done_at, item.done_cause_code, item.done_by_user_id) == (
                brief.ended_at,
                "turn_ended",
                None,
            )
        assert kinds[:2] == [RecordKind.SERVER, RecordKind.SERVER]
        assert kinds[-1] == RecordKind.RESULT
        assert set(kinds[2:-1]) == {RecordKind.CLAUDE}

    def test_startup_resumes_a_start_that_was_cut(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        # A process that wrote the Session and was gone before its loop ran.
        cut, _, _, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        _, _, _, coordinator = _services(container, supervise)

        with listening(START_LOGGER) as log:
            coordinator.fire_startup()
            log.wait_for(rf"Resuming the start of session {run_id}")

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert committed_fake.create_bodies == [{"cwd": CWD}]
        assert (
            _sends(committed_fake, run.environment_id or "", run.controller_session)
            == 1
        )

    def test_startup_resumes_a_start_cut_after_its_create_and_creates_no_second_environment(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        cut, environments, pool, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        env_id = _created_elsewhere(container, pool, run_id)
        _, _, _, coordinator = _services(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert f"POST /environments/{env_id}/start" not in committed_fake.calls
        assert [each["envId"] for each in committed_fake.managed()] == [env_id]
        with scoped_session(container) as db:
            assert _row(db, env_id).started_pod_at == (
                committed_fake.environment(env_id).pod_started_at
            )

    def test_a_brief_the_controller_got_before_a_cut_is_not_sent_again(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        cut, _, pool, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        # The cut process created the environment and the session and sent
        # the brief; the send's commit was lost.
        env_id = _created_elsewhere(container, pool, run_id)
        client = container.controller_sessions()
        name = client.create_headless_session(env_id, HeadlessCreateRequest()).name
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).controller_session = name
        client.send_message(env_id, name, BRIEF)
        _, _, _, coordinator = _services(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING
        assert _sends(committed_fake, env_id, name) == 1
        committed_fake.play(env_id, name, raw_turn("turn_text"))
        committed_fake.finish(env_id, name, "success", "Done.")
        wait_until(
            lambda: _committed(container, run_id).state_code == SessionState.IDLE,
            "the brief's turn ended",
        )

    def test_a_controller_session_another_process_recorded_first_stands(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_sessions()
        other: list[str] = []

        def another_process_creates() -> None:
            # Its create answered, and its commit, before this run's.
            env_id = _committed_env(container, run_id)
            other.append(
                client.create_headless_session(env_id, HeadlessCreateRequest()).name
            )
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.controller_session = other[0]
                run.token_hash = "f" * 64

        committed_fake.during_create = another_process_creates

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert run.controller_session == other[0]
        # The token the recorded session carries is the one the record knows.
        assert run.token_hash == "f" * 64
        assert run.started_at is None
        assert run.state_code == SessionState.RUNNING
        assert committed_fake.session(env_id, other[0]).status == "busy"
        orphan = [s.name for s in committed_fake.sessions(env_id) if s.name != other[0]]
        assert [committed_fake.session(env_id, n).status for n in orphan] == ["idle"]

    def test_the_tokens_hash_is_committed_before_the_brief_is_sent(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise, mcp_url=MCP_URL)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        placed = _committed(container, run_id).token_hash
        at_send: list[str] = []
        committed_fake.during_send = lambda: at_send.append(
            _committed(container, run_id).token_hash
        )

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        (body,) = committed_fake.create_bodies
        assert at_send == [token_hash(_token(body))]
        assert at_send[0] != placed
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_a_failure_after_another_process_ran_the_session_changes_nothing(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)

        def another_process_runs_it() -> None:
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.state_code = SessionState.RUNNING
                env_id = run.environment_id
            assert env_id is not None
            committed_fake.unreachable(env_id)

        committed_fake.during_create = another_process_runs_it

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        run = _committed(container, run_id)
        assert (run.state_code, run.error) == (SessionState.RUNNING, None)
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [
                PREPARING,
                CREATING,
            ]

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.IDLE])
    def test_a_session_another_process_moved_on_while_its_environment_came_up_is_left_alone(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        state: SessionState,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_sessions()
        other: list[str] = []
        lines: list[dict[str, Any] | None] = []

        def another_process_runs_it() -> None:
            # Its create and its brief's send committed, and at `idle` the
            # brief's turn ended, before this run's environment settles.
            env_id = _committed_env(container, run_id)
            name = client.create_headless_session(env_id, HeadlessCreateRequest()).name
            client.send_message(env_id, name, BRIEF)
            other.append(name)
            now = datetime.now(UTC)
            lines.append(
                {"state": "thinking", "since": now.isoformat()}
                if state == SessionState.RUNNING
                else None
            )
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.controller_session = name
                run.state_code = state
                run.current_line = lines[0]
                if state == SessionState.IDLE:
                    _turns(db, run_id)[0].ended_at = now
            if state == SessionState.IDLE:
                committed_fake.finish(env_id, name, "success", "Done.")

        committed_fake.during_settle = another_process_runs_it

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.controller_session) == (state, other[0])
        assert run.current_line == lines[0]
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [PREPARING]
        assert [s.name for s in committed_fake.sessions(env_id)] == other
        assert _sends(committed_fake, env_id, other[0]) == 1

    def test_a_controller_session_another_process_recorded_while_its_environment_came_up_gets_the_brief(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_sessions()
        other: list[str] = []

        def another_process_creates_and_stops() -> None:
            # Its create committed, and its loop told to stop before the send.
            env_id = _committed_env(container, run_id)
            other.append(
                client.create_headless_session(env_id, HeadlessCreateRequest()).name
            )
            with scoped_session(container) as db:
                db.get_one(models.Session, run_id).controller_session = other[0]

        committed_fake.during_settle = another_process_creates_and_stops

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.controller_session) == (
            SessionState.RUNNING,
            other[0],
        )
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [PREPARING]
        assert [s.name for s in committed_fake.sessions(env_id)] == other
        assert _sends(committed_fake, env_id, other[0]) == 1

    def test_an_environment_another_process_gave_the_session_first_stands_and_this_runs_is_stopped(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, pool, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        other: list[str] = []

        def another_process_creates_first() -> None:
            # Its create and its row committed before this run's create is
            # answered (§8.1).
            other.append(_created_elsewhere(container, pool, run_id))

        committed_fake.during_provision = another_process_creates_first

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        assert _committed_env(container, run_id) == other[0]
        (mine,) = [env_id for env_id in committed_fake.created if env_id != other[0]]
        assert committed_fake.environment(mine).status == "stopped"
        assert committed_fake.environment(mine).name == "camp-2"
        assert committed_fake.sessions(mine) == []
        with scoped_session(container) as db:
            row = _row(db, mine)
            assert (row.repo, row.server_started_at, row.stop_due_at) == (
                REPO,
                None,
                None,
            )
            assert [payload for _, payload in _server(db, run_id)] == []

    def test_the_take_commits_before_any_controller_call(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        seen: list[tuple[Any, ...]] = []

        def read_the_committed_rows() -> None:
            # Another connection, as the take's rename is answered.
            with scoped_session(container) as db:
                row = _row(db, FREE)
                seen.append(
                    (
                        db.get_one(models.Session, run_id).environment_id,
                        row.server_started_at,
                        row.delete_due_at,
                    )
                )

        committed_fake.during_rename = read_the_committed_rows

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        assert seen == [(FREE, None, None)]
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_an_environment_left_free_is_unnamed_then_deleted_by_the_delete_timer(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, delete_after=timedelta(seconds=0.5)
        )
        _sends_its_leases(starts)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        run = _committed(container, work_id)
        env_id = _committed_env(container, work_id)
        assert run.controller_session is not None

        committed_fake.finish(env_id, run.controller_session, "success", "Done.")

        wait_until(
            lambda: _committed_row(container, env_id).delete_due_at is not None,
            "the delete timer armed the free environment",
        )
        assert committed_fake.environment(env_id).name is None
        wait_until(
            lambda: _committed_row(container, env_id).last_state == "gone",
            "the delete timer deleted it",
        )
        assert f"DELETE /environments/{env_id}" in committed_fake.calls
        assert committed_fake.managed() == []
        row = _committed_row(container, env_id)
        assert (row.name, row.delete_due_at) == (env_id, None)
        assert _committed(container, work_id).environment_id == env_id


def _committed_row(container: ServiceContainer, env_id: str) -> AgentsEnvironment:
    with scoped_session(container) as db:
        row = _row(db, env_id)
        db.expunge(row)
        return row


def _stop_then_resume(
    starts: SessionStartService,
    container: ServiceContainer,
    run_id: uuid.UUID,
    then: Callable[[], None] | None = None,
) -> Callable[[], None]:
    """The work item's Stop and then its Resume, each committed in a
    transaction of its own as the person's two requests make them, then
    `then`."""

    def stop_then_resume() -> None:
        with scoped_session(container) as db:
            person = db.scalars(ADA).one()
            starts.stop(db, run_id, person)
        with scoped_session(container) as db:
            starts.resume(db, run_id)
        if then is not None:
            then()

    return stop_then_resume


def _overtaken_then_resumed(starts: SessionStartService, run_id: uuid.UUID) -> None:
    """The start loop's run that the Stop and the Resume overtake, then the
    run the Resume's `again` asks for once it returns."""
    for _ in range(2):
        starts.run(run_id, LoopHandle(f"start:{run_id}"))


class TestRunOvertaken:
    """A start's run that a Stop and then a Resume with no conversation
    overtake changes nothing of the Resume's start, a fresh one: the run the
    Resume asks for goes on from the rows, in the environment reset under
    Pilot's claim and in a headless session of its own (review B1, B3; V19,
    V23)."""

    @pytest.mark.parametrize("taken", [False, True], ids=["created", "taken"])
    def test_one_overtaken_while_its_environment_comes_up_leaves_it_to_the_resumes_reset_under_the_timer(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        taken: bool,
    ) -> None:
        container = committed_app.container
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        project_id = _committed_project(container)
        if taken:
            with scoped_session(container) as db:
                _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        committed_fake.during_settle = _stop_then_resume(starts, container, run_id)

        _overtaken_then_resumed(starts, run_id)

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        # The Resume's reset follows the overtaken run's create or reset.
        assert committed_fake.environment(env_id).resets == (2 if taken else 1)
        row = _committed_row(container, env_id)
        assert row.server_started_at is not None
        assert row.started_pod_at == committed_fake.environment(env_id).pod_started_at
        assert [each.name for each in committed_fake.sessions(env_id)] == [
            run.controller_session
        ]
        assert _sends(committed_fake, env_id, run.controller_session) == 1

        _turn_ends(starts, committed_fake, run, "success")
        send_leases(container)
        with scoped_session(container) as db:
            claim_stop(container, environments, supervise).run(db)

        assert committed_fake.environment(env_id).status == "stopped"

    def test_one_overtaken_behind_its_list_leaves_the_take_to_the_resumes_run(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        """The lease that it waited for went with the Stop, so it would give the
        environment to none."""
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        overtakes = _stop_then_resume(starts, container, run_id)
        have_lease = starts._leases.have_lease_on

        def then_overtaken(env_id: str | None) -> None:
            have_lease(env_id)
            overtakes()

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(starts._leases, "have_lease_on", then_overtaken)
            starts.run(run_id, LoopHandle(f"start:{run_id}"))
        assert _committed(container, run_id).environment_id is None
        assert committed_fake.calls == []

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        assert _committed_env(container, run_id) == FREE
        assert committed_fake.created == []
        assert committed_fake.environment(FREE).resets == 1
        with scoped_session(container) as db:
            assert leased_as(db, FREE) == [KEPT_RUNNING]

    @pytest.mark.parametrize("listed", [True, False])
    def test_one_overtaken_while_its_environment_is_created_gets_that_one(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        listed: bool,
    ) -> None:
        """Also where Agents has heard of the Stop and of the Resume meanwhile, by which
        its lease is another one."""
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)

        def stop_then_resume() -> None:
            for act in (
                lambda db: starts.stop(db, run_id, db.scalars(ADA).one()),
                lambda db: starts.resume(db, run_id),
            ):
                with scoped_session(container) as db:
                    act(db)
                if listed:
                    send_leases(container)

        committed_fake.during_provision = stop_then_resume

        _overtaken_then_resumed(starts, run_id)

        [env_id] = committed_fake.created
        assert _committed_env(container, run_id) == env_id
        assert _committed(container, run_id).state_code == SessionState.RUNNING
        with scoped_session(container) as db:
            assert leased_as(db, env_id) == [KEPT_RUNNING]

    def test_one_overtaken_while_it_creates_its_headless_session_leaves_that_one_unrecorded(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        committed_fake.during_create = _stop_then_resume(starts, container, run_id)

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        (earlier,) = [each.name for each in committed_fake.sessions(FREE)]
        assert _committed(container, run_id).controller_session is None
        assert _sends(committed_fake, FREE, earlier) == 0
        unrecorded = committed_fake.session(FREE, earlier)

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        # The reset swept the earlier session; its name is the new one's.
        assert run.controller_session is not None
        assert committed_fake.session(FREE, run.controller_session) is not unrecorded
        assert committed_fake.environment(FREE).resets == 2
        row = _committed_row(container, FREE)
        assert row.server_started_at is not None
        assert row.started_pod_at == committed_fake.environment(FREE).pod_started_at
        assert _sends(committed_fake, FREE, run.controller_session) == 1

    def test_a_failure_of_the_overtaken_run_does_not_fail_the_resumes_start(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)

        def in_error() -> None:
            committed_fake.set_status(_committed_env(container, run_id), "error")

        committed_fake.during_settle = _stop_then_resume(
            starts, container, run_id, then=in_error
        )

        _overtaken_then_resumed(starts, run_id)

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.error) == (SessionState.RUNNING, None)
        assert _verbs(committed_fake, env_id) == ["rename", "stop", "reset"]
        with scoped_session(container) as db:
            assert all(
                payload["type"] != START_FAILED for _, payload in _server(db, run_id)
            )
