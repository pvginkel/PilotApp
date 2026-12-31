"""The session start of a work item placed by repository, in an environment of
Pilot's own its start takes free or creates (design 2 §13.2, §13.5, §7.1;
F88.1, F125, F143.1; decision 38; DB 240; V05, V15, V19), and the work item it
is (DB Work, decision 3). The start's write and its loop's run are on the
test's session: the run is called as its loop calls it."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Item, PlanTask, Project, User, Work
from app.models.reference import SessionState, TaskStatus, TurnCause
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_records import CLIENT_NAME
from app.services.relay_send import STARTING
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.timeline_status import work_status
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    PREPARING,
    REPO,
    SLUG,
    _assert_failed,
    _brought_up,
    _env,
    _moves,
    _read,
    _Recording,
    _records,
    _row,
    _run,
    _sends,
    _server,
    _services,
    _start,
    _start_work,
    _turns,
)
from tests.support.estimates import ESTIMATES
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestStartWork:
    def test_its_work_keeps_the_brief_and_its_first_turn_sends_the_message(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """DB 652: the brain's text on the Work, the brief with the server's
        trailer as the Turn's."""
        message = f"{BRIEF}\n\nFrom Pilot:\n- Auto pilot is off."

        work = starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming the badge",
            brief=BRIEF,
            message=message,
            cwd=CWD,
        )
        clear_after_commit_callbacks()

        assert session.get_one(Work, work.id).brief == BRIEF
        (turn,) = _turns(session, work.id)
        assert (turn.message, turn.cause_code) == (message, TurnCause.BRIEF)

    def test_it_places_the_work_item_by_repository_and_writes_its_start_with_no_environment(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        work = _start_work(starts, session, project)

        item = session.get_one(Item, work.id)
        run = _read(session, work.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Renaming the badge",
            1,
        )
        assert item.created_by_session_id == run.id
        assert item.done_at is None
        assert (work.session_kind_code, work.repo, work.autopilot) == (
            "work",
            REPO,
            project.autopilot,
        )
        assert run.state_code == SessionState.STARTING
        assert (run.project_id, run.environment_id, run.kind_code, run.cwd) == (
            project.id,
            None,
            "work",
            CWD,
        )
        assert run.controller_session is None and run.started_at is None
        assert len(run.token_hash) == 64
        int(run.token_hash, 16)
        (brief,) = _turns(session, run.id)
        assert (brief.seq, brief.message, brief.author_user_id) == (1, BRIEF, None)
        assert brief.cause_code is TurnCause.BRIEF
        assert brief.ended_at is None
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            1,
            brief.started_at,
            None,
        )
        # Its phase is the create's, once the environment has a name.
        assert _server(session, run.id) == []
        assert run.current_line is None
        assert fake.calls == []

    def test_its_agent_model_and_effort_are_taken_as_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        work = starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
            agent="reviewer",
            model="sonnet",
            reasoning_effort="high",
        )
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.agent, run.model, run.reasoning_effort) == (
            "reviewer",
            "sonnet",
            "high",
        )

    def test_its_repository_and_working_directory_are_taken_as_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # The brain's placement (F61.1): a sibling the repository's manifest
        # checks out.
        work = starts.start_work(
            session,
            project.id,
            "example/Ansible",
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd="/work/DockerImages",
        )
        clear_after_commit_callbacks()

        assert work.repo == "example/Ansible"
        assert _read(session, work.id).cwd == "/work/DockerImages"

    def test_each_session_gets_a_token_of_its_own(
        self, starts: SessionStartService, session: DbSession, project: Project
    ) -> None:
        first = _start(starts, session, project)
        second = _start(starts, session, project)

        assert first.token_hash != second.token_hash

    def test_it_works_on_the_plans_task(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        session.add(
            PlanTask(
                project_id=project.id,
                task_id="badge",
                position=1,
                title="The badge",
                status_code=TaskStatus.PENDING,
            )
        )
        session.flush()

        work = _start_work(starts, session, project, "badge")

        assert session.get_one(Item, work.id).plan_task_id == "badge"

    def test_a_task_not_in_the_plan_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Plan task"):
            _start_work(starts, session, project, "badge")

        assert session.scalars(select(Item)).all() == []

    def test_an_unknown_project_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Project"):
            starts.start_work(
                session,
                uuid.uuid4(),
                REPO,
                title="Renaming",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert session.scalars(select(models.Session)).all() == []
        assert fake.calls == []

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(InvalidOperationException, match="no controller"):
            _start_work(starts, session, project)

        assert session.scalars(select(Item)).all() == []
        assert fake.calls == []

    def test_a_failed_start_leaves_the_item_open_waiting_on_you(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        fake.capped()
        work = _start_work(starts, session, project)

        starts.run(work.id, LoopHandle(f"start:{work.id}"))

        _assert_failed(session, work.id)
        assert session.get_one(Item, work.id, populate_existing=True).done_at is None
        # The badge counts it: the project's screens are read again (R20).
        assert _moves(engine_events) == [
            WorkMoved(project.id, work.id),
            ProjectChanged(project.id),
        ]

    def test_each_phase_moves_the_item_and_the_brief_its_state(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        work = _start_work(starts, session, project)

        starts.run(work.id, LoopHandle(f"start:{work.id}"))

        moved = WorkMoved(project.id, work.id)
        # "Preparing camp…", "Creating the session…", the session's start,
        # then the brief's send, which makes it `running`.
        assert _read(session, work.id).state_code == SessionState.RUNNING
        assert _moves(engine_events) == [
            moved,
            moved,
            moved,
            moved,
            ProjectChanged(project.id),
        ]


class TestRun:
    def test_it_creates_an_environment_of_pilots_own_creates_the_session_and_sends_the_brief(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        written = _turns(session, run.id)[0].started_at

        _run(starts, run)

        (env_id,) = fake.created
        assert _env(session, run.id) == env_id
        assert fake.environment_bodies == [
            {"repo": REPO, "managed": True, "name": SLUG}
        ]
        created = fake.environment(env_id)
        assert (created.status, created.name, created.repo, created.managed_by) == (
            "running",
            SLUG,
            REPO,
            CLIENT_NAME,
        )
        assert [each["envId"] for each in fake.managed()] == [env_id]
        row = _row(session, env_id)
        assert (row.name, row.repo, row.exempt) == (SLUG, REPO, False)
        assert row.server_created_at is not None
        # The create's `202` took the claim, and the settled pod is its own.
        assert row.server_started_at == row.server_created_at
        assert row.started_pod_at == created.pod_started_at is not None
        assert row.stop_due_at is None
        # A create ends in a running pod: no start follows it, and its tree is
        # new: no reset either.
        assert f"POST /environments/{env_id}/start" not in fake.calls
        assert f"POST /environments/{env_id}/reset" not in fake.calls
        assert created.resets == 0
        (headless,) = fake.sessions(env_id)
        assert headless.status == "busy"
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session == headless.name
        assert run.started_at is not None
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        creating = _records(session, run.id)[-1].record
        # The send keeps the start's line until the stream's first line.
        assert run.current_line == {
            "state": "starting",
            "since": creating.at.isoformat(),
            "text": "Creating the session…",
        }
        (brief,) = _turns(session, run.id)
        assert brief.started_at > written and brief.ended_at is None
        assert run.turn_started_at == brief.started_at
        assert _sends(fake, env_id, headless.name) == 1

    def test_the_line_says_preparing_the_environment_while_it_comes_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)

        preparing = _records(session, run.id)[-1].record
        assert preparing.payload == PREPARING
        assert run.current_line == {
            "state": "starting",
            "since": preparing.at.isoformat(),
            "text": "Preparing camp…",
        }
        status = work_status(
            session,
            [run.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[run.id]
        assert status.environment is not None
        assert (status.environment.id, status.environment.name) == (
            run.environment_id,
            SLUG,
        )

    def test_a_name_the_fleet_holds_is_suffixed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's environment named after the slug, and another
        # project environment's `-2` (casefold, as KubeCoder compares).
        fake.add_environment("operators-env", name="Camp")
        fake.add_environment("second-env", name="camp-2")
        run = _start(starts, session, project)

        _run(starts, run)

        assert [body.get("name") for body in fake.environment_bodies] == [
            "camp",
            "camp-2",
            "camp-3",
        ]
        env_id = _env(session, run.id)
        assert _row(session, env_id).name == "camp-3"
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": "Preparing camp-3…"},
        )
        # The environments it did not create are left as they are (F143.1).
        assert fake.environment("operators-env").name == "Camp"
        assert not [call for call in fake.calls if "operators-env" in call]

    def test_a_draft_projects_environment_is_unnamed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        person: User,
    ) -> None:
        draft = Project(created_by_user_id=person.id)
        session.add(draft)
        session.flush()
        run = _start(starts, session, draft)

        _run(starts, run)

        assert fake.environment_bodies == [{"repo": REPO, "managed": True}]
        env_id = _env(session, run.id)
        # An unset name reads as the env id, as the fleet consumer stores it.
        assert _row(session, env_id).name == env_id
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": f"Preparing {env_id}…"},
        )

    def test_the_create_carries_the_sessions_options(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        run.agent, run.model, run.reasoning_effort = "worker", "opus", "high"
        run.conversation_id = "conv-1"
        session.flush()

        _run(starts, run)

        assert fake.create_bodies == [
            {
                "cwd": CWD,
                "resume": "conv-1",
                "agent": "worker",
                "model": "opus",
                "reasoningEffort": "high",
            }
        ]

    def test_a_fresh_session_resumes_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _run(starts, _start(starts, session, project))

        assert fake.create_bodies == [{"cwd": CWD}]

    def test_a_session_already_created_has_its_brief_sent_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A run cut after the create: its rows say the session exists.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        name = (
            container.controller_sessions()
            .create_headless_session(env_id, HeadlessCreateRequest())
            .name
        )
        run.controller_session = name
        session.flush()
        before = len(fake.calls)

        _run(starts, run)

        # Read once for whether it still takes a turn, once for whether it has
        # had the brief.
        assert fake.calls[before:] == [
            f"GET /environments/{env_id}/sessions/{name}",
            f"GET /environments/{env_id}/sessions/{name}",
            f"POST /environments/{env_id}/sessions/headless/{name}/messages",
        ]
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING)]

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.FAILED, SessionState.ENDED]
    )
    def test_a_session_no_longer_starting_is_left_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        state: SessionState,
    ) -> None:
        run = _start(starts, session, project)
        run.state_code = state
        session.flush()

        _run(starts, run)

        assert fake.calls == []
        assert _read(session, run.id).state_code == state

    def test_a_stop_between_the_phases_leaves_the_start_where_it_was(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)

        env_id = _env(session, run.id)
        assert fake.environment(env_id).status == "running"
        assert fake.sessions(env_id) == []
        assert run.state_code == SessionState.STARTING
        assert _server(session, run.id) == [(None, PREPARING)]

        _run(starts, run)

        # It goes on in its environment: no second create.
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]

    def test_a_start_whose_environments_bring_up_is_still_to_settle_awaits_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A start cut after its create's row committed, before its settle was
        # read: the claim's pod is unknown.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        row = _row(session, env_id)
        claimed = row.server_started_at
        row.started_pod_at = None
        session.flush()
        before = len(fake.calls)

        _run(starts, run)

        # Its settle awaited, never a second bring-up scheduled.
        assert fake.calls[before].startswith(f"GET /environments/{env_id}?wait=settled")
        assert f"POST /environments/{env_id}/start" not in fake.calls
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        row = _row(session, env_id)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(env_id).pod_started_at
        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_a_stop_while_its_environment_is_created_leaves_that_one_stopped_and_free(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        work = _start_work(starts, session, project)
        client = container.controller_environments()
        create = client.create_environment

        def stopped_meanwhile(*args: Any) -> Any:
            created = create(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return created

        monkeypatch.setattr(client, "create_environment", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, None)
        (env_id,) = fake.created
        # Pilot's own, free, and holding no node slot.
        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.repo, row.server_created_at is not None) == (REPO, True)
        assert (row.server_started_at, row.started_pod_at, row.stop_due_at) == (
            None,
            None,
            None,
        )
        assert fake.sessions(env_id) == []
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]
